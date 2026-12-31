"""
core.monkey —— Monkey 压力测试参数校验与命令构造（纯逻辑）
==========================================================
前端「Monkey 测试」面板把用户输入交给这里校验，再拼成一条设备端 shell 命令：

  * 指定应用模式：`monkey -p pkg1 -p pkg2 ... <event-count>`
  * 全系统模式（一个包都不指定）：`monkey ... <event-count>`
  * 全系统黑 / 白名单模式（借鉴公司内部 MonkeyTest）：名单先由后端 push 到
    设备 `/data/local/tmp/`，再通过 `--pkg-whitelist-file` /
    `--pkg-blacklist-file` 传给 monkey，适合车机上百个包的范围压测。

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

from core import monkey_list

# 与 core.appmgr / perf_service 保持一致的严格包名正则。
# 用 \Z 而非 $：$ 在末尾换行前也匹配，"com.foo\n" 会被误判为合法包名，
# 拼进设备端 shell 后尾部换行被当成命令分隔符（见 adb_inject._SAFE_SERIAL_RE
# 的同款注释）。\Z 才是真正的串尾，杜绝尾部换行绕过。
_PKG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.]*\Z")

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
# 覆盖主流 Monkey 工具常见项（touch/motion/pinchzoom/trackball/nav/majornav/
# syskeys/appswitch/flip/anyevent/permission/rotation），全部经白名单校验。
PCT_TYPES = (
    "touch", "motion", "pinchzoom", "trackball", "nav", "majornav",
    "syskeys", "appswitch", "flip", "anyevent", "permission", "rotation",
)

# 日志等级（详细程度）→ -v 个数。对齐参考工具的「简单/一般/详细」三档：
#   简单(0)：仅 monkey 汇总行；一般(1)：默认 -v；详细(3)：-v -v -v 最全。
# 数值沿用 Android monkey 的 -v 语义（0~3），既兼容旧 verbose 参数，也让
# 前端能用可读档位而非裸数字。
LOG_LEVELS = {"simple": 0, "normal": 1, "detail": 3}
LOG_LEVEL_LABELS = {"simple": "简单", "normal": "一般", "detail": "详细"}

# 运行时长（分钟）上限：与 MAX_DURATION_S 对齐（24 小时 = 1440 分钟）。
MAX_RUN_MINUTES = MAX_DURATION_S // 60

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
    """包名是否合法（严格白名单，非文本一律拒绝）。"""
    return isinstance(pkg, str) and bool(pkg) and bool(_PKG_RE.match(pkg))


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
              verbose=None, pct=None, duration=None, log_level=None,
              run_minutes=None, list_mode="", list_packages=None, **flags):
    """校验全部参数，返回 ``(params, error)``。

    * params 为规范化后的字典（键与 build 对齐），error 为 None 或中文说明；
    * packages 为空列表 = 全系统测试（合法）；
    * duration（秒）/ run_minutes（分钟）是客户端看门狗的定时停止时长，
      0/空 = 不限时，只进 params 不给 build 拼进命令；二者都给时 duration 优先；
    * log_level（simple/normal/detail）映射到 verbose 的 -v 个数，兼容旧的
      verbose 数字参数；给了 log_level 时以其为准；
    * **按时长运行**：当指定了 duration/run_minutes 而 event_count 留空时，
      事件数自动取上限（MAX_EVENTS），由看门狗到点停止 —— 让用户能像参考工具
      那样「只填运行时间」而不是被迫填一个事件数；无任何时长又不填事件数才报错。
    * 任一参数非法即返回 ``(None, 错误说明)``，调用方据此拒绝下发。
    """
    # 桥接/脚本直调可能把单个包名当字符串传进来；按单元素列表处理，避免
    # `list("com.foo")` 把包名拆成字符后报出「包名不合法：.」这种误导。
    if isinstance(packages, str):
        packages = [packages]
    try:
        packages = list(packages or [])
    except TypeError:
        return None, "应用列表格式不正确（应为包名列表）"
    if len(packages) > MAX_PACKAGES:
        return None, f"最多指定 {MAX_PACKAGES} 个应用"
    clean_pkgs = []
    for raw in packages:
        # 先判类型再 strip/校验：str(None) / str(True) 会变成 "None" / "True"，
        # 恰巧通过包名正则，把畸形桥接输入误当成真实包名下发。
        if not isinstance(raw, str):
            return None, f"包名不合法：{type(raw).__name__}（需为文本）"
        p = raw.strip()
        if not valid_package(p):
            shown = (p[:60] + "…" if len(p) > 60 else p) or "(空)"
            return None, f"包名不合法：{shown}"
        if p not in clean_pkgs:
            clean_pkgs.append(p)

    # 全系统黑 / 白名单（借鉴公司内部 MonkeyTest）：与 -p 指定应用模式互斥，
    # 避免命令里同时出现 -p 与 --pkg-*-file 导致设备端语义冲突。
    lm, clean_list, list_err = monkey_list.normalize(list_mode, list_packages)
    if list_err:
        return None, list_err
    if lm and clean_pkgs:
        return None, "黑/白名单模式不能与「指定应用」模式混用"

    # 定时时长：duration（秒）优先，其次 run_minutes（分钟 → 秒）。
    dur = _integer(duration, 0, MAX_DURATION_S, default=0)
    if dur is None:
        return None, f"定时时长需为 0~{MAX_DURATION_S} 秒的整数（0 = 不限时）"
    # -1 作哨兵表示「未提供」（空串/None/0 之外的合法值由 _integer 校验）；
    # 非法输入返回 None，与「未提供」区分开。
    minutes = _integer(run_minutes, 0, MAX_RUN_MINUTES, default=-1)
    if minutes is None:
        return None, f"运行时长需为 0~{MAX_RUN_MINUTES} 分钟的整数"
    if dur == 0 and minutes > 0:
        dur = min(minutes * 60, MAX_DURATION_S)

    # 事件数：给了时长时允许留空（自动用上限，靠看门狗到点停）；
    # 没有任何时长时仍强制要求事件数（保持旧行为，拒绝空/非法输入）。
    events = _integer(event_count, MIN_EVENTS, MAX_EVENTS)
    if events is None:
        if dur > 0 and (event_count is None or str(event_count).strip() == ""):
            events = MAX_EVENTS
        elif dur > 0 and event_count is not None and str(event_count).strip() != "":
            return None, f"事件数需为 {MIN_EVENTS}~{MAX_EVENTS} 的整数"
        else:
            return None, f"事件数需为 {MIN_EVENTS}~{MAX_EVENTS} 的整数"

    delay = _integer(throttle, 0, MAX_THROTTLE_MS, default=0)
    if delay is None:
        return None, f"事件间隔需为 0~{MAX_THROTTLE_MS} 的整数（毫秒）"

    sd = _integer(seed, 0, MAX_SEED, default=None)

    # 日志等级：log_level 档位优先（映射 -v 个数），否则沿用 verbose 数字。
    vb = _integer(verbose, 0, MAX_VERBOSE, default=0)
    if vb is None:
        return None, f"详细级别需为 0~{MAX_VERBOSE}"
    if log_level is not None and str(log_level).strip() != "":
        lvl = str(log_level).strip().lower()
        if lvl not in LOG_LEVELS:
            return None, "日志等级需为 simple / normal / detail"
        vb = LOG_LEVELS[lvl]

    clean_pct = {}
    # 手改 config.json / 桥接直调可能把 pct 写成字符串或列表；旧实现直接
    # pct.get() 抛 AttributeError，用户只看到后端内部错误而不是可操作的提示。
    if pct and not isinstance(pct, dict):
        return None, "事件百分比格式不正确（应为对象）"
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
        "list_mode": lm,
        "list_packages": clean_list,
    }, None


def build(params, list_file=None):
    """把 normalize() 的 params 转成**单条** shell 命令字符串。

    调用方必须先用 normalize() 校验；传入未经校验的字典等于放开白名单。
    ``list_file`` 仅在黑 / 白名单模式下生效，默认用 monkey_list 约定的设备端
    固定路径（不含用户数据）；后端实际 push 路径与此处保持一致。
    """
    parts = ["monkey"]
    for pkg in params["packages"]:
        parts += ["-p", pkg]
    lm = params.get("list_mode") or ""
    if lm:
        flag = monkey_list.flag(lm)
        path = list_file or monkey_list.device_path(lm)
        if not flag or not path:
            raise ValueError("非法的黑/白名单模式")
        parts += [flag, path]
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
    lm = params.get("list_mode") or ""
    if lm:
        label = monkey_list.LIST_MODE_LABELS[lm]
        mode = f"全系统({label} {len(params.get('list_packages') or [])} 包)"
    elif params["packages"]:
        mode = "指定应用(" + ", ".join(params["packages"]) + ")"
    else:
        mode = "全系统"
    dur = params.get("duration") or 0
    if dur:
        return f"{mode}，按时长 {dur} 秒"
    return f"{mode}，{params['event_count']} 次事件"
