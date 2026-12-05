# -*- coding: utf-8 -*-
"""core.runtime_log —— 运行日志基础设施守卫测试。

重点守住三条不能退让的底线：
  1. 写日志永远不能把业务抛崩（写盘失败 / __str__ 失败都要吞）；
  2. 凭据（token / password）不能落盘，连 traceback 里也不能；
  3. setup 幂等 + 目录回退，程序目录只读时仍能写日志。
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


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_setup_is_idempotent(tmp_path):
    p1 = rl.setup(log_dir=str(tmp_path), stderr=False)
    p2 = rl.setup(log_dir=str(tmp_path / "ignored"), stderr=False)
    assert p1 == p2
    assert rl.log_path() == p1
    # pytest 的日志捕获插件会在 logger 上挂自己的 handler；只断言我们自己
    # 的 handler 不重复即可，不能假设整个 handler 列表的长度。
    file_handlers = [h for h in rl._logger.handlers
                     if isinstance(h, logging.handlers.RotatingFileHandler)]
    assert len(file_handlers) == 1


def test_setup_falls_back_when_dir_unwritable(tmp_path, monkeypatch):
    """程序目录写不进去时退回候选目录，而不是让程序启动失败。"""
    blocked = tmp_path / "blocked"
    blocked.write_text("占用这个路径，让 makedirs 失败", encoding="utf-8")
    good = tmp_path / "good"
    monkeypatch.setattr(
        rl, "_candidate_dirs", lambda log_dir=None: [str(blocked), str(good)])
    p = rl.setup(stderr=False)
    assert p is not None
    assert p.startswith(str(good))
    rl.event("fallback", "ok")
    assert "fallback.ok" in _read(p)


def test_event_writes_structured_fields(tmp_path):
    p = rl.setup(log_dir=str(tmp_path), stderr=False)
    rl.event("record", "start", level="WARNING", serial="abc:5555", count=3)
    text = _read(p)
    assert "WARNING" in text
    assert "record.start" in text
    assert "serial=abc:5555" in text
    assert "count=3" in text
    assert rl._SESSION in text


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


def test_error_masks_traceback(tmp_path):
    p = rl.setup(log_dir=str(tmp_path), stderr=False)
    try:
        raise ValueError("bad password=hunter2 ghp_" + "c" * 30)
    except ValueError as ex:
        rl.error("update", ex, host="github.com")
    text = _read(p)
    assert "update.error" in text
    assert "ValueError" in text
    assert "hunter2" not in text
    assert "cccc" not in text
    assert "Traceback" in text


def test_timed_logs_duration_without_swallowing_exception(tmp_path):
    p = rl.setup(log_dir=str(tmp_path), stderr=False)
    with pytest.raises(ValueError):
        with rl.timed("diag", "collect", serial="s1"):
            raise ValueError("boom")
    text = _read(p)
    assert "diag.collect.begin" in text
    assert "diag.error" in text
    assert "ms=" in text


def test_event_accepts_string_level(tmp_path):
    p = rl.setup(log_dir=str(tmp_path), stderr=False)
    rl.event("ui", "status", level="error", text="x")
    assert "ERROR" in _read(p)


def test_event_before_setup_initializes_logs(tmp_path, monkeypatch):
    """业务模块可能在 main() 之前记日志（如 import 期异常）：必须自动初始化。"""
    monkeypatch.setenv("ADBDC_LOG_DIR", str(tmp_path))
    rl.event("early", "boot")
    assert rl.log_path() is not None
    assert "early.boot" in _read(rl.log_path())


def test_logger_level_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ADBDC_LOG_LEVEL", "DEBUG")
    rl.setup(log_dir=str(tmp_path), stderr=False)
    assert rl._logger.level == logging.DEBUG
