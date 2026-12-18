"""URL 문자열만으로 피싱 판단용 특징(feature)을 뽑는다.

- 페이지에 접속하지 않는다 (속도·프라이버시, 그리고 피싱 링크를 실제로 열지 않기 위해).
- extension/features.js 와 **똑같은 값**이 나와야 한다. 한쪽을 고치면 다른 쪽도 고치고
  ml/tests/test_parity.py 로 확인한다.
- 목록(브랜드, 단축 URL, 무료 호스팅 등)은 extension/data/lists.json 하나를 같이 쓴다.
"""
from __future__ import annotations

import json
import math
import re
import string
from pathlib import Path
from urllib.parse import quote

# 인코딩하지 않고 그대로 두는 문자: 공백을 뺀 출력 가능한 ASCII 전부 (이미 있는 %XX 도 유지)
SAFE_CHARS = "".join(c for c in string.printable if c not in " \t\n\r\x0b\x0c")

LISTS_PATH = Path(__file__).resolve().parent.parent / "extension" / "data" / "lists.json"
LISTS = json.loads(LISTS_PATH.read_text(encoding="utf-8"))

MULTI_SUFFIXES = set(LISTS["multi_part_suffixes"])
FREE_HOSTING = LISTS["free_hosting_suffixes"]
SHORTENERS = set(LISTS["shorteners"])
SUSPICIOUS_TLDS = set(LISTS["suspicious_tlds"])
KEYWORDS = LISTS["keywords"]
BRANDS: dict[str, list[str]] = LISTS["brands"]

# 모델 입력 순서. features.js 의 FEATURE_NAMES 와 같아야 한다.
FEATURE_NAMES = [
    "url_length", "host_length", "path_length", "query_length",
    "num_dots_host", "num_hyphens_host", "num_hyphens_path", "num_at",
    "num_digits_host", "digit_ratio_url", "num_subdomains",
    "has_ip", "has_port", "has_punycode", "is_shortener", "is_free_hosting",
    "suspicious_tld", "tld_length", "num_keywords", "brand_not_official",
    "typosquat", "host_entropy", "path_depth", "num_query_params",
    "num_special_chars", "has_double_slash_path", "longest_host_token",
    "suspicious_extension",
]

URL_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*)://([^/?#]*)([^?#]*)(\?[^#]*)?(#.*)?$")
IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
INT_HOST_RE = re.compile(r"^(0x[0-9a-f]+|\d+)$")
TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
HOMOGLYPHS = [("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("3", "e"), ("5", "s"), ("4", "a"), ("7", "t"), ("8", "b")]
SUSPICIOUS_EXT = (".php", ".html", ".htm", ".asp", ".aspx", ".jsp", ".cgi", ".exe", ".zip", ".apk", ".scr", ".js")


def round4(x: float) -> float:
    """JS 의 Math.round(x*1e4)/1e4 와 같은 방식으로 반올림 (Python round 는 방식이 달라서 직접 구현)."""
    return math.floor(x * 10000 + 0.5) / 10000


def normalize_url(raw: str) -> str | None:
    """학습 데이터 URL을 Chrome 이 tab.url 로 주는 모양에 가깝게 맞춘다.
    - 스킴이 없으면 http:// 붙임, 스킴·호스트 소문자, 빈 경로는 '/', fragment(#...) 제거"""
    s = raw.strip()
    if "://" not in s:
        s = "http://" + s
    m = URL_RE.match(s)
    if not m:
        return None
    scheme, authority, path, query = m.group(1).lower(), m.group(2).lower(), m.group(3) or "/", m.group(4) or ""
    if not authority:
        return None
    if not authority.isascii():
        # Chrome 은 한글/유니코드 도메인을 punycode(xn--...)로 바꿔서 보여준다. 같은 모양으로 맞춘다.
        try:
            userinfo, sep, hostport = authority.rpartition("@")
            host, colon, port = hostport.partition(":")
            host = host.encode("idna").decode("ascii")
            authority = f"{userinfo}{sep}{host}{colon}{port}"
        except UnicodeError:
            return None
    # 경로·쿼리의 공백·비ASCII 문자는 Chrome 처럼 %XX 로 인코딩한다 (JS 와 길이 계산을 맞추기 위해서도 필요)
    path = quote(path, safe=SAFE_CHARS)
    query = quote(query, safe=SAFE_CHARS)
    return f"{scheme}://{authority}{path}{query}"


def split_url(url: str):
    m = URL_RE.match(url)
    if not m:
        return None
    authority = m.group(2)
    hostport = authority.rsplit("@", 1)[-1]
    if hostport.startswith("["):  # IPv6
        end = hostport.find("]")
        host, port = hostport[: end + 1], hostport[end + 2:]
    elif ":" in hostport:
        host, port = hostport.rsplit(":", 1)
    else:
        host, port = hostport, ""
    host = host.rstrip(".")
    return {"scheme": m.group(1), "host": host, "port": port, "path": m.group(3) or "/", "query": m.group(4) or ""}


def is_ip_host(host: str) -> bool:
    return bool(IPV4_RE.match(host) or host.startswith("[") or INT_HOST_RE.match(host))


def registered_domain(host: str) -> str:
    """'login.paypal.co.uk' -> 'paypal.co.uk'. 완전한 Public Suffix List 대신 자주 쓰는 2단계 접미사만 처리."""
    if is_ip_host(host):
        return host
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in MULTI_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def ends_with_domain(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    ent = 0.0
    for ch in sorted(counts):  # JS 와 더하는 순서를 맞추려고 정렬
        p = counts[ch] / n
        ent -= p * math.log2(p)
    return ent


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def unglyph(s: str) -> str:
    for a, b in HOMOGLYPHS:
        s = s.replace(a, b)
    return s


def brand_is_official(brand: str, host: str) -> bool:
    return any(ends_with_domain(host, d) for d in BRANDS[brand])


def find_brand_mentions(host: str, path_query: str) -> list[str]:
    """URL 안에 들어있는 브랜드 이름. 짧은 브랜드(5자 이하)는 토큰이 정확히 같을 때만 인정 (purchase 의 chase 방지)."""
    tokens = [t for t in TOKEN_SPLIT_RE.split((host + " " + path_query).lower()) if t]
    found = []
    for brand in BRANDS:
        for t in tokens:
            if t == brand or (len(brand) >= 6 and brand in t):
                found.append(brand)
                break
    return found


def typosquat_target(host: str) -> str | None:
    """등록 도메인의 이름 부분이 브랜드와 한두 글자만 다르거나(paypa1) 숫자로 글자를 흉내내면 그 브랜드를 돌려준다."""
    reg = registered_domain(host)
    sld = reg.split(".")[0]
    parts = [sld] + [p for p in sld.split("-") if p and p != sld]
    for brand in BRANDS:
        if brand_is_official(brand, host):
            continue
        for p in parts:
            if p == brand:
                continue
            if unglyph(p) == brand:
                return brand
            if len(brand) >= 5 and abs(len(p) - len(brand)) <= 1 and levenshtein(p, brand) == 1:
                return brand
    return None


def extract_features(url: str) -> dict[str, float] | None:
    """정규화된 URL(normalize_url 결과) -> {특징 이름: 값}"""
    parts = split_url(url)
    if parts is None or not parts["host"]:
        return None
    host, path, query, port = parts["host"], parts["path"], parts["query"], parts["port"]
    ip = is_ip_host(host)
    reg = registered_domain(host)
    labels = host.split(".")
    tld = "" if ip else labels[-1]

    sub_labels = [] if ip else labels[: len(labels) - len(reg.split("."))]
    if sub_labels and sub_labels[0] == "www":  # www 는 서브도메인으로 안 센다 (데이터 편향 때문, 보고서 참고)
        sub_labels = sub_labels[1:]

    lower_url = url.lower()
    path_query = path + query
    digits_url = sum(ch.isdigit() and ch.isascii() for ch in url)

    brands = find_brand_mentions(host, path_query)
    brand_not_official = int(any(not brand_is_official(b, host) for b in brands))

    host_tokens = [t for t in re.split(r"[.\-]", host) if t]
    f = {
        "url_length": len(url),
        "host_length": len(host),
        "path_length": len(path),
        "query_length": len(query),
        "num_dots_host": host.count("."),
        "num_hyphens_host": host.count("-"),
        "num_hyphens_path": path.count("-"),
        "num_at": url.count("@"),
        "num_digits_host": sum(ch.isdigit() and ch.isascii() for ch in host),
        "digit_ratio_url": round4(digits_url / len(url)),
        "num_subdomains": len(sub_labels),
        "has_ip": int(ip),
        "has_port": int(port != ""),
        "has_punycode": int("xn--" in host),
        "is_shortener": int(reg in SHORTENERS or host in SHORTENERS),
        "is_free_hosting": int(any(ends_with_domain(host, d) for d in FREE_HOSTING)),
        "suspicious_tld": int(tld in SUSPICIOUS_TLDS),
        "tld_length": len(tld),
        "num_keywords": sum(1 for k in KEYWORDS if k in lower_url),
        "brand_not_official": brand_not_official,
        "typosquat": int(typosquat_target(host) is not None),
        "host_entropy": round4(shannon_entropy(host)),
        "path_depth": len([seg for seg in path.split("/") if seg]),
        "num_query_params": len([q for q in query[1:].split("&") if q]) if query else 0,
        "num_special_chars": sum(url.count(c) for c in "=&%~_+!*$,;"),
        "has_double_slash_path": int("//" in path),
        "longest_host_token": max((len(t) for t in host_tokens), default=0),
        "suspicious_extension": int(path.lower().endswith(SUSPICIOUS_EXT)),
    }
    return f


def explain_context(url: str) -> dict:
    """판단 근거 문장에 쓸 부가 정보 (모델 입력은 아님)."""
    parts = split_url(url) or {"host": "", "path": "", "query": ""}
    host = parts["host"]
    return {
        "registered_domain": registered_domain(host) if host else "",
        "brands": find_brand_mentions(host, parts["path"] + parts["query"]),
        "typosquat_target": typosquat_target(host) if host else None,
    }


if __name__ == "__main__":
    import sys

    for u in sys.argv[1:]:
        n = normalize_url(u)
        print(n, extract_features(n) if n else None)
