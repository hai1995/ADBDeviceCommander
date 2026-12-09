"""backend.controllers.appmgr —— 应用管理（列表 + 启动/强停/清数据/卸载/启停）"""

from backend.controller import adb_kwargs, subprocess
from backend.perf_service import list_packages as perf_list_packages
from core import appmgr as appmgr_core


class AppManagerMixin:
    """应用管理面板的 WebApi 动作。"""

    def appmgr_list(self, serial=None, include_system=False):
        """列出设备已安装应用；serial 为空取第一台受控设备。

        复用 perf 的 list_packages（一次 adb 取 third + system），不重复造轮子。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        target = (serial or "").strip()
        if not target:
            selected = self._target_serials(None)
            target = selected[0] if selected else ""
        if not target:
            return {"ok": False, "reason": "请先勾选设备"}
        r = perf_list_packages(self._adb_argv(), target)
        if not r.get("ok"):
            return {"ok": False, "reason": r.get("reason", "读取应用列表失败")}
        packages = list(r.get("third") or [])
        if include_system:
            packages += list(r.get("system") or [])
            packages = sorted(set(packages))
        # 破坏性动作清单由 core.appmgr.ACTIONS 单一数据源下发：前端据此决定
        # 二次确认与警示样式。此前前端写死了一份 {clear,disable,uninstall}，
        # 后端新增/调整破坏性动作时前端不会同步，二次确认会漏；这里补齐下发，
        # 前端拿到后用权威清单，拿不到（老版本/异常）仍回退到本地常量。
        destructive = [k for k, meta in appmgr_core.ACTIONS.items() if meta[1]]
        return {"ok": True, "serial": target, "packages": packages,
                "total": r.get("total", len(packages)),
                "destructive_actions": destructive}

    def appmgr_action(self, serial=None, package="", action=""):
        """对设备执行一条应用管理动作；参数全部白名单校验后才下发。

        serial 为空取第一台受控设备；动作/包名非法时**不启动任何 adb 进程**。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        if action not in appmgr_core.ACTIONS:
            return {"ok": False, "reason": f"不支持的操作：{action}"}
        if not appmgr_core.valid_package(package):
            return {"ok": False, "reason": "包名不合法"}
        target = (serial or "").strip()
        if not target:
            selected = self._target_serials(None)
            target = selected[0] if selected else ""
        if not target:
            return {"ok": False, "reason": "请先勾选设备"}

        tokens = appmgr_core.build(action, package)
        if tokens is None:  # 双保险：理论上上面已挡住，这里防未来改动绕过
            return {"ok": False, "reason": "参数校验未通过"}
        key = (target, package)
        with self._appmgr_inflight_lock:
            if key in self._appmgr_inflight:
                self._push_status(
                    "warn", f"⚠ {package} 正在执行另一项操作，请稍候再试。")
                return {"ok": False,
                        "reason": "该应用正在执行另一项操作，请稍候"}
            self._appmgr_inflight.add(key)
        try:
            try:
                r = subprocess.run(
                    [self._adb_argv(), "-s", target, "shell"] + tokens,
                    **adb_kwargs(15))
            except subprocess.TimeoutExpired:
                return {"ok": False, "reason": "操作超时（设备可能无响应）"}
            except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                return {"ok": False, "reason": f"操作失败：{e}"}
            if getattr(r, "returncode", 0) != 0:
                detail = ((r.stderr or "").strip() or (r.stdout or "").strip())
                # pm disable-user 在部分 ROM 上会打印一段说明到 stdout，即使成功也
                # 是非零；但「Success」/「」这类不算失败。保守起见：有明确错误文本
                # 才报失败，否则视为成功（动作语义本身无需读取输出）。
                if detail and "success" not in detail.lower():
                    return {"ok": False, "reason": detail[:160]}
            # [静默失败修复] pm uninstall/clear 在部分 ROM 上失败时退出码仍是 0，
            # 只在 stdout 打印 Failure [...] / Failed。旧实现只看 returncode，界面
            # 会显示「已卸载」并从列表移除，实际设备上应用还在。
            out = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
            lines = [ln.strip().lower() for ln in out.splitlines() if ln.strip()]
            if any(ln.startswith(("failure", "failed", "error", "exception"))
                   for ln in lines) or "failure [" in out.lower():
                return {"ok": False, "reason": out[:160] or "操作失败"}
            # 非零退出码 + 空输出：不能再当成功（旧实现落到这里直接返回 ok）。
            if getattr(r, "returncode", 0) != 0 and not out:
                return {"ok": False,
                        "reason": f"操作失败（退出码 {getattr(r, 'returncode', '?')}）"}
            return {"ok": True, "serial": target, "package": package,
                    "action": action, "label": appmgr_core.describe(action)}
        finally:
            with self._appmgr_inflight_lock:
                self._appmgr_inflight.discard(key)
