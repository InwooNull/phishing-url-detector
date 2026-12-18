"""규칙 baseline + Logistic Regression / Random Forest / XGBoost 를 학습·비교하고
가장 나은 모델을 확장 프로그램용 JSON 으로 내보낸다.

평가 기준: 정확도, 정밀도, 재현율, F1, ROC-AUC, 그리고 **오탐률(FPR)**.
오탐률은 세 군데에서 따로 잰다.
  1) 전체 test
  2) test 중 '경로가 있는 정상 URL' (실제 브라우징과 가장 비슷한 정상 URL. 데이터 편향 확인용)
  3) OpenPhish 최신 피드 (학습에 안 쓴 외부 피싱 URL) → 재현율만
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score, confusion_matrix
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from url_features import FEATURE_NAMES, registered_domain  # noqa: E402
from rule_baseline import RULES, score_frame  # noqa: E402
from export_model import export_forest, export_xgboost  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "processed"
RESULTS = ROOT / "docs" / "results"
MODEL_OUT = ROOT / "extension" / "model" / "model.json"
SEED = 42


def metrics(y, pred, prob=None) -> dict:
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    m = {
        "accuracy": accuracy_score(y, pred),
        "precision": precision_score(y, pred, zero_division=0),
        "recall": recall_score(y, pred, zero_division=0),
        "f1": f1_score(y, pred, zero_division=0),
        "fpr": fp / (fp + tn) if (fp + tn) else float("nan"),
        "tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn),
    }
    if prob is not None and len(set(y)) == 2:
        m["roc_auc"] = roc_auc_score(y, prob)
    return {k: (round(float(v), 4) if isinstance(v, float) else v) for k, v in m.items()}


def make_models() -> dict:
    return {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")),
        # 확장 프로그램에 넣을 거라 크기를 제한한다 (트리 수·깊이)
        "random_forest": RandomForestClassifier(n_estimators=60, max_depth=14, min_samples_leaf=5,
                                                class_weight="balanced", n_jobs=-1, random_state=SEED),
        "xgboost": xgb.XGBClassifier(n_estimators=300, max_depth=6, learning_rate=0.1, subsample=0.9,
                                     colsample_bytree=0.9, eval_metric="logloss", n_jobs=-1, random_state=SEED),
    }


def main() -> None:
    df = pd.read_csv(DATA / "dataset.csv")
    op = pd.read_csv(DATA / "openphish_test.csv")
    train, test = df[df.split == "train"], df[df.split == "test"]
    Xtr, ytr = train[FEATURE_NAMES].to_numpy(np.float32), train.is_phish.to_numpy()
    Xte, yte = test[FEATURE_NAMES].to_numpy(np.float32), test.is_phish.to_numpy()
    Xop = op[FEATURE_NAMES].to_numpy(np.float32)
    path_legit = test[(test.is_phish == 0) & (test.path_length > 1)]
    Xpl = path_legit[FEATURE_NAMES].to_numpy(np.float32)

    # 확장 프로그램처럼 '신뢰 도메인 목록'에 있으면 무조건 안전으로 처리했을 때도 평가한다
    trusted = set(json.loads((ROOT / "extension" / "data" / "trusted_domains.json").read_text(encoding="utf-8")))
    def is_trusted(frame: pd.DataFrame) -> np.ndarray:
        return np.array([registered_domain(h) in trusted for h in frame.host]) & (frame.is_free_hosting.to_numpy() == 0)
    te_trusted, pl_trusted, op_trusted = is_trusted(test), is_trusted(path_legit), is_trusted(op)

    results: dict = {"n_train": int(len(train)), "n_test": int(len(test)), "n_openphish": int(len(op)),
                     "n_test_legit_with_path": int(len(path_legit)),
                     "n_test_legit_with_path_by_source": path_legit.source.value_counts().to_dict(),
                     "trusted_list_hits": {"test_legit": int(te_trusted[yte == 0].sum()), "test_phish": int(te_trusted[yte == 1].sum()),
                                           "openphish": int(op_trusted.sum())},
                     "models": {}}

    # ---- 규칙 baseline: 임계값별로 ----
    for th in (RULES["threshold_warn"], 3, RULES["threshold_danger"]):
        name = f"rule_baseline(score>={th})"
        s_te = score_frame(test)
        results["models"][name] = {
            "test": metrics(yte, (s_te >= th).astype(int)),
            "legit_with_path_fpr": round(float((score_frame(path_legit) >= th).mean()), 4),
            "openphish_recall": round(float((score_frame(op) >= th).mean()), 4),
        }

    # ---- ML 모델: 5-fold 교차검증(호스트 단위) + test 평가 ----
    groups = train.host.to_numpy()
    fitted = {}
    for name, model in make_models().items():
        t0 = time.time()
        cv_f1, cv_fpr = [], []
        for tr_i, va_i in GroupKFold(n_splits=5).split(Xtr, ytr, groups):
            mdl = make_models()[name]
            mdl.fit(Xtr[tr_i], ytr[tr_i])
            p = mdl.predict(Xtr[va_i])
            mm = metrics(ytr[va_i], p)
            cv_f1.append(mm["f1"]); cv_fpr.append(mm["fpr"])
        model.fit(Xtr, ytr)
        fitted[name] = model
        prob_te = model.predict_proba(Xte)[:, 1]
        prob_pl = model.predict_proba(Xpl)[:, 1]
        results["models"][name] = {
            "legit_with_path_fpr_by_source": {s: round(float((prob_pl[(path_legit.source == s).to_numpy()] >= 0.5).mean()), 4)
                                              for s in sorted(path_legit.source.unique())},
            # 신뢰 도메인 목록(Tranco 상위)을 먼저 적용했을 때 (확장 프로그램 실제 동작과 같음)
            "test_with_trusted_list": metrics(yte, ((prob_te >= 0.5) & ~te_trusted).astype(int)),
            "legit_with_path_fpr_with_trusted_list": round(float(((prob_pl >= 0.5) & ~pl_trusted).mean()), 4),
            "openphish_recall_with_trusted_list": round(float(((model.predict_proba(Xop)[:, 1] >= 0.5) & ~op_trusted).mean()), 4),
            "cv_f1_mean": round(float(np.mean(cv_f1)), 4), "cv_f1_std": round(float(np.std(cv_f1)), 4),
            "cv_fpr_mean": round(float(np.mean(cv_fpr)), 4),
            "test": metrics(yte, (prob_te >= 0.5).astype(int), prob_te),
            "legit_with_path_fpr": round(float((model.predict_proba(Xpl)[:, 1] >= 0.5).mean()), 4),
            "openphish_recall": round(float((model.predict_proba(Xop)[:, 1] >= 0.5).mean()), 4),
            "train_seconds": round(time.time() - t0, 1),
        }
        print(name, json.dumps(results["models"][name], ensure_ascii=False))

    # ---- 특징 중요도 (보고서용) ----
    rf, xg = fitted["random_forest"], fitted["xgboost"]
    results["feature_importance"] = {
        "random_forest": dict(sorted(zip(FEATURE_NAMES, map(lambda v: round(float(v), 4), rf.feature_importances_)), key=lambda kv: -kv[1])),
        "xgboost_gain": dict(sorted(((k, round(float(v), 2)) for k, v in xg.get_booster().get_score(importance_type="gain").items()), key=lambda kv: -kv[1])),
    }
    lr = fitted["logistic_regression"][-1]
    results["lr_coefficients"] = dict(sorted(zip(FEATURE_NAMES, map(lambda v: round(float(v), 4), lr.coef_[0])), key=lambda kv: -abs(kv[1])))

    # ---- 확장 프로그램에 넣을 모델 고르기 ----
    # 기준: 경로 있는 정상 URL 오탐률 + 전체 오탐률이 낮고 F1 이 높은 것. 점수 = F1 - (FPR + 경로정상FPR)
    ml_names = list(make_models())
    def pick_score(n):
        r = results["models"][n]
        return r["test"]["f1"] - r["test"]["fpr"] - r["legit_with_path_fpr"]
    best = max(ml_names, key=pick_score)
    results["selected_model"] = best
    results["selection_rule"] = "F1 - FPR(test) - FPR(경로 있는 정상 URL) 가 가장 큰 모델"

    MODEL_OUT.parent.mkdir(parents=True, exist_ok=True)
    if best == "xgboost":
        model_json = export_xgboost(fitted[best], FEATURE_NAMES)
    elif best == "random_forest":
        model_json = export_forest(fitted[best], FEATURE_NAMES)
    else:
        pipe = fitted[best]
        sc, lr = pipe[0], pipe[-1]
        model_json = {"type": "logistic", "features": FEATURE_NAMES, "mean": sc.mean_.tolist(), "scale": sc.scale_.tolist(),
                      "coef": lr.coef_[0].tolist(), "intercept": float(lr.intercept_[0])}
    model_json["trained_at"] = time.strftime("%Y-%m-%d")
    model_json["metrics"] = results["models"][best]["test"]
    MODEL_OUT.write_text(json.dumps(model_json, separators=(",", ":")), encoding="utf-8")
    results["model_json_kb"] = round(MODEL_OUT.stat().st_size / 1024, 1)

    # JS 쪽 모델 계산이 Python 과 같은지 확인할 표본 (test 에서 2000개 + OpenPhish 전부)
    sample = pd.concat([test.sample(2000, random_state=SEED), op])
    sample_prob = fitted[best].predict_proba(sample[FEATURE_NAMES].to_numpy(np.float32))[:, 1]
    pd.DataFrame({"url": sample.url, "prob": sample_prob}).to_csv(DATA / "model_parity_sample.csv", index=False)

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "model_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("selected:", best, "model.json KB:", results["model_json_kb"])


if __name__ == "__main__":
    main()
