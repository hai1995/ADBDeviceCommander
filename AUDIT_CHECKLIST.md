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

---

## 一、进度总览

| 指标 | 数值 | 更新时间 |
|------|------|----------|
| 累计审查轮次 | 44（第8/9轮：**CI 修复**；第10轮：**UI 改进**；第11/12轮：**运行时缺陷**；第13轮：**交互改进**——指令台 Tab 路径补全；第14轮：**交互改进**——元素审查树残留 + 属性拖选复制；第15轮：**运行时缺陷**——启动预热掐断 adb；第16轮：**交互改进**——命令框按钮换行 + 已 root 重复切换强提示；第17轮：**交互改进**——工具区滚动下沉 + 关于图标 + 保存目录改名；第18轮：**交互改进**——命令区路径加宽到区块 50% + 历史翻阅改用上键；第19轮：**交互改进**——主题切换移入配置页 + 内置命令 title 展示命令原文；第20轮：**整洁改进（用户实测）**——取消 logs 目录生成，运行日志改记录在程序内存；第40轮：**安全/缺陷 + CI**——路径补全前缀丢失、设备文件名反斜杠越界写盘、release 最小权限与 ref_name 注入；第41轮：**设备掉线诊断**——预热探测三态、断连埋点；第42轮：**录制/性能/日志**——MF 死亡收尾、切包基线、perf 启停竞态、日志覆盖告警复原；第43轮：**应用管理/Monkey**——动作绑定设备、PM 静默失败、停止未勾选设备、旧 worker 终止；第44轮：**待修复项**——incidents 单段上限与尾部回读、应用动作在途锁；第45轮：**待修复项**——APK 安装进程可终止、命令退出码如实播报；第46轮：**增量复审**——未闭合引号导致路径补全无候选；第47轮：**增量复审**——root 状态探测误判、重复下载返回旧文件；第48轮：**用户实测**——adb 客户端失败被当成设备全掉线、自愈 start-server 误杀忙 server；第49轮：**轮询链路复审**——「空→超时」被确认掉线、墙钟定时导致并发/连轴刷新；第50轮：**轮询诊断/切换安全**——adb 版本不一致 stderr 被吞、切换前未校验目标导致先杀 server 再失败；第51轮：**投屏生命周期复审**——关窗与启动登记之间的竞态会留下孤儿 scrcpy 窗口；第52轮：**增量复审**——命令会话 / APK 安装 / 日志抓取三链路未发现需修复缺陷，无代码变更；第53轮：**设备掉线体验**——断开宽限改按 monotonic 时间，手动刷新不再加速设备被移除；第54轮：**功能新增**——Monkey 最终报告增加自包含的可视化 HTML（统计卡片 / 问题分布 / 设备统计表 / 崩溃栈明细）；第55轮：**重启ADB掉线**——维护窗口内暂停自动轮询，避免本程序的 adb 客户端与命令的 kill/start 抢 server；第74轮：**增量安全复审**——logcat pkg / mirror_size 设备端命令注入、下载 ADS、打开扩展名拦截、源码包凭据泄露等 14 项；第73轮：**UI**——元素审查点图联动左树 + 设备栏全局层级；第75轮：**布局/功能**——设备栏抽离为整体左右布局 + 设备小卡 CPU/内存/温度指标） | 2026-12-18 |
| 累计修复缺陷 | 3 项安全（AUDIT-001/002/003）+ 1 项性能（PERF-002）+ 2 项 CI（CI-001/002）+ 3 项 UI 改进（UI-001/002/003）+ 3 项运行时缺陷（RUNTIME-001/002/003）+ 1 项整洁改进（LOG-001）+ 12 项交互改进（UX-001 指令台 Tab 路径补全；UX-002 元素树采集失败残留旧数据；UX-003 属性面板拖选复制不可用；UX-004 命令框按钮挤单行；UX-005 已 root 重复切换无提示；UX-006 工具区整页滚动带走顶部子 tab；UX-007 关于子 tab 缺图标；UX-008 配置页保存目录标签语义不清；UX-009 命令区路径显示过窄；UX-010 历史命令翻阅方向反了；UX-011 顶部主题切换未归入配置；UX-012 内置命令 title 看不到命令原文）；LOG-001 程序目录旁自动生成 logs 目录；另有 PERF-001 吞吐基准产出；增量复审 2 项（AUD-047-01/02）；设备掉线误判 2 项（AUD-048-01/02）；轮询时序/空结果确认 2 项（AUD-049-01/02）；轮询诊断/切换安全 2 项（AUD-050-01/02）；投屏关窗竞态 1 项（AUD-051-01）；第52轮复审无缺陷（未改代码）；断连宽限按刷新次数计 1 项（AUD-053-01）；Monkey 可视化 HTML 报告 1 项（第54轮，功能）；重启 ADB 期间轮询与 kill/start 抢 server 1 项（AUD-055-01） | 2026-12-10 |
| 累计修复提交 | `d2f507a`、`7f143b8`、`e884fbd`、`14a5779`、`79788b6`、`999449b`、`bc6a115`、`90778a6`、`0dfbfc9`、`00752a6`、`c8d7282`、`a86c1d7`（详见 git log；其中 `e3cc5ce`/`a5aed26` 为 CI 自动发版提交） | 2026-12-18 |
| 已完整审查模块 | 见下方矩阵 ✅/🔧/⏭️（**全部模块已逐文件覆盖**；第6/7轮新增性能维度） | — |
| 待审查 / 部分审查模块 | 无 | — |
| 最近一次全量测试 | Python 2205 passed / 1 skipped（第74轮安全复审新增 14 项回归用例；第75轮新增 `test_backend_devmetrics.py` 10 用例；全量 `ruff check .` 全绿）；前端最近一次全量 130 文件 0 失败（第75轮新增 `device_card_metrics.test.cjs` 19 断言；第73轮新增 `device_sidebar_global.test.cjs` + `ui_inspector` 2 场景） | 2026-12-18 |
| 最近一次静态检查 | `pyflakes backend core tools tests` 退出码 0；`ruff check .` 全绿；build/release 两份 YAML 可正常解析 | 2026-12-10 |
| CI 状态 | ✅ 无遗留异常：第75轮提交 `fa7778b` 触发 build run `599`（`50211860904`）全绿——「测试（Python 3.11 + 前端 jsdom）」「打包（Windows x64）」两个 job 均 success（打包 job 仅 tag 相关的版本号校验/发布步骤按预期 skipped）；上一提交 `d00443a` 的 run `598`（`50201220539`）、第74轮安全复审 `a86c1d7` 的 run `597` 亦全绿。历史失败 run `49980735759`(release) 为 `test_auto_report_once_per_run` 竞态已修复；`49970265691` 为历史前端用例失败，当前 HEAD 不复现；更早的 cancelled 均为 concurrency 取代（非失败） | 2026-12-18 |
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

| 编号 | 缺陷描述 | 等级 | 影响 | 修复方式 | 提交 | 验证 | 日期 |
|------|----------|------|------|----------|------|------|------|
| AUDIT-001 | 7 处安全白名单正则以 `$` 结尾，存在尾部换行绕过 | 低（纵深防御）| 带换行包名/mDNS/主机名可拼进设备端 shell 或回写配置 | 统一 `$`→`\Z`，补 3 个回归测试文件 | `d2f507a` | 1982 passed / ruff 全绿 | 2026-12-05 |
| AUDIT-002 | `core/ui_dump.py` MD5 未声明非安全用途，bandit 报 B324 HIGH | 提示（消除误报）| 静态扫描留 HIGH 告警、FIPS 环境可能拒绝 MD5，影响"无告警"标准 | 加 `usedforsecurity=False` + 注释，补指纹值锁定测试 | `e884fbd` | 指纹值不变 / 1982 passed / B324 消除 / ruff 全绿 | 2026-12-05 |
| AUDIT-003 | 本地 `.git/config` 的 remote URL 内嵌明文 PAT（clone 时带 token URL 写入）| 中（本地凭证泄露）| token 明文躺在 `.git/config`，git 报错会整条 URL 连同 token 回显——正是 `push_github.py` 警告的头号风险 | remote URL 改为干净 HTTPS URL；token 仅在推送时经环境变量临时注入（`-c http.extraHeader`），不留配置文件 | 本地环境加固（不入库，本轮清单提交同步记录）| `.git/config` 已无 PAT；干净 URL + 环境变量 token 认证成功；工作区/git 历史此前已确认无残留 | 2026-12-06 |

> 缺陷族明细：`core/monkey.py`、`core/appmgr.py`、`backend/perf_service.py` 的 `_PKG_RE`；`core/wireless.py` 的 `_HOST_RE`/`_IPV6_CHARS_RE`/`_MDNS_NAME_RE`/IP 检测正则；`backend/controller.py` 的 `_EXIT_RE`。
>
> AUDIT-002 说明：MD5 仅用于 UI 界面去重指纹（非签名/校验/口令派生），Python 3.9+ 的 `usedforsecurity=False` 显式声明意图，不改变取值（样例指纹值已锁定）。
>
> AUDIT-003 说明：这是**本地环境加固，不涉及仓库代码**（`.git/config` 不入库、git 历史与工作区文件此前核查均无 PAT 残留）。根因是首次 clone 用了带 token 的 HTTPS URL，token 被 git 写入 `.git/config`；这与项目 `tools/push_github.py` 开篇警告的场景完全一致。修复遵循该脚本的设计：remote 保持干净 URL，认证靠每次推送临时注入。后续推送统一用 `git -c http.extraHeader="Authorization: Basic <base64(token)>" push`，或直接用 `tools/push_github.py`。

### 性能专项（第6轮）

| 编号 | 项目 | 等级 | 结论 | 产出 | 验证 | 日期 |
|------|------|------|------|------|------|------|
| PERF-001 | 关键热路径缺少吞吐回归门禁 | 提示（防退化）| 项目热路径已高度优化（cProfile 实测），无需改生产代码；用宽松吞吐下限固化现状，防未来 O(n) 退化 | 新增 `tests/test_perf_baselines.py`（classify_line / match_filter / bus.push+take 三项吞吐下限）| 1985 passed / ruff 全绿；基准连跑 3 次稳定 | 2026-12-06 |
| PERF-002 | `ui_dump.build_tree` 的 XPath 同级消歧 O(n²)，宽列表界面卡死 | 中（性能缺陷）| 一个 parent 下 N 个同级节点时，`_xpath_seg` 对每个节点遍历全部兄弟重算签名（含正则+拼接），且 build_tree 对每个节点调用两次 → O(N²)。400 节点 350ms、1600 节点约 4s。改为按 parent 分组一次 `Counter` 统计签名出现次数，整体降为 O(N)：400→13.5ms、1600→62ms（提速 26~63x）| 改 `core/ui_dump.py`（新增 `_base_seg_sig` 不可变签名 + `dup_count` 可选参数，公开 API 向后兼容）；新增 2 测试（宽列表线性门禁 + 消歧正确性）| **输出逐字一致**（9 组 1074 节点 xpath/xpaths 对比无差异）；全量 1987 passed / ruff 全绿 | 2026-12-06 |

> 第6轮性能审查实测（开发机，取数量级参考）：`classify_line` 约 43 万行/s、`match_filter`(3 词) 约 44 万行/s、`bus.push` 约 56 万次/s、`bus.take` 约 665 万次/s。基准门禁取实测值的约 1/4，只挡数量级退化、不因机器差异误报。
>
> **诚实记录两次被否决的优化**：① 尝试给 `match_filter` 加字段小写缓存（初测显示多词场景 3.35x），严谨 A/B 复测发现 dict 查找抵消了 `.lower()` 收益、2 词场景反而 0.89x——**已撤销，不保留无收益改动**。② 实测异常预筛改用 casefold/lower/合并正则三种写法，现有 casefold 实现与其它写法同速、合并正则反而慢 6.5x——**确认现有实现最优**。结论：第6轮热路径已内建充分优化，本轮不生造改动，以吞吐基准门禁作为持久化产出。
>
> **第7轮深挖（PERF-002）**：第6轮实测的是「单行热路径」，未覆盖「构建整棵 UI 树」这类随界面复杂度放大的路径。cProfile 建 400 同级节点树，`_base_seg_preds` 被调用 96 万次（1200 节点 × 800）、占 80% 时间——根因是 `_xpath_seg` 对每个节点都遍历全部兄弟重跑正则，且 build_tree 对每个节点调用两次（主 XPath + 候选推荐各算一遍）。真机列表/网格界面几百节点很常见，400 节点就 350ms、1600 节点约 4s，直接卡死界面。修法：抽出不可变签名 `(段名, tuple(谓词))`，按 parent 分组一次 `Counter` 统计每个签名出现次数（`dup_count`），需消歧时直接查表，不再逐兄弟重算；`xpath_candidates` 复用同一 `dup_count` 避免二次扫描。公开函数加可选参数向后兼容。优化后函数调用 786 万→19.6 万，1600 节点 62ms，且 9 组 1074 节点的 xpath/xpaths 输出逐字不变。

### CI 专项（第8轮）

| 编号 | 缺陷描述 | 等级 | 影响 | 修复方式 | 提交 | 验证 | 日期 |
|------|----------|------|------|----------|------|------|------|
| CI-001 | `tests/test_backend_mf_native.py` 两处循环体内 `import time` 遮蔽模块级导入（第11行），pyflakes 报 F811 类错误退出码 1 | 高（阻塞全部 CI）| build.yml / release.yml 的「静态检查」步骤失败 → Python 单测、前端单测、Windows 打包全部跳过；近 10 次 CI（含更早提交）连续全红 | 删除循环内 2 处冗余 `import time`（模块级已导入，`time.sleep` 行为不变）| `0dfbfc9` | 本地用 CI 同款 `pyflakes`+`ruff 0.17.4` 复现并验证归零；相关 87 测试通过;新 run `47727454338` 实测 `test` job 全 9 步 success | 2026-12-07 |
| CI-002 | `native/adc_mf_sink.cpp:468` 使用 `SPEAKER_MONO`（MSVC error C2065: undeclared identifier），该文件在 Linux 沙箱编写、从未用 MSVC 编译验证 | 高（阻塞 Windows 打包）| CI-001 修复后 `test` job 转绿，`windows` job 首次真正执行 → 「编译同源录制 native 扩展」步骤失败，后续 DLL 指纹校验/exe 打包/Release 全 SKIP | 改为 `mmreg.h` 标准常量 `SPEAKER_FRONT_CENTER`（单声道掩码，值同为 0x4，行为不变；同段第 470 行已用该常量且编译无误）| `00752a6` | CI 日志实证唯一编译错误；新 run `47731088496` 实测 `windows` job 全步骤 success（native 编译+DLL 指纹+exe/zip 打包+上传全过），整个 run conclusion=success | 2026-12-07 |

> 根因定位过程：GitHub Actions 最近 10 次运行全部 `failure`，失败作业均为 build.yml 的 `test` job、失败步骤均为「静态检查（pyflakes + ruff）」，后续步骤全部 SKIP。本地精确执行 CI 命令（`python -m pyflakes backend core tools tests`）复现出 2 条报错、退出码 1；`ruff check .` 则全绿（因 ruff.toml 把 tests 目录 exclude 了），故 pyflakes 是唯一失败源。这与第5轮记录「ruff 全绿」并不矛盾——是 pyflakes 门禁在历史提交里一直红，与代码功能无关。
>
> **第9轮追加**：CI-001 修复推送后新 run `47727454338` 的 `test` job 9 步全绿（含前端 121 文件），但整个 run 仍 `failure`——因为 `windows` job 因 `needs: test` 此前一直没跑过，现在首次执行即暴露 native 编译错误 `SPEAKER_MONO: undeclared identifier`。这是被 CI-001 长期掩盖的第二层门禁问题。下载该 job 日志确认全文件唯一编译错误即此一处，改用已在同文件编译通过的标准常量修复。

### UI 改进（第10轮，用户反馈）

| 编号 | 需求 | 实现 | 涉及文件 | 验证 |
|------|------|------|----------|------|
| UI-001 | 元素审查右侧「界面预览」有无效截图时露破图 | `renderUiImage` 给 img 加 onload/onerror：解码成功标记 `data-ok=1`、失败则撤 src + 回退占位图 + 提示「截图数据无效」；与原有「重绘框」onload 合并，避免相互覆盖；error 解法绑防撤 src 二次重入 | `frontend/js/app.js`、`index.html` | 新测试覆盖失败回退/成功不被迟到 error 误伤 |
| UI-002 | 设备截图下方增加占位图 | 工具页截图卡片加 `#shot-empty`（设备示意 + 引导文案，复用 ui-empty 样式），未截图时显示、出预览后由 `showShotPreview` 隐藏 | `index.html`、`app.css`、`app.js` | 新测试覆盖初始显示/出预览后隐藏 |
| UI-003 | 「关于」页红框中的配置项移到「配置」tab | adb / adb 目录 / 命令超时保护 / 配置文件 / 运行日志及其说明从 overview pane 迁入 config pane；ID 不变故 JS 引用与事件绑定不受影响 | `index.html` | 新测试覆盖元素归属 + tab 切换显隐 |

> 三处均由用户截图反馈，属功能改进而非安全/性能缺陷。新增 `tests/frontend/ui_feedback_fixes.test.cjs`（26 断言）锁定行为，全量前端 122 文件 0 失败、Python 1987 passed、pyflakes/ruff 全绿。

### 运行时缺陷（第11轮，用户实测反馈）

| 编号 | 缺陷描述 | 等级 | 影响 | 修复方式 | 提交 | 验证 | 日期 |
|------|----------|------|------|----------|------|------|------|
| RUNTIME-001 | 跑完 monkey 再点「元素审查」必超时：后端 dump 因 uiautomator 忙碌失败（16.6s、`reason=dump_failed`），前端 15s 门禁先报「请求超时（15s）」 | 中（功能不可用）| 用户实测日志：10:52:30 报「请求超时（15s）」、10:52:32 后端返回 `ui_dump ms=16590.8 ok=False reason=dump_failed`。monkey 停止后界面动画/切换仍持续一小段时间，uiautomator 等不到 idle，tty/file 双通道均失败；前端固定 15s < 后端单通道 20s，必然先超时，两个错误叠加让用户误以为元素审查坏了 | ① 后端 `core/ui_dump.py` 新增 `is_uiautomator_busy()` 只挑「暂时性忙碌/占用」错误，`uielements.ui_dump` 首次失败且属此类时等 1.5s 重试一次（非暂时性错误仍快速失败）；② 前端 `captureUi` 对 ui_dump 显式传 `timeout=0`，与录屏收尾等长操作一致 | 本轮（见 git log 最新一条）| 新增 3 后端 + 4 前端断言；Python 1990 passed / 1 skipped、前端 122 文件 0 失败、pyflakes/ruff 全绿 | 2026-12-07 |

> 根因链：monkey 停止脚本只 kill monkey 进程，设备界面动画/切换还会持续一小段时间 → `uiautomator dump` 等不到 idle（`could not get idle state`）→ tty/file 双通道均失败、耗时 16.6s → 前端 `callApi` 固定 15s 先触发超时，后端随后又返回真实失败。修复采用「后端自恢复 + 前端解除误门禁」双管齐下：**没有**放宽后端 dump 的 20s 单通道上限（避免慢设备误判），**也没有**吞掉错误——非忙碌类错误仍快速失败并给出原文提示。

| 编号 | 缺陷描述 | 等级 | 影响 | 修复方式 | 提交 | 验证 | 日期 |
|------|----------|------|------|----------|------|------|------|
| RUNTIME-002 | 事件数（默认 1000）与「时长(分钟)」可同时填，语义冲突：用户设 10 分钟但命令仍带 1000 事件，实际 29.3 秒就跑完，定时形同虚设 | 中（配置失效）| 用户实测：命令 `monkey ... -v -v -v 1000`、说明写「按时长 600 秒」、实际耗时 29.3 秒。`normalize` 虽支持「时长+事件数留空→自动用上限」，但界面默认事件数 1000 不会自动清空，两者同时下发时后端按既有语义取事件数 | 界面做**互斥联动**：输入事件数即清空时长、输入时长即清空事件数，激活项青色高亮、另一项仍可点可输入（一输入即切回）；`monkeyCollectParams` 加兜底——两者同时非空（程序化回填/测试）时按最后编辑模式只留一个；更新 tooltip 与帮助文案，去掉「先到者为准」误导 | 本轮（见 git log 最新一条）| 前端 `monkey.test.cjs` 新增 13 断言（联动/高亮/兜底/二选一校验），91 通过；Python 1990 passed / 1 skipped、前端 122 文件 0 失败、pyflakes/ruff 全绿 | 2026-12-07 |

> 边界：**后端 `core/monkey.py` 未改**——`normalize` 保留「两者共存时事件数优先」的既有语义（`test_core_monkey.py` 有断言锁定），互斥完全在前端界面层 + 参数收集层实现；这样既满足用户「界面上互斥」的诉求，又不破坏 API 兼容性与既有测试。

| 编号 | 缺陷描述 | 等级 | 影响 | 修复方式 | 提交 | 验证 | 日期 |
|------|----------|------|------|----------|------|------|------|
| UX-001 | 指令台交互不灵活：①Tab 补全只补「命令第一个词」，输入 `cd D:\Data\E_Tool\des` 按 Tab 毫无反应；②候选列表连 `cd` 都没有；③当前路径 prompt 被 `max-width:300px` 截断成 `C:\Users\...`，无悬停看全文方式；④底部输入框与输出区视觉相近，辨识度低 | 低（交互体验）| 用户实测：输 `cd <路径>` 按 Tab 无补全、路径看不全，误以为「指令台不灵活 / 执行框是错的」 | 路径补全：新增 `core/path_complete.py`（纯逻辑、Linux CI 可测 Windows 路径），新增后端 `cmd_cwd`/`cmd_complete` RPC（按工作区 cwd 解析相对/绝对路径、scandir 列候选、目录加分隔符、限量 200、异常静默降级 best-effort）；前端 Tab 补全分双轨——第一词走本地命令名（`cd` 等已补入候选），参数位调后端列目录，候选条浮层显示并高亮、连续 Tab 循环、Esc 收起；prompt 加 `title` 全文 + hover 展开显示完整路径；输入框 placeholder 明确「Tab 补全命令/路径」；候选条 DOM 渲染防 XSS | 本轮（见 git log 最新一条）| `test_path_complete.py` 13 断言（分词/Windows 路径拆分/目录优先/有界/异常/API 集成）+ `cmd_tab_complete.test.cjs` 26 断言（命令名/路径补全/循环/无候选/prompt 回填/事件回填/XSS/Esc）；Python 2003 passed / 1 skipped、前端 123 文件 0 失败、pyflakes/ruff 全绿 | 2026-12-07 |

> 边界：`cmd_complete` 是 best-effort 辅助查询，**任何异常都静默降级成「无候选」**，不返回 `ok=False`、不弹错误——Tab 补全失败只是「按了没反应」，弹错误反而打扰用户。这符合「用户动作失败才播报」门禁的语义（辅助查询 ≠ 用户动作），无需进豁免名单。

| 编号 | 缺陷描述 | 等级 | 影响 | 修复方式 | 提交 | 验证 | 日期 |
|------|----------|------|------|----------|------|------|------|
| UX-002 | 元素采集失败时，左侧元素树 / 属性面板 / 截图仍完整保留上一次采集的内容，用户误以为那是本次最新结果 | 中（陈旧数据误导）| 用户实测「元素树会残留上次的元素信息（并不是最新的）」。`captureUi` 失败分支只 `uiSetStatus("采集失败")` 就 `return`，不清空 `uiState.flat` / 树 DOM / 属性面板；诊断脚本复现：成功采 2 节点→失败后树仍有 2 个旧节点 | 新增 `clearUiSnapshot(msg)` 统一清空 flat/byOrder/selected/collapsed/renderedSigs/树 DOM/属性面板/截图空态/元数据；采集失败分支调用它，让界面与「采集失败，无最新数据」一致。成功路径不变（全量/diff 渲染照旧），不影响搜索/折叠 diff 复用 | 本轮（见 git log 最新一条）| `ui_inspector.test.cjs` 新增 11 断言（失败后树/属性/空态清空、失败后重采刷新为最新数据、不残留旧文本）；全量 116 通过 | 2026-12-07 |
| UX-003 | 元素属性面板下方「单击长按拖选复制」不可用：拖选选不中文本，只有单击复制整值生效 | 低（交互体验）| pywebview 默认 `text_select=False` 全局禁文本选择，devinfo 值（`.devinfo-row .v`）与日志区都局部放开了 `user-select:text`，但 `.ui-prop-val` / `.ui-xpath-row` 没有——拖选时 `getSelection()` 恒为空，永远走整值复制分支 | CSS 给 `.ui-prop-val` / `.ui-xpath-row` 加 `user-select:text; -webkit-user-select:text; cursor:text`，与 devinfo 值同款手段；单击复制整值 / 拖选复制片段的判定（`onDevInfoValueMouseUp`）与事件委托（grid mouseup）本就齐全，放开选择后即真正可用 | 本轮（见 git log 最新一条）| `ui_inspector.test.cjs` 新增 5 断言（CSS 放开 user-select、复制委托与判定函数在位）；全量 116 通过 | 2026-12-07 |
| RUNTIME-003 | 部分电脑上一打开程序，之前连着的 adb 设备就掉线 | 高（连接被程序自己掐断）| `boot()` 后台无条件跑 `adb start-server`，而它并非幂等：server 已由 Android Studio / 手动 adb connect 启动且设备正连着时，server 忙得 ACK 超时或客户端版本不一致会让 adb 先 `host:kill` 再拉起，在途 `adb connect` 长连接全部断开。全仓多处注释已记载这条风险，唯独启动预热这一步没设防 | `_prewarm_adb_server` 先做纯 TCP 探测 `_adb_server_listening()`（127.0.0.1:5037，尊重 ANDROID_ADB_SERVER_PORT），server 在监听就跳过 `start-server`，确实不在才拉起（保留冷启提速）；版本探测 / adb_info 事件不变。首刷的 `adb devices -l` 本就能拉起 server，跳过不影响可用性 | 本轮（见 git log 最新一条）| `test_backend_controller.py` 新增 3 断言（server 活着跳过 / 不在仍拉起 / TCP 探测正确性与非法端口回落）；全量 2006 passed / 1 skipped、pyflakes/ruff 全绿 | 2026-12-07 |
| UX-004 | 指令输出区的命令输入行挤在单行：prompt（可达 300px）+ 输入框 + 执行 / 停止 / 保留输入三个按钮同处一行，用户实测太局促 | 低（交互体验）| 用户截图反馈：`.inputbar` 为单行 flex，`.cmd-input-wrap` 仅 `flex:1`，prompt 长时输入框被挤窄、三个按钮挤在行尾 | CSS `.cmd-input-wrap` 改为 `flex: 1 1 100%`，输入框独占第一行、按钮整组换到第二行；保留 `.inputbar` 的 `flex-wrap:wrap` 兜底窄面板；DOM 结构不动，新建/恢复工作区的 cloneNode 克隆零影响 | 本轮（见 git log 最新一条）| 新增 `cmd_input_wrap.test.cjs` 5 断言（CSS basis 100% / flex-wrap 兜底 / DOM 顺序）；全量前端 0 失败、Python 2006 passed / 1 skipped、pyflakes/ruff 全绿 | 2026-12-07 |
| UX-005 | 设备已 root 后再次点击 root，用户「没有任何反应」——程序其实跳过了，但提示只在底部状态栏日志里，看不到 | 低（反馈缺失）| `_skip_root_switch` 已在目标状态时只发 `info` 级 status（默认 `toast=False`），仅写状态栏、不弹窗、不进命令输出区；用户盯着 console 等反馈，误以为命令没执行 | 改为 `_ws_toast("warn", ...)`（切到别的页签也能看到）+ `_push_console("warn", ...)` 在命令输出区同步打印提示行，明确告知「已处于 root、已跳过、重复切换只会重启 adbd」；unroot 方向对称同样处理 | 本轮（见 git log 最新一条）| `test_backend_controller.py` 两个 root 用例各加 2 断言（toast 强提醒 + console warn 提示）；全量 2006 passed / 1 skipped、pyflakes/ruff 全绿 | 2026-12-07 |
| UX-006 | 工具区竖向滚动带着顶部子 tab 栏一起滚走，想切工具得先滚回顶部 | 低（交互体验）| 工具页整页滚动（`.tab[data-tab="tools"]{overflow:auto}`），子 tab 栏不是固定层，随内容滚出视口 | tab 自身改 `overflow:hidden`，顶部「保存目录行 + 子 tab 栏」`flex:none` 常驻；滚动下沉到 `#tool-panes`（`flex:1; min-height:0; overflow-y:auto`），吃满剩余高度内部滚动。Logcat 的 `#lc-panes` 另一套布局不受影响 | 本轮（见 git log 最新一条）| 更新 `tools_tab_scroll.test.cjs`（旧 overflow:auto 断言改新约定，13 断言全过）；真实 Chromium 实测滚动后顶部两行 Y 不变、panes.scrollTop 生效 | 2026-12-07 |
| UX-007 | 「设置」下「关于」子 tab 缺图标，与旁边「配置」齿轮 /「使用说明」书本视觉不齐 | 低（视觉一致性）| 关于按钮无 `data-icon`，另两个有；图标表 BTN_ICONS 也无 info 图形 | BTN_ICONS 新增 `info`（圆圈 i，线性风格与齿轮/书本一致），关于按钮加 `data-icon="info"`，复用既有 `.about-subtab .btn-ic` 尺寸样式 | 本轮（见 git log 最新一条）| 新增 `settings_ui_tweaks.test.cjs` 断言含启动后 svg 注入（8 项全过） | 2026-12-07 |
| UX-008 | 配置页「保存目录」标签语义不清：它就是截图/录屏/下载/抓取/诊断包共用的全局目录，但字面看不出 | 低（文案表意）| 标签仅「保存目录」，与工具 / Logcat / 文件三页各自字段同名，易误以为是某页专属 | 更名「全局文件统一保存目录」，该行加 `.about-row-savedir` 把 label 列 110px→180px 防折行；其余三页 label 不动 | 本轮（见 git log 最新一条）| `settings_ui_tweaks.test.cjs` 断言新文案 + 专用加宽 + 三页 label 仍为 3 处 | 2026-12-07 |
| UX-009 | 命令区路径 prompt 太窄，长路径（PS C:\UniAccessAgentDownLoadData\ADBDevices）被截断看不全 | 低（信息可见性）| `.cmd-prompt` 写死 `max-width:300px`，与输入区块宽度无关，窗口拉宽也不会多显示 | 改为 `max-width:50%`（相对 `.cmd-input-wrap` 内容盒），长路径最多占半行、短路径仍按内容自适应；`direction:ltr` 保留，末尾目录名仍可见 | 本轮（见 git log 最新一条）| `cmd_prompt_history.test.cjs` 断言 50% 且不再写死 300px；真实 Chromium 实测超长路径被钳制到 359px（占区块 47.2%），省略号生效、输入框仍剩 353px | 2026-12-07 |
| UX-010 | 命令区翻历史必须按下键，按上键没反应——与常规 shell 习惯相反 | 中（交互习惯违背）| 按键映射 `ArrowUp ? -1 : +1`，但 `dir` 实为 `_histIdx` 增量：-1 初值是草稿位，-2 会被钳回 -1，故 ↑ 恒回草稿、↓ 才取到最新一条 | 映射翻转为 `ArrowUp ? +1 : -1`（上键往更早翻、下键往更新翻回草稿），同步注释明确 dir 语义；执行后复位逻辑不变 | 本轮（见 git log 最新一条）| `cmd_prompt_history.test.cjs` 从源码提取 `_cmdHistoryNav` 真实函数体模拟按键序列（8 断言：↑ 逐级翻旧、越界钳制、↓ 逐级回新、越过最新恢复草稿），共 12 断言全过 | 2026-12-07 |
| UX-011 | 白天/黑夜（深/浅/随）主题切换常驻顶部标题栏，占空间且与其他设置项分散 | 低（信息架构）| 控件写在 `.topbar` 里当全局常驻件，但主题本质属于配置项 | 整块移入「设置 → 配置」页新增的「界面主题」about-row；id/class/三按钮全保留，`app.js` 按 `#theme-switch` 取元素故绑定不变；顶部只留连接状态与运行信息 | 本轮（见 git log 最新一条）| `theme_config_cmdtitle.test.cjs` DOM 位置断言（在配置 pane 内、不在 topbar、三态齐全）+ 点击浅色仍生效；既有 `theme.test.cjs` 21 断言全过；Chromium 实测标签 110px / 控件 100px 同行无溢出 | 2026-12-07 |
| UX-012 | 内置命令 hover 只显示名字与「程序内置默认」提示，看不到实际下发的命令内容 | 低（信息可见性）| `mkCmdChip` 内置分支的 title 只拼了 `c.name` + 内置说明，未消费 `c.commands` | 追加命令原文：单条直接给，多条按执行顺序 `1.` / `2.` 编号换行；note 仍拼在最后；用户自定义命令 title 完全不变 | 本轮（见 git log 最新一条）| `theme_config_cmdtitle.test.cjs` 用真实 app.js 渲染验证单条 / 多条 / 用户命令三类 title；新增测试共 13 断言全过 | 2026-12-07 |
| LOG-001 | 运行日志在程序（exe）目录旁自动生成 `logs/` 文件夹，发包/归档时多出一个不明目录，观感差 | 中（整洁性 / 交付观感）| `core.runtime_log` 初始化时按候选目录建 `logs/runtime.log`（RotatingFileHandler 轮转落盘）| 整体取消落盘：日志改记录在**进程内存环形缓冲**（deque，保留最近 2000 行，线程安全、格式化失败单条丢弃）；脱敏 / 幂等 / stderr / `ADBDC_LOG_LEVEL` 全部保留；`runtime_log_info` 改返回内存模式与行数，`open_log_dir` 替换为 `runtime_log_recent`；前端配置页按钮改「查看日志」，新增日志弹窗（复用状态弹窗骨架）拉取最近 500 行供框选 / 复制；monkey 的 log_dir（用户自选输出目录）与 `crash_*.log`（崩溃兜底）不受影响 | 本轮（见 git log 最新一条）| 重写 `test_core_runtime_log.py`（12 断言，含「不建目录不写文件」核心回归）与 `test_backend_runtime_logging.py`（13 断言改内存断言 + recent 接口）；新增 `log_modal.test.cjs`（25 断言：按钮文案、弹窗骨架、渲染顺序、提示条数、复制全文、遮罩关闭、空日志占位）| 2026-12-07 |

> 边界：UX-002 **不动成功路径**——`clearUiSnapshot` 只在采集失败 / 结果不可用时调用；手动采集（full）与自动刷新（diff）的成功渲染逻辑、搜索/折叠的 DOM 复用均保持原样。UX-003 **只放开选择**，复制逻辑（单击整值 / 拖选片段 / `just-copied` 视觉反馈 / 剪贴板降级）沿用 devinfo 那套已验证的实现，不重复造轮子。

---

## 四、待办清单（下一轮目标）

按优先级排序，每轮聚焦 1-3 项，完成后更新本清单并推送。

- [x] **P1** 深入审查 `core/clipboard.py` 全文 —— 第2轮完成，防护完善
- [x] **P1** 审查 `backend/scrcpy_service.py` / `mirror_service.py` —— 第2轮完成，进程调用与帧服务安全
- [x] **P1** 审查 `core/apk.py` / `ui_dump.py` —— 第2轮完成，XML 三闸防护；MD5 加固见 AUDIT-002
- [x] **P2** 审查 `backend/logcat_service.py` + `core/logcat.py` —— 第3轮完成，子串匹配无 ReDoS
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
| 2026-12-05 | 1 | 建立清单；记录首轮审查（已覆盖命令执行/SSRF/路径/XSS/配置）与 AUDIT-001 修复 | `d2f507a` |
| 2026-12-05 | 2 | P1 五模块（clipboard/scrcpy/mirror/apk/ui_dump）系统审查完成，均防护完善；修复 AUDIT-002（MD5 加 usedforsecurity=False）并补指纹锁定测试；更新矩阵/台账/待办 | `e884fbd` |
| 2026-12-05 | 3 | P2 八模块（logcat×2、mf×2、screen、settings、commands、native C++）系统审查，共 8388 行，均防护完善、无实质缺陷；本轮仅更新清单状态（无代码修复） | `14a5779` |
| 2026-12-06 | 4 | P3 收尾（tools×4、main.py、filelock/tmpfiles/longpath/imgbytes，共 2674 行）系统审查，防护完善；发现并清理本地 `.git/config` remote URL 明文 PAT（AUDIT-003，本地环境加固不入库）。 | `79788b6` |
| 2026-12-06 | 5（逐文件收官）| 补齐此前 ⚠️/🔲 的 25 个模块（diag/record/命令/音频/设备服务/基础设施/剩余 controllers，共 8185 行）逐文件通读，均防护完善。bandit 唯一 MEDIUM（B104）经核实为 `0.0.0.0` 字符串误报；`_HEX_RE` 颜色校验的 `$` 经实测被紧邻 `.strip()` 完全挡住，判定免修（不生造改动）。**五轮完成全仓库逐文件审查**，累计 3 项修复。 | `999449b` |
| 2026-12-06 | 6（性能专项）| cProfile 实测 logcat 分类/过滤、bus 事件总线、异常预筛、perf 增量快照等全部热路径，确认项目性能已内建充分优化（deque、预解析、seq 算术、DocumentFragment、分帧渲染等）。A/B 复测否决 2 个无收益优化（字段小写缓存、异常预筛改写）并撤销，不生造改动。新增 3 项吞吐基准门禁（PERF-001）固化现状、防 O(n) 退化。 | `bc6a115` |
| 2026-12-06 | 7（性能深挖）| 突破第6轮「单行热路径」视角，剖析随界面复杂度放大的建树路径：cProfile 定位 `ui_dump.build_tree` 的 XPath 同级消歧为 O(n²)（96 万次 `_base_seg_preds` 调用、400 节点 350ms）。修复为按 parent 分组一次 `Counter` 统计签名 + `dup_count` 复用，降为 O(n)；1600 节点 4s→62ms（26~63x），9 组 1074 节点输出逐字不变。新增宽列表线性门禁 + 消歧正确性 2 个测试。 | `90778a6` |
| 2026-12-07 | 8（CI 修复）| 排查 GitHub Actions 近 10 次运行全部 failure：失败步骤均为 build.yml 的「静态检查（pyflakes + ruff）」，后续单测/打包全被跳过。本地用 CI 同款工具复现，根因是 `tests/test_backend_mf_native.py` 两处循环内 `import time` 遮蔽模块级导入（pyflakes 退出码 1；ruff 因 tests 被 exclude 而全绿，故一直没被发现）。删除 2 行冗余 import，pyflakes 归零、87 相关测试通过。新 run `47727454338` 实测 `test` job 9 步全绿。 | `0dfbfc9` |
| 2026-12-07 | 9（CI 修复）| `test` job 转绿但整个 run 仍 failure——windows job 因 `needs: test` 此前从未执行，首次跑即暴露 native 编译错误 `adc_mf_sink.cpp:468 error C2065: SPEAKER_MONO undeclared identifier`（该文件 Linux 沙箱编写、未经 MSVC 验证）。下载 job 日志确认全文件唯一编译错误即此一处；`SPEAKER_MONO` 非标准常量，改用同段已编译通过的 `mmreg.h` 标准常量 `SPEAKER_FRONT_CENTER`（单声道掩码，值同为 0x4，行为不变）。推送时遇 CI 自动发版提交 `e3cc5ce`（版本号 v2026.1207.0120）致非快进，用 rebase 化解（不 force push）。新 run `47731088496` 实测两个 job 全 success，**CI 恢复全绿**。 | `00752a6` |
| 2026-12-07 | 10（UI 改进，用户反馈）| 按截图反馈修 3 处：①元素审查右侧无效截图露破图 → img 加 load/error 判断，失败回退占位图并提示；②设备截图下方加占位图，出预览后隐藏；③「关于」页红框中的 adb/超时/配置/日志等配置项迁到「配置」tab。新增 `ui_feedback_fixes.test.cjs`（26 断言）。前端 122 文件 0 失败、Python 1987 passed、静态检查全绿。 | `c8d7282` |
| 2026-12-07 | 11（运行时缺陷修复，用户实测）| 用户反馈「跑完 monkey 再点元素审查会超时」：日志显示 10:52:30 前端报「请求超时（15s）」、10:52:32 后端 `ui_dump ms=16590.8 ok=False reason=dump_failed`。根因是 monkey 停止后界面持续动画，uiautomator dump 等不到 idle，tty/file 双通道均失败耗时 16.6s，而前端 `callApi` 固定 15s 先触发超时。修复双管齐下：① `core/ui_dump.py` 新增 `is_uiautomator_busy()` 识别暂时性忙碌/占用错误，`uielements.ui_dump` 首次失败且属此类时等 1.5s 重试一次（独立 `_sleep_before_retry` 函数便于测试隔离；非暂时性错误不重试）；② `frontend/js/app.js` 的 `captureUi` 对 ui_dump 显式传 `timeout=0`，与录屏收尾等长操作一致。新增 3 后端单测（判定函数/重试成功/非忙碌不重试）+ 4 前端断言（加速 15s 门禁验证慢采集不被误杀）。Python 1990 passed / 1 skipped、前端 122 文件 0 失败、pyflakes/ruff 全绿。 | `5d19dd3` |
| 2026-12-07 | 12（运行时缺陷修复，用户实测）| 用户反馈「事件数默认 1000，设了运行时长 10 分钟，实际只跑 29.3 秒」：命令仍带 `1000` 事件、时长是本地看门狗先到才生效，事件数跑完 monkey 自行退出，定时形同虚设。按用户要求把界面做成互斥联动：`app.js` 新增 `syncMonkeyRunMode()`，输入事件数即清空时长、输入时长即清空事件数，激活项加 `.monkey-active` 青色描边高亮，另一项不 disable（仍可点、一输入即切回）；`monkeyCollectParams` 加兜底，两者同时非空（程序化回填/测试）时按 `monkeyRunMode` 只保留一个，杜绝两者同时下发；HTML 更新两框 title 与帮助文案（去掉「先到者为准」，改「互斥」）。**后端 `core/monkey.py` 未动**（`normalize` 既有「两者共存事件数优先」语义由单测锁定，互斥只在界面层实现，保 API 兼容）。`monkey.test.cjs` 新增 [O]/[P] 共 13 断言并修正 [B]/[L] 旧断言。Python 1990 passed / 1 skipped、前端 122 文件 0 失败、pyflakes/ruff 全绿。 | `fc39b1e` |
| 2026-12-07 | 13（交互改进，用户实测）| 用户反馈「指令台不灵活：不能 Tab 补全、看不到当前路径、执行框容易让人理解为错的」。根因：Tab 补全只补命令第一词、`cd` 都不在候选里，路径补全完全缺失；prompt 被 `max-width:300px` 截断成 `C:\Users\...` 且无悬停看全文；输入框与输出区视觉相近。修复：①新增 `core/path_complete.py`（分词/Windows 路径拆分/scandir 候选，纯逻辑 Linux CI 可测），后端 `CommandMixin` 新增 `cmd_cwd`/`cmd_complete` 两个 RPC（按工作区 cwd 解析相对/绝对路径、目录加分隔符、限量 200、异常静默降级 best-effort）；②前端 Tab 补全改双轨——光标在首词走本地命令名补全（`cd`/`chdir` 已补入候选），参数位（含 `cd <路径>`）异步调后端列目录，候选条浮层显示+高亮、连续 Tab 循环不再打后端、Esc 收起、DOM+textContent 渲染防 XSS；③prompt 加 `title` 全文 + hover 展开（`refreshPromptCwd` 首屏/新工作区拉取 + console prompt 事件实时回填）；④输入框 placeholder 改为「输入命令… Tab 补全命令 / 路径」提升辨识度。`cmd_complete` 异常时返回 `ok=True`+空候选（辅助查询静默降级，符合「用户动作失败才播报」门禁）。`test_path_complete.py` 13 断言 + `cmd_tab_complete.test.cjs` 26 断言；Python 2003 passed / 1 skipped、前端 123 文件 0 失败、pyflakes/ruff 全绿。 | `0138d36` |
| 2026-12-07 | 14（交互改进，用户实测）| 用户反馈两点：①「元素采集时左侧元素树残留上次元素信息（不是最新的）」；②「下方属性处单击长按拖选复制没实现出来」。诊断复现：成功采 2 节点→再采集失败后树仍有 2 个旧节点——根因是 `captureUi` 失败分支只报状态就 `return`，不清空 `uiState.flat`/树 DOM/属性面板/截图。修复 UX-002：新增 `clearUiSnapshot(msg)` 统一清空快照（flat/byOrder/selected/collapsed/renderedSigs/树 DOM/属性/XPath/截图空态/元数据），失败分支调用，界面与「失败无数据」一致；成功路径（full 全量 / auto diff 复用）不动。UX-003：属性复制的事件委托（grid mouseup）与单击整值/拖选片段判定（`onDevInfoValueMouseUp`）本就齐全，但 pywebview 默认 `text_select=False` 全局禁选、`.ui-prop-val`/`.ui-xpath-row` 未像 devinfo 值那样局部放开 `user-select:text`，导致 `getSelection()` 恒空、拖选复制从未生效——CSS 补上 `user-select:text; -webkit-user-select:text; cursor:text` 后即真正可用。`ui_inspector.test.cjs` 新增 16 断言（失败清空树/属性/空态、失败后重采刷新为最新、不残留旧文本；CSS 放开选择 + 复制委托在位），达 116 通过；Python 2003 passed / 1 skipped、前端 123 文件 0 失败、pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-07 | 15（运行时缺陷修复，用户实测）| 用户反馈「部分电脑上每打开程序，之前连着的 adb 设备就掉线」。全局排查启动链路：唯一在启动期碰 adb server 的是 `boot()` 后台的 `_prewarm_adb_server`，它**无条件**执行 `adb start-server`。而仓库多处注释早已记载这条命令并非幂等——server 活着但忙得 ACK 超时 / 客户端版本不一致时，adb 客户端会先 `host:kill` 杀掉在跑的 server 再拉起，所有 `adb connect` 长连接随之断开（录屏自愈路径为此专门设了 `inflight_guard`，启动预热却漏防）。修复：`backend/controllers/settings.py` 新增纯 TCP 探测 `_adb_server_listening()`（连 127.0.0.1:<ANDROID_ADB_SERVER_PORT 或 5037>，0.3s 超时，失败回落原逻辑），预热时 server 在监听就跳过 `start-server`，确实不在才拉起；`adb version` 探测 / adb_info 事件 / 版本缓存全部不变，首刷 `adb devices -l` 本就能拉起 server 故不影响可用性。同步更新 `base.py` 启动注释。新增 3 后端断言（活着跳过、不在拉起、探测正确性与非法端口回落）；Python 2006 passed / 1 skipped、pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |

| 2026-12-07 | 16（交互改进，用户实测）| 用户反馈两点：①「指令输出区的命令输入行挤在单行」——prompt（可达 300px）+ 输入框 + 执行/停止/保留输入同处一行太局促；②「设备已 root 后再次点击，没有任何反应」——程序其实跳过了但提示只在底部状态栏日志，用户盯着 console 看不到。根因：① `.inputbar` 单行 flex、`.cmd-input-wrap` 仅 `flex:1`，长 prompt 把输入框和按钮挤到行尾；② `_skip_root_switch` 已在目标状态时只发 `info` 级 status（`toast=False`），仅写状态栏不弹窗、不进命令区。修复 UX-004：`.cmd-input-wrap` 改 `flex: 1 1 100%`，输入框独占第一行、按钮整组换到第二行，保留 `flex-wrap:wrap` 兜底窄面板，DOM 不动故新建/恢复工作区的 cloneNode 克隆零影响。UX-005：改为 `_ws_toast("warn",...)`（跨页签可见）+ `_push_console("warn",...)` 命令区同步打印，明确告知「已 root/未 root、已跳过、重复切换只会重启 adbd」，unroot 方向对称。新增 `cmd_input_wrap.test.cjs` 5 断言（CSS basis 100%/flex-wrap 兜底/DOM 顺序），`test_backend_controller.py` 两 root 用例各加 2 断言（toast + console warn）；全量 Python 2006 passed / 1 skipped、pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-07 | 17（交互改进，用户实测）| 用户反馈三点：①「工具区竖向滚动区域收缩进各子 tab 内部，保持顶部 tab 固定」；②「设置下方的关于补 icon 小图标」；③「配置中的保存目录更名为全局文件统一保存目录」。修复 UX-006：工具页由整页滚动改为滚动下沉——`.tab[data-tab="tools"]` 从 `overflow:auto` 改 `overflow:hidden`，顶部保存目录行 + 子 tab 栏 `flex:none` 常驻，`#tool-panes` 设 `flex:1 1 auto; min-height:0; overflow-y:auto` 吃满剩余高度内部滚动（`min-height:0` 是关键，否则 flex 子项 min-height:auto 撑破容器不滚）；Logcat 的 `#lc-panes` 是另一套 flex 布局不受影响。UX-007：BTN_ICONS 新增 `info`（圆圈 i），关于按钮加 `data-icon="info"`，复用 `.about-subtab .btn-ic` 尺寸样式。UX-008：配置页标签更名「全局文件统一保存目录」，加 `.about-row-savedir > span{width:180px}` 防 9 字折行，工具/Logcat/文件三页同名 label 不动。更新 `tools_tab_scroll.test.cjs` 旧 overflow:auto 断言为新约定（13 断言全过），新增 `settings_ui_tweaks.test.cjs`（8 断言含启动后 svg 注入）；真实 Chromium 实测滚动后顶部两行 Y 不变、panes 独立滚动。 | 本轮提交见 git log 最新一条 |
| 2026-12-07 | 18（交互改进，用户实测）| 用户反馈两点：①「命令输入区路径显示长度更宽一点，默认占到区块 50%」；②「上下翻历史命令应采用常用习惯：按上键翻出历史，目前要按下键」。修复 UX-009：`.cmd-prompt` 的 `max-width:300px` 改 `50%`（相对 `.cmd-input-wrap` 内容盒），长路径最多占半行、短路径按内容自适应，`direction:ltr` 保留（省略中段、末尾目录名可见）；DOM 不动故多工作区 cloneNode 克隆零影响。UX-010：根因是按键映射 `ArrowUp ? -1 : +1` 与 `_histIdx` 增量语义写反——初值 -1 是草稿位、再 -1 被 `if(idx<-1) idx=-1` 钳回，故 ↑ 恒回草稿、↓ 才取最新一条；翻转为 `ArrowUp ? +1 : -1` 并更新注释明确 dir 是索引增量而非按键方向。新增 `cmd_prompt_history.test.cjs`（12 断言：CSS 50%/按键映射文本 + 从 app.js 提取真实函数体模拟 ↑↓ 序列含越界钳制与草稿恢复），顺手修正 `cmd_input_wrap.test.cjs` 里过时的 300px 注释；真实 Chromium 实测超长路径钳制到内容盒 50%（359px / 718px = 占区块 47.2%），比旧 300px 多显示约 7 字符。 | 本轮提交见 git log 最新一条 |
| 2026-12-07 | 19（交互改进，用户实测）| 用户反馈两点：①「将顶部的白天/黑夜模式移至配置 tab 中」；②「命令台中的内置命令增加 title 展示，显示出其具体的命令内容」。修复 UX-011：`.theme-switch`（深/浅/随三态）从顶部 `.topbar` 整块移入「设置 → 配置」页新增的「界面主题」about-row，id/class 与三个按钮原样保留，`app.js` 通过 `#theme-switch` 取元素故绑定 / 落盘 / 原生标题栏联动均不受影响；顶部只留连接状态胶囊与运行信息跑马灯。UX-012：`mkCmdChip` 内置分支 title 追加 `c.commands` 命令原文——单条直接显示、多条按 `1./2.` 执行顺序编号，note 仍拼在最后不与命令混淆，用户自定义命令 title 不变（50 条内置命令中 3 条含多条命令，故编号展示必要）。新增 `theme_config_cmdtitle.test.cjs`（13 断言：DOM 新位置 + 三态齐全 + 点击仍切换 + 真实 app.js 渲染三类 title）；既有 theme / builtin_command_badge / cmd_note 专项全过；Chromium 实测配置页「界面主题」行标签 110px、控件 100px 同行无溢出。 | 本轮提交见 git log 最新一条 |
| 2026-12-07 | 20（整洁改进，用户实测）| 用户反馈程序目录旁多出 `logs` 文件夹（附截图），要求「取消掉 logs 目录的生成相关逻辑，将其改为记录在程序内」。LOG-001：`core.runtime_log` 移除目录候选 / makedirs / RotatingFileHandler 全部落盘逻辑，改为进程内存 deque 环形缓冲（2000 行），凭据打码、幂等、stderr、`ADBDC_LOG_LEVEL` 均不变；设置接口 `runtime_log_info` 改内存信息、`open_log_dir` 替换为 `runtime_log_recent`（旧→新返回最近行）；前端配置页「打开目录」改「查看日志」，新增日志弹窗（复用 status-modal 骨架）打开即拉最近 500 行、支持框选 / 一键复制 / Esc 关闭；README 同步改写。monkey 的 `log_dir` 为用户自选 monkey 输出目录、`crash_*.log` 为崩溃兜底，均不属于 logs 目录生成逻辑，保持不动。重写两个日志测试 + 新增 `log_modal.test.cjs`。 | 本轮提交见 git log 最新一条 |
| 2026-12-09 | 40（安全/缺陷 + CI）| ① `core/path_complete.py` 候选只回名称、前端整段替换 token，导致 `cd D:\Data\Te<Tab>` 变成 `cd Test/`：改为 `_literal_head()` 拼回目录前缀（含引号闭合），并展开 `~`；② `_download_base()` 在 Windows 被 ntpath 误导，`..\evil` 检查成 `evil` 而 adb 落到父目录：新增 POSIX 语义 `_download_leaf()`，含 `\` 的远端文件名在起 adb 前拒绝；③ `release.yml` 顶层收紧为 `contents: read`，仅 prepare/windows 提权；`build.yml` 的 `${{ github.ref_name }}` 改经 env 传入，消除 pwsh 脚本注入。全量 pytest 2067 passed / 1 skipped，前端 128 文件 0 失败，pyflakes/ruff 全绿；远程 CI 无遗留异常。 | 本轮提交见 git log 最新一条 |
| 2026-12-09 | 41（设备掉线诊断）| 用户日志显示设备 15:59 前在线，随后 `error: closed`、16:25 `device not found`；本次会话无 `device.heal_start_server`，程序未自动重启 server，唯一主动断线动作是 15:59:09 的 `adb root`（重启 adbd 属预期）。修复残余风险：`_adb_server_listening()` 拆为三态 `_adb_server_probe()`，只有「连接被拒绝」才 start-server，超时/EDR 拦截按不确定跳过；新增预热与设备 recovered/absent/gone/state_changed 运行日志。全量 pytest 2068 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-09 | 42（录制/性能/日志）| ① v36 全走 MF 后自动死亡收尾仍只问旧 VideoRecorder，MF 读线程报错退出会导致界面永久「录制中」且 `_sessions` 永久压住 adb 自愈：新增 `failed/_user_stop/failed_serials()` 并合并收尾；② `_apply_focus` 切包只清 `_prev`，`_collect` 又把旧包 cur 当基线，下一帧算出假 FPS：切包时同步清 cur 的 frames/janky/jank_cum/proc；③ perf_start 慢启动期间 stop 读不到未发布会话，start 随后仍发布：新增 `_perf_gen` 世代号，发布前比对、过期即停；④ `sess["logcat_notes"]` 从未写入导致「日志有缺口」告警是死代码：MF 收尾补算。全量 pytest 2073 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-09 | 43（应用管理/Monkey）| ① 应用列表返回 serial 但前端丢弃，动作在首台离线后落到另一台设备，可能误删同名包：前端固定回传 `appmgrSerial`；② `pm uninstall/clear` 失败时部分 ROM 退出码 0 只打印 `Failure [...]`，旧实现判成功并从列表移除：解析 stdout/stderr 的 failure/error 行，非零码+空输出也判失败；③ `monkey_stop(None)` 取“已勾选且在线”设备，取消勾选/掉线后无法停止仍在注入的会话：改取 `_monkey_runs` 中未完成项；④ Popen 后不复查 `stopped` 且 terminate 在 stale 分支内，旧 adb/monkey 不会被杀：复查 stopped，terminate 移出 stale 分支。另记录 5 项待修复发现（APK 安装收尾、Monkey incidents 无界、内置命令可被顶替、命令退出码吞掉、应用动作无在途锁）。全量 pytest 2077 passed / 1 skipped，前端 appmgr 25 断言通过，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-09 | 44（待修复项收口）| ① `IncidentWriter` 在 `--ignore-crashes` 下无边界可闭合，incidents.txt 可退化为全量日志、导出整读内存：单段上限 400 行并写截断标记，回读只取尾部 4 MiB；② 应用管理同一 `(serial,pkg)` 连点可并发下发 pm 命令：新增在途集合与锁，重复请求提示并拒绝，finally 释放。AUD-043-01/04 仍待专项，AUD-043-03 确认属“用户覆盖内置”的设计能力，保留不改。全量 pytest 2079 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-09 | 45（待修复项收口）| ① APK 安装由 `subprocess.run` 改为可登记 Popen：`_apk_install_procs` + 锁，shutdown 前统一 kill+wait，超时也显式 kill，Windows 不再残留孤儿 `adb install`；保留 testOnly `-t` 重试；② sentinel 协议扩展为「路径、$?、$LASTEXITCODE」，`run()` 将退出状态暴露为 `last_exit_ok/last_exit_code`，命令库逐条播报「命令失败（退出码 N）」且结束时改显示「✗ 完成：N 条命令失败」；旧两段 sentinel 继续按成功兼容。全量 pytest 2086 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 46（增量复审）| `split_path` 只剥「成对」引号：用户只输左引号就按 Tab（`cd "D:\Program Files\Gi<Tab>`）时，左引号留在 head 里使 `ntpath.isabs` 判 False，目录被当相对 cwd、scandir 必然失败，候选恒空。改为左右引号分别剥离（仍不动 `_literal_head` 回填原文），补 1 个未闭合引号用例。全量 pytest 2087 passed / 1 skipped，前端 128 文件 0 失败，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 47（增量复审）| ① `core/rootguard.root_state` 把 `id -u` 的非数字输出（个别 ROM 用 `id` 别名打印 `uid=0(root) ...`）直接返回 False，而 False 语义是「确认未 root」——`adb unroot` 会被判成「已在目标状态」静默跳过，与模块要防的方向相反；改为仅纯数字 uid 才下结论，非数字退到 `whoami`，仍失败返回 None。② `backend/file_service._finalize_download` 先查净化名，同一远端文件重复下载时返回上次旧文件、新原件留在旁边；改为先取本次按原名落地的文件并尽力改名。补 3 个用例。全量 pytest 2090 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 48（用户实测设备掉线）| 用户反馈程序运行期间某些 adb 设备掉线、PowerShell 单独查却一直在线。排查自动轮询 `DeviceManager._poll_devices`：① 只看 stdout 不看 returncode，adb 客户端连不上 daemon / server 版本不匹配时 stdout 为空，被当成「设备全拔了」，3 个宽限周期（约 15s）后移除在线设备 → 改为 rc!=0 且解析不出设备时按刷新失败保留快照，并带上 stderr；② 连续 2 轮失败后的 `adb start-server` 自愈会先 kill 忙 server 再拉起，掐断在途连接与无线设备 → 新增 `_adb_server_down()` TCP 探测，server 仍监听 / 探测不确定时跳过自愈并记 `heal_skip_server_alive`。补 2 个用例。全量 pytest 2092 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 49（轮询链路复审）| 围绕每 5s 的 `adb devices -l` 再查两处：① 旧实现把「最后一次非 None 输出」当结论，于是「第一次成功为空 + 第二次超时」会返回空列表，宽限后移除在线设备 → 改为记录最后一次尝试是否成功为空，只有成功为空才接受，最后一次失败则整轮按失败保留快照；② `_acquire`/`_busy_since`/`_last_fail_notice` 与自动轮询排期都用墙钟，NTP 或手动改时间会让活刷新被误判卡死（并发刷新）或卡死信号永不触发；且按「本轮开始+5s」排期会在 adb 超时 20s 后立刻再刷，连轴施压忙 server → 统一改 monotonic，并以「本轮结束时刻」排下一轮。补 1 个用例。全量 pytest 2093 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 50（轮询诊断/切换安全）| ① `_poll_devices` 只读 stdout，客户端与 server 版本不一致时 stderr 的「killing...」被丢弃，用户只看到设备反复掉线却不知根因 → 识别后一次性告警并提示统一 adb 版本；② `_do_switch_adb` 先 kill-server 再 apply 新目录，候选目录事后被删/无 adb.exe 时设备白白掉线且新 server 起不来 → 改为切换前校验目标，不可用直接拒绝；`adb_path_remove` 回退时只选第一个真正可用的候选。补 3 个用例。全量 pytest 2096 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 51（投屏生命周期复审）| 精读 `scrcpy_service` / `mirror_service` / `audio_service` / `controllers/commands`，确认前者存在一处关窗竞态：`_spawn` 先摘 `_spawning`、释放锁，再重新加锁登记 `_procs`；`close_all` 若落在这两次加锁之间，既看不到 `_spawning`（已摘）也看不到 `_procs`（未登记），刚起的 scrcpy 进程两边都没收走，关窗后继续占着 adb 输入 → 登记前复查 `_closing_serials`，命中则就地 terminate 并删除日志（AUD-051-01）。其余三个模块未发现真实缺陷：`PipeMirror`/`SnapMirror`/`FrameServer` 的失败收尾、pipe 关闭、帧服务回环校验均完善；`DeviceAudioCapture`/`MicRecorder` 已随 v36 全走 MF 退出主链路；`commands.py` 的导入归一化 / 工作区锁 / root 切换保护无新问题。补 1 个确定性竞态用例（用加锁钩子在目标窗口插入 `close_all`）。全量 pytest 2097 passed / 1 skipped，pyflakes/ruff 全绿。本轮未改前端。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 52（增量复审）| 精读 `core/shell.py`、`core/apk.py` + `backend/controllers/apk.py`、`backend/logcat_service.py`：sentinel 协议与超时收尾、adb install 的 Popen 登记/超时/批次账、logcat 监控与抓取的停止窗口/重连续写/写盘异常路径均未发现需修复缺陷。审查中曾怀疑「抓取写盘失败会被当成链路抖动进入自动重启循环」，实测确认 `except` 内的 `break` 词法上属于外层抓取 `while`，会直接结束抓取（仅 1 次 Popen、无 reconnecting 事件），属误判，未改代码。全量 pytest 2097 passed / 1 skipped，pyflakes/ruff 全绿；本轮无代码变更。 | — |
| 2026-12-10 | 55（用户实测：重启 ADB 后设备只短暂在线）| 日志：`14:56:27` 重启 ADB → `:30` 检测到设备并立刻 `列出目录失败 /: error: closed` → `:36` 短暂失联 → `:52` 移除（宽限 15s 已生效，但设备没回来）。根因不在宽限：命令是 taskkill → kill-server → start-server，而 5s 自动轮询/自愈的 adb 客户端在 server 不在时会**自动拉起 server**，与命令的 kill-server 交叉，几秒内 server 被反复杀/拉，USB transport 被撕掉；设备恰在窗口内可见，前端又立刻发 `adb shell ls`，撞上被杀的 server 得到 `error: closed`。修复：新增 adb 服务端维护窗口（`ADB_MAINTENANCE_QUIET_S=6s`），`_run_entries` 执行 kill-server / start-server / taskkill adb 前调用 `DeviceManager.pause_adb()`；窗口内 refresh 直接跳过（不推进失败计数与失联宽限），在途刷新的重试/自愈前再检查并中止。补 3 个用例。全量 pytest 2104 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 54（功能新增：Monkey 可视化报告）| 需求：Monkey 最终报告增加可视化 HTML 统计分析。新增 `core.monkey_report.build_html_report`：概览卡片（设备数 / 事件 / 崩溃 / ANR / 总耗时 / 问题设备）、每设备崩溃/ANR 条形图、设备统计表（含每千事件问题率与结束原因）、逐设备可折叠明细（崩溃栈 + 输出尾部）；纯内联 CSS、无外部资源，断网可双击打开。后端测试结束自动在日志目录同时写 `report.txt` + `report.html`；手动导出同时写文本与 HTML 两份并返回 `html` 路径，前端导出后自动用默认浏览器打开 HTML。动态内容（序列号/命令/输出/堆栈）全部 `html.escape`，避免本地报告被 monkey 输出注入脚本。补 3 个核心用例（结构统计、XSS 转义、空列表）并更新导出/自动落盘断言；全量 pytest 2101 passed / 1 skipped，前端 monkey 91 项通过，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-10 | 53（用户实测设备掉线）| 用户日志：执行「重启ADB」后设备短暂出现（`adb devices` 可见），随后 `error: closed`、`短暂失联`、**9~10 秒**就被「已断开（已移除）」；日志里 11:23:03 有一条手动「刷新完成」，说明宽限被手动刷新加速了。根因：`core/devices.plan_devices` 用「连续缺失刷新次数 ≥ 3」判定真正断开，任何一次 `refresh`（自动轮询 / 手动刷新 / 事件触发）都会 +1；用户恰恰会在设备失联时连点刷新，三次刷新（即使只过了 9 秒）就把设备移除，与注释承诺的 15 秒不符，USB 重枚举未完成时更会「移除又出现」并丢勾选。修复：宽限改为 monotonic 时间（`DEVICE_GONE_GRACE_S = 15.0`），`prev_absent` 存首次缺失时刻、`now` 可注入；刷新次数不再影响宽限。补 1 个确定性用例（同一秒连刷 5 次不移除，满 15 秒才移除），并同步两个循环计数用例。全量 pytest 2098 passed / 1 skipped，pyflakes/ruff 全绿。 | 本轮提交见 git log 最新一条 |
| 2026-12-17 | 56（CI 遗留异常修复）| 复核远程 CI 最近 30 次 run：当前 HEAD `614bc56` 的 build run `49991462142` 全绿，但 release run `49980735759` 曾失败，根因是 `test_auto_report_once_per_run` 的竞态——`_monkey_worker` 在收尾前置 `done=True`、报告在 `finally` 最后写，用例只等 `done` 就断言 `report_file`，偶发读到空串（同提交 build run `49976106116` 通过，本地用 CI 同款环境稳定复现）。按同文件其它报告用例约定补上「等报告落盘再断言」，本地连跑 6 次全过。另两次历史失败（前端 save_dir_pick `49970265691`、`49731624001`）对应提交已被后续 revert/修复覆盖，当前 HEAD 不复现，无需改动。本轮仅改测试，不动产品代码。 | 本轮提交 |

| 2026-12-17 | 73（UI：元素审查联动 + 设备栏全局层级，用户实测）| 用户两点反馈：①「元素审查右侧图片上点击，左侧元素树应同步联动」；②「已连接设备列表是全局的，但排版看起来像在『设备指令』tab 之下、属于内部项，需以资深 UI 视角优化」。①根因：`selectUiNode(order, true)`（点图命中）虽高亮树行，但深层节点默认折叠（`depth>=3`）、搜索态 `is-hidden` 时命中行根本不在 DOM，且从未把行滚动到可视区——「点图定位」看不到联动。修复：新增 `revealUiNodeInTree()`，点图命中后展开命中节点全部祖先、必要时清掉把它隐藏的搜索过滤、diff 重渲染，并把树行 `scrollIntoView` + 高亮（与「树点选时把框滚到可视」对称）。②审视结论：设备栏 DOM 里本就跨 tab 常驻，但与内容面板同用圆角卡片材质、又紧贴「设备指令」tab 下方，按格式塔邻近性被误读为该页内部项。修复把它提升为「框架层」：头部加「全局」作用域徽标（含跨页 title）、副标题改 GLOBAL / DEVICES、左缘磷光青导能轨 + 渐变表面与内容面板分层，折叠窄轨隐藏徽标保留导能轨；DOM 结构与折叠/铭牌/拖动约定均不变。新增 `ui_inspector.test.cjs` 2 场景（折叠祖先展开+行高亮、搜索过滤下点图清过滤现身）+ 新 `device_sidebar_global.test.cjs`（14 断言）。真实 Chromium 截图确认头部不挤压、导能轨与徽标到位。前端 129 文件全绿，Python 全绿，pyflakes/ruff 全绿。 | 本轮提交 |
| 2026-12-17 | 75（用户想法：设备栏抽离为整体左右布局 + 卡片指标小卡）| 用户提出两点想法并要求评估后实现：①把左侧设备栏大块抽离到最外层，程序形成整体左右布局，直观体现全局性；②列表区改小卡，增加内存 / CPU / 温度，刷新率与在线状态一致，尽量低开销不影响车机。①布局：把 `.device-sidebar` + `.splitter` 提到最外层 `.main-row`（贯穿窗口全高），右侧新增 `.app-main` 包住 `header.topbar + main.content`；保留 `.main-row` 类名使折叠 / 铭牌 / 拖动逻辑零改动，同步更新 `layout_resizable` / `device_sidebar_global` 两条结构断言。②指标：新增 `backend/devmetrics.py`（一次 `adb shell` 取全 `/proc/stat` 首行 + `/proc/meminfo` 前 8 行 + `dumpsys battery` 温度一行；命令内无 sleep，CPU 用跨刷新周期差分；复用 `perf_service` 解析纯函数）+ `DeviceMetricsMixin`（跟随 5s 在线刷新节奏、命名 worker 去重防叠加、跳过 perf 监控中的设备、单台 3s 超时、失败静默保留旧值、掉线清基线）→ 推 `device_metrics` 事件；前端设备卡改 grid 两行小卡，底部通栏三枚指标格（CPU / 内存 / 温度），事件只改三格文本不重建卡片，离线 / 无数据回落占位符并弱化；perf 监控中的设备由 `perfIngestOne` 把最新采样点回填卡片。新增 `tests/test_backend_devmetrics.py`（10 用例）+ `tests/frontend/device_card_metrics.test.cjs`（19 断言）。真实 Chromium 截图确认全高左栏 + 指标完整不截断；前端全量 130 文件、Python 全量、pyflakes/ruff 全绿。 | 本轮提交 |

### 待修复审查发现（滚动记录）

| ID | 级别 | 状态 | 位置 | 问题摘要 |
|----|------|------|------|----------|
| AUD-043-01 | 中 | ✅ 已修复（45轮） | `backend/controllers/apk.py`、`backend/controllers/base.py` | 安装改为可登记 Popen；shutdown 统一 kill+wait，超时也 kill，不再残留孤儿 `adb install` |
| AUD-043-02 | 中 | ✅ 已修复（44轮） | `core/monkey_log.py`、`backend/controllers/monkey.py` | 单段 400 行上限 + 截断标记；回读仅尾部 4 MiB，避免全量入内存 |
| AUD-043-03 | 中 | ⏸ 设计保留 | `core/commands.py`、`backend/controllers/commands.py` | `merge_builtins` 明确允许用户同 id 覆盖内置；导入属用户主动操作，不改语义，待产品决策是否防误导入 |
| AUD-043-04 | 中 | ✅ 已修复（45轮） | `backend/controllers/commands.py`、`core/shell.py` | sentinel 携带 `$?`/`$LASTEXITCODE`；失败命令逐条播报，结束时显示“✗ 完成” |
| AUD-043-05 | 低 | ✅ 已修复（44轮） | `backend/controllers/appmgr.py`、`backend/controllers/base.py` | 同一 `(serial,pkg)` 动作在途锁，重复请求拒绝；异常路径 finally 释放 |
| AUD-046-01 | 低 | ✅ 已修复（46轮） | `core/path_complete.py` | 只输入左引号时目录被当相对路径，`cd "D:\Program Files\Gi<Tab>` 无候选；改为左右引号分别剥离 |
| AUD-047-01 | 中 | ✅ 已修复（47轮） | `core/rootguard.py` | `id -u` 非数字输出被当「确认未 root」，`adb unroot` 被误跳过；改为退到 whoami，仍失败返回 None |
| AUD-047-02 | 低 | ✅ 已修复（47轮） | `backend/file_service.py` | 重复下载同名远端文件时先返回上次净化名旧文件；改为优先取本次原名落地的新文件并改名 |
| AUD-048-01 | 中 | ✅ 已修复（48轮） | `backend/device_service.py` | `adb devices -l` 客户端失败（rc!=0、stdout 空）被当成设备全拔了，宽限后移除在线设备；改为按刷新失败保留快照 |
| AUD-048-02 | 中 | ✅ 已修复（48轮） | `backend/device_service.py` | 自愈 `adb start-server` 可能在 server 仍监听时先 kill 再拉起，掐断在途连接与无线设备；改为 TCP 探测确认不在才拉起 |
| AUD-049-01 | 中 | ✅ 已修复（49轮） | `backend/device_service.py` | 「第一次成功为空 + 第二次超时」被当成确认掉线；改为仅最后一次尝试成功返回空才接受，否则整轮失败保留快照 |
| AUD-049-02 | 低 | ✅ 已修复（49轮） | `backend/device_service.py`、`autorefresh.py` | 互斥/定时用墙钟，改时导致并发刷新或卡死信号失效；自动轮询超时后连轴刷新。改为 monotonic + 以本轮结束时刻排下一轮 |
| AUD-050-01 | 中 | ✅ 已修复（50轮） | `backend/device_service.py` | 客户端与 server 版本不一致会反复 kill server，stderr 被丢弃使掉线根因不可见；识别后一次性告警并给出处置方向 |
| AUD-050-02 | 中 | ✅ 已修复（50轮） | `backend/controllers/settings.py` | 切换 adb 先 kill-server 再校验目标，目标失效时设备白白掉线且新 server 起不来；改为先校验、不可用直接拒绝，回退只选可用候选 |
| AUD-051-01 | 低 | ✅ 已修复（51轮） | `backend/scrcpy_service.py` | `_spawn` 先摘 `_spawning`、再登记 `_procs`，两步之间 `close_all` 进来时两处都收不到该句柄，关窗后留下占着 adb 输入的孤儿 scrcpy 窗口；登记前复查关闭标记并就地 terminate |
| AUD-053-01 | 低 | ✅ 已修复（53轮） | `core/devices.py`、`core/constants.py` | 「短暂失联」宽限按连续缺失**刷新次数**（3 次）计，手动/事件触发的额外刷新同样消耗宽限；设备掉线时用户连点刷新，9~10 秒就被移除（承诺 15 秒），USB 重枚举未完成时表现为「移除又出现」且丢勾选。改为 monotonic 时间宽限 15 秒，刷新次数不再影响 |
| AUD-055-01 | 中 | ✅ 已修复（55轮） | `backend/device_service.py`、`backend/controllers/commands.py`、`core/constants.py` | 「重启ADB」（taskkill + kill-server + start-server）期间，5s 自动轮询的 adb 客户端会在 server 不在时自动拉起一个 server，与命令的 kill-server 交叉；几秒内 server 被反复杀/拉，USB transport 被撕掉后设备只短暂在线就消失（现场同时伴随前端列目录 `error: closed`）。新增 6s 维护窗口 `pause_adb()`：命令里的服务端操作前开启，窗口内 refresh 跳过、在途刷新的重试与自愈中止，不再抢 server |
| CI-003 | 低（CI flaky） | ✅ 已修复（56轮） | `tests/test_backend_monkey.py` | `test_auto_report_once_per_run` 只等 `done` 就断言 `report_file`，而 `_monkey_worker` 在收尾前置 `done=True`、报告在 `finally` 最后写，构成竞态：同一提交 build run `49976106116` 通过、release run `49980735759` 偶发红（本地用 CI 同款环境稳定复现）。按同文件其它报告用例约定补上「等报告落盘再断言」，本地连跑 6 次全过；本轮仅改测试，不动产品代码 |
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

---

> **维护提示**：每完成一轮审查或修复，请同步更新「进度总览」「模块审查矩阵」「已修复缺陷台账」「待办清单」「更新日志」五个部分，并随代码一并提交推送到 `main`。
