"""设备卡轻量指标（backend.devmetrics + DeviceMetricsMixin）单测。

无 adb 依赖：core 部分直接喂字符串；mixin 部分用最小 duck-typed 假件驱动，
只验证编排（跳过 perf 设备 / 差分基线 / 掉线清缓存 / 事件广播 / 失败降级）。
"""
import types

from backend import devmetrics as dm
from backend.controllers.devmetrics import DeviceMetricsMixin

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

    api.subprocess = types.SimpleNamespace(run=guarded)
    api._adb_argv = lambda: "adb"
    api._perfs = perfs or {}
    api._dev_metrics_prev = {}
    api._dev_metrics_cache = {}
    return api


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
    real_run = api.subprocess.run

    def track(argv, **kw):
        calls.append(argv[argv.index("-s") + 1])
        return real_run(argv, **kw)

    api.subprocess = types.SimpleNamespace(run=track)
    api._sample_dev_metrics()
    # S2 在 perf 监控中：不应对它发 adb shell
    assert calls == ["S1"]
    payload = api.bus.events[-1][1]
    assert "S1" in payload["items"] and "S2" not in payload["items"]


def test_sample_failure_keeps_last_value():
    items = [{"serial": "S1", "ok": True}]
    api = _make_api(items, {"S1": RAW}, fail_serials=("S1",))
    # 先成功一轮写入缓存
    api.subprocess = types.SimpleNamespace(
        run=_FakeSubprocessRun({"S1": RAW}))
    api._sample_dev_metrics()
    first = dict(api._dev_metrics_cache["S1"])
    # 再让采样失败
    def boom(argv, **kw):
        raise TimeoutError()
    api.subprocess = types.SimpleNamespace(run=boom)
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
    api = _make_api([], {})
    kicked = []
    api.workers = types.SimpleNamespace(
        spawn=lambda key, fn: kicked.append((key, fn)))
    api._kick_dev_metrics()
    assert kicked and kicked[0][0] == "dev_metrics"
