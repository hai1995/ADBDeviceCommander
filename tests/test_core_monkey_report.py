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
