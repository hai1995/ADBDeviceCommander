"""backend.controllers.settings —— 设置 / adb 状态 / Wi-Fi 无线调试"""

import contextlib
import socket
import threading
import time

from backend.controller import (
    MAX_ADB_DIRS,
    adb_dir_exists,
    adb_kwargs,
    apply_adb_dir,
    load_prefs,
    normalize_adb_dir,
    os,
    parse_adb_dirs,
    prefs_path,
    resolve_save_dir,
    save_prefs_checked,
    serialize_adb_dirs,
    subprocess,
    wifi,
)
from core import runtime_log as _rlog
from core import win_theme
from core.devices import parse_devices
from core.longpath import path_exists, path_isfile

# 前端上报节流：同一句错误 2s 内只落一条。前端事件处理器（尤其事件分发
# safeHandleEvent）可能在坏数据洪流里每 400ms 抛一次，不节流会把真正的
# 第一条错误冲掉，也让日志文件无谓膨胀。
_FRONTEND_LOG_LAST = {}
_FRONTEND_LOG_LOCK = threading.Lock()


def _adb_path_key(path):
    """adb 目录去重 / 比较用的键（Windows 大小写不敏感，分隔符归一）。"""
    d = normalize_adb_dir(path)
    if not d:
        return ""
    return os.path.normcase(os.path.normpath(d))


def _adb_server_probe(port=None):
    """探测本机 adb server 状态：``listening`` / ``down`` / ``unknown``。

    为什么不能简单返回 bool：`start-server` 只有在 server **确实不在**时才是
    安全的。连接被拒绝可以确定「不在」；但超时 / 权限受限 / EDR 拦截等异常
    只能说明「探测不了」，此时贸然 start-server 可能把别人正连着设备的 server
    杀掉（在安全软件管控的机器上并不罕见）。三态让调用方能对「不确定」保守处理。
    """
    if port is None:
        try:
            port = int(os.environ.get("ANDROID_ADB_SERVER_PORT", "5037"))
        except (TypeError, ValueError):
            port = 5037
    if not isinstance(port, int) or not 1 <= port <= 65535:
        port = 5037
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return "listening"
    except ConnectionRefusedError:
        return "down"
    except (OSError, ValueError):
        return "unknown"


# 无线连接状态轮询窗口：adb connect 成功后设备常先以 offline 出现（adbd 刚从
# USB 切到 TCP 模式，握手/认证尚未完成），需要等它变成 device；超时后再清理
# 陈旧 offline 条目重连一次。单测可 monkeypatch 为 0 避免等待。
WIFI_CONNECT_OFFLINE_WAIT_S = 6.0
WIFI_CONNECT_RETRY_WAIT_S = 4.0


def _wifi_tcp_open(host, port, timeout=0.3):
    """从电脑侧探测 host:port 是否可建立 TCP 连接（多网卡 IP 选择用）。"""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def _adb_server_listening(port=None):
    """本机 adb server 是否已在监听（纯 TCP 探测，不执行任何 adb 子命令）。

    为什么必须先探再决定要不要 `adb start-server`：那条命令**不是幂等的**。
    server 已经活着、只是正忙（ACK 超时）或客户端版本与 server 不一致时，
    adb 客户端会先 `host:kill` 杀掉在跑的 server 再拉起新的 —— 在途的
    `adb shell` / `adb connect` 长连接全部断开。用户侧的直观现象就是
    「一打开本程序，之前连着的设备就掉线了」。启动阶段只需知道 server 在不在：
    在就不再多此一举；不在才拉起（冷启数百 ms）。

    端口取 ANDROID_ADB_SERVER_PORT（用户自定义过就跟着走），否则 5037。
    只有「连接被拒绝」才算明确不在；探测超时 / 受限等不确定情况按「在」处理，
    宁可跳过预热，也不冒杀掉正在服务的 server 的风险（首刷 `adb devices`
    会在 server 真不在时自行拉起）。
    """
    return _adb_server_probe(port) == "listening"


class SettingsMixin:
    """设置、adb 状态、Wi-Fi 无线调试。"""

    def save_settings(self, patch):
        """合并保存用户偏好；adb_dir 变更即时生效（前插到进程 PATH）。

        由前端在各偏好控件的 change / 保存时调用；返回合并后的完整设置。
        保存目录改这里后，default_save_dir / 各录制下载默认目录立即生效。
        """
        if not isinstance(patch, dict) or not patch:
            return {"ok": False, "reason": "empty_patch"}
        merged, wrote = save_prefs_checked(patch)
        if "adb_dir" in patch:
            apply_adb_dir(merged.get("adb_dir"))
            # 配置变更后立即回测一次，供前端即时更新关于页 / 引导文案
            merged["_adb_ok"] = self._probe_adb()["ok"]
        # 保存目录改动后立刻回报「本机实际生效的目录」：用户填了一个本机
        # 不存在的路径时，界面要马上说清已改用默认目录，而不是等下一次
        # 截图失败才发现（配置文件里的原值保持不动）。
        if "save_dir" in patch:
            # ensure_dir=True：用户在本机新填的路径本就不存在，这是正常
            # 流程 —— 顺手建出来（与旧行为一致：回退目录会被自动创建）。
            eff, note = resolve_save_dir(merged, ensure_dir=True)
            merged["_save_dir_effective"] = eff
            merged["_save_dir_note"] = note
        if not wrote:
            # 内存里已经生效（本次运行可用），但文件没写进去——重启就没了。
            # 早前这里无条件回 ok=True，用户改完主题 / 保存目录 / 投屏参数，
            # 界面一切正常，第二天打开又是旧设置，且没有任何线索可查。
            # 典型场景：程序放在 Program Files，或 config.json 被标成只读。
            note = ("设置未能写入 {}（目录只读 / 文件被占用 / 磁盘已满？），"
                    "本次改动只在当前运行生效，重启后会恢复原值。"
                    "可把程序放到可写目录，或去掉 config.json 的只读属性后重试。".format(prefs_path()))
            merged["_persist_ok"] = False
            merged["_persist_note"] = note
            self._push_toast("err", "⚠ " + note)
        return {"ok": True, "settings": merged}

    # ------------------------------------------------------------------
    # adb 多路径管理（关于页下拉）
    # 约定：adb_dir = 当前生效路径（空 = 系统 PATH），adb_dirs = 候选列表。
    # ------------------------------------------------------------------
    def _adb_list_payload(self, paths, active, info=None):
        """拼装供下拉渲染的统一载荷。"""
        if info is None:
            info = self._probe_adb()
        return {
            "ok": True,
            "active": active,
            "paths": [{"path": p, "exists": adb_dir_exists(p)} for p in paths],
            "adb": {"ok": info["ok"], "version": info["version"],
                    "path": info["path"]},
        }

    def adb_path_list(self):
        """列出候选 adb 路径 + 当前生效项 + adb 可用性（关于页下拉数据源）。

        读操作不写盘：老配置里 adb_dir 有值但不在候选列表时，虚拟地补到最前，
        等用户下次 add/select/remove 时再一并落盘规整。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        settings = load_prefs()
        active = normalize_adb_dir(settings.get("adb_dir", ""))
        paths = parse_adb_dirs(settings.get("adb_dirs", ""))
        if active and not any(_adb_path_key(p) == _adb_path_key(active) for p in paths):
            paths = [active] + paths
        return self._adb_list_payload(paths, active)

    def _adb_has_exe(self, d):
        """目录里是否放着一个 adb / adb.exe（防呆：别把空目录加成路径）。"""
        if not d:
            return False
        idx = max(d.rfind("/"), d.rfind("\\"))
        base = d[idx + 1:] if idx >= 0 else d
        if base.lower() in ("adb.exe", "adb"):
            return True
        for name in ("adb.exe", "adb"):
            if path_isfile(os.path.join(d, name)):
                return True
        return False

    def adb_path_add(self, path):
        """把一个 adb 目录加入候选列表（去重 / 存在性校验 / 上限）。

        只登记、不切换：切换由下拉的 adb_path_select 单独触发，语义清晰。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        d = normalize_adb_dir(path)
        if not d:
            return {"ok": False, "reason": "empty"}
        if not adb_dir_exists(d):
            return {"ok": False, "reason": "not_found", "path": d}
        if not self._adb_has_exe(d):
            return {"ok": False, "reason": "no_adb", "path": d}
        settings = load_prefs()
        paths = parse_adb_dirs(settings.get("adb_dirs", ""))
        active = normalize_adb_dir(settings.get("adb_dir", ""))
        dup = any(_adb_path_key(p) == _adb_path_key(d) for p in paths)
        if not dup:
            if len(paths) >= MAX_ADB_DIRS:
                return {"ok": False, "reason": "limit", "max": MAX_ADB_DIRS}
            paths.append(d)
        merged, wrote = save_prefs_checked({"adb_dirs": serialize_adb_dirs(paths)})
        if not wrote:
            self._push_toast("err", "⚠ adb 候选路径已加入本次会话，但写入 "
                             + prefs_path() + " 失败，重启后会丢失（目录只读？）")
        result = self._adb_list_payload(parse_adb_dirs(merged.get("adb_dirs", "")), active)
        result["added"] = not dup
        return result

    def adb_path_pick(self):
        """弹原生「选择文件夹」对话框，返回选中的 adb 目录（取消 / 不支持返回 ok=False）。"""
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        try:
            from backend.controllers.file import _pick_folder
        except Exception:  # noqa: BLE001  对话框是锦上添花，取不到就如实报不支持
            return {"ok": False, "reason": "unsupported"}
        initial = normalize_adb_dir(load_prefs().get("adb_dir", ""))
        path, err = _pick_folder(initial or None)
        if not path:
            return {"ok": False, "reason": err or "cancelled"}
        return {"ok": True, "path": path}

    def adb_path_remove(self, path):
        """从候选列表移除一项。

        移除的是当前生效项时自动回退：还有候选就切到第一项，否则回到系统 PATH
        （adb_dir 置空），并走与下拉选择同一套「杀旧 → 生效新 → 刷设备」流程。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        target = normalize_adb_dir(path)
        settings = load_prefs()
        paths = parse_adb_dirs(settings.get("adb_dirs", ""))
        remaining = [p for p in paths
                     if _adb_path_key(p) != _adb_path_key(target)]
        if len(remaining) == len(paths):
            return {"ok": False, "reason": "not_in_list", "path": target}
        active = normalize_adb_dir(settings.get("adb_dir", ""))
        # 先落盘新列表，再决定是否切换当前生效项
        merged, wrote = save_prefs_checked(
            {"adb_dirs": serialize_adb_dirs(remaining)})
        if not wrote:
            self._push_toast("err", "⚠ 移除 adb 候选路径后写入 "
                             + prefs_path() + " 失败，重启后可能重现（目录只读？）")
        if _adb_path_key(active) == _adb_path_key(target):
            # 回退项也必须是可用的：候选目录可能事后被删除 / 移走，直接切过去
            # 会「先杀 server 再失败」。没有可用候选就回到系统 PATH。
            fallback = next((p for p in remaining if self._adb_has_exe(p)), "")
            return self._do_switch_adb(fallback, remaining)
        return self._adb_list_payload(parse_adb_dirs(merged.get("adb_dirs", "")), active)

    def adb_path_select(self, path):
        """下拉选中某项后切换生效。空串 = 回到系统 PATH。

        真正干活在 _do_switch_adb：杀掉旧 adb server → 让新目录在 PATH 生效
        → 用新 adb 拉起 server → 回测 → 刷新设备列表。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        d = normalize_adb_dir(path)
        if d and not adb_dir_exists(d):
            return {"ok": False, "reason": "not_found", "path": d}
        settings = load_prefs()
        paths = parse_adb_dirs(settings.get("adb_dirs", ""))
        if d and not any(_adb_path_key(p) == _adb_path_key(d) for p in paths):
            paths.append(d)          # 老配置的 active / 手填路径：顺手纳入列表
        return self._do_switch_adb(d, paths)

    def _do_switch_adb(self, target, paths):
        """切换 adb 生效路径的内部实现，返回统一载荷。"""
        # 防呆：录屏 / 落盘抓取 / 长连接监控进行中时杀 server 会掐断在途会话，
        # 明确拒绝切换并说清原因，而不是让用户的录制悄悄失败。
        with contextlib.suppress(Exception):
            if self._has_inflight_adb_sessions():
                return {"ok": False, "reason": "busy",
                        "message": "正在录屏 / 抓取日志，先停止后再切换 adb 路径"}
        old = getattr(self.state, "adb_path", "") or "adb"
        # 先确认目标可用，再动 kill-server：目标目录被删 / 里面没有 adb 时，
        # 一旦先杀了 server，所有设备会白白掉线，而新 server 又起不来（之后
        # 每条 adb 命令都失败）。候选列表里的路径可能事后被用户移走，必须
        # 在切换入口再校验一次。
        if target and not (adb_dir_exists(target) and self._adb_has_exe(target)):
            return {"ok": False,
                    "reason": "no_adb" if adb_dir_exists(target) else "not_found",
                    "path": target}
        # 1) 杀掉旧 server（用当前 PATH 里的旧 adb），best-effort
        with contextlib.suppress(Exception):
            subprocess.run([old, "kill-server"], **adb_kwargs(8))
        # 2) 让新目录在进程 PATH 生效（apply_adb_dir 会摘掉上一次的前插目录）
        apply_adb_dir(target)
        # 3) 用新 adb 拉起 server（best-effort），再回测实际可用性
        new = getattr(self.state, "adb_path", "") or "adb"
        with contextlib.suppress(Exception):
            subprocess.run([new, "start-server"], **adb_kwargs(10))
        info = self._probe_adb()
        # 4) 持久化当前生效项 + 规整后的候选列表
        merged, wrote = save_prefs_checked(
            {"adb_dir": target, "adb_dirs": serialize_adb_dirs(paths)})
        if not wrote:
            self._push_toast("err", "⚠ adb 路径本次已在进程内生效，但写入 "
                             + prefs_path() + " 失败，重启后可能恢复原值（目录只读？）")
        # 5) 立刻用新 adb 刷一次设备列表（独立 key，避开自动刷新互斥）
        self.workers.spawn("adb_switch_refresh", self.devices.refresh,
                           self._adb_argv(), True)
        result = self._adb_list_payload(
            parse_adb_dirs(merged.get("adb_dirs", "")), target, info)
        result["message"] = ("已切换到系统 PATH" if not target
                             else "已切换到 " + target)
        return result

    def set_theme(self, mode):
        """切换界面主题时联动原生标题栏（只有 Windows 才绘制标题栏，非 Windows 静默）。

        mode: "dark" / "light" / "system"。前端已负责把主题落盘、给 <html> 套
        data-theme、并解析 system → 实际深浅；这里只管让原生标题栏配色跟上。
        system 在 Windows 上读注册表解析为实际深浅。返回里带上 win_theme 的实际
        结果便于排查，但「非 Windows 不支持」是预期内，不当作失败。
        """
        if mode not in ("dark", "light", "system"):
            self._push_status("err", f"⚠ 主题切换失败：未知的取值 {mode}")
            return {"ok": False, "reason": "invalid_mode", "mode": mode}
        try:
            res = win_theme.apply_for_mode(mode, pid=os.getpid())
        except Exception as e:  # 标题栏配色是锦上添花，任何异常都不能影响切换  # noqa: BLE001
            self._push_status(
                "err", f"⚠ 原生标题栏配色未能应用（界面主题已切换）：{e}")
            return {"ok": False, "reason": "apply_failed", "mode": mode,
                    "error": str(e)}
        # 非 Windows 上 win_theme 恒返回 unsupported —— 那是预期内，不算失败。
        applied = bool(res.get("ok")) or res.get("reason") == "unsupported"
        return {"ok": applied, "mode": mode, "title_bar": res}

    def config_info(self):
        """配置文件信息（关于页展示用）。

        返回 {path, exists, save_dir, save_dir_effective, note}：
          * path —— config.json 的绝对路径，用户拷走它即可在别的电脑同步；
          * exists —— 文件是否已存在（首次运行时尚未生成）；
          * save_dir —— 配置文件里记录的原值（可能是别的电脑的路径）；
          * save_dir_effective —— 本机实际生效的目录（原值不可用时的回退结果）；
          * note —— 回退提示文案（一切正常时为 None）。
        """
        settings = load_prefs()
        eff, note = resolve_save_dir(settings)
        p = prefs_path()
        return {
            "ok": True,
            "path": p,
            "exists": path_exists(p),
            "save_dir": settings.get("save_dir", ""),
            "save_dir_effective": eff,
            "note": note,
        }

    def runtime_log_info(self):
        """运行日志的状态（设置→配置页展示）。

        日志同时记在进程内存环形缓冲和按天切分的文件里；这里返回缓冲行数、
        日志目录与当前文件路径，供前端展示「日志目录 · 今日 N 条」并支持
        一键打开目录（现场排障时用户直接把文件发回）。
        """
        return {
            "ok": True,
            "mode": "memory+file",
            "count": _rlog.count(),
            "max": _rlog._MAX_RECORDS,
            "dir": _rlog.log_dir(),
            "file": _rlog.current_file(),
            "keep": _rlog._KEEP_DAYS,
        }

    def open_log_dir(self):
        """在系统文件管理器里打开运行日志目录（未就绪时即时创建）。"""
        return self.open_save_dir(_rlog.log_dir())

    def runtime_log_recent(self, limit=400):
        """读取环形缓冲里最近的运行日志行（旧→新），供「查看日志」弹窗展示。

        写入时已统一脱敏（凭据打码 / 字段截断），这里原样返回不再加工，
        保证用户复制出去的内容与程序内记录完全一致。
        """
        try:
            n = int(limit)
        except (TypeError, ValueError, OverflowError):
            # OverflowError：JSON 里的 1e999 会被解析成 Infinity，int(inf) 抛它，
            # 漏捕获会穿透成「参数格式不正确」；本方法契约是非数字一律回退默认。
            n = 400
        n = max(0, min(n, _rlog._MAX_RECORDS))
        lines = _rlog.recent(n)
        return {
            "ok": True,
            "count": _rlog.count(),
            "returned": len(lines),
            "lines": lines,
            "text": "\n".join(lines),
        }

    def report_frontend_log(self, level, message, extra=None):
        """前端 JS 异常上报（window.onerror / unhandledrejection / 调用失败）。

        这是「界面没反应但后端一切正常」类问题的唯一证据来源：WebView2 的
        控制台用户看不到，不落盘就只能让用户描述现象猜。上报内容一律视为
        不可信输入：限长、限字段数、统一脱敏后再写。
        """
        lv = str(level or "error").lower()
        if lv not in ("debug", "info", "warn", "error"):
            lv = "error"
        text = _rlog.redact(message, limit=400)
        now = time.monotonic()
        key = (lv, text[:120])
        with _FRONTEND_LOG_LOCK:
            if now - _FRONTEND_LOG_LAST.get(key, 0.0) < 2.0:
                return {"ok": True, "dedup": True}
            _FRONTEND_LOG_LAST[key] = now
            if len(_FRONTEND_LOG_LAST) > 500:
                _FRONTEND_LOG_LAST.clear()
        # 键名与 event() 的保留参数冲突（level/message/scope/action）时，
        # `**fields` 会抛 TypeError 让整条上报丢失（前端还以为是网络问题）。
        # 加前缀保留信息，而不是干脆丢掉。
        reserved = ("level", "message", "scope", "action", "src")
        fields = {}
        if isinstance(extra, dict):
            for k in list(extra)[:10]:
                key = _rlog.redact(k, 40)
                if key in reserved or key.startswith("x_"):
                    key = "x_" + key
                fields[key] = _rlog.redact(extra[k], limit=120)
        _rlog.event("frontend", "report", level=lv, message=text, **fields)
        return {"ok": True}

    def adb_status(self):
        """adb 可用性（路径 / 版本），about 页配置后即时刷新用。"""
        info = self._probe_adb()
        return {"ok": info["ok"], "path": info["path"],
                "version": info["version"]}

    def _probe_adb(self):
        """探测当前 adb 是否可用，返回 {ok, path, version}。"""
        path = getattr(self.state, "adb_path", "") or "adb"
        with contextlib.suppress(Exception):
            r = subprocess.run([path, "version"], **adb_kwargs(8))
            if r.returncode == 0:
                lines = [ln.strip() for ln in (r.stdout or "").splitlines()
                         if ln.strip()]
                ver = next(
                    (ln for ln in lines if ln.lower().startswith("version")),
                    lines[0] if lines else "adb version")
                return {"ok": True, "path": path, "version": ver}
        return {"ok": False, "path": path, "version": ""}

    def _adb_found(self):
        """adb 可执行文件是否找得到（纯 PATH 文件查找，不跑子进程，毫秒级）。

        boot 阶段用它代替 _probe_adb：`adb version` 子进程在 adb 异常时会卡满
        8 秒超时，不能把界面就绪押在它身上。真实版本号由 _prewarm_adb_server
        在后台探测后推 adb_info 事件补上。
        """
        import shutil
        path = getattr(self.state, "adb_path", "") or "adb"
        try:
            return bool(shutil.which(path))
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return False

    def _prewarm_adb_server(self):
        """后台探测真实 adb 版本；server 确实不在时才拉起它。失败静默。

        server 冷启一次要数百 ms，由「启动后第一次截图」承担这笔钱会很莫名；
        在 boot 的后台线程里提前拉起来，用户点截图时它一定已在。

        **不再无条件跑 `adb start-server`**（修复「一打开程序设备就掉线」）：
        用户机器上 adb server 往往已由 Android Studio / 手动 adb connect 启动、
        设备正连着。`start-server` 并非幂等 —— server 忙得 ACK 超时或客户端
        版本不一致时，adb 会先 kill 掉它再拉起，所有已连接的设备随之掉线。
        这里先用纯 TCP 探测判断 server 在不在（见 _adb_server_probe）：
        在则跳过，不在才拉起。**探测超时 / 被拦截等不确定情况也跳过**——
        首刷设备的 `adb devices -l` 会在 server 真不在时自行拉起，
        而贸然 start-server 可能把正在服务的 server 杀掉。

        boot 阶段的 adb 状态只是文件级查找（_adb_found），真实版本号在这里
        用 `adb version` 探测（后台线程，即使卡满超时也不挡界面）：探测到就
        写进 prefs 缓存（下次启动的 boot 直接展示），并推 adb_info 事件让
        前端关于页把缓存版本 / 路径替换成真实版本。
        """
        state = _adb_server_probe()
        if state == "down":
            _rlog.event("adb", "prewarm_start_server", level="INFO",
                        reason="port_closed")
            with contextlib.suppress(Exception):
                subprocess.run(
                    [getattr(self.state, "adb_path", "") or "adb", "start-server"],
                    **adb_kwargs(10))
        elif state == "unknown":
            _rlog.event("adb", "prewarm_skip_start_server", level="WARNING",
                        reason="probe_unknown")
        try:
            info = self._probe_adb()
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return
        if info["ok"] and info["version"]:
            with contextlib.suppress(Exception):
                if load_prefs().get("adb_version_cache", "") != info["version"]:
                    save_prefs_checked({"adb_version_cache": info["version"]})
        with contextlib.suppress(Exception):
            self.bus.push("adb_info", {
                "ok": info["ok"], "path": info["path"],
                "version": info["version"]})

    def _target_serials(self, serial):
        # 共享入口：非文本 serial 一律视为未指定合法设备，避免畸形 JSON
        # 顺着 adb 参数 / 用户提示文案往下漏（如「✗ inf 开启无线调试失败」）。
        if serial is not None and not isinstance(serial, str):
            return []
        if serial:
            return [serial]
        return self.devices.selected_serials()

    def _adb_argv(self):
        """当前 adb 可执行文件（-s 之外的所有 adb 调用都走这里）。"""
        return getattr(self.state, "adb_path", "") or "adb"

    def _wifi_default_port(self):
        try:
            return int(load_prefs().get("wifi_port", wifi.DEFAULT_PORT))
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return wifi.DEFAULT_PORT

    def _wifi_recent(self):
        try:
            raw = load_prefs().get("wifi_recent", "")
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            raw = ""
        return wifi.recent_from_pref(raw)

    def _wifi_remember(self, addr):
        """把地址写进「最近连接」（config.json），并记住端口。"""
        recent = wifi.add_recent(self._wifi_recent(), addr)
        patch = {"wifi_recent": wifi.recent_to_pref(recent)}
        # 只有地址里真的写了端口才更新 wifi_port。mDNS 服务名（Android 11+ 的
        # 无线调试）不带端口，split_endpoint 会回落到默认 5555 —— 照抄就会把
        # 用户自定义过的端口悄悄改回 5555。
        if wifi.has_explicit_port(addr):
            patch["wifi_port"] = wifi.split_endpoint(addr)[1]
        # 配置只读时**不能让连接本身失败**，但也绝不能说没事：这条地址本该出现在
        # 「最近连接」里，下次进来却发现是空的 —— 用户会以为程序没记住，只能重敲。
        try:
            wrote = save_prefs_checked(patch)[1]
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            wrote = False
            self._push_status("warn", f"⚠ 已连接，但保存「最近连接」时出错：{e}")
            return recent
        if not wrote:
            self._push_status(
                "warn", "⚠ 已连接，但「最近连接」没能写入 {}"
                        "（目录只读 / 文件被占用 / 磁盘已满？），"
                        "下次需要重新输入地址。".format(prefs_path()))
        return recent

    def wifi_state(self):
        """无线调试弹窗的初始数据：已连的无线设备 + 最近地址 + 目标设备。"""
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        items = self.devices.get_items()
        wireless = [{
            "serial": it.get("serial", ""),
            "model": it.get("model", ""),
            "ok": bool(it.get("ok")),
            "state": it.get("state", ""),
        } for it in items if wifi.is_wireless_serial(it.get("serial", ""))]
        return {
            "ok": True,
            "wireless": wireless,
            "usb": [it.get("serial", "") for it in items
                    if not wifi.is_wireless_serial(it.get("serial", ""))],
            "recent": self._wifi_recent(),
            "port": self._wifi_default_port(),
            "selected": self.devices.selected_serials(),
        }

    def _wifi_wait_state(self, addr, timeout_s):
        """轮询 adb devices，等地址从 offline/空 变成 device 或 unauthorized。

        `adb connect` 报 connected 只代表 TCP 建连完成，安卓端握手/认证还在进行；
        立刻查 `adb devices` 常抓到瞬态 offline。旧实现直接判失败，正是日志里
        「已检测到新设备 192.168.0.3:5555」后紧接着「offline 失败」的原因。
        """
        try:
            wait = float(timeout_s)
        except (TypeError, ValueError):
            wait = 0.0
        if wait <= 0:
            return self._wifi_device_state(addr)
        deadline = time.monotonic() + wait
        state = ""
        while True:
            state = self._wifi_device_state(addr)
            if state in ("device", "unauthorized"):
                return state
            if time.monotonic() >= deadline:
                return state
            time.sleep(0.25)

    def _wifi_retry_offline(self, addr):
        """清掉 adb 里残留的 offline 条目并重新 connect（针对陈旧会话）。"""
        with contextlib.suppress(Exception):
            subprocess.run([self._adb_argv(), "disconnect", addr],
                           **adb_kwargs(8))
        try:
            r = subprocess.run([self._adb_argv(), "connect", addr],
                               **adb_kwargs(25))
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return None, f"执行 adb connect 失败：{e}"
        res = wifi.parse_connect_output(
            (r.stdout or "") + "\n" + (r.stderr or ""))
        return res, None

    def wifi_connect(self, address):
        """`adb connect <ip:port>`：连上后立刻刷新设备列表。

        地址由 core.wireless.normalize_endpoint 校验后才拼进参数位——把
        「adb connect 1.2.3.4」整条命令粘进来也能被正确解析。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        addr, err = wifi.normalize_endpoint(address, self._wifi_default_port())
        if err:
            self._push_status("warn", "⚠ 无线调试地址无效：" + err)
            return {"ok": False, "reason": err}
        try:
            r = subprocess.run([self._adb_argv(), "connect", addr],
                               **adb_kwargs(25))
        except subprocess.TimeoutExpired:
            self._push_status(
                "err", f"✗ 无线连接失败（{addr}）：连接超时——设备不可达，请确认电脑与车机在同一网段",
                toast=True)
            return {"ok": False, "reason": "连接超时，设备不可达（请确认同一网段）",
                    "address": addr}
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            self._push_status(
                "err", f"✗ 无线连接失败（{addr}）：执行 adb connect 失败：{e}", toast=True)
            return {"ok": False, "reason": f"执行 adb connect 失败：{e}",
                    "address": addr}
        res = wifi.parse_connect_output(
            (r.stdout or "") + "\n" + (r.stderr or ""))
        # 以 adb devices 的实际状态对账（见方法 docstring）。adb connect 报成功但
        # 设备还没上线、报失败但设备其实已注册，都要在这里被纠偏，否则就是「假失败」。
        state = self._wifi_device_state(addr)
        if state == "device":
            return self._wifi_connect_ok(addr)
        if state == "unauthorized":
            self._push_status(
                "err", "✗ 无线连接失败（{}）：设备未授权——请在车机 / 手机端"
                       "「允许 USB 调试吗」弹窗里点「允许」，再重新连接".format(addr), toast=True)
            return {"ok": False,
                    "reason": "设备未授权，请在设备上点「允许 USB 调试」后重试",
                    "address": addr}
        if state == "offline":
            # 关键：offline 是常见瞬态（adbd 刚切 TCP / 从 USB 切无线），等它
            # 完成握手，不要 5 毫秒就判死刑。超时后再清掉残留条目重连一次。
            state = self._wifi_wait_state(addr, WIFI_CONNECT_OFFLINE_WAIT_S)
            if state == "device":
                return self._wifi_connect_ok(addr)
            if state == "unauthorized":
                self._push_status(
                    "err", "✗ 无线连接失败（{}）：设备未授权——请在车机 / 手机端"
                           "「允许 USB 调试吗」弹窗里点「允许」，再重新连接".format(addr), toast=True)
                return {"ok": False,
                        "reason": "设备未授权，请在设备上点「允许 USB 调试」后重试",
                        "address": addr}
            res2, err2 = self._wifi_retry_offline(addr)
            if err2:
                self._push_status(
                    "err", f"✗ 无线连接失败（{addr}）：{err2}", toast=True)
                return {"ok": False, "reason": err2, "address": addr}
            state = self._wifi_wait_state(addr, WIFI_CONNECT_RETRY_WAIT_S)
            if state == "device":
                return self._wifi_connect_ok(addr)
            if state == "unauthorized":
                self._push_status(
                    "err", "✗ 无线连接失败（{}）：设备未授权——请在车机 / 手机端"
                           "「允许 USB 调试吗」弹窗里点「允许」，再重新连接".format(addr), toast=True)
                return {"ok": False,
                        "reason": "设备未授权，请在设备上点「允许 USB 调试」后重试",
                        "address": addr}
            if res2:
                res = res2
            if state != "offline":
                if res["ok"]:
                    # adb connect 明确报成功且设备不在 offline 态：与主路径兜底
                    # 一致，按成功处理，避免「连上了却报 offline」。
                    return self._wifi_connect_ok(addr)
                # 重连后设备彻底不在列表：按 adb 输出解释，别误导成 offline
                self._push_status(
                    "err", "✗ 无线连接失败（{}）：{}".format(addr, res["message"]), toast=True)
                return {"ok": False, "reason": res["message"], "address": addr}
            self._push_status(
                "err", "✗ 无线连接失败（{}）：设备已注册但连接未就绪（offline）——"
                       "请确认电脑与车机在同一网段且未开启 AP 隔离；若仍不行，"
                       "重新插 USB 执行「开启无线调试」后再试".format(addr),
                toast=True)
            return {"ok": False,
                    "reason": "设备已注册但连接未就绪（offline），请确认同网段后重试",
                    "address": addr}
        if not res["ok"]:
            self._push_status("err", "✗ 无线连接失败（{}）：{}".format(addr, res["message"]), toast=True)
            return {"ok": False, "reason": res["message"], "address": addr}
        # adb connect 成功且设备已在列表（状态非上述三类，理论不会到这）：兜底仍按
        # 成功处理，避免「连上了却报失败」。
        return self._wifi_connect_ok(addr)

    def _wifi_connect_ok(self, addr):
        """连接成功的统一收尾：记最近、推成功、刷设备列表。"""
        recent = self._wifi_remember(addr)
        self._push_status("ok", f"✓ 无线调试已连接：{addr}", toast=True)
        # 连上不代表 `adb devices` 立刻可见（首次连接要等设备完成认证），但刷新一次
        # 能让已就绪的设备马上出现在左侧列表里。key 独立于常规刷新（refresh）：
        # 那个 key 被自动刷新循环与手动刷新共用，撞上就会「复用存活线程」而这次
        # 刷新被静默吞掉——表现是「提示已连接，但左边列表里没有这台设备」。
        # wait=True：若此刻自动轮询正占着刷新互斥（adb 卡顿重试可达 ~21s），
        # 默认 wait=False 会立刻放弃，只推一条「请稍后再点刷新」——但用户刚连上
        # WiFi 并没有点刷新，结果就是「提示已连接，列表却迟迟不出新设备」。
        self.workers.spawn("refresh_wifi", self.devices.refresh,
                           self._adb_argv(), True, True)
        return {"ok": True, "address": addr, "message": "连接成功",
                "recent": recent}

    def _wifi_device_state(self, addr):
        """查 `adb devices`，看 addr 当前在不在列表、是什么状态。

        用于无线连接后对账：`adb connect` 的输出（尤其失败）常常不准。
        返回 'device' / 'unauthorized' / 'offline' / ... 或 ''（不在列表）。
        """
        try:
            r = subprocess.run([self._adb_argv(), "devices"], **adb_kwargs(10))
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return ""
        text = ((r.stdout or "") + "\n" + (r.stderr or ""))
        for serial, state, _ in parse_devices(text):
            if serial == addr:
                return state
        return ""

    def wifi_disconnect(self, address):
        """`adb disconnect <ip:port>`；也接受 mDNS 序列号原样传入。"""
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        # 桥接直调可能传数字/列表等非文本地址，旧实现直接 .strip() 抛
        # AttributeError；与 wifi_connect 的入参类型防御保持一致。
        if address is not None and not isinstance(address, str):
            return {"ok": False, "reason": "地址格式不正确（应为文本形式的 IP 或 IP:端口）"}
        raw = (address or "").strip()
        if not raw:
            return {"ok": False, "reason": "请先选择要断开的无线设备"}
        if wifi.is_wireless_serial(raw) and ":" in raw:
            addr, err = wifi.normalize_endpoint(raw, self._wifi_default_port())
            if err:
                return {"ok": False, "reason": err}
        else:
            addr = raw                      # mDNS 服务名：adb 原样接受
        try:
            r = subprocess.run([self._adb_argv(), "disconnect", addr],
                               **adb_kwargs(20))
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return {"ok": False, "reason": f"执行 adb disconnect 失败：{e}"}
        text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        low = text.lower()
        if "error" in low or "no such device" in low:
            self._push_status("err", f"✗ 断开失败（{addr}）：{text[:160]}", toast=True)
            return {"ok": False, "reason": text[:160] or "adb 拒绝断开"}
        self._push_status("ok", f"✓ 已断开无线设备：{addr}", toast=True)
        # wait=True：与连接成功同因——别因自动轮询占着互斥而让这次列表刷新被丢掉。
        self.workers.spawn("refresh_wifi", self.devices.refresh,
                           self._adb_argv(), True, True)
        return {"ok": True, "address": addr}

    def _device_ips(self, serial):
        """读设备自身所有候选 IP（`ip route` + `ip -4 addr`）。"""
        script = "ip route 2>/dev/null; echo @@ADDR; ip -4 addr 2>/dev/null"
        try:
            r = subprocess.run(
                [self._adb_argv(), "-s", serial, "shell", script],
                **adb_kwargs(15))
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return []
        return wifi.parse_device_ips(r.stdout or "")

    def _device_ip(self, serial):
        """读设备自身首选 IP（`ip route` + `ip -4 addr`）。返回 (ip, iface)。"""
        ips = self._device_ips(serial)
        return ips[0] if ips else ("", "")

    def _wifi_pick_reachable(self, ips, port):
        """多网卡时探测哪个候选 IP 的 TCP 端口真实可达（电脑侧）。"""
        if len(ips) <= 1:
            return ips[0] if ips else ("", "")
        deadline = time.monotonic() + 2.5
        while True:
            for ip, iface in ips:
                if _wifi_tcp_open(ip, port, 0.3):
                    return ip, iface
            if time.monotonic() >= deadline:
                return ("", "")
            time.sleep(0.15)

    def wifi_enable(self, serial=None, port=None):
        """对目标设备执行 `adb tcpip <port>`，顺便把设备 IP 一起取回来。

        车机调试的典型流程是「插一次线 → 开无线 → 拔线」，而手动查 IP
        （设置里翻 WLAN 详情）是最容易被卡住的一步，所以这里一并读出来，
        前端直接填进地址框、点一下就连接。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        try:
            p = int(port) if port not in (None, "") else self._wifi_default_port()
        except (TypeError, ValueError, OverflowError):
            # OverflowError：port=Infinity 时 int() 抛它；与非法文本一样回退默认端口。
            p = self._wifi_default_port()
        if not 1024 <= p <= 65535:
            return {"ok": False, "reason": "端口号必须是 1024~65535 的整数"}
        targets = self._target_serials(serial)
        if not targets:
            return {"ok": False, "reason": "请先在左侧勾选设备（首次开启必须走 USB）"}
        results = []
        for s in targets:
            ips = self._device_ips(s)
            ip, iface = ips[0] if ips else ("", "")
            try:
                r = subprocess.run(
                    [self._adb_argv(), "-s", s, "tcpip", str(p)],
                    **adb_kwargs(20))
                out = ((r.stdout or "") + "\n" + (r.stderr or ""))
            except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                out = str(e)
            res = wifi.parse_tcpip_output(out)
            if res["ok"] and len(ips) > 1:
                chosen_ip, chosen_iface = self._wifi_pick_reachable(ips, p)
                if chosen_ip:
                    ip, iface = chosen_ip, chosen_iface
                else:
                    res["message"] += ("；检测到多个网卡地址但都未探测到可达，"
                                       "已填入首选 {}，若连接超时请确认电脑与车机同网段"
                                       .format(ip or "（无）"))
            addr = f"{ip}:{p:d}" if ip else ""
            results.append({
                "serial": s, "ip": ip, "iface": iface,
                "address": addr, "ok": res["ok"], "message": res["message"],
            })
            if res["ok"]:
                self._push_status(
                    "ok", f"✓ {s} 已开启无线调试{'：' + addr if addr else '，但没读到设备 IP，请手动填入'}（端口 {res['port'] or p:d}）")
            else:
                self._push_status("err", "✗ {} 开启无线调试失败：{}".format(s, res["message"]), toast=True)
        ok_any = any(x["ok"] for x in results)
        first_addr = next((x["address"] for x in results if x["address"]), "")
        if ok_any:
            # 端口记不住时，下次「开启无线调试」会退回默认端口 —— 而这次明明
            # 是按用户填的端口开的，之后连不上没有任何线索。宁可提示一句。
            try:
                wrote = save_prefs_checked({"wifi_port": p})[1]
            except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                wrote = False
                self._push_status("warn", f"⚠ 无线调试已开启，但保存端口失败：{e}")
            if not wrote:
                self._push_status(
                    "warn", f"⚠ 无线调试已开启（端口 {p:d}），但端口没能写入 {prefs_path()}（目录只读 / 文件被占用？），下次会按默认端口处理。")
        return {"ok": ok_any, "port": p, "results": results,
                "address": first_addr}
