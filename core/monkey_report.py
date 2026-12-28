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
import html
import os
import re

from core import monkey_logcat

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

# 从崩溃 / ANR 段落里提取应用包名（用于「哪些 App 崩了 / ANR」统计）。
#   // CRASH: com.foo (pid 123)
#   // NOT RESPONDING: com.foo (pid 123)
#   ANR in com.foo (com.foo/.MainActivity)
#   Process: com.foo, PID: 123      ← AndroidRuntime FATAL EXCEPTION 的后续行
_PKG_CRASH = re.compile(r"//\s*CRASH:\s*([A-Za-z0-9_][\w.]*)")
_PKG_ANR = re.compile(
    r"//\s*NOT RESPONDING:\s*([A-Za-z0-9_][\w.]*)"
    r"|\bANR in\s+([A-Za-z0-9_][\w.]*)")
_PKG_PROCESS = re.compile(r"\bProcess:\s*([A-Za-z0-9_][\w.]*)")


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


def _run_incidents(run):
    """取一台设备的崩溃 / ANR 段落（优先用 backend 从 incidents.txt 还原的）。"""
    return run.get("incidents") or extract_incidents(run.get("output"))


def _incident_package(incident):
    """从一段崩溃 / ANR 里提取应用包名；识别不出返回空串。

    兼容 monkey 自己的 ``// CRASH:`` / ``// NOT RESPONDING:`` / ``ANR in``，
    以及 logcat 风格 ``FATAL EXCEPTION`` 后面跟随的 ``Process: com.foo``。
    """
    lines = incident.get("lines") or []
    for line in lines:
        text = str(line)
        if incident.get("kind") == "anr":
            m = _PKG_ANR.search(text)
            if m:
                return m.group(1) or m.group(2)
        else:
            m = _PKG_CRASH.search(text)
            if m:
                return m.group(1)
        m = _PKG_PROCESS.search(text)
        if m:
            return m.group(1)
    return ""


def summarize_apps(runs):
    """按应用包名汇总崩溃 / ANR 次数。

    返回 ``[{"package", "crashes", "anrs", "total", "devices"}, ...]``，
    按合计次数降序、崩溃次数降序、包名排序。包名识别不出的段落归入
    ``package=""`` 一行（展示为「未识别包名」），保证应用行合计与总崩溃 /
    ANR 数对得上。
    """
    apps = {}
    for run in runs or []:
        serial = run.get("serial") or "device"
        for inc in _run_incidents(run):
            pkg = _incident_package(inc)
            row = apps.setdefault(pkg, {
                "package": pkg, "crashes": 0, "anrs": 0, "devices": set()})
            if inc.get("kind") == "anr":
                row["anrs"] += 1
            else:
                row["crashes"] += 1
            row["devices"].add(serial)
    out = []
    for row in apps.values():
        total = row["crashes"] + row["anrs"]
        out.append({
            "package": row["package"],
            "crashes": row["crashes"],
            "anrs": row["anrs"],
            "total": total,
            "devices": sorted(row["devices"]),
        })
    out.sort(key=lambda r: (-r["total"], -r["crashes"], r["package"]))
    return out


def _end_reason(run):
    """统一的「结束原因」文案（文本报告与 HTML 报告共用，避免两处口径漂移）。"""
    reason = []
    if run.get("stopped"):
        reason.append("手动/定时停止")
    if run.get("auto_stopped"):
        reason.append("定时自动停止")
    if run.get("exit") not in (None, 0):
        reason.append(f"退出码 {run.get('exit')}")
    if run.get("error"):
        reason.append(f"错误：{run.get('error')}")
    return "、".join(reason) if reason else "正常结束"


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
    status_dir = run.get("status_dir") or ""
    if status_dir:
        out.append(f"设备现场目录：{status_dir}")
    out.append(f"结束原因：{_end_reason(run)}")

    # 系统级 logcat 告警（借鉴公司内部 MonkeyTest）：崩溃栈之外，
    # watchdog / native crash / system_server 重启只会出现在 logcat 里。
    alerts = run.get("logcat_alerts") or []
    if alerts:
        out.append("")
        out.append(f"---- Logcat 系统异常告警（{len(alerts)} 条）----")
        for alert in alerts:
            out.append(str(alert.get("text") or monkey_logcat.format_alert(alert)))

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


# ---------------------------------------------------------------------------
# 可视化 HTML 报告
# ---------------------------------------------------------------------------
_HTML_CSS = """
:root{--bg:#f5f7fa;--card:#fff;--ink:#1f2430;--muted:#6b7280;--line:#e5e9f0;
--crash:#d9534f;--anr:#e0a800;--ok:#2e9e5b;--accent:#2563eb}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:28px 20px 60px}
h1{margin:0 0 6px;font-size:26px}
.sub{color:var(--muted);margin:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
gap:12px;margin:22px 0 8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:14px 16px}
.card span{color:var(--muted);font-size:12px}
.card strong{display:block;font-size:24px;margin-top:4px;
font-variant-numeric:tabular-nums}
.card.bad strong{color:var(--crash)}
.card.warn strong{color:var(--anr)}
.card.ok strong{color:var(--ok)}
h2{font-size:17px;margin:28px 0 10px}
.note{color:var(--muted);font-size:12.5px;margin:6px 0 0}
.chart{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:14px 16px}
.row{display:grid;grid-template-columns:170px 1fr;gap:12px;align-items:center;
margin:10px 0}
.row .name{font-size:13px;overflow:hidden;text-overflow:ellipsis;
white-space:nowrap}
.bars{display:grid;gap:5px}
.bar{display:flex;align-items:center;gap:8px}
.bar i{display:block;height:10px;border-radius:5px}
.bar i.crash{background:var(--crash)}
.bar i.anr{background:var(--anr)}
.bar b{font-size:12px;color:var(--muted);font-weight:600;min-width:30px}
table{width:100%;border-collapse:collapse;background:var(--card);
border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{padding:9px 10px;text-align:left;border-bottom:1px solid var(--line);
font-size:13px}
th{background:#f0f3f8;color:#374151;font-weight:600;white-space:nowrap}
tr:last-child td{border-bottom:none}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
tr.problem td:first-child{border-left:3px solid var(--crash)}
details{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:12px 16px;margin:10px 0}
details summary{cursor:pointer;font-weight:600}
.meta{color:var(--muted);font-size:12.5px;margin:8px 0;
word-break:break-all}
.incident{border-left:3px solid var(--crash);padding-left:10px;margin:12px 0}
.incident.anr{border-left-color:var(--anr)}
.incident .tag{font-weight:600;margin-bottom:6px}
pre{background:#0f172a;color:#e2e8f0;border-radius:8px;padding:12px;
overflow:auto;font:12px/1.55 Consolas,Menlo,monospace;white-space:pre}
pre.tail{max-height:320px}
.empty{background:var(--card);border:1px dashed var(--line);border-radius:10px;
padding:24px;text-align:center;color:var(--muted)}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:32px}
"""


def _fmt_duration(seconds):
    """把秒数格式化成便于阅读的时长（概览用）。"""
    try:
        s = float(seconds or 0)
    except (TypeError, ValueError):
        s = 0.0
    if s < 60:
        return f"{s:.1f} 秒"
    mins, sec = divmod(int(round(s)), 60)
    if mins < 60:
        return f"{mins} 分 {sec:02d} 秒"
    hours, mins = divmod(mins, 60)
    return f"{hours} 时 {mins:02d} 分"


def _rate(count, events):
    """每千次注入事件的问题率（事件为 0 时返回 —）。"""
    try:
        n = int(count or 0)
        ev = int(events or 0)
    except (TypeError, ValueError):
        return "—"
    if ev <= 0:
        return "—"
    return f"{n * 1000.0 / ev:.1f}‰"


def _esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _html_run(run):
    """单台设备的 HTML 明细块（<details>，崩溃栈与原始输出默认折叠）。"""
    serial = run.get("serial") or "device"
    crashes = int(run.get("crashes") or 0)
    anrs = int(run.get("anrs") or 0)
    events = int(run.get("events") or 0)
    out = []
    out.append("<details>")
    out.append(
        f"<summary>设备 {_esc(serial)} · 事件 {events} · 崩溃 {crashes} / "
        f"ANR {anrs} · 耗时 {float(run.get('elapsed') or 0):.1f} 秒</summary>")
    meta = [
        f"命令：{run.get('script') or '(无)'}",
        f"说明：{run.get('desc') or '(无)'}",
        f"结束原因：{_end_reason(run)}",
    ]
    log_dir = run.get("log_dir") or ""
    log_files = run.get("log_files") or []
    if log_dir:
        meta.append(f"日志目录：{log_dir}")
    if log_files:
        meta.append(f"分段日志（{len(log_files)} 段）：" + "、".join(
            os.path.basename(str(p)) for p in log_files))
    if run.get("incident_file"):
        meta.append(f"崩溃栈即时文件：{run.get('incident_file')}")
    if run.get("logcat_file"):
        meta.append(f"同步 logcat：{run.get('logcat_file')}")
    if run.get("status_dir"):
        meta.append(f"设备现场目录：{run.get('status_dir')}")
    out.append('<div class="meta">' + "<br>".join(_esc(m) for m in meta) + "</div>")

    alerts = run.get("logcat_alerts") or []
    if alerts:
        out.append(f"<h3>Logcat 系统异常告警（{len(alerts)} 条）</h3>")
        out.append('<div class="incident"><pre>'
                   + _esc("\n".join(
                       str(a.get("text") or monkey_logcat.format_alert(a))
                       for a in alerts))
                   + "</pre></div>")

    incidents = _run_incidents(run)
    out.append(f"<h3>崩溃栈 / ANR（{len(incidents)} 段）</h3>")
    if incidents:
        for i, inc in enumerate(incidents, 1):
            is_anr = inc.get("kind") == "anr"
            tag = "ANR" if is_anr else "崩溃"
            out.append(f'<div class="incident{" anr" if is_anr else ""}">')
            out.append(f'<div class="tag">[{i}] {tag}</div>')
            out.append("<pre>" + _esc("\n".join(str(x) for x in inc.get("lines", [])))
                       + "</pre></div>")
    elif crashes or anrs:
        out.append('<p class="note">（已统计到崩溃 / ANR，但未提取到完整堆栈；'
                   '原始记录见崩溃即时文件与分段日志）</p>')
    else:
        out.append('<p class="note">（未发现崩溃栈或 ANR）</p>')

    tail = list(run.get("output") or [])[-_MAX_TAIL_LINES:]
    if tail:
        out.append("<details><summary>完整输出尾部（最后 "
                   f"{len(tail)} 行）</summary>")
        out.append('<pre class="tail">'
                   + _esc("\n".join(str(x) for x in tail)) + "</pre></details>")
    out.append("</details>")
    return out


def build_html_report(runs, generated_at=""):
    """把运行快照渲染为一份自包含的可视化 HTML 报告。

    统计口径与 ``build_report`` 完全一致；所有动态内容（序列号 / 命令 / 输出 /
    堆栈）都经 ``html.escape`` 转义——报告是双击即可用浏览器打开的本地文件，
    monkey 输出属于不可信输入，不能直接拼进 HTML。
    """
    runs = list(runs or [])
    total_events = sum(int(r.get("events") or 0) for r in runs)
    total_crash = sum(int(r.get("crashes") or 0) for r in runs)
    total_anr = sum(int(r.get("anrs") or 0) for r in runs)
    total_elapsed = sum(float(r.get("elapsed") or 0) for r in runs)
    crash_devices = sum(1 for r in runs if int(r.get("crashes") or 0) > 0)
    anr_devices = sum(1 for r in runs if int(r.get("anrs") or 0) > 0)
    problem_devices = sum(
        1 for r in runs
        if int(r.get("crashes") or 0) > 0 or int(r.get("anrs") or 0) > 0)

    h = []
    h.append("<!DOCTYPE html>")
    h.append('<html lang="zh-CN"><head><meta charset="utf-8">')
    h.append('<meta name="viewport" content="width=device-width, '
             'initial-scale=1">')
    h.append("<title>Monkey 测试报告</title>")
    h.append("<style>" + _HTML_CSS + "</style></head><body><div class=\"wrap\">")
    h.append("<header><h1>Monkey 测试报告</h1>")
    h.append(f'<p class="sub">生成时间：{_esc(generated_at or "(未指定)")} · '
             f"共 {len(runs)} 台设备</p></header>")

    if not runs:
        h.append('<h2>概览</h2><div class="empty">没有 Monkey 运行记录。</div>')
        h.append("<footer>由 ADBDeviceCommander 生成</footer></div></body></html>")
        return "\n".join(h)

    h.append('<section class="cards">')
    cards = [
        ("测试设备", f"{len(runs)} 台", ""),
        ("注入事件", f"{total_events}", ""),
        ("崩溃", f"{total_crash} 次", "bad" if total_crash else "ok"),
        ("ANR", f"{total_anr} 次", "warn" if total_anr else "ok"),
        ("合计耗时", _fmt_duration(total_elapsed), ""),
        ("问题设备", f"{problem_devices} / {len(runs)}",
         "bad" if problem_devices else "ok"),
    ]
    for label, value, cls in cards:
        c = f"card {cls}".strip()
        h.append(f'<div class="{c}"><span>{label}</span>'
                 f"<strong>{_esc(value)}</strong></div>")
    h.append("</section>")
    h.append('<p class="note">'
             f"共 {len(runs)} 台设备注入 {total_events} 次事件，"
             f"{crash_devices} 台出现崩溃、{anr_devices} 台出现 ANR；"
             f"平均每台耗时 {_fmt_duration(total_elapsed / len(runs))}。"
             "</p>")

    # 每设备崩溃 / ANR 条形图（纯 HTML/CSS，无外部依赖，断网也能看）
    h.append("<h2>问题分布</h2>")
    h.append('<div class="chart">')
    if not total_crash and not total_anr:
        h.append('<p class="note">本轮未发现崩溃或 ANR。</p>')
    else:
        peak = max([1] + [int(r.get("crashes") or 0) for r in runs]
                   + [int(r.get("anrs") or 0) for r in runs])
        for r in runs:
            c = int(r.get("crashes") or 0)
            a = int(r.get("anrs") or 0)
            h.append('<div class="row">')
            h.append(f'<div class="name">{_esc(r.get("serial") or "device")}</div>')
            h.append('<div class="bars">')
            h.append(f'<div class="bar"><i class="crash" style="width:'
                     f'{(c * 100.0 / peak):.1f}%"></i><b>{c}</b>'
                     '<span class="note">崩溃</span></div>')
            h.append(f'<div class="bar"><i class="anr" style="width:'
                     f'{(a * 100.0 / peak):.1f}%"></i><b>{a}</b>'
                     '<span class="note">ANR</span></div>')
            h.append("</div></div>")
    h.append("</div>")

    # 应用维度统计：从崩溃 / ANR 段落里提取包名，回答「哪些 App 出了问题」。
    apps = summarize_apps(runs)
    h.append("<h2>应用问题统计</h2>")
    if not apps:
        h.append('<div class="empty">未从 Monkey 输出中识别到崩溃 / ANR 记录。</div>')
    else:
        h.append('<p class="note">按 Monkey 输出中的 CRASH / NOT RESPONDING / '
                 'ANR in 段落统计；同一应用多次发生按次数累计，'
                 '包名识别不出的段落单列为「未识别包名」。</p>')
        h.append("<table><thead><tr><th>应用包名</th>"
                 '<th class="num">崩溃</th><th class="num">ANR</th>'
                 '<th class="num">合计</th><th>涉及设备</th></tr></thead><tbody>')
        for app in apps:
            pkg = app["package"]
            name = pkg or "（未识别包名）"
            cls = ' class="problem"' if app["total"] else ""
            h.append(f"<tr{cls}><td>{_esc(name)}</td>"
                     f'<td class="num">{app["crashes"]}</td>'
                     f'<td class="num">{app["anrs"]}</td>'
                     f'<td class="num">{app["total"]}</td>'
                     f"<td>{_esc('、'.join(app['devices']))}</td></tr>")
        h.append("</tbody></table>")

    # 统计表
    h.append("<h2>设备统计</h2>")
    h.append("<table><thead><tr><th>设备</th><th class=\"num\">事件</th>"
             "<th class=\"num\">崩溃</th><th class=\"num\">ANR</th>"
             "<th class=\"num\">崩溃率</th><th class=\"num\">ANR 率</th>"
             "<th class=\"num\">耗时</th><th>结束原因</th></tr></thead><tbody>")
    for r in runs:
        events = int(r.get("events") or 0)
        c = int(r.get("crashes") or 0)
        a = int(r.get("anrs") or 0)
        cls = ' class="problem"' if (c or a) else ""
        h.append(f"<tr{cls}><td>{_esc(r.get('serial') or 'device')}</td>"
                 f'<td class="num">{events}</td>'
                 f'<td class="num">{c}</td><td class="num">{a}</td>'
                 f'<td class="num">{_rate(c, events)}</td>'
                 f'<td class="num">{_rate(a, events)}</td>'
                 f'<td class="num">{float(r.get("elapsed") or 0):.1f} 秒</td>'
                 f"<td>{_esc(_end_reason(r))}</td></tr>")
    h.append("</tbody></table>")

    # 逐设备明细（崩溃栈 / 输出尾部折叠）
    h.append("<h2>逐设备明细</h2>")
    for r in runs:
        h.extend(_html_run(r))

    h.append("<footer>由 ADBDeviceCommander 生成 · 统计口径与文本报告一致"
             "</footer></div></body></html>")
    return "\n".join(h)
