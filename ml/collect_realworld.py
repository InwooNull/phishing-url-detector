"""4회차: '실사용에 가까운' 평가용 정상 URL 을 모은다.

왜 필요한가
  지금까지 '경로 있는 정상 URL' 오탐률은 학습 데이터와 같은 데이터셋(kmack, hf)의
  test 부분으로만 쟀다. 같은 데이터셋이면 URL 모양이 비슷해서 실제 브라우징보다
  점수가 좋게(또는 나쁘게) 나올 수 있다. 그래서 학습에 전혀 안 쓴 곳에서 따로 모은다.

어떻게 모으나
  - Tranco 순위 100,001~300,000위 도메인 (학습에 쓴 건 상위 10만 위 안에서 뽑은 것,
    신뢰 도메인 목록은 상위 1만 위라서 둘 다와 겹치지 않는다)
  - Common Crawl 색인에서 그 도메인의 페이지 주소를 찾는다.
    → 웹 크롤러가 실제로 방문했던 페이지 주소 목록이다. 우리는 주소 '문자열'만 받고
      페이지 자체는 열지 않는다.
  - 처음에는 검색 서버(index.commoncrawl.org)에 물어봤는데 과부하(504)로 거의 다 실패했다.
    그래서 공개된 색인 파일에서 필요한 조각만 잘라 받는다. 색인은 주소를 가나다순으로 정렬해
    둔 전화번호부 같은 파일이고, cluster.idx 가 '몇 번째 조각에 무엇이 있는지' 알려 주는 목차다.
  - 도메인마다 경로가 있는 주소를 최대 5개.

출력: data/processed/realworld_legit.csv (url, domain, rank)
      --train 을 붙이면 학습에 추가할 주소를 따로 모은다: Tranco 10,001~100,000위에서 골라
      data/processed/realworld_train.csv 에 저장 (평가용과 순위 구간이 달라 사이트가 겹치지 않음)
주의: Tranco 에 있는 도메인이라도 100% 안전하다는 보장은 없다(평가 결과 해석 시 감안).
"""
from __future__ import annotations

import bisect
import json
import random
import sys
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"
SEED = 42
COLL = "CC-MAIN-2026-47"  # 2026년 11월 수집분
BASE = f"https://data.commoncrawl.org/cc-index/collections/{COLL}/indexes"
N_DOMAINS = 900          # 찾아볼 도메인 수 (색인에 없는 도메인도 있어서 넉넉히)
N_KR = 250               # 그중 .kr 도메인 (국내 사이트도 확인하려고)
PER_DOMAIN = 5
# 용도별 설정: 저장 파일, Tranco 순위 구간, 찾아볼 도메인 수, 그중 .kr, 도메인당 주소 수
MODES = {
    "eval": ("realworld_legit.csv", 100000, 300000, N_DOMAINS, N_KR, PER_DOMAIN),
    "train": ("realworld_train.csv", 10000, 100000, 1600, 400, 25),
}
MIN_DOMAINS = 200        # 이보다 적게 모이면 실패로 보고 멈춘다
UA = "phishing-url-detector-student-project/0.4"


def fetch(url: str, byte_range: tuple[int, int] | None = None) -> bytes:
    headers = {"User-Agent": UA}
    if byte_range:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                return r.read()
        except Exception:
            if attempt == 2:
                raise
    raise AssertionError


def load_cluster() -> tuple[list[str], list[tuple[str, int, int]]]:
    path = RAW / "commoncrawl" / f"{COLL}-cluster.idx"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(fetch(f"{BASE}/cluster.idx"))
    keys, blocks = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        key, shard, off, length, _ = line.split("\t")
        keys.append(key)
        blocks.append((shard, int(off), int(length)))
    return keys, blocks


def query(keys: list[str], blocks: list, domain: str, per_domain: int) -> list[str]:
    rev = ",".join(reversed(domain.split(".")))  # 색인은 'kr,ac,ssu)/경로' 처럼 도메인을 거꾸로 적는다
    lo = max(bisect.bisect_left(keys, rev + ")") - 1, 0)
    hi = max(bisect.bisect_left(keys, rev + "-") - 1, lo)  # '-' 는 ')' 와 ',' 바로 다음 글자
    rnd = random.Random(domain)
    shard, off, length = blocks[rnd.randint(lo, hi)]  # 페이지가 많은 도메인은 조각 하나를 무작위로
    text = zlib.decompress(fetch(f"{BASE}/{shard}", (off, off + length - 1)), 31).decode("utf-8", "replace")
    urls = []
    for line in text.splitlines():
        if not line.startswith((rev + ")", rev + ",")):
            continue
        meta = json.loads(line.split(" ", 2)[2])
        if meta.get("status") == "200" and "html" in meta.get("mime", ""):
            urls.append(meta["url"])
    # 경로가 있는 주소만, 서로 다른 경로로 최대 per_domain 개
    rnd.shuffle(urls)
    picked, seen = [], set()
    for u in urls:
        path = urllib.parse.urlsplit(u).path
        if len(path) <= 1 or path in seen or "robots.txt" in path:
            continue
        seen.add(path)
        picked.append(u)
        if len(picked) == per_domain:
            break
    return picked


def main() -> None:
    out_name, rank_from, rank_to, n_domains, n_kr_want, per_domain = MODES["train" if "--train" in sys.argv else "eval"]
    tr = pd.read_csv(RAW / "tranco" / "top-1m.csv", header=None, names=["rank", "domain"], nrows=rank_to)
    pool = tr[tr["rank"] > rank_from]
    is_kr = pool.domain.str.endswith(".kr")
    kr = pool[is_kr].sample(min(n_kr_want, int(is_kr.sum())), random_state=SEED)
    rest = pool[~is_kr].sample(n_domains - len(kr), random_state=SEED)
    domains = pd.concat([kr, rest])
    keys, blocks = load_cluster()
    print("collection:", COLL, "domains:", len(domains), flush=True)

    rows, failed, empty = [], 0, 0

    def one(d: str):
        try:
            return query(keys, blocks, d, per_domain)
        except Exception as e:  # 조용히 넘기지 않고 세어 둔다
            return e

    with ThreadPoolExecutor(max_workers=8) as ex:
        for (rank, dom), got in zip(domains[["rank", "domain"]].itertuples(index=False), ex.map(one, domains.domain)):
            if isinstance(got, Exception):
                failed += 1
                print("실패:", dom, repr(got)[:120], file=sys.stderr)
            elif not got:
                empty += 1
            else:
                rows += [{"url": u, "domain": dom, "rank": rank} for u in got]
    n_dom = len({r["domain"] for r in rows})
    n_kr = len({r["domain"] for r in rows if r["domain"].endswith(".kr")})
    print(f"주소 {len(rows)}개 / 도메인 {n_dom}개 (.kr {n_kr}개), 색인에 없음 {empty}, 요청 실패 {failed}")
    if n_dom < MIN_DOMAINS:
        sys.exit("모은 도메인이 너무 적어서 저장하지 않음")
    pd.DataFrame(rows).to_csv(OUT_DIR / out_name, index=False)


if __name__ == "__main__":
    main()
