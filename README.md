# AI 기반 피싱 URL 탐지 Chrome 확장 프로그램

ASC(숭실대 해킹 소모임) 2026 개인 프로젝트 — 송인우 (team03_01)

접속한 페이지의 **URL 문자열만** 분석해 피싱 위험도와 판단 근거를 보여주는 Chrome 확장 프로그램입니다.
페이지 내용을 받아오지 않고, 분석은 전부 브라우저 안에서 이뤄져 외부로 URL을 보내지 않습니다.

- 아이콘 배지: `OK`(안전) / `주의` / `위험`
- 팝업: 피싱 확률, 위험 단계, 판단 근거 3개, "이 사이트 신뢰하기" 버튼
- 판단 순서: 사용자 신뢰 목록 → Tranco 상위 도메인 목록 → AI 모델(XGBoost)

## 폴더 구조

```
phishing-url-detector/
├── extension/                 # Chrome 확장 프로그램 (Manifest V3)
│   ├── manifest.json
│   ├── background.js          # 서비스 워커: 탭 URL 변경 감지 → 분석 → 배지 표시
│   ├── analyzer.js            # URL 하나 분석 (신뢰 목록 → 모델 → 근거)
│   ├── features.js            # URL 특징 28개 추출 (ml/url_features.py 와 같은 값)
│   ├── model.js               # 트리 모델 계산 + 판단 근거(기여도) 계산
│   ├── rules.js / reasons.js  # 규칙 기반 baseline / 근거 문장
│   ├── data/                  # lists.json(브랜드·단축URL 등), rules.json, trusted_domains.json
│   ├── model/model.json       # 학습된 XGBoost 모델 (JSON)
│   ├── popup/                 # 팝업 UI
│   └── tests/                 # dump.mjs(테스트용), preview.html(팝업 미리보기)
├── ml/
│   ├── url_features.py        # 특징 추출 (Python)
│   ├── prepare_data.py        # 데이터셋 정리 + 특징 추출
│   ├── rule_baseline.py       # 규칙 기반 판단
│   ├── train.py               # LR / RF / XGBoost 학습·비교, 모델 내보내기
│   ├── export_model.py        # 트리 모델 → JSON
│   ├── build_trusted_list.py  # Tranco 상위 도메인 → 신뢰 목록
│   └── tests/                 # 단위 테스트, Python↔JS 일치 테스트
├── data/                      # 원본·가공 데이터 (git 에 올리지 않음)
└── docs/
    ├── reports/               # 회차별 진행 보고서
    └── results/               # 데이터 통계, 모델 평가 결과 (JSON)
```

## 설치 (개발자 모드)

1. Chrome 에서 `chrome://extensions` 를 연다.
2. 오른쪽 위 **개발자 모드**를 켠다.
3. **압축해제된 확장 프로그램을 로드합니다** → `extension/` 폴더 선택.

권한은 `tabs`(탭 주소 읽기), `webNavigation`(페이지 접속 직전에 주소 받기), `storage`(결과·신뢰 목록 저장)만 씁니다.
페이지 내용을 읽는 사이트 접근 권한은 요청하지 않습니다.

| 위험 (브랜드 사칭) | 안전 |
|---|---|
| ![위험](docs/screenshots/popup_danger.png) | ![안전](docs/screenshots/popup_safe.png) |

### 실제 Chrome 자동 테스트

평소 프로필과 분리된 테스트용 프로필로 Chrome 을 띄워 확장 프로그램을 설치하고, 배지·팝업·서비스 워커 재시작 동작을 확인합니다.
피싱처럼 보이는 테스트 주소는 접속되지 않는 주소(`.invalid`, `192.0.2.x`)만 씁니다.

```bash
node extension/tests/chrome_e2e.mjs "C:/Program Files/Google/Chrome/Application/chrome.exe" <extension 폴더 절대경로> <임시 프로필 폴더> <결과 폴더>
```

## 데이터 준비와 학습

데이터는 용량·재배포 조건 때문에 레포에 넣지 않았습니다. 아래 파일을 `data/raw/` 에 받습니다.

| 경로 | 출처 |
|---|---|
| `data/raw/phiusiil/PhiUSIIL_Phishing_URL_Dataset.csv` | UCI PhiUSIIL Phishing URL Dataset (https://archive.ics.uci.edu/dataset/967) |
| `data/raw/hf/{train,test}.parquet` | Hugging Face `pirocheto/phishing-url` |
| `data/raw/kmack/{train,valid,test}.parquet` | Hugging Face `kmack/Phishing_urls` |
| `data/raw/tranco/top-1m.csv` | Tranco 상위 100만 도메인 (https://tranco-list.eu) |
| `data/raw/openphish_feed.txt` | OpenPhish 공개 피드 (https://openphish.com/feed.txt) — 외부 테스트용 |

```bash
pip install -r ml/requirements.txt
python ml/build_trusted_list.py   # 신뢰 도메인 목록
python ml/prepare_data.py         # 데이터 정리 + 특징 추출 (data/processed/)
python ml/train.py                # 학습·비교 → extension/model/model.json, docs/results/
python -m pytest ml/tests -q      # 단위 테스트 + Python↔JS 일치 테스트 (Node.js 필요)
```

> 피싱 URL 은 문자열로만 다루고 실제로 접속하지 않습니다.

## 현재 성능 (2차 학습, test 73,284개 / 호스트 단위 분리)

| 모델 | F1 | 정밀도 | 재현율 | 오탐률 | 경로 있는 정상 URL 오탐률 | OpenPhish 재현율 |
|---|---|---|---|---|---|---|
| 규칙 baseline (점수≥2) | 0.520 | 0.925 | 0.362 | 2.0% | 9.1% | 73.3% |
| Logistic Regression | 0.805 | 0.815 | 0.794 | 12.5% | 56.3% | 85.3% |
| Random Forest | 0.820 | 0.844 | 0.797 | 10.3% | 42.8% | 96.7% |
| **XGBoost (사용 중)** | **0.910** | **0.900** | **0.919** | **7.1%** | **27.5%** | **92.3%** |

자세한 수치는 `docs/results/model_results.json`, 한계와 개선 계획은 `docs/reports/` 참고.

## 알려진 한계

- 경로가 있는 정상 URL(블로그 글, 문서 페이지 등)의 오탐률이 아직 높다 (모델만 27.5%, 신뢰 목록 적용 시 23.0%).
  학습 데이터의 정상 URL 대부분이 홈페이지 주소라서 생기는 편향이다.
- 신뢰 도메인 목록에 있는 사이트(예: 인기 사이트가 해킹당해 올라온 피싱 페이지)는 탐지하지 못한다.
- 등록 도메인 계산은 완전한 Public Suffix List 대신 자주 쓰는 접미사 목록만 쓴다.
