/* 启动优化（第 83 轮）：
 *   1) default_save_dir 不再串行挡住 boot()（卡死时 boot 也必须立刻发出）；
 *   2) booted 载荷里的 save_dir_effective 直接回填保存目录（不等桥接往返）；
 *   3) 启动各阶段写入 window.__adbdcTiming 并随 frontend.report 上报，
 *      下一次现场日志可据此区分「WebView2 导航慢」还是「前端启动链等待」。
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

let pass = 0, fail = 0;
function ok(c, n) {
  if (c) { pass++; console.log("  ✓ " + n); }
  else { fail++; console.log("  ✗ " + n); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 5000, label = "") {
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
  const o = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const reports = [];
  const calls = [];
  const impl = {
    default_save_dir: () => {
      calls.push("default_save_dir");
      return o.saveDirHang ? new Promise(() => {}) : Promise.resolve({ dir: o.saveDir || "" });
    },
    boot: () => { calls.push("boot"); return Promise.resolve({ ok: true }); },
    take_events: () => Promise.resolve(pending.splice(0)),
    save_settings: () => Promise.resolve({ ok: true }),
    report_frontend_log: (lv, msg, extra) => {
      reports.push({ lv, msg, extra: extra || {} });
      return Promise.resolve({ ok: true });
    },
  };
  const pending = [];
  window.pywebview = { api: impl };
  Object.defineProperty(window.document, "readyState",
                        { value: "complete", configurable: true });
  window.eval(js);
  return { window, reports, calls, pending };
}

(async () => {
  console.log("\n[1] default_save_dir 卡死时 boot 立即发出");
  {
    const t0 = Date.now();
    const { window } = mkEnv({ saveDirHang: true });
    // 等 boot 真正发出（bootRequest 阶段标记在调用 boot() 前写入）
    const bootedSent = await waitFor(() => {
      const t = window.__adbdcTiming || {};
      return typeof t.bootRequest === "number";
    }, 3000, "bootRequest 计时");
    const elapsed = Date.now() - t0;
    ok(bootedSent, "已进入 boot 调用阶段");
    ok(elapsed < 3000, "boot 不被 default_save_dir 串行等待（实测 " + elapsed + "ms）");
    window.close();
  }

  console.log("\n[2] booted.save_dir_effective 直接回填保存目录");
  {
    const { window, pending } = mkEnv({ saveDirHang: true });
    pending.push({ kind: "booted", payload: {
      version: "v-test", warnings: [], adb: "adb", commands: [], settings: {},
      save_dir_effective: "C:\\Effective\\Shots", state_labels: [],
      lc_buffers: [], adb_ok: true,
    } });
    ok(await waitFor(() => window.document.getElementById("pill").textContent === "已就绪",
                     4000, "已就绪"), "收到 booted 后进入已就绪");
    ok(window.document.getElementById("tool-dir").value === "C:\\Effective\\Shots",
       "保存目录按 save_dir_effective 回填（不依赖 default_save_dir 返回）");
    window.close();
  }

  console.log("\n[3] 启动分段计时写入 __adbdcTiming 并随上报落到后端日志");
  {
    const { window, reports, pending } = mkEnv({ saveDir: "" });
    ok(await waitFor(() => window.__adbdcBootStage === "boot-call",
                     3000, "进入 boot-call"), "boot 阶段已开始");
    pending.push({ kind: "booted", payload: {
      version: "v-test", warnings: [], adb: "adb", commands: [], settings: {},
      state_labels: [], lc_buffers: [], adb_ok: true,
    } });
    ok(await waitFor(() => window.__adbdcBootStage === "booted",
                     4000, "booted 阶段"), "booted 事件已处理");
    const timing = window.__adbdcTiming || {};
    // index.html 的内联脚本在 jsdom outside-only 下不执行，故从 eval 起校验
    ["eval", "start", "api", "bootCall", "bootRequest", "bootResponse", "booted"]
      .forEach((k) => {
        ok(typeof timing[k] === "number" && timing[k] >= 0,
           "计时阶段 " + k + " 已记录（" + timing[k] + "ms）");
      });
    const byMsg = {};
    reports.forEach((r) => { byMsg[r.msg] = r; });
    ["boot.bridge_ready", "boot.call.begin", "boot.call.result", "boot.booted"]
      .forEach((msg) => {
        const r = byMsg[msg];
        ok(!!r, "上报包含 " + msg);
        ok(!!r && typeof r.extra.ms === "number",
           msg + " 携带 ms 计时段（" + (r && r.extra && r.extra.ms) + "）");
      });
    window.close();
  }

  console.log("\n结果： " + pass + " 通过 / " + fail + " 失败\n");
  process.exit(fail > 0 ? 1 : 0);
})();
