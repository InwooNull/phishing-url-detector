"""학습한 트리 모델을 확장 프로그램(extension/model.js)이 읽을 수 있는 JSON 으로 바꾼다.

브라우저 안에서 바로 계산하기 위해 ONNX / TensorFlow.js 대신 직접 JSON 으로 내보냈다.
  - 트리 모델은 "비교 → 왼쪽/오른쪽"만 반복하면 돼서 JS 로 20줄이면 계산된다.
  - 라이브러리(수 MB)를 확장 프로그램에 넣지 않아도 되고, 판단 근거(어떤 특징이 점수를 올렸는지)도 같이 계산할 수 있다.

공통 형식 (트리 하나):
  f: 분기에 쓰는 특징 번호 (-1 이면 잎 노드)
  t: 기준값, l / r: 왼쪽·오른쪽 자식 번호
  v: 그 노드의 값 (RF: 피싱 비율, XGB: 점수). 내부 노드 값은 '판단 근거' 계산(Saabas 방식)에 쓴다.
"""
from __future__ import annotations

import json
import math

import numpy as np


def _r(x: float) -> float:
    return float(np.float64(x))


def export_forest(rf, feature_names: list[str]) -> dict:
    trees = []
    for est in rf.estimators_:
        t = est.tree_
        val = t.value[:, 0, :]
        frac = val[:, 1] / val.sum(axis=1)  # 노드별 피싱 비율 (class_weight 반영된 값)
        trees.append({
            "f": [int(x) if x >= 0 else -1 for x in t.feature],
            "t": [_r(x) for x in t.threshold],
            "l": [int(x) for x in t.children_left],
            "r": [int(x) for x in t.children_right],
            "v": [round(float(x), 6) for x in frac],
        })
    # sklearn: x <= threshold 이면 왼쪽. 입력은 float32 로 바꿔서 비교한다.
    return {"type": "random_forest", "cmp": "le", "features": feature_names, "trees": trees}


def export_xgboost(model, feature_names: list[str]) -> dict:
    booster = model.get_booster()
    raw = json.loads(booster.save_raw("json"))
    learner = raw["learner"]
    base_score = float(str(learner["learner_model_param"]["base_score"]).strip("[]"))
    base_margin = math.log(base_score / (1 - base_score))
    trees = []
    for tr in learner["gradient_booster"]["model"]["trees"]:
        left, right = tr["left_children"], tr["right_children"]
        split_idx, cond, hess = tr["split_indices"], tr["split_conditions"], tr["sum_hessian"]
        n = len(left)
        v = [0.0] * n

        def node_value(i: int) -> float:
            # 잎: split_conditions 에 잎 값이 들어 있다. 내부 노드: 자식 값의 hessian 가중 평균
            if left[i] == -1:
                v[i] = cond[i]
            else:
                a, b = node_value(left[i]), node_value(right[i])
                v[i] = (a * hess[left[i]] + b * hess[right[i]]) / (hess[left[i]] + hess[right[i]])
            return v[i]

        node_value(0)
        trees.append({
            "f": [int(split_idx[i]) if left[i] != -1 else -1 for i in range(n)],
            "t": [float(cond[i]) if left[i] != -1 else 0.0 for i in range(n)],
            "l": [int(x) for x in left],
            "r": [int(x) for x in right],
            "v": [round(float(x), 8) for x in v],
        })
    # xgboost: x < threshold 이면 왼쪽(yes). 결과 = sigmoid(base_margin + 잎 값 합)
    return {"type": "xgboost", "cmp": "lt", "features": feature_names, "base_margin": base_margin, "trees": trees}


def predict_exported(model_json: dict, X: np.ndarray) -> np.ndarray:
    """내보낸 JSON 으로 Python 에서 다시 계산해 본다 (내보내기가 맞는지 테스트용, model.js 와 같은 알고리즘)."""
    X = X.astype(np.float32)
    out = []
    lt = model_json["cmp"] == "lt"
    for row in X:
        total = 0.0
        for tr in model_json["trees"]:
            i = 0
            while tr["f"][i] != -1:
                x = row[tr["f"][i]]
                # xgboost: float32 끼리 비교 / sklearn: float32 입력을 float64 기준값과 비교
                go_left = np.float32(x) < np.float32(tr["t"][i]) if lt else float(x) <= float(tr["t"][i])
                i = tr["l"][i] if go_left else tr["r"][i]
            total += tr["v"][i]
        if model_json["type"] == "xgboost":
            out.append(1 / (1 + math.exp(-(model_json["base_margin"] + total))))
        else:
            out.append(total / len(model_json["trees"]))
    return np.array(out)
