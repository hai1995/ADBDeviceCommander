# -*- coding: utf-8 -*-
"""屏幕参数（分辨率 / 密度）校验与 API 单测。

纯逻辑锁参数白名单；API 锁命令落点、非法参数不下发、失败翻译。
"""
import pytest

import backend.controller as ctrl
from backend.controller import WebApi
from core import screenparams as sp


class _R:
    def __init__(self, out="", err="", code=0):
        self.stdout, self.stderr, self.returncode = out, err, code


@pytest.fixture
def api():
    a = WebApi()
    a.state.adb_path = "adb"
    a.devices.device_state = {"A1": "device"}
    a.devices.device_model = {"A1": "Pixel"}
    a.devices.device_checked = {"A1": True}
    yield a
    try:
        a.workers.shutdown(timeout=1.0)
    except Exception:
        pass


def _patch_run(monkeypatch, fn):
    monkeypatch.setattr(ctrl.subprocess, "run", fn)


# --------------------------------------------------------------------------- #
# core.screenparams 纯逻辑
# --------------------------------------------------------------------------- #
def test_valid_size():
    assert sp.valid_size("720x1280")
    assert sp.valid_size("1920X1080")
    assert not sp.valid_size("")
    assert not sp.valid_size("abc")
    assert not sp.valid_size("720x1280;rm")   # shell 元字符
    assert not sp.valid_size("72x1280")       # 位数不足
    assert not sp.valid_size("720x")          # 缺高


def test_valid_density():
    assert sp.valid_density("480")
    assert sp.valid_density(320)
    assert not sp.valid_density("")
    assert not sp.valid_density("abc")
    assert not sp.valid_density("12")         # 太小
    assert not sp.valid_density("9999")       # 太大
    assert not sp.valid_density("480;id")     # 注入串


def test_build_script():
    # 多条设备端命令必须以 ; 分隔成单条脚本（否则 adb 用空格拼成一条，参数错位）
    assert sp.build("720x1280", "320") == "wm size 720x1280; wm density 320"
    assert sp.build("1920x1080", None) == "wm size 1920x1080"
    assert sp.build(None, "480") == "wm density 480"
    assert sp.build(None, None) is None
    assert sp.build("bad", "320") is None
    assert sp.build("720x1280", "bad") is None


# --------------------------------------------------------------------------- #
# WebApi.screen_params_set / reset
# --------------------------------------------------------------------------- #
def test_set_builds_adb_shell_command(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    res = api.screen_params_set("A1", "720x1280", "320")
    assert res["ok"] is True
    assert calls == [["adb", "-s", "A1", "shell",
                      "wm size 720x1280; wm density 320"]]


def test_set_defaults_to_first_controlled(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    res = api.screen_params_set(None, "1080x1920", None)
    assert res["ok"] is True
    assert calls[0][:3] == ["adb", "-s", "A1"]


def test_set_rejects_invalid_params(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    assert api.screen_params_set("A1", "bad;id", "320")["ok"] is False
    assert api.screen_params_set("A1", "720x1280", "9999")["ok"] is False
    assert api.screen_params_set("A1", None, None)["ok"] is False
    assert not calls, "非法参数绝不能下发到 adb"


def test_reset_uses_wm_reset(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    res = api.screen_params_reset("A1")
    assert res["ok"] is True
    assert calls == [["adb", "-s", "A1", "shell",
                      "wm size reset; wm density reset"]]


def test_set_reports_adb_failure(api, monkeypatch):
    _patch_run(monkeypatch, lambda cmd, **kw: _R("", "error: device offline", 1))
    res = api.screen_params_set("A1", "720x1280", "320")
    assert res["ok"] is False
    assert "offline" in res["reason"] or "失败" in res["reason"]


def test_no_device(api, monkeypatch):
    api.devices.device_checked = {}
    assert api.screen_params_set(None, "720x1280", "320")["ok"] is False
    assert api.screen_params_reset(None)["ok"] is False
