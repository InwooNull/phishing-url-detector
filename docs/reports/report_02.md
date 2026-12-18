# [제 2차 개인 프로젝트 진행 보고서] ASC 개인 프로젝트 2회차

- **작성자:** 송인우 (team03_01)
- **활동 기간:** 2026. 11. 09. ~ 2026. 11. 15.

## 프로젝트 진행 현황

- **이번 회차 목표:**
  1. 개발 환경 구축 및 GitHub 레포 생성
  2. Manifest V3 기본 확장 프로그램 뼈대 (현재 탭 URL을 읽어 팝업에 표시)
  3. 공개 데이터셋 다운로드 및 정리 (중복 제거, 정상/피싱 비율 확인)
  4. URL 특징 추출 코드(Python) 1차 구현
  5. 규칙(Rule) 기반 위험도 판단 → AI 모델과 비교할 기준선(baseline)
- **현재 진행률:** 35% (전체 일정 대비)
- **주요 달성 사항:**
  - Manifest V3 확장 프로그램 뼈대를 완성했다. 탭 주소가 바뀌면 서비스 워커가 URL을 분석해 아이콘 배지(OK/주의/위험)와 팝업에 표시한다.
  - 공개 데이터 3종을 모아 정리한 URL은 275,939개이고 그중 정상이 170,435개, 피싱이 105,504개다. 외부 테스트셋 1종은 따로 보관
  - URL 문자열만으로 계산하는 특징 28개 추출 코드 구현
  - 규칙 15개로 된 baseline을 구현해 평가해 보니 정밀도 0.978, 재현율 0.383이 나왔다.
  - UCI 데이터의 정상 URL이 전부 홈페이지 주소 형태라는 데이터 편향을 발견했다.

## 수행 내역

- **수행 작업:**
  1. **개발 환경·레포 구성**
     - Python 3.14에서 pandas, scikit-learn, xgboost를 쓰고 테스트에는 Node.js 24를 쓴다. 레포는 확장 프로그램을 넣는 `extension/`, 데이터·학습용 `ml/`, 원본·가공 데이터를 두는 `data/`(git 제외), 보고서·결과를 모으는 `docs/`로 나눴다.
  2. **확장 프로그램 뼈대 (Manifest V3)**
     - `manifest.json`에서는 `tabs`와 `storage` 권한만 요청했다. `tabs`는 탭 URL을 읽는 데 쓴다. 사이트 접근 권한(host permissions)은 받지 않았는데 페이지 내용을 읽지 않으니 필요가 없다.
     - `background.js`(서비스 워커)는 `chrome.tabs.onUpdated`로 주소 변경을 감지해 분석한 뒤 `chrome.action.setBadgeText`로 배지를 표시한다. 분석 결과는 전역 변수가 아니라 `chrome.storage.session`에 탭별로 저장했다. MV3 서비스 워커는 쉬면 꺼졌다가 다시 켜지기 때문이다.
     - `popup/`의 팝업은 열릴 때 background에 현재 탭 결과를 물어보고 도메인·위험 단계·근거를 표시한다. `chrome://`처럼 http/https가 아닌 페이지는 분석하지 않음
  3. **데이터셋 수집·정리** (`ml/prepare_data.py`)
     - UCI PhiUSIIL 235,795개, Hugging Face `pirocheto/phishing-url` 11,430개, Tranco 상위 10만 도메인 중 무작위로 고른 3만 개를 수집했다. Tranco 쪽은 정상으로 쓴다. OpenPhish 공개 피드 300개는 학습에 쓰지 않고 외부 테스트용으로만 둔다.
     - 데이터셋마다 URL 표기가 달라서 Chrome이 `tab.url`로 넘겨주는 형태로 전부 정규화했다. 스킴이 없으면 `http://`를 붙이고 호스트는 소문자로, 한글 도메인은 퓨니코드(`xn--`)로 바꿨다. 경로의 공백·한글은 `%XX` 인코딩, `#` 뒷부분은 제거. 그다음 중복 1,282개와 정상·피싱 양쪽에 다 있는 URL 2개를 제거해서 최종 275,939개가 남았다. 정상:피싱은 약 62:38이다.
     - train/test는 **호스트 단위로 8:2 분리**했다. 같은 사이트의 URL이 양쪽에 섞이면 외운 걸로 맞혀서 점수가 부풀려진다.
  4. **URL 특징 추출** (`ml/url_features.py`, 28개)
     - 길이로는 URL, 호스트, 경로, 쿼리 각각의 길이와 경로 깊이, 쿼리 파라미터 수를 본다. 문자 쪽에서는 점·하이픈·`@`·숫자 개수와 숫자 비율, 특수문자 수, 호스트 엔트로피, 가장 긴 도메인 토큰 길이를 계산한다.
     - 구조 특징은 IP 주소 사용, 포트 지정, 퓨니코드, 서브도메인 수, 경로 안 `//`, `.php`·`.exe` 같은 확장자다. 목록 기반으로는 단축 URL, 무료 호스팅(`pages.dev`, `firebaseapp.com` 등), 의심 TLD, 의심 키워드(login, verify 등) 개수를 넣었다.
     - 브랜드 이름(paypal, naver, kbstar 등 48개)이 있는데 공식 도메인이 아닌 경우와 타이포스쿼팅도 잡는다. 타이포스쿼팅은 `paypa1`, `g00gle`처럼 한 글자 차이이거나 숫자로 글자를 흉내 낸 주소다. 브랜드·단축 URL 같은 목록은 `extension/data/lists.json` 하나로 관리하고 나중에 JS 특징 추출도 같은 파일을 읽게 해서 양쪽 값이 어긋나지 않도록 했다.
  5. **규칙 기반 baseline** (`extension/data/rules.json`, `ml/rule_baseline.py`)
     - 규칙 15개에 점수를 매기고 합산해서 2점 이상이면 '주의', 4점 이상이면 '위험'으로 본다. 점수는 IP 주소 +3, 타이포스쿼팅 +3, 브랜드 사칭 +2, `@` 포함 +2, 의심 키워드 2개 이상 +2 같은 식이다.
     - 규칙 파일은 Python에서는 평가에, 확장 프로그램에서는 실행에 같이 사용
- **산출물 링크:**
  - GitHub 레포: https://github.com/InwooNull/phishing-url-detector
  - 커밋: [bf4e619 데이터 정리, URL 특징 추출, 규칙 기반 baseline](https://github.com/InwooNull/phishing-url-detector/commit/bf4e619)
  - 확장 프로그램: [extension/](https://github.com/InwooNull/phishing-url-detector/tree/main/extension) / 특징 추출: [ml/url_features.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/url_features.py) / 데이터 정리: [ml/prepare_data.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/prepare_data.py) / 규칙: [extension/data/rules.json](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/data/rules.json)
  - 데이터 통계: [docs/results/data_stats_v1.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/data_stats_v1.json)
- **검증/확인 내용:**
  - 특징 추출 단위 테스트 8개 통과. `ml/tests/test_features.py`에서 정규화, 등록 도메인 계산, IP·포트, www 처리, 타이포스쿼팅, 브랜드 사칭, `purchase` 안의 `chase`를 브랜드로 오인하지 않는지 등을 확인한다.
  - 규칙 baseline 성능 (test 55,407개 / OpenPhish 300개)

    | 기준 | 정밀도 | 재현율 | F1 | 오탐률 | OpenPhish 재현율 |
    |---|---|---|---|---|---|
    | 점수 ≥ 2 | 0.978 | 0.383 | 0.550 | 0.53% | 73.3% |
    | 점수 ≥ 3 | 0.990 | 0.198 | 0.330 | 0.12% | 66.7% |
    | 점수 ≥ 4 | 0.997 | 0.064 | 0.120 | 0.01% | 9.0% |

    → 규칙에 걸리면 거의 확실히 피싱이지만(정밀도 98%) 피싱의 60% 이상을 놓친다. 규칙만으로는 한계가 있다는 뜻이다. 이 결과는 AI 모델과 비교할 기준선으로 쓴다.

## 이슈 및 해결 방안

- **문제 상황:**
  1. **데이터 편향:** UCI PhiUSIIL의 정상 URL 134,850개가 전부 `https://www.도메인` 형태의 홈페이지였다(HTTPS 100%, www 100%, 경로 있는 URL 0%). 피싱 URL은 HTTPS 49%, 경로 있는 URL 27%. 이대로 학습하면 모델이 "www 없음 / HTTPS 아님 / 경로 있음 = 피싱"만 외울 가능성이 크다.
  2. **PhishTank 데이터 접근:** 계획서에 적은 PhishTank는 가입과 API 키가 필요해서 이번 회차에 받지 못했다.
- **해결 현황:**
  1. (부분 해결) www는 서브도메인 수에서 빼고 HTTPS 여부는 모델 특징에서 제외했다. Tranco 도메인은 www 없이 넣었고 Hugging Face 데이터셋도 추가했다. 여기에는 경로 있는 정상 URL이 63% 들어 있다. 그래도 경로 있는 정상 URL은 전체 정상 URL의 2% 정도라 충분하지 않다. 모델을 학습한 뒤 경로 있는 정상 URL만 따로 모아 오탐률을 측정해서 확인하기로 했다.
  2. (대체) 최신 피싱 URL을 공개 피드로 주는 OpenPhish로 대체했다. 학습에는 쓰지 않고 학습 때 못 본 새 피싱 URL을 얼마나 잡는지 보는 외부 테스트셋으로만 쓴다.

## 다음 회차 목표

- Logistic Regression, Random Forest, XGBoost를 학습해서 비교 (호스트 단위 교차검증, 오탐률 중점)
- 경로 있는 정상 URL의 오탐률을 따로 측정해 데이터 편향 영향 확인
- 모델을 브라우저 안에서 실행할지 로컬 Python API 서버로 돌릴지 연결 방식 결정
- 확장 프로그램용 JS 특징 추출을 구현하고 Python과 값이 같은지 자동 테스트
- 팝업에 모델 판단 근거 3개 표시

## 참고 자료

- Chrome Extensions 문서 (Manifest V3, Service Worker, chrome.tabs / chrome.action / chrome.storage): https://developer.chrome.com/docs/extensions
- UCI PhiUSIIL Phishing URL Dataset: https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset
- Hugging Face `pirocheto/phishing-url`: https://huggingface.co/datasets/pirocheto/phishing-url
- Tranco 도메인 순위: https://tranco-list.eu
- OpenPhish 공개 피드: https://openphish.com
- PhishTank: https://phishtank.org
