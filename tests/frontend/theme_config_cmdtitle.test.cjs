/* jsdom 前端回归测试：主题切换移入配置页 + 内置命令 title 展示命令原文
 *
 * 用户反馈两点：
 *   ① 顶部的「白天/黑夜」模式控件移到「配置」tab 中；
 *   ② 命令台的内置命令要能通过 title 看到具体命令内容。
 *
 * 本文件锁定：
 *   [A] 主题控件（#theme-switch，深/浅/随三态）位于配置 pane 内、不再在标题栏，
 *       且三态按钮齐全、id/class 不变（app.js 按 id 取元素，绑定逻辑不受影响）；
 *   [B] 用真实 app.js 渲染：内置命令 title 含命令原文（单条直接给、多条编号），
 *       用户自定义命令 title 保持原样；移到配置页后点击仍真正切换主题。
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
async function waitFor(fn, ms = 5000, label = "") {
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

async function boot(commands) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
  const w = dom.window;
  let round = 0;
  const payload = { version: "v-test", warnings: [], adb: "adb", commands,
                    settings: {}, state_labels: [], lc_buffers: [], adb_ok: true };
  w.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function () {
          if (k === "boot") return Promise.resolve(payload);
          if (k === "take_events") {
            const b = round === 0 ? [{ kind: "booted", payload }] : [];
            round++;
            return Promise.resolve(b);
          }
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(w.document, "readyState",
                        { value: "complete", configurable: true });
  w.eval(js);
  const d = w.document;
  await waitFor(() => d.querySelectorAll(".cmd-chip").length >= commands.length,
                5000, "命令渲染");
  return { w, d };
}

(async () => {
  console.log("[A] 主题控件 DOM 位置：配置页内、标题栏已无");
  const doc = new JSDOM(html).window.document;
  const sw = doc.getElementById("theme-switch");
  ok(!!sw, "#theme-switch 仍存在（id 不变，JS 按 id 绑定）");
  if (sw) {
    const cfg = sw.closest('.about-pane[data-about-pane="config"]');
    ok(!!cfg, "主题控件在「设置 → 配置」页内");
    ok(!sw.closest(".topbar"), "主题控件不再位于顶部标题栏");
    ok(!doc.querySelector(".topbar .theme-switch"), "标题栏已无 .theme-switch");
  }
  const modes = ["dark", "light", "system"];
  ok(modes.every((m) => !!doc.querySelector('.theme-switch .theme-opt[data-theme-mode="' + m + '"]')),
     "深 / 浅 / 随系统 三态按钮齐全");
  ok(!!doc.querySelector('.about-row > span') &&
     Array.from(doc.querySelectorAll(".about-row > span"))
          .some((s) => s.textContent.trim() === "界面主题"),
     "配置页新增「界面主题」标签行");

  console.log("\n[B] 内置命令 title：展示命令原文（真实 app.js 渲染）");
  const SINGLE = { id: "bi.single", name: "测试内置单条", labels: ["通用"], section: "测试",
                   clickCount: 0, builtin: true,
                   commands: [{ command: "adb shell date", delay: 0 }] };
  const MULTI = { id: "bi.multi", name: "测试内置多条", labels: ["通用"], section: "测试",
                  clickCount: 0, builtin: true,
                  commands: [{ command: "adb shell input keyevent 26", delay: 0 },
                             { command: "adb shell input swipe 300 1000 300 300", delay: 100 }] };
  const USER = { id: "u1", name: "我的命令", labels: ["通用"], section: "自定义",
                 clickCount: 0, builtin: false,
                 commands: [{ command: "git status", delay: 0 }] };
  const { w, d } = await boot([SINGLE, MULTI, USER]);
  const chipById = (id) => Array.from(d.querySelectorAll(".cmd-chip"))
                                .find((c) => c.dataset.cmdId === id);

  const c1 = chipById("bi.single");
  ok(!!c1, "内置单条命令渲染为 chip");
  ok(!!c1 && c1.title.includes("命令：") && c1.title.includes("adb shell date"),
     "单条内置命令 title 含命令原文");
  ok(!!c1 && c1.title.includes("程序内置默认"), "原有「程序内置默认」说明仍在");

  const c2 = chipById("bi.multi");
  ok(!!c2 && c2.title.includes("1. adb shell input keyevent 26")
          && c2.title.includes("2. adb shell input swipe"),
     "多条内置命令按执行顺序编号展示");

  const c3 = chipById("u1");
  ok(!!c3 && !c3.title.includes("命令："), "用户自定义命令 title 保持原样");

  console.log("\n[C] 移动后主题切换仍生效");
  const lightBtn = d.querySelector('.theme-switch .theme-opt[data-theme-mode="light"]');
  ok(!!lightBtn, "配置页内能取到浅色按钮");
  if (lightBtn) {
    lightBtn.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
    await waitFor(() => d.documentElement.getAttribute("data-theme") === "light",
                  2000, "点击浅色后套用主题");
    ok(d.documentElement.getAttribute("data-theme") === "light",
       "点击浅色按钮后真正切换主题（绑定未因移位失效）");
  }

  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
