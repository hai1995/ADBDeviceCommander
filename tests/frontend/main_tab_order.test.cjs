/* jsdom 前端测试：顶部主 tab（设备指令 / 工具 / 性能监控 / Logcat / 文件 / 关于）
   长按拖动排序 —— 与工具区子 tab 同一套手势，顺序落盘 main_tab_order。

   回归：
   [0] 默认顺序 cmd → tools → perf → logcat → files → about，每个主 tab 注入拖拽手柄；
       滑动指示器浮层 .tab-slider 存在且不是 .tab-btn（重排不能动它）。
   [1] 启动按 settings.main_tab_order 恢复按钮顺序，对应 <section.tab> 面板同步重排；
       顺序里没有的 key（未来新增项）补到末尾，失效 key 忽略。
   [2] 长按手势：≥400ms 才进入拖动态（.is-dragging + body.tool-sorting）；短按不触发。
   [3] 拖动换位 + 松手落盘：stub elementFromPoint 模拟指针扫到目标页签，按钮与面板
       真被重排，save_settings 写入 main_tab_order；紧随的 click 被压制（不误切页）。
   [4] 重排后滑动指示器仍定位到 active 按钮（.tab-slider 的 transform 跟着 active 走）——
       这是主 tab 特有、工具子 tab 没有的点，防「页签换了顺序、高亮条却留在旧位置」。
   [5] 拖动中按 Esc 取消：顺序还原到按下前、退出拖动态、不落盘。
   [6] 拖动中 contextmenu 被抑制（触摸长按不弹系统菜单）。
*/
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

function mkEnv(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const calls = [];
  const queue = [];
  let round = 0;
  const settings = opts.settings || {};
  window.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function (...args) {
          calls.push({ fn: k, args });
          if (k === "boot") {
            return Promise.resolve({ ok: true, version: "v-test", warnings: [],
                                     commands: [], adb: "adb", settings });
          }
          if (k === "take_events") {
            round++;
            if (round === 1) {
              return Promise.resolve([{ kind: "booted", payload: {
                version: "v-test", warnings: [], commands: [], adb: "adb", settings,
              } }]);
            }
            return Promise.resolve(queue.splice(0, queue.length));
          }
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  // jsdom 下 offsetLeft/offsetWidth 恒为 0；按页签给一份几何，验证 slider 定位算式
  const GEO = {
    cmd: { left: 10, width: 90 }, tools: { left: 104, width: 70 },
    perf: { left: 178, width: 90 }, logcat: { left: 272, width: 80 },
    files: { left: 356, width: 70 }, about: { left: 430, width: 70 },
  };
  Object.defineProperty(window.HTMLElement.prototype, "offsetLeft", {
    configurable: true,
    get() { const k = this.dataset && this.dataset.tab; return GEO[k] ? GEO[k].left : 0; },
  });
  Object.defineProperty(window.HTMLElement.prototype, "offsetWidth", {
    configurable: true,
    get() { const k = this.dataset && this.dataset.tab; return GEO[k] ? GEO[k].width : 0; },
  });
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window, doc: window.document, calls };
}

function pointerEvent(window, type, x, y) {
  const ev = new window.Event(type, { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "clientX", { value: x });
  Object.defineProperty(ev, "clientY", { value: y });
  Object.defineProperty(ev, "pointerId", { value: 1 });
  Object.defineProperty(ev, "button", { value: 0 });
  return ev;
}

const tabOrder = (doc) =>
  Array.from(doc.querySelectorAll("#tabs .tab-btn")).map((b) => b.dataset.tab);
const paneOrder = (doc) =>
  Array.from(doc.querySelectorAll(".tab-area > section.tab")).map((s) => s.dataset.tab);
const btn = (doc, key) => doc.querySelector('.tab-btn[data-tab="' + key + '"]');
const savedOrder = (calls) => {
  const hit = calls.filter((c) => c.fn === "save_settings" && c.args[0] &&
    "main_tab_order" in c.args[0]);
  return hit.length ? hit[hit.length - 1].args[0].main_tab_order : undefined;
};
const DEFAULT = "cmd,tools,perf,logcat,files,about";

// 给每个页签固定几何：一行排开，每张宽 100、间距 0，中线 50 —— clientX>50 即右半边。
function stubRects(doc) {
  Array.from(doc.querySelectorAll("#tabs .tab-btn")).forEach((b, i) => {
    b.getBoundingClientRect = () => ({
      left: i * 100, top: 0, width: 100, height: 38,
      right: i * 100 + 100, bottom: 38,
    });
  });
}

const watchdog = setTimeout(() => {
  console.log("    (看门狗触发)");
  process.exit(fail ? 1 : 0);
}, 60000);

(async () => {
  console.log("[0] 默认顺序 + 每 tab 一个手柄；slider 是装饰浮层");
  {
    const { doc } = mkEnv();
    await waitFor(() => btn(doc, "cmd"), 3000, "就绪");
    ok(tabOrder(doc).join(",") === DEFAULT, "默认顺序: " + tabOrder(doc).join(","));
    const withGrip = Array.from(doc.querySelectorAll("#tabs .tab-btn"))
      .filter((b) => b.querySelector(".tool-grip")).length;
    ok(withGrip === 6, "6 个主 tab 都注入了拖拽手柄（实际 " + withGrip + "）");
    const slider = doc.getElementById("tab-slider");
    ok(slider && !slider.classList.contains("tab-btn"),
       ".tab-slider 存在且不是页签按钮（重排不能把它算进去）");
  }

  console.log("\n[1] 启动按 main_tab_order 恢复，按钮与面板同步，新增补末尾/失效忽略");
  {
    const { doc } = mkEnv({ settings: { main_tab_order: "files,about,cmd,tools,perf,logcat" } });
    await waitFor(() => tabOrder(doc).join(",") === "files,about,cmd,tools,perf,logcat",
                  4000, "恢复顺序");
    ok(tabOrder(doc).join(",") === "files,about,cmd,tools,perf,logcat",
       "按钮按保存序恢复: " + tabOrder(doc).join(","));
    ok(paneOrder(doc).join(",") === "files,about,cmd,tools,perf,logcat",
       "面板同步重排: " + paneOrder(doc).join(","));
    ok(doc.querySelector(".tab.active").dataset.tab === "cmd",
       "激活页仍是 cmd（顺序变了，停留项不变）");
  }
  {
    // 顺序里少一项（未来新增）：补到末尾，不丢
    const { doc } = mkEnv({ settings: { main_tab_order: "tools,cmd" } });
    await waitFor(() => tabOrder(doc).join(",").startsWith("tools,cmd"), 4000, "部分顺序");
    const got = tabOrder(doc);
    ok(got[0] === "tools" && got[1] === "cmd", "保存的 key 排在前");
    ok(got.slice(2).join(",") === "perf,logcat,files,about",
       "未列出的 key 按 HTML 相对顺序补到末尾: " + got.slice(2).join(","));
    ok(paneOrder(doc).join(",") === got.join(","), "面板与按钮一一对应");
  }
  {
    // 全失效 key：忽略配置，保持默认序，不崩
    const { doc } = mkEnv({ settings: { main_tab_order: "gone1,gone2" } });
    await waitFor(() => btn(doc, "cmd"), 3000, "就绪");
    ok(tabOrder(doc).join(",") === DEFAULT, "全失效 key 忽略，保持默认序");
  }
  {
    // 真实场景：用户既拖了顺序、又停在非默认页 → 两者同时恢复，互不干扰
    const { doc } = mkEnv({ settings: {
      main_tab_order: "perf,cmd,tools,files,about,logcat",
      main_active_tab: "files",
    } });
    await waitFor(() => tabOrder(doc).join(",") === "perf,cmd,tools,files,about,logcat",
                  4000, "组合恢复顺序");
    ok(tabOrder(doc).join(",") === "perf,cmd,tools,files,about,logcat",
       "顺序按保存序恢复");
    await waitFor(() => doc.querySelector(".tab.active").dataset.tab === "files",
                  4000, "组合恢复停留页");
    ok(doc.querySelector(".tab.active").dataset.tab === "files",
       "停留页独立恢复到 files（不因重排错乱）");
    ok(paneOrder(doc).join(",") === "perf,cmd,tools,files,about,logcat" &&
       doc.querySelector('section.tab[data-tab="files"]').classList.contains("active"),
       "面板顺序与激活项都正确");
  }

  console.log("\n[2] 长按手势：≥400ms 才进拖动态，短按不触发");
  {
    const { doc } = mkEnv();
    await waitFor(() => btn(doc, "cmd"), 3000, "就绪");
    const b = btn(doc, "cmd");
    b.dispatchEvent(pointerEvent(windowOf(doc), "pointerdown", 10, 10));
    await sleep(60);
    ok(!b.classList.contains("is-dragging"), "短按（60ms）不进入拖动态");
    windowOf(doc).dispatchEvent(pointerEvent(windowOf(doc), "pointerup", 10, 10));
    await sleep(20);
    ok(!doc.body.classList.contains("tool-sorting"), "短按后不残留 tool-sorting");
  }

  console.log("\n[3] 拖动换位 + 松手落盘，按钮与面板同步，click 被压制");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => btn(doc, "cmd"), 3000, "就绪");
    stubRects(doc);
    const src = btn(doc, "cmd");
    const target = btn(doc, "logcat");   // 目标在第 4 张（left 300）
    doc.elementFromPoint = () => target;

    src.dispatchEvent(pointerEvent(window, "pointerdown", 10, 10));
    await waitFor(() => src.classList.contains("is-dragging"), 1500, "长按激活");
    ok(doc.body.classList.contains("tool-sorting"), "拖动态下 body.tool-sorting 生效");
    // clientX=360 > logcat 中线 350 → 插到 logcat 之后
    window.dispatchEvent(pointerEvent(window, "pointermove", 360, 19));
    const moved = await waitFor(
      () => tabOrder(doc).join(",") === "tools,perf,logcat,cmd,files,about", 2000, "换位");
    ok(moved, "拖动后 cmd 移到 logcat 之后: " + tabOrder(doc).join(","));

    window.dispatchEvent(pointerEvent(window, "pointerup", 360, 19));
    await sleep(30);
    ok(savedOrder(calls) === "tools,perf,logcat,cmd,files,about",
       "落盘 main_tab_order 与拖后顺序一致: " + savedOrder(calls));
    ok(paneOrder(doc).join(",") === tabOrder(doc).join(","),
       "松手后面板 DOM 同步重排: " + paneOrder(doc).join(","));
    ok(!doc.body.classList.contains("tool-sorting"), "松手后退出拖动态");

    // 松手紧跟的 click 必须被压制：否则会 switchMainTab 到被拖那颗，跳回旧页
    const activeBefore = doc.querySelector(".tab.active").dataset.tab;
    src.click();
    await sleep(20);
    ok(doc.querySelector(".tab.active").dataset.tab === activeBefore,
       "紧随的 click 被压制，没有误切页（仍停在 " + activeBefore + "）");
  }

  console.log("\n[4] 重排后滑动指示器重新定位到 active 按钮");
  {
    const { doc } = mkEnv({ settings: { main_tab_order: "logcat,cmd,tools,perf,files,about" } });
    await waitFor(() => tabOrder(doc).join(",") === "logcat,cmd,tools,perf,files,about",
                  4000, "恢复顺序");
    await sleep(80);
    const slider = doc.getElementById("tab-slider");
    // 恢复序 logcat,cmd,... 下 active 仍是 cmd（left=10,width=90），排在第 2 位。
    // slider 必须定位到 cmd 的几何，而非 DOM 第 1 项 logcat（left=272）——
    // 这才能证明「重排后指示器跟着 active 走，不跟着位置走」。
    const tf = slider.style.transform || "";
    const m = /translateX\((\d+)px\)/.exec(tf);
    ok(!!m, "slider 有 translateX 定位（实际 " + tf + "）");
    ok(m && Number(m[1]) === 10,
       "slider 定位到 active=cmd 的 left=10，而非首位 logcat 的 272（实际 " + tf + "）");
    ok(slider.style.width === "90px",
       "slider 宽度 = active 按钮宽度 90px（实际 " + slider.style.width + "）");
    ok(doc.getElementById("tabs").classList.contains("has-slider"),
       "JS 已接管高亮（has-slider）");
  }

  console.log("\n[5] 拖动中按 Esc 取消：顺序还原、不落盘");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => btn(doc, "cmd"), 3000, "就绪");
    stubRects(doc);
    const src = btn(doc, "cmd");
    doc.elementFromPoint = () => btn(doc, "logcat");
    const before = tabOrder(doc).join(",");
    src.dispatchEvent(pointerEvent(window, "pointerdown", 10, 10));
    await waitFor(() => src.classList.contains("is-dragging"), 1500, "长按激活");
    window.dispatchEvent(pointerEvent(window, "pointermove", 360, 19));
    await waitFor(() => tabOrder(doc).join(",") !== before, 2000, "换位");
    ok(tabOrder(doc).join(",") !== before, "取消前顺序确实变了");

    window.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await sleep(40);
    ok(tabOrder(doc).join(",") === before, "Esc 后顺序还原: " + tabOrder(doc).join(","));
    ok(!doc.body.classList.contains("tool-sorting"), "Esc 后退出拖动态");

    window.dispatchEvent(pointerEvent(window, "pointerup", 360, 19));
    await sleep(20);
    ok(savedOrder(calls) === undefined, "取消后（含松手）都不落盘");
  }

  console.log("\n[6] 拖动中 contextmenu 被抑制");
  {
    const { window, doc } = mkEnv();
    await waitFor(() => btn(doc, "cmd"), 3000, "就绪");
    const src = btn(doc, "cmd");
    src.dispatchEvent(pointerEvent(window, "pointerdown", 10, 10));
    await waitFor(() => src.classList.contains("is-dragging"), 1500, "长按激活");
    const cm = new window.Event("contextmenu", { bubbles: true, cancelable: true });
    window.dispatchEvent(cm);
    ok(cm.defaultPrevented, "拖动态下 contextmenu 被 preventDefault");
    window.dispatchEvent(pointerEvent(window, "pointerup", 10, 10));
    await sleep(20);
  }

  function windowOf(doc) { return doc.defaultView; }

  clearTimeout(watchdog);
  console.log("\n" + (fail ? "✗ 有失败" : "✓ 全部通过") +
              "  pass=" + pass + " fail=" + fail);
  process.exit(fail ? 1 : 0);
})();
