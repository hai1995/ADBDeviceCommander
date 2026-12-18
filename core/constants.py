"""
core.constants —— 全局常量、正则、纯函数（不依赖任何 UI）。
与 旧 Tk 版（已移除）（Tk 版）顶部同源；Web 版统一引用此处。
"""
import ctypes
import os
import re
import sys

from core.longpath import path_exists

# 项目根目录（core 位于 <root>/core/）
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
# 设备连接状态自动轮询间隔（毫秒）。
AUTO_REFRESH_MS = 5000
# 设备「断开宽限期」（秒，monotonic 计时）：某台设备从 adb 列表消失后，先保留
# 其勾选记忆并以置灰卡片展示；超过该时长仍未重连才当作真正断开、遗忘勾选。
# 必须按**时间**而不是刷新次数：手动刷新 / 事件触发的额外刷新同样会走
# plan_devices，按次数会让用户连点「刷新」时把 15 秒宽限压缩成几秒（真机日志
# 实测「短暂失联」后 9~10 秒就被移除，而设备在 USB 重枚举后其实还能回来）。
# 5s 自动轮询下约 3 个周期。
DEVICE_GONE_GRACE_S = 15.0
# 「预期会重启设备端 adbd」的操作（`adb root` / `adb unroot`）之后的断开宽限期
# （秒，monotonic）。默认 15 秒宽限是给「轮询抖动 / server 重启」用的，扛不住
# adbd 重启：adbd 一起来设备就从 `adb devices` 里消失，车机还要再等 USB 重枚举
# 与 system_server 就绪，十几秒内回不来是常态。按默认宽限算，设备卡会在 15 秒后
# 被判定「已断开（已移除）」、勾选记忆一并遗忘 —— 用户看到的现象正是「我只执行
# 了一条 adb root，设备就掉了」。登记预期重启后，这台设备改按本宽限计算：置灰
# 显示「短暂失联（重连中）」、保留勾选，回到列表即自动恢复，宽限随后回归默认值。
ADB_RESTART_GRACE_S = 90.0
# 宽限期内「消失但未真正断开」的设备在 UI 快照里的虚拟 state。
# 该设备此刻不在 `adb devices` 列表里（轮询抖动 / adb server 重启 / USB 重枚举），
# 但仍保留勾选记忆并继续以「置灰卡片」展示，避免用户看到设备瞬间消失、误以为
# 「程序自动断连」。is_usable() 对其恒为 False，不会成为命令下发目标。
ABSENT_STATE = "reconnecting"
# adb devices 单次轮询超时（秒）。轮询间隔仅 5s，超时不宜太长，否则一次卡死
# 会占满后续多个轮询周期（_busy 互斥虽防叠加，但用户侧感知为「列表长时间不动」）。
DEVICE_POLL_TIMEOUT = 10
# 「带型号」的完整轮询间隔（秒）。`adb devices -l` 会让 adb server 逐台读取
# 设备属性（型号 / product / device，老设备还会走一次 shell 查询）；在部分车机
# 或劣质 USB 链路上，每 5 秒一次的设备属性查询足以把本已脆弱的 transport 拖挂
# —— 现场现象正是「PowerShell 里只跑 `adb devices` 监测两分钟不掉，程序一开
# 没多久就掉线」。因此日常轮询改走不带 -l 的轻量查询（server 只回传 transport
# 状态，不再逐台碰设备），只有首次加载、手动刷新、新设备接入和每隔本值秒数
# 才补一次完整查询刷新型号。
DEVICE_LONG_POLL_EVERY_S = 300.0
# adb devices 结果可疑时的重试次数：本次解析结果为空、但上一轮还有已知设备时，
# 立即原样重试（间隔 DEVICE_RETRY_GAP_S 秒）。adb server 被其他工具（Android
# Studio / 另一份 adb 客户端）重启的瞬间，首次调用常返回空列表或超时。
DEVICE_RETRY_MAX = 1
DEVICE_RETRY_GAP_S = 0.6
# 连续刷新失败达到此次数后，尝试 `adb start-server` 自愈一次（server 被杀死时
# 后续所有调用都会立刻失败，不自愈则要等到用户手动干预）。
DEVICE_SERVER_HEAL_AFTER = 2
# adb 服务端维护窗口（秒，monotonic）：执行「重启ADB」这类 taskkill /
# kill-server / start-server 命令期间，暂停本程序的自动轮询。
# 原因：server 不在时任何 adb 客户端命令（包括 5s 一次的 `adb devices`）
# 都会**自动拉起一个 server**；它和命令自己的 kill-server / start-server
# 交叉执行时，几秒内 server 被反复杀/拉，USB transport 被撕掉后设备可能
# 再也回不来（真机现场：重启后设备短暂出现、随即 error: closed 并消失）。
# 6s 覆盖「taskkill + 1s + kill-server + 1s + start-server + 1s + devices」
# 的完整序列，并在 start-server 后再留出 USB 重枚举的安静时间。
ADB_MAINTENANCE_QUIET_S = 6.0
# 自动轮询刷新失败的提示最小间隔（秒）：失败时保留上次列表并按此间隔限频播报，
# 避免每 5s 一条把状态栏刷爆（手动刷新不受限，立即播报）。
FAIL_NOTICE_INTERVAL_S = 30.0
VERSION = "2026.1218.0659"

# 全局强调色（iOS 系统蓝），Web 版通过 CSS 变量使用
ACCENT = "#0A84FF"

# logcat 缓冲区可选范围。-b 后跟的缓冲区名；crash/system 在某些设备上需要
# 额外权限，采集失败会单独告警而不影响其它缓冲区。
LOGCAT_BUFFERS = {
    "main（主日志）": ["main"],
    "system（系统）": ["system"],
    "events（事件）": ["events"],
    "crash（崩溃）": ["crash"],
    "全部（main+system+events+crash）": ["main", "system", "events", "crash"],
}

# threadtime 格式：日期 时间 PID TID 级别 Tag: 消息
#   08-29 10:23:45.123  1234  1234 E TagName: the message
#
# tag 按 aosp 的 "%-8s: " 左对齐补空格到 8 列，所以短 tag 的冒号前必有若干空格：
#   08-29 10:23:45.123  1234  1234 I chatty  : uid=1000 expire 5 lines
#   08-29 10:23:45.123  1234  1234 E libc    : Fatal signal 11 (SIGSEGV)
# 因此 tag 与冒号之间必须允许空白（\s*），否则这类行整行判成「非 threadtime」
# 而走原样透传分支 —— 级别 / 仅异常 / 关键字过滤会对它们全部失效，libc 的
# native crash 也不再被识别为异常。
#
# 部分厂商 ROM 会在 tag 后附一段带方括号的子模块名（方括号内可含空格），例如：
#   11-27 16:51:00.859  3374  3698 I VIB_COLLECTION[ HeartbeatManager ]: send heart signal.
# 这类行的 tag 已不是单个 \S+ token；若仍用 (\S+?) 解析，整行同样会判成非
# threadtime 而走原样透传分支 —— 后果与上面一样：级别 / 仅异常 / 关键字过滤
# 对它们全部失效。用户按关键字（如 DataCollectManager）过滤时，会看到大量
# 不含该词的合法日志行漏过，误以为「过滤失效、下方一堆无关项」。
# 故 tag 组允许跟一个可选的 [..] 段（内部可为含空格的任意文本）。
LOGCAT_RE = re.compile(
    # group(1)=pid, (2)=tid, (3)=level, (4)=tag, (5)=msg
    r"^\d\d-\d\d \d\d:\d\d:\d\d\.\d+\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(\S+?(?:\[[^\]]*\])?)\s*:(.*)$",
)

# 异常/崩溃特征：Java 堆栈、AndroidRuntime、Native crash、信号量崩溃、ANR 等。
LOGCAT_EXC_RE = re.compile(
    r"(FATAL EXCEPTION|AndroidRuntime|java\.lang\.|j\.?ni\.|Caused by\s|"
    r"at [a-zA-Z][\w.$]*\(|Native crash|signal \d+ \(|tombstone|"
    r"Stack trace|backtrace|"
    r"\b(OutOfMemory|NullPointer|IllegalState|Runtime|IndexOutOfBound|"
    r"Security|ClassNotFound|ActivityNotFound|ServiceNotFound)"
    r"[A-Za-z]*Exception\b|\bANR\b|\bcrash\b|\bFATAL\b)",
    re.IGNORECASE,
)

# logcat 文本最多保留的行数（环形缓存，防止内存膨胀）
LOGCAT_MAX_LINES = 20000
# 单次轮询最多消费/分类多少条
LOGCAT_BATCH_MAX = 2000
# 渲染轮询间隔（毫秒）
LOGCAT_POLL_MS = 40
# 过滤输入防抖（毫秒）
LOGCAT_RERENDER_DEBOUNCE_MS = 250

# 实时监控「展示行数」软上限（行/秒，滑动窗口）。
# 设备日志洪流（嘈杂应用/chatty 刷屏）下，即便总线有积压背压，主线程也会被
# 「JSON 跨进程传输 + 解析 + 分帧渲染」持续占满 —— 表现为一开始监控整个
# 程序就卡顿。超出上限的行在源头直接丢弃（计数并在状态栏节流提示），
# 优先保住交互流畅；抓取（落盘）模式不受此限，文件里仍是全量。
LOGCAT_DISPLAY_MAX_LPS = 2500
# 「已丢弃 N 行」提示的最小间隔（秒）：高频丢弃时不要把状态栏也刷爆
LOGCAT_DROP_NOTICE_SEC = 3.0
# 两次提示之间至少累积多少丢弃行才值得再提示一次
LOGCAT_DROP_NOTICE_MIN = 50

# 录屏进程「意外死亡」检测步长（秒）：自动轮询线程按此间隔询问 VideoRecorder
# 是否有设备的 screenrecord 在无人停止的情况下退出（adb root / 设备重启 adbd
# 的典型后果）。检测到即自动收尾会话并让前端复位界面，否则界面会一直停在
# 「录制中」，用户点停止后才在约 10 秒的 pull 重试后看到「缺 moov 头」。
REC_DEATH_CHECK_S = 1.0

# Android `screenrecord` 的单段硬上限（秒）。不传 `--time-limit` 时它默认就是
# 180 秒，到点自行收尾退出。这个数字同时用于两处：
#   1) 界面提示「建议单次录制不超过 3 分钟」（见前端录屏卡片）；
#   2) 判定「进程退出」是**正常跑到上限**还是**被外力打断** —— 两者都表现为
#      本地 adb 客户端自己退出，不区分的话，录满 3 分钟会被报成「录屏被意外
#      中断、视频不完整，请完整重录」，用户白白重录一段本来完好的视频。
REC_MAX_S = 180
# 判定「跑到上限」的容差（秒）：进程退出时刻与 started 之差落在这个范围里即算
# 正常收尾。留 5 秒余量吸收设备端写 moov / 调度抖动。
REC_MAX_TOLERANCE_S = 5

# 自动分段的单段时长（秒）。显式传 `--time-limit`，而**不是**依赖 180 秒硬上限：
#   * 到点由 screenrecord 自己正常收尾（写回 moov），比被系统掐断稳妥；
#   * 留 10 秒余量，避免恰好撞上 180 秒硬上限时 moov 来不及写完（那种产物无
#     时长、播放不了）；
#   * 段长可控，续段时刻可预期（watcher 据此判定「这一段录满了」）。
# 用户不需要做任何操作：录满即自动接下一段，产物仍归同一个录屏会话。
REC_SEGMENT_S = 170
# 自动分段的段数上限（170s × 20 ≈ 57 分钟）。不设上限的话，一次忘停的录制会把
# 设备存储写满（每段都是几十上百 MB）；到上限按「正常收尾」处理并明确告知。
REC_MAX_SEGMENTS = 20

# 录屏中途设备掉线（典型是车机重启）后的等待窗口（秒）。
# 重启期间设备端 screenrecord 必然被杀、本地 adb 客户端随之中断，但重启是
# **可预期、会自己回来**的临时断开，不能按「录屏意外结束」处理——否则已录段
# 还躺在 /data/local/tmp 就被放弃，日志也会在收尾时被一并掐断（见
# record.py 的「录屏结束，日志必须同时结束」）。故进入等待：设备在窗口内
# 回来就**先拉回重启前的段、再自动接续下一段**，整场录制不中断。
# 300 秒覆盖车机冷启动（含 CAN/车身模块初始化，常 60~180 秒）；超过这个时间
# 基本可判定是拔线或设备故障，按意外结束收尾。用户随时可点「停止」立即收尾。
REC_REBOOT_WAIT_S = 300
REC_REBOOT_POLL_S = 3

# logcat 抓取在设备掉线后的自动重连参数。
# 录屏（视频流）+ 满缓冲全级别 logcat 同时跑是常规场景；USB 抖动导致 adb 短时
# 失联时，抓取**绝不能静默结束**——否则后续拿视频流对照日志分析时会发现日志有
# 缺口，这个功能就等于废了。故 `adb logcat` 因掉线 EOF 时，若 `device_present()`
# 确认设备确实掉了，会等设备在重连窗口内回来后**往同一个文件续写**，并在文件里
# 写入明确的缺口标记，绝不把缺口藏成一次「成功抓取」；若窗口耗尽仍未恢复，则
# 明确告警「文件存在时间缺口」，同样不伪装成成功。
LOGCAT_CAP_RECONNECT_MAX_S = 900    # 设备掉线后最长等待重连时间（秒，15 分钟）
LOGCAT_CAP_RECONNECT_POLL_S = 3     # 重连探测轮询间隔（秒）

# ---- 「设备仍在线、logcat 却自己退了」的自动重启 --------------------------
# 录屏（设备端 screenrecord）+ 满缓冲全级别 logcat 同时跑是常规场景：USB 带宽
# 被拉满、adb 抖动、logd 重启、别的工具 kill-server，都可能让 `adb logcat`
# 在设备**仍然在线**的情况下自己退出。旧实现遇到这一档只报一句「意外退出」
# 就收尾 —— 于是录屏还在继续，日志却从此刻停住，用户实况就是视频录到 11:14、
# 日志停在 10:50，后 24 分钟全丢，而且直到事后比对时间轴才发现。
# 处理方式与「设备掉线」一致：写缺口标记 → 退避 → 自动重启 → 继续写同一文件。
# 上限给得宽（小时级录制里偶发抖动可能十几次）：耗尽即说明链路已经病态，
# 再拉起也只是空转；「连续无进展」那条出口负责快速识别这种情况。
LOGCAT_CAP_RESTART_MAX = 60         # 单次抓取最多自动重启次数（防病态链路无限拉起）
LOGCAT_CAP_RESTART_NO_PROGRESS = 2  # 连续这么多次重启都没带来任何新日志就放弃
LOGCAT_CAP_RESTART_BACKOFF_S = 0.4  # 重启退避起始（秒），逐次翻倍
LOGCAT_CAP_RESTART_BACKOFF_MAX_S = 5.0
# 续写时新旧日志时间戳跨度超过该值 → 断连/中断期间产生的日志已经滚出设备
# 环形缓冲区、永远取不回来：必须写一条显式「缺失时段」标记。不写的话文件看
# 起来是连续的（用户正是因为「看不出丢了一段」才一直没发现日志是残缺的）。
LOGCAT_CAP_HOLE_WARN_S = 5.0
# 重连后 adb 会从缓冲区开头重放，按时间戳跳过的行数异常庞大时，说明这**不是**
# 重放而是设备时钟整体回退（跨年 / 系统校时）：继续跳过会把之后的日志全丢掉。
LOGCAT_CAP_REPLAY_SKIP_MAX = 2000   # 新会话（adb 重连、设备未重启）里允许按
                                # 「时间戳早于断点」跳过的最大行数。logcat
                                # 环形缓冲区默认 256KB，满了也就几千行。
                                # 设备重启过的会话不走这条路径（缓冲区已清空，
                                # 不存在重放，见 LOGCAT_CAP_REBOOT_UPTIME_SLACK_S）。
                                # 之前设 200000 太保守：车机重启后系统时间
                                # 没同步（回到某个旧年份），新日志 epoch 全部
                                # 比重启前的断点小，结果所有日志都被 continue
                                # 跳过，直到用户停止录制 —— 这才是用户反馈
                                # 「后段日志丢失」的真正根因。降到 2000 后：
                                #   · 真缓冲区重放（几百行） → 正常跳过
                                #   · 设备时间回退几十年 → 跳过 2000 行后就放弃
                                #     去重，全部接收，保住日志
# 「设备在本次抓取期间重启过」的 uptime 判定余量（秒）。重启时 logcat 的环形
# 缓冲区会被清空，此时**不存在「缓冲区重放」**；时间戳倒退只可能是车机时钟没
# 校时 / 校时回退。有了这个判据，遇到倒退可以立即按新日志接收，而不是先盲跳
# 2000 行（盲跳期间的日志是真的丢了）。10 秒用于吸收 adb 往返与采样误差。
LOGCAT_CAP_REBOOT_UPTIME_SLACK_S = 10

# 录屏收尾时校验「配套日志到底覆盖到哪」：日志最后一条距设备当前时刻超过这个
# 值就当场告警（视频 30 分钟、日志只覆盖前 10 分钟，必须在收尾时就说清）。
LOGCAT_COVERAGE_WARN_S = 60

# adb devices 输出的 state 字段 -> 中文说明
STATE_LABEL = {
    "device": "在线",
    "unauthorized": "未授权（请在设备屏幕上确认调试授权）",
    "offline": "离线（adb 已失去连接）",
    "recovery": "Recovery 模式",
    "sideload": "Sideload 模式",
    "no permissions": "无权限（注意 udev / 驱动）",
    # 宽限期内短暂失联的虚拟状态（设备卡置灰展示，见 core.devices.plan_devices）
    "reconnecting": "短暂失联（重连中）",
}

# WinMM waveIn 录音用到的 WAVEHDR 结构（模块级定义，保证录音器与测试共用同一内存布局）
class _WAVEHDR(ctypes.Structure):
    """WinMM WAVEHDR —— 字段顺序/宽度必须与 Windows SDK 逐字节一致。

    完整定义（mmeapi.h）：
        LPSTR  lpData;            // 指针
        DWORD  dwBufferLength;
        DWORD  dwBytesRecorded;
        DWORD_PTR dwUser;         // 指针宽度
        DWORD  dwFlags;
        DWORD  dwLoops;
        LPWAVEHDR lpNext;         // ← 指针，必须有，不能省
        DWORD_PTR reserved;       // 指针宽度

    曾经漏掉 lpNext：x64 下 sizeof 少 8 字节、reserved 的偏移错位，
    waveInPrepareHeader 按 SDK 布局读到错误的字段，返回 11
    （MMSYSERR_INVALPARAM「参数无效」）—— 表现是「麦克风能打开，但
    waveInPrepareHeader 失败，录音起不来」。这里补齐 lpNext，各指针字段
    保持 c_void_p（等价 DWORD_PTR），64/32 位下布局都正确。
    """
    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", ctypes.c_uint32),
        ("dwBytesRecorded", ctypes.c_uint32),
        ("dwUser", ctypes.c_void_p),
        ("dwFlags", ctypes.c_uint32),
        ("dwLoops", ctypes.c_uint32),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_void_p),
    ]


def state_label(state: str) -> str:
    """把 adb 的 state 字段翻译成中文说明；未知状态原样返回。"""
    return STATE_LABEL.get((state or "").strip(), state or "未知")


# Windows 文件名非法字符 + 控制字符（无线 ADB 的序列号形如 192.168.1.5:5555，
# 冒号正踩中；直接拼进文件名会让 open() 抛 FileNotFoundError，功能静默失败）。
_UNSAFE_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(text, fallback: str = "device") -> str:
    """把任意字符串（设备序列号等）净化为可安全用于文件名的片段。

    替换 Windows 非法字符为 `_`，并去掉 Windows 同样不接受的首尾空白与
    尾部点/空格；净化后不含任何字母数字（如全是非法字符）时回退 fallback。
    设备名仅用于展示/文件名，不影响 adb 命令里使用的原始序列号。
    """
    s = _UNSAFE_NAME_RE.sub("_", str(text if text is not None else ""))
    s = s.strip().rstrip(". ")
    if not any(ch.isalnum() for ch in s):
        return fallback
    return s


def unique_path(path, suffixes=()):
    """返回一个「当前不存在的」路径：已占用就补 `_2` / `_3`… 后缀。

    时间戳类文件名只精确到秒，而「停止 → 立刻再开始」很容易落在同一秒里。
    此时若直接写同名文件：txt 被 `open(..., "w")` 截断成 0 字节、zip 被
    `ZipFile(..., "w")` 覆盖、报告被整份替换 —— 上一份**用户已经拿到的产物**
    悄悄没了，界面上还显示着它的名字和大小。宁可多一个 `_2` 也不覆盖。

    suffixes：需要一并视为「已占用」的同源扩展名。抓取日志勾了「结束后打包」
    时，txt 会被打包成 `xxx.txt.zip` 并删掉源文件 —— 只查 txt 会误判为空位，
    停止时又把那份 zip 覆盖掉。
    """
    def taken(p):
        # 必须走 path_exists（长路径安全）：Windows 上 os.path.exists 碰到超过
        # 260 字符的路径**不报错，只是返回 False** —— 于是这里会认为「位置是
        # 空的」，把**用户上一份产物**的路径原样返回给调用方，随后被新文件
        # 覆盖。unique_path 存在的唯一目的就是别覆盖，这里正好是它失效的地方。
        if path_exists(p):
            return True
        return any(path_exists(p + sfx) for sfx in suffixes)

    if not taken(path):
        return path
    stem, ext = os.path.splitext(path)
    i = 2
    while taken(f"{stem}_{i:d}{ext}"):
        i += 1
    return f"{stem}_{i:d}{ext}"


def is_usable(state: str) -> bool:
    """只有 state == "device" 才能下发命令"""
    return (state or "").strip() == "device"


def posix_join(a: str, b: str) -> str:
    """按 POSIX 语义拼接两段路径并规范化斜杠。"""
    if not a or a == "/":
        return "/" + (b or "").lstrip("/")
    a = a.rstrip("/")
    b = (b or "").lstrip("/")
    if not b:
        return a or "/"
    return a + "/" + b


def fmt_size(n: int) -> str:
    """把字节数格式化为人类可读字符串。"""
    if n < 0:
        return ""
    if n < 1024:
        return f"{n:d} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024:
            if abs(n - int(n)) < 1e-6:
                return f"{int(n):d} {unit}"
            if n >= 10:
                return f"{int(n):d} {unit}"
            return f"{n:.1f} {unit}"
    return f"{int(n):d} TB"


def parse_ls_output(text: str):
    """解析 `ls -la` / `ls -la --time-style=long-iso` 输出。

    返回列表，每项为 dict：
      perm, links, owner, group, size, date, name, target, is_dir, is_link
    """
    out = []
    if not text:
        return out
    for line in text.splitlines():
        line = line.rstrip("\n")
        if not line.strip():
            continue
        parts = line.split()
        if not parts:
            continue
        if parts[0] in ("total", "Total"):
            continue
        perm = parts[0]
        if len(perm) < 2 or perm[0] not in "bcdlsp-":
            continue
        if len(parts) < 6:
            continue
        try:
            size = int(parts[4])
        except ValueError:
            continue
        # 日期有两种常见格式：
        #   1) 2024-01-01 12:00  (long-iso)
        #   2) Jan  1 12:00  或  Jan  1  2024
        if re.match(r"\d{4}-\d{2}-\d{2}", parts[5]):
            if len(parts) >= 7 and re.match(r"\d{2}:\d{2}", parts[6]):
                date = parts[5] + " " + parts[6]
                name_idx = 7
            else:
                date = parts[5]
                name_idx = 6
        else:
            # Mon D HH:MM 或 Mon D YYYY
            if len(parts) >= 8:
                date = " ".join(parts[5:8])
                name_idx = 8
            elif len(parts) >= 7:
                date = " ".join(parts[5:7])
                name_idx = 7
            else:
                continue
        if name_idx >= len(parts):
            continue
        # 名字必须从原始行的第 name_idx 个 token 起点切片到行尾，不能
        # `" ".join(parts[name_idx:])`：后者会把文件名里的连续空格塌成一个
        # （`my  file.txt` → `my file.txt`），下载/删除时命中错误路径。
        # token 起点可由 finditer 精确给出，名字里的任意空白原样保留。
        tokens = list(re.finditer(r"\S+", line))
        name = line[tokens[name_idx].start():]
        target = None
        # 只有符号链接（perm 以 l 开头）才有 ` -> target` 语义。对普通文件名
        # 里含 ` -> ` 的（如 `a -> b.txt`）误拆会把文件当成链接、路径也错。
        if perm.startswith("l") and " -> " in name:
            name, target = name.split(" -> ", 1)
        out.append({
            "perm": perm,
            "links": parts[1],
            "owner": parts[2],
            "group": parts[3],
            "size": size,
            "date": date,
            "name": name,
            "target": target,
            "is_dir": perm.startswith("d"),
            "is_link": perm.startswith("l"),
        })
    return out


def no_window_flags() -> int:
    """Windows 下隐藏子进程控制台窗口的 creationflags（非 Windows 恒为 0）。

    打包成 --windowed 的 GUI 进程本身没有控制台，而 adb 等外部子进程是控制台程序，
    默认会新建一个黑窗：设备轮询每 5s 一次，表现为「一闪一闪的黑框」。
    """
    import subprocess as _sp
    if sys.platform.startswith("win"):
        return getattr(_sp, "CREATE_NO_WINDOW", 0)
    return 0


def adb_kwargs(timeout=None, **extra) -> dict:
    """adb 子进程的统一参数：UTF-8 解码 + 隐藏控制台窗口。

    * adb 输出固定为 UTF-8（设备端中文文件名/日志），而中文 Windows 的默认编码
      是 cp936；不显式指定 encoding 就会解码成乱码。
    * 一并带上 no_window_flags()，避免打包 GUI 下每次调用闪黑窗。
    """
    kw = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "creationflags": no_window_flags(),
    }
    if timeout is not None:
        kw["timeout"] = timeout
    kw.update(extra)
    return kw


def adb_popen_kwargs(**extra) -> dict:
    """Popen 版统一参数（管道输出场景：logcat 监控 / 抓取 / 录屏）。"""
    kw = {
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "creationflags": no_window_flags(),
    }
    kw.update(extra)
    return kw


def program_dir() -> str:
    """程序自身所在目录（exe 旁目录 / 开发态项目根）。

    命令导入 / 导出默认值落到此处：用户不指定路径时，备份文件就生成在
    程序同目录，方便随程序一起拷贝分发，也符合「程序运行处的路径」直觉。

    两段式打包（启动器 + 运行时缓存）下要特别注意：内层程序实际跑在
    %LOCALAPPDATA%\\...\\runtime\\<版本>-<指纹>\\ 里，**不是**用户放 exe 的地方。
    启动器通过环境变量 ADCDC_PROGRAM_DIR 把「分发目录」传进来，这里优先采用
    —— 否则 config.json / commands.json 会写进缓存目录，换版本清缓存时用户的
    配置和命令库会跟着一起消失。
    """
    override = (os.environ.get("ADCDC_PROGRAM_DIR") or "").strip()
    if override and path_exists(override):
        return os.path.abspath(override)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return PROJECT_ROOT


def resource_path(rel: str) -> str:
    """解析打包态 / 开发态下的资源路径。

    优先级：运行文件（exe 或脚本）同目录  >  PyInstaller 解包目录(_MEIPASS)。

    打包后，可编辑资源（commands.json / assets / frontend）优先使用 exe
    旁那份；不存在时才回退到内置解包副本。
    """
    base_dir = program_dir()
    local = os.path.join(base_dir, rel)
    if path_exists(local):
        return local
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return os.path.join(meipass, rel)
    return local
