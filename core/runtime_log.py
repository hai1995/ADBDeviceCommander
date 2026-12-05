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

本模块把「运行过程中发生了什么」按统一格式、统一位置落盘，配合 main.py 的崩溃
日志形成完整证据链。设计约束（很重要，改动时别破坏）：

  1. **绝不因为写日志而让程序崩掉或变慢**。初始化、写盘、轮转一律吞异常；
     文件不可写时退回系统临时目录，再不行就只留 stderr。
  2. **绝不把凭据写进日志**。PAT / token / password / Authorization 等字段值
     一律打码；所有字段值截断到固定长度（避免 base64 文件、整段命令刷屏）。
  3. **幂等**。多次 setup（源码运行 + 单测 + pywebview 重载）不会重复挂 handler，
     也不会把上一份日志截断。
  4. **不依赖本项目其它模块**。放在 core/ 最底层，main.py 可以在 import
     backend/core 业务模块之前就调用它；反过来不 import 它会造成循环依赖。

对外 API
--------
``setup()``        初始化，返回日志文件路径（失败返回 None）；重复调用安全。
``log_path()``     当前日志文件路径（没初始化成功返回 None）。
``event()``        记一条结构化事件：``scope.action | key=value ...``。
``error()``        记异常（含 traceback），用于 catch 块。
``timed()``        上下文管理器，自动记开始 / 结束 / 耗时 / 异常。
``redact()``       脱敏 + 截断，供其它模块拼字段值时复用。
"""
import contextlib
import logging
import logging.handlers
import os
import re
import sys
import threading
import time
import uuid

_LOG_LEVEL_ENV = "ADBDC_LOG_LEVEL"
_LOG_DIR_ENV = "ADBDC_LOG_DIR"
_LOG_DIR_NAME = "logs"
_LOG_FILE_NAME = "runtime.log"
_MAX_BYTES = 2 * 1024 * 1024     # 单文件 2 MiB：长时间挂着 logcat 也不会撑爆磁盘
_BACKUP_COUNT = 3                # 保留最近 3 份轮转日志，够还原「出问题前在做什么」
_FIELD_LIMIT = 240               # 单字段值上限：命令回显 / base64 不能刷屏
_SESSION = uuid.uuid4().hex[:8]  # 同一份日志里区分多次运行（重开程序不截断文件）

_INIT_LOCK = threading.Lock()
_logger = None
_path = None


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


def _candidate_dirs(log_dir=None):
    """日志目录候选，按优先级。程序目录可写时优先（方便用户整包发回）。"""
    out = []
    explicit = (str(log_dir).strip() if log_dir else "") or (
        os.environ.get(_LOG_DIR_ENV) or "").strip()
    if explicit:
        out.append(explicit)
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out.append(os.path.join(base, _LOG_DIR_NAME))
    import tempfile
    out.append(os.path.join(tempfile.gettempdir(), "adbdc_logs"))
    return out


def setup(log_dir=None, level=None, stderr=True):
    """初始化运行日志，返回文件路径；失败返回 None。重复调用安全。

    ``stderr`` 默认 True：源码运行时控制台能看到同样的内容；--windowed 打包
    没有控制台，写入 stderr 的句柄无效但 logging 会吞掉，不影响文件落盘。
    """
    global _logger, _path
    with _INIT_LOCK:
        if _logger is not None:
            return _path
        # 局部导入：core.longpath 是纯标准库、无副作用，但本模块刻意保持
        # 「只依赖标准库」以便 main.py 在任何业务模块之前就能初始化日志。
        # 程序装在深层目录（归档路径 / 长用户名）时 os.makedirs 与文件打开
        # 都要走 long_path，否则日志目录静默建不出来 —— 最需要日志时没日志。
        from core.longpath import long_path
        logger = logging.getLogger("adbdc.runtime")
        logger.setLevel(level if isinstance(level, int) else _level_from_env())
        logger.propagate = False  # 不冒泡到 root，避免第三方库basicConfig改级别
        logger.addFilter(_SessionFilter())
        fmt = logging.Formatter(
            "%(asctime)s %(levelname)-5s [%(session)s/%(threadName)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S")
        chosen = None
        for directory in _candidate_dirs(log_dir):
            try:
                os.makedirs(long_path(directory), exist_ok=True)
                candidate = os.path.join(directory, _LOG_FILE_NAME)
                handler = logging.handlers.RotatingFileHandler(
                    long_path(candidate), maxBytes=_MAX_BYTES,
                    backupCount=_BACKUP_COUNT,
                    encoding="utf-8", errors="backslashreplace")
                handler.setFormatter(fmt)
                logger.addHandler(handler)
                chosen = candidate
                break
            except Exception:  # noqa: BLE001  目录只读 / 磁盘满都继续试下一个候选
                continue
        if stderr:
            try:
                sh = logging.StreamHandler(sys.stderr)
                sh.setFormatter(fmt)
                logger.addHandler(sh)
            except Exception:  # noqa: BLE001, S110  没有 stderr 时静默跳过
                pass
        if not logger.handlers:
            return None
        _logger, _path = logger, chosen
        event("runtime", "started", path=chosen or "stderr-only",
              session=_SESSION, pid=os.getpid(), platform=sys.platform,
              frozen=bool(getattr(sys, "frozen", False)),
              level=logging.getLevelName(logger.level))
        return chosen


def log_path():
    """当前运行日志文件路径（没初始化成功返回 None）。"""
    return _path


def _fields_text(fields):
    """拼 ``key=value`` 字段串；键名也过一遍脱敏，防调用方把 token 当 key。"""
    parts = []
    for k, v in fields.items():
        if v is None:
            continue
        parts.append(f"{redact(k, 64)}={redact(v)}")
    return " ".join(parts)


def event(scope, action, level=logging.INFO, **fields):
    """记一条结构化事件。scope/action 用点号分隔便于 grep，如 ``record.start``。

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
    落盘，而异常消息里带 token / password 是现场最常见的情况之一（例如更新
    接口把带签名的 URL 塞进 HTTPError）。这里先把整段文本红掉再当普通消息写，
    代价是日志行前缀只出现在首行，可读性完全够用。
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
    """关闭 handler 并释放引用（进程退出 / 单测隔离用；正常退出可不调）。"""
    global _logger, _path
    with _INIT_LOCK:
        if _logger is not None:
            event("runtime", "stopped", path=_path or "stderr-only")
            for h in list(_logger.handlers):
                with contextlib.suppress(Exception):
                    h.flush()
                with contextlib.suppress(Exception):
                    h.close()
                _logger.removeHandler(h)
        _logger, _path = None, None
