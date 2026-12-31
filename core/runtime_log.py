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

本模块把「运行过程中发生了什么」按统一格式记进两处：

  1. **进程内存的环形缓冲**（``_MEM``，最近 ``_MAX_RECORDS`` 行）——设置页
     「查看日志」直接读它，界面内即可复制发回，无需找文件；
  2. **按天切分的日志文件**——优先写到程序目录下的 ``logs/``
     （``runtime-YYYY-MM-DD.log``），现场排障时打开运行目录就能看到；
     程序目录不可写（Program Files / 只读分发）时回退用户目录
     （Windows 为 ``%LOCALAPPDATA%\\ADBDeviceCommander\\logs``）。每天一个
     文件，单文件写满再切分，只保留最近 ``_KEEP_DAYS`` 个文件。这是「程序
     卡在启动页 / 运行中异常退出」这类事后才反馈的问题的唯一证据：内存缓冲
     随进程消失，而文件留得下来。

程序目录旁的日志既方便用户直接找到，也不影响只读安装场景——写不进去就退回
用户目录。崩溃兜底仍由 main.py 的 ``crash_*.log`` 负责。

设计约束（很重要，改动时别破坏）：

  1. **绝不因为记日志而让程序崩掉或变慢**。初始化、格式化一律吞异常；
     格式化失败的那条直接丢弃，绝不影响业务。
  2. **绝不把凭据写进日志**。PAT / token / password / Authorization 等字段值
     一律打码；所有字段值截断到固定长度（避免 base64 文件、整段命令刷屏）。
     虽然只存内存，但用户会把日志原文复制发出去，脱敏标准与落盘时代完全一致。
  3. **幂等**。多次 setup（源码运行 + 单测 + pywebview 重载）不会重复挂 handler，
     也不会把上一份缓冲清掉（setup 只在首次初始化时清空）。
  4. **只依赖 core.longpath 这个叶子模块**。放在 core/ 最底层，main.py 可以在
     import backend/core 业务模块之前就调用它；反过来不 import 它会造成循环依赖。
     日志文件同样可能落在超长目录（用户目录被重定向到深路径），写盘必须走
     `long_path()`，否则 Windows 上会静默丢日志。

对外 API
--------
``setup()``        初始化（重复调用安全）；返回日志目录（无文件日志时为 None）。
``log_dir()``      日志落盘目录（不改配置即可用；ADBDC_LOG_DIR 可覆盖）。
``current_file()`` 当前正在写的日志文件绝对路径（界面展示用）。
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

from core.longpath import long_path, path_isdir

_LOG_LEVEL_ENV = "ADBDC_LOG_LEVEL"
_LOG_DIR_ENV = "ADBDC_LOG_DIR"   # 覆盖落盘目录（测试 / 排障时指向别处）
_MAX_RECORDS = 2000              # 环形缓冲行数上限：够还原「出问题前在做什么」，
_FIELD_LIMIT = 240               # 单字段值上限：命令回显 / base64 不能刷屏
# 落盘预算（第 76 轮收紧：最坏占用 7×32MB=224MB → 5×8MB=40MB）。
# 典型一次使用一天只有几百 KB（实测 2953 行≈367KB），8MB/片足够装下一整天的
# 重日志；真写满 8MB 说明当天发生了大量重试/异常，此时切片 + 只留 5 份，
# 既保住「最近几轮现场」又把磁盘占用压在 40MB 以内。
_KEEP_DAYS = 5                   # 日志文件保留个数（按天，含当天切片）
_MAX_FILE_BYTES = 8 << 20        # 单个日志文件上限：一天写满 8MB 就切下一片
_SESSION = uuid.uuid4().hex[:8]  # 同一次运行一个短 id，方便对齐多次启动的日志

# 进程内共享的环形缓冲：deque 只在尾部 append / 头部淘汰，单条 append 在
# CPython 里是原子的，多线程写无需额外加锁；读取端拿的是快照列表。
_MEM = deque(maxlen=_MAX_RECORDS)

_INIT_LOCK = threading.Lock()
_logger = None
_file_handler = None


# ---------------------------------------------------------------------------
# 脱敏：先看「字段赋值」再看「已知令牌前缀」，顺序不能反——先截断会把长 token
# 的结尾切掉，导致前缀正则匹配不上，反而把前半段明文写进日志。
# ---------------------------------------------------------------------------
_SECRET_ASSIGN = re.compile(
    r"""(?ix)
    ([\"']?)
    (
      [A-Za-z0-9_-]*?(?:token|secret|password|passwd|pwd|api[_-]?key)
      | (?<![A-Za-z0-9_])pat(?![A-Za-z0-9_])
      | authorization | cookie
    )
    \1
    (\s*[:=]\s*)
    (?:
      ([\"'])((?:\\.|(?!\4)[^\\])*)\4
      |
      ([^\s,;\"'|]+)
    )
    """,
)
# 值本身是多段（`Authorization: Basic xxx`、`Cookie: a=b; c=d`）时，按 key=value
# 只打掉第一段会留下后半截凭据。这类头部整段打码，直到行尾或日志字段分隔符 `|`。
_AUTH_LINE = re.compile(
    r"(?i)\b(authorization|proxy-authorization|cookie|set-cookie|x-api-key)"
    r"\s*:\s*[^\r\n|]+")
_GHP_TOKEN = re.compile(r"\bghp_[A-Za-z0-9]{20,}")
_GHU_TOKEN = re.compile(r"\bghu_[A-Za-z0-9]{20,}")
_GITHUB_PAT = re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+")
# 字段名本身就是凭据（如 event(..., password=xxx)）：redact() 只处理「文本里
# 出现的 key=value」，单独一个值 "hunter2" 看不出是密码，必须按键名兜住。
# 用「分词边界」而不是 match：access_token / client_secret 这类复合名要能命中，
# 但 path / compatible 里的 "pat" 不能误伤。
_SECRET_KEY = re.compile(
    r"(?i)(^|[_-])(token|secret|password|passwd|pwd|pat|api[_-]?key|"
    r"authorization|cookie)($|[_-])")
_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")


def _is_secret_key(key):
    """字段名是否属于凭据（支持 accessToken / dbPassword 这类 camelCase）。"""
    s = str(key or "").strip().strip("\"'")
    s = _CAMEL_RE.sub(r"\1_\2", s)
    return bool(_SECRET_KEY.search(s))


def _mask_assignment(match):
    """字段赋值打码；已打码过的 Bearer 保留上下文，不重复叠 ***。"""
    q1, key, sep, q2, quoted_val, plain_val = match.groups()
    val = quoted_val if quoted_val is not None else plain_val
    if val in ("***", "Bearer", "bearer"):
        return match.group(0)
    if val and val.lower().startswith("bearer"):
        masked = "Bearer ***"
    else:
        masked = "***"
    if quoted_val is not None:
        return q1 + key + q1 + sep + q2 + masked + q2
    return q1 + key + q1 + sep + masked


def _mask_auth_line(match):
    name = match.group(1)
    # Bearer 保留协议名，其余（Basic / token / Cookie 值）整段打码
    if "bearer" in match.group(0).lower():
        return name + ": Bearer ***"
    return name + ": ***"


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
    # 整行凭据头先打码：Basic / token / Cookie 这类值有多段，按 key=value
    # 只会打掉第一段，后半截仍是明文。
    text = _AUTH_LINE.sub(_mask_auth_line, text)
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
    """把格式化后的日志行追加进进程内环形缓冲（_MEM）。"""

    def emit(self, record):
        try:
            _MEM.append(self.format(record))
        except Exception:  # noqa: BLE001, S110  单条格式化失败直接丢弃
            pass


_THIRD_PARTY_LOGGERS = ("pywebview",)


def _attach_third_party(handler, level):
    """把 pywebview 自己的日志接进运行日志。

    pywebview 在桥接注入失败时只把 traceback 写到它自己的 logger：源码运行时
    控制台还能看到，--windowed 打包后彻底丢失。而「启动页一直转圈」恰恰要靠
    这段堆栈判断是 js_api 反射失败，还是 finish.js（window.pywebview.api 的
    创建脚本）执行失败。handler 为 None（未落盘）时什么都不做。
    """
    if handler is None:
        return
    with contextlib.suppress(Exception):
        handler.addFilter(_SessionFilter())   # 第三方记录没有 session 字段
    for name in _THIRD_PARTY_LOGGERS:
        with contextlib.suppress(Exception):
            lg = logging.getLogger(name)
            lg.setLevel(min(level, logging.DEBUG))
            if handler not in lg.handlers:
                lg.addHandler(handler)


def _program_dir():
    """程序自身所在目录（exe 旁目录 / 开发态项目根）。

    不 import core.constants：runtime_log 是最底层模块，main.py 在导入业务模块
    之前就要调用 setup()，反向依赖会形成循环；这里用与 program_dir() 相同的规则
    （含 ADCDC_PROGRAM_DIR：两段式启动器用它把「分发目录」传给内层程序，
    日志要和 config.json 落在同一处，而不是运行时缓存目录）。
    """
    override = (os.environ.get("ADCDC_PROGRAM_DIR") or "").strip()
    if override and path_isdir(override):
        return os.path.abspath(override)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _user_log_dir():
    """用户目录下的日志目录（程序目录不可写时的回退）。"""
    if sys.platform.startswith("win"):
        base = (os.environ.get("LOCALAPPDATA") or "").strip() \
            or os.path.expanduser("~")
        return os.path.join(base, "ADBDeviceCommander", "logs")
    base = (os.environ.get("XDG_STATE_HOME") or "").strip() \
        or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "adbdc", "logs")


def log_dir():
    """运行日志的落盘目录：优先程序目录下的 ``logs/``，不可写时回退用户目录。

    放程序目录旁是现场排障的直接诉求：用户打开运行目录就能看到今天的日志，
    不必再去 %LOCALAPPDATA% 里翻。Program Files / 只读分发等场景下建目录会
    失败，此时仍回退用户目录，写日志本身绝不拖垮程序。环境变量
    ``ADBDC_LOG_DIR`` 优先级最高（单测隔离 / 现场临时改目录用）。
    """
    override = (os.environ.get(_LOG_DIR_ENV) or "").strip()
    if override:
        return override
    for d in (os.path.join(_program_dir(), "logs"), _user_log_dir()):
        try:
            os.makedirs(long_path(d), exist_ok=True)
            return d
        except Exception:  # noqa: BLE001  该目录不可用，换下一个
            continue
    # 两个目录都建不出来：返回用户目录，由 _open_file_handler 继续回退临时目录。
    return _user_log_dir()


class _DailyFileHandler(logging.Handler):
    """按天分文件、单文件超限再切片的日志 handler。

    文件名 ``runtime-YYYY-MM-DD.log``；同一天超过 ``max_bytes`` 后切出
    ``runtime-YYYY-MM-DD-2.log``、``-3``…，切片序号写在文件名里。
    启动 / 每次切片时清理旧文件，只保留最近 ``keep`` 个（含切片），
    因此磁盘占用上限 ≈ ``keep`` × ``max_bytes``。

    为什么不直接用 ``TimedRotatingFileHandler``：它不支持「同一天写满再切」
    （``maxBytes`` 与 ``when`` 互斥），且跨天后是改名旧文件而不是直接写新
    文件——改名在 Windows 上碰到目标已存在会失败，反而把日志写丢。
    """

    def __init__(self, directory, keep=_KEEP_DAYS,
                 max_bytes=_MAX_FILE_BYTES):
        super().__init__()
        self._dir = directory
        self._keep = max(1, int(keep))
        self._max = max(64 << 10, int(max_bytes))
        self._stream = None
        self._day = ""
        self._part = 1
        self._size = 0
        self._path = ""
        self._ensure_open()

    @property
    def current_path(self):
        return self._path

    @staticmethod
    def _today():
        return time.strftime("%Y-%m-%d")

    def _part_path(self, day, part):
        name = (f"runtime-{day}.log" if part <= 1
                else f"runtime-{day}-{part}.log")
        return os.path.join(self._dir, name)

    def _ensure_open(self):
        """确保 stream 指向「今天」的文件；跨天 / 首次 / 打开失败都走这里。"""
        day = self._today()
        if self._stream is not None and day == self._day:
            return True
        self._close_stream()
        self._day = day
        self._part = 1
        return self._open_from(self._part)

    def _open_from(self, start_part):
        """从 start_part 起找一个「未写满」的文件打开，成功返回 True。"""
        for part in range(max(1, start_part), max(1, start_part) + 100):
            path = self._part_path(self._day, part)
            stream = None
            try:
                os.makedirs(long_path(self._dir), exist_ok=True)
                stream = open(long_path(path), "a", encoding="utf-8",
                              errors="backslashreplace")
                size = stream.tell()
            except OSError:
                if stream is not None:
                    with contextlib.suppress(Exception):
                        stream.close()
                return False
            if size >= self._max:
                with contextlib.suppress(Exception):
                    stream.close()
                continue
            self._stream = stream
            self._part = part
            self._size = size
            self._path = path
            self._prune()
            return True
        return False

    def _close_stream(self):
        if self._stream is not None:
            with contextlib.suppress(Exception):
                self._stream.flush()
                self._stream.close()
            self._stream = None

    def _prune(self):
        """只保留最近 keep 个日志文件（按修改时间），删不掉就跳过。"""
        try:
            names = [n for n in os.listdir(long_path(self._dir))
                     if n.startswith("runtime-") and n.endswith(".log")]
            if len(names) <= self._keep:
                return
            paths = []
            for n in names:
                p = os.path.join(self._dir, n)
                with contextlib.suppress(OSError):
                    paths.append((os.path.getmtime(long_path(p)), p))
            paths.sort()
            for _, p in paths[:max(0, len(paths) - self._keep)]:
                with contextlib.suppress(OSError):
                    os.remove(long_path(p))
        except OSError:
            pass

    def emit(self, record):
        try:
            if not self._ensure_open():
                return
            msg = self.format(record) + "\n"
            size = len(msg.encode("utf-8", "backslashreplace"))
            if self._size + size > self._max:
                self._close_stream()
                self._part += 1
                if not self._open_from(self._part):
                    return
            self._stream.write(msg)
            self._stream.flush()
            self._size += size
        except Exception:  # noqa: BLE001, S110  写日志失败绝不能把业务搞崩
            pass

    def flush(self):
        if self._stream is not None:
            with contextlib.suppress(Exception):
                self._stream.flush()

    def close(self):
        self._close_stream()
        super().close()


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


def setup(level=None, stderr=True, log_file=True, keep=_KEEP_DAYS):
    """初始化运行日志（内存环形缓冲 + 按天切分的日志文件），重复调用安全。

    ``stderr`` 默认 True：源码运行时控制台能看到同样的内容；--windowed 打包
    没有控制台，写入 stderr 的句柄无效但 logging 会吞掉，不影响其它出口。

    ``log_file=False`` 只保留内存缓冲（单测里不需要落盘时用）。
    返回日志目录；文件日志不可用（目录建不出来）时返回 None。
    """
    global _logger, _file_handler
    with _INIT_LOCK:
        if _logger is not None:
            return (_file_handler._dir if _file_handler is not None else None)
        lv = level if isinstance(level, int) else _level_from_env()
        logger = logging.getLogger("adbdc.runtime")
        # logger 自身放到最宽，可见范围交给各 handler 的 level 决定：
        # 内存 / 终端按 lv，文件按 lv —— 这样调 ADBDC_LOG_LEVEL=DEBUG 时
        # 只影响输出通道，不需要重建 logger。
        logger.setLevel(min(lv, logging.DEBUG))
        logger.propagate = False  # 不冒泡到 root，避免第三方库basicConfig改级别
        logger.addFilter(_SessionFilter())
        fmt = logging.Formatter(
            "%(asctime)s %(levelname)-5s [%(session)s/%(threadName)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S")
        # 首次初始化才清空缓冲：单测 / pywebview 重载反复 setup 时保留现场。
        _MEM.clear()
        handler = _MemoryHandler()
        handler.setLevel(lv)
        handler.setFormatter(fmt)
        logger.addHandler(handler)

        log_path = ""
        if log_file:
            fh = _open_file_handler(fmt, lv, keep)
            if fh is not None:
                _file_handler = fh
                log_path = fh.current_path
                logger.addHandler(fh)

        if stderr:
            try:
                sh = logging.StreamHandler(sys.stderr)
                sh.setLevel(lv)
                sh.setFormatter(fmt)
                logger.addHandler(sh)
            except Exception:  # noqa: BLE001, S110  没有 stderr 时静默跳过
                pass
        _attach_third_party(_file_handler, lv)
        _logger = logger
        event("runtime", "started", mode=("memory+file" if log_path else "memory"),
              session=_SESSION, pid=os.getpid(), platform=sys.platform,
              frozen=bool(getattr(sys, "frozen", False)),
              max_records=_MAX_RECORDS, log_file=log_path or "",
              level=logging.getLevelName(lv))
        return _file_handler._dir if _file_handler is not None else None


def _open_file_handler(fmt, level, keep):
    """建按天切分的文件 handler：首选目录不可写时回退临时目录，再不行就放弃。

    文件日志是排障刚需（内存缓冲随进程消失），所以这里多做一次回退；
    仍失败也绝不抛，只是退化成「仅内存」模式，业务完全不受影响。
    """
    candidates = [log_dir()]
    with contextlib.suppress(Exception):
        import tempfile
        candidates.append(os.path.join(tempfile.gettempdir(),
                                       "ADBDeviceCommander-logs"))
    for d in candidates:
        try:
            os.makedirs(long_path(d), exist_ok=True)
            fh = _DailyFileHandler(d, keep=keep)
        except Exception:  # noqa: BLE001  该目录不可用，换下一个
            continue
        # 构造期 OSError 被 handler 内部吞掉了（写日志不能抛），所以必须看
        # 它有没有真的打开文件；否则会把一个永远写不进去的 handler 挂上去，
        # 「回退临时目录」也永远不会发生。
        if not fh.current_path:
            fh.close()
            continue
        fh.setLevel(level)
        fh.setFormatter(fmt)
        return fh
    return None


def current_file():
    """当前正在写的日志文件绝对路径（还没写盘 / 未初始化时为空串）。"""
    fh = _file_handler
    return (fh.current_path if fh is not None else "") or ""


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
    """拼 ``key=value`` 字段串；键名也过一遍脱敏，防调用方把 token 当 key。

    键名命中凭据名单（password / token …）时值整段打码：值单独看只是
    ``hunter2`` 这样的普通文本，靠 redact 的正则识别不出来。
    """
    parts = []
    for k, v in fields.items():
        if v is None:
            continue
        key_text = redact(k, 64)
        if _is_secret_key(k):
            parts.append(f"{key_text}=***")
        else:
            parts.append(f"{key_text}={redact(v)}")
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
    global _logger, _file_handler
    with _INIT_LOCK:
        if _file_handler is not None:
            # 从 pywebview 等第三方 logger 上摘掉共享的文件 handler：
            # 不摘的话下次 setup 会挂新 handler，旧（已关闭）的还留在原地。
            for name in _THIRD_PARTY_LOGGERS:
                with contextlib.suppress(Exception):
                    logging.getLogger(name).removeHandler(_file_handler)
        if _logger is not None:
            event("runtime", "stopped",
                  mode=("memory+file" if _file_handler is not None else "memory"),
                  buffered=len(_MEM))
            for h in list(_logger.handlers):
                with contextlib.suppress(Exception):
                    h.flush()
                with contextlib.suppress(Exception):
                    h.close()
                _logger.removeHandler(h)
        _logger = None
        _file_handler = None
