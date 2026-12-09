"""
core.monkey_log —— Monkey 长时间运行的日志分段落盘（纯逻辑，不碰 adb）
=====================================================================
长时间 Monkey（尤其「只填时长跑几小时」）时，内存里只留尾部几百行远远不够：
一次崩溃可能在几小时前，等结束再导出早就丢了。本模块提供两块能力：

1. ``SegmentedWriter``：把每一行输出实时写盘，按「行数 / 字节数」双阈值自动
   切段（monkey.log.001 / .002 / …），单段有上限、总量无上限，永不因内存或
   单文件过大丢数据；
2. ``IncidentWriter``：逐行增量识别崩溃栈 / ANR，命中即写进独立的
   ``incidents.txt`` 并**每行 flush**，即使进程被强杀，已识别的崩溃栈也已落盘
   —— 这是「重要信息一定要保存」的核心保障。

模块只做字符串 / 文件处理，可被单测直接调用；目录由 backend 传入（复用其
默认保存目录与 long_path 约定）。所有文件名片段都用 ``safe_name`` 过滤，
设备序列号（含无线 ADB 的 `:`）不会变成非法路径。
"""
import os
import re

from core.longpath import long_path
from core.monkey_report import classify_line

# 崩溃 / ANR 头标记的唯一判定口径（classify_line）与报告提取、运行统计共用，
# 三处不再各写一份正则，避免口径漂移（monkey_report 不反向依赖本模块，无循环导入）。

# 默认每段上限：2000 行 / 2 MiB，先到者切段。真机 Monkey 每小时几百 MB 输出，
# 这个粒度既不会频繁建文件，单段也能被记事本直接打开。
DEFAULT_MAX_LINES = 2000
DEFAULT_MAX_BYTES = 2 * 1024 * 1024

_SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]+")

# 崩溃 / ANR 头标记判定复用 core.monkey_report.classify_line（见顶部导入），
# 本模块只保留「一段 incident 何时结束」的边界正则。
_BOUNDARY = re.compile(
    r"^\s*(//\s*(CRASH|NOT RESPONDING)\b"
    r"|//\s*Monkey finished"
    r"|Events injected:|Monkey finished"
    r"|\*\* Monkey aborted due to error)")


def safe_name(value):
    """把设备序列号 / 标签压成安全的文件名片段（只留字母数字 _ . -）。"""
    name = _SAFE_RE.sub("_", str(value or "")).strip("._-")
    return name or "device"


class SegmentedWriter:
    """按行数 / 字节数双阈值切段的文本写入器。

    ``write(line)`` 写一行（自动补换行）；达到任一阈值就关闭当前段、开新段。
    ``files`` 返回本次写入过的所有段路径（按段号顺序），供报告 / 界面展示。
    ``close()`` 关闭当前句柄。所有写入立即 flush，进程被杀也不丢已写行。
    """

    def __init__(self, directory, basename, max_lines=DEFAULT_MAX_LINES,
                 max_bytes=DEFAULT_MAX_BYTES):
        self.directory = directory
        self.basename = safe_name(basename)
        self.max_lines = max(1, int(max_lines))
        self.max_bytes = max(16, int(max_bytes))
        os.makedirs(long_path(directory), exist_ok=True)
        self._index = 0
        self._fh = None
        self._lines = 0
        self._bytes = 0
        self._files = []
        self._open_segment()

    def _open_segment(self):
        self._index += 1
        path = os.path.join(
            self.directory, f"{self.basename}.{self._index:03d}.log")
        # 每行 flush：长时间运行时即便被强杀，已写入的行也确实在磁盘上。
        # 写入走 long_path（Windows 长路径），但 files 里存原路径给用户看/进报告。
        self._fh = open(long_path(path), "a", encoding="utf-8", buffering=1)
        self._files.append(path)
        self._lines = 0
        self._bytes = 0

    def write(self, line):
        """写入一行文本；返回写入的段文件路径。"""
        text = str(line).rstrip("\r\n") + "\n"
        size = len(text.encode("utf-8", "replace"))
        if self._lines >= self.max_lines or self._bytes + size > self.max_bytes:
            self._fh.close()
            self._open_segment()
        self._fh.write(text)
        self._fh.flush()
        self._lines += 1
        self._bytes += size
        return self._files[-1]

    @property
    def files(self):
        return list(self._files)

    @property
    def current_file(self):
        return self._files[-1] if self._files else ""

    def close(self):
        if self._fh is not None:
            self._fh.close()
            self._fh = None


class IncidentWriter:
    """逐行增量抓取崩溃栈 / ANR，命中即写独立文件并每行 flush。

    ``feed(line)`` 每次喂一行：进入 incident 时写带时间戳的头，incident 内的行
    原样追加，遇边界结束一段。``close()`` 收尾未闭合的最后一段。
    ``incidents`` 为已捕获段数（每个崩溃 / ANR 头记一段）。
    """

    def __init__(self, path, max_lines=400):
        self.path = path
        os.makedirs(long_path(os.path.dirname(path) or "."), exist_ok=True)
        self._fh = open(long_path(path), "a", encoding="utf-8", buffering=1)
        self._in_incident = False
        self._incidents = 0
        self._kind = ""
        # 单段上限：`--ignore-crashes` 时崩溃块后没有边界行，若一直追加，
        # incidents.txt 会退化成近似全量日志（几小时可达数百 MB）。超过上限
        # 就写一行截断标记并闭合，等下一个崩溃 / 边界重新开始。
        self._max_lines = max(1, int(max_lines))
        self._written = 0
        self._truncated = False

    def feed(self, line):
        text = str(line)
        head = classify_line(text)
        if head:
            self._start(head, text)
            return True
        if self._in_incident:
            if _BOUNDARY.match(text):
                self._in_incident = False
                self._fh.write("\n")
                self._fh.flush()
            elif self._written >= self._max_lines:
                if not self._truncated:
                    self._fh.write("----- [truncated] -----\n")
                    self._fh.flush()
                    self._truncated = True
                self._in_incident = False
            else:
                self._fh.write(text.rstrip("\r\n") + "\n")
                self._fh.flush()
                self._written += 1
            return True
        return False

    def _start(self, kind, line):
        if self._in_incident:
            self._fh.write("\n")
        self._in_incident = True
        self._incidents += 1
        self._kind = kind
        self._written = 0
        self._truncated = False
        self._fh.write(f"----- [{kind}] #{self._incidents} -----\n")
        self._fh.write(line.rstrip("\r\n") + "\n")
        self._fh.flush()
        self._written = 1

    @property
    def incidents(self):
        return self._incidents

    def close(self):
        if self._in_incident:
            self._fh.write("\n")
            self._in_incident = False
        if self._fh is not None:
            self._fh.close()
            self._fh = None


def session_dir(base_dir, serial, stamp):
    """构造一次运行的会话目录名：<base>/monkey_<serial>_<stamp>/。"""
    return os.path.join(base_dir, f"monkey_{safe_name(serial)}_{safe_name(stamp)}")
