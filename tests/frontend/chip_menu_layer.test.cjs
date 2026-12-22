/* jsdom 前端测试：快捷命令卡的 ⋯ 菜单层叠 / 弹出方向 / 点击式交互
 *
 * 现场问题是「点了 ⋯ 之后菜单被下面的按钮压住」。根因不是 popup 的 z-index
 * 太小，而是它被困在 kebab 自己的层叠上下文里（kebab 一带 z-index 就自成一层，
 * popup 的 20 只在这一小层里比较）。所以修复要点落在「整张卡片抬层」上，
 * 这个文件把四件事钉住：
 *   1) CSS：卡片级 chip-menu-open / chip-menu-up 两条规则存在且数值正确，
 *      且**没有** :focus-within 显示规则（否则点击关闭后焦点维持显示的僵尸菜单）；
 *   2) 交互：点击 ⋯ 开合（toggle），不再 hover 弹出；点别处 / 点菜单项收起；
 *   3) 键盘：Tab 聚焦后 Enter/Space 开合、Esc 收起，且同样走抬层；
 *   4) 方向：下方空间不足时加 chip-menu-up（否则最后一行的菜单被滚动容器裁掉）。
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "frontend/css/app.css"), "utf8");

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
    await sleep(40);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}
const click = (win, el) => el.dispatchEvent(new win.Event("click", { bubbles: true }));
const keydown = (win, el, key) => el.dispatchEvent(
  new win.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));

// 三条用户自定义命令（非 builtin 才有 ⋯ 菜单）
const COMMANDS = [
  { id: "c1", name: "[PROJ_A] 云听-冷热启动时间", cmd: "adb shell echo 1", builtin: false },
  { id: "c2", name: "[PROJ_A] TOC-切U盘模式", cmd: "adb shell echo 2", builtin: false },
  { id: "c3", name: "[PROJ_A] TOB-切U盘模式", cmd: "adb shell echo 3", builtin: false },
];

function mkEnv() {
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/",
  });
  const { window } = dom;
  const calls = [];
  const pending = [
    { kind: "booted", payload: { version: "v-test", warnings: [], adb: "adb",
                                 commands: COMMANDS, settings: {} } },
    { kind: "devices", payload: { items: [
      { serial: "A1", model: "Pixel", ok: true, checked: true, state: "device" },
    ] } },
  ];
  const impl = {
    boot: () => Promise.resolve({ version: "v-test", warnings: [], adb: "adb",
                                  commands: COMMANDS, settings: {} }),
    take_events: () => Promise.resolve(pending.splice(0)),
    default_save_dir: () => Promise.resolve({ dir: "" }),
    save_settings: (patch) => { calls.push({ fn: "save_settings", args: [patch] }); return Promise.resolve({ ok: true }); },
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
}, 60000);

(async () => {
  console.log("[A] CSS：抬层与弹出方向规则；且无 :focus-within 显示规则");
  {
    ok(/\.cmd-chip\.chip-menu-open\s*\{[^}]*z-index\s*:\s*30/.test(css),
      "菜单展开时整张卡片抬到 z-index:30（不只抬 kebab）");
    ok(/\.cmd-chip\.chip-menu-up\s+\.chip-popup\s*\{[^}]*bottom\s*:\s*calc\(100% - 2px\)/.test(css),
      "空间不足时菜单改为贴卡片上沿弹出");
    const kebab = css.match(/\.cmd-chip \.chip-kebab \{[^}]*\}/);
    ok(kebab && !/z-index\s*:/.test(kebab[0]), "kebab 本体仍不设 z-index（不破坏原有修复）");
    ok(!/\.chip-kebab:focus-within\s+\.chip-popup/.test(css),
      "无 :focus-within 显示规则（否则点击关闭后焦点维持显示、抬层已撤 → 僵尸菜单）");
    ok(/\.cmd-chip \.chip-kebab\.is-open \.chip-popup\s*\{\s*display:\s*flex/.test(css),
      "显示完全由 .is-open 控制");
    ok(/\.cmd-chip \.chip-popup\s*\{[^}]*transform\s*:\s*translateX\(var\(--chip-menu-shift/.test(css),
      "菜单支持 --chip-menu-shift 横向平移避让边缘裁剪");
  }

  const env = mkEnv();
  const { window, doc } = env;
  doc.querySelector('.tab-btn[data-tab="cmd"]').click();
  const gotChips = await waitFor(() => doc.querySelectorAll(".cmd-chips .cmd-chip").length >= 3,
                                4000, "命令卡渲染");
  ok(gotChips, "三条自定义命令已渲染成卡片");

  const chip = doc.querySelectorAll(".cmd-chips .cmd-chip")[0];
  const kebab = chip && chip.querySelector(".chip-kebab");
  const popup = chip && chip.querySelector(".chip-popup");
  ok(!!kebab && !!popup, "卡片上有 ⋯ 与菜单节点");

  console.log("\n[B] 点击 ⋯ → 展开并抬层；再点 → 收起；点别处 / 点菜单项 → 撤销");
  {
    click(window, kebab);
    ok(kebab.classList.contains("is-open"), "点一下菜单展开");
    ok(chip.classList.contains("chip-menu-open"),
      "同时给**整张卡片**加 chip-menu-open（只抬 kebab 时 popup 出不了层叠上下文）");

    // 交互改为点击式：⋯ 自己 toggle。再点一次收起（与 hover 时代「只开不关」相反）。
    click(window, kebab);
    ok(!kebab.classList.contains("is-open"), "再点一次 ⋯ 收起菜单（点击式 toggle）");
    ok(!chip.classList.contains("chip-menu-open"), "收起时卡片撤掉抬层");

    click(window, kebab);
    ok(chip.classList.contains("chip-menu-open"), "第三次点击再次展开");
    click(window, doc.body);
    ok(!kebab.classList.contains("is-open"), "点空白处收起菜单");
    ok(!chip.classList.contains("chip-menu-open"), "收起时卡片撤掉抬层");

    click(window, kebab);
    ok(chip.classList.contains("chip-menu-open"), "再次展开仍会抬层");
    const item = popup.querySelector(".chip-popup-item");
    click(window, item);
    ok(!chip.classList.contains("chip-menu-open"),
      "点了菜单项（复制）后卡片也要撤掉抬层，否则一直压着别人");
  }

  console.log("\n[B2] 同一时刻只允许一张卡的菜单抬层");
  {
    const chips = doc.querySelectorAll(".cmd-chips .cmd-chip");
    const chip2 = chips[1], kebab2 = chip2.querySelector(".chip-kebab");
    click(window, kebab);
    ok(chip.classList.contains("chip-menu-open"), "卡 1 的菜单展开并抬层");
    click(window, kebab2);
    ok(chip2.classList.contains("chip-menu-open"), "点卡 2 的 ⋯：卡 2 展开并抬层");
    ok(!chip.classList.contains("chip-menu-open"), "卡 1 被自动收起（不许两张同时抬层）");
    click(window, doc.body);
    ok(!chip2.classList.contains("chip-menu-open"), "点空白处同样收起卡 2");
  }

  console.log("\n[B3] 键盘：聚焦本身不展开；Enter 展开、Esc 收起，且同样抬层");
  {
    kebab.focus();
    ok(!kebab.classList.contains("is-open"), "仅聚焦 ⋯ 不展开（点击/按键才显示）");
    keydown(window, kebab, "Enter");
    ok(kebab.classList.contains("is-open"), "Enter 展开菜单");
    ok(chip.classList.contains("chip-menu-open"), "键盘展开同样抬整卡");
    keydown(window, kebab, "Escape");
    ok(!kebab.classList.contains("is-open"), "Esc 收起菜单");
    ok(!chip.classList.contains("chip-menu-open"), "Esc 后撤掉抬层");
    keydown(window, kebab, " ");
    ok(kebab.classList.contains("is-open"), "空格同样展开");
    keydown(window, kebab, " ");
    ok(!kebab.classList.contains("is-open"), "再按空格收起（键盘 toggle）");
  }

  console.log("\n[C] 取消 hover：鼠标移入 / 移出都不改变菜单状态");
  {
    kebab.classList.remove("is-open");
    chip.classList.remove("chip-menu-open", "chip-menu-up");
    kebab.dispatchEvent(new window.Event("mouseenter", { bubbles: false }));
    await sleep(30);
    ok(!kebab.classList.contains("is-open"), "鼠标移入 ⋯ 不再展开（取消 hover）");
    ok(!chip.classList.contains("chip-menu-open"), "悬停不触发抬层");
    kebab.dispatchEvent(new window.Event("mouseleave", { bubbles: false }));
    await sleep(200);
    ok(!chip.classList.contains("chip-menu-open"), "鼠标移出也不影响（本就没开）");
  }

  console.log("\n[D] 弹出方向：下方放不下就向上弹");
  {
    kebab.classList.remove("is-open");
    chip.classList.remove("chip-menu-open", "chip-menu-up");
    click(window, kebab);
    ok(!chip.classList.contains("chip-menu-up"), "空间充足时向下弹");

    // 模拟「最后一行命令」：卡片贴到窗口底部，下方只剩 8px
    const saved = chip.getBoundingClientRect;
    chip.getBoundingClientRect = () => ({
      top: 740, bottom: 760, left: 0, right: 120, width: 120, height: 20,
    });
    click(window, kebab);   // 先关
    click(window, kebab);   // 再开，重新量方向
    ok(chip.classList.contains("chip-menu-up"),
      "卡片贴底时改为向上弹（否则菜单被 #cmd-groups 底边裁掉）");

    chip.getBoundingClientRect = saved;
    click(window, doc.body);
  }

  console.log("\n[E] 横向避让：短按钮贴左 / 右边缘时菜单不被裁成半截");
  {
    const saved = chip.getBoundingClientRect;
    // 贴左边缘：按钮很窄（40px），菜单 96px 默认右对齐会伸到左边界外
    chip.getBoundingClientRect = () => ({
      top: 100, bottom: 120, left: 0, right: 40, width: 40, height: 20,
    });
    click(window, kebab);
    ok(chip.style.getPropertyValue("--chip-menu-shift") === "58px",
      "贴左边缘时菜单右移 58px 留在可视区（实际 " +
      chip.style.getPropertyValue("--chip-menu-shift") + "）");
    click(window, kebab);
    ok(!chip.style.getPropertyValue("--chip-menu-shift"),
      "收起菜单后清除横向平移量");

    // 贴右边缘：菜单右沿超出视口 2px，向左收 6px（保留 4px 边距）
    chip.getBoundingClientRect = () => ({
      top: 100, bottom: 120, left: 984, right: 1024, width: 40, height: 20,
    });
    click(window, kebab);
    ok(chip.style.getPropertyValue("--chip-menu-shift") === "-6px",
      "贴右边缘时菜单左移 6px 不越界（实际 " +
      chip.style.getPropertyValue("--chip-menu-shift") + "）");

    // 空间充足时不平移
    chip.getBoundingClientRect = () => ({
      top: 100, bottom: 120, left: 400, right: 520, width: 120, height: 20,
    });
    click(window, kebab);   // 先关
    click(window, kebab);   // 再开重新量
    ok(!chip.style.getPropertyValue("--chip-menu-shift"),
      "远离边缘时不做横向平移");

    chip.getBoundingClientRect = saved;
    click(window, doc.body);
  }

  clearTimeout(watchdog);
  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  console.log("==============================================");
  process.exit(fail ? 1 : 0);
})();
