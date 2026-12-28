/* jsdom 回归：拖拽上传优先走本机回环二进制通道，绕开 base64 + JSON 桥。

   背景（用户实报「当下的版本 文件拖动上传 还是会比较慢」）：
   1MB 分片解决了批量卡死，但 140MB 文件仅 base64 过 js_api 桥就实测 54.5s，
   分片只把耗时切碎、没减少过桥字节总量。新增 UploadHTTPServer 后，前端用
   fetch(Blob) 直送 127.0.0.1，本测试锁定：
     [1] 优先调用 file_upload_endpoint 并用 fetch POST 二进制分片（不调 FileReader /
         file_upload_chunk）；
     [2] 二进制分片 2MB，5MB 文件恰 3 片，Content 为原始 Blob、带 token 与 X-ADC-* 头；
     [3] 通道不可用时整任务从第 0 片回退到 base64 通道（两种分片边界不混拼）；
     [4] 批量拖入仍严格串行（并发 ≤1），延续第 107 轮卡死修复。 */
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

function mkFile(name, size) {
  return { name, size, slice(start, end) {
    return { size: Math.max(0, Math.min(size, end) - start),
             __range: [start, Math.min(size, end)] };
  } };
}
function dropFiles(window, files) {
  const dz = window.document.getElementById("file-table-wrap");
  const ev = new window.Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "dataTransfer", {
    value: { files, types: ["Files"], dropEffect: "none" }, configurable: true,
  });
  dz.dispatchEvent(ev);
}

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
  const fetches = [];
  let readerCalls = 0, inFlight = 0, maxInFlight = 0;
  const apiStub = new Proxy({}, {
    get(t, k) {
      if (k === "then") return undefined;
      return function (...args) {
        calls.push({ fn: String(k), args });
        if (k === "boot") return Promise.resolve({ version: "v-test", warnings: [], commands: [] });
        if (k === "take_events") return Promise.resolve(queue.splice(0, queue.length));
        if (k === "file_upload_endpoint") {
          return Promise.resolve({ url: "http://127.0.0.1:23456", token: "tok1234567890abcdef" });
        }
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
  function FakeReader() { this.result = null; this.onload = null; this.onerror = null; }
  FakeReader.prototype.readAsDataURL = function () {
    readerCalls += 1;
    setTimeout(() => {
      this.result = "data:application/octet-stream;base64,aGVsbG8=";
      if (this.onload) this.onload();
    }, 2);
  };
  window.FileReader = FakeReader;
  window.fetch = function (url, init) {
    fetches.push({ url, init });
    if (opts.failFetch) return Promise.reject(new Error("fetch blocked"));
    return Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true, done: true }) });
  };
  Object.defineProperty(window.document, "readyState", { value: "complete", configurable: true });
  window.eval(js);
  await sleep(500);
  return { window, calls, fetches, jsdomErrors,
           getReaderCalls: () => readerCalls, getMaxInFlight: () => maxInFlight };
}

(async () => {
  console.log("\n[1] 5MB 文件走二进制通道：3 片 × 2MB，不经 base64 / JSON 桥");
  {
    const { window, calls, fetches, jsdomErrors, getReaderCalls } = await boot();
    dropFiles(window, [mkFile("big.bin", 5 * 1024 * 1024)]);
    await waitFor(() => fetches.length === 3, 3000, "3 binary chunks");
    ok(calls.some((c) => c.fn === "file_upload_endpoint"), "先获取回环通道地址与 token");
    ok(fetches.length === 3, "恰好 3 个二进制分片（实际 " + fetches.length + "）");
    ok(fetches.every((f) => f.url === "http://127.0.0.1:23456/upload?token=tok1234567890abcdef"),
       "请求指向带 token 的本机回环端点");
    ok(fetches.map((f) => f.init.headers["X-ADC-Index"]).join(",") === "0,1,2",
       "分片序号依次 0,1,2");
    ok(fetches.every((f) => f.init.headers["X-ADC-Total"] === "3"), "total=3 一致");
    ok(fetches.map((f) => f.init.body.size).join(",") ===
       [2 * 1024 * 1024, 2 * 1024 * 1024, 1024 * 1024].join(","),
       "Blob 原始字节分片（2MB / 2MB / 1MB，无 base64 膨胀）");
    ok(!calls.some((c) => c.fn === "file_upload_chunk"), "未使用 base64 分片桥");
    ok(getReaderCalls() === 0, "未调用 FileReader.readAsDataURL");
    ok(jsdomErrors.length === 0, "无未捕获异常");
    window.close();
  }

  console.log("\n[2] fetch 被拦下时整任务回退 base64，从第 0 片重传");
  {
    const { window, calls, fetches, jsdomErrors } = await boot({ failFetch: true });
    dropFiles(window, [mkFile("fallback.bin", 2.5 * 1024 * 1024)]);
    await waitFor(() => calls.filter((c) => c.fn === "file_upload_chunk").length >= 3, 3000, "fallback chunks");
    const chunks = calls.filter((c) => c.fn === "file_upload_chunk");
    ok(fetches.length === 1, "二进制通道只尝试一次即回退（实际 " + fetches.length + "）");
    ok(chunks.length === 3 && chunks.map((c) => c.args[4]).join(",") === "0,1,2",
       "回退走 1MB base64 分片并从第 0 片重建 part（实际 " + chunks.length + " 片）");
    ok(jsdomErrors.length === 0, "无未捕获异常");
    window.close();
  }

  console.log("\n[3] 批量拖入二进制通道仍严格串行");
  {
    const MB = 1024 * 1024;
    const { window, fetches, jsdomErrors } = await boot({ delayMs: 15 });
    // 同时让 fetch 带延时以测量并发峰值
    const orig = window.fetch;
    let inFlight = 0, peak = 0;
    window.fetch = function (url, init) {
      inFlight += 1; peak = Math.max(peak, inFlight);
      return orig(url, init).then((r) => new Promise((res) =>
        setTimeout(() => { inFlight -= 1; res(r); }, 15)));
    };
    dropFiles(window, [mkFile("a.bin", 3 * MB), mkFile("b.bin", 3 * MB), mkFile("c.bin", 3 * MB)]);
    await waitFor(() => fetches.length >= 6, 3000, "6 binary chunks");
    ok(peak <= 1, "同一时刻最多 1 条二进制分片在途（实测峰值 " + peak + "）");
    ok(jsdomErrors.length === 0, "无未捕获异常");
    window.close();
  }

  console.log("\n==============================================");
  console.log("结果：" + pass + " 通过 / " + fail + " 失败");
  process.exit(fail ? 1 : 0);
})();
