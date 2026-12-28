/* jsdom 前端行为测试：功能项 → 方块复选框样式约定（纯 CSS + title，无 DOM 结构改动）。
   用正则断言样式表内容即可 —— 不需要真实渲染。
   目的：防止后续改动把复选框退回浏览器原生方框 / 拨动开关，或破坏密集场景的小尺寸变体。 */
const fs = require("fs");
const path = require("path");

const ROOT = "../../";
// 统一换行：本仓库提交进 git 的是 CRLF 文本，而下面的断言里有按 `\n` 写死的
// 多行选择器（见 [B] 段）。不归一化的话，这套断言只在「工作副本恰好是 LF」的
// 机器上通过，干净检出（CRLF）必然失败 —— 属测试自身缺陷。
const lf = (s) => s.replace(/\r\n/g, "\n");
const css = lf(fs.readFileSync(path.join(__dirname, ROOT, "frontend/css/app.css"), "utf8"));
const html = lf(fs.readFileSync(path.join(__dirname, ROOT, "frontend/index.html"), "utf8"));
const js = lf(fs.readFileSync(path.join(__dirname, ROOT, "frontend/js/app.js"), "utf8"));

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name); }
}
/** 取出某个选择器对应的 CSS 块正文（按 { } 配平） */
function block(selector) {
  const i = css.indexOf(selector);
  if (i < 0) return null;
  let depth = 0, started = false, end = i;
  for (let k = i; k < css.length; k++) {
    const c = css[k];
    if (c === "{") { depth++; started = true; }
    else if (c === "}") { depth--; if (started && depth === 0) { end = k; break; } }
  }
  return css.slice(i, end + 1);
}

console.log("\n[A] 全局功能项复选框基样式（方块 + 对勾）");
{
  const base = block('input[type="checkbox"] {');
  ok(!!base, "input[type=checkbox] 基规则存在");
  ok(/appearance:\s*none/.test(base || "") && /-webkit-appearance:\s*none/.test(base || ""),
    "appearance:none 抹掉浏览器原生方框（含 -webkit- 前缀）");
  ok(/width:\s*16px/.test(base || "") && /height:\s*16px/.test(base || ""),
    "方块为 16×16");
  ok(/border-radius:\s*4px/.test(base || ""), "圆角 4px（方块而非胶囊 / 拨动开关）");
  ok(!/999px/.test(base || ""), "不是胶囊轨道（无 999px 圆角）");
  ok(/box-shadow:\s*inset/.test(base || ""), "未选态有内阴影（凹陷质感）");
  ok(/background:\s*var\(--surface-2\)/.test(base || ""), "未选态为面板底色");
  ok(/vertical-align:\s*middle/.test(base || ""), "垂直居中对齐（表格/行内混排不乱）");
  ok(/input\[type="checkbox"\]:hover/.test(css), "有 hover 提亮描边");

  const mark = block('input[type="checkbox"]::after {');
  ok(!!mark, "对勾伪元素规则存在");
  ok(/content:\s*""/.test(mark || ""), "对勾用 content 伪元素绘制（无需额外 DOM）");
  ok(/border-width:\s*0 2px 2px 0/.test(mark || ""), "对勾用「右+下」两条边绘制");
  ok(/rotate\(45deg\)/.test(mark || ""), "对勾旋转 45°（纯 CSS 勾形）");
  ok(/opacity:\s*0/.test(mark || ""), "未选态对勾隐藏");

  const on = block('input[type="checkbox"]:checked {');
  ok(!!on, ":checked 选中态规则存在");
  ok(/linear-gradient/.test(on || ""), "选中态为渐变填充（非纯色）");
  ok(/0 0 8px/.test(on || ""), "选中态带外发光光晕");
  const markOn = block('input[type="checkbox"]:checked::after {');
  ok(/left:\s*50%/.test(markOn || "") && /opacity:\s*1/.test(markOn || ""),
    "选中态对勾居中显示（非滑块位移）");

  ok(/input\[type="checkbox"\]:focus-visible/.test(css) && /outline:/.test(block('input[type="checkbox"]:focus-visible {') || ""),
    "键盘聚焦有焦点环（focus-visible 不影响鼠标点击）");
  const dis = block('input[type="checkbox"]:disabled {');
  ok(/opacity:\s*\.45/.test(dis || "") && /cursor:\s*not-allowed/.test(dis || ""),
    "禁用态半透明 + 禁止光标（如离线设备卡的复选框）");
}

console.log("\n[B] 密集场景小尺寸变体（Logcat 级别 / 含系统应用）");
{
  const small = "#lc-levels input[type=\"checkbox\"],\n"
    + "#lc-cap-levels input[type=\"checkbox\"]";
  const b = block(small);
  ok(!!b, "密集场景小尺寸复选框规则存在（监控 / 抓取级别）");
  ok(/width:\s*14px/.test(b || "") && /height:\s*14px/.test(b || ""),
    "小方框为 14×14（不挤爆行高）");
  const mark = block('#lc-levels input[type="checkbox"]::after,\n'
    + '#lc-cap-levels input[type="checkbox"]::after {');
  ok(/width:\s*3px/.test(mark || "") && /height:\s*6px/.test(mark || ""),
    "小对勾为 3×6");
  // 「含系统应用」也统一为小方块，不再是 28×16 拨动开关
  const pkg = block('.pkg-pick .pkg-ops .pkg-sys input[type="checkbox"] {');
  ok(!!pkg && /width:\s*14px/.test(pkg) && /height:\s*14px/.test(pkg),
    "Logcat「含系统应用」为 14×14 小方块（不再拨动开关）");
  ok(!/28px|999px/.test(pkg || ""), "「含系统应用」规则无 28px 轨道 / 999px 胶囊残留");
  // 文件区复选框由 app.js 动态创建，仍带 .file-check 类（供 [B2] 的方框样式命中）
  ok(/file-check/.test(js), "app.js 动态文件行复选框仍带 .file-check 类");
}

console.log("\n[B2] 文件区多选：方块复选框（与全局同一套视觉语言）");
{
  const b = block("#file-body .file-check,\n#file-sel-all {");
  ok(!!b, "文件区复选框专用规则存在");
  ok(/width:\s*17px/.test(b || "") && /height:\s*17px/.test(b || ""),
    "方框为 17×17（贴合表格行高）");
  ok(/border-radius:\s*4px/.test(b || ""), "方框圆角 4px（方块而非胶囊）");
  ok(!/999px/.test(b || ""), "不是胶囊开关（无 999px 圆角）");
  ok(/background:\s*var\(--surface-2\)/.test(b || ""), "未选态为面板底色");
  const on = block("#file-body .file-check:checked,\n#file-sel-all:checked {");
  ok(/linear-gradient/.test(on || ""), "选中态为磷光青渐变（沿用主题强调色）");
  ok(/0 0 8px/.test(on || ""), "选中态带微光晕");
  const mark = block("#file-body .file-check::after,\n#file-sel-all::after {");
  ok(/border-width:\s*0 2px 2px 0/.test(mark || ""), "对勾用「右+下」两条边绘制");
  ok(/rotate\(45deg\)/.test(mark || ""), "对勾旋转 45°（纯 CSS 勾形）");
  ok(/opacity:\s*0/.test(mark || ""), "未选态对勾隐藏");
  const markOn = block("#file-body .file-check:checked::after,\n#file-sel-all:checked::after {");
  ok(/opacity:\s*1/.test(markOn || ""), "选中态显示对勾");
}

console.log("\n[G] 日志级别 title 提示（一眼看懂 V/D/I/W/E/F）");
{
  // 两组级别（落盘抓取 #lc-cap-levels + 实时监控 #lc-levels）各 6 个，共 12 个带 title
  const titled = html.match(/<label title="[^"]*"><input type="checkbox" value="[VDIWEF]" checked>[VDIWEF]<\/label>/g) || [];
  ok(titled.length === 12, "12 个日志级别 label 都带 title（实际 " + titled.length + "）");
  [["V", "Verbose"], ["D", "Debug"], ["I", "Info"],
   ["W", "Warn"], ["E", "Error"], ["F", "Fatal"]].forEach(([letter, full]) => {
    ok(new RegExp('title="[^"]*' + full).test(html),
      letter + " 级 title 含全称 " + full);
  });
  ok(/优先级最低/.test(html) && /优先级最高/.test(html),
    "title 说明级别高低（V 最低 / F 最高）");
}

console.log("\n[C] 结构完整性：复选框集合未被意外改动");
{
  const boxes = html.match(/<input type="checkbox"/g) || [];
  ok(boxes.length === 47,
    "index.html 静态复选框为 47 个（keep-input×1 + 监控级别×6 + 抓取级别×6 + Logcat×3 + 录屏×7[含收窄 logcat / 自动打开] + 工具×6 + APK 安装选项×3 + 应用管理「含系统应用」×1 + Monkey「含系统应用」×1 + Monkey 忽略选项×4 + Monkey「同步 Logcat」×1 + Monkey「异常时采集现场」×1 + 诊断包×1 + 元素审查「自动刷新」×1 + 全选×1 + 命令编辑「仅输入」×1 + 应用包名「含系统应用」×1 + 关于页「自动检查更新」×1 + 配置页「自动打开总闸」×1 + 下载/Logcat/诊断包「自动打开」×3）"
    + " -> 实际 " + boxes.length);
  ok(!/appearance:\s*checkbox/.test(css),
    "没有任何地方把复选框退回原生 appearance:checkbox");
  // radio 只允许用于「互斥模式」选择（Monkey 的指定应用 / 全系统 / 白名单 / 黑名单），
  // 不能把本套方块复选框体系里的功能项误写成单选按钮。
  const radios = html.match(/<input type="radio"/g) || [];
  const monkeyRadios = (html.match(/name="monkey-mode"/g) || []).length;
  ok(radios.length === 4 && monkeyRadios === 4,
    "radio 仅用于 Monkey 互斥模式切换（4 个），未混入复选框体系（实际 radio " + radios.length + "）");
  ok(/cb\.type = "checkbox"/.test(js), "app.js 动态复选框仍为原生 checkbox（全局方块样式自动生效）");
}

console.log("\n[D] 动效偏好");
{
  ok(/prefers-reduced-motion/.test(css),
    "尊重系统「减少动画」偏好（关闭过渡）");
}

console.log("\n[E] 录屏功能项横向换行布局（一行尽量多放，减小纵向占高）");
{
  ok(/class="rec-opts"/.test(html), "录屏卡片存在 .rec-opts 功能项容器");
  function divBlock(src, openIdx) {
    const re = /<div\b[^>]*>|<\/div>/g;
    re.lastIndex = openIdx;
    let depth = 0, m;
    while ((m = re.exec(src))) {
      if (m[0].charAt(1) === "/") {
        depth--;
        if (depth === 0) return src.slice(openIdx, m.index + m[0].length);
      } else depth++;
    }
    return null;
  }
  const optsBlock = divBlock(html, html.indexOf('<div class="rec-opts">'));
  ok(!!optsBlock, ".rec-opts 块可按 <div>/</div> 配平完整提取");
  ["rec-logcat", "rec-logcat-narrow", "rec-mic", "rec-zip",
   "rec-pointer-location", "rec-show-touches"].forEach((id) => {
    ok(new RegExp('id="' + id + '"').test(optsBlock || ""),
      "功能项 #" + id + " 收在 .rec-opts 内（换行排布）");
  });
  ok(!/tool-rec/.test(optsBlock || ""), "开始/停止按钮不混入功能项容器（按钮独占一行）");
  const b = block(".rec-opts {");
  ok(!!b && /flex-wrap:\s*wrap/.test(b || ""),
    ".rec-opts 横向自动换行（一行尽量多放几个，减小纵向占高）");
  ok(!!b && /align-items:\s*center/.test(b || ""), ".rec-opts 垂直居中对齐");
  ok(!!b && /gap:\s*6px\s+18px/.test(b || ""), "功能项行列间距紧凑（gap: 6px 18px）");
  const chk = block(".rec-opts .chk {");
  ok(!!chk && /width:\s*auto/.test(chk || ""),
    ".rec-opts 内的功能项按内容宽度排列（可一行多个，不再整行独占）");
  ok(!/id="rec-devaudio"/.test(html), "#rec-devaudio 仍从界面移除（功能不可稳定承诺）");
  ok(/id="rec-mic"/.test(html), "#rec-mic 已在界面恢复（同步录制电脑麦克风）");
  const micLabel = (html.match(/<label[^>]*>[^<]*<input[^>]*id="rec-mic"[^>]*>([^<]*)</) || [])[1] || "";
  ok(/电脑麦克风/.test(micLabel), "功能项文案点明「电脑麦克风」");
  ok(!/checked[^>]*id="rec-mic"/.test(html) && !/id="rec-mic"[^>]*checked/.test(html),
     "电脑麦克风默认不勾选（避免无声/权限问题被误当成故障）");
  ok(/本机麦克风/.test(html) && /不是电脑正在播放的声音/.test(html),
     "说明文字写清「本机麦克风说话声 ≠ 电脑播放的声音」");
  ok(/隐私和安全性/.test(html) && /麦克风/.test(html),
     "说明文字给出 Windows 麦克风权限的检查位置");
}

console.log("\n[F] 顶栏无重复品牌标题（原生标题栏已展示应用名）");
{
  ok(!/class="brand"/.test(html), "index.html 无 .brand 品牌标题（与原生标题栏重复）");
  ok(!/id="ver"/.test(html), "顶栏不再挂版本号元素 #ver");
  ok(/id="about-ver"/.test(html), "「关于」页仍展示版本号 #about-ver");
  ok(!/\.brand\s*\{/.test(css), "CSS 无 .brand 规则（已随品牌区一并清理）");
  ok(!/els\.ver/.test(js), "app.js 无 els.ver 引用（不会对已删除元素报错）");
}

console.log("\n" + "=".repeat(46));
console.log(`结果：${pass} 通过 / ${fail} 失败`);
process.exit(fail ? 1 : 0);
