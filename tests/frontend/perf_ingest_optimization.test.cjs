/* jsdom 风格无关的算法等价性测试：性能数据摄取与统计的两处性能优化。
 *
 * 背景（性能审查）：
 *   1) perfIngestOne 旧用 concat + slice 每次 poll 整份复制采样数组（最多 2 万点），
 *      600ms 一次，长会话持续制造 GC 压力；改为原地 push + splice 头部裁剪。
 *   2) updatePerfStats 旧对每个指标各全量扫一遍 samples（7 指标 × 2 万点），
 *      改为单遍遍历同时累计所有指标。
 *   两者都必须与旧算法**逐点等价**——本测试把新旧两套实现都内联进来，在随机
 *   数据上对比输出，锁定「优化不改行为」。app.js 里的真实集成行为由
 *   perf_tab.test.cjs [4] 覆盖（多轮 poll 累积 / 最新值 / 区间统计 / 均值）。
 *
 * 同时验证 app.js 确实采用了新写法（防止将来有人改回慢实现而不自知）。 */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const js = fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log("  ✓ " + name); }
  else { fail++; console.log("  ✗ " + name); }
}

// ---- 可复现随机源（避免偶发） ----
let seed = 12345;
function rnd() { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; }

const KEYS = ["cpu", "mem_used", "pss", "fps", "jank", "batt", "temp"];

function mkSamples(n) {
  const out = new Array(n);
  for (let i = 0; i < n; i++) {
    const s = { t: 1793200000 + i };
    for (const k of KEYS) s[k] = rnd() * 100;
    out[i] = s;
  }
  return out;
}

// ---- 统计：旧（K 遍） vs 新（单遍） ----
function statsOld(samples, keys) {
  const out = {};
  for (const key of keys) {
    let n = 0, sum = 0, min = Infinity, max = -Infinity, last = null;
    for (const s of samples) {
      const v = s[key];
      if (typeof v !== "number" || !isFinite(v)) continue;
      n++; sum += v; last = v;
      if (v < min) min = v;
      if (v > max) max = v;
    }
    out[key] = { n, sum, min, max, last };
  }
  return out;
}
function statsNew(samples, keys) {
  const acc = {};
  for (const key of keys) acc[key] = { n: 0, sum: 0, min: Infinity, max: -Infinity, last: null };
  for (let si = 0; si < samples.length; si++) {
    const s = samples[si];
    for (let ki = 0; ki < keys.length; ki++) {
      const key = keys[ki];
      const v = s[key];
      if (typeof v !== "number" || !isFinite(v)) continue;
      const a = acc[key];
      a.n++; a.sum += v; a.last = v;
      if (v < a.min) a.min = v;
      if (v > a.max) a.max = v;
    }
  }
  return acc;
}

// ---- 摄取：旧（concat+slice） vs 新（原地 push+splice） ----
function ingestOld(arr, delta, cap) {
  let a = arr.concat(delta);
  if (a.length > cap) a = a.slice(a.length - cap);
  return a;
}
function ingestNew(arr, delta, cap) {
  const a = arr;
  const CHUNK = 8192;
  for (let i = 0; i < delta.length; i += CHUNK) {
    const end = Math.min(i + CHUNK, delta.length);
    for (let j = i; j < end; j++) a.push(delta[j]);
  }
  const over = a.length - cap;
  if (over > 0) a.splice(0, over);
  return a;
}

(async () => {
  console.log("\n[1] 统计：单遍累加与 K 遍扫描逐点等价");
  {
    for (const n of [0, 1, 2, 7, 137, 20000]) {
      const samples = mkSamples(n);
      const a = JSON.stringify(statsOld(samples, KEYS));
      const b = JSON.stringify(statsNew(samples, KEYS));
      ok(a === b, `N=${n} 时 min/max/sum/last/n 完全一致`);
    }
    // 含非法值：某指标某些点缺失 / NaN，验证跳过逻辑等价
    const samples = mkSamples(50);
    samples[3].cpu = NaN;
    samples[9].fps = undefined;
    delete samples[20].temp;
    ok(JSON.stringify(statsOld(samples, KEYS)) === JSON.stringify(statsNew(samples, KEYS)),
       "含 NaN / 缺失字段时跳过逻辑一致");
  }

  console.log("\n[2] 摄取：原地追加 + 裁剪与 concat+slice 等价");
  {
    const cap = 10;
    // 逐轮追加，比较最终序列（按 t 标识）
    for (const stepSizes of [[2, 3, 4], [1, 1, 1, 1, 1, 1], [7, 7, 7]]) {
      let oldArr = mkSamples(3);
      let newArr = mkSamples(3);
      const seqOf = (a) => a.map((s) => s.t).join(",");
      ok(seqOf(oldArr) === seqOf(newArr), "起始序列一致");
      for (const k of stepSizes) {
        const delta = mkSamples(k);
        // 注意 delta 用同一份对象引用追加，保证两边内容一致
        oldArr = ingestOld(oldArr, delta, cap);
        newArr = ingestNew(newArr, delta, cap);
        ok(seqOf(oldArr) === seqOf(newArr),
           `追加 ${k} 点后（cap=${cap}）序列一致：${seqOf(newArr).split(",").length} 点`);
      }
    }
    // 分批边界：一次追加超过 CHUNK(8192) 点，验证不丢不重
    const big = mkSamples(9000);
    const a = ingestOld(mkSamples(1000), big, 20000);
    const b = ingestNew(mkSamples(1000), big, 20000);
    ok(a.map((s) => s.t).join(",") === b.map((s) => s.t).join(","),
       "单次追加 9000 点（跨 CHUNK 分批）序列一致");
  }

  console.log("\n[3] app.js 确实采用优化写法");
  {
    ok(/const over = sess\.samples\.length - PERF_KEEP_MAX;/.test(js)
       && /sess\.samples\.splice\(0, over\)/.test(js),
       "perfIngestOne 使用原地 push + splice 裁剪");
    ok(!/sess\.samples\s*=\s*sess\.samples\.concat\(/.test(js),
       "perfIngestOne 不再使用 concat 整份复制");
    ok(/const acc = \{\};[\s\S]{0,200}for \(const key of keys\) acc\[key\] = \{ n: 0/.test(js),
       "updatePerfStats 使用单遍累加器 acc");
  }

  console.log("\n" + "=".repeat(50));
  console.log(`结果：${pass} 通过 / ${fail} 失败`);
  process.exit(fail ? 1 : 0);
})();
