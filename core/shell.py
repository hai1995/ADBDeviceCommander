"""
core.shell —— 持久 PowerShell 会话（ShellSession）。
与 旧 Tk 版（已移除） 中的 ShellSession 同源；不依赖任何 UI。
"""
import contextlib
import os
import queue
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import deque

# 已经从 _pending 移除的（超时 / 初始化已完成）sentinel 行，若进程稍后才输出，
# reader 匹配不到任何 pending，绝不能当普通输出回显到指令台（形如
# `__DONE_xxx__|C:\path`）。三类标签都要丢弃。
_ORPHAN_SENTINEL_RE = re.compile(
    r"^__(?:DONE|INIT_DONE|CD_DONE)_[0-9a-fA-F]+__(?:\|.*)?$",
)

# 「直接执行一个批处理文件」：`x.bat` / `"C:\a b\x.cmd" args` / `cmd /c x.bat`。
# 这类命令必须走 run_batch（独立控制台），不能塞进 PowerShell 会话 —— 原因见
# run_batch 的说明。
_BATCH_CMD_RE = re.compile(
    r'^\s*(?:cmd(?:\.exe)?\s+/[cCkK]\s+)?'
    r'(?:"[^"]+\.(?:bat|cmd)"|\S+\.(?:bat|cmd))(?:\s+.*)?$',
    re.IGNORECASE,
)


def batch_command(cmd):
    """命令是不是「直接执行一个 .bat / .cmd」（决定是否走独立控制台）。

    只在整条命令就是一条批处理调用时才接管：带管道 / 分号（PowerShell 语句
    分隔）的复合命令仍交回会话，避免把 PowerShell 语义的写法误当 cmd 语法。
    """
    text = (cmd or "").strip()
    if not text or "\n" in text or "|" in text or ";" in text:
        return False
    return bool(_BATCH_CMD_RE.match(text))


def run_batch(cmd, on_line=None, timeout=None, should_stop=None):
    """用**带隐藏控制台**的独立 cmd.exe 执行批处理，返回退出码；中断/超时返回 None。

    为什么不复用持久 PowerShell 会话：会话的 stdin 是管道，批处理里的
    `timeout` / `choice` / `pause` / `set /p` 一碰 stdin 就打印
    「ERROR: Input redirection is not supported, exiting the process immediately.」
    并**立刻返回** —— 脚本里「等几秒再查结果」的等待被整段跳过，随后得到的
    结论自然不可信（现场：pkiagent_install_crt_v5.5.bat 的
    `wait for installing crt …` 直接跳过，紧接着就去 check install result）。

    CREATE_NEW_CONSOLE 让 cmd.exe 拿到真正的控制台输入句柄，窗口用 SW_HIDE
    藏起来（用户看不到黑窗），stdout/stderr 仍接管道，输出照旧逐行回显。
    """
    startupinfo = None
    if hasattr(subprocess, "STARTUPINFO"):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
    proc = subprocess.Popen(
        ["cmd.exe", "/d", "/s", "/c", cmd],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=None,
        text=True, errors="replace",
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        startupinfo=startupinfo,
    )
    deadline = None if timeout is None else time.monotonic() + float(timeout)
    lines = queue.Queue()

    def _pump():
        # 读线程专门阻塞读 stdout；主线程用带超时的 Queue.get 轮询截止时间 /
        # 停止标志。旧实现直接 `for line in proc.stdout`：批处理静默等待
        # （timeout / pause / 无输出卡死）时永远读不到下一行，超时与「停止」
        # 都不生效，worker 会永久占住会话与 adb 锁。
        try:
            for line in proc.stdout:
                lines.put(line)
        except Exception:  # noqa: BLE001, S110  进程被杀 / 管道关闭都正常收尾
            pass
        finally:
            lines.put(None)

    reader = threading.Thread(target=_pump, daemon=True)
    reader.start()

    def _abort():
        _kill_tree(proc)
        with contextlib.suppress(Exception):
            proc.kill()
        with contextlib.suppress(Exception):
            proc.wait(timeout=2.0)

    try:
        while True:
            if deadline is not None and time.monotonic() > deadline:
                _abort()
                return None
            try:
                line = lines.get(timeout=0.05)
            except queue.Empty:
                # 进程已退出但读线程还没投出 EOF 哨兵：继续等哨兵即可。
                continue
            if line is None:
                break
            if on_line is not None:
                on_line(line.rstrip("\r\n"))
            if should_stop is not None and should_stop():
                _abort()
                return None
        remaining = None
        if deadline is not None:
            remaining = max(0.0, deadline - time.monotonic())
        try:
            try:
                return proc.wait(timeout=remaining)
            except TypeError:
                # 测试替身 / 旧封装可能不接受 timeout 参数
                return proc.wait()
        except subprocess.TimeoutExpired:
            _abort()
            return None
    finally:
        with contextlib.suppress(Exception):
            proc.stdout.close()


def _kill_tree(proc):
    """终止整个进程树；返回 True 表示已交给系统处理。

    Windows 的 `TerminateProcess`（即 `proc.terminate()`）只杀外层 powershell：
    交互式子 shell 拉起的内层 powershell 会变成孤儿，继续持有 stdout 管道，
    读线程因此永远等不到 EOF，线程与句柄一起泄漏。`taskkill /T` 连子进程收。
    """
    pid = getattr(proc, "pid", None)
    if not pid or not sys.platform.startswith("win"):
        return False
    try:
        subprocess.run(  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
            ["taskkill", "/T", "/F", "/PID", str(pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        return False


class ShellSession:
    """维护一个长期存活的 powershell 进程，向其 stdin 写入命令并捕获输出。
    用 sentinel 标记判断一条命令是否执行完毕；支持终止（停止）当前命令。"""

    # 会话程序的启动参数 / 一次性初始化脚本，提成方法便于单测替换成 sh
    # （Linux 上没有 powershell，但「裸子 shell 抢 stdin」的机制完全一样）。
    @staticmethod
    def _shell_args():
        return ["powershell", "-NoProfile", "-NoLogo", "-Command", "-"]

    @staticmethod
    def _init_script():
        # Windows PowerShell 5.1 默认用系统 ANSI 代码页（中文 Windows = GBK/cp936）
        # 解码 native 命令（adb）的 UTF-8 输出。于是 `adb logcat > "车机log.log"`
        # 这类重定向：adb 的 UTF-8 中文字节被 GBK 误解码成乱码字符串，再由 `>`
        # 写进文件——日志里的中文全乱。把解码编码设为 UTF-8 从根上修好。
        #
        # 几点讲究：
        # * 用 UTF8Encoding($false)（无 BOM）而不是 [Text.Encoding]::UTF8：后者在
        #   5.1 赋给 $OutputEncoding 时会给首写加 BOM，污染传给 native 程序的输入。
        # * $OutputEncoding 一并设置：PowerShell 往 native 命令 stdin 传中文字符串
        #   时也走它，保持双向一致。
        # * $PSDefaultParameterValues['Out-File:Encoding'] 让 `>` / `>>`（5.1 里就是
        #   Out-File）写 UTF-8 文件；否则 5.1 默认写 UTF-16LE，换编辑器打开仍可能乱。
        # 这些设置只作用于本持久会话，不影响系统、不写用户 $PROFILE。
        return (
            "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
            "$OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
            "$PSDefaultParameterValues['Out-File:Encoding']='utf8';"
            "$ProgressPreference='SilentlyContinue';"
        )

    @staticmethod
    def _sentinel_stmt(tag):
        """输出结束标记的语句（不含换行）。

        末尾依次拼上当前路径、``$?``（0/1）、``$LASTEXITCODE``：第一段供
        Python 侧维护提示符，后两段让调用方知道这条命令**是否真的成功**
        （只看 sentinel 出现会把失败命令也当成功，见 commands.py）。``$?``
        必须在任何其它语句之前捕获 —— ``Get-Location`` 本身也是一条命令，
        执行后会把 ``$?`` 重新置为 True。

        提成方法是为了单测能换成 sh 的写法：Linux 上没有 powershell，但
        「裸子 shell 抢 stdin」的机制完全一样，可以真实复现卡死。
        """
        return ('$__adc_ok=$?; $__adc_code=$LASTEXITCODE; '
                'Write-Output ("{}|" + (Get-Location).Path + "|"'
                ' + [int]$__adc_ok + "|" + $__adc_code)').format(tag)

    @staticmethod
    def _split_sentinel_rest(rest):
        """拆 sentinel 的后缀，返回 ``(path, ok, exit_code)``。

        新格式为 ``path|0/1|退出码``；旧格式只有 ``path``（联机升级 / 测试里的
        sh 替身都会产生），此时 ok/code 返回 None，调用方按「成功」处理，
        保持与历史行为一致。
        """
        parts = rest.rsplit("|", 2)
        if len(parts) == 3 and parts[1] in ("0", "1"):
            raw = parts[2].strip()
            try:
                code = int(raw) if raw else None
            except ValueError:
                code = None
            return parts[0], parts[1] == "1", code
        return rest, None, None

    @staticmethod
    def _cd_stmt(path):
        """切换工作目录的语句（不含换行）。

        打包态下，Python 进程的 cwd 可能是快捷方式的「起始位置」（常见为
        `C:\\Users\\...`），与 exe 所在目录不一致 —— 用户对着指令台执行
        相对路径命令（`ls` / `.\adb.exe`）时会被绕晕。这里让 shell 主动
        cd 到 start_dir（通常是程序根目录），让 prompt 显示的路径与用户
        直觉一致。子类（测试里用的 sh）按需 override。
        """
        # 用单引号字符串 + 单引号翻倍转义：PowerShell 单引号串不做变量展开、也
        # 不把反引号当转义，路径里的 `$` / 反引号 / 双引号都不会改变语义。旧实现
        # 用双引号拼接，路径里带 `"` 会截断字符串、带 `$` 会被当变量展开，最终
        # cd 到错误目录。Set-Location -LiteralPath 接受 UNC / 带空格路径都无压力。
        return "Set-Location -LiteralPath '{}'".format((path or "").replace("'", "''"))

    def __init__(self, output_callback=None, on_dir_change=None,
                 start_dir=None):
        self.proc = None
        self.reader = None
        self.out_queue = queue.Queue()
        self.output_callback = output_callback
        # 工作目录变化回调：shell 通过 sentinel|path 机制上报当前 cwd 时触发，
        # 用于 UI 上 cmd 风格 prompt 实时更新。交互式 shell 里 cd 不会经过
        # sentinel，所以只在非交互 run 结束时更新。
        self.on_dir_change = on_dir_change
        # 每个 run 注册一条 (sentinel, done_event)；reader 命中即 set event
        # 并跳过渲染。run 等自己的 event，sentinel 互不干扰。
        self._pending = []
        self._eof = threading.Event()
        self._abort = threading.Event()
        self._lock = threading.Lock()
        # 是否处于交互式子 shell（如 adb shell）中；kill/_start 后重置
        self.in_interactive_shell = False
        # 会话启动后要主动 cd 到的目录。打包态下进程 cwd 往往是快捷方式的
        # 「起始位置」（C:\Users\...），与 exe 目录不一致 —— 让 shell 主动
        # cd 到 exe 同目录，prompt 就与用户直觉对齐。
        self._start_dir = start_dir
        # 当前工作目录（CMD 风格提示符用）。每条非交互命令结束后由 sentinel 行带回。
        self.current_dir = os.path.abspath(start_dir) if start_dir else os.getcwd()
        # 最近一次 run() 失败的原因（人话，供调用方拼进提示）。成功时清空。
        self.last_error = ""
        # 最近一次非交互 run() 的退出状态：sentinel 到达只说明命令跑完了，
        # 不代表它成功。ok=False 表示 PowerShell 的 $? 为 False（native 退出码
        # 非 0 / cmdlet 报错）；code 是 $LASTEXITCODE（无 native 命令时为 None）。
        self.last_exit_ok = True
        self.last_exit_code = None
        # sentinel -> (ok, code)：reader 解析到状态后暂存，run() 取走并清理。
        self._sentinel_meta = {}
        # 最近一条命令的输出行快照：某些厂商命令（如车机 `adb shell auth`）
        # 实际成功并打印 success，却仍返回非 0 退出码（常见 126）。调用方需要
        # 结合输出判断「明确成功但退出码异常」，避免误弹「命令失败」。
        self._recent_output = deque(maxlen=200)
        self._start()

    def _start(self):
        args = self._shell_args()
        cf = 0
        if sys.platform.startswith("win"):
            cf = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        # stdin / stdout 的编码要分开看，不能都用系统默认、也不能都用 UTF-8：
        # * stdin：写的是用户命令（可能含中文，如 `> "车机log-$d.log"`）。PowerShell
        #   `-Command -` 从重定向 stdin 读脚本按系统 ANSI 代码页（中文 Windows GBK）
        #   解析，所以必须保持系统默认编码，强制 UTF-8 会让命令里的中文文件名先坏掉。
        # * stdout：_init_script 已把 [Console]::OutputEncoding 设为 UTF-8，PowerShell
        #   的回显字节是 UTF-8，必须按 UTF-8 解码，否则纯中文输出回显到指令台会乱码。
        # Popen 先用系统默认（text=True 不指定 encoding）建流，再只把 stdout 切到 UTF-8。
        self.proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            bufsize=1,
            creationflags=cf,
            env=os.environ.copy(),
        )
        # 会话 init 脚本随后会把 PowerShell 输出编码设为 UTF-8；这里同步读侧。
        # reconfigure 在流尚未读取任何数据前调用，安全；Linux 测试用 sh + UTF-8 locale，
        # 重配成 UTF-8 无副作用。
        with contextlib.suppress(Exception):
            self.proc.stdout.reconfigure(encoding="utf-8")
        self._eof.clear()
        self._abort.clear()
        self._pending = []
        self._sentinel_meta = {}
        self.in_interactive_shell = False
        self.reader = threading.Thread(target=self._read_loop, daemon=True)
        self.reader.start()
        # 会话级 init（一次性）：只关闭进度条。
        # 必须放在 _start 而不是每次 run 的 payload 前缀，否则 `adb shell` 进入
        # 交互后，PowerShell 会把 init 喂给 adb shell 报 command not found。
        init_script = self._init_script()
        init_tag = "__INIT_DONE_{}__".format(uuid.uuid4().hex)
        init_ev = threading.Event()
        self._pending.append((init_tag, init_ev))
        with contextlib.suppress(Exception):
            # sentinel 后面拼上当前路径，供 Python 侧维护 CMD 风格提示符
            self.proc.stdin.write(
                init_script + '\n' + self._sentinel_stmt(init_tag) + '\n')
            self.proc.stdin.flush()
        # 同步等 init 完成（最多 3s，避免卡住 GUI 启动）
        init_ev.wait(timeout=3.0)
        try:
            self._pending.remove((init_tag, init_ev))
        except ValueError:
            pass
        self._sentinel_meta.pop(init_tag, None)
        # 若指定了 start_dir，主动 cd 过去 —— 打包态下进程 cwd 常是快捷方式
        # 的「起始位置」(C:\Users\...)，与 exe 目录不一致，prompt 因此显示错
        # 路径。靠 sentinel 回传路径，current_dir 与 prompt 同步更新。
        sd = self._start_dir
        if sd:
            cd_tag = "__CD_DONE_{}__".format(uuid.uuid4().hex)
            cd_ev = threading.Event()
            self._pending.append((cd_tag, cd_ev))
            with contextlib.suppress(Exception):
                self.proc.stdin.write(
                    self._cd_stmt(sd) + '\n'
                    + self._sentinel_stmt(cd_tag) + '\n')
                self.proc.stdin.flush()
            cd_ev.wait(timeout=3.0)
            try:
                self._pending.remove((cd_tag, cd_ev))
            except ValueError:
                pass
            self._sentinel_meta.pop(cd_tag, None)

    def _emit(self, text, kind="out"):
        """把一行面向用户的文本交给上层：**优先走回调**，没有回调才入队。

        生产环境（backend/controllers/base.py）构造会话时一定传 output_callback，
        out_queue 因此根本没人消费。早前「⏱ 命令执行超过 N 秒」「✗ 写入命令失败」
        这两条关键原因只 push 进队列，等于丢进黑洞：指令台输出戛然而止，界面上
        没有任何解释，用户只能反复重试。凡是要给人看的文本都必须走这里。
        """
        if self.output_callback:
            with contextlib.suppress(Exception):
                self.output_callback(text)
                return
        self.out_queue.put((kind, text))

    def _read_loop(self):
        # 固定住本 reader 对应的进程：kill() 会终止进程并让 _start() 重建会话，
        # 而旧 reader 线程要等旧 stdout 真正 EOF 才会退出（有延迟）。若它退出时
        # 无条件置 _eof，就会把**刚重建的新会话**误判成已结束——表现为「点了停止
        # 之后，下一条命令立刻返回 False」。故只有「仍是当前进程」才允许置 EOF。
        proc = self.proc
        with contextlib.suppress(Exception):
            for line in proc.stdout:
                text = line.rstrip("\n")
                t = text.strip()
                # 检查是否匹配任何 pending sentinel（每个 run 独立）
                # sentinel 可能带 "|当前路径" 后缀，用于刷新提示符
                matched_ev = None
                for s, ev in list(self._pending):
                    if t == s:
                        matched_ev = ev
                        break
                    if t.startswith(s + "|"):
                        matched_ev = ev
                        path, ok, code = self._split_sentinel_rest(
                            t[len(s) + 1:])
                        if ok is not None:
                            # run() 在 done 置位后取走，避免影响下一条命令。
                            self._sentinel_meta[s] = (ok, code)
                        path = path.strip()
                        if path and path != self.current_dir:
                            self.current_dir = path
                            if self.on_dir_change:
                                with contextlib.suppress(Exception):
                                    self.on_dir_change(path)
                        break
                if matched_ev is not None:
                    matched_ev.set()
                    continue   # sentinel 行不渲染
                # 孤立 sentinel：超时 / 初始化早已从 _pending 移除，但进程此刻才
                # 输出。匹配不到 pending 时不能当普通输出回显（用户会看到一行
                # `__DONE_xxx__|C:\path` 的乱码）。
                if _ORPHAN_SENTINEL_RE.match(t):
                    continue
                # 正常输出：有 callback 走 callback，否则入队；同时留一份
                # 本轮输出快照供控制流判定（见 recent_output）。
                with contextlib.suppress(Exception):
                    self._recent_output.append(text)
                if self.output_callback:
                    with contextlib.suppress(Exception):
                        self.output_callback(text)
                else:
                    self.out_queue.put(("out", text))
        if self.proc is not proc:
            return          # 已被 kill 并重建：旧 reader 不得污染新会话状态
        self.out_queue.put(("eof", ""))
        self._eof.set()

    def run(self, script: str, timeout=None, interactive: bool = False):
        """
        执行一段 powershell 脚本，阻塞直到 sentinel 出现 / 被中止 / 会话结束 / 超时。
        返回 True 表示正常结束，False 表示超时或被中止。
        timeout 为 None 时不主动超时（适用于 while、adb logcat 等长期运行命令）。

        interactive=True：进入交互式子 shell（如 adb shell）后使用，
        不写 sentinel、不等待结束，直接写入 stdin 并立即返回。
        """
        # ---- 交互式直通：不写 sentinel，不等待，直接推给 stdin ----
        if interactive:
            with self._lock:
                if self.proc.poll() is not None:
                    self._start()
                self._eof.clear()
                self._abort.clear()
                self.last_error = ""
                self.in_interactive_shell = True
                try:
                    self.proc.stdin.write(script + "\n")
                    self.proc.stdin.flush()
                except Exception as ex:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                    self.last_error = "写入命令失败: {}".format(ex)
                    self._emit("✗ " + self.last_error, "err")
                    return False
            return True

        # ---- 非交互式：带 sentinel 结束标记 ----
        sentinel = "__DONE_{}__".format(uuid.uuid4().hex)
        done = threading.Event()
        # 阶段 1：写命令（持锁，避免 stdin 交错）
        with self._lock:
            if self.proc.poll() is not None:
                self._start()
            self._eof.clear()
            self._abort.clear()
            self.last_error = ""
            self.last_exit_ok = True
            self.last_exit_code = None
            with contextlib.suppress(Exception):
                self._recent_output.clear()
            self._pending.append((sentinel, done))
            # sentinel 后拼上执行完命令后的当前路径，用于刷新提示符
            payload = script + '\n' + self._sentinel_stmt(sentinel) + '\n'
            try:
                self.proc.stdin.write(payload)
                self.proc.stdin.flush()
            except Exception as ex:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                try:
                    self._pending.remove((sentinel, done))
                except ValueError:
                    pass
                self.last_error = "写入命令失败: {}".format(ex)
                self._emit("✗ " + self.last_error, "err")
                return False
        # 阶段 2：等 sentinel（不持锁，允许其他 run 接着写）
        deadline = time.monotonic() + timeout if timeout else None
        while not (done.is_set() or self._abort.is_set() or self._eof.is_set()):
            if deadline and time.monotonic() > deadline:
                # 双重检查：循环条件判断 done 尚未置位、到这里命令却刚完成
                # （reader 在超时边界 set 了 done）。此时绝不能再置 _abort，
                # 否则「命令其实成功了」被记成超时失败、界面同时显示成功与超时。
                if done.is_set():
                    break
                self.last_error = "命令执行超过 {} 秒，已自动终止".format(timeout)
                self._emit("⏱ {}。".format(self.last_error), "err")
                # 超时必须真的终止：powershell 从重定向 stdin 读脚本时，0x03
                # 不是控制台 Ctrl-C，命令会继续占着会话，后续命令全排在它后面
                # —— 表现为「一条命令超时后，之后每条命令都超时」。
                # 与「停止」走同一条路径：杀掉会话，下一条命令自动重建。
                self._abort.set()
                self.kill()
                break
            time.sleep(0.05)
        try:
            self._pending.remove((sentinel, done))
        except ValueError:
            pass
        meta = self._sentinel_meta.pop(sentinel, None)
        if done.is_set() and not self._abort.is_set():
            self.last_exit_ok, self.last_exit_code = meta or (True, None)
            return True
        # 失败原因按「最能解释现象的那个」定：超时已在上面记好，别再被覆盖成
        # 笼统的「已停止」——kill() 超时路径同样会置 _abort，顺序敏感。
        if not self.last_error:
            if self._abort.is_set():
                self.last_error = "已被停止"
            elif self._eof.is_set():
                # 会话进程自己没了（powershell 被安全软件杀 / 崩溃 / 内存不足）：
                # 界面上表现为「输出突然结束」，不给原因就完全无从排查。
                self.last_error = "命令会话进程意外结束（已自动重建，可重试）"
            else:
                self.last_error = "未等到命令结束标记"
        return False

    def recent_output(self):
        """返回最近一条非交互命令的普通输出行（去尾部空白前的原文快照）。"""
        with contextlib.suppress(Exception):
            return [str(x) for x in self._recent_output]
        return []

    @property
    def aborted(self):
        """是否收到过 kill/中止信号。

        供 Python 侧长延时等待（如命令间 delay）轮询：kill() 会把 _abort 置位
        并保持到下一次 run 才清除，从而让等待中的代码及时让出。
        """
        return self._abort.is_set()

    def leave_interactive(self):
        """退出交互式子 shell 后复位直通状态。

        直通模式下 `run()` 只写 stdin、不写结束标记（否则 `adb shell` 会把标记
        当设备端命令执行）。但序列里的 `exit` 只是退出内层子 shell，外层会话
        仍然活着——不复位的话，之后每条命令都按直通发，既拿不到输出边界，也
        无法判断失败，等于把会话永久降级成"盲写"。
        """
        self.in_interactive_shell = False

    def kill(self):
        """中止当前正在执行的命令（终止整个 powershell 会话，下次自动重连）。"""
        self._abort.set()
        self.in_interactive_shell = False
        # 取锁只为「拿到确定的 proc 引用 + 写完中断字节」这一步，避免与 run() 阶段 1
        # （持锁写 stdin）交错：否则用户点「停止」时，\x03 可能插进一条正在写入的
        # 命令中间；同时也能防止 _start() 换掉 self.proc 后，我们终止的是新会话。
        # 注意 wait() 必须在锁外做——run() 超时路径也会调 kill()，持锁等待会拖住
        # 其它 run 的重启。
        with self._lock:
            proc = self.proc
            with contextlib.suppress(Exception):
                proc.stdin.write("\x03\n")
                proc.stdin.flush()
        # 先按进程树杀（Windows）：交互式子 shell 的内层进程只 terminate 外层
        # 是收不掉的，它会继续持着 stdout 管道让读线程永远等不到 EOF。
        if not _kill_tree(proc):
            with contextlib.suppress(Exception):
                proc.terminate()
        # 同步等待退出，避免下次 run 写命令时进程还在关闭中（消除原 Timer 竞态）
        try:
            proc.wait(timeout=2.0)
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            with contextlib.suppress(Exception):
                proc.kill()
        # 进程已终止，主动关闭父侧 stdin：终止瞬间的写入（上面的 \x03）flush 失败
        # 被吞后，未发出的数据仍压在 TextIOWrapper 缓冲里；不显式 close 的话，要等
        # GC 回收这个文件对象时才再 flush 一次 —— 撞上半关闭的管道抛 BrokenPipeError，
        # 变成「Exception ignored while finalizing file」的回收期噪音（pytest 会把它
        # 标成 PytestUnraisableExceptionWarning）。
        # stdout 刻意不关：reader 线程还在等旧管道真正 EOF（fd 若被新会话复用，
        # 提前关闭会让旧 reader 读到新会话的输出，见 _kill_tree 的说明）；stdin
        # 没有读方，关掉是安全的。
        with contextlib.suppress(Exception):
            if proc.stdin:
                proc.stdin.close()
