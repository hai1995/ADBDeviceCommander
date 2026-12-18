/* jsdom 前端测试：设备栏「全局层级」审视修复
   回归背景：设备列表在 DOM 里本就是跨 tab 常驻的全局栏，但它和右侧内容面板
   用同一套圆角卡片材质、又紧贴「设备指令」tab 下方，视觉上被误读成该 tab 的
   内部项（用户实报）。本轮以资深 UI 视角把它提升为「应用框架层」：
     1. 头部加「全局」作用域徽标（含 title 说明跨页共享）；
     2. 副标题点明 GLOBAL；
     3. 设备栏左侧磷光青导能轨 + 渐变表面，与内容面板拉开材质层级；
     4. 折叠窄轨隐藏徽标 / 副标题，保留导能轨作为身份标识；
     5. DOM 升级为整体左右布局：设备栏是 .main-row 直属的常驻左栏，与右侧
        .app-main（含顶栏 + 内容）平级，真正贯穿全高、独立于 tab 体系。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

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

console.log("\n[G] 设备栏全局层级：语义标识 + 视觉分层 + DOM 结构");

// ---- 1) 全局作用域徽标 ----
{
  const doc = new JSDOM(html).window.document;
  const head = doc.querySelector(".sidebar-head");
  ok(!!head, "设备栏头部 .sidebar-head 存在");
  const badge = doc.querySelector(".sidebar-head .scope-badge");
  ok(!!badge, "头部有全局作用域徽标 .scope-badge");
  ok(badge && /全局/.test(badge.textContent), "徽标文案含「全局」");
  ok(badge && /页面/.test(badge.getAttribute("title") || "") &&
     /保持|共享|跨/.test(badge.getAttribute("title") || ""),
     "徽标 title 说明「切换页面保持状态 / 跨页共享」");
  // 徽标紧跟标题区（在 .sidebar-title 之后、.side-sub 之前）
  const kids = Array.from(head.children);
  const iTitle = kids.findIndex((el) => el.classList.contains("sidebar-title"));
  const iBadge = kids.findIndex((el) => el.classList.contains("scope-badge"));
  ok(iTitle >= 0 && iBadge > iTitle, "徽标位于标题之后（与「已连接设备」同属身份区）");
}

// ---- 2) 副标题点明 GLOBAL ----
{
  const doc = new JSDOM(html).window.document;
  const sub = doc.querySelector(".sidebar-head .side-sub");
  ok(sub && /GLOBAL/.test(sub.textContent), "副标题含 GLOBAL（明确跨页作用域）");
}

// ---- 3) 视觉分层：设备栏 ≠ 内容面板 ----
{
  const bar = cssBlock(".device-sidebar");
  ok(!!bar && /inset\s+3px\s+0\s+0\s+var\(--accent/.test(bar),
     "设备栏左缘有 accent 导能轨（框架层身份标识）");
  ok(!!bar && /background:\s*linear-gradient/.test(bar),
     "设备栏用渐变表面，与内容面板纯色材质拉开层级");
  // 折叠窄轨：保留导能轨，但底色回归纯色（渐变在窄轨无意义）
  const colBar = cssBlock(".main-row.sidebar-collapsed .device-sidebar");
  ok(!!colBar && /background:\s*var\(--surface-2\)/.test(colBar),
     "折叠窄轨底色回归纯色（渐隐）");
  // scope-badge 有独立样式（描边胶囊）
  const badge = cssBlock(".scope-badge");
  ok(!!badge && /border-radius:\s*999px/.test(badge), "徽标为描边胶囊样式");
  ok(!!badge && /var\(--accent-soft\)/.test(badge) && /var\(--accent\)/.test(badge),
     "徽标配色走主题令牌（深浅主题自适应）");
}

// ---- 4) 折叠态隐藏新元素（导能轨保留）----
{
  const ruleStart = css.indexOf(".main-row.sidebar-collapsed .side-sub");
  const selectorList = ruleStart >= 0 ? css.slice(ruleStart, css.indexOf("{", ruleStart)) : "";
  ok(selectorList.indexOf(".main-row.sidebar-collapsed .scope-badge") >= 0,
     "折叠窄轨隐藏「全局」徽标（窄轨只留铭牌与导能轨）");
}

// ---- 5) DOM 结构：整体左右布局，设备栏是贯穿全高的全局常驻栏 ----
{
  const doc = new JSDOM(html).window.document;
  const row = doc.querySelector(".main-row");
  const kids = Array.from(row.children).map((el) => el.id || el.className);
  ok(kids.indexOf("device-sidebar") < kids.indexOf("app-main"),
     "设备栏与右侧主区平级、位于其前（整体左右布局的常驻左栏）");
  // 顶栏随右侧主区一起，而非压在设备栏之上——设备栏真正贯穿全高
  const appMain = doc.querySelector(".app-main");
  ok(appMain && appMain.contains(doc.querySelector("header.topbar")),
     "顶栏在右侧主区内（设备栏与顶栏平级，不再从属于 tab 顶栏）");
  // 设备栏不在任何 section.tab / .app-main 内部（否则就真是某页内部项了）
  ok(!doc.querySelector("section.tab #device-sidebar") &&
     !doc.querySelector(".app-main #device-sidebar"),
     "设备栏不属于任何 tab 面板或右侧主区（全局共享）");
}

console.log("\n" + "=".repeat(46));
console.log("结果：" + pass + " 通过 / " + fail + " 失败");
process.exit(fail ? 1 : 0);
