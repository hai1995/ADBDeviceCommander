# -*- coding: utf-8 -*-
"""原生启动器测试（第 89 轮；第 97 轮起改为「每次运行重新解压」）。

`native/launcher/` 用几十 KB 的 C 外壳替代原先 7.9MB 的 PyInstaller onefile
启动器。第 97 轮起放弃跨启动缓存复用：每次启动在系统临时目录下创建独立目录
解压载荷、拉起内层、退出后删除，不再读写任何缓存 / marker。

这里分两层覆盖：

1. **构建约定**（不依赖编译器）：CMakeLists 的关键开关、build.py 的原生模式
   参数解析与工具链自检 —— 保证 CI 上 MSVC 路径与本机 gcc 路径都不会退化。
2. **端到端**（本机有 gcc 时）：真编译原生启动器 → 把载荷追到 exe 尾部 →
   跑起来验证每次解压 / 独立目录 / 退出清理 / 参数与退出码透传 /
   ADCDC_PROGRAM_DIR 注入 / zip-slip 防护 / 损坏载荷报错清理。

本机无 gcc 时端到端用例自动跳过，CI 的 Windows job 会覆盖真实 MSVC 产物。
"""
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

import build
import launcher as pylauncher

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "native" / "launcher"
HAS_GCC = shutil.which("gcc") is not None
gcc_required = pytest.mark.skipif(not HAS_GCC, reason="本机无 gcc，跳过原生启动器端到端")


# ---------------------------------------------------------------------------
# 1) 构建约定（静态，不需要编译器）
# ---------------------------------------------------------------------------
def test_native_launcher_sources_present():
    assert (SRC / "launcher.c").is_file()
    assert (SRC / "miniz.c").is_file()
    assert (SRC / "CMakeLists.txt").is_file()
    # miniz 必须是 public-domain 的单文件 amalgamation（含完整实现）
    c = (SRC / "miniz.c").read_text(encoding="utf-8", errors="replace")
    assert "tinfl_decompress" in c and "mz_zip_reader_init_mem" in c


def test_cmake_sets_msvc_static_crt_and_utf8():
    """MSVC 下必须 /MT（免 vcredist）+ /utf-8（中文字符串）+ windowed 子系统。"""
    txt = (SRC / "CMakeLists.txt").read_text(encoding="utf-8")
    assert "/utf-8" in txt
    assert "/MD" in txt and "/MT" in txt          # 把默认 /MD 换成 /MT
    assert "WIN32_EXECUTABLE TRUE" in txt
    assert "x64" in txt
    # 只编译 launcher.c（miniz.c 由它 #include，重复编译会 mz_error 重定义）
    assert "add_executable(native_launcher launcher.c)" in txt


def test_native_remove_tree_skips_dot_entries_and_uses_whitelist():
    """第 95 轮事故 + 第 97 轮简化后仍要守住的删除红线：

    1) 递归枚举必须跳过 "." / ".."（Windows FindFirstFileA 会返回它们）；
    2) 顶层 remove_tree 只允许删 basename 命中运行目录白名单（<version>-<8hex>）,
       其它目录 / 文件（含用户数据、父目录）一律不碰；
    3) 清理只针对本次运行目录，且 cleanup_run_dir 校验其位于 run_root 下一层。
    """
    c = (SRC / "launcher.c").read_text(encoding="utf-8")
    rm_inner = c.split("static void remove_tree_inner", 1)[1].split(
        "static void remove_tree(const char *path)", 1)[0]
    assert '!strcmp(fd.cFileName, ".")' in rm_inner
    assert '!strcmp(fd.cFileName, "..")' in rm_inner
    guard = c.split("static void remove_tree(const char *path)", 1)[1]
    assert "is_run_entry_name(base)" in guard
    cleanup = c.split("static void cleanup_run_dir", 1)[1].split(
        "/* ------------------------------------------------------------------ */\n/* 载荷解压", 1)[0]
    assert "run_root(root" in cleanup
    assert "is_run_entry_name(base)" in cleanup
    # 第 97 轮：不再有跨启动缓存 / staging / 旧版本清理逻辑
    assert "cache_root" not in c
    assert "ensure_runtime" not in c
    assert "cleanup_old" not in c
    assert "ADCDC_CACHE_ROOT" not in c


def test_launcher_c_protocol_constants_match_python():
    """footer / manifest 协议与 Python 启动器一致；临时根可用环境变量重定向。"""
    c = (SRC / "launcher.c").read_text(encoding="utf-8")
    assert 'FOOTER_MAGIC "ADCDCPL1"' in c
    assert "#define FOOTER_SIZE 72" in c
    assert 'MANIFEST_NAME "payload.json"' in c
    assert 'ENV_PROGRAM_DIR "ADCDC_PROGRAM_DIR"' in c
    assert 'ENV_RUN_ROOT "ADCDC_RUN_ROOT"' in c
    # 防 zip slip：必须拒绝 .. / 绝对路径 / 盘符
    assert 'safe_entry_name' in c and '..' in c


def test_build_parser_native_modes():
    p = build.build_arg_parser()
    assert p.parse_args([]).mode == "onefile"          # 默认仍是单文件
    assert p.parse_args(["--launcher"]).mode == "native-launcher"
    assert p.parse_args(["--native-launcher"]).mode == "native-launcher"
    assert p.parse_args(["--py-launcher"]).mode == "onefile-launcher"
    assert p.parse_args(["--mode", "native-launcher"]).mode == "native-launcher"


def test_check_native_launcher_toolchain(monkeypatch):
    # 本机（CI）有 cmake，应返回 None
    assert build.check_native_launcher_toolchain() is None
    # 模拟 cmake 缺失 → 返回中文原因
    monkeypatch.setattr(build.shutil, "which", lambda name: None)
    why = build.check_native_launcher_toolchain()
    assert why and "cmake" in why


def test_native_launcher_cmake_dir_is_under_workdir(tmp_path):
    d = build.native_launcher_cmake_dir(tmp_path)
    assert d.parent == tmp_path.resolve()
    assert d.name == "native_launcher_build"


# ---------------------------------------------------------------------------
# 2) 端到端（gcc）
# ---------------------------------------------------------------------------
def _compile_native(tmp_path):
    exe = tmp_path / "native_launcher"
    subprocess.run(
        ["gcc", "-O1", "-std=gnu99", "-D_LARGEFILE64_SOURCE",
         str(SRC / "launcher.c"), "-o", str(exe), "-lm"],
        check=True, capture_output=True, text=True,
    )
    return exe


def _make_packaged_exe(tmp_path, launcher_bin, inner_name="app.sh",
                       inner_body=None, version="2026.1218.1000"):
    Path(tmp_path).mkdir(parents=True, exist_ok=True)
    inner_body = inner_body if inner_body is not None else (
        b'#!/bin/sh\n'
        b'echo "PD=$ADCDC_PROGRAM_DIR"\n'
        b'echo "ARGS=$*"\n'
        b'echo "$0" >> "$ADCDC_TEST_DIRS"\n'
        b'cat "$(dirname "$0")/_internal/data.bin" > "$ADCDC_TEST_OUT"\n'
        b'exit 7\n')
    payload = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(pylauncher.MANIFEST_NAME,
                    json.dumps({"version": version, "exe": inner_name}))
        zf.writestr(inner_name, inner_body)
        zf.writestr("_internal/data.bin", b"PAYLOAD" * 300)
    exe = tmp_path / "APP"
    shutil.copy2(launcher_bin, exe)
    foot = pylauncher.append_payload(exe, payload, version)
    return exe, foot, payload


def _run(exe, run_root, *args, extra_env=None):
    env = os.environ.copy()
    env["ADCDC_RUN_ROOT"] = str(run_root)
    if extra_env:
        env.update(extra_env)
    return subprocess.run([str(exe), *args], env=env, capture_output=True, text=True)


@gcc_required
def test_native_extracts_every_run_and_cleans_up(tmp_path):
    """每次启动重新解压到独立临时目录；退出后目录被清理。"""
    launcher_bin = _compile_native(tmp_path)
    exe, _foot, _payload = _make_packaged_exe(tmp_path / "dist", launcher_bin)
    run_root = tmp_path / "runs"
    dirs_log = tmp_path / "dirs.txt"
    out_bin = tmp_path / "data.out"
    env = {"ADCDC_TEST_DIRS": str(dirs_log), "ADCDC_TEST_OUT": str(out_bin)}

    r1 = _run(exe, run_root, "arg1", "arg2", extra_env=env)
    r2 = _run(exe, run_root, "again", extra_env=env)

    assert r1.returncode == 7, r1.stderr                 # 退出码透传
    assert r2.returncode == 7, r2.stderr
    assert "PD=" + str(tmp_path / "dist") in r1.stdout   # 分发目录注入
    assert "ARGS=arg1 arg2" in r1.stdout                 # argv 透传
    assert "ARGS=again" in r2.stdout
    # 载荷确实被解压：内层脚本读到了嵌套资源，且从 run_root 下的独立目录运行
    assert out_bin.read_bytes() == b"PAYLOAD" * 300
    dirs = [Path(line.strip()).parent for line in dirs_log.read_text().splitlines()
            if line.strip()]
    assert len(dirs) == 2
    assert dirs[0] != dirs[1]                            # 每次运行独立解压目录
    for d in dirs:
        assert run_root in d.parents
        assert not d.exists()                            # 退出后已清理
    assert not [p for p in run_root.iterdir()]           # 临时根下无残留


@gcc_required
def test_native_never_touches_program_dir_files_or_old_versions(tmp_path):
    """删除/写入只发生在系统临时 run 根；程序目录里的用户文件 / 旧版本原样保留。"""
    launcher_bin = _compile_native(tmp_path)
    exe, _foot, _payload = _make_packaged_exe(tmp_path / "dist", launcher_bin)
    dist = tmp_path / "dist"
    old_version = dist / "old-version"
    old_version.mkdir()
    (old_version / "keep.txt").write_text("old build", encoding="utf-8")
    user_tool = dist / "user-tool.bin"
    user_tool.write_bytes(b"USER")
    before = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())

    r = _run(exe, tmp_path / "runs", extra_env={
        "ADCDC_TEST_DIRS": str(tmp_path / "dirs.txt"),
        "ADCDC_TEST_OUT": str(tmp_path / "out.bin"),
    })
    assert r.returncode == 7
    assert (old_version / "keep.txt").read_text(encoding="utf-8") == "old build"
    assert user_tool.read_bytes() == b"USER"
    assert not (dist / "runtime").exists()
    after = sorted(p.relative_to(dist).as_posix() for p in dist.iterdir())
    assert set(after) - set(before) <= {"launcher.log"}


@gcc_required
def test_native_refuses_run_root_inside_program_dir(tmp_path):
    """即使环境变量把临时根指到程序目录内，也必须拒绝（绝不写/删用户程序目录）。"""
    launcher_bin = _compile_native(tmp_path)
    exe, _foot, _payload = _make_packaged_exe(tmp_path / "dist", launcher_bin)
    dist = tmp_path / "dist"
    old_version = dist / "old-version"
    old_version.mkdir()
    (old_version / "keep.txt").write_text("old build", encoding="utf-8")

    r = _run(exe, dist / "runtime", extra_env={
        "ADCDC_TEST_DIRS": str(tmp_path / "dirs.txt"),
        "ADCDC_TEST_OUT": str(tmp_path / "out.bin"),
    })
    assert r.returncode == 1
    assert not (dist / "runtime").exists()
    assert (old_version / "keep.txt").read_text(encoding="utf-8") == "old build"
    log = (dist / "launcher.log").read_text(encoding="utf-8", errors="replace")
    assert "拒绝在程序所在目录内" in log


@gcc_required
def test_native_corrupted_payload_fails_and_cleans_partial_dir(tmp_path):
    """载荷损坏时明确失败退出 1，并清掉本次已解压的临时目录。"""
    launcher_bin = _compile_native(tmp_path)
    exe, foot, _payload = _make_packaged_exe(tmp_path / "dist", launcher_bin)
    run_root = tmp_path / "runs"
    dirs_log = tmp_path / "dirs.txt"
    out_bin = tmp_path / "data.out"
    assert _run(exe, run_root, extra_env={
        "ADCDC_TEST_DIRS": str(dirs_log), "ADCDC_TEST_OUT": str(out_bin),
    }).returncode == 7

    # 抹掉载荷开头一段（zip 结构损坏；偏移之前的 launcher 不受影响）
    data = bytearray(exe.read_bytes())
    for i in range(foot["offset"], foot["offset"] + 64):
        data[i] = 0
    exe.write_bytes(bytes(data))

    r = _run(exe, run_root, "broken", extra_env={
        "ADCDC_TEST_DIRS": str(dirs_log), "ADCDC_TEST_OUT": str(out_bin),
    })
    assert r.returncode == 1
    log = (tmp_path / "dist" / "launcher.log").read_text(encoding="utf-8", errors="replace")
    assert "运行环境解压失败" in log
    # 只保留第一次运行清理后的空目录
    if run_root.exists():
        assert not [p for p in run_root.iterdir()]


@gcc_required
def test_native_cleanup_only_removes_this_run(tmp_path):
    """run_root 下与本次运行无关的用户目录 / 文件绝不能被清理误删。"""
    launcher_bin = _compile_native(tmp_path)
    exe, _foot, _payload = _make_packaged_exe(tmp_path / "dist", launcher_bin)
    run_root = tmp_path / "runs"
    unrelated_dir = run_root / "important"
    unrelated_dir.mkdir(parents=True)
    (unrelated_dir / "keep.txt").write_text("do not delete", encoding="utf-8")
    unrelated_file = run_root / "notes.txt"
    unrelated_file.write_text("keep me", encoding="utf-8")

    assert _run(exe, run_root).returncode == 7
    assert (unrelated_dir / "keep.txt").read_text(encoding="utf-8") == "do not delete"
    assert unrelated_file.read_text(encoding="utf-8") == "keep me"
    # 本次运行目录已清理，无关目录仍在
    remaining = [p.name for p in run_root.iterdir()]
    assert sorted(remaining) == ["important", "notes.txt"]


@gcc_required
def test_native_rejects_zip_slip(tmp_path):
    """载荷里带 ../ 越界路径时拒绝解压（防 zip slip 写穿临时目录）。"""
    launcher_bin = _compile_native(tmp_path)
    payload = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(pylauncher.MANIFEST_NAME,
                    json.dumps({"version": "2026.1218.1000", "exe": "app.sh"}))
        zf.writestr("app.sh", b"#!/bin/sh\nexit 7\n")
        zf.writestr("../escaped.txt", b"SHOULD NOT ESCAPE")
    dist = tmp_path / "dist"
    dist.mkdir()
    exe = dist / "APP"
    shutil.copy2(launcher_bin, exe)
    pylauncher.append_payload(exe, payload, "2026.1218.1000")
    run_root = tmp_path / "runs"
    r = _run(exe, run_root)

    assert not (tmp_path / "escaped.txt").exists()
    assert not (run_root.parent / "escaped.txt").exists()
    assert not (tmp_path / "dist" / "escaped.txt").exists()
    # 内层程序仍可用（跳过坏条目，不因此整体失败）
    assert r.returncode == 7
    if run_root.exists():
        assert not [p for p in run_root.iterdir()]
