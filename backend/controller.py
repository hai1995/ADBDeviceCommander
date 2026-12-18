"""
backend.controller —— pywebview js_api 统一动作入口（薄 API 桥）
================================================================
职责只做「转发 + 编排」：
  * 状态            -> backend.state.AppState（集中状态管理）
  * 后台线程        -> backend.workers.Workers（去重 / 记档 / 关闭）
  * 设备列表        -> backend.device_service.DeviceManager（快照 + 刷新）
  * 命令会话        -> core.shell.ShellSession（持久 PowerShell）
  * 前端通知        -> backend.bus.BackendBus（push / take 事件队列）

pywebview 会把本类实例暴露为 window.pywebview.api，前端通过
  * api.boot()            窗口就绪后一次性初始化（命令加载 / 会话 / 自动轮询）
  * api.take_events()     轮询拉取事件增量（模拟 Tk 版 _poll_queue 语义）
  * 其它动作方法          直接返回同步结果，耗时操作一律交给后台线程
完成双向通信。本模块不 import webview，可被单测直接构造（session 可注入假件）。
"""
import os
import sys
import re
import time
from pathlib import Path
import json
import uuid
import threading
import subprocess
import zipfile
import itertools
import datetime
import tempfile
import shutil
from concurrent.futures import ThreadPoolExecutor
from core.constants import (
    VERSION, AUTO_REFRESH_MS, REC_DEATH_CHECK_S, adb_kwargs, safe_name, program_dir,
    resource_path, unique_path,
)
from core.commands import load_commands, save_click_deltas, save_user_commands, merge_builtins
from core.prefs import (load_prefs, load_prefs_checked, save_prefs,
                         save_prefs_checked, apply_adb_dir, get_pref, prefs_path,
                         resolve_save_dir, parse_adb_dirs, serialize_adb_dirs,
                         normalize_adb_dir, adb_dir_exists, MAX_ADB_DIRS)
from core import clipboard
from core import tmpfiles
from core.rootguard import root_intent, device_is_root, root_state
from core.shell import ShellSession, batch_command, run_batch
from core import wireless as wifi
from core import apk as apkinfo
from core import devinfo
from core import diag
from core import update as updater
from adb_inject import (
    transform, needs_device,
    merge_adb_shell_commands_detailed,
    SHELL_INTERACTIVE_RE,
    is_subshell_command,
)
from backend.bus import BackendBus
from backend.state import AppState
from backend.workers import Workers
from backend.device_service import DeviceManager
from backend.logcat_service import LogcatMonitor, LogcatCapture
from backend.screen_service import (
    ScreenCapturer, VideoRecorder, KEY_POINTER_LOCATION, KEY_SHOW_TOUCHES,
)
from backend.audio_service import (
    MicRecorder, DeviceAudioCapture,
)
from backend.mf_capture_service import MFCaptureService
from backend.file_service import FileService, push_timeout_for
from backend.scrcpy_service import ScrcpyLauncher, find_scrcpy, probe as scrcpy_probe_info
from backend.mirror_service import (
    PipeMirror, SnapMirror, FrameServer, find_player, probe_player, plan_size,
)
from backend.perf_service import (
    PerfMonitor, DEFAULT_INTERVAL, MAX_INTERVAL as PERF_MAX_INTERVAL,
    MIN_INTERVAL as PERF_MIN_INTERVAL, DEFAULT_THRESHOLDS,
    ALL_METRICS as PERF_ALL_METRICS,
    normalize_metrics as perf_normalize_metrics,
    threshold_rule_text as perf_rule_text, write_report as perf_write_report,
    write_compare_report as perf_write_compare,
    parse_thresholds as perf_parse_thresholds,
    build_thresholds as perf_build_thresholds,
    format_thresholds as perf_format_thresholds,
    default_threshold_expr as perf_default_threshold_expr,
    threshold_items as perf_threshold_items, ALERT_CRIT_RATIO as PERF_CRIT_RATIO,
    pkg_display as perf_pkg_display, list_packages as perf_list_installed,
    stop_monitors as perf_stop_monitors,
)

PERF_THRESHOLDS = DEFAULT_THRESHOLDS
PERF_MAX_DEVICES = 4
PERF_PKG_CACHE_S = 120
# \Z 而非 $：$ 在末尾换行前也匹配，与项目其它安全/边界校验正则保持同一约定。
_EXIT_RE = re.compile(r"^exit(?:\s+-?\d+)?\Z", re.IGNORECASE)
_UPDATE_HOSTS = (
    "github.com", "api.github.com", "codeload.github.com",
    "objects.githubusercontent.com", "raw.githubusercontent.com",
    "github-releases.githubusercontent.com",
)
_BAD_URL_CHARS = re.compile(r"[\\\s\x00-\x1f\x7f]")


def _host_allowed(url: str, extra=()) -> bool:
    """URL 是否为 http(s) 且主机在白名单（或 extra）内。

    浏览器（WHATWG URL）把反斜杠当路径分隔符，且会解析 userinfo；而 Python
    urlparse 对 `https://evil.com\\@github.com/x` 会给出 hostname=github.com。
    若只看 hostname，白名单就被绕过并真的打开 evil.com。因此统一先拒绝：
    URL 里任何反斜杠/空白/控制字符、netloc 里的 `@` userinfo、以及任何
    username/password 字段。
    """
    from urllib.parse import urlparse
    if not isinstance(url, str) or not url:
        return False
    if _BAD_URL_CHARS.search(url):
        return False
    try:
        p = urlparse(url)
        if p.scheme not in ("http", "https"):
            return False
        if "@" in p.netloc or p.username is not None or p.password is not None:
            return False
        # 触发端口解析校验（非法端口会抛 ValueError）
        _ = p.port
        # 去尾点：DNS 合法绝对 FQDN（如 github.com.）与 feed_url_allowed 的判定
        # 必须一致，否则「检查更新」放行、打开下载页却被白名单误拒。
        host = (p.hostname or "").lower().rstrip(".")
    except Exception:  # noqa: BLE001  解析异常一律拒绝
        return False
    if not host:
        return False
    for h in tuple(_UPDATE_HOSTS) + tuple(extra):
        # extra 来自 feed 的 hostname，同样要去尾点，才能和上面 host 的判定一致
        h = (h or "").lower().strip().rstrip(".")
        if h and (host == h or host.endswith("." + h)):
            return True
    return False

__all__ = [
    "AUTO_REFRESH_MS",
    "AppState",
    "MAX_ADB_DIRS",
    "adb_dir_exists",
    "normalize_adb_dir",
    "parse_adb_dirs",
    "serialize_adb_dirs",
    "BackendBus",
    "DEFAULT_INTERVAL",
    "DEFAULT_THRESHOLDS",
    "DeviceAudioCapture",
    "DeviceManager",
    "FileService",
    "FrameServer",
    "KEY_POINTER_LOCATION",
    "KEY_SHOW_TOUCHES",
    "LogcatCapture",
    "LogcatMonitor",
    "MFCaptureService",
    "MicRecorder",
    "PERF_ALL_METRICS",
    "PERF_CRIT_RATIO",
    "PERF_MAX_DEVICES",
    "PERF_MAX_INTERVAL",
    "PERF_MIN_INTERVAL",
    "PERF_PKG_CACHE_S",
    "PERF_THRESHOLDS",
    "Path",
    "PerfMonitor",
    "PipeMirror",
    "REC_DEATH_CHECK_S",
    "SHELL_INTERACTIVE_RE",
    "ScrcpyLauncher",
    "ScreenCapturer",
    "ShellSession",
    "batch_command",
    "run_batch",
    "SnapMirror",
    "ThreadPoolExecutor",
    "VERSION",
    "VideoRecorder",
    "Workers",
    "_EXIT_RE",
    "_UPDATE_HOSTS",
    "_host_allowed",
    "adb_kwargs",
    "apkinfo",
    "apply_adb_dir",
    "clipboard",
    "datetime",
    "device_is_root",
    "root_state",
    "devinfo",
    "diag",
    "find_player",
    "find_scrcpy",
    "get_pref",
    "is_subshell_command",
    "itertools",
    "json",
    "load_commands",
    "load_prefs",
    "load_prefs_checked",
    "merge_adb_shell_commands_detailed",
    "merge_builtins",
    "needs_device",
    "os",
    "perf_build_thresholds",
    "perf_default_threshold_expr",
    "perf_format_thresholds",
    "perf_list_installed",
    "perf_normalize_metrics",
    "perf_parse_thresholds",
    "perf_pkg_display",
    "perf_rule_text",
    "perf_stop_monitors",
    "perf_threshold_items",
    "perf_write_compare",
    "perf_write_report",
    "plan_size",
    "prefs_path",
    "probe_player",
    "program_dir",
    "push_timeout_for",
    "re",
    "resolve_save_dir",
    "resource_path",
    "root_intent",
    "safe_name",
    "shutil",
    "save_click_deltas",
    "save_prefs",
    "save_prefs_checked",
    "save_user_commands",
    "scrcpy_probe_info",
    "subprocess",
    "sys",
    "tempfile",
    "threading",
    "time",
    "tmpfiles",
    "transform",
    "unique_path",
    "updater",
    "uuid",
    "wifi",
    "zipfile",
]

# ---------------------------------------------------------------------------
# WebApi 由 backend.controllers 的各领域 Mixin 组合（方法实现见子模块）
# ---------------------------------------------------------------------------
from backend.controllers import (
    WebApiBase, DeviceMixin, CommandMixin, AutoRefreshMixin,
    LogcatMixin, MonkeyMixin, SettingsMixin, ApkMixin, AppManagerMixin, DeviceInfoMixin,
    DeviceMetricsMixin, UpdateMixin, ScreenshotMixin, RecordMixin, PerfMixin,
    FileMixin, UiElementsMixin,
)

class WebApi(WebApiBase, DeviceMixin, CommandMixin, AutoRefreshMixin, LogcatMixin, MonkeyMixin, SettingsMixin, ApkMixin, AppManagerMixin, DeviceInfoMixin, DeviceMetricsMixin, UpdateMixin, ScreenshotMixin, RecordMixin, PerfMixin, FileMixin, UiElementsMixin):
    """pywebview js_api：前端 window.pywebview.api.<method> 的调用面。

    方法按领域拆分到上方各 mixin 类，由本类统一继承；
    方法名与旧版完全一致，RPC 契约不变。
    """
