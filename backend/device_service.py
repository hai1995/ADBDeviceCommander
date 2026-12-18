"""
backend.device_service —— 设备服务（状态保持 + 刷新 + 差异播报）
================================================================
把设备列表的「快照 / 增量勾选保留 / 变化播报」从 controller 中拆出独立成服务，
controller / 自动轮询 / 未来的文件管理、录屏服务共用同一份设备快照。

对外接口：
  DeviceManager.refresh(adb, verbose)  —— 执行 adb devices -l 并广播变化
  DeviceManager.toggle / toggle_all    —— 勾选操作
  DeviceManager.selected_serials()     —— 当前有效下发目标
  DeviceManager.get_items()            —— 快照（序列化给前端）

防「误报断连」设计（v2026.1005 起）
----------------------------------
Windows 上 adb server 会被其他工具（Android Studio / 另一份 adb 客户端）重启，
USB 设备也会周期性重枚举，`adb devices -l` 偶发返回空列表或超时。若把单次轮询
结果当作事实，全部设备卡片会瞬间从界面消失——用户看到的就是「程序自动断连」。
因此 refresh 具备：

  * **可疑结果重试**：本次解析为空、但上一轮还有已知设备时，立即原样重试
    （DEVICE_RETRY_MAX 次，间隔 DEVICE_RETRY_GAP_S 秒）；
  * **失败保留快照**：重试后仍超时/异常时，不清空列表、不播报 gone，界面继续
    展示上一次的设备（按限频播报一条提示，避免每 5s 刷屏）；
  * **server 自愈**：连续失败 DEVICE_SERVER_HEAL_AFTER 次后，先执行一次
    `adb start-server` 再轮询——server 被杀死后不自愈则每次调用都会立刻失败；
  * **宽限设备置灰展示**：短暂失联（未超宽限）的设备以 state=reconnecting
    留在快照里（见 core.devices.plan_devices），卡片置灰、保留勾选，重连后
    自动恢复，不再「瞬间消失又出现」。
"""
import os
import re
import socket
import subprocess
import threading
import time

from core import runtime_log as _rlog
from core.constants import (
    ABSENT_STATE,
    ADB_MAINTENANCE_QUIET_S,
    ADB_RESTART_GRACE_S,
    DEVICE_LONG_POLL_EVERY_S,
    DEVICE_POLL_TIMEOUT,
    DEVICE_RETRY_GAP_S,
    DEVICE_RETRY_MAX,
    DEVICE_SERVER_HEAL_AFTER,
    FAIL_NOTICE_INTERVAL_S,
    adb_kwargs,
    is_usable,
    state_label,
)
from core.devices import parse_devices, plan_devices

# 手动刷新撞上「已经有一轮在跑」时，最多等这么久（秒）。
#
# 为什么要有这个等待：自动轮询每 5 秒调一次 refresh，本身很快；但 adb 卡住时
# _poll_devices 会重试 4 次（每次 DEVICE_POLL_TIMEOUT 超时 + 间隔），`_busy`
# 可能被占住几十秒 —— 而这恰恰是用户会去点「刷新」的时刻。旧实现在 _busy 为真时
# 直接 return False，连 verbose=True 的「刷新完成」提示都不会发：用户点了按钮，
# 界面上**什么也没发生**，只能反复点。
# 上限取 12s：比一轮正常轮询长得多，又不至于让用户对着按钮干等半分钟。
BUSY_WAIT_S = 12.0

# _busy 强制释放阈值（秒）。正常刷新最多 ~21s（2 次重试 × (10s timeout + 0.6s gap)），
# 若 _busy 持续超过此值，要么是 adb 完全僵尸、要么 refresh 线程在某个异常分支
# 没走到 finally（理论上不可能，但防一手）——此时强制释放，让下一次刷新能跑起来，
# 而不是让「刷新正在进行中」这个假信号永远堵着所有手动刷新请求。
BUSY_FORCE_RELEASE_S = 60.0

# adb 客户端与正在运行的 server 版本不一致时，会先 kill-server 再拉起：
# 所有在途连接（尤其无线调试设备）随之掉线。轮询自己就是触发点，识别这句
# 提示并一次性告警，用户才能把「程序老是掉设备」和「机器上有多份 adb」
# 联系起来；否则 stderr 被丢掉，现象就只剩「莫名其妙断连」。
_ADB_VERSION_MISMATCH_RE = re.compile(
    r"doesn['’]t match this client|server version \(", re.IGNORECASE)


def _adb_server_down():
    """本机 adb server 是否**确定不在**监听（纯 TCP 探测）。

    只有「连接被拒绝」才返回 True。活着（哪怕忙得不应答）或探测结果不确定
    （EDR 拦截 / 超时）都返回 False —— 自愈里的 `adb start-server` 撞上活着
    但忙的 server 时会先 kill 再拉起，把在途连接和无线设备一起掐断，正是
    「程序一跑设备就掉线」的来源之一。与启动预热的判定约定保持一致
    （见 backend.controllers.settings._adb_server_probe）。

    单独放成函数便于单测替换，不依赖本机是否真的开着 adb server。
    """
    try:
        port = int(os.environ.get("ANDROID_ADB_SERVER_PORT", "5037"))
    except (TypeError, ValueError):
        port = 5037
    if not 1 <= port <= 65535:
        port = 5037
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return False
    except ConnectionRefusedError:
        return True
    except (OSError, ValueError):
        return False


class DeviceManager:
    """设备列表状态与刷新（可被 WebApi / 自动轮询 / 其它服务共享）。

    线程安全约定：`adb devices` 这类 I/O 在锁外执行，但「读旧快照 -> 规划 ->
    写新快照 -> 广播」必须在同一把锁内完成，且所有公开的读（勾选/快照）
    与写（toggle / toggle_all）同样加锁——自动轮询线程与用户在 js_api
    线程的并发操作就不会产生不一致的中间快照。
    """

    def __init__(self, bus=None):
        self.bus = bus
        self._lock = threading.RLock()
        self.device_checked = {}   # serial -> bool（勾选保留，粘性）
        self.device_state = {}     # serial -> adb state（仅含在列表中的设备）
        self.device_model = {}     # serial -> model（含宽限内设备的最后已知型号）
        # 跨「已移除」保留的型号缓存：adb 重启 / USB 重枚举后同一序列号回来时
        # 不必为了补型号立刻再跑一次 `adb devices -l`（属性查询会碰设备，
        # 刚恢复的脆弱 transport 可能因此再掉线）。
        self._model_cache = {}
        self._absent = {}          # serial -> float（宽限内「消失」的首次缺失 monotonic 时刻）
        # serial -> float：该设备本轮生效的断开宽限（秒）。只在「预期会重启 adbd」
        # 的场合登记（`adb root` / `adb unroot`，见 expect_adbd_restart），设备回到
        # 列表或按超宽限遗忘后立刻移除，其余设备走 DEVICE_GONE_GRACE_S。
        self._grace = {}
        # 兄弟设备宽限（serial -> monotonic 截止时刻）：`adb root` 重启的是**目标
        # 设备**的 adbd，但 Windows 侧随即重枚举 USB，同一控制器 / 集线器上的另一端
        # 经常被一起带下去（现场日志 runtime-2026-12-16：10:13:40 对 2bacb535 下发
        # root → 10:13:51 车机 190D… 从 `adb devices` 消失，56 秒后才回来）。
        # 按「登记时刻 + 宽限」的时间窗生效：窗口内该设备若消失，按 ADB_RESTART_GRACE_S
        # 计算宽限，不会被判成「已断开（已移除）」、勾选也不会被遗忘。
        self._sibling_until = {}
        self._busy = False         # 刷新互斥（adb 卡顿时不叠加刷新线程）
        self._busy_since = 0.0     # _busy 被占用的时间戳（强制释放用）
        self._busy_owner = 0       # 持有 _busy 的 refresh 实例 id（防止僵死线程回来误释放）
        self._next_owner = 1       # 下一次分配的 owner id
        # 与 _busy 配对：一轮刷新结束（finally）时 set，等待方据此立刻醒来，
        # 不必轮询 _busy 状态（轮询会引入 50ms 级别的最小延迟与额外 CPU）。
        self._idle = threading.Event()
        self._idle.set()
        # ---- 防误报断连的运行态 ----
        self._had_devices = False  # 上一次成功轮询是否解析出过设备
        self._polled_once = False  # 是否已成功轮询过至少一次（见 refresh 里的 first_load）
        self._fail_streak = 0      # 连续刷新失败次数（驱动 start-server 自愈）
        self._heal_pending = False # 本次连续失败是否已尝试过自愈（只试一次）
        self._last_fail_notice = 0.0   # 上次失败播报时间戳（限频用）
        # 轻量轮询 / 完整轮询的调度状态（见 core.constants.DEVICE_LONG_POLL_EVERY_S）：
        # _last_long_poll 记录上次成功执行 `adb devices -l` 的 monotonic 时刻；
        # _force_long_next 在新设备接入时置位，让下一轮补一次型号。
        self._last_long_poll = 0.0
        self._force_long_next = False
        # 版本不一致提示只播一次：每 5s 刷屏没有意义，用户看到一次就够去统一 adb。
        self._version_mismatch_warned = False
        # 长连接会话守卫：返回 True 表示此刻有录屏 / 落盘抓取等长连接在跑，
        # 不允许自动重启 adb server（见 _poll_devices）。默认无守卫。
        self.inflight_guard = None
        # adb 主机侧 I/O 串行锁：轮询（adb devices）与文件列表 / 命令 shell 等
        # 短命令不能同时压在一条 USB 链路上。部分车机 adbd 在「shell + devices
        # 并发」时会直接断链（现场：列目录期间每 5 秒一次轮询，随后 error:
        # closed / 设备消失）。轮询拿不到锁就跳过本轮，文件操作则排队等轮询
        # 结束后再执行。RLock 允许 list_dir 持有外层锁、内部 _shell 重入。
        self.adb_io_lock = threading.RLock()
        # adb 服务端维护窗口截止时刻（monotonic）：>now 时 refresh 不跑任何
        # adb 命令（见 pause_adb）。由「重启ADB」这类 kill-server /
        # start-server 命令在执行前设置。
        self._adb_quiet_until = 0.0

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _update_snapshot(self, plan):
        self.device_state = dict(plan["states"])
        models = dict(plan["models"])
        # 宽限内消失的设备不在 plan["models"]（只含在列表设备）里，从上一轮
        # 快照继承型号，保证 UI 置灰卡片仍显示型号而不是 "unknown model"。
        for s in plan["absent_streak"]:
            if s not in models and s in self.device_model:
                models[s] = self.device_model[s]
        self.device_model = models
        for s, m in models.items():
            if m:
                self._model_cache[s] = m
        self.device_checked = dict(plan["checked"])
        self._absent = dict(plan["absent_streak"])

    # ------------------------------------------------------------------
    # adb 服务端维护窗口
    # ------------------------------------------------------------------
    def pause_adb(self, seconds=None):
        """进入 adb 服务端维护窗口：窗口内 refresh 完全不跑 adb 命令。

        由「重启ADB」这类包含 taskkill / kill-server / start-server 的命令在
        执行前调用。原因：server 不在时，任何 adb 客户端命令（包括我们 5s 一次
        的 `adb devices`）都会**自动拉起一个 server**；它与命令自己的
        kill-server / start-server 交叉执行，几秒内 server 被反复杀/拉，
        USB transport 被撕掉后设备可能再也回不来（现场：重启后设备短暂出现，
        随即 `error: closed` 并消失）。窗口内连 `_fail_streak` / 缺席计数都
        不推进，避免维护动作被误判成「设备掉线」。
        """
        secs = ADB_MAINTENANCE_QUIET_S if seconds is None else float(seconds)
        with self._lock:
            self._adb_quiet_until = max(
                self._adb_quiet_until, time.monotonic() + max(0.0, secs))
        _rlog.event("device", "adb_maintenance", level="INFO", seconds=secs)

    def adb_paused(self):
        """当前是否处于 adb 服务端维护窗口（窗口内不要跑 adb）。"""
        return time.monotonic() < self._adb_quiet_until

    def expect_adbd_restart(self, serial, seconds=None):
        """登记「这台设备即将重启设备端 adbd」，临时延长它的断开宽限。

        `adb root` / `adb unroot` 会重启设备端 adbd：设备必然从 `adb devices`
        里消失一段时间（车机还要再等 USB 重枚举与 system_server 就绪，十几秒
        回不来是常态），远超默认 `DEVICE_GONE_GRACE_S`。不登记的话：
          * 设备卡在 15 秒后被判「已断开（已移除）」，勾选记忆一并遗忘；
          * 设备其实还在重启，用户看到的却是「只执行了一条 adb root，设备就掉了」。
        登记后这台设备按 `ADB_RESTART_GRACE_S` 计算宽限：宽限内继续以置灰卡片
        保留勾选，设备回到列表即自动恢复；回到列表（或超宽限遗忘）后登记自动清除。
        """
        secs = ADB_RESTART_GRACE_S if seconds is None else float(seconds)
        if not serial or secs <= 0:
            return
        with self._lock:
            self._grace[serial] = max(self._grace.get(serial, 0.0), secs)
            # 兄弟设备：它们不动 adbd，但可能被同一次 USB 重枚举带下去。
            # 只登记时间窗，不碰它们自己的 _grace（那是「正在重启」的语义）。
            until = time.monotonic() + secs
            for _s in list(self.device_state):
                if _s and _s != serial:
                    self._sibling_until[_s] = max(
                        self._sibling_until.get(_s, 0.0), until)
        _rlog.event("device", "expect_adbd_restart", level="INFO",
                    serial=serial, grace_s=secs,
                    siblings=len(self._sibling_until))

    def wait_adb_idle(self, timeout=12.0):
        """等待 adb 服务端维护窗口结束，返回是否已可安全执行 adb。

        文件列表这类由前端自动触发的 `adb shell` 不属于 `refresh()`，不会被
        ``adb_paused()`` 拦住。若在「重启ADB」的 taskkill / kill-server /
        start-server 序列里跑 `adb shell ls`，正好撞上 server 被杀的瞬间，
        就会出现 `error: closed`，并可能在 USB 重枚举窗口内把设备彻底拖掉。
        这里让调用方在后台线程里等窗口结束再动 adb；等不到（命令卡住）就跳过，
        由下一次设备事件/手动刷新再补。
        """
        deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            if not self.adb_paused():
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.1)

    # ------------------------------------------------------------------
    # 刷新
    # ------------------------------------------------------------------
    def refresh(self, adb="adb", verbose=False, wait=False):
        """执行 `adb devices -l` 并广播结果。

        返回 True 表示列表有实质变化（前端据此重建设备卡片）。
        verbose=True 用于手动刷新：无论有无变化都补一条“完成”状态；
        自动轮询传 verbose=False，无变化时完全静默，避免每 5 秒刷屏。
        wait=True 用于**用户在等结果**的场合（手动点「刷新」）：撞上正在进行的
        一轮时先等它结束（上限 BUSY_WAIT_S）再自己刷一次，等不到就明确告知；
        wait=False 时维持旧行为（立刻放弃，供自动轮询——它下一秒还会再来，
        排队没有意义）。

        刷新失败（超时 / 异常 / 可疑空结果重试后仍失败）时返回 False 且
        **不清空快照**：界面继续展示上一次的设备列表，防止 adb 偶发抖动被
        用户当成「程序自动断连」。
        """
        # owner 必须用 _acquire **返回**的那个 id，不能回头读 self._busy_owner：
        # 两者之间若有别的线程强制释放了 _busy 并接管（僵死刷新被解锁、新持有者
        # 上位），读到的就是**别人的** id，finally 里「owner 匹配才释放」的判断
        # 于是成立 —— 本轮把新持有者的刷新互斥锁给释放了，两轮 adb devices 并发。
        # adb 服务端维护窗口（「重启ADB」的 taskkill / kill-server /
        # start-server 序列）：此时跑 adb devices 会在 server 不在时拉起一个
        # 新 server，与命令里的 kill/start 交叉，反复撕扯 USB transport。
        # 直接跳过本轮（不推进失败计数、不动缺席宽限），窗口结束后下一轮自动恢复。
        if self.adb_paused():
            if verbose and self.bus:
                self.bus.push("status", {
                    "type": "info",
                    "text": "ADB 服务正在重启，设备列表稍后自动恢复…"})
            return False
        owner = self._acquire(wait, verbose)
        if not owner:
            return False
        try:
            # adb 的 I/O 放在锁外：即便 adb 卡满 10s，用户勾选设备也不被阻塞
            raw = self._poll_devices(adb, verbose)
            if raw is None:
                return False        # 失败：保留上一轮快照，不广播、不清空
            devices = parse_devices(raw)
            # 轻量轮询（不带 -l）拿不到型号：用上一轮快照补全，避免每 5 秒
            # 把 model 清空一次，触发 model_changed → 前端整表重建。型号只在
            # 完整轮询（首次 / 手动 / 新设备 / 每 5 分钟）时真正刷新。
            with self._lock:
                prev_models = dict(self._model_cache)
                prev_models.update(self.device_model)
            devices = [(s, st, m or prev_models.get(s, ""))
                       for s, st, m in devices]
            # 读旧快照 + 规划 + 写新快照 + 广播必须原子化，与 toggle 等互斥
            with self._lock:
                self._had_devices = bool(devices)
                # 本轮生效的宽限 = 目标设备自身的「正在重启」宽限 + 兄弟设备的时间窗
                # （后者只认截止时刻，过期即丢）。合并放在锁内，与 expect_adbd_restart
                # 的登记互斥；宽限值统一取 ADB_RESTART_GRACE_S —— 消失是从「它自己
                # 消失的那一刻」开始算的，不需要再按剩余窗口缩短。
                now_mono = time.monotonic()
                grace = dict(self._grace)
                for _s, _until in list(self._sibling_until.items()):
                    if _until <= now_mono:
                        self._sibling_until.pop(_s, None)
                        continue
                    grace.setdefault(_s, ADB_RESTART_GRACE_S)
                plan = plan_devices(
                    self.device_checked, self.device_state,
                    self.device_model, devices, prev_absent=self._absent,
                    grace=grace)
                # 「预期重启 adbd」的延长宽限只服务于那一次重启：设备回到列表
                # （states）或已按超宽限遗忘（gone）后立刻回归默认宽限，避免
                # 一次 root 切换让这台设备此后永远多等 90 秒才被判定断开。
                for _s in [s for s in self._grace
                           if s in plan["states"] or s in plan["gone"]]:
                    self._grace.pop(_s, None)
                # 「首次加载」只在**第一次成功轮询**时成立。
                # core.devices.plan_devices 判定 first_load 的依据是「勾选 / 状态 /
                # 消失记忆全为空」—— 一台设备都没有时这三者永远为空，于是每一轮
                # 轮询都会被当成首次加载，`changed` 恒为 True：程序开着但还没插设备
                # （最常见的空闲状态）每 5 秒就广播一次 devices，前端跟着整表重建，
                # 与 verbose=False「无变化完全静默」的承诺、以及注释里
                # 「一打开程序不冒提示」都相矛盾。
                first_load = plan["first_load"] and not self._polled_once
                self._polled_once = True
                changed = bool(plan["changed"] or first_load)
                self._update_snapshot(plan)
                if self.bus:
                    # 差异播报：首次加载不播“新增”（一打开程序不冒提示）
                    if not first_load:
                        for s in plan["recovered"]:
                            _rlog.event("device", "recovered", level="INFO",
                                        serial=s)
                            self.bus.push("status", {
                                "type": "info", "text": f"✓ 设备已重连：{s}"})
                        for s in plan["newly_absent"]:
                            _rlog.event("device", "absent", level="WARNING",
                                        serial=s)
                            self.bus.push("status", {
                                "type": "warn",
                                "text": f"⚠ 设备短暂失联：{s}（保留勾选，重连后自动恢复）"})
                        for s in plan["gone"]:
                            _rlog.event("device", "gone", level="WARNING",
                                        serial=s)
                            self.bus.push("status", {
                                "type": "warn",
                                "text": f"⚠ 设备已断开：{s}（已移除）"})
                        for s in plan["added"]:
                            if s in plan["recovered"]:
                                continue
                            self.bus.push("status", {
                                "type": "info", "text": f"✓ 检测到新设备：{s}"})
                        for s in plan["state_changed"]:
                            _rlog.event(
                                "device", "state_changed", level="WARNING",
                                serial=s, state=plan["states"].get(s, ""))
                            self.bus.push("status", {
                                "type": "warn",
                                "text": "⚠ 设备 {} 状态变为「{}」".format(s, state_label(plan["states"].get(s, "")))})
                    if changed:
                        self.bus.push("devices", {
                            "items": plan["items"],
                            "usable": list(plan["usable_serials"]),
                            "added": [] if first_load else plan["added"],
                            "gone": [] if first_load else plan["gone"],
                            "stat_changed": [] if first_load else plan["stat_changed"],
                            "dropped": plan["dropped"],
                            "changed": changed,
                            "count": len(devices),
                        })
                    if verbose:
                        self.bus.push("status", {
                            "type": "info",
                            "text": f"刷新完成：当前 {len(devices):d} 台设备"})
                return changed
        finally:
            with self._lock:
                # 只释放自己持有的那次；若已被强制释放 + 新持有者接管，
                # 绝不能把新一轮刷新的 _busy 清掉
                if self._busy_owner == owner:
                    self._busy = False
                    self._busy_since = 0.0
                    # 只在真正释放（owner 匹配）时唤醒等待方。被强制解锁的旧
                    # owner 回来时 owner 已不匹配，此时若仍 set，等待方 _idle
                    # .wait 会立即返回、但 _busy 仍被新 owner 持着，循环里没有
                    # sleep，于是忙自旋到 12s 超时（100% CPU + 界面卡顿）。
                    self._idle.set()

    # ------------------------------------------------------------------
    # 刷新互斥
    # ------------------------------------------------------------------
    def _acquire(self, wait, verbose):
        """尝试占用刷新互斥；占用成功返回 owner id（>0），失败返回 0。

        wait=True 时若已被占用，就等上一轮结束（上限 BUSY_WAIT_S）再抢；
        等不到（或 wait=False 直接放弃）时，**手动刷新必须给出回音** ——
        否则用户点「刷新」看到的是彻底的静默，只能反复点。自动轮询
        （verbose=False）保持静默放弃，它下一秒还会再来。

        强制释放：若 _busy 持续超过 BUSY_FORCE_RELEASE_S，认为上一轮
        refresh 已经僵尸化（adb 卡死、进程异常退出等），强制解锁让下一轮
        刷新能跑起来——而不是让「刷新正在进行中」这个假信号永远堵着。
        强制释放时会分配新的 owner id，僵死线程回来后不会误释放新的
        持有者（finally 里检查 owner 匹配才释放）。
        """
        # 用单调时钟：墙钟被 NTP 校准 / 用户手动改时间时，time.time() 可能
        # 突然跳变 —— 跳到未来会让一条活着的刷新被误判成「超时卡死」而强制
        # 解锁（两轮 adb devices 并发），跳到过去则让卡死信号永远不触发。
        deadline = time.monotonic() + (BUSY_WAIT_S if wait else 0)
        while True:
            now = time.monotonic()
            with self._lock:
                if not self._busy:
                    self._busy = True
                    self._busy_since = now
                    owner = self._next_owner
                    self._next_owner += 1
                    self._busy_owner = owner
                    self._idle.clear()
                    return owner
                # 强制释放：_busy 持续超阈值
                if now - self._busy_since > BUSY_FORCE_RELEASE_S:
                    if self.bus:
                        self.bus.push("status", {
                            "type": "warn",
                            "text": f"⚠ 上一轮设备刷新已超时卡死（{now - self._busy_since:.0f}s），已强制解锁，本轮将重新执行刷新。"})
                    owner = self._next_owner
                    self._next_owner += 1
                    self._busy_since = now
                    self._busy_owner = owner
                    self._idle.clear()
                    return owner
            remain = deadline - time.monotonic()
            if remain <= 0:
                break
            # Event 已 set（上一轮刚结束）时立即返回，下一圈重新抢锁
            self._idle.wait(remain)
        if verbose and self.bus:
            self.bus.push("status", {
                "type": "warn",
                "text": "设备刷新正在进行中（上一轮 adb devices 还没返回），"
                        "请稍后再点一次「刷新」。"})
        return 0

    # ------------------------------------------------------------------
    # 防误报断连：轮询 + 重试 + 自愈（I/O 均在锁外执行）
    # ------------------------------------------------------------------
    def _poll_devices(self, adb, verbose):
        """串行化外壳：拿不到 adb I/O 锁就跳过本轮，不与文件 shell 抢 USB。"""
        if not self.adb_io_lock.acquire(timeout=0.3):
            _rlog.event("device", "poll_skip_busy", level="DEBUG",
                        reason="file_io")
            if verbose and self.bus:
                self.bus.push("status", {
                    "type": "info",
                    "text": "文件操作进行中，设备列表稍后自动刷新…"})
            return None
        try:
            return self._poll_devices_locked(adb, verbose)
        finally:
            self.adb_io_lock.release()

    def _poll_devices_locked(self, adb, verbose):
        """执行 `adb devices` / `adb devices -l`，带可疑结果重试与 server 自愈。

        返回原始输出文本；返回 None 表示本轮刷新失败（调用方应保留快照）。

        **轻量轮询**：日常每 5 秒只跑不带 ``-l`` 的 ``adb devices``——server 直接
        回传 transport 状态，不逐台向设备读取型号等属性。完整 ``-l`` 仅在首次
        加载、手动刷新、发现新设备后的下一轮、以及每
        ``DEVICE_LONG_POLL_EVERY_S`` 秒补一次型号时执行（见 core.constants）。
        """
        # 连续失败达到阈值：先尝试拉起 adb server 再轮询。server 被其他工具
        # 杀掉后，不自愈则之后每次调用都会立刻失败，只能等用户手动干预。
        # _heal_pending 保证一段连续失败里只自愈一次（start-server 在 server
        # 存活时虽便宜，也没必要每 5s 调一次）。
        with self._lock:
            heal_now = (self._fail_streak >= DEVICE_SERVER_HEAL_AFTER
                        and not self._heal_pending)
            want_long = bool(
                verbose
                or self._force_long_next
                or not self._polled_once
                or self._last_long_poll <= 0
                or (time.monotonic() - self._last_long_poll
                    >= DEVICE_LONG_POLL_EVERY_S))
        if heal_now and self.adb_paused():
            # 维护窗口内绝不自愈：start-server 会与命令里的 kill/start 抢 server。
            heal_now = False
        if heal_now and self._inflight_blocks_heal():
            # 有录屏 / 落盘抓取在跑时**绝不**自动重启 adb server。
            # `adb start-server` 在 server 活着但忙得不应答时会先把它 kill 再拉起
            # （客户端那句 "adb server didn't ACK; killing"），所有在途的
            # `adb shell` 连接随之断开 —— 设备明明好好的，我们的自愈却把正在录的
            # screenrecord 掐死了，用户只会看到「录屏意外中断」。
            # 这类连续失败多半只是 USB 带宽被满缓冲 logcat 占满导致的超时，等它
            # 过去即可；若 server 真死了，录屏客户端本来也会一起退出并走收尾，
            # 那时会话已结束，下一轮失败就能正常自愈。
            # 注意这里不置 _heal_pending：等会话结束后仍要允许补上这次自愈。
            _rlog.event("device", "heal_deferred", level="INFO",
                        reason="inflight_sessions",
                        fail_streak=self._fail_streak)
            heal_now = False
        if heal_now:
            with self._lock:
                self._heal_pending = True
            if not _adb_server_down():
                # server 还活着（只是忙得不应答）或探测结果不确定：这时跑
                # `adb start-server` 可能先 kill 再拉起，把所有在途连接和无线
                # 设备一起掐断 —— 宁可这一轮不恢复，也不能让自愈本身制造
                # 「设备掉线」。与本文件上方 inflight 守卫同一个道理。
                _rlog.event("device", "heal_skip_server_alive", level="WARNING",
                            fail_streak=self._fail_streak)
            else:
                _rlog.event("device", "heal_start_server", level="WARNING",
                            fail_streak=self._fail_streak, adb=adb)
                self._start_server(adb)

        had = self._had_devices
        confirmed_empty = None   # 最后一次尝试「成功但返回空列表」时的原始输出
        last_err = ""
        for attempt in range(DEVICE_RETRY_MAX + 1):
            if self.adb_paused():
                # 本轮刷新是维护窗口开始前发起的：重试会重新拉起 server，
                # 与命令里的 taskkill / kill-server 交叉。直接放弃本轮。
                return None
            if attempt:
                time.sleep(DEVICE_RETRY_GAP_S)
            try:
                cmd = [adb, "devices"] + (["-l"] if want_long else [])
                out = subprocess.run(  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
                    cmd, **adb_kwargs(DEVICE_POLL_TIMEOUT))
                raw = out.stdout or ""
                rc = getattr(out, "returncode", 0)
                stderr_text = getattr(out, "stderr", "") or ""
                if _ADB_VERSION_MISMATCH_RE.search(stderr_text):
                    # 即使这一轮拿到了设备列表也要提示：导致掉线的正是这句
                    # 「killing...」—— 客户端已经把一个版本不同的 server 杀掉了。
                    self._warn_version_mismatch(adb)
                parsed_now = parse_devices(raw)
                if rc != 0 and not parsed_now:
                    # adb 客户端自己失败了（server 版本不匹配 / 连不上 daemon /
                    # server 被杀……），此时 stdout 往往是空串。绝不能把它当成
                    # 「设备全拔了」——那会把仍在线的设备判成掉线，过几个宽限
                    # 周期就从列表移除；而用户用别的 adb 一查却明明在线。
                    # 按本轮刷新失败处理：保留上一轮快照、计入失败次数。
                    err_text = (getattr(out, "stderr", "") or "").strip()
                    raw, err = None, (err_text[:160] or f"adb 退出码 {rc}")
                else:
                    err = ""
            except subprocess.TimeoutExpired:
                raw, parsed_now, err = None, [], "timeout"
            except Exception as ex:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                raw, parsed_now, err = None, [], str(ex) or ex.__class__.__name__
            if raw is not None:
                if parsed_now or not had:
                    # 正常结果：解析出设备，或本来就没有设备（首刷 / 确实全拔了）
                    self._note_poll_success(raw, want_long)
                    return raw
                # 可疑：上一轮还有设备，这次一个都没有——adb server 重启 /
                # USB 重枚举的典型瞬间表现。记下这次「成功但为空」，继续重试。
                err = "empty"
                confirmed_empty = raw
            else:
                # 本次尝试本身失败：**前一次**的空结果不能当成「此刻确认空」。
                # 否则「第一次抖动返回空 + 第二次超时」就被判成设备全掉线，
                # 正是本轮要防的误报。
                confirmed_empty = None
            last_err = err
        if confirmed_empty is not None:
            # 最后一次尝试成功返回了空列表：接受「设备确实都不在了」的事实，
            # 交由 plan_devices 走宽限流程（置灰保留勾选，超宽限才遗忘），
            # 与「真拔线」同路径，不误报为刷新失败。
            self._note_poll_success(confirmed_empty, want_long)
            return confirmed_empty
        # 整轮尝试都以失败告终（含「最后一次失败」）：保留上一轮快照
        # （不清空、不播 gone），按限频提示。
        with self._lock:
            self._fail_streak += 1
            # 限频计时也用单调时钟，避免系统改时间后失败提示被长时间吞掉。
            now = time.monotonic()
            due = verbose or (
                now - self._last_fail_notice >= FAIL_NOTICE_INTERVAL_S)
            if due and self.bus:
                self._last_fail_notice = now
                self.bus.push("status", {
                    "type": "warn",
                    "text": self._fail_text(last_err, had)})
        return None

    def _note_poll_success(self, raw, want_long):
        """一轮轮询成功后的状态维护（失败计数清零 + 下次是否补完整型号）。

        轻量轮询拿不到型号：只要出现**此前没见过**的序列号，就把下一轮标记为
        完整轮询（``-l``），让新设备在 5 秒内补上型号，而不是等 5 分钟周期。
        已缓存过型号的设备不再反复触发 ``-l``，避免又把 USB 属性查询打成每 5
        秒一次。
        """
        now = time.monotonic()
        with self._lock:
            self._fail_streak = 0
            self._heal_pending = False
            if want_long:
                self._last_long_poll = now
                self._force_long_next = False
                for s, _st, m in parse_devices(raw):
                    if s and m:
                        self._model_cache[s] = m
            elif any(s not in self._model_cache and s not in self.device_model
                     for s, _st, _m in parse_devices(raw)):
                self._force_long_next = True
        if want_long:
            _rlog.event("device", "poll_long", level="DEBUG", reason="full")

    @staticmethod
    def _fail_text(err, had_devices):
        """刷新失败的提示文案（区分超时 / 空结果 / 其它异常）。"""
        if not had_devices:
            # 本来就没有设备（或已全部拔掉）：失败只是「没刷到」，不断连误报
            return f"设备刷新未完成（{'adb 无响应' if err == 'timeout' else err or '未知原因'}）。"
        return ("设备刷新超时（adb 无响应），已保留上次的设备列表。"
                if err == "timeout" else
                "设备刷新未返回列表（adb 可能正被其他程序占用），已保留上次的设备列表。"
                if err == "empty" else
                f"设备刷新失败：{err or '未知原因'}（已保留上次的设备列表）。")

    def _warn_version_mismatch(self, adb):
        """一次性播报「客户端与 adb server 版本不一致」。

        adb 遇到版本不一致会先 kill 掉在跑的 server 再拉起自己的 —— 所有在途
        连接与无线设备随之断开。这正是「程序一跑，某些设备就反复掉线，而命令行
        单独查却一直在线」的常见根因之一（两份不同版本的 adb 互相踢 server）。
        程序没法替用户统一版本，但必须把这句被丢掉的 stderr 翻译成人能看懂的
        告警，并给出可执行的处置方向。
        """
        with self._lock:
            if self._version_mismatch_warned:
                return
            self._version_mismatch_warned = True
        _rlog.event("device", "adb_version_mismatch", level="WARNING", adb=adb)
        if self.bus:
            self.bus.push("status", {
                "type": "warn",
                "text": "⚠ 检测到 adb 版本不一致：程序用的 adb 与正在运行的 adb "
                        "server 版本不同，adb 会反复「杀掉旧 server 再拉起」，"
                        "导致设备（尤其无线调试）反复掉线。请在「关于 → adb 路径」"
                        "统一为同一份 adb（与命令行 where adb 指向一致）。"})

    @staticmethod
    def _start_server(adb):
        """尝试拉起 adb server（自愈）；失败静默（下次轮询会再次尝试）。"""
        try:
            res = subprocess.run([adb, "start-server"], **adb_kwargs(8))  # noqa: PLW1510  失败不致命，调用方自行核对 returncode
            code = getattr(res, "returncode", "?")
            _rlog.event("device", "start_server_result",
                        level="INFO" if code == 0 else "WARNING",
                        returncode=code)
        except Exception as ex:  # noqa: BLE001  失败不致命，调用方下一轮再试
            _rlog.error("device", ex, scope_detail="start_server")

    def _inflight_blocks_heal(self):
        """是否有长连接会话在跑，从而必须暂缓 adb server 自愈。

        守卫由上层（WebApi）注入：它知道有没有设备正在录屏 / 抓取日志。取不到
        结论时报 False（保持旧行为：该自愈就自愈），避免因为查询异常而让卡死的
        adb server 永远得不到恢复。
        """
        guard = self.inflight_guard
        if guard is None:
            return False
        try:
            return bool(guard())
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return False

    # ------------------------------------------------------------------
    # 勾选操作（全部加锁，与自动轮询的 refresh 并发安全）
    # ------------------------------------------------------------------
    def toggle(self, serial, on):
        """勾选/取消一台设备；不可操作设备一律忽略。返回是否生效。"""
        with self._lock:
            if serial in self.device_state and is_usable(self.device_state.get(serial, "")):
                self.device_checked[serial] = bool(on)
                return True
            return False

    def toggle_all(self):
        """全选 / 取消全部（仅作用于可操作设备）。
        返回 (new_state, changed)；new_state 为全部勾选后的 bool。
        """
        with self._lock:
            usable = [s for s, st in self.device_state.items() if is_usable(st)]
            if not usable:
                return False, False
            want_all = not all(self.device_checked.get(s) for s in usable)
            changed = any(
                bool(self.device_checked.get(s)) != want_all for s in usable)
            for s in usable:
                self.device_checked[s] = want_all
            return want_all, changed

    def selected_serials(self):
        """当前勾选且可操作（state==device）的设备序列号（下发目标）。

        勾选态是「粘性」的：一台曾勾选的设备即便短暂失联/状态异常也会保留勾选记忆，
        但其不在 device_state（或状态不可用）时一律不能作为下发目标，避免把命令
        发给一台当前不可达的设备。宽限内设备的虚拟 state=reconnecting 同样不可用。
        """
        with self._lock:
            return [
                s for s in self.device_checked
                if self.device_checked.get(s)
                and is_usable(self.device_state.get(s, ""))
            ]

    # ------------------------------------------------------------------
    # 快照
    # ------------------------------------------------------------------
    def get_items(self):
        """序列化当前设备快照（前端 / 事件共用）。

        含宽限内「短暂失联」的设备（state=reconnecting、ok=False、置灰展示），
        与 plan_devices 产出的 items 语义一致；顺序为在列表设备 + 宽限设备。
        """
        with self._lock:
            items = [
                {
                    "serial": s, "state": self.device_state.get(s, ""),
                    "model": self.device_model.get(s, ""),
                    "ok": is_usable(self.device_state.get(s, "")),
                    "checked": bool(self.device_checked.get(s)),
                }
                for s in self.device_state
            ]
            for s in sorted(self._absent):
                if s in self.device_state:
                    continue
                items.append({
                    "serial": s, "state": ABSENT_STATE,
                    "model": self.device_model.get(s, ""),
                    "ok": False, "checked": bool(self.device_checked.get(s)),
                })
            return items
