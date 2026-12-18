"""공개 데이터셋을 모아서 같은 기준으로 정리하고 특징을 뽑는다.

입력 (data/raw/, git 에 올리지 않음 — README 의 다운로드 방법 참고)
  - phiusiil/PhiUSIIL_Phishing_URL_Dataset.csv  (UCI, label: 1=정상, 0=피싱)
  - hf/train.parquet, hf/test.parquet            (Hugging Face pirocheto/phishing-url, status: legitimate/phishing)
  - tranco/top-1m.csv                            (Tranco 상위 도메인, 정상으로 사용)
  - openphish_feed.txt                           (OpenPhish 최신 피드 → 학습에 안 쓰고 외부 테스트용)

출력 (data/processed/)
  - dataset.csv        : url, is_phish, source, host, split(train/test), 특징들
  - openphish_test.csv : 외부 테스트셋 (특징 포함)
  - docs/results/data_stats.json : 데이터 통계 (보고서용)

URL 은 문자열로만 다루고 절대 접속하지 않는다.
"""
from __future__ import annotations

import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from url_features import FEATURE_NAMES, extract_features, normalize_url, split_url  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
RESULTS = ROOT / "docs" / "results"
SEED = 42
TRANCO_SAMPLE = 30000  # Tranco 상위 10만 개 중 무작위 3만 개
KMACK_PER_LABEL = 50000  # kmack/Phishing_urls 에서 정상·악성 각 5만 개


def load_sources() -> pd.DataFrame:
    frames = []

    phi = pd.read_csv(RAW / "phiusiil" / "PhiUSIIL_Phishing_URL_Dataset.csv", usecols=["URL", "label"])
    frames.append(pd.DataFrame({"url": phi.URL, "is_phish": 1 - phi.label, "source": "phiusiil"}))

    hf = pd.concat([pd.read_parquet(RAW / "hf" / f, columns=["url", "status"]) for f in ("train.parquet", "test.parquet")])
    frames.append(pd.DataFrame({"url": hf.url, "is_phish": (hf.status == "phishing").astype(int), "source": "hf"}))

    # 2차 추가: 경로가 있는 정상 URL(기사·문서 페이지 등)이 많은 데이터셋. 1차 학습에서
    # '경로 있는 정상 URL' 오탐률이 27~70% 로 나와서 추가했다. (label: 1=악성, 0=정상, 스킴 없음)
    km = pd.concat([pd.read_parquet(RAW / "kmack" / f"{s}.parquet") for s in ("train", "valid", "test")])
    km = km.groupby("label", group_keys=False).sample(KMACK_PER_LABEL, random_state=SEED)
    frames.append(pd.DataFrame({"url": km.text, "is_phish": km.label, "source": "kmack"}))

    tranco = pd.read_csv(RAW / "tranco" / "top-1m.csv", header=None, names=["rank", "domain"], nrows=100000)
    tranco = tranco.sample(TRANCO_SAMPLE, random_state=SEED)
    # PhiUSIIL 정상 URL 은 전부 "https://www.도메인" 이라 www 없는 형태를 보충한다
    frames.append(pd.DataFrame({"url": "https://" + tranco.domain + "/", "is_phish": 0, "source": "tranco"}))

    return pd.concat(frames, ignore_index=True)


def featurize(df: pd.DataFrame) -> pd.DataFrame:
    # URL 이 수십만 개라 CPU 코어 여러 개로 나눠서 계산한다
    with Pool() as pool:
        feats = pool.map(extract_features, df.url.tolist(), chunksize=2000)
    ok = [f is not None for f in feats]
    df = df[ok].reset_index(drop=True)
    fdf = pd.DataFrame([f for f in feats if f is not None], columns=FEATURE_NAMES)
    return pd.concat([df, fdf], axis=1)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    stats: dict = {}

    df = load_sources()
    stats["raw_rows"] = df.groupby("source").size().to_dict()

    df["url"] = df.url.astype(str).map(normalize_url)
    stats["dropped_unparseable"] = int(df.url.isna().sum())
    df = df.dropna(subset=["url"])

    # 같은 URL 이 정상/피싱 양쪽에 있으면 판단할 수 없으니 버리고, 나머지 중복은 하나만 남긴다
    label_counts = df.groupby("url").is_phish.nunique()
    conflict = set(label_counts[label_counts > 1].index)
    stats["label_conflict_urls"] = len(conflict)
    df = df[~df.url.isin(conflict)]
    before = len(df)
    df = df.drop_duplicates(subset=["url"]).reset_index(drop=True)
    stats["dropped_duplicates"] = before - len(df)

    # 외부 테스트셋 (OpenPhish). 학습 데이터에 같은 URL 이 있으면 학습 쪽에서 뺀다.
    feed = [line.strip() for line in (RAW / "openphish_feed.txt").read_text(encoding="utf-8").splitlines() if line.strip()]
    op = pd.DataFrame({"url": [normalize_url(u) for u in feed], "is_phish": 1, "source": "openphish"}).dropna()
    op = op.drop_duplicates(subset=["url"]).reset_index(drop=True)
    df = df[~df.url.isin(set(op.url))].reset_index(drop=True)

    df["host"] = df.url.map(lambda u: split_url(u)["host"])
    op["host"] = op.url.map(lambda u: split_url(u)["host"])
    stats["openphish_hosts_seen_in_train"] = int(op.host.isin(set(df.host)).sum())

    print("특징 추출 중...", len(df), "개")
    df = featurize(df)
    op = featurize(op)

    # 같은 호스트의 URL 이 train/test 에 나뉘어 들어가면 점수가 부풀려지므로 호스트 단위로 나눈다
    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
    train_idx, test_idx = next(gss.split(df, df.is_phish, groups=df.host))
    df["split"] = "train"
    df.loc[test_idx, "split"] = "test"

    df.to_csv(OUT / "dataset.csv", index=False)
    op.to_csv(OUT / "openphish_test.csv", index=False)

    stats["final_rows"] = int(len(df))
    stats["final_by_source_label"] = {f"{s}/{'phish' if l else 'legit'}": int(n) for (s, l), n in df.groupby(["source", "is_phish"]).size().items()}
    stats["final_label_counts"] = {"legit": int((df.is_phish == 0).sum()), "phish": int((df.is_phish == 1).sum())}
    stats["split_counts"] = {k: {"legit": int((g.is_phish == 0).sum()), "phish": int((g.is_phish == 1).sum())} for k, g in df.groupby("split")}
    stats["openphish_rows"] = int(len(op))
    stats["legit_with_path_ratio"] = {s: round(float((g[g.is_phish == 0].path_length > 1).mean()), 3) for s, g in df.groupby("source") if (g.is_phish == 0).any()}
    stats["phish_with_path_ratio"] = {s: round(float((g[g.is_phish == 1].path_length > 1).mean()), 3) for s, g in df.groupby("source") if (g.is_phish == 1).any()}
    (RESULTS / "data_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
