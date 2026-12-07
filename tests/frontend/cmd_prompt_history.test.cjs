/* jsdom / 源码级前端回归测试：命令区路径宽度 + 历史翻阅方向
 *
 * 用户反馈两点：
 *   ① 命令输入区的路径（cmd-prompt）太窄，长路径被截断，希望默认能占
 *      到输入区块约 50% 宽度；
 *   ② 按 ↑ 翻不出历史命令，必须按 ↓ 才行——与常规 shell 习惯相反。
 *
 * 根因：
 *   ① .cmd-prompt 写死 max-width:300px，与区块宽度无关；
 *   ② 按键映射 `ArrowUp ? -1 : +1` 传的 dir 是 _histIdx 增量，而
 *      _histIdx=-1 是草稿位、-2 会被钳回 -1，故 ↑ 恒回草稿、↓ 才取
 *      到最新一条。
 *
 * 本文件锁定：
 *   [1] CSS：.cmd-prompt max-width 为 50%（相对 .cmd-input-wrap），不再是 300px；
 *   [2] JS：按键映射为 ArrowUp ? +1 : -1；
 *   [3] 真实行为：从 app.js 提取 _cmdHistoryNav 函数体直接执行，验证
 *       ↑ 从草稿翻出最新 → 更早、↓ 逐条回新 → 越过最新恢复草稿。
 */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name); }
}

(async () => {
  console.log("[1] CSS：路径 prompt 宽度上限为区块 50%");
  const pm = css.match(/\.cmd-prompt\s*\{([\s\S]*?)\}/);
  ok(!!pm, "存在 .cmd-prompt 规则");
  ok(!!pm && /max-width:\s*50%/.test(pm[1]),
     ".cmd-prompt max-width: 50%（相对输入框整行，长路径可占半行）");
  ok(!!pm && !/max-width:\s*300px/.test(pm[1]),
     "不再写死 max-width: 300px");

  console.log("\n[2] JS：按键映射方向");
  ok(/ArrowUp"\s*\?\s*\+1\s*:\s*-1/.test(js),
     "ArrowUp 传 dir=+1（往更早翻）、ArrowDown 传 dir=-1（往更新翻回草稿）");

  console.log("\n[3] 真实逻辑：从 app.js 提取 _cmdHistoryNav 函数体模拟按键序列");
  const fnMatch = js.match(/function _cmdHistoryNav\(ws, dir\) \{([\s\S]*?)\n  \}/);
  ok(!!fnMatch, "从源码提取到 _cmdHistoryNav 函数体（测的是真代码，不是副本）");
  if (fnMatch) {
    // 注入 cmdHistory 与 _loadCmdHistory，其余全用真实函数体逻辑
    const nav = new Function("ws", "dir", "cmdHistory", "_loadCmdHistory", fnMatch[1]);
    const hist = ["cmd-old", "cmd-mid", "cmd-new"]; // 末尾为最新一条
    const noop = () => {};
    const ws = {
      inputEl: { value: "用户草稿" },
      _histIdx: -1, _histDraft: "",
      inputClearEl: null,
    };

    nav(ws, +1, hist, noop);           // ↑
    ok(ws.inputEl.value === "cmd-new", "按 ↑ 翻出最新一条（此前错误实现会停在草稿）");
    nav(ws, +1, hist, noop);           // ↑
    ok(ws.inputEl.value === "cmd-mid", "再按 ↑ 翻出更早一条");
    nav(ws, +1, hist, noop);           // ↑
    ok(ws.inputEl.value === "cmd-old", "第三次 ↑ 翻到最早一条");
    nav(ws, +1, hist, noop);           // ↑（越界）
    ok(ws.inputEl.value === "cmd-old", "继续 ↑ 停在最早一条，不越界");

    nav(ws, -1, hist, noop);           // ↓
    ok(ws.inputEl.value === "cmd-mid", "按 ↓ 回到较新一条");
    nav(ws, -1, hist, noop);           // ↓
    ok(ws.inputEl.value === "cmd-new", "再按 ↓ 回到最新一条");
    nav(ws, -1, hist, noop);           // ↓（越过最新）
    ok(ws.inputEl.value === "用户草稿", "↓ 越过最新一条后恢复编辑中的草稿");
  }

  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
