# -*- coding: utf-8 -*-
"""core.runtime_log —— 运行日志基础设施守卫测试。

重点守住四条不能退让的底线：
  1. 记日志永远不能把业务抛崩（__str__ 失败 / 格式化失败都要吞）；
  2. 凭据（token / password）不能进日志，连 traceback 里也不能；
  3. setup 幂等 + 内存环形缓冲始终可用；
  4. 文件日志按天分文件、单文件超限切片、只保留最近 N 个。
"""
import logging
import os

import pytest

from core import runtime_log as rl


@pytest.fixture(autouse=True)
def _isolated_log(tmp_path, monkeypatch):
    """每个用例独占一份日志状态与落盘目录，不污染其它测试的模块单例。"""
    monkeypatch.setenv("ADBDC_LOG_DIR", str(tmp_path / "logs"))
    rl.shutdown()
    yield
    rl.shutdown()


def _text():
    return "\n".join(rl.recent())


def test_setup_is_idempotent():
    rl.setup(stderr=False)
    rl.event("boot", "first")
    rl.setup(stderr=False)
    rl.event("boot", "second")
    # 只有一份内存 handler，不会重复初始化 / 清空缓冲
    mem_handlers = [h for h in rl._logger.handlers
                    if isinstance(h, rl._MemoryHandler)]
    assert len(mem_handlers) == 1
    lines = rl.recent()
    assert any("boot.first" in ln for ln in lines)
    assert any("boot.second" in ln for ln in lines)


def test_setup_writes_daily_log_file(tmp_path):
    """文件日志：写到 ADBDC_LOG_DIR 指定的目录，按天命名，内容与内存一致。"""
    log_dir = tmp_path / "logs"
    assert rl.setup(stderr=False) == str(log_dir)
    rl.event("io", "probe", path=str(tmp_path))
    rl.error("io", RuntimeError("x"))
    files = list(log_dir.glob("runtime-*.log"))
    assert len(files) == 1, "当天只应有一个日志文件: {}".format(files)
    assert files[0].name.startswith("runtime-") and files[0].name.endswith(".log")
    assert rl.current_file() == str(files[0])
    content = files[0].read_text(encoding="utf-8")
    assert "io.probe" in content
    assert "io.error" in content
    # 内存缓冲内容也在（两条通道互不影响）
    assert "io.probe" in _text()


def test_setup_without_file_keeps_memory_only(tmp_path):
    """log_file=False：只记内存，不创建任何文件（单测 / 无盘环境用）。"""
    log_dir = tmp_path / "logs"
    rl.setup(stderr=False, log_file=False)
    rl.event("io", "probe")
    assert not log_dir.exists()
    assert rl.current_file() == ""
    assert "io.probe" in _text()


def test_daily_file_rolls_over_by_size(tmp_path):
    """单文件写满即切片：序号进文件名，旧片仍在（可事后拼接）。"""
    d = tmp_path / "logs"
    fh = rl._DailyFileHandler(str(d), keep=50, max_bytes=64 << 10)
    fh.setFormatter(logging.Formatter("%(message)s"))
    rec = logging.LogRecord("t", logging.INFO, __file__, 1,
                            "x" * 1000, None, None)
    for _ in range(200):
        fh.emit(rec)
    fh.close()
    files = sorted(p.name for p in d.glob("runtime-*.log"))
    assert len(files) >= 2, "超过 64KB 后应切出第二个文件: {}".format(files)
    # 首片是不带序号的名字，后续片带 -2 / -3 …
    assert any(name.endswith("-2.log") for name in files)


def test_daily_file_prunes_old_files(tmp_path):
    """只保留最近 keep 个文件：更早的日志自动清理，磁盘占用有上限。"""
    d = tmp_path / "logs"
    d.mkdir()
    for i in range(1, 6):
        (d / "runtime-2020-01-0{}.log".format(i)).write_text("old", encoding="utf-8")
    import os
    for i in range(1, 6):
        os.utime(d / "runtime-2020-01-0{}.log".format(i), (1e9 + i, 1e9 + i))
    fh = rl._DailyFileHandler(str(d), keep=3)
    fh.setFormatter(logging.Formatter("%(message)s"))
    fh.emit(logging.LogRecord("t", logging.INFO, __file__, 1, "new", None, None))
    fh.close()
    files = sorted(p.name for p in d.glob("runtime-*.log"))
    assert len(files) == 3, "应只保留最近 3 个文件: {}".format(files)
    assert not (d / "runtime-2020-01-01.log").exists()


def test_default_retention_budget_is_tight():
    """默认落盘预算：最多 5 份 × 8MB = 40MB（第 76 轮收紧，原为 7×32MB=224MB）。

    日志是排障证据，但不能在用户磁盘上无上限堆积：这两个常量一改就会把
    「最坏占用」成倍放大，钉死预算防止以后悄悄涨回去。
    """
    assert rl._KEEP_DAYS == 5
    assert rl._MAX_FILE_BYTES == 8 << 20
    assert rl._KEEP_DAYS * rl._MAX_FILE_BYTES <= 40 << 20


def test_setup_falls_back_when_log_dir_unwritable(tmp_path, monkeypatch):
    """目录不可写（这里用「同名文件挡住目录」模拟）时必须换到临时目录。

    回归：handler 构造期的 OSError 被内部吞掉、返回一个永远写不进去的
    handler，导致回退逻辑从未生效——日志文件实际不存在，排障时「没有日志」。
    """
    blocker = tmp_path / "blocked"
    blocker.write_text("not a dir", encoding="utf-8")
    monkeypatch.setenv("ADBDC_LOG_DIR", str(blocker))
    d = rl.setup(stderr=False)
    assert d and d != str(blocker), "应回退到其它可写目录"
    path = rl.current_file()
    assert path and os.path.exists(path), "回退后必须真的能写文件"
    rl.event("io", "probe")
    assert "io.probe" in open(path, encoding="utf-8").read()
    with __import__("contextlib").suppress(OSError):
        os.remove(path)


def test_default_log_dir_prefers_program_dir(tmp_path, monkeypatch):
    """默认把日志放在程序目录的 logs/ 下——用户打开运行目录就能看到。

    回归：日志原先只写 %LOCALAPPDATA%，用户在「运行目录」里找不到日志，
    现场排障时以为程序根本没记日志。
    """
    monkeypatch.delenv("ADBDC_LOG_DIR", raising=False)
    monkeypatch.setattr(rl, "_program_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(rl, "_user_log_dir", lambda: str(tmp_path / "user"))

    d = rl.log_dir()

    assert d == str(tmp_path / "app" / "logs")
    assert os.path.isdir(d), "应实际创建程序目录下的 logs/"
    # setup 也走同一目录，且真的能写文件
    assert rl.setup(stderr=False) == d
    rl.event("io", "program-dir")
    path = rl.current_file()
    assert path.startswith(d) and os.path.exists(path)
    assert "io.program-dir" in open(path, encoding="utf-8").read()


def test_default_log_dir_falls_back_when_program_dir_unwritable(tmp_path,
                                                                monkeypatch):
    """程序目录不可写（Program Files / 只读分发）时回退用户目录，不炸启动。"""
    monkeypatch.delenv("ADBDC_LOG_DIR", raising=False)
    blocked = tmp_path / "app"
    blocked.write_text("not a dir", encoding="utf-8")
    monkeypatch.setattr(rl, "_program_dir", lambda: str(blocked))
    monkeypatch.setattr(rl, "_user_log_dir", lambda: str(tmp_path / "user"))

    assert rl.log_dir() == str(tmp_path / "user")
    assert rl.setup(stderr=False) == str(tmp_path / "user")


def test_captures_pywebview_logger(tmp_path, monkeypatch):
    """pywebview 自己的桥接注入异常必须进运行日志。

    现场「启动页一直转圈」的最后一块拼图：window.pywebview 有了、api 却没
    创建，pywebview 只把 traceback 写到自己的 logger；打包态没有控制台，
    不接进运行日志就永远查不到 finish.js 到底为什么失败。
    """
    monkeypatch.delenv("ADBDC_LOG_DIR", raising=False)
    monkeypatch.setattr(rl, "_program_dir", lambda: str(tmp_path / "app"))
    monkeypatch.setattr(rl, "_user_log_dir", lambda: str(tmp_path / "user"))
    assert rl.setup(stderr=False) == str(tmp_path / "app" / "logs")
    logging.getLogger("pywebview").error("finish.js failed: boom")
    text = open(rl.current_file(), encoding="utf-8").read()
    assert "finish.js failed: boom" in text


def test_setup_survives_unwritable_dir(tmp_path, monkeypatch):
    """目录完全写不了时 setup 不能抛：退回「仅内存」模式，业务照常。"""
    monkeypatch.setenv("ADBDC_LOG_DIR", str(tmp_path / "blocked"))

    def _boom(*a, **kw):
        raise OSError("denied")

    monkeypatch.setattr(rl.os, "makedirs", _boom)
    assert rl.setup(stderr=False) is None
    rl.event("io", "probe")
    assert "io.probe" in _text()


def test_event_records_structured_fields():
    rl.setup(stderr=False)
    rl.event("record", "start", level="WARNING", serial="abc:5555", count=3)
    text = _text()
    assert "WARNING" in text
    assert "record.start" in text
    assert "serial=abc:5555" in text
    assert "count=3" in text
    assert rl._SESSION in text


def test_recent_returns_snapshot_and_respects_limit():
    rl.setup(stderr=False)
    for i in range(10):
        rl.event("loop", "tick", i=i)
    all_lines = rl.recent()
    assert len(all_lines) >= 10
    tail = rl.recent(3)
    assert len(tail) == 3
    assert tail == all_lines[-3:]
    assert rl.recent(0) == []
    # 快照：外部改返回列表不影响缓冲
    all_lines.pop()
    assert len(rl.recent()) >= 10


def test_memory_ring_buffer_capacity(monkeypatch):
    """环形缓冲：超过上限时最旧的行被淘汰，新行保留。"""
    from collections import deque
    monkeypatch.setattr(rl, "_MEM", deque(maxlen=5))
    rl.setup(stderr=False)
    for i in range(8):
        rl.event("loop", "tick", i=i)
    lines = rl.recent()
    assert len(lines) == 5
    assert "i=7" in lines[-1]
    assert not any("i=0" in ln for ln in lines), "最旧的行应被淘汰"


def test_redact_masks_secrets_but_keeps_paths():
    assert rl.redact("password=hunter2") == "password=***"
    # 字段赋值已整体打码（看不到 ghp_ 前缀也算安全）；独立出现的令牌前缀
    # 则由专门的正则兜住。
    masked = rl.redact("token=ghp_" + "a" * 30)
    assert "token=***" == masked
    assert "ghp_***" in rl.redact("see ghp_" + "a" * 30)
    assert "github_pat_***" in rl.redact("github_pat_" + "b" * 30)
    assert "Bearer ***" in rl.redact("Authorization: Bearer abc.def")
    # 路径是排障关键信息，不能被误伤
    assert rl.redact(r"C:\Users\alice\Documents\out") == r"C:\Users\alice\Documents\out"


def test_event_masks_secret_named_fields():
    """字段名就是凭据时整段打码：password=hunter2 不能以明文落盘。"""
    rl.setup(stderr=False)
    rl.event("login", "try", password="hunter2", token="abc123", serial="S1")
    text = _text()
    assert "hunter2" not in text
    assert "abc123" not in text
    assert "password=***" in text
    assert "token=***" in text
    assert "serial=S1" in text, "非凭据字段保持原样"


def test_redact_masks_multitoken_credentials():
    """Authorization / Cookie 的值是多段时，必须整段打码。

    回归：按 key=value 只打掉第一段，`Authorization: Basic dXNlcjpwYXNz`
    会把 base64 凭据原样留下；`Cookie: a=b; c=d` 同理。
    """
    assert rl.redact("Authorization: Basic dXNlcjpwYXNzd29yZA==") == \
        "Authorization: ***"
    assert rl.redact("Authorization: token abcdef123456") == "Authorization: ***"
    assert rl.redact("Cookie: session=deadbeef; uid=7") == "Cookie: ***"
    # 日志字段分隔符后面的正常字段不能被一起吃掉
    out = rl.redact("Authorization: Bearer eyJhbGciOi.xx | ok=1")
    assert "ok=1" in out and "eyJhbGciOi" not in out


def test_redact_masks_json_style_and_suffixed_keys():
    """JSON 引号键、access_token / client_secret 这类复合键也要打码。"""
    out = rl.redact('{"password": "hunter2", "access_token": "abc123"}')
    assert "hunter2" not in out and "abc123" not in out
    assert '"password": "***"' in out
    assert rl.redact("access_token=abc123") == "access_token=***"
    assert rl.redact("client_secret=zzz") == "client_secret=***"
    # 不能误伤 path / compatible 里的 "pat"
    assert rl.redact("path=C:/Users/a") == "path=C:/Users/a"


def test_fields_text_masks_suffixed_secret_keys():
    text = rl._fields_text({"access_token": "abc", "client_secret": "zzz",
                            "path": "C:/x", "compatible": "yes"})
    assert "access_token=***" in text and "client_secret=***" in text
    assert "path=C:/x" in text and "compatible=yes" in text


def test_redact_masks_camelcase_and_quoted_values():
    """JS 常见 camelCase 键与带空格的引号值也必须整段打码。"""
    for raw, secret in (
        ("accessToken=abc123", "abc123"),
        ("refreshToken: r123", "r123"),
        ("dbPassword=p@ssw0rd", "p@ssw0rd"),
        ("clientSecret=zzz", "zzz"),
        ("password=\"hunter 2\"", "hunter 2"),
    ):
        out = rl.redact(raw)
        assert secret not in out, (raw, out)
    out = rl.redact('{"accessToken": "abc def", "path": "C:/x"}')
    assert "abc def" not in out and '"accessToken": "***"' in out
    assert "path" in out


def test_fields_text_masks_camelcase_secret_keys():
    text = rl._fields_text({"accessToken": "abc", "dbPassword": "p@ss",
                            "path": "C:/x", "compatible": "yes"})
    assert "abc" not in text and "p@ss" not in text
    assert "accessToken=***" in text and "dbPassword=***" in text
    assert "path=C:/x" in text and "compatible=yes" in text


def test_redact_truncates_long_values():
    out = rl.redact("x" * 1000, limit=40)
    assert len(out) < 80
    assert "截断" in out


def test_error_masks_traceback():
    rl.setup(stderr=False)
    try:
        raise ValueError("bad password=hunter2 ghp_" + "c" * 30)
    except ValueError as ex:
        rl.error("update", ex, host="github.com")
    text = _text()
    assert "update.error" in text
    assert "ValueError" in text
    assert "hunter2" not in text
    assert "cccc" not in text
    assert "Traceback" in text


def test_timed_logs_duration_without_swallowing_exception():
    rl.setup(stderr=False)
    with pytest.raises(ValueError):
        with rl.timed("diag", "collect", serial="s1"):
            raise ValueError("boom")
    text = _text()
    assert "diag.collect.begin" in text
    assert "diag.error" in text
    assert "ms=" in text


def test_event_accepts_string_level():
    rl.setup(stderr=False)
    rl.event("ui", "status", level="error", text="x")
    assert "ERROR" in _text()


def test_event_before_setup_initializes_in_memory():
    """业务模块可能在 main() 之前记日志（如 import 期异常）：必须自动初始化。"""
    rl.event("early", "boot")
    assert rl.count() > 0
    assert "early.boot" in _text()


def test_logger_level_from_env(monkeypatch):
    monkeypatch.setenv("ADBDC_LOG_LEVEL", "DEBUG")
    rl.setup(stderr=False)
    assert rl._logger.level == logging.DEBUG


def test_shutdown_keeps_recent_readable():
    rl.setup(stderr=False)
    rl.event("life", "cycle")
    n = rl.count()
    assert n > 0
    rl.shutdown()
    assert rl._logger is None
    # shutdown 不清缓冲（会多一条 runtime.stopped 收尾事件）：recent() 仍能
    # 读到最后内容，退出前后的现场不丢。
    assert rl.count() >= n
    assert "life.cycle" in _text()
    assert "runtime.stopped" in _text()


def test_open_from_closes_stream_on_tell_error(tmp_path, monkeypatch):
    """tell() 异常时不能把刚打开的日志文件句柄漏掉。"""
    class _BadStream:
        closed = False

        def tell(self):
            raise OSError("disk error")

        def close(self):
            self.closed = True

    bad = _BadStream()
    monkeypatch.setattr("builtins.open", lambda *a, **k: bad)
    h = rl._DailyFileHandler.__new__(rl._DailyFileHandler)
    h._dir = str(tmp_path)
    h._keep = 3
    h._max = 65536
    h._stream = None
    h._day = ""
    h._part = 1
    h._size = 0
    h._path = ""
    assert h._open_from(1) is False
    assert bad.closed, "tell() 失败后必须关闭 stream，避免句柄泄漏"
