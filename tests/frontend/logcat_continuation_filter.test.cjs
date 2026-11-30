/* jsdom 前端行为测试：Logcat 过滤时多行日志续行 / 空行的处理

   背景（实报 bug）：按关键字（如 sendB）过滤时，下方仍出现一大堆无关项与
   空行，真正的匹配行被淹没。根因：后端把多行日志的续行（无 threadtime 前缀，
   如 JSON 折行 / 堆栈片段 / 空行）作为 {"raw": ...} 传来，前端旧逻辑
   `if (!ln.level) return true` 无条件放行，导致所有续行绕过过滤。

   正确行为（本测试锁定）：
     * 续行跟随它前面最近一条 threadtime 主行的过滤结果：主行命中 → 续行一起
       显示（保持多行日志完整）；主行被过滤 → 续行一并隐藏；
     * 过滤视图里的纯空行一律隐藏（无信息，纯噪音）；
     * adb banner（"--------- beginning of xxx"）始终透传；
     * 无过滤词时所有行照常显示（续行 / 空行都不丢）；
     * 跨批次增量渲染：续行在主行的后续批次到达时，仍按主行结果判定。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

process.on("unhandledRejection", () => {});
let pass = 0, fail = 0;
function ok(cond, name, extra) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name + (extra ? "（" + extra + "）" : "")); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 5000, label = "") {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    let v = false;
    try { v = !!fn(); } catch (e) { v = false; }
    if (v) return true;
    await sleep(30);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}
const dev = (s) => ({ serial: s, model: "P", state: "device", ok: true, checked: true });
function line(level, tag, msg, pid, tid) {
  return { raw: `11-30 09:37:32.497  ${pid}  ${tid} ${level} ${tag}: ${msg}`,
           level, tag, msg, pid: String(pid), tid: String(tid), exc: false };
}
function cont(text) { return { raw: text }; }   // 续行：无 level

function mkEnv(stack) {
  const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
  const { window } = dom;
  let round = 0;
  window.pywebview = { api: new Proxy({}, { get(t, k) {
    if (k === "then") return undefined;
    return function () {
      if (k === "boot") return Promise.resolve({ ok: true });
      if (k === "take_events") { const b = stack[round] || []; round++; return Promise.resolve(b); }
      return Promise.resolve({ ok: true });
    };
  } }) };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window, doc: window.document };
}
async function bootWith(lines) {
  const env = mkEnv([
    [{ kind: "booted", payload: { version: "v", warnings: [], commands: [] } },
     { kind: "devices", payload: { items: [dev("A1")] } }],
    [{ kind: "logcat", payload: { serial: "A1", status: "append", lines, total: lines.length, exc: 0 } }],
  ]);
  await waitFor(() => env.doc.getElementById("lc-counter").textContent.indexOf("行数: " + lines.length) === 0, 8000, "缓冲就绪");
  return env;
}
function viewRows(doc) {
  return Array.from(doc.querySelectorAll("#lc-view .lc-line")).map((e) => e.textContent);
}
async function applyFilter(env, kw) {
  const f = env.doc.getElementById("lc-filter");
  f.value = kw;
  f.dispatchEvent(new env.window.Event("input", { bubbles: true }));
  await sleep(500);
}

(async () => {
  console.log("\n[1] 过滤 sendB：空行/无关续行全部隐藏，只剩匹配行");
  {
    const lines = [
      line("I", "Tag", "UMAC success:", 1, 1),
      cont(""), cont(""), cont(""),
      line("I", "Tag", "return Instance 1", 2, 2),
      line("I", "Tag", "sendBurryData: eventId=x", 3, 3),
      cont(""), cont(""),
      line("I", "Tag", "sendPageClick: eventId=y", 4, 4),
    ];
    const env = await bootWith(lines);
    await applyFilter(env, "sendB");
    const rows = viewRows(env.doc);
    ok(rows.length === 1, "过滤后只剩 1 行（实际 " + rows.length + " 行）", rows.join("|"));
    ok(rows[0] && rows[0].includes("sendBurryData"), "剩下的是真正含 sendB 的行");
    ok(!rows.some((r) => r === ""), "无空行");
    ok(env.doc.getElementById("lc-counter").textContent.includes("命中: 1"), "命中计数正确");
  }

  console.log("\n[2] 续行跟随主行：命中行的 JSON 折行一起显示，无关行的续行隐藏");
  {
    const lines = [
      { raw: "--------- beginning of main" },
      line("I", "Tag", "sendBurryData start", 1, 1),
      cont('{"data": "chunk1"'),
      cont('"data": "chunk2"}'),
      line("I", "Tag", "UMAC success", 2, 2),      // 不含 sendB
      cont("noise continuation"),                  // 应隐藏
      line("I", "Tag", "sendBurryData end", 3, 3),
    ];
    const env = await bootWith(lines);
    await applyFilter(env, "sendB");
    const rows = viewRows(env.doc);
    ok(rows.some((r) => r.includes("beginning of main")), "banner 始终保留");
    ok(rows.some((r) => r.includes("chunk1")) && rows.some((r) => r.includes("chunk2")),
       "命中行的续行（JSON 折行）一起显示，保持日志完整");
    ok(!rows.some((r) => r.includes("noise continuation")), "无关行的续行被隐藏");
    ok(!rows.some((r) => r.includes("UMAC")), "无关主行被隐藏");
  }

  console.log("\n[3] 无过滤词：续行与空行照常显示，不丢失日志");
  {
    const lines = [
      line("I", "Tag", "hello", 1, 1),
      cont('{"k": "v"}'),
      cont(""),
      line("I", "Tag", "world", 2, 2),
    ];
    const env = await bootWith(lines);
    const rows = viewRows(env.doc);
    ok(rows.length === 4, "无过滤时 4 行全显示（实际 " + rows.length + "）");
    ok(rows.some((r) => r.includes('{"k": "v"}')), "续行保留");
  }

  console.log("\n[4] 主行命中状态延续到后续批次（增量渲染跨批）");
  {
    // 第一批：命中主行；第二批：它的续行 + 一个无关主行及其续行
    const batch1 = [line("I", "Tag", "sendBurryData start", 1, 1)];
    const batch2 = [cont('{"still": "my chunk"'),
                    line("I", "Tag", "UMAC other", 2, 2), cont("orphan noise")];
    const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
    const { window } = dom;
    let round = 0;
    window.pywebview = { api: new Proxy({}, { get(t, k) {
      if (k === "then") return undefined;
      return function () {
        if (k === "boot") return Promise.resolve({ ok: true });
        if (k === "take_events") {
          let b = [];
          if (round === 0) b = [{ kind: "booted", payload: { version: "v", warnings: [], commands: [] } },
                                { kind: "devices", payload: { items: [dev("A1")] } }];
          else if (round === 1) b = [{ kind: "logcat", payload: { serial: "A1", status: "append", lines: batch1, total: 1, exc: 0 } }];
          else if (round === 2) b = [{ kind: "logcat", payload: { serial: "A1", status: "append", lines: batch2, total: 4, exc: 0 } }];
          round++; return Promise.resolve(b);
        }
        return Promise.resolve({ ok: true });
      };
    } }) };
    Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
    window.eval(js);
    const doc = window.document;
    await waitFor(() => doc.getElementById("lc-counter").textContent.indexOf("行数: 1") === 0, 8000, "第一批");
    const f = doc.getElementById("lc-filter");
    f.value = "sendB"; f.dispatchEvent(new window.Event("input", { bubbles: true }));
    await sleep(400);
    // 第二批到达后，分帧渲染
    await waitFor(() => doc.getElementById("lc-counter").textContent.indexOf("行数: 4") === 0, 8000, "第二批");
    await sleep(400);
    const rows = viewRows(doc);
    ok(rows.some((r) => r.includes("still")), "命中主行的续行在后续批次仍显示");
    ok(!rows.some((r) => r.includes("orphan")), "无主行的孤立续行被隐藏");
  }

  console.log("\n结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
