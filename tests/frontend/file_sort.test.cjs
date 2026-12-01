/* jsdom 前端行为测试：文件页「表头列排序」。
   验证：点列头按大小/名称/日期排序；同列再点切升序/降序；
   「..」恒在顶部、目录恒在文件前；排序保留批量勾选状态；
   表头 aria-sort / ▲▼ 指示器随排序更新；排序不重新请求后端。 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

process.on("unhandledRejection", () => {});

let pass = 0, fail = 0;
function ok(c, n) {
  if (c) { pass++; console.log("  ✓ " + n); }
  else { fail++; console.log("  ✗ " + n); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function boot(events) {
  const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost/" });
  const { window } = dom;
  const queue = events.slice();
  const calls = [];
  const apiStub = new Proxy({}, {
    get(t, k) {
      if (k === "then") return undefined;
      return function (...args) {
        calls.push({ fn: String(k), args });
        if (k === "boot") return Promise.resolve({ version: "v-test", warnings: [], commands: [], adb: "/usr/bin/adb", save_dir: "/tmp" });
        if (k === "take_events") return Promise.resolve(queue.splice(0, queue.length));
        if (k === "window_toggle_max") return Promise.resolve({ max: true });
        return Promise.resolve({ ok: true });
      };
    },
  });
  window.pywebview = { api: apiStub };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  await sleep(600);
  return { window, calls };
}

function names(doc) {
  return Array.from(doc.querySelectorAll("#file-body tr")).map((tr) => tr.dataset.name);
}
function clickSort(doc, window, key) {
  const th = doc.querySelector('.file-table th[data-sort="' + key + '"]');
  th.dispatchEvent(new window.Event("click", { bubbles: true }));
}

(async () => {
  const filePayload = {
    kind: "file",
    payload: {
      serial: "A1", path: "/",
      // 后端 file_service 默认序：目录在前、名称升序（前端 key=null 时原样保留）
      entries: [
        { name: "..", is_dir: true },
        { name: "adir", is_dir: true, size: 0, date: "2020-01-01", perm: "drwxr-xr-x" },
        { name: "asmall.txt", is_dir: false, size: 10, date: "2025-06-01", perm: "-rw-------" },
        { name: "bmid.log", is_dir: false, size: 100, date: "2023-03-01", perm: "-rw-r--r--" },
        { name: "zbig.bin", is_dir: false, size: 9000, date: "2024-01-01", perm: "-rw-r--r--" },
      ],
    },
  };

  console.log("\n[A] 默认序：后端原样（目录在前、父目录顶部）");
  {
    const { window } = await boot([
      { kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
      { kind: "devices", payload: { items: [{ serial: "A1", ok: true, checked: true }] } },
      filePayload,
    ]);
    const doc = window.document;
    const n = names(doc);
    ok(n[0] === "..", "默认序：.. 在顶部");
    ok(n[1] === "adir", "默认序：目录 adir 排在文件之前");
  }

  console.log("\n[B] 按大小排序：升序 → 降序，.. 恒顶、目录恒在文件前");
  {
    const { window, calls } = await boot([
      { kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
      { kind: "devices", payload: { items: [{ serial: "A1", ok: true, checked: true }] } },
      filePayload,
    ]);
    const doc = window.document;
    const listBefore = calls.filter((c) => c.fn === "file_list").length;

    clickSort(doc, window, "size");
    let n = names(doc);
    ok(n[0] === "..", "按大小升序：.. 仍在顶部");
    ok(n[1] === "adir", "按大小升序：目录 adir 仍在文件之前");
    ok(n.slice(2).join(",") === "asmall.txt,bmid.log,zbig.bin", "文件大小升序：10 / 100 / 9000（实际 " + n.slice(2).join(",") + "）");
    ok(doc.querySelector('th[data-sort="size"]').getAttribute("aria-sort") === "ascending", "升序时 aria-sort=ascending");
    ok(doc.querySelector('th[data-sort="size"] .sort-ind').textContent === "▲", "升序显示 ▲");

    clickSort(doc, window, "size");
    n = names(doc);
    ok(n[0] === ".." && n[1] === "adir", "按大小降序：.. 与目录仍在前");
    ok(n.slice(2).join(",") === "zbig.bin,bmid.log,asmall.txt", "文件大小降序：9000 / 100 / 10（实际 " + n.slice(2).join(",") + "）");
    ok(doc.querySelector('th[data-sort="size"]').getAttribute("aria-sort") === "descending", "降序时 aria-sort=descending");
    ok(doc.querySelector('th[data-sort="size"] .sort-ind').textContent === "▼", "降序显示 ▼");

    const listAfter = calls.filter((c) => c.fn === "file_list").length;
    ok(listAfter === listBefore, "排序不触发后端 file_list 重新请求");
  }

  console.log("\n[C] 按名称排序 + 换列默认升序 + 指示器互斥");
  {
    const { window } = await boot([
      { kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
      { kind: "devices", payload: { items: [{ serial: "A1", ok: true, checked: true }] } },
      filePayload,
    ]);
    const doc = window.document;
    clickSort(doc, window, "size");
    clickSort(doc, window, "size"); // size 降序
    clickSort(doc, window, "name"); // 换列 → 默认升序
    const n = names(doc);
    ok(n.slice(2).join(",") === "asmall.txt,bmid.log,zbig.bin", "换到名称列默认升序（实际 " + n.slice(2).join(",") + "）");
    ok(doc.querySelector('th[data-sort="name"]').getAttribute("aria-sort") === "ascending", "名称列变为升序");
    ok(doc.querySelector('th[data-sort="size"]').getAttribute("aria-sort") === "none", "切列后大小列指示器复位为 none");
    ok(doc.querySelector('th[data-sort="size"] .sort-ind').textContent === "", "切列后大小列 ▲▼ 清空");
  }

  console.log("\n[D] 排序保留批量勾选状态（移动 DOM 行而非重建）");
  {
    const { window } = await boot([
      { kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
      { kind: "devices", payload: { items: [{ serial: "A1", ok: true, checked: true }] } },
      filePayload,
    ]);
    const doc = window.document;
    const cb = Array.from(doc.querySelectorAll("#file-body .file-check")).find((c) => c.value.endsWith("zbig.bin"));
    cb.checked = true;
    cb.dispatchEvent(new window.Event("change"));
    ok(/已选 1/.test(doc.getElementById("file-sel-count").textContent), "排序前已勾选 zbig.bin（计数 1）");
    clickSort(doc, window, "size");
    const cb2 = Array.from(doc.querySelectorAll("#file-body .file-check")).find((c) => c.value.endsWith("zbig.bin"));
    ok(cb2 && cb2.checked, "按大小排序后 zbig.bin 仍保持勾选");
    ok(/已选 1/.test(doc.getElementById("file-sel-count").textContent), "排序后计数仍为 1");
  }

  console.log("\n[E] 键盘可达：回车/空格触发排序");
  {
    const { window } = await boot([
      { kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
      { kind: "devices", payload: { items: [{ serial: "A1", ok: true, checked: true }] } },
      filePayload,
    ]);
    const doc = window.document;
    const th = doc.querySelector('th[data-sort="date"]');
    th.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    ok(th.getAttribute("aria-sort") === "ascending", "回车触发日期列升序");
    th.dispatchEvent(new window.KeyboardEvent("keydown", { key: " ", bubbles: true }));
    ok(th.getAttribute("aria-sort") === "descending", "空格触发日期列切降序");
  }

  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})();
