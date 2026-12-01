/* jsdom 前端行为测试：按包过滤时 pid 变化不应清空历史日志

   回归场景：用户选中「按包」过滤某应用后长时间把程序置于后台。期间应用可能
   被系统回收重启，pid 变化。旧实现的 pid 刷新定时器每 5 秒先 delete 当前设备
   的全部 pid 缓存、再重解析——重解析只拿到「当前运行」的新 pid，随后
   renderLogcat() 全量重建时用新 pid 过滤整个历史缓冲，旧 pid 的历史行全部被
   过滤掉，视图只剩新 pid 刚产生的少数几行；而计数走后端累计值（未按包过滤），
   仍是几万行，于是出现「数据被清空、计数却很大」的矛盾（用户实报）。

   修复后：pid 缓存按「该包在本次会话内用过的所有 pid」累积（并集），定时器
   强制重解析并合并，旧 pid 的历史行继续保留，新 pid 的新行也能显示。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

process.on("unhandledRejection", () => {});

let pass = 0, fail = 0;
function ok(cond, name, extra) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name + (extra ? "（" + extra + "）" : "")); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 4000, label = "") {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    let v = false;
    try { v = !!fn(); } catch (e) { v = false; }
    if (v) return true;
    await sleep(20);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

function mkEnv(opts) {
  opts = opts || {};
  // pidof 的返回值由外部控制：初始 100，测试里改成 200 模拟应用重启
  const state = { pids: (opts.pids0 || ["100"]) };
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  let round = 0, pidRound = 0;
  const queue = [];
  const pkgTimerFns = [];
  const origSetInterval = window.setInterval.bind(window);
  const origClearInterval = window.clearInterval.bind(window);
  // 捕获 PKG_PID_REFRESH_MS(5000) 的定时器回调，测试里手动触发，避免真等 5 秒
  window.setInterval = (fn, ms) => {
    if (ms === 5000) { pkgTimerFns.push(fn); return -1000 - pkgTimerFns.length; }
    return origSetInterval(fn, ms);
  };
  window.clearInterval = (id) => {
    if (typeof id === "number" && id <= -1000) return;
    return origClearInterval(id);
  };
  window.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function (...args) {
          if (k === "boot") {
            return Promise.resolve({ version: "v-test", warnings: [], commands: [],
                                     adb: "adb", settings: {} });
          }
          if (k === "take_events") {
            const first = [
              { kind: "booted", payload: { version: "v-test", warnings: [], commands: [], settings: {} } },
              { kind: "devices", payload: { items: [
                { serial: "A1", model: "Pixel", state: "device", ok: true, checked: true },
              ] } },
            ];
            const b = round === 0 ? first : (queue.shift() || []);
            round++;
            return Promise.resolve(b);
          }
          if (k === "logcat_packages") {
            return Promise.resolve({ ok: true, packages: ["com.demo.app", "com.other"] });
          }
          if (k === "logcat_pidof") {
            pidRound++;
            return Promise.resolve({ ok: true, pids: state.pids.slice() });
          }
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(window.document, "readyState",
    { value: "complete", configurable: true });
  window.eval(js);
  return {
    window, doc: window.document, state,
    push: (b) => queue.push(b),
    firePkgTimer: () => pkgTimerFns.slice().forEach((f) => f()),
  };
}

const click = (w, el) => el.dispatchEvent(new w.Event("click", { bubbles: true }));
const lcEv = (p) => ({ kind: "logcat", payload: p });
const line = (pid, tag, msg) => ({
  level: "D", pid, tid: pid, tag, msg, exc: false,
  raw: "12-01 13:52:52.153  " + pid + "  " + pid + " D " + tag + ": " + msg,
});
const viewText = (doc) => doc.getElementById("lc-view").textContent;

(async () => {
  console.log("\n[1] 按包过滤：pid 变化后历史日志仍保留");
  const { window, doc, push, firePkgTimer, state } = mkEnv();
  await waitFor(() => doc.getElementById("pill").textContent === "已就绪", 4000, "booted");
  const tab = doc.querySelector('.tab-btn[data-tab="logcat"]');
  if (tab) click(window, tab);
  await waitFor(() => !!doc.getElementById("lc-pkg"), 3000, "pkg 控件");

  // 选包 com.demo.app（首次 pidof 返回 100）
  click(window, doc.getElementById("lc-pkg"));
  await waitFor(() => doc.querySelectorAll("#lc-pkg-list .pkg-item").length >= 1, 3000, "包列表");
  const it = Array.from(doc.querySelectorAll("#lc-pkg-list .pkg-item"))
    .find((o) => o.dataset.pkg === "com.demo.app");
  click(window, it);
  await waitFor(() => doc.getElementById("lc-pkg-label").textContent === "com.demo.app", 3000, "选包");
  await sleep(200);   // 等 pid=100 解析完成

  // 开始监控
  click(window, doc.getElementById("lc-start"));
  await sleep(100);
  push([lcEv({ serial: "A1", status: "running" })]);
  await sleep(200);

  // 推送旧 pid=100 的两行历史日志
  push([lcEv({ serial: "A1", status: "append",
    lines: [line("100", "OldTag", "history-old-a"), line("100", "OldTag", "history-old-b")],
    total: 2, exc: 0 })]);
  await sleep(300);
  ok(viewText(doc).includes("history-old-a"), "pid=100 的历史行先显示");

  // 模拟应用重启：pidof 改为返回 200，触发 pid 刷新定时器
  state.pids = ["200"];
  firePkgTimer();
  // 等 pidof(200) 返回 + renderLogcat 重建完成（缓存里 hist-a 数量变化不可见，
  // 用 view 文本稳定为判据）
  await waitFor(() => viewText(doc).includes("history-old-a"), 3000, "重建后历史行");
  // 再等一小段，确保没有「先短暂保留、随后被异步重建抹掉」的抖动
  await sleep(200);
  ok(viewText(doc).includes("history-old-a"),
     "pid 变 200 后，pid=100 的历史行仍保留",
     viewText(doc).slice(0, 120));

  // 新 pid 的新行
  push([lcEv({ serial: "A1", status: "append",
    lines: [line("200", "NewTag", "fresh-new")], total: 3, exc: 0 })]);
  await waitFor(() => viewText(doc).includes("fresh-new"), 3000, "新 pid 行渲染");
  ok(viewText(doc).includes("fresh-new"), "pid=200 的新行也能显示");
  ok(viewText(doc).includes("history-old-a"), "新行到达后历史行仍在（视图重建不丢）");

  window.close();
  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
