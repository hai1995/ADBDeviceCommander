# -*- coding: utf-8 -*-
"""core.path_complete 的纯逻辑 + WebApi.cmd_complete 集成测试。

Tab 路径补全曾缺失：输入 `cd D:\\Data\\E_Tool\\des` 按 Tab 无反应。这些测试
锁定三件事：①光标 token 的分词（含引号路径）；②路径拆分在 Linux CI 上对
Windows 路径也给出一致答案；③目录优先 / 前缀过滤 / 数量有界 / 异常收敛。
"""
import os

from core import path_complete as pc


def test_current_token_plain():
    s = "cd D:\\Data\\des"
    assert pc.current_token(s, len(s)) == ("D:\\Data\\des", 3)
    s2 = "adb shell pm"
    assert pc.current_token(s2, len(s2)) == ("pm", 10)
    assert pc.current_token("", 0) == ("", 0)


def test_current_token_cursor_in_middle():
    # 光标停在中间：只认左侧，右侧整段保留（前端据此精确替换）
    s = "cd D:\\Data\\desX"
    assert pc.current_token(s, len(s) - 1) == ("D:\\Data\\des", 3)


def test_current_token_quoted_path_with_spaces():
    # 引号内空格不分词
    s = 'cd "C:\\Program Files\\Git\\bin"'
    tok, start = pc.current_token(s, len(s))
    assert tok == '"C:\\Program Files\\Git\\bin"'
    assert start == 3


def test_looks_like_path():
    for t in ["D:\\Data", "./adb", "..\\x", "/usr/bin", "~\\docs", "C:foo",
              "\\\\server\\share", '"C:\\Program Files"']:
        assert pc.looks_like_path(t) is True, t
    for t in ["cd", "adb", "-v", "Get-ChildItem", "1000", ""]:
        assert pc.looks_like_path(t) is False, t


def test_split_path_windows_absolute_on_any_platform():
    d, prefix, sep, head = pc.split_path("D:\\Data\\E_Tool\\des", "/home/u")
    assert d == "D:\\Data\\E_Tool\\"
    assert prefix == "des"
    assert head == "D:\\Data\\E_Tool\\"


def test_split_path_relative_uses_cwd():
    d, prefix, _sep, head = pc.split_path("desktop/1207", "/home/u")
    assert d == os.path.join("/home/u", "desktop/")
    assert prefix == "1207"
    assert head == "desktop/"


def test_split_path_no_separator():
    d, prefix, _sep, head = pc.split_path("des", "/home/u")
    assert d == "/home/u"
    assert prefix == "des"
    assert head == ""


def test_split_path_expands_home():
    """`~` 必须展开成用户主目录，否则 `~\\docs<Tab>` 永远列不出东西。"""
    d, prefix, _sep, _head = pc.split_path("~/docs", "/tmp")
    assert d == os.path.expanduser("~/")
    assert prefix == "docs"


def test_complete_keeps_directory_head(tmp_path):
    """候选必须带目录前缀：前端整段替换 token，只回名称会把 `D:\\Data\\` 吃掉。"""
    base = tmp_path / "Data"
    (base / "Test").mkdir(parents=True)
    token = str(base) + os.sep + "Te"
    line = "cd " + token
    r = pc.complete(line, len(line), str(tmp_path))
    assert r["is_path"] is True
    assert str(base) + os.sep + "Test" + os.sep in r["items"]


def test_complete_keeps_quoted_directory_head(tmp_path):
    """带引号的路径补全后仍要是一个完整字面量（前缀 + 右引号都不能丢）。"""
    base = tmp_path / "Program Files"
    (base / "Git").mkdir(parents=True)
    token = '"' + str(base) + os.sep + 'Gi"'
    line = "cd " + token
    r = pc.complete(line, len(line), str(tmp_path))
    assert r["is_path"] is True
    want = '"' + str(base) + os.sep + "Git" + os.sep + '"'
    assert want in r["items"]


def test_complete_unclosed_quote_keeps_directory_head(tmp_path):
    """只输左引号就按 Tab 也要能补：未闭合引号不能破坏目录绝对化。

    回归：`split_path` 只剥「成对」引号，`cd "D:\\Program Files\\Gi<Tab>`
    的左引号留在 head 里，`ntpath.isabs` 判 False → 目录被当相对 cwd，
    scandir 必然失败、候选恒空。
    """
    base = tmp_path / "Program Files"
    (base / "Git").mkdir(parents=True)
    token = '"' + str(base) + os.sep + "Gi"          # 故意不闭合
    line = "cd " + token
    r = pc.complete(line, len(line), str(tmp_path))
    assert r["is_path"] is True
    assert '"' + str(base) + os.sep + "Git" + os.sep in r["items"], r["items"]


def test_split_path_quoted():
    d, prefix, _sep, head = pc.split_path('"C:\\Program Files\\Gi"', "x")
    assert d == "C:\\Program Files\\"
    assert prefix == "Gi"
    assert head == "C:\\Program Files\\"


def test_list_candidates_dirs_first_prefixed_and_bounded(tmp_path):
    (tmp_path / "desktop").mkdir()
    (tmp_path / "debug").mkdir()
    (tmp_path / "desk.txt").write_text("x")
    (tmp_path / "device.log").write_text("x")
    (tmp_path / "other").mkdir()
    items = pc.list_candidates(str(tmp_path), "de", "/")
    # 目录优先（带 / 后缀），再文件；other 不匹配前缀
    assert items == ["debug/", "desktop/", "desk.txt", "device.log"]


def test_list_candidates_bounded(tmp_path):
    for i in range(pc.MAX_CANDIDATES + 10):
        (tmp_path / f"f{i:04d}").write_text("x")
    assert len(pc.list_candidates(str(tmp_path), "", "/")) == pc.MAX_CANDIDATES


def test_list_candidates_missing_dir_returns_empty(tmp_path):
    assert pc.list_candidates(str(tmp_path / "nope"), "", "/") == []


def test_complete_dispatch(tmp_path):
    (tmp_path / "desktop").mkdir()
    (tmp_path / "desk.txt").write_text("x")
    r = pc.complete("cd desk", 7, str(tmp_path))
    assert r["is_path"] is True
    assert r["start"] == 3
    assert "desktop/" in r["items"] and "desk.txt" in r["items"]
    # 命令名 token 不进文件系统
    r2 = pc.complete("cd", 2, str(tmp_path))
    assert r2["is_path"] is False and r2["items"] == []


def test_webapi_cmd_complete_and_cwd():
    from backend.controller import WebApi

    class FakeSession:
        current_dir = os.getcwd()
        in_interactive_shell = False

        def kill(self):
            pass

    api = WebApi(session_factory=lambda **kw: FakeSession(), auto_update=False)
    cwd = api.cmd_cwd("w1")
    assert cwd["ok"] is True and cwd["ws"] == "w1"
    (root := os.getcwd())
    assert cwd["cwd"] == root
    r = api.cmd_complete("cd " + root + os.sep, len("cd " + root + os.sep), "w1")
    assert r["ok"] is True and r["is_path"] is True
    assert isinstance(r["items"], list)
