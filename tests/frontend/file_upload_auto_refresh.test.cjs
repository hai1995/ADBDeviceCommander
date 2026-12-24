/* jsdom 回归：手动选择上传完成后，自动刷新当前路径下的文件列表。

   用户反馈：「文件区手动选择上传，待上传完毕后，列表没有自动刷新」。
   后端虽有 0.4s 合并刷新，但尾斜杠目录比对、ADB 重启窗口等场景会静默跳过；
   因此前端在收到 file_upload 的 done 事件后主动补一次去抖刷新，并校验目标
   目录与当前浏览目录一致，避免打断用户已切走的浏览。

   锁定：
     [1] 上传 done → 自动调一次 file_list(当前设备, 当前路径)，并把后端回推的
         最新条目渲染到列表；
     [2] 同批多个文件连续 done → 去抖合并，只发一次 file_list；
     [3] 用户已切走目录 → 不自动刷新，不把他弹回上传目录；
     [4] failed / cancelled 不触发完成刷新；
     [5] 当前目录带尾斜杠（/sdcard/）与上传目录归一化后仍一致，照常刷新。 */
const fs = require("fs");
const path = require("path");
const { JSDOM, VirtualConsole } = require("jsdom");

const ROOT = path.join(__dirname, "..", "..");
const html = fs.readFileSync(path.join(ROOT, "frontend/index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

let pass = 0, fail = 0;
function ok(c, n) {
  if (c) { pass++; console.log("  ✓ " + n); }
  else { fail++; console.log("  ✗ " + n); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 3000, label = "") {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    let v = false; try { v = !!fn(); } catch (e) { v = false; }
    if (v) return true;
    await sleep(20);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

async function boot() {
  const vc = new VirtualConsole();
  const jsdomErrors = [];
  vc.on("jsdomError", (e) => jsdomErrors.push(e));
  const dom = new JSDOM(html, {
    runScripts: "outside-only", pretendToBeVisual: true,
    url: "http://localhost/", virtualConsole: vc,
  });
  const { window } = dom;
  const queue = [
    { kind: "booted", payload: { version: "v-test", warnings: [], commands: [] } },
    { kind: "devices", payload: { items: [{ serial: "A1", ok: true, checked: true }] } },
    { kind: "file", payload: { serial: "A1", path: "/sdcard", entries: [] } },
  ];
  const calls = [];
  const apiStub = new Proxy({}, {
    get(t, k) {
      if (k === "then") return undefined;
      return function (...args) {
        calls.push({ fn: String(k), args });
        if (k === "boot") return Promise.resolve({ version: "v-test", warnings: [], commands: [] });
        if (k === "take_events") return Promise.resolve(queue.splice(0, queue.length));
        if (k === "file_upload_pick") return Promise.resolve({
          ok: true,
          items: [{ task_id: "p1", path: "/data/a.apk", name: "a.apk",
                    size: 10, remote: "/sdcard/a.apk" }],
        });
        return Promise.resolve({ ok: true });
      };
    },
  });
  window.pywebview = { api: apiStub };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  await sleep(500);
  return { window, calls, queue, jsdomErrors };
}

function pickUpload(window) {
  window.document.getElementById("file-upload-btn")
    .dispatchEvent(new window.Event("click", { bubbles: true }));
}
function fire(window, queue, kind, payload) {
  queue.push({ kind, payload });
}
const refreshes = (calls) => calls.filter((c) => c.fn === "file_list");

(async () => {
  console.log("\n[1] 手动上传 done → 自动刷新当前路径，并渲染最新设备文件");
  {
    const { window, calls, queue, jsdomErrors } = await boot();
    const doc = window.document;
    pickUpload(window);
    await waitFor(() => calls.some((c) => c.fn === "file_upload_pick"), 3000, "pick");
    await waitFor(() => doc.querySelector('#upload-queue-list [data-task="p1"]'), 3000, "row");
    const before = refreshes(calls).length;

    fire(window, queue, "file_upload", { task_id: "p1", status: "done", percent: 100,
                                         name: "a.apk", remote: "/sdcard/a.apk", serial: "A1" });
    ok(await waitFor(() => refreshes(calls).length > before, 2500, "auto file_list"),
       "done 事件后自动调用 file_list 刷新当前路径");
    const r = refreshes(calls).slice(before)[0];
    ok(r && r.args[0] === "A1" && r.args[1] === "/sdcard",
       "刷新参数正确：" + JSON.stringify(r && r.args));

    // 后端合并刷新回推最新条目 → 列表应出现新上传的文件
    fire(window, queue, "file", { serial: "A1", path: "/sdcard",
      entries: [{ name: "a.apk", path: "/sdcard/a.apk", is_dir: false, size: 10 }] });
    ok(await waitFor(() => /a\.apk/.test(doc.getElementById("file-body").textContent), 2500, "entry"),
       "最新设备文件条目出现在列表区域");
    ok(jsdomErrors.length === 0, "无未捕获异常");
    window.close();
  }

  console.log("\n[2] 同批三个文件连续 done → 只发一次 file_list（去抖合并）");
  {
    const { window, calls, queue } = await boot();
    const doc = window.document;
    pickUpload(window);
    await waitFor(() => calls.some((c) => c.fn === "file_upload_pick"), 3000, "pick");
    await waitFor(() => doc.querySelector('#upload-queue-list [data-task="p1"]'), 3000, "row");
    const before = refreshes(calls).length;
    ["p1", "p2", "p3"].forEach((id) => fire(window, queue, "file_upload",
      { task_id: id, status: "done", percent: 100, name: id + ".bin",
        remote: "/sdcard/" + id + ".bin", serial: "A1" }));
    await sleep(700);
    const added = refreshes(calls).length - before;
    ok(added === 1, "三次 done 合并为一次自动刷新（实际 " + added + " 次）");
    window.close();
  }

  console.log("\n[3] 用户已切走目录 → 不自动刷新，不弹回上传目录");
  {
    const { window, calls, queue } = await boot();
    const doc = window.document;
    // 用户切到子目录
    fire(window, queue, "file", { serial: "A1", path: "/sdcard/Sub", entries: [] });
    await waitFor(() => doc.getElementById("file-path").value === "/sdcard/Sub", 2000, "cd");
    pickUpload(window);
    await waitFor(() => calls.some((c) => c.fn === "file_upload_pick"), 3000, "pick");
    await waitFor(() => doc.querySelector('#upload-queue-list [data-task="p1"]'), 3000, "row");
    const before = refreshes(calls).length;
    fire(window, queue, "file_upload", { task_id: "p1", status: "done", percent: 100,
                                         name: "a.apk", remote: "/sdcard/a.apk", serial: "A1" });
    await sleep(650);
    ok(refreshes(calls).length === before, "切走后 done 不触发自动刷新");
    ok(doc.getElementById("file-path").value === "/sdcard/Sub", "当前浏览目录保持不变");
    window.close();
  }

  console.log("\n[4] failed / cancelled 不触发完成刷新");
  {
    const { window, calls, queue } = await boot();
    const doc = window.document;
    pickUpload(window);
    await waitFor(() => doc.querySelector('#upload-queue-list [data-task="p1"]'), 3000, "row");
    const before = refreshes(calls).length;
    fire(window, queue, "file_upload", { task_id: "p1", status: "failed",
                                         error: "offline", name: "a.apk",
                                         remote: "/sdcard/a.apk", serial: "A1" });
    fire(window, queue, "file_upload", { task_id: "p1", status: "cancelled",
                                         name: "a.apk", remote: "/sdcard/a.apk", serial: "A1" });
    await sleep(650);
    ok(refreshes(calls).length === before, "失败与取消都不误触自动刷新");
    window.close();
  }

  console.log("\n[5] 目录带尾斜杠（/sdcard/）归一化后仍自动刷新");
  {
    const { window, calls, queue } = await boot();
    const doc = window.document;
    fire(window, queue, "file", { serial: "A1", path: "/sdcard/", entries: [] });
    await waitFor(() => doc.getElementById("file-path").value === "/sdcard/", 2000, "slash dir");
    pickUpload(window);
    await waitFor(() => doc.querySelector('#upload-queue-list [data-task="p1"]'), 3000, "row");
    const before = refreshes(calls).length;
    fire(window, queue, "file_upload", { task_id: "p1", status: "done", percent: 100,
                                         name: "a.apk", remote: "/sdcard/a.apk", serial: "A1" });
    ok(await waitFor(() => refreshes(calls).length > before, 2500, "auto file_list slash"),
       "尾斜杠目录不阻断自动刷新（实际参数：" +
       JSON.stringify(refreshes(calls).slice(before)[0] && refreshes(calls).slice(before)[0].args) + "）");
    window.close();
  }

  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})().catch((e) => {
  console.error("测试异常：", (e && e.stack) || e);
  process.exit(1);
});
