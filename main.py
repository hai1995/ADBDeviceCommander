"""
main.py —— ADB 设备指令台（Web 版入口 / pywebview 宿主）
=========================================================
界面由 frontend/ 下的 HTML/CSS/JS 渲染，后端业务由 backend/ + core/ 提供：

  * core/            纯逻辑（shell 会话 / 命令 / 设备 / logcat / 常量）
  * backend/         服务层：state（状态）/ workers（线程）/ device_service /
                     bus（事件队列）/ controller（pywebview js_api 桥）
  * main.py          本文件只负责「创建窗口 + 托管生命周期」

启动：
    python main.py            # 正常运行
    python main.py --debug    # 打开 WebView2 开发者工具（调 UI 用）

注意：
  * 本项目已全面转向 Web 版（pywebview + backend/* + core/*），不再维护 Tk 版。
  * backend / core 为纯逻辑，配有独立单测（tests/ 下以 test_backend_* / test_core_* 开头）。
"""
import argparse
import os
import sys
import time

# 进程内最早可测的时刻，刻意放在业务模块 import 之前：backend/core 的 import
# 发生在 main() 之前，原来的计时从 main() 起算会把这一段漏掉（实测 0.2s+）。
_MODULE_T0 = time.perf_counter()

# 运行日志必须最早初始化：启动期任何一步（含 PATH 同步 / 预检 / GUI 初始化）
# 都可能出问题，日志没就绪就只能留一句用户看不懂的弹窗。core.runtime_log 只
# 依赖标准库、初始化全程吞异常，日志落在程序目录的 logs/（不可写时回退用户
# 目录），放在这里不会拖慢启动，也永远不可能因写盘失败崩掉。
from core import runtime_log as _rlog

_rlog.setup(stderr=not getattr(sys, "frozen", False))

import contextlib

from backend.controller import WebApi
from core.constants import PROJECT_ROOT, program_dir, unique_path
from core.envcheck import (
    WEBVIEW2_CLIENT_GUID,
    WEBVIEW2_DOWNLOAD_URL,
    WEBVIEW2_PV_SUBKEYS,
    run_all,
)
from core.longpath import long_path, path_isdir, path_isfile

# 注意：webview 不在模块顶层导入。它在预检通过后才于 _launch() 内局部导入——
# 这样 pywebview 未安装时，能先弹友好中文提示，而不是裸 ImportError。

# 固定 GUI 后端，用 setdefault —— 调试时仍可 PYWEBVIEW_GUI=qt 之类显式覆盖。
# 更正第八十四轮记录里的错误结论：pywebview 6.x 的 Windows 分支**无论**
# PYWEBVIEW_GUI 取何值都只调用 import_winforms（winforms 内部再按 WebView2
# 可用性选渲染引擎），并不存在「逐个探测 cef/gtk/qt/winforms/edgechromium」
# 这回事，所以这一行不是启动提速，只是钉住后端、避免将来 pywebview 改默认
# 行为时窗口表现漂移。真正的启动耗时在 import webview 与 WebView2 初始化，
# 见下方 _make_boot_mark 的分段日志。
os.environ.setdefault("PYWEBVIEW_GUI", "edgechromium")

# 版本号只有一个真源：core/constants.py 的 VERSION。本文件既不定义、也不导入
# 副本 —— 副本漂移过一次就够受的了（bump_version.py 只写 core/constants.py，
# README 标题另行同步）。需要版本号时从 core.constants 导入。


def _refresh_system_path():
    """从注册表同步用户/系统 PATH 到当前进程（保证子进程能找到 adb / powershell）。"""
    with contextlib.suppress(Exception):
        import winreg
        keys = [
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (winreg.HKEY_LOCAL_MACHINE,
             r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ]
        extra = []
        for hkey, sub in keys:
            try:
                with winreg.OpenKey(hkey, sub) as k:
                    try:
                        extra.append(winreg.QueryValueEx(k, "Path")[0])
                    except OSError:
                        pass
            except OSError:
                pass
        new = ";".join(filter(None, [os.environ.get("PATH", "")] + extra))
        if new:
            os.environ["PATH"] = new


def _resolve_index_url():
    """frontend/index.html -> file:// URL（中文 / 空格 / # % ? 等都能正确处理）。

    不要手工拼 "file:///" 再 replace(" ", "%20")：路径里出现 `#`（会被当作片段
    分隔符，后面全部截断）、`%`、`?` 时 URL 会被改错，窗口直接空白；而打包成
    --windowed 时又没有任何控制台可看。pathlib 的 as_uri() 会按 RFC 3986 正确
    转义与规范化。

    [安全约定·勿改成 HTTP 服务] 前端界面刻意走 file://，由 WebView2 直接读本地
    文件，**不监听任何 TCP 端口**。这是有意为之：程序启动时绝不抢占用户机器上
    可能已被别的程序占用的端口，也绝不为了「腾端口」去杀任何进程。将来若有人
    打算改成「起一个本地 HTTP 服务托管前端」，务必先确认不会固定端口、不会抢占
    已占用端口、不会误杀其他程序——否则会直接违反这条约定（见
    tests/test_main_boot.py::test_index_url_is_local_file_no_http_port 守卫）。
    """
    from pathlib import Path
    index = os.path.join(PROJECT_ROOT, "frontend", "index.html")
    # 长路径安全：项目根目录可以很深（用户把源码 clone 在归档目录里）。
    # os.path.exists 对超长路径返回 False → 这里会误报「未找到 index.html，
    # 窗口可能显示空白」，而文件其实好好地在那儿。
    if not path_isfile(index):
        print(f"[main] 警告：未找到 {index}，窗口可能显示空白（前端尚未就绪）。", file=sys.stderr)
        _rlog.event("boot", "index_missing", level="WARNING", path=index)
    return Path(index).resolve().as_uri()


# ---------------------------------------------------------------------------
# 启动前环境预检：收集平台原始值（注册表 / importlib.metadata / PATH）注入纯逻辑
# core.envcheck，任一阻断项失败即弹友好中文提示并退出。避免同事电脑上因
# WebView2 过旧 / 依赖缺失 / adb 缺失而只抛英文底层异常、无从下手。
# ---------------------------------------------------------------------------
def _collect_pv_list():
    """读取已安装 WebView2 Runtime 版本（pv），返回 pv 版本串列表。

    仅 Windows 生效：按官方 Microsoft Learn 方法，读 HKLM(WOW6432Node)+HKCU
    两处注册表键的 pv(REG_SZ)。任一成功即视为已安装；读取不到返回 []（非 Windows
    或键不存在都会落回这里，由 core.envcheck 判定为未安装）。

    注册表位置取自 core.envcheck 的**单一来源**：早前这里自己抄了一份 GUID 与路径，
    两处一旦漂移，改 envcheck 里的常量就会毫无效果。
    """
    try:
        import winreg
    except ImportError:
        return []
    found = []
    subkeys = [sub.format(GUID=WEBVIEW2_CLIENT_GUID)
               for sub in WEBVIEW2_PV_SUBKEYS]
    for hkey, sub in (
        # HKLM（64 位进程从 WOW6432Node 读到 64 位注册表视图）
        (winreg.HKEY_LOCAL_MACHINE, subkeys[0]),
        # HKCU（按用户安装）
        (winreg.HKEY_CURRENT_USER, subkeys[1]),
    ):
        try:
            with winreg.OpenKey(hkey, sub) as k:
                val, _ = winreg.QueryValueEx(k, "pv")
                # pv 官方为 REG_SZ；万一被写成别的类型（REG_DWORD），val 就不是 str，
                # 直接 .strip() 会抛 AttributeError 并被上层吞成「没读到 pv」——
                # 于是「装了 WebView2」被误判成「没装」而挡住启动。统一转字符串。
                text = str(val).strip() if val is not None else ""
                if text:
                    found.append(text)
        except OSError:
            continue  # 键不存在 / 无权限，尝试下一处
    return found


def _pywebview_version():
    """返回已安装 pywebview 的版本串；未安装 / 查询异常返回 None。"""
    try:
        from importlib import metadata
        return metadata.version("pywebview")
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        return None


def _adb_on_path():
    """返回 PATH 中 adb 的可执行路径；找不到返回空串。"""
    import shutil
    return shutil.which("adb") or ""


def _apply_user_adb_dir():
    """把 config.json 配置的 adb 所在目录前插到 PATH（幂等，失败静默）。

    同事机器上 adb 不一定在系统 PATH。这里让「关于」页填写的 adb 目录在启动
    阶段即生效，后续 preflight 的 adb 检测与所有子进程（adb/shell）都能找到；
    运行中在关于页改配置则走 WebApi.save_settings（同一条注入逻辑）。
    """
    with contextlib.suppress(Exception):
        from core.prefs import apply_adb_dir, load_prefs
        apply_adb_dir(load_prefs().get("adb_dir"))


def _ensure_config_file():
    """确保 exe 同目录有 config.json（缺失则按默认值补建，尽力而为）。

    build.py 会在 dist/ 放一份默认配置，但用户可能手动删掉它、或从源码直接
    跑（工程根没有该文件）。启动即补建后，load/save 始终有同一个文件可依，
    「每次启动都加载以往的设置」才有着落；写不进去（只读目录等）时静默跳过，
    行为与从前一致——首次改动设置时才由 save_prefs 尝试创建。
    """
    with contextlib.suppress(Exception):
        from core.prefs import ensure_prefs_file
        ensure_prefs_file()


def _win32():
    """取得本文件用到的 Win32 对象，并**显式声明它们的原型**。

    为什么必须声明：ctypes 在没有 argtypes 时按「默认转换」传参 —— byref 对象
    被当成一个整数（它指向的地址）传下去，而 C int 只有 32 位，64 位下指针就此
    被截断。GetProcessTimes 会往被截断的野指针里写 FILETIME（内存破坏），
    进程创建时间也拿不到 —— 启动日志里「process_age 那一行」于是永远是空的，
    而那正是判断「启动二十秒是 onefile 解压还是 WebView2 初始化」的关键数据。

    非 Windows 返回 (None, None, None)，调用方按「不支持」处理。
    """
    if os.name != "nt":
        return None, None, None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        k32 = ctypes.windll.kernel32
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        return None, None, None
    user32.MessageBoxW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p,
                                   ctypes.c_wchar_p, ctypes.c_uint]
    user32.MessageBoxW.restype = ctypes.c_int
    shell32.ShellExecuteW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p,
                                     ctypes.c_wchar_p, ctypes.c_wchar_p,
                                     ctypes.c_wchar_p, ctypes.c_int]
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    k32.GetCurrentProcess.argtypes = []
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.GetProcessTimes.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME)]
    k32.GetProcessTimes.restype = ctypes.c_int
    return user32, shell32, k32


def _show_native_error(title, lines, url=None):
    """用不依赖 WebView2/Tk 的原生方式展示错误并退出前调用。

    Windows：Win32 MessageBoxW（MB_ICONERROR|MB_SYSTEMMODAL，置顶模态）。
    若传了 url，按钮改为「确定 / 取消」，点击「确定」会用系统默认浏览器打开
    该链接，方便同事直接跳转下载页，无需手动复制链接。
    非 Windows / 调用失败：回退为逐行打印到 stderr（不阻塞正常控制台用户）。
    """
    text_lines = list(lines)
    if url:
        text_lines.append("点击「确定」将打开浏览器前往下载页面；「取消」关闭此窗口。")
    text = "\n\n".join(text_lines)
    is_win = sys.platform.startswith("win")
    shown = False
    if is_win:
        try:
            MB_ICONERROR = 0x10
            MB_SYSTEMMODAL = 0x1000
            MB_OKCANCEL = 0x01
            IDOK = 1
            if url:
                flags = MB_OKCANCEL | MB_ICONERROR | MB_SYSTEMMODAL
            else:
                flags = MB_ICONERROR | MB_SYSTEMMODAL
            user32, shell32, _k32 = _win32()
            if user32 is None:
                raise RuntimeError("MessageBoxW 不可用")
            res = user32.MessageBoxW(None, text, title, flags)
            shown = True
            if url and res == IDOK:
                with contextlib.suppress(Exception):
                    shell32.ShellExecuteW(None, "open", url, None, None, 1)
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            shown = False
    if not shown:
        print(f"\n[环境检查未通过] {title}\n{text}\n", file=sys.stderr)
    return shown


# ---------------------------------------------------------------------------
# 全局崩溃兜底：--windowed 打包的 exe 没有控制台，未捕获异常若只抛到 stderr
# 表现为「闪一下就没」，同事无从排查。这里把 主线程 + 所有后台线程 的未捕获
# 异常统一落盘为 crash_*.log（程序目录，不可写时退回系统临时目录），主线程
# 的致命崩溃再补一个原生弹窗提示日志位置。钩子本身保证绝不二次抛异常。
# ---------------------------------------------------------------------------
# 崩溃日志最多保留的份数：一个反复崩溃的后台循环（设备掉线/超时重连）会在
# 短时间内写出成百上千份 crash_*.log，无轮转会填满程序目录/临时目录磁盘。
# 保留最近若干份足够排查根因（最先炸的那份最有价值，但前面的几份也在窗口内）。
CRASH_LOG_KEEP = 20


def _prune_crash_logs(directory):
    """只保留 directory 下最近 CRASH_LOG_KEEP 份 crash_*.log，删掉更旧的。

    失败一律静默：这是崩溃兜底路径，清理再出错也不能反过来干扰崩溃处理。
    """
    with contextlib.suppress(Exception):
        names = [n for n in os.listdir(long_path(directory))
                 if n.startswith("crash_") and n.endswith(".log")]
        if len(names) <= CRASH_LOG_KEEP:
            return
        # 按修改时间升序，删最旧的；mtime 相同再按名字保证顺序稳定。
        named = [(os.path.getmtime(long_path(os.path.join(directory, n))), n)
                 for n in names]
        named.sort()
        for _mtime, n in named[:len(named) - CRASH_LOG_KEEP]:
            with contextlib.suppress(Exception):
                os.remove(long_path(os.path.join(directory, n)))


def _write_crash_log(title, exc_type, exc, tb):
    """把一次未捕获异常写入 crash_<时间戳>.log，返回日志路径（失败返回 None）。"""
    try:
        import io
        import traceback
        buf = io.StringIO()
        traceback.print_exception(exc_type, exc, tb, file=buf)
        body = buf.getvalue().rstrip()
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        body = "{}: {}".format(getattr(exc_type, "__name__", exc_type), exc)
    text = "\n".join([
        "=" * 64,
        "ADB 设备指令台 崩溃日志",
        "时间  : " + time.strftime("%Y-%m-%d %H:%M:%S"),
        "平台  : {} / Python {} / 打包态: {}".format(sys.platform, sys.version.split()[0], getattr(sys, "frozen", False)),
        "原因  : " + title,
        "-" * 64,
        body,
        "",
    ])
    # 优先写程序（exe / 脚本）所在目录，方便同事把崩溃日志随包发回；
    # 目录不存在 / 无写权限时退回系统临时目录兜底。
    # program_dir() 已处理两段式启动器的「分发目录」覆盖（ADCDC_PROGRAM_DIR）：
    # 崩溃日志要和 config.json 落在同一处，而不是运行时缓存目录。
    base = program_dir()
    candidates = [base]
    import tempfile
    candidates.append(tempfile.gettempdir())
    for d in candidates:
        try:
            os.makedirs(long_path(d), exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            # 多个线程在同一秒里相继崩溃很常见（一个坏循环会连着炸），秒级
            # 时间戳会让后一份把前一份覆盖掉 —— 而最先炸的那一份才带根因。
            path = unique_path(os.path.join(d, f"crash_{stamp}.log"))
            # backslashreplace：异常消息/traceback 可能含 lone surrogate
            # （Windows 文件名 surrogateescape 很常见）。默认 errors=strict
            # 会让 f.write 抛 UnicodeEncodeError，被下面 except 吞掉后回落
            # 临时目录同样失败 —— 最需要日志的崩溃场景反而日志全丢。
            with open(long_path(path), "w", encoding="utf-8",
                      errors="backslashreplace") as f:
                f.write(text)
            _prune_crash_logs(d)
            # 统一日志里留一条可检索摘要：崩溃详情仍在 crash_*.log（含完整
            # traceback），这里只串时间线，避免同一堆栈在两个文件里各存一份。
            _rlog.event(
                "crash", "written", level="ERROR", title=title, path=path,
                exc_type=getattr(exc_type, "__name__", str(exc_type)),
                message=_rlog.redact(exc, limit=200))
            return path
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            continue
    return None


def _notify_crash(log_path):
    """主线程致命崩溃时弹原生提示，附日志位置（失败则静默打印）。"""
    try:
        MB_ICONERROR = 0x10
        MB_SYSTEMMODAL = 0x1000
        lines = "程序发生未预期的错误，即将退出。"
        if log_path:
            lines += f"\n\n崩溃详情已写入：\n{log_path}\n\n请把该日志文件发给维护者以定位问题。"
        _user32, _shell32, _k32b = _win32()
        _user32.MessageBoxW(
            None, lines, "ADB 设备指令台 · 崩溃提示",
            MB_ICONERROR | MB_SYSTEMMODAL)
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        print(f"[崩溃] {log_path}", file=sys.stderr)


def _install_crash_hooks():
    """注册 sys.excepthook（主线程）与 threading.excepthook（后台线程）。"""
    import threading

    def _sys_hook(exc_type, exc, tb):
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            return  # 主动退出路径不需要记录
        log = _write_crash_log("主线程未捕获异常", exc_type, exc, tb)
        _notify_crash(log)

    def _thread_hook(args):
        log = _write_crash_log(
            "后台线程异常（{}）".format(getattr(args.thread, "name", "?")),
            args.exc_type, args.exc_value, args.exc_traceback)
        if log:
            with contextlib.suppress(Exception):
                print(f"[崩溃日志] {log}", file=sys.stderr)

    sys.excepthook = _sys_hook
    if hasattr(threading, "excepthook"):      # Python 3.8+
        threading.excepthook = _thread_hook


def _preflight():
    """启动前环境预检：任一阻断项不通过即弹窗提示并退出（码 2）。

    adb 缺失**不阻断启动**：工具采用「可启动 + 引导配置」策略——启动后界面
    （boot 广播）会提示到「关于」页填写 adb 所在目录并保存，避免只想先浏览
    界面/命令的同事被挡在门外。
    """
    problems = run_all(
        get_pv=_collect_pv_list,
        pywebview_version=_pywebview_version(),
        adb_path=_adb_on_path(),
    )
    # adb 缺失为非阻断项（界面内引导配置）：按 DepProblem.blocking 过滤，而不是
    # 匹配 name 字符串——文案一改，字符串过滤就会静默失效，把「不阻断」悄悄变回
    # 「阻断」（同事没装 adb 时连界面都打不开）。
    problems = [p for p in problems if p.blocking]
    if not problems:
        return
    _rlog.event("boot", "preflight_blocked", level="ERROR",
                count=len(problems),
                problems="; ".join(f"{p.name}: {p.detail}" for p in problems))
    lines = ["检测到以下问题，请处理后重新运行本程序："]
    for p in problems:
        lines.append(f"• {p.name}\n  {p.detail}\n  → {p.fix}")
    # 如果问题涉及 WebView2，给弹窗附带可点击跳转的下载链接。
    url = None
    for p in problems:
        if "WebView2" in p.name:
            url = WEBVIEW2_DOWNLOAD_URL
            break
    _show_native_error("启动环境检查未通过", lines, url=url)
    sys.exit(2)


def _boot_timing_path():
    """启动分段耗时日志的位置：系统临时目录（程序目录可能只读，写不进去）。"""
    import tempfile
    return os.path.join(tempfile.gettempdir(), "adbdc_boot_timing.log")


def _reset_boot_timing_log():
    """每次启动重新起一份耗时日志：反馈「这次启动慢」时只看得到本次分段。"""
    with contextlib.suppress(Exception):
        with open(long_path(_boot_timing_path()), "w", encoding="utf-8") as f:
            f.write("=== {} 启动 ===\n".format(time.strftime("%Y-%m-%d %H:%M:%S")))


def _make_boot_mark(t0):
    """返回启动分段打点函数：同一行既写 stderr（源码跑可见）也追加到日志
    文件——--windowed 打包的 exe 没有控制台，用户只能从文件里读这份分段。"""
    def mark(tag):
        elapsed = time.perf_counter() - t0
        line = f"[boot {elapsed:5.2f}s] {tag}"
        with contextlib.suppress(Exception):
            print(line, file=sys.stderr, flush=True)
        with contextlib.suppress(Exception):
            with open(long_path(_boot_timing_path()), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        # 同一打点写进统一运行日志：adbdc_boot_timing.log 在临时目录且每次
        # 启动被覆写，用户反馈「上次慢」时那份证据已经没了；运行日志轮转保留，
        # 还能和后续业务事件（booted / 截图 / 录屏）串在同一条时间线上。
        _rlog.event("boot", "mark", tag=tag, elapsed_s=round(elapsed, 3))
    return mark


def _probe_frontend_bridge(window):
    """页面 DOM 就绪后探一次 pywebview 桥接状态，写进运行日志。

    「启动页一直转圈」的现场反馈里，最关键的分叉是：
      * 页面脚本根本没执行（``stage`` 为空，``err`` 可能有拦截错误）；
      * ``window.pywebview`` 有了，但 ``window.pywebview.api`` 始终没创建
        （pywebview 的 finish.js 注入失败——典型是 EDR / 管控 / 脚本异常）；
      * 桥接、api、boot 全就绪，问题在前端 boot() 或后端响应。
    以前只记 dom_loaded，无法区分。这里延迟 1 秒在子线程里执行一次
    evaluate_js（避免卡 GUI 线程），把阶段标记、错误、api/boot 类型全部落盘。
    探针只写日志，不改变启动流程。
    """
    def _run():
        try:
            time.sleep(1.0)
            raw = window.evaluate_js(
                "JSON.stringify({"
                # 前端启动分段计时（相对 navigation start 的 performance.now）：
                # 放在最前面避免长 JSON 截断。与 boot.mark / frontend.report 对账，
                # 可区分 WebView2 导航慢、桥接注入慢，还是前端启动链自身等待。
                "now: Math.round(performance.now()),"
                "origin: Math.round(performance.timeOrigin || 0),"
                "timing: (window.__adbdcTiming || {}),"
                "pywebview: typeof window.pywebview,"
                "api: typeof (window.pywebview && window.pywebview.api),"
                "boot: typeof (window.pywebview && window.pywebview.api"
                " && window.pywebview.api.boot),"
                # 前端缓存的 api 引用与当前全局对象是否同一个：桥接被重新注入时
                # 会用一个全新对象替换 window.pywebview.api，旧引用上的方法全部
                # 失效（api.xxx is not a function，boot 永远发不出去）。
                "apiSame: !!(window.__adbdcApiRef && window.__adbdcApiRef"
                " === (window.pywebview && window.pywebview.api)),"
                "apiFns: (window.pywebview && window.pywebview.api)"
                " ? Object.keys(window.pywebview.api).length : 0,"
                "stage: (window.__adbdcBootStage || ''),"
                "err: (window.__adbdcLastError || ''),"
                "chromeWebview: typeof (window.chrome && window.chrome.webview),"
                "readyState: document.readyState,"
                # 前端加载分段：window_shown → dom_loaded 这段"本地文件为什么要
                # 3 秒"必须能拆开看，否则只能猜。navigation 给出 DOMInteractive /
                # DCL / load；resource 里按耗时取前 8 个（脚本、样式、字体各是哪
                # 一份拖住了，一眼可辨）。
                "perf: (function(){try{"
                "var nav=(performance.getEntriesByType('navigation')[0]||{});"
                "var res=performance.getEntriesByType('resource')"
                ".map(function(r){return {n:(r.name||'').split('/').pop(),"
                "s:Math.round(r.startTime),d:Math.round(r.duration)};})"
                ".sort(function(a,b){return b.d-a.d;}).slice(0,8);"
                "return {domInteractive:Math.round(nav.domInteractive||0),"
                "dcl:Math.round(nav.domContentLoadedEventEnd||0),"
                "load:Math.round(nav.loadEventEnd||0),res:res};"
                "}catch(e){return String(e);}})()})")
            _rlog.event("boot", "bridge_probe",
                        result=str(raw or "")[:500])
        except Exception as e:  # noqa: BLE001  探测失败本身就是证据
            _rlog.event("boot", "bridge_probe", level="WARNING",
                        message="evaluate_js 失败：" + str(e)[:300])

    with contextlib.suppress(Exception):
        import threading
        t = threading.Thread(target=_run, name="boot-bridge-probe", daemon=True)
        t.start()



def _arm_boot_watchdog(api):
    """dom_loaded 后若前端长时间没调 boot()，主动留证据并给用户自救指引。

    现场：用户机器上 WebView2 被 EDR/杀软拖慢、或 pywebview 桥接未注入时，
    前端会一直停在启动 splash / 连接超时遮罩——boot() 根本没被调用，后端日志
    停在 dom_loaded 就再没动静，无从判断是「桥接没就绪」还是「boot 卡死」。
    这条看门狗 60 秒后查一次 state.booted：未就绪即落一条 WARNING，并在打包态
    用**原生 MessageBox**（不依赖 WebView2）把可操作的排查步骤交给用户——这类
    现场往往连前端遮罩都渲染不出来，只写日志用户看不到。看门狗自身全程吞异常，
    绝不反过来影响启动。
    """
    import threading

    def _is_booted():
        try:
            return bool(getattr(getattr(api, "state", None), "booted", False))
        except Exception:  # noqa: BLE001  看门狗自身绝不把启动搞挂
            return True

    def _check():
        if _is_booted():
            return
        log_file = ""
        with contextlib.suppress(Exception):
            log_file = _rlog.current_file()
        _rlog.event(
            "boot", "frontend_stuck", level="WARNING",
            message="dom_loaded 后 60s 前端仍未完成 boot()：pywebview 桥接未就绪"
                    "或启动流程卡顿（安全软件拦截 WebView2 / 受控目录 / 慢机器）。"
                    "前端仍在自动重试，最长等待 10 分钟。",
            exe=sys.executable, program_dir=program_dir(), log_file=log_file)
        # 只在打包态弹原生窗：源码运行时开发者看控制台与日志就够了。
        # 弹窗只做排查指引，不关闭程序；前端仍会在 10 分钟预算内持续重试 boot()。
        if getattr(sys, "frozen", False):
            _show_native_error(
                "ADB 设备指令台 · 界面引擎仍在启动",
                ["程序窗口已打开，界面与后台的连接在 60 秒内还没建立。",
                 "程序会在后台继续自动重试（最长 10 分钟），可以先不必关闭窗口。",
                 "若长时间仍无响应，常见原因：",
                 "· 安全软件（EDR / 杀毒 / 桌面管控）拦截了 WebView2；",
                 "· 程序运行在受控或临时目录（例如 UniAccessAgentDownloadData）；",
                 "· 首次运行 WebView2 冷启动慢，或 Runtime 损坏 / 版本异常。",
                 "建议按顺序尝试：",
                 "1. 把程序目录和 msedgewebview2.exe 加入安全软件白名单；",
                 "2. 把程序复制到普通目录（如 D:\\Apps\\ADB设备指令台）再运行；",
                 "3. 安装 / 修复 Microsoft Edge WebView2 Runtime。",
                 "日志文件：" + (log_file or "（未生成，请查看程序目录 logs 文件夹）")])
        # 首轮告警后继续观察：恢复则记录耗时，10 分钟仍未 boot 才记 give_up。
        t_wait = time.monotonic()
        deadline = t_wait + 540.0
        while time.monotonic() < deadline:
            time.sleep(15)
            if _is_booted():
                _rlog.event(
                    "boot", "frontend_recovered", level="INFO",
                    message="watchdog 告警后前端完成 boot()，启动已恢复",
                    waited_s=round(time.monotonic() - t_wait + 60.0, 1))
                return
        _rlog.event(
            "boot", "frontend_stuck_giveup", level="ERROR",
            message="dom_loaded 后约 10 分钟前端仍未完成 boot()：请按提示排查"
                    "安全软件 / 受控目录 / WebView2 Runtime")

    with contextlib.suppress(Exception):
        timer = threading.Timer(60.0, _check)
        timer.daemon = True
        timer.start()


def _process_age_seconds():
    """进程创建到现在过了多少秒；取不到返回 None（非 Windows）。

    单文件 exe（PyInstaller onefile）在 Python 代码执行**之前**要先把整包解压到
    临时目录，这段耗时程序内部任何计时都看不到——只能向系统要进程创建时间。
    启动日志里把它单列出来，才能判断「启动二十秒」是解压还是 WebView2 初始化。
    """
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes
        _u, _s, k32 = _win32()
        if k32 is None:
            return None
        created, exited = wintypes.FILETIME(), wintypes.FILETIME()
        kernel, user = wintypes.FILETIME(), wintypes.FILETIME()
        ok = k32.GetProcessTimes(k32.GetCurrentProcess(),
                                 ctypes.byref(created), ctypes.byref(exited),
                                 ctypes.byref(kernel), ctypes.byref(user))
        if not ok:
            return None
        # FILETIME：100ns 计数，起点 1601-01-01；11644473600 是 1601→1970 的秒数
        ft = (created.dwHighDateTime << 32) | created.dwLowDateTime
        return max(0.0, time.time() - (ft / 1e7 - 11644473600))
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        return None


# ---------------------------------------------------------------------------
# 打包态 Windows：清除「来自网络」标记（Mark-of-the-Web / Zone.Identifier）
#
# 为什么需要（**目录模式**下）：分发件是打包后的文件夹，用户从浏览器/IM/邮件
# 下载后解压，Windows 会给每个解出来的文件挂一条 NTFS 备用数据流
# Zone.Identifier（ZoneId=3 = Internet）。.NET Framework 的程序集加载器
# **拒绝加载**带此标记的托管 DLL：pythonnet 在 import clr /
# clr.AddReference 时抛 .NET 的 FileLoadException（HRESULT 0x80131515，
# 「未能加载文件或程序集 Microsoft.Web.WebView2.Core.dll」），内层是
# NotSupportedException「尝试从一个网络位置加载程序集」—— 也就是 .NET 的
# CAS 加载器判定「这个程序集来自网络」直接拒绝。
#
# 实测踩过的坑（本轮崩溃的真正原因）：**清理目录清单是手写的**，只列了
# pythonnet/runtime 与 clr_loader/ffi/dlls 两处，漏掉了 webview/lib。
# 于是 pythonnet 修好了、WebView2 的托管程序集紧接着炸 —— 报错路径
# "webview\lib\Microsoft.Web.WebView2.Core.dll" 正是漏网的那一个。
# 结论：**不能再靠手写清单**，改成「递归扫整个运行时目录树」。
#
# 为什么递归扫不会拖慢启动：实测（4500 个文件的合成树）整树 scandir 遍历
# 只要 ~4.5ms；真正耗时的是 DeleteFileW 的文件系统调用，而它只对**二进制**
# 后缀的文件发生（.dll/.pyd/.exe/.manifest），Python 源码/缓存一律跳过。
# 递归一次换掉「每加一个依赖就补一行清单」的长期失修，这笔买卖很划算。
#
# 解法：在 import clr 之前（webview.start 里才会 import，这里来得及）删掉这些
# 二进制的 :Zone.Identifier。删 ADS 不需要管理员权限，ADS 不存在时
# DeleteFileW 直接返回 FALSE、无副作用。
#
# **单文件模式（onefile）下这段清理基本是空转，但它必须留着**：
#   * 单文件模式把整包解压到 %TEMP% 下**每次新建**的目录，那些文件是当场
#     创建的，本就不带 Zone.Identifier —— .NET 不会再拒绝加载。也就是说
#     **崩溃在单文件模式下从结构上就消失了**（这正是改用单文件分发的
#     主要收益之一：同事只需要下载并双击一个 exe，不会再因为「解压目录
#     里的 DLL 带下载标记」而启动失败）。
#   * 但「用户可能把 exe 放在从网络下载的位置」这件事仍然存在：exe 自身
#     会带 Zone.Identifier，某些企业策略下这仍可能拦下 DLL 加载。留着
#     递归清理当兜底，代价只有几毫秒。
#   * 关键：**绝不能**因此去扫 exe 同目录（那可能是用户的「下载」文件夹，
#     里面还有别的下载物）。判定见 _motw_cleanup_dirs 的说明。
# ---------------------------------------------------------------------------
_MOTW_BINARY_SUFFIXES = (".dll", ".pyd", ".exe", ".manifest")


def _motw_needed():
    """只有「Windows + PyInstaller 打包态」才需要清理（源码运行 / Linux 空操作）。"""
    return os.name == "nt" and bool(getattr(sys, "frozen", False))


def _motw_cleanup_dirs():
    """需要递归清理的根目录。

    **只清「运行时目录树」（sys._MEIPASS）**，以及在「目录模式」下额外清
    exe 同目录。两种打包布局的差别很要紧：

    * 目录模式（onedir）：_MEIPASS = exe 旁的 _internal/，exe 同目录就是
      **程序自己的目录**（里面只有本程序的文件）。老版本 PyInstaller 还会
      把部分 DLL 平铺在 exe 旁边，一并清掉。
    * 单文件模式（onefile）：_MEIPASS = %TEMP% 下**每次新建**的临时目录
      （解出来的文件是当场创建的，本来就不带 Zone.Identifier）；而 exe
      同目录是**用户自己放 exe 的地方** —— 很可能就是「下载」文件夹，
      里面还有用户别的下载物。递归扫它会顺手删掉那些文件的「来自网络」
      标记（等于替用户解除了别的程序的下载来源标记），既越界又慢。
      故 onefile 下**只清 _MEIPASS**。

    判据用「_MEIPASS 是否位于 exe 同目录之下」：onedir 是（_internal 在
    exe 旁），onefile 不是（临时目录在别处）。这个判据不依赖 PyInstaller
    的内部命名约定。

    长路径安全：程序装在深层目录时，os.path.isdir 对超长路径返回 False →
    目录找不到 → MOTW 清理**静默跳过** → 那个崩溃又回来了，还查不出原因。
    """
    roots = []
    # 两段式打包：内层程序跑在启动器解压出来的运行时缓存目录里。那些文件是
    # 启动器**自己写盘**的，本来就不带 Zone.Identifier，再逐文件扫一遍纯属浪费
    # 启动时间（2000+ 个文件）。判据用启动器注入的环境变量。
    if (os.environ.get("ADCDC_PROGRAM_DIR") or "").strip():
        return roots
    meipass = getattr(sys, "_MEIPASS", "")
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    if not (meipass and path_isdir(meipass)):
        return roots
    # 判据：_MEIPASS 位于 exe 同目录**之下** → 目录模式（onedir）。
    # 单文件模式不满足：_MEIPASS 在 %TEMP% 下每次新建，解出来的每个文件都是
    # 引导器**当场创建**的，不可能带 Zone.Identifier —— 逐文件去删一个不存在的
    # 数据流纯属白烧启动时间（现场日志：78 个二进制 0.578s，占进程内启动的
    # 五分之一）。这种情况直接返回空，一次 stat 都不做。
    if not _is_under(exe_dir, meipass):
        return roots
    roots.append(meipass)
    if exe_dir and path_isdir(exe_dir) and exe_dir not in roots:
        # 目录模式下 exe 同目录就是程序自己的目录（只有本程序的文件），
        # 老版本 PyInstaller 还会把部分 DLL 平铺在 exe 旁边，一并清掉。
        roots.append(exe_dir)
    return roots


def _is_under(parent, child):
    """child 是否在 parent 之内（含相等）。用于避免重复扫描同一棵树。"""
    try:
        parent = os.path.normcase(os.path.abspath(parent))
        child = os.path.normcase(os.path.abspath(child))
    except (OSError, ValueError):
        return False
    if parent == child:
        return True
    return child.startswith(parent + os.sep)


def _iter_motw_files(root):
    """递归遍历 root，产出其中所有「二进制」文件的路径。

    只认二进制后缀（.dll/.pyd/.exe/.manifest）：Python 源码与 .pyc 带上
    Zone.Identifier 也不会让 .NET 拒绝加载它们，为它们多花 DeleteFileW 的
    系统调用纯属浪费。

    用显式栈而不是递归函数：目录层级不可控（用户可能把程序放在归档目录里），
    递归版遇到极深目录会撞 Python 的递归上限。
    """
    stack = [root]
    seen = set()
    while stack:
        current = stack.pop()
        # 目录可能被符号链接绕回自己：用 realpath 去重，防无限循环。
        try:
            key = os.path.realpath(current)
        except OSError:
            continue
        if key in seen:
            continue
        seen.add(key)
        try:
            entries = list(os.scandir(long_path(current)))
        except (OSError, ValueError):
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                    continue
                if not entry.name.lower().endswith(_MOTW_BINARY_SUFFIXES):
                    continue
            except OSError:
                continue
            yield entry.path


def _delete_zone_identifier(ads_path):
    """删除一条 :Zone.Identifier 备用数据流路径，非 Windows / 失败静默返回 False。

    ads_path 形如
    ``C:\\app\\_internal\\pythonnet\\runtime\\Python.Runtime.dll:Zone.Identifier``。
    由调用方拼好流名再传进来：这样清理逻辑一眼能看出动的是 ADS 而不是 DLL
    本体，单测也直接断言传参以 ``:Zone.Identifier`` 结尾即可。
    """
    if os.name != "nt":
        return False
    try:
        import ctypes
        fn = ctypes.windll.kernel32.DeleteFileW
        fn.argtypes = [ctypes.c_wchar_p]
        fn.restype = ctypes.c_int
        return bool(fn(ads_path))
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        return False


def _strip_mark_of_the_web():
    """清掉运行时目录树下所有二进制的「来自网络」标记，返回清理的文件数。

    全程不抛异常：清理失败只是让后面的 GUI 初始化仍可能失败，那种情况由
    _report_gui_init_failure 给出可操作的中文指引，绝不能在这里先崩掉。
    """
    if not _motw_needed():
        return 0
    count = 0
    with contextlib.suppress(Exception):
        for root in _motw_cleanup_dirs():
            for path in _iter_motw_files(root):
                _delete_zone_identifier(path + ":Zone.Identifier")
                count += 1
    return count


def _gui_failure_lines(exc):
    """GUI 初始化失败的中文提示行：pythonnet/MOTW 场景给可自救的步骤。"""
    msg = f"{type(exc).__name__}: {exc}"
    lines = [f"窗口启动失败：{msg}", ""]
    if ("Python.Runtime" in msg or "pythonnet" in msg.lower()
            or "Loader.Initialize" in msg or "CLR" in msg):
        lines += [
            "这通常是 Windows 把程序文件夹标记为「来自网络」后，.NET Framework",
            "拒绝加载其中组件导致的（多发于从浏览器 / IM 下载的 zip 直接解压）。",
            "",
            "请按顺序重试：",
            "  1. 关闭本程序，删除当前解压出来的整个文件夹；",
            "  2. 右键下载的 zip → 属性 → 勾选「解除锁定 / 取消锁定」→ 确定；",
            "  3. 重新解压到一个全新目录，再双击运行。",
            "  也可在该目录用 PowerShell 执行：Get-ChildItem -Recurse | Unblock-File",
        ]
    else:
        lines.append("请把下面的崩溃日志发给维护者以定位问题。")
    return lines


def _report_gui_init_failure(exc):
    """GUI 初始化失败：留一份完整崩溃日志 + 中文自救弹窗 + 一行启动打点。

    不重新抛异常，避免 crash hook 再弹一个通用「请把日志发给维护者」的重复窗口。
    """
    lines = _gui_failure_lines(exc)
    try:
        log = _write_crash_log("窗口启动失败（GUI 初始化）", type(exc), exc,
                               exc.__traceback__)
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        log = None
    if log:
        lines += ["", f"崩溃详情已写入：{log}"]
    with contextlib.suppress(Exception):
        with open(long_path(_boot_timing_path()), "a", encoding="utf-8") as f:
            f.write(f"[启动失败] {type(exc).__name__}: {exc}\n")
    _rlog.event("boot", "failed", level="ERROR",
                exc_type=type(exc).__name__, message=_rlog.redact(exc, limit=200),
                crash_log=log or "")
    with contextlib.suppress(Exception):
        _show_native_error("ADB 设备指令台 · 启动失败", lines)


def _pkg_version(name):
    """读取已安装包的版本号（源码运行 / 打包态都可用），失败返回空串。

    启动排障必须能对比「旧版能跑、新版不能跑」到底差在哪个依赖：
    旧 exe 内置的 pywebview / pythonnet 版本与本次构建一致与否，
    只靠 traceback 是看不出来的。
    """
    with contextlib.suppress(Exception):
        from importlib.metadata import version
        return version(name)
    return ""


def _log_startup_env():
    """把「哪台机器、什么环境、日志落在哪」一次性写进运行日志。

    现场排障第一步永远是确认这些：是否打包、程序目录在哪、WebView2 版本、
    日志文件实际写到了哪里（目录不可写时会回退到临时目录）。这些信息一旦
    缺失，「用户那边启动不了」就只能靠猜。
    """
    pv = []
    with contextlib.suppress(Exception):
        pv = _collect_pv_list()
    _rlog.event(
        "boot", "env",
        exe=sys.executable,
        frozen=bool(getattr(sys, "frozen", False)),
        python=sys.version.split()[0],
        platform=sys.platform,
        pid=os.getpid(),
        cwd=os.getcwd(),
        program_dir=program_dir(),
        log_dir=_rlog.log_dir(),
        log_file=_rlog.current_file(),
        webview2=",".join(pv) or "none",
        pywebview=_pkg_version("pywebview"),
        pythonnet=_pkg_version("pythonnet"),
        clr_loader=_pkg_version("clr-loader"),
        # 现场 USB 掉线排查关键项：程序实际用的是哪一个 adb.exe。用户可能
        # 在设置里选过另一份 adb，或 PATH 里有多份；与 PowerShell 里跑的
        # 不是同一个客户端时，行为差异（版本 / USB 后端）会直接被这份路径暴露。
        adb=_adb_on_path(),
        argv=" ".join(sys.argv[1:]),
    )


def _console_encoding_snapshot():
    """记录控制台 / 区域设置的关键项（中文 Windows 乱码类问题的证据）。"""
    with contextlib.suppress(Exception):
        _rlog.event(
            "boot", "locale",
            fs_encoding=sys.getfilesystemencoding(),
            stdio=(getattr(sys.stdout, "encoding", "") or ""),
            preferred=os.environ.get("PYTHONIOENCODING", ""),
            lang=os.environ.get("LANG", ""),
        )


def main():
    # 启动分段耗时日志：把「双击 → 窗口出现」这条链路的每一步都打出来，
    # 以后再觉得慢时能一眼定位卡在 import webview、_preflight 还是 WebApi 构造。
    _T0 = _MODULE_T0
    _reset_boot_timing_log()
    _MARK = _make_boot_mark(_T0)
    _MARK("main_enter（以上为 import backend/core）")
    # 双击 → 这里的耗时（onefile 解压 + 解释器启动）单独报一行：它不出现在
    # 任何一段 Python 计时里，却往往是「启动二十秒」的全部。
    age = _process_age_seconds()
    if age is not None:
        _MARK(f"process_age {age:.2f}s（进程创建 → Python 代码，含 onefile 解压）")

    # 崩溃兜底最先注册：保证后续任何阶段（含后台线程）的未捕获异常都有日志
    _install_crash_hooks()
    _redirect_stderr_to_file()
    _MARK("crash_hooks_done")
    # 环境指纹 + 日志落点：只记一次，定位「某台机器专属问题」时先看这两行。
    _log_startup_env()
    _console_encoding_snapshot()

    # 必须在任何 import clr 之前（它发生在下面的 webview.start 里）：清掉
    # onedir 分发件从网络下载后带上的「来自网络」标记，否则 .NET Framework
    # 拒绝加载 Python.Runtime.dll，窗口起不来。清理只扫少数二进制文件，
    # 打点里能看到它有没有意外变成新的启动瓶颈。
    n_motw = _strip_mark_of_the_web()
    if n_motw:
        _MARK(f"motw_cleared {n_motw:d} binaries")

    parser = argparse.ArgumentParser(description="ADB 设备指令台（Web 版）")
    parser.add_argument("--debug", action="store_true",
                        help="开启 WebView2 开发者工具（前端调试用）")
    parser.add_argument("--no-path-sync", action="store_true",
                        help="跳过注册表 PATH 同步（排查 adb 找不到时用）")
    args = parser.parse_args()

    if not args.no_path_sync:
        _refresh_system_path()

    # 先补建配置文件（缺失时按默认值生成），再读其中的 adb 目录注入 PATH，
    # 最后进入 preflight 的 adb 检测。
    _ensure_config_file()
    _apply_user_adb_dir()
    _MARK("path_ready")

    # 预检在创建窗口之前；adb 检查需在 PATH 同步之后，故放这里。
    # 注意：依赖缺失时此处弹窗后即 sys.exit(2)，不会往下走到 import webview。
    # adb 缺失为非阻断项（界面内引导配置），见 core.envcheck / WebApi.boot。
    _preflight()
    _MARK("preflight_done")

    api = WebApi()
    _MARK("WebApi_built")
    url = _resolve_index_url()
    return _launch(args, api, url, _T0=_T0)


def _redirect_stderr_to_file():
    """--windowed 打包态把 sys.stderr 落到 logs/gui_stderr.log（只做一次）。

    PyInstaller 的 windowed exe 没有控制台，sys.stderr 为 None。pywebview 在
    .NET 线程里执行 WinForms 窗口创建时，若 Python 抛异常，pythonnet 会尝试
    把 traceback 打到 stderr —— 但窗口线程不是 Python threading.Thread，既不走
    threading.excepthook，也不会弹窗，结果就是「进程秒退、退出码 0、无日志」。
    这里把 stderr/stdout 重定向到文件，确保这类静默失败留下可追查的 traceback。
    """
    if not getattr(sys, "frozen", False):
        return None
    try:
        if sys.stderr is not None:
            return None
        import tempfile
        base = _rlog.log_dir() or tempfile.gettempdir()
        os.makedirs(base, exist_ok=True)
        path = long_path(os.path.join(base, "gui_stderr.log"))
        f = open(path, "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stderr = f
        if sys.stdout is None:
            sys.stdout = f
        return path
    except Exception:  # noqa: BLE001  重定向失败绝不能影响启动
        return None


def _theme_window():
    """窗口显示后把原生标题栏改成与界面一致的主题（非 Windows / 失败静默）。

    标题栏是系统绘制的（本程序用原生标题栏，没有自绘），默认跟随 Windows 的
    「应用主题」：系统是浅色时，深色界面顶着一根近白的标题栏，割裂感很强。
    具体的 DWM 调用在 core/win_theme.py（可 headless 单测），这里只负责在
    合适的时机（窗口已经真正 Show 出来之后）把它叫起来，并按 config.json 的
    theme（dark / light / system）决定标题栏上色方案。

    [线程安全] 这里不再访问 window.native / WinForms Handle：之前通过
    webview.start(func=_theme_window) 在窗口构造之前并发访问 window.native.Handle，
    可能让 WinForms 句柄在错误线程创建，导致 GUI 线程构造表单时抛异常、窗口
    静默秒退（进程退出码 0）。现在只按 pid / 标题查顶层可见窗口（纯 Win32 API）。
    """
    with contextlib.suppress(Exception):
        from core import win_theme
        from core.prefs import load_prefs
        mode = "dark"
        with contextlib.suppress(Exception):
            m = load_prefs().get("theme")
            if m in ("dark", "light", "system"):
                mode = m
        win_theme.attach(None, mode=mode)


def _launch(args, api, url, _T0=None):
    """预检通过后真正拉起窗口。webview 在此函数内局部导入，保证即使 pywebview
    缺失，上面的 _preflight 也已先给出友好提示而非裸 ImportError。"""
    _T0 = _T0 or time.perf_counter()
    _MARK = _make_boot_mark(_T0)

    import webview
    _MARK("webview_imported")

    window = None
    # create_window 也纳入 try：WebView2 / CLR 可能在「建窗口」这一步就抛
    # （MOTW 标记的 DLL、DPI 初始化失败等）。早前它在 try 之外，这条失败路径
    # 既走不到中文自救弹窗，也跳过了 finally 的 api.shutdown()，残留后台线程。
    try:
        window = webview.create_window(
            "ADB 设备指令台",
            url=url,
            js_api=api,
            width=1380,
            height=880,
            min_size=(980, 620),
            # 与前端画布同色（frontend/css/app.css 的 --bg #0b0f14）：
            # 窗口未渲染出内容前的底色不再闪一下旧灰，启动观感与界面一致。
            background_color="#0b0f14",
            maximized=True,   # 启动时即最大化（创建时直接置窗体状态，避免先小窗再放大）
        )
        _MARK("window_created")

        # WebView2 环境创建（2s 上下）与页面渲染是两件事：window_created 之前的
        # create_window 只是登记，真正的引擎启动发生在 webview.start() 里。
        # 这两个点补上，日志才能区分「引擎慢」还是「页面慢」——原来只有
        # window_created → window_shown 一段，分不清是谁占的。
        shown_flag = {"shown": False}

        def _on_window_shown():
            shown_flag["shown"] = True
            _MARK("window_shown")
            # 主题上色必须等窗口真正 Show 之后再起线程：此前用
            # webview.start(func=_theme_window) 会在 GUI 线程还在构造 WinForms
            # 表单时就并发访问 window.native(Form).Handle，可能把句柄创建到
            # 错误线程，导致 GUI 线程异常退出、窗口未出现且进程退出码 0。
            import threading as _threading
            _threading.Thread(target=_theme_window, name="theme-window",
                              daemon=True).start()

        with contextlib.suppress(Exception):
            window.events.shown += _on_window_shown

            def _on_dom_loaded():
                _MARK("dom_loaded")
                _probe_frontend_bridge(window)
                _arm_boot_watchdog(api)
            window.events.loaded += _on_dom_loaded

        # 采用原生标题栏：启动即最大化（maximized=True），用户可随时用原生标题栏
        # 的「还原」按钮将窗口缩小为可自由调整的大小——不再需要自绘标题栏与
        # Win32 拖拽（相关遗留代码已随 v2026.0908.2228 清理，见 README）。
        # 配色用 DWM 属性改成与界面同色（core/win_theme.py），既保留系统的窗口
        # 行为（贴边分屏 / 双击最大化 / 高 DPI），又不让浅色标题栏压在深色界面上。

        # 窗口生命周期：webview.start() 在全部窗口关闭后返回，这里兜底做优雅收尾
        # （杀 PowerShell 会话、停自动轮询线程），避免残留后台进程。
        # 不再传 func=_theme_window：start(func=) 会在 GUI 线程创建窗口之前就
        # 启动线程，主题线程并发访问 WinForms 控件句柄会引发跨线程异常、窗口
        # 静默秒退。改为 events.shown 触发后再异步上色（见 _on_window_shown）。
        _MARK("webview_start")
        webview.start(debug=args.debug)
        if not shown_flag["shown"]:
            # 极端兜底：GUI 线程在建窗前异常退出时 pywebview.start() 会静默
            # 返回（例如 .NET 线程里抛异常被吞），主程序会以退出码 0 秒退，
            # 用户和启动器都只能看到「内层程序退出 code=0」。这里转成明确错误：
            # 写崩溃日志 + 弹中文指引，并把 stderr 里捕获的 traceback 落盘。
            raise RuntimeError(
                "pywebview GUI 线程在窗口显示前退出（未触发 shown 事件）；"
                "请查看程序目录 logs/gui_stderr.log 与 logs/runtime-*.log")
    except KeyboardInterrupt:
        print("[main] 收到中断信号，正在退出…", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        # pythonnet / WebView2 初始化失败（典型：onedir 分发件的 DLL 带
        # 「来自网络」标记，.NET Framework 拒绝加载）。MOTW 清理由上面兜底，
        # 这里再兜一层：只读目录 / 企业策略删不掉 ADS 时，给用户一条能自己
        # 操作的中文指引，而不是只留一句英文 RuntimeError + 通用崩溃弹窗。
        _report_gui_init_failure(exc)
        sys.exit(3)
    finally:
        _rlog.event("runtime", "window_closed", pid=os.getpid())
        try:
            api.shutdown()
        except Exception as ex:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            print(f"[main] 退出清理异常：{ex}", file=sys.stderr)
            _rlog.event("runtime", "shutdown_failed", level="ERROR",
                        message=_rlog.redact(ex, limit=200))
        _rlog.event("runtime", "exited", pid=os.getpid())
    return window


if __name__ == "__main__":
    main()
