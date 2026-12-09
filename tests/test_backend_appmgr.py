# -*- coding: utf-8 -*-
"""应用管理 API 单测：动作白名单 / 包名校验 / 命令落点正确。

全部桩掉 subprocess（不真跑 adb），只验证：
  * 合法动作下发到 adb shell 的 token 正确（-s 有没有、pm/am 参数顺序）；
  * 非法动作 / 非法包名被拒，绝不进 adb（安全边界）；
  * 列表解析与失败原因翻译。
"""
import pytest

import backend.controller as ctrl
from backend.controller import WebApi
from core import appmgr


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
# core.appmgr 纯逻辑（安全边界）
# --------------------------------------------------------------------------- #
def test_valid_package_whitelist():
    assert appmgr.valid_package("com.foo.bar")
    assert appmgr.valid_package("com.foo_Bar1")
    assert not appmgr.valid_package("")
    assert not appmgr.valid_package("com.foo;rm -rf /")
    assert not appmgr.valid_package("com foo")
    assert not appmgr.valid_package("-p")
    # 尾部换行：$ 会在末尾换行前匹配从而误放行，必须用 \Z 拒绝，
    # 否则 build() 会把它当包名拼进设备端 shell 命令。
    assert not appmgr.valid_package("com.foo\n")
    assert not appmgr.valid_package("com.foo\r\n")


def test_build_actions_tokens():
    assert appmgr.build("launch", "com.foo") == [
        "monkey", "-p", "com.foo", "-c",
        "android.intent.category.LAUNCHER", "1"]
    assert appmgr.build("force_stop", "com.foo") == ["am", "force-stop", "com.foo"]
    assert appmgr.build("clear", "com.foo") == ["pm", "clear", "com.foo"]
    assert appmgr.build("disable", "com.foo") == [
        "pm", "disable-user", "--user", "0", "com.foo"]
    assert appmgr.build("enable", "com.foo") == ["pm", "enable", "com.foo"]
    assert appmgr.build("uninstall", "com.foo") == ["pm", "uninstall", "com.foo"]


def test_build_rejects_bad_action_or_package():
    assert appmgr.build("shell", "com.foo") is None       # 未知动作
    assert appmgr.build("launch", "com.foo;id") is None   # 非法包名
    assert appmgr.is_destructive("clear") is True
    assert appmgr.is_destructive("launch") is False
    # 未知动作保守按破坏性处理
    assert appmgr.is_destructive("whatever") is True


# --------------------------------------------------------------------------- #
# WebApi.appmgr_action
# --------------------------------------------------------------------------- #
def test_appmgr_action_builds_adb_shell_command(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    res = api.appmgr_action("A1", "com.foo.bar", "force_stop")
    assert res["ok"] is True
    assert calls == [["adb", "-s", "A1", "shell", "am", "force-stop", "com.foo.bar"]]


def test_appmgr_action_defaults_to_first_controlled_device(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    res = api.appmgr_action(None, "com.foo", "launch")
    assert res["ok"] is True
    assert calls[0][:3] == ["adb", "-s", "A1"]


def test_appmgr_action_rejects_bad_action(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    res = api.appmgr_action("A1", "com.foo", "rm_rf")
    assert res["ok"] is False
    assert not calls, "非法动作绝不能下发到 adb"


def test_appmgr_action_rejects_bad_package(api, monkeypatch):
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R(""))
    res = api.appmgr_action("A1", "com.foo; id", "launch")
    assert res["ok"] is False
    assert not calls, "含 shell 元字符的包名绝不能下发到 adb"


def test_appmgr_action_reports_adb_failure(api, monkeypatch):
    _patch_run(monkeypatch, lambda cmd, **kw: _R("", "error: device offline", 1))
    res = api.appmgr_action("A1", "com.foo", "clear")
    assert res["ok"] is False
    assert "offline" in res["reason"] or "失败" in res["reason"]


def test_appmgr_action_reports_pm_failure_with_zero_exit(api, monkeypatch):
    """pm uninstall/clear 失败时常以 0 退出，只在 stdout 打 Failure。

    旧实现只看 returncode，会把失败当成功，前端据此把应用从列表移除。
    """
    _patch_run(monkeypatch, lambda cmd, **kw: _R(
        "Failure [DELETE_FAILED_USER_RESTRICTED]", "", 0))
    res = api.appmgr_action("A1", "com.foo", "uninstall")
    assert res["ok"] is False
    assert "DELETE_FAILED" in res["reason"]


def test_appmgr_action_empty_output_nonzero_is_failure(api, monkeypatch):
    """非零退出码且无输出：不能再落回“成功”。"""
    _patch_run(monkeypatch, lambda cmd, **kw: _R("", "", 1))
    res = api.appmgr_action("A1", "com.foo", "clear")
    assert res["ok"] is False
    assert "退出码" in res["reason"]


def test_appmgr_action_rejects_inflight_same_package(api, monkeypatch):
    """同一 (设备,包) 连点不得并发下发 pm uninstall/clear。"""
    calls = []
    _patch_run(monkeypatch, lambda cmd, **kw: calls.append(cmd) or _R("Success"))
    api._appmgr_inflight.add(("A1", "com.foo"))
    res = api.appmgr_action("A1", "com.foo", "clear")
    assert res["ok"] is False and "正在" in res["reason"]
    assert not calls, "在途动作未结束时不能再起 adb"
    # 正常动作结束后释放锁，后续仍可操作
    api._appmgr_inflight.clear()
    res = api.appmgr_action("A1", "com.foo", "clear")
    assert res["ok"] is True
    assert ("A1", "com.foo") not in api._appmgr_inflight


def test_appmgr_action_timeout(api, monkeypatch):
    import subprocess
    def boom(*a, **k):
        raise subprocess.TimeoutExpired(a[0] if a else "adb", 10)
    _patch_run(monkeypatch, boom)
    res = api.appmgr_action("A1", "com.foo", "uninstall")
    assert res["ok"] is False
    assert "超时" in res["reason"]


def test_appmgr_list_reuses_pkg_service(api, monkeypatch):
    """列表直接复用 perf_service.list_packages 的解析结果。"""
    import backend.controllers.appmgr as am
    monkeypatch.setattr(am, "perf_list_packages",
                        lambda adb, serial: {
                            "ok": True, "third": ["com.a"], "system": ["android"], "total": 2,
                        })
    res = api.appmgr_list("A1", include_system=False)
    assert res["ok"] is True
    assert res["packages"] == ["com.a"]
    res2 = api.appmgr_list("A1", include_system=True)
    assert res2["packages"] == ["android", "com.a"]  # 合并后排序去重


def test_appmgr_list_emits_authoritative_destructive_actions(api, monkeypatch):
    """[功能完整性守卫] appmgr_list 必须下发 core.ACTIONS 的破坏性动作清单。

    前端据此决定二次确认与警示样式；此前前端写死一份，后端新增破坏性动作时
    不会同步。这里锁定清单来自单一数据源，杜绝两份清单漂移。
    """
    import backend.controllers.appmgr as am
    monkeypatch.setattr(am, "perf_list_packages",
                        lambda adb, serial: {"ok": True, "third": ["com.a"],
                                             "system": [], "total": 1})
    res = api.appmgr_list("A1")
    # 下发值与 core 权威判定逐项一致
    expected = sorted(k for k in appmgr.ACTIONS if appmgr.is_destructive(k))
    assert sorted(res["destructive_actions"]) == expected
    assert set(res["destructive_actions"]) == {"clear", "disable", "uninstall"}
    # 非破坏性动作不得混入
    assert "launch" not in res["destructive_actions"]
    assert "enable" not in res["destructive_actions"]


def test_appmgr_list_no_device(api, monkeypatch):
    api.devices.device_checked = {}
    res = api.appmgr_list(None)
    assert res["ok"] is False
