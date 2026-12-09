/* jsdom 前端测试：应用管理面板
 *
 * 锁五件事：
 *   1) 工具区有「应用管理」子 tab 与面板；
 *   2) 点读取 → 调 appmgr_list，按包名渲染 6 个操作按钮；
 *   3) 搜索过滤、含系统应用开关传参；
 *   4) 非破坏性动作（启动）直接下发；破坏性动作（清数据/卸载）先二次确认，
 *      取消不下发、确认才下发；卸载成功把该行从列表移除；
 *   5) 后端失败原因显示在状态栏（不静默）。
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

let pass = 0, fail = 0;
function ok(c, n) {
  if (c) { pass++; console.log("  ✓ " + n); }
  else { fail++; console.log("  ✗ " + n); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 4000, label = "") {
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
const click = (w, el) => el.dispatchEvent(new w.Event("click", { bubbles: true }));

function mkEnv(overrides) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const calls = [];
  const statuses = [];
  const pending = [
    { kind: "booted", payload: { version: "v-test", warnings: [], adb: "adb",
                                 commands: [], settings: {} } },
    { kind: "devices", payload: { items: [
      { serial: "A1", model: "Pixel", ok: true, checked: true, state: "device" },
    ] } },
  ];
  const impl = {
    boot: () => Promise.resolve({ version: "v-test", warnings: [], adb: "adb",
                                  commands: [], settings: {} }),
    take_events: () => Promise.resolve(pending.splice(0)),
    default_save_dir: () => Promise.resolve({ dir: "" }),
    save_settings: () => Promise.resolve({ ok: true }),
    appmgr_list: (serial, includeSystem) => {
      calls.push({ fn: "appmgr_list", args: [serial, includeSystem] });
      return Promise.resolve({ ok: true, serial: "A1",
        packages: ["com.foo.bar", "com.baz.app"], total: 2 });
    },
    appmgr_action: (serial, pkg, act) => {
      calls.push({ fn: "appmgr_action", args: [serial, pkg, act] });
      return Promise.resolve({ ok: true, serial: "A1", package: pkg, action: act });
    },
    ...(overrides || {}),
  };
  window.pywebview = {
    api: new Proxy(impl, {
      get(t, k) {
        if (k === "then") return undefined;
        if (k in t) return t[k];
        return () => Promise.resolve({ ok: true });
      },
    }),
  };
  // 捕获状态栏文案
  const origLog = window.console.log;
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  // 状态栏元素由 pushStatus 写入，直接读它的 textContent
  return { window, doc: window.document, calls, statuses };
}

const watchdog = setTimeout(() => {
  console.log("    (看门狗触发：疑似断言抛错导致未收尾)");
  process.exit(fail ? 1 : 0);
}, 30000);

(async () => {
  console.log("[A] 结构：新子 tab + 面板");
  {
    ok(/id="tool-tab-appmgr"[^>]*data-tool-tab="appmgr"/.test(html), "工具区有应用管理子 tab");
    ok(/id="tool-pane-appmgr"[^>]*data-tool-pane="appmgr"/.test(html), "应用管理面板存在");
    ["appmgr-load", "appmgr-system", "appmgr-search", "appmgr-count", "appmgr-list"].forEach((id) => {
      ok(new RegExp('id="' + id + '"').test(html), "面板内有 #" + id);
    });
  }

  console.log("[B] 读取列表 + 渲染 6 个操作按钮");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("appmgr-load"), 3000, "就绪");
    click(window, doc.getElementById("appmgr-load"));
    ok(await waitFor(() => doc.querySelectorAll(".appmgr-row").length === 2, 3000, "两行应用"),
      "点读取 → 渲染 2 个应用");
    ok(calls.filter((c) => c.fn === "appmgr_list").length === 1, "调了一次 appmgr_list");
    ok(doc.querySelector(".appmgr-pkg").textContent === "com.foo.bar", "包名正确显示");
    const ops = doc.querySelectorAll(".appmgr-row:first-child .appmgr-op");
    ok(ops.length === 6, "每行 6 个操作按钮（实际 " + ops.length + "）");
    const labels = Array.from(ops).map((b) => b.textContent).join(",");
    ok(labels === "启动,强停,清数据,停用,启用,卸载", "按钮文案齐全：" + labels);
  }

  console.log("[C] 搜索过滤 + 含系统应用传参");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("appmgr-load"), 3000, "就绪");
    click(window, doc.getElementById("appmgr-load"));
    await waitFor(() => doc.querySelectorAll(".appmgr-row").length === 2, 3000, "两行");
    const search = doc.getElementById("appmgr-search");
    search.value = "baz";
    search.dispatchEvent(new window.Event("input", { bubbles: true }));
    await sleep(30);
    ok(doc.querySelectorAll(".appmgr-row").length === 1, "搜 baz → 1 行");
    ok(doc.querySelector(".appmgr-pkg").textContent === "com.baz.app", "剩下的是 com.baz.app");
    // 含系统应用开关
    const sys = doc.getElementById("appmgr-system");
    sys.checked = true;
    click(window, doc.getElementById("appmgr-load"));
    await sleep(30);
    const l = calls.filter((c) => c.fn === "appmgr_list").pop();
    ok(l.args[1] === true, "勾「含系统应用」后 appmgr_list 传 include_system=true");
  }

  console.log("[D] 非破坏性动作直接下发 / 破坏性动作二次确认");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("appmgr-load"), 3000, "就绪");
    click(window, doc.getElementById("appmgr-load"));
    await waitFor(() => doc.querySelectorAll(".appmgr-row").length === 2, 3000, "两行");
    const row = doc.querySelector(".appmgr-row");
    const ops = row.querySelectorAll(".appmgr-op");
    // 启动（非破坏性）：直接调
    click(window, ops[0]);
    await sleep(30);
    let a = calls.filter((c) => c.fn === "appmgr_action").pop();
    ok(a && a.args[2] === "launch" && a.args[1] === "com.foo.bar", "点「启动」直接下发 launch");
    ok(a && a.args[0] === "A1", "动作回传列表所用设备的 serial，不取“当时第一台”");
    ok(doc.getElementById("confirm-modal").classList.contains("hidden"), "启动不弹确认框");
    // 清数据（破坏性）：先弹确认，点「否」不下发
    click(window, ops[2]);
    await sleep(30);
    ok(!doc.getElementById("confirm-modal").classList.contains("hidden"), "点「清数据」先弹确认框");
    ok(doc.getElementById("confirm-yes").classList.contains("warn"), "确认按钮用警示色（danger）");
    const before = calls.filter((c) => c.fn === "appmgr_action").length;
    click(window, doc.getElementById("confirm-no"));
    await sleep(30);
    ok(calls.filter((c) => c.fn === "appmgr_action").length === before, "点「否」不下发清数据");
    // 再点，确认「是」才下发
    click(window, ops[2]);
    await sleep(30);
    click(window, doc.getElementById("confirm-yes"));
    await sleep(30);
    a = calls.filter((c) => c.fn === "appmgr_action").pop();
    ok(a && a.args[2] === "clear", "点「是」才下发 clear");
  }

  console.log("[E] 卸载成功移除该行 / 失败提示");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.getElementById("appmgr-load"), 3000, "就绪");
    click(window, doc.getElementById("appmgr-load"));
    await waitFor(() => doc.querySelectorAll(".appmgr-row").length === 2, 3000, "两行");
    const ops = doc.querySelector(".appmgr-row").querySelectorAll(".appmgr-op");
    click(window, ops[5]); // 卸载
    await sleep(30);
    click(window, doc.getElementById("confirm-yes"));
    await waitFor(() => doc.querySelectorAll(".appmgr-row").length === 1, 3000, "卸载后剩 1 行");
    ok(doc.querySelectorAll(".appmgr-row").length === 1, "卸载成功后该行从列表移除");
    const a = calls.filter((c) => c.fn === "appmgr_action").pop();
    ok(a && a.args[2] === "uninstall", "下发的是 uninstall");
  }
  {
    const { window, doc } = mkEnv({
      appmgr_action: () => Promise.resolve({ ok: false, reason: "device offline" }),
    });
    await waitFor(() => doc.getElementById("appmgr-load"), 3000, "就绪");
    click(window, doc.getElementById("appmgr-load"));
    await waitFor(() => doc.querySelectorAll(".appmgr-row").length === 2, 3000, "两行");
    click(window, doc.querySelector(".appmgr-op")); // 启动
    await sleep(40);
    const status = doc.body.textContent;
    ok(status.indexOf("device offline") >= 0, "后端失败原因显示在界面（不静默）");
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
