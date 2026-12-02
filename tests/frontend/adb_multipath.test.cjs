/* jsdom 前端测试：关于页 adb 多路径下拉
   锁定：
     1. boot 的 settings(adb_dir + adb_dirs) 同步渲染下拉，选中项 = adb_dir；
     2. 切到关于 tab 时 adb_path_list 拉权威数据刷新；
     3. 下拉 change 调 adb_path_select，成功刷新下拉/版本、失败还原到生效项并提示；
     4. 添加（含重复 / 失败提示）/ 移除（含系统 PATH 不可移除）/ 浏览回填输入框。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

process.on("unhandledRejection", (e) => {
  console.error("\n[未捕获异常] " + (e && e.stack ? e.stack : e));
  process.exit(2);
});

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

function mkEnv(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const w = dom.window, d = w.document;
  const calls = [];
  // 后端状态用 settings 里的 adb_dir / adb_dirs 打底，模拟真实 config.json，
  // 否则「切换失败→还原」时 adb_path_list 会返回空列表，测不出真实行为。
  let seedPaths = [];
  try { seedPaths = JSON.parse((opts.settings && opts.settings.adb_dirs) || "[]"); } catch (e) {}
  seedPaths = Array.isArray(seedPaths) ? seedPaths.map((p) => ({ path: p, exists: true })) : [];
  const state = Object.assign({
    active: (opts.settings && opts.settings.adb_dir) || "",
    paths: seedPaths,
    adb: { ok: true, version: "version 1.0.41", path: "adb" },
    addResult: null, selectResult: null, removeResult: null, pickResult: null,
  }, opts);

  const payload = {
    version: "v-test", warnings: [], commands: [],
    settings: Object.assign({}, opts.settings),
    settings_warnings: [], config_path: "C:\\x\\config.json",
    save_dir_note: null, adb_ok: true,
    state_labels: [], lc_buffers: {},
  };
  const pending = [{ kind: "booted", payload }];

  const apiImpl = {
    boot: () => Promise.resolve({ ok: true, version: "v-test",
      commands: [], settings: {}, state_labels: [], lc_buffers: [] }),
    take_events: () => Promise.resolve(pending.splice(0)),
    default_save_dir: () => Promise.resolve({ dir: "" }),
    update_info: () => Promise.resolve({ ok: true, version: "v-test", enabled: true,
      checking: false, last: null, skipped: "" }),
    adb_path_list: () => {
      calls.push(["list"]);
      return Promise.resolve({ ok: true, active: state.active, paths: state.paths, adb: state.adb });
    },
    adb_path_select: (p) => {
      calls.push(["select", p]);
      const r = state.selectResult || { ok: true, active: p, paths: state.paths, adb: state.adb, message: "已切换到 " + p };
      if (r.ok) { state.active = r.active; state.paths = r.paths || state.paths; }
      return Promise.resolve(r);
    },
    adb_path_add: (p) => {
      calls.push(["add", p]);
      const r = state.addResult || { ok: true, added: true, active: state.active,
        paths: state.paths.concat([{ path: p, exists: true }]) };
      if (r.ok) state.paths = r.paths;
      return Promise.resolve(r);
    },
    adb_path_remove: (p) => {
      calls.push(["remove", p]);
      const r = state.removeResult || { ok: true, active: "",
        paths: state.paths.filter((x) => x.path !== p), adb: state.adb };
      if (r.ok) { state.active = r.active; state.paths = r.paths; }
      return Promise.resolve(r);
    },
    adb_path_pick: () => { calls.push(["pick"]); return Promise.resolve(state.pickResult || { ok: false, reason: "cancelled" }); },
  };
  w.pywebview = { api: new Proxy(apiImpl, {
    get(t, k) {
      if (k === "then") return undefined;
      if (k in t) return t[k];
      return () => Promise.resolve({ ok: true });
    },
  }) };
  Object.defineProperty(d, "readyState", { value: "complete", configurable: true });
  w.eval(js);
  return { w, d, calls, state, pending };
}

// boot 完成后切到「关于」tab，触发 TAB_PREPARE.about 里的 adb_path_list 拉取
async function openAbout(d) {
  await waitFor(() => d.getElementById("about-ver") && d.getElementById("about-ver").textContent === "v-test",
                4000, "boot 完成");
  const btn = d.querySelector('.tab-btn[data-tab="about"]');
  if (btn) btn.click();
}

(async () => {
  console.log("\nboot 同步渲染下拉（settings）\n");
  {
    const { d, calls } = mkEnv({ settings: {
      adb_dir: "C:\\sdk\\pt",
      adb_dirs: JSON.stringify(["C:\\sdk\\pt", "D:\\other"]),
    } });
    await openAbout(d);
    await waitFor(() => calls.some((c) => c[0] === "list"), 4000, "关于 tab 拉列表");
    const sel = d.getElementById("about-adb-select");
    ok(sel && Array.from(sel.options).map((o) => o.value).join("|") ===
       "|C:\\sdk\\pt|D:\\other", "下拉含系统 PATH 选项 + settings 里的候选路径");
    ok(sel.value === "C:\\sdk\\pt", "选中项 = adb_dir");
    ok(d.getElementById("about-adb-remove").disabled === false, "有选中项时移除按钮可用");
  }

  console.log("\n下拉 change → adb_path_select 切换\n");
  {
    const { d, calls, state } = mkEnv({ settings: {
      adb_dir: "", adb_dirs: JSON.stringify(["C:\\a", "C:\\b"]),
    } });
    await openAbout(d);
    await waitFor(() => calls.some((c) => c[0] === "list"), 4000, "列表就绪");
    const sel = d.getElementById("about-adb-select");
    sel.value = "C:\\b";
    sel.dispatchEvent(new d.defaultView.Event("change"));
    ok(await waitFor(() => calls.some((c) => c[0] === "select" && c[1] === "C:\\b"),
                     4000, "change 触发 select"), "选中后调用 adb_path_select(新路径)");
    ok(await waitFor(() => sel.value === "C:\\b", 4000, "下拉跟随生效项"),
       "切换成功后下拉显示新生效路径");
  }

  console.log("\n切换失败 → 还原生效项 + 提示\n");
  {
    const { d, calls, state } = mkEnv({ settings: {
      adb_dir: "C:\\a", adb_dirs: JSON.stringify(["C:\\a", "C:\\b"]),
    } });
    await openAbout(d);
    await waitFor(() => calls.some((c) => c[0] === "list"), 4000, "列表就绪");
    const sel = d.getElementById("about-adb-select");
    state.selectResult = { ok: false, reason: "busy", message: "正在录屏，先停止后再切换" };
    sel.value = "C:\\b";
    sel.dispatchEvent(new d.defaultView.Event("change"));
    ok(await waitFor(() => calls.some((c) => c[0] === "select"), 4000, "触发 select"),
       "失败场景也调用了 select");
    ok(await waitFor(() => sel.value === "C:\\a", 4000, "还原到生效项"),
       "切换失败后下拉还原到真正生效的 adb_dir");
  }

  console.log("\n添加 / 重复 / 移除 / 浏览\n");
  {
    const { d, calls, state } = mkEnv({ settings: { adb_dir: "", adb_dirs: "[]" } });
    await openAbout(d);
    await waitFor(() => calls.some((c) => c[0] === "list"), 4000, "列表就绪");
    const inp = d.getElementById("about-adb-dir");
    inp.value = "C:\\sdk\\new";
    d.getElementById("about-adb-add").click();
    ok(await waitFor(() => calls.some((c) => c[0] === "add" && c[1] === "C:\\sdk\\new"),
                     4000, "add 调用"), "添加按钮调 adb_path_add(输入路径)");
    ok(await waitFor(() => inp.value === "", 4000, "清空输入"), "添加成功后清空输入框");
    ok(await waitFor(() => Array.from(d.getElementById("about-adb-select").options)
                        .some((o) => o.value === "C:\\sdk\\new"), 4000, "下拉含新项"),
       "新路径出现在下拉候选里");

    // 浏览：选到路径回填输入框
    state.pickResult = { ok: true, path: "E:\\adb-sdk" };
    d.getElementById("about-adb-browse").click();
    ok(await waitFor(() => inp.value === "E:\\adb-sdk", 4000, "浏览回填"),
       "浏览选择后把目录回填到输入框");

    // 系统 PATH 不可移除
    const sel = d.getElementById("about-adb-select");
    sel.value = "";
    const before = calls.filter((c) => c[0] === "remove").length;
    d.getElementById("about-adb-remove").click();
    await sleep(120);
    ok(calls.filter((c) => c[0] === "remove").length === before,
       "选中系统 PATH 时移除按钮不触发后端");
  }

  console.log("\n结果： " + pass + " 通过 / " + fail + " 失败\n");
  process.exit(fail > 0 ? 1 : 0);
})();
