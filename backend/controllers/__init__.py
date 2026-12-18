"""backend.controllers —— WebApi 的各领域 Mixin 集合。"""

from .apk import ApkMixin
from .appmgr import AppManagerMixin
from .autorefresh import AutoRefreshMixin
from .base import WebApiBase
from .commands import CommandMixin
from .device import DeviceMixin
from .deviceinfo import DeviceInfoMixin
from .devmetrics import DeviceMetricsMixin
from .file import FileMixin
from .logcat import LogcatMixin
from .monkey import MonkeyMixin
from .perf import PerfMixin
from .record import RecordMixin
from .screenshot import ScreenshotMixin
from .settings import SettingsMixin
from .uielements import UiElementsMixin
from .update import UpdateMixin

__all__ = [
    "WebApiBase",
    "DeviceMixin",
    "CommandMixin",
    "AutoRefreshMixin",
    "LogcatMixin",
    "MonkeyMixin",
    "SettingsMixin",
    "ApkMixin",
    "AppManagerMixin",
    "DeviceInfoMixin",
    "DeviceMetricsMixin",
    "UpdateMixin",
    "ScreenshotMixin",
    "RecordMixin",
    "PerfMixin",
    "FileMixin",
    "UiElementsMixin",
]
