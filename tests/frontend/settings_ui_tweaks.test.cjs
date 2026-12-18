/* jsdom 前端测试：设置页两处 UI 微调
 *   ① 「关于」子 tab 补 data-icon="info"，且图标表里有 info 图形；
 *   ② 配置页保存目录标签更名为「全局文件统一保存目录」，并单独放宽 label 列。
 *
 * 纯 CSS / HTML 约定 + 图标注入行为断言（jsdom 不做布局计算）。
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name); }
}

(async () => {
  console.log("[1] 关于子 tab 的 info 图标");
  ok(/data-about-tab="overview"[^>]*data-icon="info"/.test(html),
     "「关于」子 tab 带 data-icon=\"info\"");
  ok(/"info":\s*'<circle/.test(js), "BTN_ICONS 定义了 info 图形（圆圈 i）");
  ok(/\.about-subtab\s+\.btn-ic/.test(css), "about-subtab 的图标有尺寸样式（15px）");

  // 图标注入：data-icon 在启动时被 decorateIcons(document) 换成内联 svg，
  // 断言 info 图标真能渲染进「关于」按钮（而不只是 HTML 里写了属性）。
  {
    const dom = new JSDOM(html, {
      runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
    const { window } = dom;
    window.pywebview = { api: new Proxy({}, {
      get(t, k) { if (k === "then") return undefined; return () => Promise.resolve({ ok: true }); },
    }) };
    Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
    window.eval(js);
    await new Promise((r) => setTimeout(r, 60));
    const about = window.document.querySelector('[data-about-tab="overview"]');
    ok(!!about && !!about.querySelector("svg.btn-ic"),
       "启动后「关于」按钮注入了内联 svg 图标");
    window.close();
  }

  console.log("\n[2] 配置页保存目录标签更名");
  ok(/class="about-row about-row-savedir"><span>全局文件统一保存目录<\/span>/.test(html),
     "配置页标签为「全局文件统一保存目录」且带 about-row-savedir 类");
  ok(!/class="about-row"><span>保存目录<\/span>/.test(html),
     "旧的「保存目录」短标签在配置页已移除");
  ok(/\.about-row-savedir\s*>\s*span\s*\{[^}]*width:\s*180px/.test(css),
     "长标签有专用加宽规则（110px→180px，避免折行）");
  // 保存目录模块已精简：仅工具页保留一处「保存目录」label；Logcat 共享行只留
  // 缓冲区选择；文件页与 Logcat 页不再重复展示保存目录输入框。
  ok((html.match(/<label class="lbl">保存目录<\/label>/g) || []).length === 1,
     "仅工具页保留一处「保存目录」label（文件 / Logcat 页模块已移除）");
  ok(/<label class="lbl">缓冲区<\/label>/.test(html),
     "Logcat 共享行保留缓冲区选择");
  ok(!/id="lc-dir"/.test(html) && !/id="file-dir"/.test(html),
     "文件 / Logcat 页不再有重复保存目录输入框（lc-dir / file-dir）");

  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
