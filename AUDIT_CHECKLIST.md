# ADBDeviceCommander 审查修复清单

> 本文件是**活文档**，用于跟踪漏洞缺陷审查与修复进度。
> 仓库：`hai1995/ADBDeviceCommander` · 分支：`main`（单分支开发）· 创建日期：2026-12-05

## 使用与更新规则

1. **每轮审查后**：在「二、模块审查矩阵」更新对应模块的状态与结论。
2. **每轮修复后**：在「三、已修复缺陷台账」新增一条记录，并在「五、更新日志」记一笔。
3. **推送要求**：清单改动随当轮修复一并提交，推送到 `main`，保持单分支、代码纯净。
4. **状态符号**：

| 符号 | 含义 |
|------|------|
| ✅ | 已审查，未发现需修复的问题 |
| 🔧 | 已审查并发现缺陷、已修复 |
| ⚠️ | 部分审查（仅覆盖局部，待补全） |
| 🔲 | 待审查 |
| ⏭️ | 已评估，判定无需深入（原因见结论） |

5. **风险等级**：高 = 涉及命令执行/网络/不可信输入；中 = 文件操作/解析/配置；低 = 纯展示/工具函数。
6. **归档约定（第 76 轮起）**：本文件只保留当前状态（总览 / 矩阵 / 待办）与**最近轮次**的明细；
   历史台账、历史更新日志超过滚动窗口后整段搬到 `docs/archive/`，主文件只留索引与入口。
   归档只做「整段搬运」，
   不改写历史正文；索引见 `docs/archive/README.md`。
7. **数据安全红线（第 95 轮起，P0）**：任何删除 / 清理代码必须遵守 README「二次开发 →
   硬约束」第 7 条——跳过 `.`/`..`、只删命名白名单内的专属缓存目录、顶层递归删除
   校验根目录边界、绝不触碰 `program_dir()` 下用户数据（`config.json` /
   `commands.json` 等）、补 Windows + POSIX 双分支与无关文件保留回归。违反视为
   P0 事故，当轮必须返工。

---

## 一、进度总览

| 指标 | 数值 | 更新时间 |
|------|------|----------|
| 累计审查轮次 | 103（编号口径：第 1–103 轮；每轮主题见「五、更新日志」，更早轮次明细见 `docs/archive/`） | 2026-12-23 |
| 累计修复缺陷 | 74 项 = 第 1–56 轮 44 项（安全 3 / 性能 2 / CI 2 / UI 3 / 运行时 3 / 交互 12 / 整洁 1 / 逐轮增量复审 18）+ 第 74 轮安全复审 14 项 + 第 77 轮用户反馈 3 项 + 第 78 轮单设备侧栏 1 项 + 第 79 轮无线连接 1 项 + 第 80 轮元素审查自动刷新 1 项 + 第 81 轮单设备隐藏冗余设备选择 1 项 + 第 82 轮设备掉线根因修复 1 项 + 第 83 轮启动优化 1 项 + 第 84 轮 Monkey 设置持久化与列表自动加载 1 项 + 第 85 轮设备卡指标定时刷新与目录模块精简 1 项 + 第 86 轮顶部胶囊移除与日志条固定单行 1 项 + 第 87 轮设备卡指标采样 subprocess 属性修复 1 项 + 第 88 轮手动刷新指标被 worker 去重吞请求修复 1 项 + 第 89 轮启动器换成 C 原生程序（启动加载优化推进）1 项 + 第 90 轮 CI 主包改用原生启动器 + onefile 回退包（二次启动提速）1 项 + 第 91 轮启动器三级自救（缓存不可用绝不抛错给用户）1 项 + 第 92 轮载荷条目全部 ASCII 化（启动失败根因闭环）1 项；明细见「三、已修复缺陷台账」与归档 | 2026-12-21 |
| 累计修复提交 | `d2f507a`、`7f143b8`、`e884fbd`、`14a5779`、`79788b6`、`999449b`、`bc6a115`、`90778a6`、`0dfbfc9`、`00752a6`、`c8d7282`、`a86c1d7`（详见 git log；其中 `e3cc5ce`/`a5aed26` 为 CI 自动发版提交） | 2026-12-18 |
| 已完整审查模块 | 见下方矩阵 ✅/🔧/⏭️（**全部模块已逐文件覆盖**；第6/7轮新增性能维度） | — |
| 待审查 / 部分审查模块 | 无 | — |
| 最近一次全量测试 | Python `2322 passed / 1 skipped`（第103轮新增桥接层参数防线 / `_target_serials` 守卫共 19 项回归）；前端 133 个文件、0 失败 | 2026-12-23 |
| 最近一次静态检查 | `pyflakes build.py tests/test_build.py tests/test_ci_native_gate.py` 全绿；`ruff check build.py tests/test_ci_native_gate.py` 全绿、新增测试代码全绿（`tests/test_build.py` 23 处 UP031 为基线遗留，本轮未扩大改动范围）；build/release 两份 YAML 已更新并通过 CI 闸门测试 | 2026-12-21 |
| CI 状态 | ✅ 无遗留异常：第89轮「启动器换成 C 原生程序」——提交 `dfabf77` 的 build run `617` 首次失败（Windows job「编译原生启动器（MSVC x64）」链接缺 4 个符号：`S_ISREG`/`S_ISDIR`、MSVC 用 `_getpid`、`/SUBSYSTEM:WINDOWS` 需 WinMain 入口、中文弹窗需 MessageBoxW——gcc 环境测不出）；修复提交 `30a541a` 补齐 MSVC 兼容性后，build run `618` 全绿——「测试（Python 3.11 + 前端 jsdom）」「打包（Windows x64）」两个 job 均 success、无失败步骤。此前 `f7b3bc4`→run `616`/release `123`、`27642fc`→run `615`、`1b2f56a`→run `614` 全绿。本行随文档提交单独记录，其触发的 run 不再回溯登记（代码未变）。历史失败 run 中：`49980735759`(release) 为 `test_auto_report_once_per_run` 竞态已修复；`49970265691` 为历史前端用例失败当前不复现；`617` 为本轮 MSVC 兼容问题已修复；更早 cancelled 均为 concurrency 取代（非失败） | 2026-12-21 |
---

## 二、模块审查矩阵

### core 层（核心工具）

| 模块 | 职责 | 风险 | 状态 | 结论 / 备注 |
|------|------|------|------|-------------|
| `shell.py` | 命令执行封装 | 高 | ✅ | argv 列表执行，无 `shell=True`；第52轮复审：sentinel 三段解析、超时边界、孤立标记丢弃、kill 后旧 reader 身份校验均无误 |
| `adb_inject.py` | PowerShell 注入防护 | 高 | ✅ | 转义细致；确立 `\Z` 安全约定（本轮修复参照基准）|
| `constants.py` | 安全辅助（safe_name/posix_join/shq）| 高 | ✅ | 转义规范 |
| `update.py` | 更新源 / SSRF 防护 | 高 | ✅ | 白名单 + 逐跳重定向校验 + IP 别名拦截 |
| `wireless.py` | 无线连接 / 地址校验 | 高 | 🔧 | 本轮修复 4 处正则锚点 |
| `appmgr.py` | 应用管理命令 | 高 | 🔧 | 本轮修复 `_PKG_RE` 锚点 |
| `monkey.py` | Monkey 测试命令 | 高 | 🔧 | 本轮修复 `_PKG_RE` 锚点 |
| `clipboard.py` | 剪贴板 / 脚本拼接 | 中 | ✅ | 第2轮通读：PowerShell 单引号 doubling、AppleScript 反斜杠/双引号转义、全走 argv；PNG 解码有压缩炸弹上限+尺寸校验前置+filter 还原正确 |
| `logcat.py` | 日志解析 / 时间 | 中 | ✅ | 第3轮通读：过滤用 `in` 子串匹配非正则（无 ReDoS）、异常判定有便宜预筛、固定正则在 constants |
| `diag.py` | 诊断包收集写盘 | 中 | ✅ | 第5轮通读：zip 成员名全为固定常量 F_*（无穿越）、`safe_name(serial)`+`unique_path` 防覆盖、finally 清理临时目录；B104 为 `0.0.0.0` 字符串误报 |
| `prefs.py` | 配置读写 / 反序列化 | 中 | ✅ | `json.load`，无危险反序列化 |
| `runtime_log.py` | 日志脱敏 | 中 | ✅ | 覆盖 PAT/token/password/Bearer |
| `apk.py` | APK 安装逻辑 | 中 | ✅ | 第2轮通读：纯参数拼装+输出解析，无 zip 解压/路径操作，成功判定不依赖 returncode；第52轮复审：Failure 正则、独立 Success 行判定、体积格式化无新问题 |
| `ui_dump.py` | UI XML 解析 | 中 | 🔧 | 第2轮通读：XML 有字节/节点/深度三闸+DOCTYPE 剥离；MD5 指纹改 `usedforsecurity=False` 消除 HIGH 告警。第7轮性能深挖：修复 XPath 同级消歧 O(n²)（PERF-002），400→1600 节点提速 26~63x，输出逐字不变 |
| `devices.py` / `devinfo.py` | 设备信息 | 低 | ✅ | 第5轮通读：容量/尺寸解析为 strip 后纯数值解析，无命令拼接；第53轮修 `plan_devices` 断开宽限改按 monotonic 时间（AUD-053-01） |
| `builtin_commands.py` / `commands.py` | 内置命令定义 | 中 | ✅ | 第5轮通读：`json.load` 无危险反序列化、原子写；`_HEX_RE` 颜色校验虽有 `$` 但紧邻 `.strip()` 已挡全部尾部换行/空白注入（实测判定免修） |
| `filelock.py` / `tmpfiles.py` / `longpath.py` / `imgbytes.py` | 文件 / 路径工具 | 低 | ✅ | 第4轮通读：tmpfiles 删除前有前缀过滤+islink 排除符号链接+mtime 宽限；longpath 只对超长路径加 `\\?\`；imgbytes 签名识别+范围扫描+len 校验前置 |
| `screenparams.py` / `monkey_log.py` / `monkey_report.py` | 参数 / 报告 | 低 | ⏭️ | 纯格式解析，输入多为 strip 后，低危；第54轮 `monkey_report` 新增可视化 HTML 报告（自包含内联样式、无外链，序列号/输出/堆栈一律 `html.escape`） |
| `envcheck.py` / `rootguard.py` / `win_theme.py` | 环境 / 主题 | 低 | 🔧 | 第5轮通读 subprocess 全走 argv 无注入面；第47轮修 `root_state` 非数字 id 输出被误判为「确认未 root」（AUD-047-01） |

### backend 层（服务）

| 模块 | 职责 | 风险 | 状态 | 结论 / 备注 |
|------|------|------|------|-------------|
| `file_service.py` | 文件操作 | 高 | 🔧 | `shq()` POSIX 转义规范；第47轮修重复下载返回上次净化名旧文件（AUD-047-02） |
| `perf_service.py` | 性能监控脚本 | 高 | 🔧 | 本轮修复 `_PKG_RE` 锚点 |
| `controller.py` | 主控 / 退出判定 | 高 | 🔧 | 本轮修复 `_EXIT_RE` 锚点 |
| `screen_service.py` | 截图 / 录屏 | 高 | ✅ | 第3轮通读：文件名全 `safe_name` 净化、用户指定保存目录（桌面应用预期）、图片走 imgbytes 净化 |
| `logcat_service.py` | 日志抓取 | 中 | ✅ | 第3轮通读：argv 执行、行缓冲落盘、path 来自目录对话框+安全文件名、无 ReDoS；第52轮复审：停止窗口、重连续写去重/缺口、写盘异常收尾均无误（写盘失败由 `except` 内 `break` 直接结束抓取，不会进入重启循环） |
| `scrcpy_service.py` | 投屏 | 中 | 🔧 | 第2轮通读：argv 传序列号、日志名 `safe_name` 净化、启动/关闭竞态有锁与 `_pending`/`_spawning` 状态机；第51轮修「摘掉 `_spawning` 后、登记 `_procs` 前关窗」竞态会漏收刚起的进程（AUD-051-01） |
| `mirror_service.py` | 镜像 | 中 | ✅ | 第2轮通读：进程调用全 argv、超时 kill 防孤儿；帧服务绑 127.0.0.1 且校验来源、URL 参数 quote |
| `mf_capture_service.py` / `mf_native.py` | 录屏（MediaFoundation）| 中 | ✅ | 第3轮通读：跨卷用 copy2、设备数据按 PNG 签名校验、缓冲区索引有边界检查 |
| `device_service.py` / `device_proc.py` | 设备管理 | 中 | 🔧 | 第5轮通读：subprocess 全 argv 列表、启停服务有超时；第48轮修「adb 客户端失败被当成设备全掉线」与「自愈 start-server 误杀忙 server」；第49轮修「空→超时」误确认掉线、墙钟定时导致并发/连轴轮询（AUD-048/049）；第53轮：失联宽限改为时间制，手动刷新不再消耗宽限（AUD-053-01）；第55轮：重启 ADB 期间暂停自动轮询，避免轮询/自愈与命令的 kill/start 抢 server（AUD-055-01） |
| `audio_service.py` | 音频 | 低 | ✅ | 第5轮通读：Popen tinycap 全 argv、DEVNULL 防管道阻塞、wait 回收僵尸、孤儿进程显式 kill、`safe_name(serial)`+`gettempdir()` 临时文件、wav 头校验+失败残片清理 |
| `bus.py` / `state.py` / `workers.py` | 基础设施 | 低 | ✅ | 第5轮通读：纯信号总线/状态容器/线程池封装，无外部不可信输入 |

### backend/controllers（API 控制器）

| 模块 | 职责 | 风险 | 状态 | 结论 / 备注 |
|------|------|------|------|-------------|
| `base.py` | 控制器基类 | 中 | ✅ | 已审查 |
| `file.py` | 文件控制 | 高 | ✅ | 路径校验到位 |
| `settings.py` | 设置（adb 路径 / WiFi）| 高 | ✅ | 第3轮通读：save_prefs_checked 走 sanitize+文件锁、INT_RANGES 数值校验；adb_path 走 argv。第50轮：切换 adb 前先校验目标（目录存在且含 adb），避免「先 kill server 再失败」；移除生效项时回退到第一个可用候选（AUD-050-02）|
| `commands.py` | 指令台 | 高 | ✅ | 第3轮通读：导入只保存不自动执行、用户命令送持久 shell 属核心功能、会话锁/关窗兜底完善 |
| `update.py` | 更新控制 | 中 | ✅ | host 白名单校验完整 |
| `apk.py` / `appmgr.py` / `logcat.py` / `monkey.py` / `perf.py` | 业务控制器 | 中 | ✅ | 第5轮通读：subprocess 全 argv；monkey 参数先 `monkey_core.normalize` 严格校验、非法输入不启进程；Popen 走 argv；第52轮复审：APK 安装进程登记/超时 kill/shutdown 收尾与批次账完整 |
| `record.py` / `screenshot.py` / `uielements.py` / `autorefresh.py` / `deviceinfo.py` / `device.py` | 业务控制器 | 中 | ✅ | 第5轮通读：record 删除有去重+`commonpath` 工作目录判定+仅删实际写入 zip 的普通文件；EDR A 方案收尾零删除设计完善 |

### 入口 / 工具 / 原生 / 前端

| 模块 | 职责 | 风险 | 状态 | 结论 / 备注 |
|------|------|------|------|-------------|
| `main.py` | 启动入口 | 中 | ✅ | 第4轮通读：崩溃日志 `_prune_crash_logs` 内部目录+前缀过滤、删除全程 `contextlib.suppress` 静默兜底；启动预检在窗口创建前 |
| `build.py` / `tools/*.py` | 构建 / 打包 / 推送 | 中 | 🔧 | 第4轮通读：push_github.py 令牌打码链路完整（明文/base64/URL 凭据/chmod 600）；package.py 有自收录防护；bump_version/check_native_dll 为本地工具无不可信输入。发现并清理本地 remote URL 明文 token（AUDIT-003）|
| `native/*.cpp` / `*.h` | C++ 原生 sink | 高 | ✅ | 第3轮审查内存边界：convert_to_pcm16 索引 n*src_ch 内、memcpy 长度由分配保证、Lock 失败丢弃、无溢出 |
| `frontend/js/app.js` | 前端主逻辑 | 高 | ✅ | innerHTML 均走 `escHtml`/`textContent` |
| `frontend/index.html` / `app.css` | 页面 / 样式 | 低 | ⏭️ | 静态资源，低危 |

---

## 三、已修复缺陷台账

> 第 1–56 轮的逐条台账（根因 / 修复方式 / 提交 / 验证）与第 43–56 轮逐轮复审发现已整体归档：
> `docs/archive/AUDIT_CHECKLIST-rounds-01-56.md`。本文件只保留分类索引与最近轮次明细。

| 分类 | 条目数 | 详细记录 |
|------|--------|----------|
| 安全 / 扫描告警（AUDIT-001~003） | 3 | 归档 §一 |
| 性能专项（PERF-001/002，第6轮） | 2 | 归档 §一 |
| CI 专项（CI-001/002，第8/9轮） | 2 | 归档 §一 |
| UI 改进 / 运行时缺陷 / 交互改进 / 整洁改进（UI、RUNTIME、UX、LOG） | 19 | 归档 §一 |
| 逐轮增量复审（AUD-043~AUD-055、CI-003） | 18 | 归档 §三 |
| 第74轮 安全复审（AUD-074-01~14） | 14 | 下表 |
| 第77轮 用户反馈与界面美化（RUNTIME/UX-077） | 3 | 下表 |
| 第78轮 单设备侧栏概览与快捷操作（UX-078） | 1 | 下表 |
| 第79轮 USB 开无线失败修复（RUNTIME-079） | 1 | 下表 |
| 第80轮 元素审查自动刷新间隔调整（UX-080） | 1 | 下表 |
| 第81轮 单设备隐藏冗余设备选择/标签（UX-081） | 1 | 下表 |
| 第82轮 运行中设备反复掉线根因修复（RUNTIME-082） | 1 | 下表 |
| 第83轮 启动优化（PERF-083） | 1 | 下表 |
| 第84轮 Monkey 设置持久化与应用列表首次自动加载（UX-084） | 1 | 下表 |
| 第85轮 设备卡指标定时刷新 + 概览联动 + 目录模块精简（UX-085） | 1 | 下表 |
| 第86轮 移除顶部状态胶囊 + 日志条固定单行收窄（UX-086） | 1 | 下表 |
| 第87轮 设备卡指标采样 subprocess 属性修复（RUNTIME-087） | 1 | 下表 |
| 第88轮 手动刷新指标被 worker 去重吞请求修复（RUNTIME-088） | 1 | 下表 |
| 第89轮 启动器换成 C 原生程序（PERF-089，启动加载优化推进） | 1 | 下表 |
| 第90轮 CI 主包改用原生启动器 + onefile 回退包（PERF-090，二次启动提速） | 1 | 下表 |
| 第91轮 启动器三级自救（REL-091，缓存不可用绝不抛错给用户） | 1 | 下表 |
| 第92轮 载荷条目全部 ASCII 化（REL-092，启动失败根因闭环） | 1 | 下表 |

### 第74轮 安全复审（AUD-074）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-074-01 | 高 | ✅ 已修复（74轮） | `backend/logcat_service.py` | `pkg:` 过滤的包名用户可编辑，未校验就拼进 `adb shell pidof <pkg>`，`com.demo;reboot` / `$(id)` 可执行设备端任意命令；加包名白名单，非法直接返回空集且不起子进程 |
| AUD-074-02 | 高 | ✅ 已修复（74轮） | `backend/mirror_service.py`、`backend/controllers/record.py` | `mirror_size` 来自配置/前端，原样进 `screenrecord --size` 参数，`720x1280;reboot` 可切出设备端第二条命令；统一校验 `\d{2,5}x\d{2,5}`，非法回退自动尺寸 |
| AUD-074-03 | 高 | ✅ 已修复（74轮） | `backend/controllers/file.py` | 本地打开黑名单漏 `.inf` / `.msc` / `.mst` / `.appinstaller`，设备端放同名文件点「查看」可绕过 `.exe` 拦截交给系统外壳执行；补齐并加入参数化测试 |
| AUD-074-04 | 高 | ✅ 已修复（74轮） | `tools/package.py` | 源码分包排除表缺少 `.git-credential`、`.git-push-log.txt`、`commands.json`、`crash_*.log`、`.uploads/`、exe/pdb 等，`python tools/package.py` 会把 PAT 明文与私人命令库打进交付包；与 `build.py` 完整对齐 |
| AUD-074-05 | 中高 | ✅ 已修复（74轮） | `backend/controller.py`、`core/update.py` | `_host_allowed` 只看 `urlparse.hostname`，`https://evil.com\@github.com/x` 被浏览器按 WHATWG 解析成 evil.com 却通过 GitHub 白名单；拒绝反斜杠/空白/控制符与 userinfo。`_host` 对畸形 URL 回退原文会泄露 `user:pass`，改为剥离后再返回 |
| AUD-074-06 | 中高 | ✅ 已修复（74轮） | `backend/file_service.py` | 下载只用 `os.path.basename` 净化，Windows 上 `report.txt::$DATA` / `a:b` 会写到 NTFS 数据流或伪造成功；改为 `safe_name` 净化并显式传翻译后的目标文件路径给 `adb pull` |
| AUD-074-07 | 中高 | ✅ 已修复（74轮） | `core/ui_dump.py` | `_strip_doctype` 两个跨行正则对重复未闭合 `<!DOCTYPE a [` 产生 O(n²) 回溯，设备端不可信 XML 可冻住工作线程；改为单遍线性扫描，并补线性耗时回归用例 |
| AUD-074-08 | 中 | ✅ 已修复（74轮） | `core/runtime_log.py` | 脱敏只认 `access_token` 等带分隔符键与无空格单值，`accessToken=` / `dbPassword=` 及 `"hunter 2"` 明文落盘；支持 camelCase 键与成对引号内整段值 |
| AUD-074-09 | 中 | ✅ 已修复（74轮） | `core/shell.py` | `run_batch` 阻塞读 stdout，批处理静默等待时 timeout/停止永不生效；改读线程 + 队列轮询并可超时中止。`run()` 超时改 monotonic，防系统校时使 deadline 失效 |
| AUD-074-10 | 中 | ✅ 已修复（74轮） | `backend/controllers/base.py` | 关闭程序路径清空 `_rec_session` 前漏调 `_restore_overlays`，设备 overlay（指针位置/触摸圆点）永久保留并被下次录制固化为原值；补上恢复与回归用例 |
| AUD-074-11 | 中 | ✅ 已修复（74轮） | `backend/mirror_service.py`、`backend/controllers/record.py` | 管道投屏与 MF 录屏设备端命令同为 `screenrecord --output-format=h264`，按 `output-format` 清理会误杀录制进程，且 `rec_guard` 只查旧 VideoRecorder；投屏命令加独有 `--time-limit=179` 标记并更新匹配，录制探活纳入 MF 会话 |
| AUD-074-12 | 中低 | ✅ 已修复（74轮） | `frontend/js/app.js` | 分片上传在途取消后回调仍把状态改回 uploading 并继续发片；重试读取全局 `fileSerial/filePath` 而非任务快照，切换设备/目录后文件被静默传到新目标。两处改按任务快照与取消态判定 |
| AUD-074-13 | 中低 | ✅ 已修复（74轮） | `backend/controllers/record.py` | `mirror_stop(None)` 只停当前勾选设备，取消勾选/宽限失联设备的投屏停不掉；stop 期间新登记的同设备实例还会被无条件 pop 失去控制。改为停表内全部并按对象身份摘表 |
| AUD-074-14 | 中 | ✅ 已修复（74轮） | `adb_inject.py` | PowerShell 把 U+2018–U+201B 弯引号也识别为单引号定界符；设备序列号含 `’` 时只翻倍 ASCII `'` 会被提前闭合、注入本机命令。统一归一弯引号后按 PowerShell 单引号串转义 |

### 第77轮 用户反馈与界面美化（RUNTIME/UX-077）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| RUNTIME-077-01 | 中 | ✅ 已修复（77轮） | `core/shell.py`、`backend/controllers/commands.py` | 车机 `adb shell auth` 实际输出 `success: shell success!!` 并认证成功，但厂商命令返回非 0（126），adb 原样透传后 PowerShell `$?` 为 False，右上角误弹「命令失败 / 1 条命令失败」。ShellSession 增加当前命令输出快照；失败判定若最后一条非空输出明确报告成功且无失败措辞，则按成功处理并在指令输出留说明行（退出码已忽略） |
| RUNTIME-077-02 | 中 | ✅ 已修复（77轮） | `backend/screen_service.py`、`frontend/index.html`、`frontend/css/app.css` | 设备未完成 root/remount 授权时截图被 `Permission denied` 拒绝，旧提示只列原始错误，用户不知道如何操作。检测权限拒绝后追加结构化授权指引（USB 调试允许 → `adb root` → `adb remount` → 重试），并用 `adb shell id -u` 轻量探测明确告知当前「未 root / 已是 root 但仍被拒 / 无法确认」；截图页新增可折叠授权步骤帮助，长错误 toast 支持限高滚动阅读 |
| UX-077-01 | 低 | ✅ 已优化（77轮） | `frontend/css/app.css`、`frontend/js/app.js` | 界面观感与交互精修：面板/工具卡悬浮高光与描边过渡、按钮/主 tab/子 tab hover 抬升与按压反馈、激活态渐变层次、设备卡选中态能量条与柔光、芯片/预览悬停反馈、输入框焦点环、toast 圆角/语义渐变/长文本滚动、错误 toast 停留 10s；支持 `prefers-reduced-motion` |

### 第78轮 单设备侧栏概览与快捷操作（UX-078）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-078-01 | 低 | ✅ 已优化（78轮） | `frontend/index.html`、`frontend/css/app.css`、`frontend/js/app.js`、`backend/controllers/deviceinfo.py` | 单设备时左侧「已连接设备」下方大片空白：新增自适应「设备概览 + 快捷操作」面板。概览显示系统版本/SDK、分辨率与 DPI、CPU 架构、电量与充电状态、存储已用/总量、USB/无线连接；快捷操作提供立即截图、录屏、文件、Logcat、设备信息、无线调试。后端新增精简 `device_overview(serial)`（复用 device_info 解析但只回传侧栏字段）；前端 60s 缓存 + 换设备/手动刷新重读 + 请求序号防乱序，多设备/0 设备/侧栏折叠时自动隐藏，保持原列表滚动行为；所有设备回传值用 `textContent` 渲染防注入 |

### 第79轮 USB 已连设备开启无线连接失败（RUNTIME-079）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| RUNTIME-079-01 | 中高 | ✅ 已修复（79轮） | `backend/controllers/settings.py`、`core/wireless.py`、`frontend/js/app.js` | USB 设备开启无线后 `adb connect` 报 offline / 请求超时失败，根因与修复：①`adb connect` 后设备常先以瞬态 offline 出现（adbd 刚切 TCP），旧逻辑立即判失败 → 新增状态轮询等待（6s）+ 仍 offline 时清理残留条目并重连一次（4s）；②前端 15s 超时短于后端 adb connect 25s，先弹「请求超时」再叠真正失败 → `wifi_connect`/`wifi_enable` 调用超时提高到 45s；③多网卡车机只取首选 IP 可能选到不可达地址（如 192.168.71.1）→ 解析全部候选并在 `adb tcpip` 后从电脑侧 TCP 探测可达地址；④Windows 10060 中文报错未翻译 → 映射为同网段/AP 隔离指引；⑤开启后提示等待 2~3 秒再点连接 |
| UX-080-01 | 低 | ✅ 已优化（80轮） | `frontend/index.html`、`frontend/js/app.js`、`frontend/css/app.css`、`tests/frontend/ui_inspector.test.cjs` | 元素审查自动刷新原可选 2/3/5/10 秒（默认 3 秒），但 uiautomator dump + 截图 + 稳定性二次 dump 实际耗时较长，导致刚采完就重采甚至长期停在「正在采集…」。取消用户自选时间下拉，固定每 10 秒并从上一轮采集完成后再计时（串行 setTimeout 调度），不重叠请求；界面显示「每 10 秒」提示徽标；新增慢采集不重叠与取消勾选停止的回归断言 |
| UX-081-01 | 低 | ✅ 已优化（81轮） | `frontend/index.html`、`frontend/js/app.js`、`tests/frontend/single_device_chrome.test.cjs` | 单设备用户在各模块看到冗余的「设备」选择/标签：元素审查 `.ui-dev-row` 设备下拉、文件 `#file-dev-now`、Logcat 实时监控 `#lc-dev`、性能监控 `#perf-dev`。`renderDevices` 中新增 `syncSingleDeviceChrome()`：仅 1 台在线设备（`ok`）时统一加 `hidden`，0 台保留「未选设备」提示、多台或 1 在线+离线时恢复显示；元素审查隐藏下拉仍自动锁定唯一设备；新增 16 断言回归测试 |
| RUNTIME-082-01 | 高 | ✅ 已修复（82轮） | `backend/controllers/devmetrics.py`、`backend/controllers/deviceinfo.py`、`backend/controllers/uielements.py`、`backend/device_service.py`、`frontend/js/app.js` | **设备运行中反复掉线根因**（日志 11:44 启动后 12:07 掉线、13:42:52 重连 13:42:56 再掉、用户关闭程序后仅 `adb devices` 可长期在线）：①`DeviceMetricsMixin._kick_dev_metrics` 每 5s 无条件对每台在线设备发 `adb shell`（未持 `adb_io_lock`），是程序与外部「只跑 adb devices」的唯一差别；②单设备侧栏概览在设备事件到达后立即自动发重型 `device_info` shell（`getprop + wm + dumpsys battery + df + ...`），与指标 shell 并发打刚恢复的 transport；③`device_info`、元素审查 UI dump 未走 `adb_io_lock`，与 5s `adb devices` 并发；④adb 重启/重连后因型号缓存未跨移除保留，下一轮自动补 `-l` 再碰设备。修复：指标改为设备稳定 20s 后单次采样（失败冷却 60s、重连重新计时），全部 shell 采样持 `adb_io_lock`；概览稳定 10s 后只自动读一次、重连不重读，手动刷新才重读；`device_info`/UI dump 统一持 IO 锁；型号缓存跨移除保留，重连不再触发 `-l`；新增 7 Python 回归用例与 7 条概览前端断言 |

### 第83轮 启动优化（PERF-083）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| PERF-083-01 | 中 | ✅ 已优化（83轮） | `backend/controllers/base.py`、`backend/controllers/commands.py`、`frontend/index.html`、`frontend/js/app.js`、`main.py` | **启动耗时收敛**（承接第 66/68 轮遗留「load 0.92s 但 boot 到 7s」）：①`boot()` 曾同步创建 PowerShell 会话（`boot.session_ok` 2.1s）再推 booted，界面与设备首刷被一起挡后两秒 → 改为先推 booted/设备快照、先启动设备首刷与自动轮询，会话由后台 worker 预热；预热期点命令由执行 worker 等待会话就绪后继续（单飞锁 + 完成事件，不重复起进程、不再误报「会话尚未初始化」）；②前端启动链先 `await default_save_dir()`（桥接卡死时最多白等 5s）才调 `boot()` → 改为并发获取，booted 载荷直接用 `save_dir_effective` 回填保存目录；③`waitForApi`/`waitForApiMethod` 首检立即执行、轮询 50ms（桥接就绪后不再空等整轮）；④前端新增 `__adbdcTiming` 启动分段计时（inline/eval/start/api/bootCall/bootRequest/bootResponse/booted），随 `frontend.report` 与 `boot.bridge_probe` 落盘，后续现场日志可定位剩余耗时归属；新增 2 个后端用例、21 条 `boot_fast_start` 断言并强化 1 条 `boot_stuck_connection` 断言 |

### 第84轮 Monkey 设置持久化与应用列表首次自动加载（UX-084）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-084-01 | 低 | ✅ 已优化（84轮） | `core/prefs.py`、`frontend/js/app.js`、`tests/frontend/monkey.test.cjs`、`tests/test_core_prefs.py` | ①Monkey 页参数此前全是会话内状态，重启后回默认：config.json 新增 `monkey_settings`（JSON 对象字符串，STR_KEYS 校验），记录模式、已选应用包名、含系统应用、事件数 / 时长 / 间隔 / 种子 / 日志等级、同步 Logcat、12 项高级事件占比与忽略选项；change 即时落盘、文本 / 数字 input 300ms 防抖、启动测试前强制落盘；启动时在 `switchToolTab` 前回填（手改坏 JSON 静默回退默认），回填不写盘。②应用列表此前进入 Monkey 页需先手动点「读取应用列表」：首次进入且指定应用模式、已有受控设备时自动请求一次；无设备 / 全系统模式不消耗机会，设备到达或切回指定应用时补触发；每次会话只自动一次，切走再切回不重复，手动按钮仍强制刷新，在途请求后再触发合并补刷。新增 1 后端用例 + Q/R 两组 24 条前端断言 |

### 第85轮 设备卡指标定时刷新 + 概览联动 + 保存目录模块精简（UX-085）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-085-01 | 中 | ✅ 已修复（85轮） | `backend/controllers/devmetrics.py`、`frontend/index.html`、`frontend/js/app.js`、`tests/test_backend_devmetrics.py`、`tests/frontend/side_overview.test.cjs` 等 | ①第 82 轮把设备卡 CPU/内存/温度采样改成「稳定 20s 后仅一次」，运行中不再更新、概览刷新也不带动小卡。现恢复低频定时刷新：稳定 20s 首采，成功后每 10s 周期采样（仍持 `adb_io_lock`、命名 worker 防叠加），失败 60s 冷却后重试，重连重等稳定窗口；新增 `refresh_device_metrics(serial)`（离线返回 busy/不在线由前端检查提示）强制单台采样；前端侧栏概览点「刷新」时先等 `device_overview` 释放锁，再调指标刷新，用 `device_metrics` 事件同步更新上方设备小卡。②文件页与 Logcat 页移除冗余「保存目录」模块，仅保留工具页与设置-配置两个入口实时镜像，Logcat 缓冲区选择保留；相关前端测试同步改为验证两入口与无重复模块。新增 3 个后端调度/手动刷新用例并更新对应前端断言 |

### 第86轮 移除顶部状态胶囊 + 日志条固定单行收窄（UX-086）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-086-01 | 低 | ✅ 已优化（86轮） | `frontend/index.html`、`frontend/css/app.css`、`frontend/js/app.js`、`tests/frontend/status_ticker_modal.test.cjs` 等 | ①删除顶栏右上角独立「连接中… / 已就绪」胶囊 `#pill` 及 `.pill` 样式、`setPill` 函数/调用点，启动状态反馈并入已有 `pushStatus`（#status 与顶栏日志条），为顶部 tab 区让空间。②日志条取消跑马灯：删除第二复制轨道、`ticker-track`/`rolling`/`ticker-scroll` 动画与多条拼接，固定单行显示最近一条（与 `#status` 最后一行一致），超长 CSS 省略号；语义色 LED、计数与点击弹窗保留。③宽度由 `clamp(180px,30vw,420px)` 收窄为 `clamp(120px,18vw,260px)`（窄窗 `clamp(96px,16vw,180px)`）。同步更新启动完成判定为 `__adbdcBootStage === "booted"` 及日志条断言 |

### 第87轮 设备卡指标采样 subprocess 属性修复（RUNTIME-087）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| RUNTIME-087-01 | 高 | ✅ 已修复（87轮） | `backend/controllers/devmetrics.py`、`tests/test_backend_devmetrics.py` | 用户反馈第 85 轮后左侧设备小卡 CPU / 内存仍一直显示 `--`。根因：`_read_dev_snapshot()` 误用 `self.subprocess.run(...)`，但 `WebApi` 实例没有 `subprocess` 属性，每次采样抛 `AttributeError` 后被外层 `except Exception` 当超时静默吞掉返回 `None`，`device_metrics` 事件永不发出；此前单测因假件手写 `api.subprocess` 掩盖了该问题。修复：改为导入并调用模块级 `subprocess.run`（与 `deviceinfo.py` 等控制器一致）；测试改用模块级替身，并新增回归用例断言无实例属性时 `_read_dev_snapshot` 仍返回有效快照 |

### 第88轮 手动刷新设备卡指标被同名 worker 去重吞请求（RUNTIME-088）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| RUNTIME-088-01 | 中 | ✅ 已修复（88轮） | `backend/controllers/devmetrics.py`、`tests/test_backend_devmetrics.py` | 第 85 轮「概览刷新联动小卡」的 `refresh_device_metrics()` → `_kick_dev_metrics(force=True)` 与自动采样共用命名 worker `dev_metrics`。当自动 worker 仍在运行时，`Workers.spawn` 按设计去重、本次手动请求只落进 pending 不被执行；而 `_kick_dev_metrics` 又把目标 `next_at` 无条件写成 `now+60s` 冷却占位，下一轮 5s 轮询被挡住——用户点刷新后指标最长 60s 不更新。修复：写占位前探测 `workers.is_running("dev_metrics")`，worker 忙则保持 `next_at=0`，让下轮重新 kick 补采 pending。新增 2 项回归用例（带 `is_running` 替身复现真实去重路径，修复前均失败）。与第 87 轮 subprocess 属性缺陷并存、互不相同 |

### 第89轮 启动加载优化推进：两段式启动器换成 C 原生程序（PERF-089）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| PERF-089-01 | 中 | ✅ 已优化（89轮） | `native/launcher/`（launcher.c / miniz.c / CMakeLists.txt）、`build.py`、`.github/workflows/*.yml`、`tests/test_native_launcher.py` | 承接第61轮「拉取已解压缓存」方案、第63轮因 PyInstaller 外壳自身约 8MB + 疑似 EDR 拦截而回退为可选实验的遗留。把启动器换成 C99 原生程序（静态内嵌 public-domain miniz v114 解压，零 DLL 依赖）：读 footer 自检 → 比对 `.payload.json` 缓存 → 命中直接拉起内层程序 → 未命中才解压到 staging 再原子改名；保留防 zip slip / 缓存自愈 / 临时目录回退 / 退出码透传 / `ADCDC_PROGRAM_DIR` 注入 / launcher.log。产物从约 8MB 降到几十 KB（实测 gcc 110KB），分发体积基本等于载荷，原生 exe 不释放 `_MEI` 临时目录、降低 EDR 误判风险。`build.py` 新增 `--mode native-launcher`（`--launcher` 指向它，旧外壳改 `--py-launcher`）；CMake 用 /MT+/utf-8+windowed；CI 两份 workflow 加 MSVC 编译步骤。默认仍保持 single-file onefile（现场 EDR 未复验）。新增 11 项 gcc 端到端测试。与第83轮 boot 链减负、第61/63轮同属启动优化主线但改动层面不同 |

### 第90轮 二次启动提速：CI 主包改用原生启动器 + onefile 回退包（PERF-090）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| PERF-090-01 | 中 | ✅ 已修复（90轮） | `.github/workflows/build.yml`、`release.yml`、`build.py`、`README.md`、`tests/test_build.py`、`tests/test_ci_native_gate.py` | 用户实测二次启动约 10 秒并上传日志。逐段对上代码后确认唯一可安全撬动的是 `process_age` 1.75~1.93s（onefile 每次整包解压）——第89轮做好的原生启动器（缓存命中省 ~1.6s）此前没进发布包，CI 仍 `--onefile`。本轮把两份 workflow 主包构建改为 `--mode native-launcher`（单 exe 形态不变），同发版额外打 `--onefile` 回退包（`--dist-suffix _fallback`），应对第63轮联软 EDR 现场未复验的风险。回退包名 `..._win64_fallback.zip` 不命中 `ASSET_SUFFIX`，`pick_asset` / `latest.json` 仍只选主包，自动更新不受影响。`build.py` 加 `suffix` 参数与 `--dist-suffix`；README 同步。新增回退包不被更新器误选测试 + CI 双包闸门断言适配。评估后未改投屏探测（异步、不挡界面，收益不抵回归风险）。全量 2246 passed / 1 skipped，前端 133 文件 0 失败。待推送复核 CI |

### 第91轮 启动器三级自救：缓存不可用绝不抛错给用户（REL-091）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| REL-091-01 | 高 | ✅ 已修复（91轮） | `native/launcher/launcher.c`、`launcher.py`、`README.md`、`tests/test_native_launcher.py`、`tests/test_launcher.py` | 用户在带联软 EDR 的机器（exe 位于 `C:\UniAccessAgentDownloadData\`）运行原生启动器主包，弹窗「运行环境解压失败，缓存目录不可用」。`launcher.log` 显示 `%LOCALAPPDATA%` 与 `%TEMP%` 两级缓存全被拦，且失败无任何原因记录、无法取证。修复：①解压位置扩为三级自救链（默认缓存 → 系统临时目录 → **程序所在目录**，launcher.log 可写在这里、可写性已被现场证明），任何一级成功即用，绝不抛错给用户；②C 启动器 staging→target 原子改名被拒时降级为直接解压到目标目录（部分安全软件专拦「先写 exe 再改名」特征，这可能是现场两处均在同一秒失败的真正根因）；③每步失败（建目录/解压条目/写标记/改名/校验）带 `GetLastError`/`errno` 落 `launcher.log`；④弹窗文案改为指明已尝试的三个位置并指向日志；⑤Python 侧同步三级链（原只捕 `PermissionError`），并修复降级后 `cleanup_old` 仍清默认根目录的不一致。新增 C/Python 各 1 项「默认根+临时目录全被拦（普通文件充当根，mkdir 必然 ENOTDIR）→ 自救到程序目录」端到端回归。全量 2248 passed / 1 skipped |

### 第92轮 载荷条目全部 ASCII 化：启动失败根因闭环（REL-092）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| REL-092-01 | 高 | ✅ 已修复（92轮） | `build.py`、`使用说明.txt`→`USER_MANUAL.txt`、`backend/controllers/base.py`、`tests/test_launcher.py`、`tests/test_build.py`、`FIX_NOTES.md` | 第 91 轮三级自救版暴露真正根因：中文 Windows 上 C 启动器以 ANSI（GBK）代码页调文件 API，UTF-8 的内层 exe 名「ADB设备指令台.exe」映射失败，Win32 1113（ERROR_NO_UNICODE_TRANSLATION），三处缓存位置全挂在这唯一的中文名条目上（目录创建均成功）——**EDR 从未拦截，前两轮「缓存目录不可写」全是该 bug 误标**。修复：`build.py` 加 `PAYLOAD_EXE_NAME = "ADBDeviceCommander.exe"`，`make_payload_zip` 把内层主程序条目一律改写为 ASCII 名、清单同步；启动器动态读 exe 名零改动；对外 exe 名不变，用户不可感知。修复分三步：①内层主程序改写为 ASCII 名 `ADBDeviceCommander.exe`（对外 exe 名不变）；②对 CI 发布包实物解析验证时逮到第二个中文名条目 `_internal/使用说明.txt`（`--add-data` 打进载荷、运行时读取）——源文件重命名为 `USER_MANUAL.txt`，`BUNDLED_DATA` 与 `get_manual()` 的 resource_path 同步；③其余非 ASCII 条目从警告升级为构建期硬失败（RuntimeError），绝不发坏包。新增 2 项回归用例；全量 2251 passed / 1 skipped（时序受扰用例单独复跑通过）|

---

## 四、待办清单（下一轮目标）

按优先级排序，每轮聚焦 1-3 项，完成后更新本清单并推送。

- [x] **P1** 深入审查 `core/clipboard.py` 全文 —— 第2轮完成，防护完善
- [x] **P1** 审查 `backend/scrcpy_service.py` / `mirror_service.py` —— 第2轮完成，进程调用与帧服务安全
- [x] **P1** 审查 `core/apk.py` / `ui_dump.py` —— 第2轮完成，XML 三闸防护；MD5 加固见 AUDIT-002
- [x] **P2** 审查 `backend/logcat_service.py` + `core/logcat.py` —— 第3轮完成，子串匹配无 ReDoS
- [x] **P1** 继续推进启动优化（boot 异步预热会话 + 前端启动链减负 + 分段计时）—— 第83轮完成，详见 PERF-083-01
- [x] **P1** Monkey 设置持久化 + 应用列表首次进入自动加载 —— 第84轮完成，详见 UX-084-01
- [x] **P1** 设备卡指标定时刷新 + 概览刷新联动 + 移除文件/Logcat 保存目录模块 —— 第85轮完成，详见 UX-085-01
- [x] **P1** 移除顶部「已就绪」胶囊 + 日志跑马灯改固定单行最近一条并收窄 —— 第86轮完成，详见 UX-086-01
- [x] **P1** 设备卡指标始终显示 `--`：修复采样误用不存在的 `self.subprocess` —— 第87轮完成，详见 RUNTIME-087-01
- [x] **P2** 审查 `backend/mf_capture_service.py` / `mf_native.py` —— 第3轮完成，签名校验+边界检查
- [x] **P2** 通读 `backend/screen_service.py` / `settings.py` / `commands.py` —— 第3轮完成，防护完善
- [x] **P2** 审查 `native/*.cpp` —— 第3轮完成，内存边界正确
- [x] **P3** 审查 `tools/*.py` —— 第4轮完成，push_github 令牌打码完整；清理本地 remote URL 明文 token（AUDIT-003）
- [x] **P3** 审查剩余 controllers 与 `main.py` 启动异常处理 —— 第4轮完成，崩溃兜底静默兜底完善
- [x] **P3** 审查低危工具模块（filelock/tmpfiles/longpath/imgbytes）—— 第4轮完成，删除/路径边界严谨
- [x] **第5轮** 补齐 25 个 ⚠️/🔲 模块（diag/record/命令/音频/设备服务/基础设施/剩余 controllers，共 8185 行）—— 第5轮完成，均防护完善、无代码缺陷
- [x] **第6轮** 性能专项审查 —— cProfile 实测全热路径、A/B 复测否决 2 个无收益优化、建立 3 项吞吐基准门禁（PERF-001）
- [x] **第7轮** 性能深挖 —— 定位并修复 UI 树 XPath 同级消歧 O(n²) 缺陷（PERF-002），宽列表 1600 节点 4s→62ms，输出逐字不变，新增 2 回归测试
- [x] **第8轮** CI 修复 —— 定位并修复近 10 次 CI 全红根因：pyflakes 报 2 处 `import time` 遮蔽（CI-001），删除冗余 import 后门禁归零，实测 `test` job 全绿
- [x] **第9轮** CI 修复 —— `test` job 转绿后暴露 windows job 首次执行的 native 编译错误（CI-002 `SPEAKER_MONO`），改用标准常量 `SPEAKER_FRONT_CENTER`，实测整个 run `47731088496` 全绿
- [x] **第10轮** UI 改进（用户反馈）—— 元素审查无效图回退占位图（UI-001）、设备截图加占位图（UI-002）、关于页配置项迁到配置 tab（UI-003）；新增 26 断言测试，前端 122 文件全过
- [x] **第11轮** 运行时缺陷修复（用户实测）—— monkey 后元素审查超时：后端 uiautomator 忙碌自恢复 + 前端解除 15s 门禁误报（RUNTIME-001）；新增 3 后端 + 4 前端断言，全量测试与静态检查全绿
- [x] **第12轮** 运行时缺陷修复（用户实测）—— 事件数与时长界面互斥联动（RUNTIME-002）：输入即清空对方 + 激活态高亮 + 参数兜底；更新帮助文案；新增 13 前端断言，全量测试与静态检查全绿
- [x] **第13轮** 交互改进（用户实测）—— 指令台 Tab 路径补全（UX-001）：后端新增 `cmd_cwd`/`cmd_complete` + `core/path_complete.py`，前端双轨补全（命令名本地 / 路径后端）+ 候选条 UI + prompt 完整路径（title + hover）；新增 13 后端 + 26 前端断言，全量测试与静态检查全绿
- [x] **第14轮** 交互改进（用户实测）—— 元素审查树残留 + 属性拖选复制（UX-002/003）：采集失败清空旧树/属性/截图，属性与 XPath 放开 user-select 使拖选复制生效；新增 16 前端断言（116 通过），全量测试与静态检查全绿
- [x] **第15轮** 运行时缺陷修复（用户实测）—— 打开程序后已连接 adb 设备掉线（RUNTIME-003）：启动预热不再无条件 `adb start-server`，先 TCP 探测 server 在不在，在则跳过（避免 adb 杀掉在用 server 踢掉设备），不在才拉起；新增 3 断言，全量测试与静态检查全绿
- [x] **第46轮** 增量复审 —— 路径补全未闭合左引号导致目录绝对化失败（AUD-046-01）：左右引号分别剥离，`cd "D:\Program Files\Gi<Tab>` 可正常出候选；补 1 用例，全量测试与静态检查全绿
- [x] **第47轮** 增量复审 —— ① `root_state` 把非数字 `id -u` 输出当「确认未 root」，会让 `adb unroot` 被误跳过（AUD-047-01）；② 重复下载时先查净化名，返回上次旧文件而非本次新内容（AUD-047-02）；补 3 用例，全量测试与静态检查全绿
- [x] **第48轮** 用户实测设备掉线 —— ① `_poll_devices` 不看 returncode，adb 客户端失败（stdout 空）被当成「设备全拔了」，宽限 15s 后移除在线设备（AUD-048-01）；② 连续失败后的 `adb start-server` 自愈可能杀掉仍在服务的忙 server，掐断在途连接与无线设备（AUD-048-02）；补 2 用例，全量测试与静态检查全绿
- [x] **第49轮** 轮询链路复审 —— ① 「第一次成功但为空 + 第二次超时」被当成确认掉线（旧实现保留最后一次非 None 输出），改为仅最后一次成功返回空才接受，否则整轮失败保留快照（AUD-049-01）；② 互斥/定时用墙钟，NTP 改时会造成并发刷新或卡死信号不触发；且自动轮询按「本轮开始+5s」排期，adb 超时后会连轴刷新，改为 monotonic + 以本轮结束时刻排下一轮（AUD-049-02）；补 1 用例，全量测试与静态检查全绿
- [x] **第50轮** 轮询诊断/切换安全 —— ① 客户端与 adb server 版本不一致时 stderr 被丢弃，用户只看到设备反复掉线却不知根因，改为识别并一次性告警（AUD-050-01）；② `_do_switch_adb` 先 kill-server 再应用新路径，目标目录被删/无 adb.exe 时会让设备白白掉线且新 server 起不来，改为先校验目标、不可用直接拒绝；移除生效项时回退到第一个真正可用的候选（AUD-050-02）；补 3 用例，全量测试与静态检查全绿
- [x] **第51轮** 投屏生命周期复审 —— `ScrcpyLauncher._spawn` 在「摘掉 `_spawning`」与「登记 `_procs`」之间释放过锁，`close_all` 恰好此时进来会两边都收不到该句柄，关窗后留下占着 adb 输入的孤儿 scrcpy 窗口；改为登记前复查关闭标记、命中则就地 terminate 并清理日志（AUD-051-01）；补 1 用例，全量测试与静态检查全绿
- [x] **全仓库审查（安全 5 轮 + 性能 2 轮 + CI 2 轮 + 运行时 3 轮 + 交互 2 轮）完成** —— CI 已恢复全绿；后续如代码更新再按需增量复审

---

## 五、更新日志

| 日期 | 轮次 | 更新内容 | 提交 |
|------|------|----------|------|
| 2026-12-17 | 56（CI 遗留异常修复）| 复核远程 CI 最近 30 次 run：当前 HEAD `614bc56` 的 build run `49991462142` 全绿，但 release run `49980735759` 曾失败，根因是 `test_auto_report_once_per_run` 的竞态——`_monkey_worker` 在收尾前置 `done=True`、报告在 `finally` 最后写，用例只等 `done` 就断言 `report_file`，偶发读到空串（同提交 build run `49976106116` 通过，本地用 CI 同款环境稳定复现）。按同文件其它报告用例约定补上「等报告落盘再断言」，本地连跑 6 次全过。另两次历史失败（前端 save_dir_pick `49970265691`、`49731624001`）对应提交已被后续 revert/修复覆盖，当前 HEAD 不复现，无需改动。本轮仅改测试，不动产品代码。 | 本轮提交 |
| 2026-12-17 | 73（UI：元素审查联动 + 设备栏全局层级，用户实测）| 用户两点反馈：①「元素审查右侧图片上点击，左侧元素树应同步联动」；②「已连接设备列表是全局的，但排版看起来像在『设备指令』tab 之下、属于内部项，需以资深 UI 视角优化」。①根因：`selectUiNode(order, true)`（点图命中）虽高亮树行，但深层节点默认折叠（`depth>=3`）、搜索态 `is-hidden` 时命中行根本不在 DOM，且从未把行滚动到可视区——「点图定位」看不到联动。修复：新增 `revealUiNodeInTree()`，点图命中后展开命中节点全部祖先、必要时清掉把它隐藏的搜索过滤、diff 重渲染，并把树行 `scrollIntoView` + 高亮（与「树点选时把框滚到可视」对称）。②审视结论：设备栏 DOM 里本就跨 tab 常驻，但与内容面板同用圆角卡片材质、又紧贴「设备指令」tab 下方，按格式塔邻近性被误读为该页内部项。修复把它提升为「框架层」：头部加「全局」作用域徽标（含跨页 title）、副标题改 GLOBAL / DEVICES、左缘磷光青导能轨 + 渐变表面与内容面板分层，折叠窄轨隐藏徽标保留导能轨；DOM 结构与折叠/铭牌/拖动约定均不变。新增 `ui_inspector.test.cjs` 2 场景（折叠祖先展开+行高亮、搜索过滤下点图清过滤现身）+ 新 `device_sidebar_global.test.cjs`（14 断言）。真实 Chromium 截图确认头部不挤压、导能轨与徽标到位。前端 129 文件全绿，Python 全绿，pyflakes/ruff 全绿。 | 本轮提交 |
| 2026-12-17 | 75（用户想法：设备栏抽离为整体左右布局 + 卡片指标小卡）| 用户提出两点想法并要求评估后实现：①把左侧设备栏大块抽离到最外层，程序形成整体左右布局，直观体现全局性；②列表区改小卡，增加内存 / CPU / 温度，刷新率与在线状态一致，尽量低开销不影响车机。①布局：把 `.device-sidebar` + `.splitter` 提到最外层 `.main-row`（贯穿窗口全高），右侧新增 `.app-main` 包住 `header.topbar + main.content`；保留 `.main-row` 类名使折叠 / 铭牌 / 拖动逻辑零改动，同步更新 `layout_resizable` / `device_sidebar_global` 两条结构断言。②指标：新增 `backend/devmetrics.py`（一次 `adb shell` 取全 `/proc/stat` 首行 + `/proc/meminfo` 前 8 行 + `dumpsys battery` 温度一行；命令内无 sleep，CPU 用跨刷新周期差分；复用 `perf_service` 解析纯函数）+ `DeviceMetricsMixin`（跟随 5s 在线刷新节奏、命名 worker 去重防叠加、跳过 perf 监控中的设备、单台 3s 超时、失败静默保留旧值、掉线清基线）→ 推 `device_metrics` 事件；前端设备卡改 grid 两行小卡，底部通栏三枚指标格（CPU / 内存 / 温度），事件只改三格文本不重建卡片，离线 / 无数据回落占位符并弱化；perf 监控中的设备由 `perfIngestOne` 把最新采样点回填卡片。新增 `tests/test_backend_devmetrics.py`（10 用例）+ `tests/frontend/device_card_metrics.test.cjs`（19 断言）。真实 Chromium 截图确认全高左栏 + 指标完整不截断；前端全量 130 文件、Python 全量、pyflakes/ruff 全绿。 | 本轮提交 |
| 2026-12-18 | 76（维护：文档归档 + 日志落盘预算收紧）| ①文档归档：`FIX_NOTES.md`（812KB→78KB）与 `AUDIT_CHECKLIST.md`（90KB→30KB）的旧轮次按「只搬运不改写」整段搬到 `docs/archive/`，新增 `docs/archive/README.md` 写明滚动窗口与归档约定，主文件只留最近轮次 + 归档指针；归档目录加入 `build.py` / `tools/package.py` 排除表，不进源码分发包。②运行日志：`_MAX_FILE_BYTES` 32MB→8MB、`_KEEP_DAYS` 7→5（最坏占用 224MB→40MB），内存环形缓冲 2000 行与逐行 flush 保持不变。③实测确认「精简注释提速」不成立（Python 编译期 / JS 解析期即丢弃），未动注释。④顺带修掉更新日志表格断行与「进度总览」巨型单元格。新增 3 处回归断言。 | 本轮提交 |
| 2026-12-18 | 77（用户反馈：命令成功误报失败 + 截图未授权指引 + 界面交互美化）| ①`adb shell auth` 输出 `success: shell success!!` 但厂商退出码 126 导致右上角误弹「命令失败」：ShellSession 记录当前命令输出快照，失败判定识别「最后一行明确成功且无失败措辞」时按成功处理（指令输出留一行说明），不弹错误 toast、不计失败条数。②截图权限拒绝（未 root/remount）时追加明确授权步骤与当前 root 状态探测（未 root / 已是 root 但仍被拒 / 无法确认），截图页新增可折叠授权指引，长错误 toast 限高滚动。③界面精修：工具卡/面板层次、按钮与 tab 交互反馈、设备卡选中态、截图预览悬停、toast 语义渐变与长文本阅读、减少动画适配。新增 5 个 Python 回归用例；全量 Python 2212 passed / 1 skipped，前端 130 文件 0 失败，ruff 全绿。 | 本轮提交 |
| 2026-12-18 | 78（单设备侧栏空旷：设备概览 + 快捷操作）| 仅 1 台设备时侧栏设备卡下方改为「设备概览 + 快捷操作」：系统/SDK、分辨率/DPI、架构、电量/充电状态、存储已用/总量、连接方式（USB/无线）；快捷操作：立即截图（切工具页并触发 screenshot）、录屏、文件、Logcat、设备信息、无线调试、概览刷新。后端新增精简 `device_overview(serial)`，复用 `device_info` 解析但只回传 13 个展示字段；前端 60s 缓存、换设备/刷新重读、请求序号防乱序、失败 15s 冷却防重试风暴；多设备、0 设备与侧栏折叠自动隐藏，原有设备列表滚动/折叠/测试行为不变；设备回传值全部 `textContent` 防 XSS。新增 2 个后端回归用例与 `side_overview.test.cjs`（18 断言）。 | 本轮提交 |
| 2026-12-18 | 79（USB 已连设备开启无线连接失败）| ①`wifi_connect` 对 `offline` 不再立即判失败：轮询 `adb devices` 等握手完成（最长 6s），仍 offline 则 `adb disconnect` 清理残留后重连并再等 4s；②前端 `wifi_connect`/`wifi_enable` 调用超时由 15s 提到 45s，避免先弹「请求超时」再叠后端真实失败；③`core.wireless.parse_device_ips` 返回全部候选 IP，多网卡时 `wifi_enable` 在 `adb tcpip` 后从电脑侧探测可达端口，优先填入真正可达地址；④Windows 10060/中文「没有正确答复」映射为同网段/AP 隔离排查指引；⑤已开启提示改为等待 2~3 秒再连接。新增 5 个后端回归用例；全量 Python 2219 passed / 1 skipped，前端无线用例 50 断言通过，ruff 全绿。 | 本轮提交 |
| 2026-12-18 | 80（元素审查自动刷新时间改为固定 10 秒串行计时）| 取消 `ui-interval` 用户自选下拉（原 2/3/5/10 秒），固定 10 秒自动刷新，并改为「上一轮采集完成后才计时」的串行 `setTimeout` 调度，避免慢设备上请求重叠或长期卡在「正在采集…」；界面增加「每 10 秒」提示徽标；取消勾选立即清除定时器；更新 README 与前端测试（新增慢采集不重叠、取消停止、固定间隔断言）；`ui_inspector.test.cjs` 129 断言、`checkbox_switch_style.test.cjs` 74 断言通过 | 本轮提交 |
| 2026-12-18 | 81（单设备隐藏冗余设备选择与标签）| 新增 `syncSingleDeviceChrome()` 并在 `renderDevices` 调用：仅 1 台在线设备时隐藏元素审查设备下拉行（`#ui-dev-row`）及文件 / Logcat 实时监控 / 性能监控的「设备: xxx」标签（`#file-dev-now` / `#lc-dev` / `#perf-dev`）；0 台保留「未选设备」提示，多台或 1 在线+离线时恢复显示；隐藏元素审查下拉仍自动选中唯一设备且不触发采集；新增 `single_device_chrome.test.cjs` 16 断言，相关 6 个前端回归文件全部通过 | 本轮提交 |
| 2026-12-18 | 82（运行中设备反复掉线根因修复）| 根因：空闲态唯一额外打设备的操作是 `DeviceMetricsMixin` 每 5s 的 `adb shell` 指标采样（且未持 `adb_io_lock`），叠加单设备概览在设备事件后立即自动发重型 `device_info` shell、UI dump 未与轮询互斥、重连后型号未缓存触发 `-l` 属性查询。修复：①指标稳定 20s 后才单次采样，失败冷却 60s，重连清空重新等窗口；②所有指标 shell 持 `adb_io_lock`，拿不到跳过不阻塞轮询；③`device_info` / UI dump 统一持 `adb_io_lock`，避免 `shell + adb devices` 并发；④型号缓存 `_model_cache` 跨移除保留，重连只走 `adb devices`；⑤侧栏概览改为稳定 10s 后仅自动读一次（显示「即将读取…」），之后仅手动刷新重读、重连不重读。新增 7 后端用例与 7 条前端断言；空闲态恢复为仅轻量 `adb devices` 轮询。 | 本轮提交 |
| 2026-12-18 | 83（继续启动优化：boot 不再等 PowerShell + 前端启动链减负 + 分段计时）| 承接第 68 轮遗留：①`boot()` 改为先推 booted / 设备快照并启动首刷/轮询，PowerShell 会话由后台 worker 预热；命令在预热期点击由执行 worker 等待会话就绪后执行（`_ensure_default_session` 单飞锁+完成事件，不重复创建、不误报未初始化）；②前端 `default_save_dir()` 并发获取不再挡在 `boot()` 前，booted 用 `save_dir_effective` 回填保存目录；③`waitForApi`/`waitForApiMethod` 首检立即执行、轮询 50ms（桥接就绪后不再空等整轮）；④新增 `__adbdcTiming` 分段计时随 `frontend.report` 与 `boot.bridge_probe` 落盘；新增 2 后端用例、21 条 `boot_fast_start` 断言并强化 1 条 `boot_stuck_connection` 断言。 | 本轮提交 |
| 2026-12-18 | 84（Monkey 设置持久化 + 应用列表首次进入自动加载）| ①config.json 新增 `monkey_settings`（JSON 对象字符串）持久化 Monkey 页全部设置：模式、已选应用、含系统应用、事件数/时长/间隔/种子/日志等级、同步 Logcat、12 项事件占比、忽略崩溃/ANR/安全异常、监控 native 崩溃；change 即时落盘、输入 300ms 防抖、启动前强制落盘；启动在切换工具子 tab 前回填，坏 JSON 静默回退默认且回填不重复写盘；②首次进入 Monkey 页（指定应用模式且已有受控设备）自动请求一次应用列表，无需先点按钮；无设备/全系统不消耗机会，设备到达或切回指定应用补触发；每次会话只自动一次、手动按钮仍强制刷新、在途再触发合并补刷。新增 1 后端用例与 Q/R 两组 24 条前端断言。 | 本轮提交 |
| 2026-12-18 | 85（设备卡指标定时刷新 + 概览联动 + 移除文件/Logcat 保存目录模块）| ①`DeviceMetricsMixin` 恢复低频周期：稳定 20s 首采、成功后每 10s 刷新、失败 60s 退避重试、重连重置，保持 `adb_io_lock` 与命名 worker；②新增 `refresh_device_metrics(serial)` 强制单台采样（离线拒绝，前端检查 ok 提示），概览刷新按钮先等 `device_overview` 释放锁再触发，通过 `device_metrics` 事件同步更新上方设备卡；③文件页与 Logcat 页移除重复「保存目录」模块，保留工具 / 设置-配置两入口镜像与 Logcat 缓冲区行；相关用例同步更新。新增 3 后端用例 + 2 条概览联动断言。 | 本轮提交 |
| 2026-12-18 | 86（移除顶部「已就绪」胶囊 + 日志跑马灯改固定单行最近一条并收窄）| ①删除 `#pill`、`.pill` 样式与 `setPill` 调用，启动反馈统一走 `pushStatus`；②`#status-ticker` 删除复制轨道/滚动动画/多条拼接，固定显示 #status 最后一行，超长省略号；③宽度 `clamp(180px,30vw,420px)`→`clamp(120px,18vw,260px)`，窄窗 `clamp(96px,16vw,180px)`；同步更新启动等待用例与 `status_ticker_modal` 31 断言。 | 本轮提交 |
| 2026-12-18 | 87（设备卡 CPU / 内存 / 温度始终为 `--` 的根因修复）| 根因：`DeviceMetricsMixin._read_dev_snapshot()` 用 `self.subprocess.run(...)`，但 `WebApi` 无 `subprocess` 实例属性，每次采样抛 `AttributeError` 被 `except Exception` 静默吞成 `None`，`device_metrics` 永不广播；单测假件手写了 `api.subprocess` 掩盖问题。改为调用模块级 `subprocess.run`；测试改用模块级替身并新增无实例属性回归用例。 | 本轮提交 |
| 2026-12-18 | 88（主动审查：手动刷新指标被 worker 去重吞请求修复）| 定位 `refresh_device_metrics()` 与自动采样共用命名 worker `dev_metrics`：自动 worker 未结束时 `spawn` 被去重，手动请求只进 pending 不执行，且 `next_at` 被写成 60s 冷却挡住下一轮轮询——指标最长 60s 不更新。`_kick_dev_metrics` 写占位前探测 `is_running("dev_metrics")`，worker 忙则保持 `next_at=0` 让下轮补采；新增 2 项回归用例复现真实去重路径（修复前均失败）。全量 Python 2234 passed / 1 skipped | 本轮提交 |
| 2026-12-21 | 89（启动加载优化推进：两段式启动器换成 C 原生程序）| 承接第61/63轮「拉取已解压缓存」遗留，把 8MB 的 PyInstaller 启动器外壳换成几十 KB 的 C 原生程序（`native/launcher/`，静态内嵌 miniz 解压，零 DLL 依赖）：footer 自检 / 缓存比对 / staging 原子解压 / 防 zip slip / 退出码透传 / ADCDC_PROGRAM_DIR 注入 / launcher.log 全部保留；`build.py` 新增 `--mode native-launcher`（`--launcher` 指向它，旧外壳 `--py-launcher`），CMake 用 /MT+/utf-8+windowed，CI 加 MSVC 编译步骤；默认仍是单文件 onefile。新增 `tests/test_native_launcher.py` 11 项 gcc 端到端 | 本轮提交 |
| 2026-12-21 | 90（二次启动提速：CI 主包改用原生启动器 + onefile 回退包）| 用户实测二次启动约 10 秒并上传日志。逐段对上代码后锁定唯一可安全撬动的一段：`process_age` 1.75~1.93s 是 onefile 每次整包解压，第89轮做好的原生启动器（缓存命中省 ~1.6s）此前没进发布包。两份 workflow 主包构建改为 `--mode native-launcher`（单 exe 形态不变），同发版额外打 `--onefile` 回退包（`--dist-suffix _fallback`）应对第63轮 EDR 未复验风险；回退包名不命中 `ASSET_SUFFIX`，更新器/`latest.json` 仍只选主包。`build.py` 加 `suffix` 参数与 `--dist-suffix`，README 同步。新增回退包不被更新器误选测试 + CI 双包闸门断言适配。评估后未改投屏探测（异步、不挡界面、收益不抵回归风险）。全量 2246 passed / 1 skipped，前端 133 文件 0 失败 | 本轮提交；CI 复核 build run 50745135417 两 job 全绿：主包 `v2026.1221.0315_win64.zip`（14.7 MB，1 个文件=原生启动器 exe）与回退包 `_win64_fallback.zip`（14.6 MB，1 个文件=onefile exe）均按预期产出，SHA256 对两包各自生成，无失败步骤 |

| 2026-12-21 | 91（启动器三级自救：缓存不可用绝不抛错给用户）| 用户在带联软 EDR 的机器运行原生启动器主包，`%LOCALAPPDATA%` 与 `%TEMP%` 两级缓存全被拦，弹窗「缓存目录不可用」且无任何失败原因日志。修复：解压位置扩为三级自救链（默认缓存 → 临时目录 → 程序所在目录，任何一级成功即用）；C 启动器原子改名被拒时降级为直接解压到目标目录；每步失败带系统错误码落 `launcher.log`；弹窗文案指明已尝试位置并指向日志；Python 侧同步三级链并修复降级后 `cleanup_old` 仍清默认根的不一致。新增 2 项端到端回归。全量 2248 passed / 1 skipped | 本轮提交；CI 复核 build run 50754795147 两 job 全绿无失败步骤：主包 `v2026.1221.0714_win64.zip`（14.7 MB）与回退包 `_win64_fallback.zip`（14.6 MB）均按预期产出 |

| 2026-12-21 | 92（启动失败根因闭环：载荷条目全部 ASCII 化）| 第 91 轮日志暴露真根因：三处缓存位置全在同一文件同一错误码上失败——中文文件名以 UTF-8 传给 ANSI 代码页文件 API，Win32 1113（ERROR_NO_UNICODE_TRANSLATION），**不是 EDR 拦截**。修复分三步：①`build.py` 加 `PAYLOAD_EXE_NAME`，内层主程序条目改写为 ASCII 名、清单同步（对外 exe 名不变）；②发布包实物解析验证逮到第二个中文名条目 `_internal/使用说明.txt`，源文件重命名 `USER_MANUAL.txt` 并同步读取路径；③其余非 ASCII 条目升级为构建期硬失败。新增 2 项回归用例。全量 2251 passed / 1 skipped | 本轮提交（含第92轮补 `2f4cd5d`）；CI 全绿，发布包实物验证：`v2026.1221.0923_win64.zip` 载荷 116 条目全部 ASCII、内层主程序 `ADBDeviceCommander.exe`、说明文件 `_internal/USER_MANUAL.txt`，无任何非 ASCII 条目 |

> 第 1–55 轮的更新日志已归档到
> 第 1–55 轮的更新日志已归档到 `docs/archive/AUDIT_CHECKLIST-rounds-01-56.md` §二。

---

> **维护提示**：每完成一轮审查或修复，请同步更新「进度总览」「模块审查矩阵」「已修复缺陷台账」「待办清单」「更新日志」五个部分，并随代码一并提交推送到 `main`。

| 2026-12-22 | 93（启动失败根因闭环：拉起失败区分与三级回退）| 第 92 轮 ASCII 化后解压成功，但现场日志出现「内层程序退出，code=1」且同秒退出——若 Python 真抛异常 PyInstaller 模态弹窗会阻塞，故实为 `CreateProcessA` 拉起内层 exe 失败（EDR 拦截从 `%LOCALAPPDATA%` 执行释放文件），旧实现把拉起失败直接当作退出码 1 且不回退。修复：`launch_child` 用 `launched/spawn_err` 区分拉起失败与退出码并保留 `GetLastError`；拉起失败纳入「缓存→临时→程序目录」三级回退；改用宽字符 `CreateProcessW` 规避 ANSI 1113；Python 启动器同步捕获 `Popen` 的 `OSError` 回退。新增 2 项回归（C gcc 端到端 + Python 侧），`tests/test_launcher.py tests/test_native_launcher.py` 34 passed | 本轮提交 |

| 2026-12-22 | 94（CI 同时产出单文件版 + onedir 目录版）| 应用户要求，每次发版固定产出两种形态：主包保持原生启动器单文件版（`..._win64.zip`，自动更新指向），新增 onedir 目录版（`..._win64_onedir.zip`，整目录打包、解压即用、无运行期解压），移除旧 onefile 回退包。两份 workflow 构建命令改为 `--mode native-launcher --package --zip --require-native` + `--mode onedir --package --dist-suffix _onedir --require-native`；Release 附件同步替换；目录版后缀不命中 `ASSET_SUFFIX`，`pick_asset` / `latest.json` 仍只认主包。README、`build.py` 帮助文案同步；更新 `_fallback` 回归为 `_onedir` 并新增 onedir 打包端到端用例、CI 闸门断言 onedir 命令与附件。相关测试 102 passed | 本轮提交 |

| 2026-12-22 | 95（单文件版误删 config.json / commands.json 根因修复）| 现场日志 `拉起内层程序失败（err=3）` + 目录只剩运行中的 exe 与 3 行日志；根因为 Windows `FindFirstFileA` 枚举 `.`/`..` 而 `cleanup_old` Windows 分支漏跳过，`remove_tree("...\\runtime\\..")` 清空分发目录（更正第 93 轮 EDR 误判）。修复：Windows/POSIX `cleanup_old` 统一跳过 `.`/`..` 并只删 `is_cache_entry_name` 白名单（`<version>-<8hex>` / `.staging-*`）；`remove_tree` 拆出 `remove_tree_inner`，顶层入口仅允许白名单 basename；`launcher.py cleanup_old` 同步白名单；新增静态+端到端+Python 3 项防误删回归。全量 2255 passed / 1 skipped；防误删红线已写入 README 硬约束第 7 条与 AUDIT 使用规则第 7 条 | 本轮提交 |

| 2026-12-22 | 96（单文件版内层程序秒退 code=0：GUI 线程静默异常修复 + 可诊断化）| 启动器正常解压并拉起，但内层同一秒退出 code=0。根因：`webview.start(func=_theme_window)` 在建 WinForms 表单前就并发访问 `window.native.Handle`，句柄可能创建到错误线程导致 GUI 线程异常；.NET 线程异常不走 threading.excepthook 且 windowed `sys.stderr=None`，静默以 0 退出。修复：主题上色改挂 `events.shown` 且只走纯 Win32 按 pid/标题找窗；`webview.start()` 不再传 func；新增 shown 前返回的明确报错（崩溃日志+弹窗+退出 3）；windowed stderr 落盘 `logs/gui_stderr.log`。新增 3 项回归，全量 2258 passed / 1 skipped | 本轮提交 |

| 2026-12-22 | 97（单文件版放弃缓存，改为每次运行解压）| 现场仍见 AppData 缓存 staging 改名失败（err=5）→ 直接解压 → 内层秒退 code=0；按用户决定移除 `native/launcher` 的缓存/marker/staging/改名/三级回退/cleanup_old，改为每次启动在 `%TEMP%\ADBDeviceCommander\run\<version>-<8hex>` 重新解压、拉起内层后退出即删本次目录；保留删除白名单护栏（run_root 直接子目录 + `<version>-<8hex>`），无关文件与用户数据不碰；CI 继续同时产出 onedir 目录版。重写原生启动器测试 11 项，全量 2255 passed / 1 skipped | 本轮提交 |

| 2026-12-22 | 98（清理范围只限系统临时目录，绝不影响用户程序目录）| 按用户要求收紧删除边界：`native/launcher` 与 `launcher.py` 统一只在 `%TEMP%\ADBDeviceCommander\run\<version>-<8hex>` 下解压并退出清理；新增路径重叠检查（临时根与程序目录重叠直接拒绝启动/清理）；Python 启动器移除缓存与 `程序目录/runtime` 回退；程序目录里的用户文件 / 旧版本只读保留。两端补回归，全量 2257 passed / 1 skipped，ruff 通过 | 本轮提交 |

| 2026-12-22 | 99（`adb shell auth` 输出 success 仍误报失败修复）| 第77轮 `_output_reports_success` 仅匹配最后一行原文，真实输出带 ANSI/BOM/控制字符残留或尾部附注行时 `^success` 失配，仍报「命令失败（退出码126）」。修复：清洗 ANSI/不可见控制字符后从末行反向扫描，遇明确失败判失败、遇明确成功判成功、空洞附注行跳过（成功后报错仍失败）。新增 2 项回归，auth 相关 6 项通过，全量 2259 passed / 1 skipped，ruff 全绿 | 本轮提交 |

| 2026-12-22 | 101（快捷指令卡短按钮 ⋯ 菜单贴边显示不全修复）| 短名字命令按钮靠左/右边缘时，菜单默认右对齐 kebab 会横向伸出 `.cmd-groups` 被裁成「制/改/除」半截。修复：新增 `chipHorizontalBounds()` 探测横向裁剪祖先边界，`setChipMenu()` 展开时按菜单自然位置收敛并写入 `--chip-menu-shift`，CSS 用 `translateX` 平移，收起清除；新增左/右边缘与居中 4 项前端回归，`chip_menu_layer` 37 通过，前端全量 133 文件 0 失败，ruff 通过 | 本轮提交 |

| 2026-12-23 | 102（RPC 边界类型校验 + 分片上传残留清理 + CI 复核）| 复核远程 36 次 CI/CD 记录：HEAD `f1f6c5c` 的 build run `51006474349` 全绿，历史失败 `50985521186`（单测）与 `50979872942`（pyflakes）已在后续提交修复，无遗留未修复异常；删除冗余远程分支 `trae/agent-5RIofM`（无独有提交），保持单 main 分支。代码审查修复：① `core.monkey.normalize` 对非字典 `pct` 抛 AttributeError、单包字符串被拆成字符，改为可读错误 / 单元素归一；② RPC 边界（`run_custom` / `save_commands` / `file_list` / `_file_op` / `file_upload_chunk` / `wifi_disconnect` / `logcat_start` / `logcat_capture_start` / `logcat_stop` / `logcat_capture_stop`）对畸形 JSON 参数做类型校验，避免未捕获 TypeError/AttributeError/OverflowError；③ `core/tmpfiles` 补上分片上传 `adc_up_*.part` 清理前缀，防崩溃残留；④ 前端阈值弹窗 `min`/`max`/`value` 属性经 `escAttr` 转义。新增 `tests/test_backend_rpc_validation.py` 及 Monkey / tmpfiles / 前端阈值回归，全量 Python + 前端 133 文件 + pyflakes/ruff 全绿 | 本轮提交 |

| 2026-12-23 | 103（js_api 桥接层统一参数防线）| 复核远程 39 次 CI/CD 记录与分支：仅 `main`，HEAD `9a0d3ab` 的 build run `51258514572` 两 job 全绿，无遗留未修复异常。对 102 个公开 RPC 做 2664 次畸形参数全量探测，发现 22 个入口仍把 AttributeError / TypeError / OverflowError 抛过桥接层（第 102 轮逐入口修补未穷尽）。修复：① `WebApiBase._wrap_api` 增加参数异常兜底（仅 AttributeError / OverflowError / TypeError / ValueError → `{"ok": False, "reason": "参数格式不正确"}`，保留 `_rlog.error` 完整日志；系统级异常仍 log + re-raise，不改原语义）；② `_target_serials` 拒绝非文本 serial，消除 `wifi_enable(inf)` 一类把畸形值写进用户提示文案的路径。新增 19 项回归（含异常日志与系统异常透传断言），2664 次畸形调用未处理异常归零；全量 Python `2322 passed / 1 skipped`，前端 133 文件 0 失败，pyflakes/ruff 全绿 | 本轮提交 |
