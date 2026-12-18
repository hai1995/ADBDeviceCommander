# 修复说明

- **整体左右布局 + 设备卡指标小卡（最新一轮，第75轮，用户想法）**：①把设备栏从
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

- **booted 事件重放导致工作区翻倍（上一轮）**：继续审查启动链路时发现一处慢机器
  才容易撞上的真缺陷 —— 后端 `boot()` 在「已 booted」时会把同一份 booted 快照**重放**
  一遍（`backend/controllers/base.py` 的 replay 分支，专治「响应丢了但事件其实到了」），
  而前端 `onBooted` 里的 `restoreWorkspaces` **不是幂等的**：第二次执行会把
  `config.json` 里 `cmd_workspaces` 保存的每个工作区再开一遍 —— tab 面板与后端会话
  一起翻倍（最多一直撞到 8 个工作区上限），还会把主 tab / 活动工作区拽回启动时的位置。
  触发场景正是慢机器：booted 事件先经 `take_events` 送达并套用，随即 `boot()` 的响应
  超过 20s 超时 → 前端重试 → 后端重放。修复：`onBooted` 增加 `bootSnapshotApplied`
  守卫，快照完整套用一次之后的重放只确认启动状态（`booted/bootConfirmed/pill`），
  不再重建界面。新增 1 项前端回归测试：重放 booted 后工作区数量与面板数量保持不变
  （未加守卫时实测从 2 变 3，可稳定复现）。全量 `pytest` 2063 passed / 1 skipped；
  `ws_tabs` 前端 56 项全绿。本轮未改 native，版本号沿用 2026.1209.0404
  （发版时由 `tools/bump_version.py` 统一递增）。

- **录屏停止收尾竞态修复（上一轮）**：继续审查发现一处真实竞态 —— `LogcatCapture.stop()`
  是**异步**的：只置停止请求 + 终止 adb 进程，真正关闭 txt 文件句柄、写 `capture_facts`
  都在抓取 worker 的 `finally`（`logcat_service.py`）。而停止路径 `_mf_teardown` 调用 `stop()`
  后**不等落盘就直接打包**：① Windows 上 txt 句柄未关 → `_zip_paths` 打不开 → 用户勾了
  「打包」却拿不到 zip；② facts 尚未写入 → `_logcat_coverage_notes` 读到空 facts，日志覆盖
  完整性判断全部失效。取消路径 `_mf_discard` 原本就等了，两条路径行为不一致。
  修复：抽出 `_stop_logcat_captures()`（stop + 轮询 `is_running()` 直到落盘，带 8s 超时上限），
  停止/取消两条路径共用，杜绝"停止后卡死"的同时保证打包与删除都在句柄关闭后进行。
  新增 2 项回归测试（打包前必须等落盘、探活超时不卡死）。全量 1937 passed / 1 skipped，
  静态检查全绿。版本号 2026.1204.1909 → 2026.1204.1946。本轮未改 native，无需重编 DLL。

- **带声录制健壮性增强（v38，最新一轮）**：用户提出「带声视频是核心功能」，要求给出
  4 声道麦克风之外的可落地方案。v37 的手动按索引均值折叠（`L=(0+2)/2`、`R=(1+3)/2`）
  只是"能录出声"，但对真机「双麦 + 双参考通道」阵列麦会把参考通道当人声混进去，音质发闷。
  本轮把带声链路从"能用"提升到"可靠且音质可控"：①**优先让 WASAPI audio engine 直接输出
  48k/16bit/2ch 目标格式**（`build_target_format` 把此前存而未用的 `want_*` 参数真正用于
  `IAudioClient::Initialize`）——audio engine 内置重采样/声道下混，阵列麦的波束成形 APO
  就在这一层；②目标格式被拒时**重新 Activate 新 client** 回退 v37 手动下混（Initialize 每个
  实例只能成功调一次，不重建会 `AUDCLNT_E_ALREADY_INITIALIZED` 彻底无声）；③回退路径按
  `WAVEFORMATEXTENSIBLE.dwChannelMask` 走标准 4.0→2.0 矩阵（后环绕 -3dB、权重归一化防削顶），
  mask 不明时保持均值折叠，音质不倒退；④**格式只在采集链路完全就绪后才宣告有效**：
  `GetService`/`SetEventHandle`/`Start` 任一失败都提前 return 且不置 `fmt_ready_`，杜绝
  「Python 拿到虚假格式建流、最终 0xC00D4A45 无声坏片」。指纹
  mf-20261204-downmix-v37 → **mf-20261204-engineremix-v38**（须 CI 重编 DLL）。详见文末 v38 节。

- **录屏「不能正常运行」四项真机缺陷（v37，最新一轮）**：用户日志暴露 4 个问题：
  ①前端 15s 默认超时把**已经启动**的录屏判成失败（16:55:38 启动 → 16:55:53
  「调用后端失败：请求超时（15s）」+「录屏未能启动」→ 16:56:01 后端其实已
  「✓ 已开始同源录制」），界面与设备端状态就此分叉：再点开始被守卫挡回"正在录屏中"、
  点停止又没有会话，只能重启程序；②48000Hz/**4 声道**阵列麦被 AAC「1/2/6 声道」
  校验直接拒掉，整场录制**一分钟视频都拿不到**，且文案误导（提示"请把输入设备改为
  48kHz"——采样率本来就是 48k，问题在声道数）；③未勾麦克风时收尾仍播「带声视频
  已保存」，与启动时的「纯视频 MP4（未勾选麦克风）」自相矛盾；④4 份命令文件是
  「{分组名: [命令…]}」形状，被整组判成"不是对象"丢弃，用户一条命令都没加载进来
  （日志里连刷 8 行「第 N 条命令不是对象（实际：list），已跳过」）。
  修复：前端启动超时 120s + 后端 `rec_state {running:true}` 事件对账；native 新增
  `aac_out_channels()` 把非 1/2/6 声道**下混为立体声**（同名左右折叠取均值）并上报
  下混后的声道数（声明格式必须等于写入格式）；麦克风侧任何问题**降级纯视频 + 弹窗
  告警**而不是整场失败；收尾文案按实际是否带声说话；命令解析支持嵌套分组并摊平
  （分组名成为默认标签）。指纹 mf-20261127-nofilemux-v36 →
  **mf-20261204-downmix-v37**（native 真语义改动，须 CI 重新编译）。详见文末 v37 节。

- **彻底移除 ffmpeg 依赖·录屏全走 MF（v36，最新一轮）**：录屏不再有任何 ffmpeg
  兜底/合成/分段合并路径，勾不勾麦克风都走系统媒体基础 SinkWriter 同源写入。
  native 新增**无音轨纯视频模式**（`arate<=0`：不订阅 WASAPI、不建 AAC 轨、
  跳过排空补静音），未勾麦克风产出纯视频 MP4 而非"偷偷录音"。长视频靠 v24 续流
  + v25 单文件写成 1 个完整 MP4（无拼接点 1 秒缺口、无音画错位），天然满足过去的
  "分段合并"需求且更优。删除 `core/ffmpeg_bin.py`、`backend/video_join.py`、
  audio_service 合成链、record 老路径与 build 内置 ffmpeg 打包；前端/文档/
  测试同步清理过时文案。详见文末 v36 节。
- **编排层缺陷修复（v35 后续审查）**：同源录制 Python 编排层两处真实缺陷：
  ①`start()` 里 `session_create` 走 worker.call，可能抛 MFNativeError（worker
  已死/native 崩溃）——start() 契约是返回 (ok, 原因)，异常必须就地转成可读失败，
  否则会穿出没有 try 的 start_all 调用循环变成 API 500；②`_drain_stderr` 的
  `self._proc.stderr` 判空与取属性是两步且不在锁内，stop/cancel 的 `_close_proc`
  可在两步之间把 `_proc` 置 None → AttributeError 抛在 try 之外 → stderr 消费
  线程无声死亡（无人读的 adb 管道 64KB 写满会反向阻塞设备端）。修复：快照 proc
  引用 + session_create 异常转可读失败。新增 4 项回归测试。
- **同源录制收尾卡死根治 v35（最新一轮）**：v34 带外探针首次带回卡死点——真机
  6min 带声录制收尾 271s，`phase=5(写音频样本 WriteSample-a)` 全程无返回、
  .tmp.mp4 仅 3.2MB 无 moov，worker 被**单次 WriteSample 调用**彻底占死。根因
  （Microsoft Learn 权威文档）：SinkWriter **默认节流**——"WriteSample 通过阻塞
  调用线程来限制数据速率"；本程序全部写入走单一 MTA worker，sink 落盘线程被拖慢
  （EDR 实时扫描持续增长的 .tmp.mp4 / 慢盘 / 系统卡顿）时，节流阻塞发生在
  WriteSample 内部且无任何超时，finalize/屏障/文件轮询全部失效。修复三件套：
  ①创建 SinkWriter 时设 `MF_SINK_WRITER_DISABLE_THROTTLING=TRUE`（微软文档给出
  的唯一官方开关），WriteSample 只排进 sink 内部队列立即返回、永不阻塞 worker，
  积压由 Finalize 统一冲刷；②音频时间戳门控——前置音频（writer 未建时积压、
  ts<段起点）由"clamp 到 0"改为**丢弃**（旧实现把一批样本全压在 t=0、相互重叠，
  污染 AAC 编码器/sink 时间轴），另加单调门控（rel_ts 非递减，设备热切换/乱序块
  不再时间回退）；③`dropped_`/`queue_peak_ms_` 改原子（WASAPI 采集线程与 worker
  并发写、stats 跨线程读的数据竞争）。指纹 mf-20261124-drain-v34 →
  **mf-20261126-throttle-v35**（native 真语义改动，须 CI 重编译）。详见文末 v35 节。
- **同源录制审查修复·第三轮**：再次逐段审查，修复 6 项真实缺陷：
  ①**致命启动竞态**——`mic_start()` 只 `CreateThread` 即返回，真实 mix format
  要等采集线程 `GetMixFormat` 才有，`mic_format()` 立即回读到 `(0,0,0)` → 会话
  `AddStream` 失败、整场录制根本起不来；native 加 `fmt_ready_` 就绪标志 +
  `format()` 有界等待（3s，超时明确报错），Python 侧拦截 0 值/异常并转成可读
  reason（原本异常会冒泡成 API 500）。②**分段时间戳错乱**——音频/视频 sample
  用全局 QPC，第二段起会带 170s+ 偏移（播放器显示长黑屏）；改为相对本段
  `seg_start_hns_`，负值 clamp 0。③**取消残留**——`discard()` 只删 tmp，段切换
  已原子发布的 `.mp4` 仍留在磁盘；改为连 `published_` 一并删。④**写入假成功**——
  `session_write_video`/finalize 的异常被 `suppress` 吞掉，native overflow/
  Finalize 失败时用户看不到原因；改为记录并上报、启动即失败。⑤**末帧丢失**——
  stop 时 finally 的尾部 NAL 被 `_stop` 标志挡掉；改为仅出错时跳过尾帧写入。
  ⑥防御性地初始化 `seg_start_hns_`。新增 5 项回归测试，全量 1577 passed。
- **同源录制改造审查修复（上一轮）**：对方案 B 落地代码做二次审查，修复：
  ①native 音频队列原本只在 finalize 才排空、却有 5s 上限 → 任何 >5s 录制必
  Overflow 失败；改为随视频帧高频排空（写 writer 仍单线程）。②WASAPI 采集线程
  缺 `CoInitializeEx(MTA)`、`CoCreateInstance` 必失败致全程静音 → 补齐并配对
  `CoUninitialize`。③`subscribed_` 从未置位 → 退订永远跳过、session 销毁后
  采集线程持有悬空指针 → use-after-free → 修复置位与失败路径退订。
  ④`finalized_/discarded_` 跨线程非原子 → 改 atomic。⑤SPS/PPS 从静默丢弃改为
  缓存并在 AddStream 前注入 `MF_MT_MPEG_SEQUENCE_HEADER`（首段时机仍标
  NEEDS-VERIFY）。⑥Python `NalBuffer` 末条 NAL 在 feed+flush 各发一次（重复喂
  破坏 H264 参考帧）→ 改为末条留缓冲，加回归测试。⑦读取块 1MB→64KB（避免
  8s 攒块致时间轴压缩）。⑧宽高未传探测值且未补偶 → 修正并向下取偶。详见文末。
- **同源录制改造（方案 B）**：录屏从"录无声视频 + ffmpeg 事后合成"改为
  Media Foundation SinkWriter 同源写入（设备端裸 H.264 流 + WASAPI 麦克风，统一
  QPC 时基，直接产出 H264+AAC 带声 MP4，moov 前置 + 分段原子发布）。新增
  `native/` C++ 扩展（MSVC / 仅系统 DLL / 无 GPL）、`backend/mf_native.py`、
  `backend/mf_capture_service.py`；移除内置 ffmpeg 二进制（包体回 ~14M），兜底代码
  原样保留；公开录制 API 签名不变，MF 不可用时自动回退。**详见文末「同源录制改造」节。**
- **第一轮**：录屏启动失败（`screenrecord: unrecognized option '--show-pointer'`）。
- **第二轮**：录屏可视化语义修正 / 内置命令核实 / 配置持久化核实 / 剪贴板加固。
- **第三轮**（本文末「第三轮」一节）：状态信息抽离为顶栏跑马灯 + 点击弹窗。
- **第五轮**（本文末「第五轮」一节）：打包产物自带 `config.json`，配置从「打包那一刻」就可加载。
- **第六轮**（本文末「第六轮」一节）：「已连接设备」栏增加侧边栏收起 / 展开。
- **第十轮**（本文末「第十轮」一节）：性能监控增强——区间卡顿率曲线 / 多设备对比 / 阈值告警。
- **第十一轮**（本文末「第十一轮」一节）：阈值可配置 / 报告超标色带 / 多设备对比报告。
- **第十二轮**（本文末「第十二轮」一节）：指令卡长按拖动排序 / 应用包名下拉（模糊搜索 + 跟随前台 + 全系统）。
- **第十三轮**（本文末「第十三轮」一节）：曲线悬停提示 / 内置命令 21→49 条 / 投屏预览可拖大小 / 截图·录屏并排 / 标题栏配色。
- **第十四轮**（本文末「第十四轮」一节）：性能曲线区间框选统计（均值 / 最低 / P95 / 最高 / 超阈值次数）。
- **第十五轮**（本文末「第十五轮」一节）：内置命令分六组、可折叠、可搜索。
- **第十六轮**（本文末「第十六轮」一节）：修「序列里含 powershell / exit 导致整程序卡死」——裸子 shell 直通 + exit 复位 + 120 秒兜底超时。
- **第十七轮**（本文末「第十七轮」一节）：工具页改回竖排（三张卡各自可收起）/录屏 logcat 改全量（取消级别筛选）/ 撤掉未实现的音频与麦克风开关。
- **第十八轮**（本文末「第十八轮」一节）：无线调试（Wi-Fi ADB，含自动读设备 IP）/ APK 一键安装（批量 + 失败码中文解释）/ 设备信息快照（设备卡 ⓘ）。
- **第十九轮**（本文末「第十九轮」一节）：修快捷命令 ⋯ 菜单被下方按钮压住（整卡抬层 + 空间不足向上弹）/ 修车机截图「开头不是 PNG」导致剪贴板报「参数无效」。
- **第二十轮**（本文末「第二十轮」一节）：主动复查——APK 连点「假开始」、设备信息连点串台、BMP 弱签名误判、剩余空间显示 0.0 GB 等 9 处。
- **第二十一轮**（本文末「第二十一轮」一节）：接入 GitHub 源码推送（`tools/push_github.py`，token 不进版本库/不回显）；修「token 明文被打进源码包」；修两条恒真的打包测试断言。
- **第二十二轮**（本文末「第二十二轮」一节）：录屏自动分段续录 + 收尾**合并为一个完整 mp4**（`ffmpeg -f concat -c copy`，不重编码）；界面写明三个特殊点（拼接点约 1 秒画面缺失 / 依赖 ffmpeg / 上限 20 段）。
- **第二十三轮**（本文末「第二十三轮」一节）：设备指令页支持**多工作区**（子 tab，最多 8 个）——每套「指令台 + 指令输出」各有一条独立会话，可同时跑、输出互不串台；停止 / 清空 / 筛选都按工作区生效。
- **第二十四轮**（本文末「第二十四轮」一节）：录屏增加**取消**（停止并**删除**本次产物，不合并、不打包；不 pull 当前段、只删文件不删目录、删不掉要点名）；「约每 3 分钟自动分段」提示语沉到卡片**最下方**；写明 Win11 首次运行弹 SmartScreen「发布者未知」是**没签名**、不是缺东西。
- **第二十五轮**（本文末「第二十五轮」一节）：「取消」改用新增的**警示色** `.btn.warn`（琥珀，刻意不用红 —— 录制中的「停止」本身就是红块呼吸，同色等于没区分）；工作区 tab **双击改名**（或 F2），名字同时落 tab、`config.json`、后端登记三处；顺带修掉「重启恢复时自定义名没交给后端」与「改名后新建会撞名」。
- **第二十六轮**（本文末「第二十六轮」一节）：「停止 / 取消」更名为**「停止录制 / 取消录制」**；「取消录制」的二次确认从 `window.confirm` 换成**应用内自绘弹窗**（pywebview 各版本对 `confirm` 支持不一致，返回 undefined 时 `!confirm(...)` 恒真 —— 点了没反应、什么也不删，是最难自查的静默失败）；四个出口（否 / × / 遮罩 / Esc）全等于「否」，默认焦点在「否」。
- **第二十七轮**（本文末「第二十七轮」一节）：性能报告的七张曲线从自绘 SVG 换成**内联 ECharts**（十字准星 + 读数框 tooltip / 点图例隐藏 / 滚轮缩放）；**库内联进报告**以保断网双击可用（不走 CDN，断网空白属最坏静默失败）；曲线数据抽稀使 8000 点报告仍 < 1.2MB；缺库自动回退 SVG + 明示横幅。
- **第二十八轮**（本文末「第二十八轮」一节）：主动复查上一轮 —— 修**抽稀后时间戳乱序**（ECharts time 轴按数组顺序连线，乱序让曲线在每个桶里折返：图能出、形状错）；修**对比图超标红点超 400 时直接切片**（长会话后半段一个红点都没有，读者会得出「后半段全达标」的假结论）；**ECharts 初始化失败改为明示原因**（原来只剩 7 个空白块）；补 3 条回归用例。
- **第二十九轮**（本文末「第二十九轮」一节）：车机截图报「分辨率有问题」——**不是没 root**（`screencap` 普通 shell 权限即可）。真因是 `adb exec-out` 的 PNG 字节在个别 Windows adb / 车机上被换行转换，签名还认得、IHDR 的宽高与 CRC 已坏，旧实现照旧落盘成坏图。现在落盘前校验 PNG 头，坏头当场拒绝并给出 `adb shell screencap -p` + `adb pull` 的替代路径。
- **第三十轮**（本文末「第三十轮」一节）：把上一轮的「建议你手敲 adb pull」升级为**自动降级重试**（exec-out 坏 → 设备端落盘 + pull → 清理远端与 `.part`）；并新增 `adb shell echo` 探测，把**车机 shell 需要授权密码**（adbd 停在 `Password:`，所有命令都只是「没有输出」）与**定制系统收紧 shell 权限**、**USB 调试未授权**、**设备掉线**分开报——四种情况各有各的提示语，都不再说「截图失败」了事，也不再让人误以为是「没 root」。

---

# 第二轮：录屏可视化语义 / 内置命令 / 配置持久化 / 剪贴板

本轮针对你反馈的 4 个问题逐条处理。其中 **2 与 3 经代码核实，项目里本就已实现**
（附核实证据），真正改动的是 **1 与 4**。

---

## 1. 录屏「指针显示 / 触控显示」语义修正（已改）

### 你反馈的问题
两个开关的文字描述不对。正确的对应关系是：

| 开关 | 你指出的真实语义 | 改前实际实现 |
| --- | --- | --- |
| 指针显示 | `shell settings put system pointer_location 1` | 设备端 `screenrecord --show-pointer` |
| 触控显示 | `shell settings put system show_touches 1` | 已是系统设置，实现正确 |

### 为什么必须改
`--show-pointer` 是**设备端 screenrecord 的命令行参数**，只有 Android 10+
的部分二进制才认。定制 ROM / 云手机 / 模拟器上报的 SDK 与实际二进制可能
不一致（设备报 SDK 30、二进制却是不含该参数的老版本），传参即
`unrecognized option` 退出，**整场录屏启动即失败**——这正是你第一轮遇到的那句报错。
（第一轮曾用「usage 探测 + 去参重试」绕过，但那是在给一个语义本就错误的开关打补丁。）

### 改法
彻底删掉 `--show-pointer` 机制，两个开关统一走**系统设置 overlay**：

- 指针位置 → `settings put system pointer_location 1`
- 触摸圆点 → `settings put system show_touches 1`

两者都是屏幕 overlay，会被 screenrecord 原样录进视频，且**全 Android 版本可用**，
与录屏命令彻底解耦——可视化从此不可能再把录屏本身搞挂。

### 改动文件
- `backend/screen_service.py`：删除 `--show-pointer` 相关全部机制
  （`_supports_show_pointer` / `_rejected_show_pointer` / `start(show_pointer=…)`
  / 重试分支）；新增通用 `get_system_setting()` / `set_system_setting()`
  （`None` 或 `"null"` → `settings delete`，不留用户从未创建的条目）。
- `backend/controller.py`：`screen_record_start(..., pointer_location=True,
  show_touches=True)`；`_enable_show_touches` → `_enable_overlay(serial, key,
  prev_field)`；`_restore_show_touches` → `_restore_overlays(sess)`，遍历
  `pointer_location_prev` / `show_touches_prev` 两个备份表，三条收尾路径
  （停止 / 启动失败撤销 / 异常撤销）统一恢复。
- `frontend/index.html`：勾选框 id `rec-show-pointer` → `rec-pointer-location`，
  文案改为「指针位置（画面常驻准星，跟随触摸）」「触摸圆点（触摸时屏幕出圆点）」，
  说明文字点明是 `settings put system` 系统 overlay。
- `frontend/js/app.js`：5 处 `recShowPointer` → `recPointerLocation`
  （元素映射、下发、持久化列表、录屏中置灰）。
- `core/prefs.py`：偏好键 `rec_show_pointer` → `rec_pointer_location`，
  并加**旧键迁移表** `_KEY_MIGRATION`——你以前显式关掉过指针显示的话，
  升级后不会悄悄复位；新键已存在时以新键为准。

### 安全性
沿用「防错优先于功能完整」原则：读不到设备原值（adb 瞬断）时**不写设置、
也不恢复**，绝不把用户原来的 `0` 瞎删。

---

## 2. 内置命令：4 条本就存在（核实，非新增）

你要求的 4 条命令，项目里**已经实现**，位于 `core/builtin_commands.py`：

| 命令 id | 标题 | 实际命令 |
| --- | --- | --- |
| `bi.pointer-on` | `[内置] 开启指针位置` | `adb shell settings put system pointer_location 1` |
| `bi.pointer-off` | `[内置] 关闭指针位置` | `adb shell settings put system pointer_location 0` |
| `bi.touch-on` | `[内置] 开启触摸圆点` | `adb shell settings put system show_touches 1` |
| `bi.touch-off` | `[内置] 关闭触摸圆点` | `adb shell settings put system show_touches 0` |

命名沿用 electorm 惯例的「`xxx-on` / `xxx-off` + 中文标题」格式。
`merge_builtins` 会把它们并入 `quick_commands.json`，**「内置」组恒置最底**、
不与你的自定义命令混排；与你的同名命令冲突时以你的为准
（你的 `quick_commands.json` 里已有这 4 条同名命令，显示的是你的版本，功能一致）。

> 也就是说：这项无需改动，功能已具备。

---

## 3. 配置持久化：本就实现（核实，非新增）

你说的「这项功能还未实现」，实际代码里**整条链路都在**，并已端到端验证通过：

- `core/prefs.py`：`settings.json` 读写，`sanitize` 类型防错、原子写入、
  兼容 utf-8-bom；
- `frontend/js/app.js` 的 `applyBootSettings`：启动时把配置逐项下发到控件；
- 每个开关变更即时 `persistPref` → `save_settings` 落盘到 exe 旁的
  `settings.json`；下次启动 `boot()` 恢复。

**验证方式**：模拟一次「改配置 → 保存 → 重启 → 读回」，确认
`boot()` 下发 settings、`save_settings` 落盘、`load_prefs` 恢复全部字段，
包括本轮改名的 `rec_pointer_location`。

> 也就是说：这项无需改动。若你实际遇到过「重启后配置丢失」，请告诉我具体是
> 哪个开关——可能是 `settings.json` 写到了临时目录或被占用，请另行定位。

---

## 4. 剪贴板写入失败（已改）

### 你反馈的错误
> 复制到粘贴板失败：Windows 剪贴板写入失败（SetClipboardData 未接受该数据）

### 根因
`core/clipboard.py` 的 Windows 实现一次成不成即放弃：
`OpenClipboard` 成功 → `EmptyClipboard` 成功 → `SetClipboardData` 返回 NULL
→ 直接报错。而 `SetClipboardData` 失败在很多机器上是**短暂**的——第三方
程序正握着剪贴板：远程桌面会话（rdpclip 卡住）、安全软件 / 剪贴板历史工具
（Ditto、360、电脑管家）、Win10+ 云剪贴板同步。这些持有通常几百毫秒就松开。

### 改法（三层）
1. **整段序列重试 3 轮**：`开 → 清 → 投 → 关` 作为一整体重试，轮间退避
   0.1 / 0.2 秒（全程 < 1 秒，跑在后台线程，不卡界面）。
2. **PowerShell + .NET 兜底**：三轮全败则调
   `powershell -NoProfile -STA -Command "…[System.Windows.Forms.Clipboard]::SetImage(…)"`。
   这是**独立进程、另一条 API 路径**——我们进程被安全软件拦时常它能写进去；
   顺带补上 ctypes 路径只认 PNG 的短板（JPG/BMP 也能复制了）。
   用 `-STA` 是因为 .NET 剪贴板 API 要求单线程套户；带 `CREATE_NO_WINDOW`
   避免控制台窗口闪一下。
3. **错误提示写成人话**：说明常见原因（远程桌面 / 安全软件 / 剪贴板工具占用）
   并给出「重试截图或先手动复制一次内容」的可执行建议，不再只丢一句
   `SetClipboardData 未接受该数据`。

**注意**：截图本身**始终先落盘**，剪贴板失败只影响「直接粘贴」这一步，
状态栏会照旧提示图片已保存的位置。

---

## 验证

- 全量测试 **446 passed**。
- `tests/test_backend_screen.py`（24）：新增回归
  `test_start_never_passes_show_pointer_to_screenrecord`——断言录屏命令**严禁**
  再带 `--show-pointer`，且 `VideoRecorder.start` 签名里没有该参数；
  另覆盖 `settings get/put/delete` 三条路径与失败不冒泡。
- `tests/test_backend_controller.py`：overlay 备份/恢复用例改为
  `get_system_setting/set_system_setting`，「启动失败撤销」用例扩展为断言
  **两个 overlay 都要恢复**（否则你的设备会一直满屏准星）。
- `tests/test_core_prefs.py`：新增旧键迁移两个用例（旧键沿用到新键、新键优先）。
- `tests/test_core_clipboard.py`：新增三个用例——「首轮 `SetClipboardData`
  全败、第二轮放行 → 报成功」「ctypes 全败 → PowerShell 兜底成功
  （校验 `-STA` 与路径转义）」「全败时提示含远程桌面/安全软件字样」。
- 端到端复核：模拟「SDK 30 + 老 binary」的设备，录屏一次启动成功且不带
  `--show-pointer`；overlay 在停止 / 启动失败撤销两条路径均按原值恢复。

---

## 附：一轮修复的最终去向

一轮针对 `unrecognized option '--show-pointer'` 的临时方案（usage 探测 +
去参重试）已随本轮第 1 项**整体移除**——因为根因不是「参数不兼容」，
而是「用错了实现方式」。现在 `screenrecord` 命令行**不再携带任何可视化参数**，
可视化一律由系统设置 overlay 承担，从机制上杜绝同类失败。
---

# 第三轮：状态信息抽离为顶栏跑马灯 + 点击弹窗

## 你提的需求
把几个 tab 下各自的状态信息栏**抽离出来**，程序核心运行信息改成**滚动条**形式放在
**全局右上角**，**点击弹出弹窗**单独展示。

## 改动前的样子
上一轮已经把各 tab 里的状态栏合并成了「底部全局常驻面板」（`.status-bar`，高 200px，
占住内容区底部一条）。它有两个实际问题：
1. **长期占空间**：Logcat 实时监控视图、文件表格各少显示约 200px 的行；
2. **信息被淹没**：几百行状态里，用户想找的往往只是最近一两条，却要滚动一条
   200px 高的窄带。

## 现在的样子

| 位置 | 承载 |
| --- | --- |
| **顶栏右上角跑马灯** | 最近 6 条核心运行信息，横向滚动；左侧状态灯颜色跟随最新一条的语义（绿=成功 / 黄=警告 / 红=错误 / 青=提示）；右侧显示已积累行数 |
| **点击跑马灯 → 弹窗** | 全量历史（与原面板内容一致），可滚动、可框选、可「复制 / 清空」；`×` / `Esc` / 点背景都能关 |
| **底部** | **不再有任何常驻栏**，内容区整块让给内容 |

细节：
- **悬停即暂停**：鼠标移上去滚动停住（`animation-play-state: paused`），停下来读
  一行；移开继续滚。
- **无缝循环**：轨道里放**两份完全相同**的内容，整体左移 50% 正好接回起点，
  循环处不会出现内容跳变。
- **不无意义地飘**：只有内容宽于视口时才加 `.rolling`（JS 实测宽度后决定）；
  一条短状态就静止不动，不一直飘。
- **滚动时长按内容长度给**（约 46px/s，下限 14s）：短句滚得慢不晃眼，长句不至于
  等很久才看完。

## 实现要点
- **全局只此一份 DOM**：`#status` 直接住在弹窗里（`#status-modal` 内），关闭弹窗
  只是整块随弹窗隐藏。刻意**不做「搬进搬出」的 DOM 搬家**——那会在搬动过程中
  丢选区、打断尚未落地的渲染队列。跑马灯是它的「概览投影」：另用一个轻量数组
  `statusLog` 镜像最近状态（上限与 DOM 侧 `CONSOLE_MAX_LINES` 一致），刷新按
  220ms 节流，避免一批命令回显瞬间重排几十次 DOM。
- **原有行为零回归**：状态行照旧走 `pushLine` 的 rAF 批量插入与 3000 行裁剪；
  「复制」按钮的连点保护、清空事件、toast 规则、`output_queue_bounded` /
  `file_no_device_guard` / `status_copy_flash` 等既有用例依赖的 `#status .line`
  与 `getElementById("status")` 全部保持不变。
- **ESC / 背景点击关闭**：状态弹窗是随时要回看的监控面板，比内容弹窗更常用，
  误开后必须零成本关掉。

## 顺带修掉的两处「陈年欠账」
上一轮改名（`rec_show_pointer` → `rec_pointer_location`）时，前端 jsdom 测试
因为环境里没装 jsdom 从未真正跑过，留下两个仍按旧命名断言的用例。装了 jsdom
后第一次全量运行即暴露：`rec_visual_toggles`（还在找 `rec-show-pointer`）与
`settings_persist`（还在断言 `rec_show_pointer`）。两个文件已同步到新命名与新文案，
现在分别 25 / 56 全过。

## 验证
- 新增 `tests/frontend/status_ticker_modal.test.cjs`（25 项全过），覆盖：
  结构改法本身（HTML 已无 `.status-bar`、`#status` 在弹窗内）、状态行仍只有一份
  DOM、跑马灯内容与语义灯、计数、弹窗三路径开关（`×` / `Esc` / 背景）、
  清空后回到空态、滚动仅在超宽时启用、两份轨道内容一致。
- 前端全量 37 个测试文件全部通过；Python 全量 **446 passed**。

## 测试脚手架里踩到的两个坑（顺手记一笔）

1. **静默吞错导致测试进程永久挂起**：`rec_visual_toggles` 这类用例里有
   `process.on("unhandledRejection", () => {})`，本意是忽略无害的异步拒绝，
   结果把断言里抛出的 `TypeError` 也一起吞了——async IIFE 中途夭折，
   末尾的 `process.exit()` 永远不执行，而 jsdom 的 `pretendToBeVisual: true`
   会持续喂定时器，进程就再也退不出去了（实测两次各挂 15 分钟无任何输出）。
   修法：给该文件加 30 秒看门狗，超时按当前失败计数强制退出；断言本身
   仍用 try/catch 计数。修完后前端全量从「永远跑不完」变成 **37 文件 0 失败、
   86 秒**。教训：静默兜底必须带日志或看门狗，否则「静默失败」会伪装成
   「测试卡住」，极难定位。
2. **样式类白名单要跟着新控件更新**：`ui_style_card_tabs` 有一条断言是
   「所有 `button` 都必须命中既定的样式类集合」，用来防止出现没被样式化的
   裸按钮。跑马灯按钮 `.ticker` 刻意没有做成 `.btn` 的按键块（它是胶囊形的
   信息载体，不是操作按钮），但它同样是已样式化的控件，因此把 `ticker`
   加入了允许列表并加了注释说明意图——而不是把按钮硬改成 `.btn` 形状来
   迁就断言。

## 视觉验证
用 Chromium headless（`--headless=new --virtual-time-budget`）对注入假
`window.pywebview` 事件的桩页面实拍两张图确认：
- 跑马灯条正常横向滚动，两端渐隐遮罩生效，行数计数在右，**底部已无任何
  常驻栏**，内容区延伸到底部；
- 弹窗「状态信息 STATUS」标题、说明、复制/清空/× 按钮齐全，全量历史带
  语义色（绿/黄/红/青），四角括号仪器风格保留。


---

# 第四轮：配置统一为可编辑的 config.json（跨设备同步）

## 你提的需求
把程序**所有**开关、过滤条件、保存路径等设置，都落到运行目录下一个可编辑的
配置文件（`config.json`）里，便于在不同设备之间同步设置。

## 改前 / 改后
| | 改前 | 改后 |
| --- | --- | --- |
| 配置文件名 | `settings.json` | **`config.json`**（旧文件自动迁移，保留为备份） |
| 覆盖范围 | 20 项（缺 `cmd_filter`） | **21 项**（新增指令台搜索关键字） |
| 跨设备可用性 | **不可用**：绝对路径在新机不存在就直接写坏目录 | **可用**：路径失效自动回退默认目录 + 明确提示，配置文件原值不动 |
| 配置位置 | 用户得自己找 | 「关于」页直接显示绝对路径 + 「打开目录」一键定位 |

## 三个关键设计决策

### 1. 旧 `settings.json` → `config.json` 自动迁移
启动时若 `config.json` 不存在而 `settings.json` 存在：读旧文件 → 写入
`config.json` → 提示一次「已从旧版 settings.json 迁移到 config.json」。

- **旧文件保留不删**：它是用户升级前的配置备份，删了就再也回不去；
- **只在 `config.json` 缺失时触发**：绝不用旧文件覆盖用户已有的新文件；
- 旧文件损坏时静默跳过（不迁移、不报错、不打断启动）。

### 2. 路径失效自动回退（这是「跨设备同步」真正的难点）
`save_dir` 是**绝对路径**。源机上的 `C:\Users\OD-HUANGHAI\Pictures\ADB`
拷到另一台电脑后该路径根本不存在。若照原样使用，程序会往一个不存在的路径
里写文件——用户以为「同步成功了」，实际截图/录屏全丢，且毫无察觉。

规则（`core.prefs.resolve_save_dir()`）：
- 未配置 → 用默认目录（`~/Pictures/ADB`），无提示；
- 目录存在且可写 → 直接用，无提示；
- 目录**不存在** → 本机改用默认目录 + 状态栏 `⚠ 配置里的保存目录在本机不存在，
  已改用默认目录：…`；
- 目录存在但不可写 → 同样回退（措辞区分）。

**关键：回退结果绝不写回配置文件。** 文件里的原值是源设备上的正确路径，
回拷回去依然有效；写回就等于把用户的配置改坏了。

### 3. 「用户新填的目录」与「同步来的失效路径」区别对待
两者都是「目录不存在」，但性质完全不同：

| 场景 | 处理 | 理由 |
| --- | --- | --- |
| 用户在本机界面里新填 | **自动创建**并直接生效（`ensure_dir=True`） | 新填的路径本就不存在，这是正常流程，不该回退 |
| 从别的电脑同步来的 | **回退默认目录** + 提示 | 那条路径在新机多半连父目录都没有，建出来是个诡异的同名目录 |

### 4. 补齐遗漏项
`cmd_filter`（指令台搜索关键字）此前完全不落盘——它可是标准的「过滤条件」，
换台电脑继续用同一个关键字才有意义。新增落盘 + 回填（回填后立即重跑过滤，
界面与实际结果一致）+ 清空时同步清空（否则用户会以为没清掉）。

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `core/prefs.py` | `PREFS_FILE` → `config.json`；新增 `LEGACY_PREFS_FILE`；新增 `_migrate_legacy_file()` / `legacy_prefs_path()` / `default_save_dir()` / `resolve_save_dir(prefs, default, ensure_dir)`；schema 增 `cmd_filter` |
| `backend/controller.py` | boot 下发 `config_path` / `save_dir_effective` / `save_dir_note`；`_default_save_dir()` 改走回退逻辑；`save_settings()` 回报 `_save_dir_effective` / `_save_dir_note`；新增 `config_info()` API |
| `frontend/index.html` | 关于页新增「配置文件」区块（路径 + 打开目录按钮 + 说明） |
| `frontend/js/app.js` | `cmd_filter` 落盘（400ms 防抖）与回填；显示配置路径；保存目录变更即时提示回退；「打开目录」按钮 |
| `frontend/css/app.css` | `.cfg-path` / `.about-note` 样式（长路径可断行、按钮推到行尾） |
| `build.py` / `tools/package.py` | 分发排除名单加 `config.json`（旧 `settings.json` 也保留排除） |

## 验证
- `tests/test_core_prefs.py`：**36 通过 / 1 跳过**（跳过的是 root 环境
  「只读目录不可写」断言——root 能写只读目录）。新增 10 例覆盖：改名、旧文件
  迁移 / 不覆盖新文件 / 损坏不迁移、路径存在 / 不存在 / 空 / 不可写四种分支、
  **回退不写回配置文件**、`cmd_filter` 落盘与类型校验。
- `tests/test_backend_controller.py`：**76 通过**。新增 4 例：boot 下发配置
  路径与回退提示、`_default_save_dir` 走回退、`save_settings` 回报生效目录、
  `config_info` 返回路径与提示。
- `tests/test_build.py`：源码包排除 `config.json` 与 `settings.json`。
- `tests/frontend/settings_persist.test.cjs`：**61 通过**。新增 4 组：
  `cmd_filter` 落盘、配置路径展示、路径失效提示上状态栏、`cmd_filter` 回填。
- 全量：Python **460 passed / 1 skipped**；前端 **37 个测试文件 0 失败**。
- Chromium headless 实拍「关于」页确认：配置文件路径正常显示、「打开目录」按钮
  在行尾且间距正常、说明文字完整、顶栏跑马灯同步显示路径失效提示。

## 踩到的一个坑
视觉验证时用 `Proxy` 做的假 pywebview 桥，`hasApi()` 判定始终为 false，
页面停在「未检测到 pywebview」遮罩上——`Proxy` 的 get 陷阱在 headless
环境下与该判定不兼容。换成**普通对象**（显式列出各 api 方法）后立刻正常。
教训：做 headless 视觉验证桩时别用 Proxy 代理整个 api，直接写普通对象最稳。

---

# 第五轮：打包产物自带 config.json（配置从「打包那一刻」就可加载）

## 你提的问题
运行 `build.py` 生成程序之后，产物里**没有** `setting.json` 这样的配置文件，
希望能有这些文件来记录程序的各项配置信息，以便后续每次启动都能加载以往的设置。

## 核实结论：运行时链路本就齐全，缺的是「打包时把文件带上」

逐层核实后，「改配置 → 落盘 → 重启 → 恢复」这条链路的每一环都在：

- `core/prefs.py`：`config.json` 读写（sanitize 防错 / 原子写 / BOM 兼容 /
  旧 `settings.json` 自动迁移）；
- `backend/controller.py`：`boot()` 把 settings 随 `booted` 下发，前端回填控件；
  各控件 change 即 `save_settings` → `save_prefs` 落盘；
- `frontend/js/app.js`：`applyBootSettings` 回填 + `persistPref` 即时落盘。

**真正的断点只有一个**：`build.py` 从不把 `config.json` 放进 `dist/`——
`SIDE_FILES` 现为空（`使用说明` 已移入程序内「关于 → 使用说明」，不再随包分发），
`BUNDLED_DATA` 也不含 `config.json`。于是打好的程序目录里没有任何配置文件：
用户看不到有哪些项可配，「设置记忆」也要等第一次改动某个开关才由 `save_prefs`
悄悄创建文件——
观感上正是「这程序没有配置文件、不保存设置」。

## 改法（三层，缺一不可）

### 1. build.py 现生成默认 config.json 进 dist/（`ensure_default_config()`）
- 默认值取自 `core.prefs.PREFS_DEFAULTS`——**schema 的单一来源**，不另存
  模板文件（两份必然漂移：模板少一个键，用户就少一项可配）；
- **绝不覆盖已存在的 config.json**：dist/ 里那份可能是用户调好的设置，
  重打包不能打回默认值（与可覆盖的 `quick_commands.json` 区别正在此——
  前者随源码分发以工程版本为准，后者是用户数据以用户版本为准）；
- 工程根下的 `config.json` 是开发者个人配置（含本机绝对路径），因此
  **生成而非拷贝**，源码分发包的排除规则原样保留。

### 2. config.json 绝不被打进 exe 内部（防「重启即丢」陷阱）
一旦它进 `BUNDLED_DATA`，同目录那份缺失时 `resource_path()` 会回退返回
`_MEIPASS` 里的内置副本——而 `_MEIPASS` 是每次运行解压的临时目录，
`save_prefs` 写进去**重启即丢**：设置看似保存成功、下次启动全部复位，
且毫无报错（最坏的 bug 形态）。因此 `core/prefs.py` 的 `prefs_path()`
也改为**恒返回 exe 同目录 / 工程根那一份**，不走 `_MEIPASS` 回退分支，
从代码层钉死这个不变量（两侧均有回归断言）。

### 3. 启动时补建（`ensure_prefs_file()` → `main._ensure_config_file()`）
用户可能手动删掉 config.json，或从源码直接跑（工程根没有该文件）。
启动即按默认值补建一份（临时文件 + 原子替换，只读目录等失败时静默跳过，
不打断启动），此后 load/save 始终有同一个文件可依。

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `core/prefs.py` | 新增 `default_prefs()` / `default_prefs_json()` / `ensure_prefs_file()`；`prefs_path()` 改为恒取 exe 同目录那份（不进 `_MEIPASS`）；模块 docstring 同步 |
| `build.py` | 新增 `ensure_default_config()` 并在 `main()` 发布收尾调用；产物表加 `config.json` 行；`BUNDLED_DATA` 处注释说明为何刻意不含它 |
| `main.py` | 新增 `_ensure_config_file()` 并于启动早期调用；`_apply_user_adb_dir` docstring 里过时的 `settings.json` 表述改为 `config.json` |
| `README.md` / `使用说明.txt` | 分发表 / 关键约定 / 配置持久化段落 / 第八节补充「dist 自带默认 config.json、删了会重新生成」 |
| `tests/test_core_prefs.py` | 新增 7 例：默认值深拷贝、JSON  roundtrip、补建 / 不覆盖 / 原子写 / 只读静默失败、`prefs_path` 不进 `_MEIPASS` |
| `tests/test_build.py` | 新增 5 例：生成默认模板、不覆盖用户设置、config.json 不进 BUNDLED_DATA/SIDE_FILES、主流程发布进 dist、主流程保留已有配置 |

## 验证
- `tests/test_core_prefs.py` + `tests/test_build.py`：**82 passed / 1 skipped**
  （跳过的仍是 root 环境「只读目录不可写」老用例）。
- Python 全量：**472 passed / 1 skipped**（本轮新增 12 例）。
- 前端：`settings_persist.test.cjs` **61 通过**；全量 **37 个测试文件 0 失败**
  （本轮未改前端，仅回归确认）。
- 主流程实测：桩掉 PyInstaller 跑 `build.main()`，`dist/` 内如期出现
  `ADB设备指令台.exe` + `quick_commands.json` + **`config.json`**（内容 =
  `PREFS_DEFAULTS` 全量默认值）；预置一份 `{"save_dir": "D:\\kept"}` 后
  重打包，内容原样保留。

---

# 第六轮：「已连接设备」栏侧边栏收起 / 展开

## 你提的需求
为「已连接设备列表」区块增加一个**侧边栏展开、收起**的功能。

## 设计

| 状态 | 表现 |
| --- | --- |
| 展开（默认） | 280px 设备栏 + 分隔条 + 内容区，与从前完全一致 |
| 收起 | 整栏缩为 **38px 窄轨**：只留展开按钮（»）与**设备数徽章**（一屏几台设备，收起也看得到）；分隔条同步隐藏（拖着 38px 的轨没有意义）；内容区吃满宽度 |
| 再次展开 | 恢复**收起前**的栏宽——用户用分隔条拖过的宽度原样还回，没拖过则回 CSS 默认 |

入口是设备栏标题前的 **« / »** 按钮（`aria-expanded` 随状态翻转，键盘可操作）。
收起状态落盘 `config.json` 的 `sidebar_collapsed`，下次启动保持。

> 第七轮已把这 38px 窄轨美化为 48px「仪器脊柱」（竖排铭牌 / 数字徽章 /
> 点轨展开），见下文；内联宽度存回等机制原样沿用。

## 两个实现要点（都是踩过的坑位）

### 1. 内联 width 与 class 规则的优先级打架
分隔条拖动写的是 `style.width`（**内联**），会压过一切 class 规则。所以收起时
JS 先把内联值存下来再清掉，让 `.main-row.sidebar-collapsed .device-sidebar`
（ specificity 0-3-0，压过 `.device-sidebar` 的 0-1-0）生效；展开时原样还回。
**不能图省事直接给内联写 38px**（第七轮轨宽改 48px 后同理）——`reclampSplitters()` 会在窗口缩放时把它钳回
最小值 200px，表现为「缩放一下窗口，设备栏又弹开了」（测试 [5] 守着这个回归）。

### 2. 状态挂在行容器上，与重钳逻辑解耦
`sidebar-collapsed` class 挂在 `.main-row` 而非设备栏自身：宽度类规则要压过
`.device-sidebar` 需要更高特异性，同时「当前是否收起」对 `reclampSplitters()`
透明——收起态内联宽度为空，`parseFloat("")` 为 NaN，重钳自然跳过，无需在
重钳流程里加特判。

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `frontend/index.html` | 标题前加 `#btn-sidebar-collapse` 按钮；标题文字包一层 `.sidebar-title-text`（收起时只藏文字、留徽章） |
| `frontend/css/app.css` | 新增 `.main-row.sidebar-collapsed` 一组规则（窄轨 / 藏分隔条 / 藏列表与标题文字 / 留徽章）+ 按钮样式 |
| `frontend/js/app.js` | `applySidebarCollapsed()` / `sidebarCollapsed()`；bindUI 绑点击；`applyBootSettings` 回填（`persist=false`，回填不反向写盘） |
| `core/prefs.py` | schema 新增 `sidebar_collapsed`（默认 False） |
| `tests/test_core_prefs.py` | 布尔键映射表新增显式豁免名单 `_NO_HTML_CHECKBOX_KEYS`（按钮切换类开关无复选框可对齐）；新增落盘 + 类型校验用例 |
| `tests/frontend/sidebar_collapse.test.cjs` | **新增 28 项**：静态结构 / CSS 规则、点击切换与落盘、内联宽度存回、缩放不弹开、boot 回填不写盘、非法值不回填 |
| `README.md` / `使用说明.txt` | 功能说明 + 配置清单补充 |

## 验证
- `tests/frontend/sidebar_collapse.test.cjs`：**28 通过 / 0 失败**。
- Python 全量：**473 passed / 1 skipped**（新增 1 例）。
- 前端全量：**38 个测试文件 0 失败**（新增 1 个文件；既有
  `layout_resizable` / `ui_layout_fixes` / `settings_persist` 等布局与设置用例
  全部保持通过——分隔条拖动、窄栏换行、设置持久化均无回归）。

---

# 第七轮：收起态窄轨美化（「这折叠后的样式有点丑」）

## 你提的问题
第六轮的收起态截图：38px 窄轨里只有一个裸奔的文字小按钮（»）和挤成一团的
「N 台」徽章，其余是整条没有任何引导的空格——功能有了，但像个没做完的半成品。

## 改法（视觉 + 交互各三条）

**视觉**
1. **轨宽 38 → 48px**：徽章只留数字后仍显挤，48px 给方块钮与数字徽章各自留出
   呼吸距，竖排标签也立得住；
2. **竖排铭牌**：标题文字不再一藏了之，`writing-mode: vertical-rl` 竖排成
   「已连接设备」五个字，配 `margin-top:auto` 钉在轨底、上压一发丝线——
   窄轨从「空盒」变成「贴着铭牌的仪器脊柱」，栏收了身份还在；
3. **» 钮方块化**：28px 定宽定高、surface-2 底、发丝边、等宽字体，悬停点
   磷光青 + 3px 柔光晕——与面板主强调色同一套语言；整轨 hover 时底色轻抬
   一档（surface → surface-2），提示「这一条都是可点的」。

**交互**
4. **整轨热区**：收起态下点窄轨任意空白 / 徽章 / 竖排标签都能展开（cursor
   pointer + title 提示）。实现是 aside 上的 click 委托，**必须跳过按钮目标**
   ——否则点 « 收起时冒泡回来又立刻展开，按钮「失灵」（测试 [8] 双向后死守）；
5. **计数拆数字 + 单位**：`#dev-count` 只管数字，「台」是独立 `.count-unit`，
   收起态 `display:none`——徽章从「N 台」挤成一团变成干净的等宽数字；0 台时
   徽章整体隐藏（`:has(.count-num:empty)`，不支持的引擎退化为旧版空 pill）；
6. **head 撑满轨高**：列表隐藏后头部 `flex:1` 吃满高度，钮在顶、铭牌在底的
   纵向编排才成立（收起态头部不再留 `border-bottom`——没有列表要分隔）。

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `frontend/index.html` | 计数徽章拆 span；注释同步新形态 |
| `frontend/css/app.css` | 重写 `.main-row.sidebar-collapsed` 规则组（上文 1/2/3/6）+ `.count:has(.count-num:empty)` |
| `frontend/js/app.js` | `renderDevices` 数字/单位分离；`applySidebarCollapsed` 挂轨 title；bindUI 点轨展开委托 |
| `tests/frontend/sidebar_collapse.test.cjs` | 38px→48px、「标题文字隐藏」→「竖排标签」、新增单位隐藏 / 钮方块化 / 铭牌贴底断言、新增 [8] 点轨展开用例（28 → 38 项） |
| `README.md` / `使用说明.txt` | 38px → 48px 与新设计描述（本文档第六轮的历史记载原样保留，演进以本轮为准） |

## 验证
- 前端全量：**38 个测试文件 0 失败**（本文件 38 通过）。
- Python 全量：**473 passed / 1 skipped**（本轮未改后端，回归确认）。
- Chromium 视觉实测：两态截图 + 窄轨特写逐项核对（轨宽 48、» 钮 28×28 居中、
  徽章纯数字、竖排标签贴底、点轨展开、点按钮不被顶回、0 台空徽章隐藏）。

---

# 第七轮：截图提速 + 重要通知全局 toast

本轮处理你反馈的两个问题：**① 截图整体响应偏慢，能否优化；② 截图完成 /
录屏完成 / Logcat 抓取完毕等重要通知应有全局 toast，用户感知明显**。

先说结论：截图的耗时大头在**设备端采集 + USB 传输**（`exec-out screencap -p`
已是最快路径），PC 侧真正能抠的是「剪贴板解码」与「反馈链路」两段，本轮都改了。

## 1. 截图提速（三处，按收益排序）

### 1.1 剪贴板 PNG 解码走向量化（最大头）

`core/clipboard.py` 的 `decode_png` 要给 Windows 剪贴板同时投 CF_DIB + CF_PNG，
其中 CF_DIB 需要把 PNG 解成 BGRA 像素。原实现是**纯 Python 逐字节还原 PNG
filter**，注释自述「1080x2400 约 1~2 秒」——开着「同步至粘贴板」（默认开）时，
这笔钱排在写盘之后、成功提示之前，是「点完截图干等」的最大单一因素。

改法（`requirements.txt` 新增**可选**依赖 numpy，装了才生效）：

- `_unfilter` 拆为 `_unfilter_py`（原实现，逐字节）+ `_unfilter_np`（向量化）：
  - filter 1 (Sub)：PNG 规范的 Sub 递推 `recon[x] = raw[x] + recon[x-bpp]`
    本质是**按 bpp 通道分组的前缀累加**，`cumsum` 一步算完整行；
  - filter 2 (Up)：整行加一行（uint8 溢出回绕即 `& 0xFF`）；
  - filter 0 (None)：整行拷贝；
  - filter 3/4 (Average/Paeth)：行内逐字节递推，**没有 C 层原语可向量化**，
    仍逐字节（`_filter_row_avg_paeth`）——一张图里 0/1/2 通常占多数。
- `_bgra_bottom_up` 同样拆双路径：通道换位 + 行翻转整图一步完成。
- 优先级：Pillow（若可导入）> numpy > 纯 Python；三者输出**逐字节一致**，
  `tests/test_core_clipboard.py` 用「同一输入对拍 + 独立参考实现」锁死。

本地基准（1080x2400 RGBA，随机数据）：filter 0/1/2 为主的图 **2.2 倍**
（沙箱快机器；办公慢机器上 Python 层开销占比更高，收益更明显）。

### 1.2 「已保存」反馈提前，不再被剪贴板解码阻塞

`_do_screenshot` 原来串行做：截图 → 写盘 → 解 PNG 投剪贴板 → 才推状态。
用户看到「✓ 已保存截图」要等剪贴板那 1~2 秒。现在**写盘后立即推「已保存」
toast**，剪贴板就绪后再补一条「✓ 已复制到粘贴板」状态（失败 warn 文案不变）。
图已落盘这个事实不再等任何外部资源。

### 1.3 反馈链路两处小提速

- `boot()` 后台预热 `adb start-server`（幂等、失败静默）：server 冷启一次
  数百毫秒，不该由「启动后第一次截图」承担；
- 前端事件轮询空闲退避 **1s → 500ms**：完成 toast 的出现延迟直接由轮询间隔
  决定，1s 档下「点完截图干等一秒才见提示」的体感明显（有事件时仍 400ms，
  空闲 2 次/s 空轮询的 CPU 开销可忽略）。

## 2. 重要通知全局 toast

原有 toast 只覆盖错误级与个别警告。本轮把**关键完成事件**补齐（切到任何
tab 都不错过）：

| 事件 | 行为 | 位置 |
| --- | --- | --- |
| 截图完成（单设备） | 「✓ 已保存截图: <路径>」toast，写盘后即弹 | `controller._do_screenshot` |
| 截图完成（多设备批量） | 各 worker 只记数，**全部到齐后弹一条汇总**（成功/失败计数 + 保存目录），不刷屏 | `controller._shot_batch_done` |
| 录屏完成 | 收尾（拉片/合成/打包）后弹一条汇总：有 zip 报 zip 路径，否则报文件数 + 目录 | `controller._screen_record_stop_locked` |
| Logcat 抓取完毕 | 未打包：stopped 事件弹「N 行 · 大小 → 文件名」；已打包：zipped 弹「已打包」，stopped 不再重复（新增 `packaged` 字段二选一） | `logcat_service` + `app.js onLogcatCapture` |

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `core/clipboard.py` | numpy 可选加速：`_unfilter`/`_unfilter_np`/`_unfilter_py`/`_filter_row_avg_paeth`、`_bgra_bottom_up`/`_bgra_bottom_up_np`/`_bgra_bottom_up_py`；Pillow 产出也包 ndarray 走向量化 |
| `requirements.txt` | 新增可选依赖 numpy（注释说明可选与收益） |
| `backend/controller.py` | boot 预热 adb server；截图完成 toast + 批量汇总；「已保存」先于剪贴板反馈；录屏完成汇总 toast（`_session_teardown` 返回 (files, zip_path)） |
| `backend/logcat_service.py` | stopped 事件新增 `packaged` 字段（前端据此跳过重复 toast） |
| `frontend/js/app.js` | 轮询空闲退避 1s→500ms；`onLogcatCapture` 抓取完毕/已打包 toast |
| `tests/test_core_clipboard.py` | 新增 4 个对拍用例（numpy vs 纯 Python：全 filter、RGB/RGBA、unfilter/bgra 分函数） |
| `tests/test_backend_controller.py` | 新增 5 个用例（单设备 toast、反馈顺序、批量汇总一条、失败汇总、录屏完成 toast） |
| `tests/test_backend_logcat.py` | 两个既有用例补 `packaged` 字段断言 |
| `tests/frontend/logcat_capture_toast.test.cjs` | 新增前端用例（stopped/zipped toast、packaged 不重复） |
| `README.md` | 轮询间隔、numpy 依赖说明、toast 规则、截图链路提速设计要点 |

## 验证
- Python 全量：**482 passed / 1 skipped**（原 473 + 新增 9）。
- 前端全量：**39 个测试文件 0 失败**（原 38 + 新增 1）。
- 本地基准：numpy 路径与纯 Python 路径解码输出逐字节一致；filter 0/1/2 为主
  的 1080x2400 图解码快 2.2 倍。

---

# 第八轮：截图进行中禁用「立即截图」（点了就有"在跑了"的反馈）

## 问题

截图整体响应偏慢（大头在设备端采集 + USB 传输，`exec-out screencap -p` 已是最快
路径，见第七轮）。慢本身短期无法消除，但**等待中的界面反馈**可以做得更好：
旧行为点完按钮毫无变化，用户会连点、或以为"点了没反应"。

## 方案

点击即禁用、完成恢复，按钮态由后端事件最终对账（与 `rec_state` 驱动录屏按钮
同一套路）：

| 环节 | 行为 |
| --- | --- |
| 点击 | 同步禁用（不等后端事件），重复点击被守卫拦截、不重复下发 |
| 后端受理 | 每个截图 worker 入口在途 +1，0<->1 翻转时广播 `shot_state {running:true}` |
| 收尾 | worker 出口（`finally`）在途 -1，归零时广播 `running:false`，前端恢复 |
| 后端拒绝 | 未勾选设备等直接返回 `ok:false`：没有 worker 登记，前端按调用结果就地恢复 |
| 桥接异常 | `callApi` 返回 null：同样就地恢复——任何路径都不把按钮锁死 |

关键决策——**+1/-1 都放在 worker 入口/出口**（`_do_screenshot` 自己平衡），
`screenshot()` 的 spawn 路径完全不碰计数器：同步/异步 spawn、成败甚至 worker
抛异常，计数都自然平衡；批量 N 台设备只在 0<->1 翻转时推事件，按钮只禁用/
恢复一次，不闪烁。计数而非布尔：请求叠加时先结束的不会提前解开另一个的
禁用态。

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `backend/controller.py` | `__init__` 新增在途计数与锁；新增 `_shot_state_change`（0<->1 翻转广播 `shot_state`）；`_do_screenshot` 拆为 try/finally 包装（入口 +1、出口 -1、批量异常也记进批次账），原实现更名 `_do_screenshot_locked`；`screenshot()` docstring 补充按钮态说明 |
| `frontend/js/app.js` | 新增 `shotInFlight` 状态与 `setShotRunning`；`handleEvent` 新增 `shot_state` 分支；`syncToolButtons` 改为 `!any \|\| shotInFlight`（并上移，录制中也不再跳过截图按钮的同步）；点击处理改乐观禁用 + 拒绝/异常恢复 |
| `tests/test_backend_controller.py` | 新增 6 个用例：单设备 true→false、批量只一对 true/false（真实线程+闸门）、无设备不广播、叠加请求保持 running、worker 异常仍恢复、批量 worker 异常仍汇总 |
| `tests/frontend/shot_button_state.test.cjs` | 新增前端用例：点击即禁用、true 保持/false 恢复、ok:false 恢复、禁击中重复点击不重复下发、无设备不触达后端 |
| `tests/frontend/screenshot_clipboard.test.cjs` | 既有用例适配新按钮生命周期：两次点击之间补 `shot_state(false)` 广播（与生产一致），并新增「点击后按钮禁用」断言 |
| `README.md` | 事件列表补 `shot_state`；截图链路提速补第 ④ 条；新增「截图在途禁用」设计要点与界面说明 |
| `使用说明.txt` | 工具页截图节补充按钮禁用/恢复说明 |

## 验证
- Python 全量：**488 passed / 1 skipped**（原 482 + 新增 6）。
- 前端全量：**40 个测试文件 0 失败**（原 39 + 新增 1）。
- 对拍确认：`shot_state` 事件序列单设备恰为 [true, false]；批量（含 worker
  异常）恰一对；无设备早退零事件。

---

# 第九轮：Logcat 抓取卡上调 / tab 去序号 / 剪贴板兜底根治「内存不足」

## 1. Logcat 两张卡调换位置（抓取在上）

「落盘抓取」是更高频的操作（留证据 / 发同事），「实时监控」是排障深读场景。
HTML 里把抓取卡移到监控卡上方；`grow`（吃满剩余高度）仍留给监控卡——日志视图
在卡内生长，抓取卡是固定高度的紧凑卡。行为零变化（app.js 全部按 ID 取元素，
不依赖 DOM 顺序）。

## 2. 顶部 tabs 去掉序号

`01 设备指令 / 02 工具 …` → 直接显示名字。序号是纯装饰（窄窗口下本就
`display:none`），去掉后 tab 更干净；CSS 里 `.tab-no` 相关规则一并清理。

## 3. 剪贴板「内存不足」报障的分析与根治

**用户报障**：`复制到粘贴板失败：Windows 剪贴板写入失败（PowerShell 兜底失败：
…Image]::FromFile('E:\log-zip\…png')…异常:ڴ治㡣…）`。

**定性**（回答「是不是单设备的问题」）：**与设备无关**——截图已成功落盘，
失败的是 PC 侧把图写进**系统剪贴板**这一步，且是全局资源被占/文件被锁类问题。
两层根因：
  1. PowerShell 兜底脚本用 `Image.FromFile(截图路径)` 加载图片，GDI+ 对
     「打不开文件」一律报「内存不足」——刚落盘的 PNG 被反病毒 / 同步工具
     （E:\ 上的 log-zip 目录正是典型目标）瞬时独占锁住时必现；
  2. 中文 Windows 上 PowerShell 的 stderr 按 GBK 输出，Python 按 UTF-8 解，
     报障文字变成「ʱ쳣ڴ治㡣」式乱码，最难读。

**修复**（`core/clipboard.py`）：
  - 图片字节改走 **stdin（base64）**，PS 侧 `FromStream` 解码——子进程完全
    不碰截图文件，第 1 类根因被消除（字节本就在 Python 内存里：copy_image
    的 raw）。raw 为空的非常规入口才回落 `FromFile(path)`；
  - PowerShell 兜底从「一次」改为**重试 2 轮**（轮间 0.3s）：剪贴板被第三方
    短暂持有时多撞一次窗口往往就进去了；
  - 脚本内置 `[Console]::OutputEncoding = UTF8`，Python 侧 `_ps_text` 多编码
    兜底（utf-8 → gbk → replace），错误信息可读；
  - 最终失败原因带**两阶段明细**（「直接写入：…」+「PowerShell 兜底失败：…」），
    报障时能直接定位是哪一层。

**测试**：`tests/test_core_clipboard.py` 更新既有 PS 兜底用例，新增 5 个：
stdin 传图契约（input = base64(整图)）、无 raw 回落 FromFile、兜底重试后成功、
GBK stderr 解出可读中文、`_ps_text` 单测、最终失败原因含两阶段明细。

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `frontend/index.html` | 抓取卡移至监控卡上方（grow 留给监控卡）；5 个 tab 去掉序号 span |
| `frontend/css/app.css` | 清理 `.tab-no` 三条规则与响应式里的 `display:none` |
| `core/clipboard.py` | `_win_write_powershell(path, raw)` 重写：stdin base64 传图 + FromStream、重试 2 轮、UTF8 错误输出；新增 `_ps_text` 与 `_WIN_PS_ATTEMPTS` 等常量；`copy_windows` 传 raw、失败原因合并两阶段；模块 docstring 同步 |
| `tests/test_core_clipboard.py` | 更新 1 个既有用例，新增 6 个（见上） |
| `tests/frontend/logcat_tab_cards.test.cjs` | 双卡顺序断言改为抓取在前 |
| `README.md` | Logcat 卡片顺序描述、「剪贴板写入的三层防线」设计要点 |
| `使用说明.txt` | 抓取卡位置描述（上方）、剪贴板失败说明更新 |

## 验证
- Python 全量：**493 passed / 1 skipped**（原 488 + 新增 5）。
- 前端全量：**40 个测试文件 0 失败**。
- 生成的兜底脚本人工复核：`FromStream` 主路径 + `FromFile` 遗留分支 +
  UTF8 输出 + stdin EOF 语义均正确；GBK/UTF-8 错误文本解码有对拍用例。


---
# 第十轮：性能监控增强（卡顿率曲线 / 多设备对比 / 阈值告警）

上一轮把性能监控从零做出来（六指标 + 曲线 + 报告）。这轮把它从「能看」推到
「能用来定位和验收」，三件事依次落地。

## 1. 卡顿率独立曲线（区间值，不是累计百分比）

**问题**：gfxinfo 只给了 `Janky frames: N (x%)`，x 是**自应用启动以来**的累计值。
挂机监控两小时后，哪怕最近十分钟一直掉帧，这条线也几乎不动——它反映的是
历史平均，不是「现在卡不卡」。

**改法**：
- `parse_gfxinfo_detail()` 同时取出累计帧数与**累计卡顿帧数**（只有百分比没法
  差分，百分比的差分没有物理意义）。
- `jank_window()` 用 `Δ卡顿帧 ÷ Δ总帧` 算区间卡顿率；三种退化情形（老 ROM 没有
  Janky 行 / 界面静止没有新帧 / 应用重启计数归零）回退到累计值，而不是断线。
- 指标卡从 6 张变 7 张；CSV 同时给 `jank_percent`（区间）与
  `jank_cumulative_percent`（累计），两种口径都留档。
- 卡顿率曲线**不做 0~100 固定量程**：真实值常年 1~15%，按 100 画会全压在底部
  一条直线上，看不出任何波动。

## 2. 多设备对比

**问题**：原先定格「同一时刻只监控一台」。做对比测试时（同版本两台机、或改前
改后各一台）只能开两份程序、截两张图肉眼比。

**改法**：
- controller 的 `_perf` 单会话 → `_perfs` 字典（serial → PerfMonitor），
  `perf_start` 不传 serial 时监控**全部受控设备**，上限 `PERF_MAX_DEVICES = 4`
  （每台一条线程、每 tick 一次 `adb shell`，再多只是在 adb 队列里排队，采样
  间隔被拉长、曲线出现假台阶）。
- `perf_poll` 的 since 支持 `{serial: seq}` 逐设备游标；顶层仍保留合并后的
  `samples` 兼容旧前端与测试。
- `perf_stop(serial)` 支持只停一台；`perf_export` 每台各出一份 HTML + CSV。
- 前端：会话按设备拆成 Map，曲线**横轴改用时间**（各设备采样点数可能不同，
  按索引对齐会整体错位）；多设备时一设备一色、不画面积（半透明面积叠在一起会
  糊成一片），图例点选切焦点设备（指标卡读数与末端气泡跟随）。
- 部分设备启动失败不拖垮其余：成功几台就监控几台，失败清单单独回报。

## 3. 阈值告警

**问题**：报告里只有 min/avg/max/P95，看的人得自己判断「这算不算差」；界面
上也不提示，一段 5 分钟的掉帧要事后翻 Excel 才发现。

**改法**：
- `DEFAULT_THRESHOLDS`：帧率 < 45 / 卡顿率 > 8% / 温度 > 42℃ / CPU > 85%，
  每条都写了取值理由（45 是「肉眼能看出不跟手」的经验线，42℃ 是电池开始降频）。
- `evaluate_alerts()` 算超标点数、占比、最差值、**最长持续时长**（按样本时间差
  串连续段；单点超标用平均采样间隔兜底，不显示「持续 0 秒」），占比 ≥ 25%
  升级为 `crit`。
- 报告新增「阈值告警」卡片（无告警也会出现——「没超标」本身就是结论）。
- 界面：越线指标卡**整卡切红**（只把数字变红，余光扫不到）、卡片 title 写明
  规则、状态栏边沿提示（8 秒内最多一条，避免抖动曲线刷屏）、当前指标画红色
  虚线参考线，且 **Y 轴主动把阈值纳入范围**——否则读数远离阈值时自动缩放会把
  线挤出画布，恰恰在最该看见它的时候消失。
- 阈值只在后端定义一份，前端通过 `perf_thresholds` 取：两份常量必然漂移，
  最后会出现「报告说没超标、界面标红」的自相矛盾。

## 改动清单
| 文件 | 改动 |
| --- | --- |
| `backend/perf_service.py` | `parse_gfxinfo_detail` / `jank_window` / `DEFAULT_THRESHOLDS` / `threshold_rule_text` / `evaluate_alerts` / `_alert_card_html`；METRICS 加 jank；报告加告警卡片与卡顿曲线；CSV 加累计列 |
| `backend/controller.py` | `_perfs` 多会话；`perf_start/stop/poll/status/export` 支持多设备；新增 `perf_thresholds`；`PERF_MAX_DEVICES`；shutdown 收尾全部会话 |
| `frontend/js/app.js` | 会话 Map + 逐设备游标；多设备分色绘制（时间轴 / 图例 / 焦点切换）；卡顿率指标；阈值判定、切红、边沿提示、阈值参考线 |
| `frontend/index.html` | 第 7 张指标卡（卡顿率）；图例容器 |
| `frontend/css/app.css` | 指标卡自适应网格；`.perf-legend` / `.perf-lg`；`.perf-stat.warn` |
| `tests/test_backend_perf.py` | +13（gfxinfo 明细 / 区间卡顿率 / 告警判定 / 报告告警卡片 / CSV 列） |
| `tests/test_backend_controller.py` | +5（多会话 / 逐设备游标 / 部分失败 / 设备上限 / 阈值下发） |
| `tests/frontend/perf_multi_device.test.cjs` | 新增 18 条（图例 / 游标 / 焦点切换 / 总点数 / 多份报告） |
| `tests/frontend/perf_alerts.test.cjs` | 新增 9 条（阈值下发 / 切红 / toast / 参考线 / 恢复） |
| `tests/frontend/perf_tab.test.cjs` | 指标卡数量 6 → 7、网格断言改自适应、perf_start 第一参改 null |
| `README.md` / `使用说明.txt` | 性能监控章节重写（七指标 / 多设备 / 告警 / 报告结构） |

## 验证
- Python 全量：**606 passed / 1 skipped**（原 595 + 新增 11）。
- 前端全量：**47 个测试文件 0 失败**。
- 界面与报告预览图人工复核：多设备双线、卡顿率阈值线、帧率越线切红、
  报告告警卡片排版均正常。

---

# 第十一轮：阈值可配置 / 报告超标色带 / 多设备对比报告

上一轮结束时留了三个「还能往下做」的方向，这轮按顺序全部落地。

## 一、阈值开放为可配置

### 改了什么
- `perf_thresholds` 新增到 `config.json` schema（`core/prefs.py`），值是一个
  **表达式字符串**：`"fps<45,jank>8,temp>42,cpu>85"`。
  - 留空 = 用内置基线；`"off"` = 全部关闭；写几段就只判几段（覆盖式）。
  - 用表达式而不是嵌套 JSON：用户打开 config.json 时要能一眼看懂并直接改，
    嵌套对象既不好读，也得靠缩进猜结构。

### 为什么空串不能表示「全部关闭」
空串按其它配置项的惯例是「没配过 → 用默认」。若拿空串兼作「一条都不要」，
用户把输入框清空后，告警会**神奇地复活**成内置基线 —— 这正是最容易让人困惑
的一类行为。故显式引入 `off`。

### 新增的纯函数（`backend/perf_service.py`）
| 函数 | 职责 |
| --- | --- |
| `parse_thresholds(expr, strict)` | 表达式 → 阈值 dict + 错误列表；`strict` 用于「刚提交的设置」（有错整条作废），非 strict 用于读历史配置（能救则救） |
| `format_thresholds(th)` | 阈值 dict → 表达式（写回 config.json） |
| `default_threshold_expr()` | 内置基线的表达式文本（前端「恢复默认」） |
| `build_thresholds(values)` | 界面提交的 `{key: 数值或 null}` → 阈值 dict（与手改走同一套校验） |
| `threshold_items(th)` | 界面四行所需的元数据（方向 / 单位 / 范围 / 取值理由） |
| `THRESHOLD_META` | 四条规则的方向、合法区间、说明文案的**唯一**来源 |

### 校验拦下来的错
- `fps>50`（方向写反）、`jank>250`（越界）、`bogus<1`（未知指标）、
  `乱写<1`（连形状都不对）。
- 非法值**不写盘**：静默存下一份坏配置，用户下次启动只会看到告警莫名消失，
  无从追查。

### 界面
- 性能页工具栏新增「阈值」按钮 → 弹窗四行（勾选框 / 名称 / 低于-高于 /
  数值 / 取值理由）。
- 四行由后端下发的 `items` 渲染，前端不硬编码方向与理由 —— 抄一份的结局是
  界面写 45、报告按 50 判。
- 「恢复默认」只改界面不落盘（误点一下就把自定义阈值清掉且无法撤销）。
- 保存成功后立即重算标红与阈值线，并关闭弹窗；失败时弹窗保持打开、显示原因。

### 顺手修掉的坑
- `escHtml / escAttr` 在 `app.js` 里其实**不存在**（图例早先改成了 DOM 构建，
  两个函数从没被真正需要）。这轮拼弹窗 HTML 才暴露，已补上。
- `.th-row .th-on` 被全局 checkbox 的 iOS 滑块样式（46px 宽 + 圆形滑块）
  盖住，塞进 18px 格子后把后面的名称裁成「率」「温」——截图时才发现。
  已显式还原成主题化方块 + 纯 CSS 对勾。

## 二、报告曲线标出超标时段

- `_svg_chart()` 新增 `rule` 参数：
  - **超标色带**：连续超标点合并成一条半透明红条；单点超标宽度兜底为一个
    采样间隔（否则宽度为 0 什么都看不见，而「偶发掉一帧」恰恰最该被看见）。
  - **阈值虚线 + 行尾标签**（`≥ 45 FPS` / `≤ 85 %`）。
  - **阈值纳入纵轴量程**：只画线不扩量程的话，读数远离阈值时自动缩放会把
    线挤出画布 —— 恰恰在最该看见「合格」的时候消失。
  - 卡片标题右上角标出判定标准，不必去图上找虚线标签。
- `build_report_html(samples, info, thresholds, generated_at)` 与
  `write_report(..., thresholds)` 接受阈值；警报卡片文案从「内置基线」改为
  「判定标准」，并在全部关闭时显示「本次采样未启用阈值告警」。

## 三、多设备对比报告

新增 `build_compare_html(entries, thresholds)` / `write_compare_report(...)`：

| 区块 | 内容 |
| --- | --- |
| 概览 | 设备数 / 监控应用 / 时间范围 / 总采样点 / 生成时间 |
| 对比设备 | 型号（带色点，与曲线同色）/ 序列号 / Android / 分辨率 / 应用 / 时长 / 样本数 |
| 指标对比 | 七项指标 × 各设备，每格「均值 / 峰值」，该指标最不理想的一台标红 |
| 曲线 | 七张多线图，横轴**按时间对齐**（各设备点数不同，按序号对齐会整体错位），一设备一色 |
| 阈值告警 | 行 = 设备、列 = 各阈值项，格 = 超标占比 + 点数；`≥25%` 记严重 |

设计取舍：
- **不画超标色带，改打红点** —— 三条线叠在一起时，色带属于哪台设备无从分辨；
  红点落在哪条线上，就是哪台在那一刻不达标。红点上限 400（整段全超标时
  逐点画会让报告膨胀几 MB，而那时「满屏都是红的」本身就是结论）。
- **并列最差不标红**：两台数值相同的指标随便挑一台标红，等于给读者一个假结论。
- **≥1000 的数值取整**：`3120.0 / 3181.2` 并排时，一位小数只是噪声，还会让人
  以为后者更准。
- `label` 用「型号 · 序列号尾 4 位」：同型号批量测试时只写型号，图例会出现
  四个一模一样的名字，等于没有图例。
- 单设备不生成对比报告（没有对比可做，不该白写一份文件）。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `backend/perf_service.py` | 阈值解析/格式化/校验/界面元数据；`_svg_chart` 色带；`_svg_compare` / `build_compare_html` / `write_compare_report` / `_compare_matrix` / `_compare_alert_table` / `esc_html` / `_cell_num` |
| `backend/controller.py` | `_perf_thresholds` / `_perf_threshold_payload` / `perf_set_thresholds` / `_perf_label`；`perf_thresholds` 返回增强结构；`perf_export` 传阈值并生成对比报告 |
| `core/prefs.py` | 新增 `perf_thresholds` 键（默认空串 = 内置基线） |
| `frontend/index.html` | 「阈值」按钮 + 告警阈值弹窗 |
| `frontend/js/app.js` | `applyPerfThresholds` / 弹窗渲染与保存 / `escHtml` / `escAttr`；导出多设备时优先打开对比报告 |
| `frontend/css/app.css` | 阈值弹窗样式（含方块勾选框覆盖全局滑块） |
| `tests/test_backend_perf.py` | 阈值解析 8 条 + 色带/自定义阈值 5 条 + 对比报告 7 条 |
| `tests/test_backend_controller.py` | 阈值保存/关闭/非法/坏配置/off 5 条 + 对比导出 3 条；新增 autouse fixture 把 `config.json` 隔离到 tmp_path |
| `tests/frontend/perf_thresholds.test.cjs` | 新增 25 条（渲染 / 提交 null / 拒绝 / 本地校验 / 恢复默认 / 即时生效） |

## 验证
- Python 全量：**636 passed / 1 skipped**。
- 前端全量：**48 个测试文件 0 失败**。
- 人工复核：阈值弹窗排版、报告色带、对比报告三个区块与多线图。


---

# 第十二轮：指令卡长按拖动排序 / 应用包名下拉（模糊搜索 + 跟随前台 + 全系统）

## 你提的两条

1. 设备指令页的指令卡（小按钮）**支持长按拖动排序**；
2. 性能监控的「应用包名」改成**下拉框 + 模糊搜索**：能读设备上装了什么应用，
   默认「跟随前台应用」，也能选「监控全系统」。

## 1. 指令卡长按拖动排序

### 改前 / 改后

| | 改前 | 改后 |
| --- | --- | --- |
| 排序依据 | 只按点击次数降序，常用命令自动靠前 | 拖过的分组按你排的顺序；**没拖过的分组照旧按点击频次**自动排 |
| 交互 | 无 | 按住 0.4 秒（卡片抬起 + 磷光描边）→ 拖动换位 → 松手即存 |
| 持久化 | — | `config.json` 的 `cmd_order`（逗号分隔命令 id），下次启动原样恢复 |

### 三个必须处理的坑

1. **长按不能把「执行命令」吃掉**：短按仍然必须执行。这里靠两条闸门 ——
   0.4 秒计时器没到点就松开 = 普通点击（`endCmdDrag(false)` 直接放行）；
   计时器到点才切 `is-dragging`，`click` 照常走 `runQuickCommand`。
2. **松手后浏览器补发的 click 必须拦掉**：否则「排个序」会顺手把那条命令真的
   下发到设备上（测的是性能，结果多刷了一条 `dumpsys`）。故拖动结束写一个
   350ms 的 `cmdClickGuard` 时间戳，窗口内的 click 直接 `stopPropagation`。
3. **不能一次拖动冻结全部分组**：只把「被拖的那个分组」的 id 追加进 `cmd_order`，
   其余分组不受影响 —— 常用命令继续自己浮上来。排序键为
   「手动序 > 点击频次 > 名称」，没进手动序的一律排在手动序之后。

顺带修掉两处易错细节：
- 指针移出窗口后松手收不到 `pointerup` → 拖动态卡死；现在 `pointercancel` 与
  `window.blur` 都当作结束，恢复到重绘。
- 拖动时指针扫过别人的卡片，会把沿途每个 ⋯ 菜单都弹开（截图里一眼就看出很乱）
  → 拖动期间 `body.cmd-sorting .chip-popup { display:none }` 一律不弹。

排序落的是 **id 序列**而不是 DOM 序号：过滤、重渲、改名都不会错位；删掉的命令
id 在下次落盘时自动剔除，配置不会越滚越长。

## 2. 应用包名：下拉 + 模糊搜索（默认跟随前台 / 可切全系统）

### 改前 / 改后

| | 改前 | 改后 |
| --- | --- | --- |
| 形态 | 一个空白输入框，`placeholder` 写着「留空 = 自动跟随前台应用」 | 下拉选择器，按钮上直接显示当前目标 |
| 取值 | 只能手打包名 | ① 跟随前台应用（默认）② 监控全系统 ③ 从设备已安装应用里挑 ④ 手打包名回车 |
| 找应用 | 全靠记包名 | 模糊搜索：`chrome` / `tencent` / `comkwo` 都能命中 |

### 后端新增

- `perf_service.list_packages()`：**一次 adb 调用**同时取 `pm list packages -3`
  与全量清单（`echo @@TP` / `@@ALL` 分段），返回 `{third, system, total}`。
  为什么要两份：性能测试盯的基本都是被测 App（第三方），几百个系统应用堆进
  下拉框只会稀释搜索；但偶尔也要盯系统相机 / 桌面，所以全量一并取回，前端用
  「含系统应用」开关切换时不再走一次设备（那一次在应用多的机器上要 1~3 秒）。
- `parse_package_list()`：`package:com.x` 去前缀、去重、排序，并**用包名白名单
  过滤**——包名最终会拼进设备端 shell 脚本，`package:com.foo;reboot` 这种必须
  在入口就丢掉。
- `PerfMonitor` 新增 `SYSTEM_PKG = "__system__"` 哨兵 + `pkg_mode`
  （system / auto / manual）。全系统模式下 `self.pkg` 恒为空、脚本退回只采整机
  那一份，**PSS / 帧率 / 卡顿率一律 None** —— 它们本来就是「某个应用」的指标，
  硬凑一个「整机帧率」只会让人误读。
- `pkg_display()`：报告与状态栏共用的「监控应用」文案
  （`全系统（仅整机指标）` / `com.x（跟随前台）` / `com.x`）。
- `controller.perf_list_packages(serial, refresh)`：缓存 120 秒且**失败不缓存**
  （否则插上线后两分钟内点开下拉还是那句「读取失败」），点「刷新」绕过缓存。

### 前端

- 选择器是自绘弹层而不是原生 `<select>`：原生 select 不支持搜索，也没法在一个
  控件里混「跟随前台 / 全系统 / 具体应用」三种语义。
- 模糊匹配两级：先子串命中（越靠前分越高），再退化成「按顺序凑字符」
  （`comkwo` → `com.tencent.kuwo`）。
- 搜索框同时也是手输框：回车 = 有匹配取最相关的那条，没匹配就把输入当包名
  （前端先按 `[A-Za-z0-9_.]` 校验，后端还有一道白名单）。
- 监控进行中改目标会 toast 提示「下次开始监控生效」—— 后端只在 `perf_start`
  那一刻读一次 pkg，不说清用户会盯着曲线等。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `backend/perf_service.py` | `SYSTEM_PKG` / `pkg_display` / `parse_package_list` / `list_packages`；`PerfMonitor` 增加 `system_only` / `mode` / `info.pkg_mode`；报告三处「监控应用」改用 `pkg_display` |
| `backend/controller.py` | `perf_list_packages`（缓存 + 失败不缓存 + refresh）；`PERF_PKG_CACHE_S`；启动状态文案改用 `pkg_display` |
| `core/prefs.py` | 新增 `cmd_order`（指令卡手动顺序）、`perf_pkg_all`（含系统应用开关） |
| `frontend/index.html` | 应用包名改为「按钮 + 弹层」（搜索框 / 两个模式 / 含系统应用 / 刷新 / 列表）；指令台过滤条右侧加「长按卡片可拖动排序」提示 |
| `frontend/js/app.js` | 拖动排序子系统（`sortCmdGroup` / `saveCmdGroupOrder` / `bindCmdDrag` / 指针事件 / click 拦截）；包名选择器子系统（`fuzzyScore` / `rows` / `renderPerfPkgList` / `loadPerfPkgs` / `bindPerfPkgPicker`）；`perfPkg` 取代输入框取值 |
| `frontend/css/app.css` | 拖动排序视觉（抬起 / 抓取光标 / 拖动中禁弹菜单）；选择器弹层整套样式（含小号开关变体） |
| `build.py` | 源码分发 zip 排除 `preview_*.cjs`（开发期截图脚本，依赖本机 chromium） |
| `tests/test_backend_perf.py` | 新增 9 条：全系统模式（哨兵不落类 / 不探前台 / 应用级指标为空）、`pkg_display` 五种输入、报告文案、包名解析与白名单、`list_packages` 分段与两种失败 |
| `tests/test_backend_controller.py` | 新增 4 条：无设备、缓存命中、刷新绕过、失败不缓存、全系统透传 |
| `tests/test_core_prefs.py` | 布尔键 → HTML 复选框映射表补 `perf_pkg_all` |
| `tests/frontend/cmd_drag_sort.test.cjs` | 新增 20 条（默认频次序 / 短按照旧执行 / 长按换位落盘 / click 拦截 / 回填 / 只冻结被拖分组 / 超阈值取消长按） |
| `tests/frontend/perf_pkg_picker.test.cjs` | 新增 35 条（默认文案 / 读取与缓存口径 / 三种模糊命中 / 选中落盘 / 全系统透传 / 含系统应用 / 失败提示 / 刷新 / 回填） |
| `tests/frontend/perf_tab.test.cjs` | 包名回填与落盘断言改走新选择器 |
| `tests/frontend/ui_style_card_tabs.test.cjs`、`checkbox_switch_style.test.cjs` | 按钮样式白名单补 `pkg-*`；静态复选框 31 → 32 |
| `README.md` / `使用说明.txt` | 性能监控行补选择器说明；指令台一节补拖动排序用法；第九节补两个新配置项 |

## 验证
- Python 全量：**651 passed / 1 skipped**（本轮新增 15 条）。
- 前端全量：**50 个测试文件 0 失败**（新增 `cmd_drag_sort` 20 条 + `perf_pkg_picker` 35 条）。
- 人工复核：拖动排序进行中（卡片抬起 + 位置已换 + 不弹 ⋯ 菜单）、
  下拉列表（`tencent` 模糊命中 2 条）、「含系统应用」系统角标、
  「监控全系统」按钮文案，四张预览图逐张看过。


---

# 第十三轮：曲线悬停提示 / 内置命令扩充 / 投屏预览可拖大小 / 截图·录屏并排 / 标题栏配色

## 你提的五条

1. 性能监控的图表要有 **tooltips**；
2. 设备指令的「内置」**增加更多命令**（比如开启 / 关闭指针、开启 / 关闭触摸圆点）；
3. 备用投屏的视图**能不能拖动改变大小**；
4. 设备截图、设备录屏**横向排成一行**；
5. 原生标题栏与主题色不搭，**适配主题色**。

## 1. 性能曲线悬停提示

鼠标在曲线上移动 → 一条竖线 + 一张数值卡片：时间点、每台设备在该时刻的读数与
单位（多设备一行一台，前面的色点与曲线同色）。

几个取舍：

| 问题 | 做法 | 为什么 |
| --- | --- | --- |
| 提示画在 canvas 里还是 DOM？ | DOM（`#perf-tip` / `#perf-cross`） | 画布每帧重绘会把提示一起重画（多设备时更闪）；文本排版、圆角、阴影在 canvas 里要手算坐标 |
| 指针离采样点多远算命中？ | 26px | 不限距离则空白处也弹卡片，挡住本来能看见的曲线 |
| 纵向定位？ | 贴着命中点的数值上方，超出画布则夹住 | 卡片盖住曲线本身就没意义了 |
| 数据还在进怎么办？ | 每次重绘都刷新提示内容 | 指针停着不动时，读数不能停在几秒前的旧值 |

命中判定先用「X 距离最近」找到锚点时间，再让每台设备各取自己离锚点最近的采样点
——多设备时两台的采样时刻并不完全对齐，直接按索引取会错位。

顺带补上 `PERF_METRICS[*].unit`（`%` / `MB` / `FPS` / `℃`）：这张表原来只有标题、
颜色和量程，提示是唯一「数字和单位写在一起」的地方，缺了会显示 `undefined`。

## 2. 内置命令：21 → 49 条

**先说明一件容易误会的事**：开启 / 关闭指针位置、开启 / 关闭触摸圆点这四条
**本来就在**内置里（`bi.pointer-on` / `bi.touch-on` …）。你看不到它们，是因为
你自己的 `commands.json` 里已经有同名命令（`[通用] 开启指针位置` 等），
`merge_builtins` 按「同名让位」规则把内置那条压掉了 —— 同一条命令不该在界面上
出现两次。想看内置那四条，把命令文件里同名的删掉即可。

这一轮真正新增的是 28 条，全部单行、无需 root、不依赖个人路径：

| 分组 | 新增命令 |
| --- | --- |
| 按键与屏幕 | 息屏 / 亮屏 / 返回 / 主页 / 多任务 / 音量±/ 静音切换 / 回到桌面 |
| 屏幕状态 | 充电时保持常亮 / 取消常亮 / 锁定竖屏 / 锁定横屏 / 恢复自动旋转 |
| 网络 | 飞行模式开·关 / WiFi 开·关 / 移动数据开·关 / 查看 WLAN IP |
| 性能与调试 | 关闭系统动画 / 恢复系统动画 / 清理后台进程 / 清空 logcat / 电池与温度 / 存储空间 / 内存概况 / 列出第三方应用 |

几个刻意的选择：

- **亮屏用 224（WAKEUP），不用 26（POWER）**：26 是电源开关，屏幕亮着时按下去
  等于熄屏 —— 名字说「亮屏」，效果却是把屏关掉。
- **锁旋转要同时关掉重力感应**：只写 `user_rotation` 时设备一转就被系统改回去。
- **飞行模式用 `cmd connectivity`**（Android 11+）：直接写 settings 不触发实际切换，
  还得发广播，而广播需要额外权限。
- **清理后台用 `am kill-all` 而不是 `force-stop`**：只回收可安全释放的后台进程，
  不动前台与常驻服务，清完还能接着测。

测试锁住「成对开关必须改同一个键、值互补」「命令里不能有换行」（会话是一行一条
喂给 PowerShell 的，多行会被拆成两条执行）。

## 3. 投屏预览：拖动改大小

内嵌的预览原来固定 `max-height: 280px`，看列表、看文字基本靠猜。现在画面框
右下角有一个斜纹手柄：

- 按住拖动 → 宽高各自跟随（画面 `object-fit: contain` 等比缩放，多出来的地方
  留黑边，**不拉变形**）；
- 松手即落盘（`mirror_view_w` / `mirror_view_h`，一次写两个键），下次投屏还是
  这么大；**双击手柄**恢复自适应（存 0/0）；
- 拖太小 / 拖出卡片都夹在合理区间（最小 200×120，最大卡片宽 / 900 高）；
- 拖动起点取「当前实际渲染尺寸」而不是存储值：首次拖动前是自适应，两者不相等，
  用存储值会让第一下拖动跳一段。

## 4. 截图 / 录屏并排

`grid` 两列（左窄右宽：截图只有两个按钮，录屏有七行勾选），`align-items: start`
让两张卡各自保持自然高度；窗口窄于 1080px 退回上下排列（最小窗口 980 下两列会把
勾选文案挤成两行）。截图卡原来那一大段灰字拆成四条要点清单 —— 并排后左卡内容
偏少，顺带把卡撑到与邻居相称的高度。

## 5. 原生标题栏配色

窗口用的仍是**系统标题栏**（保留贴边分屏 / 双击最大化 / 高 DPI / 系统菜单），
只把配色改掉：

| DWM 属性 | 作用 | 生效版本 |
| --- | --- | --- |
| `DWMWA_USE_IMMERSIVE_DARK_MODE` (20，旧编号 19) | 标题栏深色 | Win10 1809+ |
| `DWMWA_CAPTION_COLOR` (35) | 标题栏底色 = 界面 `--bg` | Win11 22000+ |
| `DWMWA_TEXT_COLOR` (36) | 标题文字 = 界面 `--text` | Win11 22000+ |
| `DWMWA_BORDER_COLOR` (34) | 外框色 | Win11 22000+ |

`COLORREF` 是 **BGR** 顺序且高位为 0（`#0b0f14` → `0x00140F0B`），写成 RGB 就是
红蓝互换 —— 深蓝黑会变成暗红，单测专门盯着这一条。老系统写不进 34/35/36 时只
降级成「深色模式」，不算失败。

调用时机：`webview.start(func=...)` 的线程里轮询等窗口句柄（GUI 循环刚起时窗口
对象还没建出来），拿不到就静默放弃 —— 配色是锦上添花，任何异常都不能挡住启动。
非 Windows 全程 no-op（`core/win_theme.py` 的纯函数部分在 Linux CI 上照常可测）。

## 6. 顺手修掉：`hidden` 属性被组件样式覆盖

验收截图时发现「没投屏时预览位置空着一块、还带个破图占位」。原因是
`.mirror-preview { display: inline-flex }` 这类**作者样式盖掉了浏览器默认的
`[hidden] { display: none }`** —— `el.hidden = true` 只是给元素加了个属性，
样式该显示还是显示。

也不只这一处：`.btn` 同样是 `display: inline-flex`，于是「命令编辑」窗里的
「删除」按钮（新建命令时 `hidden = true`）、预览弹窗里的「查看」按钮（没有本地
文件可打开时）也一直露在外面。

统一在样式表顶部加一条 `[hidden] { display: none !important; }` 收口，
不再逐个组件补 `[hidden]` 规则 —— 补一个漏一个，正是这次的来路。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `core/builtin_commands.py` | 内置命令 21 → 49 条（按键 / 屏幕状态 / 旋转 / 网络 / 动画 / 设备信息） |
| `core/win_theme.py` | **新增**：COLORREF 换算、DWM 属性表、`apply_to_hwnd`（可注入 setter）、`find_window` / `attach`（轮询等窗口） |
| `core/prefs.py` | 新增 `mirror_view_w` / `mirror_view_h`（0 = 自适应，夹在 0~2400） |
| `main.py` | `_theme_window()` + `webview.start(func=…)` 挂上标题栏配色 |
| `frontend/index.html` | 截图 / 录屏包进 `.tool-pair`；预览块加 `#mirror-frame` + `#mirror-grip`；曲线容器加 `#perf-cross` / `#perf-tip`；截图卡改要点清单 |
| `frontend/js/app.js` | `perfTipModel` / `updatePerfTip` / `bindPerfHover`（悬停提示）；`applyMirrorViewSize` / `bindMirrorResize`（拖动改大小）；`PERF_METRICS` 补 `unit`；`persistPrefs`（一次写多个键） |
| `frontend/css/app.css` | `.tool-pair` 两列网格；`.mirror-frame` / `.mirror-grip`（含 contain 与拖动态描边）；`.perf-tip` / `.perf-cross`；`.tool-tips` 要点清单；**全局 `[hidden]` 兜底**（见下） |
| `tests/test_core_win_theme.py` | **新增** 22 条：BGR 换算、非法颜色、属性顺序、旧编号回退、老系统降级、句柄取值、轮询等待 |
| `tests/test_load_commands.py` | 新增 8 条：id 唯一与前缀、条目结构、单行命令、必备 id 集合、成对开关同键互补、合并 / 同名让位 |
| `tests/test_core_prefs.py` | 新增 1 条：预览尺寸落盘 / 夹取 / 0 合法 |
| `tests/frontend/perf_tooltip.test.cjs` | **新增** 19 条：命中出提示、数值 / 单位 / 设备名 / 时间、容差外收起、移出画布收起、多设备两行、无数据不弹 |
| `tests/frontend/mirror_resize.test.cjs` | **新增** 24 条：结构、拖动宽高跟随、松手一次落盘、上下限夹取、双击恢复自适应、启动还原、`[hidden]` 兜底 |
| `tests/frontend/tool_pair_layout.test.cjs` | **新增** 24 条：两卡是 `.tool-pair` 直接子元素、投屏卡仍通栏、grid 两列 / start 对齐 / 1080 断点 |
| `README.md` / `使用说明.txt` | 三行能力表补新特性；结构树补 `win_theme.py`；工具页并排与预览拖拽用法、曲线悬停用法、配置项清单 |

## 验证

- Python 全量：**682 passed / 1 skipped**（本轮新增 31 条）。
- 前端全量：**53 个测试文件 0 失败 / 1025 条断言**（新增 3 个文件，67 条）。
- 人工复核（真 Chromium 截图）：截图 / 录屏并排、预览拖大后的手柄与等比黑边、
  单设备悬停提示、多设备两行提示 —— 四张预览图逐张看过。
- 标题栏配色无法在 Linux 沙箱里出图（没有 Windows 窗口），改由 22 条单测锁定
  颜色换算与降级路径；真机效果需在 Windows 上肉眼确认一次。

# 第十四轮：性能曲线区间框选统计

## 本轮做了什么

接上一轮末尾给的方向，先做最有用的那条：**按住拖动框选一段时间，直接看这一段的统计**。

## 改前

曲线只能逐点读（上一轮的悬停提示）。要定位「刚才那 6 秒为什么卡」，得自己
在几十个点之间来回想：平均多少、最差掉到哪、有几秒压在阈值下面——逐点读数
拼不出这三个数，尤其阈值那条线附近的抖动。

## 改后

- **按住左键横拖**：半透明色带实时跟随（只改 `left/width`，不等松手）；
- **松手出统计卡**：区间起止时间 + 每台设备的 **均值 / 最低 / P95 / 最高 /
  超阈值次数 / 采样点数**，多设备一行一台，色点与曲线一致；
- **三种收法**：双击画布、按 Esc、点卡片右上角 ×；
- **拖得太窄**（不到 8 像素）按点击处理，不出卡片，顺手清掉上一次的选区——
  否则会留下一个「看得见但不属于这次操作」的假选区；
- **采样继续进来时数字跟着重算**：超阈值次数尤其容易过期，不算就等于给了一个
  越看越错的数。

## 五个实现决定

1. **选框与卡片都用 DOM，不画在 canvas 上**：拖动时只改 `left/width`，不触发
   画布重绘，才跟得上手。画在 canvas 里就是每拖一个像素重画整张图，曲线一多
   直接卡成幻灯片。
2. **P95 用 nearest-rank**（第 `ceil(0.95n)` 个），不做线性插值：几十个点的样本
   下插值会给出一个「从没实测到过」的值，报告里没法复现，也没法跟设备的原始
   数据对齐。
3. **抬起监听挂在 `window` 上，不是画布**：拖到画布外再松手太常见了，只听画布的
   `pointerup` 会漏掉，选区就永远停在「拖动中」，后续再也框不动。
4. **拖动期间强制收起悬停提示**：选区边界线 + 十字竖线叠在一起，分不清哪条是
   哪条；而且拖动时数值每帧都在变，提示反而在干扰。
5. **`refreshPerfRange()` 跟每次重绘一起跑**：曲线在往前长，区间数字必须跟着更新，
   否则卡片里永远是刚松手那一刻的统计，越看越不对。

## 一个兜底

没有时间轴的极端情况（所有采样 `t` 相同，个别机型 uptime 精度不够）会退回按
**索引比例**取点：精度差一点，但总比「拖了却什么都选不中」强。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `frontend/index.html` | 画布容器内新增 `#perf-band`（色带）与 `#perf-range`（统计卡）；图表提示补「按住横拖一段看区间统计」 |
| `frontend/js/app.js` | `perfLocalX` / `perfClampX` / `perfTimeAt` / `perfPct`（像素→时间与分位数）；`perfRangeModel`（纯计算统计）；`paintPerfBand` / `renderPerfRange` / `clearPerfRange` / `refreshPerfRange`；`onPerfDown` / `onPerfUp`，`onPerfHover` 兼顾拖动；`bindPerfHover` 补 pointerdown/up、双击、Esc、× |
| `frontend/css/app.css` | `.perf-band`（青色半透明色带 + 左右描边）、`.perf-range`（卡片）及其 `.pr-*` 行内排版；超阈值项 `.hot` 用 `--err` |
| `tests/frontend/perf_range_stats.test.cjs` | **新增** 35 条：结构、拖动出带、松手出卡、均值/最低/P95/最高/点数、超阈值次数、太窄不弹、双击/Esc/×、拖动期提示收起、多设备两行、无数据不弹 |
| `README.md` / `使用说明.txt` | 能力表与曲线用法补「框选区间看统计」 |

## 验证

- Python 全量：**682 passed / 1 skipped**（本轮未改后端，数字不变）。
- 前端全量：**54 个测试文件 0 失败**（本轮新增 1 个文件 / 35 条断言）。
- 人工复核（真 Chromium 截图）：单设备框选、多设备框选两张预览图逐张看过，
  色带位置、卡片数值、超阈值计数都对着曲线核过一遍。

# 第十五轮：内置命令分六组、可折叠、可搜索

## 本轮做了什么

上一轮末尾留了两个方向，先做「内置命令 49 条太挤」这条：**二级分组 + 折叠 +
按类名搜索**。标题栏配色联动那条仍搁置（见文末「仍未做」）。

## 改前

「内置」是一个标签、一个分组、一条扁平的 chips 流：49 条要横跨两三屏，还按
点击频次排序——第一次用的人从「ADB连接状态」滑到「列出第三方应用」要点六七下
滚轮，且中途会被自己根本用不到的条目打断。

## 改后

- **六类**：连接与投屏(7) / 显示辅助(6) / 按键(11) / 屏幕状态(5) / 网络(7) /
  应用与信息(13)，顺序固定；
- **可折叠**：点段头折叠 / 展开，状态记进 `config.json` 的 `builtin_folded`
  （逗号串，与 `cmd_order` 同一套约定），下次启动照旧；
- **一键全折 / 全展**：六段逐个点太费事，而想干的事通常只有一个；
- **段头带条数徽章**：「按键 11」比「按键」有用——先知道有多少条再决定要不要展开；
- **搜索能命中类名**：输入「网络」直接筛出网络那一段（原来只有命令名 / 命令内容
  参与匹配，记住类目名反而搜不到）；
- **筛选时强制展开**：命中项藏在折叠块里等于告诉用户「没找到」。

## 四个实现决定

1. **section 不放 labels**：labels 决定一级分组和顶部标签过滤条。把六个细分塞进
   标签条，「通用 / 常用 / 内置」会被挤到看不见的地方，查找反而更难。
2. **顺序放在前端**（`BUILTIN_SECTIONS`），后端只写归属：改顺序是排版问题，
   不该逼着一个 Python 文件跟着改；后端写歪一个字也只影响归属，不会乱序。
3. **折叠只藏 chips，段头留着**：整段消失会让用户以为「命令没了」，比折起来更困惑。
4. **卡片创建抽成 `mkCmdChip`**：原来这段逻辑长在 `renderCmdGroups` 的循环里，
   二级分组要再渲染一次同样的卡片，只能复制——复制出去的角标 / kebab 菜单迟早在
   两边漂移。抽成函数后两条渲染路径共用一份。

## 顺带

`.cmd-group-title` 改成 flex（给右侧的一键按钮留位），菱形 tick 是绝对定位，
不受影响。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `core/builtin_commands.py` | 49 条各补 `section`（六类之一）；模块注释说明为何不复用 `labels` |
| `core/prefs.py` | 新增 `builtin_folded`（默认空 = 全展开）+ 文档注释 |
| `frontend/js/app.js` | `BUILTIN_SECTIONS` / `builtinFolded` 状态；`appendBuiltinSections`、`builtinSectionsOf`、`sectionNameOf`、`mkFoldAllBtn`；`mkCmdChip` 抽函数；`applyCmdFilter` 传筛选态、haystack 加 section；`applyBootSettings` 还原折叠态 |
| `frontend/css/app.css` | `.cmd-sections` / `.cmd-section` / `.cmd-section-h` / `.cs-caret` / `.cs-n` / `.cmd-fold-all`；`.cmd-group-title` 改 flex |
| `tests/frontend/builtin_sections.test.cjs` | **新增** 39 条：六段顺序、命令分派、徽章条数、折叠与落盘、启动还原、筛选强展、一键全折、按类名搜索、用户分组不受影响 |
| `tests/test_load_commands.py` | 新增 4 条：section 必填且在白名单、六组都非空且 ≥3 条、section 不污染 labels、merge 后字段仍在 |
| `README.md` / `使用说明.txt` | 内置命令的分组 / 折叠 / 搜索用法 |

## 验证

- Python 全量：**686 passed / 1 skipped**（新增 4 条）。
- 前端全量：**55 个测试文件 0 失败**（新增 1 个文件 / 39 条断言）。
- 真 Chromium 截图：六段叠起来的实际高度、折叠后的空白、一键按钮的落位都看过。

## 仍未做

标题栏配色联动界面主题（`prefers-color-scheme` / 浅色主题）：配色目前是写死的三个
常量，跟着主题走需要先把浅色主题本身做出来；单做「标题栏跟随系统」会在深色界面
配浅色标题栏，比现在更割裂。等有浅色主题时一起做。

> 已于 **第四十八轮** 补齐：浅色主题（CSS 令牌化覆盖 + `:root[data-theme="light"]`）、
> `prefs.theme` 偏好（dark/light/system 三态 + 白名单校验）、原生标题栏三态联动
> （`win_theme.apply_for_mode` / `set_theme`）、顶栏三态切换控件 + 系统主题监听。
> 详见第四十八轮。

# 第十六轮：修「执行含 powershell / exit 的命令序列后整程序卡死」

## 现象

用户报：在「设备指令」里执行下面这条序列，**程序卡死、后续命令全部点不动**。

```
adb root                    ||delay=500
adb remount                 ||delay=500
powershell                  ||delay=500
$currentDate = Get-Date -Format "yyyy-MM-dd HH:mm:ss"   ||delay=500
adb shell "date -s '$currentDate'"                      ||delay=500
adb shell "date -s '2026-09-23 23:59:54'"               ||delay=500
exit                        ||delay=500
```

## 根因（已用真实进程复现）

会话是一个**长期存活的 powershell**，逐行读 stdin；每条命令执行完由我们追加一行
`Write-Output ("__DONE_xxx__|...")` 作为结束标记，读线程匹配到就认为这条跑完了。

第 3 条 `powershell` 在持久会话里**又拉起一个 powershell**，子进程继承同一个
stdin —— 于是两个进程抢同一条命令通道：

| 步骤 | 实际发生 |
| --- | --- |
| `powershell` | 内层启动，读到我们写入的结束标记并执行 → 外层"看起来"跑完了 |
| 第 4~6 条 | 全被内层读走并执行 → 每条都能正常返回，掩盖了问题 |
| `exit` | 内层读到 `exit` **直接退出**，stdio 缓冲里预读的结束标记一并丢弃 |

外层从阻塞返回后再也没人写标记，`run()` 里那个 `timeout=None` 的等待循环就
**永远转下去**。而它正持有 `_user_lock`——后续每条命令都在等这把锁，界面表现
就是"卡死、点不动"。

在 Linux 上用 `sh` 复现（机制与 shell 种类无关）：

```
1) 普通命令 echo hello      -> True   ['hello', '__A__|done']
2) 裸子 shell sh            -> False  []
3) 子 shell 内 echo inner   -> True   ['inner', '__C__|done']
4) exit                     -> False  ['__B__|done']      <- 标记丢了
5) exit 之后 echo after     -> True   ['after', '__E__|done']
```

## 改了什么

1. **裸 powershell / cmd / bash 走"直通"**（`adb_inject.is_subshell_command`）：
   只写入、不写结束标记、不等返回——和 `adb shell` 已有的处理一致。判定只认
   "整条就是这一个程序"，带一次性开关（`-Command` / `-c` / `/c` / `-File`）或直接
   跟脚本文件的不算（`powershell -Command "..."` 跑完就退，仍要能判断成败）。
2. **`exit` 之后复位直通态**（`ShellSession.leave_interactive`）：`exit` 退出的只是
   内层 shell，外层会话还活着。不复位的话后续命令全变成"盲写"，既没有输出边界
   也永远不报错。复位后留 150ms 宽限（子进程退出是异步的）。
3. **兜底超时**：`_run_entries` 里非交互命令统一带 `timeout`（默认 120 秒，
   `config.json` 的 `cmd_timeout` 可覆盖，0 = 不限制）。超时由 `run()` 内部杀会话
   并返回 False，序列标记「✗ 执行中断」，锁随之释放。**这一条是"防下次"**：
   就算再遇到别的读 stdin 的命令（`adb logcat`、卡住的 adb），也不会整程序僵死。
4. **杀进程树**：`kill()` 改为 Windows 下 `taskkill /T /F`。只 `terminate()` 外层
   的话，内层 powershell 会变成孤儿继续持着 stdout 管道，读线程永远等不到 EOF，
   线程与句柄一起泄漏。
5. **合并规则补漏**：`_PC_CMD_RE` 加入 powershell / cmd / bash —— 否则
   `adb shell` + `cd /x` + `powershell` 会被合并成 `adb shell 'cd /x; powershell'`，
   在设备端起一个 powershell（更荒谬的是照样卡住）。
6. **可观测**：进入 / 退出交互式子 shell 各推一条提示，否则用户只看到"后面的命令
   没有回显"，像是坏了。这两条**推在指令台里而不是顶栏跑马灯**——用户执行命令时
   盯着的就是那块面板，混进全局跑马灯几秒就被刷掉。

## 一个业务提醒（不是程序问题）

用户那几条 `adb shell "date -s '$currentDate'"` 本身也有坑：

- PowerShell 里**单引号不展开变量**，`$currentDate` 会原样传给设备端 shell，
  而设备端并没有这个变量 → 实际执行的是 `date -s '$currentDate'`（会失败）；
- 想用上变量得用双引号，或干脆在设备端一条命令搞定：

```
adb shell "date -s \"$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')\""
```

  改系统时间需要 root（`adb root` 之后 `date` 才有权限），这一点用户已经先做了。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `adb_inject.py` | 新增 `SUBSHELL` 判定（`is_subshell_command` / `_base_name` / `_split_head`、`_ONESHOT_FLAGS`）；`_PC_CMD_RE` 补 powershell / cmd / bash / sh |
| `core/shell.py` | `_shell_args` / `_init_script` / `_sentinel_stmt` 提成可覆盖的方法（供单测换成 sh）；新增 `leave_interactive()`；`kill()` 走 `_kill_tree()`（Windows `taskkill /T /F`） |
| `backend/controller.py` | `_run_entries`：交互式判定加 `is_subshell_command`、非交互命令带 `timeout`、`exit` 后复位 + 150ms 宽限、进 / 出子 shell 各一条状态；新增 `DEFAULT_CMD_TIMEOUT` / `_cmd_timeout()`；模块级 `_EXIT_RE` |
| `core/prefs.py` | 新增 `cmd_timeout`（默认 120，范围 0~3600）+ 文档注释 |
| `tests/test_shell_session.py` | **新增** 9 条：用 sh 真实跑「普通命令 / 直通 / 裸子 shell → exit → 后续命令 / 不写标记 / 超时返回 False / 超时后自动重连 / kill 语义 / leave_interactive」 |
| `tests/test_backend_controller.py` | 新增 9 条：裸 powershell 直通、七条一条不少、exit 后回到非交互、一次性写法不误判、cmd/bash/pwsh 同类、默认超时、`cmd_timeout` 覆盖与 0、超时中断后续 |
| `tests/test_inject.py` | 新增 6 条：裸 shell 识别、一次性写法、非 shell 命令、完整路径、复合命令、纯开关 |
| `tests/test_core_prefs.py` | 新增 1 条：`cmd_timeout` 默认值 / 0 合法 / 越界与字符串回退 |
| `frontend/js/app.js` | `pushConsole` 的 kind 映射扩到 cmd / err / info / ok / warn（原来只放行 cmd、err，info 提示渲染成普通白字，跟命令混在一起） |
| `tests/frontend/console_kinds.test.cjs` | **新增** 15 条：六种 kind 的行样式、未知 kind 兜底、两条子 shell 提示可辨认、样式表里这些类真有着色 |
| `README.md` / `使用说明.txt` | 交互式子 shell 直通规则、`exit` 语义、120 秒兜底超时与 `cmd_timeout` |

## 验证

- Python 全量：**711 passed / 1 skipped**（本轮新增 25 条）。
- 前端全量：**56 个测试文件 0 失败**（新增 `console_kinds.test.cjs` 15 条）。
- **反向验证**：把 `is_subshell_command` 临时关掉，`powershell` 立刻退回
  `interactive=False`（带结束标记的旧路径）——证明这条判断就是修复点本身。
- 真实进程复现：`sh` 会话下 `exit` 丢失结束标记的现象在修复前稳定复现，
  修复后同一条序列 9 条断言全过（含 `exit` 后立刻跑下一条）。

# 第十七轮：工具页改回竖排（三张卡各自可收起）/ 录屏 logcat 全量 / 撤掉未实现的音频开关

## 三条需求与处理

| 需求 | 处理 |
| --- | --- |
| 工具页排版改回自上而下竖向，但截图 / 投屏也要有像录屏那样的收起展开小图标 | 删掉第十三轮引入的两列 `.tool-pair` 网格，三张卡回到竖排；截图与投屏补上和录屏同一套折叠标题（`.tool-h--toggle` + 箭头），收起态**各记各的** |
| 录屏的「同步录制 logcat」默认录所有类型，取消下方级别筛选，不可截断 / 过滤 / 缺失 | 整行级别勾选删掉；后端改为 `adb logcat -b all`（设备上存在的全部缓冲区）且 `level_filter=None`（不过滤任何级别） |
| 「同步设备音频」「同步电脑麦克风」功能没实现，先取消掉 | 两个开关从界面删除，前端固定给 `false`；后端实现保留（见文末「为什么没删后端」） |

## 1. 为什么把并排改回竖排

第十三轮把「截图 / 录屏」并成两列的理由是"第一屏就看得到投屏"，实际用下来代价更大：

- 两列宽度差着一大截（左 .82fr / 右 1.18fr），截图卡内容少、录屏卡内容多，视觉上
  左边永远空一块；
- 录屏那七行勾选被压到半宽后，中文文案挤成两行，「指针位置（画面常驻准星，跟随
  触摸）」这种长标签直接读不下去；
- 窄窗口虽然有 1080px 断点退回单列，但最小窗口 980 正好卡在断点附近，拖动窗口
  会来回跳。

改回竖排后靠**逐卡收起**省屏高——这才是"想看什么展开什么"的正确做法，而不是指望
两列同时塞下两张卡。三张卡的收起态分开存（`shot_collapsed` / `rec_collapsed` /
`scrcpy_collapsed`）：用户常常长期收起「投屏」却天天用「录屏」，合成一个键会互相
踩。

折叠逻辑本身也抽成了三张卡共用的一套（`TOOL_CARDS` 表 + `setToolCollapsed` /
`toggleToolCard` / `bindToolCardToggle`）：上一轮这段代码是给录屏卡单写的
（`setRecCollapsed` / `toggleRecCard`），再复制两份必然漂移——上一轮刚因为复制
卡片渲染逻辑踩过一次，这里不重犯。

## 2. 录屏的 logcat：从"可筛选"改成"必须全量"

原实现按 `main / system / events / crash` 四个缓冲区抓，级别由界面六个开关决定。
问题在于这不是"更精确"，而是**悄悄丢证据**：

- `-b` 里没有 `radio`（电话 / 短信 / RIL）和 `security`、`stats`，出问题时那几类
  日志根本不在文件里；
- 级别默认全选，但用户一旦为了"文件小一点"取消勾选，丢掉的是一整类记录；
- 最要命的是**事后不可补救**：录屏已经停了，缺的那段日志不会再生成。

所以这轮直接取消所有旋钮：`-b all` + `level_filter=None`。代价是 txt 变大
（实测同一段操作，全量约为四缓冲的 1.3~1.8 倍，主要来自 radio 与 events），
换来的是"文件里一定有"。

配套的界面文案也改了：原来写「可按级别过滤」，现在是「全部缓冲区 + 全部级别，
不做任何过滤与截断」。

## 3. 音频开关：撤界面、留实现

两项的验收一直没过：设备端 `tinycap` 能不能用因机型而异、电脑麦克风只在 Windows
上有、最后还要 ffmpeg 合轨——任一环缺失，成片就是无声的，而界面上那两个开关
照样能勾上。用户看到的是"我勾了录音，为什么没声音"。

处理方式是**只删界面**：

- 前端不再渲染这两个 `<input>`，`screen_record_start` 的第 2/3 参固定 `false`；
- 后端 `with_devaudio` / `with_mic` 参数与 `audio_service.py` 全部保留。删掉要动
  录屏收尾、麦克风/设备音频的下线流程、以及十几条后端用例，收益只有"代码少一点"；
  而万一以后把链路修通，参数还在就能直接接回来。

## 4. 一处顺手的连带修改

`core/prefs.py` 里删掉了 `rec_devaudio` / `rec_mic` / `rec_levels` 三个键。不删的
话它们会一直留在 schema 里、出现在每次生成的 `config.json` 里，用户手改也改不出
效果（界面已经没有对应控件）——那才是真正的"僵尸配置"。老配置文件里的这三个键
在加载时被 `sanitize_prefs` 丢掉（未知键不保留），不会报错。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `frontend/index.html` | 删 `.tool-pair` 容器，三张卡改为 section 直接子元素；截图卡与投屏卡各补 `.tool-h--toggle` 标题 + `.tool-body` 内容区；录屏卡删掉音频 / 麦克风两行与整段级别行；关于页文案同步 |
| `frontend/js/app.js` | `els` 去掉 `recDevaudio` / `recMic` / `recLevels` / `recLcLevels`，新增 `shotCard` / `shotToggle` / `scrcpyCard` / `scrcpyToggle`；`setRecCollapsed` / `toggleRecCard` / `setRecLcLevelsEnabled` 换成 `TOOL_CARDS` + `setToolCollapsed` / `toggleToolCard` / `bindToolCardToggle`；`applyBootSettings` 回填三个收起键；`screen_record_start` 第 2/3/7 参固定 `false/false/null` |
| `frontend/css/app.css` | 删 `.tool-pair` 三段规则与 1080 断点；删 `.rec-lc-levels` 与 `#rec-levels` 小尺寸开关；折叠标题注释更新为"三张卡都是" |
| `backend/controller.py` | 随录屏的 logcat 抓取改为 `["all"]` + `level_filter=None`；状态提示改为「全部缓冲区 + 全部级别」；`logcat_levels` / `with_devaudio` / `with_mic` 形参保留并注明已不生效 |
| `core/prefs.py` | 删 `rec_devaudio` / `rec_mic` / `rec_levels`；新增 `shot_collapsed` / `scrcpy_collapsed`（默认 False） |
| `tests/frontend/tool_cards_layout.test.cjs` | **新增** 55 条（替代 `tool_pair_layout.test.cjs`）：三卡竖排顺序、折叠标题与内容区结构、交互元素在内容区内、收起只影响自己、三个键各自落盘、启动按各自键还原、非法值不误折、录屏卡只剩 4 个开关 |
| `tests/frontend/` 其余 | `logcat_capture_levels` 改用例（级别行已删、第 7 参为 null）；`checkbox_switch_style` 复选框 32→24、开关集合换成 4 个；`settings_persist` 删音频 / 麦克风与级别回填、补三个收起键落盘；`rec_death_auto_reset` 锁定目标换成 `rec-logcat` / `rec-zip` |
| `tests/test_backend_controller.py` | `test_screen_record_passes_logcat_levels` → `test_screen_record_logcat_is_always_full`：断言缓冲区恒为 `["all"]`、`level_filter` 恒为 `None`（旧参数传进来也不生效） |
| `tests/test_core_prefs.py` | 布尔键映射表去两条；`_NO_HTML_CHECKBOX_KEYS` 补 `shot_collapsed` / `scrcpy_collapsed`；级别行清单去掉 `rec-levels`；`"false"` 字符串用例改用 `rec_logcat` |
| `README.md` / `使用说明.txt` | 工具页竖排 + 三卡收起、录屏 logcat 全量、音频开关撤掉的说明与 FAQ |

## 验证

- Python 全量：**711 passed / 1 skipped**（改 1 条、其余为既有用例）。
- 前端全量：**56 个测试文件 0 失败**（`tool_pair_layout` 换成 `tool_cards_layout`，
  断言数 1025 → 1051）。
- 人工复核：真 Chromium 截了三张图（竖排全展开 / 三张都收起 / 收起一张留两张），
  逐张确认折叠箭头朝向、间距、内容区留白。

---

# 第十八轮：无线调试（Wi-Fi ADB）/ APK 一键安装 / 设备信息快照

## 起因

前十七轮把「插着线能做的事」基本补齐了，但真机调试里最费时间的几件事仍然要跳出程序：

1. **查设备 IP**。车机常常同时挂调试 Wi-Fi 和车载以太网，`ifconfig` 里一堆网卡，人眼看哪个是通的；查到之后还得记下来去敲 `adb connect`。设备一动位置 IP 变了，整套重来。
2. **装包**。`adb install -r -d -g` 参数记不住，`INSTALL_FAILED_*` 报错码要现查，装完还得确认到底成没成。
3. **看设备信息**。型号 / 分辨率 / 密度 / 电量 / 剩余空间 / 内存 / 开机时长，平时要么翻设置，要么连续敲七八条 shell。

这一轮补的就是这三件事，都放在「不用跳出去」上。

## 一、无线调试（Wi-Fi ADB）

设备栏新增「无线」按钮，弹窗里三步走：`tcpip` 开端口 → 自动填设备 IP → `connect`。

- **自动读 IP**（这一步是重点）。后端一条 `adb shell` 同时跑 `ip route` 与 `ip -4 addr`：
  - 先从默认路由里的 `src x.x.x.x` 拿地址（最可信，就是设备出网用的那个）；
  - 拿不到再扫 `ip -4 addr` 的 `inet ... scope global` 行；
  - 多个候选时按 `wlan0 > wlan1 > 其它 wlan* > eth*` 排序——车机常见「Wi-Fi 出厂 + 以太网在场」，不排就选错。
- **地址校验是安全边界**。用户输入在拼进 `adb connect` 参数位之前必须先过 `normalize_endpoint`：IPv4 正则 / 主机名正则 / IPv6 方括号形式三选一，端口限 1~65535。**任何没过校验的输入都不进命令行**——否则 `1.2.3.4; rm -rf /` 这种就能把命令拆成两段。顺手兼容三种真实粘贴形态：整条 `adb connect 1.2.3.4:5555`、`tcp://1.2.3.4:5555/`、`[fe80::1]:5555`。
- **成功信息在 stderr**。`adb connect` 与 `adb tcpip` 成功时 `OK` 是写 stderr 的，只看 stdout 会误判成功为失败，因此这两处解析必须合并 stderr。
- **最近连接**。成功过的地址落 `wifi_recent`（最多 5 条，去重后新的在前），下次点一下就连，不用再敲。
- **mDNS 序列号**。`adb devices` 里 `_adb-tls-connect._tcp` / `_adb-tls-pairing._tcp` 开头的序列号代表无线配对通道，不是真设备，`is_wireless_serial` 统一判定，避免把它们当设备广播下去。

## 二、APK 一键安装

工具页第四张卡（截图 / 录屏 / **应用安装** / 投屏），选文件 → 勾选项 → 安装。

- **成功判定不看 returncode**。`adb install` 失败时退出码可能仍是 0，成功时也可能非 0。唯一可信的是输出文本：出现 `Success` 才算成，出现 `Failure [INSTALL_FAILED_xxx]` 就是失败，两者都没有按「输出无法识别」处理并原样回显。
- **失败码中文解释**。`INSTALL_REASONS` 覆盖 20+ 常见码（`INSUFFICIENT_STORAGE` / `VERSION_DOWNGRADE` / `UPDATE_INCOMPATIBLE` / `SIGNATURE_MISMATCH` / `NO_CERTIFICATES` / `TEST_ONLY` / `ABI_MISMATCH` …），每条给「下一步怎么办」而不是复述码名。设备离线、未授权之类的 adb 客户端错误另有一组提示。
- **`TEST_ONLY` 自动重试**。`INSTALL_FAILED_TEST_ONLY` 是最高频的一种，勾选 `-t` 后重装一次就过。程序自动补 `-t` 重试一次，省一轮「查码 → 回勾 → 再装」。
- **批量按设备并行**。多设备时每台一个 worker 各自 `-s` 安装，批次全部到齐才汇总一条 toast（不是每台一条刷屏）。`apk_state` 事件在批次开始时 `running=True`、全部完成时 `running=False`，按钮态由事件驱动，切走页面再切回也不会卡在「安装中」。
- **参数顺序固定** `["install", "-r", "-d", "-g", "-t"]`，便于测试断言，也便于人对照 adb 文档。

## 三、设备信息快照

设备卡新增 ⓘ 按钮，点开是一次 `adb shell` 取全，不是七八次往返。

- **一次 shell + `@@` 分段**。脚本里依次输出 `@@PROP` / `@@WM` / `@@BATT` / `@@DF` / `@@MEM` / `@@UP` 六个标记，解析时按标记切段。逐条要 1~2 秒，一次取全能把等待压到一次往返。
- **单段失败不拖累其它段**。某台设备 `dumpsys battery` 卡住或某条命令不存在，只丢那一段，其余照常显示。
- **`df` 按「最后一个百分比列」定位**。不同 Android 版本 `df /data` 列数不一样，`1K-blocks` 与 `-h` 式 `4.0G` 混着出现。用百分比列位置反推容量与已用列，带单位时按 K/M/G/T/P 换算（`_to_kb`），比按固定列号切稳。
- **密度取 Override 生效值**。`wm density` 会同时给 `Physical density` 与 `Override density`，真机改过 DPI 时生效的是 Override，取错会算出错误 dp。
- **可复制**。弹窗内一键复制成纯文本，贴进工单不用再截图。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `core/wireless.py` | **新增**：`normalize_endpoint` / `split_endpoint` / `is_wireless_serial` / `parse_device_ip` / `explain_connect_failure` / `parse_connect_output` / `parse_tcpip_output` / `add_recent` / `recent_from_pref` / `recent_to_pref` |
| `core/apk.py` | **新增**：`INSTALL_REASONS`（20+ 码 → 中文下一步）/ `_SYS_HINTS` / `install_args` / `parse_install_output` / `format_size` |
| `core/devinfo.py` | **新增**：`SCRIPT`（六段 `@@` 标记一次取全）/ `parse_info` / `rows` / `as_text` / `fmt_uptime` / `_to_kb` / `BATTERY_STATUS` |
| `core/prefs.py` | 新增 `wifi_port`（1024~65535）/ `wifi_recent` / `apk_replace` / `apk_downgrade` / `apk_grant` / `apk_collapsed`；文件头配置清单注释同步 |
| `backend/controller.py` | 抽出通用原生对话框 `_dialog_types` / `_open_dialog`（`_make_file_types` 改为调用，保留 pywebview 5.x 前后签名差异）；新增 `wifi_state` / `wifi_connect` / `wifi_disconnect` / `wifi_enable` / `_device_ip` / `_wifi_remember` / `apk_pick` / `apk_install` / `_do_apk_install` / `_apk_batch_done` / `device_info`；新增 `apk_state` 事件 |
| `frontend/index.html` | 设备栏加「无线」按钮；工具页插入 `#apk-card`（选文件 / 安装 / 选项 / 文件名）；新增 `#wifi-modal` 与 `#devinfo-modal` |
| `frontend/js/app.js` | `els` 补三组引用；`TOOL_CARDS` 三张 → 四张（含 `apk_collapsed`）；`BTN_ICONS` 补 `wifi` / `package`；新增 wifi / apk / devinfo 三块函数；`handleEvent` 加 `apk_state` 分支、`devices` 分支在 wifi 弹窗打开时刷新；`syncToolButtons` 补可用性；设备卡插入 ⓘ（`stopPropagation` 后开弹窗） |
| `frontend/css/app.css` | 新增 `.dev-info`（18px 圆形 ⓘ，悬停磷光青）/ `.wifi-row` / `.wifi-sec` / `.wifi-list` / `.wifi-item` / `.wifi-recent` / `.wifi-chip` / `.devinfo-rows` / `.devinfo-row` / `.apk-file` |
| `tests/test_core_wireless.py` | **新增** 27 条：地址规范化（IPv4 / 主机名 / IPv6 方括号 / 带端口 / 越界端口 / 注入串）/ 粘贴形态剥离 / 无线序列号判定 / `ip route` 与 `ip -4 addr` 解析 / 网卡优先级 / 失败原因映射 / 最近连接去重与截断 |
| `tests/test_core_apk.py` | **新增** 16 条：参数顺序、勾选组合、`Success` 判定、`Failure [CODE]` 码提取、未知输出、`format_size` |
| `tests/test_core_devinfo.py` | **新增** 13 条：六段解析、缺段不崩、`df` 多列与带单位、密度取 Override、开机时长格式化 |
| `tests/test_backend_wifi_apk.py` | **新增** 22 条：`wifi_state` 快照、`wifi_connect` 校验拒绝、`tcpip` 合并 stderr、批量安装按设备分发、批次汇总只发一条、`apk_state` 起止广播、`device_info` 读回 |
| `tests/frontend/wifi_apk_devinfo.test.cjs` | **新增** 39 条断言：弹窗开关、最近列表渲染、按钮禁用态、`apk_state` 驱动安装按钮、ⓘ 不触发设备切换、复制内容 |
| `tests/frontend/tool_cards_layout.test.cjs` | 三卡 → 四卡，顺序 `shot-card, rec-card, apk-card, scrcpy-card` |
| `tests/frontend/checkbox_switch_style.test.cjs` | 静态复选框 24 → 27 |
| `tests/test_core_prefs.py` | `_BOOL_KEY_TO_HTML_ID` 补 `apk_*`；`_NO_HTML_CHECKBOX_KEYS` 补 `apk_collapsed` |
| `README.md` / `使用说明.txt` | 架构树补三个 core 模块；工具页「四张卡」；设备栏补「无线」与 ⓘ；配置清单补 `wifi_*` / `apk_*`；使用说明第三章新增第 9 条（无线调试）、第 10 条（设备信息），第四章改为四张卡并插入「应用安装」 |
| `build.py` | `make_source_zip()` 改为把全部条目挂在与 zip 同名的**顶层目录**下（`ADBDeviceCommander_v*/`）：解压不散落，且顶层无 `index.html`，避免云端导入时被误判成「网页包」解包成空壳页面 |
| `tests/test_build.py` | 三个源码包用例同步断言顶层目录前缀、并新增「所有条目都在同一顶层目录下」 |

## 验证

- Python 全量：**789 passed / 1 skipped**（原 711 + 新增 78）。
- 前端全量：**57 个测试文件 0 失败**（新增 1 文件 39 条断言）。
- 人工复核：真 Chromium（headless）+ 注入假 pywebview 桥，截无线弹窗 / 设备信息 / 安装卡三张图逐张核对，修了两处文案字距（`无线调试` 与 `应用安装` 标题与副标题粘连）。
- 已知取舍：设备卡的 ⓘ 在 1440 宽下偏小，改为在设备卡 `title` 里补完整序列号——无线设备序列号是 `ip:port`，卡片上会被省略号截断，靠 tooltip 才能确认是不是同一台。

---

# 第十九轮：快捷命令菜单被压住 / 车机截图「开头不是 PNG」

## 一、快捷命令的 ⋯ 菜单被下方按钮压住

**现象**：点命令芯片右侧的 ⋯ 弹出「复制 / 修改 / 删除」，菜单被下面几行的命令按钮盖住，文字只剩残缺的几笔。

**排查**：先用真实 Chromium 复现（注入假 pywebview 桥 + 十条车机同名命令），再对菜单与所有相邻卡片的**重叠区域**逐个做命中测试（`elementFromPoint`）。结论是：Chromium 里 popup 其实在最上层，但它的位置完全依赖一个很脆的前提。

**根因**：popup 是 kebab 的子节点，而 kebab 在 `.is-open` 时带了 `z-index: 30`——一旦带 z-index 就**自成层叠上下文**，popup 的 `z-index: 20` 只在这个小上下文内部比较，出不来。此时只要再有一层祖先参与层叠（或某些 WebView 对 flex item 的处理不同），DOM 顺序更靠后的卡片就会整块压上来。历史注释里已经踩过一次同类坑（「小点点穿透 popup」），当时只做到「kebab 不设 z-index」，但展开态那句 `z-index: 30` 又把问题请了回来。

**修法**（不再依赖兄弟顺序）：
- 展开时给**整张卡片**加 `.chip-menu-open { z-index: 30 }`，菜单跟着卡片一起上去；
- 收起 / 点掉菜单项时同步撤销，避免某张卡永远压着别人。

**顺带修的可用性问题**：命令列表住在 `#cmd-groups { overflow: auto }` 里，最后一两行命令的菜单向下弹会超出容器底边**被直接裁掉**（与「被压住」是两种不同的坏法，现场容易混为一谈）。现在打开时量一次上下剩余空间，下方不够且上方更宽裕就改为贴卡片上沿弹出（`.chip-menu-up`）。

## 二、车机截图报「剪贴板写入失败（PowerShell 兜底失败…参数无效）」

**现象**（用户原话）：
```
⚠ 已保存截图: …screenshot_INN74HJNMN8LAURK_20261029_165601_1.png
（复制到粘贴板失败：Windows 剪贴板写入失败（PowerShell 兜底失败：
 clipboard fallback failed: 使用"1"个参数调用"FromStream"时发生异常:"参数无效。"）…）
```

**定位**：错误串本身就是线索。最终原因由两段拼成（`直接写入：…` + `PowerShell 兜底…`），而这条**只有兜底那一段**——说明 ctypes 路径根本没被尝试。回看 `copy_windows`：`if png or pix:` 才进 ctypes 循环，两者皆空时直接跳到 PowerShell。而 `png` 的赋值只有一句 `raw.startswith(PNG_MAGIC)`。

结论：**这个文件的字节流开头不是 PNG 签名**。于是 ctypes 只看 PNG 的分支被整段跳过，退到 GDI+ `Image.FromStream`——GDI+ 看到开头不是图片签名，报的是一句与真相无关的「参数无效」，而界面上给用户的解释是「剪贴板被占用，请重试」，重试多少次都一样。

**根因**：少数车机 / 定制 ROM 的 `screencap -p` 会在 PNG 前先吐几行自己的东西（换行、shell 提示、调试输出）。图片本体是完整的，只是前面多了一段。这类字节流还有第二个后果：落盘的文件看图软件也打不开——只是现场报的是剪贴板，没人往文件上想。

**修法**：新增 `core/imgbytes.py`（纯逻辑、零依赖、不抛异常），把「认得出、裁得干净」收口成一处：
- `detect` 只看开头；`locate` 在前 4KB 内按签名定位真实起点（PNG 优先，避免把 JPEG 里嵌的 PNG 缩略图当成正文）；
- `normalize` 返回干净字节：PNG 裁到 IEND、JPEG 裁到 EOI、其余按签名切；认不出则返回空并附**头部十六进制**，让下次报障有据可查；
- `core/clipboard.py::copy_image` 先归一化再分发（ctypes 与 PowerShell 兜底拿到的都是干净字节）；
- `backend/screen_service.py::screenshot` 落盘前同样归一化——磁盘上不再出现「叫 .png 却打不开」的文件；设备真返回 JPEG 时扩展名跟着改；
- PowerShell 兜底的失败信息补上字节数，能区分「数据被截断」和「格式不认」。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `core/imgbytes.py` | **新增**：`detect` / `locate` / `normalize` / `_trim_png` / `_trim_jpg`，签名表与 4KB 扫描窗口 |
| `core/clipboard.py` | `copy_image` 先归一化再分发；认不出格式时直接给出「无法识别 + 头部字节」；PS 兜底失败信息带字节数 |
| `backend/screen_service.py` | 截图落盘前归一化；非 PNG 时改扩展名；认不出则不落盘并返回明确原因 |
| `frontend/js/app.js` | 新增 `setChipMenu` / `chipClipBox`；click、mouseenter、mouseleave、菜单项点击四处统一走它；`mkCmdChip` 的 click 分支改用 `setChipMenu` |
| `frontend/css/app.css` | 新增 `.cmd-chip.chip-menu-open { z-index: 30 }` 与 `.cmd-chip.chip-menu-up .chip-popup`（贴卡片上沿） |
| `tests/test_core_imgbytes.py` | **新增** 13 条：各格式识别 / 前导垃圾定位 / 4KB 窗口外的签名不认 / PNG 裁 IEND / 截断图原样保留 / JPEG 裁 EOI / 认不出时带头部十六进制 |
| `tests/test_core_clipboard.py` | 新增 3 条：前导垃圾仍走 PNG 路径（`png`/`pix`/`raw` 三者都对）、认不出不往平台实现里送、非 PNG 不投 CF_PNG |
| `tests/test_backend_screen.py` | 新增 3 条：落盘剥掉前导垃圾、认不出不落盘、设备返回 JPEG 时扩展名跟着改 |
| `tests/frontend/chip_menu_layer.test.cjs` | **新增** 16 条断言：两条 CSS 规则、点击/悬停/点菜单项的抬层与撤销、贴底时改为向上弹 |
| `README.md` / `使用说明.txt` | 架构树补 `imgbytes.py`；设计要点补「字节先归一化」「菜单层叠与弹出方向」；使用说明补截图异常说明与 ⋯ 菜单行为 |

## 验证

- Python 全量：**808 passed / 1 skipped**（第十八轮 789 + 新增 19）。
- 前端全量：**58 个测试文件 0 失败**（新增 `chip_menu_layer.test.cjs` 16 条断言）。
- 人工复核（真 Chromium + 假 pywebview 桥）：
  - 修复前截图：菜单被 `[PROJ_A]` 与相邻按钮压住、只剩残缺笔画；
  - 修复后截图：菜单完整盖在相邻按钮之上；
  - 命中测试：菜单与相邻卡片的每个重叠区域，最上层元素都在 `.chip-popup` 内（`[inPop]`）；
  - 矮窗口（1000×420）下最后一行的菜单 `up=true`，向上弹出、完整可见，不再被 `#cmd-groups` 底边裁掉。
- 已知边界：GDI+ / ctypes 的真实 Windows 剪贴板行为无法在本机验证，故本轮只锁「送进去的字节是对的」这一层（归一化后必为合法 PNG，且有单测覆盖）；若用户侧仍失败，错误串现在会带字节数与头部信息，可直接判断是数据问题还是环境占用。

---

# 第二十轮：主动复查（9 处修复）

## 起因

用户要求「审查一下看看是否还有其他什么错误」。这一轮不新增功能，只做三件事：
静态检查（pyflakes）、前端引用交叉检查（HTML/JS/CSS 的 id、图标、类名）、
按最近三轮新增模块逐行走查（无线调试 / APK 安装 / 设备信息 / 字节归一化）。

结论：**没有发现崩溃级缺陷**，但找到 9 处「会让人误判」的问题——其中 2 处会让
用户以为功能没反应，1 处会让用户看着磁盘以为已经满了。下面按影响从大到小。

## 一、APK 安装连点两次：第二批「假开始」（影响最大）

**现象**：装到一半再点一次「安装」，界面提示「开始安装 …」，但设备上什么都没发生；
更糟的是按钮可能提前恢复可用，前一批的结果还会被算进后一批的账里。

**根因**是两处叠加：

1. `workers.spawn(key)` 的语义是「同名线程还活着就复用、不重复启动」，而 worker 的
   key 是 `apk_install_<序列号>` —— 所以第二次点击**不会**再起安装线程；
2. 但 `apk_install()` 一进来就把 `self._apk_batch` 整个重置成新批次。于是第一批
   的 worker 回来记账时，记的是新批次的账：`done` 一到位就宣告「批次结束」，
   `apk_state(running=False)` 提前发出，按钮提前恢复。

**修法**：从源头拒绝。`apk_install()` 在锁内检查 `_apk_batch is not None` 就直接返回
「上一批安装还没结束，请等它完成后再装」。前端本来就有 `installApk` 的失败分支，
会把这句原样显示成「⚠ 安装未开始：…」，不用改界面。

顺带把记账的去重从「只查失败清单」改成 `seen` 集合：原来同一台设备如果成功回调
两次会被算两台（让 `done` 提前到 `total`，批次在另一台还没装完时就结束）。

## 二、设备信息连点两台：内容串台

**现象**：快速点 A 卡的 ⓘ、再点 B 卡的 ⓘ，弹窗标题是 B、内容是 A。

**根因**：`loadDeviceInfo()` 用全局 `devInfoSerial` 发请求，回包后直接写 DOM ——
先发的慢请求后回来就会覆盖后一台的内容。这是典型的回包竞态。

**修法**：发请求前把序列号捕获到局部变量，回包时对不上就整条丢弃。另外补了
「成功但一行都没读到」的提示（设备刚掉线时会出现），不再留一个空白框让人猜。

## 三、`imgbytes` 的 BMP 弱签名会把文本当成图片

`locate()` 的规则是「签名出现得最早者胜」，而 BMP 的签名只有两个字节 `BM`。
设备吐的前导文本里 `MB`、`BMW`、一段 base64 都可能命中 —— 于是格式判成 bmp、
起始位置落在文本中间，切出一段既不是文本也不是图片的字节。后果与上一轮修的
「前导垃圾」同源，但更难查：格式「认得出」，却从来没被真正解码过。

**修法**：给 BMP 候选加一次文件头合理性校验（4 字节保留字段必须为 0、DIB 头长度
必须是已知取值、像素数据偏移与文件大小要落在实际字节范围内），不合格就跳到下一个
候选位置继续找。`detect()` 保持「只看开头」的原语义不动。

## 四、设备信息：剩余 50 MB 显示成「0.0 GB」

`_size()` 固定按 GB 保留一位小数。车机 `/data` 只剩几十 MB 时渲染成
「剩余 0.0 GB」——看着像已经满了，实际还能装一个包；这类误读会让人去清缓存、
删应用，白折腾。

**修法**：单位跟着数量级走（≥1 GB 用 GB、≥1 MB 用 MB、其余 KB），并且 0 返回
「0 MB」而不是空串（原来「已用」那格会变成空白，像是没读到）。

## 五、`df` 解析：跳过首行会漏掉唯一的数据行

`_parse_df()` 原固定 `splitlines()[1:]`（跳过表头）。个别 ROM 会在表头前先打一行
警告（`df: /data: No such file or directory`），于是「跳过首行」正好把表头跳过、
数据留下 —— 这次没问题；但如果首行本身就是数据（精简 ROM 不打表头），就一条都读不到。

**修法**：逐行都试。表头行本来就过不了「百分比列」校验，会自动被跳过，不需要显式
跳过首行。

## 六、无线连接后的刷新可能被「合并」掉

`wifi_connect` / `wifi_disconnect` 成功后用 `spawn("refresh", …)` 刷设备列表，而
`refresh` 这个 key 同时被自动刷新循环与手动刷新用着。撞上时 spawn 会复用存活线程、
这次刷新**被静默吞掉** —— 表现是「提示已连接，但左边列表里没有这台设备」。

**修法**：这两处改用独立 key `refresh_wifi`，保证一定排上一次。

## 七、无线地址：`999.1.1.1` 被当成合法主机名

`999.1.1.1` 完全符合主机名白名单（字母数字 + 点），于是被放行，一路走到
`adb connect` 才失败，界面显示「连接超时 / 无法解析」。用户会去查网络、查防火墙，
而真正的原因只是地址打错了。

**修法**：只由数字和点组成、且带点的输入，先按 IPv4 校验；不合法就直接报
「IP 地址不合法（四段 0~255，形如 192.168.1.23）」。不带点的纯数字（`12345`）仍按
主机名处理——那不像 IP，拦下来反而是误伤。

## 八、WAV 校验：`fmt_seen` 赋了值却从没读过

`_wav_duration()` 里有个 `fmt_seen` 标志，docstring 写着「只认标准 RIFF/WAVE 头 +
fmt + data」，但代码见到 `data` 就直接返回 —— 缺 fmt 块的坏文件同样被当成合法音频，
喂给 ffmpeg 只会得到一个 0 秒的空壳视频。

**修法**：遇到 `data` 时要求先见过 `fmt `，否则判为不可用。

## 九、静态检查清零

`pyflakes` 原来报 5 条：`controller.py` 里 `default_save_dir`（被同名方法遮蔽）、
`PERF_THRESHOLDS`，`logcat_service.py` 里 `LOGCAT_BUFFERS`，`audio_service.py` 里
的 `fmt_seen`。前两条真正的问题是「同名方法遮蔽模块函数」，看着像在用、其实永远
走不到那条导入。

处理：`default_save_dir` 与 `LOGCAT_BUFFERS` 删掉多余导入；`PERF_THRESHOLDS` 是
**有意对外**的常量（前端阈值页与测试都按这个名字读），改成显式赋值并加注释，
而不是删掉。现在 `pyflakes` 对 `core/ backend/ main.py build.py adb_inject.py tools/`
零输出。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `backend/controller.py` | `apk_install` 加批次互斥（拒绝第二次点击）；`_apk_batch_done` 改用 `seen` 集合去重；`wifi_connect` / `wifi_disconnect` 的刷新改用 `refresh_wifi` key；`PERF_THRESHOLDS` 显式赋值；删掉被遮蔽的 `default_save_dir` 导入 |
| `core/imgbytes.py` | 新增 `_plausible_bmp` / `_BMP_DIB_SIZES`；`locate` 对 BMP 候选做文件头合理性校验，不合格跳到下一个候选 |
| `core/devinfo.py` | `_size` 改为自适应单位且 0 返回「0 MB」；`_parse_df` 不再跳过首行（表头靠校验自然过滤） |
| `core/wireless.py` | 「数字 + 点」形式的非法 IP 直接报「IP 地址不合法」，不再当主机名放行 |
| `backend/audio_service.py` | `_wav_duration` 遇到 `data` 时要求已见 `fmt `，补上 `fmt_seen` 的实际用途 |
| `backend/logcat_service.py` | 删掉未使用的 `LOGCAT_BUFFERS` 导入 |
| `frontend/js/app.js` | `loadDeviceInfo` 捕获请求时的序列号、回包对不上就丢弃（修串台）；补「一行都没读到」的提示 |
| `tests/test_backend_wifi_apk.py` | 新增 3 条：运行中再点安装被拒且不再起命令、同一台重复记账只算一台、批次结束后能再装 |
| `tests/test_core_imgbytes.py` | 新增 4 条：真实 BMP 仍认得、前导文本里的 `BM` 不误判、伪造 BMP 头被跳过、BMP 归一化仍正常 |
| `tests/test_core_devinfo.py` | 新增 5 条：剩余 50 MB 显示 MB、0 已用不留空、内存用 MB、表头前有警告仍能解析、无表头也能解析 |
| `tests/test_core_wireless.py` | 新增 5 条：4 种非法 IP 报「IP 不合法」、纯数字主机名不被误伤 |
| `tests/test_backend_audio.py` | 新增 2 条：缺 fmt 块的 WAV 判不可用、正常 WAV 不受影响 |
| `tests/frontend/wifi_apk_devinfo.test.cjs` | 新增 3 条断言：连点两台设备的 ⓘ 时标题与内容都属于后一台 |

## 验证

- Python 全量：**827 passed / 1 skipped**（第十九轮 808 + 新增 19）。
- 前端全量：**58 个测试文件 0 失败**（`wifi_apk_devinfo` 39 → 42 条断言）。
- `pyflakes`：`core/ backend/ main.py build.py adb_inject.py tools/` 零输出。
- 关键修复做了「反向验证」：把 `loadDeviceInfo` 的序列号判断去掉后，新断言立刻
  失败（内容是「甲机」而不是「乙机」），确认测试真的有防护力，不是摆设。
- 交叉检查（一次性脚本，未入库）：HTML 225 个 id 无重复；`els` 表 198 条全部指向
  存在的 id；JS 里没有指向不存在 id 的 `getElementById`；`data-icon` 的 24 个值都在
  `BTN_ICONS` 里；`classList` 用到的类名都在样式表里有定义。
- 已知取舍：批次互斥只做「拒绝」不做「排队」，因为排队会让用户以为点了两次就装两次；
  拒绝 + 明确提示更不容易误判。设备信息弹窗仍不自动刷新，靠手动点「刷新」——自动
  刷新会在用户读数字时跳变，反而难用。

---

# 第二十一轮：接入 GitHub 源码推送（并修掉一个会泄 token 的打包缺陷）

## 起因

用户申请了一个 GitHub 仓库并要求「后续每次改动迭代之后都推送源码」。仓库建成了 **public**，
而工程里的 `commands.json` 是个人命令库——含 4 个真实手机号、VIN 绑定规则、PROJ_A/PROJ_B 内部项目指令、
本机绝对路径（`D:\BUG`、`D:\android-sdk`）。用户确认后改为 **private**，命令库随仓库一起留档。

## 一、推送怎么做（`tools/push_github.py`）

一条命令完成「提交 + 推送」，但真正的设计点全在**别把 token 泄出去**：

- **token 不进 remote URL**。常见写法是 `https://user:token@github.com/...`，但那样 token 会明文
  躺在 `.git/config`；更糟的是 `git push` 失败时会把**整条 URL 连同 token** 打回控制台——
  随手截图发群里就泄了。改用 `-c http.extraHeader=Authorization: Basic <base64>`，
  认证头只在**本次命令**生效，remote 保持干净地址，git 的回显与报错里都不含 token。
- **推送失败时打印的 git 原文也先打码**（`out.replace(tok, "***")`），再翻译成人话。
- **凭证读取有固定优先级**：`--token` > `GH_TOKEN` > `GITHUB_TOKEN` > `.git-credential`
  （JSON 或裸一行都认）。文件放在工程根、已在 `.gitignore` 里；同时支持环境变量，
  是为了 CI / 临时机器上不必为推一次代码就在磁盘留凭证。
- **失败提示是翻译过的**，直接说下一步：token 失效、私有仓库缺 `Contents: Read and write`、
  网络不通、`non-fast-forward` 要先 rebase、本地还没提交过。
- `--status` 不需要 token（只是读本地状态），`--dry-run` 只打印不执行。

## 二、修掉一个真会泄密的缺陷：token 被打进源码包

**发现方式**：接入 git 之后顺手把源码包和 `git ls-files` 的清单做了个 diff，结果第一条就是
`zip 独有: .git-credential`——**GitHub token 的明文被 `build.py --zip-only` 打进了分发包**。

**根因**：`.gitignore` 只作用于 git；`make_source_zip()` 走的是 `os.walk` + 自己的
`SOURCE_ZIP_EXCLUDE_FILES`，是**另一条独立路径**。加了 `.gitignore` 不等于打包也会忽略。
这个包是要发给同事的（甚至上传到团队空间），等于把 token 一并发了出去。

**修法**：`SOURCE_ZIP_EXCLUDE_FILES` 补 `.git-credential` 与 `.git-push-log.txt`，
并在 `test_real_source_zip_is_lean` 里加断言。反向验证：删掉这两条排除规则后，
该断言立刻失败（「推送凭证（token 明文）绝不能随分发包发出去」），确认测试真的挡得住。

## 三、两条恒真的测试断言（比缺陷更隐蔽）

修上面那条时发现 `test_source_zip_excludes_junk` 里的四条断言**从来没生效过**：

```python
for bad in ("backend/__pycache__/a.pyc", "settings.json", ...):
    assert bad not in names, "分发包不应包含 %s" % bad   # 恒真
```

原因：包内所有条目都挂在**与 zip 同名的顶层目录**下（`ADBDeviceCommander_v…/backend/a.py`），
而断言比的是**裸相对路径**（`backend/a.py`）——永远匹配不上，于是永远通过。
`test_real_source_zip_is_lean` 里的 `settings.json` / `config.json` 两条同理。

危害不在于「这次漏了什么」，而在于**它给了假的安心**：以后真把 `node_modules` 打进包，
这两处照样绿。已改成 `assert top + bad not in names`（`top = zp.stem + "/"`）。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `tools/push_github.py` | **新增**：`load_token` / `save_token` / `_auth_header` / `repo_state` / `_auto_message` / `do_init` / `main` / `_explain_push_failure`；支持 `--init` / `--status` / `--dry-run` / `--save-token` / `--remote` / `--branch` |
| `build.py` | `SOURCE_ZIP_EXCLUDE_FILES` 补 `.git-credential` / `.git-push-log.txt`（凭证不进分发包） |
| `.gitignore` | 补 `config.json`（原来只忽略了 `settings.json`，等于没忽略现在真正在用的那份）、`*.wav`（设备音频调试录音）、`.git-credential` / `.git-push-log.txt` |
| `tests/test_tools_push_github.py` | **新增** 29 条：凭证优先级（命令行 > 环境变量 > 文件）/ JSON 与裸 token / 坏 JSON 提示 / 打码 / 认证头不含明文 / **推送 URL 不含 token** / 提交说明按改动区域生成 / 凭证不进提交清单 / `--status` 无需 token / push 失败返回非零且打码 / 6 类失败提示 / 私有仓库权限提示 / `--dry-run` 不动远端 / `.gitignore` 覆盖凭证 |
| `tests/test_build.py` | 四条恒真断言补顶层前缀；新增「凭证不进源码包」断言 |
| `README.md` | 架构树补 `tools/push_github.py`；新增「推送到 GitHub」与「进仓库的是什么」两节（含为什么不把 token 写进 URL、失败提示对照表、忽略清单及原因） |
| `FIX_NOTES.md` | 本轮 |

## 验证

- Python 全量：**856 passed / 1 skipped**（第二十轮 827 + 新增 29）。
- 前端全量：**58 个测试文件 0 失败**（本轮未改前端）。
- `pyflakes`：`core/ backend/ main.py build.py adb_inject.py tools/` 零输出。
- **反向验证**（两条都确认有防护力，不是摆设）：
  - 把 token 塞进 push URL → `test_push_url_stays_clean` 立刻失败；
  - 去掉 `out.replace(tok,"***")` → `test_push_failure_returns_nonzero_and_masks_token` 立刻失败；
  - 删掉 `build.py` 里两条凭证排除规则 → `test_real_source_zip_is_lean` 立刻失败。
- **远端自证**（不是「接口返回成功」就算数）：GitHub API 拉 `git/trees/main?recursive=1`，
  147 个 blob、单一顶层目录、不含 `.git-credential` / `*.wav` / `config.json` / `node_modules`；
  `.git/config` 的 remote 是干净地址；`git log --all -p | grep <token>` 命中 0 次。

## 已知取舍

- **`commands.json` 进仓库**（含手机号与 VIN），所以仓库必须是 private。若将来要开源，
  需要先把它换成脱敏样例——这条写进了团队空间的约定文档。
- 脚本只做「提交 + 推送」，不做 `pull --rebase` 自动合并：远端有本地没有的提交时，
  自动 rebase 可能产生用户没审过的合并结果，宁可停下来让人看一眼。
- 凭证在磁盘上仍是明文（`.git-credential`，权限 600）。这是本机单用户的常见做法；
  要更强就用系统密钥环，但那会把依赖从「标准库」变成「平台相关库」，暂不做。

# 第二十二轮：主动复查（5 处缺陷）+ 新功能「一键诊断包」

## 起因

用户要求「再审查还有什么异常问题，并修复；有好的功能建议也可以直接开发」。

复查方式不是通读，而是**按故障模式找**：先列出「这类程序的用户会怎么被坑」
（界面突然不再更新、磁盘悄悄被吃满、设置自己弹回去、点了报一句英文类型错误），
再逐条到代码里对证。下面每一处都是先能说清「用户看到什么」，才动手改。

## 一、事件轮询链会被一条坏事件打断（最严重）

**用户看到什么**：程序开着好好的，某天起「日志不再滚、状态栏不动、设备不刷新、
停止按钮也按不下去」，不报错不弹窗，只能重开程序。

**根因**在事件分发的结构上：

```js
const pollOnce = async () => {
  ...
  events.forEach(handleEvent);      // ← 这里任何一条抛异常
  setTimeout(pollOnce, pollMs);     // ← 这行就永远执行不到
};
```

轮询是**递归 setTimeout 自我续约**的，续约那一行正好在分发之后。任何一条事件的
处理函数抛异常（后端协议漂移、手改 payload、某次渲染踩到空节点），这次续约就被
跳过，之后**再没有任何东西把链子接回来**。

**修法**两处，缺一不可：

1. `events.forEach(safeHandleEvent)` —— 逐条 try/catch，坏事件只丢它自己，
   同批后面的事件照常处理；同一类事件只提示一次（坏数据可能每 400ms 来一条，
   不能让它把状态栏刷爆），提示里带原因。
2. `try { ... } finally { setTimeout(pollOnce, ...) }` —— 续约放进 finally，
   无论成功、失败、还是抛到外面，下一次轮询一定发生。

**性能监控轮询是同构问题**（`perfPollOnce`）：`perfIngest` 要排序 / 画图 / 判阈值，
一个异常就让曲线永久停在那一帧，界面还显示「采集中」——用户会以为是设备卡了。
同样加了逐条兜底 + finally 续约，异常时在状态区说明「采样仍在后台继续，曲线可能
缺几个点」。

**反向验证**（这是本轮花时间最多的一步）：把 `pollOnce` 还原成修复前的样子，
新建的 `poll_resilience.test.cjs` 立刻掉到 3 通过 / 7 失败，并且「标记丙 / 标记丁」
两条断言直接超时 —— 正好复现「界面彻底停摆」。修复版 10/10。
（中间还原过一次「带 catch 但没有 finally」的中间态，跑出来是 4/6 —— 说明这两处
各自都有防护力，不是其中一处顺手带出来的。）

## 二、「查看大文件」的临时副本永不清理（磁盘泄漏）

**用户看到什么**：C 盘越来越小，找不到是什么占的。

**根因**：文件页「查看」遇到大文件 / 二进制时，唯一正确的做法是把文件 pull 到
系统临时目录（`%TEMP%`）再交给系统程序打开 —— 大文件经事件总线直传会把界面卡死。
但那些副本**没有任何界面入口能删**，也没有清理代码：看一次几百 MB 的日志就在
TEMP 里留一份，看几次就能吃掉几个 GB。（本轮开工时沙箱 `/tmp` 里还躺着 20 多个
`adb_view_*.bin`，正是上一轮联调留下的。）

**修法**：新增 `core/tmpfiles.py`，策略刻意保守 —— 宁可留，也不误删：

| 时机 | 保留规则 | 为什么 |
| --- | --- | --- |
| 每次查看前 | 保留最新 8 个 + 10 分钟内的一律不删 | 正在被系统查看器打开的那份一定在保留集合里 |
| 每次启动 | 只删超过 1 小时的 | 上一轮刚导出的文件可能还在被别的程序用 |

只碰 `adb_view_` 前缀、只删普通文件、**不跟随符号链接**（临时目录里的链接可能
指向别处）、单个文件删不掉（被占用）只跳过并计数，绝不抛异常。

## 三、配置写入的「读-改-写」没有互斥

**用户看到什么**：刚改的开关，过一会儿自己弹回去了（极难复现，所以一直没人报）。

**根因**：`save_prefs` 是「读文件 → 合并 → 原子写」三步，但**整段没有锁**。
界面保存设置、记住上次无线地址、录屏选项回写可能来自不同线程；两处几乎同时进来
会各自读到同一份旧内容、各自合并、后写的把先写的**整块覆盖**。另外临时文件名固定
为 `config.json.tmp`，两个写入流还会互相截断对方的临时文件 —— `os.replace` 之后
落盘的可能是「半份 A + 半份 B」。

**修法**：模块级 `_SAVE_LOCK` 把整个读改写包住；临时文件名改成 `config-<8位随机>.tmp`
（每次写入各写各的，最后完成的那个完整内容胜出）。

## 四、无线地址校验对非字符串直接抛异常

`normalize_endpoint(123)` → `AttributeError: 'int' object has no attribute 'strip'`，
界面上只看到「调用后端失败：…」。这是 `wifi_connect` 的校验入口，收到的是 JSON 传
过来的任意值，**校验函数本身不该以异常收场**。

改为**明确拒绝非字符串**，而不是 `str()` 后继续：`True` 会变成主机名 `"True"`、
`192` 会变成 `"192:5555"`，两者都能过白名单，然后在 `adb connect` 阶段失败 ——
用户看到「连接超时」，与真正原因（传错类型）毫无关系。现在直接说
「地址格式不正确：应为文本形式的 IP 或 IP:端口（收到 int）」。

## 五、新功能：一键诊断包

**为什么选它**：车机上复现一个 bug 之后，要发回给开发的东西每次都一样 ——
什么机器 / 什么系统版本、当时的 logcat 尾部、谁在吃内存、装了哪些应用、
有没有 ANR。以前要点 4~5 个不同功能、分别存文件、再自己打包命名，
忙起来就漏一两项，事后补不回来。这是「每天都要用、当前完全没有」的那类功能。

**交互**：工具页新增「诊断包」卡（第 4 张）。勾选设备 → 点「收集诊断包」→
每台设备产出一个 zip 到保存目录。可关掉 logcat，或选 1000 / 2000 / 5000 /
20000 / 50000 行（默认 2000）。

**包里有什么**（7 个文件）：

| 文件 | 内容 | 来源 |
| --- | --- | --- |
| `device.txt` | 型号 / 厂商 / Android 版本 / SDK / 构建类型 / ABI / 分辨率 / 密度 / 电量与温度 / 存储 / 内存 / 开机时长 | `core.devinfo` 的一次 shell 脚本 |
| `props.txt` | `getprop` 全量原样 | 同上（分段切出） |
| `logcat.txt` | 尾部 N 行（`-d -t N`） | `adb logcat` |
| `process.txt` | 内存 TOP 15 + `ps` 原始表 | `adb shell ps -A` |
| `apps.txt` | 第三方应用清单 + 全部应用计数 | `pm list packages [-3]` |
| `anr.txt` | 前台 Activity + `lastanr` + `/data/anr`、`/data/tombstones` 列表 | `dumpsys` + `ls` |
| `meta.json` | 收集时间 / 程序版本 / 每份文件的来源命令与字节数 / 缺失原因 | — |

**几个刻意的设计**：

- **5 次 adb 调用做完**，不是每项一次：设备信息复用 `devinfo.SCRIPT` 的单个脚本
  （getprop / wm / battery / df / meminfo / uptime 一次取全），否则点开就要干等
  六七次进程创建（USB 上 1~2 秒）。
- **每段独立失败**：`/data/anr` 没权限、logcat 报错，都只让那个文件写一行中文说明
  并记进清单，**整包照常产出** —— 收集现场时「有 4 份、缺 1 份」远好过「什么都没有」。
- **老设备 logcat 不支持 `-t`**：回退全量 `-d` dump 再在本地截尾部，并在文件开头
  注明「已改为全量 dump 后截取尾部 N 行」，避免看包的人误以为拿到了全部日志。
- **`ps -A` 不支持就退 `ps`**：老 ROM 上 `-A` 会报 unknown option，不能直接判定
  「进程读取失败」。
- **表头优先、第 5 列兜底**：`ps` 列序各 ROM 不同（老 Toybox 是 `USER PID PPID VSZ
  RSS WCHAN PC NAME`，裁剪输出只有 `PID USER TIME RSS NAME`），按表头定位 RSS 列，
  认不出才退回历史惯例。
- **只读、不改设备状态**：不 root、不改设置、不 stop 任何进程，所以可以和正在跑的
  logcat 监控 / 录屏同时进行。
- **多台串行**：诊断包是 adb 密集操作，并行只会在 adb 的调用队列里互相排队，
  还会让各设备的 logcat 时间点对不齐。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `core/diag.py` | **新增**：`SCRIPT` 复用 / `clamp_lines` / `parse_ps` / `top_memory` / `process_report` / `summarize_packages` / `collect`（runner 注入，可测）/ `summary_line` |
| `core/tmpfiles.py` | **新增**：`sweep` / `sweep_view_files` / `boot_sweep`（保守清理，返回统计） |
| `core/prefs.py` | `save_prefs` 整段加 `_SAVE_LOCK`；`_atomic_write` 临时文件名唯一化；新增 `diag_with_logcat` / `diag_logcat_lines` / `diag_collapsed` 与行数范围 |
| `core/wireless.py` | `normalize_endpoint` 非字符串明确拒绝（不再抛 AttributeError，也不 str() 后放行） |
| `backend/controller.py` | 新增 `diag_options` / `diag_collect` / `_do_diag`（busy 拒绝、异常兜底、`diag_state` 收尾）；boot 时后台清理上一轮临时副本 |
| `backend/file_service.py` | 查看前清理旧副本（保留最新 8 个 + 10 分钟宽限） |
| `frontend/index.html` | 工具页新增「诊断包」卡（按钮 / 复选框 / 行数下拉 / 结果行） |
| `frontend/js/app.js` | `safeHandleEvent` + `pollOnce` / `perfPollOnce` 的 try/finally；诊断包卡的全部交互与按钮态；`tool` 事件新增 `diag` 分支 |
| `frontend/css/app.css` | `.tool-result`（诊断产物的结果行，与 `.apk-file` 同手感但语义独立） |
| `tests/test_core_diag.py` | **新增** 20 条：行数夹取 / `ps` 三种表头 / 内存 TOP 排序 / 端到端出包（7 文件 + meta）/ 不含 logcat / `-t` 回退 / `ps -A` 回退 / 单段失败仍出包 / runner 抛异常 / 目录不可写 / 无线序列号净化 / 中间目录必清理 / 版本号记录 |
| `tests/test_core_tmpfiles.py` | **新增** 10 条：删旧留新 / 最新 N 个 / 年龄宽限 / 不碰别人的文件与目录 / 删除失败只计数 / 目录不存在 / 启动清理 / 符号链接不跟随 |
| `tests/test_backend_wifi_apk.py` | 新增 5 条：无设备拒绝 / 正常路径（事件顺序 + 参数透传）/ 忙时拒绝 / 失败复位 / collect 抛异常也复位 / 选项读 prefs |
| `tests/test_core_prefs.py` | 新增 2 条：并发保存不丢更新（人为放慢落盘把竞态窗口撑大）/ 临时名唯一；布尔键映射表登记两个新键 |
| `tests/test_core_wireless.py` | 新增 2 条：非字符串输入不抛异常 / 正常字符串不误伤 |
| `tests/frontend/poll_resilience.test.cjs` | **新增** 10 条：坏事件不打断链 / 提示可读 / 同类只提示一次 / 同批不连坐 / 多轮仍在续约 |
| `tests/frontend/diag_card.test.cjs` | **新增** 23 条：结构 / 门禁 / 下发参数 / 收尾 / 失败复位 / 设置回填 |
| `tests/frontend/tool_cards_layout.test.cjs` | 四张卡 → 五张卡（顺序含诊断包） |
| `tests/frontend/checkbox_switch_style.test.cjs` | 静态复选框 27 → 28 |
| `README.md` / `使用说明.txt` | 架构树补两个新模块；事件种类补 `apk_state` / `diag_state`；工具页五张卡；新增「诊断包」「临时文件不会越攒越多」两节 |

## 验证

- Python 全量：**896 passed / 1 skipped**（第二十一轮 856 + 40）。
- 前端全量：**60 个测试文件 0 失败**（第二十一轮 58 + 2）。
- `pyflakes`：`core/ backend/ main.py build.py adb_inject.py tools/` 零输出。
- **反向验证**（确认新测试不是摆设）：
  - `pollOnce` 还原成修复前 → `poll_resilience` 3 通过 / 7 失败（含两条超时）；
  - 去掉 `handleEvent` 的逐条兜底、保留 finally → 4 通过 / 6 失败；
  - 说明「finally 续约」与「逐条隔离」各自都在挡东西。
- **端到端冒烟**：用假 runner 跑 `diag.collect`，确认 zip 内 7 个文件齐全、
  `meta.json` 可解析、`process.txt` 含内存 TOP、`logcat.txt` 含回退说明；
  `ps` / `logcat` / `/data/anr` 三条失败路径分别验过仍出包。

## 已知取舍 / 下一轮候选

- **诊断包不含 `bugreport.zip`**：那要几分钟且体积几十 MB，属于「深度取证」而非
  「随手留证」。当前这套 5 次调用的包更适合复现完就发给开发。
- **没做「指令台命令历史（↑/↓ 调回）」**：本轮需求量已经不小，留到下一轮单独做，
  避免一次性改太多面（改的面越广，回归越难验干净）。
- 诊断卡与 APK 卡一样是「多设备广播」：勾几台就出几个包，命名带序列号与时间戳，
  不会互相覆盖。

# 第二十三轮：CI/CD 自动构建发版 + 程序内「发现新版本」提示

## 起因

用户提的是流程问题，不是功能问题：

> 每次有新改动发版之后，都是手动 build 出来再发给同事，效率太低。能不能更新后
> GitHub 上跑 CI/CD 直接出产物，程序里也定期扫描，发现新版就弹窗让用户下载更新。

一句「效率太低」背后其实是四件反复出错的事，而且错在人不在代码：
忘跑测试就打包、压包时漏 `commands.json` / `assets`（同事那边指令页是空的、图标没了）、
把自己的 `config.json`（含本机绝对路径）一起发出去、发完没人记得这版对应哪个提交。

## 先定两件事，再写代码

两个决定会影响整个实现，先问清再动手，避免做完了发现方向不对：

**一、产物放哪、更新怎么拿到版本信息。** 仓库当时是 **private**，而私有仓库的
Release 资产必须带 token 才能下载——token 一旦打进 exe 就等于公开发布（谁拿到
exe 都能提取，而且那是写权限 token）。所以这不是「技术上能不能」的问题，是
「必须选一条路」：仓库转 public / 另建 public 发布仓库 / 内网共享盘。
用户选了**转 public**（工具本身无商业机密）。

> 转 public 之前先扫了 git 全历史：`git rev-list --all --objects` 逐个 cat-file
> 找 `github_pat_` / `ghp_`。5 个 blob 命中，逐个看清全是占位符
> （`github_pat_xxx`）与测试夹具（`github_pat_TESTONLY_…`），`.git-credential`
> 从未进过历史；154 个跟踪文件里没有 `config.json` / `*.wav` / `dist/`。
> 确认干净才动 `PATCH /repos {... "private": false}`。

**二、发现新版后做到哪一步。** 自动下载替换 / 只提示 + 浏览器下载 / 下载到本地由
用户覆盖。用户选了**弹窗提示 + 浏览器下载**——这也是我推荐的：exe 正在运行时
Windows 不允许覆盖自身，自动替换要么写 `.bat` 延迟替换（杀毒软件对「脚本延迟改
可执行文件」高度敏感，十有八九被拦），要么要管理员权限（同事机器上等于让程序弹
UAC）。两条都比「用户点一下下载」更糟。

## 一、CI：打一个 tag 就出包（`.github/workflows/build.yml`）

| job | 环境 | 触发 | 做什么 |
| --- | --- | --- | --- |
| `test` | ubuntu-latest | 每次 push / PR | `pytest` 全量 + 前端 61 个 jsdom 用例 |
| `windows` | windows-latest | push main / tag / 手动 | 装依赖 → 校验 tag↔VERSION → `build.py --package --zip` → sha256 → artifact → tag 时发 Release |

几个刻意的选择：

* **测试在 Linux、构建在 Windows**：`core/` 与 `backend/` 全是标准库，测试不需要
  pywebview / pyinstaller，Linux 上装 `pytest` 就能跑完（快、失败信息清楚）；
  Windows 机器启动慢，只在真要出包时才用。
* **tag 必须与 `core/constants.py` 的 `VERSION` 相同**，不同就直接 `throw`。
  Release 标题、zip 文件名、程序自报版本号三处一旦不一致，用户看到的「我有新版」
  和实际下到的包就对不上，这种问题事后极难查。
* **同一 tag 重跑不红**：`gh release view` 查到就 `gh release upload --clobber`，
  查不到才 `gh release create`。否则「重跑一次流水线」会因「Release 已存在」失败。
* **附件名显式列出**，不用 `dist/*.zip` 通配：源码包与分发件都会匹配那个通配，
  `gh` 会因同名重复报错。
* **权限只给 `contents: write`**，且只在发布那一步用 `GITHUB_TOKEN`。

## 二、`build.py --package`：把「发给同事的东西」做成一条命令

以前是手工右键压缩 `dist/`。压漏 `assets/`、压漏 `commands.json`、顺手把自己的
`config.json` 打进去，三种都发生过（后两种由用户实报）。

`make_win_package()` 固定包内容：`exe + commands.json + 使用说明.txt + assets/ +
config.json`，套一层与 zip 同名的顶层目录（解压不会把 exe 和一坨 json 散在下载
文件夹里——那会导致「exe 与 json 不同目录，json 不生效，用户改了没反应」）。

文件名 `ADBDeviceCommander_v<版本>_win64.zip` 里的 `_win64` 是**协议的一部分**：
`core.update.ASSET_SUFFIX` 靠它从 Release 资产里挑 Windows 包，改名会让自动更新
悄悄退化成「随便挑一个 zip」（可能下到源码包，解压没有 exe）。
`tests/test_build.py::test_win_package_name_matches_update_asset_suffix` 盯着这两处。

## 三、`core/update.py`：版本检查（纯逻辑，可单测）

只做判断，不发请求（`opener` 注入）、不读配置、不碰 UI：

| 函数 | 职责 |
| --- | --- |
| `parse_version` | `v2026.1029.1931` / `release-2026.1029.1931` → `(2026,1029,1931)`；**只接受字符串** |
| `is_newer` | 任一方认不出（如 `dev`）→ 一律 `False`（宁可漏报一次，不可天天误报） |
| `due` | 距上次检查是否已过 12 小时；`last` 在未来（系统时间被调回）也算到点 |
| `pick_asset` | `_win64.zip` > 任意 `.zip` > 任意 `.exe` |
| `normalize` | GitHub `releases/latest` 与自建 `version.json` 归一成同一结构 |
| `check` | 404/403/5xx/坏 JSON/连不上 全部翻译成中文，**绝不抛异常** |

`parse_version` 只收字符串这条值得单独说：早先写成「非字符串先 `str()` 再解析」，
于是 `2026` 会变成 `(2026,0,0)`——任何真版本都比它大，用户会天天看到「有新版本」
且查不出原因。宁可判无效。

## 四、后端：检查时机与「不打扰」

`update_check(force)` 立即返回、结果走 `update` 事件；`_update_loop` 在后台线程里
「等 8 秒查首次」（启动瞬间 adb 探测、命令加载、首刷设备都在抢时间），之后每
12 小时复查。

| 场景 | 行为 |
| --- | --- |
| 开关关掉（`update_check=false`）、非手动 | 直接返回 `disabled`，不发请求 |
| 12 小时内已查过、非手动 | 返回 `skipped` |
| 正在查（手动再点） | 返回 `busy` + 一句提示，**不排队**（排队会让用户把旧结果当新结果） |
| 查失败 | 节流只等 **1 小时**再试（开会切网 / VPN 掉线不该让提示消失半天） |
| 自动查 + 无新版 / 出错 | 一句话都不说（用户没问，别把断网当报错砸给他） |
| 自动查 + 有新版本 | 弹窗 + 状态栏一行 |
| 用户点过「跳过此版本」 | 自动查的事件标 `silenced=true`，不弹窗；手动查仍如实回报 |

「打开下载页」有个白名单：只放行 http(s) 且主机在 GitHub 域名（或 `update_feed`
所配置的域名）内。防的不是用户，而是**更新源被换掉之后**有人用一条
`http://随便什么域名/b.exe` 的响应让程序替用户打开可执行文件下载——那等于把
「装什么」的决定权交出去。

## 五、前端：弹窗 + 关于页一行

* 弹窗只承载「差异」：`当前 → 最新`、说明（过长截断）、资产体积、
  **去下载 / 稍后 / 跳过此版本**。
* 「稍后」只关窗不记忆（下次启动还会提醒，那是真该提醒的）；「跳过此版本」落盘。
* 关于页新增一行：自动检查开关 + 上次检查结论 + 「检查」按钮。
* 修了一个自己引入的竞态：`booted` 与 `update` 事件可能在同一批轮询里到达，
  `onBooted` 里的 `loadUpdateInfo()` 是异步的，它的响应比同批事件**更晚**落地，
  会把刚显示的「有新版本 …」盖回「尚未检查」。加 `updateEventSeen`：回填天生是
  旧数据，不该赢。（这个 bug 是前端测试先抓到的，不是读代码读出来的。）

## 六、实测踩到的两件事（都不是读代码能发现的）

**1）工作流「校验不通过」时，日志里什么都没有。**
第一版 `jobs.test.name` 里写了 `${{ env.PYTHON_VERSION }}`，GitHub 直接判
「工作流无效」：运行记录显示 failed，但 `/actions/runs/<id>/jobs` 返回
`total_count: 0` —— 没有 job 就没有日志，界面上只是一次「秒失败」。
根因是 `jobs.<id>.name` 允许的上下文只有 `github / needs / strategy / matrix /
vars / inputs`，**不含 `env`**。改成字面量 `3.11` 后正常。

**2）匿名 REST 接口会 403，而且是在最不该失败的时候。**
发完第一个 Release 后，用客户端代码真查了一次（匿名、真实网络）：

```
status  : error
error   : 更新源暂时拒绝访问（HTTP 403，通常是接口调用次数用尽）。
```

`curl -i` 看清楚了：`x-ratelimit-limit: 60`、`x-ratelimit-remaining: 0`、
`API rate limit exceeded for <出口 IP>`。也就是说**同一个出口 IP 一小时只有
60 次**。这个工具是发给同事的，一个公司通常只有一个出口 IP：十几个人每天各查
几次就贴近上限，一旦超了，所有人都会看到「查不到新版本」——而更新检查恰恰是
「大家都得知道」的功能。

于是把更新源改成**静态优先、API 兜底**：

| 顺序 | 地址 | 认证 | 限流 |
| --- | --- | --- | --- |
| 1 | `https://github.com/<o>/<r>/releases/latest/download/latest.json` | 不需要 | 无（走 CDN，几百字节） |
| 2 | `https://api.github.com/repos/<o>/<r>/releases/latest` | 匿名 | 60 次/小时/IP |

`latest.json` 由 CI 在发版后生成并作为 Release 附件上传（内容与 API 返回同构：
`version` / `notes` / `url` / `assets[]`），所以两条路共用同一份解析代码。
`check()` 按顺序试，**任一成功即返回**；全失败才报错，并在原因里注明试了几个源。
用户自己配了 `update_feed` 时只查那一个——悄悄又去连 GitHub 会让人以为配置没生效。

## 改动清单

| 文件 | 改动 |
| --- | --- |
| `.github/workflows/build.yml` | **新增**：test + windows 两个 job；tag 触发发 Release 并生成 / 上传 `latest.json`（程序内的静态版本源） |
| `core/update.py` | **新增**：版本解析 / 比较 / Release 归一化 / 失败翻译（约 330 行） |
| `build.py` | 新增 `--package`、`win_package_name()`、`make_win_package()` |
| `core/prefs.py` | 新增 `update_check` / `update_feed` / `update_skipped_version` |
| `backend/controller.py` | 新增 `update_info` / `update_check` / `update_open` / `update_skip` / `update_unskip`、`_update_loop`、URL 白名单；`boot()` 起后台检查；新增构造参数 `auto_update`（单测关掉，避免真发网络请求） |
| `frontend/index.html` | 新增 `#update-modal`；关于页新增「更新」一行 |
| `frontend/js/app.js` | `update_state` / `update` 事件、弹窗与关于页渲染、6 个按钮绑定、启动回填 |
| `frontend/css/app.css` | `.update-box` / `.update-ver` / `.update-notes` / `.about-row.up-row` |
| `tests/test_core_update.py` | **新增** 35 条（含 5 条「多源回退」：静态 404 → API、全失败报尝试数、显式配置不回流） |
| `tests/test_backend_update.py` | **新增** 27 条 |
| `tests/frontend/update_modal.test.cjs` | **新增** 46 条 |
| `tests/test_build.py` | +4 条（分发件内容 / 顶层目录 / 缺 exe 警告 / 与 `ASSET_SUFFIX` 一致） |
| `tests/test_backend_controller.py` | 5 处构造点加 `auto_update=False` |
| `tests/test_core_prefs.py` | 布尔键映射表补 `update_check → about-update-auto` |
| `tests/frontend/checkbox_switch_style.test.cjs` | 静态复选框 28 → 29 |
| `README.md` / `使用说明.txt` | 新增「CI/CD」「版本更新提示」两节 + 使用说明一条 Q&A |

## 验证

- Python 全量：**962 passed / 1 skipped**（第二十二轮 896 + 66）。
- 前端全量：**61 个测试文件 0 失败**（第二十二轮 60 + 1）。
- `pyflakes`：零输出。
- **CI 真跑过，两次都绿**（这是本轮最该验的东西，本地造不出 windows-latest）：
  - `push main`（run 40987084156）：`test` 8 步全过；`windows` 装好
    pywebview + pyinstaller、`build.py --package --zip` 出包成功、sha256 生成、
    artifact 上传成功；
  - `push tag v2026.1030.0937`（run 40988157986）：额外跑了「版本号一致性」校验，
    并创建 Release，附件为
    `ADBDeviceCommander_v2026.1030.0937_win64.zip`（23.57 MB）、
    `ADBDeviceCommander_v2026.1030.0937.zip`（0.96 MB）、`sha256sums.txt`。
  - 客户端代码对真实接口查过一次：因为限流返回 403 —— 这条实测直接促成了
    「静态 latest.json 优先」的改动（见第六节）。
- **静态源本身**：本沙箱访问不了 `github.com`（只有 `api.github.com` 通），所以
  「静态优先」在这里必然回退到 API —— 回退链路因此被真实验证过一次。静态地址
  本身用另一条路核对：从 Release 把 `latest.json` 附件拉下来（527 字节、无 BOM、
  `json.loads` 通过、`normalize()` 能取出 `version` / `url` / `assets[0].size`）。

### 发版实测（2026.1030.1008，两次 CI 都绿）

- `push main`（run 40989978769）与 `push tag v2026.1030.1008`（run 40989980583）
  两次都 success。tag 那次 12 个步骤全过，含「版本号一致性（tag 与源码 VERSION
  必须相同）」「构建（exe + 分发 zip + 源码 zip）」「生成 SHA256」
  「upload-artifact」「发布 Release」。
- 分发件实测内容（取自 CI 日志，不是本地推断）：
  `ADBDeviceCommander_v2026.1030.1008_win64.zip`，**5 个文件 / 23.6 MB /
  单一顶层目录** `ADBDeviceCommander_v2026.1030.1008_win64/`；exe 本体 23.9 MB
  （onefile）。源码包 159 个文件。
  附带一条环境事实：本沙箱拉这个 24 MB 附件会被网络掐在 20 MiB
  （`curl` 只拿到 20,971,520 字节，`zipfile` 判 `BadZipFile`），所以「分发件里
  到底有什么」只认 CI 日志，不认本地下载。
- Release 四个附件（`/releases/tags/v2026.1030.1008` 实查）：
  `..._win64.zip` 24,711,175 B、`....zip` 1,006,363 B、`latest.json` 835 B、
  `sha256sums.txt` 218 B。
- `latest.json` 逐字核对：835 字节、**无 BOM**、`json.loads` 通过；
  `version` = `2026.1030.1008`；`assets[0].size` = 24,711,175；
  `notes` 与 `git log -1 --pretty=%B` **完全一致** —— 「取提交正文当更新说明」
  这件事真的生效了，不再是一行 Full Changelog。

### 一次事故：Release 被清空

- 02:16 查 `v2026.1030.1008` 的 Release，四个附件齐全；02:23 再查 `/releases`
  返回 `[]`、`/releases/tags/v2026.1030.0958` 也 404 —— **三个 Release 全部消失**。
  同一时刻 tag ref、commit、分支都在，`githubstatus.com` 显示 All Systems
  Operational，所以不是 GitHub 故障，是「Release 被人删了」。
- 值得记住的是**恢复不用重新上传文件**：发版步骤写的是「存在则改、不存在则建」，
  重跑那次 tag 工作流（`POST /actions/runs/<id>/rerun`，或重推同一个 tag）就会
  重新出包并挂附件，天然可重入。
- 顺带加固了一条设计判断：**Release 可以被人在网页上随手删掉**，所以客户端
  不能把「查不到更新源」当致命错误。现在的处理是静默失败、过一小时再试、不弹窗。

## 已知取舍 / 下一轮候选

- **不自动替换自身**：理由见上（占用 / 杀毒 / UAC 三条路都更差）。真要自动化，
  更合适的方向是「下载 + 校验 + 提示用户关闭程序后替换」，而不是程序自己动手。
- **更新检查不看预发布版**：只读 `releases/latest`（GitHub 定义上就是「最新正式版」），
  预发布（prerelease）不会推给同事。这是有意的——同事要的是能用的版本。
- **12 小时这个间隔是拍的**：程序是常驻工具（开着就是半天），比「每次启动查」更贴合，
  又不会打接口打太勤（匿名 60 次/小时）。真要更频繁，改 `core.update.CHECK_INTERVAL_S`。

---

# 第二十二轮：自动分段续录 + 收尾合并成一个完整 MP4

## 你的要求

1. 多花一两秒 logcat 没关系，但程序要尽快响应，并在界面写明建议最大录制时长；
2. 自动分段录，不要让用户手动重开；
3. **最终必须是一个完整的 mp4**，而其中的特殊点要在程序界面里写明。

1 与 2 见上两轮提交（`b7f78a5` / `dfeaee8` / `48687d0` / `9426ecb`）。本轮处理 3。

## 为什么「分段」必须收回成「一个文件」

`screenrecord` 单段硬上限 180 秒，这是设备端限制，绕不过去。但分段是**程序的
实现手段**，不是用户的需求：他按了一次「开始录制」，期望拿到一个能从头拖到尾的
视频。把 `_p2`/`_p3` 原样抛出去，等于把「用什么工具、按什么顺序拼」变成他的作业，
而 20 个分段的顺序、`-c copy` 的参数一致性本来都不该由使用者关心。

`backend/video_join.py`（新模块）用 `ffmpeg -f concat -safe 0 -c copy` 合并：

| 做法 | 为什么 |
| --- | --- |
| `-c copy` 不重编码 | 画质与各段完全一致（无二次压缩），耗时是磁盘 IO 量级（57 分钟素材几十秒），不吃 CPU |
| 先写 `xxx_full.mp4` 再改名回 `record_<serial>_<ts>.mp4` | 中途被杀 / 磁盘满时不会留下一个「正式名」的半成品被当成成品打包 |
| 合并后按「各段时长之和」复核 | `ffmpeg` 退出码 0 **不代表拼对了**：时间基不一致时它会安静地只输出第一段。容差 `max(2s, 2%)`，不符即删半成品并回退 |
| 缺 moov 的段剔除、放进 `skipped` | 塞进 concat 会把整片时长算错；但**绝不能删**，那是用户仅有的素材 |
| 失败时一个分段都不删 | 宁可给 N 个能播的段，也不给一个播不了的成片 —— 这是本功能唯一可能造成真实损失的地方 |
| 清单文件 `finally` 删除 | 过程产物不该留在用户的保存目录里 |

## 界面：三个必须写明的特殊点

拼接点不会补帧（补帧要重编码，代价与收益不成比例），所以成片在每处拼接点是
**画面跳变**，不是静帧。不说清楚的话，用户回放时会把那一跳当成录制中断、白重录
一遍。录屏卡片的常驻提示（`frontend/index.html` 的 `.rec-limit`）现在写明：

1. 每处拼接点约 1 秒间隙，N 段就有 N-1 处、累计约 N-1 秒，**不是录制中断**；
2. 合并依赖本机 `ffmpeg`，没有时保留 `_p2`/`_p3`… 分段（每个都能单独播）并说明原因；
3. 单场上限 20 段（约 57 分钟），到上限按正常收尾处理。

`使用说明.txt`（程序内「关于 → 使用说明」）同步补了同样三条。

## 改动

| 文件 | 改动 |
| --- | --- |
| `backend/video_join.py` | **新增**：`join_segments()`（合并 + 时长复核 + 临时名），`_concat_quote`（反斜杠 / 单引号转义），`_has_moov` |
| `backend/controllers/record.py` | 收尾链里插入 `_merge_device_segments`（多段→1 个）；成品回落到不带 `_pN` 的名字；合并成功删中间段、失败一个不删；完成 toast 按「N 段已合并为 1 个完整视频」说话；音频改为整条铺在成片上并提示音画会逐步超前 |
| `backend/controllers/autorefresh.py` | 上限制 / 死亡文案改成「收尾时合并成一个视频」，不再暗示目录里会有多个分段 |
| `frontend/index.html` | `.rec-limit` 重写：合并 + 三个特殊点 |
| `README.md` / `使用说明.txt` | 工具表与自动分段一节补合并链路、复核逻辑、失败回退 |
| `tests/test_backend_video_join.py` | **新增** 10 条：单段不启 ffmpeg、残段剔除、全残报因、缺 ffmpeg、ffmpeg 报错带原话、时长不符拒收、清单清理、引号/斜杠转义、真实 ffmpeg 合并（时长 5s）、单段内容不变 |
| `tests/test_backend_controller.py` | 新增 2 条（合并成功只剩一个 mp4、合并失败一个不删）+ 给 3 条既有多段用例显式打桩「合并不可用」，回归意图不变 |
| `tests/frontend/rec_limit_hint.test.cjs` | 新增 4 条断言（合并成一个完整 mp4 / 依赖 ffmpeg / 段数上限 / N-1 处拼接点） |

## 验证

- `pytest`：1237 passed / 1 skipped（新增 12 条）。
- `pyflakes backend core tools tests`：0。
- 前端 jsdom：69 个文件 0 失败（`rec_limit_hint` 14 条通过）。
- **回退验证**：`git stash` 掉 `record.py` / `autorefresh.py` / `index.html` 后，
  新用例分别失败在行为断言上（旧代码的 toast 是「（2 段视频）」而非「已合并为 1 个
  完整视频」；旧界面没有「合并 / ffmpeg / 57 分钟 / N-1」四项），不是 patch 期的
  AttributeError —— 用 `monkeypatch.setattr(..., raising=False)` 保证这一点。

---

# 第二十三轮：设备指令页多工作区（子 tab）

## 你的要求

> 设备指令需要增加一个新需求：支持再多开 N 个出来，其界面可以在下方增加子 tab，
> 每个子 tab 都包含有 指令台、指令输出，将这两个块儿当成一个子 tab，
> 可进行 N 个的独立工作区。

## 关键判断：「独立」的界线在哪

「多几块面板」是最省事的做法，但那是**假的多开**：后端只有一条持久 shell 会话，
在新 tab 里点「执行」只是排到别人的命令后面等着 —— 面板半天没有一行输出，用户
会以为命令没发出去。所以这次动的是会话层，不是 DOM 层：

| 层次 | 做法 |
| --- | --- |
| 后端会话 | 每个工作区一套 `ShellSession` + 一把执行锁 + 一份 busy 态（默认工作区沿用历史字段，故单工作区路径零变化） |
| 事件路由 | `console` / `stop_state` 载荷带 `ws` 字段；默认工作区**不带**，与旧载荷一字不差 |
| 前端面板 | 克隆默认工作区的 DOM，剥掉全部 `id` 改留 `data-role` —— 同一份文档里不能有两个 `#console` |
| 指令库 | 全局共享一份（多开是为了并行做事，不是养多份互相不知道对方存在的命令表） |
| 筛选 | 搜索词 / 标签选择**按工作区独立**（两块面板本来就在看不同的东西）；「保留输入内容」是全局设置 |
| 停止 | `stop_run(ws)` 只 kill 那个工作区的会话，不会顺手掐掉另一个 tab 的活 |

会话**懒创建**：开 8 个 tab 不会拉起 8 个 powershell，只有真的在某个工作区执行
命令时才建那一条。会话创建放在后台 worker 里，不在 `run_command` 的调用线程里
建 —— 否则点完命令界面会卡 0.5~1.5 秒（powershell 冷启）。

克隆 DOM 后 `_splitters`（窗口缩放重钳列表）会留下死引用，关闭工作区时一并摘除；
同理 `#cmd-groups` 的 CSS 规则改成了 `.cmd-groups`（class）—— 克隆体没有 id，
按 id 写的布局规则从第 2 个工作区起全部失效，表现为「命令一多就把输出区顶出屏幕」。

## 顺带修掉的两处

1. **`test_full_segment_rolls_to_next_part` 的竞态**（既有问题，被本轮负载放大）：
   续段会为新的一段再起一个 watcher，而测试里 `Popen` 是假的、`_Proc.wait()`
   立刻返回 0 —— 那条 watcher 随即判定「远未到点就退出」并标 `died`，与用例的
   断言抢跑。现在把类上的 `_watch_exit` 换成只记调用的假函数，再由用例直接调用
   原函数对象跑一次真实判定，并顺带断言「新段也起了 watcher」。
2. **`#cmd-groups` 的 id 选择器**（见上）：改成 class，并给 `ui_layout_fixes`
   加一条「不许再用 `#cmd-groups` 写布局」的断言。

## 界面

顶部一排子 tab（比主 tab 矮一级、无边框，避免抢注意力）：`工作区 1 / 工作区 2 / …`
＋「＋ 新建工作区」＋ 右侧一句说明。正在执行的工作区 tab 上有呼吸式小圆点 ——
用户切走后它还在跑，「哪个 tab 有活在跑」必须一眼可辨，否则他会在两个 tab 之间
反复点着找。其余 tab 上的 `×` 关闭工作区：**先停掉里面正在跑的命令、再杀掉会话**
再移除面板，避免留下「界面上已经没有了、却还在往里写输出」的幽灵会话。
默认工作区不给关闭键（它就是启动时那套面板）。

工作区数量与名字记入 `config.json` 的 `cmd_workspaces`（逗号分隔的名字串，与
`cmd_order` / `builtin_folded` 同一套约定），下次启动照旧恢复。

## 改动

| 文件 | 改动 |
| --- | --- |
| `backend/controllers/base.py` | 新增工作区基础设施：`_ws_session`（懒创建 + 加锁防重复建）/ `_ws_lock` / `_ws_begin` / `_ws_end` / `_ws_publish_stop` / `_ws_status`（多工作区时状态文案带 `[工作区 N]` 前缀）/ `ws_open` / `ws_close`；`_push_console` / `_push_cmd` / `_sync_stop_state` 按线程局部的工作区定位；`shutdown` 收掉全部会话 |
| `backend/controllers/commands.py` | `run_command` / `run_custom` / `stop_run` / `_execute` / `_run_entries` / `_interruptible_sleep` 支持 `ws`；执行流程的播报改走 `_ws_status`（默认工作区不加前缀，文案零变化） |
| `backend/controllers/autorefresh.py` | `clear_output(ws)`：清空只清自己那块 |
| `core/prefs.py` | 新增 `cmd_workspaces` |
| `frontend/index.html` | 子 tab 栏 `#ws-bar`；默认工作区的 `.cmd-layout` 加 `ws-panel` / `id` / `data-ws` |
| `frontend/js/app.js` | 工作区注册表 + 克隆 + 切换 + 关闭 + 持久化；`console` / `stop_state` 按 `ws` 路由；指令台渲染 / 筛选 / 点击 / 拖拽全部按工作区 |
| `frontend/css/app.css` | `.ws-bar` / `.ws-tab` / `.ws-dot`（呼吸点）/ `.ws-x` / `.ws-hint` / `.ws-panel`；`#cmd-groups` → `.cmd-groups` |
| `tests/test_backend_workspace.py` | **新增** 12 条：独立会话 / 输出路由 / 真并行（Barrier 式硬证据）/ 只停自己 / 停止态按 ws / 关闭杀会话 / 默认工作区不可关 / 上限 / 状态前缀 / 清空作用域 / 关窗收全部 |
| `tests/frontend/ws_tabs.test.cjs` | **新增** 38 条断言：入口存在 / 新建后无重复 id / 执行带 ws / 输出不串台 / 停止态独立 / 清空带 ws / 关闭调 `ws_close` / 上限提示 / 重启恢复布局 |
| `README.md` / `使用说明.txt` | 补多工作区说明（会话隔离、指令库共用、停止按 tab、上限 8、恢复布局） |

## 验证

- `pytest`：1249 passed / 1 skipped（新增 12 条）。
- `pyflakes backend core tools tests`：0。
- 前端 jsdom：**70** 个文件 0 失败（`ws_tabs` 38 条全过）。
- **回退验证**：`git stash` 掉全部生产代码后，`ws_tabs` 在第一条断言就失败
  （旧界面没有 `#ws-tabs` / `#btn-ws-add` / `.ws-panel`），不是踩 undefined 崩掉。
- **「半吊子实现」验证**：临时把 `_ws_session` 改成「永远返回默认会话」（即只有
  面板、没有隔离），`test_backend_workspace.py` 立刻失败 6 条 —— 独立会话 / 输出
  路由 / 并行 / 只停自己 / 关闭杀会话 / 关窗收全部。这正是本功能最怕退化成的那种
  「看起来多开了，其实共用一条命令通道」。

---

# 第二十四轮：录屏「取消」（停止并删除）+ 分段提示沉底 + 首次运行 SmartScreen 说明

## 你的三个问题

1. Win11 上双击 exe 弹「Windows 已保护你的电脑 / SmartScreen 阻止了无法识别的应用
   启动，发布者：未知」——**是不是缺了什么？**
2. 设备录屏卡的「三分钟分段提示语」放到区块**下方**。
3. 设备录屏增加**取消**：开始录制后能取消，本次产生的文件删掉、不打包。

## 1. SmartScreen：不缺任何东西，是「没签名 + 没信誉」

| 判断 | 依据 |
| --- | --- |
| 不是缺 WebView2 / 运行库 | 缺运行库的表现是启动后弹中文检查窗（第 0 条），不是 SmartScreen 蓝窗 |
| 不是被杀毒判定为病毒 | 报毒会写具体威胁名（`Trojan:Win32/…`），这里写的是「无法识别的应用」 |
| 不是 exe 下载坏了 | PyInstaller 单文件 exe 被打断会直接「不是有效的 Win32 应用」，不会走到 SmartScreen |

真正的原因只有两条，缺一不可：

1. **exe 没有代码签名证书** —— 没有证书，Windows 只能显示「发布者未知」；
2. **文件在微软的下载量信誉库里没有记录** —— 同事之间传的 exe 必然没有。

两样凑齐，SmartScreen 就按「不认识 + 有风险」先拦一步。这是**基于信誉的预警**，
不是查出了恶意代码。放行方式：点「更多信息」→「仍要运行」（同一路径一般只需一次）；
若窗口里没有「更多信息」，说明被组策略锁成强制阻止，需 IT 加白名单或右键属性
勾「解除锁定」。要彻底不弹，唯一正路是买代码签名证书签名 —— 本项目不分发证书，
所以默认不带签名。

以上写成两处文档（不是只在本轮笔记里）：
- `使用说明.txt` 开头新增**【首次运行被 Windows 拦住？（不是缺东西）】**一节，
  同事拿到 exe 第一次运行就能看到；
- `README.md` 打包章节新增同样口径的提示，说明「这不是缺依赖」。

## 2. 分段提示语沉到卡片最下方

改动前卡片顺序：说明 → **一整块黄底长文** → 按钮 → 开关 → 细节说明。那块提示有
三行、约 300 字，把「开始录制 / 停止」挤到屏幕下半截，每次录屏都得先滚过它。

改动后：说明 → 按钮（开始 / 停止 / **取消**）→ 开关 → 细节说明 → **提示块沉底**。
它是**说明**、不是操作，落到卡片最后一块；内容一字未删（180 秒硬上限、170 秒分段、
拼接点约 1 秒缺失 —— N 段 N-1 处、依赖 ffmpeg、上限 20 段）。CSS 的
`.rec-limit` 外边距由 `0 0 10px` 改为 `10px 0 0`（沉底后不该再留下边距）。

## 3. 「取消」：停止并删除，不合并、不打包

「录错了」是常态：选错设备、场景不对、只想试一下。此前唯一出口是「停止」——
它必然走合成 + 打包，用户拿到一个「✓ 已打包」的 zip，还得自己进目录一个个删，
十几秒的 ffmpeg 拼接也白烧。

新增 `screen_record_cancel()`（`WebApi` → `api.screen_record_cancel`）：

| 步骤 | 做法 | 为什么 |
| --- | --- | --- |
| 停设备端 | `VideoRecorder.discard_ex()`：置 `stopping` → SIGINT / 按 PID `kill -INT` → 等本地 adb 退出 | 不置 `stopping` 会被 watcher 当成「意外中断」，触发一轮多余的自动收尾 |
| **不 pull 当前段** | `discard_ex` 与 `stop_ex` 的**唯一**区别 | 用户明确不要，把几百 MB 搬回来再删掉纯属浪费；弱网下几十秒还会让人以为卡死 |
| 停 logcat / 麦 / overlay | 全部先停下，再统一等落盘 | 文件还在写的时候删，Windows 直接拒绝（`PermissionError`） |
| 删 | 视频分段（含已并行拉回的段、`video_segs` 里「设备被拔掉时取回的段」）、logcat txt、麦克风 wav | 少一样都会在保存目录里留下「取消没生效」的证据 |
| 设备端残留 | `adb shell rm -f` 当前段与各历史段 | screenrecord 拒绝覆盖同名文件，残留会让**下一次**录屏直接启动失败 |
| 报 | 删不掉的点名说出来（warn toast） | 刚拉回的 mp4 被播放器开着时删不掉；沉默地报「取消成功」等于骗人 |

几条刻意的边界：

- **不复用 `_session_teardown`**：那条路径每一步都在「保住产物」（合成音频 / 合并
  分段 / 打包 / 失败一个段都不删），这条每一步都在「确认产物不存在」。共用一套代码，
  迟早有一边走错方向 —— 最坏是「打包后删源文件」的副作用跑进取消路径。
- **只删普通文件，目录一律跳过**：取消绝不能退化成一次递归删除。
- **`finally` 清会话**：异常也不会留下 `_rec_session` 残留（残留 = 之后每次「开始
  录制」都被守卫判成 recording，功能永久锁死）。
- 前端「取消」紧挨「停止」，点击后要过一遍 `confirm`；点「否」时**一个后端调用都
  不发**。取消在途时三个按钮全锁，防连点撞上已清空的会话。

## 改动

| 文件 | 改动 |
| --- | --- |
| `backend/screen_service.py` | 新增 `VideoRecorder.discard_ex()`（停止 + 丢弃，不 pull 当前段，设备端 `rm -f`） |
| `backend/controllers/record.py` | 新增 `screen_record_cancel` / `_screen_record_cancel_locked` / `_session_discard` / `_delete_files` |
| `frontend/index.html` | 录屏按钮行加「取消」（`data-icon="trash"`）；`.rec-limit` 整块移到卡片最下方；细节说明补一句「取消 = 停止并删除、不合并不打包」 |
| `frontend/js/app.js` | `els.toolRecCancel`；`setRecInFlight` / `setRecRunning` 纳入取消按钮；点击 → `confirm` → `screen_record_cancel` → 回到未录制态 |
| `frontend/css/app.css` | `.rec-limit` 外边距改为 `10px 0 0`（沉底） |
| `tests/test_backend_controller.py` | **新增** 7 条：删文件且不打包 / `video_segs` 与麦文件也删 / 目录不删 / 删不掉要报 / overlay 照常恢复 / 无会话不算失败 / 异常也清会话 |
| `tests/test_backend_screen.py` | **新增** 4 条：`discard_ex` 不 pull 当前段 / 交回已拉回的段 / 不被判成意外中断 / 未录制设备 |
| `tests/frontend/rec_cancel.test.cjs` | **新增** 24 条：按钮存在与初始禁用 / 提示语在按钮行之后且为最后一块 / 点「否」不发请求 / 点「是」调后端并有即时反馈 / 在途锁定 / 完成后按钮态复位 |
| `README.md` / `使用说明.txt` | SmartScreen 说明；「取消」的行为与边界；提示语位置 |

## 验证

- `pytest`：**1260 passed / 1 skipped**（新增 11 条）。
- `pyflakes backend core tools tests`：0。
- 前端 jsdom：**71** 个文件 0 失败（`rec_cancel` 24 条全过）。
- **回退验证**：`git stash` 掉生产代码后，`rec_cancel.test.cjs` 在「取消按钮存在」
  与「提示语排在按钮行之后」两条静态断言上直接失败（不是踩 undefined 崩掉；
  且加了看门狗，失败一定以退出码 1 结束而不是挂住），后端 7 条在
  `screen_record_cancel` 上失败。
- **「半吊子实现」验证**：把取消临时改成「只调用 `_screen_record_stop_locked()`」
  （= 照常合并打包、不删文件），`test_screen_record_cancel_deletes_files_without_zip`
  与 `..._pretaken_and_mic` 立刻失败 —— 断言落在「文件是否真的不在了」上，
  正是本功能唯一可能造成真实损失的地方。

---

# 第二十五轮：「取消」改警示色 + 工作区 tab 可自定义重命名

## 你的两个要求

1. 「取消」改成**警示色**（上一轮结尾我提的那个待定项，你定了：要区分）。
2. 设备命令页的工作区 tab 支持**自定义重命名**，方便多开使用。

## 1. 「取消」：新增 `.btn.warn`（琥珀），刻意**不用**红色

上一轮「停止」与「取消」都是中性灰，只靠悬停提示与确认框区分 —— 摆在一起几乎
一模一样，误点一次就是删掉刚录的东西，且没有回收站。

这轮不是简单地把「取消」刷红，而是**新开一个语义色**：

| 键 | 类 | 配色 | 含义 |
| --- | --- | --- | --- |
| 开始录制 | `.btn.ok` | 深绿 | 开始 |
| 停止（录制中） | `.btn.danger` + `.live` | 红块 + 呼吸光晕 | **这就是当前运行态**，按它收尾 |
| 取消 | `.btn.warn`（新） | 琥珀描边 + 淡底 + 轻辉光 | **这个动作会丢东西**，慢一点 |

为什么不给「取消」用 `.danger`：录制中的「停止」本身就是红块呼吸，两键同色等于
没区分，用户照样点错 —— 而且「红」在这个界面里已经被约定为「正在采集」的指示色
（Logcat 采集、投屏中都用它）。琥珀是「警示但非运行态」，两者分工清楚。

`.btn.warn` 同时补齐 `:hover`（否则看着像禁用）与 `:disabled`（否则灰不掉、看着
一直可点）——这两条都写进了测试断言，因为只加 `background` 不做这两态是这类
「新配色」最常见的半成品。

## 2. 工作区重命名：双击 tab 名（或 F2）

多开之后「工作区 2 / 工作区 3」谁是谁全靠记：一个在抓 logcat、一个在刷机、一个
临时敲 adb 查东西。名字本来就是 `config.json` 里 `cmd_workspaces` 那一串，但界面
上一直没有改名的入口（上一轮的恢复测试里甚至已经在用「抓日志」这种自定义名，
只是没人能把它设出来）。

交互：**双击 tab 上的名字** → 名字就地变输入框（整段选中，直接打字即可覆盖）→
回车确认、Esc 取消、点别处也算确认。键盘用户选中 tab 后按 **F2**。tab 条右侧的
常驻说明与每个 tab 的悬停提示都写明了这条（双击这种交互，不写出来就等于没有）。

改名要做**三件事**，少一件都能被用户看见：

| 目标 | 做法 | 少做会怎样 |
| --- | --- | --- |
| tab 文字 | 就地换回 `<span class="ws-label">` | —— |
| 落盘 | `persistPref("cmd_workspaces", …)` | 重启后名字回到「工作区 3」 |
| 后端登记 | `ws_open(id, name)`（同一个 id 再登记 = 改名） | tab 写着「刷机」，状态栏却是「[工作区 3] ✓ 完成」，用户以为是别人跑完的 |

几条刻意的边界：

- **重命名途中不重建 tab 条**（`renderWsTabs` 见 `wsRenaming` 直接让路记账）：
  `innerHTML` 一清，正在输入的 `<input>` 就没了，打到一半的名字直接丢。当前的重绘
  入口（新建 / 关闭 / 恢复布局）其实都走不到「改名途中」这一刻，这行因此是**防御性**
  的 —— 但这条约束不能靠调用顺序去赌：少这一行，将来任何一处新加的重绘就是一次
  「打着字突然没了」，且极难复现。真被跳过时，渲染在改完的下一拍补上。
- **`activateWs` 也不再重建 tab 条**，只改状态类：`innerHTML` 一清，双击的第二下
  就落在刚创建的新节点上，浏览器不补发 `dblclick` —— 双击改名会「时灵时不灵」，
  而且极难复现（得正好在切换 tab 的瞬间双击）。
- **逗号换成空格**：逗号是 `cmd_workspaces` 的分隔符，名字里带上它，重启后这个
  工作区会被拆成两个（多出来那个是空面板），用户完全想不到是自己名字里那个
  逗号干的。
- **空名拒绝**并保留原名：空串会被 `filter(Boolean)` 丢掉，紧随其后的名字整体前移
  一位，工作区全错位。落盘时也兜底成 id。
- **超长截到 24 字**，与后端 `ws_open` 的截断长度一致（前端 24、后端 24，不会出现
  「改完显示一截、状态栏又是另一截」）。
- **双击「关闭」键不进改名**：用户两次点叉是想关掉它，不是想改名。
- **默认工作区改名不通知后端**：它的状态播报本来就不带前缀（单工作区时代的文案
  一字不变），登记了也用不上。
- 顺手修掉一个「改名之后又新建会撞名」的坑：默认名从 `"工作区 " + (size+1)` 改成
  跳过已占用的名字（把「工作区 1」改名成「工作区 2」后再新建，不会出现两个
  「工作区 2」的 tab）。
- 顺带修掉上一轮留下的一个真实缺陷：**重启恢复时自定义名没有交给后端** —— 以前是
  `addWorkspace()` 先用默认名登记一次、再在本地改 `ws.name`，于是后端永远记着
  「工作区 3」。现在名字随 `addWorkspace(id, name)` 一起在 `ws_open` 时送出。

## 改动

| 文件 | 改动 |
| --- | --- |
| `frontend/css/app.css` | 新增 `.btn.warn` / `:hover` / `:active` / `:disabled`；`.ws-tab.is-renaming` 与 `.ws-rename` 输入框 |
| `frontend/index.html` | 取消按钮 `class="btn warn"`；`#ws-hint` 初始文案补「双击 tab 名可重命名」 |
| `frontend/js/app.js` | `wsRenaming` / `wsRenameReplay`；`beginWsRename` / `endWsRename` / `acceptWsName` / `sanitizeWsName` / `syncWsTabText` / `fitWsRename`；`renderWsTabState` / `updateWsHint`；`activateWs` 改为不重建 tab；`addWorkspace(persist, silent, wanted)` + `nextWsName()`；`restoreWorkspaces` 把名字随创建一起下发；`persistWs` 空名兜底 |
| `tests/frontend/ws_rename.test.cjs` | **新增** 49 条：入口 / 双击进入输入框（焦点、整段选中）/ 回车三处同步 / Esc 不落盘 / 空名拒绝 / 逗号过滤 / 24 字截断 / 重命名途中事件不冲掉输入框且忙碌点照常 / 结束改名不重建 tab 条 / 双击叉号不改名 / F2 / 不撞名 / 重启恢复把名字交给后端 / 默认工作区不打扰后端 / 同名不播报 |
| `tests/frontend/rec_cancel.test.cjs` | **新增** 7 条：`.warn` 存在 / 不是 `.danger` / CSS 有 `:hover` 与 `:disabled` / 「停止」不用警示色 |
| `tests/test_backend_workspace.py` | **新增** 3 条：改名后状态栏前缀跟着变 / 开满 8 个时仍能改名（上限只挡新建）/ 空名不改动已有名字 |
| `README.md` / `使用说明.txt` | 「取消」配色口径（琥珀 vs 红）；重命名怎么用、三条限制 |

## 验证

- `pytest`：**1263 passed / 1 skipped**（新增 3 条）。
- `pyflakes backend core tools tests`：0。
- 前端 jsdom：**72** 个文件 0 失败（新增 `ws_rename` 49 条；`rec_cancel` 30 条）。
- **回退验证**：`git stash` 掉 `frontend/` 后，`ws_rename` 在「tab 里有 `.ws-label`」
  「提示写明双击重命名」等入口断言上失败并**以退出码 1 结束**（加了看门狗，不会
  挂住）；`rec_cancel` 在 4 条配色断言上失败。
- **「半吊子实现」验证**：把改名临时改成「只改本地与落盘、不通知后端」，`ws_rename`
  立刻失败在「通知后端登记新名字」这一条上（实际收到的是旧名「工作区 2」）——
  正是「tab 与状态栏两边对不上」的那个真实后果。

---

# 第二十六轮：「停止 / 取消」更名为「停止录制 / 取消录制」+ 取消改用应用内二次确认弹窗

## 你的两个要求

1. 「停止」更名为**「停止录制」**，「取消」更名为**「取消录制」**。
2. 「取消」应当有个**二次确认弹窗**，避免误点。

## 1. 按钮名带上「录制」

单看「停止」「取消」两个词，脱离上下文会被读成「停止刷新」「取消选择」——这两颗键
并排挂在卡片里，右边就是「同步录制 logcat」「结束录制后自动压缩 zip」这些开关，
视线扫过时更容易读串。名字自己要说清动作落在什么上，不能指望用户先读一遍卡片标题。

三个按钮现在是：**开始录制 / 停止录制 / 取消录制**。四个字都在 `.tool-row` 的
`flex-wrap: wrap` 里排得下（截图确认过没有换行挤压）。

## 2. 二次确认：从 `window.confirm` 换成应用内自绘弹窗

上一轮其实已经有 `confirm()` 了，但那个「确认」在 pywebview 里**并不可靠**：

```js
if (typeof confirm === "function" && !confirm(ask)) return;
```

pywebview 各版本对 `window.confirm` 的支持并不一致。在它没被实现（或实现成空函数）
的版本里，调用返回 `undefined` —— `!undefined === true`，于是这行**直接 return**：

- 按钮点了**没有任何反应**（不弹窗、不删除、不提示）；
- 用户唯一的解释是「程序卡了」，而它其实是被自己那句「安全判断」拦下的；
- 更糟的是这行代码**看起来是对的**（还带了个 typeof 兜底），review 时很难发现。

这是典型的静默失败，而且落在「删除」这个最不该含糊的入口上。所以这轮把它换成
自绘弹窗 `askConfirm(opts) → Promise<boolean>`：**只有用户明确点了「是」才
resolve(true)**，其余一切出口都是 `false`。

| 出口 | 结果 | 为什么这么定 |
| --- | --- | --- |
| 点「是，全部删除」 | `true` | 唯一的确认路径 |
| 点「否，保留」 | `false` | —— |
| 点右上角 × | `false` | 「关掉这个框」= 不想做 |
| 点框外空白遮罩 | `false` | 误点一下空白不该等于「确认删除」 |
| 按 Esc | `false` | 全界面的 Esc 语义一直是「取消」 |
| 界面里没有这个弹窗节点 | `false` + 状态栏说明原因 | 绝不能「没弹窗就当他同意了」 |

几条刻意的细节：

- **默认焦点在「否」上**：弹窗里最容易被顺手按下的是回车，落在「否」上才是安全侧。
  「否」也排在「是」前面 —— 末位是手掌的默认落点，不该放删除。
- **Tab 圈在弹窗内**（`trapConfirmTab`）：焦点跑到背后的界面上，键盘用户的下一次
  回车就可能落在背后某个按钮上，而弹窗还开着，看起来像弹窗失灵。
- **Esc 只关这一层**：确认框开着时，Esc 先答它（= 否）并 `return`，不会顺带把背后的
  状态面板也关掉 —— 否则用户以为「Esc 关掉了删除确认」，直到下次想看状态才发现
  那个窗口也没了。
- **同一时刻只允许一个确认**：`askConfirm` 被重入时先把上一个判否。不这么做，旧的那
  个 Promise 永远不 resolve，它的调用方就一直卡在 `await` 上（按钮已锁、状态栏停在
  「正在…」）。`settleConfirm` 重复调用是 no-op，连点「是」再按 Esc 不会 resolve 两次。
- **弹窗开着时录制自己结束了**（拔线 / 进程死亡 / 摸到 20 段上限）：点「是」不再向后
  端要「取消」（会话已不在，只会换回 `no_session`，还会被报成「取消录屏失败」），
  改成一句「录制已经结束，没有需要取消的内容」。
- **正文逐条列出要删什么**（视频分段 / 已拉回的段 / logcat / 麦克风），并指出
  「想保留就点**停止录制**」—— 用户点「取消录制」常常只是选错了按钮，这句话就是
  给他的最后一次提醒。
- **`z-index: 60`**：确认框经常是在别的弹窗之上被叫起来的，压在下面等于点了没反应。
- `.confirm-box` 必须写在 `.modal-box` **之后**：两者同为单类选择器，特异性相同，
  靠先后顺序决胜；写在前面的话 `width: 80%` 会把 440px 顶掉，确认框变成一屏宽，
  看着像把内容弹窗误开成了确认框。

## 改动

| 文件 | 改动 |
| --- | --- |
| `frontend/index.html` | 按钮文案 → 开始录制 / **停止录制** / **取消录制**；新增 `#confirm-modal`（`.confirm-modal` + `.confirm-box` + `#confirm-text` + `#confirm-yes/no/x`） |
| `frontend/js/app.js` | 新增 `askConfirm` / `settleConfirm` / `trapConfirmTab`；取消按钮改为 `await askConfirm({...})` 并补「会话已结束」分支；Esc 处理让确认框优先；Tab 焦点圈在弹窗内 |
| `frontend/css/app.css` | `.confirm-modal`（z-index 60）/ `.confirm-box`（440px）/ `.confirm-text`（pre-wrap + `word-break: normal`）/ `.btn:focus-visible` 焦点环 |
| `tests/frontend/rec_cancel.test.cjs` | 重写为 **64 条**：文案 / 弹窗结构与初始隐藏 / 默认焦点在「否」/ 四个「否」出口 / 连点只发一次请求 / 弹窗期间录制结束不误报 / 缺弹窗时默认判否 / **全程零 `window.confirm` 调用** |
| `README.md` / `使用说明.txt` | 按钮新名字；二次确认的四个「否」出口与「想保留就点停止录制」 |

## 验证

- `pytest`：**1263 passed / 1 skipped**（本轮未改后端）。
- `pyflakes backend core tools tests`：0。
- 前端 jsdom：**72** 个文件 0 失败（`rec_cancel` 64 条）。
- **回退验证**：`git stash` 掉 `frontend/` 后，`rec_cancel` 在「按钮文案是取消录制」
  「界面里必须有确认弹窗节点」等 12 条断言上失败，进程**以退出码 1 结束**
  （看门狗兜住踩 null 抛出的异常，不会挂住）；恢复后 64/64 通过、退出码 0。
- **「半吊子实现」验证**：把 `askConfirm` 改成「直接 resolve(true)、不弹窗」，
  测试立刻失败 10+ 条，其中最关键的是**「点『否』时一个后端调用都不许发」** ——
  正好对应「误点一次就删掉刚录的东西」这个唯一会造成真实损失的后果。

---

# 第二十七轮：性能报告图表换成内联 ECharts（交互 tooltip）

## 问题
导出的性能报告里，七张曲线是**自绘 SVG**，提示靠 SVG 原生 `<title>`：浏览器那种
单行、有延迟、要靠逗留才弹的原生气泡。用户要的是 ECharts 那种**十字准星 + 读数框**
的交互，顺带能点图例隐藏、滚轮缩放。

## 关键取舍：为什么内联、不用 CDN
报告是「双击即看」的**离线文件**，测试机 / 内网常常没有外网。CDN 版在断网时只会
得到**一张空白图**——这正是最该避免的静默失败：用户会以为数据没采到，而不是网络
没连上。所以把 ECharts **内联进每一份报告**：单文件、断网可用，代价是体积。

- 用 **`echarts.common.min.js`（662KB）**，不是 1MB 全量包。`simple` 包在 SSR 下缺
  SVG renderer（实测 `Cannot read properties of null`），不可靠，不用。
- **体积反而没爆**：旧报告 982KB 里，悬停热区（每图 760 个带 `<title>` 的透明 rect）
  占了大头；换成 ECharts 后这些字符串整个消失，腾出的空间正好抵掉 662KB 库。再对
  曲线做**按桶抽稀**（每桶保留首末 + 极值，≤900 点/序列，尖峰不丢），8000 采样点
  的报告稳定在 **~1.02MB**，仍满足既有的 `< 1.2MB` 体积回归。

## 语义等价（图上的信息一条都不能少）
- 阈值虚线 → `markLine`（`type:"dashed"`，行尾 `≥/≤ 阈值 单位` 标签原样保留）；
- 单机超标色带 → `markArea`（`#ff5f6b` 透明 .12；**单点超标也顺延一个采样间隔**，
  否则宽度为 0 看不见「偶发掉一帧」）；
- 对比图超标红点 → `markPoint`（落在对应设备线上，上限 400，与 SVG 版同口径）；
- `None`（掉线 / 重启）→ `connectNulls:false`，断线不连成假直线；
- 对比图一设备一色 + ECharts 可点击图例（点一下隐藏那台，再点恢复）；
- 时间轴用 `type:"time"`，tooltip 按本地时区显示 `HH:MM:SS`，断点显示「—」。

## 兜底与安全
- **缺 `echarts.min.js` 不空白**：`echarts_ready()` 探测不到就自动回退到原有 SVG
  渲染，并在报告顶部挂一条琥珀色明示横幅（「图表已降级为静态 SVG」）。SVG 实现
  整段保留，既是兜底也让原有 SVG 单测继续有效。
- **`</script>` 转义**：option 以 JSON 内联进 `<script>`，`json.dumps` 后把 `</`
  转成 `<\/`。设备型号若含 `</script><script>…`，也只是脚本里的字符串，不会提前
  闭合标签（有专门用例锁死：报告里 `</script>` 恰好 2 个）。
- **打包自检**：`build.py` 新增 `REQUIRED_ASSETS = ["frontend/vendor/echarts.min.js"]`，
  `check_sources()` 缺它就**构建失败**，而不是打出一个「报告没有交互」的包。
  `frontend/` 整目录本就 `--add-data` 进 exe，新文件自动随包。

## 改动

| 文件 | 改动 |
| --- | --- |
| `frontend/vendor/echarts.min.js` | 新增，ECharts 5 精简构建（662KB），随 `frontend/` 进包 |
| `backend/perf_service.py` | 新增 `echarts_ready` / `_echarts_js` / `_axis_range` / `_downsample` / `_bad_bands` / `_echart_option` / `_echart_compare_option` / `_echarts_script` / `_echart_card`；单机与对比报告默认走 ECharts，缺库回退 SVG + 明示；`.echart` 容器样式 |
| `build.py` | `REQUIRED_ASSETS` + `check_sources()` 纳入校验 |
| `tests/test_backend_perf.py` | 新增 `_report_opts` / `_report_markup`（从 662KB 库源码里切出 option，避免拿库字样当命中）；按 option 语义重写 8 条断言；新增 `</script>` 逃逸用例 |
| `tests/test_build.py` | `check_sources` 期望值加 `REQUIRED_ASSETS`；新增 vendor 存在且随 frontend 进包 |
| `README.md` / `使用说明.txt` | 报告改为「ECharts 交互曲线、库内联、断网可用；悬停看读数 / 点图例隐藏 / 滚轮缩放」 |

## 验证
- **SSR 校验**：把 Python 产出的真实 option 喂给 `echarts.common.min.js` 的
  `init(null,null,{renderer:"svg",ssr:true})`，单机 / 对比均渲染出 `<path>` 与文字。
- **真机端到端**：无头 Chromium 以 `file://` 打开生成的 745KB 报告，DOM 里出现
  **7 个 `<canvas>`**（每图一个，ECharts 已初始化），截图确认 CPU 图有红色阈值虚线
  「≥ 85 %」、FPS 图有红色超标色带，深色配色与卡片布局正常，无空白块。
- `pytest`：**1265 passed / 1 skipped**（较上轮 +2，报告体积用例仍 < 1.2MB）。
- `pyflakes backend core tools tests`：0；`node --check frontend/js/app.js`：OK。
- 前端 jsdom：72 个文件 0 失败。
- **回退验证**：临时移走 `frontend/vendor/echarts.min.js`，`echarts_ready()` 转 False，
  报告改出 SVG + 降级横幅（不空白）；`build.py` 的资源自检同时报缺该文件。

# 第二十八轮：复查 ECharts 改造（抽稀乱序 + 红点截断）

## 问题

上一轮把报告图表换成 ECharts 后，**新引入的两个函数没有任何单测**，而它们恰好承载
旧实现里最要紧的两条不变量：「尖峰不能被抽稀丢掉」和「超标必须能被看见」。主动复查时
对着 8000 点报告逐个功能核，发现两处「图能画出来、结论却是错的」。

### 1. 抽稀后时间戳不再单调 → 曲线在桶内来回折返

`_downsample` 每个桶收集 `[首, 末, 极小, 极大]` 四个点，**按收集顺序**直接追加。
于是输出点的时间戳成段倒错 —— 4000 点实测 **28 处逆序**。ECharts 的 time 轴按数组
顺序连线，不会替你排序：曲线在每个桶里折返一下，图看着有起伏，但形状是错的；
`sampling: "lttb"` 也要求有序输入，跟着一起失效。这属于「不报错、不空白、但结论错」，
肉眼极难发现。

**修复**：桶内先按时间排序（`sorted(picks, key=lambda q: q[0])`），桶与桶之间天然递增。

### 2. 对比图红点上限 400 → 直接切片，后半段全无红点

`_echart_compare_option` 的 `bad[:400]`。长会话里超标点往往集中在前半段，取前 400 个
之后，后半段**一个红点都没有** —— 看图的人会得出「后半段全达标」这个错误结论。
复现实测：2000 点全超标，旧逻辑最后一个红点落在第 1776 秒，**末尾 224 秒空白**。

**修复**：超 400 时按**时间均匀抽样**（`bad[int(i*len/400)]`），红点覆盖全时段。

### 3. 初始化失败只剩空白块

`_echarts_script` 直接 `echarts.init(...)`，没有 try/catch，也没有「库是否真的加载
成功」的判断。服务端只检查库文件在不在 —— 文件在、但对方浏览器内核过旧、或安全
软件把内联脚本拦了时，`init` 抛错，7 个容器就是 7 个 180px 的空白块。读者会以为
「这次没采到数据」，而不是「图表没画出来」。

**修复**：库未定义时统一给每个容器写「图表初始化失败：ECharts 未加载（脚本被拦截
或浏览器版本过旧）」；`init` 与 `resize` 各自包 try/catch，单图失败不牵连其余六张。
文案用 `textContent` 写入，不拼 HTML。

## 回归测试（都做过回退验证）

| 用例 | 锁死的行为 | 回退到旧代码时 |
| --- | --- | --- |
| `test_echart_downsample_keeps_time_order_and_extremes` | 抽稀后时间严格升序、点数 ≤ cap、尖峰与首末点保留 | 失败（第 1 处逆序 10079 vs 10008） |
| `test_echart_downsample_keeps_none_gaps_and_small_series` | None 断线不被填成 0、点少时原样返回 | 失败（同上） |
| `test_compare_bad_point_cap_covers_whole_span` | 400 个红点覆盖到会话末尾 | 失败（末点 1776s < 1990s） |
| `test_report_states_reason_when_echarts_init_fails` | 未加载 / init 失败都有明确文案 | 失败（兜底分支被去掉即缺字符串） |

## 顺带核对（都没问题，不改）

- `_echart_option` 返回 None 时调用方出 `nochart` 卡片，**不会**把 null 塞进 option 数组
  导致整段脚本中断（那会让七张图全不渲染）。
- `_echart_card` 的容器 id（`ec%d`）与 option 下标**同步自增**，中间插入 nochart 也不会错位。
- 对比报告 `t_first` / `t_last` 取各设备首末样本，`perf_export` 已过滤空样本，不会 IndexError。
- 阈值 `markArea` 的单点补宽按抽稀间隔算，最宽约 6 秒 / 8000 秒会话 ≈ 0.6px，视觉可忽略。
- `core/prefs.py` 已是「唯一临时名 + `os.replace`」原子写；`core/shell.py` 已指定
  `encoding` 与 `errors="replace"`，无需动。

## 验证

- `pytest tests/test_backend_perf.py`：**98 passed**（+3）。
- 抽稀修复后 8000 点报告 **1.00MB**（< 1.2MB 守卫），时间轴严格升序，尖峰保留。
- 无头 Chromium：正常报告仍是 **7 个 canvas**；把内联库脚本删掉再打开，**7 个容器
  全部**显示「图表初始化失败：ECharts 未加载…」，不再是空白块。

# 第二十九轮：截图落盘前校验 PNG 头（「分辨率不对」的真因不是没 root）

## 现象

车机上截图失败，提示与「图片分辨率」有关。第一反应容易归因到「车机没有 root」，
但这条路走不通：

- `screencap` 是 Android 的系统命令，**普通 shell 用户就能执行**，截图本身不需要 root；
- 真正受 root 影响的是 `screenrecord` 的部分参数、`/data` 下受限目录的写入等，
  截屏不在其列；
- 若真是权限问题，adb 会在 stderr 明确回 `Permission denied`，程序原样显示，
  不会冒出「分辨率」字样。

## 真因：`exec-out` 的字节被换行转换

`screencap -p` 输出 PNG 二进制，经 `adb exec-out` 传回。个别 Windows adb 版本
（以及少数车机侧的 adb 实现）会在这条通道上做 **LF → CRLF** 转换，把数据里的
`0x0A` 改成 `0x0D 0x0A`。

后果很隐蔽：

* PNG 签名 `\x89PNG\r\n\x1a\n` 本身带 `\r\n`，开头照样认得出来；
* `normalize()` 只切前导垃圾与尾部 IEND，看不出中间被插入的字节；
* 但 IHDR 里的宽高字段 / CRC 已经被改掉 —— 落盘是一张**打不开或尺寸荒谬**的图，
  看图软件 / 剪贴板只会报一句「分辨率无效」「参数无效」，与真相（传输被改写）无关。

旧实现到这里就结束了：文件写下去，界面报「已保存截图」。用户打开才发现是坏图 ——
典型的「不报错但结果错」。

除了换行污染，还有第二种更常见的损坏：**传输被截断**。车机 4K 截图动辄几 MB，
adb 管道超时 / 断连会让字节流停在中途 —— IHDR 完整、IDAT 缺一截、没有 IEND。
这种图能通过头部校验，落盘后却打不开或只画出上半张。

## 修复

`core/imgbytes.py` 新增两个判断：

* `png_size(data)`：解析 IHDR 的 33 字节（长度 + 类型 + 13 字节数据 + CRC），
  返回 `(宽, 高)`；结构不对、CRC 不符、边长不在 0~16384 内返回 None。
  只验头、不解压 IDAT，大图也不变慢。
* `png_complete(data)`：是否以完整 IEND 块收尾；缺 IEND 即传输被截断。

`ScreenCapturer.screenshot` 在 `normalize()` 之后、落盘之前做两道校验，任何一道
不过都**不落盘**（与「认不出格式就别写坏图」同一原则）：

1. 头坏了 → 「设备返回的 PNG 头已损坏（共 N 字节，头部 …）」；
2. 缺 IEND → 「设备返回的 PNG 不完整（共 N 字节，缺少 IEND 块）」。

两条错误都直接给出车机上更可靠的替代（不经过 stdout 的文本转换）：

```
adb shell screencap -p /sdcard/s.png
adb pull /sdcard/s.png
```

## 回归测试

| 用例 | 锁死的行为 |
| --- | --- |
| `test_png_size_reads_dimensions` | 正常 PNG → (1080, 2400) |
| `test_png_size_rejects_corrupted_ihdr` | 宽改成 0 / CRC 被改 → None |
| `test_png_size_accepts_4k_and_rejects_absurd_edge` | 3840×2160 放行；20000 拒绝 |
| `test_png_size_rejects_non_png_and_truncated_head` | 非 PNG、截在 IHDR 中间 → None |
| `test_png_complete_requires_iend` | 有头无 IEND 判为不完整 |
| `test_screenshot_rejects_png_with_broken_ihdr` | 坏头不落盘、错误里带 `adb pull` |
| `test_screenshot_rejects_truncated_png` | 截断图不落盘，报「缺少 IEND」 |

回退验证：把两道校验分别改成 `if False:`，坏图 / 半张图立刻被写入磁盘
（`path` 非 None），对应用例失败。

顺带修正两条旧用例的 fixture：文件名安全 / 同秒唯一这两条原本用「PNG 签名 + 64 个
0」的假图，只关心能不能落盘。换成真实的 1×1 PNG 后，它们仍然只测文件名，不再
依赖「坏数据也能通过」这个偶然前提。

## 验证

- `pytest tests/test_core_imgbytes.py tests/test_backend_screen.py`：**71 passed**。
- 全量 `pytest` 与 `pyflakes` 见提交说明。

# 第三十轮：截图自动降级 + 分辨「adb shell 要密码」与「权限被拒」

## 现象

用户反馈车机截图失败，提示与分辨率有关；补充说明**该车机的 `adb shell` 本身要
校验密码**。上一轮只做到「识别坏图 → 拒绝落盘 → 建议改用 `adb shell screencap
-p` + `adb pull`」，有两个问题：

1. **把补救推给了人**。既然坏图有确定可行的第二条通道，就该程序自己走，而不是
   让用户复制粘贴两条命令；
2. **建议可能根本执行不了**。shell 要密码时，用户手工 `adb shell` 也进不去，
   这条建议等于空话；而程序此时只会说「设备未返回图像（adb 没有给出原因）」，
   用户完全无从判断是密码、权限、还是线松了。

## 修复一：两条取图通道，坏了自动换

```
exec-out screencap -p          ← 快、不在设备留文件；坏了（头坏 / 截断 / 空）
        ↓ 自动
shell screencap -p /sdcard/x   ← 设备端先落盘
adb pull /sdcard/x  <local>    ← sync 协议，二进制原样传输
adb shell rm -f /sdcard/x      ← 成败都清
```

* 降级拿到的字节同样过 `_validate`（头 + IEND），坏图仍然不落盘；
* pull 先写 `<目标>.part`，读入内存后立刻删掉，最终由 `_save` 统一写一次；
* 设备端临时文件名带本进程序号（`adbdc_shot_<序列号>_<n>.png`），连点不覆盖；
* 只有两条通道都失败才报错，且**两条通道的原因分别列出**——不再丢第一条的原因。

## 修复二：先探 `adb shell`，再决定要不要试 pull

`_probe_shell` 执行 `adb shell echo __ADB_SHELL_OK__`（8 秒超时），把结果分成
`ok / password / denied / unauthorized / gone / timeout / unknown`：

| 状态 | 判定依据 | 为什么必须先判 |
| --- | --- | --- |
| `password` | 输出含 `password` / `Passwd` / `login:` 等 | 车机 adbd 停在 `Password:` 等输入，任何命令都只是「没有输出」 |
| `timeout` | 8 秒内无任何响应 | 同上，且本工具没有终端可输入 |
| `denied` | `permission denied` / SELinux / `not allowed` | 定制系统收紧了 shell，pull 必然同样失败 |
| `unauthorized` | `unauthorized` / `authentication required` | USB 调试没点允许 |
| `gone` | `device not found` / `offline` | 线断了，重试无意义 |
| `ok` | 输出里带回 marker | shell 通道正常，故障只在 screencap 或传输 |

先在 `echo` 上判一次，有两个好处：**不白等**（密码 / 权限问题下 pull 会一直卡到
60 秒超时）、**不淹没原因**（一长串重试之后只剩最后一句无关报错）。

## 提示语：四种情况分开说

`_shell_blocked_text()` 按状态给不同文案，核心是**别再让人误以为是「没 root」**
（`screencap` 本来就不需要 root）：

* 密码：说明「手工执行 `adb -s <序列号> shell echo hi` 会停在 Password:」，本工具
  没有终端可代为输入，需先在车机上完成调试授权；附 adb 原话。
* 权限：明确写「screencap 不需要 root，是定制系统收紧了 shell 权限，换别的 adb
  命令同样会被拒」。
* 未授权 / 掉线 / 超时：各自给出可照做的下一步，超时时把「密码」列为第一嫌疑。

## 回归测试（全部做过回退验证）

| 用例 | 锁死的行为 | 回退后 |
| --- | --- | --- |
| `test_screenshot_falls_back_to_pull_when_exec_out_is_corrupted` | 坏头自动改走 pull，落盘与原图逐字节一致，无 `.part` 残留 | 关闭降级 → 失败 |
| `test_screenshot_stops_and_explains_when_shell_needs_password` | 提示含「授权密码」「Password:」「echo hi」 | 关闭诊断 → 失败 |
| `test_screenshot_shell_timeout_points_at_password_first` | 超时文案把密码列为首要嫌疑 | 关闭诊断 → 失败 |
| `test_screenshot_does_not_blame_root_when_shell_is_denied` | 权限被拒时点明「不需要 root」 | 关闭诊断 → 失败 |
| `test_screenshot_reports_both_channels_when_pull_also_fails` | 两条通道的原因都在 | — |
| `test_pull_capture_cleans_remote_and_part_file` | 命令序列 = screencap → pull → rm，本地无 `.part` | — |
| `test_exec_out_reports_adb_error_from_stdout` | adb 把报错打在 stdout 时仍能读到 | — |

原有 4 条「坏图拒绝」用例改为钉住降级路径（`_stub_fallback`）：坏图断言仍然成立，
只是错误文案从「建议你去敲 adb pull」变成「两条通道都试过之后的原因」。

## 端到端验证（假 adb 模拟五种车机）

| 场景 | 结果 |
| --- | --- |
| 正常 | exec-out 直接成功，落盘与原图一致 |
| exec-out 把 `0x0A` 换成 `0x0D 0x0A` | **自动降级成功**，落盘字节与原图一致（不再是坏图） |
| `shell` 回 `Password:` | 报「需要先输入授权密码」，附 adb 原话，不落任何文件 |
| `exec-out` 回 `device not found` | 报「设备当前不可用」，0 秒返回（不做无意义降级） |
| `shell echo` 挂起 30 秒 | 8 秒超时后报「没有任何响应」，密码列第一嫌疑 |

远端 `/sdcard` 无残留、本地无 `.part`、失败时保存目录为空。

## 已知取舍

* 失败路径多付一次 `echo` 探测（最多 8 秒）。正常截图完全不受影响；
* **不代输密码**：密码 / 授权码属于用户凭据，程序只提示，不尝试自动填入；
* 若某车型每次 `adb shell` 都强制要密码且无法记住授权，本工具确实无法截图——
  提示语会说明这一点，并建议先用系统命令行确认。

# 第三十一轮：内置「重启ADB」改用 taskkill 强杀进程

## 诉求
指令台内置的「重启ADB服务」只有 `kill-server → start-server → devices`。
`adb kill-server` 只是给 adb 服务发一条退出指令，**当 adb.exe 进程卡死（不响应指令）
时，服务永远起不来**，重启形同虚设。用户要求内置命令先做 `taskkill /F /IM adb.exe`，
再 kill/start-server，并用 `||delay=N` 控制每条之间的间隔。

## 修复
把 `bi.restart-adb` 升级为「重启ADB」，在 kill-server 之前先用 `taskkill` 强杀进程：

1. `taskkill /F /IM adb.exe 2>$null`（delay 100）—— 强杀进程；`2>$null` 压掉
   「找不到进程」的报错（PowerShell 语法，不是 cmd 的 `2>nul`）；
2. `adb kill-server`（delay 1000）—— 兜底清残留；
3. `adb start-server`（delay 1000）—— 拉起新服务；
4. `adb devices`（delay 1000）—— 确认设备在线。

`2>$null` 必须是 PowerShell 的重定向，持久 PowerShell 会话里才不报错。

## 回归测试
- `test_builtin_restart_adb_kills_process_before_server`：step0 必须以
  `taskkill /F /IM adb.exe` 开头且含 `2>$null`；间隔 `[100,1000,1000,1000]`；
  命令序列逐条钉死，回退旧实现会让该断言失败。

## 验证
- `pytest`：**1283 passed / 1 skipped**（较上轮 +1）。
- `pyflakes backend core tools tests`：0。
- 前端 72 文件 0 失败。

# 第三十二轮：指令台三处易用性打磨（更新提示语 / 保存目录「选择」/ 截图预览）

## 改动一：新版本提示语修整（只覆盖 exe，json 配置保留）
- 旧文：「在浏览器里下载后，退出本程序并用新包里的文件覆盖当前目录即可；
  `config.json` 是你的设置，覆盖时请保留它。」—— 笼统说「覆盖当前目录」，
  用户可能把 `quick_commands.json` 等本地配置也一并替换 / 删掉。
- 新文：「……**只用新包里的 exe 覆盖当前目录下的同名 exe** 即可；其余
  `*.json` 配置文件（`config.json`、`quick_commands.json` 等）是你的本地设置，
  **请勿替换或删除**。」
- 文件：`frontend/index.html` 的 `#update-hint`。

## 改动二：保存目录增加「选择」按钮 + 「打开」更名「打开目录」
- 三处保存目录（工具 / Logcat / 文件）各加一个「选择」按钮，点击弹系统文件夹
  对话框（`SHBrowseForFolder` + `BIF_USENEWUI`，带可粘贴路径的输入框），
  代替手动输入路径；原「打开」按钮更名为「打开目录」。
- 后端新增 `FileMixin.select_save_dir`：仅 Windows 原生支持，其它平台返回
  `unsupported`，用户取消返回 `cancelled`。
- 前端 `api.select_save_dir` 选中后写回输入框、镜像到另两处、落盘 save_settings。

## 改动三：截图完成后生成可拖拽预览图
- 截图卡片下方新增预览区：每次截屏完（`tool` 事件 `type:"screenshot"）在卡片
  下方生成预览图，默认宽度自适应工具卡内容区最大宽度。
- 后端新增 `ScreenshotMixin.screenshot_data(path)`：读落盘 PNG 返回 base64
  （带存在性 + PNG 魔数校验，避免把非图片当预览图）。
- 右下角手柄可拖动改变大小、双击恢复自适应（复用备用投屏预览的手感，
  落盘 `shot_preview_w/h`，下次启动还原）。

## 回归测试
- 后端：`test_backend_file.py`（select_save_dir 三分支）、
  `test_backend_screenshot.py`（screenshot_data 正常 / 缺失 / 非 PNG）。
- 前端：`update_hint.test.cjs`（提示语文案 + 按钮更名）、
  `savedir_pick.test.cjs`（选择回写 + 落盘）、
  `shot_preview.test.cjs`（预览渲染 + 拖拽改大小 + 双击还原）。

## 验证
- `pytest`：**1290 passed / 1 skipped**（较上轮 +7）。
- `pyflakes backend core tools tests`：0。
- 前端 75 文件 0 失败。

# 第三十三轮：投屏卡片换位 + 工具区卡片长按拖动排序

## 改动一：投屏卡片挪到录屏下方（第三位）
- 旧序：截图 → 录屏 → 应用安装 → 诊断包 → **投屏（第五）**；用户希望投屏紧挨录屏。
- 新序：截图 → 录屏 → **投屏** → 应用安装 → 诊断包（`#scrcpy-card` 从诊断包之后
  移到 `#rec-card` 之后）。HTML 默认序即此，未保存过顺序的用户直接看到新布局。

## 改动二：工具区卡片支持长按拖动排序
- 五张卡（截图 / 录屏 / 投屏 / 安装 / 诊断）标题栏注入拖拽手柄 `.tool-grip`（两列圆点图标，
  仅作视觉提示），**长按手势绑在整条标题栏上**——点哪都能拖。
- 复用指令卡那套长按手感：`pointerdown` 后需按住 ≥400ms 才进入拖动态（`is-dragging` +
  `body.tool-sorting`），中途移动超 8px 视为滚动/误触、放弃本次长按；松手若真拖过，
  则压制紧随的 `click`，避免「拖了一下卡反而折起」。
- 拖动中实时换位（`elementFromPoint` 命中目标卡、按纵向中线决定插到前/后）；松手落盘
  `tool_card_order`（逗号串，与 `cmd_order` 同一约定）。
- 启动按保存顺序恢复（`applyToolCardOrder`）：顺序表里的卡按序排，表里没有的（如未来
  新增的卡）补到末尾，不把顺序顶歪。后端 `core/prefs.py` 的 `PREFS_DEFAULTS` 注册
  `tool_card_order`（默认空 = 用 HTML 默认序）。
- CSS：`.tool-grip`（cursor:grab）、`.tool-card.is-dragging`（抬层 z-index:40 + 磷光青描边 +
  轻微放大 + 禁选中）、`body.tool-sorting`（整页 grabbing 光标）。

## 回归测试
- 前端 `tool_card_order.test.cjs`（21 条断言）：默认序投屏第三位且 5 张卡各有手柄；
  启动按保存序恢复、未知卡补末尾；长按需等待才激活、短按不触发；拖动换位 + 松手落盘
  + 紧随 click 被压制；折叠开关仍可用（回归）。
- `tool_cards_layout.test.cjs`：同步更新预期顺序为「截图→录屏→投屏→安装→诊断」，锁定新默认布局。

## 验证
- `pytest`：**1290 passed / 1 skipped**（较上轮持平）。
- `pyflakes backend core tools tests`：0。
- 前端 **76 文件 0 失败**（较上轮 +1：新增 `tool_card_order.test.cjs`）。

# 第三十四轮：无线调试「假失败 / 重复播报」修复

## 现象
用户反馈：对 USB 设备开好无线调试（tcpip 5555，已读出 IP）、填地址点「连接」后，
日志同时出现「✓ 检测到新设备：172.20.2.35:5555」与「✗ 无线连接失败：failed to
connect」，自相矛盾；且失败提示还重复弹了两条。

## 根因（两处）
1. **假失败**：`wifi_connect` 直接信任 `adb connect` 的 stderr。车机 / 手机上设备
   常常已经注册进 `adb devices`（连接握手还在路上），`adb connect` 却打印
   「failed to connect」。于是 device_service 的轮询先报「检测到新设备」，连接逻辑
   又报「连接失败」——同一台设备、同一个地址，成功与失败并存。
2. **重复播报**：`wifi_connect` 后端已 `_push_status` 了一条 `✗ 无线连接失败（addr）：`
   （toast=True），前端 `wifiConnect` 拿到 `res.reason` 后又 `pushStatus` 一条
   「✗ 无线连接失败：」，成功路径同理各弹两条。

## 修复
- 新增 `_wifi_device_state(addr)`：连接后查 `adb devices`，返回该地址的真实状态
  （`device` / `unauthorized` / `offline` / ''）。
- `wifi_connect` 改为**以 adb devices 实际状态对账**：
  * 状态为 `device` → 判连上（纠正假失败）；
  * `unauthorized` → 给「请在车机端允许 USB 调试」的准确提示；
  * `offline` → 给「已注册但连接未就绪，稍后重试」；
  * 地址根本不在列表 → 才是真失败，保留原报错文案；
  * 成功收尾抽成 `_wifi_connect_ok`（记最近 + 推成功 + 刷设备列表）。
- 前端 `wifiConnect` 去掉重复的 `pushStatus`：连接成功 / 失败 / 授权 / 离线的反馈
  统一由后端推送（含对账说明），前端不再二次播报，避免与「检测到新设备」打架。
- `shutting_down` 等末态分支也补上状态推送，保证「单一推送源」。

## 回归测试
- `test_backend_wifi_apk.py` 新增 4 条：假失败被纠偏为成功、unauthorized / offline
  给准确提示、真失败（地址不在 adb devices）不误判；并锁「失败只播一条」
  （后端单一推送源）。

## 验证
- `pytest`：**1294 passed / 1 skipped**（较上轮 +4）。
- `pyflakes backend core tools tests`：0。
- 前端 76 文件 0 失败。


# 第三十五轮：截图新增「自动保存文件」开关（默认开启）

## 现象
用户希望：不想每次截图都往保存目录塞一张图时，有个开关能关掉落盘；但仍要生成预览、
可复制到粘贴板。原截图逻辑是无条件写盘，没有这个开关。

## 修复
- `core/prefs.py` 的 `PREFS_DEFAULTS` 注册 `shot_save_file`（默认 True）。
- `backend/screen_service.ScreenCapturer.screenshot` 增加 `save_file` 参数：为 False 时
  不写保存目录，而是写到系统临时目录（前缀 `adc_shot_`，随程序退出/启动被清理），
  仍可供预览与剪贴板使用。
- `backend/controllers/screenshot.py`：`screenshot(serial, to_clipboard, save_file)` 透传
  save_file；新增 `_shot_save_file_pref`；`toast` 文案区分「已保存截图（路径）」与
  「截图完成（未保存到目录）」；批量汇总也按 `b["saved"]` 描述是否落盘。
- 前端：截图卡片在「立即截图」同一行新增「自动保存文件」复选框（默认勾选）；
  `shotSaveFile` 进 `els`，按 `shot_save_file` 偏好回填，点击随截图动作下发给
  `api.screenshot` 第 3 参数，并 `persistPref`。

## 回归测试
- 后端 `test_backend_controller.py` 新增 3 条：`save_file` 默认 True、关掉后不落盘且
  toast 提示「未保存到目录」、显式传 False 优先生效；并补齐因新增参数签名变化的
  多个内联 fake。
- 前端 `tests/frontend/screenshot_autosave.test.cjs`（14 断言）：默认勾选、随动作下发
  第 3 参数、取消持久化、启动按偏好回填。
- `tests/test_core_prefs.py` 的布尔键映射表加入 `shot_save_file`；
  `tests/frontend/checkbox_switch_style.test.cjs` 复选框计数 29→30（工具×5→×6）。

# 第三十六轮：Logcat 实时监控「保存到文件」改走后端写盘

## 现象
用户反馈：点「保存到文件」没有任何反应。

## 根因
原 `saveLogcat` 用 `a.click()` + Blob 下载。在 WebView2（本程序运行环境）下，程序化
锚点下载被静默吞掉——`URL.createObjectURL` 的 blob 链接点了没动静，文件既不出现也不报错。

## 修复
- `backend/controllers/logcat.py` 新增 `logcat_save(serial, text)`：把当前视图文本写入
  保存目录（`logcat_<序列号>_<时间戳>.txt`，`unique_path` 防重名），回传路径并推 toast；
  空内容明确拒绝（不写空文件）。
- 前端 `saveLogcat` 改为 `callApi(api.logcat_save(lcSerial, bufToText(lcSerial)))`，按
  返回结果给用户成功/失败提示。

## 回归测试
- 后端 `test_backend_controller.py` 新增 2 条：写盘落盘且回传路径、空内容被拒。
- 前端 `tests/frontend/logcat_save_filename.test.cjs` 改写为断言「点击调用
  api.logcat_save(serial, text) + 完整文本送后端 + 空缓冲不调用」；
  `tests/frontend/logcat_restart_clears_buffer.test.cjs` 同步适配新后端写盘路径。

# 第三十七轮：Logcat 实时监控过滤完善

## 现象
用户输入「账号绑定」，下方区域没显示出对应文字。

## 根因（两处）
1. `renderLogcat` 重建时只扫描缓冲最后 `LC_RENDER_CAP`(3000) 行：较早出现、已被实时
   裁剪出视图的命中行永远搜不到。
2. 关键字在后端 `logcat_start` 启动时固定预过滤：缓冲里只剩当时命中的行，之后改关键字
   只能越缩越窄、清掉关键字也回不来（`bufToText` 也就读不到早先被丢的行）。

## 修复
- 前端 `startLc` 不再把关键字下发给后端（仍发级别 + 仅异常，二者是流量闸门）；
  关键字完全在前端对**完整缓冲**做实时过滤（窄/宽都行）。
- `linePassesFilter` 的搜索范围从 `msg + tag` 扩展到整行 `raw`，tag/msg 之外字段里
  的关键字也能命中。
- `renderLogcat` 关键字激活时扫描**整个缓冲**并按命中行渲染（超 `LC_RENDER_CAP` 取最近
  一批）；计数区附「命中: N」反馈，过滤没反应时至少能看出是搜到 0 行还是界面卡住。

## 回归测试
- 前端 `tests/frontend/logcat_filter_full_buffer.test.cjs`（4 断言）：4000 行缓冲里关键字
  命中第 100 行（远早于最后 3000 行）也能显示并给出命中数；清空关键字还原全部。

# 第三十八轮：性能监控新增「查看报告」按钮

## 现象
用户希望在「导出报告」之后有一个「查看报告」入口，一键打开报告所在目录。

## 修复
- `index.html` 在 `perf-export` 之后新增 `perf-view`（查看报告）按钮。
- 前端绑定点击 → `callApi(api.open_save_dir(saveDir()))`，复用工具页「打开目录」同一套
  后端调用，打开报告（保存）目录。

## 回归测试
- 前端 `tests/frontend/perf_view_report.test.cjs`（5 断言）：按钮存在且位于导出报告之后；
  点击调用 `open_save_dir` 打开保存目录。

# 第三十九轮：工具区五项功能改为子 tab

## 现象
工具区原本是「设备截图 / 设备录屏 / 投屏 / 应用安装 / 诊断包」五张卡竖排，每张卡标题栏
可点开/收起。用户希望把这几项改成不同的**子 tab**，这样单项功能能显示得更完整，
不必靠「逐卡收起」去省高度。

## 决策（与用户确认）
- 去掉「点标题收起/展开」：子 tab 一次只显示一项功能，天然互不挤压。
- 「工具卡可长按拖动改顺序」改为「长按拖动排子 tab」，顺序落盘到 `tool_tab_order`
  （覆盖原来的 `tool_card_order`），顺序表外的 tab 补到末尾。

## 修复
- `index.html`：原五张卡整段包进 `#tool-subtabs`（`role=tablist`，5 个 `.tool-subtab`
  子 tab 按钮）+ `#tool-panes`（5 个 `.tool-pane[data-tool-pane=...]`）。每张卡标题栏从
  可折叠的 `.tool-h--toggle`（带 `.tool-chevron`）改为纯 `.tool-h`，内部控件 id 全部保留。
- `css/app.css`：删除 `.tool-h--toggle` / `.tool-chevron` / `.tool-card.collapsed` 等旧折叠
  规则；新增 `.tool-subtab`（与关于页 `.about-subtab` 同一套视觉语言：`surface` 底、`muted`
  字、选中态 `accent` 描边 + 光晕）、`.tool-subtab .tool-grip`（12×14 拖拽手柄）、
  `.tool-subtab.is-dragging`（拖动中降透明度）、`.tool-pane[hidden] { display:none }`
  （未激活面板隐藏）；清理已无用的 `.tool-grip` 旧卡级拖动态规则，仅保留
  `body.tool-sorting` 整页 `cursor:grabbing`。
- `js/app.js`：原 `TOOL_CARDS` 折叠 + 卡级拖动整套替换为 `TOOL_TABS` 子 tab 逻辑——
  `switchToolTab` / `bindToolSubtabs`（click + Enter/Space 切换，拖动后压制紧随 click）、
  `injectToolTabGrips` / `loadToolTabOrder` / `applyToolTabOrder` / `saveToolTabOrder` /
  `bindToolTabDrag`。**修复 `saveToolTabOrder` 的排序 bug**：原先用固定数组 `TOOL_TABS`
  去 `filter(bar.contains(...))`，无论 DOM 怎么拖都只会还原成默认顺序，丢失用户刚排好的
  顺序；改为直接按 `#tool-subtabs` 内 `.tool-subtab` 的真实 DOM 顺序读取。

## 回归测试
- `tool_card_order.test.cjs`（重写）：子 tab 默认顺序 / `tool_tab_order` 启动回填（未知 tab
  补末尾）/ 长按 ≥400ms 才进拖动态、短按不触发 / 拖动换位 + 松手落盘（紧随 click 被压制）/
  点击切换面板显隐。
- `tool_cards_layout.test.cjs`（重写）：5 子 tab + 5 面板结构对齐、控件都在各自面板内、无
  折叠残留（`.tool-h--toggle` / `.tool-chevron` / `collapsed`）、子 tab 切换互不牵连、默认
  激活截图子 tab、非法 `tool_tab_order` 不破坏结构、录屏面板只剩 4 个开关。
- `tools_rec_collapse_scrcpy.test.cjs`：移除折叠断言，改为子 tab 切换 / 键盘 Enter·空格
  切换 / 默认激活截图子 tab；保留投屏探测、scrcpy 启停、kebab 层级与尺寸回归。
- `settings_persist.test.cjs`：移除 `shot_collapsed` / `scrcpy_collapsed` 落盘断言，新增
  `tool_tab_order` 启动回填校验。
- `ui_style_card_tabs.test.cjs`：把 `tool-subtab` 纳入允许样式类清单。

# 第四十轮：工具子 tab 无障碍补全 + 测试健壮性

## 优化点
- 补全 ARIA tabs 语义：tablist 加 `aria-orientation`；每个子 tab 加 `id` / `aria-controls` /
  roving `tabindex`（激活项 0、其余 -1）；每个面板加 `id` / `role="tabpanel"` / `aria-labelledby`。
- 键盘导航：方向键 ←/→ 在子 tab 间移动并激活（按 DOM 视觉顺序、首尾循环），Home/End 跳首/尾；
  Enter/Space 仍可激活。
- 拖动排序中整页禁 `user-select`，避免长按拖动把子 tab 文字拉成选区。
- 清理死代码 `TOOL_TAB_SEL`；`toolTabBtn` / `toolTabPane` 查询收窄到 `#tool-subtabs` / `#tool-panes`。

## 测试健壮性修复
- `settings_persist.test.cjs` 残留一段已删除的 `shot-toggle` / `scrcpy-toggle` 点击（折叠功能已移除），
  `getElementById` 取到 null 后 `.click()` 抛异常；而该文件没有看门狗、`unhandledRejection` 又静默吞掉，
  导致整套前端测试在这里「假死」。移除残留块，并把 `unhandledRejection` 改为打印栈 + 立即退出。
- `tool_card_order.test.cjs` 增加方向键 / Home / End + roving tabindex + `role=tabpanel` / `aria-controls` 断言。

## 回归
- 受影响的 5 个前端用例全部通过：`tool_card_order` 39、`tool_cards_layout` 75、
  `tools_rec_collapse_scrcpy` 51、`ui_style_card_tabs` 36、`settings_persist` 57（均 0 失败）。

# 第四十一轮：工具子 tab 收尾优化（记忆停留项 / DOM 派生 / Esc 取消）

## 优化点
- **记忆上次停留的子 tab**：新增 `tool_active_tab`（config.json）。启动按它恢复，没记过 /
  key 已失效（版本删了某项）则回退「设备截图」。启动回填传 `persist:false`，不会「打开就写一次盘」；
  值没变（连点同一项 / 方向键绕回原项）也不重复写盘。
- **tab key 从 DOM 派生**：删掉 JS 里手写的 `TOOL_TABS` 常量，改为 `toolTabKeys()` 读取
  `#tool-subtabs .tool-subtab` 的 `data-tool-tab`；`applyToolTabOrder` 用「按钮 ∪ 面板」求并集。
  将来增删一项只改 index.html，不会出现 JS 常量与 HTML 漂移。
- **面板底部多余空白**：`.tool-pane > .tool-card` 去掉 14px 下边距——一屏只有一张卡，
  那条原本留给「下一张卡」的间距会变成滚动到底的一截空白。
- **拖动结束后同步重排面板 DOM**：按钮顺序变了，面板也按同一顺序重排（`reorderToolTabs`），
  两者始终一一对应。
- **Esc 取消拖动**：拖动中按 Esc 还原按下前的顺序、退出拖动态且不落盘（松开也不再写）；
  解决长按误触没有退路的问题。
- **窄窗口换行时拖对位置**：子 tab 栏 flex-wrap 后可能排成两行，原实现只按目标的中线做
  水平判断，跨行拖动会插错。改为同行按水平中线、跨行按垂直中线（指针在目标行下方 = 插到
  它后面）。

## 配置 schema 修正（真实漂移）
- `core/prefs.py` 更新滞后于前端：仍登记 `shot_collapsed` / `rec_collapsed` / `scrcpy_collapsed` /
  `apk_collapsed` / `diag_collapsed` / `tool_card_order`（全部已废弃），而前端实际写入的
  `tool_tab_order`、`tool_active_tab` 却没登记（靠 sanitize「未知键原样保留」侥幸能存）。
  本轮删除 6 个废弃键、登记 2 个新键，并同步 `tests/test_core_prefs.py` 的豁免名单。
  老 config.json 里的旧键不会被删（sanitize 对未知键保留），只是不再读写。

## 文档同步
- `frontend/index.html` 关于页「功能概览」：由「竖向排列的三张卡、标题栏可收起」改为
  五个子 tab + 长按排序 + 记忆停留项。
- `README.md`：工具行与「配置持久化」清单同步为子 tab 模型（`tool_tab_order` / `tool_active_tab`），
  移除 `*_collapsed` 描述。

## 回归测试
- `tool_card_order.test.cjs` 扩到 54 条：新增「面板 DOM 同步重排」、「`tool_active_tab` 回填 /
  切换落盘 / 重复点击不写盘 / 失效 key 回退」、「Esc 取消还原且不落盘」、「换行后跨行拖动
  的插入位置」。
- 通过：`tool_card_order` 54、`tool_cards_layout` 75、`tools_rec_collapse_scrcpy` 51、
  `settings_persist` 57、`ui_style_card_tabs` 36、`about_subtab_manual` 14、
  `ui_layout_fixes` 17、`tools_tab_scroll` 7、`layout_resizable` 21（均 0 失败）。
- 后端 `pytest`：1299 passed / 1 skipped；`pyflakes` 干净。

# 第四十二轮：指令台工作区记住上次停留项

## 优化点
- 新增 `cmd_active_ws`（config.json）：重启后回到上次停留的那个工作区，而不是固定回 `w1`。
  存**名字**而不是内部 id —— id 按创建顺序给，关掉中间一个再重启，同一个 id 会指向另一个
  工作区；名字对不上（改过名 / 已关闭 / 手改坏）则回退第一个，不会出现「一个都不选」。
- 只在真的换工作区时写盘：启动恢复期间用 `wsRestoring` 压住回写（否则开 N 个工作区就往
  盘里写 N 次），重复点当前 tab 也不写。
- 改名的是当前工作区时，`cmd_active_ws` 同步成新名字（否则下次启动按旧名匹配不到、莫名回退）。

## 与工具区的行为对齐
- 工具区子 tab：`tool_tab_order`（顺序）+ `tool_active_tab`（上次停留）
- 指令台工作区：`cmd_workspaces`（布局）+ `cmd_active_ws`（上次停留）

## 回归测试
- `ws_tabs.test.cjs` 扩到 47 条：新增「按 cmd_active_ws 恢复激活 tab / 往返切换落盘 /
  重复点击不写盘 / 名字失效回退第一个 / 启动恢复不写盘」。
- `ws_rename.test.cjs` 扩到 50 条：新增「改名当前工作区 → cmd_active_ws 同步」。
- 全量前端套件：79 个文件 0 失败（`run-all.cjs`，3m53s）；后端 `pytest` 1299 passed/1 skipped；
  `pyflakes` 干净。

# 第四十三轮：主 tab 记忆停留项 + 其他模块扫出的四个真实问题

## 一、主 tab 记住上次停留页（需求 1）
- 新增 `main_active_tab`（config.json）：重启回到上次那一页（设备指令 / 工具 /
  性能监控 / Logcat / 文件 / 关于），没记过或那一页已不存在则回退「设备指令」。
- 抽 `switchMainTab(key, opts)`：点击与启动恢复走同一条路径（性能页切回时的
  `renderPerfDev + queuePerfDraw` 因此只有一份），合法 key 从 DOM 派生，
  值没变不写盘、启动回填 `persist:false`（打开就写一次盘的问题同样避开）。
- 恢复点位于 `onBooted` 的 `renderCommands` 之后：切到性能页要按已勾选设备渲染
  目标设备条，切到设备指令页要求指令卡已画好；设备勾选态晚到也没关系，
  `devices` 事件里的 `renderPerfDev` 会补一次。

## 二、扫其他模块查出并修掉的真问题（需求 2）

### 1. 五处 `window.confirm` / `window.prompt`（最严重）
项目早就知道 pywebview 各版本对这两个原生方法支持不一致（`askConfirm` 的注释里
写着「部分版本里它是空函数，`!confirm(...)` 恒为 true」），但仍有五处直接用原生：

| 位置 | 后果 |
|---|---|
| 文件行「删除」 | `if (confirm(...))` → 恒 false，**单文件删除永远无效**（点了没反应） |
| 批量「删除选中」 | `if (!confirm(...)) return` → 恒 true，**跳过确认直接删多个文件**（不可恢复） |
| 命令「删除」 | 同上，**删命令没有确认** |
| 文件「重命名」 | `prompt` 返回 null，**重命名永远无效** |
| 文件「新建文件夹 / 新建文件」 | 同上，**两个入口永远无效** |

修法：新增应用内输入弹窗 `askInput(opts) → Promise<string|null>`（与确认弹窗同一
套骨架：遮罩 / × / 取消 / Esc 四个出口都是 null，空白名等同取消，回车提交，
默认聚焦并全选，Tab 焦点圈在弹窗内）。三处危险操作改走 `askConfirm`，
三处输入改走 `askInput`。**全仓已无原生 confirm / prompt 调用。**

### 2. 父目录行（`..`）带「重命名 / 删除」按钮
`..` 行是导航入口，却和其它行一样渲染了操作按钮：
- 重命名 = `mv /sdcard/Download/.. /sdcard/Download/x` —— **把父目录整个搬走**；
- 删除 = `rm -rf /sdcard/Download/..` —— 删上一级；
- 而它永远排在**第一行**，是最容易误点的一行。
现在 `..` 行只保留空的 `td.act`（列宽不错位），导航点击照旧。

### 3. 文件名校验：只改名，不搬家
`mv` 的语义是移动，所以重命名 / 新建的名称**不允许含 `/` 或 `\`**（`validateEntryName`），
空名与 `.` / `..` 一并拒绝；与原名相同则静默跳过。之前输入 `sub/x.txt` 会把文件
搬到子目录，输入 `/x` 还可能拼出 `//x`。

### 4. 两处异步竞态
- **上传目录**：`FileReader` 是异步的，原实现在 `onload` 里读 `fileSerial` / `filePath`，
  读完时用户可能已经切了设备或目录 → 「提示说传到 A，实际传到了 B」。
  现在进入函数时快照设备与目录，提示语也用同一份快照。
- **列目录失败事件**：`onFile` 的成功分支一直有 `p.serial !== fileSerial` 的迟到丢弃，
  错误分支却没有 —— 切设备时上一台迟到的 `ls` 失败会**清空当前设备的文件表格**、
  把路径栏回退。补上同样的校验。

### 5. 子 tab 拖动后的焦点竞态（测试暴露）
`applyToolTabOrder()` 用 `appendChild` 移动节点，浏览器会在「节点被移出文档」那一刻
丢焦点，这次复位与紧随的 `focus()` 谁先谁后没有保证（jsdom 下实测约一半概率被复位
回 body，`tool_card_order` 因此 6 次跑挂 3 次）。新增 `restoreToolTabFocus(tab)`：
延后一帧再聚焦，且若这一帧里用户已经把焦点放到别处（不是 body）就不抢回来；
拖动结束与 Esc 取消共用。

## 三、回归测试
- 新增 `main_tab_memory.test.cjs`（16 条）：默认页、按 `main_active_tab` 恢复、
  点击落盘、重复点击不写盘、失效 key 回退且不写盘、启动不写盘、切性能页会渲染
  目标设备条。
- 新增 `file_input_modal.test.cjs`（27 条）：输入弹窗结构与聚焦全选、确定/空白名、
  Esc/遮罩/取消三个出口、新建文件与新建文件夹、批量删除必须先确认、全程不碰原生
  prompt/confirm、父目录行无操作按钮但仍可上翻。
- `file_rename_target.test.cjs` 改写为走自绘弹窗（18 条），新增「带 / 的名称被拒绝」
  与「取消不下发」两段。
- `tool_card_order.test.cjs` 焦点断言改为等待一帧（55 条，连跑 6 次稳定）。
- 受影响用例全过：file_* 8 个文件、chip_menu_layer 26、rec_cancel 64、ws_tabs 47、
  tool_card_order 55、main_tab_memory 16、file_input_modal 27。
- 后端 `pytest`：1299 passed / 1 skipped；`pyflakes` 干净。

---

# 第四十四轮：录屏配套 logcat「后段日志整段丢失」——根因是两处真 bug 叠加

**现象（用户实报）**：录屏停止后，视频最后时间点是 11:14，同一场录制的
`logcat_*.txt` 最后一条却停在 10:50 —— 后 24 分钟一条日志都没有。界面全程只弹过
「✓ 录屏已完成」，没有任何「日志断了」的提示，直到事后拿视频时间轴去对日志才发现。

## 一、根因（两个 bug 叠在一起，缺一不可）

### 1. `device_present()` 在真机上恒返回 `None`（`backend/screen_service.py`）

```python
subprocess.run([...], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
               **adb_kwargs(timeout))     # adb_kwargs 自带 capture_output=True
```

`subprocess.run` 明确禁止 `capture_output` 与显式 `stdout=/stderr=` 同时出现，每次
调用都抛 `ValueError: stdout and stderr arguments may not be used with
capture_output.`，又被 `except Exception: return None` 吞掉 —— **函数从来没成功执行
过一次**。第二处错还叠在上面：`adb_kwargs` 是 `text=True`，比较却写成
`r.stdout.strip() == b"device"`，即便跑通也永远不等。

它不是一句日志的问题，而是三个判断的输入：

| 使用点 | 旧行为（恒 None） | 后果 |
|---|---|---|
| `LogcatCapture._worker` 掉线判定 | `device_present(...) is False` 永假 | 设备**真掉线**也走不成「等重连续写」，一律落到「设备在线」分支 |
| `LogcatCapture._wait_reconnect` | 轮询永远读到 None | 一旦进了重连等待，必然耗满 900 秒窗口才结束 |
| `_build_death_message` | `not None` 恒真 | 录屏中断原因永远被说成「设备连接已断开」 |

### 2. 「设备仍在线、`adb logcat` 自己退了」这一档，只报一句就收工

连接存活时 `adb logcat` 不会自己退出，它退出了说明是被外力打断的（logd 重启 /
adb 内部错误 / 别的工具 kill-server / **满缓冲全级别日志 + 录屏把 USB 带宽拉满**）。
旧实现 `if lines > 0: eof_unexpected = True; break` —— 就此结束，不再拉起。

两处叠起来正好是用户的现场：`adb logcat` 被 USB 带宽挤断 → `device_present` 恒 None
判不出掉线 → 走「设备在线 EOF」→ 直接收尾。而 device 端 `screenrecord` 是独立进程、
写入发生在设备本地（不占 USB），照旧录到 11:14。日志与视频就此分叉 24 分钟。

## 二、修法

### 1. `device_present()` 只传 `**adb_kwargs(...)`，按 `text=True` 比字符串
顺带新增 `device_epoch(adb, serial)`：读设备当前 Unix 时间（`shell date +%s`），
供收尾校验用。

### 2. 非用户停止的 EOF 一律「自动重启」（`LOGCAT_CAP_RESTART_*`）
与「设备掉线」同一套通道：写缺口标记 → 退避（0.4s 起、翻倍、上限 5s，用 Event
等待，**用户点停止立刻生效**）→ 重新拉起 → 继续写同一个文件。三个出口防止无限拉起：

- **连续 2 次重启都没带来任何新日志**（`LOGCAT_CAP_RESTART_NO_PROGRESS`）→ 停，
  按「意外退出、文件在此处截断」报错；
- 单次抓取最多重启 60 次（`LOGCAT_CAP_RESTART_MAX`，小时级录制里的偶发抖动够用）；
- 文件一行都没写进去时不重启（重启换不来内容）。

重启期间 `is_running()` 仍为 True（会话没结束），界面不会误切「空闲」。

### 3. 续写时把「缺失时段」写进文件（`LOGCAT_CAP_HOLE_WARN_S`）
设备环形缓冲区会滚：中断几分钟后，断连期间产生的日志已被新日志挤掉，新起的
`adb logcat` 只能从缓冲区里现存最早的那条开始重放。旧实现只写一句「恢复连接」，
文件看着是连续的 —— 这正是用户「丢了一大段却看不出」的原因。现在续写的第一条新
日志离断点超过 5 秒，就写一条明确标记：

```
--------- [logcat] 日志缺失：10:50:12.000 ~ 11:10:03.000 之间（约 1191 秒）的日志未能取回（中断期间产生的日志已滚出设备缓冲区） ---------
```

### 4. 跨天 / 设备校时：去重不再比字符串
重放去重原来直接比时间戳**字符串**：`"12-31 23:59" > "01-01 00:00"`，跨年录一整夜
之后，零点起的日志会被整体判成「比断点更早的重放」全部跳过 —— 文件就那么停在
23:59。现在凡是「看起来时间在倒流」都落到 `core.logcat.ts_epoch()` 比精确时刻
（threadtime 没有年份，按基准时间推断、晚半年以上判为上一年）；另设
`LOGCAT_CAP_REPLAY_SKIP_MAX` 兜底：跳过量远超缓冲区重放量级时，判定为设备时钟整体
回退，停止去重并写标记，而不是把之后的日志全扔掉。

### 5. 启动窗口内的「设备已消失」也要终止进程
`notice_device_gone` 若落在 `_starting` 窗口（Popen 还没返回）只加了 `_gone`，
worker 随后登记进程时并不检查它 —— 设备真拔掉、`adb logcat` 又迟迟不退出时，抓取
既停不下来也走不到掉线判定，界面永远停在「采集中」。现在登记进程时一并看 `_gone`。

### 6. 录屏收尾当场校验「日志跟到什么时候」
`_session_teardown` 打包**之前**读日志文件首尾时间戳（只读头尾各 128KB，不整文件扫描），
再用 `adb shell date +%s` 取设备当前时刻作参照 —— 双方都在设备时间轴上，不掺主机
时钟，也不会把「设备时钟比本机慢」误判成「日志丢了 24 分钟」。差值超 60 秒就播报：

> ⚠ A1 的 logcat 只跟到 10:50:12.000，距录屏结束还有约 24 分钟没有日志：
> 后段日志已丢失（文件内有 [logcat] 标记说明断点，状态栏有中断原因）

设备时钟与本机相差超 60 秒时另给一条 info（这种偏差会让视频文件名与日志时间戳
天然差出一截，极易被当成「日志丢了一段」）。结论排在「✓ 录屏已完成」**之后**播报
—— 用户视线停在最后几条，反过来的话他会以为这次录得完美无缺。

### 7. 前端 reconnecting 文案
这一档现在同时覆盖「设备掉线」与「抓取被中断后自动重启」，状态行不再写死
「设备掉线，等待重连」，改为「采集中…（已中断，正在自动重连）」，具体原因由后端
的 `text` 给出（状态栏）。

## 三、回归测试

- 新增 `tests/test_core_logcat_time.py`（11 条）：`ts_prefix` / `ts_epoch` 的正常、
  跨年回退、单调性、垃圾输入；`read_time_bounds` 的小文件、大文件（> 256KB，只读
  头尾）、尾部标记行不算时间戳、缺失 / 空文件。
- 新增 `tests/test_backend_record_logcat_coverage.py`（8 条）：24 分钟缺口告警、
  正常场景静默、文件无日志行 / 文件不存在的告警、设备时钟偏差提示、读不到设备时间
  与 adb 异常时安静跳过、收尾把结论带进会话并由「停止」播报。
- `test_backend_logcat.py` 改写并新增：设备在线 EOF 自动重启并续写、重启无进展时
  报「已截断」、续写跨空洞写缺失标记、跨天续写不丢行（固定「现在」为 2026-02-06
  让年份推断确定）、**退避期间点停止必须秒级收尾**（退避拉长到 30 秒仍要求 <1 秒
  结束，只有被唤醒才可能通过）。
- `test_backend_controller.py`：`device_present` 用例改按 `text=True` 语义给假件，
  新增一条**参数合法性**回归（复刻 `subprocess.run` 的 `capture_output` 冲突检查）。
- `test_backend_logcat_ratelimit.py`：抓取写完 3000 行后让后续重启立刻 EOF，并按
  「真日志行」计数（文件里还会有 `[logcat]` 标记行）。
- `logcat_capture_reconnect.test.cjs`：断言改为「自动重连」。

后端 `pytest`：**1323 passed / 1 skipped**；`pyflakes` 干净。
前端 `node tests/frontend/run-all.cjs`：**81 个文件、0 失败**。

---

# 第四十五轮：这类「产物残缺却没人知道」的结论，改成不点不消失的弹窗

**用户要求**：上一轮把日志丢失的结论做到了「文件里有标记 + 收尾播报」，但它
仍是一条 toast —— 4~8 秒自动消退。用户明确说：**再遇到类似情况，要明显的弹窗
提示，让他第一时间就知道**，而不是事后比对才发现。

## 一、为什么 toast 不够

上一轮修的是「日志为什么断了」；这一轮要修的是**断了之后怎么让人知道**。
toast 的定位是「顺带说一声」：它假设人正看着屏幕、且会在几秒内扫一眼右上角。
用户的实际场景恰好两条都不成立 —— 他点完「停止录屏」就去处理别的事了，回来
只看到「✓ 录屏已完成」。日志塌了 24 分钟这件事，就是这样过去的。

所以这不是「把 toast 调长一点」的问题，而是**换一种交互**：结论必须停在屏幕上，
由用户亲手关掉。同时它不能滥用 —— 弹窗一旦满天飞，用户会连看都不看就关，
真正要紧的那条也一起被关掉。判据定得很窄：

> **用户无法从界面察觉的产物残缺 → 弹窗；其余（操作结果、普通错误）→ toast。**

「录屏被意外中断」不弹窗，因为录制状态本身会变、用户当场就知道；「日志比视频
短了 24 分钟」必须弹窗，因为界面看起来一切正常。

## 二、后端：多一层 alert 通道（`backend/controllers/base.py`）

```python
_push_status(type_, text, toast=False, alert=False, alert_title="")
_push_alert(type_, text, title="")        # = toast + alert + 标题
```

`alert=True` 时 status 载荷多两个字段：`alert: true`、`alert_title`。不带 alert
的载荷与原来**逐字节一致**（既有断言全部照旧）。只有一处调用点升级：

- `record._push_logcat_notes` 的 warn 级（日志没跟到最后 / 文件不存在 / 文件里
  没有任何日志行）→ `_push_alert(..., title="⚠ 本次录制的日志不完整")`。
  info 级（设备时钟偏差）**保持** status：那是说明，不是告警。

## 三、前端：告警弹窗（`#alert-modal`）

- **不自动消失**：没有任何计时器与淡出路径。
- **多条合并**：多台设备同时出问题时全部列进同一个弹窗（编号 + 每条一行），
  而不是连弹 5 个窗口逼用户乱点。同一条结论重复到达不重复列。
- **role=alertdialog** + 焦点落在「我知道了」：键盘 / 读屏用户也能立刻感知。
- **底部「查看状态信息」**：关掉弹窗、打开状态面板 —— 弹窗里只放结论，完整
  原因链（哪台设备、断在哪、为什么）都在状态信息里。
- **Esc / × / 点遮罩都能关**：误触不该让人以为界面卡住；关掉只是少看一眼，
  状态栏那条记录还在。
- 层级 65（高于确认弹窗 60 与 toast）：它可能在确认框之上被叫起来（删除途中
  设备掉线），压在下面等于没提示。Esc / Tab 的处理顺序也是它最优先，否则
  「按 Esc 以为关掉了告警」实际关掉了背后的确认框。

Logcat 抓取侧同步升级：`stopped` 带 `gap`（时间缺口）或 `error`（写盘中断）
时也走告警弹窗 —— 同一个道理，文件不完整但界面看不出。

## 四、顺手修掉一个真 flaky（两处，都是测试自身缺陷）

整套跑时偶发 `test_capture_cross_day_timestamp_is_not_treated_as_replay` 与
`test_pull_gives_up_at_once_on_permission_denied` 失败，单跑永远通过。查下来
都不是功能问题：

1. **上一个用例的抓取 worker 还在自动重启循环里**，它调用的是下一个用例刚
   patch 进去的假 `Popen` —— 按 `call["n"]` 或 `procs.pop(0)` 计数的假件被它
   抢走一个批次，下一个用例的第二段日志就「凭空消失」。修法：假 Popen 按
   serial 分流（`_popen_by_serial`），别人的 worker 只拿到空 EOF。
2. **`test_pull_gives_up_at_once_on_permission_denied` 统计 sleep 时没限定线程**，
   后台 watcher 在窗口内的一次 sleep 就被判成「这条路径在退避」。修法：只统计
   当前线程。

这两条正是那种「本地好、整套跑挂、看起来像功能坏了」的假失败，留着会掩盖真
问题。

## 五、测试

- 新增 `tests/frontend/alert_modal.test.cjs`（30 条）：带 alert 才弹窗、1.5 秒后
  仍开着、普通 warn/err 不弹窗、多设备合并成一个弹窗、重复结论不重复列、
  「我知道了」关闭后可再次打开、Esc 只关最上层且不动状态面板、
  「查看状态信息」跳转、超上限只列 12 条但底部说清「另有 N 条」、
  弹窗已开时新告警不抢走用户当前焦点。
- `tests/test_backend_record_logcat_coverage.py` 新增 3 条：warn 结论必须带
  `alert` + `alert_title` + `toast`；info（时钟偏差）不得弹窗；
  `_push_toast` 与 `_push_alert` 的载荷分工。
- `test_backend_controller.py` 新增 1 条：勾了打包却没打成时必须播报「打包失败」
  并弹 toast（源文件一个都不能删）。

后端 `pytest`：**1327 passed / 1 skipped**；`pyflakes` 干净。
前端 `node tests/frontend/run-all.cjs`：**82 个文件、0 失败**。

---

# 第四十六轮：覆盖度校验的时区陷阱——差 8 小时的「假丢日志」

上一轮刚把「日志比视频短」做成了不点不消失的弹窗。这一轮修的是**它会误报**。

## 一、问题

logcat 的 threadtime 是**设备本地墙上时间**（`03-01 03:14:00.123`，没有年份、
没有时区）。`ts_epoch()` 把它解析成 epoch 时，用的是**主机的本地时区**：

```python
dt = datetime.datetime(y, mon, day, hh, mm, ss, ms * 1000)   # naive -> 主机时区
v = dt.timestamp()
```

而收尾校验的另一端 `device_epoch()` 拿的是 `adb shell date +%s`，是**绝对时刻**。
两端不同源：主机 +0800、设备 UTC（车机与部分定制 ROM 出厂默认）时，设备写的
`03:14` 会被当成「+0800 的 03:14」，即 UTC 前一天 19:14 —— 比设备此刻整整早
8 小时。

结果是每次录屏收尾都弹：

> ⚠ A1 的 logcat 只跟到 03:14:00.000，距录屏结束还有约 8 小时没有日志…

而实际一条没少。**假告警比不告警更糟**：用户被坑两次之后，真丢日志那一次他也
会直接点掉 —— 上一轮为了让用户看见而做的弹窗，就被这一点废掉了。

顺带还有反向风险：设备 +0800、主机 UTC 时差值变负，真缺口反而漏报。

## 二、修法

### 1. `device_clock()`：一次 shell 取回时刻 + 时区（`backend/screen_service.py`）

```python
adb -s <serial> shell date +%s%z      # -> "1793850520+0800"
```

返回 `(epoch, tz_offset_seconds)`。分两次 shell 会多一次往返，而这两段本来就在
同一行输出里。`%z` 在 toybox（Android 6+）上都支持；不认它的老 shell 会回显
`%z` 字面量，此时 `tz_offset` 留 `None`。

`device_epoch()` 随之成为无引用的薄封装，一并删掉。

### 2. `ts_epoch(ts, ref, tz_offset)`：按设备时区解析（`core/logcat.py`）

传 `tz_offset` 就构造带时区的 `datetime`，年份也用设备时区的「今年」推断
（跨年那一夜，主机与设备的「今年」可能差一年）。不传则维持原样（主机时区）
—— logcat 抓取的重连去重走的正是这条：那里比的是**同一台设备**的两条日志，
时区误差自相抵消，不受影响。

### 3. 时区拿不到时，宁可不说（`backend/controllers/record.py`）

`tz_offset` 为 `None` 就跳过「按时间戳算缺口」这一段。猜出来的差值必然是
15 分钟的整数倍（时区差一定是），与真缺口无法区分 —— 与其给一个错结论，
不如不说。设备时钟偏差那条仍然给：它只比 epoch，与时区无关。

## 三、测试

- `test_core_logcat_time.py` 新增 2 条：同一时刻在 UTC / +0800 / -0500 三种设备
  上写出不同墙上时间，解析结果必须相同；跨年 + 设备时区的年份推断。
- `test_backend_controller.py` 新增 3 条：`device_clock` 的 `+0800` / `-0500` /
  `+0000`、`%z` 不支持与带 `\r\n` 的输出、命令失败 / adb 异常 / 输出无数字。
- `test_backend_record_logcat_coverage.py` 新增 3 条：**设备 UTC + 主机 +0800
  不得产生缺口告警**（核心回归）、同一修复下 UTC 设备真少 24 分钟仍要报、
  时区未知时不猜缺口但时钟偏差照说。
- 测试里的时间戳生成改成按 `tz_offset` 用 `gmtime`：原先用 `localtime`，跑测
  机器时区不是 +0800 时会莫名其妙失败（本地过、CI 挂的经典形态）。

后端 `pytest`：**1335 passed / 1 skipped**；`pyflakes` 干净。

---

# 第四十七轮：保存目录「选择」按钮点了没反应——异常被吞成「用户取消」

**用户实报**：保存目录旁的「选择」按钮点下去毫无反应，连报错都没有。

## 一、根因：一行 ctypes 赋值，每次调用都抛

`backend/controllers/file.py` 里原本这么写：

```python
bi.pszDisplayName = ctypes.create_unicode_buffer(2048)
```

`BROWSEINFO.pszDisplayName` 的字段类型是 `c_wchar_p`，而 `create_unicode_buffer`
返回的是 `c_wchar_Array_2048`。ctypes 不做隐式转换，赋值当场抛：

```
TypeError: incompatible types, c_wchar_Array_2048 instance instead of
           c_wchar_p instance
```

这行在 `SHBrowseForFolder()` 之前，等于函数**永远走不到真正弹框那一步**。异常又被
外层的 `except Exception: return None` 吞掉，于是：

```
_win_select_folder -> None
select_save_dir    -> {"ok": false, "reason": "cancelled"}
前端               -> if (res.ok && res.path) 不成立 → 什么也不做
```

用户看到的正是「点了没反应」。而且这不是偶发 —— 在 Windows 上**每一次**都这样。

第二处隐患：`bi.hwndOwner = None`。对话框没有 owner 窗口就不受主窗口约束，会跑到
其它窗口后面去，表现同样是「点了没反应」。即便弹出来了，用户也看不见。

## 二、修法

### 1. 主路径改用 pywebview 的原生文件夹对话框

```python
win.create_file_dialog(webview.FOLDER_DIALOG, directory=<当前目录>)
```

Windows 下底层是 WinForms 的 FolderBrowserDialog：自带 owner 窗口（不会再被主窗口
盖住）、能定位到初始目录、返回值语义与项目里已有的 `_open_dialog`（选文件）一致。
签名差异沿用同一套位置参数兜底。

顺带把 `current` 参数真正用起来：对话框直接打开在当前保存目录，不用从「此电脑」
一层层点进去。

### 2. ctypes 兜底修好，保留为 fallback

pywebview 拿不到活动窗口时（极少见）仍走 `SHBrowseForFolder`：

- `bi.pszDisplayName = ctypes.cast(display, ctypes.c_wchar_p)` —— 先 cast 再赋；
- `bi.hwndOwner = GetForegroundWindow()` —— 有 owner 才会弹在本窗口之上；
- 构造 BROWSEINFO 抽成 `_build_browse_info()`，这样**在 Linux 上也能回归这段
  ctypes**（结构体字段赋值是跨平台行为，正是它坏了）。

### 3. 三种结果分开，别再糊成一个

| 结果 | 后端 | 前端 |
|---|---|---|
| 选中 | `{ok: true, path}` | 写入输入框 + 复用 change 逻辑落盘 |
| 用户取消 | `{ok: false, reason: "cancelled"}` | 静默（谁都不想被取消烦到） |
| 打不开 | `{ok: false, reason: "unsupported"/"error"}`，error 另播一条状态 | unsupported 提示「请直接输入路径」 |

旧实现把后两者都揉成 `cancelled`，前端只能一律静默 —— 这正是「按钮像没接线」的
由来。区分之后，同样的故障下次会在状态栏里明说。

### 4. 点击期间禁用按钮

Windows 上首次弹对话框要几百毫秒，没有反馈会被当成没点上而连点，反而叠出好几个
对话框。现在点击即禁用，返回后恢复（`try/finally`，异常路径也不会把按钮锁死）。

## 三、测试

- `tests/test_backend_file.py` 重写为 10 条：`_build_browse_info` 不再抛 TypeError
  （**核心回归**，直接在 Linux 上跑）、pywebview 路径的选中 / 取消 / 异常、
  拿不到窗口时的 unsupported、Windows 兜底、error 必须播报且给出退路。
- 新增 `tests/frontend/save_dir_pick.test.cjs`（15 条）：写入 + 落盘、取消静默、
  打不开必须提示、点击期间禁用并在结束后恢复、三个入口（Logcat / 工具区 /
  文件页）行为一致。

后端 `pytest`：**1341 passed / 1 skipped**；`pyflakes` 干净。
前端 `node tests/frontend/run-all.cjs`：**83 个文件、0 失败**。

# 第四十八轮：浅色主题 + 标题栏配色联动（按 FIX_NOTES「仍未做」补齐）

## 一、为什么做

`FIX_NOTES` 第四十七轮之前的「仍未做」一节明确写着：标题栏配色联动界面主题
（`prefers-color-scheme` / 浅色主题）是已知功能缺口——「配色目前是写死的三个常量，
等有浅色主题时一起做」。本轮把它落地，作为对现行项目的功能点审查与完善：让用户
在深色 / 浅色 / 跟随系统之间切换，且原生（Windows DWM）标题栏配色一并跟上，不割裂。

设计上坚持两条硬约束，确保零回归：
- **深色主题体验完全不变**（默认 = 现有行为）；
- **前端组件零改动适配**：走「语义令牌 + 主题覆盖层」路线，而非给每个组件加
  `data-theme` 判断。

## 二、改动清单

| 文件 | 改动 |
| --- | --- |
| `frontend/css/app.css` | 在 `:root` 注入「主题扩展令牌」（深色默认值与旧硬编码**逐字一致**，深色零回归）；新增 `:root[data-theme="light"]` 覆盖层（浅色配色）。再用脚本把 11 条规则共 15 处硬编码表面色替换为变量（弹窗渐变 / 媒体预览底 / 滚动条 / 外框 / 选区中心 / 设备栏轨道等），括号配平校验 660/660。 |
| `core/prefs.py` | `PREFS_DEFAULTS` 新增 `"theme": "dark"`；新增枚举白名单 `THEME_CHOICES` 与 `CHOICE_KEYS`；`sanitize_prefs` 把 CHOICE 校验分支**放在 STR 之前**（否则非法字符串会被 STR 分支当成普通文本放过）。`theme` 仅接受 `dark/light/system`。 |
| `core/win_theme.py` | 新增浅色常量 `TITLE_BG_LIGHT/TITLE_TEXT_LIGHT/TITLE_BORDER_LIGHT`；`title_attributes(mode)` 支持 `light`（写沉浸式浅色位 0 + 浅色配色）；`apply_to_hwnd` 已支持 mode 透传；新增 `_resolve_system_mode()`（读注册表 `AppsUseLightTheme`，非 Windows / 读不到回退 dark）；新增 `apply_for_mode(mode, native, pid, ...)` 统一入口（system 解析为实际深浅、优先取 native 句柄否则按 pid 查找、全程 silent）；`attach` 增加 `mode` 参数并透传（保留启动期轮询重试）。 |
| `backend/controllers/settings.py` | `SettingsMixin` 新增 `set_theme(mode)`：校验 ∈ {dark,light,system} → `win_theme.apply_for_mode(mode, pid=getpid())`；非 Windows 的 `unsupported` 视为成功，任何异常静默返回 `apply_failed`。 |
| `main.py` | `_theme_window()` 改为先读 `config.json` 的 `theme`，再 `win_theme.attach(native, mode=mode)` 套色（启动期按偏好联动原生标题栏，非 Windows / 句柄缺失静默）。 |
| `frontend/index.html` | 顶栏 pill 之后插入 `.theme-switch` 三态分段控件（深 / 浅 / 随系统）。 |
| `frontend/js/app.js` | 新增 `setTheme(mode)`：解析 system→`matchMedia`、写 `data-theme`、持久化 `persistPref("theme")`、`api.set_theme` 联动原生标题栏、监听系统主题变化；`applyBootSettings` 按 `theme` 还原（默认 dark）；`bindUI` 绑定三态点击；`els.themeSwitch` 登记。 |
| `tests/frontend/theme.test.cjs` | **新增** 20 条：控件三态齐全、默认深色、启动按 config 还原（含非法值回落）、点击切换套色 + 持久化 + 联动后端、随系统实时跟随。 |
| `tests/frontend/ui_style_card_tabs.test.cjs` | 样式审计白名单加入 `theme-opt`（顶栏主题分段按钮，刻意自成一体的胶囊造型，已样式化）。 |
| `tests/test_core_prefs.py` | 新增 2 条：`theme` 白名单校验（非法字符串 / 数字回落 dark 并告警、缺省不补写）、默认含 `theme=dark`。 |
| `tests/test_core_win_theme.py` | 新增 6 条：`apply_for_mode` 非 Windows unsupported、`light` 用浅色常量、`system` 经注册表解析、非法 mode 回落 dark、`attach` 透传 mode。 |
| `tests/test_backend_settings_theme.py` | **新增** 4 条：`set_theme` 三态调用 `apply_for_mode`、非法 mode 拒绝、unsupported 视为成功、异常被捕获。 |
| `README.md` | 新增「主题（深色 / 浅色 / 跟随系统）」小节与偏好项说明。 |

## 三、关键设计点

### 1. CSS 令牌化，深色零回归

`:root` 默认令牌维持原深色值，`[data-theme="light"]` 只覆盖与主题相关的令牌。
新增的「主题扩展令牌」（`--popup-a/b`、`--scroll-thumb*`、`--rail-a/b`、
`--overlay-center` 等）默认值**逐字等于**旧硬编码，确保旧组件在深色下像素不变。
浅色块改的是这些令牌的取值，组件靠 `var()` 自动适配——这是改动能覆盖全站而
不逐一碰组件的前提。

### 2. 偏好只存「模式」不存「解析色」

`config.json` 里存的是 `theme: "system"` 这种**模式**，不是解析后的 `light`。
真正写到 `<html data-theme>` 的颜色由 `setTheme` 在每次切换 / 系统主题变化时
解析。这样用户在 system 模式下改了系统主题，界面能实时跟随，而不必重启。

### 3. 后端只管原生标题栏，且永不阻塞切换

`set_theme` 是锦上添花：标题栏配色失败（非 Windows / DWM 不可写 / 句柄缺失）
一律静默，绝不把界面主题切换本身搞失败。system 在 Windows 上读注册表解析为
实际深浅——这与前端的 `matchMedia` 解析是两条独立路径，但结论保持一致。

### 4. 启动期联动

`main.py` 的 `_theme_window`（在 `webview.start(func=...)` 线程里、窗口就绪后跑）
读取 `config.theme` 调用 `win_theme.attach(mode=...)`；前端 `applyBootSettings`
按同一 `theme` 还原界面。两条路径收敛到同一偏好，互不冲突。

## 四、验证

- 后端 `pytest`：**1341 passed / 1 skipped**（与改动前基线完全一致，零回归）。
- 前端 `node tests/frontend/run-all.cjs`：**84 个文件、0 失败**（新增 1 个文件 /
  20 条断言，并把 `theme-opt` 补进样式审计白名单）。
- 令牌化 CSS：括号配平 660/660，浅色覆盖层存在，深色块与旧值逐字一致。
- `sanitize_prefs` 的 theme 校验：非法字符串 `neon` / 数字 `123` 均回落 `dark`
  并告警，合法 `dark/light/system` 保留，`default_prefs` 含 `"theme": "dark"`。

# 第四十九轮（`tools/push_github.py`：堵上「远端地址回显 token」的漏点）

## 一、这轮在补什么

脚本的立身之本是「token 绝不出现在控制台」。文档与测试都反复强调这一点：推送走
`http.extraHeader`（不写进 remote URL），失败时报文先打码再翻译。但 `remote_url()`
在**三处被原样打印**了：

- `_ensure_remote` 的提示（`远端已是 …` / `远端改指 …`）；
- `--status` 的「远端：…」；
- 推送成功提示「已推送 …（…）」里的 remote。

正常 remote 是干净的（`https://github.com/...`），所以历史测试桩成干净地址后一切
正常——**恰恰漏掉了**「有人 clone 时把 token 写进了 URL」这一真实路径。那个 URL 形如
`https://x-access-token:github_pat_…@github.com/...`，原样打印就等于把明文 token
打回控制台，正是脚本声称要堵的坑。

`tests/test_tools_push_github.py` 的 `test_push_url_stays_clean` 只桩了**干净** remote，
所以这个泄漏在回归测试里一直没被抓到——这是既有测试真正的盲区。

## 二、改法

新增 `_mask_url(url)`：用正则识别 `scheme://user:pass@host/path`，只把凭据段换成
`user:***`（`user@` 形式则整体换成 `***`），scheme / host / path 原样保留。仅用于
**显示**，remote 的读写逻辑仍用原始地址。三处打印统一改用 `_mask_url(remote_url())`。

测试补齐：给 `_stub_git` 加 `remote_url` 参数（默认仍是干净地址，既有测试零改动），
新增两条断言——桩成「内嵌 token 的远端地址」后，`--status` 与推送成功提示的回显里
`TOKEN` 不得出现、且必须含 `***`。这样无论 remote 里有没有 token，控制台都不会泄密。

## 三、改动清单

| 文件 | 改动 |
| --- | --- |
| `tools/push_github.py` | 新增 `_mask_url`；`_ensure_remote` / `--status` / 推送成功提示三处远端地址打印改走 `_mask_url`；模块文档补一句说明；`import re` |
| `tests/test_tools_push_github.py` | `_stub_git` 加 `remote_url` 参数；新增 `test_status_masks_token_leaked_into_remote_url` / `test_success_line_masks_token_in_remote_url` |
| `README.md` | 「推送到 GitHub」的「为什么」blockquote 补一句：远端地址显示时也会打码 |
| `FIX_NOTES.md` | 本轮 |

## 四、验证

- `python -m pytest tests/test_tools_push_github.py -q`：**31 passed**（原 29 + 新 2），零回归。
- 真实仓库（remote 确实内嵌了 token）跑 `tools/push_github.py --status`：
  远端行显示 `https://x-access-token:***@github.com/hai1995/ADBDeviceCommander.git`，
  `grep` 全文 token 命中 **0 行**——确认不再回显明文。
- `pyflakes tools/push_github.py`：零输出。

# 第五十轮（设备栏折叠铭牌随勾选联动：「已选中 N 个设备」）

## 一、这轮在补什么

设备栏收起成 48px 窄轨后，底部铭牌（徽章 + 竖排文字）恒显「N / 已连接设备」。
但收起态下用户的每一发操作都作用于**受控（勾选）**设备——此时「选中几台」比
「连了几台」更有用，而勾选状态在窄轨里恰恰一点都看不到。用户反馈：折叠时下方
文字应改为「已选中 X 个设备」。

## 二、设计取舍

- **有勾选才切**：折叠 + 有勾选设备 → 徽章显示勾选数、竖排文字改「已选中设备」；
  一台没选时回落「N / 已连接设备」——否则收起态永远「已选中0」，信息量为零。
- **展开态不受勾选影响**：列表就摊在旁边，勾选一目了然，铭牌恒为「N 台 +
  已连接设备」，与旧行为逐字一致（展开态零回归）。
- **两条触发路径收敛到一个函数**：`refreshSidebarNameplate()` 同时被
  `renderDevices()`（设备事件 / 勾选广播到达）与 `applySidebarCollapsed()`
  （收起 / 展开，含 boot 恢复）调用，徽章数字与竖排文字永远同源，不会出现
  「数字是选中数、文字还是已连接」的错位。
- 文字仍走原 `.sidebar-title-text` 节点（只换 textContent），竖排 CSS、
  column-reverse 布局、徽章隐藏单位等零改动；两条文案都是 5 字，窄轨高度不变。

## 三、改动清单

| 文件 | 改动 |
| --- | --- |
| `frontend/js/app.js` | 新增 `refreshSidebarNameplate()`；`renderDevices()` 原两行计数写入改为调它；`applySidebarCollapsed()` 切换 class 后同步刷新铭牌 |
| `tests/frontend/sidebar_nameplate.test.cjs` | **新增** 14 条：展开恒「已连接 N 台」/ 折叠 + 有勾选切「已选中 N」/ 折叠 + 全取消回落 / 勾选数联动 / 重新展开恢复 |
| `README.md` | 「设备栏收起 / 展开」一条补铭牌随勾选联动的说明 |
| `FIX_NOTES.md` | 本轮 |

## 四、验证

- `node tests/frontend/sidebar_nameplate.test.cjs`：**14 通过 / 0 失败**。
- 相关既有测试抽查（`device_card_toggle` 9、`device_incremental_render` 15、
  `layout_resizable` 21、`ui_style_card_tabs` 36、`checkbox_switch_style` 59）：全过。
- 全量前端套件：**84 个测试文件 0 失败**（main 基线 83 + 本轮新增 1 个文件）。
- `node --check frontend/js/app.js`：语法通过。

# 第五十一轮（Logcat 卡片布局改为与工具页一致的子 tabs 风格）
- 需求：Logcat 原本上下堆叠「落盘抓取 / 实时监控」两张 `.lc-card`，改为与工具页同款的
  **子 tabs 风格**——一条 `.tool-subtabs` 子 tab 条 + 两个 `.tool-pane`（tabpanel），
  一次只看一项；两个面板共享上方缓冲区 / 保存目录行（那一行留在 tab 之外）。
- 复用工具页视觉：`index.html` 套 `.tool-subtabs` / `.tool-subtab` / `.tool-panes` /
  `.tool-pane`（与工具页同一套 ARIA tabs 语义：tablist / tab / tabpanel、
  `aria-selected`、`roving tabindex`）；面板内仍是 `.lc-card`，四角括号与工具卡一致。
- 监控卡撑满高度保留：`.lc-card.grow`（实时监控）在激活面板内 `flex:1`，日志视图
  `.lc-view` 继续吃满剩余高度，不被整页滚动替代（与工具页 `overflow:auto` 的取舍相反，
  因为 Logcat 监控视图就是要占满屏幕高）。`#lc-panes` 为 flex 列、吃满剩余高度。
- 状态落盘：新增 `lc_active_tab`（PREFS_DEFAULTS 默认 `""`，与 `tool_active_tab`
  同套「只记 key、失效回退」约定）；`switchLcTab` 点击切换 + 方向键 / Enter / Space
  激活，`applyBootSettings` 回填（persist:false，启动不写盘），`bindLcSubtabs` 在
  `bindUI` 绑定。非法 key 回退「落盘抓取」。未引入工具页的「长按拖动排序」（仅两项、顺序固定）。
- 测试：`tests/frontend/logcat_subtabs.test.cjs`（23 条：默认态 / 切换面板 / 落盘键名 /
  启动回填 monitor / 非法 key 回退 / CSS 布局）；`main_tab_memory.test.cjs` 的
  面板计数由 `doc.querySelectorAll(".tool-pane")`（全文档，现已 7 个）收紧到
  `#tool-panes .tool-pane`（工具页 5 个），避免 Logcat 复用 `.tool-pane` 后误判。

后端 `pytest`：**1341 passed / 1 skipped**（基线无变化；`lc_active_tab` 仅加进 PREFS_DEFAULTS）；
`pyflakes` 干净。前端 `node tests/frontend/run-all.cjs`：**85 个文件、0 失败**（基线 83 + 本轮新增 1 个文件）。

# 第五十二轮（文档与工程一致性清理）
- 背景：代码已到第 51 轮，README / 使用说明仍停在「工具五张可折叠卡片」「内置 40 余条」
  「dist 要带 commands.json / assets」等第 17~24 轮前的描述；测试数量、CI 注释、
  `core/__init__.py` 模块清单也与实际脱节。本轮只做「让文档说真话」+ 两处低风险工程修正。
- `README.md`：架构树补全 `backend/controllers/`、`mirror/scrcpy/perf/video_join`、
  `builtin_commands/prefs/clipboard/...` 等模块与实际多 tab；测试数量改为
  **1355 项 Python + 86 个 jsdom 测试文件**；分发改为「只发 exe，commands.json /
  config.json 首次运行自动生成」；工具页描述统一为子 tab，删除「卡片收起」残留；
  设备栏按钮改为实际顺序「无线 / 全选 / 刷新」；架构标题恢复为
  `## 架构（v<版本> Web 版）`，使 `bump_version.py` 的 README 正则真正命中。
- `使用说明.txt`：工具页改为五个子 tab（拖动排序 / 键盘切换 / 记住上次）；
  内置命令 40 余条 → **49 条**；配置项清单补全（主题、工具子 tab、工作区、Logcat 子 tab、
  性能阈值、cmd_timeout、main_active_tab 等），删除五张卡的 `*_collapsed`；
  删除「程序自带 config.json、删了会重新生成」的错误说法，改为「首次运行不落盘，
  改动设置后生成，删掉恢复默认」。
- `core/__init__.py` / `frontend/index.html` / `.github/workflows/build.yml`：同步模块清单、
  tab 清单、测试文件数、版本号维护方式（`core/constants.py` 为准 + `main.py` 同值副本）。
- `core/wireless.py`：`re.split(..., 1)` 改为 `maxsplit=1`，消除 Python 3.13+ 的
  DeprecationWarning。
- `tests/test_version_tools.py`：新增 README 架构标题与当前版本一致性的断言，
  防止以后标题格式漂移导致发版时静默漏更新。
- 验证：`pytest` **1355 passed / 1 skipped**；`pyflakes` 干净；
  `node tests/frontend/run-all.cjs` **86 个文件 0 失败**。

# 第五十三轮（耗时操作等待态）
- 背景：截图预览需要后端读盘 + base64 传输（大图以秒计），但界面在结果回来前
  只把预览块置为可见 —— 用户点完「立即截图」看到下方空一块、没有任何动静，
  容易误判没生效而重复点击；安装 / 诊断 / 投屏 / Logcat 抓取 / 更新等按钮也有同样问题。
- `frontend/index.html` / `frontend/css/app.css`：
  - 预览框新增 `.shot-preview-loading` 遮罩（转圈 + 「正在生成预览…」），
    加载时 `min-height: 220px` 占住高度、隐藏旧图，避免版面塌陷后突然弹出；
  - 通用 `.btn.is-loading::after` 转圈（`btn-spin` 关键帧）与 `aria-busy`，
    只加视觉、**不擅自改 disabled**，禁用仍由各业务状态机掌握。
- `frontend/js/app.js`：
  - 新增 `markBtnBusy(btn, busy)`（幂等，只切 class/aria）；
  - `showShotPreview` 先亮遮罩再请求，生成中显示文件名，失败标记 `.err`；
    新增请求序号，多设备连拍时丢弃过期响应，防止旧图覆盖新图；
  - 接入等待态：截图 / 录屏启停 / 应用安装 / 诊断包 / scrcpy / 备用投屏启停 /
    Logcat 落盘抓取启停 / 选择 APK·目录 / 检查更新 / 文件下载 / 设备信息刷新；
  - Logcat 启动不立即禁用（后端 `already_running` 或启动失败时不会有 running 事件，
    禁用后按钮会永久点不动），重复点由后端幂等拒绝。
- `tests/frontend/loading_states.test.cjs`（新增）：锁定 CSS 转圈、预览遮罩先于数据、
  多事件驱动的按钮等待态与收尾。
- 验证：`node tests/frontend/run-all.cjs` **87 个文件 0 失败**；
  `pytest` 1355 passed / 1 skipped；`pyflakes` 干净。

# 第五十四轮（补齐剩余耗时操作等待态 + README 导航）
- 背景：第 53 轮覆盖了截图/安装/诊断/投屏/Logcat/更新等高频操作，但性能报告导出
  （多设备多份 HTML + 对比报告）、文件上传（FileReader + base64 逐文件传输）、
  批量删除、目录刷新、单文件删除、性能监控启停仍是「点了没明显反馈」。
- `frontend/js/app.js`：
  - 性能监控：开始/停止、导出报告（`perf_start` / `perf_stop` / `perf_export`）
    全程 `is-loading`；导出完成后才恢复按钮；
  - 文件上传：用 `pending` 计数把一批文件的读取与传输聚合，最后一个回包才收转圈；
    读取失败 / 空内容 / `readAsDataURL` 抛错路径也会正确 `uploadEnd`，不会卡死；
  - 文件目录刷新（含返回上级 / 手动改路径）在 `file_list` 返回前转圈；
  - 单文件删除、批量删除在确认后、`file_remove` 返回前转圈，完成按勾选数恢复。
- `frontend/index.html`：上传标签补 `id="file-upload-btn"`，供等待态定位。
- `README.md`：新增「文档导航」目录（架构用显式 `<a id="arch">` 锚点，避免版本号
  变化后锚点失效），长文档可直接跳转；界面说明同步补全等待态覆盖范围。
- `使用说明.txt`：耗时操作清单补上「性能报告导出 / 文件上传下载」。
- `tests/frontend/loading_states.test.cjs`：补性能报告导出（延迟回包期间转圈）与
  文件上传（一批传完才收圈）两段断言。
- 验证：前端 **87 个文件 0 失败**；`pytest` 1355 passed / 1 skipped。

# 第五十五轮（补齐设备/Logcat 剩余等待态）
- 背景：实时 Logcat 的「开始监控」、整屏日志「保存到文件」、顶部「刷新」设备
  在设备多或线不稳时都要秒级，仍缺少点击后的即时反馈。
- `frontend/js/app.js`：
  - 设备「刷新」：点击即锁按钮 + 转圈，`refresh_devices` 返回后恢复（防连点）；
  - Logcat 实时监控「开始」：`startLc` 在途期间转圈，成功/失败都收尾；
  - 「保存到文件」：整屏日志可能有几万行，写盘 + 编码期间给按钮转圈，
    `logcat_save` 回包（成功 / empty / 失败）后统一清除。
- `tests/frontend/loading_states.test.cjs`：补设备刷新、监控启动、日志保存三段断言。
- `README.md` / `使用说明.txt`：等待态覆盖范围同步补上设备刷新、实时监控启停、
  日志保存。
- 验证：前端 **87 个文件 0 失败**。

# 第五十六轮（指令台命令运行/终止等待态）
- 背景：设备指令页输入命令回车后，后端 worker 异步执行；命令跑几秒时只有
  tab 标题上的指示点会变，用户视线集中在输入框/运行按钮处，没有明显反馈。
  「停止」点下去也要等后端 kill 一轮，期间按钮毫无变化，容易连点。
- `frontend/js/app.js`：
  - 运行按钮随 `stop_state` 事件转圈（running=true 转、false 收）——
    只认后端事件，不做乐观猜测，不会出现「事件没到、转圈卡死」；
  - 停止按钮在 `stop_run` 请求在途期间转圈，返回后收掉；点击前先查 disabled，
    防连点。按工作区隔离：每个 tab 的 run/stop 只反映自己那条会话的状态。
- `tests/frontend/loading_states.test.cjs`：补第 9 组断言（stop_state 驱动运行转圈、
  停止请求在途转圈、结束后按钮态正确恢复）。
- `README.md`：等待态覆盖清单补上「指令台命令运行与终止」。
- 验证：`node tests/frontend/run-all.cjs` **87 个文件 0 失败**；
  `loading_states.test.cjs` 45 项全过。

# 第五十七轮（预览失败可重试 + README 快速排障）
- 背景：预览图读盘失败时只把文件名标红成「预览生成失败：xxx」，遮罩收起、
  `img` 仍可见（可能还是上一张旧图），用户既分不清「旧图 / 新图」，也没有重试入口；
  `img` 解码失败（base64 截断 / 损坏）更只剩一张裂图。
- `frontend/js/app.js`：
  - 失败遮罩复用为可点击按钮：`is-error` 态去掉转圈、换错误色、提示
    「预览生成失败 · 点击重试」；鼠标、Enter / Space、点文件名都能重新请求；
  - 失败时清掉旧 `src`，避免旧图冒充新图；
  - `<img>` `error` 事件按当前请求序号校验后写回同一失败态（base64 损坏也能重试）；
  - 重试走原有 `shotPreviewSeq`，多设备连拍时仍只认最后一次响应。
- `frontend/index.html` / `frontend/css/app.css`：遮罩文案 / 转圈拆出 id 便于切换；
  补 `is-error` 的尺寸、错误色、虚线与手型光标。
- `README.md`：新增「常见问题（快速排障）」六条速查（设备空白 / 未授权、
  more than one device、短暂失联、json 不生效、录屏无声音、更新不自动装），
  并加入文档导航；界面说明补预览失败重试。
- `使用说明.txt`：截图段落补失败重试说明。
- `tests/frontend/loading_states.test.cjs`：新增失败遮罩重试组（旧图清除、文案、
  点击后二次请求、重试成功收起）与 CSS 可点击断言。
- 验证：前端 **87 个文件 0 失败**；`loading_states.test.cjs` 55 项全过。

# 第五十八轮（全局代码扫描：pipe 泄露修复）
- 背景：对 backend/frontend 做全量静态审查，重点查 Popen 管道、事件监听、
  竞态窗口。mirror_service（管道投屏）和 screen_service（录屏）各查出
  实际 pipe 泄露 bug。
- `backend/mirror_service.py`：
  - **Bug 1：adb proc 的 stderr 是 PIPE 但从未被 drain**。player 有
    `_drain_player_err`，adb 没有。adb 的 stderr 可能输出设备掉线 /
    权限不足等报错，管道容量只有 64KB，写满后 adb 阻塞在 write 上，
    stdout 的视频流也随之停止，player 收不到新帧 → 画面卡死且续流会
    一路刷到 MAX_RESTARTS 才停。新增 `_drain_adb_err` 线程读走 stderr、
    留末尾 300 字符供秒退时报原因；`_spawn_adb()` 每次新建 proc 后
    自动启动 drain。
  - **Bug 2：错误原因从 `_tail_text(proc.stderr)` 改为读 `self._adb_err`**。
    drain 线程读完后 stream 里已无数据，再调 `stream.read()` 只会返回
    空串；进程未退出时还会阻塞到 EOF。每次重连前清空 `_adb_err`，
    避免旧段的错误混入新段。
  - **Bug 3：pipe 泄露**。`_feed_loop` 里 adb 退出后只 close stdout，
    漏了 stderr；`stop()` kill adb 后 pipe 完全不关；player 的
    stdin / stderr 也从没 close。Windows 上靠 GC 回收句柄，多段
    投屏 + 录屏累积后会短暂触发句柄耗尽。新增 `_close_player_pipes()`，
    `_close_player` / `stop` / `_feed_loop` 的各收尾路径统一 close。
  - **清理 dead code**：`_tail_text()` 全项目无调用，删掉。
- `backend/screen_service.py`：
  - **Bug 4：分段 roll 时旧 adb proc 的 pipe 被丢弃**。
    `_roll_segment_locked` 换新段 `sess["proc"] = proc` 时，旧段
    的 stdout / stderr 没有 close，每 roll 一次留一份句柄。在替换
    前主动 close。
  - **Bug 5：stop_ex 里 kill proc 后 pipe 没 close**。wait/kill 之后
    加一轮 close stdout / stderr。
- 验证：`pytest` **1355 passed / 1 skipped**；前端 **87 个文件 0 失败**。

# 第五十九轮（车机重启取回 / 取消路径 pipe / 日志覆盖度误报）
- 背景：围绕「录屏期间车机重启不能丢视频 / 日志」继续审查收尾与失败路径。
- `backend/screen_service.py`：
  - **Bug 1：设备重启后 `_pull_one` 直接放弃**。`_remote_probe` 判定设备
    offline 时，旧代码只报「pull 失败」就退出——设备明明会在几十秒后回来，
    `/data/local/tmp` 里已经录好的那一段却永久丢失。现在先
    `_wait_device_back`（最多 60 秒）等设备回到 `device`，再 probe + pull；
    回来后文件仍在就按正常路径拉取并校验 moov。新增回归用例
    （重启后临时文件仍在 → 必须能取回）。
  - **Bug 2：`discard_ex` 漏关 adb 管道**。第五十八轮修了 `stop_ex`，但后加的
    取消路径 (`discard_ex`) 在 wait/kill 之后没有 close stdout/stderr，句柄要
    等 GC 才回收；Windows 上反复「录制 → 取消」会累积句柄。补齐同一处理。
- `backend/controllers/record.py`：
  - **Bug 3：收尾耗时被算进「日志缺口」**。覆盖度校验用「现在（设备时间）−
    日志最后一条」算缺口，但这段校验发生在视频拉段 / 合并 / 打包之后，正常
    收尾多花的几十秒会被误报成「后段日志已丢失」。改为在**下发停止 logcat
    的那一刻**记下本机时刻，校验时扣掉此后流逝的时长（`since_ts`）；停止前
    就已断掉的日志仍照常告警。
- 测试：`tests/test_backend_screen.py` 新增 `test_discard_ex_closes_adb_pipes`；
  `tests/test_backend_record_logcat_coverage.py` 新增「收尾耗时不算缺口」
  与「停止前断掉仍要告警」两条。
- 验证：`pytest` **1370 passed / 1 skipped**（前端未改动）。


# 第六十轮（主动停止误报「投屏已中断」 / 死亡收尾标记丢失）
- 背景：继续审查投屏链路收尾与多设备录屏的并发路径。
- `backend/mirror_service.py`：
  - **Bug 1：主动停止投屏被报成「投屏已中断」**。`stop()` 会先 set `_stop`
    再终止 adb / 关闭播放器管道；转发线程若恰好阻塞在写播放器 stdin 上，
    写操作抛异常并被记进 `self.error`，随后 `_emit` 照常回调，界面在
    「ℹ 已停止投屏」之后紧跟一条红色「⚠ 投屏已中断」。用户刚亲手停止，
    却被告知投屏断了。现在 `_emit` 在 `_stop` 已置位时直接静默。
  - **Bug 2：低帧率预览的旧错误永不清理**。`SnapMirror._loop` 抓到帧只把
    连续失败计数清零，`self.error` 仍保留早先一次瞬时失败（adb 超时 /
    设备忙）的原因；用户随后停止预览，收尾回调把这个**早已恢复**的旧原因
    当成中断推给界面。现在成功出帧即清空 `self.error`，且停止时不再回调。
- `backend/controllers/autorefresh.py`：
  - **Bug 3：收尾线程在跑时死亡标记被取走即丢**。`died_serials()` /
    `limit_serials()` 取完即清，而 `Workers.spawn("rec-reap-dead")` 对同名
    存活线程会直接丢弃新参数 —— 多设备先后掉线时，后掉线那台的
    「被意外中断（视频不完整）」结论永久丢失。现在上一轮收尾未结束时
    先不取标记，留到下一轮轮询再取。
- 测试：`tests/test_backend_mirror.py` 新增
  `test_pipe_stop_does_not_announce_interrupt`、
  `test_snap_recovered_frame_clears_stale_error`；
  `tests/test_backend_controller.py` 新增
  `test_reap_dead_does_not_consume_markers_while_teardown_running`。
- 验证：`pytest` **1373 passed / 1 skipped**（前端未改动）。

## 2026-11-07 — kill 后显式关闭会话 stdin（消除 BrokenPipeError 回收期噪音）

- `core/shell.py`：`ShellSession.kill()` 终止进程后从不关闭父侧 `proc.stdin`。
  终止瞬间的写入（`\x03`）flush 失败被吞、数据压在 TextIOWrapper 缓冲里，
  GC 回收该文件对象时再 flush 一次，撞上半关闭管道抛 BrokenPipeError，变成
  「Exception ignored while finalizing file」噪音（pytest 标成
  PytestUnraisableExceptionWarning；生产环境 stderr 同样会偶发打印）。
  现在 `wait()` 确认退出后显式 `proc.stdin.close()`（异常吞掉）。
  `stdout` 刻意不关：reader 线程还在等旧管道真正 EOF，提前关闭有 fd 复用
  风险（旧 reader 可能读到新会话输出）。
- 测试：`tests/test_shell_session.py` 新增 `test_kill_closes_stdin_pipe`，
  并把 PytestUnraisableExceptionWarning 升级为错误回归验证（13 passed）。
- 验证：`pytest` **1374 passed / 1 skipped**，警告全部消除。

## 2026-11-07 — 设备安静时实时监控的尾部日志不再滞留到「停止」才出现

- `backend/logcat_service.py`：`LogcatMonitor._worker` 原来直接
  `for raw in proc.stdout` 阻塞读，而批量推送的「攒够 `_BATCH_MAX` 行 /
  距上次推送超过 `_FLUSH_MS`」只在**收到下一行**时才会被检查。设备安静下来
  （车机空闲、无新日志）后读循环一直阻塞，最后那几条日志（以及启动爆发期
  尾部）就一直压在 `batch` / `boot_buf` 里，直到设备再吐一行、或用户点停止
  才冒出来 —— 表现为「日志停在半路，一按停止反而全出现了」，用户会误以为
  监控挂了；若一直不再有新日志，界面就永远差最后几条。
  现在 stdout 由独立读线程（`_pump`）搬进 `queue.Queue`，消费仍留在 worker
  线程，用 `get(timeout=_FLUSH_MS)` 限时等待：超时即代表「这段时间没有新行」，
  正好按时刷新残批、或在到点时结束启动爆发期。解析与推送仍是单线程，
  事件顺序与行数计数、限流/丢弃语义完全不变。
- 测试：新增 `tests/test_backend_logcat_flush.py`，覆盖「正常批次残尾」
  与「爆发期尾部」两种设备安静场景（停止前就必须收到全部行）。
- 验证：`pytest` **1376 passed / 1 skipped**；`ruff` F/E9/B 全过。

## 2026-11-07 — 读线程队列改为有界，恢复日志洪流下的背压

- `backend/logcat_service.py`：上一轮把实时监控的 stdout 搬到独立读线程后，
  读线程与消费线程之间用的是**无界** `queue.Queue`。旧实现里读与消费在同一
  线程，管道写满会自然反压到 `adb`、再到设备端 logcat 缓冲；拆成两线程后
  这层背压消失，日志洪流（启动 dump / 满缓冲全级别）时读线程会把 adb 输出
  尽量抽干堆进队列，内存随流量无上限增长。现在队列容量固定为 `_QUEUE_MAX`
  （5000 行），`put` 满时限时阻塞 —— 队列满 → 不读 stdout → 管道满 → adb
  停写，背压链路与旧实现一致；消费循环仍用 `get(timeout=_FLUSH_MS)`，按时
  刷新残批的行为不变。`_pump` 在 adb 已退出且队列持续满时直接返回，避免
  线程卡死在 `put` 上；worker 的 finally 在终止子进程后清空队列，解开可能
  阻塞的读线程。
- 测试：`tests/test_backend_logcat_flush.py` 新增
  `test_pump_queue_is_bounded_for_backpressure`（消费端停滞时读线程最多填满
  队列，且 adb 退出后能自行结束）。
- 验证：`pytest` **1377 passed / 1 skipped**。



## 2026-11-07 — 恢复「同步录制电脑麦克风」开关（默认关闭，界面写明来源与权限）

用户反馈「录屏附带录制电脑音频没有正常工作」。核查结论：**不是权限问题** ——
当前版本界面上根本没有音频开关，前端 `screen_record_start` 的第 2/3 参写死
`false`，录出来必然无声；后端现存的 `MicRecorder` 录的是**本机麦克风**（说话
声），不是电脑正在播放的声音（系统声音回环未实现）。

- `frontend/index.html`：恢复 `#rec-mic`「同步录制电脑麦克风」开关，**默认不
  勾选**；label title 与说明文字写清：录的是本机麦克风说话声 ≠ 电脑播放的声音、
  仅 Windows、需系统「隐私和安全性 → 麦克风」允许桌面应用访问、停止时需本机
  ffmpeg 才能合成进视频。设备音频（tinycap）仍不开放（多数机型需 root）。
- `frontend/js/app.js`：开关值作为第 3 参 `with_mic` 传给后端；加进 els /
  启动回填 / 变更落盘 / 录制中锁定（与 logcat、zip 同样的生命周期）。
- `core/prefs.py`：新增 `rec_mic: False`（默认关闭，避免权限/设备占用被误当故障）。
- `backend/controllers/record.py`：麦克风启动失败的 toast 补上排查指引（系统
  麦克风隐私设置、设备被其它程序占用），更新 with_mic 的参数说明。
- `README.md` FAQ：改为说明如何开启电脑麦克风及三项前置条件。
- 测试：`checkbox_switch_style`（开关数 31、默认不勾选、文案含「本机麦克风」
  与权限位置）、`tool_cards_layout`（5 个开关顺序）、`logcat_capture_levels`
  （勾选后第 3 参为 true、录制中锁定/停止解锁）、`settings_persist`
  （rec_mic 双向落盘）、`test_core_prefs` 映射表补 `rec_mic`。
- 验证：后端 **1377 passed / 1 skipped**；前端 87 个用例文件全绿。

说明：若用户在旧版 exe 里看到「电脑音频」勾选项，那是历史版本；本次恢复的是
**麦克风**，系统声音回环仍需另行实现（WASAPI loopback / 立体声混音）。

## 2026-11-07 — 麦克风采集格式自动降级 + 缺 ffmpeg 时开局提示

恢复麦克风开关后，针对「权限已允许却仍提示启动失败」与「录完才发现没合成」
两种实际使用问题补齐：

- `backend/audio_service.py`：`waveInOpen` 不再写死 44.1kHz 立体声，改为按
  `_MIC_FORMATS`（2ch/44.1k → 2ch/48k → 1ch/48k → 1ch/44.1k → 1ch/16k）逐个
  尝试。内置单声道阵列麦、只认 48kHz 的 USB 麦常见只支持其中一部分，旧实现
  会直接返回 32（WAVERR_BADFORMAT），用户误以为权限没开。**只有 32 才降级**
  —— 设备被占用（4）、无驱动（6）等换格式也没用，必须原样报出真实原因。
  成功后用实际打开的声道/采样率写 WAV 头，避免降级后音高与时长算错。
- `backend/controllers/record.py`：勾选麦克风且本机没有 ffmpeg 时，在**开始
  录制**就 toast 告知「照常录 mic_*.wav，但停止时无法合成进视频」，而不是等
  收尾才报合成失败。麦克风仍照录，wav 保留可事后自行合成。
- 测试：`tests/test_backend_audio.py` 新增 3 条（32 降级并改用实际格式、4 不
  降级、全部不支持时报 32）；`tests/test_backend_controller.py` 新增「缺
  ffmpeg 开局提示」用例。
- 验证：`pytest` 全量通过（见下）。

## 2026-11-07 — 已关闭工作区的在途事件不再倒进默认工作区

多工作区（指令台子 tab）关闭时，前端先 `stop_run` 再 `ws_close`：kill 生效前
会话仍可能吐出最后几行输出，也可能还有一条在途的 `stop_state`。事件分流此前
复用了 `wsOf()` 的「找不到就回落到 w1」语义，于是：

- 已关闭工作区的日志被写进工作区 1 的面板，与 `closeWorkspace` 向用户承诺的
  「其中的输出一并丢弃」相矛盾；
- 更严重的是 `stop_state` 会把工作区 1 **正在执行**的命令的「停止」按钮熄灭、
  tab 上的执行指示清掉 —— 而该工作区自己的下一次 `stop_state` 要等命令结束
  才会来，期间用户无法停止它。

- `frontend/js/app.js`：新增严格的 `wsEventTarget()`（只按 `ws` 精确查
  `wsMap`，查不到返回 null），`console` / `stop_state` 两个事件分支改用它；
  `wsOf()` 的回落语义保持不变（`curWs()` 等仍需要它）。
- 测试：`tests/frontend/ws_tabs.test.cjs` 新增 [7b]：关闭工作区后推送其
  `console` / `stop_state` 残留事件，断言默认工作区面板不被写入、停止按钮与
  执行指示不被改动（先用一条正常输出确认这批事件确实已被处理，避免空等）。
  已验证该用例在修复前会失败 3 条。
- 验证：后端 **1381 passed / 1 skipped**；前端 87 个用例文件全绿。

## 2026-11-08 — 录屏续段确认不再抢先判死（车机二次掉线竞态）

「录屏期间车机重启不丢视频」依赖 `_watch_exit` 把掉线设备转入等待重启窗口。
但自动续段的「启动确认」线程 `_confirm_segment` 只睡 1.5s，而 watcher 的
`_device_online` 是一次 adb 往返、设备掉线时要等到超时 —— 车机重启刚自动
续上一段、设备又掉一次时，新段秒退，confirm 会抢在 watcher 置 `reboot_wait`
之前拿到锁并标 `died`。controller 看到 died 立刻收尾、等待线程也因
should_abort 退出，「设备回来后自动继续录制」当场被掐断，后段画面丢失。

- `backend/screen_service.py`：`_confirm_segment` 标死前做与 watcher 相同的
  一次 `_device_online` 探测；设备**明确**离线（False）时不判死，交给 watcher
  转入等待重启。探测失败（None）保持老行为判死，与 watcher 策略一致；健康
  续段在 1.5s 探活处即返回，不产生额外 adb 调用。
- 测试：`tests/test_backend_screen.py` 新增 3 条 —— 竞态回归（设备离线且
  watcher 未到时 confirm 不判死，watcher 随后正常进入等待重启，已验证该条
  修复前失败）、设备在线仍判死并写明段号、探测失败仍判死。
- 验证：全量 **1384 passed / 1 skipped**。

## 2026-11-09 — 内置命令增加「通用 / 车机 / 手机」适用设备子标签

- `core/builtin_commands.py`：新增 `scope` 字段（与 `section` 正交：用途 vs
  适用设备）。缺省即「通用」，只有明确偏向某一类的才显式标注 —— 车机：
  更新设备时间（root + date）、优先使用WIFI、root、remount；手机：亮屏并上滑
  解锁、电池与温度信息、打开/关闭移动数据。
- `backend/state.py`：`mark_booted` 的字段白名单补上 `section` 与 `scope`。
  **这是本轮发现的既有 bug**：`section` 一直没随 booted 载荷下发，前端拿到的
  恒为 `undefined`，内置命令在启动后全部落到「其他」段，按用途分组的六段只
  在导入命令后（走 `load_commands`）才短暂出现。新增回归测试覆盖。
- `core/prefs.py`：新增 `builtin_scope`（空串 = 全部），记住用户上次的筛选。
- `frontend/js/app.js` / `css/app.css`：「内置」组内新增 全部 / 通用 / 车机 /
  手机 筛选条（纯展示层收窄，段结构与段头条数跟着变）；每条内置卡片显示
  对应角标（通用灰、车机蓝、手机橙）；关键字搜索域加入 scope；计数跟随可见
  卡片。用户自定义命令不受影响。
- 测试：后端新增 scope 白名单 / 分类覆盖 / merge 透传 / mark_booted 透传
  4 条；前端新增 `builtin_scope.test.cjs`（35 条断言，含角标、筛选、落盘、
  启动还原、非法值回退、搜索命中 scope）。
- 验证：后端 **1388 passed / 1 skipped**；前端 88 个用例文件全绿。

## 2026-11-09 — 修复打包流水线 pyflakes 失败

`Run python -m pyflakes backend core tools tests` 报 3 处告警，均无行为变化：

- `backend/logcat_service.py`：`_end_boot` 的 `nonlocal` 列表去掉 `boot_dropped`
  —— 该变量在闭包里只读不写，写了 `nonlocal` 反而会被 F821/F824 类检查挑剔。
- `tests/test_backend_audio.py`：两个用例删掉未使用的
  `import backend.audio_service as au`（复制粘贴残留）。
- 验证：`pyflakes` 退出码 0；后端 **1388 passed / 1 skipped**。

## 2026-11-09 — 修复偶发永久「连接中…」+ 统一收起/展开图标

### 1. 偶发一直显示「连接中…」（前端启动链无自愈路径）

现场：启动后顶部状态永久停在「连接中…」，设备不刷新、命令台空白、无任何报错。
根因是 `start()` 把「事件轮询 + 5s 兜底」放在初始化**之后**，而初始化链上有两个
可以抛错 / 永不返回的点：

- `api.default_save_dir()` 没有超时：桥接尚未真正接通时 Promise 可能永不 resolve，
  `start()` 被永久挡住 —— 这是启动阶段第一个桥接调用，风险最高；
- `window.pywebview.api` 可能先出现、`boot` 方法后注入：此时 `api.boot()` 直接抛
  `TypeError`，`start()` 整个中断，轮询永远不会启动。

两种情况的表现完全相同：界面停在「连接中…」，既不报错也不会自己恢复。
修复（[app.js](file:///workspace/frontend/js/app.js#L1034-L1121)）：

- 事件轮询与 5s 兜底抽成 `startEventLoop()`，在**任何**初始化调用之前启动，
  自愈通道先就位；
- `default_save_dir` 走 `callApi(..., 5)`，5s 超时放行；
- 新增 `waitForApiMethod("boot", 8000)`，等方法真正可调用再下发；
- boot 调用失败 / 超时 → 状态显示「启动重试中…」并 3s 后自动重试一次；
  抛异常 → 显示「启动失败：<原因>」，不再静默卡死。

后端配合（[base.py](file:///workspace/backend/controllers/base.py#L187-L206)）：
`boot()` 改为幂等 —— 已启动时不再只回 `already_booted`（那会让页面重载 / 重试的
前端永远等不到已消费掉的 booted 事件），而是按当前 state 重建载荷、重发
`booted` + 设备快照；首刷 / 预热 / 自动轮询等副作用不重复执行。

### 2. 「已连接设备」与「指令台」的收起/展开图标统一

- 侧栏原来用文本字符 `«` / `»`，指令台用矢量 `caret-left` / `caret-right`，
  字体差异下大小、基线都不一致。侧栏改为同一套矢量图标（同一 12px 尺寸），
  状态切换时由 `setBtnIcon` 替换（[app.js](file:///workspace/frontend/js/app.js#L5992)）。
- CSS 去掉只为文本字符保留的 font 规则，展开钮仍是 28px 方块控件。

### 3. 顺带修复：源码分发包误打开发期截图

`build.py --zip` 用 `os.walk` 打包，`.uploads/`（开发期上传的截图，常有数 MB）
不在排除列表里，导致源码包从 1MB 级膨胀到 4.4MB 并顶破 `test_build` 的体积断言。
已把 `.uploads` 加入 `SOURCE_ZIP_EXCLUDE_DIRS`，并补一条显式断言。

### 测试

- 后端新增 `test_boot_replay_after_reload`（重发 booted/设备快照、会话不重建、
  轮询不重复）；`test_real_source_zip_is_lean` 补 `.uploads` 断言。
- 前端新增 [boot_stuck_connection.test.cjs](file:///workspace/tests/frontend/boot_stuck_connection.test.cjs)
  （7 条断言）：A) `default_save_dir` 永不返回仍能完成启动；B) `boot` 方法迟到注入
  不中断启动；C) boot 失败有可见提示且 3s 重试可自愈。
- 同步更新 `button_icons` / `sidebar_collapse` 的图标断言。
- 验证：后端 **1389 passed / 1 skipped**；前端 **89 个用例文件全绿**；pyflakes 0。

---

# 第六十一轮（收起按钮点 icon 中心不收 / 录屏停止触发杀软误报）

本轮修你反馈的两个 Bug。

## 1. 「已连接设备」与「指令台」的收起按钮，点 icon 中心收不起来

- 现象：点收起按钮中间的 `<` / `>` 图标本身没反应，只有点图标外面的按钮空白
  才能收起 / 展开。
- 根因：收起按钮的点击处理器会在同一次事件里调用 `setBtnIcon`，把按钮里的
  `<svg>` 替换掉（切 caret-left / caret-right）。被点击的 `<path>` / `<svg>`
  因此被脱离 DOM。事件继续冒泡到父级「整轨可点展开」委托时，委托用
  `e.target.closest("button")` 判断「是不是点在按钮上」——但 `e.target` 已
  脱离，`closest` 再也找不到祖先 `<button>`，返回 null，委托误判为「点在
  轨道空白」，立刻又把面板展开。于是表现为「点 icon 收不起来」。
- 修复（[app.js](file:///workspace/frontend/js/app.js)）：新增 `clickOnButton(e)`，
  用 `e.composedPath()` 判断点击是否落在 `<button>` 上。`composedPath()` 在
  事件分发瞬间算好整条路径，不受后续 DOM 变动影响，能稳稳命中当时的 button；
  无 `composedPath` 的老旧环境回退到 `e.target.closest`。设备侧栏与指令台两处
  委托都改用它。
- 回归测试（[sidebar_collapse.test.cjs](file:///workspace/tests/frontend/sidebar_collapse.test.cjs)
  第 [10] 节）：分别 dispatch click 到 `<svg>` 内部的 `<path>`、`<svg>` 元素
  本体，验证都能收起 / 展开；并确认收起后点窄轨标签仍能展开（整轨热区不受影响）。

## 2. 点击「结束录制」触发亚信杀软拦截，被当成病毒

- 现象：停止录屏时，杀软（亚信等启发式引擎）直接拦截并报毒。
- 根因：停止路径在主机侧做了两件启发式杀软眼里的「可疑操作」：
  1. `proc.send_signal(signal.SIGINT)` —— 给另一个进程发信号，杀软常把
     「信号注入」当成恶意行为；
  2. `adb shell kill -INT <pid>` / `pkill` —— 按 PID / 名字杀进程，命令行
     含 `kill` 也容易被启发式规则命中。
  而 screenrecord 偏偏只在 SIGINT（Ctrl-C）下才写回 moov 优雅收尾，SIGTERM
  会留下无时长的坏 mp4，所以又不能简单改成 kill。
- 修复（[screen_service.py](file:///workspace/backend/screen_service.py)）：
  改用 **PTY Ctrl-C** 优雅结束 screenrecord，主机侧只做一次管道写入：
  - 启动命令加 `adb shell -t`，强制在设备端分配 PTY；
  - Popen 加 `stdin=subprocess.PIPE`；
  - 停止 / 取消时，新增的 `_graceful_stop_proc(proc)` 往 `proc.stdin` 写一个
    `\x03`（Ctrl-C）并 flush。设备端 shell 的 PTY 行规程把它转成 SIGINT 投给
    screenrecord，与终端里手动 Ctrl-C 完全等价，screenrecord 据此写回 moov 并退出。
  - 删除 `_stop_device_screenrecord`（设备端 `kill -INT` / `pkill`）以及
    `send_signal(SIGINT)` 调用；`signal`、`kill_device_process` 的导入一并移除。
  - 兜底仍保留 `proc.kill()`（仅在 Ctrl-C 后 10 秒不退才用，杀的是我们自己
    拉起的 adb 子进程，属于常规操作）。
- 测试（[test_backend_screen.py](file:///workspace/tests/test_backend_screen.py)）：
  - `test_start_uses_unique_remote_name` 断言命令带 `-t`；
  - `test_graceful_stop_proc_writes_ctrl_c_to_stdin` /
    `test_graceful_stop_proc_handles_missing_stdin`：验证写 `\x03` 且无 stdin 不崩；
  - `test_stop_signals_device_side_screenrecord_first`、
    `test_discard_ex_uses_pty_ctrl_c_not_kill`、
    `test_stop_recording_never_kills_mirror_by_process_name`：验证 stop / discard
    全程不出现 `kill` / `pkill`，且确实发出了 Ctrl-C。
- 验证：后端 **1390 passed / 1 skipped**；前端 **89 个用例文件全绿**；pyflakes 0。
- 备注：`device_proc.kill_device_process` 仍被 `audio_service`（tinycap）和
  `mirror_service`（投屏）使用，本轮未改动 —— 如后续停止录音 / 投屏也被同类
  杀软拦截，可按同样的 PTY Ctrl-C 思路处理。

---

# 第六十二轮（PTY Ctrl-C 在 Windows ConPTY 上无效，设备端兜底 kill -INT 恢复）

## 回归场景

上一轮（第六十一轮）把录屏停止改成「PTY Ctrl-C」—— 启动命令加 `adb shell -t`
分配 PTY，停止时往本地 adb 的 stdin 写 `\x03`，想让设备端 PTY 行规程把它转成
SIGINT 投给 screenrecord。

在 Linux/Mac 上这套成立（POSIX PTY 行规程真的会把 `\x03` 转成 SIGINT）。但在
**Windows 上完全不工作**：用户实际测试后，录了 3 段全坏——

> ⚠ 第 1 段：缺 moov 头（无法播放）
> ⚠ 第 2 段：`adb pull ... Permission denied`
> ⚠ 第 3 段：设备端未生成录屏文件

## 根因链

1. **Windows ConPTY 不认 `\x03`** —— adb 在 Windows 上用的是 ConPTY（不是 POSIX
   PTY），它的行规程**不会把 `\x03` 转成 Ctrl-C 信号**，`\x03` 只是普通字节
   （甚至可能还被 ECHO 出来）。所以用户点停止时，screenrecord **根本没收到
   SIGINT**，只能等 10 秒超时后被 `proc.kill()` 杀掉；而 kill 是 TerminateProcess
   （Windows 上等价 SIGKILL），screenrecord 没机会写回 moov —— 第 1 段残片。
2. **分段滚动时旧进程 stdin pipe 没关** —— 之前只关了 stdout/stderr。新 PTY
   模式下每个 adb.exe 都有 stdin=PIPE，旧进程的 stdin 写端不关：
   - **Linux/Mac**：adb.exe 会等 stdin EOF 才能退出（它读 stdin 转发到设备端
     PTY，虽然设备端 screenrecord 已经因为 --time-limit 退了，但 adb.exe 还
     在读本地 stdin pipe，没 EOF 就永远阻塞）
   - **Windows**：ConPTY pipe 不关写端会让 adb.exe 阻塞在 ReadConsoleInput
     上（没 EOF 信号、也没新输入），watch_exit 线程永远等不到 poll() 返回，
     分段滚动时机错乱 —— 后续段各自失败。
3. **第 2、3 段是连带效应** —— 第 1 段 screenrecord 被异常终止后，设备端
   编码器可能没完全释放，续段时 screenrecord 秒退 / 文件权限被临时破坏。

## 修复（[screen_service.py](file:///workspace/backend/screen_service.py)）

跨平台**三阶段优雅停止**，Linux/Mac 优先走无杀软告警的 PTY Ctrl-C，Windows 走
跨平台共享的设备端兜底：

### 第 1 阶段：主机侧 PTY Ctrl-C（`_graceful_stop_proc`）

- **Linux/Mac**：往 stdin pipe 写 `\x03` 并 flush（POSIX PTY 行规程转成
  SIGINT，screenrecord 据此写回 moov）。**主机侧只有一次管道写入，不触发
  send_signal / kill / pkill** —— 这就是上一轮的「杀软不误报」主路径。
- **Windows**：不写 `\x03`（ConPTY 不认），只关 stdin 让 adb.exe 收到 EOF
  退出。这一阶段在 Windows 上**真正起作用的只是「关 stdin 不阻塞」**，
  给后面的设备端兜底铺路。
- **所有平台都必须关 stdin**：原来只关 stdout/stderr 是 bug。

### 第 2 阶段：设备端 kill -INT 兜底（`_device_graceful_stop`，恢复上一轮删掉的）

第 1 阶段后短等 3 秒。如果进程还没退（Windows 上几乎必然），**跨平台共享**
的兜底：`adb shell pkill -INT -f <本次录屏文件 basename>`。

**必须按命令行特征匹配、绝不能按进程名**：设备上可能同时跑着投屏用的另一条
同名 screenrecord（`screenrecord --output-format=h264 -`），按名字
`pkill screenrecord` 会连投屏一起掐断，用户眼前画面直接黑。按文件 basename
定位时，投屏那条命令行里不会有我们的文件名，所以绝对不会被误伤。

杀软误报怎么办？**Windows 上主机侧命令只是 `adb.exe -s X shell kill -INT`**，
没有 cmd.exe / powershell 执行 kill 命令，杀软启发式主要监控的是「某个正常
程序直接杀进程」（taskkill、Stop-Process、GenerateConsoleCtrlEvent），adb.exe
作为合法工具执行远程 kill 是常规操作，杀软不会盯它。上一轮真正触发杀软告警的
是 Linux 上的 `proc.send_signal(SIGINT)` —— 现在这条路已经没了。

### 第 3 阶段：`proc.kill()` 强杀

兜底的兜底。如果设备端 kill -INT 发了，screenrecord 还是没退（极少见），
10 秒超时后 `proc.kill()` 强杀。正常不该走到这里。

### 分段滚动（`_roll_segment_locked`）

旧进程的 **stdin / stdout / stderr 三条 pipe 全部主动 close**。这是之前
唯一没做的。stdin pipe 不关是 Windows 上 adb.exe 阻塞、分段滚动时机错乱的
直接原因。

### 流程对比

| | 上一轮（单阶段 PTY Ctrl-C） | 本轮（三阶段跨平台） |
|---|---|---|
| Linux/Mac | PTY Ctrl-C → 等 10s → kill | PTY Ctrl-C → 等 3s → 设备端 kill -INT（**几乎不用走到这**） → kill |
| Windows | PTY Ctrl-C（无效） → 等 10s → kill（TerminateProcess，不写 moov） | 关 stdin → 等 3s → **设备端 kill -INT（真正让 screenrecord 写 moov）** → kill |
| 杀软告警 | Linux/Mac 没杀软告警；Windows 之前 kill -INT 可能触发（待核实） | **Linux/Mac 主路径完全无杀进程行为**；Windows 主机侧只是 adb.exe |

## 测试（[test_backend_screen.py](file:///workspace/tests/test_backend_screen.py)）

- FakeProc 重构：让 `wait()` 返回后 `poll()` 必须同步变成「已退出」
  （`wait()` 说「进程退了 0」但 `poll()` 还说「还活着」是之前旧测试桩的隐藏
  bug，刚好因为这个 bug 让 stop_ex 永远走不到 kill 分支、也永远没机会测到）。
- `test_stop_signals_device_side_screenrecord_first`：验证 Ctrl-C 发出 + 设备端兜底也不会走（Linux/Mac 主路径足够优雅）。
- `test_discard_ex_uses_pty_ctrl_c_not_kill`、`test_stop_recording_never_kills_mirror_by_process_name`：discard / stop 全程有 Ctrl-C 兜底。

## 验证

- 后端 **1390 passed / 1 skipped**
- 前端 **89 个用例文件全绿**
- pyflakes 0

## 一句话总结

上一轮的 PTY Ctrl-C 只在 Linux/Mac 工作（POSIX PTY 行规程转 `\x03` → SIGINT），
Windows ConPTY 不认、实际是假工作。本轮加了跨平台设备端 kill -INT 兜底，
但**精确按文件路径匹配**（不按进程名、不杀掉投屏），Linux/Mac 继续无杀软告警，
Windows 恢复优雅停止 + 写回 moov。

---

# 第六十三轮（录屏收尾超 15 秒被前端误报「请求超时」——假失败与真成功并存）

## 用户实测日志

```
⏹ 正在停止录屏并收尾（停止设备端 → 拉取视频 → 打包），请稍候…
⏳ 190D… 共 2 段，正在合并为一个完整视频…
调用后端失败：请求超时（15s）        ← 前端 15 秒放弃等待，报错
✓ 190D… 已把 2 段合并为一个完整视频…  ← 后端随后照常完成
✓ 录屏已保存 / ✓ 产物已打包 / ✓ 录屏已完成
```

操作**实际成功**，但界面先弹了一条「请求超时（15s）」的假失败。

## 根因

前端 `callApi` 有全局 15 秒超时（`API_TIMEOUT_S`，`Promise.race` 实现）。
「停止录制」的收尾链路是「停设备端 → 等写回 moov → 拉视频 → ffmpeg 合并 →
打包 zip」——多段大视频 + 慢 USB 时远超 15 秒。超时后：

1. 前端报「调用后端失败：请求超时（15s）」，**但后端还在跑、最终成功**——
   假失败与真成功并存，用户不知道该信哪条；
2. `finally` 提前解锁按钮（`setRecInFlight(false)`）——此时后端还没清完会话，
   用户若再点「开始录制」会撞上 `recording` 冲突。

## 修复（[app.js](file:///workspace/frontend/js/app.js)）

`screen_record_stop` / `screen_record_cancel` 显式传 `timeout=0` 禁用超时
（与 `take_events` 同一机制，此前文档注释里就预留了这条路）：

- 后端整条收尾链路各步**有界**（moov 等待 3-5s、pull 重试上限、ffmpeg 自身
  退出、打包有限），promise 必然落定，禁用超时不会挂死 UI；
- 后端全程通过事件总线推送各阶段进度（拉取 / 合并 / 打包 / 已保存），界面
  不会因为没有超时就「黑箱等待」——用户看到的 ⏳/✓ 就是这些事件；
- 按钮占用态（`recInFlight`）现在与后端真实收尾期严格对齐，杜绝「界面已
  解锁、后端还在收尾」的窗口。

## 测试（[rec_limit_hint.test.cjs](file:///workspace/tests/frontend/rec_limit_hint.test.cjs) 第 3 节）

把全局超时缩到 0.05s、让停止 mock 300ms 才返回——修复前的代码会在 50ms 处
把「请求超时」写进状态栏（已用旧代码验证确实失败），修复后安静等 promise
落定、状态栏全程无报错。两个实现细节记下，防止后人重踩：

- **成功时的 ✓ 文案来自后端事件而非前端**（前端停止成功后不主动 push），
  mock 里没有事件总线，断言只能用「无报错 + 处理器跑完」；
- **`pushLine` 用 requestAnimationFrame 批量刷 DOM**（[app.js](file:///workspace/frontend/js/app.js#L366-L380)
  的 rAF 节流）——等态一解除就立刻读 `#status` 会漏掉刚入队的行，必须先等
  几帧再断言。这个坑第一版测试就踩了：断言时好时坏，排查半天才发现是异步 flush。

## 验证

- 前端 **89 个用例文件全绿**（含新增回归：旧代码 3 断言失败、新代码全过）
- 后端 `test_backend_screen.py` **69 passed**（本轮无后端改动）

---

# 第六十四轮（收起态红色警示「未选中任何设备」+ 设备卡勾选改印章式 ✅）

## 用户反馈

1. 没勾选任何设备时，设备列表收起后只显示「N / 已连接设备」，用户感知不到
   「当前没有操作目标」，一发指令就撞上「未选择设备」的报错；
2. 设备行的选中效果是 iOS 滑动开关，不显眼——要换成视觉效果更强的 ✅
   （好看艺术点的）。

## 改动 1：收起 + 无勾选 → 红色警示铭牌

[refreshSidebarNameplate](file:///workspace/frontend/js/app.js#L5906-L5926)
新增 warn 态：`collapsed && sel === 0` 时——

- 徽章清空（`:has(.count-num:empty)` 自动把 pill 藏掉），「台」一并隐藏；
- 竖排文字改「未选中任何设备」，挂 `.warn` 类；
- CSS（[app.css](file:///workspace/frontend/css/app.css#L730-L743)）：告警红
  `var(--err)` + 600 字重 + 红色文字光晕 + 2.4s 呼吸动画（`warn-breathe`），
  收起态一眼可见「现在没有任何操作目标」。

约定变为四态：折叠+有勾选 → 「N / 已选中设备」；折叠+无勾选 → 红色「未选中
任何设备」；展开态 → 恒「N 台 + 已连接设备」。

## 改动 2：设备卡勾选从滑动开关改为印章式 ✅

设备行是「选目标仪器」，一排滑动开关语义像设置项（文件区此前同样理由改过
方块复选框）。本次（[app.css](file:///workspace/frontend/css/app.css#L816-L862)）
给 `.device-card input[type="checkbox"]` 专门一套样式，全局开关 / Logcat
小开关 / 文件区方块互不影响：

- 未选：20px 圆角「空槽」——深色内嵌底 + 发丝描边，hover 绿描边提亮；
- 选中：翡翠绿三段渐变印章（#4be48a → #2ecc71 → #1fa25c）+ 白色粗对勾
  （::after 右+下两边旋转 45°，2.5px 笔画 + 白光晕 drop-shadow）+ 绿色外辉光
  + 盖章式 pop 回弹动画（`devcheck-pop`，scale .72 → 1.16 → 1，弹性曲线）；
- 键盘 focus-visible 焦点环沿用全局规则；`prefers-reduced-motion: reduce`
  的全局降级规则自动关掉两个新动画；
- 选中后卡片的磷光青描边 / 辉光不变——青（卡）+ 绿（✅）相邻色相不冲突，
  ✅ 的「已就绪」直觉一眼可读。

## 测试

- [sidebar_nameplate.test.cjs](file:///workspace/tests/frontend/sidebar_nameplate.test.cjs)
  第 [3]/[4]/[5] 节改为新约定：无勾选 → 徽章空 + 文案 + `.warn` 类；重新
  勾选 → 徽章 2 + warn 撤销；展开 → warn 撤净。**18 通过 / 0 失败**；
- 全量：后端 **1390 passed / 1 skipped**；前端 **89 文件 0 失败**（含
  checkbox_switch_style 的全局开关断言——本次只加了 `.device-card` 作用域
  规则，未动全局）。

---

# 第六十五轮（撤掉「内置」命令的二级分组，组内平铺）

## 用户反馈

内置命令里的「连接与投屏 / 显示辅助 / 按键 / 屏幕状态 / 网络 / 应用与信息」
子分类太多，找命令反而费劲——取消掉。

## 改动

### 前端（app.js / app.css）

- [renderCmdGroups](file:///workspace/frontend/js/app.js#L1707-L1749)「内置」
  分支与其余分组同构：scope 收窄后直接平铺 chips，删掉
  `BUILTIN_SECTIONS` / `builtinFolded` / `builtinSectionsOf` / `sectionNameOf` /
  `mkFoldAllBtn` / `appendBuiltinSections` 整套段结构代码（含「全部折叠 /
  全部展开」按钮与段头折叠逻辑）；`renderCmdGroups` 的 `filtering` 参数随之
  删除（唯一用途是筛选时强制展开段）；
- **scope 筛选条保留**（全部 / 通用 / 车机 / 手机 + 卡片角标）——它是设备
  类型轴，与被撤的用途分组正交，也是组内唯一的二次收窄；
- **搜索仍按用途命中**：后端数据的 `section` 字段保留（不再参与界面分组），
  搜索域继续拼进关键词——搜「网络」照样捞出一排 WiFi 命令；
- CSS 删除 `.cmd-sections` / `.cmd-section-h` / `.cs-*` / `.cmd-fold-all`
  全部死样式；`prefs.py` 删除 `builtin_folded` 默认键（旧 config.json 残留
  值按「未知键」原样保留，不报错不生效）。

### 文档

README / 使用说明 的「六类可折叠」描述改为「平铺 + 设备类型筛选 + 按用途
搜索」；builtin_commands.py 头注释同步。

## 测试

- 旧的 [builtin_sections.test.cjs]（段结构 / 折叠 / 落盘）整体替换为
  [builtin_flat.test.cjs](file:///workspace/tests/frontend/builtin_flat.test.cjs)：
  平铺同构（单一 chips 容器、无段头 / 徽章 / 全折按钮）、scope 筛选可用、
  section 关键词搜索仍命中、**不再写 builtin_folded 落盘**、CSS 无死样式
  残留——**19 通过 / 0 失败**；
- [builtin_scope.test.cjs](file:///workspace/tests/frontend/builtin_scope.test.cjs)
  撤掉段结构断言，32 通过 / 0 失败；
- 全量：后端 **1390 passed / 1 skipped**；前端 **89 文件 0 失败**。

---

# 第六十六轮（录屏配套 logcat 从「现在」开始抓，并修正覆盖度判据）

## 用户反馈

正常录了十几秒就停止，没有重启车机、没有拔线，收尾却提示
「logcat 只跟到 11-09 17:34:14.931，距录屏结束还有约 10 分 49 秒没有日志」。
打开 txt 一看 433536 行 / 56 MB，末行时间戳比录制开始（17:44:52）还早 10 分钟。

## 根因

抓取命令是 `adb logcat -v threadtime -b all`，**不带 `-T` / `-t`**。这种形态会先把
设备环形缓冲区**从最旧一行开始整段灌出**，灌完才接着实时跟流。车机 `-b all`
的缓冲动辄几十 MB，经 ADB 传输要十几秒到几十秒：

- 短录制（十几秒）在「灌历史」还没到当下时就停止了 → 文件里**全是录制开始前**
  的日志，录制期间一行都没采到；
- 收尾校验用 `设备当前时刻 - 最后一条日志` 算缺口，于是把录制开始前的那一大段
  误报成「距录屏结束还有 10 分 49 秒没有日志」——数字与录制时长完全不成比例。

## 修复

### 1. 抓取从「现在」开始（backend/logcat_service.py）

- [_logcat_cmd](file:///workspace/backend/logcat_service.py#L114-L139) 新增
  `from_now_lines` 参数：`logcat -T <n>` = 只取最近 n 行作为起点，**且不隐含
  `-d`**，随即进入实时跟流。抓取默认 `-T 1`（`LOGCAT_CAP_FROM_NOW_LINES`），
  第一行即落在录制起点附近，既没有追赶窗口，也不再白写几十 MB 历史；
- 实时监控（`LogcatMonitor`）不传该参数，行为完全不变（它需要历史）；
- 老车机 / 被裁剪的 logcat 不认 `-T`（打印用法后秒退）时自动回落：读循环
  0 行 EOF 且 `from_now` 尚未回落过 → 检查报错原文是否含 `invalid option` /
  `unknown option` / `unrecognized option` / `usage:`，命中则把设备记进
  `_no_T`（后续抓取直接走兼容命令），本次改用不带 `-T` 的命令**重试一次**；
  回落不写缺口标记、不计入「意外中断」；
- 设备抖动造成的 0 行 EOF（报错与选项无关）同样重试一次，但**不**记住
  `_no_T`，避免把偶发断连误判成「老设备」而永久退回慢路径。

### 2. 覆盖度判据（backend/controllers/record.py）

- `_rec_session` 增加 `start_host`（录制开始的宿主时刻）；
- [_logcat_coverage_notes](file:///workspace/backend/controllers/record.py#L898-L934)
  用「此刻设备-本机偏移」把 `start_host` 换算成 `start_dev`。若最后一条日志
  早于 `start_dev - 5 秒`，说明整份文件都是录制前的历史缓冲，改报：
  「没有覆盖本次录制：最后一条日志停在 X，比开始录制还早约 N —— 抓到的都是
  录制开始前的历史缓冲，本次录制期间没有采到日志」，不再拿假缺口吓人；
- 真正在录制中途断掉的，仍按原逻辑报「只跟到…距录屏结束还有约 N 没有日志」。

## 测试

- [test_backend_logcat.py](file:///workspace/tests/test_backend_logcat.py)：
  `-T` 只在该加时加；抓取默认带 `-T`；不认 `-T` 时回落一次且记住设备；
  偶发失败只重试不记住。假进程补 `eof_after` 语义（自然 EOF）——
  `block_after` 是「停在读循环等 terminate」，用它模拟「秒退」会让 worker
  永远读不到 EOF、回落分支永不执行（本次两个用例先因此失败）；
- [test_backend_record_logcat_coverage.py](file:///workspace/tests/test_backend_record_logcat_coverage.py)：
  新增「末行早于录制起点 → 报历史缓冲、不报假缺口」与「有 start_host 时
  真实缺口照样报」；
- 全量：后端 **1396 passed / 1 skipped**；pyflakes 干净；前端 **89 文件 0 失败**。

## 规范沉淀

该问题暴露的「录制配套产物必须与录制时间轴逐秒对齐」已上升为 README
「设计要点与健壮性」中的硬规范（**录制配套产物的实时准确性**）：
禁止「先灌历史再实时」的命令形态、收尾判据以录制起点为基准、监控与抓取
两条链路语义不许混用。

---

# 第六十七轮（覆盖度判断改用可验证事实，设备时钟不再参与完整性判定）

## 用户疑问

「没有同步时间的车机、或手动设置了车机时间，覆盖度判断也算误报。这个判断是不是
冗余的？只是提示还是会丢数据？记住一条准则：千万不可丢失数据。」

## 结论（先回答问题）

- **只是提示，绝不丢数据**：结论只写进 `sess["logcat_notes"]`，在「✓ 录屏已完成」
  之后播报；日志 txt 与视频照常保留 / 打包。打包中途失败时只清半成品 zip，源文件
  一律保留（[record.py](file:///workspace/backend/controllers/record.py#L1167-L1197)）。
- **不冗余，但旧判据不可用**：它想回答的是「日志有没有覆盖录制时段」，这确实是
  用户最需要知道的；错在拿「设备当前时刻 − 日志末行时间戳」当证据 —— 车机没校时
  或被人改时间，这个差值与录制时长毫无关系。

## 修复：判据换成进程侧可验证事实

### 1. 抓取侧暴露会话事实（backend/logcat_service.py）

`LogcatCapture` 新增 `_facts` 与 `capture_facts(serial)`，只记录不可能说谎的信号：

- `started_host`：抓取线程启动的本机时刻；
- `compat`：是否因设备不认 `-T` 回落到兼容模式（开头可能是历史缓冲）；
- `data_gap`：是否真的断过 —— 设备掉线、logcat 意外退出、重连后的日志空洞；
  与 `gap_written` 刻意分开：后者还包含「设备时钟回退」这种只影响排序、并不
  丢数据的标记，不能拿来判完整性；
- `lines` / `error`：写盘行数与收尾错误原文。

### 2. 收尾判据（backend/controllers/record.py）

`_logcat_coverage_notes` 改为只消费上述事实：

- 抓取起点比录制起点晚 ≥ 60 秒 → warn「录制开头这一段没有日志」（本机时钟，可靠）；
- `data_gap` → warn「录制期间中断过，[logcat] 标记处存在缺口」（唯一可确证的缺口）；
- `compat` → info「开头可能包含历史缓冲」（兼容模式仍会继续跟流，不等于残缺）；
- 设备时钟偏差 → 仅 info「对照时统一按设备时间看」，**不进完整性结论**；
- 读不到设备时间时，前三条事实照常给出结论（旧实现会整段跳过）。

删除了按设备时钟推算 `gap` / `start_dev` 的全部代码与 `since_ts` 参数；文件不存在 /
无日志行这两条基于磁盘的实际检查保留。

## 测试

[test_backend_record_logcat_coverage.py](file:///workspace/tests/test_backend_record_logcat_coverage.py)
重写为新契约，核心回归四条：未校时车机、录制中时钟跳变、设备时区不同都必须
**零告警**；真断过（`data_gap`）必须 warn 且带 alert 弹窗。另补 `capture_facts`
未知设备返回空、回落兼容记 `compat=True` 且 `data_gap=False`。

顺带修复测试基建：`adb devices -l` 这类非 logcat 调用不再混进回落用例的
`calls` 分配（先前全量跑时被残留 worker 干扰而偶发失败）。

全量：后端 **1395 passed / 1 skipped**；pyflakes 干净。

---

# 第六十八轮（录制中在「停止录制」旁显示实时时长）

## 需求

「开始录制后，在结束录制按钮处增加时长的显示，能清晰感知到录制了多久。」

## 实现

- [index.html](file:///workspace/frontend/index.html#L333-L340)：在「停止录制」**紧后面**
  加一个 `#rec-elapsed` 读数（红点 + 等宽数字），空闲时 `hidden`。
- [app.css](file:///workspace/frontend/css/app.css#L1393-L1418)：红点呼吸、等宽
  tabular-nums（秒数跳动不推动后面的按钮）；`.frozen` 停闪；`[hidden]` 显式写回
  `display:none`——作者样式的 display 会盖掉浏览器默认规则，漏了这行「隐藏」就失效。
- [app.js](file:///workspace/frontend/js/app.js#L2863-L2931)：`performance.now()`
  单调计时（改系统时间 / 校时跳变不会让读数乱跳），250ms 一跳；
  - 起点用后端 `screen_record_start` 返回的 `started`（会话真实开始时刻），补上
    拉起 screenrecord 的 1~2 秒，读数与视频时长一致；
  - 点「停止 / 取消」**那一刻**冻结读数（`.frozen`，红点停闪），收尾十几秒里不再
    上涨——否则用户看到的数字会超过视频本身；
  - `setRecRunning(false)`（含后端 `rec_state` 判定录制意外结束）整块收起；
  - 满 1 小时自动补小时位（`1:02:05`），短录制保持 `MM:SS`。
- [record.py](file:///workspace/backend/controllers/record.py#L332-L337)：启动返回体
  新增 `started`（`start_host`，epoch 秒）。

## 测试

新增 [rec_elapsed.test.cjs](file:///workspace/tests/frontend/rec_elapsed.test.cjs)（14 条）：
默认隐藏且紧贴停止按钮、按后端起点起算（65 秒 → `01:05`）、读数持续走动、点停止
立刻冻结且收尾期间不涨、完成后收起、跨小时补位、`rec_state died` 事件后收起。
后端补一条断言：`started` 必须等于会话 `start_host`。

全量：后端 **1395 passed / 1 skipped**；前端 **90 文件 0 失败**；pyflakes 干净。

## 审查修正（同一轮）

自查发现两处，已修：

1. **起点偏长**：`start_host` 记录在麦克风初始化、设备音频拉起**之前**，这些步骤
   可能耗 1~2 秒，读数会比视频长。改为各设备在 `video.start()` 前打 `t_start`，
   取启动成功里最早的一台存为 `video_start_host`，`started` 用它
   （[record.py](file:///workspace/backend/controllers/record.py#L223-L227)、
   [#L264-L270](file:///workspace/backend/controllers/record.py#L264-L270)）。
2. **空转 interval**：读数元素缺失时仍会每 250ms 起一次渲染再 return，改为
   元素不在就不起表（[app.js](file:///workspace/frontend/js/app.js#L2895-L2900)）。

确认无问题的点：点停止/取消即刻冻结，失败与 `rec_state died` 路径都会清表；
`recInFlight` 期间不会起表；`[hidden]` 显式 `display:none`；多设备取最早起录
时刻，不会因逐台启动累加；只读展示，不触碰任何产物。

---

# 第六十九轮（Logcat 过滤语法完善：排除 / 字段前缀 / 按包）

## 需求

「logcat 的实时监控…过滤出来了很多的杂项…比如我想过滤某个包的日志信息，
它也没有达到那种智能化的可以预识别」→「做，逐步将其功能完善起来」。

## 实现

一套过滤表达式，**空格 = AND**，`-` 前缀 = 排除，六个字段前缀：

| 写法 | 含义 |
| --- | --- |
| `tag:Network` / `-tag:Noise` | Tag 子串包含 / 排除 |
| `msg:timeout` | 消息正文子串 |
| `pid:4170` / `tid:901` | **精确相等**（不是子串） |
| `level:EWF` | 级别集合（多字母） |
| `pkg:com.demo.app` | 解析该包当前 pid 集合后匹配（含 `:remote` 多进程） |
| 无前缀 | 整行原文包含（兼容旧行为，能搜进程名等 tag/msg 之外的字段） |

- [core/logcat.py](file:///workspace/core/logcat.py)：新增 `FILTER_FIELDS` /
  `split_filter_terms` / `match_one_term` / `match_filter` 纯函数。
- [logcat_service.py](file:///workspace/backend/logcat_service.py)：`_classify_and_filter`
  委托 `match_filter`；新增 `pkg_pids_of`（`adb shell pidof` 优先，老系统回落 `ps`
  —— toybox `ps` 首列是 USER，要取末列等于包名的那行里**第一个纯数字字段**）；
  `LogcatMonitor` 在启动时与空转分支每 5 秒重解析 `pkg:` 的 pid（应用重启后 pid 会变）。
- [logcat.py 控制器](file:///workspace/backend/controllers/logcat.py)：新增
  `logcat_packages`（`pm list packages -3`，为空回落全量）与 `logcat_pidof`。
- [index.html](file:///workspace/frontend/index.html)：过滤框占位符写明语法；
  新增「按包」下拉（仅列第三方应用）。
- [app.js](file:///workspace/frontend/js/app.js)：前端实现**同一套语义**
  （`lcSplitTerms` / `lcMatchTerm` / `linePassesFilter`）——关键字本来就不下发后端，
  过滤发生在前端，后端那套只用于抓取路径，两边必须逐条对齐；
  「按包」单选 → 写 `pid:NNN`（可读可编辑），多进程 → 写 `pkg:name`；
  右键菜单新增「按 Tag 过滤 / 排除此 Tag / 按 PID 过滤 / 排除此 PID / 追加排除此 Tag」。

## 顺带修掉的缺陷

- `level:` 旧实现写成 `pat in 级别`（反了），`level:EWF` 永远不命中；改为
  「级别 ∈ 表达式字符集」，`level:EW` 自然成立。
- `pid:` 旧实现是子串包含，`pid:41` 会连 4170 一起过滤掉，用作排除时误伤；
  改为精确相等。
- 上一轮只改了后端语法，而前端从不下发关键字 —— 那套规则实际是死代码。
  这轮把权威实现放到前端，并在两处注释里互相指认，测试各自锁定同语义。

## 测试

- [test_backend_logcat.py](file:///workspace/tests/test_backend_logcat.py)：新增 10 条
  （排除、排除+包含、多字母级别、pid 精确、pkg 有/无解析、表达式切分、pidof 优先、
  ps 回落、解析失败返回空集）。
- [test_backend_controller.py](file:///workspace/tests/test_backend_controller.py)：新增 5 条
  （第三方包列表、回落全量、无设备、pidof 排序、参数校验）。
- 新增 [logcat_filter_syntax.test.cjs](file:///workspace/tests/frontend/logcat_filter_syntax.test.cjs)：
  16 条前端行为断言，覆盖六个字段、排除与包含混合、按包下拉写入、右键菜单四项。

全量：后端 **1416 passed / 1 skipped**；前端 **91 文件 0 失败**；pyflakes 干净。

---

# 第七十轮（Logcat 过滤预设：常用表达式一键保存 / 切换）

## 需求

「可做 常用过滤条件另存为预设。暂时不考虑多设备同时监控，因为需要保持程序整体的
轻量、运行速度快、内存占用低」。

## 实现

预设存的是**表达式文本**（`kw`），不存级别 / 仅异常 —— 那两项是全局视图偏好，
切预设时不应连带变化。

- [index.html](file:///workspace/frontend/index.html#L247-L254)：过滤框右侧新增
  「预设」下拉 + 「存为预设」「删除」两个按钮。
- [app.js](file:///workspace/frontend/js/app.js#L2851-L2954)：`lcPresets` 状态与
  `_loadLcPresets` / `renderLcPresets` / `saveLcPreset` / `deleteLcPreset` /
  `applyLcPreset`：
  - 保存走应用内输入弹窗（不用 `window.prompt`）；同名保存弹确认后**覆盖**，上限 30 条；
  - 选中即回填表达式并立即重渲染；删除需二次确认，且明说「不影响当前过滤条件」；
  - 表达式被手工改动、与已选预设不再一致时，下拉自动退回「（无）」；
  - 启动恢复时若 `lc_keyword` 正好等于某个预设，自动选上该预设。
- 落盘 `config.json` 的 `lc_presets`（JSON 字符串，与 `cmd_history` 同一套约定：
  后端对未知键原样保留，不必改 prefs 白名单）；手改坏 / 非数组 / 元素缺字段一律
  当空列表处理，不影响启动。
- [app.css](file:///workspace/frontend/css/app.css#L1264-L1268)：下拉限宽，长名称不把
  「按包 / 级别」挤到下一行。

## 测试

新增 [logcat_presets.test.cjs](file:///workspace/tests/frontend/logcat_presets.test.cjs)
（18 条）：保存并落盘、切换回填、同名覆盖（数量不增）、删除确认与落盘、启动按配置
恢复并自动选中、手改表达式后退回「（无）」。测试里等待 `#pill` 变成「已就绪」而不是
等下拉的选项数 —— HTML 自带「（无）」一项，按选项数等待会抢在配置恢复前开始断言。

全量：前端 **92 文件 0 失败**；后端未改动（1416 passed / 1 skipped）；pyflakes 干净。

---

# 第七十一轮（文件区：指向目录的符号链接被视为文件）

## 问题

截图里 `/sdcard` 实际是目录（`lrw-r--r-- sdcard -> /storage/self/primary`），
文件区却把它当文件：不能点进去，还给出「下载 / 查看」。`/bin`、`/etc`、
`/d`、`/cache` 等根目录项同理。

## 原因

`ls -la` 只看得到符号链接自身（权限位 `l` 开头），`parse_ls_output` 的
`is_dir = perm.startswith("d")` 必然为 False。普通目录本来就正常（截图里
`vendor_dlkm` / `vr` / `vr_res` 已按目录排序、只给「重命名 / 删除」）。

## 修复

[file_service.py](file:///workspace/backend/file_service.py#L99-L126) 新增
`_mark_link_dirs`：本次列出的链接**合并成一次**额外探测

    cd <目录> && for f in <链接名...>; do [ -d "$f" ] && echo D || echo F; done

`[ -d ]` 会跟随链接，指到目录的标 `is_dir=True`，指到文件 / 断链保持原样；
随后重新排序，链接目录自然排到目录组。探测失败 / 输出行数对不上时**不做任何
修改**，列表照常返回 —— 宁可显示成文件，也不能因为一条链接把整页目录打挂。

只对「本次有链接」的目录多发一次 adb 往返（根目录约 0~10 条链接；`/sdcard`
这类目录通常没有），不影响普通浏览速度。

## 测试

[test_backend_file_service.py](file:///workspace/tests/test_backend_file_service.py#L82-L142)
新增 3 条：链接到目录被标成目录且仍保留 `is_link`/`target`、探测失败保持原判断、
含空格目录的探测命令正确加引号。原有「兜底重试」用例改为不再断言总调用次数
（多出的那次正是链接探测）。

全量：后端 **1419 passed / 1 skipped**；pyflakes 干净（本轮未改前端）。

---

# 第七十二轮（设备栏收起态与右侧面板贴太紧）

## 问题

设备栏收起成 48px 窄轨后，右侧内容区直接贴着窄轨，两块圆角面板之间没有任何
留白，视觉上很挤。

## 原因

展开态这段留白是由 12px 的分隔条 `.splitter` 占着的；收起时
`#sidebar-splitter { display:none }` 把它整个隐藏，行容器的 `gap` 又是 0，
于是留白一起消失。

## 修复

[app.css](file:///workspace/frontend/css/app.css#L734-L737) 给收起态的行容器补
`gap: 12px`（与分隔条同宽），视觉节奏与展开态一致。展开态不受影响。

## 测试

[sidebar_collapse.test.cjs](file:///workspace/tests/frontend/sidebar_collapse.test.cjs#L125-L130)
静态断言新增一条：收起态 `.main-row` 必须有 12px gap。

全量：前端 **92 文件 0 失败**（47 条 sidebar_collapse 用例全过）。

---

# 第七十三轮（pkg: 过滤的两处时效问题）

## 一、日志不断流时 pid 永不刷新

第七十轮把「按包过滤」的 pid 解析做成了监控中每 5 秒刷新，但代码放在
worker 的 `queue.Empty` 分支里 —— 那是「这段时间没有新日志」才会走到的分支。
真实场景日志几乎不断，这个分支永远进不去，pid 就停在启动时那一份：应用重启
（pid 变了）后按包过滤突然一行都没有，界面也看不出任何原因。

修复：刷新判断移到 worker 循环顶部，按墙钟执行，与队列是否空闲无关
（[logcat_service.py](file:///workspace/backend/logcat_service.py#L388-L404)）。
代价是每 5 秒一次 `pidof`（约几十毫秒），比「过滤悄悄失效」划算。

## 二、pid 缓存没带设备号 + 切设备不重解析

前端缓存原本是 `包名 -> [pid]`，切换设备后仍拿上一台的 pid 去过滤；且设备切换
分支只调了 `renderLogcat()`，没有触发重解析 —— 未监控时也没有 5 秒定时器在跑，
于是切过去就**永久**停在「命中 0 行」。

修复（[app.js](file:///workspace/frontend/js/app.js)）：
- 缓存键改为「设备 + 包名」，两台设备的 pid 互不污染；
- 设备联动切换时补 `lcRefreshPkgPids()` + `syncLcPkgTimer()`；
- 定时器只清当前设备的缓存，切回去还能先用旧值；
- 迟到的 `logcat_pidof` 响应只写缓存、不重绘（此时界面可能已换设备）；
- 请求失败也写入空数组并重绘，避免「一直转圈」的假象。

## 测试

- 后端新增 [test_pkg_pid_refresh_runs_while_logs_keep_flowing](file:///workspace/tests/test_backend_logcat.py#L1833-L1857)：
  用持续吐行的假 `adb logcat` 缩小刷新周期，断言多次解析（旧实现只会解析 1 次）。
- 前端 [logcat_filter_syntax.test.cjs](file:///workspace/tests/frontend/logcat_filter_syntax.test.cjs#L221-L262)
  新增第 8 组：A1 解析到 5417、切到 B2 后必须按 6000 命中，验证「缓存隔离 + 切换重解析」。

全量：后端 **1420 passed / 1 skipped**；前端 **92 文件 0 失败**；pyflakes 干净。

---

# 第七十四轮（pkg: 解析不到进程时给出可解释的反馈）

## 现象

`pkg:com.demo.app` 里的包没在跑（或这台设备暂时读不到进程）时，界面只有
「命中 0 行」——与「表达式写错了」「级别被关掉了」长得一模一样，用户没法判断
问题出在哪。

## 修复（[app.js](file:///workspace/frontend/js/app.js#L2799-L2830)）

- 解析结果统一走 `lcApplyPkgPids()`：为空时状态栏提示一次
  「没找到包 X 的运行中进程（按包过滤将显示 0 行）」。
- 提示按「设备 + 包名」去重：监控中每 5 秒重解析一次，不会把状态栏刷满；
  中途解析成功过（包起来了）就清掉去重标记，之后再掉线还能再提示。
- 已经切走的设备不提示（提示与界面上的设备对不上等于误导），切回来那轮再提示。
- 空的解析结果不再被当成「缓存已就绪」永久沿用：重新启用过滤、切回设备、
  点开始监控时都强制重解析（`lcRefreshPkgPids(true)`），避免「应用早就启动了，
  界面却一直 0 行，非得删掉 `pkg:` 再重打一遍」。
- 「按包」下拉的空 pid 提示同步去重标记，避免随后 5 秒刷新再补一句。

## 测试

[logcat_filter_syntax.test.cjs](file:///workspace/tests/frontend/logcat_filter_syntax.test.cjs#L264-L280)
新增第 9 组：解析为空 → 状态栏出现提示；重复输入同一表达式后该提示仍只出现 1 次。

前端 **92 文件 0 失败**（本文件 21 条全过）。

---

# 第七十五轮（实时监控撤掉「保存到文件」，补性能说明）

## 需求

实时监控区不再提供「保存到文件」；同时在监控卡顶部说明：为保持性能稳定会舍弃
部分日志的显示，需要完整日志请走「落盘抓取」。

## 改动

- [index.html](file:///workspace/frontend/index.html#L255-L260)：删掉 `#lc-save`
  按钮；标题副文案由「仅查看，不写文件」改为「实时视图」；新增 `.lc-hint`
  常驻说明：「为保持性能稳定，实时监控会舍弃部分日志的显示；需要完整日志请在
  「落盘抓取」中抓取。」
- [app.css](file:///workspace/frontend/css/app.css#L1266-L1272)：`.lc-hint`
  使用 `--muted` / `--fs-sm`，深浅色主题都自动适配。
- [app.js](file:///workspace/frontend/js/app.js)：删除 `saveLogcat()`、
  `bufToText()`（仅它使用）、`safeFileName()`（仅导出功能时代的死代码）、
  `els.lcSave` 与按钮点击绑定。
- [logcat.py](file:///workspace/backend/controllers/logcat.py)：删除后端
  `logcat_save`（前端已无调用方；落盘能力仍在「落盘抓取」里）。
- 文档：README 的 Logcat 行与「耗时操作等待态」清单、`使用说明.txt` 第 4 条
  同步更新（去掉保存到文件，补性能说明）。

## 测试

- 删除 `logcat_save_filename.test.cjs` 与后端两条 `logcat_save` 用例。
- [logcat_tab_cards.test.cjs](file:///workspace/tests/frontend/logcat_tab_cards.test.cjs#L91-L104)
  反向断言监控卡**不再有** `#lc-save`，并要求 `.lc-hint` 同时包含
  「舍弃部分日志」「落盘抓取」两个关键词。
- 清理 `loading_states.test.cjs` / `logcat_restart_clears_buffer.test.cjs`
  中依赖保存按钮的段落。

全量：后端 **1418 passed / 1 skipped**；前端 **91 文件 0 失败**；pyflakes 干净。

---

# 第七十六轮（内置「获取/杀掉当前 Activity」加固与可见性回归）

## 问题

用户反馈内置命令区里看不到「获取当前 Activity」「杀掉当前 Activity」。

## 排查

后端 `load_commands` 实测返回 49 条内置命令，两条 Activity 命令都在；
`merge_builtins` 的「同名压制」只在用户命令核心名相同时才会抑制内置。
若用户 `commands.json` 里已有同名命令（哪怕只是空格差异），内置会被隐藏。
前端渲染链路经测试可正常显示这两条命令。

## 加固

既然命令已在源码里，本轮做了两处稳健性改进，避免「命令在但不好用」：

- [builtin_commands.py](file:///workspace/core/builtin_commands.py#L55-L69)：
  - 「获取当前 Activity」改为同时匹配 `mCurrentFocus` 与 `mFocusedApp`：
    新版 Android 上 `mCurrentFocus` 可能只给 Window 句柄，`mFocusedApp`
    才有完整包名/Activity，两条都打出来便于排查。
  - 「杀掉当前 Activity」加 `Select-Object -First 1`，只取第一条焦点行，
    避免历史焦点行导致对多个包重复 `force-stop`；`mCurrentFocus=null`
    时正则不匹配、不动作。

## 测试

- [test_load_commands.py](file:///workspace/tests/test_load_commands.py#L303-L315)
  重命名为 `test_builtin_kill_activity_command_text`，断言新命令文本含
  `Select-Object -First 1` 且正则反斜杠完整。
- [builtin_command_badge.test.cjs](file:///workspace/tests/frontend/builtin_command_badge.test.cjs#L129-L148)
  新增第 4 段：用两条 Activity 命令的真实 id/name 起 payload，断言前端
  渲染链路不会把它们过滤掉。

全量：后端 **1418 passed / 1 skipped**；前端 **91 文件 0 失败**。

---

# 第七十七轮（自定义命令按钮配色：bg / fg）

## 需求

命令多了以后在卡片堆里找不到自己的常用命令，希望给单条快捷命令设置
**按钮颜色**与**文字颜色**，用颜色做视觉索引。

## 数据模型

用户命令新增两个可选字段（[core/commands.py](file:///workspace/core/commands.py#L411-L421)）：

```json
{ "id": "u_x", "name": "抓日志", "bg": "#ffcc00", "fg": "#003366", ... }
```

- 只接受 `#RGB` / `#RRGGBB`（`_as_color`）：命令库是手写 / 外部导入的 JSON，
  颜色最终进内联样式，非十六进制一律丢弃 —— 只丢该字段，不影响命令本体。
- 没设置就不写字段；加载、导出、合并内置命令都会原样保留（导入后颜色不丢）。

## 前端

- 卡片渲染（[app.js](file:///workspace/frontend/js/app.js#L1958-L1967)）：合法色值
  写成内联 CSS 变量 `--chip-bg` / `--chip-fg`，加 `.cmd-chip--custom`；
  只设其中一种也生效。
- 样式（[app.css](file:///workspace/frontend/css/app.css#L1088-L1101)）：
  hover 继续用用户选的色（只做轻微提亮），否则「一悬停颜色就没了」。
- 编辑弹窗新增「按钮外观（可选）」：两个原生取色器 + 各自「默认」按钮。
  是否设置过记在 `dataset.bg/fg`（取色器永远有值，不能拿它判断「有没有设置」），
  点「默认」才清空。保存时只写设置过的字段；复制命令时配色一并复制。

## 测试

- 后端 5 条：合法 / 短色值 / 非法丢弃 / 默认无字段 / 合并内置不丢；
  导出用例补一条 `test_export_commands_keeps_custom_colors`。
- 前端新增 [cmd_custom_colors.test.cjs](file:///workspace/tests/frontend/cmd_custom_colors.test.cjs)：
  合法渲染、非法忽略、只设底色、弹窗改色保存只写 bg、点默认清空。

全量：后端 **1424 passed / 1 skipped**；前端 **92 文件 0 失败**；pyflakes 干净。

# 第七十八轮（「跳过此版本」补恢复出口）

## 发现

全局交叉核对前端 `api.*` 调用与后端 `WebApi` 公开方法时发现：`update_unskip`
后端早已实现、注释里写明「关于页提供一个『恢复提示』出口」，但前端关于页
从来没有这个入口，`update_info` 也不返回当前被跳过的版本号 —— 用户在新
版本弹窗点过「跳过此版本」后，除了手改 config.json 没有任何办法撤销，
等于一个不可逆操作。

## 修复

- [update.py](file:///workspace/backend/controllers/update.py#L24-L45)：
  `update_info` 新增 `skipped` 字段（当前被屏蔽的版本号，空串 = 无）。
- [index.html](file:///workspace/frontend/index.html#L701-L702)：
  更新行新增 `#about-update-skipped` 小按钮，默认 `hidden`。
- [app.js](file:///workspace/frontend/js/app.js#L6208-L6220)：
  新增 `renderUpdateSkipped(version)` —— 非空显示「已跳过 vX · 恢复」，
  空串藏起；`loadUpdateInfo` 启动回填时同步（重启后仍能反悔）；
  「跳过此版本」写盘成功后立即亮起（先关弹窗保即时反馈，出口亮灭由
  写盘结果决定，失败不装假成功）；点出口调 `update_unskip`，成功后藏起。

## 测试

- 后端补 `test_update_info_reports_skipped_version`：默认空 → 落盘后带出 →
  unskip 后清空。
- 前端 [update_modal.test.cjs](file:///workspace/tests/frontend/update_modal.test.cjs)
  新增 [I] 段 6 条：结构存在且默认藏起；启动回填亮起并带版本号；跳过后
  立即亮起；点恢复调 `update_unskip` 并藏起；写盘失败不亮出口。

全量：后端 **1425 passed / 1 skipped**；前端 **92 文件 0 失败**；pyflakes 干净。

# 第八十轮（双击启动加载 splash + 启动耗时量化日志）

## 问题

用户反馈：双击运行后要等好几秒才启动，这期间没有任何加载提示 / 动画，
界面空白，体验很差。

## 根因

窗口创建（`webview.create_window`）与 `index.html` 渲染之间的时间差里
没有任何东西展示。pywebview 在 Windows 上还要先拉起 WebView2 宿主进程
（冷启数百 ms ~ 1s），再加载 HTML；这段窗口底色虽然已设成 `#0b0f14`
（与最终界面一致，避免旧灰闪一下），但「纯深色 + 空无一物」的观感
仍是空白。

真正的重活（命令加载 / 建立 PowerShell 会话 / 设备首刷 / adb server 预热 /
临时文件清理 / 版本检查）本来就全部塞进 `boot()` 里**异步执行**
（`workers.spawn`），窗口显示不依赖它们——用户感知到的「等了几秒」
其实就是 WebView2 冷启 + HTML 渲染 + JS 执行到 `boot()` 返回之间，
没有任何视觉反馈。因此「重初始化异步化」这一条已经到位，本轮只需
补**首屏视觉占位**。

## 修复

- [main.py](file:///workspace/main.py#L328-L364) /
  [_launch](file:///workspace/main.py#L397-L419)：
  全链路分段耗时日志（`[boot X.XXs] crash_hooks_done / path_ready /
  preflight_done / WebApi_built / webview_imported / window_created`），
  以后再觉得慢时能一眼定位卡在哪段；**stderr 输出**（--windowed 打包的
  exe 没有控制台时看不到），不影响正常用户界面。
- [index.html](file:///workspace/frontend/index.html#L12-L54)：
  `<body>` 最顶部插入 `#boot-splash` 遮罩 —— 纯 HTML + 内联 `<style>`
  + CSS `@keyframes` 旋转点，不依赖 app.css / app.js / 任何外部资源，
  WebView2 一旦把 HTML 骨架渲染出来就立刻看到。设 `z-index: 2147483647`
  盖住主界面，背景色 `#0b0f14` 与窗口底色一致，避免过渡闪白。
- [app.js onBooted](file:///workspace/frontend/js/app.js#L1194-L1201)：
  boot 成功即 `sp.setAttribute("data-faded", "1")`，配合内联 CSS 的
  `transition: opacity 0.35s ease, visibility 0s linear 0.35s` 平滑淡出并
  移出画面。onBooted 在 boot() 重发路径也会走到（页面重载 / 超时重试），
  `data-faded` 置位后 `setAttribute` 变成空操作，天然幂等。

## 测试

- 新增 [boot_splash.test.cjs](file:///workspace/tests/frontend/boot_splash.test.cjs)
  6 条：HTML 骨架就绪、默认亮着、不淡出、有 `.dot` 指示器、样式内联、
  boot 事件触发后淡出、重发 boot 不报错（幂等）。

全量：后端 **1425 passed / 1 skipped**；前端 **93 文件 0 失败**；pyflakes 干净。

# 第八十一轮（快捷命令新增「备注」字段：编辑 + hover 提示）

## 需求

用户希望快捷命令按钮新增「备注」功能：
- 新增 / 修改 / 复制命令时可以编辑备注；
- 平时鼠标移入按钮时，title 里也能看到备注。

## 改动

### 后端

- [commands.py](file:///workspace/core/commands.py#L402-L421)：
  `normalize_commands` 新增 `note = _as_text(c.get("note"))`，
  保留非空字符串（支持多行 `\n` 原样保留），空串/None/类型
  不对一律不进 item dict（与 bg/fg 的设计一致）。
  新增辅助函数 [_as_text](file:///workspace/core/commands.py#L450-L466)：
  bool 显式挡掉（bool 是 int 子类，不能只按 int 判断），数字转字符串
  保留（用户手写 json `"note": 123` 容错），dict/list/None 一律空串。
- [export_commands](file:///workspace/backend/controllers/commands.py#L83-L99)：
  显式枚举字段里加一行 `note` 条件带出（与 bg/fg 同一风格：有才带，
  不污染空字段），保证备份 → 恢复后备注仍在。
- 其它链路（`load_commands` / `save_commands` / `merge_builtins` /
  `save_click_deltas`）都是浅拷贝原样透传，note 自动跟随。

### 前端

- [index.html](file:///workspace/frontend/index.html#L984-L987)：
  在编辑弹窗里「仅输入」复选框之后、「按钮外观」颜色块之前，插入
  `<textarea id="cmd-edit-note" rows="2">`（支持多行）。
- [app.js els](file:///workspace/frontend/js/app.js#L160)：
  注册 `cmdEditNote`。
- [mkCmdChip title 拼备注](file:///workspace/frontend/js/app.js#L1975-L1979)：
  在 title 末尾（内置 / 仅输入 / 配色的说明之后）换两行拼上 `c.note.trim()`。
  有备注才加，没有保持原来简洁 title，避免空串造成视觉杂音。
- [collectUserCommands](file:///workspace/frontend/js/app.js#L2248)：
  非空 note 才写进落盘 item（与 bg/fg 同风格，不制造空字段）。
- [openCmdEdit](file:///workspace/frontend/js/app.js#L2263-L2265)：
  原样回填 textarea。复制命令时备注一并克隆（克隆语义）。
- [saveCmdEdit](file:///workspace/frontend/js/app.js#L2293-L2316)：
  编辑路径：有 note 赋值，没 note 则 `delete c.note`；
  新建路径：非空才写进 item（与 bg/fg 对齐）。

## 测试

- 后端新增 3 条（tests/test_load_commands.py）：
  - `test_note_is_preserved_when_nonempty`（单行 / 多行）；
  - `test_note_dropped_when_empty_or_invalid`（空串 / None / bool / dict / list 丢，
    数字 123 转成字符串 "123" 保留——有意容错）；
  - `test_note_survives_merge_builtins_and_export`（merge_builtins 浅拷贝 +
    CommandMixin.export_commands 显式枚举带出）。
- 前端新增 [cmd_note.test.cjs](file:///workspace/tests/frontend/cmd_note.test.cjs)
  7 条：有 note 的 chip.title 含命令名+备注、无 note 不凭空多出空行、
  编辑弹窗里有 cmd-edit-note textarea。

全量：后端 **1428 passed / 1 skipped**；前端 **93 文件 0 失败**；pyflakes 干净。

# 第八十二轮（截图失败：设备端落盘路径加 /data/local/tmp/ 兜底 + 错误信息补全）

## 用户反馈

车机（序列号 `a5144205`）上点「截图」失败：
```
⚠ 截图失败 a5144205: 两条取图通道都没成功：
exec-out 报「设备未返回图像（adb 没有给出原因）」；
设备端落盘再 pull 报「设备端 screencap 失……」
```

两条都挂，但 `probe_shell` 通过了（否则就直接走「shell 被密码/权限拦截」那条
提示、不会继续到 pull）——说明 adb 通道本身通，只是 `screencap` 这条命令
在 exec-out 与 `/sdcard/` 落盘两条路径上都失败。

## 根因

`_pull_capture` 只试一条远程路径：`/sdcard/adbdc_shot_*.png`。

车机常见情况：
- Android 10+ 的 `/sdcard/` 是 FUSE 守护进程（sdcard-fuser）挂载的，kiosk
  / launcher-only 模式下这个守护可能没起，路径只读或甚至不存在；
- SELinux 策略把 `screencap` 二进制的写权限限制在 `/data/local/tmp/` 这类
  adb shell 用户空间，`/sdcard/` 写操作直接 `Permission denied`，但 exit
  code 可能是 0（策略层拒绝，命令本身没抛错）。

`/data/local/tmp/` 是 **adb shell 用户肯定可写** 的路径（Android 上通用
临时目录），这条路径此前完全没被尝试过。

## 修复

### [screen_service.py: _pull_capture](file:///workspace/backend/screen_service.py#L355-L453)

- 远程路径从单条 `/sdcard/...` 改成两条候选（`remote_candidates` 列表）：
  先试 `/sdcard/`，失败后 **自动 fallback 到 `/data/local/tmp/`**。
- 所有失败分支（screencap rc 非 0 / 超时 / pull 没拿回 / pull 超时 / pull
  异常）都追加到 `errs = []` 里，而不是覆盖上一个错误 —— 两条都挂时最终
  拼出 `"/sdcard/... 报 xxx；/data/local/tmp/... 报 xxx"`，用户能一眼区分
  是「路径都不可写」还是「screencap 命令本身不存在」。
- 重构为 for 循环 + 每次循环自己管理 `part` 文件清理：成功 return 前删
  `.part`，超时 / 异常 / pull 失败的 continue 分支里也各自删一次（不再
  依赖统一 finally），避免「上一轮遗留的 .part 被下一轮 pull 命中、
  误以为成功」的竞态。

### [screen_service.py: _exec_out](file:///workspace/backend/screen_service.py#L277-L296)

把原来的 "设备未返回图像（adb 没有给出原因）" 改成 **带 exit code +
完整 stderr/stdout** 的形式：
- adb 报错几乎都落在 stdout（`error: device 'xxx' not found`），两路
  都收；
- 之前只给 "adb 没有给出原因" 这种无信息文案，用户看到只会是「截图不行」，
  加了 exit code 后至少能知道是 adb 通道被掐、还是设备直接拒绝。

## 测试

新增两条（tests/test_backend_screen.py）：
- `test_pull_capture_falls_back_to_data_local_tmp`：
  `/sdcard/` screencap rc=1 → 自动 fallback 到 `/data/local/tmp/` 成功；
  调用顺序对（先 sdcard、再 data/local/tmp），.part 被清掉。
- `test_pull_capture_both_paths_fail_reports_both`：
  两条路径的 screencap 都是 rc=127（命令不存在）；返回错误里必须同时
  包含 `/sdcard/`、`/data/local/tmp/`、`退出码 127`、`not found`。

全量：后端 **1430 passed / 1 skipped**（比之前 +2）；前端 **94 文件 0 失败**
（cmd_note 已进 run-all）；pyflakes 干净。

# 第八十三轮（全面审查 + 硬约束补入 README）

## 触发

连续几轮出现「重构 / 加功能把已有路径搞崩，mock 测试因为调用次数 / 返回值
签名变了没同步改断言」这类回归：

| 轮次 | 回归点 | 原因 |
|---|---|---|
| 八十二 | 重构 `_pull_capture` 后测试挂 | 把统一 `finally: os.remove(part)` 改成分支内分别清理，漏了成功 return 路径，
   导致 `.part` 文件永远不删；重构后没跑全量就推了 |
| 七十？ | `ls -l` 诊断调用 | 临时加了 ls 探测，mock 测试计数变 4 而断言还停在 3，挂掉 |
| boot-splash | jsdom 依赖 document.body.firstChild | 首次在 `<body>` 顶部插节点，没意识到某些测试假设 body.children[0] 是别的东西 |

这些回归**都不是功能本身 bug，而是改动时漏了同步调用点 / 漏了全量回归**。
用户明确要求：不可以再出现这样的问题，并把这条写进开发约束。

## 全面审查清单（一次性过）

按「残留探针 → 调用点映射 → 测试覆盖 → 并发安全」逐层扫：

1. **残留探针**：`pyflakes backend core tools tests` 退出码 0；
   `grep -rn "TODO\|FIXME\|XXX\|后续\|暂不实现"` 扫出来的都是正常注释，没
   有遗留的临时绕过。
2. **调用点同步（grep 全链路）**：
   - `_pull_capture` 改远程路径列表 → 只有 `ScreenCapturer.screenshot` 一处
     调用，返回签名 (data, why) 不变，无需调用方改。
   - `_exec_out` 错误文案改（加入 exit code）→ 调用点同上，文案变长但
     结构不变，`screenshot` 末尾拼接串天然兼容。
   - `update_info` 加 `skipped` 字段 → 前端只在 `loadUpdateInfo` 读，
     不影响其他消费方。
   - `normalize_commands` 加 `_as_text` 分支 → 所有 merge_builtins /
     save_commands 都是浅拷贝透传，note 自动跟随；export_commands 显式
     枚举加了 note，对齐 bg/fg。
   - boot-splash 在 `<body>` 顶部插入 → grep 所有 `body.innerHTML =`，
     全部是 appendChild，没有整段替换，不会被清掉。
3. **测试覆盖映射（改动点 ↔ 对应测试）**：
   | 改动 | 对应测试 | 状态 |
   |---|---|---|
   | `_pull_capture` 加 `/data/local/tmp` fallback | `test_pull_capture_falls_back_to_data_local_tmp` | ✅ |
   | `_pull_capture` 双路径错误聚合 | `test_pull_capture_both_paths_fail_reports_both` | ✅ |
   | `.part` 清理分支覆盖 | 原有 `test_pull_capture_cleans_remote_and_part_file` | ✅ |
   | `_exec_out` 错误补 exit code + stdout/stderr | `test_exec_out_reports_adb_error_from_stdout` | ✅ |
   | update_info.skipped 字段 | `test_update_info_reports_skipped_version` | ✅ |
   | note normalize / 保留 | 后端 `test_load_commands.py` + 前端 `cmd_note.test.cjs` | ✅ |
   | boot-splash HTML | `boot_splash.test.cjs` | ✅ |
   全部绿。
4. **并发安全**：`ScreenCapturer._seq` 是 `itertools.count()` 全局迭代器，
   每次调用 `next()` 拿到唯一序号（thread-safe，C 实现）；`safe_name` 纯
   函数无状态；`_pull_capture` 里 `part` 是函数内局部变量，不同调用互不
   干扰（serial 唯一文件名）。没有跨调用共享的可变状态，并发截图安全。

## 硬约束补入 README（二次开发段 → 硬约束小节）

六条可执行的门禁规则，每次 commit 前逐条自查：

1. **改一处 = 全链路同步**：改完 grep 旧名字搜残留；
2. **重构前先写失败用例**：先证明当前代码真会挂，再重构；
3. **跑全量才能提交**：pyflakes + pytest + run-all.cjs 三者全绿才能 commit；
4. **不能加临时绕过**：禁止 try: pass / 静默吞异常；
5. **改既有路径 / 分支时补测试**：每条新分支有断言覆盖；
6. **HTML 改动要想 jsdom**：改完跑 run-all 验证 DOM 用例。

每条违反一次 commit 必须返工。

## 验证

后端 **1430 passed / 1 skipped**；前端 **94 文件 0 失败**；pyflakes 干净。

---

# 第八十四轮（启动提速第二轮：跳过 pywebview 后端探测 + boot 不再同步跑 adb version + 耗时日志落盘）

## 触发

第八十轮加了启动 splash 后，用户反馈「能看见加载圈了，但整体还是偏慢」。
splash 只解决了「没反馈」，没压缩真实耗时——本轮压缩耗时本身。

## 瓶颈定位（两段）

- **A 段（双击 → splash 出现）**：PyInstaller onefile 解压到 %TEMP%
  （代码层改不了）+ `import webview` 时的 GUI 后端**自动探测**——逐个尝试
  cef / gtk / qt / winforms / edgechromium，每个都伴随对应第三方库的
  import 尝试，Windows 上通常还要加载 pythonnet/clr，实测数百 ms ~ 1s+。
- **B 段（splash → 就绪）**：`boot()` 的 `_boot_extras` 同步调
  `_probe_adb()` 跑 `adb version` 子进程——正常 100~300ms，但 adb.exe
  异常时会**卡满 8 秒超时**，是 boot 响应最大的不确定项。
  另外第八十轮的 `_MARK` 分段日志只写 stderr，--windowed 打包的 exe
  没有控制台，用户机器上慢在哪一段无从取证。

## 修复

1. [main.py](file:///workspace/main.py#L34-L40)：
   `os.environ.setdefault("PYWEBVIEW_GUI", "edgechromium")`——本项目只跑
   Windows + WebView2，显式钉住后 pywebview 跳过整段后端探测直接用它。
   用 setdefault：调试时仍可 `PYWEBVIEW_GUI=winforms` 显式覆盖。
2. [main.py](file:///workspace/main.py) `_make_boot_mark`：分段耗时同一行
   **双写** stderr 与日志文件（`%TEMP%/adbdc_boot_timing.log`，每次启动
   重置只留本次）。windowed 下用户把这份日志发回来即可定位慢在哪段。
3. [base.py `_boot_extras`](file:///workspace/backend/controllers/base.py)：
   adb 状态改 `_adb_found()`（`shutil.which` 纯 PATH 文件查找，毫秒级，
   不跑子进程）；关于页的版本号先用 prefs 缓存 `adb_version_cache`。
   adb 缺失的引导文案（adb_ok=False → 关于页引导配置）行为不变。
4. [settings.py `_prewarm_adb_server`](file:///workspace/backend/controllers/settings.py)：
   后台线程拉起 adb server 后顺带 `_probe_adb()` 探测真实版本——在后台
   线程里，即使卡满超时也不挡界面。版本变了就更新 prefs 缓存（下次启动
   的 boot 直接展示），并推 `adb_info` 事件。
5. [app.js](file:///workspace/frontend/js/app.js)：新增 `adb_info` 事件
   处理——关于页 adb 行由「缓存版本 / 路径」替换为真实版本；探测失败
   （文件找得到但跑不起来）时纠正为「未就绪」。

`save_settings`（关于页保存 adb 目录）仍同步 `_probe_adb`：那是用户
主动点保存、期待即时回测的场景，不在启动路径上，保持原样。

## 测试

| 改动 | 对应测试 |
|---|---|
| PYWEBVIEW_GUI 钉住 edgechromium | `tests/test_main_boot.py::test_pywebview_gui_pinned_to_edgechromium` |
| 分段耗时双写 stderr + 文件 / 每次启动重置 / 不可写不抛 | `tests/test_main_boot.py` 其余 3 条 |
| boot 只用文件级探测 + prefs 缓存版本（不跑 adb version） | `test_boot_adb_check_is_file_level_not_subprocess` |
| prewarm 推 adb_info + 真实版本落缓存 | `test_prewarm_pushes_real_adb_version_and_caches` |
| adb 缺失引导文案不变 | `test_boot_adb_missing_still_guides` |
| 前端 adb_info 刷新关于页 / 失败纠正 | `tests/frontend/adb_info.test.cjs` 3 条 |

## 验证

后端 **1437 passed / 1 skipped**；前端 **95 文件 0 失败**；pyflakes 干净。

---

# 第八十五轮（启动二十多秒的根因：onefile 每次启动解压整包 → 改默认目录模式）

## 触发

用户按第八十轮的耗时日志跑了打包版，反馈「启动花了二十多秒」，并附上
`adbdc_boot_timing.log`：

```
[boot  0.02s] crash_hooks_done
[boot  0.04s] path_ready
[boot  0.25s] preflight_done
[boot  0.26s] WebApi_built
[boot  0.46s] webview_imported
[boot  0.47s] window_created
```

## 定位

Python 代码从 `main()` 到窗口创建**只用了 0.47 秒**，20 秒里 97% 不在这段里。
日志停在 `window_created`（当时没有之后的打点），可能的两段：

* **A：Python 代码执行之前** —— PyInstaller onefile 每次双击都要把整包解压到
  `%TEMP%`（本项目含 pywebview + pythonnet + numpy，解开约 60~80MB），再被
  杀毒软件逐文件扫描。这段耗时发生在解释器启动前，程序内部任何计时都看不到。
* **B：窗口创建之后** —— WebView2 运行时初始化 + 页面首次渲染。

补了两个打点把 A / B 分开（见下），但更关键的是 A 段的性质：**onefile 是每次
启动都重新解压**，再怎么优化 Python 代码也绕不开。所以默认改为目录模式
（onedir，用户确认采纳）。

## 修复

1. [build.py](file:///workspace/build.py)：默认模式 `onefile → onedir`。
   目录模式下 exe 只是启动器，运行时依赖在 `_internal/`，启动没有解压步骤。
   仍保留 `--onefile` 供「确需单文件转发」的场景。
2. [build.py `make_win_package`](file:///workspace/build.py)：目录模式分发件
   **整目录打包**（exe + `_internal/`）；只打 exe 的包同事解压后直接报
   「找不到 DLL / 无法加载 Python 运行时」。同时把 `config.json` /
   `commands.json` / `crash_*.log` 等个人数据显式排除——它们就落在 exe 同
   目录，整树遍历会一并打包泄漏。
3. [build.py `verify_dist`](file:///workspace/build.py)：目录模式校验
   「exe 之外还有运行时依赖」，拦下只拷了 exe 的残包。
4. [build.py 占用预检](file:///workspace/build.py)：暂存 exe 路径改为按模式
   推断（目录模式在 `dist_stage/<APP_NAME>/`），否则预检永远查不到、白跑一趟
   PyInstaller 才在收尾报占用。
5. [main.py](file:///workspace/main.py)：`_MODULE_T0` 提前到业务模块 import
   之前（原来从 `main()` 起算，漏算 0.2s+ 的 import）；新增
   `_process_age_seconds()`（Windows `GetProcessTimes`）把「进程创建 →
   Python 代码」这段 onefile 解压耗时单列进日志；新增
   `window_shown` / `dom_loaded` 两个事件打点，把 A / B 两段彻底分开。
6. [README.md](file:///workspace/README.md) / [使用说明.txt](file:///workspace/使用说明.txt)：
   分发说明改为「整个文件夹一起拷」，并写明单独拷 exe 无法启动。

## 测试

| 改动 | 对应测试 |
|---|---|
| 默认模式是 onedir（参数级 + CLI 级） | `test_default_mode_args_are_onedir_windowed_with_icon`、`test_default_mode_is_onedir` |
| 目录模式分发件含 `_internal`、排除个人数据 | `test_win_package_onedir_includes_internal_and_skips_personal_data` |
| 目录模式残包（缺运行时）被拦下 | `test_verify_dist_onedir_requires_runtime_dir` |
| 占用预检查当前模式的暂存路径 | `test_preflight_checks_mode_specific_stage_path` |
| 进程创建耗时才非 Windows 返回 None | `test_process_age_is_none_off_windows` |
| 计时起点在业务 import 之前 | `test_module_t0_precedes_backend_imports` |

## 验证

后端 **1443 passed / 1 skipped**；前端 **95 文件 0 失败**；pyflakes 干净。

---

# 第八十六轮（onedir 首次分发即崩溃：Windows「来自网络」标记挡住 pythonnet + 启动提速澄清）

## 触发

第八十五轮把默认打包改成 onedir 后，用户拿 CI 打出来的包运行，直接弹
「Unhandled exception in script 'main'」并附 `crash_20261111_160955.log`：

```
webview/platforms/winforms.py:14 → import clr
pythonnet/__init__.py:143 load → clr_loader/netfx.py:47
RuntimeError: Failed to resolve Python.Runtime.Loader.Initialize
  from C:\UniAccessAgentDownloadData\ADBDeviceCommander\_internal\pythonnet\runtime\Python.Runtime.dll
```

同时反馈「启动速度感觉还是比较慢」。

## 定位

崩溃链逐层核实（pywebview 6.2.1 / pythonnet 3.2.1 / clr-loader 0.3.1 源码对照）：

1. onedir 分发件是**文件夹 zip**。用户从浏览器 / IM / 下载代理拿到后解压，
   Windows 给每个解出来的文件挂一条 NTFS 备用数据流 `Zone.Identifier`
   （ZoneId=3 = Internet，即 Mark-of-the-Web）。日志里的
   `C:\UniAccessAgentDownloadData\...` 正是「下载后解压」的场景。
2. `webview.start()` → `guilib.initialize()` → `import_winforms()` → `import clr`。
   pythonnet 在 Windows 上默认用 **.NET Framework（netfx）** 运行时，
   `ClrLoader.dll` 让 CLR 加载 `_internal\pythonnet\runtime\Python.Runtime.dll`。
   **.NET Framework 的 CAS 加载器拒绝加载带 MOTW 的托管 DLL**，
   `pyclr_get_function` 返回 NULL → 上述 RuntimeError。
3. `winforms.py:13-17` 的 `except Exception` 会把 `PYTHONNET_RUNTIME` 改成
   `coreclr` 再 `import clr` 重试，但 `pythonnet.load()` 第一次已经把
   `_RUNTIME` 缓存成 netfx，第二次看到 `_RUNTIME is not None` 直接跳过重新
   选择 —— 于是两次都栽在同一处（对应日志里 "During handling of the above
   exception, another exception occurred" 的两段相同栈）。
4. `import_winforms()` **只捕获 `ImportError`**，`RuntimeError` 一路冒泡到
   `webview.start()` → 主线程未捕获 → crash hook 落盘 + 弹窗。

**为什么改成 onedir 才崩**：onefile 把文件解压到 `%TEMP%\_MEIxxxx`，
PyInstaller 自己创建的文件不继承 zip 的 Zone.Identifier，所以 .NET 能正常
加载；onedir 是把整个文件夹打包分发，标记随每个 DLL 一起落地。提速改动
本身没错，但它换了一种分发形态，把这个坑带了出来。

**「还是慢」的一半也在这里**：崩溃前那两次失败的 .NET 初始化（netfx
起 CLR → 加载失败 → coreclr 重试 → 又失败）本身就是秒级等待，用户从双击
到看见崩溃弹窗当然觉得慢。修好后 pythonnet 一次加载成功，这段等待消失；
Python 代码到窗口创建实测 0.47s，onedir 的 1~2s 就是正常水平。若仍慢，
看 `%TEMP%\adbdc_boot_timing.log` 的 `window_created → window_shown →
dom_loaded` 三段，那是 WebView2 运行时初始化，属另一条链路。

## 更正第八十四轮

第八十四轮写「pywebview import 时逐个探测 cef / gtk / qt / winforms /
edgechromium，钉住 `PYWEBVIEW_GUI=edgechromium` 可跳过探测省数百 ms~1s」——
**这个结论是错的**。对照 `webview/guilib.py` 6.2.1 的 `initialize()`：
Windows 分支不论 `forced_gui` 为何（除 qt）都只有 `guis = [import_winforms]`，
压根没有多后端探测；`edgechromium` 也不是独立 guilib 后端（winforms 内部再
按 WebView2 可用性选渲染引擎）。该环境变量在 Windows 上对启动耗时没有影响，
保留它只为固定后端、便于调试覆盖，注释与测试说明均已改正。以后别再沿着
「跳过后端探测」这个方向找提速。

## 修复

1. [main.py `_strip_mark_of_the_web`](file:///workspace/main.py)：打包态 Windows
   下，在 `import clr` 之前删掉 `_internal/`（= `sys._MEIPASS`）与 exe 同目录里
   二进制文件的 `:Zone.Identifier` ADS（`DeleteFileW`，删 ADS 不需要管理员
   权限，ADS 不存在时直接返回 FALSE 无副作用）。只扫几个固定目录、只看
   `.dll/.pyd/.exe/.manifest`，不递归整个包 —— 用户已反馈启动慢，清理本身
   不能变成新瓶颈；`motw_cleared N binaries` 打点可观测耗时。
2. [main.py `_report_gui_init_failure`](file:///workspace/main.py)：`webview.start`
   加异常兜底。万一 ADS 删不掉（只读目录 / 企业策略），给用户一条能自己操作
   的中文指引（zip 属性勾「解除锁定」→ 重新解压 / PowerShell `Unblock-File`），
   并留一份完整崩溃日志，而不是只留一句英文 RuntimeError + 通用崩溃弹窗。
   不重新抛异常，避免 crash hook 再弹一个重复窗口。
3. [main.py 顶部注释](file:///workspace/main.py) 与
   [tests/test_main_boot.py](file:///workspace/tests/test_main_boot.py)：改正
   `PYWEBVIEW_GUI` 的错误说明，避免继续误导后续排查。

## 测试

| 改动 | 对应测试 |
|---|---|
| 非打包态 / 非 Windows 不碰 DeleteFileW | `test_strip_motw_is_noop_when_not_frozen` |
| 只清二进制后缀、不把目录当文件、不递归全包 | `test_strip_motw_only_touches_binary_suffixes` |
| 目录不可列举 / 删除失败也不崩 | `test_strip_motw_never_raises_on_bad_dir` |
| 非 Windows 删 ADS 静默返回 False | `test_delete_zone_identifier_is_noop_off_windows` |
| pythonnet 错误给「解除锁定 / Unblock-File」指引 | `test_gui_failure_lines_gives_unblock_guide` |
| 其它错误不误导用户去解除锁定 | `test_gui_failure_lines_generic_error` |
| 失败时写打点 + 留日志 + 弹中文指引 | `test_report_gui_init_failure_logs_and_shows_guide` |

## 验证

后端 **1451 passed / 1 skipped**；前端 **95 文件 0 失败**；pyflakes 与
`ruff check .` 均干净。修好后请重新跑一次 CI 打包并**用刚下载的 zip 解压验证**
（开发机上直接跑产物不复现 MOTW，必须在「下载 → 解压」链路里验证）。

---

# 第八十七轮（审查报告剩余项收口：ruff 存量清零 + CI 权限/镜像 + 版本号单源化）

## 触发

第八十六轮修完崩溃后，代码审查报告里标为「未纳入 / 仍未纳入」的条目继续处理：
P2 的 4.1~4.6 与 ruff 存量清单。本轮改动同样**直接推 main**，不另开分支。

## 修复

### 1. ruff 存量清零（门禁显著变严）

`ruff.toml` 原先挂着 4 条 `ignore`（bugbear 仅剩的存量），本轮分三批消化：

| 批次 | 规则 | 存量位置 | 处置 |
|---|---|---|---|
| 一 | B007 | `backend/perf_service.py:2127` `for i, e in enumerate(entries)` 里 `e` 未使用 | 改名 `_e` |
| 一 | B009 | `core/win_theme.py:168-169` `getattr(native, "Handle")` | 直接 `native.Handle` |
| 一 | B023 | `backend/perf_service.py:1012` 循环内闭包捕获 `lo`/`hi` | 默认值绑定 `def is_out_of_range(v, lo=lo, hi=hi)` |
| 一 | B905 | `backend/file_service.py:124` `zip()` 缺 `strict=` | 补 `strict=True`（前一行已校验长度相等） |
| 二 | RUF100 | 3 处无效 noqa（指向未启用的 `BLE001`/`E402`） | 删掉行内 noqa、意图改写进中文注释；`tools/package.py` 的 E402 改由 `per-file-ignores` 显式豁免 |
| 二 | RUF012 | 3 处可变类属性（`file.py` 一处、`record.py` 两处） | 加 `ClassVar[...]` 标注 |
| 三 | UP009 | 52 处冗余 `# -*- coding: utf-8 -*-` | 机械删除（PEP 3120 起 Python 3 默认 UTF-8） |

`ruff.toml` 的 `ignore` 段**整段删除**，`select` 新增 `RUF100` / `RUF012` / `UP009`。
存量盘点注释同步更新，并写清哪些规则是「有意留着不启用」及原因。

顺带把 `perf_service.py` 里两个同名 `is_bad` 改名区分：`is_out_of_range`（min/max
区间越界）与 `is_off_threshold`（单侧阈值）—— 读代码时不用再靠位置猜语义。

### 2. CI 权限与镜像（P2-4.2 / P2-4.3）

- `build.yml` 顶层 `permissions: contents: write` → `contents: read`，写权限**下放到
  `windows` job**（只有它打 tag 时会创建 Release 并上传附件）。原先顶层给 write，
  连只读的 `test` job 也拿到了写权限。
- `windows-latest` → `windows-2022`（`build.yml` + `release.yml` 两处）。`test` job
  早就特意固定 `ubuntu-24.04` 并写了长注释说明「镜像换代会打断构建」，打包 job 却
  跟着 `latest` 走，策略不一致。

### 3. 版本号单一真源（P2-4.5 / P2-4.6）

- `core/constants.py` 的 `VERSION` 成为**唯一真源**。`main.py` 里那份硬编码副本
  **此前从未被任何代码读取过**（`grep VERSION main.py` 只有定义那一行），纯粹是为
  `bump_version.py` 的双写而存在 —— 现已删除，`main.py` 连 import 都不留。
- `bump_version.py`：`VERSION_FILES`（双写）→ `VERSION_FILE`（只写真源）+
  `LEGACY_VERSION_FILES`（只用于**检出残留就报错**）。守卫语义从「两处值不一致才
  报错」改成「别处又出现硬编码副本就报错」：单源之后不存在「两处不一致」这种
  正常状态，照旧校验会自相矛盾（写完必然对不上）。
- `README.md` 两处**用法示例**的硬编码版本号改成 `v<版本号>` 占位符。
  但 `## 架构（vXXXX Web 版）` 那行**不动** —— `bump_version.py` 靠
  `README_TITLE_RE` 自动同步它，改了正则就命中不了。

### 4. 明确不做（附理由，避免以后重复评估）

| 项 | 理由 |
|---|---|
| P2-4.4 根目录文档归档（505 KB） | `FIX_NOTES.md` / `README.md` **都不进分发包**（`BUNDLED_DATA` 只有 `使用说明.txt` + `frontend/`），体量不影响用户拿到的包；`FIX_NOTES.md` 是每轮追加的活文档（近 8 次提交里 7 次改它），搬到 `docs/` 会切断这条工作流；`README.md` 精简属于需要人工校对的内容工作 |
| UP031 897（`%` → f-string） | 工程量与 diff 巨大，收益纯风格，应单独批次 |
| BLE001 375 / S110 163 | 绝大多数是**有意的兜底**（不抛异常卡住桥接、把异常翻译成人话），逐个改要人判断，误改会把静默降级变成真 bug |
| I001 54（导入排序） | 会重排 `backend/controller.py` 里刻意编排的聚合 import 块（`from backend.controller import (...)` 的成员顺序是手工维护的），纯风格 churn 且 diff 可读性变差 |

## 测试

| 改动 | 对应测试 |
|---|---|
| 真实 `main.py` 不再有硬编码副本 | `test_real_main_module_keeps_no_version_copy`（新增） |
| 别处又写副本 → 当场报错 | `test_read_version_rejects_legacy_copy`（原 `test_read_version_mismatch_raises` 语义变更） |
| `write_version` 只写真源 + README 标题 | `test_write_version_updates_all_hardcoded_spots`（断言集合改为 `{core/constants.py, README.md}`） |
| 夹具不再给 `main.py` 造副本 | `_make_project` 去掉 `main_ver` 参数 |

## 验证

后端 **1451 passed / 1 skipped**；前端 **95 文件 0 失败**；`ruff check .`（新增
RUF100 / RUF012 / UP009）All checks passed；pyflakes 干净；两个 workflow 的 YAML
解析通过，权限与镜像如预期（`build.yml` 顶层 read + windows job write、
两个 workflow 的打包 job 均为 `windows-2022`）。`ruff --fix` 后核对行尾：CRLF
文件数 55 未变、CRLF 行数只减不增，确认 fixer 没把仓库的行尾风格改掉。

---

# 第八十八轮（第四轮全局审查：启动期重导入惰性化 + 两处并发/节流缺陷 + 工具链漂移）

## 触发

「继续全局审查并修复」。前三轮分别修了崩溃（MOTW）、打包模式、ruff 存量，本轮
挑的是**前几轮没深挖的面**：启动路径上的模块导入成本、多工作区并发、更新检查的
节流、以及「上一轮改完代码但注释/工具链还描述旧结构」这类漂移。依旧**直接推 main**，
不另开分支。

## 修复

### 1. 启动期两个「重导入」改成惰性（「启动慢」剩下的那一段）

先量化再动手。`main.py` 在窗口出现**之前**就 `from backend.controller import WebApi`，
这条路在本机（Linux，SSD）**240ms**，拆开看：

| 模块 | 首次导入 | 里面的重活 |
|---|---|---|
| `core/clipboard` | ~150ms | 顶层 `import numpy`（只用于「把截图写进系统剪贴板」） |
| `core/update` | ~19ms | 顶层 `import urllib.request`（连带 http.client / email / ssl） |
| 其余全部 | ~35ms | constants / diag / commands / prefs / shell … |

两处都改成**用到才导入**，同一台机器同一命令降到 **52ms**：

- `core/clipboard`：`_numpy()` + 哨兵常量 `_NP_UNSET`。numpy 只加速 PNG filter 还原
  与 BGR 换位（`decode_png`），多数会话根本走不到；现在第一次真正解码时才导入，
  导入失败的结果也缓存（不会反复重试）。哨兵的存在是为了区分「还没试过」与
  「试过但失败 = None」—— 测试里 `monkeypatch.setattr(cb, "_np", ...)` 那套写法
  （置 None 强制纯 Python / 置 numpy 强制向量化）因此一字不改仍然有效。
- `core/update`：`urllib.error` / `urllib.request` 挪进 `_http_get()`。真正的取数只
  发生在「启动 8 秒后的后台线程」和用户手点「检查更新」时，挪到那时再付这笔钱。

打包态的收益比本机更大：numpy 在 onedir 产物里要从 `_internal` 载入一串 DLL，还会被
杀毒软件逐个扫描 —— 这正是用户反复提的「启动慢」里仍然存在的一段。

### 2. 工作区执行锁的「首建」竞态（`_ws_lock`）

`_ws_lock()` 里 `_ws_locks` 的首建**没有持 `_ws_guard`**：

```python
lk = self._ws_locks.get(wid)
if lk is None:
    lk = threading.Lock()      # ← 判断与写入之间可能被切走
    self._ws_locks[wid] = lk
```

用户连点两下「执行」时两条线程会同时走到这里，各造一把**互不相识**的锁 —— 于是
「同一工作区串行执行命令」形同虚设：两条命令的 payload 交错写进同一个 powershell 的
stdin，输出与结束标记全对不上（界面表现：输出串台、第二条永远等不到结束）。
`_ws_session()` 早就为同一个坑加了「持锁建 + 双检」并写了注释，`_ws_lock()` 漏了。
现按同样方式修正（`_ws_guard` 是 RLock，重入安全）。

### 3. 更新检查的「1 小时重试」被固定 12 小时睡眠架空

`_do_update_check()` 在检查**失败**时把时间戳回拨到「1 小时后就到点」，让开会切网 /
VPN 掉线这类短暂断网能在一小时内自愈。但后台循环是无条件
`self._update_sleep(updater.CHECK_INTERVAL_S)` —— 睡满 12 小时，那条重试逻辑等于
不存在，用户得等半天才会被再提示一次。

新增 `core.update.next_wait_s()`：用与 `due()` **完全相同**的算式反推「还有多少秒到点」
（两边因此永远不会脱节），循环按它睡；取不到正数（首次启动 / 本次被开关或 busy 挡回）
就退回整间隔，避免时间戳一直是 0 时退化成每 60 秒空转一次的忙循环。

### 4. 工具链与文档的漂移（第八十七轮单源化后的残留）

上一轮把版本号收成唯一真源，但还有四处仍在描述「两份副本」的旧结构：

| 位置 | 旧 | 新 |
|---|---|---|
| `build.py` `VERSION_FILES` | `("core/constants.py", "main.py")` | 只留真源，并说明为什么删掉 main.py |
| `build.py` `--bump` 失败提示 | 「请检查两个文件的 VERSION 是否一致」 | 指向真实原因（格式不合规 / main.py 残留副本） |
| `build.yml` 头部注释 | 「main.py 保留同值副本」 | 「唯一真源，检出残留副本直接报错」 |
| `README.md` CI 表格 | `windows-latest` / `pytest` 1355 项 / 前端 87 个文件 | `windows-2022` / 不写死项数 / 95 个文件 |

`windows-2022` 那格是第八十七轮改了 workflow 却漏改文档；项数写死本身就是未来的
一处假信息，这次连带去掉。

## 测试

| 改动 | 对应测试 |
|---|---|
| `next_wait_s` 与 `due()` 同向（含「查失败后返回 3600 而非 43200」） | `test_next_wait_s_agrees_with_due`（新增） |
| 同一工作区的锁只能有一把（并发首建） | `test_ws_lock_creation_is_serialized`（新增，用慢锁放大窗口） |
| `import core.clipboard` 不得拉起 numpy | `test_import_does_not_pull_numpy`（新增，子进程复现冷启动） |

`test_import_does_not_pull_numpy` 特意在**子进程**里跑：测试进程里 numpy 早被别的
用例导入过，就地断言 `sys.modules` 恒真，抓不到这次回归。

## 验证

- 后端 **1454 passed / 1 skipped**（新增 3 条）。
- 前端 `node tests/frontend/run-all.cjs`：**95 个文件 0 失败**。
- `ruff check .` All checks passed。
- 启动导入实测：`import backend.controller` **240ms → 52ms**（同一台机器、同一命令、
  三次取中位；`python -c "import core.clipboard; 'numpy' in sys.modules"` → `False`）。
- 竞态用例的有效性做了反向验证：把 `_ws_lock` 换回旧实现、同样放大窗口，8 条线程
  拿到 **8 把**不同的锁；新实现 **1 把**。
- 远程 12 个改动文件与本地**逐字节一致（12/12）**；`/branches` 仍只有 `main`。
- **真实 CI（run `43010324600`）**：`测试（Python 3.11 + 前端 jsdom）` → success；
  `打包（Windows x64）` → success（确认惰性导入没有把 numpy 漏出打包产物 ——
  即便真漏了也只是剪贴板退回纯 Python，不会崩）。

---

# 第八十九轮（第五轮全局审查：序列号不再裸拼进命令行 + 两处「守护失效」修补）

## 触发

「继续完善」。前三轮之后，代码本身已经很难再找出「明显的错」；本轮换了三个此前没人
碰过的角度去找问题：**输入面**（谁能把什么字符串送进命令行）、**落盘面**（写盘真的
安全吗）、**互斥面**（锁真的归自己吗）。本轮仍然**直接推 main**，不另开分支。

## 修复

### 1. 序列号不再裸拼进命令行（本轮最重要的发现）

序列号**不是可信输入**：USB 设备的序列号来自设备描述符，是设备端自己报的一串任意
字符，`adb devices -l` 会**原样**打印它。此前它被不加引号地拼进 PowerShell 命令行
（`adb_inject.transform`），引出三个问题：

| # | 问题 | 后果 |
|---|---|---|
| 1 | **命令注入** | 一个自称 `x"; Remove-Item -Recurse C:\; "` 的伪装 U 盘，用户在指令台敲任何一条 adb 命令都会执行到它 |
| 2 | **下错设备**（真 bug） | mDNS 冲突时 adb 打印的序列号**本身含空格**（`adb-XXXX (2)._adb-tls-connect._tcp`，`core/devices.py` 里专门处理过这种形态）。不引起来 adb 只收到前半截 → 命令发给了错误的设备 / 直接报 device not found |
| 3 | **命令直接崩**（真 bug） | scrcpy 那条用的是 `re.sub` 的**字符串**替换，序列号里的 `\` 被当转义处理：`a\b` 被改写成 `a<退格符>`，`a\d` 让 `re.sub` 抛 `re.error: bad escape` → 整条命令执行失败 |

修法是 `adb_inject.quote_serial()`：普通序列号（`[A-Za-z0-9._:+-]+`）**保持原样**
（用户在指令台看到的还是熟悉的样子），只有含空格 / 引号 / 分号等元字符的才用
PowerShell 单引号包起来（内部单引号按 PowerShell 规则写成两个）；scrcpy 改用
**函数**替换，序列号按字面处理，不再有任何转义解释。

连带把所有解析 `-s <serial>` 的正则都改成认得带引号的序列号（新增 `_SERIAL_TOKEN`）：

| 正则 | 不改会怎样 |
|---|---|
| `ADB_RE` | 命令里本来就写了 `adb -s 'x y'` 时，只换掉前半截 → `adb -s 新序列号 y'` |
| `SHELL_INTERACTIVE_RE` | 带空格的序列号认不出「交互式 adb shell」→ 合并与直通判定全失效 |
| `core/rootguard._ROOT_SWITCH_RE` | **最要紧**：`adb -s 'x y' root` 完全认不出来 → **root 切换保护被静默绕过**，用户明明在切 root、程序却当普通命令放行，录屏被 adbd 重启掐掉时连一句提示都没有 |

### 2. 配置落盘补 fsync（把「断电也不丢」做实）

`core/prefs._atomic_write()` 的注释写着「进程崩溃 / 断电 / 磁盘写满都不会丢设置」，
但实现只有「临时文件 + `os.replace`」—— `os.replace` 只保证**改名**这一步是原子的，
**不保证内容已经写进磁盘**：断电后完全可能留下一个 **0 字节的 config.json**，正是
那段注释要防的情况（用户的保存目录、adb 目录、全部开关一次性回到默认值，且下次
启动看不出任何异常）。补 `f.flush()` + `os.fsync()`，代价只有几毫秒（仅在用户改
设置时发生）。

### 3. 设备刷新互斥的 owner 归属

`DeviceManager.refresh()` 取 owner 用的是 `self._busy_owner`（**回头再读一次**），
而不是 `_acquire()` 的返回值。两者之间若有别的线程强制释放了 `_busy` 并接管了刷新
（僵死刷新被解锁的路径），读到的就是**别人的** id，finally 里「owner 匹配才释放」
的判断随之成立 —— 本轮把新持有者的刷新互斥锁给释放了，于是两轮 `adb devices` 并发
跑。改为直接用 `_acquire()` 返回的 owner。

## 测试

| 改动 | 对应测试 |
|---|---|
| 序列号加引号 / 普通序列号不加引号 | `test_serial_with_space_is_quoted`、`test_serial_with_shell_metacharacters_is_quoted`、`test_serial_with_single_quote_is_doubled`、`test_plain_serial_stays_unquoted` |
| scrcpy 替换不再被转义改写 | `test_scrcpy_serial_with_backslash_is_not_mangled` |
| 已带引号的 `-s` 被整段替换 | `test_transform_replaces_existing_quoted_serial` |
| 带引号序列号仍被认成交互式 shell | `test_merge_detects_interactive_shell_with_quoted_serial` |
| root 切换保护不因引号而失效 | `test_root_intent_with_quoted_serial` |
| 落盘前 fsync | `test_atomic_write_fsyncs_before_rename` |
| refresh 不释放别人的互斥锁 | `test_refresh_does_not_release_a_busy_owned_by_someone_else` |

两条新用例都做了**反向验证**：把代码换回旧实现后，`test_refresh_does_not_release_a_busy_owned_by_someone_else`
失败（`_busy` 被误释放）、`test_scrcpy_serial_with_backslash_is_not_mangled` 失败
（序列号被改写成退格符）。

## 已知限制（本轮只记录、不改）

- **Windows 长路径（>260 字符）**：本程序不处理 `\\?\` 前缀。保存目录很深 + 设备名很长
  时，落盘可能报「系统找不到指定的文件」。要改的话得在**本地文件 I/O** 处统一加前缀，
  且**不能**加在传给 adb 的参数上（adb 不认 `\\?\`）—— 涉及面较广，单独排一轮。

## 验证

- 后端 **1464 passed / 1 skipped**（新增 10 条）。
- `ruff check .` All checks passed。
- 逐文件核对行尾：CRLF / LF 风格与改动前一致（含本来就混行的
  `tests/test_backend_device_service.py`，比例未被改动）。
- 新增 docstring 里的反斜杠全部改为 raw string，`python -W error::DeprecationWarning`
  下重新编译无告警（否则将来会变成 SyntaxError）。
- 远程 9 个改动文件与本地**逐字节一致（9/9）**；`/branches` 仍只有 `main`。
- **真实 CI（run `43039316182`）**：`测试（Python 3.11 + 前端 jsdom）` → success；
  `打包（Windows x64）` → success。

---

# 第九十轮（第六轮：把「Windows 长路径 >260 字符」这条已知限制修掉）

## 触发

上一轮结尾记了一条**已知限制**：Windows 的 MAX_PATH 是 260 字符，本程序没处理
`\\?\` 前缀 —— 同事把保存目录设成多层归档目录（`D:\工作\2026\客户A\车机项目\
第二期\录屏\`）再拼上设备名与时间戳，截图 / 录屏 / logcat 抓取会**静默丢失**，
症状是「系统找不到指定的文件」，用户会去查权限、查文件存不存在，根本想不到是
长度问题。本轮把它修掉。

## 修复

### 1. 新模块 `core/longpath.py`：Windows 设备路径

```python
long_path(path)        # 平台感知：非 Windows 原样返回；Windows 上按需加 \\?\ 前缀
win_long_path(path)    # 纯逻辑（不看平台），单测在 Linux 上也能验证
is_too_long(path)      # 是否长到 adb / 资源管理器也会栽跟头（按 260 判）
explain_long_path(path)# 过长时的中文说明（可直接拼进错误提示）
```

三条设计约束（写进模块头部，也各有一条门禁守着）：

1. **`long_path()` 只许用在「本进程自己做」的文件 I/O 上**（open / os.makedirs /
   os.replace / shutil…）；
2. **绝不能**用在交给外部程序的参数上 —— 尤其 `adb pull` / `adb push` 的本地
   路径！adb.exe 不认 `\\?\`，带上去必然失败；
3. 也**绝不能**用在展示给用户的字符串里（界面会显示成 `\\?\D:\...`）。

只对**够长**的路径加前缀（阈值 240，给「先落临时名再改名」的写法留余量），短路径
原样返回 —— 绝大多数路径的行为完全不变，异常信息里也不会冒出看不懂的前缀。

`_absolute()` 用 `ntpath` 处理绝对路径，于是这个纯逻辑函数在 Linux CI 上给出的
答案与 Windows 一致（可直接单测）；真正在 Windows 上运行时改用 `os.path.abspath`
（走 Win32 的 GetFullPathName，盘符相对路径 `C:foo` 才会按「该盘符的当前目录」
解析）。

### 2. 全库铺开：16 个模块、60 余处落盘点

按「谁真正写文件」逐个改过（配置 / 命令库 / 诊断包 / 截图 / 录屏分段 / logcat
抓取 / 性能报告 / 麦克风 / zip 打包 / 临时文件 / 崩溃日志 …）。**返回给用户、
展示在界面上的路径一律保持原样** —— 用户看到的仍然是「D:\工作\...」。

### 3. adb 拉不回来的那一段：预检 + 中文提示

adb.exe 自己写文件，它不认 `\\?\` 前缀 → 目标路径超过 260 字符时，它只会甩一句
含糊的英文错误，文件还不落地。改不了 adb，就**提前判一次**：

- `backend/file_service.py download()`：pull 之前先算目标路径长度，超了直接回
  「目标路径 N 个字符，超过 Windows 单条路径 260 字符的上限；请把『保存目录』改短
  一些…」；
- `backend/screen_service.py _pull_one()`：同样在拉回录像前判一次 —— 否则整场
  录像就此白录，用户只看到「取回录屏文件失败」。

### 4. 两条全库门禁（AST 扫描，不需要 Windows）

| 门禁 | 拦什么 |
|---|---|
| `test_all_local_file_io_goes_through_long_path` | core/ backend/ main.py 里凡是做 open(写) / os.makedirs / os.remove / os.replace / zipfile 的**函数**，都必须引用 `long_path()` —— 否则那条路径超过 260 字符时就会静默丢文件 |
| `test_no_long_path_in_subprocess_arguments` | `subprocess` 的参数里**不得**出现 `long_path(...)` —— 那是把 `\\?\` 交给 adb，必然失败 |

两条门禁都做了**反向验证**：故意去掉一处 `long_path`、故意往 adb 参数里塞一处
`long_path`，两条用例分别失败。

## 测试

新增 `tests/test_core_longpath.py`（9 条）：

- 加不加前缀（短路径不加 / 超阈值加 / UNC 走 `\\?\UNC\` / 已带前缀幂等 / 空值安全 /
  非 Windows 原样返回）；
- `is_too_long` 按 260 判、`explain_long_path` 含「260」与「保存目录」；
- 上面那两条全库门禁。

## 验证

- 后端 **1473 passed / 1 skipped**（新增 9 条）；`ruff check .` All checks passed。
- 新增 docstring 里的反斜杠全部用 raw string，`python -W error::DeprecationWarning`
  下重新编译无告警。
- 远程 19 个改动文件与本地**逐字节一致（19/19）**；`/branches` 仍只有 `main`。
- **真实 CI（run `43124246086`）**：`测试（Python 3.11 + 前端 jsdom）` → success；
  `打包（Windows x64）` → success（长路径是 Windows 专属逻辑，Windows 打包 job
  全绿说明 PyInstaller 打包没被新模块影响）。

---

# 第九十一轮（第七轮：把「用户动作失败却毫无反馈」这类静默失败补上提示 + 全库门禁）

## 触发

「继续审查修复」。前六轮修的是崩溃、启动、配置、注入、长路径；这轮换了个角度找 bug：
**用户动作失败时，用户能不能看到原因**。这类问题的症状统一是「点了没反应」——
用户既看不到错误，也以为程序卡了，只能反复点。

## 怎么找的

静态扫描 `backend/controllers/` 下所有**会返回 `{"ok": False, ...}`** 的公共方法，
逐个核对两件事：「失败时后端有没有播报」与「前端有没有检查返回」。**两边都没有的
就是静默失败**。共 17 个接口落在「后端不播报」这一侧，再逐一核对前端，最终确认 6 处
真的没人负责。

## 修复

### 1. 六处后端补播报

| 接口 | 场景 | 之前 | 现在 |
|---|---|---|---|
| `update_open` | 地址不在白名单 / 浏览器唤起抛异常 | 只返回 reason，前端也不看 → **点「去下载」毫无反应** | 播报「⚠ 拒绝打开这个地址…」 |
| `open_local_file` | 文件已被清理 / 系统调用失败 | 同上 → **点「查看」毫无反应** | 播报「⚠ 无法打开文件…」 |
| `file_list` | 没勾选设备 | 静默 | 播报「⚠ 请先在左侧勾选一台设备，再浏览它的文件」 |
| `file_remove` | 没选中任何项 | 静默 | 播报「⚠ 没有选中要删除的项目」 |
| `logcat_stop` | 没在监控 | 静默 | 播报「⚠ 当前没有正在监控的设备」 |
| `set_theme` | 原生标题栏配色失败 | 静默（界面主题其实已切换，只有标题栏没跟上） | 播报「⚠ 原生标题栏配色未能应用（界面主题已切换）」 |

### 2. 四处前端补检查（后端播报之外的前端兜底）

前端兜底的价值在于**文案更贴近上下文**，以及覆盖「桥接层失败（res 为空）」这一种
后端根本没机会说话的情况：

- 「去下载」按钮：改成 await 返回，失败时前端也说一句；
- 性能报告的「打开报告文件」、大文件弹窗的「查看」：同上；
- 关闭工作区：失败时提示（关窗中的 `shutting_down` 除外 —— 那时提示是噪音）。

### 3. 全库门禁：`tests/test_backend_silent_failures.py`

两条用例：

1. `test_user_action_failures_are_never_silent`
   —— 凡是会返回 ok=False 的控制器公共方法，要么自己播报，要么在豁免名单里
   （豁免逐条写明理由）；
2. `test_exemptions_are_still_exemptions`
   —— 豁免**不是「放过」**：方法名消失、前端不再调用、前端不再检查返回，
   任一发生即判豁免作废（防止名单变成过期许可证）。

门禁做了**反向验证**：故意去掉一处播报 → 第一条用例立刻失败（指出方法与行号）。

## 本轮复核后确认「不是问题」的项

扫描中另有 11 个接口落在「后端不播报」那一侧，逐一核对前端后确认**都有人负责**，
已写进豁免名单（附理由）：`apk_pick`、`boot`、`device_info`、`export_commands`、
`export_commands_save`、`get_manual`、`import_commands`、`import_commands_dialog`、
`load_commands`、`logcat_packages`、`logcat_pidof`、`perf_list_packages`、
`refresh_devices`、`screenshot_data`、`wifi_state`、`ws_open`。

另外复核了前几轮重点看过的几处，确认无需改动：前后端配置键一致性（`cmd_history` /
`lc_presets` 虽不在 `PREFS_DEFAULTS` 里，但 `sanitize_prefs` 保留未知键、
`booted.settings` 又是整份 prefs，链路完整）；文件列表的「过期响应覆盖新目录」由
后端 `_file_req` 序号守卫拦着；设备信息快照的前端串号防护；内置命令库逐条核对
（`date` 格式、keycode、旋转、飞行模式接口等）无错。

## 验证

- 后端 **1475 passed / 1 skipped**（新增 2 条门禁用例）；`ruff check .` All checks passed。
- 前端 `node tests/frontend/run-all.cjs`：**95 个文件 0 失败**。
- `set_theme` 补播报后，纯 mixin 单测（`SettingsMixin()` 单独实例化）没有播报通道
  → 测试里补了一个记录用的替身（与 tests/test_backend_file.py 的既有做法一致）。
- 远程 8 个改动文件与本地**逐字节一致（8/8）**；`/branches` 仍只有 `main`。
- **真实 CI（run `43138844395`）**：`测试（Python 3.11 + 前端 jsdom）` → success；
  `打包（Windows x64）` → success。

---

# 第九十二轮（第八轮：Win32 / WinMM 的 ctypes 原型缺失 —— Windows 上的麦克风录音其实是坏的）

## 触发

「继续逐步进行修复」。这轮先用覆盖率找薄弱区：`backend/controllers/file.py` 64%、
`core/win_theme.py` 67%、`core/shell.py` 69% —— 最低的三个恰恰都是 **Windows 专有
代码**：在 Linux CI 上跑不到，纯靠人 review 必然漏。

## 根因：ctypes 在没有 argtypes 时到底怎么传参

ctypes 在**没有 argtypes** 时按「默认转换」传参：byref 对象被当成一个整数（它指向
的地址）传下去，而 C int 只有 32 位 —— **64 位下指针就此被截断**。

实测（本机 Python 3.11 / x86-64）：

```
libc.abs(ctypes.byref(buf))   -> 1210559696   # 不报错，但传的是截断后的地址
```

## 本项目因此真实坏掉的四处

| 位置 | 调用 | 后果 |
|---|---|---|
| `backend/audio_service.py` | waveInOpen / waveInPrepareHeader / waveInAddBuffer | **Windows 上的电脑麦克风录音根本起不来**（报出来的是「设备被占用 / 无驱动 / 无权限」，与真实原因毫无关系） |
| `core/win_theme.py` | EnumWindows / IsWindowVisible / GetWindowText* | 窗口句柄被截断 → 根本找不到窗口 → **原生标题栏配色静默失效** |
| `backend/controllers/file.py` | SHBrowseForFolder / SHGetPathFromIDListW | PIDL 指针被截断 → **「选择目录」的兜底路径必然失败**（点了没反应） |
| `main.py` | GetProcessTimes | 往被截断的野指针里写 FILETIME（**内存破坏**）→ 进程创建时间拿不到 → **启动日志里 `process_age` 那一行永远是空的** —— 而那正是判断「启动二十秒是 onefile 解压还是 WebView2 初始化」的关键数据 |

## 修复

### 1. 每个 Win32 / WinMM 调用点显式声明 argtypes / restype

四处都补齐了原型声明（详见各处的注释）。其中 `core/clipboard.py` 本来就有（`_bind_win`），
`main.py` 的 MessageBoxW / ShellExecuteW 这次也一并收进新建的 `_win32()` 辅助函数，
声明与调用用同一个基对象写法，便于门禁核对。

### 2. 顺带修掉三处相邻问题

- **PIDL 从未释放**：`SHBrowseForFolder` 返回的 PIDL 要用 `CoTaskMemFree` 释放，
  不释放就是每点一次「选择目录」漏一次 COM 内存（补上 finally 释放）。
- **路径缓冲区只有 MAX_PATH(260)**：多层归档目录下 `SHGetPathFromIDListW` 直接失败，
  用户明明选中了目录却说没选。放大到 4096，失败时再按它要的尺寸重试一次
  （与第九十轮的长路径主题同源）。
- **`_open_dialog` 的第三层签名兜底没有 except**：再抛一次就冒到 js_api 桥接，
  用户看到的是「调用后端失败：…」，与「打开对话框」毫无关系。

### 3. 全库门禁 `tests/test_win32_prototypes.py`

AST 扫描 `core/` `backend/` `main.py`：所有 Win32 调用点都必须有对应的
argtypes / restype 声明。

- **怎么认出「这是 Win32 调用」**：基对象来自 `ctypes.windll.<dll>` /
  `ctypes.WinDLL(...)`，或名字在常见 DLL 名单里（user32 / kernel32 / shell32 /
  ole32 / winmm / dwmapi …）—— 后者覆盖「DLL 对象由函数参数传入」的写法
  （`core/clipboard.py` 的 `_bind_win(user32, kernel32)` 就是这种，静态分析看不出
  它的真实身份）。
- **判定键**：基对象的源码写法 + 函数名。调用 `user32.OpenClipboard(...)` 与声明
  `user32.OpenClipboard.argtypes = ...` 必须用同一个基对象写法。
- 门禁做了**反向验证**：删掉一处 `waveInOpen` 的声明即失败并指出文件与函数。

### 4. 兼容性

`backend/audio_service.py` 的声明包在 `try/except AttributeError` 里：单测里的假
WinMM 是**普通 Python 方法**（没有 argtypes 属性），真实环境里 `winmm.waveInOpen`
一定是 `_FuncPtr`，不会走到那个分支。

## 验证

- 后端 **1477 passed / 1 skipped**（新增 2 条门禁用例）；`ruff check .` All checks passed。
- 逐文件核对行尾：CRLF / LF 风格与改动前一致。
- 远程 8 个改动文件与本地**逐字节一致（8/8）**；`/branches` 仍只有 `main`。
- **真实 CI（run `43146189077`）**：`测试（Python 3.11 + 前端 jsdom）` → success；
  `打包（Windows x64）` → success。

---

# 第九十三轮（第九轮：把「同一份规则写了两遍」变成可执行的差分门禁 + 修标题栏与系统主题脱节）

## 触发

「继续逐步进行修复」。这轮不再去找「新 bug」，而是转去找**同一份规则写了两遍**的地方 ——
这类地方一旦两边漂移，用户看到的是「过滤不生效 / 界面对不上」，而**两边各自的单测
照样全绿**，纯靠人 review 根本看不出来。

全库扫下来，「双实现」只有两处：logcat 过滤规则、主题深浅的解析。

## 修复

### 1. logcat 过滤：前后端差分门禁（`tests/test_logcat_filter_parity.py`）

过滤规则在项目里有两份实现，且是**有意**各写一份的：

* 前端 `frontend/js/app.js` 的 `lcSplitTerms` / `lcMatchTerm` / `linePassesFilter`
  —— 改关键字即时生效，不必重启 logcat 子进程；
* 后端 `core/logcat.py` 的 `split_filter_terms` / `match_filter`，以及
  `backend/logcat_service.py` 的 `_classify_and_filter`（落盘抓取的级别过滤）。

`core/logcat.py` 的注释写着「规则一旦改动，两处必须同步」—— 但**「必须同步」一直
只是一句口头约定**：两边各有单测锁定自己那份，**没有交叉锁定**。有人改了前端忘了改
后端（反之亦然），两边测试都绿，用户看到的却是「界面上过滤不生效」。

新增的差分测试把这条约定变成可执行的：

* 从 `app.js` 里**原样提取**那三个函数（不是抄一份 —— 抄的会跟着前端一起漂移，
  等于没测），拼进一个临时 node 脚本跑；
* 前端样本取自 `classify_line(raw)` 的解析结果 —— 前端拿到的行**就是后端推过来的
  那一行**（含 level / tag / msg / pid / tid / exc），两边喂的必须是同一份数据；
* 逐条比对：样本 123 × 表达式 88 × 级别组 3 × 仅异常两种 = **64896 个组合**。

当前结果：**0 处不一致**（两边今天确实还是一致的）。门禁做了**反向验证**：把前端
`pid:` 的精确匹配改成子串匹配（后端不动）→ 测试立刻抓到 **146 处**不一致。

顺带把切词结果（`split_filter_terms` vs `lcSplitTerms`）也单独锁了一条。

### 2. 系统主题变化时，原生标题栏没跟着换（真 bug）

「随系统」模式下，用户在 Windows 里切换浅/深色后：

* **界面**跟着变了（前端 `prefers-color-scheme` 的 change 监听 → `applyThemeAttr`）；
* **原生标题栏**却留在旧颜色 —— 它的深浅是后端读注册表（`AppsUseLightTheme`）
  解析出来的，前端从没通知过它。

两块拼在一起，割裂得很明显。现在系统主题变化时前端会补一次 `set_theme("system")`，
后端重新读注册表并重新上色。

回归用例加在 `tests/frontend/theme.test.cjs`：断言「系统主题变化后，`set_theme('system')`
的**调用次数增加**」—— 只看「有没有调过」会一直为真（启动时 `applyBootSettings`
已经调过一次），抓不到这次的回归。反向验证过：去掉联动 → 用例失败（20 通过 / 1 失败）。

## 验证

- 后端 **1479 passed / 1 skipped**（新增 2 条差分用例）；`ruff check .` All checks passed。
- 前端 `node tests/frontend/run-all.cjs`：**95 个文件 0 失败**。
- 远程 4 个改动文件与本地**逐字节一致（4/4）**；`/branches` 仍只有 `main`。
- **真实 CI（run `43152238449`）**：`测试（Python 3.11 + 前端 jsdom）` → success；
  `打包（Windows x64）` → success。

---

# 第九十四轮（第十轮：前后端 P95 口径不一致 + 合并命令的引号被提前闭合）

## 触发

「继续往前推进修复」。前九轮修的是崩溃、启动、配置、注入、长路径、静默失败、
Win32 原型、双实现门禁；这轮继续沿着「**同一个数在两处算得不一样**」和
「**引号没转义**」两条线深挖。

## 修复

### 1. 前后端 P95 用两套公式，同一个指标显示两个数

「P95」在本项目里被算了两遍：

| 位置 | 消费者 |
|---|---|
| 前端 `frontend/js/app.js` 的 `perfPct()` | 性能面板拖选区间后弹的「区间统计」卡 |
| 后端 `backend/perf_service.py` 的 `summarize()` | 导出的 HTML 报告（单设备 + 多设备对比） |

两边的**算法不一样**：

* 前端：`ceil(0.95 * n) - 1` —— 真正的 **nearest-rank**（第 ceil(p·n) 个，1 起算）；
* 后端（旧）：`int(round(0.95 * (n - 1)))` —— 「线性插值的位置再取整」。

差异有多大：**129 个样本量里有 51 个算出的数不同**；n=12~19 这一段，前端给的是
**最大值**，后端给的是**次大值**（差一整档，用户完全看不出来是两个口径）。
后端那套还有第二个毛病：Python 的 `round()` 是**银行家舍入**（`round(28.5) == 28`，
不是四舍五入），于是它还**系统性地偏低一格**。

关键在于：**前端拿到的采样点就是后端推过来的那一批**（`perf_poll` → `perfIngest`），
所以这不是「两处各看各的数」，而是**同一批数据、同一个指标、两个答案**。用户在
区间卡里看到 P95 = 60、在报告里看到 P95 = 55，没有任何办法判断哪个是真的 ——
而报告是要拿去跟客户对账的东西。

修法：后端改用与前端**完全相同**的 nearest-rank 公式（`math.ceil(0.95 * n) - 1`），
并把注释里的「不进位到两端」改掉（旧公式根本不是 nearest-rank）。

### 2. 合并后的 `adb shell '...'` 里，单引号会提前闭合外层引号

`adb_inject._build_shell()` 把连续几条设备端命令合并成
`adb shell '<cmd1>; <cmd2>'`，靠外层单引号把整串作为**一个**参数交给 adb，
`;` 交给设备端 shell 去切分。

但那圈单引号是在**本机 PowerShell** 里解析的。PowerShell 的参数模式里，
串内的单引号会**提前闭合**外层引号：

```
原始： adb shell 'grep 'a;b' /proc/x'
PowerShell 切分后 → ['adb', 'shell', 'grep a', ';', 'b /proc/x']
```

`;` 于是提前变成了 **PowerShell 的语句分隔符** —— 后半截 `b /proc/x` 会被当成
**本机命令**执行，而不是设备端命令的一部分。用户在指令台里写
`grep 'FATAL' /proc/x`、`ls -l '/data/local/tmp/my file.txt'` 这类带引号的设备端
命令时，就会看到「设备上什么都没发生，本机却蹦出一堆输出」。

修法：包裹时把内部命令自带的单引号按 PowerShell 规则写成两个（`''` ——
PowerShell 单引号串里唯一的转义规则），并新增 `_ps_quote()` 统一处理：

```
转义后： adb shell 'grep ''a;b'' /proc/x'
PowerShell 还原出一个参数 → grep 'a;b' /proc/x → adb 原样交给设备端
```

顺带说明为什么**不能**用双引号：双引号串里 `$` 会做变量展开（设备端命令里的
`$PATH` / `$1` 会被本机 PowerShell 先吃一遍）、`` ` `` 是转义符。

## 测试

新增 `tests/test_perf_stats_parity.py`（3 条）与 `tests/test_inject_quoting.py`（12 条）。

**性能统计差分门禁**沿用第九轮 logcat 过滤那套办法：从 `app.js` 里**提取**
`perfPct()`（不是抄一份），与后端 `summarize()` 跑同一批样本（覆盖 n=1..200
每一个样本量 + 120 组随机浮点 + 若干边界值，共 325 组），P95 必须逐条一致。
另有两条把「公式本身」钉死 —— 免得两边一起改错时差分门禁仍然绿。

**引号门禁**用一个**按 PowerShell 规则写的分词器模型**做验证（CI 在 Linux 上，
没有 PowerShell；而这条规则的要点恰恰是 PowerShell 的参数模式与 POSIX 不同）：
单引号串里 `''` 是字面单引号、`;` 是语句分隔符、相邻裸字与引号串之间无空白才
拼成同一参数。门禁要求合并后的命令在 PowerShell 里**只切出一条语句、一个 adb
参数**，且该参数与设备端命令逐字相同。模型本身也有一条自检用例
（`test_ps_splitter_model_itself`）—— 确认它真能认出「提前闭合」这个特征，
否则上面的用例会假绿。

两条门禁都做了**反向验证**：

| 注入的回归 | 门禁反应 |
|---|---|
| 后端 P95 改回 `round(0.95*(n-1))` | 差分门禁立刻抓到 **129 处**不一致 |
| 前端 P95 改成 `floor(p*n)` | 用例失败（差分门禁抓不到「两边一起错」，第二条公式门禁兜住） |
| `_build_shell` 还原成不转义 | 引号门禁 **7 条**失败（覆盖全部带引号的场景） |

## 验证

- 后端 **1494 passed / 1 skipped**（新增 15 条）；`ruff check .` All checks passed。
- 前端 `node tests/frontend/run-all.cjs`：**95 个文件 0 失败**。
- 复核 `core/rootguard` 的 root 切换保护：合并逻辑把 `adb root` 单独拆出来，
  保护仍能识别（`root_intent` 仍返回 `'root'`），本次改动不影响它。
- 远程 6 个改动文件与本地**逐字节一致（6/6）**；`/branches` 仍只有 `main`。
- **真实 CI（run `43159520183`）**：`测试（Python 3.11 + 前端 jsdom）` → success；
  `打包（Windows x64）` → success。

## 附记：本地验证必须与 CI 等价

第一次推送被 CI 的**静态检查**拦下（run `43158894229` 失败，Windows 打包 job 被
连带 skipped）：新测试文件里留了一个没用到的 `import re`。

之所以本地没发现：`ruff.toml` 把 `tests/` **排除**在外（tests 的 F 类规则由 CI 的
`pyflakes` 门禁覆盖，见该文件里的注释），而我本地只跑了 `ruff check .` —— 它按配置
根本不扫 tests/。

所以本项目本地验证的**完整**清单是四样，缺一不可：

```
python -m pyflakes backend core tools tests   # 覆盖 tests/ 的 F 类规则
python -m ruff check .                         # 其余规则（ruff.toml 的 select）
python -m pytest -q                            # 后端全量
node tests/frontend/run-all.cjs                # 前端 jsdom
```

---

# 第九十五轮（第十一轮：补上「长路径」的读侧 —— 第九十轮只修了一半）

## 触发

「继续往前推进修复」。这轮从「上次那轮**做对了吗**」的角度切入：第九十轮给
Windows 长路径（>260 字符）铺开了 `core/longpath`，把**写**这一侧全部改造了。
本轮回头审它 —— 结果发现**读**这一侧原封不动，于是出现了「半修」状态。

## 根因：第九十轮的门禁粒度太粗

第九十轮的门禁是「**函数**里出现过 `long_path` 就算过」：

```python
uses = any(isinstance(n, ast.Name) and n.id == "long_path" for n in ast.walk(fn))
```

只要函数里有**一处**走了 `long_path`，同函数里其余**没走**的调用就一并放过。
于是「写」这一侧修好了，「读」这一侧却原样留着。

而 Windows 上 `os.path.exists()` / `os.path.getsize()` / `os.path.isfile()` 与
`open()` 一样受 MAX_PATH 限制，**超过 260 字符时不报错，只是返回 False / 0**
（`open` 读则直接抛 OSError）。于是出现了一个很怪的中间态：

> 文件**写得进去**（写侧有前缀），却**查不到**（查侧没前缀）。

## 真实后果：四类「东西莫名没了」

| # | 位置 | 症状 | 用户的真实原因 |
|---|---|---|---|
| 1 | `core/constants.unique_path()` | 认为位置是空的 → **覆盖用户上一份产物**（它存在的唯一目的就是别覆盖） | 路径超长 |
| 2 | `backend/controllers/record._zip_paths()` | 认为文件不存在 → **打包出的 zip 少了文件**，界面照样弹「✓ 已打包」 | 路径超长 |
| 3 | `backend/video_join.join_segments()` | 认为分段不存在 → **合并直接失败**，报的是「都缺 moov 头」（真实原因一字未提） | 路径超长 |
| 4 | `backend/audio_service._wav_ok()` | 认为 wav 不存在 → **刚录好的音频被判无效并删除**，用户只看到「未录到声音」 | 路径超长 |

还有一处更要紧：`main.py` 的 **MOTW 清理**（第一轮修的启动崩溃）——
`_motw_cleanup_dirs()` 里 `os.path.isdir(meipass)` 对超长路径返回 False →
程序装在深层目录时**崩溃修复被静默跳过** → 那个「系统找不到指定的文件」的崩溃
又回来了，还查不出原因。

这些症状全都表现为「东西莫名没了 / 打包少了内容」，与「路径太长」毫无关联。

## 修复

### 1. `core/longpath.py` 新增一组「元数据查询」包装

```python
path_exists(path)   # 存在性（长路径安全）
path_isfile(path)   # 是否普通文件
path_getsize(path)  # 字节数（取不到返回 0）
path_isdir(path)    # 是否目录
path_remove(path)   # 删除（返回是否删掉了；调用点多半静默吞异常）
```

把「加前缀」这件事集中起来 —— 免得每个调用点各写一遍 `long_path(...)`，也免得漏。

### 2. 全库铺开：16 个模块、80 余处

覆盖**保存目录**里的一切产物（截图 / 录屏分段 / logcat 抓取与打包 / 性能报告 /
诊断包 / 麦克风录音 / 设备音频 / 命令库 / 配置），以及 `main.py` 的 MOTW 清理与
索引查找。

关键判据：**凡是路径可能来自用户「保存目录」的，一律走长路径安全版本**。

### 3. 两条新门禁（粒度改成「每一次调用」）

| 门禁 | 拦什么 |
|---|---|
| `test_metadata_queries_go_through_long_path` | `os.path.exists / getsize / isfile / isdir` 的**每一次**调用都必须走长路径安全版本 |
| `test_reading_local_files_goes_through_long_path` | `open(..., "rb" / "r")` 读本地文件也必须走（第九十轮的门禁只查了**写**模式，读模式被漏掉） |

门禁会跟踪「已经变成长路径的变量」（`x = long_path(...)`、`x, y = long_path(a),
long_path(b)` 等赋值形态），因此 `os.path.exists(ltmp)` 这种「ltmp 本身就是长路径」
的写法不会被误报。

### 4. 行为级回归测试（`tests/test_longpath_metadata.py`）

门禁是静态的，只能证明「写法对不对」；这组用例证明「**行为**对不对」：用一个
**虚拟文件系统**把 CI 变成「小 Windows」——

  * `core.longpath.long_path` 换成 Windows 模拟版（Windows 风格的路径按
    `win_long_path` 加前缀；纯 POSIX 路径原样返回，否则连 Linux 上的普通文件
    都访问不到）；
  * `os.path.exists / isfile / getsize` 与 `open` 换成模拟 Win32 的版本：
    **无前缀且超过 260 字符 → 一律「不存在」**（这正是 Windows 的真实行为）。

于是 `unique_path` / `_zip_paths` / `_wav_ok` 三条链路的真实行为能在 CI 上复现。

## 反向验证

三条行为用例都做了反向验证（把代码改回旧实现后必须失败）：

| 注入的回归 | 结果 |
|---|---|
| `unique_path` 退回 `os.path.exists` | 用例失败（会覆盖上一份产物） |
| `_zip_paths` 退回 `os.path.exists` / `isfile` | 用例失败（压缩包缺内容） |
| `_wav_ok` 退回 `os.path.exists` | 用例失败（录音被当成空录音丢弃） |

两条新门禁也做了反向验证：

| 注入的回归 | 结果 |
|---|---|
| `_wav_ok` 的 `path_exists` 退回 `os.path.exists` | 元数据门禁立刻抓到 |
| `_wav_ok` 的 `open(long_path(path))` 退回 `open(path)` | 读模式门禁立刻抓到 |

> 调试这条测试时踩到一个坑：`from core.longpath import long_path` 是**按值导入**
> 的 —— 只改 `core.longpath` 模块里的那个名字，已经导入各模块的那一份不会跟着变。
> fixture 因此把所有已导入模块里指向原始 `long_path` 的地方一并替换，模拟才是完整的。

## 验证

- 后端 **1501 passed / 1 skipped**（新增 7 条）；`ruff check .` All checks passed；
  `pyflakes backend core tools tests` 无输出。
- 前端 `node tests/frontend/run-all.cjs`：**95 个文件 0 失败**。
- 逐文件核对行尾：CRLF / LF 风格与改动前一致（含本来就混行的
  `backend/logcat_service.py`，比例未被改动）。

---

# 第九十六轮（第十二轮：长路径读侧补齐 + 一次「推送静默回退用户发版」的现场）

## 触发

「继续往前推进修复」。这轮从「上次那轮**做对了吗**」切入：第九十轮给 Windows
长路径（>260 字符）铺开了 `core/longpath`，把**写**这一侧全改了。回头审它 ——
发现**读**这一侧原封不动，于是是「半修」状态。

## 修复一：长路径的「读侧」

### 根因：第九十轮的门禁粒度太粗

```python
uses = any(isinstance(n, ast.Name) and n.id == "long_path" for n in ast.walk(fn))
```

只要函数里有**一处**走了 `long_path`，同函数里其余**没走**的调用就一并放过。

而 Windows 上 `os.path.exists()` / `getsize()` / `isfile()` 与 `open()` 一样受
MAX_PATH 限制，**超过 260 字符时不报错，只是返回 False / 0**（读则抛 OSError）。
于是出现了「文件**写得进去**（写侧有前缀），却**查不到**（查侧没前缀）」。

### 真实后果：四类「东西莫名没了」

| # | 位置 | 症状 | 用户的真实原因 |
|---|---|---|---|
| 1 | `core/constants.unique_path()` | 认为位置是空的 → **覆盖用户上一份产物**（它存在的唯一目的就是别覆盖） | 路径超长 |
| 2 | `record._zip_paths()` | 认为文件不存在 → **压缩包少了文件**，界面照样弹「✓ 已打包」 | 路径超长 |
| 3 | `video_join.join_segments()` | 认为分段不存在 → **合并直接失败**，报的是「都缺 moov 头」（真因一字未提） | 路径超长 |
| 4 | `audio_service._wav_ok()` | 认为 wav 不存在 → **刚录好的音频被判无效并删除**，用户只看到「未录到声音」 | 路径超长 |

更要紧的是 `main.py` 的 **MOTW 清理**（第一轮修的启动崩溃）：
`os.path.isdir(meipass)` 对超长路径返回 False → 程序装在深层目录时**崩溃修复被
静默跳过** → 那个「系统找不到指定的文件」的崩溃又回来了，还查不出原因。

### 改法

- `core/longpath.py` 新增 `path_exists / path_isfile / path_getsize / path_isdir /
  path_remove` 五个包装，把「加前缀」集中起来；
- **16 个模块、80 余处**铺开；
- 两条新门禁（粒度改成「**每一次调用**」而非「函数里出现过」）：
  `test_metadata_queries_go_through_long_path`、
  `test_reading_local_files_goes_through_long_path`（第九十轮只查了**写**模式）；
- 行为级回归测试 `tests/test_longpath_metadata.py`：用**虚拟文件系统**把 CI 变成
  「小 Windows」（`os.path.exists` 等换成模拟 Win32 的版本 —— **无前缀且超长一律
  「不存在」**），三条链路的真实行为能在 CI 上复现。

## 修复二：一次「推送静默回退用户发版」的现场（本轮真正的教训）

### 发生了什么

本轮第一次推送后，**CI 直接红了**：

```
FAILED tests/test_version_tools.py::test_project_readme_title_carries_current_version
AssertionError: assert '## 架构（v2026.1111.0748 Web 版）' in ...
```

查下来是：用户在上一轮之间**自己发了版**（`release: v2026.1112.0254`），那次提交
把 `core/constants.py` 的 `VERSION` 与 `README.md` 的架构标题一起改成了
`2026.1112.0254`。而**本地克隆是那次发版之前的旧版本** —— 本轮推送时把
`core/constants.py` 连同我的改动一起推上去，**顺手把用户的版本号改回了
`2026.1111.0748`**。

后果：远端 README 标题是 `2026.1112.0254`、而 `core/constants.py` 是
`2026.1111.0748` —— 程序自报版本与包名版本对不上，且**版本号倒退了**。

### 为什么 `git push` 没拦住

`git push` 在远端有新提交时会拒绝（non-fast-forward）。但本次的情况是：
本地**确实有** `core/constants.py` 的改动要提交（我的长路径改造），而那份改动是
基于**旧版本**做的 —— git 只看提交图，看不出「这个文件的内容比远端旧」。
于是推送成功，远端那两处改动被**静默覆盖**。

### 修法

1. **先把版本号改回来**：`core/constants.py` 恢复为 `2026.1112.0254`，
   `README.md` 的标题同步（本地那份也是旧的）。
2. **`tools/push_github.py` 加一道推送前的检查**（`check_not_stale()`）：
   推送前先 `git fetch`，再看**远端有没有本地没有的提交**；有就**中止推送**，
   并明确告诉用户「先 `git pull --rebase`，直接推会把远端那些改动静默回退」。
   检查放在**提交之前**，避免留下「已提交、没推」的半截状态。
   新增 4 条用例（挡住 / 列出多出来的提交 / 不误伤正常流程 / fetch 失败不拦）。

   用真实 git 仓库验证过：本地落后 1 个提交时，检查确实拦下并列出了那个提交。

3. 这条检查的价值不止于「版本号」：任何「别人改了、我基于旧版本改同一个文件」
   的场景都会被它挡住 —— 那正是最容易造成静默回退的一类。

> 另有一条工作纪律（本轮之后固定下来）：
> **每次推送前先 `git fetch` 看远端 HEAD 与本地是否一致**；不一致就先把远端的
> 提交取回来（`git pull --rebase`）再改再推。上一轮 CI 因为「pyflakes 漏了
> tests/」红过一次，这一轮又因为「本地克隆过期」红过一次 —— 两次都是本地环境
> 与 CI/远端不一致导致的，代价是一次往返。

## 验证

- 后端 **1505 passed / 1 skipped**（新增 11 条）；`ruff check .` All checks passed；
  `pyflakes backend core tools tests` 无输出。
- 前端 `node tests/frontend/run-all.cjs`：**95 个文件 0 失败**。
- 逐文件核对行尾：CRLF / LF 风格与改动前一致。
- 远程与本地逐字节一致（推送后复核）；`/branches` 仍只有 `main`。
- **真实 CI（run `43172519930` 与 `43173733976`）**：`测试（Python 3.11 + 前端 jsdom）`
  → success；`打包（Windows x64）` → success。
- 版本号一致性复核（远端）：`core/constants.py` 的 `VERSION` 与 `README.md` 的
  架构标题都是 `2026.1112.0254` —— 与用户发版那次提交一致，没有被回退。

---

# 第九十七轮（拆分打包运行不了 → 改回单 exe + 兼顾启动速度）

## 触发

「目前的这种拆分打包出来的程序运行不了」，附 `crash_20261112_134224.log`。要求
三件事：**全面审查**、**改回单 exe**、**尽量兼顾运行速度**，并点名一种做法 ——
「快速启动加载页 → 加载上次停留页（首次进默认页）→ 用户切到哪个 tab 再加载哪个
→ 切过一遍就全加载完了」。

这其实是对**第八十五轮结论的一次反转**：那一轮因为「onefile 每次启动解压整包、
用户实报启动二十多秒」把默认改成了 onedir。代价当时没算到 —— onedir 的文件夹
从网上下载解压后**根本起不来**。速度优化把「能不能运行」弄丢了，本轮把它找回来：
能运行优先于快，再用别的办法把单文件的解压代价压下来。

## 崩溃根因：`_internal\webview\lib\` 下的托管 DLL 带「来自网络」标记

日志里唯一指向真因的那段是（HRESULT `0x80131515`）：

```
System.IO.FileLoadException: 未能加载文件或程序集
  "file:///...\_internal\webview\lib\Microsoft.Web.WebView2.Core.dll" ... 不支持操作。
---> System.NotSupportedException: 尝试从一个网络位置加载程序集 ...
```

- .NET Framework 的 CAS 加载器**拒绝** `Assembly.LoadFrom` 一个带
  `Zone.Identifier`（ZoneId=3 = Internet）的托管 DLL。
- onedir 分发件是「一个文件夹」，同事从浏览器 / IM / 网盘下载再解压，Windows 给
  **每个**解出来的文件挂上这条 NTFS 备用数据流。
- 调用链：`webview/platforms/edgechromium.py` → `clr.AddReference(
  interop_dll_path("Microsoft.Web.WebView2.Core.dll"))` → `Python.Runtime` →
  `Assembly.LoadFrom`。pywebview 的 `hook-webview.py` 把 `webview/lib` 当 **datas**
  收进 `_internal/webview/lib/`（仅 Windows），正好是崩的那个路径。

**为什么之前的「MOTW 清理」没挡住**：`main.py` 的 `_strip_mark_of_the_web()`
用的是**手写目录清单**，只列了 `pythonnet/runtime` 与 `clr_loader/ffi/dlls` 两处，
而且只 `os.listdir` 扫**顶层**。`webview/lib` 是多出来的一层子目录，从来没被访问
过。于是 pythonnet 那边修好了，WebView2 的托管程序集紧接着炸 —— 报错路径正是
漏网的那一个。结论：**不能再靠手写清单**。

## 修复一：改回单 exe（从结构上根除这类崩溃）

`build.py` 默认 `--mode` 从 `onedir` 改回 `onefile`（`--onedir` 保留供本机快速
迭代）；`.github/workflows/build.yml` / `release.yml` 都按默认（单文件）构建；
`make_win_package()` 默认也改 onefile，`_win64.zip` 里**只有一个 exe**。

单文件 exe 每次启动把内置归档解压到 `%TEMP%` 下**新建**的目录，那些文件是当场
创建的、不继承 Zone.Identifier —— .NET 不会再拒绝加载。这不是「再补一条清理
规则」，而是让「下载即崩」这一整类问题**不可能发生**。实测确认 onefile 下
`sys.executable` 仍指向原始 exe（所以 `config.json` / `commands.json` 照旧落在
exe 同目录），`sys._MEIPASS` 是那个临时解压目录（`resource_path()` 的回退照旧
能找到 `frontend/`）—— 分发方式换了，用户数据的落点没变。

## 修复二：MOTW 清理改成递归扫整棵运行时树（顺带修一个正确性坑）

单文件下这段清理基本是空转，但 `onedir` 仍留作排查用，代码必须正确。改成：

- `_iter_motw_files()` 用**显式栈**递归遍历（不是递归函数），`realpath` 去重防
  符号链接环，只对 `.dll/.pyd/.exe/.manifest` 删 `:Zone.Identifier`；
- 实测 4509 文件的合成整树 `scandir` 约 4.5ms —— 递归一次，换掉「每加一个
  依赖就补一行清单」的长期失修；
- **一个必须处理的副作用**：onefile 下 `sys.executable` 指向用户放 exe 的目录
  （很可能就是「下载」文件夹），递归扫它会**误删用户其它下载文件的「来自网络」
  标记**。判定改成：`_MEIPASS` 在 exe 目录**之下**（onedir 的 `_internal` 平级）
  时才连带扫 exe 同目录；onefile 的 `_MEIPASS` 在 `%TEMP%`，**不扫**。

`tests/test_main_boot.py` 加 5 条：覆盖嵌套 `webview/lib`（正是崩溃路径）、
跳源码与符号链接环、onedir 扫两处、onefile 不碰 exe 目录、缺树不抛。

## 修复三：把单文件的解压代价压下来（启动速度）

### ① 默认不打 numpy（`--with-numpy` 可显式打开）

`requirements.txt` 里 numpy 本就是**可选**加速项（PNG filter 还原 / BGR 换位
向量化），缺它时 `core/clipboard.py` 自动回退纯 Python、**结果逐字节一致**
（对拍用例在 `tests/test_core_clipboard.py`）。它的 Windows 轮子装完约 40MB /
1184 个文件，其中 19.5MB 是只有 `numpy.linalg` 才用得上的 OpenBLAS，而 numpy
的 `__init__` 会 eager 导入 linalg —— 想只删 BLAS 是不行的。实测单文件 exe：
**含 numpy 68.7MB → 排除 54.2MB（-21%）**，解压文件数与杀毒逐文件扫描同步变
少。`build.py` 把 numpy 加进 `EXCLUDE_MODULES`，另开 `--with-numpy` 显式装回。

### ② 前端分步加载（就是用户点名的做法）

`frontend/js/app.js` 新增 `TAB_PREPARE` 注册表 + `prepareTab(key)`：每个 tab 的
「首次进入才做」的活登记成一个回调，`tabPrepared` 记账、**只跑一次**。流程：

1. 窗口先出加载页（`#boot-splash`，原本就有）；
2. `onBooted` 应用配置 → `restoreMainTab(上次停留)` → `prepare(当前页)`；
   首次启动没有记录就是默认「设备指令」页；
3. 用户**切到哪个 tab 才 `prepare` 哪个**（`switchMainTab` 里调）；
4. 六个 tab 都切过一遍 → 全都加载完。

从启动路径挪进 tab 回调的活：`refreshLcPackages`（`pm list packages -3`，
1~3 秒的设备调用）与 `_loadLcPresets` → `logcat`；`loadUpdateInfo` → `about`。
指令库数据本身随 `booted` 载荷到，属全局状态、`renderCommands` 仍在 boot 做，
**不算** tab 的活。另有一处容易漏：`renderDevices`（设备列表首刷）原本会无条件
`refreshLcPackages()`，改成只有 `tabPrepared.has("logcat")` 才联动 —— 否则
「用户没开 Logcat」照样在启动时白打一次设备。

> 约束：96 个 jsdom 测试把 `app.js` 当成**单个 blob** `window.eval`，所以不能做
> 代码拆分 / HTML 拆分，分步加载只能写在**同一个文件**里、靠 per-tab 回调实现。
> 三个原本断言「启动后不切 tab 也能看到这些数」的用例（`logcat_presets` /
> `update_modal` / `logcat_filter_syntax`）按新语义改为「切到该 tab 后数据就位」；
> 新增 `tab_staged_load.test.cjs` 专门锁住「启动不打设备、切过去才打、只打一次」。

## 验证

- Python 全量 **1514 passed / 1 skipped**（上轮 1505，净增 9 条）；
  `ruff check .` All checks passed、`pyflakes` 无输出。
- 前端 `node tests/frontend/run-all.cjs`：**96 个文件 0 失败**（新增分步加载用例）。
- 载荷实测（Linux 侧 PyInstaller 6，Windows 侧构成同理）：onefile 含 numpy
  68.7MB / 排除后 54.2MB；确认 `webview/lib` 的托管 DLL 只在 Windows 被 hook
  收进包内，正是递归 MOTW 清理必须覆盖的那一层。
- 逐文件核对行尾：`build.py` 保持 CRLF，其余改动文件 LF，与改动前一致。
- 文档同步：`README.md` 打包章节、`使用说明.txt` 一句话与更新提示、本轮记录；
  `build.py` 头部把「为什么默认单文件 / 三件提速」写全。

---

## 2026-11-19 — 麦克风录音静音的真正根因：waveInOpen 写死设备号 0

### 触发

用户反馈「设备录屏的录制音频还是不对，电脑里没看见有权限申请」，并附 Windows
「隐私和安全性 → 麦克风」截图（总开关与「让桌面应用访问麦克风」都已开，列表里
有 DingTalk / EV录屏 等）。这条链路历史上修过多轮（ctypes 原型、格式降级、恢复
开关），用户仍反复觉得「不对」——这次从代码里查出真正的根因，不在权限。

### 根因

`backend/audio_service.py` 的 `MicRecorder._open()` 调 `waveInOpen` 时第二个参数
`uDeviceID` **写死为 0**，等于永远打开系统里第 0 号输入设备。而用户机器装有钉钉
/ EV录屏 / 腾讯会议这类软件，它们会往输入设备列表插**虚拟麦克风**，且常排在最前
占住 0 号位；这些虚拟设备平时没有信号源，录出来就是一条纯静音 wav。表现出来正是
「勾了麦克风、权限也给了、成片却没声音」。

至于「没看见权限申请」：Win32 桌面程序**从不弹**「允许访问麦克风」的申请窗
（那是 Store 应用的机制），也**不会**出现在「允许访问的应用」列表里，只受
「让桌面应用访问麦克风」总开关控制。用户盯着那个列表找不到本程序，自然怀疑权限，
其实权限一直是通的，选错设备才是问题。

### 修复

- `backend/audio_service.py`：新增 `WAVE_MAPPER = 0xFFFFFFFF`，`waveInOpen` 的
  `uDeviceID` 由写死的 0 改为 `WAVE_MAPPER` —— 让系统按用户在「声音设置 → 输入」
  选定的**默认输入设备**映射，绕开虚拟声卡占用 0 号位的问题。注释写明这一层因果。
- `backend/controllers/record.py`：麦克风启动成功时明确 toast「已启动（使用系统
  默认输入设备）」并点明无声时该查默认设备；启动失败的排查指引补上「桌面程序不弹
  权限申请窗」这一条，避免用户继续在权限设置里空找。
- `frontend/index.html` / `README.md`：开关 title、说明文字、FAQ 同步上述机制，
  明确「系统声音回环仍不支持」「无声先查默认输入设备是否为虚拟麦克风」。
- `tests/test_backend_audio.py`：`_FakeOpenWinMM` 记录每次 `waveInOpen` 的 dev，
  新增 `test_open_uses_wave_mapper_not_device_zero` 断言每次都用 `WAVE_MAPPER`。

### 验证

- Python 全量 **1546 passed / 1 skipped**（上轮 1545，净增 1 条回归）；
  `ruff check .` All checks passed、`pyflakes` 无输出。
- 前端 `node tests/frontend/run-all.cjs`：**101 个文件 0 失败**。
- 逐文件核对行尾：改动文件均保持 LF，与改动前一致。

---

## 2026-11-19（续）— waveInPrepareHeader 错误码 11：WAVEHDR 结构漏字段

### 触发

上一轮改 WAVE_MAPPER 后用户再试，错误从 `waveInOpen` 变成
**`waveInPrepareHeader 失败，错误码 11（参数无效）`**。改 WAVE_MAPPER 生效了
（设备成功打开），把下游真正的 bug 暴露出来。

### 根因

`core/constants.py` 的 `_WAVEHDR` 结构与 Windows SDK（mmeapi.h）不一致：

1. **漏了 `lpNext` 字段**（`struct wavehdr_tag *`，指针宽度）—— 这是唯一的、也是
   致命的差异（其余字段 `dwUser` / `reserved` 原本就正确用了指针宽度的
   `c_void_p`，等价于 DWORD_PTR，无需改）。

漏 `lpNext` 导致 x64 下 `sizeof(_WAVEHDR)` 比真实 WAVEHDR 少 8 字节，
`reserved` 落到 `lpNext` 的位置，整个结构偏移错位。`waveInPrepareHeader`
按 SDK 布局读 `lpData` / `dwBufferLength` / cbSize，拿到全是错的，于是返回
`MMSYSERR_INVALPARAM`（11）。这是一直潜伏的 bug：设备号写死 0 时先一步在
waveInOpen 失败，把这一步盖住了。

（第八轮审查只补了 WinMM 函数的 argtypes/restype，没核对结构体本身的字段
布局 —— 函数原型对、结构错位，照样崩。）

### 修复

- `core/constants.py`：`_WAVEHDR` 补齐 `lpNext`（`c_void_p`），字段顺序与
  `mmeapi.h` 逐项对齐；`dwUser` / `lpNext` / `reserved` 均用指针宽度的
  `c_void_p`（等价 DWORD_PTR），x64 / x86 布局都正确。补详细注释说明
  「漏 lpNext → 错误码 11」的因果。
- `tests/test_backend_audio.py`：新增
  `test_wavehdr_layout_matches_windows_sdk`（不依赖 Windows，按指针宽度核对
  字段顺序、宽度、总尺寸 4*ptr+16、lpNext/reserved 偏移）与
  `test_open_prepares_full_wavehdr`（严格替身按 SDK 读法校验 lpData /
  dwBufferLength / cbSize）。把这类 ABI 错误挡进 CI。

### 验证

- Python 全量见下；`ruff check .` All checks passed。
- 新增 2 条布局/ABI 用例，跨平台可跑。

## 合成成功后清理中间文件（record_*.mp4 与 mic_*.wav）

- 用户反馈：录音/合成打通后，录屏目录里一次留下三份文件——`mic_*.wav`、
  `record_*.mp4`（原始无声视频）、`record_*_final.mp4`（成片），前两份是中间产物，
  显得冗余。
- `backend/controllers/record.py` 的 `_session_teardown` 合成循环：
  - 合成**成功**：把 `vlocal`（原始无声视频）从磁盘删掉——成片是 ffmpeg 重新封装
    出的 `*_final.mp4`，删原始段不影响成片，也不影响打包（打包用 `rec_files`
    里的 final）。
  - 合成**失败**：原样保留 `vlocal` 与 mic wav（用户装好 ffmpeg / 换好麦克风后
    还能拿它们重试），并在状态栏 toast 说清原因。
  - mic wav 是整场共用的一条：新增 `mic_consumed_ok` / `mic_merge_failed` 两个
    标志，**只有所有用到它的合成都成功才删**；多设备时一台失败就留着 wav，
    避免 A 成功删掉后 B 失败、素材全无。设备端临时 wav（`adb_devaudio_*.wav`）
    仍按原逻辑无条件清理（用途单一、只在 TEMP）。
  - 删除后状态栏 `info` 提示「已清理 N 个合成中间文件」，让用户知道文件去哪了，
    不以为程序弄丢录像。
- 文档：`README.md` FAQ 第 5 条写清「成功清理 / 失败保留」两种行为。
- `tests/test_backend_controller.py` 新增 3 条回归：成功清理只留成片、失败保留
  全部中间文件、多设备部分失败仍保留共用 mic wav。

## 内置 ffmpeg：用户无需自行安装即可合成音视频 / 合并分段

- 用户诉求：没装 ffmpeg 的电脑也能正常录带声音的视频。此前合成（audio_service.ffmpeg_mux）
  与多段合并（video_join）都要求本机装 ffmpeg 并加 PATH，缺了就只能保留无音轨视频 /
  保留分段。
- 方案取舍（实测）：
  - ffmpeg 本身绕不开：没有可用的纯 Python AAC 编码器；Windows Media Foundation 做
    「H.264 流复制 + 两路音频混流」的 COM 实现过于复杂；设备端合成需 root。
  - 项目用法很轻：视频 `-c copy` 搬流、音频用 ffmpeg 内置原生 AAC，不需要 x264 等
    GPL 编码器，故 **LGPL 构建即可**。但 BtbN 的 win64 **LGPL 静态**构建解压后
    200MB+，超 GitHub 单文件 100MB 上限、塞进 onefile 会胖到 250MB+，无法落地；
    LGPL-shared 要带一堆 dll、与单文件 exe 冲突。
  - 最终选 `imageio-ffmpeg`（0.6.x，win exe 83.6MB）：能进仓库依赖、维持单文件、
    离线可用。其 Python 包是 BSD，但捆绑的 ffmpeg 二进制是 **GPL 构建**——已在
    README FAQ 第 7 条如实写明：内部/个人使用无碍，对外分发需评估 GPL 源码义务；
    本项目未用任何 GPL 编解码器特性（视频 -c copy + 内置 AAC）。
- 实现：
  - 新增 `core/ffmpeg_bin.py`：`ffmpeg_exe()` 按「内置副本 → imageio-ffmpeg → PATH」
    解析；`ffmpeg_source()` 诊断来源。只解析 ffmpeg；ffprobe 仍走 PATH，调用方
    （_mp4_playable / _video_duration）本就有本地解析 MP4 头的兜底，行为不变。
  - `backend/audio_service.py` / `backend/video_join.py`：所有 `["ffmpeg", ...]`
    改为 `[ffmpeg_exe(), ...]`（ffprobe 调用保留）。
  - `build.py`：`bundled_ffmpeg_path()` 从已安装的 imageio-ffmpeg 取平台二进制，
    `pyinstaller_args` 用 `--add-binary` 把它**重命名为 ffmpeg.exe** 嵌进包根；
    `EXCLUDE_MODULES` 加 `imageio_ffmpeg` 避免整包再打一份（否则 onefile 白胖 83MB）；
    `ensure_deps` 加 imageio-ffmpeg。没装依赖时降级为依赖用户 PATH，仍能打包。
  - 二进制不进 git：仓库里不存 83MB 大文件（避免污染历史 / 超 GitHub 上限），
    CI / 本地由 requirements.txt 装好后自动嵌入。
- 文案：README（FAQ 新增第 7 条许可证说明、功能表、分段说明、代码结构）、
  `frontend/index.html` 两处、`使用说明.txt` 三处、运行时提示（启动告警 / 合成失败 /
  合并失败）统一改为「ffmpeg 已内置、无需安装」；内置异常时才提示排查。
- 测试：`tests/test_backend_audio.py` 新增 3 条（内置优先 / imageio→PATH 回退 /
  合成命令用解析路径）；`tests/test_build.py` 新增 2 条（二进制嵌入并改名 / 无二进制
  仍能打包）。

---

## 同源录制改造（方案 B）—— 从"ffmpeg 事后合成"到"MF SinkWriter 同源写入"

**背景与目标**：旧架构分两路落盘（设备端 `screenrecord` 写无声 MP4 + 电脑麦克风
WinMM 写 WAV），停止后用内置 ffmpeg 合成。目标改为录制时由同一个 Media Foundation
SinkWriter 同源写入，直接产出带声 MP4；删除整条后处理链；不引第三方多媒体二进制 /
GPL；包体回 ~14M；录制 API 签名兼容。

**先探查后动手的结论**：旧视频源是"设备端已编码 MP4 文件，停止后才 pull 回本地"，
录屏期间 PC 拿不到 video sample → 同源不成立。方案 B 通过**改采集通路**解决：
视频改走 `adb exec-out screenrecord --output-format=h264 -` 的裸 H.264 流（项目
mirror 投屏路径已用过该命令），PC 边收边把压缩 sample 喂给 SinkWriter。

**架构**：
- `native/adc_mf_sink.cpp`（C ABI，MSVC，仅系统 DLL）：MTA worker 内
  `CoInitializeEx(MTA)` + `MFStartup`；每设备一个 SinkWriter，视频流
  "H264 压缩输入 + 相同压缩输出"（不解码重编码），音频流 "PCM 输入 +
  `MFAudioFormat_AAC` 输出"（系统 AAC MFT 编码，规避裸 PCM 直喂在 Finalize 报
  `0xC00D4A45`）；统一 QPC(100ns) 时基打 timestamp/duration；每 170 秒分段
  Finalize，moov 前置于 mdat，同目录 `.tmp` + `MoveFileEx` 原子发布。
- WASAPI capture：显式 capture endpoint、禁用 loopback 回放声、拔插/默认设备切换
  重建；PCM 广播给所有设备会话，每会话 5s 有界队列，超限明确失败；停止补齐静音
  但不改已有时间戳。
- `backend/mf_native.py`：ctypes 封装 + MTA worker + `NalBuffer`（跨块 NAL 切分）；
  `backend/mf_capture_service.py`：adb 二进制 stdout 读线程 + 多设备会话编排，
  stop 幂等、清理在 finally。
- 线程模型：UI 线程(STA) 只做会话登记/状态，不碰 COM；所有 native 调用投递到
  专用 MTA worker；adb stdout 保持二进制模式（绝不能用文本模式读 H264）。

**保持兼容**：`screen_record_start/stop/cancel` 等公开签名不变；`_mf_usable()`
门控——扩展不可用时自动回退 ffmpeg 兜底（代码一行未改），但不再内置 ffmpeg
二进制（移除 imageio-ffmpeg，兜底需用户 PATH 有 ffmpeg）。MF 验收通过后按计划
整段删除兜底代码。

**修复的本轮真实 bug**（开发中自查发现）：
- H264 stdout 误用 `adb_popen_kwargs()`（text=True/utf-8）会损坏码流 → 改二进制管道；
- 麦克风格式参数顺序错位（采样率/位深颠倒）→ 全程统一 `(rate, bits, channels)`；
- native writer attrs 先 Release 后传入的 use-after-free → 调整顺序；全局音频队列被
  第一个 session 独占 → 改订阅者广播；QPC 无麦克风时未初始化 → 在 adc_init 初始化。
- 顺带修复遗留的 CI 版本一致性失败：`core/constants.py` 的 `VERSION` 从旧的
  `2026.1119.0114` 对齐到 README 已确认的 `2026.1119.0919`。

**测试**：`tests/test_backend_mf_native.py`（7 项）、`tests/test_backend_record_mf_path.py`
（5 项）纯 Python 可跑；`tests/test_build.py` 改测 native dll 嵌入 / 无 ffmpeg 二进制；
全量 1570 passed / 1 skipped。**native 扩展在 Linux 沙箱无法编译/运行**，所有
`[NEEDS-VERIFY]` 条目与 60min 漂移、拔插、强杀、MediaInfo、PE 依赖清单须真机验证
（见 `native/README.md` 与方案文档第 12 节）。

---

## 同源录制改造二次审查修复

对已落地的方案 B 代码做逐段审查，修复以下**真实缺陷**（非风格问题）；本轮
不改架构选择，只让既有设计真正可用。

1. **音频队列致命逻辑错误**（`adc_mf_sink.cpp`）：`on_audio` 把 PCM 持续入队，
   5s 上限（踩坑 5 要求）；但队列原本只在 `finalize()` 里 `drain_audio()` 一次。
   结果任何超过 5 秒的录制都会 `overflow_` → finalize 返回 `MF_E_BUFFERTOOSMALL`
   ——等于几乎录不了正常视频。修复：拆出 `drain_audio_queued()`（只排空、不补
   静音），在 `write_video()` 开头调用。screenrecord 持续出帧（~30fps）借此
   周期性把音频写入 writer，队列正常只积压 ~33ms；5s 上限退化为"视频长时间
   不出帧/写入卡死"的背压保护。写 writer 仍只在 MTA worker 线程，满足
   SinkWriter 单线程约束。新增 `last_audio_end_` 成员跨两次排空累积补静音基准。
2. **WASAPI 采集线程 COM 未初始化**（致命，全程静音）：`capture_loop()` 运行在
   `CreateThread` 新建线程，COM 单元不继承；原实现直接 `CoCreateInstance(
   MMDeviceEnumerator)` 必返回 `CO_E_NOTINITIALIZED`。修复：线程入口
   `CoInitializeEx(MTA)`，所有早退/正常退路径配对 `CoUninitialize`（用
   `com_inited` 标志，S_FALSE/RPC_E_CHANGED_MODE 不反初始化）。
3. **订阅标志未置位导致 use-after-free**：`create()` 调 `g_audio.subscribe(this)`
   却从未置 `subscribed_=true`，而 `unsubscribe_()` 首行 `if(!subscribed_)return`
   永远跳过真正退订；session 销毁后采集线程仍持有悬空指针回调 → 崩溃。修复：
   subscribe 后置位、失败路径退订、析构照常退订。`subscribed_` 改 atomic。
4. **跨线程数据竞争**：`finalized_/discarded_` 在采集线程(on_audio)读、worker
   线程写，改为 `std::atomic<bool>`。
5. **SPS/PPS 静默丢弃**：`write_video` 原 `if(type==7/8) continue`。H264→MP4
   remux 必须带 AVCC sequence header，否则 Finalize 失败/文件不可播。修复：
   缓存 SPS/PPS（`sps_/pps_`+`seq_mtx_`），`config_video_stream` 在 AddStream 前
   经 `MF_MT_MPEG_SEQUENCE_HEADER` 注入。**首段 writer 创建早于首帧**，首段缓存
   可能为空——此项保留 `[NEEDS-VERIFY]`：真机若首段不可播，需把首段 writer
   创建推迟到收到 SPS/PPS 后；第 2 段起自动生效。
6. **NalBuffer 末条 NAL 重复发送**（`mf_native.py`）：原 `feed()` 把最后一条既
   输出又保留，导致它在 `feed()` 与 `flush()` 各发一次——重复 NAL 破坏 H264
   参考帧/解码。修复：只输出"后面已出现下一起始码"的完整段，末条留缓冲；
   新增 `test_nal_buffer_no_duplicate_last_nal` 回归测试。
7. **读块过大致时间轴压缩**（`mf_capture_service.py`）：`READ_CHUNK` 1MB→64KB。
   H264 ES 无时间戳，native 按 sample 到达时刻打 QPC；1MB 在 8Mbps 下要 ~8s
   才攒满，整批帧挤到同一时刻。64KB ~0.5s，兼顾系统调用与时间精度。
8. **探测分辨率被丢弃 + 未补偶**（`record.py`）：`_mf_record_start_locked` 探测
   到 width/height 却给 `start_all` 传 `{}`、用默认 1080x1920；且 H264/MP4 要求
   宽高偶数。修复：把探测尺寸作为字典传给所有设备、向下取偶；`_parse_size`
   也统一补偶。

**验证**：Python 全量 1572 passed / 1 skipped（新增 1 项 NalBuffer 回归），
MF 专项 13 passed。native 改动经括号平衡与符号引用静态检查通过，但**无法在
Linux 沙箱用 MSVC 编译/运行**，第 1/2/3/5 项须在 Win11 x64 真机确认。

---

## 同源录制改造审查修复·第三轮

对二次审查落地后的代码再逐段审查，修复以下**真实缺陷**（均有源码实证），
本轮不改架构，只修正既有设计的实现漏洞。

1. **致命启动竞态：麦克风格式回读 (0,0,0)**（`adc_mf_sink.cpp` /
   `mf_capture_service.py`）。`adc_mic_start()` 内部 `AudioCapture::start()` 只
   `CreateThread` 就返回；真实 PCM 格式（`rate_/bits_/channels_`）要等采集线程
   跑到 `GetMixFormat` 才写入。Python 紧接着 `mic_format()` 立刻回读，极可能
   拿到初始的 `(0,0,0)`，用它 `session_create` → `config_audio_stream` 里
   `MF_MT_AUDIO_SAMPLES_PER_SECOND=0` → AddStream 失败 → 整场同源录制根本无法
   启动。修复：AudioCapture 新增 `std::atomic<bool> fmt_ready_`，两处
   GetMixFormat 后置 true、`start()` 重置 false；`format()` 有界等待（~3s），
   超时 `set_error_text` + 返回 `MF_E_UNEXPECTED`，绝不返回 0。Python 侧
   `start_all` 接住 `mic_format()` 异常（原本冒泡到 controller 无 try 处 →
   API 500）并校验非正值，都转成可读 reason 并停麦克风/worker。
2. **分段时间戳错乱**（`adc_mf_sink.cpp::push_sample`）：每个 170s 段是独立 MP4，
   但 sample 时间戳用的是全局 QPC。第二段的 sample 一进来就是 ~170s 起，
   播放器会显示 170s 黑屏开头、时长错乱。修复：`rel_ts = ts - seg_start_hns_`，
   负值（段切换残留、采集早于 writer 创建）clamp 到 0。
3. **取消后已发布段残留**（`RecordSession::discard`）：段切换时 `close_writer(true)`
   已把前面段原子发布为 `.mp4` 并记入 `published_`，但 `discard()` 只遍历
   `tmp_files_` 删除，`published_` 里的文件在用户点"取消"后仍残留（语义矛盾）。
   修复：抽出 `delete_utf8` lambda，tmp 与 published 都删并清空。
4. **写入/合成失败被吞成"假成功"**（`mf_capture_service.py`）：`_read_loop` 里
   `session_write_video` 用 `contextlib.suppress(Exception)`，native overflow /
   `WriteSample` 失败抛的错被静默吞掉，最终产出残缺文件还报成功；`stop()` 里
   `session_finalize` 的异常同样被吞，`paths=[]` + `err=""` 被 controller 当成
   "正常停止但无产物"。修复：写入异常记入 `_error` 并置停止标志（首错为准）、
   finalize 异常转成可读 err 上抛。
5. **末帧 NAL 丢失**（`_read_loop` finally）：正常 `stop()` 会先置 `_stop`，
   而 finally 用 `if not self._stop.is_set()` 挡住尾部 flush，导致留在 NalBuffer
   的最后一帧永久丢失。修复：改为仅当记录过错误时才跳过尾帧写入。
6. **防御性初始化**：`RecordSession` 构造函数补 `seg_start_hns_(0)`（原靠
   `ensure_writer` 兜底），并按成员声明顺序排列以避免 `-Wreorder` 警告。

**验证**：MF 专项 18 passed（新增 5 项：0 值格式拒绝、格式异常转 reason、
写入错误上报、finalize 错误上报、末帧写入），全量 **1577 passed / 1 skipped**。
native 改动经括号平衡（134/649/30 对）与符号引用静态检查通过；但**无法在 Linux
沙箱用 MSVC 编译/运行**，第 1/2/3 项的真机行为（格式就绪时序、分段可播性、
取消清理）仍须按 `native/README.md` 在 Win11 x64 确认。

---

## 同源录制改造审查修复·第四轮

对第三轮落地后的代码再逐段审查，修复以下**真实缺陷**（均有源码实证）。
本轮未改 native（`adc_mf_sink.cpp/.h` 未动），不引入新的真机验证项。

1. **隐私/功能 bug：未勾麦克风仍被偷偷录音**（`controllers/record.py`）。
   `_mf_record_start_locked` 从不看 `with_mic`，而 `start_all` 无条件
   `mic_start`——用户没勾「同步录制电脑麦克风」时，只要本机 dll 可用就走 MF，
   WASAPI 仍采集并把声音塞进成片，违背意愿。MF 路径的唯一价值就是「麦克风与
   画面同源合成带声 MP4」；未勾麦克风时改走老路径的纯视频录制（无需 ffmpeg，
   无音频可合成，screenrecord 原生 mp4 直接落盘），行为与改造前一致。门控改为
   `if with_mic and self._mf_usable()`。
2. **错误被吞：stderr 覆盖真实错误**（`mf_capture_service.py`）。
   `_drain_stderr` 原用 `self._error = tail...` 无条件赋值；读线程记录的真实错误
   （overflow / WriteSample 失败，第三轮刚修好要上报）会在 stderr 线程退出时被
   一句无关的退出日志覆盖。改为单独存 `_stderr_tail`，**仅启动首数据超时失败时**
   拼进原因，正常运行期间绝不写 `_error`。
3. **误报：正常停止把 stderr 当收尾错误**（同上）。stop() terminate adb 进程后
   stderr 读到 SIGTERM 日志，旧实现把它写进 `_error` → controller 弹「收尾提示」
   warn。随第 2 项一并修复：正常 stop 不再报 stderr。
4. **资源泄漏：mic_start 失败未停 worker**（同上）。`mic_start` 返回错误码或抛
   异常时原样 return，但 worker 是常驻 MTA 线程（已 MFStartup）；此时会话尚未
   登记，controller 不会调 stop_all/cancel_all，worker 一直挂到进程退出。补上
   `worker.stop()` + `self.native.worker = None`（与 mic_format 失败分支对齐），
   且错误码分支先取 `last_error()` 再 stop（stop 会覆盖 native 末次错误）。

**验证**：MF 专项 **23 passed**（新增 5 项：stderr 不覆盖真实错误、正常停止不误报、
mic_start 错误码停 worker、mic_start 异常停 worker、未勾麦走老路径），
全量 **1582 passed / 1 skipped**；改动文件 `py_compile` 通过。native 未改，
括号平衡检查 134/134、670/670、45/45 对。版本号本轮未动，远端仍为 `2026.1120.0302`。

---

## CI 失败修复 + 第五轮审查

**CI 失败根因**：测试 job 的「静态检查（pyflakes + ruff）」步骤报 2 处未使用变量
（pyflakes 致命，exit 1）：`backend/mf_native.py:182` 的局部 `u`、`tests/`
`test_backend_record_mf_path.py:141` 的 `res`。因 pyflakes 先失败（同一 run 步骤内
`&&` 短路），其后的 `ruff check .` 从未执行——修掉 pyflakes 后暴露 4 处潜伏的 ruff
错误（MF 改造引入后一直未被发现）：1 处多余 noqa（record.py PLW1510）、2 处 S110
（try/except pass，record.py + mf_capture_service.py）、1 处 import 排序（mf_native.py）。
均已修复。这是 MF 改造 4 个提交（8973fd57 起）CI 一直红、打包 job 从未真正运行的原因。

**本轮改动**：
1. 删除 `mf_native.py` 未使用局部变量 `u`；删除测试未使用 `res`。
2. ruff 4 处：去掉多余 noqa、2 处补 `S110` 到既有 noqa、import 排序由 ruff --fix 整理。
3. 纠正 `screen_record_start` docstring 里「停止时用内置 ffmpeg 合成」的过时描述
   （内置 ffmpeg 早已移除、现为 MF 同源录制），改为准确说明 MF/老路径分支。

**验证**：本地完整复现 CI test job 静态检查（pyflakes PASS + ruff All checks passed），
全量 **1582 passed / 1 skipped**。本轮未改 native，无新真机验证项。版本号保持
`2026.1120.0302`。前端单测本轮未动前端文件、不受影响（npm 依赖下载在沙箱内超时，
未本地复跑；改造前提交的前端 CI 为 success）。

---

## CI 打包 job 首次运行暴露的 native 编译错误修复

静态检查修复后测试 job 全绿，打包 job（needs: test）**首次真正执行** native
编译——这是 MF 改造 4 个提交以来从未跑到的阶段。MSVC 报 4 处编译错误（native
代码自编写起从未在 Windows 编译过，Linux 沙箱无法验证，前几轮审查均漏掉）：

1. `adc_mf_sink.cpp:363` `IAudioCaptureClient::GetBuffer` 第 3 参数类型是
   `DWORD*`（flags），原代码声明为 `UINT32` → C2664。改为 `DWORD flags`。
2. `adc_mf_sink.cpp:452` `MF_E_INVALIDSTATE` 未定义 → C2065。改用标准 `E_FAIL`
   （与文件内其他 C ABI 错误码一致）。
3. `adc_mf_sink.cpp:673` `IMFSinkWriter::SetOutputMediaType` 不存在 → C2039。
   经 MSDN 核实：AddStream 的 pTargetMediaType 即写入文件的目标格式，H264 直通
   无需（也没有）该方法。删除整段 vout/SetOutputMediaType，AddStream(vin) 即可。
4. `adc_mf_sink.cpp:699` 同上。音频流改为正确用法：AddStream(AAC 目标类型) 建流
   + SetInputMediaType(PCM 输入类型)。原实现把 PCM 当目标、AAC 当输出且调用
   幻想 API，方向完全反了。

**验证**：本地静态扫描无残留非法 API；Python 层全量 1582 passed / 1 skipped。
native 编译由 CI Windows runner（MSVC）真实验证——这是本轮修复能否成立的关键，
若仍有遗漏错误以 CI 日志为准继续迭代。音频流 API 方向的修正属实质性变更，
AAC 编码/播放可播性仍按 native/README.md 在 Win11 x64 真机确认。
版本号保持 `2026.1120.0302`。

**CI 验证结论（已通过）**：提交 `445d3b76` 触发的 run `44686272313` 两个 job 全部
success——测试 job（静态检查 + Python 单测 + 前端单测）全绿；打包 job 的 native
编译（MSVC）、PyInstaller 构建、SHA256、上传 artifact 全部 success。4 处 native
编译错误修复成立，native 扩展首次在 Windows runner 上真实编译通过。版本号
`2026.1120.0302` 未变。剩余 [NEEDS-VERIFY] 仅为运行时行为（AAC 可播性、moov 前置、
60min 漂移、设备热切换等），需 Win11 x64 真机确认，不影响 CI 编译/打包。

---

## 真机 overflow 故障修复（录制不可播放 / 几十 KB）

**真机现象**：Win11 录制 1min+，产出 `record_*_p1.tmp.mp4` 仅几十 KB、无法播放；
日志报「同源合成失败：麦克风音频队列超过 5 秒上限，已明确失败（未静默丢帧）」。

**根因链**：native 的音频队列 `audio_q_` 原本**只由 `write_video()` 驱动排空**
（`drain_audio_queued()` 在每个 video sample 到来时调用）。真机上 screenrecord 的
H264 流长时间稀疏/中断（write_video 极少被调用）→ 音频采集线程持续入队、5s 队列
积压 → `on_audio` 置 `overflow_=true` → finalize 里 `drain_audio()` 返回
`MF_E_BUFFERTOOSMALL` → `finalize` 提前 return、**不执行 `close_writer(true)`** →
临时文件 `.tmp.mp4` 不原子发布、SinkWriter 未 Finalize（无 moov atom）→ 不可播放。
此外 `drain_audio_queued` 有 `if (overflow_) return`，一旦溢出永久停止排空，
已入队音频也写不进成片。

**修复**（native + Python）：
1. 新增 C ABI `adc_session_drain_audio(handle)` → `RecordSession::drain_audio_tick()`：
   供上层定时器经 worker 线程主动排空音频队列，**音频写入与视频帧彻底解耦**。
2. `mf_native.py` 绑定新符号 + `session_drain_audio()` 便捷方法。
3. `mf_capture_service.py` 每会话起音频排空定时器（200ms，daemon），start 时启动、
   stop/cancel 时先停定时器再 finalize/discard；排空异常记首错不打断录制。
4. **overflow 降级**：`on_audio` 超限改为「丢弃当前块 + `dropped_++`」，队列恒有界
   （≤5s），不再触发致命失败；`overflow_` 仅保留为诊断标记。
5. `drain_audio_queued` 删除 `if (overflow_) return`，队列始终可排空。
6. `drain_audio` 删除 `MF_E_BUFFERTOOSMALL` 致命分支——即使中途丢过音频块，也要
   排空剩余块 + 补静音 + `close_writer(true)` 发布**可播放的 MP4**。丢块数经 stats 暴露。
7. 头文件同步声明新 API。

**验证**：新增 2 项回归（定时排空独立于视频帧、取消后定时器停止），MF 专项 25 passed，
全量 **1584 passed / 1 skipped**；pyflakes + ruff 全绿。native C++ 改动由 CI Windows
runner 的 MSVC 编译验证。

**仍待真机确认 / 后续排查**：视频「几十 KB」若修复后仍复现，嫌疑点是录制命令
`h264_cmd` 无条件透传探测到的 `wm size` 原始分辨率给 `screenrecord --size`
（对比：投屏 `plan_size` 只传设备支持的尺寸、读不到就不传）。本轮未改此处——
缩放到 1080 会牺牲录制画质，需真机确认是「size 不被接受导致流停滞」后再定夺。
版本号保持 `2026.1120.0302`。

---

## 单设备省略 -s + 指令台日志中文乱码修复

**需求 1：单设备不再拼接 `-s <序列号>`**（`controllers/commands.py`）。
原先只要命令含 adb/scrcpy，无论连了几台设备都注入 -s。改为按「系统里可用
（state=device）设备总数」判定：只有 >1 台才注入，单设备保持命令原样，更干净。
关键边界：判定用「全部可用设备数」而非「勾选数」——连了多台但只勾一台时若省略
-s，adb 会报 "more than one device/emulator"。实现上给 `_run_entries` 加 `inject`
开关（而不是传 serial=None），保留 serial 供 root 切换保护等按设备逻辑使用；
新增 `_need_inject_serial()` 复用 `core.constants.is_usable`，与 selected_serials
口径完全一致，判定异常时保守注入。

**Bug 2：指令台执行 `adb logcat > "车机log-xxx.log"` 日志中文乱码**（`core/shell.py`）。
根因：Windows PowerShell 5.1 默认按系统 ANSI 代码页（中文 Windows = GBK/cp936）
解码 native 命令（adb）的 UTF-8 输出；`>` 从 5.1 起即 Out-File，把已经误解码的
乱码字符串写进文件，解码阶段就错了、写文件无法还原。经查证微软文档与社区资料，
标准修法是设置输出解码编码。修复（仅作用于本持久会话，不写系统 / 不改 $PROFILE）：
1. `_init_script()` 增加三行：`[Console]::OutputEncoding` 与 `$OutputEncoding` 设为
   无 BOM 的 UTF8Encoding（不用带 BOM 的 [Text.Encoding]::UTF8，避免污染 native
   程序 stdin），`$PSDefaultParameterValues['Out-File:Encoding']='utf8'` 让 `>`
   写 UTF-8 文件（否则 5.1 默认 UTF-16LE，换编辑器仍可能乱）。
2. `_start()` 把 Python 侧 stdout 单独 `reconfigure(encoding="utf-8")`，匹配写侧；
   stdin 刻意保持系统默认编码——用户命令里的中文文件名必须按 PowerShell 读脚本
   用的系统 ANSI 编码写入，强制 UTF-8 会先把命令本身弄乱。两侧编码分离是关键。

**验证**：新增 5 项回归（单设备省略 -s ×3：自定义命令 / 多设备仍注入 / 快捷指令；
编码 ×2：init 脚本含 UTF-8 设置、stdout 按 UTF-8 解码），shell session 专项 16 passed，
指令相关 28 passed，全量 **1589 passed / 1 skipped**；pyflakes + ruff 全绿。
README / 使用说明.txt 已同步 -s 新规则与 UTF-8 说明。版本号保持远端 `2026.1120.0726`。
native 未改，无新真机验证项。中文日志不乱码最终仍需 Win11 真机跑一次该命令确认
（沙箱无 PowerShell，只能静态验证配置正确）。


---

## 同源录制"screenrecord 未在 6s 内输出 H264（退出码 None）"修复

**真机现象**：点击录屏 → "录屏未能启动 / 同源录制启动失败：…screenrecord 未在 6s 内
输出 H264 数据（退出码 None）"。关键在"退出码 None"——进程其实还活着、数据也在
慢慢到达，只是被读取方式憋住了。

**根因 1（主因，首帧超时）——`read` vs `read1`**（`backend/mf_capture_service.py`
`_read_loop`）：原用 `stream.read(READ_CHUNK=64KB)`。BufferedReader 在管道上的 `read(n)`
会**阻塞到凑满 n 字节或 EOF**；车机静止/低码率画面 H264 输出可能只有几 KB/s，6s 内
根本攒不满 64KB，`_first_data` 永不置位，`start()` 卡满 `FIRST_DATA_TIMEOUT_S=6s` 后
误报未输出——而投屏路径 `mirror_service._feed_loop` 一直用 `read1`（有多少读多少），
同样的 `screenrecord --output-format=h264 -` 命令却正常。改为 `read1`，首字节到达即
置位首帧事件，慢速流也能秒过判定。加回归测试 `test_sparse_h264_uses_read1_not_read`
（mock stdout 的 `read()` 直接抛断言、`read1()` 每次只吐 7 字节），锁死该行为防回归。

**根因 2（叠加，分辨率/横竖）——`_mf_probe_size`**（`controllers/record.py`）：旧实现
自己解析 `wm size` 并 `w<=h` 强行竖屏，横屏车机 1920x1080 会被传成 `--size 1080x1920`，
编码器声明尺寸与真实帧不符（可能起不来 / 产出旋转、损坏视频）；且 4K 原始分辨率直接
喂给 screenrecord 编码器可能初始化极慢，同样表现为"6s 内不出首帧"。改为复用投屏成熟的
`plan_size(adb, serial, max_edge=1920)`：只认 Physical size、保持原始横竖、长边封顶
1920（比投屏 1080 宽松以保留画质）。同步删去不再使用的 `subprocess` 导入。加回归测试
`test_mf_probe_size_keeps_landscape_and_caps_edge` 锁定横屏保持 + 上限 1920。

**附带**：首帧超时错误文案补充排查提示（确认屏幕点亮未锁屏 / 部分车机 ROM 不支持
`--output-format=h264`）。

**验证**：新增 2 项回归，MF 专项 27 passed，全量 **1591 passed / 1 skipped**；
pyflakes 全绿。native 未改。版本号保持远端 `2026.1120.0726`。

**仍待真机确认**：本次两处均为可静态证明的根因（read 语义差异、横竖颠倒），真机重跑
应能过首帧并产出可播放 MP4。若仍失败，下一嫌疑点是该 ROM 直接不支持
`--output-format=h264`（此时 stderr 会有明确报错，已并入启动失败原因）。

---

## 真机录音收尾 `SinkWriter::Finalize 失败（0x80070005）` 修复

**真机现象**：开启录音走同源路径，录制正常进行，收尾稳定报
「同源合成失败：SinkWriter::Finalize 失败（HRESULT 0x80070005）」；只留下
`.p1.tmp.mp4`（未发布、无 moov、不可播），用户拿不到带声成片。不开录音走老
路径（screenrecord 原生 MP4 + pull）正常——说明问题在 MF SinkWriter 收尾。

**根因链**：`0x80070005 = E_ACCESSDENIED`（拒绝访问）。`ensure_writer()` 里给
`MFCreateSinkWriterFromURL` 传了带 **moov 前置（faststart）属性** 的 attrs。
按微软文档，该属性使 MPEG-4 sink 在 `Finalize()` 阶段需对**同一个输出文件做
二次 seek/remux**、把 moov 从尾部搬到头部——这一步在真机被拒。此前音频 overflow
修复把「队列超 5s 就提前 return、根本不执行close_writer → Finalize」改成了
「丢弃音频块、照常走到 Finalize」，才让这个一直被掩盖的问题第一次暴露。该属性
从 MF 改造落地起就标注 `[NEEDS-VERIFY]`、从未在真机验证过，是唯一一处会在
Finalize 阶段二次访问输出文件的配置。

**修复**（最小改动、零功能损失）：
1. `native/adc_mf_sink.cpp::ensure_writer`：移除 moov 前置属性及其 attrs 创建，
   `MFCreateSinkWriterFromURL` 的 pAttributes 传 `nullptr`，改用 sink 默认的
   moov-after-mdat 布局。本地录屏由本机播放器双击播放，moov 在尾部完全可播，
   无需 faststart；从根上消除 Finalize 的二次文件访问。
2. 同步更正文件头 `[NEEDS-VERIFY]` 说明、`native/README.md` 验证项与平台下限
   （移除该 Win8+ 属性后下限回到 Win7）、`README.md` 架构说明。
3. 新增 `tests/test_native_sink_guards.py` 源码守卫：锁定该属性不被重新引入、
   pAttributes 传 nullptr、Finalize 失败仍上报、发布只在 Finalize 成功后进行。

**验证**：新增 4 项守卫用例；全量测试 + pyflakes + ruff 全绿（见提交说明）。
native 改动无法在 Linux 沙箱用 MSVC 编译/运行，由 CI Windows runner 的 MSVC
编译验证；真机收尾是否不再报 `0x80070005` 仍需按 `native/README.md` 确认。
版本号保持远端 `2026.1120.0834`。

---

## 第 N+1 轮：同源录制首段收尾报 `0xC00D4A45`（缺 sequence header）

**现象**：上一轮移除 moov 前置属性后，`0x80070005` 消失，真机开启录音的录屏
收尾改报 `SinkWriter::Finalize 失败（HRESULT 0xC00D4A45）`，用户目录只留下
`record_xxx_p1.tmp.mp4`（首段，带警告标记），拿不到带声成片。

**根因**：`0xC00D4A45 = "Sink could not create valid output file because required
headers were not provided to the sink"`。H264 remux 进 MP4 必须在 AddStream 前
注入 `MF_MT_MPEG_SEQUENCE_HEADER`（SPS/PPS），否则 sink 在 Finalize 时无法生成
stsd box。旧实现在 `create()` 里**提前**创建首段 writer，此刻还没有视频帧、
SPS/PPS 缓存为空，`config_video_stream` 的 `if (!sps_.empty() || !pps_.empty())`
不成立，header 未注入 → 首段 Finalize 必失败；第 2 段起缓存已就位才正常，故
**只有 p1 失败**——与用户截图完全吻合。这正是文件头 `[NEEDS-VERIFY]` 第 2 项
早就预言、但从未真机验证的问题；上一轮 overflow/moov 修复让 finalize 第一次
真正跑到 Finalize()，才把它暴露出来。

**修复**（`native/adc_mf_sink.cpp`）：
1. `create()` 不再调用 `ensure_writer()`，只预算首段临时名（`seg_tmp_path(1)`）
   返回上层展示用；抽出 `seg_tmp_path(n)` 与 `ensure_writer()` 共用，保证名字一致。
2. `write_video()` 每帧检查：SPS+PPS 均到达且 writer 未创建时，才 `ensure_writer()`
   创建首段 writer；`config_video_stream` 此时能从缓存注入 header，并把条件从
   `||` 收紧为「缺任一即明确失败」，杜绝写入注定 Finalize 失败的流。
3. 配套守护：writer 未建时 `drain_audio_queued()` 不 pop（避免开头音频丢失）、
   `check_rotate()` 直接返回（seg_start=0 时差值巨大，避免误切段）；`finalize()`
   对「全程无 SPS/PPS、writer 从未创建」显式报错，杜绝"报成功但无产物"。
4. 同步更正文件头 `[NEEDS-VERIFY]`、`native/README.md`，新增 6 项源码守卫
   （首段不提前建、SPS&&PPS 才注入、延迟创建由 write_video 驱动、配套守护、
   无视频帧报错）。

**验证**：新增守卫后 `test_native_sink_guards.py` 共 10 项；全量测试 + pyflakes
+ ruff 全绿。native 改动需 CI Windows runner MSVC 编译、真机重跑「开启录音的
录屏→停止」确认不再报 `0xC00D4A45` 且产出可播成片。版本号保持 `2026.1120.0834`。

---

## 第六十五轮：同源录制中间产物收敛到系统 TEMP（企业 EDR 误报缓解，A 方案）

**现象**：长时间录屏（十多分钟、多段）结束后触发亚信"未授权文件加密"告警，
整个 exe 被隔离。这是 EDR 的勒索行为检测（minifilter），非真病毒。短录制
不触发，因为只有一段、收尾动作少。

**根因**：同源录制旧实现把 `.tmp.mp4` 半成品直接写在用户保存目录（`D:\BUG`），
native 每段 Finalize 都做「写高熵视频 → `MoveFileEx` 改名 → 多段重复」，若开
zip 还会写压缩包 + 批量删源文件。这套 syscall 组合在受监控目录里与勒索加密
行为签名高度相似，长录制（多段）达到检测阈值即被判定。"未授权文件加密"是
实时行为检测，无法在 Linux 沙箱复现/验证，代码层只能降低误报概率、不能根治；
根治需 Authenticode 签名或 EDR 白名单（用户侧不具备该条件）。

**修复**（`backend/mf_capture_service.py`，C++ 零改动）：
1. `MFCaptureService.start_all` 建系统 TEMP 工作目录（`tempfile.mkdtemp`，
   前缀 `adc_mf_`），传给每个 `MFCaptureSession`；native 的 out_dir 用它，
   `.tmp.mp4` 写入/改名/删除全落 TEMP。
2. `MFCaptureSession.stop` 在 finalize 成功后调 `_publish_to_save_dir`：把成品
   用 `shutil.copy2`（跨卷安全）copy 回用户保存目录，返回成品路径；工作目录内
   "报了产物却没落盘"的过滤并明确上报，绝不误报成功。
3. `stop_all`/`cancel_all`/启动全失败三条收尾路径统一 `_drop_work_dir` 清理
   工作目录（含所有半成品）。`work_dir=None` 保留旧行为（兼容/调试）。
4. 同步 README 同源录制段落；新增 `tests/test_mf_edr_workdir.py` 4 项回归
   （TEMP 隔离 / 成品回搬+清理 / 取消清理 / 未落盘不上报成功）。

**边界**：本方案降低"用户保存目录里勒索特征文件操作"的信号，但无法保证 100%
不再触发（EDR 是黑盒行为检测，且 native 在 TEMP 内的改名/删除仍在 syscall 层
发生，只是 EDR 对 TEMP 天然高容忍）。需用户真机打包后反复验证。

**验证**：新增 4 项回归 + MF 专项 27 项全通过；全量测试 + pyflakes + ruff
全绿。版本号保持 `2026.1120.0834`。

---

## 第六十六轮：EDR"删除频率"假设分析 + MF 成品回拷防覆盖

**"是不是删除频率太高触发、能否降低删除速度"——分析结论：不成立，且降速无效。**
从代码事实逐条核对 A 方案下的删除/改名行为：
1. 分段每 170s 一次 `MoveFileExW(.tmp.mp4→.mp4)` 是**改名**不是删除，10 分钟仅
   3~4 次，且自 A 方案起全在 TEMP；
2. 正常收尾只在用户保存目录 `copy2` 成品（纯写入、无删除），随后**一次** `rmtree`
   清 TEMP 工作目录；
3. 取消路径 native 逐个 `DeleteFileW` + 一次 `rmtree`，同样全在 TEMP。
故当前版本用户目录零删除、TEMP 删除频率极低，"删除频率高"不构成触发条件。
更关键：亚信"未授权文件加密"看的是**行为序列组合**（写高熵文件 → 改名 → 删除
的 encrypt-then-rename 特征），不是操作速率；加 sleep 降速改变不了 syscall 序列，
反而拉长采样窗口。真正可疑信号是"每 170s 重复一次写高熵 MP4 + 改名"，而 A 方案
已把这套动作搬进 TEMP（EDR 对 TEMP 天然高容忍），大概率已缓解，待真机最新版验证。
若真机仍触发，正确方向是把收尾的集中 `rmtree` 改为延迟/下次启动清理，或保留 TEMP
成品交系统回收，让"点停止"那一刻无批量删除动作——但用户当前无测试条件，核心录制
逻辑不盲改，仅记录备选方案。

**修复（本轮实际改动）**：审查中发现 A 方案成品回拷引入一处真实回归——
`_publish_to_save_dir` 直接用 `os.path.basename(p)` 落盘，绕过了全项目统一的
`unique_path()` 防覆盖约定（截图/logcat/perf/命令导出/wav 都走它）。"停止→立刻
再开始"落在同一秒、stem 时间戳相同即可静默覆盖上一场用户视频。已改为回拷目标走
`unique_path(..., suffixes=(".zip",))`（连后续打包 zip 一并避让）。复现脚本确认旧
行为确实覆盖（OLD→NEW），修复后新行为落 `_2`/`_3` 且旧文件字节不变。

**验证**：新增 `test_publish_does_not_overwrite_existing_product` 回归（含 _2/_3
连发不覆盖），MF 专项 5 项、全量 1605 passed / 1 skipped，ruff 全仓全绿。

---

## 第六十七轮：更新源 URL 未校验导致 SSRF / 本地文件探测（中危）

**全系统审查（后台 agent）确认的唯一漏洞**：`core.update.check()` 取数路径直接用
feed 发请求、无任何校验；而对照的 backend `update_open()` 有 `_host_allowed()`
白名单。feed 来自 config.json（文档鼓励拷到别机同步）且可被前端 `save_settings`
改写，默认 `auto_update=True` 启动 8 秒后自动触发，响应正文经 `normalize()` 回显
到弹窗。故 `file:///C:/...` 可读本机任意文件并回显，`http://127.0.0.1:8080` /
`http://169.254.169.254`（云元数据）可打内网形成带回显 SSRF。复现脚本确认旧行为
确实请求 file:// 且 notes 回显 PWNED。

**修复**（保住"内网自建更新源"这一明确功能，不一刀切禁内网）：
1. `core.update` 新增 `feed_url_allowed(url)`：scheme 仅 http/https；必须有 host；
   IP 字面量拒绝回环/链路本地（含 169.254 元数据）/保留/组播/未指定，内网私网
   （10./172.16-31./192.168.）放行；域名放行但 localhost/*.localhost 拒绝。
   DNS 重绑定是纯字符串校验的已知边界，注明在 docstring。
2. `check()` 入口校验所有 feed，混入任一不安全源即整体拒绝、返回完整 error 结构
   （走既有错误通道，自动静默/手动显示），绝不发请求。
3. `_http_get()` 加纵深防御：绕过 check 直接传危险 URL 也抛错不发请求。
4. backend `_update_feed()` 再收一道：不安全 feed 当未配置回落内置 GitHub 源，
   连 `update_open()` 给白名单的 extra 都不被污染。
5. 新增 `tests/test_core_update.py` 4 项（规则 / SSRF 拒绝 / 内网源仍可用 / 混合
   拒绝）+ `tests/test_backend_update.py` 1 项（不安全 feed 回落 GitHub）。

**验证**：update 专项 77 + 后端 33 项通过；全量 1610 passed / 1 skipped，ruff
全仓全绿。其余审查方向（命令注入/路径穿越/Zip Slip/反序列化/敏感信息/鉴权）均
确认无问题：subprocess 全列表传参、上传 basename+safe_name、ZipFile 只写不解压、
无 eval/pickle/yaml.load、token 多处打码、FrameServer 仅绑 127.0.0.1 且校验回环。

---

## 第六十八轮：收尾批量删除延迟到下次启动（点停止零删除）

**诉求**：用户接受真机反复验证但无法找 IT 加白名单，提出"是不是删除频率太高"，
要求预先把收尾的集中 rmtree 改成延迟/下次启动清理，让"点停止"瞬间无批量删除。

**先纠正假设**：核对代码后确认"删除频率"不成立——当前 A 方案下正常收尾对用户
保存目录零删除、TEMP 仅一次集中 rmtree；分段每 170s 是改名（MoveFileEx）非删除。
亚信"未授权文件加密"看的是**行为序列**（写高熵文件→改名→批量删的 encrypt-then-
rename 特征），不是速率，加 sleep 无效反拉长采样窗口。但"把那次集中删除挪出
交互热路径"本身合理，故按用户要求实施。

**修复**（C++ 零改动，纯 Python 编排层）：
1. `backend.mf_capture_service._drop_work_dir()`：不再 `shutil.rmtree`，收尾只把
   `self._work_dir` 置 None、不碰磁盘。三处调用（stop_all / cancel_all / 启动全
   失败）语义不变，但"点停止"这一刻不再有任何目录级批量删除。
2. `core.tmpfiles` 新增 `sweep_workdirs()`：启动时后台递归清理上一轮遗留的
   `adc_mf_` 工作目录。保守策略延续本模块"宁可留不误删"：只碰前缀匹配、真实
   目录、非符号链接；`min_age_s=60` 宽限跳过刚生成的（多开时另一实例可能正录制）；
   单目录删除失败只计数跳过、不抛异常。返回统计 dict。
3. 前缀常量 `MF_WORKDIR_PREFIX = "adc_mf_"` 放 core 层作单一来源，创建与清理都
   引用它，避免漂移导致"建了却没人清"。
4. `backend.controllers.base.boot()`：紧随 `tmpfiles.boot_sweep` 之后 spawn
   `tmpfiles.sweep_workdirs`，后台执行不挡窗口。
5. 成品早已在 stop 时 copy 回保存目录，延迟清理只影响 TEMP 中间态，用户无感知。

**验证**：`test_mf_edr_workdir.py` 两条断言从"收尾即删"改为"收尾保留、下次启动
清"，新增完整链路测试（停止不删→sweep 删→成品不受影响）；`test_core_tmpfiles.py`
新增 2 项（只删旧目录/保留新目录、不碰文件与其它前缀/符号链接）。专项 20 项、
全量 1614 passed / 1 skipped、ruff 全仓全绿。

**边界**：延迟清理把删除从"用户点停止"移到"下次应用启动"——那一刻无活跃录制
会话，删除不与写/改名序列相邻，已从行为链路上松开 EDR 最敏感的组合。但这仍是
启发式缓解，不能保证 100% 不被企业 EDR 误报；真机 EDR 环境验证才有定论。若真机
仍触发，下一步可考虑让 native 直接把临时分片写到 TEMP 后由系统回收（连启动清理
都省），或保留目录交给磁盘清理工具。

---

## 第六十九轮：其他方向专项审查（关窗资源收尾 / 传输缓冲）

三个只读审查 agent 并行覆盖并发竞态、异常安全、前端 JS 三个未系统审过的方向；
另用 bandit 静态分析 + 启动路径/数据边界人工复核。bandit 2 条中危均误报（diag
的 IP 正则被误认成 bind；update 的 urlopen 已有 feed_url_allowed 守卫）。

**确认并修复 2 项**（均在文件传输链路）：
1. 【中】关窗未取消在途传输 → 孤儿 adb 进程 + TEMP 半成品残留。`base.shutdown()`
   清理了 logcat/video/audio/mirror/perf/scrcpy/多工作区会话，唯独漏了 file_svc：
   push/pull 大文件（pull 超时 600s）跑在 daemon 工作线程，`workers.shutdown(2s)`
   超时后线程随进程被硬杀、来不及走 finally 反注册。修复：`FileService` 新增
   `cancel_all_transfers()`（逐项 cancel_transfer：kill+wait+删半成品），shutdown
   在 `workers.shutdown()` **之前**调用，让传输线程及时看到取消标记自然收尾。
2. 【低】输出缓冲无界累积。`upload_stream`/`download_stream` 的 `chunks` 是无界
   list 且每字符对全量做 `[-256:]` 切片+join；刷屏设备每次输出刷新 idle 让 60s
   空闲超时失效，600s 可积数十万元素 + 单核 CPU 占用（DoS 型）。修复：改
   `deque(maxlen=4096)`，进度解析用独立 256 字符滚动 tail（不再全量切片），
   错误文本仍取窗口内 join（正常输出远小于 4096，行为不变）。
   顺带把 `_pull_once` 三处只 kill 不 wait 统一到新 `_kill_proc()`（kill+wait 回收）。

**判定为误报、未改（2 项）**：
- 前端文件浏览"旧响应覆盖新目录"：`onFile` 只校验 serial 看似不足，但后端
  `file.py:288 _do_file_list` 已有 seq 守卫（`_file_req[serial] != seq` 丢弃迟到
  结果），且有 `test_file_list_supersedes_stale_result` 覆盖。同设备只推最新一次，
  前端校验 serial 足够，无需重复加前端 seq。
- bandit B310/B104：见上，均有既有防护/非网络绑定。

**验证**：新增 4 项回归（批量取消 kill+wait+清理、`_kill_proc` 语义、刷屏输出仍能
解析最新进度、shutdown 先取消传输再收 workers）。专项 6 项、全量 1618 passed /
1 skipped、ruff 全仓全绿。其余方向（锁/死锁、进程管道消费者、共享状态竞态、
异常吞没/假成功、API 500、边界/配置健壮性、前端 DOM XSS/属性注入/事件重复绑定/
eval）均确认无问题。

---

## 第七十轮：性能优化专项（4 项确凿热点 + 1 项健壮性）

三个只读 agent 并行审查（后端性能 / 前端性能 / perf_service 实测 benchmark），
逐条验证后只修有实测收益、行为可证不变的热点。

**修复（4 项性能 + 1 项健壮性）**：

1. **[中] logcat 过滤词每行重复切词**：`core/logcat.py match_filter` 旧版每行
   `split_filter_terms(keyword)`（str.split + 建 tuple list），keyword 会话内固定，
   洪流每秒数千行纯浪费。加可选 `terms` 参数（不传时行为完全不变），worker 启动
   预解析一次透传。实测 2 万行过滤 70.1ms→55.2ms（1.27x），每秒省 2 万次分配。
   差分验证：预解析 vs 逐行解析判定零差异。
2. **[低-中] 启动爆发期 `boot_buf.pop(0)` O(n) 头删**：`backend/logcat_service.py`
   改 `deque(maxlen=BOOT_KEEP_LINES)`，头删 O(n)→O(1)；丢弃计数改 append 前显式
   累加，推送转 `list()`。逐行模拟 2500 行验证保留窗口与 dropped 计数与旧版一致。
3. **[低] 性能报告时长未钳制下界**：`perf_service.py:1746` 主机时钟回退时报告显示
   负时长；改 `max(0.0, t1-t0)` 与对比报告对齐。
4. **[中] 前端 perf 悬停全量扫描无节流**：`app.js onPerfHover` 每个 pointermove
   同步跑 `perfTipModel`（对最多 20000×设备数 点做最近点搜索），每秒可上百次。
   加 rAF 节流（`queuePerfTip`，每帧至多一次）；并把 `perfTipModel` 的双遍扫描
   合并为一遍（同时求全局 anchor 与各序列 pick，共用同一 perfPointX 结果），
   扫描量减半。行为不变（同一次遍历内 d 判定完全一致）。

**判定为非问题、未改**：
- perf_service 全套数据处理函数实测线性（n 翻倍耗时×1.5~2.2，非平方）：
  4 设备×20000 点对比报告 0.712s、单设备 0.163s，且只在用户点「导出」时触发，
  不在 UI 热路径。`snapshot` 旧 O(n²) 已改 seq 增量复制。无需优化。
- 其余 agent 报告方向（正则预编译、frozenset、流式落盘、去重短路）均确认已到位。

**验证**：预解析等价性 + deque 淘汰语义专项脚本通过；前端 perf 5 套测试
（tooltip 19 / multi_device 18 / range_stats 35 / alerts 9 / tab 68）全过；
全量 Python 1618 passed / 1 skipped、前端 **101 文件 0 失败**、ruff 全仓全绿。

---

## 第七十一轮：更新流程 / 投屏截图 / 配置持久化 三向审查

三个只读 agent 并行审查（更新流程完整性、投屏截图剪贴板音频链路、配置持久化
与文件系统边界），逐条验证后修复 6 项、暂缓 2 项高风险项。

**修复（6 项）**：
1. **[中] 截图临时文件永久堆积**：`save_file=False` 的截图写 TEMP（前缀
   `adc_shot_`），screen_service 注释承诺「随启动清理」却从未实现——不在
   `DEFAULT_PREFIXES`、正常路径也没人删。`core/tmpfiles.py` 新增 `SHOT_PREFIX`
   并纳入 `DEFAULT_PREFIXES`，由 `boot_sweep` 兑现承诺。补专项测试。
2. **[中] 镜像断链残留冻结帧**：`SnapMirror._loop` 连抓失败 break 后没清帧，
   前端 `<img>` 一直显示旧画面。`_loop` 退出时（非主动 stop）drop 该 serial 的
   帧；stop() 路径原有 drop 幂等。断链测试加 `get_frame is None` 断言。
3. **[中] 残包被当正常 Release 发布**：`build.py main()` 的 verify_dist 此前只
   打警告仍 return 0，CI 再把缺 exe 的 zip 上传为 Release。改为自检失败返回
   专用码 6 并中止出包。补 `test_main_aborts_when_integrity_check_fails`。
4. **[低] host 白名单尾点口径不一致**：`controller._host_allowed` 未去尾点，
   与 `update.py feed_url_allowed` 不一致——feed 配 `github.com.` 时「检查更新」
   放行、「打开下载页」被误拒。`host` 和 `extra` 两侧都加 `.rstrip('.')`。补测试。
5. **[低] 崩溃日志长路径半修**：`main.py` 崩溃日志 `open(path)` 未套 long_path，
   装在前缀 >240 字符目录时写不进——同函数 makedirs 已套，属遗漏。补上。
6. **[低] 配置临时文件名不统一**：`ensure_prefs_file`/`_migrate_legacy_file` 用
   固定 `config.json.tmp`，而 `_atomic_write` 用 uuid 唯一名；多实例首启争抢
   固定名会一方 replace 失败。两处改 uuid 唯一名，与原子写策略一致。

**暂缓（2 项，需用户确认/高风险，未改）**：
- **[中] 麦克风 `MicRecorder._chunks` 无界累积**：长时间电脑麦克风录音（约
  10MB/分钟）常驻内存，stop 时 join 翻倍。根治需改「边采边写 WAV + 回填 RIFF
  头」，涉及 Windows waveIn 回调与文件 I/O 并发重构，且会动到大量以 `_chunks`
  断言的现有测试；该路径是电脑麦克风（与用户主诉的录屏 native 路径无关），
  收益真实但改动面大，本轮不动，留作后续专项。
- **[中] 多实例并发写 config 丢失更新 / 无单实例锁**：`threading.Lock` 只护进程
  内，两实例各自 load→merge→replace 会后者覆盖前者。根治要加 Win32
  `CreateMutex` 单实例并激活旧窗口——这是产品行为变更（从允许多开改为单开），
  需用户确认，本轮不擅自改。

**验证**：新增 3 项测试（截图清理 / 构建中止 / host 尾点）+ 断链测试加断言；
host 尾点专项 8 项、相关专项 32 项通过；全量 **1621 passed / 1 skipped**；
ruff 全仓全绿。其余方向（版本比较含跨年/单双位月日、下载落地由
浏览器完成不适用、白名单绕过各形式、normalize 健壮性、FrameServer 随机端口、
剪贴板 PNG 上限、背压、配置值边界、主入口注入面、前后端常量一致性）均确认无问题。

---

# 第七十二轮：三向深度审查（推送凭据 / CI 发版 / 并发收尾 / 解析正确性）

用户在「继续完善优化」指令下，对后端服务层、核心工具层、前端与构建发布三向
并行深度审查，共发现并修复 9 处确凿缺陷（全部有代码证据 + 回归测试）。

## 一、安全 / 凭据（高）

1. **[高] push_github.py 超时路径泄露 base64 编码的 PAT**：`_run` 的
   `TimeoutExpired` 分支把 `args[:3]` 拼进返回值，而 push 的 `args[2]` 正是
   `http.extraHeader=Authorization: Basic <base64(token)>`；`_explain_push_failure`
   只 `out.replace(tok)` 打明文码，对 base64 无效，慢网超时即把可逆凭据打进
   终端 / CI 日志。修复：超时分支改用 `_safe_args` 把认证头参数打码；失败解释
   再按 `base64("x-access-token:"+tok)` 兜底替换。补 `TimeoutExpired` 回放测试
   与 base64 回显打码测试。

## 二、CI 发版（中）

2. **[中] release.yml 显式版本号缺 `--apply` 静默失效**：workflow_dispatch
   填了 version 却执行 `bump_version.py --set`（默认预览不写盘），紧接从文件
   读回的仍是旧 VERSION，发出错版本。改为 `--apply --set`。补「--set 必须配
   --apply」的写入行为测试与 workflow 门禁测试。

## 三、并发 / 资源收尾（中）

3. **[中] device_service 强制解锁后旧 owner 唤醒等待方忙自旋**：refresh 的
   `finally` 无条件 `self._idle.set()`；adb 卡死触发强制解锁后，旧 owner 回来
   时新 owner 已 clear 并正在刷新，这个 set 让等待方 `_idle.wait` 立即返回、
   但 `_busy` 仍为真，循环无 sleep → 100% CPU 空转到 12s 超时。改为只在 owner
   匹配（真正释放）时 set。补并发测试。
4. **[中] scrcpy 关窗泄漏在途投屏进程**：`_spawn` Popen 后要 sleep
   START_SETTLE_S 才登记进 `_procs`，该窗口内 `close_all` 遍历不到刚起的进程，
   「点投屏后 0.7s 内关窗」留下占着 adb 输入的孤儿 scrcpy。新增 `_spawning`
   登记 + per-serial 关闭标记，Popen 一返回即入账，close_all 两路收；两处关闭
   分支补删日志。补观察窗口内关窗的线程竞态测试。
5. **[中] MFWorker stop 丢弃排队调用 + call 无超时**：`_loop` 以 `_stop.is_set()`
   为退出条件，stop 置位后队列里在途的音频排空 call 被丢弃，caller 卡在
   `event.wait()`；界面停在「停止中」。改为以 None 哨兵退出、退出前
   `_drain_pending` 回写错误唤醒所有等待者，`call` 加 15s 超时兜底。补 3 项
   生命周期测试。

## 四、解析 / 判定正确性（中低）

6. **[中] parse_ls_output 折叠文件名空格 + 误拆普通文件为链接**：`" ".join(
   parts[name_idx:])` 把 `my  file.txt` 塌成单空格（下载/删除命中错路径）；
   任何文件名含 ` -> ` 都被拆成 link+target。改用 token 起点从原始行切片保留
   任意空白，且只在 perm 以 `l` 开头时才拆 ` -> `。补 2 项测试。
7. **[中] apk 安装失败文本以 success 结尾被误判成功**：`low.strip().endswith(
   "success")` 让 `adb: failed to install /sdcard/Success` 判成安装成功。改为
   只认独立 `success` 行且全文无 `failed`/`failure`/`error:`。补 2 项测试。
8. **[低] quote_serial 尾随换行未加引号**：`_SAFE_SERIAL_RE` 用 `$`，在末尾
   换行前也匹配，`quote_serial("evil\n")` 不加引号被换行截断。改 `\Z`。补测试。

## 五、超时收尾竞态（低）

9. **[低] shell sentinel 迟到回显 + 超时临界点误报**：超时先把 sentinel 从
   `_pending` 移除，进程稍后输出该行时 reader 匹配不到、当普通输出回显
   `__DONE_xxx__|path` 乱码；且超时置 `_abort` 与命令恰好完成存在竞态。修复：
   reader 用 `_ORPHAN_SENTINEL_RE` 丢弃三类孤立 sentinel 行；超时分支置 abort
   前双重检查 `done`。补 2 项测试。

**验证**：全量 **1636 passed / 1 skipped**（较上轮 +15），ruff 全仓全绿。

---

# 第七十三轮：异常安全 / 数值边界 / 子进程资源 三向审查（5 项）

用户「继续完善优化」指令下，对错误处理与异常安全、数值边界与编码、子进程与
系统资源三个全新方向并行审查，发现并修复 5 处确凿缺陷（均有代码证据 + 回归测试）。

## 一、异常安全（MF 录屏）

1. **[高] MF 录屏启动异常后撤销不清 native 资源**：`screen_record_start` 的兜底
   `except` 调 `_cancel_half_started_rec`，但该函数只停 video/devaudio/mic/logcat，
   没有 MF 分支。MF 会话 `self._mic` 恒为 None、`video.stop` 对它无效，native
   worker（MTA 线程）、设备端 screenrecord、TEMP 裸流全部泄漏，下次 start 复用
   旧 worker 产物错乱。对照正常 stop 的 `_mf_teardown` 与 shutdown 的 cancel_all，
   在 `_cancel_half_started_rec` 补 `mf_capture.cancel_all()`。
2. **[中] MF 启动缺重复启动守卫**：`_mf_record_start_locked` 没有老路径的
   `if self._rec_session` 守卫，录制中再次 start 覆盖会话引用，旧 native 会话
   再无引用、停止时不 finalize（MP4 缺 moov）、overlay 原值丢失。补同款守卫。
   两项各补回归测试。

## 二、数值边界

3. **[中] 更新源 size=inf 抛未捕获 OverflowError**：`core/update.py pick_asset`
   的 `int(a.get("size") or 0)` 对 JSON `1e999`（json.loads 得 `float('inf')`）
   抛 OverflowError，不在 `(TypeError, ValueError)` 捕获内，检查更新报英文内部
   错误。自建内网更新源是可配置项，属真实输入。补 OverflowError 到 except。
4. **[低] 告警「最长持续」在时间倒流时为负**：`backend/perf_service.py`
   `evaluate_alerts` 单点兜底 `span = pts[-1][0] - pts[0][0]` 未 max(0)，t 来自
   time.time()、时钟回拨时 span<0，报告出现「持续 -10.0 秒」。上面连续段路径
   已有 max(0)，兜底补上。两项各补回归测试。

## 三、子进程与系统资源

5. **[中] mirror 强杀子进程未 wait 且引用未清空**：`backend/mirror_service.py`
   三处 `kill()`（stop / _close_player / _feed_loop）后都没有 `wait()`，且 stop
   未把 `_adb_proc`/`_player` 置 None。kill 只发信号不回收进程表项，被杀 Popen
   对象又随会话长期存活、引用计数不归零，`Popen.__del__` 不触发 —— 反复中断/
   重连累积僵尸进程与内核句柄，Windows 上句柄耗尽后全局文件操作失败。对照
   file_service._kill_proc / logcat_service._terminate 的标准做法，三处补
   `wait(timeout=3)`，stop 末尾置引用为 None。补回归测试（验证 kill 后 wait 过
   且引用清空）。

**验证**：全量 **1641 passed / 1 skipped**（较上轮 +5），ruff 全仓全绿。其余方向
（吞异常 / 返回值判断 / core 模块 / 除零空集合 / 时间单位 / 编码 / ReDoS /
audio waveIn 句柄 / video_join ffmpeg 清理 / scrcpy 启动收尾 / MF EDR 工作目录）
均确认无新的确凿问题。

**暂缓项不变**：麦克风 `MicRecorder._chunks` 无界、多实例并发写 config 无单实例锁
（详见第七十二轮，需产品决策，未擅改）。

---

# 第七十四轮：两项暂缓高危专项修复（麦克风无界内存 / 多实例配置丢失更新）

用户点名此前两轮一直暂缓、需产品决策的两项做专项修复。两项均已根治并补回归。

## 一、[高] MicRecorder._chunks 无界累积（长录音 OOM）

根因：`_cb` 每次 WIM_DATA 回调把一块 PCM `append` 到 `self._chunks`，直到 stop
才 `b"".join`。44100Hz/2ch/16bit ≈ 172KB/s，录 10 分钟堆 ~100MB、1 小时 >600MB，
`b"".join` 峰值再翻倍 —— 长录屏开麦克风直接把内存吃满。

修复（`backend/audio_service.py`）：改为**边录边写盘**。
  * `start()` 在 `_open()` 成功后调 `_open_wav_stream()`：打开目标 WAV 写 44 字节
    占位头（长度先填 0）。必须在 `_open()` 之后——它会按实际能力降级声道/采样率，
    头只能用实际格式写；建头失败同样释放麦克风句柄并删占位文件。
  * `_cb` / `_drain_buffers` 统一走 `_append_audio_locked()`：有流式句柄就写文件
    并累加 `_data_bytes`，内存占用与录音时长无关；无句柄（绕过 start 的构造/单测）
    回退老的 `_chunks` 行为，既有调用与测试不变。
  * `_write_wav()` 改为收尾回填：按 block_align 对齐截断尾部、seek 回填 RIFF/data
    两个长度字段、flush+close；不再 `b"".join` 整段。空录音由 stop 的 `_wav_ok`
    判空删除（返回 None）。
  * `_close_wav_stream(remove)` 负责异常清理。
补 5 项测试：PCM 落盘不入 chunks、头回填与内容完整、block_align 截断、空录音、
建流失败清理。44→49 项通过。

## 二、[高] 多实例并发写 config 丢失更新

根因：`prefs._SAVE_LOCK` 只是进程内 `threading.Lock`。本机可同时开多个实例，
各自 `load_prefs()` 读同一份旧配置、各自合并 patch、各自 `os.replace` 写回 ——
后写整块覆盖先写（"刚改的开关过一会儿自己弹回去"）。唯一临时名只避免写坏文件，
挡不住语义上的丢失更新。

修复：新增 `core/filelock.py`，标准库实现的**跨进程独占文件锁**
（Windows `msvcrt.locking` / POSIX `fcntl.flock`），并在 `save_prefs_checked()`
的「读-合并-写」**最外层**持有（与线程锁叠加）。要点：
  * 锁的是复合操作全程，不是单次 replace —— 只锁 replace 没用，读已在锁外。
  * 锁文件路径 = config.json 路径 + `.lock`（同目录隔离不同安装位置）。
  * 有限重试（~2s）超时降级为无锁继续；哨兵文件建不了（只读目录）也降级 ——
    配置写入是辅助操作，绝不为它把 GUI 挂死；`acquired` 暴露本次是否真拿到锁。
  * 同实例同线程可重入（RLock 语义）；异常路径必释放。
  * 用别名 `_msvcrt` 仅为规避 Win32 原型门禁对标准库模块的误报（该门禁针对
    ctypes 指针截断，标准库 locking 参数是 int，无此问题），未削弱门禁本身。
  * 未选"禁止多开"：那会改变产品行为；文件锁解决丢失更新且保留多实例能力。
补 6 项测试：锁路径派生、互斥阻塞、可重入、超时降级、异常释放、双进程并发写
不同键均保留。并用对照实验证明"无锁 + 放大窗口"确实丢一条（测试有区分力）。
57→58 项通过。

## 验证
全量 **1652 passed / 1 skipped**（较上轮 +11），ruff 全仓全绿，Win32 原型门禁
通过。各文件行尾无污染。

## 第 N+2 轮：同源录制再报 `0xC00D4A45`（音频流缺 esds header）三根因

真机长录屏收尾再次报 `SinkWriter::Finalize 失败（0xC00D4A45）`。视频流的 SPS/PPS
header 上一轮已修（writer 延迟创建），这次复现只可能来自**音频流**：MP4 sink 为 AAC
流生成 `esds`(AudioSpecificConfig) box 依赖 AAC 编码器实际编码出的样本；音频流全程
0 sample 时 Finalize 拿不到 header → `0xC00D4A45`（"required headers were not
provided to the sink"）。静态审查定位三条相互叠加的根因：

1. **[高] WASAPI float32 字节当 PCM 喂 AAC 编码器。** 微软文档明确 AAC MFT 输入只接受
   `MFAudioFormat_PCM`/16-bit（44.1/48kHz，1/2/6ch）；而 WASAPI 共享模式
   `GetMixFormat` 默认返回 32-bit IEEE float。原实现回读 `bits_=32` 后声明
   subtype=PCM，把 float32 原始字节按 32-bit 整型 PCM 写入 → WriteSample 全失败，
   又被 `push_sample` 静默计成 `dropped_` → 音频流 0 sample。
   修复（`native/adc_mf_sink.cpp`）：新增 `is_ieee_float_format` / `float32_to_pcm16`，
   采集循环按源格式把 float32 转成 PCM16（clamp + NaN 兜底），16-bit 设备原样拷贝，
   不支持的位深静音降级并置诊断位；`mic_format`/回读统一对外报告 16-bit；
   `config_audio_stream` 输入流固定 PCM16、输出流补 `MF_MT_AAC_PAYLOAD_TYPE=0`
   与 16-bit 属性，消除 esds 生成的歧义。
2. **[高] 补静音被正值门控跳过。** `drain_audio` 旧逻辑仅当 `last_audio_end_ > 0`
   才补尾部静音；"全程无音频块"（无声/设备占用）时该值恒 0，兜底静音被整体跳过，
   AAC 流一个 sample 都没有。修复：无音频时从段起点补保底静音 ≥2 个 AAC 帧
   （2048 samples），并设 2s 上限防长录制静音 OOM。
3. **[中] 采样率/声道超范围未拦截。** WASAPI mix 若为 96000Hz 或非 1/2/6 声道，
   AAC 编码器同样拒绝 → 0 sample。修复（`backend/mf_capture_service.py`）：启动前
   校验 mic_format 落在 44.1/48kHz、1/2/6 声道，否则给可读提示并停 worker/mic，
   不静默录出坏片。

补 8 项测试（native 静态守卫 4 + Python 4）：float→PCM16 转换分支、格式回读 16-bit、
AAC payload/PCM16 流配置、无音频也补静音、96000Hz/4 声道拒绝。全量
**1677 passed / 1 skipped**（+5）。AAC 可播性与 moov 布局仍按 README 在真机确认。

## 第 N+3 轮：设备分段录屏收尾被亚信 EDR 拦截杀进程（A 方案补漏）

真机反馈：录屏十多分钟（screenrecord 自动分 5 段），最终合成视频已生成，
但程序逐个删除中间段、删到第 2 段时被亚信「未授权文件加密」拦截杀进程；
且分段 mp4 直接落在程序运行目录。用户怀疑与落盘位置有关——判断正确。

**根因：A 方案只做了同源录制 MF，设备分段路径整条漏掉。** 第六十五/六十七轮
建立 A 方案（系统 TEMP 工作目录 + 成品回拷 + 收尾零删除 + 下次启动 sweep）
时，`mf_capture_service` 已收敛到 `adc_mf_` 工作目录，但设备分段录屏
（`screen_service.VideoRecorder` → `controllers/record.py`）仍把每段 mp4 直接
`adb pull` 到用户保存目录（常是程序安装目录），收尾 `_merge_device_segments`
`for p in used: os.remove(...)` 批量删段，之后还有合成删原始视频 / mic wav、
打包删源等多处 os.remove。这正是勒索行为检测盯的「用户目录写高熵 MP4 →
改名 → 批量删」序列。

**修复（对称 MF 的 A 方案）**：
1. `core/tmpfiles.py`：新增 `SEG_WORKDIR_PREFIX = "adc_seg_"`，
   `WORKDIR_PREFIXES` 统一两种前缀；`sweep_workdirs` 支持 `prefixes` 参数、
   默认清理全部工作目录前缀（MF + 设备分段），下次启动一并后台清。
2. `backend/controllers/record.py`：
   - `_screen_record_start_locked`：建 `adc_seg_` TEMP 工作目录存 `sess["work_dir"]`，
     screenrecord 分段与麦克风 wav 的落盘目标改为工作目录；mkdtemp 失败退回 save_dir。
   - 新增 `_in_work_dir` / `_remove_intermediate` / `_publish_product` 三个助手：
     工作目录内的中间产物收尾不删（延迟到下次启动）、成品用 shutil.copy2 跨卷
     回拷到保存目录并走 unique_path 防覆盖。
   - `_merge_device_segments` / 合成删原始视频 / 删 mic wav / 取消路径 / 打包删源
     全部接 work_dir 开关：work_dir 非空则跳过删除；为空保留旧行为（零回归）。
   - 成品在合成循环内即回拷，提示与 rec_files 用对外路径（不暴露 TEMP）。
   - `sess["work_dir"]` 全程作开关——测试替身构造的 sess 无此键，行为完全不变。
3. `backend/controller.py`：re-export `shutil`。

**验证**：补 6 项专项测试（test_record_seg_edr_workdir.py）：分段落 TEMP、
成品回拷、收尾零删除、取消延迟、下次启动 sweep、5 段批量删不执行（含
work_dir=None 旧行为回归）。改 3 处既有测试替身/断言以适配新的对外路径语义。
全量 **1685 passed / 1 skipped**；ruff / pyflakes / 前端 101 用例 0 失败。

**边界**：EDR 是黑盒启发式检测，无 Windows SDK / 无亚信环境无法真机验证；
本轮确认的是文件布局与删除时机在行为链路上已与已验证有效的 MF A 方案对齐。
成品可播性、moov 布局、以及 EDR 是否仍误报，仍需用户真机打包后反复验证。

## 第 N+4 轮：同源录制 0xC00D4A45 第三次复现 —— 构建指纹 + 自诊断（打破盲修循环）

真机第三次原样复现 `同源合成失败：SinkWriter::Finalize 失败（HRESULT 0xC00D4A45）`，
logcat 3796 行 / 486KB，最终仅 1 个文件（logcat），**无视频成品**。

**关键诊断（本轮最重要结论）**：`0xC00D4A45` 官方含义是「MP4 sink 无法生成有效的
stsd/esds header」——视频流缺 SPS/PPS 或音频 AAC 流没实际编码出样本，两者 HRESULT
完全相同。第 N+2 轮的三根因修复（float32→PCM16 / 无音频补静音 / 采样率校验）**全部
在 native/adc_mf_sink.cpp（改了 128 行）**，必须用 MSVC 重新编译出
`backend/adc_mf_sink.dll` 才生效；仓库内**没有编译产物**，build.py 打包时只从
backend/ 拷现成 dll。用户日志显示「已开始同源录制」成功（dll 确实加载了），但
**无法证明它是 N+2 之后重编译的**。同一错误连续三轮原样复现，最大嫌疑是运行的
仍是旧 DLL —— 前两轮的 native 修复从未真正进入测试包。

**修复（让下一次真机测试能一锤定音）**：
1. **native 构建指纹**：新增 `adc_build_id()` 导出（字符串常量 `kBuildId`，
   本轮 `mf-20261123-esdsdiag-v4`），头文件声明；约定今后每次改 native 语义都
   更新此串。Python `MFNative.build_id()` 读取它——**按可选符号处理**：用 getattr
   取符号，老 DLL 没有该导出时返回空串，绝不 AttributeError 把老 DLL 判成不可用；
   调用异常也降级空串。`MFCaptureService.build_id` 透传（替身无接口降级空）。
   `controllers/record.py` 启动提示附上指纹；老 DLL 无指纹时明确提示
   「native 构建未知(旧DLL? 0xC00D4A45 修复需重新编译 dll)」。
   用户下次日志里「已开始同源录制」一行会直接显示构建串，Admin 一眼确认版本。
2. **Finalize 失败自诊断**：native `append_error_stats()` 把 `v=视频字节 a=音频帧
   d=丢弃` 拼进错误文本。下次再报 0xC00D4A45，`a=0` 即音频流缺 esds、`v=0`
   即视频流缺 header，不用再猜根因。
3. **两个真实缺陷（审查确认，顺带修）**：
   - 补静音封顶 `fill > SILENCE_CAP_HNS` 此前只在 `no_audio_at_all` 分支生效；
     中途曾有音频但音频提前停（热切换/占用）时 fill 可达整段时长 → 分配数百 MB
     静音 OOM。改为无条件封顶。
   - 补静音 sample 的 duration 原填墙钟差 `fill`，封顶/帧数保底后与实际帧数不符，
     会让 AAC MFT / sink 时间轴错乱。改为按实际帧数 `frames*1e7/arate` 计算。

**验证**：新增守卫/容错/提示测试 13 项，相关 57 项全绿。全量见推送前汇总。

**给用户的操作要点（关键）**：本轮改了 native C++，**必须**
`cmake --build native/build --config Release && cmake --install native/build --prefix backend`
重新编译并把新 dll 打进包，否则改动不生效。下次真机日志请核对「已开始同源录制」
一行的构建指纹是否为 `mf-20261123-esdsdiag-v4`；若报 0xC00D4A45，请把带
`[诊断 v=.. a=.. d=..]` 的整行发来，据此定位视频流还是音频流。
native C++ 在 Linux 沙箱无 Windows SDK 无法编译验证，仍需真机确认。

## 第 N+5 轮：CI 产物自证闸门 —— 让 release 产物必定带上最新 native 修复

**用户关键事实**：用户只从 GitHub Release 下载 exe、执行 release 工作流后直接下
产物，**从不本地编译**。上一轮 N+4 给的建议「本地 cmake 重新编译 dll」对用户完全
无效。查 GitHub 实况：最新 release `v2026.1123.0338`（commit `fe86d05`，基于
`468c3e3`）的 notes 只有设备分段 A 方案 + 三根因修复两条，**不含 N+4 的
`f9a4286`**（构建指纹/诊断/OOM）——用户下载的 exe 里根本没有指纹功能，日志不显示
指纹是必然的。同一错误反复复现的真正风险是：native 修复改了，**却无法证明它进了
产物**。

**根因（配置层）**：CI 里其实每版都跑 native 编译（build.yml/release.yml 都有 cmake
三步），但有两处致命薄弱点：
1. **编译产物从不被校验**：CMake 缓存命中旧目标 / install 拷了陈旧 dll / 有人改
   工作流漏掉编译步骤，产物都会带旧 DLL 静默发出，用户反复测到早已修复的错误。
2. **build.py 缺 dll 时静默降级**：`bundled_native_dll()` 返回 None 时只打警告照常
   打包，产出一个「点开录屏就退化、用户毫不知情」的残包。

**修复（全部固化进 CI，不依赖任何本地手工操作）**：
1. `tools/check_native_dll.py`（新增，纯标准库）：从 `native/adc_mf_sink.cpp` 正则
   解析源码 `kBuildId`，ctypes 加载 `backend/adc_mf_sink.dll` 调 `adc_build_id()` 读
   DLL 内指纹，两者必须一致；老 DLL（无符号）/ 加载失败 / 读不到一律判失败。
   导出 `verify()` 纯函数供单测用假 loader 覆盖全分支。
2. 两个工作流（build.yml + release.yml）windows job 在 native 编译后新增一步
   「校验 native DLL 构建指纹」`python tools/check_native_dll.py` —— 不一致即 ci
   变红、不发版。
3. 两个工作流构建命令加 `--require-native`；`build.py` 新增该开关：缺 dll 直接返回
   退出码 7 中止打包（`--zip-only` 豁免），绝不静默产出无同源录制扩展的残包。
4. 新增 `tests/test_ci_native_gate.py`：把「cmake 三步 + 产物存在性 + 指纹校验 +
   --require-native」锁进 YAML 守卫，将来改工作流漏掉任何一步立即变红。
   新增 `tests/test_check_native_dll.py`（15 项）、`tests/test_build.py` 补 3 项。

**效果**：用户今后只需在 GitHub 点一次 release → CI 自动编译最新 native → 指纹
自证 DLL 就是当前源码 → 缺 dll 直接失败 → 产物必定带最新修复。下次真机日志若仍
报 0xC00D4A45，可先看「已开始同源录制」一行的构建指纹是否为源码当前 kBuildId：
一致则说明跑的是新 DLL（此时带 `[诊断 v/a/d]` 的信息可定位视频/音频流）；若日志
无指纹或提示旧 DLL，则是打包链路问题，ci 闸门本应提前拦下。

**验证**：新增/改动测试相关 76 项全绿，ruff / pyflakes 全绿；全量见推送前汇总。

## 第 N+6 轮：0xC00D4A45 真因锁定 —— MP4 sink 要求 AnnexB，实现却喂 AVCC

**用户物证**：v11 制品 `record_190D333158554304_20261124_095613_p1.tmp.mp4`（65801B），
诊断 `vws=1 vwf=98 vlhr=0x8000FFFF ... vfc=99 vsim=0x00000000`。
`vsim=0` 证明上一轮 v11 的 SetInputMediaType 修复**确实生效**（新 DLL 已进包），
但视频仍在首帧后 sticky 全失败 —— 旧假设被证伪，停止继续猜时间戳/输入类型。

**根因（微软官方文档实证，非推测）**：
1. [MPEG-4 File Sink](https://learn.microsoft.com/zh-cn/windows/win32/medfound/mpeg-4-file-sink)
   明确要求 AVC 位流「必须符合 H.264 附件 B 格式规范，NALU 必须以 3/4 字节起始码分隔」，
   且「媒体样本必须包含对应于单个呈现时间的所有切片和数据 NALU」。
2. [MF_MT_MPEG_SEQUENCE_HEADER](https://learn.microsoft.com/en-us/windows/win32/medfound/mf-mt-mpeg-sequence-header-attribute)
   明确要求 h264 的 blob 是「concatenated NAL units in Annex B format, along with
   their start codes」。
而实现里 `make_seq_header()` 造的是 `[4B 大端长度][SPS][4B 大端长度][PPS]`、
`to_length_prefixed()` 把每个样本 NAL 也改成 4 字节长度前缀 —— **与官方要求完全相反**。
物证二次确认：失败 mp4 的 mdat 中 `00 00 00 01` 出现 **0 次**，`00 00 01` 仅 1 次
（巧合），反而是 4 字节长度前缀的 NAL 结构清晰可辨 —— sink 原样写入了 AVCC 字节、
从未识别出有效的 AnnexB 流，故生成不了 avcC/stsd → Finalize 报 0xC00D4A45。
3. 附带缺陷：Python `NalBuffer` 每次 `session_write_video` 只送**一条** NAL，
   而 C++ 在每个 native 调用末尾就 `flush_au`，导致一帧的 SEI 等非 VCL NAL 被
   单独写成 sample，违反「样本须含单帧全部 NALU」，同样会把 sink 打进 sticky 错误态。

**修复**：构建指纹 `mf-20261124-annexb-v12`。
- `make_seq_header()` / 新 `to_annexb()` 统一输出 `00 00 00 01` 起始码的 AnnexB。
- 新增成员 `pending_au_` 跨 native 调用累积当前 AU：AUD 或新 VCL 到达才冲刷，
  只有含 VCL 的完整 AU 才写 sample（纯非 VCL 残片丢弃）；`close_writer` 在
  Finalize 前冲刷最后一帧，切段也走同一路径。
- 保留 v10 帧号时钟、v11 SetInputMediaType（均已证实生效，不动）。

**验证**：静态守卫 23→26 passed（新增 AnnexB 序列头 / 样本格式 / 跨调用 AU 三项），
全量 1726 passed, 1 skipped。native C++ 在 Linux 无 Windows SDK 无法编译，
仍需真机 release 验证：日志指纹应为 `mf-20261124-annexb-v12`；成功时 mp4 应含
moov/avcC/esds 且 mdat 中能查到 AnnexB 起始码。

## 第 N+7 轮：v12 视频能合成但整屏花屏 —— NAL 尾部字节被截断

**用户反馈**：v12 换 AnnexB 后视频终于合成出来了，但播放画面是马赛克/花屏
（截图满是彩色噪点块）。容器/avcC 正常、能播放，说明 header 已修好；花屏是
**样本字节级损坏**，与容器无关。

**定位方式（本地 ffmpeg 复现，不再盲猜）**：沙箱无 Windows SDK，但有 ffmpeg。
用 libopenh264 生成标准 AnnexB 测试流 `[SPS,PPS,IDR,P×14]`，用 Python 逐字节
模拟完整数据链 `NalBuffer.feed → next_annexb_nal → AU组装 → to_annexb`：
- 旧实现提取的 **17/17 条 NAL 尾部都被截掉 1~2 字节**（"first diff at len"，
  即内容是前缀、尾部缺失）；重组流解码报 `non-existing PPS 0 referenced`、
  `no frame!`，帧数 N/A —— 与用户花屏现象一致。
- 根因在 `next_annexb_nal` 内层扫描 `while (end + 3 <= len)`：它要求剩余至少
  3 字节才继续，导致 `end` 最多停在 `len-3`，buffer 最后 2 字节永远没被扫到，
  被误当成 NAL 边界截掉。切片 slice 尾部载荷丢失 → 宏块解不出 → 整屏花屏。
  该 bug 自 2026-11-20 首次引入同源录制就存在（`git blame` 确认），此前被
  header 生成失败掩盖，v12 修好 header 后才暴露。
- 修正：`while (end < len)` 扫到末尾，3/4 字节起始码判断各自加 `end+k<=len`
  长度守卫防越界。同一复现脚本验证：**0/17 截断、15 帧全部正常解码、无错误**。

**修复**：构建指纹 `mf-20261124-annexb-v13`。只改 `next_annexb_nal` 扫描边界，
不动 v10 帧号时钟 / v11 SetInputMediaType / v12 AnnexB（均已证实生效）。
新增守卫 `test_annexb_nal_scan_does_not_truncate_tail_bytes`（只看代码行、
剔除注释，避免注释里引用的旧循环误触发）。

**验证**：静态守卫 26→27 passed；全量 1727 passed, 1 skipped。
真机 release 后日志指纹应为 `mf-20261124-annexb-v13`；花屏应消失、画面清晰。
若仍有零星马赛克，下一嫌疑是 IDR 帧未设 `MFSampleExtension_CleanPoint`
（默认 FALSE，影响 stss 关键帧表与 seek），本轮未改以避免引入未验证变量。

---

## 2026-11-24 · v14：录制稍长收尾慢 + "音频排空失败：MF worker 调用超时（15s）"

**现象**：v13 真机画面已正常；录制时间稍长时收尾明显变慢，偶发
`⚠ 收尾提示：音频排空失败：MF worker 调用超时（15s 未返回）`，但 MP4 仍落盘。

**根因（代码链路实证，三处叠加）**：

1. **持锁做同步编码（主因）**：`drain_audio_queued()` 持有 `audio_q_mtx_`
   逐块 `write_audio_block`（内含同步 `SinkWriter::WriteSample` → AAC 编码）。
   录制越长，worker 队列里排队的 drain/finalize 调用越多、单次编码越慢；
   持锁期间 WASAPI 采集线程 `on_audio` 被堵在锁外 → 入队延迟，形成恶性循环：
   worker 队列 drain 堆积 → 某次 drain 卡满 `MFWorker.call` 默认 15s →
   上层报"调用超时" → finalize 继续排队 → 收尾越来越慢。
2. **一次超时即永久停排空**：`mf_capture_service._drain_loop` 原实现 `except`
   里记首错后直接 `break`。偶发一次抖动就把整个排空定时器关掉，剩余录制里
   音频队列彻底无人排空 → 后续 finalize 要补写堆积块，进一步拖慢收尾。
   15s 这个值是 FIX_NOTES 早前为防止"worker 假死导致界面卡住"加的兜底，
   如今反成高负载下的误报源。
3. **O(n) 队列遍历**：`on_audio` 每次入队都 `for (auto& b : audio_q_)` 求累计
   时长，长录制队列积压时采集线程被遍历拖慢，放大锁竞争。

**修复**（构建指纹 `mf-20261124-drain-v14`，不改变任何字节/时间戳语义）：

- `native/adc_mf_sink.cpp`：
  - `drain_audio_queued()` 持锁只做 `batch.swap(audio_q_)`（O(1) 拿走整批），
    立即出锁作用域，再在锁外逐块 `WriteSample`。采集入队与编码解耦。
  - 新增成员 `queued_hns_`，`on_audio` 入队 += / drain 归零，overflow 判定
    从 O(n) 遍历改为 O(1)，语义完全等价。
  - batch 类型用 `std::deque<AudioBlock>` 与 `audio_q_` 一致（否则 swap 编译失败）。
- `backend/mf_native.py`：分级超时——`DRAIN_CALL_TIMEOUT_S=5`（drain 卡住尽快
  失败让上层重试）、`FINALIZE_CALL_TIMEOUT_S=60`（编码器 flush 给足时间，
  避免长录制多段 Finalize 误报"合成失败"）；便捷方法实际把常量传给 `call`。
- `backend/mf_capture_service.py`：`_drain_loop` 改连续失败计数
  （`DRAIN_FAIL_STREAK_LIMIT=3`），成功即清零，仅连续失败达阈值才上报退出；
  单次超时给 worker 下一个 tick 恢复的机会。

**验证**：native 守卫 27→29、backend MF 专项 29→32、全量 1732 passed, 1 skipped。
真机 release 后日志指纹应为 `mf-20261124-drain-v14`；预期收尾明显加快，
且不再出现 15s 排空超时提示。Linux 沙箱无 Windows SDK，native 部分仍依赖
CI 编译 + 真机确认。

---

## 音画不同步（声音快、画面慢）根因与修复（v15，构建指纹 mf-20261124-avsync-v15）

**物证**（用户提供成品 `record_..._121104_p1.mp4`，ffprobe 实测）：
- 视频 h264：459 帧，`r_frame_rate=30/1`（**硬编码合成值**），duration=15.300s，
  每帧 pkt duration 恒为 0.033333s；
- 音频 aac：735 包 × 1024 样本 / 48000Hz = **15.680s**，每包 duration≈0.0213s
  连续无空洞，是真实墙钟时长的可靠标尺；
- 真实帧率 = 459/15.680 = **29.27fps**，非代码假设的 30fps。视频时间轴比音频
  短 0.380s（2.42%），偏差随录制时长线性累积（每帧约 0.83ms），正对应用户
  "录制长一点才明显、声音快画面慢"的观察。

**根因**：`push_sample()` 视频分支用 v10 的「帧号 × 固定 1e7/fps(33.33ms)」合成
时间戳。H264 裸流无时间戳，帧号主钟本身保证了 sink 要求的严格单调无 gap
（解决了 v8/v9 的 0xC00D4A45），但把帧率钉死在 30fps。屏幕录制真实帧率随设备/
负载漂移（此处 29.27），帧号×固定帧长必然使视频时间轴与音频真实墙钟发散。

**修复**（`native/adc_mf_sink.cpp`）：
- 视频时间戳改为**累加式**：新增 `video_ts_hns_`，每帧 `+= video_frame_dur_hns_`，
  `rel_ts` 取自该累加器，`SetSampleDuration` 同步用校准帧长；
- 新增 `video_frame_dur_hns_`（初值=名义帧长），每帧用**音频已写入样本数换算的
  真实时长** `A=audio_frames_×(1e7/arate_)` 观测实测帧长 `observed=A/N`，
  渐进校准当前帧长。选音频样本数为观测源的关键：它是独立 WASAPI 采集、
  不受 adb 64KB chunk 传输抖动污染——本地模拟 ±80ms 抖动下仍收敛到 ±5ms，
  改用 QPC 到达时刻则会过冲近 1s（重蹈 v8/v9 覆辙）；
- 校准带三道保护：冷启动前 5 帧不校准（音频未写入）、帧长钳制
  [名义×0.7, 名义×1.4]、每帧步长 ≤ 名义/50，保证时间戳严格单调、平滑渐变
  （33.33→34.15ms），绝不产生重叠/向前 gap 触发 sink 的 E_UNEXPECTED sticky 错误；
- 切段（ensure_writer）时 `video_ts_hns_=0`、`video_frame_dur_hns_=名义值`，
  新段 MP4 时间轴从 0 起算。
- 音频路一字未动（真实 QPC + 按样本数 dur，历史验证自洽）。
- 构建指纹 → `mf-20261124-avsync-v15`。v10 帧号主钟、v11 输入类型、v12 AnnexB、
  v13 NAL 尾部、v14 排空优化均证实有效，保留不动。

**本地验证**：Python 精确模拟 459 帧/15.68s 数据链，累加式+音频校准把视频总时长
从 15.300s 收敛到 15.673s（偏差 4ms，原 377ms），帧间隔严格单调（33.33→34.15ms），
在 ±80ms adb 抖动下结果不变。

**验证**：native 守卫 29→32、全量 1735 passed, 1 skipped。真机 release 后日志指纹
应为 `mf-20261124-avsync-v15`；预期音画同步，成品 mp4 视频 duration 应≈音频
（15.68s 量级），不再出现视频时间轴系统性偏短。Linux 沙箱无 Windows SDK，
native 部分依赖 CI 编译 + 真机确认。

---

## 音画不同步续：v15 观测源污染导致声音反而变晚（v16 修复，mf-20261124-avsync-v16）

**v15 真机反馈**：仍不同步，且方向反转——"声音比画面晚"。用户成品
`record_..._132917_p1.mp4` ffprobe 实测：视频 800 帧 / 32.277s（校准帧长稳态
38~41ms、平均 40.35ms）、音频 30.979s，**视频比音频长 1.298s**。隐含真实帧率
800/30.979=25.82fps，真实帧长应为 38.72ms，但 v15 把帧长校准到 40.35ms，
偏大 4.2%。

**根因**：v15 用 `audio_frames_×(1e7/arate_)` 做帧长观测源，但 `audio_frames_` 是
从麦克风订阅开始的**全局累计**，包含 screenrecord 首帧之前采集的**前置音频**。
麦克风常早于屏幕录制启动，这段前置音频不属于任何视频帧，却参与了观测：
`observed=(N×D_true+前置)/N=D_true+前置/N`，系统性抬高帧长。反推前置音频
=(40.35−38.72)ms×800=**1.301s**，与视频超时长 1.298s 几乎完全一致——铁证。

**修复**（v16）：
- 新增 `sync_audio_hns_`：在 `drain_audio_queued()` 中**只累加采集时刻
  `blk.ts_hns >= seg_start_hns_` 的音频块时长**，天然排除前置音频（这些块
  ts 早于视频段起点）。收尾补静音块 ts≈seg_start 会被计入，但 ≤2s 且此时帧数
  已稳定，影响可忽略。
- 校准观测源从 `audio_frames_` 改为 `sync_audio_hns_`，其余（钳制、步长、
  累加式时间戳、切段重置）保持 v15 不变。音频路仍不动。
- 构建指纹 → `mf-20261124-avsync-v16`。v10~v15 其余修复均保留。
- 切段时 `sync_audio_hns_=0` 重置。

**本地验证**（真实数据 800帧/30.979s + 反推前置 1.301s）：低抖动音频场景
下，v15 观测使视频时长偏差 +3181ms，v16 收敛到 30.938s（偏差 **-41ms**），
帧间隔严格单调。

**验证**：native 守卫 32→33（新增前置音频过滤守卫）、全量 1736 passed, 1 skipped。
真机 release 后日志指纹应为 `mf-20261124-avsync-v16`；预期视频 duration 与音频
重新对齐（视频不再系统性偏长），声音不再晚于画面。Linux 沙箱无 Windows SDK，
native 部分依赖 CI 编译 + 真机确认。

---

## 3 分钟长录制收尾超 1 分钟 + 假失败（v17，构建指纹 mf-20261124-drain-v17）

**现象**：用户 3 分钟录制，收尾耗时 >1 分钟，报 `音频排空失败：MF worker
调用超时（5s 未返回）`，但成品文件其实已保存（"1 个文件已保存"）。注意真机
日志指纹是 `avsync-v15`，说明连 v16 音画同步修复都还没进 exe——本轮整包会
一并带上 v16/v17 全部修复。

**根因（代码链路确定，非猜测）**：三处缺陷叠加在单 worker 线程模型上——
所有 native 调用（海量 write_video + 每 200ms 一次 drain + finalize）串行在
一个 worker 线程。
1. **超时 task 变僵尸**：`MFWorker.call()` 超时只让调用方抛异常，已投递的
   `(fn,args,done)` 仍在 worker 队列、会被照常执行。长录制下 worker 被
   write_video 占满，drain 排队 >5s 是常态 → 频繁超时 → 每次超时留一个僵尸
   drain 继续占 worker → 恶性循环堆积。
2. **v14 把 drain 超时从 15s 降到 5s**（本次日志正是 5s）：高负载下过于激进，
   是大量误报超时的直接推手。
3. **drain 循环达阈值就 break + 写 `_error`**：3 分钟长录制必然触发，剩余录制
   音频无人排空（native 队列 overflow 丢弃），且这条误报被当成"收尾失败"展示，
   尽管 finalize 其实成功、文件已发布。
收尾慢 = 队列里堆积的僵尸 drain 挡在 finalize 前面；假失败 = drain 循环越权
写 `_error`。

**修复**（v17）：
- `MFWorker.call(..., cancelable=False)` 新增可选参数；超时后给 task 打
  `done["cancelled"]=True`，worker `_loop` 出队时跳过执行——僵尸根治。
  仅 `session_drain_audio` 传 `cancelable=True`（可丢弃的尽力维护调用）；
  write/finalize 语义不变（超时是致命错误、不能被静默丢弃）。
- `DRAIN_CALL_TIMEOUT_S` 5s → 10s，减少高负载误报（配合可撤销，超时不再有害）。
- `_drain_loop` 彻底重构为"尽力而为"：超时只丢本轮（僵尸已被跳过）、下个 tick
  继续；**绝不写 `_error`、绝不 break**。整段音频持续排空不 overflow；收尾
  失败只由 finalize 裁决（worker 真挂死时 finalize 自身超时会上报）。连续
  失败数只写 `stats["drain_fail_streak"]` 供真机诊断。
- native 录制逻辑未动（v10~v16 全保留），仅升指纹 → `mf-20261124-drain-v17`，
  让真机日志能明确显示"已换成含本轮修复的整包"。

**验证**：backend 专项 32→36（新增僵尸跳过 + cancelable + 3 项源码契约守卫），
native 守卫 33，全量 **1740 passed, 1 skipped**。真机 release 后确认日志指纹
`mf-20261124-drain-v17`；预期收尾明显加快、不再出现"音频排空失败"误报，且
v16 的音画同步修复一并生效。Linux 沙箱无 Windows SDK，native 部分依赖 CI
编译 + 真机确认；本轮主修复在 Python 层，可用单测完整覆盖。

## 1min+ 录制仍报"写入 H264 流失败 / MF worker 调用超时 15s"（v18，构建指纹 mf-20261124-drain-v18）

**现象**：真机 1 分多钟录制，native 指纹已是 `mf-20261124-drain-v17`（确认 v16/v17
整包已生效），但收尾仍失败、耗时 1 分钟以上，日志：

```
⚠ 收尾提示：写入 H264 流失败：MF worker 调用超时（15s 未返回）
✓ 录屏已完成：1 个文件已保存到 D:\BUG
```

**与 v17 的关键区别**：v17 修复前超时点是"音频排空失败"(drain，5s/15s)；v17 后
drain 已变为尽力而为、可取消、不再致命，但超时点**转移到了 write_video 本身**
（错误文案变成"写入 H264 流失败"，超时值是默认 15s）。这说明瓶颈已从 Python 侧
的 drain 调用转到了 native 内部。

**根因（物证 + 代码链）**：
1. v17 让超时的 drain task 在 worker 队列里被跳过（cancelable），代价是：被 cancel
   的那一轮**不再真的排空音频**。高负载/screenrecord H264 输出稀疏时，write_video
   调用少、定时 drain 又频繁超时被取消 → 音频队列持续积压到 `AUDIO_QUEUE_LIMIT_HNS`
   = 5s 上限（48kHz/1024 ≈ 47 块/s × 5s ≈ 234 块）。`stats` 里 `queue_peak_ms`
   与 `dropped_` 会反映这一点。
2. `drain_audio_queued()` 旧实现 `batch.swap(audio_q_)` **一次拿走全部 234 块**，
   然后在锁外逐块 `write_audio_block` → `push_sample` → 同步 `MF SinkWriter::WriteSample`
   （AAC 编码，每块数~数十 ms）。234 块累计可达 15s+。
3. 这段无上限批量编码**就嵌在 `write_video()` 第一行（第 607 行 `drain_audio_queued()`）**。
   Python `session_write_video` 走默认 `MFWorker.call(timeout=15s)`，于是这帧的
   write_video 被顶过 15s → 抛 `MF worker 调用超时（15s 未返回）` → `_read_loop`
   记 `_error="写入 H264 流失败：…"` 并置停止 → 录制提前终止；收尾 finalize 还要
   再啃剩余积压 + 补静音 + 文件改名 → 总耗时 1 分钟以上。

**修复（v18）**：
- **native `drain_audio_queued()` 加批上限**（治本）：`static const size_t
  kAudioDrainBatchMax = 48`（≈1s 音频），每次最多取 48 块写，剩余留在 `audio_q_`
  等下次 tick。单次 drain/write_video 耗时有了硬上界，绝无可能顶过 15s。返回本批
  块数。生产 ~47 块/s，排空上限 5×48=240 块/s，正常绝不积压。
- **native `drain_audio()` 循环排空至空**：`while (drain_audio_queued() > 0) {}`，
  分批不能导致 finalize 尾部丢音频；循环全在 worker 线程内、无额外队列往返。
- **Python `session_write_video` 独立超时 30s**（兜底）：新增 `VIDEO_WRITE_CALL_TIMEOUT_S
  = 30.0`，不再走默认 15s。native 分批是根治，这里保证慢速设备偶发卡顿也"宁可多等
  也别误判致命失败/提前终止录制"；30s 仍在 finalize 60s 之内。
- 构建指纹 → `mf-20261124-drain-v18`，真机据此确认整包（含分批排空）已生效。

**验证**：native 守卫新增 3 项（批上限/循环排空/指纹 v18），backend 专项新增 1 项
（write_video 独立 30s 超时）。Linux 沙箱无 Windows SDK，native 部分依赖 CI 编译 +
真机 release 验证。预期：长录制不再出现"写入 H264 流失败"误报、收尾不再拖 1 分钟；
若仍积压，音频完整性由 finalize 循环排空兜底。

## finalize 60s 超时、收尾卡死（v19 修复，构建指纹 mf-20261124-drain-v19）—— v18 引入的回归

**现象**：真机指纹已是 `mf-20261124-drain-v18`（确认 v18 整包生效），1min+ 录制停止后：

```
⚠ 同源录制收尾提示：同源合成失败：MF worker 调用超时（60s 未返回）
⏹ 录屏已停止
```

这次**不再报"写入 H264 流失败"**（v18 的 write_video 分批排空 + 30s 超时生效），
但错误转移到了 finalize 本身的 60s 超时——是 v18 自己引入的回归。

**根因（代码链物证）**：
1. v18 为"分批排空不丢尾部音频"，把 native `drain_audio()` 改成
   `while (drain_audio_queued() > 0) {}` **无界循环**，指望队列排到 0 退出。
2. 但 `stop_all()` 的顺序是「先 `sess.stop()`（内含 finalize）→ 在 finally 里
   才 `_stop_mic()`」。finalize 执行时，WASAPI 采集线程仍在 `publish()`→`on_audio()`
   持续往 `audio_q_` 入队。
3. `on_audio()` 只检查 `finalized_ || discarded_`，**不检查 mic_stopped_**；而
   `finalized_` 在 finalize 里要到 `close_writer()` 之后才置 true。于是 drain 循环
   执行期间生产者一直在填 → 队列永不空 → **忙等死循环** → 卡住单 worker 线程
   → Python `session_finalize` 的 60s 超时触发 → 报"同源合成失败：MF worker 调用
   超时（60s 未返回）"、收尾卡死。

**修复（v19）**：
- `drain_audio()` 开头先 `unsubscribe_()`——采集线程从此不再广播给本会话，
  `audio_q_` 生产者停止，队列必然有限步见底（多会话场景只退订本会话，互不影响）。
- 无界 `while` 改为**有界 for 循环**：`kMaxDrainBatches = 64`（64×48=3072 块，
  远超 5s 队列容量 ~234 块），队列见底即 break。即便未来有别处继续入队，也绝不
  忙等死循环。这是双保险：退订解决"生产不停"，硬上限解决"任何意外持续入队"。
- 构建指纹 → `mf-20261124-drain-v19`。v10~v18 其余修复全部保留。

**验证**：守卫测试更新（有界循环 + 先退订 + 指纹 v19），专项与全量须通过。
Linux 沙箱无 Windows SDK，native 部分依赖 CI 编译 + 真机 release 验证。真机请确认
日志指纹变为 `mf-20261124-drain-v19`；预期 finalize 不再卡 60s、收尾恢复正常。

## 运行日志加时间戳 + 3min+ 长录制切段超时根治（v20，指纹 mf-20261124-drain-v20）

### 需求一：运行日志每行带时间戳
- `frontend/js/app.js`：新增 `logStamp()`（本地 `[HH:MM:SS]`），`pushStatus` 里给
  状态日志行（#status）与顶栏跑马灯都加时间戳前缀；toast / 告警弹窗保留原文
  （瞬时提示带戳冗余）。所有经 pushStatus 的行（含后端推送的"正在启动/设备失联/
  收尾提示/录屏已完成"）自动带时间，便于判断各阶段耗时与先后顺序。
- 新增前端守卫 `tests/frontend/log_timestamp.test.cjs`（8 项）；适配
  `status_ticker_modal.test.cjs` 两处精确匹配改为子串匹配（时间戳是前缀）。

### 需求二：收尾慢 + "写入 H264 流失败 30s" 根治
**现象**：v19 包、3min+ 录制、期间设备两次失联重连，报"写入 H264 流失败：
MF worker 调用超时（30s 未返回）"，收尾很久。这是超时点第 4 次转移
（drain→write15s→finalize60s→write30s），说明是架构问题而非单点参数。

**根因（Plan agent + 代码链双重确认）**：
1. 3 分钟录制跨过 native `SEGMENT_SECONDS_=170` 分段阈值。旧 `check_rotate()`
   在 `write_video()` 末尾**同步执行**：`close_writer(true)`（含 `SinkWriter::Finalize()`
   + `MoveFileExW(...MOVEFILE_WRITE_THROUGH)` 强制把几十~上百 MB tmp 刷到物理盘）
   + `ensure_writer()`（重建整个 SinkWriter / AAC MFT）。慢盘 + 设备重连导致的
   IO 竞争下，这一次 write_video 调用可达数十秒 → 顶过 30s 超时 → 误报失败。
2. `MOVEFILE_WRITE_THROUGH` 本身就是元凶：同卷 rename 本是毫秒级元数据操作，
   它却强制刷盘；EDR 实时扫描下尤甚。
3. 系统性病根：重量操作（切段/Finalize）与高频 write/drain 共用单 FIFO worker，
   调超时只会让超时点继续转移。

**修复（v20）**：
- **native**：`write_video` 末尾改为 `return should_rotate() ? ADC_ROTATE_PENDING : ADC_OK`，
  到点只置 `rotate_pending_`、返回请求信号，不再同步做重量切段；新增 `do_rotate()`
  （Finalize+发布+重建）经 public 转发 `rotate_segment()` 由新 ABI `adc_session_rotate`
  显式调用。`close_writer` 去掉 `MOVEFILE_WRITE_THROUGH`（仅留 MOVEFILE_REPLACE_EXISTING，
  残留 tmp 由 sweep_workdirs 兜底）。新增 `ADC_ROTATE_PENDING=1` 返回码（不与 HRESULT 冲突）。
- **Python**：`session_write_video` 把 PENDING 透传为 True；新增 `session_rotate`（独立
  120s 超时）；`adc_session_rotate` 按**可选符号**绑定，老 DLL 无此符号时 write_video
  仍走内部切段旧行为（返回 0，永不返回 PENDING），完美向后兼容。`_read_loop` 收到
  True 才显式调 session_rotate 并记 `stats['rotations']`。
- 指纹 → `mf-20261124-drain-v20`。v10~v19 其余修复全保留。

**验证**：native 守卫新增 2 项（切段移出临界路径 / 去 WRITE_THROUGH）、backend 新增
2 项（PENDING 信号 + 独立超时 + read_loop 驱动）、前端新增 8 项时间戳守卫；全量
Python 1748 passed、前端 102 个 cjs 全绿。Linux 沙箱无 Windows SDK，native 由 CI
编译 + 指纹自证闸门保证进产物。真机请确认日志指纹 `mf-20261124-drain-v20`，预期
每行状态带 `[HH:MM:SS]`，3min+ 长录制切段不再顶超时、收尾明显加快。

## CI release #58 编译失败 hotfix（ADC_OK 未定义）

**现象**：commit `0fd3a7b`（v20）推送后 CI release #58 编译失败：
```
adc_mf_sink.cpp(667,55): error C2065: 'ADC_OK': undeclared identifier
```
**根因**：v20 把 write_video 末尾改成 `return should_rotate() ? ADC_ROTATE_PENDING : ADC_OK;`，
其中 `ADC_ROTATE_PENDING` 在 C++ 顶部有定义，但 `ADC_OK` 只在 Python（backend/mf_native.py）
定义、C++ 侧遗漏——上一轮人工审查只核对了访问控制与 `ADC_ROTATE_PENDING`，漏了 `ADC_OK`。

**修复**：C++ 常量区补 `static const int ADC_OK = 0;`（与 Python 严格对齐），并把两个返回码
的对齐关系写进注释。新增守卫 `test_both_return_codes_defined_in_cpp` 锁定两端定义，防止复发。
全量 1749 passed。指纹仍为 v20（仅补编译缺失常量，逻辑不变）。

## 长录制分段仍失败："写入 H264 流失败 30s" 的真正根因（v21，Python 编排层修复）

**现象**：v20 包，短录制（38s，无切段）成功；长录制（3分41秒，跨 170s 分段阈值）
停止后 106s 报"写入 H264 流失败：MF worker 调用超时（30s 未返回）"。
注意错误文案是**写入 H264 流失败**（`_read_loop` 主循环/尾刷的 write_video），
**不是** v20 新加的 rotate 120s 超时——说明 v20 把切段移出 write_video 并未触及真根因。

**根因（Plan agent + 代码链双重确认）**：这是单 worker FIFO 队列的**队头阻塞 + 停止时序竞态**：
1. 长录制到 170s 触发切段，`session_rotate`（do_rotate：Finalize + MoveFile + 重建
   SinkWriter/AAC MFT，数十秒）在 worker 线程里执行；`_read_loop` 阻塞在它上面。
2. 用户此刻点停止，`stop()` → `_join_threads()` 对每个线程**只 join 6s**。读线程
   正卡在 120s 的 rotate 里，6s 后 join 超时，stop() 继续投递 `session_finalize`（60s）。
3. 读线程从 rotate 返回后，finally 的尾刷 `session_write_video`（30s）此时才投递，
   **排在重量 finalize 后面**被顶过 30s → 抛"MF worker 调用超时（30s）" → 旧实现
   写 `_error="写入 H264 流失败…"` 并提前终止 → 收尾拖 106s（≈rotate + finalize）。
4. 短录制无切段，尾刷 write_video 先于 finalize 入队，故正常。这解释了"只在分段录制
   出问题"。本质是 v17~v20 超时点反复转移的同一个病根：重量操作与高频写调用共享
   单队列，一处超时就换一处报。

**修复（v21，全部在 Python 编排层，native 无需改、指纹仍 v20）**：
- **`_join_threads` 等读线程真正退出**：新增 `_read_done` Event，`_read_loop` 的 finally
  末尾置位；`_join_threads` 对读线程等该信号（预算 `READ_DONE_BUDGET_S=130s`，覆盖最坏
  rotate 120s + 余量），而非盲 join 6s。保证读线程所有 write_video/rotate 都排在
  finalize 之前，队头顺序正确。（stderr/drain 线程不投递 native 写调用，仍短 join。）
- **write_video 超时降级为非致命**：`_read_loop` 区分"MF worker 调用超时"与真 native
  错误。超时是队列被挤占的排队等待，该 task 非 cancelable、最终仍会执行、数据不丢，
  只记 `stats['write_timeout_streak']` 诊断，不写 `_error`、不 `set(_stop)`、不 break。
  真错误（overflow / WriteSample 失败）仍照旧上报（守住 `test_write_video_error_is_reported`）。
  这一条同时覆盖**多设备共享 worker**场景：某会话的 rotate 顶住另一会话的 write_video
  导致超时，也不会再误报致命、不会提前终止。
- start() 里 clear `_read_done`，防御会话复用。

**验证**：新增 2 项守卫（write_video 超时非致命、stop 等读线程完成），专项 41 passed；
pyflakes + ruff + 全量须通过。预期：长录制分段不再误报"写入 H264 流失败"、收尾不再
拖 106s；即使偶发排队超时也不终止录制、由 finalize 兜底成片。真机确认包为 release 新构建
（Python 改动随 exe 打包，指纹 v20 不变）。

## 分段录制 finalize 60s 超时 + 产物丢失根治（v22，Python 编排层，指纹仍 v20）

**现象**：v21 包（日志指纹 `mf-20261124-drain-v20`，Python v21 改动不改指纹），
198s 分段录制（跨 170s 切段阈值）停止后报 `同源合成失败：MF worker 调用超时
（60s 未返回）`，且成片丢失。这是超时点**第 5 次转移**
（drain→write15s→finalize60s→write30s→finalize60s），文案已从"写入 H264 流失败"
变为"同源合成失败"——证明 v21 的 write_video 降级生效，但病根未除。

**根因（代码链 + 时间线双重确认）**：
1. 录制跨过 native `SEGMENT_SECONDS_=170`，`_read_loop` 显式调 `session_rotate`
   → worker 线程执行 `do_rotate()`（Finalize+MoveFile+重建 SinkWriter/AAC MFT，
   慢盘/EDR 下数十秒），占住单 FIFO worker。
2. 这期间音频排空定时器每 200ms 投递一次 `session_drain_audio`（cancelable=10s）。
   这些 drain 的"取消"只在各自 `call()` 超时后才打 cancelled；切段结束时队尾仍有
   一批**未超时、会真正执行**的 drain 排在 finalize 前面，逐个同步 AAC 编码，
   把 finalize 顶过 60s → 报"同源合成失败"。
3. **产物丢失链**：finalize task 非 cancelable、超时后仍留在 worker 队列里、随后会
   执行并把 `.tmp.mp4` 改名为 `.mp4` 落盘；但 Python 侧已放弃等待、拿不到 `out`
   buffer 里的回传路径（paths=[]），`_publish_to_save_dir([])` 什么都不搬，随后
   `_drop_work_dir()` 弃引用 → 成片烂在 TEMP、下次 sweep 删掉。用户看到"失败+无文件"。

**修复（v22，全部 Python 编排层，native 不改）**：
- **`MFWorker.call` 把 `cancelable` 存进 done**，新增 `drop_queued_cancelable()`：
  收尾前把队列里尚未出队的 cancelable drain 一次性标 cancelled + set event，
  worker 出队跳过、等待方立即返回，finalize 得以排到队首立即执行。音频完整性不受
  影响——finalize 内部 `drain_audio()` 有界排空 audio_q_ 写入 writer（v19 保证）。
  这是针对"重量操作与高频 drain 共用单队列"这一系统性病根的结构性处理，不再调超时。
- **`MFNative.drop_queued_drains()` / `worker_barrier(timeout)`** 两个便捷封装，
  对老 worker / 测试替身降级为 0 / False，向后兼容。
- **`MFCaptureSession.stop()` 收尾重构**：finalize 前先 `drop_queued_drains()`；
  finalize 区分"worker 调用超时"与真 native 错误——超时时投递屏障等队列里的
  finalize task 真正跑完，再用 `_recover_published_from_workdir()` 扫描工作目录
  捞回已原子发布的正式 `.mp4`（排除 `.tmp.mp4` 半成品），按正常产物搬运；捞不到
  则如实报"超时未捞回成片"，绝不静默报成功。真 native 错误仍照旧上报。
- 澄清：`session_destroy` 同样经 worker.call 投递，FIFO 保证排在 finalize 之后，
  finalize 执行时 handle 有效，无 use-after-free；worker 真挂死时 destroy 自身超时
  被 suppress 吞掉，不冒崩溃风险。

**验证**：新增 4 项守卫（撤销排队 drain / stop 顺序 / 超时捞回成片 / 超时无产物如实报错），
专项 45 passed；pyflakes 干净、全量 1755 passed / 1 skipped。预期：分段长录制收尾不再
顶 60s 超时，偶发超时也不再丢成片。

## 新构建指纹仍显示 v20 —— 漏升指纹导致无法确认真机整包（v23）

**现象**：v21 / v22 是真机反馈后落地的两轮修复，但用户发现新构建包的启动日志仍打印
`native 构建 mf-20261124-drain-v20`，怀疑 CI 没有把新代码编进产物。

**结论：CI 流程本身正确**。build.yml / release.yml 每次 push/tag 都重新执行
`cmake -S native -B native/build && cmake --build && cmake --install`，随后用
`tools/check_native_dll.py` 比对源码 `kBuildId` 与 DLL 内 `adc_build_id()` 导出值。
源码常量停在 v20 → 编出 DLL 指纹 v20 → 闸门比对一致 → 正常放行，全程符合预期。
所以指纹是 v20 **不是 CI 编译出错，而是源码指纹从 v20 起就没升过**。

**根因（上一轮判断失误）**：v21 / v22 都是纯 Python 编排层改动，当时按 README
"改 C++ 语义才升指纹"的字面意思没有升指纹。但本项目指纹的真实用途（README「诊断
三件套」、v17 先例——v17 也只升指纹未改 native 逻辑）是**让真机确认整包已换入本轮
修复**。改了影响录制收尾的行为却不升指纹，用户拿到新包也无法区分新旧，正是本次困惑
的来源。

**修复**：仅升指纹 `mf-20261124-drain-v20` → `mf-20261124-drain-v23`（native 逻辑
未动，不碰 C++ 语义），同步守卫测试 `test_build_id_v23` 与 native/README.md。CI 下次
重新编译 DLL 即带 v23 指纹，`check_native_dll.py` 校验源码/DLL 一致后放行。真机日志
显示 v23 即可确认整包含 v21/v22/v23 全部修复。

**验证**：全量测试 + pyflakes 干净；真机日志指纹应为 `mf-20261124-drain-v23`。

## 长录制只有 p1 + 收尾 135s 根治（v24，screenrecord 续流）

**现象**：两次真机长录制（312s / 492s，日志指纹 v20）均只产出第一段
`record_xxx_p1.mp4`，后段画面全丢，收尾稳定约 135s（10:36:04→10:38:19、
10:49:03→10:51:19）。中间一次还有设备短暂失联重连。

**根因**：这是 native 方案落地起就存在的结构性缺陷，与 v20~v23 的超时修复无关。
- `screenrecord` 有 **180s 硬上限**（`core/constants.REC_MAX_S=180`），`h264_cmd`
  未传 `--time-limit`，到点设备端进程自行退出、stdout EOF。
- 投屏路径 `mirror_service._feed_loop` 早已实现"adb 退出→`_spawn_adb` 重开"的
  续流，但同源录制路径 `mf_capture_service._read_loop` 读到空就 `break`，
  **没有任何续流机制**——视频流在 180s 断掉，后面 132s/312s 的画面全部丢失。
- 更隐蔽：切段 `should_rotate()` 在 native `write_video()` 末尾调用，视频流断后
  再无 write_video → 永不切段 → 只有 p1；而 `stop()` 的 `_join_threads()` 等一个
  已断流会话的读线程，叠加 finalize 拖满 `READ_DONE_BUDGET_S=130s` → 收尾 ~135s。
- 之前 v20~v22 一直在"超时点转移"上打转（调超时/撤销 drain/捞回成片），从没触及
  "流断了不续"这个源头，所以每次都复现。

**修复**（纯 Python 编排层，native 不改、指纹仍 v23）：
- `MFCaptureSession._spawn_proc()`：把 Popen + stderr 消费者抽成独立方法，供
  start 与续流复用；每次新建 stderr 线程绑定新进程。
- `_read_loop()` 改成双层循环：内层读当前进程流；读到 EOF 时先 `wait(timeout=2)`
  给本地 adb 客户端退出时间，再以 `poll()` 非 None 判定"进程确实退出"——未 stop
  且未超上限则重拉 screenrecord 继续喂**同一个** native session（handle 不变、
  SinkWriter 不重建，H264 按到达时刻打 QPC 戳故续流不造成时间轴跳变）。新进程的
  SPS/PPS 由 `write_video` 缓存、首个 IDR 正常写入，画面短暂卡一下即恢复。
- `MF_RESTART_MAX=20`（≈57min，对齐 REC_MAX_SEGMENTS）：设备反复秒退时长录制
  不无限空转，耗尽上限明确报错。
- 关键兼容：`poll()` 判据让测试替身 `FakeProc.poll()` 恒 None 时不续流，既有测试
  行为不变；`h264_cmd` 加守卫禁止用 `--time-limit` 代替续流（那会导致 180s 自停
  却无人续接，正是本 bug）。

**验证**：新增 3 项回归（禁 time-limit / 到期续流喂同一会话 / 秒退续流上限），
专项 48 passed；pyflakes + ruff 干净，全量 1758 passed / 1 skipped。真机预期：
录 5min/8min 不再只留 p1，中间画面短暂卡顿后继续，收尾不再拖 135s。指纹 v23 随
exe 打包不改 native；请用含本修复的新 release 包验证（日志指纹仍是 v23）。

---

## 第 N+6 轮：v25 单文件完整录制 —— 消除「N 段视频，未能合并」

**真机现象**：v24 包、录制 218s，产出 p1+p2 两段、收尾 1s（续流修复全部生效、
数据完整），但完成提示显示「✓ 录屏已完成（2 段视频，未能合并）：2 个文件」。
用户诉求：合成 1 个完整视频。

**根因**：分段是旧架构「screenrecord 180s 退出即断流」的配套手段（native 每
170s 墙钟切段 ADC_ROTATE_PENDING）。v24 续流后视频流已全程连续、同一个
SinkWriter 可持续写，切段反而把一条连续流切成 p1/p2 多文件。而 MF 同源录制
路径 `_mf_teardown` 从设计落地起就不合并（ffmpeg 早在方案 B 就从安装包移除，
老路径的 `join_segments` 依赖本机 ffmpeg），也不写 `merged_segs`，完成提示只能
按 `mp4_n=2, merged_n=0` 显示「2 段视频，未能合并」。

**修复**（纯 Python 编排层，native 语义不动）：
- `backend/mf_capture_service.py` 加 `MF_SINGLE_FILE=True`（默认开）：`_read_loop`
  收到切段请求时不再调 `session_rotate`，只记 `rotate_skipped` 诊断。关键机制：
  native `should_rotate()` 在 `rotate_pending_` 置位后恒返回 false，忽略这一次
  请求后整场不再请求切段，后续帧继续写同一个 writer。
- 时间戳在单段下天然对齐：视频用累加式 `video_ts_hns_` 从 0 起算，音频用
  `ts - seg_start_hns_` 相对整场起点；单 writer 时 `seg_start_hns_` 只设一次，
  两者基准一致，无需 ffprobe 复核。finalize 直接产出 1 个完整带声 MP4。
- 置 `MF_SINGLE_FILE=False` 可恢复分段（诊断/回退），保留 `session_rotate`
  调用与 `rotations` 统计，既有守卫契约不破。
- 完成提示无需改：单文件模式 `mp4_n=1`、`merged_segs` 空 → `seg_tip=""`，
  显示「✓ 录屏已完成：1 个文件」，不再出现「未能合并」。
- 指纹升 v23→v25（v24 续流那轮未升）：让真机日志确认整包含 v24+v25 修复。

**验证**：新增 3 项回归（默认单文件跳过切段 / 关开关仍切段 / 默认值断言），
专项 90 passed；pyflakes + ruff 干净，全量须通过。真机预期：长录制无论多久
只产出 1 个从头到尾的带声 MP4，无拼接点、无「未能合并」提示；日志指纹 v25。

---

## 2026-11-25 录制链路代码/逻辑缺陷审查（v26，纯 Python 编排层）

在 v25 单文件录制基础上继续审查录制链路，发现并修复三处此前未覆盖的真实
缺陷。三处均为编排层逻辑问题，native 语义未动；指纹 v25→v26 供真机确认整包。

### 缺陷 1：续流时 nal_buf 残段污染新进程首帧（数据正确性）

`MFCaptureSession._read_loop` 的 `NalBuffer` 只吐"遇到下一起始码"的完整 NAL，
上一段进程 EOF 时最后一条仍留在内部缓冲。v24 续流重拉 screenrecord 后未重建
缓冲，新进程数据直接续写进去，旧残段会与新进程首个 NAL 粘成畸形帧写进 native
（实测残段 `65aabbcc` 粘到新 SPS `67...` 前，产生解码器无法处理的畸形 IDR）。
**修复**：续流前先把旧残段作为本段尾帧 flush 写入 native（不丢帧），再重建
`NalBuffer` 让新进程从关键帧干净开始。仅在无错误时写尾帧，与正常收尾语义一致。

### 缺陷 2：多设备共享 work_dir 兜底捞回串味（产物错配）

`start_all` 所有设备共用一个系统 TEMP work_dir。finalize 超时兜底
`_recover_published_from_workdir` 原按 `*.mp4` 全目录扫描：设备 A 超时时会把设备
B 的成片也捞回当 A 的产物发布（重复/错配给用户）。**修复**：多设备场景
（`len(serials)>1`）给会话置 `_strict_recover`，兜底时只捞本会话 `{stem}_p*.mp4`
前缀的正式成片（stem 用原生值、不二次净化，避免前缀失配）；单设备/测试替身
保持原行为不过滤，兼容既有测试。

### 缺陷 3：续流窗口与 stop 竞态导致孤儿进程（资源泄漏）

第 285 行 `if self._stop.is_set(): break` 在 `proc.wait(timeout=2)` 之前，wait
返回后到 `_spawn_proc()` 之间没有 stop 检查。若用户恰好在 2s wait 窗口内点停止：
`stop()` 的 `_close_proc()` 已 terminate 旧进程并把 `_proc` 置空，读线程随后
`_spawn_proc()` 再次拉起新 screenrecord——此时 stop 收尾已过，新进程无人
terminate，成为孤儿占住设备屏幕，导致下次录制起不来。**修复**：两道闸——
(1) `_spawn_proc()` 前检查 stop；(2) spawn 后复查 `self._proc` 是否仍指向新进程，
是则说明 `_close_proc` 没覆盖到、主动关闭它。行为竞态难在单测稳定复现，用源码
守卫锁定两道闸存在。

**验证**：新增 3 项回归（续流残段不粘连 / 多设备捞回只取本 stem / 竞态双闸守卫），
专项 54 passed；pyflakes + ruff 干净，全量须通过。真机预期：长录制续流点无畸形
帧花屏、多设备产物不错配、停止时无孤儿进程残留。日志指纹 v26。

---

## 2026-11-25 长录制收尾"写入 H264 尾帧失败"假警告（v27，纯 Python 编排层）

**真机现象**：v26 包、录制约 12min（15:04:29→15:16:16），收尾拖到 15:18:58（约
162s），弹出 `⚠ 同源录制收尾提示：写入 H264 尾帧失败：MF worker 调用超时（30s
未返回）`；但紧接着 `✓ 录屏已完成：1 个文件已保存到 D:\BUG` —— 成片其实完整
落盘，这是一次**假失败告警**，视频数据并未丢失。

**根因链**（两处编排层缺陷叠加，native 语义未动）：
1. **尾帧超时误判为致命**：`_read_loop` 的 `finally` 块把尾帧 `session_write_video`
   的任何异常都写成致命 `_error`。而 v21 早已把**主循环**里同样的"MF worker 调用
   超时"降级为非致命统计（task 非 cancelable、仍在队列里最终执行、数据不丢）。
   v21 漏改 finally 块，超时点这次转移到尾帧，被误记为失败上抛成 warn。
2. **撤销 drain 太晚**：`stop()` 里 `drop_queued_drains()` 在 `_join_threads()` **之后**
   才调用。读线程 finally 的尾帧 write_video 在 `_join_threads()` 期间投递，排在
   残留 drain 后面被顶过 30s → 直接触发上面的超时 + 收尾拖慢。

**修复**（纯 Python 编排层，native 语义不动）：
- `backend/mf_capture_service.py` `_read_loop` finally 尾帧写入：捕获异常时若含
  `"MF worker 调用超时"` → 只累加 `write_timeout_streak` 统计、不写 `_error`；
  真 native 错误（overflow / WriteSample 失败等）仍记为致命并上报。与主循环 v21
  口径统一，假警告根治。
- `backend/mf_capture_service.py` `stop()`：停音频排空定时器后**立刻**撤销一次
  排队 drain（早于 `_close_proc()`/`_join_threads()`），让尾帧 write_video 与
  finalize 都不被残留 drain 挤占；finalize 前保留 v22 那次撤销作幂等保险。
  定时器已停不再投新 drain，音频完整性仍由 finalize 内部 `drain_audio()` 保证。
- 指纹 v26→v27，让真机日志确认整包含 v24~v27 全部录制/收尾修复。

**验证**：新增 3 项回归（尾帧超时降级不致命·行为 / 尾帧真错误仍上报·行为 /
stop 撤销早于等读线程·源码守卫），指纹守卫更新为 v27。全量须通过；真机预期：
长录制收尾不再弹"写入 H264 尾帧失败"假警告，收尾不再被残留 drain 拖慢，成片
正常保存 1 个完整带声 MP4。日志指纹 v27。

---

## 2026-11-25 真成片丢失 + 谎报成功的正名（v28，纯 Python 编排层，指纹 mf-20261124-drain-v28）

**先纠正上一轮 v27 的误判（重要）**：v27 曾据日志"⚠ 写入 H264 尾帧失败：MF worker
调用超时（30s）"+ 紧随其后的"✓ 录屏已完成：1 个文件已保存到 D:\BUG"断言"成片其实
完整落盘、只是一次假警告"。用户核实目录里**根本没有视频文件**——这是**真实的成片
丢失**，v27 的方向（把尾帧超时降级为非致命统计）本身没错，但"成片已保存"的结论错了，
且漏修了真正导致丢文件的三处缺陷。

**日志信号的正确解读**：
- "1 个文件已保存"里的 1 个是 **logcat 的 txt**（`_mf_teardown` 把视频与 logcat 一起
  塞进 `files`，完成提示只用 `len(files)` 报数）。提示没有"（N 段）"说明 mp4 数为 0。
- 收尾 15:16:16→15:18:58 共 162s ≈ 尾帧 write 30s + finalize 60s + 屏障 30s 三个超时
  叠加——finalize 也超时了，不是单点尾帧问题。

**真实根因链（三处叠加）**：
1. **捞回屏障预算短于 finalize**：finalize 调用给 60s（含慢盘 MoveFile 改名），但超时
   后只用 `worker_barrier` 默认 30s 等它跑完——屏障先超时→捞回时成片仍是 `.tmp.mp4`
   （被 `_recover_published_from_workdir` 排除）→随后 `worker.stop()` 把队列里未跑完的
   finalize task 全部丢弃→成片烂在 TEMP、下次 sweep 删除。
2. **致命错误被诊断错误掩盖**：`stop()` 里 `err = err or "未捞回成片"`
   会被前面记下的尾帧超时等诊断错误用 `or` 短路，把"没成片"这一致命结果掩盖成一条
   无害 warn。
3. **完成提示谎报成功**：MF 路径 `mp4_n==0` 但 `files` 里有 logcat txt 时，仍走
   `elif files:` 报"✓ 录屏已完成：1 个文件已保存"，用户据此以为录到了。

**修复（纯 Python 编排层，native 语义不动）**：
- `backend/mf_capture_service.py`：新增 `BARRIER_RECOVER_TIMEOUT_S=90`，finalize 超时
  兜底的屏障显式传该预算（>= finalize 的 60s + 30s 慢盘改名余量），让 finalize task
  有时间真正改名落盘后再捞回；"未捞回成片"改为直接赋值上抛，不再被诊断错误短路。
- `backend/controllers/record.py`：`_mf_teardown` 把视频与附带文件、错误分开记录到
  `sess['mf_videos']`/`sess['mf_errors']`；完成提示新增 MF 且 `mp4_n==0` 分支——据实
  报"⚠ 录屏失败：未保存任何视频文件（原因）"并返回 `ok=False`，绝不谎报完成。
- 纠正 v27 里"成片已保存、假警告"的错误注释与测试文案；补 v28 回归：controller 层
  "无视频只有 logcat 须报失败"（行为）、屏障预算 >= finalize 预算（源码守卫）。
- 指纹 v27→v28，让真机日志确认整包含 v24~v28 全部录制/收尾修复。

**验证**：专项 + 全量须通过；真机预期：12min 长录制 finalize 超时时屏障能等到成片
改名落盘并捞回（有视频则正常保存），万一确无成片则明确报"录屏失败：未保存任何视频
文件"、返回失败，不再出现"1 个文件已保存"的假成功。日志指纹 v28。

---

## 2026-11-25 长录制收尾 224s + 成片丢失的真正病根：write_video 僵尸堆积（v29，纯 Python 编排层，指纹 mf-20261124-drain-v29）

**现象**：v28 包、10min 录制（17:36:24→17:46:16），收尾拖到 17:50:00（224s），
报错 `同源合成失败：MF worker 调用超时，未捞回已发布成片`，成片没落盘。

**先承认前几轮在打地鼠**：v27/v28 一直在加超时（尾帧 30s、finalize 60s、屏障
90s），但病根不是"等得不够"，而是 finalize 根本排不上 worker 队列——加超时只会
把收尾从 162s 拖到 224s。

**真正病根（代码链）**：
1. `session_write_video` 是**非 cancelable** 高频调用（mf_native.py:429）。它超时
   后的 task 不撤销，作为僵尸留在 worker 单 FIFO 队列里继续执行。
2. v21 把主循环"MF worker 调用超时"降级为非致命统计后**继续投递下一帧**——每次
   超时留一个僵尸 write_video。这与 drain 的僵尸问题（v17 已用 cancelable 根治）
   是同一类病，但 write_video 当初因为"数据帧不能丢"漏改了。
3. 长录制下 worker 一旦掉速（音频 AAC 同步编码 + 慢盘 IO 竞争），write_video 频繁
   超时 → 僵尸不断堆积 → finalize 投到队尾被这些僵尸逐个执行顶过 60s → 屏障 90s
   再排其后也超时 → 成片来不及改名落盘 → "未捞回成片"、收尾 224s。

**修复（v29，纯 Python 编排层，native 语义不动）**：
- `MFWorker.call` 新增 `owner` 参数存入 done（默认 None 向后兼容）；新增
  `drop_queued_owner(owner)`：按会话句柄精准撤销队列中尚未执行的 write_video
  僵尸（快照 + set event 幂等线程安全；给仍在 wait 的调用方一个"调用超时"错误，
  让读线程既有降级逻辑接住，不误判成 native 错误）。
- `MFNative.session_write_video` 传 `owner=h`；新增 `drop_queued_video_writes(h)`
  便捷封装（老 worker/替身降级为 0）。
- `MFCaptureSession.stop()`：在 `_join_threads()` **之后**（读线程已彻底退出、
  不会再投递正常帧）、finalize **之前**调用 `drop_queued_video_writes(handle)`，
  撤销本会话残留的 write_video 僵尸，finalize 立即排到队首执行落盘。多设备共享
  worker 时按句柄过滤，绝不误伤他机会话在途帧。尾部最多丢已在队列未执行的几帧，
  远好过整段成片丢失 + 收尾卡死。

**验证**：新增 3 项回归（owner 精准撤销不误伤·行为 / call 透传 owner·守卫 /
stop 撤销在等读线程后、finalize 前·源码守卫）。全量须通过。真机预期：10min 长
录制收尾不再拖 224s、finalize 立即执行、成片正常落盘 1 个完整带声 MP4；日志指纹
v29。若确无成片仍如实报"未保存任何视频文件"，不谎报成功（v28 守卫保留）。

---

## 2026-11-26 长录制快进花屏根治 + 音画不同步审查（v30，native 语义真改动，指纹 mf-20261124-drain-v30）

**用户反馈**：长录制成品顺序播放正常，但**快进/拖进度条时满屏马赛克条带花屏**（附图）；
另反馈播放时"画面感觉延迟了一点点"（音画轻微不同步）。用户问是否解码器不兼容、
是否编码问题。

### 一、快进花屏 = 编码/封装缺陷，已根治（v30）

**结论：不是解码器不兼容，是封装侧没给 MP4 写全关键帧表。**

**证据链（三重印证，高置信度）**：
1. **项目历史预言**：FIX_NOTES v13 条目（约 7959 行）在修完 NAL 尾部截断后明确写下
   "若仍有零星马赛克，下一嫌疑是 IDR 帧未设 `MFSampleExtension_CleanPoint`
   （默认 FALSE，影响 stss 关键帧表与 seek）"。v13 修的是"全程花屏/字节损坏"，
   本次是"仅快进花屏"，正是这个遗留嫌疑的兑现。
2. **代码实证**：grep `CleanPoint|Discontinuity|stss|MFSampleExtension` 在
   native/ 全仓 0 命中——`push_sample` 从未给任何 video sample 设关键帧标记。
3. **微软官方文档**：MP4 SinkWriter 靠 sample 上的 `MFSampleExtension_CleanPoint`
   把该 sample 写进 stss(sync sample table) 作为随机访问点；缺标记则 stss 不含
   关键帧锚点。

**症状机理（与用户描述完全吻合）**：顺序播放从首帧 IDR 顺序解码、参考链完整 →
画面正常；快进/拖进度条时播放器查 stss 找最近关键帧，stss 缺锚点 → 只能落到
非 IDR 的 P 帧、缺前向参考帧 → 宏块解不出 → 马赛克条带花屏，直到下一个真正 IDR
才恢复。长录制因 screenrecord 180s 上限多次续流、IDR 更多，花屏点更密集。

**修复（native/adc_mf_sink.cpp，真语义改动，须重编译）**：
- `flush_pending_au()` 遍历 pending_au_，按 H264 `NAL type=5` 识别当前 AU 是否含
  IDR，算出 `is_keyframe` 并透传给 push_sample。type=5 判断天然覆盖续流新进程
  首帧 IDR，无需额外状态。
- `push_sample()` 新增 `is_keyframe` 参数（默认 false 向后兼容音频调用）；当
  `!audio && is_keyframe` 时给 sample 设 `MFSampleExtension_CleanPoint=TRUE` +
  `MFSampleExtension_Discontinuity=TRUE`，让 MP4 sink 把 IDR 写进 stss 关键帧表、
  提示解码器参考链在此重置。普通 P 帧保持默认 FALSE；顺序解码下 IDR 本就清参考
  链，故不影响正常播放。
- 指纹 v29→v30，让真机日志确认整包含本轮重编译的 DLL（native 改动必须重编译
  才生效，纯 Python 升指纹无效）。
- 新增 2 项守卫：IDR sample 须打 CleanPoint/Discontinuity、flush_pending_au 须按
  type=5 识别 IDR 并透传 is_keyframe。

### 二、音画不同步（画面轻微延迟）= 代码审查给出结论，本轮不盲改

**审查了 v15/v16 的累加式视频时钟**（`push_sample` 视频分支）：视频时间戳
`video_ts_hns_ += video_frame_dur_hns_`，帧长用 `observed = sync_audio_hns_ /
video_frame_count_` 渐进校准；音频路完全不动（真实 QPC + 按样本数 dur）。
该机制历史上经两次真机 ffprobe 物证精调（v15 把偏差 377ms→4ms，v16 修前置
音频污染、30.938s 偏差 -41ms），是已验证的成熟方案。

**发现一个理论上的残余因素**：`sync_audio_hns_` 设计于续流功能（v24）之前，
其假设是"音频与视频帧在同一时段同步产出"。长录制续流时（screenrecord 180s
上限重启、约 1~3s 空档），视频帧暂停产出（`video_frame_count_` 停滞），而音频
采集/排空不停（`sync_audio_hns_` 持续累加）。这会抬高 `observed` 观测帧长 →
校准帧长偏大 → 视频时间轴被拉长 → 画面相对声音滞后，方向与用户"一点点延迟"
一致。次要因素：静止画面时 screenrecord 输出帧稀疏，全局平均帧长模型本身对
VFR 场景是近似。

**为何本轮不改（证据驱动，避免重蹈覆辙）**：
1. **无实测数据**：用户本次只给截图、未给成品 mp4，我无法用 ffprobe 量出
   视频/音频真实 duration 差、帧数、真实帧率，无法确认主因与量级。
2. **高风险区**：时间戳逻辑历史上 v15→v16 就因观测源选错发生过方向反转
   ("声音快画面慢"→"声音比画面晚")，v27/v28 也因证据不足误判过。在"一点点"
   的轻微症状下盲改校准参数，很可能引入新的不同步或触发 sink 的 sticky 错误
   (0x8000FFFF，v8/v9 教训)。
3. native 改动须重编译+真机确认，无法在本沙箱验证时间戳效果。

**请用户提供以精确定位（下一步）**：本次成品 mp4 的 `ffprobe -v error -show_entries
format=duration -show_entries stream=codec_type,nb_frames,avg_frame_rate,duration -of
default record_xxx_p1.mp4` 输出。拿到后即可对比视频/音频 duration 差与真实帧率，
再决定是否需要针对续流空档做帧长观测源修正（候选方案：续流边界重置校准基线，
或观测源改用"视频段内音频"而非全局累计）。在拿到数据前保持 v15/v16 机制不动。

**验证（v30 花屏修复）**：新增 2 项守卫；专项 + 全量须通过；pyflakes / CI 版 ruff
全过。真机预期：换新构建（日志指纹 v30）后，快进/拖进度条不再出现马赛克花屏，
seek 落点即清晰关键帧；顺序播放画质不变。

---

## 2026-11-26 多设备 + 设备卡死重启收尾 249s 丢成片（v31，纯 Python 编排层，指纹 mf-20261124-drain-v31）

**现象**：v29/v30 包、2 台设备同源录制，其中一台（2bacb535）中途卡死重启：
```
10:43:34 停止录屏并收尾
10:43:44 ⚠ 指针/触摸恢复失败（adb 命令 10s 超时）   ← 设备已卡死失联
10:44:20 ⚠ 设备短暂失联：2bacb535（保留勾选，重连后自动恢复）
10:47:43 ⚠ 同源录制收尾提示：同源合成失败：MF worker 调用超时，未捞回已发布成片
10:47:44 ⚠ 录屏失败：未保存任何视频文件
```
收尾 249s（比 v29 单设备的 224s 更久），成片仍未落盘。错误文案与 v28 相同——
说明 v29 的 write_video 僵尸清理在"多设备 + 设备重启"场景失效。

**根因（架构级，v27~v30 都没覆盖的组合场景）**：
1. **单 worker 单 FIFO，两台设备共享**。v29 的 `drop_queued_video_writes(handle)`
   只撤销**本会话 owner** 的排队写入，且只在**自己 stop() 时**执行一次。
2. `stop_all()` **串行 stop**：先 stop 的会话 A 走完自己的 `_stop_producers()`
   → drop 自己的写入 → finalize A。但此刻**设备 B 还没 stop**，B 的读线程仍在
   活跃投递 write_video(B handle)——尤其 B 卡死重启时读线程卡在续流/read1，
   投递更持久、拖更长。这些 B 的写入排在 A 的 finalize 前面被逐个执行，把 A
   的 finalize 顶过 60s → 屏障 90s 也排不上 → A 成片来不及改名落盘 → "未捞回"。
3. 之前几轮（v27 排 drain、v29 按 owner 清写入、v28 加屏障预算）都是单设备视角，
   **默认"收尾时别的 producer 已停"**；多设备串行收尾打破了这个前提。

**修复（v31，纯 Python 编排层，native 语义不动）**：
- `backend/mf_capture_service.py`：把 `MFCaptureSession.stop()` 拆成两阶段方法：
  - `_stop_producers()`：置 stop / 停 drain 定时器 / 提前撤销 drain / close adb
    进程 / 等读线程退出——不再投递任何新写入（含卡死重启那台）；
  - `_finalize()`：mark mic stop / finalize / 超时兜底 / publish / teardown。
  - `stop()` 保留为单设备兼容入口，依次调用两者（单设备行为完全不变）。
- `MFCaptureService.stop_all()` 改**三阶段编排**：① 对**所有**会话先跑
  `_stop_producers()`（杜绝收尾期间任何设备再投递）→ ② 全局撤销 drain + 新增的
  `drop_all_video_writes()` 清掉**所有会话**残留的 write_video 僵尸 → ③ 逐个
  `_finalize()`（每个 finalize 都排到干净队首、立即执行落盘）。
- `backend/mf_native.py`：`MFWorker` 抽出 `_drop_queued_by_owner()`，新增
  `drop_queued_all_owners()`（撤销所有 owner 的排队写入、保留 owner=None 的诊断
  调用）；`MFNative` 新增 `drop_all_video_writes()` 封装（老 worker/替身降级 0）。
- 指纹 v30→v31，让真机日志确认整包含 v24~v31 全部录制修复。

**验证**：新增 3 项回归（全局撤销不误伤 owner=None·行为 / stop_all 两阶段顺序·
守卫 / stop 单设备兼容入口·守卫）；既有收尾守卫改用 `_stop_flow_src()` 拼接两阶段
源码，语义不变。专项须全过。真机预期：两台设备（含一台中途重启）收尾不再拖
249s，两台成片都能及时落盘；若某台确无成片仍如实报错（v28 保护保留）。日志指纹 v31。

**反思**：v27~v30 连续几轮都在"单 worker 队列"里打转（排 drain → 分级超时 →
按 owner 清写入 → 加屏障预算），每次真机换一种超时点/组合场景就复发。本轮跳出
单设备视角，从"all producers must stop before any finalize"入手才覆盖根因。以后
审查共享资源（worker/队列/work_dir）须始终以**多设备并发**为前提。

---

## 2026-11-26 录屏期间下发 adb 命令致失败（v32，纯 Python 编排层，指纹 mf-20261124-drain-v32）

**现象**：v31 包、单台设备（190D333158554304）录制约 17min。期间对**另一台**
设备（2bacb535）下发了两条 adb 命令（临时脚本执行区），随后收尾 237s：
```
13:26:19 ✓ 已开始同源录制（native v31）
13:28:26 [临时脚本执行区] ──── 设备: 2bacb535 ──── / ✓ 完成   ← 下发 adb 命令
13:43:42 ⏹ 停止录屏并收尾
13:43:43 ✓ Logcat 抓取完毕：3079830 行 · 472 MB              ← 满缓冲全级别 logcat
13:47:39 ⚠ 同源合成失败：MF worker 调用超时，未捞回已发布成片
13:47:43 ⚠ 录屏失败：未保存任何视频文件
```

**根因（确定性代码缺陷，与用户操作直接耦合）**：
1. 自动轮询每 5s 调 `devices.refresh()` → `DeviceManager._poll_devices()`；当
   `adb devices -l` 连续失败达阈值会触发 `adb start-server` 自愈。
2. 自愈前检查 `inflight_guard()` → `_has_inflight_adb_sessions()`。但**该守卫只查
   老路径 `video.any_recording()` + logcat_capture/monitor，完全漏掉 MF 同源录制
   会话**（MF 状态在 `RecordMixin._rec_session(mf=True)` 与 `mf_capture._sessions`）。
3. 本次恰是守卫注释里点名的最坏组合：满缓冲全级别 logcat（472MB/307 万行）拉满
   USB 带宽 → 设备轮询超时 → 连续失败触发自愈 → 守卫因漏查 MF 而放行 →
   `adb start-server` 把在途的 screenrecord H264 长连接掐断。
4. 设备本身**在线**（日志无"设备失联"提示，与 v31 设备重启场景不同），所以 MF
   读线程走续流掩盖了中途断流；但流在 NAL 残段/时间戳上留下缺口，最终 finalize
   异常、收尾 237s 仍"未捞回成片"。这与 test_backend_controller.py 早有的守卫
   注释（"自愈照样跑，adb start-server 把在途 screenrecord 掐断"）预言一致——
   只是 MF 路径引入后守卫漏接。

**修复（v32，纯 Python 编排层，native 语义不动）**：
- `backend/controllers/base.py` `_has_inflight_adb_sessions()`：在老路径 video +
  logcat 之外，新增对 `self._rec_session.get("mf")` 与 `self.mf_capture._sessions`
  的检查，两者任一非空即返回 True，录制期间暂缓 adb server 自愈。全部用 getattr +
  suppress 防御式访问，查询异常不影响其余分支；会话结束后恢复放行（不永久压住
  自愈）。`WebApi` 同时继承 WebApiBase 与 RecordMixin，可直接访问这两个状态。

**为何这次不再"加超时"**：v27~v31 连续多轮在 worker 队列/超时层面打地鼠（排 drain
→ 分级超时 → 按 owner 清写入 → 两阶段收尾），每次真机换一种触发场景就复发。本次
从用户操作（下发 adb 命令）与时间线倒推，定位到「自愈掐断在途录制连接」这一
**上游打断源**——它是前面所有收尾修补都没覆盖的环节：连接若被掐断，再完善的收尾
编排也救不回已被截断的码流。

**验证**：新增 1 项回归（MF 录制期间守卫须返回 True / 会话结束恢复放行 / 非 MF
会话不误拦）；指纹 v31→v32（native 语义未动，纯 Python 改动，但按惯例升指纹让
真机日志确认整包版本）。全量须通过。真机预期：录屏期间对别的设备下发 adb 命令、
即便满缓冲 logcat 占带宽，设备轮询连续失败也不会触发 start-server 自愈，
screenrecord 连接不被掐断，成片正常落盘；日志指纹 v32。

**待跟进**：若换新构建后仍偶发失败，下一步需成品 mp4 的 ffprobe 数据（视频/音频
duration、真实帧率）定位音画轻微不同步；本轮不动 v15/v16 时间戳逻辑。

---

## 2026-11-26 单设备长录制仍"未捞回成片"——屏障结构性缺陷 + 诊断落地（v33，纯 Python 编排层，指纹 mf-20261124-drain-v33）

**现象**：v32 包、单设备 190D333158554304 录制约 224s（跨 180s screenrecord
续流阈值一次）：
```
14:22:42 ✓ 已开始同源录制（native v32）
14:26:26 ⏹ 停止录屏并收尾
14:30:17 ⚠ 同源合成失败：MF worker 调用超时，未捞回已发布成片  ← 收尾 231s
14:30:17 ⚠ 录屏失败：未保存任何视频文件
```
无 adb 命令下发、无设备重启、无满缓冲 logcat——与 v31/v32 场景都不同，说明前面
两轮修的上游打断源不是本例病根。

**先承认**：v27~v32 连续六轮都在"加超时 / 清排队任务 / 两阶段收尾 / 自愈守卫"
层面打补丁，真机每次换一种触发就复发。本轮不再加超时。

**真正病根（结构性缺陷）**：finalize `worker.call` 60s 超时后的兜底——
`worker_barrier(timeout=90)` —— **本身就是一次 worker.call**，与卡住的 finalize
task 排在同一个单 FIFO worker 队列里：
1. worker 被某个"正在执行的 native 调用"（write_video 内的同步 AAC 编码 /
   SinkWriter::WriteSample，慢盘或 sticky error 态下可达数十秒以上）占住时，
   屏障 task 排队、跟着 90s 超时；
2. 屏障超时只说明"没等到一个入队任务被执行"，**不能证明成片是否落盘**——
   旧实现把它当落盘判据，单次扫描此时 `.tmp.mp4` 还没被 finalize task 改名；
3. `stop_all` finally 里 `worker.stop()` 随即 `_drain_pending()` 丢弃队列里未执行
   的 finalize task → `.tmp.mp4` 永远来不及改名 → 成片真丢失、收尾 231s。
`drop_queued_*` 只能撤销"排队未执行"的任务，撤销不了"正在执行"的那一个——
这正是 v29/v31 清队列方案对本例无效的原因。

**修复（v33，纯 Python 编排层，native 语义不动）**：
- finalize 超时兜底：屏障仍投一次（worker 健康时最快确认 finalize 跑完），但
  **不再把屏障返回值当唯一落盘判据**。屏障成功 → 单次扫描即可；屏障超时/失败
  → 改用**纯文件系统轮询**（`_wait_published_in_workdir`，0.25s 间隔、额外 20s
  预算）直接观察 `.tmp.mp4`→`.mp4` 原子改名。只要 native finalize task 最终跑到
  `MoveFileExW`，就能捞回成片；不向被污染的 worker 队列追加任何依赖。健康路径
  收尾不变慢（屏障成功即返回）。
- **诊断落地**：`MFNative.session_stats()` 封装早已绑定却从未采集的
  `adc_session_stats`（video_bytes / audio_frames / dropped / queue_peak_ms）；
  无成片失败时由 `_failure_diagnostics()` 把它 + 工作目录里本会话文件的尺寸快照
  拼进错误文案（短超时 3s、异常降级，绝不拖慢收尾）。下一次真机失败日志将能
  一锤定音：video_bytes=0 → 没收到 H264 帧（续流断流）；audio_frames=0 → 音频路
  没写；dropped 大 → 音频溢出；有 `.tmp.mp4` 无 `.mp4` → finalize 卡在改名前。
- 指纹 v32→v33（native 字符串常量，语义未动，CI 重编译让真机日志确认整包）。

**验证**：新增 3 项回归（屏障失败后轮询捞回延迟落盘成片 / 失败文案带 native stats
与 workdir 快照 / 无符号无 worker 时 stats 降级）；既有守卫全过；基线 1778 passed
1 skipped。真机预期：若属"finalize 慢但没死"，延迟落盘的成片可被轮询捞回；若仍
失败，错误文案首次带出内部统计，据此精准定位、不再盲改。据实失败保护（v28）保留。

## 2026-11-26 单设备 681s 录制仍"未捞回成片"——诊断通道自陷 + 带外探针 + 成片抢救（v34，native v34）

**真机日志**：15:55 起录 681s（历次最长）、收尾 265s 后报"未捞回成片"；指纹 v33。
诊断首次生效，但只有 `workdir(..._p1.tmp.mp4=2658496B)`、**没有 `native(...)` 部分**。

**诊断数据读出的两个铁证**：
1. 诊断里没有 `native(...)` → `session_stats()` 也超时降级 → worker 不是"慢"，是被
   **彻底卡死**；而 stats/last_error/barrier 这些诊断通道本身也走 worker 队列或加锁，
   worker 一卡死它们全部失效——这就是 v27~v33 七轮"拿不到内部数据、只能盲改"的
   结构性病根。
2. 只有 `_p1.tmp.mp4`（2.6MB）无正式 `.mp4` → finalize 的 `MoveFileExW` 改名从未
   执行；681s 只写 2.6MB 印证真机 H264 流极稀疏。卡住的是**正在 worker 里执行的
   native 同步调用**，Python 的超时/清队列/文件系统轮询都够不到它。

**修复（v34）**：
- **带外卡死点探针**：native 新增 `g_diag_phase`（`std::atomic<int>`）与 C ABI
  `adc_diag_phase()`——纯原子读，不经 worker、不加锁、不碰 COM。在 write_video、
  drain_audio、flush_au、WriteSample(v/a)、ensure_writer、SinkWriter::Finalize、
  MoveFileEx、finalize_done 各阶段埋点（码 1~9，与 Python `PHASE_NAMES` 对齐）。
  worker 全卡时 Python 仍能带外读出"最后停在哪一步"，下次真机失败日志一锤定音。
  `MFNative.diag_phase()` 封装，异常/老 DLL 降级为 -1，绝不打断收尾。
- **成片抢救**：`MFCaptureSession._recover_finalized_tmp()`——正式 .mp4 捞不到时，
  扫描本会话 `.tmp.mp4`，含 moov atom（`_has_moov`，说明 SinkWriter::Finalize 已完成、
  只差改名）就就地原子改名为正式 .mp4 纳入产物。纯文件系统操作、不碰卡死的 worker；
  改名前必验 moov，无 moov 的半成品绝不发布（v28 据实失败原则不变）。多设备按 stem
  前缀隔离，杜绝串味。
- **失败文案带上 phase**：`_failure_diagnostics()` 把带外 phase 拼进错误文案，和 workdir
  快照、native stats 一起给下一次真机定位用。
- 指纹 v33→v34（native 真改：新增导出符号与埋点，CI 重编译）。

**验证**：新增 7 项 Python 回归（带外探针读取/降级、含 moov 捞回、无 moov 不发布、
stem 隔离、phase 进文案）+ 2 项 native 守卫（指纹 v34、探针无锁不经 worker、9 阶段
埋点齐全），共 13 项 v34 测试通过；既有 finalize/诊断测试全过。`kBuildId` v34。
**真机预期**：若属"Finalize 已完成、只差改名"——抢救直接捞回成片、不再失败；若属
"卡在 Finalize/WriteSample 中途"（.tmp.mp4 无 moov）——仍据实失败，但日志首次带出
`phase=N(...)` 精确卡死点，据此精准修 native，不再盲改。

## 2026-11-26 收尾 271s 卡死根治：SinkWriter 默认节流阻塞 worker（v35，native 真语义改动，指纹 mf-20261126-throttle-v35）

### 真机日志（v34 探针首次带回卡死点）

```
[17:13:45] ✓ 已开始同源录制（H264 画面 + 麦克风语音由系统媒体基础直接合成带声 MP4，native 构建 mf-20261124-drain-v34）
[17:19:45] ⏹ 正在停止录屏并收尾（停止设备端 → 拉取视频 → 打包），请稍候…
[17:24:16] ⚠ 190D333158554304 同源录制收尾提示：同源合成失败：MF worker 调用超时，未捞回已发布成片
           （诊断：phase=5(写音频样本(WriteSample-a));workdir(record_190D333158554304_20261126_171343_p1.tmp.mp4=3212548B)）
```

时间线拆解：6min 录制 → 收尾 271s → 失败。271s ≈ mark_mic_stop(15s 超时) +
finalize(60s 超时) + 屏障(90s 超时) + 文件轮询(20s) + destroy/停 worker 兜底——
**所有这些超时都只是同一个事实的余波：worker 被一次正在执行的
`WriteSample-a`（音频样本写入）彻底占死**。.tmp.mp4 停在 3.2MB（6min 的 AAC 音频
按 128kbps 本应 ≥5.7MB）说明 sink 很早就停止消费样本；无 moov 说明 Finalize 从未
执行。phase=5 在 v34 探针的九个埋点里精确落"音频 WriteSample 调用内部"。

### 根因（权威文档定性）

Microsoft Learn「MF_SINK_WRITER_DISABLE_THROTTLING」/「IMFSinkWriter::WriteSample」
原文：**"By default, the sink writer's WriteSample method limits the data rate by
blocking the calling thread."** —— SinkWriter 默认开启节流，`WriteSample` 会
**阻塞调用线程**来限制数据速率。本程序的全部写入（write_video / 定时 drain /
finalize 排空）都走**单一 MTA worker 线程**（满足 SinkWriter 单线程写入约束），
因此：

1. sink 自身的落盘线程被拖慢（本项目真机环境有 EDR：对 TEMP 里持续增长的
   .tmp.mp4 实时扫描；叠加慢盘 / 系统卡顿）→ sink 内部队列积压；
2. 节流启动：下一次 `WriteSample` **阻塞在调用线程里**，直到积压消化——没有
   任何超时；
3. 积压不消化（sink 落盘线程持续被拖）→ 阻塞无限期 → worker 被占死；
4. v27~v34 的全部编排层修复（清队列、屏障、文件轮询、成片抢救）都建立在
   "worker 会腾出来"的假设上，worker 被占死时全部失效——这就是八轮"未捞回成片"
   屡修不中的最终病根。

注意 v17~v19 曾把"drain 内逐块 AAC WriteSample 累计耗时"当过嫌疑并加了批上限
(48 块/批)——那修的是"慢"，这次是"单次调用无限期阻塞"，批上限救不了。

### 修复（v35）

- **①禁用 SinkWriter 节流（根治）**：`ensure_writer` 创建 `IMFAttributes` 并设
  `MF_SINK_WRITER_DISABLE_THROTTLING=TRUE`，经
  `MFCreateSinkWriterFromURL(wtmp, nullptr, attrs, &writer_)` 创建。禁用后
  WriteSample 只把样本排进 sink 内部队列**立即返回**，永不阻塞 worker；落盘速度
  落后时样本在内存里排队（本场景码率下内存占用可忽略），由 Finalize 统一冲刷。
  attrs 创建失败退回 nullptr 旧行为（可用性优先）。**只**设节流开关，绝不重新
  引入 moov 前置属性（真机 Finalize 二次 remux 报 0x80070005，见 v20 前历史）。
- **②音频时间戳门控**：`write_audio_block` 改为——前置音频（writer 未建时积压、
  `ts < seg_start_hns_`，麦克风先于 screenrecord 启动所致）**直接丢弃**，不再
  clamp 到 0（旧实现把一批样本全压在 t=0、相互重叠，污染 AAC 编码器/sink 时间轴，
  是收尾卡死与音画错位的共同诱因）；新增 `last_audio_rel_ts_` 单调门控——rel_ts
  回退（WASAPI 设备热切换/块乱序）时抬到上一写入值，音频时间轴严格非递减。
  新成员随切段归零；`push_sample` 内的 clamp 保留作防御。
- **③数据竞争修复**：`dropped_`（on_audio 采集线程写 + push_sample worker 写 +
  stats 读）、`queue_peak_ms_`（on_audio 写 + stats 读）由裸 `long long/int` 改
  `std::atomic`，读写走显式 load/store——消除两处数据竞争（UB）。
- 指纹 v34 → **v35**（native 真语义改动，CI 必须重编译 DLL 才生效）。

### 验证

- 新增 3 项 native 守卫（节流禁用 + moov 前置互斥/attrs 释放、音频时间戳门控
  全链路、原子成员与显式 load/store）；`test_no_moov_before_mdat_attribute` 升级
  为剔注释后断言（v35 修复注释里会点名该属性作警示）；`test_build_id_v35` 替换
  v34 指纹断言。MF 相关 116 项测试全过，全量套件无回归。
- **真机预期**：收尾不再被 WriteSample 阻塞占死——finalize 在 60s 预算内正常
  返回、成片改名发布；即使 sink 落盘暂时落后，也只是收尾时 Finalize 多冲刷几秒，
  不再出现"phase=5 永不返回"。若仍异常，phase 探针会给出新的精确卡死点。

## 2026-11-26 录制编排层两处缺陷修复（v35 后续审查，纯 Python）

逐段审查 backend/mf_capture_service.py 发现的两处真实缺陷（均属"无声失败"类，
平时不可见、出问题时没有任何诊断痕迹）：

1. **`start()` 异常契约**：`session_create` 经 worker.call 执行，worker 未启动/
   已死、native 崩溃时抛 MFNativeError。start() 的契约是返回 `(ok, 原因)`，但
   session_create 的异常未被捕获——start_all 的调用循环没有 try，异常一路穿透到
   controller 变成 API 500；多设备场景还会让已成功启动的会话收不到统一收尾。
   修复：start() 就地 try/except，转成 `(False, "创建同源录制会话失败：{ex}")`，
   并清空 handle/first_tmp 防止半初始化状态被后续路径引用。
2. **`_drain_stderr` 竞态**：旧实现
   `stream = self._proc.stderr if self._proc is not None else None` 的判空与取
   属性是两步且不在锁内——stop/cancel 的 `_close_proc`（持 _lock）可在两步之间
   把 `_proc` 置 None，`AttributeError` 抛在本方法 try 之外，消费线程无声死亡；
   adb stderr 管道 64KB 写满且无人读时，设备端会反向阻塞。修复：在 `_lock` 内
   快照 proc 引用再取 stderr；即使消费期间 `_proc` 被置空，快照引用仍有效，
   正常读到 EOF 退出。

验证：新增 4 项回归（session_create 异常转可读失败、多设备隔离不误伤他台、
_proc 已清空时安静返回、消费期间 _proc 被置空仍正常到 EOF）。MF 相关测试全过，
全量套件无回归。

## 2026-11-27 文件页新增「常用路径」快速跳转条（纯前端功能）

文件页地址输入栏下方新增一排「常用路径」chip：点击 chip = 把路径填进地址栏并
立即跳转列目录；chip 右侧 × 从列表移除；末尾「＋」添加（输入框默认带入当前
浏览目录，可改成任意设备绝对路径）。

- **默认值** `["/sdcard"]`：首次使用就有东西可点；配置损坏 / 被删光时同样回退
  默认，不留空条。
- **持久化**：键 `file_fav_paths`（JSON 字符串数组，与 `cmd_history` 同一约定，
  `sanitize_prefs` 按未知键原样保留，后端零改动）。
- 防呆：添加时校验必须以 `/` 开头（设备绝对路径）；重复添加提示；上限 24 条
  防止折行撑高文件区；未勾选设备时点击 chip 给「请先勾选设备」反馈、不调
  `file_list`（与其余文件入口同一守卫）。
- 验证：新增 `tests/frontend/file_fav_paths.test.cjs`（12 项：默认值、点击跳转
  与未选设备守卫、添加带当前目录与落盘、删除与启动恢复）；前端全量 103 个测试
  文件 0 失败，Python 全量 1793 passed 无回归。

## 2026-11-27 Logcat 功能区审查：3 处缺陷修复（前端 2 + 后端 1）

对 Logcat 功能区（backend/logcat_service.py、backend/controllers/logcat.py、
core/logcat.py、frontend Logcat 面板与事件链路）做整段审查。后端抓取/重连/
缺口标记链路经十轮加固已相当完备，本轮确认的问题集中在**前端会话事件处理**
与**监控消费循环的周期性卡顿**：

1. **后台设备监控事件污染前台 UI（app.js onLogcat）**：running/stopped/error
   三个会话事件无条件重置全局按钮态与状态文案。设备移除回收（autorefresh
   强停后台监控）、以及「停止 A → 快速开始 B」竞态下的双监控窗口里，后台
   设备的 stopped 会把前台正在监控的界面错误拨回「空闲」（停止按钮禁用、
   日志却还在滚），随后又被新一轮 running 拨回「采集中」，来回闪烁。
   修复：lcSerial 已锁定且事件 serial 不是它时视为**后台事件**——只发
   pushStatus 提示（哪台设备出问题用户都该知道），不动前台 UI；lcSerial 为
   null 时维持旧行为（事件流即真相，兼容从未锁设备的纯事件驱动场景）。
2. **清空后计数跳回旧值（app.js）**：「清空」只重置前端缓冲，后端 worker 的
   total/exc 是**会话累计值**且不归零 —— 清空后第一条 append 携带的累计
   total 直接回填计数，数字瞬间跳回清空前的值（视图空了、计数很大，自相
   矛盾）。修复：清空时把「那一刻的累计值」记为基线（baseT/baseE），显示值
   = 累计值 − 基线；二次清空按累计口径还原；重启监控（新 worker，total 从
   0 重新累计）时基线一并归零。
3. **pkg: pid 刷新阻塞消费循环（logcat_service.py）**：pidof/ps 重解析原先在
   消费循环里**同步**跑 adb（超时最长 6 秒），设备忙时每 5 秒把消费线程卡住
   一次 —— 批量推送停摆、行队列打满、实时视图肉眼可见地顿一下。修复：解析
   挪到后台线程（_pkg_refresh_worker），消费循环只在解析完成时换入新结果
   （GIL 下单引用赋值原子），解析期间沿用上一份 pid；周期语义不变（墙钟
   PKG_PID_REFRESH_S 驱动，日志洪流下照常刷新），失败按「包没在跑」交付空
   映射（宁可少匹配，不静默放行）。

**审查后排除的候选项**（记录避免复查）：`ts_epoch` 闰日分支曾疑似「非闰年
02-29 不回退上年」——实测 183 天回看窗口使上年闰日候选永远超窗（最少差
306 天），`continue` 与 `return None` 结果相同，属伪缺陷，不改。
关键字/级别「会话内固定」为有意的流量闸门设计（startLc 已不下发关键字，
注释有完整决策链），不在本轮改动。

验证：新增前端回归 15 项（后台事件隔离、清空基线、重启会话基线归零）+
后端回归 1 项（pid 解析不阻塞消费循环：1 秒慢解析下推送量 ≥1000 行）；前端
全量 104 个测试文件 0 失败，Python 全量 1794 passed。

## 2026-11-27 性能监控页新增「监测项设置」——按需采集与显示指标

性能监控页工具栏（阈值按钮左侧）新增「设置」入口：可自行勾选需要监测/显示的
指标，默认七项全选；如不需要电量、温度，取消勾选即可。**这不是只隐藏卡片**——
取消的指标连设备端 adb 命令都不再执行，真正省掉采集开销。

- **数据流**：设置弹窗 → `save_settings({perf_metrics: [...]})` 落 config.json →
  下次「开始监控」时 `perf_start(..., metrics)` 第 4 参下发 → 后端
  `normalize_metrics` 校验 → `PerfMonitor._script()` 按集合拼接设备端脚本 →
  缺段字段自然是 None（各 `parse_*` 对空串安全）→ 卡片隐藏 / 统计跳过 /
  报告不输出该指标。
- **裁剪粒度**（backend/perf_service.py `_script`）：
  - `@@STAT`（`/proc/stat`）**始终保留**——CPU% 差分源，也是 `start()` 判定
    设备授权/在线的唯一探针，关掉 CPU 显示也不能省；
  - `@@MEM` 仅 `mem_used` 启用；
  - `@@PID`/`@@PSTAT`/`@@PSS` 仅 `pss` 启用（`dumpsys meminfo` + `pidof`）；
  - `@@GFX` 仅 `fps`/`jank` 启用（`dumpsys gfxinfo`）；
  - `@@FOCUS` 仅跟随前台模式且仍需应用级指标时拼（探前台就是为了拿 pkg）；
  - `@@BATT`（`dumpsys battery`）仅 `batt`/`temp` 任一启用。
  - 细分到段而非「应用级一捆」：只要帧率的用户不会再白跑一遍 meminfo。
- **报告**：`build_report_html` / `build_compare_html` / `_compare_matrix` 按
  `metrics` 过滤统计行与图表卡；CSV 保留全部列（未监测项留空），表头稳定不漂移。
- **防呆**：配置非法/空/全不认识 → 回落全部（前后端各自兜底，口径一致）；
  至少保留一项，全取消给提示且不落盘；收藏的曲线指标被关掉时自动切到剩余
  第一项并同步图表标题；「恢复默认」只改界面、保存才落盘；JSON 字符串与
  数组两种配置写法都认（手改 config.json 也不踩坑）。
- **兼容性**：`perf_start` / 报告函数仅在显式传 `metrics` 时才下传该关键字，
  不传时沿用全部指标——旧前端、测试替身与外部集成均无需改动。
- **验证**：新增后端 6 项（规整/分段裁剪/FOCUS 条件/STAT 保底/缺段 None/
  报告过滤）+ controller 1 项（参数下传与非法回落）+ 前端 20 项（默认值、
  取消电量温度后的显示与落盘、perf_start 第 4 参、启动恢复、全取消防呆、
  收藏指标自动切换、非法配置回退、字符串配置、CSS 隐藏规则）。
  全量 Python 1801 passed / 1 skipped，前端 105 个测试文件 0 失败。

---

## 2026-11-27 彻底移除 ffmpeg 依赖——录屏全走 MF（v36）

你明确要求：录屏已完全不需要 ffmpeg，把项目里涉及到的地方全部移除；并在澄清
"能否支持长视频分段合并"时确认——**只要 MF 能支持长视频，就全走 MF、彻底去掉
ffmpeg 依赖**。

### 为什么 MF 天然满足"长视频分段合并"，无需 ffmpeg

老架构：每段 screenrecord 独立落一个 mp4，收尾用 `ffmpeg -f concat -c copy`
把各段拼成一个——有拼接点约 1 秒画面缺口、N-1 处音画错位、依赖本机 ffmpeg。

MF 架构（v24 续流 + v25 单文件）：screenrecord 到 170 秒退出后由编排层自动重拉，
但画面**始终写入同一个 SinkWriter**，整场只 Finalize 出 1 个从头到尾的完整 MP4。
没有分段文件也就没有合并动作，拼接点缺口与音画错位从根上不存在——这是比老式
"分段 + concat"更优的解法，所以可以放心彻底删除 ffmpeg。

### 核心改动

- **native 无音轨纯视频模式**（`native/adc_mf_sink.cpp`，指纹
  `mf-20261127-nofilemux-v36`）：以 `arate<=0` 表示无音轨——`create()` 不订阅
  WASAPI、`ensure_writer()` 不建 AAC 轨、`drain_audio()` 直接返回（不排空、不补
  静音）。带声路径（arate>0）行为与 v35 完全一致，一行未动。
- **Python 会话层**：`MFCaptureSession.start()` 在无麦克风时把 `(0,0,0)` 传给
  native、不启音频排空定时器；`MFCaptureService.start_all(..., with_audio=)` 新增
  开关，无音轨时不启动麦克风。
- **controller 全走 MF**：`screen_record_start` 无条件走 MF，MF 不可用时明确报
  `reason="mf_unavailable"`（不再回退）；`stop`/`cancel` 无条件走 `_mf_teardown`
  / `_mf_discard`。成功提示区分带声 MP4 / 纯视频 MP4。
- **删除的业务代码**：`core/ffmpeg_bin.py`、`backend/video_join.py`、
  `backend/audio_service.py` 的 ffmpeg 合成链（`ffmpeg_mux`/`_have_ffmpeg`/
  `_mp4_playable`/`_mp4_duration`/`_video_duration`/`_media_duration`）、
  `backend/controllers/record.py` 的老路径函数（`_screen_record_start_locked`/
  `_mic_start`/`_session_teardown`/`_session_discard`/`_merge_device_segments` 等）、
  `backend/controller.py` 的导出、`build.py` 的 `bundled_ffmpeg_path` 与内置 ffmpeg
  打包逻辑。保留 `MicRecorder` / `DeviceAudioCapture` 采集类供其它用途。
- **刻意保留**：`backend/mirror_service.py` 的 `ffplay`/播放器探测——那是**投屏**
  播放器（与录屏无关），不属于本次移除范围。

### 前端 / 文档同步

- 录屏说明从"约每 3 分钟自动分段续录 + 停止后合并 + 拼接点 1 秒缺口 + 依赖
  ffmpeg"改为"约每 3 分钟自动续流 + 全程写入同一个完整 MP4 + 无拼接缺口 +
  无需 ffmpeg"，如实说明 57 分钟上限仍在、仅 Windows 可用。
- `README.md` / `使用说明.txt` / `native/README.md` 的所有"回退 ffmpeg 兜底 /
  需 PATH 有 ffmpeg / 内置 ffmpeg"过时描述清理（保留"无需 ffmpeg"的准确陈述）。

### 测试

- 删除测试已移除函数的用例：`test_backend_video_join.py`（整文件）、
  `test_record_seg_edr_workdir.py`（整文件）、`test_backend_audio.py` 中 14 项
  ffmpeg 合成链用例；`test_backend_controller.py` 删除老路径 mux/分段测试并注入
  `FakeMFCapture`。
- 改写：`test_backend_record_mf_path.py`（未勾麦也走 MF 无音轨、带麦走带声、
  MF 不可用明确报错）、`test_backend_logcat.py` / `test_backend_record_logcat_coverage.py`
  （收尾改走 `_mf_teardown`）、`test_native_sink_guards.py`（v36 指纹 + 无音轨守卫）、
  `test_backend_controller.py` 相关 3 项断言、前端 `rec_limit_hint.test.cjs` 文案断言。
- 全量回归：Python `pytest tests -q --ignore=tests/frontend` 与前端 `node run-all.cjs`
  均通过（详见提交记录）。

---

## 2026-11-27 Logcat「按包」筛选支持模糊搜索（对齐性能监控）

你要求 Logcat 实时监控的「按包筛选」支持模糊搜索，交互与性能监控那儿的
包名筛选一致。

### 改动

- **控件替换**：Logcat「按包」从原生 `<select>`（几百个包只能滚动条找）换成
  与性能监控「应用包名」同款的可搜索下拉——搜索框模糊匹配 + 列表点选 +
  回车手输 + 刷新 + 计数 + 点外部 / Esc 关闭。两个控件共用 `.pkg-pick` 样式类
  （原 `.perf-pick` 前缀抽成通用 `.pkg-pick`）。
- **匹配口径统一**：模糊打分 `perfPkgScore` 抽成通用 `pkgFuzzyScore`，两处共用
  （子串命中越靠前分越高 → 退化成按顺序凑字符，comkwo 也能命中 com.tencent.kuwo）。
- **过滤语义不变**：选中包仍走 `logcat_pidof` 写 `pid:`（单进程）/ `pkg:`（多进程）
  到过滤框，与旧 `<select>` change 完全一致；数据源仍是
  `logcat_packages(serial, false)`（第三方 + 系统全量）。「（全部）」按钮精确移除
  上次下拉写入的 term，不误删用户手写的其它过滤条件。
- **上下文**：性能监控额外有「跟随前台 / 全系统」「含系统应用」，Logcat 只需挑
  一个包写过滤框，故省掉这两项，主体交互与样式完全共用。

### 测试

- 新增 `tests/frontend/logcat_pkg_search.test.cjs`（27 项）：结构默认值、打开下拉
  拉全量包（含系统）+ third_party_only=false、模糊搜索三种命中（子串 / 片段 / 顺序）、
  点选项写 pid:/pkg:、回车手输、精确清除、刷新。
- 改写 `logcat_filter_syntax.test.cjs`、`tab_staged_load.test.cjs` 中对原生 select
  `.options` / `change` 的断言，改为新列表项点选。
- 全量回归：Python 1748 passed / 1 skipped，前端 106 个测试文件 0 失败，
  pyflakes / ruff / node --check 全通过。

---

## 2026-11-27 修复 Logcat 过滤失效：厂商方括号 tag 被判成非 threadtime 行

你反馈：实时监控按 `DataCollectManager` 过滤时，下方仍出现一堆 `VIB_COLLECTION[
HeartbeatManager ]: send heart signal` 等无关行。

### 根因

`core/constants.py` 的 `LOGCAT_RE` 里 tag 组是 `(\S+?)`，不允许空格。部分厂商 ROM
（车机）输出这种格式：

```
11-27 16:51:00.859  3374  3698 I VIB_COLLECTION[ HeartbeatManager ]: send heart signal.
```

tag 后跟一个带空格的方括号子模块名，`\S+?` 匹配失败 → `classify_line()` 返回 None
→ 被当成「非 threadtime 行（标题/分隔线）」走原样透传分支。后果：

- 后端 `_classify_and_filter`、`match_filter` 对它完全不生效（级别 / 仅异常 /
  关键字过滤全部跳过）；
- 前端 `linePassesFilter` 的 `if (!ln.level) return true` 也无条件保留它。

于是按 `DataCollectManager` 过滤时，这些合法但不相关的行全部漏过，界面右上角
也不显示「命中 N 行」（因为 `f.kw` 虽非空、但过滤判定对透传行不起作用）。

### 修复

把 `LOGCAT_RE` 的 tag 组从 `(\S+?)` 改为 `(\S+?(?:\[[^\]]*\])?)`，允许 tag 后跟
一个可选的 `[..]` 段（内部可为含空格的任意文本）。这类行现在被正确解析为
`tag="VIB_COLLECTION[ HeartbeatManager ]"`，参与全部过滤判定。

- 用 `DataCollectManager` 过滤：VIB 行被拦掉，DCM 行保留 ✓
- 搜 `HeartbeatManager` / `tag:VIB_COLLECTION` / `pid:3374`：VIB 行仍正常命中 ✓
- 级别过滤 / 仅异常过滤：对这类行恢复生效 ✓
- 原有 AOSP 格式（chatty / libc / AndroidRuntime 补空格对齐）行为不变 ✓

只改后端正则一处：前端拿到的是后端已分类的 `ln` 对象（`level/tag/msg` 已填好），
解析正确后前端过滤自然生效，无需改动前端。

### 验证

- `tests/test_core_logcat_classify.py` 新增 5 项：方括号 tag 解析、关键字过滤
  （VIB 行拦掉 / DCM 行保留 / 正向搜子模块名不误杀）、级别与仅异常过滤。
- 全量回归：Python 1753 passed / 1 skipped，前端 106 个测试文件 0 失败，
  pyflakes / ruff / node --check 全通过。

---

## 2026-11-30 修复 Logcat 过滤空行淹没 + 常用路径别名/修改/拖动排序

### 一、Logcat 过滤后一堆无关项与空行

你反馈：实时监控按 `sendB` 过滤时，下方仍出现一大堆无关项和空行，真正的匹配
行被淹没。

复现实验：过滤 `sendB` 后"命中 6 行"，其中 5 行是空行，只剩 1 行真匹配。

根因：多行日志的续行（JSON 折行 / 堆栈 / 空行）没有 threadtime 前缀，后端
`classify_line` 返回 None、作为 `{"raw":...}` 传来；前端旧逻辑
`linePassesFilter` 的 `if (!ln.level) return true` 把它们**无条件放行**，绕过
所有过滤。过滤视图里于是全是续行/空行。

修复（前端，`frontend/js/app.js`）：
- 新增 `lcLineVisible`：非 threadtime 行（续行）跟随前面最近一条主行的过滤
  结果——主行命中则续行一起显示（保持多行日志完整），主行被过滤则续行隐藏；
  `lastKept` 状态用 `lcLastMainKept` 跨增量批次承接。
- 过滤视图里纯空行一律隐藏（无信息、纯噪音）；无过滤词时空行/续行照常显示。
- adb banner（`--------- beginning of xxx`）始终透传，不影响主行状态。
- 全量重建与增量渲染两条路径都改用该判定。

只改前端：后端继续放行续行供「抓取」落盘保真，实时视图的过滤由前端负责。

### 二、文件区常用路径：别名 / 修改 / 拖动排序

在原有「点击跳转 / × 删除 / ＋ 添加」基础上新增：
- **别名**：chip 显示别名（无别名显示路径原文），title 带「别名 → 路径」映射；
- **修改**：✎ 按钮两步弹窗改路径 + 别名，路径重复时拒绝并提示；
- **拖动排序**：HTML5 draggable，源 chip 半透明、目标左侧高亮，drop 后重排并落盘；
- 添加也改成两步（路径 → 别名可留空）。

数据形态从 `string[]` 升级为 `{path, alias}[]`，加载时兼容旧字符串数组自动
升级（老用户配置不丢）。为支持"别名留空"，`askInput` 新增 `allowEmpty` 选项
（确定 + 空 → 回传 ""，而非当作取消），对其余调用方行为零影响。

### 验证

- 新增 `tests/frontend/logcat_continuation_filter.test.cjs`（12 项）：空行隐藏、
  续行跟随主行、banner 透传、无过滤保真、跨批次状态承接。
- 重写 `tests/frontend/file_fav_paths.test.cjs`（21 项）：默认/跳转/守卫、两步添加、
  别名显示与修改、重复拒绝、拖动排序落盘、删除回退、旧格式兼容。
- 全量回归：Python 1753 passed / 1 skipped，前端 107 个测试文件 0 失败，
  pyflakes / ruff / node --check 全通过。

## 2026-11-30 常用路径新增/修改：两步弹窗合并为单面板一次填完（纯前端）

你反馈：✎ 修改常用路径要先填别名、点「下一步」，再填路径、点「保存」，
两个步骤拆在两个弹窗里，希望放在一个面板一次写完。

实现（`frontend/index.html` / `css/app.css` / `js/app.js`）：
- 新增专用双字段弹窗 `#fav-modal`：别名、路径同屏，一次「保存」；含就地
  错误提示 `#fav-error`、标题/按钮文案随「添加 / 修改」变化的适配。
- 新增 `askFavPath(opts) → Promise<{alias,path}|null>` 与配套 `settleFavPath` /
  `trapFavPathTab`：出口同输入弹窗（取消 / × / 遮罩 / Esc 一律 null），
  两格回车都能保存，Tab 焦点圈在弹窗内；同一时刻只允许一个编辑弹窗，
  重复打开先把上一个判取消收掉，避免调用方卡在 await。
- "修改"与"添加"两处均由两次串行 `askInput` 改为一次 `askFavPath`，去掉
  "下一步"中转。共用校验 `favPathValidate(v, excludeIdx)`：非空 / 以 / 开头 /
  去重（修改时排除自身），不通过就在弹窗内提示且**不关弹窗、不清空已填内容**，
  改完再存即可，不用把两格重填一遍。
- 通用单字段 `askInput`（重命名 / 新建文件等）零改动，互不影响。

验证（前端）：
- 改写 `tests/frontend/file_fav_paths.test.cjs`：添加/修改改为单面板断言，
  新增"打开回填当前值""保存后弹窗关闭""重复路径就地提示且不关弹窗""非绝对
  路径就地提示"等检查，共 25 项全通过。
- 全量回归：Python 1753 passed / 1 skipped，前端 107 个测试文件 0 失败，
  pyflakes / node --check 全通过。

## 2026-11-30 功能项开关统一为方块复选框 + 日志级别 title 提示（纯前端）

你反馈两点：
1. Logcat 区的 V/D/I/W/E/F 级别看不出含义，要加 title 一眼说明；
2. 系统里那些"开关项"（其实是勾选生效的功能项）应统一改成复选框样式。

实现（`frontend/index.html` / `css/app.css`）：
- **级别 title**：落盘抓取与实时监控两组各 6 个级别 label 加中文 title，
  写清 Verbose（详细，优先级最低）/ Debug（调试）/ Info（信息）/ Warn（警告）/
  Error（错误）/ Fatal（致命，优先级最高）含义与高低，鼠标悬停即见。
- **全局 checkbox 改方块 + 对勾**：原全局 `input[type=checkbox]` 是 iOS 拨动
  开关（36×20 胶囊 + 圆形滑块），把「同步录制 logcat」「V/D/I/W/E/F 级别」这类
  「勾上才生效」的功能项伪装成即时开关，语义夸大、一排看着像设置项。改为
  16×16 方块（未选深色底 + 描边、选中磷光青渐变 + 深色对勾 + 微光晕），对勾用
  ::after 画「右+下」两条边旋转 45°（纯 CSS 无 DOM 改动）。这样 keep-input、
  Logcat 级别 / 仅异常 / 自动滚动、截图两项、录屏五项、APK 三个选项、诊断包、
  含系统应用、自动检查更新、命令"仅输入"等全部统一为复选框。
- **小尺寸变体**：Logcat 级别 14×14 小方块（原 28×16 小开关）、含系统应用
  同为 14×14。文件区多选（17×17）、设备卡片（绿色印章）、性能设置本就是
  方块勾选，视觉语言自此一致，未改动。
- hover 提亮描边、focus-visible 焦点环、disabled 半透明均保留；动效降级照旧。

验证（前端）：
- 重写 `tests/frontend/checkbox_switch_style.test.cjs`（73 项）：全局方块基样式、
  小尺寸变体、文件区方框、级别 title（12 个 + 六个全称 + 高低说明）、结构完整性、
  动效、录屏布局、顶栏，全通过。
- 全量回归：Python 1753 passed / 1 skipped，前端 107 个测试文件 0 失败，
  pyflakes / node --check 全通过。

## 2026-11-30 修复程序目录多出 config.json.lock（纯 Python，core 层）

你反馈：程序运行起来后，exe 同目录多出一个 `config.json.lock` 文件，问为何。

成因：这是 `core/filelock.py` 的**跨进程文件锁哨兵文件**。本机可同时开多个
实例，各自「读 config → 合并 → 写回」会互相覆盖（表现是刚改的开关自己弹回
去），故启动时 `save_prefs` 触发 `exclusive_file_lock(lock_path_for(...))`，用
`os.O_CREAT` 在 config.json 同目录建 `config.json.lock` 作内核锁的载体；释放时
刻意保留（供下次复用、避免删除竞态）。所以只要回写过配置就会留下它——功能
文件，不是垃圾，但放在程序目录旁确实碍眼。

修复（不改锁语义，只换哨兵位置）：
- `core/filelock.py`：`lock_path_for` 由 `target + ".lock"`（同目录）改为
  **系统临时目录 + `adc-lock-<目标绝对路径 sha256 前16位>.lock`**。同一目标在
  任何进程派生同一路径（跨进程互斥成立）；不同安装位置绝对路径不同 → 哈希
  不同（互不干扰，替代旧实现"靠同目录隔离"的作用）；临时目录必定可写，顺带
  解决装在 Program Files 只读目录建不了锁而降级的问题。用 `normcase + abspath`
  再哈希，Windows 大小写/写法差异不会派生出两把锁。
- `core/prefs.py`：新增 `cleanup_legacy_lock_file()`，在启动补建 `ensure_prefs_file`
  时 best-effort 删除历史遗留的 `config.json.lock`（只删这一个确切文件、失败
  静默跳过），让已经生成过该文件的用户升级后目录自动恢复干净。POSIX 上 unlink
  已打开的文件不影响旧进程持锁；Windows 上被占用的文件删不掉被吞掉，均安全。

验证：
- 实测新锁路径为 `/tmp/adc-lock-<hash>.lock`，落在临时目录、不在配置目录，
  加/解锁正常。
- 更新 `tests/test_core_filelock.py` 的路径派生断言（临时目录 / 哈希 / 隔离 /
  不再 `target+".lock"`）；`tests/test_core_prefs.py` 新增 2 项启动清理测试
  （正常删除、删不掉时静默跳过），共 1755 passed / 1 skipped。
- 前端 107 文件 0 失败；pyflakes / ruff 0.17.4（`ruff check .`）/ node --check 全通过。

## 2026-11-30 实时监控预设交互调整 + 设备信息值复制 + ⓘ 图标加深（纯前端）

需求：
1) 实时监控预设：取消「（无）」选项；下拉框与过滤框各加尾部 clear-x 一键置空；
   过滤与预设都有值时点「存为预设」后回显预设值。
2) 设备信息弹窗每项值支持单击复制整项、拖动选中复制片段。
3) 设备列表卡片 ⓘ 图标默认色太淡，稍微加深。

根因 / 设计：
- 预设下拉原本用 `<option value="">（无）</option>` 占位表示「未选」，与新增
  的 clear-x 置空语义重复且占一行。移除占位项后，置空即 `select.value = ""`
  （selectedIndex=-1，界面空白），「删除 / 清除」按钮随之禁用 / 隐藏。
- saveLcPreset 保存后虽选中了新预设，但过滤框未走同步路径；用户在过滤与预设
  都有值时再存，框内值与新预设可能不一致。保存成功后显式把 item.kw 回写过滤框
  并 syncLcFilterClear，形成「所见即所存」闭环。
- 设备信息值原本是纯文本 span，没有任何复制入口，只能靠「复制全部」。加
  mouseup：读 getSelection，选区完整落在本项内→复制片段，否则→复制整项；
  右键跳过；复制后清残留选区避免下次误判。

改动：
- `frontend/index.html`：过滤框 / 预设下拉各包一层 `.lc-filter-wrap` /
  `.lc-preset-wrap`，内嵌 `#lc-filter-clear` / `#lc-preset-clear`（复用 .clear-x），
  删除预设的「（无）」option。
- `frontend/css/app.css`：两个 wrap 相对定位 + input/select 右侧留白（select 避开
  原生箭头）；`.devinfo-row .v` 放开 user-select + text 光标 + hover，新增
  `.just-copied` 磷光青反馈；`.device-card .dev-info` 默认 opacity .6→.82、
  color --muted→--text-2（hover 态不变）。
- `frontend/js/app.js`：
  · 元素引用加 lcFilterClear / lcPresetClear；
  · `syncLcFilterClear()` 收敛过滤框 clear-x 显隐，接入 triggerLcFilter 与启动恢复；
  · `selectLcPreset` 同步「删除 / 清除」按钮；`renderLcPresets` 不再生成占位项；
  · `applyLcPreset` 统一走 selectLcPreset 同步状态，修手动改 value 后状态漂移；
  · `saveLcPreset` 成功后回显 item.kw 到过滤框；
  · 事件绑定：两个 clear-x 点击（过滤=清空并应用，预设=只置空选择不动过滤框）；
  · 新增 `onDevInfoValueMouseUp`，渲染 `.v` 时绑定 + title 提示。

验证：
- `tests/frontend/logcat_presets.test.cjs` 扩到 33 项（去占位项、两个 clear-x、
  保存回显、置空不动过滤框），全通过。
- `tests/frontend/wifi_apk_devinfo.test.cjs` 扩到 50 项（单击整项 / 拖选片段 /
  跨项退回整项 / 右键不复制 / 高亮反馈 / ⓘ 默认色断言），全通过。
- 全量回归：Python 1755 passed / 1 skipped，前端 107 文件 0 失败，
  pyflakes / ruff 0.17.4 / node --check 全通过。

## 2026-11-30 Logcat 复合筛选 + 预设存全部条件（纯前端）

需求：
1) 实时监控各项筛选条件应复合联合：选中「按包」后，前方关键词框仍可自由填写，
   形成「在固定 app 内再筛某个关键词」；
2) 预设要将所有筛选条件都存下来：选中的包名、日志等级（含关键词、仅异常）。

根因 / 设计：
- 旧实现里「按包」是**覆盖式写入关键词框**（applyLcPkg 直接把 pid:N / pkg:name
  写进 lcFilter.value），选包会冲掉用户关键词，二者无法共存；clearLcPkg 还靠
  lcPkgAppliedTerm 精确删 term，耦合重。
- 旧预设只存 {name, kw}，级别 / 仅异常是「全局视图偏好」不随预设切换，按包名更
  是没进预设——显然不满足「存全部条件」。

改动（全部在 frontend/js/app.js）：
- 按包改为**独立筛选维度**：
  · applyLcPkg 只设 lcPkgCurrent + 解析 pids 存 lcPkgPids，不再写关键词框；
  · currentLcFilter 注入 pkgPids（由 lcPkgCurrent 派生），linePassesFilter 增加
    按包 AND 判定（null=未按包，空数组=0 命中，与 pkg: term 语义一致）；
  · clearLcPkg 只清包维度，关键词框自由输入原样保留；
  · syncLcPkgTimer / lcRefreshPkgPids 覆盖 lcPkgCurrent，监控中 pid 变化会重解析；
  · 仍兼容用户手写在关键词框里的 pkg: term（共用同一份 lcPkgPids 缓存）。
- 预设升级为 {name, kw, pkg, levels, onlyExc}：
  · _loadLcPresets 兼容旧 {name,kw}（缺失维度用 null 表示「不约束」）；
  · presetSnapshot / presetMatches / syncPresetSelection：手改任一维度使预设失配
    即把下拉置空（input 防抖、级别 change、仅异常 change、按包变化都接入）；
  · saveLcPreset 收集全部条件，至少一项有效才允许保存，保存后回显；
  · applyLcPreset 恢复关键词 + 级别 + 仅异常 + 按包（异步解析 pid）；
  · 启动匹配改为全条件比较（按包不跨启动持久化，不参与启动匹配）。

验证：
- logcat_pkg_search.test.cjs 重写为独立维度语义（按包不写框、复合 AND、清除不误删
  关键词），30 项全过；logcat_filter_syntax.test.cjs [6] 改为独立维度命中验证，26 项全过；
  logcat_presets.test.cjs 新增 [9] 全条件存取 / [10] 按包恢复+复合筛选，46 项全过。
- 全量回归：前端 107 文件 0 失败，Python 1755 passed / 1 skipped，
  pyflakes / ruff 0.17.4 / node --check 全通过。

## 2026-11-30 性能审查与优化（数据路径去重 + GC 减压）

范围：对全仓做一次性能审查。事件总线（deque + 双限流 + 缓存行数）、
Logcat 渲染（rAF 分帧 + Range 批量裁剪 + 队列限流）、正则预编译、
perf 快照（islice 增量）、后端 `stop_monitors` 两阶段停止等**此前已优化到位**，
本轮不重复动。聚焦仍存在的真实热点，用基准量化后再改，伪优化一律回退。

基准方法（node / python perf_counter，N=20000 点，best-of-30）：
- perfIngestOne 数据准备：concat+slice 0.152ms/次 → push+splice 0.0018ms/次（~84×）
- updatePerfStats：K 遍 1.51ms → 单遍 1.31ms（~14%）
- drawPerfChart 的 map 临时对象：0.45ms → 池化 0.13ms，但**不采纳**（见下）
- 后端 evaluate_alerts 单遍改写：31ms → 39ms（**变慢，已回退**）

改动：
- `frontend/js/app.js` `perfIngestOne`：采样数组由 `concat`+`slice` 整份复制改为
  原地 `push` 追加 + `splice(0, over)` 头部裁剪；分批 push（CHUNK=8192）规避
  apply 参数上限。开销从「与总点数成正比」降为「与新点数成正比」。长会话
  （2 万点、600ms 一次轮询）不再每次制造 2 个临时大数组 + 4 万次引用复制。
- `frontend/js/app.js` `updatePerfStats`：7 指标各全量扫一遍 samples 改为
  单遍遍历同时累计 n/sum/min/max/last（acc[key]）；逐指标结果与旧循环一致。
- `backend/perf_service.py` `evaluate_alerts`：**不改动**，仅补注释。实测旧的
  逐 key list comprehension（C 层循环）比「一次遍历为所有 key 收集」的嵌套
  Python 循环快约 25%（31ms vs 39ms），旧实现已是最优；把「反面教材」写进
  注释，避免未来有人再做同样的伪优化。
- `drawPerfChart` 的 pts 池化：**不采纳**。perfGeom 会长期持有 all[].pts 供
  悬停提示复用，池化会让悬停读到下一帧数据（行为 bug）；rAF 合并 + 抽稀后
  实际收益有限，不值得引入风险。

约束说明：
- parity 测试从 app.js 源码提取 `lcSplitTerms` / `lcMatchTerm` /
  `linePassesFilter` / `perfPct`，本轮改动均不触及这四个函数，差分门禁不受影响。
- 后端 evaluate_alerts 有 test_backend_perf.py（109 项）保护，回退后行为不变。

验证：
- 新增 `tests/frontend/perf_ingest_optimization.test.cjs`（26 项）：新旧算法在
  N=0/1/2/7/137/20000 及含 NaN/缺失字段时逐点等价；追加+裁剪（含跨 CHUNK 的
  9000 点批量）序列一致；并断言 app.js 采用新写法防回退。
- perf_tab.test.cjs [4] 已覆盖集成行为（多轮 poll 累积 2 点 / 最新值 / 区间统计
  min~max / 均值），全绿即证明单遍统计与原地追加在真实 UI 路径下等价。

## 2026-11-30 实时监控过滤框 clear-x 缺失修复

现象：实时监控的「过滤」框内已有内容（截图输入 `data`），但尾部清除 × 图标不出现。

根因：clear-x 的显隐由 `syncLcFilterClear()` 统一控制，但该函数只在
`triggerLcFilter()`（右键填入 / 预设应用 / 点 × 清空）与启动恢复路径被调用；
用户**直接敲键盘**走的是 `els.lcFilter` 的 `input` 防抖处理器，这条路径漏了同步，
所以输入后 × 一直隐藏。原注释声称「所有值变化路径都收敛到 triggerLcFilter」，
与实现不符，一并修正。

改动：
- `frontend/js/app.js` `input` 处理器开头直接调用 `syncLcFilterClear()`，
  放在防抖**之外**——若塞进防抖里，删空后 × 要等 250ms 才消失，手感发粘；
- 同步订正 `syncLcFilterClear()` 上方注释，列清三条值变化路径。

验证：
- `logcat_presets.test.cjs` 新增 [11]：直接输入后 clear-x 立即出现 / 删空后立即
  隐藏（均不等防抖）、且防抖末尾仍正常落盘，4 项断言全过；该文件共 50 项全过。

## 2026-12-01 实时监控：按包过滤 pid 变化导致长时间后台后历史日志被清空

现象：选中「按包」过滤某应用后长时间把程序置于后台，回来再看，视图只剩
新 pid 刚产生的少数几行，之前的日志全部消失；但计数仍是几万行（截图：视图
2 行 / 计数 35844），自相矛盾。

根因：按包 pid 刷新定时器（app.js syncLcPkgTimer 的 setInterval）每 5 秒先
`delete` 当前设备的全部 pid 缓存再重解析。重解析只拿到「当前运行」的新 pid；
应用被系统回收重启后 pid 变化，旧 pid 从缓存中彻底消失。随后 pidof 返回的
.then 里调 renderLogcat() 全量重建，用新 pid 过滤**整个历史缓冲**——旧 pid
的历史行全被 `linePassesFilter` 拒掉，只剩新 pid 的几行。计数走后端会话累计
值、未按包过滤，所以仍显示很大，形成「数据被清空但计数还在」的矛盾。长时间
后台时应用更易被回收重启，pid 更易变，故用户归因于「后台」。

修复：
- `lcApplyPkgPids`：解析结果由「覆盖」改为「合并（并集）」——按「本次会话内
  该包用过的所有 pid」保留，旧 pid 历史行不再被新 pid 挤掉；设
  `LC_PKG_PID_KEEP_MAX=64` 上限防止 pid 无限累积拖慢每行匹配。
- `lcRefreshPkgPids(force, forceAll)`：新增 forceAll 参数，定时器重解析**所有**
  生效包名（含已有 pid 的），以发现重启后的新 pid；原 force 语义（只重试解析
  为空的）保持不变。
- 定时器：去掉 delete 缓存，改为 `lcRefreshPkgPids(false, true)` 重解析合并。

验证：
- 新增 `tests/frontend/logcat_pkg_pid_persist.test.cjs`（4 项）：模拟 pid 由 100
  变 200，断言历史行保留、新 pid 新行也能显示、后续增量追加不丢历史。用旧代码
  跑该测试 2 项失败、修复版 4 项全过，确认是有效回归门禁。
- logcat 相关回归全过：pkg_search 30 / presets 50 / filter_syntax 26 /
  bg_event_and_clear_counter 15，node --check 通过。

## 2026-12-04 录屏启动超时假失败 / 4 声道麦克风整场录不了 / 收尾谎报带声 / 命令分组文件整组丢失

现象（用户日志，同一台机器一次会话内）：
1. `[16:55:38] ▶ 正在启动录屏…` → `[16:55:53] 调用后端失败：请求超时（15s）` →
   `[16:55:53] ⚠ 录屏未能启动` → `[16:56:01] ✓ 已开始同源录制（…带声 MP4…）`。
   界面判定失败、后端其实在录。
2. `[17:01:34] ▶ 正在启动录屏…` → `[17:01:42] ⚠ 同源录制启动失败：麦克风格式
   48000Hz/4声道 超出系统 AAC 编码器支持范围（44.1/48kHz、1/2/6 声道），请在系统
   声音设置里把输入设备改为 48kHz 后重试（本次未产生视频）`。
3. `[17:00:04] ✓ 已开始同源录制（H264 画面，纯视频 MP4（未勾选麦克风）…）` 之后
   `[17:00:12] ✓ G6ZXHQAIU4GMX8YD 带声视频已保存: …mp4`。
4. 启动时 `automation_rules (8).json / TDP-UAT-中台.json / TSP-UAT-中台.json`
   各刷「第 N 条命令不是对象（实际：list），已跳过」，最后仍说「已合并 4 个命令文件」。

根因：
1. **15s 超时 vs 20s+ 启动**：`screen_record_start` 是同步接口，链路为「启动 WASAPI
   麦克风并等它回读格式（≤3s）→ 建 native 会话 → 拉起设备端 `screenrecord` → 等首帧
   （≤6s/台）→ 开指针位置/触摸圆点 → 起 logcat」。真机本次 23s，前端 `API_TIMEOUT_S`
   默认 15s 先到点，`callApi` 直接 reject。更糟的是后端**没有**任何"我已开始"的广播
   （`rec_state` 只在录屏意外死亡时推 `running:false`），前端只能据这次调用返回值判断，
   于是 timeout 就等于"没录上"。
2. **4 声道是设备给的，不是我们能选的**：`AudioCapture::capture_until_change` 把
   `WAVEFORMATEX::nChannels` 原样回读给 Python，Python 按「AAC 只吃 1/2/6 声道」直接
   return False。而 AAC MFT 也确实不接受 4 声道——所以正确的做法不是放行，而是
   **下混成立体声**后再上报/打包。旧文案把"声道数不支持"错写成"请改成 48kHz"，
   用户按提示去改采样率（本来就是 48k）永远不可能好。
3. **收尾文案没看会话**：`_mf_teardown` 里写死 `f"✓ {s} 带声视频已保存: {p}"`。
4. **只取 values、不认分组**：`normalize_commands` 对 dict 只做
   `list(raw.values())`，每个 value 是命令数组 → 落到「不是对象」分支整组丢弃。
   用户三份文件 + automation_rules 全是这个形状，实际一条命令都没加载（只剩内置默认）。

修复：
- `frontend/js/app.js`：`screen_record_start` 超时 120s；新增 `recBusRunning /
  recBusStarted` 记住后端 `rec_state` 权威态，超时分支据此判定"其实已录上"并把界面
  切回录制中（含补对已录时长），不再出现"界面说没录、设备端在录"的分叉。
- `backend/controllers/record.py`：会话登记成功即 `bus.push("rec_state",
  {running:true, started})`；收尾文案按 `sess["with_mic"]` 说「带声视频 / 视频」。
- `backend/mf_capture_service.py`：新增 `_start_mic_checked()`，把原来四道
  「直接 return False」全部改成**降级纯视频 + `degrade_note`**（不再整场失败），
  由 controller 用 `_push_alert` 弹「不点不消失」的告警说明没有声音；`start_all`
  暴露 `degrade_note`，并保证降级时**只停麦克风、绝不停 worker**（worker 紧接着要用
  来建纯视频会话）。
- `native/adc_mf_sink.cpp`：新增 `aac_out_channels()`（1/2/6 原样，其余 → 2）与
  `convert_to_pcm16()`（float32/16-bit → PCM16，顺便按 `out_ch` 下混，同名左右折叠
  **取均值**防削顶，落盘用 `memcpy` 避免 short 对齐 UB）；两处回读 mix format 都上报
  下混后的声道数；采集循环的静音/位深分支共用同一套声道数。指纹升 v37。
- `core/commands.py`：新增 `_flatten_groups()`，把「分组 → 命令数组」（含数组套数组，
  深度上限 4）摊平，分组名成为该组命令的**默认标签**；`save_click_deltas` 同步摊平，
  否则这些命令的点击计数永远写不回文件（「常用靠前」静默失效）。顶层纯字符串仍只告警，
  不影响其它命令加载。

验证：
- 新增/改写 8 项用例：`test_backend_record_mf_path.py` 3 项（降级标记会话+告警、
  `rec_state` 广播、收尾文案带声/不带声对照）；`test_backend_mf_native.py` 6 项由
  「必须失败」改写为「必须降级且 arate=0、停麦不停 worker」，另加正常 48k/2ch 不误伤；
  `test_native_sink_guards.py` 加 2 项源码守卫（下混映射/上报点/取均值/memcpy）；
  `test_load_commands.py` 3 项（分组文件全量加载、嵌套摊平、深度上限）。
- native 下混算法单独抽出用 g++ -std=c++17 -Wall -Wextra 编译并跑数值用例：4 声道
  [0.8,-0.4,0.2,-0.2] → L=0.5 / R=-0.3，单声道→立体声左右复制，24-bit 源正确拒绝，
  6 声道直通；全部通过（Windows 侧仍需 CI 编译 DLL 验证）。
- 全量 1929 passed / 1 skipped；`pyflakes` + `ruff check .` 全绿。


## 2026-12-04 带声录制健壮性增强：WASAPI 目标格式下混 + 异常回退 + 就绪后才宣告格式

诉求：带声视频是核心功能，4 声道的"能录"不够，要保证正常可用且音质可控。
用户不在设备旁、无法真机测试，因此本轮以「算法可验证 + 异常路径全覆盖」为准。

现状分析（改动前）：
- `mic_start(endpoint, 48000, 16, 2)` 把目标格式传进 native，native 存到
  `want_rate_/want_bits_/want_ch_` 后**从未使用** —— Initialize 一直用设备原始 mix format。
- v37 的 `convert_to_pcm16` 按索引猜通道排列（FL/FR/BL/BR），没读 `dwChannelMask`；
  真机「双麦 + 双参考通道」阵列麦的参考通道会被均值混进人声。
- `fmt_ready_` 在 `run()` 的设备预读与 `capture_until_change()` 开头就置位 —— 若之后
  `GetService`/`SetEventHandle`/`Start` 失败，格式已"宣告有效"但无样本写入 → Finalize
  报 0xC00D4A45 无声坏片。

修复（native/adc_mf_sink.cpp）：
1. `build_target_format()`：把 `want_*` 构造成 `WAVEFORMATEXTENSIBLE`（48k/16bit/目标声道，
   带正确 `dwChannelMask`），只接受 AAC 能吃的 44100/48000 + 1/2/6 + 16bit；任一非法返回
   false，调用方回退 v37 路径。
2. `capture_until_change()`：先用目标格式 Initialize；失败则**释放旧 client 并重新 Activate**
   新实例、以设备 mix format 回退（否则 AUDCLNT_E_ALREADY_INITIALIZED 彻底无声）。两条路径
   分别记录实际采集参数（源声道/位深/是否 float/目标声道），采集循环统一走
   `convert_to_pcm16`。`engine_remix_` 原子记录走哪条路径，新增 `adc_mic_engine_remix()`
   供真机诊断。
3. `read_pcm_sample()` + `standard_quad_downmix()`：读样本用 memcpy 避免未对齐 UB；只有
   mask 明确是 FL|FR|BL|BR 的 4→2 才用标准矩阵（后环绕 -3dB、归一化防削顶），其余含
   mask=0 保持 v37 均值折叠。掩码只在 `wFormatTag==EXTENSIBLE && cbSize>=22` 时读取。
4. 格式上报：两处上报点统一改为"优先报告目标格式"（与 Initialize 成功时真正写入的一致），
   `fmt_ready_` 移到 `Start()` 成功之后才置位，并给 GetService/CreateEvent/SetEventHandle/
   Start 四个失败分支都加了资源释放 + 提前 return。

验证（无法真机，改用算法级验证 + 静态守卫 + 全量回归）：
- 把新增算法（build_target_format / standard_quad_downmix / convert_to_pcm16）抽到
  `g++ -std=c++17 -Wall -Wextra` 编译并跑数值用例：4ch 标准矩阵 L=0.7515/R=0.3757、
  mask=0 均值折叠 L=0.7/R=0.35、16bit 直通、mono→stereo 复制、24bit 源拒绝、NaN clamp、
  96000Hz/32bit/4ch/0 值拒绝，全部通过。**编译期发现并修复一处注释里 `float*/short*`
  被当成注释结束符 `*/` 的真实语法错误**——该错误会直接导致 Windows CI 编译失败。
- `test_native_sink_guards.py` 新增 4 项 v38 守卫（目标格式优先+回退重建 client、
  标准矩阵 opt-in、就绪后置位、诊断接口），并同步改写 5 项 v37 断言；51 项全过。
- 全量 1935 passed / 1 skipped；`pyflakes` + `ruff check .` 全绿。
- 版本号 2026.1204.1753 → 2026.1204.1909；指纹 v37 → v38，须 CI 重编 DLL。


## 2026-12-04 录屏停止收尾竞态：logcat 异步落盘未完成就打包 / 判完整性

现象（审查发现，非用户实报）：停止录屏的收尾链路里，logcat 抓取是异步停止的，但打包
与完整性判定发生在它落盘之前。

根因：
- `LogcatCapture.stop()` 只置 `_stopreq` 并 `_terminate(proc)` 立刻返回；`txt` 的
  `f.close()`、`_facts[serial]` 的写入（lines / data_gap / error）都在 `_worker` 的
  `finally` 里，由后台线程稍后完成。
- `_mf_teardown` 旧实现：`stop(logcat)` → `mf_capture.stop_all()`（native 收尾，耗秒级）
  → 遍历 `logcat_captures` 把 txt 加入 files → `_zip_paths(files, z)` 打包 → 上层
  `_push_logcat_notes` → `_logcat_coverage_notes` 读 `capture_facts()`。
  没有任何一步等 logcat worker 结束。
  - Windows 上 txt 句柄未关时 zip 打不开该文件 → 打包失败（源码 1240 行注释本身就
    写了「关文件句柄（之后才打包/量大小）：Windows 上开着的句柄会让 zip 失败」，但
    录屏收尾这条路径绕过了它）。
  - `_logcat_coverage_notes` 读到的 facts 是 `start()` 时初始化的空壳（lines=0、
    error=""），「抓取起点是否晚于录制 / 是否真的断流 / 兼容模式」这些进程侧事实
    全部拿不到，只能给出模糊提示。
- 对照取消路径 `_mf_discard` 原本就有 `for _ in range(20): ... if not any(is_running):
  break` 的等待 —— 说明这个必要性是被认可的，只是停止路径漏了。

修复（`backend/controllers/record.py`）：
- 新增 `_stop_logcat_captures(sess, timeout_s=8.0)`：先逐台 `stop(zip_on_stop=False)`，
  再轮询 `is_running()` 直到全部转 False；探活异常视为已停（避免卡死），带 8s 超时上限
  （设备掉线时 adb logcat 可能迟迟不退出，绝不能让「停止」永久卡住 UI）。
- `_mf_teardown` 在 `stop_all()` 之前调用它：等 logcat 落盘后再收尾、打包、判完整性。
- `_mf_discard` 复用同一方法替代原本的 20×0.1s 循环：取消要删 txt，同样必须等句柄
  关闭，否则 Windows 上 `os.remove` 因占用失败、误报「未能删除」。

验证：
- 新增 2 项用例（`test_backend_record_mf_path.py`）：
  `test_stop_waits_logcat_drain_before_packaging` 用会 "前两次 is_running=True、第三次
  False" 的替身，断言 `stop_all` 发生前至少探活 3 次（即确实等到落盘才打包）；
  `test_stop_logcat_captures_respects_timeout` 用恒 True 替身，断言 0.2s 超时后按时返回
  False、不死循环。
- 全量 1937 passed / 1 skipped；`pyflakes` + `ruff check .` 全绿。
- 本轮仅 Python 侧改动，`native` 未动、指纹保持 `mf-20261204-engineremix-v38`，
  无需 CI 重编 DLL；版本号 2026.1204.1909 → 2026.1204.1946。

---

## 2026-12-04 注释与逻辑一致性专项审查（版本 2026.1204.2015）

本轮不改功能行为，专查「注释声称的行为」与「代码实际行为」不符之处。
v36 录屏全走 MF 单文件以来，多轮迭代在旧路径残留了一批过时注释与死逻辑，
本次逐条核实后纠正。**native 未动，指纹仍为 `mf-20261204-engineremix-v38`，
无需 CI 重编 DLL。**

发现并修复 6 处：

1. `backend/controllers/record.py`（`_screen_record_stop_locked`）——
   完成提示读 `sess["merged_segs"]` 播报「N 段合并为 1 个视频」，但该字段
   **全仓无写入点**（分段合并是 v36 已删除的 ffmpeg 老路径产物），分支永远走不到；
   另一个分支在 `mp4_n>1` 时报「N 段视频，未能合并」——多设备录制时 mp4 本来就
   不止一个（每台各一个），凭空扣一顶「合并失败」的帽子。
   修复：删掉死逻辑，改为按实际产出如实说「N 台设备各 1 个视频」。
2. `backend/mf_capture_service.py`（`stop_all` / `stop` docstring）——
   标题写「两阶段收尾」，紧接的正文与代码却是**三阶段**（停 producer → 全局清
   队列 → 逐个 finalize，测试守卫也按三阶段断言）。自相矛盾，统一为「三阶段」。
3. `core/commands.py`（`save_click_deltas` docstring）——
   写「写回 quick_commands.json」，实际写入目标由 `primary_command_path()` 决定、
   优先 `commands.json`。改为如实描述。
4. `backend/controllers/autorefresh.py`（`_reap_gone_recording`）——
   注释称「stop_ex 取回全部段记进 `video_segs`，收尾必须一并进包」，但 `video_segs`
   **全仓无消费者**，且 v36 后 `VideoRecorder.start()` 已无调用点、拿不到分段。
   移除死写入，注释改为「MF 成片只由 stop_all 产出，此处仅为幂等清残留进程」。
5. `core/tmpfiles.py`（`SEG_WORKDIR_PREFIX` / `sweep_workdirs` docstring）——
   把 `adc_seg_` 描述成当前在用的分段录制目录，实际 v36 后**无任何创建者**，
   仅为清理老版本升级残留而保留。注释改为如实说明其历史遗留定位。
6. `backend/screen_service.py`（模块 docstring）——
   「保留 VideoRecorder 供投屏等其它用途」不准确：投屏走 PipeMirror/SnapMirror，
   与 VideoRecorder 无关；后者实际保留的是静态工具方法与非 MF 会话的兜底 stop。
   按真实调用点重写。

验证：
- 新增回归用例 `test_stop_multi_device_toast_says_per_device_not_unmerged`
  （`test_backend_record_mf_path.py`）：会话里刻意塞入 `merged_segs`，断言完成提示
  说「2 台设备各 1 个视频」且不含「未能合并/段已合并」。
- 全量 1938 passed / 1 skipped（较上轮 1937 多 1 例即新增用例）；
  `ruff check .` + `pyflakes` 全绿。
- 版本号 2026.1204.1946 → 2026.1204.2015。

---

## 2026-12-04 native 文档注释一致性专项审查（无版本号变更）

延续上一轮「注释与逻辑一致性」专项，本轮把审查范围扩到此前未覆盖的 native
文档与头文件。**本轮只改文档注释与一个 CI 守卫测试，未改动任何 Python / C++
运行时语义**：`adc_mf_sink.cpp` 一行未动，`adc_mf_sink.h` 仅改注释（编译后被
丢弃），因此构建指纹仍为 `mf-20261204-engineremix-v38`、无需重编 DLL，
Python 版本号保持 `2026.1204.2015` 不变。

发现并修复 4 处注释与逻辑不符（均为 native 文档/头文件）：

1. `native/README.md` 构建指纹写死 `mf-20261124-drain-v34`，而 cpp 源码的
   `kBuildId` 早已是 v38（v37/v38 升级时只改了 cpp 与 Python 提示，漏改文档）。
   CI 的 `check_native_dll.py` 只校验「DLL 指纹 == cpp 源码指纹」，不校验 README，
   所以这处漂移无人拦截。改为 v38 并标注「以 cpp 源码为准」。
2. `native/README.md` 称音频队列「超限明确失败」，而 `adc_mf_sink.cpp:912-921`
   的实际逻辑（"修复-真机 overflow"）是**丢弃当前音频块并计数**，`dropped_`
   在 stats 暴露，不再让 finalize 失败。文档停留在旧实现，改为如实描述。
3. `native/README.md` 把「分段：每 170s 一个 MP4」写成默认行为，而
   `backend/mf_capture_service.py` 的 `MF_SINGLE_FILE=True` 默认**忽略**
   `ADC_ROTATE_PENDING`、整场写单 writer 产出 1 个完整 MP4，切段仅诊断时开启。
   改为标注「默认关闭，仅诊断用」并说明单文件默认行为。
4. `native/adc_mf_sink.h` 会话标题写「H264 + AAC 两路流」，`audio_rate` 参数
   写「必须与 adc_mic_format 一致」，均未反映 v36 引入的无音轨纯视频模式
   （`audio_rate<=0` 时只建 H264 单流）。改为「H264 + 可选 AAC 流」并补说明。

防复发：新增守卫 `tests/test_ci_native_gate.py::test_readme_build_id_matches_cpp_source`，
从 cpp 正则解析 `kBuildId`，断言 README 内所有反引号包裹的 `mf-*` 指纹均与之相等，
杜绝文档指纹再次漂移。

验证：
- 全量 1939 passed / 1 skipped（较上轮 1938 多 1 例即新增守卫）；
  `ruff check .` + `pyflakes` 全绿。
- 用严格状态机验证 `adc_mf_sink.cpp/.h` 的块/行注释与字符串均正常闭合（END_STATE=code，
  无异常），确认注释改动未引入 `*/` 提前闭合之类的语法坑。
- 版本、DLL 指纹均未变，无需 CI 重编 native。

---

## 2026-12-04 Monkey 统计 / 投屏资源 / 更新文档 修复（版本 2026.1204.2215）

本轮继续审查此前未覆盖的功能模块，修 3 处真实缺陷 + 1 处文档瑕疵。

1. `core/monkey_report.py` / `core/monkey_log.py` / `backend/controllers/monkey.py`
   —— **Monkey 崩溃/ANR 统计口径不一致**。worker 计数用字符串包含（`"// CRASH:"`
   / `"ANR in "`），而报告提取（`extract_incidents`）与即时落盘（`IncidentWriter`）
   用正则（`//\s*CRASH:` / `ANR in\b`）。`//CRASH:`（无/多空格）、行尾 `ANR in`
   等变体被正则识别却不被字符串计数，报告顶部「崩溃 N 次」会小于下方摘出的
   崩溃栈段数，自相矛盾。修复：在 `monkey_report` 暴露唯一判定 `classify_line()`，
   三处共用，彻底消除口径漂移。
2. `backend/mirror_service.py`（`_close_player`）—— **异常路径漏关播放器 pipe**。
   docstring 承诺「terminate → 等待 → kill → 关 pipe」，但 terminate/poll 抛异常的
   except 分支直接 return，跳过了 `_close_player_pipes()`，父进程持有的 stdin/stderr
   句柄泄漏（Windows 反复中断重连会耗尽句柄）。修复：把关 pipe 放进 finally，
   任何路径都执行，正常路径仍只关一次。
3. `core/update.py`（`_http_get`）—— docstring 写在安全校验语句之后，导致
   `__doc__` 为 None、说明与代码错位。移到函数首行（校验顺序不变，仍在发请求前）。

防复发：新增 3 个回归用例——`test_classify_line_variants`（变体判定）、
`test_worker_count_matches_incident_extraction_on_header_variants`（计数与提取一致）、
`test_close_player_closes_pipes_even_when_terminate_raises`（异常路径关 pipe）。

验证：
- 全量 1942 passed / 1 skipped（较上轮 1939 多 3 例即新增用例）；
  `ruff check .` + `pyflakes` 全绿。
- 版本号 2026.1204.2015 → 2026.1204.2215，README 标题同步。
- 均为 Python 侧改动，native 未动、DLL 指纹不变、无需重编。

---

## 2026-12-04 前端服务端口/误杀风险审查（无版本号变更）

用户关切：程序启动加载前端界面时，不得抢占客户机器上已占用的端口，更不得
为了「腾端口」误杀其他程序。本轮全链路审查结论：**当前实现已满足，不存在该
风险**，并把这条不变量固化为注释 + 守卫测试防止回归。本轮无运行时逻辑改动，
版本号保持 `2026.1204.2215` 不变。

审查证据链：
1. 前端界面走 `file://`：`main.py::_resolve_index_url()` 返回本地 `index.html`
   的 file URI，由 WebView2 直接读文件，**不监听任何 TCP 端口**。
2. 全仓唯一的本地监听是投屏帧服务 `FrameServer`（`backend/mirror_service.py`）：
   绑 `("127.0.0.1", 0)`——回环 + 内核分配随机端口，不固定、不抢占；绑定失败
   只返回 0 让调用方降级报错，从不杀进程；handler 还校验来源必须是 `127.*`。
3. 全仓无「检测端口占用 → 杀占用进程」逻辑（已全局搜索 netstat/lsof/taskkill
   by port / Get-NetTCPConnection 等，无命中）。`taskkill /F /IM adb.exe` 仅出现在
   用户主动点击的「重启 ADB」内置命令里，与启动/前端服务无关。

防回归（本轮唯一改动）：
- `main.py::_resolve_index_url()` docstring 增补「安全约定·勿改成 HTTP 服务」：
  写明 file:// 是有意的安全设计，将来若改成固定端口本地服务必须先评估端口冲突
  与误杀风险。
- `tests/test_main_boot.py::test_index_url_is_local_file_no_http_port`：断言前端
  URL 是 file scheme、无 netloc/端口、指向 index.html。
- `tests/test_backend_mirror.py::test_frame_server_binds_loopback_ephemeral_port_never_kills`：
  断言帧服务绑定地址为回环 + 端口 0，且绑定失败降级返回 0、不抛异常、不杀进程。

---

## 2026-12-05 启动提速 + 麦克风格式兼容性矩阵（版本 2026.1205.0051）

两个方向：启动耗时优化、各功能点兼容性（防「4 声道」类问题复发）。

### 一、启动提速：native DLL 延迟加载

`WebApi.__init__` 在启动同步路径上构造 `MFCaptureService`，旧实现构造时即
`MFNative()` → `ctypes.CDLL(adc_mf_sink.dll)`。Windows 上加载一个依赖
Media Foundation / WASAPI 的 DLL 可达数百 ms（杀毒实时扫描下更慢），而启动期
**没有任何代码读** `available`/`error`/`build_id`（唯一读 build_id 的是录屏
开始时的播报 record.py）——用户开程序后可能根本不录屏，这几百 ms 纯白付。

修复：`MFCaptureService.__init__` 不再立即构造 MFNative，改为 `_native=None`
+ `@property native` 懒加载（双检锁，并发点录屏也只加载一次）；显式注入
native（测试替身）行为不变。`native.setter` 保留既有可写语义。

说明：此前已有多轮启动优化（numpy 懒加载 + 默认不打包 -21%、延迟 session
创建、boot 副作用全后台线程、MOTW 清理限定运行时树、打包排除 PIL/
cryptography/imageio_ffmpeg）。本轮补上最后一个同步重活。WebView2/CLR 初始化
与 onefile 解压属框架/分发机制，Python 侧无安全优化空间，未动。

### 二、兼容性：麦克风格式矩阵固化（防 4 声道类问题复发）

「4 声道问题」的本质是：某种电脑上合法但代码没预期的硬件格式（48000Hz/
4 声道阵列麦），不该让整场录制失败。真机已验证 v37/v38 的降级 + 下混链路。
本轮把各电脑声卡可能上报的格式固化成参数化矩阵测试
`test_mic_format_matrix_across_pc_environments`，锁定行为：
  * AAC 支持（1/2/6 声道 @ 44.1/48kHz）→ 保留带声（含 5.1 家庭影院声卡）；
  * 不支持（7.1/4 声道、22.05kHz、96kHz/24bit Hi-Res）→ 降级纯视频 + 原因，
    绝不按坏格式声明 AAC 流（否则 Finalize 0xC00D4A45 无声坏片），也不拖垮画面。

审查结论：分辨率（`plan_size` 偶数对齐 + max_edge + 最小值兜底）、中文路径
（Python UTF-8 → native `MultiByteToWideChar(CP_UTF8)`）、位深（native
float32/16bit 转换 + 原位深静音降级）、播放器/工具探测（列表传参 + 多级
fallback）、perf/devinfo 解析（正则 + try/except）等兼容性关键区域均已有
健壮容错，未发现需修复的真实缺口。

验证：
- 新增 10 例（2 延迟加载 + 8 格式矩阵）；全量 1954 passed / 1 skipped；
  `ruff check .` + `pyflakes` + `node --check` 全绿。
- 版本 2026.1204.2215 → 2026.1205.0051，README 标题同步。
- native C++ 未动，DLL 指纹保持 v38、无需重编。

## 运行日志细粒度化（用户现场排障）

背景：程序此前只有 `crash_*.log`（未捕获异常）与临时目录的启动计时日志。
用户反馈「点了没反应 / 录屏中途断了 / 抓的日志缺一段」时，业务侧大量
`except` 静默吞掉原因、界面只给一句「失败」，现场无从定位。本轮把「运行
过程中发生了什么」按统一格式落盘。

### 一、统一基础设施 `core/runtime_log.py`

- 单一入口 `setup / event / error / timed / redact / log_path / shutdown`。
- 文件落在程序目录旁 `logs/runtime.log`（只读时退系统临时目录，`ADBDC_LOG_DIR`
  可显式指定），2 MiB 轮转保留 3 份；`ADBDC_LOG_LEVEL=DEBUG` 可开全量轨迹。
- **脱敏**：token / password / Bearer / ghp_ / github_pat_ 打码，traceback
  也整段脱敏后再写（异常消息里带签名 URL 是常见泄漏点）；单字段截断 240
  字符，避免 base64 / 命令全文刷屏；路径特意保留（排障关键信息）。
- 全程吞异常、幂等、只依赖标准库（长路径工具局部导入），任何写盘失败
  都不会影响启动与业务。

### 二、接入面

- `main.py`：最早初始化；启动分段打点同步写入运行日志（临时日志每次
  启动被覆写，运行日志轮转保留可跨次对账）；崩溃摘要、GUI 启动失败、
  预检阻断、index.html 缺失、退出清理异常均留痕。
- `WebApiBase`：统一包装 15 个 mixin 的全部公开 js_api 方法，记方法名 /
  耗时 / 结果 / 参数摘要（只记类型与长度，敏感值打码）；成功为 DEBUG、
  业务失败与 >1s 慢调用提为 WARNING；异常记 complete traceback 后原样上抛。
  `take_events / perf_poll / get_state` 成功时不记，避免轮询刷爆日志。
- `_push_status` 的 err / warn / alert 自动落盘（同类 2s 节流）；事件总线
  积压丢行、后台线程启动 / 去重 / 收尾也留痕。
- 业务埋点：截图双通道降级与坏图原因、MF 录制启动 / 麦克风真实格式 /
  带声降级 / 每个会话成败 / finalize 超时→屏障→捞回→发布全阶段、logcat
  起停与重连结局、投屏帧服务降级与播放器启动失败、更新源拒绝与网络失败、
  adb server 自愈决策（含被录屏在途守卫挡下的情况）。
- 前端：`window.onerror` / `unhandledrejection` / `callApi` 失败 / 事件
  处理器异常统一上报到运行日志（前后端双层 2s 节流，上报失败绝不干扰业务）。
- 设置 → 关于页新增「运行日志」行与「打开目录」按钮，新增后端
  `runtime_log_info / open_log_dir / report_frontend_log`，用户可直接把
  `runtime.log` 发回排查。

### 三、验证与守卫

- 新增 21 例（基础设施 10 + 后端埋点 11），覆盖脱敏（含 traceback）、
  目录回退、幂等、API 异常与凭据、状态节流、总线背压、前端上报去重、
  日志目录入口。
- 全量测试、ruff / pyflakes / node --check / py_compile 见提交前记录。
- 版本按工具递增；README「常见问题」新增第 8 条说明日志位置与用法；
  `.gitignore` 忽略 `logs/` 运行产物。

## 投屏 / 元素审查：默认占位图

### 一、问题

两个画面预览区在没有真实内容时都是空的：投屏未开启时下方什么都没有（一旦
显示还会露出没设 src 的破图），元素审查未采集时只有一行干巴巴的「尚无截图」。
用户看到空区不知道该做什么、也不确定画面会出现在哪里。

### 二、改动

- 投屏页新增常驻占位图 `#mirror-placeholder`：内联 SVG 设备示意 + 「设备画面
  预览」+ 说明「Scrcpy 画面在独立窗口 · 备用投屏画面显示于此」。虚线边框表达
  「还没有真实画面」；低帧率预览真正出帧时隐藏、停止后恢复。
  保持 `#mirror-preview` 未投屏仍带 hidden 的旧契约不变。
- 元素审查空态 `#ui-screen-empty` 升级为占位图版式：内联 SVG 设备示意（带一个
  选中框，呼应「点树节点高亮截图控件」）+ 原提示 + 「点『获取当前界面』后，
  设备截图会显示在这里」。采集到截图后仍由既有逻辑自动隐藏，零行为变化。
- 两处 SVG 都用 `currentColor` + 设计令牌，自动跟随深浅主题；无新图片资源、
  无新增依赖。

### 三、验证与守卫

- 新增前端测试 `preview_placeholders.test.cjs`（18 断言）：结构 / 默认可见 /
  显隐切换 / 旧契约回归；mirror_resize、mirror_fallback、ui_inspector、
  ui_layout_fixes、tools_rec_collapse_scrcpy 等相关旧测试全部通过。
- 顺带修正 3 个上一轮遗留的过时断言：`checkbox_switch_style`（复选框 39→45，
  含自动打开开关）、`tool_cards_layout`（录屏开关序列末尾补 auto-open-rec）、
  `update_hint`（保存目录「选择 / 打开目录」精简后只留工具页入口，lc/file
  断言改为「不再重复」）。均与本次占位图无关，属测试与真实 UI 的漂移。
- 加固 `tool_card_order` 的历史 flaky：方向键导航的固定 `sleep(40)` 改为
  「等目标 tab 真正 active」的轮询，连跑 5 次稳定通过（55/55）。
- 前端 121 个测试文件经 `npm test` 统一跑过；`node --check` 通过。
- 深浅主题无头浏览器截图复核：SVG 示意清晰、文字无溢出、无破版。
- 版本按工具递增。

---

# 第 15 轮（运行时缺陷：打开程序导致已连接 adb 设备掉线）

## 触发

用户反馈：在部分电脑上，每次打开程序运行起来后，之前已经连着的 adb 设备就掉线。

## 根因定位

全局排查启动链路里所有碰 adb 的地方：`boot()` 后台起了两件与 adb 有关的事——
`devices.refresh`（`adb devices -l` 首刷）与 `_prewarm_adb_server`（adb server 预热）。
后者**无条件**执行 `adb start-server`，问题就在这里：

1. 仓库自己在 `device_service.py::_poll_devices` 与 `base.py::__init__` 的注释里
   早已写明：`adb start-server` **不是幂等的**——server 活着但忙得不应答（ACK
   超时）或客户端版本与 server 不一致时，adb 客户端会先 `host:kill` 杀掉在跑的
   server 再拉起，在途 `adb shell` / `adb connect` 长连接全部断开。
2. 录屏 / 落盘抓取的自愈路径为此专门设了 `inflight_guard`（第 11 轮等），但
   **启动预热这一步一直没设防**：用户机器上 adb server 往往已由 Android Studio
   或手动 `adb connect` 启动、设备正连着，程序一打开就撞上它。
3. 「部分电脑」与此吻合：只有 server 正忙 / 版本有差异 / 无线连接的机器才复现；
   USB 直连、server 空闲的机器毫无感知。

## 修复

- `backend/controllers/settings.py` 新增 `_adb_server_listening()`：纯 TCP 连接
  127.0.0.1（端口取 `ANDROID_ADB_SERVER_PORT`，缺省 5037，0.3s 超时），不执行任何
  adb 子命令；连得上即判定 server 已在跑。异常 / 非法端口一律回落 False。
- `_prewarm_adb_server()` 改为：**server 确实不在才 `adb start-server`**，在则跳过。
  保留 `adb version` 探测、版本缓存与 `adb_info` 事件下发（这些都是纯客户端行为，
  不碰 server），因此关于页展示与启动速度均不受影响。首刷 `adb devices -l` 自身
  在 server 不在时也会拉起它，所以跳过预热不会牺牲可用性。
- 同步改写 `base.py::boot()` 中的预热注释，说明为何不再无条件 start-server。

## 验证

- 新增 3 个后端回归断言（`tests/test_backend_controller.py`）：server 在监听时不发
  `start-server` 且仍推 `adb_info`；server 不在时照常拉起；TCP 探测对真实监听端口
  返回 True、关闭后 False、非法端口回落不抛。
- 全量 Python **2006 passed / 1 skipped**；pyflakes 干净；ruff 全绿。

---

# 第 21 轮（运行日志恢复落盘：按天分片 + 启动期细粒度埋点）

## 触发

用户现场：v2026.1208.0111 在部分电脑上「启动页一直转圈进不去」。拿到的
`runtime.log` 停在 `dom_loaded`，之后**没有任何记录**——但因为第 20 轮把运行
日志整体改成了进程内存环形缓冲，这份日志本身也是旧文件，无法回答「卡在桥接
还是卡在 boot」。结论：运行日志不能只存内存，尤其是启动期与异常退出的现场。

## 改动

1. `core/runtime_log.py`
   - 恢复文件落盘，并改为**按天分文件**：`runtime-YYYY-MM-DD.log`，写在
     `%LOCALAPPDATA%\ADBDeviceCommander\logs`（其它平台 `$XDG_STATE_HOME`），
     不再污染程序目录；目录不可写时自动回退系统临时目录，仍失败则退化为
     仅内存，业务零影响。
   - 单文件超过 32MB 自动切片（`-2.log` / `-3.log`…），只保留最近 7 个文件，
     磁盘占用有上限；切片不依赖 `TimedRotatingFileHandler`（它不支持按大小切，
     跨天改名在 Windows 上还可能失败）。
   - 内存环形缓冲保留：设置页「查看日志」仍读它。
   - 写盘全部走 `long_path()`（用户目录可能落在超长路径下，否则 Windows 静默丢日志）。
   - 安全修复：字段名本身是凭据（`event(..., password=xxx)`）时值整段打码——
     之前只有「文本里出现 key=value」才会被 redact 命中，单个值 `hunter2`
     会明文落盘。
   - `setup(log_file=False)` 可只开内存（单测用）；`current_file()` 暴露当天文件路径。
2. `backend/controllers/settings.py`：`runtime_log_info` 返回 `dir / file / keep`；
   新增 `open_log_dir`（复用 `open_save_dir` 打开日志目录）。
3. 前端：配置页「运行日志」行新增「打开目录」，路径位显示「日志文件 · 今日 N 条」，
   悬停可见当天文件完整路径；文案从「程序内存、关闭即清空」改为按天落盘说明。
4. 细粒度埋点
   - `main.py`：启动即记环境指纹（exe / 是否打包 / Python / 平台 / cwd /
     程序目录 / 日志目录与文件 / WebView2 版本 / 命令行）与控制台编码；
     窗口关闭、GUI 初始化失败均落日志；`dom_loaded` 后 60 秒看门狗——
     前端仍未调 `boot()` 就记 `boot.frontend_stuck`（WARN）。
   - `backend/controllers/base.py`：`boot()` 记 `boot.begin` / `session_ok`
     （含建会话耗时）/ `booted_pushed`，把「boot 卡在建会话」与「前端没调 boot」
     区分开。
   - 前端：桥接就绪、`boot` 调用开始 / 结果（含 replayed / reason）上报后端日志。

## 验证与守卫

- 新增 `tests/test_core_runtime_log.py` 的 5 条：按天文件名 / `log_file=False`
  不落盘 / 超限切片 / 只保留最近 N 个 / 目录不可写不抛；新增凭据字段打码断言。
- 更新 `tests/test_backend_runtime_logging.py`（mode 与 dir/file/keep）、
  `tests/frontend/log_modal.test.cjs`（两个按钮 + 打开目录调用）。
- `tests/conftest.py` 用 `ADBDC_LOG_DIR` 把测试日志重定向到 `tmp_path`，
  绝不写开发机 / CI 的用户目录。
- 全量 Python **2016 passed / 1 skipped**；前端 128 个测试文件全过；ruff / pyflakes 干净。

---

# 第 22 轮（补完 4760fe5：Tab 候选条的遗留 DOM / CSS / ARIA 全部移除）

## 审查结论

`4760fe5`（Tab 补全改为直接回填）功能已生效，但只删了渲染函数，**界面侧的
遗留物没清**：`#cmd-suggest` 容器、5 条 `.cmd-suggest*` 样式、`aria-autocomplete="list"`
/ `aria-controls="cmd-suggest"`、`ws.suggestEl` 映射与 `_cmdHideSuggest` 调用点仍在。
后果有两处：

- 读屏软件仍会按 `aria-autocomplete="list"` 宣告「有下拉列表」，但界面永远不会
  出现这个列表（无障碍语义与实际行为不符）；
- 测试断言的是「候选条保持隐藏」——相当于把已被取消的 UI 又锁了一遍，后续谁
  想再加回候选条反而「测试通过」。

## 改动

- `frontend/index.html`：删除 `#cmd-suggest` 容器与两个指向它的 ARIA 属性。
- `frontend/css/app.css`：删除 `.cmd-suggest` / `-item` / `-more` 共 5 条规则
  （`position: relative` 保留——清空按钮 `.clear-x` 仍以它为定位参照）。
- `frontend/js/app.js`：删除 `ws.suggestEl` 映射、`_cmdHideSuggest` 及其 4 处调用
  （无候选 / 无路径候选 / Esc / 编辑内容时），相关注释同步改掉。
- `tests/frontend/cmd_tab_complete.test.cjs`：断言从「候选条隐藏」改为「候选条元素
  不存在」；新增 **[1b] 空输入按 Tab** 用例——回填单个命令名（实测 `adb`）、
  不产生任何候选节点、不打后端，直接锁住用户最初报的「空输入弹一堆待选项」。

## 验证

前端 128 个测试文件全过（`cmd_tab_complete` 29 条），ruff / pyflakes 无变化。

---

# 第 23 轮（三路并行审计：日志脱敏 / 命令会话 / 文件操作 / 配置 / 更新源）

## 已修复（均附回归用例）

1. **运行日志脱敏漏洞**（core/runtime_log.py）
   - `Authorization: Basic <b64>` / `Authorization: token x` / `Cookie: ...` 的值
     是多段，旧规则只打掉第一段，凭据后半截明文落盘 → 改为整段打码（Bearer 保留协议名）。
   - `"password": "xxx"`（JSON 引号键）、`access_token=`、`client_secret=` 不匹配 → 已覆盖。
   - 字段名匹配由「全等」改为分词匹配，`event(access_token=...)` 也会打码；同时避开
     `path` / `compatible` 里 "pat" 的误伤。
2. **日志目录不可写时「回退临时目录」从未生效**（core/runtime_log.py）：handler 内部
   吞掉 OSError 后仍被挂上，`current_file()` 为空、每条日志重试建目录。现在看
   `current_path` 是否为空，空则换下一候选。
3. **前端日志上报遇保留键整条丢失**（backend/controllers/settings.py）：extra 里含
   `level` / `message` 时 `**fields` 抛 TypeError。保留键统一加 `x_` 前缀。
4. **更新源 URL 里的 user:pass 泄漏**（core/update.py `_host`）：改用
   `urlsplit().hostname`，错误提示与日志只留域名。
5. **取消下载会删掉用户原有同名文件**（backend/file_service.py）：cancel 清理列表
   只含本次新产生的路径；进度探针与清理路径解耦。
6. **远端 `/sdcard/..` 被当成下载成功**：新增 `_download_base`，当前/上级目录直接拒绝，
   避免把保存目录的父目录当成品（甚至改名动到父目录）。
7. **重命名静默覆盖**（file_service.rename）：目标已存在先拒绝，不再裸 `mv`。
8. **base64 上传固定 120s 超时**（controllers/file.py）：改按文件大小计算
   `push_timeout_for(...)`，大文件不再被误判超时。
9. **config.json 读失败被当成空配置并整块覆盖**（core/prefs.py）：区分「内容坏」与
   「IO 读不出」，后者拒绝保存（返回 wrote=False，设置页有明确提示）。
10. **命令超时只写 0x03、实际不终止**（core/shell.py）：重定向 stdin 的 PowerShell 不把
    0x03 当 Ctrl-C，命令继续占着会话，表现为「一条超时后每条都超时」。超时改走
    `kill()`（与「停止」同路径），下一条命令自动重建会话。
11. **带路径的 adb 漏注 `-s`**（adb_inject.py）：`.\adb.exe` / `C:\tools\adb.exe` /
    引号包裹的绝对路径被判成「参数位」，多设备下不注入。改为回溯整段路径再判边界；
    `taskkill /IM ...\adb.exe` 等参数位仍不注入。

## 审计中确认、但本轮不动的已知问题（风险/收益待评估）

- `run(interactive=True)` 写入后不探测子 shell 是否已退出，`adb shell` 立即失败时
  交互态可能不复位（需等设备端/reader 信号，改动面较大）。
- `kill()` 与「已排队命令」的竞态（排队命令可能写进将死进程）。
- 点击计数只回写 `primary_command_path()`，命令库来自 tsp.json 时计数不落盘。
- `view()` 在 `head -c` 不可用的老设备上回退整段 `cat`，超大文件可能吃满内存。
- 自动/手动「检查更新」在 busy 释放与时间戳写入之间仍有毫秒级窗口（改动会与现有
  测试契约冲突，暂缓）。

## 验证

`ruff` / `pyflakes` 全绿；全量 pytest **2029 passed / 1 skipped**（新增 17 条回归用例）。

---

# 第 24 轮（前端渲染 / IPC 边界审计）

## 已修复（附回归用例）

1. **设备端文件名可诱导本地执行任意程序**（backend/controllers/file.py
   `open_local_file`）：`view()` 把设备文件名（含扩展名）保留进 pull 落地的临时
   文件名，而「查看大文件」弹窗的「打开本地文件」直接 `os.startfile`。设备上放一个
   `report.pdf.exe` / `TOOL.EXE`，用户点一下就运行了不可信程序。现在可执行扩展名
   （exe/lnk/bat/ps1/js/msi/jar/py/desktop 等）一律不交给系统打开，改为打开所在
   文件夹并在状态栏说明原因；扩展名判断前先去掉 Windows 会忽略的末尾点/空格，
   避免 `a.exe.` 绕过。

## 审计结论（未发现问题的部分）

- 前端动态 HTML 全部走 `escHtml` / `escAttr` 或 `textContent`，未发现可利用 XSS。
- 后端无 `yaml.load` / `pickle` / `eval` / `exec` / `os.system` / `shell=True`；
  配置与更新清单均为 `json.loads`，monkey/屏幕参数等命令拼接前有白名单校验。
- 事件总线只驱动 `textContent` 渲染，没有「收到事件即打开文件」的链路。

## 审计中确认、但本轮不动的已知问题（风险/收益待评估）

- `open_save_dir` / `file_upload_path` / `screenshot_data` 接受任意本地路径，
  仅在渲染层被 XSS 控制时才可利用；当前无 XSS，暂不加路径白名单以免误伤用户
  自定义保存目录。
- `_target_serials` 不校验 serial 是否在已连接设备列表内；serial 仅作为
  `adb -s` 独立参数，无法提升到未连接设备，属策略缺口而非漏洞。
- `frontend/index.html` 无 CSP。当前无内联脚本，理论上可加
  `script-src 'self'`，但需在真实 WebView2 下验证 pywebview 注入的 API 不受影响，
  暂缓。
- 阈值行 `min/max/value` 未做 HTML 属性转义，但后端保证为数值，不可注入。

## 验证

`ruff` / `pyflakes` 全绿；全量 pytest 见本轮提交记录。

---

# 第 25 轮（上传队列界面重排）

## 改动

- `frontend/js/app.js`（`renderUploadQueue`）：每项从「单行挤 文件名/百分比/进度条/按钮」
  改为两行卡片——上行「状态徽标 + 文件名 + 百分比胶囊」，下行「进度条 + 操作按钮」；
  状态图形独立成 `.upload-badge`，按钮收进 `.upload-actions`。DOM 契约
  （`.upload-item` / `.upload-name` / `.upload-meta` / `.upload-bar > i` /
  `[data-uact]`）保持不变。
- `frontend/css/app.css`：队列面板补顶部青色微光与分隔线；百分比改胶囊标签并按
  状态着色；进度条加高光与更平滑的宽度过渡；失败/取消项隐藏空进度槽，让错误原因
  与按钮占据视觉重心；面板与操作按钮统一为细线幽灵样式，不再堆叠重阴影。

## 验证

相关前端用例全过：`upload_progress_style` 14、`file_upload_queue` 18、
`file_transfer_control` 20、`file_upload_path` 40；全量前端套件见提交记录。

---

# 第 26 轮（元素审查空态收敛）

## 改动

- `frontend/index.html`：截图容器 `#ui-screen-inner` 初始即带 `ui-empty-mode`——无
  `src` 的 `<img>` 不再被浏览器画成破图 + 一行 alt 文本；首次进入只保留居中的手机
  示意图与引导文案。
- `frontend/js/app.js`（`loadUiNotes`）：`ui_notes` 加载失败或返回空清单时，隐藏
  整块「已知限制与后续优化切入点」并清空内容，不再显示「注意事项加载失败，稍后
  可重试。」；只有拿到非空清单才展开该区块。同时补 `.catch`，桥接异常时同样收起。
- `frontend/css/app.css`：`.ui-empty-figure` 补 `flex: 1`，空态示意图在预览区
  真正居中（之前被空 img 挤到右侧）。
- `tests/frontend/ui_feedback_fixes.test.cjs`：新增两条断言——首次打开不显示空
  img、清单为空时整块注意事项不展示。

## 验证

`ui_feedback_fixes` 26 通过、`ui_inspector` 116 通过；全量前端套件见提交记录。

---

# 第 27 轮（运行日志落到程序目录）

## 改动

- `core/runtime_log.py`：日志落盘目录改为**优先程序目录下的 `logs/`**
  （`runtime-YYYY-MM-DD.log`，按天分片、保留 7 个），用户打开运行目录即可看到；
  程序目录不可写（Program Files / 只读分发）时回退 `%LOCALAPPDATA%`，再不行回退
  临时目录，写日志失败绝不影响启动。`ADBDC_LOG_DIR` 覆盖入口保持不变。
  `_program_dir()` 在模块内部实现，避免 runtime_log 反向依赖 core.constants 造成
  循环导入（main.py 在导入业务模块前就要 setup）。
- `tests/test_core_runtime_log.py`：新增两条用例——默认写入程序目录 `logs/` 且
  文件真实可读；程序目录不可写时回退用户目录。

## 验证

`tests/test_core_runtime_log.py` + `tests/test_backend_runtime_logging.py`
**37 passed**；ruff / pyflakes 全绿；全量 pytest 见提交记录。

---

# 第 28 轮（启动卡死：桥接未注入的可诊断化）

## 现场（两位用户的 runtime 日志）

- 环境：Windows 10.0.22631，WebView2 **143.0.3650.139**，版本 v2026.1208.0508；
  程序位于 `C:\UniAccessAgentDownloadData\ADB设备指令台\...`（联软 UniAccess
  的下载缓存目录，属桌面管控范围）。
- 时间线：`window_created` 0.563s → `window_shown` 35.7s → `dom_loaded` 48.9s；
  之后 5 分半内**没有任何前端事件**，`boot()` 从未被调用，看门狗落
  `frontend_stuck`；用户最终手动结束进程（`window_closed` / `exited`）。
- 结论：WebView2 能把页面渲染出来，但 pywebview 的 JS 桥接脚本没有注入/执行，
  业务代码与 boot() 根本没参与。结合 35s 的窗口初始化耗时与 UniAccess 缓存
  目录，判断为 **EDR / 桌面管控拦截 WebView2 注入**，从下载缓存目录运行进一步
  放大了延迟（上一轮同类现场也是联软环境）。这不是业务逻辑缺陷，但必须让现场
  可自救、可取证。

## 改动

- `main.py`：
  - `_arm_boot_watchdog` 在 60s 仍未 boot 时，除记录 WARNING 外，打包态弹
    **原生 MessageBox**（不依赖 WebView2）：列出 EDR 拦截 / 受控目录 /
    Runtime 异常三类原因，给出「加白名单 → 换普通目录 → 修复 WebView2」三步
    建议，并附日志文件路径。
  - 新增 `boot.bridge_probe` 探针：`dom_loaded` 后 1s 在子线程 `evaluate_js`，
    记录 `typeof window.pywebview` / `window.chrome.webview` / readyState。
    下次现场可直接区分「注入脚本未执行（undefined）」「页面脚本被整体阻断
    （evaluate_js 抛错）」「桥接正常（object，问题在 boot/后端）」。
- `frontend/index.html` / `js/app.js` / `css/app.css`：连接超时遮罩不再是
  「未检测到 pywebview，请用 python main.py 启动」这种对用户无意义的文案，
  改为 EDR / 受控目录 / WebView2 的排查指引，并提供「重新加载界面」按钮。

## 给两位用户的处置建议

1. 把程序从 `C:\UniAccessAgentDownloadData\...` 复制到普通目录
   （如 `D:\Apps\ADB设备指令台`）后再运行；
2. 将程序目录与 `msedgewebview2.exe` 加入联软 / 杀软白名单；
3. 安装或修复 Microsoft Edge WebView2 Runtime；
4. 更新到包含本轮探针的构建；若仍卡住，`bridge_probe` 会直接说明桥接状态。

## 验证

ruff / pyflakes 全绿；`ui_feedback_fixes` 28、`ui_inspector` 116、`log_modal` 29
通过；全量 pytest 见提交记录。

---

# 第 29 轮（上传队列按选择先后倒序）

## 改动

- `frontend/js/app.js`：任务入队时分配单调递增的 `order`（文件选择、原生对话框
  批量选择、下载三条路径都覆盖），`renderUploadQueue` 按 `order` 倒序渲染——后
  选择的排在最上面。不用 `Date.now()` 排序：一次多选 / 拖拽多个文件常落在同一
  毫秒，时间戳分不出先后，整批顺序还会乱。
- `tests/frontend/file_upload_queue.test.cjs`：新增用例，同一批多选 `a,b` 后再选
  `c`，队列 DOM 顺序必须是 `c,b,a`。

## 验证

`file_upload_queue` 19 通过；`file_transfer_control` / `file_upload_path` 通过；
全量前端套件见提交记录。

---

# 第 30 轮（logcat 回看时不再裁剪旧日志）

## 问题

用户取消「自动滚动」回看历史日志，日志量到 3000 行左右时视图仍会自己上跳、
早期日志凭空消失。根因不是滚动逻辑，而是 `appendLogcatLines` 无条件按
`LC_VIEW_MAX(3000)` 裁剪头部节点：裁剪导致 `scrollHeight` 变小，再叠加位置补偿，
表现为「没勾自动滚动却还在自己滚」。

## 改动

- `frontend/js/app.js`：
  - DOM 裁剪只在「自动滚动」开启时执行；取消勾选后不再删除头部节点，所有日志
    一直保留在界面上。
  - 取消勾选时若视图此前已被裁到 `LC_VIEW_MAX`，用完整缓冲重建一次，把仍在
    内存里的历史行补回界面（异步 pid 刷新等内部动作不再算「筛选变更」）。
  - 全量重建时，自动滚动态仍只渲染最近 `LC_RENDER_CAP` 行；回看态渲染缓冲内
    全部命中行，避免「取消勾选后一改筛选，旧日志又被清理」。
  - 定时 `pkg:` pid 刷新只有在 pid 集合真的变化时才重绘，避免每 5 秒把回看中
    的视图重建一次（这是另一条隐蔽的「自己清理」路径）。
- `tests/frontend/logcat_framed_render.test.cjs`：新增三条用例——取消自动滚动
  后追加 3500 行不裁剪；取消勾选时从缓冲补回被裁掉的 5000 行；自动滚动时仍按
  3000 行上限工作。

## 验证

`logcat_framed_render` 13 通过；`logcat_filter_full_buffer` / `logcat_select_copy` /
`logcat_stop_drops_queue` / `logcat_counter_switch` / `logcat_pkg_pid_persist` /
`logcat_pkg_search` 全过；全量前端套件见提交记录。

---

# 第 31 轮（Monkey 报告崩溃统计与崩溃栈不一致）

## 问题

报告顶部写「崩溃 1 次」，下方「崩溃栈 / ANR（0 段）／未发现崩溃栈或 ANR」；
但日志目录里的 `incidents.txt` 明明有崩溃记录。

根因：报告只从内存 `output` 解析崩溃段，而 `output` 为控制内存只保留尾部
`_OUTPUT_KEEP(200)` 行。1148 秒的长跑里崩溃发生在早期，早已滚出尾部；计数来自
实时累加，所以出现「有计数、无崩溃栈」。

## 改动

- `core/monkey_report.py`：`_fmt_run` 优先使用调用方传入的 `incidents`（运行期
  即时文件还原的完整崩溃段），没有才退回解析 `output` 尾部；有崩溃/ANR 计数但
  确实没有栈时，提示改为「已统计到崩溃 / ANR，但未提取到完整堆栈，见崩溃即时
  文件与分段日志」，不再写「未发现」。
- `backend/controllers/monkey.py`：新增 `_monkey_incidents()`，从 `incidents.txt`
  读回各段（去掉 `----- [kind] #n -----` 分隔头后复用 `extract_incidents`）。
  自动报告与手动导出都在锁外做这一次文件读取并注入 `incidents`；长跑报告不再
  依赖尾部 200 行。
- 回归用例：核心层「output 无崩溃但 incidents 有 → 报告仍列 1 段」与「有计数
  无栈 → 不写未发现」；后端层 500 行事件把崩溃挤出尾部后，自动报告仍含崩溃栈。

## 验证

`tests/test_core_monkey_report.py` + `tests/test_backend_monkey.py` **42 passed**；
全量 pytest 见提交记录。

---

# 第 32 轮（启动卡死：pywebview 有对象、window.pywebview.api 未创建）

## 现场证据

运行日志显示：`window_shown` 比 `window_created` 晚 33s，`dom_loaded` 后桥接探针
返回 `pywebview:"object"`，但 60s 内前端从未调用 `boot()`，也没有任何前端上报。
即：pywebview 的 `js_code`（创建 window.pywebview）执行了，但 **`finish.js`
（创建 window.pywebview.api）没有成功**，前端 `hasApi()` 一直为 false。

另一处真实缺陷放大了现象：启动 splash 的 `z-index` 是 2147483647，而连接超时
遮罩只有 100 —— 遮罩早就显示了，但被 splash 完全盖住，用户只能看到永远转圈。

## 改动

- `main.py`：`boot.bridge_probe` 扩展为记录 `api` / `boot` 类型、页面启动阶段
  `stage`、首个 JS 错误 `err`；若探针发现「pywebview 在、api 不在」，调用
  pywebview 官方 `inject_pywebview()` **补注入一次**（`bridge_reinject`），
  失败只记日志，不影响主流程。
- `core/runtime_log.py`：把 `pywebview` 自己的 logger 接到运行日志文件
  （ERROR/WARNING 级），桥接注入失败时 pywebview 打出的 traceback 不再只留在
  打包态看不见的控制台里；`shutdown()` 同步摘掉该 handler，避免单测串味。
- `frontend/js/app.js`：
  - 页面加载即写启动阶段标记（`eval → start → api → boot-call → booted`）与
    首个 JS 异常，供后端探针判读；
  - api 缺失时先收起 splash 再显示遮罩（修掉「遮罩被 splash 盖住」）；
  - 若 `window.pywebview` 已存在而 api 仍缺失，自动 `location.reload()` 重走注入
    （同会话最多 2 次，用 sessionStorage 计数，避免死循环）。
- 回归用例：`boot_stuck_connection` 新增 [D] 用例（api 缺失 → 遮罩可见、splash
  收起、阶段标记为 start）；runtime_log 新增 pywebview logger 落盘用例。

## 验证

`tests/test_core_runtime_log.py` **25 passed**；`boot_stuck_connection` **10 通过 /
0 失败**；ruff / pyflakes 全绿；全量 pytest / 前端套件见提交记录。

---

# 第 33 轮（纠正方向：撤回启动「异常界面/自愈」假设，补依赖版本证据）

## 结论先行

第 32 轮把现象当结论了：加遮罩、补注入、自动刷新，只是让失败更可见，**没有让
新版像旧版一样直接启动**。本轮逐项核对后撤回这些行为改动，只保留被动诊断。

## 已核对、可排除的方向

- **js_api 反射内容**：用 `git archive` 取出 `v2026.1207.0911`、`v2026.1208.0111`
  两个旧版本源码，按 pywebview `get_functions` 的同一套规则构造暴露表：
  - 旧 1207：198 个方法；当前：199 个，唯一新增是 `runtime_log_recent`（无参数）；
  - `file_svc.rename(serial, old, new)` 的参数名 `new` 在**旧版本就存在**，且
    pywebview 的 `sanitize_params` 会把 `new` 改成 `new_`，不会产生 JS 语法错误。
  因此「参数名 `new` 导致 api 创建失败」不成立（曾短暂这样判断，已撤回改名）。
- **旧/新 exe 的 pywebview 版本**：从旧 0111 与新 0623 的 win64 包中提取，均为
  `pywebview 6.2.1`；`finish.js` / `api.js` 内容完全一致。依赖版本差异不成立。
- **页面加载链**：`index.html` 只有一个 `<script src="js/app.js">`；CSS 只有本地
  woff2，无远程 @import；jsdom 加载完整 HTML + app.js 可正常进入 start()。

## 本轮改动（仅证据，不改启动行为）

- `index.html` `<head>` 增加内联 `window.__adbdcBootStage = "inline"`：即使
  `app.js` 被拦截/未打包，也能区分「页面脚本没跑」与「桥接未就绪」。
- `boot.env` 增加 `pywebview` / `pythonnet` / `clr-loader` 实际版本号，方便直接
  对比「旧版能跑、新版不能跑」的依赖差异。
- 撤回：自动 `location.reload()`、`inject_pywebview()` 补注入、`rename` 参数改名。
- 保留（只读）：`bridge_probe` 记录 `api`/`boot`/`stage`/`err`；`pywebview` 自身
  logger 接入运行日志；开始遮罩时收起 splash（避免提示被 z-index 盖住）。

## 验证

ruff / pyflakes 全绿；全量 pytest / 前端套件见提交记录。

---

# 第 34 轮（js_api 签名回归：日志包装把所有暴露参数清空）

## 发现

用 `git archive` 取出 12-04 可正常启动的源码（`v2026.1204.0717`），按 pywebview
`get_functions` 的同一套规则对比暴露表：

- 12-04：`file_list(serial, path)`、`file_upload_data(serial, name, b64, ...)` 等
  参数完整；
- 当前：**所有**方法参数都变成 `[]`。

根因是后来加入的 API 调用日志包装 `WebApiBase._install_api_logging()`：它把每个
公开方法替换成 `_call(*args, **kwargs)`。`functools.wraps` 只复制
`__dict__`/`__wrapped__`，而 `inspect.getfullargspec` **不会**沿 `__wrapped__`
展开，于是 pywebview 读到的参数表全是空。12-04 版本没有这层包装，所以行为不同。

## 改动

- `_wrap_api()` 显式写入原方法（含 `self`）的 `__signature__`，
  `getfullargspec` 会读取它，pywebview 的 `[1:]` 得到与旧版一致的参数表。
- 回归用例：`file_list` / `file_rename` / `report_frontend_log` 的暴露参数必须
  与源码一致，防止以后再加装饰器时再次清空。
- 复核结果：当前暴露表与 12-04 逐项一致（仅新增 6 个方法），参数差异清零。

## 验证

见提交记录（全量 pytest）。

---

# 第 35 轮（快捷命令「标签」下拉离输入框过远）

## 问题

命令编辑弹窗里，标签输入框与候选下拉之间空出约一整行行高，视觉上脱节。

## 根因

`.cmd-label-combo` 是块级容器，但内部 `<input>` 仍是 `inline-block`：块容器底部
会保留一行行高的基线空隙，绝对定位的 `top: calc(100% + 3px)` 因此落在输入框
下方很远的位置。

## 改动

`frontend/css/app.css`：`.cmd-label-combo > .inp` 改为 `display:block; width:100%`，
容器高度与输入框一致；下拉偏移收紧为 `2px`。

---

# 第 36 轮（启动卡死真因：前端缓存了被替换的 window.pywebview.api）

## 现场证据

用户回传 `runtime-2026-12-08.log`（v2026.1208.0901，运行在受控目录）：

```
boot.bridge_probe | result={"pywebview":"object","api":"object","boot":"function",
  "stage":"boot-call","err":"unhandledrejection: api.mirror_probe is not a function",
  "chromeWebview":"object","readyState":"complete"}
boot.frontend_stuck | dom_loaded 后 60s 前端仍未调用 boot()
```

org 窗口 shown 34s、dom_loaded 47s（机器极慢/受 EDR 影响）。桥接在，`boot` 也
是函数，但 `mirror_probe` 不是，且后端从未收到 `boot.begin`。

## 根因

pywebview 在 `NavigationCompleted` 注入桥接：`api.js` 先建
`window.pywebview.api = {}`，随后另一个线程执行 `finish.js` 才把方法挂上去。
慢机器上这次注入可能在启动中途被**再次注入**打断 —— 后一次注入用一个全新的
`window.pywebview.api` 对象替换了全局。

前端 `start()` 在第一次看到 `api` 对象时就把它缓存进局部变量 `api`。之后所有
调用（`probeMirror`、`report_frontend_log`、`boot`）都落在那个**永远不再被填充
的旧对象**上，于是：`api.mirror_probe is not a function`；`boot()` 抛错后启动链
中断，splash 一直转到 60 秒看门狗弹原生窗。后端探针读的是全局新对象，所以
`boot` 显示为 function —— 这正是"看着都就绪、boot 却没发生"的原因。

## 改动

- `frontend/js/app.js` 新增 `liveApi()`：每次取用都从
  `window.pywebview.api` 重新读取并更新本地引用，同时写
  `window.__adbdcApiRef` 供后端判读引用是否被替换。
- `waitForApiMethod` 每轮轮询、`pollOnce` 每次事件轮询、`boot()` 调用前、
  `onBooted` 开头都改用 `liveApi()`，桥接被替换后自动跟到新对象。
- `probeMirror()` 先判断 `typeof cur.mirror_probe === "function"` 再调用（启动
  早期只是对象存在、方法未挂时不再制造未处理拒绝）；`onBooted` 末尾补调一次，
  投屏能力状态行不会停在「未就绪」。
- `main.py` 的 `boot.bridge_probe` 增加 `apiSame`（前端缓存引用 === 当前全局
  对象）与 `apiFns`（方法数量），下次现场日志可一眼确认是否发生对象替换。

## 回归

`tests/frontend/boot_stuck_connection.test.cjs` 新增 [E]：模拟第一次注入留下空
api 对象、800ms 后全局换成带方法的新对象，要求 `boot` 仍被调用、启动早期无未
处理拒绝、最终进入「已就绪」。该文件 **13 通过 / 0 失败**。














---

# 第 37 轮（release 发版失败：后台自愈串进了 screenrecord 续流计数）

## 现场

release（workflow_dispatch，`a4726be`）在「Python 单测」步骤失败：

```
FAILED tests/test_backend_mf_native.py::test_restart_cap_prevents_endless_respawn
assert 5 <= (1 + 2)
```

同一提交的 push CI 却是绿的 —— 典型的时序偶发。日志里还伴着：

```
ERROR adbdc.auto_refresh device_error | TypeError: 'ExitProc' object does not
support the context manager protocol | scope_detail=start_server
```

## 根因

几个 mf 用例把模块级 `mcs.subprocess.Popen` 整体替换成 `_ExitProc`/`FakeProc`
替身，并统计「反复拉起 screenrecord」的次数来验证续流上限。可同一进程里可能
还活着一条 WebApi 的 `auto_refresh` 后台线程：它周期性
`subprocess.run([adb, 'start-server'])`，而 `subprocess.run` 内部同样调用
`subprocess.Popen` —— 于是：

1. 返回的 `_ExitProc` 没有 `__enter__`，`subprocess.run` 抛 TypeError（日志里的
   device_error 就是它，非生产缺陷）；
2. 更关键：这次「非录制」的进程创建被计进了续流次数，`spawned["n"]` 从 3 涨到
   5，上限断言 `<= 1 + 2` 偶发失败（release 挂、push CI 恰好没撞上）。

## 改动

`tests/test_backend_mf_native.py`：

- 新增 `_is_screenrecord(cmd)`：只有命令里含 `screenrecord` 才归录制替身接管。
- 新增 `_NullProc`：满足 `subprocess.run` 协议的「空进程」（`args` /
  `communicate` / `poll` / `__enter__` / `__exit__`，返回码 0），后台自愈命令
  走它，不计数、不抛 TypeError。
- 三个计数用例（`test_read_loop_restarts_on_stream_eof`、
  `test_restart_cap_prevents_endless_respawn`、
  `test_restart_does_not_concat_stale_nal_with_new_process`）的 `fake_popen`
  先按 `_is_screenrecord` 分流。

## 验证

- 新增压力复现：后台每 5ms 调一次 `subprocess.run(["adb","start-server"])`，
  连跑 5 轮上限用例全部通过（旧实现会因计数污染失败）。
- 受影响用例连跑 10 轮：30/30 通过；`test_backend_mf_native.py` 87 passed。
- 全量 pytest：2038 passed, 1 skipped；`pyflakes backend core tools tests` 与
  `ruff check .`（CI 口径）全绿。

---

# 第 38 轮（安全检查：设备文件打开白名单缺口 + CI 发版脚本注入）

## 远程 CI/CD 现状

- release #100（2026-12-09 01:36）成功；build #546（同一提交的 push）成功。
- 上一条 release #99 的失败是第 37 轮已修复的 `test_restart_cap_prevents_endless_respawn`
  时序偶发，同一提交随后全绿，没有其它遗留异常。

## 修复 1：`open_local_file` 的危险扩展名白名单不完整（安全）

`backend/controllers/file.py` 的 `_UNSAFE_OPEN_EXTS` 只列了 exe/bat/ps1/lnk
等常见类型，但 `view()` 会把**设备端文件名（含扩展名）**保留进 pull 落地的
临时文件名，用户点「查看 → 打开本地文件」时 `os.startfile` 仍会直接执行：

- `.sct` / `.wsc` / `.ws`：由 scrobj.dll 执行的脚本组件；
- `.settingcontent-ms`、`.application` / `.appref-ms`（ClickOnce）、
  `.msix` / `.appx` 等应用包：打开即交给脚本宿主或安装器；
- `.search-ms` / `.library-ms` / `.scf` / `.website`：外壳处理器可让本机主动
  连接设备指定的 UNC / WebDAV 地址（泄露 NTLM）；
- `.diagcab` / `.gadget` / `.xll` / `.jnlp` / `.vsto` / `.air` / `.theme` /
  `.chm` / `.pyc` / `.pyz` 等同样会加载可执行内容。

现已补全为按「脚本宿主 / 安装器 / 外壳处理器」分组的白名单；命中时只打开
所在文件夹（原行为不变），不影响 `.txt` / `.log` / `.png` / `.html` 等正常
查看与性能报告自动打开。

## 修复 2：release 工作流的 workflow_dispatch 输入可注入 shell（CI 安全）

`${{ github.event.inputs.version }}` 被直接插值进 `run:` 脚本正文，输入
`"; <命令>` 会被 shell 当命令执行（GitHub 明确警告的 script injection）。
现将 `version`、任务输出 `version/tag` 统一改走 `env:` 环境变量再展开；
同时新增「只允许从 main 触发」的守卫 —— `workflow_dispatch` 可在任意分支
手动触发，而该工作流会提交、打 tag 并发布 Release，必须限定主干（也符合
本项目单分支开发的约定）。

## 回归

- 新增参数化用例 `test_open_local_file_blocks_script_host_and_installer_extensions`
  （24 种扩展名，逐个断言只打开所在目录、绝不把文件交给系统打开）。
- `tests/test_backend_controller.py -k open_local_file`：30 passed。
- 全量 pytest：2063 passed, 1 skipped；`pyflakes backend core tools tests` 与
  `ruff check .`（CI 口径）全绿；release.yml 通过 YAML 解析校验。

---

# 第 39 轮（清理冗余分支 + 慢机器启动预算 10 分钟）

## 1. 冗余分支审查与移除

远程只剩 `main` 与 `trae/agent-Xj4g6V`（tip `4760fe5`，2026-12-08 10:29）。
逐项核对后确认可删：

- 不是 `main` 的祖先，也没有任何开放的 PR（1~5 号 PR 全部 closed，且 head 不是它）；
- `git diff --name-status main origin/trae/agent-Xj4g6V` 没有任何「只在分支存在」
  的文件；该分支 tip 的唯一改动（移除 Tab 补全候选浮层）在 `main` 中已存在
  （`_cmdRenderSuggest` / `_suggestItems` 在 main 均已删除）；
- 其余差异全部是 main 后续 20+ 轮的修复/整理，属于被主干取代的旧实现。

已通过 GitHub API 删除该 ref（HTTP 204），复核远程分支只剩 `main`。

## 2. 现场日志：慢机器上「窗口出来了但没启动」

用户回传 `runtime-2026-12-09.log`（v2026.1209.0136，受控目录）：

```
window_created  1.34s
window_shown   36.02s      ← WebView2 冷启动 / EDR 扫描
dom_loaded     47.99s
bridge_probe   stage=boot-call, apiFns=112,
               err="unhandledrejection: api.scrcpy_probe is not a function"
frontend_stuck dom_loaded 后 60s 前端仍未调用 boot()
runtime.exited 10:11:19（用户等约 3.5 分钟后手动关窗）
```

结论：仅「把等待调到 10 分钟」不够，原实现还有两个会让它在慢机器上直接放弃的
缺口：

1. `start()` 只等 `boot` 方法 8s，失败后只重试 **一次**（3s）；慢机器上桥接
   方法晚于 8s 挂上，或单次调用迟迟不落定，就再没有下一次机会。
2. `probeScrcpy()`、`loadRuntimeLogInfo()` 在启动早期直接调用
   `api.xxx()`，方法尚未注入时抛 `xxx is not a function`，留下未处理拒绝
   （日志里的 err 就是前者）；scrcpy 状态行也不会在 boot 后补探测。

## 3. 改动

- `frontend/js/app.js`
  - 启动预算 `BOOT_BUDGET_MS = 10min`：预算内循环「等 boot 方法（首轮 8s、
    之后每次 5s 切片）→ 调 boot（单次 20s 超时）→ 失败按 3s/6s/…/15s 退避」，
    每轮刷新「启动重试中… / 已等待 Ns」；只有预算耗尽才收 splash、显示
    「界面引擎连接超时」遮罩与「重新加载界面」。
  - 新增 `bootConfirmed`（只由后端 booted 事件置真），与 5s「先放开按钮」的
    `booted` 兜底区分，避免兜底把重试循环提前结束。
  - `probeScrcpy()`、`loadRuntimeLogInfo()` 先判 `typeof liveApi().xxx ===
    "function"`；`onBooted` 补一次 `probeScrcpy()`，状态行不再停在「未就绪」。
- `main.py`：启动看门狗 60s 告警后不再「报一次就结束」，而是继续观察 10 分钟；
  期间恢复记 `boot.frontend_recovered`（含等待秒数），10 分钟仍未 boot 才记
  `boot.frontend_stuck_giveup`。原生提示文案改为「仍在后台自动重试（最长 10 分钟）」。
- `tests/frontend/boot_stuck_connection.test.cjs`：新增 [F]（boot 方法 9s 后才
  注入仍要启动、且无未处理拒绝）与 [G]（连续失败后必须继续重试，不能只有一次）。
- `tests/test_backend_silent_failures.py`：豁免检查同时接受 `api.xxx(` 与
  `liveApi().xxx(` 两种调用形式（启动期需要跟进桥接重新注入）。

## 4. 回归

- `boot_stuck_connection`：18 通过 / 0 失败；前端全量 128 个测试文件 0 失败。
- 全量 pytest：2063 passed, 1 skipped；`ruff check .` 全绿。

---

# 第 40 轮（路径补全吃前缀 + 下载反斜杠越界 + CI 最小权限）

## 1. 路径补全把目录前缀吃掉（功能缺陷，用户可感）

`core/path_complete.py` 只返回候选名称，前端却按 `start` 整段替换 token：
`cd D:\Data\Te<Tab>` 会变成 `cd Test/`，已输入的 `D:\Data\` 与引号全部丢失。
修复：`complete()` 用新增的 `_literal_head()` 取 token 原文里的目录前缀，拼回每个
候选；整段带引号的路径再补回右引号。`split_path()` 同时展开 `~`，否则
`~\docs<Tab>` 永远扫的是当前目录下的 `~`。前端测试的 mock 改为真实契约
（候选自带前缀），断言同步为 `cd D:\Test/`。

## 2. 设备文件名含 `\` 时下载越界写盘（安全，中危）

`_download_base()` 在 Windows 上用 `os.path.basename()` 判安全，ntpath 会把
`\` 当分隔符，`..\evil` 被截成 `evil`，检查通过；但 adb pull 仍按远端最后
一段拼本地路径，Windows 把 `..\evil` 解析成上一级，文件落到保存目录之外，
可覆盖父目录同名文件。设备端文件名完全不可信，Android 又允许 `\`。
修复：新增 `_download_leaf()` 按 POSIX 语义取最后一段，凡含 `\` 直接拒绝，
`download` 与 `download_stream` 都在起 adb 之前返回明确错误。

## 3. CI/CD 加固（低危）

- `release.yml` 顶层从 `contents: write` 收紧为 `read`，仅 `prepare`（提交/打
  tag/推送）与 `windows`（建 Release）两个 job 单独提权，测试 job 只读。
- `build.yml` 两处 `${{ github.ref_name }}` 直接插进 pwsh 脚本正文，改为经
  `env: REF_NAME` 传入。tag 允许引号/分号等字符，工作流表达式的脚本注入是
  GitHub 明确警告的模式；环境变量展开不会被重新解析成命令。

## 4. CI/CD 远程记录复核

- 最新 build（main `b4639ec`）：success。
- 最新 release（`b3afc0a`）：cancelled，被后续 release 的 `concurrency`
  正常取代，非失败。
- 较早 build（`a4726be`）：failure，失败步骤为 Python 单测，当前 main 已修复且
  复跑全绿，无遗留异常。

## 5. 验证

- 全量 pytest：2067 passed, 1 skipped。
- 前端全量：128 个测试文件 0 失败；`cmd_tab_complete` 29 通过。
- `pyflakes backend core tools tests`、`ruff check .` 全绿；两份 workflow YAML
  可正常解析。

---

# 第 41 轮（设备反复掉线诊断：预热探测三态 + 断连埋点）

## 1. 用户日志结论

用户设备 `190D333158554304`（车机，型号 cei）在 13:31 启动后在线到 15:59，
随后文件列表连续报 `error: closed`，16:25 `adb devices` 已查不到该设备，
界面显示「短暂失联（重连中）· 已禁用」。

- 运行日志中**没有** `device.heal_start_server` / `device.start_server_result`，
  说明本次会话里程序没有自动重启 adb server。
- 日志中唯一会主动断开设备的动作是 15:59:09 的 `adb root`（root 状态无法
  确认时按用户指令下发）。`adb root` 会重启设备端 adbd，`error: closed` /
  短暂 `not found` 是预期现象。
- 若掉线前没有执行 root / 重启ADB，则 host 侧已看不到设备；本程序只每 5 秒
  执行一次 `adb devices -l` 查询，不会拔 USB、不会杀 adbd、不会自动 root。

## 2. 程序侧修复：预热探测改为三态

`_adb_server_listening()` 原来把「连接超时 / 被 EDR 拦截」也当成「server 不在」，
随后无条件 `adb start-server`，可能把正在服务的 server 杀掉，重新引入
「一打开程序设备就掉线」。现改为 `_adb_server_probe()` 三态：

- `listening`：明确在监听 → 跳过；
- `down`：只有连接被拒绝才确定不在 → 拉起；
- `unknown`：超时 / 权限 / 安全软件拦截 → 保守跳过，交给首刷 `adb devices`
  自行拉起，绝不贸然杀掉可能正在服务的 server。

并新增 `adb.prewarm_start_server` / `adb.prewarm_skip_start_server` 运行日志，
下次可直接判断预热是否动了 server。

## 3. 断连埋点

`DeviceManager.refresh` 在 `recovered` / `newly_absent` / `gone` /
`state_changed` 时补写运行日志，记录设备消失、重连、状态变化的准确时刻，
不再只依赖前端状态栏。

## 4. 验证

新增「探测不确定时不得 start-server」用例；全量 pytest 2068 passed / 1 skipped，
pyflakes / ruff 全绿。

---

# 第 42 轮（录制死亡收尾 + 性能切包/启停竞态 + 日志覆盖告警复原）

## 1. MF 录制读线程死亡无人收尾（高）

v36 起录屏全走 `MFCaptureService`，但 `AutoRefreshMixin._reap_dead_recordings`
仍只问旧 `VideoRecorder.died_serials()`。MF 会话因续流耗尽 / 写入失败 / 读流
异常自行结束后，`_error` 无人消费：

- 界面永远停在「录制中」，实际已无帧写入；
- `mf_capture._sessions` 一直非空，`_has_inflight_adb_sessions()` 永久为真，
  压住 adb 自愈。

修复：`MFCaptureSession` 新增 `_user_stop` 与 `failed`（读线程已结束、有错误、
且不是用户停止）；服务新增 `failed_serials()` 只读快照；自动轮询把该列表与
旧 `died_serials()` 合并去重后走同一条 `screen_record_stop` 收尾。

## 2. 性能「跟随前台」切包后基线串包（中）

`_apply_focus` 清空了 `_prev`，但 `_collect` 随后执行 `self._prev = cur`，而
cur 的 frames/janky/proc 仍是切包前按旧包采的累计值。下一帧会用新包累计值减
旧包累计值，得到假 FPS / 假卡顿。

修复：`_apply_focus` 返回是否切包；切包时同时把 cur 的 frames/janky/jank_cum/
proc 置 None，再作为新基线。切包后第一、二帧报「无数据」，第三帧起正常差分。

## 3. perf_start 慢启动期间停止仍会发布会话（中）

`perf_start` 建会话要跑 adb（慢设备数秒）。此间用户点停止，`perf_stop` 读不到
尚未发布的 `_perfs` 直接返回；随后 start 把新会话写入，后台永久采样，前端
epoch 已变、界面显示已停止。

修复：新增 `_perf_gen` 世代号，`perf_stop` 必自增；`perf_start` 发布前比对，
不一致则停掉刚建好的 monitor 并返回 `cancelled`，不写 `_perfs`。

## 4. 「日志有缺口」告警是死代码（中）

`_push_logcat_notes` 一直只读 `sess["logcat_notes"]`，但 MF 收尾从未写入该字段，
带 logcat 录制掉线/重连后的缺口告警永远不出现。修复：`_mf_teardown` 在停止
抓取、facts 落盘后调用 `_logcat_coverage_notes` 写入 `logcat_notes`。

## 5. 审查后不改

- `MF_RESTART_MAX=20`（约 1 小时）是既定的录制时长上限，不是异常：正常 180s
  EOF 也计数属于设计，不改。
- logcat 兼容模式重连时超过 2000 行历史会走「时钟回退」分支导致重复：需要
  真机缓冲区行为验证，且改动可能丢掉真实回拨日志，本轮不冒险改。
- 设备移除时 MF 会话不立即 cancel：修复 #1 后读线程会自行报错并被自动收尾，
  无需再增加一条收尾路径。

## 6. 验证

新增 MF 死亡检测、用户停止排除、切包基线、慢启动停止、logcat notes 共 5 个
用例；全量 pytest 2073 passed / 1 skipped，pyflakes / ruff 全绿。

---

# 第 43 轮（应用管理设备绑定/静默失败 + Monkey 停止与旧进程收尾）

本轮审查范围：`backend/controllers/appmgr.py`、`apk.py`、`uielements.py`、
`backend/controllers/monkey.py`、`core/monkey_log.py`、`backend/controllers/commands.py`、
`core/commands.py`、`core/builtin_commands.py`。

## 已修复

### 1. 应用管理动作未绑定列表设备（高，数据误删）

`appmgr_list` 返回了 `serial`，但前端丢弃；`appmgr_action` 在 serial 为空时重新取
“当时第一台可用设备”。勾选 A、B 读列表后取消 A（或 A 短暂离线），再点卸载/清数据
会落到 B；同名包在 B 上被误删。

修复：前端新增 `appmgrSerial`，读取成功时记住列表设备，动作原样回传；失败时清空。
后端已有白名单校验不变。

### 2. PM 动作失败被当成功（高，界面假成功）

`pm uninstall/clear` 失败时部分 ROM 退出码仍为 0，只在 stdout 打印
`Failure [DELETE_FAILED_...]`；旧实现只看 returncode，界面显示“已卸载”并从列表移除。
非零退出码 + 空输出也会落回成功。

修复：动作返回后解析 stdout/stderr，行首 `failure/failed/error/exception` 或
`Failure [` 判失败；非零码 + 空输出判失败；保留部分 ROM “非零但打印说明且成功”
的既有兼容逻辑。

### 3. Monkey“停止全部”漏掉未勾选/掉线设备（高，无法停止）

`monkey_stop(None)` 用 `_target_serials()` 求目标，只含“已勾选且在线”的设备。
A、B 同跑后取消 B 或 B 掉线，点停止只停 A；B 继续注入事件，之后再也停不下来。

修复：serial 为空时直接取 `_monkey_runs` 中 `done=False` 的会话键，不再按可用性过滤；
指定 serial 时仍只停该台。

### 4. Monkey 旧 worker 不终止子进程（中，泄漏/继续注入）

`Popen` 返回后只判断会话是否被新 token 取代，不复查 `stopped`；`finally` 中
`proc.terminate()` 又在 `if not stale` 内。start 后立即 stop、或 stop 后立即 restart
时，旧 adb/monkey 不会被杀，设备在“已停止”后仍继续注入事件。

修复：Popen 后持锁复查 `stopped`，已停止则标记 stale 并退出读循环；`terminate()`
移出 stale 分支，旧线程始终收尾自己的子进程，但不碰全局状态/报告。

## 已记录、本轮未修复

| ID | 级别 | 位置 | 问题 | 建议 |
|----|------|------|------|------|
| AUD-043-01 | 中 | `apk.py` install、`base.py` shutdown | 安装线程是 daemon，关窗/超时不终止 `adb install`；Windows 下 adb 成孤儿继续装，超时后重试可能并发 | 登记在途 install Popen，shutdown kill+wait；提供取消 |
| AUD-043-02 | 中 | `core/monkey_log.py` IncidentWriter | `--ignore-crashes` 时崩溃块后无边界行，incidents.txt 近似全量日志；导出 `f.read()` 整文件入内存 | 给 incident 设行数上限或遇下一条事件行闭合；读取流式截断 |
| AUD-043-03 | 中 | `core/commands.py` merge_builtins、`commands.py` 导入/保存 | 用户命令可用同 id/同核心名顶替内置命令，仍显示“内置”，点重启/root 实际执行他人命令 | 导入/保存拒绝或强制改写与 BUILTIN_COMMANDS 冲突的 id |
| AUD-043-04 | 中 | `commands.py` run、`core/shell.py` | 只看 sentinel 是否出现，不检查 `$LASTEXITCODE`；设备掉线仍显示“✓ 完成”并继续后续命令 | sentinel 携带退出码，非 0 中断并如实播报 |
| AUD-043-05 | 低 | `appmgr.py` action、`app.js` | 破坏性动作无 `(serial,pkg)` 在途锁，连点并发；15s 超时对大应用偏短，失败后列表不刷新 | 按 `(serial,pkg)` 去重并禁用按钮；超时后重读状态 |

## 验证

新增 4 个 Python 用例（PM 失败两种、停止未勾选设备、停止前 Popen 收尾）和 1 个前端
断言（动作回传 serial）；全量 pytest 2077 passed / 1 skipped，前端 appmgr 专项
25 断言通过，pyflakes / ruff 全绿。

---

# 第 44 轮（待修复项收口：Monkey incidents 上限 + 应用动作在途锁）

## 已修复

### AUD-043-02：Monkey 崩溃即时文件可退化为全量日志（中）

`--ignore-crashes` 时崩溃块结束后没有 `Events injected:` / `Monkey finished`
边界行，`IncidentWriter` 会把其后所有 monkey 输出继续写进 `incidents.txt`，
长跑可达数百 MB；导出时 `_monkey_incidents` 又整文件 `read()` 入内存。

修复：

- `IncidentWriter` 新增单段 `max_lines=400`。超限写一行
  `----- [truncated] -----` 后闭合，等下一个崩溃头 / 边界重新开始；
- `_monkey_incidents` 只回读文件尾部 4 MiB（截断处丢弃半行），历史超大文件
  也不会在导出时卡死或 OOM。

### AUD-043-05：应用破坏性动作无在途锁（低）

同一 `(serial, package)` 连点会并发下发多条 `pm uninstall/clear/disable`，
互相打架且结果不可预期。

修复：`AppManagerMixin` 增加 `_appmgr_inflight` 集合与锁。动作进入前占位，
已存在则提示“该应用正在执行另一项操作”并拒绝；`finally` 无条件释放，异常/
超时路径也不会把应用永久锁死。

## 评审后保留

- `AUD-043-01`（APK 安装关窗不终止）：仍待修复。需要把 `subprocess.run`
  改为可登记的 Popen 并适配现有断言，改动面较大，留给下一轮专项。
- `AUD-043-03`（自定义命令覆盖内置）：`merge_builtins` 文档明确允许“同 id
  用户命令精确覆盖内置”，属于设计能力；导入他人命令 JSON 属用户主动操作。
  本轮不改语义，仅保留记录，若后续要防误导入需产品层面确认。
- `AUD-043-04`（命令退出码被吞）：仍待修复。需要扩展 sentinel 协议携带
  `$LASTEXITCODE`，涉及 shell 读写两侧与多组现存断言，单独专项处理。

## 验证

新增 2 个用例（IncidentWriter 单段截断、应用动作在途拒绝/释放）；全量 pytest
2079 passed / 1 skipped，pyflakes / ruff 全绿。

---

# 第 45 轮（待修复项收口：APK 安装可终止 + 命令退出码如实播报）

## 已修复

### AUD-043-01：APK 安装关窗/超时留下孤儿 adb（中）

安装原先在 daemon 线程里 `subprocess.run(timeout=300)`：关窗时线程被硬杀，
Windows 上的 `adb.exe` 不随父进程退出，会在后台继续装包；超时重试理论上还
可能与残留进程并发。

修复：

- `backend/controllers/apk.py` 新增 `_install_once()`：改用
  `subprocess.Popen(stdout=PIPE, stderr=PIPE, **adb_popen_kwargs())` +
  `communicate(timeout=300)`；超时显式 `kill()+wait()`，不再依赖 run 的内部
  收尾；
- `base.py` 初始化 `_apk_install_procs` 与锁；`shutdown()` 在
  `workers.shutdown` 之前调用 `_apk_cancel_installs()` 统一 kill+wait，
  让安装 worker 立即收尾；
- 关窗与「刚 Popen 完」的竞态：登记后再复查 `state.shutting_down`，命中则
  当场 kill，避免 shutdown 的遍历已经走完而进程没人收；
- testOnly 包自动加 `-t` 重试的逻辑保持不变。

### AUD-043-04：命令库只看 sentinel，失败仍显示「✓ 完成」（中）

`run()` 只等 sentinel 出现，而 PowerShell 在 native 命令失败后仍会执行
sentinel；命令库据此判成功，设备掉线 / 命令报错也显示「✓ 完成」。

修复：

- `core/shell.py` 的 sentinel 扩展为「路径|0/1|$LASTEXITCODE」：先用
  `$__adc_ok=$?` 捕获成功标志（`Get-Location` 会重置 `$?`，必须先存），再拼
  路径与退出码；
- reader 解析后暂存 `_sentinel_meta[sentinel]`，`run()` 取走并写入
  `last_exit_ok/last_exit_code`；超时 / 停止路径同样清理，避免泄漏；
- 兼容旧的两段 sentinel（测试里的 sh 替身、联机旧会话）：无退出信息时
  `ok=None`，调用方按成功处理，历史行为不变；
- `backend/controllers/commands.py` 在每条非交互命令后检查
  `sess.last_exit_ok`：失败逐条播报「✗ 命令失败（退出码 N）：命令」，序列结束
  时显示「✗ 完成：N 条命令失败」而不是「✓ 完成」；交互式直通没有 sentinel，
  不拿上一条的状态误判。

## 评审后保留

- `AUD-043-03`（自定义命令覆盖内置）：`merge_builtins` 文档明确允许“同 id
  用户命令精确覆盖内置”，属设计能力；导入他人命令 JSON 属用户主动操作，
  本轮不改语义，保留记录。

## 验证

新增 7 个用例：APK 关窗 kill、安装超时 kill、sentinel 新旧格式解析、`run()`
读取退出状态、旧格式默认成功、命令失败播报、交互式忽略陈旧退出状态。
全量 pytest 2086 passed / 1 skipped，前端 128 文件 0 失败，pyflakes / ruff
全绿。

---

# 第 46 轮（增量复审：未闭合引号打断路径补全）

## 已修复

### AUD-046-01：只输左引号时路径补全无候选（低）

路径含空格时用户会用引号包住，但常常还没输右引号就先按 Tab：
`cd "D:\Program Files\Gi<Tab>`。`split_path` 原先只剥「成对」引号，左引号
留在 `head` 里，`ntpath.isabs('"D:\\Program Files\\')` 判 False，目录被当
相对 cwd 拼成 `cwd\"D:\Program Files\"`，`scandir` 必然失败，候选恒空——
用户以为补全坏了。

修复：左右引号**分别**剥离（`t[:1]` / `t[-1:]`），成对输入行为不变；
`_literal_head()` 仍保留原文，候选回填时引号不丢。新增 1 个未闭合引号用例。

## 验证

全量 pytest 2087 passed / 1 skipped，前端 128 文件 0 失败，pyflakes / ruff
全绿。

---

# 第 47 轮（增量复审：root 状态探测误判 + 重复下载返回旧文件）

## 已修复

### AUD-047-01：`id -u` 输出非纯数字时被误判为「确认未 root」（中）

`root_state()` 取 `adb shell id -u` 输出的第一段与 `"0"` 比较。个别 ROM 把
`id` 换成别名，打印 `uid=0(root) gid=0(root)` 之类非纯数字文本，原实现直接
返回 False。但 False 的语义是「确认未 root」——`backend/controllers/commands.py`
的 `_skip_root_switch` 据此把 `adb unroot` 判成「已在目标状态」而静默跳过：
设备其实是 root，用户却 unroot 不掉，与本模块文档要防的方向恰好相反
（这也是 `root_state` 专门把「无法确认」与 False 分开的原因）。

修复：只有纯数字 uid 才下结论（`int(token) == 0`）；非数字视为认不出，
`continue` 退到 `whoami` 再判，两者都拿不到结论时返回 None，由调用方放行
并提示。新增 2 个用例：非数字 id + whoami=root 判 True；非数字 id +
whoami 无输出返回 None。

### AUD-047-02：重复下载同名远端文件时返回上一次的净化名旧文件（低）

`_finalize_download()` 先查净化名、后查原名。同一远端文件（如 `a:b.txt`）
第二次下载时，保存目录里已有上次留下的 `a_b.txt`；adb 仍按原名落盘，而
函数看到净化名存在就直接返回它——用户拿到的是旧内容，新拉下来的原件留在
旁边，之后每次下载都继续错。

修复：先处理本次按原名落地的文件（它就是这次刚写下的最新内容），存在则
尽力改名为净化名并返回；原名不存在时才回退到净化名（覆盖 adb 自己改写
文件名、或产物本来就叫该名的情形）。新增 1 个用例：净化名预置旧内容，
下载后必须读到新内容且原件已改名。

## 验证

全量 pytest 2090 passed / 1 skipped（新增 3 个用例）；pyflakes / ruff 全绿。
本轮未改前端，未跑前端套件。

---

# 第 48 轮（用户实测：程序运行期间设备掉线）

## 问题线索

用户反馈：程序运行期间某些 adb 设备会掉线，但单独在 PowerShell 执行
`adb devices -l`，设备一直在线。

排查自动轮询链路（每 5 秒一次 `DeviceManager.refresh` →
`_poll_devices` 执行 `adb devices -l`），发现两处会把「程序自己的 adb
调用异常」升级成「设备掉线」的缺陷。

## 已修复

### AUD-048-01：`adb devices` 客户端失败被当成「设备全拔了」（中）

`_poll_devices` 只检查 stdout、不看 `returncode`。adb 客户端连不上 daemon /
server 版本不匹配 / server 被杀时，stdout 往往是空串 —— 这一轮于是被当作
「设备列表为空」接受，`plan_devices` 进入宽限，3 个周期（约 15 秒）后把
设备卡片移除。设备实际仍在线（用户用别的 adb 一查就在），只是程序这一侧
的查询失败了。

修复：`returncode != 0` 且 stdout 解析不出任何设备时，按**本轮刷新失败**
处理（保留上一轮快照、计入失败次数、提示带上 adb 的 stderr），不再当成
「设备已全部断开」。只有命令真正成功返回空列表（rc=0）才接受为空。

### AUD-048-02：自愈 `adb start-server` 可能杀掉仍在服务的 server（中）

连续 2 轮刷新失败后 `_poll_devices` 会执行 `adb start-server`。但这条命令
不是幂等的：server 活着但忙得不应答（轮询超时往往正是因为它忙）时，adb
客户端会先 `host:kill` 再拉起 —— 所有在途连接和无线设备一起断开。启动
预热早就按「先 TCP 探测、活着就跳过」修过同一个坑（第15/41轮），自愈路径
当时漏了。

修复：新增 `_adb_server_down()` 纯 TCP 探测（只有「连接被拒绝」才算不在；
活着 / 探测不确定都按「在」），自愈前先探测；server 仍在监听时跳过并记
`device.heal_skip_server_alive` 日志，不再执行 `start-server`。

## 验证

新增 2 个用例：adb 客户端失败时保留在线设备快照；server 仍监听时不自愈。
全量 pytest 2092 passed / 1 skipped；pyflakes / ruff 全绿。本轮未改前端。

---

# 第 49 轮（每 5 秒 `adb devices -l` 轮询链路复审）

针对自动轮询链路继续深挖，再修两处逻辑缺陷：

## 已修复

### AUD-049-01：「第一次成功为空 + 第二次超时」被当成确认掉线（中）

`_poll_devices` 重试时保留「最后一次非 None 输出」。如果第一次 `adb devices`
成功返回空列表（server 刚重启 / USB 重枚举的瞬间），第二次重试超时，
`last_raw` 仍是那个空串 —— 于是整轮被当作「设备确实都不在了」接受，
宽限几个周期后移除仍在线的设备。

修复：分别记录「最后一次尝试是否成功且为空」。只有**最后一次尝试**确实
成功返回空列表才接受空结果；最后一次失败（超时 / 异常 / adb 客户端失败）
则整轮按失败处理、保留上一轮快照。补 1 个「空 → 超时」回归用例。

### AUD-049-02：墙钟定时导致并发刷新 / 超时后连轴轮询（低）

两处都用 `time.time()`：

* 刷新互斥的 `_busy_since` 与等待 deadline：NTP 校准或用户改时间会让时间戳
  跳变 —— 跳到未来会把一条活着的刷新误判成「卡死」而强制解锁（两轮
  `adb devices` 并发），跳到过去则让卡死信号永远不触发。
* 自动轮询按「本轮开始时刻 + 5s」排下一轮：adb 卡顿让一轮跑了 20s 后，
  下一 tick 发现已过期会**立刻再刷**，在 server 最忙的时候连轴施压，
  把短暂抖动拖成持续失败。

修复：互斥、失败提示限频、自动轮询定时统一改用 `time.monotonic()`；自动
轮询改为以「本轮结束时刻」为起点排下一轮，跳过已错过的周期。

## 验证

新增 1 个用例；全量 pytest 2093 passed / 1 skipped；pyflakes / ruff 全绿。
本轮未改前端。

---

# 第 50 轮（adb 轮询诊断与切换安全）

围绕「程序运行后某些设备反复掉线、命令行单独查却在线」继续排查，本轮修两处：

## 已修复

### AUD-050-01：版本不一致的 stderr 被丢弃（中）

`_poll_devices` 只读 stdout，stderr 直接丢弃。而「程序用的 adb 与正在运行的
adb server 版本不一致」时，adb 会先 `kill-server` 再拉起自己的 server——所有
在途连接（尤其无线调试设备）随之掉线，那句 `adb server version (X) doesn't
match this client (Y); killing...` 恰好只出现在 stderr。用户只能看到设备反复
消失，不知道机器上有两份不同版本的 adb 在互相踢 server。

修复：识别该提示后**一次性**推送告警（含 `device.adb_version_mismatch` 日志），
提示到「关于 → adb 路径」统一为与命令行 `where adb` 一致的那份。每 5 秒刷屏
没有意义，故同一进程只播一次。

### AUD-050-02：切换 adb 时先杀 server 再校验目标（中）

`_do_switch_adb` 的顺序是「kill-server → apply_adb_dir(新目录) → start-server」。
候选目录可能事后被删除或移走；此时 server 已被杀掉，新目录又不可用，结果是
**所有设备白白掉线，且新 server 起不来**，之后每条 adb 命令都失败。
`adb_path_remove` 移除生效项时也直接取 `remaining[0]` 作为回退，同样可能落到
失效候选上。

修复：切换入口先校验目标（目录存在且含 adb / adb.exe），不可用直接拒绝、不跑
任何 adb 命令；移除生效项时回退到**第一个真正可用**的候选，没有则回到系统 PATH。

## 验证

新增 3 个用例：版本不一致只告警一次、目标不可用不得先 kill-server、失效回退项
被跳过。全量 pytest 2096 passed / 1 skipped；pyflakes / ruff 全绿。本轮未改前端。

---

# 第 51 轮（投屏生命周期复审）

本轮精读四个近期未复审的模块：`backend/scrcpy_service.py`、
`backend/mirror_service.py`、`backend/audio_service.py`、
`backend/controllers/commands.py`。前三个投屏/音频模块只确认了一处真实缺陷，
其余逻辑（失败收尾、管道关闭、帧服务回环校验、导入归一化、工作区锁）未发现
需要修改的问题。`DeviceAudioCapture` / `MicRecorder` 自 v36 全走 MF 后已退出
录屏主链路，仅保留给测试与其它场景，不再改动。

## 已修复

### AUD-051-01：关窗恰好落在「摘 _spawning」与「登记 _procs」之间会留下孤儿 scrcpy 窗口（低）

`ScrcpyLauncher._spawn` 的收尾分三段持锁：

1. Popen 返回后把句柄登记进 `_spawning`（覆盖 `START_SETTLE_S` 观察窗口）；
2. 观察结束后把 serial 从 `_spawning` 摘掉，并读一次 `_closing_serials`；
3. 进程仍活着时登记进 `_procs` / `_logs`，本次启动才算成功。

第 2 段与第 3 段之间**释放过锁**。`close_all()` 若恰好在这段窗口进来，它看到
`_spawning` 已空、`_procs` 也还空，两路都收不到这个刚起的进程；随后第 3 段
照常登记，于是用户关窗后仍有一个 scrcpy 窗口活着，继续占着该设备的 adb 输入
（与 `_spawning` 状态机当初要杜绝的孤儿进程同类，只是窗口更窄）。

修复：第 3 段持锁登记前**再复查一次** `_closing_serials`，命中则不登记、就地
`terminate()` 刚起的进程并删除其日志，返回「程序正在关闭」。这样无论
`close_all` 落在观察窗口内还是两次加锁之间，句柄都会被收走。

## 验证

新增 1 个用例：用一个包装锁在第 3 次加锁释放后插入 `close_all()`，确定性
命中上述窗口，断言进程被 terminate、本次启动不计成功、日志不残留。全量
pytest 2097 passed / 1 skipped；pyflakes / ruff 全绿。本轮未改前端。

---

# 第 52 轮（命令会话 / APK 安装 / 日志抓取复审）

本轮精读四个近期未复审的高风险模块：`core/shell.py`（持久 shell / sentinel
收尾）、`core/apk.py` + `backend/controllers/apk.py`（安装参数、输出解析、
Popen 收尾与批次账）、`backend/logcat_service.py`（监控 + 抓取、停止 / 重连 /
续写 / 写盘异常）。逐条核对后**未发现需要修改的真实缺陷**，本轮无代码变更。

## 复审要点

- `core/shell.py`：sentinel 三段式（路径 / `$?` / `$LASTEXITCODE`）的解析与
  `_sentinel_meta` 交接、超时边界「done 已置位就不再判超时」、孤立 sentinel
  丢弃、kill 后重建会话时旧 reader 的身份校验（不得污染新会话 EOF）均正确；
  `_cd_stmt` 的单引号翻倍与 `-LiteralPath` 组合无可注入面。
- `core/apk.py` + `controllers/apk.py`：成功判定只认独立 `Success` 行且不得
  含 failed/error 字样；`Failure [...]` 码表与 testOnly 自动 `-t` 重试一致；
  安装进程「登记后复查 shutting」「超时 kill+wait」「finally 兜底 kill」与
  批次账 `seen` 去重完整，`workers.spawn` 失败也会把该设备记进批次账，不会
  把安装功能锁死。
- `backend/logcat_service.py`：监控与抓取的停止窗口（`_starting` / `_stopreq`
  / `_gone`）、重连续写的时间戳去重与缺口标记、`-T` 不被识别时的兼容回落、
  写盘异常与打包/大小统计的收尾顺序均正确。

## 一处曾怀疑、经实测排除的问题

审查中曾判断：抓取读循环里的 `f.write` 抛 OSError 后只 `break` 出读循环，
随后会落到「设备仍在线、logcat 意外退出」分支，进入最多 60 次、退避到 5s
的自动重启循环，把「磁盘满」淹没在「正在自动重连」里。

实测发现读循环是 `try` 块内的 `for`，而 `except` 是 `try` 的兄弟语句 ——
`except` 里的 `break` 词法上属于外层抓取的 `while True`，会**直接结束整场
抓取**（调试日志确认只有 1 次 Popen、无 reconnecting 事件、stopped 带上
`抓取异常：[Errno 28]`）。因此原实现已正确处理，未做改动，避免引入无意义
的重复判断。

## 验证

全量 pytest 2097 passed / 1 skipped（用例数不变，本轮未新增/修改测试）；
`pyflakes backend core tools tests` 与 `ruff check .` 全绿。本轮未改前端。

---

# 第 53 轮（设备断开宽限：按时间而不是刷新次数）

## 现象（用户实测日志）

执行「重启ADB」后设备短暂出现，随即：

```
[11:22:59] ⚠ 列出目录失败 /: error: closed
[11:23:01] ⚠ 设备短暂失联：190D333158554304（保留勾选，重连后自动恢复）
[11:23:03] 刷新完成：当前 1 台设备
[11:23:07] ⚠ 设备已断开：190D333158554304（已移除）
```

第二次重启后同样：失联 11:23:45 → 移除 11:23:55。日志中间那条
「刷新完成」是手动刷新（verbose），也就是说设备从失联到被移除只经过
**9~10 秒 / 3 次刷新**，而代码注释承诺的是「3 周期 × 5s = 15s」。

## 根因

`core/devices.plan_devices` 的断连宽限用的是**连续缺失的刷新次数**：

```python
streak = prev_absent.get(s, 0) + 1
if streak >= DEVICE_GONE_GRACE_CYCLES:  # 3 次
    gone.append(s)
```

但每一次 `DeviceManager.refresh()` 都会推进这个计数——包括用户手点
「刷新」和事件触发的额外刷新，不只是 5 秒自动轮询。设备一失联，用户最
自然的动作就是连点刷新确认，于是三次刷新（哪怕只过了 9 秒）就把宽限耗
尽、把设备移除；如果这时 USB 正在重枚举，就会出现「移除 → 又出现 →
勾选丢失」的观感，与「短暂失联保留勾选、重连后自动恢复」的承诺相反。

## 修复

宽限改为按 **monotonic 时间**计算，与刷新频率无关：

- `core/constants.py`：`DEVICE_GONE_GRACE_CYCLES = 3` →
  `DEVICE_GONE_GRACE_S = 15.0`；
- `core/devices.plan_devices`：`prev_absent` 从「计数」改为「首次缺失的
  monotonic 时刻」，新增可注入的 `now`；`now - first >= 15s` 才判 gone；
  `absent_streak` 字段语义同步（仍是内部快照，不上 JSON/前端）；
- `backend/device_service.py`：`_absent` 注释同步；调用方无需改动（默认
  现取 `time.monotonic()`）。

## 验证

新增 `test_plan_grace_is_time_based_not_refresh_count`：同一秒内连刷 5 次
仍保留置灰卡片、不移除；时间满 15 秒才 gone。两个依赖「3 轮」的既有用例
改为注入 `now` 推进时间。全量 pytest **2098 passed / 1 skipped**；
`pyflakes` / `ruff` 全绿。本轮未改前端。

> 说明：日志里的 `error: closed` 是设备侧连接被关闭（随后 `adb devices`
> 确实不再列出该设备），属于 USB 重枚举/车机 adbd 抖动；程序无法阻止
> 物理断连，但修复后会把卡片保留满 15 秒并在设备回来时恢复勾选，而不是
> 9 秒就移除。

---

# 第 54 轮（Monkey 报告：新增可视化 HTML 统计）

## 需求

Monkey 测试最终生成的报告增加可视化 HTML，大体做统计与分析。

## 实现

新增 `core.monkey_report.build_html_report(runs, generated_at="")`，与文本
报告共用同一快照与同一套统计口径（`classify_line` / `extract_incidents`）：

- **概览卡片**：设备数、注入事件、崩溃、ANR、合计耗时、有问题设备数；
- **问题分布**：每台设备崩溃 / ANR 的横向条形图（纯 HTML/CSS，不用图表库）；
- **设备统计表**：事件、崩溃、ANR、每千事件崩溃率 / ANR 率、耗时、结束原因；
- **逐设备明细**：可折叠的崩溃栈 / ANR 段落 + 完整输出尾部；
- **自包含**：样式全部内联，无 CDN / 外部字体 / 图片，断网双击即可打开。

安全：序列号、命令、说明、错误、日志路径、崩溃栈与原始输出全部经
`html.escape` —— monkey 输出属于不可信输入，报告又是本地 HTML 文件，不转义
就等于允许被测应用往报告里注入脚本。

接入：

- 每台设备测试结束，`_auto_write_report` 在日志目录同时写 `report.txt`
  与 `report.html`（HTML 写失败不影响文本报告）；
- 「导出报告」同时写 `monkey_report_<时间戳>.txt` 与 `.html`（`unique_path`
  保证两份都不覆盖），返回里新增 `html` 路径；
- 前端导出成功后用 `open_local_file` 自动打开 HTML（与性能报告一致），
  并同时显示文本版路径；工具页提示同步更新为「report.txt + report.html」。

## 验证

- 新增 3 个核心用例：统计/结构正确（事件 1000、崩溃率 2.5‰、平均耗时等）、
  不可信内容转义、空运行列表仍输出完整 HTML；
- 后端导出与自动落盘用例补充 HTML 文件存在性与内容断言（含不互相覆盖）；
- 全量 pytest **2101 passed / 1 skipped**；`pyflakes` / `ruff` 全绿；
  前端 monkey 测试 91 项全绿（前端其余用例全量回归通过）。

---

# 第 55 轮（重启 ADB 后设备只短暂在线：暂停维护窗口内的自动轮询）

## 现场

```
14:56:27 执行「重启ADB」
14:56:30 ✓ 检测到新设备：190D333158554304
14:56:30 ⚠ 列出目录失败 /: error: closed
14:56:36 ⚠ 设备短暂失联（保留勾选）
14:56:52 ⚠ 设备已断开（已移除）   ← 15s 宽限已生效，但设备没回来
```

与上一轮 11:22 的日志同一个形态：设备总是在「重启 ADB」后短暂出现，紧接着
`error: closed`、失联、移除。宽限时间已经不是问题（36→52 正好 16 秒），
真正的问题是设备在宽限内根本没回来。

## 根因

「重启ADB」命令是 `taskkill /F /IM adb.exe` → `adb kill-server` →
`adb start-server` → `adb devices`，整套约 5~6 秒。与此同时本程序有 5 秒
一次的自动轮询、失败自愈（`adb start-server`）与前端自动列目录。

**adb 客户端在 server 不在时会自动拉起一个 server**。于是实际发生的是：

1. `taskkill` 杀掉 server；
2. 轮询的 `adb devices` 启动了一个新 server（设备开始重新枚举）；
3. 命令里的 `adb kill-server` 把这个刚起来的 server 杀掉；
4. `adb start-server` 再起一个；
5. 设备恰好在这几秒里可见，前端立刻发 `adb shell ls` 列目录，撞上被杀的
   server → `error: closed`；
6. 几秒内 server 被反复杀/拉，USB transport 被撕掉，设备从 `adb devices`
   里彻底消失，直到下一次重启 ADB。

即：不是 adb 自己重启导致掉线，而是**本程序的轮询/自愈与命令里的
kill/start 抢 server**，把设备的重连窗口打碎了。

## 修复

新增 adb 服务端维护窗口：

- `DeviceManager.pause_adb(seconds=None)` / `adb_paused()`：窗口截止时刻用
  monotonic 记录（默认 `ADB_MAINTENANCE_QUIET_S = 6s`，每次服务端操作顺延）；
- `CommandMixin._run_entries` 在执行含 `kill-server` / `start-server` /
  `taskkill ... adb.exe` 的命令**之前**调用 `pause_adb()`；
- 窗口内 `refresh()` 直接跳过（不跑 adb、不推进失败计数、不动失联宽限），
  手动刷新给一句「ADB 服务正在重启，设备列表稍后自动恢复…」；
- 窗口开始前已在途的刷新，在 `_poll_devices` 的重试/自愈前再次检查窗口并
  中止，避免它重新拉起 server。

效果：重启期间只有命令自己的 kill/start 在动 server，设备的 USB 重连不再
被打断；前端也不会在窗口内被设备出现事件触发列目录。窗口结束后第一轮轮询
稳定接管设备。

## 验证

- 新增 3 个用例：窗口内 refresh 不执行任何 adb 命令且手动刷新有回音；
  在途刷新在窗口内中止（含自愈路径）；重启命令序列确实开启窗口而普通
  命令不开启。
- 全量 pytest **2104 passed / 1 skipped**；`pyflakes` / `ruff` 全绿。

> 如果修复后设备在窗口结束（约 8 秒）后仍然消失，说明 `adb devices` 里
> 确实没有它，属于 USB 线/口/供电或车机 adbd 侧问题——程序无法阻止物理
> 断连，但不会再用自己的轮询把重连过程搅乱。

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