"""backend.controllers.monkey —— Monkey 压力测试（启动 / 停止 / 状态）。

设计要点（与 diag / logcat 同一套约定）：

* 参数先经 ``core.monkey.normalize`` 严格校验，非法输入**不启动任何 adb 进程**；
* 每台受控设备一条独立 Popen + 后台读线程（key 用 ``monkey_<serial>`` 去重），
  一台卡住不影响另一台；输出尾部 + 事件数 / 崩溃 / ANR 统计缓存供前端查询；
* 状态变化经 ``monkey_state`` 事件广播；前端也可主动 ``monkey_state()`` 拉取，
  两条路共用同一份快照，避免「事件里说在跑、查询说没跑」的错位；
* 停止是「尽力而为」：设备端下发 killall + 本地 terminate Popen，两者都尝试，
  设备本就没在跑 monkey 也算成功；
* 关闭窗口时 ``_monkey_cleanup`` 兜底收tail，避免残留 monkey 在设备上乱点。
"""
import contextlib
import datetime
import itertools
import os
import tempfile
import threading

from backend.controller import (
    adb_kwargs,
    re,
    subprocess,
    time,
    unique_path,
)
from core import monkey as monkey_core
from core import monkey_list, monkey_log, monkey_logcat, monkey_report, monkey_status
from core.constants import adb_popen_kwargs
from core.longpath import long_path

_OUTPUT_KEEP = 200        # 每台设备保留的输出尾部行数
_INCIDENTS_READ_LIMIT = 4 * 1024 * 1024  # 导出时最多回读 4 MiB 崩溃栈
_PUSH_INTERVAL = 0.8      # 状态广播最小间隔（秒），避免输出洪流刷屏
_WATCH_INTERVAL = 0.5     # 定时自动停止看门狗检查间隔（秒）
_EVENTS_RE = re.compile(r"Events injected:\s*(\d+)")
_LOGCAT_PUSH_GAP = 30.0   # 同一类系统异常告警状态栏推送的最小间隔（秒）
_LOGCAT_MAX_LINES = 200000  # logcat 每段行数（借鉴公司源码的 20 万行滚动）
_LOGCAT_MAX_BYTES = 8 * 1024 * 1024
# 每次启动分配唯一 token：worker 只在自己仍是该设备的最新会话时才写状态，
# 避免「停止后旧 worker 尚未退出 + 立即重启」时旧线程把输出写进新会话。
_RUN_TOKENS = itertools.count(1)
# 最近一次系统异常告警推送时刻（(serial, tag) -> monotonic），限频防刷屏。
_LAST_ALERT_PUSH = {}


def _write_text_atomic(path, text, encoding="utf-8"):
    """先写 `.tmp` 再原子改名：读者要么看不到文件，要么看到完整内容。

    直接 `open(path, "w")` 存在「文件已创建、内容还没写进去」的瞬间 —— 测试里
    偶发读到空报告（`assert 'Monkey 测试报告' in ''`），界面上快速点开正在生成的
    报告也会看到空白页。改名是原子操作，能把这个窗口彻底消掉。
    """
    tmp = path + ".tmp"
    with open(long_path(tmp), "w", encoding=encoding) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(long_path(tmp), long_path(path))


class MonkeyMixin:
    """Monkey 测试面板的 WebApi 动作。"""

    # ------------------------------------------------------------------
    # 状态快照（事件与查询共用）
    # ------------------------------------------------------------------
    def _monkey_snapshot(self):
        with self._monkey_lock:
            runs = []
            for s, r in self._monkey_runs.items():
                started = r.get("started", 0) or time.time()
                deadline = r.get("deadline")
                runs.append({
                    "serial": s,
                    "script": r.get("script", ""),
                    "desc": r.get("desc", ""),
                    "running": not r.get("done", False),
                    "events": r.get("events", 0),
                    "crashes": r.get("crashes", 0),
                    "anrs": r.get("anrs", 0),
                    "output": list(r.get("output", []))[-_OUTPUT_KEEP:],
                    "exit": r.get("exit"),
                    "stopped": bool(r.get("stopped", False)),
                    "auto_stopped": bool(r.get("auto_stopped", False)),
                    "error": r.get("error", ""),
                    "started": started,
                    "elapsed": max(0, time.time() - started),
                    "duration": r.get("duration", 0),
                    "deadline": deadline,
                    "remaining": (max(0, deadline - time.time())
                                  if deadline else None),
                    # 长时间运行的日志落盘信息（分段落盘 / 崩溃即时保存 / 同步 logcat）
                    "log_dir": r.get("log_dir", ""),
                    "log_files": list(r.get("log_files", [])),
                    "incident_file": r.get("incident_file", ""),
                    "logcat_file": r.get("logcat_file", ""),
                    "logcat_ok": bool(r.get("logcat_ok", False)),
                    "logcat_alerts": list(r.get("logcat_alerts", [])),
                    "status_dir": r.get("status_dir", ""),
                    "list_mode": r.get("list_mode", ""),
                    "report_file": r.get("report_file", ""),
                    "report_html_file": r.get("report_html_file", ""),
                })
        return {"running": any(x["running"] for x in runs), "runs": runs}

    def _push_monkey_state(self):
        with contextlib.suppress(Exception):
            self.bus.push("monkey_state", self._monkey_snapshot())

    def monkey_state(self):
        """查询全部设备的 monkey 运行状态（前端定时刷新 / 切 tab 拉取）。"""
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        return {"ok": True, **self._monkey_snapshot()}

    # ------------------------------------------------------------------
    # 启动
    # ------------------------------------------------------------------
    def monkey_start(self, serial=None, packages=None, event_count=None,
                     throttle=None, seed=None, verbose=None, pct=None,
                     ignore_crashes=False, ignore_timeouts=False,
                     ignore_security=False, monitor_native_crashes=False,
                     kill_process_after_error=False, duration=None,
                     log_level=None, run_minutes=None, logcat=False,
                     logcat_buffers=None, save_dir=None,
                     list_mode="", list_packages=None, capture_status=True):
        """对勾选（或指定）设备启动 monkey 压力测试。

        参数全部经 core.monkey 白名单校验；校验失败**不启动任何 adb 进程**。
        返回的 devices 为实际启动的设备（已在跑的同名设备跳过，不会叠加两条）。
        logcat=True 时每台设备并行起一条 adb logcat：逐行分段落盘 + 系统级异常
        实时告警 + unexpected eof 自动重连（借鉴公司内部 MonkeyTest）。
        list_mode 为 whitelist / blacklist 时，名单先 push 到设备端固定目录，
        再用 --pkg-*-file 传给 monkey；capture_status 控制崩溃 / ANR 后是否
        采集轻量设备现场（buddyinfo / interrupts / meminfo / dropbox 等）。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        params, err = monkey_core.normalize(
            packages=packages, event_count=event_count, throttle=throttle,
            seed=seed, verbose=verbose, pct=pct, duration=duration,
            log_level=log_level, run_minutes=run_minutes,
            list_mode=list_mode, list_packages=list_packages,
            ignore_crashes=ignore_crashes, ignore_timeouts=ignore_timeouts,
            ignore_security=ignore_security,
            monitor_native_crashes=monitor_native_crashes,
            kill_process_after_error=kill_process_after_error)
        if err:
            return {"ok": False, "reason": err}
        lm = params["list_mode"]
        script = monkey_core.build(params)
        desc = monkey_core.describe(params)
        duration_s = params["duration"]
        if duration_s:
            desc += f"（定时 {duration_s} 秒）"

        target = (serial or "").strip()
        targets = [target] if target else self._target_serials(None)
        if not targets:
            return {"ok": False, "reason": "请先勾选设备"}

        # 日志会话目录：一次启动一个根目录，每台设备一个子目录。
        # 放盘失败不应阻断测试本身——写日志是尽力而为，失败时置空并在状态里体现。
        base_dir = ""
        try:
            base_dir = (save_dir or "").strip() or self._default_save_dir()
            os.makedirs(long_path(base_dir), exist_ok=True)
        except Exception:  # noqa: BLE001  保存目录不可写时降级为不落盘
            base_dir = ""
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

        # 黑 / 白名单：名单内容只生成一次，但**每台设备各自写一份本机中转文件**
        #（按会话 token 命名），worker 在 finally 里只删自己那份。旧实现所有设备
        # 共用一份文件，先结束的 worker 一删，尚未执行 adb push 的设备就会因文件
        # 消失而静默不启动。push 失败绝不静默退化为全系统压测（黑名单尤其危险）。
        list_content_text = ""
        if lm:
            try:
                list_content_text = monkey_list.list_content(params["list_packages"])
            except Exception as e:  # noqa: BLE001  名单内容不合法即拒绝启动
                return {"ok": False, "reason": f"黑/白名单文件准备失败：{e}"}

        started = []
        created_locals = {}     # token -> 本机中转名单路径（仅本次调用生成的）
        with self._monkey_lock:
            for s in targets:
                run = self._monkey_runs.get(s)
                # 只有「未结束且未停止」才算真正在跑才跳过；stop 后 done 可能
                # 尚未被读线程置位，这种「已请求停止」的残态应允许立即重启。
                if (run is not None and not run.get("done", False)
                        and not run.get("stopped", False)):
                    continue
                now = time.time()
                token = next(_RUN_TOKENS)
                dev_path = monkey_list.device_path(lm, token) if lm else ""
                dev_script = (monkey_core.build(params, list_file=dev_path)
                              if lm else script)
                # 每台设备的落盘目录 / 崩溃即时文件（写入器在 worker 里创建，
                # 避免测试线程起不来时留下空文件/句柄）。
                dev_dir = ""
                incident_file = ""
                if base_dir:
                    try:
                        dev_dir = monkey_log.session_dir(base_dir, s, stamp)
                        os.makedirs(long_path(dev_dir), exist_ok=True)
                        incident_file = os.path.join(dev_dir, "incidents.txt")
                    except Exception:  # noqa: BLE001  单设备目录失败不影响其它设备
                        dev_dir, incident_file = "", ""
                dev_list_local = ""
                if lm:
                    try:
                        dev_list_local = os.path.join(
                            tempfile.gettempdir(),
                            f"adc_monkey_{lm}_{stamp}_{token}.txt")
                        _write_text_atomic(dev_list_local, list_content_text)
                        created_locals[token] = dev_list_local
                    except Exception as e:  # noqa: BLE001  单设备名单写盘失败跳过该设备
                        self._push_status("warn", f"⚠ [{s}] 名单文件准备失败：{e}")
                        continue
                self._monkey_runs[s] = {
                    "script": dev_script, "desc": desc, "proc": None,
                    "started": now, "done": False, "exit": None,
                    "events": 0, "crashes": 0, "anrs": 0,
                    "output": [], "stopped": False, "error": "",
                    "duration": duration_s,
                    "deadline": (now + duration_s) if duration_s else None,
                    "auto_stopped": False, "token": token,
                    "log_dir": dev_dir, "incident_file": incident_file,
                    "log_files": [], "logcat_file": "", "logcat_ok": False,
                    "logcat": bool(logcat), "logcat_buffers": list(logcat_buffers or []),
                    "log_proc": None, "logcat_alerts": [], "status_dir": "",
                    "list_mode": lm, "list_remote": dev_path,
                    "list_local_file": dev_list_local,
                    "capture_status": bool(capture_status),
                    "report_file": "",
                }
                started.append((s, token))
        if not started:
            for p in created_locals.values():
                with contextlib.suppress(Exception):
                    os.remove(long_path(p))
            return {"ok": False, "reason": "所选设备已在运行 monkey"}

        claimed = set()
        for s, token in started:
            try:
                with self._monkey_lock:
                    r = self._monkey_runs.get(s, {})
                    dev_dir = r.get("log_dir", "")
                    incident_file = r.get("incident_file", "")
                    want_logcat = r.get("logcat", False)
                    logcat_buffers = r.get("logcat_buffers", [])
                # key 带 token：旧会话 worker 尚未退出时也能起新的，不被去重挡住。
                self.workers.spawn(f"monkey_{s}_{token}", self._monkey_worker,
                                   s, r.get("script", script), desc, token, dev_dir,
                                   incident_file, want_logcat, logcat_buffers,
                                   lm, r.get("list_remote", ""),
                                   r.get("list_local_file", ""),
                                   bool(capture_status))
                claimed.add(token)
            except Exception as e:  # noqa: BLE001  线程起不来必须回滚占位状态
                with self._monkey_lock:
                    run = self._monkey_runs.get(s)
                    if (run is not None and run.get("token") == token
                            and run.get("proc") is None):
                        run["done"] = True
                        run["error"] = f"无法启动测试线程：{e}"
                started = [x for x in started if x[0] != s]
        if not started:
            for t, p in created_locals.items():
                if t not in claimed:
                    with contextlib.suppress(Exception):
                        os.remove(long_path(p))
            return {"ok": False, "reason": "无法启动 monkey 测试线程"}
        # 定时自动停止：一条共享看门狗线程盯所有带 deadline 的设备；它只检查
        # 到点后调 monkey_stop，不重复起 adb（有多台需要停时一次批量停）。
        if duration_s:
            self.workers.spawn("monkey_watchdog", self._monkey_watchdog)
        devices = [s for s, _ in started]
        # 预览命令必须与实际下发给首台设备的一致：名单模式下 dev_script 带
        # --pkg-*-file 与本机会话独占路径，旧实现返回通用 script 会漏掉该参数。
        with self._monkey_lock:
            first = self._monkey_runs.get(started[0][0])
            actual_script = (first.get("script", script)
                             if first and first.get("token") == started[0][1]
                             else script)
        self._push_monkey_state()
        self._push_status("info", f"启动 Monkey：{desc}（{len(devices)} 台设备）")
        return {"ok": True, "devices": devices, "script": actual_script, "desc": desc,
                "duration": duration_s}

    def _monkey_watchdog(self):
        """定时自动停止看门狗：周期性检查 deadline，到点则停掉对应设备。

        单条线程服务所有设备（key 去重）；全部到点 / 无待停任务时自行退出。
        停止动作复用 monkey_stop 的「设备端 killall + 本地 terminate」路径，
        并标记 auto_stopped 供报告与状态区分「手动停」与「定时停」。
        """
        while not self.state.shutting_down:
            now = time.time()
            due = []
            with self._monkey_lock:
                for s, r in self._monkey_runs.items():
                    dl = r.get("deadline")
                    if (dl and not r.get("done", False)
                            and not r.get("stopped", False) and now >= dl):
                        due.append(s)
            if due:
                # 只停到点的设备；monkey_stop 会广播状态并标 stopped。
                result = self._monkey_stop_batch(due, auto=True)
                if not result.get("ok"):
                    self._push_status("warn", "⚠ 定时自动停止部分失败："
                                      + (result.get("reason") or "未知原因"))
                else:
                    self._push_status("info", "⏰ 定时到点，已自动停止 Monkey："
                                      + "、".join(due))
            # 还有「带 deadline、既没结束也没被停」的任务才继续轮询。
            # 已被 stop 的 run 要排除：stop 后 done 要等读线程看到管道断开才置位，
            # 若不排除，看门狗会在 stop→done 的空窗里空转（测试里无读线程则死循环）。
            with self._monkey_lock:
                pending = any(
                    r.get("deadline") and not r.get("done", False)
                    and not r.get("stopped", False)
                    for r in self._monkey_runs.values())
            if not pending:
                return
            time.sleep(_WATCH_INTERVAL)

    def _monkey_incidents(self, run):
        """从崩溃即时文件还原完整崩溃 / ANR 段落（供报告使用）。

        内存 ``output`` 只保留尾部 200 行；长时间测试里崩溃可能发生在几小时前，
        报告若只解析这段尾部，就会出现「统计崩溃 1 次、崩溃栈 0 段」。运行期
        ``IncidentWriter`` 已把每个崩溃段按行 flush 到 incidents.txt，这里读回来
        复用 ``extract_incidents`` 解析。文件不存在 / 读取失败时返回空列表，
        调用方再退回解析 output 尾部。
        """
        path = (run or {}).get("incident_file", "")
        if not path:
            return []
        try:
            # 只回读尾部：IncidentWriter 现已限制单段行数，但历史文件 / 反复
            # 崩溃仍可能很大。整文件 read() 会直接把导出界面卡死甚至 OOM；
            # 从末尾截取 4 MiB，开头不足一段的部分不影响后续完整崩溃段。
            lpath = long_path(path)
            size = os.path.getsize(lpath)
            with open(lpath, encoding="utf-8", errors="replace") as f:
                if size > _INCIDENTS_READ_LIMIT:
                    f.seek(size - _INCIDENTS_READ_LIMIT)
                    f.readline()        # 丢掉被截断的半行
                lines = f.read().splitlines()
        except OSError:
            return []
        # IncidentWriter 的 "----- [crash] #1 -----" 只是段分隔，去掉后每段仍以
        # // CRASH: / FATAL EXCEPTION / ANR in 等头标记开头，extract_incidents 可直接解析。
        lines = [ln for ln in lines if not ln.startswith("----- [")]
        return monkey_report.extract_incidents(lines)

    def _monkey_worker(self, serial, script, desc, token, dev_dir="",
                       incident_file="", want_logcat=False, logcat_buffers=None,
                       list_mode="", list_remote="", list_local_file="",
                       capture_status=True):
        """单台设备的 monkey 后台线程：起进程、读输出、记统计、广播收尾。

        token 标识本次会话：仅当 self._monkey_runs[serial] 的 token 仍等于自己
        时才写状态；设备被停止后立即重启时，旧线程的残留输出不会污染新会话。
        每行输出实时写入分段文件，崩溃栈 / ANR 即时写独立文件（每行 flush）。
        want_logcat 时并行起一条 adb logcat 读线程：分段落盘 + 系统级异常告警
        + unexpected eof 自恢复；list_mode 时先把名单 push 到设备端；崩溃 / ANR
        后按 capture_status 采集轻量设备现场。
        """
        proc = None
        log_proc = None
        log_thread = None
        log_stop = None     # 通知 logcat 读线程退出的 Event
        writer = None       # monkey 输出分段写入器
        incident = None     # 崩溃 / ANR 即时写入器
        stale = False  # 是否已被新会话取代（旧线程不再碰任何状态）

        def current_run():
            """持锁返回本次会话的 run（若已被取代返回 None）。"""
            run = self._monkey_runs.get(serial)
            return run if (run is not None and run.get("token") == token) else None

        try:
            # 黑 / 白名单：先把名单推到本会话独占的设备端路径。推送失败必须
            # 拒绝启动 monkey —— 尤其黑名单退化成全系统会直接压垮关键进程。
            if list_mode:
                # 本地中转名单文件名固定且短，直接传人话路径给 adb
                #（adb 不认 Win32 的 \\?\ 长路径前缀，见 test_no_long_path_in_subprocess_arguments）。
                r = subprocess.run(
                    [self._adb_argv(), "-s", serial, "push",
                     list_local_file, list_remote],
                    **adb_kwargs(20))
                if r.returncode != 0:
                    with self._monkey_lock:
                        run = current_run()
                        if run is not None:
                            run["error"] = "名单推送失败：" + (
                                (r.stderr or r.stdout or "adb push 失败").strip()[:200])
                            run["done"] = True
                    # 立即广播一次：否则失败原因只能等前端 0.8s 轮询来拉，
                    # 切走页面 / 轮询暂停时用户会看到「启动后毫无反应」。
                    self._push_monkey_state()
                    return

            # 先起 monkey 进程（与历史行为一致：spawn 后立刻 Popen），
            # 再做日志落盘初始化 —— 不因文件 I/O 拖慢进程启动。
            proc = subprocess.Popen(
                [self._adb_argv(), "-s", serial, "shell", script],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                **adb_popen_kwargs())
            with self._monkey_lock:
                run = current_run()
                if run is None or run.get("stopped"):
                    # 用户在 Popen 返回前后点了停止：不能再把这个进程登记为
                    # “运行中”，也不能继续读它的输出；finally 会 terminate。
                    stale = True
                    return
                run["proc"] = proc

            # 打开落盘写入器（尽力而为：失败只影响日志，不影响测试本身）
            if dev_dir:
                try:
                    writer = monkey_log.SegmentedWriter(dev_dir, "monkey_" + serial)
                except Exception:  # noqa: BLE001  落盘失败降级为只在内存留尾部
                    writer = None
            if incident_file:
                try:
                    incident = monkey_log.IncidentWriter(incident_file)
                except Exception:  # noqa: BLE001
                    incident = None
            with self._monkey_lock:
                run = current_run()
                if run is not None:
                    run["log_files"] = writer.files if writer else []
                    run["incident_file"] = incident_file if incident else ""

            # 同步 logcat：monkey 起来后并行起，覆盖整个测试窗口。
            if want_logcat:
                try:
                    log_stop = threading.Event()
                    log_proc, logcat_file, _log_writer, log_thread = (
                        self._spawn_monkey_logcat(
                            serial, dev_dir, logcat_buffers, token, log_stop))
                    with self._monkey_lock:
                        run = current_run()
                        if run is not None:
                            run["logcat_file"] = logcat_file
                            run["logcat_ok"] = bool(log_proc)
                            run["log_proc"] = log_proc
                            run["log_stop"] = log_stop
                            run["log_thread"] = log_thread
                except Exception:  # noqa: BLE001  logcat 起不来不影响 monkey 主体
                    log_proc = None

            last_push = 0.0
            for raw in proc.stdout:
                line = (raw or "").rstrip("\r\n")
                # 逐行落盘：monkey 全量输出 + 崩溃栈即时文件。
                # 单行写失败只影响日志、不影响统计，故静默吞掉。
                if writer is not None:
                    with contextlib.suppress(Exception):
                        writer.write(line)
                if incident is not None:
                    with contextlib.suppress(Exception):
                        incident.feed(line)
                with self._monkey_lock:
                    run = current_run()
                    if run is None:
                        stale = True
                        break
                    run["output"].append(line)
                    if len(run["output"]) > _OUTPUT_KEEP * 2:
                        del run["output"][:-_OUTPUT_KEEP]
                    m = _EVENTS_RE.search(line)
                    if m:
                        run["events"] = int(m.group(1))
                    # 计数与报告提取 / 即时落盘共用 monkey_report.classify_line
                    # 这一套判定口径：旧实现用字符串包含（"// CRASH:" / "ANR in "），
                    # 漏掉 //CRASH:（无空格）、行尾 ANR in 等变体，导致报告顶部
                    # 「崩溃 N 次」小于下方 extract_incidents 摘出的段数，自相矛盾。
                    kind = monkey_report.classify_line(line)
                    if kind == "crash":
                        run["crashes"] += 1
                    elif kind == "anr":
                        run["anrs"] += 1
                now = time.time()
                if now - last_push >= _PUSH_INTERVAL:
                    last_push = now
                    self._push_monkey_state()
            rc = proc.wait()
            with self._monkey_lock:
                run = current_run()
                if run is not None:
                    run["exit"] = rc
                    run["done"] = True
                    run["proc"] = None
                    if writer is not None:
                        run["log_files"] = writer.files
                else:
                    stale = True
        except Exception as e:  # noqa: BLE001  后台线程异常不能拖垮进程
            with self._monkey_lock:
                run = current_run()
                if run is not None:
                    run["error"] = f"测试异常：{e}"
                    run["done"] = True
                    run["proc"] = None
                else:
                    stale = True
        finally:
            # 关闭落盘写入器（崩溃即时文件每行已 flush，close 只收尾未闭合段）。
            with contextlib.suppress(Exception):
                if writer is not None:
                    writer.close()
            with contextlib.suppress(Exception):
                if incident is not None:
                    incident.close()
            # 同步 logcat 读线程随本会话终止（先置退出事件，再兜底终止子进程）。
            with contextlib.suppress(Exception):
                if log_stop is not None:
                    log_stop.set()
            with contextlib.suppress(Exception):
                if log_thread is not None:
                    log_thread.join(timeout=3.0)
            with contextlib.suppress(Exception):
                if log_proc is not None and log_proc.poll() is None:
                    log_proc.terminate()
            # 已被新会话取代：本进程的 stop 由新会话自己负责，旧线程只管收尾
            # 自己的 adb 子进程（若还活着），绝不碰全局状态。因此 terminate
            # 必须在 stale 分支之外执行：旧实现放在 if not stale 里，旧进程
            # 会继续在设备上注入事件。
            with contextlib.suppress(Exception):
                if proc is not None and proc.poll() is None:
                    proc.terminate()
            # 清理本会话独占的设备端名单文件与共享的本地中转文件（尽力而为）。
            with contextlib.suppress(Exception):
                if list_mode and list_remote:
                    subprocess.run(
                        [self._adb_argv(), "-s", serial, "shell",
                         "rm -f " + list_remote], **adb_kwargs(8))
            with contextlib.suppress(Exception):
                if list_local_file:
                    os.remove(long_path(list_local_file))
            if not stale:
                # 崩溃 / ANR 后采集轻量设备现场（借鉴公司内部 MonkeyTest）：
                # 只在确实出现问题时多花几秒，正常通过不留冗余文件。
                with self._monkey_lock:
                    run = current_run()
                    want_status = bool(
                        run and capture_status and dev_dir
                        and (int(run.get("crashes") or 0) + int(run.get("anrs") or 0)) > 0)
                if want_status and not self.state.shutting_down:
                    status_dir = os.path.join(dev_dir, "device_status")
                    files = monkey_status.collect_device_status(
                        lambda args, timeout: subprocess.run(
                            [self._adb_argv(), "-s", serial] + args,
                            **adb_kwargs(timeout)),
                        status_dir,
                        should_stop=lambda: (
                            self.state.shutting_down
                            or bool((current_run() or {}).get("stopped"))))
                    if files:
                        with self._monkey_lock:
                            run = current_run()
                            if run is not None:
                                run["status_dir"] = status_dir
                # 测试结束后自动在本设备日志目录落盘一份报告（尽力而为）。
                # 放在收尾最后：分段日志已 close、崩溃即时文件已 flush，统计已定型。
                with contextlib.suppress(Exception):
                    self._auto_write_report(serial, token)
                self._push_monkey_state()

    def _auto_write_report(self, serial, token):
        """测试结束后自动在本设备日志目录写报告（幂等、尽力而为）。

        与手动导出共用 monkey_report.build_report / build_html_report：同时落
        ``report.txt``（纯文本）与 ``report.html``（可视化统计）。写盘失败不影响
        主流程，同一会话重复调用只认首份报告。无日志目录 / 会话已被取代时返回 ""。
        """
        with self._monkey_lock:
            run = self._monkey_runs.get(serial)
            if run is None or run.get("token") != token:
                return ""
            existing = run.get("report_file", "")
            if existing:
                return existing
            log_dir = run.get("log_dir", "")
            if not log_dir:
                return ""
            started = run.get("started", 0) or time.time()
            snap = {
                "serial": serial,
                "script": run.get("script", ""),
                "desc": run.get("desc", ""),
                "events": run.get("events", 0),
                "crashes": run.get("crashes", 0),
                "anrs": run.get("anrs", 0),
                "output": list(run.get("output", []))[-_OUTPUT_KEEP:],
                "exit": run.get("exit"),
                "stopped": bool(run.get("stopped", False)),
                "auto_stopped": bool(run.get("auto_stopped", False)),
                "error": run.get("error", ""),
                "elapsed": max(0, time.time() - started),
                "log_dir": log_dir,
                "log_files": list(run.get("log_files", [])),
                "incident_file": run.get("incident_file", ""),
                "logcat_file": run.get("logcat_file", ""),
                "logcat_alerts": list(run.get("logcat_alerts", [])),
                "status_dir": run.get("status_dir", ""),
            }
        generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # 崩溃段从 incidents.txt 还原（在锁外做文件 I/O）：内存 output 只留尾部
        # 200 行，长跑里的早期崩溃已经不在里面了。
        incidents = self._monkey_incidents(snap)
        if incidents:
            snap["incidents"] = incidents
        text = monkey_report.build_report([snap], generated_at=generated_at)
        path = os.path.join(log_dir, "report.txt")
        try:
            os.makedirs(long_path(log_dir), exist_ok=True)
            _write_text_atomic(path, text)
        except OSError:
            return ""
        # 同一份快照再落一份可视化的 HTML（写失败不影响文本报告）。
        html_path = ""
        try:
            html_text = monkey_report.build_html_report(
                [snap], generated_at=generated_at)
            html_path = os.path.join(log_dir, "report.html")
            _write_text_atomic(html_path, html_text)
        except OSError:
            html_path = ""
        with self._monkey_lock:
            run = self._monkey_runs.get(serial)
            if run is not None and run.get("token") == token:
                run["report_file"] = path
                if html_path:
                    run["report_html_file"] = html_path
        return path

    def _start_logcat_proc(self, serial, buffers):
        """起一条 adb logcat 子进程（stdout 为 PIPE，由读线程逐行处理）。"""
        chosen = [b for b in (buffers or []) if b in
                  ("main", "system", "events", "radio", "kernel", "crash")]
        cmd = [self._adb_argv(), "-s", serial, "logcat", "-v", "threadtime"]
        if chosen:
            for b in chosen:
                cmd += ["-b", b]
        return subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT,
                                **adb_popen_kwargs())

    def _monkey_session_active(self, serial, token):
        """本次 monkey 会话是否仍在运行（未被停止 / 未被新会话取代）。"""
        with self._monkey_lock:
            run = self._monkey_runs.get(serial)
            return bool(run and run.get("token") == token
                        and not run.get("done", False)
                        and not run.get("stopped", False))

    def _record_logcat_alert(self, serial, token, tag, label, line):
        """记录一条系统级 logcat 告警并按 tag 限频推送状态栏。"""
        rec = monkey_logcat.make_alert(serial, tag, label, line)
        rec["text"] = monkey_logcat.format_alert(rec)
        with self._monkey_lock:
            run = self._monkey_runs.get(serial)
            if run is None or run.get("token") != token:
                return
            alerts = run.setdefault("logcat_alerts", [])
            if len(alerts) < monkey_logcat.MAX_ALERTS:
                alerts.append(rec)
        key = (serial, tag)
        now = time.monotonic()
        if now - _LAST_ALERT_PUSH.get(key, -1e9) >= _LOGCAT_PUSH_GAP:
            _LAST_ALERT_PUSH[key] = now
            self._push_status("warn", rec["text"], toast=True)

    def _monkey_logcat_reader(self, serial, proc, writer, buffers, token, stop_evt):
        """logcat 逐行读线程：分段落盘 + 系统级异常告警 + unexpected eof 自恢复。

        借鉴公司内部 MonkeyTest 的 LogcatThread：系统重启常导致 adb logcat 输出
        ``unexpected eof`` 后退出，这里清理缓冲并重连最多 MAX_RECONNECT 次，
        避免长测中途日志断档；所有重连都受本次会话 token 与 stop_evt 约束。
        """
        reconnects = 0

        def reconnect(reason):
            nonlocal proc, reconnects
            reconnects += 1
            self._push_status(
                "warn", f"⚠ [{serial}] logcat {reason}，正在重连"
                        f"（{reconnects}/{monkey_logcat.MAX_RECONNECT}）")
            with contextlib.suppress(Exception):
                if proc is not None and proc.poll() is None:
                    proc.terminate()
            with contextlib.suppress(Exception):
                time.sleep(1.0)
            with contextlib.suppress(Exception):
                subprocess.run([self._adb_argv(), "-s", serial, "logcat", "-c"],
                               **adb_kwargs(8))
            new_proc = self._start_logcat_proc(serial, buffers)
            if new_proc is None:
                return False
            proc = new_proc
            with self._monkey_lock:
                run = self._monkey_runs.get(serial)
                if run is not None and run.get("token") == token:
                    run["log_proc"] = proc
            return True

        try:
            while not stop_evt.is_set() and self._monkey_session_active(serial, token):
                eof_seen = False
                try:
                    for raw in proc.stdout:
                        if stop_evt.is_set() or not self._monkey_session_active(serial, token):
                            return
                        line = str(raw or "").rstrip("\r\n")
                        with contextlib.suppress(Exception):
                            writer.write(line)
                        hit = monkey_logcat.classify_alert(line)
                        if hit:
                            self._record_logcat_alert(serial, token, hit[0], hit[1], line)
                        if monkey_logcat.is_eof_marker(line) and reconnects < monkey_logcat.MAX_RECONNECT:
                            eof_seen = True
                            break
                except Exception:  # noqa: BLE001  断流按重连处理
                    eof_seen = True
                if stop_evt.is_set() or not self._monkey_session_active(serial, token):
                    return
                rc = proc.poll() if hasattr(proc, "poll") else 0
                if not eof_seen and rc in (None, 0):
                    return
                if reconnects >= monkey_logcat.MAX_RECONNECT:
                    return
                if not reconnect("断流" if eof_seen else "异常退出"):
                    return
        finally:
            with contextlib.suppress(Exception):
                if proc is not None and proc.poll() is None:
                    proc.terminate()
            with contextlib.suppress(Exception):
                writer.close()

    def _spawn_monkey_logcat(self, serial, dev_dir, buffers, token, stop_evt):
        """起一条带逐行监控的 ``adb logcat`` 读线程，输出分段写入 dev_dir。

        :return: (Popen 或 None, 文件路径, 写入器或 None, 线程或 None)
        """
        if not dev_dir:
            return None, "", None, None
        try:
            writer = monkey_log.SegmentedWriter(
                dev_dir, "logcat_" + monkey_log.safe_name(serial),
                max_lines=_LOGCAT_MAX_LINES, max_bytes=_LOGCAT_MAX_BYTES)
            path = writer.current_file
            proc = self._start_logcat_proc(serial, buffers)
        except Exception:  # noqa: BLE001  logcat 不可用不影响 monkey 主体
            return None, "", None, None
        if proc is None:
            with contextlib.suppress(Exception):
                writer.close()
            return None, "", None, None
        th = threading.Thread(
            target=self._monkey_logcat_reader,
            args=(serial, proc, writer, buffers, token, stop_evt),
            daemon=True)
        th.start()
        return proc, path, writer, th

    # ------------------------------------------------------------------
    # 停止 / 清理
    # ------------------------------------------------------------------
    def monkey_stop(self, serial=None):
        """停止勾选（或指定）设备上正在运行的 monkey（尽力而为）。

        设备端下发 killall + 本地 terminate 两条路都走：只 terminate 本地 adb
        进程时设备端 monkey 仍会继续乱点；只 killall 设备端时本地读线程要等
        管道断开才退出，故两者都做。
        """
        if self.state.shutting_down:
            self._push_status("warn", "⚠ 程序正在退出，无法停止 Monkey。")
            return {"ok": False, "reason": "shutting_down"}
        target = (serial or "").strip()
        with self._monkey_lock:
            if target:
                run = self._monkey_runs.get(target)
                targets = [target] if (run is not None
                                       and not run.get("done", False)) else []
            else:
                # 停止的目标必须是**实际在跑**的会话，不能取“当前勾选且在线”
                # 的设备：取消勾选或设备短暂掉线后，_target_serials 会漏掉它，
                # monkey 却还在设备上持续注入事件，之后再也停不下来。
                targets = [s for s, run in self._monkey_runs.items()
                           if not run.get("done", False)]
        if not targets:
            return {"ok": True, "stopped": [], "note": "没有正在运行的 monkey"}

        return self._monkey_stop_batch(targets)

    def _monkey_stop_batch(self, running, auto=False):
        """对给定的在跑设备列表执行停止（手动调用 / 定时看门狗共用）。

        auto=True 时额外标记 auto_stopped，供状态与报告区分「定时自动停止」。
        """
        failed = []
        for s in running:
            with self._monkey_lock:
                run = self._monkey_runs.get(s)
                proc = run.get("proc") if run else None
                log_proc = run.get("log_proc") if run else None
                if run is not None:
                    run["stopped"] = True
                    if auto:
                        run["auto_stopped"] = True
            try:
                subprocess.run(
                    [self._adb_argv(), "-s", s, "shell", monkey_core.STOP_SCRIPT],
                    **adb_kwargs(15))
            except Exception as e:  # noqa: BLE001  单台失败不影响其它设备
                failed.append(f"{s}：{e}")
            if proc is not None:
                with contextlib.suppress(Exception):
                    proc.terminate()
            # 同步 logcat 也随停止立即终止（worker finally 会兜底关句柄）。
            if log_proc is not None:
                with contextlib.suppress(Exception):
                    if log_proc.poll() is None:
                        log_proc.terminate()
        self._push_monkey_state()
        if not auto:
            self._push_status("info", f"已请求停止 Monkey：{', '.join(running)}")
        if failed:
            return {"ok": False, "reason": "停止失败：" + "；".join(failed)}
        return {"ok": True, "stopped": running}

    def monkey_export_report(self, serial=None):
        """把当前各设备的 monkey 运行快照导出为文本 + 可视化 HTML 两份报告。

        返回 ``{"ok": True, "path", "html", "devices", "crashes", "anrs"}``；
        没有运行记录时返回 ``{"ok": False, "reason": "no_data"}``。
        文件名带时间戳 + unique_path，绝不覆盖上一份报告。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        snap = self._monkey_snapshot()
        runs = snap.get("runs") or []
        if not runs:
            self._push_status("warn", "⚠ 还没有 Monkey 运行记录，先启动测试再导出报告。")
            return {"ok": False, "reason": "no_data"}
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        out_dir = self._default_save_dir()
        # 每个会话都从 incidents.txt 还原完整崩溃段，避免长跑报告因 output 尾部
        # 截断而写成「0 段」。
        for r in runs:
            incidents = self._monkey_incidents(r)
            if incidents:
                r["incidents"] = incidents
        text = monkey_report.build_report(runs, generated_at=generated_at)
        try:
            os.makedirs(long_path(out_dir), exist_ok=True)
            path = unique_path(os.path.join(
                out_dir, f"monkey_report_{stamp}.txt"))
            with open(long_path(path), "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            self._push_status("err", f"⚠ Monkey 报告写入失败：{e}")
            return {"ok": False, "reason": f"写入失败：{e}"}
        # 可视化 HTML（同一批快照；失败只降级，不影响已写好的文本报告）。
        html_path = ""
        try:
            html_text = monkey_report.build_html_report(
                runs, generated_at=generated_at)
            html_path = unique_path(os.path.join(
                out_dir, f"monkey_report_{stamp}.html"))
            with open(long_path(html_path), "w", encoding="utf-8") as f:
                f.write(html_text)
        except OSError as e:
            html_path = ""
            with contextlib.suppress(Exception):
                self._push_status("warn", f"⚠ Monkey 可视化报告写入失败：{e}")
        self._push_status("ok", f"✓ Monkey 报告已生成：{html_path or path}")
        return {
            "ok": True, "path": path, "html": html_path,
            "devices": [r.get("serial") for r in runs],
            "crashes": sum(int(r.get("crashes") or 0) for r in runs),
            "anrs": sum(int(r.get("anrs") or 0) for r in runs),
            "log_dirs": [r.get("log_dir") for r in runs if r.get("log_dir")],
        }

    def _monkey_cleanup(self):
        """关闭窗口兜底：终止本地进程并通知设备停止（供 shutdown 调用）。"""
        with self._monkey_lock:
            items = [(s, r.get("proc"), r.get("log_proc"),
                      r.get("log_stop"), r.get("log_thread"),
                      r.get("list_mode", ""), r.get("list_remote", ""),
                      r.get("list_local_file", ""))
                     for s, r in self._monkey_runs.items()
                     if not r.get("done", False)]
        for s, proc, log_proc, log_stop, log_thread, lm, list_remote, list_local in items:
            with contextlib.suppress(Exception):
                subprocess.run(
                    [self._adb_argv(), "-s", s, "shell", monkey_core.STOP_SCRIPT],
                    **adb_kwargs(8))
            if log_stop is not None:
                with contextlib.suppress(Exception):
                    log_stop.set()
            if log_thread is not None:
                with contextlib.suppress(Exception):
                    log_thread.join(timeout=2.0)
            if proc is not None:
                with contextlib.suppress(Exception):
                    proc.terminate()
            if log_proc is not None:
                with contextlib.suppress(Exception):
                    if log_proc.poll() is None:
                        log_proc.terminate()
            with contextlib.suppress(Exception):
                if lm and list_remote:
                    subprocess.run(
                        [self._adb_argv(), "-s", s, "shell", "rm -f " + list_remote],
                        **adb_kwargs(8))
            with contextlib.suppress(Exception):
                if list_local:
                    os.remove(long_path(list_local))
            with self._monkey_lock:
                run = self._monkey_runs.get(s)
                if run is not None:
                    run["done"] = True
                    run["stopped"] = True
                    run["proc"] = None
