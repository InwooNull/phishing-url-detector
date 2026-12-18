// 팝업: 현재 탭의 분석 결과를 background 에 물어보고 화면에 그린다.
// 팝업은 열릴 때마다 새로 만들어지고 닫히면 사라지므로, 분석은 background 가 맡는다.

const LABEL = { safe: "안전", warn: "주의", danger: "위험" };
const SOURCE = {
  model: "AI 모델 판단",
  rules: "규칙 기반 판단 (모델 없음)",
  trusted_list: "신뢰 도메인 목록",
  user_whitelist: "사용자 신뢰 목록",
};

const $ = (id) => document.getElementById(id);

function render(r, tab) {
  const main = $("result");
  if (!r || r.status !== "ok") {
    main.dataset.level = "none";
    $("level-label").textContent = "분석 안 함";
    $("message").hidden = false;
    $("message").textContent = r ? r.message : "결과를 가져오지 못했습니다.";
    return;
  }

  main.dataset.level = r.level;
  $("level-label").textContent = LABEL[r.level];
  const pct = r.prob === null ? null : Math.round(r.prob * 100);
  $("prob").textContent = pct === null ? `규칙 점수 ${r.ruleScore}` : `피싱 확률 ${pct}%`;
  $("meter-fill").style.width = `${pct ?? Math.min(100, r.ruleScore * 20)}%`;
  $("host").textContent = r.host;
  $("source").textContent = SOURCE[r.source] || "";

  $("reasons-section").hidden = !r.reasons.length;
  $("reasons-title").textContent = r.level === "safe" ? "안전하다고 본 이유" : "위험하다고 본 이유";
  const ol = $("reasons");
  ol.replaceChildren(...r.reasons.map((x) => Object.assign(document.createElement("li"), { textContent: x.text })));

  const btn = $("trust-btn");
  btn.hidden = r.source === "trusted_list";
  const trusted = r.source === "user_whitelist";
  btn.textContent = trusted ? `신뢰 해제 (${r.registeredDomain})` : `이 사이트 신뢰하기 (${r.registeredDomain})`;
  btn.onclick = async () => {
    const next = await chrome.runtime.sendMessage({
      type: "setTrusted", trusted: !trusted, domain: r.registeredDomain, tabId: tab.id, url: tab.url,
    });
    render(next, tab);
  };
}

(async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab && !tab.url && tab.pendingUrl) tab.url = tab.pendingUrl; // 아직 로딩 중인 페이지
  if (!tab || !tab.url) return render(null, tab);
  const result = await chrome.runtime.sendMessage({ type: "getResult", tabId: tab.id, url: tab.url });
  render(result, tab);
})();
