"""
backend.devmetrics —— 设备卡片上的轻量指标快照（CPU / 内存 / 温度）
==================================================================
左侧设备卡片要显示每台在线设备的内存 / CPU / 温度，但**绝不能**为此把车机
拖慢——这些数字只是「一眼看个大概」，不值得为它付高开销。本模块的设计约束：

1. **一次 adb shell 取全**：CPU / 内存 / 温度拼进一条脚本（分段标记切开），
   一次进程创建拿回三项，而不是三次 shell。用 `head -1 /proc/stat` 而非 `top`
   （top 自身要吃几十 ms CPU，测得的是被自己污染过的值）。
2. **脚本内不 sleep**：CPU% 用「跨刷新周期差分」——本次取到的 /proc/stat 与
   上一轮缓存的做差分（5s 间隔天然就是采样窗口），因此命令里不需要
   `sleep 0.2` 再采一次。省掉设备端那次 sleep 与第二次 read。
3. **复用现成解析**：parse_proc_stat / cpu_percent / parse_meminfo / parse_battery
   全部直接复用 backend.perf_service 的纯函数（同一口径，避免两套实现漂移）。
   本模块只负责「拼脚本 + 切段 + 组装快照」。

温度只要一行：`dumpsys battery | grep -i temperature`——完整的 dumpsys battery
会带一堆用不到的字段，多读多传；parse_battery 对只有 temperature 的输入同样安全。

纯函数无副作用，单测直接喂字符串即可，不碰 adb。
"""

from backend.perf_service import (
    cpu_percent,
    parse_battery,
    parse_meminfo,
    parse_proc_stat,
)

# 分段标记（与 SCRIPT 里的 echo 一一对应）
MARK_STAT = "@@STAT"
MARK_MEM = "@@MEM"
MARK_TEMP = "@@TEMP"

# 设备端脚本：全部系统自带命令，无需 root。
#   /proc/stat  首行 → CPU jiffies（与上一轮差分得 CPU%）
#   /proc/meminfo 前 8 行 → 含 MemTotal / MemAvailable（内存占用）
#   dumpsys battery 的一行 temperature → 温度（0.1℃）
# 注意温度用 grep 过滤：dumpsys battery 全量输出有十几行无关字段。
SCRIPT = (
    "echo {stat}; head -1 /proc/stat; "
    "echo {mem}; head -8 /proc/meminfo; "
    "echo {temp}; dumpsys battery 2>/dev/null | grep -i temperature"
).format(stat=MARK_STAT, mem=MARK_MEM, temp=MARK_TEMP)


def _sections(raw):
    """把带 `echo @@XXX` 的输出切成 {XXX: 段文本}。空段保留为空串。"""
    out = {}
    name = None
    buf = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if s.startswith("@@"):
            if name:
                out[name] = "\n".join(buf)
            name = s[2:].strip()
            buf = []
        elif name:
            buf.append(line)
    if name:
        out[name] = "\n".join(buf)
    return out


def parse_snapshot(raw):
    """解析一次 shell 的原始输出 → {stat, mem, temp, battery}。

    stat    : {"total", "idle"}，供下一轮差分（原样回传调用方缓存）
    mem     : {"total_mb", "used_mb"}
    temp    : float ℃ 或 None
    battery : parse_battery 的原始结果（预留，当前只用 temp）
    任何一段缺失都安全返回 None，绝不抛异常。
    """
    sec = _sections(raw)
    # _sections 的 key 去掉了 `@@` 前缀（与 perf_service._split_sections 一致）
    stat = parse_proc_stat(sec.get(MARK_STAT[2:], ""))
    mem = parse_meminfo(sec.get(MARK_MEM[2:], ""))
    batt = parse_battery(sec.get(MARK_TEMP[2:], ""))
    temp = batt.get("temp") if batt else None
    return {"stat": stat, "mem": mem, "temp": temp, "battery": batt}


def build_metrics(prev_stat, snapshot):
    """把上一轮 stat 与本轮快照组装成前端要的指标 dict。

    cpu       : float%（0~100），无基线 / 差分无效时为 None（前端显示「--」）
    mem_used  : float MB
    mem_total : float MB
    mem_pct   : float%（已用 / 总量）
    temp      : float ℃
    任一字段缺失即置 None，前端按「暂无数据」渲染，不影响其余字段。
    """
    snap = snapshot or {}
    cur_stat = snap.get("stat")
    cpu = cpu_percent(prev_stat, cur_stat) if (prev_stat and cur_stat) else None
    mem = snap.get("mem") or {}
    total = mem.get("total_mb")
    used = mem.get("used_mb")
    mem_pct = None
    if total and used is not None and total > 0:
        mem_pct = round(min(100.0, max(0.0, used / total * 100.0)), 1)
    return {
        "cpu": cpu,
        "mem_used": used,
        "mem_total": total,
        "mem_pct": mem_pct,
        "temp": snap.get("temp"),
    }
