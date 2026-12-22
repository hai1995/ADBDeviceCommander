# -*- coding: utf-8 -*-
"""两段式打包的启动器测试（launcher.py + build.py 的组装部分）。

第 97 轮起放弃跨启动缓存：每次启动都在系统临时目录下建独立目录解压、退出即清理；
清理只允许作用于 run 临时根下 `<version>-<8位hex>` 的直接子目录，绝不触碰用户
放置程序的目录（里面可能有用户自己的文件 / 旧版本备份）与任何无关目录。

另外守着一条容易回归的约定：用户数据目录必须跟着「分发目录」走
（config.json / commands.json 不能落到临时目录里被退出清理删掉）。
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
# 每次运行独立临时目录 / 退出清理 / 只删 run 根下白名单目录
# ---------------------------------------------------------------------------
def test_make_run_dir_unique_and_named(monkeypatch, tmp_path):
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(tmp_path / "runs"))
    d1 = launcher.make_run_dir("2026.1216.1000")
    d2 = launcher.make_run_dir("2026.1216.1000")
    assert d1.is_dir() and d2.is_dir() and d1 != d2
    for d in (d1, d2):
        assert d.parent == (tmp_path / "runs")
        assert launcher._is_run_entry_name(d.name)
        assert d.name.startswith("2026.1216.1000-")
    launcher.cleanup_run_dir(d1)
    assert not d1.exists()
    assert d2.is_dir()


def test_extract_payload_extracts_each_time(monkeypatch, tmp_path):
    exe, foot, _payload = _exe_with_payload(tmp_path)
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(tmp_path / "runs"))
    d1 = launcher.make_run_dir(foot["version"])
    inner1 = launcher.extract_payload(exe, foot, d1)
    assert inner1.is_file()
    assert inner1.read_bytes() == b"FAKE-APP" * 100
    assert inner1.parent == d1
    assert not (d1 / ".payload.json").exists()          # 不再写缓存标记
    d2 = launcher.make_run_dir(foot["version"])
    inner2 = launcher.extract_payload(exe, foot, d2)
    assert inner2.parent == d2 and d1 != d2
    launcher.cleanup_run_dir(d1)
    launcher.cleanup_run_dir(d2)
    assert not d1.exists() and not d2.exists()


def test_corrupt_payload_raises_and_cleans_partial_dir(monkeypatch, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"this is not a zip")
    exe = tmp_path / "app.bin"
    exe.write_bytes(b"MZ" + b"\0" * 128)
    foot = launcher.append_payload(exe, bad, "2026.1216.1000")
    root = tmp_path / "runs"
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(root))
    run_dir = launcher.make_run_dir(foot["version"])
    with pytest.raises((zipfile.BadZipFile, RuntimeError)):
        launcher.extract_payload(exe, foot, run_dir)
    launcher.cleanup_run_dir(run_dir)
    assert not [p for p in root.iterdir()]              # 不留半成品


def test_payload_without_manifest_is_rejected(tmp_path):
    payload = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload, "w") as zf:
        zf.writestr(EXE_NAME, b"x")
    exe = tmp_path / "app.bin"
    exe.write_bytes(b"MZ" + b"\0" * 64)
    foot = launcher.append_payload(exe, payload, "2026.1216.1000")
    with pytest.raises(RuntimeError):
        launcher.extract_payload(exe, foot, tmp_path / "run-dir")


def test_cleanup_run_dir_only_removes_named_direct_child_under_run_root(
        monkeypatch, tmp_path):
    """清理红线（第 95/97 轮）：只删 run 临时根下命中命名的直接子目录。

    无关用户目录、run 根以外同名目录（尤其是用户程序目录下的旧版本 / 文件）绝不碰。
    """
    root = tmp_path / "runs"
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(root))
    run_dir = launcher.make_run_dir("2026.1216.1000")
    unrelated = root / "important"
    unrelated.mkdir(parents=True)
    (unrelated / "keep.txt").write_text("keep", encoding="utf-8")
    root_file = root / "notes.txt"
    root_file.write_text("keep", encoding="utf-8")
    # 程序目录下同名旧版本目录：不在 run_root 下，清理必须拒绝
    old_version = tmp_path / "dist" / "2026.1201.0900-aaaaaaaa"
    old_version.mkdir(parents=True)
    (old_version / "old.txt").write_text("old version", encoding="utf-8")

    launcher.cleanup_run_dir(run_dir)
    launcher.cleanup_run_dir(unrelated)                 # 非白名单命名
    launcher.cleanup_run_dir(root)                      # 根目录本身
    launcher.cleanup_run_dir(old_version)               # 程序目录（不在 run_root 下）

    assert not run_dir.exists()
    assert (unrelated / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert root_file.read_text(encoding="utf-8") == "keep"
    assert (old_version / "old.txt").read_text(encoding="utf-8") == "old version"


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


def test_main_extracts_to_temp_runs_and_cleans_up(tmp_path, monkeypatch):
    """每次运行解压到独立临时目录、退出清理；程序目录里的用户文件 / 旧版本不动。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    exe, _foot, _payload = _exe_with_payload(tmp_path)
    dist_exe = dist / "app.bin"
    shutil.copy2(exe, dist_exe)
    old_version = dist / "old-version"
    old_version.mkdir()
    (old_version / "keep.txt").write_text("old build", encoding="utf-8")
    user_file = dist / "user-tool.exe"
    user_file.write_bytes(b"USER")
    before = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(dist_exe))
    runs = tmp_path / "runs"
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(runs))

    seen = {}

    def fake_launch(inner, program_dir, argv=None):
        seen["inner"] = Path(inner)
        seen["inner_existed"] = Path(inner).is_file()
        seen["program_dir"] = Path(program_dir)
        return 5

    monkeypatch.setattr(launcher, "launch", fake_launch)
    code = launcher.main(["--x"])
    assert code == 5                                    # 退出码透传
    inner = seen["inner"]
    assert seen["inner_existed"] and seen["program_dir"] == dist
    assert runs in inner.parents
    assert launcher._is_run_entry_name(inner.parent.name)
    assert not inner.parent.exists()                    # 退出后已清理
    assert not [p for p in runs.iterdir()]              # run 根下无残留
    assert not (dist / "runtime").exists()              # 绝不在程序目录下落运行环境
    assert (old_version / "keep.txt").read_text(encoding="utf-8") == "old build"
    assert user_file.read_bytes() == b"USER"
    after = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())
    assert set(after) - set(before) <= {"launcher.log"}  # 程序目录只多启动日志


def test_main_launch_failure_cleans_up_and_reports(tmp_path, monkeypatch):
    """拉起失败：记录真实错误、清理本次临时目录，并明确失败（不是 code=1 秒退）。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    exe, _foot, _payload = _exe_with_payload(tmp_path)
    dist_exe = dist / "app.bin"
    shutil.copy2(exe, dist_exe)

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(dist_exe))
    runs = tmp_path / "runs"
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(runs))

    def fake_launch(inner, program_dir, argv=None):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(launcher, "launch", fake_launch)
    code = launcher.main([])
    assert code == 1
    log = (dist / "launcher.log").read_text(encoding="utf-8")
    assert "拉起内层程序失败" in log
    assert "内层程序退出，code=1" not in log
    assert not [p for p in runs.iterdir()]
    assert not (dist / "runtime").exists()


def test_main_temp_root_unwritable_fails_without_touching_program_dir(
        tmp_path, monkeypatch):
    """临时目录不可用时不回退到程序目录（用户目录绝不能被写/删）。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    exe, _foot, _payload = _exe_with_payload(tmp_path)
    dist_exe = dist / "app.bin"
    shutil.copy2(exe, dist_exe)
    (dist / "old-version").mkdir()
    (dist / "old-version" / "keep.txt").write_text("keep", encoding="utf-8")
    before = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(dist_exe))
    blocked = tmp_path / "blocked-run-root"
    blocked.write_text("not a dir")
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(blocked))
    monkeypatch.setattr(launcher, "launch", lambda *a, **k: pytest.fail("不该拉起"))
    code = launcher.main([])
    assert code == 1
    log = (dist / "launcher.log").read_text(encoding="utf-8")
    assert "运行环境解压失败" in log
    assert not (dist / "runtime").exists()
    assert (dist / "old-version" / "keep.txt").read_text(encoding="utf-8") == "keep"
    after = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())
    assert set(after) - set(before) <= {"launcher.log"}


def test_main_refuses_temp_root_inside_program_dir(tmp_path, monkeypatch):
    """临时根指向用户程序目录内部时必须拒绝启动：程序目录只读不写不删。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    exe, _foot, _payload = _exe_with_payload(tmp_path)
    dist_exe = dist / "app.bin"
    shutil.copy2(exe, dist_exe)
    old_version = dist / "old-version"
    old_version.mkdir()
    (old_version / "keep.txt").write_text("keep", encoding="utf-8")
    before = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(dist_exe))
    monkeypatch.setenv(launcher.ENV_RUN_ROOT, str(dist / "runtime"))
    monkeypatch.setattr(launcher, "launch", lambda *a, **k: pytest.fail("不该拉起"))

    assert launcher.main([]) == 1
    log = (dist / "launcher.log").read_text(encoding="utf-8")
    assert "拒绝在程序所在目录内" in log
    assert not (dist / "runtime").exists()
    assert (old_version / "keep.txt").read_text(encoding="utf-8") == "keep"
    after = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())
    assert set(after) - set(before) == {"launcher.log"}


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
