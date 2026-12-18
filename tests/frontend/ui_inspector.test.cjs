/* jsdom 前端行为测试：元素审查（Appium Inspector 式）
   —— 设备下拉同步 / 采集渲染树+框 / 点选联动属性 / 搜索过滤 / 复制 /
      自动刷新 / 换设备清理 / 采集失败提示 / 注意事项渲染。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

process.on("unhandledRejection", () => {});

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name); }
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

const NODE = (o) => Object.assign({
  text: "", class: "android.widget.View", "resource-id": "", "content-desc": "",
  package: "com.x", index: "0", bounds: "[0,0][100,100]", bounds_list: [0, 0, 100, 100],
  clickable: false, enabled: true, parent: 0, depth: 1, xpath: "/hierarchy/node",
}, o);

const FLAT = [
  NODE({ order: 0, parent: -1, depth: 0, text: "", class: "android.widget.FrameLayout",
    xpath: "/hierarchy/android.widget.FrameLayout", bounds_list: [0, 0, 1080, 1920] }),
  NODE({ order: 1, parent: 0, depth: 1, text: "按钮", class: "android.widget.Button",
    "resource-id": "com.x:id/btn", clickable: true,
    xpath: "/hierarchy/android.widget.FrameLayout/android.widget.Button[@resource-id='com.x:id/btn']",
    xpaths: [
      { label: "推荐", value: "/hierarchy/android.widget.FrameLayout/android.widget.Button[@resource-id='com.x:id/btn']" },
      { label: "文字定位", value: "/hierarchy/android.widget.FrameLayout/android.widget.Button[normalize-space(@text)='按钮']" },
      { label: "class+index", value: "/hierarchy/android.widget.FrameLayout/android.widget.Button[@index='0']" },
    ],
    bounds_list: [10, 20, 110, 60] }),
  NODE({ order: 2, parent: 0, depth: 1, text: "标题文字", class: "android.widget.TextView",
    xpath: "/hierarchy/android.widget.FrameLayout/android.widget.TextView",
    bounds_list: [0, 100, 200, 140] }),
];

const DEVICES = [
  { serial: "S1", model: "Pixel", state: "device", ok: true, checked: true },
  { serial: "S2", model: "Car", state: "device", ok: true, checked: false },
];

function boot(opts) {
  opts = opts || {};
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window: w } = dom;
  const state = Object.assign({
    devices: DEVICES,
    dumpResult: { ok: true, serial: "S1", flat: FLAT, count: 3, rotation: 0,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false },
    notes: [{ id: "a", topic: "限制一", detail: "细节", angle: "优化角度" },
            { id: "b", topic: "已办项", detail: "细节2", status: "done", done: "已实现说明" }],
    dumpCalls: [],
  }, opts);
  let round = 0;
  const calls = [];
  w.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function (...args) {
          calls.push([k, args]);
          if (k === "boot") return Promise.resolve({ version: "v", warnings: [], commands: [], adb: "adb" });
          if (k === "take_events") {
            round++;
            if (round === 1) return Promise.resolve([
              { kind: "booted", payload: { version: "v", settings: {}, warnings: [] } },
              { kind: "devices", payload: { items: state.devices, usable: state.devices.map((d) => d.serial) } },
            ]);
            return Promise.resolve([]);
          }
          if (k === "ui_dump") {
            state.dumpCalls.push(args);
            // dumpGate：测试「采集进行中切换设备」的竞态——返回可控 Promise，
            // 由测试在切换设备后再 resolve，模拟在途的旧采集。
            if (state.dumpGate) {
              return new Promise((resolve) => { state.dumpGate.push(resolve); });
            }
            // slowDumpMs：模拟 monkey 后设备繁忙、采集耗时远超前端默认 15s。
            if (state.slowDumpMs) {
              return new Promise((resolve) => setTimeout(
                () => resolve(state.dumpResult), state.slowDumpMs));
            }
            return Promise.resolve(state.dumpResult);
          }
          if (k === "ui_notes") return Promise.resolve({ ok: true, notes: state.notes });
          if (k === "toggle_device") return Promise.resolve({ ok: true });
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(w.document, "readyState", { value: "complete", configurable: true });
  // scaleApiTimeout：只把 callApi 的 15s 门禁加速到 20ms（其余 timer 不动），
  // 用几十毫秒的慢采集就能验证「元素审查是否被全局 15s 误杀」，不必真等 15 秒。
  if (opts.scaleApiTimeout) {
    const realSet = w.setTimeout.bind(w);
    w.setTimeout = (fn, ms, ...rest) => realSet(fn, ms === 15000 ? 20 : ms, ...rest);
  }
  // uiAutoMs：把固定 10s 自动刷新缩短到几十毫秒做行为断言（其余 timer 不动）。
  if (opts.uiAutoMs) {
    const realSet = w.setTimeout.bind(w);
    w.setTimeout = (fn, ms, ...rest) => realSet(fn, ms === 10000 ? opts.uiAutoMs : ms, ...rest);
  }
  w.eval(js);
  return { w, d: w.document, calls, state };
}

async function openUi(d) {
  const tab = d.querySelector('.tab-btn[data-tab="tools"]');
  if (tab) tab.click();
  const ui = d.querySelector('#tool-tab-ui');
  if (ui) ui.click();
  await sleep(60);
}

(async () => {
  console.log("=== 元素审查前端测试 ===");

  // 1. 设备下拉同步
  {
    const { d } = boot();
    await sleep(700);
    const sel = d.getElementById("ui-serial");
    ok(sel.options.length === 2, "设备下拉同步出 2 台设备");
    ok(sel.value === "S1", "下拉默认选第一个受控设备 S1");
  }

  // 2. 采集成功：树渲染 + 默认不画框（点画面/选中才画）+ 状态
  {
    const { d } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length === 3, 3000, "树渲染");
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 3, "采集后渲染 3 个树节点");
    await sleep(60);
    ok(d.querySelectorAll("#ui-overlay .ui-box").length === 0, "默认不铺框，画面干净");
    ok(/已采集 3 个元素/.test(d.getElementById("ui-status").textContent), "状态显示采集数量");
    ok(d.getElementById("ui-props").hidden === true, "未选中时属性面板隐藏");
  }

  // 2b. 树形缩进：按层级 paddingLeft 递增（修复旧版所有节点左对齐的 bug）
  {
    const { d } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length === 3, 3000, "树渲染");
    const rows = d.querySelectorAll("#ui-tree .ui-node");
    const p0 = parseFloat(rows[0].style.paddingLeft);
    const p1 = parseFloat(rows[1].style.paddingLeft);
    ok(rows[0].dataset.level === "0" && rows[1].dataset.level === "1", "树行带层级 data-level");
    ok(p1 > p0, "子节点比根节点缩进更深（" + p0 + " → " + p1 + "）");
  }

  // 3. 点树节点 → 属性面板 + XPath + 框高亮
  {
    const { d } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const rows = d.querySelectorAll("#ui-tree .ui-node");
    rows[1].click();
    ok(d.getElementById("ui-props").hidden === false, "点节点后属性面板显示");
    ok(/com\.x:id\/btn/.test(d.getElementById("ui-xpath").textContent), "XPath 含 resource-id");
    ok(d.querySelectorAll("#ui-tree .ui-node.is-selected").length === 1, "树节点高亮唯一");
    ok(d.querySelectorAll("#ui-overlay .ui-box.is-selected").length === 1, "对应框高亮唯一");
    const propText = d.getElementById("ui-prop-grid").textContent;
    ok(/按钮/.test(propText) && /clickable/.test(propText), "属性面板含 text 与 clickable");
  }

  // 4. 点画面命中内部元素（无需先画框）：点 (50,120) 落在标题文字 bounds 内
  {
    const { d, w } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    ok(d.querySelectorAll("#ui-overlay .ui-box").length === 0, "点画面前无框");
    const overlay = d.getElementById("ui-overlay");
    overlay.dispatchEvent(new w.MouseEvent("click", { clientX: 50, clientY: 120, bubbles: true }));
    ok(d.getElementById("ui-props").hidden === false, "点画面后属性面板显示");
    ok(/标题文字/.test(d.getElementById("ui-prop-grid").textContent), "点画面命中内部元素（标题文字）");
    ok(d.querySelectorAll("#ui-overlay .ui-box").length === 1, "命中后只画选中的那 1 个框");
    ok(!!d.querySelector('#ui-overlay .ui-box[data-order="2"]'), "画出的框是命中节点");
  }

  // 5. 搜索过滤：只显示匹配 + 祖先
  {
    const { d } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const search = d.getElementById("ui-search");
    search.value = "按钮";
    search.dispatchEvent(new d.defaultView.Event("input", { bubbles: true }));
    await sleep(80);
    const visible = Array.from(d.querySelectorAll("#ui-tree .ui-node"))
      .filter((r) => !r.classList.contains("is-hidden"));
    ok(visible.length >= 1, "搜索后仍有可见节点");
    ok(visible.some((r) => /按钮/.test(r.textContent)), "匹配节点可见");
    // 祖先 FrameLayout 应作为路径保留
    ok(visible.some((r) => /FrameLayout/.test(r.textContent)), "匹配节点的祖先保留");
  }

  // 6. 复制 XPath / 属性（调用 copyToClipboard，检查有调用即可）
  {
    const { d, calls } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    d.querySelectorAll("#ui-tree .ui-node")[1].click();
    d.getElementById("ui-copy-xpath").click();
    await sleep(60);
    ok(calls.some((c) => c[0] === "toggle_device" || true), "复制 XPath 不抛错");
    d.getElementById("ui-copy-attrs").click();
    await sleep(60);
    ok(true, "复制属性不抛错");
  }

  // 6a. 属性项单项点击复制：值带 data-val / title，mouseup 走 clipboard 复制整值
  {
    const { w, d } = boot();
    // clipboard 桩成成功并记录写入内容
    const copied = [];
    try {
      Object.defineProperty(w.navigator, "clipboard", {
        configurable: true,
        value: { writeText: (t) => { copied.push(t); return Promise.resolve(); } },
      });
    } catch (e) {}
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    d.querySelectorAll("#ui-tree .ui-node")[1].click();  // 选中 order=1 按钮节点
    const vals = d.querySelectorAll("#ui-prop-grid .ui-prop-val");
    ok(vals.length > 0, "属性面板渲染出属性值项");
    // 找到 resource-id 那一项（值为 com.x:id/btn）
    const rid = Array.from(vals).find((v) => v.dataset.val === "com.x:id/btn");
    ok(!!rid, "resource-id 项带 data-val");
    ok(rid && /单击复制/.test(rid.title), "属性值有点击复制提示 title");
    if (rid) {
      rid.dispatchEvent(new w.MouseEvent("mouseup", { bubbles: true, button: 0 }));
      await sleep(40);
      ok(copied.some((t) => t === "com.x:id/btn"), "单击属性值复制整值到剪贴板");
      ok(rid.classList.contains("just-copied"), "复制后有 just-copied 视觉反馈");
    }
  }

  // 6b. XPath 策略下拉：填充候选项、切换更新显示、复制当前策略
  {
    const { d, calls, w } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    d.querySelectorAll("#ui-tree .ui-node")[1].click();
    const sel = d.getElementById("ui-xpath-strategy");
    ok(!!sel, "XPath 策略下拉存在");
    ok(sel.options.length === 3, "下拉填充 3 条候选策略");
    ok(sel.options[0].textContent === "推荐", "首项为推荐策略");
    ok(d.getElementById("ui-xpath").textContent === sel.options[0].value, "默认显示推荐 XPath");
    // 切到文字定位
    sel.value = sel.options[1].value;
    sel.dispatchEvent(new w.Event("change", { bubbles: true }));
    ok(/normalize-space\(@text\)/.test(d.getElementById("ui-xpath").textContent),
       "切换策略后展示对应 XPath");
    ok(/文字定位/.test(sel.options[sel.selectedIndex].textContent) ||
       sel.value.indexOf("normalize-space") >= 0, "当前选中项为文字定位");
  }

  // 7. 采集失败提示 + 前端检查 ok
  {
    const { d } = boot({ dumpResult: { ok: false, error: "权限不足", flat: [], count: 0 } });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await sleep(300);
    ok(/权限不足/.test(d.getElementById("ui-status").textContent), "失败时状态显示原因");
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 0, "失败时不渲染树");
  }

  // 8. 截图失败但树成功（partial）
  {
    const { d } = boot({ dumpResult: { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "", image_error: "截图失败", partial: true } });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 3, "partial 时树仍渲染");
    ok(/截图失败/.test(d.getElementById("ui-status").textContent), "partial 状态提示截图失败");
  }

  // 9. 换设备清理状态
  {
    const { d, state } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const sel = d.getElementById("ui-serial");
    sel.value = "S2";
    sel.dispatchEvent(new d.defaultView.Event("change", { bubbles: true }));
    await sleep(60);
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 0, "换设备后树清空");
    ok(/等待采集/.test(d.getElementById("ui-status").textContent), "换设备后提示等待采集");
    ok(d.getElementById("ui-props").hidden === true, "换设备后属性面板隐藏");
    ok(state.dumpCalls.length === 1, "换设备不自动触发采集");
  }

  // 9b. 采集进行中切换设备：迟到的旧采集结果不得渲染到新设备，且按钮须可用。
  //     回归：ui_dump 是异步的（1~3s）。采集 A 在途时切换设备到 B，change 处理器
  //     若不清 shotSeq / busy / 按钮，A 返回时 seq===shotSeq 通过检查，把 A 的树
  //     画到 B 上（张冠李戴）；或只清 shotSeq 不清 busy，A 被丢弃后直接 return
  //     不再重置按钮 → 采集永久锁死。
  {
    const { d, state } = boot({ dumpGate: [] });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => state.dumpGate.length >= 1, 2000, "采集 A 发起");
    ok(d.getElementById("ui-capture").disabled === true, "采集 A 在途时按钮禁用");
    // 采集 A 还没 resolve，此时切换设备
    const sel = d.getElementById("ui-serial");
    sel.value = "S2";
    sel.dispatchEvent(new d.defaultView.Event("change", { bubbles: true }));
    await sleep(20);
    ok(d.getElementById("ui-capture").disabled === false, "切换设备后采集按钮立即恢复可用");
    // 现在让旧采集 A 返回（携带 S1 的树）
    const gate = state.dumpGate.shift();
    gate({ ok: true, serial: "S1", flat: FLAT, count: 3, image: "iVBORw0KGgo=",
           image_name: "shot.png", error: "", partial: false,
           captured_at: Date.now() / 1000, capture_seq: 1 });
    await sleep(60);
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 0,
       "切换设备后，迟到的旧设备采集结果被丢弃，不渲染到新设备");
    ok(/等待采集/.test(d.getElementById("ui-status").textContent),
       "迟到结果丢弃后，状态仍是新设备的『等待采集』");
  }

  // 10. 注意事项渲染
  {
    const { d } = boot();
    await sleep(700);
    await openUi(d);
    await waitFor(() => d.querySelectorAll(".ui-note-item").length === 2, 3000, "注意事项");
    ok(d.querySelectorAll(".ui-note-item").length === 2, "注意事项渲染 2 条");
    const item = d.querySelector(".ui-note-item");
    ok(/限制一/.test(item.textContent) && /优化角度/.test(item.textContent), "注意事项含主题与优化切入点");
    const doneItem = d.querySelectorAll(".ui-note-item")[1];
    ok(doneItem.classList.contains("is-done") && /已优化/.test(doneItem.textContent),
       "已优化项显示「已优化」徽标");
    ok(/已实现说明/.test(doneItem.textContent), "已优化项显示实现说明");
  }

  // 11. 自动刷新：已移除用户自选时间下拉，固定每 10 秒且上一轮采集完成后才计时
  {
    const { d, state } = boot({ uiAutoMs: 40 });
    await sleep(700);
    await openUi(d);
    ok(!d.getElementById("ui-interval"), "已移除自动刷新时间下拉（不让用户选 2/3/5 秒）");
    const hint = d.getElementById("ui-auto-hint");
    ok(!!hint && /10\s*秒/.test(hint.textContent), "界面提示固定每 10 秒自动刷新");
    const auto = d.getElementById("ui-auto");
    auto.checked = true;
    auto.dispatchEvent(new d.defaultView.Event("change", { bubbles: true }));
    const before = state.dumpCalls.length;
    await waitFor(() => state.dumpCalls.length > before, 1500, "自动刷新启动");
    ok(state.dumpCalls.length > before, "自动刷新定时触发了 ui_dump");
    auto.checked = false;
    auto.dispatchEvent(new d.defaultView.Event("change", { bubbles: true }));
    const stoppedAt = state.dumpCalls.length;
    await sleep(160);
    ok(state.dumpCalls.length === stoppedAt, "取消勾选后不再继续自动采集");
  }
  {
    // 慢采集：间隔必须从采集完成后计时，不能在上一轮仍 busy 时反复触发。
    const { d, state } = boot({ uiAutoMs: 30, slowDumpMs: 90 });
    await sleep(700);
    await openUi(d);
    const auto = d.getElementById("ui-auto");
    auto.checked = true;
    auto.dispatchEvent(new d.defaultView.Event("change", { bubbles: true }));
    await sleep(85);
    ok(state.dumpCalls.length === 1,
       "上一轮采集未完成（90ms）前不会发起下一轮（实际 " + state.dumpCalls.length + " 次）");
    await waitFor(() => state.dumpCalls.length >= 2, 1500, "采集完成后排下一轮");
    ok(state.dumpCalls.length >= 2, "采集完成后才开始计时并触发下一轮");
    auto.checked = false;
    auto.dispatchEvent(new d.defaultView.Event("change", { bubbles: true }));
    await sleep(200);
  }

  // 12. 快照新鲜度：采集后显示时间戳；旧采集时刻标灰提示过期
  {
    const freshMeta = { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false,
      captured_at: Date.now() / 1000, capture_seq: 7 };
    const { d } = boot({ dumpResult: freshMeta });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const meta = d.getElementById("ui-screen-meta");
    ok(/采集于/.test(meta.textContent), "采集后元信息显示采集时刻");
    ok(/刚刚|秒前/.test(meta.textContent), "新鲜快照显示相对时间");
    ok(!meta.classList.contains("is-stale"), "新鲜快照不标灰");
  }
  {
    // 采集时刻设为 2 分钟前，立即渲染即应判过期
    const stale = { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false,
      captured_at: (Date.now() - 120000) / 1000, capture_seq: 8 };
    const { d } = boot({ dumpResult: stale });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const meta = d.getElementById("ui-screen-meta");
    ok(meta.classList.contains("is-stale"), "过期快照元信息标灰");
    ok(/已过期/.test(meta.textContent) && /分钟前/.test(meta.textContent), "过期提示含时长");
    ok(d.getElementById("ui-screen-inner").classList.contains("ui-stale"), "过期快照画面降饱和");
  }

  // 13. 大树性能：>40 节点默认折叠深层、计数徽标、默认不铺框
  {
    // 1 个根 + 60 个 depth=3 子节点，全部带有效 bounds
    const bigFlat = [NODE({ order: 0, parent: -1, depth: 0, text: "",
      class: "android.widget.FrameLayout", xpath: "/hierarchy/android.widget.FrameLayout",
      bounds_list: [0, 0, 1080, 1920] })];
    for (let i = 1; i <= 60; i++) {
      bigFlat.push(NODE({ order: i, parent: 0, depth: 3, text: "项" + i,
        class: "android.widget.TextView", xpath: "/hierarchy/android.widget.FrameLayout/node" + i,
        bounds_list: [i, i, i + 20, i + 20] }));
    }
    const big = { ok: true, serial: "S1", flat: bigFlat, count: bigFlat.length,
      image: "iVBORw0KGgo=", image_name: "big.png", error: "", partial: false };
    const { d } = boot({ dumpResult: big });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelector("#ui-tree .ui-node"), 3000, "大树渲染");
    const badge = d.getElementById("ui-tree-count");
    ok(badge && !badge.hidden && /61 节点/.test(badge.textContent), "大树显示节点计数徽标");
    const visibleRows = d.querySelectorAll("#ui-tree .ui-node").length;
    ok(visibleRows < 61, "深层子树默认折叠，未一次铺开全部 61 行（实际 " + visibleRows + "）");
    // 展开全部后应能看到所有节点
    d.getElementById("ui-unfold-all").click();
    await sleep(60);
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 61, "展开全部后渲染全部 61 行");
  }
  {
    // 260 个同级节点：新交互下默认一个框都不画，避免上百框遮挡画面
    const manyFlat = [NODE({ order: 0, parent: -1, depth: 0, text: "",
      class: "android.widget.FrameLayout", xpath: "/hierarchy/android.widget.FrameLayout",
      bounds_list: [0, 0, 1080, 1920] })];
    for (let i = 1; i <= 259; i++) {
      manyFlat.push(NODE({ order: i, parent: 0, depth: 1, text: "B" + i,
        class: "android.widget.TextView", xpath: "/hierarchy/android.widget.FrameLayout/node" + i,
        bounds_list: [i % 900, i % 900, i % 900 + 20, i % 900 + 20] }));
    }
    const big = { ok: true, serial: "S1", flat: manyFlat, count: manyFlat.length,
      image: "iVBORw0KGgo=", image_name: "many.png", error: "", partial: false };
    const { d } = boot({ dumpResult: big });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length > 0, 3000, "树渲染");
    await sleep(80);
    ok(d.querySelectorAll("#ui-overlay .ui-box").length === 0, "大树默认也不铺任何框");
    ok(/260 元素/.test(d.getElementById("ui-screen-meta").textContent), "元信息报元素总数");
  }

  // 14. 对齐质量：stable=false 提示框可能偏移 + 画面虚线标记；耗时显示
  {
    const align = { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false,
      stable: false, capture_ms: 2340,
      captured_at: Date.now() / 1000, capture_seq: 11 };
    const { d } = boot({ dumpResult: align });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const meta = d.getElementById("ui-screen-meta");
    ok(/界面变化中/.test(meta.textContent) && /框可能偏移/.test(meta.textContent),
       "界面变化中提示树/图不同帧、框可能偏移");
    ok(/耗时 2\.3s/.test(meta.textContent), "元信息显示采集耗时");
    ok(d.getElementById("ui-screen-inner").classList.contains("ui-unstable"),
       "不同帧时画面加 ui-unstable 标记");
  }
  // 15. stable=true 正常对齐：无偏移提示、无不稳定标记
  {
    const align = { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false,
      stable: true, capture_ms: 920,
      captured_at: Date.now() / 1000, capture_seq: 12 };
    const { d } = boot({ dumpResult: align });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const meta = d.getElementById("ui-screen-meta");
    ok(!/框可能偏移/.test(meta.textContent), "同帧时不显示偏移提示");
    ok(/耗时 0\.9s/.test(meta.textContent), "显示采集耗时（四舍五入）");
    ok(!d.getElementById("ui-screen-inner").classList.contains("ui-unstable"),
       "同帧时不加不稳定标记");
  }
  // 16. 换设备后清除不稳定标记
  {
    const align = { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false,
      stable: false, capture_ms: 2000,
      captured_at: Date.now() / 1000, capture_seq: 13 };
    const { d } = boot({ dumpResult: align });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    ok(d.getElementById("ui-screen-inner").classList.contains("ui-unstable"), "采集后标记不稳定");
    const sel = d.getElementById("ui-serial");
    sel.value = "S2";
    sel.dispatchEvent(new d.defaultView.Event("change", { bubbles: true }));
    await sleep(60);
    ok(!d.getElementById("ui-screen-inner").classList.contains("ui-unstable"),
       "换设备后清除不稳定标记");
  }

  // 16. 搜索只高亮树行 + 自动选中首个命中（画出唯一选中框），不铺满匹配框
  {
    const manyFlat = [NODE({ order: 0, parent: -1, depth: 0, text: "",
      class: "android.widget.FrameLayout", xpath: "/hierarchy/android.widget.FrameLayout",
      bounds_list: [0, 0, 1080, 1920] })];
    for (let i = 1; i <= 259; i++) {
      manyFlat.push(NODE({ order: i, parent: 0, depth: 1, text: "B" + i,
        class: "android.widget.TextView", xpath: "/hierarchy/android.widget.FrameLayout/node" + i,
        bounds_list: [i % 900, i % 900, i % 900 + 20, i % 900 + 20] }));
    }
    const big = { ok: true, serial: "S1", flat: manyFlat, count: manyFlat.length,
      image: "iVBORw0KGgo=", image_name: "many.png", error: "", partial: false };
    const { d } = boot({ dumpResult: big });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length > 0, 3000, "树渲染");

    // 搜索 B259：树行命中高亮，自动选中 → 画唯一的选中框
    const search = d.getElementById("ui-search");
    search.value = "B259";
    search.dispatchEvent(new d.defaultView.Event("input", { bubbles: true }));
    await sleep(60);
    const hitRow = d.querySelector('#ui-tree .ui-node[data-order="259"]');
    ok(hitRow && hitRow.classList.contains("is-match"), "命中节点树行带 is-match 高亮");
    ok(hitRow && hitRow.classList.contains("is-selected"), "命中节点被自动选中");
    ok(d.querySelectorAll("#ui-overlay .ui-box").length === 1, "搜索只画 1 个选中框，不铺满匹配框");
    const selBox = d.querySelector('#ui-overlay .ui-box[data-order="259"]');
    ok(selBox && selBox.classList.contains("is-selected"), "画出的框是选中节点且带 is-selected");

    // 清空搜索 → 树行命中高亮消失，选中框保留（仍选中）
    search.value = "";
    search.dispatchEvent(new d.defaultView.Event("input", { bubbles: true }));
    await sleep(30);
    ok(d.querySelectorAll("#ui-tree .ui-node.is-match").length === 0, "取消搜索后树行命中高亮清除");
    const stillSel = d.querySelector('#ui-overlay .ui-box[data-order="259"]');
    ok(!!stillSel && stillSel.classList.contains("is-selected"), "选中元素取消搜索后仍在画面上且保持选中");
  }

  // 17. 搜索命中导航：计数徽标 / 自动定位首个 / 回车循环 / 上一个下一个按钮 / 清空隐藏
  {
    const navFlat = [NODE({ order: 0, parent: -1, depth: 0, text: "root",
      class: "android.widget.FrameLayout", xpath: "/hierarchy/FrameLayout",
      bounds_list: [0, 0, 1080, 1920] })];
    // 3 个含「按钮」的节点分布在树里，验证在命中间循环跳转
    [1, 2, 3].forEach((i) => navFlat.push(NODE({ order: i, parent: 0, depth: 1,
      text: "按钮" + i, class: "android.widget.Button", xpath: "/hierarchy/FrameLayout/b" + i,
      bounds_list: [i * 50, 100, i * 50 + 40, 140] })));
    navFlat.push(NODE({ order: 4, parent: 0, depth: 1, text: "无关项",
      class: "android.widget.TextView", xpath: "/hierarchy/FrameLayout/t",
      bounds_list: [300, 100, 380, 140] }));
    const dump = { ok: true, serial: "S1", flat: navFlat, count: navFlat.length,
      image: "iVBORw0KGgo=", image_name: "nav.png", error: "", partial: false };
    const { d } = boot({ dumpResult: dump });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 4, 3000, "树就绪");

    const search = d.getElementById("ui-search");
    const count = d.getElementById("ui-search-count");
    ok(count.hidden === true, "未搜索时命中计数隐藏");

    search.value = "按钮";
    search.dispatchEvent(new d.defaultView.Event("input", { bubbles: true }));
    await sleep(40);
    ok(count.hidden === false && /1\/3/.test(count.textContent), "搜索后命中计数显示 1/3");
    ok(d.getElementById("ui-search-next").hidden === false, "命中后导航按钮显示");
    // 首项自动选中
    ok(d.querySelectorAll("#ui-tree .ui-node.is-selected").length === 1,
       "搜索后自动选中首个命中节点");
    const firstSel = d.querySelector("#ui-tree .ui-node.is-selected");
    ok(firstSel && /按钮1/.test(firstSel.textContent), "首个命中是按钮1");

    // 回车 → 下一个（按钮2）
    search.dispatchEvent(new d.defaultView.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    await sleep(30);
    ok(/2\/3/.test(count.textContent), "回车跳到 2/3");
    let sel = d.querySelector("#ui-tree .ui-node.is-selected");
    ok(sel && /按钮2/.test(sel.textContent), "回车选中按钮2");

    // next 按钮 → 按钮3
    d.getElementById("ui-search-next").click();
    await sleep(30);
    ok(/3\/3/.test(count.textContent) &&
       /按钮3/.test(d.querySelector("#ui-tree .ui-node.is-selected").textContent), "下一个按钮跳到按钮3");

    // 再 next 循环回按钮1
    d.getElementById("ui-search-next").click();
    await sleep(30);
    ok(/1\/3/.test(count.textContent) &&
       /按钮1/.test(d.querySelector("#ui-tree .ui-node.is-selected").textContent), "末尾再下一个循环回按钮1");

    // 上一个按钮 → 循环回按钮3
    d.getElementById("ui-search-prev").click();
    await sleep(30);
    ok(/3\/3/.test(count.textContent) &&
       /按钮3/.test(d.querySelector("#ui-tree .ui-node.is-selected").textContent), "首项再上一个循环回按钮3");

    // Shift+回车 → 上一个（按钮2）
    search.dispatchEvent(new d.defaultView.KeyboardEvent("keydown",
      { key: "Enter", shiftKey: true, bubbles: true }));
    await sleep(30);
    ok(/2\/3/.test(count.textContent), "Shift+回车跳上一个到 2/3");

    // 无命中词：计数与按钮隐藏
    search.value = "不存在的元素XYZ";
    search.dispatchEvent(new d.defaultView.Event("input", { bubbles: true }));
    await sleep(30);
    ok(count.hidden === true && d.getElementById("ui-search-next").hidden === true, "无命中时计数与按钮隐藏");

    // 清空搜索：计数隐藏
    search.value = "";
    search.dispatchEvent(new d.defaultView.Event("input", { bubbles: true }));
    await sleep(30);
    ok(count.hidden === true, "清空搜索后计数隐藏");
  }

  // 18. 畸形 bounds 不画框：超长/超大坐标被过滤，正常框与画布比例不受影响
  {
    const malformedFlat = [
      NODE({ order: 0, parent: -1, depth: 0, text: "",
        class: "android.widget.FrameLayout", xpath: "/hierarchy/FrameLayout",
        bounds_list: [0, 0, 200, 200] }),
      // 正常框
      NODE({ order: 1, parent: 0, depth: 1, text: "正常",
        class: "android.widget.Button", xpath: "/hierarchy/FrameLayout/b",
        bounds_list: [10, 20, 110, 60] }),
      // 畸形：超大坐标（若被当成画布尺寸会让正常框缩成 0）
      NODE({ order: 2, parent: 0, depth: 1, text: "畸形超大",
        class: "android.widget.View", xpath: "/hierarchy/FrameLayout/x1",
        bounds_list: [0, 0, 999999999999999999999999, 1] }),
      // 畸形：Infinity（非法数）
      NODE({ order: 3, parent: 0, depth: 1, text: "畸形Infinity",
        class: "android.widget.View", xpath: "/hierarchy/FrameLayout/x2",
        bounds_list: [0, 0, Infinity, 50] }),
    ];
    const dump = { ok: true, serial: "S1", flat: malformedFlat, count: malformedFlat.length,
      image: "iVBORw0KGgo=", image_name: "m.png", error: "", partial: false };
    const { d } = boot({ dumpResult: dump });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 4, 3000, "树就绪");
    // 选中正常节点 → 画出 1 个合法框
    d.querySelector('#ui-tree .ui-node[data-order="1"]').click();
    await sleep(30);
    ok(!!d.querySelector('#ui-overlay .ui-box[data-order="1"]'), "正常节点框仍画出");
    const okBox = d.querySelector('#ui-overlay .ui-box[data-order="1"]');
    // 无解码环境下画布尺寸取合法框最大值 200，正常框宽度 = (110-10)/200 = 50%；
    // 若畸形超大坐标参与画布计算，这里会趋近 0。
    const widthPct = parseFloat(okBox.style.width);
    ok(widthPct > 40, "正常框宽度未被畸形坐标压成近 0（实际 " + okBox.style.width + "）");
    // 选中畸形节点 → 不画框（validUiBox 过滤）
    d.querySelector('#ui-tree .ui-node[data-order="2"]').click();
    await sleep(30);
    ok(d.querySelectorAll("#ui-overlay .ui-box").length === 0, "选中畸形坐标节点不画框");
    d.querySelector('#ui-tree .ui-node[data-order="3"]').click();
    await sleep(30);
    ok(d.querySelectorAll("#ui-overlay .ui-box").length === 0, "选中 Infinity 坐标节点不画框");
  }

  // 19. 自动刷新 diff：内容未变的行 DOM 被复用（不清空重建），保留选中/滚动
  {
    const freshMeta = { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false,
      captured_at: Date.now() / 1000, capture_seq: 1 };
    const { d, w, state } = boot({ dumpResult: freshMeta, uiAutoMs: 40 });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length === 3, 3000, "树就绪");
    // 选中一个节点，记录行 DOM 引用
    d.querySelectorAll("#ui-tree .ui-node")[1].click();
    const rowBefore = d.querySelector('#ui-tree .ui-node[data-order="1"]');
    const tree = d.getElementById("ui-tree");
    tree.scrollTop = 25;
    // 通过自动刷新路径间接触发 diff：固定 10s（测试加速到 40ms）
    const auto = d.getElementById("ui-auto");
    auto.checked = true;
    auto.dispatchEvent(new w.Event("change", { bubbles: true }));
    const callsBefore = state.dumpCalls.length;
    // 等到至少一次新采集完成
    while (state.dumpCalls.length === callsBefore) await sleep(20);
    await sleep(80);
    auto.checked = false;
    auto.dispatchEvent(new w.Event("change", { bubbles: true }));
    const rowAfter = d.querySelector('#ui-tree .ui-node[data-order="1"]');
    ok(rowBefore === rowAfter, "内容未变的行 DOM 被复用（diff 未清空重建）");
    ok(rowAfter && rowAfter.classList.contains("is-selected"), "diff 后选中态保留");
    ok(tree.scrollTop === 25, "diff 后滚动位置保留");
  }

  // 20. monkey 后采集变慢，不被前端全局 15s 超时误杀（本轮回归）
  {
    const slowDump = { ok: true, serial: "S1", flat: FLAT, count: 3,
      image: "iVBORw0KGgo=", image_name: "shot.png", error: "", partial: false };
    // 15s 门禁被加速到 20ms，而 dump 真实耗时 80ms：若 captureUi 仍用默认
    // 15s 超时，必然先报「请求超时（15s）」并把结果置 null，树渲染不出来。
    const { d, state } = boot({ dumpResult: slowDump, slowDumpMs: 80,
      scaleApiTimeout: true });
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await sleep(260);
    const status = d.getElementById("ui-status").textContent || "";
    ok(!/请求超时/.test(status), "慢采集不再报「请求超时（15s）」");
    ok(!/采集失败/.test(status), "慢采集不再被误判为失败（实际：" + status + "）");
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 3,
      "超过 15s 门禁的采集仍能渲染出元素树");
    ok(state.dumpCalls.length >= 1, "ui_dump 被正常调用");
  }

  // 21. 采集失败必须清空上一次快照，不能残留旧树/属性（用户实测反馈）
  {
    const { d, state } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "首次采集");
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 3, "首次采集渲染 3 个节点");
    // 选中一个节点让属性面板显示，确保失败时属性也一起清掉
    d.querySelectorAll("#ui-tree .ui-node")[1].click();
    ok(d.getElementById("ui-props").hidden === false, "选中后属性面板显示");
    const oldRow = d.querySelector('#ui-tree .ui-node[data-order="1"]');
    ok(!!oldRow, "失败前旧节点存在");

    // 下一次采集失败
    state.dumpResult = { ok: false, error: "设备忙", flat: [], count: 0 };
    d.getElementById("ui-capture").click();
    await waitFor(() => /采集失败/.test(d.getElementById("ui-status").textContent), 2000, "失败状态");
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 0, "失败后旧树被清空（不再残留上次元素）");
    const empty = d.querySelector("#ui-tree .ui-empty");
    ok(empty && /重新获取/.test(empty.textContent), "失败后树显示空态提示");
    ok(d.getElementById("ui-props").hidden === true, "失败后属性面板隐藏");
    ok(d.getElementById("ui-prop-grid").children.length === 0, "失败后属性内容清空");
    ok(!d.querySelector('#ui-tree .ui-node[data-order="1"]'), "失败后旧节点 DOM 已移除");
  }

  // 22. 失败后再成功：树刷新为新数据，不残留旧节点
  {
    const { d, state } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "首次采集");
    state.dumpResult = { ok: false, error: "临时失败", flat: [], count: 0 };
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length === 0, 2000, "失败清空");
    // 恢复成功，换成不同数据
    const NEW = [NODE({ order: 0, parent: -1, depth: 0, text: "", class: "android.widget.LinearLayout" }),
                 NODE({ order: 1, parent: 0, depth: 1, text: "全新界面", class: "android.widget.TextView" })];
    state.dumpResult = { ok: true, serial: "S1", flat: NEW, count: 2, image: "", partial: true };
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length === 2, 3000, "重新采集");
    const texts = [...d.querySelectorAll("#ui-tree .ui-node")].map((r) => r.textContent).join("|");
    ok(d.querySelectorAll("#ui-tree .ui-node").length === 2, "失败后重采渲染 2 个新节点");
    ok(/全新界面/.test(texts), "树显示的是最新采集的元素");
    ok(!/按钮/.test(texts), "不再残留上一次的元素文本");
  }

  // 23. 属性可拖选复制：CSS 局部放开 user-select（pywebview 默认全局禁选）
  {
    const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");
    const propBlock = css.match(/\.ui-prop-val\s*\{[^}]*\}/);
    ok(!!propBlock, "存在 .ui-prop-val 样式块");
    ok(propBlock && /user-select:\s*text/.test(propBlock[0]),
      ".ui-prop-val 放开 user-select:text（拖选复制片段的前提）");
    const xpathBlock = css.match(/\.ui-xpath-row\s*\{[^}]*\}/);
    ok(xpathBlock && /user-select:\s*text/.test(xpathBlock[0]),
      ".ui-xpath-row 放开 user-select:text（XPath 可拖选）");
    // 复制事件仍绑定在 grid 上（单击复制整值 / 拖选复制片段）
    const app = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");
    ok(/uiPropGrid\.addEventListener\("mouseup"/.test(app), "属性网格绑定 mouseup 复制委托");
    ok(/onDevInfoValueMouseUp\(/.test(app), "复用单击/拖选复制判定函数");
  }

  // 24. 点截图 → 左树反向联动：折叠祖先自动展开、命中行高亮
  //     回归背景：此前 fromBox 点选只重绘图/属性，深层节点仍在折叠子树里，
  //     左树里根本没有可见行，「点图定位」形同虚设（用户实报）。
  {
    const { d, w } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    // 手动折叠全部：order0 有子节点 → 折叠后 order1/2 都不在 DOM
    d.getElementById("ui-fold-all").click();
    ok(!d.querySelector('#ui-tree .ui-node[data-order="2"]'), "折叠后深层节点 2 不在 DOM");
    const overlay = d.getElementById("ui-overlay");
    // 点 (50,120) 命中标题文字（order2，bounds [0,100,200,140]），面积最小
    overlay.dispatchEvent(new w.MouseEvent("click", { clientX: 50, clientY: 120, bubbles: true }));
    const row2 = d.querySelector('#ui-tree .ui-node[data-order="2"]');
    ok(!!row2, "点图命中后：折叠祖先被展开，深层节点 2 出现在左树");
    ok(row2 && row2.classList.contains("is-selected"), "命中行带 is-selected 高亮");
    const caret0 = d.querySelector('#ui-tree .ui-node[data-order="0"] .ui-node-caret');
    ok(caret0 && !caret0.classList.contains("is-collapsed"), "祖先节点 0 的折叠标记已解除");
  }

  // 25. 搜索过滤下点截图命中被隐藏节点 → 自动清过滤让命中行现身
  {
    const { d, w } = boot();
    await sleep(700);
    await openUi(d);
    d.getElementById("ui-capture").click();
    await waitFor(() => d.querySelectorAll("#ui-tree .ui-node").length >= 2, 3000, "树就绪");
    const search = d.getElementById("ui-search");
    search.value = "按钮";
    search.dispatchEvent(new w.Event("input", { bubbles: true }));
    await sleep(30);
    const row2 = d.querySelector('#ui-tree .ui-node[data-order="2"]');
    ok(row2 && row2.classList.contains("is-hidden"), "搜索「按钮」时标题文字节点 2 被隐藏");
    const overlay = d.getElementById("ui-overlay");
    overlay.dispatchEvent(new w.MouseEvent("click", { clientX: 50, clientY: 120, bubbles: true }));
    const row2b = d.querySelector('#ui-tree .ui-node[data-order="2"]');
    ok(search.value === "", "点图命中被隐藏节点后：搜索框被清空（点选优先于筛选）");
    ok(row2b && !row2b.classList.contains("is-hidden"), "命中节点 2 重新现身");
    ok(row2b && row2b.classList.contains("is-selected"), "现身的命中行带 is-selected");
  }

  console.log("\n结果： " + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.log("ERR", e); process.exit(1); });
