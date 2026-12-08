"""
core.monkey_report —— Monkey 测试报告渲染（纯逻辑，不碰 adb / 不写文件）
========================================================================
把 backend 缓存的每台设备运行快照（script/desc/events/crashes/anrs/output…）
整理成一份可直接落盘的纯文本报告。核心职责：

1. **提取崩溃栈 / ANR**：monkey 的原始输出里，崩溃以 ``// CRASH:`` /
   ``FATAL EXCEPTION`` 起头，ANR 以 ``// NOT RESPONDING:`` / ``ANR in`` 起头，
   后面跟着若干行堆栈。这里把每个「事件段落」连同其堆栈完整摘出来，
   用户不必在成千上万行随机事件里自己翻栈。
2. **结构化摘要**：设备 / 命令 / 统计 / 耗时 / 退出原因一目了然。
3. **纯文本**：.txt 报告，Windows 记事本 / 任意编辑器都能直接打开，
   崩溃栈原样保留（不做转义、不丢缩进）。

本模块只做字符串处理，可被单测直接调用；落盘由 backend 负责（复用
unique_path / long_path / _default_save_dir 的既有约定）。
"""
import os
import re

# 一段「问题」从这些标记起头（FATAL EXCEPTION 常带 logcat 时间戳前缀，用 search）。
_CRASH_HEAD = re.compile(r"//\s*CRASH:|FATAL EXCEPTION")
_ANR_HEAD = re.compile(r"//\s*NOT RESPONDING:|ANR in\b")
# 遇到这些行说明当前问题段落结束。注意 // Short Msg: / // Long Msg: / 堆栈行
# 都是崩溃报告本身的组成部分，不能当边界，否则栈会被从中截断。
_BOUNDARY = re.compile(
    r"^\s*(//\s*(CRASH|NOT RESPONDING)\b"
    r"|//\s*Monkey finished"
    r"|Events injected:|Monkey finished"
    r"|\*\* Monkey aborted due to error)")
_MAX_INCIDENTS = 50       # 单个设备最多摘 50 段，避免异常输出把报告撑爆
_MAX_TAIL_LINES = 300     # 完整输出尾部最多保留 300 行


def _new_incident(kind, line):
    return {"kind": kind, "lines": [line]}


def classify_line(line):
    """判定一行输出是否为崩溃 / ANR 头标记，返回 ``"crash"|"anr"|None``。

    这是全模块**唯一**的头标记判定口径：报告提取（``extract_incidents``）、
    即时落盘（``core.monkey_log.IncidentWriter``）与运行统计（worker 的
    crashes/anrs 计数）必须共用它，否则同一场测试会出现「报告顶部写崩溃 1 次、
    下方崩溃栈却有 2 段」的自相矛盾。用 search 而非 match：FATAL EXCEPTION
    常带 logcat 时间戳前缀；``//\\s*CRASH:`` 兼容 `//CRASH:` / `//  CRASH:` 等
    空格变体；``ANR in\\b`` 连行尾单独的 `ANR in` 也能识别。
    """
    text = str(line)
    if _CRASH_HEAD.search(text):
        return "crash"
    if _ANR_HEAD.search(text):
        return "anr"
    return None


def extract_incidents(output):
    """从输出行列表里摘出崩溃栈 / ANR 段落。

    返回 ``[{"kind": "crash"|"anr", "lines": [...]}, ...]``。
    只识别明确的头标记，不误判普通事件行；同一段堆栈的所有行原样保留。
    """
    incidents = []
    cur = None
    for raw in (output or []):
        line = str(raw)
        head = classify_line(line)
        if head:
            if cur is not None:
                incidents.append(cur)
                if len(incidents) >= _MAX_INCIDENTS:
                    return incidents
            cur = _new_incident(head, line)
            continue
        if cur is not None:
            if _BOUNDARY.match(line):
                incidents.append(cur)
                cur = None
                if len(incidents) >= _MAX_INCIDENTS:
                    return incidents
            else:
                cur["lines"].append(line)
    if cur is not None:
        incidents.append(cur)
    return incidents


def _fmt_run(run):
    """渲染单台设备的报告片段（字符串列表）。"""
    serial = run.get("serial") or "device"
    out = []
    out.append("=" * 62)
    out.append(f"设备：{serial}")
    out.append("=" * 62)
    out.append(f"命令：{run.get('script') or '(无)'}")
    out.append(f"说明：{run.get('desc') or '(无)'}")
    out.append(f"事件数：{run.get('events', 0)}")
    out.append(f"崩溃：{run.get('crashes', 0)}     ANR：{run.get('anrs', 0)}")
    out.append(f"耗时：{float(run.get('elapsed') or 0):.1f} 秒")
    # 日志落盘位置：长时间运行的完整输出在分段文件里，崩溃栈即时文件也在。
    log_dir = run.get("log_dir") or ""
    log_files = run.get("log_files") or []
    incident_file = run.get("incident_file") or ""
    logcat_file = run.get("logcat_file") or ""
    if log_dir:
        out.append(f"日志目录：{log_dir}")
    if log_files:
        out.append(f"分段日志（{len(log_files)} 段）：" + "、".join(
            os.path.basename(str(p)) for p in log_files))
    if incident_file:
        out.append(f"崩溃栈即时文件：{incident_file}")
    if logcat_file:
        out.append(f"同步 logcat：{logcat_file}")
    reason = []
    if run.get("stopped"):
        reason.append("手动/定时停止")
    if run.get("auto_stopped"):
        reason.append("定时自动停止")
    if run.get("exit") not in (None, 0):
        reason.append(f"退出码 {run.get('exit')}")
    if run.get("error"):
        reason.append(f"错误：{run.get('error')}")
    out.append(f"结束原因：{'、'.join(reason) if reason else '正常结束'}")

    # 崩溃段优先用运行期即时保存的完整记录（backend 从 incidents.txt 还原后传入）：
    # 内存 output 只保留尾部 200 行，几小时前的崩溃早已被裁掉，只从 output 里找
    # 会出现「顶部写崩溃 1 次、下面却写未发现崩溃栈」的自相矛盾。
    incidents = run.get("incidents") or extract_incidents(run.get("output"))
    out.append("")
    out.append(f"---- 崩溃栈 / ANR（{len(incidents)} 段）----")
    if incidents:
        for i, inc in enumerate(incidents, 1):
            tag = "崩溃" if inc["kind"] == "crash" else "ANR"
            out.append("")
            out.append(f"[{i}] {tag}")
            out.extend(inc["lines"])
    elif run.get("crashes") or run.get("anrs"):
        # 有计数却没摘到栈：至少指向原始记录，别再写「未发现」误导用户。
        out.append("（已统计到崩溃 / ANR，但未提取到完整堆栈；"
                   "原始记录见崩溃即时文件与分段日志）")
    else:
        out.append("（未发现崩溃栈或 ANR）")

    tail = list(run.get("output") or [])[-_MAX_TAIL_LINES:]
    out.append("")
    out.append(f"---- 完整输出尾部（最后 {len(tail)} 行）----")
    out.extend(tail)
    out.append("")
    return out


def build_report(runs, generated_at=""):
    """把运行快照列表渲染为一份完整报告文本。

    ``runs`` 为 backend ``_monkey_snapshot()["runs"]`` 的元素列表；
    ``generated_at`` 为生成时间字符串（由 backend 传入，保持单测可预测）。
    """
    lines = []
    lines.append("ADB 设备指令台 —— Monkey 测试报告")
    lines.append(f"生成时间：{generated_at or '(未指定)'}")
    lines.append(f"设备数量：{len(runs)}")
    total_crash = sum(int(r.get("crashes") or 0) for r in runs)
    total_anr = sum(int(r.get("anrs") or 0) for r in runs)
    lines.append(f"合计：崩溃 {total_crash} 次 / ANR {total_anr} 次")
    lines.append("")
    for run in runs:
        lines.extend(_fmt_run(run))
    return "\n".join(lines)
