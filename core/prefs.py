"""
core.prefs —— 用户配置持久化（config.json，纯逻辑 headless 可测）
====================================================================
存放可跨会话记忆的**全部用户可配置项**（开关 / 过滤条件 / 保存路径等），
统一落在运行目录（exe 同目录）下的 config.json 里。用户拷走这一个文件，
就能在另一台电脑上同步全部设置。

文件从「打包那一刻」就存在：build.py 会把一份**默认值版** config.json 放进
dist/（与 exe 同目录），用户打开目录就能看到全部可配置项；运行时若文件
缺失（用户手删 / 开发态），ensure_prefs_file() 启动即按默认值补建一份，
之后每次启动都从这一个文件加载以往的设置。

配置项清单：
  * save_dir   默认保存目录（截图 / 录屏 / 下载，三页共享）
  * auto_open_dir + auto_open_shot/rec/download/capture/diag
               操作结束后自动打开保存目录的两级开关（全局总闸 AND 分项），
               默认全关。见 PREFS_DEFAULTS 内说明；配置页管总闸与全局路径，
               各功能页管自己的分项复选框。
  * adb_dir    当前生效的 adb 目录（可为空 = 用系统 PATH；由关于页下拉选中后写入）
  * adb_dirs   用户保存的多个 adb 候选目录（JSON 数组字符串，去重/规整；
               关于页下拉列出这些，选中某项即写回 adb_dir 并即时切换生效）
  * shot_to_clipboard  截图后是否同步写入系统剪贴板（默认开启）
  * keep_input 设备指令输入框「保留输入内容」（默认开启）
  * cmd_filter 指令台搜索框的过滤关键字
  * cmd_order  指令台卡片的拖动排序结果（逗号分隔的命令 id；留空 = 按点击频次自动排）
  * cmd_timeout  单条命令的兜底超时秒数（默认 0 = 不限制；需要的话可设正值）
  * builtin_scope  「内置」组的设备类型筛选（空串 = 全部 / 通用 / 车机 / 手机）
  * cmd_workspaces  指令台工作区的名字（逗号分隔，顺序即 tab 顺序）
  * cmd_active_ws   上次停留的工作区名（留空 = 第一个；名字对不上则回退）
  * sidebar_collapsed  设备栏（已连接设备列表）收起状态（默认展开）
  * lc_keyword / lc_levels / lc_only_exc / lc_autoscroll / lc_buffer
               Logcat 实时监控的过滤条件（关键字 / 级别 / 仅异常 / 自动滚动 / 缓冲区）
  * lc_cap_zipstop / lc_cap_levels
               Logcat 落盘抓取（结束后打包 / 级别过滤）
  * rec_logcat / rec_logcat_narrow / rec_mic / rec_zip /
    rec_pointer_location / rec_show_touches
               录屏各开关（同步 logcat / 录制期间收窄 logcat / 电脑麦克风 /
               结束后打包 / 指针位置 / 触摸圆点）
  * scrcpy_path  用户手动指定的 scrcpy 目录或可执行文件（留空 = 自动探测）
  * mirror_*     备用投屏的参数（播放器路径 / 分辨率 / 码率 / 预览帧率 /
                 预览区宽高 mirror_view_w / mirror_view_h，0 = 自适应）
  * perf_pkg / perf_pkg_all / perf_interval_ms / perf_metric / perf_thresholds
               性能监控的目标应用 / 采样间隔 / 图表当前指标 / 告警阈值表达式
  * wifi_port / wifi_recent
               无线调试的端口与最近连接过的地址（逗号分隔，最新在前）
  * apk_replace / apk_downgrade / apk_grant
              APK 安装的默认选项（覆盖 / 允许降级 / 授予全部权限）
  * file_upload_dir 文件区「上传」上次选择的本地目录（原生文件对话框的初始位置；
              空 = 用程序目录）。记住它，避免每次上传都从默认目录重新找起。
  * ui_dump_channels 元素审查每台设备上次成功的 dump 通道（JSON 对象字符串，
              serial -> "tty"/"file"）。车机 ROM 常见 /dev/tty 通道不通、每次都要
              先失败再降级，记住成功通道后下次直接走它；无效项 / 坏 JSON 容错跳过。
  * tool_tab_order  工具区子 tab 的顺序（逗号分隔的 tab key；留空 = 用 HTML
              默认序：shot → rec → scrcpy → apk → appmgr → monkey → diag → ui）。
              前端按 DOM 的 data-tool-tab 推导 key，新增 tab 自动补到末尾。
              长按拖动子 tab 后写入。
  * tool_active_tab 上次停留的工具区子 tab（留空 = 兜底到 shot）。只记 key，
              启动时若该 key 已不存在（版本删了某项）则回退到默认项。
  * main_active_tab 上次停留的主 tab（cmd / tools / perf / logcat / files / about；
              留空 = 兜底到 cmd「设备指令」）。同样只记 key，失效则回退第一项。
  * main_tab_order 顶部主 tab 的排列顺序（逗号分隔的 tab key；留空 = 用 HTML
              默认序：cmd → tools → perf → logcat → files → about）。长按拖动
              页签后写入；失效 key 忽略、未来新增项补到末尾。

跨设备同步的两条关键约定：
  * **旧文件自动迁移**：早期版本用 settings.json 存同样的内容。启动时若
    config.json 不存在而 settings.json 存在，则读旧文件 → 写入 config.json
    → 提示一次。旧文件保留不删（用户可自行比对 / 删除）。
  * **路径失效自动回退**：save_dir 存的是绝对路径，拷到另一台电脑上该路径
    通常不存在。此时本机改用默认目录（~/Pictures/ADB）并在状态栏提示，
    但**不把回退结果写回文件**——文件里的原值是源设备上的正确路径，
    回拷回去依然有效。详见 resolve_save_dir()。

安全防错（用户手改 json / 前端传错 / 文件损坏）：
  * 只读写 prefs_path()（exe 旁可编辑的那一份，恒不进 _MEIPASS 临时目录），
    JSON 损坏 / 不存在 / 只读时静默回退默认，绝不抛异常打断启动；
  * sanitize_prefs 逐字段做类型校验：已知键存在但类型 / 取值非法时回退该项
    默认值（例如 "keep_input": "yes" → True、lc_levels 含 "Z" → 全选），
    未知键原样保留（用户手改的自定义字段 / 未来版本字段不被抹掉）；
  * 「键缺失 = 用界面默认勾选」语义不变：sanitize 不替用户补写缺失键；
  * save_prefs 采用「读-合并-写」+ 临时文件原子替换，绝不整文件覆盖，
    写入前对 patch 同样跑 sanitize——前端误传也不会把文件写坏。

设计约定：默认值集中在 PREFS_DEFAULTS 一处，前端 HTML 的默认勾选与之对齐
（新增开关时两边同步改），避免「后端默认 False、界面默认勾选」的漂移。
"""
import contextlib
import json
import os
import threading

from core.constants import program_dir, resource_path
from core.filelock import exclusive_file_lock, lock_path_for
from core.longpath import long_path, path_isdir, path_isfile

# save_prefs 的「读-合并-写」整体互斥锁（见 save_prefs 的说明）。
# 模块级：所有调用方共用同一把，跨线程串行化写入。
_SAVE_LOCK = threading.Lock()

PREFS_FILE = "config.json"
# 早期版本（第三轮及以前）用的配置文件名。启动时若 config.json 缺失而本文件
# 存在，则自动迁移内容到 config.json（旧文件保留不删，仅作备份）。
LEGACY_PREFS_FILE = "settings.json"

# 本进程已前插到 PATH 的 adb 目录（用于幂等与摘除）
_applied_adb_dir = None

# 合法日志级别（与 core.logcat / 前端级别复选框的 value 严格同集合）
VALID_LEVELS = ("V", "D", "I", "W", "E", "F")

# ---- 配置 schema：键 -> 默认值。缺失键不回填（走界面默认），非法值回退到此 ----
PREFS_DEFAULTS = {
    # 通用
    "save_dir": "",
    # 操作结束后自动打开保存目录（两级开关，必须**都为真**才生效）：
    #   auto_open_dir    全局总闸（配置页）。关掉=所有功能都不弹文件夹；
    #                    这是总开关，避免批量操作时被连续弹出的窗口打断。
    #   auto_open_shot / rec / download / capture / diag
    #                    各功能页级复选框。全局开时，只有对应分项也勾上的功能
    #                    才在完成后打开所在文件夹（shot=截图, rec=录屏,
    #                    download=文件下载, capture=logcat 落盘抓取, diag=诊断包）。
    # 默认全关：自动弹文件管理器会抢焦点，尤其批量操作时很打扰，必须由用户显式开启。
    "auto_open_dir": False,
    "auto_open_shot": False,
    "auto_open_rec": False,
    "auto_open_download": False,
    "auto_open_capture": False,
    "auto_open_diag": False,
    "adb_dir": "",
    # 关于页保存的多个 adb 候选目录（JSON 数组字符串）。下拉列出这些路径，
    # 选中后写回 adb_dir 并即时切换生效。空串 = 没有额外保存过路径。
    # 与 cmd_history / file_fav_paths 同一约定：偏好里用 JSON 字符串存数组。
    "adb_dirs": "",
    "shot_to_clipboard": True,
    # 截图是否写入保存目录（默认开启）。关掉后截图仍会生成预览、可复制到
    # 粘贴板，只是不往保存目录落盘（临时副本重启时清理），方便只想看一眼的场景。
    "shot_save_file": True,
    "keep_input": True,
    "cmd_filter": "",
    # 界面主题：dark / light / system（跟随系统 prefers-color-scheme）。落盘后重启恢复，
    # 切换实时生效（前端设 <html data-theme> 并联动原生标题栏）。非法值回退 dark。
    "theme": "dark",
    # 指令台卡片的手动排序（长按拖动后落盘）：逗号分隔的命令 id，按「先后」
    # 依次排列。只有被拖过的分组里的 id 会写进来 —— 没拖过的分组仍按点击
    # 频次自动排（常用靠前），不会因为顺手拖了一张卡就把自动排序整体冻住。
    "cmd_order": "",
    # 指令台「内置」组的设备类型筛选（scope）：空串 = 全部，或 通用 / 车机 / 手机。
    # 单值字符串约定，非法值由前端忽略（保持「全部」）。
    # （早年的 builtin_folded——二级分组折叠状态——已随该功能一并删除；
    # 旧 config.json 里的残留值按「未知键」原样保留，不报错不生效。）
    "builtin_scope": "",
    # 指令台工作区（子 tab）布局：逗号分隔的工作区名，第一个对应默认工作区。
    # 与 cmd_order 同一套「逗号串」约定 —— 多值存成一个字符串，
    # 读写都不用处理嵌套结构，手改 config.json 也不容易写坏。
    # 只记名字（顺序即 tab 顺序），不记各 tab 的输出内容：那是运行态，重启即新。
    "cmd_workspaces": "",
    # 上次停留的工作区名（留空 = 默认工作区）。记名字而不是内部 id：id 是按创建
    # 顺序给的，关掉中间一个再重启，同一个 id 会指向另一个工作区。名字对不上
    # （改过名 / 已关闭 / 手改坏）就回退到第一个。
    "cmd_active_ws": "",
    # 单条命令的兜底超时（秒）。默认 0 = 不限制 —— 用户自己写的无限循环脚本、
    # 长时间跑的构建工具等都不应被自动终止。若某条命令真的卡住（读 stdin 的
    # 哑工具），用户点「停止」按钮即可随时 kill 会话。
    # 需要自动超时保护的场景可手动设正值（秒），范围 0~3600。
    "cmd_timeout": 0,
    # 设备栏（已连接设备列表）收起状态：侧边栏折叠，内容区让出宽度
    "sidebar_collapsed": False,
    # 指令台左栏（命令库面板）收起状态：折叠后指令输出区吃满宽度，
    # 给正在跑长输出命令 / 多设备并发输出的用户更多空间。
    "cmd_panel_collapsed": False,
    # Logcat 实时监控
    "lc_keyword": "",
    "lc_levels": list(VALID_LEVELS),
    "lc_only_exc": False,
    "lc_autoscroll": True,
    "lc_buffer": "",
    # Logcat 子 tab（落盘抓取 / 实时监控）上次停留项。
    # 与 tool_active_tab 同一套「只记 key、失效回退」约定；留空 = 落盘抓取。
    "lc_active_tab": "",
    # Logcat 落盘抓取
    "lc_cap_zipstop": True,
    "lc_cap_levels": list(VALID_LEVELS),
    # 录屏（指针位置 / 触摸圆点默认开启：回顾操作过程时最直观。
    # rec_logcat / rec_zip 自 v2026.1028 起也改为**默认开启**：
    # 「录一段能复盘的屏」本来就要带日志、也要打包成 zip，绝大多数用户不会去关它，
    # 默认关着等于每次都要手动勾两下。老配置文件里的 false 由
    # _migrate_rec_defaults() 一次性翻转（见那里的说明）。
    "rec_logcat": True,
    # 录制期间收窄 logcat（默认关闭，保证配套日志完整）：
    # 默认走 `-b all` + 全级别，配套日志覆盖全部缓冲区与 V/D/I/W/E/F；
    # 叠加 `-T 1`（只跟流、不回放历史缓冲）与 v41 音频时钟直驱后，全量抓取
    # 已不再像早期那样把车机历史缓冲整段灌过 USB 并拖偏音画。
    # 仅在车机确实变慢 / 画面断续时才由用户显式勾选本项：开启后走设备端
    # `-b main -b system -b crash` + `*:I`，V/D 与 events/radio/kernel 在
    # 设备侧即被丢弃、无法事后补回。界面上有醒目风险说明，默认不替用户做
    # 这个取舍（开发反馈录制日志缺失即源于旧版默认收窄）。
    "rec_logcat_narrow": False,
    "rec_zip": True,
    # 电脑麦克风：默认关闭。录的是**本机麦克风**（说话声），不是电脑播放的声音；
    # 仅 Windows 且需要系统麦克风隐私权限，因此不默认开启，由用户显式勾选。
    "rec_mic": False,
    "rec_pointer_location": True,
    "rec_show_touches": True,
    # 工具页已由「多张可折叠卡片」改为「子 tab」（每项整页展示），因此原来
    # shot_collapsed / rec_collapsed / scrcpy_collapsed / apk_collapsed /
    # diag_collapsed 五个折叠态键全部废弃。老 config.json 里残留的旧键不会被删（sanitize 对
    # 未知键原样保留），只是不再读写，不影响启动。
    "tool_tab_order": "",
    "tool_active_tab": "",
    # 主 tab（设备指令 / 工具 / 性能监控 / Logcat / 文件 / 关于）上次停留项。
    # 与 tool_active_tab 同一套「只记 key、失效回退」约定；留空 = 设备指令。
    "main_active_tab": "",
    # 主 tab 的排列顺序（逗号分隔的 tab key；留空 = 用 index.html 的默认序
    # cmd → tools → perf → logcat → files → about）。长按拖动页签后写入。
    # 与 tool_tab_order 同一套「失效 key 忽略、新增项补到末尾」约定。
    "main_tab_order": "",
    # 无线调试（Wi-Fi ADB）：
    #   wifi_port    上次用的连接端口（默认 5555；adb tcpip 换过端口的话记住它）
    #   wifi_recent  最近连接过的地址，逗号分隔、最新在前（最多 5 条）
    # 地址只是「上次连过」的快捷入口，不含任何凭证；设备 IP 变了点一下重连即可。
    "wifi_port": 5555,
    "wifi_recent": "",
    # 文件区「上传」上次选择的本地目录：原生文件对话框下次从这里打开，而不是
    # 每次都从程序目录重新翻。选定文件后由后端把其所在目录写回这里。空串 =
    # 尚无记录 / 走默认程序目录；路径失效（换了电脑）时自动回退默认，不写回文件。
    "file_upload_dir": "",
    # 元素审查 dump 通道记忆：JSON 对象字符串 {serial: "tty"|"file"}。
    # 车机 ROM 常见 /dev/tty 通道不通，每次采集都先失败再降级白等一次；记住每台
    # 设备上次成功的通道，下次直接走它。与 adb_dirs 同一套「JSON 字符串存结构」
    # 约定。空串 = 无记录 / 全走默认（tty 优先）。跨设备拷配置时 serial 不通用，
    # 命中不了就是默认顺序，不会出错。
    "ui_dump_channels": "",
    # APK 安装选项（工具页「应用安装」卡）：默认覆盖安装 —— 测试时反复装同一个
    # 包是常态，不勾 -r 每次都要先卸载，反而多一步还容易打断正在跑的用例。
    # 允许降级 / 授予全部权限都**默认关闭**：前者会静默覆盖设备上的更高版本，
    # 后者给被测应用开全部运行时权限，可能掩盖权限相关的缺陷。
    "apk_replace": True,
    "apk_downgrade": False,
    "apk_grant": False,
    # 诊断包（一键收集设备信息 / 日志尾部 / 进程 / 应用 / ANR）：
    #   diag_with_logcat   是否包含 logcat 尾部（默认包含：排障时最常要的就是它）
    #   diag_logcat_lines  尾部行数（默认 2000 ≈ 300 KB 文本，压缩后几十 KB）
    "diag_with_logcat": True,
    "diag_logcat_lines": 2000,
    # 投屏：用户手动指定的 scrcpy 目录 / 可执行文件（空 = 自动探测）
    "scrcpy_path": "",
    # 备用投屏（没装 scrcpy 时用）：播放器路径、分辨率、码率、低帧率预览帧率。
    # mirror_size 留空 = 按设备分辨率自动缩到长边 1080。
    "mirror_player_path": "",
    "mirror_size": "",
    "mirror_bitrate": 8,
    "mirror_fps": 2,
    # 预览区大小（工具页内嵌那张截图）：0 = 自适应（CSS 限制长边 280px）。
    # 用户拖动右下角手柄后按像素记住，下次投屏还原成同样大小。
    "mirror_view_w": 0,
    "mirror_view_h": 0,
    # Monkey 压力测试页全部用户设置（JSON 对象字符串）：模式（指定应用 / 全系统）、
    # 已选应用包名、含系统应用、事件数 / 时长 / 间隔 / 种子 / 日志等级、同步 Logcat、
    # 高级事件占比与忽略选项。空串 = 全部用界面默认。与 lc_presets 同一套
    # 「JSON 字符串存结构」约定；前端解析失败静默回退界面默认，不影响启动。
    "monkey_settings": "",
    # 性能监控（CPU / 内存 / FPS / 电量 / 温度）
    #   perf_pkg      目标应用包名（留空 = 自动跟随前台应用）
    #   perf_interval_ms 采样间隔（毫秒，夹在 200~10000）
    #   perf_metric   图表当前展示的指标（cpu / mem_used / pss / fps / jank / batt / temp）
    #   perf_thresholds 告警阈值表达式，形如 "fps<45,jank>8,temp>42,cpu>85"
    #                 留空 = 用内置基线；"off" = 关闭全部告警；写几段就只判几段
    #                 （覆盖式：删掉一段等于关掉这条）。界面上改阈值也落到这里。
    "perf_pkg": "",
    # perf_pkg_all 「应用包名」下拉框是否连系统应用一起列出来（默认只列第三方：
    #                性能测试盯的是被测 App，几百个系统应用只会稀释搜索结果）
    "perf_pkg_all": False,
    "perf_interval_ms": 1000,
    "perf_metric": "cpu",
    "perf_thresholds": "",
    # 版本更新（见 core/update.py）
    #   update_check            启动后自动检查新版本（默认开：这是「不想手动问同事
    #                           现在该用哪版」的唯一出路；关掉后仍可在关于页手动查）
    #   update_feed             更新源地址。留空 = 用 core.update.FEED_URL（GitHub
    #                           Releases）。内网部署时改成自建 version.json 地址，
    #                           字段只要 version / notes / url 三个即可。
    #   update_skipped_version  点过「跳过此版本」的版本号：同版本不再自动弹窗
    #                           （手动检查仍会如实显示，否则用户以为检查坏了）
    "update_check": True,
    "update_feed": "",
    "update_skipped_version": "",
}

# 数值型键的合法范围（含端点）：越界 / 非数字一律回退默认，避免手改 config.json
# 时把码率写成 0、把帧率写成 100 把机器压垮（帧率 100 等于每 10ms 抓一次截图）。
INT_RANGES = {
    "mirror_bitrate": (1, 50),      # Mbps：1M 够看文字，50M 已是 USB 的上限
    "mirror_fps": (1, 10),          # 低帧率预览：再高只会白烧 CPU 与 adb 带宽
    # 预览区大小：0 = 自适应；上限按 2K 屏留量，拖过头也不会写出一个比屏幕还大
    # 的尺寸（那种窗口下次启动会横跨整个桌面，用户很难再拖回来）
    "mirror_view_w": (0, 2400),
    "mirror_view_h": (0, 2400),
    "perf_interval_ms": (200, 10000),  # 性能采样间隔：一次采样本身要 200~400ms
    # 命令兜底超时：下限 5s（低于这个值连 `adb install` 都跑不完，等于天天误杀），
    # 上限 1 小时（再长就没有兜底的意义了，不如显式设 0 关掉）
    "cmd_timeout": (0, 3600),
    # 无线调试端口：1024 以下是系统保留端口（非 root 绑不上），65535 是上限
    "wifi_port": (1024, 65535),
    # 诊断包 logcat 行数：下限 100（再少没有排障价值），上限与 core.diag 的
    # MAX_LOGCAT_LINES 一致（5 万行 ≈ 7 MB，压缩后 1~2 MB，能随手发出去）
    "diag_logcat_lines": (100, 50000),
}

# 旧版键名 → 新键名（录屏「指针显示」从 screenrecord --show-pointer 参数改为
# 系统设置 pointer_location overlay，键随之改名）。加载时迁移一次：
# 用户显式关掉过指针显示的话，升级后不应发现设置悄悄复位。
_KEY_MIGRATION = {
    "rec_show_pointer": "rec_pointer_location",
}

# 一次性迁移标记键：rec_logcat / rec_zip 的**旧默认值**是 False，历史配置文件里
# 也就真实地写成了 false。这两项改成「默认开启」后，只改 PREFS_DEFAULTS 是没用
# 的——文件里那个 false 仍然胜出，升级后界面看起来毫无变化。故加载时翻转一次，
# 并把标记写进文件；标记存在就不再翻转：用户之后手动关掉，不会被下次启动又打开。
REC_DEFAULTS_FLAG = "rec_defaults_on"
REC_DEFAULTS_KEYS = ("rec_logcat", "rec_zip")

# 布尔型键（type(x) is bool 或 0/1 均可；字符串 "true" 等一律按非法回退默认，
# 避免把用户手写的 "false" 字符串在 Python 里当成真值——这正是防错要拦的）
BOOL_KEYS = frozenset(k for k, v in PREFS_DEFAULTS.items()
                      if isinstance(v, bool))
STR_KEYS = frozenset(k for k, v in PREFS_DEFAULTS.items()
                     if isinstance(v, str))
LEVEL_LIST_KEYS = frozenset(k for k, v in PREFS_DEFAULTS.items()
                            if isinstance(v, list))
# 数值型键（bool 是 int 的子类，必须先被 BOOL_KEYS 认领，故这里显式排除）
INT_KEYS = frozenset(k for k, v in PREFS_DEFAULTS.items()
                     if isinstance(v, int) and not isinstance(v, bool))

# 取值白名单键：只允许枚举内的值，非法值回退默认（不静默接受陌生字符串）。
THEME_CHOICES = ("dark", "light", "system")
CHOICE_KEYS = {"theme": THEME_CHOICES}


def _as_int(v, default, lo, hi):
    """宽松整数转换：只认 int / 纯数字字符串，且必须落在 [lo, hi]。

    手改 config.json 时最常写成 "8"（带引号）——直接 int() 又不是不行，
    但 "8M" 这类会抛异常；一律用 str 化后再判纯数字，既不误收也不抛错。
    """
    n = v
    if isinstance(v, str):
        s = v.strip()
        # 用 isdecimal 而不是 isdigit：后者对「非十进制数字」也返回 True
        # （'²'、'①' 之类），随后 int() 抛 ValueError —— 而 sanitize_prefs 的调用
        # 链（启动 → load_prefs → 各控制器）没有任何兜底，一个写在 config.json
        # 里的上标数字就能让程序启动即崩，且报错只有一句 invalid literal。
        # 全角数字（'１２'）isdecimal 仍为 True，int() 也认，属于合法输入。
        # 但 Python 3.11+ 对十进制位数有 int_max_str_digits 上限（默认 4300），
        # config.json 里一个 "9"*5000 这样的超长串 isdecimal 仍为 True，直接
        # int() 会抛 ValueError —— 启动链（sanitize→load→boot）没有任何兜底，
        # 界面就卡在「连接中」。这里吞掉该异常并回退默认，不影响带前导零
        # （"0001"）或全角等其它合法数字的原语义。
        if s.isdecimal():
            try:
                n = int(s)
            except ValueError:      # 超过 int_max_str_digits 的超长数字串
                n = None
        else:
            n = None
    if isinstance(n, bool) or not isinstance(n, int):
        return default
    if n < lo or n > hi:
        return default
    return n


def default_prefs() -> dict:
    """全部配置项 + 默认值的一份新 dict（列表值深拷贝，改它不污染 schema）。

    两个使用方共用同一来源，杜绝「模板与 schema 漂移」：
      * build.py 打打包时生成 dist/ 旁的默认 config.json；
      * ensure_prefs_file() 在启动时补建缺失的配置文件。
    """
    out = {}
    for k, v in PREFS_DEFAULTS.items():
        out[k] = list(v) if isinstance(v, list) else v
    return out


def default_prefs_json() -> str:
    """默认配置的 JSON 文本（缩进 2、ensure_ascii=False、结尾换行）。

    序列化格式只此一处定义：build.py 生成的模板文件与运行时补建的配置文件
    必须字面一致，否则用户比对两份文件时会以为少了几项。
    """
    import json
    return json.dumps(default_prefs(), ensure_ascii=False, indent=2) + "\n"


def _as_bool(v, default):
    """宽松布尔转换：只认真 bool 与 0/1，其余（含 "true"/"yes" 字符串）回退默认。

    手改 config.json 时最常写错的就是把 true 写成带引号的 "true" ——
    非空字符串在多数语言里都是真值，用户写 "false" 反而得到开启，故一律不认。
    """
    if isinstance(v, bool):
        return v
    if isinstance(v, int) and not isinstance(v, bool) and v in (0, 1):
        return bool(v)
    return default


def _as_levels(v, default):
    """日志级别列表：必须是由 V/D/I/W/E/F 组成的列表（空列表 = 一个都不要，
    是合法值，不能回退）。非法（字符串 / 含未知级别 / 非列表）回退默认。"""
    if not isinstance(v, list):
        return default
    picked = [x for x in v if isinstance(x, str) and x in VALID_LEVELS]
    if len(picked) != len(v):
        return default        # 含非法元素：整项回退，不静默吞掉用户的选择
    # 去重并按 V/D/I/W/E/F 固定序返回（前端勾选顺序无关紧要，落序稳定便于比对）
    return [lv for lv in VALID_LEVELS if lv in set(picked)]


# ---- adb 候选目录（关于页多路径下拉）的规整 / 去重 ----
# 上限防止手改配置或脚本写入成千上万条把下拉撑爆。
MAX_ADB_DIRS = 20


def _split_any(path):
    """按 / 或 \\ 中靠后的那个切分，兼容 Windows / POSIX 两种写法。"""
    return max(path.rfind("/"), path.rfind("\\"))


def normalize_adb_dir(value) -> str:
    """把用户填的 adb 目录规整成可比较的字符串；不做存在性检查。

    处理：去首尾空白、去掉一对包裹引号（从资源管理器「复制为路径」常自带引号）。
    兼容填 adb.exe 全路径（归到其所在目录）——只有 adb.exe 这个后缀是明确的
    可执行文件、可安全归到父目录；不带扩展名的 `adb` 也可能是普通目录名，
    这里不擅自剥离，交给 apply_adb_dir 用 path_isfile 现场判定。
    非字符串 / 空串一律返回空串。
    """
    if not isinstance(value, str):
        return ""
    s = value.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    if not s:
        return ""
    idx = _split_any(s)
    base = s[idx + 1:] if idx >= 0 else s
    # adb.exe 是明确的可执行文件名，归到父目录；`adb` 留原样（可能是目录名）
    if base.lower() == "adb.exe" and idx >= 0:
        s = s[:idx]
    return s.strip()


def parse_adb_dirs(raw) -> list:
    """把 adb_dirs 偏好（JSON 数组字符串）解析为规整、去重、有上限的目录列表。

    容错：坏 JSON / 非数组 / 元素非字符串 / 空串一律跳过，绝不抛异常；
    去重按各平台自己的路径语义（Windows 大小写不敏感）。
    """
    if isinstance(raw, str):
        if not raw.strip():
            return []
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return []
    elif isinstance(raw, (list, tuple)):
        data = raw
    else:
        return []
    if not isinstance(data, (list, tuple)):
        return []
    out, seen = [], set()
    for item in data:
        d = normalize_adb_dir(item)
        if not d:
            continue
        key = os.path.normcase(os.path.normpath(d))
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
        if len(out) >= MAX_ADB_DIRS:
            break
    return out


def serialize_adb_dirs(paths) -> str:
    """把路径列表规整去重后序列化为偏好字符串（空列表存空串）。"""
    clean = parse_adb_dirs(paths)
    return json.dumps(clean, ensure_ascii=False) if clean else ""


# ---- 元素审查 dump 通道记忆（serial -> tty/file）----
# 通道是设备固有属性（同一 ROM 每次都一样），记下来避免每次都先试失败的那条。
# 上限防止手改配置写入成千上万条。
MAX_UI_DUMP_CHANNELS = 100
DUMP_CHANNELS = ("tty", "file")


def parse_ui_dump_channels(raw) -> dict:
    """把 ui_dump_channels 偏好解析成 {serial: channel} 字典。

    容错：坏 JSON / 非对象 / 值不是 tty|file / 空 serial 一律跳过，绝不抛异常。
    serial 作为 dict 键天然去重；上限截断在插入顺序靠前的条目。
    """
    if isinstance(raw, str):
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return {}
    elif isinstance(raw, dict):
        data = raw
    else:
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for serial, ch in data.items():
        if not isinstance(serial, str) or not serial.strip():
            continue
        if not isinstance(ch, str) or ch not in DUMP_CHANNELS:
            continue
        out[serial.strip()] = ch
        if len(out) >= MAX_UI_DUMP_CHANNELS:
            break
    return out


def serialize_ui_dump_channels(mapping) -> str:
    """把通道字典规整后序列化为偏好字符串（空字典存空串）。"""
    clean = parse_ui_dump_channels(mapping)
    return json.dumps(clean, ensure_ascii=False) if clean else ""


def adb_dir_exists(path) -> bool:
    """候选目录在本机是否存在（支持目录 / adb(.exe) 全路径两种写法）。"""
    if not isinstance(path, str) or not path.strip():
        return False
    d = path.strip().strip('"').strip()
    if not d:
        return False
    idx = _split_any(d)
    base = d[idx + 1:] if idx >= 0 else d
    if base.lower() in ("adb.exe", "adb") and path_isfile(d):
        return True
    return path_isdir(d)


def sanitize_prefs(raw):
    """校验并清洗偏好字典，返回 (clean, warnings)。

    clean：已知键逐个过类型校验（非法 → PREFS_DEFAULTS 的默认值）；
    未知键原样保留（不抹掉用户手改内容 / 未来版本字段）。
    warnings：被纠正的键的可读说明（供启动时提示用户，不致命）。
    """
    if not isinstance(raw, dict):
        return {}, ["config.json 内容不是对象，已全部恢复默认"]
    clean = dict(raw)          # 先整体拷贝：未知键天然保留
    warnings = []
    for k, dv in PREFS_DEFAULTS.items():
        if k not in clean:
            continue           # 缺失 = 界面默认，不替用户补写
        v = clean[k]
        if k in BOOL_KEYS:
            nv = _as_bool(v, dv)
            if nv is not v:
                clean[k] = nv
                # 只有「确实认不出」才提示。1 / 0 转成 True / False 属于等价写法，
                # 提示「1 不是有效的开关，已恢复为 开」只会让人以为配置写错了。
                if _as_bool(v, None) is None:
                    warnings.append("{} 的值 {!r} 不是有效的开关，已恢复为 {}".format(k, v, "开" if nv else "关"))
        elif k in CHOICE_KEYS:
            allowed = CHOICE_KEYS[k]
            if v not in allowed:
                clean[k] = dv
                warnings.append("{} 的值 {!r} 不是合法选项（{}），已恢复为 {!r}".format(k, v, "/".join(allowed), dv))
        elif k == "adb_dirs":
            # adb 候选路径是「JSON 数组字符串」：既要保证外层是字符串，也要
            # 清洗内部结构（坏 JSON / 重复 / 空项 / 超限），避免手改配置把下拉
            # 撑爆或写入重复项。规整后与原文不同才提示，等价写法不打扰用户。
            if not isinstance(v, str):
                clean[k] = dv
                warnings.append(f"{k} 的值 {v!r} 不是文本，已恢复为 {dv!r}")
            else:
                norm = serialize_adb_dirs(v)
                if norm != v:
                    clean[k] = norm
                    warnings.append("adb_dirs 的候选路径已去重 / 规整（去掉无效项与重复项）")
        elif k == "ui_dump_channels":
            # 通道记忆是「JSON 对象字符串」：外层必须字符串，内层值必须是
            # tty|file、serial 非空。坏 JSON / 非法项规整掉，不打扰正常用户。
            if not isinstance(v, str):
                clean[k] = dv
                warnings.append(f"{k} 的值 {v!r} 不是文本，已恢复为 {dv!r}")
            else:
                norm = serialize_ui_dump_channels(v)
                if norm != v:
                    clean[k] = norm
                    warnings.append("ui_dump_channels 的通道记录已规整（去掉无效项）")
        elif k in STR_KEYS:
            if not isinstance(v, str):
                clean[k] = dv
                warnings.append(f"{k} 的值 {v!r} 不是文本，已恢复为 {dv!r}")
        elif k in LEVEL_LIST_KEYS:
            nv = _as_levels(v, dv)
            if nv != v:
                clean[k] = nv
                warnings.append(f"{k} 的级别选择 {v!r} 含无效项，已恢复为 {nv!r}")
        elif k in INT_KEYS:
            lo, hi = INT_RANGES.get(k, (0, 1 << 30))
            nv = _as_int(v, dv, lo, hi)
            # 必须按「类型 + 值」严格比较：Python 里 False == 0、0.0 == 0，
            # 若用 nv != v，配置里把只接受整数的键写成 false / 0.0 会被误判成
            # 「已是合法整数」而跳过纠正，clean 里留下 bool / float。
            if not (type(v) is int and v == nv):
                clean[k] = nv
                # 同上：'1000' 这种带引号的数字是合法输入（只是写法不同），
                # 不该报「'1000' 不是 200~10000 的数字，已恢复为 1000」。
                if _as_int(v, None, lo, hi) is None:
                    warnings.append(f"{k} 的值 {v!r} 不是 {lo:d}~{hi:d} 的数字，已恢复为 {nv!r}")
    return clean, warnings


def prefs_path() -> str:
    """config.json 的落盘路径：恒为「exe 同目录 / 开发态工程根」那一份。

    刻意**不走** resource_path() 的 _MEIPASS 回退：config.json 是全部用户
    数据里唯一允许写入的文件，而 _MEIPASS 是 PyInstaller 每次运行解压出来
    的临时目录（两段式打包下则是启动器的运行时缓存目录）——读写它意味着
    「设置改完、重启即丢」或「换版本清缓存时配置一起没」，且毫无异常可查
    （最坏的一种 bug）。因此它只以「同目录可编辑文件」的形式存在：
    启动时 ensure_prefs_file() 补建，save_prefs() 原子覆盖。它也从不被打进
    exe 内部（build.py 的 BUNDLED_DATA 刻意不含它），见那里的注释。

    目录来源统一走 program_dir()：两段式启动器会把「分发目录」通过
    ADCDC_PROGRAM_DIR 传进来（内层程序跑在缓存目录里）。
    """
    return os.path.join(program_dir(), PREFS_FILE)


def legacy_prefs_path() -> str:
    """旧版 settings.json 的路径（仅用于一次性迁移，迁移后不再读写）。"""
    return resource_path(LEGACY_PREFS_FILE)


def cleanup_legacy_lock_file():
    """删除旧版本遗留在配置目录旁的 `config.json.lock` 哨兵文件（best-effort）。

    早期实现把跨进程文件锁的哨兵文件放在被保护文件同目录（`prefs_path() +
    ".lock"`），于是程序每跑一次就在 exe 旁留下一个 `config.json.lock`。新实现
    已把哨兵迁到系统临时目录（见 core.filelock.lock_path_for），这里在启动时
    顺手清掉历史遗留的那个文件，让程序目录恢复干净。

    只删这一个确切路径、且仅当它是文件：
      · 找不到 / 删不掉（被旧版本进程占用、只读目录等）一律静默跳过，绝不影响
        启动——这本来就是清理垃圾文件，失败没有任何后果；
      · POSIX 上 unlink 一个已被别的进程打开的文件不影响对方继续持锁；Windows
        上被占用的文件删除失败被吞掉，更安全。
    """
    legacy = prefs_path() + ".lock"
    with contextlib.suppress(Exception):
        lp = long_path(legacy)
        if os.path.isfile(lp):
            os.remove(lp)


def ensure_prefs_file() -> str:
    """config.json 缺失时按默认值补建一份（已存在则原样不动），返回其路径。

    解决「程序目录里根本没有配置文件」：build.py 会在 dist/ 放一份默认
    config.json，但用户可能手动删掉它、或从源码直接跑（开发态工程根没有
    该文件）。启动时补建后，load/save 始终有同一个文件可依——设置才能
    「每次启动都加载以往的」。

    写入与 save_prefs 同规格：临时文件 + os.replace 原子替换，绝不在半途
    留下截断的 JSON。**尽力而为**：exe 装在只读目录（Program Files 无管理员
    权限等）时静默失败——此时行为与从前完全一致（首次改动设置时才由
    save_prefs 尝试创建），不因补建失败打断启动。

    注意：只写「同目录 / 工程根」这一份，绝不解包临时目录（_MEIPASS）——
    写进去重启即丢，详见 prefs_path() 的说明。
    """
    # 顺手清掉旧版本遗留的 config.json.lock（新锁已迁到系统临时目录）。
    # 放在最前、best-effort：清理失败也照常补建配置、照常启动。
    cleanup_legacy_lock_file()
    p = prefs_path()
    # 长路径（>260 字符）：本进程自己做 I/O，可以放心用 \\?\ 前缀；
    # 但**返回给调用方的仍是原始路径**（界面要显示它，见 core/longpath 的说明）。
    lp = long_path(p)
    if os.path.exists(lp):
        return p
    import uuid
    # 唯一临时名（与 _atomic_write 同策略）：多实例首次启动同时补建时，固定
    # 的 config.json.tmp 会被两方争抢、一方 os.replace 因 tmp 已被移走而失败。
    tmp = f"{p}.{uuid.uuid4().hex[:8]}.tmp"
    ltmp = long_path(tmp)
    try:
        with open(ltmp, "w", encoding="utf-8") as f:
            f.write(default_prefs_json())
            # 与 _atomic_write 一致：replace 前先 fsync，避免断电留下空 config
            f.flush()
            os.fsync(f.fileno())
        os.replace(ltmp, lp)
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        with contextlib.suppress(Exception):
            if os.path.exists(ltmp):
                os.remove(ltmp)
    return p


def load_prefs() -> dict:
    """读取全部偏好（已过 sanitize 校验）。文件缺失 / 损坏 / 非对象 JSON
    一律回退空 dict（= 全部走界面默认）。

    按 utf-8-sig 读：Windows 记事本「另存为 UTF-8」会写入 BOM，而
    `json.load(encoding="utf-8")` 遇 BOM 直接抛 JSONDecodeError —— 一个 BOM 就能让
    用户所有的偏好悄悄失效（退回默认值）。utf-8-sig 同时兼容无 BOM 的普通 UTF-8。
    """
    prefs, _w = load_prefs_checked()
    return prefs


def _migrate_keys(raw):
    """旧键名迁移（见 _KEY_MIGRATION）：新键缺失时才沿用旧值，并删掉旧键。

    放在 sanitize **之前**：迁移过来的值仍要过类型校验（用户把旧键手写成
    "false" 字符串时，新键会按非法值回退默认，而不是把字符串当真值）。
    """
    raw = dict(raw)
    for old, new in _KEY_MIGRATION.items():
        if old in raw:
            if new not in raw:
                raw[new] = raw[old]
            del raw[old]
    return raw


def _atomic_write(prefs: dict) -> bool:
    """把整份偏好原子写入 config.json（临时文件 + os.replace）。

    `open(path, "w")` 会先把原文件截断：此刻若进程崩溃 / 断电 / 磁盘写满，
    config.json 就变成空文件或半截 JSON，下次启动 save_dir / adb_dir / 各开关
    全部悄悄回到默认值，用户毫无察觉。所有写入路径（save_prefs / 一次性迁移）
    都必须走这里，不允许各处自己 open。

    临时文件用**唯一名**（pid + 随机串）而不是固定的 `config.json.tmp`：
    两个线程同时落盘时（设置保存 / 记住上次无线地址 / 录屏选项回写可能并发），
    固定名会让两个写入流互相截断对方的临时文件，os.replace 之后文件内容可能
    是「半份 A + 半份 B」的坏 JSON。唯一名让每次写入各写各的，谁先 replace
    谁生效，最后完成的那个的完整内容胜出。
    """
    import json
    import uuid
    p = prefs_path()
    tmp = f"{p}.{uuid.uuid4().hex[:8]}.tmp"
    lp, ltmp = long_path(p), long_path(tmp)
    try:
        with open(ltmp, "w", encoding="utf-8") as f:
            json.dump(prefs, f, ensure_ascii=False, indent=2)
            # 数据先落盘、再改名：os.replace 只保证「改名」这一步是原子的，
            # **不保证**内容已经写进磁盘 —— 断电后可能留下一个**内容为空**的
            # config.json，正是这段注释开头要防的「设置全丢」。fsync 把这件事
            # 做实，代价只有几毫秒（仅在用户改设置时发生）。
            f.flush()
            os.fsync(f.fileno())
        os.replace(ltmp, lp)
        return True
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        with contextlib.suppress(Exception):
            if os.path.exists(ltmp):
                os.remove(ltmp)
        return False


def _migrate_rec_defaults(clean, warnings):
    """把「同步录制 logcat」「结束自动压缩 zip」的老 false 一次性翻成默认开启。

    只在标记键缺失时执行（老配置文件 / 首次运行），执行后标记写入文件；
    之后用户手动关掉，标记已在，不会再被翻回来。写盘失败（只读目录）时
    仅本次生效，下次启动会再翻一次——但值本来就是我们想要的默认值，无害。
    """
    if clean.get(REC_DEFAULTS_FLAG) is True:
        return clean, warnings
    flipped = [k for k in REC_DEFAULTS_KEYS if clean.get(k) is False]
    for k in flipped:
        clean[k] = True
    clean[REC_DEFAULTS_FLAG] = True
    _atomic_write(clean)
    if flipped:
        warnings = list(warnings) + [
            "录屏的「同步录制 logcat」「结束自动压缩为 zip」已改为默认开启（如不需要可在录屏卡里关掉）"]
    return clean, warnings


def _read_json_file(path):
    """读一个 JSON 文件并返回 dict；文件缺失 / 损坏 / 非对象一律返回 None。"""
    try:
        with open(long_path(path), encoding="utf-8-sig") as f:
            import json
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        return None


def _migrate_legacy_file():
    """旧版 settings.json → config.json 的一次性迁移。

    只在 config.json **不存在**而 settings.json 存在时触发（绝不覆盖用户
    已有 的新文件）。迁移后旧文件保留不删：它是用户升级前的配置备份，
    删掉就再也回不去了（且拷到别的电脑上时可能还靠它还原）。

    返回迁移后的 dict（迁移失败返回 None）。
    """
    p_new = prefs_path()
    lp_new = long_path(p_new)
    if os.path.exists(lp_new):
        return None            # 已有新文件：什么都不做
    p_old = legacy_prefs_path()
    if not os.path.exists(long_path(p_old)):
        return None
    data = _read_json_file(p_old)
    if not data:
        return None
    clean, _w = sanitize_prefs(_migrate_keys(data))
    try:
        import json
        import uuid
        # 与 _atomic_write / ensure_prefs_file 一致用唯一临时名，避免多实例
        # 同时迁移旧配置时争抢固定 .tmp。
        tmp = f"{p_new}.{uuid.uuid4().hex[:8]}.tmp"
        ltmp = long_path(tmp)
        with open(ltmp, "w", encoding="utf-8") as f:
            json.dump(clean, f, ensure_ascii=False, indent=2)
            # 与 _atomic_write 一致：replace 前先 fsync，避免断电留下空/半截配置
            f.flush()
            os.fsync(f.fileno())
        os.replace(ltmp, lp_new)
    except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
        with contextlib.suppress(Exception):
            if os.path.exists(ltmp):
                os.remove(ltmp)
        return None
    return clean


def load_prefs_checked():
    """同 load_prefs，但额外返回被纠正字段的说明列表（供启动时提示用户）。

    返回 (prefs, warnings)。文件缺失 / 损坏时 warnings 为空（无内容可纠正）。
    旧版 settings.json 存在而 config.json 不存在时，自动迁移并给出提示。
    """
    p = prefs_path()
    lp = long_path(p)
    if not os.path.exists(lp):
        migrated = _migrate_legacy_file()
        if migrated is not None:
            return migrated, ["已从旧版 settings.json 迁移到 config.json（旧文件保留为备份，可自行删除）"]
    data = _read_json_file(p)
    if data is None:
        if not os.path.exists(lp):
            return {}, []
        # 文件在但读不出来（损坏 / 顶层不是对象）
        try:
            with open(lp, encoding="utf-8-sig") as f:
                import json
                json.load(f)
        except FileNotFoundError:
            return {}, []
        except Exception:  # noqa: BLE001  有意捕获一切异常并回落到安全默认值
            return {}, []
        return {}, ["config.json 顶层不是对象，已全部恢复默认"]
    clean, warnings = sanitize_prefs(_migrate_keys(data))
    return _migrate_rec_defaults(clean, warnings)


def default_save_dir() -> str:
    """内置默认保存目录（未配置 / 配置不可用时的兜底）。

    放在 core 而非 controller：controller 与 core/prefs 都可能需要它，
    放在这里避免两处各写一份公式（两份必然漂移）。
    """
    return os.path.expanduser(os.path.join("~", "Pictures", "ADB"))


def resolve_save_dir(prefs=None, default=None, ensure_dir=False):
    """判定本机实际可用的保存目录，返回 (目录, 提示文案)。

    背景：config.json 里的 save_dir 是**绝对路径**，用户把它拷到另一台
    电脑上同步设置时，那个路径在新电脑上通常根本不存在（比如源机是
    C:\\Users\\张三\\Pictures\\ADB，新机用户名不同）。若照原样使用，
    截图/录屏会往一个不存在的路径写，用户以为"同步成功了"实则全丢。

    规则：
      * 未配置（空串）→ 用默认目录，无提示；
      * 配置的目录存在且可写 → 直接用，无提示；
      * 配置的目录**不存在** → 本机改用默认目录，并给出一条提示；
      * 配置的目录存在但不可写 → 同上（提示措辞区分）。

    ensure_dir=True 时（用户在本机界面里新填目录的场合）会先尝试把目录
    建出来再建：用户新填的路径本就不存在，这是正常流程，不该回退。
    跨设备带来的失效路径走 ensure_dir=False —— 那条路径在新机上多半
    建不出来（父目录不存在 / 无权限），与其建一个诡异的同名目录，
    不如改用默认目录并说清楚。

    关键：**不把回退结果写回配置文件**。文件里的原值是源设备上的正确
    路径，用户回拷到源机器时仍然有效；只有在本机界面里改写才会落盘。

    返回的提示文案为 None 表示一切正常。
    """
    if default is None:
        default = default_save_dir()
    if prefs is None:
        prefs = load_prefs()
    raw = prefs.get("save_dir")
    if not isinstance(raw, str) or not raw.strip():
        return default, None
    cfg = raw.strip()
    mkdir_err = ""
    lcfg = long_path(cfg)
    if not os.path.isdir(lcfg) and ensure_dir:
        try:
            os.makedirs(lcfg, exist_ok=True)
        except OSError as e:
            # 用户在本机界面新填的路径建不出来（父级被同名文件占着 / 没权限 /
            # 盘符不存在）。旧实现吞掉异常后只说「不存在」，而用户去查时那
            # 个路径看起来一切正常（父目录明明在）—— 提示里必须带上原因。
            mkdir_err = str(e)
    if os.path.isdir(lcfg):
        if os.access(lcfg, os.W_OK):
            return cfg, None
        return default, (f"配置里的保存目录不可写，已改用默认目录：{default}")
    return default, ("配置里的保存目录在本机不存在，已改用默认目录：{}{}".format(default, f"（{mkdir_err}）" if mkdir_err else ""))


def get_pref(key, default=None):
    """读单个偏好项（已过校验），缺失 / 文件损坏时返回 default。

    给「默认开启」这类开关用：config.json 里没写过该键时算默认，
    只有用户显式关掉（写入 false）后才不生效。
    """
    v = load_prefs().get(key)
    return default if v is None else v


def _config_io_unreadable() -> bool:
    """config.json 存在、但因 IO 原因读不出（被独占 / 权限 / 磁盘错误）。

    必须和「内容损坏」区分开：损坏的 JSON 用户重新保存一次就能修好；
    而 IO 读失败时 ``load_prefs()`` 只会返回 ``{}``，若照常合并 patch 再整块
    写回，等于把用户其余配置全部抹掉（实测 save_dir / wifi_port / keep_input
    一起丢）。这种时候宁可本次保存失败，也不能覆盖。
    """
    try:
        lp = long_path(prefs_path())
        if not os.path.exists(lp):
            return False
        with open(lp, encoding="utf-8-sig") as f:
            f.read()
    except UnicodeDecodeError:
        return False       # 内容坏（编码/JSON）：走原有「重置为默认」路径
    except OSError:
        return True
    return False


def save_prefs_checked(patch: dict):
    """合并写入偏好，返回 (合并后的完整 dict, 是否真的落盘)。

    `_atomic_write` 失败（目录只读 / 文件被占用 / 磁盘满）时只返回 False，
    而 save_prefs 历来把返回值整个吞掉 —— 设置页于是显示「已保存」，重启后
    改动全部回到默认值，用户完全不知道该去查什么。需要向用户交代的调用方
    （设置页 save_settings）改用本函数。

    其余语义与 save_prefs 完全一致：patch 先过 sanitize、读-改-写整体持锁。
    """
    if not isinstance(patch, dict) or not patch:
        return load_prefs(), True
    # patch 同样清洗：非法值纠正后再合并（而不是原样写进文件）
    clean_patch, _w = sanitize_prefs(patch)
    with _SAVE_LOCK:
        # 跨进程独占：本机可同时开多个实例，各自 load 同一份旧配置、合并不同
        # patch、各自 os.replace —— 后写的整块覆盖先写的（丢失更新：刚改的开关
        # 过一会儿自己弹回去）。线程锁只管本进程，这里必须再加文件锁把多个
        # 进程的「读-合并-写」整体串行化。锁路径由 config.json 派生，不同安装
        # 位置互不干扰；拿不到锁（只读目录 / 极端竞争超时）时降级无锁继续，
        # 与引入本机制前行为一致，绝不因配置写入把界面挂死。
        with exclusive_file_lock(lock_path_for(prefs_path())):
            if _config_io_unreadable():
                # 读不出就不能写：此刻 load_prefs() 返回 {}，合并后会整块覆盖。
                return load_prefs(), False
            prefs = load_prefs()
            prefs.update(clean_patch)
            return prefs, bool(_atomic_write(prefs))


def save_prefs(patch: dict) -> dict:
    """合并写入偏好，返回合并后的完整 dict（patch 先过 sanitize，
    前端误传 / 手改都不会把文件写坏）；失败时返回现有内容（尽力而为）。

    写入走 _atomic_write（临时文件 + os.replace），见那里的截断风险说明。
    读取同时兼容带 BOM 的文件（记事本另存为 UTF-8 会写 BOM）。

    **读-改-写必须整体持锁**：界面保存设置（save_settings）、记住上次无线地址
    （_wifi_remember）、录屏选项回写可能来自不同线程。没有这把锁时，两处几乎
    同时进来会各自读到同一份旧内容、各自合并、后写的把先写的**整块覆盖掉**
    —— 表现就是「刚改的开关过一会儿自己弹回去了」，且极难复现。

    只关心合并结果、不关心落盘成功与否的调用方继续用本函数；
    要区分「写了」与「写失败」的，用 save_prefs_checked。
    """
    return save_prefs_checked(patch)[0]


def apply_adb_dir(adb_dir, env=None) -> bool:
    """把 adb 所在目录前插到进程 PATH；返回是否已让 PATH 里出现该 adb。

    adb_dir 支持两种写法：目录（...\\platform-tools）或 adb.exe 全路径
    （README 承诺的「程序里填 adb.exe 绝对路径」）。目录无效/为空返回 False，
    并且会摘除上一次前插的目录（配置从有到无时恢复原 PATH）。
    """
    global _applied_adb_dir
    if env is None:
        env = os.environ
    # 先处理换配置/清空：把旧的前插目录摘掉
    if _applied_adb_dir is not None:
        cur = env.get("PATH", "")
        marker = _applied_adb_dir + os.pathsep
        if cur.startswith(marker):
            env["PATH"] = cur[len(marker):]
        _applied_adb_dir = None

    if not adb_dir or not str(adb_dir).strip():
        return False
    d = str(adb_dir).strip().strip('"')
    if not d:
        return False
    # 兼容直接填 adb.exe / adb 的完整路径
    if path_isfile(d) and os.path.basename(d).lower() in ("adb.exe", "adb"):
        d = os.path.dirname(d)
    if not path_isdir(d):
        return False
    cur = env.get("PATH", "")
    marker = d + os.pathsep
    if not cur.startswith(marker):
        env["PATH"] = marker + cur
    _applied_adb_dir = d
    return True
