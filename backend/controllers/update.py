"""backend.controllers.update —— 版本更新检查 / 下载 / 跳过"""

import contextlib

from backend.controller import (
    VERSION,
    _host_allowed,
    get_pref,
    save_prefs_checked,
    time,
    updater,
)


class UpdateMixin:
    """版本更新检查/下载/跳过。"""

    def _update_feed(self):
        """用户配置的更新源；返回空串表示「用内置的多源列表」。

        内置列表是「静态 latest.json → REST API」两个（见 core.update.FEEDS）：
        静态那份走 GitHub CDN、没有匿名接口那 60 次/小时/IP 的限流，同事多人
        共用一个公司出口 IP 时不会集体查到「限流」。
        """
        try:
            feed = (get_pref("update_feed", "") or "").strip()
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return ""
        # [安全] 不安全的 feed（file:// / 回环 / 元数据）视为未配置，回落到内置
        # GitHub 源。check() 层已有同样校验，这里再收一道：连 update_open()
        # 给 _host_allowed() 的 extra 白名单都不会被恶意 feed 污染。
        return feed if (not feed or updater.feed_url_allowed(feed)) else ""

    def update_info(self):
        """「关于」页要的版本信息：当前版本 / 是否自动检查 / 上次结果（不发请求）。"""
        try:
            enabled = bool(get_pref("update_check", True))
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            enabled = True
        try:
            skipped = str(get_pref("update_skipped_version", "") or "").strip()
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            skipped = ""
        last = self._update_last
        return {"ok": True,
                "version": VERSION,
                "enabled": enabled,
                # 展示用：没配就显示内置首选地址（静态 latest.json）
                "feed": self._update_feed() or updater.FEED_URL,
                "interval_s": updater.CHECK_INTERVAL_S,
                "checking": self._update_busy,
                "last": dict(last) if isinstance(last, dict) else None,
                # 当前被「跳过此版本」屏蔽的版本号（空串 = 没跳过任何版本）：
                # 关于页据此显示「已跳过 vX · 恢复」出口，否则用户跳过后无从反悔。
                "skipped": skipped}

    def update_check(self, force=None):
        """检查更新：主线程立即返回，结果经 `update` 事件异步送达。

        force=True（用户在关于页点「检查更新」）时跳过开关与 12 小时节流 ——
        用户主动点了就必须真去查，否则「点了没反应」比不提供按钮更糟。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        force = bool(force)
        if not force:
            with contextlib.suppress(Exception):
                if not bool(get_pref("update_check", True)):
                    return {"ok": True, "status": "disabled"}
            if not updater.due(self._update_last_ts):
                return {"ok": True, "status": "skipped"}
        with self._update_lock:
            if self._update_busy:
                # 已经有一次在查：不排队（排队会让用户看到过期的结果被当成新的）
                if force:
                    self._push_status("info", "ℹ 正在检查更新，请稍等…")
                return {"ok": False, "reason": "busy"}
            self._update_busy = True
        self.bus.push("update_state", {"running": True})
        try:
            # 用匿名 key：去重已由上面的 _update_busy 闸门完成，这里若再用命名
            # key "update" 会形成第二道闸门，且两道闸门的释放时机不同步——
            # _do_update_check 的 finally 先清 _update_busy（线程还没真正结束），
            # 此窗口内新请求过了 busy 闸门却被 spawn 因「同名线程存活」去重吞掉，
            # 而旧线程不会再重置 busy → _update_busy 永久 True，更新检查从此失效。
            self.workers.spawn(None, self._do_update_check,
                               self._update_feed(), force)
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            # 线程起不来（线程数耗尽 / 内存告急）：_update_busy 已置位、
            # update_state 已广播 running=true，不回滚的话「检查更新」按钮永久
            # 转圈，之后的每一次点击都被上面的 busy 判断挡回「正在检查」——
            # 而那次检查根本没有发生。与诊断包同一个坑（_do_update_check 的
            # except 里专门保了这一点，spawn 这一层当时漏了）。
            with self._update_lock:
                self._update_busy = False
            self.bus.push("update_state", {"running": False})
            self._push_toast("err", "⚠ 无法启动检查更新：{}".format(e))
            return {"ok": False, "reason": "spawn_error", "error": str(e)}
        return {"ok": True, "status": "started"}

    def _do_update_check(self, feed, manual):
        """真正的检查（后台线程）：广播结果；自动检查失败时保持沉默。"""
        try:
            # feed 为空串 = 用 core.update.FEEDS（静态 → API 依次尝试）
            res = updater.check(VERSION, feed or None)
        except Exception as e:      # 兜底：这条线程不能带着 _update_busy=True 死掉，  # noqa: BLE001
            res = {"status": "error", "current": VERSION, "feed": feed,   # 否则按钮永久转圈
                   "version": "", "notes": "", "url": "", "asset": {},
                   "error": "检查更新时发生内部错误：{}".format(e)}
        finally:
            with self._update_lock:
                self._update_busy = False
            self.bus.push("update_state", {"running": False})

        self._update_last = res
        now = time.time()
        # 节流时间戳：查成功（含「已是最新」）按整间隔算；查失败只等 1 小时再试 ——
        # 开会切网 / VPN 掉线这类短暂断网，不该让更新提示消失半天。
        if res.get("status") == "error":
            self._update_last_ts = now - updater.CHECK_INTERVAL_S + 3600
        else:
            self._update_last_ts = now

        skipped = ""
        try:
            skipped = str(get_pref("update_skipped_version", "") or "").strip()
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            skipped = ""
        if (res.get("status") == "update" and not manual and skipped
                and updater.parse_version(skipped) == updater.parse_version(
                    res.get("version"))):
            # 用户点过「跳过此版本」：不弹窗，但结果照常广播（关于页仍能看到）
            self.bus.push("update", dict(res, silenced=True))
            return
        self.bus.push("update", dict(res, silenced=False))
        # 手动查：无论什么结果都说一句（否则用户不知道点没点上）；
        # 自动查：只有真有新版才说，其余情况（已是最新 / 网络不通）一律闭嘴。
        if manual or res.get("status") == "update":
            kind = {"update": "info", "latest": "ok", "ahead": "info"}.get(
                res.get("status"), "err")
            self._push_status(kind, updater.summary(res))

    def update_open(self, url=None):
        """用系统默认浏览器打开下载页（只允许白名单主机，见 _UPDATE_HOSTS）。"""
        target = (url or "").strip()
        if not target and isinstance(self._update_last, dict):
            target = (self._update_last.get("url") or "").strip()
        if not target:
            return {"ok": False, "reason": "还没有可打开的下载页，请先点「检查更新」"}
        extra = ()
        try:
            from urllib.parse import urlparse
            h = urlparse(self._update_feed()).hostname
            extra = (h,) if h else ()
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            extra = ()
        if not _host_allowed(target, extra):
            why = ("拒绝打开这个地址：{}（只允许 GitHub 域名，"
                   "或 config.json 里 update_feed 所配置的域名）".format(target[:100]))
            # 必须播报：前端历史上不检查这里的返回，于是「点了去下载、浏览器没
            # 打开、界面毫无反应」——用户既看不到原因，也以为程序卡了。
            self._push_status("err", "⚠ " + why)
            return {"ok": False, "reason": why}
        try:
            import webbrowser
            opened = webbrowser.open(target)
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            why = "打开浏览器失败：{}".format(e)
            self._push_status("err", "⚠ " + why)
            return {"ok": False, "reason": why}
        if not opened:
            # webbrowser.open 在「没有默认浏览器 / 被组策略或安全软件拦下 /
            # 远程桌面会话里没有浏览器关联」时是**返回 False**，不抛异常。
            # 旧实现不看返回值，照样报「已在浏览器中打开下载页」——用户盯着
            # 毫无反应的屏幕，只能猜是程序卡了还是浏览器崩了，而地址就在
            # 提示里，抄下来手开就完事了。
            self._push_status("warn", "⚠ 没能唤起浏览器，请手动访问：{}".format(target))
            return {"ok": False, "url": target, "opened": False,
                    "reason": ("没能唤起系统浏览器（没有默认浏览器，或被安全策略"
                               "拦下）。请手动访问：{}".format(target))}
        self._push_status("info", "已在浏览器中打开下载页（{}）".format(target))
        return {"ok": True, "url": target, "opened": True}

    def update_skip(self, version=None):
        """记住「跳过此版本」：该版本不再自动弹窗（手动检查仍如实显示）。"""
        ver = (version or "").strip()
        if not ver and isinstance(self._update_last, dict):
            ver = str(self._update_last.get("version") or "").strip()
        if not ver:
            return {"ok": False, "reason": "没有可跳过的版本号"}
        if updater.parse_version(ver) is None:
            return {"ok": False, "reason": "版本号格式不认识：{}".format(ver[:40])}
        _merged, wrote = save_prefs_checked({"update_skipped_version": ver})
        if not wrote:
            # 写盘失败（程序装在只读目录 / 配置文件被占用 / 磁盘满）：不能报
            # 「已跳过」。重启后同一个版本照样弹窗，用户会以为这个按钮坏了，
            # 再点几次也一样 —— 他要处理的是目录权限，而不是一个假成功。
            msg = "配置无法写入（程序目录是否只读？），未能记住跳过版本"
            self._push_status("err", "⚠ " + msg)
            return {"ok": False, "reason": msg, "version": ver}
        self._push_status("info", "已跳过版本 {}（更新到更新版本时仍会提示）".format(ver))
        return {"ok": True, "version": ver}

    def update_unskip(self):
        """取消「跳过此版本」（关于页提供一个「恢复提示」出口）。"""
        _merged, wrote = save_prefs_checked({"update_skipped_version": ""})
        if not wrote:
            msg = "配置无法写入（程序目录是否只读？），未能恢复更新提示"
            self._push_status("err", "⚠ " + msg)
            return {"ok": False, "reason": msg}
        return {"ok": True, "version": ""}

    def _update_sleep(self, seconds):
        """更新检查专用的可中断等待（只在程序关闭时提前退出）。

        刻意不复用 _interruptible_sleep：那个函数还会因「用户点了停止」把休眠
        提前打断，而这里是 12 小时级的等待 —— 一旦 aborted 长期为真，整个循环
        会退化成满速空转（每轮都立刻返回 → 立刻又检查 → 再立刻返回）。
        """
        deadline = time.monotonic() + max(0.0, float(seconds))
        while not self.state.shutting_down:
            left = deadline - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.5, left))

    def _auto_update_enabled(self):
        """「自动检查更新」开关的当前值（读不到配置时按开处理）。"""
        with contextlib.suppress(Exception):
            return bool(get_pref("update_check", True))
        return True

    def _update_loop(self):
        """后台定期检查更新：启动之后首查一次，之后按 CHECK_INTERVAL_S 复查。

        两条设计约束（都来自用户明确要求）：

        1. **必须在程序跑起来之后、在后台异步做**：本函数跑在匿名后台线程里，
           首查还要再等 FIRST_CHECK_DELAY_S（从 boot() 返回、窗口已出现算起），
           绝不占启动路径；网络请求超时也不影响界面。
        2. **只在开关打开时检查**：每轮都重新读 `update_check`，所以设置里中途
           打开/关闭立即生效（原来是否启动这个循环在控制器构造时就定格了，用户
           关掉后仍会查、打开后必须重启程序才生效 —— 两头都错）。
           关着时按 DISABLED_POLL_S 短睡复查，不用 12 小时的长睡拖住开关。
        """
        self._update_sleep(updater.FIRST_CHECK_DELAY_S)
        while not self.state.shutting_down:
            if not self._auto_update_enabled():
                self._update_sleep(updater.DISABLED_POLL_S)
                continue
            with contextlib.suppress(Exception):
                self.update_check(False)
            # 睡到「due() 认为该查了」为止，而不是死睡一个间隔：查失败时
            # _do_update_check 把时间戳回拨到 1 小时后，死睡 12 小时会让那条
            # 重试逻辑形同虚设。剩余时间取不到正数（本次被开关或 busy 挡回）
            # 就退回小睡 —— 否则时间戳一直是 0 时这里会退化成忙循环。
            wait_s = updater.next_wait_s(self._update_last_ts)
            self._update_sleep(wait_s if wait_s > 0 else updater.DISABLED_POLL_S)
