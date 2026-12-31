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
| 累计审查轮次 | 114（编号口径：第 1–114 轮；每轮主题见「五、更新日志」，更早轮次明细见 `docs/archive/`） | 2026-12-28 |
| 累计修复缺陷 | 87 项 = 第 1–92 轮 74 项（安全 3 / 性能 2 / CI 2 / UI 3 / 运行时 3 / 交互 12 / 整洁 1 / 逐轮增量复审 18 + 第 74 轮安全复审 14 项 + 第 77–92 轮 27 项）+ 第 102 轮 4 项 + 第 103 轮 2 项 + 第 104 轮 1 项 + 第 105 轮 4 项 + 第 106 轮 1 项 + 第 107 轮 1 项 + 第 108 轮 1 项 + 第 109 轮 1 项 + 第 110 轮 1 项 + 第 111 轮 1 项 + 第 113 轮 1 项；明细见「三、已修复缺陷台账」与归档 | 2026-12-28 |
| 累计修复提交 | `d2f507a`、`7f143b8`、`e884fbd`、`14a5779`、`79788b6`、`999449b`、`bc6a115`、`90778a6`、`0dfbfc9`、`00752a6`、`c8d7282`、`a86c1d7`（详见 git log；其中 `e3cc5ce`/`a5aed26` 为 CI 自动发版提交） | 2026-12-18 |
| 已完整审查模块 | 见下方矩阵 ✅/🔧/⏭️（**全部模块已逐文件覆盖**；第6/7轮新增性能维度） | — |
| 待审查 / 部分审查模块 | 无 | — |
| 最近一次全量测试 | Python `2357 passed / 1 skipped`（第114轮 MonkeyTest 融合 8 项后端/核心回归）；前端 136 个文件、0 失败（新增黑白名单/异常现场 14 项断言） | 2026-12-28 |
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
| `prefs.py` | 配置读写 / 反序列化 | 中 | 🔧 | `json.load`，无危险反序列化；第105轮修 `sanitize_prefs` 对 `false`/`0.0` 等零值等价非法类型跳过纠正（改为类型+值严格比较）；第111轮把 `rec_logcat_narrow` 默认翻转为 `False`（默认全量保证录制日志完整） |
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
| `screen_service.py` | 截图 / 录屏 | 高 | 🔧 | 第3轮通读：文件名全 `safe_name` 净化、用户指定保存目录（桌面应用预期）、图片走 imgbytes 净化；第106轮修 `_wait_device_back` 等待超时改用单调时钟 |
| `logcat_service.py` | 日志抓取 | 中 | 🔧 | 第3轮通读：argv 执行、行缓冲落盘、path 来自目录对话框+安全文件名、无 ReDoS；第52轮复审：停止窗口、重连续写去重/缺口、写盘异常收尾均无误（写盘失败由 `except` 内 `break` 直接结束抓取，不会进入重启循环）；第106轮修重连等待、退避与消费循环相对计时改用单调时钟 |
| `scrcpy_service.py` | 投屏 | 中 | 🔧 | 第2轮通读：argv 传序列号、日志名 `safe_name` 净化、启动/关闭竞态有锁与 `_pending`/`_spawning` 状态机；第51轮修「摘掉 `_spawning` 后、登记 `_procs` 前关窗」竞态会漏收刚起的进程（AUD-051-01） |
| `mirror_service.py` | 镜像 | 中 | ✅ | 第2轮通读：进程调用全 argv、超时 kill 防孤儿；帧服务绑 127.0.0.1 且校验来源、URL 参数 quote |
| `mf_capture_service.py` / `mf_native.py` | 录屏（MediaFoundation）| 中 | ✅ | 第3轮通读：跨卷用 copy2、设备数据按 PNG 签名校验、缓冲区索引有边界检查 |
| `device_service.py` / `device_proc.py` | 设备管理 | 中 | 🔧 | 第5轮通读：subprocess 全 argv 列表、启停服务有超时；第48轮修「adb 客户端失败被当成设备全掉线」与「自愈 start-server 误杀忙 server」；第49轮修「空→超时」误确认掉线、墙钟定时导致并发/连轴轮询（AUD-048/049）；第53轮：失联宽限改为时间制，手动刷新不再消耗宽限（AUD-053-01）；第55轮：重启 ADB 期间暂停自动轮询，避免轮询/自愈与命令的 kill/start 抢 server（AUD-055-01） |
| `audio_service.py` | 音频 | 低 | ✅ | 第5轮通读：Popen tinycap 全 argv、DEVNULL 防管道阻塞、wait 回收僵尸、孤儿进程显式 kill、`safe_name(serial)`+`gettempdir()` 临时文件、wav 头校验+失败残片清理 |
| `bus.py` / `state.py` / `workers.py` | 基础设施 | 低 | 🔧 | 第5轮通读：纯信号总线/状态容器/线程池封装，无外部不可信输入；第106轮 `Workers.shutdown` 相对超时改用单调时钟 |

### backend/controllers（API 控制器）

| 模块 | 职责 | 风险 | 状态 | 结论 / 备注 |
|------|------|------|------|-------------|
| `base.py` | 控制器基类 | 中 | ✅ | 已审查 |
| `file.py` | 文件控制 | 高 | 🔧 | 路径校验到位；第108轮归一化当前目录，修尾斜杠致上传后刷新被跳过|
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
| `native/*.cpp` / `*.h` | C++ 原生 sink | 高 | 🔧 | 第3轮审查内存边界：convert_to_pcm16 索引 n*src_ch 内、memcpy 长度由分配保证、Lock 失败丢弃、无溢出；第109轮 v40 放宽帧长窗口 [0.4,6]×名义，修真机低帧率视频被快放/音画不同步；第110轮 v41 改用连续音频时钟直驱视频时间戳，彻底消除低帧率残差|
| `frontend/js/app.js` | 前端主逻辑 | 高 | 🔧 | innerHTML 均走 `escHtml`/`textContent`；第105轮修 `_loadCmdHistory` 未过滤非字符串元素导致 Tab 补全抛 TypeError（补全整个失效）；第107轮全局拖拽默认行为拦截、上传串行队列与 1MB 分片；第108轮上传 done 后去抖自动刷新当前目录|
| `frontend/index.html` / `app.css` | 页面 / 样式 | 低 | 🔧 | 静态资源，低危；第104轮修 `.about` 滚动容器左内边距为 0 导致标题旋转菱形左尖角被裁（用户反馈） |

---

## 三、已修复缺陷台账

> 第 1–56 轮的逐条台账（根因 / 修复方式 / 提交 / 验证）与第 43–56 轮逐轮复审发现已整体归档：
> `docs/archive/AUDIT_CHECKLIST-rounds-01-56.md`；第 74–82 轮台账与第 56、73、75–93 轮更新日志
> 已归档到 `docs/archive/AUDIT_CHECKLIST-rounds-74-93.md`。本文件只保留分类索引与最近轮次明细。

| 分类 | 条目数 | 详细记录 |
|------|--------|----------|
| 安全 / 扫描告警（AUDIT-001~003） | 3 | 归档 §一 |
| 性能专项（PERF-001/002，第6轮） | 2 | 归档 §一 |
| CI 专项（CI-001/002，第8/9轮） | 2 | 归档 §一 |
| UI 改进 / 运行时缺陷 / 交互改进 / 整洁改进（UI、RUNTIME、UX、LOG） | 19 | 归档 §一 |
| 逐轮增量复审（AUD-043~AUD-055、CI-003） | 18 | 归档 §三 |
| 第74轮 安全复审（AUD-074-01~14） | 14 | 归档 §一 |
| 第77轮 用户反馈与界面美化（RUNTIME/UX-077） | 3 | 归档 §一 |
| 第78轮 单设备侧栏概览与快捷操作（UX-078） | 1 | 归档 §一 |
| 第79轮 USB 开无线失败修复（RUNTIME-079） | 1 | 归档 §一 |
| 第80轮 元素审查自动刷新间隔调整（UX-080） | 1 | 归档 §一 |
| 第81轮 单设备隐藏冗余设备选择/标签（UX-081） | 1 | 归档 §一 |
| 第82轮 运行中设备反复掉线根因修复（RUNTIME-082） | 1 | 归档 §一 |
| 第83轮 启动优化（PERF-083） | 1 | 归档 §一 |
| 第84轮 Monkey 设置持久化与应用列表首次自动加载（UX-084） | 1 | 下表 |
| 第85轮 设备卡指标定时刷新 + 概览联动 + 目录模块精简（UX-085） | 1 | 下表 |
| 第86轮 移除顶部状态胶囊 + 日志条固定单行收窄（UX-086） | 1 | 下表 |
| 第87轮 设备卡指标采样 subprocess 属性修复（RUNTIME-087） | 1 | 下表 |
| 第88轮 手动刷新指标被 worker 去重吞请求修复（RUNTIME-088） | 1 | 下表 |
| 第89轮 启动器换成 C 原生程序（PERF-089，启动加载优化推进） | 1 | 下表 |
| 第90轮 CI 主包改用原生启动器 + onefile 回退包（PERF-090，二次启动提速） | 1 | 下表 |
| 第91轮 启动器三级自救（REL-091，缓存不可用绝不抛错给用户） | 1 | 下表 |
| 第92轮 载荷条目全部 ASCII 化（REL-092，启动失败根因闭环） | 1 | 下表 |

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

### 第104轮 设置页标题菱形裁切与留白修复（UI-104）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UI-104-01 | 低 | ✅ 已修复（104轮） | `frontend/css/app.css`、`tests/frontend/about_subtab_manual.test.cjs` | 关于/设置页 `.about` 是 `overflow: auto` 滚动容器但左侧内边距为 0；`.about h2::before` 为 10px 方块旋转 45°，左尖角外溢约 2.07px 且带 12px 光晕，被裁剪边界切掉左角、显示成平边。补四周内边距 `6px 12px 8px 14px`（右侧 12px 给 10px 滚动条留位）并给 `h2` 加 `margin: 0 0 8px`，菱形与光晕完整、标题与读数行留白舒展；新增 5 项 CSS 回归断言。 |

### 第105轮 畸形输入边界容错（AUD/UI-105）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UI-105-01 | 中 | ✅ 已修复（105轮） | `frontend/js/app.js`、`tests/frontend/cmd_tab_complete.test.cjs` | `cmd_history` 配置若混入非字符串元素（手改坏 / 旧数据里的数字、null、对象），`_loadCmdHistory` 原样收下；`_collectCmdCompletions` 遍历历史时对每条 `(h || "").trim()` 抛 `TypeError`，整个命令名 Tab 补全失效并被 `window.onerror` 当异常上报。改为加载时过滤仅保留非空字符串并 trim、限长 `CMD_HIST_MAX`，与 `file_fav_paths` / `lc_presets` 的容错口径一致；测试新增 jsdom `VirtualConsole` 收集 `jsdomError` 的畸形历史回归（修复前失败、修复后通过） |
| AUD-105-01 | 中 | ✅ 已修复（105轮） | `core/wireless.py`、`core/prefs.py`、`backend/controllers/settings.py`、`backend/controllers/perf.py`、`backend/perf_service.py`、`tests/test_core_wireless.py`、`tests/test_core_prefs.py`、`tests/test_backend_rpc_validation.py` | 四类畸形输入边界：① 无线端口先 `int()` 后限长，5000 位数字串在 Python 3.11+ 触发 `int_max_str_digits` 的 `ValueError`，用户拿不到「端口号必须是 1~65535 的整数」提示；改为先校验 `str` + `isdigit` + 长度 ≤5 再转，`is_wireless_serial` 非字符串返回 `False` 而非 `":" in serial` 抛 `TypeError`；② `sanitize_prefs` 用 `nv != v` 判断整型键是否被纠正，`False == 0`、`0.0 == 0` 让 `cmd_timeout: false` / `mirror_view_w: 0.0` 被误判合法并跳过纠正与告警，改为 `type(v) is int and v == nv` 严格比较；③ `runtime_log_recent` / `wifi_enable` / `perf` 间隔与游标 / `PerfMonitor.snapshot` 只捕 `(TypeError, ValueError)`，JSON `1e999` 解析出的 `Infinity` 在 `int()` 抛 `OverflowError` 穿透成桥接层「参数格式不正确」，违背各入口「非数字回退默认」的契约，统一补齐捕获并新增专用 RPC 回归 |

### 第106轮 相对超时改用单调时钟（AUD-106）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-106-01 | 中 | ✅ 已修复（106轮） | `backend/workers.py`、`backend/controllers/commands.py`、`backend/controllers/update.py`、`backend/screen_service.py`、`backend/logcat_service.py`、`core/win_theme.py`、`tests/test_monotonic_deadlines.py` | 相对超时用墙钟 `time.time()` 计算 deadline / 差值：NTP 校准回拨会让命令 delay、更新等待、设备重启等待、Logcat 重连、worker 关闭死等或使 Logcat 展示滑窗永不重置（日志被永久节流），前跳则让等待提前结束（12h 更新轮询退化为满速空转，可能触发 GitHub 匿名限流）。统一改用 `time.monotonic()`，事件时间戳 / 跨进程 `started_host` 等绝对时刻仍保留墙钟；新增 5 项墙钟 ±1h 跳变回归，验证修复前会死等 / 提前返回的行为已消失 |

### 第107轮 批量拖拽上传卡死根治（AUD-107）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-107-01 | 高 | ✅ 已修复（107轮） | `frontend/js/app.js`、`frontend/css/app.css`、`tests/frontend/file_upload_drop_stability.test.cjs` | 用户反馈「文件拖动上传依旧卡死程序」。日志无后端分片调用，根因在前端拖放阶段：① `window` 层无 `dragover/drop` 默认行为拦截，落点在文件区外时 WebView2 走系统原生拖放（导航/打开二进制），窗口像卡死；② `uploadFiles` 对 N 个文件立即起 N 条 `submitUpload`，并发 FileReader 与大 base64 过桥打满 JS/桥线程；③ 每项都 `setUploadTask→renderUploadQueue` 全量重建 DOM，在 drop 回调里同步 O(N²) 阻塞。修复：全局拦截文件拖放并给出落点提示、上传串行闸门（同一时刻仅 1 条分片通道在途）、批量入队单次渲染、分片从 4MB 降至 1MB（单次过桥 base64 5.6MB→1.4MB）。jsdom 实测 120 文件 drop 同步耗时 1069ms→60ms，并发峰值 1；新增 15 项回归断言。 |

### 第108轮 上传完成自动刷新当前目录（AUD-108）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-108-01 | 中 | ✅ 已修复（108轮） | `frontend/js/app.js`、`backend/controllers/file.py`、`tests/frontend/file_upload_auto_refresh.test.cjs`、`tests/test_backend_controller.py` | 用户反馈「文件区手动选择上传完毕后列表不自动刷新」。两处断点：① 后端 `file_list` 原样存 `_file_dir`，`_fire_file_refresh` 用裸字符串与去尾斜杠的 `_parent_dir(remote)` 比较，当前目录带尾斜杠（如 `/sdcard/`）时合并刷新被整笔跳过；② 前端收到 `file_upload` 的 `done` 事件后完全依赖后端 0.4s 定时器，ADB 重启窗口/目录竞态下刷新会静默丢失。修复：后端统一用 `_norm_dir` 归一化目录；前端 `done` 后补一次 350ms 尾部去抖 `file_list(当前设备, 当前路径)`，同批多文件合并为一次，仅当上传目录仍是当前浏览目录且设备未切换时刷新。新增 9 项前端 + 2 项后端回归。 |

### 第109轮 低帧率录屏快放与音画不同步（AUD-109）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-109-01 | 高 | ✅ 已修复（109轮） | `native/adc_mf_sink.cpp`、`native/README.md`、`backend/mf_native.py`、`backend/mf_capture_service.py`、`tests/test_native_sink_guards.py`、`tests/test_native_av_sync_v40.py` | 用户上传成片 `record_141B333558334316_20261225_110128_p1.mp4`：音频 85.707s、视频仅 674 帧/31.384s（帧间隔恒为 46.667ms = 1.4×名义 30fps），实际送帧约 7.9fps，整段被 2.7× 快放、音画差 54.3s，开头帧感尤快。根因：v39 帧长钳制窗口 `[0.7,1.4]×名义` 与位置回拉上限 `nominal/3` 均绑定名义帧率，真机帧率低于 21.4fps 时时间轴被硬天花板锁死，永远追不上音频时钟；对称地，真机 50fps 时 20ms 帧长低于 0.7×名义(23.3ms) 会把时间轴拉长。v40 将帧长窗口放宽到 `[0.4,6]×名义`（覆盖 5~75fps）、步长放宽到 `nominal/25`、回拉上限放宽到 `nominal`，构建指纹升为 `mf-20261225-lowfps-avsync-v40`。新增 7 项数学等价回归（含旧版物证复现、7.9fps/30fps/50fps/7.5fps、突发卡顿恢复、源码常量守卫）。 |

### 第110轮 音频时钟直驱视频时间轴（AUD-110）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-110-01 | 高 | ✅ 已修复（110轮） | `native/adc_mf_sink.cpp`、`native/README.md`、`backend/mf_native.py`、`backend/mf_capture_service.py`、`tests/test_native_sink_guards.py`、`tests/test_native_av_sync_v41.py` | 承接第109轮 v40 真机复测：`record_f44b169a_20261225_155000_p1.mp4` 音频 120.661s、视频仅 848 帧/106.896s，残差仍有 13.9s（较 v39 的 54.3s 大幅收窄但未消除）。逐段分析显示真实帧率 8.7→20.6→3.9fps 宽幅波动，v40 的 `[0.4,6]×名义` 帧长窗口与增益回拉仍无法在非均匀低帧率下收敛。v41 取消名义帧率窗口与增益调参，直接用连续音频时钟 `audio_ref` 驱动视频时间轴（`dur_now = audio_ref - video_ts_hns_`，仅保留 3.33ms 防非正下限与 2s 异常上限），前 5 帧冷启动后一步贴合；纯视频无音轨路径不变。构建指纹 `mf-20261225-audioclock-v41`。新增 10 项数学等价回归（两份真机物证非均匀帧率对照、2~50fps、恒定音频滞后、突发卡顿恢复、源码常量守卫）。 |

### 第111轮 录制日志完整性与收窄开关默认关闭（AUD-111）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-111-01 | 高 | ✅ 已修复（111轮） | `core/prefs.py`、`backend/controllers/record.py`、`frontend/index.html`、`frontend/css/app.css`、`frontend/js/app.js`、`tests/test_backend_controller.py`、`tests/test_backend_record_mf_path.py`、`tests/frontend/tool_cards_layout.test.cjs`、`tests/frontend/settings_persist.test.cjs`、`tests/frontend/logcat_capture_levels.test.cjs` | 用户开发反馈「录制出来的日志缺失」。根因：`rec_logcat_narrow` 默认 `True`，`backend/controllers/record.py` 走设备端 `-b main -b system -b crash` + `*:I`，在设备侧就丢弃 V/D 级别与 events/radio/kernel 缓冲，事后无法补回；此外 logcat 在 native 首帧（真机 8~23s）之后才拉起，录制开头一段也缺日志。修复：① `rec_logcat_narrow` 默认改为 `False`（后端 `logcat_narrow=None` 同步取全量 `-b all` + 全级别），仅在用户显式勾选时才收窄；② 开关旁常驻琥珀色风险说明块 `#rec-narrow-warn` 与开关标签明示「会导致日志缺失」、丢失范围与适用场景；③ logcat 抓取提前至 `mf_capture.start_all` 之前拉起（`-T 1` 只跟流不回放历史），覆盖录制开头；`start_all` 返回失败或直接抛异常时经 `_abort_early_logcat_caps` 停抓取、等落盘并删掉本次孤立 txt；④ 全量/收窄两种口径都在日志文件首行写明，产物可自证。新增 3 项后端 + 3 项前端断言，更新 4 处旧「默认收窄」断言。 |

### 第112轮 单设备快捷操作补充投屏与重启设备（UX-112）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-112-01 | 低 | ✅ 已优化（112轮） | `frontend/index.html`、`frontend/js/app.js`、`tests/frontend/side_overview.test.cjs` | 交互增强（非缺陷）：单设备侧栏「快捷操作」原有 6 项（截图/录屏/文件/Logcat/设备信息/无线调试），补上「投屏」与「重启设备」两项。投屏复用 `toolScrcpy.click()`（切到工具→投屏子 tab 并直接拉起 scrcpy，未装 scrcpy 时页面仍提供备用投屏）；重启设备为高危操作，走应用内 `askConfirm` 二次确认（含设备型号/序列号、离线提示与录屏续录说明，danger 样式），确认后才经 `run_custom("adb reboot")` 下发，单设备侧栏只在 1 台设备时显示且按钮要求在线+勾选，故不会误触多台。新增 `power` 电源图标；新增 9 项前端断言（含取消不下发、确认后下发）。 |

### 第113轮 拖拽上传提速：本机回环二进制通道（PERF-113）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| PERF-113-01 | 中 | ✅ 已修复（113轮） | `backend/upload_http.py`、`backend/controllers/base.py`、`backend/controllers/file.py`、`frontend/js/app.js`、`tests/test_upload_http.py`、`tests/frontend/file_upload_binary_channel.test.cjs` | 用户反馈「当下的版本 文件拖动上传 还是会比较慢」。根因：第 107 轮把分片降到 1MB 只解决了批量并发卡死，但浏览器拖放只给 File 对象，字节仍须 base64 后经 pywebview JSON 桥进 Python —— 实测 140MB 文件仅过桥就 54.5s（~3.5MB/s）+ 33% 膨胀，缩小分片并未减少过桥总字节；且每个进度事件都全量重建队列 DOM。修复：新增 `UploadHTTPServer`（仿照 `FrameServer` 只绑 127.0.0.1 随机端口 + 随机 token + 回环/预检校验，单请求上限 8MB），前端 `api.file_upload_endpoint()` 取地址后用 `fetch(Blob)` 直送原始二进制分片（2MB/片），完全绕开 base64 与 JS 桥；后端抽出 `_accept_upload_part` 与既有 `file_upload_chunk` 共用同一套落盘、adb push、进度、取消与目录刷新链路；fetch 被拦下时整任务从第 0 片回退 1MB base64 通道，不混拼分片边界；进度百分比更新合并到下一轮渲染，状态切换仍即时同步。关闭窗口时收掉 HTTP 服务。新增 3 项后端 + 14 项前端回归，串行闸门仍为 1。 |

### 第114轮 借鉴公司内部 MonkeyTest 融入三项压测能力（UX-114）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-114-01 | 低 | ✅ 已优化（114轮） | `core/monkey.py`、`core/monkey_list.py`、`core/monkey_logcat.py`、`core/monkey_status.py`、`core/monkey_report.py`、`backend/controllers/monkey.py`、`frontend/index.html`、`frontend/js/app.js`、`tests/test_monkey_company_integration.py`、`tests/frontend/monkey.test.cjs` | 用户提供公司 MonkeyTest 源码要求审查后借鉴融入，并明确取消登录 / 授权。审查结论：原有 wxPython 界面、`license.py`、`MonkeyLogin.py` 与公司包名/备份盘硬编码全部剔除；本程序既有 Monkey 模块在参数白名单、崩溃栈提取与报告上更完善，但缺少三项实战能力并已融合：① **全系统黑 / 白名单压测**——名单经 `%TEMP%` 中转 push 到设备端每会话独占路径 `/data/local/tmp/adc_monkey_<mode>_<token>.txt`，命令加 `--pkg-whitelist-file` / `--pkg-blacklist-file`，与 `-p` 模式互斥，push 失败直接报错绝不退化为全系统压测，结束清理设备端与本地文件；② **同步 Logcat 系统级异常告警与自恢复**——逐行读线程分段落盘（20 万行/8MB），实时识别 watchdog / native crash / system_server 重启 / vold / Java 异常 / SELinux 六类关键异常并限频告警、写入报告，`unexpected eof` 断流自动 `logcat -c` 重连（上限 3 次）；③ **崩溃 / ANR 后设备现场采集**——自动抓取 buddyinfo / interrupts / sched_debug / meminfo / ps / service list / dropbox（单文件 512KiB 上限、单项超时与 `ps -ef` 回退，刻意不采几十 MB 的 bugreport），报告标注现场目录。前端增加白名单 / 黑名单模式单选、异常采集开关与现场路径展示，设置持久化与启动参数透传同步更新。新增 8 项后端 + 14 项前端回归。 |

### 第115轮 录制面板精简与手风琴折叠（UX-115）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-115-01 | 低 | ✅ 已优化（115轮） | `frontend/index.html`、`frontend/css/app.css`、`tests/frontend/tool_cards_layout.test.cjs`、`tests/frontend/rec_limit_hint.test.cjs`、`tests/frontend/rec_cancel.test.cjs` | 用户反馈录屏页「太多文字与太多黄色警告色，界面看着不够舒服」，要求将「录制中收窄 logcat」放末尾、警告改主副标题并凝练文字、细节收进默认关闭的手风琴。修复：① 收窄开关移至 `.rec-opts` 末尾，标签缩为「⚠ 录制中收窄 logcat」，去掉整块琥珀边框，仅保留 ⚠ 标记与含完整后果的 tooltip；顶部 `.tool-desc` 压成一句话；② `#rec-narrow-warn` 与 `.rec-limit` 统一「主标题 + 副标题」紧凑两段式，警告色只落在主标题与左侧 3px 细边，取消整块黄底，副标题一句话写明风险 / 续流要点；③ 新增默认关闭的 `<details class="rec-help">` 手风琴收纳 logcat 全量/收窄口径、麦克风无声排障、Media Foundation 同源合成与 20 次/57 分钟续流上限、overlay 恢复与取消录制等细节；④ 录制口径、开关默认值、后端行为均未改动。更新 3 项前端回归并新增手风琴与主副标题断言。 |

### 第116轮 单设备快捷操作补齐 Root / Remount（UX-116）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| UX-116-01 | 低 | ✅ 已优化（116轮） | `frontend/index.html`、`frontend/js/app.js`、`tests/frontend/side_overview.test.cjs` | 用户在单设备「快捷操作」中要求增加 `root` 与 `remount`。在 `#side-ov-btns` 末尾（重启设备前）增加 `data-side-act="root"` 与 `"remount"` 两项，点击分别调用 `api.run_custom("adb root")` / `"adb remount"`，由后端自动注入 `-s <serial>` 并套用 `rootguard`（已 root / 录屏中跳过 `adb root`，避免无谓重启 adbd 打断在途操作），无需二次确认，成功后状态栏给出简短反馈；新增 `root`（盾牌+钥匙孔）与 `remount`（叠层）图标、悬停提示（adbd 短暂离线、remount 需先 root），沿用在线 / 勾选禁用规则，多设备场景不显示概览也就不会误下发。新增 10 项前端断言。 |
| UX-117-01 | 低 | ✅ 已优化（117轮） | `frontend/index.html`、`frontend/css/app.css`、`tests/frontend/monkey.test.cjs` | 用户反馈 Monkey「高级参数（事件占比 / 忽略选项）」设置框样式凌乱。根因是 `.monkey-pct-grid` 用 `repeat(3, 1fr)` 平铺 12 组「标签 + 输入框」共 24 个独立子元素，标签与输入框被拆散到相邻格子、逐行错位。修复：12 项各自包成 `.monkey-pct-item`（`label[for]` 显式关联），网格改 4 列 `minmax(0, 1fr)` 等宽、每格内 flex 纵向排布（标签在上、输入框在下），12 项恰好 4 × 3 行；窄屏 1200px / 760px 断点降为 3 / 2 列仍整除无残行。参数 id、值、后端透传与持久化不变。新增 4 项前端结构断言（12 格、无游离子元素、for/id 对应、4 列纵向排布）。 |
| AUD-118-01 | 高 | ✅ 已修复（118轮） | `frontend/js/app.js`、`backend/controllers/monkey.py`、`tests/test_monkey_company_integration.py`、`tests/frontend/monkey.test.cjs` | 全局审查定位 Monkey 黑/白名单全链路 4 项缺陷：① **前后端契约错位**——前端 `startMonkey` 把勾选包同时传入 `packages` 与 `list_packages`，后端 `core.monkey.normalize` 互斥校验直接拒绝，名单模式实际永远无法启动（现有前端测试只查第 19/20 参、未查第 2 参，后端单测又只单独传 `list_packages`，故漏检）；改为名单模式下 `packages` 传空数组。② **多设备并发竞态**——所有设备共用一份 %TEMP% 名单文件，先结束的 worker 删除它后其余设备 `adb push` 失败并静默不启动；改为按会话 token 每台独占一份本机名单文件、各自清理，回滚仅清未认领文件。③ **命令预览失真**——`monkey_start` 返回的 `script` 是通用命令，缺 `--pkg-*-file` 与实际设备端路径；改为返回首台已启动设备的 `dev_script`。④ **失败原因不展示**——后端写入 `run["error"]`（名单 push 失败 / 线程异常）但 `onMonkeyState` 未读取，用户只见事件数 0、输出空；新增按 `started|serial` 去重的错误状态栏提示。新增 1 项后端多设备契约回归与 3 项前端断言。 |
| AUD-119-01 | 中 | ✅ 已修复（119轮） | `backend/controllers/monkey.py`、`core/monkey_status.py`、`core/runtime_log.py`、`core/monkey.py`、`core/monkey_list.py`、`tests/test_monkey_company_integration.py`、`tests/test_core_runtime_log.py` | 第二轮全局审查（回环上传服务、RPC 全量参数契约、worker 收尾、文件句柄与输入校验）定位并修复 4 项缺陷：① **名单推送失败状态未立即广播**——`_monkey_worker` 在 `adb push` 名单失败时写入 `run["error"]`/`done` 后直接 `return`，未调 `_push_monkey_state()`，用户只能等前端 0.8s 轮询才发现失败；补立即广播。② **停止/关窗后仍跑崩溃现场采集**——`finally` 的 `collect_device_status` 在用户停止或关闭窗口时仍串行执行 7 条 adb shell（合计最长约 66s），`_monkey_cleanup` 无法中断，造成关窗挂起与 adb 残留；`collect_device_status` 增加 `should_stop` 回调，worker 传入 `shutting_down or run.stopped` 判定，每项前检查并提前中止。③ **运行日志句柄泄漏**——`_DailyFileHandler._open_from` 中 `stream.tell()` 抛 OSError 时直接 `return False`，刚打开的句柄未关闭；补 close。④ **非字符串包名误判为合法**——`str(None)`/`str(True)` 变成 `"None"`/`"True"` 恰巧通过包名正则，`core.monkey` 与 `core.monkey_list` 增加 `isinstance(pkg, str)` 校验。RPC 参数个数全量比对 0 不一致；上传分片回退、录屏早期抓取撤销、传输取消标记清理经复审均防护到位，未作无谓改动。新增 4 项后端回归。 |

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
| 2026-12-22 | 94（CI 同时产出单文件版 + onedir 目录版）| 应用户要求，每次发版固定产出两种形态：主包保持原生启动器单文件版（`..._win64.zip`，自动更新指向），新增 onedir 目录版（`..._win64_onedir.zip`，整目录打包、解压即用、无运行期解压），移除旧 onefile 回退包。两份 workflow 构建命令改为 `--mode native-launcher --package --zip --require-native` + `--mode onedir --package --dist-suffix _onedir --require-native`；Release 附件同步替换；目录版后缀不命中 `ASSET_SUFFIX`，`pick_asset` / `latest.json` 仍只认主包。README、`build.py` 帮助文案同步；更新 `_fallback` 回归为 `_onedir` 并新增 onedir 打包端到端用例、CI 闸门断言 onedir 命令与附件。相关测试 102 passed | 本轮提交 |
| 2026-12-22 | 95（单文件版误删 config.json / commands.json 根因修复）| 现场日志 `拉起内层程序失败（err=3）` + 目录只剩运行中的 exe 与 3 行日志；根因为 Windows `FindFirstFileA` 枚举 `.`/`..` 而 `cleanup_old` Windows 分支漏跳过，`remove_tree("...\\runtime\\..")` 清空分发目录（更正第 93 轮 EDR 误判）。修复：Windows/POSIX `cleanup_old` 统一跳过 `.`/`..` 并只删 `is_cache_entry_name` 白名单（`<version>-<8hex>` / `.staging-*`）；`remove_tree` 拆出 `remove_tree_inner`，顶层入口仅允许白名单 basename；`launcher.py cleanup_old` 同步白名单；新增静态+端到端+Python 3 项防误删回归。全量 2255 passed / 1 skipped；防误删红线已写入 README 硬约束第 7 条与 AUDIT 使用规则第 7 条 | 本轮提交 |
| 2026-12-22 | 96（单文件版内层程序秒退 code=0：GUI 线程静默异常修复 + 可诊断化）| 启动器正常解压并拉起，但内层同一秒退出 code=0。根因：`webview.start(func=_theme_window)` 在建 WinForms 表单前就并发访问 `window.native.Handle`，句柄可能创建到错误线程导致 GUI 线程异常；.NET 线程异常不走 threading.excepthook 且 windowed `sys.stderr=None`，静默以 0 退出。修复：主题上色改挂 `events.shown` 且只走纯 Win32 按 pid/标题找窗；`webview.start()` 不再传 func；新增 shown 前返回的明确报错（崩溃日志+弹窗+退出 3）；windowed stderr 落盘 `logs/gui_stderr.log`。新增 3 项回归，全量 2258 passed / 1 skipped | 本轮提交 |
| 2026-12-22 | 97（单文件版放弃缓存，改为每次运行解压）| 现场仍见 AppData 缓存 staging 改名失败（err=5）→ 直接解压 → 内层秒退 code=0；按用户决定移除 `native/launcher` 的缓存/marker/staging/改名/三级回退/cleanup_old，改为每次启动在 `%TEMP%\ADBDeviceCommander\run\<version>-<8hex>` 重新解压、拉起内层后退出即删本次目录；保留删除白名单护栏（run_root 直接子目录 + `<version>-<8hex>`），无关文件与用户数据不碰；CI 继续同时产出 onedir 目录版。重写原生启动器测试 11 项，全量 2255 passed / 1 skipped | 本轮提交 |
| 2026-12-22 | 98（清理范围只限系统临时目录，绝不影响用户程序目录）| 按用户要求收紧删除边界：`native/launcher` 与 `launcher.py` 统一只在 `%TEMP%\ADBDeviceCommander\run\<version>-<8hex>` 下解压并退出清理；新增路径重叠检查（临时根与程序目录重叠直接拒绝启动/清理）；Python 启动器移除缓存与 `程序目录/runtime` 回退；程序目录里的用户文件 / 旧版本只读保留。两端补回归，全量 2257 passed / 1 skipped，ruff 通过 | 本轮提交 |
| 2026-12-22 | 99（`adb shell auth` 输出 success 仍误报失败修复）| 第77轮 `_output_reports_success` 仅匹配最后一行原文，真实输出带 ANSI/BOM/控制字符残留或尾部附注行时 `^success` 失配，仍报「命令失败（退出码126）」。修复：清洗 ANSI/不可见控制字符后从末行反向扫描，遇明确失败判失败、遇明确成功判成功、空洞附注行跳过（成功后报错仍失败）。新增 2 项回归，auth 相关 6 项通过，全量 2259 passed / 1 skipped，ruff 全绿 | 本轮提交 |
| 2026-12-22 | 101（快捷指令卡短按钮 ⋯ 菜单贴边显示不全修复）| 短名字命令按钮靠左/右边缘时，菜单默认右对齐 kebab 会横向伸出 `.cmd-groups` 被裁成「制/改/除」半截。修复：新增 `chipHorizontalBounds()` 探测横向裁剪祖先边界，`setChipMenu()` 展开时按菜单自然位置收敛并写入 `--chip-menu-shift`，CSS 用 `translateX` 平移，收起清除；新增左/右边缘与居中 4 项前端回归，`chip_menu_layer` 37 通过，前端全量 133 文件 0 失败，ruff 通过 | 本轮提交 |
| 2026-12-23 | 102（RPC 边界类型校验 + 分片上传残留清理 + CI 复核）| 复核远程 36 次 CI/CD 记录：HEAD `f1f6c5c` 的 build run `51006474349` 全绿，历史失败 `50985521186`（单测）与 `50979872942`（pyflakes）已在后续提交修复，无遗留未修复异常；删除冗余远程分支 `trae/agent-5RIofM`（无独有提交），保持单 main 分支。代码审查修复：① `core.monkey.normalize` 对非字典 `pct` 抛 AttributeError、单包字符串被拆成字符，改为可读错误 / 单元素归一；② RPC 边界（`run_custom` / `save_commands` / `file_list` / `_file_op` / `file_upload_chunk` / `wifi_disconnect` / `logcat_start` / `logcat_capture_start` / `logcat_stop` / `logcat_capture_stop`）对畸形 JSON 参数做类型校验，避免未捕获 TypeError/AttributeError/OverflowError；③ `core/tmpfiles` 补上分片上传 `adc_up_*.part` 清理前缀，防崩溃残留；④ 前端阈值弹窗 `min`/`max`/`value` 属性经 `escAttr` 转义。新增 `tests/test_backend_rpc_validation.py` 及 Monkey / tmpfiles / 前端阈值回归，全量 Python + 前端 133 文件 + pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-23 | 103（js_api 桥接层统一参数防线）| 复核远程 39 次 CI/CD 记录与分支：仅 `main`，HEAD `9a0d3ab` 的 build run `51258514572` 两 job 全绿，无遗留未修复异常。对 102 个公开 RPC 做 2664 次畸形参数全量探测，发现 22 个入口仍把 AttributeError / TypeError / OverflowError 抛过桥接层（第 102 轮逐入口修补未穷尽）。修复：① `WebApiBase._wrap_api` 增加参数异常兜底（仅 AttributeError / OverflowError / TypeError / ValueError → `{"ok": False, "reason": "参数格式不正确"}`，保留 `_rlog.error` 完整日志；系统级异常仍 log + re-raise，不改原语义）；② `_target_serials` 拒绝非文本 serial，消除 `wifi_enable(inf)` 一类把畸形值写进用户提示文案的路径。新增 19 项回归（含异常日志与系统异常透传断言），2664 次畸形调用未处理异常归零；全量 Python `2322 passed / 1 skipped`，前端 133 文件 0 失败，pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-23 | 维护归档（滚动窗口第 2 次搬运）| 按 `docs/archive/README.md` 约定对 `AUDIT_CHECKLIST.md` / `FIX_NOTES.md` 做第 2 次滚动归档：`FIX_NOTES` 第 56–76 轮全文搬入 `docs/archive/FIX_NOTES-rounds-56-76.md`，主文件保留头部快速索引与第 88–103 轮全文；`AUDIT_CHECKLIST` 台账第 74–82 轮明细与更新日志第 56、73、75–93 轮搬入 `docs/archive/AUDIT_CHECKLIST-rounds-74-93.md`，主文件保留第 84–92 轮台账与第 94–103 轮更新日志。全程只搬运、不改写历史正文；归档目录仍由 `build.py` / `tools/package.py` 排除表挡在源码分发包之外。 | 本轮提交 |

| 2026-12-23 | 104（设置页标题菱形裁切与留白修复）| 用户反馈「设置页边距过小、菱形显示不完整」：`.about` 滚动容器左内边距 0 裁掉 `.about h2::before` 旋转菱形的左尖角（外溢约 2.07px）与 12px 光晕；补 `padding: 6px 12px 8px 14px` 与 `h2` 下边距 8px，Chromium 渲染对比确认四角完整，前端新增 5 项 CSS 回归断言。全量 Python + 前端 133 文件 + pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-23 | 105（畸形输入边界容错：前端配置 / 无线端口 / 配置清洗 / 数值 Infinity）| 转向畸形输入与数值边界复审：① `cmd_history` 混入非字符串元素时 `_collectCmdCompletions` 的 `.trim()` 抛 TypeError，Tab 命令补全整体失效，改为加载时过滤清洗（新增 jsdom 异常监听回归）；② `core.wireless` 超长端口串触发 `int_max_str_digits` ValueError、非字符串序列号 `":" in serial` 抛 TypeError，改为先限长/判类型；③ `sanitize_prefs` 对 `false`/`0.0` 这类与整数相等的非法类型漏纠正、漏告警，改严格类型+值比较；④ `runtime_log_recent` / `wifi_enable` / perf 间隔与游标 / `PerfMonitor.snapshot` 补齐 `OverflowError` 捕获，`1e999→∞` 不再穿透成「参数格式不正确」。全量 Python `2327 passed / 1 skipped`、前端 133 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-23 | 106（相对超时统一改用单调时钟，防 NTP 校时死等/提前放弃）| 承接第49轮「设备轮询改 monotonic」未覆盖的剩余相对超时路径：命令间 delay、更新检查 12h 等待、设备重启等待、Logcat 重连与消费滑窗、窗口关闭 worker 收尾、原生主题等待仍用墙钟 `time.time()` 计算差值；NTP 回拨会死等（命令卡住 / 关闭挂起 / Logcat 永不超时 / 滑窗永不重置致日志被永久节流），前跳会让等待提前结束（delay 被跳过 / 更新满速空转打更新源触发限流）。统一切换到 `time.monotonic()`，保留事件时间戳等必须墙钟的语义；新增 5 项墙钟跳变回归（只在被测模块替换 time 引用，不扰动全局时钟）。全量 Python `2332 passed / 1 skipped`、前端 133 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-24 | 107（批量拖拽上传卡死根治：全局拖拽防护 / 串行上传队列 / 1MB 分片）| 承接用户反馈与 `runtime-2026-12-24.log`：日志无分片桥接记录，定位前端拖放阶段三处卡死根因（窗口层未拦截 WebView2 原生拖放、批量文件无并发上限、O(N²) DOM 全量重建）。新增 window 层 dragover/drop 兜底与落点提示、上传串行队列与「排队中」状态、批量单次渲染、分片 1MB；120 文件 drop 同步耗时 1069ms→60ms、并发峰值 1。全量 Python `2332 passed / 1 skipped`、前端 134 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-24 | 108（手动上传完成自动刷新当前文件列表）| 用户反馈「文件区手动选择上传完毕后列表没有自动刷新」。定位后端 `_fire_file_refresh` 裸字符串目录比较遇尾斜杠（`/sdcard/` vs `/sdcard`）直接跳过刷新，且前端 `done` 事件无主动刷新兜底。后端 `file_list` / `_fire_file_refresh` 统一 `_norm_dir` 归一化；前端 `onFileUploadEvent` 的 done 分支新增 `scheduleAutoFileRefresh`（350ms 尾部去抖合并同批多个 done，校验设备与目录一致），保证只要上传完成就取到最新设备文件且不打断用户切走的浏览。全量 Python `2334 passed / 1 skipped`、前端 135 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-25 | 109（低帧率录屏快放与音画不同步根治：native v40）| 用户成片物证：音频 85.707s、视频 674 帧/31.384s（帧长恒为 1.4×名义 30fps），实际约 7.9fps 却被 2.7× 快放、音画差 54.3s。根因是 v39 帧长窗口 `[0.7,1.4]×名义` 与回拉上限 `nominal/3` 把低帧率场景锁死；对称地 50fps 会因下限被拉长。v40 放宽至 `[0.4,6]×名义`、步长 `nominal/25`、回拉上限 `nominal`，指纹 `mf-20261225-lowfps-avsync-v40`；新增 7 项算法回归（先复现旧版 31.4s 物证，再验证 v40 收敛到 85.7s，覆盖多帧率与突发卡顿）。全量 Python `2341 passed / 1 skipped`、前端 135 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-25 | 110（音频时钟直驱视频时间轴：native v41）| 第109轮 v40 真机复测成片 `record_f44b169a`：音频 120.661s、视频 848 帧/106.896s，残差 13.9s（真实帧率 8.7→20.6→3.9fps 宽幅波动）。v40 的帧长窗口与增益回拉仍无法在非均匀低帧率下收敛；v41 改为直接以连续音频时钟 `audio_ref` 驱动视频时间戳（`dur_now = audio_ref - video_ts_hns_`，保留防非正下限与 2s 异常上限），取消名义帧率天花板，指纹 `mf-20261225-audioclock-v41`；删除 v40 模拟，新增 v41 10 项回归（含两份物证非均匀帧率对照、2~50fps、音频滞后、突发卡顿、源码守卫）。全量 Python `2344 passed / 1 skipped`、前端 135 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-25 | 111（录制日志完整性：收窄默认关闭 + 风险说明 + 开头日志覆盖）| 用户开发反馈「录制出来的日志缺失」，确认第 71 轮引入的「录制中收窄 logcat」默认开启会在设备端丢弃 V/D 与 events/radio/kernel 且无法补回，同时 logcat 在 native 首帧之后才拉起导致开头 8~23s 无日志。修复：`rec_logcat_narrow` 与后端 `logcat_narrow=None` 默认均改为全量；开关标签与常驻醒目警示块 `#rec-narrow-warn` 明示缺失范围与适用场景；logcat 提前到 `start_all` 前拉起覆盖录制开头，`start_all` 失败/抛异常时撤销抓取并清理孤立 txt；两种口径都在文件首行写明。全量 Python `2346 passed / 1 skipped`、前端 135 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-25 | 112（单设备快捷操作新增「投屏」「重启设备」）| 按用户反馈在 `#side-ov-btns` 补两项：投屏切到工具→投屏页并直接拉起 scrcpy（复用 `toolScrcpy.click()`，未装 scrcpy 可用备用投屏）；重启设备经应用内二次确认弹窗（danger 配色、写明设备与 `adb reboot`、离线/录屏续录提示）后才下发 `run_custom("adb reboot")`，避免误触。新增 `power` 电源图标与 9 项前端回归。静态检查全绿，前端 135 文件 0 失败 | 本轮提交 |
| 2026-12-28 | 113（拖拽上传提速：本机回环二进制通道，绕开 base64 + JSON 桥）| 用户反馈「当下的版本 文件拖动上传 还是会比较慢」。定位第 107 轮 1MB 分片只压低并发峰值，未减少过桥总字节（140MB 走 base64 JSON 桥实测 54.5s、膨胀 1/3）。新增 `backend/upload_http.py` 的 `UploadHTTPServer`（127.0.0.1 随机端口、随机 token、回环校验、CORS 预检、8MB 单请求上限、关闭时收尾）；`WebApi.file_upload_endpoint()` 暴露地址，`_accept_upload_part` 抽出供二进制与 base64 两通道共用；前端 `submitUpload` 优先 `fetch(Blob)` 直送 2MB 二进制分片，策略拦下时整任务从第 0 片回退 1MB base64 通道；高频进度百分比合并渲染、状态切换即时同步。新增 3 项后端 + 14 项前端回归，全量 Python `2349 passed / 1 skipped`、前端 136 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |
| 2026-12-28 | 114（借鉴公司内部 MonkeyTest 融入三项压测能力，剔除登录/授权）| 审查用户提供的 `MonkeyTest_src.zip`：剔除 `license.py`、`MonkeyLogin.py`、wxPython 界面与公司包名/备份盘硬编码；复用本程序现有 Monkey 架构，融入三项缺失能力：① 全系统黑 / 白名单压测（`--pkg-*-file` + 独占设备路径 + push 失败拒绝启动 + 结束清理）；② 同步 Logcat 系统级异常六类关键词告警与 `unexpected eof` 自恢复（分段 20 万行/8MB，告警入报告）；③ 崩溃 / ANR 后轻量设备现场采集（buddyinfo / interrupts / sched_debug / meminfo / ps / service list / dropbox，512KiB 上限，不采 bugreport）。前端补模式单选、异常采集开关与现场路径展示。新增 `core/monkey_list.py`、`core/monkey_logcat.py`、`core/monkey_status.py`、`tests/test_monkey_company_integration.py` 与 14 项前端断言；同步修正名单 push 不得向 adb 传 `long_path()` 的长路径约束。全量 Python `2357 passed / 1 skipped`、前端 136 文件 0 失败、pyflakes/ruff 全绿 | 本轮提交 |

| 2026-12-30 | 118（全局审查：Monkey 黑/白名单全链路缺陷闭环）| 全仓库静态风险扫描 + 前后端 RPC 契约比对 + 核心控制器复审，修复 4 项真实缺陷：① P0 前端 `startMonkey` 把勾选包同时传给 `packages` 与 `list_packages`，后端互斥校验使白/黑名单模式永远无法启动，改为名单模式 `packages` 留空；② P1 多设备共用一份 %TEMP% 名单文件，先结束 worker 删除后其余设备 push 失败静默不启动，改为按会话 token 每设备独占并各自清理；③ P2 `monkey_start` 返回值 `script` 缺 `--pkg-*-file`，改为返回首台设备实际下发的 `dev_script`；④ P2 后端 `run["error"]`（名单 push 失败 / 线程异常）前端未展示，新增按 `started|serial` 去重的错误提示。新增 1 项后端多设备契约回归与 3 项前端断言。 | 本轮提交 |

> 第 1–55 轮的更新日志已归档到 `docs/archive/AUDIT_CHECKLIST-rounds-01-56.md` §二；
> 第 56、73、75–93 轮更新日志与第 74–82 轮台账已归档到 `docs/archive/AUDIT_CHECKLIST-rounds-74-93.md`。

---

> **维护提示**：每完成一轮审查或修复，请同步更新「进度总览」「模块审查矩阵」「已修复缺陷台账」「待办清单」「更新日志」五个部分，并随代码一并提交推送到 `main`。
