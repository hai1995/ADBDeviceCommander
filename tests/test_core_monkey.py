# -*- coding: utf-8 -*-
"""core.monkey 纯逻辑门禁：参数白名单 + 命令构造。"""
import pytest

from core import monkey


def test_valid_package_whitelist():
    assert monkey.valid_package("com.foo.bar")
    assert monkey.valid_package("a")
    assert monkey.valid_package("com.foo_1.bar2")
    for bad in ("", None, "com foo", "com.foo;rm -rf /", "$(id)",
                "a`id`", "a|b", "a&&b", "a\nb", "-p",
                # 尾部换行：$ 会在末尾换行前匹配从而误放行，必须用 \Z 拒绝。
                "com.foo\n", "com.foo\r\n"):
        assert not monkey.valid_package(bad), bad


def test_build_multi_packages_keeps_order():
    params, err = monkey.normalize(
        packages=["com.foo.bar", "com.baz.app"], event_count=500)
    assert err is None
    cmd = monkey.build(params)
    assert cmd.startswith("monkey -p com.foo.bar -p com.baz.app ")
    assert cmd.endswith(" 500")


def test_build_system_wide_has_no_package_flag():
    params, err = monkey.normalize(packages=[], event_count=1000)
    assert err is None
    assert monkey.build(params) == "monkey 1000"


def test_build_all_options():
    params, err = monkey.normalize(
        packages=["com.foo"], event_count=2000, throttle=100, seed=42,
        verbose=2, pct={"touch": 40, "motion": 20},
        ignore_crashes=True, ignore_timeouts=True,
        ignore_security=True, monitor_native_crashes=True,
        kill_process_after_error=True)
    assert err is None
    cmd = monkey.build(params)
    assert "-p com.foo" in cmd
    assert "-s 42" in cmd
    assert "--throttle 100" in cmd
    assert "--pct-touch 40" in cmd
    assert "--pct-motion 20" in cmd
    for flag in ("--ignore-crashes", "--ignore-timeouts",
                 "--ignore-security-exceptions", "--monitor-native-crashes",
                 "--kill-process-after-error"):
        assert flag in cmd
    assert " -v -v " in cmd
    assert cmd.endswith(" 2000")


def test_invalid_packages_never_reach_command():
    for bad in ("com.foo bar", "com.foo;id", "$(id)", "a`id`", "a|sh"):
        params, err = monkey.normalize(packages=[bad], event_count=10)
        assert params is None and err, bad
        assert "包名不合法" in err


def test_duplicate_packages_are_deduped():
    params, err = monkey.normalize(
        packages=["com.foo", "com.foo", "com.bar"], event_count=10)
    assert err is None
    assert params["packages"] == ["com.foo", "com.bar"]
    assert monkey.build(params).count("-p com.foo") == 1


def test_too_many_packages_rejected():
    params, err = monkey.normalize(
        packages=["com.p%d" % i for i in range(monkey.MAX_PACKAGES + 1)],
        event_count=10)
    assert params is None and "最多" in err


@pytest.mark.parametrize("events", [None, "", "0", "-1", "abc", "1000001", "1.5", True])
def test_invalid_event_count_rejected(events):
    params, err = monkey.normalize(packages=[], event_count=events)
    assert params is None and "事件数" in err


@pytest.mark.parametrize("delay", ["-1", "60001", "abc"])
def test_invalid_throttle_rejected(delay):
    params, err = monkey.normalize(packages=[], event_count=10, throttle=delay)
    assert params is None and "事件间隔" in err


def test_optional_defaults():
    params, err = monkey.normalize(packages=[], event_count=10)
    assert err is None
    assert params["throttle"] == 0
    assert params["seed"] is None
    assert params["verbose"] == 0
    assert params["pct"] == {}


@pytest.mark.parametrize("bad", ["-1", "101", "abc"])
def test_invalid_pct_rejected(bad):
    params, err = monkey.normalize(
        packages=[], event_count=10, pct={"touch": bad})
    assert params is None and "touch" in err


def test_pct_sum_over_100_rejected():
    params, err = monkey.normalize(
        packages=[], event_count=10, pct={"touch": 60, "motion": 50})
    assert params is None and "100" in err


def test_unknown_pct_key_ignored():
    params, err = monkey.normalize(
        packages=[], event_count=10, pct={"bogus": 999})
    assert err is None
    assert "bogus" not in monkey.build(params)


def test_stop_script_is_hardcoded_and_safe():
    assert "killall monkey" in monkey.STOP_SCRIPT
    assert "pkill monkey" in monkey.STOP_SCRIPT
    # 停止脚本不接收任何外部输入，纯硬编码。
    assert "{" not in monkey.STOP_SCRIPT and "%" not in monkey.STOP_SCRIPT


def test_describe():
    p1, _ = monkey.normalize(packages=["com.foo"], event_count=10)
    p2, _ = monkey.normalize(packages=[], event_count=20)
    assert "com.foo" in monkey.describe(p1)
    assert "全系统" in monkey.describe(p2)


def test_duration_normalized_and_not_in_command():
    p, err = monkey.normalize(packages=[], event_count=10, duration=60)
    assert err is None and p["duration"] == 60
    cmd = monkey.build(p)
    # duration 是客户端看门狗时长，绝不能拼进设备端 monkey 命令。
    # event_count=10、无其它参数时命令精确为 "monkey 10"。
    assert cmd == "monkey 10"


def test_duration_default_zero():
    p, err = monkey.normalize(packages=[], event_count=10)
    assert err is None and p["duration"] == 0


def test_duration_rejects_out_of_range():
    p, err = monkey.normalize(packages=[], event_count=10, duration=-1)
    assert p is None and "定时" in err
    p, err = monkey.normalize(packages=[], event_count=10,
                              duration=monkey.MAX_DURATION_S + 1)
    assert p is None and "定时" in err
    p, err = monkey.normalize(packages=[], event_count=10, duration="abc")
    assert p is None and "定时" in err


def test_normalize_rejects_non_mapping_pct():
    """手改 config.json / 桥接直调把 pct 写成文本时返回可读错误，不抛 AttributeError。"""
    for bad in ("touch=10", 10, ["touch"]):
        p, err = monkey.normalize(packages=[], event_count=100, pct=bad)
        assert p is None and "百分比" in err, (bad, p, err)


def test_normalize_accepts_single_package_string():
    """单个包名以字符串传入时按单元素列表处理，不拆成字符后误报。"""
    p, err = monkey.normalize(packages="com.foo.bar", event_count=10)
    assert err is None and p["packages"] == ["com.foo.bar"], (p, err)
    assert monkey.build(p) == "monkey -p com.foo.bar 10"
