/* jsdom 前端测试：工具页滚动容器锁定（CSS / HTML 约定）。
   背景（用户实报）：工具页右侧区域高度超出后没有地方往下滚——目录行 +
   两张工具卡是纯堆叠，既没有 Logcat 视图 / 文件表格那样的 flex 生长区，
   tab 自身也没有滚动，超出部分被 .content 的 overflow:hidden 直接裁掉。
   初版修复：.tab[data-tab="tools"] 开滚动 + 子项 flex:none。

   二次改进（用户实报）：整页滚动时顶部的子 tab 栏也跟着滚走，想切工具得先
   滚回顶部。改为滚动下沉——tab 自身 overflow:hidden，顶部两行（保存目录行 +
   子 tab 栏）flex:none 固定，#tool-panes 吃满剩余高度并 overflow-y:auto 内部
   滚动。本文件锁定新约定，防止改回整页滚动或把规则挪丢。 */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");

let pass = 0, fail = 0;
function ok(c, n) {
  if (c) { pass++; console.log("  ✓ " + n); }
  else { fail++; console.log("  ✗ " + n); }
}
function cssBlock(sel) {
  const i = css.indexOf(sel + " {");
  return i < 0 ? "" : css.slice(i, css.indexOf("}", i));
}

console.log("\n[F] 工具页滚动容器：高度超出可完整滚出（用户实报修复锁定）");

// 工具页 section 全文（后续结构断言共用）
const toolsStart = html.indexOf('<section class="tab" data-tab="tools">');
const toolsEnd = html.indexOf("</section>", toolsStart);
const toolsBlock = html.slice(toolsStart, toolsEnd);

// ---- 1) 工具页 tab 自身不再整页滚动（顶部两行要固定） ----
const tt = cssBlock('.tab[data-tab="tools"]');
ok(!!tt, ".tab[data-tab=\"tools\"] 有专用规则（修复不能丢）");
ok(/overflow:\s*hidden/.test(tt),
   "工具页 overflow:hidden（不再整页滚，否则顶部子 tab 栏跟着滚走）");
ok(!/overflow:\s*auto/.test(tt), "工具页不再是 overflow:auto 整页滚动");

// ---- 2) 顶部子项不参与列向压缩：固定固有高度，常驻可见 ----
const kids = cssBlock('.tab[data-tab="tools"] > *');
ok(!!kids && /flex:\s*none/.test(kids),
   "工具页直接子项 flex:none（保存目录行 / 子 tab 栏保持固有高度、固定顶部）");

// ---- 3) 滚动下沉到 #tool-panes：吃满剩余高度、内部滚动 ----
const panes = cssBlock('#tool-panes');
ok(!!panes, "#tool-panes 有专用滚动规则");
ok(/flex:\s*1/.test(panes), "#tool-panes flex:1（吃满 tab 剩余高度）");
ok(/min-height:\s*0/.test(panes), "#tool-panes min-height:0（能收缩到小于内容高度才会滚）");
ok(/overflow-y:\s*auto/.test(panes), "#tool-panes overflow-y:auto（竖向滚动发生在此）");

// ---- 3b) 结构：子 tab 栏在 panes 之上（顶部固定、内容在下方滚动） ----
ok(toolsBlock.indexOf('id="tool-subtabs"') >= 0
   && toolsBlock.indexOf('id="tool-panes"') > toolsBlock.indexOf('id="tool-subtabs"'),
   "子 tab 栏在 panes 之前（DOM 顺序保证顶部固定、内容下沉滚动）");

// ---- 4) 工具页结构保持完整：目录行 + 两张工具卡仍在 ----
ok(toolsStart >= 0 && toolsEnd > toolsStart, "index.html 存在工具页 section");
ok(/id="tool-dir"/.test(toolsBlock) && /id="tool-open"/.test(toolsBlock),
   "保存目录行在位（tool-dir / tool-open）");
ok(/id="tool-shot"/.test(toolsBlock), "设备截图卡在位（tool-shot）");
ok(/id="tool-rec"/.test(toolsBlock) && /id="rec-zip"/.test(toolsBlock),
   "设备录屏卡在位（tool-rec / rec-zip，含竖排开关组）");

console.log("\n==============================================");
console.log("结果：" + pass + " 通过 / " + fail + " 失败");
process.exit(fail ? 1 : 0);
