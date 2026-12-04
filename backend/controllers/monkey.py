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

from backend.controller import (
    adb_kwargs,
    re,
    subprocess,
    time,
    unique_path,
)
from core import monkey as monkey_core
from core import monkey_report
from core.constants import adb_popen_kwargs
from core.longpath import long_path

_OUTPUT_KEEP = 200        # 每台设备保留的输出尾部行数
_PUSH_INTERVAL = 0.8      # 状态广播最小间隔（秒），避免输出洪流刷屏
_WATCH_INTERVAL = 0.5     # 定时自动停止看门狗检查间隔（秒）
_EVENTS_RE = re.compile(r"Events injected:\s*(\d+)")
# 每次启动分配唯一 token：worker 只在自己仍是该设备的最新会话时才写状态，
# 避免「停止后旧 worker 尚未退出 + 立即重启」时旧线程把输出写进新会话。
_RUN_TOKENS = itertools.count(1)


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
                     kill_process_after_error=False, duration=None):
        """对勾选（或指定）设备启动 monkey 压力测试。

        参数全部经 core.monkey 白名单校验；校验失败**不启动任何 adb 进程**。
        返回的 devices 为实际启动的设备（已在跑的同名设备跳过，不会叠加两条）。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        params, err = monkey_core.normalize(
            packages=packages, event_count=event_count, throttle=throttle,
            seed=seed, verbose=verbose, pct=pct, duration=duration,
            ignore_crashes=ignore_crashes, ignore_timeouts=ignore_timeouts,
            ignore_security=ignore_security,
            monitor_native_crashes=monitor_native_crashes,
            kill_process_after_error=kill_process_after_error)
        if err:
            return {"ok": False, "reason": err}
        script = monkey_core.build(params)
        desc = monkey_core.describe(params)
        duration_s = params["duration"]
        if duration_s:
            desc += f"（定时 {duration_s} 秒）"

        target = (serial or "").strip()
        targets = [target] if target else self._target_serials(None)
        if not targets:
            return {"ok": False, "reason": "请先勾选设备"}

        started = []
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
                self._monkey_runs[s] = {
                    "script": script, "desc": desc, "proc": None,
                    "started": now, "done": False, "exit": None,
                    "events": 0, "crashes": 0, "anrs": 0,
                    "output": [], "stopped": False, "error": "",
                    "duration": duration_s,
                    "deadline": (now + duration_s) if duration_s else None,
                    "auto_stopped": False, "token": token,
                }
                started.append((s, token))
        if not started:
            return {"ok": False, "reason": "所选设备已在运行 monkey"}

        for s, token in started:
            try:
                # key 带 token：旧会话 worker 尚未退出时也能起新的，不被去重挡住。
                self.workers.spawn(f"monkey_{s}_{token}", self._monkey_worker,
                                   s, script, desc, token)
            except Exception as e:  # noqa: BLE001  线程起不来必须回滚占位状态
                with self._monkey_lock:
                    run = self._monkey_runs.get(s)
                    if (run is not None and run.get("token") == token
                            and run.get("proc") is None):
                        run["done"] = True
                        run["error"] = f"无法启动测试线程：{e}"
                started = [x for x in started if x[0] != s]
        if not started:
            return {"ok": False, "reason": "无法启动 monkey 测试线程"}
        # 定时自动停止：一条共享看门狗线程盯所有带 deadline 的设备；它只检查
        # 到点后调 monkey_stop，不重复起 adb（有多台需要停时一次批量停）。
        if duration_s:
            self.workers.spawn("monkey_watchdog", self._monkey_watchdog)
        devices = [s for s, _ in started]
        self._push_monkey_state()
        self._push_status("info", f"启动 Monkey：{desc}（{len(devices)} 台设备）")
        return {"ok": True, "devices": devices, "script": script, "desc": desc,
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

    def _monkey_worker(self, serial, script, desc, token):
        """单台设备的 monkey 后台线程：起进程、读输出、记统计、广播收尾。

        token 标识本次会话：仅当 self._monkey_runs[serial] 的 token 仍等于自己
        时才写状态；设备被停止后立即重启时，旧线程的残留输出不会污染新会话。
        """
        proc = None
        stale = False  # 是否已被新会话取代（旧线程不再碰任何状态）

        def current_run():
            """持锁返回本次会话的 run（若已被取代返回 None）。"""
            run = self._monkey_runs.get(serial)
            return run if (run is not None and run.get("token") == token) else None

        try:
            proc = subprocess.Popen(
                [self._adb_argv(), "-s", serial, "shell", script],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                **adb_popen_kwargs())
            with self._monkey_lock:
                run = current_run()
                if run is None:
                    stale = True
                    return
                run["proc"] = proc
            last_push = 0.0
            for raw in proc.stdout:
                line = (raw or "").rstrip("\r\n")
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
                run = current_run()
                if run is not None:
                    run["exit"] = rc
                    run["done"] = True
                    run["proc"] = None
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
            # 已被新会话取代：本进程的 stop 由新会话自己负责，旧线程只管收尾
            # 自己的 adb 子进程（若还活着），绝不碰全局状态。
            if not stale:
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
            self._push_status("warn", "⚠ 请先勾选设备再停止 Monkey。")
            return {"ok": False, "reason": "请先勾选设备"}

        with self._monkey_lock:
            running = [s for s in targets
                       if s in self._monkey_runs
                       and not self._monkey_runs[s].get("done", False)]
        if not running:
            return {"ok": True, "stopped": [], "note": "没有正在运行的 monkey"}

        return self._monkey_stop_batch(running)

    def _monkey_stop_batch(self, running, auto=False):
        """对给定的在跑设备列表执行停止（手动调用 / 定时看门狗共用）。

        auto=True 时额外标记 auto_stopped，供状态与报告区分「定时自动停止」。
        """
        failed = []
        for s in running:
            with self._monkey_lock:
                run = self._monkey_runs.get(s)
                proc = run.get("proc") if run else None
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
        self._push_monkey_state()
        if not auto:
            self._push_status("info", f"已请求停止 Monkey：{', '.join(running)}")
        if failed:
            return {"ok": False, "reason": "停止失败：" + "；".join(failed)}
        return {"ok": True, "stopped": running}

    def monkey_export_report(self, serial=None):
        """把当前各设备的 monkey 运行快照导出为一份文本报告，落盘到保存目录。

        返回 ``{"ok": True, "path", "devices", "crashes", "anrs"}``；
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
        self._push_status("ok", f"✓ Monkey 报告已生成：{path}")
        return {
            "ok": True, "path": path,
            "devices": [r.get("serial") for r in runs],
            "crashes": sum(int(r.get("crashes") or 0) for r in runs),
            "anrs": sum(int(r.get("anrs") or 0) for r in runs),
        }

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
