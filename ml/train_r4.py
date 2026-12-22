"""4회차 최종 모델 학습: experiments_r4_final.py 에서 고른 설정으로 학습하고 확장 프로그램에 넣는다.

3회차 모델(추가 데이터 없음)도 같이 학습해서 같은 데이터로 '전/후'를 비교한다.

검증용으로 떼어 둔 20% 까지 합쳐서 다시 학습(refit_all)해 보니 기존 데이터만 늘고 추가 데이터의
비율이 줄어서 오탐률이 다시 올라갔다. 그래서 실험에서 고른 모델(after)을 그대로 쓴다.
출력
  - extension/model/model.json            : 확장 프로그램이 쓰는 모델
  - docs/results/model_results_r4.json    : 전/후 비교, 기준값별 성능, 오탐·미탐 분석
  - data/processed/model_parity_sample.csv: Python 과 JS 계산이 같은지 확인할 표본
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from experiments_r4 import DATA, RESULTS, ROOT, SEED, rates  # noqa: E402
from experiments_r4_final import build_training, fit_model, load_all, reg, split_for_selection  # noqa: E402
from export_model import export_xgboost  # noqa: E402
from url_features import FEATURE_NAMES  # noqa: E402

N_KMACK, W_REAL = 30000, 1  # experiments_r4_final.json 의 selected = kmack30k_real_w1
WARN, DANGER = 0.5, 0.8     # extension/analyzer.js 의 LEVELS 와 같은 값
MODEL_OUT = ROOT / "extension" / "model" / "model.json"


def main() -> None:
    train, test, sets, kmack, real = load_all()
    chosen = json.loads((RESULTS / "experiments_r4_final.json").read_text(encoding="utf-8"))["meta"]["selected"]
    assert chosen == "kmack30k_real_w1", chosen
    frames = {"test": test, "real_final": sets["real_final"], "op1218": sets["op1218"], "op1221": sets["op1221"]}
    X = {k: f[FEATURE_NAMES].to_numpy(np.float32) for k, f in frames.items()}
    trusted = set(json.loads((ROOT / "extension" / "data" / "trusted_domains.json").read_text(encoding="utf-8")))
    ok = {k: (reg(f).isin(trusted) & (f.is_free_hosting == 0)).to_numpy() for k, f in frames.items()}
    y = test.is_phish.to_numpy()
    pl = (y == 0) & (test.path_length > 1).to_numpy()
    kr = sets["real_final"].is_kr.to_numpy()

    base, _, kmack_f, real_f = split_for_selection(train, kmack, real)
    train_sets = {"before": (train, np.ones(len(train))),
                  "after": build_training(base, kmack_f, real_f, N_KMACK, W_REAL),
                  "refit_all": build_training(train, kmack, real, N_KMACK, W_REAL)}
    with ThreadPoolExecutor(3) as pool:
        models = dict(zip(train_sets, pool.map(lambda t: fit_model(t[0], t[1], jobs=4), train_sets.values())))

    out: dict = {"n_train": {k: len(v[0]) for k, v in train_sets.items()}, "n_eval": {k: len(f) for k, f in frames.items()},
                 "n_test_path_legit": int(pl.sum()), "n_real_final_kr": int(kr.sum()), "models": {}}
    probs = {}
    for name, m in models.items():
        P = probs[name] = {k: m.predict_proba(x)[:, 1] for k, x in X.items()}
        r = {"roc_auc": round(float(roc_auc_score(y, P["test"])), 4)}
        for tag, th in (("warn", WARN), ("danger", DANGER)):
            for suffix, use in (("", False), ("_trusted", True)):
                hit = {k: (P[k] >= th) & ~(ok[k] & use) for k in P}
                r[tag + suffix] = {**rates(y, hit["test"].astype(int)), "path_legit_fpr": round(float(hit["test"][pl].mean()), 4),
                                   "real_fpr": round(float(hit["real_final"].mean()), 4), "real_kr_fpr": round(float(hit["real_final"][kr].mean()), 4),
                                   "op1218_recall": round(float(hit["op1218"].mean()), 4), "op1221_recall": round(float(hit["op1221"].mean()), 4)}
        out["models"][name] = r

    # ---- 남은 오탐·미탐 분석 (최종 모델) ----
    P = probs["after"]
    miss = (y == 1) & (P["test"] < WARN)
    root = (test.path_length <= 1).to_numpy()
    op = pd.concat([sets["op1218"], sets["op1221"]])
    op_p = np.concatenate([P["op1218"], P["op1221"]])
    rf = sets["real_final"]
    buckets = {}
    for lo, hi in ((2, 10), (10, 20), (20, 40), (40, 80), (80, 10**9)):
        k = ((rf.path_length >= lo) & (rf.path_length < hi)).to_numpy()
        buckets[f"{lo}-{hi if hi < 10**9 else ''}"] = {"n": int(k.sum()), **{n: round(float((probs[n]["real_final"][k] >= WARN).mean()), 3) for n in probs}}
    out["error_analysis"] = {
        "test_missed": int(miss.sum()), "test_missed_no_path": int((miss & root).sum()),
        "recall_phish_no_path": round(float((P["test"][(y == 1) & root] >= WARN).mean()), 4),
        "recall_phish_with_path": round(float((P["test"][(y == 1) & ~root] >= WARN).mean()), 4),
        "recall_by_source": {s: round(float((P["test"][(y == 1) & (test.source == s).to_numpy()] >= WARN).mean()), 4) for s in ("phiusiil", "hf", "kmack")},
        "recall_by_source_before": {s: round(float((probs["before"]["test"][(y == 1) & (test.source == s).to_numpy()] >= WARN).mean()), 4) for s in ("phiusiil", "hf", "kmack")},
        "openphish_missed": int((op_p < WARN).sum()), "openphish_missed_no_path": int(((op_p < WARN) & (op.path_length <= 1).to_numpy()).sum()),
        "openphish_missed_free_hosting": int(((op_p < WARN) & (op.is_free_hosting == 1).to_numpy()).sum()),
        "real_fpr_by_path_length": buckets,
    }

    mj = export_xgboost(models["after"], FEATURE_NAMES)
    mj["trained_at"], mj["metrics"] = time.strftime("%Y-%m-%d"), out["models"]["after"]["warn"]
    MODEL_OUT.write_text(json.dumps(mj, separators=(",", ":")), encoding="utf-8")
    out["model_json_kb"] = round(MODEL_OUT.stat().st_size / 1024, 1)
    sample = pd.concat([test.sample(2000, random_state=SEED), op, rf])  # 새 실제 주소(한글 경로 포함)도 확인
    p = models["after"].predict_proba(sample[FEATURE_NAMES].to_numpy(np.float32))[:, 1]
    pd.DataFrame({"url": sample.url, "prob": p}).to_csv(DATA / "model_parity_sample.csv", index=False)
    (RESULTS / "model_results_r4.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, r in out["models"].items():
        for tag in ("warn", "warn_trusted", "danger_trusted"):
            print(name, tag, r[tag])
    print(json.dumps(out["error_analysis"], ensure_ascii=False))
    fp = rf.assign(p=P["real_final"])
    print(fp[fp.p >= DANGER].url.str[:110].to_string(index=False))


if __name__ == "__main__":
    main()
