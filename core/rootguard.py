"""core.rootguard —— `adb root` / `adb unroot` 的执行保护（判定 + 状态查询）。

为什么需要专门保护这一条命令
--------------------------
`adb root` / `adb unroot` 会**重启设备端 adbd**：所有经它的连接全部断开，
由它拉起的设备端进程（screenrecord / tinycap）会被杀掉——录屏视频因此缺
moov 头、播不了，logcat 监控 / 抓取、文件操作一并中断。而使用上它极其
「无害」：用户只是想切个 root 状态，很难联想到会断掉正在进行的录屏
（使用说明「录屏被中断」条记的就是这个坑）。

更常见的负收益场景是**重复切换**：设备已经 root，再执行一次 `adb root`
除了重启 adbd 没有任何效果——纯粹白断一次连接。

因此下发 root 切换前先问两个问题（见 backend.controller._skip_root_switch）：
  1. 设备是否已在目标状态？是 → 跳过（无谓重启，零收益）；
  2. 状态确实要变、但该设备有进行中的任务（录屏 / 设备音频 / logcat）？
     是 → 跳过并说明（避免静默数据丢失；先停止任务再切换）。

判定与查询都集中在本模块（无 UI 依赖），便于单测覆盖各种命令写法。
"""
import re
import subprocess
import time

from core.constants import adb_kwargs

# root 状态切换命令：adb / adb.exe，可选已注入的 -s <serial>，后跟 root|unroot。
# 用 search 而非 match：复合命令（`adb root && adb shell xx`、`adb root; adb remount`）
# 同样会随 adbd 重启受影响，且无法只跳过其中一段，故一并按「root 切换」处理。
# 前边界排除单词字符与引号 / $：`adb roots`、`myadb root` 不匹配（词边界），
# 引号内的字样（`git commit -m "adb root 修复"`、`echo "adb root"`）也不算——与
# adb_inject.ADB_RE 的防护保持一致，避免把「提到 root 的命令」当成「切换 root」。
#
# `-s` 后的序列号必须认得**带引号**的形式（adb_inject.quote_serial 会给含空格
# 的序列号加引号）：只认 \S+ 时，`adb -s 'x y' root` 只能匹配到引号里的前半截，
# 整条 root 切换就认不出来 —— 保护被静默绕过，用户明明在切 root，程序却当普通
# 命令放行，录屏被 adbd 重启掐掉时连一句提示都没有。
# 单次探针超时（秒）。8 秒对车机不够：冷链接上第一次 `adb shell` 要等 adbd
# fork 出 shell，系统负载高时十几秒才回话。超时的代价不是「多等几秒」，而是把
# 已 root 误报成「无法确认」，进而让调用方下发一次注定重启 adbd 的 `adb root`
# —— 设备当场掉线。现场日志（runtime-2026-12-15 14:07:44）：探针无输出 →
# `adb root` 退出码 1 → 1 秒后 `device.absent`。
_ROOT_PROBE_TIMEOUT_S = 15.0
# 探针整体重试：连接刚建立 / 设备端着忙时第一轮常常彻底没回话，重试一轮往往就通了。
_ROOT_PROBE_TRIES = 2
_ROOT_PROBE_GAP_S = 1.0

_ROOT_SWITCH_RE = re.compile(
    r"(?<![A-Za-z0-9_\"'$])adb(?:\.exe)?"
    r"(?:\s+-s\s+(?:'[^']*'|\"[^\"]*\"|\S+))?\s+(root|unroot)\b",
    re.IGNORECASE,
)


def root_intent(cmd):
    """命令是否包含 root 状态切换：返回 'root' / 'unroot' / None。"""
    m = _ROOT_SWITCH_RE.search(cmd or "")
    return m.group(1).lower() if m else None


def root_state(adb, serial, timeout=None, log=None):
    """设备当前 root 状态：True / False / **None（无法确认）**。

    判定：`adb shell id -u` 输出 0 即 root（shell 用户是 2000 之类）；
    个别 ROM 的 toybox 没有 id 时退化为 `whoami` 含 root。

    None 与 False 必须分开：探测失败（adb 瞬断 / 设备忙 / 两个命令都没有）
    **不等于**「设备没有 root」。调用方把 None 当 False 时，`adb unroot` 会被
    判成「已在目标状态」而跳过 —— 用户明明 root 了却 unroot 不掉，界面还给
    一句「设备已未 root」，方向完全相反。

    超时不能给得太紧（见 `_ROOT_PROBE_TIMEOUT_S`）：车机冷链接上第一次
    `adb shell` 要等 adbd fork 出 shell，8 秒常常不够。超时的代价不是「多等
    几秒」，而是把**已 root** 误报成「无法确认」，进而让调用方下发一次注定
    重启 adbd 的 `adb root`——设备当场掉线（现场日志：探针无输出 →
    `adb root` 退出码 1 → 1 秒后 `device.absent`）。

    log：可选回调，探测失败时收到一句可定位的原因（超时 / rc / stderr），
    由调用方写进运行日志——否则线上只能看到「adb 未返回 id/whoami 输出」，
    分不清是超时、`error: closed` 还是 adb 根本没起来。
    """
    budget = _ROOT_PROBE_TIMEOUT_S if timeout is None else float(timeout)
    detail = "adb shell 没有输出"
    for attempt in range(_ROOT_PROBE_TRIES):
        retry = False
        for args in (["id", "-u"], ["whoami"]):
            label = "shell " + " ".join(args)
            try:
                r = subprocess.run([adb, "-s", serial, "shell"] + args,  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
                                   **adb_kwargs(budget))
            except subprocess.TimeoutExpired:
                detail = "{} 超时（{}s）".format(label, budget)
                retry = True
                if attempt + 1 < _ROOT_PROBE_TRIES:
                    time.sleep(_ROOT_PROBE_GAP_S)
                break
            except Exception as exc:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                detail = "{} 失败：{}: {}".format(label, type(exc).__name__, exc)
                retry = True
                break
            out = (r.stdout or "").strip()
            if r.returncode != 0 or not out:
                detail = "{} rc={} out={!r} err={!r}".format(
                    label, r.returncode, out[:60], (r.stderr or "").strip()[:120])
                continue
            first = out.splitlines()[0].strip().lower()
            if args[0] == "id":
                token = first.split()[0] if first else ""
                if token.isdigit():
                    return int(token) == 0
                # 输出非空但不是纯数字（个别 ROM 把 id 换成了别名，打印
                # `uid=0(root) ...` 之类）：**认不出**，退到 whoami 再试。
                # 绝不能在这里返回 False —— False 的语义是「确认未 root」，
                # 会让 `adb unroot` 被判成「已在目标状态」而跳过，方向恰好相反。
                continue
            return "root" in first
        if not retry:
            break
    if log is not None:
        log(detail)
    return None


def device_is_root(adb, serial, timeout=8):
    """设备当前是否已处于 root 状态（布尔版，保留给旧调用方）。

    探测失败按 False 处理。**需要区分「确认未 root」与「无法确认」的调用方
    请直接用 `root_state`** —— 布尔版会把两者混成一个 False。
    """
    return bool(root_state(adb, serial, timeout))
