"""backend.controllers.apk —— APK 选择 / 安装"""

import contextlib

from backend.controller import (
    apkinfo,
    load_prefs,
    os,
    subprocess,
)
from core.constants import adb_popen_kwargs
from core.longpath import path_getsize, path_isfile

# 单次 adb install 的最长等待（秒）：大包 + 慢设备也够用；超时主动 kill，
# 不把 adb.exe 留在后台继续装。
APK_INSTALL_TIMEOUT = 300


class ApkMixin:
    """APK 选择/安装。"""

    def apk_pick(self):
        """弹原生文件对话框选一个 APK，只记路径（不读字节）。"""
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        path = self._open_dialog((("APK 安装包", "*.apk"),
                                  ("所有文件", "*.*")), "安装包 (*.apk)")
        if not path:
            return {"ok": False, "reason": "cancelled"}
        try:
            # 长路径安全：安装包可能放在很深的目录里（用户自己选的文件）。
            # getsize 对超长路径抛 OSError → 界面报「读取安装包失败」，
            # 真实原因（路径太长）一个字都没提。
            size = path_getsize(path)
        except OSError as e:
            return {"ok": False, "reason": f"读取安装包失败：{e}"}
        self._apk_path = path
        return {"ok": True, "path": path, "name": os.path.basename(path),
                "size": size, "size_text": apkinfo.format_size(size)}

    def apk_install(self, serial=None, replace=None, downgrade=None,
                    grant=None):
        """把选好的 APK 装到受控设备（每台一个后台 worker）。

        选项为 None 时取 config.json 里的默认值（界面上的勾选也会即时落盘，
        所以两条来源一致；显式传入则以传入为准）。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        path = self._apk_path
        if not path or not path_isfile(path):
            return {"ok": False, "reason": "请先选择 APK 安装包"}
        prefs = load_prefs()
        if replace is None:
            replace = bool(prefs.get("apk_replace", True))
        if downgrade is None:
            downgrade = bool(prefs.get("apk_downgrade", False))
        if grant is None:
            grant = bool(prefs.get("apk_grant", False))
        targets = self._target_serials(serial)
        if not targets:
            return {"ok": False, "reason": "请先在左侧勾选设备"}
        with self._apk_batch_lock:
            # 同一时刻只允许一批。worker 的 key 是 `apk_install_<serial>`，
            # 同一台设备上一批还没跑完时 spawn 会**复用存活线程**（不会真的
            # 再装一遍），可批次账已经被后一次点击重置——于是前一批的结果
            # 记进后一批的账里，界面提前收到 running=False，实际还在装。
            # 直接从源头拒绝第二次点击，比事后修补账面可靠。
            if self._apk_batch is not None:
                return {"ok": False,
                        "reason": "上一批安装还没结束，请等它完成后再装"}
            self._apk_batch = {
                "total": len(targets), "done": 0, "ok": 0,
                "failed": [], "seen": set(),
                "name": os.path.basename(path),
            }
        self.bus.push("apk_state", {"running": True})
        for s in targets:
            # key 带序列号：同一台设备连点两次不会叠加，不同设备互不阻塞
            try:
                self.workers.spawn("apk_install_" + s, self._do_apk_install, s,
                                   path, bool(replace), bool(downgrade),
                                   bool(grant))
            except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                # 线程起不来（进程线程数耗尽 / 内存告急）时把这台直接记成失败，
                # 让批次账能走到 done == total。否则 _apk_batch 永远挂着：之后
                # 每次「安装」都被上面那句「上一批安装还没结束」挡回去，
                # apk_state 也停在 running —— 安装功能彻底锁死，只能重启程序。
                self._apk_batch_done(
                    s, {"ok": False, "message": f"无法启动安装线程：{e}"}, path)
        self._push_status(
            "info", f"开始安装 {os.path.basename(path)} → {len(targets):d} 台设备（{'、'.join(['覆盖' if replace else '全新', '允许降级' if downgrade else '', '授予权限' if grant else '']).replace('、、', '、').strip('、')}）",
            toast=False)
        return {"ok": True, "count": len(targets)}

    def _do_apk_install(self, serial, path, replace, downgrade, grant):
        """单台设备的安装（后台线程）：失败不抛，结果进状态栏 + 批次账。"""
        res = {"ok": False, "code": "", "message": "安装未完成"}
        # 记账必须无条件发生（finally）：这个线程的任何一次「没记上账」都会让
        # _apk_batch 永远差一台，而 _apk_batch 非空时后续每次安装都被「上一批
        # 安装还没结束」挡回去 —— 安装功能就此锁死，只能重启程序。
        try:
            args = apkinfo.install_args(replace=replace, downgrade=downgrade,
                                        grant=grant)
            out, err = self._install_once(serial, args, path)
            res = apkinfo.parse_install_output(out + "\n" + err)
            # testOnly 调试包很常见（CI 出的包默认带 testOnly），遇上了自动
            # 加 -t 重试一次——比让用户自己看错误码再去查参数强得多。
            if (not res["ok"] and res.get("code") == "INSTALL_FAILED_TEST_ONLY"):
                self._push_status(
                    "warn", f"… {serial} 是 testOnly 包，改用 -t 重试")
                out2, err2 = self._install_once(serial, args + ["-t"], path)
                res = apkinfo.parse_install_output(out2 + "\n" + err2)
            if res["ok"]:
                self._push_status("ok", f"✓ 安装成功：{serial} ← {os.path.basename(path)}")
            else:
                self._push_status("err", "✗ 安装失败：{} — {}".format(serial, res["message"]), toast=True)
        except subprocess.TimeoutExpired:
            res = {"ok": False, "code": "",
                   "message": "安装超时（5 分钟）：包太大或设备 IO 卡住，可重试"}
            self._push_status("err", "✗ 安装失败：{} — {}".format(serial, res["message"]), toast=True)
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            res = {"ok": False, "code": "", "message": f"安装异常：{e}"}
            self._push_status("err", "✗ 安装失败：{} — {}".format(serial, res["message"]), toast=True)
        finally:
            self._apk_batch_done(serial, res, path)

    def _install_once(self, serial, args, path):
        """跑一次 ``adb install``，返回 ``(stdout, stderr)``。

        用 Popen + communicate(timeout) 而不是 ``subprocess.run``：安装可能持续
        几分钟，关窗时 run 无法中断；Windows 上 adb.exe 不会随父进程退出，会
        变成孤儿继续装。这里把进程登记到 ``_apk_install_procs``，shutdown 时
        统一 kill；超时也主动 kill + wait，同样不留孤儿。
        """
        cmd = [self._adb_argv(), "-s", serial] + list(args) + [path]
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            **adb_popen_kwargs())
        with self._apk_proc_lock:
            self._apk_install_procs.add(proc)
            shutting = self.state.shutting_down
        try:
            if shutting:
                # 关窗与「刚起好进程」的竞态窗口：登记后再查一次，避免
                # shutdown 的遍历已经走完、这个进程却没人收。
                with contextlib.suppress(Exception):
                    proc.kill()
                raise RuntimeError("程序正在关闭，已取消安装")
            out, err = proc.communicate(timeout=APK_INSTALL_TIMEOUT)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(Exception):
                proc.kill()
            with contextlib.suppress(Exception):
                proc.wait(timeout=2)
            raise
        finally:
            with self._apk_proc_lock:
                self._apk_install_procs.discard(proc)
            # 兜底：任何未预期异常（管道读写错误等）都不能留下活着的 adb。
            if proc.poll() is None:
                with contextlib.suppress(Exception):
                    proc.kill()
                with contextlib.suppress(Exception):
                    proc.wait(timeout=2)
        return out or "", err or ""

    def _apk_cancel_installs(self):
        """shutdown 专用：kill 全部在途安装进程，让 worker 立即收尾。"""
        with self._apk_proc_lock:
            procs = list(self._apk_install_procs)
            self._apk_install_procs.clear()
        for p in procs:
            with contextlib.suppress(Exception):
                p.kill()
        for p in procs:
            with contextlib.suppress(Exception):
                p.wait(timeout=2)

    def _apk_batch_done(self, serial, res, path):
        """批次汇总：全部设备到齐后弹一条 toast（不逐台刷屏）。"""
        with self._apk_batch_lock:
            b = self._apk_batch
            if not b:
                return
            seen = b.setdefault("seen", set())
            if serial in seen:
                return                          # 同一台被重复记账（防御）
            seen.add(serial)
            b["done"] += 1
            if res["ok"]:
                b["ok"] += 1
            else:
                b["failed"].append((serial, res["message"]))
            done, total = b["done"], b["total"]
            ok_count = b["ok"]
            failed = list(b["failed"])
            name = b["name"]
            if done < total:
                return
            self._apk_batch = None
        # 批次结束（成功 / 失败都算）：前端据此恢复「安装」按钮的可用态。
        # 不靠「状态文案里含『完成』」来判断——文案随时会改，事件才是契约。
        self.bus.push("apk_state", {"running": False})
        if failed:
            self._push_status(
                "warn", f"{name} 安装完成：{ok_count:d} 成功 / {len(failed):d} 失败（{'；'.join((f'{s}：{m}' for s, m in failed[:3]))}）",
                toast=True)
        else:
            self._push_status("ok", f"✓ {name} 已安装到 {ok_count:d} 台设备",
                              toast=True)
