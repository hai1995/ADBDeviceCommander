# -*- coding: utf-8 -*-
"""相对超时必须使用单调时钟：墙钟被 NTP 校准 / 手动改时间时不得死等或提前放弃。

回归场景只在**被测模块**替换 `time` 引用（保留真实 monotonic / sleep），
不修改全局 time 模块，避免扰动 pytest / threading 自身计时。
"""
import threading
import time
from types import SimpleNamespace

import backend.controllers.commands as cmd_mod
import backend.controllers.update as upd_mod
import backend.logcat_service as ls_mod
import backend.screen_service as ss_mod
from backend.workers import Workers


class WallClockJump:
    """只让墙钟 time.time() 发生跳变，其余时钟 API 原样透传。"""

    def __init__(self, real, offset):
        self._real = real
        self._offset = offset

    def time(self):
        return self._real.time() + self._offset

    def __getattr__(self, name):
        return getattr(self._real, name)


def _jump(monkeypatch, mod, offset):
    monkeypatch.setattr(mod, "time", WallClockJump(time, offset))


def test_interruptible_sleep_survives_wall_clock_backward_jump(monkeypatch):
    """墙钟回拨 1 小时时，命令间 delay 仍按真实时长结束，不能永远卡住。"""
    _jump(monkeypatch, cmd_mod, -3600.0)
    fake = SimpleNamespace(
        _ws_cur=lambda: None,
        _ws_session=lambda *a, **k: None,
        state=SimpleNamespace(shutting_down=False),
    )
    done = threading.Event()

    def run():
        cmd_mod.CommandMixin._interruptible_sleep(fake, 0.15)
        done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert done.wait(2.0), "墙钟回拨后 delay 死等（说明仍用 time.time 计算 deadline）"
    t.join(1.0)


def test_update_sleep_survives_wall_clock_forward_jump(monkeypatch):
    """墙钟前跳 12 小时时，更新轮询不得提前结束退化为满速空转。"""
    _jump(monkeypatch, upd_mod, 12 * 3600.0)
    state = SimpleNamespace(shutting_down=False)
    fake = SimpleNamespace(state=state)
    done = threading.Event()

    def run():
        upd_mod.UpdateMixin._update_sleep(fake, 1.0)
        done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert not done.wait(0.25), "墙钟前跳后更新等待立刻结束（会高频打更新源触发限流）"
    state.shutting_down = True
    assert done.wait(2.0)
    t.join(1.0)


def test_wait_device_back_survives_wall_clock_backward_jump(monkeypatch):
    """墙钟回拨时等设备重启仍会在 max_wait 到期后放弃，不能把关闭流程拖死。"""
    _jump(monkeypatch, ss_mod, -3600.0)
    monkeypatch.setattr(ss_mod.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=1, stdout="offline"))
    svc = object.__new__(ss_mod.VideoRecorder)
    svc.adb = "adb"
    result = []

    def run():
        result.append(svc._wait_device_back("SER", max_wait_s=0.3, interval_s=0.1))

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(3.0)
    assert not t.is_alive(), "墙钟回拨后等待设备重启死等"
    assert result == [False]


def test_logcat_wait_reconnect_survives_wall_clock_backward_jump(monkeypatch):
    """墙钟回拨时 Logcat 重连等待应正常超时，不能永久挂住抓取线程。"""
    _jump(monkeypatch, ls_mod, -3600.0)
    monkeypatch.setattr(ls_mod, "LOGCAT_CAP_RECONNECT_MAX_S", 0.3)
    monkeypatch.setattr(ls_mod, "LOGCAT_CAP_RECONNECT_POLL_S", 0.05)
    monkeypatch.setattr(ls_mod, "device_present", lambda *a, **k: False)
    cap = object.__new__(ls_mod.LogcatCapture)
    cap.adb_path = "adb"
    cap._lock = threading.Lock()
    cap._stopreq = set()
    cap._reconn_wake = {}
    cap._files = {}

    result = []

    def run():
        result.append(cap._wait_reconnect("SER"))

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(3.0)
    assert not t.is_alive(), "墙钟回拨后 Logcat 重连等待死等"
    assert result == ["timeout"]


def test_workers_shutdown_uses_monotonic_deadline(monkeypatch):
    """关闭等待同样不依赖墙钟；时钟跳变时仍按真实超时收尾。"""
    _jump(monkeypatch, __import__("backend.workers", fromlist=["Workers"]), -3600.0)
    w = Workers()
    ev = threading.Event()
    w.spawn("job", lambda: ev.wait(0.1))
    assert w.shutdown(timeout=1.0) == 0
    ev.set()
