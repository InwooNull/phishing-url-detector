// 경고 화면: 주소창의 ?url= 에 담긴 원래 주소를 background 에 다시 물어서 판단 결과를 보여준다.
// 확장 프로그램 안의 페이지라서 chrome.runtime 으로 background 와 대화할 수 있다.

const $ = (id) => document.getElementById(id);
const original = new URLSearchParams(location.search).get("url") || "";

function render(r) {
  $("url").textContent = original;
  if (!r || r.status !== "ok") {
    $("prob").textContent = "결과를 가져오지 못했습니다.";
    return;
  }
  $("card").dataset.state = r.level;
  $("host").textContent = r.host;
  const pct = r.prob === null ? null : Math.round(r.prob * 100);
  $("prob").textContent = pct === null ? `규칙 점수 ${r.ruleScore}` : `피싱 확률 ${pct}%`;
  $("meter-fill").style.width = `${pct ?? Math.min(100, r.ruleScore * 20)}%`;
  $("reasons-section").hidden = !r.reasons.length;
  $("reasons").replaceChildren(...r.reasons.slice(0, 3).map((x) => Object.assign(document.createElement("li"), { textContent: x.text })));
}

$("back-btn").onclick = () => {
  // 이전 페이지가 있으면 뒤로, 없으면(새 탭에서 바로 열린 경우) 새 탭 페이지로
  if (history.length > 1) history.back();
  else chrome.runtime.sendMessage({ type: "leave" });
};

$("proceed-btn").onclick = () => {
  chrome.runtime.sendMessage({ type: "proceed", url: original });
};

(async () => {
  const tab = await chrome.tabs.getCurrent();
  const result = await chrome.runtime.sendMessage({ type: "getResult", tabId: tab.id, url: location.href });
  render(result);
})();
