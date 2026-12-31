"""
core.monkey_status —— Monkey 异常后的设备现场轻量采集（纯逻辑）
================================================================
借鉴公司内部 MonkeyTest 的 ``AdbClient.dump_device_status``：压测一旦捕获
崩溃 / ANR，立即抓取一份内核与系统现场（内存伙伴系统、中断、调度、内存明细、
进程表、服务列表、dropbox），供开发复盘重启 / 内存碎片 / 系统服务异常。

与原实现的取舍：
* **不采 ``bugreport``**：一次动辄几十 MB、耗时 2~4 分钟，压测结束后跑会
  长时间占住 USB，且与崩溃栈定位无直接关系；需要完整 bugreport 时由用户
  单独用诊断包或命令行获取。
* 每项输出按 ``MAX_FILE_BYTES`` 截断、独立超时，单项失败不影响其它项。
* 命令清单固定、不含用户数据；``run_cmd(args, timeout)`` 由 backend 注入，
  便于单测直接替换。
"""
import os

from core.longpath import long_path

# (文件名, adb 参数列表（含 "shell"）, 超时秒)
STATUS_ITEMS = (
    ("buddyinfo.txt", ["shell", "cat /proc/buddyinfo"], 8),
    ("interrupts.txt", ["shell", "cat /proc/interrupts"], 8),
    ("sched_debug.txt", ["shell", "cat /proc/sched_debug"], 10),
    ("dumpsys_meminfo.txt", ["shell", "dumpsys -t 50 meminfo"], 12),
    ("ps.txt", ["shell", "ps -ef"], 10),
    ("servicelist.txt", ["shell", "service list"], 8),
    ("dropbox.txt", ["shell", "dumpsys dropbox --print"], 12),
)

# 单文件上限 512 KiB：足够覆盖现场线索，不会把用户磁盘写爆。
MAX_FILE_BYTES = 512 * 1024


def _write_bounded(path, text):
    """写文本并限制字节数（按 UTF-8 截断，附一行截断说明）。"""
    raw = str(text or "").encode("utf-8", errors="replace")
    clipped = raw[:MAX_FILE_BYTES]
    with open(long_path(path), "wb") as fh:
        fh.write(clipped)
        if len(raw) > MAX_FILE_BYTES:
            fh.write(b"\n... [truncated by Monkey device_status collector]\n")


def collect_device_status(run_cmd, out_dir, items=None, should_stop=None):
    """采集设备现场到 ``out_dir``，返回成功写入的文件路径列表。

    ``run_cmd(args, timeout)`` 需返回一个带 ``stdout`` 属性的 CompletedProcess；
    抛异常 / 返回 None 都视为该项失败并跳过。``ps -ef`` 在部分精简 ROM 上
    报 ``bad pid``，自动回退一次 ``ps``（与公司原实现同口径）。
    ``should_stop`` 可选：每项开始前询问是否已停止 / 关窗，避免收尾采集在
    Monkey 被停止后继续占住 adb 几十秒（7 项 × 8~12s 超时）。
    """
    items = STATUS_ITEMS if items is None else items
    os.makedirs(long_path(out_dir), exist_ok=True)
    written = []
    for name, args, timeout in items:
        if should_stop is not None and should_stop():
            break
        if "/" in name or "\\" in name or name in (".", ".."):
            continue  # 文件名白名单防御
        try:
            res = run_cmd(args, timeout)
            out = "" if res is None else (res.stdout or "")
            if name == "ps.txt" and "bad pid" in out.lower():
                res = run_cmd(["shell", "ps"], timeout)
                out = "" if res is None else (res.stdout or "")
            _write_bounded(os.path.join(out_dir, name), out)
            written.append(os.path.join(out_dir, name))
        except Exception:  # noqa: BLE001  现场采集是尽力而为，失败不拖垮测试
            continue
    return written
