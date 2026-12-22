"""4회차 실험: '경로 있는 정상 URL' 오탐률 줄이기.

3회차 결과: XGBoost 의 경로 있는 정상 URL 오탐률 27.5% (목표 10% 이하).
여기서는 한 번에 하나씩 바꿔 보면서 무엇이 효과가 있는지 확인한다.

  E0 기준      : 3회차와 같은 설정
  E1 가중치    : 경로 있는 정상 URL 을 학습할 때 더 중요하게(가중치 2/4/8)
  E2 특징 빼기 : 경로 길이 계열 특징을 빼 보기
  E3 데이터    : kmack 에서 경로 있는 정상 URL 을 더 가져와 train 에만 추가
  E4 조합      : 효과 있는 것끼리 합치기
  (모든 실험에서) 판단 기준값: 0.5 와, '검증용 데이터에서 경로 있는 정상 URL 오탐률 10%'를 맞추는 값

평가는 늘 같은 데이터로 한다.
  - test (3회차와 같은 73,284개)
  - test 중 경로 있는 정상 URL (6,810개)
  - 실사용 근사 정상 URL (collect_realworld.py, 학습에 안 쓴 사이트들의 실제 페이지 주소)
  - OpenPhish 12/18 피드 300개, 12/21 피드 300개 (학습에 안 쓴 최신 피싱)

기준값을 test 로 고르면 test 점수를 속이는 셈이라, train 의 일부(호스트 단위 20%)를
'검증용'으로 떼어 두고 거기서만 기준값을 고른다.

출력: docs/results/experiments_r4.json
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import GroupShuffleSplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from url_features import FEATURE_NAMES, extract_features, normalize_url, registered_domain, split_url  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DATA = ROOT / "data" / "processed"
RESULTS = ROOT / "docs" / "results"
SEED = 42
TARGET_PATH_FPR = 0.10
EXTRA_KMACK_LEGIT = 100000
PARALLEL_RUNS, JOBS_PER_RUN = 3, 4  # 실험 3개를 동시에, 각각 CPU 코어 4개씩

LENGTH_FEATURES = ["url_length", "path_length", "path_depth", "num_hyphens_path", "num_special_chars", "digit_ratio_url"]


def featurize_urls(urls: list[str]) -> pd.DataFrame:
    norm = [normalize_url(u) for u in urls]
    ok = [u for u in norm if u]
    with Pool() as pool:
        feats = pool.map(extract_features, ok, chunksize=2000)
    rows = [(u, f) for u, f in zip(ok, feats) if f is not None]
    df = pd.DataFrame([f for _, f in rows], columns=FEATURE_NAMES)
    df.insert(0, "url", [u for u, _ in rows])
    df.insert(1, "host", [split_url(u)["host"] for u, _ in rows])
    return df


def cached(name: str, build) -> pd.DataFrame:
    p = DATA / name
    if p.exists():
        return pd.read_csv(p)
    df = build()
    df.to_csv(p, index=False)
    return df


def load_eval_sets(train: pd.DataFrame, test: pd.DataFrame) -> dict:
    sets = {}
    sets["op1218"] = pd.read_csv(DATA / "openphish_test.csv")
    feed = [l.strip() for l in (RAW / "openphish_feed_1221.txt").read_text(encoding="utf-8").splitlines() if l.strip()]
    op2 = cached("openphish_1221_test.csv", lambda: featurize_urls(feed))
    sets["op1221"] = op2[~op2.url.isin(set(sets["op1218"].url))].drop_duplicates("url")
    rw_path = DATA / "realworld_legit.csv"
    if rw_path.exists():
        rw_raw = pd.read_csv(rw_path)
        rw = cached("realworld_legit_features.csv", lambda: featurize_urls(rw_raw.url.tolist()))
        rw = rw[rw.path_length > 1].drop_duplicates("url")
        # 학습 데이터에 나온 사이트는 뺀다 (처음 보는 사이트에서의 성능을 재려고)
        seen = {registered_domain(h) for h in train.host.unique()}
        rw = rw[[registered_domain(h) not in seen for h in rw.host]].copy()
        rw["is_kr"] = rw.host.str.endswith(".kr")
        sets["realworld"] = rw
    return sets


def extra_kmack_legit(df: pd.DataFrame, blocked_hosts: set) -> pd.DataFrame:
    """kmack 정상 URL 중 경로가 있고, 이미 쓴 URL 이 아니고, test/평가 세트 호스트와 겹치지 않는 것."""
    def build():
        km = pd.concat([pd.read_parquet(RAW / "kmack" / f"{s}.parquet") for s in ("train", "valid", "test")])
        km = km[km.label == 0].sample(frac=1, random_state=SEED + 1)
        out = featurize_urls(km.text.head(EXTRA_KMACK_LEGIT * 3).tolist())
        return out
    pool = cached("kmack_extra_legit_pool.csv", build)
    pool = pool[(pool.path_length > 1) & ~pool.url.isin(set(df.url)) & ~pool.host.isin(blocked_hosts)]
    pool = pool.drop_duplicates("url").head(EXTRA_KMACK_LEGIT).copy()
    pool["is_phish"] = 0
    pool["source"] = "kmack_extra"
    return pool


def rates(y, pred) -> dict:
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4), "fpr": round(fp / (fp + tn), 4) if fp + tn else None}


class Experiment:
    def __init__(self, df: pd.DataFrame, eval_sets: dict, trusted: set):
        self.train_all = df[df.split == "train"].reset_index(drop=True)
        self.test = df[df.split == "test"].reset_index(drop=True)
        gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
        fit_i, val_i = next(gss.split(self.train_all, groups=self.train_all.host))
        self.fit = self.train_all.iloc[fit_i].reset_index(drop=True)
        self.val = self.train_all.iloc[val_i].reset_index(drop=True)
        self.eval_sets = eval_sets
        self.trusted = trusted
        self._trusted_cache: dict = {}
        for frame in (self.test, *eval_sets.values()):
            self.is_trusted(frame)
        self.results: dict = {}

    def is_trusted(self, frame) -> np.ndarray:
        # 실험마다 다시 계산하지 않도록 한 번만 계산해 둔다
        if id(frame) not in self._trusted_cache:
            self._trusted_cache[id(frame)] = self._compute_trusted(frame)
        return self._trusted_cache[id(frame)]

    def _compute_trusted(self, frame) -> np.ndarray:
        return np.array([registered_domain(h) in self.trusted for h in frame.host]) & (frame.is_free_hosting.to_numpy() == 0)

    def run(self, name: str, *, weight_path_legit: float = 1.0, drop: list[str] | None = None, extra: pd.DataFrame | None = None,
            params: dict | None = None, keep_model: bool = False) -> dict:
        t0 = time.time()
        feats = [f for f in FEATURE_NAMES if f not in (drop or [])]
        fit = self.fit if extra is None else pd.concat([self.fit, extra], ignore_index=True)
        w = np.where((fit.is_phish == 0) & (fit.path_length > 1), weight_path_legit, 1.0)
        p = dict(n_estimators=300, max_depth=6, learning_rate=0.1, subsample=0.9, colsample_bytree=0.9,
                 eval_metric="logloss", n_jobs=JOBS_PER_RUN, random_state=SEED)
        p.update(params or {})
        model = xgb.XGBClassifier(**p)
        model.fit(fit[feats].to_numpy(np.float32), fit.is_phish.to_numpy(), sample_weight=w)
        prob = lambda frame: model.predict_proba(frame[feats].to_numpy(np.float32))[:, 1]

        # 검증용에서 '경로 있는 정상 URL 오탐률 10%'가 되는 기준값 (test 는 안 봄)
        vpl = self.val[(self.val.is_phish == 0) & (self.val.path_length > 1)]
        thr10 = float(np.quantile(prob(vpl), 1 - TARGET_PATH_FPR))
        thr10 = max(thr10, 0.5)

        te_prob = prob(self.test)
        yte = self.test.is_phish.to_numpy()
        pl_mask = ((self.test.is_phish == 0) & (self.test.path_length > 1)).to_numpy()
        te_trusted = self.is_trusted(self.test)
        out = {"features": len(feats), "weight_path_legit": weight_path_legit, "extra_rows": 0 if extra is None else len(extra),
               "threshold_for_val_path_fpr_10": round(thr10, 4)}
        for tag, thr in (("thr_0.5", 0.5), ("thr_val10", thr10)):
            r = {"test": rates(yte, (te_prob >= thr).astype(int)),
                 "test_path_legit_fpr": round(float((te_prob[pl_mask] >= thr).mean()), 4),
                 "test_path_legit_fpr_by_source": {s: round(float((te_prob[pl_mask & (self.test.source == s).to_numpy()] >= thr).mean()), 4)
                                                   for s in ("hf", "kmack")},
                 "test_with_trusted": rates(yte, ((te_prob >= thr) & ~te_trusted).astype(int)),
                 "test_path_legit_fpr_with_trusted": round(float(((te_prob >= thr) & ~te_trusted)[pl_mask].mean()), 4)}
            for k, frame in self.eval_sets.items():
                pr = prob(frame) >= thr
                if k.startswith("op"):
                    r[f"{k}_recall"] = round(float(pr.mean()), 4)
                    r[f"{k}_recall_with_trusted"] = round(float((pr & ~self.is_trusted(frame)).mean()), 4)
                else:
                    r[f"{k}_fpr"] = round(float(pr.mean()), 4)
                    r[f"{k}_fpr_kr"] = round(float(pr[frame.is_kr.to_numpy()].mean()), 4)
                    r[f"{k}_fpr_with_trusted"] = round(float((pr & ~self.is_trusted(frame)).mean()), 4)
            out[tag] = r
        out["seconds"] = round(time.time() - t0, 1)
        self.results[name] = out
        print(name, json.dumps(out, ensure_ascii=False), flush=True)
        if keep_model:
            self.last_model, self.last_feats, self.last_thr = model, feats, thr10
        return out


def main() -> None:
    df = pd.read_csv(DATA / "dataset.csv")
    test = df[df.split == "test"]
    trusted = set(json.loads((ROOT / "extension" / "data" / "trusted_domains.json").read_text(encoding="utf-8")))
    eval_sets = load_eval_sets(df[df.split == "train"], test)
    blocked = set(test.host) | set().union(*[set(v.host) for v in eval_sets.values()])
    extra = extra_kmack_legit(df, blocked)

    ex = Experiment(df, eval_sets, trusted)
    meta = {"n_fit": len(ex.fit), "n_val": len(ex.val), "n_test": len(ex.test),
            "n_test_path_legit": int(((ex.test.is_phish == 0) & (ex.test.path_length > 1)).sum()),
            "n_eval": {k: len(v) for k, v in eval_sets.items()}, "n_extra_kmack_legit": len(extra),
            "realworld_kr": int(eval_sets["realworld"].is_kr.sum()) if "realworld" in eval_sets else 0}
    print("meta", meta, flush=True)

    runs = [
        ("E0_baseline", {}),
        ("E1_weight_2", dict(weight_path_legit=2)),
        ("E1_weight_4", dict(weight_path_legit=4)),
        ("E1_weight_8", dict(weight_path_legit=8)),
        ("E2_drop_length_features", dict(drop=LENGTH_FEATURES)),
        ("E2_drop_path_length_only", dict(drop=["url_length", "path_length"])),
        ("E3_extra_half", dict(extra=extra.head(len(extra) // 2))),
        ("E3_extra_kmack_legit", dict(extra=extra)),
        ("E4_extra_weight2", dict(extra=extra, weight_path_legit=2)),
        ("E4_extra_weight4", dict(extra=extra, weight_path_legit=4)),
        ("E4_extra_droplen", dict(extra=extra, drop=LENGTH_FEATURES)),
        ("E4_extra_depth8", dict(extra=extra, params=dict(max_depth=8))),
    ]
    with ThreadPoolExecutor(PARALLEL_RUNS) as pool:
        futures = [pool.submit(ex.run, name, **kw) for name, kw in runs]
        for f in futures:
            f.result()
    ex.results = {name: ex.results[name] for name, _ in runs}  # 끝난 순서가 아니라 위 순서대로 저장

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "experiments_r4.json").write_text(json.dumps({"meta": meta, "runs": ex.results}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
