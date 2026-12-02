/* jsdom 前端测试：拖拽排序的「让位 / 落位」交互
 *
 * 锁定行为：
 *  [A] FLIP 让位：三处拖拽（指令卡 / 工具子 tab / 常用路径）换位时，对「其余项」
 *      调用 Element.animate 做位移补间；被拖的那一项自身不参与 FLIP（它有自己的
 *      抬起态）。jsdom 无 animate 时全部跳过、排序逻辑照常——故这里 stub animate。
 *  [B] 松手自然落位：
 *      - 指令卡松手不再 applyCmdFilter 全量重绘（否则销毁节点、抹掉落位过渡）；
 *      - 工具子 tab 松手只同步面板、不 appendChild 按钮（保留落位过渡）；
 *  [C] CSS：三处被拖项的 transition 含 transform / opacity（抬起与落位平滑）；
 *      tool-subtab.is-dragging 与 fav-chip.dragging 有抬起视觉。
 *
 * 复用各测试的 boot 环境套路，stub Element.animate 记录调用。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

let pass = 0, fail = 0;
function ok(c, n, extra) {
  if (c) { pass++; console.log("  ✓ " + n); }
  else { fail++; console.log("  ✗ " + n + (extra ? "（" + extra + "）" : "")); }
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
  return false;
}
function fakeCtx() {
  const ctx = {};
  ["setTransform", "clearRect", "beginPath", "closePath", "moveTo", "lineTo",
   "arc", "rect", "roundRect", "fillRect", "save", "restore", "stroke", "fill",
   "fillText", "strokeText"].forEach((k) => { ctx[k] = () => {}; });
  ctx.measureText = () => ({ width: 24 });
  ctx.createLinearGradient = () => ({ addColorStop() {} });
  return ctx;
}

// 两张卡一行：每张 100 宽 → 中线 50，clientX 80 即右半边
const RECT = { left: 0, right: 100, top: 0, bottom: 24, width: 100, height: 24, x: 0, y: 0 };

function mkEnv(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const calls = [];
  const anims = [];   // 记录 Element.animate 的调用 {el, frames, opts}
  const commands = opts.commands || [
    { id: "a", name: "A", labels: ["组"], commands: [{ command: "adb shell a" }], clickCount: 9 },
    { id: "b", name: "B", labels: ["组"], commands: [{ command: "adb shell b" }], clickCount: 5 },
    { id: "c", name: "C", labels: ["组"], commands: [{ command: "adb shell c" }], clickCount: 1 },
  ];
  let round = 0;
  const batches = [[
    { kind: "booted", payload: { version: "v-test", warnings: [], adb: "adb",
                                 commands, settings: opts.settings || {} } },
    { kind: "devices", payload: { items: [{ serial: "S1", model: "Pixel 7", state: "device",
                                           ok: true, checked: true }] } },
  ]];
  window.HTMLCanvasElement.prototype.getContext = () => fakeCtx();
  Object.defineProperty(window.HTMLElement.prototype, "clientWidth",
    { configurable: true, get() { return 820; } });
  Object.defineProperty(window.HTMLElement.prototype, "clientHeight",
    { configurable: true, get() { return 320; } });
  // rect 随 DOM 索引变化：换位后兄弟项 left 改变 → FLIP 算出位移差 → animate 被触发。
  // （真实浏览器里就是布局位置变化；固定 RECT 会命中「无位移跳过动画」的保护分支。）
  window.Element.prototype.getBoundingClientRect = function () {
    const parent = this.parentElement;
    const idx = parent ? Array.from(parent.children).indexOf(this) : 0;
    return { left: idx * 100, right: idx * 100 + 100, top: 0, bottom: 24,
             width: 100, height: 24, x: idx * 100, y: 0 };
  };
  // stub WAAPI：记录调用，不做真实动画
  window.Element.prototype.animate = function (frames, options) {
    anims.push({ el: this, frames, options });
    return { cancel() {}, finished: Promise.resolve() };
  };
  window.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function (...args) {
          calls.push({ fn: k, args });
          if (k === "boot") {
            return Promise.resolve({ version: "v-test", warnings: [], commands,
                                     adb: "adb", settings: opts.settings || {} });
          }
          if (k === "take_events") return Promise.resolve(batches[round++] || []);
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(window.document, "readyState",
    { value: "complete", configurable: true });
  window.eval(js);
  return { window, calls, anims, doc: window.document };
}
const pointer = (window, type, target, x, y) => {
  const ev = new window.MouseEvent(type, {
    bubbles: true, cancelable: true,
    clientX: x == null ? 10 : x, clientY: y == null ? 10 : y, button: 0,
  });
  (target || window).dispatchEvent(ev);
};

(async () => {
  const watchdog = setTimeout(() => {
    console.log("    (看门狗触发)");
    process.exit(fail ? 1 : 0);
  }, 40000);

  console.log("\n[A] FLIP 让位：指令卡拖动换位时其余卡片走 animate，被拖项不走");
  {
    const { window, anims, doc } = mkEnv();
    await waitFor(() => doc.querySelectorAll("#cmd-groups .cmd-chip").length === 3, 3000);
    const src = doc.querySelector('.cmd-chip[data-cmd-id="c"]');
    const dst = doc.querySelector('.cmd-chip[data-cmd-id="a"]');
    doc.elementFromPoint = () => dst;
    pointer(window, "pointerdown", src, 10, 10);
    await sleep(460);                       // 长按进入拖动态
    const before = anims.length;
    pointer(window, "pointermove", window, 80, 10);   // 插到 a 右半边
    await sleep(40);
    const after = anims.length;
    ok(after > before, "换位触发了 FLIP animate（让位动画）");
    const animatedEls = anims.slice(before).map((a) => a.el);
    ok(animatedEls.indexOf(src) === -1,
       "被拖的那张卡片自身不参与 FLIP（它用抬起态，不平移）");
    ok(anims[before] && anims[before].frames &&
       /translate/.test(JSON.stringify(anims[before].frames)),
       "FLIP 用 translate 位移补间");
    pointer(window, "pointerup", window, 80, 10);
    window.close();
  }

  console.log("\n[B] 工具子 tab 拖动换位同样走 FLIP，被拖项不参与");
  {
    const { window, anims, doc } = mkEnv();
    await waitFor(() => doc.querySelector('.tool-subtab[data-tool-tab="shot"]'), 3000);
    const btn = doc.querySelector('.tool-subtab[data-tool-tab="shot"]');
    const target = doc.querySelector('.tool-subtab[data-tool-tab="diag"]');
    doc.elementFromPoint = () => target;
    btn.dispatchEvent(Object.assign(new window.Event("pointerdown", { bubbles: true }),
      { button: 0, clientX: 10, clientY: 10 }));
    await waitFor(() => btn.classList.contains("is-dragging"), 1500, "长按激活");
    const before = anims.length;
    const mv = new window.Event("pointermove", { bubbles: true });
    Object.defineProperty(mv, "clientX", { value: 80 });
    Object.defineProperty(mv, "clientY", { value: 12 });
    window.dispatchEvent(mv);
    await sleep(40);
    ok(anims.length > before, "子 tab 换位触发 FLIP animate");
    ok(anims.slice(before).every((a) => a.el !== btn), "被拖的子 tab 自身不参与 FLIP");
    window.close();
  }

  console.log("\n[C] 松手落位：指令卡不再全量重绘、子 tab 不搬动按钮节点");
  {
    // 源里不应再有「onCmdPointerUp 调 applyCmdFilter」这种抹掉落位动画的重绘
    const upBody = js.slice(js.indexOf("function onCmdPointerUp"),
                            js.indexOf("function onCmdPointerUp") + 700);
    ok(!/applyCmdFilter\s*\(\s*\)/.test(upBody),
       "指令卡松手不再调用 applyCmdFilter 全量重绘（保留落位过渡）");
    const toolUp = js.slice(js.indexOf("function onToolTabPointerUp"),
                            js.indexOf("function onToolTabPointerUp") + 900);
    ok(!/applyToolTabOrder\s*\(\s*\)/.test(toolUp),
       "子 tab 松手不再 applyToolTabOrder 搬动按钮（保留落位过渡）");
    ok(/appendChild\(p\)/.test(toolUp) && /toolTabPane\(b\.dataset\.toolTab\)/.test(toolUp),
       "子 tab 松手只按按钮顺序同步面板");
  }

  console.log("\n[D] CSS：三处抬起/落位过渡就位");
  {
    const cmd = css.slice(css.indexOf(".cmd-chip {"), css.indexOf(".cmd-chip:hover"));
    ok(/transition[\s\S]*transform/.test(cmd), "cmd-chip 过渡含 transform（抬起/落位平滑）");
    const tool = css.slice(css.indexOf(".tool-subtab {"),
                           css.indexOf(".tool-subtab:hover"));
    ok(/transition[\s\S]*transform/.test(tool) && /transition[\s\S]*opacity/.test(tool),
       "tool-subtab 过渡含 transform + opacity");
    ok(/\.tool-subtab\.is-dragging\s*\{[^}]*transform:\s*scale/.test(css),
       "tool-subtab.is-dragging 有抬起 scale");
    const fav = css.slice(css.indexOf(".fav-chip {"),
                          css.indexOf(".fav-chip:hover"));
    ok(/transition[\s\S]*opacity/.test(fav), "fav-chip 过渡含 opacity（抬起/落位平滑）");
    ok(/@media \(prefers-reduced-motion: reduce\)/.test(css), "尊重减少动画偏好");
  }

  console.log("\n[E] 常用路径 dragover 实时让位（不再等 drop 才跳）");
  {
    const { window, anims, doc } = mkEnv({
      settings: { file_fav_paths: JSON.stringify([
        { path: "/sdcard", alias: "" }, { path: "/data", alias: "" },
        { path: "/system", alias: "" }]) },
    });
    await waitFor(() => doc.querySelectorAll("#file-fav-chips .fav-go").length === 3, 3000);
    const chips = Array.from(doc.querySelectorAll("#file-fav-chips .fav-chip:not(.fav-add)"));
    const dt = { setData() {}, getData() { return "0"; }, effectAllowed: "", dropEffect: "" };
    chips[0].dispatchEvent(Object.assign(new window.Event("dragstart", { bubbles: true }), { dataTransfer: dt }));
    const before = anims.length;
    // dragover 命中第 3 个：应立即让位（DOM 顺序变化），无需等 drop
    chips[2].dispatchEvent(Object.assign(
      new window.Event("dragover", { bubbles: true, cancelable: true }), { dataTransfer: dt }));
    await sleep(30);
    const gos = Array.from(doc.querySelectorAll("#file-fav-chips .fav-go")).map((b) => b.textContent);
    ok(gos.join("|") === "/data|/system|/sdcard",
       "dragover 就已实时让位到目标后： " + gos.join("|"));
    ok(anims.length > before, "让位同时触发 FLIP animate");
    window.close();
  }

  clearTimeout(watchdog);
  console.log("\n" + "=".repeat(46));
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
