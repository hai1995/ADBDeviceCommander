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
