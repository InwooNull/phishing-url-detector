// 테스트용 Chrome 프로필을 띄워 확장 프로그램을 설치하고 동작을 확인한다 (CDP over pipe).
// usage: node extension/tests/chrome_e2e.mjs <chrome.exe> <extension dir> <profile dir> <out dir>
import { spawn } from "node:child_process";
import { writeFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";

const [chromePath, extDir, profileDir, outDir] = process.argv.slice(2);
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
    await send("Target.activateTarget", { targetId: tab.targetId });
    let res = "";
    for (let k = 0; k < 5 && res !== "ok"; k++) {
      await sleep(1000);
      res = await evalIn(sw.sessionId, `(async () => { const w = await chrome.windows.getLastFocused(); await chrome.windows.update(w.id, { focused: true });
        return chrome.action.openPopup({ windowId: w.id }).then(() => 'ok', (e) => 'err: ' + e.message); })()`);
    }
    log("openPopup", match, res);
    await sleep(1500);
    const { targetInfos: t2 } = await send("Target.getTargets");
    const popup = t2.find((t) => t.url.endsWith("/popup/popup.html"));
    if (!popup) { log("popup target not found"); continue; }
    const { sessionId } = await send("Target.attachToTarget", { targetId: popup.targetId, flatten: true });
    const shot = await send("Page.captureScreenshot", { format: "png" }, sessionId);
    writeFileSync(join(outDir, name + ".png"), Buffer.from(shot.data, "base64"));
    log("saved", name);
    await send("Target.closeTarget", { targetId: popup.targetId }).catch(() => {});
    await sleep(500);
  }
} catch (e) {
  console.error("ERROR", e.message);
} finally {
  await send("Browser.close").catch(() => {});
  setTimeout(() => process.exit(0), 1000);
}
