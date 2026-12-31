"""
core.monkey_list —— Monkey 全系统黑 / 白名单参数（纯逻辑，不碰 adb）
==================================================================
借鉴公司内部 MonkeyTest 的系统测试能力：全系统压测时可通过
``--pkg-whitelist-file`` / ``--pkg-blacklist-file`` 把包名范围限定在
设备端的一个文本文件里，而不需要用 ``-p`` 逐个罗列（车机动辄上百个包，
``-p`` 既冗长又有数量上限）。

本模块只做模式 / 包名校验、文件内容生成与设备端固定路径约定：

* 文件名固定且不含用户数据，杜绝把用户输入拼进设备端路径；
* 包名沿用 ``core.monkey`` 的严格正则，逐行写入、去重、限量；
* 上传采用 ``adb push`` 到设备 ``/data/local/tmp/``，测试结束由后端清理。

不 import backend / 不执行任何命令，可被单测直接调用。
"""
import re

# 与 core.monkey 保持一致的严格包名白名单（\Z 才是真串尾）。
_PKG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.]*\Z")

LIST_MODES = ("whitelist", "blacklist")
LIST_MODE_LABELS = {"whitelist": "白名单", "blacklist": "黑名单"}
LIST_FLAGS = {
    "whitelist": "--pkg-whitelist-file",
    "blacklist": "--pkg-blacklist-file",
}
# 设备端路径固定，不含任何用户可控片段。
DEVICE_LIST_PATHS = {
    "whitelist": "/data/local/tmp/adc_monkey_whitelist.txt",
    "blacklist": "/data/local/tmp/adc_monkey_blacklist.txt",
}
MAX_LIST_PACKAGES = 200


def valid_package(pkg):
    """包名是否合法（严格白名单，与 core.monkey.valid_package 同口径）。"""
    return isinstance(pkg, str) and bool(pkg) and bool(_PKG_RE.match(pkg))


def normalize_mode(mode):
    """把用户传入的模式归一化；空值返回 ""，非法返回 None。"""
    if mode is None or str(mode).strip() == "":
        return ""
    m = str(mode).strip().lower()
    return m if m in LIST_MODES else None


def clean_packages(packages):
    """校验并去重黑 / 白名单包名；返回 ``(list, error)``。"""
    if isinstance(packages, str):
        packages = [packages]
    try:
        items = list(packages or [])
    except TypeError:
        return None, "黑/白名单格式不正确（应为包名列表）"
    if len(items) > MAX_LIST_PACKAGES:
        return None, f"黑/白名单最多 {MAX_LIST_PACKAGES} 个应用"
    out = []
    for raw in items:
        if not isinstance(raw, str):
            return None, f"黑/白名单包名不合法：{type(raw).__name__}（需为文本）"
        p = raw.strip()
        if not valid_package(p):
            shown = (p[:60] + "…" if len(p) > 60 else p) or "(空)"
            return None, f"黑/白名单包名不合法：{shown}"
        if p not in out:
            out.append(p)
    return out, None


def normalize(mode, packages=None):
    """校验模式与包列表，返回 ``(list_mode, clean_pkgs, error)``。"""
    lm = normalize_mode(mode)
    if lm is None:
        return None, None, "名单模式仅支持 whitelist / blacklist"
    if not lm:
        # 未启用名单模式时，忽略附带的包列表（不因此报错，兼容旧前端调用）。
        return "", [], None
    pkgs, err = clean_packages(packages)
    if err:
        return None, None, err
    if not pkgs:
        return None, None, f"{LIST_MODE_LABELS[lm]}模式请至少选择一个应用"
    return lm, pkgs, None


def list_content(packages):
    """生成 pushed 到设备端的名单文件内容（每行一个已校验包名，LF 结尾）。"""
    pkgs, err = clean_packages(packages)
    if err or not pkgs:
        raise ValueError(err or "名单为空")
    return "\n".join(pkgs) + "\n"


def flag(mode):
    """返回设备端 monkey 的名单参数名；未启用 / 非法返回 ""。"""
    return LIST_FLAGS.get(normalize_mode(mode) or "", "")


def device_path(mode, token=None):
    """返回设备端名单文件路径；未启用 / 非法返回 ""。

    带 ``token`` 时生成每会话唯一路径（token 为进程内递增纯数字），避免
    「旧会话停止清理」与「新会话刚 push」撞到同一文件造成名单被误删。
    """
    m = normalize_mode(mode) or ""
    if m not in DEVICE_LIST_PATHS:
        return ""
    if token is None:
        return DEVICE_LIST_PATHS[m]
    return f"/data/local/tmp/adc_monkey_{m}_{int(token)}.txt"
