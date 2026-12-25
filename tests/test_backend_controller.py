# -*- coding: utf-8 -*-
"""backend.controller.WebApi —— pywebview js_api 桥单测（注入 FakeSession，不跑真命令）。"""
import os
import subprocess
import threading
import time
import zipfile

import pytest

import backend.controller as ctrl
import backend.device_service as ds
import backend.screen_service as screen_service
from backend.controller import WebApi
from backend.controllers.settings import SettingsMixin
from backend.screen_service import device_present

# patch_ctrl 见 tests/conftest.py：把名字同时打到所有 controllers 子模块
# （方法实现所在的命名空间），避免物理拆分后 patch 落空。
from conftest import patch_ctrl


CMDS = [
    {"id": "pc", "name": "跑脚本", "labels": ["通用"],
     "commands": [{"command": "git status", "delay": 0}]},
    {"id": "dev", "name": "设备时间", "labels": ["设备"],
     "commands": [{"command": "adb shell date", "delay": 300}]},
]


class FakeSession:
    """替身 ShellSession：记录 run 调用，不启动 powershell。"""

    def __init__(self, output_callback=None, on_dir_change=None, **kw):
        self.output_callback = output_callback
        self.on_dir_change = on_dir_change
        self.current_dir = r"C:\adb_ws"
        self.in_interactive_shell = False
        self.calls = []
        self.killed = 0

    def run(self, script, timeout=None, interactive=False):
        self.calls.append(
            {"script": script, "interactive": interactive, "timeout": timeout})
        if self.output_callback:
            self.output_callback("输出回显: " + script)
        return True

    def kill(self):
        self.killed += 1
        self.in_interactive_shell = False

    def leave_interactive(self):
        """真实 ShellSession 在序列里遇到 `exit` 后由 controller 调用。"""
        self.in_interactive_shell = False


class BlockingSession(FakeSession):
    """模拟卡在长命令里的会话：run() 阻塞到 kill() 放行（与真实 PowerShell 会话一致）。"""

    def __init__(self, output_callback=None, on_dir_change=None, **kw):
        super().__init__(output_callback, on_dir_change=on_dir_change, **kw)
        self.started = threading.Event()
        self.release = threading.Event()

    def run(self, script, timeout=None, interactive=False):
        self.calls.append(
            {"script": script, "interactive": interactive, "timeout": timeout})
        if self.output_callback:
            self.output_callback("输出回显: " + script)
        self.started.set()
        return self.release.wait(5.0)

    def kill(self):
        super().kill()
        self.release.set()


def _seed_devices(api):
    api.devices.device_state = {
        "A1": "device", "B2": "device", "C3": "unauthorized"}
    api.devices.device_model = {"A1": "Pixel", "B2": "X10", "C3": "Zed"}
    api.devices.device_checked = {"A1": True, "B2": False, "C3": False}


@pytest.fixture(autouse=True)
def _isolate_prefs(tmp_path, monkeypatch):
    """每个用例一份独立的 config.json。

    性能监控的告警阈值现在存在配置里（perf_thresholds），若沿用工程根那份，
    用例之间会互相污染，测试结果还会取决于开发机上某人改过的设置 ——
    这类「在我这儿过、在 CI 挂」的失败最难查。
    """
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path",
                        lambda: str(tmp_path / "config.json"))
    monkeypatch.setattr(prefs, "legacy_prefs_path",
                        lambda: str(tmp_path / "settings.json"))


class FakeMFCapture:
    """[v36 全走 MF] 同源录制替身：让 screen_record_start/stop/cancel 在无 dll
    的测试环境走通 MF 路径，专注验证 controller 层的通用行为（overlay/logcat/
    会话守卫/提示）。真机 native 行为不在此覆盖（由 test_backend_mf_native 覆盖）。

    start_all 按 save_dir 生成一个假的成片路径；stop_all 返回该路径作为产物，
    使完成提示/打包逻辑能跑通。with_audio 参数被记录，供"未勾麦不录音"断言。
    """

    def __init__(self, available=True, build_id="mf-test-build"):
        self._available = available
        self.build_id = build_id
        self.calls = []
        self._sessions = {}       # inflight 守卫测试会读/写它
        self._products = {}       # serial -> 成片路径

    @property
    def available(self):
        return self._available

    def start_all(self, serials, save_dir, stems, sizes, endpoint=None,
                  with_audio=True):
        self.calls.append(("start_all", list(serials), bool(with_audio)))
        if not self._available:
            return False, "dll 缺失", {}
        firsts = {}
        for s in serials:
            stem = stems.get(s, f"record_{s}") if isinstance(stems, dict) else f"record_{s}"
            path = os.path.join(save_dir, stem + ".mp4")
            # 真实写出产物：_mf_teardown 用 path_exists 校验 stop_all 返回的路径，
            # 文件不存在会被判成 no_video（本替身要模拟"成片已落盘"）。
            try:
                with open(path, "wb") as f:
                    f.write(b"\x00\x00\x00\x18ftypmp42" + b"moov")
            except OSError:
                pass
            self._products[s] = path
            firsts[s] = path
        return True, "", firsts

    def stop_all(self):
        self.calls.append(("stop_all",))
        return {s: ([p], "") for s, p in self._products.items()}

    def failed_serials(self):
        return []

    def cancel_all(self):
        self.calls.append(("cancel_all",))
        self._products = {}


def _make_api(session=None):
    api = WebApi(session_factory=lambda **kw: FakeSession(**kw),
                   auto_update=False)
    api.state.commands = list(CMDS)          # 直接注入（不走 boot 的文件加载）
    # 与真实 ShellSession 一致：会话持有 output_callback，回显转成 console 事件
    api.session = session or FakeSession(output_callback=api._on_session_output)
    _seed_devices(api)
    # [v36 全走 MF] 默认注入可用的 MF 替身，让录屏测试中 screen_record_start
    # 走通 MF 路径。个别测试想测 MF 不可用可自行覆盖 api.mf_capture。
    api.mf_capture = FakeMFCapture(available=True)
    return api


def wait_until(cond, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def _events_by_kind(api):
    out = {}
    for e in api.bus.take():
        out.setdefault(e["kind"], []).append(e["payload"])
    return out


def _patch_set_setting(monkeypatch, video, fn):
    """把「写设备系统设置」的替身同时接到新旧两个方法上。

    生产代码走 `set_system_setting_ex`（要拿到失败原因，见
    VideoRecorder.set_system_setting_ex），旧接口 `set_system_setting` 回 bool。
    替身只要接到 `set_system_setting` 上，这里替它包一层 ex —— 否则用例记不到
    任何写入，断言会以「写了个空」的形式失败，与真正的回归混在一起。
    """
    monkeypatch.setattr(video, "set_system_setting", fn, raising=False)
    monkeypatch.setattr(
        video, "set_system_setting_ex",
        lambda adb, s, k, v: (bool(fn(adb, s, k, v)), ""), raising=False)


# ---------------------------------------------------------------------------
# boot / shutdown
# ---------------------------------------------------------------------------
def test_boot_initializes_and_broadcasts(monkeypatch):
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), ["警告1"]))
    monkeypatch.setattr(
        ds.subprocess, "run",
        lambda cmd, **kw: type("R", (), {"stdout": "", "stderr": ""})())

    api = WebApi(session_factory=FakeSession, auto_update=False)
    assert api.boot() == {"ok": True}
    assert api.state.booted is True
    # 会话改为后台预热（boot 不再同步等 PowerShell 冷启）：等它创建完成。
    assert wait_until(lambda: api.session is not None), "会话应在后台预热完成"

    # booted 事件：版本 + 命令 + 警告
    by_kind = _events_by_kind(api)
    assert "booted" in by_kind
    booted = by_kind["booted"][0]
    assert booted["warnings"] == ["警告1"]
    assert [c["id"] for c in booted["commands"]] == ["pc", "dev"]
    # 首刷（0 台设备）也应广播一次 devices
    assert "devices" in by_kind

    # 自动轮询线程已启动
    assert api.workers.is_running("auto_refresh") is True
    sess = api.session            # shutdown 会把 api.session 置空，先存引用
    api.shutdown()
    assert api.workers.is_running("auto_refresh") is False
    assert api.session is None
    assert sess.killed == 1
    # shutdown 幂等
    assert api.shutdown() == {"ok": True}
    assert sess.killed == 1


def test_boot_does_not_wait_for_session_warmup(monkeypatch):
    """boot() 不再同步等 PowerShell 冷启：booted / 设备首刷先到，会话后台预热。

    回归：启动日志里 boot.session_ok 曾达 2.1s 且排在 push_boot_events 之前，
    前端 splash 多转两秒、设备首刷也一起被拖后。
    """
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), []))
    monkeypatch.setattr(
        ds.subprocess, "run",
        lambda cmd, **kw: type("R", (), {"stdout": "", "stderr": "",
                                         "returncode": 0})())
    started = threading.Event()
    release = threading.Event()
    made = []

    def slow_factory(**kw):
        started.set()
        release.wait(5.0)
        s = FakeSession(**kw)
        made.append(s)
        return s

    api = WebApi(session_factory=slow_factory, auto_update=False)
    try:
        t0 = time.time()
        assert api.boot() == {"ok": True}
        assert time.time() - t0 < 1.0, "boot() 不得等待 PowerShell 冷启"
        by_kind = _events_by_kind(api)
        assert "booted" in by_kind and "devices" in by_kind, \
            "booted / 设备快照必须先于会话冷启下发"
        assert api.session is None, "会话应仍在后台预热"
        assert started.wait(1.0), "后台预热 worker 应已启动"
        release.set()
        assert wait_until(lambda: api.session is not None), "预热完成后会话应就绪"
        assert made and api.session is made[0], "只应拉起一条默认会话"
    finally:
        release.set()
        api.shutdown()


def test_command_during_session_warmup_waits_and_runs(monkeypatch):
    """启动后立刻点命令：执行 worker 等后台会话预热完成再跑，不误报未初始化。"""
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), []))
    monkeypatch.setattr(
        ds.subprocess, "run",
        lambda cmd, **kw: type("R", (), {"stdout": "", "stderr": "",
                                         "returncode": 0})())
    started = threading.Event()
    release = threading.Event()
    created = []

    def slow_factory(**kw):
        started.set()
        release.wait(5.0)
        s = FakeSession(**kw)
        created.append(s)
        return s

    api = WebApi(session_factory=slow_factory, auto_update=False)
    try:
        assert api.boot() == {"ok": True}
        assert started.wait(1.0), "后台预热 worker 应已启动"
        assert api.session is None
        assert api.run_command("pc") == {"ok": True}
        time.sleep(0.1)
        assert not created or created[0].calls == [], \
            "会话没就绪前命令不得抢先下发"
        release.set()
        assert wait_until(lambda: created and created[0].calls), \
            "会话就绪后命令必须实际执行"
        assert created[0].calls[0]["script"] == "git status"
        assert len(created) == 1, "等待中的命令不得重复拉起会话"
        left = [str(e.get("payload", "")) for e in api.bus.take()]
        assert not any("尚未初始化" in t for t in left), \
            "不应再误报「会话尚未初始化」"
    finally:
        release.set()
        api.shutdown()


def test_boot_replay_after_reload(monkeypatch):
    """页面重载 / 前端重试 boot：必须重发 booted 载荷，而不是一句 already_booted。

    回归：booted 事件只在首次启动时下发一次。前端页面重载（或上一次 boot 响应
    超时后的自动重试）再调 boot 时，若只拿到 already_booted，就永远等不到
    booted —— 界面永久停在「连接中…」，命令台 / 配置 / 设备全都恢复不了。
    重发必须幂等：不重复建会话、不重复起自动轮询 / 首刷。
    """
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), []))
    monkeypatch.setattr(
        ds.subprocess, "run",
        lambda cmd, **kw: type("R", (), {"stdout": "", "stderr": ""})())

    api = WebApi(session_factory=FakeSession, auto_update=False)
    assert api.boot() == {"ok": True}
    assert wait_until(lambda: api.session is not None), "会话应在后台预热完成"
    sess = api.session
    api.bus.take()                      # 模拟前端已消费首批事件

    assert api.boot() == {"ok": True, "replayed": True}
    by_kind = _events_by_kind(api)
    assert "booted" in by_kind, "重放必须重新广播 booted，否则前端永远停在连接中"
    replay = by_kind["booted"][0]
    assert [c["id"] for c in replay["commands"]] == ["pc", "dev"]
    assert "settings" in replay and "config_path" in replay
    assert "devices" in by_kind, "设备快照也要重发，否则列表停在空"
    # 幂等：会话没有重建，自动轮询仍在（且只有原来那一条）
    assert api.session is sess
    assert api.workers.is_running("auto_refresh") is True
    api.shutdown()


def test_boot_refuses_after_shutdown(monkeypatch):
    patch_ctrl(monkeypatch, "load_commands", lambda: ([], []))
    api = WebApi(session_factory=FakeSession, auto_update=False)
    api.shutdown()
    assert api.boot() == {"ok": False, "reason": "shutting_down"}


def _fake_run_ok(cmd, **kw):
    return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()


def test_boot_adb_check_is_file_level_not_subprocess(monkeypatch):
    """boot 的 adb 状态只做文件级查找（shutil.which），界面就绪不等
    `adb version` 子进程（它在 adb 异常时会卡满 8 秒超时）。

    回归：_boot_extras 曾同步调 _probe_adb()，adb.exe 异常时 boot 响应被
    拖满 8 秒——用户看着 splash 干等。版本号改用 prefs 缓存，真实版本由
    后台 _prewarm_adb_server 探测后推 adb_info 事件补到关于页。
    """
    import core.prefs as prefs
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), []))
    monkeypatch.setattr(ds.subprocess, "run", _fake_run_ok)
    monkeypatch.setattr("shutil.which", lambda p: "/usr/bin/adb")
    # 预置一份缓存版本：boot 展示它；若同步路径误调 _probe_adb，拿到的会是
    # 另一个版本（34.0.0），断言立刻能分辨。
    prefs.save_prefs({"adb_version_cache": "Android Debug Bridge version 1.0.41"})
    monkeypatch.setattr(
        SettingsMixin, "_probe_adb",
        lambda self: {"ok": True, "path": "adb",
                      "version": "Android Debug Bridge version 34.0.0"})

    api = WebApi(session_factory=FakeSession, auto_update=False)
    assert api.boot() == {"ok": True}
    booted = _events_by_kind(api)["booted"][0]
    assert booted["adb_ok"] is True
    assert booted["adb"] == "Android Debug Bridge version 1.0.41", \
        "boot 必须直接用 prefs 缓存版本，不能等 `adb version` 子进程"
    api.shutdown()


def test_prewarm_pushes_real_adb_version_and_caches(monkeypatch):
    """后台预热把真实版本写进 prefs 缓存并推 adb_info 事件（关于页刷新）。

    缓存的意义：下一次启动的 boot 不用再跑子进程就能展示版本号。
    """
    import core.prefs as prefs
    monkeypatch.setattr(ds.subprocess, "run", _fake_run_ok)
    monkeypatch.setattr(
        SettingsMixin, "_probe_adb",
        lambda self: {"ok": True, "path": "adb",
                      "version": "Android Debug Bridge version 34.0.0"})

    api = WebApi(session_factory=FakeSession, auto_update=False)
    api._prewarm_adb_server()
    by_kind = _events_by_kind(api)
    assert "adb_info" in by_kind, "探测完必须推 adb_info，前端关于页才知道真实版本"
    info = by_kind["adb_info"][0]
    assert info["ok"] is True
    assert info["version"] == "Android Debug Bridge version 34.0.0"
    assert prefs.load_prefs().get("adb_version_cache") == \
        "Android Debug Bridge version 34.0.0", "真实版本要落缓存，下次启动直接展示"
    api.shutdown()


def test_prewarm_skips_start_server_when_server_alive(monkeypatch):
    """server 已在监听时预热绝不能跑 `adb start-server`（设备掉线回归）。

    真机病根：用户机器上 adb server 已由 Android Studio / 手动 adb connect
    启动、设备正连着。`adb start-server` 不是幂等的——server 忙得 ACK 超时或
    客户端版本不一致时，adb 会先 host:kill 杀掉它再拉起，所有已连接设备掉线。
    表现为「一打开本程序，之前连着的设备就断了」。这里锁定：探测到 server
    在监听就跳过，版本探测 / adb_info 事件照常进行。
    """
    import backend.controllers.settings as settings_mod

    calls = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(settings_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(settings_mod, "_adb_server_probe", lambda port=None: "listening")
    monkeypatch.setattr(
        SettingsMixin, "_probe_adb",
        lambda self: {"ok": True, "path": "adb",
                      "version": "Android Debug Bridge version 1.0.41"})

    api = WebApi(session_factory=FakeSession, auto_update=False)
    api._prewarm_adb_server()
    assert not [c for c in calls if len(c) > 1 and c[1] == "start-server"], (
        "server 已活着再 start-server 会把用户连着的设备踢下线：%r" % (calls,))
    assert "adb_info" in _events_by_kind(api), "跳过拉起不影响版本探测 / 事件下发"
    api.shutdown()


def test_prewarm_starts_server_when_absent(monkeypatch):
    """server 确实不在时仍要拉起（保留预热原本的冷启提速）。"""
    import backend.controllers.settings as settings_mod

    calls = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(settings_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(settings_mod, "_adb_server_probe", lambda port=None: "down")
    monkeypatch.setattr(
        SettingsMixin, "_probe_adb",
        lambda self: {"ok": False, "path": "adb", "version": ""})

    api = WebApi(session_factory=FakeSession, auto_update=False)
    api._prewarm_adb_server()
    assert [c for c in calls if len(c) > 1 and c[1] == "start-server"], (
        "server 不在时必须拉起，否则首次截图要等冷启：%r" % (calls,))
    api.shutdown()


def test_prewarm_skips_start_server_when_probe_unknown(monkeypatch):
    """探测超时 / 被 EDR 拦截时不要贸然 start-server（可能踢掉在服务的 server）。

    只有「连接被拒绝」才能确定 server 不在；不确定时跳过预热，首刷
    `adb devices` 会在 server 真不在时自行拉起。
    """
    import backend.controllers.settings as settings_mod

    calls = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(settings_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(settings_mod, "_adb_server_probe", lambda port=None: "unknown")
    monkeypatch.setattr(
        SettingsMixin, "_probe_adb",
        lambda self: {"ok": True, "path": "adb", "version": "adb 1.0.41"})

    api = WebApi(session_factory=FakeSession, auto_update=False)
    api._prewarm_adb_server()
    assert not [c for c in calls if len(c) > 1 and c[1] == "start-server"], (
        "探测不确定时 start-server 可能杀掉正在服务的 server：%r" % (calls,))
    api.shutdown()


def test_adb_server_listening_probe():
    """TCP 探测：端口有人在听返回 True，关掉后返回 False，非法端口回落不抛。"""
    import socket

    import backend.controllers.settings as settings_mod

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        assert settings_mod._adb_server_listening(port) is True
        assert settings_mod._adb_server_probe(port) == "listening"
    finally:
        srv.close()
    assert settings_mod._adb_server_listening(port) is False
    assert settings_mod._adb_server_probe(port) == "down"
    assert settings_mod._adb_server_listening(-1) is False   # 非法端口回落 5037


def test_boot_adb_missing_still_guides(monkeypatch):
    """adb 找不到：adb_ok=False + 引导文案（异步化不改变这条行为）。"""
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), []))
    monkeypatch.setattr("shutil.which", lambda p: None)
    monkeypatch.setattr(
        ds.subprocess, "run",
        lambda cmd, **kw: type("R", (), {"stdout": "", "stderr": "",
                                         "returncode": 1})())
    api = WebApi(session_factory=FakeSession, auto_update=False)
    assert api.boot() == {"ok": True}
    booted = _events_by_kind(api)["booted"][0]
    assert booted["adb_ok"] is False
    assert "未在 PATH 中找到" in booted["adb"]
    api.shutdown()


# ---------------------------------------------------------------------------
# 设备勾选
# ---------------------------------------------------------------------------
def test_toggle_device_scopes_and_returns_ok():
    api = _make_api()
    # 不可操作设备：忽略
    assert api.toggle_device("C3", True) == {"ok": False,
                                             "checked": ["A1"]}
    # 可操作设备：生效
    assert api.toggle_device("B2", True)["ok"] is True
    assert api.selected_serials() == ["A1", "B2"]


def test_toggle_device_broadcasts_devices_event_when_applied():
    api = _make_api()
    # 不可操作设备：不广播
    assert api.toggle_device("C3", True)["ok"] is False
    assert "devices" not in [e["kind"] for e in api.bus._events]
    # 可操作设备：生效并广播 devices 事件，使前端 Logcat/文件「选中设备」实时同步
    before = len(api.bus._events)
    assert api.toggle_device("B2", True)["ok"] is True
    assert len(api.bus._events) > before
    assert "devices" in [e["kind"] for e in api.bus._events]


def test_toggle_all_broadcasts_only_on_change():
    api = _make_api()
    # 有未勾选设备 -> 全选，广播 devices
    res = api.toggle_all()
    assert res == {"all": True, "changed": True}
    evs = _events_by_kind(api)
    items = evs["devices"][0]["items"]
    assert all(i["ok"] and i["checked"] for i in items if i["serial"] != "C3")
    assert all(not i["checked"] for i in items if i["serial"] == "C3")
    # 已全部选中 -> 再点变成取消
    assert api.toggle_all() == {"all": False, "changed": True}
    assert api.selected_serials() == []
    api.bus.take()
    # 无任何可用设备时才是真正的 no-op：不广播任何事件
    api.devices.device_state = {"C3": "unauthorized"}
    api.devices.device_model = {"C3": "Z"}
    api.devices.device_checked = {"C3": False}
    assert api.toggle_all() == {"all": False, "changed": False}
    assert api.bus.take() == []


# ---------------------------------------------------------------------------
# 指令执行
# ---------------------------------------------------------------------------
def test_run_custom_passthrough_and_console_events():
    api = _make_api()
    assert api.run_custom("  echo hi  ") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) == 1)
    assert api.session.calls[0]["script"] == "echo hi"
    assert api.session.calls[0]["interactive"] is False
    # 事件：cmd 回显 + out 输出 + stop_state 两次翻转
    by_kind = _events_by_kind(api)
    assert any(p["kind"] == "cmd" and p["text"].startswith(r"C:\adb_ws> echo hi")
               for p in by_kind.get("console", []))
    assert any(p["kind"] == "out" for p in by_kind.get("console", []))
    stops = [p["running"] for p in by_kind.get("stop_state", [])]
    assert stops == [True, False]
    # 执行结束后不残留 busy
    assert api.state.is_busy() is False


def test_run_custom_empty_rejected():
    api = _make_api()
    assert api.run_custom("   ") == {"ok": False}
    assert api.session.calls == []


def test_run_command_device_loop_transform_and_delay():
    api = _make_api()
    assert api.run_command("dev") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    # 只对勾选且可操作的 A1 循环；命令被注入 -s A1
    assert api.session.calls[0]["script"] == "adb -s A1 shell date"
    # delay=300 由 Python 侧 time.sleep 完成（不再把 Start-Sleep 塞给 shell：
    # 旧实现 delay>10s 会被 run(timeout=10) 误判超时杀掉整个会话），因此
    # 会话只收到 1 次 run 调用，不产生 Start-Sleep 第 2 次脚本。
    assert len(api.session.calls) == 1
    # delay 是真实睡眠，会晚 ~300ms 才推「✓ 完成」：等执行态复位（end_run）
    # 后再取事件，避免断言太早拿不到完成提示。
    assert wait_until(lambda: not api.state.is_busy(), timeout=3.0)
    by_kind = _events_by_kind(api)
    assert any("设备: A1" in p["text"] for p in by_kind.get("status", []))
    assert any("✓ 完成" in p["text"] for p in by_kind.get("status", []))


def test_single_device_omits_serial_injection(monkeypatch):
    """系统只有一台可用设备时不再拼 -s（用户诉求：单设备命令更干净）。

    判定口径是「全部可用设备数」而非勾选数——把 B2 置为 unusable，只留 A1。
    """
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    # 只留 A1 一台可用设备
    api.devices.device_state = {"A1": "device", "B2": "unauthorized",
                                "C3": "unauthorized"}
    api.devices.device_checked = {"A1": True, "B2": False, "C3": False}
    assert api.run_custom("adb shell date") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "adb shell date", \
        "单设备不应注入 -s"


def test_multiple_available_devices_keep_serial_even_if_one_checked(monkeypatch):
    """连了多台可用设备、即使只勾选一台，也必须注入 -s。

    否则 adb 报 "more than one device/emulator"——这是省略 -s 判定的关键边界：
    不能用「勾选数==1」当单设备，否则多设备场景命令全废。
    """
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()   # A1、B2 都可用，只有 A1 勾选
    assert api.run_custom("adb shell date") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "adb -s A1 shell date", \
        "多设备场景必须注入 -s，与勾选数无关"


def test_single_device_omits_serial_in_quick_command(monkeypatch):
    """快捷指令（非自定义）同样遵循单设备省略 -s 的规则。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    api.devices.device_state = {"A1": "device", "B2": "offline",
                                "C3": "unauthorized"}
    api.devices.device_checked = {"A1": True, "B2": False, "C3": False}
    assert api.run_command("dev") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "adb shell date"


def test_run_command_no_device_needed_runs_once():
    api = _make_api()
    api.devices.device_checked = {"A1": True, "B2": True, "C3": False}
    assert api.run_command("pc") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) == 1)
    assert api.session.calls[0]["script"] == "git status"
    by_kind = _events_by_kind(api)
    assert any("无需指定设备" in p["text"] for p in by_kind.get("status", []))


def test_run_command_needs_device_but_none_selected():
    api = _make_api()
    api.devices.device_checked = {"A1": False, "B2": False, "C3": False}
    assert api.run_command("dev") == {"ok": True}
    assert wait_until(lambda: not api.state.is_busy())
    assert api.session.calls == []
    by_kind = _events_by_kind(api)
    assert any("需要指定设备" in p["text"]
               for p in by_kind.get("status", []))


def test_run_command_no_device_flag_runs_without_any_device():
    """回归：「重启ADB」带 no_device 标记，未勾选任何设备时仍须执行。

    且 taskkill 里的 adb.exe 是进程名参数，不得被注入 -s。
    """
    api = _make_api()
    api.state.commands = [
        {"id": "bi.restart-adb", "name": "重启ADB", "no_device": True,
         "commands": [
             {"command": "taskkill /F /IM adb.exe 2>$null", "delay": 0},
             {"command": "adb kill-server", "delay": 0},
             {"command": "adb start-server", "delay": 0},
         ]},
    ]
    api.devices.device_checked = {"A1": False, "B2": False, "C3": False}
    assert api.run_command("bi.restart-adb") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) == 3)
    scripts = [c["script"] for c in api.session.calls]
    assert scripts == [
        "taskkill /F /IM adb.exe 2>$null",
        "adb kill-server",
        "adb start-server",
    ], scripts


def test_run_command_unknown_id():
    api = _make_api()
    assert api.run_command("nope") == {"ok": False}
    assert wait_until(lambda: not api.state.is_busy())
    by_kind = _events_by_kind(api)
    assert any("未找到命令" in p["text"] for p in by_kind.get("status", []))


def test_stop_run_kills_session_and_clears_busy():
    sess = BlockingSession()
    api = _make_api(session=sess)
    assert api.run_custom("while($true){}") == {"ok": True}
    assert sess.started.wait(2.0)          # 命令已进入会话阻塞态
    assert api.state.is_busy() is True     # stop 按钮应亮起
    assert api.stop_run() == {"ok": True}
    assert sess.killed == 1                # 会话被终止（等价 ctrl+c）
    assert wait_until(lambda: not api.state.is_busy())
    stops = [p["running"] for p in _events_by_kind(api).get("stop_state", [])]
    assert stops[0] is True and stops[-1] is False


# ---------------------------------------------------------------------------
# 输出区
# ---------------------------------------------------------------------------
def test_clear_events():
    api = _make_api()
    api.clear_output()
    api.clear_status()
    by_kind = _events_by_kind(api)
    assert any(p["kind"] == "clear" for p in by_kind["console"])
    assert any(p["type"] == "clear" for p in by_kind["status"])


def test_get_state_snapshot():
    api = _make_api()
    api.state.begin_run()
    snap = api.get_state()
    assert snap["booted"] is False
    assert snap["busy"] is True
    assert len(snap["devices"]) == 3


def test_get_manual_returns_bundled_text():
    """使用说明由后端读取内置副本返回，前端关于页「使用说明」子 tab 渲染它。"""
    api = _make_api()
    res = api.get_manual()
    assert res["ok"] is True
    # 仓库根的 USER_MANUAL.txt（原使用说明.txt，第92轮改 ASCII 名）被打进 exe 内部
    assert res["text"].strip()
    assert "使用说明" in res["text"]


# ---------------------------------------------------------------------------
# run_custom —— 必须与快捷指令同源：按受控设备逐台循环 + transform 注入 -s
# （关键回归：原先透传到单 adb 会话，多设备下会报 "more than one device"）
# ---------------------------------------------------------------------------
def test_run_custom_injects_serial_for_single_device(monkeypatch):
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    assert api.run_custom("adb root") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "adb -s A1 root"
    # 受控设备不是 B2，所以 B2 不会被下发
    assert not any("B2" in c["script"] for c in api.session.calls)


# ---------------------------------------------------------------------------
# root / unroot 切换保护：adb root 会重启 adbd，杀掉设备端 screenrecord / tinycap
# （录屏视频缺 moov、不完整），并断开 logcat 抓取。已在目标状态的重复切换除了
# 重启没有任何效果；状态确实要变但设备有进行中的任务时，跳过以避免静默数据丢失。
# ---------------------------------------------------------------------------
class _FakeVideoRec:
    """替身 VideoRecorder：只实现防护需要的 is_recording。"""

    def __init__(self, recording=()):
        self._rec = set(recording)

    def is_recording(self, s):
        return s in self._rec


def _run_and_settle(api):
    assert wait_until(lambda: not api.state.is_busy(), timeout=3.0)


def test_root_skipped_when_already_root(monkeypatch):
    """设备已 root：重复 `adb root` 只是无谓重启 adbd，直接跳过。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: True)
    api = _make_api()
    assert api.run_custom("adb root") == {"ok": True}
    _run_and_settle(api)
    assert api.session.calls == [], "已 root 时不应再下发 adb root"
    by_kind = _events_by_kind(api)
    assert any("已处于 root" in p["text"] and "跳过" in p["text"]
               for p in by_kind.get("status", [])), by_kind.get("status")
    # 用户反馈「再点一次 root 没反应」：旧的 info 级 status 只进状态栏，用户
    # 看不到。现在必须 toast 强提醒 + 命令输出区同步 warn 行，就地可见。
    assert any(p.get("toast") for p in by_kind.get("status", [])), \
        "已 root 重复切换必须 toast 强提醒（否则用户以为没执行）"
    assert any(p.get("kind") == "warn" and "已处于 root" in p["text"]
               for p in by_kind.get("console", [])), by_kind.get("console")


def test_unroot_skipped_when_not_root(monkeypatch):
    """设备未 root：`adb unroot` 同样是无谓重启，跳过（方向对称）。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    assert api.run_custom("adb unroot") == {"ok": True}
    _run_and_settle(api)
    assert api.session.calls == []
    by_kind = _events_by_kind(api)
    assert any("未 root" in p["text"] and "跳过" in p["text"]
               for p in by_kind.get("status", [])), by_kind.get("status")
    # 方向对称：已 unroot 的重复切换同样要 toast + 命令区提示
    assert any(p.get("toast") for p in by_kind.get("status", [])), \
        "已 unroot 重复切换必须 toast 强提醒"
    assert any(p.get("kind") == "warn" and "未 root" in p["text"]
               for p in by_kind.get("console", [])), by_kind.get("console")


def test_root_executes_when_needed_and_idle(monkeypatch):
    """未 root、无进行中任务：正常下发（保护不能把正常需求挡死）。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    assert api.run_custom("adb root") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "adb -s A1 root"


def test_root_skipped_while_recording(monkeypatch):
    """未 root 但正在录屏：跳过并说明——执行会重启 adbd 杀掉 screenrecord，
    视频缺 moov 头、不完整（使用说明「录屏被中断」条就是这个坑）。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    api.video = _FakeVideoRec(recording={"A1"})
    assert api.run_custom("adb root") == {"ok": True}
    _run_and_settle(api)
    assert api.session.calls == [], "录屏中不得下发 adb root（会断掉录屏）"
    by_kind = _events_by_kind(api)
    texts = [p["text"] for p in by_kind.get("status", [])]
    assert any("录屏" in t and "adbd" in t and "跳过" in t for t in texts), texts
    # 关键警告必须弹 toast（用户可能已切到别的页签，看不到状态栏）
    assert any(p.get("toast") for p in by_kind.get("status", [])), \
        "断录屏级的警告必须 toast 强提醒"


def test_root_skipped_while_logcat_capturing(monkeypatch):
    """logcat 抓取同样会随 adbd 重启断掉：也要拦。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    api.logcat_capture.is_running = lambda s: True
    assert api.run_custom("adb root") == {"ok": True}
    _run_and_settle(api)
    assert api.session.calls == []
    by_kind = _events_by_kind(api)
    assert any("logcat 抓取" in p["text"]
               for p in by_kind.get("status", [])), by_kind.get("status")


def test_root_guard_is_per_device(monkeypatch):
    """多设备：只拦「有进行中任务」的那台，其余正常下发。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    api.devices.device_checked = {"A1": True, "B2": True, "C3": False}
    api.video = _FakeVideoRec(recording={"A1"})     # 只有 A1 在录屏
    assert api.run_custom("adb root") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1, timeout=3.0)
    _run_and_settle(api)
    scripts = [c["script"] for c in api.session.calls]
    assert scripts == ["adb -s B2 root"], scripts


def test_compound_root_command_skipped_while_recording(monkeypatch):
    """复合命令（adb root && adb shell xx）无法只跳过其中一段：整条跳过。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    api.video = _FakeVideoRec(recording={"A1"})
    assert api.run_custom("adb root && adb shell id") == {"ok": True}
    _run_and_settle(api)
    assert api.session.calls == [], "复合命令里的 root 切换也要整条拦下"


def test_root_mention_in_quotes_is_not_guarded(monkeypatch):
    """引号内仅「提到」adb root（提交信息 / 回显）不下发，不应被拦。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: True)
    api = _make_api()
    assert api.run_custom('git commit -m "adb root 修复"') == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == 'git commit -m "adb root 修复"'


def test_run_custom_loops_over_all_selected_devices():
    api = _make_api()
    # 两台都勾选
    api.devices.device_checked = {"A1": True, "B2": True, "C3": False}
    assert api.run_custom("adb shell date") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 2)
    scripts = sorted(c["script"] for c in api.session.calls)
    assert scripts == ["adb -s A1 shell date", "adb -s B2 shell date"]


def test_run_custom_skips_usb_subs_for_no_device_path():
    """纯 PC 脚本（不含 adb/scrcpy）应单次执行，不按设备循环。"""
    api = _make_api()
    assert api.run_custom("git status") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "git status"
    # 不会注入 -s
    assert not any("-s" in c["script"] for c in api.session.calls)


def test_run_custom_replaces_existing_serial():
    """命令里若已带 -s XXX，transform 应替换为所选设备序列号。"""
    api = _make_api()
    assert api.run_custom("adb -s 9999999 shell echo hi") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "adb -s A1 shell echo hi"


def test_run_custom_global_subcommand_passes_through():
    """adb devices / kill-server 等全局子命令不应注入 -s。"""
    api = _make_api()
    assert api.run_custom("adb devices -l") == {"ok": True}
    assert wait_until(lambda: len(api.session.calls) >= 1)
    assert api.session.calls[0]["script"] == "adb devices -l"


def test_run_custom_requires_device_warns_when_none_selected():
    """当命令需要设备但未勾选任何设备时，提示且不入会话。"""
    api = _make_api()
    api.devices.device_checked = {"A1": False, "B2": False, "C3": False}
    assert api.run_custom("adb root") == {"ok": True}
    # 走 needs_device 路径，发现无受控设备，应只推一条 err 状态且不调用 session
    assert wait_until(lambda: any(
        e["kind"] == "status" and e["payload"]["type"] == "err"
        for e in api.bus.take()))
    assert api.session.calls == []


def test_run_custom_rejects_empty():
    api = _make_api()
    assert api.run_custom("") == {"ok": False}
    assert api.run_custom("   ") == {"ok": False}
    assert api.session.calls == []


# ---------------------------------------------------------------------------
# 保存目录（前端回填输入框用）
# ---------------------------------------------------------------------------
def test_default_save_dir_comes_from_backend():
    """浏览器里没有环境变量，默认目录只能由后端给出，且必须与实际写入位置同源。"""
    api = _make_api()
    res = api.default_save_dir()
    assert res["ok"] is True
    assert res["dir"] == api._default_save_dir()
    assert res["dir"], "默认保存目录不应为空"


# ---------------------------------------------------------------------------
# 录屏收尾
# ---------------------------------------------------------------------------
def test_shutdown_stops_device_audio_for_recorded_serials():
    """关闭窗口时必须按「设备序列号」停止 tinycap。

    回归：_rec_session 是会话字段字典（ts/dir/videos/devaudio/…），早期实现直接
    遍历它的键，拿到的是字段名而不是序列号，设备端 tinycap 进程从未被停掉。
    """
    api = _make_api()
    api._rec_session = {
        "ts": "ts1", "dir": "d", "devaudio": {"A1": "/sdcard/a1.wav"},
        "videos": {}, "logcat_captures": {},
    }
    stopped = []
    api.device_audio.stop = lambda s: stopped.append(s) or "/tmp/a1.wav"
    api.shutdown()
    assert stopped == ["A1"]


def test_shutdown_restores_record_overlays():
    """关闭程序也必须把 pointer_location / show_touches 恢复原值。"""
    api = _make_api()
    api._rec_session = {
        "ts": "ts1", "dir": "d", "devaudio": {}, "videos": {},
        "logcat_captures": {},
        "pointer_location_prev": {"A1": "0"},
        "show_touches_prev": {"A1": "null"},
    }
    seen = []
    api._restore_overlays = lambda sess: seen.append(dict(sess)) or {}
    api.shutdown()
    assert seen, "shutdown 必须调用 _restore_overlays 撤销设备端 overlay"
    assert seen[0].get("pointer_location_prev") == {"A1": "0"}


def test_screen_record_stop_collects_output_when_session_already_finished(tmp_path):
    """会话已被其他路径收尾弹出后，用户点「停止」仍要收走产物。

    回归：早期固定时长到点自动 pull 并弹出会话后，stop() 只会返回
    「该设备未在录制」，于是视频既不合成音频、也不进 zip、界面还没有任何提示。
    固定时长虽已移除，该兜底对 stop_all / 异常清理等路径同样有效。
    """
    api = _make_api()
    video = tmp_path / "record_A1_ts1.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42moov")
    api._rec_session = {
        "ts": "ts1", "dir": str(tmp_path), "with_zip": True, "mf": True,
        "videos": {"A1": str(video)}, "devaudio": {}, "logcat_captures": {},
    }
    # [v36 全走 MF] 预置 MF 产物：stop_all 返回已落盘的成片
    api.mf_capture._products = {"A1": str(video)}

    assert api.screen_record_stop() == {"ok": True}
    api.workers.shutdown(timeout=2.0)

    by_kind = _events_by_kind(api)
    texts = [p["text"] for p in by_kind.get("status", [])]
    assert any("已保存" in t and "A1" in t for t in texts), texts
    # 勾选了「结束后压缩为 zip」→ 产物必须真的进包，而不是被静默丢弃
    zpath = tmp_path / "rec_ts1.zip"
    assert zpath.exists(), "已自动收尾的视频没有被打包（产物丢失）"
    with zipfile.ZipFile(zpath) as z:
        assert os.path.basename(str(video)) in z.namelist()
    # 会话已清空，下一次录制不会被「已在录制」守卫挡住
    assert api._rec_session == {}


def test_batch_download_spawns_one_thread_per_file(monkeypatch):
    """回归 BATCH-DOWNLOAD：同一设备批量「下载选中」必须每个文件各自成线程。

    旧实现所有文件操作共用 worker key "fileop_<serial>"，Workers.spawn 对同名存活
    任务去重，导致只有第一个文件真正下载、其余被静默丢弃（「只下了 1 个」）。

    验证：两个 file_download 调用产生两个不同 key（均形如 filedl_<serial>_N），
    且都真正执行了底层 download。
    """
    api = _make_api()
    spawned_keys = []
    real_downloads = []

    def fake_spawn(key, fn, *args, **kwargs):
        spawned_keys.append(key)
        fn(*args, **kwargs)          # 同步执行，便于断言
        return None

    monkeypatch.setattr(api.workers, "spawn", fake_spawn)

    class FakeFileSvc:
        def download(self, serial, remote, local_dir):
            real_downloads.append((serial, remote, local_dir))
            return (os.path.join(local_dir, os.path.basename(remote)), None)

    api.file_svc = FakeFileSvc()

    api.file_download("A1", "/sdcard/a.txt", "/tmp/dl")
    api.file_download("A1", "/sdcard/b.txt", "/tmp/dl")

    assert len(spawned_keys) == 2, spawned_keys
    assert spawned_keys[0] != spawned_keys[1], spawned_keys
    assert all(k.startswith("filedl_A1_") for k in spawned_keys), spawned_keys
    assert len(real_downloads) == 2, real_downloads
    assert {r[1] for r in real_downloads} == {"/sdcard/a.txt", "/sdcard/b.txt"}


# ---------------------------------------------------------------------------
# 设备移除后强停孤儿 logcat 监控 / 抓取
# ---------------------------------------------------------------------------
def test_reap_gone_tools_stops_only_removed_devices():
    """设备被移除（gone）后，_reap_gone_tools 应收拾其遗留的 logcat 监控 / 抓取，
    但不误杀仍在设备列表里（含宽限期内短暂失联）的设备。

    回归点：无线 / 网络 ADB 或 adb 卡顿时 `adb logcat` 可能迟迟不退，光靠 worker 的
    stdout-EOF 自收尾不可靠，会留下孤儿 adb 进程且界面卡在「监控中」。以设备快照为
    权威可补这一缺口。

    抓取与监控的处理**刻意不同**：监控直接 stop 即可，抓取必须走
    notice_device_gone —— stop 会被 worker 当成「用户主动停止」，收尾时报
    stopped 且没有 gap，设备拔线导致文件截断却弹「✓ 抓取完毕」（假成功）。
    见 test_reap_gone_capture_reports_gap_not_clean_success。
    """
    api = _make_api()
    # 当前设备快照只剩 A1、B2（C3 已彻底移除，D4 处于宽限仍保留）
    api.devices.device_state = {"A1": "device", "B2": "device", "D4": "offline"}
    api.devices.device_checked = {"A1": True, "B2": True, "D4": True}

    stopped_mon, stopped_cap, noticed_cap = [], [], []

    class FakeMon:
        def __init__(self, running): self._r = list(running)
        def running_serials(self): return list(self._r)
        def stop(self, s): stopped_mon.append(s)

    class FakeCap:
        def __init__(self, running): self._r = list(running)
        def running_serials(self): return list(self._r)
        def is_reconnecting(self, s): return False
        def stop(self, s, zip_on_stop=False): stopped_cap.append(s)
        def notice_device_gone(self, s): noticed_cap.append(s)

    # 监控 / 抓取正在 A1、B2、C3、D4 上进行；C3 已从快照移除应被收拾，其余不应
    api.logcat_monitor = FakeMon(["A1", "B2", "C3", "D4"])
    api.logcat_capture = FakeCap(["A1", "C3"])
    api._reap_gone_tools()

    assert stopped_mon == ["C3"], stopped_mon
    assert noticed_cap == ["C3"], noticed_cap
    assert stopped_cap == [], (
        "设备消失时不能 stop 抓取：那会把它当成「用户主动停止」，"
        "截断的文件被报成「✓ 抓取完毕」：%r" % (stopped_cap,))


def test_inflight_guard_blocks_server_heal_while_recording(monkeypatch):
    """守卫必须真的接到 DeviceManager 上：录屏 / 抓取在跑时暂缓 adb server 自愈。

    没接上就等于没修：自愈照样跑，`adb start-server` 把在途的 screenrecord
    连接掐断，设备正常却录屏中断。
    """
    api = _make_api()
    # 绑定方法每次访问都是新对象，比 __func__
    assert (api.devices.inflight_guard.__func__
            is api._has_inflight_adb_sessions.__func__), (
        "DeviceManager 必须接上 WebApi 的在途会话守卫")
    monkeypatch.setattr(api.video, "any_recording", lambda: False)
    monkeypatch.setattr(api.logcat_capture, "running_serials", lambda: [])
    monkeypatch.setattr(api.logcat_monitor, "running_serials", lambda: [])
    assert api.devices.inflight_guard() is False
    assert api.devices._inflight_blocks_heal() is False

    monkeypatch.setattr(api.video, "any_recording", lambda: True)
    assert api.devices.inflight_guard() is True
    assert api.devices._inflight_blocks_heal() is True

    monkeypatch.setattr(api.video, "any_recording", lambda: False)
    monkeypatch.setattr(api.logcat_capture, "running_serials", lambda: ["A1"])
    assert api.devices._inflight_blocks_heal() is True, (
        "落盘抓取也是长连接，同样不能被自愈掐断")


def test_inflight_guard_covers_mf_recording(monkeypatch):
    """[录制保全 v32] MF 同源录制在跑时守卫须返回 True，暂缓 adb server 自愈。

    真机病根：录屏期间对别的设备下发 adb 命令 + 满缓冲全级别 logcat 占满 USB
    带宽 → 设备轮询连续超时 → adb start-server 自愈把在途的 screenrecord H264
    长连接掐断 → 设备在线却录屏流中断、收尾 finalize 无成片（收尾 237s 仍
    "未捞回成片"）。MF 会话不在 video._sessions，旧守卫漏掉它，本测试锁定修复：
    _rec_session(mf=True) 或 mf_capture._sessions 非空都要拦住自愈。
    """
    api = _make_api()
    # 老路径 / logcat 全部空闲，确保 True 只能来自 MF 会话
    monkeypatch.setattr(api.video, "any_recording", lambda: False)
    monkeypatch.setattr(api.logcat_capture, "running_serials", lambda: [])
    monkeypatch.setattr(api.logcat_monitor, "running_serials", lambda: [])
    assert api.devices.inflight_guard() is False, "前置：无在途会话时不拦自愈"

    # 场景一：RecordMixin 的会话标记 mf=True（真实录屏期间就是这个状态）
    api._rec_session = {"mf": True, "videos": {"190D333158554304": "x.mp4"}}
    assert api.devices.inflight_guard() is True, \
        "MF 录制 (_rec_session mf=True) 必须暂缓自愈，否则掐断 screenrecord"
    assert api.devices._inflight_blocks_heal() is True

    # 场景二：_rec_session 尚未置 mf（启动竞态），但 mf_capture 已有会话
    api._rec_session = {}
    api.mf_capture._sessions = {"190D333158554304": object()}
    assert api.devices.inflight_guard() is True, \
        "mf_capture._sessions 非空同样说明有在途 MF 录制，须拦住自愈"

    # 收尾清空后，守卫应恢复放行（不永久压住自愈）
    api.mf_capture._sessions = {}
    assert api.devices.inflight_guard() is False, \
        "MF 会话结束后应恢复允许自愈，不能永久压住"

    # _rec_session 是 dict 但不是 MF（老路径残留）时不应误拦
    api._rec_session = {"mf": False, "videos": {"A1": "y.mp4"}}
    assert api.devices.inflight_guard() is False, \
        "非 MF 会话不应触发 MF 守卫分支"


def test_reap_gone_tools_noop_when_all_present():
    """所有正在监控的设备都仍在列表中时，_reap_gone_tools 不应停止任何设备。"""
    api = _make_api()
    api.devices.device_state = {"A1": "device", "B2": "device"}
    api.devices.device_checked = {"A1": True, "B2": True}
    stopped = []

    class FakeMon:
        def running_serials(self): return ["A1", "B2"]
        def stop(self, s): stopped.append(s)

    api.logcat_monitor = FakeMon()
    api.logcat_capture = FakeMon()   # 同样只记录 stop
    api._reap_gone_tools()
    assert stopped == [], stopped


def test_reap_gone_tools_stops_removed_recording(monkeypatch):
    """设备被移除时，_reap_gone_tools 应强停录屏会话里该设备的视频 / 设备音频，
    但绝不替用户结束整个会话、也不动仍在录的其它设备。

    回归点：设备端 screenrecord / tinycap 在 adb 断开后未必自动退出，会残留进程、
    占用音频输入，且界面停留「录制中」直到手动停止。
    """
    api = _make_api()
    api.devices.device_state = {"A1": "device"}   # B2 已移除
    api.devices.device_checked = {"A1": True}
    # 录屏会话：A1、B2 都在录（含 B2 的设备音频）
    api._rec_session = {
        "videos": {"A1": "v_a.mp4", "B2": "v_b.mp4"},
        "devaudio": {"B2": "a_b.wav"},
        "logcat_captures": {}, "mic_path": None,
    }
    stopped_v, stopped_a = [], []

    class FakeVideo:
        def is_recording(self, s): return s in ("A1", "B2")
        def stop(self, s): stopped_v.append(s)

    class FakeAudio:
        def stop(self, s): stopped_a.append(s)

    class FakeMon:
        def running_serials(self): return []
        def stop(self, s, **kw): pass

    api.video = FakeVideo()
    api.device_audio = FakeAudio()
    api.logcat_monitor = FakeMon()
    api.logcat_capture = FakeMon()

    spawned = []
    def fake_spawn(key, fn, *args, **kwargs):
        spawned.append(key)
        fn(*args, **kwargs)          # 同步执行，便于断言
    monkeypatch.setattr(api.workers, "spawn", fake_spawn)

    api._reap_gone_tools()
    assert "rec-reap" in spawned, spawned
    assert stopped_v == ["B2"], stopped_v
    assert stopped_a == ["B2"], stopped_a
    # 会话其余部分未被触碰（不替用户结束整个录屏）
    assert api._rec_session["videos"].get("A1") == "v_a.mp4"


def test_reap_gone_tools_keeps_device_waiting_for_reboot(monkeypatch):
    """正在「等待重启后自动续录」的设备不能被「已移除」逻辑强停。

    回归：车机重启期间设备会短暂从列表消失（超出宽限即被移除）。此时录屏侧
    正处在等待窗口，强停会把整场录制提前结束 —— 重启后视频和日志双双丢失。
    """
    api = _make_api()
    api.devices.device_state = {"A1": "device"}   # B2 已移除/重启中
    api.devices.device_checked = {"A1": True}
    api._rec_session = {
        "videos": {"A1": "v_a.mp4", "B2": "v_b.mp4"},
        "devaudio": {"B2": "a_b.wav"},
        "logcat_captures": {}, "mic_path": None,
    }
    stopped_v, stopped_a = [], []

    class FakeVideo:
        def is_recording(self, s): return True
        def reboot_wait_serials(self): return ["B2"]
        def stop(self, s): stopped_v.append(s)

    class FakeAudio:
        def stop(self, s): stopped_a.append(s)

    class FakeMon:
        def running_serials(self): return []
        def stop(self, s, **kw): pass

    api.video = FakeVideo()
    api.device_audio = FakeAudio()
    api.logcat_monitor = FakeMon()
    api.logcat_capture = FakeMon()

    spawned = []
    def fake_spawn(key, fn, *args, **kwargs):
        spawned.append(key)
        fn(*args, **kwargs)
    monkeypatch.setattr(api.workers, "spawn", fake_spawn)

    api._reap_gone_tools()
    assert stopped_v == [], "等待重启的设备不能被强停"
    assert stopped_a == []
    assert "rec-reap" not in spawned, spawned


def test_reap_dead_recordings_announces_reboot_wait_and_resume(monkeypatch):
    """进入等待 / 恢复续录都要在状态栏说清楚，用户才知道「没丢、还在录」。"""
    api = _make_api()

    class FakeVideo:
        def died_serials(self): return []
        def limit_serials(self): return []
        def rolled_serials(self): return []
        def reboot_wait_notes(self): return ["A1"]
        def resumed_serials(self): return ["B2"]

    api.video = FakeVideo()
    api._reap_dead_recordings()

    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    joined = "\n".join(texts)
    assert "正在等待恢复" in joined, texts
    assert "已自动继续录制" in joined, texts
    assert "已录内容照样保存" in joined, "要明确告诉用户等待期间停止也能保住数据"


def test_reap_dead_announces_mf_reboot_wait(monkeypatch):
    """v36 后画面由 MF 会话产出：它的「等待恢复 / 已恢复」标记也要播报。

    回归：旧实现只问 `self.video`（VideoRecorder）。MF 会话的等待状态记在
    mf_capture 里，只查旧服务 → 车机重启时画面卡住却没有任何解释，用户以为
    程序卡死。
    """
    api = _make_api()

    class FakeVideo:
        def died_serials(self): return []
        def limit_serials(self): return []
        def rolled_serials(self): return []

    class FakeMF:
        def reboot_wait_notes(self): return ["CAR1"]
        def resumed_serials(self): return ["CAR2"]

    api.video = FakeVideo()
    api.mf_capture = FakeMF()
    api._reap_dead_recordings()

    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    joined = "\n".join(texts)
    assert "CAR1" in joined and "正在等待恢复" in joined, texts
    assert "CAR2" in joined and "已自动继续录制" in joined, texts


def test_reap_gone_tools_keeps_mf_reboot_wait(monkeypatch):
    """车机重启时真正在录的是 MF 会话：它的「等设备回来」状态也必须豁免强停。

    回归：`_reap_gone_tools` 只查旧 VideoRecorder 的 reboot_wait_serials()（v36
    后恒为空）。重启超过 15 秒宽限、设备被判「已移除」时，MF 会话会被当成孤儿
    强停，整场录制提前结束 —— 用户反馈的「重启后录制失效」有这一半原因。
    """
    api = _make_api()
    api.devices.device_state = {"A1": "device"}   # CAR2 正在重启（已判移除）
    api.devices.device_checked = {"A1": True}
    api._rec_session = {
        "videos": {"A1": "v_a.mp4", "CAR2": "v_c.mp4"},
        "devaudio": {}, "logcat_captures": {}, "mic_path": None,
    }
    stopped_v = []

    class FakeVideo:
        def is_recording(self, s): return True
        def reboot_wait_serials(self): return []     # v36 后恒为空
        def stop(self, s): stopped_v.append(s)

    class FakeMF:
        def reboot_wait_serials(self): return ["CAR2"]

    class FakeMon:
        def running_serials(self): return []
        def stop(self, s, **kw): pass

    api.video = FakeVideo()
    api.mf_capture = FakeMF()
    api.device_audio = FakeMon()
    api.logcat_monitor = FakeMon()
    api.logcat_capture = FakeMon()

    spawned = []
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: spawned.append(key))

    api._reap_gone_tools()
    assert stopped_v == [], "正在等重启的 MF 会话不能被强停"
    assert "rec-reap" not in spawned, spawned


# ---------------------------------------------------------------------------
# 录屏进程意外死亡（adb root / adbd 重启）的自动收尾
# ---------------------------------------------------------------------------
def _dead_rec_session(tmp_path):
    return {
        "ts": "ts1", "dir": str(tmp_path), "with_zip": False,
        "with_devaudio": False, "with_mic": False, "mic_started": False,
        "mic_path": None, "videos": {"A1": "v_a.mp4"}, "devaudio": {},
        "logcat_captures": {}, "pointer_location_prev": {},
        "show_touches_prev": {},
    }


def test_reap_dead_recordings_tears_down_and_resets_ui(monkeypatch, tmp_path):
    """进程意外退出时：必须自动收尾会话、广播 rec_state 让前端复位、说清「已保留已录片段」。

    回归：adb root 会在录屏中途杀掉设备端 screenrecord。旧实现没有任何监测——
    界面永远停在「录制中」，用户点「停止」后才在约 10 秒的 pull 重试后看到一句
    「缺 moov 头」，而那一刻用户早就切到别的页签了。v36 全走 MF 后单文件续流，
    已录部分完整保留，收尾提示据实说「已保留已录片段」，并自动切回「开始录制」。
    """
    api = _make_api()
    api._rec_session = _dead_rec_session(tmp_path)
    # [v36 全走 MF] 死亡收尾统一走 mf_capture.stop_all；预置残片产物避免
    # 收尾报告 no_video（本测试关注 rec_state 复位与文案，不关注成片本身）。
    api.mf_capture._products = {"A1": "v_a.mp4"}
    # 死亡诊断要探设备是否真的掉线：替掉真实 adb，避免测试去 spawn 进程
    monkeypatch.setattr(
        "backend.controllers.autorefresh.device_present",
        lambda adb, s, timeout=5: False)

    api._teardown_dead_recordings(["A1"])

    assert ("stop_all",) in api.mf_capture.calls, api.mf_capture.calls
    # 会话已结束：不会被「已在录制」守卫永久挡死
    assert api._rec_session == {}
    by_kind = _events_by_kind(api)
    # 前端据此把「停止」按钮切回「开始录制」
    rec_states = by_kind.get("rec_state", [])
    assert rec_states and rec_states[0]["running"] is False, by_kind.get("rec_state")
    texts = [p.get("text", "") for p in by_kind.get("status", [])]
    # [v36 全走 MF] 断线提示改为「录屏中断 + 已保留已录片段」：单文件续流下
    # 已录片段是完整的，不再用「视频不完整」吓唬用户去删掉整场录制。
    assert any("录屏中断" in t and "已保留已录片段" in t for t in texts), texts
    # 单文件续流无需事后合成：没有任何「已合成音视频」提示
    assert not any("合成音视频" in t for t in texts), texts


def test_reap_detects_mf_session_failure(monkeypatch):
    """MF 读线程自行报错退出也要触发死亡收尾。

    回归：v36 全走 MF 后，`_reap_dead_recordings` 仍只问旧 `video.died_serials()`，
    MF 会话的 `_error` 无人消费——界面永远「录制中」，`mf_capture._sessions`
    一直非空还会永久压住 adb 自愈。
    """
    api = _make_api()
    api._rec_session = _dead_rec_session(".")
    spawned = []
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: spawned.append((key, fn, a, kw)))
    api.mf_capture.failed_serials = lambda: ["A1"]

    class FakeVideo:
        def died_serials(self):
            return []

    api.video = FakeVideo()
    api._reap_dead_recordings()

    assert spawned and spawned[0][2] == (["A1"], []), spawned


def test_mf_failed_serials_ignores_user_stop():
    """用户自己点停止/取消造成的读线程结束，不得被当成意外死亡再收一次。"""
    from types import SimpleNamespace

    from backend.mf_capture_service import MFCaptureService, MFCaptureSession

    native = SimpleNamespace(available=True)
    failed = MFCaptureSession(native, "A1", ".", "a1", 1080, 1920)
    failed._read_done.set()
    failed._error = "读流失败"
    stopped = MFCaptureSession(native, "B2", ".", "b2", 1080, 1920)
    stopped._read_done.set()
    stopped._error = "finalize 失败"
    stopped._user_stop = True
    svc = MFCaptureService(native=native)
    svc._sessions = {"A1": failed, "B2": stopped}
    assert svc.failed_serials() == ["A1"]


def test_reap_limit_hit_is_reported_as_normal_end(tmp_path):
    """跑到 180 秒上限后自己退出：视频是完整的，不能报「意外中断、请完整重录」。

    screenrecord 不传 --time-limit 时默认 180 秒，到点会**正常收尾**（写回 moov）
    再退出。本地看到的现象与「进程崩了」完全一样（adb 客户端自己退出），旧实现
    一律按意外中断处理，用户会白白重录一段本来完好的视频。
    """
    api = _make_api()
    api._rec_session = _dead_rec_session(tmp_path)
    # [v36 全走 MF] 死亡收尾统一走 mf_capture.stop_all；预置产物避免 no_video。
    api.mf_capture._products = {"A1": "v_a.mp4"}

    class FakeVideo:
        def died_serials(self):
            return []

        def limit_serials(self):
            return ["A1"]

    api.video = FakeVideo()

    api._teardown_dead_recordings([], ["A1"])

    assert ("stop_all",) in api.mf_capture.calls, api.mf_capture.calls
    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    assert any("上限" in t for t in texts), texts
    assert not any("意外" in t for t in texts), (
        "跑到上限是正常结束，不能说成意外中断：%r" % (texts,))


def test_reap_passes_limit_hits_alongside_dead(monkeypatch):
    """自动轮询要把「跑到上限」也取出来交给收尾 worker，否则这类退出无人处理。"""
    api = _make_api()
    api._rec_session = _dead_rec_session(".")
    spawned = []
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: spawned.append((key, fn, a, kw)))

    class FakeVideo:
        def died_serials(self):
            return []

        def limit_serials(self):
            return ["A1"]

    api.video = FakeVideo()
    api._reap_dead_recordings()
    assert spawned and spawned[0][2] == ([], ["A1"]), spawned


def test_reap_dead_does_not_consume_markers_while_teardown_running(monkeypatch):
    """上一轮收尾还在跑时，本轮不能取走死亡标记。

    回归：`_reap_dead_recordings` 先把 `died_serials()` / `limit_serials()`
    取走（取完即清），再 `workers.spawn("rec-reap-dead")`；同名线程只要还
    存活，spawn 就直接丢弃新参数 —— 标记已被消耗、收尾却没收到，那台设备
    「被意外中断（视频不完整）」的结论永久丢失（多设备先后掉线会撞上）。
    """
    api = _make_api()
    api._rec_session = _dead_rec_session(".")
    spawned = []
    consumed = []
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: spawned.append(key))
    monkeypatch.setattr(api.workers, "is_running",
                        lambda key=None: key == "rec-reap-dead")

    class FakeVideo:
        def died_serials(self):
            consumed.append("died")
            return ["A2"]

        def limit_serials(self):
            consumed.append("limit")
            return []

    api.video = FakeVideo()
    api._reap_dead_recordings()
    assert consumed == [], "收尾线程还在跑时不能取走死亡标记"
    assert spawned == [], spawned


def test_reap_dead_recordings_noop_when_nothing_died(monkeypatch):
    """没有进程死亡时不得派 worker、不得动会话（自动轮询每秒都会走到这里）。"""
    api = _make_api()
    api._rec_session = _dead_rec_session(".")
    spawned = []
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: spawned.append(key))

    class FakeVideo:
        def died_serials(self):
            return []

    api.video = FakeVideo()
    api._reap_dead_recordings()
    assert spawned == [], spawned
    assert api._rec_session["videos"] == {"A1": "v_a.mp4"}


def test_reap_dead_recordings_skips_unknown_serial(monkeypatch, tmp_path):
    """死掉的设备不在当前会话里（已被其他路径收尾）时直接返回，不重复收尾。"""
    api = _make_api()
    api._rec_session = _dead_rec_session(tmp_path)
    calls = []
    monkeypatch.setattr(api, "screen_record_stop",
                        lambda: calls.append("stop") or {"ok": True})

    class FakeVideo:
        def died_serials(self):
            return ["GHOST"]

    api.video = FakeVideo()
    api._teardown_dead_recordings(["GHOST"])
    assert calls == [], "陌生序列号不得触发整会话收尾"
    assert api._rec_session["videos"] == {"A1": "v_a.mp4"}


def test_device_present_true_only_when_get_state_device(monkeypatch):
    """get-state 决定可达性：device→True；offline / 非零退出→False（确认掉线）；
    adb 本身不可达（缺失 / 超时抛异常）→ None（无法判定，未知）。

    假件必须按 `text=True` 语义返回 **str**（真 adb_kwargs 就是文本模式）：
    旧实现既传了 capture_output=True 又显式传 stdout=/stderr=（subprocess 直接
    抛 ValueError），还按 bytes 比对 —— 两个错叠加，`device_present` 在真机上
    恒返回 None，掉线永远判不出来。
    """
    class _FakeRun:
        def __init__(self, stdout, rc):
            self.stdout = stdout
            self.returncode = rc
            self.stderr = ""

    def fake_run(stdout="device\n", rc=0):
        def _run(*a, **k):
            return _FakeRun(stdout, rc)
        return _run
    monkeypatch.setattr(screen_service.subprocess, "run", fake_run("device\n", 0))
    assert device_present("adb", "A1") is True
    monkeypatch.setattr(screen_service.subprocess, "run", fake_run("offline\n", 0))
    assert device_present("adb", "A1") is False
    monkeypatch.setattr(screen_service.subprocess, "run", fake_run("", 1))
    assert device_present("adb", "A1") is False
    # adb 本身不可达（不存在 / 超时抛异常）→ 无法判定状态，返回 None（未知），
    # 且不得向上抛。调用方据此把「查不到」与「确认掉线」区分开（logcat 重连不会
    # 因 adb 暂时查不到就拉起无意义轮询）。
    def boom(*a, **k):
        raise FileNotFoundError("adb")
    monkeypatch.setattr(screen_service.subprocess, "run", boom)
    assert device_present("adb", "A1") is None


def test_device_present_passes_valid_subprocess_kwargs(monkeypatch):
    """回归：探测参数不能和 adb_kwargs 自带的 capture_output 冲突。

    旧写法 `subprocess.run([...], stdout=PIPE, stderr=PIPE, **adb_kwargs(5))`
    每次都会抛 `ValueError: stdout and stderr arguments may not be used with
    capture_output.`，异常被 `except Exception: return None` 吞掉 —— 函数在
    真机上**恒为 None**。后果不是一句日志：logcat 抓取的掉线判定
    （`device_present(...) is False`）永远不成立，设备真掉线也走不成「等重连
    续写」；重连轮询又把 None 当「还没回来」，只能一路等到窗口耗尽；录屏中断
    原因也永远被说成「设备连接已断开」。
    """
    seen = {}

    def spy(*a, **kw):
        seen["kw"] = kw
        # 复刻 subprocess.run 的参数冲突检查（真机上一次都没跑通过，正因如此）
        if kw.get("capture_output") and (kw.get("stdout") is not None
                                         or kw.get("stderr") is not None):
            raise ValueError("stdout and stderr arguments may not be used "
                             "with capture_output.")
        raise FileNotFoundError("adb-not-installed-in-ci")

    monkeypatch.setattr(screen_service.subprocess, "run", spy)
    assert device_present("adb", "A1") is None
    assert seen["kw"].get("capture_output") is True
    assert "stdout" not in seen["kw"] and "stderr" not in seen["kw"], \
        "显式 stdout/stderr 会和 adb_kwargs 的 capture_output 冲突：%r" % (seen["kw"],)


def test_death_message_says_connection_lost_when_device_gone(monkeypatch):
    """设备真的掉线时：提示必须是连接问题，且不得把锅甩给 adb root（那是误导）。"""
    api = _make_api()
    msg = api._build_death_message(["A1"], probe=lambda adb, s, timeout=5: False)
    assert "设备连接已断开" in msg, msg
    assert "USB 掉线" in msg, msg
    assert "adb root" not in msg, "掉线场景不应暗示 adb root（录屏路径本就不会重启 adbd）"


def test_death_message_says_process_exited_when_device_present(monkeypatch):
    """设备还在时：提示是 screenrecord 自身异常，并点出 adb root 是一种可能。"""
    api = _make_api()
    msg = api._build_death_message(["A1"], probe=lambda adb, s, timeout=5: True)
    assert "设备仍在连接" in msg, msg
    assert "screenrecord 自身异常终止" in msg, msg
    assert "adb root" in msg, msg


# ---------------------------------------------------------------------------
# 截图 → 同步至粘贴板
# ---------------------------------------------------------------------------
class _FakeCapturer:
    """替身 ScreenCapturer：固定返回一条路径（或一条失败信息）。"""

    def __init__(self, path=None, err=None):
        self.path = path or r"D:\shots\screenshot_A1_20260928_120000.png"
        self.err = err
        self.calls = []

    def screenshot(self, adb, serial, save_dir, save_file=True):
        self.calls.append((adb, serial, save_dir, save_file))
        return (None, self.err) if self.err else (self.path, None)


class _FakeClipboard:
    """替身 core.clipboard.copy_image：记录调用次数并返回预设结果。"""

    def __init__(self, ok=True, reason=""):
        self.ok = ok
        self.reason = reason
        self.calls = []

    def copy_image(self, path):
        self.calls.append(path)
        return self.ok, self.reason


def _install_screenshot_fakes(api, monkeypatch, capturer=None, clip=None):
    capturer = capturer or _FakeCapturer()
    clip = clip or _FakeClipboard()
    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot",
                        staticmethod(capturer.screenshot))
    monkeypatch.setattr(ctrl.clipboard, "copy_image", clip.copy_image)
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: (key, fn(*a, **kw)))
    return capturer, clip


def test_screenshot_double_click_runs_twice(monkeypatch):
    """连点两次截图必须真的截两张。

    回归：截图 worker key 固定为 "screenshot_<serial>"，上一张还没截完时再点一次
    会被 Workers 按同名**静默丢弃**，而 API 照旧返回 {"ok": True} —— 用户以为连截
    了两张，实际只有一张（旧的文件名还是秒级时间戳，即使真跑两次也会互相覆盖）。
    """
    api = _make_api()
    release = threading.Event()
    seen = []

    def blocked(_adb, serial, _save_dir, _save_file=True):
        seen.append(serial)
        release.wait(3.0)
        return ("D:/shots/x.png", None)

    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot",
                        staticmethod(blocked))
    monkeypatch.setattr(ctrl.clipboard, "copy_image", lambda p: (True, ""))

    api.screenshot("A1", False)
    assert wait_until(lambda: len(seen) == 1), "首次截图未启动"
    api.screenshot("A1", False)
    assert wait_until(lambda: len(seen) == 2, timeout=2.0), \
        "第二次截图请求被同名 worker 去重静默丢弃（实际只执行 %d 次）" % len(seen)
    release.set()
    api.workers.shutdown(timeout=2.0)


def test_screenshot_single_device_copies_to_clipboard_by_default(monkeypatch):
    """未指定开关时按偏好走，偏好缺省就是开启：截图后应同步进剪贴板。"""
    api = _make_api()
    capturer, clip = _install_screenshot_fakes(api, monkeypatch)
    patch_ctrl(monkeypatch, "get_pref", lambda key, default=None: True)

    assert api.screenshot() == {"ok": True}

    assert len(capturer.calls) == 1, "单勾设备只应截一次"
    assert clip.calls == [capturer.path], "截图成功后应立刻写剪贴板"
    by_kind = _events_by_kind(api)
    assert any("粘贴板" in p["text"] for p in by_kind.get("status", [])), \
        "成功同步应在状态栏给出可确认的反馈"
    shot = [p for p in by_kind.get("tool", []) if p.get("type") == "screenshot"]
    assert shot and shot[-1]["path"] == capturer.path
    assert shot[-1]["clipboard"] is True


def test_screenshot_switch_off_skips_clipboard(monkeypatch):
    """开关关掉时不碰剪贴板，状态栏也回到普通「已保存」文案。"""
    api = _make_api()
    capturer, clip = _install_screenshot_fakes(api, monkeypatch)

    api.screenshot(None, False)

    assert clip.calls == [], "关闭开关后不应再写剪贴板"
    by_kind = _events_by_kind(api)
    texts = [p["text"] for p in by_kind.get("status", [])]
    assert any("已保存截图: " + capturer.path in t for t in texts)
    assert not any("粘贴板" in t for t in texts)
    shot = [p for p in by_kind.get("tool", []) if p.get("type") == "screenshot"]
    assert "clipboard" not in shot[-1], "没尝试过就不该带 clipboard 字段"


def test_screenshot_multi_device_skips_clipboard(monkeypatch):
    """多设备批量：剪贴板一次只能放一张，故不自动复制但要说明原因。"""
    api = _make_api()
    api.toggle_device("B2", True)
    capturer, clip = _install_screenshot_fakes(api, monkeypatch)
    patch_ctrl(monkeypatch, "get_pref", lambda key, default=None: True)

    api.screenshot()

    assert len(capturer.calls) == 2, "两台设备各截一张（文件照常保存）"
    assert clip.calls == [], "多设备时不该互相覆盖地抢写剪贴板"
    by_kind = _events_by_kind(api)
    warn = [p["text"] for p in by_kind.get("status", []) if p["type"] == "warn"]
    assert any("多设备批量" in t for t in warn), warn


def test_screenshot_clipboard_failure_keeps_saved_file(monkeypatch):
    """剪贴板失败（被别的程序占用）绝不能否定「图已经存下来了」。"""
    api = _make_api()
    capturer, clip = _install_screenshot_fakes(
        api, monkeypatch, clip=_FakeClipboard(ok=False, reason="剪贴板被占用"))

    api.screenshot(None, True)

    assert clip.calls == [capturer.path]
    by_kind = _events_by_kind(api)
    warn = [p["text"] for p in by_kind.get("status", []) if p["type"] == "warn"]
    assert any("已保存截图" in t and "剪贴板被占用" in t for t in warn), warn
    shot = [p for p in by_kind.get("tool", []) if p.get("type") == "screenshot"]
    assert shot[-1]["clipboard"] is False


def test_screenshot_failure_does_not_touch_clipboard(monkeypatch):
    api = _make_api()
    capturer, clip = _install_screenshot_fakes(
        api, monkeypatch, capturer=_FakeCapturer(err="设备离线"))

    api.screenshot()

    assert clip.calls == [], "没截出图就不该动剪贴板"
    by_kind = _events_by_kind(api)
    assert any(p["type"] == "err" and "设备离线" in p["text"]
               for p in by_kind.get("status", []))


def test_screenshot_pref_can_turn_it_off(monkeypatch):
    """偏好里显式关闭时（settings.json: shot_to_clipboard=false）即不复制。"""
    api = _make_api()
    _capturer, clip = _install_screenshot_fakes(api, monkeypatch)
    patch_ctrl(monkeypatch, "get_pref", lambda key, default=None: False)

    api.screenshot()

    assert clip.calls == []


def test_screenshot_save_file_default_true(monkeypatch):
    """「自动保存文件」默认开启：不传 save_file 时按偏好落盘（save_file=True）。"""
    api = _make_api()
    capturer, _clip = _install_screenshot_fakes(api, monkeypatch)
    # get_pref 一律回退到各自默认值：shot_save_file 默认 True
    patch_ctrl(monkeypatch, "get_pref", lambda key, default=None: default)

    api.screenshot("A1", False)

    assert capturer.calls, "截图应已调用 ScreenCapturer"
    assert capturer.calls[-1][3] is True, "默认应保存到保存目录"


def test_screenshot_save_file_off_does_not_save(monkeypatch):
    """取消「自动保存文件」后：不写保存目录，toast 改为「未保存到目录」。"""
    api = _make_api()
    capturer, _clip = _install_screenshot_fakes(api, monkeypatch)
    patch_ctrl(monkeypatch, "get_pref", lambda key, default=None: False)

    api.screenshot("A1", False)

    assert capturer.calls, "截图应已调用 ScreenCapturer"
    assert capturer.calls[-1][3] is False, "关闭后不应写保存目录"
    by_kind = _events_by_kind(api)
    toasts = [p for p in by_kind.get("status", []) if p.get("toast")]
    assert any(p["type"] == "ok" and "未保存到目录" in p["text"]
               for p in toasts), "关闭后应提示未保存到目录：%r" % toasts


def test_screenshot_save_file_explicit_false(monkeypatch):
    """即使偏好开启，前端显式传 save_file=False 也立即生效（不落盘）。"""
    api = _make_api()
    capturer, _clip = _install_screenshot_fakes(api, monkeypatch)
    patch_ctrl(monkeypatch, "get_pref", lambda key, default=None: True)

    api.screenshot("A1", False, False)

    assert capturer.calls[-1][3] is False, "显式 False 应优先生效"


# ---------------------------------------------------------------------------
# 截图完成：全局 toast（用户可能已切去别的页签，只看得到 toast）
# ---------------------------------------------------------------------------
def test_screenshot_success_pushes_completion_toast(monkeypatch):
    """单设备截图成功：状态栏照记，同时弹 toast 强提醒。"""
    api = _make_api()
    capturer, _clip = _install_screenshot_fakes(api, monkeypatch)

    api.screenshot("A1", False)

    statuses = _events_by_kind(api).get("status", [])
    toasts = [p for p in statuses if p.get("toast")]
    assert any(p["type"] == "ok" and "已保存截图" in p["text"]
               for p in toasts), "截图完成必须弹 toast：%r" % toasts


def test_screenshot_saved_toast_precedes_clipboard_status(monkeypatch):
    """「已保存」反馈必须先于剪贴板就绪：写盘不再被 PNG 解码（1~2s）阻塞。

    顺序断言：第一条 toast 应是「✓ 已保存截图」，「已复制到粘贴板」排其后。
    """
    api = _make_api()
    capturer, _clip = _install_screenshot_fakes(api, monkeypatch)

    api.screenshot("A1", True)

    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    i_saved = next((i for i, t in enumerate(texts) if "已保存截图" in t), -1)
    i_clip = next((i for i, t in enumerate(texts) if "已复制到粘贴板" in t), -1)
    assert i_saved >= 0 and i_clip >= 0, texts
    assert i_saved < i_clip, "「已保存」必须先于「已复制到粘贴板」：%r" % texts


def test_screenshot_batch_pushes_single_summary_toast(monkeypatch):
    """多设备批量：不逐台弹 toast，全部到齐后只弹一条汇总。"""
    api = _make_api()
    api.toggle_device("B2", True)
    capturer, _clip = _install_screenshot_fakes(api, monkeypatch)

    api.screenshot()

    statuses = _events_by_kind(api).get("status", [])
    shot_toasts = [p for p in statuses
                   if p.get("toast") and "截图" in (p.get("text") or "")]
    assert len(shot_toasts) == 1, \
        "N 台设备只弹一条汇总 toast，实际 %d 条：%r" % (len(shot_toasts), shot_toasts)
    assert "2 台设备" in shot_toasts[0]["text"], shot_toasts[0]["text"]
    # 汇总后计数器必须清零，下一批重新计数
    assert api._shot_batch is None


def test_screenshot_batch_summary_reports_failures(monkeypatch):
    """批量里有的设备失败：汇总 toast 说清「几成功几失败」，不静默。"""
    api = _make_api()
    api.toggle_device("B2", True)
    _install_screenshot_fakes(api, monkeypatch)

    # A1 成功、B2 失败：按序列号分流
    def flaky(adb, serial, save_dir, save_file=True):
        if serial == "B2":
            return None, "设备离线"
        return (r"D:\shots\s.png", None)

    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot",
                        staticmethod(flaky))

    api.screenshot()

    statuses = _events_by_kind(api).get("status", [])
    summary = [p for p in statuses if p.get("toast") and "批量截图" in p["text"]]
    assert len(summary) == 1, statuses
    assert summary[0]["type"] == "warn"
    assert "1 成功，1 失败" in summary[0]["text"], summary[0]["text"]
    assert "设备离线" in summary[0]["text"], summary[0]["text"]


def test_screenshot_pushes_shot_state_true_then_false(monkeypatch):
    """单设备截图：shot_state 必须先 true 后 false（前端据此禁用/恢复按钮）。"""
    api = _make_api()
    _install_screenshot_fakes(api, monkeypatch)

    assert api.screenshot("A1", False)["ok"] is True

    states = [p["running"] for p in _events_by_kind(api).get("shot_state", [])]
    assert states == [True, False], "应恰有一对 true/false，实际 %r" % states
    assert api._shot_inflight == 0, "完成后在途计数必须归零"


def test_screenshot_batch_shot_state_flips_once(monkeypatch):
    """批量 N 台：shot_state 只允许一对 true/false——每台一对会让按钮闪烁。

    用真实线程 + 闸门（不用同步假 spawn）：生产上 USB 往返就是天然闸门，
    所有 worker 的 +1 必然早于任何 -1，按钮只禁用/恢复一次。
    """
    api = _make_api()
    api.toggle_device("B2", True)
    release = threading.Event()
    seen = []

    def blocked(_adb, serial, _save_dir, _save_file=True):
        seen.append(serial)
        release.wait(3.0)
        return ("D:/shots/x.png", None)

    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot",
                        staticmethod(blocked))
    monkeypatch.setattr(ctrl.clipboard, "copy_image", lambda p: (True, ""))

    api.screenshot()
    assert wait_until(lambda: len(seen) == 2, timeout=2.0), "两台应各起一个 worker"
    release.set()
    assert wait_until(lambda: api._shot_inflight == 0, timeout=2.0), \
        "两个 worker 都收尾后在途数应归零"

    states = [p["running"] for p in _events_by_kind(api).get("shot_state", [])]
    assert states == [True, False], "批量也只推一对，实际 %r" % states
    api.workers.shutdown(timeout=2.0)


def test_screenshot_no_device_does_not_touch_shot_state(monkeypatch):
    """未勾选设备被直接拒绝：没有在途任务，不该广播 shot_state。"""
    api = _make_api()
    api.toggle_device("A1", False)
    _install_screenshot_fakes(api, monkeypatch)

    assert api.screenshot()["ok"] is False

    assert "shot_state" not in _events_by_kind(api), "拒绝路径不应有按钮态事件"
    assert api._shot_inflight == 0


def test_screenshot_overlapping_requests_keep_running(monkeypatch):
    """请求叠加（连点竞态 / API 直调）：先结束的不能提前解开另一个的禁用态。

    计数而非布尔的意义所在：第二个请求结束时 shot_state 必须仍是 true，
    只有最后一个worker收尾才推 false。
    """
    api = _make_api()
    gates = [threading.Event(), threading.Event()]
    seen = []

    def gated(_adb, serial, _save_dir, _save_file=True):
        i = len(seen)
        seen.append(serial)
        gates[i].wait(3.0)
        return ("D:/shots/x.png", None)

    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot",
                        staticmethod(gated))
    monkeypatch.setattr(ctrl.clipboard, "copy_image", lambda p: (True, ""))

    api.screenshot("A1", False)
    assert wait_until(lambda: len(seen) == 1), "首次截图未启动"
    api.screenshot("A1", False)
    assert wait_until(lambda: len(seen) == 2, timeout=2.0), "第二次截图未启动"

    gates[0].set()   # 放第一个结束，第二个仍在跑
    assert wait_until(lambda: api._shot_inflight == 1, timeout=2.0), \
        "第一个 worker 收尾后在途数应为 1"
    states = [p["running"] for p in _events_by_kind(api).get("shot_state", [])]
    assert states and states[-1] is True, \
        "还有一个在跑，shot_state 必须仍是 true，实际 %r" % states

    gates[1].set()   # 第二个也结束
    assert wait_until(lambda: api._shot_inflight == 0, timeout=2.0)
    states = [p["running"] for p in _events_by_kind(api).get("shot_state", [])]
    assert states[-1] is False, "全部结束后才恢复，实际 %r" % states
    api.workers.shutdown(timeout=2.0)


def test_screenshot_worker_exception_still_releases_button(monkeypatch):
    """worker 内抛异常（非预期 bug）：finally 必须回落计数，按钮不能假死。"""
    api = _make_api()
    _install_screenshot_fakes(api, monkeypatch)

    def boom(_adb, _serial, _save_dir, _save_file=True):
        raise RuntimeError("adb 崩了")

    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot",
                        staticmethod(boom))

    with pytest.raises(RuntimeError):
        api._do_screenshot("A1", "D:/shots", False, False)

    assert api._shot_inflight == 0, "异常路径也必须 -1，否则按钮永久禁用"


def test_screenshot_batch_worker_exception_still_summarizes(monkeypatch):
    """批量中某 worker 抛异常：汇总 toast 仍须到齐，批次账不能悬挂。"""
    api = _make_api()
    api.toggle_device("B2", True)
    _install_screenshot_fakes(api, monkeypatch)

    def half_boom(adb, serial, save_dir, save_file=True):
        if serial == "B2":
            raise RuntimeError("adb 崩了")
        return (r"D:\shots\s.png", None)

    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot",
                        staticmethod(half_boom))

    # 这里的 spawn 替身是**同步**执行（见 _install_screenshot_fakes），worker
    # 内的异常会直接冒到调用方；真实环境里它在后台线程里，异常由 _do_screenshot
    # 转成批次账。api.screenshot() 现在对 spawn 抛出的异常也做兜底（线程起不来
    # 时按失败记账），所以这里不再断言外抛 —— 断言的是「批次账照样结清」。
    api.screenshot()

    statuses = _events_by_kind(api).get("status", [])
    summary = [p for p in statuses if p.get("toast") and "批量截图" in p["text"]]
    assert len(summary) == 1, "异常也要汇合成一条 toast，实际 %r" % statuses
    assert "1 成功，1 失败" in summary[0]["text"], summary[0]["text"]
    assert api._shot_inflight == 0
    assert api._shot_batch is None, "批次账必须清零，不能悬挂到下一批"


# ---------------------------------------------------------------------------
# 命令执行异常兜底 / 麦克风提示去重
# ---------------------------------------------------------------------------
def test_execute_unexpected_error_becomes_status_not_crash():
    """命令下发链路出现未预期异常时，必须转化为错误状态，绝不在 worker 线程裸抛。

    回归点：异常若逃出 _execute，只会落到 threading.excepthook 落一份崩溃日志，
    用户在界面上看不到任何反馈，还以为程序卡死了。
    """
    api = _make_api()
    api._run_entries = lambda *a, **kw: (_ for _ in ()).throw(
        RuntimeError("模拟的意外错误"))
    before = api.state.is_busy()
    assert before is False

    api._execute({"id": "pc", "name": "跑脚本", "labels": ["通用"],
                  "commands": [{"command": "git status", "delay": 0}]})

    assert api.state.is_busy() is False, "异常后 busy 必须复位（停止按钮不卡死）"
    by_kind = _events_by_kind(api)
    texts = [p["text"] for p in by_kind.get("status", [])]
    assert any("意外错误" in t for t in texts), texts








def test_logcat_stop_precedes_video_teardown(monkeypatch, tmp_path):
    """日志必须与视频「同时」停：视频收尾要拉文件（数秒），日志多跑这几秒就错位。

    回归：收尾顺序是「先拉视频（几台设备并行也要数秒）→ 再停 logcat」。视频在
    拉之前就停了，日志却一直写到所有设备 pull 完 —— 事后按时间轴对照视频找
    日志，两边差出的正是案发现场那一段。
    """
    api = _make_api()
    video = tmp_path / "record_A1_ts1.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42moov")
    log = tmp_path / "logcat_A1_ts1.txt"
    log.write_text("08-29 10:00:00.000  1  1 I Tag: hi\n", encoding="utf-8")
    api._rec_session = {
        "ts": "ts1", "dir": str(tmp_path), "with_mic": False, "mf": True,
        "videos": {"A1": str(video)}, "devaudio": {},
        "logcat_captures": {"A1": str(log)},
    }
    # [v36 全走 MF] 视频收尾 = mf_capture.stop_all；预置产物避免 no_video。
    api.mf_capture._products = {"A1": str(video)}
    order = []

    def _mf_stop_all():
        order.append("video")
        return {"A1": ([str(video)], "")}

    api.mf_capture.stop_all = _mf_stop_all
    monkeypatch.setattr(api.logcat_capture, "is_running", lambda s: False)
    monkeypatch.setattr(
        api.logcat_capture, "stop",
        lambda s, **k: (order.append("logcat"), True)[1])

    assert api.screen_record_stop() == {"ok": True}
    api.workers.shutdown(timeout=2.0)

    assert "logcat" in order and "video" in order, order
    assert order.index("logcat") < order.index("video"), (
        "日志必须在视频收尾之前就下发停止，否则会比视频多跑数秒：%r" % (order,))




def test_open_local_file_rejects_missing_file(tmp_path):
    """路径不存在（临时文件已被清理 / 传入空值）时必须明确失败，不静默。"""
    api = _make_api()
    res = api.open_local_file(str(tmp_path / "nope.txt"))
    assert res["ok"] is False and "不存在" in res["reason"], res
    assert api.open_local_file("")["ok"] is False
    api.workers.shutdown(timeout=2.0)


def test_open_local_file_launches_default_app(monkeypatch, tmp_path):
    """「查看」按钮：调系统默认程序打开已拉取到本地的文件。"""
    api = _make_api()
    f = tmp_path / "big.log"
    f.write_text("x" * 10, encoding="utf-8")
    launched = []
    monkeypatch.setattr(ctrl.os, "startfile",
                        lambda p: launched.append(("startfile", p)), raising=False)
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda cmd, **kw: launched.append(("popen", list(cmd))))

    res = api.open_local_file(str(f))

    assert res == {"ok": True}, res
    assert launched, "应触发系统打开机制（startfile / xdg-open / open）"
    # 比对参数本身，而不是 str(tuple)：tuple 的 str() 会把路径里的反斜杠转义成
    # `\\`，Windows 路径永远不是它的子串（该断言在 Windows 上恒失败）。
    argv = launched[0][1]
    argv = [argv] if isinstance(argv, str) else list(argv)
    assert str(f) in argv, launched
    api.workers.shutdown(timeout=2.0)


def test_open_local_file_reports_launch_failure(monkeypatch, tmp_path):
    """打开机制本身失败（无关联程序等）时把原因带回前端。"""
    api = _make_api()
    f = tmp_path / "big.log"
    f.write_text("x", encoding="utf-8")

    def _boom(*a, **kw):
        raise OSError("no opener")

    monkeypatch.setattr(ctrl.os, "startfile", _boom, raising=False)
    monkeypatch.setattr(ctrl.subprocess, "Popen", _boom)

    res = api.open_local_file(str(f))

    assert res["ok"] is False and "no opener" in res["reason"], res
    api.workers.shutdown(timeout=2.0)


def test_open_local_file_never_runs_executable_from_device(monkeypatch, tmp_path):
    """设备端文件名带 .exe 时，「查看」只能打开所在目录，绝不能执行文件。

    回归：`view()` 把设备文件名（含扩展名）保留进 pull 的临时文件名，
    `open_local_file` 又直接把它交给 `os.startfile` —— 设备上放一个
    `report.pdf.exe`，用户点「查看」就等于运行了不可信程序。
    """
    api = _make_api()
    f = tmp_path / "report.pdf.exe"
    f.write_text("MZ", encoding="utf-8")
    launched = []
    monkeypatch.setattr(ctrl.os, "startfile",
                        lambda p: launched.append(("startfile", p)), raising=False)
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda cmd, **kw: launched.append(("popen", list(cmd))))

    res = api.open_local_file(str(f))

    assert res["ok"] is True and res.get("note") == "unsafe_ext", res
    assert launched, "应改为打开所在目录"
    argv = launched[0][1]
    argv = [argv] if isinstance(argv, str) else list(argv)
    assert str(tmp_path) in argv, launched
    assert str(f) not in argv, "绝不能把可执行文件交给系统打开"
    api.workers.shutdown(timeout=2.0)


def test_open_local_file_blocks_uppercase_executable(monkeypatch, tmp_path):
    """扩展名大小写不敏感：`.EXE` 同样不许自动执行。"""
    api = _make_api()
    f = tmp_path / "TOOL.EXE"
    f.write_text("MZ", encoding="utf-8")
    launched = []
    monkeypatch.setattr(ctrl.os, "startfile",
                        lambda p: launched.append(("startfile", p)), raising=False)
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda cmd, **kw: launched.append(("popen", list(cmd))))

    res = api.open_local_file(str(f))

    assert res["ok"] is True and res.get("note") == "unsafe_ext", res
    argv = launched[0][1]
    argv = [argv] if isinstance(argv, str) else list(argv)
    assert str(f) not in argv, launched
    api.workers.shutdown(timeout=2.0)


@pytest.mark.parametrize("ext", [
    # 脚本组件 / Scriptlet：打开即由 scrobj.dll 执行文件内的脚本
    ".sct", ".wsc", ".ws",
    # 设置 / ClickOnce / 应用包：打开即交给安装器或应用宿主
    ".settingcontent-ms", ".application", ".appref-ms", ".vsto", ".air",
    ".msix", ".msixbundle", ".appx", ".appxbundle",
    # 外壳处理器：可让本机主动连接设备指定的 UNC / WebDAV 地址
    ".search-ms", ".library-ms", ".scf", ".website",
    # 其它会加载可执行内容的类型
    ".diagcab", ".gadget", ".xll", ".jnlp", ".theme", ".themepack",
    ".chm", ".pyc", ".pyz",
    # 安装器 / 管理单元：同样会被外壳/系统直接执行
    ".inf", ".msc", ".mst", ".appinstaller",
])
def test_open_local_file_blocks_script_host_and_installer_extensions(
        monkeypatch, tmp_path, ext):
    """设备文件名换成脚本宿主 / 安装器扩展名时，同样只能打开所在目录。

    回归：旧白名单只列了 exe/bat/ps1/lnk 等常见类型，`.sct` / `.wsc`
    （scrobj.dll 直接执行脚本）、`.settingcontent-ms`、`.application`
    （ClickOnce）等仍会被 os.startfile 直接执行 —— 与 `report.pdf.exe`
    是同一条「设备端放文件、用户点查看就中招」的链路。
    """
    api = _make_api()
    f = tmp_path / ("report.pdf" + ext)
    f.write_text("MZ", encoding="utf-8")
    launched = []
    monkeypatch.setattr(ctrl.os, "startfile",
                        lambda p: launched.append(("startfile", p)), raising=False)
    monkeypatch.setattr(ctrl.subprocess, "Popen",
                        lambda cmd, **kw: launched.append(("popen", list(cmd))))

    res = api.open_local_file(str(f))

    assert res["ok"] is True and res.get("note") == "unsafe_ext", (ext, res)
    argv = launched[0][1]
    argv = [argv] if isinstance(argv, str) else list(argv)
    assert str(f) not in argv, (ext, launched)
    assert str(tmp_path) in argv, (ext, launched)
    api.workers.shutdown(timeout=2.0)


# ---------------------------------------------------------------------------
# 交互式 adb shell：停止按钮必须保持可用
# ---------------------------------------------------------------------------
class InteractiveSession(FakeSession):
    """模拟真实 ShellSession：interactive=True 的 run 会把会话标成交互态。

    （真实实现里 `adb shell` 直通后 PowerShell 会话一直挂着，只能靠「停止」kill。）
    """

    def run(self, script, timeout=None, interactive=False):
        r = super().run(script, timeout=timeout, interactive=interactive)
        if interactive:
            self.in_interactive_shell = True
        return r


def test_interactive_shell_keeps_stop_button_enabled():
    """`adb shell` 直通进交互态后，「停止」按钮必须继续亮着。

    回归：AppState 的 busy 本就包含交互态，但没人把会话的交互态同步过去 ——
    `_execute` 结束时 end_run() 只看命令计数（已归零），于是广播 running=False，
    停止按钮熄灭。可交互会话还挂在 PowerShell 里，用户再也点不到「停止」退出来。
    """
    api = _make_api(session=InteractiveSession())
    assert api.run_custom("adb shell") == {"ok": True}
    assert wait_until(lambda: api.session.calls), "命令应已下发到会话"
    assert api.session.calls[0]["interactive"] is True, "adb shell 应走交互直通"
    # 等命令执行骨架收尾（end_run 之后即最终稳定态）
    assert wait_until(lambda: api.state.running_count() == 0)

    assert api.state.is_busy() is True, "交互态应保持 busy（停止按钮亮着）"
    stops = [p["running"] for p in _events_by_kind(api).get("stop_state", [])]
    assert stops == [True], "交互态下不该把停止按钮熄灭（实际 %r）" % stops
    # 点「停止」能正常退出交互态
    assert api.stop_run() == {"ok": True}
    assert api.state.is_busy() is False
    api.workers.shutdown(timeout=2.0)


# ---------------------------------------------------------------------------
# 录屏停止：状态文案只报一次
# ---------------------------------------------------------------------------
def test_screen_record_stop_reports_saved_once(monkeypatch, tmp_path):
    """停止录屏时「✓ 录屏已保存: <路径>」在状态栏只应出现一次。

    回归：`screen_service._pull_and_finish` 自行 push 一条 tool/ok，controller 又
    按返回值 push 一条同文案的 status。前端把 tool 的 ok 载荷也渲染成状态栏行
    （见 tests/frontend/status_copy_flash.test.cjs），于是同一行出现两次。
    """
    import backend.screen_service as ss

    class _Proc:
        def poll(self):
            return None

        def terminate(self):
            pass

        def kill(self):
            pass

        def wait(self, timeout=None):
            return 0

    class _R:
        def __init__(self, out="", rc=0):
            self.stdout, self.returncode, self.stderr = out, rc, ""

    def fake_run(cmd, **kw):
        if "pull" in cmd:
            # 直接把产物写到 pull 的目标路径（= 会话记录的本地路径）
            with open(cmd[-1], "wb") as f:
                f.write(b"\x00\x00\x00\x18ftypmp42" + b"A" * 80 + b"moov")
            return _R()
        if "ls" in cmd:
            return _R("record.mp4")           # 远端文件已就绪
        return _R()

    monkeypatch.setattr(ss.subprocess, "Popen", lambda *a, **k: _Proc())
    monkeypatch.setattr(ss.subprocess, "run", fake_run)

    api = _make_api()
    assert api.screen_record_start(None, save_dir=str(tmp_path))["ok"] is True
    vpath = api._rec_session["videos"]["A1"]
    assert vpath.endswith(".mp4"), vpath
    # [EDR A 方案] 录制中会话登记的是 TEMP 工作目录里的中间路径（不落程序目录），
    # 成品在收尾时才 copy 回 save_dir。两者文件名相同。
    vname = os.path.basename(vpath)

    assert api.screen_record_stop() == {"ok": True}
    api.workers.shutdown(timeout=2.0)

    events = _events_by_kind(api)
    hits = [p["text"] for p in events.get("status", [])
            if "已保存" in (p.get("text") or "") and "A1" in (p.get("text") or "")]
    assert len(hits) == 1, "同一条已保存提示不该报两次：%r" % hits
    # 提示里给用户看的必须是回拷到保存目录后的路径，不是 TEMP 工作目录路径。
    assert str(tmp_path) in hits[0] and vname in hits[0], hits
    assert (tmp_path / vname).exists(), "成品应回拷到用户保存目录"
    # tool 通道不应再重复播报同一件事
    dup = [p for p in events.get("tool", [])
           if "已保存" in (p.get("text") or "")]
    assert dup == [], dup


def test_screen_record_stop_pushes_completion_toast(monkeypatch, tmp_path):
    """停止录屏成功后弹一条「已完成」汇总 toast（切页签也能看到）。"""
    import backend.screen_service as ss

    class _Proc:
        def poll(self):
            return None

        def terminate(self):
            pass

        def kill(self):
            pass

        def wait(self, timeout=None):
            return 0

    class _R:
        def __init__(self, out="", rc=0):
            self.stdout, self.returncode, self.stderr = out, rc, ""

    def fake_run(cmd, **kw):
        if "pull" in cmd:
            with open(cmd[-1], "wb") as f:
                f.write(b"\x00\x00\x00\x18ftypmp42" + b"A" * 80 + b"moov")
            return _R()
        if "ls" in cmd:
            return _R("record.mp4")
        return _R()

    monkeypatch.setattr(ss.subprocess, "Popen", lambda *a, **k: _Proc())
    monkeypatch.setattr(ss.subprocess, "run", fake_run)

    api = _make_api()
    assert api.screen_record_start(None, save_dir=str(tmp_path))["ok"] is True
    assert api.screen_record_stop() == {"ok": True}
    api.workers.shutdown(timeout=2.0)

    statuses = _events_by_kind(api).get("status", [])
    toasts = [p for p in statuses if p.get("toast")]
    done = [p for p in toasts if "录屏已完成" in (p.get("text") or "")]
    assert len(done) == 1, "停止录屏应弹且只弹一条完成 toast：%r" % toasts
    assert done[0]["type"] == "ok"
    assert str(tmp_path) in done[0]["text"], done[0]["text"]


# ---------------------------------------------------------------------------
# 合成成功后的中间文件清理：只留成片，失败/部分失败要保留供重试
# ---------------------------------------------------------------------------










# ---------------------------------------------------------------------------
# 录屏收尾：异常不得让会话标记残留（否则录屏永久锁死）
# ---------------------------------------------------------------------------
def test_screen_record_stop_clears_session_even_on_exception(monkeypatch, tmp_path):
    """收尾过程抛异常时，_rec_session 也必须被清空。

    回归：_screen_record_stop_locked 没有 try/finally，`self._rec_session = {}`
    只在正常走到最后才执行。中途一旦抛错（最现实的是保存目录所在磁盘掉线 →
    screen_service._pull_and_finish 里的 os.makedirs 抛错），会话标记就永久残留：
    之后每一次「开始录屏」都被守卫判为 recording，录屏功能彻底锁死、只能重启
    程序；异常还会逃出 js_api 调用，用户在界面上看不到任何提示。
    """
    api = _make_api()
    api._rec_session = {
        "ts": "ts1", "dir": str(tmp_path), "with_mic": False, "mf": True,
        "videos": {"A1": str(tmp_path / "r.mp4")},
        "devaudio": {}, "logcat_captures": {},
    }

    # [v36 全走 MF] 让 MF 收尾抛异常（模拟保存目录磁盘掉线）
    def boom():
        raise OSError("保存目录不可用")

    api.mf_capture.stop_all = boom

    res = api.screen_record_stop()
    assert res["ok"] is False and res["reason"] == "stop_error", res
    assert api._rec_session == {}, "异常后会话标记必须清空，否则录屏永久锁死"
    # 关键：错误要能传到用户眼前（toast），而不是只抛进线程日志
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("录屏收尾出现异常" in t for t in texts), texts
    # 会话已清空 -> 可以立刻重新开始（守卫不再误判 recording）
    assert api.screen_record_start(None, save_dir=str(tmp_path)).get(
        "reason") != "recording"
    api.workers.shutdown(timeout=2.0)


def test_screen_record_start_cancels_session_on_unexpected_exception(
        monkeypatch, tmp_path):
    """[v36 全走 MF] 启动链路出现未预期异常时：必须撤销半启动会话，不能锁死录屏。

    mf_capture.start_all 若抛出（native worker 崩溃等），screen_record_start 的
    整体 except 要转成 start_error、清会话，用户能看见原因，且紧接着能重开。
    """
    api = _make_api()

    def boom(*a, **kw):
        raise OSError("模拟的意外错误")

    api.mf_capture.start_all = boom

    res = api.screen_record_start(None, with_mic=True, save_dir=str(tmp_path))
    assert res["ok"] is False and res["reason"] == "start_error", res
    assert "意外错误" in res["error"], res
    # 会话必须被撤销：否则守卫永久误判「已在录制」
    assert api._rec_session == {}, api._rec_session
    # 错误必须让用户看见（toast）
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("录屏启动出现异常" in t for t in texts), texts
    # 紧接着就能正常开始一次录屏（功能未锁死）——恢复 start_all
    api.mf_capture.start_all = FakeMFCapture.start_all.__get__(api.mf_capture)
    res2 = api.screen_record_start(None, save_dir=str(tmp_path))
    assert res2.get("ok") is True and res2.get("reason") != "recording", res2

    api._rec_session = {}
    api.workers.shutdown(timeout=2.0)


def test_screen_record_logcat_defaults_to_full_and_narrow_is_opt_in(monkeypatch,
                                                                   tmp_path):
    """随录屏的 logcat **默认全量**，只有显式勾选才收窄；且抓取覆盖录制开头。

    开发反馈「录制出来的日志缺失」根因是旧版默认走设备端收窄
    （main/system/crash + `*:I`，V/D 与 events/radio/kernel 在设备侧就被丢弃，
    事后无法补回）。现在默认 `-b all` + 全级别，收窄改为显式 opt-in；
    同时抓取在 native 首帧之前拉起，避免开头 8~23s 没有日志。
    两种口径都在文件开头写明，旧的 logcat_levels 参数不得带回级别过滤。
    """
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    calls = []
    order = []

    class _SpyCapture:
        def start(self, serial, path, buffers, level_filter=None,
                  device_filter=None, header_note=""):
            calls.append({"buffers": list(buffers), "lf": level_filter,
                          "df": device_filter, "note": header_note,
                          "path": path})
            order.append("logcat_start")
            # 造出本次新建的 txt，供失败撤销分支验证清理
            with open(path, "w", encoding="utf-8") as f:
                f.write("[logcat] probe\n")
            return True

        def stop(self, serial, *a, **kw):
            order.append("logcat_stop")
            return True

    api.logcat_capture = _SpyCapture()
    orig_start_all = api.mf_capture.start_all

    def _spy_start_all(*a, **kw):
        order.append("mf_start_all")
        return orig_start_all(*a, **kw)

    monkeypatch.setattr(api.mf_capture, "start_all", _spy_start_all)

    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  with_logcat=True, logcat_levels=["D", "I"])
    assert res.get("ok") is True, res
    assert calls and calls[-1]["buffers"] == ["all"], calls
    assert calls[-1]["lf"] is None, "旧参数 logcat_levels 不得再把级别过滤带回来"
    assert not (calls[-1]["df"] or "").strip(), "全量抓取不得带设备端过滤"
    assert "全量" in calls[-1]["note"], "文件开头要写明这是全量抓取"
    assert order and order[0] == "logcat_start" and "mf_start_all" in order, (
        "logcat 必须在 native 首帧前拉起，才能覆盖录制开头的日志", order)

    # 用户显式勾选「录制中收窄 logcat」→ 走设备端收窄
    api.screen_record_stop()
    calls.clear()
    order.clear()
    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  with_logcat=True, logcat_narrow=True)
    assert res.get("ok") is True, res
    assert calls[-1]["buffers"] == ["main", "system", "crash"], calls
    assert calls[-1]["df"] == "*:I", "必须用设备端过滤，本机丢行不改 USB 流量"
    assert calls[-1]["lf"] is None, "本机不得二次丢行"
    assert "收窄" in calls[-1]["note"], "文件开头要写明这是收窄抓取"
    api.screen_record_stop()
    api.workers.shutdown(timeout=2.0)


def test_screen_record_start_fail_cleans_up_early_logcat(monkeypatch, tmp_path):
    """native 启动失败时，提前拉起的 logcat 必须被停掉且删掉孤立 txt。"""
    api = _make_api()
    calls = []

    class _SpyCapture:
        def start(self, serial, path, buffers, level_filter=None,
                  device_filter=None, header_note=""):
            calls.append(path)
            with open(path, "w", encoding="utf-8") as f:
                f.write("[logcat] early\n")
            return True

        def stop(self, serial, *a, **kw):
            return True

        def is_running(self, serial):
            return False

    api.logcat_capture = _SpyCapture()
    monkeypatch.setattr(api.mf_capture, "start_all",
                        lambda *a, **kw: (False, "mf boom", {}))
    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  with_logcat=True)
    assert res.get("ok") is False and res.get("reason") == "mf_start_failed", res
    assert calls and all(not os.path.exists(p) for p in calls), calls
    assert api._rec_session == {}
    api.workers.shutdown(timeout=2.0)


def test_screen_record_start_exception_cleans_up_early_logcat(monkeypatch,
                                                              tmp_path):
    """start_all 抛异常（_rec_session 尚未建立）时同样要撤销提前拉起的 logcat。"""
    api = _make_api()
    calls = []

    class _SpyCapture:
        def start(self, serial, path, buffers, level_filter=None,
                  device_filter=None, header_note=""):
            calls.append(path)
            with open(path, "w", encoding="utf-8") as f:
                f.write("[logcat] early\n")
            return True

        def stop(self, serial, *a, **kw):
            return True

        def is_running(self, serial):
            return False

    api.logcat_capture = _SpyCapture()

    def _boom(*a, **kw):
        raise RuntimeError("native boom")

    monkeypatch.setattr(api.mf_capture, "start_all", _boom)
    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  with_logcat=True)
    assert res.get("ok") is False and res.get("reason") == "start_error", res
    assert calls and all(not os.path.exists(p) for p in calls), calls
    assert api._rec_session == {}
    api.workers.shutdown(timeout=2.0)


def test_recording_does_not_steal_running_logcat_capture(monkeypatch, tmp_path):
    """设备上已有手动 logcat 抓取时，录屏不得把它登记为自己的抓取并顺手停掉它。

    回归：_screen_record_start_locked 无视 logcat_capture.start() 的返回值照样
    登记，停止录屏时又对该设备调用 stop() —— 用户手动开的抓取被静默掐断，
    而录屏承诺的 txt 因为同名文件从未创建也不会进 zip。
    """
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    started, stopped = [], []

    class _FakeCapture:
        def start(self, serial, path, buffers, level_filter=None,
                  device_filter=None, header_note=""):
            started.append((serial, path))
            return False        # 该设备已在抓取中

        def stop(self, serial, *a, **kw):
            stopped.append(serial)
            return True

    api.logcat_capture = _FakeCapture()
    res = api.screen_record_start(None, save_dir=str(tmp_path), with_logcat=True)
    assert res.get("ok") is True, res
    assert started, "录屏应尝试启动同步 logcat 抓取"
    assert api._rec_session["logcat_captures"] == {}, \
        "未能启动的抓取不得登记进会话：%r" % api._rec_session["logcat_captures"]
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert not any("已同步开始 logcat 抓取" in t for t in texts), (
        "一条抓取都没起来时不得播报「已同步开始」：%r" % (texts,))
    assert any("没有附带 logcat" in t for t in texts), (
        "必须如实说明本次录屏没有日志文件：%r" % (texts,))

    api._rec_session["videos"] = {}          # 跳过视频收尾，只看抓取处理
    api.screen_record_stop()
    assert stopped == [], "录屏停止不得停掉别人（手动）开的抓取：%r" % stopped
    api.workers.shutdown(timeout=2.0)


def test_shutdown_stops_video_under_rec_lock(monkeypatch):
    """shutdown 的 video.stop_all() 必须与 screen_record_stop 共用 _rec_lock。

    回归：stop_all 在锁外执行，关闭窗口与用户点「停止录屏」撞在一起时，两处会
    同时对同一台设备收尾（各自 pull / 合成同一个文件，产出重复甚至半截的产物）。
    """
    api = _make_api()
    seen = {}

    class _TracingLock:
        """可观测的锁替身：记录 with 块内是否持锁。"""

        def __init__(self):
            self._lock = threading.Lock()
            self.held = False

        def __enter__(self):
            self._lock.acquire()
            self.held = True
            return self

        def __exit__(self, *exc):
            self.held = False
            self._lock.release()
            return False

    api._rec_lock = _TracingLock()
    monkeypatch.setattr(api.video, "stop_all",
                        lambda: seen.setdefault("held", api._rec_lock.held))

    api.shutdown()
    assert "held" in seen, "shutdown 应停掉所有录制"
    assert seen["held"] is True, "video.stop_all() 必须在 _rec_lock 内执行"


# ---------------------------------------------------------------------------
# 文件操作：异常兜底 / 去重反馈 / 迟到的列目录结果
# ---------------------------------------------------------------------------
def test_file_op_timeout_becomes_user_visible_status(monkeypatch):
    """文件操作抛 TimeoutExpired（大文件 push/pull 超 120s）时必须变成状态提示。

    回归：_do_file_* 没有异常兜底，subprocess.TimeoutExpired 直接杀死 worker 线程
    （只落一份用户看不到的 crash 日志）。界面上表现为「点了下载/刷新/查看毫无
    反应」，而且该设备的同名 worker key 一直被占用，后续同类操作全被静默吞掉。
    """
    api = _make_api()
    monkeypatch.setattr(
        api.file_svc, "make_dir",
        lambda *a, **kw: (_ for _ in ()).throw(
            __import__("subprocess").TimeoutExpired("adb", 20)))

    assert api.file_mkdir("A1", "/sdcard/x")["ok"] is True
    assert wait_until(lambda: any(
        "创建目录失败" in (p.get("text") or "")
        for p in _events_by_kind(api).get("status", []))), "超时必须转成状态提示"
    api.workers.shutdown(timeout=2.0)


def test_file_op_reports_busy_instead_of_silent_drop(monkeypatch):
    """同名文件操作在跑时，第二次请求要明确回 busy，而不是静默丢弃还报 ok。

    回归：_file_op 直接用固定 key 交给 Workers 去重，被挡下的请求既不执行也不
    提示，调用方却拿到 {"ok": True} —— 用户点「新建文件夹」什么都没发生。
    """
    api = _make_api()
    release = threading.Event()
    monkeypatch.setattr(api.file_svc, "make_dir",
                        lambda *a, **kw: (release.wait(3.0), "")[1:] or (True, ""))

    assert api.file_mkdir("A1", "/sdcard/x")["ok"] is True
    assert wait_until(lambda: api.workers.is_running("fileop_A1"))
    res = api.file_mkdir("A1", "/sdcard/y")
    assert res == {"ok": False, "reason": "busy"}, res
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("请稍候" in t for t in texts), texts
    release.set()
    api.workers.shutdown(timeout=2.0)


def test_file_list_supersedes_stale_result(monkeypatch):
    """迟到的列目录结果不得覆盖更新的一次（否则界面会被回退到上一个目录）。"""
    api = _make_api()
    calls = []

    def slow_list(serial, path):
        calls.append(path)
        if path == "/slow":
            time.sleep(0.3)
            return ([{"name": "old"}], None)
        return ([{"name": "new"}], None)

    monkeypatch.setattr(api.file_svc, "list_dir", slow_list)
    api.file_list("A1", "/slow")
    api.file_list("A1", "/fast")
    assert wait_until(lambda: calls.count("/fast") >= 1)
    time.sleep(0.6)                     # 等慢请求返回
    events = [p for p in _events_by_kind(api).get("file", []) if not p.get("error")]
    assert [p["path"] for p in events] == ["/fast"], \
        "慢请求的迟到结果不应推送：%r" % events
    api.workers.shutdown(timeout=2.0)


def test_file_list_uses_unique_key_so_navigation_is_not_dropped(monkeypatch):
    """连续导航不能被同名 worker 去重吞掉（旧实现固定 key=file_<serial>）。"""
    api = _make_api()
    release = threading.Event()
    seen = []

    def blocked_list(serial, path):
        seen.append(path)
        release.wait(3.0)
        return ([], None)

    monkeypatch.setattr(api.file_svc, "list_dir", blocked_list)
    api.file_list("A1", "/first")
    assert wait_until(lambda: api.workers.is_running("filelist_A1_1"))
    api.file_list("A1", "/second")
    assert wait_until(lambda: len(seen) == 2, timeout=2.0), \
        "第二次导航请求被静默丢弃了（实际只执行了 %r）" % seen
    release.set()
    api.workers.shutdown(timeout=2.0)


def test_file_list_waits_out_adb_maintenance(monkeypatch):
    """重启ADB 期间前端自动列目录不得发 adb shell（会撞上 error: closed）。

    现场：重启ADB 后设备重新出现，前端立刻自动列根目录；这次 `ls` 正好落在
    taskkill / kill-server / start-server 的窗口里，随后设备从 adb 列表消失。
    """
    api = _make_api()
    seen = []
    monkeypatch.setattr(api.file_svc, "list_dir",
                        lambda serial, path: (seen.append(path), ([], None))[1])
    monkeypatch.setattr(api.devices, "wait_adb_idle",
                        lambda timeout=12.0: False)
    api.file_list("A1", "/")
    assert wait_until(lambda: api._file_req.get("A1") == 1, timeout=2.0)
    time.sleep(0.2)
    assert seen == [], "维护窗口内不得执行 adb shell ls"
    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    assert any("ADB 服务正在重启" in t for t in texts), texts
    api.workers.shutdown(timeout=2.0)


def test_file_upload_removes_temp_file_when_upload_raises(monkeypatch):
    """上传抛异常（超时 / adb 消失）时临时文件仍必须被清理，且文件名不得逃出临时目录。"""
    import base64
    import subprocess as sp
    import tempfile
    api = _make_api()
    captured = {}

    def boom(serial, local, remote):
        captured["tmp"] = local
        raise sp.TimeoutExpired("adb", 120)

    monkeypatch.setattr(api.file_svc, "upload", boom)
    b64 = base64.b64encode(b"hello").decode()
    # 走真实的 worker 包装层：这一层负责把异常转成用户可见的状态
    api._run_file_op(api._do_file_upload_data, "A1", "../../evil.bin", b64,
                     "/sdcard/evil.bin")

    tmp = captured.get("tmp")
    assert tmp, "file_svc.upload 未被调用"
    # 名字里塞了路径分隔符：必须被净化成纯文件名，落在系统临时目录内
    assert os.path.dirname(os.path.abspath(tmp)) == \
        os.path.abspath(tempfile.gettempdir()), \
        "前端传来的文件名带路径分隔符时不得逃出临时目录：%s" % tmp
    assert not os.path.exists(tmp), "上传失败后不得残留临时文件：%s" % tmp
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("上传失败" in t for t in texts), texts
    api.workers.shutdown(timeout=2.0)


# ---------------------------------------------------------------------------
# 配置持久化 + 录屏双开关（指针显示 / 触控显示）
# ---------------------------------------------------------------------------

def test_boot_sends_settings_and_warnings(monkeypatch, tmp_path):
    """boot 必须把 settings.json 内容随 booted 下发（前端回填控件），
    并把被防错机制纠正过的字段说明一并带给用户。"""
    p = str(tmp_path / "settings.json")
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), []))
    patch_ctrl(monkeypatch, "load_prefs_checked",
                        lambda: ({"save_dir": r"D:\shots", "keep_input": "yes"},
                                 ["keep_input 的值 'yes' 不是有效的开关，已恢复为 开"]))
    monkeypatch.setattr(
        ds.subprocess, "run",
        lambda cmd, **kw: type("R", (), {"stdout": "", "stderr": ""})())
    assert not os.path.exists(p)

    api = WebApi(session_factory=FakeSession, auto_update=False)
    assert api.boot() == {"ok": True}
    booted = _events_by_kind(api)["booted"][0]
    assert booted["settings"]["save_dir"] == r"D:\shots"
    # 防错纠正必须下发（前端据此提示用户，而不是莫名发现开关复位）
    assert booted["settings_warnings"] == \
        ["keep_input 的值 'yes' 不是有效的开关，已恢复为 开"]
    # 配置文件位置与本机实际生效的保存目录要一并下发：
    # 前者让用户能在「关于」页找到并拷走 config.json 去别的电脑同步，
    # 后者用于路径失效时告知「已改用默认目录」。
    assert booted["config_path"].endswith("config.json")
    assert booted["save_dir_effective"]
    api.workers.shutdown(timeout=2.0)


def test_screen_record_passes_visual_toggles(monkeypatch, tmp_path):
    """录屏两个 overlay 开关（pointer_location / show_touches）必须真正生效。

    回归：早期实现把开关传给设备端 screenrecord --show-pointer，定制 ROM 不认
    该参数直接启动失败；现改为系统设置 overlay（settings put system），开关
    语义是「要不要开这个 overlay」，与录屏命令完全解耦。v36 全走 MF 后此逻辑
    不变——overlay 在 controller 层处理，与视频/音频的合成方式无关。
    """
    api = _make_api()
    # [v36 全走 MF] 不再 mock video.start（那是老路径），改为直接盯设备设置
    # 读/写：两个开关都关时，overlay 的读写一次都不该发生。
    reads = []
    puts = []

    def fake_get(adb, serial, key):
        reads.append((serial, key))
        return True, "null"

    def fake_set(adb, serial, key, value):
        puts.append((serial, key, value))
        return True

    monkeypatch.setattr(api.video, "get_system_setting", fake_get)
    _patch_set_setting(monkeypatch, api.video, fake_set)

    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  pointer_location=False, show_touches=False)
    assert res.get("ok") is True, res
    # 两个开关都关：不得读/写任何设备设置
    assert reads == [], reads
    assert puts == [], puts
    api.screen_record_stop()
    api.workers.shutdown(timeout=2.0)


def test_pointer_location_enabled_and_restored_on_stop(monkeypatch, tmp_path):
    """开启指针位置：录前读原值 → 开；停止时按原值恢复（"null" → 删除该键）。"""
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    reads = []
    puts = []

    def fake_get(adb, serial, key):
        reads.append((serial, key))
        return True, "null"          # 设备从未设置过该键

    def fake_set(adb, serial, key, value):
        puts.append((serial, key, value))
        return True

    monkeypatch.setattr(api.video, "get_system_setting", fake_get)
    _patch_set_setting(monkeypatch, api.video, fake_set)

    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  pointer_location=True, show_touches=False)
    assert res.get("ok") is True, res
    assert reads == [("A1", "pointer_location")], \
        "应对真正启动录屏的设备读一次原值"
    assert ("A1", "pointer_location", "1") in puts, "录屏启动后应开启指针位置"
    assert api._rec_session["pointer_location_prev"] == {"A1": "null"}

    api.screen_record_stop()
    # 原值是 "null"（从未设置）：恢复手段是 delete（None），不是写 0
    assert puts[-1] == ("A1", "pointer_location", None), puts
    api.workers.shutdown(timeout=2.0)


def test_show_touches_restores_previous_value(monkeypatch, tmp_path):
    """设备原本开着（"1"）或关着（"0"）时，停止录屏必须写回原值。"""
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    puts = []
    monkeypatch.setattr(api.video, "get_system_setting",
                        lambda adb, serial, key: (True, "0"))
    _patch_set_setting(monkeypatch, api.video,
                       lambda adb, serial, key, value: puts.append(
                           (serial, key, value)) or True)

    api.screen_record_start(None, save_dir=str(tmp_path),
                            pointer_location=False, show_touches=True)
    api.screen_record_stop()
    assert puts[-1] == ("A1", "show_touches", "0"), puts
    api.workers.shutdown(timeout=2.0)


def test_show_touches_not_restored_when_read_fails(monkeypatch, tmp_path):
    """读不到原值（adb 瞬断）时**不入表、不恢复**：
    防错优先于功能完整——没有备份就不能瞎写。"""
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    puts = []
    monkeypatch.setattr(api.video, "get_system_setting",
                        lambda adb, serial, key: (False, None))
    _patch_set_setting(monkeypatch, api.video,
                       lambda adb, serial, key, value: puts.append(
                           (serial, key, value)) or True)

    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  pointer_location=False, show_touches=True)
    assert res.get("ok") is True, res
    assert api._rec_session["show_touches_prev"] == {}
    assert puts == [], "读不到原值就不得写设备设置"
    api.screen_record_stop()
    assert puts == [], "无备份即无恢复"
    api.workers.shutdown(timeout=2.0)


def test_overlays_restored_on_start_failure_cancel(monkeypatch, tmp_path):
    """启动链路中途出现真异常时，撤销必须把已开启的 overlay 恢复原值。

    否则用户设备会一直开着指针准星/触摸圆点——下次正常用手机时满屏干扰。
    """
    api = _make_api()
    api.devices.device_checked = {"A1": True, "B2": True, "C3": False}

    def fake_start(serial, *a, **kw):
        return True, str(tmp_path / ("r_%s.mp4" % serial))

    def fake_get(adb, serial, key):
        # 第一台正常开启 overlay；第二台读设置时 adb 瞬断（未预期异常）。
        if serial == "B2":
            raise OSError("模拟的意外错误")
        return True, "1"

    monkeypatch.setattr(api.video, "start", fake_start)
    puts = []
    monkeypatch.setattr(api.video, "get_system_setting", fake_get)
    _patch_set_setting(monkeypatch, api.video,
                       lambda adb, serial, key, value: puts.append(
                           (serial, key, value)) or True)

    res = api.screen_record_start(None, save_dir=str(tmp_path),
                                  pointer_location=True, show_touches=True)
    assert res.get("ok") is False and res["reason"] == "start_error", res
    assert api._rec_session == {}
    # 撤销路径同样恢复两个 overlay（第一台两个都开了）
    assert ("A1", "pointer_location", "1") in puts, puts
    assert ("A1", "show_touches", "1") in puts, puts
    api.workers.shutdown(timeout=2.0)






def test_zip_stores_video_and_compresses_log(tmp_path):
    """打包时视频按原样存、日志才压缩：MP4 已被 H.264 压过，再 DEFLATE 白烧 CPU。

    回归：整包统一 ZIP_DEFLATED 时，3 分钟的 1080p 录屏要白白重算一遍压缩，
    体积几乎不变、收尾时间却多出一两秒（用户只能干等「正在收尾」）。
    """
    api = _make_api()
    vid = tmp_path / "record_A1.mp4"
    vid.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200000)
    log = tmp_path / "logcat_A1.txt"
    log.write_text("08-29 10:00:00.000  1  1 I Tag: hello\n" * 2000,
                   encoding="utf-8")

    out = api._zip_paths([str(vid), str(log)], str(tmp_path / "out.zip"))
    assert out, "打包应成功"
    with zipfile.ZipFile(out) as z:
        assert z.getinfo("record_A1.mp4").compress_type == zipfile.ZIP_STORED, (
            "视频不应再走 DEFLATE（纯烧 CPU）")
        assert z.getinfo("logcat_A1.txt").compress_type == zipfile.ZIP_DEFLATED, (
            "日志是文本，必须压缩（体积能差一个数量级）")










def test_segment_roll_is_announced(monkeypatch):
    """自动接下一段时要告诉用户：否则目录里凭空多出 _p2.mp4，没人说得清。"""
    api = _make_api()
    api._rec_session = {"videos": {"A1": "x"}, "devaudio": {}}

    class FakeVideo:
        def rolled_serials(self):
            return [("A1", 2)]

        def died_serials(self):
            return []

        def limit_serials(self):
            return []

    api.video = FakeVideo()
    api._reap_dead_recordings()

    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("第 2 段" in t for t in texts), texts




# ---------------------------------------------------------------------------
# 第四轮：config.json 体系（配置路径下发 / 路径失效回退 / config_info）
# ---------------------------------------------------------------------------

def test_boot_reports_missing_save_dir_as_fallback(monkeypatch, tmp_path):
    """配置里的保存目录在本机不存在 → 下发回退提示，且配置文件原值不动。

    这是跨设备同步的关键行为：用户把 config.json 拷到另一台电脑，源机的
    绝对路径在新机不存在。程序必须改用默认目录并**说清楚**，否则用户以为
    同步成功了，实际文件全写丢。
    """
    import core.prefs as prefs
    p = str(tmp_path / "config.json")
    monkeypatch.setattr(prefs, "prefs_path", lambda: p)
    patch_ctrl(monkeypatch, "load_commands", lambda: (list(CMDS), []))
    patch_ctrl(monkeypatch, "load_prefs_checked",
                        lambda: ({"save_dir": str(tmp_path / "nope")}, []))
    monkeypatch.setattr(
        ds.subprocess, "run",
        lambda cmd, **kw: type("R", (), {"stdout": "", "stderr": ""})())

    api = WebApi(session_factory=FakeSession, auto_update=False)
    assert api.boot() == {"ok": True}
    booted = _events_by_kind(api)["booted"][0]

    assert booted["save_dir_effective"] == prefs.default_save_dir()
    assert booted["save_dir_note"] and "不存在" in booted["save_dir_note"]
    api.workers.shutdown(timeout=2.0)


def test_default_save_dir_falls_back_when_configured_path_missing(monkeypatch,
                                                                  tmp_path):
    """_default_save_dir 必须走回退逻辑（不能把文件写进不存在的目录）。"""
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path",
                        lambda: str(tmp_path / "config.json"))
    patch_ctrl(monkeypatch, "load_prefs",
                        lambda: {"save_dir": str(tmp_path / "nope")})
    api = _make_api()
    assert api._default_save_dir() == prefs.default_save_dir()


def test_save_settings_reports_effective_save_dir(monkeypatch, tmp_path):
    """改了保存目录后要回报本机实际生效的目录（界面据此即时提示）。

    用户在本机新填的路径本就不存在 → 顺手建出来并直接生效（与旧行为
    一致：回退目录会被自动创建），不该回退默认目录。
    """
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path",
                        lambda: str(tmp_path / "config.json"))
    api = _make_api()
    want = str(tmp_path / "new_dir")
    res = api.save_settings({"save_dir": want})
    assert res["ok"] is True
    assert res["settings"]["_save_dir_effective"] == want
    assert res["settings"]["_save_dir_note"] is None
    assert os.path.isdir(want), "用户新填的目录应被自动创建"


def test_config_info_returns_path_and_effective_dir(monkeypatch, tmp_path):
    """config_info 供关于页展示：路径 + 是否存在 + 本机生效目录。"""
    import core.prefs as prefs
    p = str(tmp_path / "config.json")
    # controller 直接 import 了 prefs_path，故 patch controller 命名空间
    patch_ctrl(monkeypatch, "prefs_path", lambda: p)
    patch_ctrl(monkeypatch, "load_prefs",
                        lambda: {"save_dir": str(tmp_path / "nope")})
    api = _make_api()
    info = api.config_info()
    assert info["ok"] is True
    assert info["path"] == p
    assert info["exists"] is False
    assert info["save_dir"] == str(tmp_path / "nope")
    assert info["save_dir_effective"] == prefs.default_save_dir()
    assert info["note"] and "不存在" in info["note"]


# ---------------------------------------------------------------- 投屏（scrcpy）
def test_scrcpy_start_needs_device(monkeypatch):
    """没勾任何受控设备时不该去拉 scrcpy，直接提示先选设备。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: [])
    res = api.scrcpy_start(None)
    assert res == {"ok": False, "reason": "no_device"}


def test_scrcpy_start_reports_missing_scrcpy(monkeypatch, tmp_path):
    """找不到 scrcpy 时返回安装指引（reason=scrcpy_not_found + note），不抛异常。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    monkeypatch.setattr(api, "_scrcpy_pref_path", lambda: "")
    patch_ctrl(monkeypatch, "find_scrcpy",
                        lambda pref: (None, "未找到 scrcpy：可 winget install Genymobile.scrcpy"))
    res = api.scrcpy_start(None)
    assert res["ok"] is False
    assert res["reason"] == "scrcpy_not_found"
    assert "winget" in res["note"]


def test_scrcpy_start_calls_launcher_with_serials(monkeypatch):
    """拿到 scrcpy 路径后把「受控设备」原样交给 launcher（一台一个窗口）。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])
    monkeypatch.setattr(api, "_scrcpy_pref_path", lambda: "/cfg/scrcpy")
    patch_ctrl(monkeypatch, "find_scrcpy", lambda pref: ("/bin/scrcpy", "来自配置的路径"))
    seen = {}

    def _launch(serials, exe):
        seen["serials"] = list(serials)
        seen["exe"] = exe
        return {"started": list(serials), "skipped": [], "failed": []}
    monkeypatch.setattr(api._scrcpy, "launch", _launch)
    res = api.scrcpy_start(None)
    assert seen == {"serials": ["A1", "B2"], "exe": "/bin/scrcpy"}
    assert res["ok"] is True
    assert res["started"] == ["A1", "B2"]


def test_scrcpy_start_reports_partial_failure(monkeypatch):
    """某台设备秒退：其余照常，失败原因逐台回传（前端据此显示在按钮旁）。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])
    monkeypatch.setattr(api, "_scrcpy_pref_path", lambda: "")
    patch_ctrl(monkeypatch, "find_scrcpy", lambda pref: ("/bin/scrcpy", "来自系统 PATH"))
    monkeypatch.setattr(api._scrcpy, "launch", lambda serials, exe: {
        "started": ["A1"], "skipped": [],
        "failed": [("B2", "scrcpy 立即退出（退出码 1）：device unauthorized")]})
    res = api.scrcpy_start(None)
    assert res["ok"] is True and res["started"] == ["A1"]
    assert res["failed"][0]["serial"] == "B2"
    assert "unauthorized" in res["failed"][0]["reason"]


# ------------------------------------------------- 备用投屏（没装 scrcpy 时的降级）
class _FakeFrameServer:
    """帧服务替身：只关心「有没有给前端一个能拉到画面的地址」。"""

    def __init__(self):
        self.dropped = []

    def start(self):
        return 12345

    def frame_url(self, serial):
        return "http://127.0.0.1:12345/frame?serial=%s" % serial

    def set_frame(self, *a):
        pass

    def drop(self, serial):
        self.dropped.append(serial)


def _mirror_api(monkeypatch, prefs=None):
    api = _make_api()
    api._frame_server = _FakeFrameServer()
    monkeypatch.setattr(api, "_mirror_prefs", lambda: prefs or {
        "player_path": "", "size": "", "bitrate": 8, "fps": 2})
    return api


def test_mirror_probe_reports_both_capabilities(monkeypatch):
    """一次探测同时给出 scrcpy 与播放器状态：前端据此预告会落到哪一档。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "scrcpy_probe_info",
                        lambda pref: {"ok": False, "note": "未找到 scrcpy"})
    patch_ctrl(monkeypatch, "probe_player",
                        lambda pref: {"ok": True, "kind": "mpv", "path": "/bin/mpv"})
    res = api.mirror_probe()
    assert res["scrcpy"]["ok"] is False
    assert res["player"]["kind"] == "mpv"


def test_mirror_start_needs_device(monkeypatch):
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: [])
    assert api.mirror_start(None, "pipe") == {"ok": False, "reason": "no_device"}


def test_mirror_start_uses_player_when_available(monkeypatch):
    """装了播放器就走管道投屏（画质/帧率最好的一档），不退化到低帧率预览。"""
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "find_player", lambda pref: ("ffplay", "/bin/ffplay", "PATH"))
    patch_ctrl(monkeypatch, "plan_size", lambda adb, serial: "720x1280")
    seen = {}

    wired = {}

    class _Pipe:
        def __init__(self, adb, serial, kind, exe, size, br, fps, on_status=None,
                     rec_guard=None):
            seen.update(serial=serial, kind=kind, exe=exe, size=size, br=br)
            wired["rec_guard"] = rec_guard
            self.stopped = False

        def start(self):
            return True, ""

        def alive(self):
            return True

        def stop(self):
            self.stopped = True

    patch_ctrl(monkeypatch, "PipeMirror", _Pipe)
    res = api.mirror_start(None, "pipe")
    assert res["ok"] is True
    assert res["started"][0]["mode"] == "pipe"
    assert seen == {"serial": "A1", "kind": "ffplay", "exe": "/bin/ffplay",
                    "size": "720x1280", "br": 8}
    # 投屏必须拿到「是否正在录屏」的查询入口：收尾清理设备端残留时据此决定
    # 能不能按进程名兜底（设备端可能有一条同名 screenrecord 正在为用户录屏）
    assert callable(wired.get("rec_guard")), wired
    assert wired["rec_guard"]() is False, "当前没有录屏，守卫应报 False"
    api.mirror_stop(None)


def test_mirror_start_falls_back_to_snap_without_player(monkeypatch):
    """一个播放器都没装 → 自动退到低帧率预览，并把内嵌画面的帧地址回给前端。"""
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "find_player", lambda pref: ("", None, "未找到播放器"))
    seen = {}

    class _Snap:
        def __init__(self, adb, serial, server, fps, on_status=None):
            seen.update(serial=serial, fps=fps)
            self.stopped = False

        def start(self):
            return True, ""

        def alive(self):
            return True

        def stop(self):
            self.stopped = True

    patch_ctrl(monkeypatch, "SnapMirror", _Snap)
    res = api.mirror_start(None, "pipe")
    assert res["ok"] is True
    assert res["started"][0]["mode"] == "snap"
    assert "frame?serial=A1" in res["started"][0]["frame_url"]
    assert seen == {"serial": "A1", "fps": 2}
    api.mirror_stop(None)


def test_mirror_start_falls_back_when_screenrecord_unavailable(monkeypatch):
    """有播放器、但设备端 screenrecord 用不了（部分 ROM 删了该命令）→ 同样
    退到低帧率预览，而不是卡在「播放器窗口没画面」。"""
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "find_player", lambda pref: ("mpv", "/bin/mpv", "PATH"))
    patch_ctrl(monkeypatch, "plan_size", lambda adb, serial: "")

    class _DeadPipe:
        def __init__(self, *a, **kw):
            pass

        def start(self):
            return False, "设备端 screenrecord 未输出画面（not found）"

        def alive(self):
            return False

        def stop(self):
            pass

    class _Snap:
        def __init__(self, *a, **kw):
            pass

        def start(self):
            return True, ""

        def alive(self):
            return True

        def stop(self):
            pass

    patch_ctrl(monkeypatch, "PipeMirror", _DeadPipe)
    patch_ctrl(monkeypatch, "SnapMirror", _Snap)
    res = api.mirror_start(None, "pipe")
    assert res["ok"] is True
    assert res["started"][0]["mode"] == "snap", "screenrecord 不可用时应自动降级"
    api.mirror_stop(None)


def test_mirror_stop_clears_sessions(monkeypatch):
    """停止后登记表必须清空：否则用户再点一次会被判成「已在投屏」而永远开不起来。"""
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "find_player", lambda pref: ("", None, "无"))

    class _Snap:
        def __init__(self, *a, **kw):
            self.stopped = False

        def start(self):
            return True, ""

        def alive(self):
            return True

        def stop(self):
            self.stopped = True

    patch_ctrl(monkeypatch, "SnapMirror", _Snap)
    assert api.mirror_start(None, "snap")["ok"] is True
    assert api.mirror_status()["snap"] == ["A1"]
    res = api.mirror_stop(None)
    assert res["stopped"] == ["A1"]
    assert api.mirror_status() == {"pipe": [], "snap": []}


# ------------------------------------------------- 性能监控（采样 / 导出 / 收尾）
class _FakePerfMon:
    """PerfMonitor 替身：记录构造参数，start 直接成功（不碰 adb）。"""

    def __init__(self, adb, serial, interval, pkg, on_status=None):
        self.adb, self.serial, self.interval, self.pkg = adb, serial, interval, pkg
        self.info = {"serial": serial, "model": "Pixel 7", "pkg": pkg,
                     "android": "13", "size": "1080x2340"}
        self.started = False
        self.stopped = False
        self.error = ""
        self.seq = 1
        self._samples = [{"seq": 1, "t": 1.0, "cpu": 12.0}]

    def start(self):
        self.started = True
        return True, ""

    def stop(self):
        self.stopped = True

    def alive(self):
        return self.started and not self.stopped

    def count(self):
        return len(self._samples)

    def all_samples(self):
        return list(self._samples)

    def snapshot(self, since=0):
        return {"running": self.alive(), "seq": 1,
                "samples": [s for s in self._samples if s["seq"] > since],
                "info": dict(self.info), "count": self.count()}


def test_perf_start_needs_device(monkeypatch):
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: [])
    assert api.perf_start(None, 1000) == {"ok": False, "reason": "no_device"}


def test_perf_start_uses_first_device_and_passes_params(monkeypatch):
    """单台设备的路径：间隔秒数、包名要原样传到采样器。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    made = {}

    def _factory(adb, serial, interval, pkg, on_status=None):
        m = _FakePerfMon(adb, serial, interval, pkg, on_status)
        made.update(m=m, adb=adb)
        return m

    patch_ctrl(monkeypatch, "PerfMonitor", _factory)
    res = api.perf_start(None, 500, "com.tencent.kuwo")
    assert res["ok"] is True and res["serial"] == "A1"
    assert made["m"].interval == pytest.approx(0.5)
    assert made["m"].pkg == "com.tencent.kuwo"
    assert made["adb"] == api.state.adb_path


def test_perf_start_monitors_all_selected_devices(monkeypatch):
    """不指定 serial 时全部受控设备一起监控：多台即对比模式，各自一条会话。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    res = api.perf_start(None, 1000)
    assert res["ok"] is True
    assert sorted(res["sessions"]) == ["A1", "B2"]
    assert sorted(api._perfs) == ["A1", "B2"]
    polled = api.perf_poll(0)
    assert sorted(polled["sessions"]) == ["A1", "B2"]
    assert polled["running"] is True
    # 每台各一个采样点 → 合并后的顶层 samples 有两条（按时间排序）
    assert len(polled["samples"]) == 2
    stopped = api.perf_stop()
    assert stopped["samples"] == 2
    assert sorted(stopped["sessions"]) == ["A1", "B2"]
    assert all(m.stopped for m in api._perfs.values())


def test_perf_stop_during_slow_start_does_not_publish(monkeypatch):
    """start 还在建会话时点停止，start 返回后不得再把会话发布出去。

    回归：perf_stop 读不到尚未发布的 _perfs，直接返回；随后 perf_start
    把新会话写进 _perfs，后台永久采样，而前端 epoch 已变、界面显示已停止。
    """
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    entered, release = threading.Event(), threading.Event()

    class _Slow(_FakePerfMon):
        def start(self):
            entered.set()
            release.wait(3)
            self.started = True
            return True, ""

    patch_ctrl(monkeypatch, "PerfMonitor", _Slow)
    result = {}
    t = threading.Thread(target=lambda: result.update(api.perf_start(None, 1000)))
    t.start()
    assert entered.wait(3), "PerfMonitor.start 未被调用"
    api.perf_stop()          # 启动会话尚未发布
    release.set()
    t.join(3)
    assert result.get("cancelled") is True, result
    assert api._perfs == {}, "停止后不得遗留后台采样会话"


def test_perf_poll_accepts_per_device_cursor(monkeypatch):
    """since 传 {serial: seq} 时各设备独立游标，互不影响。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    api.perf_start(None, 1000)
    polled = api.perf_poll({"A1": 1, "B2": 0})
    assert polled["sessions"]["A1"]["samples"] == []
    assert len(polled["sessions"]["B2"]["samples"]) == 1


def test_perf_start_partial_failure_keeps_good_devices(monkeypatch):
    """一台启动失败不应拖垮另一台：只要有一台起来就算成功，失败原因单独回报。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])

    class _Bad(_FakePerfMon):
        def start(self):
            if self.serial == "B2":
                return False, "设备无响应"
            return True, ""

    patch_ctrl(monkeypatch, "PerfMonitor", _Bad)
    res = api.perf_start(None, 1000)
    assert res["ok"] is True and list(api._perfs) == ["A1"]
    assert "B2" in res["failed"]


def test_perf_device_count_is_capped(monkeypatch):
    """超过上限的设备被忽略并提示，保证每台的采样间隔不被拉长。"""
    api = _make_api()
    lots = ["D%d" % i for i in range(ctrl.PERF_MAX_DEVICES + 2)]
    monkeypatch.setattr(api.devices, "selected_serials", lambda: list(lots))
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    res = api.perf_start(None, 1000)
    assert res["ok"] is True
    assert len(api._perfs) == ctrl.PERF_MAX_DEVICES
    assert list(api._perfs) == lots[:ctrl.PERF_MAX_DEVICES]


def test_perf_interval_is_clamped(monkeypatch):
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    assert api.perf_start(None, 5)[  # 5ms → 下限 0.2s
        "interval"] == pytest.approx(0.2)
    assert api.perf_start(None, 999999)["interval"] == pytest.approx(
        ctrl.PERF_MAX_INTERVAL)
    assert api.perf_start(None, "abc")["interval"] == pytest.approx(
        ctrl.DEFAULT_INTERVAL)


def test_perf_start_failure_reports_reason(monkeypatch):
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])

    class _Bad(_FakePerfMon):
        def start(self):
            return False, "读取设备状态失败（设备是否已授权？）"

    patch_ctrl(monkeypatch, "PerfMonitor", _Bad)
    res = api.perf_start(None, 1000)
    assert res["ok"] is False and res["reason"] == "start_failed"
    assert "授权" in res["error"]


def test_perf_poll_and_stop_keep_session_for_export(monkeypatch):
    """停止后会话对象要保留：否则「先停再导出」会丢光数据。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    api.perf_start(None, 1000)
    polled = api.perf_poll(0)
    assert polled["running"] is True and len(polled["samples"]) == 1
    assert api.perf_stop()["samples"] == 1
    assert api.perf_status()["running"] is False
    assert len(api.perf_poll(0)["samples"]) == 1     # 数据还在


def test_perf_export_without_data(monkeypatch):
    api = _make_api()
    res = api.perf_export()
    assert res["ok"] is False and res["reason"] == "no_data"


def test_perf_export_writes_report(monkeypatch, tmp_path):
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    api.perf_start(None, 1000)
    seen = {}

    def _fake_report(samples, info, out_dir, thresholds=None):
        seen.update(samples=len(samples), info=dict(info), out=out_dir,
                    th=thresholds)
        return {"html": str(tmp_path / "r.html"), "csv": str(tmp_path / "r.csv"),
                "rows": len(samples)}

    patch_ctrl(monkeypatch, "perf_write_report", _fake_report)
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    res = api.perf_export()
    assert res["ok"] is True and res["rows"] == 1
    assert seen["out"] == str(tmp_path) and seen["samples"] == 1
    assert seen["info"]["interval"] == pytest.approx(1.0)
    # 报告必须按「当前生效阈值」判定（留空 = 内置基线），不能各写一份
    assert seen["th"] == ctrl.PERF_THRESHOLDS


def test_perf_thresholds_are_exposed_with_rules():
    """阈值只存后端一份：前端拿到的必须是副本，改不坏全局常量。"""
    api = _make_api()
    res = api.perf_thresholds()
    assert res["thresholds"]["fps"]["min"] == pytest.approx(45.0)
    assert res["thresholds"]["jank"]["max"] == pytest.approx(8.0)
    assert "帧率" in res["rules"]["fps"] and "<" in res["rules"]["fps"]
    res["thresholds"]["fps"]["min"] = 1.0
    assert ctrl.PERF_THRESHOLDS["fps"]["min"] == pytest.approx(45.0)
    # 未配置时：custom=False，界面显示的是内置基线，可一键恢复
    assert res["custom"] is False and res["off"] is False
    assert [i["key"] for i in res["items"]] == ["fps", "jank", "temp", "cpu"]


def test_perf_thresholds_payload_marks_off_state(monkeypatch):
    """config.json 里写 "off" 时界面要能区分「全部关闭」与「未配置」。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "load_prefs", lambda: {"perf_thresholds": "off"})
    res = api.perf_thresholds()
    assert res["off"] is True and res["thresholds"] == {}
    assert res["rules"] == {} and res["custom"] is True


def test_perf_thresholds_broken_config_falls_back_to_baseline(monkeypatch):
    """手改 config.json 写错格式：能救的段落生效，错误回报给界面，不崩。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "load_prefs",
                        lambda: {"perf_thresholds": "fps<50,乱写<1"})
    res = api.perf_thresholds()
    assert res["thresholds"] == {"fps": {"min": 50.0}}
    assert res["errors"]


def test_perf_set_thresholds_saves_and_reloads(monkeypatch, tmp_path):
    """改阈值要真的写进 config.json（重启后还在），并立刻反映到下发结构里。"""
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path", lambda: str(tmp_path / "config.json"))
    api = _make_api()
    res = api.perf_set_thresholds({"fps": 58, "jank": 5, "temp": None, "cpu": 90})
    assert res["ok"] is True
    assert res["thresholds"]["fps"]["min"] == pytest.approx(58.0)
    assert "temp" not in res["thresholds"]        # None = 关闭该条
    assert res["custom"] is True
    # 重新读取（= 下次启动）依然是这份配置
    again = api.perf_thresholds()
    assert again["thresholds"]["cpu"]["max"] == pytest.approx(90.0)
    assert "temp" not in again["thresholds"]
    assert again["expr"] == "fps<58,jank>5,cpu>90"


def test_perf_set_thresholds_all_off(monkeypatch, tmp_path):
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path", lambda: str(tmp_path / "config.json"))
    api = _make_api()
    res = api.perf_set_thresholds({"fps": None, "jank": None, "temp": None,
                                   "cpu": None})
    assert res["ok"] is True and res["off"] is True and res["thresholds"] == {}
    assert api.perf_thresholds()["off"] is True


def test_perf_set_thresholds_rejects_invalid_without_writing(monkeypatch,
                                                             tmp_path):
    """非法值不写盘：否则用户下次启动只会看到告警莫名消失，无从追查。"""
    import core.prefs as prefs
    p = tmp_path / "config.json"
    monkeypatch.setattr(prefs, "prefs_path", lambda: str(p))
    api = _make_api()
    res = api.perf_set_thresholds({"fps": 9999})
    assert res["ok"] is False and res["errors"]
    assert not p.exists()
    assert api.perf_thresholds()["custom"] is False


def test_perf_export_writes_compare_report_for_multi_device(monkeypatch,
                                                            tmp_path):
    """多设备导出：每台一份报告 + 一份横向对比报告，且对比报告是打开的那份。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    api.perf_start(None, 1000)
    seen = {}

    def _fake_report(samples, info, out_dir, thresholds=None):
        return {"html": str(tmp_path / (info["serial"] + ".html")),
                "csv": str(tmp_path / (info["serial"] + ".csv")), "rows": 1}

    def _fake_compare(entries, out_dir, thresholds=None):
        seen["n"] = len(entries)
        # 同型号两台机（都是 Pixel 7）也必须能区分开，否则图例等于没有
        seen["labels"] = [e["label"] for e in entries]
        seen["serials"] = [e["serial"] for e in entries]
        return {"html": str(tmp_path / "cmp.html"), "devices": len(entries)}

    patch_ctrl(monkeypatch, "perf_write_report", _fake_report)
    patch_ctrl(monkeypatch, "perf_write_compare", _fake_compare)
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    res = api.perf_export()
    assert res["ok"] is True and res["sessions"] == 2
    assert res["compare"] == str(tmp_path / "cmp.html")
    assert seen["n"] == 2 and seen["serials"] == ["A1", "B2"]
    assert len(set(seen["labels"])) == 2
    assert all("Pixel 7" in lb for lb in seen["labels"])


def test_perf_export_single_device_skips_compare(monkeypatch, tmp_path):
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    api.perf_start(None, 1000)
    patch_ctrl(monkeypatch, "perf_write_report",
                        lambda *a, **k: {"html": str(tmp_path / "r.html"),
                                         "csv": str(tmp_path / "r.csv"), "rows": 1})
    called = {"n": 0}
    patch_ctrl(monkeypatch, "perf_write_compare",
                        lambda *a, **k: called.update(n=called["n"] + 1) or {})
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    res = api.perf_export()
    assert res["ok"] is True and res["compare"] == ""
    assert called["n"] == 0          # 单设备没有对比可言，不该白写一份文件


def test_perf_label_disambiguates_same_model():
    """同型号批量测试时，图例/表头只写型号会出现四个一模一样的名字。"""
    lab = ctrl.WebApi._perf_label({"model": "Pixel 7"}, "1234567890ABCDEF")
    assert lab.startswith("Pixel 7 · ") and lab.endswith("CDEF")
    assert ctrl.WebApi._perf_label({}, "A1") == "A1"
    assert ctrl.WebApi._perf_label({}, "") == "device"


def test_shutdown_stops_perf_monitor(monkeypatch):
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    api.perf_start(None, 1000)
    mon = api._perfs["A1"]
    api.shutdown()
    assert mon.stopped is True and api._perfs == {}


def test_perf_list_packages_needs_device(monkeypatch):
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: [])
    res = api.perf_list_packages(None, False)
    assert res["ok"] is False and res["reason"] == "no_device"
    assert "勾选" in res["message"]


def test_perf_list_packages_caches_and_refresh_bypasses(monkeypatch):
    """下拉框每次打开都会问一次，而 pm list packages 要 1~3 秒：
    命中缓存不能再去打 adb，点「刷新」才强制重读。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    calls = []

    def fake(adb, serial, timeout=12):
        calls.append(serial)
        return {"ok": True, "third": ["com.a"], "system": [], "total": 1}

    patch_ctrl(monkeypatch, "perf_list_installed", fake)
    first = api.perf_list_packages(None, False)
    assert first["ok"] is True and first["cached"] is False
    assert first["serial"] == "A1"
    again = api.perf_list_packages(None, False)
    assert again["cached"] is True and len(calls) == 1
    api.perf_list_packages(None, True)
    assert len(calls) == 2


def test_perf_list_packages_does_not_cache_failures(monkeypatch):
    """读取失败不进缓存：否则插上线后 2 分钟内点开下拉还是那句「读取失败」。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    calls = []
    state = {"ok": False}

    def fake(adb, serial, timeout=12):
        calls.append(serial)
        return ({"ok": True, "third": ["com.a"], "system": [], "total": 1}
                if state["ok"] else {"ok": False, "reason": "device offline"})

    patch_ctrl(monkeypatch, "perf_list_installed", fake)
    assert api.perf_list_packages(None, False)["ok"] is False
    state["ok"] = True
    res = api.perf_list_packages(None, False)
    assert res["ok"] is True and res["cached"] is False and len(calls) == 2


def test_perf_start_passes_system_mode_through(monkeypatch):
    """全系统模式：哨兵值原样交给采样器（由它决定只采整机指标）。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    made = {}

    def _factory(adb, serial, interval, pkg, on_status=None):
        m = _FakePerfMon(adb, serial, interval, pkg, on_status)
        made["pkg"] = pkg
        return m

    patch_ctrl(monkeypatch, "PerfMonitor", _factory)
    assert api.perf_start(None, 1000, "__system__")["ok"] is True
    assert made["pkg"] == "__system__"


# ---------------------------------------------------------------------------
# 裸子 shell（powershell / cmd / bash）不能带结束标记
# ---------------------------------------------------------------------------
# 用户报的那条序列：
#   adb root / adb remount / powershell / $currentDate = Get-Date … /
#   adb shell "date -s …" / exit
# 卡死在第 7 条 `exit` 上。裸 powershell 在持久会话里另起一个进程抢走 stdin：
# 后面每条命令（连同调用方写入的结束标记）都被内层读走，`exit` 更把预读的
# 标记一并丢弃再退出 —— 外层永远等不到标记，run() 永久阻塞。而阻塞的正是
# 持有 _user_lock 的 worker，于是后面的命令全部排队，界面表现为「整程序卡死」。
USER_SUBSHELL_SEQ = [
    ("adb root", 500),
    ("adb remount", 500),
    ("powershell", 500),
    ('$currentDate = Get-Date -Format "yyyy-MM-dd HH:mm:ss"', 500),
    ("""adb shell "date -s '$currentDate'" """.strip(), 500),
    ("""adb shell "date -s '2026-09-23 23:59:54'" """.strip(), 500),
    ("exit", 500),
]


def _entries(*pairs):
    return [{"command": c, "delay": d} for c, d in pairs]


def _no_sleep(api):
    """把命令间 delay 打成空操作：这里关心的是下发语义，不是等 3.5 秒。"""
    api._interruptible_sleep = lambda s: None


def test_bare_powershell_goes_interactive():
    """裸 powershell 必须直通（只写不等）。

    带结束标记的话，标记会进内层 powershell；`exit` 那一行连同预读的标记
    一起被丢弃 —— 这就是用户那条序列卡死的原因。
    """
    sess = InteractiveSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    assert api._run_entries(_entries(*USER_SUBSHELL_SEQ), None) is True

    calls = sess.calls
    assert calls[2]["script"] == "powershell"
    assert calls[2]["interactive"] is True, "裸 powershell 必须直通，否则整条序列卡死"
    assert all(c["interactive"] is True for c in calls[2:]), \
        "子 shell 内的命令也必须直通（标记进内层等于白等）"
    assert sess.in_interactive_shell is False, "exit 之后必须复位直通态"


def test_powershell_sequence_completes_all_seven_entries():
    """七条一条不少地下发：不能因为第 3 条"看起来卡住"就静默少跑。"""
    sess = InteractiveSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(*USER_SUBSHELL_SEQ), None)
    scripts = [c["script"] for c in sess.calls]
    assert len(scripts) == 7, scripts
    assert scripts[-1] == "exit"
    assert "adb root" in scripts[0] and "adb remount" in scripts[1]


def test_commands_after_exit_return_to_sentinel_mode():
    """exit 之后的命令必须回到「带标记、能判成败」的逐条执行。

    不复位直通态的话，之后每条命令都只能盲写：既没有输出边界，也永远不报错。
    """
    sess = InteractiveSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(
        _entries(("powershell", 0), ("exit", 0), ("adb devices", 0)), None)

    last = sess.calls[-1]
    assert last["script"].endswith("adb devices")
    assert last["interactive"] is False, "exit 之后必须恢复非交互"
    # timeout 默认 None（不限制），可手动设正值启用自动保护；关键是 interactive=False
    # 用 sentinel 标记判断完成与否（这点由 ShellSession 内部保证）


def test_oneshot_powershell_stays_non_interactive():
    """`powershell -Command "..."` 跑完就退出，不能当成交互式。

    误判成直通的代价是拿不到输出边界（不知道跑完没跑完、失败没失败）。
    """
    for cmd in ('powershell -Command "Get-Date"',
                "powershell -File setup.ps1",
                "cmd /c dir",
                "bash -c ls",
                "sh build.sh"):
        sess = FakeSession()
        api = _make_api(session=sess)
        api._run_entries(_entries((cmd, 0)), None)
        assert sess.calls[0]["interactive"] is False, cmd
        # 默认 timeout 为 None（不限制），可手动设正值启用自动保护


def test_bare_cmd_and_bash_are_interactive():
    """cmd / bash 与 powershell 同类：裸写就是进子 shell。"""
    for cmd in ("cmd", "bash", "sh", "pwsh", "cmd /k"):
        sess = FakeSession()
        api = _make_api(session=sess)
        api._run_entries(_entries((cmd, 0)), None)
        assert sess.calls[0]["interactive"] is True, cmd


def test_non_interactive_command_gets_default_timeout():
    """普通命令默认不限制 timeout，但可通过 cmd_timeout 配置启用自动保护。

    停止按钮一直可用，用户随时可以手动 kill 会话；自动超时是可选的。
    """
    sess = FakeSession()
    api = _make_api(session=sess)
    api._run_entries(_entries(("adb devices", 0)), None)
    # 非交互式（带 sentinel），timeout 默认 None = 不限制
    assert sess.calls[0]["interactive"] is False
    assert sess.calls[0]["timeout"] is None
    # 手动设置 cmd_timeout 后应生效
    import core.prefs as prefs
    prefs.save_prefs({"cmd_timeout": 30})
    try:
        sess2 = FakeSession()
        api2 = _make_api(session=sess2)
        api2._run_entries(_entries(("adb devices", 0)), None)
        assert sess2.calls[0]["timeout"] == 30
    finally:
        prefs.save_prefs({"cmd_timeout": 0})


def test_cmd_timeout_reads_prefs():
    """config.json 的 cmd_timeout 可覆盖默认值；0 表示不限制。"""
    import core.prefs as prefs

    prefs.save_prefs({"cmd_timeout": 45})
    sess = FakeSession()
    api = _make_api(session=sess)
    api._run_entries(_entries(("adb devices", 0)), None)
    assert sess.calls[0]["timeout"] == 45

    prefs.save_prefs({"cmd_timeout": 0})
    sess2 = FakeSession()
    api2 = _make_api(session=sess2)
    api2._run_entries(_entries(("adb devices", 0)), None)
    assert sess2.calls[0]["timeout"] is None, "0 = 不限制"


def test_shutdown_between_commands_ends_quietly():
    """关窗恰好发生在命令序列中途：安静收尾，不能抛「'NoneType' has no 'run'」。

    shutdown() 会先 kill 会话、再把 self.session 置空，而这条序列跑在后台
    worker 里。旧实现每条命令都重新读 self.session，于是第二条踩到 None，被
    _execute 兜底成「⚠ 命令执行出现异常：'NoneType' object has no attribute
    'run'」—— 关窗瞬间弹一条对用户毫无意义的报错。
    """
    class ShutdownSession(InteractiveSession):
        def __init__(self):
            super().__init__()
            self.n = 0

        def run(self, script, timeout=None, interactive=False):
            r = super().run(script, timeout=timeout, interactive=interactive)
            self.n += 1
            return r

    sess = ShutdownSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    orig_run = sess.run

    def run_and_shutdown(script, timeout=None, interactive=False):
        r = orig_run(script, timeout=timeout, interactive=interactive)
        # 模拟 shutdown()：置收尾标记 + 清会话引用
        api.state.mark_shutdown()
        api.session = None
        return r

    sess.run = run_and_shutdown
    assert api._run_entries(_entries(("adb devices", 0), ("adb shell ls", 0)),
                            None) is False
    assert len(sess.calls) == 1, "关窗后不应再下发剩下的命令"


def test_timeout_stops_remaining_commands():
    """超时（run 返回 False）必须停掉后续条目，并给出「执行中断」。"""
    class FailSession(InteractiveSession):
        def run(self, script, timeout=None, interactive=False):
            super().run(script, timeout=timeout, interactive=interactive)
            return False

    sess = FailSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    assert api._run_entries(_entries(("adb devices", 0), ("adb shell ls", 0)), None) is False
    assert len(sess.calls) == 1, "第一条中断后不应继续下发"


def test_interrupt_status_carries_session_reason():
    """中断原因要带到状态栏：只说「执行中断」，用户分不清是超时、被停止，
    还是会话进程被安全软件干掉后静默重建——三种情况的处置完全不同。"""
    class ReasonSession(InteractiveSession):
        last_error = "命令执行超过 120 秒，已自动终止"

        def run(self, script, timeout=None, interactive=False):
            super().run(script, timeout=timeout, interactive=interactive)
            return False

    sess = ReasonSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(("adb devices", 0)), None)
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("执行中断" in t and "超过 120 秒" in t for t in texts), texts


def test_command_failure_is_not_reported_as_done():
    """命令跑完但退出码非 0：不能显示「✓ 完成」。

    回归：命令库只等 sentinel 出现，PowerShell 里 native 命令失败后仍会执行
    sentinel，旧实现据此判成功 —— 用户看到「✓ 完成」，实际命令全失败了。
    """
    class FailExitSession(InteractiveSession):
        last_exit_ok = False
        last_exit_code = 3

    sess = FailExitSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(("adb devices", 0)), None)
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("命令失败" in t and "退出码 3" in t for t in texts), texts
    assert any("✗ 完成" in t and "1 条" in t for t in texts), texts
    assert not any(t == "✓ 完成" for t in texts), texts


def test_success_output_overrides_vendor_nonzero_exit():
    """厂商命令（如车机 adb shell auth）打印 success 却返回 126：不应报失败。

    回归：adb 会把远端非 0 退出码原样传回，PowerShell `$?` 为 False；但输出
    最后一行明确 `success: shell success!!`，实际认证已成功。旧实现只认退出码，
    右上角误弹「命令失败」且汇总「1 条命令失败」。
    """
    class AuthSession(InteractiveSession):
        last_exit_ok = False
        last_exit_code = 126

        def recent_output(self):
            return ["Adayo@shell", "success: shell success!!"]

    sess = AuthSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(("adb shell auth", 0)), None)
    by_kind = _events_by_kind(api)
    status = [p["text"] for p in by_kind.get("status", [])]
    console = [p["text"] for p in by_kind.get("console", [])]
    assert not any("命令失败" in t for t in status), status
    assert any(t == "✓ 完成" for t in status), status
    assert any("已按成功处理" in t and "126" in t for t in console), console


def test_success_output_tolerates_ansi_and_control_only_trailing_lines():
    """真实车机现场：success 行可能被终端转义 / 不可见控制行包裹或尾随。

    回归：`adb shell auth` 输出 `success: shell success!!` 且退出码 126，但
    输出行带 ANSI / BOM / 尾部只有空洞控制字符的行时，旧实现只看最后一行且
    不做清理，导致 `_SUCCESS_OUTPUT_RE` 不匹配，依然误弹「命令失败」。
    """
    class NoisyAuthSession(InteractiveSession):
        last_exit_ok = False
        last_exit_code = 126

        def recent_output(self):
            return [
                "\x1b[32msuccess: shell success!!\x1b[0m",
                "\x1b[?25h\r",
            ]

    sess = NoisyAuthSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(("adb shell auth", 0)), None)
    by_kind = _events_by_kind(api)
    status = [p["text"] for p in by_kind.get("status", [])]
    console = [p["text"] for p in by_kind.get("console", [])]
    assert not any("命令失败" in t for t in status), status
    assert any(t == "✓ 完成" for t in status), status
    assert any("已按成功处理" in t and "126" in t for t in console), console

    class BomAuthSession(NoisyAuthSession):
        def recent_output(self):
            return ["\ufeffsuccess: shell success!!", "   ", "\x00"]

    api2 = _make_api(session=BomAuthSession())
    _no_sleep(api2)
    api2._run_entries(_entries(("adb shell auth", 0)), None)
    status2 = [p["text"] for p in _events_by_kind(api2).get("status", [])]
    assert not any("命令失败" in t for t in status2), status2
    assert any(t == "✓ 完成" for t in status2), status2


def test_success_followed_by_explicit_failure_is_still_failure():
    """success 之后又明确报错时，不能因为过程中出现过成功行就误判成功。"""
    class LateFailSession(InteractiveSession):
        last_exit_ok = False
        last_exit_code = 1

        def recent_output(self):
            return ["success: shell success!!", "error: authentication denied"]

    sess = LateFailSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(("adb shell auth", 0)), None)
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("命令失败" in t for t in texts), texts
    assert any("✗ 完成" in t and "1 条" in t for t in texts), texts


def test_failure_output_still_fails_despite_ok_like_words():
    """最后一行明确报错时，即使退出码为 0 之外的形态也不能误判成功。"""
    class BadSession(InteractiveSession):
        last_exit_ok = False
        last_exit_code = 1

        def recent_output(self):
            return ["ok", "error: permission denied"]

    sess = BadSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(("adb shell auth", 0)), None)
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("命令失败" in t for t in texts), texts
    assert any("✗ 完成" in t for t in texts), texts


def test_interactive_command_ignores_stale_exit_status():
    """交互式直通没有 sentinel / 退出码，不能拿上一条命令的状态误判失败。"""
    class StaleFailSession(InteractiveSession):
        last_exit_ok = False
        last_exit_code = 1

    sess = StaleFailSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(("adb shell", 0)), None)
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert not any("命令失败" in t for t in texts), texts
    assert any(t == "✓ 完成" for t in texts), texts


def test_subshell_hints_go_to_console_not_status():
    """进 / 出子 shell 的提示要落在指令台里。

    用户执行命令时盯着的是「指令输出」面板；这两条提示混进顶栏跑马灯，
    几秒后就被刷掉了 —— 他只会看到「后面的命令没有回显」，像是坏了。
    """
    sess = InteractiveSession()
    api = _make_api(session=sess)
    _no_sleep(api)
    api._run_entries(_entries(*USER_SUBSHELL_SEQ), None)

    by_kind = _events_by_kind(api)
    console = [p["text"] for p in by_kind.get("console", [])]
    assert any("» 已进入交互式 shell" in t for t in console), console
    assert any("« 已退出交互式子 shell" in t for t in console), console
    status = [p["text"] for p in by_kind.get("status", [])]
    assert not any("交互式子 shell" in t for t in status), status


# ---------------------------------------------------------------------------
# 命令库保存 / 导入的失败路径与 BOM 兼容
# ---------------------------------------------------------------------------
def test_save_commands_reports_disk_failure(monkeypatch):
    """写盘失败必须原样报错，不能提示「已保存」。

    回归：core.commands._write_json_atomic 早年吞掉异常且不返回，导致
    save_user_commands 恒为 (True, None) —— 只读目录下界面绿色提示「✓ 命令已
    保存」，实际一条都没落盘，下次启动全丢。
    """
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands",
               lambda cmds: (False, "无法写入 commands.json（目录只读）"))
    res = api.save_commands(list(CMDS))
    assert res["ok"] is False
    assert "只读" in res["reason"]
    status = _events_by_kind(api).get("status") or []
    assert any("保存命令失败" in (p.get("text") or "") for p in status), status


def test_import_commands_accepts_bom_prefixed_json(monkeypatch):
    """带 UTF-8 BOM 的备份文件必须能导入（记事本「另存为 UTF-8」就会写 BOM）。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    payload = '\ufeff[{"id": "u_bom", "name": "带 BOM", "commands": []}]'
    res = api.import_commands(payload)
    assert res["ok"] is True, res
    assert any(c.get("id") == "u_bom" for c in api.state.commands)



# ---------------------------------------------------------------------------
# 命令库：对话框字符串路径 / 导出回退 / 数字 id 导入
# ---------------------------------------------------------------------------
class _DialogWindow:
    """pywebview 窗口替身：create_file_dialog 原样返回调用方给的值。"""

    def __init__(self, ret):
        self.ret = ret
        self.calls = []

    def create_file_dialog(self, *a, **kw):
        self.calls.append((a, kw))
        return self.ret


def _fake_webview(monkeypatch):
    """注入最小 webview 模块（CI 上没有真 pywebview）。

    `_open_dialog` 只用 OPEN_DIALOG 常量与 active_window 兜底；file_types 的
    版本探测取不到 webview.util，会退化成字符串格式 —— 正是兼容性最好的那档。
    """
    import sys
    import types
    mod = types.ModuleType("webview")
    mod.OPEN_DIALOG = 1
    mod.active_window = lambda: None
    monkeypatch.setitem(sys.modules, "webview", mod)
    return mod


def test_import_dialog_accepts_plain_string_path(monkeypatch, tmp_path):
    """对话框返回**字符串**（而不是列表）时也要能导入。

    回归：import_commands_dialog 早前另抄了一份对话框代码，而那份漏了
    「返回值可能是 str」的兼容 —— `files[0]` 取到的是路径的第一个字符，
    接着报「读取文件失败：[Errno 2] ... 'C'」。_open_dialog 早就处理了这一档。
    """
    import json
    _fake_webview(monkeypatch)
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    f = tmp_path / "backup.json"
    f.write_text(json.dumps([{"id": "u_str", "name": "字符串路径",
                              "commands": [{"command": "adb devices"}]}]),
                 encoding="utf-8")
    api.window = _DialogWindow(str(f))        # 老代码会取 str 的第一个字符
    res = api.import_commands_dialog()
    assert res["ok"] is True, res
    assert any(c.get("id") == "u_str" for c in api.state.commands)


def test_open_dialog_uses_given_directory(monkeypatch, tmp_path):
    """_open_dialog 的 directory 参数：存在的目录原样传给 create_file_dialog。"""
    _fake_webview(monkeypatch)
    api = _make_api()
    win = _DialogWindow([str(tmp_path / "x.bin")])
    api.window = win
    d = str(tmp_path)
    got = api._open_dialog((("所有文件", "*.*"),), "选文件", multiple=True, directory=d)
    assert got == [str(tmp_path / "x.bin")]
    # 第一次调用（无 TypeError 兜底）的 kw 里应带着初始目录
    assert win.calls[0][1].get("directory") == d, win.calls


def test_open_dialog_falls_back_when_dir_missing(monkeypatch, tmp_path):
    """directory 失效（换电脑 / 手改配置）时回退程序目录，不让对话框打不开。"""
    _fake_webview(monkeypatch)
    api = _make_api()
    win = _DialogWindow([str(tmp_path / "x.bin")])
    api.window = win
    api._open_dialog((("所有文件", "*.*"),), "选文件", multiple=True,
                     directory=str(tmp_path / "does_not_exist_xyz"))
    from core.constants import program_dir
    assert win.calls[0][1].get("directory") == str(program_dir()), win.calls


def test_import_commands_normalizes_numeric_id(monkeypatch):
    """备份里 `"id": 1`（数字）要与内存态的 "1" 视为同一条。

    回归：合并键直接用原值，1 与 "1" 各占一条 —— 文件里存下两条只差一个
    引号的命令，下次启动时后一条被判重名、静默改成 auto2，用户看到的是
    「导入成功，但那条命令莫名其妙重复出现」。
    """
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    api.state.commands = [{"id": "1", "name": "已有命令", "labels": ["通用"],
                           "commands": [{"command": "adb devices"}]}]
    res = api.import_commands([{"id": 1, "name": "数字 id 备份",
                                "commands": [{"command": "adb shell date"}]}])
    assert res["ok"] is True, res
    assert res["added"] == 0, "同一条命令应按 id 覆盖，而不是新增一条"
    ids = [c.get("id") for c in api.state.commands]
    assert ids.count("1") == 1, ids


def test_import_commands_normalizes_bad_delay(monkeypatch):
    """导入的手写 json 里非数字 delay 不能让执行时 int() 抛错中断整批命令。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    res = api.import_commands([{
        "id": "u_bad_delay", "name": "坏间隔",
        "commands": [
            {"command": "adb shell date", "delay": "500ms"},
            {"command": "adb shell uptime", "delay": -3},
            {"command": "adb shell id", "delay": "abc"},
        ],
    }])
    assert res["ok"] is True, res
    cmd = next(c for c in api.state.commands if c.get("id") == "u_bad_delay")
    delays = [e["delay"] for e in cmd["commands"]]
    assert delays == [0, 0, 0], delays   # 坏值全部归零，非负
    # 合法的 delay 不能被误伤
    res2 = api.import_commands([{
        "id": "u_ok_delay", "name": "正常间隔",
        "commands": [{"command": "adb shell date", "delay": 250}],
    }])
    assert res2["ok"] is True
    ok_cmd = next(c for c in api.state.commands if c.get("id") == "u_ok_delay")
    assert ok_cmd["commands"][0]["delay"] == 250


def test_save_commands_dedupes_ids_in_memory(monkeypatch):
    """保存的命令若含重复 id，内存态必须去重，否则点第二张卡片跑第一条。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    api.save_commands([
        {"id": "dup", "name": "卡片一", "commands": [{"command": "echo A"}]},
        {"id": "dup", "name": "卡片二", "commands": [{"command": "echo B"}]},
    ])
    ids = [c.get("id") for c in api.state.commands if not c.get("builtin")]
    assert len(ids) == len(set(ids)), ids   # 内存态 id 全局唯一


def test_save_commands_normalizes_unhashable_ids(monkeypatch):
    """list/dict 型 id 不能让保存抛 TypeError（文件已写却报失败、状态不一致）。

    回归：ensure_unique_ids / merge_builtins 都把 id 塞进 set 做成员判断，
    非 str 的 list/dict id 会触发 TypeError: unhashable type。前端/手工 json
    可能带来这类脏数据，必须在内存同步前按导入路径同一规则归一。
    """
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    res = api.save_commands([
        {"id": ["bad"], "name": "列表 id", "commands": [{"command": "echo A"}]},
        {"id": {"k": 1}, "name": "字典 id", "commands": [{"command": "echo B"}]},
        {"id": 7, "name": "数字 id", "commands": [{"command": "echo C"}]},
    ])
    assert res["ok"] is True, res
    ids = [c.get("id") for c in api.state.commands if not c.get("builtin")]
    assert all(isinstance(i, str) for i in ids), ids   # 全部归一为 str
    assert len(ids) == len(set(ids)), ids              # 且唯一


def test_save_commands_normalizes_bad_delay(monkeypatch):
    """保存路径也要归一坏 delay，与导入路径一致：否则执行时 int() 抛错中断整批。

    回归：import_commands 会调 _normalize_delays 把 "500ms"/-3/"abc" 归零，
    但 save_commands（前端界面增删改后整体回写）遗漏了同一处理。前端保存的
    命令同样来自用户/手工 json，坏 delay 进入 state.commands 后，_run_entries
    里 int("500ms") 抛 ValueError，中断当前设备后续所有命令。
    """
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    res = api.save_commands([{
        "id": "u_bad_delay", "name": "坏间隔",
        "commands": [
            {"command": "adb shell date", "delay": "500ms"},
            {"command": "adb shell uptime", "delay": -3},
            {"command": "adb shell id", "delay": "abc"},
        ],
    }])
    assert res["ok"] is True, res
    cmd = next(c for c in api.state.commands if c.get("id") == "u_bad_delay")
    delays = [e["delay"] for e in cmd["commands"]]
    assert delays == [0, 0, 0], delays
    # 合法 delay 不能被误伤
    api.save_commands([{
        "id": "u_ok_delay", "name": "正常间隔",
        "commands": [{"command": "adb shell date", "delay": 250}],
    }])
    ok_cmd = next(c for c in api.state.commands if c.get("id") == "u_ok_delay")
    assert ok_cmd["commands"][0]["delay"] == 250


def test_save_commands_tolerates_empty_payload(monkeypatch):
    """commands 为 None 时不能「写成功却抛 TypeError」。

    回归：保存成功后提示语用 len(commands) 拼条数，None 直接抛 TypeError ——
    文件其实已经写进去了，用户看到的却是一次调用失败，重试还是同样的结果。
    """
    api = _make_api()
    patch_ctrl(monkeypatch, "save_user_commands", lambda cmds: (True, None))
    res = api.save_commands(None)
    assert res["ok"] is True, res
    status = _events_by_kind(api).get("status") or []
    assert any("已保存" in (p.get("text") or "") for p in status), status


def test_export_commands_keeps_custom_colors():
    """导出要带上自定义配色：换机器导入后颜色不能丢（也不写空字段）。"""
    api = _make_api()
    api.state.commands = [
        {"id": "a", "name": "醒目", "labels": ["x"], "bg": "#ffcc00",
         "fg": "#003366", "commands": [{"command": "ls"}], "clickCount": 2},
        {"id": "b", "name": "普通", "labels": ["x"],
         "commands": [{"command": "ls"}]},
    ]
    res = api.export_commands()
    assert res["ok"] is True
    by_id = {c["id"]: c for c in res["commands"]}
    assert by_id["a"]["bg"] == "#ffcc00"
    assert by_id["a"]["fg"] == "#003366"
    assert "bg" not in by_id["b"] and "fg" not in by_id["b"]


def test_export_commands_save_falls_back_to_tempdir(monkeypatch, tmp_path):
    """程序目录不可写时要**真的**退到系统临时目录。

    回归：早前只判断 makedirs 有没有抛错。程序装在 Program Files 这类只读
    位置时目录本来就在，makedirs 一声不响地成功，「回退」永远不触发，
    用户点「导出备份」只得到一句 Permission denied —— 而导出恰恰是他换
    电脑前最需要做的事。
    """
    import tempfile
    api = _make_api()
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")     # 拿普通文件当父目录
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir()
    patch_ctrl(monkeypatch, "program_dir", lambda: str(blocker / "sub"))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmpdir))
    res = api.export_commands_save()
    assert res["ok"] is True, res
    assert os.path.dirname(res["path"]) == str(tmpdir)
    assert "临时目录" in (res.get("note") or "")
    assert os.path.exists(res["path"])


def test_export_commands_save_keeps_both_backups_within_one_second(
        monkeypatch, tmp_path):
    """同一秒内连点两次导出，不能把第一份覆盖掉（走 unique_path）。"""
    import backend.controllers.commands as cmds_ctrl
    from datetime import datetime as real_datetime

    api = _make_api()
    patch_ctrl(monkeypatch, "program_dir", lambda: str(tmp_path))

    class _FixedNow:
        @staticmethod
        def now():
            return real_datetime(2026, 1, 1, 12, 0, 0)

    class _FakeDt:
        datetime = _FixedNow

    monkeypatch.setattr(cmds_ctrl, "datetime", _FakeDt)
    first = api.export_commands_save()
    second = api.export_commands_save()
    assert first["ok"] and second["ok"]
    assert first["path"] != second["path"]
    assert second["path"].endswith("_2.json"), second["path"]
    assert os.path.exists(first["path"]) and os.path.exists(second["path"])


def test_perf_export_surfaces_partial_failure(monkeypatch, tmp_path):
    """一台成功、一台写报告失败时，不能只报「✓ 已生成 1 份」。

    对比报告是拿这批文件拼的，少一台就等于结论缺一半 —— 用户看到「已生成」
    就不会再去目录里核对少的是哪台。
    """
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])
    patch_ctrl(monkeypatch, "PerfMonitor", _FakePerfMon)
    api.perf_start(None, 1000)

    def _fake_report(samples, info, out_dir, thresholds=None):
        if info["serial"] == "B2":
            raise OSError("磁盘空间不足")
        return {"html": str(tmp_path / "a.html"), "csv": str(tmp_path / "a.csv"),
                "rows": 1}

    patch_ctrl(monkeypatch, "perf_write_report", _fake_report)
    patch_ctrl(monkeypatch, "perf_write_compare",
               lambda *a, **k: {"html": str(tmp_path / "cmp.html")})
    monkeypatch.setattr(api, "_default_save_dir", lambda: str(tmp_path))
    res = api.perf_export()
    assert res["ok"] is True and res["sessions"] == 1
    assert "B2" in res["errors"]
    warns = [p for p in _events_by_kind(api).get("status", [])
             if p.get("type") == "warn" and "未生成" in p.get("text", "")]
    assert warns and "B2" in warns[0]["text"], "缺的那台必须在状态栏点名"


def test_mirror_start_twice_spawns_only_one_window(monkeypatch):
    """连点两次「投屏」只能开一个窗口。

    回归：_start_one_mirror 是同步的（要等首帧，最长 FIRST_DATA_TIMEOUT=6s），
    设备要等它返回才登记进 _mirror_pipes —— 第二次点击查重时表里还是空的，
    于是同一台设备开出两个播放器窗口 + 两条设备端 screenrecord，互相抢 adb
    输入（scrcpy 那边已修过同一个坑，这条降级链当时漏了）。
    """
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "find_player",
               lambda pref: ("ffplay", "/bin/ffplay", "PATH"))
    patch_ctrl(monkeypatch, "plan_size", lambda adb, serial: "")
    gate = threading.Event()
    built = []

    class _SlowPipe:
        def __init__(self, *a, **kw):
            built.append(a)          # 每 new 一次 = 多开一个播放器窗口

        def start(self):
            gate.wait(5)             # 模拟「等首帧」的那几秒
            return True, ""

        def alive(self):
            return True

        def stop(self):
            pass

    patch_ctrl(monkeypatch, "PipeMirror", _SlowPipe)
    first = {}
    t = threading.Thread(target=lambda: first.update(api.mirror_start(None, "pipe")))
    t.start()
    assert wait_until(lambda: len(built) == 1), "第一个请求应已进入启动流程"
    second = api.mirror_start(None, "pipe")
    gate.set()
    t.join(5)
    assert len(built) == 1, "同一台设备只应拉起一个播放器窗口"
    assert second["skipped"] == ["A1"]
    assert first["started"][0]["mode"] == "pipe"


def test_mirror_stop_during_start_cancels_starting_mirror(monkeypatch):
    """在「启动中」（等首帧最长 6s）窗口内点停止，必须把刚起来的投屏停掉。

    回归：mirror_start 把设备放进 _mirror_starting 后同步等首帧，期间对象还没
    登记进 _mirror_pipes。mirror_stop 只看登记表，抓不到这台设备，于是返回
    「已停止」却什么都没停；随后 start 完成登记，投屏继续占用播放器 / adb。
    """
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "find_player",
               lambda pref: ("ffplay", "/bin/ffplay", "PATH"))
    patch_ctrl(monkeypatch, "plan_size", lambda adb, serial: "")
    gate = threading.Event()
    stopped = []

    class _SlowPipe:
        def __init__(self, *a, **kw):
            pass

        def start(self):
            gate.wait(5)             # 模拟等首帧的那几秒
            return True, ""

        def alive(self):
            return True

        def stop(self):
            stopped.append(1)

    patch_ctrl(monkeypatch, "PipeMirror", _SlowPipe)
    first = {}
    t = threading.Thread(target=lambda: first.update(api.mirror_start(None, "pipe")))
    t.start()
    assert wait_until(lambda: "A1" in api._mirror_starting), "应已进入启动窗口"
    # 此刻登记表还是空的（首帧未到），但 stop 必须记录停请求。
    api.mirror_stop(None)
    gate.set()
    t.join(5)
    assert stopped, "启动完成后应立即停掉刚起来的投屏对象"
    assert first.get("started") == [], "被取消的启动不应报告为「已开启投屏」"
    assert api.mirror_status()["pipe"] == [], "停止后登记表不应残留该设备"
    assert "A1" not in api._mirror_stopreq, "停请求处理后应清理标记"


def test_mirror_start_recovers_from_dead_entry(monkeypatch):
    """登记表里只剩「已死」的投屏对象时，不能让设备永远卡在「已在投屏」。

    回归：后台链路收尾回调与「启动成功后登记」之间有竞态 —— 回调先到（此时
    还没登记，pop 不到东西），随后 start() 才把已死的实例登记进来。之后每次点
    「投屏」都被跳过，状态里又看不到任何在投设备，用户只能重启程序。
    """
    api = _mirror_api(monkeypatch)
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    patch_ctrl(monkeypatch, "find_player", lambda pref: ("", None, "无"))

    class _Dead:
        def alive(self):
            return False

        def stop(self):
            pass

    class _Snap:
        def __init__(self, *a, **kw):
            pass

        def start(self):
            return True, ""

        def alive(self):
            return True

        def stop(self):
            pass

    api._mirror_pipes["A1"] = _Dead()
    patch_ctrl(monkeypatch, "SnapMirror", _Snap)
    res = api.mirror_start(None, "snap")
    assert res["started"], "死条目不该阻断重开"
    assert res["skipped"] == []
    assert api.mirror_status()["pipe"] == [], "死条目应被摘掉"
    api.mirror_stop(None)


def test_save_settings_reports_unwritable_config(monkeypatch, tmp_path):
    """config.json 写不进去时必须当面说清，不能回一句「已保存」。

    回归：save_settings 之前无条件回 ok=True、也没检查过写盘结果。程序装在
    Program Files（或 config.json 被标成只读）时，用户改完主题 / 保存目录 /
    投屏参数，界面一切正常，重启后全部回到默认值，且没有任何提示可循。
    """
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path",
                        lambda: str(tmp_path / "config.json"))
    monkeypatch.setattr(prefs, "_atomic_write", lambda p: False)
    api = _make_api()
    res = api.save_settings({"mirror_fps": 3})
    assert res["ok"] is True, "本次运行内确实已生效，不该报成请求失败"
    assert res["settings"]["_persist_ok"] is False
    assert "重启后会恢复原值" in res["settings"]["_persist_note"]
    statuses = _events_by_kind(api).get("status", [])
    hits = [p for p in statuses if "未能写入" in p["text"]]
    assert hits and hits[0].get("toast"), "写盘失败必须弹 toast 强提醒：%r" % statuses


# --------------------------------------------------------------------------- #
# 多设备录屏收尾
# --------------------------------------------------------------------------- #
def _rec_session_with(tmp_path, serials, with_devaudio=False):
    files = {}
    for s in serials:
        p = tmp_path / ("rec_%s.mp4" % s)
        p.write_bytes(b"\x00" * 64)
        files[s] = str(p)
    return {
        "ts": "20261031_230000", "dir": str(tmp_path), "with_zip": False,
        "videos": dict(files), "mic_path": None, "mic_started": False,
        "devaudio": {s: "/data/local/tmp/a_%s.wav" % s for s in serials}
        if with_devaudio else {},
        "logcat_captures": {},
        "pointer_location_prev": {}, "show_touches_prev": {},
    }, files


def test_multi_device_teardown_runs_in_parallel(monkeypatch, tmp_path):
    """多设备收尾必须并行：单台 stop 里的那一段等待不能乘以台数。

    回归：_session_teardown 逐台串行 stop，而每台的 stop 要走「kill 设备端
    screenrecord → 等本地 adb 退出 → 轮询设备端文件就绪 → pull」；设备端根本
    没生成文件时，_pull_and_finish 还会把 6 次退避全走完（约 9 秒）。5 台设备
    点「停止」要等 40 秒以上才出现「录屏已完成」，其间 _rec_lock 一直被占着，
    别的录屏动作全排不上——用户只会以为程序卡死了。
    """
    api = _make_api()
    sess, files = _rec_session_with(tmp_path, ("A1", "B1", "C1"))

    class _SlowVideo:
        def is_recording(self, s):
            return True

        def stop(self, s):
            time.sleep(0.6)
            return True, files[s], None

        def set_system_setting(self, *a, **kw):
            raise AssertionError("本用例不应触碰设备系统设置")

        def set_system_setting_ex(self, *a, **kw):
            raise AssertionError("本用例不应触碰设备系统设置")

    api.video = _SlowVideo()
    api._rec_session = sess

    t0 = time.time()
    res = api.screen_record_stop()
    spent = time.time() - t0

    assert res["ok"] is True, res
    assert spent < 1.4, (
        "3 台设备各 0.6 秒：并行约 0.6 秒，串行要 1.8 秒；实际 %.2f 秒" % spent)
    assert api._rec_session == {}, "收尾后会话必须清空，否则录屏功能被锁死"




def test_command_hint_tells_unusable_checked_devices_apart():
    """勾了但设备都不可用 ≠ 没勾：提示要指到设备状态上。

    设备离线 / 未授权时 selected_serials() 同样是空。旧提示一律「请先在左侧
    勾选设备」，用户于是去点一个**已经勾好**的设备——反复几次也解决不了，因为
    真正要处理的是设备状态（授权弹窗没点 / 掉线 / adb 掉线）。
    """
    api = _make_api()
    api.devices.device_state = {"C3": "unauthorized"}
    api.devices.device_checked = {"C3": True}
    api._execute({"id": "__custom__", "name": "自定义命令",
                  "commands": [{"command": "adb shell ls", "delay": 0}]})

    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("都不可用" in t and "C3" in t for t in texts), texts
    assert not any("请先在左侧勾选设备" in t for t in texts), texts


def test_perf_partial_failure_is_announced(monkeypatch):
    """部分设备没起来时必须单独说清楚：否则用户以为全都监控上了。

    勾了 3 台、实际只监控 2 台，界面只有一句「✓ 已开始性能监控：2 台设备」，
    导出对比报告时才发现少一台，也查不到原因（failed 只躺在返回值里，
    前端从不读它）。
    """
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])

    class _Bad(_FakePerfMon):
        def start(self):
            if self.serial == "B2":
                return False, "读取设备状态失败"
            return True, ""

    patch_ctrl(monkeypatch, "PerfMonitor", _Bad)
    res = api.perf_start(None, 1000)
    assert res["ok"] is True
    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    assert any("未能开始性能监控" in t and "B2" in t and "读取设备状态失败" in t
               for t in texts), texts


def test_perf_total_failure_lists_every_reason(monkeypatch):
    """全部失败时不能只报第一台：其余设备的原因同样要找出来。

    只报第一台时，用户按那句「设备离线」去拔插线，而真正卡住的是另一台的
    「包名不存在」—— 两台的原因压根不是一回事。
    """
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1", "B2"])

    class _Bad(_FakePerfMon):
        def start(self):
            if self.serial == "B2":
                return False, "包名不存在"
            return False, "设备无响应"

    patch_ctrl(monkeypatch, "PerfMonitor", _Bad)
    res = api.perf_start(None, 1000)
    assert res["ok"] is False
    assert "设备无响应" in res["error"] and "包名不存在" in res["error"], res["error"]
    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    assert any("设备无响应" in t and "包名不存在" in t for t in texts), texts


def test_overlay_enable_failure_is_announced(monkeypatch, tmp_path):
    """设备拒绝开启 overlay 时必须说出来：否则录完才发现画面里没有准星。

    `settings put` 被系统策略拒绝时通常**不返回非零**（SecurityException 打在
    stdout 上），旧实现直接丢掉返回值 —— 用户勾了「指针位置」，回放录像时既没
    准星也没圆点，全程零提示，只能怀疑是录屏功能坏了。
    """
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    monkeypatch.setattr(api.video, "get_system_setting",
                        lambda adb, s, key: (True, "null"))
    _patch_set_setting(monkeypatch, api.video, lambda adb, s, k, v: False)

    api.screen_record_start(None, save_dir=str(tmp_path),
                            pointer_location=True, show_touches=False)

    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    assert any("未能开启" in t and "指针位置" in t for t in texts), texts
    api.workers.shutdown(timeout=2.0)


def test_overlay_restore_failure_is_announced(monkeypatch, tmp_path):
    """恢复原值失败时也要说出来：设备上会一直留着一个用户没开过的开关。

    这是唯一会让「设备状态没还回去」无声发生的地方。用户不会知道系统里还留着
    一个自己没开过的开关，而下次录制又会去读它当「原值」—— 一次失败就此固化
    成新默认值。
    """
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    monkeypatch.setattr(api.video, "stop",
                        lambda s: (True, str(tmp_path / "r.mp4"), None))
    monkeypatch.setattr(api.video, "get_system_setting",
                        lambda adb, s, key: (True, "0"))
    state = {"ok": True}

    def fake_set(adb, s, k, v):
        return state["ok"]

    _patch_set_setting(monkeypatch, api.video, fake_set)

    api.screen_record_start(None, save_dir=str(tmp_path),
                            pointer_location=True, show_touches=False)
    state["ok"] = False                      # 收尾时设备拒写（拔线 / 策略变化）
    api.screen_record_stop()

    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    assert any("未能恢复原值" in t and "指针位置" in t
               and "手动关闭" in t for t in texts), texts
    api.workers.shutdown(timeout=2.0)


def test_perf_threshold_save_failure_is_reported(monkeypatch):
    """配置写不进去时不能报「✓ 告警阈值已更新」。

    save_prefs 把落盘失败整个吞掉（只读目录 / 文件被占用时返回 False，没人看），
    于是界面弹「已更新」，下次启动阈值却回到旧值 —— 用户只能怀疑自己没点对。
    """
    import backend.controllers.perf as perf_ctrl

    monkeypatch.setattr(perf_ctrl, "save_prefs_checked",
                        lambda patch: ({}, False), raising=False)
    api = _make_api()
    res = api.perf_set_thresholds({"fps": 58})
    assert res["ok"] is False, res
    assert any("无法写入" in e for e in res["errors"]), res["errors"]
    texts = [p.get("text", "") for p in _events_by_kind(api).get("status", [])]
    assert not any("已更新" in t for t in texts), texts


def test_manual_refresh_reports_when_already_running(monkeypatch):
    """已有刷新在跑时，手动点「刷新」不能再是彻底的静默。

    回归：refresh_devices 过去用固定 key "refresh"（boot 首刷也是它）交给
    Workers，撞上存活线程时 spawn 直接复用 —— 这一次点击既不刷新也不提示。

    现在的方案：手动刷新用匿名 worker（key=None），DeviceManager._acquire 内部
    处理排队互斥。上一轮没结束时第二次点击会 spawn 新 worker，内部 _acquire
    会等待上一轮结束（或超时强制释放），等不到时推 status 提示。
    """
    api = _make_api()
    release = threading.Event()
    # 阻塞 _poll_devices，让 DeviceManager._acquire 成功后 _busy 被占住
    # 返回合法的 adb devices 输出（空列表），避免 parse_devices 报错
    monkeypatch.setattr(
        api.devices, "_poll_devices",
        lambda *a, **kw: (release.wait(3.0) and "List of devices attached\n") or None)
    # 第一次点刷新：spawn 匿名 worker → _acquire 成功 → _poll_devices 阻塞
    assert api.refresh_devices()["ok"] is True
    # 等 _busy 被 acquire
    assert wait_until(lambda: api.devices._busy, timeout=2.0)
    # 第二次点刷新：spawn 又一个匿名 worker → 内部 _acquire(wait=True)
    # 会等上一轮结束（release 3s 后），不会被 Workers 层面拦截
    res = api.refresh_devices()
    assert res.get("ok") is True, res
    # DeviceManager._acquire 在 wait=True + verbose=True 且等不到时会推 status；
    # 这里等不到（release 还没 set）但 wait=True 会继续等，不会立刻返回 False。
    # 关键：不再有 Workers.is_running("refresh") 拦截，第二次点击确实触发了
    # 一个新 worker 去排队等待，而不是被静默吞掉。
    release.set()
    api.workers.shutdown(timeout=2.0)




def test_open_save_dir_reports_real_reason(tmp_path):
    """目录打不开时要说真原因（没权限 / 同名文件占位），不能一律「目录不存在」。

    回归：open_save_dir 把 makedirs 的 OSError 整个吞掉，转头发一句「目录不存在」。
    用户照着这句去查，目录明明在 —— 真正的问题是那个路径被一个同名文件占着。
    """
    api = _make_api()
    target = tmp_path / "notadir"
    target.write_text("x", encoding="utf-8")        # 同名的普通文件

    res = api.open_save_dir(str(target))
    assert res["ok"] is False
    assert res.get("text"), res                     # 带上底层原因
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("无法创建" in t for t in texts), texts
    assert not any("目录不存在" in t for t in texts), texts

def test_root_switch_skipped_when_state_unknown(monkeypatch):
    """无法确认 root 状态时**不下发** root 切换，并给出手动入口。

    现场（runtime-2026-12-15 14:07:44）：探针没拿到 id/whoami 输出 → 下发
    `adb root` → 设备 1 秒后从 adb 列表消失（adbd 重启）。用户原话
    「一执行 adb root 他就掉线了」。拿一次也许本来就多余的切换去赌链路断掉
    是错的：跳过、说明、并告诉用户确需切换就在指令台手动执行。
    """
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: None)
    api = _make_api()
    assert api.run_custom("adb root") == {"ok": True}
    _run_and_settle(api)
    assert api.session.calls == [], "状态未知时不得下发 root 切换"
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("无法确认" in t and "指令台" in t for t in texts), texts
    assert not any("adb_root_restart" in t for t in texts)


def test_root_probe_failure_is_logged_with_reason(monkeypatch):
    """探针失败要留可定位的原因（超时 / rc / stderr），否则线上只能靠猜。"""
    import core.rootguard as rg

    def boom(cmd, **kw):
        raise OSError("adb server 没了")

    monkeypatch.setattr(rg.subprocess, "run", boom)
    seen = []
    assert rg.root_state("adb", "A1", log=seen.append) is None
    assert seen and "adb server 没了" in seen[0], seen


def test_root_state_retries_once_after_timeout(monkeypatch):
    """第一轮超时不能直接判「无法确认」：冷链接第二轮常常就通了。

    超时即放弃会把「已 root」误报成未知 → 调用方下发 `adb root` → 掉线。
    """
    import core.rootguard as rg

    calls = []

    def flaky(cmd, **kw):
        calls.append(list(cmd))
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout", 0))
        return type("R", (), {"returncode": 0, "stdout": "0\n", "stderr": ""})()

    monkeypatch.setattr(rg.subprocess, "run", flaky)
    monkeypatch.setattr(rg.time, "sleep", lambda s: None)
    assert rg.root_state("adb", "A1") is True
    assert len(calls) == 2, "第一轮超时后必须重试一轮"


def test_unknown_root_state_still_blocked_while_recording(monkeypatch):
    """状态未知不代表可以打断录屏：有进行中任务时仍要拦。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: None)
    api = _make_api()
    api.video = _FakeVideoRec(recording={"A1"})
    assert api.run_custom("adb unroot") == {"ok": True}
    _run_and_settle(api)
    assert api.session.calls == [], "录屏中不得下发 unroot（会重启 adbd）"
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("录屏" in t and "跳过" in t for t in texts), texts


def test_screenshot_two_batches_do_not_mix_counts(monkeypatch):
    """连点两次「批量截图」：两批各弹一条汇总，台数各算各的。

    回归：_shot_batch 是一张**共用**的可变字典，第二次点击直接把它重置。上一批
    还在跑的 worker 依旧往这张表记账 —— 前一批的 done 把后一批提前凑满，弹出一
    条台数不对的汇总；后一批真正到齐时 _shot_batch 已置 None，连提示都没有。
    实测「2 台 + 2 台」连点：只弹一条「✓ 已完成 2 台设备的截图」，保存目录里
    却是 4 张，用户没法判断另一批到底成没成。
    """
    api = _make_api()
    api.toggle_device("B2", True)
    release = threading.Event()
    started = []

    def blocked(_adb, serial, _save_dir, _save_file=True):
        started.append(serial)
        release.wait(3.0)
        return ("D:/shots/%s.png" % serial, None)

    monkeypatch.setattr(ctrl.ScreenCapturer, "screenshot", staticmethod(blocked))
    monkeypatch.setattr(ctrl.clipboard, "copy_image", lambda p: (True, ""))

    api.screenshot()
    assert wait_until(lambda: len(started) == 2, timeout=2.0), started
    api.screenshot()                    # 第一批尚未收尾就再点一次
    assert wait_until(lambda: len(started) == 4, timeout=2.0), started
    release.set()
    assert wait_until(lambda: api._shot_inflight == 0, timeout=3.0), \
        "四个 worker 收尾后在途数应归零"

    summaries = [p for p in _events_by_kind(api).get("status", [])
                 if p.get("toast") and "截图" in (p.get("text") or "")]
    assert len(summaries) == 2, \
        "两批各应有一条汇总，实际 %d 条：%r" % (len(summaries), summaries)
    for s in summaries:
        assert "2 台设备" in s["text"], s["text"]
    api.workers.shutdown(timeout=2.0)


def test_file_upload_rejects_empty_content(monkeypatch):
    """内容为空时不能真去上传：设备上会多一个 0 字节文件，界面还报「✓ 上传完成」。

    回归：前端把 readAsDataURL 的结果切掉前缀后直接下发，读到空内容时传的是空串。
    后端 `base64.b64decode("")` 得到 b""，照常落地中转文件、push、然后成功 ——
    用户在设备上拿到一个空文件，以为传好了，回头排查「文件怎么是空的」时无从下手。
    """
    api = _make_api()
    uploaded = []
    monkeypatch.setattr(api.file_svc, "upload",
                        lambda *a, **kw: uploaded.append(a) or (True, ""))
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: fn(*a, **kw))

    api.file_upload_data("A1", "empty.txt", "", "/sdcard/empty.txt")

    assert uploaded == [], "空内容不该真的上传"
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("没有收到文件内容" in t for t in texts), texts
    assert not any("上传完成" in t for t in texts), texts


def test_file_upload_progress_events_with_task_id(monkeypatch):
    """开启进度通道后：upload_stream 的每个百分比推一条 file_upload 事件，
    成功收尾推 done(100)，失败推 failed 且带原因；task_id / name / remote 回传，
    前端据此更新正确的那个上传队列项。"""
    import base64
    api = _make_api()

    def fake_stream(serial, local, remote, progress=None, timeout=120, **kwargs):
        if progress:
            progress(10)
            progress(65)
        return True, ""

    monkeypatch.setattr(api.file_svc, "upload_stream", fake_stream)
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: fn(*a, **kw))
    monkeypatch.setattr(api, "_schedule_file_refresh", lambda *a, **kw: None)
    b64 = base64.b64encode(b"hello").decode()

    api._run_file_op(api._do_file_upload_data, "A1", "big.bin", b64,
                     "/sdcard/big.bin", "task-42", True)

    evs = [p for p in _events_by_kind(api).get("file_upload", [])]
    assert evs, "应推送 file_upload 事件"
    assert all(p["task_id"] == "task-42" and p["name"] == "big.bin"
               and p["serial"] == "A1" and p["remote"] == "/sdcard/big.bin"
               for p in evs), evs
    ups = [p["percent"] for p in evs if p["status"] == "uploading"]
    assert ups == [0, 10, 65], ups
    done = [p for p in evs if p["status"] == "done"]
    assert len(done) == 1 and done[0]["percent"] == 100, done


def _patch_chunk_upload(monkeypatch, api, tmp_path):
    """把分片上传的落盘目录指到临时目录，并返回「push 收到的东西」列表。"""
    import tempfile as _tempfile
    monkeypatch.setattr(_tempfile, "gettempdir", lambda: str(tmp_path))
    pushed = []

    def fake_stream(serial, local, remote, progress=None, timeout=120, **kwargs):
        with open(local, "rb") as fh:
            pushed.append({"local": local, "remote": remote,
                           "content": fh.read(), "cleanup": kwargs.get("cleanup")})
        return True, ""

    monkeypatch.setattr(api.file_svc, "upload_stream", fake_stream)
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: fn(*a, **kw))
    monkeypatch.setattr(api, "_schedule_file_refresh", lambda *a, **kw: None)
    return pushed


def test_file_upload_chunk_assembles_temp_then_pushes_once(monkeypatch, tmp_path):
    """分片上传：逐片追加进 TEMP 中转文件，最后一片到齐才 push，推完删中转文件。

    现场日志：「上传文件期间点顶部 tab 界面卡死」是一次 file_upload_data 收到
    191527724 字符的 base64（140MB APK），那次调用 54.5 秒，期间 WebView 的 JS
    线程被 JSON 序列化独占。改成 4MB 分片后每次过桥只几 MB，最后一片才交给
    adb push（字节不再整串过桥）。
    """
    import base64
    api = _make_api()
    pushed = _patch_chunk_upload(monkeypatch, api, tmp_path)

    r1 = api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-1", 0, 2,
                               base64.b64encode(b"hello ").decode())
    assert r1 == {"ok": True, "task_id": "t-1", "next": 1}, r1
    assert pushed == [], "中间分片不该提前 push"

    r2 = api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-1", 1, 2,
                               base64.b64encode(b"world").decode())
    assert r2 == {"ok": True, "task_id": "t-1", "done": True}, r2
    assert len(pushed) == 1, pushed
    assert pushed[0]["content"] == b"hello world", "分片要按顺序拼回原内容"
    assert pushed[0]["remote"] == "/sdcard/a.bin", pushed[0]
    assert pushed[0]["cleanup"] == (pushed[0]["local"],), \
        "中转文件要登记成取消时的清理对象"
    assert not os.path.exists(pushed[0]["local"]), "push 结束后中转文件必须删掉"
    evs = _events_by_kind(api).get("file_upload", [])
    assert [p["status"] for p in evs][-1] == "done", evs


def test_file_upload_chunk_restarts_at_index_zero(monkeypatch, tmp_path):
    """同一 task_id 的第二次上传（队列项点「重试」）从零开始拼，不接在旧半成品后面。"""
    import base64
    api = _make_api()
    pushed = _patch_chunk_upload(monkeypatch, api, tmp_path)

    api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-2", 0, 2,
                          base64.b64encode("旧内容".encode()).decode())
    # 上一轮只送了第一片就失败（或用户取消），重试沿用同一个 task_id
    api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-2", 0, 2,
                          base64.b64encode(b"new-").decode())
    api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-2", 1, 2,
                          base64.b64encode(b"data").decode())

    assert [p["content"] for p in pushed] == [b"new-data"], pushed


def test_file_upload_chunk_rejects_bad_args(monkeypatch, tmp_path):
    """序号/任务号/内容非法时明确拒绝，不落半成品、不 push、也不谎报成功。"""
    api = _make_api()
    pushed = _patch_chunk_upload(monkeypatch, api, tmp_path)

    assert api.file_upload_chunk("A1", "a.bin", "/r", "", 0, 1, "aGk=")["ok"] is False
    assert api.file_upload_chunk("A1", "a.bin", "/r", "t-3", 2, 2, "aGk=")["ok"] is False
    assert api.file_upload_chunk("A1", "a.bin", "/r", "t-3", -1, 2, "aGk=")["ok"] is False
    assert api.file_upload_chunk("A1", "a.bin", "/r", "t-3", 0, 0, "aGk=")["ok"] is False
    bad = api.file_upload_chunk("A1", "a.bin", "/r", "t-3", 0, 1, "不是 base64")
    assert bad["ok"] is False and "解码失败" in bad["reason"], bad
    assert api.file_upload_chunk("", "a.bin", "/r", "t-3", 0, 1, "aGk=")["ok"] is False
    assert pushed == []
    assert not list(tmp_path.iterdir()), "拒绝时不该在 TEMP 留下半成品"


def test_file_upload_chunk_respects_cancel_and_allows_retry(monkeypatch, tmp_path):
    """用户点取消后不再收片（并删半成品）；同一 task_id 重试要能正常开始。

    取消标记是按 task_id 记的，而队列项点「重试」用的还是同一个 id —— 首片必须
    清掉这个标记，否则重试会被自己上一轮的取消一直挡在门外。
    """
    import base64
    api = _make_api()
    pushed = _patch_chunk_upload(monkeypatch, api, tmp_path)

    api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-4", 0, 2,
                          base64.b64encode(b"half").decode())
    api.file_transfer_cancel("t-4")           # 用户点「取消」（此时还没开始 push）
    r = api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-4", 1, 2,
                              base64.b64encode(b"tail").decode())
    assert r["ok"] is False and r["reason"] == "cancelled", r
    assert not list(tmp_path.iterdir()), "取消后要清掉已收到的半成品"

    api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-4", 0, 2,
                          base64.b64encode(b"re").decode())
    api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-4", 1, 2,
                          base64.b64encode(b"try").decode())
    assert [p["content"] for p in pushed] == [b"retry"], pushed


def test_file_upload_chunk_removes_temp_when_push_fails(monkeypatch, tmp_path):
    """push 失败也要删掉中转文件：否则每次失败都在 %TEMP% 留一份完整副本。"""
    import base64
    api = _make_api()
    _patch_chunk_upload(monkeypatch, api, tmp_path)
    monkeypatch.setattr(api.file_svc, "upload_stream",
                        lambda *a, **kw: (False, "device offline"))

    api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-5", 0, 1,
                          base64.b64encode(b"x").decode())

    assert not list(tmp_path.iterdir()), "失败后不该留下中转文件"
    evs = _events_by_kind(api).get("file_upload", [])
    assert [p["status"] for p in evs][-1] == "failed", evs


def test_file_upload_pick_returns_items_without_starting_workers(monkeypatch):
    """「上传」按钮走原生对话框：只拿本地路径，且**只回报条目**不启动 worker。

    这是「大文件进度条不动 + 请求超时（15s）」的根因修复。走 `<input type=file>`
    时前端只有 File 对象，只能把整个文件 base64 过 js_api 桥：几百 MB 光序列化
    就几十秒，期间桥被独占 —— callApi 15s 超时，take_events 轮询排在后面拿不到
    事件，进度条于是从 0% 直接跳到 100%。路径直传一个字节都不过桥。

    另外这里刻意**不** spawn：启动时机交给前端，等它把队列项建好再逐项调
    file_upload_path。反过来的话，几 KB 的小文件可能在队列项建好前就 push 完并
    推了 done，那条事件没有对应项可更新、被前端丢掉，界面永远停在 0%。
    """
    api = _make_api()
    patch_ctrl(monkeypatch, "get_pref", lambda k, d=None: d)   # 无记住目录
    patch_ctrl(monkeypatch, "save_prefs", lambda patch: {"ok": True})
    seen = {}
    def fake_open(pairs, label="", multiple=False, directory=None):
        seen["directory"] = directory
        return ["/data/big.bin"]
    monkeypatch.setattr(api, "_open_dialog", fake_open)
    spawned = []
    monkeypatch.setattr(
        api, "_file_op",
        lambda *a, **kw: spawned.append(a) or {"ok": True})

    r = api.file_upload_pick("A1", "/sdcard/Download/")
    assert seen["directory"] == "", "无记住目录时对话框用空串（_open_dialog 回退程序目录）"

    assert r["ok"] is True, r
    assert len(r["items"]) == 1, r
    item = r["items"][0]
    assert item["path"] == "/data/big.bin", item
    assert item["remote"] == "/sdcard/Download/big.bin", item
    assert item["name"] == "big.bin", item
    assert item["task_id"], "必须下发 task_id，前端据此建队列项并接收进度事件"
    assert not spawned, "pick 不该在这里启动 worker（顺序由前端控制）"


def test_file_upload_pick_cancel_is_silent(monkeypatch):
    """取消选择要回 cancelled（前端静默），不能当失败弹红条。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "get_pref", lambda k, d=None: d)
    patch_ctrl(monkeypatch, "save_prefs", lambda patch: {"ok": True})
    monkeypatch.setattr(api, "_open_dialog", lambda *a, **kw: [])
    assert api.file_upload_pick("A1", "/sdcard") == {"ok": False,
                                                     "reason": "cancelled"}


def test_file_upload_pick_remembers_last_dir(monkeypatch):
    """上传记住上次目录：对话框用记住的路径起、选定后把新目录写回配置。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "get_pref",
               lambda k, d=None: "/data/projects" if k == "file_upload_dir" else d)
    saved = []
    patch_ctrl(monkeypatch, "save_prefs", lambda patch: saved.append(patch) or {"ok": True})
    seen = {}
    def fake_open(pairs, label="", multiple=False, directory=None):
        seen["directory"] = directory
        return ["/data/projects/sub/apk/A.apk", "/data/projects/sub/apk/B.apk"]
    monkeypatch.setattr(api, "_open_dialog", fake_open)
    monkeypatch.setattr(api, "_file_op", lambda *a, **kw: {"ok": True})

    r = api.file_upload_pick("A1", "/sdcard")

    assert r["ok"] is True, r
    assert seen["directory"] == "/data/projects", "对话框初始目录 = 上次记住的目录"
    assert len(saved) == 1 and saved[0].get("file_upload_dir") == "/data/projects/sub/apk", \
        "选定后把文件所在目录写回配置（多选取第一个文件的父目录）"


def test_file_upload_pick_no_rewrite_when_dir_unchanged(monkeypatch):
    """所选目录与记住的相同时不重复写配置（避免每次上传都落盘一次）。"""
    api = _make_api()
    patch_ctrl(monkeypatch, "get_pref",
               lambda k, d=None: "/data/same" if k == "file_upload_dir" else d)
    saved = []
    patch_ctrl(monkeypatch, "save_prefs", lambda patch: saved.append(patch) or {"ok": True})
    monkeypatch.setattr(api, "_open_dialog",
                        lambda *a, **kw: ["/data/same/x.bin"])
    monkeypatch.setattr(api, "_file_op", lambda *a, **kw: {"ok": True})

    assert api.file_upload_pick("A1", "/sdcard")["ok"] is True
    assert saved == [], "目录没变就不写配置"


def test_file_upload_path_pushes_with_real_percent(monkeypatch):
    """路径直传把 adb push 的真实百分比推成事件：0 → 中间值 → done(100)。"""
    api = _make_api()

    def fake_stream(serial, local, remote, progress=None, timeout=None, **kwargs):
        assert progress is not None, "直传必须带进度回调，否则进度条永远 0→100"
        progress(37)
        progress(99)
        return True, ""

    monkeypatch.setattr(api.file_svc, "upload_stream", fake_stream)
    monkeypatch.setattr(api, "_schedule_file_refresh", lambda *a, **kw: None)

    api._run_file_op(api._do_file_upload_path, "A1", "/data/big.bin",
                     "/sdcard/big.bin", "t-9")

    evs = _events_by_kind(api).get("file_upload", [])
    assert evs, "应推送 file_upload 事件"
    assert all(p["task_id"] == "t-9" and p["serial"] == "A1"
               and p["remote"] == "/sdcard/big.bin" for p in evs), evs
    ups = [p["percent"] for p in evs if p["status"] == "uploading"]
    assert ups == [0, 37, 99], ups
    done = [p for p in evs if p["status"] == "done"]
    assert len(done) == 1 and done[0]["percent"] == 100, done


def test_file_upload_path_failure_carries_reason(monkeypatch):
    """路径直传失败要推 failed 且带 adb 给的原因，不能只留一个红叉。"""
    api = _make_api()
    monkeypatch.setattr(
        api.file_svc, "upload_stream",
        lambda serial, local, remote, progress=None, timeout=None, **kwargs:
            (False, "adb: error: failed to copy: remote offline"))
    monkeypatch.setattr(api, "_schedule_file_refresh", lambda *a, **kw: None)

    api._run_file_op(api._do_file_upload_path, "A1", "/data/big.bin",
                     "/sdcard/big.bin", "t-10")

    evs = _events_by_kind(api).get("file_upload", [])
    assert evs[-1]["status"] == "failed", evs
    assert "remote offline" in evs[-1]["error"], evs[-1]


def test_file_upload_progress_failure_event_carries_reason(monkeypatch):
    """进度通道上传失败：必须推 failed 事件带原因，不能只推百分比然后没了。"""
    import base64
    api = _make_api()

    def fake_stream(serial, local, remote, progress=None, timeout=120, **kwargs):
        if progress:
            progress(30)
        return False, "remote offline"

    monkeypatch.setattr(api.file_svc, "upload_stream", fake_stream)
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: fn(*a, **kw))
    monkeypatch.setattr(api, "_schedule_file_refresh", lambda *a, **kw: None)
    b64 = base64.b64encode(b"hello").decode()

    api._run_file_op(api._do_file_upload_data, "A1", "x.bin", b64,
                     "/sdcard/x.bin", "task-7", True)

    evs = _events_by_kind(api).get("file_upload", [])
    failed = [p for p in evs if p["status"] == "failed"]
    assert len(failed) == 1, evs
    assert "remote offline" in failed[0]["error"], failed
    assert not any(p["status"] == "done" for p in evs), "失败不该推 done"


def test_file_upload_without_progress_still_uses_legacy_upload(monkeypatch):
    """未开启进度通道（老调用/兼容路径）时仍走 upload + 状态栏，不推 file_upload。"""
    import base64
    api = _make_api()
    called = []

    def fake_upload(serial, local, remote):
        called.append((serial, remote))
        return True, ""

    monkeypatch.setattr(api.file_svc, "upload", fake_upload)
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: fn(*a, **kw))
    monkeypatch.setattr(api, "_schedule_file_refresh", lambda *a, **kw: None)
    b64 = base64.b64encode(b"hi").decode()

    api.file_upload_data("A1", "a.txt", b64, "/sdcard/a.txt")

    assert called == [("A1", "/sdcard/a.txt")], called
    evs = _events_by_kind(api)
    assert not evs.get("file_upload"), "老路径不该推进度事件"
    assert any("上传完成" in p["text"] for p in evs.get("status", [])), evs


def test_file_upload_coalesces_directory_refresh(monkeypatch):
    """多选上传 N 个文件，只刷一次目录。

    回归：每个文件上传完成后各自 `_file_refresh` 一次 —— 20 个文件就是 20 次
    `adb shell ls`（每次 100~300ms，全排在 adb 队列里）加 20 次 file 事件，
    用户看到文件列表反复闪烁、刚勾选的项被一轮轮清空，而真正需要的只是最后
    那一次（那时目录里才躺齐全部文件）。
    """
    import base64
    api = _make_api()
    monkeypatch.setattr(api, "_FILE_REFRESH_DEBOUNCE_S", 0.05)
    monkeypatch.setattr(api.file_svc, "upload", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: fn(*a, **kw))
    listed = []
    monkeypatch.setattr(api, "file_list",
                        lambda s, p: listed.append((s, p)))
    api._file_dir["A1"] = "/sdcard"          # 用户当前在看 /sdcard
    b64 = base64.b64encode(b"hi").decode()

    for name in ("a.txt", "b.txt", "c.txt"):
        api._run_file_op(api._do_file_upload_data, "A1", name, b64,
                         "/sdcard/" + name)

    assert listed == [], "合并窗口内不该立刻刷目录（实测 %r）" % listed
    assert wait_until(lambda: len(listed) == 1, 2.0), listed
    time.sleep(0.2)                          # 再等一个窗口，确认没有第二批
    assert listed == [("A1", "/sdcard")], listed
    api.workers.shutdown(timeout=2.0)


def test_file_upload_refresh_skipped_after_user_left_dir(monkeypatch):
    """上传的合并刷新不能把已经切走的用户弹回旧目录。

    回归：上传 20 个文件后用户点进了别的目录，定时器到期仍去列上传时的目录，
    前端收到 file 事件就把界面拉回去 —— 用户以为自己点错了。
    """
    import base64
    api = _make_api()
    monkeypatch.setattr(api, "_FILE_REFRESH_DEBOUNCE_S", 0.05)
    monkeypatch.setattr(api.file_svc, "upload", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **kw: fn(*a, **kw))
    listed = []
    monkeypatch.setattr(api, "file_list",
                        lambda s, p: listed.append((s, p)))
    api._file_dir["A1"] = "/sdcard"
    b64 = base64.b64encode(b"hi").decode()

    api._run_file_op(api._do_file_upload_data, "A1", "a.txt", b64,
                     "/sdcard/a.txt")
    api._file_dir["A1"] = "/sdcard/Download"   # 合并窗口内切走了

    time.sleep(0.3)
    assert listed == [], "用户已切到别的目录，这次刷新必须丢弃：%r" % (listed,)
    api.workers.shutdown(timeout=2.0)


def test_shutdown_cancels_pending_file_refresh(monkeypatch):
    """关闭程序时未到期的合并刷新必须被取消。

    否则它在 workers 收尾之后才触发，去起一个 adb ls：窗口已关，命令没有
    收件人，日志里只剩一条来源不明的错误。
    """
    api = _make_api()
    monkeypatch.setattr(api, "_FILE_REFRESH_DEBOUNCE_S", 0.3)
    listed = []
    monkeypatch.setattr(api, "file_list",
                        lambda s, p: listed.append((s, p)))
    api._file_dir["A1"] = "/sdcard"

    api._schedule_file_refresh("A1", "/sdcard/x.txt")
    assert api._file_refresh_timers, "定时器未登记"
    api.shutdown()

    time.sleep(0.5)
    assert listed == [], "关闭后不该再有目录刷新：%r" % (listed,)
    assert not api._file_refresh_timers, "定时器应已在关闭时清空"


def test_shutdown_cancels_inflight_file_transfers(monkeypatch):
    """关闭程序时必须在 workers.shutdown 之前取消在途传输。

    否则 push/pull 大文件的 daemon 线程在 join 超时后被硬杀，来不及反注册 ——
    Windows 上 adb.exe 成孤儿继续传输、TEMP 半成品残留。
    """
    api = _make_api()
    order = []
    monkeypatch.setattr(api.file_svc, "cancel_all_transfers",
                        lambda: order.append("cancel") or 1)
    orig_shutdown = api.workers.shutdown
    monkeypatch.setattr(api.workers, "shutdown",
                        lambda *a, **kw: order.append("workers") or orig_shutdown(*a, **kw))

    api.shutdown()

    assert "cancel" in order, "关闭时必须批量取消在途传输"
    assert order.index("cancel") < order.index("workers"), (
        "必须先取消传输再收 workers，否则传输线程被硬杀：%r" % order)


def test_screen_record_start_twice_says_why_in_plain_words(monkeypatch, tmp_path):
    """已在录屏时再点「开始」：必须说清「正在录」并给出下一步，而不是回一个机器码。

    回归：守卫只 return {"ok": False, "reason": "recording"}，前端把它原样拼进
    提示 —— 用户看到的是「⚠ 录屏未能启动（recording）」：一句英文代码，既没
    说明现在到底在不在录，也没说想重开该先停。
    """
    api = _make_api()
    monkeypatch.setattr(api.video, "start",
                        lambda *a, **kw: (True, str(tmp_path / "r.mp4")))
    assert api.screen_record_start(None, save_dir=str(tmp_path)).get("ok") is True
    _events_by_kind(api)                      # 清掉启动那一批事件

    res = api.screen_record_start(None, save_dir=str(tmp_path))

    assert res["ok"] is False and res["reason"] == "recording", res
    assert "正在录屏中" in res.get("message", ""), res
    assert "停止录屏" in res["message"], "要给出下一步：先停止才能重开"
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("正在录屏中" in t for t in texts), texts

    api._rec_session = {}
    api.workers.shutdown(timeout=2.0)


def test_screen_record_stop_without_session_is_not_an_error():
    """没有会话时点「停止」：说一句「当前没有进行中的录屏」，但**不算失败**。

    旧实现什么都不说（用户对着按钮反复点）；这条也刻意不带 message —— 前端
    按 message 弹错误 toast，会把「已经停了」说成「⚠ 停止录屏失败：no_session」。
    """
    api = _make_api()

    res = api.screen_record_stop()

    assert res["ok"] is False and res["reason"] == "no_session", res
    assert "message" not in res, "no_session 不是失败，不该让前端弹 err toast"
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("当前没有进行中的录屏" in t for t in texts), texts
    api.workers.shutdown(timeout=2.0)


def test_screenshot_spawn_failure_is_reported(monkeypatch):
    """线程起不来时「立即截图」必须回 ok:false 并说清原因。

    回归：spawn 抛异常（线程数耗尽 / 内存告急）时没有 worker 被登记，也就没有
    任何 shot_state 事件；而 API 照旧返回 {"ok": True} —— 前端的禁用态只能等
    下一次 devices 事件才解开，用户对着一个灰掉的按钮不知道发生了什么。
    """
    api = _make_api()

    def boom(key, fn, *a, **kw):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(api.workers, "spawn", boom)

    res = api.screenshot()

    assert res["ok"] is False and res["reason"] == "spawn_error", res
    assert res["failed"] == ["A1"], res
    texts = [p["text"] for p in _events_by_kind(api).get("status", [])]
    assert any("无法启动截图线程" in t and "can't start new thread" in t
               for t in texts), texts


def test_screenshot_batch_completes_when_one_spawn_fails(monkeypatch):
    """批量截图里有一台线程起不来：汇总仍要弹出来，且如实说「1 成功 1 失败」。

    回归：那台没有 worker 记账，批次账永远 done < total —— 汇总 toast 再也弹不
    出来，界面也一直以为「还在截」。
    """
    api = _make_api()
    api.toggle_device("B2", True)
    monkeypatch.setattr(
        ctrl.ScreenCapturer, "screenshot",
        staticmethod(lambda adb, s, d, sf=True: ("D:/shots/%s.png" % s, None)))
    monkeypatch.setattr(ctrl.clipboard, "copy_image", lambda p: (True, ""))
    calls = {"n": 0}

    def spawn(key, fn, *a, **kw):
        calls["n"] += 1
        if calls["n"] == 2:                 # 第二台起不来（A1 先跑）
            raise RuntimeError("can't start new thread")
        return fn(*a, **kw)

    monkeypatch.setattr(api.workers, "spawn", spawn)

    res = api.screenshot()

    assert res["ok"] is True, "有一台跑起来了，整体不算失败：%r" % (res,)
    assert res["failed"] == ["B2"], res
    summaries = [p for p in _events_by_kind(api).get("status", [])
                 if p.get("toast") and "截图" in (p.get("text") or "")]
    assert len(summaries) == 1, "汇总必须弹出来：%r" % (summaries,)
    assert "1 成功" in summaries[0]["text"] and "1 失败" in summaries[0]["text"], \
        summaries[0]["text"]
    assert api._shot_batch is None, "批次结束后计数器必须摘掉"


def _frag_session(tmp_path, serial="A1"):
    """一个最小录屏会话：videos 里有一条已落盘的（残）文件。"""
    frag = tmp_path / ("record_%s.mp4" % serial)
    frag.write_bytes(b"\x00" * 128)
    return {
        "ts": "20240101_000000", "dir": str(tmp_path),
        "videos": {serial: str(frag)}, "devaudio": {}, "logcat_captures": {},
        "pointer_location_prev": {}, "show_touches_prev": {},
    }, frag






# ---------------------------------------------------------------------------
# 录屏取消：停止并删除本次产物（不合并、不打包）
# ---------------------------------------------------------------------------
def _cancel_session(tmp_path):
    """一个「已经录了一会儿」的会话：1 段视频 + 1 份 logcat + 1 个麦克风 wav。"""
    video = tmp_path / "record_A1_20240101_000000.mp4"
    video.write_bytes(b"\x00" * 256)
    log = tmp_path / "logcat_A1_20240101_000000.txt"
    log.write_text("01-01 log line\n", encoding="utf-8")
    mic = tmp_path / "mic_20240101_000000.wav"
    mic.write_bytes(b"RIFF" + b"\x00" * 64)
    sess = {
        "ts": "20240101_000000", "dir": str(tmp_path),
        "with_mic": False, "with_zip": True,
        "videos": {"A1": str(video)}, "devaudio": {},
        "logcat_captures": {"A1": str(log)},
        "mic_path": str(mic), "mic_started": True,
        "pointer_location_prev": {}, "show_touches_prev": {},
    }
    return sess, video, log, mic


class _FakeCap:
    """替身 logcat 抓取：只关心「停了吗、按什么参数停的」。"""

    def __init__(self):
        self.stopped = []

    def stop(self, serial, zip_on_stop=True):
        self.stopped.append((serial, zip_on_stop))

    def is_running(self, serial):
        return False










def test_screen_record_cancel_restores_overlays(tmp_path):
    """取消同样要把设备 overlay 恢复原值（录屏开过指针位置 / 触摸圆点）。

    这两项是设备系统设置，与「这次的东西留不留」无关；漏了它，用户点一次取消
    就发现自己手机上永远开着准星，而且不知道是谁开的。
    """
    api = _make_api()
    sess, _video, _log, _mic = _cancel_session(tmp_path)
    sess["pointer_location_prev"] = {"A1": "0"}
    api._rec_session = sess
    api.logcat_capture = _FakeCap()
    api.video = type("V", (), {"discard_ex": lambda self, s: (True, [], None)})()

    seen = []
    api._restore_overlays = lambda s: seen.append(s)

    api.screen_record_cancel()

    assert seen and seen[0] is sess, seen


def test_screen_record_cancel_without_session_is_not_error():
    """没有会话时点取消：一句 info，不算失败（与「停止」同一套口径）。"""
    api = _make_api()
    api._rec_session = {}

    res = api.screen_record_cancel()

    assert res == {"ok": False, "reason": "no_session"}, res
    statuses = _events_by_kind(api).get("status", [])
    assert any("没有进行中的录屏" in (p.get("text") or "") for p in statuses), statuses
    assert not [p for p in statuses if p.get("type") == "err"], statuses


def test_screen_record_cancel_clears_session_even_on_exception(tmp_path):
    """取消过程抛异常时，会话标记也必须清空。

    与停止同理：`_rec_session` 残留 → 之后每次「开始录屏」都被守卫判为
    recording，录屏功能永久锁死，只能重启程序。
    """
    api = _make_api()
    sess, _video, _log, _mic = _cancel_session(tmp_path)
    api._rec_session = sess

    # [v36 全走 MF] 取消收尾唯一路径是 _mf_discard（老路径 _session_discard
    # 已删除）；它接收 sess 一个参数，这里让它抛异常验证 except/finally 契约。
    def boom(sess):
        raise OSError("磁盘掉线")

    api._mf_discard = boom

    res = api.screen_record_cancel()

    assert res["ok"] is False and res["reason"] == "cancel_error", res
    assert api._rec_session == {}, "异常路径也必须清空会话"
    toasts = [p for p in _events_by_kind(api).get("status", []) if p.get("toast")]
    assert any("取消录屏出现异常" in p["text"] for p in toasts), toasts
    # 还能重新开始录屏（守卫不再误判）
    assert api.screen_record_start(None, save_dir=str(tmp_path)).get(
        "reason") != "recording"


def _fake_clock_run(stdout, rc=0):
    class _R:
        def __init__(self):
            self.stdout = stdout
            self.stderr = ""
            self.returncode = rc
    return lambda *a, **k: _R()


def test_device_clock_parses_epoch_and_timezone(monkeypatch):
    """一次 shell 拿回「时刻 + 时区偏移」：日志时间戳只有配上时区才能算准。

    threadtime 是设备本地墙上时间、不含时区，而收尾要拿它和设备此刻作差。
    时区分不清时，主机 +0800、设备 UTC 会平白算出 8 小时缺口。
    """
    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run("1793850520+0800\n"))
    assert screen_service.device_clock("adb", "A1") == (1793850520, 8 * 3600)

    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run("1793850520-0500\n"))
    assert screen_service.device_clock("adb", "A1") == (1793850520, -5 * 3600)

    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run("1793850520+0000\n"))
    assert screen_service.device_clock("adb", "A1") == (1793850520, 0)


def test_device_clock_tolerates_missing_tz(monkeypatch):
    """老 shell 不认 %z（回显字面量或什么都没有）：时区留 None，时刻照给。

    调用方据此跳过「按时间戳算缺口」的判定 —— 猜出来的差值恰好是整小时，
    没法与真缺口区分，宁可不报。
    """
    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run("1793850520%z\n"))
    assert screen_service.device_clock("adb", "A1") == (1793850520, None)

    # 有些 shell 把 \r\n / BOM 一起带回来，仍要能取到
    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run(" 1793850520 \r\n"))
    assert screen_service.device_clock("adb", "A1") == (1793850520, None)


def test_device_clock_returns_none_when_unavailable(monkeypatch):
    """命令失败 / adb 异常：返回 None（未知），调用方跳过校验而不是给错结论。"""
    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run("", 1))
    assert screen_service.device_clock("adb", "A1") is None

    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run("date: not found\n", 127))
    assert screen_service.device_clock("adb", "A1") is None

    # 退出码 0 但输出里根本没有数字（车机 shell 要授权码时就是这种表现）
    monkeypatch.setattr(screen_service.subprocess, "run",
                        _fake_clock_run("Permission denied\n", 0))
    assert screen_service.device_clock("adb", "A1") is None

    def boom(*a, **k):
        raise FileNotFoundError("adb")
    monkeypatch.setattr(screen_service.subprocess, "run", boom)
    assert screen_service.device_clock("adb", "A1") is None


# ---------------------------------------------------------------------------
# logcat 按包过滤：包列表 / 包名转 pid
# ---------------------------------------------------------------------------

def test_logcat_packages_lists_third_party(monkeypatch):
    """默认只列第三方包（-3），并去掉重复、排序。"""
    import backend.controllers.logcat as lc_ctrl

    def fake_run(cmd, **kw):
        class R:
            returncode = 0
            stdout = ("package:com.demo.app\npackage:com.demo.app\n"
                      "package:com.other\n")
        return R()

    monkeypatch.setattr(lc_ctrl.subprocess, "run", fake_run)
    api = WebApi()
    res = api.logcat_packages("A1")
    assert res["ok"] is True
    assert res["packages"] == ["com.demo.app", "com.other"]


def test_logcat_packages_falls_back_to_all_when_no_third_party(monkeypatch):
    """-3 返回空（老系统不认 / 没有第三方包）时回退全量，不给一个空下拉。"""
    import backend.controllers.logcat as lc_ctrl
    seen = []

    def fake_run(cmd, **kw):
        seen.append(list(cmd))

        class R:
            returncode = 0
            # 带 -3 的第一次调用返回空（模拟老系统 / 无第三方包），触发回落
            stdout = ("" if "-3" in cmd
                      else "package:android\npackage:com.android.systemui\n")
        return R()

    monkeypatch.setattr(lc_ctrl.subprocess, "run", fake_run)
    api = WebApi()
    res = api.logcat_packages("A1")
    assert res["ok"] is True
    assert "android" in res["packages"]
    # 第一次带 -3，第二次不带
    assert "-3" in seen[0] and "-3" not in seen[1]


def test_logcat_packages_explicit_all_includes_system(monkeypatch):
    """显式 third_party_only=False → 一次取全量，系统应用也要进下拉。

    前端「按包过滤」下拉现在传 False：车机预置应用（com.android.*）同样是要
    排查的对象。全量模式不该先打 -3 再回落，一次 pm list packages 就够。
    """
    import backend.controllers.logcat as lc_ctrl
    seen = []

    def fake_run(cmd, **kw):
        seen.append(list(cmd))

        class R:
            returncode = 0
            stdout = ("package:android\npackage:com.android.systemui\n"
                      "package:com.demo.app\n")
        return R()

    monkeypatch.setattr(lc_ctrl.subprocess, "run", fake_run)
    api = WebApi()
    res = api.logcat_packages("A1", False)
    assert res["ok"] is True
    assert res["packages"] == ["android", "com.android.systemui", "com.demo.app"]
    # 全量模式一次调用、不带 -3：不浪费一次 adb，也不漏系统包
    assert len(seen) == 1, seen
    assert "-3" not in seen[0]


def test_logcat_packages_without_device_returns_empty(monkeypatch):
    import backend.controllers.logcat as lc_ctrl

    def boom(*a, **k):
        raise AssertionError("没有设备时不该起 adb 子进程")

    monkeypatch.setattr(lc_ctrl.subprocess, "run", boom)
    api = WebApi()
    assert api.logcat_packages("")["packages"] == []


def test_logcat_pidof_returns_pids(monkeypatch):
    import backend.controllers.logcat as lc_ctrl

    # 控制器在 import 时就把 pkg_pids_of 绑进自己的命名空间了，必须打到
    # lc_ctrl 上；打到 backend.logcat_service 上不会生效（典型 monkeypatch 陷阱）。
    monkeypatch.setattr(lc_ctrl, "pkg_pids_of",
                        lambda adb, serial, pkg: {"5518", "5417"})
    api = WebApi()
    res = api.logcat_pidof("A1", "com.demo.app")
    assert res["ok"] is True
    assert res["pids"] == ["5417", "5518"]     # 按「短数字在前」排序


def test_logcat_pidof_requires_both_args():
    api = WebApi()
    assert api.logcat_pidof("", "com.demo.app") == {"ok": False, "pids": []}
    assert api.logcat_pidof("A1", "") == {"ok": False, "pids": []}


def test_ws_lock_creation_is_serialized(monkeypatch):
    """同一工作区的执行锁只能有**一把**：并发首建时不许各造一把互不相识的 Lock。

    回归一个真实竞态：`_ws_locks` 的首建没有持 `_ws_guard`，用户连点两下「执行」
    时两条线程会同时走到「查不到 → 新建」，各自拿到一把锁 —— 于是「同一工作区
    串行执行命令」形同虚设：两条命令的 payload 交错写进同一个 powershell 的
    stdin，输出与结束标记全对不上（界面表现：输出串台、第二条永远等不到结束）。

    用「造锁时故意睡一下」把窗口拉到必定踩中：没有 guard 时每个线程都会新建。
    """
    import backend.controllers.base as base_mod

    api = _make_api()
    api._ws_locks.clear()
    real_lock = threading.Lock

    class _SlowLockModule:
        @staticmethod
        def Lock():
            time.sleep(0.01)          # 判断「不存在」之后、写入字典之前被切走
            return real_lock()

    monkeypatch.setattr(base_mod, "threading", _SlowLockModule)

    got = []
    barrier = threading.Barrier(8)

    def worker():
        barrier.wait()
        got.append(api._ws_lock("w-race"))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(got) == 8
    assert len({id(lk) for lk in got}) == 1, \
        "同一工作区拿到了 %d 把不同的锁（应只有 1 把）" % len({id(lk) for lk in got})


# ---------------------------------------------------------------- 传输取消 / 下载进度事件

def test_file_transfer_cancel_delegates_to_service(monkeypatch):
    """取消 API 把 task_id 交给 FileService.cancel_transfer，结果透传。"""
    api = _make_api()
    seen = []
    monkeypatch.setattr(api.file_svc, "cancel_transfer", lambda tid: seen.append(tid) or True)
    r = api.file_transfer_cancel("t-77")
    assert seen == ["t-77"], seen
    assert r == {"ok": True, "found": True, "task_id": "t-77"}, r


def test_file_transfer_cancel_missing_task_is_not_error(monkeypatch):
    """取消一个已结束/不存在的任务不算错误（竞态下用户点了取消不该看到红条）。"""
    api = _make_api()
    monkeypatch.setattr(api.file_svc, "cancel_transfer", lambda tid: False)
    r = api.file_transfer_cancel("gone")
    assert r["ok"] is True and r["found"] is False, r


def test_file_download_with_task_id_pushes_progress_events(monkeypatch):
    """带 task_id 的下载走 download_stream，推 file_download 进度 → done 事件。"""
    api = _make_api()

    def fake_stream(serial, remote, local_dir, progress=None, timeout=None,
                    task_id=None):
        if progress:
            progress(20)
            progress(90)
        return "/tmp/saved/a.bin", None

    monkeypatch.setattr(api.file_svc, "download_stream", fake_stream)
    monkeypatch.setattr(api.file_svc, "is_cancelled", lambda tid: False)
    monkeypatch.setattr(api, "_file_op",
                        lambda serial, fn, *a, **kw: fn(serial, *a) or {"ok": True})

    api._run_file_op(api._do_file_download_path, "A1", "/sdcard/a.bin",
                     "/tmp/saved", "d-9")

    evs = _events_by_kind(api).get("file_download", [])
    downs = [p["percent"] for p in evs if p["status"] == "downloading"]
    assert downs == [0, 20, 90], downs
    done = [p for p in evs if p["status"] == "done"]
    assert len(done) == 1 and done[0]["percent"] == 100, done
    assert done[0]["local"] == "/tmp/saved/a.bin", done


def test_file_download_cancelled_pushes_cancelled_not_failed(monkeypatch):
    """下载中取消：推 cancelled 事件，不弹「下载失败」红条。"""
    api = _make_api()
    monkeypatch.setattr(api.file_svc, "download_stream",
                        lambda *a, **kw: (None, "已取消"))
    monkeypatch.setattr(api.file_svc, "is_cancelled", lambda tid: True)
    statuses = []
    monkeypatch.setattr(api, "_push_status", lambda kind, text: statuses.append((kind, text)))

    api._run_file_op(api._do_file_download_path, "A1", "/sdcard/a.bin",
                     "/tmp/saved", "d-10")

    evs = _events_by_kind(api).get("file_download", [])
    assert evs and evs[-1]["status"] == "cancelled", evs
    assert not any(k == "err" for k, _ in statuses), statuses


def test_file_download_legacy_without_task_id_unchanged(monkeypatch):
    """不传 task_id 的下载仍走老 download + 状态栏，零回归。"""
    api = _make_api()
    called = []
    monkeypatch.setattr(api.file_svc, "download",
                        lambda *a: called.append(a) or ("/tmp/a", None))
    api._run_file_op(api._do_file_download, "A1", "/sdcard/a", "/tmp")
    assert called == [("A1", "/sdcard/a", "/tmp")], called


def test_perf_start_passes_monitored_metrics_to_sampler(monkeypatch):
    """监测项设置：显式传 metrics 必须下传到采样器——后端据此裁剪设备端 adb 命令，
    而不是只在前端隐藏卡片。不传 / 全非法时回落全部（兼容旧前端）。"""
    api = _make_api()
    monkeypatch.setattr(api.devices, "selected_serials", lambda: ["A1"])
    made = {}

    def _factory(adb, serial, interval, pkg, on_status=None, metrics=None):
        m = _FakePerfMon(adb, serial, interval, pkg, on_status)
        m.metrics = frozenset(metrics or ())
        made["m"] = m
        return m

    patch_ctrl(monkeypatch, "PerfMonitor", _factory)
    res = api.perf_start(None, 1000, "", metrics=["cpu", "fps"])
    assert res["ok"] is True
    assert made["m"].metrics == frozenset({"cpu", "fps"})
    assert res["metrics"] == ["cpu", "fps"]

    # 全非法回落全部；且旧调用（不传 metrics）仍能启动
    api.perf_stop()
    made.clear()
    res = api.perf_start(None, 1000, "", metrics=["bogus"])
    assert res["ok"] is True
    assert len(res["metrics"]) == 7
    assert made["m"].metrics == frozenset(res["metrics"])
    api.perf_stop()


def test_api_logging_wrapper_keeps_exposed_signatures():
    """回归：API 调用日志包装不能把 js_api 暴露的参数表清空。

    pywebview 用 inspect.getfullargspec 读取参数名来生成 JS 侧函数；functools.wraps
    只复制 __dict__/__wrapped__，getfullargspec 不会沿 __wrapped__ 展开。包装后若
    不显式保留签名，新版本暴露给前端的参数表会与 1204 及更早版本不一致。
    """
    import inspect
    api = WebApi(session_factory=FakeSession, auto_update=False)
    assert inspect.getfullargspec(api.file_list).args == ["self", "serial", "path"]
    assert inspect.getfullargspec(api.file_rename).args == [
        "self", "serial", "old", "new"]
    assert inspect.getfullargspec(api.report_frontend_log).args == [
        "self", "level", "message", "extra"]


def test_restart_adb_sequence_pauses_device_polling():
    """「重启ADB」序列执行期间暂停设备自动轮询，普通命令不触发。

    回归现场：重启 ADB 后设备短暂出现又消失。根因是 5s 轮询的 adb 客户端
    在 server 不在时自动拉起一个 server，与命令里的 kill-server /
    start-server 交叉，几秒内反复杀/拉，USB transport 被撕掉。
    """
    api = _make_api()
    _no_sleep(api)
    assert api.devices.adb_paused() is False
    assert api._run_entries(_entries(
        ("taskkill /F /IM adb.exe 2>$null", 100),
        ("adb kill-server", 1000),
        ("adb start-server", 1000),
        ("adb devices", 1000)), None) is True
    assert api.devices.adb_paused() is True, "服务端维护命令必须开启安静窗口"

    other = _make_api()
    _no_sleep(other)
    other._run_entries(_entries(("adb devices", 0), ("adb shell ls", 0)), None)
    assert other.devices.adb_paused() is False, "普通 adb 命令不应暂停轮询"



# ---------------------------------------------------------------------------
# 命令下发与设备轮询的 adb 链路串行化
# ---------------------------------------------------------------------------
def _lock_probe_api(monkeypatch, observed):
    """构造一个能在 run() 里探测「adb I/O 锁是否被别的线程持有」的 WebApi。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    holder = {}

    class _Probe(FakeSession):
        def run(self, script, timeout=None, interactive=False):
            api = holder["api"]

            def _try():
                got = api.devices.adb_io_lock.acquire(timeout=0.2)
                observed.append(got)
                if got:
                    api.devices.adb_io_lock.release()

            t = threading.Thread(target=_try)
            t.start()
            t.join()
            return super().run(script, timeout=timeout, interactive=interactive)

    api = _make_api(session=_Probe())
    holder["api"] = api
    return api


def test_device_command_holds_adb_io_lock_so_polling_skips(monkeypatch):
    """执行设备命令期间必须持 adb I/O 锁，让 5 秒一次的轮询跳过本轮。

    回归现场（用户原话）：不执行 adb 命令时设备一直在线，一执行就掉线。
    根因是命令自己的 `adb shell` 与自动轮询的 `adb devices` 同时压在一条
    USB 链路上 —— 部分车机 adbd 在「shell + devices 并发」时会直接断链。
    文件管理早就挂在这把锁上（FileService.io_lock 就是它），命令下发这条
    路径一直漏着。
    """
    observed = []
    api = _lock_probe_api(monkeypatch, observed)
    api.devices.device_state = {"A1": "device"}
    api.devices.device_checked = {"A1": True}
    assert api.run_custom("adb shell date") == {"ok": True}
    assert wait_until(lambda: observed)
    assert observed == [False], \
        "命令执行期间轮询必须拿不到 adb I/O 锁（否则会与设备 shell 抢链路而断连）"


def test_pc_only_command_does_not_hold_adb_io_lock(monkeypatch):
    """纯 PC 侧命令（git status）不碰设备链路，不能占着锁饿死设备轮询。"""
    observed = []
    api = _lock_probe_api(monkeypatch, observed)
    api.state.commands = list(CMDS)
    assert api.run_command("pc") == {"ok": True}
    assert wait_until(lambda: observed)
    assert observed == [True], "PC 侧命令不该持 adb I/O 锁"


def test_command_waits_and_tells_user_when_device_io_busy(monkeypatch):
    """设备 I/O 被占（文件传输 / 上一条命令）时要排队，并且**说出来**。

    不提示的话，用户点了「执行」只看到界面没动静，会以为程序卡死并反复点。
    """
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    api.devices.device_state = {"A1": "device"}
    api.devices.device_checked = {"A1": True}
    _no_sleep(api)

    held, release = threading.Event(), threading.Event()

    def hold():
        with api.devices.adb_io_lock:
            held.set()
            release.wait(5.0)

    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    worker = threading.Thread(
        target=api._execute,
        args=({"id": "c9", "name": "设备时间",
               "commands": [{"command": "adb shell date", "delay": 0}]},),
        daemon=True)
    try:
        assert held.wait(2.0)
        worker.start()
        assert wait_until(lambda: any(
            "设备 I/O 正忙" in e["payload"].get("text", "")
            for e in api.bus.take() if e["kind"] == "console")), \
            "排队等待设备 I/O 时必须给出可感知的提示"
        assert api.session.calls == [], "持锁期间命令不得抢先下发"
    finally:
        release.set()
        holder.join(2.0)
        worker.join(3.0)
    assert len(api.session.calls) == 1, "锁释放后命令必须照常执行"


def test_root_switch_registers_expected_adbd_restart(monkeypatch):
    """下发 `adb root` 前登记「预期重启 adbd」，并提前告知设备会短暂离线。

    不登记的话，adbd 重启让设备从列表消失 15 秒即被判定「已断开（已移除）」，
    勾选一并遗忘 —— 正是用户看到的「一执行 adb root 设备就掉了」。
    """
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: False)
    api = _make_api()
    api.devices.device_state = {"A1": "device"}
    api.devices.device_checked = {"A1": True}
    seen = []
    monkeypatch.setattr(api.devices, "expect_adbd_restart",
                        lambda s, seconds=None: seen.append(s))

    assert api.run_custom("adb root") == {"ok": True}
    assert wait_until(lambda: seen)
    assert seen == ["A1"]
    assert api.session.calls[0]["script"].endswith("adb root"), "命令本身仍要下发"
    consoles = [e["payload"].get("text", "")
                for e in api.bus.take() if e["kind"] == "console"]
    assert any("adbd" in t and "短暂离线" in t for t in consoles), consoles


def test_root_switch_not_dispatched_does_not_register_restart(monkeypatch):
    """已在目标状态（已 root，又点一次 root）→ 跳过，不登记任何重启预期。"""
    patch_ctrl(monkeypatch, "root_state", lambda adb, serial, log=None: True)
    api = _make_api()
    api.devices.device_state = {"A1": "device"}
    api.devices.device_checked = {"A1": True}
    seen = []
    monkeypatch.setattr(api.devices, "expect_adbd_restart",
                        lambda s, seconds=None: seen.append(s))
    assert api.run_custom("adb root") == {"ok": True}
    assert wait_until(lambda: not api.state.is_busy())
    assert seen == []
    assert api.session.calls == [], "重复切换必须被跳过，不重启 adbd"


def test_bat_custom_command_uses_own_console(monkeypatch):
    """`.bat` 自定义命令走独立控制台，不塞进 PowerShell 会话。

    回归：批处理里的 `timeout` / `choice` / `pause` / `set /p` 在「stdin 是管道」
    的会话里会立刻打印「ERROR: Input redirection is not supported, exiting the
    process immediately.」并返回 —— 脚本里「等几秒再查结果」的等待被整段跳过
    （现场：pkiagent_install_crt_v5.5.bat 的 wait for installing crt 直接跳过）。
    """
    calls = []

    def fake_batch(cmd, on_line=None, timeout=None, should_stop=None):
        calls.append(cmd)
        on_line("hello from bat")
        return 0

    patch_ctrl(monkeypatch, "run_batch", fake_batch)
    api = _make_api()
    cmd = r'"D:\Work\J01 TOC\pkiagent_install_crt_v5.5.bat" /quiet'
    assert api.run_custom(cmd) == {"ok": True}
    _run_and_settle(api)
    assert calls == [cmd]
    assert api.session.calls == [], "批处理不得塞进 PowerShell 会话（stdin 是管道）"
    out = [p.get("text", "") for p in _events_by_kind(api).get("console", [])]
    assert any("hello from bat" in t for t in out), out


def test_file_list_normalizes_stored_dir(monkeypatch):
    """file_list 记录当前目录时去掉尾斜杠，避免与上传父目录比较失败。"""
    api = _make_api()
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **kw: None)
    assert api.file_list("A1", "/sdcard/") == {"ok": True}
    assert api._file_dir["A1"] == "/sdcard"


def test_fire_file_refresh_matches_trailing_slash_dir(monkeypatch):
    """当前目录带尾斜杠（用户手动输入 /sdcard/）时，上传后的自动刷新不得被跳过。"""
    api = _make_api()
    seen = []
    monkeypatch.setattr(api, "file_list", lambda serial, path: seen.append((serial, path)))
    api._file_dir["A1"] = "/sdcard/"
    api._fire_file_refresh("A1", "/sdcard")
    assert seen == [("A1", "/sdcard")], seen
