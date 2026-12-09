# -*- coding: utf-8 -*-
"""backend.perf_service —— 性能采样解析 / 采样器 / 报告生成单测（全部离线）。"""
import json
import os
import re
import threading
import time

import pytest

import backend.perf_service as svc


# 报告内联的初始化脚本带一个唯一前缀；用它把 option 列表从 662KB 的 ECharts
# 源码里切出来 —— 断言只看图表数据，绝不拿库源码当「命中了 markArea」。
_OPTS_MARK = "(function(){var O="


def _report_opts(html):
    i = html.index(_OPTS_MARK) + len(_OPTS_MARK)
    j = html.index(",U=", i)
    return json.loads(html[i:j])


def _report_markup(html):
    """去掉内联 ECharts 脚本后的正文（断言文案 / 表格时用）。"""
    return re.sub(r"<script>.*?</script>", "", html, flags=re.S)


# --------------------------------------------------------------------------- #
# /proc 与 dumpsys 解析
# --------------------------------------------------------------------------- #
def test_parse_proc_stat_and_cpu_percent():
    a = svc.parse_proc_stat("cpu  1000 100 300 6000 200 0 50 0 0 0")
    b = svc.parse_proc_stat("cpu  1100 100 400 6400 200 0 50 0 0 0")
    assert a == {"total": 7650, "idle": 6200}
    assert b["total"] == 8250
    # Δtotal=600，Δidle=400 → 33.3%
    assert svc.cpu_percent(a, b) == pytest.approx(33.3, abs=0.05)


def test_parse_proc_stat_ignores_guest_fields():
    """guest/guest_nice 已含在 user/nice 里，再加一遍会让 CPU% 系统性偏低。"""
    with_guest = svc.parse_proc_stat("cpu  100 0 100 800 0 0 0 0 500 500")
    without = svc.parse_proc_stat("cpu  100 0 100 800 0 0 0 0 0 0")
    assert with_guest == without


def test_cpu_percent_clamps_and_handles_bad_input():
    a = svc.parse_proc_stat("cpu  0 0 0 100 0 0 0 0")
    assert svc.cpu_percent(a, a) is None          # Δtotal=0：除零，返回 None
    assert svc.cpu_percent(None, a) is None
    assert svc.parse_proc_stat("") is None
    assert svc.parse_proc_stat("cpu  x y z w") is None


def test_parse_pid_stat_with_spaces_in_comm():
    """comm 可能带空格/括号（如 `(Web Content)`），必须从最后一个 ')' 开始切。"""
    line = ("1234 (Web Content) S 1 1234 1234 0 -1 4194624 100 0 0 0 "
            "120 30 0 0 20 0 10 0 500 1000000 3000 18446744073709551615")
    assert svc.parse_pid_stat(line) == 150
    assert svc.parse_pid_stat("") is None
    assert svc.parse_pid_stat("1234 (broken") is None


def test_parse_meminfo_prefers_mem_available():
    text = ("MemTotal:        7900000 kB\nMemFree:          300000 kB\n"
            "MemAvailable:    3100000 kB\nBuffers:           20000 kB\n")
    r = svc.parse_meminfo(text)
    assert r["total_mb"] == pytest.approx(7714.8, abs=0.1)
    assert r["used_mb"] == pytest.approx(4687.5, abs=0.1)


def test_parse_meminfo_falls_back_to_free_buffers_cached():
    """老内核没有 MemAvailable：用 Free+Buffers+Cached 近似，不能直接当作 0。"""
    text = ("MemTotal:  8000000 kB\nMemFree:  500000 kB\n"
            "Buffers:  100000 kB\nCached:  2400000 kB\n")
    r = svc.parse_meminfo(text)
    assert r["used_mb"] == pytest.approx((8000000 - 3000000) / 1024.0, abs=0.1)


def test_parse_meminfo_rejects_garbage():
    assert svc.parse_meminfo("") is None
    assert svc.parse_meminfo("nothing here") is None


def test_parse_dumpsys_meminfo_total_row():
    text = ("** MEMINFO in pid 1234 [com.foo] **\n"
            "                   Pss  Private  Private  SwapPss      Rss\n"
            "  Native Heap    12345    12000        0        0    20000\n"
            "         TOTAL    78901    60000      500        0   120000\n")
    assert svc.parse_dumpsys_meminfo(text) == pytest.approx(77.1, abs=0.05)


def test_parse_dumpsys_meminfo_legacy_total_pss():
    assert svc.parse_dumpsys_meminfo("TOTAL PSS:   40960\n") == pytest.approx(40.0)


def test_parse_dumpsys_meminfo_missing_returns_none():
    assert svc.parse_dumpsys_meminfo("no total line") is None
    assert svc.parse_dumpsys_meminfo("") is None


def test_parse_gfxinfo():
    text = ("** Graphics info **\n\nTotal frames rendered: 5432\n"
            "Janky frames: 123 (2.26%)\n")
    assert svc.parse_gfxinfo(text) == (5432, pytest.approx(2.26))
    assert svc.parse_gfxinfo("") == (None, None)


def test_parse_battery_scales_temperature():
    """temperature 是**十分之一摄氏度**：310 必须变成 31.0，否则报告里是「310 度」。"""
    r = svc.parse_battery("  level: 78\n  temperature: 310\n  status: 2\n")
    assert r["batt"] == 78 and r["temp"] == pytest.approx(31.0) and r["status"] == 2
    assert svc.parse_battery("garbage") is None


def test_parse_focus_pkg_prefers_current_focus():
    text = ("  mFocusedApp=ActivityRecord{9a u0 com.other/.Main t1}\n"
            "  mCurrentFocus=Window{8f u0 com.tencent.kuwo/music.MainActivity}\n")
    assert svc.parse_focus_pkg(text) == "com.tencent.kuwo"


def test_parse_focus_pkg_falls_back_to_focused_app():
    text = "  mFocusedApp=ActivityRecord{9a u0 com.other/.Main t1}\n"
    assert svc.parse_focus_pkg(text) == "com.other"
    assert svc.parse_focus_pkg("") == ""


def test_parse_wm_size_prefers_override():
    assert svc.parse_wm_size("Physical size: 1080x2340") == "1080x2340"
    assert svc.parse_wm_size(
        "Physical size: 1080x2340\nOverride size: 720x1560") == "720x1560"
    assert svc.parse_wm_size("") == ""


def test_fps_from_frames_and_reset():
    assert svc.fps_from_frames(1000, 1060, 1.0) == pytest.approx(60.0)
    # 应用重启 → 计数归零：必须返回 None（断线），不能算出负帧率
    assert svc.fps_from_frames(5000, 10, 1.0) is None
    assert svc.fps_from_frames(None, 10, 1.0) is None
    assert svc.fps_from_frames(1, 2, 0) is None


def test_app_cpu_percent():
    assert svc.app_cpu_percent(100, 160, 10000, 14000) == pytest.approx(1.5)
    # 进程重启：jiffies 变小 → None
    assert svc.app_cpu_percent(1000, 10, 10000, 14000) is None
    assert svc.app_cpu_percent(None, 10, 10000, 14000) is None


# --------------------------------------------------------------------------- #
# 采样器
# --------------------------------------------------------------------------- #
class _Proc:
    def __init__(self, out="", code=0, err=""):
        self.stdout = out
        self.stderr = err
        self.returncode = code


_RAW = """@@STAT
cpu  1000 100 300 6000 200 0 50 0 0 0
@@MEM
MemTotal:        7900000 kB
MemFree:          300000 kB
MemAvailable:    3100000 kB
@@PID
4321
@@PSTAT
4321 (com.foo) S 1 4321 4321 0 -1 4194624 100 0 0 0 120 30 0 0 20 0 10 0 500 1000000 3000 0
@@GFX
Total frames rendered: 1000
Janky frames: 10 (1.00%)
@@PSS
         TOTAL    78901    60000      500        0   120000
@@BATT
  level: 78
  temperature: 310
  status: 2
"""


def _monitor(pkg="com.foo"):
    return svc.PerfMonitor("adb", "S1", 1.0, pkg)


def test_collect_builds_full_sample(monkeypatch):
    mon = _monitor()
    raws = [_RAW, _RAW.replace("cpu  1000 100 300 6000",
                               "cpu  1100 100 400 6400") \
                     .replace("1000\nJanky", "1060\nJanky") \
                     .replace("120 30", "160 30")]
    # 第一份只当基线（_collect 只消费第二份），迭代器直接从 raws[1] 起
    it = iter(raws[1:])
    monkeypatch.setattr(mon, "_run", lambda *a, **k: _Proc(next(it)))
    mon._prev = mon._diff_state(svc._split_sections(raws[0]))
    s = mon._collect()
    assert s["cpu"] == pytest.approx(33.3, abs=0.1)
    assert s["mem_used"] == pytest.approx(4687.5, abs=0.1)
    assert s["mem_total"] == pytest.approx(7714.8, abs=0.1)
    assert s["pss"] == pytest.approx(77.1, abs=0.05)
    assert s["batt"] == 78 and s["temp"] == pytest.approx(31.0)
    assert s["fps"] is not None and s["fps"] > 0
    assert s["app_cpu"] is not None


def test_collect_reports_adb_failure(monkeypatch):
    mon = _monitor()
    monkeypatch.setattr(mon, "_run",
                        lambda *a, **k: _Proc("", code=1, err="device offline"))
    assert mon._collect() is None
    assert "offline" in mon.error


def test_script_never_interpolates_unsafe_package():
    """包名会拼进设备端 shell：非法字符必须被整体丢弃，绝不能漏进去。"""
    bad = svc.PerfMonitor("adb", "S1", 1.0, "com.foo; rm -rf /sdcard")
    assert bad.pkg == "" and bad.auto_pkg is True
    assert "rm -rf" not in bad._script()
    good = svc.PerfMonitor("adb", "S1", 1.0, "com.tencent.kuwo")
    assert "dumpsys gfxinfo com.tencent.kuwo" in good._script()


def test_script_without_package_skips_gfxinfo():
    mon = svc.PerfMonitor("adb", "S1", 1.0, "")
    script = mon._script()
    assert "gfxinfo" not in script and "dumpsys battery" in script
    assert "pidof" not in script


def test_interval_is_clamped():
    assert svc.PerfMonitor("adb", "S1", 0, "").interval == pytest.approx(
        svc.MIN_INTERVAL)
    assert svc.PerfMonitor("adb", "S1", 999, "").interval == pytest.approx(
        svc.MAX_INTERVAL)


def test_snapshot_is_incremental_and_seq_monotonic(monkeypatch):
    mon = _monitor()
    monkeypatch.setattr(mon, "alive", lambda: True)
    for i in range(3):
        with mon._lock:
            mon._seq += 1
            mon._samples.append({"seq": mon._seq, "t": 1.0 + i, "cpu": 10.0 + i})
    full = mon.snapshot(0)
    assert [s["cpu"] for s in full["samples"]] == [10.0, 11.0, 12.0]
    tail = mon.snapshot(2)
    assert len(tail["samples"]) == 1 and tail["samples"][0]["cpu"] == 12.0
    assert tail["seq"] == 3
    # 乱传 since 不能抛
    assert mon.snapshot("oops")["seq"] == 3


def test_ring_buffer_drops_oldest(monkeypatch):
    monkeypatch.setattr(svc, "MAX_SAMPLES", 3)
    mon = _monitor()
    for i in range(6):
        with mon._lock:
            mon._seq += 1
            mon._samples.append({"seq": mon._seq, "cpu": i})
    got = mon.all_samples()
    assert len(got) == 3 and [s["cpu"] for s in got] == [3, 4, 5]
    assert mon.count() == 3


def test_start_fails_when_device_unreadable(monkeypatch):
    mon = _monitor()
    monkeypatch.setattr(mon, "_read_device_info", lambda: None)
    monkeypatch.setattr(mon, "_run", lambda *a, **k: _Proc("", code=1))
    ok, err = mon.start()
    assert ok is False and "设备" in err


# --------------------------------------------------------------------------- #
# 统计与报告
# --------------------------------------------------------------------------- #
def test_summarize():
    assert svc.summarize([]) is None
    s = svc.summarize([1, 2, 3, 4, 100])
    assert s["min"] == 1 and s["max"] == 100 and s["avg"] == 22.0
    assert s["n"] == 5 and s["p95"] == 100


def test_metric_summary_ignores_none():
    samples = [{"cpu": 10.0, "fps": None}, {"cpu": 20.0, "fps": 60.0}]
    ms = svc.metric_summary(samples)
    assert ms["cpu"]["avg"] == 15.0
    assert ms["fps"]["n"] == 1
    assert ms["pss"] is None


def _demo_samples(n=30):
    out = []
    for i in range(n):
        out.append({
            "seq": i + 1, "t": 1793200000.0 + i,
            "cpu": 20.0 + (i % 5), "app_cpu": 6.0, "mem_used": 4000.0 + i,
            "mem_total": 7714.8, "pss": None if i in (3, 4) else 300.0 + i,
            "fps": 59.0 if i % 7 else None, "jank": 2.0,
            "batt": 78, "temp": 31.0 + i * 0.1,
        })
    return out


def test_build_report_html_has_charts_and_summary():
    html = svc.build_report_html(_demo_samples(), {
        "serial": "A1", "model": "Pixel 7", "android": "13", "size": "1080x2340",
        "pkg": "com.foo", "started_at": "2026-10-29 07:00:00", "interval": 1.0})
    assert html.startswith("<!DOCTYPE html>")
    # 每个指标一个 ECharts 容器 + 一份 option + 内联初始化脚本
    assert html.count('class="echart"') == len(svc.METRICS)
    assert html.count('"trigger":"axis"') == len(svc.METRICS)
    assert "echarts.init" in html
    assert "Pixel 7" in html and "com.foo" in html
    assert "P95" in html and "采样明细" in html
    # 只看正文：ECharts 源码里本就有 NaN 之类的字样，不能拿整页判
    assert "nan" not in _report_markup(html).lower()


def test_report_charts_have_hover_tooltips():
    """图表要能悬停看读数：ECharts axis tooltip，离线双击打开就有提示。"""
    samples = _demo_samples(8)
    html = svc.build_report_html(samples, {"serial": "A1"})
    opts = _report_opts(html)
    assert len(opts) == len(svc.METRICS)
    assert all(o["tooltip"]["trigger"] == "axis" for o in opts)
    # 首采样值确实进了曲线数据（cpu=20、mem_used=4000）
    vals = [v for o in opts for _t, v in o["series"][0]["data"]]
    assert 20.0 in vals and 4000.0 in vals


def test_hover_strips_cover_full_plot_area():
    """相邻热区首尾相接，鼠标停在曲线任意位置都能出提示。"""
    samples = [{"t": 1793200000.0 + i, "cpu": 10.0 + i} for i in range(5)]
    svg = svc._svg_chart(samples, "cpu", "#34e0ea", "%")
    assert svg.count('fill="transparent"') == 5
    # 热区必须盖住整个绘图区：第一条左缘 = pad_l，最后一条右缘 ≈ w - pad_r
    first = int(svg.split('fill="transparent"')[0].rsplit('x="', 1)[1].split('"')[0])
    assert first == 44


def test_compare_chart_tooltips_list_every_device():
    """对比图的提示一次列出各台设备的读数，不用来回找线。"""
    t0 = 1793200000.0
    series = [
        ("Pixel7", "#34e0ea", [{"t": t0, "cpu": 11.0}, {"t": t0 + 1, "cpu": 12.0}]),
        ("CarHW", "#a78bfa", [{"t": t0, "cpu": 21.0}, {"t": t0 + 1, "cpu": 22.0}]),
    ]
    svg = svc._svg_compare(series, "cpu", "%")
    assert "<title>" in svg
    assert "Pixel7" in svg and "CarHW" in svg
    assert "11%" in svg and "22%" in svg


def test_build_report_html_handles_empty_and_single():
    """空数据 / 单点都要能出报告（用户可能刚点开始就导出）。"""
    info = {"serial": "A1"}
    assert "<html" in svc.build_report_html([], info)
    assert "<html" in svc.build_report_html(_demo_samples(1), info)


def test_write_report_creates_html_and_csv(tmp_path):
    res = svc.write_report(_demo_samples(), {"serial": "A1:5555", "model": "M"},
                           str(tmp_path))
    assert os.path.isfile(res["html"]) and os.path.isfile(res["csv"])
    assert res["rows"] == 30
    # 无线序列号的冒号不能进文件名（Windows 非法），必须被净化
    assert ":" not in os.path.basename(res["html"])
    head = open(res["csv"], encoding="utf-8-sig").read().splitlines()
    assert head[0].startswith("time,cpu_percent")
    assert len(head) == 31


def test_write_csv_uses_bom_for_excel(tmp_path):
    p = str(tmp_path / "x.csv")
    svc.write_csv(_demo_samples(2), p)
    assert open(p, "rb").read(3) == b"\xef\xbb\xbf"


# --------------------------------------------------------------------------- #
# 卡顿率（区间值）
# --------------------------------------------------------------------------- #
def test_parse_gfxinfo_detail_extracts_janky_frames():
    text = ("Total frames rendered: 5432\n"
            "Janky frames: 123 (2.26%)\n"
            "50th percentile: 6ms\n")
    frames, janky, pct = svc.parse_gfxinfo_detail(text)
    assert frames == 5432 and janky == 123
    assert pct == pytest.approx(2.26)


def test_parse_gfxinfo_detail_partial_rom_output():
    """部分 ROM 只有累计帧数、没有 Janky 行：卡顿率必须是 None（断线）而不是 0。"""
    frames, janky, pct = svc.parse_gfxinfo_detail("Total frames rendered: 900\n")
    assert frames == 900 and janky is None and pct is None
    assert svc.parse_gfxinfo_detail("") == (None, None, None)


def test_jank_window_is_interval_based():
    """区间率只看**新增帧**：300 帧里新增 15 个卡顿帧 → 5%，与累计 1.2% 无关。"""
    assert svc.jank_window(100, 115, 300, 1.2) == pytest.approx(5.0)


def test_jank_window_falls_back_to_cumulative():
    # 没有新帧（界面静止）：累计值才是唯一有意义的口径
    assert svc.jank_window(10, 10, 2, 3.4) == pytest.approx(3.4)
    # 应用重启：janky 计数回退
    assert svc.jank_window(500, 3, 60, 0.5) == pytest.approx(0.5)
    # 缺卡顿帧数：原样返回累计百分比
    assert svc.jank_window(None, 3, 60, 0.5) == pytest.approx(0.5)
    assert svc.jank_window(None, None, None, None) is None
    # 极端：整段都在卡（防止算出 >100%）
    assert svc.jank_window(0, 50, 10, 0.0) == pytest.approx(100.0)


def test_collect_computes_window_jank(monkeypatch):
    """gfxinfo 帧 1000->1060、卡顿 10->13：区间卡顿率 3/60 = 5%，累计 1.00%。"""
    mon = _monitor()
    cur = (_RAW.replace("cpu  1000 100 300 6000", "cpu  1100 100 400 6400")
               .replace("Total frames rendered: 1000", "Total frames rendered: 1060")
               .replace("Janky frames: 10 (1.00%)", "Janky frames: 13 (1.23%)"))
    monkeypatch.setattr(mon, "_run", lambda *a, **k: _Proc(cur))
    mon._prev = mon._diff_state(svc._split_sections(_RAW))
    s = mon._collect()
    assert s["jank"] == pytest.approx(5.0)
    assert s["jank_cum"] == pytest.approx(1.23)


def test_metrics_expose_jank_with_percent_unit():
    keys = [k for k, _t, _u, _m in svc.METRICS]
    assert "jank" in keys
    meta = dict((k, (u, m)) for k, _t, u, m in svc.METRICS)["jank"]
    # 单位是百分比，但**不做 0~100 固定量程**：真实值常年 1~15%，
    # 按 100 画会全压在底部一条线，看不出波动（曲线自适应 + 纳入阈值线）
    assert meta == ("%", None)


def test_report_and_csv_carry_jank(tmp_path):
    samples = _demo_samples()
    html = svc.build_report_html(samples, {"serial": "A1"})
    assert "卡顿率" in html
    p = str(tmp_path / "j.csv")
    svc.write_csv(samples, p)
    head = open(p, encoding="utf-8-sig").read().splitlines()[0]
    assert "jank_percent" in head and "jank_cumulative_percent" in head


# --------------------------------------------------------------------------- #
# 阈值告警
# --------------------------------------------------------------------------- #
def _alert_samples():
    out = []
    for i in range(20):
        out.append({
            "t": 1793200000.0 + i,
            "cpu": 90.0 if i < 5 else 30.0,
            "fps": 30.0 if i < 6 else 58.0,
            "jank": 20.0 if i < 3 else 1.0,
            "temp": 44.0 if i < 2 else 33.0,
        })
    return out


def test_evaluate_alerts_counts_and_ranks_by_ratio():
    alerts = svc.evaluate_alerts(_alert_samples())
    assert [a["key"] for a in alerts] == ["fps", "cpu", "jank", "temp"]
    fps = alerts[0]
    assert fps["count"] == 6 and fps["total"] == 20
    assert fps["ratio"] == pytest.approx(30.0)
    assert fps["worst"] == pytest.approx(30.0)
    assert fps["level"] == "crit"          # 30% ≥ 25% 阈值 → 严重
    assert fps["longest_s"] == pytest.approx(5.0)
    assert "帧率" in fps["rule"] and "<" in fps["rule"]
    # 只有 10% 的温度属于 warn
    assert alerts[-1]["key"] == "temp" and alerts[-1]["level"] == "warn"


def test_evaluate_alerts_clean_and_empty():
    clean = [{"t": i, "fps": 60.0, "jank": 1.0, "cpu": 20.0, "temp": 33.0}
             for i in range(5)]
    assert svc.evaluate_alerts(clean) == []
    assert svc.evaluate_alerts([]) == []
    # 完全没有该指标的数据 → 不误报
    assert svc.evaluate_alerts([{"t": 1.0, "cpu": 10.0}]) == []


def test_evaluate_alerts_single_point_gets_duration():
    """单点超标时长不能显示 0 秒：用平均采样间隔兜底。"""
    samples = [{"t": 100.0, "fps": 60.0}, {"t": 101.0, "fps": 30.0},
               {"t": 102.0, "fps": 60.0}]
    a = svc.evaluate_alerts(samples)
    assert a[0]["count"] == 1
    assert a[0]["longest_s"] == pytest.approx(1.0)


def test_evaluate_alerts_accepts_custom_thresholds():
    samples = [{"t": 1.0, "fps": 50.0}, {"t": 2.0, "fps": 50.0}]
    assert svc.evaluate_alerts(samples) == []
    custom = {"fps": {"min": 55.0}}
    got = svc.evaluate_alerts(samples, custom)
    assert len(got) == 1 and got[0]["ratio"] == pytest.approx(100.0)


def test_chart_tooltip_escapes_series_name():
    """对比报告的 ECharts tooltip 以 innerHTML 渲染 seriesName（设备型号），
    必须做 HTML 转义，否则型号含 <img onerror> 时打开报告即执行脚本。
    """
    evil = '<img src=x onerror="alert(1)">'
    opts = [{"tooltip": {}, "series": [{"name": evil, "data": []}]}]
    html = svc._echarts_script(opts, ["%"], "ec")
    # JS 端必须有转义函数，且 tooltip 拼 seriesName 时调用它
    assert "function eh" in html
    assert "eh(p.seriesName)" in html
    assert "&lt;" in html and "&#39;" in html


def test_report_alert_card_escapes_rule_and_marks_level():
    html = svc.build_report_html(_alert_samples(), {"serial": "A1"})
    assert "阈值告警" in html
    assert "帧率 FPS &lt; 45" in html        # 尖括号必须转义，否则被当标签
    assert '<tr class="crit">' in html
    assert "判定标准" in html


def test_report_without_alerts_still_shows_conclusion():
    html = svc.build_report_html(_demo_samples(), {"serial": "A1"})
    assert "阈值告警" in html
    assert "未触发任何阈值告警" in html


# --------------------------------------------------------------------------- #
# 可配置阈值（表达式解析 / 回写 / 界面元数据）
# --------------------------------------------------------------------------- #
def test_default_threshold_expr_roundtrips():
    """内置基线 -> 表达式 -> 解析回来必须完全一致（否则「恢复默认」会悄悄改值）。"""
    expr = svc.default_threshold_expr()
    assert expr == "fps<45,jank>8,temp>42,cpu>85"
    th, errs = svc.parse_thresholds(expr)
    assert errs == []
    assert th == svc.DEFAULT_THRESHOLDS
    assert svc.format_thresholds(th) == expr


def test_fmt_handles_nonfinite_values():
    """阈值错误文案格式化 inf/NaN 不能抛 OverflowError/ValueError。
    
    回归：config.json 的 "fps<999..."（float→inf）或 UI 传 1e999/"nan"，
    报范围错误时调用 _fmt()，round(inf) 抛 OverflowError，异常直达 js_api，
    启动期阈值全部静默失效。非有限值应原样显示。
    """
    assert svc._fmt(float("inf")) == "inf"
    assert svc._fmt(float("-inf")) == "-inf"
    assert svc._fmt(float("nan")) == "nan"
    assert svc._fmt(float("inf"), "%") == "inf%"


def test_parse_and_build_thresholds_nonfinite_ok():
    """超长数字串 / inf 阈值应安全返回错误文案，不崩溃。"""
    th, errs = svc.parse_thresholds("fps<" + "9" * 309)
    assert errs and "fps" not in th
    th, errs = svc.build_thresholds({"fps": float("inf")})
    assert errs and "fps" not in th


def test_parse_thresholds_empty_means_builtin():
    th, errs = svc.parse_thresholds("")
    assert th == svc.DEFAULT_THRESHOLDS and errs == []
    th, errs = svc.parse_thresholds(None)
    assert th == svc.DEFAULT_THRESHOLDS and errs == []


def test_parse_thresholds_off_disables_all():
    """「off」= 一条都不要。空串不能表达这个语义（空串 = 用内置基线）。"""
    assert svc.parse_thresholds("off") == ({}, [])
    assert svc.parse_thresholds(" OFF ") == ({}, [])
    assert svc.parse_thresholds("none") == ({}, [])


def test_parse_thresholds_is_overriding_not_merging():
    """表达式里没提到的指标就不告警：删掉一段 = 关掉这条，与取消勾选一一对应。"""
    th, errs = svc.parse_thresholds("fps<50")
    assert th == {"fps": {"min": 50.0}} and errs == []
    assert svc.format_thresholds(th) == "fps<50"


def test_parse_thresholds_rejects_wrong_direction():
    """FPS 只能「低于即告警」：写成 fps>50 是笔误，不能当合法阈值静默接受。"""
    th, errs = svc.parse_thresholds("fps>50,jank>8")
    assert "fps" not in th and th.get("jank") == {"max": 8.0}
    assert errs and "只能" in errs[0]


def test_parse_thresholds_rejects_unknown_and_out_of_range():
    th, errs = svc.parse_thresholds("bogus<1")
    assert th == {} and errs and "未知指标" in errs[0]
    _th, errs = svc.parse_thresholds("jank>250")
    assert errs and "合理范围" in errs[0]


def test_parse_thresholds_strict_falls_back_to_builtin():
    """用户刚提交的表达式含非法段 -> 整条作废并回落内置，不能「删一半生效一半」。"""
    th, errs = svc.parse_thresholds("fps<50,wat<1", strict=True)
    assert th == svc.DEFAULT_THRESHOLDS
    assert errs and "未知指标" in errs[0]


def test_parse_thresholds_reports_garbled_segment():
    """连 `key<数字` 形状都不对时必须有错误：errors 为空界面就会当成功保存。"""
    th, errs = svc.parse_thresholds("fps<50,乱写<1")
    assert th == {"fps": {"min": 50.0}}     # 有效段落保留（读历史配置时的抢救）
    assert errs and "无法识别" in errs[0]


def test_parse_thresholds_non_strict_keeps_valid_parts():
    """读历史配置（strict=False）时能救则救：有效段落保留，错误照报。"""
    th, errs = svc.parse_thresholds("fps<50,wat<1")
    assert th == {"fps": {"min": 50.0}} and errs


def test_threshold_items_expose_ui_metadata():
    """界面四行的方向 / 单位 / 理由 / 范围都由后端给出，前端不另抄一份。"""
    items = svc.threshold_items()
    assert [i["key"] for i in items] == ["fps", "jank", "temp", "cpu"]
    fps = items[0]
    assert fps["dir"] == "min" and fps["unit"] == "FPS"
    assert fps["value"] == 45.0 and fps["default"] == 45.0
    assert fps["min"] <= fps["value"] <= fps["max"]
    assert fps["hint"]
    # 关掉某项后 value 为 None，界面靠它显示成未启用
    off = svc.threshold_items({"fps": {"min": 50.0}})
    assert off[0]["value"] == 50.0 and off[1]["value"] is None


# --------------------------------------------------------------------------- #
# 报告：超标色带 + 自定义阈值
# --------------------------------------------------------------------------- #
def _band_samples():
    """FPS：60,60,30,30,60 —— 中间两点跌破 45，应画出一条色带。"""
    t = 1793200000
    out = []
    for i, fps in enumerate([60, 60, 30, 30, 60]):
        out.append({"t": t + i, "cpu": 20.0, "mem_used": 3000.0, "pss": 300.0,
                    "fps": float(fps), "jank": 2.0, "batt": 70.0, "temp": 33.0})
    return out


def test_report_chart_draws_band_for_bad_range():
    html = svc.build_report_html(_band_samples(), {"serial": "A1"})
    fps = next(o for o in _report_opts(html) if o["series"][0]["name"] == "帧率")
    assert "markArea" in fps["series"][0]              # 超标色带
    assert "markLine" in fps["series"][0]              # 阈值虚线
    assert fps["series"][0]["markLine"]["label"]["formatter"] == "≥ 45 FPS"


def test_report_chart_band_only_when_below_threshold():
    """全程 60 FPS 的报告不应该出现任何色带 —— 全都达标却满屏红是最坏的误报。"""
    t = 1793200000
    samples = [{"t": t + i, "fps": 60.0} for i in range(5)]
    html = svc.build_report_html(samples, {"serial": "A1"})
    assert not any("markArea" in o["series"][0] for o in _report_opts(html))


def test_report_accepts_custom_thresholds():
    """用户把 FPS 卡到 58：同一份 60 FPS 数据就变成「不达标」，报告口径必须跟着变。"""
    t = 1793200000
    samples = [{"t": t + i, "fps": 56.0} for i in range(5)]
    assert not any("markArea" in o["series"][0]
                   for o in _report_opts(svc.build_report_html(samples, {})))
    html = svc.build_report_html(samples, {}, {"fps": {"min": 58.0}})
    assert any("markArea" in o["series"][0] for o in _report_opts(html))
    assert "帧率 FPS &lt; 58" in html


def test_report_thresholds_off_shows_disabled_state():
    html = svc.build_report_html(_band_samples(), {}, {})
    assert "本次采样未启用阈值告警" in html
    assert not any("markArea" in o["series"][0] for o in _report_opts(html))


def test_write_report_forwards_thresholds(tmp_path):
    p = svc.write_report(_band_samples(), {"serial": "A1", "interval": 1.0},
                         str(tmp_path), {"fps": {"min": 58.0}})
    body = open(p["html"], encoding="utf-8").read()
    assert "帧率 FPS &lt; 58" in body


# --------------------------------------------------------------------------- #
# 多设备对比报告
# --------------------------------------------------------------------------- #
def _dev_samples(fps, jank=2.0, temp=33.0, cpu=20.0, n=5, t0=1793200000):
    return [{"t": t0 + i, "cpu": cpu, "mem_used": 3000.0, "pss": 300.0,
             "fps": float(fps), "jank": jank, "batt": 70.0, "temp": temp}
            for i in range(n)]


def _entries():
    return [
        {"serial": "S1", "label": "Pixel 7 · 0001",
         "info": {"serial": "S1", "model": "Pixel 7", "android": "13",
                  "size": "1080x2400", "pkg": "com.demo"},
         "samples": _dev_samples(58, jank=2.0, temp=33.0), "interval": 1.0},
        {"serial": "S2", "label": "Pixel 7 · 0002",
         "info": {"serial": "S2", "model": "Pixel 7", "android": "13",
                  "size": "1080x2400", "pkg": "com.demo"},
         "samples": _dev_samples(30, jank=20.0, temp=45.0), "interval": 1.0},
    ]


def test_compare_report_needs_two_devices():
    assert svc.build_compare_html([]) == ""
    assert svc.build_compare_html(_entries()[:1]) == ""


def test_compare_report_has_devices_matrix_and_charts():
    html = svc.build_compare_html(_entries())
    assert "多设备对比性能报告" in html
    assert "Pixel 7 · 0001" in html and "Pixel 7 · 0002" in html
    assert "指标对比" in html and "对比设备" in html
    # 七项指标各一张 ECharts 多线图；图例数据里正好两台设备
    opts = _report_opts(html)
    assert len(opts) == len(svc.METRICS)
    assert all(len(o["legend"]["data"]) == 2 for o in opts)


def test_compare_matrix_marks_worst_device():
    """帧率越低越差：S2（30 FPS）应被标红；两台相同的指标（CPU 都是 20）不标。"""
    html = svc.build_compare_html(_entries())
    rows = [r for r in html.split("<tr>") if "帧率 (FPS)</td>" in r]
    assert len(rows) == 1
    assert '<td class="worst">30' in rows[0]
    cpu_row = [r for r in html.split("<tr>") if ">CPU (" in r][0]
    assert "worst" not in cpu_row          # 并列最差不标红（避免假结论）


def test_compare_alert_table_flags_bad_device():
    html = svc.build_compare_html(_entries())
    assert "阈值告警" in html
    assert "帧率 FPS &lt; 45" in html        # 表头写清判定规则
    assert 'class="crit"' in html or 'class="warn"' in html
    assert "达标" in html                    # S1 的帧率/温度/卡顿都达标


def test_report_escapes_device_metadata():
    """单设备报告的 meta 区同样吃设备端数据（型号 / 序列号 / 包名），必须转义。

    回归：`build_report_html` 早前把 meta 的 value 直接 f-string 拼进正文，而
    `build_compare_html` 对同样字段已 esc_html。伪造型号的恶意设备可用
    `<img src=x onerror=alert(1)>` 注入脚本，用户双击导出报告即中招。
    """
    info = {
        "serial": 'emulator-5554"><script>alert(1)</script>',
        "model": '<img src=x onerror=alert(1)>',
        "android": '<b>14</b>',
        "size": "1080x2400",
        "pkg": 'com.evil"><svg onload=alert(1)>',
        "started_at": "2026-10-29 07:00:00",
        "interval": 1.0,
    }
    html = svc.build_report_html(_demo_samples(3), info)
    body = _report_markup(html)  # 只查正文；内联 ECharts 脚本不参与 HTML 解析
    # 原始标签一个都不能漏进正文，全部以实体形式出现
    for payload in ("<img src=x", "<script>alert(1)</script>", "<b>14</b>",
                    "<svg onload=alert(1)>"):
        assert payload not in body
    assert "&lt;img" in body and "&lt;b&gt;14&lt;/b&gt;" in body
    assert "&lt;svg" in body and "&quot;&gt;" in body


def test_compare_report_escapes_device_label():
    """设备型号来自设备端，可能带尖括号；拼进 HTML 正文必须转义。"""
    e = _entries()
    e[1]["label"] = '<img src=x onerror=alert(1)>'
    html = svc.build_compare_html(e)
    body = _report_markup(html)           # 只看正文，script 内的 JSON 不参与 HTML 解析
    assert "<img src=x" not in body and "&lt;img" in body


def test_compare_report_escapes_script_breakout_in_label():
    """型号里若含 </script>，内联 option 必须转义成 <\\/script>，否则能提前闭合脚本注入。"""
    e = _entries()
    e[1]["label"] = '</script><script>alert(1)</script>'
    html = svc.build_compare_html(e)
    assert "<\\/script" in html
    # 正常只有两个 script 结束标签（ECharts 库 + 初始化脚本），标签内容不得撑出新的
    assert html.count("</script>") == 2


def test_compare_bad_point_cap_covers_whole_span():
    """对比图超标红点上限 400：超了要按**时间均匀抽样**，不能只留前 400 个。

    回归：`bad[:400]` 直接切片 —— 长会话里超标若集中在前半段，后半段会一个
    红点都没有，看图的人由此得出「后半段全达标」的错误结论。这不是性能
    问题，是结论错。
    """
    t0 = 1793200000

    def slow(n):
        return [{"t": t0 + i, "cpu": 20.0, "mem_used": 3000.0, "pss": 300.0,
                 "fps": 30.0, "jank": 15.0, "batt": 70.0, "temp": 40.0}
                for i in range(n)]

    entries = [
        {"serial": "S1", "label": "A",
         "info": {"serial": "S1", "model": "A", "pkg": "com.demo"},
         "samples": slow(2000), "interval": 1.0},
        {"serial": "S2", "label": "B",
         "info": {"serial": "S2", "model": "B", "pkg": "com.demo"},
         "samples": slow(2000), "interval": 1.0},
    ]
    html = svc.build_compare_html(entries, {"fps": {"min": 45.0}})
    # 只有 fps 这一项配了阈值 → 只有它的图带 markLine，用它定位不会认错图
    fps = [o for o in _report_opts(html) if "markLine" in o["series"][0]][0]
    pts = fps["series"][0]["markPoint"]["data"]
    assert len(pts) == 400, len(pts)
    # 最后一个红点必须落在会话末尾附近，而不是第 400 个采样点
    assert pts[-1]["coord"][0] >= (t0 + 1990) * 1000, pts[-1]["coord"][0]


def test_compare_report_without_thresholds():
    html = svc.build_compare_html(_entries(), {})
    assert "本次采样未启用阈值告警" in html
    assert not any("markLine" in s
                   for o in _report_opts(html) for s in o["series"])


def test_write_compare_report_creates_file(tmp_path):
    res = svc.write_compare_report(_entries(), str(tmp_path))
    assert res["devices"] == 2 and os.path.exists(res["html"])
    assert "perf_compare_2_dev_" in os.path.basename(res["html"])
    assert svc.write_compare_report(_entries()[:1], str(tmp_path)) == {}


# --------------------------------------------------------------------------- #
# 目标应用模式：跟随前台 / 锁定包名 / 全系统
# --------------------------------------------------------------------------- #
_SYS_RAW = """@@STAT
cpu  1100 100 400 6400 200 0 50 0 0 0
@@MEM
MemTotal:        7900000 kB
MemFree:          300000 kB
MemAvailable:    3100000 kB
@@BATT
  level: 78
  temperature: 310
  status: 2
"""


def test_system_mode_is_not_a_package():
    """`__system__` 是模式哨兵，不是包名：不能留着当 self.pkg 拼进设备端命令。"""
    mon = svc.PerfMonitor("adb", "S1", 1.0, svc.SYSTEM_PKG)
    assert mon.system_only is True
    assert mon.pkg == "" and mon.auto_pkg is False
    assert mon.mode == "system" and mon.info["pkg_mode"] == "system"
    script = mon._script()
    assert svc.SYSTEM_PKG not in script
    # 全系统不绑进程：脚本里不该出现按包名取数的 dumpsys / pidof
    # （/proc/meminfo 是整机内存，不在此列）
    for bad in ("dumpsys gfxinfo", "dumpsys meminfo", "pidof"):
        assert bad not in script


def test_auto_and_manual_modes():
    auto = svc.PerfMonitor("adb", "S1", 1.0, "")
    assert auto.mode == "auto" and auto.auto_pkg is True and auto.pkg == ""
    manual = svc.PerfMonitor("adb", "S1", 1.0, "com.foo")
    assert manual.mode == "manual" and manual.auto_pkg is False


def test_diff_state_exposes_jank_cum_and_focus():
    """_diff_state 现在一次性把 GFX 的累计卡顿率(jank_cum) 与（跟随前台时的）
    前台包名(focus) 一并返回，_collect 直接复用，不再重复解析 @@GFX 段。"""
    mon = _monitor()
    cur = mon._diff_state(svc._split_sections(_RAW))
    assert cur["jank_cum"] == pytest.approx(1.00)
    # manual 模式不解析 focus（脚本里压根没有 @@FOCUS 段）
    assert cur["focus"] == ""

    auto = svc.PerfMonitor("adb", "S1", 1.0, "")
    raw = _RAW + "@@FOCUS\n  mCurrentFocus=Window{8f u0 com.spotify.music/Player}\n"
    cur2 = auto._diff_state(svc._split_sections(raw))
    assert cur2["focus"] == "com.spotify.music"


def test_auto_mode_script_includes_focus_section():
    """跟随前台模式把前台包名探测并到同一段脚本（@@FOCUS），不再单独起 adb。"""
    auto = svc.PerfMonitor("adb", "S1", 1.0, "")
    script = auto._script()
    assert "FOCUS" in script and "dumpsys window" in script
    # 但脚本里没有按包名取数的命令（此时还没拿到前台包名）
    for bad in ("dumpsys gfxinfo", "dumpsys meminfo", "pidof"):
        assert bad not in script


def test_auto_mode_collect_applies_focus_pkg(monkeypatch):
    """_collect 解析 @@FOCUS 后把前台包名写回 self.pkg / info.pkg，
    后续采样才会带上 GFX / PSS / PID 段。"""
    auto = svc.PerfMonitor("adb", "S1", 1.0, "")
    raw = (_RAW
           + "@@FOCUS\n  mCurrentFocus=Window{8f u0 com.spotify.music/Player}\n")
    monkeypatch.setattr(auto, "_run", lambda *a, **k: _Proc(raw))
    assert auto.pkg == ""
    auto._collect()
    assert auto.pkg == "com.spotify.music"
    assert auto.info["pkg"] == "com.spotify.music"
    # 下一帧脚本已经带上该包名 -> 会采应用级指标
    assert "dumpsys gfxinfo com.spotify.music" in auto._script()


def test_focus_switch_resets_per_pkg_diff_baseline():
    """跟随前台切包时，必须丢弃上一个包的 frames/janky/proc 差分基线。

    gfxinfo 的帧计数是「自进程启动累计」。切包后若拿新包累计值减旧包累计值，
    会算出假的 fps / 卡顿 / 应用 CPU（负差分被吞成 None，正的同样是错数据）。
    _apply_focus 换包时应把 _prev 里这三个按包取数的基线清零，整机 stat 保留。
    """
    auto = svc.PerfMonitor("adb", "S1", 1.0, "")
    auto._prev = {"t": 1.0, "stat": {"total": 100, "idle": 60},
                  "proc": {"utime": 50, "stime": 10},
                  "frames": 1000, "janky": 10, "jank_cum": 1.0,
                  "focus": "com.a.app"}
    auto.pkg = "com.a.app"
    auto._apply_focus({"focus": "com.b.app"})
    assert auto.pkg == "com.b.app"
    assert auto._prev["frames"] is None, "切包后帧基线必须清空"
    assert auto._prev["janky"] is None, "切包后卡顿基线必须清空"
    assert auto._prev["proc"] is None, "切包后应用 CPU 基线必须清空"
    assert auto._prev["stat"] == {"total": 100, "idle": 60}, "整机 stat 与包无关，应保留"


def test_collect_focus_switch_drops_old_pkg_baseline(monkeypatch):
    """[回归] 切包后的下一帧不能拿新包累计值减旧包累计值。

    `_apply_focus` 清的是 `_prev`（旧包），但 `_collect` 随后执行
    `self._prev = cur`，而 cur 的 frames/janky/proc 仍是切包前按旧包采的。
    不把 cur 的这三项也清掉，下一帧就会用新包累计值减旧包累计值，算出
    亿级假 FPS / 假卡顿。
    """
    auto = svc.PerfMonitor("adb", "S1", 1.0, "")
    auto.pkg = "com.a.app"
    auto._prev = {"t": 1.0, "stat": {"total": 100, "idle": 60},
                  "proc": {"utime": 50, "stime": 10},
                  "frames": 1000, "janky": 10, "jank_cum": 1.0,
                  "focus": "com.a.app"}

    def raw(focus, frames):
        return (_RAW.replace("Total frames rendered: 1000",
                             f"Total frames rendered: {frames}")
                + "@@FOCUS\n  mCurrentFocus=Window{8f u0 " + focus + "/Main}\n")

    raws = iter([raw("com.b.app", 5000)])
    monkeypatch.setattr(auto, "_run", lambda *a, **k: _Proc(next(raws)))
    s = auto._collect()                   # 切包帧：A -> B
    assert auto.pkg == "com.b.app"
    assert s["fps"] is None, f"切包当帧不得拿 A/B 差值算 FPS：{s['fps']}"
    assert s["jank"] is None
    assert s["app_cpu"] is None
    assert auto._prev["frames"] is None, "cur 里旧包的帧基线也必须清空"
    assert auto._prev["proc"] is None


def test_focus_unchanged_keeps_diff_baseline():
    """前台包没变时不重置基线，否则每帧都会误清、fps 永远采不到。"""
    auto = svc.PerfMonitor("adb", "S1", 1.0, "")
    auto._prev = {"t": 1.0, "stat": {"total": 100, "idle": 60},
                  "proc": {"utime": 50, "stime": 10},
                  "frames": 1000, "janky": 10, "jank_cum": 1.0,
                  "focus": "com.a.app"}
    auto.pkg = "com.a.app"
    auto._apply_focus({"focus": "com.a.app"})
    assert auto._prev["frames"] == 1000, "同包切换不该清基线"
    assert auto._prev["proc"] == {"utime": 50, "stime": 10}


def test_collect_reuses_gfx_parse_no_double_work(monkeypatch):
    """_collect 直接复用 _diff_state 解析出的 frames/janky/jank_cum，
    不得再调用 parse_gfxinfo_detail（用计数器确认只解析一次）。"""
    import backend.perf_service as svc2
    calls = {"n": 0}
    orig = svc2.parse_gfxinfo_detail

    def spy(text):
        calls["n"] += 1
        return orig(text)

    monkeypatch.setattr(svc2, "parse_gfxinfo_detail", spy)
    mon = _monitor()
    raws = [_RAW, _RAW.replace("cpu  1000 100 300 6000",
                               "cpu  1100 100 400 6400") \
                     .replace("1000\nJanky", "1060\nJanky") \
                     .replace("120 30", "160 30")]
    it = iter(raws[1:])
    monkeypatch.setattr(mon, "_run", lambda *a, **k: _Proc(next(it)))
    mon._prev = mon._diff_state(svc._split_sections(raws[0]))
    mon._collect()
    # 基线 1 次 + 采样 1 次 = 2 次；若 _collect 再解析一次就会变成 3 次
    assert calls["n"] == 2


def test_system_mode_skips_focus_probe(monkeypatch):
    """全系统模式不探前台应用：脚本里不带 @@FOCUS，_collect 也不会改写 pkg。"""
    mon = svc.PerfMonitor("adb", "S1", 1.0, svc.SYSTEM_PKG)
    monkeypatch.setattr(mon, "_run", lambda *a, **k: _Proc(_SYS_RAW))
    script = mon._script()
    assert "FOCUS" not in script and "dumpsys window" not in script
    mon._collect()
    assert mon.pkg == "" and mon.info["pkg"] == ""


def test_system_mode_collect_leaves_app_metrics_empty(monkeypatch):
    """应用级指标（PSS / 帧率 / 卡顿）在全系统模式下必须是 None，
    不能拿整机数字冒充，否则报告里会出现一条语义错误的曲线。"""
    mon = svc.PerfMonitor("adb", "S1", 1.0, svc.SYSTEM_PKG)
    base = _SYS_RAW.replace("cpu  1100 100 400 6400", "cpu  1000 100 300 6000")
    mon._prev = mon._diff_state(svc._split_sections(base))
    monkeypatch.setattr(mon, "_run", lambda *a, **k: _Proc(_SYS_RAW))
    s = mon._collect()
    assert s["cpu"] == pytest.approx(33.3, abs=0.3)
    assert s["mem_used"] is not None
    assert s["pss"] is None and s["fps"] is None and s["jank"] is None
    assert s["batt"] == 78


def test_pkg_display_covers_all_modes():
    assert svc.pkg_display({"pkg": "", "pkg_mode": "system"}) == "全系统（仅整机指标）"
    assert svc.pkg_display({"pkg": "com.foo", "pkg_mode": "auto"}) == "com.foo（跟随前台）"
    assert svc.pkg_display({"pkg": "com.foo", "pkg_mode": "manual"}) == "com.foo"
    assert "跟随前台" in svc.pkg_display({"pkg": "", "pkg_mode": "auto"})
    # 老数据（升级前采的样本）没有 pkg_mode：有包名就显示包名，没有就说整机
    assert svc.pkg_display({"pkg": "com.old"}) == "com.old"
    assert svc.pkg_display({}) == "（整机）"


def test_report_shows_system_mode_label():
    """报告正文「监控应用」一行要能看出这份数据是全系统采的。"""
    entries = _entries()
    for e in entries:
        e["info"] = dict(e["info"], pkg="", pkg_mode="system")
    html = svc.build_compare_html(entries)
    assert "全系统（仅整机指标）" in html


# --------------------------------------------------------------------------- #
# 已安装应用列表（下拉框数据源）
# --------------------------------------------------------------------------- #
def test_parse_package_list_dedupes_and_sorts():
    text = ("package:com.b.app\npackage:com.a.app\npackage:com.a.app\n\n"
            "GCONSOLE: 1 package\n")
    assert svc.parse_package_list(text) == ["com.a.app", "com.b.app"]


def test_parse_package_list_rejects_unsafe_names():
    """包名最终会拼进设备端 shell，带 ; / 空格 的行必须整条丢掉。"""
    text = "package:com.foo;reboot\npackage:com.ok.app\npackage:com a\n"
    assert svc.parse_package_list(text) == ["com.ok.app"]


def test_list_packages_splits_third_party_and_system(monkeypatch):
    out = ("@@TP\npackage:com.tencent.kuwo\npackage:com.android.chrome\n"
           "@@ALL\npackage:com.tencent.kuwo\npackage:com.android.chrome\n"
           "package:com.android.settings\n")
    seen = {}

    def fake_run(args, **kw):
        seen["args"] = args
        return _Proc(out)

    monkeypatch.setattr(svc.subprocess, "run", fake_run)
    r = svc.list_packages("adb", "S1")
    assert r["ok"] is True
    assert r["third"] == ["com.android.chrome", "com.tencent.kuwo"]
    assert r["system"] == ["com.android.settings"]
    assert r["total"] == 3
    assert seen["args"][:3] == ["adb", "-s", "S1"]
    # 一次 adb 调用同时取两份清单：切「含系统应用」时不用再走一次设备
    assert seen["args"].count("shell") == 1


def test_list_packages_reports_adb_failure(monkeypatch):
    monkeypatch.setattr(svc.subprocess, "run",
                        lambda a, **k: _Proc("", code=1, err="device offline"))
    r = svc.list_packages("adb", "S1")
    assert r["ok"] is False and "offline" in r["reason"]


def test_list_packages_empty_device_is_failure(monkeypatch):
    """空列表 ≠ 成功：设备没授权时 pm 也会「正常返回空」，必须当成失败报出来。"""
    monkeypatch.setattr(svc.subprocess, "run", lambda a, **k: _Proc(""))
    r = svc.list_packages("adb", "S1")
    assert r["ok"] is False and "应用" in r["reason"]


# --------------------------------------------------------------------------- #
# CSV 导出：0 与「没采到」必须分得开
# --------------------------------------------------------------------------- #
def test_write_csv_keeps_zero_readings(tmp_path):
    """读数为 0 时不能写成空单元格。

    回归：早前用的是 `s.get(k) or ""`，于是 CPU 0%、应用 CPU 0%、**卡顿率 0%**
    （最常见的一种健康表现）全被写成空。Excel / pandas 会把空当缺测丢弃，
    用户看到的是「卡顿率这一列全程没有数据」，与磁盘上真实采到的「一路 0」
    完全是两回事。
    """
    import csv as _csv
    path = str(tmp_path / "perf.csv")
    n = svc.write_csv([
        {"t": 1000.0, "cpu": 0.0, "app_cpu": 0.0, "mem_used": 0.0,
         "mem_total": 0.0, "pss": 0.0, "fps": 0.0, "jank": 0.0,
         "jank_cum": 0.0, "batt": 0, "temp": 0.0},
        {"t": 1001.0, "cpu": None, "app_cpu": None, "mem_used": None,
         "mem_total": None, "pss": None, "fps": None, "jank": None,
         "jank_cum": None, "batt": None, "temp": None},
    ], path)
    assert n == 2
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(_csv.DictReader(f))
    assert len(rows) == 2
    # 第一行：全是真实的 0，必须原样写出来
    assert rows[0]["cpu_percent"] == "0.0"
    assert rows[0]["app_cpu_percent"] == "0.0"
    assert rows[0]["jank_percent"] == "0.0"
    assert rows[0]["battery_percent"] == "0"
    assert rows[0]["battery_temp_c"] == "0.0"
    # 第二行：确实没采到，才是空
    assert rows[1]["cpu_percent"] == ""
    assert rows[1]["jank_percent"] == ""


def test_start_reports_adb_reason_not_a_guess(monkeypatch):
    """基线读不到时要把 adb 自己的话带出来。

    回归：_baseline() 把返回值与异常一起吞掉，start() 只能报一句「读取设备
    状态失败（设备是否已授权？）」—— 而设备其实是 offline / adb 根本不存在，
    用户照着「去授权」排查，方向完全是错的。
    """
    mon = _monitor()
    monkeypatch.setattr(mon, "_read_device_info", lambda: None)
    monkeypatch.setattr(mon, "_run", lambda *a, **k: _Proc(
        "", code=1, err="error: device offline"))
    ok, err = mon.start()
    assert ok is False and "device offline" in err


def test_start_reports_exception_reason(monkeypatch):
    """adb 调用直接抛异常（找不到 adb / 超时）时同样要给出原因。"""
    mon = _monitor()
    monkeypatch.setattr(mon, "_read_device_info", lambda: None)

    def _boom(*a, **k):
        raise OSError("adb: No such file or directory")

    monkeypatch.setattr(mon, "_run", _boom)
    ok, err = mon.start()
    assert ok is False and "No such file" in err


# --------------------------------------------------------------------------- #
# 增量快照 / 报告体积
# --------------------------------------------------------------------------- #
def test_snapshot_after_ring_trim_still_returns_only_new_samples(monkeypatch):
    """环形缓冲淘汰过样本后，snapshot(since) 仍要只返回「更新的那几条」。

    回归：为了不再每次轮询都全量扫描（前端 0.6s 一次，长会话下上限 2 万点 ×
    多台设备），改成按「seq 连续递增 + 只从头淘汰」直接算出起始下标。算错
    的后果不是报错，而是**少给或多给样本**：少给 → 曲线断在中途；多给 →
    前端按 seq 去重后看起来正常，但增量拉取失去意义。
    """
    monkeypatch.setattr(svc, "MAX_SAMPLES", 4)
    mon = _monitor()
    for i in range(1, 11):                     # seq 1..10，缓冲只剩 7..10
        with mon._lock:
            mon._seq += 1
            mon._samples.append({"seq": mon._seq, "cpu": float(i)})

    assert [s["seq"] for s in mon.all_samples()] == [7, 8, 9, 10]
    assert [s["seq"] for s in mon.snapshot(7)["samples"]] == [8, 9, 10]
    assert [s["seq"] for s in mon.snapshot(9)["samples"]] == [10]
    assert mon.snapshot(10)["samples"] == []
    # since 落在已被淘汰的区间（或 0）时，返回当前缓冲的全部
    assert [s["seq"] for s in mon.snapshot(3)["samples"]] == [7, 8, 9, 10]
    assert mon.snapshot(0)["count"] == 4


def _dense_samples(n=8000, spike_at=None, spike=100.0):
    t0 = 1793200000.0
    out = []
    for i in range(n):
        cpu = 20 + (i % 30) * 0.5
        if spike_at is not None and i == spike_at:
            cpu = spike
        out.append({"t": t0 + i, "seq": i + 1, "cpu": cpu, "app_cpu": cpu / 2,
                    "mem_used": 3000 + i % 200, "mem_total": 7800,
                    "pss": 220 + i % 50, "fps": 58 - (i % 12),
                    "jank": 1 + i % 3, "jank_cum": 100 + i,
                    "batt": 88, "temp": 33 + (i % 5) * 0.2})
    return out


def test_chart_thinning_keeps_every_column_extreme():
    """降采样的唯一铁律：同一像素列的最高/最低点必须留下。

    去掉中间值不会改变可见形状，但**丢掉极值就是丢掉结论** —— 掉一次帧、
    CPU 冲一次顶，恰恰是用户翻报告时要找的那一下。
    """
    seg = [(100.0, 50.0), (100.2, 10.0), (100.6, 90.0), (100.9, 40.0),
           (101.0, 40.0), (101.1, 41.0), (102.0, 30.0), (103.0, 33.0)]
    thin = svc._thin_seg(seg, max_points=2)          # 强制走降采样分支
    assert thin[0] == seg[0], "首点必须保留（面积图的起点）"
    assert thin[-1] == seg[-1], "末点必须保留（面积图的终点）"
    for col, lo, hi in ((100, 10.0, 90.0), (101, 40.0, 41.0)):
        ys = [y for x, y in thin if int(x) == col]
        assert lo in ys and hi in ys, (col, ys)
    # 每列最多两个点（首/末所在的边界列会额外保留端点，最多三个）
    counts = {}
    for x, _y in thin:
        counts[int(x)] = counts.get(int(x), 0) + 1
    assert counts[101] <= 2 and counts[102] <= 2, counts
    assert max(counts.values()) <= 3, counts


def test_chart_path_is_thinned_but_spike_survives():
    """两万个采样点的图不能按点数线性膨胀，但尖峰必须还在图上。"""
    samples = _dense_samples(8000, spike_at=4000, spike=100.0)
    svg = svc._svg_chart(samples, "cpu", "#34e0ea", "%", 100)
    d = re.findall(r'd="([^"]+)"', svg)
    coords = [p for one in d for p in re.findall(r"[ML]([0-9.]+) ([0-9.]+)", one)]
    assert len(coords) <= 1500 * 2, "折线点数应被压到绘图区宽度的两倍以内"
    # cap=100 → 纵轴 0..100，尖峰值 100 落在绘图区上沿 y=pad_t=12
    assert ("12.0" in {y for _x, y in coords}), "尖峰被降采样丢掉了"


def test_echart_downsample_keeps_time_order_and_extremes():
    """ECharts 抽稀：时间必须严格递增，极值必须留下。

    回归：picks 原按「首 / 末 / 极小 / 极大」的收集顺序直接追加，输出点的
    时间戳就成段倒错（4000 点实测 28 处逆序）。ECharts 的 time 轴按数组顺序
    连线、不会替你排序 —— 曲线在每个桶里来回折返，图能画出来、看着也有
    起伏，但形状是错的，lttb 采样也跟着失效。这是「不报错但结论错」。
    """
    t0 = 1793200000
    pts = [(t0 * 1000 + i * 1000, 95.0 if i % 7 == 3 else 20.0)
           for i in range(4000)]
    out = svc._downsample(pts, cap=100)
    ts = [p[0] for p in out]
    assert ts == sorted(ts), "抽稀后时间轴必须严格升序"
    assert len(out) <= 100, len(out)
    assert any(v == 95.0 for _t, v in out), "周期性尖峰被抽稀丢掉了"
    assert out[0] == pts[0] and out[-1] == pts[-1], "首末点必须保留"


def test_echart_downsample_keeps_none_gaps_and_small_series():
    """断线用 None 表示：抽稀不能把它变成 0 或补齐；点本来就少时原样返回。"""
    t0 = 1793200000
    pts = [(t0 + i, None if i in (0, 500, 3999) else 30.0 + i % 9)
           for i in range(4000)]
    out = svc._downsample(pts, cap=200)
    assert out[0][1] is None and any(v is None for _t, v in out)
    assert [p[0] for p in out] == sorted(p[0] for p in out)
    small = [(1, 1.0), (2, 2.0)]
    assert svc._downsample(small, cap=900) == small


def test_report_states_reason_when_echarts_init_fails():
    """ECharts 初始化失败必须**说出来**，不能留七个空白块。

    回归：服务端只判断「库文件在不在」。文件在、但对方浏览器内核过旧或安全
    软件拦了脚本时，`echarts.init` 会抛错 —— 没有兜底就是 180px 空白，读者
    会以为「这次没采到数据」，而不是「图表没画出来」。这是纯粹的静默失败。
    """
    html = svc.build_report_html(_demo_samples(30), {"serial": "A1"})
    assert 'typeof echarts==="undefined"' in html, "库未加载的分支必须存在"
    assert "图表初始化失败" in html and "ECharts 未加载" in html
    assert "try{var c=echarts.init" in html, "init 必须包 try/catch"
    assert "try{c.resize();}" in html, "resize 失败也不许把整段脚本炸掉"


def test_report_html_size_stays_bounded_for_long_sessions():
    """一小时以上的会话（8000 点）报告不能涨到几 MB —— 双击打开会卡住。

    回归：折线按采样点数逐点输出，8000 点 × 6 张图 ≈ 1.9MB；降采样后与
    样本数基本无关（悬停热区按像素列合并，上限 760 条/图）。
    """
    html = svc.build_report_html(_dense_samples(8000), {"serial": "A1"})
    assert len(html.encode("utf-8")) < 1.2 * 1024 * 1024, len(html)


# --------------------------------------------------------------------------- #
# 多台设备「停止监控」的收尾
# --------------------------------------------------------------------------- #
class _SlowMon:
    """真实线程的采样会话替身：收到信号后还要 0.5 秒才退（模拟卡在 adb 里）。"""

    def __init__(self):
        self._ev = threading.Event()
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def _run(self):
        self._ev.wait(5)
        time.sleep(0.5)

    def request_stop(self):
        self._ev.set()

    def join_stop(self, timeout=3.0):
        self._th.join(timeout)

    def alive(self):
        return self._th.is_alive()


def test_stop_monitors_signals_all_before_waiting():
    """多台收尾必须「先全部置信号、再等」：逐台 stop 会把等待累加成卡死。

    回归：PerfMonitor.stop() = 置信号 + join(3s)，而采样线程多数时间卡在
    `adb shell` 里（超时 8s），join 必然等满。4 台设备点「停止」要卡 12 秒，
    关窗口同样要 12 秒才消失 —— 用户看到的是「点停止没反应 / 程序关不掉」。
    """
    mons = [_SlowMon() for _ in range(3)]
    t0 = time.time()
    svc.stop_monitors(mons)
    spent = time.time() - t0
    assert spent < 1.1, "三台各 0.5 秒：并行收尾应约 0.5 秒，实际 %.2f 秒" % spent
    assert not any(m.alive() for m in mons)


def test_stop_monitors_falls_back_to_plain_stop():
    """只实现了 stop() 的对象也必须被停掉（接口不全 ≠ 可以漏）。"""
    class _Legacy:
        def __init__(self):
            self.stopped = 0

        def stop(self):
            self.stopped += 1

    m = _Legacy()
    svc.stop_monitors([m, None])
    assert m.stopped == 1


def test_evaluate_alerts_clock_rollback_never_negative():
    """系统时钟回拨（时间倒流）时，超标时长兜底不能为负。

    回归：单点超标用 pts[-1].t - pts[0].t 兜底，t 来自 time.time()，
    时钟回拨时 span < 0 → 报告出现「持续 -10.0 秒」。
    """
    samples = [{"t": 100.0, "fps": 10.0}, {"t": 90.0, "fps": 10.0}]
    a = svc.evaluate_alerts(samples)
    assert a and a[0]["longest_s"] >= 0.0
    assert "持续 -" not in str(a)


# ------------------------- 监测项设置（metrics 裁剪） ----------------------
def test_normalize_metrics_defaults_and_filters():
    """非法/空回落全部；合法项按 METRICS 声明顺序去重返回。"""
    allk = svc.ALL_METRICS
    assert svc.normalize_metrics(None) == allk
    assert svc.normalize_metrics([]) == allk
    assert svc.normalize_metrics(["bogus", ""]) == allk
    assert svc.normalize_metrics("batt") == ("batt",)
    assert svc.normalize_metrics(["temp", "cpu", "temp", None, 7]) == ("cpu", "temp")


def test_script_skips_unmonitored_sections():
    """关掉的指标连设备端 adb 命令都不跑——这是「监测项设置」的核心语义。"""
    mon = svc.PerfMonitor("adb", "S1", 1.0, "com.foo", metrics=["cpu", "fps"])
    script = mon._script()
    # 仍采 STAT（CPU 差分 + start 的健康探针）与 GFX（fps 需要）
    assert "@@STAT" in script and "gfxinfo" in script
    # 不采电量/温度、内存、PSS
    assert "dumpsys battery" not in script and "@@BATT" not in script
    assert "@@MEM" not in script and "/proc/meminfo" not in script
    assert "@@PSS" not in script and "dumpsys meminfo" not in script
    # 锁定包名（manual）模式本就不需要探前台
    assert "@@FOCUS" not in script
    # 跟随前台 + fps 仍要探（探到才有 pkg 可喂给 gfxinfo）
    auto = svc.PerfMonitor("adb", "S1", 1.0, "", metrics=["fps"])
    assert "@@FOCUS" in auto._script() and "gfxinfo" not in auto._script()


def test_script_skips_focus_when_no_app_metrics():
    """跟随前台模式下若应用级指标全关，连前台包名探测都不必做。"""
    mon = svc.PerfMonitor("adb", "S1", 1.0, "", metrics=["cpu", "batt"])
    script = mon._script()
    assert mon.auto_pkg is True
    assert "@@FOCUS" not in script and "dumpsys window" not in script
    assert "dumpsys battery" in script and "@@STAT" in script


def test_script_always_keeps_stat_for_health_check():
    """即便 CPU 不在监测项里，STAT 段也必须保留——start() 靠它判设备在线。"""
    mon = svc.PerfMonitor("adb", "S1", 1.0, "com.foo", metrics=["temp"])
    assert "@@STAT" in mon._script()
    assert "@@BATT" in mon._script()


def test_collect_with_trimmed_script_returns_none_for_off_metrics():
    """缺段的 sample 字段是 None（不是崩溃/空串），消费侧按「没采到」处理。"""
    class R:
        returncode = 0
        stdout = "@@STAT\ncpu  200 0 100 800 0 0 0 0 0 0\n@@BATT\nlevel: 55\n"
        stderr = ""

    mon = svc.PerfMonitor("adb", "S1", 1.0, "com.foo", metrics=["cpu", "temp"])
    mon._run = lambda *a, **kw: R()
    # 先给 CPU 一份差分基线（正常由 _baseline 建立，这里直接注入省一次 adb）
    mon._prev = {"t": time.time() - 1,
                 "stat": svc.parse_proc_stat("cpu  100 0 100 800 0 0 0 0 0 0")}
    s = mon._collect()
    assert s["cpu"] is not None and s["batt"] == 55
    assert s["mem_used"] is None and s["pss"] is None and s["fps"] is None
    assert s["jank"] is None and s["temp"] is None


def test_report_hides_unmonitored_metrics():
    """报告不残留被关掉指标的统计行与空图卡（CSV 列仍稳定）。"""
    html = svc.build_report_html(
        _demo_samples(), {"serial": "A1"}, metrics=["cpu", "fps"])
    markup = _report_markup(html)
    assert "CPU (%)" in markup and "帧率 (FPS)" in markup
    assert "电量 (%)" not in markup and "电池温度 (℃)" not in markup
    assert markup.count('class="echart"') == 2
