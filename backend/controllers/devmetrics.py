"""backend.controllers.devmetrics —— 设备卡轻量指标采样（单次稳定后采样 + IO 串行）

设计约束见 backend.devmetrics 模块头。这里的编排原则是：

* **不再每 5s 自动打 adb shell**：跟随在线刷新只做一次「是否该采样」的轻量
  判断；设备上线并稳定 ``_STABLE_BEFORE_SAMPLE_S`` 秒后才采一次，之后不再
  自动重采（直到重连）。部分车机 adbd 在持续 `adb shell` / `shell + devices`
  并发下会直接断链，现场现象就是「程序开一会儿设备就掉线，别的程序只跑
  `adb devices` 能一直在线」。
* **与轮询 / 命令共用 adb_io_lock**：采样前拿锁，拿不到就跳过本轮，绝不和
  `adb devices` 或其他 shell 并发压在同一条 USB 链路上。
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
# 设备上线后先稳定这么久再打第一条 adb shell（秒）：覆盖插入 / adb 重启 /
# USB 重枚举后的脆弱窗口，避免设备刚回来就被指标查询再次拖掉。
_STABLE_BEFORE_SAMPLE_S = 20.0
# 失败后的冷却（秒）：本轮自动采样失败（超时/掉线）不再每 5s 重试打设备，
# 等用户手动刷新或重连后再补；成功则本连接周期内不再自动采样。
_RETRY_COOLDOWN_S = 60.0
# 拿 adb_io_lock 的等待上限（秒）：轮询只占锁 0.1s 左右，等不到说明有
# 命令 / 文件 / 截图等更长操作在跑，指标只是装饰，直接跳过本轮。
_LOCK_ACQUIRE_TIMEOUT_S = 0.5

# 区分「锁被占用」与「adb shell 失败」：前者不消耗重试冷却，5s 后下一轮可再试。
_LOCK_BUSY = object()


class DeviceMetricsMixin:
    """设备卡指标：稳定后采样一次 + IO 串行 + 事件广播。"""

    def _kick_dev_metrics(self, force=False):
        """每轮在线刷新后调用；只在设备稳定后 kick 一次，绝不每 5s 打 shell。"""
        if self.state.shutting_down:
            return
        try:
            items = self.devices.get_items()
        except Exception:  # noqa: BLE001  设备快照读不到就本轮不判断
            return
        online = []
        for d in items:
            if not d.get("ok"):
                continue
            serial = (d.get("serial") or "").strip()
            if serial:
                online.append(serial)
        if not online:
            # 先于 worker 清理：设备掉线后立刻忘掉它的计划，重连会重新等稳定窗口
            sched = getattr(self, "_dev_metrics_sched", None)
            if isinstance(sched, dict):
                sched.clear()
            pend = getattr(self, "_dev_metrics_pending", None)
            if isinstance(pend, set):
                pend.clear()
            return

        sched = getattr(self, "_dev_metrics_sched", None)
        if not isinstance(sched, dict):
            sched = {}
            self._dev_metrics_sched = sched
        now = time.monotonic()
        online_set = set(online)
        for serial in list(sched):
            if serial not in online_set:
                sched.pop(serial, None)
        for serial in online:
            if serial not in sched:
                sched[serial] = {"since": now, "sampled": False, "last_try": 0.0}

        due = []
        for serial in online:
            st = sched[serial]
            if not force:
                if st.get("sampled"):
                    continue
                if now - float(st.get("since", now)) < _STABLE_BEFORE_SAMPLE_S:
                    continue
                last_try = float(st.get("last_try") or 0.0)
                if last_try and now - last_try < _RETRY_COOLDOWN_S:
                    continue
            due.append(serial)
        if not due:
            return
        for serial in due:
            sched[serial]["last_try"] = now

        pend = getattr(self, "_dev_metrics_pending", None)
        if not isinstance(pend, set):
            pend = set()
            self._dev_metrics_pending = pend
        pend.update(due)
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
        """（命名 worker 内）对计划中的在线设备采一次轻量指标并广播。"""
        try:
            items = self.devices.get_items()
        except Exception:  # noqa: BLE001  设备快照读不到就本轮不采
            return
        online = [d for d in items if d.get("ok")]

        # 自动轮询路径会带 pending 计划（只采该采的设备）；单测 / 手动直接调用
        # 没有 pending 时保持旧语义：采所有在线设备。
        pending = getattr(self, "_dev_metrics_pending", None)
        targets = None
        if isinstance(pending, set):
            targets = set(pending)
            pending.clear()
        online_serials = set()
        for d in online:
            serial = (d.get("serial") or "").strip()
            if serial:
                online_serials.add(serial)
        if not online_serials:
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
        attempted = set()
        lock_busy = set()
        for d in online:
            serial = (d.get("serial") or "").strip()
            if not serial:
                continue
            if targets is not None and serial not in targets:
                continue
            # 正在 perf 监控：本模块不重复发 adb；前端会用 perf 数据填这张卡。
            if serial in busy:
                continue
            snap = self._read_dev_snapshot(serial)
            if snap is _LOCK_BUSY:
                lock_busy.add(serial)
                continue
            attempted.add(serial)
            if snap is None:
                # 读失败：保留上一轮值（卡片显示旧值而非闪成 --），但不更新基线
                if serial in cache:
                    fresh[serial] = cache[serial]
                continue
            metrics = dm.build_metrics(prev.get(serial), snap)
            if snap.get("stat") is not None:
                prev[serial] = snap["stat"]
            fresh[serial] = metrics

        # 清掉已掉线设备的基线与缓存（防重连后差分跨越掉线窗口）；仍在线但本轮
        # 未采样的设备保留旧缓存，不清空。
        for gone in list(prev):
            if gone not in online_serials:
                prev.pop(gone, None)
                cache.pop(gone, None)
        for gone in list(cache):
            if gone not in online_serials:
                cache.pop(gone, None)

        # 调度状态回写：本连接采样过一次（无论成败）就不再自动重复，避免失败时
        # 每 5s 重试把脆弱设备拖掉；被锁挡住的把它当作「本轮未执行」，下轮再试。
        sched = getattr(self, "_dev_metrics_sched", None)
        if isinstance(sched, dict):
            for serial in attempted:
                st = sched.get(serial)
                if isinstance(st, dict):
                    st["sampled"] = True
                    st["last_try"] = time.monotonic()
            for serial in lock_busy:
                st = sched.get(serial)
                if isinstance(st, dict):
                    st["last_try"] = 0.0

        self._dev_metrics_cache = dict(cache)
        self._dev_metrics_cache.update(fresh)
        if self.bus and fresh:
            self.bus.push("device_metrics", {
                "items": fresh,
                "at": time.time(),
            })

    def _read_dev_snapshot(self, serial):
        """一次 adb shell 取回该设备的三段原始数据；失败返回 None。

        与在线轮询 / 命令 / 文件共用 adb_io_lock，避免「shell + adb devices
        并发」把部分车机 adbd 拖断；拿不到锁返回 _LOCK_BUSY 由调用方下轮重试。
        """
        lock = getattr(self.devices, "adb_io_lock", None)
        acquired = False
        if lock is not None:
            try:
                acquired = lock.acquire(timeout=_LOCK_ACQUIRE_TIMEOUT_S)
            except Exception:  # noqa: BLE001  锁实现异常按忙碌跳过，不影响轮询
                acquired = False
            if not acquired:
                with contextlib.suppress(Exception):
                    _rlog.event("devmetrics", "skip_busy", level="DEBUG",
                                serial=serial)
                return _LOCK_BUSY
        try:
            r = self.subprocess.run(
                [self._adb_argv(), "-s", serial, "shell", dm.SCRIPT],
                **adb_kwargs(_SHELL_TIMEOUT_S))
        except Exception:  # noqa: BLE001  超时 / 掉线 / adb 异常一律静默降级
            with contextlib.suppress(Exception):
                _rlog.event("devmetrics", "shell_failed", level="DEBUG",
                            serial=serial)
            return None
        finally:
            if acquired:
                lock.release()
        if getattr(r, "returncode", 0) != 0 and not (r.stdout or "").strip():
            return None
        return dm.parse_snapshot(r.stdout or "")
