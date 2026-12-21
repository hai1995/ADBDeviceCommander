"""设备卡轻量指标（backend.devmetrics + DeviceMetricsMixin）单测。

无 adb 依赖：core 部分直接喂字符串；mixin 部分用最小 duck-typed 假件驱动，
只验证编排（跳过 perf 设备 / 差分基线 / 掉线清缓存 / 事件广播 / 失败降级）。
"""
import time
import types

import pytest

from backend import devmetrics as dm
from backend.controllers import devmetrics as dm_ctrl
from backend.controllers.devmetrics import DeviceMetricsMixin


@pytest.fixture(autouse=True)
def _restore_module_subprocess():
    """采样走模块级 subprocess.run；每个用例结束后还原，避免替身泄漏。"""
    orig = dm_ctrl.subprocess
    yield
    dm_ctrl.subprocess = orig

# 一段模拟的 adb shell 输出（与 dm.SCRIPT 的分段一一对应）
RAW = (
    "@@STAT\n"
    "cpu  1000 0 500 4000 100 0 0 0 0 0\n"
    "@@MEM\n"
    "MemTotal:        4000000 kB\n"
    "MemFree:          800000 kB\n"
    "MemAvailable:    1600000 kB\n"
    "Buffers:          100000 kB\n"
    "Cached:           500000 kB\n"
    "@@TEMP\n"
    "temperature: 315\n"
)


# ---------------------------------------------------------------- core 纯函数
def test_script_single_shell_three_sections():
    # 一次脚本必须含三段标记 + 三条数据源，且不含 sleep（低开销硬约束）
    assert "@@STAT" in dm.SCRIPT and "/proc/stat" in dm.SCRIPT
    assert "@@MEM" in dm.SCRIPT and "/proc/meminfo" in dm.SCRIPT
    assert "@@TEMP" in dm.SCRIPT and "temperature" in dm.SCRIPT
    assert "sleep" not in dm.SCRIPT


def test_parse_snapshot():
    s = dm.parse_snapshot(RAW)
    assert s["stat"] == {"total": 5600, "idle": 4100}
    assert s["mem"]["total_mb"] == round(4000000 / 1024.0, 1)
    assert s["mem"]["used_mb"] == round((4000000 - 1600000) / 1024.0, 1)
    assert s["temp"] == 31.5


def test_parse_snapshot_empty_is_safe():
    s = dm.parse_snapshot("")
    assert s["stat"] is None and s["mem"] is None and s["temp"] is None


def test_build_metrics_cpu_diff():
    prev = {"total": 1000, "idle": 800}          # 上一轮
    s = dm.parse_snapshot(RAW)                    # 本轮 total=5600 idle=4100
    m = dm.build_metrics(prev, s)
    # Δidle=3300 Δtotal=4600 → 1 - 3300/4600 ≈ 28.3%，钳在 [0,100]
    assert m["cpu"] is not None and 0 <= m["cpu"] <= 100
    assert abs(m["cpu"] - 28.3) < 0.5
    assert m["mem_total"] == round(4000000 / 1024.0, 1)
    assert m["mem_pct"] is not None and 0 <= m["mem_pct"] <= 100
    assert m["temp"] == 31.5


def test_build_metrics_no_baseline_cpu_is_none():
    m = dm.build_metrics(None, dm.parse_snapshot(RAW))
    assert m["cpu"] is None                        # 首轮无基线，前端显示 --


# ---------------------------------------------------------------- mixin 编排
class _FakeBus:
    def __init__(self):
        self.events = []

    def push(self, kind, payload=None):
        self.events.append((kind, payload))


class _FakeDevices:
    def __init__(self, items):
        self._items = items

    def get_items(self):
        return self._items


class _FakeSubprocessRun:
    def __init__(self, outputs):
        self.outputs = outputs                     # serial -> stdout
        self.calls = []

    def __call__(self, argv, **kw):
        serial = argv[argv.index("-s") + 1]
        self.calls.append(serial)
        out = self.outputs.get(serial, "")
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")


def _make_api(items, outputs, perfs=None, fail_serials=()):
    """用最小假件拼出一个能跑 _sample_dev_metrics 的对象。"""
    class Proc:
        def __init__(self, run):
            self.run = run

    class API(DeviceMetricsMixin):
        pass

    api = API()
    api.state = types.SimpleNamespace(shutting_down=False)
    api.bus = _FakeBus()
    api.devices = _FakeDevices(items)
    run = _FakeSubprocessRun(outputs)
    # 让指定设备抛异常，模拟超时 / 掉线
    real_call = run.__call__

    def guarded(argv, **kw):
        serial = argv[argv.index("-s") + 1]
        if serial in fail_serials:
            raise TimeoutError("timeout")
        return real_call(argv, **kw)

    dm_ctrl.subprocess = types.SimpleNamespace(run=guarded)
    api._adb_argv = lambda: "adb"
    api._perfs = perfs or {}
    api._dev_metrics_prev = {}
    api._dev_metrics_cache = {}
    return api


def test_read_snapshot_uses_module_subprocess_not_instance():
    """回归：WebApi 上没有 subprocess 属性，误用 self.subprocess 会被外层
    except 静默吞成 None —— 真实运行时设备卡 CPU / 内存 / 温度永远显示 --。"""
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})
    assert not hasattr(api, "subprocess")
    snap = api._read_dev_snapshot("S1")
    assert snap is not None, "真实调用链必须能拿到快照（模块级 subprocess）"
    assert snap["mem"]["total_mb"] > 0
    assert snap["temp"] == 31.5


def test_sample_broadcasts_metrics():
    items = [{"serial": "S1", "ok": True}, {"serial": "S2", "ok": True}]
    api = _make_api(items, {"S1": RAW, "S2": RAW})
    api._sample_dev_metrics()
    assert api.bus.events and api.bus.events[-1][0] == "device_metrics"
    payload = api.bus.events[-1][1]
    assert set(payload["items"]) == {"S1", "S2"}
    assert payload["items"]["S1"]["temp"] == 31.5
    assert len(api._dev_metrics_prev) == 2              # 差分基线已缓存


def test_sample_skips_perf_busy_device():
    items = [{"serial": "S1", "ok": True}, {"serial": "S2", "ok": True}]
    perfs = {"S2": types.SimpleNamespace(alive=lambda: True)}
    api = _make_api(items, {"S1": RAW, "S2": RAW}, perfs=perfs)
    calls = []
    real_run = dm_ctrl.subprocess.run

    def track(argv, **kw):
        calls.append(argv[argv.index("-s") + 1])
        return real_run(argv, **kw)

    dm_ctrl.subprocess = types.SimpleNamespace(run=track)
    api._sample_dev_metrics()
    # S2 在 perf 监控中：不应对它发 adb shell
    assert calls == ["S1"]
    payload = api.bus.events[-1][1]
    assert "S1" in payload["items"] and "S2" not in payload["items"]


def test_sample_failure_keeps_last_value():
    items = [{"serial": "S1", "ok": True}]
    api = _make_api(items, {"S1": RAW}, fail_serials=("S1",))
    # 先成功一轮写入缓存
    dm_ctrl.subprocess = types.SimpleNamespace(
        run=_FakeSubprocessRun({"S1": RAW}))
    api._sample_dev_metrics()
    first = dict(api._dev_metrics_cache["S1"])
    # 再让采样失败
    def boom(argv, **kw):
        raise TimeoutError()
    dm_ctrl.subprocess = types.SimpleNamespace(run=boom)
    api._sample_dev_metrics()
    assert api._dev_metrics_cache["S1"] == first      # 失败保留上一轮值


def test_sample_clears_gone_device_baseline():
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})
    api._sample_dev_metrics()
    assert "S1" in api._dev_metrics_prev
    # 下一轮 S1 掉线
    api.devices = _FakeDevices([])
    api._sample_dev_metrics()
    assert "S1" not in api._dev_metrics_prev
    assert "S1" not in api._dev_metrics_cache


def test_kick_uses_named_worker():
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})
    kicked = []
    api.workers = types.SimpleNamespace(
        spawn=lambda key, fn: kicked.append((key, fn)))
    api._dev_metrics_sched = {"S1": {"since": 0.0, "sampled": False, "last_try": 0.0}}
    api._kick_dev_metrics()
    assert kicked and kicked[0][0] == "dev_metrics"


# ---------------------------------------------------------------- 自动采样调度（第82轮起，第85轮恢复低频周期）
def test_kick_waits_stable_window_before_first_shell():
    """设备刚上线不立刻打 shell：稳定窗口内不启动 worker，窗口过后启动，随后按周期到点。"""
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})
    kicked = []
    api.workers = types.SimpleNamespace(spawn=lambda key, fn: kicked.append((key, fn)))
    api._kick_dev_metrics()
    assert kicked == [], "设备刚上线（稳定窗口内）不得发起 adb shell 采样"
    # 模拟设备已稳定超过阈值（把 since 拨到很久以前）
    api._dev_metrics_sched["S1"]["since"] = 0.0
    api._kick_dev_metrics()
    assert [k for k, _ in kicked] == ["dev_metrics"]
    # worker 尚未完成前再次 kick：占位 next_at 挡住，不重复采样
    api._kick_dev_metrics()
    assert len(kicked) == 1, "同一轮未完成前不能每 5s 重复 kick"


def test_kick_rearms_after_disconnect_and_skips_offline():
    api = _make_api([{"serial": "S1", "ok": False}], {"S1": RAW})
    kicked = []
    api.workers = types.SimpleNamespace(spawn=lambda key, fn: kicked.append((key, fn)))
    api._kick_dev_metrics()
    assert kicked == [] and getattr(api, "_dev_metrics_sched", {}) == {}
    api.devices = _FakeDevices([{"serial": "S1", "ok": True}])
    api._dev_metrics_sched = {"S1": {"since": time.monotonic(), "sampled": False,
                                     "last_try": 0.0}}
    api._kick_dev_metrics()
    assert kicked == [], "重连后的新设备必须先重新等稳定窗口"
    api._dev_metrics_sched["S1"]["since"] = 0.0
    api._kick_dev_metrics()
    assert len(kicked) == 1


def test_sample_pending_subset_keeps_other_device_cache():
    """自动路径按 pending 计划只采目标设备；其它在线设备的旧缓存不能被清掉。"""
    items = [{"serial": "S1", "ok": True}, {"serial": "S2", "ok": True}]
    api = _make_api(items, {"S1": RAW, "S2": RAW})
    api._dev_metrics_prev = {"S2": {"total": 1, "idle": 0}}
    api._dev_metrics_cache = {"S2": {"cpu": 12.3, "temp": 30.0}}
    api._dev_metrics_pending = {"S1"}
    calls = []
    real_run = dm_ctrl.subprocess.run

    def track(argv, **kw):
        calls.append(argv[argv.index("-s") + 1])
        return real_run(argv, **kw)

    dm_ctrl.subprocess = types.SimpleNamespace(run=track)
    api._sample_dev_metrics()
    assert calls == ["S1"], "只对 pending 里的设备发 shell"
    assert api._dev_metrics_cache["S2"]["cpu"] == 12.3, "未采样设备缓存保持"
    payload = api.bus.events[-1][1]
    assert set(payload["items"]) == {"S1"}


def test_sample_skips_when_io_lock_busy_and_rearms(monkeypatch):
    import threading
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})
    lock = threading.Lock()
    lock.acquire()
    api.devices = types.SimpleNamespace(get_items=lambda: [{"serial": "S1", "ok": True}],
                                        adb_io_lock=lock)
    api._dev_metrics_sched = {"S1": {"since": 0.0, "sampled": False,
                                     "last_try": time.time()}}
    calls = []
    dm_ctrl.subprocess = types.SimpleNamespace(
        run=lambda argv, **kw: calls.append(argv) or types.SimpleNamespace(
            returncode=0, stdout=RAW, stderr=""))
    monkeypatch.setattr(dm_ctrl, "_LOCK_ACQUIRE_TIMEOUT_S", 0.01)
    api._sample_dev_metrics()
    lock.release()
    assert calls == [], "拿不到 adb_io_lock 时不能与轮询并发执行 shell"
    assert api._dev_metrics_sched["S1"]["last_try"] == 0.0, "被锁挡住的这一轮应允许下轮重试"
    assert api._dev_metrics_sched["S1"]["next_at"] == 0.0
    assert not api.bus.events


def test_failure_backs_off_then_retries_after_cooldown():
    """采样失败不把 sampled 置 True：按冷却退避，冷却过后自动重试。"""
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW}, fail_serials=("S1",))
    kicked = []
    api.workers = types.SimpleNamespace(spawn=lambda key, fn: kicked.append((key, fn)))
    api._dev_metrics_sched = {"S1": {"since": 0.0, "sampled": False, "last_try": 0.0}}
    api._kick_dev_metrics()
    assert len(kicked) == 1
    kicked[0][1]()
    st = api._dev_metrics_sched["S1"]
    assert st["sampled"] is False
    assert st["next_at"] > time.monotonic() + 30, "失败后进入冷却窗口"
    api._kick_dev_metrics()
    assert len(kicked) == 1, "冷却期内不每 5s 重试打设备"
    st["next_at"] = 0.0
    api._kick_dev_metrics()
    assert len(kicked) == 2, "冷却结束自动重试"


def test_refresh_device_metrics_forces_target_and_skips_offline():
    """手动刷新：跳过稳定窗口只强制单台目标；离线设备直接拒绝且不启动 worker。"""
    items = [{"serial": "S1", "ok": True}, {"serial": "S2", "ok": True}]
    api = _make_api(items, {"S1": RAW, "S2": RAW})
    kicked = []
    api.workers = types.SimpleNamespace(spawn=lambda key, fn: kicked.append((key, fn)))
    # S1 刚上线仍在稳定窗口内
    api._dev_metrics_sched = {
        "S1": {"since": time.monotonic(), "sampled": False, "last_try": 0.0},
        "S2": {"since": time.monotonic(), "sampled": False, "last_try": 0.0},
    }
    res = api.refresh_device_metrics("S1")
    assert res["ok"] is True and res["serial"] == "S1"
    assert len(kicked) == 1 and kicked[0][0] == "dev_metrics"
    assert api._dev_metrics_pending == {"S1"}, "只强制采目标设备，不顺带打其他设备"
    kicked[0][1]()
    payload = api.bus.events[-1][1]
    assert set(payload["items"]) == {"S1"}
    api.devices = _FakeDevices([{"serial": "S1", "ok": False}])
    res = api.refresh_device_metrics("S1")
    assert res["ok"] is False and "不在线" in res["reason"]
    assert len(kicked) == 1, "离线设备不得启动采样 worker"
    assert api.refresh_device_metrics("")["ok"] is False


def test_force_refresh_not_swallowed_when_worker_busy():
    """手动刷新遇到仍在运行的采样 worker：spawn 被去重时不能被 60s 冷却吞掉。

    真实 Workers.spawn 对同名 key 去重：自动采样 worker 未结束时，手动刷新的
    spawn 会合并到旧 worker —— 而旧 worker 早已读过 pending、不会处理新加入
    的目标。此时若照常写 60s 冷却占位，用户点刷新后指标要等整整 60s 才更新。
    修复：检测到同名 worker 在跑时不写冷却（next_at 保持 0），让下一轮 5s
    轮询补采 pending 中残留的目标。现有假 workers 没有 is_running，正好掩盖
    了这个真实路径，故这里用带 is_running 的替身复现。
    """
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})
    kicked = []

    class _BusyWorkers:
        def spawn(self, key, fn, *a, **kw):
            kicked.append(key)

        def is_running(self, key=None):
            return True                    # 模拟自动采样 worker 仍在运行

    api.workers = _BusyWorkers()
    api._dev_metrics_sched = {
        "S1": {"since": 0.0, "sampled": True, "last_try": 0.0, "next_at": 0.0},
    }
    res = api.refresh_device_metrics("S1")
    assert res["ok"] is True
    assert kicked == ["dev_metrics"]
    assert api._dev_metrics_pending == {"S1"}, "手动目标仍进 pending 等待补采"
    assert api._dev_metrics_sched["S1"]["next_at"] == 0.0, (
        "worker 忙导致 spawn 被去重时不能写 60s 冷却，"
        "否则这次手动刷新被吞掉、60s 内不再补采")


def test_cold_kick_not_swallowed_when_worker_busy():
    """非 force 的自动 kick 若恰逢 worker 未结束（冷却已过），同样不能写冷却。"""
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})

    class _BusyWorkers:
        def spawn(self, key, fn, *a, **kw):
            pass

        def is_running(self, key=None):
            return True

    api.workers = _BusyWorkers()
    api._dev_metrics_sched = {
        "S1": {"since": 0.0, "sampled": True, "last_try": 0.0, "next_at": 0.0},
    }
    api._kick_dev_metrics()
    assert api._dev_metrics_sched["S1"]["next_at"] == 0.0


def test_worker_schedules_periodic_refresh_after_success():
    """worker 成功后写 sampled=True 并排下一次周期刷新；未到点不采，到点继续采。"""
    api = _make_api([{"serial": "S1", "ok": True}], {"S1": RAW})
    kicked = []
    api.workers = types.SimpleNamespace(spawn=lambda key, fn: kicked.append((key, fn)))
    api._dev_metrics_sched = {"S1": {"since": 0.0, "sampled": False, "last_try": 0.0}}
    api._kick_dev_metrics()
    assert len(kicked) == 1
    kicked[0][1]()                       # 同步执行 worker
    st = api._dev_metrics_sched["S1"]
    assert st["sampled"] is True
    assert st["next_at"] > time.monotonic(), "成功后排下一次周期刷新时间"
    api._kick_dev_metrics()
    assert len(kicked) == 1, "周期未到不重复打 shell"
    # 模拟周期已到（拨回 next_at）
    st["next_at"] = 0.0
    api._kick_dev_metrics()
    assert len(kicked) == 2, "周期到点后继续定时采样，CPU/内存/温度不会停在首次值"
