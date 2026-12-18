// 내보낸 트리 모델(model/model.json)로 피싱 확률과 판단 근거를 계산한다.
// ml/export_model.py 의 predict_exported 와 같은 알고리즘이다.
//
// 판단 근거 = "Saabas 방식" 기여도: 트리를 따라 내려가면서 노드 값이 바뀐 만큼을
// 그 분기에 쓰인 특징의 몫으로 더한다. 값이 +면 피싱 쪽으로, -면 정상 쪽으로 민 특징이다.

export function createModel(modelJson) {
  const { type, cmp, features } = modelJson;
  const lt = cmp === "lt";
  // XGBoost 는 기준값도 float32 로 비교한다. JSON 의 3.5726 을 그냥 읽으면 float64 라서
  // 값이 기준값과 정확히 같을 때 다른 가지로 가는 문제가 있었다 (test_parity 로 발견).
  // sklearn(RandomForest)은 float32 입력을 float64 기준값과 비교하므로 기준값은 그대로 둔다.
  const trees = type === "xgboost"
    ? modelJson.trees.map((tr) => ({ ...tr, t: tr.t.map(Math.fround) }))
    : modelJson.trees;

  function predict(featureObj) {
    // sklearn / xgboost 모두 입력을 float32 로 바꿔서 비교하므로 똑같이 맞춘다 (Math.fround)
    const x = features.map((name) => Math.fround(featureObj[name]));
    const contrib = new Array(features.length).fill(0);
    let total = 0;
    let bias = 0;

    if (type === "logistic") {
      let z = modelJson.intercept;
      features.forEach((_, i) => {
        const c = ((x[i] - modelJson.mean[i]) / modelJson.scale[i]) * modelJson.coef[i];
        contrib[i] = c;
        z += c;
      });
      return { prob: 1 / (1 + Math.exp(-z)), contributions: toObj(contrib) };
    }

    for (const tr of trees) {
      let i = 0;
      bias += tr.v[0];
      while (tr.f[i] !== -1) {
        const fi = tr.f[i];
        const goLeft = lt ? x[fi] < tr.t[i] : x[fi] <= tr.t[i];
        const next = goLeft ? tr.l[i] : tr.r[i];
        contrib[fi] += tr.v[next] - tr.v[i];
        i = next;
      }
      total += tr.v[i];
    }

    if (type === "xgboost") {
      const margin = modelJson.base_margin + total;
      return { prob: 1 / (1 + Math.exp(-margin)), contributions: toObj(contrib) };
    }
    // random_forest: 트리 평균
    return { prob: total / trees.length, contributions: toObj(contrib.map((c) => c / trees.length)) };
  }

  function toObj(arr) {
    const o = {};
    features.forEach((n, i) => (o[n] = arr[i]));
    return o;
  }

  return { predict, type };
}
