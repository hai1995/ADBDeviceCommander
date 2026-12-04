"""
core.monkey —— Monkey 压力测试参数校验与命令构造（纯逻辑）
==========================================================
前端「Monkey 测试」面板把用户输入交给这里校验，再拼成一条设备端 shell 命令：

  * 指定应用模式：`monkey -p pkg1 -p pkg2 ... <event-count>`
  * 全系统模式（一个包都不指定）：`monkey ... <event-count>`

设计要点（与 core/appmgr.py / core/screenparams.py 同一套安全约定）：

1. **包名白名单**：复用严格正则，多包逐个校验；杜绝 shell 元字符注入。
2. **数值白名单**：事件数 / 间隔 / 种子 / 百分比 / 详细级别都限定类型与范围，
   非法输入返回错误，绝不拼进命令。
3. **百分比总和 <= 100**：Android monkey 自身会拒绝总和超 100 的配置，
   这里提前给出明确错误，避免用户只看到设备端一句语焉不详的报错。
4. **单条 shell 脚本**：adb shell 会把多个 argv 用空格拼成一条命令；
   这里直接返回拼好的单条字符串（全部 token 已过白名单，拼接安全）。

本模块不 import backend / 不碰 adb，可被单测直接调用。
"""
import re

# 与 core.appmgr / perf_service 保持一致的严格包名正则。
_PKG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.]*$")

MAX_PACKAGES = 20
MIN_EVENTS = 1
MAX_EVENTS = 1_000_000
MAX_THROTTLE_MS = 60_000
MAX_SEED = 2_147_483_647
MAX_VERBOSE = 3
# 定时自动停止：0 = 不限时，最长 24 小时（秒）。这是客户端看门狗的时长，
# 不下发给设备（不进 monkey 命令行），只用于到点由本地下发停止脚本。
MAX_DURATION_S = 86_400

# 可配置的事件类型百分比（Android monkey --pct-* 选项，取各版本通用子集）。
PCT_TYPES = (
    "touch", "motion", "trackball", "nav", "majornav",
    "syskeys", "appswitch", "anyevent", "pinchzoom", "rotation",
)

# 布尔开关 -> 设备端 flag。
FLAGS = (
    ("ignore_crashes", "--ignore-crashes"),
    ("ignore_timeouts", "--ignore-timeouts"),
    ("ignore_security", "--ignore-security-exceptions"),
    ("monitor_native_crashes", "--monitor-native-crashes"),
    ("kill_process_after_error", "--kill-process-after-error"),
)

# 停止脚本：优先 killall（Java 层 monkey 进程名就是 monkey），部分精简 ROM
# 只有 pkill，最后 `|| true` 保证即使两者都不存在也以 rc=0 收尾（停止是一次
# 「尽力而为」的动作，设备本就没有在跑 monkey 时也该算成功）。
STOP_SCRIPT = "killall monkey 2>/dev/null || pkill monkey 2>/dev/null || true"


def valid_package(pkg):
    """包名是否合法（严格白名单）。"""
    return bool(pkg) and bool(_PKG_RE.match(str(pkg)))


def _integer(value, lo, hi, default=None):
    """把 value 解析为 [lo, hi] 内的整数；空值返回 default，非法返回 None。"""
    if value is None or str(value).strip() == "":
        return default
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    if isinstance(value, bool) or n < lo or n > hi:
        return None
    return n


def normalize(packages=None, event_count=None, throttle=None, seed=None,
              verbose=None, pct=None, duration=None, **flags):
    """校验全部参数，返回 ``(params, error)``。

    * params 为规范化后的字典（键与 build 对齐），error 为 None 或中文说明；
    * packages 为空列表 = 全系统测试（合法）；
    * duration（秒）是客户端看门狗的定时停止时长，0/空 = 不限时，只进 params
      不给 build 拼进命令；
    * 任一参数非法即返回 ``(None, 错误说明)``，调用方据此拒绝下发。
    """
    packages = list(packages or [])
    if len(packages) > MAX_PACKAGES:
        return None, f"最多指定 {MAX_PACKAGES} 个应用"
    clean_pkgs = []
    for p in packages:
        p = str(p).strip()
        if not valid_package(p):
            shown = (p[:60] + "…" if len(p) > 60 else p) or "(空)"
            return None, f"包名不合法：{shown}"
        if p not in clean_pkgs:
            clean_pkgs.append(p)

    events = _integer(event_count, MIN_EVENTS, MAX_EVENTS)
    if events is None:
        return None, f"事件数需为 {MIN_EVENTS}~{MAX_EVENTS} 的整数"

    delay = _integer(throttle, 0, MAX_THROTTLE_MS, default=0)
    if delay is None:
        return None, f"事件间隔需为 0~{MAX_THROTTLE_MS} 的整数（毫秒）"

    sd = _integer(seed, 0, MAX_SEED, default=None)

    vb = _integer(verbose, 0, MAX_VERBOSE, default=0)
    if vb is None:
        return None, f"详细级别需为 0~{MAX_VERBOSE}"

    dur = _integer(duration, 0, MAX_DURATION_S, default=0)
    if dur is None:
        return None, f"定时时长需为 0~{MAX_DURATION_S} 秒的整数（0 = 不限时）"

    clean_pct = {}
    pct = pct or {}
    total = 0
    for key in PCT_TYPES:
        raw = pct.get(key)
        if raw is None or str(raw).strip() == "":
            continue  # 未提供该项：跳过，不当作 0 也不报错
        v = _integer(raw, 0, 100)
        if v is None:
            return None, f"事件百分比 {key} 需为 0~100 的整数"
        if v:
            clean_pct[key] = v
            total += v
    if total > 100:
        return None, f"事件百分比总和不能超过 100（当前 {total}）"

    bools = {}
    for key, _flag in FLAGS:
        bools[key] = bool(flags.get(key, False))

    return {
        "packages": clean_pkgs,
        "event_count": events,
        "throttle": delay,
        "seed": sd,
        "verbose": vb,
        "duration": dur,
        "pct": clean_pct,
        "flags": bools,
    }, None


def build(params):
    """把 normalize() 的 params 转成**单条** shell 命令字符串。

    调用方必须先用 normalize() 校验；传入未经校验的字典等于放开白名单。
    """
    parts = ["monkey"]
    for pkg in params["packages"]:
        parts += ["-p", pkg]
    if params.get("seed") is not None:
        parts += ["-s", str(params["seed"])]
    if params.get("throttle"):
        parts += ["--throttle", str(params["throttle"])]
    for key in PCT_TYPES:
        v = params.get("pct", {}).get(key)
        if v:
            parts += ["--pct-" + key, str(v)]
    for key, flag in FLAGS:
        if params.get("flags", {}).get(key):
            parts.append(flag)
    parts += ["-v"] * int(params.get("verbose", 0))
    parts.append(str(params["event_count"]))
    return " ".join(parts)


def describe(params):
    """人类可读的一行摘要（状态栏 / 运行记录用）。"""
    if params["packages"]:
        mode = "指定应用(" + ", ".join(params["packages"]) + ")"
    else:
        mode = "全系统"
    return f"{mode}，{params['event_count']} 次事件"
