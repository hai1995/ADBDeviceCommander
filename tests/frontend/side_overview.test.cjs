/* jsdom 前端行为测试：单设备侧栏「设备概览 + 快捷操作」
   —— 恰好 1 台设备时侧栏加 is-single，概览显示系统/分辨率/架构/电量/存储/连接；
   —— 概览数据走精简接口 device_overview（不额外调用 device_info）；
   —— 快捷操作可落到对应功能（立即截图 → 调 screenshot）；
   —— 多设备 / 0 设备时收起概览，恢复原设备列表布局。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");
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
    await sleep(40);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

async function boot(events, opts) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  // 侧栏概览自动读取前有 10s 稳定窗口（避免刚重连就 adb shell 拖掉设备）；
  // 测试默认加速到 40ms，opts.fastOverview=false 时保持真实 10s 验证「不会立即请求」。
  if (!opts || opts.fastOverview !== false) {
    const realSet = window.setTimeout.bind(window);
    window.setTimeout = (fn, ms, ...rest) => realSet(fn, ms === 10000 ? 40 : ms, ...rest);
  }
  const queue = events.slice();
  const calls = [];
  const overview = {
    ok: true,
    serial: "A1",
    info: {
      "ro.product.model": "Car HeadUnit",
      "ro.build.version.release": "13",
      "ro.build.version.sdk": "33",
      "ro.product.cpu.abi": "arm64-v8a",
      resolution: "1080x2400",
      resolution_override: "",
      density: "440",
      battery_level: "66",
      battery_status: "2",
      battery_temp: "31.5",
      storage_total_kb: 2097152,
      storage_used_kb: 1048576,
      storage_avail_kb: 1048576,
    },
  };
  const apiStub = new Proxy({}, {
    get(t, k) {
      if (k === "then") return undefined;
      return function (...args) {
        calls.push({ fn: String(k), args });
        if (k === "boot") return Promise.resolve({ ok: true });
        if (k === "take_events") return Promise.resolve(queue.splice(0, queue.length));
        if (k === "device_overview") return Promise.resolve(overview);
        return Promise.resolve({ ok: true });
      };
    },
  });
  window.pywebview = { api: apiStub };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  await sleep(500);
  return { window, doc: window.document, calls, push: (e) => queue.push(e) };
}

const BOOT = { kind: "booted", payload: { version: "v-test", warnings: [], commands: [], state_labels: {} } };
const dev = (serial, extra) => Object.assign({
  serial, model: "Car HeadUnit", state: "device", ok: true, checked: true,
}, extra || {});

(async () => {
  console.log("\n[1] 单设备：概览面板展开并展示 6 项字段");
  const t = await boot([
    BOOT,
    { kind: "devices", payload: { items: [dev("A1")] } },
  ]);
  const doc = t.doc;
  ok(await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 1, 3000, "设备卡"),
     "设备卡已渲染");
  ok(await waitFor(() => doc.getElementById("device-sidebar").classList.contains("is-single"), 3000, "is-single"),
     "仅 1 台设备时侧栏带 is-single");
  ok(await waitFor(() => doc.querySelectorAll("#side-ov-grid .side-ov-item").length === 6, 3000, "概览字段"),
     "概览渲染 6 个字段格");
  const text = doc.getElementById("side-ov-grid").textContent;
  ok(/Android 13\s*·\s*SDK 33/.test(text), "系统版本正确");
  ok(/1080x2400\s*·\s*440 dpi/.test(text), "分辨率/密度正确");
  ok(/arm64-v8a/.test(text), "CPU 架构正确");
  ok(/66%\s*·\s*充电中/.test(text), "电量/状态正确");
  ok(/1\.0 GB\s*\/\s*2\.0 GB/.test(text), "存储已用/总量正确");
  ok(/USB/.test(text), "USB 连接方式正确");
  ok(t.calls.some((c) => c.fn === "device_overview" && c.args[0] === "A1"),
     "概览走 device_overview(serial)");
  ok(!t.calls.some((c) => c.fn === "device_info"),
     "自动概览不额外调用 device_info（避免弹窗测试重复请求）");
  ok(/\.device-sidebar\.is-single\s+\.side-overview\s*\{[^}]*display:\s*flex/.test(css),
     "CSS：单设备时 side-overview 显示");

  console.log("\n[2] 快捷操作：立即截图切到工具页并调 screenshot");
  const shotBtn = doc.querySelector('#side-ov-btns [data-side-act="shot"]');
  ok(!!shotBtn && !shotBtn.disabled, "立即截图按钮可用");
  shotBtn.click();
  ok(await waitFor(() => t.calls.some((c) => c.fn === "screenshot"), 3000, "screenshot"),
     "点击立即截图 → 调 screenshot");

  console.log("\n[3] 多设备 / 0 设备：概览收起");
  t.push({ kind: "devices", payload: { items: [dev("A1"), dev("B2", { checked: false })] } });
  ok(await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 2, 3000, "两台"),
     "第二台设备已渲染");
  ok(!doc.getElementById("device-sidebar").classList.contains("is-single"),
     "多设备时移除 is-single（概览隐藏）");
  t.push({ kind: "devices", payload: { items: [] } });
  ok(await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 0, 3000, "清空"),
     "设备列表清空");
  ok(!doc.getElementById("device-sidebar").classList.contains("is-single"),
     "0 设备时不显示概览");

  console.log("\n[4] 自动概览：等待稳定窗口，不立即 adb shell；点刷新才立即读取");
  {
    const t2 = await boot([
      BOOT,
      { kind: "devices", payload: { items: [dev("A1")] } },
    ], { fastOverview: false });
    const d2 = t2.doc;
    ok(await waitFor(() => d2.querySelectorAll("#device-list .device-card").length === 1, 3000, "设备卡"),
       "设备卡已渲染");
    await sleep(300);
    ok(!t2.calls.some((c) => c.fn === "device_overview"),
       "刚上线稳定窗口内不自动调用 device_overview（避免重连即 shell 拖掉设备）");
    ok(/即将读取/.test(d2.getElementById("side-ov-grid").textContent),
       "稳定窗口内展示「即将读取…」提示");
    d2.getElementById("side-ov-refresh").click();
    ok(await waitFor(() => t2.calls.some((c) => c.fn === "device_overview"), 2000, "手动刷新"),
       "用户点刷新 → 立即读取设备概览");
    ok(await waitFor(() => /Android 13/.test(d2.getElementById("side-ov-grid").textContent), 2000, "刷新结果"),
       "手动刷新后概览字段更新");
    ok(await waitFor(() => t2.calls.some((c) => c.fn === "refresh_device_metrics"
      && c.args[0] === "A1"), 2000, "同步刷新指标"),
       "点概览刷新同时触发 refresh_device_metrics，上方设备小卡 CPU/内存/温度同步刷新");
    const ovIdx = t2.calls.findIndex((c) => c.fn === "device_overview");
    const metIdx = t2.calls.findIndex((c) => c.fn === "refresh_device_metrics");
    ok(ovIdx >= 0 && metIdx > ovIdx, "先等概览 shell 结束释放 IO 锁再采指标（避免并发抢锁被跳过）");
  }

  console.log("\n[5] 概览已加载后设备事件变化不重复自动 shell（每连接只读一次）");
  {
    const t3 = await boot([
      BOOT,
      { kind: "devices", payload: { items: [dev("A1")] } },
    ]);
    const d3 = t3.doc;
    ok(await waitFor(() => t3.calls.some((c) => c.fn === "device_overview"), 2000, "首次概览"),
       "首次概览已加载");
    const n1 = t3.calls.filter((c) => c.fn === "device_overview").length;
    t3.push({ kind: "devices", payload: { items: [dev("A1", { checked: false })] } });
    await sleep(250);
    ok(t3.calls.filter((c) => c.fn === "device_overview").length === n1,
       "已有概览后设备事件不触发重复 device_overview（不按 TTL 反复打 shell）");
  }

  console.log("\n[6] 新增快捷操作：投屏直接拉起 scrcpy；重启设备需二次确认");
  {
    const t4 = await boot([
      BOOT,
      { kind: "devices", payload: { items: [dev("A1")] } },
    ]);
    const d4 = t4.doc;
    const mirrorBtn = d4.querySelector('#side-ov-btns [data-side-act="mirror"]');
    const rebootBtn = d4.querySelector('#side-ov-btns [data-side-act="reboot"]');
    ok(!!mirrorBtn && !!rebootBtn && !mirrorBtn.disabled && !rebootBtn.disabled,
       "投屏与重启设备按钮存在且在线勾选时可用");
    ok(!!mirrorBtn.querySelector("svg.btn-ic") && !!rebootBtn.querySelector("svg.btn-ic"),
       "两个新按钮都注入了图标（monitor / power）");
    mirrorBtn.click();
    ok(await waitFor(() => d4.getElementById("tool-tab-scrcpy").classList.contains("active")
      && !d4.getElementById("tool-pane-scrcpy").hidden, 3000, "切到投屏页"),
       "点击投屏 → 切到投屏子 tab");
    ok(await waitFor(() => t4.calls.some((c) => c.fn === "scrcpy_start"), 3000, "scrcpy_start"),
       "点击投屏 → 直接下发 scrcpy_start");
    rebootBtn.click();
    await sleep(60);
    ok(!d4.getElementById("confirm-modal").classList.contains("hidden"),
       "点击重启设备 → 先弹二次确认框");
    ok(/adb reboot/.test(d4.getElementById("confirm-text").textContent),
       "确认文案写明 adb reboot");
    ok(!t4.calls.some((c) => c.fn === "run_custom"),
       "未确认前不下发任何命令");
    d4.getElementById("confirm-no").click();
    await sleep(60);
    ok(!t4.calls.some((c) => c.fn === "run_custom"),
       "点取消 → 不下发重启命令");
    rebootBtn.click();
    await sleep(60);
    d4.getElementById("confirm-yes").click();
    ok(await waitFor(() => t4.calls.some((c) => c.fn === "run_custom"
      && c.args[0] === "adb reboot"), 3000, "run_custom adb reboot"),
       "确认后 → 下发 adb reboot");
  }

  console.log("\n[7] 新增快捷操作：Root / Remount 下发 adb root / adb remount");
  {
    const t5 = await boot([
      BOOT,
      { kind: "devices", payload: { items: [dev("A1")] } },
    ]);
    const d5 = t5.doc;
    const rootBtn = d5.querySelector('#side-ov-btns [data-side-act="root"]');
    const remountBtn = d5.querySelector('#side-ov-btns [data-side-act="remount"]');
    ok(!!rootBtn && !!remountBtn && !rootBtn.disabled && !remountBtn.disabled,
       "Root / Remount 按钮存在且在线勾选时可用");
    ok(rootBtn.textContent.includes("Root") && remountBtn.textContent.includes("Remount"),
       "按钮文案分别为 Root / Remount");
    ok(!!rootBtn.querySelector("svg.btn-ic") && !!remountBtn.querySelector("svg.btn-ic"),
       "两个新按钮都注入了图标（root / remount）");
    ok(/adb root/.test(rootBtn.title) && /adbd/.test(rootBtn.title),
       "Root 提示写明 adb root 与 adbd 短暂离线");
    ok(/adb remount/.test(remountBtn.title) && /需先 root/.test(remountBtn.title),
       "Remount 提示写明 adb remount 与前置条件");
    rootBtn.click();
    ok(await waitFor(() => t5.calls.some((c) => c.fn === "run_custom"
      && c.args[0] === "adb root"), 3000, "run_custom adb root"),
       "点击 Root → 下发 adb root");
    ok(d5.getElementById("confirm-modal").classList.contains("hidden"),
       "Root 不需二次确认（后端 rootguard 已拦截重复/录屏中 root）");
    remountBtn.click();
    ok(await waitFor(() => t5.calls.some((c) => c.fn === "run_custom"
      && c.args[0] === "adb remount"), 3000, "run_custom adb remount"),
       "点击 Remount → 下发 adb remount");

    // 离线 / 未勾选时与前 8 项快捷操作同样禁用，避免多设备误下发
    t5.push({ kind: "devices", payload: { items: [dev("A1", { checked: false })] } });
    ok(await waitFor(() => rootBtn.disabled && remountBtn.disabled, 3000, "未勾选禁用"),
       "未勾选设备时 Root / Remount 一起禁用");
    t5.push({ kind: "devices", payload: { items: [dev("A1", { ok: false })] } });
    ok(await waitFor(() => /设备当前离线/.test(rootBtn.title), 3000, "离线提示"),
       "设备离线时禁用并给出离线提示");
  }

  console.log("\n" + "=".repeat(46));
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})();
