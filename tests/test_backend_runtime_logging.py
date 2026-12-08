# -*- coding: utf-8 -*-
"""细粒度运行日志的后端埋点守卫测试。

覆盖三层：
  * API 包装：所有 js_api 调用都留下方法名 / 耗时 / 结果，异常与凭据都处理正确；
  * 全局错误：面向用户的 err/alert 状态自动记录且节流；
  * 前端上报 / 内存日志查看入口：让「界面没反应」也能在缓冲里找到证据。

日志同时记录在进程内存的环形缓冲（core.runtime_log）与按天切分的日志文件，
断言统一读 rl.recent()（文件写入由 test_core_runtime_log 覆盖）。
"""
import logging

import pytest

from backend.bus import BackendBus
from backend.controller import WebApi
from backend.controllers.settings import SettingsMixin
from core import runtime_log as rl


@pytest.fixture
def memlog():
    rl.shutdown()
    # DEBUG：默认 INFO 下成功调用不记录，测试要验证「细粒度」就得开到 DEBUG
    rl.setup(stderr=False, level=logging.DEBUG)
    yield rl
    rl.shutdown()


def _read():
    return "\n".join(rl.recent())


def _api():
    """只构造状态与服务对象，不启动 shell / 后台线程。"""
    return WebApi(auto_update=False, session_factory=lambda **kw: object())


def test_api_call_logged(memlog):
    _api().config_info()
    text = _read()
    assert "api.call" in text
    assert "method=config_info" in text
    assert "ms=" in text


def test_api_failed_result_is_warning(memlog):
    """ws_close 对默认工作区返回 ok=False —— 业务失败应提级为 WARNING。"""
    api = _api()
    res = api.ws_close("w1")
    assert res["ok"] is False
    text = _read()
    assert "method=ws_close" in text
    assert "WARNING" in text


def test_api_exception_logged_and_redacted(memlog, monkeypatch):
    def boom(self, ws=None):
        raise RuntimeError("token=abcdef123456")

    monkeypatch.setattr(WebApi, "ws_close", boom)
    api = _api()
    with pytest.raises(RuntimeError):
        api.ws_close("w2")
    text = _read()
    assert "api.error" in text
    assert "RuntimeError" in text
    assert "abcdef123456" not in text


def test_api_quiet_methods_not_logged_on_success(memlog):
    api = _api()
    assert api.take_events() == []
    assert "method=take_events" not in _read()


def test_status_error_logged_and_throttled(memlog):
    api = _api()
    api._push_status("err", "唯一测试错误文本-日志节流")
    api._push_status("err", "唯一测试错误文本-日志节流")
    text = _read()
    assert text.count("ui.status") == 1
    assert "唯一测试错误文本-日志节流" in text


def test_status_info_not_logged(memlog):
    _api()._push_status("info", "普通提示不应写运行日志")
    assert "普通提示不应写运行日志" not in _read()


def test_bus_backpressure_logged(memlog):
    bus = BackendBus(max_pending_lines=1)
    bus.push("console", {"kind": "out", "text": "x" * 200})
    bus.push("console", {"kind": "out", "text": "y" * 200})
    text = _read()
    assert "bus.backpressure" in text
    assert "dropped_lines=" in text


def test_frontend_report_logged_and_redacted(memlog):
    res = SettingsMixin().report_frontend_log(
        "error", "JS 崩了 password=hunter2", {"source": "app.js", "line": 42})
    assert res["ok"] is True
    text = _read()
    assert "frontend.report" in text
    assert "JS 崩了" in text
    assert "hunter2" not in text
    assert "source=app.js" in text


def test_frontend_report_reserved_named_fields(memlog):
    """extra 里与 event() 保留参数同名的键不能让整条上报抛 TypeError。

    回归：前端传 {"level": ...} / {"message": ...} 时 `**fields` 重复关键字，
    上报直接异常丢失，日志里连一条都看不到。
    """
    res = SettingsMixin().report_frontend_log(
        "error", "带保留键的上报",
        {"level": "debug", "message": "m", "scope": "s", "action": "a", "k": "v"})
    assert res["ok"] is True
    text = _read()
    assert "frontend.report" in text
    assert "x_level=debug" in text
    assert "k=v" in text


def test_frontend_report_dedup(memlog):
    m = SettingsMixin()
    assert m.report_frontend_log("error", "重复的上报文本")["ok"] is True
    assert m.report_frontend_log("error", "重复的上报文本")["dedup"] is True
    assert _read().count("frontend.report") == 1


def _settings_mixin():
    m = SettingsMixin()
    m._push_status = lambda *a, **kw: None  # 纯 mixin 单测补上播报通道
    return m


def test_runtime_log_info_reports_memory_and_file(memlog):
    """配置页展示入口：返回缓冲行数 + 日志目录 / 当前文件（供「打开目录」）。"""
    info = _settings_mixin().runtime_log_info()
    assert info["ok"] is True
    assert info["mode"] == "memory+file"
    assert info["count"] == memlog.count() > 0
    assert info["max"] == memlog._MAX_RECORDS
    assert info["dir"] == memlog.log_dir()
    assert info["file"] == memlog.current_file()
    assert info["keep"] == memlog._KEEP_DAYS


def test_runtime_log_recent_returns_lines_and_text(memlog):
    m = _settings_mixin()
    rl.event("probe", "recent", note="内存日志查看")
    res = m.runtime_log_recent(10)
    assert res["ok"] is True
    assert res["count"] == memlog.count()
    assert res["returned"] == len(res["lines"]) <= 10
    assert any("probe.recent" in ln for ln in res["lines"])
    assert "probe.recent" in res["text"]
    assert "内存日志查看" in res["text"]
    # 行文本与缓冲原文一致：复制出去的内容即程序内记录
    assert res["text"] == "\n".join(memlog.recent(res["returned"]))


def test_runtime_log_recent_limit_clamped(memlog):
    m = _settings_mixin()
    for i in range(5):
        rl.event("clamp", "tick", i=i)
    total = memlog.count()
    assert m.runtime_log_recent(3)["returned"] == 3
    assert m.runtime_log_recent(0)["returned"] == 0
    assert m.runtime_log_recent("bad")["returned"] == min(total, 400)
    assert m.runtime_log_recent(999999)["returned"] == total
