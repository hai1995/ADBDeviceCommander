/* jsdom 回归：批量拖动上传不得卡死窗口。

   现场：用户拖入一批文件后整个程序无响应。根因有三：
     [1] window/document 层没有任何 dragover/drop 默认行为拦截。WebView2 对未
         preventDefault 的外部文件拖放会走系统默认动作（导航 / 打开二进制），
         落点不在文件区时窗口像卡死甚至页面被替换；
     [2] uploadFiles 对每个文件立即起一条 submitUpload，N 个文件 = N 个并发
         FileReader + N 个大 base64 过桥请求，WebView2 的 JS/桥线程被打满；
     [3] 每个任务入队都 setUploadTask → renderUploadQueue 全量重建 DOM，
         批量入队在 drop 回调里同步 O(N²) 阻塞主线程。

   锁定：
     [1] window 层 dragover / drop 对 Files 一律 defaultPrevented；
     [2] 落在文件区之外的 drop 不上传，只提示；
     [3] 批量 120 文件：drop 同步耗时 < 250ms，且分片桥接调用严格串行（并发 ≤1）；
     [4] 分片降到 1MB（2.5MB → 3 片，index 0/1/2）；
     [5] 排队中的任务被取消后不会被上传。 */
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
async function waitFor(fn, ms = 4000, label = "") {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    let v = false; try { v = !!fn(); } catch (e) { v = false; }
    if (v) return true;
    await sleep(20);
  }
  console.log("    (waitFor 超时: " + label + ")");
  return false;
}

function makeReader() {
  return function () {
    function FakeReader() {
      this.onload = null; this.onerror = null; this.error = null; this.result = null;
    }
    FakeReader.prototype.readAsDataURL = function () {
      setTimeout(() => {
        this.result = "data:application/octet-stream;base64,aGVsbG8=";
        if (this.onload) this.onload();
      }, 2);
    };
    return FakeReader;
  };
}

/* opts.delayMs 模拟后端分片桥接耗时，用来精确测量并发度。 */
async function boot(opts = {}) {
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
  let inFlight = 0, maxInFlight = 0;
  const apiStub = new Proxy({}, {
    get(t, k) {
      if (k === "then") return undefined;
      return function (...args) {
        calls.push({ fn: String(k), args });
        if (k === "boot") return Promise.resolve({ version: "v-test", warnings: [], commands: [] });
        if (k === "take_events") return Promise.resolve(queue.splice(0, queue.length));
        if (k === "file_upload_chunk" && opts.delayMs) {
          inFlight += 1;
          maxInFlight = Math.max(maxInFlight, inFlight);
          return new Promise((r) => setTimeout(() => { inFlight -= 1; r({ ok: true, next: 1 }); }, opts.delayMs));
        }
        return Promise.resolve({ ok: true });
      };
    },
  });
  window.pywebview = { api: apiStub };
  window.FileReader = makeReader()();
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  await sleep(500);
  return { window, calls, jsdomErrors, getMaxInFlight: () => maxInFlight };
}

function fireDrag(window, type, target) {
  const ev = new window.Event(type, { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "dataTransfer", {
    value: { types: ["Files"], files: [], dropEffect: "none" }, configurable: true,
  });
  target.dispatchEvent(ev);
  return ev;
}
function dropFiles(window, files, target) {
  const dz = target || window.document.getElementById("file-table-wrap");
  const ev = new window.Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "dataTransfer", {
    value: { files, types: ["Files"], dropEffect: "none" }, configurable: true,
  });
  dz.dispatchEvent(ev);
  return ev;
}
const mkFile = (name, size) => ({
  name, size, slice: (a, b) => ({ size: Math.min(b - a, size - a) }),
});
const statusText = (doc) => doc.getElementById("status-ticker").textContent || "";

(async () => {
  console.log("\n[1] window 层拦截拖拽默认行为，防止 WebView2 原生拖放把窗口顶死");
  {
    const { window, calls, jsdomErrors } = await boot();
    const over = fireDrag(window, "dragover", window.document.body);
    const drop = fireDrag(window, "drop", window.document.body);
    ok(over.defaultPrevented === true, "窗口任意位置的 dragover 已 preventDefault");
    ok(drop.defaultPrevented === true, "窗口任意位置的 drop 已 preventDefault");
    await sleep(400);  // 顶栏跑马灯有 220ms 刷新节流
    ok(!calls.some((c) => c.fn === "file_upload_chunk"), "文件区外松手不发起上传");
    const hint = statusText(window.document) +
      (window.document.getElementById("status") || {}).textContent + "";
    ok(/拖到|文件管理/.test(hint), "文件区外松手给出明确提示");
    ok(jsdomErrors.length === 0, "无未捕获异常");
    window.close();
  }

  console.log("\n[2] 批量拖入 120 文件：drop 同步返回且分片桥接严格串行");
  {
    const { window, calls, getMaxInFlight, jsdomErrors } = await boot({ delayMs: 12 });
    const N = 120;
    const files = Array.from({ length: N }, (_, i) => mkFile("f" + i + ".bin", 1.5 * 1024 * 1024));
    const t0 = Date.now();
    dropFiles(window, files);
    const syncMs = Date.now() - t0;
    ok(syncMs < 250, "drop 回调同步耗时 <250ms（实测 " + syncMs + "ms，修复前 >1000ms）");
    const rows = (window.document.getElementById("upload-queue-list") || {}).children || [];
    ok(rows.length === N, "120 个任务全部入队（实际 " + rows.length + "）");
    await waitFor(() => calls.filter((c) => c.fn === "file_upload_chunk").length >= 1, 2000, "first chunk");
    await sleep(400);
    ok(getMaxInFlight() <= 1, "同一时刻最多 1 条分片桥接在途（实测峰值 " + getMaxInFlight() + "）");
    const queued = Array.from(rows).filter((r) => /排队中/.test(r.textContent)).length;
    ok(queued > 0, "其余任务显示「排队中」，用户看得到进度状态（实际 " + queued + "）");
    ok(jsdomErrors.length === 0, "无未捕获异常");
    window.close();
  }

  console.log("\n[3] 分片 1MB：2.5MB 文件切成 3 片按序发送");
  {
    const { window, calls } = await boot();
    dropFiles(window, [mkFile("mid.dat", 2.5 * 1024 * 1024)]);
    await waitFor(() => calls.filter((c) => c.fn === "file_upload_chunk").length >= 3, 3000, "3 chunks");
    const chunks = calls.filter((c) => c.fn === "file_upload_chunk");
    ok(chunks.length === 3, "恰好 3 片（实际 " + chunks.length + "）");
    ok(chunks[0].args[5] === 3 && chunks[2].args[5] === 3, "total=3 一致");
    ok(chunks.map((c) => c.args[4]).join(",") === "0,1,2", "index 依次 0,1,2");
    window.close();
  }

  console.log("\n[4] 排队中的任务被取消后不会上传");
  {
    const { window, calls } = await boot({ delayMs: 40 });
    const files = [mkFile("a.bin", 1.5 * 1024 * 1024), mkFile("b.bin", 1.5 * 1024 * 1024)];
    dropFiles(window, files);
    await waitFor(() => calls.some((c) => c.fn === "file_upload_chunk"), 2000, "first started");
    const rows = window.document.getElementById("upload-queue-list");
    // 队列按入队顺序倒序展示，b.bin 是第一行；按文件名精确定位排队中的那一项。
    const bRow = Array.from(rows.children).find((r) => /b\.bin/.test(r.textContent));
    const cancel = bRow && bRow.querySelector('[data-uact="cancel"]');
    ok(!!cancel, "排队中的 b.bin 有取消按钮");
    if (cancel) cancel.dispatchEvent(new window.Event("click", { bubbles: true }));
    await sleep(300);
    const names = calls.filter((c) => c.fn === "file_upload_chunk").map((c) => String(c.args[1]));
    ok(names.indexOf("b.bin") < 0, "排队中被取消的 b.bin 未发起分片调用（实际 " + names.join(",") + "）");
    window.close();
  }

  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})();
