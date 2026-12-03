/* jsdom 前端测试：设备信息弹窗「屏幕参数」面板
 *
 * 锁五件事：
 *   1) 弹窗头部有「屏幕参数」按钮；点开显示当前分辨率/密度（来自 device_info.info）；
 *   2) 预设按钮把值填入输入框（不直接应用，防误触）；
 *   3) 「应用设置」把分辨率/密度下发 screen_params_set，空输入不下发；
 *   4) 「恢复物理值」下发 screen_params_reset；
 *   5) 与「全部属性」视图互斥，关闭弹窗后状态复位。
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
    device_info: (serial) => {
      calls.push({ fn: "device_info", args: [serial] });
      return Promise.resolve({ ok: true, serial,
        rows: [["型号", "MI 11"], ["分辨率", "1080x2400"]],
        info: { resolution: "1080x2400", resolution_override: "", density: "480" },
        props: { "ro.product.model": "MI 11" },
        text: "型号: MI 11" });
    },
    screen_params_set: (serial, size, density) => {
      calls.push({ fn: "screen_params_set", args: [serial, size, density] });
      return Promise.resolve({ ok: true });
    },
    screen_params_reset: (serial) => {
      calls.push({ fn: "screen_params_reset", args: [serial] });
      return Promise.resolve({ ok: true });
    },
    toggle_device: () => Promise.resolve({ ok: true }),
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
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window, doc: window.document, calls };
}

async function openInfo(window, doc) {
  await waitFor(() => doc.querySelector("#device-list .device-card .dev-info"), 4000, "设备卡");
  click(window, doc.querySelector("#device-list .device-card .dev-info"));
  await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-row").length >= 1, 3000, "摘要就绪");
}

const watchdog = setTimeout(() => {
  console.log("    (看门狗触发：疑似断言抛错导致未收尾)");
  process.exit(fail ? 1 : 0);
}, 30000);

(async () => {
  console.log("[A] 结构 + 当前值显示");
  {
    ok(/id="devinfo-screen"/.test(html), "弹窗头部有 #devinfo-screen 按钮");
    const { window, doc } = mkEnv();
    await openInfo(window, doc);
    click(window, doc.getElementById("devinfo-screen"));
    ok(await waitFor(() => !!doc.querySelector(".devinfo-screen-cur"), 3000, "当前值"),
      "切到屏幕参数面板显示当前值");
    ok(doc.querySelector(".devinfo-screen-cur").textContent.indexOf("1080x2400") >= 0 &&
       doc.querySelector(".devinfo-screen-cur").textContent.indexOf("480") >= 0,
      "当前值含分辨率与密度");
    ok(doc.getElementById("devinfo-screen").textContent === "返回摘要", "按钮切为「返回摘要」");
  }

  console.log("[B] 预设只填入、不直接应用");
  {
    const { window, doc, calls } = mkEnv();
    await openInfo(window, doc);
    click(window, doc.getElementById("devinfo-screen"));
    await waitFor(() => doc.querySelector(".devinfo-screen-cur"), 3000, "面板");
    const presets = doc.querySelectorAll(".devinfo-preset");
    ok(presets.length >= 4, "有分辨率/密度预设按钮（实际 " + presets.length + "）");
    click(window, presets[0]);
    const sizeIn = doc.querySelector("#devinfo-size-in");
    ok(sizeIn.value === "720x1280", "点预设后输入框填入该值（实际 " + sizeIn.value + "）");
    ok(calls.filter((c) => c.fn === "screen_params_set").length === 0, "点预设不下发（防误触）");
  }

  console.log("[C] 应用设置 / 空输入 / 恢复物理值");
  {
    const { window, doc, calls } = mkEnv();
    await openInfo(window, doc);
    click(window, doc.getElementById("devinfo-screen"));
    await waitFor(() => doc.querySelector(".devinfo-screen-cur"), 3000, "面板");
    const apply = Array.from(doc.querySelectorAll(".devinfo-screen-acts .btn"))
      .find((b) => b.textContent === "应用设置");
    // 空输入：提示但不下发
    click(window, apply);
    await sleep(30);
    ok(calls.filter((c) => c.fn === "screen_params_set").length === 0, "空输入不下发");
    // 填值后应用
    doc.querySelector("#devinfo-size-in").value = "720x1280";
    doc.querySelector("#devinfo-density-in").value = "320";
    click(window, apply);
    await sleep(40);
    const s = calls.filter((c) => c.fn === "screen_params_set").pop();
    ok(s && s.args[1] === "720x1280" && s.args[2] === "320",
      "应用下发 screen_params_set(serial, size, density)");
    ok(s.args[0] === "A1", "带上当前设备序列号");
    // 恢复
    const reset = Array.from(doc.querySelectorAll(".devinfo-screen-acts .btn"))
      .find((b) => b.textContent === "恢复物理值");
    click(window, reset);
    await sleep(40);
    ok(calls.filter((c) => c.fn === "screen_params_reset").length === 1, "恢复下发 screen_params_reset");
  }

  console.log("[D] 与全部属性互斥 + 关闭复位");
  {
    const { window, doc, calls } = mkEnv();
    await openInfo(window, doc);
    // 先进属性
    click(window, doc.getElementById("devinfo-props"));
    await waitFor(() => doc.querySelectorAll(".devinfo-prop-row").length >= 1, 3000, "属性");
    // 再切屏幕参数：属性视图应退出
    click(window, doc.getElementById("devinfo-screen"));
    await waitFor(() => !!doc.querySelector(".devinfo-screen-cur"), 3000, "屏幕面板");
    ok(doc.querySelectorAll(".devinfo-prop-row").length === 0, "进屏幕参数后属性视图已退出（互斥）");
    ok(doc.getElementById("devinfo-props").textContent === "全部属性", "属性按钮复位");
    // 回摘要，再关弹窗，再打开
    click(window, doc.getElementById("devinfo-screen"));
    await waitFor(() => !doc.querySelector(".devinfo-screen-cur"), 3000, "回摘要");
    click(window, doc.getElementById("devinfo-close"));
    await openInfo(window, doc);
    ok(doc.getElementById("devinfo-screen").textContent === "屏幕参数", "关闭后重开按钮复位");
  }

  console.log("[E] 失败提示不静默");
  {
    const { window, doc } = mkEnv({
      screen_params_set: () => Promise.resolve({ ok: false, reason: "device offline" }),
    });
    await openInfo(window, doc);
    click(window, doc.getElementById("devinfo-screen"));
    await waitFor(() => doc.querySelector(".devinfo-screen-cur"), 3000, "面板");
    doc.querySelector("#devinfo-size-in").value = "720x1280";
    const apply = Array.from(doc.querySelectorAll(".devinfo-screen-acts .btn"))
      .find((b) => b.textContent === "应用设置");
    click(window, apply);
    await sleep(40);
    ok(doc.body.textContent.indexOf("device offline") >= 0, "后端失败原因显示在界面（不静默）");
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
