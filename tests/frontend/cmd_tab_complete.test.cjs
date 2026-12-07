/* jsdom 前端测试：指令台 Tab 补全扩展到本地路径 + prompt 完整路径显示。

   锁定四件事（用户实测反馈）：
   1) 第一词按 Tab 补命令名（含新加的 cd），候选条显示；
   2) cd 后的路径 token 按 Tab 调后端 cmd_complete，回写候选 + 候选条高亮；
   3) 连续 Tab 循环候选（同一前缀不重复打后端）；无候选不卡死；
   4) 首屏 cmd_cwd / console prompt 事件回填 prompt 文本与 title（完整路径）。
*/
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

process.on("unhandledRejection", () => {});
let pass = 0, fail = 0;
function ok(c, n) {
  if (c) { pass++; console.log("  ✓ " + n); }
  else { fail++; console.log("  ✗ " + n); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 3000, label = "") {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    let v = false;
    try { v = !!fn(); } catch (e) { v = false; }
    if (v) return true;
    await sleep(20);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

/** 假后端：cmd_complete 按 opts.completions 返回；cmd_cwd 返回 opts.cwd。 */
function mkEnv(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const calls = [];
  const batches = [
    [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [],
      settings: {} } }],
  ];
  if (opts.extraEvents && opts.extraEvents.length) batches.push(opts.extraEvents);
  const impl = {
    boot: () => Promise.resolve({ ok: true }),
    take_events: () => Promise.resolve(batches.shift() || []),
    default_save_dir: () => Promise.resolve({ dir: "" }),
    cmd_cwd: () => Promise.resolve({ ok: true, cwd: opts.cwd || "D:\\Data\\E_Tool" }),
    cmd_complete: (text, cursor, ws) => {
      calls.push({ fn: "cmd_complete", args: [text, cursor, ws] });
      const r = opts.completions || { is_path: true, items: [], start: 3 };
      return Promise.resolve(Object.assign({ ok: true, ws: ws || "w1" }, r));
    },
  };
  window.pywebview = { api: new Proxy(impl, {
    get(t, k) {
      if (k === "then") return undefined;
      if (k in t) return t[k];
      return function (...args) { calls.push({ fn: k, args }); return Promise.resolve({ ok: true }); };
    },
  }) };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window, doc: window.document, calls };
}

function tabKey(w, input) {
  input.dispatchEvent(new w.KeyboardEvent("keydown", {
    key: "Tab", bubbles: true, cancelable: true,
  }));
}
function typeInto(w, input, value) {
  input.value = value;
  try { input.setSelectionRange(value.length, value.length); } catch (e) { /* noop */ }
  input.dispatchEvent(new w.Event("input", { bubbles: true }));
}

(async () => {
  const watchdog = setTimeout(() => {
    console.error("测试超时"); process.exit(1);
  }, 60000);

  console.log("\n[1] 第一词命令名补全：cd 在候选里，候选条显示");
  {
    const { window, doc, calls } = mkEnv();
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd");
    tabKey(window, input);
    await sleep(30);
    const sug = doc.getElementById("cmd-suggest");
    ok(!sug.hidden, "候选条显示（命令名补全）");
    ok(sug.querySelectorAll(".cmd-suggest-item").length > 0, "候选条里有候选");
    const names = [...sug.querySelectorAll(".cmd-suggest-item")].map((n) => n.textContent);
    ok(names.some((n) => n.indexOf("cd") === 0), "候选包含 cd 开头的命令名");
    ok(calls.filter((c) => c.fn === "cmd_complete").length === 0,
      "命令名补全不打后端（纯本地）");
  }

  console.log("\n[2] 路径补全：cd D:\\Te 按 Tab 调后端 + 回写候选");
  {
    const { window, doc, calls } = mkEnv({
      completions: { is_path: true, items: ["Test/", "Temp/", "test.log"], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd D:\\Te");
    tabKey(window, input);
    ok(await waitFor(() => calls.some((c) => c.fn === "cmd_complete"), 2000, "cmd_complete 调用"),
      "路径补全调用了后端 cmd_complete");
    const cc = calls.find((c) => c.fn === "cmd_complete");
    ok(cc.args[0] === "cd D:\\Te", "传了输入框全文");
    ok(cc.args[1] === "cd D:\\Te".length, "传了光标位置");
    ok(cc.args[2] === "w1", "传了工作区 id");
    await sleep(30);
    ok(input.value === "cd Test/", "回写第一个候选（实际：" + input.value + "）");
    const sug = doc.getElementById("cmd-suggest");
    ok(!sug.hidden && sug.querySelectorAll(".cmd-suggest-item").length === 3,
      "候选条显示 3 个路径候选");
    ok(sug.querySelector(".cmd-suggest-item.active").textContent === "Test/",
      "第一个候选高亮");
  }

  console.log("\n[3] 连续 Tab 循环候选，不重复打后端");
  {
    const { window, doc, calls } = mkEnv({
      completions: { is_path: true, items: ["Test/", "Temp/"], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd D:\\Te");
    tabKey(window, input);
    await sleep(30);
    ok(input.value === "cd Test/", "第一下 Tab 补 Test/");
    tabKey(window, input);
    await sleep(30);
    ok(input.value === "cd Temp/", "第二下 Tab 循环到 Temp/（实际：" + input.value + "）");
    ok(calls.filter((c) => c.fn === "cmd_complete").length === 1,
      "循环候选不再打后端");
    const sug = doc.getElementById("cmd-suggest");
    ok(sug.querySelector(".cmd-suggest-item.active").textContent === "Temp/",
      "高亮跟着切到 Temp/");
  }

  console.log("\n[4] 无候选：不打乱输入，不卡死");
  {
    const { window, doc, calls } = mkEnv({
      completions: { is_path: false, items: [], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd Zzz");
    tabKey(window, input);
    await sleep(40);
    ok(input.value === "cd Zzz", "无候选时输入内容不变");
    ok(doc.getElementById("cmd-suggest").hidden, "候选条收起");
  }

  console.log("\n[5] prompt 完整路径：cmd_cwd 回填文本与 title");
  {
    const { window, doc } = mkEnv({ cwd: "D:\\VeryLongPath\\Project\\SubDir" });
    const prompt = doc.getElementById("cmd-prompt");
    await waitFor(() => prompt.title === "D:\\VeryLongPath\\Project\\SubDir", 3000, "cwd 回填");
    ok(prompt.title === "D:\\VeryLongPath\\Project\\SubDir", "title 是完整路径");
    ok(prompt.textContent === "PS D:\\VeryLongPath\\Project\\SubDir>", "文本是带 PS 前缀的完整路径");
  }

  console.log("\n[6] console prompt 事件回填 title（实时 cd 后路径变化）");
  {
    const { window, doc } = mkEnv({
      extraEvents: [{ kind: "console", payload: { kind: "prompt", cwd: "D:\\NewDir\\Sub" } }],
    });
    const prompt = doc.getElementById("cmd-prompt");
    await waitFor(() => prompt.title === "D:\\NewDir\\Sub", 3000, "prompt 事件");
    ok(prompt.title === "D:\\NewDir\\Sub", "prompt 事件回填完整路径到 title");
    ok(prompt.textContent === "PS D:\\NewDir\\Sub>", "prompt 事件回填文本");
  }

  console.log("\n[7] 候选文本用 textContent（XSS 安全）");
  {
    const { window, doc } = mkEnv({
      completions: { is_path: true, items: ["<img src=x>", "ok/"], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd <");
    tabKey(window, input);
    await sleep(30);
    const sug = doc.getElementById("cmd-suggest");
    ok(sug.querySelector("img") === null, "候选里的 HTML 被当文本，未注入元素");
    ok(sug.querySelector(".cmd-suggest-item").textContent === "<img src=x>",
      "候选原文完整显示");
  }

  console.log("\n[8] Esc 收起候选条");
  {
    const { window, doc } = mkEnv({
      completions: { is_path: true, items: ["Test/"], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd D:\\Te");
    tabKey(window, input);
    await sleep(30);
    ok(!doc.getElementById("cmd-suggest").hidden, "候选条先显示");
    input.dispatchEvent(new window.KeyboardEvent("keydown", {
      key: "Escape", bubbles: true, cancelable: true,
    }));
    ok(doc.getElementById("cmd-suggest").hidden, "Esc 后候选条收起");
    ok(input.value === "", "Esc 清空输入");
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error(e); process.exit(1);
});
