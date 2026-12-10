# -*- coding: utf-8 -*-
"""Monkey 报告渲染单测：崩溃栈/ANR 提取 + 文本报告结构。"""
from core import monkey_report as mr


def test_extract_crash_stack():
    output = [
        "Events injected: 5",
        "// CRASH: com.foo",
        "// Short Msg: java.lang.RuntimeException",
        "java.lang.RuntimeException: boom",
        "    at com.foo.Main.onCreate(Main.java:10)",
        "Events injected: 6",
    ]
    incidents = mr.extract_incidents(output)
    assert len(incidents) == 1
    assert incidents[0]["kind"] == "crash"
    assert "java.lang.RuntimeException: boom" in incidents[0]["lines"]
    assert "    at com.foo.Main.onCreate(Main.java:10)" in incidents[0]["lines"]


def test_extract_anr():
    output = [
        "// NOT RESPONDING: com.bar",
        "ANR in com.bar",
        "  Reason: Input dispatching timed out",
        "Events injected: 3",
    ]
    incidents = mr.extract_incidents(output)
    assert len(incidents) == 2  # NOT RESPONDING 一段 + ANR in 一段
    assert any(i["kind"] == "anr" for i in incidents)
    assert any("Input dispatching timed out" in l
               for i in incidents for l in i["lines"])


def test_extract_fatal_exception():
    output = [
        "12-03 10:00:00 E AndroidRuntime: FATAL EXCEPTION: main",
        "java.lang.IllegalStateException: bad",
        "    at com.x.Y.z(Y.java:1)",
        "Monkey finished",
    ]
    incidents = mr.extract_incidents(output)
    assert len(incidents) == 1
    assert incidents[0]["kind"] == "crash"
    assert "java.lang.IllegalStateException: bad" in incidents[0]["lines"]


def test_extract_no_incidents_from_plain_output():
    output = [
        "Events injected: 10",
        "## Network stats: elapsed time=1000ms",
        "Monkey finished",
    ]
    assert mr.extract_incidents(output) == []


def test_extract_caps_incidents():
    output = []
    for _ in range(100):
        output += ["// CRASH: com.foo", "  at boom", "Events injected: 1"]
    assert len(mr.extract_incidents(output)) <= mr._MAX_INCIDENTS


def test_build_report_structure():
    runs = [{
        "serial": "A1", "script": "monkey -p com.foo 100",
        "desc": "指定应用(com.foo)，100 次事件", "events": 100,
        "crashes": 1, "anrs": 0, "elapsed": 12.5, "exit": 0,
        "stopped": False, "auto_stopped": False, "error": "",
        "output": ["Events injected: 100", "// CRASH: com.foo",
                   "java.lang.RuntimeException: x", "Monkey finished"],
    }]
    text = mr.build_report(runs, generated_at="2026-01-01 00:00:00")
    assert "Monkey 测试报告" in text
    assert "2026-01-01 00:00:00" in text
    assert "设备：A1" in text
    assert "monkey -p com.foo 100" in text
    assert "合计：崩溃 1 次 / ANR 0 次" in text
    assert "崩溃栈 / ANR（1 段）" in text
    assert "java.lang.RuntimeException: x" in text
    assert "结束原因：正常结束" in text


def test_build_html_report_structure_and_stats():
    """HTML 报告：概览统计、问题分布、设备统计表与明细齐全，数字口径正确。"""
    runs = [
        {"serial": "A1", "script": "monkey -p com.foo 400",
         "desc": "指定应用(com.foo)，400 次事件", "events": 400,
         "crashes": 1, "anrs": 0, "elapsed": 60, "exit": 0,
         "stopped": False, "auto_stopped": False, "error": "",
         "output": ["// CRASH: com.foo", "java.lang.RuntimeException: x",
                    "Monkey finished"]},
        {"serial": "B2", "script": "monkey 600", "desc": "",
         "events": 600, "crashes": 0, "anrs": 2, "elapsed": 120, "exit": 0,
         "stopped": True, "auto_stopped": False, "error": "",
         "output": ["// NOT RESPONDING: com.bar", "ANR in com.bar"]},
    ]
    page = mr.build_html_report(runs, generated_at="2026-01-01 00:00:00")
    assert page.startswith("<!DOCTYPE html>")
    assert "Monkey 测试报告" in page
    assert "2026-01-01 00:00:00" in page
    # 概览口径：事件 / 崩溃 / ANR / 问题设备 / 平均耗时
    assert "共 2 台设备注入 1000 次事件，1 台出现崩溃、1 台出现 ANR" in page
    assert "平均每台耗时 1 分 30 秒" in page
    assert "2.5‰" in page and "3.3‰" in page   # 每千事件问题率
    # 三个区块都在
    assert "问题分布" in page and "设备统计" in page and "逐设备明细" in page
    assert "java.lang.RuntimeException: x" in page
    assert "手动/定时停止" in page
    # 自包含：不引用外部资源（断网可看）
    assert "http://" not in page and "https://" not in page


def test_build_html_report_escapes_untrusted_output():
    """monkey 输出 / 序列号属不可信输入，必须转义，不能拼出可执行标签。"""
    runs = [{
        "serial": '<img src=x onerror="alert(1)">',
        "script": "<script>alert(2)</script>",
        "desc": "<b>desc</b>", "events": 10, "crashes": 0, "anrs": 0,
        "elapsed": 1, "output": ["<script>alert(3)</script>",
                                 "<b>boom</b>"],
    }]
    page = mr.build_html_report(runs, generated_at="t")
    assert "<script>alert(2)</script>" not in page
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in page
    assert "<img src=x" not in page
    assert "&lt;img src=x" in page
    assert "<b>boom</b>" not in page
    assert "&lt;b&gt;boom&lt;/b&gt;" in page


def test_build_html_report_empty_runs():
    page = mr.build_html_report([], generated_at="t")
    assert page.startswith("<!DOCTYPE html>")
    assert "没有 Monkey 运行记录" in page
    assert page.rstrip().endswith("</html>")


def test_build_report_uses_saved_incidents_when_output_truncated():
    """回归：崩溃早已滚出 output 尾部时，报告仍要列出崩溃栈。

    现场：报告顶部「崩溃 1 次」，下方却写「崩溃栈 / ANR（0 段）／未发现」，
    而日志目录里的 incidents.txt 明明有崩溃记录——output 只保留尾部 200 行。
    """
    runs = [{
        "serial": "A1", "events": 999, "crashes": 1, "anrs": 0,
        "elapsed": 1148, "exit": None, "stopped": True,
        "auto_stopped": False, "error": "",
        "output": ["Events injected: 999", "Touch event"],
        "incidents": [{
            "kind": "crash",
            "lines": ["// CRASH: com.foo",
                      "java.lang.RuntimeException: boom"],
        }],
    }]
    text = mr.build_report(runs)
    assert "崩溃栈 / ANR（1 段）" in text
    assert "java.lang.RuntimeException: boom" in text
    assert "未发现崩溃栈或 ANR" not in text


def test_build_report_counts_without_stack_does_not_claim_none():
    """有崩溃计数但确实没摘到栈时，提示要指向原始记录，而不是「未发现」。"""
    runs = [{
        "serial": "A1", "events": 999, "crashes": 1, "anrs": 0,
        "elapsed": 60, "exit": 0, "stopped": False,
        "auto_stopped": False, "error": "",
        "output": ["Events injected: 999"],
    }]
    text = mr.build_report(runs)
    assert "未提取到完整堆栈" in text
    assert "未发现崩溃栈或 ANR" not in text


def test_build_report_auto_stopped_reason():
    runs = [{
        "serial": "A2", "events": 5, "crashes": 0, "anrs": 0,
        "elapsed": 60, "exit": None, "stopped": True, "auto_stopped": True,
        "error": "", "output": ["Events injected: 5"],
    }]
    text = mr.build_report(runs)
    assert "定时自动停止" in text


def test_build_report_empty():
    text = mr.build_report([])
    assert "设备数量：0" in text
    assert "合计：崩溃 0 次 / ANR 0 次" in text


def test_classify_line_variants():
    """classify_line 是崩溃/ANR 判定的唯一口径：标准与变体都要识别。"""
    assert mr.classify_line("// CRASH: com.foo") == "crash"
    assert mr.classify_line("//CRASH: com.foo") == "crash"        # 无空格
    assert mr.classify_line("//  CRASH: com.foo") == "crash"      # 多空格
    assert mr.classify_line("12-03 E AndroidRuntime: FATAL EXCEPTION: main") == "crash"
    assert mr.classify_line("// NOT RESPONDING: com.bar") == "anr"
    assert mr.classify_line("ANR in com.bar") == "anr"
    assert mr.classify_line("ANR in") == "anr"                    # 行尾无包名
    assert mr.classify_line("Events injected: 3") is None
    assert mr.classify_line("  at com.foo.Main.run") is None


def test_summarize_apps_groups_by_package():
    """应用维度统计：按包名聚合崩溃 / ANR，并保留涉及设备。"""
    runs = [
        {"serial": "A1", "events": 100, "crashes": 2, "anrs": 0,
         "output": [
             "// CRASH: com.foo",
             "// CRASH: com.foo",
             "// CRASH: com.baz",
         ]},
        {"serial": "B2", "events": 100, "crashes": 0, "anrs": 1,
         "output": ["ANR in com.bar (com.bar/.Main)"]},
        {"serial": "C3", "events": 100, "crashes": 0, "anrs": 0,
         "output": [
             "12-03 E AndroidRuntime: FATAL EXCEPTION: main",
             "Process: com.native, PID: 9",
         ]},
    ]
    apps = mr.summarize_apps(runs)
    by_pkg = {a["package"]: a for a in apps}
    assert by_pkg["com.foo"]["crashes"] == 2
    assert by_pkg["com.baz"]["crashes"] == 1
    assert by_pkg["com.bar"]["anrs"] == 1
    assert by_pkg["com.native"]["crashes"] == 1     # Process: 行兜底识别
    assert by_pkg["com.foo"]["devices"] == ["A1"]
    assert apps[0]["package"] == "com.foo"          # 合计最高排最前


def test_build_html_report_app_stats_section():
    """可视化报告要能回答「哪些 App 崩溃 / ANR」。"""
    runs = [{
        "serial": "A1", "events": 100, "crashes": 1, "anrs": 1,
        "elapsed": 5, "output": [
            "// CRASH: com.foo",
            "ANR in com.bar (com.bar/.Main)",
        ]},
    ]
    page = mr.build_html_report(runs, generated_at="t")
    assert "应用问题统计" in page
    assert "com.foo" in page and "com.bar" in page
    assert "<td>（未识别包名）</td>" not in page
    # 应用行合计与概览崩溃 / ANR 数一致（1 崩溃、1 ANR）
    assert '<td class="num">1</td><td class="num">0</td>' in page
    assert '<td class="num">0</td><td class="num">1</td>' in page


def test_build_html_report_app_stats_unidentified_and_escaped():
    """识别不出包名的段落单列；包名同样属于不可信输入，必须转义。"""
    runs = [{
        "serial": "A1", "events": 10, "crashes": 1, "anrs": 0,
        "elapsed": 1, "output": ["// CRASH: " + "<script>alert(1)</script>"],
    }]
    page = mr.build_html_report(runs, generated_at="t")
    assert "<td>（未识别包名）</td>" in page
    assert "<script>alert(1)</script>" not in page


def test_build_html_report_app_stats_empty():
    runs = [{"serial": "A1", "events": 10, "crashes": 0, "anrs": 0,
             "elapsed": 1, "output": ["Events injected: 10"]}]
    page = mr.build_html_report(runs, generated_at="t")
    assert "应用问题统计" in page
    assert "未从 Monkey 输出中识别到崩溃 / ANR 记录" in page
