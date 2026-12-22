"""build.py（PyInstaller 打包脚本）的单元测试。

只测「参数构造 / 资源自检 / 产物目录推断 / 分发清理」这些纯逻辑，不真的跑 PyInstaller。
"""
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import build  # noqa: E402


@pytest.fixture(autouse=True)
def _skip_pyinstaller_version_gate(monkeypatch):
    """放行「两段式需要 PyInstaller ≥ 6」的版本闸门。

    CI 的 Python 测试作业只装 pytest（不装 PyInstaller），而这里不少用例会直接
    调用 build.main() 验证 CLI 行为；真正的打包在专用的 Windows 作业里跑，版本
    闸门那边由 requirements.txt 的 >=6 保证。其余打包步骤本来就都被 monkeypatch
    桩住了。
    """
    monkeypatch.setattr(build, "check_launcher_pyinstaller", lambda: None)


def _args(**kw):
    """构造一个 argparse 命名空间（只含 pyinstaller_args 用到的字段）。"""
    base = dict(mode="onedir", console=False, clean=True,
                dist_dir=Path("dist"), work_dir=Path("build"), log_level="WARN",
                with_numpy=False)
    base.update(kw)
    return type("Args", (), base)()


def test_onedir_args_are_onedir_windowed_with_icon():
    """_args() 的 onedir 组合：目录模式 + 无控制台 + 图标。"""
    args = build.pyinstaller_args(_args())
    assert "--onedir" in args
    assert "--onefile" not in args
    assert "--windowed" in args
    assert "--clean" in args
    assert "--noconfirm" in args
    assert args[args.index("--name") + 1] == build.APP_NAME
    assert "--icon" in args


def test_console_mode_drops_windowed():
    args = build.pyinstaller_args(_args(console=True))
    assert "--console" not in args          # 不加 --windowed 即等价控制台模式
    assert "--windowed" not in args


def test_onedir_mode():
    args = build.pyinstaller_args(_args(mode="onedir", clean=False))
    assert "--onedir" in args
    assert "--onefile" not in args
    assert "--clean" not in args


@pytest.mark.parametrize("src,dst", build.BUNDLED_DATA)
def test_every_bundled_data_is_passed(src, dst):
    """frontend 必须进包——旧 bat 漏了它，打包后窗口会空白（回归锁定）。"""
    # 必须传绝对路径：相对路径会被 PyInstaller 按 spec 目录（build/）解析而找不到
    sep = ";" if sys.platform.startswith("win") else ":"
    assert "%s%s%s" % (ROOT / src, sep, dst) in build.pyinstaller_args(_args())


def test_excludes_and_paths():
    args = build.pyinstaller_args(_args(dist_dir=Path("out"), work_dir=Path("tmp")))
    for mod in build.EXCLUDE_MODULES:
        assert mod in args
    # 先打到 build/ 下的暂存区，再由脚本拷进 dist/：避免 PyInstaller 删除旧 exe 失败
    assert Path(args[args.index("--distpath") + 1]).name == "dist_stage"
    assert Path(args[args.index("--workpath") + 1]).name == "tmp"
    # .spec 落在 work_dir，不污染工程根
    assert Path(args[args.index("--specpath") + 1]).name == "tmp"
    assert args[-1] == str(ROOT / build.ENTRY)


def test_numpy_is_excluded_by_default():
    """默认**不打** numpy：单文件模式每次启动都要解压整包，numpy 的
    ~40MB / 1184 个文件直接变成解压耗时与杀毒扫描次数。

    numpy 在 requirements.txt 里本就标着「可选」，缺它时 core/clipboard.py
    自动回退纯 Python，结果逐字节一致（tests/test_core_clipboard.py 有对拍）。
    实测（Linux + PyInstaller 6）：带 numpy 68.7MB，不带 54.2MB（-21%）。
    """
    args = build.pyinstaller_args(_args())
    for mod in build.OPTIONAL_EXCLUDE_MODULES:
        assert mod in args, "%s 应默认排除" % mod


def test_with_numpy_flag_keeps_numpy_in_bundle():
    """--with-numpy：想要截图写剪贴板时的向量化加速就显式带上它。"""
    args = build.pyinstaller_args(_args(with_numpy=True))
    for mod in build.OPTIONAL_EXCLUDE_MODULES:
        assert mod not in args, "%s 在 --with-numpy 下不该被排除" % mod


def test_cli_with_numpy_flag_is_accepted(monkeypatch):
    """命令行开关真的能传到 pyinstaller_args（文档里写了就得能用）。"""
    seen = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: seen.append(args) or (0, ""))
    assert build.main(["--dry-run", "--no-deps", "--with-numpy"]) == 0
    assert seen and "numpy" not in seen[0], seen


def test_publish_from_stage_copies_exe(tmp_path):
    """暂存区产物被拷进 dist（覆盖写，不删旧文件 → 重复打包始终可用）。"""
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "app.exe").write_bytes(b"MZ")
    dist = tmp_path / "dist"
    dist.mkdir()
    old = dist / "app.exe"
    old.write_bytes(b"OLD")            # 旧产物：不应被删除，只被覆盖

    exe = build.publish_from_stage(stage, dist, old, "onefile")
    assert exe == old
    assert old.read_bytes() == b"MZ", "旧 exe 应被新产物覆盖"


def test_publish_from_stage_missing_product(tmp_path):
    assert build.publish_from_stage(tmp_path / "nope", tmp_path / "dist",
                                    tmp_path / "dist" / "app.exe", "onefile") is None


def test_stage_dir_is_under_work_dir():
    assert build.stage_dir(Path("build")) == Path("build").resolve() / "dist_stage"


def test_real_project_sources_are_complete():
    """真实工程下入口与全部「需提交」数据文件都必须存在。

    commands.json / config.json 是用户使用后才产生的个人数据（刻意不进 git，
    也刻意不进 BUNDLED_DATA），干净检出里本就允许缺失；这里只校验其余资源齐全。
    """
    assert build.check_sources() == []


def test_check_sources_reports_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "ROOT", tmp_path)
    (tmp_path / build.ENTRY).write_text("print(1)", encoding="utf-8")
    expected = [src for src, _ in build.BUNDLED_DATA] + build.REQUIRED_ASSETS
    assert build.check_sources() == expected


def test_echarts_vendor_present_and_bundled():
    """报告内联的 ECharts 必须在仓库里，且随 frontend 目录整体进包。"""
    assert (build.ROOT / "frontend/vendor/echarts.min.js").is_file()
    assert any(src == "frontend" for src, _ in build.BUNDLED_DATA)


def test_exe_dir_differs_by_mode():
    dist = Path("dist")
    assert build.exe_dir(dist, "onefile") == dist
    assert build.exe_dir(dist, "onedir") == dist / build.APP_NAME


# ---------------------------------------------------------------------------
# 分发清理（复发防护：node_modules / __pycache__ 不进源码分发包）
# ---------------------------------------------------------------------------
def test_app_version_reads_from_source(tmp_path):
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "constants.py").write_text(
        '# -*- coding: utf-8 -*-\nVERSION = "2026.1013.2244"\n', encoding="utf-8")
    assert build.app_version(tmp_path) == "2026.1013.2244"


def test_app_version_falls_back_to_dev(tmp_path):
    assert build.app_version(tmp_path) == "dev"


def test_clean_junk_removes_caches_but_keeps_node_modules(tmp_path):
    (tmp_path / "backend" / "__pycache__").mkdir(parents=True)
    (tmp_path / "backend" / "__pycache__" / "x.pyc").write_bytes(b"x")
    (tmp_path / "core" / "__pycache__").mkdir(parents=True)
    (tmp_path / ".pytest_cache").mkdir()
    (tmp_path / "backend" / "keep.py").write_text("print(1)")
    node = tmp_path / "tests" / "frontend" / "node_modules"
    node.mkdir(parents=True)

    removed = build.clean_junk(tmp_path)

    assert not (tmp_path / "backend" / "__pycache__").exists()
    assert not (tmp_path / "core" / "__pycache__").exists()
    assert not (tmp_path / ".pytest_cache").exists()
    assert (tmp_path / "backend" / "keep.py").exists()
    # node_modules 是前端测试依赖：清缓存不能顺手把它删了（删了要重装）
    assert node.is_dir()
    assert len(removed) == 3


def test_source_zip_excludes_junk(tmp_path):
    root = tmp_path / "proj"
    (root / "backend").mkdir(parents=True)
    (root / "backend" / "a.py").write_text("print(1)")
    (root / "backend" / "__pycache__").mkdir()
    (root / "backend" / "__pycache__" / "a.pyc").write_bytes(b"x")
    nm = root / "tests" / "frontend" / "node_modules" / "jsdom"
    nm.mkdir(parents=True)
    (nm / "big.js").write_text("x" * 4096)
    (root / "settings.json").write_text('{"save_dir": "D:\\\\BUG"}')
    (root / "config.json").write_text('{"save_dir": "D:\\\\BUG2"}')
    (root / "core").mkdir()
    (root / "core" / "constants.py").write_text(
        'VERSION = "2026.1013.2244"\n', encoding="utf-8")

    zp = build.make_source_zip(root, tmp_path / "dist")

    assert zp is not None and zp.exists()
    assert zp.name == "ADBDeviceCommander_v2026.1013.2244.zip"
    names = zipfile.ZipFile(zp).namelist()
    top = zp.stem + "/"
    assert top + "backend/a.py" in names
    assert top + "core/constants.py" in names
    for bad in ("backend/__pycache__/a.pyc",
                "tests/frontend/node_modules/jsdom/big.js",
                "settings.json",
                "config.json"):
        # 必须带上顶层目录前缀再比：包内条目都是 `顶层目录/相对路径`，
        # 拿裸相对路径去断言 `not in names` 会**永远通过**（旧写法就是这样，
        # 四条断言全部形同虚设——node_modules 真进来了也照样绿）。
        assert top + bad not in names, "分发包不应包含 %s" % bad
    # 所有条目都挂在同一个顶层目录下：解压不会散落一地，
    # 顶层也没有 index.html（否则云端导入会把它当网页包解包成空壳页面）
    assert all(n.startswith(top) for n in names), names
    assert "index.html" not in names


def test_source_zip_excludes_build_outputs_and_crash_logs(tmp_path):
    """源码分包必须同时挡掉「自定义产物目录 / exe / 崩溃日志」。

    回归：目录排除只按名字匹配（dist / build），`--dist-dir release` 时整个产物目录
    会被整棵遍历，把 20~35MB 的 exe 当成「源码」打进去；`crash_<时间戳>.log`
    （含完整 traceback、本机路径、设备序列号）也没有排除规则。
    """
    root = tmp_path / "proj"
    root.mkdir()
    (root / "main.py").write_text("print(1)", encoding="utf-8")
    (root / "core").mkdir()
    (root / "core" / "constants.py").write_text(
        'VERSION = "2026.1013.2244"\n', encoding="utf-8")
    # 自定义产物目录（名字不是 dist/build）
    out = root / "release"
    out.mkdir()
    (out / "ADB设备指令台.exe").write_bytes(b"MZ" + b"\x00" * 4096)
    # 工程根下的崩溃日志
    (root / "crash_20261014_210600.log").write_text("Traceback ...", encoding="utf-8")

    zp = build.make_source_zip(root, out)

    names = zipfile.ZipFile(zp).namelist()
    top = zp.stem + "/"
    assert top + "main.py" in names
    assert not any(n.endswith(".exe") for n in names), names
    assert not any((top + "release/") in n for n in names), \
        "自定义产物目录不该进源码包：%r" % names
    assert not any("crash_" in n for n in names), \
        "崩溃日志不该进源码包：%r" % names


def test_source_zip_excludes_archived_docs(tmp_path):
    """归档的历史文档（docs/archive）只留在仓库内，不进源码分发包。

    第 76 轮把 FIX_NOTES / AUDIT_CHECKLIST 的旧轮次搬到 docs/archive（~810KB），
    源码包是发给外部看代码的，带上历史归档只会平白膨胀。
    """
    root = tmp_path / "proj"
    root.mkdir()
    (root / "main.py").write_text("print(1)", encoding="utf-8")
    (root / "core").mkdir()
    (root / "core" / "constants.py").write_text(
        'VERSION = "2026.1013.2244"\n', encoding="utf-8")
    arch = root / "docs" / "archive"
    arch.mkdir(parents=True)
    (arch / "FIX_NOTES-rounds-02-55.md").write_text("# 历史", encoding="utf-8")
    (root / "docs" / "README.md").write_text("# 文档", encoding="utf-8")

    zp = build.make_source_zip(root, tmp_path / "dist")
    names = zipfile.ZipFile(zp).namelist()
    top = zp.stem + "/"
    assert not any("docs/archive/" in n for n in names), \
        "归档的历史文档不该进源码包：%r" % names
    assert top + "docs/README.md" in names, "docs 其它内容仍应随源码分发"


def test_real_source_zip_is_lean(tmp_path):
    """真实工程打源码包：必须排除 node_modules/__pycache__，且总体积受控。"""
    zp = build.make_source_zip(build.ROOT, tmp_path)
    names = zipfile.ZipFile(zp).namelist()
    top = zp.stem + "/"
    assert names, "源码包不能为空"
    assert top + "main.py" in names
    assert top + "frontend/index.html" in names, "界面文件必须随源码分发"
    assert not any("__pycache__" in n for n in names)
    assert not any("node_modules" in n for n in names)
    # 开发期上传的截图 / 临时素材（.uploads/ 常有数 MB）不得混进分发包
    assert not any(n.startswith(top + "/.uploads/") for n in names), \
        ".uploads（开发期截图）不得随源码分发"
    assert not any(n.endswith(".pyc") for n in names)
    # 同上：这里必须带 top 前缀，否则断言恒真
    assert top + "settings.json" not in names, "个人运行配置不进分发包"
    assert top + "config.json" not in names, "个人运行配置不进分发包"
    assert top + ".git-credential" not in names, \
        "推送凭证（token 明文）绝不能随分发包发出去"
    assert all(n.startswith(top) for n in names), \
        "所有条目必须挂在同一个顶层目录下：%r" % names[:5]
    size_kb = zp.stat().st_size / 1024
    # 体积上限只用来兜「误把 node_modules（~26MB）/ 产物目录打进来」这类事故，
    # 不是给源码本身定预算。原先卡在 1MB：随着测试与文档自然增长（本轮新增
    # 几个回归用例就把它顶到了 1027KB），这条断言开始每天误报，而真正的信号
    # （node_modules 一旦混入至少 20MB）根本不需要这么细的阈值才看得出来。
    assert size_kb < 4096, ("源码分发包异常膨胀（%.1f KB）：先确认 node_modules / "
                            "dist / 构建产物有没有被打进去" % size_kb)


# ---------------------------------------------------------------------------
# cryptography 排除（修复 Windows 打包 SubprocessDiedError）
# ---------------------------------------------------------------------------
def test_cryptography_is_excluded_from_pyinstaller():
    """cryptography 必须被 --exclude-module 排除。

    背景：pywebview 只在 ssl=True 时 import 它，但 PyInstaller 静态分析仍会把
    它拖进依赖图并执行其 hook 的 collect_submodules——隔离子进程在个别 Windows
    环境以堆损坏（0xC0000374）崩溃，整个打包失败（回归锁定）。
    """
    args = build.pyinstaller_args(_args())
    assert "cryptography" in build.EXCLUDE_MODULES
    idx = args.index("cryptography")
    assert idx > 0 and args[idx - 1] == "--exclude-module"


def test_project_source_never_imports_cryptography():
    """安全网：项目自身代码不 import cryptography，排除它才是安全的。

    pywebview 的函数级 import 在 site-packages 里、不受影响；这里用 AST 精确
    解析工程源码里的 import 语句（注释 / 字符串里的字样不算）。一旦将来项目
    真的需要 cryptography，本测试失败，提醒先从 EXCLUDE_MODULES 移除排除项，
    否则打出的 exe 运行时会 ImportError。
    """
    import ast
    # 只扫「工程自身」的源码：虚拟环境 / node_modules / 构建产物里全是第三方
    # 模块——.venv 就放在工程根目录下时，site-packages 里的 cryptography hook
    # 会被一并扫到，测试将永远失败（与工程代码无关）。排除目录与
    # build.SOURCE_ZIP_EXCLUDE_DIRS 保持一致。
    skip_dirs = {"__pycache__", "tests", ".venv", "venv", "site-packages",
                 "node_modules", "build", "dist", ".git", ".pytest_cache"}
    srcs = [p for p in sorted(build.ROOT.glob("**/*.py"))
            if not (set(p.parts) & skip_dirs)]
    assert srcs, "未找到工程源码"
    for p in srcs:
        if "__pycache__" in p.parts or "tests" in p.parts:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for n in names:
                assert n.split(".")[0] != "cryptography", \
                    "%s import 了 cryptography，须先从 EXCLUDE_MODULES 移除排除" % p


def test_webview_start_never_uses_ssl():
    """pywebview 的 SSL 模式才会用到 cryptography；本项目不启用。"""
    main_py = (build.ROOT / build.ENTRY).read_text(encoding="utf-8")
    assert "ssl=True" not in main_py, "启用了 SSL 模式就必须把 cryptography 加回依赖"


# ---------------------------------------------------------------------------
# 命令行开关：文档里写过的写法必须真的可用
# ---------------------------------------------------------------------------
def test_default_mode_is_onefile(monkeypatch):
    """默认必须是**单文件 onefile**（分发件只有一个 exe，双击即用）。

    历史教训：
    * 曾经默认 onedir（目录 + _internal/）—— 分发件要拷整个文件夹，且从网上
      下载解压后每个 DLL 都带 Zone.Identifier，.NET 的 CAS 加载器**拒绝加载**
      托管 DLL（WebView2 的 Microsoft.Web.WebView2.Core.dll），程序直接崩。
    * 曾经默认 onefile 但整包含 numpy（68.7MB）—— 每次启动解压整包，用户实报
      「启动二十多秒」。
    * 有一版默认改成两段式（启动器 + 尾部载荷）—— 启动确实快了，但用户现场
      双击无反应、体积还 +8MB（很可能是企业 EDR 拦了「释放 exe 到 LOCALAPPDATA
      再执行」），现已降级为 --launcher 可选实验（见 FIX_NOTES 第 63 轮）。
    """
    seen = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: seen.append(args) or (0, ""))
    assert build.main(["--dry-run", "--no-deps"]) == 0
    assert len(seen) == 1, seen
    assert "--onefile" in seen[0]
    assert "--onedir" not in seen[0]


def test_launcher_flag_builds_two_stage(monkeypatch):
    """`--launcher`：先 onedir 载荷，再**原生启动器**（第89轮，cmake 而非 PyInstaller）。"""
    seen = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "check_native_launcher_toolchain", lambda: None)
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: seen.append(args) or (0, ""))
    # --dry-run 下原生启动器不真正调 cmake，载荷仍走一次 PyInstaller
    assert build.main(["--launcher", "--dry-run", "--no-deps"]) == 0
    assert len(seen) == 1, seen                    # 只有载荷这一次 onedir 打包
    payload_args = seen[0]
    assert "--onedir" in payload_args and "--add-data" in payload_args


def test_py_launcher_flag_is_old_python_shell(monkeypatch):
    """`--py-launcher` 保留旧的 PyInstaller 两段式（体积小但 +8MB，实验）。"""
    seen = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "check_launcher_pyinstaller", lambda: None)
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: seen.append(args) or (0, ""))
    assert build.main(["--py-launcher", "--dry-run", "--no-deps"]) == 0
    assert len(seen) == 2, seen
    payload_args, launcher_args = seen
    assert "--onedir" in payload_args and "--add-data" in payload_args
    assert "--onefile" in launcher_args and "--add-data" not in launcher_args
    assert str(build.ROOT / "launcher.py") in launcher_args


def test_documented_onedir_flag_is_accepted(monkeypatch):
    """`python build.py --onedir` 必须能跑。

    回归：build.py 头部说明与 README 一直写 `--onedir`，但实际只存在
    `--mode {onefile,onedir}` —— 照文档执行会立刻 `unrecognized arguments` 退出码 2，
    而这正是文档推荐用来「排查缺文件」的模式。
    """
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "run_pyinstaller", lambda args, dry: (0, ""))
    assert build.main(["--onedir", "--dry-run", "--no-deps"]) == 0
    assert build.main(["--onefile", "--dry-run", "--no-deps"]) == 0
    assert build.main(["--mode", "onedir", "--dry-run", "--no-deps"]) == 0


def test_bump_failure_reports_chinese_instead_of_traceback(monkeypatch, capsys):
    """`--bump` 在版本号工具报错时给出中文原因，而不是 CalledProcessError 堆栈。"""
    import subprocess as sp

    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "run_pyinstaller", lambda args, dry: (0, ""))

    def boom(cmd):
        raise sp.CalledProcessError(2, cmd)

    monkeypatch.setattr(build.subprocess, "check_call", boom)
    rc = build.main(["--bump", "--no-deps"])
    assert rc == 4, "版本号递增失败应返回专用退出码，实际 %r" % rc
    err = capsys.readouterr().err
    assert "版本号递增失败" in err
    assert "VERSION" in err


# ---------------------------------------------------------------------------
# Windows 构建产物被占用：预检 + 失败定性（用户实报的打包崩溃回归）
#    旧行为：暂存 exe 被占用时 PyInstaller 白跑几分钟，收尾步骤
#   set_exe_build_timestamp 抛 PermissionError，用户看到一段英文 traceback。
# ---------------------------------------------------------------------------
def test_file_locked_detects_occupied_file(tmp_path, monkeypatch):
    """被占用的文件（打不开读写）必须被认出；普通文件不误报。"""
    locked = tmp_path / "locked.exe"
    locked.write_bytes(b"MZ")
    free = tmp_path / "free.exe"
    free.write_bytes(b"MZ")
    real_open = open

    def fake_open(p, *a, **kw):
        if str(p) == str(locked):
            raise PermissionError(13, "Permission denied")
        return real_open(p, *a, **kw)

    monkeypatch.setattr("builtins.open", fake_open)
    assert build._file_locked(locked) is True
    assert build._file_locked(free) is False
    assert build._file_locked(tmp_path / "not-exist.exe") is False


class _FakeStdout:
    def __init__(self, lines):
        self._it = iter(lines)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._it)

    def close(self):
        pass


class _FakePopen:
    def __init__(self, lines, rc):
        self.stdout = _FakeStdout(lines)
        self._rc = rc

    def wait(self):
        return self._rc


def test_run_pyinstaller_echoes_live_and_returns_log(monkeypatch, capsys):
    """输出必须实时回显（旧版观感），同时缓存全文供失败诊断。"""
    monkeypatch.setattr(build.subprocess, "Popen",
                        lambda cmd, **kw: _FakePopen(["building...\n", "done\n"], 0))
    rc, log = build.run_pyinstaller(["--onefile"], False)
    assert rc == 0
    assert "building..." in log and "done" in log
    out = capsys.readouterr().out
    assert "building..." in out and "done" in out, "输出必须实时回显"
    assert "[3/4]" in out


def test_run_pyinstaller_dry_run_returns_empty_log():
    rc, log = build.run_pyinstaller(["--onefile"], True)
    assert (rc, log) == (0, "")


def test_diagnose_tolerable_when_only_timestamp_fails_but_exe_complete(tmp_path):
    """时间戳补丁失败 + exe 完整落盘 → 容忍（继续发布，时间戳不影响运行）。

    这正是用户实报的崩溃：PermissionError: '...dist_stage\\ADB设备指令台.exe'
    → RuntimeError: Execution of 'set_exe_build_timestamp' failed。
    """
    staged = tmp_path / "dist_stage" / "ADB设备指令台.exe"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"MZ" * (2 * 1024 * 1024))       # 2MB，超过下限
    log = ("... PermissionError: [Errno 13] Permission denied: %s\n"
           "RuntimeError: Execution of 'set_exe_build_timestamp' failed "
           "- no more attempts left!\n" % staged)
    verdict, why = build.diagnose_build_failure(log, staged)
    assert verdict == "tolerable"
    assert "时间戳" in why


def test_diagnose_locked_when_timestamp_fails_without_product(tmp_path):
    """同类占用但没拿到完整产物 → 判 locked，提示先解锁再重跑。"""
    staged = tmp_path / "dist_stage" / "ADB设备指令台.exe"
    log = "RuntimeError: Execution of 'set_exe_build_timestamp' failed - no more attempts left!\n"
    verdict, why = build.diagnose_build_failure(log, staged)
    assert verdict == "locked"
    assert "任务管理器" in why and "杀毒" in why


def test_diagnose_fatal_for_unrelated_errors():
    verdict, why = build.diagnose_build_failure("ModuleNotFoundError: No module named 'x'\n",
                                                Path("no-such.exe"))
    assert verdict == "fatal"
    assert why == ""


def test_preflight_aborts_with_chinese_hint_when_stage_exe_locked(monkeypatch, capsys):
    """主流程：暂存 exe 被占用时提前退出（退出码 5），根本不启动 PyInstaller。"""
    called = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "_file_locked", lambda p: True)
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: called.append(args) or (0, ""))
    rc = build.main(["--no-deps", "--work-dir", "build", "--dist-dir", "dist"])
    assert rc == 5, "占用预检应返回专用退出码，实际 %r" % rc
    assert called == [], "预检失败时不应启动 PyInstaller"
    err = capsys.readouterr().err
    assert "被占用" in err and "任务管理器" in err


def test_preflight_checks_mode_specific_stage_path(monkeypatch, tmp_path):
    """占用预检要查**当前模式**的暂存 exe。

    目录模式的产物在 dist_stage/<APP_NAME>/ 下，还按 onefile 的根路径去查，
    等于永远查不到、白跑一趟 PyInstaller 才在收尾时报占用。
    """
    seen = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "_file_locked",
                        lambda p: seen.append(p) or True)
    rc = build.main(["--no-deps", "--work-dir", str(tmp_path / "build"),
                     "--dist-dir", str(tmp_path / "dist")])
    assert rc == 5
    # 默认是单文件模式：产物直接落在 dist_stage/ 下（不再有 <APP_NAME>/ 一层）
    assert seen and seen[0].parent.name == "dist_stage", seen

    # 目录模式则要查 dist_stage/<APP_NAME>/ 下的那个
    seen.clear()
    rc = build.main(["--onedir", "--no-deps",
                     "--work-dir", str(tmp_path / "build"),
                     "--dist-dir", str(tmp_path / "dist")])
    assert rc == 5
    assert seen and seen[0].parent.name == build.APP_NAME, seen


def test_tolerable_timestamp_failure_still_publishes(tmp_path, monkeypatch, capsys):
    """主流程：时间戳失败但 exe 完整 → 打警告后继续走发布（不返回失败码）。"""
    exe_name = build.APP_NAME + (".exe" if os.name == "nt" else "")
    staged = tmp_path / "build" / "dist_stage"
    staged.mkdir(parents=True)
    (staged / exe_name).write_bytes(b"MZ" * (2 * 1024 * 1024))   # 4MB，过体积下限
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "_file_locked", lambda p: False)
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: (1, "Execution of 'set_exe_build_timestamp' failed - no more attempts left!\n"))
    rc = build.main(["--onefile", "--no-deps",
                     "--work-dir", str(tmp_path / "build"),
                     "--dist-dir", str(tmp_path / "dist")])
    assert rc == 0, "时间戳失败但产物完整时应按成功继续，实际 %r" % rc
    out = capsys.readouterr().out
    assert "警告" in out and "时间戳" in out
    assert (tmp_path / "dist" / exe_name).exists(), "产物应已发布到 dist"


def test_publish_from_stage_lock_error_is_actionable(tmp_path, monkeypatch, capsys):
    """拷入 dist 时目标被占用 → 错误信息带「退出运行中的程序」的人话提示。"""
    import shutil as sh

    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "app.exe").write_bytes(b"MZ")
    dist = tmp_path / "dist"
    dist.mkdir()
    old = dist / "app.exe"
    old.write_bytes(b"OLD")

    def locked_copy(src, dst):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(sh, "copy2", locked_copy)
    assert build.publish_from_stage(stage, dist, old, "onefile") is None
    err = capsys.readouterr().err
    assert "占用" in err and "退出正在运行" in err


# ---------------------------------------------------------------------------
# 分发产物内容：dist 目录只含 exe 本体（config.json / commands.json / assets
# 都是用户个人数据 / 非必需资源，刻意不随版本分发，避免覆盖用户已有设置；
# 使用说明已移入程序内关于页，不再以独立文件形式随包分发）
# ---------------------------------------------------------------------------
def test_config_json_is_not_bundled_inside_exe():
    """config.json 只放 exe 同目录，绝不进 BUNDLED_DATA / SIDE_FILES。

    打进 exe 内部会让 resource_path() 在同目录文件缺失时回退到 _MEIPASS
    临时目录——save_prefs 写进去「重启即丢」，且毫无报错（最坏的 bug 形态）。
    """
    bundled = [src for src, _ in build.BUNDLED_DATA]
    assert "config.json" not in bundled
    assert "config.json" not in build.SIDE_FILES


def test_personal_data_and_assets_are_not_bundled():
    """commands.json / config.json / assets 都不应进 BUNDLED_DATA 或 SIDE_FILES /
    SIDE_DIRS：它们是用户个人数据 / 非必需资源，随版本分发会覆盖用户已有设置
    或白胖包体（回归锁定 `dist/` 只含 exe 本体）。"""
    bundled = [src for src, _ in build.BUNDLED_DATA]
    for name in ("commands.json", "config.json", "assets"):
        assert name not in bundled, "%s 不应进 BUNDLED_DATA" % name
        assert name not in build.SIDE_FILES, "%s 不应进 SIDE_FILES" % name
        assert name not in build.SIDE_DIRS, "%s 不应进 SIDE_DIRS" % name


def test_main_publishes_only_exe(monkeypatch, tmp_path):
    """主流程：产物目录只含 exe 本体；不自带 config.json /
    commands.json / assets / 使用说明文本（已移入程序内关于页；前者是
    用户使用后才产生的个人数据 / 非必需资源，随版本分发会覆盖用户已有的命令库
    与设置，或白胖包体）。"""
    exe_name = build.APP_NAME + (".exe" if os.name == "nt" else "")
    staged = tmp_path / "build" / "dist_stage"
    staged.mkdir(parents=True)
    (staged / exe_name).write_bytes(b"MZ" * (2 * 1024 * 1024))
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "_file_locked", lambda p: False)
    monkeypatch.setattr(build, "run_pyinstaller", lambda args, dry: (0, ""))
    rc = build.main(["--onefile", "--no-deps",
                     "--work-dir", str(tmp_path / "build"),
                     "--dist-dir", str(tmp_path / "dist")])
    assert rc == 0
    dist = tmp_path / "dist"
    assert (dist / exe_name).exists(), "exe 必须存在"
    assert not (dist / "USER_MANUAL.txt").exists(), "使用说明已移入程序内，不再随包分发"
    # 刻意不随版本分发：避免覆盖用户已有的个人数据
    assert not (dist / "config.json").exists(), "config.json 不应随版本分发"
    assert not (dist / "commands.json").exists(), "commands.json 不应随版本分发"
    assert not (dist / "assets").exists(), "assets/ 不再随版本分发"


def test_main_preserves_existing_user_data(monkeypatch, tmp_path):
    """主流程：dist/ 里用户已有的 config.json / commands.json 不被删除或覆盖。"""
    exe_name = build.APP_NAME + (".exe" if os.name == "nt" else "")
    staged = tmp_path / "build" / "dist_stage"
    staged.mkdir(parents=True)
    (staged / exe_name).write_bytes(b"MZ" * (2 * 1024 * 1024))
    dist = tmp_path / "dist"
    dist.mkdir(parents=True)
    (dist / "config.json").write_text('{"save_dir": "D:\\\\kept"}', encoding="utf-8")
    (dist / "commands.json").write_text('[{"id": "mine"}]', encoding="utf-8")
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "_file_locked", lambda p: False)
    monkeypatch.setattr(build, "run_pyinstaller", lambda args, dry: (0, ""))
    rc = build.main(["--onefile", "--no-deps",
                     "--work-dir", str(tmp_path / "build"),
                     "--dist-dir", str(dist)])
    assert rc == 0
    # 用户的个人数据原样保留（构建脚本既不删也不改）
    data = json.loads((dist / "config.json").read_text(encoding="utf-8"))
    assert data == {"save_dir": "D:\\kept"}
    assert json.loads((dist / "commands.json").read_text(encoding="utf-8")) == \
        [{"id": "mine"}]


# ---------------------------------------------------------------------------
# 分发件（--package）：给「只想用」的同事的那个 zip
# ---------------------------------------------------------------------------
def _fake_dist(tmp_path, version="2026.1103.1200", with_exe=True):
    """造一个「dist/ 已经打完」的目录：只有 exe 本体（无随包外发文件）。"""
    root = tmp_path / "proj"
    (root / "core").mkdir(parents=True)
    (root / "core" / "constants.py").write_text(
        'VERSION = "%s"\n' % version, encoding="utf-8")
    dist = tmp_path / "dist"
    dist.mkdir(parents=True)
    if with_exe:
        (dist / (build.APP_NAME + (".exe" if os.name == "nt" else ""))).write_bytes(b"MZ")
    for rel in build.SIDE_FILES:
        (dist / rel).write_text("x", encoding="utf-8")
    return root, dist


def test_win_package_contains_only_exe(tmp_path):
    root, dist = _fake_dist(tmp_path)
    zp = build.make_win_package(dist, tmp_path / "out", root=root)
    assert zp.exists()
    assert zp.name == "ADBDeviceCommander_v2026.1103.1200_win64.zip"
    names = zipfile.ZipFile(zp).namelist()
    top = zp.stem + "/"
    assert top + (build.APP_NAME + (".exe" if os.name == "nt" else "")) in names
    # 分发件只含 exe 本体；commands.json / config.json / assets / 使用说明文本
    # 都不应进包（使用说明已移入程序内；其余是用户个人数据 / 非必需资源，
    # 随版本分发会覆盖同事已有的设置），逐个盯着
    for rel in build.SIDE_FILES:
        assert top + rel in names, "%s 应在分发件里" % rel
    assert top + "USER_MANUAL.txt" not in names, "使用说明已移入程序内，不再随包分发"
    assert top + "config.json" not in names, "个人配置不进分发件"
    assert top + "assets/app.ico" not in names, "assets 不再随版本分发"


def test_win_package_onefile_holds_exactly_one_exe(tmp_path):
    """单文件模式（默认）：分发件里**只有那一个 exe**，同事解压即双击即用。

    这是「单 exe 分发」这条要求的验收点：包里若混进了 _internal/ 或别的
    文件，同事就还得拷整个目录 —— 那正是上一版崩溃（从网上下载解压后
    DLL 带 Zone.Identifier → .NET 拒绝加载）的分发形态。
    """
    root, dist = _fake_dist(tmp_path)
    # 造一个「目录模式残留」：exe 旁边还有 _internal/ 与个人数据
    (dist / "_internal").mkdir()
    (dist / "_internal" / "python311.dll").write_bytes(b"DLL")
    (dist / "config.json").write_text("{}", encoding="utf-8")
    (dist / "commands.json").write_text("[]", encoding="utf-8")

    names = zipfile.ZipFile(build.make_win_package(dist, tmp_path / "out",
                                                    root=root)).namelist()
    top = names[0].split("/")[0]
    exe_name = build.APP_NAME + (".exe" if os.name == "nt" else "")
    assert names == [top + "/" + exe_name], names


def test_win_package_is_wrapped_in_single_top_dir(tmp_path):
    """解压不能把 exe 和一堆 json 散落在下载文件夹里（否则 exe 与 json 不同目录，
    同目录那份 json 就不生效，用户改了半天没反应）。"""
    root, dist = _fake_dist(tmp_path)
    names = zipfile.ZipFile(build.make_win_package(dist, tmp_path / "out",
                                                   root=root)).namelist()
    top = names[0].split("/")[0]
    assert all(n.startswith(top + "/") for n in names), names
    assert "index.html" not in names


def test_win_package_warns_when_exe_missing(tmp_path, capsys):
    root, dist = _fake_dist(tmp_path, with_exe=False)
    zp = build.make_win_package(dist, tmp_path / "out", root=root)
    assert zp.exists()                     # 仍然出包（只是主程序缺失会告警）
    assert "缺少" in capsys.readouterr().err


def test_win_package_name_matches_update_asset_suffix():
    """跨层一致：更新检查靠 `_win64.zip` 后缀挑 Windows 包。

    改名（比如去掉 _win64）不会报错，只会让自动更新悄悄退化成「随便挑一个
    zip」——用户可能下到源码包，解压出来没有 exe。
    """
    from core import update
    assert build.win_package_name().endswith(update.ASSET_SUFFIX)
    assert build.win_package_name().startswith("ADBDeviceCommander_v")


def test_win_package_onedir_suffix_not_selected_by_updater():
    """第 94 轮：目录版包带 _onedir 后缀，绝不能被自动更新误选。

    目录版与主包同一次发版产出。若它的名字也命中 ASSET_SUFFIX，latest.json
    哪怕只列主包，程序走 GitHub releases/latest 兜底时也可能下到目录版 zip
    （用户拿到后解压是文件夹，和单文件主包的更新预期不一致）。这里锁死：
    目录版不命中精确后缀，pick_asset 仍只挑主包。
    """
    from core import update
    onedir_pkg = build.win_package_name(suffix="_onedir")
    assert onedir_pkg.endswith("_win64_onedir.zip")
    assert not onedir_pkg.endswith(update.ASSET_SUFFIX)
    # pick_asset 面对「主包 + 目录版」时仍挑主包，不受目录版干扰
    got = update.pick_asset([
        {"name": onedir_pkg, "browser_download_url": "u-onedir"},
        {"name": build.win_package_name(), "browser_download_url": "u-main"},
    ])
    assert got["url"] == "u-main"


def test_main_aborts_when_integrity_check_fails(monkeypatch, tmp_path, capsys):
    """产物完整性自检不通过必须以失败码中止，绝不打包发布残包。

    此前 verify_dist 只打警告、main 仍 return 0，CI 再把 zip 当成功上传——
    用户下载到一个没有 exe（或体积异常）的包，解压后根本打不开。
    """
    exe_name = build.APP_NAME + (".exe" if os.name == "nt" else "")
    staged = tmp_path / "build" / "dist_stage"
    staged.mkdir(parents=True)
    (staged / exe_name).write_bytes(b"MZ" * (2 * 1024 * 1024))
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "_file_locked", lambda p: False)
    monkeypatch.setattr(build, "run_pyinstaller", lambda args, dry: (0, ""))
    # 模拟自检发现残包（真实场景：打包收尾竞态 / exe 被误删）
    monkeypatch.setattr(build, "verify_dist",
                        lambda *a, **k: ["主程序缺失： simulated"])
    packaged = []
    monkeypatch.setattr(build, "make_win_package",
                        lambda *a, **k: packaged.append(1))
    rc = build.main(["--onefile", "--no-deps", "--package",
                     "--work-dir", str(tmp_path / "build"),
                     "--dist-dir", str(tmp_path / "dist")])
    assert rc == 6, "自检失败应返回专用失败码，实际 %r" % rc
    assert packaged == [], "自检失败时绝不能继续打 zip"
    assert "中止发布" in capsys.readouterr().err


def test_verify_dist_ok(tmp_path):
    target = tmp_path / "dist"
    target.mkdir()
    exe = target / (build.APP_NAME + ".exe")
    exe.write_bytes(b"MZ" * (2 * 1024 * 1024))
    problems = build.verify_dist(target, "onefile", exe)
    assert problems == [], problems


def test_verify_dist_reports_missing(tmp_path):
    target = tmp_path / "dist"
    target.mkdir()
    exe = target / (build.APP_NAME + ".exe")
    # 故意不写 exe（dist 目录现在只可能有 exe，没有随包外发文件）
    problems = build.verify_dist(target, "onefile", exe)
    joined = "\n".join(problems)
    assert "主程序缺失" in joined
    # 只有主程序缺失这一条（SIDE_FILES / SIDE_DIRS 已为空）
    assert len(problems) == 1


def test_verify_dist_flags_tiny_exe(tmp_path):
    target = tmp_path / "dist"
    target.mkdir()
    exe = target / (build.APP_NAME + ".exe")
    exe.write_bytes(b"MZ")  # 远小于 _MIN_EXE_MB
    problems = build.verify_dist(target, "onefile", exe)
    assert any("体积异常" in p for p in problems)


def test_verify_dist_onedir_requires_runtime_dir(tmp_path):
    """目录模式：只拷了 exe、没带 _internal 的残包必须被拦下。

    exe 只是启动器，缺运行时依赖时双击会报「找不到 DLL / 无法加载 Python 运行时」，
    这类包发出去同事直接打不开。
    """
    target = tmp_path / build.APP_NAME
    target.mkdir()
    exe = target / (build.APP_NAME + ".exe")
    exe.write_bytes(b"MZ" * (1024 * 1024))       # 过体积下限
    problems = build.verify_dist(target, "onedir", exe)
    assert any("运行时依赖" in p for p in problems), problems

    (target / "_internal").mkdir()
    assert build.verify_dist(target, "onedir", exe) == []


def test_win_package_onedir_includes_internal_and_skips_personal_data(tmp_path):
    """目录模式分发件：exe + _internal 必须一起进包，个人数据必须排除。

    只打 exe 的包同事解压后打不开；而整树遍历会把用户跑过一次生成的
    config.json / commands.json 一并打包（泄漏个人命令库与配置）。
    """
    root, dist = _fake_dist(tmp_path)
    app = tmp_path / "appdir"
    app.mkdir()
    exe_name = build.APP_NAME + (".exe" if os.name == "nt" else "")
    (app / exe_name).write_bytes(b"MZ")
    (app / "_internal").mkdir()
    (app / "_internal" / "python310.dll").write_bytes(b"DLL")
    (app / "config.json").write_text("{}", encoding="utf-8")
    (app / "commands.json").write_text("[]", encoding="utf-8")

    zp = build.make_win_package(app, tmp_path / "out", root=root, mode="onedir")
    names = zipfile.ZipFile(zp).namelist()
    top = zp.stem + "/"
    assert top + exe_name in names, "exe 必须进包"
    assert top + "_internal/python310.dll" in names, "_internal 必须一起进包"
    assert top + "config.json" not in names, "个人配置不得进分发件"
    assert top + "commands.json" not in names, "个人命令库不得进分发件"


def test_main_onedir_package_produces_ci_onedir_zip(monkeypatch, tmp_path):
    """CI 第 94 轮命令 `--mode onedir --package --dist-suffix _onedir` 端到端：
    产出 dist/<APP>/ 目录版并打成 ..._win64_onedir.zip，zip 内含 exe + _internal。"""
    exe_name = build.APP_NAME + (".exe" if os.name == "nt" else "")
    staged = tmp_path / "build" / "dist_stage" / build.APP_NAME
    staged.mkdir(parents=True)
    (staged / exe_name).write_bytes(b"MZ" * (2 * 1024 * 1024))
    (staged / "_internal").mkdir()
    (staged / "_internal" / "python310.dll").write_bytes(b"DLL")
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "_file_locked", lambda p: False)
    monkeypatch.setattr(build, "run_pyinstaller", lambda args, dry: (0, ""))
    dist = tmp_path / "dist"
    rc = build.main(["--mode", "onedir", "--no-deps", "--package",
                     "--dist-suffix", "_onedir",
                     "--work-dir", str(tmp_path / "build"),
                     "--dist-dir", str(dist)])
    assert rc == 0
    zp = dist / build.win_package_name(build.ROOT, "_onedir")
    assert zp.is_file(), list(dist.iterdir())
    names = zipfile.ZipFile(zp).namelist()
    top = zp.stem + "/"
    assert top + exe_name in names
    assert top + "_internal/python310.dll" in names


def test_native_dll_is_embedded_at_bundle_root(tmp_path, monkeypatch):
    """同源录制 native 扩展以 DEST="." 嵌进包根（保留原名 adc_mf_sink.dll）。

    回归：--add-binary 的 DEST 是「目标目录」不是文件名（PyInstaller 文档明确），
    写成 "adc_mf_sink.dll" 会被当成目录名，产生 _MEIPASS/adc_mf_sink.dll/adc_mf_sink.dll，
    运行时 backend.mf_native 从 _MEIPASS 根找不到。正确做法是 DEST="."。
    """
    fake = tmp_path / "adc_mf_sink.dll"
    fake.write_bytes(b"fake")
    monkeypatch.setattr(build, "bundled_native_dll", lambda: fake)

    args = build.pyinstaller_args(_args())
    add_binaries = [args[i + 1] for i, x in enumerate(args) if x == "--add-binary"]
    assert any(a == f"{fake}{os.pathsep}." for a in add_binaries), add_binaries
    # 旧架构的内置 ffmpeg 二进制不得再进包（GPL + 83MB）
    assert not any("ffmpeg" in a.lower() for a in add_binaries), add_binaries


def test_no_native_dll_still_builds(monkeypatch):
    """没编译 native 扩展时仍能打包（该包录屏功能不可用），不硬失败。"""
    monkeypatch.setattr(build, "bundled_native_dll", lambda: None)
    args = build.pyinstaller_args(_args())
    add_binaries = [args[i + 1] for i, x in enumerate(args) if x == "--add-binary"]
    assert not any("adc_mf_sink" in a for a in add_binaries), add_binaries
    assert not any("ffmpeg" in a.lower() for a in add_binaries), add_binaries


# ---------------------------------------------------------------------------
# CI 发版闸门 --require-native：缺 dll 绝不静默打出无扩展残包
# ---------------------------------------------------------------------------
def test_require_native_aborts_when_dll_missing(monkeypatch, capsys):
    """CI 打开 --require-native 后，缺 dll 必须以专用码 7 中止，且不启动打包。"""
    called = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "bundled_native_dll", lambda: None)
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: called.append(args) or (0, ""))

    rc = build.main(["--no-deps", "--require-native"])
    assert rc == 7, "缺 native 应返回专用失败码 7，实际 %r" % rc
    assert called == [], "闸门失败时绝不能启动 PyInstaller"
    err = capsys.readouterr().err
    assert "adc_mf_sink.dll" in err and "cmake" in err


def test_require_native_passes_when_dll_present(monkeypatch, tmp_path):
    """有 dll 时 --require-native 正常打包，且 dll 被 --add-binary 嵌入。"""
    fake = tmp_path / "adc_mf_sink.dll"
    fake.write_bytes(b"fake")
    seen = []
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "bundled_native_dll", lambda: fake)
    monkeypatch.setattr(build, "_file_locked", lambda p: False)
    monkeypatch.setattr(build, "run_pyinstaller",
                        lambda args, dry: seen.append(args) or (0, ""))

    rc = build.main(["--no-deps", "--require-native", "--dry-run"])
    assert rc == 0
    add_binaries = [seen[0][i + 1] for i, x in enumerate(seen[0]) if x == "--add-binary"]
    assert any("adc_mf_sink" in a for a in add_binaries), add_binaries


def test_require_native_skipped_for_zip_only(monkeypatch):
    """--zip-only 只打源码包，不需要 native，闸门应豁免。"""
    monkeypatch.setattr(build, "check_sources", lambda: [])
    monkeypatch.setattr(build, "clean_junk", lambda root: [])
    monkeypatch.setattr(build, "bundled_native_dll", lambda: None)
    monkeypatch.setattr(build, "make_source_zip", lambda *a, **k: "ok")
    assert build.main(["--zip-only", "--require-native"]) == 0
