# -*- coding: utf-8 -*-
"""backend.mirror_service —— 没装 scrcpy 时的备用投屏单测。

与 scrcpy 测试同一套思路：**不要求本机真装播放器、也不连真机**。
  * 探测（find_player / probe_player）用临时目录造假执行文件，验证查找顺序；
  * 进程链路（PipeMirror / SnapMirror）用 Popen 替身拦截，只验证语义：
    命令参数对不对、首帧判定、无数据时报错、180s 续流、收尾清理；
  * 帧服务（FrameServer）是真的起在本机回环端口上跑一次 HTTP 请求 —— 它
    是纯标准库、无外部依赖，值得真验一次「前端 <img> 真能拉到 PNG」。
"""
import os
import time
import urllib.request

import pytest

import backend.mirror_service as svc


def _fake_exe(dir_path, kind="ffplay"):
    """在目录里造一个「假播放器」可执行文件（名字必须能被探测认出来）。"""
    name = kind + (".exe" if os.name == "nt" else "")
    p = dir_path / name
    p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    return str(p)


# ---------------------------------------------------------------- 探测


def test_find_prefers_configured_dir(tmp_path):
    """配置项填目录时，在目录里找到哪个就用哪个。"""
    exe = _fake_exe(tmp_path, "mpv")
    _kind, found, note = svc.find_player(str(tmp_path))
    assert found == exe
    assert "配置" in note


def test_find_accepts_exe_full_path_and_guesses_kind(tmp_path):
    """填 exe 全路径时，要从文件名认出播放器类型 —— 不同播放器参数完全不同，
    认错了就是「窗口起来了但没画面」。"""
    exe = _fake_exe(tmp_path, "mpv")
    kind, found, _ = svc.find_player(exe)
    assert found == exe and kind == "mpv"


def test_find_invalid_config_falls_back_and_explains(monkeypatch, tmp_path):
    """配置了个不存在的路径：继续自动探测，但必须说明「配置无效」——
    否则用户以为填了却没生效。"""
    monkeypatch.setattr(svc, "_player_extra_dirs", lambda: [])
    monkeypatch.setattr(svc.shutil, "which", lambda name: None)
    kind, found, note = svc.find_player(str(tmp_path / "nope"))
    assert found is None and kind == ""
    assert "配置的播放器路径无效" in note
    assert "winget" in note and "brew" in note      # 三平台都给可执行的建议


def test_find_order_prefers_ffplay(monkeypatch, tmp_path):
    """PATH 里同时有 mpv 与 ffplay 时应选 ffplay（延迟表现最好）。"""
    mpv = _fake_exe(tmp_path, "mpv")
    ff = str(tmp_path / "ffplay-only")
    monkeypatch.setattr(svc, "_player_extra_dirs", lambda: [])
    monkeypatch.setattr(svc.shutil, "which",
                        lambda name: mpv if name == "mpv" else
                        (ff if name == "ffplay" else None))
    kind, found, _ = svc.find_player("")
    assert kind == "ffplay" and found == ff


def test_find_scans_extra_dirs(monkeypatch, tmp_path):
    d = tmp_path / "ffmpeg-bin"
    d.mkdir()
    exe = _fake_exe(d, "ffplay")
    monkeypatch.setattr(svc.shutil, "which", lambda name: None)
    monkeypatch.setattr(svc, "_player_extra_dirs", lambda: [str(d)])
    kind, found, note = svc.find_player("")
    assert found == exe and kind == "ffplay"
    assert "常见安装目录" in note


def test_probe_player_returns_kind_and_path(tmp_path):
    exe = _fake_exe(tmp_path, "mpv")
    info = svc.probe_player(exe)
    assert info["ok"] is True and info["kind"] == "mpv" and info["path"] == exe


def test_probe_player_missing_is_not_exception(monkeypatch):
    monkeypatch.setattr(svc, "find_player", lambda pref: ("", "", "未找到播放器"))
    info = svc.probe_player("")
    assert info["ok"] is False and info["note"] == "未找到播放器"


def test_player_args_use_stdin():
    """四种播放器都必须以 `-` 结尾（从 stdin 读裸流），否则管道投屏无从谈起。"""
    for kind in svc.PLAYER_ORDER:
        args = svc._player_args(kind)
        assert args and args[-1] == "-", kind


def test_player_args_tolerates_non_int_fps():
    """fps 可能被测试 / 调用方传成 float 或数字字符串（上一提交刚修过同类：
    常量被 mock 成 float 后 `:d` 抛 ValueError）。mpv 分支的 f"--fps={fps:d}"
    对 float/str 都会 ValueError，直接让备用投屏起不来；ffplay 分支用 str(fps)
    则把 60.0 原样传成「-framerate 60.0」。四种播放器都应在入口把 fps 归一成
    规范整数：既不崩，也不把小数写进命令行。
    """
    for kind in svc.PLAYER_ORDER:
        for fps in (60, 60.0, "60"):
            args = svc._player_args(kind, fps)
            assert args and args[-1] == "-", (kind, fps)
            assert "60.0" not in " ".join(args), (kind, fps, args)


# ---------------------------------------------------------------- 分辨率


def test_plan_size_scales_long_edge(monkeypatch):
    """2340 长边缩到 1080，且宽高取偶数（H.264 编码器对奇数宽高支持不一）。"""
    monkeypatch.setattr(svc, "device_size", lambda adb, serial: (1080, 2340))
    got = svc.plan_size("adb", "S")
    w, h = (int(x) for x in got.split("x"))
    assert max(w, h) == 1080
    assert w % 2 == 0 and h % 2 == 0


def test_plan_size_keeps_already_small_device(monkeypatch):
    """长边本来就没超标的设备原样返回，不做无谓缩放（缩放只会更糊）。"""
    monkeypatch.setattr(svc, "device_size", lambda adb, serial: (720, 1080))
    assert svc.plan_size("adb", "S") == "720x1080"


def test_plan_size_unknown_returns_empty(monkeypatch):
    """读不到分辨率就别传 --size：让 screenrecord 用设备默认值最稳。"""
    monkeypatch.setattr(svc, "device_size", lambda adb, serial: (0, 0))
    assert svc.plan_size("adb", "S") == ""


# ---------------------------------------------------------------- 命令构造


def test_adb_cmd_has_h264_and_stdin():
    m = svc.PipeMirror("adb", "S1", "ffplay", "/bin/ffplay")
    cmd = m._adb_cmd()
    assert "exec-out" in cmd and "screenrecord" in cmd
    assert "--output-format=h264" in cmd
    assert cmd[-1] == "-"


def test_adb_cmd_bit_rate_is_bps_not_mbps():
    """--bit-rate 的单位是 bps：把 8（Mbps）直接传过去等于 8bps，画面必糊。"""
    m = svc.PipeMirror("adb", "S1", "ffplay", "/bin/ffplay", bitrate_mbps=8)
    i = m._adb_cmd().index("--bit-rate")
    assert m._adb_cmd()[i + 1] == "8000000"


def test_adb_cmd_omits_size_when_unset():
    m = svc.PipeMirror("adb", "S1", "ffplay", "/bin/ffplay", size="")
    assert "--size" not in m._adb_cmd()


def test_adb_cmd_rejects_injected_size():
    """mirror_size 来自配置/前端，绝不能带 `;` 等把设备端 shell 切开。"""
    m = svc.PipeMirror("adb", "S1", "ffplay", "/bin/ffplay",
                       size="720x1280;reboot")
    cmd = m._adb_cmd()
    assert "--size" not in cmd, cmd
    assert not any("reboot" in str(a) or ";" in str(a) for a in cmd)
    ok = svc.PipeMirror("adb", "S1", "ffplay", "/bin/ffplay", size="720x1280")
    i = ok._adb_cmd().index("--size")
    assert ok._adb_cmd()[i + 1] == "720x1280"


# ---------------------------------------------------------------- 进程替身


class _FakeStream:
    """stdout / stderr 替身：read1 按序吐块，吐完返回 b''（= EOF）。"""

    def __init__(self, chunks=()):
        self._chunks = list(chunks)

    def read1(self, n=-1):
        return self._chunks.pop(0) if self._chunks else b""

    def read(self, n=-1):
        return b"".join(self._chunks) if self._chunks else b""

    def close(self):
        pass


class _FakeStdin:
    def __init__(self):
        self.written = 0

    def write(self, b):
        self.written += len(b)

    def flush(self):
        pass


class _FakeProc:
    def __init__(self, out=(), err=b""):
        self.stdout = _FakeStream(out)
        self.stderr = _FakeStream([err] if err else [])
        self.stdin = _FakeStdin()
        self.returncode = 0
        self.killed = False
        self.terminated = False
        self.waited = False

    def poll(self):
        return None

    def wait(self, timeout=None):
        self.waited = True
        return 0

    def communicate(self, timeout=None):
        """低帧率预览走的是 communicate()（一次性取回整帧 PNG）。"""
        return self.stdout.read(), b""

    def kill(self):
        self.killed = True

    def terminate(self):
        self.terminated = True


class _PopenFactory:
    """按命令区分「播放器」与「adb screenrecord」，各自记账。"""

    def __init__(self, adb_rounds):
        self.adb_rounds = list(adb_rounds)      # 每轮 screenrecord 的输出块
        self.adb_procs = []
        self.players = []
        self.adb_cmds = []

    def __call__(self, cmd, **kw):
        if "screenrecord" in cmd:
            self.adb_cmds.append(list(cmd))
            chunks = self.adb_rounds.pop(0) if self.adb_rounds else []
            p = _FakeProc(out=chunks)
            self.adb_procs.append(p)
            return p
        self.players.append(_FakeProc())
        return self.players[-1]


def _pipe(monkeypatch, factory, kill_hook=None, **kw):
    monkeypatch.setattr(svc, "FIRST_DATA_TIMEOUT", 0.4)
    monkeypatch.setattr(svc.subprocess, "Popen", factory)
    monkeypatch.setattr(svc, "kill_device_process",
                        kill_hook or (lambda *a, **k: None))
    m = svc.PipeMirror("adb", "S1", "ffplay", "/bin/ffplay", **kw)
    return m


def test_pipe_start_ok_and_forwards_bytes(monkeypatch):
    """首帧到达即视为可用，且字节真的写进了播放器 stdin。"""
    factory = _PopenFactory([[b"\x00\x00\x00\x01-frame"]])
    m = _pipe(monkeypatch, factory)
    ok, err = m.start()
    assert ok is True and err == "", err
    assert factory.players[0].stdin.written == len(b"\x00\x00\x00\x01-frame")
    m.stop()


def test_pipe_start_fails_when_no_data(monkeypatch):
    """设备端 screenrecord 秒退（ROM 删了该命令）：必须报出原因并收掉播放器，
    否则用户只看到一个没画面的窗口。"""
    factory = _PopenFactory([[b""]])
    m = _pipe(monkeypatch, factory)
    ok, err = m.start()
    assert ok is False
    assert "screenrecord" in err
    assert factory.players[0].terminated is True      # 播放器不该留着


def test_pipe_restarts_after_screenrecord_limit(monkeypatch):
    """180s 上限：一轮正常结束（有数据）后要自动重开，不能投 3 分钟就黑屏。"""
    factory = _PopenFactory([[b"chunk-a"], [b"chunk-b"], []])
    m = _pipe(monkeypatch, factory)
    ok, _ = m.start()
    assert ok is True
    m._thread.join(timeout=5)
    assert len(factory.adb_procs) >= 2, "应在 screenrecord 退出后重开续流"
    assert m.restarts >= 1
    m.stop()


def test_pipe_stop_kills_and_clears_device(monkeypatch):
    """停止时既要杀本地 adb，也要清设备端 screenrecord —— 后者会一直占着
    编码器，残留着下次连录屏都起不来。

    清理必须带**命令行特征**（--output-format）：设备端此刻可能还有一条同名
    的 screenrecord 正在为用户录屏，按进程名杀会把它一起杀掉。
    """
    calls = {}

    def hook(adb, serial, name, **kw):
        calls["name"] = name
        calls.update(kw)

    factory = _PopenFactory([[b"x"]])
    m = _pipe(monkeypatch, factory, kill_hook=hook, rec_guard=lambda: False)
    assert m.start()[0] is True
    m.stop()
    # 用「最后一轮」判断：180s 续流可能已经换了新的 adb 进程
    assert any(p.killed for p in factory.adb_procs)
    assert calls.get("name") == "screenrecord"
    assert calls.get("match") == svc.MIRROR_MATCH, calls
    assert not calls.get("match", "").startswith("-"), (
        "pkill -f 会把带前导横线的特征当成选项，清理会静默失效：%r" % (calls,))
    assert calls.get("fallback_name_kill") is True, (
        "没有录屏在跑时才允许按名字兜底：%r" % (calls,))


def test_pipe_alive_reflects_stop(monkeypatch):
    factory = _PopenFactory([[b"x"]])
    m = _pipe(monkeypatch, factory)
    m.start()
    assert m.alive() is True
    m.stop()
    assert m.alive() is False


# ---------------------------------------------------------------- 帧服务


def test_frame_server_serves_latest_png():
    """前端 <img> 真的能从回环地址拉到最新一帧（Content-Type 必须是 image/png）。"""
    srv = svc.FrameServer()
    port = srv.start()
    assert port > 0
    try:
        srv.set_frame("S1:5555", b"\x89PNG\r\n\x1a\nfirst")
        url = srv.frame_url("S1:5555")
        assert url.startswith("http://127.0.0.1:%d/frame?serial=" % port)
        with urllib.request.urlopen(url, timeout=5) as r:
            assert r.status == 200
            assert r.headers.get("Content-Type") == "image/png"
            assert r.read().startswith(b"\x89PNG")
        srv.set_frame("S1:5555", b"\x89PNG\r\n\x1a\nsecond")
        with urllib.request.urlopen(url, timeout=5) as r:
            assert r.read().endswith(b"second")     # 只给最新一帧
        # 没帧的设备应 404，而不是返回别人的画面
        try:
            urllib.request.urlopen(srv.frame_url("NOPE"), timeout=5)
            assert False, "无帧时应 404"
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        srv.stop()


def test_frame_server_url_encodes_serial():
    """无线序列号含冒号，不做编码会让 URL 变成非法、前端拉不到帧。"""
    srv = svc.FrameServer()
    srv.start()
    try:
        assert "%3A" in srv.frame_url("192.168.1.5:5555")
    finally:
        srv.stop()


# ---------------------------------------------------------------- 低帧率预览


def _snap(monkeypatch, chunks, server=None, fps=2):
    monkeypatch.setattr(svc.subprocess, "Popen",
                        lambda cmd, **kw: _FakeProc(out=chunks))
    return svc.SnapMirror("adb", "S1", server or svc.FrameServer(), fps)


def test_snap_start_ok_publishes_frame(monkeypatch):
    """抓到第一帧才会起后台循环：否则「启动了」却没有画面，比直接报错更迷惑。"""
    srv = svc.FrameServer()
    # 桩必须给**完整** PNG 签名：_grab 现在会按图片签名校验字节（rc=0 也可能
    # 只是一句提示文本，那种情况不能当帧塞给前端）。
    m = _snap(monkeypatch, [b"\x89PNG\r\n\x1a\nframebytes"], srv)
    ok, err = m.start()
    assert ok is True and not err
    assert srv.get_frame("S1") == b"\x89PNG\r\n\x1a\nframebytes"
    m.stop()


def test_snap_start_fails_without_data(monkeypatch):
    m = _snap(monkeypatch, [b""])
    ok, err = m.start()
    assert ok is False
    assert err


def test_snap_recovered_frame_clears_stale_error(monkeypatch):
    """抓帧恢复后必须清掉旧错误，且主动停止时不再回调 on_status。

    回归：一次瞬时抓帧失败（adb 超时 / 设备忙）会被记进 self.error 且再也
    不会被清；用户随后点「停止投屏」，_loop 收尾时把这个**早已恢复**的旧
    原因回抛给 controller —— 界面刚提示「已停止投屏」，紧跟一条红色
    「投屏已中断」，用户以为是自己把投屏搞断了。
    """
    srv = svc.FrameServer()
    calls = []
    m = svc.SnapMirror("adb", "S1", srv, 2,
                       on_status=lambda s, e: calls.append((s, e)))
    good = b"\x89PNG\r\n\x1a\nframe"
    seq = [(None, "adb 超时"), (good, None)]

    def fake_grab():
        if seq:
            return seq.pop(0)
        m._stop.set()          # 已恢复出帧，由测试模拟用户点「停止」
        return (good, None)

    monkeypatch.setattr(m, "_grab", fake_grab)
    m._loop()
    assert m.frames == 2
    assert m.error == "", "成功抓到帧后必须清掉上一瞬的失败原因"
    assert calls == [], "主动停止不该报「投屏已中断」：%r" % (calls,)


def test_snap_interval_clamps_fps():
    """帧率必须夹在 1~10：给 100 等于每 10ms 抓一次截图，只会白烧 CPU 与
    adb 带宽；给 0 / 空则回退默认 2fps（不能让它变成除零或疯狂抓帧）。"""
    srv = svc.FrameServer()
    assert svc.SnapMirror("adb", "S1", srv, 100).interval == pytest.approx(0.1)
    assert svc.SnapMirror("adb", "S1", srv, 4).interval == pytest.approx(0.25)
    assert svc.SnapMirror("adb", "S1", srv, 0).interval == pytest.approx(0.5)


def test_snap_gives_up_after_consecutive_grab_failures(monkeypatch):
    """设备拔线后低帧率预览必须收手并说明，而不是空转 + 留一张冻图。

    旧行为：`_loop` 抓不到帧只记下第一句错误就继续循环 —— 每 interval 起一个
    必然失败的 adb 进程（2fps 下每秒两个），帧服务里一直是最后一帧。界面看起来
    「画面没变」，点「投屏」又被判「已在投屏」跳过，用户只能重启程序。
    """
    calls = {"n": 0}
    good = b"\x89PNG\r\n\x1a\nframe"

    def fake_popen(cmd, **kw):
        calls["n"] += 1
        # 首帧必须成功（否则 start() 直接失败，走不到后台循环）
        return _FakeProc(out=[good] if calls["n"] == 1 else [b""])

    # 计数必须只算「本实例自己的抓帧」，不能拿全局 Popen 的调用次数充数：
    # monkeypatch 改的是 **subprocess 模块** 的 Popen（进程内全局），全量跑时
    # 其它测试遗留的后台线程（logcat 抓取 / 自动刷新 / 录屏收尾）在这个窗口里
    # 起的 adb 进程同样会被计进去，断言就变成看运气（CI 上出现过 8 > 7）。
    class _CountingSnap(svc.SnapMirror):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.grabs = 0

        def _grab(self):
            self.grabs += 1
            return super()._grab()

    monkeypatch.setattr(svc.subprocess, "Popen", fake_popen)
    srv = svc.FrameServer()
    statuses = []
    m = _CountingSnap("adb", "S1", srv, 10,
                      on_status=lambda s, e: statuses.append((s, e)))
    try:
        ok, err = m.start()
        assert ok is True and not err

        t0 = time.time()
        while time.time() - t0 < 5 and m.alive():
            time.sleep(0.02)

        assert m.alive() is False, "连续抓帧失败后必须停掉后台循环"
        assert statuses, "必须回调一次，否则界面上什么都没变"
        assert "抓不到画面" in statuses[0][1], statuses
        assert "设备未返回图像" in statuses[0][1], (
            "得带上 adb 原话，不然用户不知道是拔线还是没授权：%r" % (statuses,))
        assert m.grabs == 1 + svc.SNAP_MAX_FAILS, (
            "放弃之后不该再抓帧：首帧 1 次 + 连续失败 %d 次就该收手（实际 %d 次）"
            % (svc.SNAP_MAX_FAILS, m.grabs))
        assert srv.get_frame("S1") is None, (
            "断链后必须清掉最后一帧，否则前端 <img> 一直显示冻结旧画面")
    finally:
        m.stop()
        srv.stop()


def test_snap_stop_drops_frame():
    srv = svc.FrameServer()
    m = svc.SnapMirror("adb", "S1", srv, 2)
    srv.set_frame("S1", b"x")
    m.stop()
    assert srv.get_frame("S1") is None


# ---------------------------------------------------------------- 播放器消失


class _DeadPlayerFactory(_PopenFactory):
    """播放器一拉起来就已经「没了」（模拟用户把窗口关掉 / 播放器自己崩了）。"""

    def __call__(self, cmd, **kw):
        p = super().__call__(cmd, **kw)
        if "screenrecord" not in cmd:
            p.poll = lambda: 1
        return p


def test_pipe_stops_when_player_window_closed(monkeypatch):
    """播放器窗口被关掉后必须收手，不能继续重开 screenrecord。

    回归：转发循环只在「adb 退出」时判断要不要续流，从不看播放器。用户关掉
    ffplay 之后，每轮都是「读到一块 → 写 stdin 失败 → 重开 screenrecord」，
    能一路刷到 MAX_RESTARTS（500）次：设备端编码器被反复抢占、adb 进程成串
    泄漏，而状态栏只报一句「转发中断」，没人能看出是「窗口关了」。
    """
    factory = _DeadPlayerFactory([[b"frame-1"], [b"frame-2"], [b"frame-3"]])
    m = _pipe(monkeypatch, factory)
    m._player_err = "Failed to initialize video output"
    ok, _ = m.start()
    assert ok is True, "首帧确实写进去了（写失败才算失败）"
    m._thread.join(timeout=5)
    assert "播放器窗口已关闭" in m.error
    assert len(factory.adb_procs) == 1, "窗口已关就不该再重开 screenrecord"


def test_pipe_first_data_requires_successful_write(monkeypatch):
    """「出画面」的判定必须发生在写进播放器之后。

    旧顺序是「先置 first_data 再 write」：写失败时 start() 依然返回成功，
    用户拿到的是一个黑窗口 + 一句 6 秒后的超时错误。
    """
    class _BrokenStdin(_FakeStdin):
        def write(self, b):
            raise BrokenPipeError("player gone")

    factory = _PopenFactory([[b"frame"]])
    m = _pipe(monkeypatch, factory)
    orig_popen = factory.__call__

    def _popen(cmd, **kw):
        p = orig_popen(cmd, **kw)
        if "screenrecord" not in cmd:
            p.stdin = _BrokenStdin()
        return p

    monkeypatch.setattr(svc.subprocess, "Popen", _popen)
    ok, err = m.start()
    assert ok is False
    assert err, "写失败必须报错，而不是当作已出画面"
    m.stop()


def test_device_size_prefers_physical_over_override(monkeypatch):
    """`wm size` 同时给出 Override 与 Physical 时必须取 Physical。

    回归：判断条件写成 `if "Physical size" in line or "size" in line.lower():`
    —— 后半个条件让前半个失效，谁先出现就用谁。用户设过 `wm size 1000x1000`
    的机器上会拿临时分辨率去算缩放，投屏结束后 SetClipboard 式的「临时值」
    就被固化进了命令参数。
    """
    class _R:
        stdout = "Override size: 1000x1000\nPhysical size: 1080x2400"
        returncode = 0

    monkeypatch.setattr(svc.subprocess, "run", lambda *a, **k: _R())
    assert svc.device_size("adb", "S") == (1080, 2400)


def test_device_size_falls_back_to_lone_size_line(monkeypatch):
    """个别 ROM 只打一行 `Override size`：没有 Physical 时仍要能读出分辨率。"""
    class _R:
        stdout = "Override size: 720x1280\n"
        returncode = 0

    monkeypatch.setattr(svc.subprocess, "run", lambda *a, **k: _R())
    assert svc.device_size("adb", "S") == (720, 1280)

def test_pipe_failed_start_does_not_announce_interrupt(monkeypatch):
    """启动失败**不要**回调 on_status —— 那一档由 start() 的返回值负责。

    回归：启动失败路径也会走到 _emit()，controller 收到后推一条「投屏已中断」；
    紧接着它按降级链拉起低帧率预览并提示「已开启投屏」。用户于是先看到红字
    中断、再看到绿字开启，同一台设备在两条消息里既中断又开启，像是程序在乱报。
    """
    calls = []
    factory = _PopenFactory([[b""]])          # 设备端 screenrecord 秒退、零字节
    m = _pipe(monkeypatch, factory,
              on_status=lambda s, e: calls.append((s, e)))
    ok, err = m.start()
    assert ok is False and err
    assert calls == [], "没投起来的链路不该报告「已中断」"


def test_pipe_announces_after_started_then_player_closed(monkeypatch):
    """上面那条守卫不能把真正的中断也一起静音：投起来之后再断，必须照常回调。"""
    calls = []
    factory = _DeadPlayerFactory([[b"frame-1"]])
    m = _pipe(monkeypatch, factory,
              on_status=lambda s, e: calls.append((s, e)))
    ok, _ = m.start()
    assert ok is True
    m._thread.join(timeout=5)
    assert calls, "投屏中断必须通知界面"
    assert "播放器窗口已关闭" in calls[0][1]


def test_pipe_stop_does_not_announce_interrupt(monkeypatch):
    """用户主动停止时，收尾阶段管道关闭引发的异常不能被报成「投屏已中断」。

    回归：stop() 先 set _stop 再杀 adb / 关播放器管道。转发线程若恰好阻塞在
    写播放器 stdin 上，写操作会抛异常并记进 self.error；随后 _emit 照常回调，
    界面刚提示「已停止投屏」，紧跟一条红色「投屏已中断」，用户以为自己把
    投屏弄断了。
    """
    calls = []
    factory = _PopenFactory([[b"frame-1", b"frame-2"]])
    m = _pipe(monkeypatch, factory,
              on_status=lambda s, e: calls.append((s, e)))

    class _RacingStdin(_FakeStdin):
        """第二次写入时模拟「用户已点停止、播放器 stdin 被关」。"""
        n = 0

        def write(self, b):
            type(self).n += 1
            if type(self).n >= 2:
                m._stop.set()
                raise ValueError("write to closed file")
            return super().write(b)

    orig = factory.__call__

    def _popen(cmd, **kw):
        p = orig(cmd, **kw)
        if "screenrecord" not in cmd:
            p.stdin = _RacingStdin()
        return p

    monkeypatch.setattr(svc.subprocess, "Popen", _popen)
    ok, _ = m.start()
    assert ok is True
    m._thread.join(timeout=5)
    assert calls == [], "主动停止不该报「投屏已中断」：%r" % (calls,)


def test_pipe_reports_reason_when_restarts_exhausted(monkeypatch):
    """重连到上限后要留下原因，不能静默停下（画面停住、状态栏一个字都没有）。"""
    chunks = [[b"chunk"]] * (svc.MAX_RESTARTS + 2)   # 每一轮都有一块数据、随即退出
    factory = _PopenFactory(chunks)
    m = _pipe(monkeypatch, factory)
    monkeypatch.setattr(svc, "MAX_RESTARTS", 2)      # 缩短到 2 轮，别真跑 500 次
    ok, _ = m.start()
    assert ok is True
    m._thread.join(timeout=10)
    assert "重连" in m.error and "screenrecord" in m.error


# ------------------------------------------------- 低帧率预览：失败要说清原因


class _GrabProc:
    """`screencap -p` 的替身：可指定 rc / 输出 / stderr。"""

    def __init__(self, data, err=b"", rc=0):
        self._data, self._err, self.returncode = data, err, rc

    def communicate(self, timeout=None):
        return self._data, self._err

    def kill(self):
        pass


def _grab_with(monkeypatch, data, err=b"", rc=0):
    monkeypatch.setattr(svc.subprocess, "Popen",
                        lambda *a, **k: _GrabProc(data, err, rc))
    m = svc.SnapMirror("adb", "S1", svc.FrameServer(), 2)
    return m._grab()


def test_snap_grab_reports_device_error_from_stdout(monkeypatch):
    """设备离线：报 adb 的原话，而不是「空数据」。

    `exec-out screencap` 在设备不在线时把 `error: device 'A1' not found` 打到
    **stdout** 然后退出。旧实现只解 stderr（空），预览界面显示「截图失败：
    空数据」—— 用户看不出是设备没连上，反复点「投屏」也只是一直空数据。
    """
    data, err = _grab_with(monkeypatch, b"error: device 'A1' not found\n", rc=1)
    assert data is None
    assert "not found" in err, err
    assert "空数据" not in err


def test_snap_grab_rejects_non_image_bytes_even_on_success(monkeypatch):
    """rc=0 也可能只是一句提示：不能把它当帧发给前端。

    个别 ROM / 中间层会把提示文本打到 stdout 后正常退出。旧实现无条件返回这份
    字节，FrameServer 照发，前端 <img> 拿到一段文本 —— 界面是一张破图，状态栏
    与日志里一个字都没有，用户只能怀疑「投屏坏了」。
    """
    data, err = _grab_with(monkeypatch, b"WARNING: linker: unused DT entry\n", rc=0)
    assert data is None
    assert "无法识别" in err, err


def test_snap_grab_strips_leading_junk_before_png(monkeypatch):
    """PNG 前面混了几行设备自己的输出：切干净再发（否则前端同样是破图）。"""
    junk = b"read: unexpected EOF\n"
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    data, err = _grab_with(monkeypatch, junk + png, rc=0)
    assert data == png, (data, err)
    assert err is None


def test_pipe_stop_never_kills_recording_screenrecord(monkeypatch):
    """管道投屏收尾不得按进程名杀掉用户正在录屏的那条 screenrecord。

    设备端两条 screenrecord 同名：录屏是 `screenrecord /data/local/tmp/...`，
    投屏是 `screenrecord --output-format=h264 -`。按名字 kill 会把录屏那条一起
    杀掉 —— 设备明明正常，用户的录屏却断了，界面上还提示「screenrecord 意外结束」。
    这里要求：按命令行特征只结束投屏那条，且绝不发 pkill。
    """
    import backend.device_proc as dp
    ps = ("10123  4321 1 0:00 screenrecord /data/local/tmp/adb_rec_A1_1.mp4\n"
          "10123  4322 1 0:00 screenrecord --output-format=h264 "
          "--time-limit=179 --bit-rate 8000000 -\n")
    calls = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return type("R", (), {"stdout": ps, "returncode": 0})()

    monkeypatch.setattr(dp.subprocess, "run", fake_run)
    monkeypatch.setattr(dp.time, "sleep", lambda s: None)
    m = svc.PipeMirror("adb", "A1", "mpv", "/nonexistent/mpv",
                       rec_guard=lambda: True)
    m.stop()

    assert not [c for c in calls if "pkill" in c], (
        "录屏在跑时绝不能按名字 pkill：%r" % (calls,))
    kills = [c for c in calls if "kill" in c]
    assert kills, "应精确结束投屏自己那条 screenrecord"
    assert all(c[-1] == "4322" for c in kills), (
        "只能结束投屏进程（4322），不能碰录屏进程（4321）：%r" % (kills,))


def test_frame_server_start_idempotent_under_concurrency(monkeypatch):
    """两台设备同时走 snap 降级投屏时，会并发调用单例 FrameServer.start()。

    修复前 start() 是 check-then-act 且无锁：两个线程都看到 _httpd is None，
    各自建一个 server + serve_forever 线程，而 _httpd/_port 只保留后写的那个 ——
    先建的监听 socket 与线程永久泄漏，stop() 也关不掉它。加锁后并发 start
    只建一个 server，两个线程拿到同一个端口（真正幂等）。
    """
    import contextlib
    import threading

    fs = svc.FrameServer()
    # http.server 已改为惰性加载：先触发一次拿到真实 server 类供继承。
    # 正常路径只有 start() 时才加载；这里显式调用仅为构造测试替身的基类。
    svc._ensure_frame_http()
    real_cls = svc._ThreadingFrameServer
    assert real_cls is not None, "惰性加载应构造出真实 server 类"
    servers = []
    gate = threading.Event()

    class TrackedServer(real_cls):
        def __init__(self, *a, **kw):
            servers.append(self)
            # 先到的线程停在这里，给另一线程足够机会通过 check（修复前才会走到这）
            gate.wait(timeout=3)
            super().__init__(*a, **kw)

    monkeypatch.setattr(svc, "_ThreadingFrameServer", TrackedServer)

    ports = []

    def worker():
        try:
            ports.append(fs.start())
        except Exception as e:  # noqa: BLE001  测试里收集异常便于断言
            ports.append(e)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    deadline = time.monotonic() + 2
    while not servers and time.monotonic() < deadline:
        time.sleep(0.005)
    time.sleep(0.15)   # 给第二线程通过 check 的时间窗
    gate.set()         # 放行构造
    for t in threads:
        t.join(5)

    try:
        assert len(servers) == 1, f"并发 start 只能建一个 server，实际 {len(servers)}"
        assert all(isinstance(p, int) and p > 0 for p in ports), ports
        assert ports[0] == ports[1], f"两线程应拿到同一端口（幂等）：{ports!r}"
        assert fs.start() == ports[0], "再次 start 应复用已有端口"
    finally:
        for s in servers:
            with contextlib.suppress(Exception):
                s.shutdown()
            with contextlib.suppress(Exception):
                s.server_close()


def test_pipe_stop_waits_killed_procs_and_clears_refs(monkeypatch):
    """强杀后必须 wait 回收进程表项，并断开会话对被杀 Popen 的引用。

    回归：mirror 的 stop / _close_player / _feed_loop 三处 kill 后都没有 wait，
    且引用未置 None —— 反复中断/重连会积累僵尸进程与内核句柄，Windows 上
    累积到句柄上限后全局文件操作失败。
    """
    factory = _PopenFactory([[b"x"]])
    m = _pipe(monkeypatch, factory, rec_guard=lambda: False)
    assert m.start()[0] is True
    m.stop()
    # 被杀的 adb 进程与播放器都要 wait 过
    killed_adb = [p for p in factory.adb_procs if p.killed]
    assert killed_adb and all(p.waited for p in killed_adb), "被杀 adb 未 wait"
    assert all(p.waited for p in factory.players), "被杀播放器未 wait"
    # 会话引用被清空，Popen 对象可被回收
    assert m._adb_proc is None and m._player is None


def test_close_player_closes_pipes_even_when_terminate_raises(monkeypatch):
    """_close_player 的 try/finally 保证：terminate 抛异常也关播放器 pipe。

    docstring 承诺「terminate → 等待 → kill → 关 pipe」，但旧实现在
    terminate/poll 抛异常的 except 分支直接 return，跳过了关 pipe，父进程
    持有的 stdin/stderr 句柄泄漏（Windows 反复中断重连会耗尽句柄）。
    """
    class _ClosableStream:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    class _TerminateRaisesProc:
        def __init__(self):
            self.stdin = _ClosableStream()
            self.stderr = _ClosableStream()
            self.returncode = 0

        def poll(self):
            return None  # 仍活着

        def terminate(self):
            raise OSError("terminate 失败")

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    m = svc.PipeMirror("adb", "S1", "ffplay", "/bin/ffplay")
    player = _TerminateRaisesProc()
    m._player = player
    m._close_player()
    assert player.stdin.closed is True, "terminate 异常时 stdin 未关闭"
    assert player.stderr.closed is True, "terminate 异常时 stderr 未关闭"


def test_frame_server_binds_loopback_ephemeral_port_never_kills(monkeypatch):
    """[安全约定] 帧服务只绑回环 + 内核随机端口，绑定失败降级、绝不杀进程。

    用户明确要求：本地服务不得抢占已被占用的端口、不得误杀其他程序。FrameServer
    是全仓唯一的本地监听，实现要点：
      * 绑定 ("127.0.0.1", 0)——回环地址，端口 0 交给内核分配空闲端口，既不固定
        抢占，也不会撞上用户其他程序；
      * 绑定抛异常时只返回 0 让调用方降级报错，不抛异常、更不尝试杀占用者。
    本守卫锁定这两点，防止将来有人改成固定端口或「杀掉占用端口的进程」。
    """
    calls = []

    class _FakeServer:
        def __init__(self, addr, handler):
            calls.append(addr)
            if len(calls) == 1:
                raise OSError("simulated: address in use")

        server_address = ("127.0.0.1", 12345)

        def serve_forever(self):
            return None

    monkeypatch.setattr(svc, "_ThreadingFrameServer", _FakeServer)
    srv = svc.FrameServer()

    # 第一次绑定失败：降级返回 0，不抛异常
    assert srv.start() == 0
    assert calls == [("127.0.0.1", 0)], calls

    # 第二次绑定成功：复用同一约定（仍是回环 + 端口 0）
    assert srv.start() == 12345
    assert calls == [("127.0.0.1", 0), ("127.0.0.1", 0)], calls


def test_http_server_loaded_lazily_not_at_import(monkeypatch):
    """[启动提速守卫] http.server 依赖链不在模块导入期加载，只在真正起帧服务时加载。

    http.server 会连带拖进 http.client → ssl → email 一整串（实测 ~25ms，占
    backend.controller 顶层 import 的 1/4），而帧服务只在「没装 scrcpy + 用户
    点低帧率预览」时才用。启动期 100% 不碰它。守卫两点：
      * 导入 backend.mirror_service 后，两个惰性符号仍是 None；
      * 首次 _ensure_frame_http() 后才构造出真实 server/handler。
    防止将来有人图省事把 `from http.server import ...` 挪回模块顶层。
    """
    # 用干净子进程测「导入期」：本测试模块自身已 import svc，进程内状态不干净。
    import subprocess
    import sys
    code = (
        "import backend.mirror_service as m, sys; "
        "assert m._ThreadingFrameServer is None and m._make_handler is None; "
        "assert 'http.server' not in sys.modules, 'http.server 不应在导入期加载'"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr

    # 惰性加载后可拿到真实类，且幂等（重复调用不重建）
    svc._ensure_frame_http()
    cls1, handler1 = svc._ThreadingFrameServer, svc._make_handler
    assert cls1 is not None and handler1 is not None
    svc._ensure_frame_http()
    assert svc._ThreadingFrameServer is cls1 and svc._make_handler is handler1
