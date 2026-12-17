"""core.update —— 版本检查（发现新版本 → 提示用户去下载）。

为什么是「检查 + 提示」，而不是「自动替换」
------------------------------------------
程序目录里的 exe 正在运行时，Windows 不允许覆盖自身。要自动替换只有两条路：
写一个 .bat 等进程退出后再拷（杀毒软件对「脚本延迟改可执行文件」高度敏感，
十有八九被拦）、或要求管理员权限（同事机器上等于让程序弹 UAC）。两条都不划算，
所以这里只负责「判断有没有新版 + 把差异说清楚」，下载与覆盖交给浏览器和用户。

设计边界
--------
* **纯逻辑**：不发真实网络请求（`opener` 注入）、不碰 UI、不读配置文件，
  可以在 headless 下完整单测；网络、配置、事件广播都留给 backend 层。
* **更新源可换**：默认读 GitHub Releases（仓库已 public，匿名可访问）。
  同一个地址若返回的是自建 version.json（只含 version / notes / url），
  也照样认——换内网托管时不用改代码，只改 `config.json` 里的 `update_feed`。
* **失败不打扰**：网络不通、限流、返回格式变了，都只返回一句中文原因，
  由调用方决定「自动检查时静默、手动检查时才显示」。
"""
from __future__ import annotations

import contextlib
import json
import re
from urllib.parse import urlsplit

from core import runtime_log as _rlog

# 更新源：**静态文件优先，API 兜底**。
#
# 为什么不一上来就打 API：GitHub 的匿名 REST 接口限流是 **60 次/小时/IP**。
# 这不是理论值 —— 实测过：一台机器（同一个出口 IP）当天用完额度后，任何匿名
# 请求都返回 403 `API rate limit exceeded`。同事多人共用公司同一个出口 IP、
# 或者有人反复重启程序时，更新检查会在最需要它的时候集体失效，而用户看到的
# 只是「查不到」。
#
# 静态地址则走 GitHub 的 CDN：
#   https://github.com/<owner>/<repo>/releases/latest/download/latest.json
# 永远指向「最新 Release 里那个叫 latest.json 的附件」，不需要认证、没有
# 60 次/小时的限制、响应体只有几百字节。CI 每次发版都会把它作为附件上传
# （见 .github/workflows/build.yml），内容与 API 返回同构（version / notes /
# url / assets[]），所以客户端两条路的解析代码是同一份。
FEED_URL = ("https://github.com/hai1995/ADBDeviceCommander"
            "/releases/latest/download/latest.json")
# 兜底：第一个 Release 里还没有 latest.json 时（或静态地址被公司网络挡掉），
# 退回 REST 接口。限流时它会给 403，check() 会如实说明。
FEED_API = "https://api.github.com/repos/hai1995/ADBDeviceCommander/releases/latest"
# 尝试顺序：静态 → API
FEEDS = (FEED_URL, FEED_API)

# 单次检查超时（秒）。这个值同时是「自动检查」的最坏阻塞时长——检查在后台线程里
# 跑，用户不会看到转圈，但线程池名额有限，不宜等到 30s 让后续任务排队。
TIMEOUT = 10

# 自动检查间隔（秒）：12 小时。程序是常驻工具（开着就是半天），
# 比「每次启动检查」更贴合实际使用，又不会频繁打接口（匿名限流 60 次/小时）。
CHECK_INTERVAL_S = 12 * 3600

# 首查延迟（秒）：程序**跑起来之后**才开始，别和启动抢时间。
# 这段延迟从「前端 boot() 返回」算起（窗口已经出现、设备首刷也发下去了），
# 再加 20 秒给首屏渲染和第一批设备 / 指令库数据让路 —— 更新检查是纯后台的
# 附加功能，慢一点没人察觉，抢在启动路径上却会让窗口第一秒发钝。
FIRST_CHECK_DELAY_S = 20

# 开关关着时，循环回来复查开关的间隔（秒）：用户可能在不重启的情况下打开
# 「自动检查更新」，不能因为一次 12 小时的长睡让这个开关等上半天。
DISABLED_POLL_S = 60

# 更新说明在弹窗里的最大长度。Release 正文可以很长（一整轮改动清单），
# 弹窗里只需要让人判断「值不值得现在更新」，完整说明在下载页看。
NOTES_MAX = 3000

# 首选资产名后缀：CI 打出来的 Windows 分发包（ADBDeviceCommander_v<版本>_win64.zip）。
# 与 build.py --package 产出的名字必须一致，否则会退化成「挑任意 zip」。
ASSET_SUFFIX = "_win64.zip"

# GitHub 接口强制要求带 User-Agent（缺了直接 403），并且明确拒绝空 UA。
UA = "ADBDeviceCommander-Updater/1.0"

# 版本号形如 2026.1029.1931（年.月日.时分）。取「数字.数字[.数字]」的前缀，
# 这样 tag 写成 v2026.1029.1931 / release-2026.1029.1931 都能认出来。
_VER_RE = re.compile(r"(\d{1,4})\.(\d{1,4})(?:\.(\d{1,4}))?")


# --------------------------------------------------------------------------- #
# 版本号
# --------------------------------------------------------------------------- #
def parse_version(text):
    """把版本字符串解析成可比较的元组；认不出返回 None。

    返回 3 元组（缺的段补 0），因此 "2026.1029" 与 "2026.1029.0" 等价。
    刻意不用 `packaging.version`：本项目版本号不是 PEP 440 语义（"2026.1029.1931"
    在 PEP 440 眼里是非法或怪异的），而且那是第三方依赖，为比较三个整数不值当。

    只接受**字符串**：数字 / 浮点 / 布尔一律认不出。理由是不能让「写错类型的
    版本字段」蒙混过关 —— 若把 2026 当成版本号，它会变成 (2026, 0, 0)，
    任何真版本都比它大，于是天天弹「有新版本」，而且找不到原因。
    """
    if not isinstance(text, str):
        return None
    m = _VER_RE.search(text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def format_version(v) -> str:
    """把 parse_version 的元组还原成 YYYY.MMDD.HHMM 展示串。"""
    if not v:
        return ""
    return f"{v[0]:d}.{v[1]:04d}.{v[2]:04d}"


def is_newer(remote, local) -> bool:
    """remote 是否比 local 新。任一方认不出（如开发态的 "dev"）一律不算新——
    宁可漏报一次更新，也不能因为解析失败就天天弹「有新版本」。
    """
    a, b = parse_version(remote), parse_version(local)
    if a is None or b is None:
        return False
    return a > b


def due(last_ts, now=None, interval=CHECK_INTERVAL_S) -> bool:
    """是否已到下一次自动检查的时间。last_ts 为 0 / None 视为「从未检查」。"""
    import time
    now = time.time() if now is None else now
    try:
        last = float(last_ts or 0)
    except (TypeError, ValueError):
        last = 0.0
    if last <= 0:
        return True
    # last 在未来（改过系统时间 / 手改了 config.json）：当作「刚到点」，
    # 否则要把系统时间调回来才会再检查，等于永久不再提示更新。
    if last > now:
        return True
    return (now - last) >= max(0, int(interval))


def next_wait_s(last_ts, now=None, interval=CHECK_INTERVAL_S) -> float:
    """距离下一次「自动检查到点」还有多少秒（0.0 表示现在就该查）。

    存在的理由：后台循环不能固定睡 CHECK_INTERVAL_S 就了事。检查**失败**时
    调用方会把时间戳回拨到「1 小时后就到点」（开会切网 / VPN 掉线这类短暂断网
    应当在一小时内自愈），循环若固定睡 12 小时，那条重试逻辑等于不存在 ——
    用户得等半天才会被再提示一次。这里用与 due() 完全相同的算式反推剩余时间，
    两边永远不会脱节。
    """
    import time
    now = time.time() if now is None else now
    try:
        last = float(last_ts or 0)
    except (TypeError, ValueError):
        last = 0.0
    if last <= 0 or last > now:        # 从未查过 / 时间戳在未来：立刻可查
        return 0.0
    return max(0.0, max(0, int(interval)) - (now - last))


# --------------------------------------------------------------------------- #
# 解析更新源返回的内容
# --------------------------------------------------------------------------- #
def pick_asset(assets, prefer: str = ASSET_SUFFIX) -> dict:
    """从 Release 资产列表里挑出要下载的那个。

    优先级：`_win64.zip` > 任意 .zip > 任意 .exe。返回
    {"name", "url", "size"}；挑不出返回 {}（此时只用 release 页面地址）。
    """
    if not isinstance(assets, list):
        return {}
    # browser_download_url 必须是字符串：自建 feed 可能被写成 dict/list，
    # 仅判真值会让它入选并赋给 url，随后 update_open 的 .strip() 抛 AttributeError。
    cands = [a for a in assets
             if isinstance(a, dict)
             and isinstance(a.get("browser_download_url"), str)
             and a.get("browser_download_url")]
    picks = (
        lambda n: n.endswith(prefer.lower()),
        lambda n: n.endswith(".zip"),
        lambda n: n.endswith(".exe"),
    )
    for hit in picks:
        for a in cands:
            if hit(str(a.get("name") or "").lower()):
                try:
                    size = int(a.get("size") or 0)
                except (TypeError, ValueError, OverflowError):
                    # JSON 里的 1e999 会被 json.loads 读成 float('inf')，
                    # int(inf) 抛的是 OverflowError（不是 ValueError）。自建
                    # 更新源是可配置项，恶意/损坏的 size 不能让检查更新崩掉。
                    size = 0
                return {"name": a.get("name") or "",
                        "url": a.get("browser_download_url"),
                        "size": size}
    return {}


def normalize(payload) -> dict:
    """把更新源返回的 JSON 归一化成统一结构；认不出返回 None。

    同时兼容两种格式：
      * GitHub `releases/latest`：tag_name / body / html_url / assets[]
      * 自建 version.json：       version  / notes / url
    两条路径都归到 {version, notes, url, asset}，后面的判断逻辑不必分叉。
    """
    if not isinstance(payload, dict):
        return None
    ver = (payload.get("tag_name") or payload.get("version")
           or payload.get("latest") or payload.get("name"))
    parsed = parse_version(ver)
    if parsed is None:
        return None
    notes = payload.get("body") or payload.get("notes") or payload.get("changelog") or ""
    if not isinstance(notes, str):
        notes = str(notes)
    notes = notes.strip()
    truncated = len(notes) > NOTES_MAX
    if truncated:
        notes = notes[:NOTES_MAX].rstrip() + "\n…（说明过长已截断，完整内容见下载页）"
    url = (payload.get("html_url") or payload.get("page")
           or payload.get("download_url") or payload.get("url") or "")
    if not isinstance(url, str):
        url = ""
    asset = pick_asset(payload.get("assets") or payload.get("files") or payload.get("asset"))
    if not url and asset.get("url"):
        url = asset["url"]
    return {
        "version": format_version(parsed),
        "notes": notes,
        "url": url,
        "asset": asset,
    }


def _host(url: str) -> str:
    """从 URL 里取主机名（错误提示里只提域名，不甩整条链接）。

    必须剥掉 userinfo：`https://user:pass@host/` 若不处理，整段
    `user:pass@host` 会进错误提示与运行日志，等于把内网源凭据写进日志
    （redact 只认 `key=value` 形态，认不出 URL 里的 Basic 凭据）。
    urlsplit 对畸形 URL 抛 ValueError 时，也不能回退返回原文——那同样会
    把 userinfo 带进日志/错误提示；先剥掉 scheme://...@ 段再返回。
    """
    raw = str(url or "")
    try:
        host = urlsplit(raw).hostname
    except ValueError:
        host = None
    if host:
        return host
    # 畸形 URL：只保留可能的主机部分，并剥掉 user:pass@ 前缀
    cleaned = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://", "", raw)
    cleaned = re.sub(r"^[^/@]*@", "", cleaned)
    return cleaned.split("/", 1)[0] or "更新源"


def _ip_literal_of(host: str):
    """把 host 解析成 IP 对象；不是 IP 字面量（真域名）返回 None。

    除标准点分 IPv4 / IPv6 外，还必须识别 **inet_aton 风格的 IP 别名**：
    整数（2130706433）、十六进制（0x7f000001）、八进制段（0177.0.0.1）、
    混合/简写（127.1）都会被操作系统解析成 IP，但 `ipaddress.ip_address()`
    对这些一律抛 ValueError。若把它们当"域名"放行，`http://2130706433`
    就能绕过回环拦截打本机服务 —— 这是带回显的 SSRF。
    `socket.inet_aton` 是纯字符串解析（不查 DNS），正好补齐这一层，且不改变
    "域名放行"的既有设计（DNS 重绑定仍属下面注释里声明的已知边界）。
    """
    import ipaddress
    import socket
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        packed = socket.inet_aton(host)
    except (OSError, ValueError):
        return None
    return ipaddress.ip_address(packed)


def feed_url_allowed(url: str) -> bool:
    """更新源 URL 是否安全可取 —— 堵住 SSRF / 本地文件探测。

    `update_feed` 来自 config.json（文档鼓励拷到别的电脑同步）且可被前端
    `save_settings` 改写，而 `check()` 启动 8 秒后自动触发、响应正文会经
    `normalize()` 回显到弹窗。若不校验，`file:///C:/...` 能读本机任意文件并
    回显，`http://127.0.0.1:8080` / `http://169.254.169.254`（云元数据）等
    可打内网并形成带回显的 SSRF。

    规则（保住"内网自建更新源"这一明确功能，不一刀切禁内网）：
      * scheme 仅 http / https —— 挡 file / ftp / gopher 等 urlopen 支持的协议；
      * 必须有 host；
      * host 是 IP 字面量时，拒绝回环 / 链路本地（含 169.254 元数据）/
        保留 / 组播 / 未指定地址；内网私网段（10./172.16-31./192.168.）放行；
        整数 / 十六进制 / 八进制等 IP 别名同样按 IP 处理（见 _ip_literal_of）；
      * host 是域名时放行（可以是自建域名）；形如 localhost / *.localhost 的
        域名按回环处理，拒绝。

    DNS 重绑定（域名解析到私网）不在纯字符串校验的能力范围，属已知边界；
    真正的更新源是 GitHub 域名或用户显式配置的内网地址，风险可接受。
    """
    from urllib.parse import urlparse
    try:
        p = urlparse(url or "")
    except Exception:  # noqa: BLE001  解析异常一律拒绝
        return False
    if p.scheme not in ("http", "https"):
        return False
    host = (p.hostname or "").lower().rstrip(".")
    if not host:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return False
    ip = _ip_literal_of(host)
    if ip is None:
        return True    # 真域名：放行（GitHub 或用户自建）
    # IP 字面量（含整数/十六进制/八进制别名）：只挡"绝无可能是更新源"的段，保留内网私网
    return not (ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified)


def _http_get(url: str, timeout: int):
    """默认取数实现：返回 (HTTP 状态码, 响应正文)。

    只用标准库（打包体积不增加，也不需要为一次 GET 引入 requests）。
    4xx/5xx 不当异常抛——状态码本身就是要做分支判断的信息；
    网络层失败（DNS / 连接 / 超时）才抛，由 check() 统一翻译。
    """
    # 纵深防御：即使调用方绕过 check() 直接传危险 URL，这里也不发请求。
    if not feed_url_allowed(url):
        raise ValueError("不安全的更新源地址（仅允许 http/https 且非回环/元数据地址）")
    # urllib.request 在这里才导入，不放模块顶层：本模块被 backend.controller 在
    # **启动路径**上导入（只为拿 FEEDS / CHECK_INTERVAL_S 这些常量），而
    # `import urllib.request` 会连带拉起 http.client / email / ssl 一串东西
    # （实测 20~30ms，打包态还要载入 OpenSSL 的 DLL）。真正的取数只发生在启动
    # 8 秒后的后台线程里，挪到那时再付，用户完全感知不到。
    import urllib.error
    import urllib.request

    class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
        """每一跳重定向都必须重新过白名单，堵住「合法源 302 到内网/元数据」的绕过。

        urlopen 默认自动跟随 301/302，只对初始 URL 校验是不够的：攻击者配置一个
        合法域名的更新源、先回 JSON 再 302 到 169.254.169.254，就能把云元数据正文
        经 normalize() 回显到弹窗。这里在 redirect_request 里对目标 URL 再跑一次
        feed_url_allowed，不安全则抛 ValueError（由 check 统一翻译成人话错误）。
        """
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not feed_url_allowed(newurl):
                raise ValueError(
                    "更新源重定向到了不安全地址：{}（只允许 http/https 且非回环/元数据地址）".format(
                        newurl))
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/vnd.github+json, application/json",
    })
    try:
        with opener.open(req, timeout=timeout) as r:
            # 6MB 上限：正常 Release 正文远小于此，挡住「返回了整页 HTML」的情况
            return r.getcode(), r.read(6 * 1024 * 1024).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = ""
        with contextlib.suppress(Exception):
            body = e.read(64 * 1024).decode("utf-8", "replace")
        return e.code, body


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def check(current: str, feed=None, opener=None, timeout: int = TIMEOUT) -> dict:
    """检查更新，返回统一结果字典（**不抛异常**）。

    status 取值：
      update  —— 有比当前新的版本（version / notes / url 可用）
      latest  —— 已是最新
      ahead   —— 本机版本比发布版还新（开发态，自己比线上超前）
      error   —— 没查成（error 里是中文原因）

    `feed` 可以是一个地址（用户在内网自建版本源时），也可以不传 —— 不传就按
    `FEEDS` 顺序试：静态 latest.json → REST API。**任一成功即返回**，全失败才
    报错（错误信息取最后一个源的原因，并注明试了几个）。
    """
    if isinstance(feed, str) and feed.strip():
        feeds = [feed.strip()]
    elif isinstance(feed, (list, tuple)) and feed:
        feeds = [f for f in feed if isinstance(f, str) and f.strip()]
    else:
        feeds = list(FEEDS)
    opener = opener or _http_get

    # [安全] 校验每个源，挡住 SSRF / 本地文件探测（file://、127.0.0.1、
    # 169.254.169.254 等）。全部不安全时返回一个完整 error 结构，走既有
    # 错误通道（自动检查静默、手动检查显示），绝不发出任何危险请求。
    unsafe = [f for f in feeds if not feed_url_allowed(f)]
    if unsafe:
        _rlog.event("update", "feed_rejected", level="WARNING",
                    host=_host(unsafe[0]))
        return {"status": "error", "current": current or "", "feed": unsafe[0],
                "version": "", "notes": "", "url": "", "asset": {},
                "error": ("更新源地址不安全，已拒绝访问：{}（只允许 http/https，"
                          "且不能是本机地址或云元数据地址）。".format(_host(unsafe[0]))),
                "checked_at": _now()}

    last = None
    stopped_early = False
    for one in feeds:
        last = _check_one(current, one, opener, timeout)
        if last["status"] != "error":
            return last
        if last.get("network_error"):
            # 换一个域名走的是同一条网线：再试一次只是又等满一个超时
            # （现场日志：github.com + api.github.com 各 10 秒 = 白等 20 秒）。
            stopped_early = True
            break
    # 全部失败：把「试过几个源」写进原因，否则用户会以为程序只连了一个地址
    if last is None:                       # 理论上不会发生（feeds 必非空）
        return {"status": "error", "current": current or "", "feed": "",
                "version": "", "notes": "", "url": "", "asset": {},
                "error": "没有配置任何更新源。", "checked_at": _now()}
    if stopped_early:
        last["error"] = f"{last['error']}（网络不可达，已跳过其余 {len(feeds) - 1:d} 个更新源）"
    elif len(feeds) > 1:
        last["error"] = f"{last['error']}（已按顺序尝试 {len(feeds):d} 个更新源）"
    return last


def _now() -> int:
    import time
    return int(time.time())


def _check_one(current: str, feed: str, opener, timeout: int) -> dict:
    """查单个更新源。失败时返回 status=error 的字典，由 check() 决定是否换源。"""
    out = {"status": "error", "current": current or "", "feed": feed,
           "version": "", "notes": "", "url": "", "asset": {},
           "error": "", "checked_at": _now()}

    try:
        code, body = opener(feed, timeout)
    except Exception as e:                      # 任何网络异常都要翻译成人话  # noqa: BLE001
        # 离线 / 内网是常态，不是故障：记一行 INFO（源 + 原因）就够，别每次往
        # 日志里灌三十行 traceback（现场日志里两条更新检查占了全文一半篇幅）。
        _rlog.event("update", "fetch_failed", level="INFO", host=_host(feed),
                    reason=type(e).__name__, detail=str(e))
        out["network_error"] = True
        out["error"] = ("检查更新失败：连不上 {}（{}）。若这台机器在内网，"
                        "可在 config.json 里把 update_feed 改成内网可访问的版本地址。".format(_host(feed), e))
        return out

    if code == 404:
        out["error"] = ("更新源里还没有发布过版本（HTTP 404）。"
                        "首次发版后这里就能查到版本了。")
        return out
    if code in (403, 429):
        _rlog.event("update", "http_rejected", level="WARNING",
                    code=code, host=_host(feed))
        out["error"] = ("更新源暂时拒绝访问（HTTP {}，通常是接口调用次数用尽 —— "
                        "GitHub 匿名接口是 60 次/小时/IP，同一个公司出口 IP 下"
                        "多人共用会更快用完）。稍后再试，或把 update_feed 换成"
                        "内网自建地址。".format(code))
        return out
    if code != 200:
        out["error"] = f"更新源返回异常状态 HTTP {code}。"
        return out

    try:
        payload = json.loads(body or "null")
    except ValueError:
        out["error"] = ("更新源返回的不是有效 JSON（可能被网络中间层改写成了网页）。"
                        "若公司网络有拦截页，请把 update_feed 指向内网地址。")
        return out

    norm = normalize(payload)
    if norm is None:
        out["error"] = ("更新源返回的内容里没有可识别的版本号"
                        "（期望形如 tag_name=v2026.1029.1931）。")
        return out

    out.update(version=norm["version"], notes=norm["notes"],
               url=norm["url"], asset=norm["asset"])
    if is_newer(norm["version"], current):
        out["status"] = "update"
    elif parse_version(norm["version"]) == parse_version(current):
        out["status"] = "latest"
    else:
        out["status"] = "ahead"
    return out


def summary(res: dict) -> str:
    """把结果压成一行中文，供状态栏 / toast 使用。"""
    if not isinstance(res, dict):
        return ""
    st = res.get("status")
    if st == "update":
        return "发现新版本 {}（当前 {}）".format(res.get("version"), res.get("current"))
    if st == "latest":
        return "已是最新版本（{}）".format(res.get("current"))
    if st == "ahead":
        return "本机版本 {} 比发布版 {} 更新（开发版）".format(res.get("current"),
                                                          res.get("version"))
    return res.get("error") or "检查更新未完成"
