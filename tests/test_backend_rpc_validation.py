# -*- coding: utf-8 -*-
"""RPC 边界类型校验回归：畸形 JSON 参数应返回可读的 ok=False，而不是抛内部异常。

前端正常路径总会传正确类型，但 js_api 桥可被自动化脚本 / 手工 JSON 直调；
过去这些入口直接对参数做 .strip() / dict 键索引 / int()，异常经 _wrap_api
只留一条 api.error 日志，调用方拿到「调用后端失败」，界面既无提示也无法自愈。
"""
import pytest

from backend.controller import WebApi


@pytest.fixture
def api():
    return WebApi(auto_update=False, session_factory=lambda **kw: None)


@pytest.mark.parametrize("bad", [1, True, 1.5, ["echo hi"], {"cmd": "echo hi"}])
def test_run_custom_rejects_non_string(api, bad):
    res = api.run_custom(bad)
    assert res["ok"] is False and "文本" in res["reason"], res


@pytest.mark.parametrize("bad", [1, True, 1.5, {"id": "c1"}])
def test_save_commands_rejects_non_list(api, bad):
    res = api.save_commands(bad)
    assert res["ok"] is False and "格式" in res["reason"], res


@pytest.mark.parametrize("bad", [["A1"], {"serial": "A1"}, 1, True])
def test_file_list_rejects_non_string_serial(api, bad):
    res = api.file_list(bad, "/sdcard")
    assert res == {"ok": False, "reason": "no_device"}, res
    assert not api._file_dir and not api._file_req


@pytest.mark.parametrize("bad", [["A1"], {"serial": "A1"}, 1, True])
def test_file_op_rejects_non_string_serial(api, bad):
    res = api.file_mkdir(bad, "/sdcard/new")
    assert res == {"ok": False, "reason": "no_device"}, res


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), "abc", [], {}])
def test_file_upload_chunk_rejects_bad_index(api, bad):
    res = api.file_upload_chunk("A1", "a.bin", "/sdcard/a.bin", "t-1",
                                bad, 2, "aGk=")
    assert res["ok"] is False and "分片序号非法" in res["reason"], res


@pytest.mark.parametrize("bad", [1, True, ["192.168.1.1"], {"addr": "x"}])
def test_wifi_disconnect_rejects_non_string(api, bad):
    res = api.wifi_disconnect(bad)
    assert res["ok"] is False and "格式" in res["reason"], res


@pytest.mark.parametrize("bad_serial", [["A1"], {"serial": "A1"}, 1])
def test_logcat_start_rejects_non_string_serial(api, bad_serial):
    res = api.logcat_start(bad_serial, ["main"])
    assert res == {"ok": False, "reason": "no_device"}, res


@pytest.mark.parametrize("bad_buffers", [1, True, "main", [1], {"main": 1}])
def test_logcat_start_rejects_bad_buffers(api, bad_buffers):
    res = api.logcat_start("A1", bad_buffers)
    assert res == {"ok": False, "reason": "invalid_buffers"}, res


@pytest.mark.parametrize("bad_level", [1, True, {}, ["V", 3]])
def test_logcat_start_rejects_bad_level_filter(api, bad_level):
    res = api.logcat_start("A1", ["main"], level_filter=bad_level)
    assert res == {"ok": False, "reason": "invalid_level_filter"}, res


@pytest.mark.parametrize("bad_serial", [["A1"], {"serial": "A1"}, 1])
def test_logcat_stop_rejects_non_string_serial(api, bad_serial):
    res = api.logcat_stop(bad_serial)
    assert res == {"ok": False, "reason": "no_device"}, res


# ---- 第 103 轮：桥接层统一参数防线，覆盖 15 个 mixin 的漏网入口 ----
@pytest.mark.parametrize("method,args", [
    ("device_info", ({"serial": "A1"},)),
    ("device_overview", ([1],)),
    ("appmgr_list", (True,)),
    ("appmgr_action", ({"a": 1}, "uninstall", "com.x")),
    ("file_transfer_cancel", ({"a": 1},)),
    ("file_upload_path", (True, float("inf"), "/sdcard/a.bin")),
    ("logcat_pidof", (1, ["com.x"])),
    ("mirror_start", ([1],)),
    ("perf_list_packages", ({"a": 1},)),
    ("perf_start", (True,)),
    ("perf_stop", ([1],)),
    ("toggle_device", ({"a": 1}, True)),
    ("wifi_enable", (float("inf"),)),
    ("ui_dump", ([1],)),
    ("screenshot_data", (True,)),
    ("update_open", ({"a": 1},)),
])
def test_bridge_contains_malformed_arg_errors(api, method, args):
    res = getattr(api, method)(*args)
    assert isinstance(res, dict) and res.get("ok") is False, (method, res)
    assert res.get("reason"), (method, res)


def test_runtime_log_recent_non_finite_limit_falls_back(api):
    """limit=Infinity（JSON 1e999）应回退默认条数，而不是抛 OverflowError
    被桥接层吞成「参数格式不正确」——本方法契约是非数字回退默认。"""
    res = api.runtime_log_recent(float("inf"))
    assert res.get("ok") is True and isinstance(res.get("lines"), list), res


def test_wifi_enable_non_finite_port_falls_back_to_default(api):
    """port=Infinity 应回退默认端口并继续走设备校验，而不是参数错误。"""
    res = api.wifi_enable(None, float("inf"))
    assert res.get("reason") != "参数格式不正确", res
    assert res.get("ok") is False and "设备" in res.get("reason", ""), res


def test_bridge_logs_malformed_arg_error(api, monkeypatch):
    seen = []
    monkeypatch.setattr("backend.controllers.base._rlog.error",
                        lambda *a, **k: seen.append((a, k)))
    res = api.device_info({"serial": "A1"})
    assert res == {"ok": False, "reason": "参数格式不正确"}, res
    assert seen and seen[0][1].get("method") == "device_info"


def test_bridge_keeps_system_exception_semantics(monkeypatch):
    """底层系统异常仍按原语义上抛，不被参数防线吞掉。"""
    def boom(self):
        raise OSError("adb 进程异常")

    monkeypatch.setattr(WebApi, "get_manual", boom)
    api = WebApi(auto_update=False, session_factory=lambda **kw: None)
    with pytest.raises(OSError, match="adb 进程异常"):
        api.get_manual()
