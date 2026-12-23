/* jsdom 前端测试：指令台 Tab 补全（直接回填，无候选条）+ prompt 完整路径显示。

   锁定四件事（用户实测反馈）：
   1) 第一词按 Tab 补命令名（含新加的 cd），直接回填；空输入按 Tab 也直接回填，
      不再弹出候选条（连候选条 DOM 都已移除）；
   2) cd 后的路径 token 按 Tab 调后端 cmd_complete，直接回写候选；
   3) 连续 Tab 循环候选（同一前缀不重复打后端）；无候选不卡死；
   4) 首屏 cmd_cwd / console prompt 事件回填 prompt 文本与 title（完整路径）。
*/
const fs = require("fs");
const path = require("path");
const { JSDOM, VirtualConsole } = require("jsdom");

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
  // 收集 jsdom 内部未捕获异常（事件监听器里抛的错不会冒泡到 dispatchEvent 调用方，
  // 只会进 virtualConsole 的 jsdomError —— 不收集的话测试会误判「没抛错」）。
  const jsdomErrors = [];
  const vc = new VirtualConsole();
  vc.forwardTo(console);
  vc.on("jsdomError", (e) => jsdomErrors.push(String((e && e.message) || e)));
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
    virtualConsole: vc,
  });
  const { window } = dom;
  const calls = [];
  const batches = [
    [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [],
      settings: opts.settings || {} } }],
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
  return { window, doc: window.document, calls, jsdomErrors };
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

  console.log("\n[1] 第一词命令名补全：直接回填，候选条 DOM 已移除");
  {
    const { window, doc, calls } = mkEnv();
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "c");
    tabKey(window, input);
    await sleep(30);
    ok(doc.getElementById("cmd-suggest") === null, "候选条元素已从界面移除");
    ok(input.value === "cd", "Tab 直接回填第一个命令名（实际：" + input.value + "）");
    ok(calls.filter((c) => c.fn === "cmd_complete").length === 0,
      "命令名补全不打后端（纯本地）");
  }

  console.log("\n[1b] 空输入按 Tab：直接回填一条命令，不再弹一堆待选项");
  {
    const { window, doc, calls } = mkEnv();
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "");
    tabKey(window, input);
    await sleep(30);
    ok(doc.getElementById("cmd-suggest") === null, "没有候选条可弹");
    ok(input.value.length > 0, "输入框被直接回填（实际：" + JSON.stringify(input.value) + "）");
    ok(!/\s/.test(input.value), "回填的是单个命令名，不是整串候选");
    ok(doc.querySelectorAll("#cmd-input, .cmd-suggest-item").length === 1,
      "界面里只有一个输入框，没有插入任何候选节点");
    ok(calls.filter((c) => c.fn === "cmd_complete").length === 0,
      "空输入补全同样不打后端");
  }

  console.log("\n[2] 路径补全：cd D:\\Te 按 Tab 调后端 + 回写候选");
  {
    const { window, doc, calls } = mkEnv({
      completions: { is_path: true, items: ["D:\\Test/", "D:\\Temp/", "D:\\test.log"], start: 3 },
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
    ok(input.value === "cd D:\\Test/", "回写第一个候选且保留目录前缀（实际：" + input.value + "）");
    ok(doc.getElementById("cmd-suggest") === null, "路径补全同样没有候选条");
  }

  console.log("\n[3] 连续 Tab 循环候选，不重复打后端");
  {
    const { window, doc, calls } = mkEnv({
      completions: { is_path: true, items: ["D:\\Test/", "D:\\Temp/"], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd D:\\Te");
    tabKey(window, input);
    await sleep(30);
    ok(input.value === "cd D:\\Test/", "第一下 Tab 补 D:\\Test/");
    tabKey(window, input);
    await sleep(30);
    ok(input.value === "cd D:\\Temp/", "第二下 Tab 循环到 D:\\Temp/（实际：" + input.value + "）");
    ok(calls.filter((c) => c.fn === "cmd_complete").length === 1,
      "循环候选不再打后端");
    ok(doc.getElementById("cmd-suggest") === null, "循环候选时也没有候选条");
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
    ok(doc.getElementById("cmd-suggest") === null, "无候选也不会有候选条");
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

  console.log("\n[7] 候选内容只进输入框 value，不产生任何 HTML 节点");
  {
    const { window, doc } = mkEnv({
      completions: { is_path: true, items: ["<img src=x>", "ok/"], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd <");
    tabKey(window, input);
    await sleep(30);
    ok(doc.querySelector(".cmd-input-wrap img") === null, "没有注入任何 HTML 元素");
    ok(doc.getElementById("cmd-suggest") === null, "没有候选条容器可注入");
    ok(input.value === "cd <img src=x>", "直接回填候选（实际：" + input.value + "）");
  }

  console.log("\n[8] Esc 清空输入（无候选条需要收起）");
  {
    const { window, doc } = mkEnv({
      completions: { is_path: true, items: ["D:\\Test/"], start: 3 },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot");
    typeInto(window, input, "cd D:\\Te");
    tabKey(window, input);
    await sleep(30);
    ok(input.value === "cd D:\\Test/", "先补全出内容");
    input.dispatchEvent(new window.KeyboardEvent("keydown", {
      key: "Escape", bubbles: true, cancelable: true,
    }));
    ok(input.value === "", "Esc 清空输入");
  }

  console.log("\n[9] 畸形 cmd_history（含非字符串元素）不致 Tab 补全抛错");
  {
    const { window, doc, jsdomErrors } = mkEnv({
      settings: { cmd_history: JSON.stringify([123, null, "adb devices", { a: 1 }, "adb shell ls"]) },
    });
    const input = doc.getElementById("cmd-input");
    await waitFor(() => doc.getElementById("cmd-prompt").title !== "当前工作目录", 3000, "boot-hist");
    typeInto(window, input, "a");
    tabKey(window, input);
    await sleep(30);
    ok(jsdomErrors.length === 0,
      "畸形 cmd_history 下按 Tab 无未捕获异常" + (jsdomErrors.length ? "（实际：" + jsdomErrors[0] + "）" : ""));
    ok(input.value === "adb",
      "Tab 仍能正常补全出命令名（实际：" + JSON.stringify(input.value) + "）");
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error(e); process.exit(1);
});
