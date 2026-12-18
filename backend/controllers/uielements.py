"""backend.controllers.uielements —— 界面元素审查（uiautomator dump）。

对单台设备取一次「界面 hierarchy 树 + 当前截图」，供前端像 Appium Inspector
那样审查 / 识别当前界面元素。采集是同步请求-响应（一次 dump + 一次截图通常
1~3 秒），前端用 callApi 等待即可，不走 Worker/事件总线 —— 这样树与图属于同
一次点击，语义清晰，也免去处理迟到事件覆盖。

设备端 dump 与截图各自都有双通道降级；本模块只负责编排与回传，真正的解析在
core/ui_dump.py（纯函数，便于单测）。
"""
import base64
import contextlib
import itertools
import threading
import time

from backend.controller import ScreenCapturer, os
from core.longpath import long_path, path_isfile
from core.prefs import (
    load_prefs,
    parse_ui_dump_channels,
    save_prefs,
    serialize_ui_dump_channels,
)
from core.ui_dump import (
    build_tree,
    dump_hierarchy_ex,
    hierarchy_fingerprint,
    is_uiautomator_busy,
    notes_payload,
)


def _remembered_channel(serial):
    """读某设备上次成功的 dump 通道；无记录 / 配置损坏时返回空串（走默认顺序）。"""
    raw = load_prefs().get("ui_dump_channels", "")
    return parse_ui_dump_channels(raw).get(serial, "")


def _remember_channel(serial, channel):
    """记住某设备成功的 dump 通道；仅在变化时落盘，失败静默（不影响采集）。"""
    if channel not in ("tty", "file"):
        return
    raw = load_prefs().get("ui_dump_channels", "")
    mapping = parse_ui_dump_channels(raw)
    if mapping.get(serial) == channel:
        return
    mapping[serial] = channel
    save_prefs({"ui_dump_channels": serialize_ui_dump_channels(mapping)})

# 同一进程内并发 dump 会争抢设备端 uiautomator 进程；用模块级锁串行化。
# 单实例 WebApi 下等价于实例锁；多实例（测试）下也安全。
_UI_DUMP_LOCK = threading.Lock()

# monkey 压测刚结束时设备界面常仍在动画/切换，uiautomator dump 等不到 idle
# 会暂时失败。等这么久再重试一次（只重试一次，不无限等），能让绝大多数
# 「刚跑完 monkey 就点元素审查」的场景自愈；非暂时性错误不重试。
_BUSY_RETRY_DELAY_S = 1.5


def _sleep_before_retry():
    """等待设备界面松弛后重试（独立成函数，便于单测精确 patch 而不污染全局 time）。"""
    time.sleep(_BUSY_RETRY_DELAY_S)

# 采集版本序号：每次成功采集自增，供前端判断「这份快照是否已被新采集取代」。
_CAPTURE_SEQ = itertools.count(1)


class UiElementsMixin:
    """界面元素审查：采集 hierarchy 树 + 截图。"""

    def ui_notes(self):
        """返回结构化「已知限制 / 优化切入点」清单，供界面展示。"""
        return {"ok": True, "notes": notes_payload()}

    def ui_dump(self, serial=None, with_image=True, check_stability=True):
        """采集指定设备的界面元素树（含截图 base64）。

        :param serial: 设备序列号；留空时取当前勾选的第一台（前端一般显式传）。
        :param with_image: 是否同时抓当前截图用于框选；默认 True。
        :param check_stability: 是否在截图后再取一次 hierarchy 比对「树/图是否
            同一帧」；默认 True。界面正在动画/滚动/刷新时两次指纹不同，回传
            ``stable=False`` 让前端提示框可能偏移。多花一次 dump（约 0.3~1s），
            高频自动刷新场景可传 False 关掉。
        :return: dict::

            {
              "ok": bool,
              "serial": str,
              "tree": [...], "flat": [...], "count": int, "rotation": int,
              "image": base64-png（无图时空串）, "image_name": str,
              "error": str,            # 采集失败原因
              "partial": bool,         # 树成功但截图失败（或反之）
              "captured_at": float,    # 采集完成时刻（time.time()），供前端提示快照新鲜度
              "capture_seq": int,      # 采集版本序号，单调递增
              "stable": bool,          # 树/图是否同一帧；False=界面变化中框可能偏移
              "channel": str,          # 实际成功的 dump 通道 tty/file
              "capture_ms": int,       # 本次采集总耗时毫秒
            }
        """
        if getattr(self.state, "shutting_down", False):
            return {"ok": False, "reason": "shutting_down", "error": "程序正在退出"}
        s = (serial or "").strip()
        if not s:
            serials = self._target_serials(None)
            s = serials[0] if serials else ""
        if not s:
            return {"ok": False, "reason": "no_device", "error": "请先勾选一台设备"}

        adb = self._adb_argv()
        io_lock = getattr(getattr(self, "devices", None), "adb_io_lock", None)
        # 串行化：两台设备连点也逐个采，避免争抢设备端 uiautomator；
        # 同时与 5s 一次的 `adb devices` 轮询 / 其它 adb shell 互斥——长 dump
        # 期间让轮询主动跳过，而不是并发压 USB 把脆弱车机 adbd 拖断。
        with _UI_DUMP_LOCK, (io_lock or contextlib.nullcontext()):
            t0 = time.time()
            # 用上次成功的通道优先，避免车机上 /dev/tty 不通时每次都先失败再降级。
            prefer = _remembered_channel(s)
            xml, dump_err, used_ch = dump_hierarchy_ex(adb, s, prefer)
            # monkey 压测刚结束时界面持续动画/切换，uiautomator 等不到 idle
            # 而失败是暂时性的：等界面松弛后重试一次通常就好。若不加这一步，
            # 用户「跑完 monkey 再点元素审查」必然看到 dump_failed，而其实
            # 设备并没有坏、只是慢了一拍。非暂时性错误（权限/ROM 裁剪等）
            # 不重试，保持快速失败，避免把明确错误拖成两次无谓等待。
            if not xml and is_uiautomator_busy(dump_err):
                _sleep_before_retry()
                xml, dump_err, used_ch = dump_hierarchy_ex(
                    adb, s, used_ch or prefer)
            if not xml:
                return {"ok": False, "serial": s, "reason": "dump_failed",
                        "error": dump_err, "partial": False,
                        "tree": [], "flat": [], "count": 0, "rotation": 0,
                        "image": "", "image_name": ""}
            # 通道可能已变（记忆的那条失效、自动降级成功）→ 刷新记忆供下次直接用
            _remember_channel(s, used_ch)

            parsed = build_tree(xml)
            # dump 拿到了内容、但 Hierarchy 解析失败（畸形/损坏 XML / 超深度 /
            # 带实体等）时，必须如实报失败。早前不看 parsed["ok"]，把空树当成
            # 「采集成功」返回，前端只显示「树为空」——用户以为界面没有可识别
            # 元素，而不是这次 dump 坏了，白白排查半天。
            if not parsed.get("ok"):
                return {"ok": False, "serial": s, "reason": "parse_failed",
                        "error": parsed.get("error") or "hierarchy 解析失败",
                        "partial": False, "tree": [], "flat": [], "count": 0,
                        "rotation": 0, "image": "", "image_name": ""}
            image, image_name, image_err = "", "", ""
            if with_image:
                image, image_name, image_err = self._ui_capture_image(adb, s)

            # 稳定性检测：截图夹在两次 dump 之间。若两次 hierarchy 指纹一致，
            # 说明整个采集窗口内界面静止，树与图来自同一帧、框选可信；指纹不同
            # 则界面在动（动画/滚动/刷新），提示框可能偏移、建议静止后重采。
            # 二次 dump 失败时不误报为「不稳定」（首帧已成功，保守记 True）。
            stable = True
            if check_stability:
                xml2, _, _ = dump_hierarchy_ex(adb, s, used_ch)
                if xml2:
                    stable = (hierarchy_fingerprint(xml) ==
                              hierarchy_fingerprint(xml2))
            capture_ms = int((time.time() - t0) * 1000)

            result = {
                "ok": True,
                "serial": s,
                "tree": parsed["tree"],
                "flat": parsed["flat"],
                "count": parsed["count"],
                "rotation": parsed.get("rotation", 0),
                "image": image,
                "image_name": image_name,
                "error": "",
                "partial": bool(image_err),
                "stable": bool(stable),
                "channel": used_ch,      # 实际成功的 dump 通道 tty/file
                "capture_ms": capture_ms,
                "captured_at": time.time(),
                "capture_seq": next(_CAPTURE_SEQ),
            }
            # 树拿到了但截图失败：仍返回树（可看属性），把原因放进 note 让前端提示。
            if image_err:
                result["image_error"] = image_err
            return result

    def _ui_capture_image(self, adb, serial):
        """抓当前帧截图并读成 base64（复用 ScreenCapturer 的双通道取图）。

        截图写到系统临时目录（save_file=False），不污染用户保存目录。
        :return: (base64 文本, 文件名, 错误文本)；失败时前两项为空。
        """
        save_dir = self._default_save_dir()
        path, err = ScreenCapturer.screenshot(adb, serial, save_dir, save_file=False)
        if not path or err or not path_isfile(path):
            return "", "", err or "截图失败（未生成文件）"
        try:
            with open(long_path(path), "rb") as f:
                data = f.read()
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return "", "", f"读取截图失败：{e}"
        if not data:
            return "", "", "截图文件为空"
        return base64.b64encode(data).decode("ascii"), os.path.basename(path), ""
