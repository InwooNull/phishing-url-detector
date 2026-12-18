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
  - AI 모델 3종을 비교해서 가장 좋은 XGBoost를 골랐다. 학습 때 못 본 최신 피싱 URL(OpenPhish)도 92.3% 잡았다.
  - 모델을 확장 프로그램 안에 넣어서 서버 없이 브라우저에서 바로 판단한다. 주소 하나 판단에 평균 0.76ms(1,000분의 1초 미만) 걸린다.
  - Python과 JavaScript의 계산 결과가 똑같은지 자동으로 비교하는 테스트를 만들었고, 이걸로 버그를 하나 찾아 고쳤다.
  - 팝업에 피싱 확률, 위험 단계, 판단 이유 3개, "이 사이트 신뢰하기" 버튼을 만들었다.
  - 실제 크롬에 설치해서 잘 동작하는지 확인했고, 그 과정에서 찾은 문제 2개를 고쳤다.
  - 아직 못 푼 문제: 블로그 글처럼 주소 뒤에 경로가 붙은 정상 사이트를 27.5%나 피싱으로 잘못 판단한다.

## 수행 내역

- **수행 작업:**
  1. **AI 모델 학습·비교 (1차)** (`ml/train.py`)
     - 2회차에 만든 데이터로 모델 3종(Logistic Regression, Random Forest, XGBoost)을 학습시켰다.
     - 전체 점수는 높았지만, 경로가 붙은 정상 URL만 따로 보니 27~70%를 피싱으로 잘못 판단했다. 2회차에 걱정했던 데이터 편향이 실제로 나타났다.

     | 1차 결과 | F1 | 경로 있는 정상 URL 오탐률 | OpenPhish에서 잡은 비율 |
     |---|---|---|---|
     | Logistic Regression | 0.951 | 69.6% | 93.7% |
     | Random Forest | 0.848 | 52.5% | 96.7% |
     | XGBoost | 0.973 | 27.2% | 97.3% |

  2. **데이터를 보강해서 다시 학습 (2차)**
     - 경로가 붙은 정상 URL(뉴스 기사, 위키백과 문서 등)이 많은 Hugging Face `kmack/Phishing_urls` 데이터에서 정상·악성을 5만 개씩 추가했다. 전체 371,742개가 됐다.

     | 2차 결과 (시험용 73,284개) | 정밀도 | 재현율 | F1 | 오탐률 | 경로 있는 정상 URL 오탐률 | OpenPhish에서 잡은 비율 |
     |---|---|---|---|---|---|---|
     | 규칙 기반 (2점 이상) | 0.925 | 0.362 | 0.520 | 2.0% | 9.1% | 73.3% |
     | Logistic Regression | 0.815 | 0.794 | 0.805 | 12.5% | 56.3% | 85.3% |
     | Random Forest | 0.844 | 0.797 | 0.820 | 10.3% | 42.8% | 96.7% |
     | **XGBoost** | **0.900** | **0.919** | **0.910** | **7.1%** | **27.5%** | **92.3%** |

     - 용어 뜻은 2회차 보고서와 같다. F1은 정밀도와 재현율을 합쳐서 하나로 나타낸 점수다.
     - 2차 시험 데이터에는 어려운 정상 URL이 훨씬 많이 들어가서 전체 점수가 1차보다 낮게 나왔다. 그래서 1차 숫자와 그대로 비교하면 안 된다.
     - 경로 있는 정상 URL 오탐률은 27.2%에서 27.5%로 거의 그대로였다. 데이터를 넣는 것만으로는 해결되지 않았다.
     - 세 모델 중 XGBoost가 가장 좋아서 이 모델을 확장 프로그램에 넣었다.
  3. **모델을 확장 프로그램에 넣는 방법 정하기**
     - 컴퓨터에 Python 서버를 따로 켜 두는 방식은 사용자가 쓰기 불편해서 고르지 않았다.
     - XGBoost는 "이 값이 기준보다 작으면 왼쪽, 아니면 오른쪽"을 반복하는 나무(트리) 여러 개로 되어 있다. 이 나무 구조를 파일(JSON)로 저장하고, JavaScript로 60줄 정도의 계산 코드를 직접 짰다. 그래서 큰 라이브러리를 넣을 필요가 없다.
     - 모델 파일은 717KB, 확장 프로그램 전체는 약 1MB다.
  4. **Python과 JavaScript 결과 맞추기**
     - 모델 학습은 Python으로 했지만 확장 프로그램은 JavaScript로 돌아간다. 두 쪽 계산이 조금이라도 다르면 학습 때 나온 성능이 실제로는 안 나온다.
     - 그래서 같은 URL을 양쪽에 넣고 결과를 비교하는 테스트를 만들었다. URL 4,014개에서 특징 28개가 모두 똑같았고, 모델 결과도 2,300개에서 차이가 0.0001 미만이었다.
  5. **판단 이유 보여주기**
     - 각 특징이 피싱 점수를 얼마나 올렸는지 계산해서, 가장 많이 올린 3개를 "IP 주소 사용" 같은 문장으로 보여준다.
     - IP 주소, 브랜드 사칭, 한 글자 바꾼 가짜 주소처럼 사람이 봐도 확실한 신호는 맨 앞에 오게 했다.
     - 안전으로 판단했을 때는 안전하다고 본 이유를 보여준다.
  6. **잘못 판단하는 걸 줄이는 장치**
     - 신뢰 사이트 목록: 인기 사이트 상위 1만 개(Tranco)에서 9,822개를 뽑았다. 여기 있는 사이트는 안전으로 본다. 단, 누구나 하위 주소를 만들 수 있는 무료 호스팅·단축 주소 서비스는 뺐다.
     - 사용자가 팝업의 "이 사이트 신뢰하기" 버튼으로 직접 추가할 수도 있다.
     - 효과: 경로 있는 정상 URL 오탐률이 27.5%에서 23.0%로 내려갔다. 대신 유명 사이트 위에 올라간 피싱은 못 잡게 돼서 재현율이 0.919에서 0.874로 내려갔다.
  7. **실제 크롬 설치 테스트** (`extension/tests/chrome_e2e.mjs`)
     - 평소 쓰는 크롬과 분리된 테스트용 크롬에 확장 프로그램을 설치했다. 그다음 자동 테스트 코드로 여러 주소를 열고 아이콘 표시와 판단 결과를 확인했다.
     - 피싱처럼 보이는 테스트 주소는 실제로는 접속이 안 되는 가짜 주소(`.invalid`, `192.0.2.x`)만 썼다.
     - 확장 프로그램 뒤에서 돌아가는 코드(서비스 워커)를 강제로 꺼도 다시 켜져서 제대로 동작하는지도 확인했다.
- **산출물 링크:**
  - GitHub 레포: https://github.com/InwooNull/phishing-url-detector
  - 커밋: [49bc064 모델 학습·비교와 JSON 내보내기](https://github.com/InwooNull/phishing-url-detector/commit/49bc064), [a333a25 확장 프로그램: 분석, 배지, 팝업, 판단 근거](https://github.com/InwooNull/phishing-url-detector/commit/a333a25), [ba657a1 실제 Chrome 설치 테스트, 로딩 중인 페이지 분석](https://github.com/InwooNull/phishing-url-detector/commit/ba657a1)
  - 학습·비교: [ml/train.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/train.py) / 모델 계산: [extension/model.js](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/model.js) / 결과 비교 테스트: [ml/tests/test_parity.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/tests/test_parity.py)
  - 평가 결과: [model_results_v1.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/model_results_v1.json)(1차), [model_results.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/model_results.json)(2차)
  - 크롬 설치 테스트: [extension/tests/chrome_e2e.mjs](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/tests/chrome_e2e.mjs), 팝업 캡처: [docs/screenshots/](https://github.com/InwooNull/phishing-url-detector/tree/main/docs/screenshots)
- **검증/확인 내용:**
  - 자동 테스트 10개 모두 통과 (특징 계산 8개, Python·JavaScript 결과 비교 2개)
  - 실제 크롬 테스트 결과

    | 주소 | 결과 | 피싱 확률 |
    |---|---|---|
    | `http://192.0.2.2/signin/verify-account` (이미 열린 탭에서 이동) | 위험 | 99.1% |
    | `http://192.0.2.1:8080/admin/login.php` (새 탭) | 위험 | 99.8% |
    | `https://paypal.com.secure-login.invalid/webscr?cmd=_login` | 위험 | 98.8% |
    | `https://www.paypa1-secure.invalid/login/verify` | 위험 | 99.8% |
    | `https://www.google.com/` | 안전 | 1.8% |
    | `https://github.com/torvalds/linux` | 안전 (신뢰 사이트 목록) | 0% |
    | `https://ssu.ac.kr/` | 안전 | 1.3% |
    | `chrome://version/` | 분석 안 함 (웹사이트 주소가 아님) | - |
    | 서비스 워커를 강제로 끈 뒤 `https://login-verify.kbstar-secure.invalid/account/update` | 위험 | 99.6% |

  - 팝업 화면 캡처: [위험(브랜드 사칭)](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_danger.png), [위험(한 글자 바꾼 주소)](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_typo.png), [위험(IP 주소)](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_ip_loading.png), [안전](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_safe.png), [신뢰 사이트](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/screenshots/popup_trusted.png)

## 이슈 및 해결 방안

- **문제 상황:**
  1. **경로 있는 정상 URL을 피싱으로 판단 (미해결):** 신뢰 사이트 목록을 써도 23.0%를 잘못 판단한다. 데이터를 보강한 뒤에도 학습 데이터 정상 URL의 83%가 메인 페이지 주소라서, 모델이 "주소가 길면 피싱" 쪽으로 기울어 있다.
  2. **JavaScript 계산 버그 (해결):** 처음에는 JavaScript 결과가 Python과 조금 달랐다(2,300개 중 159개, 판정이 뒤집힌 것 1개). 원인은 소수점 숫자를 저장하는 정밀도 차이였다. XGBoost는 덜 정밀한 방식(float32)으로 비교하는데 JavaScript는 더 정밀한 방식으로 비교해서, 값이 기준과 딱 같은 경우에 결과가 갈렸다.
  3. **신뢰 사이트 목록의 한계:** 유명 사이트 위에 올라간 악성 URL(해킹된 사이트, 파일 공유 링크 등)은 놓친다.
  4. **데이터 라벨 차이:** 추가한 kmack 데이터의 '악성'에는 피싱뿐 아니라 악성 파일(`.exe`)을 퍼뜨리는 주소도 섞여 있다.
  5. **Random Forest 성능이 낮음:** 확장 프로그램에 넣으려고 크기를 줄였는데(트리 60개, 깊이 14), 성능이 낮은 게 이 때문인지는 확인하지 못했다.
  6. **페이지가 뜨기 전에는 분석이 안 됨 (해결):** 실제 크롬에서 테스트해 보니, 응답하지 않는 사이트는 아이콘에 아무것도 안 떴다. 크롬이 페이지 응답을 받은 뒤에야 분석을 시작했기 때문이다. 피싱 경고는 페이지가 뜨기 전에 나와야 한다.
- **해결 현황:**
  1. 다음 회차에 학습 방법과 판단 기준을 조정하고, 특징을 다시 검토해 볼 예정이다.
  2. JavaScript에서도 같은 방식(float32)으로 비교하도록 고쳤다. 고친 뒤 테스트를 통과했다.
  3. 잘못 판단하는 걸 줄이는 효과가 더 커서 그대로 쓰기로 하고, 한계로 기록했다.
  4. 악성 파일 주소를 따로 거를지 다음 회차에 검토한다.
  5. (6번) 크롬이 사이트에 접속하기 직전에 보내는 신호(`webNavigation`)를 받아서 바로 분석하도록 바꿨다. 다시 테스트해서 페이지가 뜨기 전에 '위험'이 뜨는 걸 확인했다.

## 다음 회차 목표

- 경로가 붙은 정상 URL 오탐률을 10% 이하로 줄이기
- 평소에 직접 설치해서 써 보면서 잘못 판단하는 사례 모으기
- 잘못 판단한 사례(정상을 피싱으로, 피싱을 정상으로)의 원인 분석하기
- 위험한 사이트면 페이지 위에 경고창을 띄우는 기능 검토하기
- 성능 평가 보고서 초안 작성하기

## 참고 자료

- XGBoost 모델 저장 형식: https://xgboost.readthedocs.io/en/stable/tutorials/saving_model.html
- Chrome 확장 프로그램 공식 문서: https://developer.chrome.com/docs/extensions
- Hugging Face `kmack/Phishing_urls`: https://huggingface.co/datasets/kmack/Phishing_urls
- Tranco 인기 도메인 순위: https://tranco-list.eu
- OpenPhish: https://openphish.com
