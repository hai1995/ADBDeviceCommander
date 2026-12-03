# -*- coding: utf-8 -*-
"""Monkey 压力测试 API 单测：参数校验 / 命令落点 / 状态统计 / 停止清理。

全部桩掉 subprocess（不真跑 adb），只验证安全边界与编排逻辑。
"""
import time

import pytest

import backend.controller as ctrl
from backend.controller import WebApi
from core import monkey as monkey_core


class _R:
    def __init__(self, out="", err="", code=0):
        self.stdout, self.stderr, self.returncode = out, err, code


class _FakeProc:
    """假 Popen：stdout 是有限行，wait 立即返回。"""

    def __init__(self, lines, code=0):
        self.stdout = list(lines)
        self._code = code
        self.terminated = False

    def __iter__(self):
        return iter(self.stdout)

    @property
    def stdout(self):
        return self._lines

    @stdout.setter
    def stdout(self, v):
        self._lines = v

    def wait(self, timeout=None):
        return self._code

    def poll(self):
        return self._code

    def terminate(self):
        self.terminated = True


@pytest.fixture
def api():
    a = WebApi()
    a.state.adb_path = "adb"
    a.devices.device_state = {"A1": "device", "A2": "device"}
    a.devices.device_model = {"A1": "Pixel", "A2": "Tablet"}
    a.devices.device_checked = {"A1": True, "A2": True}
    yield a
    try:
        a.workers.shutdown(timeout=1.0)
    except Exception:
        pass


def _wait_done(api, serial, timeout=2.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        run = api._monkey_runs.get(serial, {})
        if run.get("done"):
            return run
        time.sleep(0.01)
    return api._monkey_runs.get(serial, {})


def test_start_rejects_bad_params_before_adb(api, monkeypatch):
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    # 非法包名
    res = api.monkey_start("A1", packages=["com.foo;id"], event_count=100)
    assert res["ok"] is False
    # 非法事件数
    res = api.monkey_start("A1", packages=[], event_count=0)
    assert res["ok"] is False
    assert not calls, "校验失败绝不启动任何 adb 进程"


def test_start_no_device(api, monkeypatch):
    api.devices.device_checked = {}
    res = api.monkey_start(None, packages=[], event_count=10)
    assert res["ok"] is False
    assert "勾选设备" in res["reason"]


def test_start_builds_correct_command(api, monkeypatch):
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    res = api.monkey_start(
        "A1", packages=["com.foo", "com.bar"], event_count=500,
        throttle=100, seed=7, ignore_crashes=True)
    assert res["ok"] is True
    assert res["devices"] == ["A1"]
    cmd = calls[0][0]
    assert cmd[:4] == ["adb", "-s", "A1", "shell"]
    assert cmd[4] == ("monkey -p com.foo -p com.bar -s 7 --throttle 100 "
                      "--ignore-crashes 500")
    _wait_done(api, "A1")


def test_start_system_wide_no_package(api, monkeypatch):
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    res = api.monkey_start("A1", packages=[], event_count=1000)
    assert res["ok"] is True
    assert calls[0][0][4] == "monkey 1000"
    _wait_done(api, "A1")


def test_start_all_checked_devices(api, monkeypatch):
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    res = api.monkey_start(None, packages=["com.foo"], event_count=10)
    assert res["ok"] is True
    assert set(res["devices"]) == {"A1", "A2"}
    assert len(calls) == 2
    for s in ("A1", "A2"):
        _wait_done(api, s)


def test_start_skips_device_already_running(api, monkeypatch):
    calls = []
    # 第一个测试留一个 done=True 的会话，这里用未完成的会话模拟「在跑」。
    api._monkey_runs["A1"] = {"done": False, "proc": None, "script": "",
                              "desc": "", "started": time.time(), "output": [],
                              "events": 0, "crashes": 0, "anrs": 0,
                              "exit": None, "stopped": False, "error": ""}
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    res = api.monkey_start(None, packages=[], event_count=10)
    assert res["ok"] is True
    assert res["devices"] == ["A2"], "A1 已跑，跳过；只对 A2 启动"
    assert len(calls) == 1
    _wait_done(api, "A2")
    # 恢复避免 fixture 清理报错
    api._monkey_runs["A1"]["done"] = True


def test_worker_collects_stats_and_output(api, monkeypatch):
    lines = [
        "** Monkey v64",
        "Events injected: 100",
        "// CRASH: com.foo (pid 123)",
        "// NOT RESPONDING: com.bar",
        "Events injected: 350",
        "## Network stats",
    ]
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(lines, code=0))
    api.monkey_start("A1", packages=["com.foo"], event_count=500)
    run = _wait_done(api, "A1")
    assert run["events"] == 350, "以最后一条 Events injected 为准"
    assert run["crashes"] == 1
    assert run["anrs"] == 1
    assert "Network stats" in run["output"][-1]
    assert run["exit"] == 0


def test_worker_exception_marks_done(api, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("adb gone")
    monkeypatch.setattr(ctrl.subprocess, "Popen", boom)
    api.monkey_start("A1", packages=[], event_count=10)
    run = _wait_done(api, "A1")
    assert run["done"] is True
    assert "adb gone" in run["error"]


def test_state_snapshot(api, monkeypatch):
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(["Events injected: 5"]))
    api.monkey_start("A1", packages=[], event_count=10)
    _wait_done(api, "A1")
    res = api.monkey_state()
    assert res["ok"] is True
    assert res["running"] is False
    by_serial = {r["serial"]: r for r in res["runs"]}
    assert by_serial["A1"]["events"] == 5
    assert "script" in by_serial["A1"]


def test_stop_sends_killall_and_terminates(api, monkeypatch):
    # 直接构造「正在运行」的会话（proc 登记、done=False），避免 worker 读空
    # 输出后瞬间结束造成的竞态 —— 这里验证的是停止逻辑本身。
    proc = _FakeProc([])
    api._monkey_runs["A1"] = {
        "done": False, "proc": proc, "script": "monkey 1000",
        "desc": "全系统，1000 次事件", "started": time.time(),
        "output": [], "events": 0, "crashes": 0, "anrs": 0,
        "exit": None, "stopped": False, "error": "",
    }
    runs = []
    monkeypatch.setattr(ctrl.subprocess, "run",
                        lambda *a, **k: runs.append(a[0]) or _R())
    res = api.monkey_stop("A1")
    assert res["ok"] is True
    assert res["stopped"] == ["A1"]
    assert any(cmd[-1] == monkey_core.STOP_SCRIPT for cmd in runs)
    assert proc.terminated is True


def test_stop_no_running_returns_ok(api):
    res = api.monkey_stop("A1")
    assert res["ok"] is True
    assert res["stopped"] == []


def test_shutdown_cleanup(api, monkeypatch):
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "run",
                        lambda *a, **k: calls.append(a[0]) or _R())
    api._monkey_runs["A1"] = {
        "done": False, "proc": _FakeProc([]), "script": "", "desc": "",
        "started": time.time(), "output": [], "events": 0, "crashes": 0,
        "anrs": 0, "exit": None, "stopped": False, "error": "",
    }
    api._monkey_cleanup()
    run = api._monkey_runs["A1"]
    assert run["done"] is True and run["stopped"] is True
    assert any(c[-1] == monkey_core.STOP_SCRIPT for c in calls)
