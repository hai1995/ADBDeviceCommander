/* jsdom 前端行为测试：新建命令「标签」字段的模糊下拉
 *
 * 需求：标签可自由填写，也可从已有标签模糊选择。锁定：
 *   1. 标签输入框后面有下拉容器，初始隐藏；
 *   2. 聚焦/输入时按当前片段模糊匹配已有标签（子串 + 子序列）；
 *   3. 点选/回车选中后写回逗号分隔字段，下拉收起；
 *   4. 无匹配时照常可自由输入，保存原样落盘。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");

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
    await sleep(40);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

const CMDS = [
  { id: "u1", name: "A", labels: ["通用"], builtin: false,
    commands: [{ command: "adb shell date" }], clickCount: 0 },
  { id: "u2", name: "B", labels: ["PROJ_A"], builtin: false,
    commands: [{ command: "adb reboot" }], clickCount: 0 },
  { id: "u3", name: "C", labels: ["车机"], builtin: false,
    commands: [{ command: "adb devices" }], clickCount: 0 },
  { id: "u4", name: "D", labels: ["网络"], builtin: false,
    commands: [{ command: "adb shell ping" }], clickCount: 0 },
];

async function boot() {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
  const w = dom.window;
  const calls = [];
  let round = 0;
  w.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function (...args) {
          calls.push({ fn: k, args });
          if (k === "boot") return Promise.resolve({ version: "v-test", warnings: [], adb: "adb", commands: CMDS });
          if (k === "take_events") {
            const b = round === 0
              ? [{ kind: "booted", payload: { version: "v-test", warnings: [], adb: "adb", commands: CMDS } }]
              : [];
            round++;
            return Promise.resolve(b);
          }
          if (k === "save_commands") return Promise.resolve({ ok: true });
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(w.document, "readyState", { value: "complete", configurable: true });
  w.eval(js);
  await waitFor(() => !!w.document.querySelector(".cmd-chip"), 4000, "命令渲染");
  return { w, d: w.document, calls };
}

function typeInto(w, input, value) {
  input.value = value;
  input.dispatchEvent(new w.Event("input", { bubbles: true }));
}

const opts = (d) => Array.from(d.querySelectorAll("#cmd-label-suggest-item, #cmd-label-suggest .cmd-label-suggest-item"))
  .map((e) => e.textContent);

(async () => {
  console.log("[1] 结构与样式");
  {
    const { w, d } = await boot();
    ok(!!d.getElementById("cmd-label-suggest"), "标签输入框后有下拉容器 #cmd-label-suggest");
    const inp = d.getElementById("cmd-edit-labels");
    ok(inp && inp.getAttribute("role") === "combobox", "标签输入框是无障碍 combobox");
    ok(/\.cmd-label-suggest\s*\{[^}]*position:\s*absolute/.test(css), "CSS 提供绝对定位的下拉样式");
    // 回归：容器若继承 .modal-body 的 pre-wrap，input 前后的 HTML 缩进会变成真实空行
    // （上 2 行 / 下 3 行），「标签」这一格上下会各空出一大块，看起来像间距被撑爆。
    ok(/\.cmd-label-combo\s*\{[^}]*white-space:\s*normal/.test(css),
      "标签输入框容器显式 white-space: normal（不继承弹窗的 pre-wrap）");
    w.close();
  }

  console.log("\n[2] 打开新建命令弹窗：下拉初始隐藏");
  {
    const { w, d } = await boot();
    d.getElementById("btn-cmd-new").dispatchEvent(new w.Event("click", { bubbles: true }));
    ok(!d.getElementById("cmd-edit-modal").classList.contains("hidden"), "新建命令弹窗已打开");
    const box = d.getElementById("cmd-label-suggest");
    ok(box.hidden === true, "未聚焦时下拉隐藏");
    w.close();
  }

  console.log("\n[3] 聚焦显示已有标签；输入模糊过滤（子串 + 子序列）");
  {
    const { w, d } = await boot();
    d.getElementById("btn-cmd-new").dispatchEvent(new w.Event("click", { bubbles: true }));
    const inp = d.getElementById("cmd-edit-labels");
    const box = d.getElementById("cmd-label-suggest");
    inp.dispatchEvent(new w.Event("focus", { bubbles: true }));
    ok(box.hidden === false, "聚焦后下拉显示");
    ok(opts(d).includes("通用") && opts(d).includes("PROJ_A"), "空片段列出已有标签");

    typeInto(w, inp, "PRO");
    ok(box.hidden === false && opts(d).includes("PROJ_A"), "子串匹配 PRO → PROJ_A");
    ok(!opts(d).includes("车机"), "不匹配的标签不出现");

    // 子序列模糊：P_A 按顺序出现在 PROJ_A 中
    typeInto(w, inp, "P_A");
    ok(opts(d).includes("PROJ_A"), "子序列模糊 P_A → PROJ_A");

    typeInto(w, inp, "XYZ不存在");
    ok(box.hidden === true || opts(d).length === 0, "无匹配时下拉收起");
    w.close();
  }

  console.log("\n[4] 点选 / 回车写回字段，且可继续自由输入");
  {
    const { w, d } = await boot();
    d.getElementById("btn-cmd-new").dispatchEvent(new w.Event("click", { bubbles: true }));
    const inp = d.getElementById("cmd-edit-labels");
    const box = d.getElementById("cmd-label-suggest");
    typeInto(w, inp, "PRO");
    const item = Array.from(box.children).find((e) => e.textContent === "PROJ_A");
    ok(!!item, "下拉里有 PROJ_A 项");
    item.dispatchEvent(new w.Event("mousedown", { bubbles: true, cancelable: true }));
    item.dispatchEvent(new w.Event("click", { bubbles: true }));
    ok(inp.value.indexOf("PROJ_A") >= 0, "点选后写回标签字段");
    ok(box.hidden === true, "点选后下拉收起");

    // 回车选中第一项
    inp.value = "";
    inp.dispatchEvent(new w.Event("input", { bubbles: true }));
    inp.dispatchEvent(new w.KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true }));
    inp.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    ok(inp.value.trim().length > 0, "回车选中高亮项写回字段");
    w.close();
  }

  console.log("\n[5] 自由填写与保存不受影响");
  {
    const { w, d, calls } = await boot();
    d.getElementById("btn-cmd-new").dispatchEvent(new w.Event("click", { bubbles: true }));
    d.getElementById("cmd-edit-name").value = "新命令";
    const inp = d.getElementById("cmd-edit-labels");
    typeInto(w, inp, "自定义标签, PROJ");
    const item = Array.from(d.getElementById("cmd-label-suggest").children)
      .find((e) => e.textContent === "PROJ_A");
    if (item) item.dispatchEvent(new w.Event("click", { bubbles: true }));
    d.getElementById("cmd-edit-cmds").value = "adb shell date";
    d.getElementById("cmd-edit-save").dispatchEvent(new w.Event("click", { bubbles: true }));
    ok(await waitFor(() => calls.some((c) => c.fn === "save_commands"), 4000, "save_commands"), "保存请求已发出");
    const saved = (calls.find((c) => c.fn === "save_commands") || {}).args[0] || [];
    const mine = saved.find((c) => c.name === "新命令") || {};
    ok((mine.labels || []).includes("自定义标签"), "自由填写的标签原样保存");
    ok((mine.labels || []).includes("PROJ_A"), "下拉选中的标签一并保存");
    w.close();
  }

  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error(e);
  console.log(`\n结果：${pass} 通过 / ${fail + 1} 失败（异常中断）`);
  process.exit(1);
});
