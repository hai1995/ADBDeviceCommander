# -*- coding: utf-8 -*-
"""元素审查（uiautomator dump）测试：XML 解析 / bounds / XPath / 双通道 / API 编排。"""
from unittest.mock import patch

import pytest

from backend.controller import WebApi
from core import prefs as prefs_mod
from core import ui_dump as u
from backend.controllers import uielements as ue


def _xml(text_child='text="按钮" resource-id="com.x:id/btn" clickable="true"',
         bounds="[10,20][110,60]"):
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<hierarchy rotation="0">'
            '<node index="0" text="" resource-id="" class="android.widget.FrameLayout" '
            'package="com.x" content-desc="" checkable="false" checked="false" '
            'clickable="false" enabled="true" focusable="false" focused="false" '
            'scrollable="false" long-clickable="false" password="false" selected="false" '
            'bounds="[0,0][1080,1920]">'
            '<node index="0" %s class="android.widget.Button" package="com.x" '
            'content-desc="" checkable="false" checked="false" enabled="true" '
            'focusable="true" focused="false" scrollable="false" long-clickable="false" '
            'password="false" selected="false" bounds="%s"/>'
            '</node></hierarchy>') % (text_child, bounds)


# ---------------- extract_xml ----------------
def test_extract_xml_strips_preamble():
    raw = 'UI hierchary dumped to: /dev/tty\n' + _xml() + '\ntrailing'
    out = u.extract_xml(raw.encode("utf-8"))
    assert out.startswith("<?xml")
    assert out.endswith("</hierarchy>")


def test_extract_xml_none_when_no_hierarchy():
    assert u.extract_xml(None) == ""
    assert u.extract_xml("permission denied") == ""
    assert u.extract_xml("<hierarchy>unclosed") == ""


# ---------------- parse_bounds ----------------
def test_parse_bounds():
    assert u.parse_bounds("[10,20][110,60]") == (10, 20, 110, 60)
    assert u.parse_bounds(" [0,0][1,1] ") == (0, 0, 1, 1)
    assert u.parse_bounds("[-5,-6][7,8]") == (-5, -6, 7, 8)
    assert u.parse_bounds("") is None
    assert u.parse_bounds("[1,2]") is None
    assert u.parse_bounds("garbage") is None
    # 畸形超长坐标（手改 XML / 坏 dump）：拒绝，避免污染前端画布比例
    assert u.parse_bounds("[0,0][999999999999999999999999,1]") is None
    assert u.parse_bounds("[0,0][1,100001]") is None          # 超上限
    assert u.parse_bounds("[0,0][1,100000]") == (0, 0, 1, 100000)  # 边界内保留
    assert u.parse_bounds("[-3,-4][100,200]") == (-3, -4, 100, 200)  # 真机负数保留


# ---------------- build_tree ----------------
def test_build_tree_structure_and_derived_fields():
    r = u.build_tree(_xml())
    assert r["ok"] is True
    assert r["count"] == 2
    assert r["rotation"] == 0
    child = r["flat"][1]
    assert child["text"] == "按钮"
    assert child["clickable"] is True
    assert child["enabled"] is True
    assert child["bounds_list"] == [10, 20, 110, 60]
    assert (child["x"], child["y"], child["w"], child["h"]) == (10, 20, 100, 40)
    assert (child["cx"], child["cy"]) == (60, 40)
    assert child["order"] == 1
    assert "com.x:id/btn" in child["xpath"]


def test_build_tree_error_paths():
    assert u.build_tree("")["ok"] is False
    bad = u.build_tree('<?xml version="1.0"?><hierarchy><node broken')
    assert bad["ok"] is False
    assert "解析失败" in bad["error"]


def test_build_tree_escaped_text():
    r = u.build_tree(_xml(text_child='text="A&amp;B &lt;x&gt;"'))
    assert r["flat"][1]["text"] == "A&B <x>"


def test_build_tree_deep_nesting_does_not_raise():
    """畸形/恶意 hierarchy 深层嵌套不得抛 RecursionError 冒泡到 js_api 桥。

    设备端 dump 完全不可信；早前 build_tree 的递归 walk 在数千层嵌套下
    RecursionError，且 ui_dump() 未捕获 -> 前端「调用后端失败」。现在应在
    纯逻辑层就拒绝，返回结构化 ok=False。
    """
    depth = getattr(u, "MAX_TREE_DEPTH", 200) + 500
    deep = ('<node class="android.widget.LinearLayout" bounds="[0,0][1,1]">' * depth
            + '<node class="android.widget.TextView" bounds="[0,0][1,1]"/>'
            + '</node>' * depth)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<hierarchy rotation="0">' + deep + '</hierarchy>')
    r = u.build_tree(xml)
    assert isinstance(r, dict)
    assert r["ok"] is False
    assert r["flat"] == []
    assert r["error"]  # 有可读原因，不是空串


def test_doctype_entities_stripped_before_parse():
    """DOCTYPE/内部实体必须在解析前剥离，杜绝实体展开（billion laughs）。

    即便当前 CPython 的 expat 已内置放大因子限制，也不能依赖它——旧 Python
    / 嵌入环境不保证。剥离后，引用实体的属性要么原样保留字面量、要么解析
    失败，绝不出现被展开成 N 倍的内容。
    """
    xml = ('<?xml version="1.0"?>\n'
           '<!DOCTYPE hierarchy [<!ENTITY boom "EXPANDED">&lol "x">]>\n'
           '<hierarchy rotation="0">'
           '<node text="&boom;" bounds="[0,0][1,1]"/></hierarchy>')
    cleaned = u._strip_doctype(xml)
    assert "<!DOCTYPE" not in cleaned
    assert "<!ENTITY" not in cleaned
    # 正文保留（hierarchy 及其节点仍在）
    assert "<hierarchy" in cleaned and "<node" in cleaned


def test_strip_doctype_handles_many_unclosed_declarations_linearly():
    """重复未闭合 DOCTYPE 不能触发正则回溯 DoS（旧实现 26KB 就要数百毫秒）。"""
    import time
    xml = "<!DOCTYPE a [" * 5000 + "<hierarchy rotation='0'/>"
    t0 = time.monotonic()
    cleaned = u._strip_doctype(xml)
    elapsed = time.monotonic() - t0
    assert "<!DOCTYPE" not in cleaned
    assert elapsed < 1.0, "线性扫描不应被大量 DOCTYPE 拖慢: %.2fs" % elapsed


def test_build_tree_oversize_xml_rejected():
    """超过上限的 hierarchy 直接拒绝，避免超大输出打爆内存。"""
    big = ('<?xml version="1.0"?><hierarchy rotation="0">'
           '<node text="' + "x" * (getattr(u, "MAX_XML_BYTES", 8 * 1024 * 1024) + 100)
           + '" bounds="[0,0][1,1]"/></hierarchy>')
    r = u.build_tree(big)
    assert r["ok"] is False
    assert r["flat"] == []


def test_xpath_uses_index_when_no_id_or_class():
    node = {"class": "", "resource-id": "", "index": "3"}
    xp = u.xpath_for(node)
    assert xp.endswith("node[@index='3']")


def test_xpath_dynamic_id_uses_starts_with():
    node = {"class": "android.widget.Button", "resource-id": "com.x:id/btn_12345",
            "text": "提交", "index": "0"}
    xp = u.xpath_for(node)
    assert "starts-with(@resource-id, 'com.x:id/btn_')" in xp
    assert "btn_12345" not in xp          # 动态尾缀不进 XPath


def test_xpath_text_when_no_id():
    node = {"class": "android.widget.TextView", "resource-id": "",
            "text": "提交订单", "index": "2"}
    xp = u.xpath_for(node)
    assert "normalize-space(@text)='提交订单'" in xp


def test_xpath_literal_handles_both_quotes():
    assert u._xpath_literal("plain") == "'plain'"
    assert u._xpath_literal("it's") == '"it\'s"'
    mixed = u._xpath_literal("a'b\"c")
    assert mixed.startswith("concat(") and "'" in mixed and '"' in mixed


def test_xpath_text_too_long_or_multiline_not_used():
    node = {"class": "android.widget.TextView", "resource-id": "",
            "text": "x" * 80, "index": "0"}
    assert "normalize-space" not in u.xpath_for(node)
    node["text"] = "line1\nline2"
    assert "normalize-space" not in u.xpath_for(node)


def test_xpath_same_level_duplicate_adds_index():
    xml = ('<?xml version="1.0"?><hierarchy rotation="0">'
           '<node index="0" text="" class="android.widget.LinearLayout" bounds="[0,0][100,200]">'
           '<node index="0" text="A" resource-id="com.x:id/item" class="android.widget.TextView" bounds="[0,0][100,50]"/>'
           '<node index="1" text="B" resource-id="com.x:id/item" class="android.widget.TextView" bounds="[0,50][100,100]"/>'
           '</node></hierarchy>')
    t = u.build_tree(xml)
    xp1, xp2 = t["flat"][1]["xpath"], t["flat"][2]["xpath"]
    assert xp1 != xp2 and "@index='0'" in xp1 and "@index='1'" in xp2


def test_wide_list_sibling_disambiguation_still_correct():
    """宽列表消歧改为一次性 Counter 统计后，index 消歧结果须与逐兄弟比较一致。

    这是 O(n²)→O(n) 优化的正确性回归：几十个同签名同级节点，每个都必须
    追加自己的 index 才能互相区分；若计数口径出错，xpath 会塌成同一条。
    """
    n = 60
    parts = ['<?xml version="1.0"?><hierarchy rotation="0">',
             '<node index="0" class="android.widget.ListView" bounds="[0,0][1080,1920]">']
    for i in range(n):
        parts.append(
            f'<node index="{i}" text="row {i}" resource-id="com.app:id/item_row" '
            f'class="android.widget.TextView" package="com.app" content-desc="" '
            f'clickable="true" enabled="true" bounds="[0,{i * 10}][1080,{i * 10 + 40}]"/>')
    parts.append('</node></hierarchy>')
    r = u.build_tree("".join(parts))
    assert r["ok"] is True and r["count"] == n + 1
    kids = r["flat"][1:]  # 第 0 个是 ListView，其余是同级行
    # 全部同签名 → 每个都靠 index 消歧 → xpath 两两不同
    xps = [d["xpath"] for d in kids]
    assert len(set(xps)) == n, "同级同签名节点的 xpath 未正确消歧"
    assert "@index=" in xps[0]
    # 每条 xpath 都带各自的 index 值（i 唯一）
    for i, d in enumerate(kids):
        assert f"@index='{i}'" in d["xpath"]


def test_xpath_candidates_multiple_strategies():
    node = {"class": "android.widget.Button", "resource-id": "com.x:id/btn_12345",
            "text": "提交", "index": "0"}
    cands = u.xpath_candidates(node)
    labels = [c["label"] for c in cands]
    assert labels[0] == "推荐"
    assert "完整 id" in labels and "文字定位" in labels and "class+index" in labels
    assert all(c["value"].startswith("/hierarchy/") for c in cands)
    assert len({c["value"] for c in cands}) == len(cands)   # 无重复


def test_build_tree_nodes_carry_candidates():
    r = u.build_tree(_xml(text_child='text="提交" resource-id="com.x:id/btn_99"'))
    node = r["flat"][1]
    assert isinstance(node.get("xpaths"), list) and node["xpaths"]
    assert node["xpaths"][0]["label"] == "推荐"


# ---------------- dump 双通道 ----------------
def test_dump_hierarchy_tty_first():
    with patch.object(u, "dump_via_tty", return_value=("<hierarchy/>", "")), \
         patch.object(u, "dump_via_file") as file:
        xml, err = u.dump_hierarchy("adb", "S1")
        assert xml == "<hierarchy/>"
        assert err == ""
        file.assert_not_called()


def test_dump_hierarchy_falls_back_to_file():
    with patch.object(u, "dump_via_tty", return_value=(None, "tty bad")), \
         patch.object(u, "dump_via_file", return_value=("<hierarchy/>", "")):
        xml, err = u.dump_hierarchy("adb", "S1")
        assert xml == "<hierarchy/>"
        assert err == ""


def test_dump_hierarchy_both_fail_message():
    with patch.object(u, "dump_via_tty", return_value=(None, "原因甲")), \
         patch.object(u, "dump_via_file", return_value=(None, "原因乙")):
        xml, err = u.dump_hierarchy("adb", "S1")
        assert xml is None
        assert "原因甲" in err and "原因乙" in err


def test_dump_hierarchy_ex_reports_used_channel():
    with patch.object(u, "dump_via_tty", return_value=("<hierarchy/>", "")), \
         patch.object(u, "dump_via_file") as file:
        xml, err, ch = u.dump_hierarchy_ex("adb", "S1")
        assert (xml, err, ch) == ("<hierarchy/>", "", "tty")
        file.assert_not_called()


def test_dump_hierarchy_ex_prefer_file_skips_tty():
    # 记住 file 通道的设备：直接先走 file，不再白等 tty 失败
    with patch.object(u, "dump_via_file", return_value=("<hierarchy/>", "")) as file, \
         patch.object(u, "dump_via_tty") as tty:
        xml, err, ch = u.dump_hierarchy_ex("adb", "S1", "file")
        assert (xml, err, ch) == ("<hierarchy/>", "", "file")
        tty.assert_not_called()
        file.assert_called_once()


def test_dump_hierarchy_ex_falls_back_and_reports_actual_channel():
    # 记住的 tty 失效 → 降级 file，回传实际通道 file 供刷新记忆
    with patch.object(u, "dump_via_tty", return_value=(None, "tty bad")), \
         patch.object(u, "dump_via_file", return_value=("<hierarchy/>", "")):
        xml, err, ch = u.dump_hierarchy_ex("adb", "S1", "tty")
        assert (xml, err, ch) == ("<hierarchy/>", "", "file")


def test_dump_hierarchy_ex_invalid_prefer_defaults_tty():
    with patch.object(u, "dump_via_tty", return_value=("<hierarchy/>", "")) as tty:
        xml, _err, ch = u.dump_hierarchy_ex("adb", "S1", "garbage")
        assert ch == "tty"
        tty.assert_called_once()


def test_dump_via_file_runs_commands_in_order():
    calls = []
    def fake_run(argv, timeout=15):
        calls.append(argv)
        if "dump" in argv:
            return ("UI hierchary dumped to: /sdcard/window_dump.xml", "", 0)
        if "cat" in argv:
            return (_xml(), "", 0)
        return ("", "", 0)  # rm
    with patch.object(u, "_run", side_effect=fake_run):
        xml, err = u.dump_via_file("adb", "S1")
        assert xml.startswith("<?xml")
        assert err == ""
    assert calls[0][-1] == "/sdcard/window_dump.xml"
    assert "cat" in calls[1]
    assert "rm" in calls[2]       # 临时文件清理（rm -f path）


def test_dump_error_hints():
    assert "权限" in u._dump_error_text("", "Permission denied")
    assert "uiautomator" in u._dump_error_text("java.lang.RuntimeException", "")
    assert u._dump_error_text("some random output", "") == ""


def test_dump_error_hints_uiautomator_busy():
    # 设备端 uiautomator 被自动化脚本占用时的几种典型报错都要翻成明确提示
    for raw in ("ERROR: could not get idle state. Unexpected error",
                "already connected to device",
                "uiautomator is already running"):
        tip = u._dump_error_text(raw, "")
        assert "占用" in tip or "忙碌" in tip, (raw, tip)


# ---------------- 界面指纹 / 稳定性 ----------------
def test_hierarchy_fingerprint_stable_and_sensitive():
    fp1 = u.hierarchy_fingerprint(_xml())
    fp2 = u.hierarchy_fingerprint(_xml())
    assert fp1 and len(fp1) == 32
    assert fp1 == fp2                       # 同一界面指纹稳定
    # 指纹为 32 位 MD5 hex、非安全用途：usedforsecurity=False 只声明意图，
    # 不改变取值。固定样例锁定预期值，未来误改成安全哈希会被这里拦下。
    fixed = ('<hierarchy rotation="0"><node class="android.widget.Button" '
             'text="OK" resource-id="com.x:id/btn" bounds="[0,0][100,50]" '
             'clickable="true"/></hierarchy>')
    assert u.hierarchy_fingerprint(fixed) == "0b9d76d59d8a991bec45593e4aaf3370"
    # 文案变化 → 指纹变化
    changed = u.hierarchy_fingerprint(_xml(text_child='text="另一个按钮" '
        'resource-id="com.x:id/btn" clickable="true"'))
    assert changed != fp1
    # 位置变化 → 指纹变化
    moved = u.hierarchy_fingerprint(_xml(bounds="[12,22][112,62]"))
    assert moved != fp1
    # 空 / 坏 XML → 空指纹
    assert u.hierarchy_fingerprint("") == ""
    assert u.hierarchy_fingerprint("<hierarchy><node broken") == ""


def test_ui_dump_stable_when_two_dumps_match(api):
    with patch("backend.controllers.uielements.dump_hierarchy_ex",
               side_effect=[(_xml(), "", "tty"), (_xml(), "", "tty")]), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("IMG", "s.png", "")):
        r = api.ui_dump("S1")
    assert r["ok"] is True
    assert r["stable"] is True
    assert r["channel"] == "tty"
    assert isinstance(r["capture_ms"], int) and r["capture_ms"] >= 0


def test_ui_dump_unstable_when_interface_changed(api):
    # 两次 dump 之间界面文案变了 → 判定不同帧
    with patch("backend.controllers.uielements.dump_hierarchy_ex",
               side_effect=[(_xml(text_child='text="旧" resource-id="" clickable="false"'), "", "tty"),
                            (_xml(text_child='text="新" resource-id="" clickable="false"'), "", "tty")]), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("IMG", "s.png", "")):
        r = api.ui_dump("S1")
    assert r["ok"] is True
    assert r["stable"] is False


def test_ui_dump_stability_defaults_true_when_second_dump_fails(api):
    # 二次 dump 失败不误报为不稳定
    with patch("backend.controllers.uielements.dump_hierarchy_ex",
               side_effect=[(_xml(), "", "tty"), (None, "busy", "")]), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("IMG", "s.png", "")):
        r = api.ui_dump("S1")
    assert r["ok"] is True
    assert r["stable"] is True


def test_ui_dump_skip_stability_check_when_disabled(api):
    # 关闭检测时只 dump 一次（高频自动刷新场景省一次开销）
    with patch("backend.controllers.uielements.dump_hierarchy_ex",
               side_effect=[(_xml(), "", "tty")]) as dump:
        with patch("backend.controllers.uielements._remembered_channel", return_value=""), \
             patch("backend.controllers.uielements._remember_channel"), \
             patch.object(api, "_target_serials", return_value=["S1"]), \
             patch.object(api, "_adb_argv", return_value="adb"), \
             patch.object(api, "_ui_capture_image", return_value=("IMG", "s.png", "")):
            r = api.ui_dump("S1", check_stability=False)
    assert r["ok"] is True
    assert dump.call_count == 1
    assert r["stable"] is True


# ---------------- notes ----------------
def test_notes_payload_stable_ids():
    notes = u.notes_payload()
    ids = [n["id"] for n in notes]
    assert len(ids) >= 6
    assert len(set(ids)) == len(ids)
    for n in notes:
        assert n["topic"] and n["detail"] and n["angle"]
    notes[0]["id"] = "mutated"
    assert u.notes_payload()[0]["id"] != "mutated"   # 返回的是拷贝


# ---------------- dump 通道记忆 ----------------
def test_parse_ui_dump_channels():
    assert prefs_mod.parse_ui_dump_channels('{"S1": "file", "S2": "tty"}') == {
        "S1": "file", "S2": "tty"}
    # 非法值 / 空 serial / 坏 JSON 全部跳过，不抛异常
    assert prefs_mod.parse_ui_dump_channels('{"S1": "bad", "": "tty", "S3": 1}') == {}
    assert prefs_mod.parse_ui_dump_channels("not json") == {}
    assert prefs_mod.parse_ui_dump_channels(None) == {}
    assert prefs_mod.parse_ui_dump_channels({}) == {}


def test_serialize_ui_dump_channels_roundtrip():
    raw = '{"S1": "file"}'
    assert prefs_mod.serialize_ui_dump_channels(raw) == raw
    assert prefs_mod.serialize_ui_dump_channels({}) == ""
    assert prefs_mod.serialize_ui_dump_channels("bad") == ""


def test_sanitize_prefs_cleans_bad_ui_dump_channels():
    clean, warns = prefs_mod.sanitize_prefs({"ui_dump_channels": '{"S1":"file","S2":"bad"}'})
    assert clean["ui_dump_channels"] == '{"S1": "file"}'
    assert warns
    clean2, _ = prefs_mod.sanitize_prefs({"ui_dump_channels": '{"S1": "tty"}'})
    assert clean2["ui_dump_channels"] == '{"S1": "tty"}'  # 已规范写法不重写


def test_remembered_and_remember_channel(tmp_path, monkeypatch):
    # 用临时 config.json 隔离，验证写入后能读回；同值不重复写
    cfg = tmp_path / "config.json"
    monkeypatch.setattr(prefs_mod, "prefs_path", lambda: str(cfg))
    assert ue._remembered_channel("S1") == ""
    ue._remember_channel("S1", "file")
    assert ue._remembered_channel("S1") == "file"
    ue._remember_channel("S1", "file")   # 幂等，不抛错
    assert ue._remembered_channel("S1") == "file"
    ue._remember_channel("S1", "tty")
    assert ue._remembered_channel("S1") == "tty"
    ue._remember_channel("S1", "bad")    # 非法通道忽略
    assert ue._remembered_channel("S1") == "tty"


def test_ui_dump_passes_prefer_and_remembers_actual(api):
    # 记忆里 S1=file → 首次 dump 收到 prefer=file；成功后回写实际通道 tty
    with patch("backend.controllers.uielements.dump_hierarchy_ex",
               side_effect=[(_xml(), "", "tty"), (_xml(), "", "tty")]) as d, \
         patch("backend.controllers.uielements._remembered_channel", return_value="file"), \
         patch("backend.controllers.uielements._remember_channel") as remember, \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("IMG", "s.png", "")):
        r = api.ui_dump("S1")
    assert r["ok"] is True
    assert d.call_args_list[0][0][2] == "file"        # prefer 用记忆值
    remember.assert_called_once_with("S1", "tty")     # 刷新为实际通道


# ---------------- API 编排 ----------------
@pytest.fixture
def api():
    return WebApi(auto_update=False)


def test_ui_notes_api(api):
    r = api.ui_notes()
    assert r["ok"] is True
    assert len(r["notes"]) >= 6


def test_ui_dump_no_device(api):
    r = api.ui_dump("")
    assert r["ok"] is False and r["reason"] == "no_device"


def test_ui_dump_success_with_image(api):
    with patch("backend.controllers.uielements.dump_hierarchy_ex", return_value=(_xml(), "", "tty")), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("QUJD", "shot.png", "")):
        r = api.ui_dump("S1")
    assert r["ok"] is True
    assert r["serial"] == "S1"
    assert r["count"] == 2
    assert r["image"] == "QUJD"
    assert r["image_name"] == "shot.png"
    assert r["partial"] is False
    assert r["flat"][1]["text"] == "按钮"


def test_ui_dump_dump_failure(api):
    with patch("backend.controllers.uielements.dump_hierarchy_ex", return_value=(None, "权限不足", "")), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"):
        r = api.ui_dump("S1")
    assert r["ok"] is False and r["reason"] == "dump_failed"
    assert "权限不足" in r["error"]


def test_ui_dump_parse_failure_returns_error_not_empty_tree(api):
    """dump 到了内容但 build_tree 解析失败（畸形 XML）时必须返回失败。

    早前 ui_dump 不检查 build_tree 的 ok：畸形 hierarchy 被当成「采集成功」
    却给出空树，前端显示「树为空」，用户以为是界面本身没元素，而非 dump 坏了。
    """
    # 畸形 XML：有 </hierarchy> 能过 extract_xml，但节点标签不闭合 -> 解析失败
    broken = ('<?xml version="1.0"?><hierarchy rotation="0">'
              '<node class="android.widget.Button"')
    with patch("backend.controllers.uielements.dump_hierarchy_ex", return_value=(broken, "", "tty")), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"):
        r = api.ui_dump("S1")
    assert r["ok"] is False
    assert r.get("reason") == "parse_failed"
    assert r.get("error")


def test_ui_dump_has_capture_timestamp_and_seq(api):
    with patch("backend.controllers.uielements.dump_hierarchy_ex", return_value=(_xml(), "", "tty")), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("IMG", "s.png", "")):
        r1 = api.ui_dump("S1")
        r2 = api.ui_dump("S1")
    assert isinstance(r1["captured_at"], float) and r1["captured_at"] > 0
    assert isinstance(r1["capture_seq"], int)
    assert r2["capture_seq"] > r1["capture_seq"]   # 单调递增


def test_ui_dump_partial_when_image_fails(api):
    with patch("backend.controllers.uielements.dump_hierarchy_ex", return_value=(_xml(), "", "tty")), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("", "", "截图失败")):
        r = api.ui_dump("S1")
    assert r["ok"] is True           # 树成功，仍可用
    assert r["partial"] is True
    assert r["image"] == ""
    assert r["image_error"] == "截图失败"


def test_ui_dump_targets_first_when_serial_empty(api):
    with patch("backend.controllers.uielements.dump_hierarchy_ex", return_value=(_xml(), "", "tty")), \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S9"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("", "", "no image")):
        r = api.ui_dump("")
    assert r["ok"] is True and r["serial"] == "S9"


def test_is_uiautomator_busy_only_matches_transient_errors():
    """只有暂时性忙碌/占用错误才值得重试，其余错误必须快速失败。"""
    assert u.is_uiautomator_busy("could not get idle state") is True
    assert u.is_uiautomator_busy("already connected") is True
    assert u.is_uiautomator_busy("uiautomator is already running") is True
    # 经过 _dump_error_text 翻译后的中文提示同样要认得
    assert u.is_uiautomator_busy(
        "设备端 uiautomator 忙碌（可能被自动化脚本占用）：xxx") is True
    assert u.is_uiautomator_busy("permission denied") is False
    assert u.is_uiautomator_busy("设备拒绝访问（权限不足）") is False
    assert u.is_uiautomator_busy("") is False
    assert u.is_uiautomator_busy(None) is False


def test_ui_dump_retries_once_when_uiautomator_busy(api):
    """monkey 刚结束使 uiautomator 暂时忙碌：等一下重试应恢复，不白失败。"""
    with patch("backend.controllers.uielements.dump_hierarchy_ex",
               side_effect=[(None, "could not get idle state", ""),
                            (_xml(), "", "tty")]) as dump, \
         patch("backend.controllers.uielements._sleep_before_retry") as sleep_mock, \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"), \
         patch.object(api, "_ui_capture_image", return_value=("IMG", "s.png", "")):
        r = api.ui_dump("S1", check_stability=False)
    assert r["ok"] is True
    assert r["channel"] == "tty"
    assert dump.call_count == 2
    sleep_mock.assert_called_once_with()


def test_ui_dump_no_retry_for_hard_error(api):
    """权限不足等非暂时性错误不重试，避免把明确失败拖成两次无谓等待。"""
    with patch("backend.controllers.uielements.dump_hierarchy_ex",
               side_effect=[(None, "permission denied", "")]) as dump, \
         patch("backend.controllers.uielements._sleep_before_retry") as sleep_mock, \
         patch("backend.controllers.uielements._remembered_channel", return_value=""), \
         patch("backend.controllers.uielements._remember_channel"), \
         patch.object(api, "_target_serials", return_value=["S1"]), \
         patch.object(api, "_adb_argv", return_value="adb"):
        r = api.ui_dump("S1", check_stability=False)
    assert r["ok"] is False
    assert r["reason"] == "dump_failed"
    assert dump.call_count == 1
    sleep_mock.assert_not_called()
