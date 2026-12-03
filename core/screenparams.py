"""
core.screenparams —— 屏幕分辨率 / 密度参数校验（纯逻辑）
========================================================
车机 / 手机适配时常用 `wm size` / `wm density` 临时改分辨率和密度看布局。
这两个参数来自用户输入，最终要拼进设备端命令，必须严格校验：

* 分辨率只认 `宽x高`（都是十进制数字，3~5 位，如 720x1280 / 1920x1080）；
* 密度只认 48~640 的整数（Android 常见 120~640，留足边界）；
* 还原用 `wm size reset` / `wm density reset`（系统自己恢复物理值），
  不需要在程序里记住原值 —— 避免「改之前是什么」的状态管理。
"""
import re

_SIZE_RE = re.compile(r"^(\d{3,5})x(\d{3,5})$", re.I)
_MIN_DENSITY = 48
_MAX_DENSITY = 640


def valid_size(size):
    """分辨率字符串是否合法（WxH，宽高各 2~5 位数字）。"""
    m = _SIZE_RE.match(str(size or "").strip())
    return bool(m)


def valid_density(density):
    """密度是否在合理范围（48~640 的整数）。"""
    try:
        n = int(str(density).strip())
    except (TypeError, ValueError):
        return False
    return _MIN_DENSITY <= n <= _MAX_DENSITY


def build(size=None, density=None):
    """把参数转成**单条** shell 脚本字符串；两个都空 / 任一非法返回 None。

    adb shell 会把其后的多个 argv 用空格拼成一条命令（`adb shell wm size X wm
    density Y` → 设备端执行 `wm size X wm density Y`，后半截成了多余参数）。
    所以多条设备端命令必须用 `;` 显式分隔并作为**一个** argv 传入，与
    devinfo.SCRIPT 的做法一致。参数已过白名单，拼进脚本是安全的。
    """
    parts = []
    sz = str(size or "").strip()
    den = str(density or "").strip()
    if sz:
        if not valid_size(sz):
            return None
        parts.append("wm size " + sz)
    if den:
        if not valid_density(den):
            return None
        parts.append("wm density " + str(int(den)))
    return "; ".join(parts) or None


# 还原脚本：系统自行恢复到物理值，无需记原值。全硬编码，无外部输入。
RESET_SCRIPT = "wm size reset; wm density reset"
