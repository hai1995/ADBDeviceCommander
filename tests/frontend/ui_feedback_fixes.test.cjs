/* jsdom 前端行为测试：三处 UI 反馈修复
   1) 元素审查：截图数据「有值但加载失败」时回退占位图，不再露破图；
   2) 设备截图：未截图时显示占位图，出预览后隐藏；
   3) 设置页：adb / 命令超时 / 配置文件 / 运行日志等配置项从「关于」迁到「配置」tab。 */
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

const FLAT = [{
  text: "", class: "android.widget.FrameLayout", "resource-id": "", "content-desc": "",
  package: "com.x", index: "0", bounds: "[0,0][100,100]", bounds_list: [0, 0, 100, 100],
  clickable: false, enabled: true, parent: -1, depth: 0, order: 0,
  xpath: "/hierarchy/android.widget.FrameLayout",
}];

function boot(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window: w } = dom;
  const queue = [];
  w.__push = (ev) => queue.push(ev);
  const state = Object.assign({
    devices: [{ serial: "S1", model: "Pixel", state: "device", ok: true, checked: true }],
    dumpResult: { ok: true, serial: "S1", flat: FLAT, count: 1, rotation: 0,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false },
    shotData: { ok: true, data: "iVBORw0KGgo=", name: "screenshot_S1.png" },
  }, opts);
  let round = 0;
  w.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function () {
          if (k === "boot") return Promise.resolve({ version: "v", warnings: [], commands: [], adb: "adb" });
          if (k === "take_events") {
            round++;
            if (round === 1) return Promise.resolve([
              { kind: "booted", payload: { version: "v", settings: {}, warnings: [] } },
              { kind: "devices", payload: { items: state.devices, usable: state.devices.map((d) => d.serial) } },
            ]);
            return Promise.resolve(queue.splice(0, queue.length));
          }
          if (k === "ui_dump") return Promise.resolve(state.dumpResult);
          if (k === "ui_notes") return Promise.resolve({ ok: true, notes: [] });
          if (k === "screenshot_data") return Promise.resolve(state.shotData);
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(w.document, "readyState", { value: "complete", configurable: true });
  try { Object.defineProperty(w.navigator, "clipboard", { configurable: true, value: { writeText: () => Promise.resolve() } }); } catch (e) {}
  w.eval(js);
  return { w, d: w.document };
}

async function openUi(d) {
  const tab = d.querySelector('.tab-btn[data-tab="tools"]');
  if (tab) tab.click();
  const ui = d.querySelector('#tool-tab-ui');
  if (ui) ui.click();
  await sleep(60);
}

(async () => {
  console.log("=== UI 反馈修复测试 ===");

  // ---- 1. 元素审查：无效图回退占位图 ----
  {
    const { d } = boot();
    await sleep(600);
    await openUi(d);
    // 首次打开：截图区必须是纯占位态，不能把无 src 的 <img> 露出来（浏览器会画破图）。
    ok(d.getElementById("ui-screen-inner").classList.contains("ui-empty-mode"),
       "首次打开时截图区隐藏空 img（不显示破图）");
    // 注意事项清单为空时不展示整块「已知限制」，也不留「加载失败」占位。
    ok(d.getElementById("ui-notes").hidden, "注意事项清单为空时整块不展示");
    const cap = d.getElementById("ui-capture");
    cap.click();
    await waitFor(() => d.getElementById("ui-screen-img").getAttribute("src"), 4000, "截图 src 设置");
    const img = d.getElementById("ui-screen-img");
    const inner = d.getElementById("ui-screen-inner");
    const empty = d.getElementById("ui-screen-empty");
    ok(!!img.getAttribute("src"), "采集成功时 img 设了 src");
    ok(empty.hidden && !inner.classList.contains("ui-empty-mode"), "有效图时占位图隐藏");

    // 模拟浏览器解码失败
    img.onerror();
    ok(!img.getAttribute("src"), "加载失败后撤掉 src（不再露破图）");
    ok(!empty.hidden && inner.classList.contains("ui-empty-mode"), "加载失败后回退显示占位图");
    ok(/无效/.test(empty.querySelector(".ui-empty-sub").textContent), "占位文案提示截图数据无效");
    ok(/失败/.test(d.getElementById("ui-screen-meta").textContent), "元信息提示截图加载失败");

    // 撤 src 触发的二次 error 不应重入报错（onerror 已解绑）
    ok(img.onerror === null, "失败后解绑 onerror，防撤 src 二次 error 重入");
  }

  // ---- 1b. 采集成功后 onload 置 ok，迟到 error 不误伤 ----
  {
    const { d } = boot();
    await sleep(600);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.getElementById("ui-screen-img").getAttribute("src"), 4000, "src 设置");
    const img = d.getElementById("ui-screen-img");
    img.onload();  // 模拟成功解码
    ok(img.dataset.ok === "1", "onload 标记图片有效");
    img.onerror();  // 迟到的 error
    const empty = d.getElementById("ui-screen-empty");
    ok(empty.hidden, "已成功加载的图不被迟到 error 误伤为占位图");
  }

  // ---- 2. 设备截图占位图 ----
  {
    const { w, d } = boot();
    const empty = d.getElementById("shot-empty");
    const preview = d.getElementById("shot-preview");
    ok(!!empty, "设备截图卡片下有占位图元素");
    ok(!empty.hidden, "未截图时占位图显示");
    ok(preview.hidden, "未截图时预览块隐藏");

    // 注入一次 screenshot 结果事件（kind=tool，与真实事件流一致）→ showShotPreview
    w.__push({ kind: "tool", payload: { type: "screenshot", path: "C:\\shots\\s.png" } });
    await waitFor(() => !preview.hidden, 4000, "预览块出现");
    ok(empty.hidden, "出预览后占位图隐藏");
    ok(!preview.hidden, "出预览后预览块显示");
  }

  // ---- 3. 配置项迁移到「配置」tab ----
  {
    const { d } = boot();
    await sleep(400);
    const cfgPane = d.querySelector('.about-pane[data-about-pane="config"]');
    const ovPane = d.querySelector('.about-pane[data-about-pane="overview"]');
    const ids = ["about-adb", "about-adb-select", "about-cmd-timeout",
      "about-config-path", "about-log-path"];
    ids.forEach((id) => {
      ok(!!cfgPane.querySelector("#" + id), id + " 已迁入配置 pane");
      ok(!ovPane.querySelector("#" + id), id + " 不再留在关于 pane");
    });
    // 默认关于 pane 显示、配置 pane 隐藏；点配置后反转
    ok(!ovPane.hidden && cfgPane.hidden, "默认显示关于页、配置页隐藏");
    const cfgTab = d.querySelector('.about-subtab[data-about-tab="config"]');
    cfgTab.click();
    ok(cfgPane.hidden === false && ovPane.hidden === true, "点配置 tab 后配置项可见、关于页隐藏");
  }

  console.log("\n结果: " + pass + " passed, " + fail + " failed");
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.log("ERR", e); process.exit(1); });
