// 규칙 기반 baseline (data/rules.json). 모델을 못 불러올 때의 대비책이기도 하다.
// ml/rule_baseline.py 와 같은 규칙 파일을 쓴다.

const OPS = {
  ">=": (a, b) => a >= b,
  "==": (a, b) => a === b,
  "<=": (a, b) => a <= b,
};

export function scoreRules(rulesJson, features) {
  let score = 0;
  const reasons = [];
  const matched = [];
  for (const r of rulesJson.rules) {
    if (OPS[r.op](features[r.feature], r.value)) {
      score += r.points;
      reasons.push(r.reason);
      matched.push({ feature: r.feature, text: r.reason, points: r.points });
    }
  }
  let level = "safe";
  if (score >= rulesJson.threshold_danger) level = "danger";
  else if (score >= rulesJson.threshold_warn) level = "warn";
  return { score, level, reasons, matched };
}
