/* jsdom 前端行为测试：单设备在线时隐藏各模块冗余的设备选择 / 设备标签
   —— 元素审查设备下拉行、文件 / Logcat 实时监控 / 性能监控的「设备: xxx」；
   —— 仅 1 台在线设备（含另有离线设备）时隐藏，0 台或多台时恢复显示；
   —— 下拉仍在 DOM 中并自动锁定唯一设备，采集与功能逻辑不受影响。 */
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
async function waitFor(fn, ms = 3000, label = "") {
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

async function boot(devices) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const queue = [
    { kind: "booted", payload: { version: "v-test", warnings: [], commands: [], state_labels: {} } },
    { kind: "devices", payload: { items: devices } },
  ];
  const apiStub = new Proxy({}, {
    get(t, k) {
      if (k === "then") return undefined;
      return function () {
        if (k === "boot") return Promise.resolve({ ok: true });
        if (k === "take_events") return Promise.resolve(queue.splice(0, queue.length));
        return Promise.resolve({ ok: true });
      };
    },
  });
  window.pywebview = { api: apiStub };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  await sleep(550);
  return { window, doc: window.document };
}

const dev = (serial, extra) => Object.assign({
  serial, model: "Car HeadUnit", state: "device", ok: true, checked: true,
}, extra || {});

function hiddenAll(doc) {
  return {
    ui: doc.getElementById("ui-dev-row").hidden,
    file: doc.getElementById("file-dev-now").hidden,
    lc: doc.getElementById("lc-dev").hidden,
    perf: doc.getElementById("perf-dev").hidden,
  };
}

(async () => {
  console.log("\n[1] 单设备在线：四处冗余设备选择/标签全部隐藏，逻辑仍锁定该设备");
  {
    const { doc } = await boot([dev("A1")]);
    await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 1, 3000, "设备卡");
    await waitFor(() => doc.getElementById("lc-dev").textContent === "设备: A1", 3000, "logcat 联动");
    const h = hiddenAll(doc);
    ok(h.ui === true, "元素审查设备下拉行隐藏");
    ok(h.file === true, "文件页「设备: A1」标签隐藏");
    ok(h.lc === true, "Logcat 实时监控「设备: A1」标签隐藏");
    ok(h.perf === true, "性能监控「设备: A1」标签隐藏");
    ok(doc.getElementById("ui-serial").value === "A1",
       "隐藏下拉仍自动选中唯一设备 A1（采集不需要用户再选）");
    ok(doc.getElementById("ui-serial").options.length === 1,
       "下拉候选项仍保留唯一设备（便于测试/逻辑读取）");
    ok(doc.getElementById("file-path") && doc.getElementById("file-path").hidden === false,
       "文件页路径栏等其它控件不受影响");
  }

  console.log("\n[2] 多设备：四处设备选择/标签恢复显示");
  {
    const { doc } = await boot([dev("A1"), dev("A2")]);
    await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 2, 3000, "设备卡");
    await waitFor(() => doc.getElementById("lc-dev").textContent === "设备: A1", 3000, "logcat 联动");
    const h = hiddenAll(doc);
    ok(h.ui === false, "多设备：元素审查设备下拉行显示");
    ok(h.file === false, "多设备：文件页设备标签显示");
    ok(h.lc === false, "多设备：Logcat 设备标签显示");
    ok(h.perf === false, "多设备：性能监控设备标签显示");
    ok(doc.getElementById("ui-serial").options.length === 2, "多设备：元素审查下拉有 2 项可切换");
  }

  console.log("\n[3] 无设备：保留「未选设备」提示（不隐藏），避免用户不知为何为空");
  {
    const { doc } = await boot([]);
    await waitFor(() => doc.getElementById("file-dev-now").textContent === "未选设备", 3000, "无设备");
    const h = hiddenAll(doc);
    ok(h.ui === false && h.file === false && h.lc === false && h.perf === false,
       "0 台设备：四处设备位保持显示");
    ok(doc.getElementById("file-dev-now").textContent === "未选设备" &&
       doc.getElementById("lc-dev").textContent === "未选设备" &&
       doc.getElementById("perf-dev").textContent === "未选设备",
       "0 台设备：仍有「未选设备」文案提示");
  }

  console.log("\n[4] 1 台在线 + 1 台离线：仍视为单设备连接，隐藏冗余选择");
  {
    const { doc } = await boot([dev("A1"), dev("A2", { ok: false, state: "offline", checked: false })]);
    await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 2, 3000, "设备卡");
    const h = hiddenAll(doc);
    ok(h.ui === true && h.file === true && h.lc === true && h.perf === true,
       "仅 1 台在线设备时隐藏（离线设备不算可选择目标）");
    ok(doc.getElementById("ui-serial").options.length === 1 &&
       doc.getElementById("ui-serial").value === "A1",
       "元素审查下拉只保留在线设备 A1");
  }

  console.log("\n结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})();
