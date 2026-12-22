// 테스트용 Chrome 프로필을 띄워 확장 프로그램을 설치하고 동작을 확인한다 (CDP over pipe).
// usage: node extension/tests/chrome_e2e.mjs <chrome.exe> <extension dir> <profile dir> <out dir> [core|warning]
// 마지막 인자로 한 부분만 돌릴 수 있다. 프로필 폴더를 다르게 주면 두 부분을 동시에 돌려도 된다.
import { spawn } from "node:child_process";
import { writeFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { createServer } from "node:http";

const [chromePath, extDir, profileDir, outDir, part = "all"] = process.argv.slice(2);
mkdirSync(outDir, { recursive: true });

const chrome = spawn(chromePath, [
  `--user-data-dir=${profileDir}`,
  "--remote-debugging-pipe",
  "--enable-unsafe-extension-debugging",
  "--no-first-run",
  "--no-default-browser-check",
  "--window-size=1200,800",
  "about:blank",
], { stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"] });

const toChrome = chrome.stdio[3];
const fromChrome = chrome.stdio[4];
let buf = "";
let nextId = 1;
const pending = new Map();
const listeners = [];
fromChrome.on("data", (chunk) => {
  buf += chunk.toString("utf8");
  let i;
  while ((i = buf.indexOf("\0")) >= 0) {
    const msg = JSON.parse(buf.slice(0, i));
    buf = buf.slice(i + 1);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? reject(new Error(JSON.stringify(msg.error))) : resolve(msg.result);
    } else listeners.forEach((l) => l(msg));
  }
});
function send(method, params = {}, sessionId) {
  const id = nextId++;
  const m = { id, method, params };
  if (sessionId) m.sessionId = sessionId;
  toChrome.write(JSON.stringify(m) + "\0");
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); reject(new Error("timeout " + method)); } }, 20000);
  });
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log(...a);

async function swSession(extId) {
  for (let k = 0; k < 20; k++) {
    const { targetInfos } = await send("Target.getTargets");
    const sw = targetInfos.find((t) => t.type === "service_worker" && t.url.startsWith(`chrome-extension://${extId}/`));
    if (sw) {
      const { sessionId } = await send("Target.attachToTarget", { targetId: sw.targetId, flatten: true });
      for (let j = 0; j < 20; j++) { // 붙자마자는 chrome.* 가 아직 없을 수 있어서 기다린다
        const r = await send("Runtime.evaluate", { expression: "typeof chrome !== 'undefined' && !!chrome.tabs", returnByValue: true }, sessionId);
        if (r.result.value) break;
        await sleep(250);
      }
      return { sessionId, targetId: sw.targetId };
    }
    await sleep(500);
  }
  throw new Error("service worker not found");
}
async function evalIn(sessionId, expression) {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, sessionId);
  if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
  return r.result.value;
}

const TEST_URLS = [
  "http://192.0.2.1:8080/admin/login.php",
  "https://paypal.com.secure-login.invalid/webscr?cmd=_login",
  "https://www.paypa1-secure.invalid/login/verify",
  "https://www.google.com/",
  "https://github.com/torvalds/linux",
  "https://www.ssu.ac.kr/",
  "chrome://version/",
];

const STATE_EXPR = `(async () => {
  const tabs = await chrome.tabs.query({});
  return Promise.all(tabs.map(async (t) => {
    const r = (await chrome.storage.session.get('tab:' + t.id))['tab:' + t.id];
    return { tabId: t.id, url: t.url, badge: await chrome.action.getBadgeText({ tabId: t.id }),
      level: r && r.level, status: r && r.status, prob: r && r.prob, source: r && r.source,
      reasons: r && r.reasons && r.reasons.map((x) => x.text) };
  }));
})()`;

try {
  await sleep(1500);
  const { id: extId } = await send("Extensions.loadUnpacked", { path: extDir });
  log("installed extension id:", extId);
  let sw = await swSession(extId);
  log("service worker running");

  const tabIds = [];
  for (const url of TEST_URLS) {
    const { targetId } = await send("Target.createTarget", { url });
    tabIds.push(targetId);
    await sleep(800);
  }
  await sleep(3000);
  // 이미 열린 탭(about:blank)에서 응답 없는 주소로 이동 → 서버 응답 전에 배지가 떠야 함
  await evalIn(sw.sessionId, `(async()=>{const [t]=(await chrome.tabs.query({})).filter(t=>t.url==='about:blank'); await chrome.tabs.update(t.id,{url:'http://192.0.2.2/signin/verify-account'}); return 1})()`);
  await sleep(3000);
  const state = await evalIn(sw.sessionId, STATE_EXPR.replace("url: t.url,", "url: t.url, pendingUrl: t.pendingUrl,"));
  writeFileSync(join(outDir, "state.json"), JSON.stringify(state, null, 2));
  for (const s of state) log(JSON.stringify(s));

  if (part !== "warning") {
  // 서비스 워커 강제 종료 → 새 주소로 이동했을 때 다시 깨어나서 분석하는지
  await send("Target.closeTarget", { targetId: sw.targetId }).catch((e) => log("closeTarget:", e.message));
  await sleep(1500);
  const { targetInfos: before } = await send("Target.getTargets");
  log("SW alive after stop?", before.some((t) => t.type === "service_worker" && t.url.includes(extId)));
  const { targetId: newTab } = await send("Target.createTarget", { url: "https://login-verify.kbstar-secure.invalid/account/update" });
  await sleep(4000);
  sw = await swSession(extId);
  const after = (await evalIn(sw.sessionId, STATE_EXPR)).filter((s) => s.url.includes("kbstar-secure"));
  log("after SW restart:", JSON.stringify(after));
  writeFileSync(join(outDir, "state_after_restart.json"), JSON.stringify(after, null, 2));

  // 팝업 스크린샷: 해당 탭을 앞으로 가져오고 openPopup → 팝업 타깃 캡처
  for (const [name, match] of [["popup_danger", "paypal.com.secure-login"], ["popup_typo", "paypa1-secure"], ["popup_ip_loading", "192.0.2.1"], ["popup_safe", "ssu.ac.kr"], ["popup_trusted", "github.com"]]) {
    const { targetInfos } = await send("Target.getTargets");
    const tab = targetInfos.find((t) => t.type === "page" && t.url.includes(match));
    if (!tab) { log("no tab for", match); continue; }
    // 팝업 캡처가 가끔 멈춰서(창 포커스 문제) 최대 3번 다시 시도한다
    let saved = false;
    for (let attempt = 0; attempt < 3 && !saved; attempt++) {
      await send("Target.activateTarget", { targetId: tab.targetId });
      let res = "";
      for (let k = 0; k < 5 && res !== "ok"; k++) {
        await sleep(1000);
        res = await evalIn(sw.sessionId, `(async () => { const w = await chrome.windows.getLastFocused(); await chrome.windows.update(w.id, { focused: true });
          return chrome.action.openPopup({ windowId: w.id }).then(() => 'ok', (e) => 'err: ' + e.message); })()`);
      }
      log("openPopup", match, res, "attempt", attempt + 1);
      await sleep(1500);
      const { targetInfos: t2 } = await send("Target.getTargets");
      const popup = t2.find((t) => t.url.endsWith("/popup/popup.html"));
      if (!popup) { log("popup target not found"); continue; }
      try {
        const { sessionId } = await send("Target.attachToTarget", { targetId: popup.targetId, flatten: true });
        const shot = await send("Page.captureScreenshot", { format: "png" }, sessionId);
        writeFileSync(join(outDir, name + ".png"), Buffer.from(shot.data, "base64"));
        log("saved", name);
        saved = true;
      } catch (e) {
        log("capture failed:", e.message);
      }
      await send("Target.closeTarget", { targetId: popup.targetId }).catch(() => {});
      await sleep(800);
    }
  }

  }

  if (part !== "core") {
  // ---- 경고 화면 테스트 (주소는 모두 접속이 안 되는 테스트용 주소만 사용) ----
  const WARNING_PREFIX = `chrome-extension://${extId}/warning/warning.html`;
  const warning = { checks: {} };
  const tabsNow = () => evalIn(sw.sessionId, `chrome.tabs.query({}).then(ts => ts.map(t => ({ id: t.id, url: t.url, pendingUrl: t.pendingUrl, title: t.title })))`);
  const pageTarget = async (pred) => (await send("Target.getTargets")).targetInfos.find((t) => t.type === "page" && pred(t.url));
  async function inPage(targetId, expression) {
    const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, sessionId);
    return r.result.value;
  }

  // (1) 위험 주소로 새 탭 → 경고 화면으로 바뀌어야 함, (2) 안전 주소(google)는 그대로
  const danger1 = "https://paypal.com.secure-login.invalid/webscr?cmd=_login";
  const all1 = await tabsNow();
  const dTab = all1.find((t) => (t.url || "").startsWith(WARNING_PREFIX) && decodeURIComponent(t.url).includes(danger1));
  const gTab = all1.find((t) => (t.url || "").startsWith("https://www.google.com"));
  warning.checks.danger_new_tab_redirected = !!dTab;
  warning.checks.safe_google_not_redirected = !!gTab && !gTab.url.startsWith(WARNING_PREFIX);
  // 이미 열린 탭에서 이동한 경우(192.0.2.2)도 경고 화면이어야 함
  warning.checks.danger_existing_tab_redirected = all1.some((t) => (t.url || "").startsWith(WARNING_PREFIX) && decodeURIComponent(t.url).includes("192.0.2.2"));
  // 무한 리다이렉트가 없는지: 몇 초 뒤에도 같은 경고 화면 주소 하나뿐인지
  await sleep(2000);
  const all1b = await tabsNow();
  warning.checks.no_redirect_loop = dTab ? all1b.find((t) => t.id === dTab.id).url === dTab.url : false;

  // (4) 경고 화면 캡처
  const wt = await pageTarget((u) => u.startsWith(WARNING_PREFIX) && decodeURIComponent(u).includes(danger1));
  if (wt) {
    await send("Target.activateTarget", { targetId: wt.targetId });
    await sleep(1000);
    const { sessionId } = await send("Target.attachToTarget", { targetId: wt.targetId, flatten: true });
    const shown = await send("Runtime.evaluate", { expression: `({ host: document.getElementById('host').textContent, prob: document.getElementById('prob').textContent,
      reasons: [...document.querySelectorAll('#reasons li')].map(li => li.textContent) })`, returnByValue: true }, sessionId);
    warning.shown = shown.result.value;
    const shot = await send("Page.captureScreenshot", { format: "png" }, sessionId);
    writeFileSync(join(outDir, "warning_danger.png"), Buffer.from(shot.data, "base64"));
    log("saved warning_danger", JSON.stringify(warning.shown));
  }
  // 경고 화면 탭에서도 배지는 '위험' 이어야 함
  if (dTab) warning.checks.badge_on_warning_tab = await evalIn(sw.sessionId, `chrome.action.getBadgeText({ tabId: ${dTab.id} })`);

  // (3) "위험을 알고 계속 이동" → 우회 목록에 들어가고 원래 주소로 이동
  const danger2 = "http://192.0.2.3/login/verify-account.php";
  await send("Target.createTarget", { url: danger2 });
  await sleep(3000);
  const wt2 = await pageTarget((u) => u.startsWith(WARNING_PREFIX) && decodeURIComponent(u).includes("192.0.2.3"));
  warning.checks.proceed_target_redirected = !!wt2;
  if (wt2) {
    await inPage(wt2.targetId, `setTimeout(() => document.getElementById('proceed-btn').click(), 100), 1`);
    await sleep(3000);
    const bypass = await evalIn(sw.sessionId, `chrome.storage.session.get('bypass').then(r => r.bypass || [])`);
    const t3 = (await tabsNow()).find((t) => (t.url || "").includes("192.0.2.3") || (t.pendingUrl || "").includes("192.0.2.3"));
    warning.after_proceed = { bypass, tab: t3 };
    warning.checks.proceed_added_bypass = bypass.includes("192.0.2.3");
    // 테스트 주소는 응답이 없는 주소라 이동이 '진행 중(pendingUrl)'으로 남는다. 원래 주소로 이동을 시작했고
    // 다시 경고 화면으로 끌려가지 않았으면 통과로 본다.
    warning.checks.proceed_navigated_to_original = !!t3 && (t3.pendingUrl === danger2 || !(t3.url || "").startsWith(WARNING_PREFIX));
  }

  // "안전한 곳으로 돌아가기": 이미 열린 탭(about:blank 로 시작)에서 위험 주소로 이동 → 경고 → 돌아가기
  const { targetId: backTab } = await send("Target.createTarget", { url: "about:blank" });
  await sleep(1000);
  const backTabId = (await tabsNow()).filter((t) => t.url === "about:blank").pop().id;
  await evalIn(sw.sessionId, `chrome.tabs.update(${backTabId}, { url: 'http://192.0.2.4/signin/verify-account' }).then(() => 1)`);
  await sleep(3000);
  const beforeBack = (await tabsNow()).find((t) => t.id === backTabId);
  warning.checks.back_test_redirected = (beforeBack.url || "").startsWith(WARNING_PREFIX);
  await inPage(backTab, `setTimeout(() => document.getElementById('back-btn').click(), 100), 1`);
  await sleep(2500);
  const afterBack = (await tabsNow()).find((t) => t.id === backTabId);
  warning.after_back = afterBack;
  warning.checks.back_left_warning_page = !(afterBack.url || "").startsWith(WARNING_PREFIX);

  // 실제로 응답하는 서버로 확인: 내 컴퓨터(127.0.0.1)에서만 도는 빈 페이지 서버. 화면은 'local test page' 한 줄뿐이다.
  // (1) 경고 전에 접속 요청이 서버까지 가는지 센다 (2) "계속 이동"을 누르면 페이지가 정말 열리는지 본다
  let hits = 0;
  const server = createServer((req, res) => {
    if (req.url.startsWith("/signin")) hits++;
    res.setHeader("content-type", "text/html");
    res.end("<title>local test page</title>local test page");
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const localUrl = `http://127.0.0.1:${server.address().port}/signin/verify-account`;
  const { targetId: localTab } = await send("Target.createTarget", { url: "about:blank" });
  await sleep(1000);
  const localTabId = (await tabsNow()).filter((t) => t.url === "about:blank").pop().id;
  await evalIn(sw.sessionId, `chrome.tabs.update(${localTabId}, { url: '${localUrl}' }).then(() => 1)`);
  await sleep(2500);
  const localBefore = (await tabsNow()).find((t) => t.id === localTabId);
  warning.checks.live_server_warned = (localBefore.url || "").startsWith(WARNING_PREFIX);
  warning.live_server_requests_before_proceed = hits;
  if (warning.checks.live_server_warned) {
    await inPage(localTab, `setTimeout(() => document.getElementById('proceed-btn').click(), 100), 1`);
    await sleep(2500);
    const localAfter = (await tabsNow()).find((t) => t.id === localTabId);
    warning.checks.live_server_page_opened_after_proceed = localAfter.url === localUrl && localAfter.title === "local test page";
  }
  server.closeAllConnections();
  server.close();

  writeFileSync(join(outDir, "warning.json"), JSON.stringify(warning, null, 2));
  log("warning checks:", JSON.stringify(warning.checks), "requests before proceed:", hits);
  }
  log("DONE", part);
} catch (e) {
  console.error("ERROR", e.message);
  process.exitCode = 1;
} finally {
  await send("Browser.close").catch(() => {});
  setTimeout(() => process.exit(), 1000);
}
