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

from backend.controller import (
    adb_kwargs,
    re,
    subprocess,
    time,
)
from core import monkey as monkey_core
from core.constants import adb_popen_kwargs

_OUTPUT_KEEP = 200        # 每台设备保留的输出尾部行数
_PUSH_INTERVAL = 0.8      # 状态广播最小间隔（秒），避免输出洪流刷屏
_EVENTS_RE = re.compile(r"Events injected:\s*(\d+)")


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
                    "error": r.get("error", ""),
                    "started": started,
                    "elapsed": max(0, time.time() - started),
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
                     kill_process_after_error=False):
        """对勾选（或指定）设备启动 monkey 压力测试。

        参数全部经 core.monkey 白名单校验；校验失败**不启动任何 adb 进程**。
        返回的 devices 为实际启动的设备（已在跑的同名设备跳过，不会叠加两条）。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        params, err = monkey_core.normalize(
            packages=packages, event_count=event_count, throttle=throttle,
            seed=seed, verbose=verbose, pct=pct,
            ignore_crashes=ignore_crashes, ignore_timeouts=ignore_timeouts,
            ignore_security=ignore_security,
            monitor_native_crashes=monitor_native_crashes,
            kill_process_after_error=kill_process_after_error)
        if err:
            return {"ok": False, "reason": err}
        script = monkey_core.build(params)
        desc = monkey_core.describe(params)

        target = (serial or "").strip()
        targets = [target] if target else self._target_serials(None)
        if not targets:
            return {"ok": False, "reason": "请先勾选设备"}

        started = []
        with self._monkey_lock:
            for s in targets:
                run = self._monkey_runs.get(s)
                if run is not None and not run.get("done", False):
                    continue  # 该设备已在跑：跳过，不叠加
                self._monkey_runs[s] = {
                    "script": script, "desc": desc, "proc": None,
                    "started": time.time(), "done": False, "exit": None,
                    "events": 0, "crashes": 0, "anrs": 0,
                    "output": [], "stopped": False, "error": "",
                }
                started.append(s)
        if not started:
            return {"ok": False, "reason": "所选设备已在运行 monkey"}

        for s in started:
            try:
                self.workers.spawn("monkey_" + s, self._monkey_worker,
                                   s, script, desc)
            except Exception as e:  # noqa: BLE001  线程起不来必须回滚占位状态
                with self._monkey_lock:
                    run = self._monkey_runs.get(s)
                    if run is not None and run.get("proc") is None:
                        run["done"] = True
                        run["error"] = "无法启动测试线程：%s" % e
                started = [x for x in started if x != s]
        if not started:
            return {"ok": False, "reason": "无法启动 monkey 测试线程"}
        self._push_monkey_state()
        self._push_status("info", "启动 Monkey：%s（%d 台设备）" % (desc, len(started)))
        return {"ok": True, "devices": started, "script": script, "desc": desc}

    def _monkey_worker(self, serial, script, desc):
        """单台设备的 monkey 后台线程：起进程、读输出、记统计、广播收尾。"""
        proc = None
        try:
            proc = subprocess.Popen(
                [self._adb_argv(), "-s", serial, "shell", script],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                **adb_popen_kwargs())
            with self._monkey_lock:
                run = self._monkey_runs.get(serial)
                if run is None:
                    return
                run["proc"] = proc
            last_push = 0.0
            for raw in proc.stdout:
                line = (raw or "").rstrip("\r\n")
                with self._monkey_lock:
                    run = self._monkey_runs.get(serial)
                    if run is None:
                        break
                    run["output"].append(line)
                    if len(run["output"]) > _OUTPUT_KEEP * 2:
                        del run["output"][:-_OUTPUT_KEEP]
                    m = _EVENTS_RE.search(line)
                    if m:
                        run["events"] = int(m.group(1))
                    # 两条 crash 线索各算一次；同一条崩溃通常只出现一次标记。
                    if "// CRASH:" in line or "FATAL EXCEPTION" in line:
                        run["crashes"] += 1
                    if "// NOT RESPONDING:" in line or "ANR in " in line:
                        run["anrs"] += 1
                now = time.time()
                if now - last_push >= _PUSH_INTERVAL:
                    last_push = now
                    self._push_monkey_state()
            rc = proc.wait()
            with self._monkey_lock:
                run = self._monkey_runs.get(serial)
                if run is not None:
                    run["exit"] = rc
                    run["done"] = True
                    run["proc"] = None
        except Exception as e:  # noqa: BLE001  后台线程异常不能拖垮进程
            with self._monkey_lock:
                run = self._monkey_runs.get(serial)
                if run is not None:
                    run["error"] = "测试异常：%s" % e
                    run["done"] = True
                    run["proc"] = None
        finally:
            with contextlib.suppress(Exception):
                if proc is not None and proc.poll() is None:
                    proc.terminate()
            self._push_monkey_state()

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
            return {"ok": False, "reason": "shutting_down"}
        target = (serial or "").strip()
        targets = [target] if target else self._target_serials(None)
        if not targets:
            return {"ok": False, "reason": "请先勾选设备"}

        with self._monkey_lock:
            running = [s for s in targets
                       if s in self._monkey_runs
                       and not self._monkey_runs[s].get("done", False)]
        if not running:
            return {"ok": True, "stopped": [], "note": "没有正在运行的 monkey"}

        failed = []
        for s in running:
            with self._monkey_lock:
                run = self._monkey_runs.get(s)
                proc = run.get("proc") if run else None
                if run is not None:
                    run["stopped"] = True
            try:
                subprocess.run(
                    [self._adb_argv(), "-s", s, "shell", monkey_core.STOP_SCRIPT],
                    **adb_kwargs(15))
            except Exception as e:  # noqa: BLE001  单台失败不影响其它设备
                failed.append("%s：%s" % (s, e))
            if proc is not None:
                with contextlib.suppress(Exception):
                    proc.terminate()
        self._push_monkey_state()
        self._push_status("info", "已请求停止 Monkey：%s" % ", ".join(running))
        if failed:
            return {"ok": False, "reason": "停止失败：" + "；".join(failed)}
        return {"ok": True, "stopped": running}

    def _monkey_cleanup(self):
        """关闭窗口兜底：终止本地进程并通知设备停止（供 shutdown 调用）。"""
        with self._monkey_lock:
            items = [(s, r.get("proc")) for s, r in self._monkey_runs.items()
                     if not r.get("done", False)]
        for s, proc in items:
            with contextlib.suppress(Exception):
                subprocess.run(
                    [self._adb_argv(), "-s", s, "shell", monkey_core.STOP_SCRIPT],
                    **adb_kwargs(8))
            if proc is not None:
                with contextlib.suppress(Exception):
                    proc.terminate()
            with self._monkey_lock:
                run = self._monkey_runs.get(s)
                if run is not None:
                    run["done"] = True
                    run["stopped"] = True
                    run["proc"] = None
