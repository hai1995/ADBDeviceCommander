/* jsdom 前端行为测试：Logcat 过滤预设（保存 / 应用 / 覆盖 / 删除 / 启动恢复）

   预设存的是**过滤表达式文本**（config.json 的 lc_presets，JSON 字符串），
   不存级别 / 仅异常。核心回归：
     * 保存当前表达式并在下拉里出现；
     * 切换预设立刻回填表达式；
     * 同名保存要二次确认，确认后覆盖而不是新增；
     * 删除要二次确认，删完落盘；
     * 重启后按配置恢复，且表达式与预设一致时下拉自动选上；
     * 手改表达式后下拉置空，避免「显示是预设 A、实际条件已变」；
     * 下拉不再有「（无）」占位项，改用尾部 clear-x 置空；过滤框 clear-x 清空表达式；
     * 过滤与预设都有值时点「存为预设」，保存后回显预设值。 */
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
    await sleep(40);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

// 记录所有 save_settings 的 patch：预设必须真的落盘，否则重启就丢
let savedPatches = [];

function mkEnv(settings, pidOfPids, withDevice) {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  let round = 0;
  window.pywebview = {
    api: new Proxy({}, {
      get(t, k) {
        if (k === "then") return undefined;
        return function () {
          if (k === "boot") return Promise.resolve({ ok: true });
          if (k === "logcat_pidof") {
            const nm = arguments[1];
            return Promise.resolve({ ok: true,
              pids: (pidOfPids && pidOfPids[nm]) || ["5417"] });
          }
          if (k === "logcat_packages") {
            return Promise.resolve({ ok: true,
              packages: ["com.demo.app", "com.other", "android"] });
          }
          if (k === "save_settings") {
            savedPatches.push(arguments[0] || {});
            return Promise.resolve({ ok: true });
          }
          if (k === "take_events") {
            let b = [];
            if (round === 0) {
              b = [{ kind: "booted", payload: {
                version: "v-test", warnings: [], commands: [],
                settings: settings || {},
              } }];
            } else if (round === 1 && withDevice) {
              b = [{ kind: "devices", payload: { items: [
                { serial: "A1", model: "Pixel", state: "device", ok: true, checked: true },
              ] } }];
            }
            round++;
            return Promise.resolve(b);
          }
          return Promise.resolve({ ok: true });
        };
      },
    }),
  };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  return { window, doc: window.document };
}

async function boot(settings, pidOfPids, withDevice) {
  savedPatches = [];
  const { window, doc } = mkEnv(settings, pidOfPids, withDevice);
  // 必须等 booted 事件真正被处理（顶部状态变成「已就绪」），否则断言会抢在
  // 配置恢复（含预设下拉分步加载）之前跑起来。
  await waitFor(() => doc.getElementById("pill").textContent === "已就绪",
                6000, "booted");
  // 分步加载：预设下拉（#lc-preset）属于 Logcat 页的数据，启动时**不**加载，
  // 切到 Logcat 页时才恢复。所以本文件的每个用例都要先切过去。
  switchTab(doc, "logcat");
  return { window, doc };
}

// 切到指定的主 tab（与用户点页签同一条路径：switchMainTab → prepareTab）
function switchTab(doc, key) {
  const btn = doc.querySelector('.tab-btn[data-tab="' + key + '"]');
  if (btn) btn.click();
}

function typeFilter(window, doc, kw) {
  const filter = doc.getElementById("lc-filter");
  filter.value = kw;
  filter.dispatchEvent(new window.Event("input", { bubbles: true }));
}
const click = (win, el) => el.dispatchEvent(new win.Event("click", { bubbles: true }));
const lastPresetPatch = () => {
  const list = savedPatches.filter((p) => Object.prototype.hasOwnProperty.call(p, "lc_presets"));
  return list.length ? JSON.parse(list[list.length - 1].lc_presets) : null;
};

(async () => {
  console.log("\n[1] 保存当前表达式为预设");
  {
    const { window, doc } = await boot({});
    const sel = doc.getElementById("lc-preset");
    const kw = "pkg:com.demo.app -tag:Noise";
    typeFilter(window, doc, kw);
    await sleep(420);          // 输入防抖 250ms
    doc.getElementById("lc-preset-save").click();
    const opened = await waitFor(
      () => !doc.getElementById("input-modal").classList.contains("hidden"), 3000, "名称弹窗");
    ok(opened, "点「存为预设」弹出名称输入框");
    doc.getElementById("input-field").value = "我的应用";
    doc.getElementById("input-yes").click();
    await waitFor(() => sel.options.length === 1, 2000, "预设出现在下拉");
    ok(sel.options.length === 1, "下拉里新增一条预设（无「（无）」占位项）", sel.options.length + " 项");
    ok(sel.options[0] && sel.options[0].textContent === "我的应用", "预设名称正确");
    const saved = lastPresetPatch();
    ok(saved && saved.length === 1 && saved[0].kw === kw,
       "表达式已落盘（save_settings.lc_presets）", JSON.stringify(saved));
    ok(doc.getElementById("lc-preset-del").disabled === false,
       "选中预设后「删除」按钮可用");
    ok(doc.getElementById("lc-preset-clear").hidden === false,
       "选中预设后预设 clear-x 出现");
    ok(doc.getElementById("lc-filter-clear").hidden === false,
       "过滤框有值时过滤 clear-x 出现");
  }

  console.log("\n[2] 切换预设 → 回填表达式");
  {
    const { window, doc } = await boot({
      lc_presets: JSON.stringify([{ name: "崩溃与错误", kw: "level:EF" }]),
    });
    const filter = doc.getElementById("lc-filter");
    filter.value = "";
    typeFilter(window, doc, "");
    await sleep(420);
    const sel = doc.getElementById("lc-preset");
    sel.value = "0";
    sel.dispatchEvent(new window.Event("change", { bubbles: true }));
    await sleep(80);
    ok(filter.value === "level:EF", "表达式被预设覆盖", filter.value);
    ok(sel.value === "0", "下拉仍停在刚选的预设");
  }

  console.log("\n[3] 同名保存需要确认，确认后覆盖而不是新增");
  {
    const { window, doc } = await boot({
      lc_presets: JSON.stringify([{ name: "我的应用", kw: "tag:A" }]),
    });
    typeFilter(window, doc, "tag:B");
    await sleep(420);
    doc.getElementById("lc-preset-save").click();
    await waitFor(() => !doc.getElementById("input-modal").classList.contains("hidden"), 2000, "名称弹窗");
    doc.getElementById("input-field").value = "我的应用";
    doc.getElementById("input-yes").click();
    const asked = await waitFor(
      () => !doc.getElementById("confirm-modal").classList.contains("hidden"), 2000, "覆盖确认");
    ok(asked, "同名保存弹出覆盖确认");
    doc.getElementById("confirm-yes").click();
    await waitFor(() => {
      const s = lastPresetPatch();
      return s && s.length === 1 && s[0].kw === "tag:B";
    }, 2000, "覆盖落盘");
    const saved = lastPresetPatch();
    ok(saved && saved.length === 1, "预设数量仍为 1（覆盖而非新增）", JSON.stringify(saved));
    ok(saved && saved[0].kw === "tag:B", "内容已更新为当前表达式");
  }

  console.log("\n[4] 删除预设需要确认，删完落盘");
  {
    const { window, doc } = await boot({
      lc_presets: JSON.stringify([{ name: "A", kw: "tag:A" }]),
    });
    const sel = doc.getElementById("lc-preset");
    sel.value = "0";
    sel.dispatchEvent(new window.Event("change", { bubbles: true }));
    await sleep(60);
    doc.getElementById("lc-preset-del").click();
    const asked = await waitFor(
      () => !doc.getElementById("confirm-modal").classList.contains("hidden"), 2000, "删除确认");
    ok(asked, "删除前弹出确认");
    doc.getElementById("confirm-yes").click();
    await waitFor(() => sel.options.length === 0, 2000, "预设被移除");
    ok(sel.options.length === 0, "下拉已清空（无占位项）", sel.options.length + " 项");
    ok((lastPresetPatch() || []).length === 0, "删除结果已落盘（空数组）",
       JSON.stringify(lastPresetPatch()));
    ok(doc.getElementById("lc-preset-del").disabled === true,
       "没有选中预设时「删除」按钮禁用");
    ok(doc.getElementById("lc-preset-clear").hidden === true,
       "无选中预设时预设 clear-x 隐藏");
  }

  console.log("\n[5] 启动恢复：表达式与预设一致时自动选中");
  {
    const { doc } = await boot({
      lc_keyword: "level:EF",
      lc_presets: JSON.stringify([{ name: "崩溃", kw: "level:EF" }]),
    });
    ok(doc.getElementById("lc-filter").value === "level:EF", "表达式按配置恢复");
    ok(doc.getElementById("lc-preset").value === "0", "下拉自动选上匹配的预设");
  }

  console.log("\n[6] 手改表达式后下拉退回「（无）」");
  {
    const { window, doc } = await boot({
      lc_keyword: "level:EF",
      lc_presets: JSON.stringify([{ name: "崩溃", kw: "level:EF" }]),
    });
    typeFilter(window, doc, "level:E");
    await sleep(420);
    ok(doc.getElementById("lc-preset").value === "", "与预设不一致时回到「（无）」");
    ok(doc.getElementById("lc-preset-del").disabled === true,
       "回到「（无）」后「删除」按钮禁用");
  }

  console.log("\n[7] clear-x：过滤框清空表达式 / 下拉置空选择");
  {
    const { window, doc } = await boot({
      lc_keyword: "tag:A",
      lc_presets: JSON.stringify([{ name: "崩溃", kw: "level:EF" }]),
    });
    const sel = doc.getElementById("lc-preset");
    const filter = doc.getElementById("lc-filter");
    const fClear = doc.getElementById("lc-filter-clear");
    const pClear = doc.getElementById("lc-preset-clear");
    ok(filter.value === "tag:A" && fClear.hidden === false, "过滤框有值时 clear-x 显示");
    // 点过滤框 clear-x：表达式清空并落盘，clear-x 随之隐藏
    click(window, fClear);
    await sleep(60);
    ok(filter.value === "", "过滤框 clear-x 置空表达式");
    ok(fClear.hidden === true, "清空后过滤 clear-x 隐藏");
    const kwPatch = savedPatches.filter((p) => Object.prototype.hasOwnProperty.call(p, "lc_keyword"));
    ok(kwPatch.length && kwPatch[kwPatch.length - 1].lc_keyword === "", "清空结果已落盘");

    // 选中预设后点下拉 clear-x：只置空选择，过滤框不受影响
    sel.value = "0";
    sel.dispatchEvent(new window.Event("change", { bubbles: true }));
    await sleep(60);
    ok(filter.value === "level:EF" && pClear.hidden === false, "选中预设后下拉 clear-x 显示");
    const before = filter.value;
    click(window, pClear);
    await sleep(60);
    ok(sel.value === "", "下拉 clear-x 置空选择");
    ok(pClear.hidden === true, "置空后下拉 clear-x 隐藏");
    ok(filter.value === before, "下拉 clear-x 不改变过滤框表达式");
    ok(doc.getElementById("lc-preset-del").disabled === true, "置空后「删除」按钮禁用");
  }

  console.log("\n[8] 过滤与预设都有值时存为预设 → 回显预设值");
  {
    const { window, doc } = await boot({
      lc_presets: JSON.stringify([{ name: "旧预设", kw: "tag:OLD" }]),
    });
    const sel = doc.getElementById("lc-preset");
    sel.value = "0";
    sel.dispatchEvent(new window.Event("change", { bubbles: true }));
    await sleep(60);
    // 此时过滤框与预设都有值；再手改过滤框并立刻存为预设
    typeFilter(window, doc, "tag:NEW -tag:Noise");
    await sleep(420);
    doc.getElementById("lc-preset-save").click();
    await waitFor(() => !doc.getElementById("input-modal").classList.contains("hidden"), 2000, "名称弹窗");
    doc.getElementById("input-field").value = "新预设";
    doc.getElementById("input-yes").click();
    await waitFor(() => sel.options.length === 2, 2000, "新预设出现");
    ok(doc.getElementById("lc-filter").value === "tag:NEW -tag:Noise",
       "保存后过滤框回显刚存预设的值", doc.getElementById("lc-filter").value);
    ok(sel.value === "1", "下拉选中刚保存的新预设");
    ok(doc.getElementById("lc-preset-clear").hidden === false, "回显后下拉 clear-x 显示");
  }

  // 设置级别：只保留 keep 数组里的值
  function setLevels(doc, keep) {
    doc.querySelectorAll("#lc-levels input[type=checkbox]").forEach((c) => {
      c.checked = keep.indexOf(c.value) >= 0;
    });
  }
  const checkedLevels = (doc) => Array.from(
    doc.querySelectorAll("#lc-levels input[type=checkbox]:checked")).map((c) => c.value);

  console.log("\n[9] 预设存储并恢复全部条件：级别 + 仅异常 + 关键词");
  {
    const { window, doc } = await boot({});
    setLevels(doc, ["E", "W"]);
    const exc = doc.getElementById("lc-only-exc");
    exc.checked = true;
    typeFilter(window, doc, "level:EF");
    await sleep(420);
    doc.getElementById("lc-preset-save").click();
    await waitFor(() => !doc.getElementById("input-modal").classList.contains("hidden"), 2000, "名称弹窗");
    doc.getElementById("input-field").value = "错误组合";
    doc.getElementById("input-yes").click();
    await waitFor(() => doc.getElementById("lc-preset").options.length === 1, 2000, "预设保存");
    const saved = lastPresetPatch();
    ok(saved && saved.length === 1, "预设已落盘");
    ok(saved[0].kw === "level:EF", "存了关键词");
    ok(saved[0].levels && saved[0].levels.slice().sort().join(",") === "E,W",
       "存了日志等级：" + JSON.stringify(saved[0].levels));
    ok(saved[0].onlyExc === true, "存了仅异常");

    // 改动当前全部条件
    setLevels(doc, ["V", "D", "I", "W", "E", "F"]);
    exc.checked = false;
    typeFilter(window, doc, "");
    await sleep(420);
    // 应用预设 → 全部恢复
    const sel = doc.getElementById("lc-preset");
    sel.value = "0";
    sel.dispatchEvent(new window.Event("change", { bubbles: true }));
    await sleep(80);
    ok(doc.getElementById("lc-filter").value === "level:EF", "恢复关键词");
    ok(checkedLevels(doc).slice().sort().join(",") === "E,W",
       "恢复日志等级：" + JSON.stringify(checkedLevels(doc)));
    ok(exc.checked === true, "恢复仅异常");
  }

  console.log("\n[10] 预设恢复按包 + 复合筛选（按包 AND 关键词）");
  {
    const { window, doc } = await boot({}, { "com.demo.app": ["5417"] }, true);
    const pkgItems = () => Array.from(doc.querySelectorAll("#lc-pkg-list .pkg-item"));
    const pkgLabel = () => doc.getElementById("lc-pkg-label").textContent;
    // 等设备事件被处理（lc-dev 显示序列号），再打开下拉触发按当前设备拉包列表
    await waitFor(() => doc.getElementById("lc-dev").textContent.indexOf("A1") >= 0,
                  3000, "设备就绪");
    click(window, doc.getElementById("lc-pkg"));
    await waitFor(() => pkgItems().length >= 1, 3000, "包列表填充");
    const target = pkgItems().find((o) => o.dataset.pkg === "com.demo.app");
    ok(!!target, "包列表含 com.demo.app");
    if (target) click(window, target);
    await waitFor(() => pkgLabel() === "com.demo.app", 3000, "选中包");
    // 填关键词
    typeFilter(window, doc, "VelocityTracker");
    await sleep(420);
    // 存为预设
    doc.getElementById("lc-preset-save").click();
    await waitFor(() => !doc.getElementById("input-modal").classList.contains("hidden"), 2000, "名称弹窗");
    doc.getElementById("input-field").value = "埋点+ velocity";
    doc.getElementById("input-yes").click();
    await waitFor(() => doc.getElementById("lc-preset").options.length === 1, 2000, "预设保存");
    const saved = lastPresetPatch();
    ok(saved[0].pkg === "com.demo.app", "预设存了选中的包名：" + saved[0].pkg);
    ok(saved[0].kw === "VelocityTracker", "预设同时存了关键词");

    // 清掉当前条件
    click(window, doc.getElementById("lc-pkg-clear"));
    typeFilter(window, doc, "");
    await sleep(420);
    ok(pkgLabel() === "（全部）" && doc.getElementById("lc-filter").value === "",
       "当前条件已清空");

    // 应用预设 → 按包 + 关键词都恢复，形成复合筛选
    const sel = doc.getElementById("lc-preset");
    sel.value = "0";
    sel.dispatchEvent(new window.Event("change", { bubbles: true }));
    await waitFor(() => pkgLabel() === "com.demo.app", 3000, "恢复按包");
    ok(doc.getElementById("lc-filter").value === "VelocityTracker",
       "恢复关键词，按包仍选中（复合 AND）：" + doc.getElementById("lc-filter").value);
    ok(pkgLabel() === "com.demo.app" && doc.getElementById("lc-pkg").classList.contains("is-set"),
       "按包维度随预设恢复");
  }

  console.log("\n[11] 直接敲键盘时过滤框 clear-x 即时显隐（不依赖预设/右键/防抖）");
  {
    const { window, doc } = await boot({});
    const filter = doc.getElementById("lc-filter");
    const fClear = doc.getElementById("lc-filter-clear");
    ok(fClear.hidden === true, "空表达式时 clear-x 隐藏");
    // 直接输入后立刻检查（不等防抖、不点任何按钮）——这条路径此前漏了同步，
    // 正是「过滤框有内容却看不到 ×」的根因
    typeFilter(window, doc, "data");
    ok(fClear.hidden === false, "直接输入后 clear-x 立即出现（不等防抖）");
    // 直接删空后立刻检查：× 要马上消失，不能拖到防抖末尾
    typeFilter(window, doc, "");
    ok(fClear.hidden === true, "删空后 clear-x 立即隐藏（不等防抖）");
    // 回归：input handler 其余逻辑（防抖末尾落盘）未被破坏
    typeFilter(window, doc, "abc");
    await sleep(420);
    const kwPatch = savedPatches.filter((p) => Object.prototype.hasOwnProperty.call(p, "lc_keyword"));
    ok(kwPatch.length && kwPatch[kwPatch.length - 1].lc_keyword === "abc", "输入仍按防抖落盘");
  }

  console.log("\n" + "=".repeat(46));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
