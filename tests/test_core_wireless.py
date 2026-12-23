# -*- coding: utf-8 -*-
"""core.wireless —— 无线调试纯逻辑（地址校验 / IP 提取 / 输出解析）。"""
import pytest

from core import wireless as w


# ---------------------------------------------------------------- 地址规范化
def test_security_regexes_reject_trailing_newline():
    r"""安全白名单正则必须用 \Z 而非 $：$ 在末尾换行前也匹配，会让
    尾部带换行的输入蒙混过关（与 adb_inject._SAFE_SERIAL_RE 同款约定）。"""
    assert w._MDNS_NAME_RE.match("adb-XXXX._adb-tls-connect._tcp")
    assert not w._MDNS_NAME_RE.match("adb-XXXX._adb-tls-connect._tcp\n")
    assert w._IPV6_CHARS_RE.match("fe80::1")
    assert not w._IPV6_CHARS_RE.match("fe80::1\n")
    assert w._HOST_RE.match("android-abc.local")
    assert not w._HOST_RE.match("android-abc.local\n")


def test_normalize_accepts_plain_ip_and_adds_default_port():
    assert w.normalize_endpoint("192.168.1.23") == ("192.168.1.23:5555", "")


def test_normalize_keeps_explicit_port():
    assert w.normalize_endpoint("10.0.0.8:6666") == ("10.0.0.8:6666", "")


def test_normalize_strips_whitespace_and_scheme():
    assert w.normalize_endpoint("  tcp://192.168.1.23:5555/  ") == (
        "192.168.1.23:5555", "")


def test_normalize_accepts_pasted_env_connect_command():
    """整条 `adb connect x:5555` 粘进来是最常见的误操作，必须能认。"""
    assert w.normalize_endpoint("adb connect 192.168.1.23:5555") == (
        "192.168.1.23:5555", "")
    assert w.normalize_endpoint("adb.exe connect 192.168.1.23") == (
        "192.168.1.23:5555", "")


def test_normalize_accepts_ipv6_bracket_form():
    assert w.normalize_endpoint("[fe80::1]:5555") == ("[fe80::1]:5555", "")
    assert w.normalize_endpoint("[fe80::1]") == ("[fe80::1]:5555", "")


def test_normalize_accepts_hostname():
    assert w.normalize_endpoint("android-abc.local") == (
        "android-abc.local:5555", "")


@pytest.mark.parametrize("bad, hint", [
    ("", "请输入"),
    ("   ", "请输入"),
    ("192.168.1.23:0", "端口号"),
    ("192.168.1.23:70000", "端口号"),
    ("192.168.1.23:abc", "端口号"),
    ("192.168.1.23:5555:1", "IPv6"),
    ("192.168.1.23; reboot", "非法字符"),
    ("my phone", "非法字符"),
    ("1.2.3.4/24", None),          # 带掩码：截掉 /24 后仍合法
])
def test_normalize_rejects_or_recovers(bad, hint):
    addr, err = w.normalize_endpoint(bad)
    if hint is None:
        assert err == "" and addr == "1.2.3.4:5555"
    else:
        assert addr == ""
        assert hint in err


def test_split_endpoint():
    assert w.split_endpoint("1.2.3.4:6666") == ("1.2.3.4", 6666)
    assert w.split_endpoint("1.2.3.4") == ("1.2.3.4", w.DEFAULT_PORT)
    assert w.split_endpoint("[fe80::1]:5555") == ("fe80::1", 5555)


# ---------------------------------------------------------------- 序列号判定
def test_is_wireless_serial():
    assert w.is_wireless_serial("192.168.1.23:5555") is True
    assert w.is_wireless_serial(
        "adb-26151FDF60083B-9tP4nl._adb-tls-connect._tcp") is True
    assert w.is_wireless_serial("QKX7N18A25001234") is False
    assert w.is_wireless_serial("") is False


# ---------------------------------------------------------------- 设备 IP
_ROUTE_DEFAULT = (
    "default via 192.168.1.1 dev wlan0 proto dhcp src 192.168.1.23 metric 600\n"
    "192.168.1.0/24 dev wlan0 proto kernel scope link src 192.168.1.23\n"
)


def test_parse_device_ip_prefers_default_route_src():
    raw = _ROUTE_DEFAULT + "@@ADDR\n2: wlan0: <BROADCAST>\n" \
        "    inet 192.168.1.23/24 brd 192.168.1.255 scope global wlan0\n"
    assert w.parse_device_ip(raw) == ("192.168.1.23", "wlan0")


def test_parse_device_ip_without_route_uses_addr_section():
    raw = ("@@ADDR\n2: wlan0: <BROADCAST,MULTICAST,UP>\n"
           "    inet 172.20.10.5/28 brd 172.20.10.15 scope global wlan0\n")
    assert w.parse_device_ip(raw) == ("172.20.10.5", "wlan0")


def test_parse_device_ip_skips_loopback():
    raw = ("@@ADDR\n1: lo: <LOOPBACK,UP>\n"
           "    inet 127.0.0.1/8 scope host lo\n"
           "3: eth0: <UP>\n"
           "    inet 10.1.2.3/24 brd 10.1.2.255 scope global eth0\n")
    assert w.parse_device_ip(raw) == ("10.1.2.3", "eth0")


def test_parse_device_ip_prefers_wlan_over_eth():
    """车机常见双网卡：调试网在 wlan0、车载以太网在 eth0，优先 wlan。"""
    raw = ("10.0.0.2 dev eth0 scope link src 10.0.0.9\n"
           "192.168.1.0/24 dev wlan0 scope link src 192.168.1.23\n")
    assert w.parse_device_ip(raw) == ("192.168.1.23", "wlan0")


def test_parse_device_ip_empty_output():
    assert w.parse_device_ip("") == ("", "")
    assert w.parse_device_ip("%%no such tool") == ("", "")


def test_device_ip_ignores_ipv6_only_output():
    raw = "@@ADDR\n2: wlan0: <UP>\n    inet6 fe80::1/64 scope link wlan0\n"
    assert w.parse_device_ip(raw) == ("", "")


# ---------------------------------------------------------------- 输出解析
def test_parse_connect_success():
    res = w.parse_connect_output("connected to 192.168.1.23:5555")
    assert res["ok"] is True and res["address"] == "192.168.1.23:5555"


def test_parse_connect_already_connected_is_success():
    res = w.parse_connect_output("already connected to 192.168.1.23:5555")
    assert res["ok"] is True
    assert "already" not in res["message"]


def test_parse_connect_refused_explains_next_step():
    res = w.parse_connect_output(
        "failed to connect to '192.168.1.23:5555': Connection refused")
    assert res["ok"] is False
    assert "无线调试" in res["message"]


def test_parse_device_ips_lists_all_candidates():
    raw = ("default via 192.168.71.1 dev wlan0 proto dhcp src 192.168.71.1\n"
           "192.168.0.0/24 dev eth0 proto kernel scope link src 192.168.0.3\n"
           "@@ADDR\n2: wlan0: <UP>\n"
           "    inet 192.168.71.1/24 brd 192.168.71.255 scope global wlan0\n"
           "3: eth0: <UP>\n"
           "    inet 192.168.0.3/24 brd 192.168.0.255 scope global eth0\n")
    assert w.parse_device_ips(raw) == [
        ("192.168.71.1", "wlan0"), ("192.168.0.3", "eth0")]


def test_explain_connect_failure_windows_10060_is_network_guidance():
    msg = w.explain_connect_failure(
        "cannot connect to 192.168.71.1:5555: 由于连接方在一段时间后没有"
        "正确答复或连接的主机没有反应，连接尝试失败。 (10060)")
    assert "不可达" in msg and "同一" in msg


def test_parse_connect_empty_output_is_failure():
    res = w.parse_connect_output("")
    assert res["ok"] is False and "没有" in res["message"]


def test_parse_tcpip_success_uses_stderr_text():
    """`adb tcpip` 的成功信息走 stderr，调用方把两路合并后传进来。"""
    res = w.parse_tcpip_output("restarting in TCP mode port: 5555\n")
    assert res == {"ok": True, "port": 5555,
                   "message": "已切换为无线模式（端口 5555）"}


def test_parse_tcpip_no_device():
    res = w.parse_tcpip_output("error: no devices/emulators found")
    assert res["ok"] is False
    assert "USB" in res["message"]


# ---------------------------------------------------------------- 最近连接
def test_add_recent_puts_newest_first_and_dedupes():
    out = w.add_recent(["1.1.1.1:5555", "2.2.2.2:5555"], "2.2.2.2:5555")
    assert out == ["2.2.2.2:5555", "1.1.1.1:5555"]


def test_add_recent_caps_length():
    items = ["%d.%d.%d.%d:5555" % (i, i, i, i) for i in range(1, 8)]
    out = w.add_recent(items, "9.9.9.9:5555")
    assert len(out) == w.MAX_RECENT
    assert out[0] == "9.9.9.9:5555"


def test_add_recent_ignores_empty():
    assert w.add_recent(["1.1.1.1:5555"], "  ") == ["1.1.1.1:5555"]


def test_recent_pref_roundtrip():
    raw = "1.1.1.1:5555, 2.2.2.2:6666"
    assert w.recent_from_pref(raw) == ["1.1.1.1:5555", "2.2.2.2:6666"]
    assert w.recent_to_pref(["1.1.1.1:5555", "2.2.2.2:6666"]) == \
        "1.1.1.1:5555,2.2.2.2:6666"
    assert w.recent_from_pref("") == []


@pytest.mark.parametrize("bad", [
    "999.1.1.1",          # 每段必须在 0~255
    "1.2.3",             # 只有三段
    "192.168.1.23.",     # 多一个点
    "1.2.3.4.5",
])
def test_normalize_reports_bad_ip_as_ip_not_hostname(bad):
    """像 IP 但写错的输入，报「IP 不合法」而不是含糊的「连接超时」。

    回归：`999.1.1.1` 完全符合主机名白名单（字母数字+点），旧实现会把它
    当合法主机名放行，一路走到 `adb connect` 才失败，界面显示「无法解析 /
    连接超时」——用户会去查网络、查防火墙，而真正的原因只是地址打错了。
    """
    addr, err = w.normalize_endpoint(bad)
    assert addr == ""
    assert "IP 地址不合法" in err
    assert "0~255" in err, "要说清正确写法，不能只说「不合法」"


def test_normalize_still_accepts_numeric_hostname_free_of_dots():
    """纯数字的主机名（热点偶尔这样发）不该被 IP 校验拦下。"""
    assert w.normalize_endpoint("12345") == ("12345:5555", "")


# ---------------------------------------------------------------------------
# 入参防御：wifi_connect 的 address 来自 JSON，什么类型都可能
# ---------------------------------------------------------------------------
def test_normalize_endpoint_non_string_inputs_do_not_raise():
    """校验函数不该以异常收场：收到数字 / 布尔 / 列表都要给中文错误。

    回归：早期实现直接 text.strip()，前端把 `192.168.1.23` 当数值序列化时
    界面只看到「调用后端失败：'int' object has no attribute 'strip'」。
    """
    for bad in (192, 192.168, True, False, [], {}, 1.5):
        addr, err = w.normalize_endpoint(bad)
        assert addr == ""
        assert err, "非字符串输入必须给出可读原因，而不是抛异常"


def test_normalize_endpoint_string_forms_still_work():
    """类型防御不能误伤正常的字符串写法。"""
    assert w.normalize_endpoint("172.16.0.9") == ("172.16.0.9:5555", "")
    assert w.normalize_endpoint("  172.16.0.9:6000  ") == ("172.16.0.9:6000", "")


# ---------------------------------------------------------------------------
# Android 11+ 无线调试：mDNS 服务名
# ---------------------------------------------------------------------------
def test_normalize_accepts_mdns_service_name():
    """mDNS 服务名必须原样放行，且不追加端口。

    回归：它含下划线，过不了普通主机名白名单，用户把设备上显示的那串名字粘进来，
    收到的却是「只允许字母、数字、点、横线」—— 而他并没有写错。
    """
    name = "adb-26151FDF60083B-9tP4nl._adb-tls-connect._tcp"
    assert w.normalize_endpoint(name) == (name, "")
    assert w.normalize_endpoint("  " + name + "  ") == (name, "")


def test_normalize_rejects_mdns_lookalike_with_bad_chars():
    """带 mDNS 标记但含非法字符的输入仍要拦住（不给 shell 元字符开口子）。"""
    addr, err = w.normalize_endpoint("adb-x._adb-tls-connect._tcp; reboot")
    assert addr == ""
    assert "mDNS" in err


def test_has_explicit_port():
    assert w.has_explicit_port("192.168.1.5:5555") is True
    assert w.has_explicit_port("[fe80::1]:5555") is True
    assert w.has_explicit_port("192.168.1.5") is False
    assert w.has_explicit_port("adb-x._adb-tls-connect._tcp") is False
    assert w.has_explicit_port("") is False


def test_parse_connect_output_keeps_mdns_case():
    """mDNS 服务名里的**大写字母**必须原样保留。

    Android 11+ 无线调试给的序列号形如
    `adb-26151FDF60083B-9tP4nl._adb-tls-connect._tcp`。早期解析先把整段输出
    lower() 再截地址，交回去的是全小写版本 —— 拿它去 `adb -s` 选设备时与
    `adb devices` 里的名字对不上，表现是「连接成功，但设备列表里没有这台」。
    """
    name = "adb-26151FDF60083B-9tP4nl._adb-tls-connect._tcp"
    res = w.parse_connect_output("connected to %s\n" % name)
    assert res["ok"] is True
    assert res["address"] == name, res

    res = w.parse_connect_output("already connected to %s\n" % name)
    assert res["ok"] is True
    assert res["address"] == name, res


def test_normalize_endpoint_oversized_port_does_not_crash():
    """超长端口串（手滑粘贴 / 自动化输入）不能抛 int_max_str_digits ValueError。

    旧实现直接 int(text)：Python 3.11+ 对 >4300 位十进制串抛 ValueError，
    被桥接层兜成「参数格式不正确」，用户看不到「端口号必须是 1~65535」这句
    真正有用的提示；split_endpoint 则直接崩。先限长 5 位（最大 65535）即可。
    """
    long_port = "9" * 5000
    addr, err = w.normalize_endpoint("192.168.1.5:" + long_port)
    assert addr == ""
    assert "端口" in err
    host, port = w.split_endpoint("192.168.1.5:" + long_port)
    assert host == "192.168.1.5" and port == w.DEFAULT_PORT


def test_normalize_endpoint_ipv6_oversized_port_does_not_crash():
    long_port = "9" * 5000
    addr, err = w.normalize_endpoint("[fe80::1]:" + long_port)
    assert addr == ""
    assert "端口" in err


def test_is_wireless_serial_non_string_returns_false():
    """非字符串（桥接直调 / 畸形数据）返回 False，而不是抛 TypeError。"""
    assert w.is_wireless_serial(None) is False
    assert w.is_wireless_serial(123) is False
    assert w.is_wireless_serial(["1.2.3.4:5555"]) is False
    assert w.is_wireless_serial({}) is False
    assert w.is_wireless_serial("192.168.1.5:5555") is True
