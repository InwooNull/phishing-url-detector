"""4회차 실험 2단계: 요즘 실제 페이지 주소를 학습에 넣어 보고, 최종 모델을 고른다.

1단계(experiments_r4.py)에서 알게 된 것
  - 실제 사이트 주소로 재 보니 3회차 설정의 오탐률이 test 보다 훨씬 높았다.
  - 경로 있는 정상 URL 을 학습에 늘리는 것이 가장 효과가 컸다. 대신 재현율이 떨어진다.

고르는 데이터와 채점하는 데이터를 나눈다 (같은 걸로 하면 점수가 부풀려진다).
  - 고르기용: train 에서 떼어 둔 검증용(val), 실제 사이트 주소의 절반(real_dev), OpenPhish 12/18
  - 채점용  : test, 실제 사이트 주소의 나머지 절반(real_final), OpenPhish 12/21

고르는 규칙 (실험 전에 정함)
  val 과 real_dev 양쪽에서 '경로 있는 정상 URL' 오탐률이 10% 이하인 것 중 val F1 이 가장 높은 것.

출력: docs/results/experiments_r4_final.json
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import GroupShuffleSplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from experiments_r4 import DATA, RESULTS, ROOT, SEED, cached, extra_kmack_legit, featurize_urls, load_eval_sets, rates  # noqa: E402
from url_features import FEATURE_NAMES, registered_domain  # noqa: E402

TARGET = 0.10


def reg(frame: pd.DataFrame) -> pd.Series:
    return frame.host.map(registered_domain)


def load_all():
    df = pd.read_csv(DATA / "dataset.csv")
    train, test = df[df.split == "train"], df[df.split == "test"]
    sets = load_eval_sets(train, test)
    rw = sets.pop("realworld").reset_index(drop=True)
    dev_i, fin_i = next(GroupShuffleSplit(n_splits=1, test_size=0.5, random_state=SEED).split(rw, groups=reg(rw)))
    sets["real_dev"], sets["real_final"] = rw.iloc[dev_i], rw.iloc[fin_i]

    kmack = extra_kmack_legit(df, set(test.host) | set(rw.host) | set(sets["op1218"].host) | set(sets["op1221"].host))
    raw = pd.read_csv(DATA / "realworld_train.csv")
    real = cached("realworld_train_features.csv", lambda: featurize_urls(raw.url.tolist())).drop_duplicates("url")
    blocked = set(reg(test)) | set(reg(rw))
    real = real[(real.path_length > 1) & ~reg(real).isin(blocked)].copy()
    real["is_phish"], real["source"] = 0, "commoncrawl"
    return train, test, sets, kmack, real


def fit_model(fit: pd.DataFrame, weights: np.ndarray, jobs: int = 4, **params) -> xgb.XGBClassifier:
    p = dict(n_estimators=300, max_depth=6, learning_rate=0.1, subsample=0.9, colsample_bytree=0.9,
             eval_metric="logloss", n_jobs=jobs, random_state=SEED)
    p.update(params)
    return xgb.XGBClassifier(**p).fit(fit[FEATURE_NAMES].to_numpy(np.float32), fit.is_phish.to_numpy(), sample_weight=weights)


def build_training(base: pd.DataFrame, kmack: pd.DataFrame, real: pd.DataFrame, n_kmack: int, w_real: float):
    parts = [base, kmack.head(n_kmack)] + ([real] if w_real else [])
    fit = pd.concat(parts, ignore_index=True)
    return fit, np.where(fit.source == "commoncrawl", w_real or 1.0, 1.0)


def split_for_selection(train: pd.DataFrame, kmack: pd.DataFrame, real: pd.DataFrame):
    fit_i, val_i = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED).split(train, groups=train.host))
    base, val = train.iloc[fit_i], train.iloc[val_i]
    # 검증용 사이트가 추가 학습 데이터에 섞이면 검증이 쉬워지므로 뺀다
    vh = set(reg(val))
    return base, val, kmack[~reg(kmack).isin(vh)], real[~reg(real).isin(vh)]


def main() -> None:
    train, test, sets, kmack, real = load_all()
    base, val, kmack_f, real_f = split_for_selection(train, kmack, real)
    frames = {"val": val, "test": test, **sets}
    trusted = set(json.loads((ROOT / "extension" / "data" / "trusted_domains.json").read_text(encoding="utf-8")))
    ok = {k: (reg(f).isin(trusted) & (f.is_free_hosting == 0)).to_numpy() for k, f in frames.items()}
    X = {k: f[FEATURE_NAMES].to_numpy(np.float32) for k, f in frames.items()}

    def run(cfg):
        name, n_kmack, w_real, params = cfg
        fit, w = build_training(base, kmack_f, real_f, n_kmack, w_real)
        model = fit_model(fit, w, **params)
        out = {"n_fit": len(fit), "extra_kmack": n_kmack, "real_weight": w_real, "params": params}
        for k, f in frames.items():
            p = model.predict_proba(X[k])[:, 1]
            r = {}
            for tag, hit in (("", p >= 0.5), ("_trusted", (p >= 0.5) & ~ok[k]), ("_danger_trusted", (p >= 0.8) & ~ok[k])):
                if k in ("val", "test"):
                    y = f.is_phish.to_numpy()
                    pl = (y == 0) & (f.path_length > 1).to_numpy()
                    r["all" + tag] = {**rates(y, hit.astype(int)), "path_legit_fpr": round(float(hit[pl].mean()), 4)}
                else:
                    r["rate" + tag] = round(float(hit.mean()), 4)
                    if k.startswith("real"):
                        r["rate_kr" + tag] = round(float(hit[f.is_kr.to_numpy()].mean()), 4)
            out[k] = r
        return name, out

    configs = [("base", 0, 0, {})]
    for nk in (0, 30000, 100000):
        for wr in (1, 3):
            configs.append((f"kmack{nk // 1000}k_real_w{wr}", nk, wr, {}))
    configs += [("kmack0k_real_w1_depth8", 0, 1, {"max_depth": 8}), ("kmack30k_real_w1_depth8", 30000, 1, {"max_depth": 8})]
    with ThreadPoolExecutor(3) as pool:  # 실험 3개를 동시에, 각각 코어 4개
        results = dict(pool.map(run, configs))

    passed = {n: r for n, r in results.items()
              if r["val"]["all"]["path_legit_fpr"] <= TARGET and r["real_dev"]["rate"] <= TARGET}
    best = max(passed, key=lambda n: passed[n]["val"]["all"]["f1"]) if passed else None
    meta = {"n_real_train": len(real), "n_real_train_sites": int(reg(real).nunique()), "n_real_train_kr": int(real.host.str.endswith(".kr").sum()),
            "n_eval": {k: len(f) for k, f in frames.items()},
            "real_final_sites": int(reg(sets["real_final"]).nunique()), "real_final_kr": int(sets["real_final"].is_kr.sum()),
            "passed": list(passed), "selected": best}
    print(meta)
    (RESULTS / "experiments_r4_final.json").write_text(json.dumps({"meta": meta, "runs": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{'':26}| 고르기용 valF1 valPath realdev op18 | 채점용 F1 P R FPR path | real kr | +신뢰목록 real | 위험(0.8) real kr | op21 op21위험")
    for n, r in results.items():
        v, t, d, f = r["val"]["all"], r["test"]["all"], r["real_dev"], r["real_final"]
        print(f"{n:26}| {v['f1']:.3f} {v['path_legit_fpr']:.3f} {d['rate']:.3f} {r['op1218']['rate']:.3f} | {t['f1']:.3f} {t['precision']:.3f} {t['recall']:.3f} {t['fpr']:.3f} {t['path_legit_fpr']:.3f} | "
              f"{f['rate']:.3f} {f['rate_kr']:.3f} | {f['rate_trusted']:.3f} | {f['rate_danger_trusted']:.3f} {f['rate_kr_danger_trusted']:.3f} | {r['op1221']['rate']:.3f} {r['op1221']['rate_danger_trusted']:.3f}")


if __name__ == "__main__":
    main()
