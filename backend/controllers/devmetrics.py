"""backend.controllers.devmetrics —— 设备卡轻量指标采样（跟随在线刷新节奏）

设计约束见 backend.devmetrics 模块头。这里的编排原则是：

* **跟随 5s 在线刷新**：由 AutoRefreshMixin._auto_loop 每轮 refresh 后 kick 一次，
  不自己另起定时器——设备在线轮询的节奏就是指标节奏，不多跑一轮 adb。
* **一次 shell 一台**：每台设备只发一条 `adb shell`（脚本一次取全三项）。
* **不叠加**：实际采样丢进命名 worker `dev_metrics`，上一轮没结束就不启动
  新的（Workers.spawn 同名去重），adb 卡顿时不会堆积一串采样线程。
* **跳过正在 perf 监控的设备**：性能监控本就在 1Hz 采同类指标，再采一份是
  重复开销——前端卡片对这类设备改用 perf 面板的数据（由前端合并）。
* **失败静默**：单台超时 / 掉线只让那台指标为 None，不 push status、不刷屏。
* **懒初始化**：缓存用 getattr 兜底，不碰 base.py 的 __init__，保持改动局部。
"""
import contextlib

from backend import devmetrics as dm
from backend.controller import adb_kwargs, time
from core import runtime_log as _rlog

# 单台 shell 的超时（秒）。指标只是「看个大概」，宁可几台超时也不要卡住轮询。
_SHELL_TIMEOUT_S = 3.0


class DeviceMetricsMixin:
    """设备卡指标：低频采样 + 事件广播。"""

    def _kick_dev_metrics(self):
        """每轮在线刷新后调用；把实际采样丢进去重 worker，绝不阻塞轮询线程。"""
        if self.state.shutting_down:
            return
        self.workers.spawn("dev_metrics", self._sample_dev_metrics)

    def _perf_busy_serials(self):
        """正在运行的性能监控设备（跳过它们，避免重复 adb shell）。

        _perfs 由 PerfMixin 维护（serial -> PerfMonitor）；未初始化或结构异常时
        返回空集，宁可多采一台也不让本模块把主流程拖垮。
        """
        out = set()
        perfs = getattr(self, "_perfs", None) or {}
        for serial, mon in perfs.items():
            with contextlib.suppress(Exception):
                if mon and mon.alive():
                    out.add(serial)
        return out

    def _sample_dev_metrics(self):
        """（命名 worker 内）对所有在线设备采一次轻量指标并广播。"""
        try:
            items = self.devices.get_items()
        except Exception:  # noqa: BLE001  设备快照读不到就本轮不采
            return
        online = [d for d in items if d.get("ok")]
        if not online:
            # 无在线设备：清空缓存，避免下次连上后拿到过期基线算出离谱 CPU%
            self._dev_metrics_prev = {}
            self._dev_metrics_cache = {}
            return

        prev = getattr(self, "_dev_metrics_prev", None)
        if prev is None:
            prev = {}
            self._dev_metrics_prev = prev
        cache = getattr(self, "_dev_metrics_cache", None)
        if cache is None:
            cache = {}
            self._dev_metrics_cache = cache

        busy = self._perf_busy_serials()
        fresh = {}
        seen = set()
        for d in online:
            serial = (d.get("serial") or "").strip()
            if not serial:
                continue
            seen.add(serial)
            # 正在 perf 监控：本模块不重复发 adb；前端会用 perf 数据填这张卡。
            if serial in busy:
                continue
            snap = self._read_dev_snapshot(serial)
            if snap is None:
                # 读失败：保留上一轮值（卡片显示旧值而非闪成 --），但不更新基线
                if serial in cache:
                    fresh[serial] = cache[serial]
                continue
            metrics = dm.build_metrics(prev.get(serial), snap)
            if snap.get("stat") is not None:
                prev[serial] = snap["stat"]
            fresh[serial] = metrics

        # 清掉已掉线设备的基线与缓存（防重连后差分跨越掉线窗口）
        for gone in list(prev):
            if gone not in seen:
                prev.pop(gone, None)
                cache.pop(gone, None)

        self._dev_metrics_cache = fresh
        if self.bus and fresh:
            self.bus.push("device_metrics", {
                "items": fresh,
                "at": time.time(),
            })

    def _read_dev_snapshot(self, serial):
        """一次 adb shell 取回该设备的三段原始数据；失败返回 None。"""
        try:
            r = self.subprocess.run(
                [self._adb_argv(), "-s", serial, "shell", dm.SCRIPT],
                **adb_kwargs(_SHELL_TIMEOUT_S))
        except Exception:  # noqa: BLE001  超时 / 掉线 / adb 异常一律静默降级
            with contextlib.suppress(Exception):
                _rlog.event("devmetrics", "shell_failed", level="DEBUG",
                            serial=serial)
            return None
        if getattr(r, "returncode", 0) != 0 and not (r.stdout or "").strip():
            return None
        return dm.parse_snapshot(r.stdout or "")
