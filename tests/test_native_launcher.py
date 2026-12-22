# -*- coding: utf-8 -*-
"""原生启动器测试（第 89 轮）。

`native/launcher/` 用几十 KB 的 C 外壳替代原先 7.9MB 的 PyInstaller onefile
启动器，功能与 launcher.py 等价（footer 校验 / 缓存复用 / 解压 / 拉起内层）。

这里分两层覆盖：

1. **构建约定**（不依赖编译器）：CMakeLists 的关键开关、build.py 的原生模式
   参数解析与工具链自检 —— 保证 CI 上 MSVC 路径与本机 gcc 路径都不会退化。
2. **端到端**（本机有 gcc 时）：真编译原生启动器 → 把载荷追到 exe 尾部 →
   跑起来验证首次解压 / 缓存命中（抹掉载荷仍能启动）/ 参数与退出码透传 /
   ADCDC_PROGRAM_DIR 注入 / zip-slip 防护 / 缓存目录设置。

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


def test_windows_cleanup_skips_dot_entries_and_uses_whitelist():
    """第 95 轮事故：Windows 的 FindFirstFileA 会枚举出 ".."，旧 cleanup_old
    没跳过 → remove_tree("...\\runtime\\..") 把整个分发目录（config.json /
    commands.json / launcher.log / 运行时缓存）删空。锁死两道防线：
      1) Windows cleanup_old 必须跳过 "." / ".."；
      2) cleanup_old / remove_tree 都只允许删缓存命名白名单内的目录。
    """
    c = (SRC / "launcher.c").read_text(encoding="utf-8")
    win_cleanup = c.split("static void cleanup_old", 1)[1].split("#else", 1)[0]
    assert 'strcmp(fd.cFileName, ".") == 0' in win_cleanup
    assert 'strcmp(fd.cFileName, "..") == 0' in win_cleanup
    assert "is_cache_entry_name(fd.cFileName)" in win_cleanup
    # remove_tree 入口必须有硬护栏，拒绝删除 "." / ".." 或非缓存目录
    rm = c.split("static void remove_tree(const char *path)", 1)[1]
    assert "is_cache_entry_name(base)" in rm
    assert '".."' in c and "is_cache_entry_name" in c


def test_launcher_c_protocol_constants_match_python():
    """C 与 Python 启动器的 on-disk 协议必须一致，否则互相读不懂对方缓存。"""
    c = (SRC / "launcher.c").read_text(encoding="utf-8")
    assert 'FOOTER_MAGIC "ADCDCPL1"' in c
    assert "#define FOOTER_SIZE 72" in c
    assert 'MANIFEST_NAME "payload.json"' in c
    assert 'MARKER_NAME ".payload.json"' in c
    assert 'ENV_PROGRAM_DIR "ADCDC_PROGRAM_DIR"' in c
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
    inner_body = inner_body or (
        b'#!/bin/sh\necho "PD=$ADCDC_PROGRAM_DIR"\necho "ARGS=$*"\nexit 7\n')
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


def _run(exe, cache, *args):
    env = os.environ.copy()
    env["ADCDC_CACHE_ROOT"] = str(cache)
    return subprocess.run([str(exe), *args], env=env, capture_output=True, text=True)


@gcc_required
def test_native_falls_back_to_program_dir_when_cache_and_temp_blocked(tmp_path):
    """第 91 轮现场：EDR 把默认缓存目录和 %TEMP% 全拦了 → 启动器必须自救。

    两个「不可用」位置用一个普通文件充当根：mkdir 到文件路径下必然
    ENOTDIR，连 root 权限都绕不过，比 chmod 只读目录更适合当闸门。
    预期：前两级失败落日志，最终解压到程序所在目录的 runtime/ 并成功拉起。
    """
    dist = tmp_path / "dist"
    launcher_bin = _compile_native(tmp_path)
    exe, _foot, _payload = _make_packaged_exe(dist, launcher_bin)

    blocked_cache = tmp_path / "blocked-cache"
    blocked_cache.write_text("not a dir")
    blocked_temp = tmp_path / "blocked-temp"
    blocked_temp.write_text("not a dir")

    env = os.environ.copy()
    env["ADCDC_CACHE_ROOT"] = str(blocked_cache)
    env["TMPDIR"] = str(blocked_temp)          # Linux 端临时目录降级走 TMPDIR
    env.pop("TEMP", None)
    env.pop("TMP", None)
    r = subprocess.run([str(exe)], env=env, capture_output=True, text=True)

    assert r.returncode == 7, r.stderr         # 程序目录自救成功，正常退出
    inners = list((dist / "runtime").rglob("app.sh"))
    assert len(inners) == 1                    # 运行环境落在程序所在目录
    log = (dist / "launcher.log").read_text(encoding="utf-8", errors="replace")
    assert "退回程序所在目录" in log            # 降级过程留下了取证日志


@gcc_required
def test_native_falls_back_when_launch_blocked_in_cache(tmp_path):
    """第 93 轮现场：缓存解压成功，但释放到缓存的 exe 被 EDR 拦截执行。

    必须明确区分「根本没拉起来」与「拉起来后退出了 code=1」：前者记录系统
    错误码并改试下一个运行位置（临时目录 / 程序目录），而不是打印误导性的
    「内层程序退出，code=1」。
    """
    launcher_bin = _compile_native(tmp_path)
    dist = tmp_path / "dist"
    exe, foot, _payload = _make_packaged_exe(dist, launcher_bin)

    # 预置一份「缓存命中」的假运行环境：marker 与 footer 完全匹配，但内层
    # 程序没有执行权限（execv 返回 EACCES），等价于被安全软件拦下执行。
    cache = tmp_path / "cache"
    vdir = cache / "{}-{}".format(foot["version"], foot["sha256"][:8])
    vdir.mkdir(parents=True)
    (vdir / pylauncher.MARKER_NAME).write_text(json.dumps({
        "version": foot["version"], "sha256": foot["sha256"], "exe": "app.sh",
    }), encoding="utf-8")
    broken_inner = vdir / "app.sh"
    broken_inner.write_text("#!/bin/sh\n", encoding="utf-8")
    broken_inner.chmod(0o644)

    # 临时目录也预置一份同样「拉不起来」的缓存：现场 EDR 往往成片拦执行。
    tmp_root = tmp_path / "temp" / pylauncher.APP_DIRNAME / "runtime"
    vdir2 = tmp_root / vdir.name
    vdir2.mkdir(parents=True)
    (vdir2 / pylauncher.MARKER_NAME).write_text(json.dumps({
        "version": foot["version"], "sha256": foot["sha256"], "exe": "app.sh",
    }), encoding="utf-8")
    broken_inner2 = vdir2 / "app.sh"
    broken_inner2.write_text("#!/bin/sh\n", encoding="utf-8")
    broken_inner2.chmod(0o644)

    env = os.environ.copy()
    env["ADCDC_CACHE_ROOT"] = str(cache)
    env["TMPDIR"] = str(tmp_path / "temp")
    env.pop("TEMP", None)
    env.pop("TMP", None)
    r = subprocess.run([str(exe)], env=env, capture_output=True, text=True)

    assert r.returncode == 7, r.stderr             # 改试程序目录后成功拉起
    assert "PD=" + str(dist) in r.stdout
    log = (dist / "launcher.log").read_text(encoding="utf-8", errors="replace")
    assert "拉起内层程序失败" in log
    assert "尝试下一运行位置" in log
    assert "内层程序退出，code=1" not in log         # 拉起失败不能被冒充成退出码
    inners = list((dist / "runtime").rglob("app.sh"))
    assert len(inners) == 1


@gcc_required
def test_native_first_run_extracts_and_launches(tmp_path):
    launcher_bin = _compile_native(tmp_path)
    exe, foot, _payload = _make_packaged_exe(tmp_path, launcher_bin)
    cache = tmp_path / "cache"
    r = _run(exe, cache, "arg1", "arg2")

    assert r.returncode == 7, r.stderr                 # 退出码透传
    assert "PD=" + str(tmp_path) in r.stdout           # 分发目录注入
    assert "ARGS=arg1 arg2" in r.stdout                # argv 透传
    # 缓存里真的解出了内层程序与嵌套资源
    inners = list(cache.rglob("app.sh"))
    assert len(inners) == 1
    assert inners[0].read_bytes().startswith(b"#!/bin/sh")
    assert (inners[0].parent / "_internal" / "data.bin").read_bytes() == b"PAYLOAD" * 300
    # marker 版本 / 指纹与 footer 一致
    marker = json.loads((inners[0].parent / pylauncher.MARKER_NAME).read_text())
    assert marker["version"] == foot["version"]
    assert marker["sha256"] == foot["sha256"]


@gcc_required
def test_native_cache_hit_survives_corrupted_payload(tmp_path):
    """抹掉 exe 尾部载荷仍能启动 —— 证明二次运行只读缓存、不碰载荷。"""
    launcher_bin = _compile_native(tmp_path)
    exe, foot, _payload = _make_packaged_exe(tmp_path, launcher_bin)
    cache = tmp_path / "cache"
    assert _run(exe, cache).returncode == 7            # 先填好缓存

    data = bytearray(exe.read_bytes())
    for i in range(foot["offset"], foot["offset"] + 64):
        data[i] = 0
    exe.write_bytes(bytes(data))

    r = _run(exe, cache, "again")
    assert r.returncode == 7
    assert "ARGS=again" in r.stdout


@gcc_required
def test_native_version_change_reextracts(tmp_path):
    launcher_bin = _compile_native(tmp_path)
    exe1, _f1, _p1 = _make_packaged_exe(tmp_path / "v1", launcher_bin, version="2026.1201.0100")
    cache = tmp_path / "cache"
    first = _run(exe1, cache)
    assert first.returncode == 7
    exe2, _f2, _p2 = _make_packaged_exe(tmp_path / "v2", launcher_bin, version="2026.1202.0200")
    second = _run(exe2, cache)
    assert second.returncode == 7
    # 新版本目录存在；旧版本按设计被 cleanup_old 清掉（只保留当前版本）
    dirs = [p.name for p in cache.iterdir() if p.is_dir()]
    assert any("2026.1202.0200" in d for d in dirs)
    assert not any("2026.1201.0100" in d for d in dirs)


@gcc_required
def test_native_cleanup_only_removes_cache_dirs(tmp_path):
    """第 95 轮：缓存根下的非缓存目录（用户放的重要文件等）绝不能被清理误删。"""
    launcher_bin = _compile_native(tmp_path)
    exe, _foot, _payload = _make_packaged_exe(tmp_path, launcher_bin)
    cache = tmp_path / "cache"
    assert _run(exe, cache).returncode == 7

    unrelated_dir = cache / "important"
    unrelated_dir.mkdir()
    (unrelated_dir / "keep.txt").write_text("do not delete", encoding="utf-8")
    unrelated_file = cache / "notes.txt"
    unrelated_file.write_text("keep me", encoding="utf-8")

    assert _run(exe, cache).returncode == 7         # 二次启动走 cleanup_old
    assert (unrelated_dir / "keep.txt").read_text(encoding="utf-8") == "do not delete"
    assert unrelated_file.read_text(encoding="utf-8") == "keep me"


@gcc_required
def test_native_rejects_zip_slip(tmp_path):
    """载荷里带 ../ 越界路径时拒绝解压（防 zip slip 写穿缓存目录）。"""
    launcher_bin = _compile_native(tmp_path)
    payload = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(pylauncher.MANIFEST_NAME,
                    json.dumps({"version": "2026.1218.1000", "exe": "app.sh"}))
        zf.writestr("app.sh", b"#!/bin/sh\nexit 7\n")
        zf.writestr("../escaped.txt", b"SHOULD NOT ESCAPE")
    exe = tmp_path / "APP"
    shutil.copy2(launcher_bin, exe)
    pylauncher.append_payload(exe, payload, "2026.1218.1000")
    cache = tmp_path / "cache"
    r = _run(exe, cache)

    # 越界文件绝不能写到缓存根之外
    assert not (tmp_path / "escaped.txt").exists()
    assert not (cache.parent / "escaped.txt").exists()
    # 内层程序仍可用（跳过坏条目，不因此整体失败）
    assert r.returncode == 7
