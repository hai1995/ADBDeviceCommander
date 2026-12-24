"""backend.controllers.commands —— 指令执行 / 保存 / 导入导出 / 自定义"""

import contextlib
import re

from backend.controller import (
    _EXIT_RE,
    SHELL_INTERACTIVE_RE,
    batch_command,
    datetime,
    get_pref,
    is_subshell_command,
    json,
    merge_adb_shell_commands_detailed,
    merge_builtins,
    needs_device,
    os,
    program_dir,
    root_intent,
    root_state,
    run_batch,
    save_user_commands,
    tempfile,
    time,
    transform,
    unique_path,
    uuid,
)
from core import path_complete
from core import runtime_log as _rlog
from core.commands import ensure_unique_ids
from core.constants import is_usable
from core.longpath import long_path, path_isdir

# adb 服务端维护命令：会杀掉 / 重启 adb server，执行期间必须暂停自动轮询
# （见 DeviceManager.pause_adb）。只认服务端级操作，普通 `adb devices` 不算。
#   * `adb kill-server` / `adb start-server`（含 powershell 调用写法）；
#   * `taskkill ... adb.exe`（「重启ADB」内置命令的第一条）。
_ADB_SERVER_OP_RE = re.compile(
    r"(?:^|[\s\"'])(?:kill-server|start-server)\b"
    r"|taskkill\b[^\n]*\badb(?:\.exe)?\b",
    re.IGNORECASE)

# 厂商命令退出码误报兼容：部分车机 ROM 的认证 / 配置类命令（典型如
# `adb shell auth` 输出 success 后仍返回 126）实际已成功执行，但 adb 会把
# 远端非 0 退出码原样传回，PowerShell `$?` 因此为 False。若最后一行明确
# 报告成功且不含失败措辞，按成功处理，避免右上角误弹「命令失败」。
_SUCCESS_OUTPUT_RE = re.compile(
    r"(?i)^\s*(?:\[\s*)?(?:success(?:ful(?:ly)?)?|done|passed|ok|"
    r"操作成功|执行成功|成功)(?:\s*[\]!.:：)）\-]|$)")
_FAILURE_OUTPUT_RE = re.compile(
    r"(?i)\b(?:fail(?:ed|ure)?|error|exception|denied|not found|unable|"
    r"invalid|cannot|can't)\b|失败|错误|异常|拒绝|未找到|无法")
# 终端颜色 / 光标控制序列：adb / 设备侧程序 / PowerShell 都可能夹带，
# 直接匹配会被开头控制字符破坏 `^success` 的锚点（用户反馈 auth 明明 success
# 却仍被判失败）。
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)")
_INVISIBLE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufeff\u200b-\u200d\u2060]")


def _clean_output_line(raw) -> str:
    """去 ANSI 控制序列 / 不可见字符（BOM、零宽、裸控制符）后的输出行。"""
    text = _ANSI_ESCAPE_RE.sub("", str(raw))
    text = _INVISIBLE_RE.sub("", text)
    return text.strip()


def _output_reports_success(sess):
    """命令输出是否明确报告成功（用于纠正厂商退出码误报）。

    从最后一行往回找第一条「有结论」的行：遇到成功行才算成功，遇到失败行立即
    判失败；中间夹着无关的提示 / 空洞控制行（终端转义残留、PowerShell 附注等）
    跳过。这样即使 success 后面跟着一行不可见控制字符，也不会被误判成失败；
    而 `success` 后面又明确报错时仍然按失败处理。
    """
    try:
        fn = getattr(sess, "recent_output", None)
        lines = fn() if callable(fn) else []
    except Exception:  # noqa: BLE001  读取输出快照失败时保持原有判定
        return False
    cleaned = [_clean_output_line(x) for x in (lines or [])]
    for last in reversed(cleaned):
        if not last:
            continue
        if _FAILURE_OUTPUT_RE.search(last):
            return False
        if _SUCCESS_OUTPUT_RE.search(last):
            return True
    return False


class CommandMixin:
    """快捷指令：执行、保存、导入导出、自定义、停止。"""

    DEFAULT_CMD_TIMEOUT = 0   # 不限制；由 config.json 的 cmd_timeout 覆盖

    def run_command(self, cmd_id, ws=None):
        """下发一条快捷指令（可多设备循环，线程内执行）。

        ws：指令台工作区（子 tab）id。不同工作区各自一条会话、各自一把执行锁，
        因此两个工作区可以真的同时在跑；省略即默认工作区（历史行为不变）。
        """
        if self.state.shutting_down:
            return {"ok": False}
        cmd_obj = next(
            (c for c in self.state.commands if c.get("id") == cmd_id), None)
        if cmd_obj is None:
            self._push_status("err", f"⚠ 未找到命令：{cmd_id}")
            return {"ok": False}
        # 会话可能在后台预热中（boot 不再同步等 PowerShell 冷启）：真正的创建/
        # 等待放在 _execute worker 里（_ws_session），绝不阻塞 UI 线程；这段时间
        # 点的命令会排队到会话就绪后立即执行，而不是误报「会话尚未初始化」。
        # 命中一次计一次使用频次（驱动「常用命令靠前」排序）
        self._bump_click(cmd_id)
        self.workers.spawn(None, self._execute, cmd_obj, self._ws_id(ws))
        return {"ok": True}

    def save_commands(self, commands):
        """前端维护的命令（界面增删改后）整体回写 commands.json。

        commands 已是归一化结构（仅用户自定义命令；前端已过滤掉内置默认）。
        后端只负责原子写回与内存态同步（state.commands），不重新归一化——
        前端持有的就是界面真实展示的命令，直接写回能完整保留 clickCount，
        避免下次启动「常用命令靠前」排序被重置。失败回 err 状态并 ok=False。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        # None 视为空列表（历史契约：清空命令库）；int/bool/dict 等非列表值
        # 会在下面的 enumerate(commands or []) 抛 TypeError，且可能已经写盘，
        # 在落盘前先挡住，保持一致的错误提示。
        if commands is not None and not isinstance(commands, (list, tuple)):
            return {"ok": False, "reason": "命令列表格式不正确"}
        ok, err = save_user_commands(commands)
        if not ok:
            self._push_status("err", f"⚠ 保存命令失败：{err}")
            return {"ok": False, "reason": err}
        # 同步内存态：用户命令并入内置默认，保持与 boot 后一致，使后续
        # run_command / 点击计数基于最新列表（state.commands 是 run_command 的来源）。
        user_cmds = []
        seen_ids = set()
        for idx, c in enumerate(commands or []):
            if isinstance(c, dict):
                c = dict(c)
                c.pop("builtin", None)
                # id 必须是可哈希的非空 str：ensure_unique_ids / merge_builtins
                # 都把 id 塞进 set（`cid not in used` / `{c.get("id")}`），
                # 若前端/手工 json 传来 list/dict 型 id 会抛 TypeError:
                # unhashable，而此刻文件已写成功 → RPC 报错但磁盘已改，状态
                # 不一致。按与导入路径同一规则归一（数字→串、其它→空串）。
                if not isinstance(c.get("id"), str):
                    c["id"] = self._norm_cmd_id(c.get("id"))
                # ensure_unique_ids 只处理「非空重复 id」，空串会被 continue 跳过，
                # 于是多条 list/dict/空 id 命令会共用 ""、run_command 全命中第一条。
                # 这里在归一阶段就补一个稳定唯一 id（与 normalize_commands 的
                # autoN 风格一致），后续 ensure_unique_ids 再管非空重复。
                if not c.get("id") or c["id"] in seen_ids:
                    auto = f"auto{idx + 1:d}"
                    while auto in seen_ids:
                        auto += "_"
                    c["id"] = auto
                seen_ids.add(c["id"])
                user_cmds.append(c)
        # 前端/导入可能带来重复 id：run_command 按 id 取第一条，重复会让
        # 「点第二张卡片跑第一条命令」。load 路径有 ensure_unique_ids 兜底，
        # 但那是下次启动才生效——当次会话必须在这里同步修好。
        ensure_unique_ids(user_cmds)
        # 与 import_commands 同一规则归一 delay：前端保存的命令同样可能带
        # 非数字 delay（用户手改 json / 脏数据），若原样进 state.commands，
        # _run_entries 里 int("500ms") 抛 ValueError 会中断当前设备后续命令。
        # load 路径的 normalize_commands 下次启动才生效，当次会话必须这里兜底。
        self._normalize_delays(user_cmds)
        self.state.commands = merge_builtins(user_cmds)
        # 用 user_cmds 的长度而不是 len(commands)：commands 为 None 时后者
        # 直接 TypeError —— 而此刻文件其实已经写成功了，用户看到的是一条
        # 「保存失败」似的异常，重试还是同样的结果。顺带也扣掉了非对象条目。
        self._push_status("ok", f"✓ 命令已保存（{len(user_cmds):d} 条）")
        return {"ok": True}

    def export_commands(self):
        """导出用户自定义命令（界面维护的命令，已过滤内置默认），供备份 / 分享。

        返回归一化结构（与 import_commands 互为逆操作）：仅用户命令，
        含 id / name / labels / commands / clickCount / inputOnly。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        user_cmds = []
        for c in (self.state.commands or []):
            d = c if isinstance(c, dict) else vars(c)
            if d.get("builtin"):
                continue
            user_cmds.append({
                "id": d.get("id"),
                "name": d.get("name"),
                "labels": d.get("labels") or ["其他"],
                "commands": d.get("commands") or [],
                "clickCount": d.get("clickCount") or 0,
                "inputOnly": bool(d.get("inputOnly")),
                # 备注（可选）：支持换行，导出/导入后恢复原样。
                # 只接受非空字符串 —— 用户手写 json 里 "note": 123 这类
                # 类型错误不能让导出产物坏掉；空串也不写（保持文件干净）。
                **({"note": d["note"]} if isinstance(d.get("note"), str)
                                        and d["note"].strip() else {}),
                # 自定义按钮配色：导出要能完整带去别人的机器上，否则备份
                # 恢复后「颜色没了」；没有配色的命令不写空字段。
                **({"bg": d["bg"]} if d.get("bg") else {}),
                **({"fg": d["fg"]} if d.get("fg") else {}),
            })
        return {"ok": True, "commands": user_cmds, "count": len(user_cmds)}

    def export_commands_save(self):
        """把导出的命令写入「程序运行处」目录并返回本地路径（前端可 open_local_file）。

        默认落在程序所在目录（exe 旁 / 开发态项目根），用户不指定路径时
        即可在程序同目录找到备份文件；该目录不可写时回退系统临时目录。
        """
        data = self.export_commands()
        if not data.get("ok"):
            return data
        text = json.dumps(data["commands"], ensure_ascii=False, indent=2)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"commands_export_{ts}.json"
        primary = program_dir()
        # 先试程序目录，**真的写不进去才**退到系统临时目录。早前只判断
        # makedirs 有没有抛错：程序装在 Program Files 这类只读位置时目录本来
        # 就在，makedirs 一声不响地成功，"回退" 永远不触发 —— 用户点「导出
        # 备份」只得到一句 Permission denied，而导出恰恰是他换电脑前最需要
        # 做的事。unique_path：同一秒内连点两次不会把第一份覆盖掉。
        last_err = ""
        for out_dir in (primary, tempfile.gettempdir()):
            try:
                os.makedirs(long_path(out_dir), exist_ok=True)
                path = unique_path(os.path.join(out_dir, name))
                with open(long_path(path), "w", encoding="utf-8") as f:
                    f.write(text)
            except OSError as e:
                last_err = str(e)
                continue
            return {"ok": True, "path": path,
                    "note": ("程序目录不可写，已改存到临时目录"
                             if os.path.normcase(out_dir)
                             != os.path.normcase(primary) else "")}
        return {"ok": False, "reason": f"写入失败：{last_err}"}

    def _dialog_types(self, pairs):
        """把 ((描述, 通配符), ...) 转成当前 pywebview 版本接受的 file_types。

        pywebview 在 5.x 之前 / 之后改了 file_types 格式：

        * 旧版(<5)：期望 ``(('描述', '*.ext'), ...)`` 这样的元组；
        * 新版(>=5)：期望 ``('描述 (*.ext)', ...)`` 这样的字符串，内部用
          ``re.search`` 解析。

        若按旧版元组传给新版，``parse_file_type`` 会对「元组」做正则匹配，
        抛出 ``TypeError: expected string or bytes-like object`` —— 正是
        Windows 下导入报错的根因。这里运行时探测一次，生成正确格式。
        """
        pairs = tuple(pairs)
        try:
            from webview.util import parse_file_type
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            # 拿不到探测函数时，回退到兼容性最好的「字符串格式」
            return tuple(f"{desc} ({ext})" for desc, ext in pairs)
        # 探测新版字符串格式是否可用：能解析字符串就说明是新版
        try:
            parse_file_type("探测 (*.json)")
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            # 解析失败 -> 旧版，用元组格式
            return pairs
        # 新版：拼成 '描述 (*.ext)' 字符串
        return tuple(f"{desc} ({ext})" for desc, ext in pairs)

    def _open_dialog(self, pairs, label="", multiple=False, directory=None):
        """弹原生「打开文件」对话框，返回选中文件路径；取消 / 不可用返回空串。

        统一收口各版本的 create_file_dialog 签名差异与取消语义，调用方只需
        判断返回是否为空。

        `directory` 是对话框的初始目录；None（默认）= 程序目录。上传页传入记住
        的上次目录，避免每次都从默认位置重新翻。调用方需确保传进来的路径是
        存在的目录（见 file_upload_pick 里的 path_isdir 校验）。

        `multiple=True` 时返回**路径列表**（取消 / 不可用为 `[]`）。上传走这条路
        而不是 `<input type=file>`：浏览器控件只给 File 对象、拿不到本地路径，
        只能把整个文件的字节搬过 js_api 桥；几百 MB 的文件光序列化就要几十秒，
        会把桥堵死（同一时刻的 take_events 轮询拿不到进度事件，用户看到的就是
        「进度条不动」+「请求超时（15s）」）。原生对话框给的是路径，后端直接
        `adb push` 该路径，一个字节都不用跨桥。
        """
        empty = [] if multiple else ""
        try:
            import webview
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            self._push_status("warn", f"⚠ 当前环境不支持原生文件对话框：{e}")
            return empty
        win = getattr(self, "window", None)
        try:
            if win is None and hasattr(webview, "active_window"):
                win = webview.active_window()
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            win = None
        if win is None or not hasattr(win, "create_file_dialog"):
            self._push_status("warn", "⚠ 当前环境不支持原生文件对话框")
            return empty
        ft = self._dialog_types(pairs)
        # 初始目录：调用方记住的目录优先；没给 / 失效则回退程序目录。
        if not directory or not path_isdir(directory):
            directory = str(program_dir())
        try:
            files = win.create_file_dialog(
                webview.OPEN_DIALOG, directory=directory,
                allow_multiple=multiple, file_types=ft)
        except TypeError:
            # 不同版本签名略有差异，做一次位置参数兜底
            try:
                files = win.create_file_dialog(
                    webview.OPEN_DIALOG, directory, multiple, None, ft)
            except TypeError:
                # 最后一层兜底同样要兜住异常：否则 create_file_dialog 再抛一次
                # 就冒到 js_api 桥接，用户看到的是「调用后端失败：...」这种
                # 与「打开对话框」毫无关系的提示。
                try:
                    files = win.create_file_dialog(
                        webview.OPEN_DIALOG, directory, multiple)
                except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                    self._push_status("warn", f"⚠ 打开文件对话框失败：{e}")
                    return empty
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            self._push_status("warn", f"⚠ 打开文件对话框失败：{e}")
            return empty
        if not files:
            return empty
        # GTK / QT 在单选时直接回字符串而不是列表，两种都要认（见 import_commands_dialog）
        items = ([str(x) for x in files if x] if isinstance(files, (list, tuple))
                 else [str(files)])
        if multiple:
            return items
        return items[0] if items else ""

    def import_commands_dialog(self):
        """弹出原生文件选择框（默认定位到程序目录），读取 JSON 并导入合并。

        对话框复用 _open_dialog：早前这里另抄了一份（连三种签名兜底一起抄），
        两处随即开始漂移 —— _open_dialog 早已兼容「后端返回字符串而不是列表」
        （GTK / QT 在 allow_multiple=False 时正是如此），这份没有，于是
        `files[0]` 取到的是**路径的第一个字符**，接着报
        「读取文件失败：[Errno 2] No such file or directory: 'C'」。
        取消选择时返回 reason="cancelled"，调用方可据此静默忽略。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        path = self._open_dialog((("JSON 命令备份", "*.json"),
                                  ("所有文件", "*.*")))
        if not path:
            return {"ok": False, "reason": "cancelled"}
        try:
            # utf-8-sig：用户在记事本里「另存为 UTF-8」会写入 BOM，而
            # json.loads 遇 \ufeff 直接报 "Unexpected UTF-8 BOM" —— 一个看不见的
            # 字符就让导入失败，且错误信息完全指不到真正原因。utf-8-sig 同时
            # 兼容无 BOM 的普通 UTF-8（与 config.json / 命令库的读法一致）。
            with open(long_path(path), encoding="utf-8-sig") as f:
                text = f.read()
        except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return {"ok": False, "reason": f"读取文件失败：{e}"}
        return self.import_commands(text)

    def import_commands(self, payload):
        """导入命令（备份 / 分享文件）。payload 可为：
          * 列表：[{id,name,labels,commands,...}, ...]
          * 字典：{"commands": [...]}
          * 上述结构的 JSON 字符串
        按 id 合并：已存在则覆盖，不存在则新增（缺失 id 自动生成）。
        导入后整体回写 commands.json 并同步内存态。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        if isinstance(payload, str):
            try:
                # 前端 / 第三方工具传进来的字符串可能带 BOM（记事本另存为 UTF-8），
                # json.loads 对 \ufeff 直接报 "Unexpected UTF-8 BOM"。
                payload = json.loads(payload.lstrip("\ufeff"))
            except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                return {"ok": False, "reason": f"JSON 解析失败：{e}"}
        if isinstance(payload, dict) and "commands" in payload:
            incoming = payload.get("commands") or []
        elif isinstance(payload, list):
            incoming = payload
        else:
            incoming = []
        incoming = [c for c in (incoming or []) if isinstance(c, dict)]
        if not incoming:
            return {"ok": False, "reason": "没有可导入的命令"}
        existing = {}
        for c in (self.state.commands or []):
            d = c if isinstance(c, dict) else vars(c)
            if d.get("builtin"):
                continue
            existing[d.get("id")] = d
        added = 0
        for c in incoming:
            cid = self._norm_cmd_id(c.get("id"))
            if not cid:
                cid = "u_" + uuid.uuid4().hex[:10]
            c = dict(c)
            c["id"] = cid
            if cid not in existing:
                added += 1
            existing[cid] = c
        merged = list(existing.values())
        ok, err = save_user_commands(merged)
        if not ok:
            return {"ok": False, "reason": err}
        user_cmds = []
        for c in merged:
            cc = c if isinstance(c, dict) else vars(c)
            cc = dict(cc); cc.pop("builtin", None)
            user_cmds.append(cc)
        # 导入的命令可能带非数字 delay（int() 会在执行时抛 ValueError），
        # 也可能与已有命令同 id（点第二条跑第一条）。这里就地归一当次会话。
        ensure_unique_ids(user_cmds)
        self._normalize_delays(user_cmds)
        self.state.commands = merge_builtins(user_cmds)
        self._push_status("ok", f"✓ 已导入命令（新增 {added:d} 条，共 {len(merged):d} 条用户命令）")
        return {"ok": True, "added": added, "total": len(merged)}

    @staticmethod
    def _norm_cmd_id(raw_id):
        """命令 id 归一化（与 core.commands.normalize_commands 同一规则）。

        导入的备份可能来自手写 json：`"id": 1`（数字）。不归一化的话它会以
        整数 1 作为合并键，与内存态里的 "1" 各占一条 —— 文件里存下两条只差
        一个引号的同 id 命令，下次启动时后一条被判重名、静默改成 auto2，
        用户看到的是「导入成功，但那条命令莫名其妙重复出现」。
        """
        if isinstance(raw_id, str):
            return raw_id.strip()
        if isinstance(raw_id, (int, float)) and not isinstance(raw_id, bool):
            return str(raw_id)
        return ""

    @staticmethod
    def _normalize_delays(cmds):
        """把每条命令的 delay 规整成非负 int（原地），避免执行时 int() 抛错。

        导入的手写 json 里 delay 可能是 "500ms" / "abc" / 负数 / None；
        _execute 用 int(delay) 做 Start-Sleep 的毫秒数，坏值会抛 ValueError
        中断整批命令（连后续设备都不跑）。load 路径的 normalize_commands 会
        处理，但导入的当次会话绕过了它，故在这里就地兜底。
        """
        for c in cmds:
            if not isinstance(c, dict):
                continue
            entries = c.get("commands")
            if not isinstance(entries, list):
                continue
            for e in entries:
                if not isinstance(e, dict):
                    continue
                try:
                    d = int(e.get("delay", 0) or 0)
                except (TypeError, ValueError, OverflowError):
                    d = 0
                e["delay"] = max(0, d)

    def load_commands(self):
        """返回当前完整命令列表（用户命令 + 内置默认，已 merge_builtins 归一化）。

        前端用于导入 / 外部改动后刷新界面（避免重启应用）。
        """
        if self.state.shutting_down:
            return {"ok": False, "reason": "shutting_down"}
        out = []
        for c in (self.state.commands or []):
            d = c if isinstance(c, dict) else vars(c)
            out.append(dict(d))
        return {"ok": True, "commands": out}

    def run_custom(self, text, ws=None):
        """执行自定义命令：与快捷指令同源——按受控设备逐台循环并通过
        adb_inject.transform 自动注入 `-s <serial>`，彻底告别
        "more than one device/emulator"。纯 PC 脚本（不含 adb/scrcpy）
        走单次执行旁路。

        ws：指令台工作区（子 tab）id，省略即默认工作区。
        """
        if text is not None and not isinstance(text, str):
            return {"ok": False, "reason": "命令内容必须是文本"}
        text = (text or "").strip()
        if not text:
            self._push_status("warn", "⚠ 请输入要执行的命令。")
            return {"ok": False}
        if self.state.shutting_down:
            self._push_status("warn", "⚠ 程序正在关闭，命令未执行。")
            return {"ok": False}
        # 会话未就绪（后台预热中）时同样交给 _execute worker 等待创建完成，
        # 不在 UI 线程阻塞、也不误报「会话尚未初始化」。
        # 复用 _execute 的「按设备展开 + transform + shell 合并」完整链路
        self.workers.spawn(None, self._execute, {
            "id": "__custom__", "name": "自定义命令", "commands": [{"command": text}],
        }, self._ws_id(ws))
        return {"ok": True}

    def cmd_cwd(self, ws=None):
        """返回某工作区会话的当前工作目录（前端 prompt 初始化 / 兜底用）。

        平时 prompt 由 sentinel|path 事件实时更新；但首次进界面、或事件丢失时
        前端拿不到路径。这里给一条同步拉取通道，让「当前路径」始终可见。
        会话尚未创建时回落到程序根目录（与 ShellSession 的 start_dir 一致）。
        """
        wid = self._ws_id(ws)
        sess = self._ws_session(wid, create=False)
        cwd = (getattr(sess, "current_dir", None) or "").strip() if sess else ""
        return {"ok": True, "cwd": cwd or program_dir(), "ws": wid}

    def cmd_complete(self, text, cursor, ws=None):
        """指令台 Tab 路径补全：按当前工作目录列出光标处 token 的候选。

        text/cursor 是输入框全文与光标位置（前端传 selectionStart），据此定位
        正在输入的 token；非路径 token（命令名 / 参数）返回 is_path=False，让
        前端继续走本地命令名补全。只读 scandir，候选有上限，无异常外泄。
        """
        wid = self._ws_id(ws)
        sess = self._ws_session(wid, create=False)
        cwd = (getattr(sess, "current_dir", None) or "").strip() if sess else ""
        cwd = cwd or program_dir()
        # 尽力服务（best-effort）：Tab 补全是辅助查询，任何异常都静默降级成
        # 「无候选」，绝不返回 ok=False 去触发前端报错打扰用户——补全失败时
        # 用户只是按了 Tab 没反应，弹错误反而莫名其妙。
        try:
            result = path_complete.complete(text, cursor, cwd)
        except Exception:  # noqa: BLE001  Tab 补全绝不能把异常抛给前端
            result = {"is_path": False, "items": [], "start": 0, "token": ""}
        result["ok"] = True
        result["ws"] = wid
        return result

    def stop_run(self, ws=None):
        """终止**指定工作区**的当前命令（等价 Tk 版 ctrl+c / 停止）。

        ws 是关键：工作区 1 正在跑长命令时，用户在工作区 2 点「停止」只应停掉
        工作区 2 自己的那条 —— 一律停 self.session 会顺手掐掉另一个工作区的活。
        """
        wid = self._ws_id(ws)
        sess = self._ws_session(wid, create=False)
        if sess is not None:
            self._ws_status("err", "⏹ 已发送停止信号，正在终止当前命令…")
            with contextlib.suppress(Exception):
                sess.kill()
        else:
            self._ws_status("warn", "当前没有正在运行的命令。")
        self._sync_stop_state(interactive=False, ws=wid)
        return {"ok": True}

    def _execute(self, cmd_obj, ws=None):
        """执行一条快捷指令：按需逐设备循环 + 每条命令带 delay。

        用户命令「单飞」：**同一工作区内**同一时刻只允许一条命令真正执行
        （每个工作区一把 _ws_lock，排队），后续命令等上一条结束后再跑——避免
        连点多条时输出交错混淆；也保证 stop_run 的语义是「停掉当前这一条」。
        不同工作区之间互不排队（各自独立的会话与锁）。shutdown 后排队任务直接
        放弃，不再往已终止的会话里写命令。

        整体兜异常：命令下发链路（transform / 会话 / 设备快照）任何未预期错误
        都只转化为一条错误状态，绝不让 worker 线程裸抛到 threading.excepthook
        （那只会落一份崩溃日志，用户在界面上看不到任何反馈）。
        """
        wid = self._ws_set_cur(ws)      # 线程局部：本线程内所有播报归到该工作区
        sess = self._ws_session(wid)
        try:
            with self._ws_lock(wid):
                if self.state.shutting_down or sess is None:
                    return
                busy, changed = self._ws_begin(wid)
                if changed:
                    self.bus.push("stop_state", {"running": busy})
                try:
                    try:
                        entries = cmd_obj.get("commands", [])
                        loop = needs_device(cmd_obj)
                        name = cmd_obj.get("name", "命令")
                        if loop:
                            serials = self.devices.selected_serials()
                            if not serials:
                                self._ws_status("err", self._no_device_hint(name))
                                return
                            # 是否给 adb/scrcpy 注入 -s：仅当「系统里可用设备不止一台」
                            # 时才需要。单设备时 adb 天然指向唯一设备，拼 -s 反而多余，
                            # 也可能在某些脚本里干扰参数解析；按用户诉求去掉。
                            # 注意判定依据是「全部可用设备数」而非「勾选数」——连了 2 台
                            # 但只勾 1 台时若省略 -s，adb 会报 "more than one device"。
                            inject = self._need_inject_serial()
                            for serial in serials:
                                self._ws_status("info", f"──── 设备: {serial} ────")
                                # 与自动轮询共用 adb I/O 锁：设备命令（adb shell /
                                # adb root / adb pull…）与每 5 秒一次的 `adb devices`
                                # 轮询不能同时压在一条 USB 链路上 —— 部分车机 adbd
                                # 在「shell + devices 并发」时会直接断链，现场表现正是
                                # 「不执行命令一直在线，一执行 adb 命令设备就掉线」。
                                # 文件管理早已挂在这把锁上（FileService 的 io_lock 就是
                                # 它），命令下发这条路径一直漏着。
                                # 轮询侧拿不到锁就跳过本轮（timeout=0.3），所以这里持锁
                                # 不会拖慢命令；裸 `adb shell` 进交互后，整段序列（含
                                # 后续直通命令）结束前同样保持持锁。
                                # 文件传输（FileService 用的同一把锁）或上一个命令还没
                                # 结束时，这里必须排队——不说一句就干等，用户看到的是
                                # 「点了执行没反应」，只会反复点。
                                lock = self.devices.adb_io_lock
                                if not lock.acquire(blocking=False):
                                    self._push_console(
                                        "info",
                                        "⏳ 设备 I/O 正忙（文件传输 / 上一条命令尚未结束），"
                                        "本条命令会在它结束后立即执行…")
                                    lock.acquire()
                                try:
                                    if not self._run_entries(entries, serial, inject=inject):
                                        break
                                finally:
                                    lock.release()
                        else:
                            self._ws_status(
                                "info", f"──── 执行「{name}」（无需指定设备）────")
                            self._run_entries(entries, None)
                    except Exception as ex:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
                        self._ws_status(
                            "err", f"⚠ 命令执行出现异常：{ex}")
                finally:
                    # 交互式 adb shell（`adb shell` 直通）结束后会话仍是交互态：此时
                    # 「停止」按钮必须继续亮着，用户才能把这条交互会话 kill 掉。
                    # AppState 的 busy 本就包含交互态，但没人通知它——这里在 end_run
                    # 之前按会话实际状态同步一次（交互态下 busy 不变，不会重复广播；
                    # 非交互命令照常由 end_run 熄灭按钮）。
                    self._sync_stop_state(ws=wid)
                    busy, changed = self._ws_end(wid)
                    if changed:
                        self.bus.push("stop_state", {"running": busy})
        finally:
            self._ws_clear_cur()

    def _no_device_hint(self, name):
        """「命令需要设备，却一台都不可下发」时的提示。

        设备离线 / 未授权 / 正在重连时 `selected_serials()` 同样是空，与「压根
        没勾选」表现一致。旧提示一律是「请先在左侧勾选设备」，于是用户会去点
        一个**已经勾好**的设备，反复几次也解决不了——真正要处理的是设备状态
        （授权弹窗没点、USB 掉了、adb 掉线）。
        """
        try:
            checked = [s for s, on in (self.devices.device_checked or {}).items()
                       if on]
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            checked = []
        if checked:
            return (f"⚠ 命令「{name}」需要设备，但已勾选的 {len(checked):d} 台当前都不可用（离线 / 未授权 / 正在重连）：{'、'.join(sorted(checked))}")
        return f"⚠ 命令「{name}」需要指定设备，请先在左侧勾选设备。"

    def _need_inject_serial(self):
        """系统里可用（state==device）设备数 > 1 时才给命令注入 -s。

        单设备场景下 adb / scrcpy 天然指向唯一设备，-s 是多余的；用户诉求是
        这种情形不再拼接。判定必须用「全部可用设备数」而不是已勾选数：连了
        多台但只勾一台时，省略 -s 会让 adb 报 "more than one device/emulator"，
        命令直接失败。统计口径与 selected_serials 一致（is_usable 判可用）。
        """
        try:
            states = getattr(self.devices, "device_state", {}) or {}
            usable = sum(1 for st in states.values() if is_usable(st))
            return usable > 1
        except Exception:  # noqa: BLE001  判定失败时保守注入（多假设，避免误省略）
            return True

    def _run_entries(self, entries, serial, inject=True):
        """逐条下发命令；adb shell 交互 / 合并 / delay 与 legacy 语义一致。
        返回 False 表示执行被中断（超时/停止），上层据此停止后续设备。

        inject=False 时不给 adb/scrcpy 拼 -s（单设备场景），但 serial 仍保留
        用于 root 切换保护等按设备判断的逻辑。
        """
        # 取局部引用：shutdown() 会把会话置空（kill 完再清引用），而本方法跑在
        # 后台 worker 里。用会话自身的话，关窗恰好发生在这条命令序列中途时，
        # 下一条命令会踩到 None 抛 AttributeError，被 _execute 翻译成一句
        # 「命令执行出现异常：'NoneType' object has no attribute 'run'」—— 关窗
        # 瞬间用户看到一条完全没有意义的报错。这里静默放弃即可。
        # 会话按**当前线程所属工作区**取（见 _ws_cur）：不同工作区各跑各的，
        # 谁也不会把命令塞进别人的 shell。
        sess = self._ws_session(self._ws_cur(), create=False)
        if sess is None:
            return False
        raw_cmds = [e.get("command", "") for e in entries]
        if serial and inject:
            raw_cmds = [transform(c, serial) for c in raw_cmds]
        merged = merge_adb_shell_commands_detailed(raw_cmds)
        timeout = self._cmd_timeout()
        failed = 0
        for cmd, end_idx in merged:
            if not cmd.strip():
                continue
            # 关窗 / 已开始收尾：剩下的命令不再下发（写进一个正在关闭的会话只会
            # 得到一串失败，用户还来不及看）
            if self.state.shutting_down:
                return False
            # root / unroot 切换保护（见 _skip_root_switch）：已在目标状态、
            # 或该设备有进行中的录屏 / 抓取时，本条命令不下发。
            if self._skip_root_switch(cmd, serial):
                continue
            stripped = cmd.strip()
            was_interactive = bool(sess.in_interactive_shell)
            # 交互式（直通）判定的三个来源：
            #   1. 已经在子 shell 里（上一轮 adb shell / powershell 的直通）；
            #   2. 裸 `adb shell`：后面几条已被 merge 合并，只剩单独一条时才直通；
            #   3. 裸 powershell / cmd / bash —— 这类命令没人合并，它在持久会话
            #      里另起一个进程抢走 stdin，后面每条的结束标记都被内层读走；
            #      `exit` 更是连标记一起丢掉再退出，外层永远等不到 → 死锁。
            interactive = (was_interactive
                           or bool(SHELL_INTERACTIVE_RE.match(stripped))
                           or is_subshell_command(stripped))
            if _ADB_SERVER_OP_RE.search(stripped):
                # 服务端维护窗口：暂停设备自动轮询。否则 server 不在时，下一次
                # 5s 轮询的 adb 客户端会自动拉起 server，与这里的 kill/start
                # 交叉执行，几秒内反复杀/拉，USB transport 被撕掉后设备可能
                # 再也回不来（现场：重启后设备短暂出现又 error: closed 消失）。
                self.devices.pause_adb()
            self._push_cmd(cmd)
            if interactive and not was_interactive:
                # 推在指令台而不是顶栏：用户此刻盯着就是这块面板，而且「后续命令
                # 去哪了」本身就是命令流的一部分，混进全局跑马灯很容易错过。
                self._push_console(
                    "info",
                    "» 已进入交互式 shell：后续命令直接送入该子 shell，"
                    "输入 exit 可退出并恢复逐条执行")
            is_batch = batch_command(stripped)
            external_rc = None
            if interactive:
                ok = sess.run(cmd, interactive=True)
                if ok and _EXIT_RE.match(stripped):
                    # `exit` 退出的是内层子 shell，外层会话仍然活着。不复位
                    # 直通态的话，之后每条命令都只能"盲写"（不写结束标记、
                    # 无法判断成败），等于把会话永久降级。
                    sess.leave_interactive()
                    # 子进程退出是异步生效的：紧接着写的命令有概率仍被投递给
                    # 正在退出的那个 shell，留一点间隔再继续。
                    self._interruptible_sleep(0.15)
                    self._push_console("info", "« 已退出交互式子 shell，恢复逐条执行")
            elif is_batch:
                # 批处理单独跑在**带隐藏控制台**的 cmd.exe 里（core.shell.run_batch）：
                # 走 PowerShell 会话的话，脚本里的 timeout / choice / pause / set /p
                # 会因为 stdin 是管道而立刻报「Input redirection is not supported，
                # exiting the process immediately.」并直接返回 —— 脚本里「等几秒
                # 再查结果」的等待被整段跳过，随后的结论自然不可信。
                external_rc = run_batch(
                    stripped,
                    on_line=lambda line: self._push_console("out", line),
                    timeout=timeout,
                    should_stop=lambda: bool(self.state.shutting_down))
            else:
                # 兜底超时：没有它，任何一条"哑"命令（读 stdin 的工具、卡住的
                # adb）都会永久占用 _user_lock，后续命令全部排队 —— 界面表现
                # 就是「整程序卡死、点不动」。超时由 run() 内部杀会话并返回 False。
                ok = sess.run(cmd, timeout=timeout)
            if is_batch:
                # 批处理的成败来自 cmd.exe 自己的退出码，与 PowerShell 的
                # $LASTEXITCODE 无关。
                if external_rc is None:
                    self._ws_status("info", "✗ 执行中断：批处理超时或已停止")
                    return False
                if external_rc != 0:
                    failed += 1
                    self._ws_status(
                        "err", f"✗ 命令失败（退出码 {external_rc}）：{stripped}")
                delay0 = 0
                if 0 <= end_idx < len(entries):
                    delay0 = int(entries[end_idx].get("delay", 0) or 0)
                if delay0:
                    self._interruptible_sleep(delay0 / 1000.0)
                continue
            if not ok:
                # 带上会话给的失败原因：只写「执行中断」时，用户分不清是自己点了
                # 停止、命令超时，还是 powershell 会话被安全软件干掉后静默重建了。
                reason = (getattr(sess, "last_error", "") or "").strip()
                self._ws_status("info", "✗ 执行中断" + (f"：{reason}" if reason else ""))
                return False
            # sentinel 只说明命令跑完了，不代表它成功：PowerShell 的 $? 为
            # False 时才判定失败（native 退出码非 0 / cmdlet 报错）。交互式
            # 直通不写 sentinel，上一轮的 last_exit_ok 与本条无关，跳过。
            if not interactive and getattr(sess, "last_exit_ok", True) is False:
                code = getattr(sess, "last_exit_code", None)
                if _output_reports_success(sess):
                    # 车机 `adb shell auth` 等厂商命令会打印 `success: ...` 后
                    # 仍返回 126：实际已成功，不弹错误 toast、不计入失败条数；
                    # 在指令输出里留一行说明，避免用户疑惑退出码为何被忽略。
                    detail = f"（退出码 {code}）" if code is not None else ""
                    self._push_console(
                        "info",
                        f"✓ 命令输出明确报告成功{detail}，已按成功处理：{stripped}")
                else:
                    failed += 1
                    detail = f"（退出码 {code}）" if code is not None else ""
                    self._ws_status("err", f"✗ 命令失败{detail}：{stripped}")
            delay = 0
            if not interactive and 0 <= end_idx < len(entries):
                delay = int(entries[end_idx].get("delay", 0) or 0)
            if delay:
                # 旧实现把 Start-Sleep 塞进 powershell 会话：命令间 delay 超过
                # run(timeout=10) 会被误判超时杀掉整个会话，且占用 shell 影响
                # 并发命令。改为 Python 侧可打断 sleep（不占会话、可被停止）。
                self._interruptible_sleep(delay / 1000.0)
        if failed:
            self._ws_status("err", f"✗ 完成：{failed} 条命令失败")
        else:
            self._ws_status("info", "✓ 完成")
        return True

    def _cmd_timeout(self):
        """本条序列里非交互命令的超时秒数；None 表示不限制。"""
        try:
            v = int(get_pref("cmd_timeout", self.DEFAULT_CMD_TIMEOUT))
        except (TypeError, ValueError):
            v = self.DEFAULT_CMD_TIMEOUT
        return v if v > 0 else None

    def _skip_root_switch(self, cmd, serial):
        """本条命令是否应跳过（不下发）：root 状态切换的两种「跳过」情形。

        `adb root` / `adb unroot` 会重启设备端 adbd，杀掉经它拉起的
        screenrecord / tinycap（录屏视频缺 moov、不完整），并断开 logcat
        监控 / 抓取与文件操作。而重复切换（已在目标状态）除了重启没有任何
        效果——这是最常见的误伤：用户随手再点一次「root」，在录的屏就断了。
        因此下发前逐设备判断：

          1. 已在目标状态（要 root 的已 root / 要 unroot 的未 root）→ 跳过；
          2. 状态确实要变、但该设备有进行中的任务 → 跳过并说明，避免静默
             数据丢失（想切换请先停止录屏 / 抓取）。

        复合命令（`adb root && adb shell xx`）无法只跳过其中一段，整条跳过。
        返回 True 表示调用方应 `continue`（本条不下发，其 delay 一并跳过）。
        """
        intent = root_intent(cmd)
        if not intent:
            return False
        # 无序列号（纯 PC 旁路）不可能是设备 root 切换，直接放行
        if not serial:
            return False
        adb = self.state.adb_path or "adb"
        # 探针可能要十几秒（车机冷链接上第一次 shell 要等 adbd fork）——这期间
        # 一句都不说，用户看到的就是「点了没反应」，只会反复点。
        self._ws_status("info", "» 正在确认设备 {} 的 root 状态…".format(serial))
        try:
            rooted = root_state(adb, serial, log=lambda d: _rlog.event(
                "adb", "root_probe_failed", level="WARN", serial=serial, detail=d))
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            rooted = None
        # 已在目标状态：切换是零收益的无谓重启
        if rooted is not None and (intent == "root") == bool(rooted):
            state_cn = "处于 root" if rooted else "未 root"
            # 用户反馈：再点一次 root 时「没有任何反应」——旧的 info 级 status
            # 只写底部状态栏日志，用户盯着命令输出区根本看不到，误以为没执行。
            # 这里改为：toast 强提醒（切到别的页签也能看到）+ 命令输出区同步
            # 打印一条 warn 行，让「已 root、已跳过」就地可见、明确感知。
            tip = ("设备 {} 已{}，跳过 `{}`：重复切换只会重启 adbd，"
                   "不会改变 root 状态，还可能中断正在进行的录屏 / 抓取。".format(
                       serial, state_cn, cmd.strip()))
            self._ws_toast("warn", "⚠ " + tip)
            self._push_console("warn", "⚠ " + tip)
            return True
        # 状态确实要变（或还不知道）：该设备有进行中的任务则跳过 —— 状态未知
        # 不代表可以打断录屏。
        busy = self._device_busy_tasks(serial)
        if busy:
            self._ws_toast(
                "warn",
                "⚠ 设备 {} 正在{}：`{}` 会重启 adbd 并中断这些任务"
                "（录屏视频将不完整、日志抓取会断）。已跳过执行——"
                "请先停止录屏 / 抓取，再执行 root 状态切换。".format(serial, "、".join(busy), cmd.strip()))
            return True
        # 无法确认 root 状态时**不下发**（旧行为是「放行并说明」）。
        # 理由：`adb root` / `adb unroot` 一定重启 adbd，设备随即从 adb 列表消失
        # （现场：14:07:44 下发 → 14:07:45 device.absent）。拿一次「也许本来就
        # 没必要」的切换去赌整条链路断掉，方向是错的 —— 用户的原话就是
        # 「一执行 adb root 他就掉线了」。跳过并给出手动入口，设备保持在线。
        if rooted is None:
            tip = ("无法确认设备 {} 当前是否 root（{}），已跳过 `{}`："
                   "它会重启 adbd 并让设备掉线，不能靠猜。确需切换请在指令台"
                   "手动执行同一条命令（指令台不再经过本保护）。".format(
                       serial, "adb 探测超时 / 无输出", cmd.strip()))
            self._ws_toast("warn", "⚠ " + tip)
            self._push_console("warn", "⚠ " + tip)
            return True
        # 放行：这次切换会**重启设备端 adbd**，设备必然从 adb 列表里消失一段
        # 时间（车机还要等 USB 重枚举）。提前登记「预期重启」让这台设备改按
        # ADB_RESTART_GRACE_S 计算断开宽限 —— 否则 15 秒默认宽限一到，设备卡就
        # 被判「已断开（已移除）」、勾选一起遗忘，用户看到的就是「一执行
        # adb root 设备就掉了」。同时把「会短暂离线」说出来，避免再去查线缆。
        self.devices.expect_adbd_restart(serial)
        # 多设备时把「兄弟设备可能一起掉」说清楚：adbd 重启会触发本机 USB 重枚举，
        # 同一控制器 / 集线器上的另一台（尤其车机）常被一起带下去，用户看到的是
        # 「执行了一条 root，结果另一台设备掉线了」——这不是出错，但必须提前讲。
        siblings = []
        with contextlib.suppress(Exception):
            siblings = [s for s in (self.devices.device_state or {}) if s != serial]
        extra = ("；同一 USB 总线上的其它设备（{}）也可能跟着短暂失联".format(
            "、".join(siblings)) if siblings else "")
        self._push_console(
            "info",
            "» `{}` 会重启设备端 adbd：设备可能短暂离线（已保留勾选，"
            "重连后自动恢复）{}".format(cmd.strip(), extra))
        return False

    def _device_busy_tasks(self, serial):
        """该设备当前进行中、且会随 adbd 重启而中断的任务（中文名列表）。"""
        tasks = []
        with contextlib.suppress(Exception):
            if self.video.is_recording(serial):
                tasks.append("录屏")
            if self.device_audio.is_recording(serial):
                tasks.append("录制设备音频")
            if self.logcat_monitor.is_running(serial):
                tasks.append("logcat 监控")
            if self.logcat_capture.is_running(serial):
                tasks.append("logcat 抓取")
        return tasks

    def _interruptible_sleep(self, seconds):
        """Python 侧延时等待，stop_run / 窗口关闭时提前返回。

        以 50ms 步长轮询而非一次性 sleep：kill 会让 ShellSession.aborted 置位，
        延时中的批处理能及时感知停止，关闭时也无需等满整个 delay。
        """
        # 按当前线程所属工作区取会话（不创建：延时期间不该顺手拉起一个 shell）
        sess = self._ws_session(self._ws_cur(), create=False)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.state.shutting_down:
                return
            if sess is not None and getattr(sess, "aborted", False):
                return
            time.sleep(0.05)
