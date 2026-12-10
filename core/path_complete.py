r"""core.path_complete —— 指令台 Tab 路径补全的纯逻辑（本地文件系统）。

背景
----
指令台的 Tab 补全原先只补「命令第一个词」，输入 `cd D:\Data\E_Tool\des` 时按
Tab 毫无反应——用户以为「不能补全」。本模块补上**路径**那一半：识别光标左侧
的 token 是否是路径，拆出「目录部分 + 名称前缀」，scandir 目录列出匹配项。

设计约束
--------
* **纯逻辑、可单测**：分词 / 拆分路径 / 判断绝对路径都不看运行平台，Windows
  风格路径（`C:\...` / UNC）在 Linux CI 上也能得到一致答案；只有真正 scandir
  那一步用本机 os.scandir（测试里传临时目录即可）。
* **只读**：只做 os.scandir，不执行命令、不写文件。本地文件系统浏览等价于
  用户自己打开文件管理器，无额外攻击面。
* **有界**：候选数量封顶（MAX_CANDIDATES），目录不存在 / 无权限时返回空，
  绝不因一次 Tab 让前端卡住。
"""
from __future__ import annotations

import ntpath
import os

# 单次补全返回的最大候选数（防止大目录一次塞爆前端）
MAX_CANDIDATES = 200


def current_token(text, cursor):
    """取光标左侧正在输入的 token，返回 ``(token, start)``。

    只认空白为分隔；带引号的 token（路径含空格，如 `"C:\\Program Files"`) 视为
    一个整体——引号内的空格不分词。start 是 token 在原串中的下标，供前端
    精确替换（不能整段重写输入框，否则光标后的内容会丢）。
    """
    s = (text or "")[:max(0, int(cursor or 0))]
    if not s:
        return "", 0
    i = len(s) - 1
    quote = None
    # 从光标往回找未被引号包住的空白
    start = 0
    k = 0
    while k <= i:
        ch = s[k]
        if quote:
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch.isspace():
            start = k + 1
        k += 1
    return s[start:], start


def looks_like_path(token):
    """token 是否像本地路径（而非命令名 / 参数）。

    命中任一即视为路径：含 `/` 或 `\\`、以 `~` 开头、以 `.` 开头（`.`/`..`/
    `.\\`/`./`）、Windows 盘符（`C:`）、UNC（`\\\\server`）。纯词（如 `cd`、
    `adb`、 `-v`）返回 False，交给命令名 / 参数那套补全。
    """
    t = (token or "").strip().strip('"').strip("'")
    if not t:
        return False
    if "/" in t or "\\" in t:
        return True
    if t.startswith("~"):
        return True
    if t.startswith("."):
        return True
    return len(t) >= 2 and t[1] == ":" and t[0].isalpha()


def split_path(token, cwd):
    """把路径 token 拆成 ``(dir_abs, prefix, sep, head)``。

    * dir_abs —— 要扫描的目录（已绝对化，`~` 会展开成用户主目录）；
    * prefix  —— 该目录下待匹配的名称前缀（大小写不敏感）；
    * sep     —— 补全目录项时追加的分隔符（Windows `\\`，其余 `/`）；
    * head    —— token 里最后一个分隔符及其之前的部分（含原文），前端据此
      拼回候选；无分隔符时为空串。

    纯逻辑：Windows 绝对路径按 ntpath 判定，Linux 上同样成立。
    """
    t = (token or "").strip()
    # 去掉包裹引号（路径含空格时前端会用引号包住）。左右分开剥：用户可能
    # 只输了左引号就按 Tab（`cd "C:\Program Files\Gi<Tab>`），不剥的话盘符
    # 判断失败，目录被当成相对 cwd 的怪路径，永远列不出候选。
    if t[:1] in ('"', "'"):
        t = t[1:]
    if t[-1:] in ('"', "'"):
        t = t[:-1]
    sep = "\\" if os.name == "nt" else "/"
    # 找最后一个分隔符（两种都认，PowerShell 也接受正斜杠）
    pos = max(t.rfind("/"), t.rfind("\\"))
    if pos < 0:
        head, prefix = "", t
    else:
        head, prefix = t[:pos + 1], t[pos + 1:]
    # 绝对化目录部分：`~` 先展开成主目录；盘符 / UNC / 本机根路径原样用，
    # 其余相对 cwd。不展开的话 `~\docs<Tab>` 永远列不出东西——PowerShell
    # 自己会展开 `~`，但补全扫描发生在 Python 这一侧。
    if head.startswith(("~/", "~\\")):
        dir_abs = os.path.expanduser(head)
    elif not head:
        dir_abs = cwd or os.getcwd()
    elif _is_absolute(head):
        dir_abs = head
    else:
        dir_abs = os.path.join(cwd or os.getcwd(), head)
    return dir_abs, prefix, sep, head


def _literal_head(token):
    """token 里最后一个路径分隔符及其之前的原文（保留引号，不做任何净化）。

    与 split_path 的 head 区别：这里**不剥引号**，因为返回给前端的候选要能
    直接整段替换用户输入的原 token。`"C:\\Program Files\\Gi` 的前缀必须仍是
    `"C:\\Program Files\\`，否则替换后引号与目录全丢。
    """
    t = token or ""
    pos = max(t.rfind("/"), t.rfind("\\"))
    return t[:pos + 1] if pos >= 0 else ""


def _is_absolute(path):
    """盘符 / UNC / 本机根路径都算绝对（跨平台判定，供单测用）。"""
    s = str(path)
    if ntpath.isabs(s):
        return True
    # POSIX 根（在 Windows 上 ntpath.isabs('/x') 也为真，这里兜 Linux 语义）
    return s.startswith("/") and not s.startswith("//")


def list_candidates(dir_abs, prefix, sep, limit=MAX_CANDIDATES):
    """scandir 目录，返回按「目录优先 + 名称序」排列的候选补全串。

    目录项追加 sep 后缀（补完可直接接着输子路径）；文件项不加。前缀匹配大小写
    不敏感。异常（不存在 / 无权限 / 非目录）一律返回空列表。
    """
    low = (prefix or "").lower()
    dirs, files = [], []
    try:
        with os.scandir(dir_abs) as it:
            for entry in it:
                try:
                    name = entry.name
                except OSError:
                    continue
                if low and not name.lower().startswith(low):
                    continue
                try:
                    is_dir = entry.is_dir()
                except OSError:
                    is_dir = False
                (dirs if is_dir else files).append(name + (sep if is_dir else ""))
    except OSError:
        return []
    dirs.sort(key=lambda s: s.lower())
    files.sort(key=lambda s: s.lower())
    return (dirs + files)[:max(0, int(limit or MAX_CANDIDATES))]


def complete(text, cursor, cwd):
    """一次完整补全：定位 token → 判归属 → 列候选。

    返回 ``{"is_path": bool, "items": [...], "start": int, "token": str}``。

    items 是**可直接整段替换 token** 的完整候选：目录前缀（``D:\\Data\\``）会
    原样拼回候选，前端按 start 替换 [start, cursor) 即可，不会把用户已输入的
    目录吃掉。旧的「只回名称」契约会让 `cd D:\\Te<Tab>` 变成 `cd Test/`。

    职责划分（关键）：
      * **第一个词**且不带路径特征 → is_path=False，交给前端的命令名补全；
      * **后续词**（命令的参数位）一律尝试路径补全——`cd desk` 的 `desk` 是
        相对当前目录的纯词，也该补出 `desktop/`。参数位补路径即便偶尔无匹配
        也无害（前端回退命令名补全即可）；
      * 第一词本身带路径特征（`./`、`D:\\`、`~`）→ 也走路径补全。

    这样「命令名补全」与「路径补全」各管一段，用户敲 `cd <Tab>` 有反应，
    空行敲 `ad<Tab>` 仍补出 `adb`。
    """
    token, start = current_token(text, cursor)
    before = (text or "")[:start].strip()
    if not before and not looks_like_path(token):
        return {"is_path": False, "items": [], "start": start, "token": token}
    dir_abs, prefix, sep, _head = split_path(token, cwd)
    items = list_candidates(dir_abs, prefix, sep)
    head_text = _literal_head(token)
    if head_text and items:
        items = [head_text + it for it in items]
        # 整段带引号的路径（含空格）：候选也要补回右引号，替换后才是一个
        # PowerShell 能解析的字面量。只开了引号还没闭合时保持原样，用户继续输。
        quote = token[:1]
        if quote in ('"', "'") and token[-1:] == quote:
            items = [it + quote for it in items]
    return {"is_path": True, "items": items, "start": start, "token": token}
