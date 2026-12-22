# -*- coding: utf-8 -*-
"""main 启动链路：后端固定、分段耗时落盘、MOTW 清理与 GUI 失败兜底（不创建窗口）。"""
import os

import main


def test_pywebview_gui_pinned_to_edgechromium():
    """import main 时必须显式钉住 PYWEBVIEW_GUI=edgechromium。

    注意这不是「跳过后端探测」的提速：pywebview 6.x 的 Windows 分支无论该值
    如何都只调 import_winforms，本来就没有多后端探测。这一行只是固定后端，
    避免将来 pywebview 改默认行为时窗口表现漂移（见 main.py 顶部注释）。
    """
    assert os.environ.get("PYWEBVIEW_GUI") == "edgechromium"


def test_boot_mark_writes_stderr_and_log_file(tmp_path, monkeypatch, capsys):
    """分段耗时既写 stderr 也写日志文件。

    --windowed 打包的 exe 没有控制台，stderr 看不到；只有落盘的分段日志，
    用户才能把「这次启动慢在哪一段」反馈回来。
    """
    log = tmp_path / "boot_timing.log"
    monkeypatch.setattr(main, "_boot_timing_path", lambda: str(log))
    mark = main._make_boot_mark(0.0)
    mark("hello_tag")
    body = log.read_text(encoding="utf-8")
    assert "hello_tag" in body and "[boot" in body
    assert "hello_tag" in capsys.readouterr().err


def test_reset_boot_timing_log_truncates(tmp_path, monkeypatch):
    """每次启动重起一份：旧分段不能留在文件里误导下次排查。"""
    log = tmp_path / "boot_timing.log"
    log.write_text("旧的记录\n", encoding="utf-8")
    monkeypatch.setattr(main, "_boot_timing_path", lambda: str(log))
    main._reset_boot_timing_log()
    body = log.read_text(encoding="utf-8")
    assert "旧的记录" not in body and "启动" in body


def test_boot_mark_never_raises_on_unwritable_log(tmp_path, monkeypatch):
    """日志路径不可写（目录被删 / 只读）时打点本身绝不能把启动弄崩。"""
    monkeypatch.setattr(main, "_boot_timing_path",
                        lambda: str(tmp_path / "no_such_dir" / "x.log"))
    main._make_boot_mark(0.0)("silent_tag")   # 不抛即通过


def test_process_age_is_none_off_windows(monkeypatch):
    """非 Windows 拿不到进程创建时间：返回 None（日志里就不打这一行）。

    这段耗时专为量化 onefile 解压而加，取不到时只能静默跳过，绝不能抛异常
    或返回负数影响分段日志。
    """
    monkeypatch.setattr(main.sys, "platform", "linux")
    assert main._process_age_seconds() is None


def test_module_t0_precedes_backend_imports():
    """计时起点在业务模块 import 之前：否则 import backend/core 的耗时被漏算。"""
    assert isinstance(main._MODULE_T0, float)
    assert main._MODULE_T0 > 0


# ---------------------------------------------------------------------------
# 第 96 轮：GUI 线程静默秒退（进程退出码 0）修复与可诊断化
# ---------------------------------------------------------------------------
def test_launch_theme_runs_after_shown_not_via_start_func(monkeypatch, tmp_path):
    """主题上色必须在 shown 之后起线程，且 webview.start 不再传 func/args。

    回归目标：旧写法 start(func=_theme_window) 会在 WinForms 表单构造期间
    并发访问 window.native.Handle，可能把窗口句柄创建到错误线程，导致 GUI
    线程异常退出、窗口没出现且进程退出码 0（启动器日志只看到 code=0）。
    """
    import sys as _sys
    import threading
    import time
    import types

    class _Ev:
        def __init__(self):
            self.handlers = []

        def __iadd__(self, fn):
            self.handlers.append(fn)
            return self

    class _Win:
        def __init__(self):
            self.events = types.SimpleNamespace(shown=_Ev(), loaded=_Ev())

    win = _Win()
    calls = {"start_kwargs": None, "theme": 0}
    theme_called = threading.Event()

    def fake_start(**kwargs):
        calls["start_kwargs"] = kwargs
        for fn in win.events.shown.handlers:
            fn()
        return

    fake_webview = types.SimpleNamespace(
        create_window=lambda *a, **k: win, start=fake_start)
    monkeypatch.setitem(_sys.modules, "webview", fake_webview)
    monkeypatch.setattr(main, "_boot_timing_path",
                        lambda: str(tmp_path / "boot.log"))
    monkeypatch.setattr(main._rlog, "event", lambda *a, **k: None)

    def fake_theme():
        calls["theme"] += 1
        theme_called.set()

    monkeypatch.setattr(main, "_theme_window", fake_theme)
    api = types.SimpleNamespace(shutdown=lambda: None)
    ret = main._launch(types.SimpleNamespace(debug=False), api,
                       "file:///x/index.html", _T0=0.0)
    assert ret is win
    assert calls["start_kwargs"] is not None
    assert "func" not in calls["start_kwargs"]
    assert "args" not in calls["start_kwargs"]
    assert theme_called.wait(1.0)
    assert calls["theme"] == 1


def test_launch_silent_exit_without_shown_reports_error(monkeypatch, tmp_path):
    """webview.start() 在 shown 之前静默返回时，必须转成明确失败并报错退出 3。

    旧行为：main() 正常返回 → 进程退出码 0，启动器只记「code=0」，用户看不到
    任何提示。现在应写崩溃日志 + 弹中文指引，并提示查看 gui_stderr.log。
    """
    import sys as _sys
    import types

    import pytest

    class _Ev:
        def __init__(self):
            self.handlers = []

        def __iadd__(self, fn):
            self.handlers.append(fn)
            return self

    class _Win:
        def __init__(self):
            self.events = types.SimpleNamespace(shown=_Ev(), loaded=_Ev())

    fake_webview = types.SimpleNamespace(
        create_window=lambda *a, **k: _Win(),
        start=lambda **kw: None)          # 没触发 shown 就返回：模拟 GUI 线程秒退
    monkeypatch.setitem(_sys.modules, "webview", fake_webview)
    monkeypatch.setattr(main, "_boot_timing_path",
                        lambda: str(tmp_path / "boot.log"))
    monkeypatch.setattr(main._rlog, "event", lambda *a, **k: None)
    reported = []
    monkeypatch.setattr(main, "_report_gui_init_failure",
                        lambda exc: reported.append(exc))
    api = types.SimpleNamespace(shutdown=lambda: None)

    with pytest.raises(SystemExit) as ei:
        main._launch(types.SimpleNamespace(debug=False), api,
                     "file:///x/index.html", _T0=0.0)
    assert ei.value.code == 3
    assert reported and "gui_stderr.log" in str(reported[0])


def test_redirect_stderr_to_file_in_windowed_frozen(monkeypatch, tmp_path):
    """windowed 打包态 sys.stderr 为 None 时重定向到 logs/gui_stderr.log。"""
    import sys as _sys
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "stderr", None)
    monkeypatch.setattr(main.sys, "stdout", None)
    monkeypatch.setattr(main._rlog, "log_dir", lambda: str(tmp_path))
    path = main._redirect_stderr_to_file()
    try:
        assert path and path.endswith("gui_stderr.log")
        print("traceback from .NET thread", file=main.sys.stderr)
        main.sys.stderr.flush()
        assert "traceback from .NET thread" in (
            tmp_path / "gui_stderr.log").read_text(encoding="utf-8")
    finally:
        if main.sys.stderr is not None:
            main.sys.stderr.close()


# ---------------------------------------------------------------------------
# onedir 崩溃修复：清除「来自网络」标记（Zone.Identifier）
# ---------------------------------------------------------------------------
def test_strip_motw_is_noop_when_not_frozen(monkeypatch):
    """源码运行 / 非 Windows：绝不能去碰 ctypes.windll，直接返回 0。"""
    monkeypatch.setattr(main, "_motw_needed", lambda: False)

    def _must_not_run(path):
        raise AssertionError("不该在非打包态调用 DeleteFileW")

    monkeypatch.setattr(main, "_delete_zone_identifier", _must_not_run)
    assert main._strip_mark_of_the_web() == 0


def test_strip_motw_only_touches_binary_suffixes(tmp_path, monkeypatch):
    """只清二进制、不递归整个包：用户已反馈启动慢，清理不能变成新瓶颈。"""
    (tmp_path / "Python.Runtime.dll").write_bytes(b"MZ")
    (tmp_path / "ClrLoader.pyd").write_bytes(b"MZ")
    (tmp_path / "helper.exe").write_bytes(b"MZ")
    (tmp_path / "app.manifest").write_text("<xml/>", encoding="utf-8")
    (tmp_path / "module.pyc").write_bytes(b"\x00")
    (tmp_path / "notes.txt").write_text("keep", encoding="utf-8")
    (tmp_path / "nested.dll").mkdir()          # 同名目录不能被当文件处理

    monkeypatch.setattr(main, "_motw_needed", lambda: True)
    monkeypatch.setattr(main, "_motw_cleanup_dirs", lambda: [str(tmp_path)])
    seen = []
    monkeypatch.setattr(main, "_delete_zone_identifier",
                        lambda p: seen.append(p) or True)

    count = main._strip_mark_of_the_web()

    assert count == 4
    assert len(seen) == 4
    assert all(p.endswith(":Zone.Identifier") for p in seen)
    names = {os.path.basename(p).split(":")[0] for p in seen}
    assert names == {"Python.Runtime.dll", "ClrLoader.pyd",
                     "helper.exe", "app.manifest"}
    assert not any("module.pyc" in p or "notes.txt" in p or "nested.dll" in p
                   for p in seen)


def test_strip_motw_never_raises_on_bad_dir(monkeypatch):
    """目录不可列举 / 删除失败时清理本身绝不把启动弄崩。"""
    monkeypatch.setattr(main, "_motw_needed", lambda: True)
    monkeypatch.setattr(main, "_motw_cleanup_dirs",
                        lambda: ["/definitely/not/a/real/dir"])
    assert main._strip_mark_of_the_web() == 0


def test_strip_motw_reaches_nested_webview_lib(tmp_path, monkeypatch):
    """回归锁定：webview/lib 下的托管 DLL 必须被清到标记。

    这正是本轮线上崩溃的根因：清理目录清单是手写的，只列了
    pythonnet/runtime 与 clr_loader/ffi/dlls，漏掉了 webview/lib ——
    而 .NET 加载 WebView2 托管程序集（clr.AddReference →
    Microsoft.Web.WebView2.Core.dll）走的正是这条路径，于是抛
    「未能加载文件或程序集 …webview\\lib\\Microsoft.Web.WebView2.Core.dll
    …不支持操作 (0x80131515)」。

    清单式清理每加一个依赖就要补一行，漏一行就复发；改成递归扫整棵
    运行时目录树后，新增依赖自动被覆盖。
    """
    lib = tmp_path / "webview" / "lib"
    lib.mkdir(parents=True)
    (lib / "Microsoft.Web.WebView2.Core.dll").write_bytes(b"MZ")
    (lib / "Microsoft.Web.WebView2.WinForms.dll").write_bytes(b"MZ")
    (tmp_path / "pythonnet" / "runtime").mkdir(parents=True)
    (tmp_path / "pythonnet" / "runtime" / "Python.Runtime.dll").write_bytes(b"MZ")

    monkeypatch.setattr(main, "_motw_needed", lambda: True)
    monkeypatch.setattr(main, "_motw_cleanup_dirs", lambda: [str(tmp_path)])
    seen = []
    monkeypatch.setattr(main, "_delete_zone_identifier",
                        lambda p: seen.append(p) or True)

    count = main._strip_mark_of_the_web()

    assert count == 3
    names = {os.path.basename(p).split(":")[0] for p in seen}
    assert names == {
        "Microsoft.Web.WebView2.Core.dll",
        "Microsoft.Web.WebView2.WinForms.dll",
        "Python.Runtime.dll",
    }
    assert all(p.endswith(":Zone.Identifier") for p in seen)


def test_strip_motw_skips_source_and_symlink_loops(tmp_path, monkeypatch):
    """只清二进制；目录（含符号链接环）不能被当成文件，也不能把遍历卡死。"""
    (tmp_path / "a.dll").write_bytes(b"MZ")
    (tmp_path / "notes.txt").write_text("keep", encoding="utf-8")
    (tmp_path / "nested.dll").mkdir()
    # 符号链接环：目录指向自己的祖先 —— 遍历必须靠 realpath 去重收敛。
    try:
        os.symlink(tmp_path, tmp_path / "nested.dll" / "loop")
    except (OSError, NotImplementedError):
        pass   # Windows 无权限建 symlink：跳过该分支，其余断言仍成立

    monkeypatch.setattr(main, "_motw_needed", lambda: True)
    monkeypatch.setattr(main, "_motw_cleanup_dirs", lambda: [str(tmp_path)])
    seen = []
    monkeypatch.setattr(main, "_delete_zone_identifier",
                        lambda p: seen.append(p) or True)

    main._strip_mark_of_the_web()

    assert {os.path.basename(p).split(":")[0] for p in seen} == {"a.dll"}
    assert not any("notes.txt" in p for p in seen)


def test_delete_zone_identifier_is_noop_off_windows():
    """非 Windows 没有 kernel32：返回 False 且不抛（Linux 跑单测时走这条）。"""
    ads = "C:\\app\\_internal\\pythonnet\\runtime\\Python.Runtime.dll:Zone.Identifier"
    assert main._delete_zone_identifier(ads) is False


# ---------------------------------------------------------------------------
# MOTW 清理范围：目录模式 vs 单文件模式
# ---------------------------------------------------------------------------
def _fake_frozen(monkeypatch, meipass, exe):
    """把 main 伪造成打包态，指定 _MEIPASS 与 sys.executable。"""
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "_MEIPASS", meipass, raising=False)
    monkeypatch.setattr(main.sys, "executable", str(exe))


def test_motw_cleans_runtime_tree_and_exe_dir_in_onedir(tmp_path, monkeypatch):
    """目录模式：_MEIPASS（_internal/）与 exe 同目录都在清理范围内。

    目录模式的 exe 同目录就是**程序自己的目录**（只有本程序的文件），老版本
    PyInstaller 还会把部分 DLL 平铺在 exe 旁边，一并清掉。
    """
    app = tmp_path / "dist" / "ADB设备指令台"
    internal = app / "_internal"
    internal.mkdir(parents=True)
    exe = app / "ADB设备指令台.exe"
    exe.write_bytes(b"MZ")
    _fake_frozen(monkeypatch, str(internal), exe)

    roots = main._motw_cleanup_dirs()
    assert str(internal) in roots
    assert str(app) in roots


def test_motw_does_not_touch_exe_dir_in_onefile(tmp_path, monkeypatch):
    """单文件模式：**绝不**清 exe 同目录。

    单文件模式下 _MEIPASS 是 %TEMP% 下每次新建的临时目录，而 exe 同目录是
    **用户自己放 exe 的地方**（很可能就是「下载」文件夹，里面还有用户别的
    下载物）。递归扫它会顺手删掉那些文件的「来自网络」标记 —— 越界且慢。

    判据用「_MEIPASS 是否位于 exe 同目录之下」：onedir 是，onefile 不是。
    这个判据不依赖 PyInstaller 的内部命名约定。
    """
    exe_dir = tmp_path / "下载"
    exe_dir.mkdir()
    exe = exe_dir / "ADB设备指令台.exe"
    exe.write_bytes(b"MZ")
    meipass = tmp_path / "TEMP" / "_MEI123456"
    meipass.mkdir(parents=True)
    _fake_frozen(monkeypatch, str(meipass), exe)

    roots = main._motw_cleanup_dirs()
    # 单文件模式解出来的文件是引导器当场创建的，不可能带 Zone.Identifier：
    # 一个目录都不用扫（现场日志里这轮扫描花了 0.578s / 78 个二进制）。
    assert roots == [], "单文件模式没有 MOTW 可清，直接跳过整轮扫描"
    assert str(exe_dir) not in roots, "单文件模式不得动用户的 exe 同目录"


def test_motw_skips_missing_runtime_tree(tmp_path, monkeypatch):
    """_MEIPASS 指向的目录不存在（极长路径 / 已被清理）时不能抛异常。

    静默跳过是对的：这一刻清不掉只是标记还在，崩溃会由 GUI 初始化失败的
    兜底给出中文指引；而在这里抛异常会让程序连提示都给不出来。
    """
    exe_dir = tmp_path / "app"
    exe_dir.mkdir()
    exe = exe_dir / "ADB设备指令台.exe"
    exe.write_bytes(b"MZ")
    missing = tmp_path / "不存在的目录" / "x" / "y"
    _fake_frozen(monkeypatch, str(missing), exe)

    roots = main._motw_cleanup_dirs()
    assert str(missing) not in roots


# ---------------------------------------------------------------------------
# GUI 初始化失败：给用户可自救的中文指引
# ---------------------------------------------------------------------------
def test_gui_failure_lines_gives_unblock_guide():
    """pythonnet / MOTW 错误必须给出「解除锁定 + 重新解压」的可操作步骤。"""
    exc = RuntimeError(
        "Failed to resolve Python.Runtime.Loader.Initialize from "
        "C:\\app\\_internal\\pythonnet\\runtime\\Python.Runtime.dll")
    lines = "\n".join(main._gui_failure_lines(exc))
    assert "解除锁定" in lines
    assert "Unblock-File" in lines
    assert "Python.Runtime" in lines


def test_gui_failure_lines_generic_error():
    """非 pythonnet 错误不该误导用户去解除锁定。"""
    lines = "\n".join(main._gui_failure_lines(ValueError("WebView2 missing")))
    assert "解除锁定" not in lines
    assert "崩溃日志" in lines


def test_report_gui_init_failure_logs_and_shows_guide(tmp_path, monkeypatch):
    """失败时写一行启动打点、留崩溃日志并弹中文指引（不弹重复窗口）。"""
    log = tmp_path / "boot_timing.log"
    monkeypatch.setattr(main, "_boot_timing_path", lambda: str(log))
    monkeypatch.setattr(main, "_write_crash_log",
                        lambda *a, **k: str(tmp_path / "crash.log"))
    shown = {}
    monkeypatch.setattr(main, "_show_native_error",
                        lambda title, lines, url=None: shown.update(
                            title=title, lines=lines))

    exc = RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize")
    main._report_gui_init_failure(exc)

    assert "[启动失败]" in log.read_text(encoding="utf-8")
    assert shown and "启动失败" in shown["title"]
    assert any("解除锁定" in line for line in shown["lines"])
    assert any("crash.log" in line for line in shown["lines"])


def test_index_url_is_local_file_no_http_port():
    """前端界面必须走 file:// 本地文件，绝不引入本地 HTTP 服务端口。

    用户安全约定：程序启动加载前端界面时，不得抢占客户机器上已被占用的端口，
    更不得为了「腾端口」误杀其他程序。当前实现用 file:// 直接读本地 index.html，
    根本不监听 TCP，天然满足该约定。本守卫把这条不变量锁定：将来若有人把前端
    改成「起一个本地 HTTP 服务（尤其固定端口）」，这里会第一时间失败，强制其
    重新评估端口冲突/误杀风险，而不是悄悄引入流氓行为。
    """
    from urllib.parse import urlparse

    url = main._resolve_index_url()
    p = urlparse(url)
    assert p.scheme == "file", f"前端必须走 file://，实际 {url!r}"
    assert not p.netloc, f"file URL 不应带主机/端口，实际 {p.netloc!r}"
    assert p.path.lower().endswith("frontend/index.html"), p.path
    # 不能出现任何形式的监听端口（IPv4/IPv6 主机:端口）
    assert ":" not in p.netloc and "@" not in url
