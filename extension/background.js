// 서비스 워커 (Manifest V3 의 background).
// 탭 주소가 바뀌면 URL 을 분석하고, 아이콘 배지에 결과를 표시하고, 팝업이 물어보면 결과를 돌려준다.
// '위험'으로 판단한 주소로 이동하려 하면 페이지가 뜨기 전에 경고 화면(warning/warning.html)으로 보낸다.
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

// ---- 경고 화면 ----
// content script 를 쓰면 모든 사이트에 대한 권한(host permissions)이 필요하고 페이지 안에 코드를 넣어야 한다.
// 대신 확장 프로그램 안에 있는 페이지(warning.html)로 탭을 보내면 새 권한 없이 경고를 띄울 수 있다.
const WARNING_PAGE = chrome.runtime.getURL("warning/warning.html");

function warningUrlFor(url) {
  return `${WARNING_PAGE}?url=${encodeURIComponent(url)}`;
}

// 경고 화면 주소면 원래 가려던 주소를 돌려준다 (아니면 null)
function originalFromWarning(url) {
  if (!url || !url.startsWith(WARNING_PAGE)) return null;
  return new URL(url).searchParams.get("url");
}

// "위험을 알고 계속 이동"을 누른 호스트. 브라우저를 닫으면 사라지도록 storage.session 에 둔다.
async function getBypass() {
  const { bypass = [] } = await chrome.storage.session.get("bypass");
  return bypass;
}

// 같은 이동에 이벤트가 여러 번 와도(onBeforeNavigate, onUpdated, onCreated) 경고 화면으로 한 번만 보낸다.
// 경고 화면으로 보내는 중인 탭만 잠깐(1초) 기억한다. 오래 기억하면 사용자가 '뒤로 가기'로
// 위험 주소에 다시 들어갈 때 경고가 안 뜰 수 있어서 짧게 둔다.
const redirecting = new Map(); // tabId -> 보내는 중인 주소

async function maybeShowWarning(tabId, result) {
  if (result.level !== "danger") return; // '주의'는 배지만 띄운다
  if ((await getBypass()).includes(result.host)) return;
  const target = warningUrlFor(result.url);
  if (redirecting.get(tabId) === target) return;
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab || (tab.pendingUrl || tab.url) === target) return; // 이미 경고 화면으로 가는 중
  redirecting.set(tabId, target);
  try {
    await chrome.tabs.update(tabId, { url: target });
  } finally {
    setTimeout(() => { if (redirecting.get(tabId) === target) redirecting.delete(tabId); }, 1000);
  }
}

async function analyzeTab(tabId, url, { mayWarn = false } = {}) {
  if (!url) return null;
  const analyzer = await loadAnalyzer();
  // 경고 화면이 떠 있는 탭은 원래 주소의 결과를 보여준다 (배지·팝업이 '분석 안 함'으로 바뀌지 않게)
  const original = originalFromWarning(url);
  const result = analyzer.analyze(original || url, await getWhitelist());
  result.analyzedAt = Date.now();
  if (original) result.onWarningPage = true;
  await chrome.storage.session.set({ [`tab:${tabId}`]: result });

  const badge = BADGE[result.level];
  if (badge) {
    await chrome.action.setBadgeText({ tabId, text: badge.text });
    await chrome.action.setBadgeBackgroundColor({ tabId, color: badge.color });
  } else {
    await chrome.action.setBadgeText({ tabId, text: "" });
  }
  if (mayWarn && !original && result.status === "ok") await maybeShowWarning(tabId, result);
  return result;
}

// 주소가 바뀔 때마다 분석 (페이지 내용은 안 보고 URL 만 본다)
// 페이지가 아직 로딩 중이면 tab.url 이 비어 있고 tab.pendingUrl 에 이동할 주소가 들어 있다.
// 경고는 페이지가 뜨기 전에 나와야 하므로 pendingUrl 로 먼저 분석한다 (실제 Chrome 테스트에서 발견).
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url || changeInfo.status === "loading") analyzeTab(tabId, changeInfo.url || tab.pendingUrl || tab.url, { mayWarn: true });
});

// 접속 요청을 보내기 직전에 오는 이벤트. 서버가 응답하기 전에 판단할 수 있다.
// (이미 열린 탭에서 이동할 때는 서버가 응답해야 tabs.onUpdated 가 와서, 이걸 추가함)
chrome.webNavigation.onBeforeNavigate.addListener((details) => {
  if (details.frameId === 0) analyzeTab(details.tabId, details.url, { mayWarn: true }); // 0 = 페이지 본문(iframe 제외)
});

// 링크를 새 탭으로 열면 페이지가 응답하기 전까지는 onUpdated 가 오지 않고 onCreated 만 온다
chrome.tabs.onCreated.addListener((tab) => {
  const url = tab.pendingUrl || tab.url;
  if (url) analyzeTab(tab.id, url, { mayWarn: true });
});

chrome.tabs.onRemoved.addListener((tabId) => {
  redirecting.delete(tabId);
  chrome.storage.session.remove(`tab:${tabId}`);
});

// 팝업·경고 화면과 주고받는 메시지
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    if (msg.type === "getResult") {
      const key = `tab:${msg.tabId}`;
      const stored = (await chrome.storage.session.get(key))[key];
      sendResponse(stored && stored.url === msg.url ? stored : await analyzeTab(msg.tabId, msg.url));
    } else if (msg.type === "setTrusted") {
      const list = await getWhitelist();
      const next = msg.trusted ? [...new Set([...list, msg.domain])] : list.filter((d) => d !== msg.domain);
      await chrome.storage.sync.set({ whitelist: next });
      const result = await analyzeTab(msg.tabId, msg.url);
      // 경고 화면에서 신뢰했다면 원래 가려던 주소로 보내준다
      const original = originalFromWarning(msg.url);
      if (msg.trusted && original) await chrome.tabs.update(msg.tabId, { url: original });
      sendResponse(result);
    } else if (msg.type === "proceed") {
      // 경고 화면의 "위험을 알고 계속 이동": 이번 브라우저 세션 동안 이 호스트는 경고하지 않는다
      const tabId = sender.tab && sender.tab.id;
      const analyzer = await loadAnalyzer();
      const r = analyzer.analyze(msg.url, await getWhitelist());
      if (r.status === "ok") {
        const bypass = await getBypass();
        await chrome.storage.session.set({ bypass: [...new Set([...bypass, r.host])] });
      }
      if (tabId !== undefined) await chrome.tabs.update(tabId, { url: msg.url });
      sendResponse({ ok: true });
    } else if (msg.type === "leave") {
      // 돌아갈 페이지가 없으면 새 탭 페이지로 보낸다
      const tabId = sender.tab && sender.tab.id;
      if (tabId !== undefined) await chrome.tabs.update(tabId, { url: "chrome://newtab/" });
      sendResponse({ ok: true });
    }
  })();
  return true; // 비동기로 응답한다는 표시
});
