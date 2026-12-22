"""launcher.py —— 单文件外壳：首次解压到本地缓存，之后每次启动直接复用。

为什么要这个文件
----------------
PyInstaller 的 onefile 是把「整个运行时」压进 exe 尾部，**每次启动**都先解压到
`%TEMP%\\_MEIxxxx\\`，解完才轮到 Python 第一行代码。这一步完全在 Python 之外，
却是「双击 → 窗口出现」的主要成本（本程序 2000+ 个文件、50MB+）。

这里把结构改成两段：

    ADB设备指令台.exe = 启动器（很小） + [载荷 zip] + [footer]

* 载荷 = 真正的应用程序（onedir 布局：`ADB设备指令台.exe` + `_internal/`），
  由 build.py 打在 exe 尾部、footer 记录版本号与载荷指纹；
* 启动器**不含任何业务代码**，每次启动只做三件事：读 footer、比对缓存、拉起
  缓存里的程序。解压只在「首次运行」或「版本/载荷指纹变了」时发生一次。

缓存位置（按用户隔离，不污染分发目录）：

    Windows  %LOCALAPPDATA%\\ADBDeviceCommander\\runtime\\<版本>-<指纹前8位>\\
    其它     $XDG_CACHE_HOME/ADBDeviceCommander/runtime/... 或 ~/.cache/...

缓存目录里的 `.payload.json` 记录 `version` / `sha256` / 内层 exe 名。每次启动都
要拿它跟 exe 尾部 footer 比：**版本号或指纹任一不一致就重新解压**（同一版本号
重新打包、内容变了也能自动失效，不留「旧文件 + 新版本号」的错配）。

用户数据（config.json / commands.json / logs / 崩溃日志）**不进缓存目录**：
启动器把「启动器所在目录」通过环境变量 `ADCDC_PROGRAM_DIR` 传给内层程序，
程序据此把可写数据落在分发目录（也就是用户放 exe 的地方），升级/换版本不会
因为缓存目录被清掉而丢配置。

失败兜底：解压位置依次尝试 %LOCALAPPDATA% 缓存 → 系统临时目录 → 程序所在目录
（第 91 轮三级自救，绝不把「缓存目录不可用」抛给用户）；载荷缺失/损坏时弹窗说明。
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

# 载荷 zip 根目录里的清单文件名 / 缓存目录里的就绪标记名
MANIFEST_NAME = "payload.json"
MARKER_NAME = ".payload.json"

APP_DIRNAME = "ADBDeviceCommander"
# 启动器 → 内层程序：分发目录（用户放 exe 的地方，可写数据落这里）
ENV_PROGRAM_DIR = "ADCDC_PROGRAM_DIR"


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
# 缓存目录
# ---------------------------------------------------------------------------
def cache_root() -> Path:
    """运行时缓存根目录（按用户隔离，不写分发目录）。"""
    if os.name == "nt":
        base = (os.environ.get("LOCALAPPDATA") or "").strip() \
            or os.path.expanduser("~")
        return Path(base) / APP_DIRNAME / "runtime"
    base = (os.environ.get("XDG_CACHE_HOME") or "").strip() \
        or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / APP_DIRNAME / "runtime"


def runtime_dir(version: str, sha_hex: str, root: Path | None = None) -> Path:
    """某个「版本 + 载荷指纹」对应的缓存目录。

    目录名带上指纹前 8 位：同一版本号重新打包（只改了前端 / 修了 bug 但没升版本）
    会落到不同目录，绝不会拿旧解压结果冒充新包。
    """
    root = Path(root or cache_root())
    return root / "{}-{}".format(version or "dev", (sha_hex or "0")[:8])


def read_marker(directory: Path) -> dict | None:
    try:
        with open(Path(directory) / MARKER_NAME, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def cache_ready(directory: Path, version: str, sha_hex: str) -> Path | None:
    """缓存是否可用；可用则返回内层程序路径，否则 None。

    三个条件缺一不可：标记文件的版本 + 指纹都对得上、标记里记的 exe 确实存在。
    只看目录存在是不够的 —— 解压到一半被杀毒/断电打断会留下一个「看起来有目录、
    其实缺文件」的残骸，那种残骸必须重解，否则会变成「每次启动都崩在同一处」。
    """
    directory = Path(directory)
    marker = read_marker(directory)
    if not marker:
        return None
    if marker.get("version") != version or marker.get("sha256") != sha_hex:
        return None
    exe_name = marker.get("exe") or ""
    if not exe_name:
        return None
    inner = directory / exe_name
    return inner if inner.is_file() else None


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
            # zip 不保留可执行位：Linux 上开发态跑这份缓存时需要，Windows 无所谓
            for info in zf.infolist():
                mode = (info.external_attr >> 16) & 0o777
                if mode:
                    with contextlib.suppress(OSError):
                        os.chmod(dest / info.filename, mode)
    return manifest


def ensure_runtime(exe_path, foot, root: Path | None = None, log=None) -> Path:
    """确保缓存就绪，返回内层可执行文件路径。

    命中缓存时**只读两个小文件**（footer + 标记），不碰载荷；未命中才解压。
    解压走「先解到 .staging-*，写完标记再整体改名」：中途失败最多留下一个
    staging 目录（下次清理掉），绝不会把半个包当成可用缓存。
    """
    root = Path(root or cache_root())
    version, digest = foot["version"], foot["sha256"]
    target = runtime_dir(version, digest, root)

    inner = cache_ready(target, version, digest)
    if inner is not None:
        return inner

    if log:
        log("首次运行（或版本已更新），正在解压运行环境…")
    root.mkdir(parents=True, exist_ok=True)
    staging = root / ".staging-{}-{}".format(os.getpid(), int(time.time() * 1000))
    shutil.rmtree(staging, ignore_errors=True)
    try:
        manifest = _extract_into(exe_path, foot, staging)
        exe_name = manifest.get("exe") or ""
        if not exe_name or not (staging / exe_name).is_file():
            raise RuntimeError("安装包不完整：载荷里没有主程序 {}".format(exe_name or "?"))
        marker = {"version": version, "sha256": digest, "exe": exe_name,
                  "extracted_at": int(time.time())}
        with open(staging / MARKER_NAME, "w", encoding="utf-8") as f:
            json.dump(marker, f, ensure_ascii=False)
        try:
            os.replace(staging, target)          # 目标不存在时的常规路径
        except OSError:
            # 目标已存在（上次的残骸 / 两个实例同时启动）：清掉再来
            shutil.rmtree(target, ignore_errors=True)
            os.replace(staging, target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    inner = cache_ready(target, version, digest)
    if inner is None:
        raise RuntimeError("运行环境解压后缓存校验未通过：{}".format(target))
    return inner


def _is_cache_entry_name(name: str) -> bool:
    """缓存根下只认 `<version>-<8位十六进制指纹>` 与 `.staging-*` 两类名字。

    清理只删这两类目录，其它一律不碰（防御性白名单，与 native/launcher 一致）。
    """
    if not name or name in (".", ".."):
        return False
    if name.startswith(".staging-"):
        return True
    stem, sep, suffix = name.rpartition("-")
    if not sep or not stem or len(suffix) != 8:
        return False
    return all(c in "0123456789abcdefABCDEF" for c in suffix)


def cleanup_old(root: Path | None = None, keep: Path | None = None,
                max_staging_age: int = 86400) -> int:
    """删掉别的版本缓存与残留的 staging 目录，返回删除项数。

    旧版本目录可能正被另一个还在运行的实例占用（Windows 上 exe 是锁的），
    删不掉就跳过 —— 下次启动再试即可，不能因此影响本次启动。
    """
    root = Path(root or cache_root())
    keep_name = Path(keep).name if keep else ""
    removed = 0
    try:
        entries = list(root.iterdir())
    except OSError:
        return 0
    now = time.time()
    for p in entries:
        try:
            if not p.is_dir():
                continue
            if not _is_cache_entry_name(p.name):
                continue
            if p.name == keep_name:
                continue
            if p.name.startswith(".staging-"):
                # 别的实例可能正在解压：只清理明显过期的
                if now - p.stat().st_mtime < max_staging_age:
                    continue
            shutil.rmtree(p, ignore_errors=True)
            if not p.exists():
                removed += 1
        except OSError:
            continue
    return removed


# ---------------------------------------------------------------------------
# 拉起内层程序
# ---------------------------------------------------------------------------
def launch(inner_exe, program_dir, argv=None) -> int:
    """拉起缓存里的程序并等它退出（退出码原样透传）。

    拉起失败时让 OSError 抛出，由 main 判断并改试下一个运行位置 —— 不能把
    「Popen 失败」混同为「子进程退出 code=1」。
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    env = os.environ.copy()
    # 关键：内层程序据此把 config.json / commands.json / logs 落在**分发目录**，
    # 而不是缓存目录 —— 否则升级换版本时用户配置会跟着旧缓存一起被清掉。
    env[ENV_PROGRAM_DIR] = str(program_dir)
    proc = subprocess.Popen([str(inner_exe)] + argv,
                            cwd=str(program_dir), env=env)
    return proc.wait()


def _candidate_roots(program_dir: Path) -> list[Path]:
    """按优先级给出运行环境的候选落盘位置：用户缓存 → 系统临时目录 → 程序目录。

    第 91 轮用于「解压失败」回退；第 93 轮起「拉起失败」也沿同一条链回退：
    现场（联软 EDR）缓存在 %LOCALAPPDATA% 能解压成功，但释放出来的 exe
    被拦截执行（Popen 直接抛 OSError），此时要能自动改试允许执行的位置。
    """
    roots: list[Path] = []
    seen: set[str] = set()

    def add(p) -> None:
        path = Path(p)
        key = os.path.normcase(os.path.abspath(str(path)))
        if key in seen:
            return
        seen.add(key)
        roots.append(path)

    add(cache_root())
    add(Path(os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp")
        / APP_DIRNAME / "runtime")
    add(Path(program_dir) / "runtime")
    return roots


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
    日志写在 exe 同目录（解压缓存就在本机，这里必然可写）；不可写时退回 %TEMP%。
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
        tried_launch = False
        last_phase_launch = False
        last_launch_error = None
        last_extract_error = None
        for idx, root_used in enumerate(_candidate_roots(program_dir)):
            try:
                inner = ensure_runtime(exe_path, foot, root=root_used)
            except Exception as exc:            # noqa: BLE001  可用性优先：能落盘就要自救
                # 默认缓存位置不可用（企业策略 / 安全软件拦截）→ 依次退回：
                # 系统临时目录 → 程序所在目录。这次启动会慢一些，但绝不能把
                # 错误直接抛给用户。
                last_extract_error = exc
                last_phase_launch = False
                if idx == 0:
                    _log("默认缓存位置不可用（{}），退回临时目录".format(exc), program_dir)
                elif idx == 1:
                    _log("临时目录也不可用（{}），退回程序所在目录".format(exc), program_dir)
                continue
            _log("运行环境就绪：{}".format(inner), program_dir)
            # 清理必须作用于实际使用的根：降级后默认根目录里不该被误清/漏清
            cleanup_old(root=root_used, keep=inner.parent)
            _log("拉起内层程序，program_dir={}".format(program_dir), program_dir)
            tried_launch = True
            try:
                code = launch(inner, program_dir, argv)
            except OSError as exc:
                # 拉起失败（内层 exe 一行代码都没执行）≠ 子进程退出码 1：
                # 记录真实错误并继续尝试下一个运行位置。
                last_phase_launch = True
                last_launch_error = exc
                _log("拉起内层程序失败（{}），尝试下一运行位置".format(exc), program_dir)
                continue
            last_phase_launch = False
            _log("内层程序退出，code={}".format(code), program_dir)
            return code
        if tried_launch and last_phase_launch:
            raise RuntimeError(
                "内层程序无法启动（{}）。已依次尝试：用户缓存目录、系统临时目录、"
                "程序所在目录；常见原因是安全软件 / EDR 拦截了释放出来的可执行文件。"
                "请把程序复制到普通目录后重试，或将程序目录加入安全软件白名单".format(
                    last_launch_error))
        raise RuntimeError(
            "运行环境解压失败：用户缓存目录、系统临时目录、程序所在目录均不可用（{}）".format(
                last_extract_error))
    except Exception as exc:                    # noqa: BLE001  顶层兜底：任何异常都要能说清
        hint = _traceback_hint()
        _log("启动失败：{}\n{}".format(exc, hint), program_dir)
        return _fail("启动失败：{}\n\n{}".format(exc, hint))


def _traceback_hint() -> str:
    import traceback
    return traceback.format_exc(limit=3)


if __name__ == "__main__":
    raise SystemExit(main())
