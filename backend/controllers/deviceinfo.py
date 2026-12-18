"""backend.controllers.deviceinfo —— 设备信息 / 诊断包"""

from backend.controller import (
    adb_kwargs,
    devinfo,
    diag,
    get_pref,
    subprocess,
)
from core import screenparams

# 拿 adb_io_lock 的等待上限（秒）：设备信息 / 侧栏概览会跑 `getprop + wm +
# dumpsys battery + df + cat /proc/...` 这条较重的 shell；它与 5s 轮的
# `adb devices` 或其他 shell 并发时，部分车机 adbd 会直接断链。宁可稍等或在
# 明显繁忙时返回「稍后再试」，也不要叠在轮询 / 命令上一起压 USB。
_INFO_LOCK_TIMEOUT_S = 5.0


class DeviceInfoMixin:
    """设备信息、诊断包收集。"""

    def device_info(self, serial):
        """一次 adb shell 取回型号 / 版本 / 分辨率 / 电量 / 存储 / 内存。"""
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        s = (serial or "").strip()
        if not s:
            return {"ok": False, "reason": "请先选择设备"}
        lock = getattr(self.devices, "adb_io_lock", None)
        acquired = False
        if lock is not None:
            try:
                acquired = lock.acquire(timeout=_INFO_LOCK_TIMEOUT_S)
            except Exception:  # noqa: BLE001  锁实现异常按忙碌处理，不能拖垮请求
                acquired = False
            if not acquired:
                return {"ok": False, "reason": "设备正忙（其他操作进行中），请稍后再试"}
        try:
            try:
                r = subprocess.run(
                    [self._adb_argv(), "-s", s, "shell", devinfo.SCRIPT],
                    **adb_kwargs(20))
            except subprocess.TimeoutExpired:
                return {"ok": False, "reason": "读取设备信息超时（设备可能无响应）"}
            except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                return {"ok": False, "reason": f"读取设备信息失败：{e}"}
        finally:
            if acquired:
                lock.release()
        info = devinfo.parse_info(r.stdout or "")
        # adb shell 会把设备端的报错并进 **stdout**（`error: closed`、
        # `sh: xxx: not found` 都在这一路），所以不能拿「stdout 是否为空」判断
        # 成败：报错落在 stdout 时，它会被当正常的 getprop 输出解析，弹窗里是
        # 一排全空的信息行 —— 用户看不到任何原因，只会以为设备就是这样。
        # 判据改为「解析出了内容」：真读到东西（哪怕 rc 非 0）照常展示。
        if r.returncode != 0 and not any(v for _k, v in devinfo.rows(info)):
            detail = ((r.stderr or "").strip() or (r.stdout or "").strip()
                      or "设备未返回内容")[:160]
            return {"ok": False, "reason": f"读取设备信息失败：{detail}"}
        rows = devinfo.rows(info)
        return {"ok": True, "serial": s, "info": info,
                "rows": [[k, v] for k, v in rows],
                # 全量属性：同一次 adb 已读回，前端「查看全部属性」直接用，
                # 不再单独跑一次 getprop（耗时且会在设备上多开一个进程）。
                "props": devinfo.all_props(r.stdout or ""),
                "text": devinfo.as_text(info)}

    def device_overview(self, serial):
        """侧栏「设备概览」精简接口：复用 device_info 的同一次解析，但只返回
        侧栏展示需要的少量字段，避免把全量 getprop（几十项）和文本摘要经桥接
        传给前端。失败原因与 device_info 保持一致。"""
        full = self.device_info(serial)
        if not full.get("ok"):
            return full
        info = full.get("info") or {}
        keys = (
            "ro.product.model",
            "ro.build.version.release",
            "ro.build.version.sdk",
            "ro.product.cpu.abi",
            "resolution",
            "resolution_override",
            "density",
            "battery_level",
            "battery_status",
            "battery_temp",
            "storage_total_kb",
            "storage_used_kb",
            "storage_avail_kb",
        )
        return {
            "ok": True,
            "serial": full.get("serial", serial),
            "info": {k: info.get(k, "") for k in keys},
        }

    def _screen_target(self, serial):
        """屏幕参数作用的目标设备：指定优先，否则第一台受控设备。"""
        target = (serial or "").strip()
        if target:
            return target
        selected = self._target_serials(None)
        return selected[0] if selected else ""

    def screen_params_set(self, serial=None, size=None, density=None):
        """临时改分辨率 / 密度（wm size / wm density）；参数严格白名单校验。

        改动是临时的（重启或 wm reset 即恢复物理值），不写设备任何分区。
        size 形如 720x1280，density 是 48~640 的整数，至少一个非空。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        script = screenparams.build(size, density)
        if script is None:
            return {"ok": False, "reason": "参数不合法：分辨率需形如 720x1280，密度需为 48~640 的整数"}
        target = self._screen_target(serial)
        if not target:
            return {"ok": False, "reason": "请先勾选设备"}
        try:
            r = subprocess.run(
                [self._adb_argv(), "-s", target, "shell", script],
                **adb_kwargs(15))
        except subprocess.TimeoutExpired:
            return {"ok": False, "reason": "操作超时（设备可能无响应）"}
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return {"ok": False, "reason": f"设置屏幕参数失败：{e}"}
        if getattr(r, "returncode", 0) != 0:
            detail = ((r.stderr or "").strip() or (r.stdout or "").strip())
            if detail:
                return {"ok": False, "reason": detail[:160]}
        return {"ok": True, "serial": target, "size": size or "",
                "density": density or "", "changed": True}

    def screen_params_reset(self, serial=None):
        """恢复物理分辨率与密度（wm size reset / wm density reset）。

        两条都是系统原生 reset，不需要记住改之前的值。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        target = self._screen_target(serial)
        if not target:
            return {"ok": False, "reason": "请先勾选设备"}
        try:
            r = subprocess.run(
                [self._adb_argv(), "-s", target, "shell", screenparams.RESET_SCRIPT],
                **adb_kwargs(15))
        except subprocess.TimeoutExpired:
            return {"ok": False, "reason": "操作超时（设备可能无响应）"}
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return {"ok": False, "reason": f"恢复屏幕参数失败：{e}"}
        if getattr(r, "returncode", 0) != 0:
            detail = ((r.stderr or "").strip() or (r.stdout or "").strip())
            if detail:
                return {"ok": False, "reason": detail[:160]}
        return {"ok": True, "serial": target, "reset": True}

    def diag_options(self):
        """诊断包卡的默认值（来自 config.json，单一数据源）。"""
        try:
            lines = get_pref("diag_logcat_lines", diag.DEFAULT_LOGCAT_LINES)
            with_log = bool(get_pref("diag_with_logcat", True))
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            lines, with_log = diag.DEFAULT_LOGCAT_LINES, True
        return {"ok": True,
                "with_logcat": with_log,
                "logcat_lines": diag.clamp_lines(lines),
                "max_lines": diag.MAX_LOGCAT_LINES,
                "running": self._diag_running}

    def diag_collect(self, serial=None, with_logcat=None, logcat_lines=None):
        """对勾选（或指定）设备各收集一个诊断包。

        单设备 3~6 秒（logcat 尾部 2000 行占大头），故整批丢进一条后台线程顺序
        执行，主线程立刻返回；完成/失败经 status + diag_state 事件回报。

        与截图不同，这里**不做多线程并行**：诊断包是 adb 密集操作，多台设备并行
        只会在 adb 的调用队列里互相排队，还会让 logcat 尾部的时间点对不齐。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        serials = self._target_serials(serial)
        if not serials:
            self._push_status("err", "⚠ 收集诊断包前请先勾选至少一个设备。")
            return {"ok": False, "reason": "no_device"}
        # 参数一律在「置位 _diag_running」**之前**算好：读偏好 / 解析目录这两步
        # 只要抛一次异常，而 _diag_running 已经置位且没有 finally 兜着，这次
        # 收集就没开始 —— 之后每一次点击都被下面的 busy 判断挡回去，提示写着
        # 「请等当前这一批完成」，可那一批根本不存在，永远等不到；按钮也一直停在
        # 禁用态，只能重启程序。
        if with_logcat is None:
            with_logcat = bool(get_pref("diag_with_logcat", True))
        lines = diag.clamp_lines(
            logcat_lines if logcat_lines is not None
            else get_pref("diag_logcat_lines", diag.DEFAULT_LOGCAT_LINES))
        save_dir = self._default_save_dir()
        with self._diag_lock:
            if self._diag_running:
                # 已经在收集：直接拒绝并说明，不要排队 —— 排队会让用户以为
                # 「点了两下，出了两个包」，而第二个包的时间点是几分钟后的。
                self._push_status("info", "ℹ 诊断包正在收集中，请等当前这一批完成。")
                return {"ok": False, "reason": "busy"}
            self._diag_running = True
        try:
            self.bus.push("diag_state", {"running": True})
            self._push_status(
                "info", f"开始收集诊断包：{len(serials):d} 台设备（{f'含 logcat 尾部 {lines:d} 行' if with_logcat else '不含 logcat'}）")
            self.workers.spawn("diag", self._do_diag, serials, save_dir,
                               bool(with_logcat), lines)
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            # 线程起不来（线程数耗尽 / 内存告急）：状态位已置、running=true 已
            # 广播，不在这里回滚就是上面说的「永久锁死」。apk 安装早已有这层
            # 保护，诊断包当时漏了。
            with self._diag_lock:
                self._diag_running = False
            self.bus.push("diag_state", {"running": False})
            self._push_toast("err", f"⚠ 无法启动诊断包收集：{e}")
            return {"ok": False, "reason": "spawn_error", "error": str(e)}
        return {"ok": True, "devices": serials}

    def _do_diag(self, serials, save_dir, with_logcat, lines):
        """逐台收集诊断包（后台线程）；每台一条结果，收尾复位按钮态。"""
        ok_count, failed, paths = 0, [], []
        try:
            for s in serials:
                if self.state.shutting_down:
                    return
                try:
                    path, manifest, err = diag.collect(
                        self._adb_argv(), s, save_dir,
                        with_logcat=with_logcat, logcat_lines=lines)
                except Exception as e:      # 兜底：诊断包异常不能拖垮整批  # noqa: BLE001
                    path, manifest, err = None, None, f"内部错误：{e}"
                if err or not path:
                    failed.append("{}：{}".format(s, err or "未知原因"))
                    self._push_status("err", "⚠ 诊断包失败 {}：{}".format(s, err or "未知原因"))
                    continue
                ok_count += 1
                paths.append(path)
                self.bus.push("tool", {"type": "diag", "serial": s,
                                       "path": path})
                self._push_status("ok", diag.summary_line(path, manifest))
        finally:
            with self._diag_lock:
                self._diag_running = False
            self.bus.push("diag_state", {"running": False})
        if ok_count and not failed:
            self._push_toast("ok", f"✓ 诊断包已生成 {ok_count:d} 个，保存目录 {save_dir}")
        elif ok_count and failed:
            self._push_toast(
                "warn", f"⚠ 诊断包：{ok_count:d} 成功 / {len(failed):d} 失败（{'；'.join(failed)[:120]}）")
        elif failed:
            self._push_toast("err", "⚠ 诊断包收集失败：{}".format("；".join(failed)[:160]))
