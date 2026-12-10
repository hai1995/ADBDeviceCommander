# -*- coding: utf-8 -*-
"""adb 多路径：偏好清洗 + 下拉列举 / 增删 / 切换生效 的行为测试。

覆盖用户诉求：可登记多个 adb 路径、下拉选中即切换（杀旧 server → 生效新 →
回测 → 刷设备）、防呆容错（路径不存在 / 无 adb / 重复 / 上限 / 移除当前项回退 /
录制中拒绝切换 / 关停中拒绝）。
"""
import json
import os

import pytest

import core.prefs as prefs
from backend.controller import WebApi
from conftest import patch_ctrl


# ---------------------------------------------------------------------------
# 偏好层：规整 / 去重 / 上限 / 容错
# ---------------------------------------------------------------------------
def test_normalize_adb_dir_variants():
    assert prefs.normalize_adb_dir(r'  "C:\sdk\platform-tools"  ') == r"C:\sdk\platform-tools"
    assert prefs.normalize_adb_dir("/home/me/platform-tools/adb.exe") == "/home/me/platform-tools"
    # 不带扩展名的 adb 目录名不被误剥
    assert prefs.normalize_adb_dir("/opt/adb") == "/opt/adb"
    assert prefs.normalize_adb_dir(123) == ""
    assert prefs.normalize_adb_dir("  ") == ""


def test_parse_adb_dirs_dedupe_and_cap():
    # exe 全路径归到父目录后与目录去重；非字符串 / 空串被丢弃。
    case_variants = [r"C:\sdk\pt", r"C:\SDK\pt"] if os.name == "nt" else ["/sdk/pt", "/SDK/pt"]
    raw = json.dumps(case_variants + [
        "", 3, None, "   ",
        r"D:\other\adb.exe", r"D:\other",
    ])
    out = prefs.parse_adb_dirs(raw)
    # 大小写变体按平台语义去重（Windows 不敏感 → 1 条；POSIX 敏感 → 2 条）
    assert len([p for p in out if p.lower().endswith("pt")]) == (1 if os.name == "nt" else 2)
    assert r"D:\other" in out
    assert out[-1].endswith("other")
    assert len(out) <= prefs.MAX_ADB_DIRS
    # 超过上限截断
    many = json.dumps([f"/sdk/pt{i}" for i in range(prefs.MAX_ADB_DIRS + 10)])
    assert len(prefs.parse_adb_dirs(many)) == prefs.MAX_ADB_DIRS


def test_parse_adb_dirs_bad_json_is_tolerant():
    assert prefs.parse_adb_dirs("{not json") == []
    assert prefs.parse_adb_dirs('"just a string"') == []
    assert prefs.parse_adb_dirs("") == []
    assert prefs.parse_adb_dirs(None) == []


def test_sanitize_corrects_broken_adb_dirs():
    clean, warns = prefs.sanitize_prefs({"adb_dirs": '["/sdk/pt", "/sdk/pt", 5, ""]'})
    assert clean["adb_dirs"] == json.dumps(["/sdk/pt"])
    assert any("adb_dirs" in w for w in warns)
    # 等价写法不误报
    clean2, warns2 = prefs.sanitize_prefs({"adb_dirs": '["/sdk/pt", "/sdk/other"]'})
    assert clean2["adb_dirs"] == '["/sdk/pt", "/sdk/other"]'
    assert warns2 == []


# ---------------------------------------------------------------------------
# 控制器层：用临时目录造两个「装了 adb」的 SDK，避免真机依赖
# ---------------------------------------------------------------------------
@pytest.fixture
def sdk_dirs(tmp_path):
    a = tmp_path / "sdkA" / "platform-tools"
    b = tmp_path / "sdkB" / "platform-tools"
    for d in (a, b):
        d.mkdir(parents=True)
        (d / "adb").write_text("", encoding="utf-8")
    return str(a), str(b)


@pytest.fixture
def api(tmp_path, monkeypatch):
    cfg = str(tmp_path / "config.json")
    monkeypatch.setattr(prefs, "prefs_path", lambda: cfg)
    patch_ctrl(monkeypatch, "prefs_path", lambda: cfg)
    obj = WebApi(auto_update=False)
    # 全用例不给真 adb 探测机会：默认不可用，个别用例自己覆盖
    patch_ctrl(monkeypatch, "_probe_adb_stub", None)  # noqa: F841  占位保持 patch 通路一致
    return obj


def _stub_probe(monkeypatch, ok=True, version="Android Debug Bridge 1.0.41"):
    patch_ctrl(monkeypatch, "_probe_adb", lambda self: {
        "ok": ok, "version": version if ok else "", "path": "adb"})


def _stub_subprocess(monkeypatch, calls):
    class R:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(argv, **kw):
        calls.append(list(argv))
        return R()

    patch_ctrl(monkeypatch, "subprocess", type("S", (), {"run": staticmethod(fake_run)})())


def test_list_empty_and_system_path_option(api):
    res = api.adb_path_list()
    assert res["ok"] is True
    assert res["active"] == ""
    assert res["paths"] == []


def test_add_dedupe_and_nonexistent(api, sdk_dirs, monkeypatch):
    a, b = sdk_dirs
    _stub_probe(monkeypatch)
    ok = api.adb_path_add(a)
    assert ok["ok"] is True and ok["added"] is True
    assert [p["path"] for p in ok["paths"]] == [a]
    # 重复添加：added=False，不新增
    again = api.adb_path_add(a)
    assert again["ok"] is True and again["added"] is False
    assert len(again["paths"]) == 1
    # 第二个路径
    second = api.adb_path_add(b)
    assert second["added"] is True and len(second["paths"]) == 2
    # 不存在的路径 / 没 adb 的目录
    assert api.adb_path_add(a + "_missing")["reason"] == "not_found"
    empty_dir = os.path.dirname(a)
    assert api.adb_path_add(empty_dir)["reason"] == "no_adb"


def test_select_switches_kills_old_applies_new_refreshes(api, sdk_dirs, monkeypatch):
    a, b = sdk_dirs
    calls = []
    _stub_subprocess(monkeypatch, calls)
    _stub_probe(monkeypatch, version="version 35.0.0")
    patched = {}

    def fake_apply(d, env=None):
        patched["dir"] = d
        return True

    patch_ctrl(monkeypatch, "apply_adb_dir", fake_apply)
    refreshed = []
    api.devices.refresh = lambda adb, verbose: refreshed.append(adb)
    monkeypatch.setattr(api.workers, "spawn", lambda key, fn, *a, **k: fn(*a, **k))

    api.adb_path_add(a)
    api.adb_path_add(b)
    res = api.adb_path_select(b)

    assert res["ok"] is True
    assert res["active"] == b
    assert patched["dir"] == b                    # 新目录在 PATH 生效
    # kill-server 用旧 adb，start-server 用新 adb —— 两次调用都发生
    assert any("kill-server" in c for c in calls)
    assert any("start-server" in c for c in calls)
    assert refreshed and refreshed[-1]            # 立即刷设备
    assert prefs.load_prefs()["adb_dir"] == b     # 落盘当前生效项


def test_select_system_path_clears_active(api, sdk_dirs, monkeypatch):
    a, _ = sdk_dirs
    calls = []
    _stub_subprocess(monkeypatch, calls)
    _stub_probe(monkeypatch, ok=False)
    patch_ctrl(monkeypatch, "apply_adb_dir", lambda d, env=None: True)
    monkeypatch.setattr(api.workers, "spawn", lambda key, fn, *a, **k: None)
    api.adb_path_add(a)
    api.adb_path_select(a)
    res = api.adb_path_select("")                 # 回到系统 PATH
    assert res["ok"] is True and res["active"] == ""
    assert prefs.load_prefs()["adb_dir"] == ""
    assert any("kill-server" in c for c in calls)


def test_remove_active_falls_back_to_first(api, sdk_dirs, monkeypatch):
    a, b = sdk_dirs
    calls = []
    _stub_subprocess(monkeypatch, calls)
    _stub_probe(monkeypatch)
    patch_ctrl(monkeypatch, "apply_adb_dir", lambda d, env=None: True)
    monkeypatch.setattr(api.workers, "spawn", lambda key, fn, *a, **k: None)
    api.adb_path_add(a)
    api.adb_path_add(b)
    api.adb_path_select(b)                        # 当前生效 = b
    res = api.adb_path_remove(b)
    assert res["ok"] is True
    assert res["active"] == a                     # 回退到剩下第一项
    assert [p["path"] for p in res["paths"]] == [a]
    assert any("kill-server" in c for c in calls)


def test_remove_last_falls_back_to_system_path(api, sdk_dirs, monkeypatch):
    a, _ = sdk_dirs
    _stub_subprocess(monkeypatch, [])
    _stub_probe(monkeypatch, ok=False)
    patch_ctrl(monkeypatch, "apply_adb_dir", lambda d, env=None: True)
    monkeypatch.setattr(api.workers, "spawn", lambda key, fn, *a, **k: None)
    api.adb_path_add(a)
    api.adb_path_select(a)
    res = api.adb_path_remove(a)
    assert res["ok"] is True
    assert res["active"] == ""
    assert res["paths"] == []


def test_remove_non_active_keeps_current(api, sdk_dirs, monkeypatch):
    a, b = sdk_dirs
    _stub_subprocess(monkeypatch, [])
    _stub_probe(monkeypatch)
    patch_ctrl(monkeypatch, "apply_adb_dir", lambda d, env=None: True)
    monkeypatch.setattr(api.workers, "spawn", lambda key, fn, *a, **k: None)
    api.adb_path_add(a)
    api.adb_path_add(b)
    api.adb_path_select(a)                        # 当前生效 = a
    res = api.adb_path_remove(b)                  # 移除非生效项
    assert res["ok"] is True
    assert res["active"] == a
    assert [p["path"] for p in res["paths"]] == [a]


def test_refuse_switch_while_busy(api, sdk_dirs, monkeypatch):
    a, b = sdk_dirs
    _stub_subprocess(monkeypatch, [])
    _stub_probe(monkeypatch)
    monkeypatch.setattr(api, "_has_inflight_adb_sessions", lambda: True)
    api.adb_path_add(a)
    api.adb_path_add(b)
    api.adb_path_select(a)
    res = api.adb_path_select(b)
    assert res["ok"] is False and res["reason"] == "busy"


def test_refuse_all_actions_while_shutting_down(api, sdk_dirs):
    a, _ = sdk_dirs
    api.state.shutting_down = True
    assert api.adb_path_list()["ok"] is False
    assert api.adb_path_add(a)["ok"] is False
    assert api.adb_path_remove(a)["ok"] is False
    assert api.adb_path_select(a)["ok"] is False
    assert api.adb_path_pick()["ok"] is False


def test_switch_refuses_unusable_target_without_killing_server(api, sdk_dirs,
                                                               monkeypatch):
    """目标目录里的 adb 已不存在：必须直接拒绝，绝不能先杀 server。

    先 kill-server 再发现新路径不可用，会让所有设备白白掉线，且新 server
    起不来（之后每条 adb 命令都失败）—— 比「切换失败」严重得多。
    """
    _, b = sdk_dirs
    calls = []
    _stub_subprocess(monkeypatch, calls)
    os.remove(os.path.join(b, "adb"))
    res = api._do_switch_adb(b, [b])
    assert res["ok"] is False and res["reason"] == "no_adb"
    assert calls == [], "目标不可用却先跑了 kill-server，会让所有设备白白掉线"


def test_remove_active_skips_stale_candidate(api, sdk_dirs, monkeypatch):
    """移除生效项时，回退候选的 adb 已被删除 → 跳过它回到系统 PATH。"""
    a, b = sdk_dirs
    calls = []
    _stub_subprocess(monkeypatch, calls)
    _stub_probe(monkeypatch)
    patch_ctrl(monkeypatch, "apply_adb_dir", lambda d, env=None: True)
    monkeypatch.setattr(api.workers, "spawn", lambda key, fn, *a, **k: None)
    api.adb_path_add(a)
    api.adb_path_add(b)
    api.adb_path_select(a)                 # 当前生效 = a
    os.remove(os.path.join(b, "adb"))      # b 事后被破坏
    res = api.adb_path_remove(a)
    assert res["ok"] is True and res["active"] == ""
    assert prefs.load_prefs()["adb_dir"] == ""
