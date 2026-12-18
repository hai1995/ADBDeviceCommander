/* jsdom 前端行为测试：状态信息抽离到顶栏跑马灯 + 点击弹窗看全量
   背景：原先底部常驻的 .status-bar 已撤除，顶部独立的「已就绪」胶囊也已撤除；
   核心运行信息收进顶栏右侧窄条，固定单行显示最近一条日志（非跑马灯，超长省略号），
   点击展开完整历史弹窗，#status 住在弹窗里。
   覆盖：结构改法（无 pill / 无复制轨道）、状态行仍只有一个 DOM、最新一条同步与语义色、
        弹窗开关三路径、清空后回到空态、无滚动动画且宽度收窄。 */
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
function mkEnv(batches) {
  const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
  const { window } = dom;
  let round = 0;
  window.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function () {
          if (k === "boot") return Promise.resolve({ version: "v-test", warnings: [], commands: [], adb: "adb" });
          if (k === "take_events") { const b = batches[round] || []; round++; return Promise.resolve(b); }
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return window;
}
const statusLines = (doc) => Array.from(doc.querySelectorAll("#status .line")).map((d) => d.textContent);
const tickerText = (doc) => doc.getElementById("ticker-seq-a").textContent;
function click(el) {
  const w = el.ownerDocument.defaultView;
  el.dispatchEvent(new w.Event("click", { bubbles: true }));
}
function pressKey(win, key) {
  win.document.dispatchEvent(new win.KeyboardEvent("keydown", { key, bubbles: true }));
}
const modalOpen = (doc) => !doc.getElementById("status-modal").classList.contains("hidden");

(async () => {
  console.log("\n[1] 结构：底部状态栏与顶部「已就绪」胶囊已撤除，日志条与状态弹窗就位");
  ok(!/class="status-bar"/.test(html), "HTML 中已无 .status-bar 常驻栏");
  ok(!/id="pill"/.test(html), "顶部不再有独立「连接中… / 已就绪」状态胶囊（#pill）");
  ok(!/ticker-seq-b|ticker-track/.test(html), "日志条不再有跑马灯复制轨道");
  ok(/id="status-ticker"/.test(html), "顶栏存在 #status-ticker 日志条按钮");
  ok(/id="status-modal"/.test(html), "存在 #status-modal 状态弹窗");
  ok(/id="btn-copy-status"/.test(html) && /id="btn-clear-status"/.test(html),
     "弹窗内保留「复制 / 清空」按钮");
  // #status 必须住在弹窗内：全局只此一份 DOM，关闭时随弹窗一起隐藏
  ok(/id="status-modal"[\s\S]*?id="status"/.test(html), "#status 位于状态弹窗内部");

  console.log("\n[2] 状态行仍写入 #status，跑马灯同步显示最近状态");
  {
    const window = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
       { kind: "tool", payload: { type: "info", text: "刷新完成：3 台设备" } },
       { kind: "tool", payload: { type: "ok", text: "已保存截图 A1.png" } }],
    ]);
    const doc = window.document;
    ok(await waitFor(() => statusLines(doc).length >= 2, 4000, "状态行就绪"), "状态行写入 #status");
    // 状态行现在带 [HH:MM:SS] 时间戳前缀，用子串匹配原文
    ok(statusLines(doc).some((s) => s.indexOf("已保存截图 A1.png") >= 0), "#status 含最新一条状态文本");
    ok(await waitFor(() => tickerText(doc).indexOf("已保存截图 A1.png") >= 0, 4000, "日志条刷新"),
       "固定显示最近一条状态");
    const lines = statusLines(doc);
    ok(tickerText(doc) === lines[lines.length - 1],
       "文本就是最新一条状态行原文（含时间戳，不再拼接多条）");
    ok(tickerText(doc).indexOf("刷新完成") < 0, "旧一条不再出现在顶栏（只显示最近一条）");
    ok(doc.getElementById("ticker-count").textContent === "2", "计数显示已积累的行数");
    ok(/ok/.test(doc.getElementById("ticker-led").className),
       "状态灯跟随最近一条的语义色（此处为 ok）");
    ok(!doc.getElementById("ticker-seq-b") && !doc.getElementById("ticker-track"),
       "DOM 中无第二轨道 / 轨道容器");
    ok(!doc.getElementById("status-ticker").classList.contains("rolling"),
       "状态条没有 rolling 跑马灯类");
  }

  console.log("\n[3] 点击跑马灯打开弹窗，×/ESC/点背景都能关");
  {
    const window = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
       { kind: "tool", payload: { type: "warn", text: "已跳过 root 切换" } }],
    ]);
    const doc = window.document;
    await waitFor(() => statusLines(doc).length > 0, 4000, "状态行就绪");
    ok(modalOpen(doc) === false, "初始为关闭状态");
    click(doc.getElementById("status-ticker"));
    ok(modalOpen(doc), "点击跑马灯 → 弹窗打开");
    ok(statusLines(doc).some((s) => s.indexOf("已跳过 root 切换") >= 0), "弹窗复用同一份 #status（含全部历史）");

    click(doc.getElementById("status-modal-close"));
    ok(modalOpen(doc) === false, "点 × → 关闭");

    click(doc.getElementById("status-ticker"));
    pressKey(window, "Escape");
    ok(modalOpen(doc) === false, "ESC → 关闭");

    click(doc.getElementById("status-ticker"));
    const modal = doc.getElementById("status-modal");
    click(modal);   // 点背景（事件 target 就是 .modal 本身）
    ok(modalOpen(doc) === false, "点背景 → 关闭");
  }

  console.log("\n[4] 清空：DOM 与跑马灯一起回到空态");
  {
    // 分两轮投递：第一轮先落一条（跑马灯该显示出来），第二轮再 clear。
    // 若与 clear 同批到达，那条状态压根没渲染过就被清掉，跑马灯自然一直是空态。
    const window = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
       { kind: "tool", payload: { type: "info", text: "第一条" } }],
      [{ kind: "tool", payload: { type: "clear" } }],
    ]);
    const doc = window.document;
    ok(await waitFor(() => tickerText(doc).indexOf("第一条") >= 0, 4000, "先出现一条"),
       "先出现一条状态");
    ok(await waitFor(() => doc.getElementById("ticker-count").textContent === "0", 4000, "清空生效"),
       "clear 事件后计数归零");
    ok(statusLines(doc).length === 0, "#status 已清空");
    ok(tickerText(doc).indexOf("暂无状态") >= 0, "跑马灯回到空态提示");
    ok(!/ok|warn|err/.test(doc.getElementById("ticker-led").className),
       "空态时状态灯不带语义色");
  }

  console.log("\n[5] 固定单行 + 宽度收窄：无跑马灯动画，超长走 CSS 省略号");
  {
    ok(!/ticker-scroll|\.ticker\.rolling|ticker-track/.test(css),
       "CSS 不再含跑马灯滚动动画 / 轨道规则");
    ok(/\.ticker-line\s*\{[^}]*overflow:\s*hidden;[^}]*text-overflow:\s*ellipsis;[^}]*white-space:\s*nowrap;/.test(css),
       "日志条固定单行，超长用省略号裁切");
    const m = css.match(/\.ticker\s*\{[^}]*width:\s*clamp\((\d+)px,\s*([\d.]+)vw,\s*(\d+)px\)/);
    ok(!!m && Number(m[1]) < 180 && Number(m[3]) <= 260,
       "日志条宽度收窄（当前 " + (m && m[0].slice(m[0].indexOf("width:"))) + "），为左侧 tab 让出空间");
    ok(!/\.pill\s*\{/.test(css), "CSS 中不再保留顶部胶囊 .pill 样式");
  }

  console.log("\n结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})();