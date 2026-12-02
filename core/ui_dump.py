"""core.ui_dump —— Android 界面元素树（uiautomator dump）采集与解析。

设计目标
--------
把「设备端 dump → 文本 → 结构化树 → XPath」这条链路做成**纯函数 + 双通道**，
与 WebApi / 前端完全解耦，便于单测：

* ``dump_hierarchy``：负责「怎么把 XML 从设备拿到手」，双通道降级
  （exec-out /dev/tty → 设备落盘 + cat），并把设备端报错翻译成人话；
* ``build_tree``：负责「XML 怎么变成前端能画的结构」，含 bounds / 中心点 /
  尺寸 / 层级 / 索引等派生字段；
* ``xpath_for``：生成 Appium 风格的 XPath，供复制定位。

为什么不让 uiautomator 直接进包：它是 Android 系统自带的 binary（API 16+），
PC 侧只发 adb shell 命令，零新增依赖、零体积增量。

已知限制的**结构化记录**放在本模块末尾 ``NOTES``：后端 ``ui_notes()`` 原样
透出给前端展示，将来每项优化都能对应到这里的一个 id，避免「限制只在某次
聊天里提过、后来没人记得」。
"""
import re
import subprocess
import xml.etree.ElementTree as ET

from core.constants import adb_kwargs

# 设备端 hierarchy 的落盘路径（仅第二通道用，取完即删）
_DEVICE_DUMP_PATH = "/sdcard/window_dump.xml"

# 设备端报错特征：这些文案出现在 stdout 里时说明 dump 没成功，而不是空界面。
_DUMP_ERROR_HINTS = (
    ("permission", "设备拒绝访问（权限不足）"),
    ("not found", "设备上没有 uiautomator 命令（该 ROM 可能已裁剪）"),
    ("error:", "uiautomator 报错"),
    ("unable to", "uiautomator 无法执行"),
    ("could not", "uiautomator 无法执行"),
    ("java.lang", "uiautomator 进程异常（设备端 Java 层报错）"),
    ("does not exist", "设备端路径不存在"),
)

# 需要透出给前端的属性（与 uiautomator dump 的 node 属性一一对应）
_ATTRS = (
    "index", "text", "resource-id", "class", "package", "content-desc",
    "checkable", "checked", "clickable", "enabled", "focusable", "focused",
    "scrollable", "long-clickable", "password", "selected", "bounds",
)
_BOOL_ATTRS = frozenset((
    "checkable", "checked", "clickable", "enabled", "focusable", "focused",
    "scrollable", "long-clickable", "password", "selected",
))


def extract_xml(raw):
    """从 adb 输出里抠出完整的 hierarchy XML 文本。

    uiautomator dump /dev/tty 在部分 ROM 上会在 XML 前先吐一行
    ``UI hierchary dumped to: /dev/tty``（原拼写如此）或权限提示；直接
    ET.fromstring 会被这行前缀噎住。这里按 ``<?xml`` 起点、``</hierarchy>``
    终点截取，取不到就返回空串。

    :param raw: str 或 bytes
    :return: XML 文本（str）；无有效 hierarchy 时返回 ""
    """
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        # adb 输出固定 UTF-8；个别车机夹带非法字节，replace 保证不炸
        raw = raw.decode("utf-8", "replace")
    text = str(raw)
    start = text.find("<?xml")
    if start < 0:
        start = text.find("<hierarchy")
    if start < 0:
        return ""
    end = text.find("</hierarchy>", start)
    if end < 0:
        return ""
    return text[start:end + len("</hierarchy>")].strip()


def parse_bounds(value):
    """解析 ``[x1,y1][x2,y2]`` → (x1, y1, x2, y2)；异常返回 None。

    真机还存在 ``[0,0][0,0]``（不可见节点）与负数 bounds（越界绘制），
    这里都原样保留，交给前端决定怎么画。
    """
    if not value:
        return None
    m = re.fullmatch(r"\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*"
                     r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*", str(value))
    if not m:
        return None
    try:
        x1, y1, x2, y2 = (int(g) for g in m.groups())
    except (TypeError, ValueError):
        return None
    return (x1, y1, x2, y2)


def _attr_bool(value):
    return str(value).strip().lower() == "true"


def node_to_dict(elem, order):
    """把一个 ``<node>`` 元素转成前端可渲染的 dict（含派生字段）。

    ``order`` 是深度优先遍历序号，前端据此生成稳定的行 key 与默认选中态；
    ``xpath`` 由调用方在 build_tree 里补（需要父链）。
    """
    attrs = elem.attrib if hasattr(elem, "attrib") else {}
    d = {}
    for key in _ATTRS:
        raw = attrs.get(key, "")
        d[key] = _attr_bool(raw) if key in _BOOL_ATTRS else str(raw or "")
    b = parse_bounds(d.get("bounds", ""))
    if b:
        x1, y1, x2, y2 = b
        d["bounds_list"] = list(b)
        d["x"] = x1
        d["y"] = y1
        d["w"] = max(0, x2 - x1)
        d["h"] = max(0, y2 - y1)
        d["cx"] = (x1 + x2) // 2
        d["cy"] = (y1 + y2) // 2
    else:
        d["bounds_list"] = []
        d["x"] = d["y"] = d["w"] = d["h"] = d["cx"] = d["cy"] = 0
    d["order"] = order
    d["children"] = []
    return d


def xpath_for(node, parent_xpath=""):
    """生成 Appium 风格 XPath，尽量用 resource-id / class 定位，index 兜底。

    例：``/hierarchy/android.widget.LinearLayout/android.widget.TextView
    [@resource-id='com.x:id/title']``。同一父下同类名且都有 resource-id 时
    仍可能重复，此时追加 ``[@index='n']`` 消歧（前端可再复制完整树自行精修）。
    """
    real_cls = node.get("class") or ""
    rid = node.get("resource-id") or ""
    idx = node.get("index") or ""
    parts = []
    if rid:
        parts.append("@resource-id='" + rid.replace("'", "\\'") + "'")
    if real_cls:
        parts.append("@class='" + real_cls.replace("'", "\\'") + "'")
    if not parts:
        # 没有 class 也没有 resource-id：用 index 兜底（元素名退化为 node）
        parts.append("@index='" + idx + "'")
    seg_name = real_cls or "node"
    seg = seg_name + "[" + " and ".join(parts) + "]"
    base = parent_xpath or "/hierarchy"
    return base + "/" + seg


def build_tree(xml_text):
    """把 hierarchy XML 解析成前端树 + 扁平索引。

    :return: dict::

        {
          "ok": bool,
          "tree": [root_node, ...],       # 可能多根（容错）
          "flat": [node, ...],            # 深度优先顺序，供搜索 / 序号定位
          "count": int,
          "rotation": int,
          "error": str,                   # ok=False 时的原因
        }
    """
    if not xml_text or not xml_text.strip():
        return {"ok": False, "tree": [], "flat": [], "count": 0,
                "rotation": 0, "error": "设备未返回 hierarchy（空界面或 dump 失败）"}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        return {"ok": False, "tree": [], "flat": [], "count": 0,
                "rotation": 0, "error": f"hierarchy 解析失败：{e}"}

    flat = []
    counter = [0]

    def walk(elem, parent_xpath, parent_list, parent_order, depth):
        # 只认 <node>；<hierarchy> 本身不作为一个可选元素（Appium Inspector 同款）
        if elem.tag != "node":
            children = list(elem)
            if len(children) == 1:
                walk(children[0], parent_xpath, parent_list,
                     parent_order, depth)
            else:
                for ch in children:
                    walk(ch, parent_xpath, parent_list, parent_order, depth)
            return
        d = node_to_dict(elem, counter[0])
        order = counter[0]
        counter[0] += 1
        # parent/depth 直接由遍历上下文给出：不要靠拆 xpath 反推父子——
        # resource-id 里的斜杠（com.x:id/btn）会破坏按 '/' 拆分的逻辑。
        d["parent"] = parent_order
        d["depth"] = depth
        d["xpath"] = xpath_for(d, parent_xpath)
        parent_list.append(d)
        flat.append(d)
        child_xpath = d["xpath"]
        for ch in list(elem):
            walk(ch, child_xpath, d["children"], order, depth + 1)

    tree = []
    for child in list(root):
        walk(child, "", tree, -1, 0)
    # 有些 ROM 的 hierarchy 根节点直接就是 <node> 而非其子节点
    if root.tag == "node" and not tree:
        walk(root, "", tree, -1, 0)
    try:
        rotation = int(str(root.attrib.get("rotation", "0")).strip() or 0)
    except (TypeError, ValueError):
        rotation = 0
    return {"ok": True, "tree": tree, "flat": flat, "count": len(flat),
            "rotation": rotation, "error": ""}


def _dump_error_text(stdout, stderr):
    """把设备端输出里的报错翻译成人话；看不出问题返回空串。"""
    text = ((stderr or "") + "\n" + (stdout or "")).strip()
    if not text:
        return "设备未返回任何输出（uiautomator 可能被 ROM 禁用）"
    low = text.lower()
    for needle, tip in _DUMP_ERROR_HINTS:
        if needle in low:
            return tip + "：" + text[:160]
    return ""


def _run(argv, timeout=15):
    """执行 adb 命令，返回 (stdout, stderr, rc)；超时 / 异常转成可读文本。"""
    try:
        r = subprocess.run(argv, **adb_kwargs(timeout))  # noqa: PLW1510  自行读 rc 判断，不抛异常
        return (r.stdout or "", r.stderr or "", r.returncode)
    except subprocess.TimeoutExpired:
        return ("", "dump 超时（设备可能正忙或已卡死）", -1)
    except Exception as e:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        return ("", f"dump 执行失败：{e}", -1)


def dump_via_tty(adb, serial):
    """通道一：``uiautomator dump /dev/tty``，XML 直接进 stdout。

    优点是不在设备上留文件；缺点是不少 ROM 会往 stdout 混入提示行、
    或对 /dev/tty 支持不一致。失败返回 (None, 原因)。
    """
    argv = [adb, "-s", serial, "shell", "uiautomator", "dump", "/dev/tty"]
    out, err, rc = _run(argv, timeout=20)
    xml = extract_xml(out)
    if xml:
        return xml, ""
    tip = _dump_error_text(out, err)
    return None, tip or (f"/dev/tty 通道未返回 hierarchy（退出码 {rc}）")


def dump_via_file(adb, serial, device_path=_DEVICE_DUMP_PATH):
    """通道二：设备端落盘再 cat 出来，最后尽力删除临时文件。

    兼容性与截图模块的「exec-out → 落盘 pull」降级思路一致：/dev/tty 不通时
    这条通常还能用。cat 走 exec-out，避免 adb shell 的 CRLF 转换改坏 XML。
    """
    argv = [adb, "-s", serial, "shell", "uiautomator", "dump", device_path]
    out, err, _rc = _run(argv, timeout=20)
    # dump 到文件时 stdout 是「UI hierchary dumped to: ...」，不是 XML；
    # 只要没报明显错误就继续读文件。
    tip = _dump_error_text(out, err)
    if tip and not extract_xml(out):
        return None, tip
    cat_out, cat_err, cat_rc = _run(
        [adb, "-s", serial, "exec-out", "cat", device_path], timeout=20)
    xml = extract_xml(cat_out)
    # 尽力清理设备端临时文件，失败不影响结果
    _run([adb, "-s", serial, "shell", "rm", "-f", device_path], timeout=8)
    if xml:
        return xml, ""
    tip = _dump_error_text(cat_out, cat_err)
    return None, tip or (f"读取设备端 hierarchy 失败（退出码 {cat_rc}）")


def dump_hierarchy(adb, serial):
    """双通道取 hierarchy：先 /dev/tty，失败再落盘 + cat。

    :return: (xml_text, error)；成功时 error 为空串
    """
    if not adb or not serial:
        return None, "adb 路径或设备序列号为空"
    xml, why1 = dump_via_tty(adb, serial)
    if xml:
        return xml, ""
    xml, why2 = dump_via_file(adb, serial)
    if xml:
        return xml, ""
    return None, ("两条 dump 通道都没成功：/dev/tty 报「{}」；"
                  "设备端落盘报「{}」".format(why1, why2))


# ---------------------------------------------------------------------------
# 已知限制 / 后续优化切入点（结构化，后端 ui_notes() 原样透出给前端展示）
# 每条对应界面上一张「限制卡」，id 稳定，将来优化时按 id 逐条打勾。
# ---------------------------------------------------------------------------
NOTES = [
    {
        "id": "a11y-not-ocr",
        "topic": "识别的是无障碍节点，不是画面 OCR",
        "detail": "元素来自应用暴露的 accessibility 节点树，与 Appium Inspector 同源。"
                  "纯图像按钮、自绘控件、Canvas/游戏画面可能只呈现为一个大节点或没有文字。",
        "angle": "后续可接入设备端 OCR / 图像分类，与节点树叠加补全纯绘制元素。",
    },
    {
        "id": "uiautomator-conflict",
        "topic": "dump 会短暂占用设备端 uiautomator 进程",
        "detail": "若同一台设备正在跑 UiAutomator 自动化脚本，两者可能互斥导致 dump 失败。"
                  "本功能单次采集即释放，不做常驻占用。",
        "angle": "可加设备端互斥锁 / 采集前提示，或改用 accessibility dump 通道避开冲突。",
    },
    {
        "id": "rom-shell-blocked",
        "topic": "部分车机 ROM 禁用 shell / 无 uiautomator",
        "detail": "定制 ROM 可能要求授权、裁剪 uiautomator，或对 /dev/tty 支持不一致。"
                  "已做双通道降级（/dev/tty → 设备落盘 + cat），两个都不通时给出具体原因。",
        "angle": "可按机型维护通道优先级，或引导用户在车机上开启 adb shell 授权。",
    },
    {
        "id": "large-tree-perf",
        "topic": "复杂界面节点过多时的渲染开销",
        "detail": "深层/列表界面可达数百节点，前端默认折叠深层子树、限制同屏高亮框数量，"
                  "避免一次性铺满遮挡。",
        "angle": "可加虚拟滚动 / 按可视区域裁剪高亮框，进一步压低大树开销。",
    },
    {
        "id": "stale-snapshot",
        "topic": "采集是快照，不是实时",
        "detail": "每次「刷新」取当前瞬间的一帧 hierarchy + 截图；界面在采集后立即变化时，"
                  "树与截图可能短暂不同步。",
        "angle": "可加自动轮询间隔与「树/图版本号」比对，过期自动标灰提示重采。",
    },
    {
        "id": "xpath-brittleness",
        "topic": "生成的 XPath 需人工复核",
        "detail": "XPath 依赖 resource-id / class / index，动态 id 或同级同名节点可能失配，"
                  "复制后建议到目标自动化框架里验证。",
        "angle": "可引入更稳健的定位策略（text 精确匹配、超长 id 截断、父子链消歧）。",
    },
    {
        "id": "screenshot-fallback",
        "topic": "截图与 hierarchy 复用同一套取图通道",
        "detail": "截图沿用 ScreenCapturer（exec-out → 降级 pull），与元素树分别采集，"
                  "极端情况（采树耗时几秒）下截图与树可能来自略微不同的界面状态。",
        "angle": "可把「截屏 + dump」合并为一次设备端调用，尽量对齐到同一帧。",
    },
]


def notes_payload():
    """给前端的注意事项数据（拷贝一份，避免被调用方改动污染模块常量）。"""
    return [dict(n) for n in NOTES]
