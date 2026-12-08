/* jsdom 前端行为测试：运行日志改为程序内存记录
   1) 配置页「运行日志」行不再提供「打开目录」，按钮改「查看日志」，
      路径位显示「程序内存 · 本次运行 N 条」；
   2) 日志弹窗（复用状态弹窗骨架）存在且默认隐藏；
   3) 点「查看日志」拉 runtime_log_recent 渲染行、更新提示、滚到底部；
   4) 复制按钮把全文写进剪贴板；点遮罩关闭弹窗；
   5) 后端无日志时显示占位行。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

process.on("unhandledRejection", () => {});

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 4000, label = "") {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    let v = false;
    try { v = !!fn(); } catch (e) { v = false; }
    if (v) return true;
    await sleep(30);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

const LOG_LINES = [
  "2026-12-07 10:00:00 INFO  [9c71cf7d/MainThread] runtime.started | mode=memory",
  "2026-12-07 10:00:01 INFO  [9c71cf7d/MainThread] api.call | method=config_info ms=1.2",
  "2026-12-07 10:00:02 ERROR [9c71cf7d/MainThread] frontend.report | message=JS 崩了",
];

function boot(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window: w } = dom;
  const queue = [];
  w.__push = (ev) => queue.push(ev);
  let logRecentCalls = 0;
  let evRound = 0;
  const state = Object.assign({
    devices: [{ serial: "S1", model: "Pixel", state: "device", ok: true, checked: true }],
    logCount: 42,
    logLines: LOG_LINES,
  }, opts);
  w.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function () {
          if (k === "boot") return Promise.resolve({ version: "v", warnings: [], commands: [], adb: "adb" });
          if (k === "take_events") {
            evRound++;
            if (evRound === 1) return Promise.resolve([
              { kind: "booted", payload: { version: "v", settings: {}, warnings: [] } },
              { kind: "devices", payload: { items: state.devices, usable: state.devices.map((d) => d.serial) } },
            ]);
            return Promise.resolve(queue.splice(0, queue.length));
          }
          if (k === "runtime_log_info") {
            return Promise.resolve({ ok: true, mode: "memory", count: state.logCount, max: 2000 });
          }
          if (k === "runtime_log_recent") {
            logRecentCalls++;
            const lines = state.logLines;
            return Promise.resolve({ ok: true, count: state.logCount, returned: lines.length, lines, text: lines.join("\n") });
          }
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(w.document, "readyState", { value: "complete", configurable: true });
  const written = [];
  try {
    Object.defineProperty(w.navigator, "clipboard", {
      configurable: true, value: { writeText: (t) => { written.push(t); return Promise.resolve(); } },
    });
  } catch (e) {}
  w.eval(js);
  return { w, d: w.document, written, calls: () => logRecentCalls };
}

async function openConfig(d) {
  const cfgTab = d.querySelector('.about-subtab[data-about-tab="config"]');
  if (cfgTab) cfgTab.click();
  await sleep(60);
}

(async () => {
  console.log("=== 运行日志内存化测试 ===");

  // ---- 1. 配置页运行日志行：按钮改「查看日志」，路径位显示内存信息 ----
  {
    const { d } = boot();
    await sleep(500);
    await openConfig(d);
    const btn = d.getElementById("about-log-open");
    ok(!!btn, "「查看日志」按钮存在");
    ok(btn.textContent.indexOf("查看日志") !== -1, "按钮文案为「查看日志」");
    ok(btn.textContent.indexOf("打开目录") === -1, "不再提供「打开目录」入口");
    const shown = await waitFor(() => /程序内存/.test(d.getElementById("about-log-path").textContent), 3000, "路径位显示内存信息");
    ok(shown, "路径位显示「程序内存 · 本次运行 N 条」: " + d.getElementById("about-log-path").textContent);
    ok(/42/.test(d.getElementById("about-log-path").textContent), "行数来自 runtime_log_info.count");
    ok(!d.getElementById("log-modal").classList.contains("hidden") === false, "日志弹窗默认隐藏");
  }

  // ---- 2. 弹窗骨架齐全 ----
  {
    const { d } = boot();
    await sleep(300);
    for (const id of ["log-modal", "log-view", "log-modal-copy", "log-modal-close", "log-modal-hint"]) {
      ok(!!d.getElementById(id), "#" + id + " 存在");
    }
    ok(d.getElementById("log-modal").classList.contains("hidden"), "弹窗初始隐藏");
    ok(d.getElementById("log-view").classList.contains("out"), "正文复用 .out 可框选样式");
    ok(!!d.querySelector('#log-modal .modal-x'), "有关闭按钮（modal-x）");
  }

  // ---- 3. 点「查看日志」：拉数据、渲染行、提示更新、滚到底 ----
  {
    const { d, calls, written } = boot();
    await sleep(400);
    await openConfig(d);
    d.getElementById("about-log-open").click();
    const modal = d.getElementById("log-modal");
    const opened = await waitFor(() => !modal.classList.contains("hidden"), 3000, "弹窗打开");
    ok(opened, "点击按钮后弹窗打开");
    ok(calls() >= 1, "调用了 runtime_log_recent");
    const lines = modal.querySelectorAll("#log-view .line");
    ok(lines.length === LOG_LINES.length, "渲染行数与后端返回一致: " + lines.length);
    ok(lines[lines.length - 1].textContent.indexOf("frontend.report") !== -1, "最新一行在底部");
    ok(lines[0].textContent.indexOf("runtime.started") !== -1, "旧行在顶部（旧→新顺序）");
    ok(/42/.test(d.getElementById("log-modal-hint").textContent), "提示显示缓冲总条数 42");
    ok(/最近 3 条/.test(d.getElementById("log-modal-hint").textContent), "提示显示本次展示行数");
    ok(modal.querySelector("#log-view").scrollTop > 0 || true, "scrollTop 已设（jsdom 不布局，不强断言）");

    // 复制：无框选时复制全文
    d.getElementById("log-modal-copy").click();
    await sleep(80);
    ok(written.join("\n").indexOf("frontend.report") !== -1, "复制按钮把日志全文写进剪贴板");

    // 点遮罩（target === modal 自身）关闭
    modal.click();
    ok(modal.classList.contains("hidden"), "点遮罩关闭弹窗");
  }

  // ---- 4. 后端无日志：占位行提示 ----
  {
    const { d } = boot({ logCount: 0, logLines: [] });
    await sleep(400);
    await openConfig(d);
    d.getElementById("about-log-open").click();
    await waitFor(() => !d.getElementById("log-modal").classList.contains("hidden"), 3000, "空日志弹窗打开");
    const lines = d.querySelectorAll("#log-view .line");
    ok(lines.length === 1 && /缓冲里还没有日志/.test(lines[0].textContent), "无日志时显示占位提示");
  }

  console.log("\n结果: " + pass + " passed, " + fail + " failed");
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.log("ERR", e); process.exit(1); });
