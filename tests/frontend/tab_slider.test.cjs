/* jsdom 前端测试：顶部主 tab 的「滑动式选中指示器」（Sliding Active Indicator）
 *
 * 锁定行为：
 *  [0] HTML：#tabs 内有 .tab-slider 浮层，6 个页签按钮不变；
 *  [1] CSS：.tab-slider 用 transform/width 过渡；has-slider 时按钮自身高亮让位；
 *      尊重 prefers-reduced-motion；
 *  [2] 启动后（即便停在默认 cmd 页）指示器已定位、has-slider 已挂、opacity=1；
 *  [3] 点击切页 → 指示器 transform/width 跟着 active 按钮的 offsetLeft/Width 走（滑动到位）；
 *  [4] 恢复上次停留页（persist:false）是瞬时归位，不留动画尾巴；
 *  [5] 窗口 resize 后按新几何重新测量（瞬时归位）。
 *
 * jsdom 下 offsetWidth/offsetLeft 恒为 0，故对 .tab-btn 做 stub 来验证定位算式。 */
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
async function waitFor(fn, ms = 5000, label = "") {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    let v = false;
    try { v = !!fn(); } catch (e) { v = false; }
    if (v) return true;
    await sleep(30);
  }
  return false;
}

// 给 6 个页签分配可辨认的几何：第 i 个 left = 10 + i*90，width = 80 + i
const GEO = {};
["cmd", "tools", "perf", "logcat", "files", "about"].forEach((k, i) => {
  GEO[k] = { left: 10 + i * 90, width: 80 + i };
});

function mkEnv(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const settings = opts.settings || {};
  const pending = [
    { kind: "booted", payload: { version: "v-test", warnings: [], adb: "adb",
                                 commands: [], settings } },
    { kind: "devices", payload: { items: [{ serial: "A1", model: "Pixel", ok: true,
                                            checked: true, state: "device" }] } },
  ];
  // stub 几何：按 data-tab 给出 offsetLeft/offsetWidth
  Object.defineProperty(window.HTMLElement.prototype, "offsetLeft", {
    configurable: true,
    get() {
      const k = this.dataset && this.dataset.tab;
      return GEO[k] ? GEO[k].left : 0;
    },
  });
  Object.defineProperty(window.HTMLElement.prototype, "offsetWidth", {
    configurable: true,
    get() {
      const k = this.dataset && this.dataset.tab;
      return GEO[k] ? GEO[k].width : 0;
    },
  });
  const impl = {
    boot: () => Promise.resolve({ version: "v-test", warnings: [], adb: "adb",
                                  commands: [], settings }),
    take_events: () => Promise.resolve(pending.splice(0)),
    default_save_dir: () => Promise.resolve({ dir: "" }),
    save_settings: () => Promise.resolve({ ok: true }),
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
  return { window, doc: window.document };
}

const slider = (doc) => doc.getElementById("tab-slider");
const tabBtn = (doc, k) => doc.querySelector('.tab-btn[data-tab="' + k + '"]');

(async () => {
  console.log("\n[0] HTML 结构：#tabs 内有滑动浮层，6 个页签不变");
  {
    const { doc } = mkEnv();
    ok(!!doc.querySelector("#tabs .tab-slider"), "#tabs 内含 .tab-slider 浮层");
    ok(slider(doc).getAttribute("aria-hidden") === "true", "浮层标 aria-hidden（不进无障碍树）");
    ok(doc.querySelectorAll("#tabs .tab-btn").length === 6, "仍是 6 个页签按钮");
  }

  console.log("\n[1] CSS：过渡 / 让位 / 减少动画");
  {
    const i = css.indexOf(".tab-slider {");
    const block = css.slice(i, css.indexOf("}", i) + 1);
    ok(!!block && /transition[\s\S]*transform/.test(block), "浮层对 transform 做过渡（滑动）");
    ok(/transition[\s\S]*width/.test(block), "浮层对 width 做过渡（宽度平滑变化）");
    ok(/\.tabs\.has-slider \.tab-btn\.active \{[^}]*background:\s*transparent/.test(css),
       "JS 接管后按钮自身高亮透明，交浮层呈现");
    ok(/\.tabs\s*\{[^}]*position:\s*relative/.test(css), "#tabs 为定位上下文");
    ok(/@media \(prefers-reduced-motion: reduce\)[\s\S]*?\.tab-slider\s*\{[^}]*transition:\s*none/.test(css),
       "尊重减少动画偏好");
    // 原 .tab-btn.active 规则保留（渐进增强：JS 未接管时仍瞬时高亮）
    const a = css.indexOf(".tab-btn.active {");
    const ablock = css.slice(a, css.indexOf("}", a) + 1);
    ok(/linear-gradient/.test(ablock) && /inset 0 1px 0/.test(ablock),
       "原 .tab-btn.active 渐变/内高光保留（无 JS 时退化可用）");
  }

  console.log("\n[2] 启动后（默认 cmd 页）指示器已定位、已接管");
  {
    const { doc } = mkEnv();
    ok(await waitFor(() => slider(doc).classList.contains("has-slider") ||
                            doc.getElementById("tabs").classList.contains("has-slider"),
                      4000, "接管"),
       "启动后 #tabs 挂上 has-slider");
    ok(await waitFor(() => slider(doc).style.opacity === "1", 4000, "显示"),
       "浮层透明度为 1（默认页也定位）");
    ok(slider(doc).style.transform.includes("translateX(" + GEO.cmd.left + "px)"),
       "浮层定位到 cmd 页签（" + slider(doc).style.transform + "）");
    ok(slider(doc).style.width === GEO.cmd.width + "px",
       "浮层宽度等于 cmd 页签宽度（" + slider(doc).style.width + "）");
  }

  console.log("\n[3] 点击切页 → 指示器滑动到新页签");
  {
    const { doc } = mkEnv();
    await waitFor(() => slider(doc).style.opacity === "1", 4000, "就绪");
    tabBtn(doc, "logcat").click();
    await sleep(40);
    ok(slider(doc).style.transform.includes("translateX(" + GEO.logcat.left + "px)"),
       "切到 Logcat → 浮层滑到 logcat（" + slider(doc).style.transform + "）");
    ok(slider(doc).style.width === GEO.logcat.width + "px",
       "浮层宽度更新为 logcat 宽度");
    ok(tabBtn(doc, "logcat").classList.contains("active"), "Logcat 页签 active");
    // 切回 cmd
    tabBtn(doc, "cmd").click();
    await sleep(40);
    ok(slider(doc).style.transform.includes("translateX(" + GEO.cmd.left + "px)"),
       "切回 cmd → 浮层滑回原位");
  }

  console.log("\n[4] 恢复上次停留页（persist:false）瞬时归位");
  {
    const { doc } = mkEnv({ settings: { main_active_tab: "files" } });
    ok(await waitFor(() => slider(doc).style.transform.includes("translateX(" + GEO.files.left + "px)"),
                     4000, "恢复定位"),
       "启动恢复到 files → 浮层直接定位到 files（" + slider(doc).style.transform + "）");
    ok(slider(doc).style.width === GEO.files.width + "px", "宽度对应 files 页签");
  }

  console.log("\n[5] resize 后按新几何重新测量");
  {
    const { doc, window } = mkEnv();
    await waitFor(() => slider(doc).style.opacity === "1", 4000, "就绪");
    // 当前 active 是 cmd（默认页）：模拟窗口缩放后 cmd 页签的新几何
    GEO.cmd.left = 555; GEO.cmd.width = 123;
    window.dispatchEvent(new window.Event("resize"));
    await sleep(40);
    ok(slider(doc).style.transform.includes("translateX(555px)"),
       "resize 后浮层重新定位（" + slider(doc).style.transform + "）");
    ok(slider(doc).style.width === "123px", "resize 后宽度重新测量");
    // 还原，避免影响其它用例（同进程内共享 GEO）
    GEO.cmd.left = 10; GEO.cmd.width = 80;
  }

  console.log("\n" + "=".repeat(46));
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
