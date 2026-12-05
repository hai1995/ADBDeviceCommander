/* jsdom 前端行为测试：投屏 / 元素审查「默认占位图」

   两个画面预览区在没有真实内容时不能空成一块（还带破图）：
   1) 两处占位图都在 HTML 里，用 currentColor 内联 SVG 画设备示意，默认可见；
   2) 备用投屏出现真实低帧率画面时收起占位图，停止投屏后恢复；
   3) 回归保护：#mirror-preview 未投屏时仍带 hidden（旧测试契约不变），
      且元素审查采集到截图后仍由既有逻辑隐藏空态占位。 */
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

function mkEnv(mirrorStart) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window: w } = dom;
  let round = 0;
  w.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function (...args) {
          if (k === "boot") {
            return Promise.resolve({ ok: true, version: "v", warnings: [], commands: [], adb: "adb" });
          }
          if (k === "take_events") {
            round++;
            if (round === 1) return Promise.resolve([{ kind: "booted", payload: {
              version: "v", settings: {}, warnings: [],
            } }]);
            return Promise.resolve([]);
          }
          if (k === "mirror_start") return Promise.resolve(mirrorStart);
          if (k === "mirror_stop") return Promise.resolve({ ok: true });
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(w.document, "readyState", { value: "complete", configurable: true });
  w.eval(js);
  return w;
}

(async () => {
  const watchdog = setTimeout(() => {
    console.log("    (看门狗触发：按当前结果退出)");
    process.exit(fail ? 1 : 0);
  }, 30000);

  console.log("\n[0] 结构：两处占位图都存在且默认可见");
  {
    const w = mkEnv({});
    const doc = w.document;

    const ph = doc.getElementById("mirror-placeholder");
    ok(!!ph, "投屏占位块 #mirror-placeholder 存在");
    ok(ph && !ph.hidden, "投屏占位图默认可见");
    ok(ph && !!ph.querySelector("svg.mirror-placeholder-art"), "投屏占位图含内联 SVG 设备示意");
    ok(ph && /设备画面预览/.test(ph.textContent), "投屏占位图有引导文案");
    ok(ph && /独立窗口/.test(ph.textContent), "文案说明 scrcpy 画面在独立窗口");

    const se = doc.getElementById("ui-screen-empty");
    ok(se && se.classList.contains("ui-empty-figure"), "元素审查空态是占位图版式");
    ok(se && !!se.querySelector("svg.ui-empty-art"), "元素审查占位图含内联 SVG 设备示意");
    ok(se && /尚无截图/.test(se.textContent), "元素审查保留原「尚无截图」提示");
    ok(se && !!se.querySelector(".ui-empty-sub"), "元素审查占位图有引导文案");

    ok(/\.mirror-placeholder\s*\{/.test(css), "CSS 定义了投屏占位图样式");
    ok(/\.ui-empty-figure\s*\{/.test(css), "CSS 定义了元素审查占位图版式");
    ok(/currentColor/.test(html), "占位图用 currentColor 跟随主题");

    // 回归保护：旧契约不动
    ok(doc.getElementById("mirror-preview").hidden === true, "预览块未投屏时仍带 hidden");
    ok(/uiScreenEmpty\.hidden\s*=\s*true/.test(js), "采集到截图后仍隐藏空态占位");
  }

  console.log("\n[1] 投屏：真实画面出现收起占位图，停止后恢复");
  {
    const w = mkEnv({ ok: true, started: [
      { serial: "S1", mode: "snap", frame_url: "http://127.0.0.1:45678/frame" },
    ], failed: [] });
    const doc = w.document;
    const ph = doc.getElementById("mirror-placeholder");
    const prev = doc.getElementById("mirror-preview");
    await sleep(80);

    const start = doc.getElementById("tool-mirror");
    start.disabled = false;
    start.dispatchEvent(new w.Event("click", { bubbles: true }));
    ok(await waitFor(() => prev.hidden === false, 3000, "预览块出现"), "低帧率画面出现 → 预览块显示");
    ok(ph.hidden === true, "真实画面出现 → 占位图隐藏");

    const stop = doc.getElementById("tool-mirror-stop");
    stop.disabled = false;
    stop.dispatchEvent(new w.Event("click", { bubbles: true }));
    ok(await waitFor(() => ph.hidden === false, 3000, "占位图恢复"), "停止投屏 → 占位图恢复");
    ok(prev.hidden === true, "停止投屏 → 预览块隐藏");
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})();
