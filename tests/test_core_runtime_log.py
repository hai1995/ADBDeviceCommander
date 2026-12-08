# -*- coding: utf-8 -*-
"""core.runtime_log —— 运行日志基础设施守卫测试。

重点守住三条不能退让的底线：
  1. 记日志永远不能把业务抛崩（__str__ 失败 / 格式化失败都要吞）；
  2. 凭据（token / password）不能进日志，连 traceback 里也不能；
  3. setup 幂等 + 全程内存环形缓冲：**不创建任何目录 / 文件**
     （用户反馈程序目录旁多出 logs 文件夹观感差，已整体取消落盘）。
"""
import logging

import pytest

from core import runtime_log as rl


@pytest.fixture(autouse=True)
def _isolated_log():
    """每个用例独占一份日志状态，不污染其它测试的模块单例。"""
    rl.shutdown()
    yield
    rl.shutdown()


def _text():
    return "\n".join(rl.recent())


def test_setup_is_idempotent():
    rl.setup(stderr=False)
    rl.event("boot", "first")
    rl.setup(stderr=False)
    rl.event("boot", "second")
    # 只有一份内存 handler，不会重复初始化 / 清空缓冲
    mem_handlers = [h for h in rl._logger.handlers
                    if isinstance(h, rl._MemoryHandler)]
    assert len(mem_handlers) == 1
    lines = rl.recent()
    assert any("boot.first" in ln for ln in lines)
    assert any("boot.second" in ln for ln in lines)


def test_setup_creates_no_dirs_or_files(tmp_path):
    """核心回归：日志只存内存，不在程序目录创建 logs 目录或 runtime.log。"""
    before = set(tmp_path.iterdir())
    rl.setup(stderr=False)
    rl.event("io", "probe", path=str(tmp_path))
    rl.error("io", RuntimeError("x"))
    after = set(tmp_path.iterdir())
    assert before == after, "setup / 记日志不得创建任何文件"
    assert not (tmp_path / "logs").exists()
    # 真正的价值断言：内容确实进了内存缓冲
    assert "io.probe" in _text()


def test_event_records_structured_fields():
    rl.setup(stderr=False)
    rl.event("record", "start", level="WARNING", serial="abc:5555", count=3)
    text = _text()
    assert "WARNING" in text
    assert "record.start" in text
    assert "serial=abc:5555" in text
    assert "count=3" in text
    assert rl._SESSION in text


def test_recent_returns_snapshot_and_respects_limit():
    rl.setup(stderr=False)
    for i in range(10):
        rl.event("loop", "tick", i=i)
    all_lines = rl.recent()
    assert len(all_lines) >= 10
    tail = rl.recent(3)
    assert len(tail) == 3
    assert tail == all_lines[-3:]
    assert rl.recent(0) == []
    # 快照：外部改返回列表不影响缓冲
    all_lines.pop()
    assert len(rl.recent()) >= 10


def test_memory_ring_buffer_capacity(monkeypatch):
    """环形缓冲：超过上限时最旧的行被淘汰，新行保留。"""
    from collections import deque
    monkeypatch.setattr(rl, "_MEM", deque(maxlen=5))
    rl.setup(stderr=False)
    for i in range(8):
        rl.event("loop", "tick", i=i)
    lines = rl.recent()
    assert len(lines) == 5
    assert "i=7" in lines[-1]
    assert not any("i=0" in ln for ln in lines), "最旧的行应被淘汰"


def test_redact_masks_secrets_but_keeps_paths():
    assert rl.redact("password=hunter2") == "password=***"
    # 字段赋值已整体打码（看不到 ghp_ 前缀也算安全）；独立出现的令牌前缀
    # 则由专门的正则兜住。
    masked = rl.redact("token=ghp_" + "a" * 30)
    assert "token=***" == masked
    assert "ghp_***" in rl.redact("see ghp_" + "a" * 30)
    assert "github_pat_***" in rl.redact("github_pat_" + "b" * 30)
    assert "Bearer ***" in rl.redact("Authorization: Bearer abc.def")
    # 路径是排障关键信息，不能被误伤
    assert rl.redact(r"C:\Users\alice\Documents\out") == r"C:\Users\alice\Documents\out"


def test_redact_truncates_long_values():
    out = rl.redact("x" * 1000, limit=40)
    assert len(out) < 80
    assert "截断" in out


def test_error_masks_traceback():
    rl.setup(stderr=False)
    try:
        raise ValueError("bad password=hunter2 ghp_" + "c" * 30)
    except ValueError as ex:
        rl.error("update", ex, host="github.com")
    text = _text()
    assert "update.error" in text
    assert "ValueError" in text
    assert "hunter2" not in text
    assert "cccc" not in text
    assert "Traceback" in text


def test_timed_logs_duration_without_swallowing_exception():
    rl.setup(stderr=False)
    with pytest.raises(ValueError):
        with rl.timed("diag", "collect", serial="s1"):
            raise ValueError("boom")
    text = _text()
    assert "diag.collect.begin" in text
    assert "diag.error" in text
    assert "ms=" in text


def test_event_accepts_string_level():
    rl.setup(stderr=False)
    rl.event("ui", "status", level="error", text="x")
    assert "ERROR" in _text()


def test_event_before_setup_initializes_in_memory():
    """业务模块可能在 main() 之前记日志（如 import 期异常）：必须自动初始化。"""
    rl.event("early", "boot")
    assert rl.count() > 0
    assert "early.boot" in _text()


def test_logger_level_from_env(monkeypatch):
    monkeypatch.setenv("ADBDC_LOG_LEVEL", "DEBUG")
    rl.setup(stderr=False)
    assert rl._logger.level == logging.DEBUG


def test_shutdown_keeps_recent_readable():
    rl.setup(stderr=False)
    rl.event("life", "cycle")
    n = rl.count()
    assert n > 0
    rl.shutdown()
    assert rl._logger is None
    # shutdown 不清缓冲（会多一条 runtime.stopped 收尾事件）：recent() 仍能
    # 读到最后内容，退出前后的现场不丢。
    assert rl.count() >= n
    assert "life.cycle" in _text()
    assert "runtime.stopped" in _text()
