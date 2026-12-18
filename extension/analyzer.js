// URL 하나를 분석하는 순수 함수 모음. chrome API 를 안 써서 Node 테스트에서도 그대로 돌린다.
import { createFeatureExtractor } from "./features.js";
import { createModel } from "./model.js";
import { scoreRules } from "./rules.js";
import { topReasons } from "./reasons.js";

// 확률 → 위험 단계. 오탐을 줄이려고 '위험'은 0.8 이상일 때만 띄운다.
export const LEVELS = { warn: 0.5, danger: 0.8 };

export function createAnalyzer({ lists, rules, modelJson, trustedDomains = [] }) {
  const fx = createFeatureExtractor(lists);
  const model = modelJson ? createModel(modelJson) : null;
  const trusted = new Set(trustedDomains);
  const freeHosting = lists.free_hosting_suffixes;

  function analyze(rawUrl, userWhitelist = []) {
    if (!/^https?:\/\//i.test(rawUrl)) {
      return { status: "skipped", url: rawUrl, message: "웹 페이지(http/https)가 아니라서 분석하지 않습니다." };
    }
    const url = fx.normalizeUrl(rawUrl);
    const features = url && fx.extractFeatures(url);
    if (!features) return { status: "error", url: rawUrl, message: "URL을 해석하지 못했습니다." };

    const ctx = fx.explainContext(url);
    ctx.tld = ctx.host.split(".").pop();
    ctx.isIp = features.has_ip === 1;
    const reg = ctx.registered_domain;
    const onFreeHosting = freeHosting.some((d) => fx.endsWithDomain(ctx.host, d));
    const base = { status: "ok", url, host: ctx.host, registeredDomain: reg, features };

    // 1) 사용자가 직접 신뢰한 도메인
    if (userWhitelist.includes(reg)) {
      return { ...base, level: "safe", prob: 0, source: "user_whitelist", reasons: [{ text: "사용자가 신뢰한 사이트로 등록함" }] };
    }
    // 2) Tranco 상위 도메인 (무료 호스팅·단축 URL 은 누구나 하위 주소를 만들 수 있어서 제외돼 있음)
    if (trusted.has(reg) && !onFreeHosting) {
      return { ...base, level: "safe", prob: 0, source: "trusted_list", reasons: [{ text: `Tranco 상위 인기 도메인 (${reg})` }] };
    }

    const rule = scoreRules(rules, features);
    if (!model) {
      return { ...base, level: rule.level, prob: null, source: "rules", ruleScore: rule.score,
        reasons: rule.reasons.slice(0, 3).map((text) => ({ text })) };
    }

    const { prob, contributions } = model.predict(features);
    let level = "safe";
    if (prob >= LEVELS.danger) level = "danger";
    else if (prob >= LEVELS.warn) level = "warn";
    let reasons;
    if (level === "safe") {
      reasons = topReasons(contributions, features, ctx, { toward: "safe", n: 3 });
    } else {
      // 사람이 봐도 확실한 신호(IP 주소, 브랜드 사칭, 타이포스쿼팅 등 2점 이상 규칙)는 모델 순위와 상관없이 앞에 보여준다
      const strong = topReasons(contributions, features, ctx, { toward: "phish", n: 28 })
        .filter((r) => rule.matched.some((m) => m.feature === r.feature && m.points >= 2));
      const strongFeatures = new Set(strong.map((r) => r.feature));
      const rest = topReasons(contributions, features, ctx, { toward: "phish", n: 6 }).filter((r) => !strongFeatures.has(r.feature));
      reasons = [...strong, ...rest].slice(0, 3);
      // 모델 기여도가 음수여도 규칙에 걸린 확실한 신호는 빠뜨리지 않는다
      for (const m of rule.matched) {
        if (m.points >= 2 && !reasons.some((r) => r.feature === m.feature) && reasons.length < 3) reasons.push({ feature: m.feature, text: m.text });
      }
    }
    return { ...base, level, prob, source: "model", ruleScore: rule.score, ruleReasons: rule.reasons, reasons };
  }

  return { analyze, fx };
}
