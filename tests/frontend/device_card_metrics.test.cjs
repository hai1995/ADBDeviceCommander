/* jsdom 前端行为测试：设备卡轻量指标（CPU / 内存 / 温度）
   —— 卡片内有 .dev-metrics 三枚指标格，初始为占位符；
   —— 后端推 device_metrics 事件后只更新对应卡片的三格文本，不重建卡片；
   —— 设备离线时指标回落到占位符，不显示过期数字；
   —— CSS 里指标行通栏排布（grid-column: 1 / -1）。 */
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

async function boot(events) {
  const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
  const { window } = dom;
  const queue = events.slice();
  const calls = [];
  const apiStub = new Proxy({}, {
    get(t, k) {
      if (k === "then") return undefined;
      return function (...args) {
        calls.push({ fn: String(k), args });
        if (k === "boot") return Promise.resolve({ ok: true });
        if (k === "take_events") return Promise.resolve(queue.splice(0, queue.length));
        return Promise.resolve({ ok: true });
      };
    },
  });
  window.pywebview = { api: apiStub };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  await sleep(500);
  return { window, calls, push: (e) => queue.push(e) };
}

const BOOT = { kind: "booted", payload: { version: "v-test", warnings: [], commands: [], state_labels: { reconnecting: "短暂失联（重连中）" } } };
const dev = (serial, extra) => Object.assign({
  serial, model: "Pixel", state: "device", ok: true, checked: true,
}, extra || {});

(async () => {
  console.log("\n[1] 卡片含指标行，初始为占位符");
  const t = await boot([
    BOOT,
    { kind: "devices", payload: { items: [dev("A1")] } },
  ]);
  const doc = t.window.document;
  ok(await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 1, 3000, "设备卡"),
     "设备卡已渲染");
  const card = doc.querySelector("#device-list .device-card");
  const metrics = card.querySelector(".dev-metrics");
  ok(!!metrics, "卡片内有 .dev-metrics 指标行");
  const chips = metrics ? metrics.querySelectorAll("span") : [];
  ok(chips.length === 3, "指标行有 CPU / 内存 / 温度三格（实际 " + chips.length + " 格）");
  ok(card.classList.contains("no-metrics"), "无数据时卡片带 no-metrics 弱化样式");
  ok(/CPU\s+--/.test(metrics.textContent) && /内存\s+--/.test(metrics.textContent) && /--℃/.test(metrics.textContent),
     "初始占位符为 -- / --℃");

  console.log("\n[2] 推 device_metrics：只更新文本，卡片节点不重建");
  t.push({
    kind: "device_metrics",
    payload: { items: { A1: { cpu: 23.6, mem_used: 2048, mem_total: 8192, mem_pct: 25, temp: 36.4 } } },
  });
  ok(await waitFor(() => /CPU\s+24%/.test(card.textContent), 3000, "指标更新"),
     "CPU 指标更新为 24%（四舍五入）");
  ok(/内存\s+2\.0\/8\.0G/.test(card.textContent), "内存显示 已用/总量（GB）");
  ok(/36℃/.test(card.textContent), "温度显示 36℃");
  ok(doc.querySelector("#device-list .device-card") === card, "指标更新复用同一卡片节点（未重建）");
  ok(!card.classList.contains("no-metrics"), "有数据后去掉 no-metrics 弱化样式");

  console.log("\n[3] 同一事件更新另一台设备：各卡互不串台");
  t.push({ kind: "devices", payload: { items: [dev("A1"), dev("B2", { checked: false })] } });
  ok(await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 2, 3000, "两张卡"),
     "第二张卡已渲染");
  const cards = doc.querySelectorAll("#device-list .device-card");
  t.push({
    kind: "device_metrics",
    payload: { items: { B2: { cpu: 8, mem_used: 1024, mem_total: 4096, mem_pct: 25, temp: 30 } } },
  });
  ok(await waitFor(() => /CPU\s+8%/.test(cards[1].textContent), 3000, "B2 指标"),
     "B2 卡片收到自己的指标（CPU 8%）");
  ok(/CPU\s+24%/.test(cards[0].textContent), "A1 卡片保留自己的旧指标，不被覆盖");

  console.log("\n[4] 设备离线：指标回落占位符，不显示过期数字");
  t.push({ kind: "devices", payload: { items: [dev("A1"), dev("B2", { checked: false, ok: false, state: "offline" })] } });
  ok(await waitFor(() => cards[1].classList.contains("off"), 3000, "B2 离线"),
     "B2 卡片进入离线态");
  ok(/CPU\s+--/.test(cards[1].textContent) && /--℃/.test(cards[1].textContent),
     "离线卡片指标回落到 -- 占位符");
  ok(cards[1].classList.contains("no-metrics"), "离线卡片带 no-metrics 弱化样式");

  console.log("\n[5] 样式约定：指标行通栏 + 卡片走 grid 两行布局");
  ok(/\.device-card\s*\{[\s\S]*?display:\s*grid/.test(css), "设备卡使用 grid 两行布局");
  ok(/\.device-card\s+\.dev-metrics\s*\{[\s\S]*?grid-column:\s*1\s*\/\s*-1/.test(css),
     ".dev-metrics 通栏（grid-column: 1 / -1）");
  ok(/\.device-card\.no-metrics\s+\.dev-metrics/.test(css), "no-metrics 弱化指标行有样式");

  console.log("\n==============================================");
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
