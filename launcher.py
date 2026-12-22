"""launcher.py —— 单文件外壳：每次启动解压到独立临时目录，退出即清理。

为什么要这个文件
----------------
PyInstaller 的 onefile 是把「整个运行时」压进 exe 尾部，**每次启动**都先解压到
`%TEMP%\\_MEIxxxx\\`，解完才轮到 Python 第一行代码。这一步完全在 Python 之外，
却是「双击 → 窗口出现」的主要成本（本程序 2000+ 个文件、50MB+）。

这里把结构改成两段：

    ADB设备指令台.exe = 启动器（很小） + [载荷 zip] + [footer]

* 载荷 = 真正的应用程序（onedir 布局：`ADB设备指令台.exe` + `_internal/`），
  由 build.py 打在 exe 尾部、footer 记录版本号与载荷指纹；
* 启动器**不含任何业务代码**，每次启动都重新解压：读 footer → 在系统临时目录下
  建本次专属目录 `<TEMP>/ADBDeviceCommander/run/<版本>-<8位hex>` → 把载荷完整解进去
  → 拉起内层程序并透传 argv / 退出码 → 内层退出后删除本次临时目录（第 97 轮起放弃
  跨启动缓存 / staging / 改名 / 三级回退，避免安全软件环境下残留状态扩大故障面）。

临时目录之外的任何目录（尤其是**用户放置程序的目录**：里面可能有用户自己的文件、
旧版本备份等）启动器只读不删，绝不清理；清理只允许删除 run 临时根下命中
`<版本>-<8位hex>` 命名白名单的直接子目录。

用户数据（config.json / commands.json / logs / 崩溃日志）**不进临时目录**：
启动器把「启动器所在目录」通过环境变量 `ADCDC_PROGRAM_DIR` 传给内层程序，
程序据此把可写数据落在分发目录（也就是用户放 exe 的地方），升级/换版本不会
因为临时目录被清理而丢配置。载荷缺失/损坏时弹窗说明并退出。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

# footer 布局：魔数 + 版本号(utf8, NUL 补齐) + 载荷偏移 + 载荷长度 + sha256。
# 固定 72 字节，贴在整个 exe 的最末尾；长度/偏移同时参与自检（见 read_footer）。
FOOTER_MAGIC = b"ADCDCPL1"
FOOTER = struct.Struct("<8s16sQQ32s")
FOOTER_VERSION_FIELD = 16

# 载荷 zip 根目录里的清单文件名
MANIFEST_NAME = "payload.json"

APP_DIRNAME = "ADBDeviceCommander"
# 启动器 → 内层程序：分发目录（用户放 exe 的地方，可写数据落这里）
ENV_PROGRAM_DIR = "ADCDC_PROGRAM_DIR"
# 测试用：覆盖本次运行临时根目录（生产不设置）
ENV_RUN_ROOT = "ADCDC_RUN_ROOT"


# ---------------------------------------------------------------------------
# 载荷 footer
# ---------------------------------------------------------------------------
def sha256_file(path) -> str:
    """算文件摘要（**仅构建期用**：build.py 追加载荷时写 footer）。

    刻意在函数里 import hashlib：启动器运行时只读 footer 里的 sha256 字符串，
    从不自己算摘要。顶层 import 会让 PyInstaller 把 `_hashlib` 及其依赖（Windows
    上还会带 OpenSSL 的 crypto/ssl DLL）打进启动器，而启动器是"每次启动都要解压"
    的那一份，能省的依赖都省掉。
    """
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_footer(version: str, offset: int, size: int, sha_hex: str) -> bytes:
    """拼出 footer 字节串（构建期写盘用）。"""
    raw_version = version.encode("utf-8")[:FOOTER_VERSION_FIELD]
    return FOOTER.pack(FOOTER_MAGIC, raw_version.ljust(FOOTER_VERSION_FIELD, b"\0"),
                       int(offset), int(size), bytes.fromhex(sha_hex))


def read_footer(exe_path) -> dict | None:
    """读 exe 尾部的 footer；不是本格式（旧包 / 文件被截断）返回 None。

    校验强度值得说明：除了魔数，还要求「偏移 + 长度 + footer 恰好等于文件大小」
    —— 拷贝不完整（网盘同步中断、U 盘拔早了）会立刻判成 None，而不是拿一段
    错位的字节去当 zip 解，最后报一个看不懂的 BadZipFile。
    """
    path = Path(exe_path)
    try:
        total = path.stat().st_size
        if total <= FOOTER.size:
            return None
        with open(path, "rb") as f:
            f.seek(-FOOTER.size, os.SEEK_END)
            raw = f.read(FOOTER.size)
    except OSError:
        return None
    if len(raw) != FOOTER.size:
        return None
    magic, raw_version, offset, size, digest = FOOTER.unpack(raw)
    if magic != FOOTER_MAGIC:
        return None
    if offset <= 0 or size <= 0 or offset + size + FOOTER.size != total:
        return None
    return {
        "version": raw_version.rstrip(b"\0").decode("utf-8", "replace"),
        "offset": offset,
        "size": size,
        "sha256": digest.hex(),
    }


def append_payload(exe_path, payload_path, version: str) -> dict:
    """把载荷 zip 追到 exe 尾部并写 footer（构建期调用），返回读回的 footer。

    必须是「PyInstaller 跑完之后」的最后一步：PyInstaller 收尾会给 exe 打构建
    时间戳（重新打开写），先追加会被它覆盖掉。追加在尾部不会影响 onefile 启动
    —— 引导器是从文件末尾往回找自己的归档魔数的，尾部多一段数据它照样能找到。
    """
    exe = Path(exe_path)
    payload = Path(payload_path)
    offset = exe.stat().st_size
    digest = sha256_file(payload)
    with open(exe, "ab") as out, open(payload, "rb") as src:
        while True:
            chunk = src.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    with open(exe, "ab") as out:
        out.write(build_footer(version, offset, payload.stat().st_size, digest))
    return read_footer(exe)


# ---------------------------------------------------------------------------
# 每次运行独立临时目录（第 97 轮：放弃跨启动缓存复用）
# ---------------------------------------------------------------------------
def run_root() -> Path:
    """本次运行临时目录的根（只在系统临时目录下，绝不使用程序所在目录）。"""
    override = (os.environ.get(ENV_RUN_ROOT) or "").strip()
    if override:
        return Path(override)
    if os.name == "nt":
        base = (os.environ.get("TEMP") or os.environ.get("TMP") or "").strip()
    else:
        base = (os.environ.get("TMPDIR") or "").strip()
    if not base:
        import tempfile
        base = tempfile.gettempdir()
    return Path(base) / APP_DIRNAME / "run"


def _path_inside(child, parent) -> bool:
    """child 是否等于 parent 或位于 parent 之内（归一化 + Windows 忽略大小写）。"""
    try:
        c = os.path.normcase(os.path.abspath(str(Path(child).resolve())))
        p = os.path.normcase(os.path.abspath(str(Path(parent).resolve())))
    except OSError:
        return False
    if c == p:
        return True
    sep = os.sep
    return c.startswith(p.rstrip("/\\") + sep)


def _paths_overlap(a, b) -> bool:
    return _path_inside(a, b) or _path_inside(b, a)


def _is_run_entry_name(name: str) -> bool:
    """run 临时根下只认 `<version>-<8位十六进制>` 这一种命名（防御性白名单）。

    清理只删这种目录；"."、".."、用户目录、程序目录里的一切都不碰。
    """
    if not name or name in (".", ".."):
        return False
    stem, sep, suffix = name.rpartition("-")
    if not sep or not stem or len(suffix) != 8:
        return False
    return all(c in "0123456789abcdefABCDEF" for c in suffix)


def make_run_dir(version: str) -> Path:
    """为本次启动创建一个唯一临时目录：`<run_root>/<version>-<8位hex>`。"""
    root = run_root()
    root.mkdir(parents=True, exist_ok=True)
    seed = (time.time_ns() ^ (os.getpid() << 16)) & 0xFFFFFFFF
    for attempt in range(32):
        r = (seed + attempt * 2654435761) & 0xFFFFFFFF
        d = root / "{}-{:08x}".format(version or "dev", r)
        try:
            d.mkdir()
        except FileExistsError:
            continue
        return d
    raise RuntimeError("无法创建本次运行的临时目录：{}".format(root))


def cleanup_run_dir(run_dir, program_dir=None) -> None:
    """清理本次运行临时目录：必须是 run_root 的直接子目录且命中命名白名单。

    硬红线：只删系统临时目录 run 根下的本次目录；用户程序所在目录（里面可能有
    用户自己的文件 / 旧版本备份）、用户数据、run 根下其它无关目录一律不碰。
    """
    try:
        path = Path(run_dir)
        rootp = run_root().resolve()
        rp = path.resolve()
        if program_dir is not None and _paths_overlap(rp, program_dir):
            return
        if rp.parent != rootp or not _is_run_entry_name(rp.name):
            return
        shutil.rmtree(rp, ignore_errors=True)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# 解压
# ---------------------------------------------------------------------------
class _BoundedReader(io.RawIOBase):
    """把「exe 尾部一段字节」包装成可 seek 的只读文件对象，供 zipfile 使用。

    载荷 zip 是追在 exe 末尾的，而 zipfile 会从「文件末端」读中央目录 —— 直接
    把整个 exe 交给它会读到 footer，报 BadZipFile。这里限定可视区间。
    """

    def __init__(self, fileobj, offset: int, size: int):
        self._f = fileobj
        self._offset = int(offset)
        self._size = int(size)
        self._pos = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, pos, whence=os.SEEK_SET) -> int:
        if whence == os.SEEK_SET:
            new = pos
        elif whence == os.SEEK_CUR:
            new = self._pos + pos
        elif whence == os.SEEK_END:
            new = self._size + pos
        else:
            raise ValueError("invalid whence")
        self._pos = max(0, min(int(new), self._size))
        return self._pos

    def read(self, n=-1) -> bytes:
        if self._pos >= self._size:
            return b""
        if n is None or n < 0:
            n = self._size - self._pos
        n = min(int(n), self._size - self._pos)
        self._f.seek(self._offset + self._pos)
        data = self._f.read(n)
        self._pos += len(data)
        return data


@contextlib.contextmanager
def open_payload(exe_path, foot):
    """打开 exe 尾部的载荷 zip（上下文管理器，退出时把底层文件一起关掉）。

    注意必须自己关底层文件：ZipFile 只在「文件名由它自己打开」时才会关 fp，
    传进去的文件对象它会留着 —— 泄漏一个句柄在 Windows 上等于把正在运行的
    exe 一直锁住（用户想删 / 想覆盖升级都会「文件被占用」）。
    """
    f = open(Path(exe_path), "rb")
    try:
        zf = zipfile.ZipFile(_BoundedReader(f, foot["offset"], foot["size"]))
    except Exception:
        f.close()
        raise
    try:
        yield zf
    finally:
        zf.close()
        f.close()


def _extract_into(exe_path, foot, dest: Path) -> dict:
    """把载荷解到 dest（必须是空目录），返回载荷清单。"""
    dest.mkdir(parents=True, exist_ok=True)
    with open_payload(exe_path, foot) as zf:
        try:
            manifest = json.loads(zf.read(MANIFEST_NAME).decode("utf-8"))
        except KeyError:
            raise RuntimeError(
                "安装包不完整：载荷清单缺失（{}）".format(MANIFEST_NAME)) from None
        if not isinstance(manifest, dict):
            raise RuntimeError("安装包不完整：载荷清单格式不正确")
        zf.extractall(dest)
        if os.name != "nt":
            # zip 不保留可执行位：Linux 上开发态跑临时目录里的内层程序需要，Windows 无所谓
            for info in zf.infolist():
                mode = (info.external_attr >> 16) & 0o777
                if mode:
                    with contextlib.suppress(OSError):
                        os.chmod(dest / info.filename, mode)
    return manifest


def extract_payload(exe_path, foot, dest: Path) -> Path:
    """把载荷完整解到 dest（本次运行临时目录），返回内层可执行文件路径。"""
    manifest = _extract_into(exe_path, foot, dest)
    exe_name = manifest.get("exe") or ""
    if not exe_name or not (dest / exe_name).is_file():
        raise RuntimeError("安装包不完整：载荷里没有主程序 {}".format(exe_name or "?"))
    return dest / exe_name


# ---------------------------------------------------------------------------
# 拉起内层程序
# ---------------------------------------------------------------------------
def launch(inner_exe, program_dir, argv=None) -> int:
    """拉起临时目录里的内层程序并等它退出（退出码原样透传）。

    拉起失败时让 OSError 抛出，由 main 记录真实错误并清理本次临时目录 —— 不能把
    「Popen 失败」混同为「子进程退出 code=1」。
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    env = os.environ.copy()
    # 关键：内层程序据此把 config.json / commands.json / logs 落在**分发目录**，
    # 而不是临时目录 —— 否则退出清理临时目录时会把用户配置一起删掉。
    env[ENV_PROGRAM_DIR] = str(program_dir)
    proc = subprocess.Popen([str(inner_exe)] + argv,
                            cwd=str(program_dir), env=env)
    return proc.wait()


def _fail(message: str) -> int:
    """错误提示：Windows 下用系统弹窗（windowed 模式没有控制台可看）。"""
    if os.name == "nt":
        with contextlib.suppress(Exception):    # 弹窗失败也要正常退出
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(message),
                                             "ADB 设备指令台", 0x10)
            return 1
    print("[启动失败] " + str(message), file=sys.stderr)
    return 1


def _log(message: str, program_dir=None) -> None:
    """尽力写一行启动器日志（失败静默，绝不因为写日志而启动不了）。

    为什么需要：窗口版 exe 没有任何控制台，启动器一旦在"拉起内层程序之前"就失败，
    用户看到的是「双击没反应、也没有程序日志」——现场无法复现、也无法取证。
    日志写在 exe 同目录（程序所在目录通常可写）；不可写时退回 %TEMP%。
    """
    line = "[{}] {}\n".format(time.strftime("%Y-%m-%d %H:%M:%S"), message)
    candidates = []
    with contextlib.suppress(Exception):        # 兜底：路径构造失败也不能因此启动不了
        candidates.append(Path(program_dir or Path(sys.executable).parent) / "launcher.log")
    candidates.append(Path(os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp")
                      / "ADBDeviceCommander_launcher.log")
    for path in candidates:
        try:
            if path.exists() and path.stat().st_size > 256 * 1024:
                path.write_text("", encoding="utf-8")   # 防止无限增长
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
            return
        except OSError:
            continue


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    exe_path = sys.executable if getattr(sys, "frozen", False) else __file__
    program_dir = Path(exe_path).resolve().parent
    _log("启动器启动：exe={} argv={}".format(exe_path, argv), program_dir)
    try:
        foot = read_footer(exe_path)
        if foot is None:
            _log("失败：exe 尾部未找到载荷 footer（文件不完整 / 被截断 / 被杀软改写过）",
                 program_dir)
            return _fail("程序文件不完整：未找到内置运行环境。\n"
                         "请重新下载完整的 exe（拷贝中断 / 被截断都会这样）。")
        _log("footer 正常：version={} payload={:.1f}MB".format(
            foot["version"], foot["size"] / 1024 / 1024), program_dir)
        run_dir = None
        try:
            roots = run_root()
            if _paths_overlap(roots, program_dir):
                raise RuntimeError(
                    "拒绝在程序所在目录内创建/清理临时运行目录：{}（程序目录：{}）".format(
                        roots, program_dir))
            run_dir = make_run_dir(foot["version"])
            _log("本次运行临时目录：{}（每次启动重新解压）".format(run_dir), program_dir)
            _log("正在解压运行环境…", program_dir)
            inner = extract_payload(exe_path, foot, run_dir)
        except Exception as exc:            # 任何解压异常都要清理半成品
            if run_dir is not None:
                cleanup_run_dir(run_dir, program_dir)
            raise RuntimeError("运行环境解压失败：{}".format(exc)) from exc
        _log("运行环境就绪：{}".format(inner), program_dir)
        _log("拉起内层程序，program_dir={}".format(program_dir), program_dir)
        try:
            code = launch(inner, program_dir, argv)
        except OSError as exc:
            # 拉起失败（内层 exe 一行代码都没执行）≠ 子进程退出码 1
            _log("拉起内层程序失败：{}".format(exc), program_dir)
            cleanup_run_dir(run_dir, program_dir)
            raise RuntimeError(
                "内层程序无法启动（{}）。常见原因是安全软件拦截了临时目录中释放出来的"
                "可执行文件；可改用目录版（onedir）解压后直接运行，或把程序目录加入"
                "安全软件白名单。详情见 launcher.log".format(exc)) from exc
        _log("内层程序退出，code={}，正在清理本次临时目录".format(code), program_dir)
        cleanup_run_dir(run_dir, program_dir)
        return code
    except Exception as exc:                    # noqa: BLE001  顶层兜底：任何异常都要能说清
        hint = _traceback_hint()
        _log("启动失败：{}\n{}".format(exc, hint), program_dir)
        return _fail("启动失败：{}\n\n{}".format(exc, hint))


def _traceback_hint() -> str:
    import traceback
    return traceback.format_exc(limit=3)


if __name__ == "__main__":
    raise SystemExit(main())
