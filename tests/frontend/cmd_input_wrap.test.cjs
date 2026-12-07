/* jsdom 前端回归测试：命令输入区按钮换行到第二行
 *
 * 用户反馈：执行 / 停止 / 保留输入三个按钮连同可长达 300px 的 prompt
 * 挤在同一行太局促，要求把按钮换到第二行。
 *
 * 修复走纯 CSS（.cmd-input-wrap 的 flex-basis 提到 100%），DOM 结构不动——
 * 这样新建 / 恢复工作区的 cloneNode 克隆零影响（见 app.js cloneWsPanel）。
 * 本文件锁定：
 *   [1] CSS 让输入框占满第一行（flex: 1 1 100%），按钮整组落到第二行；
 *   [2] CSS 保留 .inputbar 的 flex-wrap 兜底（窄面板不顶出）；
 *   [3] HTML DOM 顺序未变：输入框 → 执行 → 停止 → 保留输入，保证 basis
 *       100% 后按钮正好排在输入框之后、换到第二行。
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name); }
}

(async () => {
  console.log("[1] CSS：输入框占满第一行，按钮换到第二行");
  ok(/\.cmd-input-wrap\s*\{[^}]*flex:\s*1\s+1\s+100%/.test(css),
     ".cmd-input-wrap 用 flex: 1 1 100%（basis 100% → 输入框独占首行）");

  console.log("\n[2] CSS：保留 flex-wrap 兜底，窄面板不顶出");
  ok(/\.inputbar\s*\{[^}]*flex-wrap:\s*wrap/.test(css),
     ".inputbar 仍有 flex-wrap: wrap（拖窄分隔条时兜底换行）");

  console.log("\n[3] HTML：三个按钮是 inputbar 直接子节点，排在输入框之后");
  const doc = new JSDOM(html).window.document;
  const bar = doc.querySelector(".inputbar");
  ok(!!bar, "存在 .inputbar 命令输入行");
  if (bar) {
    const wrap = bar.querySelector(".cmd-input-wrap");
    const run = doc.getElementById("btn-run");
    const stop = doc.getElementById("btn-stop");
    const keep = bar.querySelector("label.keep-input");
    ok(!!wrap && !!run && !!stop && !!keep, "输入框与三个按钮均在 inputbar 内");
    const kids = Array.from(bar.children);
    const order = [wrap, run, stop, keep].map((el) => kids.indexOf(el));
    ok(order.every((i) => i >= 0)
       && order[1] > order[0] && order[2] > order[1] && order[3] > order[2],
       "DOM 顺序：输入框 → 执行 → 停止 → 保留输入（按钮整组落到第二行）");
  }

  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
