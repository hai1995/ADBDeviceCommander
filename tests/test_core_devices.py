"""测试 core.devices（设备解析与增量 diff 决策）。

这是「设备指令/工具广播目标」「自动勾选唯一可用设备」「不可操作设备取消勾选」
等核心行为的纯逻辑保障，独立于任何前端。
"""
from core.devices import parse_devices, plan_devices
from core.constants import is_usable, state_label


def test_parse_devices_basic():
    raw = (
        "List of devices attached\n"
        "abc123\tdevice\tmodel:Pixel\n"
        "def456\toffline\n"
    )
    devs = parse_devices(raw)
    assert ("abc123", "device", "Pixel") in devs
    assert ("def456", "offline", "") in devs


def test_parse_devices_serial_containing_space():
    """序列号里含空格的设备必须整条解析出来。

    回归：解析用 `parts = line.split(); serial, state = parts[0], parts[1]`。
    但 adb 在 mDNS 服务名冲突时会打印带空格后缀的序列号
    （`adb-XXXX (2)._adb-tls-connect._tcp`），按空白切分后序列号被截断、
    state 变成 `(2)` —— 设备既显示成乱码状态，又永远无法勾选下发。
    """
    raw = (
        "List of devices attached\n"
        "adb-26151FDF60083B-9tP4nl (2)._adb-tls-connect._tcp device "
        "product:pixel transport_id:2\n"
    )
    assert parse_devices(raw) == [
        ("adb-26151FDF60083B-9tP4nl (2)._adb-tls-connect._tcp", "device", ""),
    ]


def test_parse_devices_multiword_state_no_permissions():
    """两词状态 `no permissions` 不能被截成 `no`（否则中文说明表里那条永远用不上）。"""
    raw = ("List of devices attached\n"
           "????????????\tno permissions (user in plugdev group; "
           "are your udev rules wrong?)\n")
    assert parse_devices(raw) == [("????????????", "no permissions", "")]
    assert state_label("no permissions") == "无权限（注意 udev / 驱动）"


def test_parse_devices_keeps_unknown_state_via_fallback():
    """未来 adb 新增的状态词不在已知表里时，仍按旧的空白切分保留设备。"""
    raw = "List of devices attached\nA1\tbrand-new-state\n"
    assert parse_devices(raw) == [("A1", "brand-new-state", "")]


def test_plan_preserves_checked_on_refresh():
    # 已勾选的在线设备刷新后应保留勾选
    prev_checked = {"abc123": True}
    prev_state = {"abc123": "device"}
    prev_model = {"abc123": "Pixel"}
    devices = [("abc123", "device", "Pixel")]
    plan = plan_devices(prev_checked, prev_state, prev_model, devices)
    item = next(i for i in plan["items"] if i["serial"] == "abc123")
    assert item["checked"] is True
    assert plan["changed"] is False


def test_plan_auto_selects_single_usable_first_load():
    # 首次加载、仅一台可用设备时自动勾选
    plan = plan_devices({}, {}, {}, [("abc123", "device", "Pixel")])
    item = plan["items"][0]
    assert item["checked"] is True
    assert plan["first_load"] is True


def test_plan_keeps_checked_on_unusable_flicker():
    # 设备原先勾选，本次变为 offline，但仍在列表中：勾选记忆保留（不强制取消），
    # 计入 stat_changed；dropped 恒为空（新版不再因不可用而取消勾选）。
    prev_checked = {"abc123": True}
    prev_state = {"abc123": "device"}
    devices = [("abc123", "offline", "Pixel")]
    plan = plan_devices(prev_checked, prev_state, {}, devices)
    item = plan["items"][0]
    assert item["checked"] is True
    assert item["ok"] is False
    assert plan["dropped"] == []
    assert "abc123" in plan["stat_changed"]


def test_plan_reports_added_and_gone():
    prev_checked = {"abc123": True}
    prev_state = {"abc123": "device"}
    # abc123 消失，新增 xyz789；单轮消失仍在宽限内（不视为 gone）
    devices = [("xyz789", "device", "Pixel2")]
    plan = plan_devices(prev_checked, prev_state, {}, devices, now=100.0)
    assert plan["gone"] == []
    assert plan["added"] == ["xyz789"]
    assert plan["changed"] is True
    # 携带上一次完整快照（勾选 + 状态 + absent 时刻）继续刷新，超过宽限才真正 gone
    ck, st, pa = plan["checked"], plan["states"], plan["absent_streak"]
    plan2 = plan_devices(ck, st, {}, devices, prev_absent=pa, now=105.0)
    plan3 = plan_devices(plan2["checked"], plan2["states"], {}, devices,
                         prev_absent=plan2["absent_streak"], now=115.0)
    assert "abc123" in plan3["gone"]
    assert plan3["checked"].get("abc123") is not True


def test_plan_grace_is_time_based_not_refresh_count():
    """宽限必须按时间算：手动刷新不能把 15 秒压缩成「刷够 3 次就移除」。

    真机日志：设备短暂失联后用户连点「刷新」，两次手动刷新 + 一次自动轮询
    就凑满 3 个周期，设备 9~10 秒就被移除（注释承诺 15 秒）——而 USB 重枚举
    往往还需要更久。改为 time.monotonic 计时后，刷新次数再多也不消耗宽限。
    """
    model = {"abc123": "Pixel"}
    others = [("xyz789", "device", "Pixel2")]
    p = plan_devices({"abc123": True}, {"abc123": "device"}, model, others,
                     now=1000.0)
    assert p["gone"] == []
    # 同一秒内连点 5 次刷新：宽限内继续保持置灰卡片，不得移除
    for _ in range(5):
        p = plan_devices(p["checked"], p["states"], model, others,
                         prev_absent=p["absent_streak"], now=1001.0)
        assert p["gone"] == [], "手动刷新不应消耗断开宽限"
        assert any(it["serial"] == "abc123" and it["state"] == "reconnecting"
                   for it in p["items"])
    # 时间真的过去 15 秒才移除
    p = plan_devices(p["checked"], p["states"], model, others,
                     prev_absent=p["absent_streak"], now=1015.5)
    assert p["gone"] == ["abc123"]


def test_plan_grace_can_be_extended_per_serial():
    """`adb root` / `adb unroot` 会重启 adbd：那台设备的宽限要能单独延长。

    默认 15 秒扛不住 adbd 重启（车机还要等 USB 重枚举），设备会被误判成
    「已断开（已移除）」并遗忘勾选 —— 用户看到的就是「一执行 adb root 设备
    就掉了」。grace 按 serial 覆盖，其余设备不受影响。
    """
    model = {"abc123": "Pixel", "xyz789": "Pixel2"}
    others = [("xyz789", "device", "Pixel2")]
    p = plan_devices({"abc123": True}, {"abc123": "device"}, model, others,
                     now=500.0)
    assert p["gone"] == []
    # 40 秒后：默认宽限早已超时，但登记了 90 秒预期重启 → 仍是「重连中」
    p = plan_devices(p["checked"], p["states"], model, others,
                     prev_absent=p["absent_streak"], now=540.0,
                     grace={"abc123": 90.0})
    assert p["gone"] == []
    assert any(it["serial"] == "abc123" and it["state"] == "reconnecting"
               for it in p["items"])
    assert p["checked"]["abc123"] is True, "宽限内必须保留勾选记忆"
    # 超过登记的宽限才真正断开
    p = plan_devices(p["checked"], p["states"], model, others,
                     prev_absent=p["absent_streak"], now=590.5,
                     grace={"abc123": 90.0})
    assert p["gone"] == ["abc123"]


def test_extended_grace_does_not_leak_to_other_devices():
    """grace 只作用于登记的那台设备：别的设备照旧按 15 秒宽限。"""
    model = {"abc123": "Pixel", "def456": "Pixel3"}
    devices = [("xyz789", "device", "Pixel2")]
    p = plan_devices({"abc123": True, "def456": True},
                     {"abc123": "device", "def456": "device"},
                     model, devices, now=100.0)
    p = plan_devices(p["checked"], p["states"], model, devices,
                     prev_absent=p["absent_streak"], now=120.0,
                     grace={"abc123": 90.0})
    assert "def456" in p["gone"], "未登记的设备仍按默认 15 秒宽限"
    assert "abc123" not in p["gone"]


def test_usable_and_label_helpers():
    assert is_usable("device") is True
    assert is_usable("offline") is False
    assert state_label("unauthorized") == "未授权（请在设备屏幕上确认调试授权）"
    assert state_label("weird") == "weird"


def test_gone_device_triggers_changed_so_card_disappears():
    """设备「超宽限消失」的那一轮必须置 changed=True，否则置灰卡片永远挂着。

    回归：changed 只看 added / removed / stat_changed。设备要到第 3 轮才从宽限
    转成 gone，而它上一轮就已经不在列表里了 —— removed 为空、added 为空、
    stat_changed 为空，于是 changed=False。可后端算出的 items 已经少了一张卡片，
    前端却收不到新快照：界面一直显示那张 reconnecting 的灰卡，而状态栏同时播过
    「设备已断开（已移除）」，两边自相矛盾。
    """
    devices = [("xyz789", "device", "Pixel2")]
    model = {"xyz789": "Pixel2", "abc123": "Pixel"}
    p1 = plan_devices({"abc123": True}, {"abc123": "device"}, model, devices,
                      now=200.0)
    assert p1["changed"] is True
    assert any(it["serial"] == "abc123" and it["state"] == "reconnecting"
               for it in p1["items"])

    # 第 2 轮：仍在宽限内，卡片没变，不该重渲染（每 5 秒整表重建同样是问题）
    p2 = plan_devices(p1["checked"], p1["states"], model, devices,
                      prev_absent=p1["absent_streak"], now=205.0)
    assert p2["changed"] is False
    assert any(it["serial"] == "abc123" for it in p2["items"])

    # 第 3 轮：超过宽限 -> 卡片消失，必须重渲染
    p3 = plan_devices(p2["checked"], p2["states"], model, devices,
                      prev_absent=p2["absent_streak"], now=215.0)
    assert p3["gone"] == ["abc123"]
    assert all(it["serial"] != "abc123" for it in p3["items"])
    assert p3["changed"] is True


def test_plan_model_backfill_is_not_a_state_change():
    """设备刚连上时 model 先空、下一轮才补上：这不是「状态变化」。

    旧实现把 state 与 model 的差异合并进 stat_changed，上层据此播报
    「⚠ 设备 X 状态变为『可用』」—— 而它一直是可用，变的只是型号。用户被引去
    查设备状态（拔插线、重授权），真正的原因（adb 只是晚一轮才读到型号）无关。
    """
    plan = plan_devices({"abc123": True}, {"abc123": "device"},
                        {"abc123": ""}, [("abc123", "device", "Pixel")])
    assert plan["model_changed"] == ["abc123"]
    assert plan["state_changed"] == []
    # 仍要重渲染卡片（否则界面上一直是 unknown model），所以 changed 照旧为真
    assert plan["stat_changed"] == ["abc123"]
    assert plan["changed"] is True


def test_plan_real_state_change_is_reported_as_state_change():
    """状态真的变了（device → unauthorized）才进 state_changed。"""
    plan = plan_devices({"abc123": True}, {"abc123": "device"},
                        {"abc123": "Pixel"}, [("abc123", "unauthorized", "Pixel")])
    assert plan["state_changed"] == ["abc123"]
    assert plan["model_changed"] == []
