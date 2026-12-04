"""验证 core.commands.load_commands / normalize_commands 对小伙伴不同格式的兼容性，
以及内置默认命令的合并（用户自定义优先）。

（原 legacy_main_tk 版测试已迁移到 core 包：加载逻辑现位于 core.commands。）
"""
import json
import os

import core.commands as cmds_mod
from core.commands import load_commands, normalize_commands, merge_builtins
from core.builtin_commands import BUILTIN_COMMANDS


def _load_via_file(raw):
    """把 raw 写到临时目录的 quick_commands.json，走真实 load_commands（扫描目录）。"""
    import tempfile
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "quick_commands.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False)
    orig = cmds_mod.command_scan_dir
    cmds_mod.command_scan_dir = lambda: tmp
    try:
        return load_commands()
    finally:
        cmds_mod.command_scan_dir = orig


def test_current_format_still_works():
    """用户自己的格式：list + commands 数组，保持原样（内置默认会一并并入）。"""
    raw = [{
        "id": "a", "name": "查看时间", "labels": ["通用"],
        "commands": [{"delay": 100, "command": "adb shell date"}],
    }]
    cmds, warns = _load_via_file(raw)
    by_name = {c["name"]: c for c in cmds}
    assert "查看时间" in by_name
    assert by_name["查看时间"]["labels"] == ["通用"]
    assert by_name["查看时间"]["commands"][0]["command"] == "adb shell date"
    assert by_name["查看时间"]["commands"][0]["delay"] == 100
    assert warns == []


def test_commands_as_string_old_electerm():
    """旧版 electerm 把 commands 写成字符串，应被包装成单条命令。"""
    raw = [{"name": "投屏", "labels": ["通用"], "commands": "scrcpy"}]
    cmds, warns = _load_via_file(raw)
    by_name = {c["name"]: c for c in cmds}
    assert by_name["投屏"]["commands"] == [{"command": "scrcpy", "delay": 0}]
    assert warns == []


def test_cmd_field_instead_of_command():
    """命令字段叫 cmd 而非 command，应被正确识别。"""
    raw = [{"name": "c", "labels": ["x"], "commands": [{"cmd": "adb devices"}]}]
    cmds, warns = _load_via_file(raw)
    assert cmds[0]["commands"][0]["command"] == "adb devices"
    assert warns == []


def test_tags_instead_of_labels():
    """分组字段叫 tags 而非 labels，应被当作分组。"""
    raw = [{"name": "c", "tags": ["设备"], "commands": [{"command": "ls"}]}]
    cmds, warns = _load_via_file(raw)
    assert cmds[0]["labels"] == ["设备"]
    assert warns == []


def test_top_level_is_object():
    """顶层是对象（dict）而非数组，应取 values（内置默认会一并并入）。"""
    raw = {
        "id1": {"name": "c1", "labels": ["通用"], "commands": [{"command": "ls"}]},
        "id2": {"name": "c2", "labels": ["通用"], "commands": [{"command": "pwd"}]},
    }
    cmds, warns = _load_via_file(raw)
    by_name = {c["name"]: c for c in cmds}
    assert "c1" in by_name and "c2" in by_name
    assert warns == []


def test_mixed_string_and_dict_in_commands():
    """commands 数组里混了纯字符串，应都能解析。"""
    raw = [{
        "name": "c", "labels": ["x"],
        "commands": ["adb shell date", {"command": "ls", "delay": 50}],
    }]
    cmds, warns = _load_via_file(raw)
    by_name = {c["name"]: c for c in cmds}
    assert len(by_name["c"]["commands"]) == 2
    assert by_name["c"]["commands"][0] == {"command": "adb shell date", "delay": 0}
    assert by_name["c"]["commands"][1] == {"command": "ls", "delay": 50}
    assert warns == []


def test_no_name_falls_back_to_id():
    raw = [{"id": "xyz", "commands": [{"command": "ls"}]}]
    cmds, warns = _load_via_file(raw)
    assert cmds[0]["name"] == "xyz"
    assert cmds[0]["labels"] == ["其他"]   # 无标签归到「其他」
    assert warns == []


def test_unparseable_entry_is_skipped_with_warning():
    """整条命令解析不出任何可执行命令，应跳过并告警，但不影响其它。"""
    raw = [
        {"name": "坏命令", "labels": ["x"], "commands": []},   # 空命令
        {"name": "好命令", "labels": ["x"], "commands": [{"command": "ls"}]},
    ]
    cmds, warns = _load_via_file(raw)
    by_name = {c["name"]: c for c in cmds}
    assert "好命令" in by_name          # 好命令保留（内置默认另算，不在此断言）
    assert any("坏命令" in w for w in warns)


def test_empty_file_falls_back_to_builtins():
    """完全解析不出命令时，回退到内置默认命令（程序自带通用集）。"""
    cmds, warns = _load_via_file([])
    assert len(cmds) >= len(BUILTIN_COMMANDS)
    ids = {c["id"] for c in cmds}
    assert all(b["id"] in ids for b in BUILTIN_COMMANDS)
    assert any("回退" in w for w in warns)


def test_builtins_supplement_when_user_has_no_equivalent():
    """用户 quick_commands.json 为空时，内置默认命令全部补齐。"""
    cmds, _ = _load_via_file([])
    ids = {c["id"] for c in cmds}
    assert ids == {b["id"] for b in BUILTIN_COMMANDS}


def test_user_same_name_suppresses_builtin():
    """用户已有一条同名（去掉 [标签] 前缀）命令时，内置被压制，避免重复。"""
    raw = [{"id": "u1", "name": "[通用] 设备序列号", "labels": ["通用"],
            "commands": [{"command": "adb get-serialno --custom"}]}]
    cmds, _ = _load_via_file(raw)
    by_id = {c["id"]: c for c in cmds}
    assert "u1" in by_id                       # 用户的保留
    assert by_id["u1"]["commands"][0]["command"] == "adb get-serialno --custom"
    assert "bi.serial" not in by_id            # 同名内置被压制


def test_user_same_id_overrides_builtin():
    """用户用与内置相同的 id 定义命令时，用户的精确覆盖内置。"""
    raw = [{"id": "bi.serial", "name": "[内置] 设备序列号", "labels": ["通用"],
            "commands": [{"command": "adb get-serialno --override"}]}]
    cmds, _ = _load_via_file(raw)
    by_id = {c["id"]: c for c in cmds}
    assert by_id["bi.serial"]["commands"][0]["command"] == "adb get-serialno --override"


def test_whitespace_only_difference_suppresses_builtin():
    """用户命令与内置仅空格差异（如「获取当前 Activity」vs「获取当前Activity」）
    应视为同名而被压制，避免重复出现。"""
    raw = [{"id": "u1", "name": "[通用] 获取当前 Activity", "labels": ["通用"],
            "commands": [{"command": "adb shell dumpsys window"}]}]
    cmds, _ = _load_via_file(raw)
    by_id = {c["id"]: c for c in cmds}
    assert "u1" in by_id
    assert "bi.current-activity" not in by_id


def test_builtin_flag_present():
    """并入的内置命令带 builtin=True 标记，便于前端区分/禁止误删。"""
    cmds, _ = _load_via_file([])
    builtins = [c for c in cmds if c.get("builtin")]
    assert len(builtins) == len(BUILTIN_COMMANDS)
    assert all(c["builtin"] is True for c in builtins)


def test_merge_builtins_pure_function():
    """merge_builtins 不修改入参。"""
    user = [{"id": "x", "name": "[通用] 截图", "labels": ["通用"],
             "commands": [{"command": "x"}]}]
    snapshot = [dict(c) for c in user]
    merge_builtins(user)
    assert user == snapshot


# ---------------------------------------------------------------------------
# 内置命令独立为「内置」标签：与用户的「通用」等分组解耦，前端把它钉在
# 标签条/分组列表最底，避免 20 条程序默认命令冲掉用户自己的命令。
# ---------------------------------------------------------------------------
def test_builtins_all_carry_builtin_label():
    """每条内置命令的 labels 都必须恰为 ["内置"]（不再混进用户的「通用」）。"""
    for b in BUILTIN_COMMANDS:
        assert b["labels"] == ["内置"], (b["id"], b["labels"])
    assert BUILTIN_COMMANDS, "内置命令集不应为空"


def test_builtins_not_polluting_user_tag_generic():
    """load_commands 并入内置后，「通用」标签下不得出现内置命令。"""
    raw = [{"id": "u", "name": "我的命令", "labels": ["通用"],
            "commands": [{"command": "adb devices"}]}]
    cmds, _ = _load_via_file(raw)
    generic = [c for c in cmds if "通用" in (c.get("labels") or [])]
    assert generic, "用户命令应仍在通用标签下"
    assert all(not c.get("builtin") for c in generic), \
        "内置命令混进了「通用」：%r" % [c["id"] for c in generic if c.get("builtin")]
    builtins = [c for c in cmds if c.get("builtin")]
    assert builtins and all(c["labels"] == ["内置"] for c in builtins)


# ---------------------------------------------------------------------------
# clickCount：使用频次必须透传到前端（「常用命令靠前」排序的数据源）
# ---------------------------------------------------------------------------
def test_click_count_preserved_through_normalize():
    raw = [
        {"id": "a", "name": "常用", "labels": ["x"], "clickCount": 12,
         "commands": [{"command": "ls"}]},
        {"id": "b", "name": "冷门", "labels": ["x"], "clickCount": 1,
         "commands": [{"command": "pwd"}]},
    ]
    cmds, warns = _load_via_file(raw)
    assert warns == []
    by_id = {c["id"]: c for c in cmds}
    assert by_id["a"]["clickCount"] == 12
    assert by_id["b"]["clickCount"] == 1


def test_save_click_deltas_updates_json_in_place():
    """回写只累加 clickCount，其余字段（含用户手改的自定义键）原样保留。"""
    raw = [{"id": "a", "name": "x", "labels": ["g"], "comment": "keep-me",
            "clickCount": 3, "commands": [{"command": "ls"}]}]
    tmp = os.path.join(__import__("tempfile").mkdtemp(), "quick_commands.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False)
    orig = cmds_mod.command_scan_dir
    cmds_mod.command_scan_dir = lambda: os.path.dirname(tmp)
    try:
        cmds_mod.save_click_deltas({"a": 2, "missing": 9})
    finally:
        cmds_mod.command_scan_dir = orig
    with open(tmp, encoding="utf-8") as f:
        data = json.load(f)
    assert data[0]["clickCount"] == 5       # 3 + 2
    assert data[0]["name"] == "x"
    assert data[0]["comment"] == "keep-me"  # 未识别的自定义字段不得被抹掉
    assert data[0]["commands"] == [{"command": "ls"}]


def test_save_click_deltas_handles_dict_top_level():
    """顶层为 dict 时同样按 id 更新（与 normalize 兼容的输入形态）。"""
    raw = {"a": {"id": "a", "name": "x", "clickCount": 0,
                 "commands": [{"command": "ls"}]}}
    tmp = os.path.join(__import__("tempfile").mkdtemp(), "quick_commands.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False)
    orig = cmds_mod.command_scan_dir
    cmds_mod.command_scan_dir = lambda: os.path.dirname(tmp)
    try:
        cmds_mod.save_click_deltas({"a": 1})
    finally:
        cmds_mod.command_scan_dir = orig
    with open(tmp, encoding="utf-8") as f:
        data = json.load(f)
    assert data["a"]["clickCount"] == 1


def test_save_click_deltas_matches_numeric_id():
    """json 里 id 写成数字（"id": 1）时，点击计数也必须能写回。

    回归：normalize_commands 会把数字 id 归一化成字符串 "1"（内存态命令的 id），
    而回写时旧实现直接拿文件里的原始值 1 去比字典键 "1" —— 永远比不中，
    这类命令的点击计数静默丢失，「常用命令靠前」排序对它们从不生效。
    """
    raw = [{"id": 1, "name": "数字id", "clickCount": 0,
            "commands": [{"command": "ls"}]}]
    tmp = os.path.join(__import__("tempfile").mkdtemp(), "quick_commands.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False)
    orig = cmds_mod.command_scan_dir
    cmds_mod.command_scan_dir = lambda: os.path.dirname(tmp)
    try:
        # 前端下发的 cmd_id 是归一化后的字符串（见 normalize_commands）
        cmds_mod.save_click_deltas({"1": 2})
    finally:
        cmds_mod.command_scan_dir = orig
    with open(tmp, encoding="utf-8") as f:
        data = json.load(f)
    assert data[0]["clickCount"] == 2
    # 文件里的原始数字 id 形态不被改写（只动 clickCount）
    assert data[0]["id"] == 1


# ---------------------------------------------------------------------------
# 源码卫生：内置命令含 PowerShell 正则（如 '(\S+)/'），写在普通字符串里会触发
# 无效转义序列警告（DeprecationWarning，未来 Python 版本将升为语法错误）。
# 这里直接编译源码文本（不受 import 缓存影响），把该类回归一次拦住。
# ---------------------------------------------------------------------------
def test_core_sources_have_no_invalid_escape_sequences():
    import warnings
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    sources = [root / "core" / "builtin_commands.py", root / "core" / "commands.py"]
    for src in sources:
        text = src.read_text(encoding="utf-8")
        with warnings.catch_warnings():
            warnings.simplefilter("error")     # 任何 SyntaxWarning/DeprecationWarning 都算失败
            compile(text, str(src), "exec")


def test_builtin_kill_activity_command_text():
    r"""「杀掉当前 Activity」命令文本：
    - 只取第一条 mCurrentFocus 行（Select-Object -First 1），避免历史焦点行
      导致对多个包重复 force-stop；
    - 正则 '(\S+)/' 从 '包名/.Activity' 截出包名，mCurrentFocus=null 时不匹配、
      不动作。raw 字符串里的反斜杠不能少一个。"""
    cmd = next(
        e["command"] for b in BUILTIN_COMMANDS if b["id"] == "bi.kill-activity"
        for e in b["commands"])
    assert "Select-Object -First 1" in cmd
    assert cmd == (
        r"adb shell dumpsys window | sls mCurrentFocus | Select-Object -First 1 "
        r"| %{ if ($_ -match '(\S+)/') { adb shell am force-stop $Matches[1] } }")


def test_builtin_wake_unlock_uses_wakeup_not_power():
    """「亮屏并上滑解锁」必须用 KEYCODE_WAKEUP(224)，不能用 POWER(26)。

    回归：26 是电源**开关**，屏幕亮着时按下去等于熄屏，后面的上滑自然毫无效果 ——
    命令名说「亮屏」，实际做的是把屏幕关掉。
    """
    cmds = [e["command"] for b in BUILTIN_COMMANDS
            if b["id"] == "bi.wake-unlock" for e in b["commands"]]
    assert "adb shell input keyevent 224" in cmds, cmds
    assert not any("keyevent 26" in c for c in cmds), cmds


def test_builtin_restart_adb_kills_process_before_server():
    """「重启ADB」必须先 taskkill 强杀 adb.exe 进程，再 kill/start-server/devices。

    回归：旧版只做 kill-server/start-server/devices，若 adb.exe 进程卡死
    （kill-server 仅发指令、卡死时不响应），服务永远起不来；先用 taskkill /F
    强杀进程才真正重启。step0 后短等 100ms，server 起停留 1000ms。
    """
    cmds = [e for b in BUILTIN_COMMANDS
            if b["id"] == "bi.restart-adb" for e in b["commands"]]
    seq = [e["command"] for e in cmds]
    assert seq[0].startswith("taskkill /F /IM adb.exe"), seq
    # 重定向必须是 PowerShell 的 2>$null（不是 cmd 的 2>nul），否则在持久会话里报错
    assert "2>$null" in seq[0], seq
    # 间隔：taskkill 后短等，server 起重留时间更长
    assert cmds[0]["delay"] == 100
    assert [e["delay"] for e in cmds[1:]] == [1000, 1000, 1000], cmds
    assert seq == [
        "taskkill /F /IM adb.exe 2>$null",
        "adb kill-server",
        "adb start-server",
        "adb devices",
    ], seq

def test_builtin_commands_avoid_non_gbK_chars():
    """内置命令里不能出现 GBK 编码不下的字符。

    会话管道用的是系统区域默认编码（中文 Windows 为 cp936），✅/❌ 这类字符编码不进
    GBK，会被 errors="replace" 换成 "?"，状态行变成「[时间] ? ADB设备已连接」，
    一眼看不出是成功还是失败。
    """
    for b in BUILTIN_COMMANDS:
        for e in b["commands"]:
            cmd = e["command"]
            try:
                cmd.encode("gbk")
            except UnicodeEncodeError as ex:
                raise AssertionError(
                    "内置命令 %s 含 GBK 无法编码的字符（会显示成 ?）：%s"
                    % (b["id"], ex))


def test_load_commands_tolerates_utf8_bom():
    """带 UTF-8 BOM 的 quick_commands.json 必须照常加载。

    回归：使用说明让同事「用记事本编辑」，而记事本保存 UTF-8 会写入 BOM，
    `json.load(encoding="utf-8")` 遇 BOM 直接抛 JSONDecodeError —— 用户改完命令
    却「一条都没生效」，全部回退内置默认。
    """
    import tempfile
    raw = [{"id": "a", "name": "带BOM", "labels": ["通用"],
            "commands": [{"command": "adb shell date"}]}]
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "quick_commands.json")
    with open(path, "w", encoding="utf-8-sig") as f:      # utf-8-sig 会写 BOM
        json.dump(raw, f, ensure_ascii=False)
    assert open(path, "rb").read(3) == b"\xef\xbb\xbf", "样本文件应带 BOM"

    orig = cmds_mod.command_scan_dir
    cmds_mod.command_scan_dir = lambda: tmp
    try:
        cmds, warns = cmds_mod.load_commands()
    finally:
        cmds_mod.command_scan_dir = orig
    assert any(c["name"] == "带BOM" for c in cmds), \
        "带 BOM 的文件被当成损坏而整体回退：%r" % warns
    assert warns == [], warns


def test_non_string_fields_do_not_break_loading():
    """文件里出现类型不对的字段时，只跳过那一条，不能让整次加载抛异常。

    回归：`"id": 1`（数字）会走到 `core_name(name)` 的 re.sub 上抛 TypeError，
    `"command": ["adb","devices"]` 会抛 AttributeError。而 `load_commands` 的调用方
    controller.boot() 没有兜底 —— 程序启动后一条命令都没有，界面只显示「未就绪」。
    """
    raw = [
        {"id": 1, "commands": [{"command": "adb devices"}]},          # 数字 id
        {"name": "坏命令", "commands": [{"command": ["adb", "x"]}]},   # 命令不是字符串
        {"name": "好命令", "labels": ["x"], "commands": [{"command": "ls"}]},
        "这不是对象",
    ]
    cmds, warns = _load_via_file(raw)
    names = [c["name"] for c in cmds]
    assert "好命令" in names, names
    assert all(isinstance(c["id"], str) and c["id"] for c in cmds), \
        "每条命令都必须有非空的字符串 id：%r" % [c["id"] for c in cmds]
    assert any("不是字符串" in w for w in warns), warns
    assert any("不是对象" in w for w in warns), warns


def test_missing_or_duplicate_ids_become_unique():
    """缺失 / 重复的 id 必须各自补成唯一值。

    回归：旧实现把缺失的 id 都留成 ""，重复的原样保留 —— run_command 按 id 查表时
    全都命中第一条，点哪张卡片都执行同一条命令，点击计数也会同时加到多条上。
    """
    raw = [
        {"name": "无id甲", "labels": ["x"], "commands": [{"command": "ls"}]},
        {"name": "无id乙", "labels": ["x"], "commands": [{"command": "pwd"}]},
        {"id": "dup", "name": "重复甲", "labels": ["x"], "commands": [{"command": "a"}]},
        {"id": "dup", "name": "重复乙", "labels": ["x"], "commands": [{"command": "b"}]},
    ]
    cmds, _ = _load_via_file(raw)
    ids = [c["id"] for c in cmds if not c.get("builtin")]
    assert len(ids) == len(set(ids)), "id 必须互不相同：%r" % ids
    assert all(ids), ids
    # 原有 id 不受影响（重复条目里保留第一条）
    assert "dup" in ids


def test_click_delta_applies_to_first_duplicate_only():
    """同一 id 出现多次时，点击增量只累加到第一条（否则点一次等于点 N 次）。"""
    raw = [{"id": "d", "name": "甲", "clickCount": 0, "commands": [{"command": "a"}]},
           {"id": "d", "name": "乙", "clickCount": 0, "commands": [{"command": "b"}]}]
    tmp = os.path.join(__import__("tempfile").mkdtemp(), "quick_commands.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False)
    orig = cmds_mod.command_scan_dir
    cmds_mod.command_scan_dir = lambda: os.path.dirname(tmp)
    try:
        cmds_mod.save_click_deltas({"d": 1})
    finally:
        cmds_mod.command_scan_dir = orig
    with open(tmp, encoding="utf-8") as f:
        data = json.load(f)
    assert data[0]["clickCount"] == 1
    assert data[1]["clickCount"] == 0, "重复 id 的第二条不该被一起累加"


# ---------------------------------------------------------------------------
# inputOnly：electerm 的「仅输入模式」——点击只把命令填进输入框、不直接执行，
# 给用户一个确认/改参数的机会。标记为顶层 "inputOnly": true。
# ---------------------------------------------------------------------------
def test_input_only_true_fills_input_not_runs():
    """inputOnly=true 的命令必须原样带出标记（前端据此只填输入框）。"""
    raw = [{"id": "a", "name": "仅输入", "labels": ["x"], "inputOnly": True,
            "commands": [{"command": "adb shell setprop persist.sys.locale zh-CN"}]}]
    cmds, warns = _load_via_file(raw)
    by_id = {c["id"]: c for c in cmds}
    assert warns == []
    assert by_id["a"]["inputOnly"] is True


def test_input_only_absent_defaults_false():
    """没有 inputOnly 字段（绝大多数命令）默认 False，语义不变。"""
    raw = [{"id": "a", "name": "普通", "labels": ["x"],
            "commands": [{"command": "ls"}]}]
    cmds, warns = _load_via_file(raw)
    assert warns == []
    assert cmds[0]["inputOnly"] is False


def test_input_only_false_is_false():
    """显式 inputOnly=false 不得被误判为真。"""
    raw = [{"id": "a", "name": "显式假", "labels": ["x"], "inputOnly": False,
            "commands": [{"command": "ls"}]}]
    cmds, _ = _load_via_file(raw)
    assert cmds[0]["inputOnly"] is False


def test_input_only_string_and_number_variants():
    """手写 json 常见把 true 写成 "true" / 1 / "yes" / "on"：都要认出来。"""
    variants = [("true", True), ("1", True), ("yes", True), ("on", True),
                ("false", False), ("0", False), ("no", False),
                (1, True), (0, False), (None, False), ([], False)]
    for i, (val, expect) in enumerate(variants):
        raw = [{"id": "a%d" % i, "name": "变体%d" % i, "labels": ["x"],
                "inputOnly": val, "commands": [{"command": "ls"}]}]
        cmds, warns = _load_via_file(raw)
        assert warns == [], (val, warns)
        assert cmds[0]["inputOnly"] is expect, (val, cmds[0]["inputOnly"])


# ---------------------------------------------------------------------------
# 自定义按钮配色：可选 bg / fg（#RGB / #RRGGBB）。非法值必须丢弃而不是让
# 整条命令加载失败，更不能被塞进前端内联样式。
# ---------------------------------------------------------------------------
def test_custom_colors_are_kept_when_valid():
    raw = [{"id": "a", "name": "醒目", "labels": ["x"], "bg": "#ffcc00",
            "fg": "#003366", "commands": [{"command": "ls"}]}]
    cmds, warns = _load_via_file(raw)
    assert warns == []
    assert cmds[0]["bg"] == "#ffcc00"
    assert cmds[0]["fg"] == "#003366"


def test_custom_colors_accept_short_form_and_trim():
    raw = [{"id": "a", "name": "短色值", "labels": ["x"], "bg": " #FC0 ",
            "commands": [{"command": "ls"}]}]
    cmds, _ = _load_via_file(raw)
    assert cmds[0]["bg"] == "#FC0"


def test_custom_colors_drop_invalid_values():
    """写错的颜色只丢该字段，不影响命令本身。"""
    raw = [{"id": "a", "name": "坏色", "labels": ["x"],
            "bg": "red", "fg": "#12345",
            "commands": [{"command": "ls"}]}]
    cmds, _ = _load_via_file(raw)
    assert "bg" not in cmds[0]
    assert "fg" not in cmds[0]
    assert cmds[0]["commands"][0]["command"] == "ls", "命令本体不该被配色拖累"


def test_custom_colors_absent_by_default():
    raw = [{"id": "a", "name": "普通", "labels": ["x"],
            "commands": [{"command": "ls"}]}]
    cmds, _ = _load_via_file(raw)
    assert "bg" not in cmds[0] and "fg" not in cmds[0]


def test_custom_colors_survive_merge_builtins():
    user = [{"id": "u", "name": "用户", "labels": ["x"], "bg": "#ffcc00",
             "commands": [{"command": "ls"}]}]
    merged = merge_builtins(user)
    by_id = {c["id"]: c for c in merged}
    assert by_id["u"]["bg"] == "#ffcc00", "合并内置命令时不得丢掉配色"


def test_input_only_survives_merge_builtins():
    """merge_builtins 并入内置命令时也必须补齐 inputOnly 键（前端统一读）。"""
    user = [{"id": "u", "name": "用户", "labels": ["x"], "inputOnly": True,
             "commands": [{"command": "ls"}]}]
    merged = merge_builtins(user)
    by_id = {c["id"]: c for c in merged}
    assert by_id["u"]["inputOnly"] is True, "用户命令的标记不得在合并时丢失"
    for b in merged:
        if b.get("builtin"):
            assert b["inputOnly"] is False, "内置命令一律直接执行"


def test_note_is_preserved_when_nonempty():
    """normalize_commands 保留非空 note，支持多行（\\n 原样保留）。"""
    raw = [{"id": "u1", "name": "命令", "labels": ["x"],
            "note": "一行备注",
            "commands": [{"command": "ls"}]}]
    cmds, _w = normalize_commands(raw)
    assert cmds[0].get("note") == "一行备注"

    multi = [{"id": "u2", "name": "命令", "labels": ["x"],
              "note": "第一行\n第二行",
              "commands": [{"command": "ls"}]}]
    cmds, _w = normalize_commands(multi)
    assert cmds[0].get("note") == "第一行\n第二行"


def test_note_dropped_when_empty_or_invalid():
    """空串 / None / 类型不对（dict/list/bool）一律不写 note 字段。

    数字（123）会被转成字符串 "123" 保留 —— 这是有意的容错，
    毕竟用户手写 json 把 `"note": "123"` 写成 `"note": 123` 时，
    转成字符串比丢弃更合理。bool 被显式挡掉（bool 是 int 子类，
    不能只按 int 判断）。
    """
    for bad in ["", None, True, False, {"a": 1}, ["nope"]]:
        raw = [{"id": "u", "name": "n", "labels": ["x"], "note": bad,
                "commands": [{"command": "ls"}]}]
        cmds, _w = normalize_commands(raw)
        assert "note" not in cmds[0], \
            "note=%s 应被丢弃，不得污染命令字段" % (bad,)
    # 数字转字符串是有意容错
    cmds, _w = normalize_commands(
        [{"id": "u", "name": "n", "labels": ["x"], "note": 123,
          "commands": [{"command": "ls"}]}])
    assert cmds[0].get("note") == "123"


def test_note_survives_merge_builtins_and_export():
    """用户命令的备注经 merge_builtins 后完整保留。"""
    from backend.controllers.commands import CommandMixin
    # merge_builtins 是浅拷贝，note 自动跟 dict 走
    user = [{"id": "u", "name": "用户", "labels": ["x"], "note": "这是备注",
             "commands": [{"command": "ls"}]}]
    merged = merge_builtins(user)
    by_id = {c["id"]: c for c in merged}
    assert by_id["u"].get("note") == "这是备注", "merge_builtins 不得丢备注"
    # export_commands 显式枚举字段，带 note
    mixin = CommandMixin()
    mixin.state = type("S", (), {"commands": merged, "shutting_down": False})()
    data = mixin.export_commands()
    notes = {c["id"]: c.get("note") for c in data["commands"]}
    assert notes["u"] == "这是备注", "导出后备注应仍在"


# ---------------------------------------------------------------------------
# 运行目录多文件扫描 / 合并去重 / 无文件时生成 commands.json
# ---------------------------------------------------------------------------
def _load_dir(files):
    """在临时目录写入若干 json，令 command_scan_dir 指向它后走真实 load_commands。

    返回 (目录, (commands, warnings))。
    """
    import tempfile
    tmp = tempfile.mkdtemp()
    for name, data in files.items():
        with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    orig = cmds_mod.command_scan_dir
    cmds_mod.command_scan_dir = lambda: tmp
    try:
        res = cmds_mod.load_commands()
    finally:
        cmds_mod.command_scan_dir = orig
    return tmp, res


def _user_names(cmds):
    return [c["name"] for c in cmds if not c.get("builtin")]


def test_loads_commands_json_in_run_dir():
    """运行目录里的 commands.json 会被自动发现并加载。"""
    _, (cmds, warns) = _load_dir({
        "commands.json": [{"id": "a", "name": "[通用] 查看时间", "labels": ["通用"],
                           "commands": [{"command": "adb shell date"}]}],
    })
    assert "[通用] 查看时间" in _user_names(cmds)
    assert warns == []


def test_merges_multiple_command_files_and_dedupes():
    """目录里多份命令合集：合并，并按 id / 核心名去重（保留先出现者）。"""
    _, (cmds, warns) = _load_dir({
        "commands.json": [
            {"id": "x", "name": "[通用] 重启", "labels": ["通用"],
             "commands": [{"command": "adb reboot"}]},
        ],
        "team.json": [
            # 核心名同为「重启」→ 应与上面合并为一条（不同 id，靠同名去重）
            {"id": "z", "name": "重启", "labels": ["设备"],
             "commands": [{"command": "adb reboot"}]},
            {"id": "w", "name": "[设备] 序列号", "labels": ["设备"],
             "commands": [{"command": "adb get-serialno"}]},
        ],
    })
    names = _user_names(cmds)
    assert "[通用] 重启" in names and "[设备] 序列号" in names, names
    assert names.count("重启") == 0, "同名重复项应被去重：%r" % names
    assert sum(1 for n in names if n in ("[通用] 重启", "重启")) == 1, names
    assert any("合并" in w for w in warns), warns


def test_dedupe_by_same_id_across_files():
    """不同文件里 id 相同且命令内容相同的命令视为同一条，只保留先出现的。"""
    _, (cmds, _) = _load_dir({
        "commands.json": [{"id": "dup", "name": "[通用] 甲", "labels": ["通用"],
                           "commands": [{"command": "adb devices"}]}],
        "other.json": [{"id": "dup", "name": "[通用] 乙", "labels": ["通用"],
                        "commands": [{"command": "adb devices"}]}],
    })
    names = _user_names(cmds)
    assert "[通用] 甲" in names and "[通用] 乙" not in names, names


def test_same_name_different_command_is_not_deduped():
    """同名但命令内容不同（同一功能在不同项目各一份）必须都保留，不能误删。"""
    _, (cmds, _) = _load_dir({
        "commands.json": [
            {"id": "j", "name": "[PROJ_A] 清缓存", "labels": ["PROJ_A"],
             "commands": [{"command": "adb shell pm clear com.proj_a.app"}]},
            {"id": "c", "name": "[PROJ_B] 清缓存", "labels": ["PROJ_B"],
             "commands": [{"command": "adb shell pm clear com.proj_b.app"}]},
        ],
    })
    names = _user_names(cmds)
    assert "[PROJ_A] 清缓存" in names and "[PROJ_B] 清缓存" in names, names


def test_generates_commands_json_when_no_file():
    """目录里没有任何有效命令合集文件时，自动生成 commands.json。"""
    tmp, (cmds, warns) = _load_dir({})
    generated = os.path.join(tmp, "commands.json")
    assert os.path.exists(generated), "应生成 commands.json"
    with open(generated, encoding="utf-8") as f:
        data = json.load(f)
    assert isinstance(data, list) and data, "生成的 commands.json 应是含示例命令的数组"
    assert any("生成" in w and "commands.json" in w for w in warns), warns
    # 生成的示例命令应被加载（用户命令里能看到）
    assert any(not c.get("builtin") for c in cmds)


def test_config_json_is_not_treated_as_command_file():
    """config.json（配置）不能被当作命令合集；只剩它时应触发生成 commands.json。"""
    tmp, (_cmds, warns) = _load_dir({
        "config.json": {"keep_input": True, "save_dir": "", "rec_zip": True},
    })
    assert os.path.exists(os.path.join(tmp, "commands.json")), \
        "只有 config.json 时应生成 commands.json"
    assert any("生成" in w for w in warns), warns


def test_primary_path_prefers_commands_json():
    """写回目标优先 commands.json；只有历史 quick_commands.json 时才写它。"""
    import tempfile
    d = tempfile.mkdtemp()
    # 只有 legacy 时写 legacy
    with open(os.path.join(d, "quick_commands.json"), "w", encoding="utf-8") as f:
        json.dump([], f)
    assert os.path.basename(cmds_mod.primary_command_path(d)) == "quick_commands.json"
    # 两个都在时优先 commands.json
    with open(os.path.join(d, "commands.json"), "w", encoding="utf-8") as f:
        json.dump([], f)
    assert os.path.basename(cmds_mod.primary_command_path(d)) == "commands.json"
    # 都没有时返回 commands.json（写入时创建）
    d2 = tempfile.mkdtemp()
    assert os.path.basename(cmds_mod.primary_command_path(d2)) == "commands.json"


def test_generated_file_is_valid_command_collection():
    """生成的 commands.json 必须能被再次解析出命令（模板可用，不是空壳）。"""
    tmp, _ = _load_dir({})
    with open(os.path.join(tmp, "commands.json"), encoding="utf-8") as f:
        raw = json.load(f)
    cmds, _w = normalize_commands(raw)
    assert cmds, "生成的模板应至少含一条可解析的示例命令"
    assert all(c["commands"] for c in cmds)


def test_export_backup_files_are_ignored():
    """commands_export_*.json 是导出备份，不进入扫描（否则删除的命令会被加回来）。"""
    _, (cmds, _w) = _load_dir({
        "commands.json": [{"id": "a", "name": "[通用] 保留", "labels": ["通用"],
                           "commands": [{"command": "ls"}]}],
        "commands_export_20260101_000000.json": [
            {"id": "b", "name": "[通用] 备份里的", "labels": ["通用"],
             "commands": [{"command": "pwd"}]}],
    })
    names = _user_names(cmds)
    assert "[通用] 保留" in names, names
    assert "[通用] 备份里的" not in names, names

# --------------------------------------------------------------------------- #
# 内置命令集（v2026.1029.1500 起大幅扩充：按键 / 屏幕状态 / 网络 / 性能调试）
# --------------------------------------------------------------------------- #
def test_builtin_ids_unique_and_namespaced():
    """id 必须唯一且带 bi. 前缀：命令行按 id 落 clickCount，重 id 会让
    「常用靠前」的排序同时加到所有同 id 条目上（见 normalize_commands 的说明）。"""
    ids = [c["id"] for c in BUILTIN_COMMANDS]
    assert len(ids) == len(set(ids))
    assert all(i.startswith("bi.") for i in ids)


def test_builtin_entries_are_well_formed():
    """每条内置命令都要能直接被前端渲染 + 被 run_command 执行。"""
    for c in BUILTIN_COMMANDS:
        assert c["labels"] == ["内置"], c["id"]
        assert c.get("builtin") is True
        # 名称不再带 [内置] 前缀（更精短）；区分内置只靠 labels，渲染层另加角标
        assert not c["name"].startswith("["), c["id"]
        assert c["commands"], c["id"]
        for item in c["commands"]:
            cmd = item["command"]
            assert cmd.strip() == cmd and cmd, c["id"]
            # 会话是一行一条喂给 PowerShell 的：命令里出现换行会被拆成两条，
            # 后半截变成一条独立命令直接执行（最坏情况是执行了半句 rm/reboot）
            assert "\n" not in cmd and "\r" not in cmd, c["id"]


# 这一轮明确要「更多点」的几组：ids 是契约，改名可以，删掉必须显式改这里
_EXPECTED_IDS = {
    # 指针位置 / 触摸圆点（用户点名要的四条）
    "bi.pointer-on", "bi.pointer-off", "bi.touch-on", "bi.touch-off",
    # 屏幕与按键
    "bi.screen-off", "bi.screen-on", "bi.key-back", "bi.key-home",
    "bi.key-recents", "bi.vol-up", "bi.vol-down", "bi.vol-mute",
    "bi.home-desktop", "bi.stayon-on", "bi.stayon-off",
    # 旋转
    "bi.rot-portrait", "bi.rot-landscape", "bi.rot-auto",
    # 网络
    "bi.airplane-on", "bi.airplane-off", "bi.wifi-on", "bi.wifi-off",
    "bi.data-on", "bi.data-off", "bi.wlan-ip",
    # 性能与调试
    "bi.anim-off", "bi.anim-on", "bi.kill-all", "bi.logcat-clear",
    "bi.battery", "bi.storage", "bi.meminfo", "bi.third-party",
}


def test_builtin_covers_device_operations():
    have = {c["id"] for c in BUILTIN_COMMANDS}
    missing = sorted(_EXPECTED_IDS - have)
    assert not missing, "内置命令缺少：%s" % missing


def test_builtin_group_is_reasonably_rich():
    """「内置」组要真能当兜底用：太少就等于没有（本轮从 21 条扩到 45+）。"""
    assert len(BUILTIN_COMMANDS) >= 40


def test_sync_command_flushes_after_remount():
    """同步sync 是 root/remount 写操作的收尾：adb shell sync 把文件系统脏页
    刷回存储。漏掉它，用户 push 系统文件/改 build.prop 后直接 reboot 会丢改动。"""
    by_id = {c["id"]: c for c in BUILTIN_COMMANDS}
    assert "bi.sync" in by_id
    sync = by_id["bi.sync"]
    assert sync["name"] == "同步sync"
    assert [e["command"] for e in sync["commands"]] == ["adb shell sync"]
    assert sync["section"] == "连接与投屏"
    assert sync.get("scope") == "车机"  # 与 root/remount 同类：车机工程机底层写操作


def _cmd_of(cid):
    for c in BUILTIN_COMMANDS:
        if c["id"] == cid:
            return c["commands"][0]["command"]
    raise AssertionError("没有这条内置命令: %s" % cid)


def test_on_off_pairs_touch_the_same_setting():
    """成对的开关必须改同一个键、且值互补：写成两个不同的键时，
    「开启」能开、「关闭」关不掉，用户会以为设备坏了。"""
    pairs = [
        ("bi.pointer-on", "bi.pointer-off", "pointer_location"),
        ("bi.touch-on", "bi.touch-off", "show_touches"),
        ("bi.wifi-on", "bi.wifi-off", "svc wifi"),
        ("bi.data-on", "bi.data-off", "svc data"),
        ("bi.stayon-on", "bi.stayon-off", "stayon"),
    ]
    for on_id, off_id, key in pairs:
        on_cmd, off_cmd = _cmd_of(on_id), _cmd_of(off_id)
        assert key in on_cmd, (on_id, key)
        assert key in off_cmd, (off_id, key)
    # 值互补：一个 1 / 一个 0（或 enable / disable）
    for on_id, off_id in (("bi.pointer-on", "bi.pointer-off"),
                          ("bi.touch-on", "bi.touch-off")):
        assert _cmd_of(on_id).endswith(" 1")
        assert _cmd_of(off_id).endswith(" 0")
    for on_id, off_id in (("bi.wifi-on", "bi.wifi-off"),
                          ("bi.data-on", "bi.data-off")):
        assert _cmd_of(on_id).endswith("enable")
        assert _cmd_of(off_id).endswith("disable")


def test_power_key_is_not_used_for_screen_on():
    """亮屏必须用 224（WAKEUP）而不是 26（POWER）：26 是电源**开关**，
    屏幕本来就亮时按下去等于熄屏 —— 名字说「亮屏」，效果却是把屏关掉。"""
    assert "224" in _cmd_of("bi.screen-on")
    assert "keyevent 26" not in _cmd_of("bi.screen-on")
    assert "223" in _cmd_of("bi.screen-off")


def test_builtin_merge_without_user_commands_keeps_everything():
    merged = merge_builtins([])
    assert len(merged) == len(BUILTIN_COMMANDS)
    assert all("inputOnly" in c for c in merged)
    assert all(c["inputOnly"] is False for c in merged)


def test_same_name_user_command_suppresses_builtin():
    """用户自带同名命令时不重复显示（内置只是兜底）——「开启指针位置」就是典型：
    老用户的 commands.json 里已有这条，界面上不该出现第二个同名卡片。"""
    user = [{"id": "u1", "name": "[通用] 开启指针位置", "labels": ["通用"],
             "commands": [{"command": "adb shell settings put system pointer_location 1"}]}]
    merged = merge_builtins(user)
    names = [c["name"] for c in merged]
    assert "[通用] 开启指针位置" in names
    # 内置命令名称已去掉 [内置] 前缀；这里断言「同名核心名」被用户条目压制
    assert "开启指针位置" not in names
    # 其余内置照常补齐
    assert "息屏" in names


# ---------------------------------------------------------------------------
# 内置命令的二级分组（section）
# ---------------------------------------------------------------------------
# 49 条平铺在界面上要横跨两三屏，前端按 section 分成六段并可折叠。分组名是
# 「前后端共享的枚举」：后端写归属、前端定顺序（BUILTIN_SECTIONS）。写歪一个
# 字（「网络」写成「网络 」）不会报错，只会让那条命令悄悄掉进「其他」——
# 故这里把六个名字钉死成契约。
BUILTIN_SECTIONS = ["连接与投屏", "显示辅助", "按键", "屏幕状态", "网络", "应用与信息"]


def test_every_builtin_has_known_section():
    missing = [c["id"] for c in BUILTIN_COMMANDS if not c.get("section")]
    assert not missing, "这些内置命令没写 section：%s" % missing
    bad = [(c["id"], c["section"]) for c in BUILTIN_COMMANDS
           if c["section"] not in BUILTIN_SECTIONS]
    assert not bad, "section 不在白名单（前端会归到「其他」）：%s" % bad


def test_sections_are_all_used_and_not_tiny():
    from collections import Counter
    cnt = Counter(c["section"] for c in BUILTIN_COMMANDS)
    assert set(cnt) == set(BUILTIN_SECTIONS), cnt
    # 少于 3 条的分组没有单独折叠的意义，反而多一次点击
    assert all(n >= 3 for n in cnt.values()), cnt
    assert sum(cnt.values()) == len(BUILTIN_COMMANDS)


def test_section_does_not_leak_into_labels():
    """section 是二级分组，不能混进 labels：labels 决定一级分组和顶部标签条，
    六个细分塞进标签条会把「通用 / 常用」挤出视野。"""
    for c in BUILTIN_COMMANDS:
        assert c["labels"] == ["内置"], (c["id"], c["labels"])


def test_section_survives_merge_for_frontend():
    """前端靠 booted 载荷里的 section 分组，merge_builtins 若把字段丢了，
    界面上就只剩一个 49 条的平铺组（不报错，只是难用）。"""
    merged = merge_builtins([])
    assert all("section" in c for c in merged)
    assert {c["section"] for c in merged} == set(BUILTIN_SECTIONS)


# ---------------------------------------------------------------------------
# 内置命令的适用设备（scope：通用 / 车机 / 手机）
# ---------------------------------------------------------------------------
# scope 与 section 正交：section 回答「干什么用」，scope 回答「在哪类设备上
# 有意义」。缺省即「通用」（绝大多数命令两类设备都能用，逐条重复写只会让
# 真正需要区分的条目被淹没），只有明确偏向某一类的才显式标注。
BUILTIN_SCOPES = ["通用", "车机", "手机"]


def test_builtin_scope_values_are_known():
    """写歪一个字不会报错，只会让那条命令被前端按「通用」处理 ——
    错误归类永远没人发现，故把三个名字钉死成契约。"""
    bad = [(c["id"], c["scope"]) for c in BUILTIN_COMMANDS
           if c.get("scope") is not None and c["scope"] not in BUILTIN_SCOPES]
    assert not bad, "scope 不在白名单（前端会按「通用」处理）：%s" % bad


def test_scope_covers_both_device_types():
    """车机 / 手机两类都要有足够多的专属命令，否则筛选按钮点下去接近空列表。"""
    from collections import Counter
    cnt = Counter(c.get("scope", "通用") for c in BUILTIN_COMMANDS)
    assert cnt["通用"] > cnt["车机"] + cnt["手机"], cnt
    assert cnt["车机"] >= 2 and cnt["手机"] >= 2, cnt


def test_scope_survives_merge_for_frontend():
    """与 section 同理：merge_builtins 丢字段的话，卡片角标永远不出现。"""
    merged = merge_builtins([])
    by_id = {c["id"]: c for c in merged}
    assert by_id["bi.remount-adb"].get("scope") == "车机"
    assert by_id["bi.root-adb"].get("scope") == "车机"
    assert by_id["bi.wake-unlock"].get("scope") == "手机"
    assert by_id["bi.battery"].get("scope") == "手机"


# ---------------------------------------------------------------------------
# 写回：失败必须能上报（否则界面「已保存」与磁盘上的旧内容互相矛盾）
# ---------------------------------------------------------------------------
def test_write_json_atomic_reports_failure(tmp_path):
    """目录不存在时写入应返回 False，而不是静默吞掉异常。

    回归：早前 `_write_json_atomic` 把所有异常 catch 掉且不返回值，于是
    save_user_commands 永远返回 (True, None)：只读目录 / 磁盘满时界面照样弹
    「✓ 命令已保存（N 条）」，用户下次启动才发现刚改的命令全没了。
    """
    ok = cmds_mod._write_json_atomic(
        str(tmp_path / "not_exists" / "commands.json"), [{"id": "a"}])
    assert ok is False
    assert not os.path.exists(str(tmp_path / "not_exists"))


def test_write_json_atomic_uses_unique_tmp_and_succeeds(tmp_path):
    """正常路径：写成功返回 True，且不留下 .tmp 残留文件（并发写各用各的临时文件，互不截断）。"""
    target = str(tmp_path / "commands.json")
    assert cmds_mod._write_json_atomic(target, [{"id": "a", "name": "n"}]) is True
    assert os.path.exists(target)
    assert [n for n in os.listdir(str(tmp_path)) if n.endswith(".tmp")] == []
    with open(target, encoding="utf-8") as f:
        assert json.load(f) == [{"id": "a", "name": "n"}]


def test_save_user_commands_propagates_write_failure(monkeypatch, tmp_path):
    """save_user_commands 必须把写盘失败转成 (False, 可读原因)。"""
    monkeypatch.setattr(
        cmds_mod, "primary_command_path",
        lambda directory=None: str(tmp_path / "ro" / "commands.json"))
    ok, err = cmds_mod.save_user_commands([{"id": "a"}])
    assert ok is False
    assert err and "commands.json" in err


def test_save_user_commands_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setattr(cmds_mod, "primary_command_path",
                        lambda directory=None: str(tmp_path / "commands.json"))
    ok, err = cmds_mod.save_user_commands(
        [{"id": "a", "name": "n", "labels": ["通用"], "commands": []}])
    assert (ok, err) == (True, None)
    with open(str(tmp_path / "commands.json"), encoding="utf-8") as f:
        assert json.load(f) == [{"id": "a", "name": "n",
                                 "labels": ["通用"], "commands": []}]



def test_generate_failure_is_reported_not_claimed(monkeypatch, tmp_path):
    """生成 commands.json 失败时不能报「已生成」。

    回归：`_write_json_atomic` 在上一轮改成「返回 bool 而不抛异常」，而这段
    调用方仍用 try/except 判成败 —— 异常再也不会发生，于是目录只读 / 磁盘
    满时界面照样收到「已在运行目录生成 commands.json」，而磁盘上什么都没有。
    用户下次启动又看到同一条提示，来回复盘一个并不存在的文件。
    """
    monkeypatch.setattr(cmds_mod, "_write_json_atomic",
                        lambda path, data: False)
    cmds, warns, _files = cmds_mod.discover_commands(str(tmp_path))
    text = "".join(warns)
    assert "无法在运行目录生成" in text, warns
    assert "已在运行目录生成" not in text, warns
    # 写盘失败不影响本次可用性：内存里仍有示例命令
    assert cmds and all(isinstance(c, dict) for c in cmds)


def _two_files(tmp_path, a, b):
    """在 tmp 目录写两份命令文件（a.json / b.json），返回 discover 结果。"""
    for name, data in (("a.json", a), ("b.json", b)):
        with open(tmp_path / name, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    return cmds_mod.discover_commands(str(tmp_path))


def test_cross_file_duplicate_ids_get_renamed(tmp_path):
    """两份命令文件里同 id、内容不同：不能合并成「点哪条都跑第一条」。

    normalize_commands 只在单个文件内保证 id 唯一；两份文件都写了同一个 id 时，
    合并后内存里就有两条同 id 命令。run_command 按 id 取第一条匹配 —— 用户点
    第二张卡片，跑的是第一张的指令，界面与行为不符，且没有任何报错。

    [v37] 只有**用户自己写下的** id 撞车才播报改名（他要在自己的 json 里对上号）；
    撞的是我们补的内部 id（autoN）时静默改名，见 test_auto_id_collision_is_silent。
    """
    a = [{"id": "go", "name": "看时间", "commands": [{"command": "date"}]}]
    b = [{"id": "go", "name": "看内存", "commands": [{"command": "free -m"}]}]
    cmds, warns, _files = _two_files(tmp_path, a, b)
    ids = [c["id"] for c in cmds]
    assert len(ids) == len(set(ids)), ids
    by_name = {c["name"]: c for c in cmds}
    assert by_name["看时间"]["commands"][0]["command"] == "date"
    assert by_name["看内存"]["commands"][0]["command"] == "free -m"
    # 改名必须说出来：静默改 id 会让用户在自己的 json 里找不到命令
    assert any("已自动改名" in w for w in warns), warns


def test_cross_file_same_id_same_content_is_not_renamed(tmp_path):
    """同 id 且内容一致仍然照旧去重（不该因为「id 重复」就把重复项留下）。"""
    a = [{"id": "x", "name": "看时间", "commands": [{"command": "date"}]}]
    b = [{"id": "x", "name": "看时间", "commands": [{"command": "date"}]}]
    cmds, warns, _files = _two_files(tmp_path, a, b)
    assert [c["id"] for c in cmds] == ["x"]
    assert not any("已自动改名" in w for w in warns), warns


def test_grouped_file_loads_all_commands():
    """[真机用户文件] 「分组 → 命令数组」形状必须整组加载，不能整组丢弃。

    用户实报启动日志：
        automation_rules (8).json：第 1 条命令不是对象（实际：list），已跳过
        TDP-UAT-中台.json：第 1 条命令不是对象（实际：list），已跳过
        TSP-UAT-中台.json：第 2 条命令不是对象（实际：list），已跳过
    这三份文件是「{分组名: [命令…]}」形状，旧实现只把字典的 values() 当命令
    列表，每个数组都被判成"不是对象"整组丢掉 —— 4 个命令文件一条都没加载进来，
    用户以为程序把他的命令弄丢了。
    """
    raw = {
        "登录流程": [
            {"name": "打开设置", "commands": [{"command": "adb shell am start -a android.settings.SETTINGS"}]},
            {"name": "点关于", "commands": ["adb shell input tap 100 200"]},
        ],
        "媒体": [
            {"name": "播放", "commands": [{"command": "adb shell input keyevent 126"}]},
        ],
        "说明": "这份文件由测试同事维护",   # 顶层混入的纯字符串：跳过但不影响其他组
    }
    cmds, warns = _load_via_file(raw)
    names = [c["name"] for c in cmds]
    assert "打开设置" in names and "点关于" in names and "播放" in names, names
    # 分组名成为默认标签（命令自己没写 labels 时）
    by_name = {c["name"]: c for c in cmds}
    assert by_name["打开设置"]["labels"] == ["登录流程"], by_name["打开设置"]
    assert by_name["播放"]["labels"] == ["媒体"], by_name["播放"]
    # 纯字符串那条只告警，不能带崩整次加载
    assert any("不是对象" in w for w in warns), warns


def test_nested_groups_flatten():
    """数组套数组（分组里再分组）也要摊平，且不至于无限递归。"""
    raw = [[
        {"name": "内层A", "commands": [{"command": "echo a"}]},
    ], [
        {"name": "内层B", "commands": [{"command": "echo b"}]},
    ], "误入的字符串"]
    cmds, warns = normalize_commands(raw)
    names = [c["name"] for c in cmds]
    assert names == ["内层A", "内层B"], names
    assert any("不是对象" in w for w in warns), warns


def test_group_depth_limit_does_not_recurse_forever():
    """病态深嵌套（数组套 20 层）必须有深度上限，不能把启动拖死。"""
    raw = {"组": [[[[[[[[[[{"name": "深", "commands": "echo x"}]]]]]]]]]]}
    cmds, warns = normalize_commands(raw)      # 不抛异常即达标
    assert isinstance(cmds, list)
    assert warns, "超深嵌套应告警，而不是静默展开"


def test_auto_id_collision_is_silent(tmp_path):
    """多份「没写 id」的命令文件撞号：静默改名，不拿内部 id 去打扰用户。

    用户 json 里根本没有 id 字段，播报「有 N 条命令用了相同的 id（内容不同）」
    只会让他无从下手（真机四份分组文件全都没有 id，以前还会连着刷「不是对象」）。
    但 id 仍然必须各自唯一 —— 否则点哪条都跑第一条。
    """
    a = {"组A": [{"name": "看时间", "commands": [{"command": "date"}]}]}
    b = {"组B": [{"name": "看内存", "commands": [{"command": "free -m"}]}]}
    cmds, warns, _files = _two_files(tmp_path, a, b)
    ids = [c["id"] for c in cmds]
    assert len(ids) == len(set(ids)), ids
    assert not any("已自动改名" in w for w in warns), warns


def test_explicit_id_collision_still_warns(tmp_path):
    """用户**自己写了** id 且撞车：必须播报改名（他要在自己的 json 里对上号）。"""
    a = [{"id": "go", "name": "A", "commands": [{"command": "date"}]}]
    b = [{"id": "go", "name": "B", "commands": [{"command": "free -m"}]}]
    cmds, warns, _files = _two_files(tmp_path, a, b)
    assert len({c["id"] for c in cmds}) == 2, cmds
    assert any("已自动改名" in w for w in warns), warns
