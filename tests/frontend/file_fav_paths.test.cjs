/* jsdom 前端行为测试：文件页「常用路径」快速跳转条

   回归点：
   1) 默认值：无配置 / 手改损坏时落默认 [{path:"/sdcard"}]，界面有东西可点；
   2) 点击 chip = 填地址栏并触发 file_list 跳转；未勾选设备给守卫提示；
   3) 添加：点「＋」弹出双字段面板（别名 + 路径一次填完），保存后新增 chip 并
      落盘为 [{path, alias}] 对象数组；
   4) 别名：chip 显示别名、title 带「别名 → 路径」；✎ 修改在同一面板改路径+别名，
      路径重复时就地校验提示、不关弹窗，chip 不变；
   5) 拖动排序：dragstart/drop 后顺序变化并落盘；
   6) 删除：× 移除并落盘；删光回退默认；启动从 settings 恢复；
      兼容旧格式（纯字符串数组）自动升级为 {path, alias:""}。

   数据形态从纯字符串数组升级为 {path, alias}[]，别名可空（空则用路径显示）。 */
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
async function waitFor(fn, ms = 4000, label = "") {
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

function mkEnv(stack, settings) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const calls = [];
  let round = 0;
  window.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function (...args) {
          calls.push({ fn: String(k), args });
          if (k === "boot") {
            return Promise.resolve({ version: "v-test", warnings: [], commands: [], adb: "adb",
                                     settings: settings || {} });
          }
          if (k === "take_events") {
            const b = stack[round] || [];
            round++;
            return Promise.resolve(b);
          }
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  window.prompt = () => null;
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window, calls, doc: window.document };
}

const dev = (checked) => ({ serial: "A1", model: "Pixel", state: "device", ok: true, checked });
function click(window, el) {
  el.dispatchEvent(new window.Event("click", { bubbles: true }));
}
function statusText(doc) {
  return Array.from(doc.querySelectorAll("#status .line")).map((d) => d.textContent).join("\n");
}
function favChips(doc) {
  return Array.from(doc.querySelectorAll("#file-fav-chips .fav-chip:not(.fav-add)"));
}
function favGos(doc) {
  return Array.from(doc.querySelectorAll("#file-fav-chips .fav-chip .fav-go"));
}
function savedFav(calls) {
  const hit = calls.filter((c) => c.fn === "save_settings" && c.args[0] && "file_fav_paths" in c.args[0]);
  return hit.length ? JSON.parse(hit[hit.length - 1].args[0].file_fav_paths) : null;
}
// 常用路径编辑弹窗（别名 + 路径同一个面板，一次保存）
function favOpen(doc) {
  return !doc.getElementById("fav-modal").classList.contains("hidden");
}
function fillFav(window, doc, alias, path) {
  doc.getElementById("fav-alias").value = alias;
  doc.getElementById("fav-path").value = path;
  click(window, doc.getElementById("fav-yes"));
}

(async () => {
  console.log("\n[1] 默认值：无配置时落 /sdcard，点击 chip 填地址栏并跳转");
  {
    const { window, calls, doc } = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
       { kind: "devices", payload: { items: [dev(true)] } }],
    ]);
    await waitFor(() => favGos(doc).length === 1, 4000, "默认 chip");
    ok(favGos(doc).length === 1 && favGos(doc)[0].textContent === "/sdcard",
       "默认渲染一个 /sdcard chip（实际：" + favGos(doc).map((b) => b.textContent).join(",") + "）");

    click(window, favGos(doc)[0]);
    await waitFor(() => calls.some((c) => c.fn === "file_list" && c.args[1] === "/sdcard"), 4000, "file_list(/sdcard)");
    ok(doc.getElementById("file-path").value === "/sdcard", "地址栏已填入 /sdcard");
  }

  console.log("\n[2] 未勾选设备：点击 chip 给「请先勾选设备」，不调 file_list");
  {
    const { window, calls, doc } = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
       { kind: "devices", payload: { items: [] } }],
    ]);
    await waitFor(() => favGos(doc).length === 1, 4000, "默认 chip");
    const before = calls.filter((c) => c.fn === "file_list").length;
    click(window, favGos(doc)[0]);
    await sleep(400);
    ok(calls.filter((c) => c.fn === "file_list").length === before, "未勾选设备时不调 file_list");
    ok(statusText(doc).includes("请先勾选设备"), "给出「请先勾选设备」反馈");
  }

  console.log("\n[3] 添加：一个面板同时填别名 + 路径，一次保存落盘为对象数组");
  {
    const { window, calls, doc } = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
       { kind: "devices", payload: { items: [dev(true)] } },
       { kind: "file", payload: { serial: "A1", path: "/sdcard/DCIM", entries: [] } }],
    ]);
    await waitFor(() => doc.getElementById("file-path").value === "/sdcard/DCIM", 4000, "浏览目录");
    click(window, doc.querySelector("#file-fav-chips .fav-add"));
    await waitFor(() => favOpen(doc), 4000, "双字段弹窗");
    ok(favOpen(doc), "「＋」弹出双字段面板（别名 + 路径同屏）");
    ok(doc.getElementById("fav-path").value === "/sdcard/DCIM" &&
       doc.getElementById("fav-alias").value === "",
       "路径格默认带入当前目录、别名格空（实际：" +
       doc.getElementById("fav-path").value + " / " + doc.getElementById("fav-alias").value + "）");
    // 一次填完：别名留空 + 新路径，点保存
    fillFav(window, doc, "", "/data/local/tmp");
    await waitFor(() => favGos(doc).length === 2, 4000, "新 chip");
    ok(!favOpen(doc), "保存后弹窗关闭，无需「下一步」二次确认");
    ok(favGos(doc).map((b) => b.textContent).join("|") === "/sdcard|/data/local/tmp",
       "别名留空时新增 chip 显示路径（实际：" + favGos(doc).map((b) => b.textContent).join(",") + "）");
    await waitFor(() => savedFav(calls) && savedFav(calls).length === 2, 4000, "落盘");
    ok(JSON.stringify(savedFav(calls)) === JSON.stringify([
      { path: "/sdcard", alias: "" }, { path: "/data/local/tmp", alias: "" }]),
       "落盘为对象数组（实际：" + JSON.stringify(savedFav(calls)) + "）");
  }

  console.log("\n[4] 别名：显示别名、title 带映射、✎ 修改路径+别名、重复路径拒绝");
  {
    const { window, calls, doc } = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [],
                                    settings: { file_fav_paths: JSON.stringify([
                                      { path: "/sdcard/DCIM", alias: "相册" },
                                      { path: "/data/local/tmp", alias: "" }]) } } },
       { kind: "devices", payload: { items: [dev(true)] } }],
    ]);
    await waitFor(() => favGos(doc).length === 2, 4000, "恢复配置");
    ok(favGos(doc)[0].textContent === "相册", "别名优先显示（实际：" + favGos(doc)[0].textContent + "）");
    ok(favChips(doc)[0].title.includes("相册") && favChips(doc)[0].title.includes("/sdcard/DCIM"),
       "chip title 带「别名 → 路径」映射（实际：" + favChips(doc)[0].title + "）");
    ok(favChips(doc)[1].querySelector(".fav-edit") !== null, "每个 chip 有 ✎ 修改按钮");

    // 修改第一个：在同一面板把别名 -> "我的相册"、路径 -> /sdcard/Pictures，一次保存
    click(window, favChips(doc)[0].querySelector(".fav-edit"));
    await waitFor(() => favOpen(doc), 4000, "编辑弹窗");
    ok(doc.getElementById("fav-alias").value === "相册" &&
       doc.getElementById("fav-path").value === "/sdcard/DCIM",
       "打开时回填当前别名与路径（实际：" +
       doc.getElementById("fav-alias").value + " / " + doc.getElementById("fav-path").value + "）");
    fillFav(window, doc, "我的相册", "/sdcard/Pictures");
    await waitFor(() => favGos(doc)[0].textContent === "我的相册", 4000, "改后渲染");
    await waitFor(() => savedFav(calls) && savedFav(calls)[0] &&
      savedFav(calls)[0].alias === "我的相册", 4000, "改后落盘");
    ok(!favOpen(doc), "保存后弹窗关闭");
    ok(savedFav(calls)[0].path === "/sdcard/Pictures" && savedFav(calls)[0].alias === "我的相册",
       "✎ 一次同时改路径与别名并落盘（实际：" + JSON.stringify(savedFav(calls)[0]) + "）");

    // 改成已存在的路径：就地校验提示、弹窗不关、chip 不变
    click(window, favChips(doc)[0].querySelector(".fav-edit"));
    await waitFor(() => favOpen(doc), 4000, "编辑弹窗2");
    fillFav(window, doc, "重复", "/data/local/tmp");
    await waitFor(() => !doc.getElementById("fav-error").hidden, 4000, "重复提示");
    ok(favOpen(doc), "重复路径：弹窗不关闭（不用重填两格）");
    ok(doc.getElementById("fav-error").textContent.includes("已在常用路径里"), "重复路径就地提示");
    ok(favGos(doc)[0].textContent === "我的相册", "改成已存在路径被拒绝，chip 不变");
    // 非空 / 路径合法性校验也就地提示
    doc.getElementById("fav-path").value = "relative/path";
    click(window, doc.getElementById("fav-yes"));
    ok(doc.getElementById("fav-error").textContent.includes("/ 开头"), "非绝对路径就地提示");
  }

  console.log("\n[5] 拖动排序：dragstart + drop 调整顺序并落盘");
  {
    const { window, calls, doc } = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [],
                                    settings: { file_fav_paths: JSON.stringify([
                                      { path: "/sdcard", alias: "" },
                                      { path: "/data", alias: "" },
                                      { path: "/system", alias: "" }]) } } },
       { kind: "devices", payload: { items: [dev(true)] } }],
    ]);
    await waitFor(() => favGos(doc).length === 3, 4000, "恢复 3 项");
    const chips = favChips(doc);
    // 把第 0 项拖到第 2 项位置
    const dt = { setData() {}, getData() { return "0"; }, effectAllowed: "", dropEffect: "" };
    chips[0].dispatchEvent(Object.assign(new window.Event("dragstart", { bubbles: true }), { dataTransfer: dt }));
    chips[2].dispatchEvent(Object.assign(new window.Event("dragover", { bubbles: true, cancelable: true }), { dataTransfer: dt }));
    chips[2].dispatchEvent(Object.assign(new window.Event("drop", { bubbles: true, cancelable: true }), { dataTransfer: dt }));
    await waitFor(() => favGos(doc).map((b) => b.textContent).join("|") === "/data|/system|/sdcard", 4000, "拖动后顺序");
    ok(favGos(doc).map((b) => b.textContent).join("|") === "/data|/system|/sdcard",
       "拖动后顺序更新（实际：" + favGos(doc).map((b) => b.textContent).join("|") + "）");
    await waitFor(() => savedFav(calls) && savedFav(calls)[0] && savedFav(calls)[0].path === "/data", 4000, "拖动落盘");
    ok(savedFav(calls).map((x) => x.path).join("|") === "/data|/system|/sdcard", "拖动后顺序落盘");
  }

  console.log("\n[6] 删除：× 移除并落盘；删光回退默认；旧字符串格式兼容");
  {
    const { window, calls, doc } = mkEnv([
      [{ kind: "booted", payload: { version: "v-test", warnings: [], commands: [],
                                    settings: { file_fav_paths: JSON.stringify(["/sdcard/DCIM", "/data/local/tmp"]) } } },
       { kind: "devices", payload: { items: [dev(true)] } }],
    ]);
    await waitFor(() => favGos(doc).length === 2, 4000, "恢复配置");
    ok(favGos(doc).map((b) => b.textContent).join("|") === "/sdcard/DCIM|/data/local/tmp",
       "旧字符串格式自动升级、启动恢复两个 chip");

    click(window, favChips(doc)[0].querySelector(".fav-del"));
    await waitFor(() => favGos(doc).length === 1, 4000, "删除 chip");
    ok(favGos(doc)[0].textContent === "/data/local/tmp", "× 移除对应 chip");
    await waitFor(() => savedFav(calls), 4000, "落盘");
    ok(JSON.stringify(savedFav(calls)) === JSON.stringify([{ path: "/data/local/tmp", alias: "" }]),
       "删除后落盘为新对象格式（实际：" + JSON.stringify(savedFav(calls)) + "）");

    click(window, doc.querySelector("#file-fav-chips .fav-chip .fav-del"));
    await waitFor(() => favGos(doc).length === 1 && favGos(doc)[0].textContent === "/sdcard", 4000, "回退默认");
    ok(favGos(doc)[0].textContent === "/sdcard", "删光后回退默认 /sdcard，不留空条");
  }

  console.log("\n结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
