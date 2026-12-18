// 서비스 워커 (Manifest V3 의 background).
// 탭 주소가 바뀌면 URL 을 분석하고, 아이콘 배지에 결과를 표시하고, 팝업이 물어보면 결과를 돌려준다.
//
// MV3 서비스 워커는 쉬고 있으면 언제든 꺼졌다 다시 켜진다. 그래서
//  - 전역 변수에 결과를 쌓아두지 않고 chrome.storage.session 에 저장하고
//  - 모델 같은 리소스는 필요할 때 다시 불러온다(loadAnalyzer).
import { createAnalyzer } from "./analyzer.js";

let analyzerPromise = null;

async function fetchJson(path) {
  const res = await fetch(chrome.runtime.getURL(path));
  return res.json();
}

function loadAnalyzer() {
  if (!analyzerPromise) {
    analyzerPromise = (async () => {
      const [lists, rules, trusted] = await Promise.all([
        fetchJson("data/lists.json"), fetchJson("data/rules.json"), fetchJson("data/trusted_domains.json"),
      ]);
      let modelJson = null;
      try {
        modelJson = await fetchJson("model/model.json");
      } catch (e) {
        console.warn("모델을 불러오지 못해 규칙 기반으로 판단합니다.", e);
      }
      return createAnalyzer({ lists, rules, modelJson, trustedDomains: trusted });
    })();
  }
  return analyzerPromise;
}

const BADGE = {
  safe: { text: "OK", color: "#1e8e3e" },
  warn: { text: "주의", color: "#f29900" },
  danger: { text: "위험", color: "#d93025" },
};

async function getWhitelist() {
  const { whitelist = [] } = await chrome.storage.sync.get("whitelist");
  return whitelist;
}

async function analyzeTab(tabId, url) {
  if (!url) return null;
  const analyzer = await loadAnalyzer();
  const result = analyzer.analyze(url, await getWhitelist());
  result.analyzedAt = Date.now();
  await chrome.storage.session.set({ [`tab:${tabId}`]: result });

  const badge = BADGE[result.level];
  if (badge) {
    await chrome.action.setBadgeText({ tabId, text: badge.text });
    await chrome.action.setBadgeBackgroundColor({ tabId, color: badge.color });
  } else {
    await chrome.action.setBadgeText({ tabId, text: "" });
  }
  return result;
}

// 주소가 바뀔 때마다 분석 (페이지 내용은 안 보고 URL 만 본다)
// 페이지가 아직 로딩 중이면 tab.url 이 비어 있고 tab.pendingUrl 에 이동할 주소가 들어 있다.
// 경고는 페이지가 뜨기 전에 나와야 하므로 pendingUrl 로 먼저 분석한다 (실제 Chrome 테스트에서 발견).
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url || changeInfo.status === "loading") analyzeTab(tabId, changeInfo.url || tab.pendingUrl || tab.url);
});

// 접속 요청을 보내기 직전에 오는 이벤트. 서버가 응답하기 전에 판단할 수 있다.
// (이미 열린 탭에서 이동할 때는 서버가 응답해야 tabs.onUpdated 가 와서, 이걸 추가함)
chrome.webNavigation.onBeforeNavigate.addListener((details) => {
  if (details.frameId === 0) analyzeTab(details.tabId, details.url); // 0 = 페이지 본문(iframe 제외)
});

// 링크를 새 탭으로 열면 페이지가 응답하기 전까지는 onUpdated 가 오지 않고 onCreated 만 온다
chrome.tabs.onCreated.addListener((tab) => {
  const url = tab.pendingUrl || tab.url;
  if (url) analyzeTab(tab.id, url);
});

chrome.tabs.onRemoved.addListener((tabId) => chrome.storage.session.remove(`tab:${tabId}`));

// 팝업과 주고받는 메시지
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    if (msg.type === "getResult") {
      const key = `tab:${msg.tabId}`;
      const stored = (await chrome.storage.session.get(key))[key];
      sendResponse(stored && stored.url === msg.url ? stored : await analyzeTab(msg.tabId, msg.url));
    } else if (msg.type === "setTrusted") {
      const list = await getWhitelist();
      const next = msg.trusted ? [...new Set([...list, msg.domain])] : list.filter((d) => d !== msg.domain);
      await chrome.storage.sync.set({ whitelist: next });
      sendResponse(await analyzeTab(msg.tabId, msg.url));
    }
  })();
  return true; // 비동기로 응답한다는 표시
});
