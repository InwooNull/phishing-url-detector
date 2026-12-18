"""Python(학습 때 쓴 특징 추출)과 JS(확장 프로그램 특징 추출)가 **같은 값**을 내는지 검사한다.
값이 다르면 학습 때와 다른 입력으로 모델이 판단하게 되어 성능 평가가 의미 없어진다.

  python -m pytest ml/tests -q
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml"))
from url_features import FEATURE_NAMES, extract_features  # noqa: E402
from rule_baseline import score_one  # noqa: E402

DATA = ROOT / "data" / "processed"
HAND_PICKED = [
    "https://www.google.com/",
    "https://accounts.google.com/signin/v2?continue=https%3A%2F%2Fmail.google.com",
    "http://192.168.0.1:8080/admin/login.php",
    "https://www.paypa1-secure.com/login/verify?id=1&x=2",
    "https://paypal.com.secure-login.xyz/webscr?cmd=_login",
    "https://user:pass@evil.example.com/@paypal.com",
    "https://xn--80ak6aa92e.com/",
    "https://bit.ly/3abcDEF",
    "https://kervmari-example-cu12.pages.dev/",
    "http://[2001:db8::1]:443/path//redirect",
    "https://www.naver.com/",
    "https://n0nghyup-bank.top/index.html",
    "https://a.b.c.d.example.co.kr/x-y-z/~test_1+2!",
    "http://3232235521/",
]


def run_js(urls: list[str], tmp_path: Path, model: bool = False) -> list:
    f = tmp_path / "urls.json"
    f.write_text(json.dumps(urls), encoding="utf-8")
    cmd = ["node", str(ROOT / "extension" / "tests" / "dump.mjs"), str(f)] + (["--model"] if model else [])
    res = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", check=True)
    return json.loads(res.stdout)


def sample_urls(n: int) -> list[str]:
    urls = list(HAND_PICKED)
    if (DATA / "dataset.csv").exists():
        df = pd.read_csv(DATA / "dataset.csv", usecols=["url", "is_phish"])
        urls += df.groupby("is_phish").sample(n // 2, random_state=0).url.tolist()
    return urls


def test_features_match_js(tmp_path):
    urls = sample_urls(4000)
    js = run_js(urls, tmp_path)
    mismatches = []
    for u, j in zip(urls, js):
        py = extract_features(u)
        assert (py is None) == (j is None), u
        if py is None:
            continue
        for name in FEATURE_NAMES:
            if abs(py[name] - j["features"][name]) > 1e-9:
                mismatches.append((u, name, py[name], j["features"][name]))
        if score_one(py)[0] != j["rule_score"]:
            mismatches.append((u, "rule_score", score_one(py)[0], j["rule_score"]))
    assert not mismatches, mismatches[:10]


@pytest.mark.skipif(not (DATA / "model_parity_sample.csv").exists(), reason="train.py 를 먼저 실행")
def test_model_matches_js(tmp_path):
    sample = pd.read_csv(DATA / "model_parity_sample.csv")
    js = run_js(sample.url.tolist(), tmp_path, model=True)
    js_prob = np.array([r["prob"] for r in js])
    diff = np.abs(js_prob - sample.prob.to_numpy())
    assert diff.max() < 1e-4, f"max diff {diff.max()}"
    # 0.5 기준 판정은 하나도 달라지면 안 된다
    assert ((js_prob >= 0.5) == (sample.prob.to_numpy() >= 0.5)).all()
