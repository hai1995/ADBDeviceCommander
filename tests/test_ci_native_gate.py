"""CI 发版链路守卫：确保 release / build 两个工作流都把 native 修复编进产物。

用户只从 GitHub Release 下载 exe、从不本地编译。同源录制的修复全在 C++
（native/adc_mf_sink.cpp），只有 CI 重新编译并嵌进包才生效。这些测试把
「编译 → 指纹自证 → 缺 dll 硬失败」三步锁进 YAML，任何一步被误删都会变红，
从配置层面根治「改了代码却没进产物、用户反复测到老错误」。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"


def _windows_job_block(name):
    """截出 windows job（含 native 编译与构建命令）那段，避免匹配到 test job。"""
    text = (WF / name).read_text(encoding="utf-8")
    return text[text.index("windows:"):]


def _assert_native_gate(name):
    block = _windows_job_block(name)
    # 1) 必须编译 native（cmake 配置 / build / install 三步）
    assert "cmake -S native -B native/build -A x64" in block, name
    assert "cmake --build native/build --config Release" in block, name
    assert "cmake --install native/build --prefix backend" in block, name
    # 2) 编译产物存在性检查
    assert "backend/adc_mf_sink.dll" in block, name
    # 3) 指纹自证闸门：DLL 指纹必须等于源码，防止旧 DLL 混进产物
    assert "tools/check_native_dll.py" in block, name
    # 4) 构建命令必须开 --require-native，缺 dll 直接失败不静默降级。
    #    第 94 轮起一次发版打两种形态：主包原生启动器（单文件）+ 目录版 onedir，
    #    两者都必须带 --require-native（缺 dll 时任一包都不能静默降级）。
    assert "python build.py --mode native-launcher --package --require-native" in block, name
    assert "python build.py --mode onedir --package --dist-suffix _onedir --require-native" in block, name
    assert "_fallback" not in block, name
    # 5) Release 附件必须同时包含两种形态（缺任一个都会导致发版步骤报错/用户少一种选择）；
    #    源码由 GitHub 自动生成的 Source code (zip) 提供，不再额外上传 build.py --zip 的源码包。
    assert "ADBDeviceCommander_v${ver}_win64.zip" in block, name
    assert "ADBDeviceCommander_v${ver}_win64_onedir.zip" in block, name
    assert "ADBDeviceCommander_v${ver}.zip" not in block, name
    assert "--package --zip" not in block, name


def test_release_workflow_native_gate():
    _assert_native_gate("release.yml")


def test_build_workflow_native_gate():
    _assert_native_gate("build.yml")


def test_check_native_dll_script_exists():
    """守卫脚本本身必须在仓库里，且是纯标准库实现（CI 无需额外依赖）。"""
    p = ROOT / "tools" / "check_native_dll.py"
    assert p.is_file()
    src = p.read_text(encoding="utf-8")
    assert "ctypes" in src and "kBuildId" in src and "adc_build_id" in src


def test_build_py_has_require_native_flag():
    """build.py 必须定义 --require-native 开关及失败码。"""
    src = (ROOT / "build.py").read_text(encoding="utf-8")
    assert '"--require-native"' in src
    assert "return 7" in src


def test_readme_build_id_matches_cpp_source():
    """native/README.md 里的构建指纹必须与 cpp 的 kBuildId 一致。

    CI 的 check_native_dll.py 只校验「DLL 指纹 == cpp 源码指纹」，不校验 README。
    README 里手写的指纹（如 mf-20261124-drain-v34）在 v37/v38 升级 cpp 指纹后
    长期未同步，真机核对日志时会对「文档说 v34、日志显示 v38」而困惑。本守卫
    把文档指纹也纳入一致性检查，杜绝此类漂移。
    """
    import re

    cpp = (ROOT / "native" / "adc_mf_sink.cpp").read_text(encoding="utf-8")
    m = re.search(r'\bkBuildId\b\s*=\s*"([^"]+)"', cpp)
    assert m, "cpp 里解析不到 kBuildId"
    src_id = m.group(1)

    readme = (ROOT / "native" / "README.md").read_text(encoding="utf-8")
    # 文档里以反引号包裹的指纹串（可能有多处，均须与源码一致）
    ids = re.findall(r"`(mf-[0-9a-z-]+)`", readme)
    assert ids, "README 里解析不到构建指纹"
    assert all(i == src_id for i in ids), (
        f"README 指纹 {ids} 与 cpp 源码 {src_id} 不一致"
    )
