"""
core.runtime_log —— 运行期细粒度日志（排查用户现场问题的统一入口）
====================================================================

为什么需要这一层
----------------
程序此前只有两类日志：``crash_*.log``（未捕获异常）与临时目录下的
``adbdc_boot_timing.log``（启动分段）。它们只能回答「崩在哪一步」「启动慢在哪一段」，
回答不了使用过程中最常见的问题：
  * 用户点了按钮，界面只给一句「失败」，原因被 ``except`` 吞了；
  * 录屏 / 抓包 / 下载中途断了，事后只知道「没成功」，不知道哪一步、什么参数；
  * 前端 JS 抛错，WebView2 控制台无人可见，界面只是「点着没反应」。

本模块把「运行过程中发生了什么」按统一格式记录在**进程内存的环形缓冲**里
（不再在程序目录旁生成 ``logs/`` 目录、不写任何日志文件——用户反馈程序目录
旁多出一个 logs 文件夹观感差，且日志本质是临时排障数据，程序关闭即随进程
消失；崩溃兜底仍由 main.py 的 ``crash_*.log`` 负责，与本模块无关）。
用户在「设置 → 配置 → 运行日志」点「查看日志」即可把缓冲内容读出来复制发回。

设计约束（很重要，改动时别破坏）：

  1. **绝不因为记日志而让程序崩掉或变慢**。初始化、格式化一律吞异常；
     格式化失败的那条直接丢弃，绝不影响业务。
  2. **绝不把凭据写进日志**。PAT / token / password / Authorization 等字段值
     一律打码；所有字段值截断到固定长度（避免 base64 文件、整段命令刷屏）。
     虽然只存内存，但用户会把日志原文复制发出去，脱敏标准与落盘时代完全一致。
  3. **幂等**。多次 setup（源码运行 + 单测 + pywebview 重载）不会重复挂 handler，
     也不会把上一份缓冲清掉（setup 只在首次初始化时清空）。
  4. **不依赖本项目其它模块**。放在 core/ 最底层，main.py 可以在 import
     backend/core 业务模块之前就调用它；反过来不 import 它会造成循环依赖。

对外 API
--------
``setup()``        初始化（重复调用安全）；不再返回文件路径（返回 None）。
``recent(limit)``  读取环形缓冲里最近的日志行（默认全部，旧→新）。
``count()``        当前缓冲里的行数。
``event()``        记一条结构化事件：``scope.action | key=value ...``。
``error()``        记异常（含 traceback），用于 catch 块。
``timed()``        上下文管理器，自动记开始 / 结束 / 耗时 / 异常。
``redact()``       脱敏 + 截断，供其它模块拼字段值时复用。
"""
import contextlib
import logging
import os
import re
import sys
import threading
import time
import uuid
from collections import deque

_LOG_LEVEL_ENV = "ADBDC_LOG_LEVEL"
_MAX_RECORDS = 2000              # 环形缓冲行数上限：够还原「出问题前在做什么」，
_FIELD_LIMIT = 240               # 单字段值上限：命令回显 / base64 不能刷屏
_SESSION = uuid.uuid4().hex[:8]  # 同一次运行一个短 id，方便对齐多次启动的日志

# 进程内共享的环形缓冲：deque 只在尾部 append / 头部淘汰，单条 append 在
# CPython 里是原子的，多线程写无需额外加锁；读取端拿的是快照列表。
_MEM = deque(maxlen=_MAX_RECORDS)

_INIT_LOCK = threading.Lock()
_logger = None


# ---------------------------------------------------------------------------
# 脱敏：先看「字段赋值」再看「已知令牌前缀」，顺序不能反——先截断会把长 token
# 的结尾切掉，导致前缀正则匹配不上，反而把前半段明文写进日志。
# ---------------------------------------------------------------------------
_SECRET_ASSIGN = re.compile(
    r"(?i)\b(token|pat|password|passwd|pwd|secret|api[_-]?key|authorization)"
    r"(\s*[:=]\s*)([^\s,;]+)",
)
_GHP_TOKEN = re.compile(r"\bghp_[A-Za-z0-9]{20,}")
_GHU_TOKEN = re.compile(r"\bghu_[A-Za-z0-9]{20,}")
_GITHUB_PAT = re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+")


def _mask_assignment(match):
    """字段赋值打码；已打码过的 Bearer 保留上下文，不重复叠 ***。"""
    key, sep, val = match.group(1), match.group(2), match.group(3)
    if val in ("***", "Bearer", "bearer"):
        return match.group(0)
    if val.lower().startswith("bearer"):
        return key + sep + "Bearer ***"
    return key + sep + "***"


def redact(value, limit=_FIELD_LIMIT):
    """把任意值转成适合写日志的安全文本：脱敏 + 截断 + 换行归一。

    注意：这里故意不识别 Windows 用户名 / 磁盘目录 —— 路径是排查现场问题的
    关键信息（用户到底把文件存到哪了），打码路径等于废掉一半日志。只打码
    「看起来就是凭据」的内容。
    """
    try:
        text = str(value)
    except Exception:  # noqa: BLE001  日志里连 __str__ 都可能炸，必须兜住
        text = "<unprintable {}>".format(type(value).__name__)
    # Bearer 必须先于字段赋值：否则 "Authorization: Bearer xxx" 会先被
    # 赋值规则截成 "Authorization: ***"，丢掉 Bearer 这个上下文。
    text = _BEARER.sub("Bearer ***", text)
    text = _SECRET_ASSIGN.sub(_mask_assignment, text)
    text = _GITHUB_PAT.sub("github_pat_***", text)
    text = _GHP_TOKEN.sub("ghp_***", text)
    text = _GHU_TOKEN.sub("ghu_***", text)
    text = text.replace("\r", "\\r").replace("\n", "\\n")
    if limit and len(text) > limit:
        text = text[:limit] + f"...<截断 {len(text) - limit} 字符>"
    return text


class _SessionFilter(logging.Filter):
    """给每条记录注入会话短 id（Formatter 里的 %(session)s 靠它）。"""

    def filter(self, record):
        record.session = _SESSION
        return True


class _MemoryHandler(logging.Handler):
    """把格式化后的日志行追加进进程内环形缓冲（_MEM），永不写盘。"""

    def emit(self, record):
        try:
            _MEM.append(self.format(record))
        except Exception:  # noqa: BLE001, S110  单条格式化失败直接丢弃
            pass


def _level_from_env(default=logging.INFO):
    raw = (os.environ.get(_LOG_LEVEL_ENV) or "").strip().upper()
    return {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARN": logging.WARNING,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }.get(raw, default)


def setup(level=None, stderr=True):
    """初始化运行日志（内存环形缓冲），重复调用安全。

    ``stderr`` 默认 True：源码运行时控制台能看到同样的内容；--windowed 打包
    没有控制台，写入 stderr 的句柄无效但 logging 会吞掉，不影响内存缓冲。
    """
    global _logger
    with _INIT_LOCK:
        if _logger is not None:
            return None
        logger = logging.getLogger("adbdc.runtime")
        logger.setLevel(level if isinstance(level, int) else _level_from_env())
        logger.propagate = False  # 不冒泡到 root，避免第三方库basicConfig改级别
        logger.addFilter(_SessionFilter())
        fmt = logging.Formatter(
            "%(asctime)s %(levelname)-5s [%(session)s/%(threadName)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S")
        # 首次初始化才清空缓冲：单测 / pywebview 重载反复 setup 时保留现场。
        _MEM.clear()
        handler = _MemoryHandler()
        handler.setFormatter(fmt)
        logger.addHandler(handler)
        if stderr:
            try:
                sh = logging.StreamHandler(sys.stderr)
                sh.setFormatter(fmt)
                logger.addHandler(sh)
            except Exception:  # noqa: BLE001, S110  没有 stderr 时静默跳过
                pass
        _logger = logger
        event("runtime", "started", mode="memory",
              session=_SESSION, pid=os.getpid(), platform=sys.platform,
              frozen=bool(getattr(sys, "frozen", False)),
              max_records=_MAX_RECORDS,
              level=logging.getLevelName(logger.level))
        return None


def recent(limit=None):
    """读取环形缓冲里最近的日志行（旧→新），最多 ``limit`` 行；未初始化为空。"""
    with _INIT_LOCK:
        lines = list(_MEM)
    if limit is not None and limit >= 0:
        lines = lines[-limit:] if limit else []
    return lines


def count():
    """当前缓冲里的日志行数。"""
    with _INIT_LOCK:
        return len(_MEM)


def _fields_text(fields):
    """拼 ``key=value`` 字段串；键名也过一遍脱敏，防调用方把 token 当 key。"""
    parts = []
    for k, v in fields.items():
        if v is None:
            continue
        parts.append(f"{redact(k, 64)}={redact(v)}")
    return " ".join(parts)


def event(scope, action, level=logging.INFO, **fields):
    """记一条结构化事件。scope/action 用点号分隔便于检索，如 ``record.start``。

    ``level`` 可传 ``logging.WARNING`` 等整数，也可传 ``"warn"/"error"`` 字符串。
    """
    if _logger is None:
        setup()
    if _logger is None:
        return
    if isinstance(level, str):
        level = {
            "DEBUG": logging.DEBUG, "INFO": logging.INFO,
            "WARN": logging.WARNING, "WARNING": logging.WARNING,
            "ERROR": logging.ERROR, "CRITICAL": logging.CRITICAL,
        }.get(level.upper(), logging.INFO)
    try:
        tail = _fields_text(fields)
        _logger.log(level, "%s.%s%s", scope, action, (" | " + tail) if tail else "")
    except Exception:  # noqa: BLE001, S110  日志自身永远不能把业务抛崩
        pass


def _exc_text(exc):
    """格式化 traceback 并**整体脱敏**后返回。

    不能直接用 ``exc_info=`` 交给 logging：那样 traceback 原文会绕过 redact
    进入缓冲，而异常消息里带 token / password 是现场最常见的情况之一（例如
    更新接口把带签名的 URL 塞进 HTTPError）。这里先把整段文本红掉再当普通
    消息写，代价是日志行前缀只出现在首行，可读性完全够用。
    """
    try:
        import io
        import traceback
        buf = io.StringIO()
        traceback.print_exception(type(exc), exc, exc.__traceback__, file=buf)
        # redact 会把换行转义成字面 \n 防止单行字段串被撑散；traceback 是
        # 有意的多行文本，这里再还原回来，否则堆栈全挤在一行没法读。
        text = redact(buf.getvalue(), limit=0).replace("\\n", "\n").rstrip()
    except Exception:  # noqa: BLE001
        text = redact("{}: {}".format(type(exc).__name__, exc), limit=0)
    if len(text) > 4000:
        text = text[:4000] + "\n...<traceback 截断>"
    return text


def error(scope, exc, **fields):
    """在 ``except`` 块里调用：记异常类型 / 消息 / traceback + 上下文字段。"""
    if _logger is None:
        setup()
    if _logger is None:
        return
    try:
        tail = _fields_text(fields)
        _logger.error(
            "%s.error | %s: %s%s\n%s", scope, type(exc).__name__,
            redact(exc, limit=0),
            (" | " + tail) if tail else "", _exc_text(exc))
    except Exception:  # noqa: BLE001, S110  写日志失败不能影响业务
        pass


class timed:
    """上下文管理器：自动记 ``*.begin`` / ``*.done`` / ``*.error`` 与耗时。

    用法::

        with timed("record", "stop", serial=serial):
            ... 可能抛异常的业务 ...

    成功 / 失败都只多两行日志，耗时用毫秒，方便对「这里卡了 6 秒」一眼定性。
    """

    def __init__(self, scope, action, level=logging.INFO, **fields):
        self.scope = scope
        self.action = action
        self.level = level
        self.fields = fields
        self._t0 = 0.0

    def __enter__(self):
        self._t0 = time.perf_counter()
        event(self.scope, self.action + ".begin", self.level, **self.fields)
        return self

    def __exit__(self, exc_type, exc, tb):
        ms = (time.perf_counter() - self._t0) * 1000
        if exc is not None:
            error(self.scope, exc, action=self.action, ms=round(ms, 1),
                  **self.fields)
        else:
            event(self.scope, self.action + ".done", self.level,
                  ms=round(ms, 1), **self.fields)
        return False  # 不吞异常，业务该怎么样还怎么样


def shutdown():
    """关闭 handler 并释放引用（进程退出 / 单测隔离用；正常退出可不调）。

    注意：不清空 _MEM —— shutdown 后 recent() 仍能读到最后的内容，
    方便测试断言与退出前的最后诊断。
    """
    global _logger
    with _INIT_LOCK:
        if _logger is not None:
            event("runtime", "stopped", mode="memory", buffered=len(_MEM))
            for h in list(_logger.handlers):
                with contextlib.suppress(Exception):
                    h.flush()
                with contextlib.suppress(Exception):
                    h.close()
                _logger.removeHandler(h)
        _logger = None
