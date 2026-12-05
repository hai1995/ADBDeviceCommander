"""
core.appmgr —— 应用管理动作（纯逻辑：动作白名单 + 命令构造）
=============================================================
前端「应用管理」面板的每个按钮对应这里一条动作。设计要点：

1. **动作白名单**：只认 ACTIONS 里列出的键。前端传别的字符串一律拒绝，
   绝不把它拼进命令 —— 否则一个伪造的 js_api 调用就能下发任意 shell。
2. **包名白名单**：复用与性能测试相同的严格正则 `^[A-Za-z0-9_][A-Za-z0-9_.]*$`。
   包名是设备/前端可控输入，含空格或 shell 元字符时直接拒绝。
3. **列表 argv，不拼 shell 字符串**：`command_for()` 返回的是 token 列表，
   由调用方 `[adb, -s, serial, "shell"] + tokens` 交给 subprocess。即使某个
   token 里混进元字符，也不会被设备端 shell 解释（参数位置固定）。
4. **launch 用 monkey 而非 am start**：monkey 只需包名就能起 LAUNCHER Activity，
   不必先查主 Activity 名（各家 ROM 差异大）；`am start` 无法只靠包名启动。
"""
import re

# 与 perf_service._PKG_RE 保持一致（刻意各自持有，避免 core 反向依赖 backend）。
# \Z 而非 $：尾部换行不能被当成合法包名拼进设备端 shell（详见 monkey 同款注释）。
_PKG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.]*\Z")

# 动作 -> (中文名, 是否破坏性操作)。破坏性操作前端要二次确认。
ACTIONS = {
    "launch": ("启动", False),
    "force_stop": ("强制停止", False),
    "clear": ("清除数据", True),
    "disable": ("停用", True),
    "enable": ("启用", False),
    "uninstall": ("卸载", True),
}

# 每个动作的设备端命令 token 列表；{pkg} 占位在 build() 里替换为已校验的包名。
_COMMANDS = {
    "launch": ["monkey", "-p", "{pkg}", "-c",
               "android.intent.category.LAUNCHER", "1"],
    "force_stop": ["am", "force-stop", "{pkg}"],
    "clear": ["pm", "clear", "{pkg}"],
    "disable": ["pm", "disable-user", "--user", "0", "{pkg}"],
    "enable": ["pm", "enable", "{pkg}"],
    "uninstall": ["pm", "uninstall", "{pkg}"],
}


def valid_package(pkg):
    """包名是否合法（严格白名单）。"""
    return bool(pkg) and bool(_PKG_RE.match(str(pkg)))


def is_destructive(action):
    """该动作是否需要前端二次确认；未知动作一律按破坏性处理（保守）。"""
    return ACTIONS.get(action, ("", True))[1]


def build(action, pkg):
    """把动作 + 包名转成 shell token 列表；非法输入返回 None。

    调用方必须把 None 当「参数错误」拒绝，而不是拿它去起 adb 进程。
    """
    if action not in _COMMANDS or not valid_package(pkg):
        return None
    return [tok.replace("{pkg}", str(pkg)) for tok in _COMMANDS[action]]


def describe(action):
    """动作的中文名，未知动作返回空串。"""
    return ACTIONS.get(action, ("", False))[0]
