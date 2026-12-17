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
import hashlib
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from core.constants import adb_kwargs

# 设备端 hierarchy 的落盘路径（仅第二通道用，取完即删）
_DEVICE_DUMP_PATH = "/sdcard/window_dump.xml"

# 设备端报错特征：这些文案出现在 stdout 里时说明 dump 没成功，而不是空界面。
# 顺序即优先级——更具体的特征（如占用冲突）必须排在泛化词（error:/could not）之前，
# 否则会被前者抢先匹配、丢失准确原因。
_DUMP_ERROR_HINTS = (
    # 设备端 uiautomator 正被自动化脚本/另一进程占用时的典型报错。
    ("could not get idle state", "设备端 uiautomator 忙碌（可能被自动化脚本占用）"),
    ("already connected", "设备端 uiautomator 已被其他进程占用"),
    ("uiautomator is already running", "设备端 uiautomator 已在运行（被其他进程占用）"),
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


# ---------------------------------------------------------------------------
# hierarchy XML 的安全解析上限
# ---------------------------------------------------------------------------
# hierarchy 来自**设备端**（uiautomator dump），完全不可信：畸形 ROM、手改 XML、
# 甚至恶意设备都能把它当输入塞进来。解析层设三道闸：
#   1) 字节数上限——挡住「返回几百 MB」把内存打爆；
#   2) 节点数 / 深度上限——挡住深层嵌套触发递归 walk 的 RecursionError，
#      也挡住超大树拖垮前端渲染；
#   3) 剥离 DOCTYPE/ENTITY——杜绝实体展开（billion laughs）。即便当前
#      CPython 的 expat 已内置放大因子防护，也不该依赖运行时实现细节。
# 真机上数百节点的界面 Typical 值远小于这些上限，正常功能零影响。
MAX_XML_BYTES = 8 * 1024 * 1024      # 8 MiB：完整 hierarchy 罕超几百 KB
MAX_TREE_NODES = 5000                # 节点数：超过前端也渲染不动
MAX_TREE_DEPTH = 200                  # 嵌套深度：递归 walk 的安全边界


# 内部子集的 DOCTYPE 不再用正则剥离：`<!DOCTYPE a [` 重复数千次会让非贪婪
# 跨行正则产生 O(n²) 回溯（设备端不可信 XML 可借此冻住工作线程数小时）。
# 改为单遍线性扫描：找到 <!DOCTYPE 后按引号 / 内部子集方括号深度扫描到
# 对应的 '>'，每个字符只被看一次。
_DOCTYPE_OPEN_RE = re.compile(r"<!DOCTYPE", re.IGNORECASE)


def _strip_doctype(xml_text):
    """剥离 XML 里的 DOCTYPE 声明（含内部实体子集），杜绝实体展开。

    只对 hierarchy 这种「本不该有 DTD」的文本用：设备端 dump 的正常输出没有
    DOCTYPE。剥掉后，正文里残留的 `&name;` 实体引用会因未定义而让 ET 解析报错，
    被上层翻译成友好错误——这正是我们要的「拒绝」而非「展开」。

    纯字符串处理，零依赖；不依赖 expat 版本，故在旧 Python / 嵌入环境同样安全。
    扫描是线性的，恶意构造的大量未闭合 DOCTYPE 不会触发正则回溯 DoS。
    """
    if not xml_text:
        return xml_text
    out = []
    pos = 0
    n = len(xml_text)
    while pos < n:
        m = _DOCTYPE_OPEN_RE.search(xml_text, pos)
        if not m:
            out.append(xml_text[pos:])
            break
        out.append(xml_text[pos:m.start()])
        i = m.end()
        depth = 0
        quote = None
        while i < n:
            ch = xml_text[i]
            if quote:
                if ch == quote:
                    quote = None
            elif ch in ('"', "'"):
                quote = ch
            elif ch == "[":
                depth += 1
            elif ch == "]":
                if depth:
                    depth -= 1
            elif ch == ">" and depth == 0:
                i += 1
                break
            i += 1
        pos = i
    return "".join(out)


def _tree_depth(root):
    """非递归算节点树最大深度（元素层），避免探测过程自身递归溢出。"""
    depth, stack = 0, [(root, 1)]
    while stack:
        elem, d = stack.pop()
        if d > depth:
            depth = d
        for ch in elem:
            stack.append((ch, d + 1))
    return depth


def _safe_fromstring(xml_text):
    """安全解析 hierarchy XML：过大小 / 去 DOCTYPE / 限节点数与深度。

    返回 ET 根元素；任何不合规抛 ValueError（含可读中文原因），由调用方
    build_tree / hierarchy_fingerprint 翻译成结构化错误。零新增依赖。
    """
    if not xml_text:
        raise ValueError("hierarchy 为空")
    if len(xml_text.encode("utf-8", "replace")) > MAX_XML_BYTES:
        raise ValueError("hierarchy 过大（超过 {} 字节上限）".format(MAX_XML_BYTES))
    cleaned = _strip_doctype(xml_text)
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as e:
        raise ValueError(f"hierarchy 解析失败：{e}") from e
    # 节点数统计走 iter（非递归），超限时尽早失败
    nodes = list(root.iter("node"))
    if len(nodes) > MAX_TREE_NODES:
        raise ValueError("hierarchy 节点过多（超过 {} 个上限）".format(MAX_TREE_NODES))
    if _tree_depth(root) > MAX_TREE_DEPTH:
        raise ValueError("hierarchy 嵌套过深（超过 {} 层上限）".format(MAX_TREE_DEPTH))
    return root


# bounds 坐标的合理上限：远超任何真实屏幕（8K 横屏约 7680，折叠/多屏叠加也就一万多）。
# 超过它的坐标只可能来自畸形 dump / 手改 XML；若原样透给前端，画框时会算出天文数字的
# 百分比（left/width），撑破布局或让整个预览缩成一个点。解析层就把它挡掉。
MAX_BOUND_COORD = 100000


def parse_bounds(value):
    """解析 ``[x1,y1][x2,y2]`` → (x1, y1, x2, y2)；异常 / 越界返回 None。

    真机还存在 ``[0,0][0,0]``（不可见节点）与负数 bounds（越界绘制），
    这里都原样保留，交给前端决定怎么画。但绝对值超过 MAX_BOUND_COORD 的
    坐标来自畸形数据，拒绝返回 None（该节点不画框），避免污染前端画布比例。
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
    # 畸形 / 恶意超长数字：拒绝而非透传。负数保留（真机越界绘制确有此情况）。
    if any(abs(v) > MAX_BOUND_COORD for v in (x1, y1, x2, y2)):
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


# 动态 resource-id 尾缀（如 com.x:id/btn_12345、item_998877）：末段是纯数字且≥3位。
# 这类 id 每次界面刷新都可能变，精确匹配会失效，改用 starts-with 前缀匹配更稳。
_DYNAMIC_ID_TAIL = re.compile(r"^(.*?)_(\d{3,})$")


def _xpath_literal(value):
    """把文本转成 XPath 1.0 字符串字面量，兼容文本里同时含单/双引号。

    Appium/XPath 允许用单引号或双引号包裹字符串；两者都出现时用 concat 拼接。
    """
    s = str(value)
    if "'" not in s:
        return "'" + s + "'"
    if '"' not in s:
        return '"' + s + '"'
    out, buf = [], []
    for ch in s:
        if ch in ("'", '"'):
            if buf:
                out.append("'" + "".join(buf) + "'")
                buf = []
            out.append('"' + ch + '"' if ch == "'" else "'" + ch + "'")
        else:
            buf.append(ch)
    if buf:
        out.append("'" + "".join(buf) + "'")
    return "concat(" + ",".join(out) + ")"


def _id_predicate(rid):
    """resource-id 谓词：动态尾缀用 starts-with 前缀匹配，否则精确匹配。"""
    if not rid:
        return ""
    m = _DYNAMIC_ID_TAIL.match(rid)
    if m:
        return "starts-with(@resource-id, " + _xpath_literal(m.group(1) + "_") + ")"
    return "@resource-id=" + _xpath_literal(rid)


def _text_predicate(text):
    """text 精确匹配谓词：去首尾空白，用 normalize-space 兼容多余空格。"""
    t = (text or "").strip()
    if not t or len(t) > 60 or "\n" in t or "\r" in t:
        return ""
    return "normalize-space(@text)=" + _xpath_literal(t)


def _base_seg_preds(node):
    """返回 (段名, 基础谓词列表)，作为主 XPath 与候选策略的公共底座。

    定位优先级：resource-id（动态尾缀降级为前缀匹配）→ text 精确匹配
    → class → index。段名恒为 class（缺失时退化为 node）。
    """
    cls = node.get("class") or ""
    idx = node.get("index") or ""
    idp = _id_predicate(node.get("resource-id") or "")
    if idp:
        preds = [idp]
    else:
        tp = _text_predicate(node.get("text") or "")
        preds = [tp] if tp else []
    if not preds:
        preds = ["@class=" + _xpath_literal(cls) if cls
                 else "@index=" + _xpath_literal(idx)]
    return (cls or "node"), preds


def _base_seg_sig(node):
    """基础 XPath 段的**不可变签名**：``(段名, tuple(谓词))``。

    与 ``_base_seg_preds`` 返回同样的定位信息，但谓词用 tuple 而非 list，
    因而可哈希、可直接作为 ``Counter`` 的 key —— 这是消歧从 O(n²) 降为 O(n)
    的关键：原实现对每个节点都要重新调用 ``_base_seg_preds`` 逐兄弟比较
    （每次都重跑正则 + XPath 字面量拼接），宽列表界面（一个 parent 下几百
    上千同级节点）会退化成平方级；改为一次分组统计签名出现次数即可。

    ``build_tree`` 传给 ``xpath_for`` / ``xpath_candidates`` 的 ``dup_count``
    就是「本节点签名在同组中出现的次数」，``>1`` 才需要追加 index 消歧。
    """
    seg_name, preds = _base_seg_preds(node)
    return (seg_name, tuple(preds))


def _xpath_seg(node, siblings=None, dup_count=None):
    """生成单个节点的 XPath 段（含同级重复消歧）。

    :param dup_count: 本节点基础签名在同级中出现的次数（由 build_tree 用
        ``Counter`` 一次算好）。None 时回退逐兄弟比较——保留旧签名兼容外部
        按位置/关键字直接调用的场景，且结果完全一致。
    """
    seg_name, preds = _base_seg_preds(node)
    idx = node.get("index") or ""
    if siblings and idx:
        if dup_count is None:
            sig = (seg_name, tuple(preds))
            dup_count = sum(1 for s in siblings if _base_seg_sig(s) == sig)
        if dup_count > 1:
            ip = "@index=" + _xpath_literal(idx)
            if ip not in preds:
                preds.append(ip)  # 同级同名：追加 index 消歧，避免命中多个
    return seg_name + "[" + " and ".join(preds) + "]"


def xpath_for(node, parent_xpath="", siblings=None, dup_count=None):
    """生成 Appium 风格 XPath，稳健优先、index 兜底。

    :param node: 节点 dict（含 class/resource-id/text/index 等）
    :param parent_xpath: 父节点 XPath，缺省为 /hierarchy
    :param siblings: 同级节点列表，用于重复消歧（可选；不传则不加 index）
    :param dup_count: 预计算的同级签名出现次数（可选，见 _xpath_seg）
    """
    return ((parent_xpath or "/hierarchy") + "/" +
            _xpath_seg(node, siblings, dup_count))


def xpath_candidates(node, parent_xpath="", siblings=None, dup_count=None):
    """给一个节点生成多条候选定位策略（去重、顺序即推荐度）。

    每条是 ``{"label": 说明, "value": 完整 XPath}``：
      1. 推荐：主策略（含动态 id 前缀化与同级消歧）
      2. 完整 id：保留原始 resource-id 精确匹配（动态 id 时用）
      3. text：按可见文字精确定位
      4. class+index：结构稳定但依赖同级顺序的保底方案

    ``dup_count`` 由 build_tree 预计算并同时传给 ``xpath_for``，避免这里
    再走一次逐兄弟比较（原本每个节点因「主 XPath + 候选推荐」各算一次，
    同样的 O(n) 扫描做了两遍）。
    """
    base = parent_xpath or "/hierarchy"
    out, seen = [], set()

    def add(label, seg):
        xp = base + "/" + seg
        if xp not in seen:
            seen.add(xp)
            out.append({"label": label, "value": xp})

    cls = node.get("class") or ""
    rid = node.get("resource-id") or ""
    idx = node.get("index") or ""
    seg_name = cls or "node"

    # 推荐：复用主策略的段（去掉 base 前缀）
    main = xpath_for(node, parent_xpath, siblings, dup_count)
    add("推荐", main[len(base) + 1:])
    if rid:
        add("完整 id", seg_name + "[@resource-id=" + _xpath_literal(rid) + "]")
    tp = _text_predicate(node.get("text") or "")
    if tp:
        add("文字定位", seg_name + "[" + tp + "]")
    if idx:
        class_pred = "@class=" + _xpath_literal(cls) if cls else "true()"
        add("class+index", seg_name + "[" + class_pred +
            " and @index=" + _xpath_literal(idx) + "]")
    return out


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
        root = _safe_fromstring(xml_text)
    except (ValueError, RecursionError) as e:
        # 畸形/恶意 hierarchy（超大 / 深层嵌套 / 带实体）一律转成友好错误，
        # 绝不让异常冒泡到 js_api 桥——前端会显示「调用后端失败」而非可读原因。
        return {"ok": False, "tree": [], "flat": [], "count": 0,
                "rotation": 0, "error": str(e) or "hierarchy 无法解析"}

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
        d["xpath"] = xpath_for(d, parent_xpath)  # 基础版，仅给子节点当父路径；末尾统一重算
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

    # 第二遍：同级消歧需要「所有兄弟都已知」，故在整棵树建完后统一重算。
    # flat 是深度优先顺序，父必在子前，子可直接复用父已重算好的最终 xpath。
    sibs_by_parent = {}
    for d in flat:
        sibs_by_parent.setdefault(d["parent"], []).append(d)
    by_order = {d["order"]: d for d in flat}
    # 每个 parent 分组只扫一遍：签名计数一次算好。原来是「每个节点各扫一遍
    # 全部兄弟 × 两次(xpath_for/candidates)」，宽列表会退化成 O(n²)——400
    # 节点实测 350ms、1600 节点约 4s；改为分组 Counter 后整体 O(n)。
    dup_counts = {}
    for pid, sibs in sibs_by_parent.items():
        counts = Counter(_base_seg_sig(s) for s in sibs)
        for sig, cnt in counts.items():
            dup_counts[(pid, sig)] = cnt
    for d in flat:
        parent = by_order.get(d["parent"])
        px = parent["xpath"] if parent else "/hierarchy"
        sibs = sibs_by_parent.get(d["parent"], [])
        dup = dup_counts.get((d["parent"], _base_seg_sig(d)), 1)
        d["xpath"] = xpath_for(d, px, sibs, dup_count=dup)
        d["xpaths"] = xpath_candidates(d, px, sibs, dup_count=dup)

    try:
        rotation = int(str(root.attrib.get("rotation", "0")).strip() or 0)
    except (TypeError, ValueError):
        rotation = 0
    return {"ok": True, "tree": tree, "flat": flat, "count": len(flat),
            "rotation": rotation, "error": ""}


def hierarchy_fingerprint(xml_text):
    """给一份 hierarchy 算「界面指纹」，用于判断两次采集是否来自同一帧。

    只取对「界面是否变化」敏感、且自身稳定的字段：class / resource-id /
    text / content-desc / bounds 及关键状态位。顺序即深度优先遍历顺序，
    任何节点增删、文案变化、位移、滚动都会改变指纹；单次采集的抖动
    （如 1px 内的抗锯齿）不进入该信号，故静止界面两次 dump 指纹一致。

    动态 id（btn_12345 尾缀）若两次之间变化，会被视为界面变化——这类
    变化通常确实伴随列表重绘，判为「不稳定」是保守且安全的。

    :return: 32 位十六进制指纹串；无有效节点时返回 ""
    """
    if not xml_text or not xml_text.strip():
        return ""
    try:
        root = _safe_fromstring(xml_text)
    except (ValueError, RecursionError):
        # 与 build_tree 同一套安全上限：畸形/超大的 hierarchy 不参与指纹比对，
        # 视为「取不到指纹」（上层据此保守判定），绝不因解析异常打断采集。
        return ""
    parts = []
    for elem in root.iter("node"):
        a = elem.attrib
        parts.append("|".join((
            a.get("class", ""), a.get("resource-id", ""),
            a.get("text", ""), a.get("content-desc", ""),
            a.get("bounds", ""),
            "1" if _attr_bool(a.get("clickable")) else "0",
            "1" if _attr_bool(a.get("checked")) else "0",
            "1" if _attr_bool(a.get("selected")) else "0",
            "1" if _attr_bool(a.get("enabled")) else "0",
        )))
    # 仅用于判断两帧界面是否相同的去重指纹，不参与任何安全决策（非签名、
    # 非校验、非口令派生）。显式 usedforsecurity=False 告知 bandit 与 FIPS
    # 环境此处允许 MD5：值稳定且 32 位 hex 的格式不变，符合去重用途。
    return hashlib.md5(
        "\n".join(parts).encode("utf-8", "replace"), usedforsecurity=False,
    ).hexdigest()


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


# 「设备端 uiautomator 暂时忙碌/被占用」的错误特征。与 _DUMP_ERROR_HINTS 的
# 区别：那张表用于把错误翻译成人话，这里只挑出**等待后重试有机会成功**的
# 暂时性失败——monkey 刚跑完时界面持续动画/切换，uiautomator dump 等不到
# idle 而失败，等界面松弛再采一次通常就好；而权限不足/命令不存在之类的
# 失败重试没有意义，应快速报错。既匹配原始英文输出，也匹配翻译后的中文提示。
_BUSY_ERROR_HINTS = (
    "could not get idle state",
    "already connected",
    "uiautomator is already running",
    "忙碌",
    "已被其他进程占用",
    "已在运行",
)


def is_uiautomator_busy(error):
    """判断 dump 错误是否属于「设备端 uiautomator 暂时忙碌/被占用」。

    这类失败是暂时性的（monkey 压测刚结束、界面正在动画、另一自动化脚本
    短暂占用），等一小段时间后重试通常恢复；其余错误（权限、ROM 裁剪、
    XML 损坏）重试无益，调用方应直接失败。
    """
    if not error:
        return False
    low = str(error).lower()
    return any(h in low for h in _BUSY_ERROR_HINTS)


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


def dump_hierarchy_ex(adb, serial, prefer_channel=""):
    """双通道取 hierarchy，可指定优先通道，并回传实际成功的通道。

    :param prefer_channel: "tty" / "file" / ""（默认 tty 优先）。记住某设备上次
        成功的通道后传进来，可省去每次先试失败通道的等待。
    :return: (xml_text, error, channel)；成功时 error 为空串，channel 为实际
        成功的 "tty" / "file"，失败时 channel 为空串。
    """
    if not adb or not serial:
        return None, "adb 路径或设备序列号为空", ""
    # 按优先通道排列，另一条兜底；prefer 非法时回落默认（tty 优先）
    order = ("tty", "file") if prefer_channel != "file" else ("file", "tty")
    reasons = {}
    for ch in order:
        if ch == "tty":
            xml, why = dump_via_tty(adb, serial)
        else:
            xml, why = dump_via_file(adb, serial)
        if xml:
            return xml, "", ch
        reasons[ch] = why
    return None, ("两条 dump 通道都没成功：/dev/tty 报「{}」；"
                  "设备端落盘报「{}」".format(reasons.get("tty", ""),
                                             reasons.get("file", ""))), ""


def dump_hierarchy(adb, serial):
    """双通道取 hierarchy：先 /dev/tty，失败再落盘 + cat。

    兼容旧签名（二元组）。需要指定优先通道 / 拿实际通道时用 dump_hierarchy_ex。
    :return: (xml_text, error)；成功时 error 为空串
    """
    xml, err, _ch = dump_hierarchy_ex(adb, serial)
    return xml, err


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
        "status": "done",
        "done": "已实现：进程内模块锁串行化多台并发 dump；设备端互斥报错"
                "（could not get idle state / already connected / already running）"
                "翻译成明确中文提示，失败时点名原因而非笼统报错。",
    },
    {
        "id": "rom-shell-blocked",
        "topic": "部分车机 ROM 禁用 shell / 无 uiautomator",
        "detail": "定制 ROM 可能要求授权、裁剪 uiautomator，或对 /dev/tty 支持不一致。"
                  "已做双通道降级（/dev/tty → 设备落盘 + cat），两个都不通时给出具体原因。",
        "angle": "可按机型维护通道优先级，或引导用户在车机上开启 adb shell 授权。",
        "status": "done",
        "done": "已实现：按设备记住上次成功的 dump 通道（落 config.json），下次直接走"
                "该通道，避免车机上 /dev/tty 不通时每次都先失败一次再降级白等；"
                "通道失效会自动回落到另一条并刷新记忆，失败时仍给出具体原因。",
    },
    {
        "id": "large-tree-perf",
        "topic": "复杂界面节点过多时的渲染开销",
        "detail": "深层/列表界面可达数百节点，前端默认折叠深层子树、限制同屏高亮框数量，"
                  "避免一次性铺满遮挡。",
        "angle": "可加虚拟滚动 / 按可视区域裁剪高亮框，进一步压低大树开销。",
        "status": "done",
        "done": "已实现：>40 节点时深层子树默认折叠且折叠时不构建 DOM、"
                "截图默认不铺框、按层级缩进展示树形结构，选中/点画面才画对应那一个框、"
                "节点计数徽标、折叠/展开全部按钮。",
    },
    {
        "id": "stale-snapshot",
        "topic": "采集是快照，不是实时",
        "detail": "每次「刷新」取当前瞬间的一帧 hierarchy + 截图；界面在采集后立即变化时，"
                  "树与截图可能短暂不同步。",
        "angle": "可加自动轮询间隔与「树/图版本号」比对，过期自动标灰提示重采。",
        "status": "done",
        "done": "已实现：后端回传采集时刻与递增版本号，界面显示采集时间/相对时间，"
                "超过 60 秒标灰提示重采；自动刷新会刷新采集时刻。",
    },
    {
        "id": "xpath-brittleness",
        "topic": "生成的 XPath 需人工复核",
        "detail": "XPath 依赖 resource-id / class / index，动态 id 或同级同名节点可能失配，"
                  "复制后建议到目标自动化框架里验证。",
        "angle": "可引入更稳健的定位策略（text 精确匹配、超长 id 截断、父子链消歧）。",
        "status": "done",
        "done": "已实现：动态 id 尾缀改 starts-with 前缀匹配、无 id 时按 text 精确定位、"
                "同级同名追加 index 消歧、多策略候选下拉（推荐/完整 id/文字/class+index）。",
    },
    {
        "id": "screenshot-fallback",
        "topic": "树与截图可能来自不同帧（框选偏移）",
        "detail": "截图与元素树分别采集，界面正在动画/滚动/刷新时，树与图可能"
                  "来自不同瞬间，覆盖框会与画面错位。这是 Inspector 类工具最难"
                  "根治的痛点（adb 下 dump 与 screencap 是两条独立命令）。",
        "angle": "可把「截屏 + dump」合并为一次设备端调用对齐同一帧（adb 层难以原子化）。",
        "status": "done",
        "done": "已实现：截图夹在两次 dump 之间，用界面结构指纹比对两次 hierarchy——"
                "一致则判定同帧（stable=true），不一致则 stable=false，界面明确提示"
                "「界面变化中，框可能偏移，建议静止后重采」并显示采集耗时，让不准"
                "被看见而不是假装对齐；高频自动刷新可关闭此检测省一次 dump。",
    },
]


def notes_payload():
    """给前端的注意事项数据（拷贝一份，避免被调用方改动污染模块常量）。"""
    return [dict(n) for n in NOTES]
