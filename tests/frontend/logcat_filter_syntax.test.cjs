/* jsdom 前端行为测试：Logcat 过滤表达式语法（与后端 core/logcat.py 同一套语义）

   覆盖：
     * tag: / msg: / pid:（精确）/ tid: / level:（多字母）
     * - 前缀排除，与包含条件混合
     * 无前缀 = 整行原文搜索（兼容旧行为）
     * pkg: 通过后端 logcat_pidof 解析成 pid 集合后匹配
     * 「按包」下拉：选中包 → 写入过滤表达式
     * 右键菜单提供「按 Tag 过滤 / 排除此 Tag / 按 PID 过滤 / 排除此 PID」

   这套用例的意义：前端必须与后端判得一样。两边规则一旦漂移，用户会看到
   「实时刷新时少了几行」这种最难排查的现象——后端放行、前端又滤掉，
   或者反过来。 */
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
async function waitFor(fn, ms = 6000, label = "") {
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

const dev = (serial) => ({ serial, model: "Pixel", state: "device", ok: true, checked: true });

function line(level, tag, msg, pid, tid) {
  return {
    raw: `11-10 11:23:59.667  ${pid}  ${tid} ${level} ${tag}: ${msg}`,
    level, tag, msg, pid: String(pid), tid: String(tid), exc: false,
  };
}

function mkEnv(batches, apiExtra) {
  const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
  const { window } = dom;
  let round = 0;
  window.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function () {
          if (k === "boot") return Promise.resolve({ ok: true });
          if (k === "take_events") {
            const b = batches[round] || []; round++;
            return Promise.resolve(b);
          }
          if (apiExtra && apiExtra[k]) return apiExtra[k].apply(null, arguments);
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window };
}

async function bootWith(lines, apiExtra) {
  const { window } = mkEnv([
    [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
     { kind: "devices", payload: { items: [dev("A1")] } }],
    [{ kind: "logcat", payload: {
      serial: "A1", status: "append", lines: lines, total: lines.length, exc: 0 } }],
  ], apiExtra);
  const doc = window.document;
  // 必须等到 logcat 批次真正进缓冲（行数 = 预期总行数），不能只等 /行数:\s*\d+/
  // —— 初始「行数: 0」也会匹配，测试会抢在追加事件之前开始断言。
  await waitFor(
    () => doc.getElementById("lc-counter").textContent.indexOf("行数: " + lines.length) === 0,
    8000, "缓冲就绪");
  return { window, doc };
}

async function applyFilter(doc, kw) {
  const filter = doc.getElementById("lc-filter");
  filter.value = kw;
  filter.dispatchEvent(new doc.defaultView.Event("input", { bubbles: true }));
  // 输入防抖 250ms
  await sleep(450);
}

const counterOf = (doc) => doc.getElementById("lc-counter").textContent;
const hitCount = (doc) => {
  const m = /命中:\s*(\d+)/.exec(counterOf(doc));
  return m ? Number(m[1]) : null;
};

// 切到指定的主 tab（与用户点页签同一条路径：switchMainTab → prepareTab）。
// 分步加载后，「按包过滤」下拉这类 Logcat 页专属数据要切到该页才加载。
function switchTab(doc, key) {
  const btn = doc.querySelector('.tab-btn[data-tab="' + key + '"]');
  if (btn) btn.click();
}

(async () => {
  console.log("\n[1] tag: / -tag: 包含与排除");
  {
    const lines = [
      line("I", "AppTag", "hello", 100, 101),
      line("I", "NoiseTag", "spam", 100, 101),
      line("I", "OtherTag", "world", 100, 101),
    ];
    const { doc } = await bootWith(lines);
    await applyFilter(doc, "tag:AppTag");
    ok(hitCount(doc) === 1, "tag:AppTag 只命中 1 行", counterOf(doc));

    await applyFilter(doc, "-tag:NoiseTag");
    ok(hitCount(doc) === 2, "-tag:NoiseTag 排掉噪音后剩 2 行", counterOf(doc));

    await applyFilter(doc, "tag:AppTag -msg:hello");
    ok(hitCount(doc) === 0, "包含 + 排除同时生效（tag 命中但 msg 被排除）", counterOf(doc));
  }

  console.log("\n[2] pid: 精确匹配（不是子串）");
  {
    const lines = [
      line("I", "T", "a", 4170, 1),
      line("I", "T", "b", 41, 2),
    ];
    const { doc } = await bootWith(lines);
    await applyFilter(doc, "pid:4170");
    ok(hitCount(doc) === 1, "pid:4170 只命中 4170，不命中 41", counterOf(doc));
    await applyFilter(doc, "pid:41");
    ok(hitCount(doc) === 1, "pid:41 只命中 41", counterOf(doc));
    await applyFilter(doc, "-pid:41");
    ok(hitCount(doc) === 1, "-pid:41 只排掉 41", counterOf(doc));
  }

  console.log("\n[3] level: 多字母（回归：旧后端写成子串判断永不命中）");
  {
    const lines = [
      line("V", "T", "v", 1, 1),
      line("D", "T", "d", 1, 1),
      line("I", "T", "i", 1, 1),
      line("W", "T", "w", 1, 1),
      line("E", "T", "e", 1, 1),
    ];
    const { doc } = await bootWith(lines);
    await applyFilter(doc, "level:EW");
    ok(hitCount(doc) === 2, "level:EW 命中 W/E 两行", counterOf(doc));
  }

  console.log("\n[4] 无前缀 = 整行原文（进程名等非 tag/msg 字段也能搜到）");
  {
    const lines = [
      { raw: "11-10 11:23:59.667  100  101 I T: x com.demo.app:remote",
        level: "I", tag: "T", msg: "x", pid: "100", tid: "101", exc: false },
      line("I", "T", "nothing here", 200, 201),
    ];
    const { doc } = await bootWith(lines);
    await applyFilter(doc, "remote");
    ok(hitCount(doc) === 1, "无前缀在整行里搜，命中进程名里的 remote", counterOf(doc));
  }

  console.log("\n[5] pkg: 依赖后端解析的 pid 集合");
  {
    const lines = [
      line("I", "T", "main", 5417, 1),
      line("I", "T", "remote", 5518, 1),
      line("I", "T", "other", 9999, 1),
    ];
    const { doc } = await bootWith(lines, {
      logcat_pidof: () => Promise.resolve({ ok: true, pids: ["5417", "5518"] }),
    });
    await applyFilter(doc, "pkg:com.demo.app");
    await waitFor(() => hitCount(doc) === 2, 4000, "pkg 解析后命中 2");
    ok(hitCount(doc) === 2, "pkg:com.demo.app 命中该包的两个进程", counterOf(doc));
  }

  console.log("\n[6] 「按包」下拉：全量包（含系统应用）+ 选中包 → 独立维度过滤");
  {
    const lines = [line("I", "T", "main", 5417, 1)];
    let pkgArgs = null;
    const { window, doc } = await bootWith(lines, {
      logcat_packages: (...args) => {
        pkgArgs = args;
        return Promise.resolve({ ok: true, packages: [
          "android", "com.android.systemui", "com.demo.app", "com.other"
        ] });
      },
      logcat_pidof: () => Promise.resolve({ ok: true, pids: ["5417"] }),
    });
    // 分步加载：包列表是 Logcat 页专属数据，切到该页才拉设备包名列表。
    // boot 时设备已确定但没进过 Logcat 页，不会白打这次设备调用。
    switchTab(doc, "logcat");
    const items = () => Array.from(doc.querySelectorAll("#lc-pkg-list .pkg-item"));
    const filled = await waitFor(() => items().length >= 4, 4000, "包列表填充");
    ok(filled, "设备确定后包列表被填充（4 个包）", items().length + " 项");
    ok(pkgArgs && pkgArgs.length >= 2 && pkgArgs[1] === false,
       "取包列表时显式传 third_party_only=false：" + JSON.stringify(pkgArgs));
    const vals = items().map((o) => o.dataset.pkg);
    ok(vals.indexOf("android") >= 0 && vals.indexOf("com.android.systemui") >= 0,
       "系统应用出现在可搜索列表中：" + vals.join(","));

    // 点列表项选中（可搜索下拉的交互，替代旧 select 的 value+change）
    const target = items().find((o) => o.dataset.pkg === "com.demo.app");
    ok(!!target, "列表里有 com.demo.app 可点选");
    if (target) target.dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
    // 按包是独立维度：按钮高亮显示包名、关键词框不变，但过滤真的生效（命中 5417 那行）
    const applied = await waitFor(
      () => doc.getElementById("lc-pkg-label").textContent === "com.demo.app"
            && doc.getElementById("lc-pkg").classList.contains("is-set"),
      4000, "按包选中");
    ok(applied, "选中包后按钮显示包名并高亮（独立维度）");
    ok(doc.getElementById("lc-filter").value === "", "按包不写关键词框");
    await sleep(60);
    ok(doc.querySelectorAll("#lc-view .lc-line").length === 1,
       "按包过滤生效：5417 那行仍显示", counterOf(doc));
  }

  console.log("\n[7] 右键菜单：按 Tag / 排除 Tag / 按 PID / 排除 PID");
  {
    const lines = [line("I", "CrashTag", "boom", 5417, 5430)];
    const { window, doc } = await bootWith(lines);
    const view = doc.getElementById("lc-view");
    const lnEl = view.querySelector(".lc-line");
    ok(!!lnEl, "日志行已渲染");
    if (lnEl) {
      const ev = new window.MouseEvent("contextmenu", {
        bubbles: true, cancelable: true, clientX: 40, clientY: 40,
      });
      lnEl.dispatchEvent(ev);
      await sleep(120);
      const menuText = (doc.querySelector(".ctx-menu") || { textContent: "" }).textContent;
      ok(menuText.indexOf("按 Tag 过滤") >= 0, "菜单含「按 Tag 过滤」", menuText);
      ok(menuText.indexOf("排除此 Tag") >= 0, "菜单含「排除此 Tag」", menuText);
      ok(menuText.indexOf("按 PID 过滤") >= 0, "菜单含「按 PID 过滤」", menuText);
      ok(menuText.indexOf("排除此 PID") >= 0, "菜单含「排除此 PID」", menuText);
    }
  }

  console.log("\n[8] pkg: 缓存按设备隔离，切设备后重新解析");
  {
    // 回归：缓存曾经只按包名存，且切设备时只重绘不重解析 —— 两台设备的 pid
    // 互相不通用，切过去就一直是「命中 0 行」，界面看起来却一切正常。
    const batches = [
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
       { kind: "devices", payload: { items: [
         Object.assign(dev("A1"), { checked: true }),
         Object.assign(dev("B2"), { checked: false }),
       ] } }],
      [{ kind: "logcat", payload: {
        serial: "A1", status: "append", lines: [line("I", "T", "on-a", 5417, 1)],
        total: 1, exc: 0 } }],
      [{ kind: "logcat", payload: {
        serial: "B2", status: "append", lines: [line("I", "T", "on-b", 6000, 1)],
        total: 1, exc: 0 } }],
    ];
    const { window } = mkEnv(batches, {
      logcat_packages: () => Promise.resolve({ ok: true, packages: ["com.demo.app"] }),
      // 同一包在 A1 是 5417，在 B2 是 6000
      logcat_pidof: (serial) =>
        Promise.resolve({ ok: true, pids: serial === "A1" ? ["5417"] : ["6000"] }),
    });
    const doc = window.document;
    await waitFor(() => doc.getElementById("lc-counter").textContent.indexOf("行数: 1") === 0,
                  8000, "A1 缓冲就绪");
    await applyFilter(doc, "pkg:com.demo.app");
    await waitFor(() => hitCount(doc) === 1, 4000, "A1 上命中 1");
    ok(hitCount(doc) === 1, "A1 上 pkg: 解析到 5417，命中 1 行", counterOf(doc));

    // 切到 B2（取消 A1、勾选 B2），事件循环下一轮才会处理
    batches.push([{ kind: "devices", payload: { items: [
      Object.assign(dev("A1"), { checked: false }),
      Object.assign(dev("B2"), { checked: true }),
    ] } }]);
    const switched = await waitFor(
      () => doc.getElementById("lc-dev").textContent.indexOf("B2") >= 0, 4000, "切到 B2");
    ok(switched, "设备切换后 logcat 联动到 B2",
       doc.getElementById("lc-dev").textContent);
    const rehit = await waitFor(() => hitCount(doc) === 1, 4000, "B2 重新解析后命中 1");
    ok(rehit, "B2 上不能用 A1 的 5417，要按 B2 解析出的 6000 命中", counterOf(doc));
  }

  console.log("\n[9] pkg: 解析为空 → 状态栏提示一次（不刷屏）");
  {
    const lines = [line("I", "T", "x", 1, 1)];
    const { doc } = await bootWith(lines, {
      logcat_pidof: () => Promise.resolve({ ok: true, pids: [] }),
    });
    await applyFilter(doc, "pkg:com.gone");
    const statusOf = () => doc.getElementById("status").textContent || "";
    const warned = await waitFor(
      () => statusOf().indexOf("没找到包 com.gone") >= 0, 4000, "未运行提示");
    ok(warned, "解析为空时说明「包没在跑」，而不是只显示命中 0 行", statusOf());

    // 重复输入同样的表达式：缓存里已有空数组，不应再解析、更不该重复刷警告
    await applyFilter(doc, "pkg:com.gone");
    const n = statusOf().split("没找到包 com.gone").length - 1;
    ok(n === 1, "重复输入 / 定期重解析不重复刷同一条警告", "出现 " + n + " 次");
  }

  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
