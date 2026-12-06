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
from core.ui_dump import build_tree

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


def _wide_hierarchy(n):
    """一个 parent 下 n 个**同签名**同级节点——最坏情况的同级消歧输入。"""
    parts = ["<?xml version=\"1.0\"?>", '<hierarchy rotation="0">',
             '<node index="0" class="android.widget.ListView" bounds="[0,0][1080,1920]">']
    for i in range(n):
        parts.append(
            f'<node index="{i % 10}" text="row {i}" resource-id="com.app:id/item_row" '
            f'class="android.widget.TextView" package="com.app" content-desc="" '
            f'clickable="true" enabled="true" bounds="[0,{i * 10}][1080,{i * 10 + 40}]"/>')
    parts.append("</node></hierarchy>")
    return "".join(parts)


def test_build_tree_wide_list_linear_floor():
    """宽列表界面的 XPath 同级消歧不能退回 O(n²)。

    历史缺陷：``_xpath_seg`` 对每个节点都遍历全部兄弟重算签名（含正则 +
    XPath 字面量拼接），build_tree 又对每个节点调用两次（主 XPath + 候选），
    于是「一个 parent 下 N 个同级节点」退化成 O(N²)——400 节点实测 350ms、
    1600 节点约 4s，列表界面直接卡死。改为按 parent 分组一次 Counter 统计
    签名出现次数后整体 O(N)（1600 节点约 60ms）。

    这里用宽松上限（约优化前的 1/10）只挡数量级退化，不因机器快慢误报；
    正确性则由 test_ui_inspector 的宽列表 xpath 测试保证。
    """
    n = 1600
    xml = _wide_hierarchy(n)
    t0 = time.perf_counter()
    result = build_tree(xml)
    elapsed = time.perf_counter() - t0
    assert result["ok"] is True and result["count"] == n + 1
    # 优化后实测约 0.06s（开发机）；旧实现约 3.9s。取 0.8s 留足机器差异余量。
    assert elapsed < 0.8, f"宽列表 {n} 节点 build_tree 耗时 {elapsed:.2f}s，疑似 O(n²) 退化"
