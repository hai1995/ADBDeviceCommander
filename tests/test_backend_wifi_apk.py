# -*- coding: utf-8 -*-
"""backend.controller —— 无线调试 / APK 安装 / 设备信息 三组动作的单测。

全部桩掉 subprocess（不真跑 adb），只验证：
  * 命令参数拼得对（-s 有没有、-r/-d/-g 顺序）；
  * 输出解析结果正确翻译成状态栏 / 返回值；
  * 批量安装的汇总账（多台到齐只弹一条、失败清单带上设备号）。
"""
import threading
import time

import pytest

import backend.controller as ctrl
import backend.controllers.settings as settings_mod
from backend.controller import WebApi


def _seed(api):
    api.devices.device_state = {"A1": "device", "B2": "device"}
    api.devices.device_model = {"A1": "Pixel", "B2": "X10"}
    api.devices.device_checked = {"A1": True, "B2": True}


@pytest.fixture(autouse=True)
def _isolate_prefs(tmp_path, monkeypatch):
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path",
                        lambda: str(tmp_path / "config.json"))
    monkeypatch.setattr(prefs, "legacy_prefs_path",
                        lambda: str(tmp_path / "settings.json"))


@pytest.fixture
def api():
    a = WebApi()
    a.state.adb_path = "adb"
    _seed(a)
    yield a
    # 收尾：给后台线程（无线连接成功后 spawn 的 refresh_wifi、安装 worker 等）
    # 一个优雅退出的机会。它们若跨用例存活，会继续调用下一个用例 patch 的
    # 全局 subprocess.run，把 `adb devices -l` 混进后者的命令列表里。
    try:
        a.workers.shutdown(timeout=1.0)
    except Exception:
        pass


class _R:
    def __init__(self, out="", err="", code=0):
        self.stdout, self.stderr, self.returncode = out, err, code


def _patch_run(monkeypatch, fn):
    monkeypatch.setattr(ctrl.subprocess, "run", fn)


def _patch_popen(monkeypatch, fn):
    """把 adb install 用的 Popen 换成按 ``fn(cmd)`` 返回输出的假进程。

    安装从 subprocess.run 改为可登记/可 kill 的 Popen 后，测试不再走 run；
    这里补齐 communicate/kill/wait/poll，断言方式（命令参数 + 输出解析）
    保持不变。
    """
    class _FakePopen:
        def __init__(self, cmd, **kw):
            self.args = list(cmd)
            self._r = fn(list(cmd)) or _R()
            self.killed = False

        def communicate(self, timeout=None):
            return self._r.stdout or "", self._r.stderr or ""

        def kill(self):
            self.killed = True

        def wait(self, timeout=None):
            return self._r.returncode

        def poll(self):
            return self._r.returncode

    monkeypatch.setattr(ctrl.subprocess, "Popen", _FakePopen)
    return _FakePopen


def _adb(calls, *prefix):
    """从收集到的调用里挑出以 prefix 开头的命令。

    `_patch_run` 换掉的是**全局** subprocess.run：后台刷新线程（无线连接成功
    后 spawn 的 refresh_wifi、自动轮询等）发的 `adb devices -l` 也会进同一个
    列表。按索引断言（calls[0]）会被这些偶发调用顶掉 —— CI 上曾随机失败
    （拿到 ['adb','devices','-l']），而本地永远复现不了。故一律按命令内容
    匹配，让用例只对「被测动作本身发了什么」负责，不受后台时序影响。
    """
    want = tuple(prefix)
    return [c for c in calls
            if len(c) >= len(want) and tuple(c[:len(want)]) == want]


def _installs(calls):
    """挑出 `adb -s <serial> install ...` 命令（忽略后台轮询的干扰）。"""
    return [c for c in calls if len(c) > 3 and c[0] == "adb"
            and "install" in c]


def _wait(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def _status_texts(api):
    out = []
    for e in api.bus.take():
        if e["kind"] in ("status", "tool"):
            out.append(e["payload"].get("text", ""))
    return out


# ---------------------------------------------------------------- 无线调试
def test_wifi_state_lists_wireless_and_usb(api):
    api.devices.device_state = {"192.168.1.23:5555": "device", "A1": "device"}
    api.devices.device_checked = {"192.168.1.23:5555": True, "A1": True}
    res = api.wifi_state()
    assert res["ok"] is True
    assert [x["serial"] for x in res["wireless"]] == ["192.168.1.23:5555"]
    assert res["usb"] == ["A1"]
    assert res["port"] == 5555
    assert res["recent"] == []


def test_wifi_connect_normalizes_and_remembers(api, monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return _R("", "connected to 192.168.1.23:5555")

    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("192.168.1.23")
    assert res["ok"] is True
    assert res["address"] == "192.168.1.23:5555"
    # 按内容匹配：后台刷新线程也会走这个全局 patch，calls[0] 未必是本动作
    assert _adb(calls, "adb", "connect")[0] == ["adb", "connect",
                                                "192.168.1.23:5555"]
    # 记住最近连接（写进 config.json 的 wifi_recent）
    assert api.wifi_state()["recent"] == ["192.168.1.23:5555"]
    assert any("已连接" in t for t in _status_texts(api))


def test_wifi_connect_refresh_waits_for_busy_device_scan(api, monkeypatch):
    """连接成功后刷新设备列表必须 wait=True，别因自动轮询占着互斥被丢掉。

    回归：refresh(adb, verbose, wait=False) 在 _busy 被自动轮询占用时立即放弃，
    只推一条「请稍后再点刷新」——但用户刚连上 WiFi 并没有点刷新，表现是
    「提示已连接，列表却迟迟不出新设备」。wait=True 会等上一轮结束再刷。
    """
    def fake_run(cmd, **kw):
        return _R("", "connected to 192.168.1.23:5555")

    _patch_run(monkeypatch, fake_run)
    spawns = []
    monkeypatch.setattr(api.workers, "spawn",
                        lambda key, fn, *a, **k: spawns.append((key, a, k)) or None)

    res = api.wifi_connect("192.168.1.23")
    assert res["ok"] is True
    refresh_calls = [args for key, args, _ in spawns if key == "refresh_wifi"]
    assert refresh_calls, "连接成功后应触发设备列表刷新"
    # refresh(adb, verbose, wait)：第三个位置参数必须是 True
    assert len(refresh_calls[0]) >= 3 and refresh_calls[0][2] is True, \
        "刷新必须 wait=True，否则撞上自动轮询时本次刷新被静默丢弃"


def test_wifi_connect_ignores_background_polling_calls(api, monkeypatch):
    """后台轮询并发发 `adb devices -l` 时，连接命令依然要能被正确断言。

    回归锁定：`_patch_run` 换掉的是全局 subprocess.run，无线连接成功后 spawn
    的 refresh_wifi（以及自动轮询）发的 `adb devices -l` 会进同一个 calls。
    早先按 `calls[0]` 断言，CI 上曾随机拿到 ['adb','devices','-l'] 而失败，
    本地却永远复现不了（后台线程时序差异）。改为按命令内容匹配后，无论后台
    调用插在什么位置，被测动作本身的命令都应当被准确挑出来。
    """
    calls = [["adb", "devices", "-l"]]      # 先落一条后台轮询的干扰调用

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return _R("", "connected to 192.168.1.23:5555")

    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("192.168.1.23")
    assert res["ok"] is True
    # 干扰项在前，按索引断言会拿到 devices -l；按内容匹配应仍取到 connect
    assert calls[0] == ["adb", "devices", "-l"]
    assert _adb(calls, "adb", "connect")[0] == ["adb", "connect",
                                                "192.168.1.23:5555"]


def test_wifi_connect_rejects_bad_address_without_running_adb(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R())
    res = api.wifi_connect("192.168.1.23; reboot")
    assert res["ok"] is False
    assert _adb(calls, "adb", "connect") == []
    assert "非法字符" in res["reason"]


def test_wifi_connect_failure_explains_reason(api, monkeypatch):
    _patch_run(monkeypatch, lambda cmd, **kw: _R(
        "", "failed to connect to '1.2.3.4:5555': Connection refused"))
    res = api.wifi_connect("1.2.3.4")
    assert res["ok"] is False
    assert "无线调试" in res["reason"]
    assert api.wifi_state()["recent"] == []      # 失败不记入最近列表


def test_wifi_connect_reconciles_false_failure(api, monkeypatch):
    """`adb connect` 报失败、但设备其实已注册进 adb devices → 应判为连上。

    回归：旧实现直接信任 `adb connect` 的 stderr，于是出现「设备已检测到」却
    「连接失败」的自相矛盾。这里以 adb devices 的实际状态对账纠正假失败。
    """
    def fake_run(cmd, **kw):
        if len(cmd) > 1 and cmd[1] == "connect":
            return _R("", "failed to connect to '172.20.2.35:5555': Connection refused")
        if len(cmd) > 1 and cmd[1] == "devices":
            return _R("List of devices attached\n172.20.2.35:5555\tdevice\n")
        return _R()
    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("172.20.2.35:5555")
    assert res["ok"] is True, res
    assert res["address"] == "172.20.2.35:5555"
    # 连上的副作用：记进最近列表
    assert api.wifi_state()["recent"] == ["172.20.2.35:5555"]
    # 状态栏只有一条成功提示，没有「连接失败」（纠正旧的自相矛盾）
    texts = _status_texts(api)
    assert any("已连接" in t for t in texts), texts
    assert not any("连接失败" in t for t in texts), texts


def test_wifi_connect_unauthorized_gives_guidance(api, monkeypatch):
    """设备已注册但 unauthorized（需车机端授权）→ 给准确提示而非笼统失败。"""
    def fake_run(cmd, **kw):
        if len(cmd) > 1 and cmd[1] == "connect":
            return _R("", "failed to connect to '172.20.2.35:5555': Connection refused")
        if len(cmd) > 1 and cmd[1] == "devices":
            return _R("List of devices attached\n172.20.2.35:5555\tunauthorized\n")
        return _R()
    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("172.20.2.35:5555")
    assert res["ok"] is False, res
    assert "授权" in res["reason"], res
    texts = _status_texts(api)
    assert any("连接失败" in t and "未授权" in t for t in texts), texts
    assert api.wifi_state()["recent"] == []      # 失败不记入最近列表


def test_wifi_connect_offline_gives_guidance(api, monkeypatch):
    """设备已注册但 offline（连接未就绪）→ 等待重试后给出 offline 提示。"""
    monkeypatch.setattr(settings_mod, "WIFI_CONNECT_OFFLINE_WAIT_S", 0)
    monkeypatch.setattr(settings_mod, "WIFI_CONNECT_RETRY_WAIT_S", 0)

    def fake_run(cmd, **kw):
        if len(cmd) > 1 and cmd[1] == "connect":
            return _R("", "failed to connect to '172.20.2.35:5555': Connection refused")
        if len(cmd) > 1 and cmd[1] == "devices":
            return _R("List of devices attached\n172.20.2.35:5555\toffline\n")
        return _R()
    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("172.20.2.35:5555")
    assert res["ok"] is False, res
    assert "offline" in res["reason"].lower(), res
    assert api.wifi_state()["recent"] == []


def test_wifi_connect_waits_for_transient_offline_to_become_device(api, monkeypatch):
    """adb connect 后设备短暂 offline，应轮询等到 device 而不是立刻判失败。"""
    monkeypatch.setattr(settings_mod, "WIFI_CONNECT_OFFLINE_WAIT_S", 1.0)
    states = ["offline", "offline", "device"]

    def fake_run(cmd, **kw):
        if len(cmd) > 1 and cmd[1] == "connect":
            return _R("", "connected to 172.20.2.35:5555")
        if len(cmd) > 1 and cmd[1] == "devices":
            st = states.pop(0) if states else "device"
            return _R("List of devices attached\n172.20.2.35:5555\t%s\n" % st)
        return _R()
    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("172.20.2.35:5555")
    assert res["ok"] is True, res
    assert api.wifi_state()["recent"] == ["172.20.2.35:5555"]


def test_wifi_connect_retries_stale_offline_entry(api, monkeypatch):
    """持续 offline 时清理残留条目并重连一次（切 USB → 无线常见）。"""
    monkeypatch.setattr(settings_mod, "WIFI_CONNECT_OFFLINE_WAIT_S", 0)
    monkeypatch.setattr(settings_mod, "WIFI_CONNECT_RETRY_WAIT_S", 0.5)
    calls = []
    disconnected = {"done": False}

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        if len(cmd) > 1 and cmd[1] == "connect":
            return _R("", "connected to 172.20.2.35:5555")
        if len(cmd) > 1 and cmd[1] == "disconnect":
            disconnected["done"] = True
            return _R("disconnected 172.20.2.35:5555", "")
        if len(cmd) > 1 and cmd[1] == "devices":
            if disconnected["done"]:
                return _R("List of devices attached\n172.20.2.35:5555\tdevice\n")
            return _R("List of devices attached\n172.20.2.35:5555\toffline\n")
        return _R()
    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("172.20.2.35:5555")
    assert res["ok"] is True, res
    assert _adb(calls, "adb", "disconnect")[0] == ["adb", "disconnect",
                                                   "172.20.2.35:5555"]
    assert len(_adb(calls, "adb", "connect")) == 2


def test_wifi_enable_picks_reachable_ip_among_multiple_candidates(api, monkeypatch):
    """多网卡时用 TCP 探测挑可达 IP，避免填入车机内网/不可达地址。"""
    route = ("default via 192.168.71.1 dev wlan0 proto dhcp src 192.168.71.1\n"
             "192.168.0.0/24 dev eth0 proto kernel scope link src 192.168.0.3\n")

    def fake_run(cmd, **kw):
        if len(cmd) > 3 and cmd[3] == "shell":
            return _R(route)
        return _R("", "restarting in TCP mode port: 5555")

    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(settings_mod, "_wifi_tcp_open",
                        lambda host, port, timeout=0.3: host == "192.168.0.3")
    res = api.wifi_enable("A1")
    assert res["ok"] is True
    assert res["address"] == "192.168.0.3:5555", res
    assert res["results"][0]["ip"] == "192.168.0.3"
    assert res["results"][0]["iface"] == "eth0"


def test_wifi_connect_genuine_failure_not_in_devices(api, monkeypatch):
    """adb connect 失败且设备根本不在 adb devices → 真失败，不被误判成功。"""
    def fake_run(cmd, **kw):
        if len(cmd) > 1 and cmd[1] == "connect":
            return _R("", "failed to connect to '172.20.2.35:5555': Connection refused")
        if len(cmd) > 1 and cmd[1] == "devices":
            # 列表里只有另一台无关设备，目标地址缺失
            return _R("List of devices attached\n192.168.0.9:5555\tdevice\n")
        return _R()
    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("172.20.2.35:5555")
    assert res["ok"] is False, res
    assert api.wifi_state()["recent"] == []
    # 只有一条失败提示，不应重复（后端单一推送源）
    fails = [t for t in _status_texts(api) if "连接失败" in t]
    assert len(fails) == 1, fails


def test_wifi_disconnect_passes_address(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(
        "disconnected 192.168.1.23:5555", ""))
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)
    res = api.wifi_disconnect("192.168.1.23:5555")
    assert res["ok"] is True
    assert _adb(calls, "adb", "disconnect")[0] == ["adb", "disconnect",
                                                   "192.168.1.23:5555"]


def test_wifi_enable_detects_ip_then_switches_to_tcpip(api, monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        # 后台轮询的命令（如 adb devices -l）长度不足 4，先判长度再取索引
        if len(cmd) > 3 and cmd[3] == "shell":
            return _R("default via 192.168.1.1 dev wlan0 proto dhcp "
                      "src 192.168.1.23 metric 600\n")
        return _R("", "restarting in TCP mode port: 5555")

    _patch_run(monkeypatch, fake_run)
    res = api.wifi_enable("A1")
    assert res["ok"] is True
    assert res["address"] == "192.168.1.23:5555"
    assert _adb(calls, "adb", "-s", "A1", "shell")[0][:4] == ["adb", "-s", "A1",
                                                              "shell"]
    assert _adb(calls, "adb", "-s", "A1", "tcpip")[0] == ["adb", "-s", "A1",
                                                          "tcpip", "5555"]


def test_wifi_enable_without_device_does_not_run_adb(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R())
    res = api.wifi_enable("NOPE-ID")
    # 明确指定序列号时照发（由 adb 报错），未勾选且不指定才拦下
    assert res["ok"] is False
    api.devices.device_checked = {}
    res = api.wifi_enable(None)
    assert res["ok"] is False and "勾选" in res["reason"]


def test_wifi_enable_rejects_privileged_port(api, monkeypatch):
    _patch_run(monkeypatch, lambda cmd, **kw: _R())
    res = api.wifi_enable("A1", port=80)
    assert res["ok"] is False
    assert "1024" in res["reason"]


# ---------------------------------------------------------------- APK 安装
def _mk_apk(tmp_path):
    p = tmp_path / "demo.apk"
    p.write_bytes(b"PK\x03\x04fake")
    return str(p)


def test_apk_install_requires_picked_file(api):
    res = api.apk_install()
    assert res["ok"] is False
    assert "选择" in res["reason"]


def test_apk_install_requires_target(api, tmp_path):
    api._apk_path = _mk_apk(tmp_path)
    api.devices.device_checked = {}
    res = api.apk_install()
    assert res["ok"] is False and "勾选" in res["reason"]


def test_apk_install_runs_per_device_with_flags(api, monkeypatch, tmp_path):
    api._apk_path = _mk_apk(tmp_path)
    calls = []
    lock = threading.Lock()

    def fake_popen(cmd):
        with lock:
            calls.append(cmd)
        return _R("Performing Streamed Install\nSuccess\n")

    _patch_popen(monkeypatch, fake_popen)
    res = api.apk_install(replace=True, downgrade=False, grant=False)
    assert res["ok"] is True and res["count"] == 2
    assert _wait(lambda: len(_installs(calls)) == 2)
    for cmd in _installs(calls):
        assert cmd[:4] == ["adb", "-s", cmd[2], "install"]
        assert "-r" in cmd and "-d" not in cmd and "-g" not in cmd
        assert cmd[-1] == api._apk_path
    # 两台都成功 → 一条汇总 toast
    assert _wait(lambda: any("已安装到 2 台" in t for t in _status_texts(api)))


def test_apk_install_summary_reports_failures(api, monkeypatch, tmp_path):
    api._apk_path = _mk_apk(tmp_path)

    def fake_popen(cmd):
        if len(cmd) > 2 and cmd[2] == "B2":
            return _R("", "Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]")
        return _R("Success")

    _patch_popen(monkeypatch, fake_popen)
    api.apk_install()
    assert _wait(lambda: any("1 成功 / 1 失败" in t for t in _status_texts(api)))


def test_apk_install_retries_test_only_with_t(api, monkeypatch, tmp_path):
    """testOnly 包自动加 -t 重试一次（比让用户查错误码强）。"""
    api._apk_path = _mk_apk(tmp_path)
    calls = []
    lock = threading.Lock()

    def fake_popen(cmd):
        with lock:
            calls.append(list(cmd))
        if "-t" in cmd:
            return _R("Success")
        return _R("Failure [INSTALL_FAILED_TEST_ONLY]")

    _patch_popen(monkeypatch, fake_popen)
    api.devices.device_checked = {"A1": True}
    api.apk_install(serial="A1")
    assert _wait(lambda: len(_installs(calls)) == 2)
    inst = _installs(calls)
    assert "-t" not in inst[0] and "-t" in inst[1]
    assert _wait(lambda: any("已安装到 1 台" in t for t in _status_texts(api)))


def test_apk_install_uses_prefs_defaults(api, monkeypatch, tmp_path):
    from core.prefs import save_prefs
    save_prefs({"apk_grant": True, "apk_replace": False})
    api._apk_path = _mk_apk(tmp_path)
    seen = []

    def fake_popen(cmd):
        seen.append(list(cmd))
        return _R("Success")

    _patch_popen(monkeypatch, fake_popen)
    api.devices.device_checked = {"A1": True}
    api.apk_install()
    assert _wait(lambda: _installs(seen))
    first = _installs(seen)[0]
    assert "-g" in first and "-r" not in first


# ---------------------------------------------------------------- 设备信息
_INFO_RAW = """@@PROP
[ro.product.model]: [MI 11]
[ro.build.version.release]: [13]
@@WM
Physical size: 1080x2400
@@BATT
  level: 66
@@DF
Filesystem 1K-blocks Used Available Use% Mounted on
/dev/x 1000 400 600 40% /data
@@MEM
MemTotal: 4000 kB
MemAvailable: 1000 kB
@@UP
60.0 60.0
"""


def test_device_info_returns_rows_and_text(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(_INFO_RAW))
    res = api.device_info("A1")
    assert res["ok"] is True
    assert _adb(calls, "adb", "-s", "A1", "shell")[0][:4] == ["adb", "-s", "A1",
                                                              "shell"]
    assert ["型号", "MI 11"] in res["rows"]
    assert "型号: MI 11" in res["text"]


def test_device_info_exposes_full_props(api, monkeypatch):
    """全量 getprop 解析结果要随 device_info 一起带给前端（属性浏览器用）。

    弹窗只展示 _PROP_ROWS 那 9 项，其余几十条属性此前被 parse_info 丢弃；
    后端一次 adb 已把它们都读回来了，不该再为「看全部属性」多跑一次 adb。
    """
    raw = _INFO_RAW.replace(
        "[ro.build.version.release]: [13]",
        "[ro.build.version.release]: [13]\n"
        "[vendor.my.device.id]: [abc123]\n"
        "[persist.sys.locale]: [zh-CN]")
    _patch_run(monkeypatch, lambda cmd, **kw: _R(raw))
    res = api.device_info("A1")
    assert res["ok"] is True
    props = res.get("props")
    assert isinstance(props, dict), "device_info 应返回全量属性字典 props"
    assert props.get("ro.product.model") == "MI 11"
    assert props.get("vendor.my.device.id") == "abc123"
    assert props.get("persist.sys.locale") == "zh-CN"
    # 9 项摘要仍要在，不能因为加了 props 就破坏原有弹窗
    assert ["型号", "MI 11"] in res["rows"]


def test_device_info_requires_serial(api):
    assert api.device_info("")["ok"] is False


def test_device_overview_returns_compact_fields_only(api, monkeypatch):
    """单设备侧栏概览：复用 device_info 的解析，但只回传精简字段，不带全量 props。"""
    _patch_run(monkeypatch, lambda cmd, **kw: _R(_INFO_RAW))
    res = api.device_overview("A1")
    assert res["ok"] is True
    assert res["serial"] == "A1"
    info = res["info"]
    assert info["ro.product.model"] == "MI 11"
    assert info["ro.build.version.release"] == "13"
    assert info["resolution"] == "1080x2400"
    assert info["battery_level"] == "66"
    assert info["storage_total_kb"] == 1000
    assert "props" not in res, "概览接口不应把全量 getprop 传给前端"
    assert "rows" not in res and "text" not in res


def test_device_overview_forwards_failure(api):
    assert api.device_overview("")["ok"] is False


def test_device_info_reports_adb_failure(api, monkeypatch):
    _patch_run(monkeypatch, lambda cmd, **kw: _R("", "error: device 'A1' not found", 1))
    res = api.device_info("A1")
    assert res["ok"] is False
    assert "not found" in res["reason"] or "失败" in res["reason"]


def test_apk_install_rejects_second_batch_while_running(api, monkeypatch,
                                                       tmp_path):
    """上一批没跑完时再点安装要被拒，不能「假开始」。

    回归：worker 的 key 是 `apk_install_<serial>`，`workers.spawn` 遇到同名
    存活线程会**直接复用、不再启动**；而批次账已被第二次点击重置。结果是
    界面提示「开始安装」，实际一个字节都没装，前一批的结果还被记进后一批的
    账里（提前弹「已完成」、按钮提前恢复）。
    """
    api._apk_path = _mk_apk(tmp_path)
    gate = threading.Event()
    calls = []
    lock = threading.Lock()

    def fake_popen(cmd):
        with lock:
            calls.append(list(cmd))
        gate.wait(5)                      # 卡住第一批，模拟「还在装」
        return _R("Success")

    _patch_popen(monkeypatch, fake_popen)
    first = api.apk_install()
    assert first["ok"] is True and first["count"] == 2

    second = api.apk_install()
    assert second["ok"] is False
    assert "还没结束" in second["reason"], second

    gate.set()
    assert _wait(lambda: len(_installs(calls)) == 2), \
        "被拒的那一次不该再起安装（实际命令数 %d）" % len(_installs(calls))
    assert _wait(lambda: any("已安装到 2 台" in t for t in _status_texts(api)))


def test_apk_spawn_failure_does_not_lock_installs(api, monkeypatch, tmp_path):
    """连线程都起不来时，批次账必须当场结清，不能把安装功能永久锁死。

    回归：原实现先置 `_apk_batch`、再逐个 `workers.spawn`。线程起不来
    （进程线程数耗尽 / 内存告急）时异常直接冒到 js_api 线程，账停在
    total=2、done=0：此后每次点「安装」都被「上一批安装还没结束」挡回去，
    `apk_state` 也停在 running（按钮一直转圈）—— 只能重启程序。
    """
    api._apk_path = _mk_apk(tmp_path)
    api.bus.take()                                   # 清掉构造期事件

    def boom(*a, **k):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(api.workers, "spawn", boom)
    res = api.apk_install()
    assert res["ok"] is True                          # 请求本身被接受
    assert api._apk_batch is None, "账没结清，后续安装会被永久拒绝"

    evs = api.bus.take() or []
    kinds = [(e["kind"], e["payload"]) for e in evs if e["kind"] == "apk_state"]
    assert {"running": False} in [p for _k, p in kinds], kinds
    texts = [e["payload"].get("text", "") for e in evs
             if e["kind"] == "status"]
    assert any("2 失败" in x for x in texts), texts

    # 允许再次安装（不是永久锁），且这次能真的跑起来
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)  # 只记账
    assert api.apk_install()["ok"] is True


def test_apk_worker_exception_still_settles_batch(api, monkeypatch, tmp_path):
    """worker 里抛未预期异常时同样要记账 —— 否则批次永远差一台。"""
    api._apk_path = _mk_apk(tmp_path)
    api.devices.device_checked = {"A1": True}
    api.bus.take()

    import backend.controllers.apk as apk_mod

    def boom(**kw):
        raise ValueError("参数拼装炸了")

    monkeypatch.setattr(apk_mod.apkinfo, "install_args", boom)
    api.apk_install()
    assert _wait(lambda: api._apk_batch is None), "异常路径把批次账卡住了"
    texts = _status_texts(api)
    assert any("安装失败" in x and "参数拼装炸了" in x for x in texts), texts


def test_apk_batch_counts_each_device_once(api):
    """同一台设备被记账两次时，只算一台。

    防御的是「worker 重跑 / 重复回调」：账上加两次会让 done 提前到 total，
    批次在另一台还没装完时就宣告结束。
    """
    api._apk_batch = {"total": 2, "done": 0, "ok": 0, "failed": [],
                      "seen": set(), "name": "a.apk"}
    ok = {"ok": True, "code": "", "message": "安装成功"}
    api._apk_batch_done("A1", ok, "/tmp/a.apk")
    api._apk_batch_done("A1", ok, "/tmp/a.apk")        # 重复回调
    assert api._apk_batch["done"] == 1
    assert api._apk_batch["ok"] == 1
    api.bus.clear()


def test_apk_install_allowed_again_after_batch_finishes(api, monkeypatch,
                                                        tmp_path):
    """批次结束后必须能再装一次（拒绝逻辑不能变成永久锁）。"""
    api._apk_path = _mk_apk(tmp_path)
    _patch_popen(monkeypatch, lambda cmd: _R("Success"))
    api.devices.device_checked = {"A1": True}
    assert api.apk_install()["ok"] is True
    assert _wait(lambda: api._apk_batch is None), "批次结束后账要清空"
    assert api.apk_install()["ok"] is True


def test_apk_shutdown_kills_running_install(api, monkeypatch, tmp_path):
    """关窗时必须 kill 在途 adb install，不能留孤儿进程继续装。

    回归：安装曾是 subprocess.run（daemon 线程里阻塞 300s）。关窗后线程随
    进程退出被硬杀，而 Windows 上 adb.exe 不随父进程退出 —— 用户在后台
    继续被装包，且没有进度提示。改为登记 Popen 后，shutdown 主动 kill。
    """
    api._apk_path = _mk_apk(tmp_path)
    api.devices.device_checked = {"A1": True}
    release = threading.Event()
    procs = []

    class _BlockingPopen:
        def __init__(self, cmd, **kw):
            self.args = list(cmd)
            self.killed = False
            procs.append(self)

        def communicate(self, timeout=None):
            release.wait(5)               # 卡住，模拟安装还在进行
            return "Success", ""

        def kill(self):
            self.killed = True
            release.set()                 # 模拟 kill 后管道断开

        def wait(self, timeout=None):
            return -9

        def poll(self):
            return None

    monkeypatch.setattr(ctrl.subprocess, "Popen", _BlockingPopen)
    assert api.apk_install()["ok"] is True
    assert _wait(lambda: procs), "安装进程没有启动"
    api.shutdown()
    # 用轮询等待而不是立刻断言：shutdown 的 kill 可能由收尾线程完成，全量跑时
    # 主线程抢到断言那一行时它未必已经执行（本用例单跑必过、全量偶发假失败）。
    assert _wait(lambda: procs[0].killed), "关窗没有终止在途 adb install"
    assert _wait(lambda: api._apk_batch is None), "批次账没有结清"


def test_apk_install_timeout_kills_proc(api, monkeypatch, tmp_path):
    """安装超时也必须 kill + wait，不能把 adb.exe 留在后台。"""
    api._apk_path = _mk_apk(tmp_path)
    api.devices.device_checked = {"A1": True}
    procs = []

    class _TimeoutPopen:
        def __init__(self, cmd, **kw):
            self.args = list(cmd)
            self.killed = False
            procs.append(self)

        def communicate(self, timeout=None):
            raise ctrl.subprocess.TimeoutExpired(self.args, timeout)

        def kill(self):
            self.killed = True

        def wait(self, timeout=None):
            return -9

        def poll(self):
            return None

    monkeypatch.setattr(ctrl.subprocess, "Popen", _TimeoutPopen)
    api.apk_install()
    assert _wait(lambda: procs and procs[0].killed), "超时没有 kill 安装进程"
    assert _wait(lambda: any("安装超时" in t for t in _status_texts(api)))
    assert _wait(lambda: api._apk_batch is None), "超时后批次账没有结清"


# ---------------------------------------------------------------- 诊断包
def test_diag_collect_rejects_without_device(api):
    api.devices.device_checked = {}
    res = api.diag_collect(None, True, 2000)
    assert res["ok"] is False and res["reason"] == "no_device"
    assert any("勾选" in t for t in _status_texts(api))


def test_diag_collect_runs_in_background_and_reports(api, monkeypatch, tmp_path):
    """正常路径：后台线程跑完 -> tool 事件带路径 + diag_state 复位 + toast 汇总。"""
    import core.diag as diag_mod

    calls = []

    def fake_collect(adb, serial, out_dir, **kw):
        calls.append((adb, serial, out_dir, kw))
        path = str(tmp_path / ("diag_%s.zip" % serial))
        return path, {"serial": serial, "device": {"model": "Pixel"},
                      "parts": [{"name": "device.txt", "ok": True}]}, None

    # controller 里 import 的是同一个模块对象，改它就是改调用方看到的 collect
    monkeypatch.setattr(diag_mod, "collect", fake_collect)
    api.devices.device_checked = {"A1": True}

    res = api.diag_collect(None, True, 5000)
    assert res["ok"] is True and res["devices"] == ["A1"]
    assert _wait(lambda: not api._diag_running)

    assert len(calls) == 1
    assert calls[0][1] == "A1"
    assert calls[0][3]["with_logcat"] is True
    assert calls[0][3]["logcat_lines"] == 5000

    events = api.bus.take()
    kinds = [e["kind"] for e in events]
    assert "diag_state" in kinds
    diag_states = [e["payload"]["running"] for e in events
                   if e["kind"] == "diag_state"]
    assert diag_states[0] is True and diag_states[-1] is False
    tools = [e["payload"] for e in events
             if e["kind"] == "tool" and e["payload"].get("type") == "diag"]
    assert tools and tools[0]["path"].endswith("diag_A1.zip")


def test_diag_collect_refuses_while_running(api, monkeypatch):
    """已有一批在收集时第二次点击直接拒绝（不要排队出两个时间点不同的包）。"""
    api._diag_running = True
    res = api.diag_collect(None, True, 2000)
    assert res["ok"] is False and res["reason"] == "busy"
    assert any("正在收集" in t for t in _status_texts(api))


def test_diag_collect_failure_reports_and_resets(api, monkeypatch):
    import core.diag as diag_mod

    monkeypatch.setattr(diag_mod, "collect",
                        lambda *a, **kw: (None, None, "保存目录不可写"))
    api.devices.device_checked = {"A1": True}
    api.diag_collect(None, False, 2000)
    assert _wait(lambda: not api._diag_running)
    texts = _status_texts(api)
    assert any("诊断包失败" in t for t in texts)


def test_diag_collect_survives_collect_exception(api, monkeypatch):
    """collect 自己抛异常时也要复位按钮态（否则「收集诊断包」永久锁死）。"""
    import core.diag as diag_mod

    def boom(*a, **kw):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(diag_mod, "collect", boom)
    api.devices.device_checked = {"A1": True}
    api.diag_collect(None, False, 2000)
    assert _wait(lambda: not api._diag_running)
    assert any("内部错误" in t for t in _status_texts(api))


def test_diag_options_reads_prefs(api):
    import core.prefs as prefs
    prefs.save_prefs({"diag_with_logcat": False, "diag_logcat_lines": 5000})
    opt = api.diag_options()
    assert opt["ok"] is True
    assert opt["with_logcat"] is False
    assert opt["logcat_lines"] == 5000
    assert opt["running"] is False


def test_wifi_connect_accepts_mdns_name_and_keeps_port(api, monkeypatch):
    """Android 11+ 的 mDNS 服务名能直接连，且不会把记住的端口改成默认值。

    回归两处：
      * 校验层把含下划线的 mDNS 名当「非法字符」拒绝，用户对着设备上显示的
        那串名字无从下手；
      * 记住地址时无条件写 wifi_port，mDNS 名没有端口、split_endpoint 回落
        5555，于是用户自定义过的端口被悄悄改回默认。
    """
    api.save_settings({"wifi_port": 6037})          # 先记住一个自定义端口
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return _R("connected to adb-26151FDF60083B-9tP4nl._adb-tls-connect._tcp")

    _patch_run(monkeypatch, fake_run)
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    name = "adb-26151FDF60083B-9tP4nl._adb-tls-connect._tcp"
    res = api.wifi_connect(name)
    assert res["ok"] is True, res
    assert res["address"] == name, "mDNS 名应原样下发（不追加 :5555）"
    assert _adb(calls, "adb", "connect")[0] == ["adb", "connect", name]
    # 端口保持用户设置，不被 mDNS 的「无端口」冲掉
    assert api.wifi_state()["port"] == 6037
    assert api.wifi_state()["recent"] == [name]


def test_device_info_reports_error_that_arrives_on_stdout(api, monkeypatch):
    """adb shell 把报错并进 stdout 时，不能解析成一张全空的信息表。

    回归：判据曾是「rc 非 0 **且 stdout 为空**」，而 `error: closed` 正好落在
    stdout —— 它被当成 getprop 输出照常解析，弹窗里一排空白行，用户看不到
    任何原因，只会以为设备就是这样。
    """
    _patch_run(monkeypatch, lambda cmd, **kw: _R("error: closed", "", 1))
    res = api.device_info("A1")
    assert res["ok"] is False
    assert "closed" in res["reason"]


def test_device_info_keeps_data_when_rc_is_nonzero(api, monkeypatch):
    """真读到内容时即使退出码非 0 也照常展示（别把能用的数据判成失败）。"""
    _patch_run(monkeypatch, lambda cmd, **kw: _R(_INFO_RAW, "", 1))
    res = api.device_info("A1")
    assert res["ok"] is True
    assert ["型号", "MI 11"] in res["rows"]


# ------------------------------------------- 配置只读时的「只差没说出来」
def test_wifi_connect_warns_when_recent_not_persisted(api, monkeypatch):
    """连上了但「最近连接」没落盘时必须提示，不能只留一句「已连接」。

    回归：_wifi_remember 直接 save_prefs 并吞掉异常。配置只读 / 被占用时，
    用户下次打开无线调试弹窗，最近地址是空的 —— 而刚才明明连上过。
    """
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "_atomic_write", lambda *a, **k: False)
    _patch_run(monkeypatch, lambda cmd, **kw: _R(
        "", "connected to 192.168.1.23:5555"))
    monkeypatch.setattr(api.workers, "spawn", lambda *a, **k: None)

    res = api.wifi_connect("192.168.1.23")
    assert res["ok"] is True                      # 连接本身不受影响
    texts = _status_texts(api)
    assert any("最近连接" in t and "没能写入" in t for t in texts), texts


def test_wifi_enable_warns_when_port_not_persisted(api, monkeypatch):
    """端口没记住时必须说清：下次开启会退回默认端口，而用户无从得知。"""
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "_atomic_write", lambda *a, **k: False)

    def fake_run(cmd, **kw):
        if len(cmd) > 3 and cmd[3] == "shell":
            return _R("default via 192.168.1.1 dev wlan0 src 192.168.1.23\n")
        return _R("", "restarting in TCP mode port: 6666")

    _patch_run(monkeypatch, fake_run)
    res = api.wifi_enable("A1", port=6666)
    assert res["ok"] is True
    assert any("端口没能写入" in t for t in _status_texts(api))


def test_diag_collect_not_locked_when_spawn_fails(api, monkeypatch):
    """线程起不来时必须回滚状态位，否则「收集诊断包」永久锁死。

    回归：`diag_collect` 先置 `_diag_running = True`、广播 `diag_state
    running=true`，然后才 spawn。spawn 抛异常（进程线程数耗尽 / 内存告急）时
    没有任何回滚 —— 之后每一次点击都被 busy 判断挡回去，提示写的是「请等当前
    这一批完成」，可那一批根本没开始，永远等不到；按钮也一直停在禁用态，
    只能重启程序。apk 安装早已有这层保护，诊断包当时漏了。
    """
    import core.diag as diag_mod

    real_spawn = api.workers.spawn

    def boom(*a, **kw):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(api.workers, "spawn", boom)
    api.devices.device_checked = {"A1": True}

    res = api.diag_collect(None, False, 2000)
    assert res["ok"] is False and res["reason"] == "spawn_error", res
    assert api._diag_running is False, "启动失败却没回滚：诊断包从此永久锁死"
    states = [e["payload"]["running"] for e in api.bus.take()
              if e["kind"] == "diag_state"]
    assert states and states[-1] is False, states

    # 恢复后再点一次：不能再被「正在收集中」挡回去（那正是锁死的表现）
    monkeypatch.setattr(api.workers, "spawn", real_spawn)
    monkeypatch.setattr(diag_mod, "collect",
                        lambda *a, **kw: (None, None, "测试跳过"))
    api.devices.device_checked = {"A1": True}
    res2 = api.diag_collect(None, False, 2000)
    assert res2.get("reason") != "busy", res2
    assert _wait(lambda: not api._diag_running)


def test_device_info_returns_busy_when_adb_io_lock_held(api, monkeypatch):
    """adb_io_lock 被别的操作占用时，设备信息 shell 不应并发压设备。"""
    import threading
    from backend.controllers import deviceinfo as dinfo_mod
    lock = api.devices.adb_io_lock
    ready = threading.Event()
    release = threading.Event()

    def holder():
        lock.acquire()
        ready.set()
        release.wait(2.0)
        lock.release()

    th = threading.Thread(target=holder, daemon=True)
    th.start()
    assert ready.wait(1.0)
    monkeypatch.setattr(dinfo_mod, "_INFO_LOCK_TIMEOUT_S", 0.05)
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(_INFO_RAW))
    try:
        res = api.device_info("A1")
    finally:
        release.set()
        th.join(2.0)
    assert res["ok"] is False
    assert "忙" in res["reason"] or "稍后" in res["reason"]
    assert calls == [], "拿不到 IO 锁时不得执行 adb shell"
    assert lock.acquire(blocking=False), "异常/拒绝路径不能泄漏锁"
    lock.release()
