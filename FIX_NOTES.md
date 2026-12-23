# 修复说明

- **`adb shell auth` 明明 success 仍误报失败（最新一轮，第 99 轮，用户反馈）**：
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

## 历史归档（第 2–55 轮）

本文件自第 76 轮起改为「滚动窗口」：只保留最近 20 轮（当前第 56 轮起）的摘要与全文，
更早的轮次已整体归档，逐字保留、不改写，供以后开发查阅：

| 归档文件 | 覆盖范围 | 内容 |
|----------|----------|------|
| `docs/archive/FIX_NOTES-rounds-02-55.md` | 第 2–55 轮 + v35–v38 同源录制阶段 | 早期摘要条目 + 各轮全文（含轮次索引） |

归档与检索约定见 `docs/archive/README.md`。

---

# 第 56 轮（执行 adb 命令导致设备掉线：命令路径未持 adb I/O 锁 + root 切换宽限太短）

## 1. 用户现象与物证

用户原话：**「设备会掉线，我不执行 adb 命令的话它就一直在线，一执行就掉了」**。

`runtime-2026-12-15.log`（设备 `190D333158554304`，车机）：

```
11:37:45 启动；11:38:01 之后 4 分半钟完全安静（设备一直在线，轮询无声）
11:42:30 ⚠ 无法确认设备 … 当前是否 root（adb 未返回 id/whoami 输出），已按指令下发 `adb root`
11:42:30 ✗ 命令失败（退出码 1）：adb root
11:42:34 ⚠ device.absent  ← 4 秒后设备从 adb 列表消失
11:42:49 ⚠ device.gone    ← 15 秒默认宽限到点，设备卡被移除、勾选遗忘
```

## 2. 根因（两处，同一条链路）

### 2.1 命令下发没有挂 adb I/O 锁（这就是「一执行就掉」）

`DeviceManager.adb_io_lock` 的注释写得很清楚：「轮询（adb devices）与文件列表 /
**命令 shell** 等短命令不能同时压在一条 USB 链路上。部分车机 adbd 在
『shell + devices 并发』时会直接断链（现场：列目录期间每 5 秒一次轮询，随后
`error: closed` / 设备消失）」。

但实现上只有 `FileService` 通过 `io_lock=` 挂在锁上；**命令下发（`_execute` →
`_run_entries`）从来没有取过这把锁**。于是用户每执行一条 `adb shell` / `adb root`，
它就跑在一条正在被 5 秒轮询的 USB 链路上：空闲时只有轻量 `adb devices`（稳定），
一旦有设备命令，两者并发 → 车机 adbd 断链 → 设备消失。这也解释了日志里
`adb shell id -u` / `whoami` 两个探针**都拿不到任何输出**（那一刻链路已经被扯断）。

### 2.2 `adb root` / `adb unroot` 之后沿用 15 秒宽限

这两条命令必然重启设备端 adbd，设备从 `adb devices` 消失十几秒是必然的（车机还要
再等 USB 重枚举、system_server 就绪）。默认 `DEVICE_GONE_GRACE_S = 15s` 是给
「轮询抖动 / server 重启」用的，扛不住 adbd 重启：宽限一到设备卡就被判
「已断开（已移除）」，勾选记忆一起遗忘 —— 用户看到的就是「执行完 root 设备掉了」，
而且下次还得重新勾设备。

## 3. 改动

| 文件 | 改动 |
| --- | --- |
| `backend/controllers/commands.py` | `_execute` 在按设备下发前取 `self.devices.adb_io_lock` 包住整段 `_run_entries`（交互式 `adb shell` 在整段序列结束前持续持锁）；轮询侧 `acquire(timeout=0.3)` 拿不到就跳过本轮，命令本身不被拖慢。锁被文件传输 / 上一条命令占用时先推一条「设备 I/O 正忙，本条命令会在它结束后立即执行…」再排队，避免看起来像卡死。纯 PC 侧命令（无 serial）不占锁。 |
| `core/constants.py` | 新增 `ADB_RESTART_GRACE_S = 90.0`：`adb root` / `adb unroot` 之后的断开宽限。 |
| `core/devices.py` | `plan_devices(..., grace=None)`：按 serial 覆盖断开宽限，未登记的设备仍用 `DEVICE_GONE_GRACE_S`。 |
| `backend/device_service.py` | 新增 `DeviceManager.expect_adbd_restart(serial)`（登记延长宽限 + 运行日志 `device.expect_adbd_restart`）；`refresh` 把 `_grace` 传给 `plan_devices`，设备回到列表或按超宽限遗忘后自动清除登记。 |
| `backend/controllers/commands.py` | `_skip_root_switch` 在**放行** root 切换时登记预期重启，并在指令台先说明「会重启 adbd、设备可能短暂离线（已保留勾选，重连后自动恢复）」。 |

效果：

- 命令执行期间不再与轮询抢 USB 链路 → 「一执行 adb 命令就掉线」的触发条件消失；
- `adb root` 之后设备卡保持置灰「重连中」、勾选保留，adbd 重启完自动恢复，
  不再被报成「设备已断开（已移除）」；
- 延长宽限是一次性的：设备回到列表即刻回归 15 秒默认值，不长期放宽判定。

## 4. 验证

- 新增 8 条用例：`plan_devices` 按设备延长宽限、不泄漏到其它设备；
  `expect_adbd_restart` 让设备扛过 adbd 重启并保留勾选、回到列表后登记清除；
  设备命令执行期间轮询拿不到 `adb_io_lock`、纯 PC 命令不占锁；
  文件传输占用时的排队提示与「排队期间不抢先下发」；
  root 切换放行时登记预期重启并给出提示、重复切换被跳过时不登记。
- 全量 `pytest`：**2121 passed / 1 skipped**；`ruff check .` All checks passed。

## 5. 仍未做（明确记录）

- `自我审查`：截图 / 设备信息 / 应用列表等**其它**用户触发的短 adb 调用同样没挂这把
  锁。它们不像命令台那样被高频连点，本轮不动，避免把锁的持有时间拉长到影响轮询。
- `adb reconnect` 类主动恢复没有加：设备**不在** `adb devices` 列表里时它无从下手，
  而 `adb reconnect device` 会顺带重置其它设备。是否物理重连不归程序管。


---

# 第 57 轮（`adb root` 仍然掉线：探针超时把「已 root」误判成「无法确认」）

## 现象

新日志（14:07:44）：`无法确认设备 190D333158554304 当前是否 root（adb 未返回 id/whoami
输出）` → 下发 `adb root` → 退出码 1 → 14:07:45 `device.absent`。第 56 轮的 90 秒宽限
让设备卡以「短暂失联（保留勾选）」活了下来，但**设备还是掉了一次**；用户要的是别掉。

## 根因

`root_state` 单次探针 8 秒、一遇异常 `return None` 立刻放弃（连 `whoami` 与重试都不做）：

- 车机冷链接上第一次 `adb shell` 要等 adbd fork 出 shell，8 秒常常不够；
- 于是「已 root」被报成「无法确认」，`_skip_root_switch` 按旧策略「放行并说明」，
  下发了一条**本来完全没必要、却必然重启 adbd** 的 `adb root`；
- `adb root` 退出码 1 + 1 秒后设备消失，正是 adbd 被重启、adb 客户端当场掉连接的形态。

## 改动

| 文件 | 改动 |
| --- | --- |
| `core/rootguard.py` | 探针超时 8s → 15s（`_ROOT_PROBE_TIMEOUT_S`）；超时 / 异常后整体重试一轮（`_ROOT_PROBE_TRIES=2`，间隔 1s）；失败原因（超时 / rc / stderr）经 `log` 回调交给调用方写运行日志（`adb.root_probe_failed`）。 |
| `backend/controllers/commands.py` | 探测前先播「» 正在确认设备 X 的 root 状态…」；**状态未知时不再下发**，改为跳过 + toast/控制台说明 + 手动入口；「有进行中任务则拦」移到未知分支之前（状态未知也不许打断录屏）。 |

行为对比：

- 已 root 再点 `adb root`：探针（≤ 15s×2）确认已 root → 跳过，设备**不掉线**；
- 探针仍失败：跳过 + 明确提示，设备**不掉线**；确需切换去指令台手打（指令台不经过本保护）；
- 确实要切换（未 root → root）：照旧下发，提前登记 90 秒宽限并提示会短暂离线。

## 验证

- 新增 / 改写用例：超时后重试一轮；失败原因写进日志；未知时不下发并要求走手动入口；
  未知 + 录屏中仍拦。
- 全量 `pytest`：**2123 passed / 1 skipped**；`ruff check .` All checks passed。

## 待观察（下一轮的判据）

看 `adb.root_probe_failed` 的 detail：若是 `超时`，说明车机起 shell 就是慢（可再放宽或
改用一次「保活」`adb shell true` 预热）；若是 `rc=1 err='error: closed'` / `device
offline`，说明**开始执行命令的那一刻链路本身就是断的**，需要在命令下发前加一次活性
校验（如 `adb -s X get-state`），那才是下一刀。


---

# 第 58 轮（录屏音画不同步：音频时间轴先于视频起跑）

## 现象与物证

用户上报成片「音画不同步」，并怀疑与「四通道音频」有关。用 ffprobe 拆上传的
`record_..._p1.mp4`：

```
video: h264  558 帧  时长 25.846s   start_time 0.000
audio: aac   48kHz 2ch 1909 帧  时长 40.725s  start_time 0.006
```

音轨比画面长 **14.88s**，两者又都从 0 开始 —— 不是「慢慢漂移」，而是**整段固定错位
十几秒**：播放到 t 秒时，画面其实是 t+15 秒的内容。

## 根因

`MFCaptureSession.start()` 的顺序是「先 `session_create`（含音频时间轴基准），再
`_spawn_proc()` 拉 `adb exec-out screenrecord`」：

- native 的音频基准 = `session_create` 的时刻，而 WASAPI 麦克风在 `start_all` 里
  早就跑起来了；
- 视频 0 点 = 第一块 H264 到达的时刻（H264 ES 无内建时间戳，按到达时刻打点）。

screenrecord 从 spawn 到吐出第一帧要几秒，车机更久（推二进制、等 I 帧）。这段时间
的音频全被写进音轨，画面却从 0 起算 → 成片里音轨比画面长出一整个「启动耗时」，
全程错位。

关于「四通道」：与本次错位无关。音频走 Windows WASAPI（`adc_mic_start` 请求
48k/16bit/2ch，native 回读实际 mix format），四通道端点最多影响声道映射/音量，
不会凭空多出 15 秒；这轮的现象是时间轴问题，不是通道问题。

## 改动

| 文件 | 改动 |
| --- | --- |
| `backend/mf_capture_service.py` | `start()` 重排为 **spawn → 等首块 H264 → `session_create` → 放行写流**；读线程拿到首块后先等 `_handle_ready`（会话建好）再继续读，管道数据留内核缓冲，不丢帧不溢出；会话创建失败/首帧超时时放行读线程并关闭进程（`_close_proc` 必须在锁外调用 —— 它自己也要拿这把不可重入锁）；`start()` 仍同步报出「首块写入失败」，但续流耗尽这类流中断错误交给运行时失败路径。 |

效果：两条时间轴的 0 点落在同一刻（相差 < 1 帧），启动期的音频不再白录。

## 验证

- 新增用例 `test_session_create_happens_after_first_video_chunk`：断言调用顺序是
  spawn → create；两条既有用例按新顺序补齐假流（`session_create` 失败现在必须
  先有首块数据）。
- 全量 `pytest`：**2124 passed / 1 skipped**；`ruff` + `pyflakes` 全绿。

## 待观察

- 若成片仍有 **百毫秒级** 的唇音差，那是 WASAPI 采集与 screenrecord 首帧之间的
  正常抖动（一般在几十毫秒内），可在 native 侧按 `adc_session_stats` 的首帧时间戳
  做微调；本轮先把「秒级错位」这个主因去掉。
- 四通道端点若出现声道互换/单声道化，另开一轮查 WASAPI mix format → AAC 的映射。


---

# 第 59 轮（执行 bat：Input redirection is not supported）

## 现象

用户在某批处理控制台执行 `pkiagent_install_crt_v5.5.bat`，输出里出现：

```
wait for installing crt ......
ERROR: Input redirection is not supported, exiting the process immediately.
========= check install result =========
```

## 根因

那条报错来自**批处理里的 `timeout`**，不是我们发的命令：`timeout` / `choice` /
`pause` / `set /p` 都需要真正的控制台输入句柄，一旦 stdin 是管道就立刻打印这句话
并**返回 0 秒**。

而持久 PowerShell 会话正是用 `stdin=subprocess.PIPE` 建的
（`core/shell.py` 要向 stdin 写命令），子进程全部继承这根管道 —— 于是脚本里
「等几秒再查结果」的等待被整段跳过，紧接着的 check 自然可能读到还没生效的结果。

## 改动

| 文件 | 改动 |
| --- | --- |
| `core/shell.py` | 新增 `batch_command()`（识别「直接执行 .bat/.cmd」，含 `cmd /c x.bat`；带管道/分号的复合命令不接管）与 `run_batch()`：用 `cmd.exe /d /s /c` + **`CREATE_NEW_CONSOLE`** + `SW_HIDE` 独立执行，子进程拿到真控制台 stdin，stdout/stderr 仍接管道逐行回显；支持超时与停止（杀进程树）。 |
| `backend/controllers/commands.py` | `_run_entries` 命中批处理时改走 `run_batch`，按 cmd 退出码判成败，输出照常推进指令台；超时/停止报「执行中断」。 |
| `backend/controller.py` | 导出 `batch_command` / `run_batch`。 |

## 验证

- 新增用例：批处理识别的正/反例（管道、分号、`start`、仅提到文件名都不算）；
  `run_batch` 流式回显 + 退出码、停止即杀、超时即杀；自定义命令 `.bat` 不走会话、
  输出进指令台。
- 全量 `pytest`：**2142 passed / 1 skipped**；`ruff` + `pyflakes` 全绿。

## 说明

- 批处理里若有 `pause`，现在会真的停下来等按键（控制台是隐藏的，用户看不到提示）——
  这时命令会一直占着执行队列，直到超时或点停止。若用户希望 `pause` 直接跳过，
  下一轮可加「批处理静默模式」（把 `pause` 换成 `rem`）。

---

# 第 60 轮（命令弹窗「标签」字段上下间距过大）

## 现象

新建 / 编辑命令弹窗里，「标签」这一格从上到下依次是：`标签` 文字 → 输入框 →
建议下拉。用户截图里，文字与输入框之间、输入框与下拉之间各空出一大块（前者约
35px、后者约 53px），下拉还盖住了它下面的提示行与「命令（每行一条）」标题。

## 根因

`white-space` 是**继承属性**，而弹窗正文 `.modal-body` 为内容弹窗（日志 / 文本预览）
声明了 `white-space: pre-wrap`。这个值一路继承到「标签」输入框的包裹容器
`.cmd-label-combo`。该容器是 `display: block` 的块级盒子，里面 input 前后各有一段
HTML 缩进（换行 + 12 个空格）—— 在 `pre-wrap` 下，这些缩进不是可折叠空白，而是
**真实存在的空行**：

- 输入框上方：`<span class="cmd-label-combo">` 之后的换行 1 行 + 缩进空格 1 行 = 2 行
- 输入框下方：input 之后的换行 + 缩进 1 行，闭合 `</span>` 前的换行 + 缩进 1 行，
  再加块末残留 1 行 = 3 行

每行高 11px × 1.6 = 17.6px，于是容器被撑到 17.6×5 + 26 = 114px，而输入框本身只有
26px。绝对定位的下拉是 `top: calc(100% + 2px)`，`100%` 取的是这个被撑大的容器高度，
所以它落在输入框下方 53px 处，并把「标签」字段自己的提示行、下一个字段的标题一起
盖住（截图里提示行「消失」就是这个原因，不是没渲染）。

`.fld` 是 flex 列容器（空白文本节点会被忽略），所以「名称」「备注」等直接放 input /
textarea 的字段都正常，只有多套了一层块级容器的「标签」出问题。

## 改动

| 文件 | 改动 |
| --- | --- |
| `frontend/css/app.css` | `.cmd-label-combo` 增加 `white-space: normal`，显式切断从 `.modal-body` 继承的 `pre-wrap`；同时更正上一版注释里「基线空隙」的错误归因。 |
| `tests/frontend/cmd_label_suggest.test.cjs` | 新增 1 项回归断言：`.cmd-label-combo` 规则必须带 `white-space: normal`。 |

## 验证

- 用 headless Chromium 直接量修复前后（`file://` 打开 `frontend/index.html`，
  去掉弹窗 `hidden` 并展开下拉）：
  - 修复前：容器 114px、输入框 26px，输入框上留 35.2px / 下留 52.8px，下拉 top 偏移 114px；
  - 修复后：容器 26px（与输入框等高）、输入框上留 5px，下拉紧贴输入框下沿 2px。
- 前端 `cmd_label_suggest` 19 项全绿；`node run-all.cjs` 128 个测试文件 0 失败。
- 全量 `pytest`：2141 passed / 1 skipped。另有 1 条 scrcpy 关窗时序用例
  （`test_close_all_during_settle_terminates_spawning`）在全量并发跑时偶发失败、
  单独重跑通过，属既有的时序抖动，与本轮纯 CSS 改动无关。

## 说明

- 下拉展开时仍会盖住它下面的提示行 —— 浮层遮挡下方内容是下拉框的正常行为，
  收起即恢复；若希望展开时提示行让位，可后续让 JS 在显示下拉时临时隐藏该行。

---

# 第 61 轮（启动过慢：单文件改成「启动器 + 运行时载荷」两段式）

## 现象

双击到窗口出现要等很久。程序内部的启动分段日志看不到这段耗时 —— 因为它发生在
Python 第一行代码之前：PyInstaller onefile 每次启动都要把整包（50MB+ / 2000+
个文件）解压到 `%TEMP%\_MEIxxxx\`，退出再删掉，下次重来。

## 根因

单文件分发的**结构**决定的：onefile 的引导器先解包、再启动解释器。所以无论
程序内部怎么优化（不打 numpy、前端分步加载）都只能减小解压量，无法消掉解压本身。

## 改动

改成两段式，分发件仍然是**一个 exe**：

```
ADB设备指令台.exe = 启动器（launcher.py） + [运行时载荷 zip] + [footer 72B]
```

| 文件 | 改动 |
| --- | --- |
| `launcher.py`（新增） | 启动器：读 footer → 比对缓存 → 命中直接拉起缓存里的程序；未命中才解压。footer = 魔数 + 版本号 + 载荷偏移 + 载荷长度 + sha256，且校验「偏移+长度+footer 恰好等于文件大小」（拷贝不完整立刻判「包不完整」，不会拿错位字节当 zip 解）。 |
| `build.py` | 新增 `launcher` 模式（**默认**）：先把应用打成 onedir 载荷并压 zip（带 `payload.json` 清单），再打启动器 onefile，最后把载荷追到 exe 尾部。`--onefile` 保留为旧行为（排错对比用），`--onedir` 不变。新增 PyInstaller ≥ 6 的版本闸门。 |
| `core/constants.py` | `program_dir()` 支持环境变量 `ADCDC_PROGRAM_DIR`（启动器注入的「分发目录」）；`resource_path()` 改走它，可编辑资源仍优先取 exe 旁那份。 |
| `core/prefs.py` / `core/runtime_log.py` | `config.json` 与日志目录同步走 `program_dir()`：内层程序跑在缓存目录里，用户数据必须留在分发目录，否则换版本清缓存时配置/命令库会跟着消失。 |
| `main.py` | 崩溃日志落盘目录改用 `program_dir()`；两段式下跳过 MOTW（Zone.Identifier）清理 —— 载荷是启动器自己写盘的，本来就不带标记，2000+ 个文件白扫一遍纯属浪费启动时间。 |
| `.github/workflows/*.yml` | 构建命令 `--onefile` → `--launcher`。 |
| `requirements.txt` | `pyinstaller>=6.0,<7`（6.x 引导器才会「从文件尾部向前扫描」找自己的归档 cookie，允许尾部附加数据；5.x 按 EOF 定位，追加后 exe 起不来）。 |

## 缓存与版本策略

- 缓存目录：`%LOCALAPPDATA%\ADBDeviceCommander\runtime\<版本>-<载荷指纹前8位>\`
  （非 Windows 用 `$XDG_CACHE_HOME` / `~/.cache`），按用户隔离，不污染分发目录。
- 每次启动都读 footer 与缓存里的 `.payload.json` 比对：**版本号或载荷指纹任一
  不一致就重新解压** —— 同一版本号重新打包（只改前端）也会自动失效，不会拿旧
  解压结果冒充新包。
- 解压走「先解到 `.staging-*`，写完标记再整体改名」：中途失败（断电 / 杀毒中断）
  最多留下一个 staging 目录，绝不会把半个包当成可用缓存。
- 启动后清理其它版本缓存；被正在运行的实例占用（Windows 上 exe 是锁的）就跳过，
  下次启动再试，不影响本次启动。
- 缓存目录不可写（企业策略）→ 退回系统临时目录，慢一点但能用。

## 验证

- **端到端**（Linux + PyInstaller 6.22.3，用真实 onefile 启动器 + 假载荷）：
  - 首次运行：解压到缓存 → 拉起内层程序，参数与退出码原样透传，
    `ADCDC_PROGRAM_DIR` = 启动器所在目录；
  - 第二次运行：**把 exe 尾部的载荷整段抹成垃圾**仍能正常启动（证明走的是缓存
    命中，根本没读载荷）；
  - 改版本号后再跑：新建 `<新版本>-<指纹>` 目录，旧版本目录被自动清理。
- 新增 `tests/test_launcher.py`（18 项）：footer 往返 / 截断 / 改写自检、首次解压
  与复用、版本变更与「同版本新载荷」失效、缓存缺主程序自愈、坏载荷不留残骸、
  旧版本清理、`ADCDC_PROGRAM_DIR` 对 `program_dir()` / `prefs_path()` / 日志目录
  的生效，以及 build.py 两段式参数与发布前 footer 自检。
- 全量 `pytest`：**2160 passed / 1 skipped**；`ruff` + `pyflakes` 全绿；
  前端 `node run-all.cjs` 128 个测试文件全通过。

## 说明

- 首次运行仍要解一次包（与旧版每次启动的开销相当），之后每次启动只剩「启动器
  自身的小解压 + 读两个小文件 + 拉起进程」。
- 缓存目录里是 onedir 形态（不压缩），比 exe 大，属预期：只保留当前版本。
- 排查「是不是启动器这层引入的问题」时用 `python build.py --onefile`，产物与
  上一版结构完全一致。

---

# 第 62 轮（接第二台设备后，执行命令原设备掉线）

## 现象

车机单独连着时一切正常；再接一台设备后，一执行命令（尤其带 `adb root` 的操作），
车机就从设备列表消失几十秒，回来时**勾选也没了**（被判「已断开（已移除）」）。

## 现场日志（runtime-2026-12-16）

```
10:13:25 检测到新设备: 2bacb535
10:13:40 device.expect_adbd_restart | serial=2bacb535 grace_s=90.0
10:13:46 ✓ 完成                       ← 对该设备下发 adb root，adbd 重启
10:13:51 device.absent | serial=190D333158554304   ← 另一台（车机）消失
10:14:06 device.gone   | serial=190D333158554304   ← 15 秒默认宽限到，判「已移除」
10:14:47 检测到新设备: 190D333158554304            ← 56 秒后才回来
10:15:08 device.absent / 10:18:20 device.absent    ← 之后又抖了两次
```

## 根因

两条叠加：

1. **物理层**：`adb root` 重启的是**目标设备**的 adbd；adbd 一重启，Windows 侧就要
   重枚举该 USB 设备。两台设备挂在同一个控制器 / 集线器上时，这次重枚举会把另一
   台（尤其车机这类 USB 栈恢复很慢的设备）一起带下去，回来往往要几十秒。
   这不是本程序能"阻止"的 —— 它发生在 adb 与 USB 驱动之间。
2. **判定层（本程序的锅）**：`expect_adbd_restart` 只给**被重启的那台**登记 90 秒
   宽限，兄弟设备仍按默认 15 秒判定。于是车机消失 15 秒就被判「已断开（已移除）」，
   连同勾选一起遗忘 —— 用户看到的就是「执行了一条命令，另一台设备掉线了」。

## 改动

| 文件 | 改动 |
| --- | --- |
| `backend/device_service.py` | `expect_adbd_restart(serial)` 除目标设备外，还给**当前在列表里的其它设备**登记一个「兄弟宽限」时间窗（`self._sibling_until`，截止时刻 = 现在 + `ADB_RESTART_GRACE_S`）。`refresh()` 每轮把窗口内未过期的设备并入 `plan_devices(grace=...)`，过期即丢弃 —— 它们消失时按 90 秒宽限算，卡片保留、勾选不丢；超窗后再掉线仍按默认 15 秒判定，不会长期放宽。 |
| `backend/controllers/commands.py` | 放行 root 切换时，若还有别的设备在线，命令输出区多一句「同一 USB 总线上的其它设备（…）也可能跟着短暂失联」。 |

## 验证

- 新增 2 条单测：兄弟设备在窗口内消失 → `gone` 为空、卡片状态 `reconnecting`、
  勾选保留；窗口过后再消失 → 正常判 `gone`，窗口条目被清掉。
- 全量 `pytest`：**2162 passed / 1 skipped**；`ruff` + `pyflakes` 全绿。

## 说明（给用户的处置建议）

- 这是 USB 链路层面的连带掉线，程序能做的是「别把它当成真断开、别忘掉勾选」，
  以及把话说明白。
- 若车机对这类扰动特别敏感：把两台设备插在**不同 USB 控制器**（机箱前后置口通常
  分属不同控制器）或**带独立供电的 Hub** 上，能显著减少互相牵连。
- 已经在 root 状态下重复执行 `adb root` 仍会被跳过（第 51 轮的保护），不需要靠
  「再点一次」确认。

## 附：CI 偶发失败一并修掉（Monkey 报告读到空文件）

`test_worker_auto_writes_report_into_log_dir` 在 CI 上偶发失败（本地 5 次复现 1 次）：
报告由 worker 异步写，测试在 `done` 置位后立刻读，恰好撞上「文件已创建、内容还没
写进去」的瞬间，读到空字符串。

- `backend/controllers/monkey.py`：报告改成**先写 `.tmp` 再原子改名**（
  `_write_text_atomic`），读者要么看不到文件、要么看到完整内容；顺带解决「界面里
  快速点开正在生成的报告是空白页」。
- 测试：`_wait_file_text()` 等待内容出现（上限 2 秒），不再抢跑。
- 本地连跑 6 次全绿。

---

# 第 63 轮（两段式打包回退为可选：体积 +8MB、现场双击无反应）

## 现象

用户拿到第 61 轮的包后反馈两点：

1. 单文件 exe 从 14.6MB 涨到 22.5MB；
2. 双击**没有任何反应**，也没有生成程序日志。

## 体积为什么涨

22.5MB = 启动器自身约 7.9MB（PyInstaller onefile 的 Python 运行时）+ 运行时载荷
14.6MB。载荷就是原来那个 exe 的内容，所以**净增约 8MB**，全部是最小可运行所需的
Python 运行时，压不下去（除非把启动器换成原生程序，那是另一个工程量）。

## 为什么双击没反应、还没日志

启动器是 windowed 程序（没有控制台），只要它**在拉起内层程序之前**就失败，用户看到
的就是「双击无反应 + 没有程序日志」—— 程序日志是内层程序启动后才写的。

在 Linux 上用真实 onefile 启动器 + 真实的 PyInstaller onedir 内层程序做了对照验证：
首次解压、二次命中缓存、参数与退出码透传、内层 `sys._MEIPASS` 指向缓存目录，全部正常
（还排除了「内层继承 `_PYI_ARCHIVE_FILE` 等环境变量会串味」这个猜想 —— 内核会覆盖）。
所以逻辑本身没问题，最可能是**运行环境拦截**：exe 尾部挂着 14.6MB 不透明数据、还要
把内层 exe 释放到 `%LOCALAPPDATA%` 再执行，这正是企业 EDR / 杀软最敏感的动作，且
用户机器上有 `UniAccessAgent`（联软终端安全）。这类拦截通常是静默的：不弹窗、不留日志。

## 改动

| 文件 | 改动 |
| --- | --- |
| `build.py` | 默认模式**回退为 `onefile`**（14.6MB、现场已验证可跑的形态）；两段式改名为 `onefile-launcher`，只能通过 `--launcher` / `--mode onefile-launcher` 显式选择。 |
| `.github/workflows/*.yml` | 构建命令回退为 `--onefile`。 |
| `launcher.py` | 新增 `_log()`：每一步（启动、footer 校验、缓存命中/解压、拉起、退出码、异常）都写一行到 exe 同目录的 `launcher.log`（不可写则退回 `%TEMP%\ADBDeviceCommander_launcher.log`，超过 256KB 自动清空）。这样下次再试 `--launcher`，即使双击无反应也能一次看到卡在哪一步。 |
| `README.md` / 本文件 | 说明体积构成、暂不设为默认的原因、以及 `launcher.log` 的位置。 |

## 验证

- 全量 `pytest` 通过（默认模式断言改为 `onefile`，另加 `--launcher` 走两段式的用例）。
- Linux 端到端：onefile 启动器 + onedir 内层程序，首次解压 / 二次命中 / 退出码透传均正常。

## 后续（若还想拿回启动速度）

1. 先用 `python build.py --launcher` 打一版，双击后把 `launcher.log` 发回 —— 如果日志
   里停在「启动器启动」之后就没了，基本可以确认是 EDR 拦截（而不是我们的逻辑）。
2. 若确认被拦，换形态：**不分发单个 exe，而是 exe + `runtime.zip` 两个文件**（不做
   尾部附加、不自释放 exe，改成从 zip 直接解到缓存），同时对 `runtime.zip` 走
   「首次运行提示 + 手动解压」的路径，避开 EDR 对自释放行为的判定。
3. 或者在允许的机器上把 `%LOCALAPPDATA%\ADBDeviceCommander` 加入白名单。

---

# 第 64 轮（按运行日志砍启动白工：MOTW 空扫、更新检查双重超时）

## 日志读数（runtime-2026-12-16 17:38，本机实测）

| 阶段 | 耗时 | 说明 |
| --- | --- | --- |
| 进程创建 → Python（onefile 解压） | 2.76s | 结构性的，暂无法省 |
| `motw_cleared 78 binaries` | **0.578s** | 纯白工，见下 |
| window_created | 1.22s | — |
| → window_shown | **2.23s** | WebView2 环境创建 |
| → dom_loaded | **3.46s** | 前端加载 |
| 后台更新检查 | 10s + 10s | 两个源各超时，各打 30 行 traceback |

## 改动

| 文件 | 改动 |
| --- | --- |
| `main.py` | 单文件模式**整轮跳过 MOTW 清理**。onefile 的 `_MEIPASS` 是每次新建的临时目录，里面的文件是引导器当场写的，根本不可能带 Zone.Identifier —— 原来还要逐个 `DeleteFile(…:Zone.Identifier)` 扫 78 个二进制（0.578s，占进程内启动的五分之一）。判据仍是「`_MEIPASS` 是否在 exe 同目录之下」：目录模式才扫。 |
| `core/update.py` | ① 连不上时**不再换下一个源重试**（换域名走的是同一条网线，只是又等满一个超时：现场白等 10 秒）；② 网络异常从 `error`+traceback 降为**一行 INFO**（离线/内网是常态，不是故障，日志里那 60 行堆栈把有用信息全盖住了）。错误文案补上「网络不可达，已跳过其余 N 个更新源」。 |

## 验证

- 新增/更新单测：单文件模式 `_motw_cleanup_dirs()` 返回空；网络不可达只试第一个源、
  只记一行 INFO（不写 error、不带 traceback）。
- 全量 `pytest` 通过；`ruff` 全绿。

## 还能继续压的（需要下一轮实测数据，不宜拍脑袋改）

1. **`window_created → window_shown` 2.23s**：WebView2 首次创建环境（含用户数据目录、
   GPU 进程）。可试 `--disable-gpu`？不行，界面会降级。更现实的是把
   `webview.start()` 之后的「等 DOM」和「等 boot」拆开测，确认这段是 WebView2 自身
   还是我们注入的 JS。
2. **`window_shown → dom_loaded` 3.46s**：本地文件不该这么久。下一步要在前端打点
   （`performance.getEntriesByType('resource')`）看是 app.js 解析、还是字体/图片
   阻塞，再决定是拆包还是延迟加载。
3. **`boot.session_ok` 2.14s**：首屏之后才跑，但决定「设备列表多久出现」。下一步看
   `boot()` 里 adb devices / prefs / 指令库各占多少。

---

# 第 65 轮（更新检查：只在程序跑起来之后、按开关在后台异步做）

## 要求

「更新检查应当放置在程序运行起来之后，在后台异步的去检查（开启了检查更新开关的话）」

## 原来的问题

1. 是否启动检查循环在**控制器构造时**就由 `auto_update` 定格了 —— 用户在设置里
   中途打开「自动检查更新」不会生效，必须重启程序；关掉虽然会让 `update_check()`
   返回 disabled，但循环仍按 12 小时的长睡在跑，行为不自洽。
2. 首查固定延迟 8 秒、从 boot() 开始算，正好压在首屏渲染与设备首刷上；现场日志里
   两个更新源各等 10 秒超时，还会各打 30 行 traceback 到运行日志。

## 改动

| 文件 | 改动 |
| --- | --- |
| `backend/controllers/base.py` | 循环改成**常驻**后台线程（不再由构造时的开关决定起不起），开关交给循环自己每轮读 —— 打开立即生效、关闭即静默，都不需要重启。 |
| `backend/controllers/update.py` | `_update_loop` 重写：首查延迟改用 `FIRST_CHECK_DELAY_S`（从 boot() 返回、窗口已出现算起 20 秒）；每轮先判开关，关着就按 `DISABLED_POLL_S`（60 秒）短睡复查，不占用 12 小时的长睡；「剩余时间取不到正数」时也退回短睡，避免时间戳为 0 时忙循环。新增 `_auto_update_enabled()`（读不到配置按开处理）。 |
| `core/update.py` | 新增常量 `FIRST_CHECK_DELAY_S = 20`、`DISABLED_POLL_S = 60`，各自写明为什么是这个值。 |

## 验证

- 新增 3 条单测：首查等满 `FIRST_CHECK_DELAY_S`；开关关着一个请求都不发；
  中途打开开关**无需重启**下一轮就真的去查。
- 全量 `pytest` **2168 passed / 1 skipped**；`ruff` 全绿。

---

# 第 66 轮（启动三条待查项：先补打点，再按数据改）

## 背景

上一轮日志里三处占时不明：`window_created → window_shown` 2.23s、
`window_shown → dom_loaded` 3.46s、`boot.session_ok` 2.14s。只有总时长时改哪
一处全靠猜，所以这一轮先把这三段都拆成可读的分段，下一份日志就能直接指认。

## 新增打点（只写日志，不改变启动流程）

| 位置 | 新增 | 回答什么问题 |
| --- | --- | --- |
| `main.py` | `webview_start` mark（`webview.start()` 之前） | `window_created → window_shown` 到底是 WebView2 引擎启动，还是我们自己的 `_theme_window` 占的 |
| `main.py` `_probe_frontend_bridge` | `perf` 字段：navigation 的 domInteractive / dcl / load + resource 里耗时前 8 项（脚本 / 样式 / 字体逐条给出 startTime 与 duration） | `window_shown → dom_loaded` 3.46s 花在哪份文件上：`app.js` 解析、`app.css`、还是字体 @font-face 阻塞 |
| `backend/controllers/base.py` | `boot.commands_loaded`（带命令条数） | `boot.session_ok 2.14s` 里「读命令库（JSON 解析 / 去重）」与「起 PowerShell 进程」各占多少 |

用法：出问题后看运行日志里的 `boot.mark tag=...`、`boot.bridge_probe`（含
`perf`）与 `boot.commands_loaded`，三段一一对上即可。

## 顺带修的测试抖动

`test_apk_shutdown_kills_running_install` 在全量跑时偶发失败（单跑必过）：`shutdown()`
的 kill 可能由收尾线程完成，主线程立刻断言抢跑。改为轮询等待（`_wait`）。

## 验证

全量 `pytest` 2168 passed / 1 skipped；`ruff` 全绿。

---

# 第 67 轮（上传大文件时点 tab 卡死：191MB base64 过桥）

## 现场（另一台机器，上传文件-点击顶部的tab之后-界面卡死-runtime-.log）

```
11:33:26 api.call | method=file_upload_data args=NVLNYXC6AQPJKZJB cea1.4-skinshop.apk
                       UEsDBAAA…<截断 191527724 字符> /vendor/priv-app/… ms=54566.3
11:33:26 frontend.report | message=callApi failed error=请求超时（15s）
11:33:28 api.call | method=save_settings ms=1643.9     ← 连保存设置都变慢
```

## 根因

浏览器不给网页真实文件路径，所以拖拽上传只能把整个文件读成 base64 再整串发给后端
（`file_upload_data`）。一个 140MB 的 APK → **191527724 字符**的字符串，这一次
JSON 序列化 + 跨桥传参就把 **WebView 的 JS 线程独占 54.5 秒** —— 期间点顶部 tab、
点任何按钮都没反应，用户看到的就是「卡死」；顺带把 15s 的 `callApi` 超时也踩爆，
界面还会报一次假失败。

## 改动

| 文件 | 改动 |
| --- | --- |
| `frontend/js/app.js` | 拖拽上传前先看 `task.size`：超过 9MB（≈12MB base64）**不读文件、不拼串**，直接标该项失败并提示「请点『上传』按钮，用本地文件选择直接推送」。 |
| `backend/controllers/file.py` | `file_upload_data` 兜底：`len(b64) > 12MB` 直接 `ValueError`，请求根本不会进 worker（老前端 / 脚本直接调 API 也拖不死界面）。文案指向上传按钮。 |

「上传」按钮走的是 `file_upload_pick` / `file_upload_path`：后端拿到**真实路径**后
自己读文件推 `adb push`，字节从不进 WebView —— 大文件本来就有正确的通道，只是
拖拽这条捷径没有限流。

## 验证

- 新增单测：超大 base64 在过桥前就被拒，且错误文案指向「上传」按钮。
- 全量 `pytest` 2169 passed / 1 skipped；`ruff` 全绿。

## 后续（建议下一轮）

拖拽上传大文件要真正可用，得改成**分片上传**：前端按 4MB 切片逐个调
`file_upload_chunk(task_id, 序号, 片)`，后端落到临时文件、集齐后一次 push。
每次过桥只有几 MB，JS 线程不会被独占，配合现有 task_id 进度条即可无缝替换。

---

# 第 68 轮（启动打点第一份数据：3.46s 不在资源加载）

## 新日志读数（runtime-2026-12-17，session f06138a4）

| 打点 | 值 | 结论 |
| --- | --- | --- |
| `process_age` | 3.65s | onefile 解压（结构性） |
| `motw_cleared` | **不存在** | 第 64 轮的修复生效（原来 0.578s） |
| `webview_start` → `window_shown` | 0.834 → 2.804 = **1.97s** | WebView2 引擎启动 |
| `window_shown` → `dom_loaded` | 2.804 → 6.995 = **4.19s** | 见下 |
| 前端 `perf` | `domInteractive 651ms / dcl 652ms / load 920ms` | **页面本身 0.92 秒就好了** |
| `boot.commands_loaded` | 10.2ms / 117 条 | 命令库不是瓶颈 |
| `boot.session_ok` | 2149ms | 起 PowerShell 会话 |
| `update.fetch_failed` | 一行 INFO | 第 64/65 轮生效（原来 60 行堆栈） |

**关键结论**：页面在 920ms 就 `load` 完了，但 `boot.begin` 一直到第 7 秒才被调用 ——
也就是说「window_shown → dom_loaded 4.19s」里绝大部分**不是资源加载**，而是前端
在页面就绪之后又等了约 3 秒才去调 `boot()`。下一轮只需查这段等待（`pywebviewready`
派发时机 / 前端的重试定时器），不用动打包，也不用拆 JS。

## 补充（第 67 轮回退说明）

上一条「按文件大小拦下拖拽上传」的做法**已回退**：仓库里 `DROP_MAX_FILE_SIZE`
（200MB）与 `tests/frontend/file_upload_drop_large.test.cjs` 明确锁定「一百多 MB 的
APK 仍要能拖拽上传」——那是上一轮根据另一位用户（414MB 压缩包）反馈刻意放开的上限。
直接把阈值压到 9MB 会和这条需求正面冲突（CI 前端单测当场变红）。

所以卡死这件事的正确修法是**分片上传**，而不是降上限：

1. 前端按 4MB 切片（`file.slice(a,b).arrayBuffer()`），逐片转 base64 调新接口
   `file_upload_chunk(serial, name, remote, task_id, index, total, b64)`，
   每片只有几 MB，JS 线程不会被独占，界面全程可点；
2. 后端把各片追加到 `%TEMP%\adc_up_<task_id>.part`，最后一片到齐后复用现有的
   `file_upload_path` 走「按路径 adb push」，不再经过 base64 整串；
3. 现有 `task_id` 进度条直接按「已发送字节 / 总字节」驱动，交互不变；
4. 需要同步改 `file_upload_drop_large.test.cjs`（它现在断言的是整串过桥）。

---

# 第 69 轮（点 tab 卡死：拖拽上传改分片过桥）

## 现场（runtime-2026-12-17，另一位用户）

「上传文件期间，点击顶部 tab 之后，界面卡死」。日志里的两条硬证据：

```
file_upload_data  b64=191527724 字符   ms=54566
callApi failed      error=请求超时（15s）
```

140MB 的 APK 被 `FileReader.readAsDataURL` 整串转成 base64，再作为一个 JSON 字段
经 js_api 桥交给 Python。**序列化这一趟发生在 JS 线程上**，54.5 秒里 WebView 的
主线程完全被占住 —— 点击事件、tab 切换、`take_events` 轮询都排在后面，用户看到的
就是「点了没反应」。同一时刻前端的 `callApi` 15 秒超时也已到点，队列里还会多出
一条其实没失败的红色记录。

第 67 轮曾按文件大小（>9MB）拦下这条通道，但仓库里 `DROP_MAX_FILE_SIZE = 200MB`
与 `tests/frontend/file_upload_drop_large.test.cjs` 明确要求「一百多 MB 的 APK 仍要
能拖拽上传」（那是上一位用户 414MB 压缩包反馈后刻意放开的上限）。两者正面冲突，
该做法已回退（commit 64e8a81）—— 正确修法是**让这条通道本身不再独占线程**。

## 改法：分片过桥，最后一片才 push

| 文件 | 改动 |
| --- | --- |
| `frontend/js/app.js` | `submitUpload` 不再一次 `readAsDataURL(整个文件)`：按 `UPLOAD_CHUNK_SIZE`（4MB）切片，逐片读 base64、逐片调 `api.file_upload_chunk(...)`，每片只占用十几毫秒。进度条前 30%（`UPLOAD_STAGING_PCT`）对应「分片送进后端」，push 的真实百分比映射到 30%~100%，真正开始推时进度条不会从 100% 掉回 0%。 |
| `backend/controllers/file.py` | 新增 `file_upload_chunk(serial, name, remote, task_id, index, total, b64)`：校验序号 → 追加写 `%TEMP%/adc_up_<task_id>_<hash>.part` → 中间片返回 `next`；最后一片复用 `_do_file_upload_path` 走「按路径 adb push」，中转文件由新增的 `cleanup` 参数在推送收尾（含取消/失败）时删除。 |
| `backend/file_service.py` | 新增 `clear_cancel(task_id)`：分片上传的首片清掉上一轮的取消标记 —— 否则队列项点「重试」（同一个 task_id）会被自己上一轮的取消一直拒掉。 |

几个容易漏的细节：

- **首片截断重建**（`"wb"` 而非 `"ab"`）：失败重试用的是同一个 task_id，追加写会把
  上一轮半成品接在新内容前面，最后推上去的是一个「两段拼接」的文件。
- **取消**：`file_transfer_cancel` 记下 task_id 后，后续分片直接返回 `cancelled` 并
  删掉半成品；前端据此把队列项转「已取消」，不再空转送字节。
- **失败不能静默**：`file_upload_chunk` 返回 `ok=False` 的每一条路径，前端
  `submitUpload` 都会标失败并显示原因（`test_backend_silent_failures` 的豁免名单里
  写明了这一层分工）。
- `file_upload_data`（整串 base64 那次）**保留**给自动化脚本 / 老调用方，前端不再
  使用它。

## 验证

- 后端新增 6 条用例：分片按序拼回原内容且只 push 一次、推完/推失败都删中转文件、
  首片截断（重试不接旧内容）、非法序号/非法 base64/空 task_id 被拒且不留半成品、
  取消后不收片且同 task_id 可重试。
- 前端用例同步改造：`file_upload_drop_large`（分片通道 + 200MB 上限仍放行）、
  `file_upload_queue`（分片序号/总数、push 百分比映射、重试复用同一个 File）、
  `file_upload_read_failure`、`loading_states`。
- 全量 `pytest` 2173 passed / 1 skipped；前端 `node run-all.cjs` 全绿；`ruff` 与
  `pyflakes` 均无告警。

## 后续

启动那 3 秒仍未处理：第 68 轮已确认「页面 0.92s 就 load 完，boot() 却在第 7 秒才
被调用」，下一轮查前端在 `load` 之后为何还等约 3 秒（`pywebviewready` 派发时机 /
重试定时器）。

---

# 第 70 轮（车机重启 / 重日志导致「录制失效」）

## 现场（另一位用户，车机 + 满缓冲日志 + 录制期间重启）

```
[15:09:28] ⏹ 正在停止录屏并收尾（停止设备端 → 拉取视频 → 打包），请稍候…
[15:09:29] 设备 994… 的 logcat 抓取被意外中断（设备仍在线），正在第 1 次自动重连…
[15:09:29] ⚠ Logcat 抓取结束，文件存在时间缺口…
[15:09:30] ✓ 994… 带声视频已保存: …_p1.mp4
[15:09:30] ⚠ 994… 的配套 logcat 在录制期间中断过…
```

用户的描述是「因为日志的原因，**经常性**录制会失效」，而且他要做的验证场景是
**录制期间重启车机**。日志本身只说明了 logcat 有中断（这条链路早就会自动重连并
标时间缺口），真正把整场录制弄没的是画面那一路。

## 根因

1. **续流不带退避、也不看设备状态**（`MFCaptureSession._read_loop`）：流读到 EOF
   就立刻 `_spawn_proc()`，每次都 `restarts += 1`。车机重启的二三十秒里，每次拉起的
   `adb exec-out screenrecord` 都立刻退出（设备 offline），20 次额度在**一两秒内**
   烧光 → `_error = "已续流 20 次后仍中断，停止录制"` → `failed` → controller 自动
   收尾。**重启 100% 让录制提前结束**，这就是「录制失效」。
2. **重日志场景同样会烧额度**：`adb logcat -b all` 与 H.264 流共用一条 USB。带宽被
   日志拉满时画面流一分钟断好几次，每次断都算一次续流 —— 二十分钟左右额度耗尽，
   录制同样被判死。用户说的「因为日志的原因」即此。
3. **重启超过 15 秒宽限就被强停**：`_reap_gone_tools` 里判断「这台设备是不是在等
   重启」只查旧 `VideoRecorder.reboot_wait_serials()`；v36 起画面全走 `mf_capture`，
   那边永远返回空 → 重启中的车机在设备列表里消失满 15 秒后，MF 会话被当成
   「已移除设备的孤儿」强停，整场录制结束。
4. **全程没有任何播报**：画面卡住时界面不响，用户既不知道在等重启，也不知道录到
   哪儿了；收尾也不提「掉线过、缺了多久」，回放时看到画面跳变只会以为录坏了。

## 改法

| 文件 | 改动 |
| --- | --- |
| `backend/mf_capture_service.py` | EOF 后先 `device_present()` 分档：**设备不在** → 进入等待窗口（`REC_REBOOT_WAIT_S`=300s，复用既有常量），**不占**续流次数，回来就继续往同一个 SinkWriter 写；**设备在线** → 再分「录到过东西」（短暂断续，计数）与「拉起却零画面」（独立额度 `MF_QUICK_FAIL_MAX=40` + 1s→8s 退避）；录满 `MF_HEALTHY_SEG_S`(60s) 才断的段落不计额度。新增 `reboot_wait` / 一次性 `take_reboot_wait_note()` / `take_resumed_note()`、`error`，服务侧新增 `reboot_wait_serials()`、`reboot_wait_notes()`、`resumed_serials()`、`failed_reasons()`。 |
| `backend/controllers/autorefresh.py` | 新增 `_rec_flag_list()`：分段滚动 / 等待重启 / 已恢复三类 one-shot 标记**同时**从 `video` 与 `mf_capture` 取，MF 侧的事件不再被漏掉；`_reap_gone_tools` 的「等重启」豁免也加上 MF 会话；自动收尾的提示带上 MF 会话的失败原因（「重连窗口内未恢复」而不是笼统的「意外中断」）。 |
| `backend/controllers/record.py` | 收尾时先快照 `mf_capture.stats()`（`stop_all()` 会清空会话表），逐台播报「录制期间设备掉线 / 重启 N 次，画面缺失约 X 分 Y 秒（缺失时段没有画面，其余正常可播）」。 |

几个刻意的取舍：

- **等待窗口内不重拉 adb**：重启期间每 3 秒探一次 `get-state`，比不停拉起
  screenrecord 更省、也不会把「设备不在」误记成「录屏崩溃」。
- **按「读到的字节」判有没有录到东西**：一条 NAL 会留在 `NalBuffer` 里等下一个
  起始码，进程 EOF 时它还没落盘，按写入量算会把「录到了」误判成「什么都没录」。
- **取消仍即时生效**：等待用的是 `_stop.wait(3)`，用户点「停止」立刻收尾，不会干等
  300 秒；`stop_all()` 后视频照常 finalize / 打包。
- 只有「拉起却零画面」才退避等待，正常 180s 续流仍立刻接上，画面不留额外空档。

## 验证

- 新增 5 条用例：重启期间等待不烧续流额度、窗口耗尽时明确报错（并进入自动收尾
  通道）、零画面空转有独立额度且会收手、健康段落不消耗额度、收尾按设备播报
  掉线次数与缺失时长；控制器侧新增 2 条（MF 等待/恢复要播报、等重启的 MF 会话
  不被强停）。
- 既有 MF 测试同步补上 `device_present` 替身（续流判定现在会探设备状态），并把
  「秒退循环上限」的断言改到新的两档额度上。
- 全量 `pytest` 2180 passed / 1 skipped，`ruff`、`pyflakes` 干净；本轮不动前端。

## 后续

- 启动那 3 秒仍未处理（第 68 轮结论：页面 0.92s 就 load 完，`boot()` 到第 7 秒才
  被调用）。
- 带宽层面还能再省一档：录屏 + 全缓冲 logcat 并行时，建议录制场景只抓必要
  buffer（`-b main -b crash`）并限制级别；要不要做成「录制时自动收窄 logcat」的
  开关，等这一版（重启续录）在现场验证过再定。

---

# 第 71 轮（后段音画不同步 / 录制期间收窄 logcat）

## 一、后段音画不同步

### 现场（用户上传的成片 `record_2bacb535_20261217_131751_p1.mp4`）

```
视频 h264 1920x1080 3220 帧 时长 97.515s（平均 33.02fps）
音频 aac  48000Hz 双声道 4196 包 时长 89.525s
关键帧 0 / 20.22 / 39.22 / 57.09 / 74.44 / 91.51
每秒帧数（按时间轴）：27 27 27 … 35 35 36
```

两条结论：
* **视频时间轴比音频长 8 秒**（97.5 vs 89.5）。时间轴被拉长 = 同一段画面被摊到更
  长的播放时间里 → 播放位置越靠后，画面内容越「旧」，听感上就是**音频越来越早**，
  与用户描述完全一致。
* 每秒帧数从 27 一路爬到 36，说明 frame duration 一路从 ~37ms 被校准回 27.8ms
  （= 89.5s/3220 帧）。**校准是对的，但只管速度、不管位置**。

### 根因（`native/adc_mf_sink.cpp` 的 v15/v16 校准）

`push_sample` 里视频时间戳是**帧长累加**：

```
observed = sync_audio_hns_ / video_frame_count_   // 音频实测平均帧长
video_frame_dur_hns_ += clamp_step(observed - video_frame_dur_hns_)
rel_ts = video_ts_hns_; video_ts_hns_ += video_frame_dur_hns_;
```

只要某段时间**帧到得比音频慢**（录制开始那一刻同时抓 `-b all` 历史日志、USB 被
打满、设备卡顿、续流空档），`sync_audio_hns_` 长得比 `video_frame_count_` 快，
`observed` 被抬高 → 帧长变大 → 时间轴被**拉长**。等链路恢复，帧长再慢慢校回去，
可是**已经多走的时长没有任何机制收回**：`video_ts_hns_` 是积分，只能往后加，不能
往回减。于是偏差单向累积、永久留在成片里。

这条路线的关键在于：视频时间轴不该只跟音频「同速」，还必须在**位置上**盯住音频
时钟；而且用来当标尺的音频时长每 200ms 才增长一次，直接拿它做目标会一步一台阶。

### 改法（native v39）

1. **连续音频时钟**：`last_drain_qpc_` 记下每次排空的时刻，
   `audio_ref = sync_audio_hns_ + (now - last_drain_qpc_)` —— 与音频同一时基、又没有
   200ms 台阶（外推误差只有一个排空间隔内的采集延迟，是常量偏移、不累积）。
2. **绝对位置回拉**：每帧算一次 `ahead = video_ts_hns_ - audio_ref`，把偏差按约
   25 帧吃掉（`fix = ahead / 25`），单帧最多改名义帧长的 1/3，再钳到
   `[0.7, 1.4]×名义帧长` —— 相邻 sample 仍严格递增，不会重叠/回退，避开 sink 的
   `E_UNEXPECTED` 粘滞错误；偏差归零后立即回到正常校准帧长。
3. **真机验证探针**：新增 `adc_session_sync_drift()`（收尾时的残差毫秒），
   `mf_capture.sync_drifts()` 取回、`record.py` 收尾写一条
   `record.av_drift serial=… ms=…` 到运行日志。修复前这个数会涨到数千毫秒，
   修复后应收敛在几百毫秒内 —— 用户下次给日志就能直接确认。
4. 纯视频（未勾麦克风、无音轨）没有参考时钟，**一行未动**，仍是原来的累加逻辑。

## 二、录制期间收窄 logcat（新功能，默认开启）

用户实报：「同时开着视频录制、录音、录制 logcat，车机操作起来比平时慢一些」。
原因是三份数据共用一条 USB，而 `-b all` 还会在录制开始那一刻把车机几十 MB 的
**历史缓冲区**整段灌过来 —— 这正好也是上面音画被拉偏的诱因之一。

* 新增偏好 `rec_logcat_narrow`（默认 `True`）+ 录制面板开关「录制中收窄 logcat
  （省 USB / 减设备负担）」；录制期间锁定不可改（与其它录制开关一致）。
* 收窄口径：缓冲区 `main / system / crash`，**设备端**过滤 `*:I`。
  必须是设备端过滤：`LogcatCapture.start` 原有的 `level_filter` 是在本机读到行之后
  再丢，USB 上一个字节都没省（见 `_logcat_cmd` 新增的 `device_filter`）。
* 日志文件开头写一条口径说明（`_write_marker`），事后翻日志的人不看程序也知道
  「V/D 与 events/radio/kernel 不包含在内」，`capture_facts()["narrow"]` 同步记录。
* 关掉开关即恢复旧的 `-b all` + 全级别口径；启动时状态栏会明确播报本次用的是
  哪一种（不再笼统写「全部缓冲区 + 全部级别」）。
* 只影响**录制配套**的抓取；Logcat 页手动抓取、实时监控不受影响。

## 三、验证

* native 守卫测试同步升到 v39：累加动作改断言 `video_ts_hns_ += dur_now`、观测源
  改断言连续时钟 `audio_ref`（仍来自 `sync_audio_hns_`，排除前置音频），并锁住
  `adc_session_sync_drift` 这个真机验证探针不被误删。
* 新增用例：`_logcat_cmd` 的设备端过滤必须是尾部参数、空串不注入；收窄抓取要写
  文件头口径且 `facts.narrow=True`；录屏默认收窄（buffers / `*:I` / 本机不过滤 /
  有口径说明），`logcat_narrow=False` 时回到 `["all"]` + 无过滤。
* 前端：`tool_cards_layout`（开关顺序与默认勾选）、`settings_persist`
  （`rec_logcat_narrow` 双向落盘）、`logcat_capture_levels`（第 10 参、
  录制中锁定）、`checkbox_switch_style`、`test_core_prefs`（默认值与 HTML 对齐）。
* 全量 `pytest` 2182 passed / 1 skipped；前端 `node run-all.cjs` 128 个文件全绿；
  `ruff`、`pyflakes` 干净。

## 四、后续

* 启动那 3 秒仍未处理（第 68 轮结论：页面 0.92s 就 load 完，`boot()` 到第 7 秒才
  被调用）。
* 收敛直方图：`av_drift` 只在收尾记一个点，等真机反馈回来后决定要不要在录制中
  定期采样（每 30s 一条），那样长录制的漂移趋势也能看见。

---

# 第 72 轮（CI 遗留 flaky 用例：monkey 自动报告竞态）

## 一、背景

按用户要求「不定期获取远程 CI/CD 记录，看是否有遗留未修复的异常」，复核了
`hai1995/ADBDeviceCommander` 最近 30 次 Actions run。当前 main `614bc56` 的 build
run `49991462142` 全绿，但发现三处历史失败：

| run | 工作流 | 失败步骤 | 判定 |
|-----|--------|----------|------|
| `49980735759` | release | Python 单测 `test_auto_report_once_per_run` | **本轮修复**（仍可复现） |
| `49970265691` | build | 前端单测 `save_dir_pick.test.cjs` unhandledRejection | 已在 commit `64e8a81`/`f3e7818` 的上传改写中一并覆盖，当前 HEAD 不复现 |
| `49731624001` | build | Python 单测 | 更早提交，已被后续修复覆盖，当前 HEAD 不复现 |

## 二、根因

`test_auto_report_once_per_run` 断言 `run["report_file"]` 非空，但：

1. `backend/controllers/monkey.py::_monkey_worker` 在主流程末尾就把 `done=True`
   置上（进程退出即置位）；
2. 报告的落盘（`_auto_write_report`）放在 `finally` 最后，且是「先写 `.tmp`
   再原子改名」；
3. 测试辅助 `_wait_done()` 只轮询 `done`，一看到置位立即返回并读 `report_file`。

于是存在「`done=True` 但报告尚未落盘」的窗口：同一提交在 build run 走快了就过，
release run 慢一拍就红。这不是产品缺陷——前端是被动收 `monkey_state` 事件、报告
最终一定写盘——纯粹是用例自己读早了。同文件另一个报告用例
`test_report_contains_crash_stack_from_incident_file` 早已用「轮询 `report_file`
直到出现」规避，唯独本用例漏了。

本地用 CI 同款 `pytest` + 禁用自动插件（隔离本机 pylama 污染）稳定复现：
`1 failed, 2181 passed`，失败点与 CI 完全一致。

## 三、修复

只改 `tests/test_backend_monkey.py::test_auto_report_once_per_run`：断言前按同文件
既有约定补一段「等 `report_file` 落盘（超时 5s）」的轮询，产品代码零改动。

## 四、验证

* 该用例单跑 + 连跑 5 次：`1 passed`，稳定；
* 全量 `pytest`：`2182 passed / 1 skipped`；
* `pyflakes backend core tools tests` 退出码 0；
* `python3 -m ruff check .`：`All checks passed!`；
* 前端 128 个测试文件：CI 当前 HEAD 全绿（本地因 npm 镜像 `EALLOWREMOTE` 无法
  装依赖，未在此次本地复跑，不影响结论）。

## 五、后续

本轮仅修测试竞态，未改产品逻辑。仍待真机反馈的沿用第 71 轮「后续」两条
（启动 3 秒打点、录制中漂移趋势采样），本轮不重复。

---

# 第 73 轮（UI：元素审查联动 + 设备栏全局层级）

## 一、背景（用户两点实测反馈）

1. **元素审查**中，右侧在图片上点击，左侧的元素树应当同步联动上。
2. 左侧的**已连接设备列表其实是全局的**，但按当前排版看起来像在「设备指令」TAB 之下、属于该页内部项，需以资深 UI 设计师视角审视并优化。

## 二、需求 1：点图 → 左树反向联动

### 根因
`bindUiInspector` 里点截图 overlay → `hitTest` 命中节点 → `selectUiNode(node.order, true)`。
旧 `selectUiNode` 的 `fromBox=true` 分支只做了「重绘框 + 属性面板」，然后遍历现有
`.ui-node` 改 `is-selected`。但两种情况下命中行**根本不在 DOM**：
- 大树（>40 节点）按 `UI_TREE_FOLD_DEPTH=3` 默认折叠深层子树，`uiTreeLayout` 折叠时
  不铺开后代，命中行压根没渲染；
- 搜索过滤态下命中节点不匹配，行挂 `.is-hidden`（`display:none`）。
且代码从未把树行 `scrollIntoView`——所以「点图定位」在左树看不到任何反馈。

### 修复（仅前端 app.js）
新增 `revealUiNodeInTree(order)`，在 `selectUiNode` 的 `fromBox` 分支调用：
1. 沿 `parent` 链（含旧 payload 的 `order-1` 兜底）展开命中节点全部折叠祖先；
2. 搜索态命中节点不匹配时清空搜索过滤（点图选中优先于保留筛选）；
3. 有变化则 `renderUiTree({ diff: true })` 保留其余节点状态；
4. `selectUiNode` 末尾按最新 DOM 取命中行、`scrollIntoView({block:"nearest"})` 并巩固高亮
   ——与「从树点选时把框滚到可视」形成对称联动。
产品后端零改动。

### 验证
`ui_inspector.test.cjs` 新增 2 场景（共 124 断言全过）：
- 折叠全部后点图命中深层节点 → 祖先展开、命中行出现且 `is-selected`、祖先 caret 解折叠；
- 搜索「按钮」隐藏标题节点后点图命中它 → 搜索框清空、节点现身且高亮。

## 三、需求 2：设备栏全局层级（资深 UI 审视）

### 审视结论
设备栏在 DOM 里本就是 `.main-row` 直属、跨 tab 常驻的全局栏（`layout_resizable` /
`sidebar_collapse` 测试锁定）。问题出在**视觉表达**：它与右侧 tab 内容面板共用
`.panel` 一整套圆角卡片材质、并排摆在同一行，又紧贴选中的「设备指令」tab 正下方——
按格式塔邻近性原则，用户自然把它归为该 tab 的内部面板。切到别的 tab 它虽不变，
但第一眼的层级归属已经错。

### 设计决策（三管齐下，DOM 不动）
把它从「内容卡」提升为「应用框架层」：
1. **语义标识**：头部标题旁加 `.scope-badge`「全局」青色描边胶囊（title 说明跨页共享）；
   副标题 `DEVICES` → `GLOBAL / DEVICES`。
2. **视觉分层**：`.device-sidebar` 改 `linear-gradient(--surface-2, --surface)` 底色 +
   `inset 3px 0 0 var(--accent-deep)` 左缘导能轨，与内容面板纯色材质拉开层级。
3. **折叠态自适应**：窄轨隐藏徽标/副标题（并入既有隐藏规则组），保留左缘导能轨作身份标识；
   折叠态底色回归纯色（渐变在无列表的窄轨无意义）。
改动均用主题令牌（深浅主题自适应），DOM 结构、折叠/铭牌/拖动约定全部不变。

### 验证
- 新增 `device_sidebar_global.test.cjs`（14 断言：徽标/title/位置、GLOBAL 副标题、
  导能轨/渐变材质、折叠隐藏、DOM 常驻层级）。
- 相关回归全过：`sidebar_collapse`（47）、`sidebar_nameplate`（18）、
  `ui_layout_fixes`（17）、`layout_resizable`（21）、`button_icons`（21）。
- 真实 Chromium 无头截图（1360×768）确认：头部一行「折叠钮 + 已连接设备 + 2台 + 全局」、
  二行「GLOBAL / DEVICES + 操作组」，无挤压/重叠；左缘导能轨清晰，与右侧面板材质可辨。

## 四、汇总

- 本轮改 3 个文件：`frontend/js/app.js`（联动）、`frontend/index.html` + `frontend/css/app.css`（全局层级）；
  新增 `tests/frontend/device_sidebar_global.test.cjs`，扩充 `ui_inspector.test.cjs`；
  台账同步 `AUDIT_CHECKLIST.md` / `FIX_NOTES.md`。
- 全量前端 129 文件 0 失败、Python 全绿、pyflakes/ruff 全绿。

---

## 第74轮：增量安全复审（2026-12-17）

本轮对 core / backend / 前端 / 构建脚本做独立复审，修复 14 项真实漏洞缺陷：

1. **设备端命令注入（高）**：`logcat_service.pkg_pids_of` 对用户可编辑的 `pkg:` 过滤值未校验，直接拼进 `adb shell pidof <pkg>`；`mirror_size` 直接拼进 `screenrecord --size`。分别增加包名白名单与尺寸正则，非法值不启子进程 / 回退自动尺寸。
2. **本地打开黑名单缺口（高）**：`_UNSAFE_OPEN_EXTS` 补 `.inf` / `.msc` / `.mst` / `.appinstaller`，堵住「设备端放文件 → 查看 → 系统外壳执行」链路。
3. **源码包泄露凭据（高）**：`tools/package.py` 排除表与 `build.py` 对齐，加入 `.git-credential` / `.git-push-log.txt` / `commands.json` / `crash_*.log` / `.uploads/` / exe/pdb/preview 等。
4. **更新源 URL 解析差异（中高）**：`_host_allowed` 拒绝反斜杠、空白控制符、userinfo；`update._host` 畸形 URL 不再回退输出含凭据原文。
5. **Windows 下载范式（中高）**：`download` / `download_stream` 用 `safe_name` 净化文件名并向 `adb pull` 传显式目标文件路径，避免 `report.txt::$DATA` 写 NTFS 数据流 / `a:b` 误判成功。
6. **UI XML ReDoS（中高）**：`ui_dump._strip_doctype` 改为线性扫描，消除重复未闭合 DOCTYPE 的 O(n²) 回溯。
7. **日志脱敏缺口（中）**：`runtime_log` 支持 camelCase 凭据键（accessToken/dbPassword 等）和带空格的引号值整段打码。
8. **批处理超时失效（中）**：`shell.run_batch` 改读线程+队列轮询，静默阻塞时 timeout/停止也能杀进程；`run()` 超时改 monotonic。
9. **关闭漏恢复设备 overlay（中）**：`shutdown` 清空 `_rec_session` 前调用 `_restore_overlays`。
10. **投屏停止误杀录制（中）**：管道投屏命令加 `--time-limit=179` 独有标记并更新清理匹配；`rec_guard` 纳入 MF 录制活跃会话。
11. **投屏停止漏目标/摘表竞态（中低）**：`mirror_stop(None)` 停表内全部并按对象身份摘表。
12. **前端上传竞态/重试串目标（中低）**：分片在途取消后不再回弹 uploading；重试使用任务创建时的设备/目录快照。
13. **PowerShell 弯引号注入（中）**：`adb_inject` 统一把 U+2018–U+201B 归一为 ASCII 单引号后再转义，堵住恶意设备序列号提前闭合引号的链路。

验证：ruff 全绿；相关与全量 Python 测试见 CI/本地结果；文档同步 `AUDIT_CHECKLIST.md` / `FIX_NOTES.md`。

---

## 第 75 轮：整体左右布局 + 设备卡指标小卡（布局/功能）

## 一、背景（用户想法）

> ① 将左侧设备列表区大块抽离到最外面，让程序整体形成左右布局，更直观感受到其全局性；
> ② 列表区改造为小卡，卡片增加内存 / CPU / 温度显示，刷新率与设备在线状态一致即可，
> 尽可能少消耗车机性能，防止影响其它功能。

## 二、需求 A：整体左右布局

**改造前**：`body > header.topbar`，`body > main.content > div.main-row > (device-sidebar +
splitter + tab-area)`——设备栏在顶栏之下、tab 之内的同一行，视觉上仍像内容区的一部分。

**改造后**：`body > div.main-row > (device-sidebar + splitter + div.app-main)`，
`.app-main > (header.topbar + main.content) + > tab-area`。

- 设备栏从窗口最顶端贯穿到最底端，与右侧顶栏同一水平线起始，全局性直观可见；
- 沿用 `.main-row` 类名承载左侧栏 + 折叠态（`.main-row.sidebar-collapsed`），
  折叠 / 铭牌 / 分隔条拖动逻辑与既有 CSS 选择器零改动；
- `layout_resizable` / `device_sidebar_global` 中两条锁定旧层级的断言同步升级为
  「设备栏与整个右侧主区平级、分隔条位于两者之间」的更强约定。

## 三、需求 B：设备卡指标（低开销设计）

### 后端（新增 `backend/devmetrics.py` + `backend/controllers/devmetrics.py`）

1. **一次 adb shell 取全三项**：`head -1 /proc/stat`（CPU jiffies）+
   `head -8 /proc/meminfo`（内存）+ `dumpsys battery | grep -i temperature`（温度），
   分段标记切回；不用 `top`（自身开销大且污染读数）。
2. **命令内不 sleep**：CPU% 用跨刷新周期差分（5s 间隔天然是采样窗口），省掉设备端 sleep。
3. **复用 `perf_service` 纯函数**解析（同一口径，避免两套实现漂移）。
4. **跟随 5s 在线刷新节奏**：`AutoRefreshMixin._auto_loop` 每轮 refresh 后 kick，
   不另起定时器、不多跑 adb。
5. **不叠加**：实际采样丢进命名 worker `dev_metrics`，上一轮未结束不启动新的。
6. **跳过正在 perf 监控的设备**：那一链路本就 1Hz 采同类指标，避免重复开销；
   前端由 `perfIngestOne` 把最新采样点回填卡片。
7. **失败静默降级**：单台 3s 超时 / 掉线只让该台保留旧值（无旧值则占位），
   不 push status 不刷屏；掉线清基线，防重连后差分跨越掉线窗口。
8. 事件 `device_metrics`：`{items: {serial: {cpu, mem_used, mem_total, mem_pct, temp}}, at}`。

### 前端（`frontend/js/app.js` + `frontend/css/app.css`）

- 设备卡改为 grid 两行小卡：上行勾选 / LED / 序列号+型号 / ⓘ / 状态，
  下行通栏三枚指标格（CPU / 内存 / 温度）；CPU 与温度按内容自适应宽，内存占满剩余。
- `device_metrics` 事件只增量改三格文本（文本未变不写 DOM），不重建卡片、不打断 hover/焦点。
- 离线 / 尚未采到数据：显示 `--` 占位并加 `no-metrics` 弱化；设备从列表消失时清缓存。
- CSS 全部走主题令牌，深浅主题自适应。

## 四、验证

- 后端：`tests/test_backend_devmetrics.py` 10 用例（脚本分段、解析、CPU 差分、mixin
  跳过 perf 设备 / 掉线清缓存 / 失败降级 / 事件载荷）；全量 pytest 全绿。
- 前端：新增 `tests/frontend/device_card_metrics.test.cjs` 19 断言（占位、增量更新不重建、
  多设备不串台、离线回落占位、CSS 通栏约定）；全量前端 130 文件 0 失败；
  全量 pytest 2192 passed / 1 skipped。
- 静态检查：`pyflakes` 退出码 0，`ruff check .` All checks passed。
- 真实 Chromium 无头截图（1360×768，4 台模拟设备）：设备栏贯穿全高；卡片指标
  「CPU 24% / 内存 2.8/8.0G / 36℃」完整不截断；离线卡片指标置灰为占位符。

> 说明：本轮（原编号第 74 轮）与远端第 74 轮「增量安全复审」`a86c1d7` 并行推进，已变基到其上并顺延编号为第 75 轮；`backend/controller.py` / `frontend/js/app.js` 自动合并（指标链路与上传竞态/重试快照修复共存）。变基后全量复测：pytest 2205 passed / 1 skipped、前端 130 文件 0 失败、pyflakes 退出码 0、`ruff check .` All checks passed。

---

## 第 76 轮：文档归档沉淀 + 运行日志落盘预算收紧（2026-12-18）

### 一、缘起

用户两点要求：①仓库里的 `FIX_NOTES.md` / `AUDIT_CHECKLIST.md` 体积过大，应归档沉淀供以后开发参考；
②运行日志记录策略收紧，尽可能少占用使用者资源。另确认一件事：精简代码注释不会让程序跑得更快
（见 §三），本轮因此**不动任何代码注释**。

### 二、文档归档：只搬运、不改写

两份文档的问题是「每轮只追加」，一年下来正文比代码还重。做法是给它们定滚动窗口，超窗整段搬运：

| 文件 | 归档前 | 归档后 | 归档件 | 主文件保留 |
|------|--------|--------|--------|-----------|
| `FIX_NOTES.md` | 812 KB / 12,643 行 | 84 KB / 1,265 行 | `docs/archive/FIX_NOTES-rounds-02-55.md`（752 KB） | 头部最近轮次摘要 + 第 56 轮起（最近 20 轮）全文 |
| `AUDIT_CHECKLIST.md` | 90 KB | 32 KB | `docs/archive/AUDIT_CHECKLIST-rounds-01-56.md`（64 KB） | 现状（总览/矩阵/待办）+ 最近轮次台账与更新日志 |

1. `FIX_NOTES` 归档件 = 第 2–55 轮全文 + v35–v38 同源录制阶段 + 早期摘要条目（2026-12-05~12-09 时段），
   头部加了**轮次索引**（152 条，按正文顺序），主文件留一张「历史归档」表指向它。
2. `AUDIT_CHECKLIST` 归档件 = 第 1–56 轮已修复缺陷台账全文（26 条：AUDIT/PERF/CI/UI/RUNTIME/UX/LOG）、
   第 1–55 轮更新日志（36 行）、第 43–56 轮逐轮复审发现（18 行）；主文件只留分类计数索引 +
   第 74 轮安全复审 14 条明细 + 最近 3 轮更新日志。
3. 新增 `docs/archive/README.md`：写清为什么归档、归档前后体积、滚动窗口与触发条件、
   「只搬运不改写 / 主文件必留索引 / 归档名按轮次区间 / 不进源码分发」四条约定，以及 `grep` 检索示例。
4. 主文件「使用与更新规则」补第 6 条归档约定，避免下次又只追加不归档。
5. `build.py` 的 `SOURCE_ZIP_EXCLUDE_DIRS` 与 `tools/package.py` 的 `EXCLUDE_DIRS` 同时加入 `archive`：
   归档只服务仓库内的开发查阅，不该让 750KB 历史正文跟着源码分发包走。

顺带修掉两处历史遗留的排版问题：`AUDIT_CHECKLIST` 更新日志第 56/73/75 行之间夹着空行（表格断行），
以及「进度总览」里两行单行 3KB 的巨型单元格（改为计数 + 指向归档）。

### 三、为什么不动注释（实测结论）

| 语言 | 规模 | 去注释后 | 实测差异 |
|------|------|----------|----------|
| Python（backend+core 64 文件） | 1,516 KB | 1,333 KB | 全量编译 121.0 ms → 118.9 ms；`.pyc` 缓存后 **0** |
| `frontend/js/app.js` | 496 KB（12,852 行，1,638 行纯注释） | 400 KB | 解析（`new Function`）0.62 ms → 0.25 ms，仅加载一次 |

Python 注释在编译期就丢弃、不进字节码；JS 注释在解析期丢弃。删注释换不来运行性能，
只会丢掉「为什么这么写」的关键约束（逐行 flush 的原因、`long_path` 的由来、手写 `__signature__` 的回归）。

### 四、运行日志落盘预算收紧

| 常量 | 改前 | 改后 | 说明 |
|------|------|------|------|
| `_MAX_FILE_BYTES` | 32 MB | **8 MB** | 单日单片上限，写满切片 |
| `_KEEP_DAYS` | 7 | **5** | 保留份数（含当天切片） |
| 最坏磁盘占用 | 224 MB | **40 MB** | 5 × 8MB |
| `_MAX_RECORDS` / flush | 2000 行 / 逐行 flush | 不变 | 内存缓冲与崩溃可诊断性优先 |

依据：实测单行写入 18.6 µs（2000 行 37ms），典型一天 2,953 行 ≈ 367 KB —— 8MB/片足够装下整天的重日志，
真写满说明当天有大量重试/异常，此时切片并只留 5 份仍然覆盖「最近几轮现场」。

### 五、验证

- 新增回归：`test_core_runtime_log.py::test_default_retention_budget_is_tight`（钉死 5×8MB≤40MB 预算）、
  `test_build.py::test_source_zip_excludes_archived_docs`、`test_version_tools.py` 的
  package 排除断言补 `docs/archive/`。
- 全量与静态检查结果见 `AUDIT_CHECKLIST.md`「进度总览」行与 CI 记录。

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
