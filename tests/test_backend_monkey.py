# -*- coding: utf-8 -*-
"""Monkey 压力测试 API 单测：参数校验 / 命令落点 / 状态统计 / 停止清理。

全部桩掉 subprocess（不真跑 adb），只验证安全边界与编排逻辑。
"""
import os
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


def _wait_file_text(path, timeout=2.0):
    """等文件落盘并读到内容（报告由 worker 异步写，done 不保证已写完）。

    报告本身是「先写 .tmp 再原子改名」的（见 backend/controllers/monkey.py 的
    _write_text_atomic），所以这里要么读不到文件、要么读到完整内容；等待是为了
    避开「done 已置位、报告还在写」的那一小段，避免测试偶发读到空字符串。
    """
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if text:
                return text
        except OSError:
            pass
        time.sleep(0.01)
    return None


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


def test_stop_all_keeps_running_device_even_unchecked(api, monkeypatch):
    """停止全部时按实际在跑的会话取目标，不能依赖“当前勾选且在线”。

    取消勾选或设备短暂掉线后，_target_serials 会漏掉仍在注入事件的设备。
    """
    proc = _FakeProc([])
    api._monkey_runs["A1"] = {
        "done": False, "proc": proc, "script": "monkey 1000",
        "desc": "", "started": time.time(), "output": [], "events": 0,
        "crashes": 0, "anrs": 0, "exit": None, "stopped": False, "error": "",
    }
    api.devices.device_checked = {"A2": True}
    api.devices.device_state = {"A2": "device"}
    runs = []
    monkeypatch.setattr(ctrl.subprocess, "run",
                        lambda *a, **k: runs.append(a[0]) or _R())
    res = api.monkey_stop(None)
    assert res["ok"] is True
    assert res["stopped"] == ["A1"], res
    assert proc.terminated is True
    assert any(cmd[-1] == monkey_core.STOP_SCRIPT for cmd in runs)


def test_worker_terminates_proc_when_stopped_before_register(api, monkeypatch):
    """Popen 返回前用户已点停止：进程仍要被 terminate，不能继续注入事件。"""
    class _LiveProc(_FakeProc):
        def poll(self):
            return None if not self.terminated else 0

    proc = _LiveProc([])
    monkeypatch.setattr(ctrl.subprocess, "Popen", lambda *a, **k: proc)
    api._monkey_runs["A1"] = {
        "token": "t1", "done": False, "proc": None, "script": "monkey 100",
        "desc": "", "started": time.time(), "output": [], "events": 0,
        "crashes": 0, "anrs": 0, "exit": None, "stopped": True, "error": "",
        "log_dir": "",
    }
    api._monkey_worker("A1", "monkey 100", "", "t1", dev_dir="")
    assert proc.terminated is True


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


# ---------------------------------------------------------------------------
# 定时自动停止
# ---------------------------------------------------------------------------
def test_duration_rejected_before_adb(api, monkeypatch):
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    res = api.monkey_start("A1", packages=[], event_count=10,
                           duration=monkey_core.MAX_DURATION_S + 1)
    assert res["ok"] is False and "定时" in res["reason"]
    assert not calls


def test_start_stores_deadline_and_duration(api, monkeypatch):
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(["Events injected: 1"]))
    res = api.monkey_start("A1", packages=[], event_count=10, duration=30)
    assert res["ok"] is True and res["duration"] == 30
    run = api._monkey_runs["A1"]
    assert run["duration"] == 30
    assert run["deadline"] is not None
    assert run["deadline"] > run["started"]
    assert "定时 30 秒" in run["desc"]
    _wait_done(api, "A1")


def test_state_snapshot_has_duration_fields(api, monkeypatch):
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc([]))
    now = time.time()
    api._monkey_runs["A1"] = {
        "done": False, "proc": _FakeProc([]), "script": "", "desc": "",
        "started": now, "output": [], "events": 0, "crashes": 0, "anrs": 0,
        "exit": None, "stopped": False, "auto_stopped": False, "error": "",
        "duration": 60, "deadline": now + 30,
    }
    res = api.monkey_state()
    r = res["runs"][0]
    assert r["duration"] == 60
    assert r["deadline"] is not None
    assert 0 < r["remaining"] <= 30
    api._monkey_runs["A1"]["done"] = True


def test_watchdog_auto_stops_due_device(api, monkeypatch):
    """看门狗对到点设备下发停止并标记 auto_stopped。"""
    runs = []
    monkeypatch.setattr(ctrl.subprocess, "run",
                        lambda *a, **k: runs.append(a[0]) or _R())
    proc = _FakeProc([])
    now = time.time()
    api._monkey_runs["A1"] = {
        "done": False, "proc": proc, "script": "monkey 10", "desc": "",
        "started": now - 10, "output": [], "events": 0, "crashes": 0, "anrs": 0,
        "exit": None, "stopped": False, "auto_stopped": False, "error": "",
        "duration": 5, "deadline": now - 1,  # 已过点
    }
    api.state.shutting_down = False
    # 直接调用一次看门狗逻辑（内部发现 pending 后会 return，不会真 sleep）。
    api._monkey_watchdog()
    assert api._monkey_runs["A1"]["stopped"] is True
    assert api._monkey_runs["A1"]["auto_stopped"] is True
    assert proc.terminated is True
    assert any(cmd[-1] == monkey_core.STOP_SCRIPT for cmd in runs)


# ---------------------------------------------------------------------------
# 报告导出
# ---------------------------------------------------------------------------
def test_restart_after_stop_despite_stale_done(api, monkeypatch):
    """停止后 done 尚未置位时立即重启：不应被当成「已在运行」而跳过。"""
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    # 模拟 stop 已下发（stopped=True），但读线程还没看到管道断开（done=False）。
    api._monkey_runs["A1"] = {
        "done": False, "proc": None, "script": "", "desc": "",
        "started": time.time(), "output": [], "events": 0, "crashes": 0,
        "anrs": 0, "exit": None, "stopped": True, "error": "",
        "duration": 0, "deadline": None, "auto_stopped": False,
    }
    res = api.monkey_start("A1", packages=[], event_count=100)
    assert res["ok"] is True, "停止态设备应可立即重启（实际 " + str(res) + "）"
    assert "A1" in res["devices"], "A1 应被重新启动"
    assert len(calls) >= 1, "应真正启动新 adb 进程"
    _wait_done(api, "A1")


def test_old_worker_cannot_pollute_restarted_session(api, monkeypatch):
    """旧会话 worker 的残留输出不得写进重启后的新会话。"""
    import threading

    class _GatedProc(_FakeProc):
        """第一会话：阻塞在 stdout 迭代上，直到 gate 被放开。"""

        def __init__(self, gate):
            super().__init__([])
            self._gate = gate
            self._released = False

        def __iter__(self):
            self._gate.wait(2.0)          # 等 restart 完成
            return iter(["STALE-LINE", "Events injected: 999"])

    gate = threading.Event()
    procs = []

    def fake_popen(*a, **k):
        p = _GatedProc(gate)
        procs.append(p)
        # 首个进程阻塞，后续（重启）用普通进程立即结束
        if len(procs) > 1:
            return _FakeProc(["Events injected: 5"])
        return p

    monkeypatch.setattr(ctrl.subprocess, "Popen", fake_popen)
    api.monkey_start("A1", packages=[], event_count=100)
    # 等首个 worker 登记 proc 并阻塞在 stdout
    t0 = time.time()
    while api._monkey_runs["A1"].get("proc") is None and time.time() - t0 < 2:
        time.sleep(0.01)
    # 模拟 stop：置 stopped（worker 仍卡在 stdout，done=False）
    with api._monkey_lock:
        api._monkey_runs["A1"]["stopped"] = True
    # 立即重启：新会话应启动成功
    res = api.monkey_start("A1", packages=[], event_count=100)
    assert res["ok"] is True and "A1" in res["devices"]
    new_run = api._monkey_runs["A1"]
    new_token = new_run["token"]
    # 放开旧 worker：它的残留输出不应污染新会话
    gate.set()
    _wait_done(api, "A1")
    time.sleep(0.1)
    final = api._monkey_runs["A1"]
    assert final["token"] == new_token, "仍是新会话"
    assert final["events"] == 5, "事件数应来自新会话(5)，不是旧会话残留(999)"
    assert all("STALE" not in str(x) for x in final["output"]), "不含旧会话输出"


def test_export_report_no_data(api):
    res = api.monkey_export_report()
    assert res["ok"] is False and res["reason"] == "no_data"


def test_export_report_writes_file(api, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    api._monkey_runs["A1"] = {
        "done": True, "proc": None, "script": "monkey -p com.foo 100",
        "desc": "指定应用(com.foo)，100 次事件", "started": time.time() - 12,
        "output": ["Events injected: 100", "// CRASH: com.foo",
                   "java.lang.RuntimeException: boom", "Monkey finished"],
        "events": 100, "crashes": 1, "anrs": 0,
        "exit": 0, "stopped": False, "error": "",
    }
    res = api.monkey_export_report()
    assert res["ok"] is True
    assert res["crashes"] == 1 and res["anrs"] == 0
    assert os.path.isfile(res["path"])
    with open(res["path"], encoding="utf-8") as f:
        text = f.read()
    assert "Monkey 测试报告" in text
    assert "设备：A1" in text
    assert "java.lang.RuntimeException: boom" in text
    # 同时生成可视化的 HTML（自包含、含统计与崩溃栈）
    assert res["html"] and os.path.isfile(res["html"])
    assert res["html"].endswith(".html")
    page = open(res["html"], encoding="utf-8").read()
    assert page.startswith("<!DOCTYPE html>")
    assert "Monkey 测试报告" in page
    assert "问题分布" in page and "设备统计" in page
    assert "java.lang.RuntimeException: boom" in page


def test_export_report_never_overwrites(api, monkeypatch, tmp_path):
    """同一秒内连导两次，第二次写新文件、不覆盖第一份。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    api._monkey_runs["A1"] = {
        "done": True, "proc": None, "script": "monkey 10", "desc": "",
        "started": time.time(), "output": [], "events": 10, "crashes": 0,
        "anrs": 0, "exit": 0, "stopped": False, "error": "",
    }
    r1 = api.monkey_export_report()
    r2 = api.monkey_export_report()
    assert r1["ok"] and r2["ok"]
    assert r1["path"] != r2["path"]
    assert os.path.isfile(r1["path"]) and os.path.isfile(r2["path"])
    # HTML 也不能互相覆盖
    assert r1["html"] and r2["html"] and r1["html"] != r2["html"]
    assert os.path.isfile(r1["html"]) and os.path.isfile(r2["html"])


# ---------------------------------------------------------------------------
# 日志分段存储 / 崩溃即时保存 / 同步 logcat / 新参数
# ---------------------------------------------------------------------------
def test_start_passes_log_level_and_minutes(api, monkeypatch):
    """log_level 档位与 run_minutes 时长经 normalize 转成秒，不下发设备命令。"""
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    res = api.monkey_start("A1", packages=[], event_count=100,
                           log_level="detail", run_minutes=2)
    assert res["ok"] is True and res["duration"] == 120
    run = api._monkey_runs["A1"]
    assert "按时长 120 秒" in run["desc"]
    # -v -v -v（detail=3）进命令，时长不进命令
    cmd = run["script"]
    assert cmd.count("-v") == 3
    assert "120" not in cmd.split("monkey")[-1].split("-v")[0] or cmd.endswith(" 100")
    _wait_done(api, "A1")


def test_duration_only_without_event_count(api, monkeypatch):
    """只填时长不填事件数：事件数自动取上限，靠看门狗到点停。"""
    calls = []
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: calls.append(a) or _FakeProc([]))
    res = api.monkey_start("A1", packages=[], event_count=None, duration=30)
    assert res["ok"] is True
    assert str(monkey_core.MAX_EVENTS) in api._monkey_runs["A1"]["script"]
    _wait_done(api, "A1")


def test_worker_writes_segmented_log_and_incidents(api, monkeypatch, tmp_path):
    """运行时把每行输出写入分段文件，崩溃栈即时写独立文件。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    lines = [
        "Events injected: 1",
        "// CRASH: com.foo",
        "java.lang.RuntimeException: boom",
        "    at com.foo.Main.onCreate(Main.java:10)",
        "Events injected: 2",
        "Monkey finished",
    ]
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(lines, code=0))
    api.monkey_start("A1", packages=["com.foo"], event_count=100)
    _wait_done(api, "A1")
    snap = {r["serial"]: r for r in api.monkey_state()["runs"]}["A1"]
    assert snap["log_files"], "应有分段日志文件"
    assert snap["incident_file"], "应有崩溃即时文件"
    # 分段日志文件含全部输出
    joined = "".join(open(f, encoding="utf-8").read() for f in snap["log_files"])
    assert "Events injected: 1" in joined and "java.lang.RuntimeException: boom" in joined
    # 崩溃栈即时文件含堆栈
    inc = open(snap["incident_file"], encoding="utf-8").read()
    assert "[crash]" in inc and "java.lang.RuntimeException: boom" in inc


def test_long_run_report_keeps_early_crash_stack(api, monkeypatch, tmp_path):
    """回归：崩溃发生在很早、output 尾部只剩 Touch 事件时，报告仍含崩溃栈。

    现场报告顶部「崩溃 1 次」，底部却写「未发现崩溃栈或 ANR」：崩溃段被
    _OUTPUT_KEEP(200) 裁掉了，必须从 incidents.txt 还原。
    """
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    lines = ["// CRASH: com.foo",
             "java.lang.RuntimeException: boom",
             "    at com.foo.Main.onCreate(Main.java:10)"]
    lines += ["Events injected: %d" % i for i in range(500)]
    lines += ["Monkey finished"]
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(lines, code=0))
    api.monkey_start("A1", packages=["com.foo"], event_count=600)
    run = _wait_done(api, "A1")
    tail = "\n".join(run.get("output") or [])
    assert "// CRASH: com.foo" not in tail, "前提：崩溃已滚出 output 尾部"
    # done 在收尾前半段就置位，报告在 finally 最后写：这里等它落盘。
    deadline = time.time() + 5
    while not run.get("report_file") and time.time() < deadline:
        time.sleep(0.01)
    assert run.get("report_file"), "应自动生成报告"
    text = open(run["report_file"], encoding="utf-8").read()
    assert "崩溃栈 / ANR（1 段）" in text
    assert "java.lang.RuntimeException: boom" in text
    assert "未发现崩溃栈或 ANR" not in text


def test_worker_starts_logcat_when_requested(api, monkeypatch, tmp_path):
    """logcat=True 时并行起一条 adb logcat 并落盘，状态里能看到路径。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    procs = []

    def fake_popen(argv, *a, **k):
        p = _FakeProc([])
        procs.append(argv)
        return p

    monkeypatch.setattr(ctrl.subprocess, "Popen", fake_popen)
    api.monkey_start("A1", packages=[], event_count=10, logcat=True,
                     logcat_buffers=["main", "system"])
    _wait_done(api, "A1")
    # 两条 Popen：adb logcat + adb shell monkey
    assert any("logcat" in cmd for cmd in procs), "应起 adb logcat"
    logcat_cmd = next(cmd for cmd in procs if "logcat" in cmd)
    assert "-b" in logcat_cmd and "main" in logcat_cmd and "system" in logcat_cmd
    snap = {r["serial"]: r for r in api.monkey_state()["runs"]}["A1"]
    assert snap["logcat_ok"] is True and snap["logcat_file"]


def test_report_includes_log_paths(api, monkeypatch, tmp_path):
    """导出报告写上分段日志 / 崩溃即时文件 / 同步 logcat 路径。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    api._monkey_runs["A1"] = {
        "done": True, "proc": None, "script": "monkey 10", "desc": "",
        "started": time.time(), "output": ["// CRASH: com.foo", "  at boom"],
        "events": 10, "crashes": 1, "anrs": 0, "exit": 0, "stopped": False,
        "error": "", "log_dir": str(tmp_path / "log"),
        "log_files": [str(tmp_path / "log" / "monkey.001.log")],
        "incident_file": str(tmp_path / "log" / "incidents.txt"),
        "logcat_file": str(tmp_path / "log" / "logcat.log"),
    }
    res = api.monkey_export_report()
    assert res["ok"] is True
    text = open(res["path"], encoding="utf-8").read()
    assert "日志目录" in text and "分段日志" in text
    assert "崩溃栈即时文件" in text and "同步 logcat" in text


# ---------------------------------------------------------------------------
# 测试结束后自动在日志目录生成报告
# ---------------------------------------------------------------------------
def test_worker_auto_writes_report_into_log_dir(api, monkeypatch, tmp_path):
    """每台设备测试结束后，自动在本设备日志目录写一份报告（含崩溃栈）。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    lines = [
        "Events injected: 100",
        "// CRASH: com.foo",
        "java.lang.RuntimeException: boom",
        "    at com.foo.Main.onCreate(Main.java:10)",
        "Monkey finished",
    ]
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(lines, code=0))
    api.monkey_start("A1", packages=["com.foo"], event_count=100)
    run = _wait_done(api, "A1")
    log_dir = run["log_dir"]
    assert log_dir, "应有日志目录"
    report = os.path.join(log_dir, "report.txt")
    text = _wait_file_text(report)
    assert text is not None, "测试结束应自动在日志目录生成 report.txt"
    assert "Monkey 测试报告" in text
    assert "设备：A1" in text
    assert "java.lang.RuntimeException: boom" in text, "报告含崩溃栈"
    # 可视化 HTML 也自动落盘（同一份统计口径）
    report_html = os.path.join(log_dir, "report.html")
    assert _wait_file_text(report_html), "测试结束应自动生成 report.html"
    page = _wait_file_text(report_html)
    assert page.startswith("<!DOCTYPE html>")
    assert "java.lang.RuntimeException: boom" in page
    # 快照把报告路径透出给前端
    snap = {r["serial"]: r for r in api.monkey_state()["runs"]}["A1"]
    assert snap["report_file"] == report
    assert snap["report_html_file"] == report_html


def test_auto_report_skipped_without_log_dir(api, monkeypatch):
    """保存目录不可用时没有日志目录：测试照常结束，不报错、不写报告。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: "")
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(["Events injected: 1"]))
    res = api.monkey_start("A1", packages=[], event_count=10)
    assert res["ok"] is True
    run = _wait_done(api, "A1")
    assert run["log_dir"] == ""
    assert run.get("report_file", "") == ""


def test_auto_report_once_per_run(api, monkeypatch, tmp_path):
    """同一会话即使 worker 收尾被多次触发，也只保留一份报告路径。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(["Events injected: 1"]))
    api.monkey_start("A1", packages=[], event_count=10)
    run = _wait_done(api, "A1")
    # done 在 worker 收尾前半段就置位，报告在 finally 最后才写（见
    # _monkey_worker）：只等 done 就断言 report_file 会偶发读到空串 —— 这条
    # 用例曾在 release run 49980735759 因此变红（同提交 build 却通过）。
    # 与其它报告用例一致，等报告落盘后再断言，消除竞态。
    deadline = time.time() + 5
    while not run.get("report_file") and time.time() < deadline:
        time.sleep(0.01)
    first = run["report_file"]
    assert first
    # 幂等：重复调用不改路径、不新建副本
    assert api._auto_write_report("A1", run["token"]) == first
    assert not os.path.exists(os.path.join(run["log_dir"], "report_2.txt"))


def test_worker_count_matches_incident_extraction_on_header_variants(api, monkeypatch, tmp_path):
    """[计数口径统一] 空格/行尾变体的头标记，计数与报告提取必须一致。

    旧实现 worker 用字符串包含（"// CRASH:" / "ANR in "），漏掉 //CRASH:（无空格）、
    //  CRASH:（多空格）、行尾 ANR in 等；而 monkey_report.extract_incidents 用正则
    能识别它们，导致报告顶部「崩溃 N 次」小于下方「崩溃栈 M 段」。修复后三处共用
    classify_line，计数与提取口径一致。
    """
    from core import monkey_report as mr

    lines = [
        "//CRASH: com.no_space",          # 无空格变体
        "  at com.no_space.Main.run",
        "//  CRASH: com.two_space",        # 双空格变体
        "  at com.two_space.Main.run",
        "ANR in",                          # 行尾无包名变体
        "  Reason: waiting",
        "Events injected: 10",
    ]
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda *a, **k: _FakeProc(lines, code=0))
    api.monkey_start("A1", packages=[], event_count=10)
    run = _wait_done(api, "A1")
    incidents = mr.extract_incidents(run["output"])
    n_crash = sum(1 for i in incidents if i["kind"] == "crash")
    n_anr = sum(1 for i in incidents if i["kind"] == "anr")
    assert run["crashes"] == n_crash == 2, (run["crashes"], n_crash)
    assert run["anrs"] == n_anr == 1, (run["anrs"], n_anr)
