# -*- coding: utf-8 -*-
"""core.shell.batch_command / run_batch —— 批处理走独立隐藏控制台。

回归：用户执行 `pkiagent_install_crt_v5.5.bat`，控制台里出现
「ERROR: Input redirection is not supported, exiting the process immediately.」
脚本里 `wait for installing crt ...` 的 timeout 等待被整段跳过，紧接着就去
check install result。病根是持久 PowerShell 会话的 stdin 是管道，批处理里的
timeout / choice / pause / set / p 一读 stdin 就立刻报错返回。
"""

import subprocess

import pytest

import core.shell as sh


@pytest.mark.parametrize("cmd", [
    r"pkiagent_install_crt_v5.5.bat",
    r"D:\Work\J01_TOC\安装主机\pkiagent_install_crt_v5.5.bat",
    r'"D:\Work\J01 TOC\pkiagent_install_crt_v5.5.bat"',
    r'"D:\Work\J01 TOC\x.cmd" /quiet',
    r"install.bat --force",
    r"cmd /c install.bat",
    r"cmd.exe /C install.bat",
])
def test_batch_command_detected(cmd):
    assert sh.batch_command(cmd) is True


@pytest.mark.parametrize("cmd", [
    "adb shell date",
    "echo install.bat",            # 只是提到文件名，不是执行它
    "install.bat | more",          # 管道：交回会话，保持 PowerShell 语义
    "install.bat; dir",            # 分号是 PowerShell 语句分隔
    "start install.bat",           # start 自己开新窗口，不接管
    "python a.py",
    "",
])
def test_batch_command_not_detected(cmd):
    assert sh.batch_command(cmd) is False


class _FakeProc:
    def __init__(self, lines, rc=0):
        self.stdout = iter(lines)
        self._rc = rc
        self.killed = False

    def wait(self):
        return self._rc

    def kill(self):
        self.killed = True


def _patch_popen(monkeypatch, proc):
    seen = {}

    def fake_popen(argv, **kw):
        seen["argv"] = argv
        seen["kw"] = kw
        return proc

    monkeypatch.setattr(sh.subprocess, "Popen", fake_popen)
    return seen


def test_run_batch_streams_output_and_returns_exit_code(monkeypatch):
    seen = _patch_popen(monkeypatch, _FakeProc(["第一行\n", "第二行\n"], rc=3))
    lines = []
    assert sh.run_batch("x.bat", on_line=lines.append) == 3
    assert lines == ["第一行", "第二行"]
    # 必须是 cmd.exe 且**新建控制台**（否则 timeout/pause 仍然拿不到控制台输入）
    assert seen["argv"][:2] == ["cmd.exe", "/d"]
    assert seen["argv"][-1] == "x.bat"
    assert seen["kw"]["creationflags"] == getattr(
        subprocess, "CREATE_NEW_CONSOLE", 0)
    assert seen["kw"]["stdout"] == subprocess.PIPE


def test_run_batch_stop_kills_process_and_returns_none(monkeypatch):
    proc = _FakeProc(["a\n", "b\n", "c\n"])
    _patch_popen(monkeypatch, proc)
    got = []
    assert sh.run_batch("x.bat", on_line=got.append,
                        should_stop=lambda: True) is None
    assert proc.killed is True
    assert got == ["a"], "发现停止信号后不再把后续输出推给界面"


def test_run_batch_timeout_returns_none(monkeypatch):
    proc = _FakeProc(["a\n", "b\n"])
    _patch_popen(monkeypatch, proc)

    class _Clock:
        def __init__(self):
            self.t = 0.0

        def monotonic(self):
            self.t += 5.0
            return self.t

    monkeypatch.setattr(sh, "time", _Clock())
    assert sh.run_batch("x.bat", timeout=1) is None
    assert proc.killed is True


def test_run_batch_timeout_fires_while_stdout_blocks(monkeypatch):
    """批处理静默等待（pause/timeout 无输出）时，超时也必须生效并杀进程。"""
    import threading

    release = threading.Event()

    class _BlockingProc:
        def __init__(self):
            self.stdout = self
            self.killed = False
            self._release = release

        def __iter__(self):
            return self

        def __next__(self):
            self._release.wait(10)
            raise StopIteration

        def close(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self.killed = True
            self._release.set()

    proc = _BlockingProc()
    _patch_popen(monkeypatch, proc)
    assert sh.run_batch("x.bat", timeout=0.1) is None
    assert proc.killed is True
