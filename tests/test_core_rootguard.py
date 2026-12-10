# -*- coding: utf-8 -*-
"""core.rootguard —— root/unroot 命令识别 + 设备 root 状态查询单测。"""

import pytest

import core.rootguard as rg


# ---------------------------------------------------------------------------
# root_intent：命令识别
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("cmd,expect", [
    ("adb root", "root"),
    ("adb.exe root", "root"),
    ("adb -s A1 root", "root"),
    ("adb -s 192.168.1.5:5555 root", "root"),
    ("adb root && adb shell xx", "root"),          # 复合命令同样会重启 adbd
    ("adb root; adb remount", "root"),
    ("adb unroot", "unroot"),
    ("adb -s A1 unroot", "unroot"),
    ("  adb   root  ", "root"),
])
def test_root_intent_detected(cmd, expect):
    assert rg.root_intent(cmd) == expect


@pytest.mark.parametrize("cmd", [
    "adb devices",
    "adb shell id -u",
    "adb shell root",            # root 不是 shell 子命令，不能误判
    "adb roots",                 # 词边界：不匹配 roots
    "adb unrooted",              # 词边界：不匹配 unrooted
    "myadb root",                # 前边界：不是独立 adb
    "adb-shell root",
    'echo "adb root"',           # 引号内：仅回显字符串，不下发
    'git commit -m "adb root 修复"',   # 引号内：提交信息里提到 root
    "$cmd = 'adb root'",         # 变量/字符串赋值里的字样
    "adb remount",
    "adb reboot",
    "git status",
    "",
])
def test_root_intent_not_detected(cmd):
    assert rg.root_intent(cmd) is None


# ---------------------------------------------------------------------------
# device_is_root：状态查询
# ---------------------------------------------------------------------------
def _fake_run(monkeypatch, replies):
    """按命令内容返回预置 replies 的 subprocess.run 替身，并记录调用。"""
    seen = []

    def fake_run(cmd, **kw):
        seen.append(list(cmd))
        for key, (rc, out) in replies.items():
            if key in cmd:
                return type("R", (), {"returncode": rc, "stdout": out,
                                      "stderr": ""})()
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(rg.subprocess, "run", fake_run)
    return seen


def test_device_is_root_true(monkeypatch):
    seen = _fake_run(monkeypatch, {"id": (0, "0\n")})
    assert rg.device_is_root("adb", "A1") is True
    assert seen[0][:4] == ["adb", "-s", "A1", "shell"]


def test_device_is_root_false_for_shell_user(monkeypatch):
    _fake_run(monkeypatch, {"id": (0, "2000\n")})
    assert rg.device_is_root("adb", "A1") is False


def test_device_is_root_falls_back_to_whoami(monkeypatch):
    """个别 ROM 的 toybox 没有 id：退化 whoami 含 root 判定。"""
    def fake_run(cmd, **kw):
        if "id" in cmd:
            return type("R", (), {"returncode": 127, "stdout": "",
                                  "stderr": "id: not found"})()
        return type("R", (), {"returncode": 0, "stdout": "root\n",
                              "stderr": ""})()
    monkeypatch.setattr(rg.subprocess, "run", fake_run)
    assert rg.device_is_root("adb", "A1") is True


def test_device_is_root_false_on_probe_failure(monkeypatch):
    """adb 瞬断 / 设备离线：探测失败按「未 root」（需要切换）处理，不抛异常。"""
    def boom(cmd, **kw):
        raise OSError("adb server 没了")

    monkeypatch.setattr(rg.subprocess, "run", boom)
    assert rg.device_is_root("adb", "A1") is False

def test_root_state_none_on_probe_failure(monkeypatch):
    """探测失败必须返回 None（无法确认），不能与「确认未 root」混为一谈。

    回归：`device_is_root` 把探测失败当成 False，而 `_skip_root_switch` 把
    False 当作「已在目标状态」—— 设备明明 root 了、用户要 `adb unroot` 时
    会被静默跳过，界面还说「设备已未 root」，结论与事实相反。
    """
    def boom(cmd, **kw):
        raise OSError("adb server 没了")

    monkeypatch.setattr(rg.subprocess, "run", boom)
    assert rg.root_state("adb", "A1") is None
    # 布尔接口语义不变（旧调用方仍按「需要切换」处理）
    assert rg.device_is_root("adb", "A1") is False


def test_root_state_none_when_both_probes_return_nothing(monkeypatch):
    """id 与 whoami 都拿不到输出（老 ROM / 设备忙）同样算无法确认。"""
    _fake_run(monkeypatch, {"id": (127, ""), "whoami": (127, "")})
    assert rg.root_state("adb", "A1") is None


def test_root_state_false_when_id_reports_shell_user(monkeypatch):
    """`id -u` 明确给出非 0（shell 用户）时是「确认未 root」，不是 None。"""
    _fake_run(monkeypatch, {"id": (0, "2000\n")})
    assert rg.root_state("adb", "A1") is False

def test_root_intent_with_quoted_serial():
    r"""带引号的序列号同样要能认出 root 切换（否则保护被静默绕过）。

    adb_inject.quote_serial 会给含空格的序列号加引号；只认 \S+ 的正则在这里
    会只匹配到引号里的前半截，整条 `adb -s 'x y' root` 就认不出来了。
    """
    assert rg.root_intent("adb -s 'x y' root") == "root"
    assert rg.root_intent("adb -s 'x y' unroot") == "unroot"
    assert rg.root_intent("adb -s A1 root") == "root"


def test_root_state_falls_back_to_whoami_when_id_output_not_numeric(monkeypatch):
    """`id -u` 输出非纯数字（个别 ROM 把 id 换成别名，打印 uid=0(root)）时，
    必须退到 whoami 再判，而不是返回 False。

    回归：False 的语义是「确认未 root」，会让 `adb unroot` 被判成「已在目标
    状态」而跳过 —— 设备其实是 root，用户却 unroot 不掉，方向完全相反。
    """
    _fake_run(monkeypatch, {"id": (0, "uid=0(root) gid=0(root)\n"),
                            "whoami": (0, "root\n")})
    assert rg.root_state("adb", "A1") is True


def test_root_state_none_when_id_not_numeric_and_whoami_missing(monkeypatch):
    """id 认不出且 whoami 也拿不到输出：只能是「无法确认」（None），
    不能猜成 False。"""
    _fake_run(monkeypatch, {"id": (0, "uid=0(root) gid=0(root)\n"),
                            "whoami": (127, "")})
    assert rg.root_state("adb", "A1") is None
