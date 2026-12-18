"""Tranco 상위 도메인으로 '신뢰 도메인 목록'(화이트리스트)을 만든다 → extension/data/trusted_domains.json

오탐(정상 사이트를 위험으로 판단)을 줄이기 위한 장치다. 단,
  - 무료 호스팅(firebaseapp.com, pages.dev 등)과 단축 URL 은 누구나 하위 주소를 만들 수 있으므로 넣지 않는다.
  - 인기 도메인이 해킹당해 피싱 페이지가 올라온 경우는 놓친다 (보고서의 한계에 적음).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from url_features import FREE_HOSTING, SHORTENERS, ends_with_domain, registered_domain  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TOP_N = 10000


def main() -> None:
    tranco = pd.read_csv(ROOT / "data" / "raw" / "tranco" / "top-1m.csv", header=None, names=["rank", "domain"], nrows=TOP_N)
    out, seen = [], set()
    for d in tranco.domain.str.lower():
        reg = registered_domain(d)
        if reg in seen or reg in SHORTENERS:
            continue
        if any(ends_with_domain(reg, f) or ends_with_domain(f, reg) for f in FREE_HOSTING):
            continue  # firebaseapp.com 처럼 무료 호스팅 자체이거나, 그걸 포함하는 상위 도메인(google.com ← sites.google.com)
        seen.add(reg)
        out.append(reg)
    path = ROOT / "extension" / "data" / "trusted_domains.json"
    path.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"{len(out)} domains -> {path} ({path.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
