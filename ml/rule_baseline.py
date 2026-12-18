"""규칙 기반 위험도 판단 (AI 모델과 비교할 기준선).

규칙은 extension/data/rules.json 에 있고 확장 프로그램(rules.js)도 같은 파일을 쓴다.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

RULES_PATH = Path(__file__).resolve().parent.parent / "extension" / "data" / "rules.json"
RULES = json.loads(RULES_PATH.read_text(encoding="utf-8"))

OPS = {
    ">=": lambda a, b: a >= b,
    "==": lambda a, b: a == b,
    "<=": lambda a, b: a <= b,
}


def score_one(features: dict) -> tuple[int, list[str]]:
    total, reasons = 0, []
    for r in RULES["rules"]:
        if OPS[r["op"]](features[r["feature"]], r["value"]):
            total += r["points"]
            reasons.append(r["reason"])
    return total, reasons


def score_frame(df: pd.DataFrame) -> np.ndarray:
    """특징 DataFrame 전체에 규칙 점수를 매긴다 (벡터 연산)."""
    total = np.zeros(len(df))
    for r in RULES["rules"]:
        total += np.where(OPS[r["op"]](df[r["feature"]].to_numpy(), r["value"]), r["points"], 0)
    return total
