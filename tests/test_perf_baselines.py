# -*- coding: utf-8 -*-
"""关键热路径的**吞吐下限**基准（防数量级退化，不是精确计时）。

为什么需要
----------
本项目是日志/性能监控工具，后端每秒要分类、过滤、搬运上万行设备数据。
这些热路径里藏着大量「曾经的优化」（deque 代替列表切片、预解析过滤词、
按 seq 算增量的 islice……），它们在代码里往往只有一句注释。若未来有人无意
改回 O(n) 写法，功能测试全绿、界面却开始卡 —— 这类退化功能测试抓不到。

本文件用当前实测吞吐的**宽松下限**（约 1/4）做门禁：
  * 只挡「数量级退化」（如快 40 万行/s 掉到 4 万行/s），
  * 不因 CI 机器快慢误报（下限远低于实测值）。

计时只用 time.perf_counter；样本量固定在「几十毫秒能跑完」的量级，
不显著拉长测试套件。更细的剖析请用 cProfile，不要在这里堆断言。
"""
import time

from backend.bus import BackendBus
from core.logcat import classify_line, match_filter, split_filter_terms

# 下限：实测约 43 万行/s（2026-12-06，开发机），取 1/4 留足机器差异余量。
_MIN_CLASSIFY_PER_S = 100_000
_MIN_MATCH_PER_S = 100_000
# push 实测约 56 万次/s；take 清空实测约 665 万次/s，均取宽松下限。
_MIN_PUSH_PER_S = 120_000
_MAX_TAKE_SECONDS = 1.0


def _sample_lines(n=40_000):
    return [
        f"12-05 10:11:12.{i % 1000:03d}  {1000 + i % 50:5d} 2000 "
        f"I Tag{i % 30:02d}: message number {i} payload abcdef"
        for i in range(n)
    ]


def test_classify_line_throughput_floor():
    """classify_line 是每行 logcat 的必经之路，吞吐不能被拖垮。"""
    lines = _sample_lines()
    t0 = time.perf_counter()
    for line in lines:
        assert classify_line(line) is not None
    rate = len(lines) / (time.perf_counter() - t0)
    assert rate >= _MIN_CLASSIFY_PER_S, f"classify_line 吞吐退化：{rate:.0f} 行/s"


def test_match_filter_throughput_floor():
    """多词 AND 过滤是热路径（每行 × 每词），吞吐需保持数量级。"""
    recs = [classify_line(line) for line in _sample_lines()]
    terms = split_filter_terms("Tag msg:number -level:E")
    t0 = time.perf_counter()
    for rec in recs:
        match_filter(rec, "", terms=terms)
    rate = len(recs) / (time.perf_counter() - t0)
    assert rate >= _MIN_MATCH_PER_S, f"match_filter 吞吐退化：{rate:.0f} 行/s"


def test_bus_push_take_throughput_floor():
    """事件总线 push/take 是前端轮询的底座，不能退回每次 O(n) 重建。"""
    bus = BackendBus()
    n = 40_000
    t0 = time.perf_counter()
    # 用控制类事件（logcat/running，非 append 不计行数）测纯 push 吞吐，
    # 避免触发 max_pending_lines 背压裁剪——那是正确性机制，会让「推了多少
    # 就取回多少」的断言失真。（注意 status 非 clear 会计行，这里不能用。）
    for i in range(n):
        bus.push("logcat", {"status": "running", "seq": i})
    push_rate = n / (time.perf_counter() - t0)
    assert push_rate >= _MIN_PUSH_PER_S, f"bus.push 吞吐退化：{push_rate:.0f} 次/s"

    t0 = time.perf_counter()
    taken = 0
    while True:
        batch = bus.take(max_n=2000, max_lines=2000)
        if not batch:
            break
        taken += len(batch)
    elapsed = time.perf_counter() - t0
    assert taken == n
    assert elapsed < _MAX_TAKE_SECONDS, f"bus.take 清空 {n} 事件耗时 {elapsed:.2f}s，疑似退化"
