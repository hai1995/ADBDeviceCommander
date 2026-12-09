# -*- coding: utf-8 -*-
"""core.monkey_log 纯逻辑门禁：分段落盘 + 崩溃/ANR 即时保存。"""
import os

from core import monkey_log as ml


def test_safe_name():
    assert ml.safe_name("emulator-5554") == "emulator-5554"
    assert ml.safe_name("192.168.1.5:5555") == "192.168.1.5_5555"
    assert ml.safe_name("") == "device"


def test_segment_writer_rotates_by_lines(tmp_path):
    w = ml.SegmentedWriter(str(tmp_path), "monkey", max_lines=3, max_bytes=10 ** 9)
    for i in range(7):
        w.write(f"line {i}")
    w.close()
    assert len(w.files) == 3, w.files
    # 每段≤3 行
    for f in w.files:
        with open(f, encoding="utf-8") as fh:
            assert len(fh.readlines()) <= 3
    total = sum(len(open(f, encoding="utf-8").readlines()) for f in w.files)
    assert total == 7


def test_segment_writer_rotates_by_bytes(tmp_path):
    w = ml.SegmentedWriter(str(tmp_path), "log", max_lines=10 ** 6, max_bytes=30)
    for i in range(10):
        w.write("x" * 12)
    w.close()
    assert len(w.files) > 1, "字节阈值应触发切段"
    for f in w.files:
        assert os.path.getsize(f) <= 30


def test_segment_writer_flushes_each_line(tmp_path):
    """不 close 也能读到已写行（行缓冲 + flush，进程被杀不丢）。"""
    w = ml.SegmentedWriter(str(tmp_path), "m", max_lines=100, max_bytes=10 ** 9)
    w.write("hello")
    with open(w.current_file, encoding="utf-8") as fh:
        assert "hello" in fh.read()
    w.close()


def test_incident_writer_captures_crash_stack(tmp_path):
    p = str(tmp_path / "incidents.txt")
    iw = ml.IncidentWriter(p)
    assert iw.feed("Events injected: 5") is False
    assert iw.feed("// CRASH: com.foo") is True
    iw.feed("java.lang.RuntimeException: boom")
    iw.feed("    at com.foo.Main.onCreate(Main.java:10)")
    iw.feed("Events injected: 6")  # 边界，闭合
    iw.close()
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "[crash] #1" in text
    assert "java.lang.RuntimeException: boom" in text
    assert "    at com.foo.Main.onCreate(Main.java:10)" in text
    assert iw.incidents == 1


def test_incident_writer_captures_anr_and_multiple(tmp_path):
    p = str(tmp_path / "incidents.txt")
    iw = ml.IncidentWriter(p)
    iw.feed("// NOT RESPONDING: com.bar")
    iw.feed("  Reason: Input dispatching timed out")
    iw.feed("Events injected: 2")
    iw.feed("12-03 10:00:00 E AndroidRuntime: FATAL EXCEPTION: main")
    iw.feed("java.lang.IllegalStateException: bad")
    iw.close()  # 未闭合段也要收尾
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "[anr] #1" in text and "[crash] #2" in text
    assert "Input dispatching timed out" in text
    assert "IllegalStateException: bad" in text
    assert iw.incidents == 2


def test_incident_writer_caps_each_incident(tmp_path):
    """`--ignore-crashes` 时崩溃块后没有边界行，单段必须有行数上限。"""
    p = str(tmp_path / "incidents.txt")
    iw = ml.IncidentWriter(p, max_lines=5)
    iw.feed("// CRASH: com.foo")
    for i in range(20):
        iw.feed(f"frame {i}")
    # 截断后仍能识别下一段
    iw.feed("// NOT RESPONDING: com.bar")
    iw.feed("ANR stack")
    iw.close()
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "----- [truncated] -----" in text
    assert "frame 0" in text and "frame 4" not in text
    assert "[anr] #2" in text and "ANR stack" in text
    assert iw.incidents == 2


def test_session_dir_safe(tmp_path):
    d = ml.session_dir(str(tmp_path), "192.168.1.5:5555", "20260101_120000")
    assert d.endswith("monkey_192.168.1.5_5555_20260101_120000")
