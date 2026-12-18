// URL 문자열만으로 특징(feature)을 뽑는다. ml/url_features.py 를 그대로 옮긴 것.
// 두 파일은 같은 URL에 대해 같은 값을 내야 한다 → ml/tests/test_parity.py 로 검사한다.
//
// 목록(lists.json)은 확장 프로그램에선 fetch 로, Node 테스트에선 파일로 읽어서 넘겨 준다.
// (서비스 워커에서 JSON 을 import 하는 문법은 브라우저 버전에 따라 막힐 수 있어서 이렇게 했다.)

export const FEATURE_NAMES = [
  "url_length", "host_length", "path_length", "query_length",
  "num_dots_host", "num_hyphens_host", "num_hyphens_path", "num_at",
  "num_digits_host", "digit_ratio_url", "num_subdomains",
  "has_ip", "has_port", "has_punycode", "is_shortener", "is_free_hosting",
  "suspicious_tld", "tld_length", "num_keywords", "brand_not_official",
  "typosquat", "host_entropy", "path_depth", "num_query_params",
  "num_special_chars", "has_double_slash_path", "longest_host_token",
  "suspicious_extension",
];

const URL_RE = /^([a-zA-Z][a-zA-Z0-9+.\-]*):\/\/([^/?#]*)([^?#]*)(\?[^#]*)?(#.*)?$/;
const IPV4_RE = /^\d{1,3}(\.\d{1,3}){3}$/;
const INT_HOST_RE = /^(0x[0-9a-f]+|\d+)$/;
const HOMOGLYPHS = [["rn", "m"], ["vv", "w"], ["0", "o"], ["1", "l"], ["3", "e"], ["5", "s"], ["4", "a"], ["7", "t"], ["8", "b"]];
const SUSPICIOUS_EXT = [".php", ".html", ".htm", ".asp", ".aspx", ".jsp", ".cgi", ".exe", ".zip", ".apk", ".scr", ".js"];

const round4 = (x) => Math.floor(x * 10000 + 0.5) / 10000;
const countChar = (s, c) => s.split(c).length - 1;
const countDigits = (s) => (s.match(/[0-9]/g) || []).length;

export function createFeatureExtractor(lists) {
  const MULTI = new Set(lists.multi_part_suffixes);
  const FREE = lists.free_hosting_suffixes;
  const SHORT = new Set(lists.shorteners);
  const SUS_TLD = new Set(lists.suspicious_tlds);
  const KEYWORDS = lists.keywords;
  const BRANDS = lists.brands;

  // Chrome 이 주는 tab.url 은 이미 정규화돼 있어서 사실상 fragment(#...) 제거 정도만 한다.
  function normalizeUrl(raw) {
    let s = raw.trim();
    if (!s.includes("://")) s = "http://" + s;
    const m = URL_RE.exec(s);
    if (!m || !m[2]) return null;
    return `${m[1].toLowerCase()}://${m[2].toLowerCase()}${m[3] || "/"}${m[4] || ""}`;
  }

  function splitUrl(url) {
    const m = URL_RE.exec(url);
    if (!m) return null;
    const authority = m[2];
    const hostport = authority.slice(authority.lastIndexOf("@") + 1);
    let host, port;
    if (hostport.startsWith("[")) {
      const end = hostport.indexOf("]");
      host = hostport.slice(0, end + 1);
      port = hostport.slice(end + 2);
    } else if (hostport.includes(":")) {
      const i = hostport.lastIndexOf(":");
      host = hostport.slice(0, i);
      port = hostport.slice(i + 1);
    } else {
      host = hostport;
      port = "";
    }
    host = host.replace(/\.+$/, "");
    return { scheme: m[1], host, port, path: m[3] || "/", query: m[4] || "" };
  }

  const isIpHost = (h) => IPV4_RE.test(h) || h.startsWith("[") || INT_HOST_RE.test(h);
  const endsWithDomain = (host, d) => host === d || host.endsWith("." + d);

  function registeredDomain(host) {
    if (isIpHost(host)) return host;
    const labels = host.split(".");
    if (labels.length >= 3 && MULTI.has(labels.slice(-2).join("."))) return labels.slice(-3).join(".");
    return labels.slice(-2).join(".");
  }

  function shannonEntropy(s) {
    if (!s) return 0;
    const counts = new Map();
    for (const ch of s) counts.set(ch, (counts.get(ch) || 0) + 1);
    let ent = 0;
    for (const ch of [...counts.keys()].sort()) {
      const p = counts.get(ch) / s.length;
      ent -= p * Math.log2(p);
    }
    return ent;
  }

  function levenshtein(a, b) {
    let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++) {
        cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] !== b[j - 1] ? 1 : 0)));
      }
      prev = cur;
    }
    return prev[b.length];
  }

  const unglyph = (s) => HOMOGLYPHS.reduce((acc, [a, b]) => acc.split(a).join(b), s);
  const brandIsOfficial = (brand, host) => BRANDS[brand].some((d) => endsWithDomain(host, d));

  function findBrandMentions(host, pathQuery) {
    const tokens = (host + " " + pathQuery).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
    const found = [];
    for (const brand of Object.keys(BRANDS)) {
      if (tokens.some((t) => t === brand || (brand.length >= 6 && t.includes(brand)))) found.push(brand);
    }
    return found;
  }

  function typosquatTarget(host) {
    const sld = registeredDomain(host).split(".")[0];
    const parts = [sld, ...sld.split("-").filter((p) => p && p !== sld)];
    for (const brand of Object.keys(BRANDS)) {
      if (brandIsOfficial(brand, host)) continue;
      for (const p of parts) {
        if (p === brand) continue;
        if (unglyph(p) === brand) return brand;
        if (brand.length >= 5 && Math.abs(p.length - brand.length) <= 1 && levenshtein(p, brand) === 1) return brand;
      }
    }
    return null;
  }

  function extractFeatures(url) {
    const parts = splitUrl(url);
    if (!parts || !parts.host) return null;
    const { host, path, query, port } = parts;
    const ip = isIpHost(host);
    const reg = registeredDomain(host);
    const labels = host.split(".");
    const tld = ip ? "" : labels[labels.length - 1];

    let subLabels = ip ? [] : labels.slice(0, labels.length - reg.split(".").length);
    if (subLabels.length && subLabels[0] === "www") subLabels = subLabels.slice(1);

    const lowerUrl = url.toLowerCase();
    const pathQuery = path + query;
    const brands = findBrandMentions(host, pathQuery);
    const hostTokens = host.split(/[.\-]/).filter(Boolean);

    return {
      url_length: url.length,
      host_length: host.length,
      path_length: path.length,
      query_length: query.length,
      num_dots_host: countChar(host, "."),
      num_hyphens_host: countChar(host, "-"),
      num_hyphens_path: countChar(path, "-"),
      num_at: countChar(url, "@"),
      num_digits_host: countDigits(host),
      digit_ratio_url: round4(countDigits(url) / url.length),
      num_subdomains: subLabels.length,
      has_ip: ip ? 1 : 0,
      has_port: port !== "" ? 1 : 0,
      has_punycode: host.includes("xn--") ? 1 : 0,
      is_shortener: SHORT.has(reg) || SHORT.has(host) ? 1 : 0,
      is_free_hosting: FREE.some((d) => endsWithDomain(host, d)) ? 1 : 0,
      suspicious_tld: SUS_TLD.has(tld) ? 1 : 0,
      tld_length: tld.length,
      num_keywords: KEYWORDS.filter((k) => lowerUrl.includes(k)).length,
      brand_not_official: brands.some((b) => !brandIsOfficial(b, host)) ? 1 : 0,
      typosquat: typosquatTarget(host) !== null ? 1 : 0,
      host_entropy: round4(shannonEntropy(host)),
      path_depth: path.split("/").filter(Boolean).length,
      num_query_params: query ? query.slice(1).split("&").filter(Boolean).length : 0,
      num_special_chars: [..."=&%~_+!*$,;"].reduce((n, c) => n + countChar(url, c), 0),
      has_double_slash_path: path.includes("//") ? 1 : 0,
      longest_host_token: hostTokens.reduce((m, t) => Math.max(m, t.length), 0),
      suspicious_extension: SUSPICIOUS_EXT.some((e) => path.toLowerCase().endsWith(e)) ? 1 : 0,
    };
  }

  // 판단 근거 문장에 쓸 부가 정보 (모델 입력은 아님)
  function explainContext(url) {
    const p = splitUrl(url);
    if (!p) return { registered_domain: "", brands: [], typosquat_target: null, host: "" };
    return {
      host: p.host,
      registered_domain: registeredDomain(p.host),
      brands: findBrandMentions(p.host, p.path + p.query),
      typosquat_target: typosquatTarget(p.host),
    };
  }

  return { normalizeUrl, extractFeatures, explainContext, registeredDomain, splitUrl, isIpHost, endsWithDomain };
}
