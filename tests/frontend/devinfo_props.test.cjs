/* jsdom 前端测试：设备信息「全部属性」面板
 *
 * 全量 getprop 由后端随 device_info 一次读回（res.props），前端不额外请求。
 * 锁四件事：
 *   1) 弹窗头部有「全部属性」按钮；点 ⓘ 打开后默认仍是 9 项摘要；
 *   2) 点「全部属性」→ 渲染全量属性，按 ro./persist./vendor. 前缀分组；
 *   3) 搜索按属性名/值过滤，且**不重建搜索框**（连续输入不丢焦点）；
 *   4) 点「返回摘要」回到摘要行；关闭弹窗后状态复位；全程不再调 device_info。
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

const PROPS = {
  "ro.product.model": "MI 11",
  "ro.build.version.release": "13",
  "ro.serialno": "abc123",
  "persist.sys.locale": "zh-CN",
  "persist.sys.timezone": "Asia/Shanghai",
  "vendor.my.device.id": "VIN-001",
};

function mkEnv() {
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
        rows: [["型号", "MI 11"], ["Android 版本", "13"]],
        props: PROPS,
        text: "型号: MI 11" });
    },
    toggle_device: () => Promise.resolve({ ok: true }),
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

const watchdog = setTimeout(() => {
  console.log("    (看门狗触发：疑似断言抛错导致未收尾)");
  process.exit(fail ? 1 : 0);
}, 30000);

(async () => {
  console.log("[A] 结构与默认摘要态");
  {
    ok(/id="devinfo-props"/.test(html), "弹窗头部有 #devinfo-props 按钮");
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 1, 4000, "设备卡");
    click(window, doc.querySelector("#device-list .device-card .dev-info"));
    ok(await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-row").length === 2, 3000, "摘要两行"),
      "点 ⓘ 打开后默认显示 9 项摘要（此处 mock 两项）");
    ok(doc.getElementById("devinfo-props").textContent === "全部属性", "按钮初始文案「全部属性」");
    ok(calls.filter((c) => c.fn === "device_info").length === 1, "打开弹窗只调了一次 device_info");
  }

  console.log("[B] 切到全部属性：分组 + 不额外请求");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 1, 4000, "设备卡");
    click(window, doc.querySelector("#device-list .device-card .dev-info"));
    await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-row").length === 2, 3000, "摘要就绪");
    click(window, doc.getElementById("devinfo-props"));
    ok(await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-prop-row").length === 6, 3000, "属性行"),
      "切到属性面板后渲染全部 6 条属性");
    ok(doc.getElementById("devinfo-props").textContent === "返回摘要", "按钮文案切为「返回摘要」");
    ok(calls.filter((c) => c.fn === "device_info").length === 1, "看属性不再调 device_info（复用同一次 adb）");
    const groups = Array.from(doc.querySelectorAll(".devinfo-props-group")).map((h) => h.textContent);
    ok(groups.indexOf("ro") >= 0 && groups.indexOf("persist") >= 0 && groups.indexOf("vendor") >= 0,
      "按前缀分组：ro / persist / vendor 三个小标题都在（实际 " + groups.join(",") + "）");
  }

  console.log("[C] 搜索过滤 + 不丢焦点");
  {
    const { window, doc } = mkEnv();
    await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 1, 4000, "设备卡");
    click(window, doc.querySelector("#device-list .device-card .dev-info"));
    await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-row").length === 2, 3000, "摘要就绪");
    click(window, doc.getElementById("devinfo-props"));
    await waitFor(() => doc.querySelectorAll(".devinfo-prop-row").length === 6, 3000, "属性就绪");
    const input = doc.querySelector(".devinfo-props-search");
    ok(!!input, "搜索框存在");
    // 记住 input 节点，输入后若被整体重建则节点会变（失焦的根源）
    input.value = "persist";
    input.dispatchEvent(new window.Event("input", { bubbles: true }));
    await sleep(40);
    const input2 = doc.querySelector(".devinfo-props-search");
    ok(input2 === input, "输入后搜索框节点未被重建（连续输入不丢焦点）");
    ok(doc.querySelectorAll(".devinfo-prop-row").length === 2, "按属性名前缀搜 persist → 2 条");
    // 按值搜索
    input2.value = "VIN-001";
    input2.dispatchEvent(new window.Event("input", { bubbles: true }));
    await sleep(40);
    ok(doc.querySelectorAll(".devinfo-prop-row").length === 1, "按属性值搜 VIN-001 → 1 条");
    // 无匹配
    input2.value = "zzz-no-match";
    input2.dispatchEvent(new window.Event("input", { bubbles: true }));
    await sleep(40);
    ok(doc.querySelectorAll(".devinfo-prop-row").length === 0 &&
       !!doc.querySelector("#devinfo-rows .devinfo-empty"), "无匹配时显示空提示");
  }

  console.log("[D] 返回摘要 + 关闭复位");
  {
    const { window, doc, calls } = mkEnv();
    await waitFor(() => doc.querySelectorAll("#device-list .device-card").length === 1, 4000, "设备卡");
    click(window, doc.querySelector("#device-list .device-card .dev-info"));
    await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-row").length === 2, 3000, "摘要就绪");
    click(window, doc.getElementById("devinfo-props"));
    await waitFor(() => doc.querySelectorAll(".devinfo-prop-row").length === 6, 3000, "属性就绪");
    click(window, doc.getElementById("devinfo-props"));
    ok(await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-row").length === 2 &&
       doc.querySelectorAll(".devinfo-prop-row").length === 0, 3000, "回到摘要"),
      "点「返回摘要」回到缓存的摘要行");
    ok(doc.querySelectorAll("#devinfo-rows .devinfo-row .k")[0].textContent === "型号", "摘要首行仍是「型号」");
    ok(calls.filter((c) => c.fn === "device_info").length === 1, "来回切换全程只调一次 device_info");
    // 关闭再打开：应复位到摘要态
    click(window, doc.getElementById("devinfo-close"));
    click(window, doc.querySelector("#device-list .device-card .dev-info"));
    await waitFor(() => doc.querySelectorAll("#devinfo-rows .devinfo-row").length === 2, 3000, "重开摘要");
    ok(doc.getElementById("devinfo-props").textContent === "全部属性", "关闭后重开，按钮复位「全部属性」");
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
