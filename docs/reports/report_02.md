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
  - 크롬 확장 프로그램의 기본 틀을 만들었다. 사이트에 들어가면 주소를 분석해서 아이콘 위에 OK / 주의 / 위험을 띄운다.
  - 공개된 피싱·정상 URL 데이터를 모아서 정리했다. 총 275,939개 (정상 170,435개, 피싱 105,504개)
  - URL 주소만 보고 계산하는 특징 28개를 뽑는 코드를 만들었다.
  - 간단한 규칙 15개로 피싱을 판단하는 기준 모델을 만들고 성능을 쟀다.
  - 데이터에 치우침(편향)이 있다는 걸 발견했다.

## 수행 내역

- **수행 작업:**
  1. **개발 환경·레포 준비**
     - Python(데이터 처리·모델 학습용)과 Node.js(확장 프로그램 코드 테스트용)를 설치하고 GitHub 레포를 만들었다.
     - 폴더는 확장 프로그램(`extension/`), 데이터·학습 코드(`ml/`), 데이터(`data/`, 용량이 커서 GitHub에는 안 올림), 문서(`docs/`)로 나눴다.
  2. **확장 프로그램 기본 틀**
     - 크롬 확장 프로그램의 최신 방식인 Manifest V3로 만들었다.
     - 사이트 주소가 바뀌면 뒤에서 돌아가는 코드(서비스 워커, `background.js`)가 주소를 분석하고 아이콘에 결과를 표시한다.
     - 아이콘을 누르면 뜨는 작은 창(팝업)에서 분석 결과와 이유를 보여준다.
     - 권한은 탭 주소 읽기(`tabs`)와 결과 저장(`storage`)만 받았다. 페이지 내용은 읽지 않는다.
  3. **데이터 모으기·정리** (`ml/prepare_data.py`)
     - 사용한 데이터: UCI PhiUSIIL(235,795개), Hugging Face `pirocheto/phishing-url`(11,430개), Tranco 인기 사이트 목록에서 고른 3만 개(정상으로 사용)
     - OpenPhish의 최신 피싱 URL 300개는 학습에 쓰지 않고, 나중에 "처음 보는 피싱도 잡는지" 시험하는 용도로 따로 뒀다.
     - 데이터마다 주소 쓰는 방식이 달라서 같은 형태로 맞췄다. 예를 들어 도메인은 소문자로 바꾸고, `http://`가 없으면 붙였다.
     - 중복 1,282개와, 정상·피싱 양쪽에 다 들어 있던 URL 2개를 지웠다.
     - 학습용 80%, 시험용 20%로 나눴다. 이때 같은 사이트 주소가 양쪽에 섞이지 않게 했다. 섞이면 모델이 외워서 맞히기 때문에 점수가 실제보다 높게 나온다.
  4. **URL 특징 뽑기** (`ml/url_features.py`)
     - 주소 하나에서 숫자 28개를 계산한다. 모델은 이 숫자들을 보고 판단한다.
     - 예: 주소 길이, 점(.)·하이픈(-)·`@` 개수, IP 주소를 쓰는지, 단축 주소인지, `login`·`verify` 같은 의심 단어 개수
     - 유명 브랜드 이름(paypal, naver, kbstar 등 48개)이 들어 있는데 공식 주소가 아닌 경우와, `paypa1`처럼 한 글자만 바꾼 가짜 주소(타이포스쿼팅)도 잡는다.
  5. **규칙 기반 판단 (기준 모델)** (`extension/data/rules.json`)
     - 의심 신호마다 점수를 주고 더한다. 예: IP 주소 +3, 한 글자 바꾼 가짜 주소 +3, 브랜드 사칭 +2
     - 합이 2점 이상이면 '주의', 4점 이상이면 '위험'
     - 다음 회차에 만들 AI 모델이 이것보다 얼마나 나은지 비교하는 기준으로 쓴다.
- **산출물 링크:**
  - GitHub 레포: https://github.com/InwooNull/phishing-url-detector
  - 커밋: [bf4e619 데이터 정리, URL 특징 추출, 규칙 기반 baseline](https://github.com/InwooNull/phishing-url-detector/commit/bf4e619)
  - 확장 프로그램: [extension/](https://github.com/InwooNull/phishing-url-detector/tree/main/extension) / 특징 추출: [ml/url_features.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/url_features.py) / 데이터 정리: [ml/prepare_data.py](https://github.com/InwooNull/phishing-url-detector/blob/main/ml/prepare_data.py) / 규칙: [extension/data/rules.json](https://github.com/InwooNull/phishing-url-detector/blob/main/extension/data/rules.json)
  - 데이터 통계: [docs/results/data_stats_v1.json](https://github.com/InwooNull/phishing-url-detector/blob/main/docs/results/data_stats_v1.json)
- **검증/확인 내용:**
  - 특징 계산 코드가 맞게 동작하는지 테스트 8개를 만들었고 모두 통과했다. (예: `purchase`라는 단어 안의 `chase`를 은행 브랜드로 잘못 보지 않는지)
  - 규칙 기반 판단 결과 (시험용 데이터 55,407개, OpenPhish 300개)

    | 기준 | 정밀도 | 재현율 | 오탐률 | OpenPhish에서 잡은 비율 |
    |---|---|---|---|---|
    | 2점 이상 | 0.978 | 0.383 | 0.53% | 73.3% |
    | 3점 이상 | 0.990 | 0.198 | 0.12% | 66.7% |
    | 4점 이상 | 0.997 | 0.064 | 0.01% | 9.0% |

    - 정밀도: 피싱이라고 판단한 것 중 진짜 피싱의 비율
    - 재현율: 진짜 피싱 중 잡아낸 비율
    - 오탐률: 정상 사이트를 피싱이라고 잘못 판단한 비율
    - 정리하면, 규칙에 걸리면 거의 다 진짜 피싱(98%)이지만 피싱의 60% 이상은 놓친다. 규칙만으로는 부족하다.

## 이슈 및 해결 방안

- **문제 상황:**
  1. **데이터 편향:** UCI 데이터의 정상 URL 134,850개는 전부 `https://www.사이트주소`처럼 메인 페이지 주소였다. 반면 피싱 URL은 27%가 뒤에 경로(`/login/...` 같은 부분)가 붙어 있었다. 이대로 학습하면 모델이 "주소 뒤에 뭐가 붙어 있으면 피싱"처럼 엉뚱하게 외울 수 있다.
  2. **PhishTank 데이터:** 계획서에 적은 PhishTank는 가입과 API 키가 필요해서 이번에 받지 못했다.
- **해결 현황:**
  1. (일부 해결) www와 https 여부는 판단에 쓰지 않도록 뺐고, 경로가 붙은 정상 URL이 들어 있는 데이터(Hugging Face)를 추가했다. 그래도 이런 URL은 정상 URL 전체의 2% 정도라 아직 부족하다. 다음 회차에 모델을 만든 뒤, 이런 주소를 얼마나 잘못 판단하는지 따로 확인하기로 했다.
  2. (대체) 최신 피싱 URL을 무료로 공개하는 OpenPhish를 대신 썼다.

## 다음 회차 목표

- AI 모델 3종(Logistic Regression, Random Forest, XGBoost)을 학습시키고 비교하기
- 경로가 붙은 정상 URL을 얼마나 잘못 판단하는지 따로 측정하기
- 모델을 확장 프로그램 안에서 돌릴지, 컴퓨터에 서버를 따로 켜서 돌릴지 정하기
- 특징 계산 코드를 확장 프로그램용(JavaScript)으로도 만들고 Python 결과와 똑같은지 테스트하기
- 팝업에 판단 이유 3개 보여주기

## 참고 자료

- Chrome 확장 프로그램 공식 문서: https://developer.chrome.com/docs/extensions
- UCI PhiUSIIL Phishing URL Dataset: https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset
- Hugging Face `pirocheto/phishing-url`: https://huggingface.co/datasets/pirocheto/phishing-url
- Tranco 인기 도메인 순위: https://tranco-list.eu
- OpenPhish: https://openphish.com
- PhishTank: https://phishtank.org
