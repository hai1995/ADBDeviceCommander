# -*- coding: utf-8 -*-
"""两段式打包的启动器测试（launcher.py + build.py 的组装部分）。

覆盖用户提到的三条要求：
  1. 首次运行解压到本地缓存，之后**不再解压**（直接复用上次的结果）；
  2. 每次启动都要比对版本号，不一致就重新解压；
  3. 解压过程不能留下「看起来有目录、其实缺文件」的残骸（否则每次启动都崩）。

另外守着一条容易回归的约定：用户数据目录必须跟着「分发目录」走
（config.json / commands.json 不能落到运行时缓存里被版本切换清掉）。
"""
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

import launcher

EXE_NAME = "ADB设备指令台.exe"


def _payload_zip(tmp_path, version="2026.1216.1000", files=None, exe_name=EXE_NAME):
    Path(tmp_path).mkdir(parents=True, exist_ok=True)
    payload = Path(tmp_path) / "payload.zip"
    files = files if files is not None else {
        EXE_NAME: b"FAKE-APP" * 100,
        "_internal/base_library.zip": b"PYC" * 200,
        "frontend/index.html": b"<html></html>",
    }
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(launcher.MANIFEST_NAME,
                    json.dumps({"version": version, "exe": exe_name}, ensure_ascii=False))
        for name, data in files.items():
            zf.writestr(name, data)
    return payload


def _exe_with_payload(tmp_path, version="2026.1216.1000", **kw):
    payload = _payload_zip(tmp_path, version=version, **kw)
    exe = tmp_path / "app.bin"
    exe.write_bytes(b"MZ" + b"\0" * 1024)      # 假装是 exe 头
    foot = launcher.append_payload(exe, payload, version)
    assert foot is not None
    return exe, foot, payload


# ---------------------------------------------------------------------------
# footer
# ---------------------------------------------------------------------------
def test_footer_roundtrip(tmp_path):
    exe, foot, payload = _exe_with_payload(tmp_path)
    assert foot["version"] == "2026.1216.1000"
    assert foot["size"] == payload.stat().st_size
    assert foot["sha256"] == launcher.sha256_file(payload)
    assert foot["offset"] + foot["size"] + launcher.FOOTER.size == exe.stat().st_size


def test_read_footer_rejects_plain_file(tmp_path):
    plain = tmp_path / "plain.bin"
    plain.write_bytes(b"not a packaged exe" * 10)
    assert launcher.read_footer(plain) is None


def test_read_footer_rejects_truncated_copy(tmp_path):
    """拷贝不完整（尾部少一段）必须判成「包不完整」，不能拿去当 zip 解。"""
    exe, _foot, _payload = _exe_with_payload(tmp_path)
    data = exe.read_bytes()
    exe.write_bytes(data[:-100])
    assert launcher.read_footer(exe) is None


def test_read_footer_rejects_tampered_size(tmp_path):
    """footer 被改写导致「偏移 + 长度 + footer ≠ 文件大小」时判无效。"""
    exe, foot, _payload = _exe_with_payload(tmp_path)
    bad = launcher.build_footer(foot["version"], foot["offset"], foot["size"] - 8,
                                foot["sha256"])
    data = exe.read_bytes()
    exe.write_bytes(data[:-launcher.FOOTER.size] + bad)
    assert launcher.read_footer(exe) is None


# ---------------------------------------------------------------------------
# 首次解压 / 之后复用
# ---------------------------------------------------------------------------
def test_ensure_runtime_extracts_once_then_reuses(tmp_path):
    exe, foot, _payload = _exe_with_payload(tmp_path)
    root = tmp_path / "cache"

    inner = launcher.ensure_runtime(exe, foot, root=root)
    assert inner.is_file()
    assert inner.read_bytes() == b"FAKE-APP" * 100
    marker = json.loads((inner.parent / launcher.MARKER_NAME).read_text(encoding="utf-8"))
    assert marker["version"] == foot["version"]
    assert marker["sha256"] == foot["sha256"]
    assert marker["exe"] == EXE_NAME

    # 把 exe 尾部的载荷整段抹掉：若是「又解压了一次」，这里必然报错；
    # 能正常返回同一个内层程序，说明走的是缓存命中（根本没读载荷）。
    data = bytearray(exe.read_bytes())
    start = foot["offset"]
    for i in range(start, start + 64):
        data[i] = 0
    exe.write_bytes(bytes(data))
    again = launcher.ensure_runtime(exe, foot, root=root)
    assert again == inner


def test_version_change_reextracts_into_new_dir(tmp_path):
    root = tmp_path / "cache"
    exe1, foot1, _p1 = _exe_with_payload(tmp_path / "v1", version="2026.1216.1000")
    first = launcher.ensure_runtime(exe1, foot1, root=root)

    exe2, foot2, _p2 = _exe_with_payload(tmp_path / "v2", version="2026.1216.1200",
                                         files={EXE_NAME: b"NEW-APP", "_internal/x": b"y"})
    second = launcher.ensure_runtime(exe2, foot2, root=root)

    assert first != second
    assert second.read_bytes() == b"NEW-APP"
    assert "2026.1216.1200" in second.parent.name
    assert "2026.1216.1000" in first.parent.name


def test_same_version_but_new_payload_uses_separate_cache(tmp_path):
    """同一个版本号重新打包（只改了前端）也要失效：目录名带载荷指纹。"""
    root = tmp_path / "cache"
    exe1, foot1, _p1 = _exe_with_payload(tmp_path / "a", version="2026.1216.1000")
    first = launcher.ensure_runtime(exe1, foot1, root=root)

    exe2, foot2, _p2 = _exe_with_payload(tmp_path / "b", version="2026.1216.1000",
                                         files={EXE_NAME: b"REPACKED"})
    second = launcher.ensure_runtime(exe2, foot2, root=root)

    assert first.parent != second.parent
    assert second.read_bytes() == b"REPACKED"


def test_missing_inner_exe_in_cache_triggers_reextract(tmp_path):
    """缓存目录在、但主程序被删了（杀毒误删 / 清理工具）→ 必须重解。"""
    exe, foot, _payload = _exe_with_payload(tmp_path)
    root = tmp_path / "cache"
    inner = launcher.ensure_runtime(exe, foot, root=root)
    inner.unlink()

    again = launcher.ensure_runtime(exe, foot, root=root)
    assert again.is_file()
    assert again.read_bytes() == b"FAKE-APP" * 100


def test_corrupt_payload_raises_and_leaves_no_usable_cache(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"this is not a zip")
    exe = tmp_path / "app.bin"
    exe.write_bytes(b"MZ" + b"\0" * 128)
    foot = launcher.append_payload(exe, bad, "2026.1216.1000")
    root = tmp_path / "cache"

    with pytest.raises((zipfile.BadZipFile, RuntimeError)):
        launcher.ensure_runtime(exe, foot, root=root)

    target = launcher.runtime_dir(foot["version"], foot["sha256"], root)
    assert not target.exists()                      # 没有"半成品"冒充可用缓存
    leftovers = [p for p in root.iterdir() if p.name.startswith(".staging-")]
    assert leftovers == []                          # staging 也收干净了


def test_payload_without_manifest_is_rejected(tmp_path):
    payload = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload, "w") as zf:
        zf.writestr(EXE_NAME, b"x")
    exe = tmp_path / "app.bin"
    exe.write_bytes(b"MZ" + b"\0" * 64)
    foot = launcher.append_payload(exe, payload, "2026.1216.1000")
    with pytest.raises(RuntimeError):
        launcher.ensure_runtime(exe, foot, root=tmp_path / "cache")


# ---------------------------------------------------------------------------
# 旧版本清理
# ---------------------------------------------------------------------------
def test_cleanup_old_keeps_current_and_drops_stale(tmp_path):
    root = tmp_path / "cache"
    old = root / "2026.1201.0900-aaaaaaaa"
    (old / "_internal").mkdir(parents=True)
    (old / launcher.MARKER_NAME).write_text("{}", encoding="utf-8")
    current = root / "2026.1216.1000-bbbbbbbb"
    current.mkdir(parents=True)
    # 正在解压中的 staging（刚创建，不该被别的实例删掉）
    fresh_staging = root / ".staging-1-2"
    fresh_staging.mkdir()
    # 第 95 轮：非缓存命名的目录（用户数据等）绝不能被清理误删
    unrelated = root / "important"
    unrelated.mkdir()

    removed = launcher.cleanup_old(root=root, keep=current)
    assert removed == 1
    assert current.is_dir()
    assert not old.exists()
    assert fresh_staging.is_dir()
    assert unrelated.is_dir()


# ---------------------------------------------------------------------------
# 「分发目录」传递给内层程序（用户数据不能落到缓存里）
# ---------------------------------------------------------------------------
def test_program_dir_honours_launcher_env(monkeypatch, tmp_path):
    from core import constants

    monkeypatch.setenv(launcher.ENV_PROGRAM_DIR, str(tmp_path))
    assert Path(constants.program_dir()) == tmp_path.resolve()
    # 可编辑资源优先从分发目录找
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "index.html").write_text("x", encoding="utf-8")
    assert Path(constants.resource_path("frontend/index.html")) == \
        tmp_path / "frontend" / "index.html"


def test_prefs_path_follows_program_dir(monkeypatch, tmp_path):
    from core import prefs

    monkeypatch.setenv(launcher.ENV_PROGRAM_DIR, str(tmp_path))
    assert Path(prefs.prefs_path()) == tmp_path / "config.json"


def test_runtime_log_dir_follows_program_dir(monkeypatch, tmp_path):
    from core import runtime_log

    monkeypatch.setenv(launcher.ENV_PROGRAM_DIR, str(tmp_path))
    assert Path(runtime_log._program_dir()) == tmp_path.resolve()


# ---------------------------------------------------------------------------
# build.py 的两段式组装
# ---------------------------------------------------------------------------
def _build_args():
    import argparse
    return argparse.Namespace(
        mode="onefile-launcher", console=False, clean=True, with_numpy=False,
        dist_dir=Path("dist"), work_dir=Path("build"), log_level="WARN",
    )


def test_launcher_build_args_are_onefile_and_carry_entry_only():
    import build

    args = build.launcher_pyinstaller_args(_build_args())
    assert "--onefile" in args
    assert "--onedir" not in args
    assert str(build.ROOT / "launcher.py") in args
    joined = " ".join(args)
    assert "frontend" not in joined            # 启动器不带业务资源
    assert "--add-data" not in args


def test_payload_build_args_are_onedir_with_separate_dirs():
    import build

    args = build.pyinstaller_args(_build_args(), mode="onedir",
                                  dist=build.payload_stage_dir("build"),
                                  work=build.payload_work_dir("build"))
    assert "--onedir" in args and "--onefile" not in args
    assert str(build.payload_stage_dir("build")) in args
    assert str(build.payload_work_dir("build")) in args
    assert "--add-data" in args                # 载荷必须带 frontend


def test_verify_launcher_exe_reports_missing_payload(tmp_path):
    import build

    plain = tmp_path / "plain.exe"
    plain.write_bytes(b"MZ" + b"\0" * 4096)
    assert build.verify_launcher_exe(plain)      # 没有 footer → 有问题

    exe, _foot, _payload = _exe_with_payload(tmp_path)
    assert build.verify_launcher_exe(exe) == []


def test_launcher_mode_is_opt_in():
    """两段式必须是**可选**的：默认仍是单文件 onefile（现场双击无反应那次教训）。"""
    import build

    parser = build.build_arg_parser()
    assert parser.parse_args([]).mode == "onefile"
    assert parser.parse_args(["--onefile"]).mode == "onefile"
    # 第89轮起 --launcher / --native-launcher 指向原生启动器（几十 KB，无 Python 运行时）
    assert parser.parse_args(["--launcher"]).mode == "native-launcher"
    assert parser.parse_args(["--native-launcher"]).mode == "native-launcher"
    assert parser.parse_args(["--mode", "native-launcher"]).mode == "native-launcher"
    # 旧 Python 外壳仍可用（实验，体积 +8MB）
    assert parser.parse_args(["--py-launcher"]).mode == "onefile-launcher"
    assert parser.parse_args(["--mode", "onefile-launcher"]).mode == "onefile-launcher"
    assert parser.parse_args(["--onedir"]).mode == "onedir"


def test_main_self_heals_to_program_dir_when_cache_and_temp_blocked(tmp_path, monkeypatch):
    """第 91 轮现场（EDR 把默认缓存目录与 %TEMP% 全拦）：main 必须逐级退让到
    程序所在目录完成解压并拉起内层程序，而不是把错误直接抛给用户。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    exe, _foot, _payload = _exe_with_payload(tmp_path)
    dist_exe = dist / "app.bin"
    shutil.copy2(exe, dist_exe)

    # 两个「不可用」位置用普通文件充当根：mkdir 到文件路径下必然失败，
    # 连 root 权限都绕不过，比 chmod 只读目录更适合当闸门。
    blocked_cache = tmp_path / "blocked-cache"
    blocked_cache.write_text("not a dir")
    blocked_temp = tmp_path / "blocked-temp"
    blocked_temp.write_text("not a dir")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(dist_exe))
    monkeypatch.setattr(launcher, "cache_root", lambda: blocked_cache)
    monkeypatch.setenv("TEMP", str(blocked_temp))
    monkeypatch.setenv("TMP", str(blocked_temp))

    launched = {}

    def fake_launch(inner, program_dir, argv=None):
        launched["inner"] = Path(inner)
        return 0

    monkeypatch.setattr(launcher, "launch", fake_launch)

    code = launcher.main(["--x"])
    assert code == 0
    inner = launched["inner"]
    assert inner.parent.parent == dist / "runtime"      # 自救落点：程序所在目录
    log = (dist / "launcher.log").read_text(encoding="utf-8")
    assert "退回程序所在目录" in log                     # 降级过程留下取证日志


def test_main_self_heals_to_program_dir_when_launch_blocked(tmp_path, monkeypatch):
    """第 93 轮现场：缓存解压成功但释放出来的 exe 被 EDR 拦截执行（Popen 抛
    OSError）。main 必须记录真实错误并沿「缓存 → 临时 → 程序目录」继续尝试，
    而不是把拉起失败当成内层程序退出 code=1。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    exe, _foot, _payload = _exe_with_payload(tmp_path)
    dist_exe = dist / "app.bin"
    shutil.copy2(exe, dist_exe)

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(dist_exe))
    monkeypatch.setattr(launcher, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setenv("TEMP", str(tmp_path / "temp"))
    monkeypatch.setenv("TMP", str(tmp_path / "temp"))

    attempts = []

    def fake_launch(inner, program_dir, argv=None):
        attempts.append(Path(inner))
        if len(attempts) <= 2:                 # 缓存、临时目录：模拟被拦执行
            raise PermissionError(13, "Access is denied")
        return 0

    monkeypatch.setattr(launcher, "launch", fake_launch)

    code = launcher.main([])
    assert code == 0
    assert len(attempts) == 3
    assert attempts[-1].parent.parent == dist / "runtime"
    log = (dist / "launcher.log").read_text(encoding="utf-8")
    assert "拉起内层程序失败" in log
    assert "内层程序退出，code=1" not in log


def test_make_payload_zip_renames_inner_exe_to_ascii(tmp_path):
    """第 92 轮：中文 Windows 的 ANSI 代码页文件 API 解压不了 UTF-8 中文名
    （Win32 1113），载荷内层主程序必须一律改写为 ASCII 名。

    现场：三处缓存位置全挂在唯一的中文名条目「ADB设备指令台.exe」上，
    目录创建都成功、唯独这个文件解压失败。对外 exe 名不受影响。
    """
    import build

    app_dir = tmp_path / "app"
    (app_dir / "_internal").mkdir(parents=True)
    (app_dir / (build.APP_NAME + ".exe")).write_bytes(b"MZfake-inner")
    (app_dir / "_internal" / "base.zip").write_bytes(b"x" * 100)

    out = build.make_payload_zip(app_dir, tmp_path / "payload.zip",
                                 "2026.1221.1000", build.APP_NAME + ".exe")
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
        manifest = json.loads(zf.read(launcher.MANIFEST_NAME).decode("utf-8"))
    assert build.PAYLOAD_EXE_NAME in names                 # 内层主程序已改 ASCII 名
    assert (build.APP_NAME + ".exe") not in names          # 中文名条目不复存在
    assert all(n.isascii() for n in names)                 # 整包无任何非 ASCII 名
    assert manifest["exe"] == build.PAYLOAD_EXE_NAME       # 清单指向 ASCII 名


def test_make_payload_zip_rejects_non_ascii_entry(tmp_path):
    """载荷里除主程序外再冒出任何非 ASCII 文件名都必须让构建失败：
    现场已证明中文名条目在中文 Windows 上 1113 解压失败、整个程序起不来。"""
    import build

    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / (build.APP_NAME + ".exe")).write_bytes(b"MZfake")
    (app_dir / "使用说明.txt").write_text("说明", encoding="utf-8")

    with pytest.raises(RuntimeError, match="非 ASCII 文件名"):
        build.make_payload_zip(app_dir, tmp_path / "payload.zip",
                               "2026.1221.1000", build.APP_NAME + ".exe")
