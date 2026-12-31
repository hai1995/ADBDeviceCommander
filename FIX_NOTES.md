# 修复说明

- **全局审查第二轮：状态广播、收尾中断、句柄与输入校验（最新一轮，第 119 轮）**：
  对回环上传服务、RPC 全量参数契约、worker 收尾路径、文件句柄与畸形输入做交叉复审，
  定位并修复 4 项真实缺陷：
  ① **名单推送失败缺少立即广播**——`backend/controllers/monkey.py` 的 `_monkey_worker`
     在名单 `adb push` 失败时只写 `run["error"]`/`done` 就 `return`，未调
     `_push_monkey_state()`，致使用户只能等前端 0.8s 轮询才看到失败原因（切走页面时更久）；
     补广播后前端按 `started|serial` 去重立即给出红色提示。
  ② **停止 / 关窗后仍继续跑崩溃现场采集**——`finally` 中 `collect_device_status`
     串行执行 7 条 adb shell（单项 8~12s，合计最长约 66s），`_monkey_cleanup` 杀掉
     monkey/logcat 进程却无法打断它，导致关窗挂起与 adb 子进程残留；给
     `core.monkey_status.collect_device_status` 增加 `should_stop` 回调，worker 传入
     `shutting_down or run.stopped`，每项前检查、一旦停止立即中止。
  ③ **运行日志句柄泄漏**——`core.runtime_log._DailyFileHandler._open_from` 在
     `stream.tell()` 抛 OSError 时直接 `return False`，未关闭刚打开的流；补 close。
  ④ **非字符串包名被误判为合法**——`core.monkey` 与 `core.monkey_list` 原先用
     `str(p).strip()` 再校验，`None`/`True`/`123` 变成 `"None"`/`"True"`/`"123"`
     恰巧通过包名正则并下发给设备；两处均增加 `isinstance(pkg, str)` 前置校验。
  新增 4 项后端回归（`test_monkey_company_integration.py` 3 项、
  `test_core_runtime_log.py` 1 项）。前后端 RPC 参数个数全量比对 0 不一致；
  上传二进制/Base64 回退、录屏 early logcat 撤销、传输取消标记清理经复审均完好。

- **全局审查：Monkey 黑/白名单全链路缺陷闭环（第 118 轮）**：
  对全仓库做静态风险扫描、前后端 RPC 契约比对与核心控制器复审，定位并修复 4 项真实缺陷：
  ① **P0 前后端契约错位（名单模式实际无法启动）**——`frontend/js/app.js` 的 `startMonkey`
     把勾选包同时作为第 2 参 `packages`（-p 指定应用）与第 19 参 `list_packages` 下发，
     而 `core.monkey.normalize` 对二者做互斥校验，导致白名单 / 黑名单模式永远返回
     「黑/白名单模式不能与『指定应用』模式混用」；改为名单模式下 `packages` 传空数组；
  ② **P1 多设备并发竞态**——`backend/controllers/monkey.py` 的所有设备共用一份 %TEMP%
     名单中转文件，先结束的 worker 在 `finally` 删除它后，尚未执行 `adb push` 的设备
     静默不启动；改为按会话 token 每台设备独占一份本机名单文件，各自 push、各自清理，
     启动异常时只回滚本次未认领的文件；
  ③ **P2 预览命令与实际下发不一致**——`monkey_start` 返回值 `script` 是通用脚本，
     不含 `--pkg-*-file` 与本机会话路径，前端预览误导排障；改为返回首台已启动设备的
     实际 `dev_script`；
  ④ **P2 后端失败原因前端不展示**——名单 push 失败 / 线程异常写入 `run["error"]`，
     但 `onMonkeyState` 从未读取该字段，用户只见事件数 0、输出空；新增按
     `started|serial` 去重的错误状态提示，避免 0.8s 状态广播刷屏。
  新增 1 项后端多设备并发契约回归与 3 项前端断言（packages 留空、错误提示与去重）。
  详见第 118 轮正文。

- **Monkey「高级参数」设置框重排为工整网格（第 117 轮，用户反馈）**：
  用户反馈「高级参数（事件占比 / 忽略选项）」里的设置框样式凌乱。根因：`.monkey-pct-grid`
  是 `repeat(3, 1fr)` 网格，而 12 组「标签 + 输入框」作为 24 个独立子元素平铺，标签与输入框
  被拆散到相邻格子、逐行错位且末尾换行不齐。修复：`frontend/index.html` 将每项包成
  `<div class="monkey-pct-item">`（`label[for]` 显式关联 input），`frontend/css/app.css`
  改为 4 列等宽 `minmax(0, 1fr)` 网格 + 每格内部 flex 纵向排布（标签在上、输入框在下），
  12 项恰好 4 × 3 行；窄屏按 1200px / 760px 断点降为 3 / 2 列，仍整除无残行。
  参数 id、值、后端透传与持久化均未改动。`tests/frontend/monkey.test.cjs` 新增 4 项结构断言
  （12 个独立格子、无游离子元素、for/id 一一对应、4 列纵向排布）。详见第 117 轮正文。

- **单设备快捷操作补齐 `Root` / `Remount`（第 116 轮，用户反馈）**：
  在「设备概览 → 快捷操作」的 8 个按钮后追加 `Root` 与 `Remount` 两项（共 10 项，2 列 × 5 行）：
  分别下发 `adb root` 与 `adb remount`，复用 `run_custom` 的自动 `-s <serial>` 注入与后端
  `rootguard` 保护（已 root / 录屏中自动跳过 `adb root`，避免无谓重启 adbd 打断在途操作），
  无需二次确认；新增盾牌钥匙孔 `root` 与叠层 `remount` 图标、悬停提示（含 adbd 短暂离线、
  remount 需先 root 等前提），并沿用在线 / 勾选禁用规则，多设备场景不会误下发。
  新增 10 项前端回归。详见第 116 轮正文。

- **录制面板精简：收窄选项移至末尾、主副标题式警示、细节收进手风琴（第 115 轮，用户反馈）**：
  用户反馈「界面太多文字与太多黄色的警告色，看着不够舒服」。本轮只改前端呈现、不改任何录制口径与开关默认值：① `frontend/index.html` 把「录制中收窄 logcat」开关移到 `.rec-opts` 末尾并精简标签为一行，风险改由 tooltip + 单个琥珀 ⚠ 标记承担；顶部 `.tool-desc` 压成一句话；② `#rec-narrow-warn` 与 `.rec-limit` 改为「主标题 + 副标题」紧凑两段式，警告色只落在主标题与左侧 3px 细边，副标题用常规色凝练表述，取消整块黄/琥珀底色；③ 新增默认关闭的 `<details class="rec-help">` 手风琴，logcat 全量/收窄口径、麦克风排障、Media Foundation 同源合成与续流上限（20 次 / 约 57 分钟）、overlay 与取消录制等长文全部收进其中，需要深究时展开；④ `frontend/css/app.css` 去除 `.rec-narrow-opt` 整块琥珀边框、收紧提示内边距、补手风琴样式与减少动效适配。新增/更新 `tool_cards_layout`、`rec_limit_hint`、`rec_cancel` 三项前端回归。详见第 115 轮正文。

- **借鉴公司内部 MonkeyTest 融入三项压测能力（第 114 轮，用户提供源码）**：
  用户提供 `MonkeyTest_src.zip` 要求审查后借鉴融入，并明确取消登录 / 授权。
  源码审查：`license.py`（在线授权校验 + 硬编码密钥）、`view/MonkeyLogin.py`
  （硬编码 mosi/mosi 登录）、`splash.py` 与整个 wxPython 界面、公司包名排序
  与 `MOSI_Monkey_Log` 备份盘逻辑全部剔除，未引入 wxPython / requests / psutil
  依赖。本程序既有 Monkey 模块在参数白名单、崩溃栈即时落盘、文本/HTML 报告上
  更完善，故只借鉴三项尚缺的实战能力并按现有架构落地：
  ① **全系统黑 / 白名单压测**（`core/monkey_list.py` + `core/monkey.build` +
     `backend/controllers/monkey.py`）：勾选包名写 `%TEMP%` 中转文件，按每会话
     独占路径 `/data/local/tmp/adc_monkey_<mode>_<token>.txt` push 到设备，命令
     加 `--pkg-whitelist-file` / `--pkg-blacklist-file`；与 `-p` 模式互斥，push
     失败直接报错（绝不静默退化为全系统压测），结束清理设备端与本地文件；
     名单内容只含严格白名单包名，设备路径不含用户数据。
  ② **同步 Logcat 系统级异常告警与自恢复**（`core/monkey_logcat.py` +
     `_monkey_logcat_reader`）：由原来的 `Popen(stdout=fd)` 直写改为逐行读线程
     分段落盘（20 万行 / 8MB），实时识别 watchdog reset / native crash /
     system_server 重启 / vold kill / Java 异常重启 / SELinux 异常六类关键行，
     限频推状态栏并写入报告；`unexpected eof` 断流时 `logcat -c` 重连（上限 3 次，
     受会话 token 与 stop_evt 约束）。
  ③ **崩溃 / ANR 后设备现场采集**（`core/monkey_status.py`）：自动抓取
     buddyinfo / interrupts / sched_debug / meminfo / ps -ef（bad pid 回退 ps）/
     service list / dropbox，每项独立超时（8~12s）、单文件 512KiB 截断、单项失败
     不影响其它项；刻意不采几十 MB 的 bugreport，避免长时占住 USB。
  前端增加「白名单 / 黑名单」模式单选、「异常时采集现场」开关（默认开）、
  现场目录展示与设置持久化；新增 8 项后端 + 14 项前端回归。另按长路径守卫修正
  名单 push 不得向 adb 传 `long_path(...)`。详见第 114 轮正文。

- **拖拽上传提速：本机回环二进制通道替代 base64 + JSON 桥（第 113 轮，用户反馈）**：
  用户反馈「当下的版本 文件拖动上传 还是会比较慢」。第 107 轮的 1MB 分片与串行闸门解决了
  批量拖入卡死，但浏览器拖放只给 File 对象，字节仍须转成 base64 经 pywebview JSON 桥进
  Python —— 实测 140MB 文件仅过桥就 54.5s（约 3.5MB/s，且膨胀 1/3），把分片切小只是把
  这段耗时切碎、总字节数一点没少；加上每个 adb 百分比事件都全量重建上传队列 DOM。
  本轮照搬已验证的投屏帧服务模式新增 `backend/upload_http.py`：只绑 `127.0.0.1` 随机端口、
  随机 token + constant-time 校验、仅接受回环来源与 `/upload` 路径、单请求上限 8MB，
  前端通过 `api.file_upload_endpoint()` 取得地址后以 `fetch(Blob)` 直送 2MB 原始二进制分片，
  不再有 FileReader / base64 / JSON 序列化，也不占 WebView2 的 JS/桥线程。后端抽出
  `_accept_upload_part`，与 `file_upload_chunk` 共用同一套 `%TEMP%` 中转文件、adb push、
  进度事件、取消与目录刷新逻辑；fetch 被策略拦下时整任务从第 0 片回退 1MB base64 通道，
  两条通道的分片边界绝不混拼；进度百分比合并到下一轮渲染，状态切换仍即时同步；窗口关闭
  时收掉 HTTP 服务。新增 3 项后端 + 14 项前端回归，串行闸门保持 1（不回退第 107 轮卡死修复）。
  详见第 113 轮正文。

- **单设备快捷操作新增「投屏」「重启设备」（第 112 轮，用户反馈）**：
  在设备概览下方的「快捷操作」补齐两项：投屏切到工具→投屏页并直接拉起 scrcpy
  （复用 `toolScrcpy.click()`，未装 scrcpy 时页面仍提供备用投屏）；重启设备属高危
  操作，经应用内 `askConfirm` 二次确认（danger 配色、写明设备型号/序列号、
  离线与录屏续录提示）后才下发 `adb reboot`，防止误触。新增 `power` 图标与
  9 项前端回归。详见第 112 轮正文。

- **录制日志缺失：收窄开关默认关闭 + 醒目风险说明 + 开头日志覆盖（第 111 轮，用户反馈）**：
  开发反馈「录制出来的日志缺失」。核实第 71 轮引入的「录制中收窄 logcat」默认开启，
  以设备端 `-b main -b system -b crash` + `*:I` 在设备侧就丢弃 V/D 级别与
  events/radio/kernel 缓冲（事后无法补回）；且 logcat 在 native 首帧之后才拉起，
  录制开头 8~23s 同样没有日志。本轮把 `rec_logcat_narrow` 与后端默认口径都改为
  **全量**（`-b all` + 全级别），开关标签与常驻琥珀色警示块 `#rec-narrow-warn`
  明确告知会丢什么、何时才该开；logcat 提前至 `start_all` 前跟流（`-T 1` 不回放历史），
  启动失败或抛异常时撤销抓取并清掉孤立 txt；全量/收窄都在文件首行写明口径，
  配合 v41 音频时钟直驱与收尾等待落盘，保证「音画同步 / logcat 完整 / 产物完整」。
  详见第 111 轮正文。

- **`adb shell auth` 明明 success 仍误报失败（第 99 轮，用户反馈）**：
  第 77 轮只按「最后一条非空输出行 + 未清洗原文」匹配成功，真实现场里输出行可能
  夹带 ANSI 转义 / BOM / 零宽字符，或 success 后面还跟着不可见的控制残留 /
  PowerShell 附注行，导致 `^success` 锚点失配再次误报「命令失败（退出码 126）」。
  本轮改为：先剥掉 ANSI 转义序列与不可见控制字符，再从最后一行往前扫描，跳过
  空洞/无关附注行，遇到明确失败立即判失败、遇到明确成功判成功（success 后若又
  明确报错仍判失败）。新增 2 项回归（ANSI/BOM/控制尾行场景成功、成功后报错仍失败）。
  详见第 99 轮正文。

- **删除红线再收紧：清理只允许作用于系统临时目录，绝不碰用户程序目录（最新一轮，第 98 轮，用户反馈）**：
  按用户要求明确并落地：启动器对**用户放置程序的目录**只读，不写入运行环境、不清理
  任何内容（用户可能在程序目录里放其它程序文件、旧版本备份）。`native/launcher` 与
  `launcher.py` 统一改为只从系统临时目录 `%TEMP%\ADBDeviceCommander\run\` 下创建/清理
  本次 `<version>-<8位hex>` 临时目录；新增路径重叠检查：临时根命中程序目录（或反之）
  直接拒绝启动；Python 启动器同步移除 `程序目录/runtime` 回退与缓存逻辑；两端都补充
  「程序目录中的用户文件 / 旧版本保留」「拒绝把临时根放到程序目录内」回归测试，并更新
  README 硬性规范。详见第 98 轮正文。

- **单文件版放弃跨启动缓存：改为每次运行解压到独立临时目录（最新一轮，第 97 轮，用户决策）**：
  第 95/96 轮多次修复后 onefile 现场仍出现大日志 `staging 改名失败（err=5）→ 直接解压 →
  内层程序退出 code=0`；按用户决定，彻底移除 `native/launcher` 的缓存 / marker / staging /
  改名 / 三级回退 / cleanup_old，每次启动在 `%TEMP%\ADBDeviceCommander\run\<版本>-<8hex>\`
  重新解压、拉起内层并透传参数与退出码，退出后删除本次临时目录。保留第 95 轮删除白名单护栏
  （现在只允许删除 `/run/` 下 `<version>-<8hex>` 的直接子目录）；CI 继续同时产出 onedir
  目录版供不想承担解压开销的用户使用。详见第 97 轮正文。

- **单文件版内层程序秒退 code=0：GUI 线程静默异常修复 + 可诊断化（最新一轮，第 96 轮，用户反馈）**：
  启动器已正常解压并拉起，但内层程序同一秒退出 code=0。根因是 pywebview 的
  `start(func=_theme_window)` 在 WinForms 表单尚未构造完就并发访问
  `window.native.Handle`，可能把窗口句柄创建到错误线程，导致 GUI 线程异常退出；
  .NET 线程里的 Python 异常既不走 `threading.excepthook`，窗口态 `sys.stderr`
  又是 None，于是完全静默地以 0 退出。修复：主题上色改挂 `events.shown` 且不再
  访问 WinForms 控件句柄（纯 Win32 按 pid/标题找窗）；`webview.start()` 不再传
  `func`；windowed 态把 stderr 落盘 `logs/gui_stderr.log`；若 `start()` 在 shown
  之前返回则转为明确报错（弹中文指引 + 退出码 3），杜绝「秒退 code=0 无日志」。
  详见第 96 轮正文。

- **单文件版误删 config.json / commands.json 事故根因修复（第 95 轮，用户反馈）**：
  Windows 原生启动器 `cleanup_old` 未跳过 `FindFirstFileA` 枚举出的 `.`/`..`，
  导致 `remove_tree("...\\runtime\\..")` 清空分发目录（config.json、commands.json、
  launcher.log、运行时缓存全没了，随后拉起报 err=3）。修复：Windows/POSIX 两分支与
  `remove_tree` 顶层统一加「跳过 . / .. + 只删缓存命名白名单目录」双重护栏；Python 启动器
  同步白名单；更正第 93 轮「EDR 拦截 AppData 执行」的误判。详见第 95 轮正文。

- **CI 同时产出两种形态包：原生启动器单文件版 + onedir 目录版（第 94 轮，用户想法）**：
  按用户选择，每次发版固定产出两种形态供自行挑选——主包仍是原生启动器单文件版
  （`..._win64.zip`，自动更新指向它），新增目录版（`..._win64_onedir.zip`，PyInstaller
  onedir 整目录打包，解压后直接运行、无运行期解压，适合 EDR 敏感或追求最快启动的机器）；
  移除旧 onefile 回退包。目录版名带 `_onedir` 后缀，不命中 `ASSET_SUFFIX`，不会被自动更新
  误选。详见第 94 轮正文。

- **启动失败根因闭环：载荷条目全部 ASCII 化（第 92 轮，用户反馈）**：
  第 91 轮三级自救版把真正根因暴露了出来——`launcher.log` 显示三处缓存位置全挂在
  **同一个条目**上：中文文件名以 UTF-8 传给 ANSI 代码页的文件 API，Win32 错误 1113
  （ERROR_NO_UNICODE_TRANSLATION）。**不是 EDR 拦截**。修复：载荷内层主程序改写为
  ASCII 名、随包的「使用说明.txt」源文件重命名为 `USER_MANUAL.txt`（运行时读取同步），
  并把「载荷含任何非 ASCII 条目」升级为构建期硬失败；对发布包实物解析验证通过，详见正文。

- **启动器三级自救：缓存目录不可用时绝不抛错给用户（第 91 轮，用户反馈）**：
  用户在带联软 EDR 的机器上运行原生启动器主包，弹窗「启动失败：运行环境解压失败，缓存
  目录不可用」。`launcher.log` 显示 `%LOCALAPPDATA%` 与 `%TEMP%` 两级缓存全被拦，且失败
  无任何原因记录。本轮改为三级自救链（缓存目录 → 临时目录 → 程序所在目录）+ 每步失败落
  错误码日志 + 改名被拦时降级为直接解压，详见正文。

- **二次启动提速：CI 主包改用原生启动器 + onefile 回退包（第 90 轮，用户反馈）**：
  用户实测二次启动约 10 秒并上传 `runtime-2026-12-21.log`。按日志把耗时链路逐段对上代码：
  `process_age` 1.75~1.93s（onefile 每次整包解压）/ WebView2 引擎冷启 1.56s /
  前端加载+桥接注入 3.2s / boot+设备首刷+会话预热 2.4s。唯一能显著且安全撬动的是 onefile
  解压——第 89 轮做好的原生启动器（缓存命中只读两个小文件、省约 1.6s）此前**没进发布包**，
  CI 仍用 `--onefile`。本轮把 `build.yml` / `release.yml` 主包构建改为
  `--mode native-launcher`（产物仍是单个 exe、双击即用，形态不变），同一发版额外打一个
  onefile 回退包（`--dist-suffix _fallback`，文件名 `..._win64_fallback.zip`）：第 63 轮联软
  EDR「双击无反应」现场未复验，主包在某台机器打不开时可立刻换回退包。回退包名不命中
  `ASSET_SUFFIX`（`_win64.zip`），`pick_asset` 仍只选主包，`latest.json` 也只列主包，自动更新
  不受影响。`build.py` 的 `win_package_name` / `make_win_package` 加 `suffix` 参数、argparse 加
  `--dist-suffix`；README 同步发布形态。新增 2 项测试（回退包不被更新器误选 + CI 双包闸门
  适配）。**评估后未改投屏探测**：scrcpy_probe / mirror_probe 均为 booted 之后的异步调用，
  不挡界面出现，合并需改前端假后端契约与多个测试，收益（约 0.4s API 线程）不抵回归风险。
  详见第 90 轮正文。

- **启动加载优化推进：两段式启动器换成 C 原生程序（第 89 轮，用户想法）**：
  承接第 61 轮「启动器 + 尾部载荷 + 缓存复用」（即「拉取已解压的资源」）、第 63 轮因
  PyInstaller 外壳自身约 8MB（体积 +8MB）+ 现场疑似 EDR 拦截而回退为可选实验的遗留。
  本轮把启动器换成 `native/launcher/launcher.c`（C99 + 静态内嵌 public-domain miniz v114
  解压，零 DLL 依赖）：读 footer → 比对 `.payload.json` 缓存 → 命中直接拉起内层程序 →
  未命中才把尾部载荷解压到 staging 再原子改名；完整保留防 zip slip / 缓存自愈 / 临时目录
  回退 / 退出码透传 / ADCDC_PROGRAM_DIR 注入 / launcher.log。产物从约 8MB 降到几十 KB
  （实测 gcc 110KB），分发体积基本回到载荷大小，原生 exe 不再释放 `_MEI` 临时目录，
  降低 EDR 误判风险。`build.py` 新增 `--mode native-launcher`（`--launcher` 现指向它，
  旧 PyInstaller 外壳改 `--py-launcher`）；CMake 用 /MT + /utf-8 + windowed；CI 两份
  workflow 加 MSVC 编译步骤。默认分发仍保持单文件 onefile（现场 EDR 未复验，不贸然切换）。
  新增 `tests/test_native_launcher.py`（gcc 端到端：首次解压 / 缓存命中抹载荷仍能启动 /
  版本切换 / 参数与退出码透传 / 防 zip slip / 缓存设置），详见第 89 轮正文。

- **手动刷新设备卡指标被同名 worker 去重吞掉（第 88 轮，主动审查）**：
  第 85 轮新增的「概览刷新联动小卡」走 `refresh_device_metrics()` → `_kick_dev_metrics(force=True)`，
  与自动采样共用命名 worker `dev_metrics`。当自动 worker 仍在运行时（10s 周期 / adb 卡顿时），
  `Workers.spawn("dev_metrics", ...)` 按设计去重，本次手动请求只落进 pending、不会被新 worker 执行；
  而 `_kick_dev_metrics` 又把该设备的 `next_at` 无条件写成 `now + 60s` 冷却占位，导致下一轮 5s 轮询
  被冷却挡住，手动刷新的指标最长 60s 不更新（用户感知为「点了刷新没反应」）。根因是「spawn 被去重」
  与「写冷却占位」两个动作没有联动。修复：`_kick_dev_metrics` 在写占位前探测 `workers.is_running("dev_metrics")`，
  若 worker 忙则保持 `next_at=0`，让下一轮轮询能重新 kick 补采 pending 中的目标（缺失 `is_running`
  的测试替身按不忙处理，保持原语义）。新增 2 项回归用例，用带 `is_running` 的替身复现真实去重路径
  （修复前两条均失败）。
  详见第 88 轮。

- **设备卡 CPU / 内存 / 温度一直为空：采样误用不存在的 `self.subprocess`（第 87 轮，用户反馈）**：
  第 85 轮恢复周期采样后，用户反馈左侧设备小卡的 CPU / 内存仍显示 `--`（概览区正常）。
  根因：`DeviceMetricsMixin._read_dev_snapshot()` 使用了 `self.subprocess.run(...)`，
  但 `WebApi` 实例上从未注入 `subprocess` 属性（其它控制器都是 `from backend.controller
  import subprocess` 后调用模块级 `subprocess.run`）；每次采样都抛 `AttributeError`，
  又被外层 `except Exception` 当作「超时 / 掉线」静默吞掉并返回 `None`，导致
  `device_metrics` 事件永远不会发出。单元测试此前通过是因为假件手写了
  `api.subprocess = ...`，掩盖了真实运行缺失属性的问题。修复：`devmetrics.py` 改为
  导入并调用模块级 `subprocess.run`；测试改用模块级替身并新增回归用例（断言假件无
  `subprocess` 实例属性时 `_read_dev_snapshot` 仍能返回快照），防止再次退化。

- **顶部精简：移除「已就绪」胶囊 + 日志跑马灯改固定单行最近日志（第 86 轮，用户反馈）**：
  ①文件区 / Logcat 区的保存目录模块已在 85 轮移除；本轮继续为顶部腾空间：删除顶栏
  右上角独立的连接状态胶囊 `#pill`（「连接中… / 已就绪」），以及 `setPill` 函数与全部
  调用点，启动失败/超时/延迟等反馈统一走已有的 `pushStatus`（进 #status 与顶栏日志条），
  `.pill` 样式同步删除。②顶栏日志条（`#status-ticker`）取消跑马灯：删除第二份复制
  轨道 `#ticker-seq-b` 与 `ticker-track`、`rolling` 状态、`ticker-scroll` 动画与
  `TICKER_LINES` 多条拼接逻辑，改为固定单行显示最近一条日志（含 `[HH:MM:SS]` 时间戳，
  DOM 文本与 #status 最后一行一致），超长由 CSS `text-overflow: ellipsis` 裁切；
  语义色 LED / 计数 / 点击弹出完整历史弹窗保持不变。③宽度从 `clamp(180px, 30vw,
  420px)` 收窄为 `clamp(120px, 18vw, 260px)`（窄窗 `clamp(96px, 16vw, 180px)`），
  叠加移除胶囊后左侧 tab 区可用宽度明显增加。同步更新依赖旧胶囊判断启动完成的前端
  用例（改用 `window.__adbdcBootStage === "booted"`）及日志条测试。

- **设备卡指标恢复低频定时刷新 + 概览刷新同步小卡 + 精简文件 / Logcat 保存目录（第 85 轮，用户反馈）**：
  ①第 82 轮为治掉线把设备卡 CPU / 内存 / 温度改成「稳定 20s 后只采一次」，导致运行中
  数值一直停在首次采样且概览刷新也不会带动小卡更新。现在调度改为：稳定 20s 首次采样，
  成功后每 10s 周期刷新（仍走命名 worker 与 `adb_io_lock`，频率只有旧版 5s 的一半），
  失败按 60s 冷却退避后自动重试；重连重新等稳定窗口。新增
  `refresh_device_metrics(serial)` 强制单台立即采样（离线直接拒绝），前端点侧栏概览
  「刷新」时先等 `device_overview` 的重 shell 结束释放 IO 锁，再触发指标刷新，经
  `device_metrics` 事件同步更新上方设备小卡的 CPU / 内存 / 温度。②文件页与 Logcat 页
  里的「保存目录」输入模块冗余（与工具页 / 设置-配置共享同一值），移除这两处 UI 与
  `lc-dir`/`file-dir` 绑定，仅保留「工具」和「设置 → 配置」两个入口并实时镜像；Logcat
  的缓冲区选择仍保留在共享行。同步更新 `save_dir_pick` / `settings_persist` /
  `savedir_pick` / `file_batch_select` 等前端用例。

- **Monkey 设置项持久化 + 应用列表首次进入自动加载（第 84 轮，用户反馈）**：
  ①Monkey 页参数此前完全是会话内状态，重启程序即回到默认。现在 config.json 新增
  `monkey_settings`（JSON 对象字符串，`core/prefs.py` 走 STR_KEYS 校验，非字符串回退
  空串并告警），记录模式（指定应用 / 全系统）、已选应用包名、含系统应用、事件数 /
  时长 / 间隔 / 种子 / 日志等级、同步 Logcat、12 项高级事件占比与忽略崩溃 / ANR /
  安全异常 / 监控 native 崩溃。单选 / 复选框 / 下拉 / 数字框 change 与包勾选 / 移除 /
  全选即时落盘，文本 / 数字输入 300ms 防抖，点「启动测试」前强制落盘一次；启动
  `applyBootSettings` 在 `switchToolTab` 之前调用 `restoreMonkeySettings` 回填（避免
  上次停在 Monkey 且保存「全系统」时误按指定应用触发自动读取），手改坏的 JSON / 旧格式
  静默回退界面默认，回填本身不再写盘。②应用列表此前进入页面只显示「点『读取应用列表』
  开始」，必须手动点一次。现在首次进入 Monkey 页且为指定应用模式、已有受控设备时
  自动调用 `appmgr_list` 读取一次；无设备 / 全系统模式不消耗机会，设备到达或切回指定
  应用模式时补触发；每次会话只自动一次，切走再切回不重复；手动按钮仍强制刷新；请求
  在途时再次触发（如切换含系统应用）合并为本轮结束后补刷，不并发打设备。新增 1 个后端
  用例与 Q/R 两组 24 条前端断言，详见 `AUDIT_CHECKLIST.md`。

- **启动优化第三轮：boot 不再等 PowerShell 冷启 + 前端启动链减负（第 83 轮，继续未完成的启动优化）**：
  第 68 轮遗留确认「页面 0.92s 就 load 完，但 boot() 到第 7 秒才发出」，且 boot 内
  `boot.session_ok` 又占 2.1s（PowerShell 冷启）。本轮：①`boot()` 先推 booted /
  初始设备快照、先启动设备首刷与自动轮询，PowerShell 会话改由后台 worker 预热
  （`_ensure_default_session` 单飞锁 + 完成事件）；启动后立刻点命令时执行 worker 等
  会话就绪再跑，不误报「会话尚未初始化」、也不重复拉起会话；②前端
  `default_save_dir()` 改并发获取，不再串行挡在 `boot()` 前面（桥接卡死时原来最多
  白等 5s），booted 载荷直接用 `save_dir_effective` 回填保存目录；③`waitForApi` /
  `waitForApiMethod` 立即检查一次、轮询缩到 50ms（桥接就绪后不再空等整轮）；④补齐
  启动分段计时 `window.__adbdcTiming`（inline/eval/start/api/bootCall/bootRequest/
  bootResponse/booted），随 `frontend.report` 与 `boot.bridge_probe` 落盘，下一份
  现场日志可区分 WebView2 导航慢、桥接注入慢还是前端启动链等待。新增 2 个后端用例、`boot_fast_start` 21 条前端断言，
  并强化 `boot_stuck_connection` 的启动不被阻塞断言；详见 `AUDIT_CHECKLIST.md`。

- **运行中设备反复掉线根因修复（第 82 轮，用户反馈）**：
  现场日志 11:44 启动后 12:07 掉线；13:42:52 重连、仅 4 秒后 13:42:56 再次消失；
  关闭程序后外部只跑 `adb devices` 可长期在线。排查确认程序空闲态与「只跑
  adb devices」的唯一差别是 **每 5 秒对所有在线设备发一次 `adb shell` 采样设备卡
  指标**（`_dev_metrics`，且绕过 `adb_io_lock`）；同时单设备侧栏概览在设备事件
  到达后立即自动发重型 `device_info` shell（getprop + wm + dumpsys battery + df），
  与指标 shell 并发压刚恢复的 USB transport；元素审查 dump 也未与 5s 轮询互斥；
  重连后因型号缓存随移除丢失会补一次 `adb devices -l` 再碰设备。修复：
  ①指标改为设备稳定 20 秒后仅自动采样一次（失败冷却 60 秒，掉线清计划、重连重新
  计时），采样前必须拿 `adb_io_lock`，拿不到跳过不阻塞轮询；②`device_info` 与
  UI dump 统一持 `adb_io_lock`，避免 `shell + devices` 并发（截图保留原并发批量
  语义，不持整段锁）；③型号缓存 `_model_cache` 跨移除保留，重连恢复型号不再触发
  `-l`；④侧栏概览稳定 10 秒后只自动读一次（等待期显示「即将读取…」），已有数据
  不按 TTL 重读、重连不重读，仅手动刷新才重读。空闲态恢复为纯 `adb devices` 轮询。
  新增 7 个后端回归用例与 7 条概览前端断言，详见 `AUDIT_CHECKLIST.md`。

- **单设备隐藏冗余设备选择与标签（第 81 轮，用户反馈）**：
  单设备在线时，元素审查的设备下拉行、文件页 / Logcat 实时监控 / 性能监控的
  「设备: xxx」标签属于冗余信息，统一通过 `syncSingleDeviceChrome()` 加 `hidden` 隐藏；
  0 台设备仍保留「未选设备」提示，多台或 1 台在线 + 离线设备时恢复显示。隐藏后的
  元素审查下拉仍会自动选中唯一在线设备，不影响采集逻辑。新增
  `tests/frontend/single_device_chrome.test.cjs`（16 断言），并回归相关 6 个前端测试文件。

- **元素审查自动刷新间隔调整（第 80 轮，用户反馈）**：
  取消自动刷新时间下拉（原 2/3/5/10 秒，默认 3 秒），固定每 10 秒自动刷新；计时改为
  「上一轮采集完成后再开始计时」的串行 `setTimeout` 调度，避免车机采集较慢时请求重叠
  或界面长期停在「正在采集…」；界面增加「每 10 秒」提示徽标。取消勾选会立即清除定时器。
  新增慢采集不重叠 / 取消勾选停止 / 固定间隔提示断言；`ui_inspector.test.cjs` 129 断言、
  `checkbox_switch_style.test.cjs` 74 断言通过。

- **USB 已连设备开启无线连接失败（第 79 轮，用户反馈）**：
  ①`adb connect` 后设备常先以瞬态 `offline` 出现（adbd 刚切 TCP / 从 USB 切无线），
  旧逻辑立即判失败 → `wifi_connect` 轮询 `adb devices` 等 `device`（最长 6s），仍
  offline 时清理残留条目并重连一次（再等 4s）；②前端 15s 超时短于后端 adb connect
  25s，先弹「请求超时」再叠系统 10060 失败 → `wifi_connect`/`wifi_enable` 调用超时
  提高到 45s；③多网卡车机只取首选 IP 可能填到不可达地址 → 新增
  `core.wireless.parse_device_ips` 返回全部候选，`adb tcpip` 后用电脑侧 TCP 探测挑
  可达 IP；④Windows 10060/中文「没有正确答复」映射为同网段 / AP 隔离排查指引；
  ⑤开启提示改为等待 2~3 秒再点连接。新增 5 个后端回归用例，见 `AUDIT_CHECKLIST.md`。

- **单设备侧栏概览 + 快捷操作（第 78 轮，用户反馈）**：
  单设备时左侧「已连接设备」下方大片空白，改为自适应「设备概览 + 快捷操作」面板：
  概览显示系统版本 / SDK、分辨率 / DPI、CPU 架构、电量与充电状态、存储已用/总量、
  USB 或无线连接；快捷操作提供立即截图（切工具页并触发截图）、录屏、文件、Logcat、
  设备信息、无线调试、概览刷新。后端新增精简接口 `device_overview(serial)`，复用
  `device_info` 解析但只回传 13 个字段；前端 60s 缓存、换设备/手动刷新重读、请求序号
  防乱序、失败 15s 冷却；多设备、0 设备与侧栏折叠时自动隐藏，原列表滚动/折叠行为不变；
  设备回传值全部 `textContent` 渲染防注入。新增 2 个后端回归用例与
  `tests/frontend/side_overview.test.cjs`（18 断言）。

- **命令成功误报失败 + 截图未授权指引 + 界面交互美化（第 77 轮，用户反馈）**：
  ①车机 `adb shell auth` 实际输出 `success: shell success!!` 并认证成功，但厂商命令返回
  退出码 126，adb 透传后 PowerShell `$?` 为 False，右上角误弹「命令失败 / 1 条命令失败」。
  `ShellSession` 新增当前命令输出快照；失败判定若最后一行明确报告成功且无失败措辞，按成功
  处理（指令输出留说明行，不弹错误 toast、不计失败条数）。②设备未 root/remount 时截图被
  `Permission denied` 拒绝：检测后追加结构化授权指引（USB 调试允许 → `adb root` →
  `adb remount` → 重试），并用轻量 `id -u` 探测告知当前处于「未 root / 已是 root 但仍被拒 /
  无法确认」；截图页新增可折叠授权步骤帮助，长错误 toast 限高可滚动。③界面精修：工具卡与
  面板层次、按钮/tab 交互反馈、设备卡选中态、截图预览悬停、toast 语义渐变、输入框焦点环与
  `prefers-reduced-motion` 适配。新增 5 个 Python 回归用例；全量测试与静态检查见
  `AUDIT_CHECKLIST.md`「进度总览」。

- **文档归档 + 运行日志落盘预算收紧（第 76 轮，用户想法）**：①`FIX_NOTES.md`（812 KB / 12.6 千行）与 `AUDIT_CHECKLIST.md`（90 KB）历史越滚越大 —— 按「只搬运、不改写」把旧轮次整段归档到 `docs/archive/`，主文件只留当前状态与最近轮次（812KB→84KB、90KB→32KB），并新增 `docs/archive/README.md` 定义滚动窗口与归档约定；归档目录已加入 `build.py` / `tools/package.py` 排除表，不进源码分发包。②运行日志落盘预算收紧：单片上限 32MB→8MB、保留份数 7→5（最坏占用 224MB→40MB），内存环形缓冲 2000 行与「逐行 flush」保持不变（崩溃时最后几行才是证据）。③顺带核实「精简注释能提性能」不成立：Python 注释编译期丢弃、JS 注释解析期丢弃，实测全量编译 121.0ms→118.9ms（`.pyc` 缓存后为 0）、`app.js` 解析 0.62ms→0.25ms（仅页面加载一次），因此本轮不动注释。详见第 76 轮。

- **整体左右布局 + 设备卡指标小卡（第75轮，用户想法）**：①把设备栏从
  内容区里抽离到最外层，程序形成「左：贯穿全高的设备栏 / 右：顶栏 + 各 tab 内容」的
  整体左右布局，全局性一眼可见（保留 `.main-row` 折叠/铭牌/拖动逻辑零改动）；②设备列表
  改小卡，底部通栏展示 CPU / 内存 / 温度三枚指标格。指标采集做到低开销：一次 `adb shell`
  取全三项、命令内无 sleep（CPU 用跨轮差分）、跟随 5s 在线刷新节奏、命名 worker 去重
  不叠加、跳过 perf 监控中的设备、失败静默降级；前端只改三格文本不重建卡片，离线回落
  占位符。详见第 75 轮。

- **元素审查联动 + 设备栏全局层级（第73轮，用户实测）**：①「点图片右侧，左侧元素树要同步联动」——旧实现点图命中只重绘框，深层折叠节点/搜索隐藏节点在树里根本没有可见行，且从不滚动到可视。新增 `revealUiNodeInTree()`：点图命中后展开全部折叠祖先、必要时清掉隐藏它的搜索过滤、diff 重渲染并把命中行滚动到可视 + 高亮。②「已连接设备是全局的，却看起来像『设备指令』tab 的内部项」——以资深 UI 视角把它从「内容卡」提升为「应用框架层」：头部加「全局」徽标 + GLOBAL 副标题、左缘磷光青导能轨 + 渐变表面分层、折叠态隐藏徽标保留导能轨；DOM 结构不动。新增/扩充前端测试，Chromium 截图确认布局不挤压。详见第 73 轮。

- **CI 遗留 flaky 用例修复（第72轮）**：复核远程 CI 记录发现 release run
  `49980735759` 失败于 `test_auto_report_once_per_run`，而同一提交的 build run
  `49976106116` 却通过——典型的竞态。`_monkey_worker` 在收尾前置 `done=True`，
  报告在 `finally` 里最后才写；用例只等 `done` 就断言 `report_file`，偶发读到空串。
  本地用 CI 同款环境稳定复现。按同文件其它报告用例的既有约定补上「等报告落盘再断言」，
  本地连跑 6 次全过；本轮仅改测试，不动产品代码。详见第 72 轮。

- **后段音画不同步 + 录制期间收窄 logcat（第 71 轮）**：用户上传的成片物证是
  「视频 3220 帧 / 97.5s，音频 89.5s」—— 视频时间轴被拉长 8 秒，音频自然越到
  后面越早。根因在 native 的帧长校准只调「速度」不调「位置」：某段时间帧到得比
  音频慢（录制开始同时抓 `-b all` 历史日志 / USB 被打满），观测帧长被抬高，多走
  的时长没有任何机制收回。现在加了连续音频时钟 + 绝对位置回拉（单帧最多改 1/3
  名义帧长，相邻 sample 仍严格递增），并在收尾把残差记进运行日志便于真机验证。
  同时把「录制期间收窄 logcat」做成开关（默认开）：改走设备端 `*:I` + 只抓
  main/system/crash，录制开始时不再把车机几十 MB 历史缓冲区整段灌过 USB。
  详见第 71 轮。

- **车机「录制期间重启 / 日志太吵」导致录制失效（第 70 轮）**：同源录制流读到 EOF
  就立刻重拉，且每次都记一次续流 —— 车机重启的二三十秒里每次拉起的 adb 都立刻
  退出，20 次额度一两秒就烧光；重日志把 USB 带宽拉满时一分钟断几次，也是二十来
  分钟就把额度耗光。现在：设备掉线（重启 / 拔线）进入**等待窗口**（300s，不占
  续流额度）并播报「等待恢复 / 已恢复」；连续「拉起却零画面」单独计次退避；录满
  一段（≥60s）的断流不再计入额度；收尾时如实说明「掉线 N 次、画面缺失多久」。
  详见第 70 轮。

- **上传大文件时点 tab 卡死（第 69 轮）**：拖拽上传把 140MB 的 APK 转成
  191527724 字符的 base64 整串过桥，这一次调用独占 JS 线程 54.5 秒 —— 期间点顶部
  tab 完全没反应，还踩爆前端 15s 的请求超时。现在改成**分片上传**：前端按 4MB
  切片、逐片过桥，后端把分片追加进 `%TEMP%` 的中转文件，最后一片到齐才 adb push
  （字节不再整串过桥）。200MB 的拖拽上限、进度条与取消/重试行为都不变。
  详见第 69 轮。

- **启动三条待查项（第 66 轮）**：给 `WebView2 启动 / 前端资源 / 命令库加载` 补了
  分段打点（`webview_start`、桥接探针里的 `perf.res`、`boot.commands_loaded`），
  下一份日志可直接指认 2.2s / 3.5s / 2.1s 各花在哪。详见第 66 轮。

- **更新检查改为「程序跑起来后、按开关后台异步」（第 65 轮）**：检查循环改成常驻
  后台线程、每轮读开关（中途打开立即生效，不必重启）；首查在窗口出现后再等 20 秒，
  不再和首屏渲染 / 设备首刷抢时间。详见第 65 轮。

- **启动白工（第 64 轮）**：按现场日志砍掉两处纯浪费 —— 单文件模式下 MOTW 清理
  扫 78 个二进制花 0.578s（onefile 解出来的文件本来就没有 Zone.Identifier，整轮跳过）；
  更新检查连不上时不再换源重试并停止灌 traceback（原来两个源各等 10 秒 + 60 行堆栈）。
  详见第 64 轮。

- **两段式打包回退为可选（第 63 轮）**：单文件从 14.6MB 涨到 22.5MB（启动器自身约
  8MB），且现场双击无反应、无日志。已把默认打包回退到原来的 `onefile`（14.6MB，
  已验证可跑），两段式改名 `--launcher` 可选实验，并给它补了 `launcher.log`
  （exe 同目录，不可写则退回 `%TEMP%`）——下次再试能一次看到卡在哪一步。
  详见第 63 轮。

- **接第二台设备后，执行命令原设备掉线（第 62 轮）**：对一台设备下发 `adb root`
  会重启它的 adbd，Windows 随即重枚举 USB —— 同一控制器 / 集线器下的另一台（尤其
  车机）常被一起带下去。以前只有被重启的那台有 90 秒宽限，兄弟设备仍按默认 15 秒
  判「已断开（已移除）」并遗忘勾选。现在给同批在线设备都登记宽限时间窗，并把
  「其它设备可能跟着短暂失联」直接写在输出里。详见第 62 轮。

- **启动过慢（第 61 轮）：单文件改成「启动器 + 运行时载荷」两段式**：以前整包塞进
  exe，PyInstaller 每次启动都要把 50MB+ / 2000+ 个文件解到 `%TEMP%\_MEIxxxx\`，
  这是「双击 → 窗口出现」的主要成本。现在 exe 尾部带着运行时载荷（含版本号与
  载荷指纹），启动器每次只读 footer 比对缓存：命中就**直接拉起缓存里的程序**，
  不解压；只有首次运行或版本/指纹变了才解压一次到
  `%LOCALAPPDATA%\ADBDeviceCommander\runtime\<版本>-<指纹>\`。用户数据仍落在
  分发目录（`ADCDC_PROGRAM_DIR`），换版本不丢配置。详见第 61 轮。

- **「标签」字段上下间距过大（第 60 轮）**：新建 / 编辑命令弹窗里，「标签」输入框
  上方空出 35px、下方空出 53px，下拉面板离输入框老远，还顺手盖住了下面的提示行。
  病根是弹窗正文的 `white-space: pre-wrap` 被 `.cmd-label-combo` 继承 —— 这个容器
  是块级盒子，HTML 里 input 前后的缩进换行在 pre-wrap 下会渲染成**真实空行**
  （11px×1.6 = 17.6px/行）：输入框上方 2 行、下方 3 行，容器被撑到 114px，而输入框
  只有 26px；绝对定位的 `top:100%` 也就落到输入框下方 53px 处。容器显式还原
  `white-space: normal` 后，输入框上下各只留 5px 的字段间距，下拉紧贴输入框 2px。
  详见第 60 轮。

- **执行 bat 报 Input redirection（第 59 轮）**：`pkiagent_install_crt_v5.5.bat` 里的
  `timeout` 因为会话 stdin 是管道，立刻报「ERROR: Input redirection is not supported,
  exiting the process immediately.」并返回 —— 脚本「等几秒再查结果」的等待被整段
  跳过。改为批处理单独跑在**带隐藏控制台**的 cmd.exe 里。详见第 59 轮。

- **录屏音画不同步（第 58 轮）**：成片音频 40.7s / 视频 25.9s（差 15s，全程错位）。
  病根是「先建 native 会话、后拉 screenrecord」：音频时间轴从建会话那一刻起跑，视频
 0 点却是第一块 H264 到达 —— screenrecord 启动的十几秒音频白录进音轨。现已改为
 先拉流、拿到首块再建会话。详见第 58 轮。

- **adb root 仍然掉线（第 57 轮）**：探针 8 秒超时 + 失败即放弃，把「已 root」误判成
  「无法确认」，于是**真的下发了一次毫无必要、却必然重启 adbd 的 `adb root`**——设备
  当场掉线。现在探针 15s×2 重试、失败原因写进运行日志，且**状态未知时不再下发**
  （跳过 + 给手动入口）。详见第 57 轮。

- **执行 adb 命令导致设备掉线（第 56 轮）**：用户现象「不执行 adb 命令时设备一直在线，
  一执行就掉」。真机日志（runtime-2026-12-15）显示 `adb root` 失败后 4 秒设备消失、
  19 秒被判「已断开（已移除）」。两处缺陷：① 命令下发路径**没有**挂 `DeviceManager.
  adb_io_lock` —— 自动轮询每 5 秒一次的 `adb devices` 与命令自己的 `adb shell` 同时
  压在一条 USB 链路上，部分车机 adbd 在「shell + devices 并发」时会直接断链（这把锁
  本来就是为这个场景加的，文件管理挂了、命令下发漏了）；② `adb root` / `adb unroot`
  必然重启 adbd，设备消失十几秒，而默认断开宽限只有 15 秒 —— 设备卡被判「已断开」、
  勾选一并遗忘。详见第 56 轮。

---

## 历史归档

本文件自第 76 轮起改为「滚动窗口」：只保留头部轮次快速索引与最近 20 轮全文（当前第 88–103 轮），
超窗轮次按「只搬运、不改写」整体归档，供以后开发查阅：

| 归档文件 | 覆盖范围 | 内容 |
|----------|----------|------|
| `docs/archive/FIX_NOTES-rounds-02-55.md` | 第 2–55 轮 + v35–v38 同源录制阶段 | 早期摘要条目 + 各轮全文（含轮次索引） |
| `docs/archive/FIX_NOTES-rounds-56-76.md` | 第 56–76 轮 | 各轮全文（含第 67 轮回退说明、第 74–76 轮） |

归档与检索约定见 `docs/archive/README.md`。

---

## 第 88 轮：手动刷新设备卡指标被同名 worker 去重吞掉（主动审查 · 2026-12-18）

### 一、缘起

新一轮主动审查（用户「继续审查修复」）。先与远端同步 14 个新提交（第 77–87 轮），确认基线
Python `2232 passed / 1 skipped`、前端 133 文件 0 失败、CI 无遗留异常（run 608 的失败已由后续
`776584c` 修复转绿，其余 cancelled 均为并发取代）。逐模块审查 devmetrics / wireless / shell /
device_service / settings / uielements / screen_service / deviceinfo / app.js 后，定位到一个真实缺陷。

### 二、缺陷：手动刷新被 spawn 去重 + 冷却占位吞掉

第 85 轮「概览刷新联动小卡」的链路是：前端点刷新 → `device_overview` 结束后调
`refresh_device_metrics(serial)` → `_kick_dev_metrics(force=True, only=s)` →
`_workers.spawn("dev_metrics", _sample_dev_metrics)`。它与自动采样共用命名 worker `dev_metrics`：

1. 自动采样按 10s 周期触发 worker，adb 卡顿时单轮可达数秒；此时用户点刷新，`spawn` 命中
   `Workers.spawn` 的同名去重逻辑（`dev_metrics` 线程仍 alive），**直接返回旧线程、不启动新 worker**。
2. 本次手动请求只落进 `_dev_metrics_pending`；而正在运行的 worker 在开头就已读过并清空 pending，
   不会带上这个新目标。
3. `_kick_dev_metrics` 又把目标的 `next_at` 无条件写成 `now + _RETRY_COOLDOWN_S`（60s）占位。
   下一轮 5s 轮询因此被冷却挡住，不会再 kick。

三者叠加的表现：用户点刷新后，指标最长 60s 不更新（`no-metrics`/`--` 不消失），界面上没有任何反馈。
第 87 轮刚修的是 `self.subprocess` 属性不存在导致指标全空，本缺陷是**并存的另一条**：即使采样函数修好了，
手动刷新这条路径仍会被吞。

### 三、为什么测试没发现

现有 `test_refresh_device_metrics_forces_target_and_skips_offline` 等用例的假 workers 是
`types.SimpleNamespace(spawn=lambda key, fn: kicked.append((key, fn)))` —— spawn 每次都「新建」，
没有真实 `Workers` 的去重语义，因此 `next_at` 被写 60s 也不会暴露「请求被吞」。

### 四、修复

`backend/controllers/devmetrics.py::_kick_dev_metrics`：写冷却占位前先探测
`self.workers.is_running("dev_metrics")`；若同名 worker 在跑（本次 spawn 必被去重），则把 `next_at`
保持为 0，让下一轮 5s 轮询能重新 kick 并补采 pending 中残留的目标。探测异常 / 替身无
`is_running` 时按「不忙」处理，维持原占位语义（这类替身同步执行 worker，不存在去重窗口）。
`last_try` 仍照常记录，不影响调度（调度只看 `next_at`）。

### 五、验证

- 新增 `tests/test_backend_devmetrics.py`：`test_force_refresh_not_swallowed_when_worker_busy`（手动
  force 路径）、`test_cold_kick_not_swallowed_when_worker_busy`（自动 kick 路径），均用带
  `is_running` 的替身复现真实去重；**修复前两条均失败**（`next_at` 被写成 ~932s），修复后通过。
- `devmetrics` 测试文件 20 passed；全量与静态检查结果见 `AUDIT_CHECKLIST.md`「进度总览」行与 CI 记录。

---

## 第 89 轮：启动加载优化推进——两段式启动器换成 C 原生程序（用户想法 · 2026-12-21）

### 一、缘起

用户要求继续推进「之前欲做的启动加载优化（拉取已解压的资源）」。这个方案在第 61 轮
首次实现：exe = 启动器 + 尾部运行时载荷 + footer，启动器首次解压到本地缓存、之后每次
只读两个小文件命中缓存直接拉起内层程序。第 63 轮因两个现场问题回退为可选实验：

1. 体积从 14.6MB 涨到 22.5MB——多的约 8MB 全是 PyInstaller onefile 外壳自带的 Python 运行时；
2. 现场双击无反应——很可能是企业 EDR 拦了「释放 exe 到 LOCALAPPDATA 再执行」这个动作。

第 63 轮留下的判断是「除非把启动器换成原生程序，那是另一个工程量」。本轮做这件事。

### 二、方案与实现

新增 `native/launcher/`：

| 文件 | 内容 |
|------|------|
| `launcher.c` | 原生启动器全部逻辑：footer 自检（魔数 / 偏移+长度+footer==文件大小）、缓存目录（LOCALAPPDATA / XDG）、`.payload.json` 版本+指纹比对、staging 解压 + 原子改名、防 zip slip、`ADCDC_PROGRAM_DIR` 注入、子进程拉起与退出码透传、`launcher.log`、旧缓存清理。跨平台（MSVC / gcc 双分支） |
| `miniz.c` | public-domain miniz v114 单文件 amalgamation，静态内嵌，只用其 zip reader 解压 deflate 载荷；零 DLL 依赖 |
| `CMakeLists.txt` | MSVC 用 /MT（免 vcredist）+ /utf-8（中文字符串）+ windowed 子系统 + x64；gcc 用于本机测试 |

启动器体积：gcc 构建 110KB（未 strip），MSVC Release 预计几十 KB——对比原 PyInstaller
外壳约 8MB，缩减约 99%。因为它是原生 exe、不释放 `_MEI` 临时目录，行为更接近普通程序，
理论上降低 EDR 误判风险（但现场未复验，故默认分发保持不变）。

### 三、构建链与 CI

- `build.py` 新增 `--mode native-launcher`：`--launcher` / `--native-launcher` 指向它，
  原 PyInstaller 外壳改为 `--py-launcher`（保留实验）。新增 `native_launcher_cmake_dir()` /
  `check_native_launcher_toolchain()` / `build_native_launcher_exe()`：cmake 编译 → 追加载荷
  写 footer → 复用原 publish / verify 逻辑。默认模式仍是 `onefile`（现场 EDR 未复验，不切换）。
- `.github/workflows/build.yml` / `release.yml`：在 native 扩展编译后加「编译原生启动器（MSVC
  x64）」步骤，检查产物存在且体积 < 1MB，守护这条链不退化。
- `README.md`：构建说明加入 `--native-launcher` / `--py-launcher` 与第 89 轮说明。

### 四、端到端验证（gcc，仿第 61 轮对 Python 版的验证）

`tests/test_native_launcher.py`（本机有 gcc 时真编译运行）：

- 首次运行：正确解压载荷到缓存（含 `_internal/` 嵌套资源、marker 版本/指纹与 footer 一致）、
  注入 `ADCDC_PROGRAM_DIR`、透传 argv 与退出码；
- 把 exe 尾部载荷整段抹成垃圾后二次运行仍能启动——证明命中缓存、根本没读载荷；
- 版本切换落到新目录并清理旧版本；
- 载荷里塞 `../` 越界路径时拒绝写出缓存目录、且内层程序仍可启动（防 zip slip）。

调试期间修掉两个真 bug：① 早期版本 `mz_zip_reader_get_filename` 签名用错（NULL 取值）；
② `cleanup_old` 的 POSIX 分支没跳过 `readdir` 返回的 `..`，一度把整个父目录删掉——
补上 `.`/`..` 跳过后修复。

### 五、验证

- `tests/test_native_launcher.py` 新增 11 项；`test_launcher.py` / `test_build.py` 的相关断言
  更新为原生模式语义（旧 `--py-launcher` 断言保留）。受影响测试 89 passed。
- 全量与静态检查结果见 `AUDIT_CHECKLIST.md`「进度总览」行与 CI 记录。

### 六、CI 首次失败与修复（MSVC 兼容性）

run 617 的 Windows job 在「编译原生启动器（MSVC x64）」步骤链接失败，暴露 4 个 gcc 环境
测不出的 MSVC 兼容问题：① `S_ISREG` / `S_ISDIR` —— MSVC CRT 不提供这两个 POSIX 宏，
按其 `_stat` 常量补定义；② `getpid` —— MSVC 用 `_getpid`（`<process.h>`），宏映射；
③ `WinMain` —— windowed 子系统（`/SUBSYSTEM:WINDOWS`）入口是 WinMain 而非 main，
补 WinMain 桥接转调 main（用 MSVC 的全局 `__argc` / `__argv` 取参数）；④ 顺带把错误弹窗
从 `MessageBoxA` 改为 `MessageBoxW` + UTF-8→UTF-16 转换，避免中文乱码。CMake 配置与
miniz.c 编译本身都成功，只是链接阶段缺这 4 个符号。修复提交 `30a541a`，build run `618` 两个 job 均 success、无失败步骤，已复核全绿。

---

## 第 90 轮：二次启动提速——CI 主包改用原生启动器 + onefile 回退包（用户反馈 · 2026-12-21）

### 一、缘起与日志读数

用户实测「二次启动 10 秒左右」并上传 `runtime-2026-12-21.log`（三次独立启动，session
`fe223196` / `ed4bbd78` / `9ebded5c`，均 `win32 frozen=True`）。把各打点逐段对上代码，
耗时链路（以 `ed4bbd78` 的 `elapsed_s` 为准，再加 `process_age` 之前的部分）：

| 段 | 耗时 | 对应代码 | 能否优化 |
| --- | --- | --- | --- |
| `process_age` | 1.75~1.93s | onefile 每次把整包解到 `%TEMP%\_MEIxxxx`（`main.py` `_process_age_seconds`） | **能**：缓存复用省 ~1.6s |
| `main_enter → webview_start` | ~0.36s | preflight / WebApi / `import webview` | 已很快 |
| `webview_start → window_shown` | 1.56~1.9s | WebView2 引擎冷启 | 结构性 |
| `window_shown → dom_loaded` | ~3.2s | 前端加载 + 桥接注入（`api=1126ms` 相对页面导航），页面自身 perf load ~0.9s | 引擎固有，空间有限 |
| `booted → session_ok` | ~2.4s | 会话预热（`session_ok ms=2380 reason=boot_warm`）+ 设备首刷；其中 `scrcpy_probe` 0.37~0.58s（`ok=False`）、`mirror_probe` 1.8~2.1s | 异步、不挡界面 |

**关键发现**：日志 `process_age` 仍标注「含 onefile 解压」——第 89 轮做好的原生启动器
（缓存命中只读两个小文件、跳过解压）**根本没进发布包**，`build.yml` / `release.yml` 仍用
`--onefile`。这是唯一能显著且安全撬动的一段。

### 二、方案与权衡

用户明确：保持「单个 exe、下载即双击」的分发形态；提速方案由开发侧定；EDR 由用户自行测试。
据此定方案：

1. **主包改用原生启动器**（`--mode native-launcher`）：产物仍是单个 exe（C 启动器 + 尾部
   载荷 + footer），首次运行解压一次到 `%LOCALAPPDATA%`，之后命中缓存直接拉起内层程序，
   二次启动省掉整包解压 ~1.6s；体积基本等于载荷，不再多带 8MB Python 运行时。
2. **同一次发版附 onefile 回退包**：第 63 轮曾在带联软 EDR 的机器上出现「双击无反应、无日志」，
   换成 C 原生壳虽降低风险但现场未复验。故额外打一个 `--onefile` 包（`_fallback` 后缀），
   主包在某台机器打不开时同事可立刻换回退包，不必回退版本。
3. **回退包不能被自动更新误选**：`core.update.pick_asset` 优先级是 `_win64.zip` > 任意
   `.zip` > 任意 `.exe`。回退包名 `..._win64_fallback.zip` 不以 `_win64.zip` 结尾，
   `latest.json` 也只列主包，故程序内更新仍只拿主包。

### 三、改动

| 文件 | 改动 |
| --- | --- |
| `build.py` | `win_package_name(root, suffix="")` / `make_win_package(..., suffix="")` 支持分发包名后缀；argparse 加 `--dist-suffix`（默认空串，主包行为完全不变）；`main` 透传。 |
| `.github/workflows/build.yml` | 构建步骤改为两条命令：主包 `--mode native-launcher --package --zip --require-native`，回退包 `--mode onefile --package --dist-suffix _fallback --require-native`。 |
| `.github/workflows/release.yml` | 同上；发布 assets 数组加入 `..._win64_fallback.zip`；`latest.json` 仍只列主包。 |
| `README.md` | 打包命令与「启动速度」段同步：主包=原生启动器、附 onefile 回退包、EDR 回退说明。 |
| `tests/test_build.py` | 新增 `test_win_package_fallback_suffix_not_selected_by_updater`：回退包不命中 `ASSET_SUFFIX`，且 `pick_asset` 面对「主包+回退包」仍选主包。 |
| `tests/test_ci_native_gate.py` | CI 闸门断言从单条 `--onefile` 命令更新为「主包原生启动器 + 回退包 onefile 都带 `--require-native`」，保留防退化意图。 |

两段构建共用 `dist/`：主包 zip 在第一次构建后立即生成（内含原生启动器 exe），第二次
onefile 构建覆盖 `dist/` 里的 exe 不影响已生成的 zip；源码 zip 只在第一次打；SHA256 对
`dist/*.zip` 全量生成，覆盖两个分发包。

### 四、评估后未做的优化（如实记录）

- **投屏探测合并**：日志里 `scrcpy_probe` / `mirror_probe` 合计约 2.4s，但都是 `onBooted`
  之后由前端异步发起（`Thread-19/20/21`），不挡 `booted` 与界面显示。把两次合并为一次需改
  `probeMirror` 与假后端契约、动 `tools_rec_collapse_scrcpy.test.cjs` 等多个测试，收益
  （约 0.4s API 线程占用）远不抵回归风险，故本轮不改。
- **WebView2 / 前端桥接 3.2s**：引擎与 pywebview 在 NavigationCompleted 后注入桥接的固有
  行为，非本仓库可控范围。

### 五、验证

- 全量 `pytest`：`2246 passed / 1 skipped`（较上轮 +2，为新增用例）。
- 前端 `node run-all.cjs`：133 个测试文件、0 失败。
- `pyflakes`：改动文件全绿；`ruff check`：`build.py` / `test_ci_native_gate.py` /
  新增测试代码全绿（`test_build.py` 的 23 处 UP031 为基线遗留，本轮未扩大改动范围去清理）。
- 实测 `make_win_package(suffix="_fallback")` 产出 `..._win64_fallback.zip`，与主包名互不覆盖。
- CI 结果待推送后复核，记入 `AUDIT_CHECKLIST.md`。

---

## 第 91 轮：启动器三级自救——缓存目录不可用绝不抛错给用户（用户反馈 · 2026-12-21）

### 一、现场与根因

用户在带联软 EDR 的机器上运行第 90 轮发布的原生启动器主包（exe 位于
`C:\UniAccessAgentDownloadData\ADBDeviceCommander\`，即 EDR 分发目录），弹窗
「启动失败：运行环境解压失败，缓存目录不可用」。`launcher.log`（GBK）读出链路：

1. footer 正常（version=2026.1221.0714，payload 14.7MB）→ 开始首次解压；
2. `缓存目录不可写，退回临时目录` → 第二次 `ensure_runtime` 也失败；
3. 弹窗退出。**两级缓存位置（`%LOCALAPPDATA%`、`%TEMP%`）全被拦**，且全程只有
   一句笼统文案，失败发生在哪一步、系统错误码是什么，日志里一概没有——现场无法取证。

### 二、修复（可用性优先：只要本机还有一处能落盘，就自己解压自救）

| 改动 | 文件 | 内容 |
| --- | --- | --- |
| 三级自救链 | `launcher.c` / `launcher.py` | 解压位置依次尝试：`%LOCALAPPDATA%` 缓存 → 系统临时目录 → **程序所在目录**（exe 旁边；launcher.log 能写在这里，可写性已被现场证明）。任何一级成功就用，绝不把错误抛给用户。 |
| 改名被拦时降级 | `launcher.c` | staging→target 的原子改名被拒（部分安全软件专拦「先写 exe 再改名目录」特征）时，**降级为直接解压到目标目录**——失去原子性但 `cache_ready` 校验兜底，可用性优先。这可能是现场失败的真正根因（两处解压都在同一秒内失败，符合"解压成功、改名被拒"的特征）。 |
| 每步失败落日志 | `launcher.c` | `make_dirs` 根目录/暂存目录失败、`extract_one` 创建目录/解压文件失败（含条目完整路径）、载荷读取/zip 初始化/清单缺失/主程序缺失、写标记失败、改名失败（`GetLastError`/`errno`）、最终校验失败——全部带错误码写进 `launcher.log`。 |
| 弹窗文案 | `launcher.c` | 全部失败时改为：「已依次尝试：用户缓存目录、系统临时目录、程序所在目录，均被系统或安全软件拒绝。详情见程序目录下的 launcher.log。」 |
| Python 侧同步 | `launcher.py` | main() 同三级链（原只捕 `PermissionError`，扩大到 `Exception`）；顺带修一个隐藏不一致：降级后 `cleanup_old` 之前仍清默认根目录，现在改为清理**实际使用的根**。 |

### 三、验证

- gcc `-Wall` 编译通过（警告均为第三方 miniz 既有）；MSVC 由 CI Windows job 覆盖。
- 新增 2 项端到端回归：C 启动器与 Python 启动器各自在「默认缓存根 + 临时目录全被拦」
  （用普通文件充当根，mkdir 必然 ENOTDIR，root 权限也绕不过）时，自救到程序所在目录、
  正常拉起、`launcher.log` 留有「退回程序所在目录」取证行。
- 全量 `pytest`：`2248 passed / 1 skipped`（较上轮 +2）。`pyflakes` 全绿；`ruff` 对改动
  文件无新增告警（既有 4 处为基线遗留）。

---

## 第 92 轮：启动失败根因闭环——载荷内层 exe 改 ASCII 名（用户反馈 · 2026-12-21）

### 一、根因（第 91 轮三级自救版暴露）

用户在联软 EDR 机器（中文 Windows）复测第 91 轮版（version=2026.1221.0812），
`launcher.log` 三个位置在同一文件、同一错误码上失败：

> 解压文件失败（err=1113）：`<缓存>\runtime\.staging-*\ADB设备指令台.exe`

**Win32 1113 = ERROR_NO_UNICODE_TRANSLATION**（"No mapping for the Unicode character
exists in the target multi-byte code page"）：C 启动器以 `/utf-8` 编译，载荷清单与内层
exe 名是 UTF-8 字节；而 miniz/CRT 在中文 Windows 上用 ANSI（GBK）代码页调 `CreateFileA`
/`fopen`，UTF-8 字节映射 GBK 失败。三处缓存位置的**目录都创建成功**（截图中
`runtime\` 已出现）、唯独挂在这个**唯一的中文名条目**上。结论：

- **EDR 从未拦截任何东西**——前两轮的「缓存目录不可写」全是这同一个 bug 的误标；
- 原生启动器方案本身没有问题，只是被中文名绊住。

### 二、修复（比初版多两步：验证逮到了漏网条目）

1. `build.py` 新增 `PAYLOAD_EXE_NAME = "ADBDeviceCommander.exe"`：`make_payload_zip`
   把内层主程序条目一律改写为该 ASCII 名，清单 `payload.json` 的 `exe` 字段同步；
   启动器（C 与 Python）清单/标记里的 exe 名是动态读取的，零改动。**对外 exe 名仍是
   「ADB设备指令台.exe」，用户不可感知**。
2. **下载发布包实物解析验证**时逮到第二个中文名条目：`_internal/使用说明.txt`
   （经 `--add-data` 打进载荷，运行时 `resource_path("使用说明.txt")` 读取）——
   只改主程序名的话，现场仍会在这条上 1113 失败。故把源文件
   `使用说明.txt` 重命名为 `USER_MANUAL.txt`（`git mv`），`BUNDLED_DATA` 与
   `backend/controllers/base.py get_manual()` 的 `resource_path` 同步更新。
3. 「载荷含其余非 ASCII 条目」从警告升级为**构建期硬失败**（RuntimeError）：
   现场已证明 1113 会让程序彻底起不来，宁可构建报错也不发坏包。

### 三、验证

- **发布包实物验证**：下载 CI 产物 `v2026.1221.0857_win64.zip`，解析启动器 footer 与
  尾部载荷：内层主程序已是 `ADBDeviceCommander.exe`，但 `_internal/使用说明.txt`
  仍为中文名（触发第 2 步修复）；修复后此条目不存在。
- 新增 2 项回归：`test_make_payload_zip_renames_inner_exe_to_ascii`（主程序改 ASCII 名、
  清单同步、整包无非 ASCII 名）、`test_make_payload_zip_rejects_non_ascii_entry`
  （非 ASCII 条目让构建失败）。
- 全量 `pytest`：`2251 passed / 1 skipped`（较第 91 轮 +3；1 个并跑时序受扰用例单独
  复跑通过）。`pyflakes` / `ruff` 改动文件全绿（test_build.py 的 UP031 为基线遗留）。
- 现场预期：`%LOCALAPPDATA%` 缓存解压成功 → 二次启动走缓存，省约 1.6s；
  `launcher.log` 如仍有失败将带错误码精确定位。

---

## 第 93 轮：启动失败根因闭环——拉起失败与退出码区分 + 拉起阶段三级回退（用户反馈 · 2026-12-22）

### 一、根因（第 92 轮 ASCII 化后首次真正进入拉起阶段）

用户在联软 EDR 机器复测第 92 轮版（version=2026.1221.0923），`launcher.log`：

> 首次运行，正在解压运行环境…
> 运行环境就绪：`C:\Users\OD-HUANGHAI\AppData\Local\ADBDeviceCommander\runtime\2026.1221.0923-0bc5e936\ADBDeviceCommander.exe`
> 拉起内层程序，program_dir=`C:\UniAccessAgentDownloadData\ADBDeviceCommander`
> 内层程序退出，code=1

解压已全部成功，但内层进程在同一秒内就以 code=1 退出。关键推理：若内层 Python
真的启动并抛出未捕获异常，PyInstaller windowed 启动器会弹出**模态**异常对话框，
进程会卡在对话框上等待用户关闭，不可能同秒退出。因此实际发生的是
`CreateProcessA` 失败（联软 EDR 拦截从 `%LOCALAPPDATA%` 缓存执行释放出来的 exe），
而旧实现把所有拉起失败直接 `return 1`，main 打出误导性的「内层程序退出，code=1」：
既没有系统错误码，也没有触发第 91 轮已有的三级自救链（那条链只包在解压阶段）。

### 二、修复

| 改动 | 文件 | 说明 |
|---|---|---|
| 区分拉起失败 / 子进程退出码 | `native/launcher/launcher.c` | `launch_child` 新增 `launched` / `spawn_err` 出参；Windows 下 `CreateProcessW` 失败保留 `GetLastError()`；POSIX 下用带 `FD_CLOEXEC` 的管道把 `execv` 失败 errno 回传父进程（与 Windows 语义一致，便于本机端到端测试） |
| 拉起阶段三级回退 | `native/launcher/launcher.c` | 候选位置表统一为「用户缓存 → 系统临时目录 → 程序所在目录」；解压失败或**拉起失败**都继续尝试下一位置；全部拉起失败时弹窗给出系统错误码与安全软件白名单指引，不再伪装成 code=1 |
| 拉起失败落日志 | `native/launcher/launcher.c` | 新增「拉起内层程序失败（err=...），尝试下一运行位置」，保留旧日志行帮助取证 |
| 宽字符 CreateProcessW | `native/launcher/launcher.c` | 路径经 `CP_ACP → UTF-16` 转换后用 `CreateProcessW`，避免中文用户名/安装目录下 ANSI `CreateProcessA` 报 1113 的同类问题 |
| Python 外壳同步 | `launcher.py` | 新增 `_candidate_roots`；`launch()` 的 `Popen` 抛 `OSError` 时记录真实错误并改试下一位置，不再与子进程退出码混淆 |

### 三、验证

- gcc `-Wall` 编译通过（警告均为第三方 miniz 既有）；MSVC 由 CI Windows job 覆盖。
- 新增 2 项回归：
  - `test_native_falls_back_when_launch_blocked_in_cache`：预置 marker 匹配但内层无执行
    权限的缓存（execv EACCES），断言自动降级到临时目录成功、日志含「拉起内层程序失败」
    且不含「内层程序退出，code=1」；
  - `test_main_self_heals_to_program_dir_when_launch_blocked`：Python 侧前两级 `Popen`
    抛 `PermissionError`，断言第三次落到程序目录并成功。
- `pytest tests/test_launcher.py tests/test_native_launcher.py`：`34 passed`。

---

## 第 94 轮：CI 同时产出单文件版与目录版（用户想法 · 2026-12-22）

### 一、需求与结论

用户希望 CI 构建直接产出两种形式的包，让用户自行选择。确认采用「原生启动器单文件版 +
onedir 目录版」共 2 个包：

| 形态 | 文件名 | 构建命令 | 说明 |
|---|---|---|---|
| 单文件版（主包/自动更新目标） | `ADBDeviceCommander_v<ver>_win64.zip` | `--mode native-launcher --package --zip --require-native` | 原生启动器 + 尾部载荷，单个 exe 双击即用，二次启动复用缓存 |
| 目录版 | `ADBDeviceCommander_v<ver>_win64_onedir.zip` | `--mode onedir --package --dist-suffix _onedir --require-native` | exe + `_internal/` 整目录打包；解压后直接运行，运行期不做任何解压 |

旧 onefile 回退包（`_win64_fallback.zip`）由目录版替代并从 CI / Release 附件移除。

### 二、改动

| 改动 | 文件 | 说明 |
|---|---|---|
| CI 构建命令与附件 | `.github/workflows/build.yml`、`release.yml` | 两条构建命令改为「原生启动器主包 + onedir 目录版」；Release 附件加入 `_win64_onedir.zip`、移除 `_win64_fallback.zip`；`latest.json` 仍只指向主包 |
| 更新器防误选 | `tests/test_build.py` | 原 `_fallback` 后缀用例改为 `_onedir` 后缀，锁死目录版不命中 `ASSET_SUFFIX` 且 `pick_asset` 仍挑主包；新增 `--mode onedir --package --dist-suffix _onedir` 端到端产物测试（zip 内含 exe + `_internal`） |
| CI 闸门 | `tests/test_ci_native_gate.py` | 断言两份 workflow 的 onedir 构建命令带 `--require-native`、Release 附件含 `_win64_onedir.zip`、不再残留 `_fallback` |
| 文案与帮助 | `build.py`、`README.md` | `--onedir` 说明由「仅供本机排查」改为正式发布的目录版；`--dist-suffix` 示例改 `_onedir`；README 打包说明同步为双形态包 |

### 三、验证

- `pytest tests/test_ci_native_gate.py tests/test_build.py tests/test_launcher.py tests/test_native_launcher.py`：102 passed。
- 目录版 `--package` 打包复用既有 `make_win_package(..., mode="onedir")`：整目录遍历并排除
  `config.json` / `commands.json` / 崩溃日志等个人数据；`--require-native` 与主包一致，缺
  native DLL 直接构建失败。
- 目录版与主包同次发版互不覆盖：`win_package_name(suffix="_onedir")` 产出
  `..._win64_onedir.zip`，不命中 `core.update.ASSET_SUFFIX`（`_win64.zip`）。

---

## 第 95 轮：单文件版误删 config.json / commands.json 根因修复（用户反馈 · 2026-12-22）

### 一、现场与真正根因（更正第 93 轮误判）

用户反馈单文件版把一个原本能用的运行目录清空：`config.json`、`commands.json` 被删，
截图只剩正在运行的 `ADB设备指令台.exe` 与 3 行 `launcher.log`：

> 拉起内层程序，program_dir=`C:\UniAccessAgentDownloadData\ADBDeviceCommander`
> 拉起内层程序失败（err=3），尝试下一运行位置
> 启动失败：内层程序无法启动（系统错误码 3）……

逐条对上代码后确认根因：**Windows 的 `FindFirstFileA` 会枚举出 `.` 与 `..`**。
`cleanup_old()` 的 Windows 分支没有像 POSIX 分支那样跳过它们，于是把
`...\runtime\..` 当成待清理目录交给 `remove_tree()`：

1. `ensure_runtime()` 在回退位置 `程序目录\runtime` 解压成功并打完日志；
2. `cleanup_old("...\\runtime", keep)` 枚举到 `..` → `remove_tree("...\\runtime\\..")`
   递归删光分发目录内容：`config.json`、`commands.json`、此前日志、`runtime` 全部消失
   （正在运行的 exe 被系统锁住删不掉，所以只剩它）；
3. 后面的 `log_line("拉起内层程序…")` 重新创建了一个只有 3 行的 `launcher.log`；
4. 内层 exe 已被删 → `CreateProcessW` 报 `ERROR_PATH_NOT_FOUND (3)` → 弹窗失败。

也就是说第 93 轮把「缓存父目录被自己清空」误判成了「EDR 拦截从 `%LOCALAPPDATA%`
执行 exe」；第 93 轮加的错误码日志和三级回退保留下来后，反而让这个 bug 从
「删除 AppData 缓存（表现为 code=1）」升级成「一路回退到程序目录并把它清空」。

### 二、修复（数据安全三重护栏）

| 改动 | 文件 | 说明 |
|---|---|---|
| Windows `cleanup_old` 跳过 `.`/`..` | `native/launcher/launcher.c` | 与 POSIX 分支对齐；两分支都只删除 `is_cache_entry_name()` 白名单内的目录 |
| 缓存命名白名单 | `native/launcher/launcher.c` | 只认 `<version>-<8位十六进制指纹>` 与 `.staging-*`；`runtime` 根下任何其它目录（含 `..`）一律不碰 |
| `remove_tree` 顶层硬护栏 | `native/launcher/launcher.c` | 拆分 `remove_tree_inner`（递归内部实现）与 `remove_tree`（顶层入口）：入口只允许删白名单 basename，即使上层传进 `...\..` 或误算路径也拒绝执行；内部子目录（如 `_internal`）不受白名单限制 |
| Python 启动器同步白名单 | `launcher.py` | 新增 `_is_cache_entry_name()`，`cleanup_old()` 同步只删两类缓存目录（`Path.iterdir()` 本就不返回 `.`/`..`，白名单进一步防误删） |
| 更正注释/文档 | `native/launcher/launcher.c`、`FIX_NOTES.md` | 修正第 93 轮关于 EDR 拦截 AppData 的结论，避免后续再误判 |

> 用户已被删除的 `config.json` / `commands.json` 无法从程序侧恢复（本机没有它们的备份）；
> 下次启动会自动补建默认 `config.json`，命令库恢复内置默认。这是启动器清理逻辑的
> 严重缺陷，向用户致歉。

### 三、验证

- 新增回归：
  - `test_windows_cleanup_skips_dot_entries_and_uses_whitelist`：静态锁死 Windows
    `cleanup_old` 跳过 `.`/`..`、使用 `is_cache_entry_name`，以及 `remove_tree` 顶层护栏；
  - `test_native_cleanup_only_removes_cache_dirs`（gcc 端到端）：缓存根下放置用户目录
    `important/` 与文件，二次启动走 `cleanup_old` 后必须原样保留；
  - `test_cleanup_old_keeps_current_and_drops_stale`（Python）：增加非缓存目录不被删断言。
- `pytest tests/test_launcher.py tests/test_native_launcher.py`：36 passed。
- 全量：`2255 passed, 1 skipped`。

### 四、规范沉淀

已把本轮事故固化为硬性开发规范，写入两处并随本轮提交：

- `README.md`「二次开发 → 硬约束」新增第 7 条**数据安全红线（P0）**：禁止把目录
  枚举结果直接交给删除函数，必须显式跳过 `.`/`..`；递归删除必须有顶层白名单 +
  根目录边界护栏；禁止把分发目录当缓存/清理根、禁止碰 `program_dir()` 下用户数据；
  删除相关改动必须补三类回归（无关文件保留、双平台 `.`/`..` 拒绝、只删白名单项）。
- `AUDIT_CHECKLIST.md`「使用与更新规则」新增第 7 条，指向上述红线并将其定为
  P0 事故（违反当轮必须返工）。

---

## 第 96 轮：单文件版内层程序秒退 code=0 修复与可诊断化（用户反馈 · 2026-12-22）

### 一、现场

用户反馈「这一版本程序运行不起来」，`launcher.log`：

> 首次运行（或版本已更新），正在解压运行环境…（7 秒）
> 运行环境就绪：`...\AppData\Local\ADBDeviceCommander\runtime\2026.1222.0349-563d3012\ADBDeviceCommander.exe`
> 拉起内层程序，program_dir=`C:\UniAccessAgentDownloadData\ADBDeviceCommander`
> 内层程序退出，code=0

第二次启动（缓存命中）同样：拉起 → 同一秒退出 code=0，无窗口、无报错弹窗。
说明启动器本身已修好（第 95 轮清理误删问题不再出现，内层 exe 正常执行），
问题出在内层程序以 0 退出。

### 二、根因

1. `_launch()` 旧写法 `webview.start(debug=..., func=_theme_window, args=(window,))`：
   pywebview 在调用 `guilib.create_window()` **之前**就启动 func 线程。
2. `_theme_window` 立刻 `getattr(window, "native")` 并触发 `win_theme._hwnd_of()`
   读取 `native.Handle`。此时 GUI 线程正在 `BrowserForm.__init__` 中（`native`
   刚赋值、句柄尚未在 STA 线程创建完），另一条 Python 线程抢先访问 WinForms
   `Handle` 可能把窗口句柄创建到错误线程。
3. GUI 线程随后继续构造表单时抛出的异常发生在 pythonnet 包装的 .NET
   `ThreadStart(create)` 里：它**不是** Python `threading.Thread`，不经
   `threading.excepthook`；windowed 打包态 `sys.stderr` 又是 `None`；于是异常
   完全静默，`create()` 直接结束，主线程 `while thread.IsAlive` 退出，
   `webview.start()` 静默返回 → `main()` 正常返回 → 进程退出码 **0**。
4. 第 95 轮误删 `config.json` 后 `load_prefs()` 读取默认值更快，反而让主题线程
   更容易抢在表单句柄创建前访问 `Handle`，把原本偶发的竞态变成必现。

### 三、修复

| 改动 | 文件 | 说明 |
|---|---|---|
| 主题上色改挂 `events.shown` | `main.py` | `webview.start()` 不再传 `func=_theme_window`；`shown` 事件回调里再起 daemon 线程调用 `_theme_window()`，此时窗口已真正 Show、句柄已在 GUI 线程创建完毕 |
| 不再跨线程碰 WinForms 句柄 | `main.py` | `_theme_window()` 改调用 `win_theme.attach(None, mode=mode)`，只按 pid/标题用纯 Win32 API 找顶层可见窗口，彻底避免并发访问 `window.native.Handle` |
| 静默秒退兜底 | `main.py` | 记录 `shown_flag`；若 `webview.start()` 在 shown 之前返回，抛明确 `RuntimeError`，走 `_report_gui_init_failure()` 写崩溃日志 + 弹中文指引 + 退出码 3（不再无声 code=0） |
| stderr 落盘 | `main.py` | 新增 `_redirect_stderr_to_file()`：windowed 打包态 `sys.stderr is None` 时重定向到程序目录 `logs/gui_stderr.log`，捕获 pythonnet / .NET 线程里的 Python traceback |
| 回归测试 | `tests/test_main_boot.py` | 新增 3 项：`_launch` 不向 `start()` 传 func/args 且主题在 shown 后才跑；shown 未触发就返回时弹出错误并以 3 退出；windowed 态 stderr 重定向落盘 |

### 四、验证

- `pytest tests/test_main_boot.py tests/test_core_win_theme.py`：49 passed。
- 全量：`2258 passed, 1 skipped`。
- 说明：本轮已消除明确会引发 GUI 线程静默异常的竞态并补齐诊断出口；若新包启动仍有
  异常，程序目录 `logs/gui_stderr.log`、`logs/runtime-*.log` 与 `launcher.log`
  会给出具体 traceback / 退出码，不再是无声 code=0。

---

## 第 97 轮：单文件启动器放弃缓存，改为每次运行解压（用户决策 · 2026-12-22）

### 一、现场与决策

v2026.1222.0551 的 `launcher.log`：

> 首次运行（或版本已更新），正在解压运行环境…
> staging 改名失败（err=5），改为直接解压到目标目录
> 运行环境就绪：`C:\Users\OD-HUANGHAI\AppData\Local\ADBDeviceCommander\runtime\2026.1222.0551-23257349\ADBDeviceCommander.exe`
> 拉起内层程序，program_dir=`C:\UniAccessAgentDownloadData\ADBDeviceCommander`
> 内层程序退出，code=0

第 95 轮修掉了误删，第 96 轮修掉了主题线程竞态并加了 silent-exit 报错与 stderr 落盘，
但现场仍是「AppData 缓存目录里 staging 改名被拒（err=5），降级直接解压后内层秒退 code=0」，
且该包已含第 96 轮修复（如果真是 `webview.start()` 返回而没 shown，应该弹窗并 code=3）。
继续在缓存 / 安全软件交互上纠缠成本高、不可复现；用户明确要求：**放弃拉取解压缓存机制，
每次运行都重新解压即可，同时继续提供 onedir 目录版产物供选择。**

### 二、修复（第 97 轮：启动器大幅简化）

| 改动 | 文件 | 说明 |
|---|---|---|
| 移除跨启动缓存体系 | `native/launcher/launcher.c` | 删除 `cache_root` / `runtime_dir` / `cache_ready` / `write_marker` / `ensure_runtime` / `cleanup_old` / `add_root` / `strip_last_component`；不再读写 `.payload.json` marker、不做 staging 改名、不再三级回退 |
| 每次运行独立临时目录 | `native/launcher/launcher.c` | 新增 `run_root()`（`%TEMP%\ADBDeviceCommander\run`，测试可用 `ADCDC_RUN_ROOT` 覆盖）与 `make_run_dir()`（`<version>-<8位hex>`，mkdir 原子防碰撞），每次启动完整解压载荷到新目录 |
| 退出即清理 + 安全护栏 | `native/launcher/launcher.c` | 新增 `cleanup_run_dir()`：校验目标是 run_root 的直接子目录且 basename 命中 `is_run_entry_name()`（`<version>-<8位hex>`），再调用带白名单护栏的 `remove_tree()`；解压失败 / 拉起失败 / 正常退出都会清理本次目录；run_root 下无关文件与用户数据绝不触碰 |
| 内层启动保持一致 | `native/launcher/launcher.c` | `ADCDC_PROGRAM_DIR` 仍指向分发目录，`config.json` / `commands.json` / `logs` 与 `launcher.log` 都在 exe 旁；argv / 退出码 / spawn 错误码日志与弹窗保留；失败提示建议改用 onedir 目录版 |
| 文档 / 帮助同步 | `README.md`、`build.py` | 更新单文件版说明：每次启动解压、退出清理；onedir 目录版用于免解压启动 |
| 测试重写 | `tests/test_native_launcher.py` | 改为验证：每次运行生成两个不同的临时目录且退出后清空 run_root、载荷资源确实解出、退出码/argv/`ADCDC_PROGRAM_DIR` 透传、损坏载荷失败退出 1 且清理半成品、run_root 下无关用户目录/文件保留、zip-slip 不越界；静态断言继续锁死 `remove_tree` 跳过 `.`/`..` + basename 白名单 + `cleanup_run_dir` 边界校验 |

### 三、验证

- `pytest tests/test_native_launcher.py`：11 passed（含 gcc 端到端）。
- 全量：`2255 passed, 1 skipped`。
- CI 包形态不变：原生启动器单文件主包（现在每次运行解压）+ `_win64_onedir.zip` 目录版。

---

## 第 98 轮：清理范围只限系统临时目录，绝不影响用户程序目录（用户反馈 · 2026-12-22）

### 一、用户要求

> 第 95 轮的删除保护措施应该只去移除用户临时目录中的内容，不应当去影响用户程序
> 主体所放置目录的内容，因为用户是有可能在运行目录放置其他程序文件，或者程序的一些
> 旧版本的，你不应当去影响到。

核查发现：`native/launcher` 第 97 轮已改为系统临时目录每次解压，但旧 Python 启动器
`launcher.py` 仍保留 `%LOCALAPPDATA%` 缓存 → 系统临时目录 → **程序目录/runtime**
三级回退，且 `cleanup_old(root=...)` 会删除回退根里的旧目录——即仍可能写入/清理用户
程序目录；两个启动器也都缺少「临时根与程序目录重叠时拒绝」的硬检查。

### 二、修复

| 改动 | 文件 | 说明 |
|---|---|---|
| 清理/写入只限临时 run 根 | `native/launcher/launcher.c` | 新增 `_path_inside` / `paths_overlap`：`make_run_dir()` 发现 run 根与 `g_program_dir` 重叠（任一包含另一）直接拒绝启动并写日志；`cleanup_run_dir()` 同样拒绝任何与程序目录重叠的路径，删除前仍校验为 run 根的直接子目录且命中 `<version>-<8位hex>` 白名单（忽略 `.`/`..`） |
| Python 启动器同步去缓存 + 去程序目录回退 | `launcher.py` | 删除 `cache_root` / `runtime_dir` / marker / `ensure_runtime` / `cleanup_old` / `_candidate_roots`（含 `程序目录/runtime` 回退）；每次运行在系统临时目录 `run_root()` 下建独立目录、解压、退出清理；`_paths_overlap` 命中程序目录直接拒绝；`cleanup_run_dir(run_dir, program_dir)` 拒绝清理程序目录内或程序目录内的任何路径 |
| 硬性规范同步 | `README.md` | 数据安全红线补充：清理范围只能是系统临时目录下自建的 run 目录；程序目录只读，禁止写入临时环境或清理；临时根与程序目录重叠必须拒绝；回归必须覆盖程序目录里的用户文件 / 旧版本保留 |
| 回归测试 | `tests/test_native_launcher.py`、`tests/test_launcher.py` | 两端新增：运行后程序目录里的 `old-version/` 与用户文件原样保留且不出现 `runtime/`；把临时根指到程序目录内时拒绝启动（退出 1、日志写「拒绝在程序所在目录内」、程序目录没有任何新增目录/清理）。Python 端原有缓存/程序目录自救用例改写为临时目录每次解压 + 清理边界用例 |

### 三、验证

- `pytest tests/test_native_launcher.py tests/test_launcher.py`：35 passed（含 gcc 端到端）。
- 全量：`2257 passed, 1 skipped`；`ruff check .` 通过。

---

## 第 99 轮：`adb shell auth` 输出 success 仍误报失败修复（用户反馈 · 2026-12-22）

### 一、现场

用户反馈「以前的 adb shell auth 这个问题现在依然存在，实际上是 success 的，但是
toast 提示中却提示失败」。截图：设备 JETTA_001，指令 `adb shell auth Adayo@shell`，
指令输出区显示：

```
success: shell success!!
```

右上角 toast 与状态：`✗ 命令失败（退出码 126）：adb shell auth Adayo@shell` /
`✗ 完成：1 条命令失败`；`runtime-2026-12-22.log` 记录同一时刻 `ui.status type=err`。

### 二、根因

第 77 轮的兜底 `_output_reports_success()` 只取 `recent_output()` 的**最后一条
非空行原文**直接匹配 `_SUCCESS_OUTPUT_RE`：

1. 真实输出行可能带终端 ANSI 颜色 / 光标序列（如 `\x1b[32msuccess...\x1b[0m`）、
   UTF-8 BOM、零宽字符等，`^success` 锚点直接失配；
2. success 之后若还有仅含控制字符 / 空白的残留行，最后一行业已不再匹配；
3. 若 PowerShell 在 native 非零退出后附注了 `NativeCommandError` 等说明行，旧逻辑
   只看最后一行也会判失败（尽管实际成功）。

旧单测的伪造 `recent_output` 只有干净的 `["Adayo@shell", "success: shell success!!"]`，
没有覆盖上述真实噪声形态，所以回归一直绿、现场仍复现。

### 三、修复

| 改动 | 文件 | 说明 |
|---|---|---|
| 输出行清洗 | `backend/controllers/commands.py` | 新增 `_ANSI_ESCAPE_RE` / `_INVISIBLE_RE` / `_clean_output_line()`：剥离 ANSI CSI/OSC 序列、BOM、零宽字符、裸控制符后再做判定 |
| 成功/失败判定改为反向扫描 | `backend/controllers/commands.py` | `_output_reports_success()` 从最后一行往回找第一条有结论的行：遇 `_FAILURE_OUTPUT_RE` 立即 False，遇 `_SUCCESS_OUTPUT_RE` 返回 True，空洞/无关附注行跳过；`success` 之后又明确报错仍判失败 |
| 回归测试 | `tests/test_backend_controller.py` | 新增：ANSI 着色 success + 仅控制字符尾行、BOM/空白/NUL 包裹的 success 均按成功处理且不弹失败 toast；`success` 后出现明确 `error` 仍判失败 |

### 四、验证

- `pytest tests/test_backend_controller.py -k "auth or success_output or failure_output or exit"`：6 passed。
- 全量：`2259 passed, 1 skipped`；`ruff check .` 通过。
- 说明：该修复进入新构建后生效；现场日志里的 `ADB设备指令台-v2026.1221.0206.exe` 是旧包，
  需要升级到包含本轮修复的新包（目录版 onedir 可直接运行）。

---

## 第 100 轮：CI 产物精简（去除额外源码 zip 附件，仅保留 onefile / onedir）

### 一、需求

用户截图指出 Release 的 `ADBDeviceCommander_v2026.1222.0712.zip`（CI 用
`build.py --zip` 额外上传的源码包）重复且多余，要求去除；保留 onefile 与 onedir
两个分发 zip；下方 GitHub 自动生成的 `Source code (zip)` 只要 zip 即可。

### 二、改动

| 改动 | 文件 | 说明 |
|---|---|---|
| 去掉 `--zip` 构建参数 | `.github/workflows/build.yml`、`.github/workflows/release.yml` | 主包构建命令改为 `python build.py --mode native-launcher --package --require-native`，不再产出源码 zip；步骤名同步去掉「+ 源码 zip」 |
| 精简 Release 附件列表 | 两个工作流 | `$assets` 移除 `dist/ADBDeviceCommander_v${ver}.zip`，只保留 `_win64.zip`、`_win64_onedir.zip`、`sha256sums.txt`；`sha256sums.txt` 随后只含两个分发 zip；`latest.json` 仍只指向 onefile 主包 |
| 注释与文档同步 | 工作流注释、`README.md` | 更新发版/产物说明，并修正上一轮遗留的「首次解压到缓存复用」过时描述；注明 CI 不再上传源码 zip，源码走 GitHub 自动生成的 Source code (zip) |
| CI 闸门断言 | `tests/test_ci_native_gate.py` | native-launcher 断言改为无 `--zip` 命令；新增断言禁止 `--package --zip` 与 `ADBDeviceCommander_v${ver}.zip` 出现在 Windows job，防止源码 zip 附件回归 |

### 三、验证

- `pytest tests/test_ci_native_gate.py tests/test_build.py`：68 passed；`ruff check .` 通过。
- 说明：GitHub Release 的 `Source code (tar.gz)` 由平台自动生成，API 不提供单独隐藏/删除
  tar.gz 的能力，只能同时保留 zip 与 tar.gz；CI 侧已确保不再上传多余的源码 zip 附件。

---

## 第 101 轮：快捷指令卡短按钮 ⋯ 菜单贴边显示不全修复

### 一、现场

设备指令区里名字很短的命令按钮（如 `冲…`）靠面板左边缘时，点右侧 `⋮` 弹出的
功能菜单被裁成半截，只剩「制 / 改 / 除」。菜单位置默认 `right:-4px` 相对 kebab
右对齐，宽度不足 96px 时向左伸出 `.cmd-groups`（`overflow:auto`）的可视边界，
被滚动容器 / 面板裁掉。

### 二、修复

| 改动 | 文件 | 说明 |
|---|---|---|
| 横向边界探测 | `frontend/js/app.js` | 新增 `chipHorizontalBounds()`：从卡片向上找最近一个 `overflow-x` 非 visible 的祖先，取其左右边界（找不到退回视口） |
| 展开时横向收敛 | `frontend/js/app.js` | `setChipMenu()` 展开时先清掉旧平移量，按菜单自然位置与可视边界计算偏移，写入 `--chip-menu-shift`；收起时清除变量，避免残留影响下一次 |
| 应用平移量 | `frontend/css/app.css` | `.chip-popup` 增加 `transform: translateX(var(--chip-menu-shift, 0px))`，不改变菜单 DOM 归属与既有层叠 / 上下弹方向逻辑 |
| 回归测试 | `tests/frontend/chip_menu_layer.test.cjs` | 校验 CSS 平移规则；新增左边缘右移、右边缘左移、空间充足不平移、收起清除平移量 4 项断言 |

### 三、验证

- `node tests/frontend/chip_menu_layer.test.cjs`：37 通过 / 0 失败。
- 前端全量 `node run-all.cjs`：133 个测试文件，0 失败；`ruff check .` 通过。

---

## 第 102 轮：CI/CD 遗留异常复核 + RPC 边界类型校验 + 分片中转清理

### 一、CI/CD 与分支复核

- 远程 36 次 workflow run：HEAD `f1f6c5c` 对应 build run `51006474349` 全绿；
  失败 run `50985521186`（`test_device_info_returns_busy_when_adb_io_lock_held`）
  与 `50979872942`（`test_main_boot.py` 未用导入）均为历史提交，已在
  `870ecea` / `ac64bcd` 之后的提交修复，当前 HEAD 不复现。
- 远程冗余分支 `trae/agent-5RIofM` 是 main 的祖先（无独有提交），已删除，
  仅保留 `main` 单分支。

### 二、修复清单

| 改动 | 文件 | 说明 |
|---|---|---|
| Monkey 参数校验 | `core/monkey.py` | `pct` 非字典返回可读错误；单包字符串按单元素列表归一，不再按字符拆包 |
| RPC 边界类型校验 | `backend/controllers/commands.py`、`file.py`、`settings.py`、`logcat.py` | 畸形 JSON 参数（数字/列表/对象/Infinity）在入口返回 `ok=False`，不再抛 TypeError / AttributeError / OverflowError 到桥接层 |
| 分片上传中转清理 | `core/tmpfiles.py` | `DEFAULT_PREFIXES` 补 `adc_up_`（`file_upload_chunk` 的 `.part` 前缀），崩溃残留可在启动清理时收掉 |
| 阈值属性转义 | `frontend/js/app.js` | `renderPerfThresholdRows()` 的 `min`/`max`/`value` 经 `escAttr` 转义，防畸形配置注入 DOM 属性 |
| 回归测试 | `tests/test_backend_rpc_validation.py`、`tests/test_core_monkey.py`、`tests/test_core_tmpfiles.py`、`tests/frontend/perf_thresholds.test.cjs` | 覆盖全部新增校验与清理路径 |

### 三、验证

- 新增回归 88 项全过；全量 Python + 前端 133 文件 0 失败；pyflakes / ruff 全绿。

---

## 第 103 轮：js_api 桥接层统一参数防线

### 一、复核与问题定位

- 远程 39 次 workflow run、分支仅 `main`；HEAD `9a0d3ab` 对应 build run
  `51258514572` 两 job 全绿，无遗留未修复异常。
- 对 102 个公开 RPC 方法枚举逐个参数位置注入畸形 JSON 值（None / 布尔 /
  数字 / Infinity / 列表 / 字典 / 字节 / 元组），共 2664 次调用。修复前有 99 处
  未处理异常，集中在 22 个入口：serial 未做文本校验（`.strip()`）、字典键未校验
  （unhashable）、数值与路径参数未做有限性/类型校验。第 102 轮的逐入口修补无法
  穷尽 15 个领域 mixin 的全部方法。

### 二、修复清单

| 改动 | 文件 | 说明 |
|---|---|---|
| 桥接层参数兜底 | `backend/controllers/base.py` | `_wrap_api` 捕获 `AttributeError` / `OverflowError` / `TypeError` / `ValueError` 后记 `_rlog.error` 并返回 `{"ok": False, "reason": "参数格式不正确"}`；其余系统级异常保持 log + re-raise 原语义 |
| 共享目标序列号守卫 | `backend/controllers/settings.py` | `_target_serials` 拒绝非文本 serial（返回空列表），避免 `inf` 等畸形值进入 adb 参数或用户可见报错文案 |
| 回归测试 | `tests/test_backend_rpc_validation.py` | 新增 17 个代表性入口的畸形参数用例、异常日志断言、系统异常透传断言，共 19 项 |

### 三、验证

- 2664 次畸形参数调用：未处理异常 0（修复前 99）。
- 静态检查：`pyflakes backend core tools tests`、`ruff check .` 全绿。
- 全量 Python：2322 passed / 1 skipped；前端：133 个测试文件、0 失败。

## 第 104 轮：设置页标题菱形裁切与留白修复（用户反馈 · 2026-12-23）

### 一、根因

用户反馈「设置页的界面显示有点不对，其边距过小了点，现在那个菱形显示不完整」。
设置（关于）页 `.about` 是 `overflow: auto` 的滚动容器，原先仅设 `padding-right: 8px`，
左/上内边距均为 0；而 `.about h2::before` 是 10px×10px 方块 `transform: rotate(45deg)`，
旋转后水平包围盒为 14.14px，**左尖角向左溢出约 2.07px**，外加 `box-shadow: 0 0 12px` 光晕，
均落在滚动容器的裁剪边界之外——实际渲染中菱形左尖角被切平，光晕被截断，标题也紧贴上方子 tab 与下方读数行。

### 二、修复清单

| 改动 | 文件 | 说明 |
|---|---|---|
| 补齐滚动容器留白 | `frontend/css/app.css` | `.about` 改为 `padding: 6px 12px 8px 14px`：左 14px 容纳菱形外溢与光晕，上 6px 留出呼吸空间，右 12px 给 10px 滚动条留位 |
| 标题与读数行间距 | `frontend/css/app.css` | `.about h2` 增加 `margin: 0 0 8px`，避免「ADB 设备指令台」与「版本」行贴得太紧 |
| 布局回归 | `tests/frontend/about_subtab_manual.test.cjs` | 新增 `[E]` 段 5 项断言：校验 `.about` 为滚动容器、左内边距 ≥ 8px、菱形尺寸与 45° 旋转保留、`h2` 下边距 ≥ 6px |
| 审计与修复记录 | `AUDIT_CHECKLIST.md`、`FIX_NOTES.md` | 更新至第 104 轮，矩阵前端行转 🔧，新增台账 UI-104-01 与更新日志 |

### 三、验证

- Chromium 实渲染前后截图对比：修复前菱形左角为平边，修复后四角完整、光晕不被裁切，层级留白与其他卡片页一致。
- 前端专项 `about_subtab_manual.test.cjs`：18 通过 / 0 失败；全量 133 个测试文件 0 失败。
- 静态检查：`pyflakes backend core tools tests`、`ruff check .` 全绿；Python 全量 `2322 passed / 1 skipped`。

## 第 105 轮：畸形输入边界容错（2026-12-23）

### 一、根因

第 103 轮在 js_api 桥接层加了统一参数兜底后，异常不再穿透到前端，但各入口自身
「非数字回退默认」的契约仍有四处被畸形输入绕过：

1. **前端 `cmd_history` 非字符串元素**：`_loadCmdHistory` 只做 `slice(-CMD_HIST_MAX)`，
   未校验元素类型。手改坏或旧数据里混入数字 / null / 对象后，
   `_collectCmdCompletions` 遍历历史时 `(h || "").trim()` 抛 `TypeError`，
   命令名 Tab 补全整体失效，并被 `window.onerror` 当异常上报。
2. **`core/wireless.py` 超长端口 / 非字符串序列号**：`_valid_port` 先 `int(text)` 后比范围，
   5000 位数字串在 Python 3.11+ 触发 `int_max_str_digits` 的 `ValueError`，调用方拿不到
   「端口号必须是 1~65535 的整数」这句有效提示；`is_wireless_serial` 对数字/列表执行
   `":" in serial` 直接抛 `TypeError`。
3. **`core/prefs.py` 零值等价非法类型**：`sanitize_prefs` 用 `nv != v` 判断整型键是否被
   纠正，但 Python 中 `False == 0`、`0.0 == 0`，于是 `cmd_timeout: false`、
   `mirror_view_w: 0.0` 被当作「已是合法整数」跳过纠正与告警，clean 里留下 bool / float。
4. **后端数值入口漏捕 `OverflowError`**：JSON `1e999` 会被解析成 `Infinity`，
   `runtime_log_recent(limit)`、`wifi_enable(port)`、`_perf_interval(interval_ms)`、
   `perf_poll(since)`、`PerfMonitor.snapshot(since)` 只捕获 `(TypeError, ValueError)`，
   `int(inf)` 的 `OverflowError` 穿透成桥接层「参数格式不正确」，
   违背这些入口「非数字一律回退默认值」的既有契约。

### 二、修复清单

| 改动 | 文件 | 说明 |
|---|---|---|
| 前端历史过滤 | `frontend/js/app.js` | `_loadCmdHistory` 新增 `clean`：仅保留非空字符串、trim 并限长 `CMD_HIST_MAX`；数组与 JSON 字符串两条路径都走清洗 |
| 无线地址校验 | `core/wireless.py` | `_valid_port` 先校验 `isinstance(text, str)`、`isdigit()`、长度 ≤5 再 `int()`；`is_wireless_serial` 非字符串直接返回 `False` |
| 配置类型严格比较 | `core/prefs.py` | `INT_KEYS` 分支改为 `type(v) is int and v == nv`，`False`/`0.0` 等被纠正为 int 并按原规则记 warning；`"0"` 这类字符串写法仍按合法输入处理不告警 |
| 非有限数回退默认 | `backend/controllers/settings.py`、`backend/controllers/perf.py`、`backend/perf_service.py` | `runtime_log_recent`、`wifi_enable`、`_perf_interval`、`perf_poll`、`PerfMonitor.snapshot` 统一把 `OverflowError` 加入捕获列表，按各自默认值回退 |
| 回归测试 | `tests/frontend/cmd_tab_complete.test.cjs`、`tests/test_core_wireless.py`、`tests/test_core_prefs.py`、`tests/test_backend_rpc_validation.py` | 前端用 jsdom `VirtualConsole` 捕获 `jsdomError`，断言畸形历史下 Tab 补全无未捕获异常且仍能补出 `adb`；后端新增超长端口（IPv4/IPv6）、非字符串序列号、零值非法类型、非有限数 RPC 共 5 项回归，并从桥接兜底参数化列表移除已修复的 `runtime_log_recent` |

### 三、验证

- 定向测试：`tests/test_core_wireless.py` + `tests/test_core_prefs.py` 117 passed / 1 skipped；`tests/test_backend_rpc_validation.py` 61 passed；`cmd_tab_complete.test.cjs` 31 通过 / 0 失败（修复前新增用例失败）。
- 静态检查：`pyflakes backend core tools tests`、`ruff check .` 全绿。
- 全量 Python：`2327 passed / 1 skipped`；前端 133 个测试文件 0 失败。


## 第 106 轮：相对超时统一改用单调时钟（2026-12-23）

### 一、根因

第 49 轮已把设备轮询与互斥/定时改为 `time.monotonic()`，但若干**相对超时**路径仍用
`time.time()` 计算 deadline 或时间差。墙钟并非单调：NTP 校准或用户手动改时间时，

- **时钟回拨**：`while time.time() < deadline` 永不结束 → 命令间 delay 卡死、
  等设备重启 / Logcat 重连永不超时（抓取线程挂死）、窗口关闭时 `Workers.shutdown`
  长等待；Logcat 消费循环的「滑动 1s 展示窗口」差值变负后永不重置，后续日志被
  永久按上限节流丢弃，界面看起来像 Logcat 停住。
- **时钟前跳**：12 小时级 `_update_sleep` 立刻到期 → 更新检查循环退化成满速空转，
  反复打更新源并可能触发 GitHub 匿名 60 次/小时限流；命令 delay 被跳过。

### 二、修复清单

| 改动 | 文件 | 说明 |
|---|---|---|
| 关闭收尾超时 | `backend/workers.py` | `shutdown()` deadline / remain 改 `time.monotonic()` |
| 命令延时等待 | `backend/controllers/commands.py` | `_interruptible_sleep()` 改单调时钟，保留 50ms 中断步长 |
| 更新轮询等待 | `backend/controllers/update.py` | `_update_sleep()` 改单调时钟，保留 `shutting_down` 提前退出 |
| 设备重启等待 | `backend/screen_service.py` | `_wait_device_back()` deadline / next_poll / remain 改单调时钟 |
| Logcat 重连与消费滑窗 | `backend/logcat_service.py` | `_wait_reconnect()`、退避等待、`_monitor()` 内 10 处相对计时（爆发窗口 / pid 刷新 / 批量 flush / 展示滑窗 / 丢弃提示节流）及 `_pkg_refresh_worker` 的 `done_at` 全部改单调时钟；事件时间戳与跨进程 `started_host` 仍保留墙钟 |
| 主题窗口等待 | `core/win_theme.py` | `apply()` 相对 timeout 改单调时钟 |
| 时钟跳变回归 | `tests/test_monotonic_deadlines.py` | 新增 5 项回归：只在被测模块替换 `time` 引用（保留真实 monotonic/sleep）模拟墙钟 ±1h 跳变，覆盖 delay、更新等待、设备重启、Logcat 重连与 worker 关闭 |

### 三、验证

- 专项 `test_monotonic_deadlines.py` 5 passed；Logcat 相关 6 个测试文件共 103 passed。
- 静态检查：`pyflakes backend core tools tests`、`ruff check .` 全绿。
- 全量 Python：`2332 passed / 1 skipped`；前端 133 个测试文件 0 失败。


## 第 107 轮：批量拖拽上传卡死根治（2026-12-24）

### 一、现场与根因

用户反馈「文件拖动上传依旧会卡死程序」，附 `runtime-2026-12-24.log`。日志中没有任何
`file_upload_chunk` 慢调用或失败记录，说明卡死发生在前端拖放阶段，未进入后端 RPC。

jsdom 复现（120 个 2MB 文件）定位三处叠加根因：

1. **全局无拖拽默认行为拦截**：只有 `#file-table-wrap` 上绑了 `dragover/drop`；
   拖到窗口其他位置（标题栏、侧栏、空白边距、其他页签）松手时，WebView2 会执行系统
   默认拖放（导航到 `file://` 或尝试打开二进制文件），窗口表现为卡死/页面被替换。
2. **批量上传无并发上限**：`uploadFiles` 对 `accepted` 里每个文件立即调用 `submitUpload`，
   120 个文件同时产生 120 个 FileReader 与 120 个大 base64 字符串过桥调用，JS/桥线程
   与内存被打满。
3. **drop 回调同步 O(N²) 渲染**：每个任务入队都 `setUploadTask → renderUploadQueue`
   全量重建队列 DOM；120 个文件仅同步入队就耗时 1069ms（真实 WebView2 DOM 更重）。

### 二、修复清单

| 改动 | 文件 | 说明 |
|---|---|---|
| 全局拖拽兜底 | `frontend/js/app.js` | `window` 层对含 `Files` 的 dragover/drop 一律 `preventDefault`；落点在文件区外只提示「请把文件拖到文件列表区域再松手」，不上传 |
| 串行上传闸门 | `frontend/js/app.js` | 新增 `queueUploadTask` / `pumpUploadQueue`（`UPLOAD_MAX_ACTIVE=1`），同一时刻只允许 1 条分片通道在途；重试与首次上传共用队列；排队项显示「排队中」并可取消 |
| 批量单次渲染 | `frontend/js/app.js` | `uploadFiles` 先批量入队，再统一调用一次 `renderUploadQueue()`，同步耗时从 O(N²) 降为 O(N) |
| 分片降至 1MB | `frontend/js/app.js` | `UPLOAD_CHUNK_SIZE` 4MB→1MB，单次过桥 base64 从 ~5.6MB 降到 ~1.4MB，减小 WebView2 JSON 序列化峰值 |
| 排队态样式 | `frontend/css/app.css` | `.upload-item.upload-queued` 复用进行中强调色 |
| 稳定性回归 | `tests/frontend/file_upload_drop_stability.test.cjs` | 15 项断言：窗口层默认行为拦截、区外落点提示、120 文件 drop 同步 <250ms、桥接并发 ≤1、1MB 分片切分、排队中取消不上传、无未捕获异常 |

### 三、验证

- 新增专项 15 通过 / 0 失败；jsdom 实测 120 文件 drop 同步耗时 1069ms → 60ms，并发峰值 1。
- 全量前端 134 个测试文件 0 失败；Python `2332 passed / 1 skipped`。
- 静态检查：`pyflakes backend core tools tests`、`ruff check .` 全绿。


## 第 108 轮：手动上传完成自动刷新文件列表（2026-12-24）

### 一、根因

用户反馈「文件区手动选择上传，待上传完毕后，列表没有自动刷新」。链路核查发现两处断点：

1. **后端尾斜杠导致合并刷新被丢弃**：`file_list` 把用户输入路径原样记进
   `_file_dir[serial]`（可能是 `/sdcard/`），而 `_schedule_file_refresh` 传入的
   `remote` 经 `_parent_dir()` 去尾斜杠得到 `/sdcard`；`_fire_file_refresh` 用
   `cur != target` 裸字符串比较，判定「用户已切走目录」后直接 `return`，上传后的
   刷新整笔跳过。
2. **前端完成事件无刷新兜底**：`onFileUploadEvent` 收到 `done` 只更新队列状态，
   完全依赖后端 0.4s 合并定时器；若该定时器落在 ADB 重启窗口
   （`wait_adb_idle` 放弃）或与目录切换竞态，列表就停在上传前的旧内容。

### 二、修复清单

| 改动 | 文件 | 说明 |
|---|---|---|
| 目录归一化 | `backend/controllers/file.py` | 新增 `_norm_dir`（去尾斜杠），`file_list` 存 `_file_dir` 与 `_fire_file_refresh` 比对均归一化 |
| 完成自动刷新 | `frontend/js/app.js` | 新增 `scheduleAutoFileRefresh`：`done` 事件后 350ms 尾部去抖调用 `file_list(当前设备, 当前路径)`；同批多个文件合并为一次；校验上传目录与当前浏览目录一致、设备未切换，不打断用户已切走的浏览；失败/取消不触发 |
| 回归测试 | `tests/frontend/file_upload_auto_refresh.test.cjs`、`tests/test_backend_controller.py` | 前端 9 项（done 自动刷新并渲染最新条目、同批去抖、切走不打扰、失败/取消不刷新、尾斜杠目录）+ 后端 2 项（归一化存储、尾斜杠比对刷新） |

### 三、验证

- 新增前端 9 通过 / 0 失败，后端 2 项回归通过。
- 全量前端 135 个测试文件 0 失败；Python `2334 passed / 1 skipped`。
- 静态检查：`pyflakes backend core tools tests`、`ruff check .` 全绿。


## 第 109 轮：低帧率录屏快放与音画不同步（native v40，2026-12-25）

### 一、现场物证

用户成片 `record_141B333558334316_20261225_110128_p1.mp4`：

```
视频 h264 1920x1080 674 帧，时长 31.384s，帧间隔 0.046667s（= 1.4×名义 30fps）
音频 aac  48000Hz 双声道 4018 包，时长 85.707s，时间戳连续无缺口
```

前 5 帧为名义 33.33ms，第 6 帧起全部锁在 46.667ms 上限；真实送帧率约
`674 / 85.707 = 7.86fps`，视频却按 21.4fps 铺时间轴 → 整段 **2.7× 快放**，
音频按真实 85.7s 播放，音画差 54.3s；开头几帧名义 30fps 更快，主观上
「开头画面帧感觉很快」尤其明显。

### 二、根因

v39 的帧长校准有两道与**名义帧率**绑死的硬天花板（`native/adc_mf_sink.cpp`）：

* `observed` 与 `dur_now` 均钳在 `[0.7, 1.4] × nominal`（30fps 下 23.3~46.7ms，
  即只允许 21.4~42.9fps）；
* 绝对位置回拉单帧上限 `nominal / 3`（11.1ms）。

当车机卡顿 / USB 被 logcat+录屏+麦克风同时打满、screenrecord 实际只出 8fps
时，真实帧长 ~127ms 远超 46.7ms 上限；`ahead = video_ts - audio_ref` 一路为负、
位置回拉持续顶到上限也仍被 `dur_max` 压回 46.7ms，时间轴永远追不上音频时钟。
反向同理：真机 50fps（20ms/帧）低于 0.7×名义（23.3ms），时间轴会被拉长。

### 三、修复（v40）

| 改动 | 原值 | 新值 | 说明 |
|---|---|---|---|
| 帧长窗口 | `[0.7, 1.4]×nominal` | `[0.4, 6]×nominal` | 覆盖 5~75fps，均严格为正、相邻 sample 单调递增 |
| 帧长校准步长 | `nominal / 50` | `nominal / 25` | 低帧率启动时约 20 帧内收敛 |
| 位置回拉单帧上限 | `nominal / 3` | `nominal` | 偏差能快速吃掉，闭环负反馈不 overshoot |
| 构建指纹 | `mf-20261217-avsync-v39` | `mf-20261225-lowfps-avsync-v40` | `native/README.md` 同步 |

音频路（WASAPI 真实 QPC + 按样本数 dur）、前置音频过滤、IDR CleanPoint、
收尾排空与 `adc_session_sync_drift` 探针均未改动；纯视频无音轨路径仍不受影响。

### 四、验证

新增 `tests/test_native_av_sync_v40.py` 7 项数学等价回归（与 cpp 公式一致，并
守卫源码常量防回退）：先以旧版参数复现用户物证（31.4s 视频 / 85.7s 音频），
再验证 v40 在 7.9fps / 30fps / 50fps / 7.5fps 及「前 10s 卡顿 2fps + 后 75s
恢复 30fps」场景下均收敛到音频时钟 ±1s 内。native 守卫 51 项全绿；全量
Python `2341 passed / 1 skipped`、前端 135 文件 0 失败、`pyflakes`/`ruff` 全绿。

### 五、后续

需要重新打包（含 v40 native DLL）并在真机复测；收尾运行日志里的
`record.av_drift` 残差应收敛在几百毫秒内。


## 第 110 轮：音频时钟直驱视频时间轴（native v41，2026-12-25）

### 一、v40 真机复测结果

用户复测成片 `record_f44b169a_20261225_155000_p1.mp4`：

```
视频 h264 1920x1080 848 帧，时长 106.896s
音频 aac  48000Hz 双声道 5656 包，时长 120.661s
残差 13.9s（较 v39 的 54.3s 大幅收窄，但仍有明显音画不同步）
```

逐 10s 帧率分布：8.7 / 9.5 / **20.6** / 7.0 / 6.9 / 6.5 / 5.1 / 5.4 / 5.5 /
5.7 / **3.9** / 5.0 fps。平均帧长 125.8ms，比真实 142.3ms 少 16.5ms/帧。

### 二、为什么 v40 仍不收敛

v40 的 `[0.4, 6]×名义`（13.3~200ms）与增益式位置回拉（`ahead/25`）仍以
**名义帧率**为基准。真机帧率在 3.9~20.6fps 间宽幅波动时：

* 后段真实帧间隔达 256ms（3.9fps）被 200ms 上限顶死，每帧欠 56ms；
* 中段帧率回升时，回拉增益要几十帧才能把累计偏差吃掉，还没收敛又进入下一次卡顿；
* 结果残差在 20~60s 间一度扩大到 25s，收尾仍留 13.9s。

调窗口和增益只能缓解，无法在任意帧率波动下保证收敛。

### 三、修复（v41）

放弃「名义帧率 × 系数 + 增益调参」，**直接以连续音频时钟为视频时间轴**：

```cpp
LONGLONG dur_now = video_frame_dur_hns_;
if (video_frame_count_ >= 5 && audio_ref > 0) {
    const LONGLONG dur_min = nominal / 10;    // 3.33ms@30fps，仅防非正值
    const LONGLONG dur_cap = 2 * 10000000LL;  // 单帧最多 2s，防异常时间戳
    dur_now = audio_ref - video_ts_hns_;
    if (dur_now < dur_min) dur_now = dur_min;
    if (dur_now > dur_cap) dur_now = dur_cap;
    video_frame_dur_hns_ = dur_now;
}
rel_ts = video_ts_hns_;
dur = dur_now;
video_ts_hns_ += dur_now;
```

麦克风音频按真实墙钟连续采集，`audio_ref` 就是最直接的真实经过时间；每帧把
视频时间戳一步贴到 `audio_ref`，无名义帧率天花板、无增益滞后。前 5 帧（音频
排空未就绪）仍用名义帧长冷启动，约 0.17s 误差在第 6 帧自动吃回。纯视频
（无音轨、`audio_ref=0`）逻辑一行未动。构建指纹升为
`mf-20261225-audioclock-v41`，`native/README.md` 同步。

### 四、验证

删除 `test_native_av_sync_v40.py`，新增 `tests/test_native_av_sync_v41.py` 10 项
回归：先用 v39/v40 参数在按物证逐段帧率构造的非均匀到达序列上复现大幅残差，
再验证 v41 在两份真机物证（7.9fps / 7.0fps）、30/50/3/2fps、0.3s 音频队列
滞后与「前 10s 2fps + 后 110s 30fps」突发卡顿下均把残差压到 0.2s 内，且
帧长严格为正、单调；守卫 cpp 常量防回退。native 守卫 51 项全绿；全量 Python
`2344 passed / 1 skipped`、前端 135 文件 0 失败、`pyflakes`/`ruff` 全绿。

### 五、后续

重新打包（含 v41 native DLL）真机复测；收尾日志 `record.av_drift` 应收敛到
音频排队列延迟量级（几百毫秒内）。

---

## 第 111 轮：录制日志完整性与收窄开关默认关闭（2026-12-25）

### 一、用户反馈与定位

开发反馈「录制出来的日志缺失」。核对开关链路后确认是**口径性丢失**而非偶发漏写：

- `core/prefs.py` 的 `rec_logcat_narrow` 默认 `True`，前端 `#rec-logcat-narrow` 默认勾选；
- `backend/controllers/record.py` 据此走 `-b main -b system -b crash` + 设备端 `*:I`：
  **V/D 级别**（应用自研调试日志多在 D）与 **events / radio / kernel** 缓冲
  （Activity/窗口/输入事件、Modem、驱动与内核日志）在设备侧即被丢弃，
  `_logcat_cmd` 把 `*:I` 当 `adb logcat` 尾部参数，USB 上根本没传，事后无法补回；
- 另有一处与开关无关的开头缺口：`_mf_record_start_locked` 等 `mf_capture.start_all`
  拿到首帧（真机 8~23s）后才启动 logcat，那段日志永远不在文件里。

### 二、修复

1. **默认全量、收窄改为显式 opt-in**：`core/prefs.py` 的 `rec_logcat_narrow`
   改为 `False`，`backend/controllers/record.py` 的 `logcat_narrow=None` 取
   `False`（`-b all` + 无设备端过滤 + 本机 `level_filter=None`）；
   只有显式 `logcat_narrow=True` 才走原收窄口径。
2. **界面醒目风险说明**：`#rec-logcat-narrow` 去掉 `checked`，标签改为
   「录制中收窄 logcat（省 USB / 减设备负担，会导致日志缺失）」并加琥珀色
   警示边 `.rec-narrow-opt`；`.rec-opts` 下方常驻 `#rec-narrow-warn`，
   明确列出会丢 `V / D` 与 `events / radio / kernel`、「事后无法补回」、
   以及「仅在车机被日志拖慢或画面断续时才建议勾选；反馈问题时请注明收窄口径」。
   开关 title 与录制页说明同步更新。
3. **覆盖录制开头的日志**：把 logcat 抓取提到 `mf_capture.start_all` 之前拉起
   （`-T 1` 只跟流、不回放历史缓冲，Popen 一次几乎不占 USB），抓到的
   `early_caps` 登记进 `_rec_session["logcat_captures"]`，无论全量或收窄都从
   点击「开始录屏」那一刻起覆盖。
4. **失败撤销不留孤儿**：`start_all` 返回失败或**直接抛异常**时，统一经
   `_abort_early_logcat_caps` 停抓取、等 worker 落盘并删除本次新建的 txt；
   后者尤其必要——异常发生在 `_rec_session` 赋值之前，外层
   `_cancel_half_started_rec` 看不到这批抓取。
5. **产物口径可自证**：全量抓取也在文件首行写 `[logcat]` 说明
   （「全部缓冲区 + 全级别，从点击开始录制时起跟流」）；收窄时仍写明具体丢弃范围。
   配合已有的 v41 音频时钟直驱、`_stop_logcat_captures` 等落盘、
   `_logcat_coverage_notes` 覆盖度告警，构成「音画同步 / logcat 完整 / 产物完整」闭环。

### 三、验证

新增 3 项后端回归（默认全量 + 抓取早于 `start_all` + 显式收窄；`start_all`
返回失败撤销抓取与 txt；`start_all` 抛异常撤销抓取与 txt），更新
`test_backend_record_mf_path.py` 的异常撤销模拟点（由 logcat 改为 overlay，
因 logcat 已提前至 `start_all` 之前）；前端更新 4 处旧「默认收窄」断言并新增
风险说明块与标签文案断言。全量 Python `2346 passed / 1 skipped`、
前端 135 文件 0 失败、`pyflakes` / `ruff` 全绿。

### 四、后续

若用户在真机开启全量后仍遇到车机明显变慢或画面断续，可显式勾选收窄开关降
USB 负载，并据实注明日志口径；后续可评估更细粒度的分级过滤方案（如仅保留
高噪声 tag 的级别压制），在不牺牲关键调试日志的前提下压低流量。

---

## 第 112 轮：单设备快捷操作新增「投屏」「重启设备」（2026-12-25）

### 一、需求

用户反馈截图中的单设备侧栏「快捷操作」只有 6 项（立即截图 / 录屏 / 文件 /
Logcat / 设备信息 / 无线调试），希望补上「投屏」与「重启设备」。

### 二、实现

1. `frontend/index.html`：`#side-ov-btns` 末尾追加
   `data-side-act="mirror"`（`data-icon="monitor"`）与
   `data-side-act="reboot"`（`data-icon="power"`），沿用两列栅格。
2. `frontend/js/app.js`：
   - `BTN_ICONS` 新增 `power` 电源图标；
   - `renderSideOverview()` 为两项补上启用条件（在线 + 勾选）与 title 提示；
   - 点击分发：「投屏」复用既有 `switchMainTab("tools") → switchToolTab("scrcpy")
     → els.toolScrcpy.click()`，与「立即截图」同一手感，且未装 scrcpy 时投屏页
     仍保留备用投屏入口；「重启设备」先经 `askConfirm({danger:true})` 二次确认
     （文案含设备型号/序列号、`adb reboot`、离线风险，录屏在途时追加自动续录说明），
     仅确认后调用 `api.run_custom("adb reboot")` 并播报状态。
   - 安全性：该侧栏仅在 `devices.length === 1` 时出现，且按钮在 `single.checked`
     为 false 时禁用，因此 `run_custom` 的自动 `-s <serial>` 注入只会命中这一台，
     不会波及多设备；二次确认避免误触导致设备离线。

### 三、验证

`tests/frontend/side_overview.test.cjs` 新增 [6] 段 9 项断言：按钮存在与图标注入、
投屏切 tab 并下发 `scrcpy_start`、重启先弹确认且未确认/取消均不下发命令、
确认后下发 `run_custom("adb reboot")`。定向 36 通过 / 0 失败；静态检查与前端
全量回归见提交记录。
