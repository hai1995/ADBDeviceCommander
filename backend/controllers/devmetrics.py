"""backend.controllers.devmetrics —— 设备卡轻量指标采样（稳定后低频定时刷新 + IO 串行）

设计约束见 backend.devmetrics 模块头。这里的编排原则是：

* **稳定后低频定时刷新**：设备上线并稳定 ``_STABLE_BEFORE_SAMPLE_S`` 秒后采
  首次；成功后按 ``_REFRESH_INTERVAL_S`` 周期刷新（CPU 差分需要连续两次采样），
  失败按 ``_RETRY_COOLDOWN_S`` 退避重试。相比第 82 轮前每 5s 无条件打 shell，
  频率降一半以上，且不会在失败时每 5s 重试把脆弱车机拖掉。
* **与轮询 / 命令共用 adb_io_lock**：采样前拿锁，拿不到就跳过本轮，绝不和
  `adb devices` 或其他 shell 并发压在同一条 USB 链路上。
* **手动刷新走 force**：`refresh_device_metrics(serial)` 立即强制单台采样
  （用户点侧栏概览刷新时同步更新设备卡的 CPU / 内存 / 温度），仍走同一把锁
  与命名 worker，不绕过串行约束。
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
from backend.controller import adb_kwargs, subprocess, time
from core import runtime_log as _rlog

# 单台 shell 的超时（秒）。指标只是「看个大概」，宁可几台超时也不要卡住轮询。
_SHELL_TIMEOUT_S = 3.0
# 设备上线后先稳定这么久再打第一条 adb shell（秒）：覆盖插入 / adb 重启 /
# USB 重枚举后的脆弱窗口，避免设备刚回来就被指标查询再次拖掉。
_STABLE_BEFORE_SAMPLE_S = 20.0
# 首次采样成功后的定时刷新间隔（秒）：保持 CPU / 内存 / 温度持续更新，
# 同时低于旧版 5s 无条件 shell 的频率，且受 adb_io_lock 串行保护。
_REFRESH_INTERVAL_S = 10.0
# 失败后的冷却（秒）：本轮采样失败（超时/掉线）退避重试，不在 5s 轮询里
# 连续重打脆弱设备；冷却结束后自动恢复尝试（成功过则恢复周期刷新）。
_RETRY_COOLDOWN_S = 60.0
# 拿 adb_io_lock 的等待上限（秒）：轮询只占锁 0.1s 左右，等不到说明有
# 命令 / 文件 / 截图等更长操作在跑，指标只是装饰，直接跳过本轮。
_LOCK_ACQUIRE_TIMEOUT_S = 0.5

# 区分「锁被占用」与「adb shell 失败」：前者不消耗重试冷却，5s 后下一轮可再试。
_LOCK_BUSY = object()


class DeviceMetricsMixin:
    """设备卡指标：稳定后低频周期采样 + IO 串行 + 事件广播。"""

    def refresh_device_metrics(self, serial=None):
        """手动触发单台设备的指标采样（侧栏概览刷新时同步更新上方设备卡）。

        只把调度时间拨到当前并复用自动采样同一套 worker / adb_io_lock，不绕过
        串行约束、不额外开线程；采样完成后通过 device_metrics 事件广播，前端
        只更新对应卡片的三格文本。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        s = (serial or "").strip()
        if not s:
            return {"ok": False, "reason": "请先选择设备"}
        try:
            items = self.devices.get_items()
        except Exception:  # noqa: BLE001  设备快照读不到按设备不在线处理
            items = []
        if not any((d.get("serial") or "").strip() == s and d.get("ok") for d in items):
            return {"ok": False, "reason": "设备不在线"}
        self._kick_dev_metrics(force=True, only=s)
        return {"ok": True, "serial": s}

    def _kick_dev_metrics(self, force=False, only=None):
        """每轮在线刷新后调用；只做轻量「是否到点」判断，到点才 spawn 采样 worker。

        force=True（手动刷新）跳过稳定窗口 / 冷却立即采指定设备；only 为单个
        serial 或 serial 集合，限制本次只处理该设备。
        """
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
                sched[serial] = {"since": now, "sampled": False, "last_try": 0.0,
                                 "next_at": 0.0}

        only_set = None
        if only is not None:
            if isinstance(only, str):
                only_set = {only.strip()} if only.strip() else set()
            else:
                only_set = {str(x).strip() for x in only if str(x).strip()}
        busy = self._perf_busy_serials()

        due = []
        for serial in online:
            if only_set is not None and serial not in only_set:
                continue
            if serial in busy:
                continue
            st = sched[serial]
            if not force:
                # 非强制：到点（next_at）才采；首次还要等稳定窗口
                if now < float(st.get("next_at") or 0.0):
                    continue
                if not st.get("sampled") and \
                        now - float(st.get("since", now)) < _STABLE_BEFORE_SAMPLE_S:
                    continue
            due.append(serial)
        if not due:
            return
        # 同名 worker 仍在运行时，下面的 spawn 会被 Workers 去重：本次 due 只会
        # 落进 pending，等正在跑的 worker 结束后由下一轮轮询补采（worker 开头才
        # 读 pending，早已读过的这轮不会带上新目标）。此时若照常写 60s 冷却占位，
        # next_at 被推远，下一轮 kick 被 it 挡住——手动刷新就被静默吞掉，指标最长
        # 60s 不更新。故 worker 忙时保持 next_at=0，让下轮 5s 轮询能重新 kick。
        # 真实 Workers 有 is_running；测试替身可能没有，缺失时按不忙处理，保持
        # 原占位语义（这些替身会同步执行 worker，不存在去重窗口）。
        worker_busy = False
        is_running = getattr(self.workers, "is_running", None)
        if callable(is_running):
            try:
                worker_busy = bool(is_running("dev_metrics"))
            except Exception:  # noqa: BLE001  探测失败按不忙处理，不拖累采样
                worker_busy = False
        for serial in due:
            sched[serial]["last_try"] = now
            if worker_busy:
                # spawn 将被去重：保持到点状态，下一轮轮询重新 kick 补采 pending。
                sched[serial]["next_at"] = 0.0
            else:
                # 先占位到冷却时间，防止 worker 未完成时下轮 5s 又把它当到点重复
                # kick；成功后 worker 会改写为 now + _REFRESH_INTERVAL_S。
                sched[serial]["next_at"] = now + _RETRY_COOLDOWN_S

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
        ok_serials = set()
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
            ok_serials.add(serial)

        # 清掉已掉线设备的基线与缓存（防重连后差分跨越掉线窗口）；仍在线但本轮
        # 未采样的设备保留旧缓存，不清空。
        for gone in list(prev):
            if gone not in online_serials:
                prev.pop(gone, None)
                cache.pop(gone, None)
        for gone in list(cache):
            if gone not in online_serials:
                cache.pop(gone, None)

        # 调度状态回写：成功 → 记录 sampled 并排下一次周期刷新；失败 → 退避到
        # 冷却之后（保留 sampled 语义：成功过则冷却结束恢复周期刷新）。被锁挡住
        # 的当作「本轮未执行」，清空到点时间让下轮 5s 轮询可再试。
        now2 = time.monotonic()
        sched = getattr(self, "_dev_metrics_sched", None)
        if isinstance(sched, dict):
            for serial in attempted:
                st = sched.get(serial)
                if not isinstance(st, dict):
                    continue
                st["last_try"] = now2
                if serial in ok_serials:
                    st["sampled"] = True
                    st["next_at"] = now2 + _REFRESH_INTERVAL_S
                else:
                    st["next_at"] = now2 + _RETRY_COOLDOWN_S
            for serial in lock_busy:
                st = sched.get(serial)
                if isinstance(st, dict):
                    st["last_try"] = 0.0
                    st["next_at"] = 0.0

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
            r = subprocess.run(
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
