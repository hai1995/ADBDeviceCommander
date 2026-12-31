# -*- coding: utf-8 -*-
"""借鉴公司内部 MonkeyTest 融入的三项能力回归测试。

覆盖：
  1. 全系统黑 / 白名单（core.monkey_list + core.monkey + backend 推送/清理）
  2. Monkey 同步 logcat 系统级异常告警 + unexpected eof 自恢复
  3. 崩溃 / ANR 后的轻量设备现场采集
登录 / 授权 / wxPython 界面不在本程序范围内，不引入任何相关代码。
"""
import os
import time

import pytest

import backend.controller as ctrl
from backend.controller import WebApi
from core import monkey as monkey_core
from core import monkey_list, monkey_logcat, monkey_status


class _R:
    def __init__(self, out="", err="", code=0):
        self.stdout, self.stderr, self.returncode = out, err, code


class _FakeProc:
    def __init__(self, lines, code=0):
        self._lines = list(lines)
        self._code = code
        self.terminated = False

    @property
    def stdout(self):
        return self._lines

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
    a.devices.device_state = {"A1": "device"}
    a.devices.device_model = {"A1": "Pixel"}
    a.devices.device_checked = {"A1": True}
    yield a
    try:
        a.workers.shutdown(timeout=2.0)
    except Exception:
        pass


def _wait_done(api, serial, timeout=3.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        run = api._monkey_runs.get(serial, {})
        if run.get("done"):
            return run
        time.sleep(0.01)
    return api._monkey_runs.get(serial, {})


class _SlowLinesProc(_FakeProc):
    """stdout 读完后等待一小段时间，给并行 logcat 读线程留出完成窗口。"""

    def __init__(self, lines, delay=0.4, code=0):
        super().__init__(lines, code)
        self._delay = delay

    @property
    def stdout(self):
        def gen():
            for line in self._lines:
                yield line
            time.sleep(self._delay)
        return gen()


def _is_monkey_cmd(argv):
    return any(str(x).startswith("monkey ") or str(x) == "monkey" for x in argv)


def _snap(api, serial="A1"):
    return next(r for r in api.monkey_state()["runs"] if r["serial"] == serial)


# ---------------------------------------------------------------------------
# 1) 黑 / 白名单
# ---------------------------------------------------------------------------
def test_monkey_list_core_validation():
    assert monkey_list.normalize("", None) == ("", [], None)
    assert monkey_list.normalize("WHITELIST", ["com.foo", "com.foo"]) == (
        "whitelist", ["com.foo"], None)
    assert monkey_list.normalize("blacklist", ["com.a", "com.b"]) == (
        "blacklist", ["com.a", "com.b"], None)
    assert monkey_list.normalize("graylist", ["com.a"])[2]
    assert monkey_list.normalize("whitelist", [])[2]
    assert monkey_list.normalize("blacklist", ["com.foo;id"])[2]
    assert monkey_list.normalize("whitelist", ["a"] * 201)[2]
    assert monkey_list.list_content(["com.a", "com.b"]) == "com.a\ncom.b\n"
    assert monkey_list.device_path("whitelist", 7) == (
        "/data/local/tmp/adc_monkey_whitelist_7.txt")
    assert monkey_list.device_path("whitelist", 7) != monkey_list.device_path(
        "whitelist", 8)


def test_core_monkey_build_with_list_mode():
    params, err = monkey_core.normalize(
        event_count=10, list_mode="blacklist",
        list_packages=["com.sys", "com.launcher"])
    assert err is None
    assert params["list_mode"] == "blacklist"
    cmd = monkey_core.build(params, list_file="/data/local/tmp/adc_monkey_blacklist_9.txt")
    assert "--pkg-blacklist-file /data/local/tmp/adc_monkey_blacklist_9.txt" in cmd
    assert "全系统(黑名单 2 包)" in monkey_core.describe(params)
    # 与 -p 指定应用模式互斥
    _, err = monkey_core.normalize(
        packages=["com.foo"], event_count=10, list_mode="whitelist",
        list_packages=["com.bar"])
    assert err and "不能与" in err


def test_list_mode_pushes_and_cleans_device_file(api, monkeypatch, tmp_path):
    """名单先 push 到设备端独占路径，命令引用同一路径，结束清理设备与本地文件。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    popen_cmds, run_cmds, pushed_content = [], [], []

    def fake_popen(argv, *a, **k):
        popen_cmds.append(argv)
        return _FakeProc(["Events injected: 1"])

    def fake_run(argv, *a, **k):
        run_cmds.append(argv)
        if len(argv) > 4 and argv[3] == "push":
            with open(argv[4], encoding="utf-8") as f:
                pushed_content.append(f.read())
        return _R(code=0)

    monkeypatch.setattr(ctrl.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(ctrl.subprocess, "run", fake_run)
    res = api.monkey_start("A1", packages=[], event_count=1,
                           list_mode="whitelist",
                           list_packages=["com.foo", "com.bar"],
                           capture_status=False)
    assert res.get("ok") is True, res
    run = _wait_done(api, "A1")
    assert not run.get("error"), run.get("error")

    pushes = [c for c in run_cmds if len(c) > 3 and c[3] == "push"]
    assert len(pushes) == 1, run_cmds
    local_path, remote_path = pushes[0][4], pushes[0][5]
    assert remote_path.startswith("/data/local/tmp/adc_monkey_whitelist_")
    assert pushed_content == ["com.foo\ncom.bar\n"]
    shell_cmds = [c for c in popen_cmds if _is_monkey_cmd(c)]
    assert len(shell_cmds) == 1
    assert "--pkg-whitelist-file" in " ".join(shell_cmds[0])
    assert remote_path in " ".join(shell_cmds[0])
    assert any(len(c) > 4 and c[3] == "shell"
               and c[4].startswith("rm -f ") and remote_path in c[4]
               for c in run_cmds), run_cmds
    assert not os.path.exists(local_path), "本地中转名单文件应已清理"


def test_list_mode_multi_device_distinct_local_files_and_script(api, monkeypatch, tmp_path):
    """多设备名单模式：本机中转文件逐设备独占，且返回给前端的预览命令含名单参数。

    旧实现所有设备共用一份 %TEMP% 名单文件，任一 worker 结束时删除它，
    尚未 push 的设备就会静默不启动；返回值 script 也是不含 --pkg-*-file
    的通用命令，与设备端实际下发的命令不一致。
    """
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    for serial, model in (("A2", "Pixel2"), ("A3", "Pixel3")):
        api.devices.device_state[serial] = "device"
        api.devices.device_model[serial] = model
        api.devices.device_checked[serial] = True
    push_events = []

    def fake_popen(argv, *a, **k):
        return _SlowLinesProc(["Events injected: 1"], delay=0.15)

    def fake_run(argv, *a, **k):
        if len(argv) > 4 and argv[3] == "push":
            local = argv[4]
            push_events.append((argv[2], local, argv[5], os.path.exists(local)))
        return _R()

    monkeypatch.setattr(ctrl.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(ctrl.subprocess, "run", fake_run)
    res = api.monkey_start(None, packages=[], event_count=1,
                           list_mode="whitelist", list_packages=["com.foo"],
                           capture_status=False)
    assert res.get("ok") is True, res
    assert set(res["devices"]) == {"A1", "A2", "A3"}
    assert "--pkg-whitelist-file" in res["script"], "预览命令应含名单参数"
    assert "/data/local/tmp/adc_monkey_whitelist_" in res["script"]
    for s in ("A1", "A2", "A3"):
        run = _wait_done(api, s, timeout=5.0)
        assert not run.get("error"), (s, run.get("error"))
    pushes = [e for e in push_events if e[0] in ("A1", "A2", "A3")]
    assert len(pushes) == 3, pushes
    locals_ = [e[1] for e in pushes]
    assert len(set(locals_)) == 3, "每台设备必须独占自己的本机名单文件"
    assert all(e[3] for e in pushes), "push 时本机名单文件必须仍存在"
    assert all(not os.path.exists(p) for p in locals_), "结束后各自清理本地名单文件"


def test_list_push_failure_aborts_without_running_monkey(api, monkeypatch, tmp_path):
    """名单 push 失败直接拒绝启动，绝不退化成全系统压测。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    popen_cmds = []

    def fake_popen(argv, *a, **k):
        popen_cmds.append(argv)
        return _FakeProc([])

    monkeypatch.setattr(ctrl.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(ctrl.subprocess, "run",
                        lambda argv, *a, **k: _R(err="adb: device offline", code=1))
    res = api.monkey_start("A1", event_count=1, list_mode="blacklist",
                           list_packages=["com.sys"], capture_status=False)
    assert res.get("ok") is True, res
    run = _wait_done(api, "A1")
    assert run.get("done") is True
    assert "名单推送失败" in run.get("error", "")
    assert not any(_is_monkey_cmd(c) for c in popen_cmds), popen_cmds
    # 失败原因必须立即随 monkey_state 广播，不能只等前端 0.8s 轮询来拉。
    evts = api.bus.take(max_n=2000, max_lines=2000)
    assert any(
        e.get("kind") == "monkey_state"
        and any(r.get("serial") == "A1" and "名单推送失败" in r.get("error", "")
                for r in (e.get("payload") or {}).get("runs", []))
        for e in evts), "名单推送失败未立即广播 monkey_state"


# ---------------------------------------------------------------------------
# 2) 同步 logcat 系统异常告警 / unexpected eof 自恢复
# ---------------------------------------------------------------------------
def test_logcat_keywords_core():
    assert monkey_logcat.classify_alert("W/watchdog: Watchdog reset: system_server") == (
        "WATCHDOG_RESET", "Watchdog Reset（看门狗重启）")
    assert monkey_logcat.classify_alert("F DEBUG: NATIVE CRASH: pid 123")[0] == "NATIVE_CRASH"
    assert monkey_logcat.classify_alert("I SystemServer: Entered the Android system server!")[0] == "SYSTEM_RESTART"
    assert monkey_logcat.classify_alert("E SELinux: Description: SELinux exception")[0] == "SELINUX_EXCEPTION"
    assert monkey_logcat.classify_alert(":Sending Touch (ACTION_DOWN)") is None
    assert monkey_logcat.is_eof_marker("read: unexpected EOF!")
    assert not monkey_logcat.is_eof_marker("normal line")


def test_logcat_alert_recorded_and_eof_reconnects(api, monkeypatch, tmp_path):
    """logcat 捕获 watchdog reset 与 unexpected eof 后告警入库并自动重连。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    logcat_calls = {"n": 0}
    popen_cmds, run_cmds = [], []

    def fake_popen(argv, *a, **k):
        popen_cmds.append(argv)
        if "logcat" in argv:
            logcat_calls["n"] += 1
            if logcat_calls["n"] == 1:
                return _FakeProc([
                    "01-01 00:00:00.000 W/watchdog: Watchdog reset: system_server",
                    "01-01 00:00:01.000 I/adbd: read: unexpected EOF!",
                ])
            return _FakeProc([])
        return _SlowLinesProc(["Events injected: 1"], delay=0.5)

    def fake_run(argv, *a, **k):
        run_cmds.append(argv)
        return _R(code=0)

    monkeypatch.setattr(ctrl.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(ctrl.subprocess, "run", fake_run)
    api.monkey_start("A1", event_count=1, logcat=True, capture_status=False)
    _wait_done(api, "A1")
    # 等 logcat 读线程跑完重连逻辑
    t0 = time.time()
    while time.time() - t0 < 3.0:
        th = api._monkey_runs["A1"].get("log_thread")
        if th is None or not th.is_alive():
            break
        time.sleep(0.01)
    snap = _snap(api)
    assert snap["logcat_ok"] is True and snap["logcat_file"]
    assert any(a["tag"] == "WATCHDOG_RESET" for a in snap["logcat_alerts"]), snap
    assert logcat_calls["n"] >= 2, "unexpected eof 后应重连 logcat"
    assert any("logcat" in c and "-c" in c for c in run_cmds), run_cmds


# ---------------------------------------------------------------------------
# 3) 崩溃后设备现场采集
# ---------------------------------------------------------------------------
def test_device_status_collected_on_crash(api, monkeypatch, tmp_path):
    """捕获 CRASH 时采集内核 / 系统现场，报告里带上目录。"""
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    run_cmds = []

    def fake_popen(argv, *a, **k):
        if _is_monkey_cmd(argv):
            return _FakeProc(["// CRASH: com.foo (pid 123)", "Events injected: 2"])
        return _FakeProc([])

    def fake_run(argv, *a, **k):
        run_cmds.append(argv)
        return _R(out="buddyinfo sample\n")

    monkeypatch.setattr(ctrl.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(ctrl.subprocess, "run", fake_run)
    api.monkey_start("A1", event_count=2, logcat=False, capture_status=True)
    run = _wait_done(api, "A1")
    assert run["crashes"] == 1
    # 现场采集与自动报告在 worker finally 里，done 之后才定型
    t0 = time.time()
    while time.time() - t0 < 3.0:
        r = api._monkey_runs["A1"]
        if r.get("status_dir") and r.get("report_file") and os.path.exists(r["report_file"]):
            break
        time.sleep(0.01)
    snap = _snap(api)
    assert snap["status_dir"], "崩溃后应采集设备现场"
    assert os.path.exists(os.path.join(snap["status_dir"], "buddyinfo.txt"))
    assert os.path.exists(os.path.join(snap["status_dir"], "dropbox.txt"))
    assert any("service" in " ".join(c) for c in run_cmds)
    report = open(snap["report_file"], encoding="utf-8").read()
    assert "设备现场目录" in report


def test_device_status_core_bounds_and_fallback(tmp_path):
    """现场采集：单项失败不影响其它项、ps -ef 回退、超长截断、文件名防御。"""
    calls = []

    def fake_run(args, timeout):
        calls.append(args)
        if args == ["shell", "ps -ef"]:
            return _R("bad pid")
        if args == ["shell", "ps"]:
            return _R("PID USER\n1 root")
        if args == ["shell", "cat /proc/buddyinfo"]:
            return _R("X" * (monkey_status.MAX_FILE_BYTES + 100))
        raise RuntimeError("boom")

    items = (
        ("buddyinfo.txt", ["shell", "cat /proc/buddyinfo"], 8),
        ("ps.txt", ["shell", "ps -ef"], 8),
        ("../evil.txt", ["shell", "echo evil"], 8),
        ("broken.txt", ["shell", "false"], 8),
    )
    written = monkey_status.collect_device_status(fake_run, str(tmp_path), items=items)
    assert len(written) == 2
    assert ["shell", "ps"] in calls, "bad pid 应回退 ps"
    assert "evil.txt" not in [os.path.basename(p) for p in written]
    with open(os.path.join(str(tmp_path), "buddyinfo.txt"), "rb") as f:
        raw = f.read()
    assert len(raw) <= monkey_status.MAX_FILE_BYTES + 100
    assert b"truncated" in raw


def test_non_string_package_rejected():
    """None / bool / int 经 str() 会变成合法包名文本，必须在入口拒绝。"""
    for bad in (None, True, 123):
        assert not monkey_core.valid_package(bad)
        assert not monkey_list.valid_package(bad)
        _, err = monkey_core.normalize(packages=[bad], event_count=1)
        assert err and "包名不合法" in err, (bad, err)
        lm, pkgs, err = monkey_list.normalize("whitelist", [bad])
        assert lm is None and err and "包名不合法" in err, (bad, lm, pkgs, err)


def test_device_status_collector_stops_early(tmp_path):
    """停止 / 关窗后现场采集须立即中断，不再占住 adb 跑满 7 项。"""
    calls = []

    def fake_run(args, timeout):
        calls.append(args)
        return _R(out="ok")

    items = tuple((f"item{i}.txt", ["shell", f"echo {i}"], 8) for i in range(7))
    written = monkey_status.collect_device_status(
        fake_run, str(tmp_path), items=items,
        should_stop=lambda: len(calls) >= 2)
    assert len(calls) == 2, calls
    assert len(written) == 2, written
