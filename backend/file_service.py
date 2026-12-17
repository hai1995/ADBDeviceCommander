"""
backend.file_service —— 设备文件系统管理（基于 adb shell + pull/push）。

  * list_dir(serial, path)    执行 `ls -la`（兼容 GNU/Toybox），解析为条目
  * make_dir / touch / remove / rename / view / upload / download

调用方负责把结果经 bus 推送为 file 事件。本模块只做命令执行与解析。
"""
import collections
import contextlib
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid

from core import tmpfiles
from core.constants import (
    adb_kwargs,
    adb_popen_kwargs,
    parse_ls_output,
    posix_join,
    safe_name,
)
from core.longpath import (
    explain_long_path,
    is_too_long,
    long_path,
    path_getsize,
    path_isfile,
)


def _kill_proc(proc):
    """强杀 adb 子进程并 wait 回收（幂等，任何失败都不影响调用方）。

    kill() 只发信号，不 wait 的话进程表项/句柄要等 Popen 对象被 GC 才回收；
    Windows 上短期会积累僵尸进程与句柄。取消/超时/关窗批量取消三条路径统一
    走这里，保证"杀了就一定回收"。
    """
    with contextlib.suppress(Exception):
        if proc.poll() is None:
            proc.kill()
    with contextlib.suppress(Exception):
        proc.wait()


def shq(text) -> str:
    """把设备端路径安全包装成「单个」POSIX shell 参数。

    `adb shell` 会把剩余 argv 用空格拼成一条远端命令再交给设备端 sh 解析——
    路径若含空格 / 引号 / shell 元字符而不加包裹，就会被拆成多个参数
    （rm -rf / mv 时甚至可能误删相邻文件）。单引号包裹后远端 sh 视为一个
    整体参数；路径内含单引号时用 `'\\''` 转义（POSIX 标准做法）。
    """
    return "'" + str(text).replace("'", "'\\''") + "'"


def _ls_says_empty(text):
    """`ls -la` 的输出是否明确表示「空目录」（只有 `total 0` 这类汇总行）。

    完全没输出（""）**不算**空目录：那更像命令异常 / 输出被吞，该继续兜底。
    """
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return False
    return all(ln.lower().startswith("total ") for ln in lines)


# adb 各版本/各平台输出进度的形态不止一种，实测至少有两种：
#   * `[ 29%] /sdcard/a`（方括号，Windows 与多数 platform-tools）
#   * `Transferring: 11468800/38632644 (29%)`（圆括号，部分 Linux/老版本）
# 只认方括号会让后一种用户的进度回调一次都不触发 —— 只剩收尾补的 100%，
# 表现为「等半天直接跳 100%」。两种都用「带括号」约束，避免把错误文案里的
# 「CPU 100%」「battery 50%」这类裸百分比误当成传输进度。
_PUSH_PCT_PATTERN = (r"\[\s*(\d{1,3})\s*%\]"       # [ 29%]
                     r"|\(\s*(\d{1,3})\s*%\)")     # (29%) —— Transferring: x/y (29%)
_PUSH_PCT_RE = re.compile(_PUSH_PCT_PATTERN)


def _rejects_p_flag(reason):
    """判断失败原因是否是「这个 adb 版本不认 -p」，决定是否值得去掉 -p 重试。

    只认明确针对 -p 的报错（unknown option / unrecognized / invalid + 带 p 字样），
    且必须是**启动阶段**的拒绝：一旦输出里出现传输百分比或 KB/s 速率，说明 adb
    已经认了参数、是在真正传输中失败的，那种情况绝不能重试（否则重复落盘）。
    """
    text = (reason or "").lower()
    if not text:
        return False
    # 已经传起来了（有进度或速率字样）→ 不是参数被拒，是真失败
    if _PUSH_PCT_RE.search(text) or "kb/s" in text or "mb/s" in text:
        return False
    mentions_p = ("-p" in text or "'p'" in text or '"p"' in text
                  or "option p" in text or "`p'" in text)
    if not mentions_p:
        return False
    return any(kw in text for kw in (
        "unknown option", "unrecognized option", "invalid option",
        "unknown switch", "not support"))


def _download_leaf(remote):
    """远端路径的最后一段（POSIX 语义，保留反斜杠等 Windows 特殊字符）。

    不能用 os.path.basename 直接判安全：Windows 上 ntpath 会把 `\\` 也当分隔符，
    `..\\evil` 会先被它截成 `evil`，于是安全检查看到的是干净名字，而 adb 真正
    落盘时仍按远端原文拼本地路径。
    """
    return str(remote or "").rstrip("/").rsplit("/", 1)[-1]


def _download_base(remote):
    """取下载落地文件名；远端是当前/上级目录或含 Windows 分隔符时返回空串。

    `/sdcard/..` 这类路径若照常落盘：`os.path.basename("..")` 得到 ".."，
    target 变成保存目录的父目录 —— 它必然「已存在」，最终会把父目录当成
    「下载成功」返回，甚至在改名阶段去动父目录。

    设备端文件名**完全不可信**：Android 允许 `\\` 出现在文件名里，而 adb 在
    Windows 上按远端最后一段拼本地路径时，`..\\evil` 会被 Windows 当成
    `..\\evil` 两级路径 —— 文件被写到保存目录之外（可覆盖父目录里的同名文件）。
    这里直接拒绝含 `\\` 的最后一段；正常 Android 文件几乎不会用反斜杠命名，
    误伤面远小于越界写盘。
    """
    leaf = _download_leaf(remote)
    if not leaf or leaf in (".", "..") or "\\" in leaf:
        return ""
    # 统一净化成 Windows 安全文件名：不能只靠 os.path.basename（Windows 上
    # `a:b.txt` 会被当成盘符相对路径截成 `b.txt`，而 adb 按远端原名落地，
    # 既可能写成 NTFS 备用数据流 `report.txt::$DATA` 覆盖已有文件，也会让
    # finalize 把无关的 b.txt 当成本次下载结果）。safe_name 把冒号/非法字符
    # 换成下划线，并去掉末尾点/空格，配合下面显式目标路径落盘彻底避开 ADS。
    base = safe_name(leaf)
    if not base or base in (".", ".."):
        return ""
    return base


def _parse_push_progress(text):
    """从一段 adb push/pull 输出里取最后一个百分比（0~100），没有则 None。

    adb 各版本用 `[ 10%] path` 或 `Transferring: x/y (10%)` 表示进度，以 `\\r`
    原地覆盖，一段文本里常含多个，最后一个才是当前值。两种形态都要求带括号，
    避免把错误文案里的「CPU 100%」「电量 50%」误当成上传完成。
    """
    matches = list(_PUSH_PCT_RE.finditer(text or ""))
    if not matches:
        return None
    groups = matches[-1].groups()      # (方括号百分比, 圆括号百分比)，必有一个非空
    return max(0, min(100, int(groups[0] or groups[1])))


# adb push 的慢速下限（字节/秒）。无线 adb / 老旧 USB 口实测常在 1~3 MB/s，
# 只用来估算「总时长上界」，所以取最保守的一档：估紧了会误杀正常传输。
_PUSH_MIN_BYTES_PER_S = 1024 * 1024


def push_timeout_for(size, floor=120):
    """按文件大小估算 adb push 的总时长上界（秒）。

    固定 120s 对大文件是**误杀**：1 GB 走无线 adb（约 2 MB/s）要 8 分钟，
    到点被杀后用户看到「上传超时」，而文件其实只传了一半。这个上界只用于
    兜住「进程永久挂住」，真正判定卡死的是 upload_stream 的**空闲超时**，
    因此宁可放宽也不误杀。
    """
    try:
        n = int(size or 0)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return floor
    return max(floor, n // _PUSH_MIN_BYTES_PER_S + 60)


def _err_text(r, fallback="adb 返回失败（没有给出原因）"):
    """从 CompletedProcess 里取一句**非空**的失败原因。

    `adb shell <cmd>` 的报错几乎都走 **stdout**（远端命令的输出本来就在
    stdout），例如 `mkdir: '/system/x': Read-only file system`；push / pull 的
    部分错误同样落在 stdout。只读 stderr 会拿到空串，界面于是显示
    「⚠ 创建目录失败 /system/x: 」—— 原因那一栏一片空白，用户只能凭猜。
    两路都收，都没有才用兜底文案（至少说明「adb 没给出原因」）。
    成功（returncode == 0）时恒返回空串：调用方约定「err 为空 = 成功」，
    而 push / pull 的正常进度恰恰写在 stdout 上。
    """
    if getattr(r, "returncode", 0) == 0:
        return ""
    text = ((getattr(r, "stderr", "") or "") + "\n"
            + (getattr(r, "stdout", "") or "")).strip()
    return text[:200] or fallback


class FileService:
    def __init__(self, adb="adb", io_lock=None):
        self.adb = adb
        # 与设备轮询共享的 adb I/O 锁：文件 shell 与每 5 秒一次的 devices 轮询
        # 不能同时压在一条 USB 链路上（部分车机 adbd 会因此断链）。RLock 让
        # list_dir 持有外层锁时，内部 _shell 可以重入。
        self._io_lock = io_lock
        # 正在进行的传输任务注册表：task_id -> {proc, cleanup}.
        # 供「中途取消」用：前端点取消 → controller → cancel(task_id) 杀掉 adb
        # 进程并清理半成本地文件，worker 随即结束并推 cancelled 事件。
        self._transfer_lock = threading.Lock()
        self._transfers = {}
        self._cancelled = set()

    def register_transfer(self, task_id, proc, cleanup=(), preserve_cancel=False):
        """登记一个正在运行的 adb 进程，供随后取消。cleanup 是取消时要删的本地半成品路径。

        preserve_cancel=True 用于「-p 被拒→去掉 -p 重试」这类同一任务的连续
        尝试：两次 attempt 之间用户可能点了取消，若重试时无条件 discard 取消
        标记，取消会被吞掉、传输继续跑。首次登记（preserve_cancel=False）仍
        清掉上一次任务的残留标记。
        """
        if not task_id:
            return
        with self._transfer_lock:
            if not preserve_cancel:
                self._cancelled.discard(task_id)   # 新任务：清掉上次的取消标记
            self._transfers[task_id] = {"proc": proc, "cleanup": tuple(cleanup)}

    def clear_cancel(self, task_id):
        """清掉某个 task_id 的取消标记（同一任务开始新一次传输时用）。

        分片上传在「用户点取消」时把 task_id 记进取消集合，队列项点「重试」用的
        还是同一个 task_id —— 不在这里清掉，重试的第一片就会被当成已取消直接拒掉。
        """
        if not task_id:
            return
        with self._transfer_lock:
            self._cancelled.discard(task_id)

    def unregister_transfer(self, task_id):
        with self._transfer_lock:
            self._transfers.pop(task_id, None)

    def is_cancelled(self, task_id):
        with self._transfer_lock:
            return task_id in self._cancelled

    def cancel_transfer(self, task_id):
        """取消一个传输：杀进程 + 删半成本地文件。返回是否找到该任务。

        只删登记时明确传入的 cleanup 路径（pull 的落地文件 / push 的本地中转文件），
        绝不按文件名猜测，避免误删用户的其它文件。进程已自然结束但还没反注册时
        也照删 cleanup，保证「取消」在竞态窗口里仍然有效。
        """
        with self._transfer_lock:
            info = self._transfers.pop(task_id, None)
            self._cancelled.add(task_id)
        if info is None:
            return False
        proc = info.get("proc")
        if proc is not None:
            _kill_proc(proc)
        for path in info.get("cleanup", ()):
            with contextlib.suppress(Exception):
                os.remove(long_path(path))
        return True

    def cancel_all_transfers(self):
        """取消全部在途传输（关窗收尾用）。返回取消的任务数。

        窗口关闭时若正在 push/pull 大文件（pull 超时可达 600s），这些传输跑在
        daemon 工作线程里，若不强杀：线程会在 workers.shutdown 的 join 超时后
        随进程退出被硬杀，来不及走 finally 反注册 —— Windows 上 adb.exe 子进程
        不会随父进程退出，成为孤儿继续传输，半成本地文件也留在 TEMP。这里在
        workers.shutdown 之前调用，逐个走 cancel_transfer（杀进程 + wait 回收
        + 删半成品），让每个传输线程都能及时看到取消标记并自然收尾。
        """
        with self._transfer_lock:
            task_ids = list(self._transfers)
        return sum(1 for tid in task_ids if self.cancel_transfer(tid))

    def _shell(self, serial, args, timeout=30):
        # adb 输出固定 UTF-8（中文文件名/内容），必须显式指定 encoding：
        # 中文 Windows 的默认编码是 cp936，不指定就会把 UTF-8 字节解成乱码。
        cmd = [self.adb, "-s", serial, "shell"] + args
        if self._io_lock is None:
            return subprocess.run(  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
                cmd, **adb_kwargs(timeout))
        with self._io_lock:
            return subprocess.run(  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
                cmd, **adb_kwargs(timeout))

    def _io_guard(self):
        """整个目录列表期间的 adb I/O 锁（无锁注入时退化为空上下文）。"""
        return self._io_lock if self._io_lock is not None else contextlib.nullcontext()

    def _remote_file_size(self, serial, path):
        """查设备端文件当前字节数；查不到返回 None（调用方静默跳过）。

        adb 的文本进度在不同版本里格式不一（方括号/圆括号），且输出被管道
        捕获时可能被缓冲到结束才吐出 —— 那段时间进度条会钉在 0，最后一跳
        100。文件大小是另一条**不依赖文本输出**的进度线索：push 时目标文件
        边传边增长，pull 时源文件总大小可查。这里只读一个数，任何失败都返回
        None，绝不打断主传输。timeout 取短值，避免拖慢取消响应。
        """
        try:
            r = self._shell(serial, ["stat", "-c", "%s", shq(path)], timeout=3)
            if r.returncode != 0:
                return None
            m = re.search(r"\d+", r.stdout or "")
            return int(m.group()) if m else None
        except Exception:  # noqa: BLE001  查询失败一律视为「拿不到大小」
            return None

    def list_dir(self, serial, path):
        """列出目录条目（已排序：目录在前，文件在后；隐藏项保留末尾）。
        返回 (entries, err)。entries 中每项含 name/perm/size/date/is_dir/is_link/target。
        """
        path = path or "/"
        # 整个列举（ls -la + 链接目录探测）期间持有 adb I/O 锁：轮询拿不到锁
        # 会跳过本轮，避免 `ls` 与 `adb devices` 同时压在一条 USB 链路上。
        with self._io_guard():
            # 不加 --time-style=long-iso 等 GNU 扩展，兼容 Android Toybox / BusyBox / BSD
            r = self._shell(serial, ["ls", "-la", shq(posix_join(path, "."))], timeout=20)
            if r.returncode != 0:
                return None, _err_text(r, "ls 失败")
            items = parse_ls_output(r.stdout or "")
            # 极少数设备 ls -la 输出被截断或异常导致解析为空：兜底 ls -l 再试一次。
            # 但**明确是空目录**（只打了 `total 0`）时不兜底：文件页每次进入空目录
            # 都要多等一个 adb 往返（100~300ms），而结果必然是空。
            if not items and not _ls_says_empty(r.stdout):
                r2 = self._shell(serial, ["ls", "-l", shq(posix_join(path, "."))], timeout=20)
                if r2.returncode == 0:
                    items = parse_ls_output(r2.stdout or "")
                # 两次都解析不出、且输出明显不是「空目录」的格式：这时的空列表会
                # 被界面画成「空目录」，而目录里其实有东西（该 ROM 的列布局不同 /
                # 输出被截断）。宁可报一句原因，也不要让用户以为文件没了。
                if not items and not _ls_says_empty(r2.stdout):
                    lines = [ln for ln in (r2.stdout or "").splitlines() if ln.strip()]
                    return None, (f"无法解析目录输出（共 {len(lines):d} 行），未列出任何条目；该设备的 ls 格式可能与预期不同")
            # 排掉 . 和 ..
            items = [i for i in items if i["name"] not in (".", "..")]
            self._mark_link_dirs(serial, path, items)
            items.sort(key=lambda i: (not i["is_dir"], i["name"].lower()))
            return items, None

    def _mark_link_dirs(self, serial, path, items):
        """把「指向目录的符号链接」标成目录。

        `ls -la` 对符号链接只看得到链接本身（权限位以 `l` 开头），无法区分
        `/sdcard` 这种「链到目录」和链到普通文件的情况。旧实现统一按文件处理，
        于是 `/sdcard`、`/bin`、`/etc` 都被画成文件：点不进去，还给出「下载 /
        查看」。这里对本次列出的链接做**一次**额外探测（不是每个链接一次），
        目标为目录的改成 is_dir=True；指向普通文件 / 断链保持原样。
        探测失败或输出行数对不上时不做任何修改，绝不让整个目录列表失败。
        """
        links = [i for i in items if i.get("is_link")]
        if not links:
            return
        names = " ".join(shq(i["name"]) for i in links)
        script = (f'cd {shq(path)} && for f in {names}; do [ -d "$f" ] && echo D || echo F; done')
        try:
            r = self._shell(serial, [script], timeout=20)
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return
        if getattr(r, "returncode", 0) != 0:
            return
        lines = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
        if len(lines) != len(links):
            return
        for item, flag in zip(links, lines, strict=True):
            if flag == "D":
                item["is_dir"] = True

    def make_dir(self, serial, path):
        r = self._shell(serial, ["mkdir", "-p", shq(path)], timeout=20)
        return r.returncode == 0, _err_text(r)

    def touch(self, serial, path):
        r = self._shell(serial, ["touch", shq(path)], timeout=20)
        return r.returncode == 0, _err_text(r)

    def remove(self, serial, paths):
        r = self._shell(serial, ["rm", "-rf"] + [shq(p) for p in paths],
                        timeout=60)
        return r.returncode == 0, _err_text(r)

    def rename(self, serial, old, new):
        # 目标已存在时拒绝：裸 `mv` 会静默覆盖同名文件；若目标是同名目录，
        # 还会把源文件「移进目录里」——用户改完名字发现原文件没了。
        chk = self._shell(serial, ["stat", "-c", "%s", shq(new)], timeout=3)
        if chk.returncode == 0:
            return False, "目标名称已存在，请换一个名字"
        r = self._shell(serial, ["mv", shq(old), shq(new)], timeout=20)
        return r.returncode == 0, _err_text(r)

    def upload(self, serial, local, remote):
        r = subprocess.run(  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
            [self.adb, "-s", serial, "push", local, remote],
            **adb_kwargs(120))
        return r.returncode == 0, _err_text(r)

    def upload_stream(self, serial, local, remote, progress=None, timeout=120,
                      idle_timeout=60, task_id=None, cleanup=()):
        """带实时进度的 adb push；返回契约与 upload 一致：(ok, err)。

        adb 把 push 进度写到 **stderr**，形如 `[ 10%] /sdcard/a`，并用 `\\r`
        原地覆盖刷新（`adb_kwargs` 的 capture_output 拿到的是结束后的整段文本，
        拿不到过程）。这里改用 Popen 逐块读 stderr，每攒到一个新的百分比就回调
        `progress(pct)`（0~100 int）；成功收尾时补一次 100。`progress` 抛出的
        异常被吞掉——进度展示是附加价值，绝不能因为界面回调用坏一次上传。

        进度解析交给 `_parse_push_progress`（纯函数、可单测）：只认 `[ NN%]` 形态，
        忽略错误文案里的「100%」等无关百分比。stdout 里的失败原因同样要收，避免
        「失败却没有任何进度」时用户不知道原因。

        超时分两层——只看总时长会把大文件误杀（1 GB 无线 adb 要 8 分钟，固定
        120s 到点就杀，文件其实只传了一半）：
          * `idle_timeout`：连续这么久**没有任何输出**才判定卡死（设备掉线、
            传输僵住）。传输慢但一直有进展的不会被误杀。
          * `timeout`：总上界，只用来兜住「循环永远转下去」，由调用方按文件大小
            估算（见 push_timeout_for）。

        这个方法是给「上传队列 + 进度条」用的新通道；原 upload 一字未动，既有
        调用方（含大量 monkeypatch 掉 subprocess.run 的单测）行为完全不变。
        """
        # 关键：必须显式给 adb push 加 -p。较新版 adb 在 stdout/stderr 被管道
        # 捕获（本方法的情形）时默认**不打印** [ NN%] 中间进度，只在结束时吐一行
        # 汇总 —— 于是进度回调一次都不会发生，界面只能一直显示「传输中…」跑马灯，
        # 最后补一个 100%。-p（1.0.32+）强制逐段输出百分比，才是进度的真正来源。
        # 老版本 adb 不认 -p 会立刻报 unknown option 并退出；那种情况回退到不带
        # -p 再传一次（宁可没有百分比，也不能让本来能成功的大文件直接失败）。
        rejected, ok, err = self._push_once(
            serial, local, remote, progress, timeout, idle_timeout,
            task_id=task_id, cleanup=cleanup, with_p=True)
        if rejected:
            ok, err = self._push_once(
                serial, local, remote, progress, timeout, idle_timeout,
                task_id=task_id, cleanup=cleanup, with_p=False,
                preserve_cancel=True)[1:]
        return ok, err

    def _push_once(self, serial, local, remote, progress, timeout, idle_timeout,
                   task_id=None, cleanup=(), with_p=True, preserve_cancel=False):
        """执行一次 adb push；返回 (rejected_p_flag, ok, err)。

        rejected_p_flag 仅在「命令因 adb 不认 -p 而失败」时为真，供上层据此回退；
        真正的传输失败（设备掉线 / 权限不足）恒为假，绝不触发重试。
        """
        argv = [self.adb, "-s", serial, "push"]
        if with_p:
            argv.append("-p")
        argv += [local, remote]
        proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            **adb_popen_kwargs())
        # 登记进程供取消；cleanup 是取消时要删的本地中转文件（push 没有半成品
        # 落地文件，通常为空；下载走 download_stream 时才传）。
        self.register_transfer(task_id, proc, cleanup, preserve_cancel)
        last = [-1]                # 用容器以便读线程和主线程共享推进
        # [低危加固] 输出缓冲定长：老 ROM / 错误重试会刷屏，且每次输出都刷新
        # idle 让 60s 空闲超时失效。无界 list 在 600s 里可涨到数十万元素并每字符
        # 做一次 O(256) 切片+join，形成内存/CPU 型 DoS。改 deque 定长，够进度解析
        # （最近 256）与错误文本（末尾 200）即可，绝不全量保留。
        chunks = collections.deque(maxlen=4096)
        idle = [time.monotonic()]   # 最近一次收到输出的时刻，由读线程刷新
        size_at = [0.0]             # 上次按「文件大小」探测进度的时刻

        def report_pct(pct):
            if pct is not None and pct > last[0]:
                last[0] = pct
                if progress is not None:
                    with contextlib.suppress(Exception):
                        progress(pct)

        tail = [""]                # 最近 256 字符滚动窗口，供进度解析（避免每次切片 join 整个 deque）

        def _pump():
            # 合并 stdout/stderr 到一条管道：adb 的错误文本有时在 stdout、有时在
            # stderr，分两条管道并发读容易 deadlock，合并后逐块读最简单可靠。
            with proc.stdout:
                while True:
                    block = proc.stdout.read(1)
                    if not block:
                        break
                    idle[0] = time.monotonic()
                    chunks.append(block)
                    tail[0] = (tail[0] + block)[-256:]
                    report_pct(_parse_push_progress(tail[0]))

        def poll_size(serial, remote, total):
            """文本进度不动时，按目标文件大小给一个真实百分比（封顶 99）。

            只在距上次输出 >=1s 时才 stat：adb 正常吐进度的版本根本不会走到
            这里，零额外开销；只有被缓冲/格式不认的版本才靠它兜底。stat 本身
            也是一条 adb 命令，节流到 <=1s 一次，避免高频轮询拖慢传输。
            """
            if not total:
                return
            now = time.monotonic()
            if now - idle[0] < 1.0 or now - size_at[0] < 1.0:
                return
            size_at[0] = now
            cur = self._remote_file_size(serial, remote)
            if cur and 0 < cur < total:
                idle[0] = now       # 有字节在增长 = 有进展，别误判成卡住/超时
                report_pct(min(99, int(cur * 100 / total)))

        def _kill():
            with contextlib.suppress(Exception):
                proc.kill()
            with contextlib.suppress(Exception):
                proc.wait()

        reader = threading.Thread(target=_pump, daemon=True)
        reader.start()
        # 主线程每 0.25s 醒一次看两层超时 + 用户取消；读线程一结束 join 立刻
        # 返回，正常路径只转一圈就退出，没有任何额外延迟。绝不把上传 worker
        # 永久挂住（否则该文件一直占着去重 key / 队列项永远转圈）。
        deadline = time.monotonic() + (timeout or 120)
        idle_limit = idle_timeout or 60
        total = path_getsize(local) or 0   # 大小探测的分母；取不到就只靠文本进度
        try:
            while True:
                if task_id and self.is_cancelled(task_id):
                    _kill()          # 用户取消：立刻杀进程，别误报成超时/卡住
                    return False, False, "已取消"
                reader.join(0.25)
                if not reader.is_alive():
                    break
                poll_size(serial, remote, total)
                now = time.monotonic()
                if now - idle[0] >= idle_limit:
                    _kill()
                    return False, False, f"上传卡住（{idle_limit} 秒没有任何传输进展，设备可能已断开）"
                if now >= deadline:
                    _kill()
                    return False, False, f"上传超时（超过 {timeout} 秒）"
            rc = proc.wait()
            text = "".join(chunks)
            if rc != 0:
                reason = text.strip()[:200] or "push 失败（adb 没有给出原因）"
                if with_p and _rejects_p_flag(reason):
                    return True, False, reason
                return False, False, reason
            if progress is not None and last[0] != 100:
                with contextlib.suppress(Exception):
                    progress(100)
            return False, True, ""
        finally:
            self.unregister_transfer(task_id)

    def download(self, serial, remote, local_dir):
        base = _download_base(remote)
        if not base:
            return None, "无法下载：远端路径不合法（指向当前/上级目录，或文件名含 Windows 路径分隔符）"
        target = os.path.join(local_dir, base)
        # adb pull 由 adb.exe 落盘，它**不认** \\?\ 前缀（见 core/longpath）：
        # 目标路径超过 260 字符时 adb 只会甩一句含糊的英文错误，文件还不会
        # 落地。提前判一次，给用户一句能照做的中文提示。
        if is_too_long(target):
            return None, explain_long_path(target)
        # 目录建不出来（无权限 / 非法盘符）要回一句人话，否则 worker 线程里
        # 静默抛异常，前端只会看到「没有任何反应」。
        try:
            os.makedirs(long_path(local_dir), exist_ok=True)
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return None, f"无法创建保存目录 {local_dir}：{e}"
        # 显式给出净化后的本地目标文件路径（而不是只给目录）：adb 就不会按
        # 远端原名落地，Windows 上不会写出 `name::$DATA` 这类 NTFS 数据流。
        r = subprocess.run(  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
            [self.adb, "-s", serial, "pull", remote, target],
            **adb_kwargs(120))
        if r.returncode != 0:
            return None, _err_text(r, "pull 失败（adb 没有给出原因）")
        return self._finalize_download(local_dir, base)

    def _finalize_download(self, local_dir, base):
        """pull 成功后的落盘名处理：adb 按设备端原名落盘，尽力改成净化名。"""
        # 落盘名是 **adb 自己**按设备端原名生成的，不是我们净化后的名字：
        # `adb pull` 只认远端文件名，我们无法告诉它「落地时换个名」。所以先按
        # 原名找、找得到再尽力改成净化名（设备端文件名可能含 Windows 非法字符，
        # 如冒号 —— Android 允许、Windows 不允许）。
        # 早前只查净化名：真机上一次「已经下载成功」会被判成失败，且错误文本是
        # None，界面显示成「下载失败 <路径>: None」，用户以为文件丢了。
        raw_local = os.path.join(local_dir, base)
        safe_local = os.path.join(local_dir, safe_name(base))
        # 先处理「本次 pull 按原名落地」的文件：它是这次刚写下的最新内容。
        # 若反过来先查净化名（旧实现），对同一远端文件重复下载时，上一次留下
        # 的净化名文件会被当成本次成品返回 —— 用户看到的仍是旧版内容，而新
        # 拉下来的原件静静躺在一旁，之后每次下载都继续错下去。
        if os.path.exists(long_path(raw_local)):
            if raw_local != safe_local:
                try:
                    os.replace(long_path(raw_local), long_path(safe_local))
                    return safe_local, None
                except OSError:
                    pass          # 改不了名（占用 / 权限）就把真实路径回给用户
            return raw_local, None
        # 原名不存在：说明 adb 自己就把名字改写成了净化名（部分平台/版本会
        # 这样，Windows 根本不允许创建含冒号的文件），或产物本来就叫这个名。
        if os.path.exists(long_path(safe_local)):
            return safe_local, None
        # pull 返回 0 却找不到文件：目录被外部清掉 / adb 把内容放进了子目录
        return None, f"adb 报告成功但本地没有落文件（目标目录：{local_dir}）"

    def download_stream(self, serial, remote, local_dir, progress=None,
                        timeout=600, idle_timeout=60, task_id=None):
        """带实时进度的 adb pull；返回 (path, err)，契约与 download 一致。

        与 upload_stream 同理：显式加 -p 强制逐段输出 [ NN%]，Popen 流式读并
        回调 progress(pct)。register_transfer 登记进程 + 落地文件，取消时杀进程
        并删除半成品；worker 收尾用 is_cancelled 区分「已取消」与「失败」。
        """
        base = _download_base(remote)
        if not base:
            return None, "无法下载：远端路径不合法（指向当前/上级目录，或文件名含 Windows 路径分隔符）"
        target = os.path.join(local_dir, base)
        if is_too_long(target):
            return None, explain_long_path(target)
        try:
            os.makedirs(long_path(local_dir), exist_ok=True)
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return None, f"无法创建保存目录 {local_dir}：{e}"

        # base 已净化，目标路径唯一；显式传给 adb 防止按远端原名写出 ADS。
        target = os.path.join(local_dir, base)
        raw_local = target
        safe_local = target
        # 下载前就已存在的同名文件绝不能删（用户可能故意留了个旧版对照）。
        # 只清理「本次尝试新产生」的半成品：adb 中途断开/超时/非 0 返回时，
        # 它已经往落地文件写了部分字节，旧实现直接 return，残留残缺文件被
        # 误认为完整成品。cancel 路径由 cancel_transfer 的 cleanup 负责。
        pre_existing = {p for p in (raw_local, safe_local)
                        if os.path.exists(long_path(p))}

        def _drop_partial():
            for p in (raw_local, safe_local):
                if p in pre_existing:
                    continue
                with contextlib.suppress(Exception):
                    if os.path.exists(long_path(p)):
                        os.remove(long_path(p))

        # 老版本 adb 不认 -p：先照常试，若明确是参数被拒则去掉 -p 重来。
        # cancel 时要删的只有「本次新产生」的半成品；下载前就存在的同名文件
        # 绝不能交给 cancel_transfer 删（旧实现把两处路径无条件都传进去，
        # 用户取消一次下载就把保存目录里原有的同名文件删了）。
        cancel_paths = tuple(p for p in (raw_local, safe_local)
                             if p not in pre_existing)
        for with_p in (True, False):
            cancelled, rejected, reason, last = self._pull_once(
                serial, remote, local_dir, progress, timeout, idle_timeout,
                task_id, cancel_paths, with_p,
                preserve_cancel=(with_p is False),
                probe=(raw_local, safe_local), dest=target)
            if cancelled:
                return None, "已取消"
            if reason is None:      # 成功
                if progress is not None and last != 100:
                    with contextlib.suppress(Exception):
                        progress(100)
                return self._finalize_download(local_dir, base)
            if rejected:            # 老 adb 不认 -p，去掉后重试一次
                # 重试前清掉这次不认 -p 的尝试可能写下的部分字节，避免与
                # 下一次 pull 的内容叠加（adb 未必会先截断）。
                _drop_partial()
                continue
            # 明确失败（设备断开 / 卡住 / 超时 / pull 非 0）：清半成品。
            _drop_partial()
            return None, reason
        _drop_partial()
        return None, "下载失败"

    def _pull_once(self, serial, remote, local_dir, progress, timeout,
                   idle_timeout, task_id, cleanup, with_p=True,
                   preserve_cancel=False, probe=None, dest=None):
        """执行一次 adb pull；返回 (cancelled, rejected_p, reason, last_pct)。

        reason 为 None 表示成功；rejected_p 为真表示老 adb 不认 -p（可重试）。
        """
        argv = [self.adb, "-s", serial, "pull"]
        if with_p:
            argv.append("-p")
        argv += [remote, dest or local_dir]
        proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            **adb_popen_kwargs())
        self.register_transfer(task_id, proc, cleanup, preserve_cancel)
        last = [-1]
        # 输出缓冲定长（同 upload_stream）：刷屏设备的无界累积会形成内存/CPU DoS。
        chunks = collections.deque(maxlen=4096)
        tail = [""]                # 最近 256 字符滚动窗口，供进度解析
        idle = [time.monotonic()]
        size_at = [0.0]

        def report_pct(pct):
            if pct is not None and pct > last[0]:
                last[0] = pct
                if progress is not None:
                    with contextlib.suppress(Exception):
                        progress(pct)

        def _pump():
            with proc.stdout:
                while True:
                    block = proc.stdout.read(1)
                    if not block:
                        break
                    idle[0] = time.monotonic()
                    chunks.append(block)
                    tail[0] = (tail[0] + block)[-256:]
                    report_pct(_parse_push_progress(tail[0]))

        def poll_size(local_path, total):
            """文本进度不动时，按本地落地文件已写大小给真实百分比（封顶 99）。"""
            if not total:
                return
            now = time.monotonic()
            if now - idle[0] < 1.0 or now - size_at[0] < 1.0:
                return
            size_at[0] = now
            cur = path_getsize(local_path) or 0
            if 0 < cur < total:
                idle[0] = now
                report_pct(min(99, int(cur * 100 / total)))

        reader = threading.Thread(target=_pump, daemon=True)
        reader.start()
        deadline = time.monotonic() + (timeout or 600)
        idle_limit = idle_timeout or 60
        # 分母取设备端源文件大小（一次 adb stat）；进度探针用「原名」落地文件，
        # 与 cancel 时删除的 cleanup 列表分开：后者可能为空（两个名字都是
        # 下载前就存在的旧文件），不能拿来当探针。
        total = self._remote_file_size(serial, remote) or 0
        local_path = (probe or cleanup or (None,))[0]
        try:
            while True:
                if task_id and self.is_cancelled(task_id):
                    _kill_proc(proc)
                    return True, False, "已取消", last[0]
                reader.join(0.25)
                if not reader.is_alive():
                    break
                if local_path:
                    poll_size(local_path, total)
                now = time.monotonic()
                if now - idle[0] >= idle_limit:
                    _kill_proc(proc)
                    return False, False, f"下载卡住（{idle_limit} 秒没有传输进展，设备可能已断开）", last[0]
                if now >= deadline:
                    _kill_proc(proc)
                    return False, False, f"下载超时（超过 {timeout} 秒）", last[0]
            rc = proc.wait()
            reason = "".join(chunks).strip()[:200] or "pull 失败（adb 没有给出原因）"
        finally:
            self.unregister_transfer(task_id)
        if rc == 0:
            return False, False, None, last[0]
        return False, (with_p and _rejects_p_flag(reason)), reason, last[0]

    def view(self, serial, path, max_inline_bytes=1024 * 1024):
        """小文件直接 cat 内容返回；大文件 pull 到临时目录返回本地路径标记。

        cat 成功但输出**超过 max_inline_bytes** 时同样走 pull 路径：超长文本
        （上百 MB 的日志 / 二进制）经事件总线 + pywebview IPC 直传前端会把界面
        卡死。pull 落地的临时文件名带随机串，避免并行查看不同目录下的同名
        文件时互相覆盖（后拉完的顶掉先拉完的， modal 显示错内容）。
        """
        limit = max_inline_bytes
        # 只取「上限 + 1」字节：早前直接 cat 整个文件，用户点开几百 MB 的日志时
        # 这几百 MB 会先整个进内存（Python str 还要再涨 2~4 倍），随后才被判为
        # 「太大」丢掉 —— 峰值内存与耗时全白付，极端情况下直接 MemoryError
        # 把整个程序带走。head -c 在设备端就裁掉，取回量恒定。
        # 老 ROM（Android 6 之前的 toolbox）head 不认 -c，会返回非零：此时退回
        # 整段 cat，用输出长度判上限 —— 也就是旧版行为，功能不受影响。
        try:
            r = self._shell(serial, ["head", "-c", str(limit + 1), shq(path)],
                            timeout=20)
            if r.returncode != 0:
                r = self._shell(serial, ["cat", shq(path)], timeout=20)
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return None, str(e)
        out = r.stdout or ""
        # 按**字节**算而不是字符数：head 是按字节裁的，中文一个字符占 3 字节，
        # 用 len(str) 比会把「已被截断」误判成「没超限」，于是把半截文件当完整的给用户。
        if r.returncode == 0 and len(out.encode("utf-8", "replace")) <= limit:
            return {"text": out, "local": None}, None
        # 失败（可能大文件/二进制）或输出超限：尝试 pull
        try:
            # 先清理上一轮遗留的临时副本：这类文件每次「查看」都会新增一份，
            # 没人删就会在 %TEMP% 里一直堆积（几百 MB 的日志看几次就吃掉几个 GB）。
            # 保留最新 8 个 + 10 分钟宽限，保证正在看的这一份不会被删掉。
            tmpfiles.sweep_view_files(keep_newest=8, min_age_s=600.0)
            tmp = os.path.join(
                tempfile.gettempdir(),
                "adb_view_{}_{}".format(uuid.uuid4().hex[:8],
                                    safe_name(os.path.basename(path))))
            pr = subprocess.run(  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
                [self.adb, "-s", serial, "pull", path, tmp], **adb_kwargs(120))
            # 用 isfile 而非 exists：对目录执行查看时 cat 会失败、pull 会把整个
            # 目录拉下来，exists 命中后 getsize 直接抛 IsADirectoryError，用户看到
            # 一句 "[Errno 21] Is a directory" 的 Python 内部错误；isfile 不命中时
            # 落到下面的 cat stderr（"Is a directory"），是人能看懂的原因。
            if pr.returncode == 0 and path_isfile(tmp):
                sz = path_getsize(tmp)
                if sz <= max_inline_bytes:
                    with open(long_path(tmp), encoding="utf-8",
                              errors="replace") as f:
                        txt = f.read()
                    with contextlib.suppress(Exception):
                        os.remove(long_path(tmp))
                    return {"text": txt, "local": None}, None
                return {"text": None, "local": tmp,
                        "note": f"文件较大({sz:d} 字节)，已拉取到本地临时文件"}, None
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return None, str(e)
        # pull 也没成：必须给一句**非空**原因。这里不能直接用
        # `_err_text(r, ...)` —— r 是上一次成功（rc==0）的 head，而 _err_text 的
        # 契约是「成功恒返回空串」，于是取出空串。上层 _do_file_view 用「err 是否
        # 为空」判断成败，空串会让它把 res=None 当成功去 .get()，用户最终看到的是
        # 「查看失败 X: 'NoneType' object has no attribute 'get'」。
        if getattr(pr, "returncode", 0) == 0:
            # pull 返回成功却没落地成文件：目标本身是目录（adb pull 会把整个目录
            # 拉下来），或者落地后被别的进程清掉了。
            return None, "目标不是可查看的文件（可能是目录，请先进入目录再选文件）"
        return None, (_err_text(pr, "") or "查看失败（adb 未给出原因）")
