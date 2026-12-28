"""
core.monkey_logcat —— Monkey 同步 Logcat 系统级异常识别（纯逻辑）
================================================================
借鉴公司内部 MonkeyTest 的 LogcatThread 关键词监测：除了 monkey 自身输出的
CRASH / NOT RESPONDING 之外，系统级重启与底层崩溃往往只出现在 logcat 里
（watchdog / native crash / SELinux / vold 等）。把这些关键行实时识别出来，
写入告警列表并在界面 / 报告中显式提示，避免「事件数跑满了但手机其实重启过」。

同时识别 ``unexpected eof`` 断流标记：adb logcat 在被系统重启打断时会输出
该行后退出，后端读线程据此清理并重连，保证长时间压测的日志窗口不断档。

本模块只做字符串判定与记录构造，不碰 adb / 不写文件。
"""
import datetime

# (小写关键字, 告警标签, 中文说明)。顺序即优先级。
# 来源：公司 MonkeyTest 源码 monkeyModel/Logcat.py 的关键异常清单。
ALERT_RULES = (
    ("entered the android system server", "SYSTEM_RESTART", "系统重启（system_server 重启）"),
    ("watchdog reset:", "WATCHDOG_RESET", "Watchdog Reset（看门狗重启）"),
    ("vold kill system_server lead to reset", "VOLD_KILL", "Vold 杀死 system_server 导致重启"),
    ("java exception lead to reset", "JAVA_EXCEPTION_RESET", "Java 异常导致重启"),
    ("description: selinux exception", "SELINUX_EXCEPTION", "SELinux 异常"),
    ("native crash:", "NATIVE_CRASH", "Native Crash（底层崩溃）"),
)

LOGCAT_EOF_MARKER = "unexpected eof"
MAX_ALERTS = 50          # 单设备单会话最多保留的告警条数
MAX_RECONNECT = 3        # unexpected eof 最多自动重连次数，防重启风暴下无限刷


def classify_alert(line):
    """识别一行 logcat 是否命中系统级异常；返回 ``(tag, label)`` 或 None。"""
    low = str(line or "").lower()
    for needle, tag, label in ALERT_RULES:
        if needle in low:
            return tag, label
    return None


def is_eof_marker(line):
    """是否为 adb logcat 断流标记（系统重启时常见）。"""
    return LOGCAT_EOF_MARKER in str(line or "").lower()


def now_stamp():
    """本地时间字符串（与 core.monkey_log.get_current_time 口径一致）。"""
    return datetime.datetime.now().strftime("%Y-%m-%d-%H-%M-%S")


def make_alert(serial, tag, label, line, stamp=""):
    """构造一条可序列化、可入报告的告警记录。"""
    return {
        "serial": str(serial or "device"),
        "tag": tag,
        "label": label,
        "time": stamp or now_stamp(),
        "line": str(line or "").strip()[:500],
    }


def format_alert(record):
    """把告警记录格式化为状态栏 / 日志里的一行中文提示。"""
    return (f"⚠ [{record.get('serial', 'device')}] Logcat 系统异常："
            f"{record.get('label', record.get('tag', '未知'))}"
            f"（{record.get('time', '')}）")
