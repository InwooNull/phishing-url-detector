// 모델 기여도(contributions)를 사람이 읽을 수 있는 문장으로 바꾼다.
// toPhish: 피싱 쪽으로 민 경우 문장, toSafe: 정상 쪽으로 민 경우 문장 (null 이면 표시 안 함)

const T = {
  url_length: (v) => ({ toPhish: `URL이 김 (${v}자)`, toSafe: `URL 길이가 평범함 (${v}자)` }),
  host_length: (v) => ({ toPhish: `도메인 이름이 김 (${v}자)`, toSafe: `도메인 이름이 짧음 (${v}자)` }),
  path_length: (v) => ({ toPhish: `경로(/ 뒤 부분)가 김 (${v}자)`, toSafe: `경로가 짧음 (${v}자)` }),
  query_length: (v) => ({ toPhish: `쿼리(? 뒤 부분)가 김 (${v}자)`, toSafe: null }),
  num_dots_host: (v) => ({ toPhish: `도메인에 점(.)이 많음 (${v}개)`, toSafe: `도메인 구조가 단순함` }),
  num_hyphens_host: (v) => ({ toPhish: `도메인에 하이픈(-)이 있음 (${v}개)`, toSafe: v === 0 ? `도메인에 하이픈이 없음` : null }),
  num_hyphens_path: (v) => ({ toPhish: `경로에 하이픈(-)이 많음 (${v}개)`, toSafe: null }),
  num_at: (v) => ({ toPhish: `URL에 '@' 기호가 있음`, toSafe: null }),
  num_digits_host: (v) => ({ toPhish: `도메인에 숫자가 섞여 있음 (${v}개)`, toSafe: v === 0 ? `도메인에 숫자가 없음` : null }),
  digit_ratio_url: (v) => ({ toPhish: `URL에 숫자 비율이 높음 (${Math.round(v * 100)}%)`, toSafe: null }),
  num_subdomains: (v) => ({ toPhish: v >= 3 ? `서브도메인이 많음 (${v}단계)` : `서브도메인이 붙은 주소 (${v}단계)`, toSafe: v === 0 ? `서브도메인 없이 단순한 주소` : null }),
  has_ip: (v) => ({ toPhish: v ? `도메인 대신 IP 주소 사용` : null, toSafe: null }),
  has_port: (v) => ({ toPhish: v ? `포트 번호를 직접 지정함` : null, toSafe: null }),
  has_punycode: (v) => ({ toPhish: v ? `퓨니코드(xn--) 도메인` : null, toSafe: null }),
  is_shortener: (v) => ({ toPhish: v ? `단축 URL (실제 목적지 확인 불가)` : null, toSafe: null }),
  is_free_hosting: (v) => ({ toPhish: v ? `무료 호스팅/배포 서비스 주소` : null, toSafe: null }),
  // IP 주소일 때는 최상위 도메인이 없으므로(tld_length = 0) 문장을 만들지 않는다
  suspicious_tld: (v, ctx) => ctx.isIp ? { toPhish: null, toSafe: null }
    : { toPhish: v ? `피싱에 자주 쓰이는 최상위 도메인 (.${ctx.tld})` : null, toSafe: v ? null : `흔한 최상위 도메인 (.${ctx.tld})` },
  tld_length: (v, ctx) => ctx.isIp ? { toPhish: null, toSafe: null }
    : { toPhish: `흔치 않은 최상위 도메인 (.${ctx.tld})`, toSafe: `흔한 최상위 도메인 (.${ctx.tld})` },
  num_keywords: (v) => ({ toPhish: v ? `login·verify 같은 의심 키워드 ${v}개` : null, toSafe: v === 0 ? `의심 키워드 없음` : null }),
  brand_not_official: (v, ctx) => ({ toPhish: v ? `'${ctx.brands.join(", ")}' 이름이 있지만 공식 도메인 아님` : null, toSafe: null }),
  typosquat: (v, ctx) => ({ toPhish: v ? `'${ctx.typosquat_target}'와 철자가 비슷한 도메인 (타이포스쿼팅 의심)` : null, toSafe: null }),
  host_entropy: (v) => ({ toPhish: `도메인 글자 배열이 무작위에 가까움`, toSafe: `도메인이 읽기 쉬운 단어 형태` }),
  path_depth: (v) => ({ toPhish: `경로 단계가 깊음 (${v}단계)`, toSafe: v === 0 ? `첫 페이지(경로 없음)` : null }),
  num_query_params: (v) => ({ toPhish: `쿼리 파라미터가 많음 (${v}개)`, toSafe: null }),
  num_special_chars: (v) => ({ toPhish: `특수문자(= & % _ 등)가 많음 (${v}개)`, toSafe: null }),
  has_double_slash_path: (v) => ({ toPhish: v ? `경로에 '//'가 있음 (리다이렉트 수법)` : null, toSafe: null }),
  longest_host_token: (v) => ({ toPhish: `도메인에 아주 긴 단어가 있음 (${v}자)`, toSafe: null }),
  suspicious_extension: (v) => ({ toPhish: v ? `.php/.html 같은 파일로 바로 연결되는 경로` : null, toSafe: null }),
};

export function topReasons(contributions, features, ctx, { toward = "phish", n = 3 } = {}) {
  const sign = toward === "phish" ? 1 : -1;
  return Object.entries(contributions)
    .filter(([, c]) => c * sign > 0)
    .sort((a, b) => b[1] * sign - a[1] * sign)
    .map(([name, c]) => {
      const t = T[name] ? T[name](features[name], ctx) : null;
      const text = t ? (toward === "phish" ? t.toPhish : t.toSafe) : null;
      return text ? { feature: name, text, weight: Math.abs(c) } : null;
    })
    .filter(Boolean)
    .slice(0, n);
}
