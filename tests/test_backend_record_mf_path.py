"""RecordMixin 的全走 MF（同源录制）分流测试。

[v36 全走 MF] 录屏不再依赖 ffmpeg：无论是否勾麦克风都走 MF（未勾麦走
native 无音轨纯视频模式 with_audio=False）；MF 不可用时明确报错，不再
回退到已删除的 ffmpeg 路径。验证 start/stop/cancel 都走 MF、会话结构带
'mf' 标记、异常撤销清理 native。真机 native 行为不在此覆盖。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend.controller import WebApi  # noqa: E402


class FakeSession:
    def __init__(self, **kw):
        self.output_callback = kw.get("output_callback")

    def write(self, *a, **k):
        pass


class FakeMFCapture:
    def __init__(self, available=True, build_id="mf-test-build"):
        self._available = available
        self._build_id = build_id
        self.calls = []
        self.started = {}

    @property
    def available(self):
        return self._available

    @property
    def build_id(self):
        return self._build_id

    def start_all(self, serials, save_dir, stems, sizes, endpoint,
                  with_audio=True):
        self.calls.append(("start_all", list(serials), save_dir,
                           bool(with_audio)))
        if not self._available:
            return False, "dll 缺失", {}
        self.started = {s: f"{save_dir}\\tmp_{s}.mp4" for s in serials}
        return True, "", dict(self.started)

    def stop_all(self):
        self.calls.append(("stop_all",))
        return {s: ([f"{save_dir}\\final_{s}.mp4"], "")
                for s, save_dir in [(k, os.path.dirname(v)) for k, v in self.started.items()]}

    def cancel_all(self):
        self.calls.append(("cancel_all",))


def _api(monkeypatch, tmp_path):
    import core.prefs as prefs
    monkeypatch.setattr(prefs, "prefs_path", lambda: str(tmp_path / "config.json"))
    monkeypatch.setattr(prefs, "legacy_prefs_path", lambda: str(tmp_path / "settings.json"))
    api = WebApi(session_factory=lambda **kw: FakeSession(**kw), auto_update=False)
    api._target_serials = lambda serial=None: ["SER1"]
    api._default_save_dir = lambda: str(tmp_path)
    api._enable_overlay = lambda *a, **k: None
    api._restore_overlays = lambda *a, **k: None
    api._push_status = lambda *a, **k: None
    api._push_toast = lambda *a, **k: None
    api._push_logcat_notes = lambda *a, **k: None
    api._mf_probe_size = lambda s: (1080, 1920)
    return api


def test_mf_usable_gate(monkeypatch, tmp_path):
    api = _api(monkeypatch, tmp_path)
    assert api._mf_usable() is False   # 默认 MFCaptureService 在无 dll 环境不可用
    api.mf_capture = FakeMFCapture(available=True)
    assert api._mf_usable() is True
    api.mf_capture = FakeMFCapture(available=False)
    assert api._mf_usable() is False


def test_start_shows_native_build_id(monkeypatch, tmp_path):
    """启动成功提示必须带 native 构建指纹，供日志确认 DLL 是否重新编译。"""
    api = _api(monkeypatch, tmp_path)
    statuses = []
    api._push_status = lambda level, text, *a, **k: statuses.append((level, text))
    api.mf_capture = FakeMFCapture(available=True, build_id="mf-20261123-esdsdiag-v4")
    api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    oks = [t for lvl, t in statuses if lvl == "ok" and "同源录制" in t]
    assert oks and "mf-20261123-esdsdiag-v4" in oks[-1], (
        f"启动提示应带构建指纹，实际: {oks}")


def test_start_warns_when_build_id_missing(monkeypatch, tmp_path):
    """老 DLL（无构建指纹）必须给出重编译提示，避免拿旧 DLL 反复测。"""
    api = _api(monkeypatch, tmp_path)
    statuses = []
    api._push_status = lambda level, text, *a, **k: statuses.append((level, text))
    api.mf_capture = FakeMFCapture(available=True, build_id="")
    api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    oks = [t for lvl, t in statuses if lvl == "ok" and "同源录制" in t]
    assert oks and "重新编译" in oks[-1], f"应提示重编译 dll，实际: {oks}"


def test_start_goes_mf_when_available(monkeypatch, tmp_path):
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    api.mf_capture = fake
    res = api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    assert res["ok"] is True
    assert api._rec_session.get("mf") is True
    assert any(c[0] == "start_all" for c in fake.calls)


def test_start_mf_partial_failure_is_reported(monkeypatch, tmp_path):
    """多台录制部分设备失败时要逐台点名提示，不能只播「已开始」。

    回归：start_all 只要有一台成功就返回 ok=True，失败设备被丢弃（firsts
    里没有它）。旧实现这里只播成功提示，用户以为全录上了，事后才发现少了
    设备素材。
    """
    api = _api(monkeypatch, tmp_path)
    api._target_serials = lambda serial=None: ["SER1", "SER2"]
    statuses = []
    api._push_status = lambda level, text, *a, **k: statuses.append((level, text))

    class PartialFake(FakeMFCapture):
        def start_all(self, serials, save_dir, stems, sizes, endpoint,
                      with_audio=True):
            # 只 SER1 成功；SER2 首帧超时失败
            self.started = {"SER1": f"{save_dir}\\tmp_SER1.mp4"}
            return True, "", dict(self.started)

    api.mf_capture = PartialFake(available=True)
    res = api.screen_record_start(serial=None, with_mic=True, save_dir=str(tmp_path))
    assert res["ok"] is True, "至少一台成功即视为启动成功"
    errs = [t for lvl, t in statuses if lvl == "err" and "SER2" in t]
    assert errs, "失败设备 SER2 必须有点名提示，实际状态: %r" % statuses


def test_start_without_mic_uses_mf_without_audio(monkeypatch, tmp_path):
    """[v36 全走 MF] 未勾麦克风时也走 MF，但必须 with_audio=False。

    native 收到 arate=0 后不订阅 WASAPI、不建 AAC 轨，绝不"偷偷录音"。
    这是隐私/功能回归：既全走 MF 去掉 ffmpeg，又不能录进用户的声音。
    """
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    api.mf_capture = fake
    res = api.screen_record_start(serial="SER1", with_mic=False, save_dir=str(tmp_path))
    assert res["ok"] is True
    assert api._rec_session.get("mf") is True
    starts = [c for c in fake.calls if c[0] == "start_all"]
    assert len(starts) == 1 and starts[0][3] is False, (
        f"未勾麦须走 MF 且 with_audio=False，实际: {starts}")


def test_start_with_mic_uses_mf_with_audio(monkeypatch, tmp_path):
    """[v36] 勾麦克风时走 MF 且 with_audio=True（带声录制路径不变）。"""
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    api.mf_capture = fake
    res = api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    assert res["ok"] is True
    starts = [c for c in fake.calls if c[0] == "start_all"]
    assert len(starts) == 1 and starts[0][3] is True


def test_stop_uses_mf_teardown(monkeypatch, tmp_path):
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    api.mf_capture = fake
    api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    # 让 path_exists 认下假产物
    import backend.controllers.record as rec_mod
    monkeypatch.setattr(rec_mod, "path_exists", lambda p: True)
    res = api.screen_record_stop()
    assert res["ok"] is True
    assert any(c[0] == "stop_all" for c in fake.calls)
    assert api._rec_session == {}


def test_mf_teardown_writes_logcat_coverage_notes(monkeypatch, tmp_path):
    """收尾必须把 logcat 覆盖度结论写进 sess，_push_logcat_notes 才播得出来。

    回归：`_logcat_coverage_notes` 早已实现，但 MF 收尾从未调用它，
    `sess["logcat_notes"]` 恒不存在——带日志录制掉线后的「日志有缺口」
    强提醒永远是死代码。
    """
    api = _api(monkeypatch, tmp_path)
    api.mf_capture = FakeMFCapture(available=True)
    api._stop_logcat_captures = lambda sess: None
    api._logcat_coverage_notes = lambda sess, cap_map: [("warn", "日志有缺口")]
    sess = {
        "dir": str(tmp_path), "ts": "ts1", "with_mic": False,
        "with_zip": False,
        "logcat_captures": {"SER1": str(tmp_path / "logcat_SER1.txt")},
    }
    api._mf_teardown(sess)
    assert sess["logcat_notes"] == [("warn", "日志有缺口")]


def test_mf_stop_no_video_reports_failure_not_fake_success(monkeypatch, tmp_path):
    """[真失败根治 v28] MF 收尾没产出任何视频，只有 logcat txt 时，
    完成提示绝不能谎报「✓ 录屏已完成：1 个文件已保存」。

    真机 12min 长录制：finalize 超时 + 屏障过早放弃 → 成片烂在 TEMP，
    stop_all 返回 ([], err)，但 logcat txt 仍在 → files 里有 1 个 txt。
    旧实现据 len(files) 报成功，用户去目录一看没有视频。修复后必须据实
    报失败、返回 ok=False，并把收尾错误原因带出来。
    """
    api = _api(monkeypatch, tmp_path)

    # 捕获 toast/status，验证完成提示文案
    toasts = []
    api._push_toast = lambda kind, text: toasts.append((kind, text))
    api._push_status = lambda *a, **k: None
    api._push_logcat_notes = lambda *a, **k: None

    class _NoVideoMF:
        available = True
        build_id = "mf-test"

        def start_all(self, *a, **kw):
            return True, "", {"SER1": "/tmp/reports.mp4"}

        def stop_all(self):
            # 收尾失败：没有视频成片，只有一条错误
            return {"SER1": ([], "同源合成失败：MF worker 调用超时，未捞回已发布成片")}

        def cancel_all(self):
            pass

    api.mf_capture = _NoVideoMF()

    # 构造已经在录制中的 MF 会话，附带一个存在的 logcat txt（真机情形）
    log = tmp_path / "logcat_SER1.txt"
    log.write_text("log line\n", encoding="utf-8")
    api._rec_session = {
        "ts": "20261125_150427", "dir": str(tmp_path), "with_zip": False,
        "mf": True, "videos": {}, "mic_path": None, "mic_started": True,
        "devaudio": {}, "logcat_captures": {"SER1": str(log)},
        "pointer_location_prev": {}, "show_touches_prev": {},
    }

    res = api.screen_record_stop()
    assert res["ok"] is False and res["reason"] == "no_video", res
    # 绝不能出现谎报成功的完成提示
    done_ok = [t for k, t in toasts if k == "ok" and "录屏已完成" in t]
    assert done_ok == [], f"无视频却报完成：{done_ok}"
    # 必须有明确的失败提示，且带出收尾错误原因
    fail = [t for k, t in toasts if k == "err" and "录屏失败" in t]
    assert fail, f"须如实报录屏失败，实际 toast: {toasts}"
    assert "未捞回" in fail[0] or "超时" in fail[0], fail[0]


def test_cancel_uses_mf_discard(monkeypatch, tmp_path):
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    api.mf_capture = fake
    api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    res = api.screen_record_cancel()
    assert res["ok"] is True
    assert any(c[0] == "cancel_all" for c in fake.calls)


def test_start_reports_error_when_mf_unavailable(monkeypatch, tmp_path):
    """[v36] MF 不可用时明确报错，不再回退到已删除的 ffmpeg 老路径。"""
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=False)
    api.mf_capture = fake
    res = api.screen_record_start(serial="SER1", save_dir=str(tmp_path))
    assert res["ok"] is False and res["reason"] == "mf_unavailable", res
    assert "录屏不可用" in res["error"]
    assert any(c[0] == "start_all" for c in fake.calls) is False


def test_mf_probe_size_keeps_landscape_and_caps_edge(monkeypatch, tmp_path):
    """回归：横屏车机 1920x1080 不能被旧逻辑 `w <= h` 强行改成 1080x1920
    （编码器声明竖屏、真实帧横屏 → 起不来或产出旋转/损坏视频）；长边还要
    封顶 1920，避免 4K 原始分辨率让 screenrecord 编码器初始化极慢、首帧超时。"""
    api = _api(monkeypatch, tmp_path)
    seen = {}

    def fake_plan_size(adb, serial, max_edge=1080):
        seen["max_edge"] = max_edge
        return "1920x1080"          # 模拟横屏车机 wm size 原始输出

    monkeypatch.setattr("backend.controllers.record.plan_size", fake_plan_size)
    # _api() 为其它测试 mock 了实例方法，这里取回类上的真实实现来验证。
    real_probe = api.__class__._mf_probe_size.__get__(api)
    assert real_probe("SER1") == (1920, 1080)
    assert seen["max_edge"] == 1920  # 录制上限比投屏 1080 宽松，保留画质


def test_mf_start_rejects_duplicate_session(monkeypatch, tmp_path):
    """MF 路径也要有重复启动守卫：录制中再点「开始」不能覆盖会话引用。

    回归：MF 分支过去没有这层守卫，第二次 start 会顶掉旧 native 会话，
    旧的再无引用、停止时不 finalize（MP4 缺 moov），overlay 原值也丢失。
    """
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    api.mf_capture = fake
    res1 = api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    assert res1["ok"] is True
    first_session = api._rec_session
    res2 = api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    assert res2["ok"] is False and res2["reason"] == "recording"
    assert api._rec_session is first_session, "重复启动覆盖了进行中的会话"
    # start_all 只该被调用一次
    assert len([c for c in fake.calls if c[0] == "start_all"]) == 1


def test_mf_start_exception_cancels_native_resources(monkeypatch, tmp_path):
    """MF 启动链路抛异常后，异常撤销必须调 mf_capture.cancel_all()。

    回归：_cancel_half_started_rec 过去只停 video/devaudio/mic/logcat，没有
    MF 分支；而 MF 会话的 self._mic 恒为 None、video.stop 对它无效，导致
    native worker / 设备 screenrecord / TEMP 裸流全部泄漏。
    """
    api = _api(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    api.mf_capture = fake
    # 让 overlay 写入在 start_all 之后抛异常，触发 start 的整体 except
    # （logcat 抓取现已提前到 start_all 之前，不能再用它当"MF 已启动"的模拟点）
    api._target_serials = lambda serial=None: ["SER1"]
    real_start = api.__class__.screen_record_start.__get__(api)

    def boom(*a, **kw):
        raise RuntimeError("模拟 overlay 启动异常")

    api._enable_overlay = boom
    res = real_start(serial="SER1", with_mic=True, with_logcat=True, save_dir=str(tmp_path))
    assert res["ok"] is False and res["reason"] == "start_error"
    assert any(c[0] == "cancel_all" for c in fake.calls), "异常撤销未清理 MF native 会话"
    assert api._rec_session == {}


# ------------------------- v37：麦克风降级 / 启动慢≠失败 / 文案据实 ---------

def _api_with_status(monkeypatch, tmp_path):
    """返回 (api, statuses)：statuses 收集所有 _push_status / _push_toast。"""
    api = _api(monkeypatch, tmp_path)
    statuses = []
    api._push_status = lambda level, text, *a, **k: statuses.append((level, text))
    api._push_toast = lambda level, text, *a, **k: statuses.append((level, text))
    return api, statuses


def test_mic_degrade_marks_session_silent_and_warns(monkeypatch, tmp_path):
    """[真机 48000Hz/4 声道] 麦克风降级时：会话记成无麦 + 大声说明没声音。

    旧行为是整场失败（"录屏未能启动"、零文件）。降级后必须做到三件事：
      ① 录制照常开始（res.ok=True）；
      ② _rec_session["with_mic"] 记实际生效值 False（否则收尾会谎报"带声视频"）；
      ③ 启动提示明确说"纯视频/不含声音"，不能沿用"未勾选麦克风"。
    """
    api, statuses = _api_with_status(monkeypatch, tmp_path)

    class DegradedFake(FakeMFCapture):
        def __init__(self):
            super().__init__(available=True)
            self.degrade_note = "麦克风声道数 4 超出系统 AAC 编码器支持范围（1/2/6 声道）"

    api.mf_capture = DegradedFake()
    res = api.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    assert res["ok"] is True, "麦克风不可用不该拖垮整场录制"
    assert api._rec_session["with_mic"] is False
    assert api._rec_session["mic_started"] is False
    texts = " | ".join(t for _lvl, t in statuses)
    assert "已降级为纯视频录制" in texts, texts
    assert "不含声音" in texts, texts
    oks = [t for lvl, t in statuses if lvl == "ok" and "同源录制" in t]
    assert oks and "已降级" in oks[-1], f"启动提示须说明降级，实际: {oks}"
    assert "未勾选麦克风" not in oks[-1], "用户明明勾了麦克风，不能说未勾选"


def test_start_pushes_rec_state_running(monkeypatch, tmp_path):
    """[启动慢≠失败] 会话登记后必须广播 rec_state running=true。

    真机日志：16:55:38 开始 → 16:55:53 前端 15s 超时报「录屏未能启动」→
    16:56:01 后端其实已经录上。前端只能靠这条事件把界面拉回「录制中」，
    否则用户点开始被守卫挡回、点停止又没有会话，只能重启程序。
    """
    api, _statuses = _api_with_status(monkeypatch, tmp_path)
    pushed = []
    api.bus.push = lambda kind, payload=None, *a, **k: pushed.append((kind, payload))
    api.mf_capture = FakeMFCapture(available=True)
    api.screen_record_start(serial="SER1", with_mic=False, save_dir=str(tmp_path))
    recs = [p for k, p in pushed if k == "rec_state"]
    assert recs and recs[-1].get("running") is True, f"未广播 rec_state: {pushed}"
    assert recs[-1].get("started"), "事件须带真实开始时刻（前端据此补计时）"


def test_teardown_reports_silent_video_when_mic_off(monkeypatch, tmp_path):
    """收尾文案据实：没开麦克风就说「视频已保存」，不能谎报「带声视频」。

    真机日志 17:00:04 启动时明知是「纯视频 MP4（未勾选麦克风）」，17:00:12 收尾
    却播「带声视频已保存」——用户去核对音轨才发现没有声音。
    """
    api, statuses = _api_with_status(monkeypatch, tmp_path)

    class RealFileFake(FakeMFCapture):
        """收尾返回**真实存在**的成片文件（path_exists 过滤会丢掉占位路径）。"""

        def start_all(self, serials, save_dir, stems, sizes, endpoint,
                      with_audio=True):
            self.save_dir = save_dir
            return super().start_all(serials, save_dir, stems, sizes,
                                     endpoint, with_audio)

        def stop_all(self):
            p = os.path.join(self.save_dir, "rec.mp4")
            with open(p, "wb") as f:
                f.write(b"\x00" * 64)
            return {s: ([p], "") for s in self.started}

    api.mf_capture = RealFileFake(available=True)
    api.screen_record_start(serial="SER1", with_mic=False, save_dir=str(tmp_path))
    api.screen_record_stop()
    saved = [t for lvl, t in statuses if lvl == "ok" and t.startswith("✓ SER1")]
    assert saved, statuses
    assert all("带声" not in t for t in saved), f"未开麦克风却谎报带声: {saved}"

    # 对照组：开了麦克风仍要说「带声视频」
    api2, statuses2 = _api_with_status(monkeypatch, tmp_path)
    api2.mf_capture = RealFileFake(available=True)
    api2.screen_record_start(serial="SER1", with_mic=True, save_dir=str(tmp_path))
    api2.screen_record_stop()
    saved2 = [t for lvl, t in statuses2 if lvl == "ok" and t.startswith("✓ SER1")]
    assert saved2 and all("带声视频" in t for t in saved2), saved2


def test_stop_waits_logcat_drain_before_packaging(monkeypatch, tmp_path):
    """停止路径必须等 logcat 抓取真正落盘后才收尾/打包（收尾竞态修复）。

    真机隐患：LogcatCapture.stop() 只置停止请求并终止 adb，真正关闭文件句柄
    与写 facts 在抓取 worker 的 finally。旧实现 stop 后直接打包：
      * Windows 上 txt 句柄未关 → _zip_paths 打不开 → 打包失败；
      * capture_facts 尚未写入 → coverage 判定读到空 facts。
    取消路径原本就等了，停止路径漏等。本测试锁定：stop_all（native 收尾）
    发生前必须完成至少一次探活，且探活最终返回 False（落盘完成）。
    """
    api, _ = _api_with_status(monkeypatch, tmp_path)
    fake = FakeMFCapture(available=True)
    fake.started = {"SER1": str(tmp_path / "tmp_SER1.mp4")}  # 让 stop_all 产出成片
    api.mf_capture = fake

    events = []

    class DrainLogcat:
        def __init__(self):
            self.probes = 0

        def stop(self, s, zip_on_stop=True):
            events.append("logcat_stop")

        def is_running(self, s):
            events.append("is_running")
            self.probes += 1
            return self.probes < 3       # 前两次仍在写，第三次落盘完成

        def capture_facts(self, s):
            return {}

    drain = DrainLogcat()
    api.logcat_capture = drain

    orig_stop_all = fake.stop_all

    def stop_all_checked():
        events.append("stop_all")
        assert drain.probes >= 3, "stop_all 前未等 logcat 落盘完成"
        return orig_stop_all()

    fake.stop_all = stop_all_checked

    import backend.controllers.record as rec_mod
    monkeypatch.setattr(rec_mod, "path_exists", lambda p: True)

    log = tmp_path / "logcat_SER1.txt"
    log.write_text("line\n", encoding="utf-8")
    api._rec_session = {
        "ts": "20261204_190000", "dir": str(tmp_path), "with_zip": False,
        "mf": True, "videos": {}, "mic_path": None, "mic_started": False,
        "devaudio": {}, "logcat_captures": {"SER1": str(log)},
        "pointer_location_prev": {}, "show_touches_prev": {},
    }
    res = api.screen_record_stop()
    assert res["ok"] is True, res
    assert events[0] == "logcat_stop", events
    assert "is_running" in events and "stop_all" in events, events


def test_stop_logcat_captures_respects_timeout(monkeypatch, tmp_path):
    """探活一直为真时按超时上限返回，不永久卡住「停止」。"""
    import time
    api = _api(monkeypatch, tmp_path)

    class Stuck:
        def stop(self, s, zip_on_stop=True):
            pass

        def is_running(self, s):
            return True

    api.logcat_capture = Stuck()
    t0 = time.monotonic()
    done = api._stop_logcat_captures({"logcat_captures": {"SER1": "x"}},
                                     timeout_s=0.2)
    assert done is False, "超时后应返回 False 而不是假装完成"
    assert time.monotonic() - t0 < 1.5, "超时后应退出，不能死循环"


def test_stop_multi_device_toast_says_per_device_not_unmerged(monkeypatch, tmp_path):
    """[注释与逻辑一致性] 多设备录制完成提示按实际设备数说话。

    v36 起全走 MF 单文件：每台设备 1 个 MP4，多设备时 mp4_n>1 是正常现象。
    旧实现有两处注释/逻辑不符：
      * 读 sess["merged_segs"] 播报「N 段合并为 1 个」——该字段全仓无写入点，
        分支永远走不到（分段合并是 ffmpeg 老路径产物）；
      * mp4_n>1 写成「N 段视频，未能合并」——给多设备录制扣「合并失败」的帽子。
    修复后必须说「N 台设备各 1 个视频」，且绝不出现「未能合并/段已合并」。
    """
    api = _api(monkeypatch, tmp_path)
    toasts = []
    api._push_toast = lambda kind, text: toasts.append((kind, text))
    api._push_status = lambda *a, **k: None
    api._push_logcat_notes = lambda *a, **k: None

    import backend.controllers.record as rec_mod
    monkeypatch.setattr(rec_mod, "path_exists", lambda p: True)

    class TwoDeviceMF:
        available = True
        build_id = "mf-test"

        def start_all(self, *a, **kw):
            return True, "", {"SER1": "/tmp/a.mp4", "SER2": "/tmp/b.mp4"}

        def stop_all(self):
            # 两台设备各产出 1 个成片，无分段、无合并
            return {"SER1": (["/tmp/a_final.mp4"], ""),
                    "SER2": (["/tmp/b_final.mp4"], "")}

        def cancel_all(self):
            pass

    api.mf_capture = TwoDeviceMF()
    api._rec_session = {
        "ts": "20261204_200000", "dir": str(tmp_path), "with_zip": False,
        "mf": True, "videos": {}, "mic_path": None, "mic_started": False,
        "devaudio": {}, "logcat_captures": {}, "merged_segs": {"SER1": 3, "SER2": 3},
        "pointer_location_prev": {}, "show_touches_prev": {},
    }
    res = api.screen_record_stop()
    assert res["ok"] is True, res
    done = [t for k, t in toasts if k == "ok" and "录屏已完成" in t]
    assert done, f"应有完成提示，实际: {toasts}"
    assert "2 台设备各 1 个视频" in done[0], done[0]
    assert "未能合并" not in done[0] and "段已合并" not in done[0], done[0]


# ---------------------------------------------------------------------------
# 车机「录制期间重启」：视频流必须等设备回来，不能把续流额度烧在掉线上
# ---------------------------------------------------------------------------
class _EofStream:
    """读到 EOF 的假管道（进程退出后的样子）。可以先吐一段数据再 EOF。"""

    def __init__(self, data=b""):
        self._data = data
        self.closed = False

    def read1(self, _n):
        data, self._data = self._data, b""
        return data

    def close(self):
        self.closed = True


class _EofProc:
    """已经退出的假 adb 进程：poll() 立刻返回退出码、stdout 立即 EOF。"""

    def __init__(self, data=b""):
        self.stdout = _EofStream(data)
        self.stderr = _EofStream()

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0

    def terminate(self):
        pass


class _DummyNative:
    """只记「有没有往 native 写东西」的假 native（不碰真实 DLL）。"""

    available = True

    def __init__(self):
        self.video = []

    def session_write_video(self, _handle, data):
        self.video.append(data)
        return False


def _mk_mf_session(mcs, native=None):
    """造一个不碰真实 adb / native 的会话：只跑 _read_loop 的续流决策。"""
    sess = mcs.MFCaptureSession(native if native is not None else _DummyNative(),
                                "CAR1", ".", "stem", 1080, 1920,
                                mic_fmt=None, adb="adb", size=None)
    sess._handle = 1
    sess._proc = _EofProc()
    return sess


def test_read_loop_waits_out_car_reboot_without_burning_restarts(monkeypatch):
    """车机重启：等待窗口内**不占**续流次数，设备回来后自动接着录。

    回归：旧实现读到 EOF 立刻 `_spawn_proc()`，重启的二三十秒里每次拉起的
    adb 都立刻 EOF，MF_RESTART_MAX(20) 在一两秒内被烧光 → 判死 → controller
    自动收尾，整场录制结束。用户反馈的「录制期间重启车机，录制就失效」即此。
    """
    import importlib
    mcs = importlib.import_module("backend.mf_capture_service")
    monkeypatch.setattr(mcs, "MF_REBOOT_POLL_S", 0.01)
    monkeypatch.setattr(mcs, "MF_REBOOT_WAIT_S", 1.0)
    monkeypatch.setattr(mcs, "MF_RESTART_BACKOFF_S", 0.0)
    probes = {"n": 0}

    def fake_present(adb, serial, timeout=5):
        probes["n"] += 1
        return probes["n"] > 3          # 前 3 次「设备不在」，之后恢复

    monkeypatch.setattr(mcs, "device_present", fake_present)

    sess = _mk_mf_session(mcs)
    spawned = []

    def fake_spawn():
        proc = _EofProc()
        sess._proc = proc
        spawned.append(proc)
        if len(spawned) >= 2:           # 恢复后已重新拉起，测试收工
            sess._stop.set()
        return proc

    monkeypatch.setattr(sess, "_spawn_proc", fake_spawn)
    sess._read_loop()

    assert probes["n"] >= 4, "掉线期间应持续探测设备是否回来"
    assert sess.error == "", sess.error
    assert sess._stats["reconnects"] == 1, sess._stats
    assert sess._stats["gap_s"] > 0, sess._stats
    assert sess._stats.get("restarts", 0) <= 1, \
        "等设备重启不能消耗续流额度：%r" % (sess._stats,)


def test_read_loop_reports_when_reboot_window_expires(monkeypatch):
    """重连窗口耗尽：明确失败并说清「已录内容保留」，不能静默停住。"""
    import importlib
    mcs = importlib.import_module("backend.mf_capture_service")
    monkeypatch.setattr(mcs, "MF_REBOOT_POLL_S", 0.01)
    monkeypatch.setattr(mcs, "MF_REBOOT_WAIT_S", 0.05)
    monkeypatch.setattr(mcs, "device_present", lambda *a, **k: False)

    sess = _mk_mf_session(mcs)
    sess._read_loop()

    assert "重连窗口内未恢复" in sess.error, sess.error
    assert "已录内容保留" in sess.error, sess.error
    assert sess.failed, "窗口耗尽必须进入『自动收尾』通道，不能让界面停在录制中"


def test_read_loop_quick_fail_uses_its_own_budget(monkeypatch):
    """设备在线却一帧都拉不到：按「未就绪」单独计次退避，不烧正常续流额度。"""
    import importlib
    mcs = importlib.import_module("backend.mf_capture_service")
    monkeypatch.setattr(mcs, "device_present", lambda *a, **k: True)
    monkeypatch.setattr(mcs, "MF_RESTART_BACKOFF_S", 0.0)
    monkeypatch.setattr(mcs, "MF_QUICK_FAIL_MAX", 2)

    sess = _mk_mf_session(mcs)
    spawned = []

    def fake_spawn():
        proc = _EofProc()
        sess._proc = proc
        spawned.append(proc)
        return proc

    monkeypatch.setattr(sess, "_spawn_proc", fake_spawn)
    sess._read_loop()

    assert "没有产出任何画面" in sess.error, sess.error
    assert len(spawned) <= 3, "连续空转要尽快收手：%d 次" % len(spawned)
    assert sess._stats.get("restarts", 0) == 0, sess._stats


def test_read_loop_does_not_count_healthy_segments_as_restarts(monkeypatch):
    """每段都录到过画面就不烧续流额度：重日志把链路打得断续时别把录制判死。

    回归：旧实现每次 EOF 都 restarts += 1。车机日志量大的场景一分钟能断好几次，
    20 次额度二十来分钟就烧光 → 整场录制结束，正是用户反馈的「因为日志的原因，
    经常性录制失效」。
    """
    import importlib
    mcs = importlib.import_module("backend.mf_capture_service")
    monkeypatch.setattr(mcs, "device_present", lambda *a, **k: True)
    monkeypatch.setattr(mcs, "MF_HEALTHY_SEG_S", 0.0)   # 视每段为「健康段落」
    monkeypatch.setattr(mcs, "MF_RESTART_MAX", 0)       # 只要记账就必然判死

    sess = _mk_mf_session(mcs)
    spawned = []

    def fake_spawn():
        proc = _EofProc(b"\x00\x00\x01\x65" + b"\xaa" * 16)   # 每段都吐一帧
        sess._proc = proc
        spawned.append(proc)
        if len(spawned) >= 3:
            sess._stop.set()
        return proc

    monkeypatch.setattr(sess, "_spawn_proc", fake_spawn)
    sess._read_loop()

    assert len(spawned) >= 3 and sess.error == "", sess.error
    assert sess._stats.get("restarts", 0) == 0, \
        "健康段落不该消耗续流额度：%r" % (sess._stats,)
    assert sess.native.video, "录到的画面应写进同一个 native 会话"


def test_teardown_reports_reboot_gap_per_device(monkeypatch, tmp_path):
    """录制期间掉线 / 重启过：收尾要如实说「画面缺失多久」，别让用户以为录废了。"""
    api = _api(monkeypatch, tmp_path)
    toasts = []
    api._push_toast = lambda kind, text: toasts.append((kind, text))
    api._push_status = lambda *a, **k: None
    api._push_logcat_notes = lambda *a, **k: None

    class RebootedMF(FakeMFCapture):
        def stats(self):
            return {"SER1": {"reconnects": 2, "gap_s": 95.4}}

    api.mf_capture = RebootedMF()
    api._rec_session = {
        "ts": "20261216_150823", "dir": str(tmp_path), "with_zip": False,
        "mf": True, "videos": {"SER1": "v1.mp4"}, "mic_path": None,
        "mic_started": False, "devaudio": {}, "logcat_captures": {},
        "pointer_location_prev": {}, "show_touches_prev": {},
    }
    api.screen_record_stop()

    gap = [t for k, t in toasts if k == "warn" and "录制期间设备掉线" in t]
    assert gap, toasts
    assert "2 次" in gap[0] and "1 分 35 秒" in gap[0], gap[0]
