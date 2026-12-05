# -*- coding: utf-8 -*-
"""细粒度运行日志的后端埋点守卫测试。

覆盖三层：
  * API 包装：所有 js_api 调用都留下方法名 / 耗时 / 结果，异常与凭据都处理正确；
  * 全局错误：面向用户的 err/alert 状态自动落盘且节流；
  * 前端上报 / 日志目录入口：让「界面没反应」也能在 runtime.log 里找到证据。
"""
import logging

import pytest

from backend.bus import BackendBus
from backend.controller import WebApi
from backend.controllers import settings as settings_mod
from backend.controllers.settings import SettingsMixin
from core import runtime_log as rl


@pytest.fixture
def logfile(tmp_path):
    rl.shutdown()
    # DEBUG：默认 INFO 下成功调用不落盘，测试要验证「细粒度」就得开到 DEBUG
    p = rl.setup(log_dir=str(tmp_path), stderr=False, level=logging.DEBUG)
    yield p
    rl.shutdown()


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _api():
    """只构造状态与服务对象，不启动 shell / 后台线程。"""
    return WebApi(auto_update=False, session_factory=lambda **kw: object())


def test_api_call_logged(logfile):
    _api().config_info()
    text = _read(logfile)
    assert "api.call" in text
    assert "method=config_info" in text
    assert "ms=" in text


def test_api_failed_result_is_warning(logfile):
    """ws_close 对默认工作区返回 ok=False —— 业务失败应提级为 WARNING。"""
    api = _api()
    res = api.ws_close("w1")
    assert res["ok"] is False
    text = _read(logfile)
    assert "method=ws_close" in text
    assert "WARNING" in text


def test_api_exception_logged_and_redacted(logfile, monkeypatch):
    def boom(self, ws=None):
        raise RuntimeError("token=abcdef123456")

    monkeypatch.setattr(WebApi, "ws_close", boom)
    api = _api()
    with pytest.raises(RuntimeError):
        api.ws_close("w2")
    text = _read(logfile)
    assert "api.error" in text
    assert "RuntimeError" in text
    assert "abcdef123456" not in text


def test_api_quiet_methods_not_logged_on_success(logfile):
    api = _api()
    assert api.take_events() == []
    assert "method=take_events" not in _read(logfile)


def test_status_error_logged_and_throttled(logfile):
    api = _api()
    api._push_status("err", "唯一测试错误文本-日志节流")
    api._push_status("err", "唯一测试错误文本-日志节流")
    text = _read(logfile)
    assert text.count("ui.status") == 1
    assert "唯一测试错误文本-日志节流" in text


def test_status_info_not_logged(logfile):
    _api()._push_status("info", "普通提示不应写运行日志")
    assert "普通提示不应写运行日志" not in _read(logfile)


def test_bus_backpressure_logged(logfile):
    bus = BackendBus(max_pending_lines=1)
    bus.push("console", {"kind": "out", "text": "x" * 200})
    bus.push("console", {"kind": "out", "text": "y" * 200})
    text = _read(logfile)
    assert "bus.backpressure" in text
    assert "dropped_lines=" in text


def test_frontend_report_logged_and_redacted(logfile):
    res = SettingsMixin().report_frontend_log(
        "error", "JS 崩了 password=hunter2", {"source": "app.js", "line": 42})
    assert res["ok"] is True
    text = _read(logfile)
    assert "frontend.report" in text
    assert "JS 崩了" in text
    assert "hunter2" not in text
    assert "source=app.js" in text


def test_frontend_report_dedup(logfile):
    m = SettingsMixin()
    assert m.report_frontend_log("error", "重复的上报文本")["ok"] is True
    assert m.report_frontend_log("error", "重复的上报文本")["dedup"] is True
    assert _read(logfile).count("frontend.report") == 1


def _settings_mixin():
    m = SettingsMixin()
    m._push_status = lambda *a, **kw: None  # 纯 mixin 单测补上播报通道
    return m


def test_runtime_log_info_and_open_dir(logfile, tmp_path, monkeypatch):
    m = _settings_mixin()
    info = m.runtime_log_info()
    assert info["ok"] is True
    assert info["path"] == logfile
    assert info["dir"] == str(tmp_path)

    opened = []
    monkeypatch.setattr(settings_mod.subprocess, "Popen",
                        lambda args: opened.append(args))
    res = m.open_log_dir()
    assert res["ok"] is True
    assert opened


def test_open_log_dir_without_log_returns_reason(tmp_path):
    rl.shutdown()
    res = _settings_mixin().open_log_dir()
    assert res["ok"] is False
    assert res["reason"] == "no_log_dir"
