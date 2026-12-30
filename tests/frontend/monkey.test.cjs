/* jsdom 前端测试：Monkey 压力测试面板
 *
 * 锁六件事：
 *   1) 工具区有「Monkey 测试」子 tab 与面板，参数元素齐全；
 *   2) 指定应用模式：读列表 → 渲染多选行 → 勾选多个包 → monkey_start 传多包；
 *   3) 全系统模式：切 radio 后隐藏应用区，monkey_start 传空 packages；
 *   4) 高级参数（事件占比 / 忽略选项）正确收集并透传；
 *   5) monkey_state 事件刷新按钮态与统计；结束有崩溃/ANR 时提示；
 *   6) 后端失败原因显示在界面（不静默）；切回 tab 主动拉取状态；
 *   7) 运行时长（分钟）透传、剩余时间展示、导出报告按钮调用 monkey_export_report。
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
const click = (w, el) => el.dispatchEvent(new w.Event("click", { bubbles: true }));

function mkEnv(overrides, stateEvents, settings) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const calls = [];
  const saved = [];
  const bootSettings = settings || {};
  const pending = [
    { kind: "booted", payload: { version: "v-test", warnings: [], adb: "adb",
                                 commands: [], settings: bootSettings } },
    { kind: "devices", payload: { items: [
      { serial: "A1", model: "Pixel", ok: true, checked: true, state: "device" },
    ] } },
  ];
  (stateEvents || []).forEach((e) => pending.push(e));
  const impl = {
    boot: () => Promise.resolve({ version: "v-test", warnings: [], adb: "adb",
                                  commands: [], settings: bootSettings }),
    take_events: () => Promise.resolve(pending.splice(0)),
    default_save_dir: () => Promise.resolve({ dir: "" }),
    save_settings: (patch) => { saved.push(patch); return Promise.resolve({ ok: true }); },
    appmgr_list: (serial, includeSystem) => {
      calls.push({ fn: "appmgr_list", args: [serial, includeSystem] });
      return Promise.resolve({ ok: true, serial: "A1",
        packages: ["com.foo.bar", "com.baz.app", "com.third"], total: 3 });
    },
    monkey_start: (...args) => {
      calls.push({ fn: "monkey_start", args });
      return Promise.resolve({ ok: true, devices: ["A1"],
        script: "monkey -p com.foo.bar 1000", desc: "指定应用(com.foo.bar)，1000 次事件" });
    },
    monkey_stop: (...args) => {
      calls.push({ fn: "monkey_stop", args });
      return Promise.resolve({ ok: true, stopped: ["A1"] });
    },
    monkey_state: (...args) => {
      calls.push({ fn: "monkey_state", args });
      return Promise.resolve({ ok: true, running: false, runs: [] });
    },
    monkey_export_report: (...args) => {
      calls.push({ fn: "monkey_export_report", args });
      return Promise.resolve({ ok: true, path: "monkey_report_20260101.txt",
        devices: ["A1"], crashes: 1, anrs: 0 });
    },
    ...(overrides || {}),
  };
  window.pywebview = {
    api: new Proxy(impl, {
      get(t, k) {
        if (k === "then") return undefined;
        if (k in t) return t[k];
        return () => Promise.resolve({ ok: true });
      },
    }),
  };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window, doc: window.document, calls, saved };
}

const savedMonkey = (env) => env.saved
  .filter((p) => Object.prototype.hasOwnProperty.call(p, "monkey_settings"))
  .map((p) => JSON.parse(p.monkey_settings));

const watchdog = setTimeout(() => {
  console.log("    (看门狗触发：疑似断言抛错导致未收尾)");
  process.exit(fail ? 1 : 0);
}, 30000);

(async () => {
  console.log("[A] 结构：子 tab + 面板 + 参数元素");
  {
    ok(/id="tool-tab-monkey"[^>]*data-tool-tab="monkey"/.test(html), "工具区有 Monkey 测试子 tab");
    ok(/id="tool-pane-monkey"[^>]*data-tool-pane="monkey"/.test(html), "Monkey 面板存在");
    ["monkey-mode-app", "monkey-mode-all", "monkey-load", "monkey-system",
     "monkey-search", "monkey-count", "monkey-picked", "monkey-list",
     "monkey-events", "monkey-throttle", "monkey-seed", "monkey-verbose",
     "monkey-minutes", "monkey-pct-touch", "monkey-ignore-crashes",
     "monkey-ignore-timeouts", "monkey-start", "monkey-stop", "monkey-export",
     "monkey-stats", "monkey-stat-remaining", "monkey-output"].forEach((id) => {
      ok(new RegExp('id="' + id + '"').test(html), "面板内有 #" + id);
    });
    ok(!/id="monkey-duration"/.test(html), "定时(秒)输入框已移除（只保留按时长运行）");
  }

  console.log("[B] 指定应用：读列表 + 多选 + 启动传多包");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-load"), 3000, "就绪");
    click(window, doc.getElementById("monkey-load"));
    ok(await waitFor(() => doc.querySelectorAll(".monkey-row").length === 3, 3000, "三行应用"),
      "点读取 → 渲染 3 个应用");
    // 勾选两个包
    const rows = doc.querySelectorAll(".monkey-row");
    const cb0 = rows[0].querySelector("input[type=checkbox]");
    const cb1 = rows[1].querySelector("input[type=checkbox]");
    cb0.checked = true; cb0.dispatchEvent(new window.Event("change", { bubbles: true }));
    cb1.checked = true; cb1.dispatchEvent(new window.Event("change", { bubbles: true }));
    ok(doc.querySelectorAll(".monkey-chip").length === 2, "勾选两个 → 两个已选 chip");
    // 设置参数 + 高级参数
    doc.getElementById("monkey-events").value = "500";
    doc.getElementById("monkey-throttle").value = "50";
    doc.getElementById("monkey-seed").value = "42";
    doc.getElementById("monkey-verbose").value = "2";
    // 事件数 / 时长互斥：本用例按事件数跑，时长不填（填了会被参数兜底清掉）。
    doc.getElementById("monkey-pct-touch").value = "40";
    doc.getElementById("monkey-ignore-crashes").checked = true;
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    const s = calls.filter((c) => c.fn === "monkey_start").pop();
    ok(!!s, "调了 monkey_start");
    ok(JSON.stringify(s.args[1]) === JSON.stringify(["com.foo.bar", "com.baz.app"]),
      "多包正确透传：" + JSON.stringify(s.args[1]));
    ok(s.args[2] === "500" && s.args[3] === "50" && s.args[4] === "42" && s.args[5] === "2",
      "事件数/间隔/种子/详细级别透传");
    ok(s.args[6].touch === "40", "事件占比 touch 透传");
    ok(s.args[7] === true && s.args[8] === true, "忽略崩溃/ANR 透传");
    ok(s.args[12] === "", "定时(秒)位保留空串占位（第 13 位）");
    ok(s.args[14] === "", "互斥：填事件数时时长保持空（第 15 位）");
  }

  console.log("[C] 全系统模式：隐藏应用区 + 传空 packages");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-mode-all"), 3000, "就绪");
    const all = doc.getElementById("monkey-mode-all");
    all.checked = true; all.dispatchEvent(new window.Event("change", { bubbles: true }));
    await sleep(20);
    ok(doc.getElementById("monkey-app-area").hidden === true, "全系统模式隐藏应用区");
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    const s = calls.filter((c) => c.fn === "monkey_start").pop();
    ok(JSON.stringify(s.args[1]) === JSON.stringify([]), "全系统模式传空 packages");
  }

  console.log("[D] 指定应用模式未选包：拦截且不下发");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-start"), 3000, "就绪");
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    ok(calls.filter((c) => c.fn === "monkey_start").length === 0,
      "未选应用且非全系统：不下发 monkey_start");
  }

  console.log("[E] monkey_state 事件刷新统计 / 崩溃提示 / 停止");
  {
    const ev = { kind: "monkey_state", payload: { running: true, runs: [
      { serial: "A1", script: "monkey -p com.foo.bar 1000", events: 350,
        crashes: 1, anrs: 0, output: ["Events injected: 350", "// CRASH: com.foo.bar"],
        elapsed: 12, stopped: false, error: "" },
    ] } };
    const { window, doc, calls } = mkEnv({}, [ev]);
    await waitFor(() => doc.getElementById("monkey-start"), 3000, "就绪");
    await waitFor(() => doc.getElementById("monkey-stat-events").textContent === "事件 350", 3000, "统计");
    ok(doc.getElementById("monkey-stat-events").textContent === "事件 350", "事件数刷新");
    ok(doc.getElementById("monkey-stat-crashes").textContent === "崩溃 1", "崩溃数刷新");
    ok(doc.getElementById("monkey-start").disabled === true, "运行中启动按钮禁用");
    ok(doc.getElementById("monkey-stop").disabled === false, "运行中停止按钮可用");
    ok(doc.getElementById("monkey-output").textContent.indexOf("CRASH") >= 0, "输出区显示 monkey 输出");
    click(window, doc.getElementById("monkey-stop"));
    await sleep(40);
    ok(calls.filter((c) => c.fn === "monkey_stop").length === 1, "点停止调 monkey_stop");
  }

  console.log("[F] 后端失败原因不静默 / 切回 tab 主动拉取状态");
  {
    const { window, doc } = mkEnv({
      monkey_start: () => Promise.resolve({ ok: false, reason: "请先勾选设备" }),
    });
    await waitFor(() => doc.getElementById("monkey-load"), 3000, "就绪");
    const all = doc.getElementById("monkey-mode-all");
    all.checked = true; all.dispatchEvent(new window.Event("change", { bubbles: true }));
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    ok(doc.body.textContent.indexOf("请先勾选设备") >= 0, "启动失败原因显示在界面");
  }
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.querySelector('.tool-subtab[data-tool-tab="monkey"]'), 3000, "就绪");
    // 模拟从别的 tab 切回 monkey
    click(window, doc.querySelector('.tool-subtab[data-tool-tab="monkey"]'));
    await sleep(40);
    ok(calls.filter((c) => c.fn === "monkey_state").length >= 1,
      "切回 Monkey tab 主动拉取 monkey_state");
  }

  console.log("[G] 定时剩余时间展示 / 定时已停止");
  {
    const ev = { kind: "monkey_state", payload: { running: true, runs: [
      { serial: "A1", script: "monkey 1000", events: 10, crashes: 0, anrs: 0,
        output: ["Events injected: 10"], elapsed: 5, stopped: false,
        auto_stopped: false, error: "", duration: 60, deadline: 9999999999,
        remaining: 55 },
    ] } };
    const { window, doc } = mkEnv({}, [ev]);
    await waitFor(() => doc.getElementById("monkey-stat-events"), 3000, "就绪");
    await waitFor(() => doc.getElementById("monkey-stat-remaining").hidden === false,
      3000, "剩余时间");
    ok(/剩余\s*\d+\s*秒/.test(doc.getElementById("monkey-stat-remaining").textContent),
      "运行中显示剩余秒数");
  }
  {
    const ev = { kind: "monkey_state", payload: { running: false, runs: [
      { serial: "A1", script: "monkey 1000", events: 100, crashes: 0, anrs: 0,
        output: ["Events injected: 100"], elapsed: 60, stopped: true,
        auto_stopped: true, error: "", duration: 60, deadline: 1,
        remaining: 0 },
    ] } };
    const { window, doc } = mkEnv({}, [ev]);
    await waitFor(() => doc.getElementById("monkey-stat-events"), 3000, "就绪");
    await waitFor(() => /定时已停止/.test(doc.getElementById("monkey-stat-remaining").textContent),
      3000, "定时已停止");
    ok(/定时已停止/.test(doc.getElementById("monkey-stat-remaining").textContent),
      "定时自动停止后显示「定时已停止」");
  }

  console.log("[H] 导出报告：按钮调用 monkey_export_report + 显示路径");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-export"), 3000, "就绪");
    click(window, doc.getElementById("monkey-export"));
    await sleep(40);
    const ex = calls.filter((c) => c.fn === "monkey_export_report").pop();
    ok(!!ex, "点导出报告调 monkey_export_report");
    ok(doc.body.textContent.indexOf("monkey_report_20260101.txt") >= 0,
      "导出成功后显示报告路径");
  }
  {
    const { window, doc } = mkEnv({
      monkey_export_report: () => Promise.resolve({ ok: false, reason: "no_data" }),
    });
    await waitFor(() => doc.getElementById("monkey-export"), 3000, "就绪");
    click(window, doc.getElementById("monkey-export"));
    await sleep(40);
    ok(doc.body.textContent.indexOf("还没有 Monkey 运行记录") >= 0,
      "无数据时显示友好提示（不静默）");
  }

  console.log("[I] 多设备：展示正在运行的设备，不被旧设备记录误导");
  {
    // 后端 _monkey_runs 按插入顺序保留历史：A1 已停（旧数据），B2 在运行。
    // 界面必须展示 B2，而不是数组第一项的 A1。
    const ev = { kind: "monkey_state", payload: { running: true, runs: [
      { serial: "A1", script: "monkey -p com.old 1000", events: 9999,
        crashes: 9, anrs: 9, output: ["OLD-DEVICE-OUTPUT"], elapsed: 100,
        running: false, stopped: true, done: true, error: "" },
      { serial: "B2", script: "monkey -p com.new 2000", events: 123,
        crashes: 2, anrs: 1, output: ["Events injected: 123", "NEW-DEVICE-OUTPUT"],
        elapsed: 5, running: true, stopped: false, done: false, error: "" },
    ] } };
    const { window, doc } = mkEnv({}, [ev]);
    await waitFor(() => doc.getElementById("monkey-stat-events"), 3000, "就绪");
    await waitFor(() => doc.getElementById("monkey-stat-events").textContent === "事件 123",
      3000, "运行中设备统计");
    ok(doc.getElementById("monkey-stat-events").textContent === "事件 123",
      "多设备时事件数取运行中的 B2，而非第一项旧设备 A1");
    ok(doc.getElementById("monkey-stat-crashes").textContent === "崩溃 2",
      "多设备时崩溃数取运行中的 B2");
    ok(doc.getElementById("monkey-output").textContent.indexOf("NEW-DEVICE-OUTPUT") >= 0
      && doc.getElementById("monkey-output").textContent.indexOf("OLD-DEVICE-OUTPUT") < 0,
      "输出区显示运行中设备输出，不含旧设备");
    ok(doc.getElementById("monkey-cmd-preview").textContent === "monkey -p com.new 2000",
      "命令预览显示运行中设备的命令");
  }

  console.log("[J] 崩溃提示只在 running→结束跃变时弹一次（不刷屏）");
  {
    const ended = { serial: "A1", script: "monkey 1000", events: 100,
      crashes: 3, anrs: 1, output: [], elapsed: 10, running: false,
      stopped: true, error: "" };
    const evs = [
      { kind: "monkey_state", payload: { running: true,
        runs: [{ ...ended, running: true, stopped: false }] } },
      { kind: "monkey_state", payload: { running: false, runs: [ended] } },
      { kind: "monkey_state", payload: { running: false, runs: [ended] } },
    ];
    const { window, doc } = mkEnv({}, evs);
    await waitFor(() => doc.getElementById("monkey-start"), 3000, "就绪");
    // 事件轮询首次在 400ms 后触发；等提示真正出现再计数。
    await waitFor(() => /Monkey 结束：/.test(doc.getElementById("status").textContent),
      3000, "结束提示");
    await sleep(60);
    const statusText = doc.getElementById("status").textContent;
    const hits = (statusText.match(/Monkey 结束：/g) || []).length;
    ok(hits === 1, "连续两次结束状态只提示一次结束（实际 " + hits + " 次）");
  }

  console.log("[J2] 后端失败原因（名单 push 失败等）须提示且只提示一次");
  {
    const bad = { serial: "A1", script: "monkey --pkg-whitelist-file /data/local/tmp/x",
      events: 0, crashes: 0, anrs: 0, output: [], elapsed: 0, running: false,
      started: 11111, error: "名单推送失败：device offline" };
    const evs = [
      { kind: "monkey_state", payload: { running: false, runs: [bad] } },
      { kind: "monkey_state", payload: { running: false, runs: [bad] } },
    ];
    const { doc } = mkEnv({}, evs);
    await waitFor(() => /Monkey 异常：名单推送失败/.test(
      doc.getElementById("status").textContent), 3000, "失败提示");
    await sleep(60);
    const hits = (doc.getElementById("status").textContent.match(/Monkey 异常：/g) || []).length;
    ok(hits === 1, "同一会话连续状态只提示一次错误（实际 " + hits + " 次）");
  }

  console.log("[K] 新参数：运行时长(分钟)/日志等级/同步Logcat 透传");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-load"), 3000, "就绪");
    click(window, doc.getElementById("monkey-load"));
    await waitFor(() => doc.querySelectorAll(".monkey-row").length === 3, 3000, "应用列表");
    const cb = doc.querySelectorAll(".monkey-row")[0].querySelector("input[type=checkbox]");
    cb.checked = true; cb.dispatchEvent(new window.Event("change", { bubbles: true }));
    // 只填时长，事件数留空；日志等级"详细"(2)；同步 logcat 默认勾选
    doc.getElementById("monkey-events").value = "";
    doc.getElementById("monkey-minutes").value = "5";
    doc.getElementById("monkey-verbose").value = "2";
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    const s = calls.filter((c) => c.fn === "monkey_start").pop();
    ok(!!s, "按时长运行也能下发 monkey_start");
    ok(s.args[2] === "", "事件数留空透传");
    ok(s.args[5] === "2", "日志等级(详细)透传为 verbose=2");
    ok(s.args[14] === "5", "运行时长(分钟)透传在第 15 位");
    ok(s.args[15] === true, "同步 Logcat 默认勾选透传");
  }

  console.log("[L] 结构：全选按钮 / 完整事件占比 / 日志路径区 / 二选一提示");
  {
    ["monkey-select-all", "monkey-minutes", "monkey-logcat", "monkey-logpaths",
     "monkey-pct-pinchzoom", "monkey-pct-trackball", "monkey-pct-permission",
     "monkey-pct-flip", "monkey-pct-anyevent", "monkey-pct-rotation"].forEach((id) => {
      ok(new RegExp('id="' + id + '"').test(html), "面板内有 #" + id);
    });
    ok(/运行时长/.test(html) && /日志等级/.test(html), "时长(分钟)与日志等级标签存在");
    ok(/互斥/.test(html), "提示写明事件数与时长互斥");
    // 高级参数格子：标签与输入框必须成对包在同一个 .monkey-pct-item 内，
    // 否则 3/4 列网格会把二者拆散到不同格子（用户反馈的错位乱排）。
    const gridDoc = new JSDOM(html).window.document;
    const grid = gridDoc.querySelector(".monkey-pct-grid");
    const items = grid ? [...grid.querySelectorAll(":scope > .monkey-pct-item")] : [];
    ok(items.length === 12, "事件占比恰好 12 个独立格子（实际 " + items.length + "）");
    ok(grid && grid.children.length === 12,
       "网格直接子元素只有 12 个格子，没有游离的标签或输入框");
    ok(items.every((it) => {
      const l = it.querySelector(":scope > label.lbl");
      const inp = it.querySelector(":scope > input[type=number]");
      return l && inp && l.getAttribute("for") === inp.id;
    }), "每格内标签与输入框一一对应（for/id 关联）");
    const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");
    ok(/\.monkey-pct-grid\s*\{[^}]*grid-template-columns:\s*repeat\(4,\s*minmax\(0,\s*1fr\)\)/.test(css),
       "事件占比网格为 4 列等宽（12 项 = 4 × 3 行整齐排布）");
    ok(/\.monkey-pct-item\s*\{[^}]*flex-direction:\s*column/.test(css),
       "每格标签在上、输入框在下，垂直对齐");
  }

  console.log("[M] 全选按钮：勾选/取消当前全部应用");
  {
    const { window, doc } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-select-all"), 3000, "就绪");
    click(window, doc.getElementById("monkey-load"));
    await waitFor(() => doc.querySelectorAll(".monkey-row").length === 3, 3000, "应用列表");
    click(window, doc.getElementById("monkey-select-all"));
    ok(doc.querySelectorAll(".monkey-chip").length === 3, "全选后 3 个应用被勾选");
    click(window, doc.getElementById("monkey-select-all"));
    ok(doc.querySelectorAll(".monkey-chip").length === 0, "再点全选取消全部");
  }

  console.log("[N] 日志路径随状态展示");
  {
    const ev = { kind: "monkey_state", payload: { running: false, runs: [
      { serial: "A1", script: "monkey 100", events: 100, crashes: 0, anrs: 0,
        output: [], elapsed: 10, stopped: false, error: "",
        log_dir: "/tmp/monkey_A1", report_file: "/tmp/monkey_A1/report.txt",
        incident_file: "/tmp/monkey_A1/incidents.txt",
        logcat_file: "/tmp/monkey_A1/logcat.log", logcat_ok: true,
        log_files: ["/tmp/monkey_A1/monkey.001.log"] },
    ] } };
    const { window, doc } = mkEnv({}, [ev]);
    await waitFor(() => doc.getElementById("monkey-logpaths"), 3000, "就绪");
    await waitFor(() => doc.getElementById("monkey-logpaths").hidden === false, 3000, "日志路径显示");
    ok(doc.getElementById("monkey-log-dir").textContent === "/tmp/monkey_A1", "日志目录显示");
    ok(/report\.txt/.test(doc.getElementById("monkey-report-file").textContent), "自动报告路径显示");
    ok(/incidents\.txt/.test(doc.getElementById("monkey-incident-file").textContent), "崩溃即时文件路径显示");
    ok(/logcat\.log/.test(doc.getElementById("monkey-logcat-file").textContent), "同步 logcat 路径显示");
  }

  console.log("[O] 事件数 / 时长互斥联动（填一个自动清空另一个）");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-events"), 3000, "就绪");
    // 全系统模式：免去勾选应用，直接能启动
    const all = doc.getElementById("monkey-mode-all");
    all.checked = true; all.dispatchEvent(new window.Event("change", { bubbles: true }));
    const ev = doc.getElementById("monkey-events");
    const mi = doc.getElementById("monkey-minutes");
    const input = (el, v) => { el.value = v; el.dispatchEvent(new window.Event("input", { bubbles: true })); };

    // 初始：HTML 默认事件数 1000、时长空 → 事件数高亮
    ok(ev.value === "1000" && mi.value === "", "初始按事件数（1000），时长空");
    ok(ev.classList.contains("monkey-active") && !mi.classList.contains("monkey-active"),
      "初始高亮事件数框");

    // 填时长 → 事件数被清空，高亮切到时长
    input(mi, "10");
    ok(ev.value === "", "填时长后事件数自动清空");
    ok(mi.value === "10", "时长值保留");
    ok(mi.classList.contains("monkey-active") && !ev.classList.contains("monkey-active"),
      "高亮切到时长框");

    // 启动：只下发时长，事件数为空（用户实测 29 秒问题的直接回归）
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    const s = calls.filter((c) => c.fn === "monkey_start").pop();
    ok(!!s, "按时长能启动");
    ok(s.args[2] === "" && s.args[14] === "10", "下发：事件数空、时长 10 分钟");

    // 反向：再填事件数 → 时长被清空，高亮切回
    input(ev, "500");
    ok(mi.value === "", "填事件数后时长自动清空");
    ok(ev.value === "500", "事件数值保留");
    ok(ev.classList.contains("monkey-active") && !mi.classList.contains("monkey-active"),
      "高亮切回事件数框");

    // 两边都清空 → 启动被前端二选一校验挡住，不下发
    input(ev, "");
    ok(!ev.classList.contains("monkey-active") && !mi.classList.contains("monkey-active"),
      "两边皆空时都不高亮");
    const before = calls.filter((c) => c.fn === "monkey_start").length;
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    ok(calls.filter((c) => c.fn === "monkey_start").length === before,
      "两边皆空不下发 monkey_start（提示二选一）");
  }

  console.log("[P] 参数兜底：程序化同时塞两者时按最后编辑模式只留一个");
  {
    // 直接改 value 不派发 input（模拟测试/旧配置回填），验证 monkeyCollectParams 不会两者都下发
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("monkey-events"), 3000, "就绪");
    const all = doc.getElementById("monkey-mode-all");
    all.checked = true; all.dispatchEvent(new window.Event("change", { bubbles: true }));
    const ev = doc.getElementById("monkey-events");
    const mi = doc.getElementById("monkey-minutes");
    // 先输入时长（联动把事件数清空、模式记为 minutes），再程序化补一个事件数
    mi.value = "8"; mi.dispatchEvent(new window.Event("input", { bubbles: true }));
    ev.value = "777";   // 不派发 input，刻意制造两者非空
    click(window, doc.getElementById("monkey-start"));
    await sleep(40);
    const s = calls.filter((c) => c.fn === "monkey_start").pop();
    ok(!!s && s.args[2] === "" && s.args[14] === "8",
      "兜底：模式为时长时丢弃后塞的事件数，只下发时长");
  }

  console.log("[Q] 设置项持久化：修改即落盘 + 启动回填");
  {
    const env = mkEnv();
    const { window, doc } = env;
    await sleep(550);   // 等首轮事件轮询消费 booted（设置回填完成，允许落盘）
    click(window, doc.getElementById("monkey-load"));
    await waitFor(() => doc.querySelectorAll(".monkey-row").length === 3, 3000, "列表");
    const rows = doc.querySelectorAll(".monkey-row");
    const cb0 = rows[0].querySelector("input[type=checkbox]");
    const cb1 = rows[1].querySelector("input[type=checkbox]");
    cb0.checked = true; cb0.dispatchEvent(new window.Event("change", { bubbles: true }));
    cb1.checked = true; cb1.dispatchEvent(new window.Event("change", { bubbles: true }));
    const sys = doc.getElementById("monkey-system");
    sys.checked = true; sys.dispatchEvent(new window.Event("change", { bubbles: true }));
    const setVal = (id, v) => {
      const el = doc.getElementById(id);
      el.value = v;
      el.dispatchEvent(new window.Event("change", { bubbles: true }));
    };
    setVal("monkey-events", "500");
    setVal("monkey-throttle", "50");
    setVal("monkey-seed", "42");
    setVal("monkey-verbose", "2");
    setVal("monkey-pct-touch", "40");
    const lg = doc.getElementById("monkey-logcat");
    lg.checked = false; lg.dispatchEvent(new window.Event("change", { bubbles: true }));
    const igs = doc.getElementById("monkey-ignore-security");
    igs.checked = true; igs.dispatchEvent(new window.Event("change", { bubbles: true }));
    const mn = doc.getElementById("monkey-monitor-native");
    mn.checked = true; mn.dispatchEvent(new window.Event("change", { bubbles: true }));
    await sleep(60);
    const list = savedMonkey(env);
    const last = list[list.length - 1] || {};
    ok(list.length > 0, "修改设置后有 save_settings(monkey_settings) 落盘");
    ok(last.mode === "app", "记录运行模式（指定应用）");
    ok(JSON.stringify(last.packages) === JSON.stringify(["com.foo.bar", "com.baz.app"]),
      "记录已选应用包名：" + JSON.stringify(last.packages));
    ok(last.include_system === true, "记录含系统应用开关");
    ok(last.event_count === "500" && last.throttle === "50" && last.seed === "42"
      && last.verbose === "2" && last.run_minutes === "",
      "记录事件数 / 间隔 / 种子 / 日志等级 / 时长");
    ok(last.pct && last.pct.touch === "40", "记录高级事件占比");
    ok(last.logcat === false && last.ignore_security === true
      && last.monitor_native_crashes === true, "记录同步 Logcat 与高级忽略选项");
  }
  {
    const state = {
      mode: "all", packages: ["com.keep.one", "com.keep.two"], include_system: true,
      event_count: "", run_minutes: "15", throttle: "80", seed: "7", verbose: "3",
      logcat: false, ignore_crashes: false, ignore_timeouts: false,
      ignore_security: true, monitor_native_crashes: true,
      pct: { touch: "35", rotation: "5" },
    };
    const env = mkEnv({}, null, { monkey_settings: JSON.stringify(state) });
    const { doc } = env;
    ok(await waitFor(() => doc.getElementById("monkey-minutes").value === "15", 3000,
      "回填"), "启动回填 monkey_settings");
    ok(doc.getElementById("monkey-mode-all").checked === true, "回填模式：全系统");
    ok(doc.getElementById("monkey-app-area").hidden === true, "全系统模式同步隐藏应用区");
    ok(doc.querySelectorAll(".monkey-chip").length === 2, "回填已选应用 chip");
    ok(doc.getElementById("monkey-events").value === "" &&
      doc.getElementById("monkey-minutes").value === "15",
      "回填互斥的事件数/时长");
    ok(doc.getElementById("monkey-minutes").classList.contains("monkey-active"),
      "恢复后高亮时长框");
    ok(doc.getElementById("monkey-throttle").value === "80" &&
      doc.getElementById("monkey-seed").value === "7" &&
      doc.getElementById("monkey-verbose").value === "3",
      "回填间隔 / 种子 / 日志等级");
    ok(doc.getElementById("monkey-logcat").checked === false &&
      doc.getElementById("monkey-ignore-crashes").checked === false &&
      doc.getElementById("monkey-ignore-timeouts").checked === false &&
      doc.getElementById("monkey-ignore-security").checked === true &&
      doc.getElementById("monkey-monitor-native").checked === true,
      "回填同步 Logcat / 忽略选项 / native 监控");
    ok(doc.getElementById("monkey-pct-touch").value === "35" &&
      doc.getElementById("monkey-pct-rotation").value === "5",
      "回填高级事件占比");
    ok(savedMonkey(env).length === 0, "启动回填本身不重复写盘");
  }

  console.log("[R] 应用列表：首次进入 Monkey 页自动读取一次，之后不重复");
  {
    const env = mkEnv();
    const { window, doc, calls } = env;
    const countLoad = () => calls.filter((c) => c.fn === "appmgr_list").length;
    await sleep(550);   // 等 booted 完成（默认停在截图子 tab）
    ok(countLoad() === 0, "未进入 Monkey 页前不自动读取应用列表");
    click(window, doc.querySelector('.tool-subtab[data-tool-tab="monkey"]'));
    ok(await waitFor(() => doc.querySelectorAll(".monkey-row").length === 3, 3000,
      "自动加载应用列表"), "首次进入 Monkey 页自动请求应用列表（无需先点按钮）");
    await sleep(60);
    const n = countLoad();
    ok(n === 1, "首次自动只请求一次（实际 " + n + "）");
    click(window, doc.querySelector('.tool-subtab[data-tool-tab="shot"]'));
    click(window, doc.querySelector('.tool-subtab[data-tool-tab="monkey"]'));
    await sleep(120);
    ok(countLoad() === n, "切走再切回不重复自动读取");
    click(window, doc.getElementById("monkey-load"));
    ok(await waitFor(() => countLoad() === n + 1, 3000, "手动刷新"),
      "手动点「读取应用列表」仍会强制刷新");
  }
  {
    // 恢复「全系统」模式进入页面时不应为了隐藏的列表打设备；切回指定应用再自动读
    const state = {
      mode: "all", packages: [], include_system: false, event_count: "1000",
      run_minutes: "", throttle: "100", seed: "", verbose: "1", logcat: true,
      ignore_crashes: true, ignore_timeouts: true, ignore_security: false,
      monitor_native_crashes: false, pct: {},
    };
    const env = mkEnv({}, null, { monkey_settings: JSON.stringify(state) });
    const { window, doc, calls } = env;
    const countLoad = () => calls.filter((c) => c.fn === "appmgr_list").length;
    await waitFor(() => doc.getElementById("monkey-mode-all").checked === true, 3000,
      "回填全系统");
    click(window, doc.querySelector('.tool-subtab[data-tool-tab="monkey"]'));
    await sleep(120);
    ok(countLoad() === 0, "全系统模式进入页面不自动读取隐藏的应用列表");
    const appMode = doc.getElementById("monkey-mode-app");
    appMode.checked = true;
    appMode.dispatchEvent(new window.Event("change", { bubbles: true }));
    ok(await waitFor(() => doc.querySelectorAll(".monkey-row").length === 3, 3000,
      "切回指定应用自动加载"), "切回指定应用模式后自动加载一次应用列表");
  }

  console.log("[S] 黑/白名单与异常现场采集（借鉴公司内部 MonkeyTest）");
  {
    const { window, doc, calls, saved } = mkEnv();
    await sleep(550);
    click(window, doc.querySelector('.tool-subtab[data-tool-tab="monkey"]'));
    await waitFor(() => doc.querySelectorAll(".monkey-row").length === 3, 3000, "加载应用");
    const white = doc.getElementById("monkey-mode-white");
    const black = doc.getElementById("monkey-mode-black");
    ok(!!white && !!black && !!doc.getElementById("monkey-status-dump"),
      "白/黑名单 radio 与异常采集开关存在");
    ok(doc.getElementById("monkey-status-dump").checked === true,
      "异常时采集现场默认开启");
    white.checked = true;
    white.dispatchEvent(new window.Event("change", { bubbles: true }));
    ok(doc.getElementById("monkey-app-area").hidden === false, "白名单模式显示应用区");
    ok(saved.some((p) => p.monkey_settings && JSON.parse(p.monkey_settings).mode === "whitelist"),
      "白名单模式写入设置持久化");
    const before = calls.filter((c) => c.fn === "monkey_start").length;
    click(window, doc.getElementById("monkey-start"));
    await sleep(60);
    ok(calls.filter((c) => c.fn === "monkey_start").length === before,
      "白名单未选包不下发 monkey_start");
    const cb = doc.querySelector(".monkey-row input[type=checkbox]");
    cb.checked = true;
    cb.dispatchEvent(new window.Event("change", { bubbles: true }));
    const dump = doc.getElementById("monkey-status-dump");
    dump.checked = false;
    dump.dispatchEvent(new window.Event("change", { bubbles: true }));
    click(window, doc.getElementById("monkey-start"));
    const s = calls.filter((c) => c.fn === "monkey_start").pop();
    ok(!!s, "白名单选包后下发 monkey_start");
    ok(Array.isArray(s.args[1]) && s.args[1].length === 0,
      "名单模式下第 2 参 packages 必须留空（否则后端互斥校验会拒绝启动）");
    ok(s.args[18] === "whitelist", "第 19 参 list_mode=whitelist");
    ok(Array.isArray(s.args[19]) && s.args[19].length === 1,
      "第 20 参携带名单包名");
    ok(s.args[20] === false, "第 21 参 capture_status=false");

    black.checked = true;
    black.dispatchEvent(new window.Event("change", { bubbles: true }));
    ok(doc.getElementById("monkey-app-area").hidden === false, "黑名单模式也显示应用区");
    ok(saved.some((p) => p.monkey_settings && JSON.parse(p.monkey_settings).mode === "blacklist"),
      "黑名单模式写入设置持久化");
  }
  {
    const state = {
      mode: "blacklist", packages: ["com.foo.bar"], include_system: false,
      event_count: "100", run_minutes: "", throttle: "100", seed: "", verbose: "1",
      logcat: true, capture_status: true, ignore_crashes: true, ignore_timeouts: true,
      ignore_security: false, monitor_native_crashes: false, pct: {},
    };
    const ev = { kind: "monkey_state", payload: { running: false, runs: [
      { serial: "A1", script: "monkey --pkg-blacklist-file /data/local/tmp/x 100",
        desc: "全系统(黑名单 1 包)", events: 100, crashes: 0, anrs: 0,
        output: [], elapsed: 12, stopped: false, error: "",
        log_dir: "/tmp/monkey_A1", report_file: "/tmp/monkey_A1/report.txt",
        incident_file: "", logcat_file: "/tmp/monkey_A1/logcat.001.log", logcat_ok: true,
        status_dir: "/tmp/monkey_A1/device_status",
        logcat_alerts: [{ tag: "WATCHDOG_RESET", label: "Watchdog Reset" }],
        log_files: [] },
    ] } };
    const { doc } = mkEnv({}, [ev], { monkey_settings: JSON.stringify(state) });
    await waitFor(() => doc.getElementById("monkey-mode-black").checked === true, 3000, "回填黑名单");
    ok(doc.getElementById("monkey-app-area").hidden === false, "回填黑名单后显示应用区");
    ok(doc.getElementById("monkey-status-dump").checked === true, "回填 capture_status=true");
    await waitFor(() => doc.getElementById("monkey-status-dir").textContent === "/tmp/monkey_A1/device_status",
      3000, "现场目录");
    ok(doc.getElementById("monkey-status-dir").textContent === "/tmp/monkey_A1/device_status",
      "设备现场目录随状态展示");
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
