# [제 3차 개인 프로젝트 진행 보고서] ASC 개인 프로젝트 3회차

- **작성자:** 송인우 (team03_01)
- **활동 기간:** 2026. 11. 23. ~ 2026. 11. 29.

## 프로젝트 진행 현황

- **이번 회차 목표:**
  1. Logistic Regression / Random Forest / XGBoost 학습·비교 (오탐률 중점)
  2. '경로 있는 정상 URL' 오탐률을 따로 측정해 데이터 편향 영향 확인
  3. 모델 연결 방식 결정 (브라우저 안에서 실행 vs 로컬 API 서버)
  4. JS 특징 추출 구현 + Python과 값이 같은지 자동 테스트
  5. 팝업에 판단 근거 3개 표시
- **현재 진행률:** 65% (전체 일정 대비)
- **주요 달성 사항:**
  - 모델 3종 비교 후 XGBoost 선택 (F1 0.910, ROC-AUC 0.977, 새 피싱 URL 재현율 92.3%)
  - 모델을 JSON으로 내보내 **브라우저 안에서 직접 계산**하도록 확장 프로그램에 연결 (외부 서버 없음, URL 1개 분석 평균 0.76ms)
  - Python ↔ JS 특징값·모델 출력 일치 자동 테스트 작성. 이 테스트로 JS 모델 계산 버그를 찾아서 고침
  - 팝업에 피싱 확률, 위험 단계, 판단 근거 3개, "이 사이트 신뢰하기" 버튼 구현
  - 실제 Chrome(159)에 설치해 배지·팝업·서비스 워커 재시작 동작을 자동 테스트로 확인하고, 그 과정에서 찾은 문제 2개 수정
  - 데이터 편향 문제를 수치로 확인: 경로 있는 정상 URL 오탐률 27.5% (미해결)

## 수행 내역

- **수행 작업:**
  1. **모델 학습·비교 1차** (`ml/train.py`)
     - 2회차 데이터(train 220,532 / test 55,407)로 세 모델 학습. 학습 데이터 안에서 호스트 단위 5-fold 교차검증, 그다음 test로 평가
     - 평가 지표: 정확도, 정밀도, 재현율, F1, ROC-AUC, 오탐률(FPR). 오탐률은 세 군데로 나눠 측정: ① 전체 test ② test 중 **경로 있는 정상 URL**(실제 브라우징 환경에 가장 가까운 정상 URL) ③ OpenPhish 외부 테스트셋 재현율

     | 1차 | F1 | 오탐률 | 경로 있는 정상 URL 오탐률 (629개) | OpenPhish 재현율 |
     |---|---|---|---|---|
     | Logistic Regression | 0.951 | 3.2% | 69.6% | 93.7% |
     | Random Forest | 0.848 | 3.2% | 52.5% | 96.7% |
     | XGBoost | 0.973 | 1.4% | 27.2% | 97.3% |

     → 전체 점수는 높지만 블로그 글이나 문서 페이지 같은 정상 URL을 27~70% 확률로 피싱이라 판단. 2회차에 걱정했던 데이터 편향이 그대로 나타남
  2. **데이터 보강 후 2차 학습**
     - 경로 있는 정상 URL(뉴스 기사, 위키백과 문서 등)이 68% 들어 있는 Hugging Face `kmack/Phishing_urls`에서 정상·악성 각 5만 개를 추가
     - 최종 371,742개 (정상 218,832 / 피싱 152,910), train 298,458 / test 73,284

     | 2차 | 정밀도 | 재현율 | F1 | 오탐률 | 경로 있는 정상 URL 오탐률 (6,810개) | OpenPhish 재현율 |
     |---|---|---|---|---|---|---|
     | 규칙 baseline (점수 ≥ 2) | 0.925 | 0.362 | 0.520 | 2.0% | 9.1% | 73.3% |
     | Logistic Regression | 0.815 | 0.794 | 0.805 | 12.5% | 56.3% | 85.3% |
     | Random Forest | 0.844 | 0.797 | 0.820 | 10.3% | 42.8% | 96.7% |
     | **XGBoost** | **0.900** | **0.919** | **0.910** | **7.1%** | **27.5%** | **92.3%** |

     - XGBoost: 교차검증 F1 0.904 ± 0.004, ROC-AUC 0.977
     - 1차와 2차는 test 데이터가 달라서 숫자를 바로 비교할 수 없다. 2차 test에 어려운 정상 URL이 훨씬 많이 들어가 전체 점수가 내려갔고, 경로 있는 정상 URL 오탐률은 27.2% → 27.5%로 **개선되지 않았다**
     - 선택 기준을 "F1 − 오탐률 − 경로 있는 정상 URL 오탐률"로 정했고, 1·2차 모두 XGBoost가 가장 좋아서 XGBoost를 확장 프로그램에 넣음
     - XGBoost가 많이 쓴 특징(gain 기준): 의심 TLD, 서브도메인 수, 무료 호스팅, 경로 길이, 경로 하이픈 수
  3. **모델 연결 방식 결정 → 브라우저 안에서 실행**
     - 로컬 API 서버는 사용자가 Python 서버를 따로 켜 둬야 해서 확장 프로그램으로 쓰기 불편하다고 판단
     - ONNX Runtime Web / TensorFlow.js 대신 트리 구조를 직접 JSON으로 내보냄(`ml/export_model.py`). 트리 모델은 "값 비교 → 왼쪽/오른쪽"만 반복하면 돼서 JS 60줄 정도로 계산할 수 있고(`extension/model.js`), 수 MB짜리 라이브러리를 넣지 않아도 됨
     - 모델 파일 717KB, 확장 프로그램 전체 약 1MB. URL 1개 분석 평균 0.76ms, 상위 1%도 2.2ms (Node.js에서 5,000개 측정)
  4. **JS 특징 추출 + 일치 테스트**
     - `extension/features.js`: Python 특징 추출을 그대로 옮김. 목록 파일(`lists.json`)과 규칙 파일(`rules.json`)은 양쪽이 같은 파일을 읽음
     - `ml/tests/test_parity.py`: 같은 URL을 Python과 Node.js에 넣고 결과를 비교
       - 특징값: 데이터셋 4,000개 + 직접 고른 까다로운 URL 14개(IPv6, `@` 포함, 퓨니코드, 정수형 IP 등) → 28개 특징과 규칙 점수가 전부 일치
       - 모델 출력: test 2,000개 + OpenPhish 300개 → JS 확률과 XGBoost 원본 확률의 차이 0.0001 미만, 0.5 기준 판정이 바뀐 URL 0개
  5. **판단 근거 표시**
     - 트리를 따라 내려가면서 점수가 바뀐 만큼을 그 분기에 쓰인 특징의 몫으로 더하는 방식(Saabas 방식)으로 특징별 기여도를 계산하고, 피싱 쪽으로 가장 크게 민 특징 3개를 문장으로 보여줌
     - 모델 기여도 순위에서는 밀리지만 사람이 보기에 확실한 신호(IP 주소, 브랜드 사칭, 타이포스쿼팅, `@`, 무료 호스팅)는 근거 맨 앞에 오게 조정
     - 안전으로 판단한 경우에는 "안전하다고 본 이유"를 보여줌
  6. **오탐 줄이기 장치**
     - 신뢰 도메인 목록: Tranco 상위 1만 개에서 등록 도메인 9,822개 추출. 누구나 하위 주소를 만들 수 있는 무료 호스팅·단축 URL 서비스는 제외(`ml/build_trusted_list.py`)
     - 사용자 신뢰 목록: 팝업의 "이 사이트 신뢰하기" 버튼, `chrome.storage.sync`에 저장
     - 판단 순서: 사용자 신뢰 목록 → 신뢰 도메인 목록 → 모델
     - 효과(XGBoost): 경로 있는 정상 URL 오탐률 27.5% → 23.0%, 전체 오탐률 7.1% → 5.7%. 대신 test 피싱 중 1,602개가 신뢰 도메인 위에 있어서 재현율이 0.919 → 0.874로 내려감
  7. **실제 Chrome 설치 테스트** (`extension/tests/chrome_e2e.mjs`)
     - 평소 쓰는 프로필과 분리된 테스트용 프로필로 Chrome을 띄우고, Chrome DevTools Protocol(`Extensions.loadUnpacked`)로 확장 프로그램을 설치. Chrome 137부터는 명령줄 `--load-extension` 옵션이 막혀 있어서 이 방법을 씀
     - 탭을 여러 개 열고 서비스 워커 안에서 배지 글자와 저장된 분석 결과를 읽어 확인. 서비스 워커를 강제로 종료한 뒤 새 주소로 이동했을 때 다시 깨어나 분석하는지도 확인
     - 팝업을 `chrome.action.openPopup()`으로 열어 화면 캡처
     - 피싱처럼 보이는 테스트 주소는 실제로 접속되지 않는 주소만 사용 (`.invalid` 도메인, 문서용 IP `192.0.2.x`)
     - 이 테스트에서 문제 2개를 찾아 고침 (아래 이슈 6)
- **산출물 링크:**
  - GitHub 레포: https://github.com/InwooNull/phishing-url-detector
  - 커밋: [49bc064 모델 학습·비교와 JSON 내보내기](https://github.com/InwooNull/phishing-url-detector/commit/49bc064), [a333a25 확장 프로그램: 분석, 배지, 팝업, 판단 근거](https://github.com/InwooNull/phishing-url-detector/commit/a333a25), [ba657a1 실제 Chrome 설치 테스트, 로딩 중인 페이지 분석](https://github.com/InwooNull/phishing-url-detector/commit/ba657a1)
  - 학습·비교: [ml/train.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/train.py) / 모델 내보내기: [ml/export_model.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/export_model.py) / 확장 프로그램 모델 계산: [extension/model.js](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/model.js), [extension/analyzer.js](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/analyzer.js)
  - 일치 테스트: [ml/tests/test_parity.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/tests/test_parity.py), [extension/tests/dump.mjs](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/tests/dump.mjs)
  - 평가 결과: [model_results_v1.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/model_results_v1.json)(1차), [model_results.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/model_results.json)(2차)
  - 팝업 미리보기(개발용): `extension/tests/preview.html?url=<URL>`
  - 실제 Chrome 설치 테스트: [extension/tests/chrome_e2e.mjs](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/tests/chrome_e2e.mjs), 팝업 캡처: [docs/screenshots/](https://github.com/InwooNull/phishing-url-detector/tree/main/docs/screenshots)
- **검증/확인 내용:**
  - `pytest` 10개 전부 통과 (특징 단위 테스트 8개 + Python↔JS 특징 일치 + 모델 출력 일치)
  - 팝업 미리보기 페이지(크롬 API를 가짜로 만든 테스트 페이지)에서 아래 URL 결과를 확인. URL 문자열만 분석했고 해당 사이트에 접속하지 않음

    | URL | 결과 | 표시된 근거 |
    |---|---|---|
    | `https://paypal.com.secure-login.xyz/webscr?cmd=_login` | 위험 (100%) | 'paypal' 이름이 있지만 공식 도메인 아님 / 서브도메인 / 의심 TLD(.xyz) |
    | `https://www.paypa1-secure.com/login/verify` | 위험 (98.5%) | 'paypal'과 철자가 비슷한 도메인 / 의심 키워드 3개 |
    | `http://192.168.0.1:8080/admin/login.php` | 위험 (99.9%) | IP 주소 사용 / 도메인에 숫자 / 포트 지정 |
    | `https://kervmari-example-cu12.pages.dev/` | 위험 (98.5%) | 무료 호스팅 주소 / 서브도메인 / 하이픈 |
    | `https://www.google.com/`, `https://www.ssu.ac.kr/` | 안전 (1.8%, 1.3%) | 도메인 짧음 / 서브도메인 없음 |
    | `https://github.com/...`, `https://en.wikipedia.org/wiki/...` | 안전 | 신뢰 도메인 목록 |
    | `chrome://extensions/` | 분석 안 함 | http/https 아님 |

  - 실제 Chrome 159 설치 테스트 결과 (탭 8개 + 서비스 워커 재시작 1건)

    | 주소 | 배지 | 판단 | 피싱 확률 | 판단 출처 |
    |---|---|---|---|---|
    | `http://192.0.2.2/signin/verify-account` (기존 탭에서 이동, 서버 응답 없음) | 위험 | 위험 | 99.1% | 모델 |
    | `http://192.0.2.1:8080/admin/login.php` (새 탭, 서버 응답 없음) | 위험 | 위험 | 99.8% | 모델 |
    | `https://paypal.com.secure-login.invalid/webscr?cmd=_login` | 위험 | 위험 | 98.8% | 모델 |
    | `https://www.paypa1-secure.invalid/login/verify` | 위험 | 위험 | 99.8% | 모델 |
    | `https://www.google.com/` | OK | 안전 | 1.8% | 모델 |
    | `https://github.com/torvalds/linux` | OK | 안전 | 0% | 신뢰 도메인 목록 |
    | `https://ssu.ac.kr/` | OK | 안전 | 1.3% | 모델 |
    | `chrome://version/` | 없음 | 분석 안 함 | - | - |
    | 서비스 워커 강제 종료 후 `https://login-verify.kbstar-secure.invalid/account/update` | 위험 | 위험 | 99.6% | 모델 |

  - 팝업 화면 캡처: [위험(브랜드 사칭)](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_danger.png), [위험(타이포스쿼팅)](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_typo.png), [위험(IP, 로딩 중)](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_ip_loading.png), [안전](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_safe.png), [신뢰 도메인](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_trusted.png)
  - 테스트 결과 원본: [chrome_e2e_state.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/chrome_e2e_state.json), [chrome_e2e_after_sw_restart.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/chrome_e2e_after_sw_restart.json)

## 이슈 및 해결 방안

- **문제 상황:**
  1. **경로 있는 정상 URL 오탐 (미해결):** 모델만으로는 27.5%, 신뢰 목록을 써도 23.0%. kmack을 추가한 뒤에도 학습 데이터 정상 URL의 83%가 홈페이지 주소라서 "경로가 길다 = 피싱"으로 기울어 있다. 데이터셋별로 보면 kmack 26.2%, pirocheto 39.0%.
  2. **JS 모델 계산 버그 (해결):** 처음 만든 `model.js`로 계산한 확률이 XGBoost 원본과 최대 0.147 차이 났다(2,300개 중 159개, 판정이 뒤바뀐 것 1개). 원인은 XGBoost가 기준값을 float32로 비교하는데, JS는 JSON의 `3.5726`을 float64로 읽어서 특징값이 기준값과 정확히 같은 경계에서 다른 가지로 간 것이었다.
  3. **신뢰 목록의 한계:** 인기 도메인 위에 올라간 악성 URL(해킹된 사이트, 파일 공유 링크 등)은 놓친다. test 피싱 1,602개가 여기에 해당했다.
  4. **라벨 기준 차이:** kmack 데이터의 '악성' 라벨에는 `.exe` 배포 같은 악성코드 URL도 섞여 있어서, 피싱보다 넓은 범위다.
  5. **Random Forest 성능이 낮음:** 확장 프로그램에 넣으려고 트리 60개·깊이 14로 제한했는데, 이 영향인지는 확인하지 못했다.
  6. **로딩 중인 페이지를 분석하지 못함 (해결):** 실제 Chrome 테스트에서, 서버가 응답하지 않는 주소는 배지가 안 뜨는 것을 발견했다. 확인해 보니 ① 새 탭으로 열면 페이지가 응답하기 전까지 `tabs.onUpdated`가 오지 않고 `tabs.onCreated`만 오고, ② 이미 열린 탭에서 이동하면 서버가 응답할 때까지 탭 이벤트가 하나도 오지 않았다. 피싱 경고는 페이지가 뜨기 전에 나와야 하는데 서버 응답을 기다리는 구조였던 것.
- **해결 현황:**
  1. 데이터를 추가했지만 효과가 없었다. 다음 회차에 경로 있는 정상 URL에 학습 가중치 주기, 오탐률 목표에 맞춰 판단 기준값 조정하기, 길이 특징 다시 검토하기를 시도할 예정
  2. JS에서 XGBoost 기준값도 `Math.fround`로 float32로 바꿔 비교하도록 고쳤다. Python 검증 함수도 모델별 비교 방식(XGBoost는 float32끼리, sklearn은 float64)을 명시했다. 고친 뒤 일치 테스트 통과
  3. 오탐을 줄이는 효과가 더 크다고 보고 유지. 보고서의 한계로 기록
  4. 데이터 정리 단계에서 악성코드 URL을 따로 거를지 다음 회차에 검토
  5. (6번) 접속 요청을 보내기 직전에 오는 `webNavigation.onBeforeNavigate` 이벤트에서 분석하도록 바꾸고(`webNavigation` 권한 추가), 새 탭은 `tabs.onCreated`의 `pendingUrl`로도 분석하게 했다. 팝업도 `pendingUrl`을 쓰도록 수정. 다시 테스트해서 두 경우 모두 서버 응답 없이 '위험' 배지가 뜨는 것을 확인

## 다음 회차 목표

- 경로 있는 정상 URL 오탐률 줄이기 (학습 가중치, 판단 기준값 조정, 특징 재검토) → 목표 10% 이하
- 평소 브라우징에 설치해 써 보면서 오탐 사례 수집
- 오탐·미탐 사례를 모아 원인 분석
- 위험 판단 시 페이지 위에 경고 표시 (content script) 검토
- 성능 평가 보고서 초안 작성

## 참고 자료

- XGBoost JSON 모델 형식: https://xgboost.readthedocs.io/en/stable/tutorials/saving_model.html
- scikit-learn 트리 구조 (`tree_` 속성): https://scikit-learn.org/stable/auto_examples/tree/plot_unveil_tree_structure.html
- Saabas, "Interpreting random forests" (트리 기여도 계산 방식): https://blog.datadive.net/interpreting-random-forests/
- Chrome Extensions 문서 (chrome.storage, Service Worker 수명): https://developer.chrome.com/docs/extensions
- Hugging Face `kmack/Phishing_urls`: https://huggingface.co/datasets/kmack/Phishing_urls
- Tranco 도메인 순위: https://tranco-list.eu
- OpenPhish 공개 피드: https://openphish.com
