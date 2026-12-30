"use strict";
/* ADB 设备指令台 —— Web 版逻辑（多 tab 版）
   事件桥：boot() 初始化；take_events() 轮询拉增量；各 tab 渲染 + 动作下发。 */
(() => {
  /* ---- 启动体检标记（后端 boot.bridge_probe 读取）----
     页面脚本被安全软件整体拦截时，下面的所有逻辑都不会执行，stage 会一直为空；
     脚本执行但启动链中断时，stage 停在对应阶段、err 记录首个异常。这样
     「bridge 是 object、boot 却没被调用」的现场能一次分清是页面脚本没跑、
     api 没创建，还是 boot 自己抛错。标记失败绝不影响启动。 */
  try {
    window.__adbdcBootStage = "eval";
    window.__adbdcLastError = "";
    // 启动分段计时（相对页面 navigation start，performance.now）：
    // 配合后端 boot.bridge_probe / frontend.report 落盘，下一次现场日志可直接
    // 区分「WebView2 导航慢」「桥接注入慢」「前端启动链自己等太久」。
    window.__adbdcTiming = window.__adbdcTiming || {};
    window.__adbdcTiming.eval = Math.round(performance.now());
    window.addEventListener("error", (e) => {
      window.__adbdcLastError = (e && (e.message || "script error")) +
        " @" + ((e && e.filename) || "") + ":" + ((e && e.lineno) || 0);
    });
    window.addEventListener("unhandledrejection", (e) => {
      const r = e && e.reason;
      window.__adbdcLastError = "unhandledrejection: " +
        ((r && r.message) ? r.message : String(r));
    });
  } catch (_) { /* 体检标记失败不影响启动 */ }
  const $ = (id) => document.getElementById(id);
  const els = {
    btnRefresh: $("btn-refresh"), btnAll: $("btn-all"),
    btnRun: $("btn-run"), btnStop: $("btn-stop"),
    btnClearStatus: $("btn-clear-status"), btnClearConsole: $("btn-clear-console"),
    devCount: $("dev-count"), devCountUnit: $("dev-count-unit"), devList: $("device-list"),
    sideOverview: $("side-overview"), sideOvGrid: $("side-ov-grid"),
    sideOvSerial: $("side-ov-serial"), sideOvRefresh: $("side-ov-refresh"),
    cmdGroups: $("cmd-groups"),
    cmdFilter: $("cmd-filter"), cmdTags: $("cmd-tags"),
    cmdCount: $("cmd-count"), btnCmdClear: $("btn-cmd-clear"),
    btnCmdInputClear: $("btn-cmd-input-clear"),
    cmdPrompt: $("cmd-prompt"),
    status: $("status"), console: $("console"),
    btnCopyStatus: $("btn-copy-status"),
    // 状态信息：顶栏最近日志条（概览）+ 弹窗（全量历史，#status 就住在弹窗里）
    statusTicker: $("status-ticker"), tickerLed: $("ticker-led"),
    tickerSeqA: $("ticker-seq-a"), tickerCount: $("ticker-count"),
    statusModal: $("status-modal"), statusModalClose: $("status-modal-close"),
    logModal: $("log-modal"), logModalClose: $("log-modal-close"),
    logModalCopy: $("log-modal-copy"), logModalHint: $("log-modal-hint"),
    logView: $("log-view"),
    cmdInput: $("cmd-input"), overlay: $("overlay"),
    keepInput: $("keep-input"),
    tabs: $("tabs"), tabSlider: $("tab-slider"),
    // 主题切换（深 / 浅 / 随系统）：三态分段控件，落盘 config.json 的 theme
    themeSwitch: $("theme-switch"),
    // logcat
    lcStart: $("lc-start"), lcStop: $("lc-stop"),
    lcClear: $("lc-clear"), lcStatus: $("lc-status"),
    lcCounter: $("lc-counter"), lcDev: $("lc-dev"), lcFilter: $("lc-filter"),
    lcFilterClear: $("lc-filter-clear"),
    // 按包过滤：可搜索下拉（与性能监控「应用包名」同款）；lcPkg 复用为触发按钮
    lcPkg: $("lc-pkg"), lcPkgPick: $("lc-pkg-pick"),
    lcPkgLabel: $("lc-pkg-label"), lcPkgPop: $("lc-pkg-pop"),
    lcPkgSearch: $("lc-pkg-search"), lcPkgList: $("lc-pkg-list"),
    lcPkgCount: $("lc-pkg-count"), lcPkgRefresh: $("lc-pkg-refresh"),
    lcPkgClear: $("lc-pkg-clear"),
    lcPreset: $("lc-preset"), lcPresetSave: $("lc-preset-save"),
    lcPresetDel: $("lc-preset-del"), lcPresetClear: $("lc-preset-clear"),
    lcLevels: $("lc-levels"), lcOnlyExc: $("lc-only-exc"),
    lcAuto: $("lc-autoscroll"), lcBuf: $("lc-buf"), lcView: $("lc-view"),
    lcCapZipstop: $("lc-cap-zipstop"),
    lcCapStart: $("lc-cap-start"), lcCapStop: $("lc-cap-stop"),
    lcCapStatus: $("lc-cap-status"), lcCapLevels: $("lc-cap-levels"),
    // tools
    toolDir: $("tool-dir"), toolOpen: $("tool-open"), toolPick: $("tool-pick"),
    toolShot: $("tool-shot"), shotClipboard: $("shot-clipboard"),
    shotSaveFile: $("shot-save-file"),
    shotPreview: $("shot-preview"), shotPreviewFrame: $("shot-preview-frame"),
    shotEmpty: $("shot-empty"),
    shotPreviewImg: $("shot-preview-img"), shotPreviewGrip: $("shot-preview-grip"),
    shotPreviewLoading: $("shot-preview-loading"),
    shotPreviewLoadingText: $("shot-preview-loading-text"),
    shotPreviewName: $("shot-preview-name"),
    toolRec: $("tool-rec"),
    toolRecStop: $("tool-rec-stop"),
    toolRecCancel: $("tool-rec-cancel"),
    recElapsed: $("rec-elapsed"), recElapsedT: $("rec-elapsed-t"),
    recLogcat: $("rec-logcat"), recLogcatNarrow: $("rec-logcat-narrow"),
    recMic: $("rec-mic"), recZip: $("rec-zip"),
    recPointerLocation: $("rec-pointer-location"), recShowTouches: $("rec-show-touches"),
    // 应用安装（APK）
    apkPick: $("apk-pick"), apkInstall: $("apk-install"), apkFile: $("apk-file"),
    apkReplace: $("apk-replace"), apkDowngrade: $("apk-downgrade"),
    apkGrant: $("apk-grant"),
    // 诊断包（设备信息 / 日志尾部 / 进程 / 应用 / ANR 一次收齐）
    diagCollect: $("diag-collect"), diagLogcat: $("diag-logcat"),
    diagLines: $("diag-lines"), diagResult: $("diag-result"),
    // 元素审查（Appium Inspector 式）
    uiCapture: $("ui-capture"), uiAuto: $("ui-auto"),
    uiDevRow: $("ui-dev-row"),
    uiStatus: $("ui-status"), uiSerial: $("ui-serial"), uiSearch: $("ui-search"),
    uiSearchCount: $("ui-search-count"), uiSearchPrev: $("ui-search-prev"), uiSearchNext: $("ui-search-next"),
    uiTree: $("ui-tree"), uiEmpty: $("ui-empty"), uiScreen: $("ui-screen"),
    uiScreenInner: $("ui-screen-inner"), uiScreenImg: $("ui-screen-img"),
    uiOverlay: $("ui-overlay"), uiScreenEmpty: $("ui-screen-empty"),
    uiScreenMeta: $("ui-screen-meta"), uiProps: $("ui-props"),
    uiTreeCount: $("ui-tree-count"), uiFoldAll: $("ui-fold-all"), uiUnfoldAll: $("ui-unfold-all"),
    uiPropGrid: $("ui-prop-grid"), uiXpath: $("ui-xpath"),
    uiXpathStrategy: $("ui-xpath-strategy"),
    uiCopyXpath: $("ui-copy-xpath"), uiCopyAttrs: $("ui-copy-attrs"),
    uiNotesBody: $("ui-notes-body"), uiNotes: $("ui-notes"),
    // 无线调试（Wi-Fi ADB）
    btnWifi: $("btn-wifi"), wifiModal: $("wifi-modal"),
    wifiAddr: $("wifi-addr"), wifiConnect: $("wifi-connect"),
    wifiTcpip: $("wifi-tcpip"), wifiTcpipState: $("wifi-tcpip-state"),
    wifiConnected: $("wifi-connected"), wifiRecent: $("wifi-recent"),
    wifiClose: $("wifi-close"), wifiClose2: $("wifi-close2"),
    // 设备信息
    devinfoModal: $("devinfo-modal"), devinfoTitle: $("devinfo-title"),
    devinfoRows: $("devinfo-rows"), devinfoCopy: $("devinfo-copy"),
    devinfoProps: $("devinfo-props"), devinfoScreen: $("devinfo-screen"),
    devinfoRefresh: $("devinfo-refresh"),
    devinfoClose: $("devinfo-close"), devinfoClose2: $("devinfo-close2"),
    // 应用管理
    appmgrLoad: $("appmgr-load"), appmgrSystem: $("appmgr-system"),
    appmgrSearch: $("appmgr-search"), appmgrCount: $("appmgr-count"),
    appmgrList: $("appmgr-list"),
    // Monkey 压力测试
    monkeyModeApp: $("monkey-mode-app"), monkeyModeAll: $("monkey-mode-all"),
    monkeyModeWhite: $("monkey-mode-white"), monkeyModeBlack: $("monkey-mode-black"),
    monkeyAppArea: $("monkey-app-area"), monkeyLoad: $("monkey-load"),
    monkeySystem: $("monkey-system"), monkeySearch: $("monkey-search"),
    monkeyCount: $("monkey-count"), monkeyPicked: $("monkey-picked"),
    monkeyList: $("monkey-list"), monkeyEvents: $("monkey-events"),
    monkeyThrottle: $("monkey-throttle"), monkeySeed: $("monkey-seed"),
    monkeyVerbose: $("monkey-verbose"),
    monkeyMinutes: $("monkey-minutes"), monkeyLogcat: $("monkey-logcat"),
    monkeyStatusDump: $("monkey-status-dump"),
    monkeySelectAll: $("monkey-select-all"),
    monkeyPctTouch: $("monkey-pct-touch"), monkeyPctMotion: $("monkey-pct-motion"),
    monkeyPctPinchzoom: $("monkey-pct-pinchzoom"),
    monkeyPctTrackball: $("monkey-pct-trackball"),
    monkeyPctPermission: $("monkey-pct-permission"),
    monkeyPctFlip: $("monkey-pct-flip"),
    monkeyPctAnyevent: $("monkey-pct-anyevent"),
    monkeyPctRotation: $("monkey-pct-rotation"),
    monkeyPctNav: $("monkey-pct-nav"), monkeyPctMajornav: $("monkey-pct-majornav"),
    monkeyPctSyskeys: $("monkey-pct-syskeys"), monkeyPctAppswitch: $("monkey-pct-appswitch"),
    monkeyIgnoreCrashes: $("monkey-ignore-crashes"),
    monkeyIgnoreTimeouts: $("monkey-ignore-timeouts"),
    monkeyIgnoreSecurity: $("monkey-ignore-security"),
    monkeyMonitorNative: $("monkey-monitor-native"),
    monkeyStart: $("monkey-start"), monkeyStop: $("monkey-stop"),
    monkeyExport: $("monkey-export"), monkeyPreview: $("monkey-cmd-preview"),
    monkeyStats: $("monkey-stats"), monkeyStatEvents: $("monkey-stat-events"),
    monkeyStatCrashes: $("monkey-stat-crashes"), monkeyStatAnrs: $("monkey-stat-anrs"),
    monkeyStatElapsed: $("monkey-stat-elapsed"),
    monkeyStatRemaining: $("monkey-stat-remaining"), monkeyOutput: $("monkey-output"),
    monkeyLogPaths: $("monkey-logpaths"), monkeyLogDir: $("monkey-log-dir"),
    monkeyReportFile: $("monkey-report-file"),
    monkeyIncidentFile: $("monkey-incident-file"), monkeyLogcatFile: $("monkey-logcat-file"),
    monkeyStatusDir: $("monkey-status-dir"),
    monkeyLogFiles: $("monkey-log-files"),
    // 工具区子 tab（截图 / 录屏 / 投屏 / 应用安装 / 应用管理 / 诊断包）：每项一个子 tab，
    // 整页展示该项全部功能；顺序可长按拖动调整，落盘 tool_tab_order。
    // 投屏（调用本机 scrcpy）
    toolScrcpy: $("tool-scrcpy"), scrcpyDetect: $("tool-scrcpy-detect"),
    scrcpyPath: $("scrcpy-path"), scrcpyState: $("scrcpy-state"),
    // 备用投屏（没装 scrcpy 时的 screenrecord 管道 / 低帧率预览）
    toolMirror: $("tool-mirror"), toolMirrorStop: $("tool-mirror-stop"),
    mirrorState: $("mirror-state"), mirrorPreview: $("mirror-preview"),
    mirrorPlaceholder: $("mirror-placeholder"),
    mirrorView: $("mirror-view"), mirrorSize: $("mirror-size"),
    mirrorFrame: $("mirror-frame"), mirrorGrip: $("mirror-grip"),
    mirrorBitrate: $("mirror-bitrate"), mirrorFps: $("mirror-fps"),
    mirrorPlayerPath: $("mirror-player-path"),
    // 性能监控
    perfDev: $("perf-dev"), perfInterval: $("perf-interval"),
    // 目标应用选择器（下拉 + 模糊搜索）：按钮显示当前选择，弹层里搜索 / 挑选
    perfPkgBtn: $("perf-pkg"), perfPkgLabel: $("perf-pkg-label"),
    perfPkgPop: $("perf-pkg-pop"), perfPkgSearch: $("perf-pkg-search"),
    perfPkgList: $("perf-pkg-list"), perfPkgModes: $("perf-pkg-modes"),
    perfPkgAll: $("perf-pkg-all"), perfPkgCount: $("perf-pkg-count"),
    perfPkgRefresh: $("perf-pkg-refresh"),
    perfStart: $("perf-start"), perfStop: $("perf-stop"), perfExport: $("perf-export"),
    perfView: $("perf-view"),
    perfState: $("perf-state"), perfStats: $("perf-stats"),
    perfCanvas: $("perf-canvas"), perfEmpty: $("perf-empty"),
    perfTip: $("perf-tip"), perfCross: $("perf-cross"),
    perfBand: $("perf-band"), perfRange: $("perf-range"),
    perfLegend: $("perf-legend"),
    perfChartTitle: $("perf-chart-title"), perfChartSub: $("perf-chart-sub"),
    perfMetricsBtn: $("perf-metrics-btn"), perfMetricsModal: $("perf-metrics-modal"),
    perfMetricsRows: $("perf-metrics-rows"), perfMetricsErr: $("perf-metrics-err"),
    perfMetricsSave: $("perf-metrics-save"), perfMetricsCancel: $("perf-metrics-cancel"),
    perfMetricsClose: $("perf-metrics-close"), perfMetricsReset: $("perf-metrics-reset"),
    perfThBtn: $("perf-th"), perfThModal: $("perf-th-modal"),
    perfThRows: $("perf-th-rows"), perfThErr: $("perf-th-err"),
    perfThSave: $("perf-th-save"), perfThCancel: $("perf-th-cancel"),
    perfThClose: $("perf-th-close"), perfThReset: $("perf-th-reset"),
    // files
    fileDevNow: $("file-dev-now"), filePath: $("file-path"), fileUp: $("file-up"),
    fileFavChips: $("file-fav-chips"),
    fileRefresh: $("file-refresh"), fileMkdir: $("file-mkdir"),
    fileTouch: $("file-touch"), fileUpload: $("file-upload"),
    fileUploadBtn: $("file-upload-btn"),
    fileBody: $("file-body"),
    fileSelAll: $("file-sel-all"), fileBatchDl: $("file-batch-dl"),
    fileBatchDel: $("file-batch-del"), fileSelCount: $("file-sel-count"),
    fileTableWrap: $("file-table-wrap"), fileDropOverlay: $("file-drop-overlay"),
    uploadQueue: $("upload-queue"), uploadQueueList: $("upload-queue-list"),
    uploadQueueCount: $("upload-queue-count"), uploadQueueClear: $("upload-queue-clear"),
    // about
    aboutVer: $("about-ver"), aboutAdb: $("about-adb"),
    aboutCmd: $("about-cmd"), aboutDev: $("about-dev"), aboutWarn: $("about-warn"),
    aboutAdbDir: $("about-adb-dir"), aboutAdbSelect: $("about-adb-select"),
    aboutAdbAdd: $("about-adb-add"), aboutAdbRemove: $("about-adb-remove"),
    aboutAdbBrowse: $("about-adb-browse"),
    aboutCmdTimeout: $("about-cmd-timeout"),
    aboutConfigPath: $("about-config-path"),
    aboutLogPath: $("about-log-path"), aboutLogOpen: $("about-log-open"),
    aboutLogDir: $("about-log-dir"),
    // 配置页（设置 tab）：全局保存目录 + 自动打开总闸
    configDir: $("config-dir"), configDirPick: $("config-dir-pick"),
    configDirOpen: $("config-dir-open"),
    autoOpenDir: $("auto-open-dir"),
    autoOpenShot: $("auto-open-shot"), autoOpenRec: $("auto-open-rec"),
    autoOpenDownload: $("auto-open-download"), autoOpenCapture: $("auto-open-capture"),
    autoOpenDiag: $("auto-open-diag"),
    // 版本更新：关于页一行（自动检查 + 上次结果 + 手动检查）+ 新版本弹窗
    aboutUpdateAuto: $("about-update-auto"),
    aboutUpdateState: $("about-update-state"),
    aboutUpdateSkipped: $("about-update-skipped"),
    aboutUpdateCheck: $("about-update-check"),
    updateModal: $("update-modal"), updateTitle: $("update-title"),
    updateCurrent: $("update-current"), updateLatest: $("update-latest"),
    updateSize: $("update-size"), updateNotes: $("update-notes"),
    updateHint: $("update-hint"), updateClose: $("update-close"),
    updateSkip: $("update-skip"), updateLater: $("update-later"),
    updateDownload: $("update-download"),
    aboutConfigOpen: $("about-config-open"),
    aboutManual: $("about-manual"),
    aboutSubtabs: Array.from(document.querySelectorAll(".about-subtab")),
    aboutPanes: Array.from(document.querySelectorAll(".about-pane")),
    // modal
    modal: $("modal"), modalTitle: $("modal-title"),
    modalBody: $("modal-body"), modalClose: $("modal-close"),
    modalOpenLocal: $("modal-open-local"),
    // 二次确认弹窗（应用内自绘，见 askConfirm）
    confirmModal: $("confirm-modal"), confirmTitle: $("confirm-title"),
    confirmText: $("confirm-text"), confirmYes: $("confirm-yes"),
    confirmNo: $("confirm-no"), confirmX: $("confirm-x"),
    // 输入弹窗（应用内自绘，见 askInput）
    inputModal: $("input-modal"), inputTitle: $("input-title"),
    inputLabel: $("input-label"), inputField: $("input-field"),
    inputHint: $("input-hint"), inputYes: $("input-yes"),
    inputNo: $("input-no"), inputX: $("input-x"),
    // 常用路径编辑弹窗（别名 + 路径一次填完，见 askFavPath）
    favModal: $("fav-modal"), favTitle: $("fav-title"),
    favAlias: $("fav-alias"), favPath: $("fav-path"),
    favError: $("fav-error"), favHint: $("fav-hint"),
    favYes: $("fav-yes"), favNo: $("fav-no"), favX: $("fav-x"),
    // 关键告警弹窗（不点「我知道了」不消失，见 showAlert）
    alertModal: $("alert-modal"), alertTitle: $("alert-title"),
    alertBody: $("alert-body"), alertHint: $("alert-hint"),
    alertOk: $("alert-ok"), alertX: $("alert-x"), alertMore: $("alert-more"),
    // 命令编辑弹窗
    cmdEdit: $("cmd-edit-modal"),
    cmdEditModal: $("cmd-edit-modal"), cmdEditTitle: $("cmd-edit-title"),
    cmdEditName: $("cmd-edit-name"), cmdEditLabels: $("cmd-edit-labels"),
    cmdLabelSuggest: $("cmd-label-suggest"),
    cmdEditCmds: $("cmd-edit-cmds"), cmdEditInputOnly: $("cmd-edit-inputonly"),
    cmdEditNote: $("cmd-edit-note"),
    cmdEditBg: $("cmd-edit-bg"), cmdEditFg: $("cmd-edit-fg"),
    cmdEditBgReset: $("cmd-edit-bg-reset"), cmdEditFgReset: $("cmd-edit-fg-reset"),
    cmdEditSave: $("cmd-edit-save"), cmdEditCancel: $("cmd-edit-cancel"),
    cmdEditClose: $("cmd-edit-close"), cmdEditDelete: $("cmd-edit-delete"),
    cmdNew: $("btn-cmd-new"),
    // 指令台工作区（子 tab）：tab 条 / 新建按钮 / 提示语
    wsTabs: $("ws-tabs"), btnWsAdd: $("btn-ws-add"), wsHint: $("ws-hint"),
    cmdImport: $("btn-cmd-import"), cmdImportFile: $("cmd-import-file"),
    cmdExport: $("btn-cmd-export"),
    cmdExportModal: $("cmd-export-modal"), cmdExportText: $("cmd-export-text"),
    cmdExportCopy: $("cmd-export-copy"), cmdExportSave: $("cmd-export-save"),
    cmdExportClose: $("cmd-export-close"), cmdExportClose2: $("cmd-export-close2"),
    // 可拖动分隔条（设备栏 / 指令台 ↔ 指令输出）
    sidebarSplitter: $("sidebar-splitter"), deviceSidebar: $("device-sidebar"),
    sidebarCollapseBtn: $("btn-sidebar-collapse"),
    // toast
    toastWrap: $("toast-wrap"),
  };

  // 设备状态中文说明。默认表是启动瞬间的兜底；booted 后由后端下发
  // state_labels 覆盖（单一数据源，见 core/constants.STATE_LABEL）。
  let stateLabels = {
    device: "在线", unauthorized: "未授权", offline: "离线",
    recovery: "Recovery", sideload: "Sideload", "no permissions": "无权限",
  };
  const LV_DESC = { V: "详细", D: "调试", I: "信息", W: "警告", E: "错误", F: "致命" };
  const CONSOLE_MAX_LINES = 3000;
  const LC_MAX_LINES = 20000;       // 单设备 logcat 缓冲上限（环形）
  const LC_RENDER_CAP = 3000;       // 全量重建（过滤变更/切设备）时最多渲染行数
  const LC_VIEW_MAX = 3000;         // 自动滚动时视图内最多保留的 DOM 行数（回看态不裁剪）
  const LC_PER_FRAME = 300;         // 分帧渲染：每帧最多插入的 DOM 行数
  const LC_QUEUE_MAX = 20000;       // 待渲染队列上限（超出丢弃最旧，防积压爆炸）
  const LC_PKG_PID_KEEP_MAX = 64;   // 按包过滤：每包在会话内累积的 pid 上限（应用重启会换 pid）
  const LC_DEBOUNCE_MS = 250;       // 关键字过滤防抖（与 core/constants 同值）

  let api = null;
  let devices = [];
  // 设备卡轻量指标（内存/CPU/温度）：serial -> {cpu, mem_used, mem_total, mem_pct, temp}
  // 由后端 device_metrics 事件按 10s 周期增量推送，只更新对应卡片的一行，不重建整表。
  let devMetrics = {};
  // 单设备侧栏概览缓存：避免 devices 事件频繁触发重复 adb；换设备 / 过期 /
  // 手动刷新才重新读取。请求带递增序号，丢弃乱序返回。
  let sideOv = { serial: "", info: null, error: "", at: 0, errorAt: 0,
                 loading: false, req: 0 };
  let sideOvTimer = null;
  // 侧栏概览：设备上线后先等 10 秒稳定再打第一条 adb shell（getprop + wm +
  // dumpsys battery + df ... 较重）；自动只读一次，之后仅在用户点刷新时重读。
  // 避免刚插入 / adb 重启后的脆弱窗口被并发 shell 再次拖掉线。
  const SIDE_OV_SETTLE_MS = 10000;
  const SIDE_OV_ERROR_RETRY_MS = 15000;
  let booted = false;
  // 「后端确认 booted」与 booted 不同：booted 还会被 5s 兜底置真（只为先把
  // 按钮放开），不能用来判断启动是否真的完成。启动重试循环只看这个。
  let bootConfirmed = false;
  // booted 快照是否已完整套用。boot() 的超时重试会让后端重放同一份 booted
  // 事件（backend/controllers/base.py 的 replay 分支）；而 onBooted 里的
  // restoreWorkspaces 不是幂等的 —— 重复套用会把 cmd_workspaces 里的工作区
  // 再开一遍（面板与后端会话一起翻倍），并把主 tab / 活动工作区拽回启动时的
  // 位置。慢机器上「事件先到、响应后超时重试」正是最容易撞上的场景。
  let bootSnapshotApplied = false;
  // 启动时随 booted 载荷下发的那份用户配置（config.json 的内容）。
  // 存一份是因为「分步加载」把部分恢复动作推迟到了切 tab 时才做
  // （见 TAB_PREPARE），那时 booted 载荷早已不在作用域里。
  let bootSettings = null;
  let logDirPath = "";              // 运行日志文件所在目录（「打开目录」用）
  let lcSerial = null;              // 当前 logcat 监控设备
  let lcRunning = false;            // 是否正在监控（监控中不自动切设备）
  // 丢弃开关：点了停止（或设备被移除强停）后，总线上还在途的 append 事件
  // 属于已结束的会话——不入队、不缓冲。没有它，「点了停止，界面还滚滚地
  // 刷好几秒」（待渲染队列深时上游行全在排队）；清了队列还要拦住后续在途
  // 行，停止才是真的即时。
  let lcDropping = false;
  let lcBuffers = {};               // serial -> {lines:[], total, exc}
  let lcCapRunning = false;      // 抓取是否进行中（控制抓取开始/停止按钮态）
  let shotInFlight = false;      // 截图是否在途（后端 shot_state 驱动，锁「立即截图」）
  let lcFilterTimer = null;      // 关键字过滤防抖定时器
  let lcFilterHits = null;       // 当前关键字在缓冲里命中的行数（null = 未过滤/未知）
  // 上一条 threadtime 主行是否通过过滤。多行日志的续行（空行 / JSON 折行 /
  // 堆栈片段）没有 level 字段、无法独立判断是否匹配关键字，必须跟随它前面
  // 最近一条主行的结果：主行通过 → 续行一起显示（保持日志完整）；主行被
  // 过滤 → 续行一并隐藏。否则按关键字过滤时，所有续行无条件放行，把真正
  // 的匹配行淹没在一堆空行里（实报：过滤 sendB 却只见满屏空行）。
  let lcLastMainKept = true;
  let lcCapSerial = null;        // 正在抓取的设备（与 lcSerial 解耦：抓取期间
                                 // 改勾选不会停错设备，也不会停不下来）
  let fileSerial = null;            // 当前文件浏览设备
  let filePath = "/";
  let fileAnchor = null;            // 批量选择的锚点（Shift 区间选择的起点，值为复选框 value）
  // 文件页是否因「设备在后台发生变化」而需要重新列目录（用户不在文件页时只记脏，
  // 等切回文件页再发 adb shell；避免程序在后台对设备做无谓的 USB 数据读写）。
  let fileDirty = false;
  // 设备刚切换/重连时的列目录防抖：USB 重枚举还没稳就发 `ls` 会 error: closed。
  let fileListTimer = null;
  // 文件表格列排序：key=null 保持后端默认序（目录优先、名称升序）；dir=1 升 / -1 降。
  // fileEntriesRaw 保存当前目录的原始条目（含 ..），点表头时据此重排现有 DOM 行，
  // 不重新请求后端、也不重建行 —— 这样批量勾选状态在排序后仍然保留。
  let fileEntriesRaw = [];
  let fileSort = { key: null, dir: 1 };
  let modalLocalPath = null;        // 查看弹窗里已拉取到本地的文件路径（「查看」按钮用）
  let allCommands = [];             // 全量快捷命令（供筛选/标签过滤使用）
  let mirrorFrameUrl = "";          // 低帧率预览的帧地址（非空 = 预览在跑）
  let mirrorTimer = null;           // 低帧率预览的刷新定时器

  /* 指令台历史（跨工作区共享、落盘）。
     用一个环形数组：每次执行成功 push 新命令，同一命令紧跟重复执行不重复入队
     （翻 ↑ 时看到的是「上次真敲过的那一条」，不是一堆一模一样的 adb devices）。
     持久化键 cmd_history，启动恢复时截到最后 N 条。
     每个工作区各自记 _histIdx（翻 ↑↓ 的当前位置）与 _histDraft（翻之前编辑中的
     原样）——不共享这俩状态，否则 w1 翻到第 3 条切到 w2 也会继承它的位置。 */
  const CMD_HIST_MAX = 200;
  let cmdHistory = [];
  let cmdHistoryLoaded = false;
  function _loadCmdHistory(s) {
    if (cmdHistoryLoaded) return;
    cmdHistoryLoaded = true;
    // 启动时从 booted.settings.cmd_history 读（config.json 落盘，下次启动恢复）。
    // 用 Array.isArray 兼容未来可能升级成数组（现在是 JSON 字符串也 parse）。
    // 手改坏 / 旧数据里的非字符串元素（数字 / null / 对象）必须过滤：补全候选
    // 遍历历史时会对每条做 .trim()，一个数字就会抛 TypeError 让 Tab 补全整个失效，
    // 还会被 window.onerror 当异常上报。与 file_fav_paths / lc_presets 同样容错。
    const clean = (arr) => arr
      .filter((x) => typeof x === "string")
      .map((x) => x.trim())
      .filter(Boolean)
      .slice(-CMD_HIST_MAX);
    try {
      if (Array.isArray(s)) cmdHistory = clean(s);
      else if (typeof s === "string" && s.trim()) {
        const arr = JSON.parse(s);
        if (Array.isArray(arr)) cmdHistory = clean(arr);
      }
    } catch (e) {}
  }
  function _pushCmdHistory(text) {
    text = (text || "").trim();
    if (!text) return;
    const last = cmdHistory[cmdHistory.length - 1];
    if (last === text) return;                 // 紧邻重复不重复入队
    cmdHistory.push(text);
    if (cmdHistory.length > CMD_HIST_MAX)
      cmdHistory.splice(0, cmdHistory.length - CMD_HIST_MAX);
    // 节流落盘：翻历史时不会持续持久化，只有 Enter 执行时才走到这里
    try { persistPref("cmd_history", JSON.stringify(cmdHistory)); } catch (e) {}
  }

  /* 文件区「常用路径」（地址栏下方的快速跳转条）。
     点击 chip = 把路径填进地址栏并跳转；chip 旁的 ✎ 修改（路径 + 别名）、
     × 删除；按住 chip 拖动排序；末尾「＋」添加（默认带入当前浏览目录）。
     持久化键 file_fav_paths，与 cmd_history 同一约定：后端 sanitize_prefs 按
     未知键原样保留，前端只管读写。

     数据形态：{path, alias}[]。alias 可空（空则用 path 当显示名）。
     兼容旧格式：早期存的是纯字符串数组 ["/sdcard", ...]，加载时统一升级成
     {path, alias:""}，避免老用户升级后常用路径全丢。
     默认值 [{path:"/sdcard", alias:""}]——第一次用就有东西可点。 */
  const FILE_FAV_DEFAULT = [{ path: "/sdcard", alias: "" }];
  const FILE_FAV_MAX = 24;            // 上限防失控：chip 一行排不下会折行撑高文件区
  let fileFavPaths = null;            // null = 尚未从 config.json 恢复（渲染前先落默认）
  function _normFavItem(x) {
    // 字符串 -> {path, alias:""}（旧格式兼容）；对象 -> 取 path/alias 字段
    const pathV = typeof x === "string" ? x : (x && x.path);
    const alias = (x && typeof x === "object" && typeof x.alias === "string")
      ? x.alias.trim() : "";
    const p = String(pathV || "").trim();
    return p ? { path: p, alias: alias } : null;
  }
  function _loadFileFavPaths(s) {
    let arr = null;
    try {
      if (Array.isArray(s)) arr = s;
      else if (typeof s === "string" && s.trim()) arr = JSON.parse(s);
    } catch (e) { /* 手改坏了就当没配过，落默认值 */ }
    fileFavPaths = (Array.isArray(arr) ? arr : FILE_FAV_DEFAULT)
      .map(_normFavItem)
      .filter(Boolean)
      .slice(0, FILE_FAV_MAX);
    if (!fileFavPaths.length) fileFavPaths = FILE_FAV_DEFAULT.map((x) => ({ ...x }));
    renderFileFavChips();
  }
  function _persistFileFavPaths() {
    try { persistPref("file_fav_paths", JSON.stringify(fileFavPaths)); } catch (e) {}
  }
  /* 常用路径弹窗的路径校验：通过返回 null，不通过返回就地显示的错误文案。
     excludeIdx ≥ 0 表示「修改」时排除自身，否则（添加，-1）任何同名都算重复。 */
  function favPathValidate(v, excludeIdx) {
    const s = String(v || "").trim();
    if (!s) return "路径不能为空";
    if (!s.startsWith("/")) return "常用路径须以 / 开头（设备绝对路径）";
    const dup = fileFavPaths.findIndex((x, i) => i !== excludeIdx && x.path === s);
    if (dup >= 0) return "该路径已在常用路径里";
    return null;
  }

  /* ---------------- 拖拽排序的让位动画（FLIP） ----------------
     拖起一项后，指针扫过兄弟项会触发一次 insertBefore 换位。若直接换，兄弟项是
     「瞬间跳」到新位置的，看着生硬。这里在换位前后各量一次兄弟项位置，用 Web
     Animations API 把它们从旧位平滑滑到新位（FLIP：First/Last/Invert/Play）：
       · dragged 是被拖的那一项——它保持「抬起」态（放大 / 半透明），不参与让位；
       · .fav-add 这类非数据项也排除；
       · jsdom 没有 Element.animate、或用户偏好减少动画时，只做换位不放动画，
         DOM 顺序与所有排序逻辑完全不受影响。 */
  function animateReorder(container, dragged, mutate, excludeSel) {
    if (!container) { mutate(); return; }
    const siblings = Array.from(container.children).filter(
      (el) => el !== dragged && el.nodeType === 1 &&
              !el.classList.contains("fav-add") &&
              !(excludeSel && el.matches && el.matches(excludeSel)));
    const canAnimate =
      typeof Element !== "undefined" &&
      typeof Element.prototype.animate === "function" &&
      !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    const first = canAnimate ? siblings.map((el) => el.getBoundingClientRect()) : null;
    mutate();   // 真正换位：必须在量完 First 之后同步执行
    if (!canAnimate) return;
    siblings.forEach((el, i) => {
      const r0 = first[i], r1 = el.getBoundingClientRect();
      const dx = r0.left - r1.left, dy = r0.top - r1.top;
      if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) return;
      el.animate(
        [{ transform: "translate(" + dx + "px," + dy + "px)" },
         { transform: "translate(0,0)" }],
        { duration: 260, easing: "cubic-bezier(.16,1,.3,1)" }
      );
    });
  }

  // 常用路径拖动排序：fileFavDragIdx 是与 fileFavPaths 对齐的稳定索引；
  // fileFavDragEl 是本次拖拽正被拿起的 chip 元素（dragover 里要实时移动它让位）。
  let fileFavDragIdx = null;
  let fileFavDragEl = null;
  function renderFileFavChips() {
    const box = els.fileFavChips;
    if (!box || !Array.isArray(fileFavPaths)) return;
    box.innerHTML = "";
    fileFavPaths.forEach((item, idx) => {
      const p = item.path;
      const label = item.alias || p;        // 有别名显示别名，否则显示路径原文
      const chip = document.createElement("span");
      chip.className = "fav-chip";
      chip.draggable = true;                // HTML5 拖动排序
      chip.dataset.idx = String(idx);
      chip.title = item.alias
        ? (item.alias + " → " + p + "（拖动可排序）")
        : (p + "（拖动可排序）");

      // 拖拽事件：源记索引 + 元素引用；拖动中「实时让位」——被拿起的 chip 跟随
      // 指针插到目标前/后，其余 chip 由 animateReorder 平滑滑开（主动腾出空位）；
      // drop 时按 DOM 里的最终顺序落盘。`..` 式的「松手才跳」不再出现。
      chip.addEventListener("dragstart", (e) => {
        fileFavDragIdx = idx;
        fileFavDragEl = chip;
        chip.classList.add("dragging");
        try {
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", String(idx));
        } catch (_) {}
      });
      chip.addEventListener("dragend", () => {
        chip.classList.remove("dragging");
        box.querySelectorAll(".drag-over").forEach((el) => el.classList.remove("drag-over"));
        fileFavDragIdx = null;
        fileFavDragEl = null;
      });
      chip.addEventListener("dragover", (e) => {
        if (!fileFavDragEl || chip === fileFavDragEl) return;
        e.preventDefault();
        try { e.dataTransfer.dropEffect = "move"; } catch (_) {}
        // 指针落在目标中线右侧 → 插到其后，否则插到其前。jsdom 无布局信息
        // （rect.width=0）时默认插到目标之后，保持可测、且符合「拖到末尾」直觉。
        const r = chip.getBoundingClientRect();
        const after = (r && r.width > 0 && typeof e.clientX === "number")
          ? e.clientX > r.left + r.width / 2
          : true;
        // 已在目标相邻位置：不反复 insertBefore，避免拖动抖动
        if (after ? chip.nextSibling === fileFavDragEl
                  : chip.previousSibling === fileFavDragEl) return;
        animateReorder(box, fileFavDragEl, () => {
          box.insertBefore(fileFavDragEl, after ? chip.nextSibling : chip);
        });
      });
      chip.addEventListener("dragleave", () => chip.classList.remove("drag-over"));
      chip.addEventListener("drop", (e) => {
        e.preventDefault();
        if (!fileFavDragEl) return;
        // 拖动中 DOM 已实时让位；这里按最终 DOM 顺序重建数据并落盘。
        // data-idx 指向渲染时的 fileFavPaths 元素，拖动期间数据未变，映射稳定。
        const order = Array.from(box.querySelectorAll(".fav-chip:not(.fav-add)"))
          .map((el) => fileFavPaths[Number(el.dataset.idx)]).filter(Boolean);
        fileFavPaths = order;
        fileFavDragIdx = null;
        fileFavDragEl = null;
        renderFileFavChips(); _persistFileFavPaths();
      });

      const go = document.createElement("button");
      go.type = "button";
      go.className = "fav-go" + (item.alias ? " has-alias" : "");
      go.textContent = label;
      go.draggable = false;                 // 让按钮不抢 chip 的拖拽
      go.addEventListener("click", () => {
        if (!fileSerial) return pushStatus("warn", "请先勾选设备");
        els.filePath.value = p; gotoPath();
      });
      // ✎ 修改：别名 + 路径放同一面板一次填完，校验不通过就地提示、不关弹窗
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "fav-edit";
      edit.textContent = "✎";
      edit.title = "修改「" + label + "」的别名和路径";
      edit.draggable = false;
      edit.addEventListener("click", (e) => {
        e.stopPropagation();
        askFavPath({
          title: "修改常用路径", ok: "保存",
          alias: item.alias, path: p,
          hint: "别名只是显示名，不改变跳转路径",
          validate: (alias, v) => favPathValidate(v, idx),
        }).then((r) => {
          if (!r) return;
          fileFavPaths[idx] = { path: r.path, alias: r.alias };
          renderFileFavChips(); _persistFileFavPaths();
        });
      });
      const del = document.createElement("button");
      del.type = "button";
      del.className = "fav-del";
      del.textContent = "×";
      del.title = "从常用路径移除 " + label;
      del.draggable = false;
      del.addEventListener("click", (e) => {
        e.stopPropagation();
        fileFavPaths = fileFavPaths.filter((x, i) => i !== idx);
        if (!fileFavPaths.length) fileFavPaths = FILE_FAV_DEFAULT.map((x) => ({ ...x }));
        renderFileFavChips(); _persistFileFavPaths();
      });
      chip.appendChild(go); chip.appendChild(edit); chip.appendChild(del);
      box.appendChild(chip);
    });
    // 「＋」添加：默认带入当前浏览目录，用户可改成任意路径。
    const add = document.createElement("button");
    add.type = "button";
    add.className = "fav-chip fav-add";
    add.textContent = "＋";
    add.title = "添加常用路径（默认带入当前浏览目录）";
    add.addEventListener("click", () => {
      askFavPath({
        title: "添加常用路径", ok: "添加",
        alias: "", path: filePath || "/",
        hint: "点击 chip 即可快速填入地址栏并跳转",
        validate: (alias, v) => favPathValidate(v, -1),
      }).then((r) => {
        if (!r) return;
        fileFavPaths.push({ path: r.path, alias: r.alias });
        if (fileFavPaths.length > FILE_FAV_MAX) fileFavPaths.shift();
        renderFileFavChips(); _persistFileFavPaths();
      });
    });
    box.appendChild(add);
  }
  // 预注册一批常见 adb 命令作为 Tab 补全候选（第一词补全用）。
  // allCommands 里是用户的卡片命令，而 adb / powershell 原生命令不属于
  // 那一类——Tab 补全第一词时应该都列出来。
  const BUILTIN_CMD_FIRST_WORDS = [
    "adb","cd","chdir","Get-Location","Set-Location","Get-ChildItem","Get-Process","Get-Service",
    "Stop-Process","Stop-Service","Start-Service","Get-NetAdapter","Get-NetIPAddress",
    "Select-String","Get-Content","Get-ItemProperty","Set-ItemProperty",
    "Get-WmiObject","Get-CimInstance","Invoke-WebRequest","curl","dir","ls","pwd",
    "Get-History","Clear-History","Remove-Item","Copy-Item","Move-Item","New-Item",
    "Get-Volume","Get-Disk","ipconfig","netstat","tasklist","taskkill","ping"
  ];

  // 主 tab（设备指令 / 工具 / 性能监控 / Logcat / 文件 / 关于）当前停留项。
  // 落盘 main_active_tab，下次启动由 restoreMainTab 恢复（与工具区子 tab 同一套约定）。
  let mainActiveTab = "cmd";

  /* ---------------- 指令台工作区（子 tab / 多开） ----------------
     每个工作区是一套完整的「指令台 + 指令输出」，后端各自一条独立会话，
     所以能真的同时跑；指令库（命令本身）仍全局共享一份 —— 多开是为了并行
     做事，不是养多份互相不知道对方存在的命令表。

     实现要点：默认工作区（w1）的元素就是 index.html 里原有的那批（id 不变，
     既有页面与测试全都按 id 找它）。新建的工作区靠**克隆 w1 的面板**得到，
     克隆体把每个 [id] 改成 data-role —— 同一份文档里不能有重复 id，而
     CSS/查询又需要认得出「这里是输出区」。取元素统一走 wsRole()，两边的
     写法因此一致。 */
  const WS_MAX = 8;                 // 工作区上限（后端 WS_MAX 同值，双保险）
  const WS_NAME_MAX = 24;           // 工作区名长度上限（与后端 ws_open 的截断一致）
  const wsMap = new Map();          // id -> 工作区对象
  let wsActive = "w1";              // 当前显示的工作区
  let wsRestoring = false;          // 启动恢复布局期间：不要回写 cmd_active_ws
  let wsSeq = 1;                    // 新建时用的序号（w2、w3…），不复用已关闭的
  let wsRenaming = null;            // 正在重命名的工作区 id（渲染让路，见 renderWsTabs）
  let wsRenameReplay = false;       // 重命名期间被跳过的渲染，结束后补一次
  // 指令台左栏收起态（38px 窄轨 + 展开按钮）。偏好是全局的（config.json 里只有
  // 一个 cmd_panel_collapsed），启动恢复与新建工作区都套同一份；每块面板收起前
  // 的内联宽度各自记在自己的工作区对象上（只有被分隔条拖过才存在）。
  let cmdPanelCollapsed = false;

  function wsRole(root, role) {
    if (!root) return null;
    return root.querySelector('[data-role="' + role + '"]')
      || root.querySelector("#" + role);
  }

  function wsOf(id) {
    return wsMap.get(id) || wsMap.get("w1") || null;
  }

  /* 事件分流用**严格**查找：后端事件里的 ws 可能指向一个刚被关掉的工作区
     （关闭时先 stop_run，kill 生效前会话仍可能吐出最后几行输出，或有一条在途
     的 stop_state）。若这里像 wsOf 那样回落到 w1，这些输出会被写进默认工作区的
     面板、stop_state 还会把 w1 的「停止」按钮态改成别人的状态 —— 用户看到的
     正是「关掉的工作区把内容倒进了工作区 1」。closeWorkspace 对用户的承诺是
     「其中的输出一并丢弃」，故找不到就丢弃，不回落。 */
  function wsEventTarget(id) {
    return wsMap.get(id || "w1") || null;
  }

  function curWs() {
    return wsOf(wsActive);
  }

  /* ---------------- 按钮图标（统一内联 SVG，跟随 currentColor 适配主题） ----------------
     图标集中在此一处定义，HTML 上只需给按钮加 data-icon="名字"，脚本启动时注入；
     好处：几十个按钮不必各写一大段内联 SVG，线条风格（24 网格 / 2px 描边 / 圆角端点）
     统一，也方便随时增删。目录 / 文件表格里动态生成的按钮走 mkAct(text, act, icon)
     复用同一套图标（点击由 #file-body 的事件委托统一处理，不再逐行挂监听）。 */
  const BTN_ICONS = {
    "select-all": '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    "refresh": '<path d="M23 4v6h-6"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "trash": '<path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/>',
    "play": '<path d="M7 4l13 8-13 8z"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
    "folder": '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
    "folder-plus": '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/><path d="M12 11v6"/><path d="M9 14h6"/>',
    "file-plus": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M12 12v6"/><path d="M9 15h6"/>',
    "camera": '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    "record": '<circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2.3" fill="currentColor" stroke="none"/>',
    "monitor": '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/>',
    "pulse": '<path d="M2 12h4l3-8 4 16 3-8h6"/>',
    "report": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 17v-3"/><path d="M12 17v-6"/><path d="M16 17v-4"/>',
    "sliders": '<path d="M4 6h9"/><path d="M19 6h1"/><circle cx="16" cy="6" r="2.2"/><path d="M4 12h3"/><path d="M13 12h7"/><circle cx="10" cy="12" r="2.2"/><path d="M4 18h9"/><path d="M19 18h1"/><circle cx="16" cy="18" r="2.2"/>',
    // 监测项设置（齿轮）：与「阈值」的滑杆并列，一个管采什么、一个管怎么判
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.6 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.6a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9c.14.36.4.67.75.88H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "arrow-up": '<path d="M12 19V5"/><path d="M5 12l7-7 7 7"/>',
    // 返回上级（corner-up-left）：上一步/回退到父目录
    "corner-up-left": '<polyline points="9 14 4 9 9 4"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/>',
    // 使用说明（book / 手册）
    "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    // 关于（info / 信息）：圆圈里一个 i，与配置齿轮 / 使用说明书本同一套线性风格
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "upload": '<path d="M12 15V4"/><path d="M7 9l5-5 5 5"/><path d="M5 20h14"/>',
    "download": '<path d="M12 4v11"/><path d="M7 11l5 5 5-5"/><path d="M5 20h14"/>',
    "eye": '<path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/>',
    "edit": '<path d="M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5z"/>',
    "save": '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8"/><path d="M7 3v5h8"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    // 无线调试（Wi-Fi ADB）：扇形信号 + 中心点
    "wifi": '<path d="M2 8.5a15 15 0 0 1 20 0"/><path d="M5.5 12.5a10 10 0 0 1 13 0"/><path d="M9 16.5a5 5 0 0 1 6 0"/><circle cx="12" cy="20" r="1"/>',
    // 重启设备（电源符号）：与「刷新」区分，明确是让设备断电重启
    "power": '<path d="M12 2v10"/><path d="M18.36 6.64a9 9 0 1 1-12.73 0"/>',
    // adb root（盾牌 + 钥匙孔）：提权 / 以 root 重启 adbd
    "root": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><circle cx="12" cy="11" r="1.8"/><path d="M12 12.8V16"/>',
    // adb remount（叠层）：把系统分区从只读重新挂载为可写
    "remount": '<path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="M2 12l10 5 10-5"/><path d="M2 17l10 5 10-5"/>',
    // 应用安装包：盒子 + 向下的箭头
    "package": '<path d="M21 8l-9-5-9 5v8l9 5 9-5z"/><path d="M3 8l9 5 9-5"/><path d="M12 13v8"/>',
    "x": '<path d="M18 6L6 18"/><path d="M6 6l12 12"/>',
    // 指令台收起 / 展开（窄轨里的那一个可点目标）：必须存在于图标表里，
    // 否则 data-icon 注入时取不到图形，按钮就是一个看不见的空壳
    "caret-left": '<path d="M15 5l-7 7 7 7"/>',
    "caret-right": '<path d="M9 5l7 7-7 7"/>',
  };
  const SVG_NS = "http://www.w3.org/2000/svg";
  function makeIcon(name) {
    const inner = BTN_ICONS[name];
    if (!inner) return null;
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "btn-ic");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.innerHTML = inner;   // 图标串为本文件内定义的静态可信内容
    return svg;
  }
  /* 给带 data-icon 的按钮注入图标（幂等；已有内联 svg 的按钮跳过，避免出现双图标）。
     插入到 firstChild 之前，标签文字作为后续文本节点保留，textContent 不变。 */
  function decorateIcons(root) {
    (root || document).querySelectorAll("[data-icon]").forEach((el) => {
      if (el.dataset.iconDone === "1") return;
      el.dataset.iconDone = "1";
      if (el.querySelector("svg")) return;
      const svg = makeIcon(el.dataset.icon);
      if (svg) el.insertBefore(svg, el.firstChild);
    });
  }

  /* ---------------- 通用工具 ---------------- */
  // 指令输出 / 状态区：高频输出（大段命令回显、状态流）时，把行压入队列、下一帧
  // 一次性用 DocumentFragment 插入，只在末尾读一次 scrollHeight——避免逐行 appendChild
  // + 每行强制重排（logcat 区已用同样手法规避，这里对齐）。各容器独立队列。
  const _outQueues = new Map();   // container -> [{text, cls, forceScroll}]
  let _outFrame = null;

  function _flushOut() {
    _outFrame = null;
    for (const [container, items] of _outQueues) {
      _outQueues.delete(container);
      if (!items.length) continue;
      // 同一容器语义一致（状态区不强制跟随 / 指令输出区始终滚到底），any 即为强制
      const forceScroll = items.some((it) => it.forceScroll);
      // 插入前判定是否接近底部：非强制区仅在用户已贴近底部时才跟随，不打扰回看历史
      const nearBottom = container.scrollTop + container.clientHeight >= container.scrollHeight - 24;
      const frag = document.createDocumentFragment();
      for (const it of items) {
        const div = document.createElement("div");
        div.className = "line" + (it.cls ? " " + it.cls : "");
        div.textContent = it.text;
        frag.appendChild(div);
      }
      container.appendChild(frag);
      trimHead(container, CONSOLE_MAX_LINES);
      if (forceScroll || nearBottom) container.scrollTop = container.scrollHeight;
    }
  }

  function pushLine(container, text, cls, forceScroll) {
    let q = _outQueues.get(container);
    if (!q) { q = []; _outQueues.set(container, q); }
    q.push({ text, cls, forceScroll: !!forceScroll });
    // 队列上限 = 容器最终保留的行数：多出来的行无论插不插进去都会被 trimHead 裁掉，
    // 插了纯属白干。没有这道限流时，窗口最小化期间 WebView2 会节流
    // requestAnimationFrame，而 400ms 的事件轮询照常把行压进队列 —— 恢复窗口的
    // 那一帧要一次性创建并插入几万个 DOM 节点（随后又删掉绝大多数），形成一次数秒的
    // 同步长任务，界面直接卡住。只保留最新的一批即可，可见结果完全不变。
    if (q.length > CONSOLE_MAX_LINES) q.splice(0, q.length - CONSOLE_MAX_LINES);
    if (_outFrame === null) {
      if (window.requestAnimationFrame) _outFrame = window.requestAnimationFrame(_flushOut);
      else _outFrame = setTimeout(_flushOut, 16);
    }
  }

  // 清空某容器：DOM 与待渲染队列一起清，供 clear 事件 / 列表重渲前调用，
  // 否则上一批尚未 flush 的队列会在清空后又把旧行插回来。
  function clearOut(container) {
    _outQueues.delete(container);
    container.innerHTML = "";
  }

  /** 把后端 ShellSession.current_dir 转成 cmd 风格 prompt：
   *  - Windows 路径（盘符开头）→ "PS D:\Foo\Bar>"
   *  - Unix 路径（/ 开头）→ "$ /home/user>"
   *  - 其他/空 → ">"
   *  路径过长时保持原样（CSS 里 max-width + text-overflow 处理省略）。 */
  function formatPrompt(cwd) {
    if (!cwd) return ">";
    cwd = String(cwd).trim();
    if (!cwd) return ">";
    if (/^[A-Za-z]:[\\/]/.test(cwd)) return "PS " + cwd + ">";   // Windows 盘符
    if (cwd.startsWith("/")) return "$ " + cwd + ">";            // Unix
    return cwd + ">";
  }

  /* 拉取某工作区会话的当前路径回填 prompt。
     首屏 boot / 新建工作区时调一次：平时靠 sentinel|path 事件实时更新，但事件
     丢失或会话刚建时前端拿不到路径，这里补一条同步拉取通道，保证「当前路径」
     始终可见而不是停在占位的 C:\Users\>。title 回填完整路径（CSS 会截断显示）。 */
  function refreshPromptCwd(ws) {
    if (!ws || !api || typeof api.cmd_cwd !== "function") return;
    const target = ws;
    callApi(api.cmd_cwd(target.id), 5).then((r) => {
      if (r && r.ok && r.cwd && target.promptEl) {
        target.promptEl.textContent = formatPrompt(r.cwd);
        target.promptEl.title = r.cwd;
      }
    });
  }

  /* 一次性裁剪容器头部超出的行。
     逐行 removeChild 每删一行触发一次重排：日志/输出密集时（一次 flush 插入
     几百行、同时裁掉几百行）足以造成可感卡顿。用 Range 把待删区间一次删掉，
     把 N 次重排压成 1 次。返回实际删除的行数。 */
  function trimHead(container, maxLines) {
    const over = container.childElementCount - maxLines;
    if (over <= 0) return 0;
    const last = container.children[over - 1];   // 待删区间 = [0, over-1]
    if (!last) {
      const n = container.childElementCount;
      container.textContent = "";
      return n;
    }
    const range = document.createRange();
    range.setStartBefore(container.firstElementChild);
    range.setEndAfter(last);
    range.deleteContents();
    return over;
  }
  /* 运行日志时间戳：每条状态行前面挂 [HH:MM:SS]（本地 24 小时制）。
     长录制收尾常跨分钟、又夹杂设备失联/重连事件，没有时间根本无法判断
     「哪一步卡了多久 / 先后是否颠倒」。只加在状态日志行与顶栏跑马灯；
     toast / 弹窗用原文（瞬时提示带时间戳反而冗余）。
     用固定宽度的两位补零，对齐后扫读更快；毫秒对分钟级收尾无意义，省去。 */
  function logStamp() {
    const d = new Date();
    const p2 = (n) => (n < 10 ? "0" + n : String(n));
    return "[" + p2(d.getHours()) + ":" + p2(d.getMinutes()) + ":" + p2(d.getSeconds()) + "] ";
  }

  const pushStatus = (type, text, opts) => {
    // 状态信息只有一处 DOM（弹窗里的 #status）；顶栏跑马灯是它的概览投影。
    const cls = type === "err" ? "err" : type === "warn" ? "warn"
             : type === "ok" ? "ok" : type === "info" ? "info" : "dim";
    const stamped = logStamp() + (text == null ? "" : String(text));
    pushLine(els.status, stamped, cls);
    pushTicker(stamped, cls);
    // 高优先级提示语：错误级一律弹 toast；后端显式 toast 标记的警告也弹
    if (type === "err" || (opts && opts.toast)) showToast(type, text);
    // 关键告警：**不点就不消失**的弹窗。与 toast 并存 —— toast 负责「此刻在看屏幕」
    // 的那部分注意力，弹窗负责「人不在、或正在别处点」的那部分。少任何一层都会
    // 重演「录屏好好的、日志少了 24 分钟却没人知道」。
    if (opts && opts.alert) {
      showAlert({ title: opts.alertTitle || "", items: [{ level: type, text: text }] });
    }
  };

  /* ---------------- 顶栏最近日志条（全局运行信息概览） ----------------
     状态行有两个去处：弹窗里的 #status（全量、可框选复制，唯一 DOM）与顶栏
     固定单行日志条（只显示最近一条 + 语义色，超长 CSS 省略号）。DOM 由
     pushLine 批量插入，日志条另用轻量数组镜像 —— 只需「最新一条」，不必从
     DOM 里回读，更不能让每次 flush 都重排一遍 DOM。 */
  const TICKER_MS = 220;          // 刷新节流：一批命令回显可能瞬间几十行
  const statusLog = [];           // {text, cls} 镜像，与 #status 的行上限一致
  let _tickerTimer = null;

  function pushTicker(text, cls) {
    statusLog.push({ text: text, cls: cls });
    // 上限与 DOM 侧 CONSOLE_MAX_LINES 一致：跑马灯只是镜像，不做第二套裁剪口径
    if (statusLog.length > CONSOLE_MAX_LINES)
      statusLog.splice(0, statusLog.length - CONSOLE_MAX_LINES);
    if (_tickerTimer !== null) return;
    _tickerTimer = setTimeout(() => { _tickerTimer = null; renderTicker(); }, TICKER_MS);
  }

  function clearStatus() {
    clearOut(els.status);
    statusLog.length = 0;
    renderTicker();
  }

  /* 顶栏日志条：固定单行显示最近一条（不做跑马灯），超长由 CSS 省略号裁切；
     点击仍打开完整状态历史弹窗（#status 住在弹窗里）。 */
  function renderTicker() {
    if (!els.statusTicker || !els.tickerSeqA) return;
    const last = statusLog.length ? statusLog[statusLog.length - 1] : null;
    els.tickerSeqA.textContent = last ? last.text : "暂无状态 · 点击查看完整信息";
    els.tickerSeqA.className = "ticker-line" +
      (last && last.cls && last.cls !== "dim" ? " " + last.cls : "");
    els.tickerLed.className = "ticker-led" +
      (last && last.cls && last.cls !== "dim" ? " " + last.cls : "");
    els.tickerCount.textContent = String(statusLog.length);
    els.statusTicker.title = last
      ? "点击查看完整状态信息（最新：" + last.text + "）" : "点击查看完整状态信息";
  }

  /* ---------------- 状态信息弹窗（点击顶栏日志条展开） ----------------
     #status 一直住在弹窗里，关闭只是整块随弹窗隐藏 —— 不做「搬进搬出」的 DOM
     搬家，避免搬动过程中丢失选区或打断未落地的渲染队列。 */
  function openStatusModal() {
    if (!els.statusModal) return;
    els.statusModal.classList.remove("hidden");
    els.status.scrollTop = els.status.scrollHeight;   // 打开即看最新
    if (els.statusModalClose) els.statusModalClose.focus();
  }
  function closeStatusModal() {
    if (els.statusModal) els.statusModal.classList.add("hidden");
  }

  /* ---------------- 运行日志弹窗（配置页「查看日志」展开） ----------------
     日志记录在程序内存的环形缓冲里（后端 core.runtime_log，不再生成 logs
     目录）。打开时向后端拉最近若干行，逐行渲染成 .line（与状态区同一套
     可框选样式）；复制按钮在「有框选 → 只复制选区，否则复制全文」。 */
  async function openLogModal() {
    if (!els.logModal || !els.logView) return;
    els.logView.textContent = "";
    const res = await callApi(api.runtime_log_recent(500));
    const lines = (res && res.ok && Array.isArray(res.lines)) ? res.lines : [];
    const frag = document.createDocumentFragment();
    for (const ln of lines) {
      const d = document.createElement("div");
      d.className = "line";
      d.textContent = ln;
      frag.appendChild(d);
    }
    if (!lines.length) {
      const d = document.createElement("div");
      d.className = "line dim";
      d.textContent = "（缓冲里还没有日志）";
      frag.appendChild(d);
    }
    els.logView.appendChild(frag);
    if (els.logModalHint) {
      els.logModalHint.textContent = (res && res.ok)
        ? `程序内存环形缓冲 ${res.count} 条 · 显示最近 ${lines.length} 条 · 最新在底部`
        : "程序内存环形缓冲 · 最新在底部 · 可框选复制";
    }
    els.logModal.classList.remove("hidden");
    els.logView.scrollTop = els.logView.scrollHeight;   // 打开即看最新
    if (els.logModalClose) els.logModalClose.focus();
  }
  function closeLogModal() {
    if (els.logModal) els.logModal.classList.add("hidden");
  }
  function copyLogView() {
    if (!els.logView) return;
    // 与状态区一致：用户框选了就只复制选区，否则复制全部行
    const sel = window.getSelection && window.getSelection();
    const picked = (sel && sel.toString()
      && sel.anchorNode && els.logView.contains(sel.anchorNode))
      ? sel.toString() : "";
    const text = picked || Array.from(els.logView.querySelectorAll(".line"))
      .map((d) => d.textContent).join("\n");
    if (!text) { flashCopy(false); return; }
    copyToClipboard(text);
  }
  // 指令输出区：任何新内容都默认滚动到底部（forceScroll=true）
  // kind 决定配色：cmd 是用户下的命令（accent），err 是报错，info 是程序在命令流
  // 里的说明（比如「已进入交互式子 shell」）。除这三种以外统统按普通输出渲染。
  const CONSOLE_KINDS = { cmd: "cmd", err: "err", info: "info", ok: "ok", warn: "warn" };
  // 输出按工作区分流：事件的 ws 指向哪块面板就写哪块。默认工作区不带 ws 字段
  // （后端单工作区时代的载荷一字不差），故 p.ws || "w1"。
  const pushConsole = (kind, text, wsId) => {
    const ws = wsOf(wsId);
    if (!ws || !ws.consoleEl) return;
    pushLine(ws.consoleEl, text, CONSOLE_KINDS[kind] || "", true);
  };

  /* ---------------- Toast（高优先级提示弹窗） ----------------
     触发规则（在 pushStatus 中统一判定）：
       * type === 'err'   —— 所有错误级提示自动弹 toast（截图失败 / 录屏失败 /
         下载失败 / 命令未找到 …），与用户给的「⚠ 截图失败 …」示例一致；
       * 后端显式 toast 标记 —— 部分「关键但非错误」的警告（如麦克风启动失败、
         设备音频采集失败、录屏收尾失败）也弹 toast 强提醒。
     弹窗与状态信息并存：toast 负责即时强提醒（切 tab 也能看到），状态信息负责
     常驻可回看（顶栏跑马灯 + 点击弹窗）。纯 DOM/CSS/JS，兼容 pywebview。 */
  const TOAST_MAX = 4;                       // 同屏最多可见条数，超出淘汰最旧
  const TOAST_MS = { err: 10000, warn: 6000, ok: 4000, info: 4000 };

  function showToast(type, text) {
    if (!els.toastWrap) return;
    const ms = TOAST_MS[type] || 5000;
    const el = document.createElement("div");
    el.className = "toast toast--" + (type || "info");
    el.setAttribute("role", "alert");

    const body = document.createElement("div");
    body.className = "toast-body";
    body.textContent = text || "";

    const close = document.createElement("button");
    close.className = "toast-close";
    close.type = "button";
    close.setAttribute("aria-label", "关闭");
    close.textContent = "×";

    const bar = document.createElement("div");
    bar.className = "toast-bar";

    el.appendChild(close);
    el.appendChild(body);
    el.appendChild(bar);

    // 点击 toast 本体关闭；但用户在复制文本（有选区）时不误关
    el.addEventListener("click", () => {
      const sel = window.getSelection && window.getSelection();
      if (sel && String(sel)) return;
      dismissToast(el);
    });
    close.addEventListener("click", (e) => { e.stopPropagation(); dismissToast(el); });

    els.toastWrap.appendChild(el);
    // 倒计时进度条：宽度从 100% 收缩到 0
    if (window.requestAnimationFrame) {
      requestAnimationFrame(() => {
        bar.style.transition = "width " + ms + "ms linear";
        bar.style.width = "0%";
      });
    } else {
      bar.style.width = "0%";
    }
    // 超出同屏上限时淘汰最旧（避免叠加过多）。
    // 必须保证每轮循环都真的移除一个节点：dismissToast 对「正在退场动画中」的
    // 节点旧实现会直接 return，childElementCount 不变 → 这里的 while 变成死循环，
    // JS 线程被占满、定时器再也无法触发，整个窗口就此永久卡死。
    while (els.toastWrap.childElementCount > TOAST_MAX) {
      const oldest = els.toastWrap.firstElementChild;
      if (!oldest || oldest === el) break;
      dismissToast(oldest, true);
      if (oldest.isConnected) oldest.remove();   // 兜底：确保循环一定推进
    }
    const timer = setTimeout(() => dismissToast(el), ms);
    el._toastTimer = timer;
  }

  function dismissToast(el, immediate) {
    if (!el) return;
    if (el._toastGone) {
      // 已经处于退场流程（动画 / 兜底计时器还没到点）：这里必须直接把节点摘掉。
      // 旧实现直接 return，调用方（超限淘汰循环）会因此永远无法推进 → 界面卡死。
      el.remove();
      return;
    }
    el._toastGone = true;
    if (el._toastTimer) clearTimeout(el._toastTimer);
    const reduce = window.matchMedia
      && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (immediate || reduce) { el.remove(); return; }
    el.classList.add("toast--out");
    el.addEventListener("transitionend", () => el.remove(), { once: true });
    setTimeout(() => el.remove(), 400);   // transitionend 兜底
  }


  /* ---------------- 受控设备（统一来源） ----------------
     左侧已勾选的在线设备 = 受控设备列表。
     · 多设备功能（设备指令/工具）：对全部受控设备广播。
     · 单设备功能（文件/Logcat）：取其中第一个作为当前活跃设备，并随勾选自动联动。
     所有 tab 共用同一份过滤逻辑，保证行为一致。 */
  function checkedDevices() { return devices.filter((d) => d.ok && d.checked); }
  function firstChecked() { const d = checkedDevices()[0]; return d ? d.serial : null; }

  /* 全局 API 调用超时（秒）。pywebview bridge 不一定支持 AbortController，
     这里用 Promise.race 实现——超时后前端不再 await，按钮/等待态立即恢复；
     后端请求仍可能在跑（对于 refresh 等后台操作，后端会通过事件总线推送
     结果，不受超时影响）。某些长操作应显式传 timeout=0 禁用超时：
     · take_events —— 只是从 deque 取事件，正常情况下微秒级返回；
     · screen_record_stop / screen_record_cancel —— 收尾链路（停 native 会话 /
       等成片落盘 / 打包）远超 15 秒，超时只会制造「假失败 + 真成功」并存的
       报错，还会提前解锁按钮；后端各步有界、promise 必然落定，不怕等。
     · ui_dump —— 元素审查单次采集含「dump + 截图 + 稳定性二次 dump」，
       monkey 压测刚结束时设备端 uiautomator 忙碌，单通道就可能十几秒；
       固定 15s 会先报「请求超时」、随后后端又返回真实失败，两个错误叠加。
       后端每个 adb 步骤都有超时、promise 必然落定，故同样不限时。 */
  const API_TIMEOUT_S = 15;
  /* 启动预算：慢机器（WebView2 冷启动 / EDR 扫描 / 受控目录）从「桥接对象
     出现」到「消息真正送达后端」可能要几分钟。启动阶段不能只等 8s、失败后
     只重试一次；这里在 10 分钟内持续重试 boot()，单次调用给 20s。 */
  const BOOT_BUDGET_MS = 10 * 60 * 1000;
  const BOOT_CALL_TIMEOUT_S = 20;

  /* 前端异常上报：WebView2 的控制台用户看不到，「点了没反应」在后端日志里
     也毫无痕迹，只有把 JS 异常写进统一运行日志才能串起完整时间线。
     两层节流（前端 2s + 后端 2s）防止坏数据洪流把日志刷爆。
     刻意不走 callApi：callApi 自己的失败也要上报，走它会形成递归。 */
  const _feLogLast = Object.create(null);
  function reportFrontend(level, message, extra) {
    try {
      if (!api || typeof api.report_frontend_log !== "function") return;
      const msg = String(message || "");
      const key = level + "|" + msg.slice(0, 120);
      const now = Date.now();
      if (now - (_feLogLast[key] || 0) < 2000) return;
      _feLogLast[key] = now;
      const p = api.report_frontend_log(level, msg, extra || {});
      if (p && typeof p.catch === "function") p.catch(() => {});
    } catch (_) { /* 上报失败绝不能反过来干扰业务 */ }
  }

  async function callApi(promise, timeout = API_TIMEOUT_S) {
    if (timeout === 0) {
      try { return await promise; }
      catch (e) {
        const msg = e && e.message ? e.message : String(e);
        pushStatus("err", "调用后端失败：" + msg);
        reportFrontend("error", "callApi failed", { error: msg, timeout: 0 });
        return null;
      }
    }
    let timer;
    const timeoutPromise = new Promise((_, rej) => {
      timer = setTimeout(() => rej(new Error(`请求超时（${timeout}s）`)), timeout * 1000);
    });
    try {
      return await Promise.race([promise, timeoutPromise]);
    } catch (e) {
      const msg = e && e.message ? e.message : String(e);
      pushStatus("err", "调用后端失败：" + msg);
      reportFrontend("error", "callApi failed", { error: msg, timeout: timeout });
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  /* 通用按钮等待态：耗时操作点击后，除了禁用之外再给一个看得见的转圈。
     只负责视觉与 aria，**不改 disabled** —— 各业务的禁用/恢复各有自己的
     状态机（截图 shot_state、安装 apk_state…），这里若顺手放开会把状态冲掉。
     幂等：重复 set true/false 都安全。 */
  function markBtnBusy(btn, busy) {
    if (!btn) return;
    const on = !!busy;
    btn.classList.toggle("is-loading", on);
    if (on) btn.setAttribute("aria-busy", "true");
    else btn.removeAttribute("aria-busy");
  }

  /* ---------------- 二次确认弹窗（应用内自绘） ----------------
     为什么不用 window.confirm：pywebview 各版本对它的支持并不一致 —— 部分版本里
     它是个空函数，调用返回 undefined，于是 `!confirm(...)` 恒为 true，点「取消录制」
     会**一声不响地什么都不做**：按钮像坏的、没有提示、数据也没删。这类「点了没
     反应」是最难自查的静默失败，而它偏偏发生在「删除」这个最不该含糊的入口上。
     自绘还顺带换来两件事：默认焦点落在「否」（顺手一个回车不会删数据），以及
     能把「到底删哪些文件」写清楚，而不是一句笼统的「确定要取消吗」。

     askConfirm(opts) → Promise<boolean>：只有用户明确点了「是」才 resolve(true)。
     其余一切出口（否 / × / 遮罩 / Esc / 界面里没有这个弹窗）都是 false。
     调用方只认 true —— 没确认就绝不动手。 */
  let confirmResolve = null;     // 当前等待中的那次确认（同一时刻只允许一个）

  function askConfirm(opts) {
    const o = opts || {};
    return new Promise((resolve) => {
      if (!els.confirmModal || !els.confirmYes || !els.confirmNo) {
        // 界面里没有这个弹窗（裁剪过的 HTML / 版本错配）：**直接判否**。
        // 绝不能「没有弹窗就当他同意了」—— 那正好是删数据最不该走的分支。
        // 但也不能一声不响：按钮点了毫无反应，用户只会以为程序卡了。
        pushStatus("warn", "⚠ 无法确认：界面里缺少确认弹窗，已按「否」处理，未做任何删除");
        resolve(false);
        return;
      }
      // 已经有一个在等：先把上一个判否收掉。否则旧的那个 Promise 永远不 resolve，
      // 它的调用方就一直卡在 await 上（按钮已锁、状态栏停在「正在…」）。
      const prev = confirmResolve;
      confirmResolve = null;
      if (prev) prev(false);

      if (els.confirmTitle) els.confirmTitle.textContent = o.title || "确认操作";
      if (els.confirmText) els.confirmText.textContent = o.text || "";
      els.confirmYes.textContent = o.yes || "确定";
      els.confirmNo.textContent = o.no || "取消";
      // 「是」的配色跟着后果走：会删东西的才用警示色，普通确认用强调色。
      // 两个类都显式 toggle（不是只加不减）：同一个弹窗会复用，残留上一次的
      // 配色会让「只是普通确认」看起来像「要删东西」。
      els.confirmYes.classList.toggle("warn", !!o.danger);
      els.confirmYes.classList.toggle("accent", !o.danger);

      confirmResolve = resolve;
      els.confirmModal.classList.remove("hidden");
      // 默认焦点给「否」：弹窗里最容易被顺手按下的是回车，落在「否」上才是安全侧
      try { els.confirmNo.focus(); } catch (_) { /* 个别环境没有 focus */ }
    });
  }

  /* 关闭弹窗并给出答案。重复关闭是安全的（后一次 no-op）：
     点「是」之后紧接着按 Esc，不能让同一个 Promise 被 resolve 两次。 */
  function settleConfirm(answer) {
    if (!els.confirmModal) return;
    els.confirmModal.classList.add("hidden");
    const fn = confirmResolve;
    confirmResolve = null;
    if (fn) fn(answer === true);
  }

  /* Tab 在弹窗内循环：焦点跑到背后的界面上，键盘用户的下一次回车就可能落在
     背后的某个按钮上 —— 弹窗还开着，看起来就像弹窗失灵。 */
  function trapConfirmTab(e) {
    if (!els.confirmModal || els.confirmModal.classList.contains("hidden")) return;
    const items = [els.confirmNo, els.confirmYes, els.confirmX]
      .filter((el) => el && !el.disabled);
    if (!items.length) return;
    e.preventDefault();
    const cur = items.indexOf(document.activeElement);
    const next = e.shiftKey
      ? (cur <= 0 ? items.length - 1 : cur - 1)
      : (cur === items.length - 1 ? 0 : cur + 1);
    try { items[next].focus(); } catch (_) { /* 同上 */ }
  }

  /* ---------------- 输入弹窗（应用内自绘，替代 window.prompt） ----------------
     与 confirm 同一个理由：pywebview 各版本对 prompt 的支持也不一致，部分版本直接
     返回 null —— 那样「重命名 / 新建文件 / 新建文件夹」会点了毫无反应，连报错都没
     有。askInput(opts) → Promise<string|null>：只有用户明确点「确定」且内容非空才给
     字符串，其余出口（取消 / × / 遮罩 / Esc / 界面里没有这个弹窗）一律 null。 */
  let inputResolve = null;      // 当前等待中的那次输入（同一时刻只允许一个）
  let inputAllowEmpty = false;  // 本次输入是否允许空串作为有效答案（别名可留空）
  const INPUT_MAX = 120;        // 输入长度上限（挡住误粘贴整段文本，不是业务限制）

  function askInput(opts) {
    const o = opts || {};
    return new Promise((resolve) => {
      if (!els.inputModal || !els.inputField || !els.inputYes || !els.inputNo) {
        // 与确认弹窗同样的取舍：缺弹窗时**绝不当成用户输入了内容**，
        // 但要吭一声，否则用户只会觉得按钮坏了。
        pushStatus("warn", "⚠ 界面里缺少输入弹窗，已取消这次操作，未做任何改动");
        resolve(null);
        return;
      }
      // 已经有一个在等：先把上一个判取消收掉，否则它的调用方永远卡在 await 上
      const prev = inputResolve;
      inputResolve = null;
      if (prev) prev(null);

      if (els.inputTitle) els.inputTitle.textContent = o.title || "输入";
      if (els.inputLabel) els.inputLabel.textContent = o.label || "";
      if (els.inputHint) els.inputHint.textContent = o.hint || "";
      els.inputYes.textContent = o.ok || "确定";
      els.inputNo.textContent = o.cancel || "取消";
      els.inputField.value = o.value || "";
      els.inputField.placeholder = o.placeholder || "";
      els.inputField.maxLength = o.maxLength || INPUT_MAX;
      // 默认「空白 = 取消」（见 settleInput）。个别场景（如别名可留空）需要
      // 区分「用户清空后确定」与「取消」，置 allowEmpty 后空值回传 ""。
      inputAllowEmpty = !!o.allowEmpty;

      inputResolve = resolve;
      els.inputModal.classList.remove("hidden");
      // 默认聚焦并全选：重命名最常见的是「改个后缀 / 改一段」，全选后直接敲新的
      try { els.inputField.focus(); els.inputField.select(); } catch (_) { /* 个别环境没有 focus */ }
    });
  }

  /* 关闭输入弹窗并给出答案。重复关闭安全（后一次 no-op）：点了「确定」再按 Esc
     不能让同一个 Promise 被 resolve 两次。 */
  function settleInput(ok) {
    if (!els.inputModal || els.inputModal.classList.contains("hidden")) return;
    const raw = els.inputField ? els.inputField.value : "";
    els.inputModal.classList.add("hidden");
    const fn = inputResolve;
    inputResolve = null;
    if (!fn) return;
    const text = String(raw == null ? "" : raw).trim();
    // 默认空白 = 取消；allowEmpty 时「确定 + 空」回传 ""（别名留空场景）
    fn(ok ? (text || (inputAllowEmpty ? "" : null)) : null);
  }

  function trapInputTab(e) {
    if (!els.inputModal || els.inputModal.classList.contains("hidden")) return;
    const items = [els.inputField, els.inputNo, els.inputYes, els.inputX]
      .filter((el) => el && !el.disabled);
    if (!items.length) return;
    e.preventDefault();
    const cur = items.indexOf(document.activeElement);
    const next = e.shiftKey
      ? (cur <= 0 ? items.length - 1 : cur - 1)
      : (cur === items.length - 1 ? 0 : cur + 1);
    try { items[next].focus(); } catch (_) { /* 同上 */ }
  }

  /* ---------------- 常用路径编辑弹窗（别名 + 路径一次填完） ----------------
     与输入弹窗同样自绘（理由见上）。askFavPath(opts) → Promise<{alias,path}|null>：
     只有点「保存」且校验通过才回传对象，取消 / × / 遮罩 / Esc 一律 null。
     校验失败就地显示错误、不关弹窗、不清空已填内容，改完再存即可——这是把
     原来「别名 → 下一步 → 路径 → 保存」两步并作一步的关键：用户不必因为一个
     路径写错就把两格重填一遍。 */
  let favResolve = null;        // 当前等待中的那次编辑（同一时刻只允许一个）
  let favValidate = null;       // 本次保存的校验钩子(alias,path)→错误信息|null

  function askFavPath(opts) {
    const o = opts || {};
    return new Promise((resolve) => {
      if (!els.favModal || !els.favAlias || !els.favPath || !els.favYes || !els.favNo) {
        pushStatus("warn", "⚠ 界面里缺少常用路径编辑弹窗，已取消这次操作，未做任何改动");
        resolve(null);
        return;
      }
      // 已经有一个在等：先把上一个判取消收掉，否则它的调用方永远卡在 await 上
      const prev = favResolve;
      favResolve = null;
      if (prev) prev(null);

      if (els.favTitle) els.favTitle.textContent = o.title || "编辑常用路径";
      if (els.favHint) els.favHint.textContent = o.hint || "";
      els.favYes.textContent = o.ok || "保存";
      els.favNo.textContent = o.cancel || "取消";
      els.favAlias.value = o.alias || "";
      els.favAlias.placeholder = o.aliasPlaceholder || "例如：相册";
      els.favPath.value = o.path || "";
      els.favPath.placeholder = o.pathPlaceholder || "/sdcard/DCIM";
      els.favAlias.maxLength = els.favPath.maxLength = o.maxLength || INPUT_MAX;
      if (els.favError) { els.favError.textContent = ""; els.favError.hidden = true; }

      favValidate = typeof o.validate === "function" ? o.validate : null;
      favResolve = resolve;
      els.favModal.classList.remove("hidden");
      // 默认聚焦别名（第一格）；全选便于直接改，两格回车都能保存
      try { els.favAlias.focus(); els.favAlias.select(); } catch (_) {}
    });
  }

  /* 关闭编辑弹窗并给出答案。取消 / × / 遮罩 / Esc 一律 null；点保存先跑校验，
     不过就留在弹窗里显示错误。重复关闭安全（第二次已 hidden 直接 no-op）。 */
  function settleFavPath(ok) {
    if (!els.favModal || els.favModal.classList.contains("hidden")) return;
    if (ok) {
      const alias = String(els.favAlias ? els.favAlias.value : "").trim();
      const path = String(els.favPath ? els.favPath.value : "").trim();
      const err = favValidate ? favValidate(alias, path) : null;
      if (err) {
        if (els.favError) { els.favError.textContent = err; els.favError.hidden = false; }
        return;
      }
      els.favModal.classList.add("hidden");
      const fn = favResolve;
      favResolve = null; favValidate = null;
      if (fn) fn({ alias, path });
      return;
    }
    els.favModal.classList.add("hidden");
    const fn = favResolve;
    favResolve = null; favValidate = null;
    if (fn) fn(null);
  }

  function trapFavTab(e) {
    if (!els.favModal || els.favModal.classList.contains("hidden")) return;
    const items = [els.favAlias, els.favPath, els.favNo, els.favYes, els.favX]
      .filter((el) => el && !el.disabled);
    if (!items.length) return;
    e.preventDefault();
    const cur = items.indexOf(document.activeElement);
    const next = e.shiftKey
      ? (cur <= 0 ? items.length - 1 : cur - 1)
      : (cur === items.length - 1 ? 0 : cur + 1);
    try { items[next].focus(); } catch (_) { /* 同上 */ }
  }

  /* ---------------- 关键告警弹窗（不点「我知道了」不消失） ----------------
     出发点是一次真实的坏结果：用户录屏 20 多分钟，中途 USB 带宽被满缓冲 logcat
     占满、抓取被断开，收尾时「✓ 录屏已完成」和「日志只跟到 10:50」一前一后弹了
     toast —— 每条 6 秒自动消失。人当时在别的地方，一条都没记住，直到事后拿视频
     时间轴去对日志，才发现后 24 分钟是空的，那时既补不回来也说不清断在哪。

     结论就是：**「产物可能已经残缺」这类事不能靠会自己消失的提示**。toast 适合
     「顺带说一声」，而这种提示必须挡在用户面前、由他亲手关掉。几条设计取舍：

       · 不自动消失（没有计时器），也没有「淡出」路径；
       · 多条合并进**同一个**弹窗：多台设备同时出问题时连弹 5 个窗口，用户只会
         一顿乱点，等于没看；合并后他能一次看完再关。
       · 「查看状态信息」把完整过程摆出来（哪台设备、断在哪、为什么），弹窗里
         只放结论 —— 正文太长就没人读了。
       · Esc / × / 点遮罩都能关：误触不该让人以为界面卡住；关掉也只是少看一眼，
         状态栏里那条记录还在，不会丢。 */
  const alertItems = [];        // 当前弹窗里正在展示的条目 {level, text}
  let alertTitle = "";          // 首个触发者的标题（后来的不覆盖：先到的更贴近主因）
  let alertDropped = 0;         // 超出上限未展开的条数（底部小字说清，不静默丢）
  const ALERT_MAX_ITEMS = 12;   // 上限：再多也不是「一条条读」，不如去看状态信息

  function showAlert(opts) {
    const o = opts || {};
    const incoming = (o.items || (o.text ? [{ level: o.level, text: o.text }] : []))
      .filter((it) => it && it.text);
    if (!incoming.length) return false;
    if (!els.alertModal || !els.alertBody || !els.alertOk) {
      // 界面里没有这个弹窗（裁剪过的 HTML / 版本错配）：退回 toast，
      // 绝不能一声不响 —— 这正是本功能要消灭的那种「静默」。
      incoming.forEach((it) => showToast(it.level || "warn", it.text));
      return false;
    }
    if (!alertItems.length) alertTitle = o.title || "⚠ 需要确认的重要提示";
    incoming.forEach((it) => {
      // 同一句话不重复列（后端可能在收尾与播报两处都带同一条结论）
      if (alertItems.some((x) => x.text === it.text)) return;
      // 超上限不再往弹窗里塞（正文太长就没人读了），但也不静默丢掉：
      // 记下来在底部小字里说「还有 N 条见状态信息」，否则用户会以为就这些。
      if (alertItems.length >= ALERT_MAX_ITEMS) { alertDropped += 1; return; }
      alertItems.push({ level: it.level || "warn", text: it.text });
    });
    const wasOpen = alertOpen();
    renderAlert();
    els.alertModal.classList.remove("hidden");
    // 焦点落在唯一主动作上：Tab 出去不会落到背后的界面上，回车也只是关掉它。
    // 只在「弹窗本来没开」时抢一次：多条告警连续到达时反复 focus 会把用户
    // 正在读的位置顶回按钮上（他自己滚下去看第 5 条，下一台设备一报又跳回顶部）。
    if (!wasOpen) {
      try { els.alertOk.focus(); } catch (_) { /* 个别环境没有 focus */ }
    }
    return true;
  }

  function renderAlert() {
    if (!els.alertBody) return;
    if (els.alertTitle) els.alertTitle.textContent = alertTitle;
    els.alertBody.textContent = "";
    alertItems.forEach((it, i) => {
      const row = document.createElement("div");
      row.className = "alert-item alert-item--" + it.level;
      // 多条时才编号：一条时前面挂个「1.」纯属噪音
      row.textContent = (alertItems.length > 1 ? (i + 1) + ". " : "") + it.text;
      els.alertBody.appendChild(row);
    });
    if (els.alertHint) {
      const more = alertDropped
        ? "另有 " + alertDropped + " 条未在此展开，见状态信息。" : "";
      els.alertHint.textContent = (alertItems.length > 1
        ? "共 " + alertItems.length + " 条。" + more
        : "原因与处理过程都记在状态信息里（点击顶栏跑马灯也能打开）。" + more);
    }
  }

  function closeAlert() {
    if (!els.alertModal) return;
    els.alertModal.classList.add("hidden");
    alertItems.length = 0;
    alertTitle = "";
    alertDropped = 0;
    // 顺手把列表清空：留着旧条目虽然看不见（弹窗隐藏），但下一次打开若某条
    // 因为去重被跳过，屏幕上就会混进上一轮的残留 —— 那种「我没看到的告警
    // 怎么还在」比多清一次 DOM 难查得多。
    if (els.alertBody) els.alertBody.textContent = "";
    if (els.alertHint) els.alertHint.textContent = "";
  }

  function alertOpen() {
    return !!els.alertModal && !els.alertModal.classList.contains("hidden");
  }

  function trapAlertTab(e) {
    if (!alertOpen()) return;
    const items = [els.alertMore, els.alertOk, els.alertX]
      .filter((el) => el && !el.disabled);
    if (!items.length) return;
    e.preventDefault();
    const cur = items.indexOf(document.activeElement);
    const next = e.shiftKey
      ? (cur <= 0 ? items.length - 1 : cur - 1)
      : (cur === items.length - 1 ? 0 : cur + 1);
    try { items[next].focus(); } catch (_) { /* 同上 */ }
  }

  /* ---------------- 事件路由 ----------------
     逐条兜底：pollOnce 用递归 setTimeout 续约，任何一个 handler 抛异常都会让
     那一次续约**根本执行不到** —— 事件轮询从此彻底停止，界面表现为「日志不
     再滚、状态栏不再动、设备不刷新、会话按钮卡住」，只能重开程序。
     真实触发过：某台设备 logcat 行里混进非预期结构（协议漂移 / 手改 payload），
     或某个渲染函数踩到空节点。这里按事件逐条隔离，同一类事件只提示一次
     （坏数据可能每 400ms 来一条，不能让它把状态栏刷爆）。 */
  const _evErrNotified = Object.create(null);
  function safeHandleEvent(ev) {
    try {
      handleEvent(ev);
    } catch (e) {
      const kind = (ev && ev.kind) || "?";
      if (_evErrNotified[kind]) return;
      _evErrNotified[kind] = true;
      const msg = (e && e.message) ? e.message : String(e);
      reportFrontend("error", "event handler failed", { kind: kind, error: msg });
      try {
        pushStatus("err", "事件处理失败（" + kind + "）：" + msg
          + " —— 已跳过该事件，后续事件继续处理");
      } catch (_) { /* 状态栏本身出错也不能再往外抛 */ }
    }
  }

  function handleEvent(ev) {
    const p = ev.payload || {};
    switch (ev.kind) {
      case "booted": onBooted(p); break;
      case "device_metrics": {
        // 后端按 10s 周期推来的轻量指标：合并进 devMetrics，只刷新对应卡片的
        // 指标行（不重建整表，不打断 hover / 焦点）。perf 面板独立走 perf_poll，
        // 这里只管设备卡这一行。
        const items = p.items || {};
        Object.keys(items).forEach((serial) => {
          devMetrics[serial] = items[serial];
          const n = devCards.get(serial);
          if (n) updateDeviceMetrics(n);
        });
        break;
      }
      case "devices":
        devices = p.items || [];
        // 清掉已消失设备的指标，避免它重连后短暂显示过期数字
        (function () {
          const alive = new Set(devices.map((d) => d.serial));
          Object.keys(devMetrics).forEach((s) => { if (!alive.has(s)) delete devMetrics[s]; });
        })();
        renderDevices(); renderFileDev(); renderPerfDev(); onAbout();
        // Monkey 页正处于「指定应用」模式且设备刚就绪：补一次首次自动读取应用列表
        if (toolActiveTab === "monkey") maybeAutoLoadMonkeyPackages();
        // 无线设备是「连上/断开」时才出现在列表里的：弹窗开着时同步刷新，
        // 否则用户刚连上却看到「当前没有无线设备」，会以为没成功。
        if (els.wifiModal && !els.wifiModal.classList.contains("hidden")) refreshWifi();
        break;
      case "console": {
        const ws = wsEventTarget(p.ws || "w1");
        if (!ws || !ws.consoleEl) break;
        if (p.kind === "clear") clearOut(ws.consoleEl);
        else if (p.kind === "prompt") {
          // cmd 风格 prompt：ShellSession 非交互 run 结束后通过 sentinel|path
          // 上报当前 cwd → 后端 bus.push console({kind:"prompt", cwd})
          if (ws.promptEl) {
            ws.promptEl.textContent = formatPrompt(p.cwd);
            ws.promptEl.title = p.cwd || "当前工作目录";   // 悬停看完整路径
          }
        }
        else pushConsole(p.kind, p.text || "", ws.id);
        break;
      }
      case "status":
        if (p.type === "clear") clearStatus();
        else pushStatus(p.type, p.text || "", {
          toast: !!p.toast, alert: !!p.alert, alertTitle: p.alert_title || "",
        });
        break;
      case "tool":
        if (p.type === "clear") clearStatus();
        else if (["ok", "info", "err", "warn"].includes(p.type))
          pushStatus(p.type, p.text || "", {
            toast: !!p.toast, alert: !!p.alert, alertTitle: p.alert_title || "",
          });
        else if (p.type === "diag" && p.path) {
          // 诊断包产物：卡片里留一行指向结果 —— 状态栏/toast 会被后面的消息刷走，
          // 而「刚才那个包到底存哪了」是紧接着要用的信息。
          if (els.diagResult) {
            els.diagResult.textContent = String(p.path).split(/[\\/]/).pop() || p.path;
            els.diagResult.title = p.path;
            els.diagResult.classList.remove("dim");
          }
          maybeAutoOpen("diag", 400);
        } else if (p.type === "screenshot" && p.path) {
          // 每次截屏完在卡片下方生成预览图（默认宽度自适应、可拖拽改大小）
          showShotPreview(p.path);
          maybeAutoOpen("shot", 400);
        }
        break;
      case "stop_state": {
        // 停止按钮态按工作区同步：一个 tab 里点停止只该熄掉它自己那颗按钮。
        // 顺带把「该 tab 正在执行」的指示点一起同步 —— 用户切走后仍能看出
        // 哪个工作区有活在跑。运行按钮同步转圈：只认后端 stop_state 事件
        // （每条命令开始/结束都会推），不做乐观猜测，永远不会卡住。
        const ws = wsEventTarget(p.ws || "w1");
        if (!ws) break;
        if (ws.stopBtn) ws.stopBtn.disabled = !p.running;
        markBtnBusy(ws.runBtn, p.running);
        ws.busy = !!p.running;
        markWsBusy(ws);
        break;
      }
      case "rec_state":
        /* 后端权威录制态。不能只靠 screen_record_start 的返回值：启动要串
           「建 native 会话 → 拉起设备端 screenrecord → 等首帧 → 开 overlay/logcat」，
           真机 8~23s，慢盘 / 车机首帧 / 首次 MF 初始化更久，前端请求可能先超时，
           而设备端其实已经在录。事件一到就把界面拉回「录制中」，用户才不会在
           "界面说没录、后端在录" 的状态里反复点按钮（见 recBusRunning 说明）。 */
        recBusRunning = !!p.running;
        recBusStarted = p.started || null;
        setRecRunning(recBusRunning, recBusStarted || undefined);
        break;
      case "shot_state": setShotRunning(!!p.running); break;
      case "apk_state": setApkRunning(!!p.running); break;
      case "diag_state": setDiagRunning(!!p.running); break;
      case "monkey_state": onMonkeyState(p); break;
      case "update_state": setUpdateChecking(!!p.running); break;
      case "update": onUpdateResult(p); break;
      case "adb_info":
        // boot 阶段为省掉 `adb version` 子进程等待只做了文件级探测（adb_ok +
        // prefs 缓存版本）；真实版本由后台预热线程探测后推到这里 —— 刷新关于页，
        // 顺带纠正「文件找得到但跑不起来」的误判。
        if (p.version) els.aboutAdb.textContent = p.version;
        else if (p.ok === false) els.aboutAdb.textContent = "adb 未就绪（无法执行 adb version）";
        break;
      case "logcat": onLogcat(p); break;
      case "logcat_capture": onLogcatCapture(p); break;
      case "file": onFile(p); break;
      case "file_view": onFileView(p); break;
      case "file_upload": onFileUploadEvent(p); break;
      case "file_download": onFileDownloadEvent(p); break;
    }
  }

  /* ---------------- 启动 ---------------- */
  function hasApi() { return !!(window.pywebview && window.pywebview.api); }

  /* 取「此刻」的桥接对象，并同步刷新本地缓存。
     pywebview 在 NavigationCompleted 时才注入桥接：先执行 api.js 建出
     `window.pywebview.api = {}`，再由另一个线程执行 finish.js 把方法挂上去；
     慢机器 / 受控环境下这两步之间可能被再次注入打断——后一次注入会用**全新
     对象**替换 window.pywebview.api。前端若一直拿着第一次抓到的引用，就会对着
     一个永远不再被填充的空对象调用，表现为 `api.mirror_probe is not a function`
     `api.boot is not a function`，boot 一次都发不到后端，splash 转满 60 秒。
     因此每次取用都从全局重新读一次，绝不让引用过期。 */
  function liveApi() {
    const live = window.pywebview && window.pywebview.api;
    if (live) api = live;
    window.__adbdcApiRef = api;   // 供后端 boot.bridge_probe 判读引用是否被替换
    return api;
  }

  /* 启动分段计时（相对页面 navigation start）：所有阶段只写内存，失败静默。
     后端 boot.bridge_probe 与 frontend.report 会把它一并落盘。 */
  function bootNowMs() {
    try { return Math.round(performance.now()); } catch (_) { return null; }
  }
  function bootOriginMs() {
    try { return Math.round(performance.timeOrigin); } catch (_) { return null; }
  }
  function markBootTiming(stage) {
    try {
      window.__adbdcTiming = window.__adbdcTiming || {};
      window.__adbdcTiming[stage] = bootNowMs();
    } catch (_) { /* 计时失败不影响启动 */ }
  }

  /* 等待 pywebview 桥接就绪：pywebviewready 事件 + 50ms 轮询双保险，
     timeoutMs 内等不到即 resolve，由调用方决定下一步（不抛出、不卡死）。
     立即检查一次：桥接往往在 start() 执行前一瞬才注入，不必干等一个轮询周期。 */
  function waitForApi(timeoutMs) {
    return new Promise((resolve) => {
      let timer = null;
      const onReady = () => done();
      function done() {
        window.removeEventListener("pywebviewready", onReady);
        if (timer) { clearInterval(timer); timer = null; }
        resolve();
      }
      window.addEventListener("pywebviewready", onReady);
      const deadline = Date.now() + timeoutMs;
      const check = () => {
        if (hasApi() || Date.now() > deadline) done();
      };
      timer = setInterval(check, 50);
      check();
    });
  }

  /* 等待某个桥接方法真正可调用：window.pywebview.api 可能先出现、方法后注入，
     只看 api 对象在不在（hasApi）并不足以保证 api.boot 已是函数。
     立即检查一次，命中时不等首个 50ms 定时器（这是启动关键路径）。 */
  function waitForApiMethod(name, timeoutMs) {
    return new Promise((resolve) => {
      const deadline = Date.now() + timeoutMs;
      let timer = null;
      let settled = false;
      const finish = (ok) => {
        if (settled) return;
        settled = true;
        if (timer) clearInterval(timer);
        resolve(ok);
      };
      const check = () => {
        // 每轮都取全局最新对象：桥接可能已被重新注入替换（见 liveApi）。
        const cur = liveApi();
        if (cur && typeof cur[name] === "function") {
          finish(true);
          return true;
        }
        if (Date.now() > deadline) {
          finish(false);
          return true;
        }
        return false;
      };
      if (check()) return;
      timer = setInterval(() => {
        if (check()) clearInterval(timer);
      }, 50);
    });
  }

  async function start() {
    window.__adbdcBootStage = "start";
    markBootTiming("start");
    // 桥接一直不来时遮罩上的「重新加载界面」：只刷新页面，不依赖后端能力。
    const retry = document.getElementById("overlay-retry");
    if (retry && !retry.dataset.bound) {
      retry.dataset.bound = "1";
      retry.addEventListener("click", () => location.reload());
    }
    if (!hasApi()) await waitForApi(5000);
    if (!hasApi()) {
      /* 兜底自愈：桥接注入理论上随页面就绪到达，但可能被拖慢（典型场景：
         外链资源挂起 → 页面 load 不完成 → pywebview 在 NavigationCompleted
         才注入桥接 → pywebviewready 迟到）。此时先收起 splash 再出遮罩——
         splash 的 z-index 远高于遮罩，不收起来用户只能看到一直转圈，遮罩上
         的原因和按钮永远不可见。然后保持后台等待，桥接一旦到达自动继续。 */
      const sp = document.getElementById("boot-splash");
      if (sp) sp.setAttribute("data-faded", "1");
      els.overlay.classList.remove("hidden");
      await waitForApi(600000); // 继续等 10 分钟
      if (!hasApi()) return;    // 确实没有桥接（如直接用浏览器打开），留在遮罩页
      els.overlay.classList.add("hidden");
    }
    liveApi();
    window.__adbdcBootStage = "api";
    markBootTiming("api");
    // 启动阶段留痕：桥接就绪、boot 调用开始/结果，都进后端运行日志。
    // 这是「启动慢 / 卡在 splash」类问题在**桥接可用但很慢**时的关键证据。
    // ms = 相对页面 navigation start 的毫秒数（performance.now），与后端
    // boot.mark / boot.bridge_probe 的 perf 字段一一对得上。
    reportFrontend("info", "boot.bridge_ready", {
      hasApi: true, ms: bootNowMs(), origin: bootOriginMs(),
    });
    // 全局 JS 异常 / 未处理 Promise 拒绝：界面「点了没反应」时唯一的证据来源。
    // 只装一次，且只上报、不改变默认处理（浏览器控制台仍可看到）。
    window.addEventListener("error", (e) => {
      reportFrontend("error", e.message || "script error", {
        source: e.filename || "", line: e.lineno || 0, col: e.colno || 0,
      });
    });
    window.addEventListener("unhandledrejection", (e) => {
      const reason = e && e.reason;
      reportFrontend("error",
        reason && reason.message ? reason.message : String(reason),
        { kind: "unhandledrejection" });
    });
    bindUI();
    /* 事件轮询与「booted 5s 兜底」必须先于任何一次初始化调用就位：它们是整个
       界面唯一的两条自愈通道。放在初始化之后时，只要其中一步抛异常 / 不返回，
       轮询就没机会启动 —— 界面永久停在「连接中…」，没有任何提示、也不会自己
       恢复（用户实报的偶发症状）。 */
    startEventLoop();
    try {
      /* 慢机器 / 受控目录：WebView2 冷启动 + EDR 扫描会让「桥接对象出现」
         与「消息真正送达后端」之间隔上几十秒甚至几分钟。启动阶段不能只等
         8 秒、失败后只重试一次 —— 这里在 BOOT_BUDGET_MS（10 分钟）内持续：
           · 每轮都重新等 boot 方法（注入可能迟到 / 被替换，见 liveApi）；
           · 单次调用 20s 超时，超时只算「这轮没送到」，继续下一轮；
           · 每轮上报等待时长，用户能看到「在重试」而不是一直转圈。
         只有预算耗尽才判定失败并给出显式提示（遮罩 + 重新加载按钮）。 */
      window.__adbdcBootStage = "boot-call";
      markBootTiming("bootCall");
      reportFrontend("info", "boot.call.begin", { ms: bootNowMs() });
      // 保存目录默认值改为并发获取：它最多等 5s（桥接卡死时），旧流程把它
      // 串在 boot() 之前，会让首屏无谓多等一整次桥接往返。booted 载荷本身
      // 已带 save_dir_effective（见 onBooted），正常路径不依赖这次调用。
      void initSaveDirDefault();
      const t0 = Date.now();
      const deadline = t0 + BOOT_BUDGET_MS;
      let attempts = 0;
      let bootSent = false;   // 至少有一次 boot 响应成功（不等于 booted 事件已到）
      while (!bootConfirmed && Date.now() < deadline) {
        attempts += 1;
        // 桥接对象就绪 ≠ 方法可调用：方法还没注入时直接调用会抛 TypeError。
        // 第一轮等久一点（冷启动），之后每次 5s 切片，预算内继续等。
        const methodOk = await waitForApiMethod("boot", attempts === 1 ? 8000 : 5000);
        if (!methodOk) {
          reportFrontend("warn", "boot method not injected yet", {
            attempts, waited_s: Math.round((Date.now() - t0) / 1000),
          });
          continue;   // 预算内继续等，绝不对未定义方法发起调用
        }
        // 每轮都取最新对象：注入若被替换，旧引用上的方法会全部失效。
        markBootTiming("bootRequest");
        const res = await callApi(liveApi().boot(), BOOT_CALL_TIMEOUT_S);
        markBootTiming("bootResponse");
        if (res && res.ok === false && res.reason === "shutting_down") {
          return;
        }
        if (res) {
          bootSent = true;
          reportFrontend("info", "boot.call.result", {
            ok: true, replayed: !!res.replayed, attempts,
            waited_s: Math.round((Date.now() - t0) / 1000),
            ms: bootNowMs(),
          });
          break;
        }
        const waited = Math.round((Date.now() - t0) / 1000);
        if (attempts === 1) {
          pushStatus("warn", "启动请求未完成，正在自动重试（界面引擎可能较慢）…");
        } else if (attempts % 3 === 0) {
          pushStatus("warn", "启动仍在重试：已等待 " + waited + "s");
        }
        reportFrontend("warn", "boot call retry", { attempts, waited_s: waited });
        // 逐轮放缓但设上限：慢机能等到，又不至于把 IPC 打满。
        await new Promise((r) => setTimeout(r, Math.min(3000 * attempts, 15000)));
      }
      if (!bootSent && !bootConfirmed) {
        /* 10 分钟预算耗尽：收起 splash（否则它 z-index 最高，遮罩看不见），
           显示「界面引擎连接超时」遮罩与「重新加载界面」，并留下最终证据。 */
        const sp = document.getElementById("boot-splash");
        if (sp) sp.setAttribute("data-faded", "1");
        if (els.overlay) els.overlay.classList.remove("hidden");
        pushStatus("err", "界面引擎 10 分钟仍未建立连接：可点遮罩上的「重新加载界面」，"
                        + "或按弹出提示排查安全软件 / WebView2。");
        reportFrontend("error", "boot deadline exceeded", {
          attempts, waited_s: Math.round((Date.now() - t0) / 1000),
        });
      }
    } catch (e) {
      // 兜底：宁可给出「启动失败 + 真实原因」，也不能安静地停在「连接中…」
      const msg = e && e.message ? e.message : String(e);
      pushStatus("err", "启动初始化失败：" + msg);
      reportFrontend("error", "boot failed", { error: msg });
    }
  }

  /* 事件轮询 + 启动兜底。抽出来是为了让它在任何初始化动作**之前**就跑起来：
     轮询链一旦断了，界面就没有任何自愈路径。 */
  function startEventLoop() {
    // 事件轮询：空闲时退避到 500ms（降低无事件时的 IPC 频率，省 CPU/电池），
    // 一旦收到事件立即回到 400ms（日志/控制台/状态流动时保持跟手）。用递归
    // setTimeout 而非 setInterval，便于动态调整间隔。
    // 退避档只到 500ms 而不是更久：截图/录屏/logcat 抓取完成是用户可感的
    // 强反馈，轮询间隔直接决定 toast 的出现延迟，1s 档下「点完截图干等一秒
    // 才见提示」的体感明显。
    // 大批量（logcat 洪流，单次即取满行预算）时不等待间隔、立即续取：
    // 总线积压越快排空，前端渲染追上新数据的延迟越低。
    let pollMs = 400;
    // try/finally 是这里的硬约束：无论 take_events 失败、还是某条事件处理抛错，
    // 续约都必须发生。否则轮询链一断，界面就永久冻在那一刻（没有任何自愈路径，
    // 因为下一次续约正是被跳过的那个 setTimeout）。
    const pollOnce = async () => {
      let flooded = false;
      try {
        // 每次轮询都重新取桥接对象：桥接被重新注入后，旧引用上的方法会全部失效。
        const cur = liveApi();
        const events = await callApi(cur.take_events(), 0);   // 不超时：take_events 只是从 deque 取事件
        flooded = !!(events && events.length >= 200);
        if (events && events.length) {
          if (pollMs !== 400) pollMs = 400;
          events.forEach(safeHandleEvent);
        } else if (pollMs !== 500) {
          pollMs = 500;
        }
      } catch (e) {
        /* callApi 已兜住桥接异常；能走到这里说明是事件分发之外的意外
           （例如 events 不是数组）。保持沉默但绝不中断轮询。 */
      } finally {
        setTimeout(pollOnce, flooded ? 0 : pollMs);
      }
    };
    setTimeout(pollOnce, pollMs);
    // 启动后 5s 内没收到 booted 事件的兜底：强制启用设备按钮，
    // 防止「boot 成功了但 booted 事件丢失/延迟」导致按钮永远 disabled。
    setTimeout(() => {
      if (!booted) {
        // 只抑制本兜底重复触发：真正的 booted 事件仍照常交给 onBooted 处理
        // （重复重放由 bootSnapshotApplied 去重，见 onBooted）。
        booted = true;
        pushStatus("warn", "⚠ 启动初始化稍有延迟，已自动启用设备刷新按钮");
        if (els.btnRefresh) els.btnRefresh.disabled = false;
        if (els.btnAll) els.btnAll.disabled = false;
      }
    }, 5000);
  }

  /* 保存目录默认值：来自后端 WebApi.default_save_dir（= 后端 _default_save_dir），
     与截图/录屏/下载实际写入的位置严格同源。失败时静默留空，不打扰用户。
     必须带超时：这是启动阶段第一个桥接调用，若桥接尚未真正接通，它的 Promise
     可能永不 resolve —— 无超时会把 start() 永久挡在这里（界面停在「连接中…」）。 */
  async function initSaveDirDefault() {
    if (els.toolDir.value) return;
    let dir = "";
    try {
      if (api && typeof api.default_save_dir === "function") {
        const r = await callApi(api.default_save_dir(), 5);
        if (r && r.dir) dir = String(r.dir);
      }
    } catch (e) { dir = ""; }
    if (dir) setSaveDirInputs(dir);
  }

  function onBooted(p) {
    markBootTiming("booted");
    reportFrontend("info", "boot.booted", {
      ms: bootNowMs(), applied: !bootSnapshotApplied,
    });
    if (bootSnapshotApplied) {
      // 后端重放的 booted（boot() 超时重试）：启动状态再确认一次，但绝不再套用
      // 快照 —— 工作区恢复不幂等，重复执行会多开工作区 / 拽回旧 tab。
      booted = true;
      bootConfirmed = true;
      liveApi();
      window.__adbdcBootStage = "booted";
      return;
    }
    booted = true;
    bootConfirmed = true;   // 后端确认启动完成（区别于 5s 兜底的 booted）
    // 桥接若在启动过程中被重新注入，这里把本地引用换成最新对象，后续调用不再失效。
    liveApi();
    window.__adbdcBootStage = "booted";
    // 启动 splash 淡出：boot 成功即可收尾，transition 350ms 后自动隐藏。
    // 幂等——onBooted 在 boot() 重发路径也会走到（前端重载 / 超时重试），
    // data-faded 一旦置位后面的 setAttribute 等于空操作。
    const sp = document.getElementById("boot-splash");
    if (sp) sp.setAttribute("data-faded", "1");
    (p.warnings || []).forEach((w) => pushStatus("warn", "⚠ " + w));
    els.btnRefresh.disabled = false;
    els.btnAll.disabled = false;
    // 后端单一数据源下发：设备状态标签 / logcat 缓冲区选项 / 用户偏好
    if (p.state_labels) stateLabels = p.state_labels;
    if (p.lc_buffers) buildLcBufferOptions(p.lc_buffers);
    if (p.settings) applyBootSettings(p.settings);
    // 后端已算出本机实际生效的保存目录（含配置路径失效后的默认回退）：
    // 首次启动不必等 default_save_dir 的桥接往返就能回填；路径失效的回退值
    // 也以它为准（settings.save_dir 保留源机器原值，见 save_dir_note 提示）。
    if (p.save_dir_effective) setSaveDirInputs(p.save_dir_effective);
    // 留一份配置给「分步加载」用：切到 Logcat 页时要把 lc_presets 恢复进
    // 预设下拉，那时 booted 载荷的 p 已经不在作用域里了。
    bootSettings = p.settings || null;
    // settings.json 里被防错机制纠正过的配置（手写错类型 / 非法级别）：
    // 逐条提示，让用户知道「这项没按你写的生效，已恢复默认」，
    // 而不是哪天莫名发现开关复位、却不知道去哪查。
    (p.settings_warnings || []).forEach((w) => pushStatus("warn", "⚠ 配置已纠正：" + w));
    // 关于页展示配置文件位置：用户拷走这一个文件即可在别的电脑同步设置
    if (els.aboutConfigPath && p.config_path) {
      els.aboutConfigPath.textContent = p.config_path;
      els.aboutConfigPath.title = p.config_path;
    }
    // 运行日志位置只查一次：onAbout 会被设备变化事件反复调用，那里查会
    // 把 take_events 通道塞满无谓的 API 往返。
    loadRuntimeLogInfo();
    // 保存目录失效回退：配置里的绝对路径在本机不存在 → 已改用默认目录。
    // 配置文件里的原值保持不动（那是源机器上的正确路径）。
    if (p.save_dir_note) pushStatus("warn", "⚠ " + p.save_dir_note);
    if (p.adb_ok === false) {
      els.aboutAdbDir.classList.add("err");
      pushStatus("warn", "⚠ 未检测到 adb：可在「设置 → 关于」页添加 adb 目录并在下拉中选中，即自动切换生效。");
    }
    renderCommands(p.commands || []);
    onAbout(p);
    // 首屏回填默认工作区的当前路径（事件未到时也能看见，不再停在占位符）
    refreshPromptCwd(wsOf("w1") || curWs());
    // 指令台历史（跨工作区共享、持久化）：从 config.json 恢复。
    _loadCmdHistory(p.settings && p.settings.cmd_history);
    // 文件区常用路径（同 cmd_history 约定）：从 config.json 恢复，恢复不了落默认 /sdcard。
    _loadFileFavPaths(p.settings && p.settings.file_fav_paths);
    // 主 tab 回到上次停留项：必须排在 renderCommands 之后 —— 切到「性能监控」
    // 要按已勾选的设备渲染目标设备条，切到「设备指令」要求指令卡已经画好。
    // 设备勾选态若还没下发，devices 事件到达时 renderPerfDev 会再补一次。
    restoreMainTab(p.settings && p.settings.main_active_tab);
    // 上面若恢复的就是默认页（或 key 失效），restoreMainTab 会提前返回、不经过
    // switchMainTab，指示器还没定位。这里兜底瞬时归位一次，确保首屏就有滑动层。
    moveTabSlider(false);
    // 投屏能力探测：bindUI 那次可能发生在桥接方法挂上之前（见 liveApi），
    // boot 完成后补一次，状态行才不会一直停在「未就绪」。
    probeMirror();
    probeScrcpy();
    // ---- 以下两件改由「切到对应 tab 时才做」（见 prepareTab / TAB_PREPARE）----
    //
    // ① 按包过滤的下拉要打设备（pm list packages -3），1~3 秒。此前它在 boot
    //    里无条件执行：用户压根没开 Logcat，也得先等设备回话。
    //    现在只有真的切到 Logcat 页才拉。
    // ② 版本更新状态（update_info）同理：关于页没打开就不必回填。
    //
    // 但注意 restoreMainTab 内部也会 prepare 当前页 —— 若上次停留的正是
    // Logcat / 关于，上述两件事会在那一刻立刻发生（用户点开就看到内容，
    // 与之前无异）；停在别的页时则完全省掉。切到这两页时由 switchMainTab
    // 里的 prepareTab 接手。
    bootSnapshotApplied = true;
  }

  // 后端下发的缓冲区选项（label -> 实际缓冲区名列表）重建下拉；
  // 保留用户上次选择，匹配不到则落回第一项。
  function buildLcBufferOptions(map) {
    if (!els.lcBuf || typeof map !== "object") return;
    const cur = els.lcBuf.value;
    els.lcBuf.innerHTML = "";
    Object.keys(map).forEach((label) => {
      const opt = document.createElement("option");
      opt.value = label;
      opt.textContent = label;
      opt.dataset.values = JSON.stringify(map[label] || [label]);
      els.lcBuf.appendChild(opt);
    });
    const exists = Array.from(els.lcBuf.options).some((o) => o.value === cur);
    if (exists) els.lcBuf.value = cur;
  }

  // booted.settings 回填偏好控件（adb 目录输入框等）；输入框红框状态
  // 由 onBooted 依据顶层 adb_ok 统一设置
  function applyBootSettings(s) {
    if (!s || typeof s !== "object") return;
    // 设备栏收起状态（布局偏好，跨会话记忆）：缺省 / 非布尔 → 展开态不动
    if (typeof s.sidebar_collapsed === "boolean") {
      applySidebarCollapsed(s.sidebar_collapsed, false);
    }
    // 指令台左栏收起状态（跨会话记忆）：老 config.json 缺此键 → 保持展开。
    // 多工作区共用这一个偏好，已注册的逐个套用；之后新建 / 恢复出来的工作区
    // 由 bindWorkspace 末尾按 cmdPanelCollapsed 自动继承。
    if (typeof s.cmd_panel_collapsed === "boolean") {
      cmdPanelCollapsed = s.cmd_panel_collapsed;
      wsMap.forEach((ws) => applyCmdCollapsed(ws, cmdPanelCollapsed, false));
    }
    if (typeof s.save_dir === "string" && s.save_dir) setSaveDirInputs(s.save_dir);
    // 自动打开文件夹两级开关：缺省不写保持 HTML 默认（全不勾选）；显式设过以设置为准。
    [["autoOpenDir", "auto_open_dir"], ["autoOpenShot", "auto_open_shot"],
     ["autoOpenRec", "auto_open_rec"], ["autoOpenDownload", "auto_open_download"],
     ["autoOpenCapture", "auto_open_capture"], ["autoOpenDiag", "auto_open_diag"]]
      .forEach(([el, key]) => {
        if (els[el] && typeof s[key] === "boolean") els[el].checked = s[key];
      });
    // adb 候选路径：boot 载荷里带 adb_dir（当前生效）+ adb_dirs（JSON 数组字符串）。
    // 先用它们同步把下拉渲染出来（不等 adb_path_list 的桥接往返），页面 reload
    // 后列表/选中项也能立即看到；切到关于 tab 时还会用 adb_path_list 拉一次权威数据。
    renderAdbPathSelect(
      parseAdbDirsPref(s.adb_dirs, typeof s.adb_dir === "string" ? s.adb_dir : ""),
      typeof s.adb_dir === "string" ? s.adb_dir : ""
    );
    // 命令超时保护：整数秒（0 = 不限制）。老 config.json 缺此键时 UI 留空，
    // 后端默认 0（不限制）；用户手动填值后下次启动 applyBootSettings 回填。
    if (els.aboutCmdTimeout && typeof s.cmd_timeout === "number"
        && Number.isFinite(s.cmd_timeout)) {
      els.aboutCmdTimeout.value = String(Math.round(s.cmd_timeout));
    }
    // 缺省不写就保持 HTML 的默认勾选（默认开启）；用户显式设过值则以设置为准
    if (els.shotClipboard && typeof s.shot_to_clipboard === "boolean") {
      els.shotClipboard.checked = s.shot_to_clipboard;
    }
    // 「自动保存文件」：缺省不写就保持 HTML 默认勾选（默认开启）；用户显式
    // 设过值则以设置为准。关闭后截图不往保存目录落盘（只进预览/剪贴板）。
    if (els.shotSaveFile && typeof s.shot_save_file === "boolean") {
      els.shotSaveFile.checked = s.shot_save_file;
    }
    if (typeof s.keep_input === "boolean") {
      // 「保留输入内容」是全局设置：所有工作区一起回填
      wsMap.forEach((ws) => { if (ws.keepEl) ws.keepEl.checked = s.keep_input; });
    }
    // 指令台工作区布局（上次开了几个 tab、各叫什么、停在哪个）：必须在
    // renderCommands 之前恢复，否则首屏只渲染默认工作区，切到新开的 tab 会是空的。
    if (typeof s.cmd_workspaces === "string" || typeof s.cmd_active_ws === "string") {
      restoreWorkspaces(s.cmd_workspaces, s.cmd_active_ws);
    }
    // 指令台搜索关键字：恢复后立即重跑一次过滤，界面与实际过滤结果一致
    const ws1 = wsOf("w1");
    if (ws1 && ws1.filterEl && typeof s.cmd_filter === "string" && s.cmd_filter) {
      ws1.filterEl.value = s.cmd_filter;
      applyCmdFilter(ws1);
    }
    // 指令卡手动排序（拖动后落盘）：必须在 renderCommands 之前读进来，
    // 否则首屏按点击频次排完、再被重排一次，用户会看到卡片跳一下。
    if (typeof s.cmd_order === "string") loadCmdOrder(s.cmd_order);
    // 内置命令的设备类型筛选（通用 / 车机 / 手机）：同样要先于首屏渲染恢复，
    // 否则用户上次选的是「车机」，启动后却先看到全部、再被筛一次。
    // 非法值（手改 config.json）直接忽略，保持「全部」。
    if (typeof s.builtin_scope === "string"
        && BUILTIN_SCOPES.indexOf(s.builtin_scope) >= 0) {
      builtinScope = s.builtin_scope;
    }
    // ---- Logcat 实时监控 ----
    if (els.lcFilter && typeof s.lc_keyword === "string") els.lcFilter.value = s.lc_keyword;
    syncLcFilterClear();
    if (els.lcOnlyExc && typeof s.lc_only_exc === "boolean") els.lcOnlyExc.checked = s.lc_only_exc;
    if (els.lcAuto && typeof s.lc_autoscroll === "boolean") els.lcAuto.checked = s.lc_autoscroll;
    if (els.lcBuf && typeof s.lc_buffer === "string" && s.lc_buffer) {
      // 选项由后端 lc_buffers 重建；存的值匹配不到时保持 buildLcBufferOptions
      // 的回落（当前/第一项），不强行写入一个不存在的 option
      const exists = Array.from(els.lcBuf.options).some((o) => o.value === s.lc_buffer);
      if (exists) els.lcBuf.value = s.lc_buffer;
    }
    if (els.lcLevels && Array.isArray(s.lc_levels)) setLevelChecks(els.lcLevels, s.lc_levels);
    // ---- Logcat 落盘抓取 ----
    if (els.lcCapZipstop && typeof s.lc_cap_zipstop === "boolean") {
      els.lcCapZipstop.checked = s.lc_cap_zipstop;
    }
    if (els.lcCapLevels && Array.isArray(s.lc_cap_levels)) {
      setLevelChecks(els.lcCapLevels, s.lc_cap_levels);
    }
    // ---- 录屏（指针位置 / 触摸圆点默认开启，缺省时保持 HTML 勾选）----
    if (els.recLogcat && typeof s.rec_logcat === "boolean") els.recLogcat.checked = s.rec_logcat;
    // 录制期间收窄 logcat：默认关闭（缺省时保持 HTML 未勾选，保证配套日志完整）
    if (els.recLogcatNarrow && typeof s.rec_logcat_narrow === "boolean") {
      els.recLogcatNarrow.checked = s.rec_logcat_narrow;
    }
    // 电脑麦克风默认关闭：只有配置里显式写 true 才勾上（录的是本机麦克风说话声）
    if (els.recMic && typeof s.rec_mic === "boolean") els.recMic.checked = s.rec_mic;
    if (els.recZip && typeof s.rec_zip === "boolean") els.recZip.checked = s.rec_zip;
    if (els.recPointerLocation && typeof s.rec_pointer_location === "boolean") {
      els.recPointerLocation.checked = s.rec_pointer_location;
    }
    if (els.recShowTouches && typeof s.rec_show_touches === "boolean") {
      els.recShowTouches.checked = s.rec_show_touches;
    }
    // 顶部主 tab 顺序（长按拖动后落盘 main_tab_order）：必须在 restoreMainTab
    // 之前按保存序重排按钮与面板，否则用户看到的是默认序、停留页却按旧位置高亮。
    if (typeof s.main_tab_order === "string") loadMainTabOrder(s.main_tab_order);
    applyMainTabOrder();
    // 工具子 tab 顺序（长按拖动后落盘 tool_tab_order）：必须在重建之后读进来，
    // 否则首屏按 HTML 默认序排好、再被重排一次，用户会看到顺序跳一下。
    if (typeof s.tool_tab_order === "string") loadToolTabOrder(s.tool_tab_order);
    applyToolTabOrder();
    // ---- Monkey 压力测试设置（JSON 对象字符串）----
    // 必须在 switchToolTab 之前恢复：若上次就停在 Monkey 页且保存的是「全系统」，
    // 提前回填模式可避免切页时按默认「指定应用」误触发一次应用列表自动读取。
    restoreMonkeySettings(s.monkey_settings);
    // 恢复到上次停留的子 tab（tool_active_tab）；没记过 / key 已失效则回退截图。
    // persist:false —— 启动回填不该再写一次盘。
    switchToolTab(typeof s.tool_active_tab === "string" && s.tool_active_tab
      ? s.tool_active_tab : "shot", { persist: false });
    // Logcat 子 tab（落盘抓取 / 实时监控）：恢复到上次停留项；没记过 / key 已失效
    // 则回退落盘抓取。persist:false —— 启动回填不写盘。
    switchLcTab(typeof s.lc_active_tab === "string" && s.lc_active_tab
      ? s.lc_active_tab : "capture", { persist: false });
    // ---- APK 安装选项（默认值只写在 core/prefs.py 一处，此处仅回填）----
    if (els.apkReplace && typeof s.apk_replace === "boolean") {
      els.apkReplace.checked = s.apk_replace;
    }
    if (els.apkDowngrade && typeof s.apk_downgrade === "boolean") {
      els.apkDowngrade.checked = s.apk_downgrade;
    }
    if (els.apkGrant && typeof s.apk_grant === "boolean") {
      els.apkGrant.checked = s.apk_grant;
    }
    // ---- 诊断包选项（默认值同样只写在 core/prefs.py 一处）----
    if (els.diagLogcat && typeof s.diag_with_logcat === "boolean") {
      els.diagLogcat.checked = s.diag_with_logcat;
      if (els.diagLines) els.diagLines.disabled = !s.diag_with_logcat;
    }
    if (els.diagLines && s.diag_logcat_lines != null) {
      const want = String(s.diag_logcat_lines);
      // 只回填下拉里存在的档位：用户把手改的 777 读进来时，select.value 赋一个
      // 不存在的值会变成空字符串，界面上就是「行数」那格莫名其妙空白。
      const hit = Array.prototype.some.call(
        els.diagLines.options, (o) => o.value === want);
      if (hit) els.diagLines.value = want;
    }
    if (els.scrcpyPath && typeof s.scrcpy_path === "string") {
      els.scrcpyPath.value = s.scrcpy_path;
    }
    // 备用投屏参数（播放器路径 / 分辨率 / 码率 / 预览帧率）
    if (els.mirrorPlayerPath && typeof s.mirror_player_path === "string") {
      els.mirrorPlayerPath.value = s.mirror_player_path;
    }
    if (els.mirrorSize && typeof s.mirror_size === "string") {
      els.mirrorSize.value = s.mirror_size;
    }
    if (els.mirrorBitrate && s.mirror_bitrate != null) {
      els.mirrorBitrate.value = String(s.mirror_bitrate);
    }
    if (els.mirrorFps && s.mirror_fps != null) {
      els.mirrorFps.value = String(s.mirror_fps);
    }
    // 预览区大小（0 = 自适应）：上次拖到多大，这次投屏还原成多大
    if (typeof s.mirror_view_w === "number" || typeof s.mirror_view_h === "number") {
      applyMirrorViewSize(s.mirror_view_w, s.mirror_view_h);
    }
    // 截图预览区大小（0 = 自适应）：上次拖到多大，这次截屏还原成多大
    if (typeof s.shot_preview_w === "number" || typeof s.shot_preview_h === "number") {
      applyShotPreviewSize(s.shot_preview_w, s.shot_preview_h);
    }
    // 性能监控：监测项 / 目标包名 / 采样间隔 / 图表指标
    // 监测项必须先恢复——下面的 setPerfMetric 要按它校验收藏的指标是否仍可选。
    loadPerfMetrics(s.perf_metrics);
    if (typeof s.perf_pkg === "string") setPerfPkg(s.perf_pkg, true);
    if (els.perfPkgAll && typeof s.perf_pkg_all === "boolean") {
      els.perfPkgAll.checked = s.perf_pkg_all;
    }
    if (els.perfInterval && typeof s.perf_interval_ms === "number") {
      els.perfInterval.value = String(s.perf_interval_ms);
    }
    if (typeof s.perf_metric === "string" && PERF_METRICS[s.perf_metric]) {
      setPerfMetric(s.perf_metric, false);
    }
    // ---- 主题（深 / 浅 / 随系统）----
    // 还原上次选择的模式：HTML 默认深色（与 :root 默认一致，无闪白），浅色 /
    // system 在这里才真正套上。persist:false —— 启动回填不该再写一次盘；
    // 原生标题栏已由 main.py 的 _theme_window 在窗口就绪时按 config.theme 套好。
    setTheme(THEME_MODES.includes(s.theme) ? s.theme : "dark", { persist: false });
  }

  // 级别复选框组同步：只勾 levels 里的（空数组 = 全不勾，合法语义）。
  // 容器里没有的级别忽略——实时监控与落盘抓取两处容器结构相同，共用本助手。
  function setLevelChecks(container, levels) {
    if (!container || !Array.isArray(levels)) return;
    const set = new Set(levels.map(String));
    Array.from(container.querySelectorAll("input")).forEach((c) => {
      c.checked = set.has(c.value);
    });
  }

  // 单个偏好项即时持久化（settings.json，跨会话记忆）。
  // 保存失败不打扰用户（后端已尽力而为：磁盘满 / 只读时静默保持现状），
  // 但也不抛异常打断当前操作。
  function persistPref(key, value) {
    if (!key) return;
    const patch = {};
    patch[key] = value;
    callApi(api.save_settings(patch));
  }

  // 一次落多个键：拖拽改大小这种「成对」的参数（宽 + 高）分两次写会各触发一次
  // 读-合并-写，第二次读到的是第一次落盘后的文件，但界面里若同时有别的改动，
  // 中间的半截状态也可能被写出去。合成一次更稳。
  function persistPrefs(patch) {
    if (!patch || !Object.keys(patch).length) return;
    callApi(api.save_settings(patch));
  }

  // 级别复选框组当前勾选的值数组（顺序固定 V/D/I/W/E/F，与后端 VALID_LEVELS 对齐）
  // ------------------------------------------------------------------ //
  // 主题（dark / light / system）：落盘的是「模式」而非「解析后的颜色」——
  // system 模式要跟随系统 prefers-color-scheme，所以这里只存模式，真正写到
  // <html data-theme> 的颜色由 resolveThemeAttr 在每次切换 / 系统变化时解析。
  // 原生标题栏联动交后端 set_theme（仅 Windows 生效，其它平台静默返回）。
  // ------------------------------------------------------------------ //
  const THEME_MODES = ["dark", "light", "system"];
  let _themeMql = null;          // 系统主题 MediaQuery，只挂一次监听
  let _themeMode = "dark";       // 当前模式（深 / 浅 / 随系统）

  function resolveThemeAttr(mode) {
    // 把模式解析成真正写到 <html data-theme> 的值（dark / light）
    if (mode === "system") {
      const mql = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)");
      return mql && mql.matches ? "dark" : "light";
    }
    return mode === "light" ? "light" : "dark";
  }

  function applyThemeAttr() {
    const attr = resolveThemeAttr(_themeMode);
    if (attr === "light") document.documentElement.dataset.theme = "light";
    else if (document.documentElement.dataset.theme) delete document.documentElement.dataset.theme;
  }

  function syncThemeSwitch() {
    if (!els.themeSwitch) return;
    els.themeSwitch.querySelectorAll(".theme-opt").forEach((b) => {
      const active = b.dataset.themeMode === _themeMode;
      b.classList.toggle("active", active);
      b.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function bindSystemThemeListener() {
    // 只挂一次：系统主题变化时，仅当当前模式为 system 才重新解析应用。
    if (!window.matchMedia || _themeMql) return;
    _themeMql = window.matchMedia("(prefers-color-scheme: dark)");
    const handler = () => {
      if (_themeMode !== "system") return;
      applyThemeAttr();
      // 原生标题栏也要跟着换：它的深浅是后端读注册表（AppsUseLightTheme）
      // 解析出来的，不通知后端的话，用户在系统里切换浅/深色后**界面变了、
      // 标题栏还留在旧颜色** —— 两块拼在一起，割裂得很明显。
      if (api && api.set_theme) {
        try { api.set_theme("system"); } catch (e) {}
      }
    };
    if (_themeMql.addEventListener) _themeMql.addEventListener("change", handler);
    else if (_themeMql.addListener) _themeMql.addListener(handler); // 旧版 Safari
  }

  function setTheme(mode, opts) {
    if (!THEME_MODES.includes(mode)) mode = "dark";
    _themeMode = mode;
    applyThemeAttr();
    syncThemeSwitch();
    bindSystemThemeListener();
    opts = opts || {};
    // 落盘模式（不是解析值），下次启动 applyBootSettings 还原同一模式
    if (opts.persist !== false) {
      try { persistPref("theme", mode); } catch (e) {}
    }
    // 联动原生标题栏（仅 Windows 生效，其它平台后端静默返回，不影响切换）
    if (opts.syncNative !== false && api && api.set_theme) {
      try { api.set_theme(mode); } catch (e) {}
    }
  }

  function levelsOf(container) {
    if (!container) return null;
    return Array.from(container.querySelectorAll("input:checked")).map((c) => c.value);
  }

  /* ---------------- 设备区（共享 sidebar 渲染） ----------------
     增量渲染：按 serial 缓存卡片 DOM 节点，每次 devices 事件只更新有变化的
     属性（勾选态 / 在线态 / 型号 / 状态文案），新增的建卡、消失的移除。
     自动轮询每 5s 一次，旧实现整表 clearOut + 逐个 createElement + 逐个绑
     事件，既无谓打断 hover / 焦点，也让整片节点重排重绘——设备多时、状态
     抖动（offline↔device 漂移）时尤其明显。 */
  const devCards = new Map();    // serial -> {root, cb, dot, serialEl, metaEl, stateEl, mCpu, mMem, mTemp}
  let devEmptyNode = null;       // 「（无已连接设备）」提示行（复用同一节点）

  function buildDeviceCard(d) {
    const card = document.createElement("div");
    const cb = document.createElement("input");
    cb.type = "checkbox"; cb.checked = !!d.checked; cb.disabled = !d.ok;
    const dot = document.createElement("span");
    const info = document.createElement("div");
    info.className = "info";
    const serial = document.createElement("div");
    serial.className = "serial";
    const meta = document.createElement("div");
    meta.className = "meta";
    info.appendChild(serial); info.appendChild(meta);
    // 轻量指标行：CPU / 内存 / 温度三个小格。后端按 10s 周期推 device_metrics，
    // 只更新这三个 span 的文本，不重建卡片（不打断 hover / 焦点）。
    const metrics = document.createElement("div");
    metrics.className = "dev-metrics";
    const mCpu = document.createElement("span");
    mCpu.className = "m-cpu"; mCpu.textContent = "CPU --";
    const mMem = document.createElement("span");
    mMem.className = "m-mem"; mMem.textContent = "内存 --";
    const mTemp = document.createElement("span");
    mTemp.className = "m-temp"; mTemp.textContent = "--℃";
    metrics.appendChild(mCpu); metrics.appendChild(mMem); metrics.appendChild(mTemp);
    const st = document.createElement("span");
    st.className = "state";
    // ⓘ 设备信息：卡片其余区域是「勾选 / 取消」，这个按钮必须 stopPropagation，
    // 否则点一下信息就把设备取消勾选了（最典型的误操作）。
    const infoBtn = document.createElement("button");
    infoBtn.type = "button";
    infoBtn.className = "dev-info";
    infoBtn.title = "查看设备信息（型号 / 系统版本 / 分辨率 / 电量 / 存储）";
    infoBtn.setAttribute("aria-label", "查看设备信息");
    infoBtn.textContent = "i";
    infoBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      openDeviceInfo(d.serial);
    });
    card.appendChild(cb); card.appendChild(dot); card.appendChild(info);
    card.appendChild(infoBtn); card.appendChild(st); card.appendChild(metrics);
    card.addEventListener("click", (e) => {
      // 点在复选框上时，浏览器/ jsdom 会翻转 checked 并触发 change（change
      // 监听已经下发过一次）；click 再冒泡到卡片，若这里不 return 就会
      // 重复下发第二次 toggle_device（后端重复广播设备列表）。
      if (e.target === cb) return;
      if (cb.disabled) return;
      cb.checked = !cb.checked;
      toggleDevice(d.serial, cb.checked);
    });
    cb.addEventListener("change", () => toggleDevice(d.serial, cb.checked));
    const node = { root: card, cb, dot, serialEl: serial, metaEl: meta, stateEl: st,
                   mCpu, mMem, mTemp };
    node.root._devSerial = d.serial;
    updateDeviceCard(node, d);
    updateDeviceMetrics(node);
    return node;
  }

  function updateDeviceCard(n, d) {
    const root = n.root;
    n._online = !!d.ok;
    const cls = "device-card"
      + (d.ok ? "" : " off")
      + (d.checked ? " selected" : "");
    if (root.className !== cls) root.className = cls;
    if (n.cb.checked !== !!d.checked) n.cb.checked = !!d.checked;
    if (n.cb.disabled === d.ok) n.cb.disabled = !d.ok;
    const dotCls = "dot " + (d.ok ? "ok" : d.state === "reconnecting" ? "wait" : "bad");
    if (n.dot.className !== dotCls) n.dot.className = dotCls;
    const serial = d.serial || "";
    if (n.serialEl.textContent !== serial) n.serialEl.textContent = serial;
    const model = d.model || "unknown model";
    if (n.metaEl.textContent !== model) n.metaEl.textContent = model;
    const stateText = d.ok ? "在线"
      : (stateLabels[d.state] || d.state || "不可用") + " · 已禁用";
    if (n.stateEl.textContent !== stateText) n.stateEl.textContent = stateText;
    // 序列号在窄栏里会被省略号截断（无线设备是 ip:port，尾巴才是端口），
    // title 带上完整序列号，悬停即可确认是哪台。
    const title = (d.ok ? "点击切换勾选" : "该设备当前不可下发命令")
      + " · " + serial;
    if (root.title !== title) root.title = title;
  }

  // 用 devMetrics[serial] 增量刷新一张卡片的指标行。离线 / 无数据显示占位符，
  // 不抛异常；只在文本变化时写 DOM，避免 5s 一轮的无谓重排。
  function fmtPct(v) { return (v === null || v === undefined || !isFinite(v)) ? "--" : Math.round(v) + "%"; }
  function fmtTemp(v) { return (v === null || v === undefined || !isFinite(v)) ? "--℃" : Math.round(v) + "℃"; }
  function fmtMem(m) {
    if (!m || m.mem_used === null || m.mem_used === undefined || !isFinite(m.mem_used)) return "--";
    // 已用 / 总量（GB，保留 1 位）；总量缺失时只显示已用
    if (m.mem_total && isFinite(m.mem_total)) {
      return (m.mem_used / 1024).toFixed(1) + "/" + (m.mem_total / 1024).toFixed(1) + "G";
    }
    return Math.round(m.mem_used) + "M";
  }
  function updateDeviceMetrics(n) {
    if (!n || !n.mCpu) return;
    const serial = n.root && n.root._devSerial;
    // 离线 / 重连中的卡片不展示旧指标（读到的数字已不代表当前状态），统一占位
    const m = n._online === false ? null : devMetrics[serial];
    const cpuText = "CPU " + fmtPct(m && m.cpu);
    const memText = "内存 " + fmtMem(m);
    const tempText = fmtTemp(m && m.temp);
    if (n.mCpu.textContent !== cpuText) n.mCpu.textContent = cpuText;
    if (n.mMem.textContent !== memText) n.mMem.textContent = memText;
    if (n.mTemp.textContent !== tempText) n.mTemp.textContent = tempText;
    const off = !(m && (m.cpu !== null || m.temp !== null || m.mem_used !== null));
    n.root.classList.toggle("no-metrics", off);
  }

  function renderDevices() {
    // 铭牌（徽章 + 标题文字）统一走 refreshSidebarNameplate：展开态恒显
    // 「N 台 + 已连接设备」；折叠态若勾选了设备则改显「N + 已选中设备」
    // （见 sidebar 区的同名函数）。0 台时单位一并隐藏，避免徽章空了还挂
    // 个「台」字。
    refreshSidebarNameplate();
    const usable = devices.filter((d) => d.ok);
    const allChecked = usable.length > 0 && usable.every((d) => d.checked);
    els.btnAll.textContent = allChecked ? "取消选择" : "全选";
    // 空列表提示行：无设备时确保存在（复用同一节点），有设备时移除
    if (!devices.length) {
      if (!devEmptyNode || !devEmptyNode.isConnected) {
        devEmptyNode = document.createElement("div");
        devEmptyNode.className = "line dim";
        devEmptyNode.textContent = "（无已连接设备）";
      }
      els.devList.appendChild(devEmptyNode);
    } else if (devEmptyNode && devEmptyNode.isConnected) {
      devEmptyNode.remove();
    }
    // 顺序对齐：仅当现有 DOM 顺序与期望顺序不一致时才逐条 append（append 已
    // 存在的节点会移动它；顺序一致时逐条 append 是无谓开销，先比较可全省）。
    const want = devices.map((d) => d.serial);
    const cur = Array.prototype.map.call(
      els.devList.querySelectorAll(".device-card"),
      (el) => el._devSerial);
    const sameOrder = want.length === cur.length
      && want.every((s, i) => s === cur[i]);
    devices.forEach((d) => {
      let n = devCards.get(d.serial);
      if (!n) {
        n = buildDeviceCard(d);
        devCards.set(d.serial, n);
      } else {
        updateDeviceCard(n, d);
        updateDeviceMetrics(n);
      }
      if (!sameOrder) els.devList.appendChild(n.root);
    });
    // 移除已消失（真正 gone / 超宽限）设备的卡片节点
    const seen = new Set(want);
    for (const [s, n] of devCards) {
      if (!seen.has(s)) {
        n.root.remove();
        devCards.delete(s);
        // 同时回收该设备的 logcat 缓冲：每个条目最多 20000 行，热插拔 / 无线调试
        // 场景下若只增不减，历史设备的日志会一直占着内存到进程结束。
        if (!lcRunning || s !== lcSerial) delete lcBuffers[s];
      }
    }
    // Logcat 自动联动：未监控时跟随左侧第一个勾选设备，监控中不打断
    if (!lcRunning) {
      const next = firstChecked();   // 受控设备第一个（与文件 tab 同源）
      if (next !== lcSerial) {
        lcSerial = next;
        renderLogcat();
        // 换了设备，「按包过滤」下拉的包列表也得跟着换（那是**另一台**设备的包）。
        // 但拉包列表要打设备（pm list packages -3，1~3 秒），与 Logcat 页是否
        // 被打开无关 —— 分步加载后，只有用户真的进过 Logcat 页才值得付这个钱。
        // 没进过就跳过：等切到 Logcat 页时 prepareTab 会拉一次（那时 lcSerial
        // 已是最新，拿到的就是当前设备的包）。
        if (tabPrepared.has("logcat")) refreshLcPackages();
        // 表达式里可能有 pkg:，换了设备就必须按新设备重新解析 pid：
        // 只重绘的话缓存里没有这台设备的映射，会一直显示「命中 0 行」，
        // 而界面看上去一切正常（这两台设备的缓存还互相不通用）。
        lcRefreshPkgPids(true);
        syncLcPkgTimer();
      }
    }
    syncToolButtons();
    // 单设备侧栏概览：仅当列表恰好 1 台设备时展示（多设备/空列表保持原滚动布局）
    syncSideOverview();
    // 元素审查设备下拉：跟随受控设备变化，保持当前选择（若仍有效）
    syncUiSerial();
    // 单设备在线时，各模块的设备选择 / 设备标签是冗余信息（目标唯一），自动隐藏；
    // 0 台或多台时展示，保留「未选设备」提示与多设备选择能力。
    syncSingleDeviceChrome();
    // 抓取开始按钮：不在抓取中且至少有一个受控设备时可点（与监控按钮解耦）
    els.lcCapStart.disabled = lcCapRunning || !checkedDevices().length;
  }

  async function toggleDevice(serial, on) {
    const res = await callApi(api.toggle_device(serial, on));
    if (res && res.ok === false) pushStatus("warn", "⚠ 设备不可操作：" + serial);
  }

  /* 单设备在线时隐藏各模块冗余的设备选择 / 标签：
     元素审查设备下拉、文件「设备: xxx」、Logcat 实时监控「设备: xxx」、
     性能监控「设备: xxx」。0 台时保留「未选设备」提示，多台时恢复显示。 */
  function syncSingleDeviceChrome() {
    const usable = devices.filter((d) => d.ok);
    const hide = usable.length === 1;
    if (els.uiDevRow) els.uiDevRow.hidden = hide;
    if (els.fileDevNow) els.fileDevNow.hidden = hide;
    if (els.lcDev) els.lcDev.hidden = hide;
    if (els.perfDev) els.perfDev.hidden = hide;
  }

  /* ---------------- 单设备侧栏：设备概览 + 快捷操作 ---------------- */
  function sideOverviewDevice() {
    return devices.length === 1 ? devices[0] : null;
  }

  function ovKbText(kb) {
    const n = Number(kb) || 0;
    if (n <= 0) return "0 MB";
    if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " GB";
    if (n >= 1024) return Math.round(n / 1024) + " MB";
    return Math.round(n) + " KB";
  }

  function fmtOvAndroid(info) {
    if (!info) return "—";
    const rel = String(info["ro.build.version.release"] || "").trim();
    const sdk = String(info["ro.build.version.sdk"] || "").trim();
    return [rel ? "Android " + rel : "", sdk ? "SDK " + sdk : ""]
      .filter(Boolean).join(" · ") || "—";
  }

  function fmtOvResolution(info) {
    if (!info) return "—";
    const res = String(info.resolution_override || info.resolution || "").trim();
    const den = String(info.density || "").trim();
    return [res, den ? den + " dpi" : ""].filter(Boolean).join(" · ") || "—";
  }

  function fmtOvBattery(info) {
    if (!info) return "—";
    const map = { "2": "充电中", "3": "放电中", "4": "未充电", "5": "已充满" };
    const lv = info.battery_level === null || info.battery_level === undefined
      ? "" : String(info.battery_level).trim();
    const st = map[String(info.battery_status || "").trim()] || "";
    return [lv !== "" ? lv + "%" : "", st].filter(Boolean).join(" · ") || "—";
  }

  function fmtOvStorage(info) {
    if (!info) return "—";
    const total = Number(info.storage_total_kb) || 0;
    const used = Number(info.storage_used_kb) || 0;
    if (total <= 0) return "—";
    return ovKbText(used) + " / " + ovKbText(total);
  }

  function renderSideOverview() {
    const single = sideOverviewDevice();
    if (!single || !els.sideOverview || !els.sideOvGrid) return;
    if (els.sideOvSerial) {
      els.sideOvSerial.textContent = single.model || single.serial || "";
      els.sideOvSerial.title = single.serial || "";
    }
    const info = sideOv.info;
    const loading = sideOv.loading && !info;
    const waiting = !info && sideOvTimer !== null;
    const ph = loading ? "读取中…" : (waiting ? "即将读取…" : "—");
    const rows = [
      ["系统", info ? fmtOvAndroid(info) : ph],
      ["分辨率", info ? fmtOvResolution(info) : ph],
      ["架构", info ? (String(info["ro.product.cpu.abi"] || "").trim() || "—") : ph],
      ["电量", info ? fmtOvBattery(info) : ph],
      ["存储", info ? fmtOvStorage(info) : ph],
      ["连接", single.ok ? (String(single.serial || "").indexOf(":") >= 0
        ? "无线 ADB" : "USB") : "离线"],
    ];
    els.sideOvGrid.classList.toggle("is-loading", loading || waiting);
    // 全部用 textContent 写设备回传值，避免不可信型号/属性造成 HTML 注入。
    els.sideOvGrid.textContent = "";
    rows.forEach(([k, v]) => {
      const item = document.createElement("div");
      item.className = "side-ov-item" + ((loading || waiting) ? " is-loading" : "");
      const kk = document.createElement("span");
      kk.className = "side-ov-k"; kk.textContent = k;
      const vv = document.createElement("span");
      vv.className = "side-ov-v"; vv.textContent = v; vv.title = v;
      item.appendChild(kk); item.appendChild(vv);
      els.sideOvGrid.appendChild(item);
    });
    if (sideOv.error && !sideOv.loading) {
      const err = document.createElement("div");
      err.className = "side-ov-err";
      err.textContent = "概览读取失败：" + sideOv.error;
      els.sideOvGrid.appendChild(err);
    }
    if (els.sideOvRefresh) {
      els.sideOvRefresh.disabled = !single.ok || sideOv.loading;
      markBtnBusy(els.sideOvRefresh, sideOv.loading);
    }
    // 快捷操作按钮按设备在线 / 勾选状态禁用；无线/概览刷新不依赖勾选。
    const btns = els.sideOverview.querySelectorAll("[data-side-act]");
    btns.forEach((b) => {
      const act = b.dataset.sideAct;
      let disabled = false;
      let hint = "";
      if (act === "info") {
        disabled = !single.ok;
        hint = disabled ? "设备离线，无法读取设备信息" : "查看设备详细信息（型号 / 系统 / 分辨率等）";
      } else if (act === "wifi") {
        hint = "无线调试（Wi-Fi ADB）";
      } else if (!single.ok) {
        disabled = true; hint = "设备当前离线，无法执行该操作";
      } else if (!single.checked) {
        disabled = true; hint = "请先在左侧勾选该设备";
      } else if (act === "shot") {
        hint = "立即对当前设备截图";
      } else if (act === "rec") {
        hint = "打开设备录屏页";
      } else if (act === "files") {
        hint = "打开文件管理页";
      } else if (act === "logcat") {
        hint = "打开 Logcat 页";
      } else if (act === "mirror") {
        hint = "开启 Scrcpy 投屏（未安装 scrcpy 时可在投屏页选备用投屏）";
      } else if (act === "root") {
        hint = "对当前设备下发 adb root（会重启 adbd，设备短暂离线；已是 root 或录屏中时后端自动跳过）";
      } else if (act === "remount") {
        hint = "对当前设备下发 adb remount（解除系统分区只读挂载，需先 root）";
      } else if (act === "reboot") {
        hint = "向当前设备下发 adb reboot（需二次确认，设备会暂时离线）";
      }
      b.disabled = disabled;
      b.title = hint;
    });
  }

  function clearSideOvTimer() {
    if (sideOvTimer !== null) {
      clearTimeout(sideOvTimer);
      sideOvTimer = null;
    }
  }

  async function loadSideOverview(serial, force) {
    if (!serial) return;
    clearSideOvTimer();
    if (!api || typeof api.device_overview !== "function") {
      // 旧后端 / 测试桩未提供该接口：保留占位，不反复重试，也不抛异常。
      sideOv.info = {};
      sideOv.at = Date.now();
      sideOv.loading = false;
      renderSideOverview();
      return;
    }
    if (force) { sideOv.req += 1; sideOv.info = null; sideOv.at = 0; }
    const req = ++sideOv.req;
    sideOv.serial = serial;
    sideOv.loading = true;
    sideOv.error = "";
    renderSideOverview();
    let promise;
    try {
      promise = api.device_overview(serial);
    } catch (e) {
      sideOv.loading = false;
      sideOv.error = (e && e.message) || "读取设备概览失败";
      sideOv.errorAt = Date.now();
      renderSideOverview();
      return;
    }
    const res = await callApi(promise, 25);
    if (req !== sideOv.req || sideOv.serial !== serial) return;
    sideOv.loading = false;
    if (res && res.ok !== false) {
      sideOv.info = (res.info && typeof res.info === "object") ? res.info : {};
      sideOv.at = Date.now();
      sideOv.error = "";
    } else {
      sideOv.error = (res && res.reason) ? String(res.reason) : "读取设备概览失败";
      sideOv.errorAt = Date.now();
    }
    renderSideOverview();
  }

  function syncSideOverview() {
    const single = sideOverviewDevice();
    if (els.deviceSidebar) els.deviceSidebar.classList.toggle("is-single", !!single);
    if (!single) {
      sideOv.req += 1;
      sideOv.loading = false;
      clearSideOvTimer();
      return;
    }
    if (sideOv.serial !== single.serial) {
      clearSideOvTimer();
      sideOv = { serial: single.serial, info: null, error: "", at: 0,
                 errorAt: 0, loading: false, req: sideOv.req + 1 };
    }
    if (!single.ok) {
      clearSideOvTimer();
      sideOv.loading = false;
      renderSideOverview();
      return;
    }
    renderSideOverview();
    // 每台设备只自动读取一次（已有数据不按 TTL 反复 shell；重连也保留旧值，
    // 用户点刷新才重读）；等待 10 秒稳定窗口后再发起，避免抢在刚重连时压设备。
    if (sideOv.info || sideOv.loading || sideOvTimer !== null) return;
    const cooling = sideOv.errorAt && (Date.now() - sideOv.errorAt < SIDE_OV_ERROR_RETRY_MS);
    if (cooling) return;
    sideOvTimer = setTimeout(() => {
      sideOvTimer = null;
      const cur = sideOverviewDevice();
      if (!cur || !cur.ok || cur.serial !== single.serial) {
        renderSideOverview();
        return;
      }
      loadSideOverview(single.serial, false);
    }, SIDE_OV_SETTLE_MS);
    renderSideOverview();
  }

  function bindSideOverview() {
    if (!els.sideOverview) return;
    if (els.sideOvRefresh) {
      els.sideOvRefresh.addEventListener("click", () => {
        const single = sideOverviewDevice();
        if (!single || !single.ok) return;
        // 概览读取走一条较重的 shell（device_info）；先等它结束释放 adb_io_lock，
        // 再强制刷新同一台设备的轻量指标（CPU / 内存 / 温度），避免两路 shell
        // 抢锁被当作忙碌跳过，同时让上方设备小卡与下方概览同步更新。
        const refreshMetrics = () => {
          const cur = liveApi();
          if (cur && typeof cur.refresh_device_metrics === "function") {
            callApi(liveApi().refresh_device_metrics(single.serial)).then((res) => {
              if (res && res.ok === false && res.reason !== "shutting_down") {
                pushStatus("warn", "⚠ 设备指标刷新失败：" + (res.reason || "未知原因"));
              }
            });
          }
        };
        const p = loadSideOverview(single.serial, true);
        if (p && typeof p.then === "function") p.then(refreshMetrics, refreshMetrics);
        else refreshMetrics();
      });
    }
    els.sideOverview.addEventListener("click", async (e) => {
      const btn = e.target && e.target.closest ? e.target.closest("[data-side-act]") : null;
      if (!btn || btn.disabled) return;
      const single = sideOverviewDevice();
      if (!single) return;
      const act = btn.dataset.sideAct;
      if (act === "shot") {
        switchMainTab("tools");
        switchToolTab("shot");
        if (els.toolShot && !els.toolShot.disabled) els.toolShot.click();
        else pushStatus("info", "截图任务正在进行中，请稍候");
      } else if (act === "rec") {
        switchMainTab("tools");
        switchToolTab("rec");
      } else if (act === "files") {
        switchMainTab("files");
      } else if (act === "logcat") {
        switchMainTab("logcat");
      } else if (act === "info") {
        openDeviceInfo(single.serial);
      } else if (act === "wifi") {
        wifiOpen();
      } else if (act === "mirror") {
        // 与「立即截图」同源：切到投屏页并直接拉起 scrcpy，省一次点击；
        // 投屏页同时提供未装 scrcpy 时的备用投屏入口。
        switchMainTab("tools");
        switchToolTab("scrcpy");
        if (els.toolScrcpy && !els.toolScrcpy.disabled) els.toolScrcpy.click();
        else pushStatus("info", "投屏启动中或暂不可用，可在投屏页查看状态并选择备用投屏");
      } else if (act === "reboot") {
        // 重启会让设备离线、中断在途操作，必须经应用内二次确认（不用 window.confirm）。
        const name = single.model || single.serial;
        const recTip = (typeof recBusRunning === "boolean" && recBusRunning)
          ? "当前正在录屏：程序会等待设备恢复后自动续录。" : "";
        const yes = await askConfirm({
          title: "确认重启设备",
          text: "将向 " + name + "（" + single.serial + "）下发 adb reboot，" +
                "设备会暂时离线，未保存的操作将丢失。" + recTip + "确定继续？",
          yes: "重启设备", no: "取消", danger: true,
        });
        if (!yes) return;
        const res = await callApi(api.run_custom("adb reboot"));
        if (res && res.ok) {
          pushStatus("ok", "↻ 已向 " + name + " 下发重启命令，等待设备重新上线");
        }
      } else if (act === "root" || act === "remount") {
        // 与内置命令同源：run_custom 由后端自动注入 -s <serial>，并套用
        // rootguard（已 root / 录屏中自动跳过 adb root，避免无谓重启 adbd）。
        const cmd = act === "root" ? "adb root" : "adb remount";
        const res = await callApi(api.run_custom(cmd));
        if (res && res.ok) {
          pushStatus("ok", act === "root"
            ? "↻ 已下发 adb root，adbd 可能短暂重连"
            : "✓ 已下发 adb remount");
        }
      }
    });
  }

  /* ---------------- 指令区（含筛选 + 标签过滤） ----------------
     命令库全局一份，但**每个工作区各有自己的筛选词与标签选择**：在工作区 2
     里筛「网络」不该把工作区 1 的列表一起筛掉（那两块面板本来就在看不同的
     东西）。因此 renderCmdTags / applyCmdFilter 都按工作区走。 */
  function renderCommands(list) {
    allCommands = list || [];
    wsMap.forEach((ws) => {
      if (ws.tags) ws.tags.clear();
      renderCmdTags(ws);
      applyCmdFilter(ws);
    });
  }

  /* 命令库变更（增删改 / 导入）后刷新**所有**工作区：各 tab 看的是同一份库，
     只刷当前那块会让切回去的 tab 停在旧列表上（用户以为命令丢了）。 */
  function renderAllWs() {
    wsMap.forEach((ws) => {
      renderCmdTags(ws);
      applyCmdFilter(ws);
    });
  }

  /* 标签/分组排序：用户自己的命令永远在上方，「通用」居首，「内置」恒置最底。
     内置命令是程序兜底默认（core/builtin_commands.py），与用户 json 解耦；
     混在用户分组里会干扰查找，故独立成组并钉在最后（用户点「内置」标签
     也可单独过滤查看）。 */
  function tagRank(t) {
    if (t === "通用") return 0;   // 最前
    if (t === "内置") return 2;   // 最后
    return 1;                     // 其余按字母序排中间
  }
  function byTagOrder(a, b) {
    const d = tagRank(a) - tagRank(b);
    return d !== 0 ? d : (a < b ? -1 : a > b ? 1 : 0);
  }

  /* 「内置」命令的适用设备轴：scope 回答「在哪类设备上有意义」，卡片上打
     小角标，组内再给一排筛选按钮。缺省（后端没写 scope）一律按「通用」——
     绝大多数命令两类设备都能用，只有明确偏向某一类的才显式标注
     （见 core/builtin_commands.py）。
     注：早年「内置」组内还有一层二级分组（连接与投屏 / 显示辅助 / 按键 /
     屏幕状态 / 网络 / 应用与信息，可折叠），用户反馈层级太多、找命令反而
     费劲，已整体撤掉 —— 内置组与其余分组一样直接平铺 chips；后端数据里的
     section 字段保留，仅作为搜索关键词使用（见 applyCmdFilter）。 */
  const BUILTIN_SCOPES = ["通用", "车机", "手机"];
  let builtinScope = "";               // 空串 = 全部（落 config.json 的 builtin_scope）
  // scope -> CSS 类后缀：类名不用中文，避免选择器 / 工具链的兼容问题
  const SCOPE_CLASS = { "通用": "comm", "车机": "car", "手机": "phone" };

  // 标签过滤条：根据全部命令的 labels 生成可点选标签（多选 OR）
  function renderCmdTags(ws) {
    ws = ws || curWs();
    if (!ws || !ws.tagsEl) return;
    const tags = new Set();
    allCommands.forEach((c) => (c.labels || []).forEach((l) => tags.add(l)));
    const arr = Array.from(tags).sort(byTagOrder);
    ws.tagsEl.innerHTML = "";
    arr.forEach((t) => {
      const chip = document.createElement("button");
      chip.className = "cmd-tag" + (ws.tags.has(t) ? " active" : "");
      chip.textContent = t;
      chip.addEventListener("click", () => {
        if (ws.tags.has(t)) ws.tags.delete(t); else ws.tags.add(t);
        chip.classList.toggle("active");
        applyCmdFilter(ws);
      });
      ws.tagsEl.appendChild(chip);
    });
  }

  // 实时筛选：文字（命令名 + 命令内容）AND 已选标签（命中任一标签即保留）
  function applyCmdFilter(ws) {
    ws = ws || curWs();
    if (!ws) return;
    const kw = ((ws.filterEl && ws.filterEl.value) || "").toLowerCase().trim();
    const filtered = allCommands.filter((c) => {
      if (ws.tags.size > 0) {
        const labels = c.labels || [];
        if (!labels.some((l) => ws.tags.has(l))) return false;
      }
      if (kw) {
        // 搜索域含 section（后端数据的用途归属）与 scope（适用设备）：想找
        // 「网络」相关的一批命令、或只记得「车机专用」时，记不住具体名字
        // 也能筛出来。section 不再参与界面分组（二级分组已撤），但作为
        // 搜索关键词仍有效——搜「网络」照样能捞出一排 WiFi 命令。
        const hay = (c.name + " " + (c.section || "") + " "
          + (c.builtin ? scopeNameOf(c) : "") + " "
          + (c.commands || []).map((x) => x.command).join(" ")).toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });
    renderCmdGroups(filtered, ws);
    if (ws.countEl) {
      // 设备类型筛选只作用于内置命令：计数要跟着可见卡片走，否则「手机」
      // 只剩 4 张卡、右上角却还写着 12 条，用户会以为筛坏了。
      const shown = builtinScope
        ? filtered.filter((c) => !c.builtin || scopeNameOf(c) === builtinScope).length
        : filtered.length;
      ws.countEl.textContent = "命中 " + shown + " / " + allCommands.length + " 条";
    }
  }

  // 文字筛选防抖：大指令集（从 electerm 导入可能数百条）下，每次按键全量重渲卡片会
  // 卡顿。标签点选 / 清空是离散操作，保持即时（直接调用 applyCmdFilter）。
  function onCmdFilterInput(ws) {
    ws = ws || curWs();
    if (!ws) return;
    // 搜索框尾部 clear-x：有内容才显示
    if (ws.clearFilterBtn) ws.clearFilterBtn.hidden = !ws.filterEl || !ws.filterEl.value;
    if (ws.filterTimer !== null) clearTimeout(ws.filterTimer);
    ws.filterTimer = setTimeout(() => { ws.filterTimer = null; applyCmdFilter(ws); }, 120);
  }

  function renderCmdGroups(list, ws) {
    ws = ws || curWs();
    if (!ws || !ws.groupsEl) return;
    const host = ws.groupsEl;
    const groups = {};
    list.forEach((c) => {
      const label = (c.labels && c.labels.length ? c.labels[0] : "其他") || "其他";
      (groups[label] = groups[label] || []).push(c);
    });
    clearOut(host);
    const keys = Object.keys(groups).sort(byTagOrder);
    if (!keys.length) {
      pushLine(host, "（无匹配命令）", "dim");
      return;
    }
    for (const label of keys) {
      // 组内排序：拖过的分组用手动顺序，没拖过的仍按使用频次降序（常用靠前）
      const items = sortCmdGroup(groups[label]);
      const box = document.createElement("div"); box.className = "cmd-group";
      const title = document.createElement("div");
      title.className = "cmd-group-title"; title.textContent = label;
      box.appendChild(title);
      // 「内置」组：先按设备类型（scope）收窄，再与其余分组一样平铺 chips。
      // 早年的二级分组（连接与投屏 / 按键 / 网络等，可折叠）已按用户反馈撤掉
      // ——层级太多找命令反而费劲；scope 筛选条保留，是组内唯一的二次收窄。
      if (label === "内置") {
        const scoped = filterByScope(items);
        box.appendChild(mkScopeBar());
        if (!scoped.length) {
          pushLine(box, "（该子标签下暂无内置命令）", "dim");
        } else {
          const chips = document.createElement("div"); chips.className = "cmd-chips";
          scoped.forEach((c) => chips.appendChild(mkCmdChip(c, ws.id)));
          box.appendChild(chips);
        }
      } else {
        const chips = document.createElement("div"); chips.className = "cmd-chips";
        items.forEach((c) => chips.appendChild(mkCmdChip(c, ws.id)));
        box.appendChild(chips);
      }
      host.appendChild(box);
    }
  }

  /* 命令的适用设备：后端缺省 / 手写坏值一律按「通用」——宁可多显示，
     也不能让一条命令因为在界面上被归错类而「消失」。 */
  function scopeNameOf(c) {
    return BUILTIN_SCOPES.indexOf(c.scope) >= 0 ? c.scope : "通用";
  }

  function filterByScope(items) {
    if (!builtinScope) return items;
    return items.filter((c) => scopeNameOf(c) === builtinScope);
  }

  /* 「内置」组内的设备类型筛选条：全部 / 通用 / 车机 / 手机。
     纯展示层筛选（不影响命令本身可用性），状态全局共享并落 config.json
     的 builtin_scope；切换后所有工作区一起重渲，避免切 tab 才「突然变」。 */
  function mkScopeBar() {
    const bar = document.createElement("div");
    bar.className = "cmd-scope-bar";
    [["", "全部"]].concat(BUILTIN_SCOPES.map((s) => [s, s])).forEach((pair) => {
      const val = pair[0], txt = pair[1];
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cmd-scope" + (builtinScope === val ? " active" : "");
      btn.textContent = txt;
      btn.title = val ? "只看适用于「" + txt + "」的内置命令"
                      : "显示全部内置命令";
      btn.addEventListener("click", () => {
        if (builtinScope === val) return;
        builtinScope = val;
        persistPref("builtin_scope", builtinScope);
        renderAllWs();
      });
      bar.appendChild(btn);
    });
    return bar;
  }

  /* 最近的「会裁剪内容」的祖先（overflow 非 visible），用于判断菜单能往哪弹。
     命令列表就住在 `#cmd-groups { overflow:auto }` 里，菜单超出它的底边会被
     直接裁掉——不是被别的按钮压住，而是根本没画出来。 */
  function chipClipBox(el) {
    let p = el.parentElement;
    while (p && p !== document.body) {
      const cs = getComputedStyle(p);
      if (/(auto|scroll|hidden)/.test(cs.overflowY)) return p;
      p = p.parentElement;
    }
    return null;
  }

  /* 横向可视边界：菜单默认右对齐 kebab，短名字卡片贴左/右边缘时菜单会伸出
     overflow 祖先（如 .cmd-groups / .panel-left）的边界被裁掉，只剩半截字。
     取最近一个横向会裁剪的祖先，没找到就退回视口。 */
  function chipHorizontalBounds(el) {
    let p = el.parentElement;
    while (p && p !== document.body) {
      const cs = getComputedStyle(p);
      if (/(auto|scroll|hidden)/.test(cs.overflowX)) {
        const r = p.getBoundingClientRect();
        if (r.width > 0) return { left: r.left, right: r.right };
      }
      p = p.parentElement;
    }
    return { left: 0, right: window.innerWidth };
  }

  /* 展开 / 收起卡片的 ⋯ 菜单（复制 / 修改 / 删除）。

     两个坑都在这一处收口：

     1) 层级。「菜单被下面的按钮压住」的根因不是 popup 的 z-index 不够小：
        popup 是 kebab 的子节点，kebab 一带 z-index（is-open 时的 30）就自成
        层叠上下文，popup 的 20 只在这个小上下文里比较，出不来。此时若再有一
        层祖先参与层叠（或 WebView 对 flex item 的处理不同），DOM 顺序更靠后
        的卡片就会整块压在菜单上。对策是把**整张卡片**抬到 30 —— 菜单跟着上
        去，与「谁先谁后」无关。

     2) 裁剪。列表在 `#cmd-groups { overflow:auto }` 里，最后一两行命令的菜单
        向下弹出时会超出滚动容器底边被裁。这里量一遍上下剩余空间，下方放不下
        且上方更宽裕就改成向上弹（.chip-menu-up）。 */
  function setChipMenu(chip, menu, open) {
    menu.classList.toggle("is-open", open);
    chip.classList.toggle("chip-menu-open", open);
    if (!open) {
      chip.classList.remove("chip-menu-up");
      chip.style.removeProperty("--chip-menu-shift");
      // 收起时把焦点一并交还（键盘 Enter 展开后焦点会留在 kebab）。虽然显示
      // 已完全由 .is-open 控制、不再有 :focus-within 僵尸态，清掉焦点仍能让
      // 下一次 Tab 从干净位置开始，也让「显示」与「抬层」同进同退。
      if (menu.contains(document.activeElement)) menu.blur();
      return;
    }
    const popup = menu.querySelector(".chip-popup");
    if (!popup) return;
    chip.style.removeProperty("--chip-menu-shift");   // 先量自然位置，避免上次平移叠加
    const cr = chip.getBoundingClientRect();
    const h = popup.offsetHeight || 96;
    const box = chipClipBox(chip);
    const boxTop = box ? box.getBoundingClientRect().top : 0;
    const boxBottom = box ? box.getBoundingClientRect().bottom : window.innerHeight;
    const below = boxBottom - cr.bottom;
    const above = cr.top - boxTop;
    chip.classList.toggle("chip-menu-up", below < h + 8 && above > below);
    // 横向避让：按菜单位置收敛到可视边界内（留 4px 呼吸边），短按钮靠边时
    // 不会只剩「制 / 改 / 除」半截。用 CSS 变量平移，不改菜单的 DOM 归属与层级。
    const pr = popup.getBoundingClientRect();
    const width = pr.width || popup.offsetWidth || 96;
    const naturalLeft = pr.width > 0 ? pr.left : cr.right + 2 - width;
    const naturalRight = pr.width > 0 ? pr.right : cr.right + 2;
    const bounds = chipHorizontalBounds(chip);
    const minX = bounds.left + 4;
    const maxX = Math.max(minX, bounds.right - 4);
    let shift = 0;
    if (naturalLeft < minX) shift = minX - naturalLeft;
    else if (naturalRight > maxX) shift = maxX - naturalRight;
    if (shift) chip.style.setProperty("--chip-menu-shift", Math.round(shift) + "px");
  }

  /* 同一时刻只允许一张卡的 ⋯ 菜单开着：开另一张之前把别家先收掉。
     没有这条约束时，触摸屏上依次点两个 ⋯ 会同时开着两份菜单，各自都抬层，
     视觉上「谁在上」取决于 DOM 顺序而不是用户的最新意图。 */
  function closeOpenChipMenus(exceptChip) {
    document.querySelectorAll(".cmd-chip.chip-menu-open").forEach((ch) => {
      if (ch === exceptChip) return;
      const kb = ch.querySelector(".chip-kebab");
      if (kb) setChipMenu(ch, kb, false);
    });
  }
  // 点空白处（任何不在 ⋯/菜单上的地方）收起所有展开中的菜单：触摸屏没有
  // hover，「点一下开、点别处收」是唯一说得通的开合方式。
  document.addEventListener("click", (ev) => {
    const t = ev.target;
    if (t && t.closest && t.closest(".chip-kebab")) return;   // ⋯ 自己管（已 stopPropagation，双保险）
    closeOpenChipMenus(null);
  });

  /* 单张指令卡。抽成函数是因为同一条命令可能出现在多个分组里（用户组 /
     内置组共用一套渲染）——同一套卡片逻辑不能抄两遍，否则改角标 / 菜单时
     必然漏掉一边。 */
  // 自定义配色只认 #RGB / #RRGGBB（与后端 core.commands._as_color 同规则）：
  // 颜色来自用户 json，前端再校验一次，非法值不写进内联样式。
  const CMD_HEX_RE = /^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i;
  function cmdColor(v) {
    return (typeof v === "string" && CMD_HEX_RE.test(v.trim())) ? v.trim() : "";
  }
  // 取当前主题下某个颜色变量的实际值（给取色器当初始值用）。取不到时退回
  // 内置默认值 —— jsdom / 老 WebView 里自定义属性可能是空串。
  function themeColor(name, fallback) {
    try {
      const v = getComputedStyle(document.documentElement)
        .getPropertyValue(name).trim();
      return cmdColor(v) || fallback;
    } catch (e) { return fallback; }
  }
  function mkCmdChip(c, wsId) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "cmd-chip"; chip.title = c.name;
    // 拖动排序靠这个 id 认「哪条命令被挪到了哪儿」：DOM 顺序只是一时的画面，
    // 真正落盘的是 id 序列（同名 / 重排 / 过滤后重建都不会错位）。
    chip.dataset.cmdId = c.id || "";
    if (c.builtin) {
      // 程序内置默认命令：加角标样式 + 提示，便于与用户自定义区分
      chip.classList.add("cmd-chip--builtin");
      chip.title = c.name + "（程序内置默认，可在 quick_commands.json 用相同 id 覆盖）";
      // 内置命令名往往很概括（如「重启ADB」「更新设备时间」），hover 时把实际
      // 下发的命令原文一并展示，用户不用翻 quick_commands.json 就知道这条按钮
      // 做什么。多条命令按执行顺序编号；note 仍拼在最后，不与命令内容混淆。
      const _builtinCmds = Array.isArray(c.commands)
        ? c.commands.map((x) => (x && typeof x.command === "string" ? x.command.trim() : ""))
                    .filter(Boolean)
        : [];
      if (_builtinCmds.length) {
        chip.title += "\n\n命令：\n"
          + (_builtinCmds.length === 1
             ? _builtinCmds[0]
             : _builtinCmds.map((t, i) => (i + 1) + ". " + t).join("\n"));
      }
    }
    if (c.inputOnly) {
      // electerm「仅输入」模式：点击只填入输入框，不直接执行
      chip.classList.add("cmd-chip--inputonly");
      chip.title = c.name + "（仅输入：点击填入上方输入框，确认后点「执行」）";
    }
    // 用户自定义按钮配色：写内联 CSS 变量（hover 规则见 .cmd-chip--custom），
    // 只设了其中一种也生效（另一种继续用主题色）。
    const bg = cmdColor(c.bg);
    const fg = cmdColor(c.fg);
    if (bg || fg) {
      chip.classList.add("cmd-chip--custom");
      if (bg) chip.style.setProperty("--chip-bg", bg);
      if (fg) chip.style.setProperty("--chip-fg", fg);
      chip.title += "（自定义配色）";
    }
    // 备注（可选）：鼠标 hover 按钮时换起 tip，换一行显示更清楚。
    // 有备注才加，没有就保持原来的简洁 title（避免空串造成视觉杂音）。
    if (typeof c.note === "string" && c.note.trim()) {
      chip.title += "\n\n" + c.note.trim();
    }
    const lbl = document.createElement("span");
    lbl.className = "chip-label"; lbl.textContent = c.name;
    chip.appendChild(lbl);
    if (c.builtin) {
      // 适用设备小角标（通用 / 车机 / 手机）：说明「这条命令在哪类设备上
      // 有意义」，不影响是否可执行；无法识别的 scope 按「通用」显示。
      const sc = scopeNameOf(c);
      const tag = document.createElement("span");
      tag.className = "chip-scope chip-scope--" + (SCOPE_CLASS[sc] || "comm");
      tag.textContent = sc;
      chip.appendChild(tag);
    }
    // 用户自定义命令：右侧固定 ⋯ 菜单（hover 弹出 复制 / 修改 / 删除）；内置命令不可改
    if (!c.builtin) {
      const menu = document.createElement("span");
      menu.className = "chip-kebab";
      menu.tabIndex = 0;
      menu.setAttribute("role", "button");
      menu.setAttribute("aria-label", "更多操作");
      menu.title = "更多操作（复制 / 修改 / 删除）";
      // 点击 kebab：toggle 开合，并阻止冒泡（不触发整张卡片的「执行」命令）。
      // 菜单改为「点击才显示」后不再有 hover 预开，点击 toggle 不会踩到
      // 「hover 已开→点击关→焦点留着显示」的旧坑；显示统一由 .is-open 控制，
      // CSS 的 :focus-within 显示规则已移除，故关闭时焦点留在 kebab 也不会
      // 留下「显示着却被压住」的僵尸菜单。
      menu.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const willOpen = !chip.classList.contains("chip-menu-open");
        closeOpenChipMenus(chip);   // 别家的先收，同一时刻只开一张
        openMenu(willOpen);
      });
      // 键盘可达：Tab 聚焦 ⋯ 后回车 / 空格开合、Esc 关闭。
      // （role=button 的 span 不会像真 <button> 那样自动把 Enter/Space 变成
      //  click，这里显式补上；focus 本身不再自动展开，符合「点击才显示」。）
      menu.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          ev.stopPropagation();
          menu.click();
        } else if (ev.key === "Escape") {
          openMenu(false);
        }
      });

      // 纵向三点（kebab）SVG 图标：比字符 ⋮ 更均匀、清晰
      const dots = document.createElement("span");
      dots.className = "chip-kebab-dot";
      dots.innerHTML =
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">' +
        '<circle cx="12" cy="5" r="1.9"></circle>' +
        '<circle cx="12" cy="12" r="1.9"></circle>' +
        '<circle cx="12" cy="19" r="1.9"></circle>' +
        "</svg>";
      menu.appendChild(dots);

      // hover / 聚焦时弹出的功能菜单
      const popup = document.createElement("span");
      popup.className = "chip-popup";
      const ICONS = {
        dup: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"></rect><path d="M5 15V5a2 2 0 0 1 2-2h10"></path></svg>',
        edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"></path><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"></path></svg>',
        del: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"></path><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path></svg>',
      };
      const mkItem = (icon, label, cls, fn) => {
        const it = document.createElement("span");
        it.className = "chip-popup-item" + (cls ? " " + cls : "");
        it.innerHTML = '<span class="ic">' + icon + "</span>" + label;
        it.addEventListener("click", (ev) => { ev.stopPropagation(); setChipMenu(chip, menu, false); fn(c); });
        return it;
      };
      popup.appendChild(mkItem(ICONS.dup, "复制", "", duplicateCmd));
      popup.appendChild(mkItem(ICONS.edit, "修改", "", openCmdEdit));
      popup.appendChild(mkItem(ICONS.del, "删除", "chip-popup-item--del", deleteCmd));
      menu.appendChild(popup);
      // 展开状态统一走 setChipMenu：除了切 kebab 自身的 is-open，还要把**整张卡片**
      // 抬到兄弟之上（原因见 setChipMenu 注释），并按剩余空间决定向上还是向下弹。
      // 交互改为「点击才显示」：不再绑定 mouseenter/mouseleave，鼠标移过 ⋯ 不会
      // 弹菜单，只有点击（或键盘 Enter/Space）才开合。
      const openMenu = (open) => setChipMenu(chip, menu, open);
      menu._openMenu = openMenu;   // 保留给测试 / 外部复用同一套抬层逻辑
      chip.appendChild(menu);
    }
    // 长按拖动松手后浏览器还会补一个 click：这段时间内把 click 吃掉，
    // 否则「只是排个序」会顺手把那条命令真的执行一遍。
    chip.addEventListener("click", (ev) => {
      if (Date.now() < cmdClickGuard) { ev.stopPropagation(); return; }
      runQuickCommand(c, wsId);
    });
    return chip;
  }

  /* ---------------- 指令卡排序：长按拖动 ----------------
     两套排序权并存：
       * 没拖过的分组 —— 按点击频次降序（常用靠前，历史行为不变）；
       * 拖过的分组   —— 以 config.json 的 cmd_order（逗号分隔命令 id）为准。
     只把「被拖的那个分组」的 id 写进 cmd_order：顺手拖一张卡不该把其它分组的
     自动排序一起冻住，之后常用的命令照样能自己浮上来。 */

  let cmdOrder = [];                    // 手动排过序的命令 id（按先后）
  let cmdDrag = null;                   // 拖动会话：{chip, wrap, timer, active}
  let cmdClickGuard = 0;                // 拖动结束后压制紧随其后的 click（时间戳）
  const CMD_LONGPRESS_MS = 400;         // 按住多久算「要拖」而不是「要执行」
  const CMD_DRAG_SLOP = 8;              // 长按判定前允许的手抖像素（超了就是滚动/误触）

  /* ---- 工具区子 tab 长按拖动排序（截图 / 录屏 / 投屏 / 安装 / 诊断）----
     与指令卡同一套长按手势：子 tab 按钮整颗可长按拖动重排；短按是切换子 tab，
     长按才进入拖动态，松手若真的拖过就压制随后的 click，避免一次操作既换位又切换。
     落盘 tool_tab_order（顺序）与 tool_active_tab（上次停留项），下次启动照旧。 */
  let toolTabOrder = [];                // 手动排过序的子 tab key（按先后）
  let toolActiveTab = "";               // 当前停留的子 tab key（用于「值没变就不写盘」）
  let lcActiveTab = "";                 // Logcat 子 tab（落盘抓取 / 实时监控）当前项
  let toolTabDrag = null;               // 拖动会话：{tab, x, y, timer, active}
  let toolTabClickGuard = 0;            // 拖动结束后压制紧随其后的 click（避免既换位又切换）
  const TOOL_LONGPRESS_MS = 400;        // 与指令卡一致：按住多久算「要拖」
  const TOOL_DRAG_SLOP = 8;             // 长按判定前允许的手抖像素

  /* ---- 顶部主 tab（设备指令 / 工具 / 性能监控 / Logcat / 文件 / 关于）长按拖动排序 ----
     与工具区子 tab 完全同一套手势与约定：整颗按钮可长按拖动重排，短按仍是切换；
     顺序落盘 main_tab_order（逗号分隔 key），下次启动按它恢复。按钮与对应的
     <section.tab> 面板始终同步重排；滑动指示器在重排后重新定位。 */
  let mainTabOrder = [];                // 手动排过序的主 tab key（按先后）
  let mainTabDrag = null;               // 拖动会话：{tab, x, y, timer, active}
  let mainTabClickGuard = 0;            // 拖动结束后压制紧随其后的 click

  const TOOL_GRIP_SVG =
    '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">' +
    '<circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/>' +
    '<circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/>' +
    '<circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/></svg>';

  function loadCmdOrder(raw) {
    cmdOrder = String(raw || "").split(",").map((s) => s.trim()).filter(Boolean);
  }

  // 组内排序：手动序 > 点击频次 > 名称。没进手动序的一律排在手动序之后。
  function sortCmdGroup(list) {
    return list.slice().sort((a, b) => {
      const ia = cmdOrder.indexOf(a.id), ib = cmdOrder.indexOf(b.id);
      if (ia >= 0 && ib >= 0) return ia - ib;
      if (ia >= 0) return -1;
      if (ib >= 0) return 1;
      const d = (b.clickCount || 0) - (a.clickCount || 0);
      return d !== 0 ? d : (a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
    });
  }

  // 落盘：被拖分组的完整顺序追加到 cmd_order 尾部（组内相对顺序才是有效信息，
  // 跨组不比较），顺手剔除已删除命令的 id，免得配置越滚越长。
  function saveCmdGroupOrder(ids) {
    const set = new Set(ids);
    const alive = new Set(allCommands.map((c) => c.id));
    cmdOrder = cmdOrder.filter((x) => !set.has(x)).concat(ids).filter((x) => alive.has(x));
    persistPref("cmd_order", cmdOrder.join(","));
  }

  function cmdChipTarget(ev) {
    const t = ev.target;
    if (!t || !t.closest) return null;
    if (t.closest(".chip-kebab")) return null;   // 三点菜单自己管点击，别抢
    return t.closest(".cmd-chip");
  }

  function endCmdDrag(reset) {
    const drag = cmdDrag;
    cmdDrag = null;
    if (!drag) return;
    if (drag.timer) { clearTimeout(drag.timer); drag.timer = null; }
    drag.chip.classList.remove("is-dragging");
    if (drag.wrap) drag.wrap.classList.remove("is-sorting");
    document.body.classList.remove("cmd-sorting");
    if (reset) applyCmdFilter();
  }

  // 长按计时器到点：正式进入拖动态（此时才改变视觉，短按不受影响）
  function beginCmdDrag() {
    const drag = cmdDrag;
    if (!drag) return;
    drag.timer = null;
    drag.active = true;
    drag.chip.classList.add("is-dragging");
    if (drag.wrap) drag.wrap.classList.add("is-sorting");
    document.body.classList.add("cmd-sorting");
  }

  function onCmdPointerDown(ev) {
    if (ev.button !== undefined && ev.button !== 0) return;   // 只认左键
    if (cmdDrag) endCmdDrag(false);
    const chip = cmdChipTarget(ev);
    if (!chip) return;
    cmdDrag = {
      chip: chip, wrap: chip.parentElement, active: false,
      x: ev.clientX || 0, y: ev.clientY || 0,
      timer: setTimeout(beginCmdDrag, CMD_LONGPRESS_MS),
    };
  }

  function onCmdPointerMove(ev) {
    const drag = cmdDrag;
    if (!drag) return;
    const x = ev.clientX || 0, y = ev.clientY || 0;
    if (!drag.active) {
      // 还没到长按时限就移动超阈值 = 用户想滚动 / 点别处，放弃这次长按
      if (Math.abs(x - drag.x) > CMD_DRAG_SLOP || Math.abs(y - drag.y) > CMD_DRAG_SLOP) {
        endCmdDrag(false);
      }
      return;
    }
    if (ev.cancelable) ev.preventDefault();
    const hit = (document.elementFromPoint ? document.elementFromPoint(x, y) : null);
    const over = hit && hit.closest ? hit.closest(".cmd-chip") : null;
    // 只在本组内换位：跨组拖动等于改分组，那是另一件事（改命令的标签）
    if (!over || over === drag.chip || over.parentElement !== drag.wrap) return;
    const r = over.getBoundingClientRect();
    const after = x > r.left + r.width / 2;   // 落点在中线右侧 → 插到它后面
    // 换位时其余卡片主动让位（FLIP 平滑滑开），被拖的这张保持抬起态不参与。
    animateReorder(drag.wrap, drag.chip, () => {
      drag.wrap.insertBefore(drag.chip, after ? over.nextSibling : over);
    });
  }

  function onCmdPointerUp() {
    const drag = cmdDrag;
    if (!drag) return;
    if (!drag.active) { endCmdDrag(false); return; }   // 短按 = 普通点击，交给 click
    const ids = Array.from(drag.wrap.querySelectorAll(".cmd-chip"))
      .map((el) => el.dataset.cmdId).filter(Boolean);
    endCmdDrag(false);   // 移除抬起态：transform 过渡让卡片平滑落回新槽位
    cmdClickGuard = Date.now() + 350;
    saveCmdGroupOrder(ids);
    // 不再 applyCmdFilter 全量重绘：拖动中 insertBefore 已把 DOM 排成最终顺序，
    // 重绘会销毁被拖卡片、抹掉刚触发的落位过渡。计数不随排序变化，无需刷新。
    pushStatus("info", "✓ 指令顺序已保存（长按卡片可再次调整）");
  }

  /* 长按拖动排序：pointerdown 绑在**每个工作区**的命令列表上（各 tab 都能拖），
     move / up 只往 window 上绑一次 —— 拖动中指针很可能已经移出卡片甚至移出容器，
     挂在卡片上会收不到 update 而卡在「拖住不放」。 */
  let _cmdDragWindowBound = false;
  function bindCmdDrag(host) {
    if (!host) return;
    host.addEventListener("pointerdown", onCmdPointerDown);
    if (_cmdDragWindowBound) return;
    _cmdDragWindowBound = true;
    window.addEventListener("pointermove", onCmdPointerMove, { passive: false });
    window.addEventListener("pointerup", onCmdPointerUp);
    window.addEventListener("pointercancel", () => endCmdDrag(true));
    // 在窗口外松手收不到 pointerup：失焦也当作结束，免得卡在「拖住不放」的状态
    window.addEventListener("blur", () => endCmdDrag(true));
    // 触摸长按会同时触发系统的 contextmenu（弹「复制/粘贴」），拖动态里必须挡掉
    window.addEventListener("contextmenu", (ev) => {
      if (cmdDrag && cmdDrag.active) ev.preventDefault();
    });
  }

  /* ---------------- 命令增删改（界面实时编辑，反向同步 quick_commands.json） ----------------
     每条用户命令右侧固定 ⋯ 菜单（hover 弹出 复制 / 修改 / 删除）；顶部「＋ 新建命令」打开弹窗。
     保存时把「用户自定义命令」整体回写后端（内置默认由 merge_builtins 在加载时补齐，
     不写进用户文件）。后端 save_commands 原子写回 + 同步内存态。 */

  // 把多行命令文本解析为 [{command, delay}]；行尾 ||delay=N 设置该条下发后等待毫秒
  function parseCmdLines(text) {
    return (text || "").split("\n").map((s) => s.trim()).filter(Boolean).map((line) => {
      let delay = 0;
      const m = line.match(/\|\|delay=(\d+)\s*$/);
      if (m) { delay = parseInt(m[1], 10) || 0; line = line.replace(/\|\|delay=\d+\s*$/, "").trim(); }
      return { command: line, delay };
    });
  }

  // 收集需要写回文件的「用户命令」：过滤掉内置默认（builtin），保留点击计数
  function collectUserCommands() {
    return allCommands.filter((c) => !c.builtin).map((c) => {
      const item = {
        id: c.id, name: c.name,
        labels: (c.labels && c.labels.length) ? c.labels : ["其他"],
        commands: c.commands || [],
        clickCount: c.clickCount || 0,
        inputOnly: !!c.inputOnly,
      };
      // 自定义配色 / 备注：没设置就不写该字段（避免 json 里满地空串）
      if (cmdColor(c.bg)) item.bg = c.bg;
      if (cmdColor(c.fg)) item.fg = c.fg;
      if (typeof c.note === "string" && c.note.trim()) item.note = c.note.trim();
      return item;
    });
  }

  /* ---------------- 命令标签模糊下拉 ----------------
     标签是逗号分隔的多值字段。输入时取「最后一个逗号后的片段」做模糊匹配
     （子串优先、其次子序列），把已有标签列在下拉里；点选 / 回车采纳该标签，
     自由输入始终保留 —— 下拉只是辅助，不强制只能从列表里选。 */
  let labelSuggestIdx = -1;
  let labelSuggestItems = [];
  let labelSuggestSuppressFocus = false;  // 采纳后程序化 focus 不该重新弹出下拉

  function labelCurrentFragment(value) {
    const raw = String(value || "");
    const m = raw.match(/^(.*[,，])?([^,，]*)$/);
    return { prefix: (m && m[1]) || "", frag: ((m && m[2]) || "").trim() };
  }

  function fuzzyLabelMatch(query, label) {
    const q = String(query || "").toLowerCase();
    const s = String(label || "").toLowerCase();
    if (!q) return true;
    if (s.indexOf(q) >= 0) return true;
    let i = 0;
    for (const ch of s) {
      if (ch === q[i]) i += 1;
      if (i >= q.length) return true;
    }
    return false;
  }

  function hideLabelSuggest() {
    if (!els.cmdLabelSuggest) return;
    els.cmdLabelSuggest.hidden = true;
    if (els.cmdEditLabels) els.cmdEditLabels.setAttribute("aria-expanded", "false");
    labelSuggestIdx = -1;
    labelSuggestItems = [];
  }

  function applyLabelSuggest(label) {
    if (!els.cmdEditLabels) return;
    const { prefix } = labelCurrentFragment(els.cmdEditLabels.value);
    els.cmdEditLabels.value = (prefix + label).replace(/[,，]\s*$/, "") + ", ";
    hideLabelSuggest();
    labelSuggestSuppressFocus = true;
    els.cmdEditLabels.focus();
    labelSuggestSuppressFocus = false;
    try {
      els.cmdEditLabels.setSelectionRange(els.cmdEditLabels.value.length,
        els.cmdEditLabels.value.length);
    } catch (_) { /* 某些内核不支持 setSelectionRange，忽略 */ }
  }

  function refreshLabelSuggest() {
    if (!els.cmdLabelSuggest || !els.cmdEditLabels) return;
    const box = els.cmdLabelSuggest;
    const frag = labelCurrentFragment(els.cmdEditLabels.value).frag;
    const known = new Set();
    allCommands.forEach((c) => (c.labels || []).forEach((l) => {
      if (l) known.add(String(l));
    }));
    const matched = Array.from(known)
      .filter((l) => fuzzyLabelMatch(frag, l))
      .sort(byTagOrder)
      .slice(0, 12);
    labelSuggestItems = matched;
    labelSuggestIdx = -1;
    box.textContent = "";
    if (!matched.length) { hideLabelSuggest(); return; }
    matched.forEach((label) => {
      const item = document.createElement("div");
      item.className = "cmd-label-suggest-item";
      item.setAttribute("role", "option");
      item.dataset.label = label;
      item.textContent = label;
      // mousedown 阻止默认：点选项时输入框不先失焦，避免触发 blur 收起。
      item.addEventListener("mousedown", (e) => e.preventDefault());
      item.addEventListener("click", () => applyLabelSuggest(label));
      box.appendChild(item);
    });
    box.hidden = false;
    els.cmdEditLabels.setAttribute("aria-expanded", "true");
  }

  function moveLabelSuggest(delta) {
    if (!labelSuggestItems.length || !els.cmdLabelSuggest || els.cmdLabelSuggest.hidden) return;
    labelSuggestIdx = (labelSuggestIdx + delta + labelSuggestItems.length) % labelSuggestItems.length;
    Array.from(els.cmdLabelSuggest.children).forEach((el, i) => {
      el.classList.toggle("active", i === labelSuggestIdx);
    });
  }

  // 打开编辑弹窗：c 为 null 表示新建；c.id 为空（如「复制」克隆）也按新建处理
  function openCmdEdit(c) {
    const editing = !!(c && c.id);
    els.cmdEdit.dataset.id = (c && c.id) ? c.id : "";
    els.cmdEditTitle.textContent = editing ? "编辑命令" : "新建命令";
    els.cmdEditName.value = c ? c.name : "";
    els.cmdEditLabels.value = c ? (c.labels || []).join(", ") : "";
    els.cmdEditCmds.value = c ? (c.commands || []).map(
      (e) => e.command + (e.delay ? (" ||delay=" + e.delay) : "")).join("\n") : "";
    els.cmdEditInputOnly.checked = c ? !!c.inputOnly : false;
    // 备注：textarea 原样回填（支持多行换行）。
    // 复制 / 新建时如果来源命令有备注，一并克隆过去（克隆语义）。
    els.cmdEditNote.value = (c && typeof c.note === "string") ? c.note : "";
    // 配色：dataset 才是「用户是否设置过」的真相。取色器必须永远有值，
    // 不能把「没设置」误当成「设置成了默认色」。
    const bg = cmdColor(c && c.bg);
    const fg = cmdColor(c && c.fg);
    els.cmdEdit.dataset.bg = bg;
    els.cmdEdit.dataset.fg = fg;
    els.cmdEditBg.value = bg || themeColor("--surface-2", "#161e29");
    els.cmdEditFg.value = fg || themeColor("--text-2", "#b9c8d8");
    els.cmdEditBgReset.disabled = !bg;
    els.cmdEditFgReset.disabled = !fg;
    els.cmdEditDelete.hidden = !editing;   // 新建 / 克隆时不显示删除
    hideLabelSuggest();
    els.cmdEditModal.classList.remove("hidden");
    els.cmdEditName.focus();
  }
  function closeCmdEdit() {
    hideLabelSuggest();
    els.cmdEditModal.classList.add("hidden"); els.cmdEdit.dataset.id = "";
  }

  // 保存（新增 / 编辑共用）：乐观更新 + 后端回写；失败回滚内存态
  async function saveCmdEdit() {
    const name = (els.cmdEditName.value || "").trim();
    if (!name) { pushStatus("warn", "⚠ 名称不能为空"); els.cmdEditName.focus(); return; }
    const labels = (els.cmdEditLabels.value || "").split(/[,，]/)
      .map((s) => s.trim()).filter(Boolean);
    const cmds = parseCmdLines(els.cmdEditCmds.value);
    if (!cmds.length) { pushStatus("warn", "⚠ 至少要填写一条命令"); els.cmdEditCmds.focus(); return; }
    const inputOnly = !!els.cmdEditInputOnly.checked;
    const note = (els.cmdEditNote.value || "").trim();  // 备注：支持多行，原样保留 \n
    // 自定义配色以 dataset 为准（空串 = 用主题色）
    const bg = cmdColor(els.cmdEdit.dataset.bg);
    const fg = cmdColor(els.cmdEdit.dataset.fg);
    const editingId = els.cmdEdit.dataset.id || "";
    const backup = allCommands.map((c) => ({ ...c }));   // 失败回滚用
    if (editingId) {
      const c = allCommands.find((x) => x.id === editingId);
      if (c) {
        c.name = name; c.labels = labels.length ? labels : ["其他"];
        c.commands = cmds; c.inputOnly = inputOnly;
        if (note) c.note = note; else delete c.note;
        if (bg) c.bg = bg; else delete c.bg;
        if (fg) c.fg = fg; else delete c.fg;
      }
    } else {
      const nid = "u_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
      const item = { id: nid, name, labels: labels.length ? labels : ["其他"],
        commands: cmds, clickCount: 0, inputOnly };
      if (note) item.note = note;
      if (bg) item.bg = bg;
      if (fg) item.fg = fg;
      allCommands.push(item);
    }
    const user = collectUserCommands();
    const res = await callApi(api.save_commands(user));
    if (!res || !res.ok) {
      allCommands = backup.map((c) => ({ ...c }));
      pushStatus("err", "⚠ 保存失败，命令未改动（可重试）");
      return;
    }
    closeCmdEdit();
    renderAllWs();
  }

  // 删除命令（同步回写文件）
  async function deleteCmd(c) {
    if (!c) return;
    // 自绘确认（不是 window.confirm）：pywebview 部分版本里 confirm 是空函数，
    // 返回 undefined → `!confirm(...)` 恒为 true，等于**删命令不确认**。
    const yes = await askConfirm({
      title: "删除命令", text: "确定删除命令「" + c.name + "」？此操作不可恢复。",
      yes: "删除", danger: true,
    });
    if (!yes) return;
    const backup = allCommands.map((x) => ({ ...x }));
    const i = allCommands.findIndex((x) => x.id === c.id);
    if (i >= 0) allCommands.splice(i, 1);
    const user = collectUserCommands();
    const res = await callApi(api.save_commands(user));
    if (!res || !res.ok) {
      allCommands = backup.map((x) => ({ ...x }));
      pushStatus("err", "⚠ 删除失败（可重试）");
      return;
    }
    renderAllWs();
  }

  // 复制（克隆）命令：用现有数据预填编辑弹窗，另起新 id，保存即成一条新命令
  function duplicateCmd(c) {
    if (!c) return;
    const clone = {
      id: "",  // 空 id = 新建
      name: c.name + " 副本",
      labels: (c.labels || []).slice(),
      commands: (c.commands || []).map((e) => ({ ...e })),
      inputOnly: !!c.inputOnly,
      // 配色一起复制：副本通常是为了「同色系再来一条」，不带上就得重选
      bg: c.bg,
      fg: c.fg,
    };
    openCmdEdit(clone);
  }

  /* ---------------- 命令导入 / 导出（备份 & 分享） ---------------- */

  // 导出：拉取用户命令 JSON，展示在弹窗里，可复制或落盘为文件
  async function exportCmd() {
    if (!api || !api.export_commands) return;
    const data = await callApi(api.export_commands());
    if (!data || !data.ok) {
      pushStatus("err", "⚠ 导出失败：" + ((data && data.reason) || "未知"));
      return;
    }
    const text = JSON.stringify(data.commands || [], null, 2);
    els.cmdExportText.value = text;
    els.cmdExportModal.classList.remove("hidden");
  }
  function closeCmdExport() { els.cmdExportModal.classList.add("hidden"); }
  async function copyExport() {
    const text = els.cmdExportText.value || "";
    try {
      await navigator.clipboard.writeText(text);
      pushStatus("ok", "✓ 已复制到剪贴板");
    } catch (e) {
      // 回退：选中文本由用户手动复制（pywebview 某些内核无剪贴板 API）
      els.cmdExportText.removeAttribute("readonly");
      els.cmdExportText.focus(); els.cmdExportText.select();
      try { document.execCommand("copy"); pushStatus("ok", "✓ 已复制（兼容模式）"); }
      catch (e2) { pushStatus("warn", "请手动选中复制"); }
      els.cmdExportText.setAttribute("readonly", "");
    }
  }
  async function saveExportFile() {
    if (!api || !api.export_commands_save) return;
    const data = await callApi(api.export_commands_save());
    if (!data || !data.ok) {
      pushStatus("err", "⚠ 保存失败：" + ((data && data.reason) || "未知"));
      return;
    }
    pushStatus("ok", "✓ 已导出到：" + data.path);
    // 保存成功：toast 轻提示 + 关闭弹窗（不再自动打开导出文件，避免多弹一个窗口）
    showToast("ok", "✓ 已保存到文件");
    closeCmdExport();
  }

  // 导入：优先走后端原生文件对话框（默认定位程序目录），否则降级为本地文件输入
  async function importCmdFromDialog() {
    if (!api) return;
    if (api.import_commands_dialog) {
      const data = await callApi(api.import_commands_dialog());
      if (!data || !data.ok) {
        // 用户取消选择（reason=cancelled）不提示；其它错误给出提示
        if (data && data.reason && data.reason !== "cancelled") {
          pushStatus("err", "⚠ 导入失败：" + data.reason);
        }
        return;
      }
      await reloadCommands();
      pushStatus("ok", "✓ 已导入（新增 %d 条，共 %d 条）"
        .replace("%d", data.added).replace("%d", data.total));
      return;
    }
    // 降级：不支持原生对话框时退回浏览器文件选择
    if (els.cmdImportFile) els.cmdImportFile.click();
  }

  // 导入：读取本地 JSON 文件，合并回写；支持列表 / {commands:[...]} / JSON 字符串
  async function importCmdFromFile(file) {
    if (!file) return;
    if (!api || !api.import_commands) return;
    let text;
    try { text = await file.text(); }
    catch (e) {
      // 老内核无 file.text()，回退 FileReader
      text = await new Promise((res, rej) => {
        const r = new FileReader();
        r.onload = () => res(r.result || ""); r.onerror = rej;
        r.readAsText(file);
      });
    }
    const data = await callApi(api.import_commands(text));
    if (!data || !data.ok) {
      pushStatus("err", "⚠ 导入失败：" + ((data && data.reason) || "未知"));
      return;
    }
    // 重新拉取最新命令列表（保证内置默认 + 导入结果一致）
    await reloadCommands();
    pushStatus("ok", "✓ 已导入（新增 %d 条，共 %d 条）"
      .replace("%d", data.added).replace("%d", data.total));
  }

  // 重新从后端加载命令（导入 / 外部改动后刷新）
  async function reloadCommands() {
    if (!api || !api.load_commands) return;
    const data = await callApi(api.load_commands());
    if (data && data.ok && Array.isArray(data.commands)) {
      allCommands = data.commands;
      renderAllWs();
    }
  }

  /* 快捷指令点击：
      * inputOnly（electerm 仅输入模式）—— 只把命令文本填进指令输入框，
        由用户确认后手动「执行」，不直接下发（防手滑直接跑危险/长命令）；
      * 其余 —— 直接下发，不再对命令内容做二次确认。 */
  function runQuickCommand(c, wsId) {
    if (c && c.inputOnly) { fillCmdInput(c, wsId); return; }
    callApi(api.run_command(c.id, (wsOf(wsId) || curWs()).id));
  }

  /* 仅输入模式：把命令文本并入输入框（多条子命令用 "; " 连接，PowerShell
     语句分隔符），聚焦输入框等用户确认。保留「保留输入内容」开关的语义——
     这里是用户主动点击填入，不受该开关影响。 */
  function fillCmdInput(c, wsId) {
    const ws = wsOf(wsId) || curWs();
    const text = (c.commands || []).map((e) => e.command).filter(Boolean).join("; ");
    if (!text) { pushStatus("warn", "⚠ 该命令没有可填入的文本"); return; }
    if (!ws || !ws.inputEl) return;
    ws.inputEl.value = text;
    if (ws.inputClearEl) ws.inputClearEl.hidden = !ws.inputEl.value;
    ws.inputEl.focus();
    pushStatus("info", "⌨ 已填入输入框（仅输入模式，确认后点「执行」）：" + c.name);
  }

  function clearCmdFilter(ws) {
    ws = ws || curWs();
    if (!ws) return;
    if (ws.filterEl) ws.filterEl.value = "";
    if (ws.clearFilterBtn) ws.clearFilterBtn.hidden = true;   // 清完立即隐藏 clear-x
    ws.tags.clear();
    renderCmdTags(ws);
    applyCmdFilter(ws);
    // 清空也要落盘，否则下次启动过滤词又冒出来（用户会以为没清掉）。
    // 只记默认工作区的那一份：多个 tab 各存一个过滤词进 config.json 交叉覆盖，
    // 重启后谁也恢复不成自己原本的样子，不如只保定一个。
    if (ws.id === "w1") persistPref("cmd_filter", "");
  }

  function runInput(ws) {
    ws = ws || curWs();
    if (!ws || !ws.inputEl) return;
    const text = ws.inputEl.value.trim();
    if (!text) return;
    callApi(api.run_custom(text, ws.id));
    // 命令历史（跨工作区共享、落盘）：每次执行后推入数组，↑↓ 翻历史时用。
    // 紧邻重复不重复入队（否则连发 10 次 adb devices 会让历史里全是一样的）。
    _pushCmdHistory(text);
    // 翻历史状态复位：Enter 执行后下次按 ↑ 应该回到「最新一条」。
    ws._histIdx = -1;
    ws._histDraft = "";
    // 「保留输入内容」勾选项（默认开启）：
    //  * 开启 —— 执行后保留输入框内容，方便改几个字再重发（长命令尤其顺手）；
    //  * 关闭 —— 每次执行后清空输入框，适合连发一条条不同的命令。
    // 命令文本已在上面捕获并下发，此时清空不影响本次执行。
    if (ws.keepEl && !ws.keepEl.checked) {
      ws.inputEl.value = "";
      if (ws.inputClearEl) ws.inputClearEl.hidden = true;
    }
  }

  /* ---------------- 指令台：↑↓ 翻历史 + Tab 补全 ----------------
     ↑↓：每个工作区各自记 _histIdx / _histDraft，草稿在翻出第一条之前原样保存、
     下键翻过最新一条后恢复。跨工作区共享的是 cmdHistory 数组本身（落盘）。
     dir 是 _histIdx 的增量（不是按键方向）：+1 = 往更早翻（上键），
     -1 = 往更新翻（下键）；_histIdx=0 对应最新一条，-1 对应草稿。
     Tab：只做「第一词命令名补全」，候选来自 BUILTIN_CMD_FIRST_WORDS + 用户卡片里
     的命令。连续 Tab 在同一前缀下循环候选；前缀一变重置循环。 */
  function _cmdHistoryNav(ws, dir) {
    if (!ws || !ws.inputEl || !cmdHistory.length) return;
    _loadCmdHistory();
    // 翻之前先原样保存草稿（还没存过 / 位置刚被重置时）
    if (ws._histIdx < 0) ws._histDraft = ws.inputEl.value;
    ws._histIdx = Math.min(cmdHistory.length - 1, ws._histIdx + dir);
    if (ws._histIdx < -1) ws._histIdx = -1;
    if (ws._histIdx < 0) {
      // ↓ 越过最新一条：回到用户原来的草稿
      ws.inputEl.value = ws._histDraft;
    } else {
      ws.inputEl.value = cmdHistory[cmdHistory.length - 1 - ws._histIdx];
    }
    if (ws.inputClearEl) ws.inputClearEl.hidden = !ws.inputEl.value;
    // 循环 Tab 补全的前缀也跟着翻历史重置：翻完再按 Tab 应该从新前缀重新补全
    ws._tabCycleIdx = -1;
    ws._tabCyclePrefix = ws.inputEl.value.trim();
  }

  function _collectCmdCompletions(prefix) {
    // 候选来源：① BUILTIN_CMD_FIRST_WORDS 里的 adb/PowerShell 命令
    //          ② allCommands 里用户卡片的命令（label / name / 每条 .command 首部词）
    //          ③ cmdHistory 里敲过的命令（可能有用户自己定义的、上面两类没有的）
    const p0 = (prefix || "").toLowerCase();
    const seen = new Set();
    const out = [];
    function push(x) {
      const v = (x || "").trim();
      if (!v) return;
      if (seen.has(v)) return;
      seen.add(v);
      out.push(v);
    }
    // ① 内置 adb / PowerShell 命令名（前缀匹配）
    BUILTIN_CMD_FIRST_WORDS.forEach((c) => {
      if (!p0 || c.toLowerCase().startsWith(p0)) push(c);
    });
    // ② 用户卡片里的命令名
    (allCommands || []).forEach((c) => {
      if (!c || !c.name) return;
      if (!p0 || c.name.toLowerCase().startsWith(p0)) push(c.name);
      (c.commands || []).forEach((e) => {
        const first = ((e && e.command) || "").trim().split(/\s+/)[0];
        if (first && (!p0 || first.toLowerCase().startsWith(p0))) push(first);
      });
    });
    // ③ 历史里敲过的（去重 + 前缀匹配）
    cmdHistory.forEach((h) => {
      const first = (h || "").trim().split(/\s+/)[0];
      if (first && (!p0 || first.toLowerCase().startsWith(p0))) push(first);
    });
    out.sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base" }));
    return out;
  }

  function _cmdTabComplete(ws, shiftBackward) {
    if (!ws || !ws.inputEl) return false;
    const val = ws.inputEl.value;
    // 第一词才走本地命令名补全；参数位交给后端的路径补全（_cmdPathTab）
    const firstSpace = val.search(/\s/);
    const firstWord = (firstSpace < 0 ? val : val.slice(0, firstSpace));
    if (/\s/.test(firstWord)) return false;          // 第一词含空格，说明已经在补参数
    const candidates = _collectCmdCompletions(firstWord);
    if (!candidates.length) return false;
    // 连续 Tab 循环：按原始前缀重置；Shift+Tab 反向
    if (ws._tabCyclePrefix !== firstWord.toLowerCase()) {
      ws._tabCycleIdx = -1;
      ws._tabCyclePrefix = firstWord.toLowerCase();
    }
    if (shiftBackward) ws._tabCycleIdx -= 1;
    else ws._tabCycleIdx += 1;
    if (ws._tabCycleIdx >= candidates.length) ws._tabCycleIdx = 0;
    if (ws._tabCycleIdx < 0) ws._tabCycleIdx = candidates.length - 1;
    const picked = candidates[ws._tabCycleIdx];
    ws.inputEl.value = picked + val.slice(firstWord.length);
    if (ws.inputClearEl) ws.inputClearEl.hidden = !ws.inputEl.value;
    // 补全完还在第一词范围：再按一次 Tab 继续循环
    return true;
  }

  /* 参数位（含 cd 的路径）补全：调后端 cmd_complete 列本地文件/目录。
     异步：keydown 里必须先 preventDefault 拦住焦点移动，等结果回来再回写。
     连续 Tab 在同一 token 前缀下循环已取回的候选，不重复打后端。 */
  async function _cmdPathTab(ws, shiftBackward) {
    if (!ws || !ws.inputEl || !api || typeof api.cmd_complete !== "function") return false;
    const val = ws.inputEl.value;
    const cursor = ws.inputEl.selectionStart == null ? val.length : ws.inputEl.selectionStart;
    // 同一 token 前缀 + 已有候选：直接循环，不再请求后端
    if (ws._pathToken === val.slice(0, cursor) && ws._pathItems && ws._pathItems.length) {
      if (shiftBackward) ws._pathIdx -= 1; else ws._pathIdx += 1;
      if (ws._pathIdx >= ws._pathItems.length) ws._pathIdx = 0;
      if (ws._pathIdx < 0) ws._pathIdx = ws._pathItems.length - 1;
      _cmdApplyPathPick(ws, val, cursor, ws._pathItems[ws._pathIdx]);
      return true;
    }
    const res = await callApi(api.cmd_complete(val, cursor, ws.id), 5);
    if (!res || !res.ok || !res.is_path || !res.items || !res.items.length) {
      return false;
    }
    ws._pathStart = res.start;          // token 起点（后端算，含引号路径也准）
    ws._pathToken = val.slice(0, cursor);
    ws._pathItems = res.items;
    ws._pathIdx = shiftBackward ? res.items.length - 1 : 0;
    _cmdApplyPathPick(ws, val, cursor, res.items[ws._pathIdx]);
    return true;
  }

  function _cmdApplyPathPick(ws, val, cursor, picked) {
    // 后端返回的 start 是 token 起点；替换 [start, cursor) 区间，光标前后的内容原样保留
    const s = ws._pathStart == null ? cursor : ws._pathStart;
    const newVal = val.slice(0, s) + picked + val.slice(cursor);
    ws.inputEl.value = newVal;
    const pos = s + picked.length;
    try { ws.inputEl.setSelectionRange(pos, pos); } catch (_) { /* 非 text input */ }
    if (ws.inputClearEl) ws.inputClearEl.hidden = !newVal;
    // 光标移到新 token 末尾，下一轮 Tab 的 val.slice(0,cursor) 要跟着更新
    ws._pathToken = newVal.slice(0, pos);
  }

  /* ---------------- Logcat ---------------- */
  function _newLcBuf() {
    // baseT/baseE：清空基线（见 onLogcat 的 clear 分支）。null = 未清空过，
    // 计数直接用后端会话累计值。
    return { lines: [], total: 0, exc: 0, baseT: null, baseE: null };
  }
  function _resetLcBuf(prev) {
    // 清空后计数从零起算。后端 logcat_clear 只推事件、worker 的 total/exc
    // 是**会话累计值**且不会归零 —— 若清空后直接拿 append 里的累计 total
    // 回填计数，第一条新日志一到，计数就跳回清空前的数字（视图空了、计数
    // 却很大，自相矛盾）。故清空时把「清空那一刻的累计值」记成基线，之后
    // 显示值 = 累计值 - 基线。基线本身也是累计口径：二次清空时用
    // base + total 还原累计值再记新基线。
    const cumT = prev ? ((prev.baseT || 0) + (prev.total || 0)) : 0;
    const cumE = prev ? ((prev.baseE || 0) + (prev.exc || 0)) : 0;
    const b = _newLcBuf();
    b.baseT = cumT || null;
    b.baseE = cumE || null;
    return b;
  }
  function lcBuffersFor(serial) {
    if (!lcBuffers[serial]) lcBuffers[serial] = _newLcBuf();
    return lcBuffers[serial];
  }
  function onLogcat(p) {
    const serial = p.serial;
    if (p.status === "clear") {
      lcBuffers[serial] = _resetLcBuf(lcBuffers[serial]);
      clearLcQueue();
    }
    if (p.status === "append") {
      // 会话已结束（点了停止 / 设备被移除 / 启动失败回滚）后的在途 append：
      // 直接丢弃。它们属于死会话，继续入队只会让「停止」迟迟停不下来。
      if (lcDropping && serial === lcSerial) return;
      const buf = lcBuffersFor(serial);
      const lines = p.lines || [];
      for (const ln of lines) buf.lines.push(ln);
      // 累计值优先信任后端（后端按整段统计，前端收到的可能只是被过滤/截断的部分）：
      // 只在后端没给值时才在前端累加。否则「异常数」会永远停在 0——因为本批行
      // 里的 exc 标记可能全为 false，而后端统计的异常在更早的批次里。
      // 有清空基线时显示「清空后」的计数（见 _resetLcBuf）：后端 total 不会因
      // 清空归零，直接回填会让计数跳回清空前的数字。
      if (p.total != null) {
        buf.total = buf.baseT != null ? Math.max(0, p.total - buf.baseT) : p.total;
      } else {
        buf.total += lines.length;
      }
      if (p.exc != null) {
        buf.exc = buf.baseE != null ? Math.max(0, p.exc - buf.baseE) : p.exc;
      } else {
        for (const ln of lines) if (ln.exc) buf.exc += 1;
      }
      if (buf.lines.length > LC_MAX_LINES)
        buf.lines.splice(0, buf.lines.length - LC_MAX_LINES);
      // 增量追加：入队后分帧渲染，避免一次插上千行形成长任务（卡顿主因）
      if (serial === lcSerial) {
        enqueueLogcatLines(p.lines || []);   // 分帧渲染，计数在帧里统一刷新
        return;
      }
    }
    // 会话类事件的按钮态：只反映**当前监控设备**（lcSerial）的会话。设备移除
    // 回收 / 双监控竞态下，后台设备的 stopped/running/error 也会推过来 ——
    // 无条件更新会把前台正在监控的界面错误拨回「空闲」（停止按钮禁用，但
    // 日志还在滚），再把新一轮 running 拨回「采集中」的闪烁也随之而来。
    // lcSerial 为 null 时维持旧行为（事件流即真相）：界面从未锁定设备，来什么
    // 就显示什么。pushStatus 提示始终照发（哪台设备出问题用户都该知道）。
    const isBg = lcSerial != null && serial !== lcSerial;
    if (p.status === "running") {
      if (serial === lcSerial) lcDropping = false;
      if (!isBg) {
        els.lcStatus.textContent = "采集中…"; setLcRunning(true);
      }
    }
    if (p.status === "stopped") {
      // stopped 时清掉待渲染队列并打上丢弃开关 —— 设备被移除强停（无点击）
      // 的路径也靠它即时收住渲染机。「丢弃开关」仍严格按 serial === lcSerial：
      // lcSerial 为 null（从未锁定设备）时是 stale 的死会话行，不该因它开门。
      if (serial === lcSerial) lcDropping = true;
      if (!isBg) {
        clearLcQueue();
        els.lcStatus.textContent = "空闲"; setLcRunning(false);
      }
    }
    if (p.status === "error") {
      if (serial === lcSerial) lcDropping = true;
      if (!isBg) {
        els.lcStatus.textContent = "错误"; setLcRunning(false);
      }
      pushStatus("err", "⚠ " + (p.text || "logcat 错误"));
    }
    updateLcCounter(serial);
  }

  /* ---------------- Logcat 监控态 ----------------
     采集中把「停止」按钮切成红色实心并带轻微呼吸光晕，空闲时恢复默认样式。
     disabled 与配色一并在这里收口，避免红底灰字/状态不同步。 */
  function setLcRunning(running) {
    lcRunning = running;
    els.lcStop.disabled = !running;
    els.lcStart.disabled = running;
    els.lcStop.classList.toggle("danger", running);
    els.lcStop.classList.toggle("live", running);
    // 开工/收工都重算 pkg: 的定时解析（停机后不必再起 adb 子进程刷 pid）
    syncLcPkgTimer();
    // 开工这一下强制重解析：停机期间应用可能已经重启过，缓存里的 pid 早失效了，
    // 等 5 秒定时器才第一次解析的话，刚点开始会先看到一段「命中 0 行」。
    if (running) lcRefreshPkgPids(true);
  }

  /* 过滤表达式（与后端 core/logcat.py 的 split_filter_terms / match_filter
     同一套语义，改规则必须两处同步）：
       空格分隔 = AND；- 前缀 = 排除；
       tag:/msg:/pid:/tid:/level:/pkg: 指定字段；无前缀 = 整行原文包含。 */
  const LC_FILTER_FIELDS = ["tag:", "msg:", "pid:", "tid:", "level:", "pkg:"];
  // 「设备 + 包名」-> [pid...]，由后端 adb shell pidof 解析后缓存。pid 会随应用
  // 重启变化，所以监控中每 PKG_PID_REFRESH_MS 重新解析一次（见 lcRefreshPkgPids）。
  // 必须带上设备序列号：同一包名在不同设备上的 pid 毫无关系，只按包名缓存会在
  // 切换设备后拿上一台设备的 pid 去过滤，界面显示 0 行且看起来像过滤坏了。
  let lcPkgPids = {};
  let lcPkgTimer = null;
  // 已经提示过「这个包没解析到 pid」的「设备 + 包名」：pid 每 5 秒重解析一次，
  // 不去重的话状态栏会被同一句警告刷屏。
  let lcPkgEmptyWarned = {};
  const PKG_PID_REFRESH_MS = 5000;

  function lcPkgPidKey(serial, name) {
    return (serial || "") + "\n" + name;
  }

  function lcSplitTerms(kw) {
    const out = [];
    String(kw || "").trim().split(/\s+/).forEach((raw) => {
      if (!raw) return;
      const neg = raw.length > 1 && raw.charAt(0) === "-";
      const term = neg ? raw.slice(1) : raw;
      if (term) out.push({ neg: neg, term: term });
    });
    return out;
  }
  function lcMatchTerm(ln, term) {
    const low = String(term).toLowerCase();
    for (let i = 0; i < LC_FILTER_FIELDS.length; i++) {
      const p = LC_FILTER_FIELDS[i];
      if (low.indexOf(p) !== 0) continue;
      const pat = low.slice(p.length);
      if (!pat) return true;
      if (p === "tag:") return String(ln.tag || "").toLowerCase().indexOf(pat) >= 0;
      if (p === "msg:") return String(ln.msg || "").toLowerCase().indexOf(pat) >= 0;
      if (p === "pid:") return String(ln.pid || "") === pat;
      if (p === "tid:") return String(ln.tid || "") === pat;
      if (p === "level:") return pat.indexOf(String(ln.level || "").toLowerCase()) >= 0;
      if (p === "pkg:") {
        const pids = lcPkgPids[lcPkgPidKey(lcSerial, pat)] || [];
        return pids.indexOf(String(ln.pid || "")) >= 0;
      }
    }
    // 无前缀：整行原文（与旧行为一致，覆盖 tag/msg 之外的字段）
    return String(ln.raw || "").toLowerCase().indexOf(low) >= 0;
  }
  // 单行是否通过当前过滤条件（与全量重建共用判定）。
  // 各维度是 AND 联合：级别 ∩ 仅异常 ∩ 按包(pid 集合) ∩ 关键词 terms。
  // 按包是**独立维度**（f.pkgPids），不再占用关键词框——这样用户能在选定
  // 某个 app 后，继续在关键词框自由填词，形成「固定 app 内再筛关键词」。
  function linePassesFilter(ln, f) {
    if (!ln.level) return true;                 // 非 threadtime 行始终保留（纯文本）
    if (!f.levels.includes(ln.level)) return false;
    if (f.onlyExc && !ln.exc) return false;
    // 按包维度：null = 未按包；空数组 = 包没解析到 pid（0 命中，与 pkg: term 一致）
    if (f.pkgPids && f.pkgPids.indexOf(String(ln.pid || "")) < 0) return false;
    for (let i = 0; i < f.terms.length; i++) {
      const t = f.terms[i];
      const ok = lcMatchTerm(ln, t.term);
      if (t.neg ? ok : !ok) return false;
    }
    return true;
  }
  function makeLineNode(ln) {
    const d = document.createElement("div");
    if (!ln.level) {
      d.className = "lc-line raw"; d.textContent = ln.raw;
    } else {
      d.className = "lc-line lv_" + ln.level + (ln.exc ? " exc" : "");
      d.textContent = ln.raw;
    }
    return d;
  }
  /* 分帧渲染队列
     一次 take_events 可能带回上千行（logcat 启动瞬间尤其多）。若在同一个 tick
     里把它们全部插入 DOM，就会形成几百毫秒的长任务，主线程被独占 —— 这正是
     「一开始监控，滚动就没反应」的直接原因。这里把行压进队列，每帧只渲染
     一小批，帧与帧之间把主线程还给浏览器去处理滚动和输入。 */
  let lcQueue = [];
  let lcFrameId = null;
  let lcFrameIsRaf = false;

  function enqueueLogcatLines(lines) {
    if (!lines || !lines.length) return;
    for (let i = 0; i < lines.length; i++) lcQueue.push(lines[i]);
    if (lcQueue.length > LC_QUEUE_MAX)
      lcQueue.splice(0, lcQueue.length - LC_QUEUE_MAX);
    scheduleLcFrame();
  }
  function scheduleLcFrame() {
    if (lcFrameId !== null) return;
    const step = () => {
      lcFrameId = null;
      if (!lcQueue.length) { updateLcCounter(lcSerial); return; }
      const n = Math.min(lcQueue.length, LC_PER_FRAME);
      appendLogcatLines(lcQueue.splice(0, n));
      if (els.lcAuto.checked) scheduleLcScroll();
      // 还有积压就继续排下一帧，不在这里一口气干完
      if (lcQueue.length) scheduleLcFrame();
      else updateLcCounter(lcSerial);
    };
    if (window.requestAnimationFrame) {
      lcFrameIsRaf = true;
      lcFrameId = window.requestAnimationFrame(step);
    } else {
      lcFrameIsRaf = false;
      lcFrameId = setTimeout(step, 16);
    }
  }
  function clearLcQueue() {
    lcQueue.length = 0;
    if (lcFrameId === null) return;
    if (lcFrameIsRaf && window.cancelAnimationFrame) window.cancelAnimationFrame(lcFrameId);
    else if (!lcFrameIsRaf) clearTimeout(lcFrameId);
    lcFrameId = null;
  }

  // 续行是否应随当前过滤保留：非 threadtime 行（无 level）跟随最近一条主行的
  // 判定；adb banner（"--------- beginning of xxx"）是元信息，不是任何日志的
  // 续行，始终保留。主行本身则正常走 linePassesFilter。
  // f.lastKept 在遍历中更新，跨批次由 lcLastMainKept 承接（见下）。
  function lcLineVisible(ln, f) {
    if (!ln.level) {
      const raw = String(ln.raw || "");
      // adb 自己的分隔/标题行：始终透传，不参与过滤也不影响主行状态
      if (/^\s*-{5,}\s+beginning of\s/.test(raw)) return true;
      // 过滤视图里，纯空行是纯粹的噪音（多行日志折行 / 消息里的空串），
      // 不含任何可搜信息却把真正的匹配行冲散。有过滤词时一律隐藏。
      if (f.kw && !raw.trim()) return false;
      return f.lastKept;
    }
    const pass = linePassesFilter(ln, f);
    f.lastKept = pass;
    return pass;
  }
  // 增量渲染：把新行（已按当前过滤）追加到视图末尾，超出上限从头部裁剪
  function appendLogcatLines(lines) {
    const f = currentLcFilter();
    f.lastKept = lcLastMainKept;   // 承接上一批最后一条主行的过滤结果
    const frag = document.createDocumentFragment();
    let added = 0;
    for (const ln of lines) {
      if (!lcLineVisible(ln, f)) continue;
      frag.appendChild(makeLineNode(ln));
      added++;
    }
    lcLastMainKept = f.lastKept;   // 留给下一批续行判定
    if (added === 0) return;
    const view = els.lcView;
    view.appendChild(frag);
    // 只有「自动滚动」开启时才裁剪视图：用户取消勾选就是在回看历史，此时
    // 删头部节点会让内容凭空消失、视图整体上跳——现场表现为「没勾自动滚动，
    // 日志到一定量还是自己滚」，根因不是滚动而是固定 DOM 上限在清理旧行。
    // 回看态保留全部节点，直到筛选变更 / 手动清空 / 切换设备等重建。
    if (!els.lcAuto.checked) return;
    const over = view.childElementCount - LC_VIEW_MAX;
    if (over <= 0) return;
    // 框选期间同样要补偿：选区存在时强滚已让路，trim 掉头部行若不补位置，
    // 视图会整体上跳、选区跟着错位。
    const keepPos = lcHasSelection();
    const before = keepPos ? view.scrollHeight : 0;
    trimHead(view, LC_VIEW_MAX);
    // 用 scrollHeight 差值一次性补偿，避免逐行读 offsetHeight 造成的强制同步布局
    if (keepPos) {
      const delta = before - view.scrollHeight;
      if (delta > 0) view.scrollTop = Math.max(0, view.scrollTop - delta);
    }
  }
  // 视图内是否存在未折叠选区（用户正在/已经框选日志）。自动滚动必须给它让路：
  // 否则每个 append 都把视图拽到底，拖选时内容一直往下跑，根本选不中。选区
  // 一出现就停止强滚；用户点空白处取消选区后，自动滚动自然恢复。
  function lcHasSelection() {
    const sel = window.getSelection && window.getSelection();
    return !!(sel && !sel.isCollapsed && sel.anchorNode
      && els.lcView.contains(sel.anchorNode));
  }
  // 用 rAF 合并滚动请求，避免每个 append 事件都触发布局
  let lcScrollScheduled = false;
  function scheduleLcScroll() {
    if (lcScrollScheduled) return;
    lcScrollScheduled = true;
    const doScroll = () => {
      lcScrollScheduled = false;
      if (els.lcAuto.checked && !lcHasSelection()) {
        els.lcView.scrollTop = els.lcView.scrollHeight;
      }
    };
    if (window.requestAnimationFrame) window.requestAnimationFrame(doScroll);
    else setTimeout(doScroll, 16);
  }
  function updateLcCounter(serial) {
    // 没有缓冲（切设备 / 设备消失 / 清空）时也必须把计数刷成 0：视图已经空了，
    // 计数却留着上一台的「行数/异常」，与眼前的空视图自相矛盾。
    const buf = lcBuffers[serial];
    let text = "行数: " + (buf ? buf.total : 0)
      + " · 异常: " + (buf ? buf.exc : 0);
    // 关键字过滤时附上命中数：让用户知道「有 N 行匹配」，过滤没反应时至少能
    // 看出是「搜到了 0 行」还是「界面卡住」，而不是对着空视图发懵。
    if (lcFilterHits != null) {
      text += " · 命中: " + lcFilterHits;
    }
    els.lcCounter.textContent = text;
  }
  function currentLcFilter() {
    const kw = (els.lcFilter.value || "");
    const levels = Array.from(els.lcLevels.querySelectorAll("input:checked"))
      .map((c) => c.value);
    const onlyExc = els.lcOnlyExc.checked;
    // 按包独立维度：从 lcPkgCurrent 派生 pid 集合。与关键词框里的 pkg: term
    // 共用同一份 lcPkgPids 缓存，两者可同时存在并各自 AND。
    let pkgPids = null;
    if (lcPkgCurrent && lcSerial) {
      const key = lcPkgPidKey(lcSerial, lcPkgCurrent.toLowerCase());
      const cached = lcPkgPids[key];
      pkgPids = Array.isArray(cached) ? cached : [];
    }
    return { kw: kw, terms: lcSplitTerms(kw), levels, onlyExc, pkgPids };
  }
  // 表达式里出现 pkg: 时，先把包名解析成 pid 再重渲染；已解析的直接复用缓存。
  // 只解析「尚未解析过」的包，避免每次击键都起一遍 adb 子进程。
  function lcPkgNamesToResolve(terms) {
    const out = [];
    terms.forEach((t) => {
      const low = t.term.toLowerCase();
      if (low.indexOf("pkg:") !== 0) return;
      const name = low.slice(4).trim();
      if (name && lcPkgPids[lcPkgPidKey(lcSerial, name)] === undefined
          && out.indexOf(name) < 0) {
        out.push(name);
      }
    });
    return out;
  }
  // 解析结果**合并**进缓存（并集），不覆盖。应用重启后 pid 会变：旧 pid 的
  // 历史行仍属于这个包，若被新 pid 覆盖，renderLogcat 全量重建时会用新 pid
  // 过滤整个缓冲、把这些历史行全部抹掉——用户长时间后台回来就看到「日志被
  // 清空、计数却很大」的矛盾。故按「本次会话内该包用过的所有 pid」保留。
  // 解析为空（包没在跑 / 设备读不到进程）时在状态栏说明一次，否则界面上只有
  // 「命中 0 行」，用户会以为过滤表达式写坏了。
  function lcApplyPkgPids(serial, name, pids) {
    const key = lcPkgPidKey(serial, name);
    const prev = Array.isArray(lcPkgPids[key]) ? lcPkgPids[key] : [];
    let merged = Array.from(new Set(prev.concat(pids || []).map(String)));
    // 上限保护：应用反复重启时 pid 可能累积很多，保留最近若干个即可（更早的
    // 历史行本就会被 LC_MAX_LINES 环形缓冲裁掉，留着只会拖慢每行匹配）。
    if (merged.length > LC_PKG_PID_KEEP_MAX)
      merged = merged.slice(merged.length - LC_PKG_PID_KEEP_MAX);
    // 返回是否真的变了：定时 pid 刷新在包没重启时结果不变，调用方不该每 5 秒
    // 全量重建一次视图——那会把回看中的旧日志按 LC_RENDER_CAP 裁掉（用户明明
    // 没有改筛选，界面却「自己清理」了）。
    const changed = merged.length !== prev.length
      || merged.some((v, i) => v !== prev[i]);
    lcPkgPids[key] = merged;
    if (merged.length) { delete lcPkgEmptyWarned[key]; return changed; }
    // 已切到别的设备：先不提示，等切回来那一轮再提示（否则提示与界面上的设备不符）
    if (serial !== lcSerial || lcPkgEmptyWarned[key]) return changed;
    lcPkgEmptyWarned[key] = true;
    pushStatus("warn", "⚠ 没找到包 " + name + " 的运行中进程"
              + "（按包过滤将显示 0 行）");
    return changed;
  }
  // forceAll：定时刷新专用——重解析**所有**生效包名（不只是缓存为空的）。
  // 应用重启后 pid 会变，必须周期性重新 pidof 才能发现新 pid；结果由
  // lcApplyPkgPids 合并进缓存，旧 pid 的历史行不丢、新 pid 的新行也能进来。
  function lcRefreshPkgPids(force, forceAll) {
    if (!lcSerial) return;
    const serial = lcSerial;          // 固定本次请求对应的设备，供迟到响应比对
    // 待解析来源有两条：关键词框里的 pkg: term（用户手写）+ 独立的按包维度。
    const names = lcPkgNamesToResolve(lcSplitTerms(els.lcFilter.value));
    if (lcPkgCurrent) {
      const name = lcPkgCurrent.toLowerCase();
      const key = lcPkgPidKey(serial, name);
      if (name && lcPkgPids[key] === undefined && names.indexOf(name) < 0) {
        names.push(name);
      }
    }
    if (force || forceAll) {
      // force：上次解析为空（包当时没跑）的也重来一次——重新启用过滤 / 切回
      // 这台设备 / 开始监控时，包可能已经起来了，不能因为缓存里躺着一个空
      // 数组就一直 0 行。
      // forceAll：连已有 pid 的也重解析（定时刷新发现重启后的新 pid）。
      const pkgNames = lcSplitTerms(els.lcFilter.value)
        .filter((t) => t.term.toLowerCase().indexOf("pkg:") === 0)
        .map((t) => t.term.toLowerCase().slice(4).trim());
      if (lcPkgCurrent) pkgNames.push(lcPkgCurrent.toLowerCase());
      pkgNames.forEach((name) => {
        const key = lcPkgPidKey(serial, name);
        const need = forceAll
          || (name && lcPkgPids[key] && !lcPkgPids[key].length);
        if (need && name && names.indexOf(name) < 0) names.push(name);
      });
    }
    if (!names.length) return;
    names.forEach((name) => {
      callApi(api.logcat_pidof(serial, name)).then((r) => {
        // 解析失败（设备忙 / 包没在跑）也记成空数组：否则每次重渲染都会
        // 重新发一遍请求，形成「一直在转圈」的假象。
        const changed = lcApplyPkgPids(serial, name,
                                       (r && Array.isArray(r.pids)) ? r.pids : []);
        // 迟到响应只入缓存，不重绘：此时界面已经切到别的设备了；pid 没变化
        // （包没重启）也不重绘，避免定时刷新把回看中的视图反复裁剪。
        if (changed && serial === lcSerial) renderLogcat();
      }).catch(() => {
        const changed = lcApplyPkgPids(serial, name, []);
        if (changed && serial === lcSerial) renderLogcat();
      });
    });
  }
  // 监控中且「按包维度选中了包」或「表达式含 pkg:」时，按固定间隔重解析 pid
  // （应用重启后 pid 会变）。两条路径共用 lcPkgPids 缓存。
  function syncLcPkgTimer() {
    const hasPkg = !!lcPkgCurrent || lcSplitTerms(els.lcFilter.value).some(
      (t) => t.term.toLowerCase().indexOf("pkg:") === 0);
    if (!lcRunning || !hasPkg) {
      if (lcPkgTimer !== null) { clearInterval(lcPkgTimer); lcPkgTimer = null; }
      return;
    }
    if (lcPkgTimer === null) {
      lcPkgTimer = setInterval(() => {
        // 强制重解析所有生效包，结果**合并**进缓存。旧实现在这里 delete 当前
        // 设备的 pid 缓存，应用重启 pid 变化后旧 pid 全部丢失，renderLogcat 用
        // 新 pid 过滤整个历史缓冲 → 用户长时间后台回来看到「历史日志被清空」。
        // 合并语义（lcApplyPkgPids）保证旧 pid 历史 + 新 pid 新行都在。
        lcRefreshPkgPids(false, true);
      }, PKG_PID_REFRESH_MS);
    }
  }
  // 全量重建：仅用于过滤条件变更 / 切换设备 / 清空 / 初始化（增量追加以外的情形）
  // 过滤框尾部 clear-x：有内容才显示。所有值变化路径都要同步：
  // triggerLcFilter（右键填入 / 预设应用 / 点 × 清空）、input 事件（用户直接打字，
  // 立即同步、不等防抖）、以及纯赋值恢复（boot / 切 tab）。
  function syncLcFilterClear() {
    if (els.lcFilterClear) els.lcFilterClear.hidden = !(els.lcFilter && els.lcFilter.value);
  }
  function triggerLcFilter() {
    // 清掉防抖定时器 + 立即重渲染 + 落盘：右键菜单直接填入 tag:/pid: 时
    // 不能等 250ms 防抖才生效（用户会觉得"点了没反应"）。
    if (lcFilterTimer !== null) { clearTimeout(lcFilterTimer); lcFilterTimer = null; }
    syncLcFilterClear();
    persistPref("lc_keyword", els.lcFilter.value);
    // pkg: 条件先解析 pid 再渲染（否则第一次填进去会显示 0 行，随后才跳出来）
    lcRefreshPkgPids(true);
    syncLcPkgTimer();
    if (lcSerial) renderLogcat();
  }
  /* ---------------- 按包过滤：可搜索下拉（与性能监控「应用包名」同款交互） ----------------
     旧实现是原生 <select>：几百个包只能靠滚动条找，无法搜索。现在换成与性能
     监控一致的搜索面板——搜索框模糊匹配 + 列表点选 + 回车手输 + 刷新 + 计数。
     只换「挑包」的控件，过滤语义不变：选中后仍走 logcat_pidof 把 pid:/pkg:
     写进过滤框（多选 pid / 单 pid 两条分支与旧版完全一致）。
     - lcPkgCache: {serial, pkgs:[...]}，包列表来自 logcat_packages(serial,false)
       （第三方 + 系统全取，车机预置应用也能筛到）
     - lcPkgCurrent: 当前选中的包名（按钮显示用）
     - lcPkgAppliedTerm: 上次由下拉写进过滤框的 term（pid:N / pkg:name），
       供「（全部）」精确清除，不误删用户手写的其它条件 */
  const LC_PKG_ROWS_MAX = 300;
  let lcPkgCache = null;
  let lcPkgLoading = false;
  let lcPkgCurrent = "";
  let lcPkgAppliedTerm = "";

  function lcPkgRows() {
    if (!lcPkgCache) return [];
    const kw = ((els.lcPkgSearch && els.lcPkgSearch.value) || "").trim().toLowerCase();
    const out = [];
    (lcPkgCache.pkgs || []).forEach((pkg) => {
      const score = kw ? pkgFuzzyScore(kw, pkg.toLowerCase()) : 0;
      if (kw && score < 0) return;
      out.push({ pkg: pkg, score: score });
    });
    out.sort((a, b) => (b.score - a.score)
      || (a.pkg < b.pkg ? -1 : a.pkg > b.pkg ? 1 : 0));
    return out;
  }

  function syncLcPkgBtn() {
    if (!els.lcPkg || !els.lcPkgLabel) return;
    els.lcPkgLabel.textContent = lcPkgCurrent || "（全部）";
    els.lcPkg.classList.toggle("is-set", !!lcPkgCurrent);
    els.lcPkg.title = lcPkgCurrent
      ? "当前按包过滤：" + lcPkgCurrent + "（点击更换）"
      : "选择要过滤的包（支持模糊搜索，含系统应用）";
  }

  function renderLcPkgList() {
    if (!els.lcPkgList) return;
    const list = els.lcPkgList;
    list.innerHTML = "";
    const tip = (text) => {
      const d = document.createElement("div");
      d.className = "pkg-tip";
      d.textContent = text;
      list.appendChild(d);
    };
    const setCount = (text) => { if (els.lcPkgCount) els.lcPkgCount.textContent = text; };
    if (lcPkgLoading) { setCount(""); tip("正在读取设备上的应用…"); return; }
    if (!lcPkgCache) {
      setCount("");
      tip(lcSerial ? "点「刷新」读取设备上的应用" : "请先在左侧勾选一台设备");
      return;
    }
    const rows = lcPkgRows();
    setCount(rows.length
      ? ("共 " + rows.length + " 个"
         + (rows.length > LC_PKG_ROWS_MAX ? "，显示前 " + LC_PKG_ROWS_MAX : ""))
      : "无匹配");
    if (!rows.length) { tip("（无匹配应用，可直接回车使用输入的包名）"); return; }
    rows.slice(0, LC_PKG_ROWS_MAX).forEach((r) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "pkg-item" + (r.pkg === lcPkgCurrent ? " on" : "");
      item.dataset.pkg = r.pkg;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", r.pkg === lcPkgCurrent ? "true" : "false");
      const name = document.createElement("span");
      name.className = "pkg-item-n";
      name.textContent = r.pkg;
      item.appendChild(name);
      list.appendChild(item);
    });
  }

  // 拉包列表：设备确定后拉一次；force=true 用于「刷新」按钮。
  function loadLcPkgs(force) {
    if (!els.lcPkg) return;
    if (!lcSerial) {
      lcPkgCache = null; lcPkgLoading = false;
      syncLcPkgBtn(); renderLcPkgList();
      return;
    }
    if (!force && lcPkgCache && lcPkgCache.serial === lcSerial) {
      renderLcPkgList();
      return;
    }
    const serial = lcSerial;
    lcPkgLoading = true;
    renderLcPkgList();
    callApi(api.logcat_packages(serial, false)).then((r) => {
      lcPkgLoading = false;
      if (serial !== lcSerial) return;   // 期间又切了设备，丢弃过期结果
      const pkgs = (r && Array.isArray(r.packages)) ? r.packages : [];
      lcPkgCache = { serial: serial, pkgs: pkgs };
      renderLcPkgList();
    }).catch(() => {
      lcPkgLoading = false;
      if (serial !== lcSerial) return;
      lcPkgCache = null; renderLcPkgList();
    });
  }

  // 兼容原三处调用点（切设备 / tab prepare / 开始监控）：按当前设备刷新包列表
  function refreshLcPackages() { loadLcPkgs(false); }

  function openLcPkgPop() {
    if (!els.lcPkgPop) return;
    els.lcPkgPop.classList.remove("hidden");
    if (els.lcPkg) els.lcPkg.setAttribute("aria-expanded", "true");
    if (els.lcPkgSearch) { els.lcPkgSearch.value = ""; els.lcPkgSearch.focus(); }
    renderLcPkgList();
    loadLcPkgs(false);
  }
  function closeLcPkgPop() {
    if (!els.lcPkgPop || els.lcPkgPop.classList.contains("hidden")) return;
    els.lcPkgPop.classList.add("hidden");
    if (els.lcPkg) els.lcPkg.setAttribute("aria-expanded", "false");
  }

  // 选中一个包：作为**独立的筛选维度**记下包名 + 解析出的 pid 集合。
  // 不再写关键词框——关键词框留给自由输入，与按包 AND 联合（固定 app 内再筛词）。
  function applyLcPkg(name) {
    name = (name || "").trim();
    if (!name) return;
    if (!lcSerial) { pushStatus("warn", "请先在左侧勾选一台设备"); return; }
    const serial = lcSerial;
    callApi(api.logcat_pidof(serial, name)).then((r) => {
      const pids = (r && Array.isArray(r.pids)) ? r.pids : [];
      if (serial !== lcSerial) return;   // 迟到的解析结果不再覆盖当前选包
      if (!pids.length) {
        // 包没在跑：明确说出来，同时记下「已提示」，免得监控中的 5 秒重解析再补一句
        lcPkgEmptyWarned[lcPkgPidKey(serial, name.toLowerCase())] = true;
        pushStatus("warn", "⚠ 包 " + name + " 当前没有在运行（pid 为空），"
                  + "先把它启动起来再过滤");
      }
      // 单/多进程一律按「包名 -> pid 集合」缓存，过滤判定统一走集合匹配。
      lcApplyPkgPids(serial, name.toLowerCase(), pids);
      lcPkgCurrent = name;
      lcPkgAppliedTerm = "";             // 独立维度后不再有「写进过滤框的 term」
      syncLcPkgBtn();
      syncPresetSelection();             // 按包变了：与已选预设不再一致就置空下拉
      triggerLcFilter();
    }).catch(() => {});
  }

  // 回车：有匹配取最相关的一条；无匹配则当「手动输入的包名」直接解析
  function applyLcPkgTyped() {
    const raw = ((els.lcPkgSearch && els.lcPkgSearch.value) || "").trim();
    if (!raw) { closeLcPkgPop(); return; }
    const rows = lcPkgRows();
    applyLcPkg(rows.length ? rows[0].pkg : raw);
    closeLcPkgPop();
  }

  // 「（全部）」：清掉按包维度即可，关键词框里的自由输入一律不动。
  function clearLcPkg() {
    const had = !!lcPkgCurrent;
    lcPkgCurrent = "";
    lcPkgAppliedTerm = "";
    if (had) {
      syncPresetSelection();
      triggerLcFilter();
    }
    syncLcPkgBtn();
    closeLcPkgPop();
  }

  function bindLcPkgPicker() {
    if (!els.lcPkg || !els.lcPkgPop) return;
    syncLcPkgBtn();
    els.lcPkg.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (els.lcPkgPop.classList.contains("hidden")) openLcPkgPop();
      else closeLcPkgPop();
    });
    // 弹层内点击不冒泡到 document（否则「点选项」会先被外面的关闭逻辑吃掉）
    els.lcPkgPop.addEventListener("click", (ev) => ev.stopPropagation());
    document.addEventListener("click", closeLcPkgPop);
    if (els.lcPkgSearch) {
      els.lcPkgSearch.addEventListener("input", renderLcPkgList);
      els.lcPkgSearch.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") { ev.preventDefault(); applyLcPkgTyped(); }
        else if (ev.key === "Escape") { ev.preventDefault(); closeLcPkgPop(); }
      });
    }
    if (els.lcPkgList) {
      // 事件委托：列表可能有几百行，逐行绑监听会在每次重绘后堆积
      els.lcPkgList.addEventListener("click", (ev) => {
        const it = ev.target && ev.target.closest ? ev.target.closest(".pkg-item") : null;
        if (!it) return;
        applyLcPkg(it.dataset.pkg || "");
        closeLcPkgPop();
      });
    }
    if (els.lcPkgClear) els.lcPkgClear.addEventListener("click", clearLcPkg);
    if (els.lcPkgRefresh) els.lcPkgRefresh.addEventListener("click", () => loadLcPkgs(true));
  }
  function appendLcTerm(term) {
    // 追加到现有表达式末尾（不覆盖用户已写的条件）；已存在则不重复添加。
    const cur = (els.lcFilter.value || "").trim();
    const parts = cur ? cur.split(/\s+/) : [];
    if (parts.indexOf(term) >= 0) return;
    els.lcFilter.value = cur ? (cur + " " + term) : term;
    triggerLcFilter();
  }

  /* ---------------- 过滤预设 ----------------
     预设存的是**一整套筛选条件**：关键词(kw) + 按包(pkg) + 级别(levels) +
     仅异常(onlyExc)。这样选中一个预设就是「一键切换到那套组合」，各维度 AND 联合。
     落盘为 config.json 的 lc_presets（JSON 字符串，与 cmd_history 同一套约定：
     后端按未知键原样保留，不需要改 prefs 白名单）。
     兼容旧版：老预设只有 {name, kw}，pkg/levels/onlyExc 缺省 → 应用时那几项
     保持当前值不动（不会把用户的级别/按包清掉）。
     上限 30 条：防止误操作把配置文件撑大，也够覆盖日常场景。 */
  const LC_PRESET_MAX = 30;
  let lcPresets = [];        // [{ name, kw, pkg, levels, onlyExc }, ...]

  function _loadLcPresets(raw) {
    let list = [];
    try {
      const v = typeof raw === "string" && raw ? JSON.parse(raw) : [];
      if (Array.isArray(v)) list = v;
    } catch (_) { list = []; }   // 手改坏了就当没有，不让启动报错
    lcPresets = list.filter((p) => p && typeof p.name === "string"
      && p.name && typeof p.kw === "string").map((p) => ({
        name: p.name,
        kw: p.kw,
        pkg: typeof p.pkg === "string" ? p.pkg : "",
        levels: Array.isArray(p.levels) ? p.levels.slice() : null,
        onlyExc: typeof p.onlyExc === "boolean" ? p.onlyExc : null,
      })).slice(0, LC_PRESET_MAX);
    renderLcPresets();
    // 启动恢复：若当前**全部条件**恰好等于某个预设，把它选上（仅展示，不应用——
    // 各项条件本身已由 lc_keyword / lc_levels / lc_only_exc 分别恢复）。
    // 按包不跨启动持久化，故 pkg 项不参与启动匹配。
    const kw = (els.lcFilter.value || "").trim();
    const lv = levelsOf(els.lcLevels);
    const exc = !!els.lcOnlyExc.checked;
    const hit = lcPresets.findIndex((p) => p.kw.trim() === kw
      && (p.levels === null || p.levels.join(",") === lv.join(","))
      && (p.onlyExc === null || p.onlyExc === exc));
    if (hit >= 0) selectLcPreset(String(hit));
  }
  function _persistLcPresets() {
    persistPref("lc_presets", JSON.stringify(lcPresets));
  }
  // 当前全部筛选条件的快照（与预设结构一致）。按包不跨启动持久化，但运行中
  // 以 lcPkgCurrent 为准；关键词取输入框，级别取勾选，仅异常取勾选。
  function presetSnapshot() {
    return {
      kw: (els.lcFilter.value || "").trim(),
      pkg: lcPkgCurrent || "",
      levels: levelsOf(els.lcLevels),
      onlyExc: !!els.lcOnlyExc.checked,
    };
  }
  // 当前条件是否仍与某预设一致。旧预设缺省的维度（levels/onlyExc/pkg=null/"")
  // 视为「不约束」，避免老预设一加载就被判失配。
  function presetMatches(p) {
    if (!p) return false;
    const cur = presetSnapshot();
    if (p.kw.trim() !== cur.kw) return false;
    if ((p.pkg || "") !== cur.pkg) return false;
    if (p.levels && p.levels.join(",") !== cur.levels.join(",")) return false;
    if (p.onlyExc !== null && p.onlyExc !== cur.onlyExc) return false;
    return true;
  }
  // 任一筛选维度被手工改动后调用：当前条件与已选预设不再一致就把下拉置空，
  // 免得界面显示「当前是预设 A」而实际条件已变。
  function syncPresetSelection() {
    const idx = els.lcPreset ? els.lcPreset.value : "";
    if (idx === "") return;
    const p = lcPresets[Number(idx)];
    if (p && !presetMatches(p)) selectLcPreset("");
  }
  function selectLcPreset(value) {
    if (!els.lcPreset) return;
    // 已取消「（无）」占位项：置空时直接让 select 无选中项（value=""）。
    // 注意 select.value 赋一个不存在的值会自然落到 ""，selectedIndex = -1。
    els.lcPreset.value = lcPresets[Number(value)] ? value : "";
    const selected = els.lcPreset.value !== "";
    if (els.lcPresetDel) els.lcPresetDel.disabled = !selected;
    // 清除图标仅在当前确实选中了某个预设时出现
    if (els.lcPresetClear) els.lcPresetClear.hidden = !selected;
  }
  function renderLcPresets() {
    if (!els.lcPreset) return;
    const keep = els.lcPreset.value;
    els.lcPreset.innerHTML = "";
    lcPresets.forEach((p, i) => {
      const o = document.createElement("option");
      o.value = String(i); o.textContent = p.name;
      els.lcPreset.appendChild(o);
    });
    selectLcPreset(keep);
  }
  async function saveLcPreset() {
    const snap = presetSnapshot();
    // 至少要有一个有效条件：关键词 / 按包 / 非全选级别 / 仅异常，避免空预设。
    const fullLevels = levelsOf(els.lcLevels);
    const allLevels = Array.from(els.lcLevels.querySelectorAll("input[type=checkbox]"));
    const hasCondition = !!snap.kw || !!snap.pkg || snap.onlyExc
      || fullLevels.length !== allLevels.length;
    if (!hasCondition) {
      pushStatus("warn", "当前没有任何筛选条件，先设置关键词 / 按包 / 级别再保存");
      return;
    }
    const name = await askInput({
      title: "保存过滤预设",
      label: "预设名称",
      placeholder: "例如：我的应用 + 排除噪音",
      hint: "连同关键词、按包、级别、仅异常一起保存；同名会提示覆盖",
      maxLength: 40,
    });
    if (!name) return;
    const dup = lcPresets.findIndex((p) => p.name === name);
    if (dup >= 0) {
      const yes = await askConfirm({
        title: "覆盖预设",
        text: "已存在同名预设「" + name + "」，用当前这套筛选条件覆盖它？",
        yes: "覆盖", danger: true,
      });
      if (!yes) return;
    }
    const item = { name: name, kw: snap.kw, pkg: snap.pkg,
                   levels: snap.levels.slice(), onlyExc: snap.onlyExc };
    if (dup >= 0) lcPresets[dup] = item;
    else lcPresets.push(item);
    if (lcPresets.length > LC_PRESET_MAX) {
      lcPresets.splice(0, lcPresets.length - LC_PRESET_MAX);
    }
    _persistLcPresets();
    renderLcPresets();
    selectLcPreset(String(lcPresets.indexOf(item)));
    // 保存后回显这套条件的关键词（其余维度本就是当前值），走统一同步路径。
    els.lcFilter.value = item.kw;
    syncLcFilterClear();
    pushStatus("ok", "✓ 已保存筛选预设「" + name + "」"
      + (item.pkg ? "（含按包 " + item.pkg + "）" : ""));
  }
  async function deleteLcPreset() {
    const idx = els.lcPreset ? els.lcPreset.value : "";
    const p = idx === "" ? null : lcPresets[Number(idx)];
    if (!p) return;
    const yes = await askConfirm({
      title: "删除预设",
      text: "删除过滤预设「" + p.name + "」？（不影响当前过滤条件）",
      yes: "删除", danger: true,
    });
    if (!yes) return;
    lcPresets.splice(Number(idx), 1);
    _persistLcPresets();
    renderLcPresets();
    pushStatus("ok", "已删除预设「" + p.name + "」");
  }
  function applyLcPreset() {
    const idx = els.lcPreset ? els.lcPreset.value : "";
    const p = idx === "" ? null : lcPresets[Number(idx)];
    // 统一走 selectLcPreset 同步「删除 / 清除」按钮状态，避免手动改 value 后状态漂移
    selectLcPreset(idx);
    if (!p) return;
    // 1) 关键词
    els.lcFilter.value = p.kw || "";
    // 2) 级别：预设未记录(旧格式)则保持当前值，不动用户勾选
    if (p.levels) {
      const wanted = p.levels;
      els.lcLevels.querySelectorAll("input[type=checkbox]").forEach((c) => {
        c.checked = wanted.indexOf(c.value) >= 0;
      });
    }
    // 3) 仅异常：同理，缺省保持当前
    if (p.onlyExc !== null) els.lcOnlyExc.checked = p.onlyExc;
    // 4) 按包：预设记录了包名则选中它（异步解析 pid），否则清掉当前按包维度
    if ((p.pkg || "") && lcSerial) applyLcPkg(p.pkg);
    else if (!p.pkg && lcPkgCurrent) clearLcPkg();
    syncLcFilterClear();
    triggerLcFilter();
    pushStatus("ok", "已应用筛选预设「" + p.name + "」");
  }
  function renderLogcat() {
    // 全量重建前丢弃待渲染队列，否则残留的行会在重建后插入，顺序错乱
    clearLcQueue();
    els.lcDev.textContent = lcSerial ? "设备: " + lcSerial : "未选设备";
    if (!lcSerial) {
      // 计数也要一起归零：否则取消勾选后「行数/异常」仍停在上一台的数字
      els.lcView.innerHTML = "";
      lcFilterHits = null;
      els.lcCounter.textContent = "行数: 0 · 异常: 0";
      return;
    }
    // 切到「还没缓冲过」的设备：视图清空的同时计数一并归零
    const buf = lcBuffers[lcSerial];
    if (!buf) { els.lcView.innerHTML = ""; lcFilterHits = null; updateLcCounter(lcSerial); return; }
    const f = currentLcFilter();
    const view = els.lcView;
    // 关键字激活时，扫描**整个缓冲**（不止最后 LC_RENDER_CAP 行）：否则较早出现、
    // 已被实时渲染裁剪出视图的关键字行永远搜不到，用户会以为「过滤不灵」。
    // 命中数也一并统计，给出可解释的反馈（见 updateLcCounter）。
    let hits = 0;
    const matches = [];          // 命中行（按原顺序）
    f.lastKept = true;           // 全量重建从缓冲头开始，续行跟随其前面的主行
    for (let i = 0; i < buf.lines.length; i++) {
      const ln = buf.lines[i];
      if (!lcLineVisible(ln, f)) continue;
      hits += 1;
      matches.push(ln);
    }
    lcLastMainKept = f.lastKept; // 供后续增量批次接续行判定
    if (f.kw) {
      lcFilterHits = hits;
    } else {
      lcFilterHits = null;
    }
    // 渲染上限：自动滚动时只渲染最近 LC_RENDER_CAP 行（此时用户在看最新）；
    // 取消自动滚动即回看，必须把缓冲内全部命中行渲染出来，否则一改筛选 /
    // 一取消勾选，较早的历史仍会“被清理”，与“日志一直保留”的预期冲突。
    const start = els.lcAuto.checked
      ? Math.max(0, matches.length - LC_RENDER_CAP) : 0;
    const frag = document.createDocumentFragment();
    for (let i = start; i < matches.length; i++) {
      frag.appendChild(makeLineNode(matches[i]));
    }
    // 重建前就在底部时保持贴底（取消勾选那一刻用户通常正在看最新日志，
    // 不能在补出历史行后把他甩到最顶端）。
    const atBottom = view.scrollHeight - view.scrollTop - view.clientHeight <= 8;
    view.innerHTML = "";
    view.appendChild(frag);
    if (els.lcAuto.checked || atBottom) view.scrollTop = view.scrollHeight;
    updateLcCounter(lcSerial);
  }
  /* ---------------- 日志右键菜单（选中复制） ----------------
     .lc-view 已用 CSS user-select:text 放开框选，Ctrl+C / 右键系统菜单里的
     「复制」理论上可用；但 WebView2 系统菜单是英文、不可控，且用户最常用的
     是「右键这一行 → 复制」。这里自绘一个与指令区 ⋯ 菜单同视觉的右键菜单：
       有选区           → 「复制选中内容」
       无选区、落在行上 → 「复制该行」
     复制走全局 copyToClipboard（clipboard API 优先，老内核回退 execCommand）。 */
  let lcMenuEl = null;
  function lcMenuHide() {
    if (lcMenuEl) { lcMenuEl.remove(); lcMenuEl = null; }
  }
  function copyLcText(text, label) {
    if (!text) { pushStatus("warn", "没有可复制的内容"); return; }
    copyToClipboard(text);
    // flashCopy 只会让状态栏的「复制」按钮闪一下「已复制」；这里补一条带
    // 行数的状态消息，用户不用挪视线就知道复制了多少。
    pushStatus("ok", "✓ 已复制" + label + "（"
      + (text.split("\n").length) + " 行）到剪贴板");
  }
  function lcMenuShow(x, y, items) {
    lcMenuHide();
    const m = document.createElement("div");
    m.className = "ctx-menu";
    for (const it of items) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "ctx-menu-item";
      b.textContent = it.label;
      b.addEventListener("click", () => { lcMenuHide(); it.fn(); });
      m.appendChild(b);
    }
    document.body.appendChild(m);
    // 先挂载再量尺寸：按视口收敛位置，贴边右键时菜单不被裁掉
    const r = m.getBoundingClientRect();
    m.style.left = Math.max(4, Math.min(x, window.innerWidth - r.width - 8)) + "px";
    m.style.top = Math.max(4, Math.min(y, window.innerHeight - r.height - 8)) + "px";
    lcMenuEl = m;
  }
  function initLcContextMenu() {
    els.lcView.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();   // 始终拦掉 WebView2 系统菜单（英文且不可控）
      const sel = window.getSelection && window.getSelection();
      const selText = sel ? sel.toString() : "";
      const items = [];
      if (selText && sel.anchorNode && els.lcView.contains(sel.anchorNode)) {
        items.push({ label: "复制选中内容", fn: () => copyLcText(selText, "选中内容") });
      } else {
        const line = ev.target && ev.target.closest
          ? ev.target.closest(".lc-line") : null;
        if (line) {
          const t = line.textContent || "";
          items.push({ label: "复制该行", fn: () => copyLcText(t, "日志行") });
          // 从整行缓存里找这条的 tag / pid（渲染时 ln 对象带这些字段）。
          // 但 line 只是 DOM，没存 ln 引用——遍历一次当前 buf 找匹配 raw。
          const raw = t;
          const allBuf = lcBuffers[lcSerial] || { lines: [] };
          const ln = allBuf.lines.find((x) => x.raw === raw);
          if (ln) {
            if (ln.tag) {
              items.push({ label: "按 Tag 过滤: " + ln.tag,
                fn: () => { els.lcFilter.value = "tag:" + ln.tag; triggerLcFilter(); } });
              items.push({ label: "排除此 Tag: " + ln.tag,
                fn: () => { els.lcFilter.value = "-tag:" + ln.tag; triggerLcFilter(); } });
            }
            if (ln.pid) {
              items.push({ label: "按 PID 过滤: " + ln.pid,
                fn: () => { els.lcFilter.value = "pid:" + ln.pid; triggerLcFilter(); } });
              items.push({ label: "排除此 PID: " + ln.pid,
                fn: () => { els.lcFilter.value = "-pid:" + ln.pid; triggerLcFilter(); } });
            }
            // 「只加条件」而不是「替换条件」的追加方式：用户常已有一条 tag:
            // 过滤，再想叠一条排除噪音；替换会把前一条冲掉，措手不及。
            if (ln.tag) {
              items.push({ label: "追加排除此 Tag",
                fn: () => { appendLcTerm("-tag:" + ln.tag); } });
            }
          }
        }
      }
      if (!items.length) return;   // 空白处右键：无内容可复制，不弹菜单
      lcMenuShow(ev.clientX, ev.clientY, items);
    });
    window.addEventListener("pointerdown", (ev) => {
      if (lcMenuEl && !lcMenuEl.contains(ev.target)) lcMenuHide();
    }, true);
    els.lcView.addEventListener("scroll", lcMenuHide, { passive: true });
    window.addEventListener("blur", lcMenuHide);
    window.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") lcMenuHide();
    });
  }
  function onLogcatCapture(p) {
    if (p.status === "running") { lcCapRunning = true; els.lcCapStatus.textContent = "采集中…"; els.lcCapStop.disabled = false; els.lcCapStart.disabled = true; markBtnBusy(els.lcCapStart, false); markBtnBusy(els.lcCapStop, false); }
    // 设备掉线 / 抓取被意外中断、正在自动重连：保持「采集中」，**不要**复位成
    // 空闲。否则界面会错误地切回「空闲」、用户以为抓取已结束（实际在等重连并
    // 续写同一文件）。这是「录屏+满缓冲全级别 logcat 同时跑也不丢日志」的关键
    // UI 不变量 —— 用户实况就是日志在录屏中途断掉却毫无察觉，事后才发现少了
    // 一大段。文案要能同时覆盖「掉线」与「被中断」两种原因，故不再写死掉线。
    if (p.status === "reconnecting") {
      lcCapRunning = true;
      els.lcCapStatus.textContent = "采集中…（已中断，正在自动重连）";
      els.lcCapStop.disabled = false;
      els.lcCapStart.disabled = true;
      markBtnBusy(els.lcCapStart, false);
      markBtnBusy(els.lcCapStop, false);
      pushStatus("warn", p.text || "⚠ logcat 抓取已中断，正在自动重连…");
      return;
    }
    // 无勾选设备时才禁用「开始抓取」（取反写反过：有设备反而点不了）
    if (p.status === "stopped") {
      lcCapRunning = false; lcCapSerial = null; els.lcCapStatus.textContent = "空闲"; els.lcCapStop.disabled = true; els.lcCapStart.disabled = !checkedDevices().length;
      markBtnBusy(els.lcCapStop, false);
      // 抓取完毕强提醒（用户可能已切去别的页签，只看得到 toast）。
      // 已打包的场景由下面的 zipped 分支弹「已打包」，这里不重复。
      const name = String(p.path || "").split(/[\\/]/).pop() || "";
      if (p.no_file) {
        // 启动瞬间就点了停止：一行没抓、也没生成文件。此时绝不能走下面的
        // 「✓ 抓取完毕：0 行」—— 「0 行」在这里的含义是「根本没开始抓」，
        // 而不是「设备当时没有日志输出」，对用户是完全不同的两个结论。
        pushStatus("info", "ℹ " + (p.text || "已停止 logcat 抓取，本次没有生成文件"));
      } else if (p.gap) {
        // 抓取期间设备曾掉线、文件含时间缺口（缺口处已写入 [logcat] 标记行）。
        // 必须如实告警，绝不能报「✓ 抓取完毕」——否则分析师对照视频流找日志时
        // 会误以为时间线连续、漏掉的那段正好在案发现场上。
        const gapMsg = "⚠ Logcat 抓取结束，文件存在时间缺口：" +
          (p.text || "缺失时段见文件内 [logcat] 标记");
        // 缺口 = 产物残缺，且这个文件事后要拿去对时间轴：光一条会自己消失的
        // toast 不够，必须让用户亲手关一次（见 showAlert）。
        pushStatus("warn", gapMsg, {
          alert: true, alertTitle: "⚠ Logcat 日志存在时间缺口",
        });
        showToast("warn", "⚠ logcat 存在时间缺口，详见文件内 [logcat] 标记");
      } else if (p.error) {
        // 写盘中途失败（磁盘满 / 目录被删 / 权限）：文件只有半截，甚至一行
        // 都没进去。后端在 stopped 上带了 error，这里绝不能再报「✓ 抓取完毕」——
        // 那会把前一条 err 提示盖掉，用户拿着半截文件去分析问题。
        const bad = "⚠ Logcat 抓取已中断：" + p.error + (name ? " → " + name : "");
        pushStatus("err", bad, {
          alert: true, alertTitle: "⚠ 日志抓取被中断，文件不完整",
        });
        showToast("err", "⚠ Logcat 抓取中断，导出的文件不完整");
      } else if (!p.packaged) {
        const done = "✓ Logcat 抓取完毕：" + (p.lines || 0) + " 行"
          + (p.size ? " · " + fmtSize(p.size) : "") + (name ? " → " + name : "");
        pushStatus("ok", done);
        showToast("ok", done);
        maybeAutoOpen("capture");
      }
      if (p.zip_error) {
        // 勾了「结束后打包」却没打成：用户会按承诺去目录里找 zip，得说清为什么没有。
        pushStatus("warn", "⚠ Logcat " + p.zip_error);
        showToast("warn", "⚠ Logcat 打包失败，文件未压缩");
      }
    }
    if (p.status === "zipped") {
      els.lcCapStatus.textContent = "已打包";
      markBtnBusy(els.lcCapStop, false);
      const zip = "✓ Logcat 抓取完毕，已打包: " + String(p.path || "").split(/[\\/]/).pop();
      pushStatus("ok", "✓ " + (p.text || "已打包"));
      showToast("ok", zip);
      maybeAutoOpen("capture");
    }
    if (p.status === "error") { lcCapRunning = false; lcCapSerial = null; els.lcCapStatus.textContent = "错误"; els.lcCapStop.disabled = true; els.lcCapStart.disabled = !checkedDevices().length; markBtnBusy(els.lcCapStop, false); pushStatus("err", "⚠ " + (p.text || "抓取错误")); }
  }
  /* ---------------- 工具 ---------------- */
  function syncToolButtons() {
    const any = checkedDevices().length > 0;
    // Monkey 页：指定应用模式且刚有受控设备（拖动/勾选/设备到达）时补首次自动读取
    if (toolActiveTab === "monkey" && any) maybeAutoLoadMonkeyPackages();
    // 截图在途（shot_state running=true）时保持禁用：在途中改勾选不能把它
    // 放出来，恢复时也同样尊重当前勾选态（shotInFlight 与 !any 取或）。
    els.toolShot.disabled = !any || shotInFlight;
    markBtnBusy(els.toolShot, shotInFlight);
    // 投屏同样要有受控设备才可点（scrcpy 是「一台设备一个窗口」）
    if (els.toolScrcpy) els.toolScrcpy.disabled = !any;
    // 备用投屏同理；「停止」只在真的有会话时可点
    if (els.toolMirror) els.toolMirror.disabled = !any;
    if (els.toolMirrorStop && !mirrorFrameUrl && !mirrorTimer) {
      els.toolMirrorStop.disabled = true;
    }
    // 应用安装：需要「有受控设备 + 已选安装包 + 不在安装中」
    if (els.apkInstall) els.apkInstall.disabled = !any || !apkPath || apkInFlight;
    if (els.apkInstall) markBtnBusy(els.apkInstall, apkInFlight);
    // 诊断包：有受控设备、且没有一批正在收集（收集中再点会排队出两个时间点
    // 不同的包，后端也直接拒绝，这里把按钮一起锁上是更清楚的反馈）
    if (els.diagCollect) els.diagCollect.disabled = !any || diagInFlight;
    if (els.diagCollect) markBtnBusy(els.diagCollect, diagInFlight);
    // 无线调试的「开启 5555」同样要有受控设备（首次必须走 USB）
    if (els.wifiTcpip) els.wifiTcpip.disabled = !any || wifiBusy;
    if (els.wifiTcpip) markBtnBusy(els.wifiTcpip, wifiBusy);
    // 录制中不打断：setRecRunning 已经按 running 锁定了录屏区按钮与选项，
    // 设备列表刷新时也不要在这里把它们再回拨回去。
    // 请求在途同样不打断：开始/停止都是重操作，点击后已整体禁用，
    // 这里若按「有无受控设备」回拨会把禁用态冲掉。
    if (recInFlight) return;
    if (els.toolRecStop && !els.toolRecStop.disabled) return;
    els.toolRec.disabled = !any;
  }

  /* 截图在途态：禁用/恢复「立即截图」。点击时已乐观禁用（不等后端事件，
     秒级耗时里给即时反馈），本函数处理后端 shot_state 广播——完成或异常
     收尾时恢复；与 setRecRunning 同一套路，按钮态由后端事件最终对账。 */
  function setShotRunning(running) {
    shotInFlight = running;
    syncToolButtons();
  }

  /* 录屏请求在途：开始 / 停止都是秒级耗时的重操作（起停录屏进程、拉 logcat、
     收尾转码打包），点击后立刻把两个按钮一起禁用，等真正完成/失败后才恢复，
     避免用户以为没点上而连点出并发请求。收尾由点击处理函数统一对账。 */
  let recInFlight = false;

  /* 后端最近一次 rec_state 事件里的 running（权威录制态）。
     为什么需要它：screen_record_start 是**同步**接口，真机启动要 8~23s（建 native
     会话 → 拉起设备端 screenrecord → 等首帧 → 开 overlay/logcat），慢盘或车机首帧
     更久。前端请求一旦先超时，handler 会把界面切回「未录制」，而设备端其实已经在
     录：用户再点「开始」被后端守卫挡回「正在录屏中」，点「停止」又没有会话可停，
     只能重启程序。后端在会话登记成功那一刻会广播 rec_state running=true，这里记住
     它，超时分支据此判定"其实已经录上了"。 */
  let recBusRunning = false;
  // 同一条事件里的会话开始时刻（秒）：启动请求超时后靠它把已录时长补对。
  let recBusStarted = null;

  function setRecInFlight(busy) {
    recInFlight = busy;
    if (els.toolRec) els.toolRec.disabled = busy;
    if (els.toolRecStop) els.toolRecStop.disabled = busy;
    // 取消同样要锁：它背后是「停设备端 → 删文件」，几秒级的重操作，连点两次
    // 第二次会撞上已清空的会话，用户看到的是「没有进行中的录屏」这种莫名其妙的话。
    if (els.toolRecCancel) els.toolRecCancel.disabled = busy;
    markBtnBusy(els.toolRec, busy);
    markBtnBusy(els.toolRecStop, busy);
    markBtnBusy(els.toolRecCancel, busy);
  }

  /* ---------------- 录制时长 ----------------
     录制中在「停止录制」旁实时显示已录时长，让用户随时知道录了多久。
     计时用 performance.now()（单调时钟）：用户改系统时间、或设备校时导致主机
     时间跳变，都不会让读数突然多出一小时或少掉一段。
     起点优先用后端返回的会话开始时刻（screen_record_start 返工前那次 Popen
     到返回有 1~2 秒，只按前端点完开始的那一刻计会少算）；拿不到就从 0 起算。 */
  let recTimerId = null;     // setInterval 句柄（null = 没有在走）
  let recT0 = 0;             // 计时起点（performance.now 基准）
  let recFrozenMs = null;    // 冻结后的已录毫秒数（点停止那一刻）

  function _recNow() {
    return (typeof performance !== "undefined" && performance.now)
      ? performance.now() : Date.now();
  }

  function _fmtRecElapsed(ms) {
    const t = Math.max(0, Math.floor(ms / 1000));
    const h = Math.floor(t / 3600);
    const m = Math.floor((t % 3600) / 60);
    const s = t % 60;
    const mm = String(m).padStart(2, "0");
    const ss = String(s).padStart(2, "0");
    // 满 1 小时才补上小时位：短录制（绝大多数场景）保持 MM:SS 不啰嗦
    return h ? String(h) + ":" + mm + ":" + ss : mm + ":" + ss;
  }

  function recElapsedRender() {
    if (!els.recElapsedT) return;
    const ms = (recFrozenMs !== null) ? recFrozenMs : (_recNow() - recT0);
    els.recElapsedT.textContent = _fmtRecElapsed(ms);
  }

  function recElapsedStart(offsetMs) {
    recElapsedClear();
    // 元素缺失（老 HTML / 被裁剪的页面）时不要起空转的 interval：
    // 每 250ms 进一次渲染再直接 return，纯属白烧 CPU。
    if (!els.recElapsed || !els.recElapsedT) return;
    recT0 = _recNow() - Math.max(0, Number(offsetMs) || 0);
    els.recElapsed.hidden = false;
    els.recElapsed.classList.remove("frozen");
    recElapsedRender();
    // 250ms 一跳：秒数每过整秒就更新，不会出现「看着卡住一秒」的观感；
    // 频率足够低，长时间录制也不会有可见的 CPU 开销。
    recTimerId = setInterval(recElapsedRender, 250);
  }

  /* 点「停止 / 取消」的瞬间冻结读数：收尾（拉段 / 合并 / 打包）要十几秒，
     若继续往上走，用户看到的数字会比视频实际时长还长，反而制造困惑。 */
  function recElapsedFreeze() {
    if (recTimerId === null && recFrozenMs === null) return;
    if (recFrozenMs === null) recFrozenMs = _recNow() - recT0;
    if (recTimerId !== null) {
      clearInterval(recTimerId);
      recTimerId = null;
    }
    if (els.recElapsed) els.recElapsed.classList.add("frozen");
    recElapsedRender();
  }

  function recElapsedClear() {
    if (recTimerId !== null) {
      clearInterval(recTimerId);
      recTimerId = null;
    }
    recFrozenMs = null;
    if (els.recElapsed) {
      els.recElapsed.hidden = true;
      els.recElapsed.classList.remove("frozen");
    }
  }

  /* 录屏态：录制中把「停止」按钮切成红色实心并带轻微呼吸光晕，空闲时恢复灰。
     立即切换不等后端事件回传，避免点了没反应；复用 .btn.danger / .btn.danger.live。
     选项在录制中锁定防误改。
     除按钮点击外，后端 rec_state 事件也会驱动本函数——录屏进程意外死亡
     （adb root / adbd 重启）时后端自动收尾会话并广播 running=false，
     前端据此把界面切回「开始录制」，否则会一直停在"录制中"（后端早已结束，
     用户再点停止只会得到 no_session）。
     请求在途（recInFlight）时忽略：按钮此刻已被点击处理函数禁用，
     在途收尾时会按最终结果统一设置，中途插入的事件不与之打架。 */
  function setRecRunning(running, startedAtSec) {
    if (recInFlight) return;
    els.toolRec.disabled = running;
    els.toolRecStop.disabled = !running;
    els.toolRecStop.classList.toggle("danger", running);
    els.toolRecStop.classList.toggle("live", running);
    // 时长读数与录制态同生命周期：进来就起表（按后端给的真实开始时刻补上
    // 启动耗时），退出（用户停止 / 后端报录制意外结束）就整块收起。
    if (running) {
      const offset = startedAtSec
        ? Math.max(0, Date.now() - startedAtSec * 1000) : 0;
      recElapsedStart(offset);
    } else {
      recElapsedClear();
    }
    // 「取消」只在录制中可点：它做的事是「停止 + 删除本次产物」，没有会话时
    // 点了只会得到一句「当前没有进行中的录屏」，不如直接不给点。
    if (els.toolRecCancel) els.toolRecCancel.disabled = !running;
    els.recLogcat.disabled = running;
    if (els.recLogcatNarrow) els.recLogcatNarrow.disabled = running;
    if (els.recMic) els.recMic.disabled = running;
    els.recZip.disabled = running;
    els.recPointerLocation.disabled = running;
    els.recShowTouches.disabled = running;
    // 复位后同步一次工具按钮态（截图按钮的可用性只由「有无受控设备」决定，
    // 录制中未被禁用，这里调一次保证三处输入目录旁的按钮状态一致）
    syncToolButtons();
  }
  /* ---------------- 无线调试（Wi-Fi ADB） ----------------
     车机 / 长时间稳定性测试时 USB 线常常不够用：插一次线开启 5555，拔线后
     走 Wi-Fi 就能继续下发命令。入口在设备栏顶部，「开启无线调试」会顺手把
     设备 IP 读出来填进地址框——手动去设置里翻 WLAN 详情是最容易卡住的一步。 */
  let wifiBusy = false;

  function wifiOpen() {
    els.wifiModal.classList.remove("hidden");
    refreshWifi();
    if (els.wifiAddr) els.wifiAddr.focus();
  }
  function wifiClose() { els.wifiModal.classList.add("hidden"); }

  async function refreshWifi() {
    const res = await callApi(api.wifi_state());
    if (!res || res.ok === false) return;
    if (els.wifiTcpip) els.wifiTcpip.disabled = checkedDevices().length === 0;
    if (els.wifiAddr && !els.wifiAddr.value && res.recent && res.recent.length) {
      els.wifiAddr.value = res.recent[0];
    }
    renderWifiConnected(res.wireless || []);
    renderWifiRecent(res.recent || []);
  }

  function renderWifiConnected(list) {
    const box = els.wifiConnected;
    if (!box) return;
    box.innerHTML = "";
    if (!list.length) {
      const p = document.createElement("div");
      p.className = "dim wifi-empty";
      p.textContent = "（当前没有无线设备，先用 USB 线连上并开启 5555）";
      box.appendChild(p);
      return;
    }
    list.forEach((d) => {
      const row = document.createElement("div");
      row.className = "wifi-item";
      const dot = document.createElement("span");
      dot.className = "dot " + (d.ok ? "ok" : "bad");
      const info = document.createElement("div");
      info.className = "info";
      const ser = document.createElement("div");
      ser.className = "serial";
      ser.textContent = d.serial;
      const meta = document.createElement("div");
      meta.className = "meta";
      meta.textContent = (d.model || "未知型号") + (d.ok ? " · 在线" : " · 不可用");
      info.appendChild(ser); info.appendChild(meta);
      const btn = document.createElement("button");
      btn.className = "btn tiny";
      btn.type = "button";
      btn.textContent = "断开";
      btn.addEventListener("click", () => wifiDisconnect(d.serial, btn));
      row.appendChild(dot); row.appendChild(info); row.appendChild(btn);
      box.appendChild(row);
    });
  }

  function renderWifiRecent(list) {
    const box = els.wifiRecent;
    if (!box) return;
    box.innerHTML = "";
    if (!list.length) {
      const p = document.createElement("div");
      p.className = "dim wifi-empty";
      p.textContent = "（还没有连接记录，连接成功后会自动记下来）";
      box.appendChild(p);
      return;
    }
    list.forEach((addr) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "wifi-chip";
      b.textContent = addr;
      b.title = "点击直接连接 " + addr;
      b.addEventListener("click", () => {
        if (els.wifiAddr) els.wifiAddr.value = addr;
        wifiConnect();
      });
      box.appendChild(b);
    });
  }

  async function wifiConnect() {
    if (wifiBusy) return;
    const addr = (els.wifiAddr.value || "").trim();
    if (!addr) return pushStatus("warn", "请填写设备 IP（形如 192.168.1.23:5555）");
    wifiBusy = true;
    els.wifiConnect.disabled = true;
    markBtnBusy(els.wifiConnect, true);
    const old = els.wifiConnect.textContent;
    els.wifiConnect.textContent = "连接中…";
    // 后端 adb connect 最坏约 25s（不可达 IP 的 TCP 超时），比默认 15s 长：
    // 前端必须先等后端给出明确原因，否则会先弹「请求超时（15s）」再叠一条
    // 真正的系统 10060 失败，用户看到两条互相矛盾的报错。
    const res = await callApi(api.wifi_connect(addr), 45);
    els.wifiConnect.disabled = false;
    markBtnBusy(els.wifiConnect, false);
    els.wifiConnect.textContent = old;
    wifiBusy = false;
    if (res && res.ok) {
      els.wifiAddr.value = res.address || addr;
      refreshWifi();
    }
    // 失败 / 授权 / 离线等反馈已由后端统一推送（含「已检测到设备却连不上」的
    // 对账说明），前端不再重复 push —— 否则成功 / 失败会各弹两条，还与
    // device_service 的「检测到新设备」打架。
  }

  async function wifiDisconnect(addr, btn) {
    if (btn) { btn.disabled = true; markBtnBusy(btn, true); }
    const res = await callApi(api.wifi_disconnect(addr), 25);
    if (btn) { btn.disabled = false; markBtnBusy(btn, false); }
    if (res && res.ok) refreshWifi();
    else if (res && res.reason) pushStatus("err", "✗ 断开失败：" + res.reason);
  }

  async function wifiTcpip() {
    if (wifiBusy) return;
    if (!checkedDevices().length) return pushStatus("warn", "请先在左侧勾选设备");
    wifiBusy = true;
    els.wifiTcpip.disabled = true;
    markBtnBusy(els.wifiTcpip, true);
    els.wifiTcpipState.textContent = "处理中…（需要几秒）";
    // 多设备逐台执行 shell(15s)+tcpip(20s)，默认 15s 必超时；给足 45s。
    const res = await callApi(api.wifi_enable(null, null), 45);
    wifiBusy = false;
    els.wifiTcpip.disabled = checkedDevices().length === 0;
    markBtnBusy(els.wifiTcpip, false);
    els.wifiTcpipState.textContent = "";
    if (!res) return;
    if (res.address) els.wifiAddr.value = res.address;
    const failed = (res.results || []).filter((x) => !x.ok);
    const okOnes = (res.results || []).filter((x) => x.ok);
    if (okOnes.length) {
      pushStatus("ok", "✓ 已开启无线调试：" + okOnes.map((x) =>
        x.serial + (x.address ? " → " + x.address : "")).join("；"));
    }
    failed.forEach((x) => pushStatus("warn", "⚠ " + x.serial + "：" + x.message));
    if (res.address) {
      pushStatus("info", "无线服务正在重启，等 2~3 秒后点「连接」，连上即可拔掉 USB 线。");
    }
    refreshWifi();
  }

  /* ---------------- 应用安装（APK） ---------------- */
  let apkPath = "";
  let apkInFlight = false;

  /* ---------------- 诊断包 ----------------
     后端 diag_collect 是「一串 adb 调用 + 写盘 + 打包」，单台 3~6 秒。按钮态
     与截图 / 安装同套路：点击时乐观禁用（不等事件，秒级耗时里给即时反馈），
     后端 diag_state 广播是最终对账（完成 / 异常 / 关闭都会回来）。 */
  let diagInFlight = false;

  function setDiagRunning(running) {
    diagInFlight = !!running;
    if (els.diagCollect) els.diagCollect.disabled = diagInFlight
      || checkedDevices().length === 0;
    if (els.diagCollect) markBtnBusy(els.diagCollect, diagInFlight);
    if (!diagInFlight && els.diagLines) els.diagLines.disabled = false;
    // 收尾时如果卡片上还停在「正在收集…」，说明这一批没有任何产物（失败 /
    // 关闭窗口），把它复位；有产物时 tool 事件已经先把文件名写上去了。
    if (!diagInFlight && els.diagResult
        && els.diagResult.textContent.indexOf("正在收集") === 0) {
      els.diagResult.textContent = "未收集";
      els.diagResult.title = "";
      els.diagResult.classList.add("dim");
    }
  }

  async function collectDiag() {
    if (diagInFlight) return;
    const withLogcat = !!(els.diagLogcat && els.diagLogcat.checked);
    const lines = els.diagLines ? Number(els.diagLines.value) || 0 : 0;
    diagInFlight = true;
    if (els.diagCollect) els.diagCollect.disabled = true;
    markBtnBusy(els.diagCollect, true);
    if (els.diagResult) {
      els.diagResult.textContent = "正在收集…（单台约 3~6 秒）";
      els.diagResult.classList.remove("dim");
    }
    const res = await callApi(api.diag_collect(null, withLogcat, lines));
    if (!res || res.ok === false) {
      diagInFlight = false;
      syncToolButtons();
      if (els.diagResult) {
        els.diagResult.textContent = "未收集";
        els.diagResult.classList.add("dim");
      }
      if (res && res.reason && res.reason !== "busy") {
        pushStatus("err", "⚠ 收集诊断包未开始：" + res.reason);
      }
    }
  }

  function setApkFile(name, sizeText) {
    if (!els.apkFile) return;
    if (!name) {
      els.apkFile.textContent = "未选择安装包";
      els.apkFile.classList.add("dim");
      return;
    }
    els.apkFile.textContent = name + (sizeText ? "（" + sizeText + "）" : "");
    els.apkFile.classList.remove("dim");
    els.apkFile.title = apkPath;
  }

  async function pickApk() {
    if (els.apkPick) markBtnBusy(els.apkPick, true);
    const res = await callApi(api.apk_pick());
    if (!res) { if (els.apkPick) markBtnBusy(els.apkPick, false); return; }
    if (res.ok === false) {
      if (els.apkPick) markBtnBusy(els.apkPick, false);
      if (res.reason && res.reason !== "cancelled") {
        pushStatus("warn", "⚠ 选择安装包失败：" + res.reason);
      }
      return;
    }
    if (els.apkPick) markBtnBusy(els.apkPick, false);
    apkPath = res.path || "";
    setApkFile(res.name, res.size_text);
    syncToolButtons();
  }

  async function installApk() {
    if (!apkPath) return pushStatus("warn", "请先选择 APK 安装包");
    if (!checkedDevices().length) return pushStatus("warn", "请先在左侧勾选设备");
    // 乐观禁用：安装是秒级到分钟级的动作，按钮不禁用会被连点。
    // 批次结束由后端 apk_state(running=false) 恢复，不依赖状态文案。
    apkInFlight = true;
    syncToolButtons();
    const res = await callApi(api.apk_install(
      null,
      !!(els.apkReplace && els.apkReplace.checked),
      !!(els.apkDowngrade && els.apkDowngrade.checked),
      !!(els.apkGrant && els.apkGrant.checked)));
    if (!res || res.ok === false) {
      apkInFlight = false;
      syncToolButtons();
      if (res && res.reason) pushStatus("err", "⚠ 安装未开始：" + res.reason);
    }
  }

  /* ---------------- 应用管理 ---------------- */
  let appmgrPackages = [];      // 最近一次读到的包名列表
  const APPMGR_ACTIONS = [
    ["launch", "启动"], ["force_stop", "强停"], ["clear", "清数据"],
    ["disable", "停用"], ["enable", "启用"], ["uninstall", "卸载"],
  ];
  // 本地兜底清单：后端 appmgr_list 下发权威 destructive_actions 后覆盖它。
  // 后端 core.appmgr.ACTIONS 是单一数据源，避免新增破坏性动作时这里漏同步。
  const APPMGR_DESTRUCTIVE_FALLBACK = { clear: 1, disable: 1, uninstall: 1 };
  let appmgrDestructive = APPMGR_DESTRUCTIVE_FALLBACK;
  // [设备绑定] 列表实际读的是哪台设备：动作必须回传同一 serial，
  // 否则用户取消勾选/首台短暂离线后，卸载/清数据会落到“当时第一台可用设备”，
  // 同名包在另一台设备上被误删。空串表示旧后端未下发，退回原有“首台”语义。
  let appmgrSerial = "";

  async function loadAppmgrPackages() {
    if (!els.appmgrLoad) return;
    markBtnBusy(els.appmgrLoad, true);
    const includeSystem = !!(els.appmgrSystem && els.appmgrSystem.checked);
    const res = await callApi(api.appmgr_list(null, includeSystem));
    markBtnBusy(els.appmgrLoad, false);
    if (!res) return;
    if (res.ok === false) {
      appmgrPackages = [];
      appmgrSerial = "";
      renderAppmgrList();
      return pushStatus("warn", "⚠ 读取应用列表失败：" + (res.reason || "未知原因"));
    }
    appmgrPackages = res.packages || [];
    appmgrSerial = res.serial || "";
    // 用后端权威清单替换本地兜底：数组转 set，便于 O(1) 查。
    // 后端没下发（老版本 / 异常数据）时保留兜底，行为与之前一致。
    if (Array.isArray(res.destructive_actions)) {
      appmgrDestructive = {};
      res.destructive_actions.forEach((a) => { appmgrDestructive[a] = 1; });
    }
    renderAppmgrList();
    pushStatus("ok", "✓ 已读取 " + appmgrPackages.length + " 个应用");
  }

  function renderAppmgrList() {
    if (!els.appmgrList) return;
    els.appmgrList.innerHTML = "";
    const q = String(els.appmgrSearch ? els.appmgrSearch.value : "").trim().toLowerCase();
    const shown = appmgrPackages.filter((p) => !q || p.toLowerCase().indexOf(q) >= 0);
    if (els.appmgrCount) {
      els.appmgrCount.textContent = appmgrPackages.length
        ? (shown.length + " / " + appmgrPackages.length + " 个") : "";
    }
    if (!shown.length) {
      const p = document.createElement("div");
      p.className = "devinfo-empty dim";
      p.textContent = appmgrPackages.length ? "没有匹配的应用" : "点「读取应用列表」开始";
      els.appmgrList.appendChild(p);
      return;
    }
    shown.forEach((pkg) => {
      const row = document.createElement("div");
      row.className = "appmgr-row";
      const name = document.createElement("span");
      name.className = "appmgr-pkg";
      name.textContent = pkg;
      name.title = pkg;
      row.appendChild(name);
      const ops = document.createElement("span");
      ops.className = "appmgr-ops";
      APPMGR_ACTIONS.forEach(([act, label]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn tiny appmgr-op" + (appmgrDestructive[act] ? " warn" : "");
        b.textContent = label;
        b.dataset.pkg = pkg;
        b.dataset.act = act;
        b.addEventListener("click", () => onAppmgrAction(pkg, act));
        ops.appendChild(b);
      });
      row.appendChild(ops);
      els.appmgrList.appendChild(row);
    });
  }

  async function onAppmgrAction(pkg, act) {
    if (!pkg || !act) return;
    const label = (APPMGR_ACTIONS.find((a) => a[0] === act) || ["", act])[1];
    if (appmgrDestructive[act]) {
      const yes = await askConfirm({
        title: label + "应用",
        text: "确定要" + label + " " + pkg + " 吗？" +
              (act === "clear" || act === "uninstall" ? "该应用的数据将被清除，且无法撤销。" : ""),
        yes: label, no: "取消", danger: true,
      });
      if (!yes) return;
    }
    const res = await callApi(api.appmgr_action(appmgrSerial || null, pkg, act));
    if (!res) return;
    if (res.ok === false) {
      pushStatus("err", "⚠ " + label + "失败：" + (res.reason || "未知原因"));
      return;
    }
    pushStatus("ok", "✓ 已" + label + " " + pkg);
    if (act === "uninstall") {
      appmgrPackages = appmgrPackages.filter((p) => p !== pkg);
      renderAppmgrList();
    }
  }

  /* ---------------- Monkey 压力测试 ----------------
     后端每台设备一条独立 adb shell monkey，状态经 monkey_state 事件广播。
     前端做三件事：①维护「已选应用」集合（勾选即加入，可多包）；②把参数收集
     后交给 monkey_start，命令预览由后端回显（不自行拼命令，单一真相源在
     core.monkey）；③订阅 monkey_state 刷新按钮态与统计 —— 事件是最终对账，
     不靠乐观猜测，所以不会「点停止后按钮一直是转圈」。 */
  let monkeyPackages = [];        // 最近一次读到的应用包名列表
  let monkeySelected = [];        // 已勾选的包名（有序、去重）
  let monkeyRunning = false;      // 是否至少有一台设备在跑
  let monkeyWasRunning = false;   // 上一次状态是否running（用于崩溃提示只在跃变时弹一次）
  let monkeyLastErrorKey = "";    // 已提示过的后端失败会话（started|serial），防状态广播刷屏
  // 事件数与时长互斥：当前选中的模式 "events" / "minutes"，默认按事件数（与 HTML 初值一致）。
  // 只做界面联动与参数兜底，后端 normalize 保留「两者共存时事件数优先」的既有语义。
  let monkeyRunMode = "events";
  let monkeyPackagesLoaded = false; // 本次会话是否已成功加载过应用列表
  let monkeyLoading = false;        // 应用列表请求在途（防止自动加载与手动点击并发）
  let monkeyAutoLoadTried = false;  // 首次进入页自动加载是否已尝试（每次会话只自动一次）
  let monkeyReloadPending = false;  // 列表请求在途时又触发了刷新（如切含系统应用）
  let monkeyPrefsReady = false;     // 启动回填完成前不落盘，避免默认值覆盖已存配置
  let monkeySaveTimer = null;       // 文本 / 数字输入防抖保存定时器
  const MONKEY_PCT_KEYS = [
    ["monkeyPctTouch", "touch"], ["monkeyPctMotion", "motion"],
    ["monkeyPctPinchzoom", "pinchzoom"], ["monkeyPctTrackball", "trackball"],
    ["monkeyPctPermission", "permission"], ["monkeyPctNav", "nav"],
    ["monkeyPctMajornav", "majornav"], ["monkeyPctSyskeys", "syskeys"],
    ["monkeyPctAppswitch", "appswitch"], ["monkeyPctFlip", "flip"],
    ["monkeyPctAnyevent", "anyevent"], ["monkeyPctRotation", "rotation"],
  ];
  // 日志等级下拉的显示值 = -v 个数（简单0/一般1/详细2/最详细3），
  // 后端 log_level 档位映射 simple/normal/detail 由 verbose 已覆盖，这里直接透传 verbose。

  const MONKEY_MODES = ["app", "all", "whitelist", "blacklist"];
  function monkeyMode() {
    if (els.monkeyModeWhite && els.monkeyModeWhite.checked) return "whitelist";
    if (els.monkeyModeBlack && els.monkeyModeBlack.checked) return "blacklist";
    if (els.monkeyModeAll && els.monkeyModeAll.checked) return "all";
    return "app";
  }

  function monkeyIsAppMode() {
    return monkeyMode() === "app";
  }

  // 「指定应用 / 白名单 / 黑名单」都需要勾选包名，只有「全系统」不需要。
  function monkeyNeedsPackages() {
    return monkeyMode() !== "all";
  }

  function syncMonkeyMode() {
    const show = monkeyNeedsPackages();
    if (els.monkeyAppArea) els.monkeyAppArea.hidden = !show;
  }

  /* ---------- Monkey 设置项持久化（config.json 的 monkey_settings） ----------
     设置项多且分散在面板各处，统一收集成一个 JSON 对象字符串落盘（与 lc_presets
     同一套约定），启动时 applyBootSettings 调 restoreMonkeySettings 回填。
     复选框 / 单选 / 下拉 / 数字框 change 立即保存，文本输入 input 300ms 防抖；
     点「启动测试」前强制落盘一次，确保最后输入的值不丢。 */
  const MONKEY_SAVED_STR_FIELDS = [
    ["monkeyEvents", "event_count"], ["monkeyMinutes", "run_minutes"],
    ["monkeyThrottle", "throttle"], ["monkeySeed", "seed"],
    ["monkeyVerbose", "verbose"],
  ];
  const MONKEY_SAVED_BOOL_FIELDS = [
    ["monkeySystem", "include_system"], ["monkeyLogcat", "logcat"],
    ["monkeyStatusDump", "capture_status"],
    ["monkeyIgnoreCrashes", "ignore_crashes"],
    ["monkeyIgnoreTimeouts", "ignore_timeouts"],
    ["monkeyIgnoreSecurity", "ignore_security"],
    ["monkeyMonitorNative", "monitor_native_crashes"],
  ];

  function monkeyCollectSettings() {
    const str = (el) => String((el && el.value) || "").trim();
    const pct = {};
    MONKEY_PCT_KEYS.forEach(([elKey, apiKey]) => {
      const raw = str(els[elKey]);
      if (raw !== "") pct[apiKey] = raw;
    });
    const out = {
      mode: monkeyMode(),
      packages: monkeySelected.slice(),
      pct: pct,
    };
    MONKEY_SAVED_STR_FIELDS.forEach(([elKey, key]) => { out[key] = str(els[elKey]); });
    MONKEY_SAVED_BOOL_FIELDS.forEach(([elKey, key]) => {
      out[key] = !!(els[elKey] && els[elKey].checked);
    });
    return out;
  }

  function saveMonkeySettings() {
    if (!monkeyPrefsReady) return;
    if (monkeySaveTimer) { clearTimeout(monkeySaveTimer); monkeySaveTimer = null; }
    persistPref("monkey_settings", JSON.stringify(monkeyCollectSettings()));
  }

  function scheduleSaveMonkeySettings() {
    if (!monkeyPrefsReady) return;
    if (monkeySaveTimer) clearTimeout(monkeySaveTimer);
    monkeySaveTimer = setTimeout(() => {
      monkeySaveTimer = null;
      persistPref("monkey_settings", JSON.stringify(monkeyCollectSettings()));
    }, 300);
  }

  function restoreMonkeySettings(raw) {
    monkeyPrefsReady = false;
    let st = null;
    if (typeof raw === "string" && raw.trim()) {
      try {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) st = parsed;
      } catch (_) { st = null; }   // 手改坏 / 旧格式：静默回退界面默认
    }
    if (st) {
      // 模式单选（指定应用 / 全系统 / 白名单 / 黑名单）
      const mode = MONKEY_MODES.indexOf(st.mode) >= 0 ? st.mode : "app";
      const modeEl = {
        app: els.monkeyModeApp, all: els.monkeyModeAll,
        whitelist: els.monkeyModeWhite, blacklist: els.monkeyModeBlack,
      };
      MONKEY_MODES.forEach((m) => {
        if (modeEl[m]) modeEl[m].checked = (m === mode);
      });
      // 已选应用（去重、限长、限量，避免手改配置把界面撑爆）
      if (Array.isArray(st.packages)) {
        const seen = new Set();
        const list = [];
        st.packages.forEach((p) => {
          if (typeof p !== "string") return;
          const v = p.trim();
          if (!v || v.length > 200 || seen.has(v) || list.length >= 500) return;
          seen.add(v);
          list.push(v);
        });
        monkeySelected = list;
      }
      MONKEY_SAVED_STR_FIELDS.forEach(([elKey, key]) => {
        const v = st[key];
        const el = els[elKey];
        if (typeof v !== "string" || !el) return;
        const val = v.trim();
        if (el.tagName === "SELECT") {
          if (Array.from(el.options).some((o) => o.value === val)) el.value = val;
        } else {
          el.value = val;
        }
      });
      MONKEY_SAVED_BOOL_FIELDS.forEach(([elKey, key]) => {
        if (typeof st[key] === "boolean" && els[elKey]) els[elKey].checked = st[key];
      });
      if (st.pct && typeof st.pct === "object" && !Array.isArray(st.pct)) {
        MONKEY_PCT_KEYS.forEach(([elKey, apiKey]) => {
          const v = st.pct[apiKey];
          if (typeof v === "string" && els[elKey]) els[elKey].value = v.trim();
        });
      }
    }
    // 事件数 / 时长互斥：按恢复后的实际值确定当前模式与高亮
    const ev = els.monkeyEvents, mi = els.monkeyMinutes;
    if (ev && mi && !String(ev.value || "").trim() && String(mi.value || "").trim()) {
      monkeyRunMode = "minutes";
    } else {
      monkeyRunMode = "events";
    }
    syncMonkeyMode();
    renderMonkeyPicked();
    syncMonkeyRunMode();
    if (monkeyPackages.length) renderMonkeyList();
    monkeyPrefsReady = true;
  }

  /* 首次进入 Monkey 页（指定应用模式且已有受控设备）自动读取一次应用列表，
     省去用户先点「读取应用列表」。无设备 / 非应用模式不消耗机会，等设备到达或
     切到指定应用模式时再触发；每次会话只自动一次，手动按钮随时可强制刷新。 */
  function maybeAutoLoadMonkeyPackages() {
    if (monkeyPackagesLoaded || monkeyLoading || monkeyAutoLoadTried) return;
    if (!monkeyNeedsPackages()) return;
    if (!firstChecked()) return;
    monkeyAutoLoadTried = true;
    loadMonkeyPackages();
  }

  async function loadMonkeyPackages() {
    if (!els.monkeyLoad) return;
    if (monkeyLoading) { monkeyReloadPending = true; return; }
    monkeyLoading = true;
    markBtnBusy(els.monkeyLoad, true);
    const includeSystem = !!(els.monkeySystem && els.monkeySystem.checked);
    let res = null;
    try {
      res = await callApi(api.appmgr_list(null, includeSystem));
    } finally {
      monkeyLoading = false;
      markBtnBusy(els.monkeyLoad, false);
    }
    const again = () => {
      if (monkeyReloadPending && !monkeyLoading) {
        monkeyReloadPending = false;
        loadMonkeyPackages();
      }
    };
    if (!res) { again(); return; }
    if (res.ok === false) {
      monkeyPackages = [];
      renderMonkeyList();
      pushStatus("warn", "⚠ 读取应用列表失败：" + (res.reason || "未知原因"));
      again();
      return;
    }
    monkeyPackages = res.packages || [];
    monkeyPackagesLoaded = true;
    renderMonkeyList();
    pushStatus("ok", "✓ 已读取 " + monkeyPackages.length + " 个应用（可勾选参与 Monkey 测试）");
    again();
  }

  function renderMonkeyPicked() {
    if (!els.monkeyPicked) return;
    els.monkeyPicked.textContent = "";
    if (!monkeySelected.length) {
      els.monkeyPicked.className = "monkey-picked dim";
      const m = monkeyMode();
      els.monkeyPicked.textContent = m === "all"
        ? "全系统模式（忽略已选应用）"
        : (m === "whitelist" || m === "blacklist")
          ? "未选择应用（" + (m === "whitelist" ? "白名单" : "黑名单") + "模式需至少勾选一个包）"
          : "未选择应用（将按全系统运行）";
      return;
    }
    els.monkeyPicked.className = "monkey-picked";
    monkeySelected.forEach((pkg) => {
      const chip = document.createElement("span");
      chip.className = "monkey-chip";
      chip.textContent = pkg;
      chip.title = "点击移除";
      chip.addEventListener("click", () => {
        monkeySelected = monkeySelected.filter((p) => p !== pkg);
        renderMonkeyPicked();
        renderMonkeyList();
        saveMonkeySettings();
      });
      els.monkeyPicked.appendChild(chip);
    });
  }

  function renderMonkeyList() {
    if (!els.monkeyList) return;
    els.monkeyList.textContent = "";
    const q = String(els.monkeySearch ? els.monkeySearch.value : "").trim().toLowerCase();
    const shown = monkeyPackages.filter((p) => !q || p.toLowerCase().indexOf(q) >= 0);
    if (els.monkeyCount) {
      els.monkeyCount.textContent = monkeyPackages.length
        ? (shown.length + " / " + monkeyPackages.length + " 个") : "";
    }
    if (!shown.length) {
      const p = document.createElement("div");
      p.className = "devinfo-empty dim";
      p.textContent = monkeyPackages.length ? "没有匹配的应用" : "点「读取应用列表」开始";
      els.monkeyList.appendChild(p);
      return;
    }
    shown.forEach((pkg) => {
      const row = document.createElement("label");
      row.className = "monkey-row";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = monkeySelected.indexOf(pkg) >= 0;
      cb.addEventListener("change", () => {
        if (cb.checked) {
          if (monkeySelected.indexOf(pkg) < 0) monkeySelected.push(pkg);
        } else {
          monkeySelected = monkeySelected.filter((p) => p !== pkg);
        }
        renderMonkeyPicked();
        saveMonkeySettings();
      });
      const name = document.createElement("span");
      name.className = "monkey-row-pkg";
      name.textContent = pkg;
      name.title = pkg;
      row.appendChild(cb);
      row.appendChild(name);
      els.monkeyList.appendChild(row);
    });
  }

  /* 事件数与运行时长互斥联动：用户在其中一个框输入有效值，就清空另一个。
     不把另一个 disable 掉——否则用户想切换模式时得先手动清空当前框，反而更绕；
     用 .monkey-active 高亮当前生效项，另一项仍可点可输入（一输入就切过来）。 */
  function syncMonkeyRunMode(source) {
    const ev = els.monkeyEvents, mi = els.monkeyMinutes;
    if (!ev || !mi) return;
    if (source === "events" && String(ev.value || "").trim()) {
      mi.value = "";
      monkeyRunMode = "events";
    } else if (source === "minutes" && String(mi.value || "").trim()) {
      ev.value = "";
      monkeyRunMode = "minutes";
    }
    // 视觉只按「当前谁有值」走：两边都清空时都不高亮，交给 startMonkey 的二选一校验。
    const evOn = !!String(ev.value || "").trim();
    const miOn = !!String(mi.value || "").trim();
    ev.classList.toggle("monkey-active", evOn);
    mi.classList.toggle("monkey-active", miOn);
  }

  function monkeyCollectParams() {
    const pct = {};
    MONKEY_PCT_KEYS.forEach(([elKey, apiKey]) => {
      const raw = String((els[elKey] && els[elKey].value) || "").trim();
      if (raw !== "") pct[apiKey] = raw;
    });
    let eventCount = String((els.monkeyEvents && els.monkeyEvents.value) || "").trim();
    let minutes = String((els.monkeyMinutes && els.monkeyMinutes.value) || "").trim();
    // 兜底：界面联动正常只会留一个；但测试/程序化改值可能让两者同时非空。
    // 此时按最后编辑的模式（monkeyRunMode）保留一个，绝不把两者都下发给后端——
    // 那正是「1000 事件 + 10 分钟」实则 29 秒就结束的根源。
    if (eventCount && minutes) {
      if (monkeyRunMode === "minutes") eventCount = "";
      else minutes = "";
    }
    return {
      packages: monkeyNeedsPackages() ? monkeySelected.slice() : [],
      list_mode: (monkeyMode() === "whitelist" || monkeyMode() === "blacklist")
        ? monkeyMode() : "",
      capture_status: !(els.monkeyStatusDump && !els.monkeyStatusDump.checked),
      event_count: eventCount,
      throttle: (els.monkeyThrottle && els.monkeyThrottle.value) || "",
      seed: (els.monkeySeed && els.monkeySeed.value || "").trim(),
      verbose: (els.monkeyVerbose && els.monkeyVerbose.value) || "0",
      pct: pct,
      ignore_crashes: !!(els.monkeyIgnoreCrashes && els.monkeyIgnoreCrashes.checked),
      ignore_timeouts: !!(els.monkeyIgnoreTimeouts && els.monkeyIgnoreTimeouts.checked),
      ignore_security: !!(els.monkeyIgnoreSecurity && els.monkeyIgnoreSecurity.checked),
      monitor_native_crashes: !!(els.monkeyMonitorNative && els.monkeyMonitorNative.checked),
      // 新增：按时长（分钟）运行 / 同步 logcat 抓取（追加在既有参数之后，兼容旧调用）
      run_minutes: minutes,
      logcat: !(els.monkeyLogcat && !els.monkeyLogcat.checked),
      save_dir: saveDir(),
    };
  }

  function setMonkeyRunning(running) {
    monkeyRunning = !!running;
    if (els.monkeyStart) {
      els.monkeyStart.disabled = monkeyRunning;
      markBtnBusy(els.monkeyStart, monkeyRunning);
    }
    if (els.monkeyStop) els.monkeyStop.disabled = !monkeyRunning;
  }

  function onMonkeyState(p) {
    const runs = p.runs || [];
    // 后端 _monkey_runs 按插入顺序保留历史记录（旧设备停止后仍在数组里），
    // 绝不能简单取 runs[0]：先跑 A 再跑 B 时会一直显示 A 的旧数据。
    // 展示优先级：正在运行的设备 > 最近启动的设备（started 最大）。
    let main = null;
    if (runs.length) {
      const live = runs.filter((r) => r && r.running);
      const pool = live.length ? live : runs;
      main = pool.reduce((best, r) => {
        const t = Number(r.started) || 0;
        const bt = best ? (Number(best.started) || 0) : -1;
        return t > bt ? r : best;
      }, null);
    }
    // 先记本次跃变再更新，保证即使下面走早退路径也不会漏更新水位。
    const wasRunning = monkeyWasRunning;
    const nowRunning = !!p.running;
    monkeyWasRunning = nowRunning;
    setMonkeyRunning(nowRunning);
    if (!main) {
      if (els.monkeyStats) els.monkeyStats.hidden = true;
      if (els.monkeyOutput) els.monkeyOutput.hidden = true;
      return;
    }
    if (els.monkeyPreview) {
      els.monkeyPreview.textContent = main.script || "";
      els.monkeyPreview.title = main.script || "";
    }
    if (els.monkeyStats) {
      els.monkeyStats.hidden = false;
      if (els.monkeyStatEvents) els.monkeyStatEvents.textContent = "事件 " + (main.events || 0);
      if (els.monkeyStatCrashes) els.monkeyStatCrashes.textContent = "崩溃 " + (main.crashes || 0);
      if (els.monkeyStatAnrs) els.monkeyStatAnrs.textContent = "ANR " + (main.anrs || 0);
      if (els.monkeyStatElapsed) {
        els.monkeyStatElapsed.textContent = Math.floor(main.elapsed || 0) + " 秒"
          + (runs.length > 1 ? " · " + runs.length + " 台" : "");
      }
      if (els.monkeyStatRemaining) {
        const remaining = main.remaining;
        if (remaining != null && p.running) {
          els.monkeyStatRemaining.hidden = false;
          els.monkeyStatRemaining.textContent = "剩余 " + Math.ceil(remaining) + " 秒";
        } else if (main.auto_stopped) {
          els.monkeyStatRemaining.hidden = false;
          els.monkeyStatRemaining.textContent = "定时已停止";
        } else {
          els.monkeyStatRemaining.hidden = true;
        }
      }
    }
    if (els.monkeyOutput) {
      els.monkeyOutput.hidden = false;
      els.monkeyOutput.textContent = (main.output || []).join("\n");
      els.monkeyOutput.scrollTop = els.monkeyOutput.scrollHeight;
    }
    // 日志落盘路径：测试报告 / 分段日志 / 崩溃即时文件 / 同步 logcat，随状态显示。
    if (els.monkeyLogPaths) {
      const hasPaths = !!(main.log_dir || main.report_file || main.incident_file ||
        main.logcat_file || main.status_dir ||
        (main.log_files && main.log_files.length));
      els.monkeyLogPaths.hidden = !hasPaths;
      if (hasPaths) {
        if (els.monkeyLogDir) els.monkeyLogDir.textContent = main.log_dir || "—";
        if (els.monkeyReportFile) els.monkeyReportFile.textContent = main.report_file || "—";
        if (els.monkeyIncidentFile) els.monkeyIncidentFile.textContent = main.incident_file || "—";
        if (els.monkeyLogcatFile) {
          els.monkeyLogcatFile.textContent = main.logcat_ok
            ? (main.logcat_file || "—") : "未启用/失败";
        }
        if (els.monkeyStatusDir) {
          els.monkeyStatusDir.textContent = main.status_dir || "—";
        }
        if (els.monkeyLogFiles) {
          els.monkeyLogFiles.textContent = (main.log_files || [])
            .map((p) => String(p).split(/[\\/]/).pop()).join("、") || "—";
        }
      }
    }
    // 后端失败原因（黑/白名单 push 失败 / 线程异常）必须显式告知用户：
    // 否则点「启动」后事件数 0、输出空，用户无从得知被后端拒绝（且绝不退化成
    // 全系统压测）。按会话 started|serial 去重，避免 0.8s 状态广播反复刷屏。
    const errKey = String(main.started || "") + "|" + String(main.serial || "");
    if (main.error && errKey !== monkeyLastErrorKey) {
      monkeyLastErrorKey = errKey;
      pushStatus("err", "⚠ Monkey 异常：" + main.error);
    }
    // 系统级 logcat 告警（watchdog / native crash / 重启等）：结束跃变时汇总一次，
    // 运行期间已由后端按 tag 限频推状态栏，这里不重复弹窗。
    if (wasRunning && !nowRunning && (main.logcat_alerts || []).length) {
      pushStatus("warn", "⚠ Monkey 期间 Logcat 捕获 " + main.logcat_alerts.length
        + " 条系统级异常告警，详见报告。");
    }
    // 结束且发现崩溃 / ANR：只在「运行中→结束」这一次跃变时提示。
    // 后端每 0.8s 广播一次状态，若每帧都弹会刷屏；跃变判断保证只弹一次。
    if (wasRunning && !nowRunning && ((main.crashes || 0) > 0 || (main.anrs || 0) > 0)) {
      pushStatus("warn", "⚠ Monkey 结束：" + (main.crashes || 0) + " 次崩溃 / "
        + (main.anrs || 0) + " 次 ANR，详见输出。");
    }
  }

  async function refreshMonkeyState() {
    const res = await callApi(api.monkey_state());
    if (!res || res.ok === false) return;  // 关窗中 / 调用失败：静默，不动按钮态
    onMonkeyState({ runs: res.runs || [], running: !!res.running });
  }

  async function startMonkey() {
    if (monkeyRunning) return;
    saveMonkeySettings();   // 启动前把当前设置（含防抖未落盘的输入）强制落盘
    const params = monkeyCollectParams();
    if (monkeyNeedsPackages() && !params.packages.length) {
      return pushStatus("warn", "⚠ 请先勾选至少一个应用，或切换到「全系统」模式。");
    }
    // 事件数与时长二选一：两个都空时早退，给出明确提示（后端也会校验，这里省一次往返）。
    if (!String(params.event_count || "").trim() &&
        !String(params.run_minutes || "").trim()) {
      return pushStatus("warn", "⚠ 请填写「事件数」或「运行时长(分钟)」之一。");
    }
    setMonkeyRunning(true);  // 乐观置按钮态，后端事件为最终对账
    // 黑 / 白名单模式：勾选的包只走第 19 参 list_packages（后端 --pkg-*-file），
    // 第 2 参 packages（-p 指定应用）必须留空 —— 后端对两者做互斥校验，
    // 同时传会把名单模式直接判为「混用」而拒绝启动。
    const startPackages = params.list_mode ? [] : params.packages;
    const res = await callApi(api.monkey_start(null, startPackages, params.event_count,
      params.throttle, params.seed, params.verbose, params.pct,
      params.ignore_crashes, params.ignore_timeouts, params.ignore_security,
      params.monitor_native_crashes, false, "",
      // 第 13 位 duration（秒）已移除，留空串占位对齐后端签名；
      // 之后依次是 log_level / run_minutes / logcat / buffers / save_dir
      null, params.run_minutes, params.logcat, [], params.save_dir,
      params.list_mode, params.packages, params.capture_status));
    if (!res) { setMonkeyRunning(false); return; }
    if (res.ok === false) {
      setMonkeyRunning(false);
      return pushStatus("err", "⚠ Monkey 启动失败：" + (res.reason || "未知原因"));
    }
    if (res.script && els.monkeyPreview) els.monkeyPreview.textContent = res.script;
    if (els.monkeyStats) els.monkeyStats.hidden = false;
    if (els.monkeyOutput) { els.monkeyOutput.hidden = false; els.monkeyOutput.textContent = ""; }
    pushStatus("info", "已启动 Monkey：" + (res.desc || "") + "（" + (res.devices || []).length + " 台）");
  }

  async function stopMonkey() {
    if (!monkeyRunning) return;
    const res = await callApi(api.monkey_stop(null));
    if (!res) return;
    if (res.ok === false) {
      return pushStatus("err", "⚠ Monkey 停止失败：" + (res.reason || "未知原因"));
    }
    setMonkeyRunning(false);
    pushStatus("ok", "✓ 已请求停止 Monkey");
  }

  async function exportMonkeyReport() {
    if (!els.monkeyExport) return;
    markBtnBusy(els.monkeyExport, true);
    const res = await callApi(api.monkey_export_report());
    markBtnBusy(els.monkeyExport, false);
    if (!res || res.ok === false) {
      const why = (res && res.reason === "no_data")
        ? "还没有 Monkey 运行记录，先启动测试" : ((res && res.reason) || "未知原因");
      showToast("warn", "报告导出失败：" + why);
      return;
    }
    const htmlPath = res.html || "";
    showToast("ok", "✓ Monkey 报告已生成（崩溃 " + (res.crashes || 0)
      + " / ANR " + (res.anrs || 0) + "）"
      + (htmlPath ? "：可视化版已打开" : "：" + res.path));
    pushStatus("ok", "✓ Monkey 报告：" + (htmlPath || res.path)
      + (htmlPath && res.path ? "（文本版：" + res.path + "）" : ""));
    // 可视化报告就是拿来读的：导出后直接用默认浏览器打开（与性能报告一致）。
    if (htmlPath && api.open_local_file) {
      const r = await callApi(api.open_local_file(htmlPath));
      if (r && r.ok === false) {
        pushStatus("err", "⚠ 未能打开可视化报告：" + (r.reason || "未知原因"));
      }
    }
  }

  function setApkRunning(running) {
    apkInFlight = !!running;
    syncToolButtons();
  }

  /* ---------------- 设备信息快照 ---------------- */
  let devInfoSerial = "";
  let devInfoText = "";
  let devInfoProps = null;       // 本次读取的全量属性 dict（null=未读/摘要态）
  let devInfoInfo = null;        // 本次读取的 device_info.info（含当前分辨率/密度）
  let devInfoPropsView = false;  // 当前是否正在看「全部属性」面板
  let devInfoScreenView = false; // 当前是否正在看「屏幕参数」面板
  // 两个视图布尔互斥：进 A 必须退 B，否则 renderDevInfo 末尾会画到已隐藏的面板。

  async function openDeviceInfo(serial) {
    if (!serial) return;
    devInfoSerial = serial;
    devInfoText = "";
    devInfoProps = null;
    devInfoInfo = null;
    devInfoPropsView = false;
    devInfoScreenView = false;
    setDevInfoPropsButton(false);
    setDevInfoScreenButton(false);
    els.devinfoTitle.textContent = "设备信息 · " + serial;
    els.devinfoRows.innerHTML = '<div class="devinfo-empty dim">读取中…</div>';
    els.devinfoModal.classList.remove("hidden");
    await loadDeviceInfo();
  }

  async function loadDeviceInfo() {
    if (!devInfoSerial) return;
    // 记下「这次是给哪台设备读的」：连点两张卡的 ⓘ 时，先发的请求可能后回来，
    // 把后一台的弹窗内容覆盖成前一台的（标题是 B、内容是 A，最容易被当成
    // 「设备信息读错了」）。回包时对不上就直接丢弃。
    const serial = devInfoSerial;
    if (els.devinfoRefresh) markBtnBusy(els.devinfoRefresh, true);
    const res = await callApi(api.device_info(serial));
    if (!res || serial !== devInfoSerial) {
      if (els.devinfoRefresh) markBtnBusy(els.devinfoRefresh, false);
      return;
    }
    if (res.ok === false) {
      if (els.devinfoRefresh) markBtnBusy(els.devinfoRefresh, false);
      devInfoProps = null;
      devInfoInfo = null;
      els.devinfoRows.innerHTML = "";
      const p = document.createElement("div");
      p.className = "devinfo-empty err";
      p.textContent = res.reason || "读取失败";
      els.devinfoRows.appendChild(p);
      return;
    }
    devInfoText = res.text || "";
    devInfoProps = (res.props && typeof res.props === "object") ? res.props : {};
    devInfoInfo = (res.info && typeof res.info === "object") ? res.info : {};
    devInfoRowsCache = res.rows || [];
    els.devinfoRows.innerHTML = "";
    (devInfoRowsCache).forEach(([k, v]) => {
      const row = document.createElement("div");
      row.className = "devinfo-row";
      const kk = document.createElement("span");
      kk.className = "k";
      kk.textContent = k;
      const vv = document.createElement("span");
      vv.className = "v";
      vv.textContent = v;
      // 值支持「单击复制整项 / 拖选复制片段」：title 给首次使用者一点提示，
      // 具体判断在 mouseup 里按选区是否落在本节点做区分。
      vv.title = "单击复制整项，拖动可选中部分复制";
      vv.addEventListener("mouseup", (e) => onDevInfoValueMouseUp(e, vv, String(v)));
      row.appendChild(kk); row.appendChild(vv);
      els.devinfoRows.appendChild(row);
    });
    if (!(res.rows || []).length) {
      // 命令全部失败（例如设备刚掉线）时会得到「成功但没有任何一项」——
      // 留个说明，别让用户对着一个空白框猜。
      const p = document.createElement("div");
      p.className = "devinfo-empty dim";
      p.textContent = "没有读到任何信息：设备可能已断开，或系统命令被限制";
      els.devinfoRows.appendChild(p);
    }
    if (els.devinfoRefresh) markBtnBusy(els.devinfoRefresh, false);
    // 刷新时若正在看子面板，重绘它以吃到最新数据；否则保持摘要视图。
    if (devInfoPropsView) renderDevInfoProps("");
    else if (devInfoScreenView) renderDevInfoScreen();
  }

  function setDevInfoPropsButton(on) {
    if (!els.devinfoProps) return;
    els.devinfoProps.textContent = on ? "返回摘要" : "全部属性";
    els.devinfoProps.classList.toggle("accent", !!on);
  }

  // 全部属性面板：按 key 前缀分组、可搜索、单项/拖选复制。
  // 数据来自 device_info 同一次 adb 读回的 props，不额外请求后端。
  // 搜索框只建一次，输入时只重绘列表容器 —— 否则每敲一个字符就整体重建，
  // input 失焦、光标跳到末尾，根本没法连续输入。
  function renderDevInfoProps(query) {
    els.devinfoRows.innerHTML = "";
    const props = devInfoProps || {};
    const bar = document.createElement("div");
    bar.className = "devinfo-props-bar";
    const input = document.createElement("input");
    input.type = "text";
    input.className = "devinfo-props-search";
    input.placeholder = "搜索属性名或值…";
    input.value = String(query || "");
    input.setAttribute("aria-label", "搜索属性");
    const count = document.createElement("span");
    count.className = "devinfo-props-count dim";
    bar.appendChild(input); bar.appendChild(count);
    const list = document.createElement("div");
    list.className = "devinfo-props-list";
    els.devinfoRows.appendChild(bar);
    els.devinfoRows.appendChild(list);

    const draw = (q) => {
      const needle = String(q || "").trim().toLowerCase();
      list.innerHTML = "";
      const entries = Object.keys(props)
        .filter((k) => !needle || k.toLowerCase().indexOf(needle) >= 0 ||
                String(props[k]).toLowerCase().indexOf(needle) >= 0)
        .sort();
      count.textContent = entries.length + " / " + Object.keys(props).length + " 项";
      if (!entries.length) {
        const p = document.createElement("div");
        p.className = "devinfo-empty dim";
        p.textContent = needle ? "没有匹配的属性" : "设备未返回属性数据";
        list.appendChild(p);
        return;
      }
      // 按前缀分段（ro. / persist. / sys. / vendor. / 其它），段间插小标题。
      let lastGroup = null;
      entries.forEach((k) => {
        const dot = k.indexOf(".");
        const prefix = dot > 0 ? k.slice(0, dot) : "其它";
        const group = ["ro", "persist", "sys", "vendor"].indexOf(prefix) >= 0
          ? prefix : "其它";
        if (group !== lastGroup) {
          const h = document.createElement("div");
          h.className = "devinfo-props-group";
          h.textContent = group;
          list.appendChild(h);
          lastGroup = group;
        }
        const row = document.createElement("div");
        row.className = "devinfo-row devinfo-prop-row";
        const kk = document.createElement("span");
        kk.className = "k";
        kk.textContent = k;
        kk.title = k;
        const vv = document.createElement("span");
        vv.className = "v";
        const val = String(props[k]);
        vv.textContent = val;
        vv.title = "单击复制整项，拖动可选中部分复制";
        vv.addEventListener("mouseup", (e) => onDevInfoValueMouseUp(e, vv, val));
        row.appendChild(kk); row.appendChild(vv);
        list.appendChild(row);
      });
    };
    input.addEventListener("input", () => draw(input.value));
    draw(query);
  }

  function toggleDevInfoProps() {
    if (!devInfoSerial) return;
    devInfoPropsView = !devInfoPropsView;
    if (devInfoPropsView) devInfoScreenView = false;  // 互斥
    setDevInfoPropsButton(devInfoPropsView);
    setDevInfoScreenButton(devInfoScreenView);
    if (devInfoPropsView) {
      renderDevInfoProps("");
    } else {
      renderDevInfoSummary();
    }
  }

  // 从缓存重绘摘要（结构必须与 loadDeviceInfo 里的摘要渲染一致）。
  let devInfoRowsCache = [];
  function renderDevInfoSummary() {
    els.devinfoRows.innerHTML = "";
    (devInfoRowsCache || []).forEach(([k, v]) => {
      const row = document.createElement("div");
      row.className = "devinfo-row";
      const kk = document.createElement("span");
      kk.className = "k"; kk.textContent = k;
      const vv = document.createElement("span");
      vv.className = "v"; vv.textContent = v;
      vv.title = "单击复制整项，拖动可选中部分复制";
      vv.addEventListener("mouseup", (e) => onDevInfoValueMouseUp(e, vv, String(v)));
      row.appendChild(kk); row.appendChild(vv);
      els.devinfoRows.appendChild(row);
    });
  }

  function setDevInfoScreenButton(on) {
    if (!els.devinfoScreen) return;
    els.devinfoScreen.textContent = on ? "返回摘要" : "屏幕参数";
    els.devinfoScreen.classList.toggle("accent", !!on);
  }

  // 屏幕参数面板：显示当前分辨率/密度，预设一键填入 + 自定义输入，应用/恢复。
  // 改的是临时值（wm size/density），恢复走系统原生 wm reset，无需记原值。
  const DEV_SCREEN_SIZES = ["720x1280", "1080x1920", "1920x1080", "1280x720"];
  const DEV_SCREEN_DENSITIES = ["320", "480"];
  function renderDevInfoScreen() {
    els.devinfoRows.innerHTML = "";
    const info = devInfoInfo || {};
    const curSize = info.resolution_override || info.resolution || "—";
    const curDen = info.density || "—";

    const cur = document.createElement("div");
    cur.className = "devinfo-screen-cur";
    cur.textContent = "当前：分辨率 " + curSize + " · 密度 " + curDen + " dpi";
    els.devinfoRows.appendChild(cur);

    const mkRow = (label, presets, inputId) => {
      const row = document.createElement("div");
      row.className = "devinfo-screen-row";
      const lab = document.createElement("span");
      lab.className = "devinfo-screen-label"; lab.textContent = label;
      row.appendChild(lab);
      presets.forEach((v) => {
        const b = document.createElement("button");
        b.type = "button"; b.className = "btn tiny devinfo-preset";
        b.textContent = v;
        b.addEventListener("click", () => {
          const inp = els.devinfoRows.querySelector("#" + inputId);
          if (inp) inp.value = v;
        });
        row.appendChild(b);
      });
      const inp = document.createElement("input");
      inp.type = "text"; inp.className = "devinfo-screen-input";
      inp.id = inputId;
      inp.placeholder = inputId === "devinfo-size-in" ? "如 720x1280" : "如 320";
      inp.setAttribute("aria-label", label);
      row.appendChild(inp);
      els.devinfoRows.appendChild(row);
    };
    mkRow("分辨率", DEV_SCREEN_SIZES, "devinfo-size-in");
    mkRow("密度", DEV_SCREEN_DENSITIES, "devinfo-density-in");

    const acts = document.createElement("div");
    acts.className = "devinfo-screen-acts";
    const apply = document.createElement("button");
    apply.type = "button"; apply.className = "btn accent";
    apply.textContent = "应用设置";
    apply.addEventListener("click", applyDevScreen);
    const reset = document.createElement("button");
    reset.type = "button"; reset.className = "btn";
    reset.textContent = "恢复物理值";
    reset.addEventListener("click", resetDevScreen);
    acts.appendChild(apply); acts.appendChild(reset);
    els.devinfoRows.appendChild(acts);

    const tip = document.createElement("div");
    tip.className = "devinfo-screen-tip dim";
    tip.textContent = "改动为临时值，重启设备或「恢复物理值」即还原；作用于当前弹窗设备。";
    els.devinfoRows.appendChild(tip);
  }

  function toggleDevInfoScreen() {
    if (!devInfoSerial) return;
    devInfoScreenView = !devInfoScreenView;
    if (devInfoScreenView) devInfoPropsView = false;  // 互斥
    setDevInfoScreenButton(devInfoScreenView);
    setDevInfoPropsButton(devInfoPropsView);
    if (devInfoScreenView) renderDevInfoScreen();
    else renderDevInfoSummary();
  }

  async function applyDevScreen() {
    if (!devInfoSerial) return;
    const size = (els.devinfoRows.querySelector("#devinfo-size-in") || {}).value || "";
    const density = (els.devinfoRows.querySelector("#devinfo-density-in") || {}).value || "";
    if (!size.trim() && !density.trim()) {
      return pushStatus("warn", "请填写分辨率或密度");
    }
    const res = await callApi(api.screen_params_set(devInfoSerial, size.trim(), density.trim()));
    if (!res) return;
    if (res.ok === false) {
      return pushStatus("err", "⚠ 设置屏幕参数失败：" + (res.reason || "未知原因"));
    }
    pushStatus("ok", "✓ 屏幕参数已应用，点刷新看当前值");
  }

  async function resetDevScreen() {
    if (!devInfoSerial) return;
    const res = await callApi(api.screen_params_reset(devInfoSerial));
    if (!res) return;
    if (res.ok === false) {
      return pushStatus("err", "⚠ 恢复屏幕参数失败：" + (res.reason || "未知原因"));
    }
    pushStatus("ok", "✓ 已恢复物理分辨率与密度，点刷新看当前值");
  }

  function closeDevInfo() {
    els.devinfoModal.classList.add("hidden");
    devInfoSerial = "";
    devInfoProps = null;
    devInfoInfo = null;
    devInfoPropsView = false;
    devInfoScreenView = false;
    setDevInfoPropsButton(false);
    setDevInfoScreenButton(false);
  }

  function copyDevInfo() {
    if (!devInfoText) return pushStatus("warn", "还没有可复制的信息");
    const done = (ok) => pushStatus(ok ? "ok" : "warn",
      ok ? "✓ 已复制设备信息" : "复制失败：请手动选中后复制");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(devInfoText).then(() => done(true))
        .catch(() => done(copyViaExec(devInfoText)));
    } else {
      done(copyViaExec(devInfoText));
    }
  }

  // 设备信息某一项值：单击复制整项，拖动选中则只复制选中的片段。
  // 关键在 mouseup 时读选区——此时拖选的选区仍在，纯单击则选区为空/折叠。
  function onDevInfoValueMouseUp(e, node, fullValue) {
    if (e && e.button === 2) return;   // 右键交给系统菜单，不抢
    let text = fullValue;
    let part = false;
    try {
      const sel = window.getSelection && window.getSelection();
      if (sel && !sel.isCollapsed && sel.toString()) {
        // 选区必须完整落在本项值内，才当作「片段复制」；跨项的选区仍按整项，
        // 免得把用户框选的多行内容误当成这一项。
        const inside = sel.anchorNode && sel.focusNode
          && node.contains(sel.anchorNode) && node.contains(sel.focusNode);
        if (inside) { text = sel.toString(); part = true; }
      }
    } catch (_) { /* 选区 API 不可用就退回整项复制 */ }
    if (!text) return;
    const done = (ok) => pushStatus(ok ? "ok" : "warn",
      ok ? ("✓ 已复制" + (part ? "选中内容" : "该项值")) : "复制失败：请手动选中后复制");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => done(true))
        .catch(() => done(copyViaExec(text)));
    } else {
      done(copyViaExec(text));
    }
    // 视觉反馈 + 清掉残留选区，避免下次纯单击误判成「片段」。
    node.classList.add("just-copied");
    setTimeout(() => node.classList.remove("just-copied"), 700);
    try {
      const sel = window.getSelection && window.getSelection();
      if (sel && sel.removeAllRanges) sel.removeAllRanges();
    } catch (_) { /* ignore */ }
  }

  function copyViaExec(text) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.top = "-1000px";
      document.body.appendChild(ta);
      ta.focus(); ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }


  /* 工具区子 tab（截图 / 录屏 / 投屏 / 应用安装 / 诊断包）：每项一个子 tab，
     整页展示该项全部功能，互不挤压。顺序可长按拖动调整，落盘到 config.json 的
     tool_tab_order；上次停留的子 tab 记在 tool_active_tab。
     tab 的 key 一律从 DOM 推导（data-tool-tab 只在 index.html 写一份），
     将来增删一项只改 HTML，不必记得同步 JS 常量。 */
  function toolTabKeys() {
    const bar = document.getElementById("tool-subtabs");
    if (!bar) return [];
    return Array.from(bar.querySelectorAll(".tool-subtab"))
      .map((b) => b.dataset.toolTab).filter(Boolean);
  }

  function toolTabBtn(key) {
    return document.querySelector('#tool-subtabs .tool-subtab[data-tool-tab="' + key + '"]');
  }
  function toolTabPane(key) {
    return document.querySelector('#tool-panes .tool-pane[data-tool-pane="' + key + '"]');
  }

  /* 切换子 tab：只显示对应面板，其余 hidden；按钮 active / aria-selected 同步。
     persist 默认 true（用户点击 / 方向键切换都记）；启动回填时传 false，
     避免「打开就写一次盘」。 */
  function switchToolTab(key, opts) {
    const keys = toolTabKeys();
    if (!keys.length) return;
    // 配置里存的是已删除的 tab（版本变动）→ 回退到当前顺序里的第一项
    if (keys.indexOf(key) === -1) key = keys[0];
    keys.forEach((k) => {
      const active = k === key;
      const btn = toolTabBtn(k), pane = toolTabPane(k);
      if (btn) {
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
        // roving tabindex：Tab 键只停在当前子 tab 上，切换用方向键（ARIA tabs 规范）
        btn.tabIndex = active ? 0 : -1;
      }
      if (pane) pane.hidden = !active;
    });
    const changed = toolActiveTab !== key;
    toolActiveTab = key;
    // 值没变就不写盘：连点同一个子 tab、方向键绕一圈回到原项时都省一次
    // 「读-合并-写」；启动回填（persist:false）只更新内存值。
    if (changed && (!opts || opts.persist !== false)) {
      persistPref("tool_active_tab", key);
    }
    // 切回 Monkey 面板时主动拉一次状态：测试可能在别的 tab 跑完 / 起崩，
    // 事件在离开期间已推送过，按钮态与输出面板此刻要重新对齐。
    if (key === "monkey") {
      if (typeof refreshMonkeyState === "function") refreshMonkeyState();
      maybeAutoLoadMonkeyPackages();
    }
  }

  function bindToolSubtabs() {
    toolTabKeys().forEach((k) => {
      const btn = toolTabBtn(k);
      if (!btn) return;
      // 长按拖动刚结束会紧随一个 click：此时已换位，若再切换就跳回原 tab，
      // 故用 toolTabClickGuard 压制这次 click（与指令卡同思路）。
      btn.addEventListener("click", () => {
        if (toolTabClickGuard && Date.now() < toolTabClickGuard) return;
        switchToolTab(k);
      });
      btn.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); switchToolTab(k); return; }
        // 方向键 / Home / End 在子 tab 间移动并激活；顺序取 DOM（= 拖动后的视觉顺序）
        const step = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
        if (!step && ev.key !== "Home" && ev.key !== "End") return;
        ev.preventDefault();
        const tabs = Array.from(document.querySelectorAll("#tool-subtabs .tool-subtab"));
        if (!tabs.length) return;
        const idx = tabs.indexOf(btn);
        let next;
        if (ev.key === "Home") next = 0;
        else if (ev.key === "End") next = tabs.length - 1;
        else next = (idx + step + tabs.length) % tabs.length;
        const nb = tabs[next];
        if (nb) { switchToolTab(nb.dataset.toolTab); nb.focus(); }
      });
    });
  }

  /* Logcat 子 tab（落盘抓取 / 实时监控）：与工具页同一套子 tab 视觉，但只有两项、
     顺序固定（无需长按拖动排序）。点击切换 + 方向键 / Enter / Space 激活；上次停留项
     记在 lc_active_tab（与 tool_active_tab 同一套「只记 key、失效回退」约定）。
     tab 的 key 一律从 DOM 推导（data-lc-tab 只在 index.html 写一份）。 */
  function lcTabKeys() {
    const bar = document.getElementById("lc-subtabs");
    if (!bar) return [];
    return Array.from(bar.querySelectorAll(".tool-subtab"))
      .map((b) => b.dataset.lcTab).filter(Boolean);
  }
  function lcTabBtn(key) {
    return document.querySelector('#lc-subtabs .tool-subtab[data-lc-tab="' + key + '"]');
  }
  function lcTabPane(key) {
    return document.querySelector('#lc-panes .tool-pane[data-lc-pane="' + key + '"]');
  }

  /* 切换子 tab：只显示对应面板，其余 hidden；按钮 active / aria-selected 同步。
     persist 默认 true（用户点击 / 方向键切换都记）；启动回填时传 false，
     避免「打开就写一次盘」。 */
  function switchLcTab(key, opts) {
    const keys = lcTabKeys();
    if (!keys.length) return;
    // 配置里存的是已删除的 tab（版本变动）→ 回退到当前顺序里的第一项
    if (keys.indexOf(key) === -1) key = keys[0];
    keys.forEach((k) => {
      const active = k === key;
      const btn = lcTabBtn(k), pane = lcTabPane(k);
      if (btn) {
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
        // roving tabindex：Tab 键只停在当前子 tab 上，切换用方向键（ARIA tabs 规范）
        btn.tabIndex = active ? 0 : -1;
      }
      if (pane) pane.hidden = !active;
    });
    const changed = lcActiveTab !== key;
    lcActiveTab = key;
    // 值没变就不写盘：连点同一个子 tab、方向键绕一圈回到原项时都省一次「读-合并-写」
    if (changed && (!opts || opts.persist !== false)) {
      persistPref("lc_active_tab", key);
    }
  }

  function bindLcSubtabs() {
    lcTabKeys().forEach((k) => {
      const btn = lcTabBtn(k);
      if (!btn) return;
      btn.addEventListener("click", () => switchLcTab(k));
      btn.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); switchLcTab(k); return; }
        // 方向键在子 tab 间移动并激活；顺序取 DOM（固定两项，capture → monitor）
        const step = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
        if (!step) return;
        ev.preventDefault();
        const tabs = Array.from(document.querySelectorAll("#lc-subtabs .tool-subtab"));
        if (!tabs.length) return;
        const idx = tabs.indexOf(btn);
        const nb = tabs[(idx + step + tabs.length) % tabs.length];
        if (nb) { switchLcTab(nb.dataset.lcTab); nb.focus(); }
      });
    });
  }

  /* ---- 子 tab 长按拖动排序（与指令卡同一套长按手势）---- */
  // 每张子 tab 左侧注入拖拽手柄（两列圆点），但长按手势绑在整颗按钮上——点哪都能拖。
  function injectToolTabGrips() {
    toolTabKeys().forEach((k) => {
      const btn = toolTabBtn(k);
      if (!btn || btn.querySelector(".tool-grip")) return;
      const grip = document.createElement("span");
      grip.className = "tool-grip";
      grip.setAttribute("aria-hidden", "true");
      grip.title = "长按拖动以调整工具顺序";
      grip.innerHTML = TOOL_GRIP_SVG;
      btn.insertBefore(grip, btn.firstChild);
    });
  }

  function loadToolTabOrder(raw) {
    toolTabOrder = String(raw || "").split(",").map((s) => s.trim()).filter(Boolean);
  }

  /* 按给定 key 顺序重排子 tab 按钮与对应面板（按钮 / 面板始终一一对应）。 */
  function reorderToolTabs(keys) {
    const bar = document.getElementById("tool-subtabs");
    const panes = document.getElementById("tool-panes");
    if (!bar || !panes) return;
    keys.forEach((k) => {
      const btn = toolTabBtn(k), pane = toolTabPane(k);
      if (btn) bar.appendChild(btn);
      if (pane) panes.appendChild(pane);
    });
  }

  /* 按保存顺序重排子 tab 按钮与对应面板（启动时 / 拖动结束后调用）。
     不在顺序表里的补到末尾 —— 以页面上真实存在的按钮 ∪ 面板为准，
     将来加一项只改 HTML 就能自动纳入，不用回来改这里。 */
  function applyToolTabOrder() {
    const bar = document.getElementById("tool-subtabs");
    const panes = document.getElementById("tool-panes");
    if (!bar || !panes || !toolTabOrder.length) return;
    const keys = [];
    const add = (k) => { if (k && keys.indexOf(k) === -1) keys.push(k); };
    Array.from(bar.querySelectorAll(".tool-subtab")).forEach((b) => add(b.dataset.toolTab));
    Array.from(panes.querySelectorAll(".tool-pane")).forEach((p) => add(p.dataset.toolPane));
    if (!keys.length) return;
    const seen = new Set();
    const order = [];
    toolTabOrder.forEach((k) => {
      if (keys.indexOf(k) !== -1 && !seen.has(k)) { order.push(k); seen.add(k); }
    });
    keys.forEach((k) => { if (!seen.has(k)) order.push(k); });
    reorderToolTabs(order);
  }

  function saveToolTabOrder() {
    const bar = document.getElementById("tool-subtabs");
    if (!bar) return;
    // 按子 tab 在 DOM 里的真实顺序排列（拖动后已重排），不要反向用固定的
    // 这个固定数组去 filter——那样只会还原成默认顺序，丢掉用户刚拖好的顺序。
    toolTabOrder = Array.from(bar.querySelectorAll(".tool-subtab"))
      .map((b) => b.dataset.toolTab);
    persistPref("tool_tab_order", toolTabOrder.join(","));
  }

  function beginToolTabDrag() {
    const d = toolTabDrag;
    if (!d) return;
    d.timer = null; d.active = true;
    d.tab.classList.add("is-dragging");
    document.body.classList.add("tool-sorting");
  }
  function endToolTabDrag() {
    const d = toolTabDrag; toolTabDrag = null;
    if (!d) return;
    if (d.timer) { clearTimeout(d.timer); d.timer = null; }
    d.tab.classList.remove("is-dragging");
    document.body.classList.remove("tool-sorting");
  }

  function onToolTabPointerDown(ev) {
    if (ev.button !== undefined && ev.button !== 0) return;   // 只认左键
    if (toolTabDrag) endToolTabDrag();
    const btn = ev.target.closest && ev.target.closest(".tool-subtab");
    if (!btn) return;
    toolTabDrag = {
      tab: btn, x: ev.clientX || 0, y: ev.clientY || 0, active: false,
      // 记录拖动前的顺序：中途按 Esc / 失焦取消时按它还原
      prev: toolTabKeys(),
      timer: setTimeout(beginToolTabDrag, TOOL_LONGPRESS_MS),
    };
  }
  function onToolTabPointerMove(ev) {
    const d = toolTabDrag;
    if (!d) return;
    const x = ev.clientX || 0, y = ev.clientY || 0;
    if (!d.active) {
      // 还没到长按时限就移动超阈值 = 用户想点别处，放弃这次长按
      if (Math.abs(x - d.x) > TOOL_DRAG_SLOP || Math.abs(y - d.y) > TOOL_DRAG_SLOP) endToolTabDrag();
      return;
    }
    if (ev.cancelable) ev.preventDefault();
    const hit = (document.elementFromPoint ? document.elementFromPoint(x, y) : null);
    const over = hit && hit.closest ? hit.closest(".tool-subtab") : null;
    const bar = document.getElementById("tool-subtabs");
    if (!over || !bar || over === d.tab) return;
    const r = over.getBoundingClientRect();
    // 子 tab 在窄窗口会换行（flex-wrap）。同一行按水平中线判断插前/插后；
    // 跨行时按垂直中线判断（指针在目标行下方 = 插到它后面），否则永远只能
    // 在「同一行内」换位，拖到第二行会插错位置。
    const cy = ev.clientY || 0;
    const sameRow = Math.abs(cy - (r.top + r.height / 2)) < r.height / 2;
    const after = sameRow
      ? (ev.clientX || 0) > r.left + r.width / 2
      : cy > r.top + r.height / 2;
    // 换位时其余子 tab 主动让位（FLIP 平滑滑开），被拖的这颗保持抬起态。
    animateReorder(bar, d.tab, () => {
      bar.insertBefore(d.tab, after ? over.nextSibling : over);
    });
  }
  function onToolTabPointerUp() {
    const d = toolTabDrag;
    if (!d) return;
    if (!d.active) { endToolTabDrag(); return; }   // 短按 = 普通切换，交给 click
    const tab = d.tab;
    endToolTabDrag();   // 移除抬起态：transform/opacity 过渡让子 tab 平滑落回
    toolTabClickGuard = Date.now() + 350;
    saveToolTabOrder();
    // 按钮顺序拖动中已 insertBefore 就位。这里只按按钮当前顺序同步面板，不再
    // appendChild 按钮——那会把刚落位、过渡进行中的按钮节点搬走，打断落位动画。
    const panes = document.getElementById("tool-panes");
    const bar = document.getElementById("tool-subtabs");
    if (panes && bar) {
      Array.from(bar.querySelectorAll(".tool-subtab")).forEach((b) => {
        const p = toolTabPane(b.dataset.toolTab);
        if (p) panes.appendChild(p);
      });
    }
    // 焦点兜底：节点未搬动时通常仍在这颗上；若丢了则还给被拖的那颗
    restoreToolTabFocus(tab);
    pushStatus("info", "✓ 工具顺序已保存（长按子 tab 可再次调整）");
  }

  /* 重排后把焦点还给某颗子 tab。
     为什么不直接 focus()：applyToolTabOrder 里是 appendChild 移动节点，浏览器
     在「节点被移出文档」的那一刻会丢焦点，而这次复位与紧随的 focus() 谁先谁后
     并不保证（jsdom 下实测约一半概率被复位回 body）。延后一帧再聚焦最稳，用户
     无感；若这一帧里用户已经把焦点放到别处（不是 body），那就不抢回来。 */
  function restoreToolTabFocus(tab) {
    if (!tab) return;
    const doFocus = () => {
      if (!tab.isConnected) return;
      const cur = document.activeElement;
      if (cur && cur !== document.body) return;   // 用户已经去点别的控件了
      tab.focus();
    };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(doFocus);
    else setTimeout(doFocus, 0);
  }

  /* 拖动中按 Esc 取消：顺序还原成按下前的样子，且不落盘。 */
  function cancelToolTabDrag() {
    const d = toolTabDrag;
    if (!d || !d.active) return false;
    const prev = d.prev || [];
    const tab = d.tab;
    endToolTabDrag();
    if (prev.length) reorderToolTabs(prev);
    restoreToolTabFocus(tab);            // 还原后焦点仍留在原处（同上：延后一帧）
    // 松手后还会紧跟一个 click：一并压掉，免得取消完又切走一个子 tab
    toolTabClickGuard = Date.now() + 350;
    pushStatus("info", "已取消工具顺序调整");
    return true;
  }

  let _toolTabDragBound = false;
  function bindToolTabDrag() {
    injectToolTabGrips();
    const bar = document.getElementById("tool-subtabs");
    if (bar) bar.addEventListener("pointerdown", onToolTabPointerDown);
    if (_toolTabDragBound) return;
    _toolTabDragBound = true;
    window.addEventListener("pointermove", onToolTabPointerMove, { passive: false });
    window.addEventListener("pointerup", onToolTabPointerUp);
    window.addEventListener("pointercancel", () => endToolTabDrag());
    // 在窗口外松手收不到 pointerup：失焦也当作结束，免得卡在「拖住不放」
    window.addEventListener("blur", () => endToolTabDrag());
    // Esc 取消：拖到一半后悔时按一下就能还原（不保存）
    window.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && cancelToolTabDrag()) ev.preventDefault();
    });
    // 触摸长按会同时触发系统的 contextmenu（弹「复制/粘贴」），拖动态里必须挡掉
    window.addEventListener("contextmenu", (ev) => {
      if (toolTabDrag && toolTabDrag.active) ev.preventDefault();
    });
  }

  /* ---------------- 投屏（调用本机 scrcpy，见 backend/scrcpy_service.py） ---------------- */
  function setScrcpyState(kind, text, title) {
    if (!els.scrcpyState) return;
    els.scrcpyState.className = "scrcpy-state" + (kind ? " " + kind : "");
    els.scrcpyState.textContent = text;
    els.scrcpyState.title = title || text;
  }

  /* 探测本机 scrcpy 并把结果写在按钮旁边：找到 → 显示版本 + 路径（用户能确认
     用的是哪一份）；没找到 → 直接给出安装指引，而不是只标一句"未找到"。 */
  async function probeScrcpy() {
    const cur = liveApi();
    // 与 probeMirror 同理：启动早期 api 对象可能刚建出来、方法还没挂上，
    // 直接调用会抛 "scrcpy_probe is not a function" 并留下未处理拒绝。
    // 等 boot 完成后 onBooted 会补调一次，状态行不会停在「未就绪」。
    if (!cur || typeof cur.scrcpy_probe !== "function") {
      setScrcpyState("", "未就绪"); return;
    }
    setScrcpyState("", "检测中…");
    const res = await callApi(cur.scrcpy_probe());
    if (!res) { setScrcpyState("err", "检测失败：后端无响应"); return; }
    if (res.ok) {
      const ver = String(res.version || "").replace(/^scrcpy\s*/i, "").trim();
      setScrcpyState("ok", "已就绪" + (ver ? "（" + ver + "）" : "") + " · " + res.path,
                     (res.note ? res.note + "\n" : "") + res.path);
    } else {
      setScrcpyState("err", res.note || "未找到 scrcpy", res.note || "");
    }
  }

  /* ---------------- 备用投屏（没装 scrcpy 时，见 backend/mirror_service.py） ----------------
     两条降级链路：① screenrecord 管道喂给本机播放器窗口；② screencap 轮询的低帧率
     预览（画面内嵌在本卡片里）。点「备用投屏」时后端自动挑能用的那一档。 */
  function setMirrorState(kind, text, title) {
    if (!els.mirrorState) return;
    els.mirrorState.className = "scrcpy-state" + (kind ? " " + kind : "");
    els.mirrorState.textContent = text;
    els.mirrorState.title = title || text;
  }

  /* 低帧率预览的帧刷新：后端只保留「最新一帧」并提供本机回环 HTTP 地址，
     前端给 src 追加时间戳强制重新请求（浏览器不会自己去刷同一个 URL）。 */
  function startMirrorPreview(url) {
    stopMirrorPreview();
    if (!url || !els.mirrorView) return;
    mirrorFrameUrl = url;
    if (els.mirrorPreview) els.mirrorPreview.hidden = false;
    // 真实画面开始刷新了，收起默认占位图（stopMirrorPreview 里再恢复）
    if (els.mirrorPlaceholder) els.mirrorPlaceholder.hidden = true;
    const tick = () => {
      if (!els.mirrorView) return;
      els.mirrorView.src = url + "&t=" + Date.now();
    };
    tick();
    // 按配置帧率的两倍去取：抓帧本身有耗时，取太慢会白白掉帧
    const fps = parseInt(els.mirrorFps && els.mirrorFps.value, 10) || 2;
    mirrorTimer = setInterval(tick, Math.max(120, Math.round(500 / Math.max(1, fps))));
    if (els.toolMirrorStop) els.toolMirrorStop.disabled = false;
  }

  function stopMirrorPreview() {
    if (mirrorTimer) { clearInterval(mirrorTimer); mirrorTimer = null; }
    mirrorFrameUrl = "";
    if (els.mirrorPreview) els.mirrorPreview.hidden = true;
    // 投屏停了，恢复默认占位图，别让预览位置空成一块
    if (els.mirrorPlaceholder) els.mirrorPlaceholder.hidden = false;
    if (els.mirrorView) els.mirrorView.removeAttribute("src");
    if (els.toolMirrorStop) els.toolMirrorStop.disabled = true;
  }

  /* 预览区大小（0,0 = 自适应：交给 CSS 的 max-width / max-height）。
     低帧率预览是「内嵌一张不断刷新的截图」，默认高度只有 280px，看列表、
     看文字时细节全靠猜；给个右下角手柄让它能拖大，投屏才真能当第二块屏用。 */
  const MIRROR_MIN_W = 200, MIRROR_MIN_H = 120, MIRROR_MAX_H = 900;
  let mirrorViewSize = { w: 0, h: 0 };

  function applyMirrorViewSize(w, h) {
    const nw = Math.max(0, Math.round(Number(w) || 0));
    const nh = Math.max(0, Math.round(Number(h) || 0));
    mirrorViewSize = (nw && nh) ? { w: nw, h: nh } : { w: 0, h: 0 };
    const frame = els.mirrorFrame;
    if (!frame) return;
    const sized = mirrorViewSize.w > 0;
    frame.classList.toggle("is-sized", sized);
    if (sized) {
      frame.style.width = mirrorViewSize.w + "px";
      frame.style.height = mirrorViewSize.h + "px";
    } else {
      frame.style.width = "";
      frame.style.height = "";
    }
  }

  function bindMirrorResize() {
    const grip = els.mirrorGrip;
    const frame = els.mirrorFrame;
    if (!grip || !frame) return;
    let drag = null;
    grip.addEventListener("pointerdown", (e) => {
      const fr = frame.getBoundingClientRect ? frame.getBoundingClientRect() : null;
      // 横向上限取「所在工具卡的内容宽」而不是预览框当前宽：预览框是
      // inline-flex，宽度跟着画面内容收缩，拿它当上限等于「永远只能这么宽」，
      // 用户一像素都拖不大 —— 这正是旧实现横向拖不动的根因。
      const body = frame.closest && frame.closest(".tool-body");
      drag = {
        x: e.clientX, y: e.clientY,
        // 起点用「当前实际渲染尺寸」而不是 storage 里的值：首次拖动前是自适应，
        // 两者并不相等，用存储值会让第一下拖动跳一段。
        w: mirrorViewSize.w || Math.round((fr && fr.width) || 0) || 260,
        h: mirrorViewSize.h || Math.round((fr && fr.height) || 0) || 420,
        maxW: Math.max(MIRROR_MIN_W,
          Math.round((body && body.clientWidth) || 720) - 20),
      };
      frame.classList.add("is-resizing");
      if (grip.setPointerCapture && e.pointerId != null) {
        try { grip.setPointerCapture(e.pointerId); } catch (_) { /* 部分环境不支持 */ }
      }
      e.preventDefault();
      e.stopPropagation();
    });
    grip.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const w = Math.min(drag.maxW, Math.max(MIRROR_MIN_W, drag.w + (e.clientX - drag.x)));
      const h = Math.min(MIRROR_MAX_H, Math.max(MIRROR_MIN_H, drag.h + (e.clientY - drag.y)));
      applyMirrorViewSize(w, h);
      e.preventDefault();
    });
    const end = () => {
      if (!drag) return;
      drag = null;
      frame.classList.remove("is-resizing");
      persistPrefs({ mirror_view_w: mirrorViewSize.w, mirror_view_h: mirrorViewSize.h });
    };
    grip.addEventListener("pointerup", end);
    grip.addEventListener("pointercancel", end);
    // 双击恢复自适应：拖成一条缝之后若没有还原入口，用户只能一直拖着走。
    grip.addEventListener("dblclick", (e) => {
      e.preventDefault();
      applyMirrorViewSize(0, 0);
      persistPrefs({ mirror_view_w: 0, mirror_view_h: 0 });
    });
  }

  /* 截图预览：每次截屏后在卡片下方生成，默认宽度自适应工具卡内容区最大宽度，
     右下角手柄可拖动改变大小、双击恢复自适应（复用备用投屏预览的手感）。 */
  const SHOT_PREVIEW_MIN_W = 160, SHOT_PREVIEW_MIN_H = 120, SHOT_PREVIEW_MAX_H = 1400;
  let shotPreviewSize = { w: 0, h: 0 };
  let shotPreviewSeq = 0;   // 多设备连拍时只认最后一次请求，防止旧响应覆盖新图
  let shotPreviewLastPath = "";

  function setShotPreviewLoading(loading) {
    const frame = els.shotPreviewFrame;
    if (!frame) return;
    const busy = !!loading;
    frame.classList.toggle("is-loading", busy);
    if (busy) {
      frame.classList.remove("is-error");
      frame.setAttribute("aria-busy", "true");
    } else {
      frame.removeAttribute("aria-busy");
    }
    const note = els.shotPreviewLoading;
    if (note) {
      note.hidden = !busy;
      if (busy) {
        note.classList.remove("is-error");
        note.setAttribute("role", "status");
        note.removeAttribute("tabindex");
        note.title = "";
        if (els.shotPreviewLoadingText) els.shotPreviewLoadingText.textContent = "正在生成预览…";
      }
    }
  }

  /* 预览失败不是「没反应」：遮罩变成可点击的重试按钮，保留首次失败原因，
     鼠标 / 键盘都能再来一次。读盘失败和图片解码失败走同一套。 */
  function setShotPreviewError(message) {
    const frame = els.shotPreviewFrame;
    if (frame) {
      frame.classList.remove("is-loading");
      frame.classList.add("is-error");
      frame.removeAttribute("aria-busy");
    }
    if (els.shotPreviewImg) {
      // 先清 seq 再撤 src：部分 WebView 撤掉坏图时会再触发一次 error，
      // 不标记就会把「重试中」又打回失败态。
      els.shotPreviewImg.dataset.seq = "";
      els.shotPreviewImg.removeAttribute("src");
      els.shotPreviewImg.style.visibility = "";
    }
    const note = els.shotPreviewLoading;
    if (note) {
      note.hidden = false;
      note.classList.add("is-error");
      note.setAttribute("role", "button");
      note.setAttribute("tabindex", "0");
      note.title = "点击重新生成预览";
      if (els.shotPreviewLoadingText) els.shotPreviewLoadingText.textContent = message;
    }
  }

  async function showShotPreview(path) {
    if (!els.shotPreview || !els.shotPreviewImg) return;
    const seq = ++shotPreviewSeq;
    shotPreviewLastPath = String(path || "");
    const nameOfPath = String(path || "").split(/[\\/]/).pop() || String(path || "");
    // 先亮出预览块与转圈，再去读盘：读盘 + base64 传输是秒级操作，
    // 若等结果回来才显示，用户会看到卡片下方空一块、没有任何「在做事」的迹象。
    els.shotPreview.hidden = false;
    if (els.shotEmpty) els.shotEmpty.hidden = true;
    setShotPreviewLoading(true);
    if (els.shotPreviewName) {
      els.shotPreviewName.textContent = "正在生成预览…" + (nameOfPath ? "（" + nameOfPath + "）" : "");
      els.shotPreviewName.title = path;
      els.shotPreviewName.classList.remove("err");
    }
    const res = await callApi(api.screenshot_data(path));
    if (seq !== shotPreviewSeq) return;   // 已有更新的一次预览请求，丢弃旧结果
    setShotPreviewLoading(false);
    if (!res || !res.ok || !res.data) {
      setShotPreviewError("预览生成失败 · 点击重试");
      if (els.shotPreviewName) {
        els.shotPreviewName.textContent = "预览生成失败，点击重试：" + nameOfPath;
        els.shotPreviewName.classList.add("err");
        els.shotPreviewName.title = "点击重新生成预览";
      }
      return;
    }
    if (els.shotPreviewName) els.shotPreviewName.classList.remove("err");
    els.shotPreviewImg.dataset.seq = String(seq);
    els.shotPreviewImg.src = "data:image/png;base64," + res.data;
    if (els.shotPreviewName) {
      els.shotPreviewName.textContent = res.name || path;
      els.shotPreviewName.title = path;
    }
  }

  function applyShotPreviewSize(w, h) {
    const nw = Math.max(0, Math.round(Number(w) || 0));
    const nh = Math.max(0, Math.round(Number(h) || 0));
    shotPreviewSize = (nw && nh) ? { w: nw, h: nh } : { w: 0, h: 0 };
    const frame = els.shotPreviewFrame;
    if (!frame) return;
    const sized = shotPreviewSize.w > 0;
    frame.classList.toggle("is-sized", sized);
    if (sized) {
      frame.style.width = shotPreviewSize.w + "px";
      frame.style.height = shotPreviewSize.h + "px";
    } else {
      frame.style.width = "";
      frame.style.height = "";
    }
  }

  function bindShotPreviewResize() {
    const grip = els.shotPreviewGrip;
    const frame = els.shotPreviewFrame;
    if (!grip || !frame) return;

    // 预览失败后的重试入口：鼠标点遮罩 / 键盘 Enter·Space / 点文件名都能重来。
    const retry = () => {
      if (!shotPreviewLastPath) return;
      showShotPreview(shotPreviewLastPath);
    };
    if (els.shotPreviewLoading) {
      els.shotPreviewLoading.addEventListener("click", () => {
        if (els.shotPreviewLoading.classList.contains("is-error")) retry();
      });
      els.shotPreviewLoading.addEventListener("keydown", (e) => {
        if (!els.shotPreviewLoading.classList.contains("is-error")) return;
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); retry(); }
      });
    }
    if (els.shotPreviewName) {
      els.shotPreviewName.addEventListener("click", () => {
        if (els.shotPreviewName.classList.contains("err")) retry();
      });
    }
    if (els.shotPreviewImg) {
      // base64 坏掉 / 截断时 <img> 只会显示裂图标；把失败写回遮罩，给统一重试入口。
      els.shotPreviewImg.addEventListener("error", () => {
        const seq = els.shotPreviewImg.dataset.seq;
        if (!seq || seq !== String(shotPreviewSeq)) return;
        const base = shotPreviewLastPath.split(/[\\/]/).pop() || shotPreviewLastPath;
        setShotPreviewError("预览图解码失败 · 点击重试");
        if (els.shotPreviewName) {
          els.shotPreviewName.textContent = "预览图解码失败，点击重试：" + base;
          els.shotPreviewName.classList.add("err");
          els.shotPreviewName.title = "点击重新生成预览";
        }
      });
    }

    let drag = null;
    grip.addEventListener("pointerdown", (e) => {
      const fr = frame.getBoundingClientRect ? frame.getBoundingClientRect() : null;
      // 横向上限取「所在工具卡内容区宽」而非预览框当前宽：预览框默认 width:100%，
      // 拿它当上限等于「永远只能这么宽」，用户一像素都拖不大。
      const body = frame.closest && frame.closest(".tool-body");
      drag = {
        x: e.clientX, y: e.clientY,
        w: shotPreviewSize.w || Math.round((fr && fr.width) || 0) || 320,
        h: shotPreviewSize.h || Math.round((fr && fr.height) || 0) || 480,
        maxW: Math.max(SHOT_PREVIEW_MIN_W,
          Math.round((body && body.clientWidth) || 720) - 20),
      };
      frame.classList.add("is-resizing");
      if (grip.setPointerCapture && e.pointerId != null) {
        try { grip.setPointerCapture(e.pointerId); } catch (_) { /* 部分环境不支持 */ }
      }
      e.preventDefault();
      e.stopPropagation();
    });
    grip.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const w = Math.min(drag.maxW, Math.max(SHOT_PREVIEW_MIN_W,
        drag.w + (e.clientX - drag.x)));
      const h = Math.min(SHOT_PREVIEW_MAX_H, Math.max(SHOT_PREVIEW_MIN_H,
        drag.h + (e.clientY - drag.y)));
      applyShotPreviewSize(w, h);
      e.preventDefault();
    });
    const end = () => {
      if (!drag) return;
      drag = null;
      frame.classList.remove("is-resizing");
      persistPrefs({ shot_preview_w: shotPreviewSize.w, shot_preview_h: shotPreviewSize.h });
    };
    grip.addEventListener("pointerup", end);
    grip.addEventListener("pointercancel", end);
    // 双击恢复自适应：拖成一条缝之后若没有还原入口，用户只能一直拖着走。
    grip.addEventListener("dblclick", (e) => {
      e.preventDefault();
      applyShotPreviewSize(0, 0);
      persistPrefs({ shot_preview_w: 0, shot_preview_h: 0 });
    });
  }

  /* 探测 scrcpy 与播放器各自的可用性，写进「备用投屏」的状态行 —— 用户点之前
     就能知道自己会落到哪一档，而不是点了才发现没装播放器。 */
  async function probeMirror() {
    const cur = liveApi();
    // 启动早期 api 对象可能刚建出来、方法还没挂上（见 liveApi）：此时调用只会
    // 抛 "not a function"。等 boot 完成后再补一次，不在这里制造未处理拒绝。
    if (!cur || typeof cur.mirror_probe !== "function") {
      setMirrorState("", "未就绪"); return;
    }
    setMirrorState("", "检测中…");
    const res = await callApi(cur.mirror_probe());
    if (!res) { setMirrorState("err", "检测失败：后端无响应"); return; }
    const sc = res.scrcpy || {}, pl = res.player || {};
    if (sc.ok) {
      setMirrorState("ok", "已装 scrcpy，建议直接用上方按钮 · 备用档待命",
                     "备用档：优先 screenrecord 管道投屏");
      return;
    }
    if (pl.ok) {
      setMirrorState("ok", "备用档：screenrecord → " + pl.kind + " 播放器窗口",
                     pl.note + "\n" + pl.path);
    } else {
      setMirrorState("", "备用档：低帧率预览（未找到播放器）", pl.note || "");
    }
  }

  /* ---------------- 性能监控（实时曲线 + 报告导出） ----------------
     数据链路：后端一条采样线程写环形缓冲 -> 前端每 600ms 调 perf_poll(seq) 拉增量
     -> 本地拼成全量数组 -> 画布重绘（rAF 合并）。刻意**不走事件总线**：监控数据
     是「持续高频、可丢中间帧」的，走 take_events 会把状态/日志的队列预算白白吃掉。 */
  // unit 与后端 backend/perf_service.METRICS 的第四列一一对应（报告里用的也是
  // 这一套单位）：悬停提示是唯一「数字和单位写在一起」的地方，缺了就会显示
  // undefined。刻意不从后端下发——这张表还带着颜色与量程，属于前端的表现层。
  const PERF_METRICS = {
    cpu:      { title: "CPU 占用率",   color: "#34e0ea", cap: 100,  unit: "%" },
    mem_used: { title: "系统内存占用", color: "#4cc3ff", cap: null, unit: "MB" },
    pss:      { title: "应用内存 PSS", color: "#a78bfa", cap: null, unit: "MB" },
    fps:      { title: "帧率",         color: "#3ddc84", cap: null, unit: "FPS" },
    // 卡顿率不写死 0~100：真实区间卡顿率常年 1~15%，按 100 画会全挤在底部
    // 一条直线上，看不出任何波动；自适应 + 把 8% 阈值纳入范围才是能读的图。
    jank:     { title: "卡顿率",       color: "#f472b6", cap: null, unit: "%" },
    batt:     { title: "电量",         color: "#ffb454", cap: 100,  unit: "%" },
    temp:     { title: "电池温度",     color: "#ff5f6b", cap: null, unit: "℃" },
  };
  const PERF_CHART_MAX = 1600;      // 画布最多绘制的点数（超出按步长抽稀）
  const PERF_KEEP_MAX = 20000;      // 本地保留的最大采样点数（与后端环形缓冲同量级）
  const PERF_POLL_MS = 600;
  // 多设备对比的线色。单设备时曲线仍随指标变色（与仪表盘其它曲线一致），
  // 多设备时改为「一设备一色」——对比场景里认的是设备，不是指标。
  const PERF_SERIES_COLORS = ["#34e0ea", "#3ddc84", "#ffb454", "#a78bfa",
                              "#f472b6", "#4cc3ff"];

  let perfRunning = false;
  let perfTimer = null;             // 轮询定时器
  // 会话代数：每次 start/stop 自增。在途 perf_poll 回包如果 epoch 已变（说明期间
  // 用户点了停止或重新开始），就丢弃其 running 字段、也不续约轮询链——否则旧回包
  // 会把已停的界面翻回「运行中」，或续出一条本不该存在的轮询链（见 perfPollOnce）。
  let perfEpoch = 0;
  // serial -> {samples, seq, info, running}。多设备同时监控时每台一份，
  // 各设备的游标（seq）彼此独立：某台掉线重连不会让另一台重复拉取。
  let perfSessions = new Map();
  let perfFocus = "";               // 指标卡读数 / 单线模式对应的设备
  let perfMetric = "cpu";           // 当前曲线指标
  // 监测项设置：默认全部七项。取消勾选的项不再下发设备端 adb 命令、卡片隐藏、
  // 报告不画图。持久化键 perf_metrics（config.json settings，与 perf_metric 同机制）。
  let perfEnabled = new Set(Object.keys(PERF_METRICS));
  let perfInfo = {};
  let perfDrawQueued = false;
  // 告警阈值由后端下发（backend/perf_service.DEFAULT_THRESHOLDS），前端不抄一份：
  // 两份常量必然漂移，最后会出现「报告说没超标、界面标红」的自相矛盾。
  let perfThresholds = {};          // key -> {min?, max?}
  let perfRules = {};               // key -> "FPS < 45"（人话，用于 tooltip / toast）
  let perfThItems = [];             // 后端下发的四条规则元数据（方向 / 范围 / 理由）
  let perfThDefault = "";           // 内置基线的表达式（「恢复默认」用）
  let perfAlertOn = {};             // key -> true：当前处于告警中（用于边沿提示）
  let perfAlertQuiet = 0;           // 下一条告警 toast 的最早时间（节流）
  // 悬停提示用：最近一次绘制的坐标布局（指针事件里要按同一套像素换算，
  // 否则竖线会与曲线差几个像素，看起来像「标错了点」），以及当前指针 X。
  let perfGeom = null;
  let perfHoverX = null;
  // 区间框选：拖动中只记像素区间（每帧都在重算统计纯属浪费），松手才换算成
  // 时间并算一遍。perfRange 存下来是为了让「采样继续进来」时数字跟着更新。
  let perfDrag = null;              // {x0}：左键按下后的起点（已夹取到绘图区）
  let perfRange = null;             // {a, b, t0, t1, rows, …}：松手后的选区
  const PERF_RANGE_MIN = 8;         // 小于 8px 当点击处理（手抖不该出统计卡）

  /* ---------------- 监测项设置（采什么 / 显示什么） ----------------
     配置从 booted.settings.perf_metrics 恢复：既接受数组（本程序保存的格式），
     也接受 JSON 字符串（与 cmd_history / file_fav_paths 同一约定，手改配置时
     两种写法都能认）。非法 / 空 / 全不认识 -> 全部，绝不让用户掉进「一项都不采」
     的黑洞；后端 normalize_metrics 同样兜底，两边口径一致。 */
  function normalizePerfMetrics(raw) {
    const all = Object.keys(PERF_METRICS);
    let arr = null;
    if (Array.isArray(raw)) arr = raw;
    else if (typeof raw === "string") {
      try { const v = JSON.parse(raw); if (Array.isArray(v)) arr = v; } catch (e) { /* 配置写坏 -> 全部 */ }
    }
    if (!arr || !arr.length) return all;
    const picked = all.filter((k) => arr.indexOf(k) >= 0);
    return picked.length ? picked : all;
  }

  function loadPerfMetrics(raw) {
    perfEnabled = new Set(normalizePerfMetrics(raw));
    applyPerfMetricsVisibility();
  }

  function applyPerfMetricsVisibility() {
    const all = Object.keys(PERF_METRICS);
    for (const key of all) {
      const card = document.getElementById("perf-stat-" + key);
      if (card) card.hidden = !perfEnabled.has(key);
    }
    // 当前曲线指标被关掉：自动切到剩下的第一项，避免继续画一条不存在的线
    if (!perfEnabled.has(perfMetric)) {
      perfMetric = all.find((k) => perfEnabled.has(k)) || "cpu";
      if (els.perfChartTitle) els.perfChartTitle.textContent = PERF_METRICS[perfMetric].title;
    }
    document.querySelectorAll("#perf-stats .perf-stat").forEach((el) => {
      const on = el.dataset.metric === perfMetric;
      el.classList.toggle("on", on);
      el.setAttribute("aria-pressed", on ? "true" : "false");
    });
    updatePerfLegend();
    queuePerfDraw();
  }

  function renderPerfMetricsRows(keys) {
    const box = els.perfMetricsRows;
    if (!box) return;
    box.textContent = "";
    const on = new Set(keys || Array.from(perfEnabled));
    for (const key of Object.keys(PERF_METRICS)) {
      const meta = PERF_METRICS[key];
      const row = document.createElement("label");
      row.className = "th-row pm-row" + (on.has(key) ? " on" : "");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.className = "th-on pm-on";   // 复用阈值弹窗的方块勾选样式
      cb.checked = on.has(key);
      cb.dataset.metric = key;
      const name = document.createElement("span");
      name.className = "n";
      name.textContent = meta.title;
      const unit = document.createElement("span");
      unit.className = "u";
      unit.textContent = meta.unit;
      row.appendChild(cb); row.appendChild(name); row.appendChild(unit);
      box.appendChild(row);
    }
  }

  function showPerfMetricsError(msg) {
    if (!els.perfMetricsErr) return;
    els.perfMetricsErr.hidden = !msg;
    els.perfMetricsErr.textContent = msg || "";
  }

  function openPerfMetricsModal() {
    if (!els.perfMetricsModal) return;
    renderPerfMetricsRows(Array.from(perfEnabled));
    showPerfMetricsError("");
    els.perfMetricsModal.classList.remove("hidden");
  }

  function closePerfMetricsModal() {
    if (els.perfMetricsModal) els.perfMetricsModal.classList.add("hidden");
  }

  function savePerfMetrics() {
    if (!els.perfMetricsRows) return;
    const picked = Array.from(els.perfMetricsRows.querySelectorAll(".pm-on"))
      .filter((c) => c.checked).map((c) => c.dataset.metric);
    if (!picked.length) { showPerfMetricsError("至少保留一项监测指标。"); return; }
    const keys = Object.keys(PERF_METRICS).filter((k) => picked.indexOf(k) >= 0);
    perfEnabled = new Set(keys);
    applyPerfMetricsVisibility();   // 可能已把曲线切到另一项，先应用再落盘 perf_metric
    persistPref("perf_metrics", keys);
    persistPref("perf_metric", perfMetric);
    closePerfMetricsModal();
    showToast("ok", "✓ 监测项已更新：" + keys.length + " 项");
  }

  function perfPrimarySerial() {
    const first = perfSessions.keys().next();
    return first.done ? "" : first.value;
  }

  function perfSamplesOf(serial) {
    const s = perfSessions.get(serial);
    return s ? s.samples : [];
  }

  function perfFocusSamples() {
    return perfSamplesOf(perfFocus || perfPrimarySerial());
  }

  function perfTotalPoints() {
    let n = 0;
    for (const s of perfSessions.values()) n += s.samples.length;
    return n;
  }

  function perfColorOf(serial) {
    const keys = Array.from(perfSessions.keys());
    const i = Math.max(0, keys.indexOf(serial));
    return PERF_SERIES_COLORS[i % PERF_SERIES_COLORS.length];
  }

  /* 设备短名：型号重复时（同型号批量测试很常见）靠序列号尾部区分。 */
  function perfLabelOf(serial) {
    const sess = perfSessions.get(serial);
    const model = sess && sess.info && sess.info.model;
    const tail = serial.length > 10 ? serial.slice(-4) : serial;
    return model ? model + " · " + tail : tail;
  }

  async function loadPerfThresholds() {
    if (!hasApi() || !api.perf_thresholds) return;
    applyPerfThresholds(await callApi(api.perf_thresholds()));
  }

  /* 阈值/规则一变就整体换掉并重算一遍：标红、虚线、toast 判定全都读这里，
     少更新一处就会出现「线画在新位置、卡片还按旧阈值红着」。 */
  function applyPerfThresholds(res) {
    if (!res || typeof res !== "object") return;
    if (res.thresholds && typeof res.thresholds === "object") {
      perfThresholds = res.thresholds;
    }
    perfRules = res.rules || {};
    perfThItems = Array.isArray(res.items) ? res.items : perfThItems;
    perfThDefault = res.default_expr || perfThDefault;
    perfAlertOn = {};                 // 规则变了，旧的「已提示」状态不再成立
    updatePerfStats();
    queuePerfDraw();
  }

  /* ---------------- 阈值设置弹窗 ----------------
     四行由后端下发的 items 渲染（方向 / 单位 / 取值范围 / 取值理由都在后端），
     前端不硬编码 —— 抄一份的下场是界面写 45、报告按 50 判。 */
  function renderPerfThresholdRows(items) {
    const box = els.perfThRows;
    if (!box) return;
    box.innerHTML = items.map((it) => {
      const on = it.value !== null && it.value !== undefined;
      // default 是 JS 保留字：用下标访问，避免个别解析器把它当关键字报错
      const val = on ? it.value : it["default"];
      const opTxt = it.dir === "min" ? "低于" : "高于";
      return '<label class="th-row' + (on ? " on" : "") + '" data-key="' + escAttr(it.key) + '">'
        + '<input type="checkbox" class="th-on"' + (on ? " checked" : "") + ">"
        + '<span class="th-name">' + escHtml(it.title) + "</span>"
        + '<span class="th-op">' + opTxt + "</span>"
        + '<span class="th-val-wrap">'
        + '<input type="number" class="inp th-val" step="any" min="' + escAttr(it.min ?? "")
        + '" max="' + escAttr(it.max ?? "") + '" value="' + escAttr(val === null || val === undefined ? "" : val) + '">'
        + '<span class="th-unit">' + escHtml(it.unit || "") + "</span></span>"
        + '<span class="th-hint">' + escHtml(it.hint || "") + "</span>"
        + "</label>";
    }).join("");
  }

  function showPerfThError(msg) {
    if (!els.perfThErr) return;
    els.perfThErr.hidden = !msg;
    els.perfThErr.textContent = msg || "";
  }

  async function openPerfThresholds() {
    if (!els.perfThModal) return;
    // 首次打开时元数据可能还没回来（boot 里那几个 await 与用户点击是并发的），
    // 现场补拉一次：打开一个空白弹窗比晚 100ms 打开糟糕得多。
    if (!perfThItems.length && hasApi() && api.perf_thresholds) {
      await loadPerfThresholds();
    }
    renderPerfThresholdRows(perfThItems);
    showPerfThError("");
    els.perfThModal.classList.remove("hidden");
  }

  function closePerfThresholds() {
    if (els.perfThModal) els.perfThModal.classList.add("hidden");
  }

  async function savePerfThresholds() {
    if (!els.perfThRows) return;
    const values = {};
    const rows = els.perfThRows.querySelectorAll(".th-row");
    for (const row of rows) {
      const key = row.dataset.key;
      const on = row.querySelector(".th-on");
      if (!on || !on.checked) { values[key] = null; continue; }
      const box = row.querySelector(".th-val");
      const raw = (box && box.value || "").trim();
      const n = Number(raw);
      if (!raw || !isFinite(n)) {
        showPerfThError("「" + (row.querySelector(".th-name") || {}).textContent
          + "」的阈值要填数字");
        return;
      }
      values[key] = n;
    }
    const res = await callApi(api.perf_set_thresholds(values));
    if (!res || !res.ok) {
      const why = (res && res.errors && res.errors[0]) || "保存失败（配置目录可能只读）";
      showPerfThError(why);
      return;
    }
    applyPerfThresholds(res);
    closePerfThresholds();
  }

  /* 是否越过阈值。min = 低于即告警（帧率），max = 高于即告警（卡顿/温度/CPU）。 */
  function perfBeyond(key, v) {
    const th = perfThresholds[key];
    if (!th || typeof v !== "number" || !isFinite(v)) return false;
    if (typeof th.min === "number" && v < th.min) return true;
    if (typeof th.max === "number" && v > th.max) return true;
    return false;
  }

  /* 进入告警的那一刻提示一次（离开后再次进入会重新提示）。
     1Hz 采样下一条抖动曲线会反复穿阈值，故 8 秒内最多弹一条 toast——
     否则状态栏会被「帧率 44.8 / 45.2」刷成跑马灯。 */
  function perfAlertEdge(key, v, who) {
    const id = (who ? who + "|" : "") + key;
    const bad = perfBeyond(key, v);
    if (!bad) { delete perfAlertOn[id]; return; }
    if (perfAlertOn[id]) return;
    perfAlertOn[id] = true;
    const now = Date.now();
    if (now < perfAlertQuiet) return;
    perfAlertQuiet = now + 8000;
    showToast("warn", (who ? who + "：" : "") + (perfRules[key] || "超出阈值")
              + "（当前 " + fmtNum(v) + "）");
  }

  function fmtNum(v) {
    if (typeof v !== "number" || !isFinite(v)) return "--";
    return Math.abs(v - Math.round(v)) < 0.05 ? String(Math.round(v)) : v.toFixed(1);
  }

  /* 拼 innerHTML 时的转义（唯一姿势）。设备型号 / 包名 / 阈值说明都可能带
     `<` `>` `&` `"`，不转义轻则截断标签，重则注进一个假按钮。 */
  function escHtml(s) {
    return String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function escAttr(s) {
    return escHtml(s).replace(/'/g, "&#39;");
  }

  function renderPerfDev() {
    const list = checkedDevices();
    const s = firstChecked();
    if (els.perfDev) {
      els.perfDev.textContent = !s ? "未选设备"
        : (list.length > 1 ? "设备: " + s + " 等 " + list.length + " 台" : "设备: " + s);
      els.perfDev.classList.toggle("off", !s);
      els.perfDev.title = !s ? "请先在左侧勾选设备"
        : (list.length > 1
          ? "将同时监控 " + list.length + " 台受控设备并画在同一张图上对比"
          : "性能监控目标设备（取左侧第一台受控设备）");
    }
    syncPerfButtons();
  }

  function syncPerfButtons() {
    const any = checkedDevices().length > 0;
    if (els.perfStart) els.perfStart.disabled = !any || perfRunning;
    if (els.perfStop) els.perfStop.disabled = !perfRunning;
    // 停止后仍可导出（数据保留在本地与后端会话里），但没有样本时不给点
    if (els.perfExport) els.perfExport.disabled = perfTotalPoints() === 0;
  }

  function setPerfState(text, kind, title) {
    if (!els.perfState) return;
    els.perfState.className = "scrcpy-state" + (kind ? " " + kind : "");
    els.perfState.textContent = text || "";
    els.perfState.title = title || "";
  }

  function setPerfRunning(on) {
    perfRunning = !!on;
    if (!on && perfTimer) { clearTimeout(perfTimer); perfTimer = null; }
    syncPerfButtons();
  }

  /* 指标卡读数：当前值 + 均值/峰值/谷值。多设备时读**焦点设备**的那一份
     （焦点由图例点击切换），对比模式下把各设备数值交给图例展示。 */
  function updatePerfStats() {
    const keys = Array.from(perfEnabled);
    const samples = perfFocusSamples();
    const label = perfLabelOf(perfFocus || perfPrimarySerial());
    // 单遍累计所有启用指标：旧写法对每个 key 都完整扫一遍 samples（7 指标 ×
    // 2 万点），这里一次遍历同时算出每个指标的 n/sum/min/max/last（O(N) 次
    // 取值而非 O(K·N) 次）。逐指标结果与旧循环完全一致，见下方 acc[key]。
    const acc = {};
    for (const key of keys) acc[key] = { n: 0, sum: 0, min: Infinity, max: -Infinity, last: null };
    for (let si = 0; si < samples.length; si++) {
      const s = samples[si];
      for (let ki = 0; ki < keys.length; ki++) {
        const key = keys[ki];
        const v = s[key];
        if (typeof v !== "number" || !isFinite(v)) continue;
        const a = acc[key];
        a.n++; a.sum += v; a.last = v;
        if (v < a.min) a.min = v;
        if (v > a.max) a.max = v;
      }
    }
    for (const key of keys) {
      const st = acc[key];
      const n = st.n, sum = st.sum, min = st.min, max = st.max, last = st.last;
      const vEl = $("perf-v-" + key), sEl = $("perf-s-" + key);
      if (vEl) vEl.textContent = last === null ? "--" : fmtNum(last);
      if (sEl) {
        // 卡片宽度只有 ~110px：写「均 25.2 · 峰 49.3 · 谷 7.1」必被截成省略号。
        // 故常显「区间」（最小~最大，一眼看出波动范围），完整的均值/峰值/谷值
        // 放进 title，报告里另有一整张统计表。
        sEl.textContent = !n ? "等待数据"
          : (n === 1 ? "采样中…" : fmtNum(min) + " ~ " + fmtNum(max));
        sEl.title = n
          ? "均 " + fmtNum(sum / n) + " · 峰 " + fmtNum(max) + " · 谷 " + fmtNum(min)
            + "（" + n + " 个采样点）"
          : "";
        const card = document.getElementById("perf-stat-" + key);
        if (card) {
          const bad = last !== null && perfBeyond(key, last);
          card.classList.toggle("warn", bad);
          const tips = [];
          if (perfSessions.size > 1 && label) tips.push("设备：" + label);
          if (bad) tips.push("⚠ " + (perfRules[key] || "超出告警阈值"));
          card.title = tips.join("\n");
        }
      }
    }
    updatePerfLegend();
    // 告警逐个设备检查（对比模式下 B2 超标不该被 A1 的正常值掩盖）
    for (const [serial, sess] of perfSessions) {
      const lastSample = sess.samples[sess.samples.length - 1];
      if (!lastSample) continue;
      const who = perfSessions.size > 1 ? perfLabelOf(serial) : "";
      for (const key of perfEnabled) {
        const v = lastSample[key];
        if (typeof v === "number" && isFinite(v)) perfAlertEdge(key, v, who);
      }
    }
    if (els.perfChartSub) {
      const total = perfTotalPoints();
      const multi = perfSessions.size > 1 ? perfSessions.size + " 台 · " : "";
      els.perfChartSub.textContent = perfRunning
        ? "LIVE · " + multi + total + " 点"
        : (total ? "已停止 · " + multi + total + " 点" : "LIVE");
    }
  }

  /* 图例：多设备对比时才出现。显示设备短名 + 当前指标的最新读数，
     点击某一项把指标卡与末端气泡切到那台设备（再点一次不取消，避免误触空态）。
     节点逐个 createElement：设备型号来自设备端，拼 innerHTML 等于把设备名
     当 HTML 执行。 */
  function updatePerfLegend() {
    const box = els.perfLegend;
    if (!box) return;
    box.textContent = "";
    if (perfSessions.size <= 1) { box.hidden = true; return; }
    box.hidden = false;
    for (const serial of perfSessions.keys()) {
      const samples = perfSamplesOf(serial);
      let last = null;
      for (let i = samples.length - 1; i >= 0; i--) {
        const v = samples[i][perfMetric];
        if (typeof v === "number" && isFinite(v)) { last = v; break; }
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "perf-lg" + (serial === perfFocus ? " on" : "");
      btn.dataset.serial = serial;
      btn.title = "切换到这台设备（指标卡与末端读数）";
      const dot = document.createElement("i");
      dot.style.background = perfColorOf(serial);
      const nm = document.createElement("span");
      nm.className = "n";
      nm.textContent = perfLabelOf(serial);
      const val = document.createElement("b");
      val.textContent = last === null ? "--" : fmtNum(last);
      btn.appendChild(dot);
      btn.appendChild(nm);
      btn.appendChild(val);
      box.appendChild(btn);
    }
  }

  function focusPerf(serial) {
    if (!perfSessions.has(serial) || serial === perfFocus) return;
    perfFocus = serial;
    updatePerfStats();
    queuePerfDraw();
  }

  /* ---------------- 曲线悬停提示（tooltip） ----------------
     逐条线取「离指针最近的那个采样点」，再取其中最近的一条作为锚点时间。
     容差 26px：超出就当作没命中——鼠标停在空白处也弹一张卡片出来，会挡住
     本来能看见的曲线，比不提示更烦人。
     多设备时每行一台（各自取离锚点最近的采样），与图例、报告口径一致。 */
  const PERF_TIP_TOL = 26;

  function perfClock(t) {
    if (!t) return "--:--:--";
    const d = new Date(t * 1000);
    const p2 = (n) => (n < 10 ? "0" + n : String(n));
    return p2(d.getHours()) + ":" + p2(d.getMinutes()) + ":" + p2(d.getSeconds());
  }

  function perfPointX(g, p, i, n) {
    return g.useTime
      ? g.padL + g.iw * ((p.t - g.tMin) / (g.tMax - g.tMin))
      : g.padL + g.iw * (i / Math.max(1, n - 1));
  }

  // 纯计算：给定指针 X 返回 {x, y, t, rows}；没命中返回 null。
  function perfTipModel(x) {
    const g = perfGeom;
    if (!g) return null;
    let anchor = null;
    // 一次遍历同时求「全局最近点」（定位十字线）和「每条序列最近点」（各行
    // 读数）——两者都用同一个 perfPointX 结果，合并后扫描量减半，判定不变。
    const picks = [];
    for (const s of g.all) {
      const n = s.pts.length;
      let pick = null;
      for (let i = 0; i < n; i++) {
        const p = s.pts[i];
        if (p.v === null) continue;
        const px = perfPointX(g, p, i, n);
        const d = Math.abs(px - x);
        if (!anchor || d < anchor.d) anchor = { d, x: px, p };
        if (!pick || d < pick.d) pick = { d, p };
      }
      if (pick) picks.push({ s, v: pick.p.v });
    }
    if (!anchor || anchor.d > PERF_TIP_TOL) return null;
    const rows = picks.map(({ s, v }) => ({
      serial: s.serial, color: s.color,
      label: perfLabelOf(s.serial), value: v,
    }));
    if (!rows.length) return null;
    return { x: anchor.x, y: g.yOf(anchor.p.v), t: anchor.p.t, rows };
  }

  function updatePerfTip() {
    const tip = els.perfTip, cross = els.perfCross;
    if (!tip) return;
    const model = perfHoverX === null ? null : perfTipModel(perfHoverX);
    if (!model) {
      if (!tip.hidden) tip.hidden = true;
      if (cross && !cross.hidden) cross.hidden = true;
      return;
    }
    const g = perfGeom;
    const meta = PERF_METRICS[perfMetric] || PERF_METRICS.cpu;
    if (cross) {
      cross.hidden = false;
      cross.style.left = Math.round(model.x) + "px";
    }
    tip.innerHTML = '<div class="pt-time">' + perfClock(model.t) + "</div>"
      + model.rows.map((r) =>
        '<div class="pt-row"><span class="pt-dot" style="background:' + r.color
        + '"></span><span class="pt-name">' + escHtml(r.label)
        + '</span><span class="pt-val">' + fmtNum(r.value)
        + "<small>" + escHtml(meta.unit) + "</small></span></div>").join("");
    tip.hidden = false;
    // 定位：优先贴竖线右侧、数值上方；靠边时翻到另一侧，卡片不被画布裁掉。
    // offsetWidth 在隐藏态下为 0（jsdom 恒为 0），退化成固定估宽即可。
    const tw = tip.offsetWidth || 148;
    const th = tip.offsetHeight || 68;
    let left = model.x + 14;
    if (left + tw > g.w - 4) left = Math.max(4, model.x - tw - 14);
    let top = model.y - th - 12;
    top = Math.max(4, Math.min(top, g.h - th - 4));
    tip.style.left = Math.round(left) + "px";
    tip.style.top = Math.round(top) + "px";
  }

  /* ---------------- 区间框选统计（按住横拖） ----------------
     悬停回答「这一刻是多少」，框选回答「这一段怎么样」——定位一次卡顿要看
     区间均值 / 最差值和超阈值次数，逐点读数反而拼不出来。
     选框与统计卡都用 DOM：拖动时只改 left/width，不触发画布重绘才跟手。 */
  function perfLocalX(e) {
    const cv = els.perfCanvas;
    if (!cv || !perfGeom) return null;
    const r = cv.getBoundingClientRect ? cv.getBoundingClientRect() : null;
    const wpx = (r && r.width) || cv.clientWidth || 0;
    if (!wpx) return null;
    const left = r && r.width ? r.left : 0;
    const x = e.clientX - left;
    return (x < 0 || x > wpx) ? null : x;
  }

  // 夹到绘图区：拖到纵轴左边或右边界外时，选区不该跟着跑出画布
  function perfClampX(g, x) {
    return Math.max(g.padL, Math.min(g.padL + g.iw, x));
  }

  function perfTimeAt(g, x) {
    const f = g.iw ? (x - g.padL) / g.iw : 0;
    return g.tMin + f * (g.tMax - g.tMin);
  }

  /* 分位数用 nearest-rank（第 ceil(p·n) 个）：小样本下比线性插值更贴近
     「第 95 个百分点上的实测值」，报告里也能照着复现。

     后端 backend/perf_service.py 的 summarize() 用的是**同一个公式** ——
     同一个指标在「区间统计」卡与导出的 HTML 报告里必须显示同一个数，
     否则用户没法判断哪个是真的。改这里就必须同步改那边；
     tests/test_perf_stats_parity.py 会把两边逐位比对，改漏了立刻报错。 */
  function perfPct(sorted, p) {
    if (!sorted.length) return null;
    const i = Math.min(sorted.length - 1, Math.max(0, Math.ceil(p * sorted.length) - 1));
    return sorted[i];
  }

  // 纯计算：像素区间 → 各设备统计。没有可用采样返回 null。
  function perfRangeModel(x0, x1) {
    const g = perfGeom;
    if (!g) return null;
    const a = perfClampX(g, Math.min(x0, x1));
    const b = perfClampX(g, Math.max(x0, x1));
    if (b - a < PERF_RANGE_MIN) return null;
    const meta = PERF_METRICS[perfMetric] || PERF_METRICS.cpu;
    const th = perfThresholds[perfMetric] || {};
    const thMin = typeof th.min === "number" ? th.min : null;
    const thMax = typeof th.max === "number" ? th.max : null;
    const t0 = g.useTime ? perfTimeAt(g, a) : 0;
    const t1 = g.useTime ? perfTimeAt(g, b) : 0;
    const f0 = g.iw ? (a - g.padL) / g.iw : 0;
    const f1 = g.iw ? (b - g.padL) / g.iw : 1;
    const rows = [];
    for (const s of g.all) {
      const n = s.pts.length;
      // 没有时间轴时（所有采样 t 相同，个别机型 uptime 精度不够）退回按
      // 索引比例取，总比「拖了却什么都选不中」强。
      const ia = Math.floor(f0 * n);
      const ib = Math.ceil(f1 * n);
      const vals = [];
      for (let i = 0; i < n; i++) {
        const p = s.pts[i];
        if (p.v === null) continue;
        const inside = g.useTime
          ? (p.t >= t0 - 1e-6 && p.t <= t1 + 1e-6)
          : (i >= ia && i <= ib);
        if (inside) vals.push(p.v);
      }
      if (!vals.length) continue;
      let sum = 0, over = 0;
      for (const v of vals) {
        sum += v;
        if ((thMin !== null && v < thMin) || (thMax !== null && v > thMax)) over++;
      }
      const sorted = vals.slice().sort((m, k) => m - k);
      rows.push({
        serial: s.serial, color: s.color, label: perfLabelOf(s.serial),
        n: vals.length, avg: sum / vals.length,
        min: sorted[0], max: sorted[sorted.length - 1],
        p95: perfPct(sorted, 0.95), over,
      });
    }
    if (!rows.length) return null;
    return { a, b, t0, t1, useTime: g.useTime, rows,
             unit: meta.unit, hasTh: thMin !== null || thMax !== null };
  }

  function paintPerfBand(a, b) {
    const band = els.perfBand;
    if (!band) return;
    if (a === null || b === null) { if (!band.hidden) band.hidden = true; return; }
    band.hidden = false;
    band.style.left = Math.round(Math.min(a, b)) + "px";
    band.style.width = Math.max(1, Math.round(Math.abs(b - a))) + "px";
  }

  function renderPerfRange(model) {
    const card = els.perfRange;
    if (!card) return;
    if (!model) { if (!card.hidden) card.hidden = true; return; }
    const g = perfGeom;
    const span = model.useTime
      ? perfClock(model.t0) + " – " + perfClock(model.t1)
      : "无时间轴";
    card.innerHTML =
      '<div class="pr-h"><span class="pr-t">区间统计</span>'
      + '<span class="pr-span">' + escHtml(span) + "</span>"
      + '<button type="button" class="pr-x" title="清除选区（Esc）">×</button></div>'
      + model.rows.map((r) =>
        '<div class="pr-row"><span class="pr-dot" style="background:' + r.color + '"></span>'
        + '<span class="pr-name">' + escHtml(r.label) + "</span>"
        + '<span class="pr-k">均值</span><span class="pr-v">' + fmtNum(r.avg) + "</span>"
        + '<span class="pr-k">最低</span><span class="pr-v">' + fmtNum(r.min) + "</span>"
        + '<span class="pr-k">P95</span><span class="pr-v">' + fmtNum(r.p95) + "</span>"
        + '<span class="pr-k">最高</span><span class="pr-v">' + fmtNum(r.max) + "</span>"
        + (model.hasTh
          ? '<span class="pr-over' + (r.over ? " hot" : "") + '">超阈值 ' + r.over + " 次</span>"
          : "")
        + '<span class="pr-n">' + r.n + " 点</span></div>").join("");
    card.hidden = false;
    // 贴选区右侧；右边放不下翻到左侧。offsetWidth 在隐藏态下为 0（jsdom
    // 恒为 0），退化成固定估宽即可。
    const cw = card.offsetWidth || 260;
    let left = model.b + 12;
    if (left + cw > g.w - 6) left = Math.max(6, model.a - cw - 12);
    card.style.left = Math.round(left) + "px";
  }

  function clearPerfRange() {
    perfDrag = null;
    perfRange = null;
    paintPerfBand(null, null);
    if (els.perfRange) els.perfRange.hidden = true;
  }

  /* 采样 / 指标 / 阈值变化后重算：选区像素位置不动，数字跟着新数据走——
     否则曲线往前走了，卡片里还是十秒前那一段的统计。 */
  function refreshPerfRange() {
    if (!perfRange) return;
    const model = perfRangeModel(perfRange.a, perfRange.b);
    if (!model) { clearPerfRange(); return; }
    perfRange = model;
    paintPerfBand(model.a, model.b);
    renderPerfRange(model);
  }

  function bindPerfHover() {
    const cv = els.perfCanvas;
    const wrap = cv && cv.parentElement;
    if (!wrap) return;
    wrap.addEventListener("pointermove", onPerfHover);
    wrap.addEventListener("pointerdown", onPerfDown);
    // 抬起挂在 window 上：拖到画布外再松手很常见，只听 wrap 的 pointerup
    // 会漏掉，选区就永远停在「拖动中」。
    window.addEventListener("pointerup", onPerfUp);
    // 移出画布 / 窗口失焦都要收起：否则提示会「粘」在最后的位置上，
    // 后续曲线继续刷新，卡片里却是不再变化的老数值。
    wrap.addEventListener("pointerleave", () => {
      if (perfDrag) return;                    // 拖动中移出去不算「离开」
      perfHoverX = null; updatePerfTip();
    });
    window.addEventListener("blur", () => { perfHoverX = null; updatePerfTip(); });
    // 双击还原、Esc 清除：都比「再拖一次盖掉」更符合直觉
    wrap.addEventListener("dblclick", () => clearPerfRange());
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && perfRange) clearPerfRange();
    });
    if (els.perfRange) {
      // 卡片内容会在每次重绘时替换，监听挂在卡片本身（它不会被替换）
      els.perfRange.addEventListener("click", (e) => {
        const t = e.target;
        if (t && t.classList && t.classList.contains("pr-x")) clearPerfRange();
      });
    }
  }

  function onPerfDown(e) {
    if (!perfGeom) return;
    if (typeof e.button === "number" && e.button !== 0) return;
    const x = perfLocalX(e);
    if (x === null) return;
    perfDrag = { x0: perfClampX(perfGeom, x) };
    // 拖动期间收起悬停提示：选区边线和十字线叠在一起会分不清谁是谁
    perfHoverX = null;
    updatePerfTip();
    const wrap = els.perfCanvas.parentElement;
    if (wrap && wrap.setPointerCapture && e.pointerId !== undefined) {
      try { wrap.setPointerCapture(e.pointerId); } catch (err) { /* 不支持不影响功能 */ }
    }
  }

  function onPerfUp(e) {
    if (!perfDrag) return;
    const start = perfDrag.x0;
    perfDrag = null;
    const x = perfLocalX(e);
    const end = (x === null || !perfGeom) ? start : perfClampX(perfGeom, x);
    const model = perfRangeModel(start, end);
    if (!model) { clearPerfRange(); return; }   // 太窄 = 当成点击，顺手清掉旧选区
    perfRange = model;
    paintPerfBand(model.a, model.b);
    renderPerfRange(model);
  }

  // 悬停提示对全量采样点做最近点搜索（见 perfTipModel），而 pointermove 每秒
  // 可触发上百次；把提示更新合并到每帧一次，避免鼠标划过时反复全量扫描。
  let perfTipQueued = false;
  function queuePerfTip() {
    if (perfTipQueued) return;
    perfTipQueued = true;
    const run = () => { perfTipQueued = false; updatePerfTip(); };
    if (window.requestAnimationFrame) window.requestAnimationFrame(run);
    else setTimeout(run, 16);
  }

  function onPerfHover(e) {
    const x = perfLocalX(e);
    if (perfDrag) {
      // 拖动中：只更新色带，不弹提示也不出统计（松手才算一次）
      if (x === null) return;
      paintPerfBand(perfDrag.x0, perfClampX(perfGeom, x));
      return;
    }
    perfHoverX = x;
    queuePerfTip();
  }

  function queuePerfDraw() {
    if (perfDrawQueued) return;
    perfDrawQueued = true;
    const run = () => { perfDrawQueued = false; drawPerfChart(); };
    if (window.requestAnimationFrame) window.requestAnimationFrame(run);
    else setTimeout(run, 16);
  }

  /* 画布重绘：DPR 自适应 + 抽稀 + 断点 + 多设备分色。
     没有数据的时段画成断线而不是连一条假直线（那会把「设备掉线」画成
     「运行平稳」）。多设备时横轴统一用**时间**而非索引：各设备采样点数可能
     不同（某台中途掉线/重连），按索引对齐会把两条曲线整体错位几百毫秒。 */
  function drawPerfChart() {
    const cv = els.perfCanvas;
    if (!cv || !cv.getContext) return;
    const wrap = cv.parentElement;
    const w = Math.round(wrap ? wrap.clientWidth : 0);
    const h = Math.round(wrap ? wrap.clientHeight : 0);
    // 页签未激活时容器尺寸为 0：此时画出来的是 0×0 位图，切回来会一片空白
    if (w < 40 || h < 40) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
      cv.width = Math.round(w * dpr);
      cv.height = Math.round(h * dpr);
    }
    const ctx = cv.getContext("2d");
    if (!ctx || !ctx.setTransform) return;      // jsdom / 无 canvas 环境静默跳过
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const meta = PERF_METRICS[perfMetric] || PERF_METRICS.cpu;
    const multi = perfSessions.size > 1;

    // 组装各设备的时间序列（一次遍历算完全局时间范围与数据量）
    const all = [];
    let total = 0, tMin = Infinity, tMax = -Infinity;
    for (const [serial, sess] of perfSessions) {
      const pts = sess.samples.map((s) => {
        const v = s[perfMetric];
        const t = s.t || 0;
        if (t) { if (t < tMin) tMin = t; if (t > tMax) tMax = t; }
        return { t, v: typeof v === "number" && isFinite(v) ? v : null };
      });
      total += pts.length;
      all.push({
        serial, pts,
        color: multi ? perfColorOf(serial) : meta.color,
        focus: serial === (perfFocus || perfPrimarySerial()),
      });
    }
    if (els.perfEmpty) els.perfEmpty.hidden = total > 0;
    if (total < 2) {
      perfGeom = null;              // 没数据时悬停提示一并失效
      updatePerfTip();
      clearPerfRange();             // 选区也没法换算了，一起收掉
      ctx.fillStyle = "#6e8299";
      ctx.font = "11px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.fillText(total ? "正在采样…" : "--", w / 2, h / 2);
      return;
    }

    const padL = 46, padR = 12, padT = 12, padB = 20;
    const iw = Math.max(10, w - padL - padR);
    const ih = Math.max(10, h - padT - padB);
    const useTime = isFinite(tMin) && tMax > tMin;

    // 阈值线：取该指标的唯一阈值（min 或 max）。落在可视范围内才画，
    // 但下面的 Y 轴范围会主动把它纳进来——否则读数一旦远离阈值
    // （fps 掉到 30 而阈值 45），自动缩放会把阈值线挤出画布，
    // 恰恰在最该看见它的时候消失。
    const th = perfThresholds[perfMetric];
    const thVal = th
      ? (typeof th.min === "number" ? th.min
        : (typeof th.max === "number" ? th.max : null))
      : null;

    let lo = Infinity, hi = -Infinity;
    for (const s of all) {
      for (const p of s.pts) {
        if (p.v === null) continue;
        if (p.v < lo) lo = p.v;
        if (p.v > hi) hi = p.v;
      }
    }
    if (lo === Infinity) { lo = 0; hi = 1; }
    if (thVal !== null) { lo = Math.min(lo, thVal); hi = Math.max(hi, thVal); }
    if (meta.cap !== null) { lo = 0; hi = meta.cap; }
    else if (hi - lo < 1e-9) { lo = Math.max(0, lo - 1); hi = hi + 1; }
    else {
      const pad = (hi - lo) * 0.12;
      lo = Math.max(0, lo - pad);
      hi = hi + pad;
    }

    const xOf = (p, i, n) => (useTime
      ? padL + iw * ((p.t - tMin) / (tMax - tMin))
      : padL + iw * (i / Math.max(1, n - 1)));
    const yOf = (v) => padT + ih * (1 - (v - lo) / (hi - lo));

    // 留给悬停提示复用（同一套像素换算，见 perfTipModel / updatePerfTip）
    perfGeom = { all, useTime, tMin, tMax, padL, padR, padT, padB, w, h, iw, ih, lo, hi, yOf };

    // 网格 + 纵轴刻度
    ctx.font = "10px 'JetBrains Mono', monospace";
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    for (let k = 0; k <= 4; k++) {
      const val = lo + (hi - lo) * k / 4;
      const y = Math.round(yOf(val)) + 0.5;
      ctx.strokeStyle = "rgba(126, 166, 204, .13)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(w - padR, y);
      ctx.stroke();
      ctx.fillStyle = "#6e8299";
      ctx.fillText(fmtNum(Math.round(val * 10) / 10), padL - 6, y);
    }

    // 阈值参考线（虚线 + 右下角标签）：告警只在数字上体现不够——
    // 看趋势时必须能一眼看出「曲线压过线了」，而不是自己记住 45 这个数。
    if (thVal !== null && thVal >= lo && thVal <= hi) {
      const ty = Math.round(yOf(thVal)) + 0.5;
      ctx.save();
      if (ctx.setLineDash) ctx.setLineDash([5, 4]);
      ctx.strokeStyle = "rgba(255, 95, 107, .55)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(padL, ty);
      ctx.lineTo(w - padR, ty);
      ctx.stroke();
      if (ctx.setLineDash) ctx.setLineDash([]);
      ctx.restore();
      ctx.font = "9px 'JetBrains Mono', monospace";
      ctx.fillStyle = "rgba(255, 143, 154, .9)";
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      ctx.fillText("阈值 " + fmtNum(thVal), w - padR - 2, ty - 2);
    }

    // 焦点设备最后画（压在最上层），其余按插入顺序
    const order = all.slice().sort((a, b) => (a.focus ? 1 : 0) - (b.focus ? 1 : 0));
    const baseY = padT + ih;
    let bubble = null;

    for (const s of order) {
      // 抽稀：只影响绘制，统计与导出始终用全量
      let pts = s.pts;
      if (pts.length > PERF_CHART_MAX) {
        const step = Math.ceil(pts.length / PERF_CHART_MAX);
        const thinned = [];
        for (let i = 0; i < pts.length; i += step) thinned.push(pts[i]);
        if (thinned[thinned.length - 1] !== pts[pts.length - 1]) {
          thinned.push(pts[pts.length - 1]);
        }
        pts = thinned;
      }
      const n = pts.length;
      const segs = [];
      let cur = [];
      pts.forEach((p, i) => {
        if (p.v === null) { if (cur.length) { segs.push(cur); cur = []; } return; }
        cur.push({ x: xOf(p, i, n), y: yOf(p.v) });
      });
      if (cur.length) segs.push(cur);

      for (const seg of segs) {
        if (seg.length === 1) {
          ctx.fillStyle = s.color;
          ctx.beginPath();
          ctx.arc(seg[0].x, seg[0].y, 1.8, 0, Math.PI * 2);
          ctx.fill();
          continue;
        }
        // 面积渐变只在单设备时画：多条半透明面积叠在一起会糊成一片，
        // 反而看不清哪条是哪条。
        if (!multi) {
          const grad = ctx.createLinearGradient(0, padT, 0, baseY);
          grad.addColorStop(0, s.color + "3d");
          grad.addColorStop(1, s.color + "00");
          ctx.beginPath();
          ctx.moveTo(seg[0].x, baseY);
          seg.forEach((p) => ctx.lineTo(p.x, p.y));
          ctx.lineTo(seg[seg.length - 1].x, baseY);
          ctx.closePath();
          ctx.fillStyle = grad;
          ctx.fill();
        }

        ctx.beginPath();
        seg.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
        ctx.strokeStyle = s.color;
        ctx.lineWidth = s.focus ? 1.8 : 1.5;
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        ctx.stroke();
      }

      const lastSeg = segs.length ? segs[segs.length - 1] : null;
      let lastVal = null;
      for (let i = pts.length - 1; i >= 0; i--) {
        if (pts[i].v !== null) { lastVal = pts[i].v; break; }
      }
      if (lastSeg && lastSeg.length && multi) {
        const p = lastSeg[lastSeg.length - 1];
        ctx.beginPath();
        ctx.arc(p.x, p.y, s.focus ? 3.2 : 2.4, 0, Math.PI * 2);
        ctx.fillStyle = s.color;
        ctx.fill();
      }
      if (s.focus && lastSeg && lastSeg.length && lastVal !== null) {
        bubble = { x: lastSeg[lastSeg.length - 1].x, y: lastSeg[lastSeg.length - 1].y,
                   color: s.color, val: lastVal };
      }
    }

    // 末端光标点 + 数值气泡（只标焦点设备，多设备时避免一堆气泡挡住曲线）
    if (bubble) {
      ctx.beginPath();
      ctx.arc(bubble.x, bubble.y, 3.4, 0, Math.PI * 2);
      ctx.fillStyle = bubble.color;
      ctx.shadowColor = bubble.color;
      ctx.shadowBlur = 10;
      ctx.fill();
      ctx.shadowBlur = 0;

      const txt = fmtNum(bubble.val);
      ctx.font = "600 11px 'JetBrains Mono', monospace";
      const tw = ctx.measureText(txt).width + 10;
      const bx = Math.min(w - padR - tw, Math.max(padL, bubble.x - tw / 2));
      const by = Math.max(padT + 1, bubble.y - 20);
      ctx.fillStyle = "rgba(10, 15, 22, .88)";
      ctx.strokeStyle = bubble.color;
      ctx.lineWidth = 1;
      if (ctx.roundRect) {
        ctx.beginPath();
        ctx.roundRect(bx, by, tw, 16, 4);
        ctx.fill();
        ctx.stroke();
      } else {
        ctx.fillRect(bx, by, tw, 16);
      }
      ctx.fillStyle = bubble.color;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(txt, bx + tw / 2, by + 8);
    }

    // 首尾时间
    const t0 = useTime ? tMin : (all[0] && all[0].pts[0] ? all[0].pts[0].t : 0);
    const t1 = useTime ? tMax
      : (all[0] && all[0].pts.length ? all[0].pts[all[0].pts.length - 1].t : 0);
    const hhmm = perfClock;      // 与悬停提示共用同一个时间格式
    ctx.font = "10px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#6e8299";
    ctx.textBaseline = "alphabetic";
    ctx.textAlign = "left";
    ctx.fillText(hhmm(t0), padL, h - 6);
    ctx.textAlign = "right";
    ctx.fillText(hhmm(t1), w - padR, h - 6);
    // 采样在持续进来：指针停在原处时提示里的数值也要跟着刷新
    updatePerfTip();
    // 选区同理：曲线在往前长，区间数字必须跟着重算（超阈值次数尤其容易过期）
    refreshPerfRange();
  }

  function setPerfMetric(key, persist) {
    // 被监测项设置关掉的指标不可选：点隐藏卡片进不来，启动回填也要挡住
    if (!PERF_METRICS[key] || !perfEnabled.has(key)) return;
    perfMetric = key;
    document.querySelectorAll("#perf-stats .perf-stat").forEach((el) => {
      const on = el.dataset.metric === key;
      el.classList.toggle("on", on);
      el.setAttribute("aria-pressed", on ? "true" : "false");
    });
    if (els.perfChartTitle) els.perfChartTitle.textContent = PERF_METRICS[key].title;
    updatePerfLegend();           // 图例里的读数跟着指标走
    queuePerfDraw();
    if (persist) persistPref("perf_metric", key);
  }

  /* 把一台设备的一次 poll 结果并入本地会话表。返回是否真的多了采样点。 */
  function perfIngestOne(serial, snap) {
    if (!serial || !snap) return false;
    let sess = perfSessions.get(serial);
    if (!sess) {
      sess = { samples: [], seq: 0, info: {}, running: false, error: "" };
      perfSessions.set(serial, sess);
    }
    if (snap.info) sess.info = Object.assign({}, sess.info, snap.info);
    const before = sess.samples.length;
    if (Array.isArray(snap.samples) && snap.samples.length) {
      // 原地追加 + 头部裁剪，避免 concat/slice 每次都整份复制采样数组。
      // 后端 perf_poll 每轮只带回几个新点（1Hz 采样 / 600ms 轮询），但长会话
      // 本地已攒到 PERF_KEEP_MAX（2 万）个点：旧写法每次都要先复制一份 2 万
      // 元素数组、再 slice 复制一份 2 万元素数组（共 4 万次引用拷贝 + 2 个
      // 临时数组），每 600ms 一次，白白制造 GC 压力。push.apply 分批追加、
      // splice 只搬走超出的那一小段，开销与新点数成正比而非与总点数成正比。
      const add = snap.samples;
      // apply 的参数个数有引擎上限（通常 ~6 万），单批新点远小于此；仍分批
      // 以策万全，避免极端批量回包时抛 RangeError 打断轮询链。
      const CHUNK = 8192;
      for (let i = 0; i < add.length; i += CHUNK) {
        const end = Math.min(i + CHUNK, add.length);
        for (let j = i; j < end; j++) sess.samples.push(add[j]);
      }
      const over = sess.samples.length - PERF_KEEP_MAX;
      if (over > 0) sess.samples.splice(0, over);
    }
    if (typeof snap.seq === "number" && snap.seq > sess.seq) sess.seq = snap.seq;
    // 性能监控会话中的设备，后端不再单独采卡片指标（省一次 adb shell）；
    // 这里顺手把 perf 最新一点回填到卡片指标，让左栏数字不空着。
    if (sess.samples.length > before) {
      const s = sess.samples[sess.samples.length - 1];
      if (s) mergePerfSampleToCard(serial, s);
    }
    if (typeof snap.running === "boolean") sess.running = snap.running;
    if (typeof snap.error === "string") sess.error = snap.error;
    return sess.samples.length > before;
  }

  /* 把 perf 最新采样点回填到设备卡指标（与 device_metrics 同结构）。
     只补有值的项，避免 perf 某轮缺字段时把卡片已有数字清成 --。 */
  function mergePerfSampleToCard(serial, s) {
    if (!serial || !s) return;
    const prev = devMetrics[serial] || {};
    const pick = (v, old) => (v === null || v === undefined || !isFinite(v)) ? old : v;
    const merged = {
      cpu: pick(s.cpu, prev.cpu),
      mem_used: pick(s.mem_used, prev.mem_used),
      mem_total: pick(s.mem_total, prev.mem_total),
      temp: pick(s.temp, prev.temp),
    };
    merged.mem_pct = (merged.mem_total && merged.mem_used !== null && merged.mem_used !== undefined)
      ? Math.round(merged.mem_used / merged.mem_total * 1000) / 10 : prev.mem_pct;
    devMetrics[serial] = merged;
    const n = devCards.get(serial);
    if (n) updateDeviceMetrics(n);
  }

  /* 兼容两种返回结构：新后端 {sessions:{serial: snap}}；旧结构/测试替身的
     扁平 {samples, seq, info, running}（当作一台设备处理）。 */
  function perfIngest(res) {
    if (!res) return false;
    let grew = false;
    if (res.sessions && typeof res.sessions === "object") {
      for (const serial of Object.keys(res.sessions)) {
        if (perfIngestOne(serial, res.sessions[serial])) grew = true;
      }
    } else if (Array.isArray(res.samples)) {
      const key = (res.info && res.info.serial) || firstChecked() || "_";
      if (perfIngestOne(key, res)) grew = true;
      if (res.info && res.info.serial) perfInfo = res.info;
    } else {
      return false;
    }
    if (!perfFocus || !perfSessions.has(perfFocus)) perfFocus = perfPrimarySerial();
    // 没有新点时不重算全量统计、也不重绘画布：1Hz 采样 + 600ms 轮询下，
    // 每轮都全量遍历 7 个指标 × 上万个点纯属白烧 CPU。
    if (grew) updatePerfStats();
    else updatePerfLegend();
    syncPerfButtons();
    if (grew) queuePerfDraw();
    return grew;
  }

  function perfCursor() {
    const out = {};
    for (const [serial, s] of perfSessions) out[serial] = s.seq || 0;
    return out;
  }

  async function perfPollOnce() {
    perfTimer = null;
    if (!hasApi()) return;
    const epoch = perfEpoch;   // 记录本次轮询属于哪一代会话
    // 同 pollOnce：续约必须无条件发生。perfIngest 里要做排序 / 画图 / 阈值判定，
    // 任何一个采样点结构异常抛错，都会让曲线永久停在那一帧（界面还显示"采集中"，
    // 用户以为设备卡了，实际是前端轮询链断了）。
    try {
      const cursor = perfCursor();
      const res = await callApi(api.perf_poll(
        Object.keys(cursor).length ? cursor : 0));
      // 在途回包期间若点了停止/重开（epoch 已变）：丢弃这次结果，绝不据此改
      // 运行状态或续约。否则在 stopPerf 之后的旧回包会把界面翻回「运行中」。
      if (epoch !== perfEpoch) return;
      if (res) {
        if (res.info && res.info.serial) perfInfo = res.info;
        perfIngest(res);
        // 后端所有会话都退出（设备掉线 / adb 挂了）时把界面拉回停态并说明原因
        if (typeof res.running === "boolean" && res.running !== perfRunning) {
          setPerfRunning(res.running);
          if (!res.running) {
            let why = res.error || "";
            if (!why && res.sessions) {
              for (const k of Object.keys(res.sessions)) {
                if (res.sessions[k] && res.sessions[k].error) {
                  why = res.sessions[k].error;
                  break;
                }
              }
            }
            setPerfState("监控已中断" + (why ? "：" + why : ""), "err", why);
          }
        }
      }
    } catch (e) {
      try {
        setPerfState("性能数据处理异常：" + ((e && e.message) || e)
          + "（采样仍在后台继续，曲线可能缺几个点）", "err", "");
      } catch (_) { /* 提示本身失败也不能中断轮询 */ }
    } finally {
      // 只在会话代数没变时才续约：stopPerf 会让 epoch 自增，那条链必须在这里
      // 终止，不能因为在途回包晚到而「诈尸」续出新的轮询。
      if (epoch === perfEpoch && perfRunning) perfTimer = setTimeout(perfPollOnce, PERF_POLL_MS);
    }
  }

  /* ---------------- 目标应用选择器（下拉 + 模糊搜索） ----------------
     三种互斥取值（落盘在 config.json 的 perf_pkg）：
       ""            跟随前台应用：后端每 10 次采样重探一次，切 App 自动跟过去
       "__system__"  监控全系统：只采整机指标（CPU / 系统内存 / 电量 / 温度）
       包名          锁定某个应用：PSS / 帧率 / 卡顿这些应用级指标才有意义
     「跟随前台」沿用空串、不新造值：老配置文件里的包名照旧生效，老版本读到空串
     也仍然理解成「跟随前台」。 */

  const PERF_PKG_SYSTEM = "__system__";
  const PERF_PKG_RE = /^[A-Za-z0-9_][A-Za-z0-9_.]*$/;
  const PERF_PKG_ROWS_MAX = 300;   // 一次最多渲染多少行（系统应用全开时能上千）
  let perfPkg = "";                // 当前选择（与 config.json 的 perf_pkg 同步）
  let perfPkgCache = null;         // {serial, third:[], system:[]}
  let perfPkgLoading = false;

  function perfPkgText(v) {
    if (!v) return "跟随前台应用";
    if (v === PERF_PKG_SYSTEM) return "监控全系统";
    return v;
  }

  function perfInfoPkgText(info) {
    info = info || {};
    if (info.pkg_mode === "system") return "全系统（仅整机指标）";
    if (info.pkg) return info.pkg + (info.pkg_mode === "auto" ? "（跟随前台）" : "");
    return "跟随前台（未探测到）";
  }

  function syncPerfPkg() {
    if (!els.perfPkgBtn) return;
    els.perfPkgLabel.textContent = perfPkgText(perfPkg);
    els.perfPkgBtn.classList.toggle("is-set", !!perfPkg);
    els.perfPkgBtn.title = perfPkg
      ? "当前目标：" + perfPkgText(perfPkg) + "（点击更换）"
      : "默认跟随前台应用：操作哪个 App 就监控哪个（点击可锁定某个应用 / 全系统）";
  }

  function setPerfPkg(v, silent) {
    perfPkg = (v || "").trim();
    syncPerfPkg();
    if (silent) return;
    persistPref("perf_pkg", perfPkg);
    // 后端只在 perf_start 那一刻读一次 pkg：监控进行中改目标必须说清何时生效，
    // 否则用户会盯着曲线等「换个应用」，以为没生效。
    if (perfRunning) {
      showToast("info", "目标已改为「" + perfPkgText(perfPkg) + "」，下次开始监控生效");
    }
  }

  // 模糊匹配：先按子串命中（越靠前分越高），再退化成「按顺序出现即可」
  // （com.kwo 也能命中 com.tencent.kuwo）。完全不命中返回 -1。
  // 性能监控「应用包名」与 Logcat「按包」两处共用同一套匹配口径。
  function pkgFuzzyScore(needle, hay) {
    if (!needle) return 0;
    const at = hay.indexOf(needle);
    if (at >= 0) return 1000 - at;
    let pos = 0, gaps = 0, last = -1;
    for (let i = 0; i < needle.length; i++) {
      const hit = hay.indexOf(needle.charAt(i), pos);
      if (hit < 0) return -1;
      if (last >= 0) gaps += hit - last - 1;
      last = hit; pos = hit + 1;
    }
    return 500 - gaps;
  }

  function perfPkgRows() {
    if (!perfPkgCache) return [];
    const kw = ((els.perfPkgSearch && els.perfPkgSearch.value) || "").trim().toLowerCase();
    const sys = new Set(perfPkgCache.system || []);
    const all = (perfPkgCache.third || []).concat(perfPkgCache.system || []);
    const withSys = !!(els.perfPkgAll && els.perfPkgAll.checked);
    const rows = [];
    all.forEach((pkg) => {
      const isSys = sys.has(pkg);
      if (isSys && !withSys) return;
      const score = kw ? pkgFuzzyScore(kw, pkg.toLowerCase()) : 0;
      if (kw && score < 0) return;
      rows.push({ pkg: pkg, sys: isSys, score: score });
    });
    rows.sort((a, b) => (b.score - a.score) || (a.pkg < b.pkg ? -1 : a.pkg > b.pkg ? 1 : 0));
    return rows;
  }

  function renderPerfPkgModes() {
    if (!els.perfPkgModes) return;
    Array.from(els.perfPkgModes.querySelectorAll(".pkg-mode")).forEach((b) => {
      const v = b.dataset.pkg === "auto" ? "" : (b.dataset.pkg || "");
      b.classList.toggle("on", v === perfPkg);
    });
  }

  function renderPerfPkgList() {
    if (!els.perfPkgList) return;
    const list = els.perfPkgList;
    list.innerHTML = "";
    const tip = (text) => {
      const d = document.createElement("div");
      d.className = "pkg-tip";
      d.textContent = text;
      list.appendChild(d);
    };
    const setCount = (text) => { if (els.perfPkgCount) els.perfPkgCount.textContent = text; };
    if (perfPkgLoading) { setCount(""); tip("正在读取设备上的应用…"); return; }
    if (!perfPkgCache) {
      setCount("");
      tip(checkedDevices().length ? "点「刷新」读取设备上的应用" : "请先在左侧勾选一台设备");
      return;
    }
    const rows = perfPkgRows();
    setCount(rows.length
      ? ("共 " + rows.length + " 个"
         + (rows.length > PERF_PKG_ROWS_MAX ? "，显示前 " + PERF_PKG_ROWS_MAX : ""))
      : "无匹配");
    if (!rows.length) { tip("（无匹配应用，可直接回车使用输入的包名）"); return; }
    rows.slice(0, PERF_PKG_ROWS_MAX).forEach((r) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "pkg-item" + (r.sys ? " is-sys" : "") + (r.pkg === perfPkg ? " on" : "");
      item.dataset.pkg = r.pkg;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", r.pkg === perfPkg ? "true" : "false");
      const name = document.createElement("span");
      name.className = "pkg-item-n";
      name.textContent = r.pkg;
      item.appendChild(name);
      if (r.sys) {
        const tag = document.createElement("span");
        tag.className = "pkg-item-t";
        tag.textContent = "系统";
        item.appendChild(tag);
      }
      list.appendChild(item);
    });
  }

  async function loadPerfPkgs(force) {
    const serial = perfFocus || perfPrimarySerial() || firstChecked() || "";
    if (!serial) { perfPkgCache = null; renderPerfPkgList(); return; }
    if (!force && perfPkgCache && perfPkgCache.serial === serial) return;
    if (!api || typeof api.perf_list_packages !== "function") {
      perfPkgCache = null;
      renderPerfPkgList();
      if (els.perfPkgCount) els.perfPkgCount.textContent = "后端不支持读取应用列表";
      return;
    }
    perfPkgLoading = true;
    renderPerfPkgList();
    const res = await callApi(api.perf_list_packages(serial, !!force));
    perfPkgLoading = false;
    if (!res || res.ok === false) {
      perfPkgCache = null;
      renderPerfPkgList();
      if (els.perfPkgCount) {
        els.perfPkgCount.textContent = (res && (res.message || res.reason)) || "读取失败";
      }
      return;
    }
    perfPkgCache = { serial: res.serial || serial, third: res.third || [],
      system: res.system || [] };
    renderPerfPkgList();
  }

  function openPerfPkgPop() {
    if (!els.perfPkgPop) return;
    els.perfPkgPop.classList.remove("hidden");
    if (els.perfPkgBtn) els.perfPkgBtn.setAttribute("aria-expanded", "true");
    if (els.perfPkgSearch) { els.perfPkgSearch.value = ""; els.perfPkgSearch.focus(); }
    renderPerfPkgModes();
    renderPerfPkgList();
    loadPerfPkgs(false);
  }

  function closePerfPkgPop() {
    if (!els.perfPkgPop || els.perfPkgPop.classList.contains("hidden")) return;
    els.perfPkgPop.classList.add("hidden");
    if (els.perfPkgBtn) els.perfPkgBtn.setAttribute("aria-expanded", "false");
  }

  // 回车：有匹配就取最相关的那条；一条都没匹配就当「手动输入包名」用
  // （后端有白名单校验，非法值不会漏进设备端脚本）。
  function applyPerfPkgTyped() {
    const raw = ((els.perfPkgSearch && els.perfPkgSearch.value) || "").trim();
    if (!raw) { closePerfPkgPop(); return; }
    const rows = perfPkgRows();
    if (rows.length) { setPerfPkg(rows[0].pkg); closePerfPkgPop(); return; }
    if (!PERF_PKG_RE.test(raw)) {
      showToast("warn", "包名只能含字母 / 数字 / 下划线 / 点，例如 com.tencent.kuwo");
      return;
    }
    setPerfPkg(raw);
    closePerfPkgPop();
  }

  function bindPerfPkgPicker() {
    if (!els.perfPkgBtn || !els.perfPkgPop) return;
    syncPerfPkg();
    els.perfPkgBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (els.perfPkgPop.classList.contains("hidden")) openPerfPkgPop();
      else closePerfPkgPop();
    });
    // 弹层内点击不冒泡到 document（否则「点选项」会先被外面的关闭逻辑吃掉）
    els.perfPkgPop.addEventListener("click", (ev) => ev.stopPropagation());
    document.addEventListener("click", closePerfPkgPop);
    if (els.perfPkgSearch) {
      els.perfPkgSearch.addEventListener("input", renderPerfPkgList);
      els.perfPkgSearch.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") { ev.preventDefault(); applyPerfPkgTyped(); }
        else if (ev.key === "Escape") { ev.preventDefault(); closePerfPkgPop(); }
      });
    }
    if (els.perfPkgModes) {
      els.perfPkgModes.addEventListener("click", (ev) => {
        const b = ev.target && ev.target.closest ? ev.target.closest(".pkg-mode") : null;
        if (!b) return;
        setPerfPkg(b.dataset.pkg === "auto" ? "" : (b.dataset.pkg || ""));
        closePerfPkgPop();
      });
    }
    if (els.perfPkgList) {
      // 事件委托：列表可能有几百行，逐行绑监听会在每次重绘后堆积
      els.perfPkgList.addEventListener("click", (ev) => {
        const it = ev.target && ev.target.closest ? ev.target.closest(".pkg-item") : null;
        if (!it) return;
        setPerfPkg(it.dataset.pkg || "");
        closePerfPkgPop();
      });
    }
    if (els.perfPkgAll) {
      els.perfPkgAll.addEventListener("change", () => {
        persistPref("perf_pkg_all", !!els.perfPkgAll.checked);
        renderPerfPkgList();
      });
    }
    if (els.perfPkgRefresh) {
      els.perfPkgRefresh.addEventListener("click", () => loadPerfPkgs(true));
    }
  }

  async function startPerf() {
    const list = checkedDevices();
    if (!list.length) { showToast("warn", "请先在左侧勾选至少一台受控设备"); return; }
    // 自增会话代数：让任何在途的旧轮询回包失效。并在 await 之前就把 running
    // 置位——否则 perf_start 要 1~2s 才返回，这期间「开始」按钮仍可点，双击会
    // 连发两次 perf_start，后端重建会话把第一次掐掉，界面状态错乱。
    const epoch = ++perfEpoch;
    setPerfRunning(true);
    const ms = Math.min(10000, Math.max(200, parseInt(els.perfInterval.value, 10) || 1000));
    els.perfInterval.value = String(ms);
    perfSessions = new Map();
    perfFocus = "";
    perfInfo = {};
    perfAlertOn = {};
    perfAlertQuiet = 0;
    updatePerfStats();
    queuePerfDraw();
    setPerfState("启动中…");
    markBtnBusy(els.perfStart, true);
    // 第一个参数传 null：交给后端取「全部受控设备」，多台即进入对比模式
    // 第 4 参：当前启用的监测项。后端据此裁剪设备端 adb 命令——关掉的指标
    // 是真的不采，不只是界面少一张卡。
    const res = await callApi(api.perf_start(
      null, ms, perfPkg, Array.from(perfEnabled)));
    markBtnBusy(els.perfStart, false);
    // 期间又触发了 stop / 另一次 start：本次结果已过期，丢弃。
    if (epoch !== perfEpoch) return;
    if (!res || res.ok === false) {
      const why = (res && (res.error || res.reason)) || "未知原因";
      setPerfRunning(false);   // 回滚 await 前的置位，恢复「开始」按钮
      setPerfState("启动失败", "err", why);
      showToast("err", "性能监控启动失败：" + why);
      return;
    }
    // 先按返回的会话表铺好设备名：第一帧样本到之前图例就有内容可显示
    if (res.sessions) {
      for (const serial of Object.keys(res.sessions)) {
        perfSessions.set(serial, {
          samples: [], seq: 0, info: res.sessions[serial] || {},
          running: true, error: "",
        });
      }
    }
    perfFocus = perfPrimarySerial();
    perfInfo = res.info || {};
    const count = perfSessions.size || 1;
    setPerfRunning(true);
    setPerfState(
      count > 1 ? "监控中 · " + count + " 台设备" : "监控中 · " + (perfInfo.model || res.serial),
      "ok",
      "应用：" + perfInfoPkgText(perfInfo) + "\n分辨率：" + (perfInfo.size || "--")
      + "\n采样间隔：" + (res.interval || ms / 1000) + " 秒");
    if (res.failed && Object.keys(res.failed).length) {
      const names = Object.keys(res.failed).join("、");
      showToast("warn", "以下设备未能开始监控：" + names);
    }
    updatePerfStats();
    if (perfTimer) clearTimeout(perfTimer);
    perfTimer = setTimeout(perfPollOnce, 300);
  }

  async function stopPerf() {
    // 先自增代数：让此刻在途的 perf_poll 回包全部失效，避免它晚到把已停界面
    // 翻回「运行中」。setPerfRunning(false) 也会掐断已排队的轮询定时器。
    ++perfEpoch;
    markBtnBusy(els.perfStop, true);
    await callApi(api.perf_stop());
    setPerfRunning(false);
    // 收尾再拉一次：把停止瞬间还在路上的采样点补齐，别让最后几秒缺口
    const cursor = perfCursor();
    const res = await callApi(api.perf_poll(
      Object.keys(cursor).length ? cursor : 0));
    if (res) perfIngest(res);
    setPerfState("已停止 · " + perfTotalPoints() + " 个采样点");
    updatePerfStats();
    queuePerfDraw();
    markBtnBusy(els.perfStop, false);
  }

  async function exportPerf() {
    if (!perfTotalPoints()) { showToast("warn", "还没有采样数据，先开始监控"); return; }
    els.perfExport.disabled = true;
    markBtnBusy(els.perfExport, true);
    setPerfState("正在生成报告…");
    const res = await callApi(api.perf_export());
    markBtnBusy(els.perfExport, false);
    els.perfExport.disabled = false;
    if (!res || res.ok === false) {
      setPerfState("导出失败", "err", (res && res.reason) || "");
      showToast("err", "报告导出失败：" + ((res && res.reason) || "未知原因"));
      return;
    }
    if (res.sessions > 1) {
      setPerfState("已生成 " + res.sessions + " 份报告" + (res.compare ? " + 对比" : ""),
                   "ok", res.compare || res.html);
      showToast("ok", "✓ 已生成 " + res.sessions + " 份性能报告"
                + (res.compare ? " + 1 份对比报告" : "")
                + "（共 " + res.rows + " 个采样点）");
    } else {
      setPerfState("报告：" + res.html, "ok", res.html);
      showToast("ok", "✓ 性能报告已生成（" + res.rows + " 个采样点）");
    }
    // 报告就是拿来读的：导出后直接用默认浏览器打开（与「命令导出」不同，
    // 那个是回传给别人的文本，弹编辑器反而打断操作）。
    // 多设备时优先打开对比报告：它才是这一轮真正要看的那份。
    const openPath = res.compare || res.html;
    if (openPath && api.open_local_file) {
      const r = await callApi(api.open_local_file(openPath));
      if (r && r.ok === false) {
        pushStatus("err", "⚠ 未能打开报告文件：" + (r.reason || "未知原因"));
      }
    }
  }
  /* ---------------- 文件 ---------------- */
  function renderFileDev(forceList) {
    // 文件 tab 与 Logcat 完全对齐：随左侧受控设备自动联动，取第一个作为当前浏览设备
    const next = firstChecked();
    const changed = next !== fileSerial;
    // 防呆：传输进行中不允许切换/取消设备——否则进度事件仍指向旧设备，且传输
    // 目标设备与界面显示的设备错配。必须在改 fileSerial 之前拦截。
    if (changed && guardActive()) {
      pushStatus("warn", "⚠ 文件传输进行中，暂不能切换设备；请等待完成或取消传输。");
      return;
    }
    els.fileDevNow.textContent = next ? "设备: " + next : "未选设备";
    fileSerial = next;
    if (fileListTimer) { clearTimeout(fileListTimer); fileListTimer = null; }
    if (!next) {
      // 无受控设备：清空表格，同时复位选择态——否则「已选 N 项」与批量按钮
      // 会停在空表格上（按钮可点但点了没用），与 onFile 的失败分支不一致。
      els.fileBody.innerHTML = "";
      fileAnchor = null;
      els.fileSelAll.checked = false;
      fileDirty = false;
      updateFileSel();
      return;
    }
    if (changed) {
      // 设备切换后，旧设备的浏览路径在新设备上多半不存在（如 /data/local/tmp、
      // /log/logcat）：继续照旧路径列目录会直接报「无权限 / 目录不存在」。故切换
      // 设备时复位到根，从根目录重新加载，而不是停在上一台设备的某个子目录。
      els.filePath.value = "/";
      filePath = "/";
      fileDirty = true;
    }
    // 关键：用户不在文件页时**绝不**发 `adb shell ls`。
    // 旧实现每收到一次 devices 事件就 renderFileDev()，设备一出现（启动首刷 /
    // 重启ADB 后重连）就在后台列一次根目录；这是程序启动后第一条真正的 USB
    // 批量读写，也是现场「PowerShell 只跑 adb devices 很稳，程序一开就掉」的
    // 直接诱因：设备刚重枚举、或被杀 server 还没就绪时发 `ls`，adb 直接
    // `error: closed`，USB transport 随之被撕掉。
    if (mainActiveTab !== "files") return;
    if (!changed && !forceList && !fileDirty) return;
    fileDirty = false;
    // 设备刚切换/重连时给 USB 一个短暂的稳定窗口再列目录；期间又来一次
    // devices 事件会清掉旧定时器，只保留最后一次。
    const target = next;
    fileListTimer = setTimeout(() => {
      fileListTimer = null;
      if (mainActiveTab !== "files" || fileSerial !== target) return;
      gotoPath(true);
    }, changed ? 800 : 0);
  }
  function onFile(p) {
    if (p.error) {
      // 迟到的「别人」的错误：用户已经切到另一台设备，这份错误与眼前的列表无关，
      // 照它清空会把当前设备的文件区误判成「目录不可访问」（成功分支早就做了这个
      // 校验，错误分支漏了 —— 设备切得越快越容易踩到）。
      if (p.serial && fileSerial && p.serial !== fileSerial) return;
      pushStatus("err", "⚠ " + p.error);
      // 目录列不出来分两种，处理方式不同：
      //  · 失败的正是「当前正在浏览的目录」自身（刷新当前目录失败：车机无 root /
      //    无权限 / 目录已不存在等）。此时继续展示该目录上一次成功时的内容是陈旧且
      //    误导的（例：/log/logcat 已不可访问，列表却仍列着 logcat.txt）。故清空
      //    列表并复位选择态，让文件区刷新为空白。
      //  · 进入的是「另一个目录」失败（如进 /data 无权限）：停留在当前目录、保留原
      //    列表，仅把输入框回退到当前目录（filePath），避免停在一个进不去的路径。
      if (sameDir(p.path || "/", filePath)) {
        els.fileBody.innerHTML = "";
        fileAnchor = null;
        els.fileSelAll.checked = false;
        updateFileSel();
      } else {
        els.filePath.value = filePath;
      }
      return;
    }
    if (p.serial !== fileSerial) return;
    els.filePath.value = p.path || "/";
    filePath = p.path || "/";
    fileAnchor = null;            // 新目录 = 新的选择上下文，避免 Shift 区间跨目录串选
    renderFileEntries(p.entries || []);
    els.fileSelAll.checked = false;
    updateFileSel();
  }

  /* 渲染目录条目。
     两处性能取舍（/sdcard 常见几百到两千项，每次刷新都会重来一遍）：
       · DocumentFragment 批量插入：逐行 appendChild 是 N 次布局，改用片段只在
         最后触发一次；
       · 不给每行挂监听器（旧实现每行 5~6 个：勾选框 change、名称 click、三个
         操作按钮 click），2000 行就是上万个闭包常驻内存。改为在 #file-body 上
         各挂一个（见 bindFileBodyEvents），按行上的 data-* 定位。 */
  function renderFileEntries(entries) {
    // 缓存原始条目并应用当前列排序；onFile 拿到的 entries 是后端的默认序
    // （目录在前、名称升序），排序是纯前端视图操作，不动数据本身。
    fileEntriesRaw = entries || [];
    const body = els.fileBody;
    body.textContent = "";
    const frag = document.createDocumentFragment();
    sortedEntries(fileEntriesRaw).forEach((e) => {
      const tr = document.createElement("tr");
      if (e.is_dir) tr.className = "dir";
      tr.dataset.name = e.name;
      tr.dataset.path = fullPath(e.name);
      // 选择列：每行一个复选框（父目录「..」不参与批量选择）
      const sel = document.createElement("td"); sel.className = "col-sel";
      if (e.name !== "..") {
        const cb = document.createElement("input");
        cb.type = "checkbox"; cb.className = "file-check";
        cb.value = fullPath(e.name);
        sel.appendChild(cb);
      }
      const name = document.createElement("td"); name.className = "name";
      name.textContent = (e.is_dir ? "📁 " : "📄 ") + e.name;
      name.style.cursor = "pointer";
      name.title = e.is_dir && e.name !== ".." ? "单击进入目录" : "单击切换选择（支持 Ctrl / Shift）";
      const size = document.createElement("td"); size.textContent = fmtSize(e.size);
      const date = document.createElement("td"); date.textContent = e.date || "";
      const perm = document.createElement("td"); perm.textContent = e.perm || "";
      const act = document.createElement("td"); act.className = "act";
      /* 父目录行（".."）只作导航入口，不给操作按钮：
         「重命名」= `mv /sdcard/Download/.. /sdcard/Download/x`，等于把**父目录
         整个搬走**；「删除」= `rm -rf .../Download/..`，等于删掉上一级。对用户
         毫无意义，却恰好是最容易被误点的一行（它永远排在第一行）。
         留着空单元格，列的宽度与其它行对齐。 */
      if (e.name !== "..") {
        if (!e.is_dir) {
          act.appendChild(mkAct("下载", "download", "download"));
          act.appendChild(mkAct("查看", "view", "eye"));
        }
        act.appendChild(mkAct("重命名", "rename", "edit"));
        act.appendChild(mkAct("删除", "delete", "trash"));
      }
      tr.appendChild(sel); tr.appendChild(name); tr.appendChild(size); tr.appendChild(date); tr.appendChild(perm); tr.appendChild(act);
      frag.appendChild(tr);
    });
    body.appendChild(frag);
  }

  /* 文件表格列排序（纯前端视图，不动后端数据）。
     约定：
       · 无排序（key=null）→ 保持后端原序（目录在前、名称升序）；
       · 「..」父目录恒在顶部、目录恒排在文件之前（Windows / Finder 惯例），
         这两条不受升/降序影响，避免「返回上级」被翻到列表底部；
       · 组内按所选列比较，同值时回退名称升序保证结果稳定；
       · 日期是 YYYY-MM-DD[ HH:MM] 定宽格式，字典序即时序，无需解析。 */
  function fileSortCompare(a, b) {
    if (a.name === "..") return b.name === ".." ? 0 : -1;
    if (b.name === "..") return 1;
    const ad = a.is_dir ? 1 : 0, bd = b.is_dir ? 1 : 0;
    if (ad !== bd) return bd - ad;
    const byName = (x, y) => String(x.name || "").localeCompare(String(y.name || ""), undefined, { numeric: true, sensitivity: "base" });
    let c = 0;
    if (fileSort.key === "size") {
      c = (Number(a.size) || 0) - (Number(b.size) || 0);
    } else if (fileSort.key === "date") {
      const da = String(a.date || ""), db = String(b.date || "");
      c = da < db ? -1 : da > db ? 1 : 0;
    } else if (fileSort.key === "perm") {
      const pa = String(a.perm || ""), pb = String(b.perm || "");
      c = pa < pb ? -1 : pa > pb ? 1 : 0;
    } else {
      c = byName(a, b);
    }
    if (c === 0) c = byName(a, b);
    return c * fileSort.dir;
  }
  function sortedEntries(entries) {
    const arr = Array.isArray(entries) ? entries.slice() : [];
    if (!fileSort.key) return arr;               // 默认序：原样返回
    return arr.sort(fileSortCompare);
  }
  function syncSortIndicators() {
    document.querySelectorAll(".file-table th.sortable").forEach((th) => {
      const active = th.dataset.sort === fileSort.key;
      th.setAttribute("aria-sort", active ? (fileSort.dir > 0 ? "ascending" : "descending") : "none");
      th.classList.toggle("sorted", active);
      const ind = th.querySelector(".sort-ind");
      if (ind) ind.textContent = active ? (fileSort.dir > 0 ? "▲" : "▼") : "";
    });
  }
  // 点表头：同列切升/降，换列默认升序。用 appendChild 把现有行按新序重新挂载，
  // 移动 DOM 节点而非重建 —— 批量勾选状态因此得以保留。
  function applyFileSort(key) {
    if (!key) return;
    if (fileSort.key === key) fileSort.dir = -fileSort.dir;
    else fileSort = { key, dir: 1 };
    syncSortIndicators();
    const body = els.fileBody;
    if (!body) return;
    const byName = new Map();
    Array.from(body.querySelectorAll("tr")).forEach((tr) => byName.set(tr.dataset.name, tr));
    sortedEntries(fileEntriesRaw).forEach((e) => {
      const tr = byName.get(e.name);
      if (tr) body.appendChild(tr);              // appendChild 移动已有节点，不销毁
    });
  }

  /* #file-body 的事件委托：一次绑定，服务所有行（行内容随刷新整体重建）。 */
  function bindFileBodyEvents() {
    const body = els.fileBody;
    if (!body) return;
    body.addEventListener("click", (ev) => {
      const t = ev.target;
      if (!t || !t.closest) return;
      const tr = t.closest("tr");
      if (!tr || !tr.dataset) return;
      const actBtn = t.closest("[data-act]");
      if (actBtn) {
        fileRunAction(actBtn.dataset.act, tr.dataset.path || "",
                      tr.dataset.name || "", actBtn);
        return;
      }
      if (!t.closest("td.name")) return;        // 只认「名称」列
      const nm = tr.dataset.name || "";
      if (nm === "..") { els.filePath.value = dirOf(filePath); gotoPath(); return; }
      if (tr.classList.contains("dir")) {
        els.filePath.value = filePath.replace(/\/$/, "") + "/" + nm;
        gotoPath();
        return;
      }
      const cb = tr.querySelector(".file-check");
      if (!cb) return;
      if (ev.shiftKey && fileAnchor) {
        shiftSelectFiles(cb.value);
      } else {
        cb.checked = !cb.checked;
        fileAnchor = cb.value;
      }
      updateFileSel();
    });
    body.addEventListener("change", (ev) => {
      const cb = ev.target;
      if (!cb || !cb.classList || !cb.classList.contains("file-check")) return;
      fileAnchor = cb.value;
      updateFileSel();
    }, true);   // 捕获阶段：真实 change 会冒泡，但捕获不依赖构造方是否传 bubbles
  }

  /* 文件页「名称」输入的校验（重命名 / 新建文件夹 / 新建文件）。
     只接受当前目录里的**一项**，不接受路径分隔符：
      · 带 / 时 `mv old new` 的语义等于「移动到别处」，用户以为在改名，文件却搬走了；
      · 根目录下再拼 "/x" 还会得到 "//x"（早前就有过这个 bug）。
     返回 {ok, name, why}；与原名相同时 ok=false 且 why 为空（静默跳过，不打扰）。 */
  function validateEntryName(raw, oldName) {
    const name = String(raw == null ? "" : raw).trim();
    if (!name) return { ok: false, why: "名称不能为空" };
    if (name === "." || name === "..") return { ok: false, why: "「.」和「..」是目录保留名" };
    if (name.indexOf("/") !== -1 || name.indexOf("\\") !== -1) {
      return { ok: false, why: "名称不能包含 / 或 \\（这里只做改名，不做移动）" };
    }
    if (oldName && name === oldName) return { ok: false, why: "" };
    return { ok: true, name: name };
  }

  /* 行内操作按钮（委托到 #file-body，见 bindFileBodyEvents）。 */
  async function fileRunAction(act, path, name, btn) {
    if (!path) return;
    if (act === "download") {
      startDownload(path, name || (path || "").split("/").pop(), null);
    } else if (act === "view") {
      if (btn) { btn.disabled = true; markBtnBusy(btn, true); }
      await callApi(api.file_view(fileSerial, path));
      if (btn) { markBtnBusy(btn, false); btn.disabled = false; }
    } else if (act === "rename") {
      // 目标必须是「当前目录 + 新名」：早前用 dirOf(filePath)（当前目录的
      // **父目录**）拼接，在 /sdcard/Download 里改名会把文件搬到 /sdcard，
      // 根目录还会拼出 "//d.txt"。
      // 用自绘输入框：pywebview 部分版本里 window.prompt 返回 null，改名会点了没反应。
      askInput({ title: "重命名", label: "新名称：", value: name, ok: "重命名",
                 hint: "只改当前目录里的名字，不能带 /（不做移动）" }).then((n) => {
        if (n === null) return;
        const v = validateEntryName(n, name);
        if (!v.ok) { if (v.why) pushStatus("err", "⚠ " + v.why); return; }
        callApi(api.file_rename(fileSerial, path, fullPath(v.name)));
      });
    } else if (act === "delete") {
      askConfirm({ title: "删除文件",
                   text: "确定删除以下项目？此操作不可恢复。\n" + path,
                   yes: "删除", danger: true }).then(async (yes) => {
        if (!yes) return;
        if (btn) { btn.disabled = true; markBtnBusy(btn, true); }
        await callApi(api.file_remove(fileSerial, [path]));
        if (btn) { markBtnBusy(btn, false); btn.disabled = false; }
      });
    }
  }

  function mkAct(text, act, icon) {
    const b = document.createElement("button"); b.className = "btn tiny";
    b.dataset.act = act;
    if (icon) { const svg = makeIcon(icon); if (svg) b.appendChild(svg); }
    b.appendChild(document.createTextNode(text)); return b;
  }
  /* 文件批量操作：勾选态直接读 DOM（刷新后自然清空，无需维护额外状态）。 */
  function fileCheckedPaths() {
    return Array.from(document.querySelectorAll("#file-body .file-check:checked"))
      .map((c) => c.value).filter(Boolean);
  }
  function updateFileSel() {
    const checks = Array.from(document.querySelectorAll("#file-body .file-check"));
    const n = checks.filter((c) => c.checked).length;
    els.fileSelCount.textContent = "已选 " + n + " 项";
    els.fileBatchDl.disabled = n === 0;
    els.fileBatchDel.disabled = n === 0;
    // 全选框：仅当存在可选项且全部勾选时为选中
    els.fileSelAll.checked = checks.length > 0 && n === checks.length;
  }
  /* Shift 区间选择：以锚点（fileAnchor）到点击行为端点，选中区间内全部、取消区间外。 */
  function shiftSelectFiles(clickedValue) {
    const checks = Array.from(document.querySelectorAll("#file-body .file-check"));
    const iC = checks.findIndex((c) => c.value === clickedValue);
    if (iC < 0) return;
    const iA = checks.findIndex((c) => c.value === fileAnchor);
    if (iA < 0) { checks[iC].checked = true; fileAnchor = clickedValue; return; }
    const lo = Math.min(iA, iC), hi = Math.max(iA, iC);
    checks.forEach((c, i) => { c.checked = (i >= lo && i <= hi); });
    fileAnchor = clickedValue;
  }
  function fullPath(name) {
    if (name.startsWith("/")) return name;
    return (filePath.replace(/\/$/, "") + "/" + name);
  }
  function dirOf(p) {
    const t = (p || "/").replace(/\/$/, "");
    const i = t.lastIndexOf("/");
    return i <= 0 ? "/" : t.slice(0, i);
  }
  // 目录路径归一化（去尾部斜杠，空则视为根），用于判断两次列目录请求是否同一目录。
  function normDir(s) { const t = (s || "/").replace(/\/+$/, ""); return t || "/"; }
  function sameDir(a, b) { return normDir(a) === normDir(b); }
  function gotoPath(force) {
    // 防呆：传输中切目录/刷新会与后端的目录刷新事件交错，导致列表跳变；
    // 内部调用（如设备初始化）可传 force=true 绕过。
    if (!force && guardActive()) {
      if (els.filePath) els.filePath.value = filePath;   // 回退用户刚改的路径
      pushStatus("warn", "⚠ 文件传输进行中，暂不能切换目录 / 刷新；请等待完成或取消传输。");
      return;
    }
    if (els.fileRefresh) markBtnBusy(els.fileRefresh, true);
    const p = callApi(api.file_list(fileSerial, els.filePath.value.trim() || "/"));
    Promise.resolve(p).then(() => { if (els.fileRefresh) markBtnBusy(els.fileRefresh, false); });
  }
  function onFileView(p) {
    p = p || {};
    modalLocalPath = p.local || null;
    if (modalLocalPath) { els.modalTitle.textContent = "已拉取到本地：" + modalLocalPath; }
    else { els.modalTitle.textContent = "查看：" + (p.path || ""); }
    els.modalBody.textContent = p.text || (p.note || "（空）");
    // 只有「已拉取到本地」的大文件才给「查看」按钮：小文件内容已在弹窗里
    els.modalOpenLocal.hidden = !modalLocalPath;
    els.modal.classList.remove("hidden");
  }
  /* ===== 上传队列（进度展示 + 失败重试 / 免重选）=========================
     设计要点：
       · 每个上传任务一个 task_id，贯穿「提交 → 进度 → 完成/失败 → 重试」，
         后端 file_upload 事件带同一个 id，前端据此更新对应那一项；
       · 原始 File 对象缓存在 uploadTasks[task_id].file —— 失败重试时直接复用，
         用户不必重新去文件夹里挑一遍（大文件重新选很烦）；
       · 队列是纯前端状态，刷新页面即清空，不落盘、不占后端资源。
  */
  const uploadTasks = Object.create(null);   // task_id -> {id,name,size,serial,dir,remote,file,status,percent,error}
  let uploadSeq = 0;
  let uploadBusy = 0;                        // 在途提交数（读取 + 后端调用），驱动「上传」按钮转圈
  function newUploadTaskId() {
    uploadSeq += 1;
    return "u" + Date.now().toString(36) + "_" + uploadSeq;
  }
  function uploadBegin() {
    if (uploadBusy++ === 0 && els.fileUploadBtn) markBtnBusy(els.fileUploadBtn, true);
  }
  function uploadEnd() {
    if (uploadBusy > 0 && --uploadBusy === 0 && els.fileUploadBtn) {
      markBtnBusy(els.fileUploadBtn, false);
    }
  }
  /* 拖拽上传串行闸门：一次拖入几十上百个文件时，若对每个文件立刻起 submitUpload，
     会同时存在 N 个 FileReader 与 N 个 1~5MB base64 过桥调用，WebView2 的 JS/桥
     线程和内存被打满，表现为整个程序卡死。这里把待提交任务排队，同一时刻只允许
     一条分片通道在途；入队前不逐个 renderUploadQueue，避免 O(N²) 全量 DOM 重建
     在 drop 回调里同步阻塞主线程。 */
  const UPLOAD_MAX_ACTIVE = 1;
  const uploadPending = [];
  let uploadActive = 0;
  function queueUploadTask(task) {
    task.status = "queued";
    task.percent = 0;
    uploadPending.push(task);
  }
  function pumpUploadQueue() {
    while (uploadActive < UPLOAD_MAX_ACTIVE && uploadPending.length) {
      const task = uploadPending.shift();
      if (!task || !uploadTasks[task.id]) continue;
      if (task.status === "cancelled" || task.status === "removed") continue;
      uploadActive += 1;
      Promise.resolve(submitUpload(task)).catch(() => {}).finally(() => {
        uploadActive -= 1;
        pumpUploadQueue();
      });
    }
  }
  /* 失败既要落到队列项（可重试），也要发一条状态栏/toast：历史行为约定是
     「上传失败一定说的出来」，只进队列容易被顶栏跑马灯没看到的用户漏掉。 */
  function failUpload(id, why, toast) {
    setUploadTask(id, { status: "failed", error: why });
    pushStatus("err", toast || ("⚠ 上传失败：" + why));
  }

  function renderUploadQueue() {
    if (!els.uploadQueue) return;
    // 展示顺序：按选择先后倒序，后选择的排最上面。用入队时分配的 order
    // （单调递增）而不是毫秒时间戳——一次多选 / 拖拽多个文件时 Date.now()
    // 常落在同一毫秒，按时间戳排序会分不出先后，甚至打乱整批顺序。
    const tasks = Object.values(uploadTasks)
      .sort((a, b) => (b.order || 0) - (a.order || 0));
    if (!tasks.length) {
      els.uploadQueue.hidden = true;
      if (els.uploadQueueList) els.uploadQueueList.textContent = "";
      return;
    }
    els.uploadQueue.hidden = false;
    const active = tasks.filter((t) => t.status === "uploading" || t.status === "reading"
      || t.status === "queued").length;
    if (els.uploadQueueCount) {
      els.uploadQueueCount.textContent = "（" + tasks.length + " 项" + (active ? " · " + active + " 进行中" : "") + "）";
    }
    if (!els.uploadQueueList) return;
    const frag = document.createDocumentFragment();
    tasks.forEach((t) => {
      const row = document.createElement("div");
      row.className = "upload-item upload-" + t.status;
      row.dataset.task = t.id;

      const isDown = t.kind === "down";
      const arrow = isDown ? "⬇" : "⬆";
      const glyph = t.status === "done" ? "✓"
        : t.status === "failed" ? "✗"
        : t.status === "cancelled" ? "⊘"
        : (t.status === "reading" || t.status === "queued") ? "…" : arrow;
      // 状态徽标：颜色由 .upload-item.upload-* 决定，图形只表达方向/结果。
      const badge = document.createElement("span");
      badge.className = "upload-badge";
      badge.setAttribute("aria-hidden", "true");
      badge.textContent = glyph;
      row.appendChild(badge);

      const name = document.createElement("span");
      name.className = "upload-name";
      name.textContent = t.name;
      name.title = t.remote || t.name;
      row.appendChild(name);

      const meta = document.createElement("span");
      meta.className = "upload-meta dim";
      const rawPct = typeof t.percent === "number" ? t.percent : 0;
      // 「满」只属于真正完成态：adb 常在 done 事件之前先报一个 100%（收尾补的
      // 100，见 file_service 的上传进度回调）。若照单全收，传输中就会出现
      // 「传输中… + 满格进度条」，让人误以为已经传完或卡住。传输中一律封顶 99%；
      // 从没收到过实际进度（0）就保持空槽。只有 done 事件才真正铺满。
      const pct = t.status === "done" ? 100 : Math.max(0, Math.min(99, rawPct));
      // 传输中却一直没有新百分比：切成不确定态（见 touchUploadStale）
      const inFlight = (t.status === "uploading" || t.status === "reading"
        || t.status === "queued" || t.status === "downloading");
      const stale = (t.status === "uploading" || t.status === "downloading") && !!t.stale;
      if (stale) row.classList.add("upload-stale");
      meta.textContent = (t.status === "queued") ? "排队中"
        : (t.status === "reading") ? "读取中"
        : (t.status === "done") ? "完成"
        : (t.status === "failed") ? "失败"
        : (t.status === "cancelled") ? "已取消"
        : stale ? (pct > 0 ? pct + "% · 传输中…" : "传输中…") : pct + "%";
      row.appendChild(meta);

      const bar = document.createElement("span");
      bar.className = "upload-bar";
      const fill = document.createElement("i");
      // 进度条长度只认真实进度：done 才铺满；传输中（含 stale 不确定态）一律用
      // 最后收到的百分比，从没收到过就是 0% 空槽 —— 绝不因为「没有百分比」就
      // 铺满，否则把「还在传、只是没上报」误读成「快传完了」。
      fill.style.width = (t.status === "done" ? 100
        : (t.status === "failed" || t.status === "reading"
           || t.status === "queued" || t.status === "cancelled") ? 0 : pct) + "%";
      bar.appendChild(fill);
      row.appendChild(bar);

      if (t.error) {
        const why = document.createElement("span");
        why.className = "upload-err";
        why.textContent = t.error;
        row.appendChild(why);
      }

      const actions = document.createElement("span");
      actions.className = "upload-actions";
      if (t.status === "failed" || t.status === "done") {
        const retry = document.createElement("button");
        retry.className = "btn tiny";
        retry.type = "button";
        retry.dataset.uact = "retry";
        retry.dataset.task = t.id;
        retry.textContent = "重试";
        retry.title = t.file ? "用已缓存的文件重新上传（无需重选）" : "重新上传";
        actions.appendChild(retry);
      }
      // 进行中的任务给「取消」：终止后端 adb 进程并清理半成品（见 file_transfer_cancel）。
      if (inFlight) {
        const cancel = document.createElement("button");
        cancel.className = "btn tiny";
        cancel.type = "button";
        cancel.dataset.uact = "cancel";
        cancel.dataset.task = t.id;
        cancel.textContent = "取消";
        cancel.title = "终止本次传输并清理未完成的文件";
        actions.appendChild(cancel);
      }
      const remove = document.createElement("button");
      remove.className = "btn tiny";
      remove.type = "button";
      remove.dataset.uact = "remove";
      remove.dataset.task = t.id;
      remove.textContent = "移除";
      remove.title = "从队列中移除这一项";
      actions.appendChild(remove);
      row.appendChild(actions);
      frag.appendChild(row);
    });
    els.uploadQueueList.textContent = "";
    els.uploadQueueList.appendChild(frag);
    applyTransferGuard();   // 传输中锁定关键操作，见下方防呆
  }

  /* 是否有正在进行的传输（上传/下载）。取消按钮据此判定。 */
  function isTransferring() {
    return Object.values(uploadTasks).some((t) =>
      t.status === "uploading" || t.status === "reading"
      || t.status === "downloading");
  }

  /* 防呆延迟：小文件常常零点几秒就传完，若一入队就锁按钮，用户点完下载立刻想
     切目录会被莫名挡一下。只有传输持续超过这个时长（才算「大文件长时间传输」）
     才真正激活锁定。 */
  const GUARD_DELAY_MS = 1500;
  let guardTimer = null;
  function guardActive() {
    const now = Date.now();
    return Object.values(uploadTasks).some((t) =>
      (t.status === "uploading" || t.status === "reading" || t.status === "downloading")
      && (now - (t.startedAt || now)) >= GUARD_DELAY_MS);
  }

  /* 防呆：传输持续中锁定会干扰的操作（切目录/刷新/新建/删除/批量下载/上传
     按钮），避免误操作打断 adb 传输。只置灰 + 提示，不改数据；传输结束/取消后
     由 renderUploadQueue 调本函数自动解锁。查看其它页签不受影响。 */
  const GUARD_BTN_IDS = ["file-up", "file-refresh", "file-mkdir", "file-touch",
                         "file-batch-dl", "file-batch-del", "file-upload-btn"];
  function applyTransferGuard() {
    const busy = guardActive();
    // 有传输但还没到阈值：安排一次延时复核（无进度事件的大文件也能按时锁上）。
    if (!busy && isTransferring()) {
      if (!guardTimer) {
        guardTimer = setTimeout(() => { guardTimer = null; applyTransferGuard(); },
                                GUARD_DELAY_MS);
      }
    } else if (guardTimer) {
      clearTimeout(guardTimer); guardTimer = null;
    }
    GUARD_BTN_IDS.forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.classList.toggle("transfer-locked", busy);
      // 只锁非队列自身的按钮；还原时不能覆盖 batch 按钮「未选中」的 disabled 态
      if (busy) {
        if (el.dataset.guardPrevDisabled === undefined) {
          el.dataset.guardPrevDisabled = el.disabled ? "1" : "0";
        }
        el.disabled = true;
        el.title = "文件传输进行中，请等待完成或取消后再操作";
      } else if (el.dataset.guardPrevDisabled !== undefined) {
        el.disabled = el.dataset.guardPrevDisabled === "1";
        delete el.dataset.guardPrevDisabled;
        if (el.title === "文件传输进行中，请等待完成或取消后再操作") el.title = "";
      }
    });
    if (els.filePath) els.filePath.readOnly = busy;
  }

  /* 进度回调合并渲染：adb push 每秒可推数十个百分比事件，批量拖入上百文件时
     若每次都全量重建整个队列 DOM，主线程会被反复的 createElement / 布局占满。
     把同一帧内的多次状态更新合并成一次 renderUploadQueue，视觉无差异、CPU 大降。 */
  let uploadRenderQueued = false;
  function scheduleUploadQueueRender() {
    if (uploadRenderQueued) return;
    uploadRenderQueued = true;
    // 用宏任务而非 requestAnimationFrame：jsdom 在 window.close() 后仍会跑残留的
    // rAF 回调并访问已销毁的 document，导致测试进程崩溃；setTimeout 同样能合并
    // 同一轮内的多次进度更新，且在回调里校验 DOM 仍挂着即可安全跳过。
    setTimeout(() => {
      uploadRenderQueued = false;
      if (els.uploadQueue && els.uploadQueue.ownerDocument) renderUploadQueue();
    }, 0);
  }

  function setUploadTask(id, patch) {
    const t = uploadTasks[id];
    if (!t) return;
    const statusChanged = !!(patch && patch.status && patch.status !== t.status);
    Object.assign(t, patch);
    const inFlight = (t.status === "reading" || t.status === "uploading"
      || t.status === "downloading");
    if (inFlight && !t.startedAt) t.startedAt = Date.now();
    // 每次有新进度就重置"多久没动静"的计时；收尾时清掉。
    if (t.status === "uploading" || t.status === "downloading") touchUploadStale(id);
    else clearUploadStale(t);
    // 状态切换（排队→读取中→传输中→完成）立即刷新；高频百分比更新合并到下一轮，
    // 既保住既有同步状态约定，也避免 adb 每报一个百分点就全量重建队列 DOM。
    if (statusChanged) renderUploadQueue();
    else scheduleUploadQueueRender();
  }

  /* push 阶段 adb 不一定打印百分比（部分 platform-tools 版本只在结束时给一句
     「1 file pushed」，中间一个 `[ NN%]` 都没有）。这时进度条会钉在 0% 一动不动，
     看起来跟卡死没区别。超过 UPLOAD_STALE_MS 没有新进度就切到「传输中…」的
     不确定态条纹，让用户至少知道还在传。 */
  const UPLOAD_STALE_MS = 1500;
  function clearUploadStale(t) {
    if (!t) return;
    if (t.staleTimer) { clearTimeout(t.staleTimer); t.staleTimer = null; }
    t.stale = false;
  }
  /* 队列容量上限：done/failed/cancelled 不自动回收，加上 renderUploadQueue
     每次进度都全量重建 DOM，长期不点「清除已完成」或批量拖文件时，队列对象
     与 DOM 节点无上限累积、O(N²) 抖动。这里在每次新建任务前淘汰最旧的已结束
     项（在途的 reading/uploading/downloading 一律保留），并把上限封到常量，
     至少留一批历史供「失败重试/免重选」，超出部分静默丢弃最旧的。
     同时释放 task.file（原始 File 可能很大）与 staleTimer，避免内存滞留。 */
  const UPLOAD_QUEUE_MAX = 200;
  function trimUploadQueue() {
    const ids = Object.keys(uploadTasks);
    if (ids.length <= UPLOAD_QUEUE_MAX) return;
    const settled = ids.filter((id) => {
      const s = uploadTasks[id].status;
      return s === "done" || s === "failed" || s === "cancelled";
    });
    const overflow = ids.length - UPLOAD_QUEUE_MAX;
    if (settled.length < overflow) return;  // 在途项占满：不动，避免误删正在传的
    settled.sort((a, b) => (uploadTasks[a].startedAt || 0) - (uploadTasks[b].startedAt || 0));
    for (let i = 0; i < overflow; i++) {
      const t = uploadTasks[settled[i]];
      clearUploadStale(t);
      t.file = null;
      delete uploadTasks[settled[i]];
    }
  }
  function touchUploadStale(id) {
    const t = uploadTasks[id];
    if (!t) return;
    if (t.staleTimer) clearTimeout(t.staleTimer);
    t.stale = false;
    t.staleTimer = setTimeout(() => {
      const cur = uploadTasks[id];
      if (!cur || (cur.status !== "uploading" && cur.status !== "downloading")) return;
      cur.staleTimer = null;
      cur.stale = true;
      renderUploadQueue();
    }, UPLOAD_STALE_MS);
  }

  /* 上传完成自动刷新当前目录：后端虽然有 0.4s 合并刷新，但 ADB 重启窗口、
     目录切换竞态或尾斜杠路径都可能让它静默跳过。前端收到 done 事件后再补一次
     尾部去抖刷新（350ms 合并同批多个文件，只发一次 file_list），保证「只要有
     上传完成，列表就取到最新设备文件」。只在上传目标目录仍是当前浏览目录、
     且设备未切换时刷新，不打断用户已经切走的浏览。 */
  let autoFileRefreshTimer = null;
  function scheduleAutoFileRefresh(task) {
    if (!task) return;
    if (task.serial && fileSerial && task.serial !== fileSerial) return;
    const dir = task.dir || (task.remote
      ? (task.remote.replace(/\/[^/]*$/, "") || "/") : "");
    if (dir && filePath && !sameDir(dir, filePath)) return;
    if (autoFileRefreshTimer) clearTimeout(autoFileRefreshTimer);
    autoFileRefreshTimer = setTimeout(() => {
      autoFileRefreshTimer = null;
      if (!fileSerial) return;
      if (dir && filePath && !sameDir(dir, filePath)) return;
      Promise.resolve(callApi(api.file_list(fileSerial, filePath))).catch(() => {});
    }, 350);
  }

  /* 后端 file_upload 事件：按 task_id 更新对应项，不认识的直接忽略（可能是别的
     会话残留 / 已被用户移除的项）。 */
  function onFileUploadEvent(p) {
    const id = p.task_id;
    if (!id || !uploadTasks[id]) return;
    if (p.status === "uploading") {
      let pct = p.percent || 0;
      // 分片上传项：前 UPLOAD_STAGING_PCT 是「分片送进后端临时文件」的进度，
      // push 的真实百分比从它后面接着走。不做这个映射的话，真正开始推时进度条
      // 会从接近 100% 掉回 0%，看起来像重头再来。
      if (uploadTasks[id].chunked) {
        pct = UPLOAD_STAGING_PCT +
          Math.round(pct * (100 - UPLOAD_STAGING_PCT) / 100);
      }
      setUploadTask(id, { status: "uploading", percent: pct });
    } else if (p.status === "done") {
      setUploadTask(id, { status: "done", percent: 100, error: "" });
      scheduleAutoFileRefresh(uploadTasks[id]);
    } else if (p.status === "cancelled") {
      setUploadTask(id, { status: "cancelled", error: "" });
    } else if (p.status === "failed") {
      setUploadTask(id, { status: "failed", error: p.error || "上传失败" });
      pushStatus("err", "⚠ 上传失败 " + (uploadTasks[id].name || "") + "：" + (p.error || "上传失败"));
    }
  }

  /* 后端 file_download 事件：与上传共用同一队列，按 kind=down 渲染。 */
  function onFileDownloadEvent(p) {
    const id = p.task_id;
    if (!id || !uploadTasks[id]) return;
    if (p.status === "downloading") {
      setUploadTask(id, { status: "downloading", percent: p.percent || 0 });
    } else if (p.status === "done") {
      setUploadTask(id, { status: "done", percent: 100, error: "", local: p.local || "" });
      maybeAutoOpen("download", 400);
    } else if (p.status === "cancelled") {
      setUploadTask(id, { status: "cancelled", error: "" });
    } else if (p.status === "failed") {
      setUploadTask(id, { status: "failed", error: p.error || "下载失败" });
      pushStatus("err", "⚠ 下载失败 " + (uploadTasks[id].name || "") + "：" + (p.error || "下载失败"));
    }
  }

  /* 浏览器上传通道的分片大小。浏览器只给 File 对象、没有本地路径，字节必须经
     js_api 桥送到后端；整串 base64 一次过桥的代价与文件大小成正比 —— 140MB 的
     APK 那一趟是 1.9 亿字符的 JSON，实测 54.5 秒，期间 WebView 的 JS 线程被
     独占：点顶部 tab 完全没反应，还会踩爆 callApi 的 15s 超时。切成 4MB 一片
     逐片读、逐片送，每片只占用十几毫秒，界面全程可交互（后端把分片追加进
     %TEMP% 的中转文件，最后一片到齐再 adb push）。实测 4MB 一片的 base64 有
     5.6MB，批量拖入时 WebView2 桥的序列化/内存压力仍会顶住窗口；压到 1MB 后
     每片仅 ~1.4MB，配合串行上传队列可保证拖动大量文件时界面始终可响应。 */
  const UPLOAD_CHUNK_SIZE = 1 * 1024 * 1024;
  /* 分片过桥占进度条的前 30%，剩下的留给真正的 adb push（后端推来的百分比按
     30%~100% 映射，见 onFileUploadEvent）。 */
  const UPLOAD_STAGING_PCT = 30;

  /* 读一片文件的 base64（去掉 dataURL 前缀）。空串表示没读到内容。 */
  function readChunkBase64(file, start, end) {
    return new Promise((resolve, reject) => {
      let blob;
      try {
        blob = file.slice(start, end);
      } catch (e) {
        reject((e && e.message) || String(e));
        return;
      }
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || "").split(",").pop() || "");
      reader.onerror = () => reject((reader.error && reader.error.message) || "读取失败");
      try {
        reader.readAsDataURL(blob);
      } catch (e) {
        reject((e && e.message) || String(e));
      }
    });
  }

  /* 本机回环二进制通道：前端把 File.slice() 得到的 Blob 直接 POST 到后端的
     127.0.0.1 随机端口，不经过 base64 与 pywebview JSON 桥。回环带宽是 JSON 桥的
     几十倍，且完全不占 WebView2 的 JS/桥线程；后端落盘与 adb push 仍与 base64
     通道共用同一套逻辑（_accept_upload_part）。 */
  const UPLOAD_BINARY_CHUNK_SIZE = 2 * 1024 * 1024;
  let uploadEndpointCache = null;
  let uploadEndpointPromise = null;
  function ensureUploadEndpoint() {
    if (uploadEndpointCache && uploadEndpointCache.url && uploadEndpointCache.token) {
      return Promise.resolve(uploadEndpointCache);
    }
    if (!uploadEndpointPromise) {
      const a = liveApi();
      uploadEndpointPromise = (a && typeof a.file_upload_endpoint === "function"
        ? callApi(a.file_upload_endpoint(), 0) : Promise.resolve(null))
        .then((ep) => {
          uploadEndpointCache = (ep && ep.url && ep.token) ? ep : null;
          return uploadEndpointCache;
        })
        .catch(() => {
          uploadEndpointCache = null;
          uploadEndpointPromise = null;   // 允许下次上传重试，不永久锁死回退态
          return null;
        });
    }
    return uploadEndpointPromise;
  }

  /* 送一片二进制；返回 null 表示通道不可用（须整任务回退到 base64 通道），
     返回对象则与 file_upload_chunk 的契约一致（next / done / ok=false）。 */
  async function sendBinaryChunk(task, serial, remote, index, total, ep) {
    if (typeof fetch !== "function" || !ep || !ep.url || !task.file) return null;
    const blob = task.file.slice(index * UPLOAD_BINARY_CHUNK_SIZE,
                                 (index + 1) * UPLOAD_BINARY_CHUNK_SIZE);
    const res = await fetch(ep.url + "/upload?token=" + encodeURIComponent(ep.token), {
      method: "POST",
      mode: "cors",
      cache: "no-store",
      headers: {
        "X-ADC-Serial": serial,
        "X-ADC-Name": task.name,
        "X-ADC-Remote": remote,
        "X-ADC-Task": task.id,
        "X-ADC-Index": String(index),
        "X-ADC-Total": String(total),
      },
      body: blob,
    });
    let payload = null;
    try { payload = await res.json(); } catch (_) {}
    if (!res.ok) {
      // 服务明确拒收（token/体积/序号问题）：按后端给出的原因失败，不盲目回退
      // 重写同一个 part 文件（否则追加写会把同一片写两遍）。
      return payload || { ok: false, reason: "HTTP " + res.status };
    }
    return payload || { ok: false, reason: "上传响应为空" };
  }

  /* 真正把一个已缓存的 File 提交上去。首次上传与「重试」共用这一条路径，
     保证两者的进度/事件行为完全一致。 */
  async function submitUpload(task) {
    // 重试时使用任务创建时快照的设备/目录；读全局 fileSerial/filePath 会在
    // 用户失败后切换设备/目录时把文件静默传到新的目标。
    const serial = task.serial || fileSerial;
    const dir = task.dir || filePath;
    if (!serial) {
      failUpload(task.id, "未选中设备");
      return;
    }
    uploadBegin();
    try {
      // 目标设备与目录在提交这一刻快照：分片读取是异步的，读完时用户可能已切设备/目录。
      const remote = (dir.replace(/\/$/, "") + "/" + task.name);
      const size = (task.file && task.file.size) || task.size || 0;
      // 先同步置「读取中」：取回环端点是一次 await，放到它之后会让批量提交后的
      // 首帧仍显示「排队中」，与既有队列状态约定不符。
      setUploadTask(task.id, {
        status: "reading", percent: 0, serial, dir, remote, error: "", chunked: true,
      });
      const ep = await ensureUploadEndpoint();
      // 两条通道的分片边界不同，切换时必须从第 0 片重来（idx=0 会截断重建 part），
      // 绝不能把两种切法混进同一个中转文件。
      let binary = !!(ep && typeof fetch === "function");
      let chunkSize = binary ? UPLOAD_BINARY_CHUNK_SIZE : UPLOAD_CHUNK_SIZE;
      let total = Math.max(1, Math.ceil(size / chunkSize));
      let fallbackUsed = false;
      for (let i = 0; i < total; i += 1) {
        // 用户已经点了取消：不再继续送分片（后端也已记下取消标记）。
        if (uploadTasks[task.id] && uploadTasks[task.id].status === "cancelled") return;
        let r;
        if (binary) {
          try {
            r = await sendBinaryChunk(task, serial, remote, i, total, ep);
          } catch (_) {
            r = null;   // fetch 被策略拦下 / 连接中断 → 回退 base64
          }
          if (r === null && !fallbackUsed) {
            fallbackUsed = true;
            binary = false;
            chunkSize = UPLOAD_CHUNK_SIZE;
            total = Math.max(1, Math.ceil(size / chunkSize));
            i = -1;     // for 循环末尾 +1 → 从第 0 片重传
            continue;
          }
          if (r === null) {
            failUpload(task.id, "调用后端失败");
            return;
          }
        } else {
          let b64 = "";
          try {
            b64 = await readChunkBase64(task.file, i * chunkSize,
                                        (i + 1) * chunkSize);
          } catch (e) {
            const why = (e && e.message) || String(e);
            failUpload(task.id, why, "⚠ 无法读取 " + task.name + "：" + why);
            return;
          }
          if (!b64) {
            failUpload(task.id, "读到的内容为空（文件被占用或已删除）",
                       "⚠ 上传失败 " + task.name + "：读到的内容为空（文件被占用或已删除）");
            return;
          }
          // 超时传 0（不限时）：分片虽小，但设备慢 / 磁盘忙时也可能超过 15s；
          // 真卡死由后端的空闲超时兜底（会推 failed 事件）。
          r = await callApi(
            liveApi().file_upload_chunk(serial, task.name, remote, task.id, i, total, b64), 0);
          if (r === null) {
            failUpload(task.id, "调用后端失败");
            return;
          }
        }
        if (r && r.ok === false) {
          if (r.reason === "cancelled") {
            setUploadTask(task.id, { status: "cancelled", error: "" });
            return;
          }
          failUpload(task.id, r.reason || "上传失败");
          return;
        }
        // 分片请求期间用户点了取消：不要用 uploading 覆盖已取消状态，也
        // 不要再继续送下一片（后端取消标记同时已置位）。取消操作与在途
        // 回调的竞态曾导致进度条从「已取消」弹回上传中并继续 push。
        if (uploadTasks[task.id] && uploadTasks[task.id].status === "cancelled") return;
        setUploadTask(task.id, {
          status: "uploading",
          percent: Math.round((i + 1) / total * UPLOAD_STAGING_PCT),
        });
      }
      // 最后一片到齐后由后端 push；成功/失败由 file_upload 事件最终定稿
      // （uploading→done/failed），这里不抢先标 done。
    } finally {
      uploadEnd();   // 分片全部送出（或中途失败）后收掉「上传」按钮转圈
    }
  }

  /* 拖拽 / 降级选择走的是同一条通道：浏览器只给 File 对象、没有本地路径，必须把
     整个文件转成 base64 经 js_api 桥送到后端。这条通道对大文件不可靠 —— 实测几百
     MB 的包读出来是空的（"读到的内容为空"），而「上传」按钮走原生对话框、后端按
     本地路径直接 push 才稳（见 pickUploadFiles）。于是分两档：
       * DROP_BIG_FILE_WARN（8MB）以上：还能传，状态栏提醒改用「上传」更快；
       * DROP_MAX_FILE_SIZE（200MB）以上：直接拦下，不走 FileReader、不调后端，用
         高优先级弹窗明确告知 + 给出操作建议，避免入队后走注定失败的过桥路径。 */
  const DROP_BIG_FILE_WARN = 8 * 1024 * 1024;
  /* 上限取 200MB：覆盖常见的一百多 MB 的 APK/安装包并留余量。这不是 js_api 的
     硬限制（这里 callApi 传的 timeout=0，不限时），真正的卡点是浏览器把大文件
     拼成 base64 data URL 的内存/长度天花板 —— 实测 414MB 读出来是空的。再大就
     只能走「上传」按钮的本地路径通道，由后端直接 adb push。 */
  const DROP_MAX_FILE_SIZE = 200 * 1024 * 1024;

  /* 上传一批文件：拖拽与（老后端的）文件选择共用本函数。每一项立即入队并展示进度。
     超大文件在这里被拦截并弹窗引导，而不是入队后走注定失败的 base64 过桥。 */
  function uploadFiles(files) {
    if (!files || !files.length) return;
    if (!fileSerial) { pushStatus("warn", "⚠ 请先在左侧勾选一台设备（文件上传需要目标设备）"); return; }
    const all = Array.from(files);
    // 大文件拦截：拖拽 / 浏览器选择这条通道过不去，直接拦下并弹窗引导改用「上传」。
    // 注意只拦真正的超限文件，小文件（含 8~50MB 的"较大"档）行为完全不变。
    const tooBig = all.filter((f) => (f.size || 0) > DROP_MAX_FILE_SIZE);
    if (tooBig.length) {
      const names = tooBig.slice(0, 6).map((f) =>
        (f.name || "未命名") + "（" + fmtSize(f.size) + "）").join("、")
        + (tooBig.length > 6 ? " 等 " + tooBig.length + " 个" : "");
      showAlert({
        title: "⚠ 大文件不支持拖拽上传",
        items: [
          { level: "err", text: "已跳过 " + tooBig.length + " 个大文件：" + names +
            "。拖拽 / 选择上传要把整个文件转成文本经程序内部通道传输，超过 " +
            fmtSize(DROP_MAX_FILE_SIZE) + " 会失败（读到的内容为空 / 长时间无响应）。" },
          { level: "info", text: "操作建议：点右侧的「上传」按钮，在弹出的系统文件对话框里选择这些文件。" +
            "该方式由程序按本地路径直接读取并推送，稳定支持大文件。" },
        ],
      });
      // 留痕：即便用户没看弹窗，状态信息里也查得到"为什么没传上去"
      pushStatus("warn", "⚠ 已跳过 " + tooBig.length + " 个大文件的拖拽上传，请改用「上传」按钮选择文件");
    }
    const accepted = all.filter((f) => (f.size || 0) <= DROP_MAX_FILE_SIZE);
    let n = 0;
    let big = 0;
    accepted.forEach((f) => {
      trimUploadQueue();
      const id = newUploadTaskId();
      uploadTasks[id] = {
        id, name: f.name || "未命名", size: f.size || 0, file: f,
        serial: fileSerial, dir: filePath, startedAt: Date.now(),
        order: uploadSeq, status: "reading", percent: 0, error: "", localPath: "",
      };
      queueUploadTask(uploadTasks[id]);
      if ((f.size || 0) >= DROP_BIG_FILE_WARN) big++;
      n++;
    });
    // 整批只重建一次队列 DOM，再启动串行上传闸门。
    renderUploadQueue();
    pumpUploadQueue();
    if (n) {
      pushStatus("info", "⬆ 已提交上传 " + n + " 个文件" +
        (big ? "（其中 " + big + " 个较大，改用「上传」按钮走本地路径直传更快）" : ""));
    }
  }

  /* 「上传」按钮：走原生文件对话框，后端只拿路径、自己读文件再 push。
     这是大文件唯一靠谱的路径 —— `<input type=file>` 只给 File 对象，只能把整个
     文件编码成 base64 过 js_api 桥，几百 MB 光序列化就几十秒；桥被独占期间
     callApi 会 15s 超时、take_events 也拿不到进度事件（进度条 0% 直接跳 100%）。
     老后端 / 测试环境没有这个接口时，退回原来的浏览器文件选择。 */
  async function pickUploadFiles() {
    if (!fileSerial) { pushStatus("warn", "⚠ 请先在左侧勾选一台设备（文件上传需要目标设备）"); return; }
    if (!api || typeof api.file_upload_pick !== "function") {
      if (els.fileUpload) els.fileUpload.click();
      return;
    }
    const dir = filePath;
    // 不限时：对话框要等用户挑文件，完全可能超过默认的 15s
    let r = null;
    uploadBegin();
    try {
      r = await callApi(api.file_upload_pick(fileSerial, dir), 0);
    } finally {
      uploadEnd();
    }
    if (!r) return;                     // callApi 已经提示过原因
    if (!r.ok) {
      if (r.reason && r.reason !== "cancelled") {
        pushStatus("err", "⚠ 上传失败：" + r.reason);
      }
      return;
    }
    const items = r.items || [];
    items.forEach((it) => {
      trimUploadQueue();
      uploadTasks[it.task_id] = {
        id: it.task_id, name: it.name || "未命名", size: it.size || 0,
        file: null, localPath: it.path || "",
        serial: fileSerial, dir, remote: it.remote, startedAt: Date.now(),
        order: ++uploadSeq,
        status: "uploading", percent: 0, error: "", stale: false, staleTimer: null,
      };
      touchUploadStale(it.task_id);
    });
    renderUploadQueue();
    if (items.length) {
      pushStatus("info", "⬆ 已提交上传 " + items.length + " 个文件到 " + dir);
    }
    // 队列项必须先建好再启动：几 KB 的小文件可能在一帧内就 push 完，done 事件
    // 若比队列项先到会被丢掉，那一项就永远停在 0% 上（看起来像卡死）。
    items.forEach((it) => submitUploadByPath(uploadTasks[it.task_id]));
  }

  /* 让后端按本地路径 push 一项：首次提交与「重试」共用这一条路径，
     两者的进度 / 事件行为因此完全一致。 */
  async function submitUploadByPath(t) {
    if (!t) return;
    if (!t.serial) { failUpload(t.id, "未选中设备"); return; }
    uploadBegin();
    try {
      setUploadTask(t.id, { status: "uploading", percent: 0, error: "" });
      // 不限时：一个几百 MB 的文件在本机压完再推上去可能远超 15s，默认超时只会
      // 制造「界面报失败、后端还在传」的假失败。真卡死由后端空闲超时兜底。
      const r = await callApi(
        api.file_upload_path(t.serial, t.localPath, t.remote, t.id), 0);
      if (r === null) failUpload(t.id, "调用后端失败");
      else if (!r.ok) failUpload(t.id, r.reason || "上传失败");
    } finally {
      uploadEnd();
    }
  }

  /* 下载一个文件：入统一队列（kind=down），带 task_id 走可取消/带进度的通道。
     返回 task_id 供调用方按需等待；下载完成/取消由 file_download 事件定稿。 */
  function startDownload(remote, name, dir) {
    if (!fileSerial) { pushStatus("warn", "⚠ 请先勾选设备后再下载"); return ""; }
    trimUploadQueue();
    uploadSeq += 1;
    const id = "d" + Date.now().toString(36) + "_" + uploadSeq;
    uploadTasks[id] = {
      id, kind: "down", name: name || (remote || "").split("/").pop() || "下载",
      size: 0, serial: fileSerial, remote: remote, dir: dir || "",
      startedAt: Date.now(), order: uploadSeq,
      status: "downloading", percent: 0, error: "", stale: false, staleTimer: null,
    };
    renderUploadQueue();
    touchUploadStale(id);
    callApi(api.file_download(fileSerial, remote, dir || null, id), 0);
    return id;
  }

  /* 下载项「重试」：按原 remote / 保存目录再下一次。 */
  function submitDownload(t) {
    if (!t || !t.serial) { if (t) failUpload(t.id, "未选中设备"); return; }
    setUploadTask(t.id, { status: "downloading", percent: 0, error: "" });
    touchUploadStale(t.id);
    callApi(api.file_download(t.serial, t.remote, t.dir || null, t.id), 0);
  }

  /* 上传队列项的「重试 / 取消 / 移除」：委托在 #upload-queue-list 上一次绑定。 */
  function bindUploadQueueEvents() {
    const list = els.uploadQueueList;
    if (list) {
      list.addEventListener("click", (ev) => {
        const btn = ev.target && ev.target.closest ? ev.target.closest("[data-uact]") : null;
        if (!btn) return;
        const id = btn.dataset.task;
        const t = uploadTasks[id];
        if (!t) return;
        if (btn.dataset.uact === "retry") {
          // 下载项按原路径重下；上传路径直传项让后端按原路径重推；拖拽项复用 File。
          if (t.kind === "down") submitDownload(t);
          else if (t.localPath) submitUploadByPath(t);
          else { queueUploadTask(t); renderUploadQueue(); pumpUploadQueue(); }
        } else if (btn.dataset.uact === "cancel") {
          // 真取消：让后端杀掉 adb 进程并清理半成品；界面立即标记已取消，
          // 不等后端事件（后端 cancelled 事件到达时也只是幂等更新）。
          setUploadTask(id, { status: "cancelled", error: "" });
          callApi(api.file_transfer_cancel(id));
        } else if (btn.dataset.uact === "remove") {
          clearUploadStale(t);
          delete uploadTasks[id];
          renderUploadQueue();
        }
      });
    }
    if (els.uploadQueueClear) {
      els.uploadQueueClear.addEventListener("click", () => {
        Object.keys(uploadTasks).forEach((id) => {
          const s = uploadTasks[id].status;
          if (s === "done" || s === "failed" || s === "cancelled") {
            clearUploadStale(uploadTasks[id]);
            delete uploadTasks[id];
          }
        });
        renderUploadQueue();
      });
    }
  }
  function fmtSize(n) {
    if (!n && n !== 0) return "";
    if (n < 1024) return n + " B";
    const u = ["KB", "MB", "GB", "TB"];
    let x = n / 1024;
    for (const unit of u) { if (x < 1024) return (x >= 10 ? x.toFixed(0) : x.toFixed(1)) + " " + unit; x /= 1024; }
    return x.toFixed(0) + " TB";
  }

  /* ---------------- 关于 ---------------- */
  /* ---------------- adb 多路径下拉（关于页） ----------------
     数据源是后端 adb_path_list 返回的 paths:[{path, exists}] + active；
     boot 阶段先用 settings 里的 adb_dirs / adb_dir 同步渲染一次，避免等桥接往返。 */
  let adbActivePath = "";      // 当前真正生效的 adb 路径（失败时下拉要还原到它）

  // 从后端拉权威候选列表并刷新下拉 + 关于页 adb 版本行。
  function refreshAdbPaths() {
    return callApi(api.adb_path_list()).then((res) => {
      if (!res || !res.ok) return;
      adbActivePath = res.active || "";
      renderAdbPathSelect((res.paths || []).map((x) => x.path), adbActivePath);
      if (res.adb) {
        els.aboutAdb.textContent = res.adb.ok
          ? (res.adb.version || res.adb.path || "adb") : "adb 未就绪（未在 PATH 中找到）";
      }
    });
  }

  function parseAdbDirsPref(raw, active) {
    let arr = raw;
    if (typeof raw === "string") {
      if (!raw.trim()) arr = [];
      else { try { arr = JSON.parse(raw); } catch (e) { arr = []; } }
    }
    if (!Array.isArray(arr)) arr = [];
    const out = [];
    const seen = new Set();
    const push = (p) => {
      if (typeof p !== "string") return;
      let d = p.trim();
      if (d.length >= 2 && d[0] === d[d.length - 1] && (d[0] === '"' || d[0] === "'")) {
        d = d.slice(1, -1).trim();
      }
      // adb.exe 全路径归到父目录，与后端 normalize_adb_dir 一致
      const parts = d.split(/[\\/]/);
      if (parts[parts.length - 1] && parts[parts.length - 1].toLowerCase() === "adb.exe" && parts.length > 1) {
        parts.pop(); d = parts.join("\\");
      }
      if (!d) return;
      const key = d.toLowerCase().replace(/\//g, "\\").replace(/\\+$/, "");
      if (seen.has(key)) return;
      seen.add(key);
      out.push(d);
    };
    if (typeof active === "string" && active) push(active);
    arr.forEach(push);
    return out;
  }

  function renderAdbPathSelect(paths, active) {
    const sel = els.aboutAdbSelect;
    if (!sel) return;
    const cur = sel.value;
    sel.innerHTML = "";
    const sys = document.createElement("option");
    sys.value = "";
    sys.textContent = "系统 PATH（自动查找）";
    sel.appendChild(sys);
    (paths || []).forEach((p) => {
      const o = document.createElement("option");
      o.value = p;
      o.textContent = p;
      sel.appendChild(o);
    });
    if (typeof active === "string" && active
        && Array.from(sel.options).some((o) => o.value === active)) {
      sel.value = active;
    } else {
      // 保留用户当前选中项（若仍在列表里），否则回落系统 PATH
      sel.value = (cur && Array.from(sel.options).some((o) => o.value === cur)) ? cur : "";
    }
    if (els.aboutAdbRemove) els.aboutAdbRemove.disabled = !sel.value;
  }

  /* ================= 元素审查（Appium Inspector 式） =================
     数据来自后端单次 ui_dump：一次取界面 hierarchy 树 + 当前截图。
     前端负责：树渲染 / 折叠 / 搜索过滤 / 点选联动截图框 / 属性与 XPath 复制 /
     自动刷新轮询。所有状态集中在 uiState，切设备 / 重采都会整体替换。 */
  const uiState = {
    serial: "",          // 当前审查的设备序列号
    flat: [],            // 深度优先扁平节点列表（含 order / bounds_list / xpath）
    byOrder: new Map(),  // order -> node
    selected: -1,        // 当前选中节点 order
    collapsed: new Set(),// 折叠的节点 order
    search: "",
    searchHits: [],      // 当前搜索命中的节点 order 列表（按树序遍历顺序）
    searchHitIdx: -1,    // 当前定位到第几个命中（-1=无）
    busy: false,
    timer: null,
    shotSeq: 0,          // 采集序号：丢弃迟到的旧结果
    capturedAt: 0,       // 最近一次采集完成时刻（毫秒），用于快照新鲜度提示
    captureSeq: 0,       // 后端采集版本序号
    stable: null,        // 树/图是否同一帧：true=静止对齐，false=界面变化中框可能偏移，null=未检测
    captureMs: 0,        // 本次采集耗时毫秒
    metaBase: "",        // 截图元信息基串（新鲜度相对时间追加在其后）
    overlayCap: "",      // 高亮框封顶提示（draw 时填，统一在此拼接避免相互覆盖）
    redrawBoxes: null,   // 截图框重绘入口（renderUiImage 的 draw 闭包；搜索/选中时复用）
    hitTest: null,       // 截图点击命中函数（renderUiImage 注入；点画面定位元素）
    freshTimer: null,    // 新鲜度刷新定时器
    renderedSigs: new Map(), // order -> 行内容签名（diff 增量更新用）
  };
  const UI_STALE_MS = 60000;   // 超过 60 秒视为快照过期
  // 自动刷新固定间隔（取消用户自选 2/3/5 秒）：uiautomator dump + 截图 + 稳定性
  // 二次 dump 在车机上常要 3~8 秒，太短会刚采完就立刻发起下一轮。现在采用
  // 「上一轮采集完成后才开始计时」的串行调度，实际节奏 = 采集耗时 + 10 秒。
  const UI_AUTO_INTERVAL_MS = 10000;
  const UI_TREE_FOLD_DEPTH = 3; // depth>=此值的子树默认折叠（大树性能）
  const UI_MAX_BOXES = 200;     // 同屏高亮框上限，超出只画前 N 个并提示
  const UI_MAX_BOUND = 100000;  // bounds 坐标合理上限（与后端 core.ui_dump.MAX_BOUND_COORD 对齐）；
                                // 超过它的畸形坐标不参与画布比例计算与绘制，防撑破预览

  /* 清空当前快照（树 / 属性 / 截图 / 元数据），让界面回到「尚未采集」。
     采集失败、结果不可用时必须调用：否则上一次的元素信息会残留在界面上，
     用户误以为那是本次采到的最新数据。与「换设备」的内联清理不同，这里不
     动设备下拉与 shotSeq（采集竞态由 captureUi 自己管理）。 */
  function clearUiSnapshot(emptyMsg) {
    uiState.flat = [];
    uiState.byOrder = new Map();
    uiState.selected = -1;
    uiState.collapsed = new Set();
    uiState.renderedSigs = new Map();
    uiState.searchHits = [];
    uiState.searchHitIdx = -1;
    uiState.capturedAt = 0;
    uiState.captureSeq = 0;
    uiState.metaBase = "";
    uiState.overlayCap = "";
    uiState.stable = null;
    uiState.captureMs = 0;
    uiState.redrawBoxes = null;
    uiState.hitTest = null;
    if (els.uiTree) {
      const e = document.createElement("div");
      e.className = "ui-empty";
      e.textContent = emptyMsg || "点「获取当前界面」开始审查";
      els.uiTree.replaceChildren(e);
    }
    if (els.uiProps) els.uiProps.hidden = true;
    if (els.uiPropGrid) els.uiPropGrid.replaceChildren();
    if (els.uiXpath) els.uiXpath.textContent = "";
    if (els.uiTreeCount) els.uiTreeCount.hidden = true;
    // 截图回到空态：撤 src（同时解绑 load/error，避免撤 src 触发的 error 重入），
    // 显示占位图。空态消息由调用方给（采集失败 vs 尚未采集）。
    if (els.uiScreenImg) {
      els.uiScreenImg.onerror = null;
      els.uiScreenImg.onload = null;
      els.uiScreenImg.dataset.ok = "";
      els.uiScreenImg.removeAttribute("src");
    }
    if (els.uiOverlay) els.uiOverlay.replaceChildren();
    if (els.uiScreenInner) {
      els.uiScreenInner.classList.add("ui-empty-mode");
      els.uiScreenInner.classList.remove("ui-unstable", "ui-stale");
    }
    if (els.uiScreenEmpty) {
      els.uiScreenEmpty.hidden = false;
      const sub = els.uiScreenEmpty.querySelector(".ui-empty-sub");
      if (sub) sub.textContent = emptyMsg || "点「获取当前界面」后，设备截图会显示在这里";
    }
    if (els.uiScreenMeta) els.uiScreenMeta.textContent = "";
  }

  function syncUiSerial() {
    if (!els.uiSerial) return;
    const usable = devices.filter((d) => d.ok);
    const cur = els.uiSerial.value;
    // 用 DOM 重建下拉（设备少，开销可忽略）；option 文本用序列号 + 型号
    els.uiSerial.innerHTML = "";
    if (!usable.length) {
      const o = document.createElement("option");
      o.value = ""; o.textContent = "（无已连接设备）";
      els.uiSerial.appendChild(o);
      return;
    }
    usable.forEach((d) => {
      const o = document.createElement("option");
      o.value = d.serial;
      o.textContent = d.serial + (d.model ? " · " + d.model : "");
      els.uiSerial.appendChild(o);
    });
    // 保留当前选择（若仍有效），否则跟随第一个受控设备
    const first = firstChecked() || (usable[0] && usable[0].serial) || "";
    const keep = cur && usable.some((d) => d.serial === cur) ? cur : first;
    if (keep && Array.from(els.uiSerial.options).some((o) => o.value === keep)) {
      els.uiSerial.value = keep;
    }
  }

  function uiSetStatus(text, kind) {
    if (!els.uiStatus) return;
    els.uiStatus.textContent = text;
    els.uiStatus.classList.toggle("err", kind === "err");
    els.uiStatus.classList.toggle("ok", kind === "ok");
    els.uiStatus.classList.toggle("warn", kind === "warn");
  }

  /* 采集：调用后端 ui_dump，成功后刷新树 / 图 / 属性。
     opts.full=true（手动采 / 换设备）→ 整体重建并重置选中/折叠；
     自动刷新走 diff：按 order 复用行 DOM，保留滚动位置 / 折叠 / 选中，避免闪烁。 */
  async function captureUi(opts) {
    if (uiState.busy) return;
    if (!els.uiSerial || !els.uiSerial.value) {
      uiSetStatus("请先连接并选择设备", "warn");
      return;
    }
    const full = !!(opts && opts.full);
    // diff 前记下树的滚动位置，重绘后还原——自动刷新时视觉不跳动。
    const scrollTop = els.uiTree ? els.uiTree.scrollTop : 0;
    const serial = els.uiSerial.value;
    const seq = ++uiState.shotSeq;
    uiState.busy = true;
    if (els.uiCapture) els.uiCapture.disabled = true;
    uiSetStatus("正在采集…", "warn");
    const res = await callApi(api.ui_dump(serial, true), 0);
    if (seq !== uiState.shotSeq) return;   // 已有更新的采集，丢弃旧结果
    uiState.busy = false;
    if (els.uiCapture) els.uiCapture.disabled = false;
    if (!res || !res.ok) {
      const why = res && res.error ? res.error : "采集失败";
      // 采集失败必须清空上一次的快照：否则左侧树 / 属性面板 / 截图还是上次的，
      // 用户会把它当成「这次采到的最新界面」（用户实测报「残留上次元素信息」）。
      // 让界面与「采集失败」状态一致——没有新的可用数据，就不要展示旧数据。
      clearUiSnapshot("采集失败，请重新获取当前界面");
      uiSetStatus("采集失败：" + why, "err");
      pushStatus("err", "⚠ 元素审查失败：" + why);
      return;
    }
    uiState.serial = serial;
    uiState.flat = Array.isArray(res.flat) ? res.flat : [];
    uiState.byOrder = new Map();
    // 后端字段名带连字符（resource-id / content-desc），JS 点号访问不到；
    // 补一份下划线别名供渲染/过滤用，原字段保留给属性面板展示。
    uiState.flat.forEach((n) => {
      n.resource_id = n["resource-id"] || "";
      n.content_desc = n["content-desc"] || "";
      uiState.byOrder.set(n.order, n);
    });
    if (full) {
      uiState.selected = -1;
      // 大树性能：深层子树默认折叠，避免一次铺开几百行；浅层仍默认展开便于快速浏览
      uiState.collapsed = new Set();
      if (uiState.flat.length > 40) {
        // 折叠「深层子树的入口」：某节点的子节点已达深层阈值就默认折叠它。
        // 这样无论深层节点是叶子还是有后代，首屏都不会一次铺开几百行。
        uiState.flat.forEach((n) => {
          const par = n.parent;
          if ((Number(n.depth) || 0) >= UI_TREE_FOLD_DEPTH && par >= 0) {
            uiState.collapsed.add(par);
          }
        });
      }
    } else {
      // diff：选中/折叠仅保留仍然存在的 order，界面换届后失效项自动淘汰。
      if (!uiState.byOrder.has(uiState.selected)) uiState.selected = -1;
      const valid = new Set();
      uiState.collapsed.forEach((ord) => { if (uiState.byOrder.has(ord)) valid.add(ord); });
      uiState.collapsed = valid;
    }
    // 快照新鲜度：记下后端采集完成的时刻（后端 time.time() 为秒），无该字段时退化为本地时间
    uiState.capturedAt = typeof res.captured_at === "number" ? res.captured_at * 1000 : Date.now();
    uiState.captureSeq = res.capture_seq || 0;
    // 对齐质量：后端二次 dump 比对界面指纹得出；老版本无该字段时记 null（不提示）
    uiState.stable = typeof res.stable === "boolean" ? res.stable : null;
    uiState.captureMs = typeof res.capture_ms === "number" ? res.capture_ms : 0;
    uiState.overlayCap = "";
    renderUiTree({ diff: !full });
    if (!full && els.uiTree) els.uiTree.scrollTop = scrollTop;
    renderUiImage(res);
    const n = res.count || uiState.flat.length;
    let msg = "✓ 已采集 " + n + " 个元素";
    if (res.partial) msg += "（截图失败，仅树可用）";
    uiSetStatus(msg, res.partial ? "warn" : "ok");
    if (els.uiProps) els.uiProps.hidden = true;
    // 重采后搜索词仍在：保留原命中位置重算，自动刷新时不会丢失定位
    if (uiState.search.trim()) {
      const keepIdx = uiState.searchHitIdx;
      refreshUiSearchHits();
      if (uiState.searchHits.length) {
        uiState.searchHitIdx = Math.min(Math.max(keepIdx, 0), uiState.searchHits.length - 1);
        renderUiSearchCount();
        focusUiHit(uiState.searchHitIdx);
      } else {
        renderUiSearchCount();
      }
    }
  }

  /* 快照新鲜度：采集时刻距今越久，树/图越可能与当前界面不符。
     超过 UI_STALE_MS 就在截图元信息上追加「已过期」并给画面加灰化类，
     提示重新采集；不自动重采（避免把用户的设备界面频繁打断）。 */
  function renderUiFreshness() {
    if (!els.uiScreenMeta) return;
    const at = uiState.capturedAt;
    if (!at) {
      els.uiScreenMeta.textContent = (uiState.metaBase || "") + (uiState.overlayCap || "");
      return;
    }
    const ageSec = Math.max(0, Math.floor((Date.now() - at) / 1000));
    const stamp = new Date(at).toLocaleTimeString("zh-CN", { hour12: false });
    let text = uiState.metaBase + (uiState.overlayCap || "") + " · 采集于 " + stamp;
    const stale = ageSec >= UI_STALE_MS / 1000;
    if (stale) {
      const ago = ageSec >= 60 ? Math.floor(ageSec / 60) + " 分钟前" : ageSec + " 秒前";
      text += " · ⚠ 快照已过期（" + ago + "），建议重新采集";
    } else {
      text += " · " + (ageSec < 1 ? "刚刚" : ageSec + " 秒前");
    }
    els.uiScreenMeta.textContent = text;
    els.uiScreenMeta.classList.toggle("is-stale", stale);
    if (els.uiScreenInner) els.uiScreenInner.classList.toggle("ui-stale", stale);
  }

  /* 渲染截图 + 覆盖层。新交互（Inspector 式「点哪选哪」）：
     · 默认一个框都不画，画面干净不再被上百个半透明框遮挡；
     · 点截图任意位置 → 用 bounds 命中「面积最小 / 最深」的那个节点并选中；
     · 只在树或图里选中某元素后，才画那一个框（is-selected）。
     覆盖层 pointer-events:auto 才能接到点击；框本身 pointer-events:none，
     点击穿透给覆盖层做命中，不会被已画的框挡住内部子元素。 */
  /* 截图数据「有值但无效」（base64 损坏、截断、非 PNG）时浏览器会露出破图 +
     alt 文字，界面既不是占位图也不是可用截图。image error 时统一回退到空态：
     撤掉 src、显示占位图、给出明确提示，并作废依赖图片的框选/命中闭包。
     用 img.dataset.ok 守卫：撤 src 本身可能再触发一次 error，避免递归/误报。 */
  function uiImageFailed() {
    const img = els.uiScreenImg;
    if (!img) return;
    // 先解绑再撤 src：部分 WebView 撤掉坏图会再触发一次 error，不解绑会重入。
    img.onerror = null;
    img.onload = null;
    img.dataset.ok = "";
    img.removeAttribute("src");
    uiState.redrawBoxes = null;
    uiState.hitTest = null;
    if (els.uiOverlay) els.uiOverlay.innerHTML = "";
    els.uiScreenInner.classList.add("ui-empty-mode");
    els.uiScreenInner.classList.remove("ui-unstable");
    if (els.uiScreenEmpty) {
      els.uiScreenEmpty.hidden = false;
      const sub = els.uiScreenEmpty.querySelector(".ui-empty-sub");
      if (sub) sub.textContent = "截图数据无效，请重新采集";
    }
    if (els.uiScreenMeta) els.uiScreenMeta.textContent = "截图加载失败";
  }

  function renderUiImage(res) {
    if (!els.uiScreenImg || !els.uiOverlay || !els.uiScreenInner) return;
    const img = els.uiScreenImg;
    els.uiOverlay.innerHTML = "";
    uiState.hitTest = null;
    // 复位上一轮占位文案（失败回调可能改过），无图分支下面会再按需设置。
    if (els.uiScreenEmpty) {
      const sub = els.uiScreenEmpty.querySelector(".ui-empty-sub");
      if (sub) sub.textContent = "点「获取当前界面」后，设备截图会显示在这里";
    }
    if (!res.image) {
      uiState.redrawBoxes = null;
      img.onerror = null;
      img.onload = null;
      img.dataset.ok = "";
      img.removeAttribute("src");
      els.uiScreenInner.classList.add("ui-empty-mode");
      els.uiScreenInner.classList.remove("ui-unstable");
      if (els.uiScreenEmpty) els.uiScreenEmpty.hidden = false;
      if (els.uiScreenMeta) els.uiScreenMeta.textContent = res.image_error ? "截图失败" : "";
      return;
    }
    // 先标记本轮 src 为「待验证」，只有 onload 成功才置 ok；onerror 只处理
    // 当前这轮。onload/onerror 用属性赋值，重复采集时后写的回调覆盖前一个，
    // 不会让旧图的迟到事件误伤新图。
    img.dataset.ok = "";
    // onload 在下方与「重绘框」合并绑定（原 onload=draw 不能覆盖掉 ok 标记）。
    img.onerror = () => { if (img.dataset.ok !== "1") uiImageFailed(); };
    img.src = "data:image/png;base64," + res.image;
    els.uiScreenInner.classList.remove("ui-empty-mode");
    if (els.uiScreenEmpty) els.uiScreenEmpty.hidden = true;
    if (els.uiScreenMeta) {
      // 元信息不再报「N 框」（现在按需画），改报节点总数，避免误导。
      uiState.metaBase = (res.image_name || "截图") + " · " + uiState.flat.length + " 元素";
      if (uiState.captureMs > 0) {
        uiState.metaBase += " · 耗时 " + (uiState.captureMs / 1000).toFixed(1) + "s";
      }
      // 对齐质量：stable=false 表示截图夹在两次 dump 之间时界面在动，树与图不同帧，
      // 覆盖框可能错位——把「不准」明确显示出来，而不是假装对齐。
      if (uiState.stable === false) {
        uiState.metaBase += " · ⚠ 界面变化中，框可能偏移";
      }
      uiState.metaBase += " · 点画面定位元素";
    }
    els.uiScreenInner.classList.toggle("ui-unstable", uiState.stable === false);
    renderUiFreshness();
    // 画布尺寸：优先图片自然宽高；无解码环境（jsdom / 图未就绪）降级用 bounds 最大值。
    const canvasSize = () => {
      let w = img.naturalWidth || 0, h = img.naturalHeight || 0;
      if (!w || !h) {
        w = 1; h = 1;
        uiState.flat.forEach((n) => {
          const b = n.bounds_list;
          if (b && b.length === 4 && validUiBox(b)) {
            w = Math.max(w, b[2]); h = Math.max(h, b[3]);
          }
        });
      }
      return { w, h };
    };

    /* 图片内容在容器里的实际矩形（相对 uiScreenInner，单位 px）。
       图片 CSS 是 object-fit:contain + max-height，画面在盒内可能上下/左右留白，
       框定位与点击命中都必须按「内容矩形」换算，否则点出去会偏移。
       返回 w/h 为图片像素尺寸，bw/bh 为容器盒尺寸（jsdom 未布局时按 1:1 退化）。 */
    const imageRect = () => {
      const { w, h } = canvasSize();
      const rect = els.uiScreenInner.getBoundingClientRect();
      const bw = rect.width || w, bh = rect.height || h;
      const scale = Math.min(bw / w, bh / h);
      const cw = w * scale, ch = h * scale;
      return { x: (bw - cw) / 2, y: (bh - ch) / 2,
               cw, ch, bw, bh, w, h, left: rect.left || 0, top: rect.top || 0 };
    };

    // 点击命中：把点击坐标换算成图片像素，找包含该点且「面积最小、层级最深」的节点。
    // 面积最小 → 命中内部子元素而非外层容器；这正是「点得到内部元素」的关键。
    const hitTest = (e) => {
      const r = imageRect();
      const px = (e.clientX - r.left - r.x) / r.cw * r.w;
      const py = (e.clientY - r.top - r.y) / r.ch * r.h;
      let best = null, bestArea = Infinity, bestDepth = -1;
      uiState.flat.forEach((n) => {
        const b = n.bounds_list;
        if (!b || b.length !== 4 || !validUiBox(b)) return;
        if (px < b[0] || px > b[2] || py < b[1] || py > b[3]) return;
        const area = (b[2] - b[0]) * (b[3] - b[1]);
        const depth = Number(n.depth) || 0;
        if (area < bestArea || (area === bestArea && depth > bestDepth)) {
          best = n; bestArea = area; bestDepth = depth;
        }
      });
      return best;
    };
    uiState.hitTest = hitTest;

    // 只画当前选中的那一个框；搜索命中由树行高亮体现，导航时会逐个选中。
    const draw = () => {
      els.uiOverlay.innerHTML = "";   // 重绘前清空（始终最多一个框，避免累加）
      uiState.overlayCap = "";
      const node = uiState.byOrder.get(uiState.selected);
      if (node) {
        const b = node.bounds_list;
        if (b && b.length === 4 && validUiBox(b)) {
          const r = imageRect();
          const box = document.createElement("div");
          box.className = "ui-box is-selected";
          box.dataset.order = String(node.order);
          // 用内容矩形比例定位，避免 object-fit:contain 留白导致框与画面错位。
          box.style.left = ((r.x + b[0] / r.w * r.cw) / r.bw * 100) + "%";
          box.style.top = ((r.y + b[1] / r.h * r.ch) / r.bh * 100) + "%";
          box.style.width = ((b[2] - b[0]) / r.w * r.cw / r.bw * 100) + "%";
          box.style.height = ((b[3] - b[1]) / r.h * r.ch / r.bh * 100) + "%";
          const tag = document.createElement("span");
          tag.className = "ui-box-tag";
          tag.textContent = node.text || (node.resource_id || "").split("/").pop()
            || (node.class || "").split(".").pop() || ("#" + node.order);
          box.appendChild(tag);
          els.uiOverlay.appendChild(box);
        }
      }
      renderUiFreshness();
      // 暴露重绘入口：选中后调用，重画唯一的框（闭包持有 img 与尺寸降级逻辑）。
      uiState.redrawBoxes = draw;
    };
    // 加载成功时既标记图片有效（供 onerror 判断是否误伤），又重绘框。
    const onLoad = () => { img.dataset.ok = "1"; draw(); };
    if (img.complete) { img.dataset.ok = "1"; draw(); }
    else img.onload = onLoad;
    // 兜底：某些内核对 dataURL 不触发 load/complete（或解码失败），
    // 用微任务强制画一次，避免「树有了、框一个都不出现」。
    setTimeout(() => { if (!uiState.redrawBoxes) draw(); }, 0);
  }

  /* bounds 是否可画：尺寸为正、四坐标均在合理范围内（畸形值不画，防撑破画布比例）。 */
  function validUiBox(b) {
    return b && b.length === 4 && b[2] > b[0] && b[3] > b[1] &&
      b.every((v) => typeof v === "number" && isFinite(v) && Math.abs(v) <= UI_MAX_BOUND);
  }

  /* 元素树渲染：扁平行 + 按层级 paddingLeft 呈现树形缩进。
     历史 bug：旧版 build(node) 把每一行都 append 到 els.uiTree 根容器，
     .ui-node-children 的 paddingLeft 从没套到子节点上——所有节点左对齐，
     看不出层级。现在改成「一层平铺 + 每行的层级缩进」，并顺带支持 diff：
        · 手动采集 / 换设备 → opts.full=true，整体重建；
        · 自动刷新 → opts.diff=true，按 order 复用行 DOM，仅在内容/状态变化时更新，
          保留滚动位置与折叠/选中/搜索体验，不再「清空再灌满」造成闪烁。
     行结构固定为 caret + label(class/id/text) + badge，故更新时只改文案与 class。 */
  function nodeMatches(node, q) {
    if (!q) return true;
    const hay = [node.text, node.resource_id, node.class, node.content_desc,
                 node.package].join(" ").toLowerCase();
    return hay.indexOf(q) >= 0;
  }

  const UI_TREE_INDENT = 16; // 每层缩进像素（配合 .ui-node 的 ::before 竖线呈现树形）

  /* 构建父子映射 + 可见行序列（深度优先）。折叠节点不铺开其子树，
     大树性能关键：折叠时后代根本不进 DOM。返回 {rows, byOrder, childrenOf, hasParent}。 */
  function uiTreeLayout() {
    const byOrder = new Map(uiState.flat.map((n) => [n.order, n]));
    const childrenOf = new Map();
    // 父子关系用后端给的 parent 字段（稳定）——不再靠拆 xpath，
    // resource-id 里的斜杠（com.x:id/btn）会让 split('/') 拆错层级。
    // 兼容旧 payload（无 parent）：fallback 到 byOrder 推断（同批相邻为子）。
    const hasParent = uiState.flat.some((n) => typeof n.parent === "number");
    uiState.flat.forEach((n) => {
      const p = hasParent
        ? (n.parent >= 0 ? byOrder.get(n.parent) : null)
        : (n.order > 0 ? byOrder.get(n.order - 1) : null);
      if (p) {
        if (!childrenOf.has(p.order)) childrenOf.set(p.order, []);
        childrenOf.get(p.order).push(n);
      }
    });
    const roots = uiState.flat.filter((n) => {
      if (hasParent) return !(n.parent >= 0 && byOrder.has(n.parent));
      return n.order === 0;
    });
    const q = uiState.search.trim().toLowerCase();
    const rows = [];
    const walk = (node, level) => {
      const kids = childrenOf.get(node.order) || [];
      // 搜索时强制展开（否则深层匹配节点因折叠不在 DOM 里，搜了也看不见）
      const collapsed = !q && uiState.collapsed.has(node.order);
      rows.push({ node, level, kids: kids.length, collapsed,
                  matched: q ? nodeMatches(node, q) : false });
      if (kids.length && !collapsed) kids.forEach((k) => walk(k, level + 1));
    };
    roots.forEach((r) => walk(r, 0));
    return { rows, byOrder, childrenOf, hasParent };
  }

  /* 行内容签名：涵盖所有会改变 DOM 的字段。diff 时只重建签名变化的行。 */
  function uiRowSig(item) {
    const n = item.node;
    return [n.order, item.level, item.kids, item.collapsed ? 1 : 0,
      (n.class || "").split(".").pop(), n.resource_id || "", n.text || "",
      n.content_desc || "", n.clickable ? 1 : 0, item.matched ? 1 : 0].join("\u0001");
  }

  function buildUiTreeRow(item) {
    const n = item.node;
    const row = document.createElement("div");
    row.className = "ui-node";
    row.dataset.order = String(n.order);
    row.dataset.level = String(item.level);
    row.setAttribute("role", "treeitem");
    row.style.paddingLeft = (4 + item.level * UI_TREE_INDENT) + "px";
    const caret = document.createElement("span");
    caret.className = "ui-node-caret";
    caret.textContent = "▾";
    row.appendChild(caret);
    const label = document.createElement("span");
    label.className = "ui-node-label";
    const c = document.createElement("span");
    c.className = "ui-node-class";
    label.appendChild(c);
    const id = document.createElement("span");
    id.className = "ui-node-id";
    label.appendChild(id);
    const t = document.createElement("span");
    t.className = "ui-node-text";
    label.appendChild(t);
    row.appendChild(label);
    const badge = document.createElement("span");
    badge.className = "ui-node-badge";
    badge.textContent = "可点";
    row.appendChild(badge);
    updateUiTreeRow(row, item);
    return row;
  }

  /* 就地更新一行（diff 命中复用时用）：只改文案 / class / 缩进，不重建子元素。 */
  function updateUiTreeRow(row, item) {
    const n = item.node;
    row.dataset.level = String(item.level);
    row.style.paddingLeft = (4 + item.level * UI_TREE_INDENT) + "px";
    const caret = row.querySelector(".ui-node-caret");
    caret.className = "ui-node-caret" +
      (item.kids ? (item.collapsed ? " is-collapsed" : "") : " is-leaf");
    const cls = row.querySelector(".ui-node-class");
    cls.textContent = "<" + ((n.class || "node").split(".").pop()) + ">";
    const id = row.querySelector(".ui-node-id");
    id.textContent = n.resource_id ? " #" + (n.resource_id.split("/").pop() || n.resource_id) : "";
    const t = row.querySelector(".ui-node-text");
    if (n.text) {
      t.textContent = ' "' + (n.text.length > 24 ? n.text.slice(0, 24) + "…" : n.text) + '"';
    } else if (n.content_desc) {
      t.textContent = " @" + (n.content_desc.length > 20 ? n.content_desc.slice(0, 20) + "…" : n.content_desc);
    } else {
      t.textContent = "";
    }
    const badge = row.querySelector(".ui-node-badge");
    badge.style.display = n.clickable ? "" : "none";
    // 折叠切换事件通过委托在容器上统一处理（见 bindUiInspector），这里不再逐行绑定。
    row.classList.toggle("is-match", item.matched);
    row.classList.toggle("is-selected", uiState.selected === n.order);
  }

  function renderUiTree(opts) {
    if (!els.uiTree) return;
    opts = opts || {};
    const diff = !!opts.diff;
    // 节点计数徽标：大树时给个直观提示（这也是「何时会卡」的信号）
    if (els.uiTreeCount) {
      const cnt = uiState.flat.length;
      els.uiTreeCount.hidden = cnt === 0;
      els.uiTreeCount.textContent = cnt + " 节点";
      els.uiTreeCount.classList.toggle("is-large", cnt > 200);
      els.uiTreeCount.title = cnt > 200
        ? "节点较多：深层已默认折叠；可搜索 / 展开全部查看"
        : "当前界面识别到的元素数";
    }
    const { rows, byOrder } = uiTreeLayout();

    // 搜索过滤：只显示「匹配节点 + 其祖先」的行。
    const q = uiState.search.trim().toLowerCase();
    let keepOrders = null;
    if (q) {
      keepOrders = new Set();
      rows.filter((it) => it.matched).forEach((it) => {
        keepOrders.add(it.node.order);
      });
      // 祖先链也保留（匹配节点可见需要父节点作为路径）
      uiState.flat.forEach((n) => {
        if (!nodeMatches(n, q)) return;
        let cur = n;
        while (cur && cur.parent >= 0) {
          const p = byOrder.get(cur.parent);
          if (!p) break;
          keepOrders.add(p.order);
          cur = p;
        }
      });
    }

    // diff 模式：复用已有行 DOM，按序追加到 fragment 后一次性替换，
    // 保留节点身份（滚动位置 / 焦点 / 事件）不因重采丢失。
    const prevRows = diff
      ? new Map(Array.from(els.uiTree.querySelectorAll(".ui-node")).map((r) => [Number(r.dataset.order), r]))
      : new Map();
    const prevSigs = diff ? (uiState.renderedSigs || new Map()) : new Map();
    const frag = document.createDocumentFragment();
    const nextSigs = new Map();

    if (!rows.length) {
      const e = document.createElement("div");
      e.className = "ui-empty";
      e.textContent = "树为空（界面无可识别元素）";
      frag.appendChild(e);
    } else {
      rows.forEach((item) => {
        const ord = item.node.order;
        const sig = uiRowSig(item);
        nextSigs.set(ord, sig);
        let row = prevRows.get(ord);
        // 签名一致时连文案都不用改，直接复用（is-selected 可能由 selectUiNode 改过，
        // 但那也会同步进 renderedSigs 之外的类；这里再按当前状态校正一次）。
        if (row && prevSigs.get(ord) === sig) {
          row.classList.toggle("is-selected", uiState.selected === ord);
        } else {
          row = buildUiTreeRow(item);
        }
        row.classList.toggle("is-hidden", !!(keepOrders && !keepOrders.has(ord)));
        frag.appendChild(row);
      });
    }

    els.uiTree.replaceChildren(frag);
    uiState.renderedSigs = nextSigs;
  }

  /* 从截图命中节点后，向左树「反向联动」：Appium Inspector 式体验——点图上的
     控件，左侧树要能立刻看到选中的那一行。但命中节点可能因为两种原因在树里
     根本没有可见行，仅改 is-selected 用户什么也看不到：
       1) 它在默认折叠的深层子树里（大树 depth>=UI_TREE_FOLD_DEPTH 折叠）；
       2) 搜索过滤把它 is-hidden 了。
     这里先把祖先链全部展开、再在必要时清掉搜索过滤（点图定位优先于保留筛选），
     全程用 diff 重渲染保留其它节点状态。返回是否真的改动了树。 */
  function revealUiNodeInTree(order) {
    const node = uiState.byOrder.get(order);
    if (!node) return false;
    let changed = false;
    // 展开命中节点的所有祖先（parent 是稳定字段；兼容旧 payload 时按 order-1 推断）。
    const seen = new Set();
    let cur = node;
    while (cur) {
      const p = typeof cur.parent === "number"
        ? cur.parent
        : (cur.order > 0 ? cur.order - 1 : -1);
      if (p < 0 || seen.has(p)) break;
      seen.add(p);
      if (uiState.collapsed.has(p)) { uiState.collapsed.delete(p); changed = true; }
      cur = uiState.byOrder.get(p);
    }
    // 搜索态下被隐藏：清空过滤，让命中行现身（筛选是辅助，点图选中才是当前意图）。
    const q = uiState.search.trim().toLowerCase();
    if (q && !nodeMatches(node, q)) {
      uiState.search = "";
      if (els.uiSearch) els.uiSearch.value = "";
      uiState.searchHits = []; uiState.searchHitIdx = -1;
      renderUiSearchCount();
      changed = true;
    }
    if (changed) renderUiTree({ diff: true });
    return changed;
  }

  function selectUiNode(order, fromBox) {
    uiState.selected = order;
    const node = uiState.byOrder.get(order);
    // 从截图点选：先把命中节点在左树里「暴露」出来（展开祖先 / 清过滤），
    // 之后的「行高亮」才能落到真实可见的行上。
    if (fromBox) revealUiNodeInTree(order);
    // 属性面板
    if (node && els.uiProps) {
      els.uiProps.hidden = false;
      if (els.uiPropGrid) {
        els.uiPropGrid.innerHTML = "";
        const fields = ["class", "resource-id", "text", "content-desc", "package",
          "index", "bounds", "clickable", "checkable", "checked", "enabled",
          "focusable", "focused", "scrollable", "long-clickable", "password", "selected"];
        fields.forEach((k) => {
          const item = document.createElement("div");
          item.className = "ui-prop-item";
          const key = document.createElement("span");
          key.className = "ui-prop-key"; key.textContent = k;
          const val = document.createElement("span");
          val.className = "ui-prop-val";
          const propVal = String(node[k] == null ? "" : node[k]);
          val.textContent = propVal;
          // 点击复制：值存 dataset（渲染闭包不依赖事件绑定），title 给出操作提示。
          val.dataset.val = propVal;
          val.title = propVal ? "单击复制该项值，拖动可选中部分复制" : "";
          item.appendChild(key); item.appendChild(val);
          els.uiPropGrid.appendChild(item);
        });
      }
      // XPath 策略下拉：后端 node.xpaths=[{label,value}]，旧数据/无候选时退化为单条推荐
      const cands = Array.isArray(node.xpaths) && node.xpaths.length
        ? node.xpaths : [{ label: "推荐", value: node.xpath || "" }];
      if (els.uiXpathStrategy) {
        els.uiXpathStrategy.innerHTML = "";
        cands.forEach((c, i) => {
          const opt = document.createElement("option");
          opt.value = c.value || "";
          opt.textContent = c.label || ("策略" + (i + 1));
          els.uiXpathStrategy.appendChild(opt);
        });
        els.uiXpathStrategy.value = cands[0].value || "";
      }
      if (els.uiXpath) els.uiXpath.textContent = cands[0].value || "";
    }
    // 行高亮
    if (els.uiTree) {
      Array.from(els.uiTree.querySelectorAll(".ui-node")).forEach((row) => {
        row.classList.toggle("is-selected", Number(row.dataset.order) === order);
      });
    }
    // 重绘框：选中元素即便被封顶也强制画出并高亮（is-selected 由 draw 依据 uiState.selected 设置）。
    // 注意重绘会重建框 DOM，故滚动定位要放在重绘之后。
    if (uiState.redrawBoxes) uiState.redrawBoxes();
    // 从树点选时，把对应框滚动到可视（若有）
    if (!fromBox && els.uiScreen) {
      const box = els.uiOverlay && els.uiOverlay.querySelector('.ui-box[data-order="' + order + '"]');
      if (box && box.scrollIntoView) { try { box.scrollIntoView({ block: "nearest", inline: "nearest" }); } catch (e) {} }
    }
    // 从截图点选时，把左树对应行滚动到可视（联动的「另一半」）。
    // 放在最后：reveal 可能刚 diff 重建过行 DOM，这里按最新 DOM 取行。
    if (fromBox && els.uiTree) {
      const row = els.uiTree.querySelector('.ui-node[data-order="' + order + '"]');
      if (row) {
        row.classList.add("is-selected");
        if (row.scrollIntoView) { try { row.scrollIntoView({ block: "nearest" }); } catch (e) {} }
      }
    }
  }

  /* 搜索命中列表：按 flat（树序）收集所有命中的 order，用于「第 n/N 个」导航。 */
  function refreshUiSearchHits() {
    const q = uiState.search.trim().toLowerCase();
    if (!q) { uiState.searchHits = []; uiState.searchHitIdx = -1; return; }
    uiState.searchHits = uiState.flat.filter((n) => nodeMatches(n, q)).map((n) => n.order);
    uiState.searchHitIdx = uiState.searchHits.length ? 0 : -1;
  }

  function renderUiSearchCount() {
    if (!els.uiSearchCount) return;
    const total = uiState.searchHits.length;
    const show = total > 0;
    els.uiSearchCount.hidden = !show;
    if (els.uiSearchPrev) els.uiSearchPrev.hidden = !show;
    if (els.uiSearchNext) els.uiSearchNext.hidden = !show;
    if (show) {
      els.uiSearchCount.textContent = (uiState.searchHitIdx + 1) + "/" + total;
      els.uiSearchCount.title = "共 " + total + " 个匹配，回车跳下一个";
    }
  }

  /* 搜索输入变化：重算命中 → 重渲染树/框 → 定位到首个命中并滚动到可视。 */
  function applyUiSearch() {
    uiState.search = els.uiSearch ? (els.uiSearch.value || "") : "";
    refreshUiSearchHits();
    renderUiTree({ diff: true });
    if (uiState.redrawBoxes) uiState.redrawBoxes();
    renderUiSearchCount();
    if (uiState.searchHitIdx >= 0) focusUiHit(uiState.searchHitIdx);
  }

  /* 上/下一个命中：循环切换，选中并滚动定位。 */
  function navigateUiHits(delta) {
    const total = uiState.searchHits.length;
    if (!total) return;
    uiState.searchHitIdx = (uiState.searchHitIdx + delta + total) % total;
    focusUiHit(uiState.searchHitIdx);
    renderUiSearchCount();
  }

  /* 定位到第 idx 个命中：选中节点（连带属性面板 / 树行 / 框高亮），并把树行滚动到可视。 */
  function focusUiHit(idx) {
    const order = uiState.searchHits[idx];
    if (order == null) return;
    selectUiNode(order, false);
    if (els.uiTree) {
      const row = els.uiTree.querySelector('.ui-node[data-order="' + order + '"]');
      if (row && row.scrollIntoView) { try { row.scrollIntoView({ block: "nearest" }); } catch (e) {} }
    }
  }

  function copyUiText(text, okMsg) {
    if (!text) { pushStatus("warn", "⚠ 没有可复制的内容"); return; }
    copyToClipboard(text);
    if (okMsg) pushStatus("ok", okMsg);
  }

  function bindUiInspector() {
    if (els.uiCapture) els.uiCapture.addEventListener("click", () => captureUi({ full: true }));
    // 树行事件用委托：diff 增量更新会复用行 DOM，逐行绑定的闭包会读到旧节点；
    // 委托到容器上始终从 dataset.order 查最新节点，折叠/选中不会错位。
    if (els.uiTree) {
      els.uiTree.addEventListener("click", (e) => {
        const row = e.target.closest && e.target.closest(".ui-node");
        if (!row) return;
        const order = Number(row.dataset.order);
        const caret = e.target.closest && e.target.closest(".ui-node-caret");
        if (caret) {
          e.stopPropagation();
          if (uiState.search.trim()) return; // 搜索时强制展开，忽略折叠切换
          const hasKids = uiState.flat.some((n) => n.parent === order);
          if (!hasKids) return;
          if (uiState.collapsed.has(order)) uiState.collapsed.delete(order);
          else uiState.collapsed.add(order);
          renderUiTree({ diff: true });
          return;
        }
        selectUiNode(order, false);
      });
    }
    // 截图点击命中：点画面任意位置 → 命中面积最小的节点并选中（只画那一个框）。
    if (els.uiOverlay) {
      els.uiOverlay.addEventListener("click", (e) => {
        if (!uiState.hitTest) return;
        const node = uiState.hitTest(e);
        if (node) {
          e.stopPropagation();
          selectUiNode(node.order, true);
        }
      });
    }
    if (els.uiSerial) els.uiSerial.addEventListener("change", () => {
      // 换设备不自动采（避免误触发 adb），只清状态提示
      // 关键：让在途采集失效。ui_dump 是异步的（1~3s），采集 A 还没返回时
      // 切到 B，若不递增 shotSeq，A 返回时 seq===shotSeq 会通过检查、把 A 的
      // 树/图画到 B 上（张冠李戴）。递增后 A 的迟到结果被 captureUi 的
      // `seq !== shotSeq` 分支丢弃。同时重置 busy / 按钮：被丢弃的迟到结果
      // 直接 return、不会自己恢复按钮，若不在这里重置，采集会永久锁死在
      // 「正在采集」+ 按钮禁用状态。
      uiState.shotSeq++;
      uiState.busy = false;
      if (els.uiCapture) els.uiCapture.disabled = false;
      uiState.flat = []; uiState.byOrder = new Map(); uiState.selected = -1;
      uiState.capturedAt = 0; uiState.captureSeq = 0; uiState.metaBase = "";
      uiState.overlayCap = ""; uiState.stable = null; uiState.captureMs = 0;
      uiState.redrawBoxes = null;
      uiState.renderedSigs = new Map();
      uiState.search = ""; uiState.searchHits = []; uiState.searchHitIdx = -1;
      if (els.uiSearch) els.uiSearch.value = "";
      if (els.uiSearchCount) els.uiSearchCount.hidden = true;
      if (els.uiSearchPrev) els.uiSearchPrev.hidden = true;
      if (els.uiSearchNext) els.uiSearchNext.hidden = true;
      if (els.uiTree) els.uiTree.innerHTML = '<div class="ui-empty">设备已切换，点「获取当前界面」开始审查</div>';
      if (els.uiOverlay) els.uiOverlay.innerHTML = "";
      if (els.uiProps) els.uiProps.hidden = true;
      if (els.uiScreenMeta) {
        els.uiScreenMeta.textContent = "";
        els.uiScreenMeta.classList.remove("is-stale");
      }
      if (els.uiScreenInner) {
        els.uiScreenInner.classList.remove("ui-stale");
        els.uiScreenInner.classList.remove("ui-unstable");
      }
      uiSetStatus("已选设备，等待采集", "warn");
    });
    if (els.uiSearch) {
      els.uiSearch.addEventListener("input", () => applyUiSearch());
      // 回车循环下一个命中，Shift+回车上一个（Inspector 常见操作习惯）
      els.uiSearch.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        navigateUiHits(e.shiftKey ? -1 : 1);
      });
    }
    if (els.uiSearchPrev) els.uiSearchPrev.addEventListener("click", () => navigateUiHits(-1));
    if (els.uiSearchNext) els.uiSearchNext.addEventListener("click", () => navigateUiHits(1));
    if (els.uiFoldAll) els.uiFoldAll.addEventListener("click", () => {
      // 折叠所有「有子节点」的节点（叶子不进集合，避免无意义状态）
      uiState.collapsed = new Set(
        uiState.flat.filter((n) => (n.children && n.children.length) ||
          uiState.flat.some((c) => c.parent === n.order)).map((n) => n.order));
      els.uiSearch && (els.uiSearch.value = "");
      uiState.search = "";
      uiState.searchHits = []; uiState.searchHitIdx = -1;
      renderUiTree({ diff: true });
      if (uiState.redrawBoxes) uiState.redrawBoxes();
      renderUiSearchCount();
    });
    if (els.uiUnfoldAll) els.uiUnfoldAll.addEventListener("click", () => {
      uiState.collapsed = new Set();
      renderUiTree({ diff: true });
    });
    if (els.uiXpathStrategy) els.uiXpathStrategy.addEventListener("change", () => {
      // 切换定位策略：更新下方展示，复制按钮随即复制当前这条
      if (els.uiXpath) els.uiXpath.textContent = els.uiXpathStrategy.value || "";
    });
    if (els.uiCopyXpath) els.uiCopyXpath.addEventListener("click", () => {
      copyUiText(els.uiXpath && els.uiXpath.textContent, "✓ 已复制 XPath");
    });
    if (els.uiCopyAttrs) els.uiCopyAttrs.addEventListener("click", () => {
      const node = uiState.byOrder.get(uiState.selected);
      if (!node) { pushStatus("warn", "⚠ 请先选中一个元素"); return; }
      const fields = ["class", "resource-id", "text", "content-desc", "package",
        "index", "bounds", "clickable", "checkable", "checked", "enabled",
        "focusable", "focused", "scrollable", "long-clickable", "password", "selected"];
      copyUiText(fields.map((k) => k + "=" + String(node[k] == null ? "" : node[k])).join("\n"),
        "✓ 已复制元素属性");
    });
    // 属性项点击复制：事件委托到 grid（selectUiNode 每次重建 item，逐项绑定会失效）。
    // 复用 devinfo 的值复制函数——单击复制整值、拖选复制片段、带 just-copied 视觉反馈。
    if (els.uiPropGrid) els.uiPropGrid.addEventListener("mouseup", (e) => {
      const val = e.target && e.target.closest && e.target.closest(".ui-prop-val");
      if (!val) return;
      // 右键交给系统菜单，不抢
      if (e.button === 2) return;
      onDevInfoValueMouseUp(e, val, val.dataset.val || val.textContent || "");
    });
    if (els.uiAuto) els.uiAuto.addEventListener("change", syncUiAutoTimer);
    // 注意事项：首次进入该 tab 时拉一次（缓存到 dataset，避免重复往返）
    if (els.uiNotesBody) loadUiNotes();
  }

  function loadUiNotes() {
    if (!els.uiNotesBody || els.uiNotesBody.dataset.loaded === "1") return;
    // 没有内容就不展示：加载失败 / 清单为空时把整块「已知限制」收起并清空，
    // 不再显示「注意事项加载失败」这类占位文案（它本身就是一条冗余信息）。
    const hideNotes = () => {
      els.uiNotesBody.replaceChildren();
      if (els.uiNotes) els.uiNotes.hidden = true;
    };
    const p = api.ui_notes ? api.ui_notes() : Promise.resolve({ ok: false });
    callApi(p).then((res) => {
      if (!res || !res.ok || !Array.isArray(res.notes) || !res.notes.length) {
        hideNotes();
        return;
      }
      els.uiNotesBody.dataset.loaded = "1";
      els.uiNotesBody.replaceChildren();
      res.notes.forEach((n) => {
        const item = document.createElement("div");
        item.className = "ui-note-item" + (n.status === "done" ? " is-done" : "");
        const topic = document.createElement("div");
        topic.className = "ui-note-topic";
        if (n.status === "done") {
          const badge = document.createElement("span");
          badge.className = "ui-note-done"; badge.textContent = "已优化";
          topic.appendChild(badge);
        }
        topic.appendChild(document.createTextNode(n.topic || n.id));
        const detail = document.createElement("div");
        detail.className = "ui-note-detail"; detail.textContent = n.detail || "";
        item.appendChild(topic); item.appendChild(detail);
        if (n.status === "done" && n.done) {
          const done = document.createElement("div");
          done.className = "ui-note-done-text";
          const db = document.createElement("b"); db.textContent = "已实现：";
          done.appendChild(db);
          done.appendChild(document.createTextNode(n.done));
          item.appendChild(done);
        } else {
          const angle = document.createElement("div");
          angle.className = "ui-note-angle";
          const b = document.createElement("b"); b.textContent = "优化切入点：";
          angle.appendChild(b);
          angle.appendChild(document.createTextNode(n.angle || ""));
          item.appendChild(angle);
        }
        els.uiNotesBody.appendChild(item);
      });
      if (els.uiNotes) els.uiNotes.hidden = false;
    }).catch(hideNotes);
  }

  function stopUiAutoTimer() {
    if (uiState.timer) {
      clearTimeout(uiState.timer);
      clearInterval(uiState.timer);
      uiState.timer = null;
    }
  }

  /* 串行自动刷新：上一轮 captureUi 完全结束后才排下一轮（延时 UI_AUTO_INTERVAL_MS）。
     旧版 setInterval 固定 2/3 秒，慢设备上一轮还没结束下一轮就到点（或刚结束就
     立刻重采），界面一直卡在「正在采集…」。现在采集耗时 + 10 秒才是真实周期。 */
  function scheduleNextUiAuto(delayMs) {
    stopUiAutoTimer();
    if (!els.uiAuto || !els.uiAuto.checked) return;
    const wait = delayMs == null ? UI_AUTO_INTERVAL_MS : Math.max(0, Number(delayMs) || 0);
    uiState.timer = setTimeout(() => {
      uiState.timer = null;
      if (!els.uiAuto || !els.uiAuto.checked) return;
      // 只在工具页「元素审查」子 tab 可见时自动采，避免后台空转打设备
      if (toolActiveTab !== "ui") { scheduleNextUiAuto(); return; }
      if (uiState.busy) { scheduleNextUiAuto(2000); return; }  // 手动采集进行中，稍后再看
      Promise.resolve()
        .then(() => captureUi())
        .catch(() => {})
        .finally(() => scheduleNextUiAuto());
    }, wait);
  }

  function syncUiAutoTimer() {
    stopUiAutoTimer();
    // 新鲜度显示独立于自动采集：即便没开自动刷新，过期提示也要随时间推进更新（每 5 秒）
    if (uiState.freshTimer) { clearInterval(uiState.freshTimer); uiState.freshTimer = null; }
    uiState.freshTimer = setInterval(() => {
      if (toolActiveTab === "ui" && uiState.capturedAt) renderUiFreshness();
    }, 5000);
    if (els.uiAuto && els.uiAuto.checked) scheduleNextUiAuto();
  }

  let _runtimeLogInfoLoaded = false;
  async function loadRuntimeLogInfo() {
    if (_runtimeLogInfoLoaded || !els.aboutLogPath) return;
    // 与 probeMirror / probeScrcpy 同理：启动早期方法可能还没挂上，
    // 直接调用会留下 "runtime_log_info is not a function" 的未处理拒绝。
    // 此时不置 loaded，下次进入「关于」页会再试。
    const cur = liveApi();
    if (!cur || typeof cur.runtime_log_info !== "function") return;
    _runtimeLogInfoLoaded = true;
    const res = await callApi(cur.runtime_log_info());
    if (res && res.ok) {
      // 展示「今天记了多少条」+ 悬停看当天文件完整路径；用户真正要发回的是
      // 磁盘上的文件（程序崩了内存缓冲就没了），所以路径必须能看到。
      els.aboutLogPath.textContent = res.file
        ? `日志文件 · 今日 ${res.count} 条`
        : `程序内存 · 本次运行 ${res.count} 条`;
      els.aboutLogPath.title = res.file
        ? `${res.file}\n（按天分文件，保留最近 ${res.keep || 7} 个）`
        : "运行日志（未启用文件日志）";
      logDirPath = (res && res.dir) || "";
    } else {
      els.aboutLogPath.textContent = "程序内存";
    }
  }

  function onAbout(p) {
    if (p && p.version) els.aboutVer.textContent = p.version;
    if (p && p.adb) els.aboutAdb.textContent = p.adb;
    if (p && p.commands) els.aboutCmd.textContent = p.commands.length;
    if (p && p.warnings) els.aboutWarn.textContent = p.warnings.join("\n");
    const online = devices.filter((d) => d.ok).length;
    els.aboutDev.textContent = online + " / " + devices.length;
  }

  /* ---------------- 版本更新 ----------------
     后端每 12 小时自动查一次（见 backend/controller.py 的 _update_loop），查到新版
     推一条 update 事件，这里负责弹窗。三条「不打扰」规则：
       · 自动检查失败（断网 / 限流）不弹 —— 用户没问，别把网络问题当报错砸给他；
       · 点过「跳过此版本」的，后端已把事件标成 silenced，这里不再弹；
       · 「稍后」只关窗不记忆 —— 下次启动仍会提醒一次，那是真该提醒的。 */
  let updateChecking = false;
  let updateShown = null;          // 弹窗当前展示的结果（下载 / 跳过要用它的 version）
  // 收到过「实时结果」后，启动回填就不再覆盖关于页文字。
  // 真实竞态：booted 与 update 事件可能在同一批轮询里到达——onBooted 里的
  // loadUpdateInfo() 是异步的，它的响应会比同批事件更晚落地，于是把刚显示的
  // 「有新版本 2026.1103.1200」盖回「尚未检查」。回填天生是旧数据，不该赢。
  let updateEventSeen = false;

  function setUpdateChecking(on) {
    updateChecking = !!on;
    if (els.aboutUpdateCheck) {
      els.aboutUpdateCheck.disabled = updateChecking;
      markBtnBusy(els.aboutUpdateCheck, updateChecking);
      els.aboutUpdateCheck.textContent = updateChecking ? "检查中…" : "检查";
    }
  }

  /* 关于页那一行只放「结论」，细节进 title（悬停可看全文）。 */
  function setUpdateStateText(res) {
    const b = els.aboutUpdateState;
    if (!b) return;
    b.classList.remove("err", "ok", "dim");
    if (!res) {
      b.textContent = "尚未检查";
      b.title = "程序启动 8 秒后会自动查一次；也可点右侧「检查」立即查";
      b.classList.add("dim");
      return;
    }
    if (res.status === "update") {
      b.textContent = "有新版本 " + (res.version || "");
      b.title = "当前 " + (res.current || "") + " → " + (res.version || "")
        + "；点「检查」可再看说明与下载入口";
    } else if (res.status === "latest") {
      b.textContent = "已是最新（" + (res.current || "") + "）";
      b.title = "";
    } else if (res.status === "ahead") {
      b.textContent = "开发版（" + (res.current || "") + "）";
      b.title = "本机版本比发布版新：" + (res.version || "");
    } else {
      const msg = res.error || "检查失败";
      b.textContent = msg.length > 46 ? msg.slice(0, 46) + "…" : msg;
      b.title = msg;
      b.classList.add("err");
    }
  }

  /* 「跳过此版本」的恢复出口：关于页更新行出现一颗小按钮（已跳过 vX · 恢复），
     点了调 update_unskip 把该版本从屏蔽名单放出。skipped 为空串时藏起。
     之前后端 update_unskip 已就绪但前端没有任何入口 —— 用户误点「跳过此版本」
     后只能手改 config.json，等于不可逆。 */
  function renderUpdateSkipped(version) {
    const b = els.aboutUpdateSkipped;
    if (!b) return;
    const v = (typeof version === "string") ? version.trim() : "";
    if (!v) { b.hidden = true; return; }
    b.hidden = false;
    b.textContent = "已跳过 " + v + " · 恢复";
    b.title = "「跳过此版本」后该版本不再自动弹窗；点此恢复提示";
  }

  /* 拉一次版本信息（只读，不发网络请求）：回填开关与「上次检查结果」。 */
  async function loadUpdateInfo() {
    const info = await callApi(api.update_info());
    if (!info || info.ok === false) return;
    if (els.aboutUpdateAuto && typeof info.enabled === "boolean") {
      els.aboutUpdateAuto.checked = info.enabled;
    }
    setUpdateChecking(!!info.checking);
    // 已有实时结果就不回填（回填是上次会话的旧数据，会盖掉刚到的结果）
    if (!updateEventSeen) setUpdateStateText(info.last || null);
    renderUpdateSkipped(info.skipped || "");
  }

  async function checkUpdateManual() {
    if (updateChecking) return;
    setUpdateChecking(true);         // 乐观禁用：后端广播回来之前先给出反馈
    if (els.aboutUpdateState) {
      els.aboutUpdateState.classList.remove("dim", "err", "ok");
      els.aboutUpdateState.textContent = "正在检查…";
      els.aboutUpdateState.title = "";
    }
    const res = await callApi(api.update_check(true));
    // 被拒（正在查 / 正在退出）时不擅自复位：真正的收尾由 update_state 广播负责，
    // 这里复位会和后台线程抢同一个按钮状态。
    if (!res || res.ok === false) {
      if (!res || res.reason !== "busy") setUpdateChecking(false);
    }
  }

  function fmtMB(n) {
    n = Number(n) || 0;
    return n > 0 ? (n / 1048576).toFixed(1) + " MB" : "";
  }

  function showUpdateModal(res) {
    if (!els.updateModal) return;
    updateShown = res || null;
    const cur = (res && res.current) || (els.aboutVer && els.aboutVer.textContent) || "";
    if (els.updateTitle) {
      els.updateTitle.textContent = res && res.version
        ? "发现新版本 " + res.version : "发现新版本";
    }
    if (els.updateCurrent) els.updateCurrent.textContent = cur || "—";
    if (els.updateLatest) els.updateLatest.textContent = (res && res.version) || "—";
    if (els.updateSize) {
      els.updateSize.textContent = fmtMB(res && res.asset && res.asset.size);
    }
    if (els.updateNotes) {
      const notes = (res && res.notes) || "";
      els.updateNotes.textContent = notes
        || "（这个版本没有填写更新说明，可在下载页查看提交记录。）";
    }
    // 没有下载地址时不能给一个「点了没反应」的按钮
    if (els.updateDownload) els.updateDownload.disabled = !(res && res.url);
    els.updateModal.classList.remove("hidden");
  }

  function hideUpdateModal() {
    if (els.updateModal) els.updateModal.classList.add("hidden");
  }

  function onUpdateResult(p) {
    p = p || {};
    updateEventSeen = true;
    setUpdateStateText(p);
    if (p.status === "update" && !p.silenced) showUpdateModal(p);
  }

  /* ---------------- 可拖动分隔条 ----------------
     左右拖动改变左侧面板宽度（设备栏 / 指令台）。钳制在
     [min, 可用宽 - 右侧保留] 之间，防止把面板拖没或压垮右侧；
     双击分隔条重置为默认宽度。拖动中用 pointer capture 保证
     指针移出窗口仍能跟手，松手即收。

     「可用宽」必须取**真实可见**的布局容器（.tab-area / .main-row）而不是
     左面板自己的父元素：父元素（.cmd-layout）可能已经被超宽的左面板撑得
     比可视区还宽，拿它的宽度做钳制等于「越拖越宽」—— 右侧「指令输出」
     被顶出屏幕外（用户实报「横向拖动时右侧内容被挤出屏幕」。
     此外窗口缩放时要把已拖出的内联宽度**重新钳制**（动态适配）：否则从
     大窗口缩回小窗口后，左面板仍握着旧宽度，右侧照样被顶出屏幕。 */
  const _splitters = [];        // [{panel, min, reserve}] 供 resize 重钳
  function splitterAvailWidth(panel) {
    const area = panel.closest(".tab-area") || panel.closest(".main-row")
      || panel.parentElement;
    return area ? area.getBoundingClientRect().width : 0;
  }
  // 窗口缩放后重钳内联宽度：只缩不增（用户拖宽的需求不被缩放覆盖）
  function reclampSplitters() {
    for (const s of _splitters) {
      const w = parseFloat(s.panel.style.width);
      if (!isFinite(w)) continue;            // 没拖过（走 CSS 默认宽度）
      const avail = splitterAvailWidth(s.panel);
      const maxW = Math.max(s.min, avail - s.reserve);
      s.panel.style.width = Math.max(s.min, Math.min(maxW, w)) + "px";
    }
  }
  function bindSplitter(splitter, leftPanel, min, reserveRight) {
    if (!splitter || !leftPanel) return null;
    // 返回记录本身：关闭工作区时要把它从 _splitters 里摘掉，否则那块面板
    // 已经不在文档里了，窗口缩放还在对它的内联宽度做钳制（白算，且越攒越多）。
    const rec = { panel: leftPanel, min: min, reserve: reserveRight };
    _splitters.push(rec);
    let dragging = false, startX = 0, startW = 0;
    splitter.addEventListener("pointerdown", (e) => {
      if (e.button !== undefined && e.button !== 0) return;   // 只响应左键
      dragging = true;
      startX = e.clientX;
      startW = leftPanel.getBoundingClientRect().width;
      splitter.classList.add("dragging");
      document.body.classList.add("col-resizing");
      if (splitter.setPointerCapture) {
        try { splitter.setPointerCapture(e.pointerId); } catch (_) {}
      }
      e.preventDefault();
    });
    splitter.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      // 以真实可见容器宽度钳制（而非父元素，见上注）
      const avail = splitterAvailWidth(leftPanel);
      const maxW = Math.max(min, avail - reserveRight);
      let w = startW + (e.clientX - startX);
      w = Math.max(min, Math.min(maxW, w));
      leftPanel.style.width = w + "px";
    });
    const end = (e) => {
      if (!dragging) return;
      dragging = false;
      splitter.classList.remove("dragging");
      document.body.classList.remove("col-resizing");
      if (splitter.releasePointerCapture && e && e.pointerId !== undefined) {
        try { splitter.releasePointerCapture(e.pointerId); } catch (_) {}
      }
    };
    splitter.addEventListener("pointerup", end);
    splitter.addEventListener("pointercancel", end);
    // 双击重置为默认宽度（清掉内联样式即回到 CSS 里的 280px，窄屏 232px）
    splitter.addEventListener("dblclick", () => { leftPanel.style.width = ""; });
    return rec;
  }

  /* ---------------- 设备栏收起 / 展开（侧边栏折叠） ----------------
     点标题前的 « 按钮：整栏缩为 38px 窄轨（CSS .main-row.sidebar-collapsed），
     只留展开按钮与设备数徽章，内容区吃满宽度；分隔条同步隐藏。

     内联 width 的处理是这里的关键：分隔条拖动写的是 style.width（内联），
     会压过一切 class 规则——所以收起时先把内联值存下来再清掉，让 collapsed
     规则生效；展开时原样还回（用户拖过的宽度不丢，没拖过则回 CSS 默认）。
     若图省事直接给内联写 38px，reclampSplitters() 会在窗口缩放时把它钳回
     最小值 200px——表现为「缩放一下窗口，设备栏又弹开了」。

     状态落盘 sidebar_collapsed（config.json），下次启动由 applyBootSettings
     恢复；boot 回填时 persist=false，不把刚读出来的值又写回去。 */
  let _sidebarPreCollapseW = null;
  function sidebarCollapsed() {
    const row = document.querySelector(".main-row");
    return !!(row && row.classList.contains("sidebar-collapsed"));
  }
  /* 折叠态铭牌随勾选联动：窄轨底部是「徽章 + 竖排文字」的小铭牌，默认显示
     「N / 已连接设备」。但收起后用户的每一发操作都作用于**受控（勾选）**
     设备，此时「选中几台」比「连了几台」更值得贴在铭牌上——所以有勾选时
     改显「N / 已选中设备」；一台没选时改显红色「未选中任何设备」——收起后
     用户看不到列表里的勾选框，若还显示「已连接设备」会让用户误以为当前
     操作有目标设备，一发指令下去只会撞上「未选择设备」的报错（用户实报）。
     红色 + 告警色块让「现在没有任何操作目标」一眼可见。
     展开态列表就摊在旁边，勾选状态一目了然，铭牌恒为「N 台 + 已连接设备」，
     不受勾选影响。
     renderDevices（设备事件 / 勾选广播）与 applySidebarCollapsed（收起 /
     展开）都调这里，保证两条触发路径收敛到同一份显示逻辑。 */
  function refreshSidebarNameplate() {
    const collapsed = sidebarCollapsed();
    const sel = devices.filter((d) => d.checked).length;
    const showSel = collapsed && sel > 0;
    const warn = collapsed && sel === 0;   // 收起但没有任何受控设备 → 红色警示
    if (els.devCount) {
      els.devCount.textContent = warn
        ? ""
        : (showSel ? String(sel) : (devices.length ? String(devices.length) : ""));
    }
    if (els.devCountUnit) els.devCountUnit.hidden = warn || !devices.length;
    const label = els.deviceSidebar
      && els.deviceSidebar.querySelector(".sidebar-title-text");
    if (label) {
      const want = warn ? "未选中任何设备" : (showSel ? "已选中设备" : "已连接设备");
      if (label.textContent !== want) label.textContent = want;
      if (label.classList.contains("warn") !== warn) {
        label.classList.toggle("warn", warn);
      }
    }
  }
  function applySidebarCollapsed(collapsed, persist = true) {
    const row = document.querySelector(".main-row");
    if (!row || !els.deviceSidebar) return;
    row.classList.toggle("sidebar-collapsed", !!collapsed);
    refreshSidebarNameplate();   // 收起 / 展开都要重算铭牌（选中态只在折叠态显出）
    if (collapsed) {
      _sidebarPreCollapseW = els.deviceSidebar.style.width;   // "350px" 或 ""
      els.deviceSidebar.style.width = "";
    } else if (_sidebarPreCollapseW !== null) {
      els.deviceSidebar.style.width = _sidebarPreCollapseW;
      _sidebarPreCollapseW = null;
      reclampSplitters();   // 恢复后按当前窗口宽度重钳，防止顶出右侧内容
    }
    const btn = els.sidebarCollapseBtn;
    if (btn) {
      // 与指令台的收起钮共用同一套图标（caret-left / caret-right）：两处
      // 表示同一件事，风格必须一致。data-icon 只在启动时注入一次，改它不会
      // 重绘，所以这里直接替换 svg（与 applyCmdCollapsed 同一手法）。
      setBtnIcon(btn, collapsed ? "caret-right" : "caret-left");
      btn.title = collapsed ? "展开设备栏" : "收起设备栏";
      btn.setAttribute("aria-expanded", String(!collapsed));
    }
    // 收起态给整条窄轨挂 title 与 pointer 光标（CSS 配合）：除了展开钮，
    // 点轨道空白 / 徽章 / 竖排标签也能展开——窄轨没有第二个可点目标，
    // 整轨即热区（见 bindUI 里的 click 委托）。
    if (els.deviceSidebar) {
      els.deviceSidebar.title = collapsed ? "点击展开设备栏" : "";
    }
    if (persist) persistPref("sidebar_collapsed", !!collapsed);
  }

  /* ---------------- 设置页子 tab（关于 / 配置 / 使用说明）---------------- */
  let _manualLoaded = false;
  function bindAboutSubtabs() {
    els.aboutSubtabs.forEach((btn) => {
      btn.addEventListener("click", () => {
        const which = btn.dataset.aboutTab;
        els.aboutSubtabs.forEach((b) =>
          b.classList.toggle("active", b === btn));
        els.aboutPanes.forEach((p) =>
          p.hidden = (p.dataset.aboutPane !== which));
        if (which === "manual" && !_manualLoaded) loadManual();
      });
    });
  }
  // 使用说明内容由后端 get_manual() 提供（exe 内置副本经 resource_path 读取），
  // 不再以独立文件随包分发，避免维护两份脱节的文案。
  async function loadManual() {
    _manualLoaded = true;
    const res = await callApi(api.get_manual());
    if (!res || !res.ok) {
      if (els.aboutManual)
        els.aboutManual.textContent =
          "（使用说明暂不可用：" + ((res && res.reason) || "未知错误") + "）";
      _manualLoaded = false;   // 允许下次重试
      return;
    }
    if (els.aboutManual) els.aboutManual.textContent = res.text || "（内容为空）";
  }

  /* ---------------- 指令台工作区：注册 / 克隆 / 切换 / 关闭 ----------------
     默认工作区就是 index.html 里那套面板（id 全部保留，既有页面与测试按 id
     找它）。新增工作区靠克隆它得到：克隆体剥掉全部 id、改留 data-role ——
     同一份文档里不能有两个 #console，而查询又要认得出「这里是输出区」，所以
     取元素统一走 wsRole()，两条路径共用一套查法。 */
  function wsHarvest(root) {
    return {
      root: root,
      consoleEl: wsRole(root, "console"),
      promptEl: wsRole(root, "cmd-prompt"),
      inputEl: wsRole(root, "cmd-input"),
      inputClearEl: wsRole(root, "btn-cmd-input-clear"),
      runBtn: wsRole(root, "btn-run"),
      stopBtn: wsRole(root, "btn-stop"),
      clearConsoleBtn: wsRole(root, "btn-clear-console"),
      groupsEl: wsRole(root, "cmd-groups"),
      filterEl: wsRole(root, "cmd-filter"),
      tagsEl: wsRole(root, "cmd-tags"),
      countEl: wsRole(root, "cmd-count"),
      clearFilterBtn: wsRole(root, "btn-cmd-clear"),
      toggleBtn: wsRole(root, "btn-cmd-toggle"),
      keepEl: wsRole(root, "keep-input"),
      splitterEl: wsRole(root, "cmd-splitter"),
      leftPanelEl: wsRole(root, "cmd-panel-left"),
      newBtn: wsRole(root, "btn-cmd-new"),
      importBtn: wsRole(root, "btn-cmd-import"),
      importFileEl: wsRole(root, "cmd-import-file"),
      exportBtn: wsRole(root, "btn-cmd-export"),
    };
  }

  function registerWs(id, name, root) {
    // 默认工作区沿用 HTML 里的 id（测试 / 样式都认它），克隆体只有 data-role。
    // 这里统一补上 data-role，wsRole() 因此两边共用一套查法。
    root.querySelectorAll("[id]").forEach((el) => {
      if (!el.dataset.role) el.dataset.role = el.id;
    });
    root.dataset.ws = id;
    const ws = Object.assign({
      id: id, name: name || id, busy: false,
      tags: new Set(), filterTimer: null, saveTimer: null, splitterRec: null,
    }, wsHarvest(root));
    wsMap.set(id, ws);
    bindWorkspace(ws);
    renderWsTabs();      // 注册即刷新 tab 条：新工作区的 tab 立刻可点
    // 新工作区（非首屏默认）拉一次自己的 cwd；首屏 w1 在 boot 后由 onBooted 拉。
    // api 未就绪时 refreshPromptCwd 内部直接返回，不会误报。
    if (id !== "w1") refreshPromptCwd(ws);
    return ws;
  }

  /* 指令台左栏收起 / 展开（38px 窄轨，见 CSS .cmd-layout.collapsed）。
     两个关键约束：
     1. 分隔条拖动写的是**内联** style.width，会压过一切 class 规则——收起时先把
        内联宽度存起来并清空，展开时原样还回，窄轨宽度才能真的生效；
     2. 按钮图标要跟着方向换。decorateIcons 是「只注入一次」的幂等逻辑，改
        data-icon 不会重绘，所以这里直接替换按钮里的 svg。 */
  function applyCmdCollapsed(ws, collapsed, persist = true) {
    if (!ws || !ws.root || !ws.leftPanelEl) return;
    collapsed = !!collapsed;
    ws.root.classList.toggle("collapsed", collapsed);
    if (collapsed) {
      ws.preCollapseW = ws.leftPanelEl.style.width;
      ws.leftPanelEl.style.width = "";
    } else if (ws.preCollapseW !== undefined) {
      ws.leftPanelEl.style.width = ws.preCollapseW;
      ws.preCollapseW = undefined;
      reclampSplitters();   // 恢复后按当前窗口宽度重钳，防止顶出右侧内容
    }
    cmdPanelCollapsed = collapsed;
    const btn = ws.toggleBtn;
    if (btn) {
      setBtnIcon(btn, collapsed ? "caret-right" : "caret-left");
      btn.title = collapsed ? "展开指令台" : "收起指令台，给输出区更大空间";
      btn.setAttribute("aria-label", btn.title);
      btn.setAttribute("aria-expanded", String(!collapsed));
    }
    if (persist) persistPref("cmd_panel_collapsed", collapsed);
  }

  function setBtnIcon(btn, name) {
    if (!btn) return;
    btn.dataset.icon = name;
    const old = btn.querySelector("svg");
    if (old && old.parentNode) old.parentNode.removeChild(old);
    const svg = makeIcon(name);
    if (svg) btn.insertBefore(svg, btn.firstChild);
    btn.dataset.iconDone = "1";
  }

  /* 判断一次 click 是否落在某个 <button> 上。
     为什么不用 e.target.closest("button")：收起 / 展开按钮的处理器会在同一次
     事件派发里调用 setBtnIcon，把被点击的 svg / path 换掉并脱离 DOM。等事件
     冒泡到父级「整轨可点展开」委托时，e.target 已经是脱离态，closest 再也找
     不到祖先 button，委托就会误把「点按钮收起」当成「点轨道空白展开」，立刻
     又把面板顶回去——表现为「点 icon 中心收不起来」。
     composedPath() 在事件分发瞬间算好整条路径，不受后续 DOM 变动影响，能稳稳
     命中当时的 button。没有 composedPath 的老旧环境回退到 e.target.closest。 */
  function clickOnButton(e) {
    if (e && typeof e.composedPath === "function") {
      return e.composedPath().some((el) =>
        el && el.nodeType === 1 && typeof el.closest === "function" && el.closest("button"));
    }
    return !!(e && e.target && typeof e.target.closest === "function" && e.target.closest("button"));
  }

  /* 一个工作区里所有交互都在这儿绑一次（默认工作区与克隆体共用同一套代码，
     不会出现「第 2 个 tab 的按钮点了没反应」这种分叉 bug）。 */
  function bindWorkspace(ws) {
    // 每个工作区自己的翻历史状态：切 tab 翻到第 3 条，切回来应该还是第 3 条
    // 而不是回到第 1 条；但历史数组本身是全局共享的。
    ws._histIdx = -1;
    ws._histDraft = "";
    ws._tabCycleIdx = -1;           // 当前 Tab 补全会话在候选列表里的位置
    ws._tabCyclePrefix = "";        // 本轮补全的原始前缀（换了就重置循环）

    if (ws.runBtn) ws.runBtn.addEventListener("click", () => runInput(ws));
    if (ws.inputEl) {
      ws.inputEl.addEventListener("keydown", (e) => {
        if (e.key === "Enter") runInput(ws);
        else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
          // 上键 = 往更早的历史翻（dir=+1，索引增大），下键 = 往更新方向
          // 翻回草稿（dir=-1）。此前映射写反导致必须按下键才能翻出历史。
          _cmdHistoryNav(ws, e.key === "ArrowUp" ? +1 : -1);
          e.preventDefault();
        } else if (e.key === "Tab") {
          // Tab 补全：第一词 → 本地命令名；参数位（含 cd 的路径）→ 后端列目录。
          // Shift+Tab 反向循环；连续 Tab 在同一前缀下循环候选。
          const val = ws.inputEl.value;
          const cur = ws.inputEl.selectionStart == null ? val.length : ws.inputEl.selectionStart;
          const isFirstWord = val.slice(0, cur).search(/\s/) < 0;
          if (isFirstWord || !api || typeof api.cmd_complete !== "function") {
            // 同步分支：能补才拦焦点（命令名无候选时 Tab 照常移动焦点）
            const ok = _cmdTabComplete(ws, !!(e.shiftKey));
            if (ok) e.preventDefault();
          } else {
            // 异步分支：先拦住焦点，等后端候选回来再回写；无候选时放行焦点移动
            e.preventDefault();
            ws._tabSeq = (ws._tabSeq || 0) + 1;
            const seq = ws._tabSeq;
            _cmdPathTab(ws, !!(e.shiftKey)).then((ok) => {
              if (!ok && ws._tabSeq === seq) {
                // 无有效候选：补一次焦点移动，模拟原生 Tab 行为
                try { ws.inputEl.blur(); } catch (_) { /* noop */ }
              }
            });
          }
        } else if (e.key === "Escape") {
          // Esc：清输入 + 清翻历史状态（像终端那样）
          if (ws.inputEl.value) {
            ws.inputEl.value = "";
            ws._histIdx = -1;
            ws._histDraft = "";
            ws._tabCycleIdx = -1;
            ws._tabCyclePrefix = "";
            ws._pathItems = null;
            ws._pathToken = "";
            if (ws.inputClearEl) ws.inputClearEl.hidden = true;
            e.preventDefault();
          }
        } else {
          // 任何其它按键都属于「用户正在编辑草稿」：翻历史位置立刻失效，
          // 下一次按 ↑ 应该回到「最新一条」（与 PowerShell 的 Get-History 行为一致）。
          // 但别把方向键 / 修饰键也覆盖掉。
          if (!e.ctrlKey && !e.metaKey && !e.altKey
              && e.key.length === 1) {
            ws._histIdx = -1;
          }
          // 编辑了内容就作废路径候选缓存（否则下一次 Tab 拿到过期项）
          if (!e.ctrlKey && !e.metaKey && !e.altKey
              && e.key.length === 1) {
            ws._pathItems = null;
            ws._pathToken = "";
          }
        }
      });
      ws.inputEl.addEventListener("input", () => {
        if (ws.inputClearEl) ws.inputClearEl.hidden = !ws.inputEl.value;
      });
      if (ws.inputClearEl) ws.inputClearEl.hidden = !ws.inputEl.value;
    }
    if (ws.inputClearEl) {
      ws.inputClearEl.addEventListener("click", () => {
        if (ws.inputEl) ws.inputEl.value = "";
        ws.inputClearEl.hidden = true;
        if (ws.inputEl) ws.inputEl.focus();
      });
    }
    if (ws.keepEl) {
      // 「保留输入内容」是一项**设置**，不是某个 tab 的私有状态：改一处，
      // 所有工作区跟着变。各 tab 各自记的话，用户会以为别的 tab 坏了。
      ws.keepEl.checked = els.keepInput ? els.keepInput.checked : ws.keepEl.checked;
      ws.keepEl.addEventListener("change", () => {
        const on = !!ws.keepEl.checked;
        wsMap.forEach((w) => { if (w.keepEl) w.keepEl.checked = on; });
        persistPref("keep_input", on);
      });
    }
    if (ws.stopBtn) {
      ws.stopBtn.addEventListener("click", async () => {
        if (ws.stopBtn.disabled) return;
        // 终止进程要走一次 adb kill，秒级；stop_state 事件到达后自动恢复。
        markBtnBusy(ws.stopBtn, true);
        await callApi(api.stop_run(ws.id));
        markBtnBusy(ws.stopBtn, false);
      });
    }
    if (ws.clearConsoleBtn) {
      ws.clearConsoleBtn.addEventListener("click", () => callApi(api.clear_output(ws.id)));
    }
    if (ws.filterEl) {
      ws.filterEl.addEventListener("input", () => {
        onCmdFilterInput(ws);
        // 过滤词落盘（只记默认工作区那份）：多个 tab 各存一个进 config.json，
        // 读回来必然互相覆盖，谁也恢复不成自己原本的样子，不如只保定一个。
        if (ws.id !== "w1") return;
        if (ws.saveTimer) clearTimeout(ws.saveTimer);
        ws.saveTimer = setTimeout(() => {
          ws.saveTimer = null;
          persistPref("cmd_filter", (ws.filterEl.value || "").trim());
        }, 400);
      });
    }
    if (ws.clearFilterBtn) {
      ws.clearFilterBtn.addEventListener("click", () => clearCmdFilter(ws));
    }
    // 命令库的增删改：弹窗是全局的，每个工作区面板上的按钮都开到同一处
    if (ws.newBtn) ws.newBtn.addEventListener("click", () => openCmdEdit(null));
    if (ws.importBtn) ws.importBtn.addEventListener("click", importCmdFromDialog);
    if (ws.importFileEl) {
      ws.importFileEl.addEventListener("change", (e) => {
        const f = e.target.files && e.target.files[0];
        if (f) importCmdFromFile(f);
        e.target.value = "";   // 允许重复导入同一文件
      });
    }
    if (ws.exportBtn) ws.exportBtn.addEventListener("click", exportCmd);
    // 长按拖动排序：绑在本工作区的列表上（每个 tab 都能拖）
    bindCmdDrag(ws.groupsEl);
    // 左右分栏：每个工作区各自一条分隔条、各自记宽度
    if (ws.splitterEl && ws.leftPanelEl) {
      ws.splitterRec = bindSplitter(ws.splitterEl, ws.leftPanelEl, 240, 360);
    }
    // 指令台收起 / 展开：按钮住在左栏标题行里，收起后左栏就是那条 38px 窄轨，
    // 按钮是轨内唯一的可点目标。整条轨也接一份 click（点空白 / 悬停都能展开）；
    // 落在按钮上的点击必须跳过——按钮处理器先执行，事件再冒泡到这里，不跳过会
    // 立刻又被展开，表现为「怎么也收不起来」（与设备栏同一处细节）。
    if (ws.toggleBtn) {
      ws.toggleBtn.addEventListener("click", () => {
        applyCmdCollapsed(ws, !ws.root.classList.contains("collapsed"));
      });
    }
    if (ws.leftPanelEl) {
      ws.leftPanelEl.addEventListener("click", (e) => {
        if (!ws.root.classList.contains("collapsed")) return;
        if (clickOnButton(e)) return;
        applyCmdCollapsed(ws, false);
      });
    }
    // 新建 / 恢复工作区时继承当前的全局收起偏好（启动恢复的顺序不保证）
    if (cmdPanelCollapsed) applyCmdCollapsed(ws, true, false);
  }

  /* 克隆默认工作区的面板。必须剥 id：留着就是一份文档里两个 #console。 */
  function cloneWsPanel(id) {
    const src = $("cmd-ws-w1");
    if (!src) return null;
    const node = src.cloneNode(true);
    node.removeAttribute("id");
    node.classList.remove("active");
    node.removeAttribute("data-ws");
    node.querySelectorAll("[id]").forEach((el) => {
      if (!el.dataset.role) el.dataset.role = el.id;
      el.removeAttribute("id");
    });
    // 新工作区从空白开始：克隆会把默认工作区现有的输出、命令卡片、筛选词
    // 一起带过来 —— 那是「复制粘贴」而不是「开一个新的」。
    ["console", "cmd-groups", "cmd-tags"].forEach((role) => {
      const el = wsRole(node, role);
      if (el) el.innerHTML = "";
    });
    const cnt = wsRole(node, "cmd-count");
    if (cnt) cnt.textContent = "";
    const flt = wsRole(node, "cmd-filter");
    if (flt) flt.value = "";
    const inp = wsRole(node, "cmd-input");
    if (inp) inp.value = "";
    const ic = wsRole(node, "btn-cmd-input-clear");
    if (ic) ic.hidden = true;
    const st = wsRole(node, "btn-stop");
    if (st) st.disabled = true;
    // 左栏宽度是内联 px（默认工作区可能被拖过），不该带进新工作区
    const left = wsRole(node, "cmd-panel-left");
    if (left) left.style.width = "";
    return node;
  }

  function nextWsId() {
    wsSeq += 1;
    while (wsMap.has("w" + wsSeq)) wsSeq += 1;
    return "w" + wsSeq;
  }

  /* 新工作区的默认名字。不能直接用 "工作区 " + (size+1)：用户把「工作区 1」
     改名成「抓日志」之后，再新建就又是「工作区 2」，而 tab 条上已经有一个叫
     「工作区 2」的了 —— 两个同名 tab，分不出来。所以跳过已占用的名字。 */
  function nextWsName() {
    const used = new Set();
    wsMap.forEach((w) => used.add(w.name));
    for (let n = wsMap.size + 1; ; n += 1) {
      const cand = "工作区 " + n;
      if (!used.has(cand)) return cand;
    }
  }

  function addWorkspace(persist = true, silent = false, wanted = "") {
    if (wsMap.size >= WS_MAX) {
      if (!silent) {
        pushStatus("warn", "⚠ 最多同时开 " + WS_MAX + " 个工作区"
          + "（每个工作区都是一条独立的常驻会话，再开只会互相抢屏幕和进程）");
      }
      return null;
    }
    const host = document.querySelector('.tab[data-tab="cmd"]');
    const id = nextWsId();
    // 名字从创建的那一刻就定下来：重启恢复时按 cmd_workspaces 里的自定义名开，
    // 顺手交给 ws_open —— 否则后端只记着「工作区 3」，改名后的状态栏前缀对不上。
    const name = sanitizeWsName(wanted) || nextWsName();
    const node = cloneWsPanel(id);
    if (!host || !node) return null;
    host.appendChild(node);
    const ws = registerWs(id, name, node);
    renderCmdTags(ws);
    applyCmdFilter(ws);
    activateWs(id);
    if (persist) persistWs();
    if (api && api.ws_open) {
      callApi(api.ws_open(id, name)).then((res) => {
        if (res && res.ok === false) {
          pushStatus("warn", "⚠ " + (res.reason || "工作区创建失败"));
        }
      });
    }
    return ws;
  }

  async function closeWorkspace(id) {
    const ws = wsMap.get(id);
    if (!ws) return;
    if (id === "w1") {
      pushStatus("warn", "默认工作区不能关闭（启动时的那一套面板就是它）");
      return;
    }
    if (ws.busy) {
      // 还有命令在跑：先停再关。直接关会留下一个「界面上已经没有了、却还在
      // 往这块面板写输出」的会话 —— 用户看不到任何东西，也停不掉它。
      await callApi(api.stop_run(id));
      pushStatus("info", "已停止「" + ws.name + "」里正在执行的命令");
    }
    if (api && api.ws_close) {
      // 检查返回：默认工作区不可关 / 关窗中会失败，不检查就是「点了没反应」。
      const r = await callApi(api.ws_close(id));
      if (r && r.ok === false && r.reason !== "shutting_down") {
        pushStatus("warn", "⚠ 关闭工作区失败：" + (r.reason || "未知原因"));
      }
    }
    if (ws.splitterRec) {
      const i = _splitters.indexOf(ws.splitterRec);
      if (i >= 0) _splitters.splice(i, 1);
    }
    if (ws.filterTimer) clearTimeout(ws.filterTimer);
    if (ws.saveTimer) clearTimeout(ws.saveTimer);
    if (ws.root && ws.root.parentNode) ws.root.parentNode.removeChild(ws.root);
    wsMap.delete(id);
    if (wsActive === id) {
      const first = wsMap.keys().next().value;
      if (first) activateWs(first);
    }
    renderWsTabs();
    persistWs();
    pushStatus("info", "已关闭「" + ws.name + "」（其中的输出一并丢弃）");
  }

  function activateWs(id, opts) {
    const ws = wsMap.get(id);
    if (!ws) return;
    const prev = wsActive;
    wsActive = id;
    wsMap.forEach((w) => w.root.classList.toggle("active", w.id === id));
    // 这里**不重建** tab 条：innerHTML 一清，双击的第二下就落在了一个刚创建
    // 的新节点上，浏览器因此不补发 dblclick —— 双击改名的入口会时灵时不灵。
    renderWsTabState();
    // 切回来补一次重绘：隐藏期间窗口可能缩过，左栏的内联宽度已被钳制过
    if (ws.filterEl) applyCmdFilter(ws);
    // 记住上次停留的工作区（存名字；名字为空时用 id 兜底，与 persistWs 一致）。
    // 只在真的换了工作区时写，启动恢复期间（wsRestoring）由 restoreWorkspaces
    // 显式选中，不回写 —— 否则开几个工作区就往盘里写几次。
    if (prev !== id && !wsRestoring && (!opts || opts.persist !== false)) {
      persistPref("cmd_active_ws", sanitizeWsName(ws.name) || ws.id);
    }
  }

  function markWsBusy(ws) {
    if (!els.wsTabs || !ws) return;
    const tab = els.wsTabs.querySelector('.ws-tab[data-ws="' + ws.id + '"]');
    if (tab) tab.classList.toggle("is-busy", !!ws.busy);
  }

  /* ---------------- 工作区重命名 ----------------
     多开之后「工作区 2 / 工作区 3」谁是谁全靠记：一个在抓 logcat、一个在刷机、
     一个临时敲 adb 查东西。名字就是 config.json 里 cmd_workspaces 那一串，后端
     ws_open 也拿它做状态栏前缀，所以改名要做三件事：改本地名字、落盘、通知后端。
     少最后一步，tab 上写着「刷机」，状态栏却还是「[工作区 3] ✓ 完成」—— 两边
     对不上，用户会以为是别人在跑。 */
  function wsTabEl(id) {
    return els.wsTabs
      ? els.wsTabs.querySelector('.ws-tab[data-ws="' + id + '"]') : null;
  }

  function sanitizeWsName(raw) {
    // 逗号是 cmd_workspaces 的分隔符：名字里带上它，重启后这个工作区会被拆成
    // 两个（多出来那个是空面板），而用户根本想不到是自己名字里那个逗号干的。
    return String(raw == null ? "" : raw)
      .replace(/[,，]/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, WS_NAME_MAX);
  }

  function wsTabTitle(ws) {
    return ws.name + "（点击切换，双击或 F2 重命名；各工作区独立执行、输出互不串台）";
  }

  function wsCloseTitle(ws) {
    return "关闭「" + ws.name + "」（其中的输出一并丢弃）";
  }

  /* 把新名字同步到 tab 上的三处文字：名字、悬停提示、关闭键的提示。
     这一步刻意就地改而不重建 tab（原因见 activateWs）：重建会把用户「刚点下去
     的那一下」连同节点一起丢掉，那一击就白点了。 */
  function syncWsTabText(ws) {
    const tab = wsTabEl(ws.id);
    if (!tab || !ws) return;
    const lab = tab.querySelector(".ws-label");
    if (lab) lab.textContent = ws.name;
    tab.title = wsTabTitle(ws);
    const x = tab.querySelector(".ws-x");
    if (x) {
      x.title = wsCloseTitle(ws);
      x.setAttribute("aria-label", "关闭 " + ws.name);
    }
  }

  /* 输入框宽度跟着字数走（等宽字体下 1ch = 1 个字符的宽度）。 */
  function fitWsRename(input) {
    const n = Math.max(6, Math.min(WS_NAME_MAX, input.value.length + 1));
    input.style.width = n + "ch";
  }

  function beginWsRename(id) {
    const ws = wsMap.get(id);
    const tab = wsTabEl(id);
    if (!ws || !tab || wsRenaming) return;
    const label = tab.querySelector(".ws-label");
    if (!label) return;
    wsRenaming = id;
    const input = document.createElement("input");
    input.type = "text";
    input.className = "ws-rename";
    input.value = ws.name;
    input.maxLength = WS_NAME_MAX;
    input.setAttribute("aria-label", "工作区名称");
    tab.classList.add("is-renaming");
    label.replaceWith(input);
    fitWsRename(input);
    // 整段选中：改名十有八九是「整条换掉」，不是改一个字
    input.focus();
    if (input.select) input.select();
    let cancelled = false;
    input.addEventListener("input", () => fitWsRename(input));
    input.addEventListener("keydown", (e) => {
      e.stopPropagation();   // 别让 Enter / 空格冒泡到 tab 的切换处理（会把焦点抢走）
      if (e.key === "Enter") { e.preventDefault(); input.blur(); }
      else if (e.key === "Escape") { e.preventDefault(); cancelled = true; input.blur(); }
    });
    // blur 是唯一的提交点：Enter 也走 blur，因此不会出现「回车提交一次、失焦
    // 又提交一次」的双写。
    input.addEventListener("blur", () => endWsRename(id, !cancelled));
    input.addEventListener("click", (e) => e.stopPropagation());
    input.addEventListener("dblclick", (e) => e.stopPropagation());
  }

  function endWsRename(id, commit) {
    const ws = wsMap.get(id);
    const tab = wsTabEl(id);
    const input = tab ? tab.querySelector(".ws-rename") : null;
    const raw = input ? input.value : "";
    // 先清标记：acceptWsName 里可能触发渲染，被「重命名中不重建」挡住就白改了
    wsRenaming = null;
    if (input) {
      const label = document.createElement("span");
      label.className = "ws-label";
      label.textContent = ws ? ws.name : "";
      input.replaceWith(label);
    }
    if (tab) tab.classList.remove("is-renaming");
    if (commit && ws) acceptWsName(ws, raw);
    // 名字可能刚被改过：文字与提示同步成最终值（取消时就是原值）
    if (ws) syncWsTabText(ws);
    if (wsRenameReplay) {
      wsRenameReplay = false;
      // 补一次被让路的渲染。推迟到下一拍：结束改名的原因常常是「点了另一个
      // tab」，此刻手指还在按下与抬起之间，现在重建节点会让那一击落到已摘除的
      // 元素上 —— 浏览器只把 click 派给仍连通的共同祖先，切 tab 就白点了。
      setTimeout(() => { if (!wsRenaming) renderWsTabs(); }, 0);
    }
  }

  function acceptWsName(ws, raw) {
    const nm = sanitizeWsName(raw);
    if (!nm) {
      // 空名字没有可落盘的意义（重启后会被 filter(Boolean) 丢掉，紧随其后的
      // 名字会往前挪一位，工作区全错位），直接拒绝并说清楚。
      pushStatus("warn", "⚠ 工作区名不能为空，仍叫「" + ws.name + "」");
      return false;
    }
    if (nm === ws.name) return false;   // 没改：不落盘、不打扰
    const old = ws.name;
    ws.name = nm;
    persistWs();
    // 改的是当前停留的那个：cmd_active_ws 里存的是名字，不改就指向一个
    // 已经不存在的名字，下次启动会莫名回退到第一个工作区。
    if (ws.id === wsActive) persistPref("cmd_active_ws", nm);
    // 默认工作区不用通知后端：它的状态播报本来就不带前缀（单工作区时代的文案
    // 一字不变），登记了也用不上。
    if (ws.id !== "w1" && api && api.ws_open) callApi(api.ws_open(ws.id, nm));
    pushStatus("info", "已重命名：「" + old + "」→「" + nm + "」");
    return true;
  }

  /* 只刷新 tab 的「状态类」，不重建节点（见 activateWs 里的注释）。 */
  function renderWsTabState() {
    if (!els.wsTabs) return;
    wsMap.forEach((ws) => {
      const tab = wsTabEl(ws.id);
      if (!tab) return;
      const active = ws.id === wsActive;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.classList.toggle("is-busy", !!ws.busy);
    });
    updateWsHint();
  }

  function updateWsHint() {
    if (!els.wsHint) return;
    // 提示里带上改名这条：双击是「没人告诉你就发现不了」的交互，写在 tab 旁边
    // 才有人用得上 —— 否则多开几个之后还是靠数序号认人。
    els.wsHint.textContent = wsMap.size > 1
      ? "共 " + wsMap.size + " 个工作区，各自独立执行、指令库共用；双击 tab 名可重命名"
      : "每个工作区各有一条独立会话，可同时执行；双击 tab 名可重命名";
  }

  function renderWsTabs() {
    if (!els.wsTabs) return;
    // 重命名进行中不重建 tab 条：innerHTML 一清空，正在输入的那个 <input> 就没了，
    // 用户打到一半的名字直接丢。当前的重绘入口（新建 / 关闭 / 恢复布局）都走不到
    // 「改名途中」这一刻，但这条约束不能靠调用顺序去赌：少这一行，将来任何一处
    // 新加的重绘就是一次「打着字突然没了」，而且极难复现。
    if (wsRenaming) { wsRenameReplay = true; return; }
    els.wsTabs.innerHTML = "";
    wsMap.forEach((ws) => {
      const active = ws.id === wsActive;
      const tab = document.createElement("div");
      tab.className = "ws-tab" + (active ? " active" : "") + (ws.busy ? " is-busy" : "");
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.tabIndex = 0;
      tab.dataset.ws = ws.id;
      tab.title = wsTabTitle(ws);
      const dot = document.createElement("span");
      dot.className = "ws-dot";
      dot.setAttribute("aria-hidden", "true");
      tab.appendChild(dot);
      const label = document.createElement("span");
      label.className = "ws-label";
      label.textContent = ws.name;
      tab.appendChild(label);
      tab.addEventListener("click", () => activateWs(ws.id));
      tab.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); activateWs(ws.id); }
        // 键盘用户的改名入口（双击是鼠标习惯，纯键盘够不着）
        else if (e.key === "F2") { e.preventDefault(); beginWsRename(ws.id); }
      });
      // 双击 tab 名重命名。多开之后光靠「工作区 N」根本分不清谁是谁。
      tab.addEventListener("dblclick", (ev) => {
        // 双击「关闭」键也会冒泡到 tab 上：用户两次点叉想关掉，结果进了输入框，
        // 关不掉还多出一个改名框。
        if (ev.target && ev.target.classList && ev.target.classList.contains("ws-x")) return;
        beginWsRename(ws.id);
      });
      if (ws.id !== "w1") {
        // 关闭键用 span 而非 button：button 里嵌 button 是非法结构，浏览器
        // 会把内层按钮拆到外边，点关闭变成点切换。
        const x = document.createElement("span");
        x.className = "ws-x";
        x.textContent = "×";
        x.setAttribute("role", "button");
        x.dataset.role = "ws-close";
        x.title = wsCloseTitle(ws);
        x.setAttribute("aria-label", "关闭 " + ws.name);
        x.addEventListener("click", (ev) => {
          ev.stopPropagation();
          closeWorkspace(ws.id);
        });
        tab.appendChild(x);
      }
      els.wsTabs.appendChild(tab);
    });
    updateWsHint();
  }

  function persistWs() {
    const names = [];
    // 空名会破坏「按序号还原」的对齐（重启后 filter(Boolean) 把它丢掉，后面
    // 的名字整体前移一位，工作区全错位），所以兜底成 id。
    wsMap.forEach((ws) => names.push(sanitizeWsName(ws.name) || ws.id));
    persistPref("cmd_workspaces", names.join(","));
  }

  /* 恢复上次的工作区布局（config.json 的 cmd_workspaces，逗号分隔的名字）。
     第一个名字对应默认工作区（它总是存在），其余按顺序补开。
     名字必须在这一步交给 addWorkspace（它随 ws_open 一起送给后端），不能开完
     再改 ws.name：那样后端记的还是「工作区 3」，重启后状态栏前缀与 tab 对不上。
     cmd_active_ws 记的是上次停留的那个，全部开完后按名字选中它。 */
  function restoreWorkspaces(raw, activeName) {
    const names = String(raw || "").split(",").map((s) => s.trim()).filter(Boolean);
    // 恢复期间 addWorkspace 会逐个 activate：先压住「写 cmd_active_ws」，
    // 等全部开完再选中目标，避免启动时连写好几次盘。
    wsRestoring = true;
    try {
      if (names.length > 1) {
        const w1 = wsMap.get("w1");
        if (w1 && sanitizeWsName(names[0])) w1.name = sanitizeWsName(names[0]);
        for (let i = 1; i < names.length && wsMap.size < WS_MAX; i += 1) {
          addWorkspace(false, true, names[i]);
        }
      }
      // 按名字匹配（兼容旧值里存的是内部 id 的情况）；找不到（改过名 / 已关闭 /
      // 配置被手改）就落回默认工作区，而不是让页面空着一个都不选。
      const want = sanitizeWsName(activeName);
      let target = "";
      if (want) {
        wsMap.forEach((w, id) => {
          if (!target && (sanitizeWsName(w.name) === want || w.id === want)) target = id;
        });
      }
      activateWs(target || "w1", { persist: false });
    } finally {
      wsRestoring = false;
    }
    renderWsTabs();
  }

  /* ---------------- 主 tab（设备指令 / 工具 / 性能监控 / Logcat / 文件 / 关于） ----------------
     与工具区子 tab 同一套约定：合法 key 从 DOM 派生（增删一项只改 index.html），
     上次停留项落盘 main_active_tab、启动按它恢复，值没变就不写盘。 */
  function mainTabKeys() {
    if (!els.tabs) return [];
    return Array.from(els.tabs.querySelectorAll(".tab-btn"))
      .map((b) => b.dataset.tab).filter(Boolean);
  }

  /* ---------------- 主 tab 分步加载（按需准备） ----------------
     为什么要分步：单文件 exe 每次启动都要先把整包解压到 %TEMP%，解压完还得
     让 Python 跑起来、后端 boot、前端渲染。启动关键路径上每多一件重活，
     用户就多等一份。原先 boot 一口气把所有 tab 的活都干了：
       · renderCommands —— 渲染全部命令卡到**每一个**工作区（命令多时很慢）；
       · refreshLcPackages —— 打设备（pm list packages -3），1~3 秒；
       · _loadLcPresets / loadUpdateInfo —— 各自的下拉与状态回填。
     这些活里，只有「当前这一页」是用户马上要看的，其余可以等到用户切过去
     再做。于是改成：每个 tab 登记一个 prepare 回调，切到它时才跑一次。

     三个约束（都是为了不破坏既有行为）：
       1. prepare **只跑一次**（tabPrepared 记账）：切走再切回来不重跑，
          否则「按包过滤」下拉会在每次切页时都打一次设备。
       2. 启动时先恢复上次停留的页，再 prepare 它 —— 用户点开就看到上次那页，
          不多等别的 tab 的活。
       3. 已在 boot 阶段做过的全局初始化（命令库数据本身、配置回填）**不算**
          tab 的活，不重复做。 */
  const tabPrepared = new Set();

  // 各 tab 的「首次进入才做」的活。缺省即无需准备。
  // 注意：cmd 页的 renderCommands 在 boot 阶段就渲染了（命令库数据随 booted
  // 载荷一起到，属于全局状态），故此处不再重复 —— 见 onBooted 的注释。
  const TAB_PREPARE = {
    // Logcat：拉设备上的包名列表（pm list packages -3，1~3 秒的设备调用）
    // + 恢复过滤预设下拉（自定义的常用表达式，落盘在 config.json 的 lc_presets）。
    // 之前在 boot 里无条件执行：用户压根没开 Logcat，也得先等设备回话。
    // 现在只有真的切到 Logcat 页才做。
    logcat: function () {
      _loadLcPresets(bootSettings && bootSettings.lc_presets);
      refreshLcPackages();
    },
    // 关于：拉版本更新状态 + adb 候选路径权威列表（都是本地读取的桥接往返）。
    about: function () { loadUpdateInfo(); refreshAdbPaths(); },
    // 文件：只有真的切到文件页才列根目录。启动阶段 renderFileDev 只记录
    // 「设备变了、文件页需要刷新」，绝不在后台发 `adb shell ls`（见 renderFileDev）。
    files: function () { renderFileDev(false); },
  };

  /* 准备某个 tab（只首次生效）。未登记的 tab 什么都不做。 */
  function prepareTab(key) {
    if (!key || tabPrepared.has(key)) return;
    const fn = TAB_PREPARE[key];
    if (!fn) return;
    // 先记账再执行：回调里若又调回 prepareTab，不该重复跑。
    tabPrepared.add(key);
    try {
      fn();
    } catch (e) {
      // 准备失败不该让切页崩掉：这个 tab 只是少加载了点东西，
      // 用户仍能切走、也能再手动触发它自己的功能。
      pushStatus("err", "⚠ 加载「" + tabLabel(key) + "」页数据失败："
                + ((e && e.message) || e));
    }
  }

  // tab 的中文名（仅用于出错提示）
  function tabLabel(key) {
    if (!els.tabs) return key;
    const btn = els.tabs.querySelector('.tab-btn[data-tab="' + key + '"]');
    return (btn && btn.textContent) || key;
  }

  /* 把滑动指示器移到当前 active 页签底下。
     #tabs 是 position:relative 定位上下文，按钮的 offsetLeft/offsetWidth 即相对它。
     animate=false 时临时关掉 transition 瞬时归位，用于首屏与窗口尺寸变化——否则
     页面一打开指示器会从 0 滑过来、缩放窗口时会拖着一条动画尾巴。归位后强制回流
     再恢复过渡，保证「这一次」瞬时、之后的切换照常滑动。 */
  function moveTabSlider(animate) {
    const nav = els.tabs, slider = els.tabSlider;
    if (!nav || !slider) return;
    const active = nav.querySelector(".tab-btn.active");
    if (!active) { slider.style.opacity = "0"; return; }
    nav.classList.add("has-slider");   // JS 已接管：按钮自身高亮交给浮层呈现
    if (!animate) slider.style.transition = "none";
    slider.style.width = active.offsetWidth + "px";
    slider.style.transform = "translateX(" + active.offsetLeft + "px)";
    slider.style.opacity = "1";
    if (!animate) {
      void slider.offsetWidth;         // 强制回流，锁定瞬时位置
      slider.style.transition = "";
    }
  }

  function switchMainTab(key, opts) {
    const keys = mainTabKeys();
    if (!keys.length) return;
    // 配置里存的是已删除的 tab（版本变动删了某项 / 手改坏）→ 回退到第一项
    if (keys.indexOf(key) === -1) key = keys[0];
    els.tabs.querySelectorAll(".tab-btn").forEach((b) =>
      b.classList.toggle("active", b.dataset.tab === key));
    document.querySelectorAll(".tab").forEach((t) =>
      t.classList.toggle("active", t.dataset.tab === key));
    // 高亮背景平滑滑到新页签（启动恢复走 persist:false，用瞬时归位避免开场滑动）
    moveTabSlider(!(opts && opts.persist === false));
    // 性能页的 canvas 在隐藏时尺寸为 0，切回来必须重画一次，
    // 否则会留下一张空位图（监控仍在跑，但曲线一片空白）。
    if (key === "perf") { renderPerfDev(); queuePerfDraw(); }
    const changed = mainActiveTab !== key;
    mainActiveTab = key;
    // 切回文件页时补一次列表：用户在其他页期间设备可能已切换/重连，当时只记了
    // fileDirty、没有在后台发 adb shell。这里才真正列目录（且会走 800ms 防抖）。
    if (key === "files") renderFileDev(false);
    // 值没变就不写盘：重复点当前 tab 时省一次「读-合并-写」；
    // 启动回填（persist:false）只更新内存值，不会「一打开就写一次盘」。
    if (changed && (!opts || opts.persist !== false)) {
      persistPref("main_active_tab", key);
    }
    // 分步加载：切到哪一页，才准备哪一页（首次才真正干活）。
    prepareTab(key);
  }

  /* 启动时按 main_active_tab 回到上次那个主 tab（没记过 / 失效 → 设备指令）。
     必须在 onBooted 里 renderCommands 之后调用：切到「性能监控」时要按已勾选的
     设备渲染目标设备条，切到「设备指令」时指令卡得已经画好。 */
  function restoreMainTab(key) {
    if (typeof key !== "string" || !key) return;
    if (mainTabKeys().indexOf(key) === -1) return;   // 失效就保持 HTML 默认（设备指令）
    if (key === mainActiveTab) {
      // 已经是当前页（首次启动的默认页「设备指令」就是这种情况）：
      // 仍要 prepare —— 它可能在 TAB_PREPARE 里登记了活。
      prepareTab(key);
      return;
    }
    switchMainTab(key, { persist: false });
  }

  /* ---- 顶部主 tab 长按拖动排序（与工具区子 tab 同一套手势）---- */
  // 每张主 tab 左侧注入拖拽手柄（两列圆点），但长按绑在整颗按钮上——点哪都能拖。
  function injectMainTabGrips() {
    mainTabKeys().forEach((k) => {
      const btn = mainTabBtn(k);
      if (!btn || btn.querySelector(".tool-grip")) return;
      const grip = document.createElement("span");
      grip.className = "tool-grip";
      grip.setAttribute("aria-hidden", "true");
      grip.title = "长按拖动以调整页签顺序";
      grip.innerHTML = TOOL_GRIP_SVG;
      btn.insertBefore(grip, btn.firstChild);
    });
  }

  function mainTabBtn(key) {
    return els.tabs.querySelector('.tab-btn[data-tab="' + key + '"]');
  }
  function mainTabPane(key) {
    return document.querySelector('.tab-area > section.tab[data-tab="' + key + '"]');
  }

  function loadMainTabOrder(raw) {
    mainTabOrder = String(raw || "").split(",").map((s) => s.trim()).filter(Boolean);
  }

  /* 按给定 key 顺序重排主 tab 按钮 + 对应面板（始终一一对应）。 */
  function reorderMainTabs(keys) {
    if (!els.tabs) return;
    const area = document.querySelector(".tab-area");
    keys.forEach((k) => {
      const btn = mainTabBtn(k), pane = mainTabPane(k);
      if (btn) els.tabs.appendChild(btn);   // 追加到 slider 之后，slider 仍在最前
      if (pane && area) area.appendChild(pane);
    });
  }

  /* 按保存顺序重排（启动时 / 拖动结束后）。不在顺序表里的补到末尾——以页面上
     真实存在的按钮 ∪ 面板为准，将来加一项只改 index.html 就能自动纳入。 */
  function applyMainTabOrder() {
    if (!els.tabs || !mainTabOrder.length) return;
    const keys = [];
    const add = (k) => { if (k && keys.indexOf(k) === -1) keys.push(k); };
    mainTabKeys().forEach(add);
    document.querySelectorAll(".tab-area > section.tab").forEach((s) => add(s.dataset.tab));
    if (!keys.length) return;
    const seen = new Set();
    const order = [];
    mainTabOrder.forEach((k) => {
      if (keys.indexOf(k) !== -1 && !seen.has(k)) { order.push(k); seen.add(k); }
    });
    keys.forEach((k) => { if (!seen.has(k)) order.push(k); });
    reorderMainTabs(order);
    moveTabSlider(false);   // 按钮顺序变了，滑动指示器瞬时归位到 active 按钮
  }

  function saveMainTabOrder() {
    if (!els.tabs) return;
    mainTabOrder = Array.from(els.tabs.querySelectorAll(".tab-btn"))
      .map((b) => b.dataset.tab);
    persistPref("main_tab_order", mainTabOrder.join(","));
  }

  function beginMainTabDrag() {
    const d = mainTabDrag;
    if (!d) return;
    d.timer = null; d.active = true;
    d.tab.classList.add("is-dragging");
    document.body.classList.add("tool-sorting");
  }
  function endMainTabDrag() {
    const d = mainTabDrag; mainTabDrag = null;
    if (!d) return;
    if (d.timer) { clearTimeout(d.timer); d.timer = null; }
    d.tab.classList.remove("is-dragging");
    document.body.classList.remove("tool-sorting");
  }

  function onMainTabPointerDown(ev) {
    if (ev.button !== undefined && ev.button !== 0) return;   // 只认左键
    if (mainTabDrag) endMainTabDrag();
    const btn = ev.target.closest && ev.target.closest(".tab-btn");
    if (!btn) return;
    mainTabDrag = {
      tab: btn, x: ev.clientX || 0, y: ev.clientY || 0, active: false,
      prev: mainTabKeys(),
      timer: setTimeout(beginMainTabDrag, TOOL_LONGPRESS_MS),
    };
  }
  function onMainTabPointerMove(ev) {
    const d = mainTabDrag;
    if (!d) return;
    const x = ev.clientX || 0, y = ev.clientY || 0;
    if (!d.active) {
      if (Math.abs(x - d.x) > TOOL_DRAG_SLOP || Math.abs(y - d.y) > TOOL_DRAG_SLOP) {
        endMainTabDrag();
      }
      return;
    }
    if (ev.cancelable) ev.preventDefault();
    const hit = (document.elementFromPoint ? document.elementFromPoint(x, y) : null);
    const over = hit && hit.closest ? hit.closest(".tab-btn") : null;
    if (!over || !els.tabs || over === d.tab) return;
    // 主 tab 单行排列：按水平中线判断插前/插后（跨行兜底同子 tab 逻辑）。
    const r = over.getBoundingClientRect();
    const cy = ev.clientY || 0;
    const sameRow = Math.abs(cy - (r.top + r.height / 2)) < r.height / 2;
    const after = sameRow
      ? x > r.left + r.width / 2
      : cy > r.top + r.height / 2;
    // 排除 .tab-slider：它是绝对定位的装饰浮层，不能参与 FLIP 位移。
    animateReorder(els.tabs, d.tab, () => {
      els.tabs.insertBefore(d.tab, after ? over.nextSibling : over);
    }, ".tab-slider");
  }
  function onMainTabPointerUp() {
    const d = mainTabDrag;
    if (!d) return;
    if (!d.active) { endMainTabDrag(); return; }   // 短按 = 普通切换，交给 click
    const tab = d.tab;
    endMainTabDrag();
    mainTabClickGuard = Date.now() + 350;
    saveMainTabOrder();
    // 按钮顺序拖动中已就位；这里只按按钮当前顺序同步面板，不再搬按钮，避免打断落位动画。
    const area = document.querySelector(".tab-area");
    if (area) {
      Array.from(els.tabs.querySelectorAll(".tab-btn")).forEach((b) => {
        const p = mainTabPane(b.dataset.tab);
        if (p) area.appendChild(p);
      });
    }
    moveTabSlider(false);   // 重排后指示器归位到 active 按钮
    restoreMainTabFocus(tab);
    pushStatus("info", "✓ 页签顺序已保存（长按页签可再次调整）");
  }

  /* 重排后把焦点还给某颗主 tab（appendChild 移动节点会丢焦点，延后一帧再聚焦）。 */
  function restoreMainTabFocus(tab) {
    if (!tab) return;
    const doFocus = () => {
      if (!tab.isConnected) return;
      const cur = document.activeElement;
      if (cur && cur !== document.body) return;
      tab.focus();
    };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(doFocus);
    else setTimeout(doFocus, 0);
  }

  /* 拖动中按 Esc 取消：顺序还原成按下前，且不落盘。 */
  function cancelMainTabDrag() {
    const d = mainTabDrag;
    if (!d || !d.active) return false;
    const prev = d.prev || [];
    const tab = d.tab;
    endMainTabDrag();
    if (prev.length) {
      reorderMainTabs(prev);
      moveTabSlider(false);
    }
    restoreMainTabFocus(tab);
    mainTabClickGuard = Date.now() + 350;
    pushStatus("info", "已取消页签顺序调整");
    return true;
  }

  let _mainTabDragBound = false;
  function bindMainTabDrag() {
    injectMainTabGrips();
    if (!els.tabs) return;
    els.tabs.addEventListener("pointerdown", onMainTabPointerDown);
    if (_mainTabDragBound) return;
    _mainTabDragBound = true;
    window.addEventListener("pointermove", onMainTabPointerMove, { passive: false });
    window.addEventListener("pointerup", onMainTabPointerUp);
    window.addEventListener("pointercancel", () => endMainTabDrag());
    window.addEventListener("blur", () => endMainTabDrag());
    window.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && cancelMainTabDrag()) ev.preventDefault();
    });
    window.addEventListener("contextmenu", (ev) => {
      if (mainTabDrag && mainTabDrag.active) ev.preventDefault();
    });
  }

  /* ---------------- UI 绑定 ---------------- */
  function bindUI() {
    // 采用原生标题栏（含 min/max/close），不再自绘窗口按钮与 Win32 拖拽。
    // （遗留代码随 v2026.0908.2228 清理，见 README。）
    renderTicker();          // 空态提示，先把跑马灯填上占位文案

    // tab 切换（实际切换收在 switchMainTab，启动恢复与点击走同一条路径）
    els.tabs.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        // 长按拖动刚结束会紧随一个 click：此时已换位，若再切换就跳回原页签，
        // 故用 mainTabClickGuard 压制这次 click（与工具子 tab 同思路）。
        if (mainTabClickGuard && Date.now() < mainTabClickGuard) return;
        switchMainTab(btn.dataset.tab);
      });
    });
    // 主题切换（深 / 浅 / 随系统）：点击即对应当前模式套色并落盘 + 联动原生标题栏
    if (els.themeSwitch) {
      els.themeSwitch.querySelectorAll(".theme-opt").forEach((b) => {
        b.addEventListener("click", () => setTheme(b.dataset.themeMode));
      });
    }
    // 设备指令
    // 设备刷新：防连点 + finally 兜底恢复（后端即使不返回，按钮也不会永久锁死）
    els.btnRefresh.addEventListener("click", async () => {
      if (!els.btnRefresh || els.btnRefresh.disabled) return;
      els.btnRefresh.disabled = true;
      markBtnBusy(els.btnRefresh, true);
      try {
        const res = await callApi(api.refresh_devices());
        // 后端返回 running=true 表示已有刷新在进行（boot() 首轮刷新 / 自动轮询撞上）
        if (res && res.running) {
          pushStatus("info", "ℹ 设备刷新正在进行中，完成后列表会自动更新");
        }
      } finally {
        els.btnRefresh.disabled = false;
        markBtnBusy(els.btnRefresh, false);
      }
    });
    els.btnAll.addEventListener("click", () => callApi(api.toggle_all()));
    // ---------- 指令台工作区（子 tab）----------
    // 默认工作区就是 HTML 里那套面板：注册后由 bindWorkspace 统一绑事件，
    // 与后来克隆出来的工作区走完全相同的代码路径（不留「第 1 个 tab 和别的
    // tab 行为不一致」这种分叉）。原先散在这里的指令台绑定因此整体移了过去。
    registerWs("w1", "工作区 1", $("cmd-ws-w1"));
    if (els.btnWsAdd) els.btnWsAdd.addEventListener("click", () => addWorkspace());
    els.btnClearStatus.addEventListener("click", () => callApi(api.clear_status()));
    // 命令增删改：新建 / 保存 / 取消 / 删除 / 快捷键
    els.cmdEditSave.addEventListener("click", saveCmdEdit);
    els.cmdEditCancel.addEventListener("click", closeCmdEdit);
    els.cmdEditClose.addEventListener("click", closeCmdEdit);
    els.cmdEditDelete.addEventListener("click", () => {
      const id = els.cmdEdit.dataset.id;
      if (id) { const c = allCommands.find((x) => x.id === id); if (c) deleteCmd(c); }
      closeCmdEdit();
    });
    els.cmdEditName.addEventListener("keydown", (e) => { if (e.key === "Enter") saveCmdEdit(); });
    els.cmdEditCmds.addEventListener("keydown", (e) => { if (e.key === "Escape") closeCmdEdit(); });
    // 标签模糊下拉：输入/聚焦刷新候选，上下键移动、回车采纳、Esc 收起。
    els.cmdEditLabels.addEventListener("input", refreshLabelSuggest);
    els.cmdEditLabels.addEventListener("focus", () => {
      if (!labelSuggestSuppressFocus) refreshLabelSuggest();
    });
    els.cmdEditLabels.addEventListener("blur", () => setTimeout(hideLabelSuggest, 120));
    els.cmdEditLabels.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { hideLabelSuggest(); return; }
      if (els.cmdLabelSuggest.hidden) return;
      if (e.key === "ArrowDown") { e.preventDefault(); moveLabelSuggest(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); moveLabelSuggest(-1); }
      else if (e.key === "Enter") {
        e.preventDefault();
        const pick = labelSuggestItems[labelSuggestIdx >= 0 ? labelSuggestIdx : 0];
        if (pick) applyLabelSuggest(pick);
      }
    });
    // 配色：dataset 记录「是否真的设置过」。取色器总有一个值，不能把
    // 「没设置」与「设置成了默认色」混为一谈；点「默认」才清掉自定义色。
    const bindColor = (input, reset, key) => {
      input.addEventListener("input", () => {
        els.cmdEdit.dataset[key] = cmdColor(input.value);
        reset.disabled = !els.cmdEdit.dataset[key];
      });
      reset.addEventListener("click", () => {
        els.cmdEdit.dataset[key] = "";
        input.value = key === "bg"
          ? themeColor("--surface-2", "#161e29")
          : themeColor("--text-2", "#b9c8d8");
        reset.disabled = true;
      });
    };
    bindColor(els.cmdEditBg, els.cmdEditBgReset, "bg");
    bindColor(els.cmdEditFg, els.cmdEditFgReset, "fg");
    // 命令导入 / 导出（备份 & 分享）
    // 导入：优先用后端原生文件对话框（默认定位到程序目录，见 import_commands_dialog）；
    // 若运行环境不支持该 API，则降级为浏览器原生 <input type=file>（无默认定位）。
    els.cmdImport.addEventListener("click", importCmdFromDialog);
    els.cmdImportFile.addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0];
      if (f) importCmdFromFile(f);
      e.target.value = "";   // 允许重复导入同一文件
    });
    els.cmdExport.addEventListener("click", exportCmd);
    els.cmdExportClose.addEventListener("click", closeCmdExport);
    els.cmdExportClose2.addEventListener("click", closeCmdExport);
    els.cmdExportCopy.addEventListener("click", copyExport);
    els.cmdExportSave.addEventListener("click", saveExportFile);
    els.cmdExportModal.addEventListener("click", (e) => {
      if (e.target === els.cmdExportModal) closeCmdExport();
    });
    // 状态信息复制（弹窗内）
    els.btnCopyStatus.addEventListener("click", copyStatus);
    // logcat
    els.lcStart.addEventListener("click", async () => {
      const s = firstSelected(); if (!s) return pushStatus("warn", "请先勾选设备");
      lcSerial = s;
      refreshLcPackages();
      // 后端可能因「已在监控中 / 设备不可用」返回 ok:false：此时必须回滚按钮态，
      // 否则界面永远停在「采集中」、开始按钮被锁死，用户无从恢复。
      markBtnBusy(els.lcStart, true);
      const res = await startLc();
      markBtnBusy(els.lcStart, false);
      if (!res || res.ok === false) {
        pushStatus("err", "⚠ 监控未能启动"
          + (res && res.reason ? "（" + res.reason + "）" : ""));
        els.lcStatus.textContent = "空闲"; setLcRunning(false);
        return;
      }
      // 立即置为采集中：不必等后端事件回传，避免点了没反应的观感
      els.lcStatus.textContent = "采集中…"; setLcRunning(true);
      lcDropping = false;   // 新会话开门：放行后续 append（running 事件也会再兜一次）
    });
    els.lcStop.addEventListener("click", () => {
      callApi(api.logcat_stop(lcSerial));
      // 立刻停掉前端渲染机：待渲染队列深时（上限 20000 行）若不清，帧循环
      // 会继续滚很久 —— 「点了停止，程序要很久才停下来」的直接原因。
      clearLcQueue();
      lcDropping = true;    // 在途的 append 属于已结束会话，丢弃
      els.lcStatus.textContent = "空闲"; setLcRunning(false);
    });
    els.lcClear.addEventListener("click", () => {
      // 未选设备时 lcSerial 为 null，直接写 lcBuffers[null] 会留下垃圾键
      if (!lcSerial) return pushStatus("warn", "请先开始监控并选择设备");
      // 基线口径与后端 clear 事件一致（见 _resetLcBuf）：记下清空前的累计值，
      // 后续计数从零起算，而不是被下一条 append 的会话累计值冲回旧数字。
      lcBuffers[lcSerial] = _resetLcBuf(lcBuffers[lcSerial]);
      renderLogcat();
      callApi(api.logcat_clear(lcSerial));
    });
    // 日志右键菜单（选中复制 / 复制该行）：依赖 els.lcView，绑一次即可
    initLcContextMenu();
    // 关键字输入防抖：每敲一个字都全量重建 DOM 会明显卡顿（与
    // core/constants.LOGCAT_RERENDER_DEBOUNCE_MS 同值）。级别/仅异常是离散操作，
    // 立即生效，不防抖。关键字同时落盘（防抖末尾存一次，别每敲一个字写盘）。
    els.lcFilter.addEventListener("input", () => {
      // clear-x 随输入即时显隐（不塞进防抖里，否则删空后 × 要等 250ms 才消失）
      syncLcFilterClear();
      if (lcFilterTimer !== null) clearTimeout(lcFilterTimer);
      lcFilterTimer = setTimeout(() => {
        lcFilterTimer = null;
        persistPref("lc_keyword", els.lcFilter.value);
        // 表达式里可能刚出现/改掉 pkg:（这是唯一需要异步解析的字段）
        lcRefreshPkgPids();
        syncLcPkgTimer();
        // 手工改过关键词：与已选预设不再一致时把下拉置空（全维度比较）
        syncPresetSelection();
        if (lcSerial) renderLogcat();
      }, LC_DEBOUNCE_MS);
    });
    // 预设：选中即应用；手改表达式后若与预设不再一致，下拉自动回到「（无）」，
    // 否则界面会显示「当前是预设 A」而实际过滤条件已经变了。
    if (els.lcPreset) els.lcPreset.addEventListener("change", applyLcPreset);
    if (els.lcPresetSave) els.lcPresetSave.addEventListener("click", saveLcPreset);
    if (els.lcPresetDel) els.lcPresetDel.addEventListener("click", deleteLcPreset);
    // 过滤框 clear-x：清空表达式并立即应用（走统一同步路径）。
    if (els.lcFilterClear) els.lcFilterClear.addEventListener("click", () => {
      els.lcFilter.value = "";
      triggerLcFilter();
      els.lcFilter.focus();
    });
    // 预设下拉 clear-x：只置空「选择」，不动过滤框——清除的是这次选中关系，
    // 当前过滤表达式仍继续生效（与「取消选预设」语义一致）。
    if (els.lcPresetClear) els.lcPresetClear.addEventListener("click", () => {
      selectLcPreset("");
    });
    els.lcLevels.addEventListener("change", () => {
      persistPref("lc_levels", levelsOf(els.lcLevels));
      syncPresetSelection();
      if (lcSerial) renderLogcat();
    });
    els.lcOnlyExc.addEventListener("change", () => {
      persistPref("lc_only_exc", !!els.lcOnlyExc.checked);
      syncPresetSelection();
      if (lcSerial) renderLogcat();
    });
    // 「按包」可搜索下拉：交互同性能监控「应用包名」（搜索 / 点选 / 回车手输），
    // 选中后的 pid:/pkg: 写入逻辑见 applyLcPkg，与原 select change 完全一致。
    bindLcPkgPicker();
    // 自动滚动 / 缓冲区：自动滚动只影响滚动位置，但同时决定视图是否裁剪。
    els.lcAuto.addEventListener("change", () => {
      persistPref("lc_autoscroll", !!els.lcAuto.checked);
      // 取消勾选时，若视图此前已被实时裁剪（节点数顶到 LC_VIEW_MAX），用完整
      // 缓冲重建一次，把还在内存里的历史行补回界面；否则用户只能回看到最近
      // 3000 行，仍会觉得「旧日志被清掉了」。
      if (!els.lcAuto.checked && lcSerial
          && els.lcView && els.lcView.childElementCount >= LC_VIEW_MAX) {
        renderLogcat();
      }
    });
    els.lcBuf.addEventListener("change", () => persistPref("lc_buffer", els.lcBuf.value));
    els.lcCapZipstop.addEventListener("change", () => {
      persistPref("lc_cap_zipstop", !!els.lcCapZipstop.checked);
    });
    els.lcCapLevels.addEventListener("change", () => {
      persistPref("lc_cap_levels", levelsOf(els.lcCapLevels));
    });
    els.lcCapStart.addEventListener("click", async () => {
      const s = firstSelected(); if (!s) return pushStatus("warn", "请先勾选设备");
      lcCapSerial = s;   // 记下抓取目标：停止时必须停这一台，不能用当前监控设备
      // 启动要 adb 建进程 + 打开文件；先给「启动中」转圈，running 事件到达后收掉。
      // 不立刻禁用：后端 already_running / 启动失败时不会有 running 事件，
      // 禁用后按钮就再也点不动了；重复点由后端幂等拒绝。
      markBtnBusy(els.lcCapStart, true);
      // 级别过滤：V/D/I/W/E/F 全勾（默认）= 全量抓取；只勾一部分则只落盘
      // 对应级别的行（非 threadtime 格式行始终原样写盘，避免丢元信息）
      const res = await callApi(api.logcat_capture_start(s, saveDir(), buffers(), levelsOf(els.lcCapLevels)));
      if (!res || res.ok === false) markBtnBusy(els.lcCapStart, false);
    });
    els.lcCapStop.addEventListener("click", async () => {
      const s = lcCapSerial || lcSerial;
      if (!s) return pushStatus("warn", "当前没有正在抓取的设备");
      // 停止要等进程收尾 + 可能打包，秒级；在 stopped / zipped / error 事件里收掉转圈。
      els.lcCapStop.disabled = true;
      markBtnBusy(els.lcCapStop, true);
      const res = await callApi(api.logcat_capture_stop(s, els.lcCapZipstop.checked));
      if (!res || res.ok === false) {
        markBtnBusy(els.lcCapStop, false);
        els.lcCapStop.disabled = !lcCapRunning;
      }
    });
    // 「打开目录」只在「工具」页保留一处：三个保存目录输入是同一份配置、实时
    // 镜像（见下方 input/change 同步），此前工具/Logcat/文件三页各挂一个按钮，
    // 点的是同一个 open_save_dir(saveDir())，属重复入口。需要翻目录时去工具页，
    // 或点性能页「报告目录」。
    els.toolOpen.addEventListener("click", () => callApi(api.open_save_dir(saveDir())));
    if (els.configDirOpen) {
      els.configDirOpen.addEventListener("click", () => callApi(api.open_save_dir(saveDir())));
    }
    // 「选择」：弹出系统文件夹对话框代替手动输入路径（同样只在工具页保留入口）
    // 三档结果必须分开处理：选中 → 写输入框并落盘；取消 → 静默（不打扰）；
    // 打不开 → 必须说一句。旧实现把后两者都当「取消」吞掉，于是按钮点下去
    // 毫无反应 —— 用户只能反复点，还以为程序卡了。
    // 点击瞬间先禁用：Windows 上首次弹对话框要几百毫秒，没有反馈会被当成没点上。
    [["toolPick", els.toolDir], ["configDirPick", els.configDir]]
      .forEach(([key, input]) => {
        if (!els[key] || !input) return;
        els[key].addEventListener("click", async () => {
          const btn = els[key];
          if (btn.disabled) return;
          btn.disabled = true;
          markBtnBusy(btn, true);
          try {
            const res = await callApi(api.select_save_dir((input.value || "").trim()));
            if (res && res.ok && res.path) {
              input.value = res.path;
              // 复用现有 change 逻辑：镜像到另两处输入 + 落盘 + 状态提示
              input.dispatchEvent(new window.Event("change", { bubbles: true }));
            } else if (res && res.reason === "unsupported") {
              pushStatus("warn",
                "当前环境无法弹出文件夹选择框，请直接输入保存目录路径");
            }
            // cancelled：用户自己取消，不提示；error：后端已播报原因，不重复
          } finally {
            markBtnBusy(btn, false);
            btn.disabled = false;
          }
        });
      });
    // 截图开关「同步至粘贴板」：布尔值直接随截图动作下发（即时生效，不依赖
    // settings.json 是否写成功），同时落盘到 settings.json 供下次启动沿用。
    els.toolShot.addEventListener("click", async () => {
      // 截图 = 设备采集 + USB 传输 + 落盘（+剪贴板解码），耗时以秒计。按钮
      // 不禁用的话，用户等待中会连点、或以为"点了没反应"。点击即禁用给出
      // 「进行中」反馈；完成后由后端 shot_state(running=false) 恢复。后端
      // 直接拒绝（未勾选设备）或桥接异常时按调用结果就地恢复——绝不把
      // 按钮永久锁死。
      if (els.toolShot.disabled) return;
      els.toolShot.disabled = true;
      markBtnBusy(els.toolShot, true);
      const res = await callApi(api.screenshot(
        null, !!(els.shotClipboard && els.shotClipboard.checked),
        !!(els.shotSaveFile && els.shotSaveFile.checked)));
      if (!res || res.ok === false) syncToolButtons();
    });
    if (els.shotClipboard) {
      els.shotClipboard.addEventListener("change", () => {
        persistPref("shot_to_clipboard", !!els.shotClipboard.checked);
      });
    }
    if (els.shotSaveFile) {
      els.shotSaveFile.addEventListener("change", () => {
        persistPref("shot_save_file", !!els.shotSaveFile.checked);
      });
    }
    // 录屏各开关一律即时记忆（config.json），下次启动沿用以往配置。
    // 同步 logcat 不再给级别 / 缓冲区逐项勾选，只留「录制中收窄」一个总开关：
    // 默认**不勾选**（全量 -b all + 全级别），保证开发拿到的配套日志完整；
    // `-T 1` 已避免录制开始回放历史缓冲，v41 音频时钟直驱对帧率波动鲁棒。
    // 只有车机被实时日志明显拖慢时才由用户显式勾选收窄（设备端丢 V/D 与
    // events/radio/kernel，事后无法补回；界面有常驻警示说明）。
    [["recLogcat", "rec_logcat"], ["recLogcatNarrow", "rec_logcat_narrow"],
     ["recMic", "rec_mic"], ["recZip", "rec_zip"],
     ["recPointerLocation", "rec_pointer_location"],
     ["recShowTouches", "rec_show_touches"]].forEach(([el, key]) => {
      if (els[el]) els[el].addEventListener("change", () => persistPref(key, !!els[el].checked));
    });
    // 「操作结束后自动打开文件夹」两级开关：全局总闸 + 各功能页分项，即时落盘。
    [["autoOpenDir", "auto_open_dir"], ["autoOpenShot", "auto_open_shot"],
     ["autoOpenRec", "auto_open_rec"], ["autoOpenDownload", "auto_open_download"],
     ["autoOpenCapture", "auto_open_capture"], ["autoOpenDiag", "auto_open_diag"]]
      .forEach(([el, key]) => {
        if (els[el]) els[el].addEventListener("change", () => persistPref(key, !!els[el].checked));
      });
    // 工具区子 tab：点击切换 + 长按拖动排序（与指令卡同一套长按手势）
    bindToolSubtabs();
    bindToolTabDrag();
    // 顶部主 tab：长按拖动排序（与工具区子 tab 同一套手势）
    bindMainTabDrag();
    // Logcat 子 tab：落盘抓取 / 实时监控（顺序固定，无需拖动排序）
    bindLcSubtabs();
    // ---- 应用安装（APK）----
    if (els.apkPick) els.apkPick.addEventListener("click", pickApk);
    // 应用管理
    if (els.appmgrLoad) els.appmgrLoad.addEventListener("click", loadAppmgrPackages);
    if (els.appmgrSearch) els.appmgrSearch.addEventListener("input", renderAppmgrList);
    if (els.appmgrSystem) els.appmgrSystem.addEventListener("change", loadAppmgrPackages);
    // Monkey 压力测试
    [["monkeyModeApp"], ["monkeyModeAll"],
     ["monkeyModeWhite"], ["monkeyModeBlack"]].forEach(([k]) => {
      if (els[k]) els[k].addEventListener("change", () => {
        syncMonkeyMode(); renderMonkeyPicked(); saveMonkeySettings();
        maybeAutoLoadMonkeyPackages();   // 从全系统切回需选包模式时补自动读取
      });
    });
    if (els.monkeyLoad) els.monkeyLoad.addEventListener("click", loadMonkeyPackages);
    // 全选 / 取消全选：只作用于当前搜索过滤出的可见应用，避免误选被过滤项。
    if (els.monkeySelectAll) els.monkeySelectAll.addEventListener("click", () => {
      const q = String(els.monkeySearch ? els.monkeySearch.value : "").trim().toLowerCase();
      const shown = monkeyPackages.filter((p) => !q || p.toLowerCase().indexOf(q) >= 0);
      if (!shown.length) return;
      const allChecked = shown.every((p) => monkeySelected.indexOf(p) >= 0);
      if (allChecked) {
        monkeySelected = monkeySelected.filter((p) => shown.indexOf(p) < 0);
      } else {
        shown.forEach((p) => { if (monkeySelected.indexOf(p) < 0) monkeySelected.push(p); });
      }
      renderMonkeyList();
      renderMonkeyPicked();
      saveMonkeySettings();
    });
    if (els.monkeySystem) {
      els.monkeySystem.addEventListener("change", () => {
        saveMonkeySettings();
        loadMonkeyPackages();
      });
    }
    if (els.monkeySearch) els.monkeySearch.addEventListener("input", renderMonkeyList);
    // 设置项落盘：复选框 / 下拉 / 数字框 change 立即保存，文本 / 数字输入 input
    // 走 300ms 防抖；事件数 / 时长的 input 还要保持互斥联动与高亮。
    if (els.monkeyEvents) {
      els.monkeyEvents.addEventListener("input", () => {
        syncMonkeyRunMode("events"); scheduleSaveMonkeySettings();
      });
      els.monkeyEvents.addEventListener("change", saveMonkeySettings);
    }
    if (els.monkeyMinutes) {
      els.monkeyMinutes.addEventListener("input", () => {
        syncMonkeyRunMode("minutes"); scheduleSaveMonkeySettings();
      });
      els.monkeyMinutes.addEventListener("change", saveMonkeySettings);
    }
    [["monkeyThrottle"], ["monkeySeed"]].forEach(([k]) => {
      const el = els[k];
      if (!el) return;
      el.addEventListener("input", scheduleSaveMonkeySettings);
      el.addEventListener("change", saveMonkeySettings);
    });
    if (els.monkeyVerbose) els.monkeyVerbose.addEventListener("change", saveMonkeySettings);
    if (els.monkeyLogcat) els.monkeyLogcat.addEventListener("change", saveMonkeySettings);
    if (els.monkeyStatusDump) els.monkeyStatusDump.addEventListener("change", saveMonkeySettings);
    MONKEY_PCT_KEYS.forEach(([elKey]) => {
      const el = els[elKey];
      if (!el) return;
      el.addEventListener("input", scheduleSaveMonkeySettings);
      el.addEventListener("change", saveMonkeySettings);
    });
    [["monkeyIgnoreCrashes"], ["monkeyIgnoreTimeouts"], ["monkeyIgnoreSecurity"],
     ["monkeyMonitorNative"]].forEach(([k]) => {
      if (els[k]) els[k].addEventListener("change", saveMonkeySettings);
    });
    syncMonkeyRunMode();   // 初始化高亮：按 HTML 初值（事件数 1000）标记
    if (els.monkeyStart) els.monkeyStart.addEventListener("click", startMonkey);
    if (els.monkeyStop) els.monkeyStop.addEventListener("click", stopMonkey);
    if (els.monkeyExport) els.monkeyExport.addEventListener("click", exportMonkeyReport);
    syncMonkeyMode();
    renderMonkeyPicked();
    if (els.apkInstall) els.apkInstall.addEventListener("click", installApk);
    // 三个安装选项即时落盘（与截图/录屏开关同一套语义：改完下次启动沿用）
    [["apkReplace", "apk_replace"], ["apkDowngrade", "apk_downgrade"],
     ["apkGrant", "apk_grant"]].forEach(([el, key]) => {
      if (els[el]) els[el].addEventListener("change", () => persistPref(key, !!els[el].checked));
    });
    // ---- 诊断包 ----
    if (els.diagCollect) els.diagCollect.addEventListener("click", collectDiag);
    if (els.diagLogcat) {
      els.diagLogcat.addEventListener("change", () => {
        persistPref("diag_with_logcat", !!els.diagLogcat.checked);
        // 不勾 logcat 时行数无意义：灰掉而不是隐藏（隐藏会让下面的按钮左右跳）
        if (els.diagLines) els.diagLines.disabled = !els.diagLogcat.checked;
      });
    }
    if (els.diagLines) {
      els.diagLines.addEventListener("change", () => {
        const n = Number(els.diagLines.value) || 0;
        if (n > 0) persistPref("diag_logcat_lines", n);
      });
    }
    // ---- 元素审查 ----
    bindUiInspector();
    // ---- 无线调试（Wi-Fi ADB）----
    if (els.btnWifi) els.btnWifi.addEventListener("click", wifiOpen);
    if (els.wifiClose) els.wifiClose.addEventListener("click", wifiClose);
    if (els.wifiClose2) els.wifiClose2.addEventListener("click", wifiClose);
    if (els.wifiConnect) els.wifiConnect.addEventListener("click", wifiConnect);
    if (els.wifiTcpip) els.wifiTcpip.addEventListener("click", wifiTcpip);
    if (els.wifiAddr) {
      els.wifiAddr.addEventListener("keydown", (e) => {
        if (e.key === "Enter") wifiConnect();
        if (e.key === "Escape") wifiClose();
      });
    }
    if (els.wifiModal) {
      // 点背景关闭（与命令导出 / 阈值弹窗同一手感）
      els.wifiModal.addEventListener("click", (e) => {
        if (e.target === els.wifiModal) wifiClose();
      });
    }
    // ---- 设备信息 ----
    if (els.devinfoClose) els.devinfoClose.addEventListener("click", closeDevInfo);
    if (els.devinfoClose2) els.devinfoClose2.addEventListener("click", closeDevInfo);
    if (els.devinfoRefresh) els.devinfoRefresh.addEventListener("click", loadDeviceInfo);
    if (els.devinfoCopy) els.devinfoCopy.addEventListener("click", copyDevInfo);
    if (els.devinfoProps) els.devinfoProps.addEventListener("click", toggleDevInfoProps);
    if (els.devinfoScreen) els.devinfoScreen.addEventListener("click", toggleDevInfoScreen);
    if (els.devinfoModal) {
      els.devinfoModal.addEventListener("click", (e) => {
        if (e.target === els.devinfoModal) closeDevInfo();
      });
    }
    // ---- 投屏（scrcpy）----
    if (els.toolScrcpy) {
      els.toolScrcpy.addEventListener("click", async () => {
        // 先在途禁用：scrcpy 启动要等 START_SETTLE 确权，连点会开出重复窗口
        els.toolScrcpy.disabled = true;
        markBtnBusy(els.toolScrcpy, true);
        setScrcpyState("", "启动中…");
        const res = await callApi(api.scrcpy_start(null));
        if (res && res.ok) {
          const n = (res.started || []).length, s = (res.skipped || []).length;
          setScrcpyState("ok", (n ? "已开启 " + n + " 个投屏窗口" : "已在投屏中")
                              + (s ? "（" + s + " 台已在投屏）" : ""), res.path || "");
        } else if (res && res.reason === "scrcpy_not_found") {
          setScrcpyState("err", res.note || "未找到 scrcpy", res.note || "");
        } else if (res && res.reason === "no_device") {
          setScrcpyState("err", "请先在左侧勾选受控设备");
        } else if (res && res.failed && res.failed.length) {
          setScrcpyState("err", res.failed[0].serial + "：" + res.failed[0].reason);
        } else if (res) {
          setScrcpyState("err", "投屏未启动");
        }
        markBtnBusy(els.toolScrcpy, false);
        syncToolButtons();   // 恢复按钮可用性（无受控设备时仍保持禁用）
      });
    }
    if (els.scrcpyDetect) {
      els.scrcpyDetect.addEventListener("click", () => probeScrcpy());
    }
    if (els.scrcpyPath) {
      // 失焦 / 回车时落盘并立即重新探测：用户填完路径就能马上看到是否可用
      els.scrcpyPath.addEventListener("change", async () => {
        const v = (els.scrcpyPath.value || "").trim();
        persistPref("scrcpy_path", v);
        await probeScrcpy();
      });
    }
    probeScrcpy();

    // ---- 备用投屏（没装 scrcpy 时：screenrecord 管道 → 低帧率预览）----
    if (els.toolMirror) {
      els.toolMirror.addEventListener("click", async () => {
        els.toolMirror.disabled = true;
        markBtnBusy(els.toolMirror, true);
        setMirrorState("", "启动中…");
        const res = await callApi(api.mirror_start(null, "pipe"));
        const label = { pipe: "播放器窗口（screenrecord）", snap: "低帧率预览（screencap）",
                        scrcpy: "scrcpy" };
        if (res && res.ok && res.started && res.started.length) {
          const snap = res.started.find((x) => x.mode === "snap");
          const names = res.started.map((x) => x.serial).join("、");
          setMirrorState("ok", "已投屏：" + names + " · "
            + res.started.map((x) => label[x.mode] || x.mode).join(" / "),
            "备用投屏已开启");
          // 只有低帧率预览是内嵌画面；管道投屏在独立播放器窗口里
          if (snap && snap.frame_url) {
            startMirrorPreview(snap.frame_url);
          } else {
            stopMirrorPreview();
            if (els.toolMirrorStop) els.toolMirrorStop.disabled = false;
          }
        } else if (res && res.reason === "no_device") {
          setMirrorState("err", "请先在左侧勾选受控设备");
        } else if (res && res.failed && res.failed.length) {
          setMirrorState("err", res.failed[0].serial + "：" + res.failed[0].reason);
        } else {
          setMirrorState("err", "投屏未启动");
        }
        markBtnBusy(els.toolMirror, false);
        syncToolButtons();
      });
    }
    if (els.toolMirrorStop) {
      els.toolMirrorStop.addEventListener("click", async () => {
        if (els.toolMirrorStop.disabled) return;
        els.toolMirrorStop.disabled = true;
        markBtnBusy(els.toolMirrorStop, true);
        stopMirrorPreview();
        await callApi(api.mirror_stop(null));
        markBtnBusy(els.toolMirrorStop, false);
        setMirrorState("", "已停止");
      });
    }
    // 参数落盘（数值先夹到合法区间，避免手填 0 帧率把后端轮询打满）
    if (els.mirrorSize) {
      els.mirrorSize.addEventListener("change", () =>
        persistPref("mirror_size", (els.mirrorSize.value || "").trim()));
    }
    // 夹取规则：填了数字就夹进合法区间（0 → 下限），没填/乱填才回默认值。
    // 若一律 `|| 默认`，用户填 0 会拿到默认值 2 而不是下限 1，和界面显示的
    // min/max 自相矛盾。
    const clampInt = (raw, lo, hi, dflt) => {
      const n = parseInt(raw, 10);
      return Math.min(hi, Math.max(lo, isNaN(n) ? dflt : n));
    };
    if (els.mirrorBitrate) {
      els.mirrorBitrate.addEventListener("change", () => {
        const n = clampInt(els.mirrorBitrate.value, 1, 50, 8);
        els.mirrorBitrate.value = String(n);
        persistPref("mirror_bitrate", n);
      });
    }
    if (els.mirrorFps) {
      els.mirrorFps.addEventListener("change", () => {
        const n = clampInt(els.mirrorFps.value, 1, 10, 2);
        els.mirrorFps.value = String(n);
        persistPref("mirror_fps", n);
      });
    }
    bindMirrorResize();
    bindShotPreviewResize();
    if (els.mirrorPlayerPath) {
      els.mirrorPlayerPath.addEventListener("change", async () => {
        const v = (els.mirrorPlayerPath.value || "").trim();
        persistPref("mirror_player_path", v);
        await probeMirror();
      });
    }
    probeMirror();

    // ---- 性能监控 ----
    if (els.perfStats) {
      els.perfStats.querySelectorAll(".perf-stat").forEach((card) => {
        const pick = () => setPerfMetric(card.dataset.metric, true);
        card.addEventListener("click", pick);
        card.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); }
        });
      });
    }
    if (els.perfStart) els.perfStart.addEventListener("click", startPerf);
    if (els.perfStop) els.perfStop.addEventListener("click", stopPerf);
    if (els.perfExport) els.perfExport.addEventListener("click", exportPerf);
    // 查看报告：导出后想翻看刚生成的报告时，一键打开报告所在目录（保存目录），
    // 不用回工具页再点「打开目录」。与「打开目录」同一套后端 open_save_dir。
    if (els.perfView) {
      els.perfView.addEventListener("click", () => {
        callApi(api.open_save_dir(saveDir()));
      });
    }
    // 监测项设置：勾选框变化只切 .on 高亮；保存才落盘并重建卡片/统计/曲线可见性
    if (els.perfMetricsBtn) els.perfMetricsBtn.addEventListener("click", openPerfMetricsModal);
    if (els.perfMetricsSave) els.perfMetricsSave.addEventListener("click", savePerfMetrics);
    if (els.perfMetricsCancel) els.perfMetricsCancel.addEventListener("click", closePerfMetricsModal);
    if (els.perfMetricsClose) els.perfMetricsClose.addEventListener("click", closePerfMetricsModal);
    if (els.perfMetricsReset) {
      els.perfMetricsReset.addEventListener("click", () => {
        renderPerfMetricsRows(Object.keys(PERF_METRICS));
        showPerfMetricsError("");
      });
    }
    if (els.perfMetricsModal) {
      els.perfMetricsModal.addEventListener("click", (e) => {
        if (e.target === els.perfMetricsModal) closePerfMetricsModal();   // 点遮罩关闭
      });
      els.perfMetricsModal.addEventListener("change", (e) => {
        const t = e.target;
        if (t && t.classList && t.classList.contains("pm-on")) {
          const row = t.closest(".pm-row");
          if (row) row.classList.toggle("on", t.checked);
        }
      });
    }
    if (els.perfThBtn) els.perfThBtn.addEventListener("click", openPerfThresholds);
    if (els.perfThSave) els.perfThSave.addEventListener("click", savePerfThresholds);
    if (els.perfThCancel) els.perfThCancel.addEventListener("click", closePerfThresholds);
    if (els.perfThClose) els.perfThClose.addEventListener("click", closePerfThresholds);
    if (els.perfThReset) {
      // 只改界面上的值，等用户点「保存」才落盘：误点一下就把自定义阈值清掉
      // 且无法撤销，是最容易招人骂的交互。
      els.perfThReset.addEventListener("click", () => {
        renderPerfThresholdRows(perfThItems.map((it) => Object.assign({}, it, {
          value: it["default"] === undefined ? null : it["default"],
        })));
        showPerfThError("");
      });
    }
    if (els.perfThModal) {
      els.perfThModal.addEventListener("click", (e) => {
        if (e.target === els.perfThModal) closePerfThresholds();   // 点遮罩关闭
      });
      // 取消勾选 = 关闭该项：数值框跟着置灰，避免「关着却还显示一个数字」
      els.perfThModal.addEventListener("change", (e) => {
        const t = e.target;
        if (t && t.classList && t.classList.contains("th-on")) {
          const row = t.closest(".th-row");
          if (row) row.classList.toggle("on", t.checked);
        }
      });
    }
    if (els.perfLegend) {
      // 图例项用事件委托：多设备时每次轮询都会重建图例节点，
      // 逐个绑定会在几秒内堆出成百上千个监听器。
      els.perfLegend.addEventListener("click", (e) => {
        const btn = e.target && e.target.closest ? e.target.closest(".perf-lg") : null;
        if (btn && btn.dataset.serial) focusPerf(btn.dataset.serial);
      });
    }
    if (els.perfInterval) {
      els.perfInterval.addEventListener("change", () => {
        const ms = clampInt(els.perfInterval.value, 200, 10000, 1000);
        els.perfInterval.value = String(ms);
        persistPref("perf_interval_ms", ms);
      });
    }
    bindPerfPkgPicker();
    bindPerfHover();
    renderPerfDev();
    updatePerfStats();
    queuePerfDraw();
    loadPerfThresholds();

    els.toolRec.addEventListener("click", async () => {
      if (recInFlight) return;      // 启动在途：按钮已禁用，这里再兜一道
      // 第 2 参（设备音频）固定 false：设备端 tinycap 需 root、机型差异大，未开放；
      // 第 3 参（电脑麦克风）跟随界面开关；第 7 参（logcat 级别）固定 null ——
      // 录屏配套 logcat 一律全量抓取，不做级别过滤。
      setRecInFlight(true);
      if (els.toolRec) els.toolRec.title = "正在启动录屏，请稍候…";
      /* 多台设备要各自拉起 screenrecord 并确认它真的活着（每台约 1.5 秒，
         已并行化），这段时间界面除了按钮变灰没有任何动静，用户很容易以为
         点空了又去点第二次。先落一条状态，说明正在进行什么。 */
      pushStatus("info", "▶ 正在启动录屏…");
      recBusRunning = false;   // 上一次会话的权威态作废：只认本次启动期间的事件
      recBusStarted = null;
      let res = null;
      try {
        /* 超时给足 120s（默认 15s 太短）：启动链路是「建 native 会话 → 拉起设备端
           screenrecord → 等首帧 → 开指针位置/触摸圆点 → 起 logcat」，真机实测
           8~23s，慢盘 / 车机首帧慢 / 首次 MF 初始化更久。用默认超时会在后端**已经
           录上**之后先报一条「请求超时（15s）」+「录屏未能启动」，界面与设备端
           状态就此分叉（真机日志：16:55:38 启动 → 16:55:53 超时 → 16:56:01
           后端成功）。后端每一步都有硬超时（麦克风 3s、首帧 6s/台），必然落定，
           120s 足够覆盖最坏情况；万一仍超时，下面按 rec_state 事件对账。 */
        res = await callApi(api.screen_record_start(
          null, false, !!(els.recMic && els.recMic.checked), saveDir(),
          els.recLogcat.checked, els.recZip.checked, null,
          !!els.recPointerLocation.checked, !!els.recShowTouches.checked,
          !!(els.recLogcatNarrow && els.recLogcatNarrow.checked)), 120);
      } finally {
        setRecInFlight(false);
        if (els.toolRec) els.toolRec.title = "";
      }
      if (!res) {
        /* 超时 / 调用异常：**后端可能只是慢**，绝不能一律判失败。
           若启动期间已收到 rec_state running=true，说明会话真的建起来了 ——
           以后端事件为准，把界面切到「录制中」，否则用户点停止会拿不到会话。 */
        if (recBusRunning) {
          pushStatus("info", "ℹ 启动较慢，但已在后台开始录制（可直接点「停止录制」）");
          setRecRunning(true, recBusStarted || undefined);
          return;
        }
        pushStatus("err", "⚠ 录屏未能启动（启动超时；若稍后状态栏出现「已开始同源录制」，"
          + "说明后端已在录制，请直接点「停止录制」）");
        setRecRunning(false);
        return;
      }
      if (res.ok === false) {
        /* 后端在全部设备启动失败时会自动撤销会话残留并返回 ok:false；
           这里回滚按钮态，避免 UI 卡在“录制中”却没有任何会话可停。
           原因优先用后端给的 message（人话）。reason 是机器码
           （recording / no_device / start_failed …）：直接拼给用户就是
           「⚠ 录屏未能启动（recording）」，既看不懂又说不出下一步；
           而这些分支后端都已各自播报过一句人话，故不再重复贴代码。 */
        const why = res.message;
        pushStatus("err", "⚠ 录屏未能启动" + (why ? "：" + why : ""));
        setRecRunning(false);
        return;
      }
      setRecRunning(true, res && res.started);
    });
    els.toolRecStop.addEventListener("click", async () => {
      if (recInFlight) return;      // 停止在途：收尾（转码 / 打包）要十几秒，防连点
      setRecInFlight(true);
      // 冻结在「点下去」这一刻：后面是十几秒收尾，数字不该继续往上走
      recElapsedFreeze();
      if (els.toolRecStop) els.toolRecStop.title = "正在停止录屏并收尾，请稍候…";
      /* 收尾是「停设备端 → 等 moov 写完 → 拉视频 → 合成 → 打包」，几秒起步；
         这期间调用还没返回，按钮已禁用，界面若一句话都没有，用户会以为点空了。 */
      pushStatus("info", "⏹ 正在停止录屏并收尾（停止设备端 → 拉取视频 → 打包），请稍候…");
      let res = null;
      try {
        /* timeout=0：收尾链路是「停 native 会话 → 等成片落盘 → 打包 zip」，
           长视频 finalize + 慢磁盘时远超 15 秒。默认超时会让前端先报一条
           「请求超时（15s）」的假失败（后端其实还在跑、最终会成功），还会
           提前解锁按钮 —— 此时用户再点「开始录制」会撞上后端还没清完的会话。
           后端全程通过事件总线推送各阶段进度（收尾 / 打包），且整条链路
           各步都有界（finalize 超时、写盘），promise 一定会落定，禁用超时
           不会挂死 UI。 */
        res = await callApi(api.screen_record_stop(), 0);
      } finally {
        setRecInFlight(false);
        if (els.toolRecStop) els.toolRecStop.title = "";
      }
      if (res && res.ok === false && res.message) {
        /* 同样只认 message：reason 是机器码。no_session（后端已用 info 说明
           「当前没有进行中的录屏」）刻意不带 message —— 它不算失败，不该
           再弹一条 err toast 把「已经停了」说成「停止失败」。 */
        pushStatus("err", "⚠ 停止录屏失败：" + res.message);
      } else if (res && res.ok === true) {
        // 录制真正收尾成功才自动打开；失败 / no_session 都不打扰。
        maybeAutoOpen("rec");
      }
      setRecRunning(false);
    });
    /* 取消录制：停止并删除本次已产生的文件（不合并、不打包）。
       为什么要有它：录错了（选错设备 / 场景不对 / 只是点错了「开始」）时，
       以前唯一的出口是「停止录制」——那会把几段合成、打包、再告诉你「已完成」，
       用户得自己进目录一个个删。取消 = 这次的东西一个都不留。
       与「停止录制」紧挨着，误点一次就等于把刚录的东西删掉且没有回收站，
       所以必须先过一道二次确认（应用内弹窗，不用 window.confirm，见 askConfirm）。 */
    if (els.toolRecCancel) {
      els.toolRecCancel.addEventListener("click", async () => {
        if (recInFlight) return;
        const yes = await askConfirm({
          title: "取消本次录制？",
          text: "本次已经录到的内容会被删除，且无法恢复：\n"
            + "· 视频分段（含已自动拉回本地的段）\n"
            + "· 同步抓取的 logcat\n"
            + "· 麦克风录音（若开了）\n\n"
            + "不合并、不打包，保存目录里不会留下本次的任何文件。\n"
            + "想保留已经录到的内容，请点「停止录制」。",
          yes: "是，全部删除",
          no: "否，保留",
          danger: true,
        });
        if (!yes) return;
        /* 弹窗开着的这几秒里，录制可能已经自己结束了（设备拔线 / 进程死亡 /
           触摸到 20 段上限，后端都会广播 running=false 并把按钮置灰）。
           此时再往后端要「取消」只会拿到 no_session，还会被这里报成
           「取消录屏失败」，用户看着一句莫名其妙的失败提示发懵。
           状态栏本来就已经由后端说明过，这里只需安静收手。 */
        if (recInFlight) return;
        if (els.toolRecCancel && els.toolRecCancel.disabled) {
          pushStatus("info", "ℹ 录制已经结束，没有需要取消的内容");
          return;
        }
        setRecInFlight(true);
        recElapsedFreeze();
        if (els.toolRecCancel) els.toolRecCancel.title = "正在停止设备端录制并删除文件…";
        /* 取消要「停设备端 → 等拉取收尾 → 删文件」，几秒起步；期间按钮全灰，
           没有一句话用户会以为点空了。 */
        pushStatus("info", "🗑 正在取消录制并删除本次产生的文件…");
        let res = null;
        try {
          /* timeout=0：与「停止录制」同理 —— 取消也要「停设备端（等 moov）→
             删文件」，多设备逐台收尾可能超 15 秒；后端有界且会推进度事件，
             禁用超时避免假失败 + 提前解锁按钮。 */
          res = await callApi(api.screen_record_cancel(), 0);
        } finally {
          setRecInFlight(false);
          if (els.toolRecCancel) {
            els.toolRecCancel.title = "取消本次录制：停止并删除刚录到的文件，不合并、不打包";
          }
        }
        if (res && res.ok === false && res.reason !== "no_session") {
          /* 只认 message（reason 是机器码）；no_session 不算失败 —— 后端已用
             info 说明「当前没有进行中的录屏」，再说成「取消失败」纯属误导。 */
          pushStatus("err", "⚠ 取消录屏失败："
            + (res.message || res.reason || "未知原因")
            + "；本次产物可能仍有残留，请检查保存目录");
        }
        // 无论成败都回到「未录制」：后端在 finally 里已经清掉会话，
        // 界面若还停在「录制中」，用户点停止只会得到 no_session。
        setRecRunning(false);
      });
    }
    // 保存目录（工具 / 设置-配置 两处输入共享）：任一输入实时镜像到另一处，
    // 失焦/回车时写入 settings.json（下次启动 default_save_dir 直接用它）。
    [els.toolDir, els.configDir].filter(Boolean).forEach((el) => {
      el.addEventListener("input", () => {
        const v = el.value;
        [els.toolDir, els.configDir].forEach((o) => {
          if (o && o !== el && o.value !== v) o.value = v;
        });
      });
      el.addEventListener("change", async () => {
        const dir = (el.value || "").trim();
        setSaveDirInputs(dir);
        const res = await callApi(api.save_settings({ save_dir: dir }));
        // 后端会回报「本机实际生效的目录」：用户填了一个本机不存在的路径时
        // 必须立刻说清已改用默认目录，而不是等下次截图失败才发现。
        // 配置文件里的原值保持不动（那是源机器上的正确路径）。
        const note = res && res.settings && res.settings._save_dir_note;
        if (note) {
          pushStatus("warn", "⚠ " + note);
        } else if (res && res.settings && res.settings._save_dir_effective) {
          pushStatus("ok", "✓ 保存目录已生效：" + res.settings._save_dir_effective);
        }
      });
    });
    // 关于页「打开目录」：打开 config.json 所在目录，用户直接拷走该文件
    // 即可在另一台电脑同步全部设置。
    if (els.aboutConfigOpen) {
      els.aboutConfigOpen.addEventListener("click", () => {
        const p = (els.aboutConfigPath && els.aboutConfigPath.textContent) || "";
        // 只取目录部分：路径形如 C:\...\config.json
        const dir = p.replace(/[\\/][^\\/]*$/, "");
        if (!dir || dir === p) {
          pushStatus("warn", "⚠ 配置文件位置未知，无法打开目录");
          return;
        }
        callApi(api.open_save_dir(dir));
      });
    }
    // 关于页「运行日志→查看日志」：弹窗拉取最近若干行供用户框选 / 复制，
    // 同时日志另有按天切分的文件落盘（程序异常退出后仍可取证的证据）。
    if (els.aboutLogOpen) {
      els.aboutLogOpen.addEventListener("click", () => { void openLogModal(); });
    }
    // 「打开目录」：直达日志文件所在目录，用户把当天文件发回即可。
    if (els.aboutLogDir) {
      els.aboutLogDir.addEventListener("click", () => {
        const cur = liveApi();
        if (logDirPath && cur && typeof cur.open_save_dir === "function") {
          callApi(cur.open_save_dir(logDirPath)); return;
        }
        // 还没拿到目录（信息未加载完）：现查一次再打开，避免点了没反应。
        void (async () => {
          const live = liveApi();
          if (!live || typeof live.runtime_log_info !== "function") {
            pushStatus("warn", "⚠ 界面尚未就绪，请稍后再试");
            return;
          }
          const res = await callApi(live.runtime_log_info());
          logDirPath = (res && res.dir) || "";
          if (logDirPath) callApi(live.open_save_dir(logDirPath));
          else pushStatus("warn", "⚠ 运行日志目录未知，无法打开");
        })();
      });
    }
    // ---- 关于页 adb 多路径下拉 ----
    // 切换 / 增删都由后端统一入口处理：select 会「杀旧 server → 生效新 → 回测 → 刷设备」。
    // 后端已在 _do_switch_adb 内刷新设备，前端不再重复调 refresh_devices。
    if (els.aboutAdbSelect) {
      els.aboutAdbSelect.addEventListener("change", async () => {
        const path = els.aboutAdbSelect.value || "";
        const res = await callApi(api.adb_path_select(path));
        if (!res || !res.ok) {
          // 切换失败 / 被拒（如正在录屏）：下拉还原到真正生效的项，不留假象
          const reason = (res && (res.message || res.reason)) || "未知原因";
          pushStatus("err", "✗ 切换 adb 路径失败：" + reason);
          await refreshAdbPaths();
          return;
        }
        const adb = res.adb || {};
        els.aboutAdb.textContent = adb.ok ? (adb.version || adb.path || "adb")
                                          : "adb 未就绪（未在 PATH 中找到）";
        adbActivePath = res.active || "";
        renderAdbPathSelect((res.paths || []).map((x) => x.path), adbActivePath);
        pushStatus(adb.ok ? "ok" : "warn",
          (res.message || "已切换 adb 路径") + (adb.ok ? "，adb 可用" : "，但未检测到可用的 adb"));
      });
    }

    if (els.aboutAdbAdd) {
      els.aboutAdbAdd.addEventListener("click", async () => {
        const dir = (els.aboutAdbDir.value || "").trim();
        if (!dir) { pushStatus("warn", "⚠ 请先填写或浏览选择 adb 目录"); return; }
        const res = await callApi(api.adb_path_add(dir));
        if (!res || !res.ok) {
          const msg = (res && res.reason === "no_adb") ? "该目录下没有 adb / adb.exe"
            : (res && res.reason === "not_found") ? "该路径在本机不存在"
            : (res && res.reason === "limit") ? "候选路径数量已达上限"
            : "添加失败";
          pushStatus("err", "✗ " + msg);
          if (els.aboutAdbDir.classList) els.aboutAdbDir.classList.add("err");
          return;
        }
        els.aboutAdbDir.value = "";
        els.aboutAdbDir.classList.remove("err");
        adbActivePath = res.active || "";
        renderAdbPathSelect((res.paths || []).map((x) => x.path), adbActivePath);
        pushStatus(res.added ? "ok" : "warn",
          res.added ? "✓ 已加入候选列表，在下拉中选择即可切换生效" : "该路径已在列表中");
      });
      els.aboutAdbDir.addEventListener("input", () => els.aboutAdbDir.classList.remove("err"));
      els.aboutAdbDir.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); els.aboutAdbAdd.click(); }
      });
    }

    if (els.aboutAdbRemove) {
      els.aboutAdbRemove.addEventListener("click", async () => {
        const path = els.aboutAdbSelect.value || "";
        if (!path) { pushStatus("warn", "⚠ 系统 PATH 不能移除，请先在下拉里选中一个路径"); return; }
        const res = await callApi(api.adb_path_remove(path));
        if (!res || !res.ok) { pushStatus("err", "✗ 移除失败：" + ((res && res.reason) || "未知原因")); return; }
        // 若移除的是当前生效项，后端已自动回退并切换；用返回值覆盖界面
        if (res.adb) {
          els.aboutAdb.textContent = res.adb.ok
            ? (res.adb.version || res.adb.path || "adb") : "adb 未就绪（未在 PATH 中找到）";
        }
        adbActivePath = res.active || "";
        renderAdbPathSelect((res.paths || []).map((x) => x.path), adbActivePath);
        pushStatus("ok", "✓ 已从候选列表移除：" + path);
      });
    }

    if (els.aboutAdbBrowse) {
      els.aboutAdbBrowse.addEventListener("click", async () => {
        const res = await callApi(api.adb_path_pick());
        if (!res || !res.ok) {
          if (res && res.reason === "unsupported") pushStatus("warn", "⚠ 当前环境不支持目录选择对话框，请手动填写路径");
          return; // 取消选择静默
        }
        els.aboutAdbDir.value = res.path || "";
        els.aboutAdbDir.classList.remove("err");
      });
    }

    // 关于页「命令超时保护」：数字输入框失焦时即时持久化（0~3600 秒）。
    // 非法值（空 / 负数 / 非数字）交给后端 sanitize_prefs 回退默认 0，
    // 前端只做基本夹取保证 UI 一致显示。
    if (els.aboutCmdTimeout) {
      els.aboutCmdTimeout.addEventListener("blur", () => {
        const raw = els.aboutCmdTimeout.value || "";
        let v = parseInt(raw, 10);
        if (!Number.isFinite(v) || v < 0) v = 0;
        if (v > 3600) v = 3600;
        els.aboutCmdTimeout.value = String(v);
        persistPref("cmd_timeout", v);
        if (v === 0) {
          pushStatus("ok", "✓ 命令超时保护已关闭（0 = 不限制）");
        } else {
          pushStatus("ok", "✓ 命令超时保护已设为 " + v + " 秒");
        }
      });
      // 回车即保存（和其他输入框交互一致）
      els.aboutCmdTimeout.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); els.aboutCmdTimeout.blur(); }
      });
    }
    // ---- 版本更新（关于页一行 + 新版本弹窗）----
    if (els.aboutUpdateCheck) els.aboutUpdateCheck.addEventListener("click", checkUpdateManual);
    if (els.aboutUpdateAuto) {
      els.aboutUpdateAuto.addEventListener("change", () => {
        // 关掉只是「别自动打扰我」：手动「检查」按钮仍然可用（后端也是这么分的）
        persistPref("update_check", !!els.aboutUpdateAuto.checked);
      });
    }
    if (els.updateClose) els.updateClose.addEventListener("click", hideUpdateModal);
    if (els.updateLater) els.updateLater.addEventListener("click", hideUpdateModal);
    // ---- 设置页子 tab（关于 / 配置 / 使用说明）----
    bindAboutSubtabs();
    if (els.updateDownload) {
      els.updateDownload.addEventListener("click", async () => {
        const url = updateShown && updateShown.url;
        if (!url) {
          pushStatus("warn", "⚠ 这个版本没有提供下载地址，请到仓库的 Releases 页面手动取包");
          return;
        }
        // 检查返回：后端已播报一条，这里再兜一次 —— 万一是桥接层失败（res 为空），
        // 用户至少知道「没打开」，而不是对着关掉的弹窗发呆。
        const res = await callApi(api.update_open(url));
        hideUpdateModal();
        if (res && res.ok === false) {
          pushStatus("err", "⚠ 未能打开下载页：" + (res.reason || "未知原因"));
        }
      });
    }
    if (els.updateSkip) {
      els.updateSkip.addEventListener("click", async () => {
        const v = updateShown && updateShown.version;
        // 先关窗（即时反馈），写盘结果只决定「已跳过 · 恢复」出口亮不亮。
        hideUpdateModal();
        if (v) {
          const res = await callApi(api.update_skip(v));
          // 写盘成功才亮出口；失败（只读目录等）后端已报错，这里不能装出已跳过。
          if (res && res.ok !== false) renderUpdateSkipped(v);
        }
      });
    }
    if (els.aboutUpdateSkipped) {
      els.aboutUpdateSkipped.addEventListener("click", async () => {
        const res = await callApi(api.update_unskip());
        if (res && res.ok !== false) renderUpdateSkipped("");
      });
    }
    // files
    els.fileUp.addEventListener("click", () => {
      if (!fileSerial) return pushStatus("warn", "请先勾选设备");
      els.filePath.value = dirOf(filePath); gotoPath();
    });
    els.fileRefresh.addEventListener("click", () => {
      if (!fileSerial) return pushStatus("warn", "请先勾选设备");
      gotoPath();
    });
    els.filePath.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        if (!fileSerial) return pushStatus("warn", "请先勾选设备");
        gotoPath();
      }
    });
    els.fileMkdir.addEventListener("click", () => {
      if (!fileSerial) return pushStatus("warn", "请先勾选设备");
      // 自绘输入框（window.prompt 在 pywebview 部分版本里返回 null，点了没反应）
      askInput({ title: "新建文件夹", label: "文件夹名称：", ok: "创建",
                 hint: "建在当前目录 " + filePath + " 下" }).then((n) => {
        if (n === null) return;
        const v = validateEntryName(n);
        if (!v.ok) { if (v.why) pushStatus("err", "⚠ " + v.why); return; }
        callApi(api.file_mkdir(fileSerial, filePath.replace(/\/$/, "") + "/" + v.name));
      });
    });
    els.fileTouch.addEventListener("click", () => {
      if (!fileSerial) return pushStatus("warn", "请先勾选设备");
      askInput({ title: "新建文件", label: "文件名称：", ok: "创建",
                 hint: "建在当前目录 " + filePath + " 下（内容为空）" }).then((n) => {
        if (n === null) return;
        const v = validateEntryName(n);
        if (!v.ok) { if (v.why) pushStatus("err", "⚠ " + v.why); return; }
        callApi(api.file_touch(fileSerial, filePath.replace(/\/$/, "") + "/" + v.name));
      });
    });
    // 「上传」按钮优先弹**原生**文件对话框（后端直接按路径 push，字节不过桥）。
    // preventDefault 拦住 <label> 对隐藏 input 的默认激活，否则会同时弹出浏览器的
    // 文件选择框；input 的 change 仍保留，作为老后端 / 拖拽的降级通道。
    if (els.fileUploadBtn) {
      els.fileUploadBtn.addEventListener("click", (e) => {
        e.preventDefault();
        pickUploadFiles();
      });
    }
    els.fileUpload.addEventListener("change", (e) => {
      uploadFiles(e.target.files);
      e.target.value = "";   // 允许重复上传同名文件
    });
    // 文件批量操作：全选 / 下载选中 / 删除选中
    els.fileSelAll.addEventListener("change", () => {
      document.querySelectorAll("#file-body .file-check").forEach((c) => { c.checked = els.fileSelAll.checked; });
      updateFileSel();
    });
    // 行级交互（进目录 / 切换选中 / 行内按钮）全部委托在 #file-body 上，
    // 一次绑定服务所有行 —— 见 renderFileEntries 的说明。
    bindFileBodyEvents();
    // 表头列排序：点击 th.sortable 切换排序；排序是纯前端视图，不重新列目录。
    const fileHead = document.querySelector(".file-table thead");
    if (fileHead) {
      fileHead.addEventListener("click", (ev) => {
        const th = ev.target && ev.target.closest ? ev.target.closest("th.sortable") : null;
        if (!th || !th.dataset.sort) return;
        applyFileSort(th.dataset.sort);
      });
      // 键盘可达：th 带 role=button/tabindex，回车或空格同样触发排序
      fileHead.addEventListener("keydown", (ev) => {
        if (ev.key !== "Enter" && ev.key !== " ") return;
        const th = ev.target && ev.target.closest ? ev.target.closest("th.sortable") : null;
        if (!th || !th.dataset.sort) return;
        ev.preventDefault();
        applyFileSort(th.dataset.sort);
      });
      syncSortIndicators();
    }
    // 上传队列的「重试 / 移除 / 清除已完成」也用事件委托一次绑定。
    bindUploadQueueEvents();
    // 文件区拖拽上传：拖入显示遮罩，松手把文件上传到当前目录（与「上传」按钮共用 uploadFiles）
    const dz = els.fileTableWrap;
    if (dz) {
      ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => {
        if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
        e.preventDefault(); e.stopPropagation();
        els.fileDropOverlay.classList.add("show");
      }));
      dz.addEventListener("dragleave", (e) => {
        e.preventDefault(); e.stopPropagation();
        if (!dz.contains(e.relatedTarget)) els.fileDropOverlay.classList.remove("show");
      });
      dz.addEventListener("drop", (e) => {
        e.preventDefault(); e.stopPropagation();
        els.fileDropOverlay.classList.remove("show");
        const dt = e.dataTransfer;
        if (dt && dt.files && dt.files.length) uploadFiles(dt.files);
      });
      /* 全局拖拽兜底：WebView2 对未 preventDefault 的外部文件拖放会执行系统默认
         行为（导航到 file:// / 尝试打开二进制文件），落点不在文件区时窗口会像是
         卡住甚至页面被替换。窗口任意位置一律拦下默认动作；只有落在文件区才上传，
         其余位置给一句明确提示，避免误把文件传到设备。 */
      const hasDroppedFiles = (dt) =>
        !!dt && Array.from(dt.types || []).includes("Files");
      window.addEventListener("dragover", (e) => {
        if (!hasDroppedFiles(e.dataTransfer)) return;
        e.preventDefault();
        e.stopPropagation();
        try { e.dataTransfer.dropEffect = "copy"; } catch (_) {}
      });
      window.addEventListener("drop", (e) => {
        if (!hasDroppedFiles(e.dataTransfer)) return;
        e.preventDefault();
        e.stopPropagation();
        els.fileDropOverlay.classList.remove("show");
        const inZone = e.target === dz || dz.contains(e.target);
        if (!inZone) {
          pushStatus("warn", "⚠ 请把文件拖到「文件管理」的文件列表区域再松手，才能上传到当前目录");
          return;
        }
        const dt = e.dataTransfer;
        if (dt && dt.files && dt.files.length) uploadFiles(dt.files);
      });
    }
    els.fileBatchDl.addEventListener("click", () => {
      const paths = fileCheckedPaths();
      if (!paths.length) return;
      if (!fileSerial) return pushStatus("warn", "请先勾选设备");
      const dir = saveDir();
      paths.forEach((p) => startDownload(p, (p || "").split("/").pop(), dir));
      pushStatus("info", "已发起下载 " + paths.length + " 个文件" + (dir ? " 到 " + dir : ""));
    });
    els.fileBatchDel.addEventListener("click", () => {
      const paths = fileCheckedPaths();
      if (!paths.length) return;
      if (!fileSerial) return pushStatus("warn", "请先勾选设备");
      // 自绘确认：pywebview 部分版本里 confirm 返回 undefined → `!confirm(...)`
      // 恒为 true，批量删除（不可恢复）会**跳过确认直接执行**。
      // 确认框里列出要删哪些，比一句笼统的「确定删 3 个项」有用得多。
      const preview = paths.slice(0, 8).join("\n")
        + (paths.length > 8 ? "\n…（共 " + paths.length + " 项）" : "");
      askConfirm({ title: "批量删除",
                   text: "确定删除选中的 " + paths.length + " 个项？此操作不可恢复。\n" + preview,
                   yes: "删除", danger: true }).then((yes) => {
        if (!yes) return;
        els.fileBatchDel.disabled = true;
        markBtnBusy(els.fileBatchDel, true);
        Promise.resolve(callApi(api.file_remove(fileSerial, paths))).then(() => {
          markBtnBusy(els.fileBatchDel, false);
          updateFileSel();
        });
      });
    });
    // modal
    els.modalClose.addEventListener("click", () => els.modal.classList.add("hidden"));
    // 状态信息：顶栏跑马灯点击展开全量历史。×/ESC/点背景都能关——它是随时可回看的
    // 监控面板，比内容弹窗更常用，误开之后必须能零成本关掉。
    els.statusTicker.addEventListener("click", openStatusModal);
    els.statusModalClose.addEventListener("click", closeStatusModal);
    // 运行日志弹窗：与状态弹窗同一套交互（按钮 / 点遮罩 / Esc 关闭，复制）
    if (els.logModalClose) els.logModalClose.addEventListener("click", closeLogModal);
    if (els.logModalCopy) els.logModalCopy.addEventListener("click", copyLogView);
    if (els.logModal) {
      els.logModal.addEventListener("click", (e) => {
        if (e.target === els.logModal) closeLogModal();
      });
    }
    els.statusModal.addEventListener("click", (e) => {
      if (e.target === els.statusModal) closeStatusModal();
    });
    /* 二次确认弹窗：四个出口（否 / × / 遮罩 / Esc）全部收成「否」，
       只有点「是」才 resolve(true)。 */
    if (els.confirmModal) {
      els.confirmYes.addEventListener("click", () => settleConfirm(true));
      els.confirmNo.addEventListener("click", () => settleConfirm(false));
      if (els.confirmX) els.confirmX.addEventListener("click", () => settleConfirm(false));
      // 点遮罩（弹窗自身而不是那块白框）= 否：误点一下空白不该等于「确认删除」。
      els.confirmModal.addEventListener("click", (e) => {
        if (e.target === els.confirmModal) settleConfirm(false);
      });
    }
    /* 输入弹窗：出口同确认弹窗（取消 / × / 遮罩 / Esc 一律 null），
       另外「确定」也可用回车提交（输入框里敲回车是最顺手的动作）。 */
    if (els.inputModal) {
      els.inputYes.addEventListener("click", () => settleInput(true));
      els.inputNo.addEventListener("click", () => settleInput(false));
      if (els.inputX) els.inputX.addEventListener("click", () => settleInput(false));
      els.inputModal.addEventListener("click", (e) => {
        if (e.target === els.inputModal) settleInput(false);
      });
      if (els.inputField) {
        els.inputField.addEventListener("keydown", (e) => {
          if (e.key === "Enter") { e.preventDefault(); settleInput(true); }
        });
      }
    }
    /* 常用路径弹窗：两个输入框里回车都等于「保存」，与输入弹窗一致的手感。
       出口同输入弹窗（取消 / × / 遮罩），校验不通过时弹窗不关。 */
    if (els.favModal) {
      if (els.favYes) els.favYes.addEventListener("click", () => settleFavPath(true));
      if (els.favNo) els.favNo.addEventListener("click", () => settleFavPath(false));
      if (els.favX) els.favX.addEventListener("click", () => settleFavPath(false));
      els.favModal.addEventListener("click", (e) => {
        if (e.target === els.favModal) settleFavPath(false);
      });
      [els.favAlias, els.favPath].forEach((f) => {
        if (f) f.addEventListener("keydown", (e) => {
          if (e.key === "Enter") { e.preventDefault(); settleFavPath(true); }
        });
      });
    }
    /* 关键告警弹窗：四个出口都只是「知道了」，不做任何动作 —— 它只负责让用户
       真的看见一次。唯一有副作用的是「查看状态信息」：先把弹窗关掉再开状态
       面板，两层弹窗叠着会让人以为面板被弹窗盖住了（它确实会被盖住）。 */
    if (els.alertModal) {
      if (els.alertOk) els.alertOk.addEventListener("click", closeAlert);
      if (els.alertX) els.alertX.addEventListener("click", closeAlert);
      els.alertModal.addEventListener("click", (e) => {
        if (e.target === els.alertModal) closeAlert();
      });
      if (els.alertMore) {
        els.alertMore.addEventListener("click", () => {
          closeAlert();
          openStatusModal();
        });
      }
    }
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      // 关键告警弹窗在最上层（z-index 最高）：Esc 只关它，不能顺手把底下的
      // 确认框 / 状态面板一起关掉 —— 那会让用户以为「按 Esc 拒绝了删除」，
      // 而实际上那个确认框被悄悄回答了。
      if (alertOpen()) { e.preventDefault(); closeAlert(); return; }
      // 输入弹窗最优先：它开着时 Esc 只关它。输入弹窗与确认弹窗不会同时开，
      // 但顺序仍按「后开的在上面」写，免得将来叠用时关错那一层。
      if (els.inputModal && !els.inputModal.classList.contains("hidden")) {
        e.preventDefault();
        settleInput(false);
        return;
      }
      // 常用路径弹窗：与输入弹窗同级，开着时 Esc 只关它
      if (els.favModal && !els.favModal.classList.contains("hidden")) {
        e.preventDefault();
        settleFavPath(false);
        return;
      }
      // 确认弹窗次之：它开着的时候，Esc 只回答这个弹窗（= 否）。
      // 不能顺带把背后的状态面板也关掉 —— 用户会以为「Esc 关掉了删除确认」，
      // 直到下次想看状态才发现那个窗口也没了。
      if (els.confirmModal && !els.confirmModal.classList.contains("hidden")) {
        e.preventDefault();
        settleConfirm(false);
        return;
      }
      if (els.logModal && !els.logModal.classList.contains("hidden")) { closeLogModal(); return; }
      if (!els.statusModal.classList.contains("hidden")) { closeStatusModal(); return; }
      // 无线调试 / 设备信息：同样是「点开就想随手关掉」的查看类弹窗
      if (els.wifiModal && !els.wifiModal.classList.contains("hidden")) { wifiClose(); return; }
      if (els.devinfoModal && !els.devinfoModal.classList.contains("hidden")) closeDevInfo();
    });
    // Tab 焦点圈在确认 / 输入弹窗内（与上面那条 Escape 分开：那条一进来就把非 Esc 滤掉了）
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Tab") return;
      if (alertOpen()) { trapAlertTab(e); return; }
      if (els.inputModal && !els.inputModal.classList.contains("hidden")) { trapInputTab(e); return; }
      if (els.favModal && !els.favModal.classList.contains("hidden")) { trapFavTab(e); return; }
      trapConfirmTab(e);
    });
    // 大文件「查看」：直接调系统默认程序打开已拉取到本地的临时文件
    els.modalOpenLocal.addEventListener("click", async () => {
      if (!modalLocalPath) return;
      const r = await callApi(api.open_local_file(modalLocalPath));
      if (r && r.ok === false) {
        pushStatus("err", "⚠ 未能打开文件：" + (r.reason || "未知原因"));
      }
    });
    // 可拖动分隔条：设备栏（最小 200px，右侧内容至少留 480px）。
    // 指令台分隔条由 bindWorkspace 按工作区各绑一份（含默认工作区），这里不再
    // 重复绑定——多绑一份会在拖动时写两次宽度、并在 _splitters 里留下重复记录。
    bindSplitter(els.sidebarSplitter, els.deviceSidebar, 200, 480);
    bindSideOverview();
    // 设备栏收起 / 展开：状态落盘 sidebar_collapsed，重启后由 applyBootSettings 恢复
    if (els.sidebarCollapseBtn) {
      els.sidebarCollapseBtn.addEventListener("click", () => {
        applySidebarCollapsed(!sidebarCollapsed());
      });
    }
    // 收起态下整条窄轨都是「展开」热区：点空白 / 徽章 / 竖排标签都能展开
    // （窄轨里没有其他可点目标，整轨即按钮的延伸）。关键约束：落在按钮上的
    // 点击必须跳过——点 « 收起时按钮处理器先执行，事件再冒泡到本委托，若不
    // 跳过就会立刻又被展开，表现为「怎么也收不起来」。
    if (els.deviceSidebar) {
      els.deviceSidebar.addEventListener("click", (e) => {
        if (!sidebarCollapsed()) return;
        if (clickOnButton(e)) return;
        applySidebarCollapsed(false);
      });
    }
    // 窗口缩放动态适配：把拖出过的内联宽度按新的可见宽度重钳，
    // 避免窗口变小后左面板仍握旧宽把右侧内容顶出屏幕
    window.addEventListener("resize", reclampSplitters);
    // 窗口尺寸变化时性能曲线要重算像素尺寸（canvas 位图不会自动跟着 CSS 拉伸，
    // 不重画会变模糊或被裁切）。
    window.addEventListener("resize", queuePerfDraw);
    // 顶部滑动指示器按当前 active 页签的几何尺寸定位：窗口缩放会改变页签宽度/位置，
    // 必须瞬时重新测量（不能带动画，否则缩放时拖着一条尾巴）。
    window.addEventListener("resize", () => moveTabSlider(false));
    // 字体异步就绪后字宽可能变化，重新量一次，避免指示器比文字窄/宽一点。
    if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === "function") {
      document.fonts.ready.then(() => moveTabSlider(false)).catch(() => {});
    }
  }

  function firstSelected() { return firstChecked(); }
  // 当前选中的 logcat 缓冲区名列表。优先读 booted 下发的 option dataset
  // （后端单一数据源），没有时回退内置静态映射（保持启动瞬间可用）。
  function buffers() {
    const opt = els.lcBuf && els.lcBuf.selectedOptions
      ? els.lcBuf.selectedOptions[0] : null;
    if (opt && opt.dataset && opt.dataset.values) {
      try { return JSON.parse(opt.dataset.values); } catch (e) { /* 落到回退 */ }
    }
    const fallback = {
      "main（主日志）": ["main"], "system（系统）": ["system"],
      "events（事件）": ["events"], "crash（崩溃）": ["crash"],
      "全部（main+system+events+crash）": ["main", "system", "events", "crash"],
    };
    return (els.lcBuf && fallback[els.lcBuf.value]) || ["main"];
  }
  // 保存目录两处输入（工具 / 设置-配置）共享同一值：其一变更即同步其余。
  // 文件页与 Logcat 页不再重复展示保存目录模块，统一复用这里的全局目录。
  function setSaveDirInputs(value) {
    [els.toolDir, els.configDir].forEach((el) => {
      if (el && el.value !== value) el.value = value;
    });
  }
  function saveDir() { return (els.toolDir.value || "").trim() || undefined; }

  /* 操作结束后自动打开保存目录（两级开关）：全局总闸 auto-open-dir 与对应功能页
     分项同时勾选才生效。只打开**所在文件夹**（不是产物文件本身）——多设备批量
     产物都落在同一目录，开一次就能看到全部，不必逐个弹文件。
     用 void 触发即忘：打开目录是锦上添花，失败也不该影响已完成的操作。 */
  let _autoOpenTimer = null;
  function maybeAutoOpen(feature, debounceMs = 0) {
    const totalEl = els.autoOpenDir;
    const itemMap = {
      shot: els.autoOpenShot, rec: els.autoOpenRec, download: els.autoOpenDownload,
      capture: els.autoOpenCapture, diag: els.autoOpenDiag,
    };
    const itemEl = itemMap[feature];
    if (!totalEl || !totalEl.checked || !itemEl || !itemEl.checked) return;
    // 批量下载会连续触发多次 done：合并成一次打开，避免连弹多个窗口。
    if (debounceMs > 0) {
      if (_autoOpenTimer) clearTimeout(_autoOpenTimer);
      _autoOpenTimer = setTimeout(() => {
        _autoOpenTimer = null;
        void callApi(api.open_save_dir(saveDir()));
      }, debounceMs);
      return;
    }
    void callApi(api.open_save_dir(saveDir()));
  }

  function startLc() {
    // 重新开监控：立刻清掉上一轮的视图与计数，不等首帧回来才刷新
    els.lcView.innerHTML = "";
    clearLcQueue();
    // 同时丢弃上一轮的日志缓冲：否则新会话的 append 会接在旧 lines 数组尾部，
    // 一旦触发重渲染（改级别 / 关键字 / 仅异常），上一轮的日志会重新冒出来
    // （视图已清空，缓冲却还留着旧行）。新会话 = 新 worker，total 从 0 重新
    // 累计，清空基线一并归零（_newLcBuf），否则上一轮的基线会吃掉新会话的计数。
    if (lcSerial) lcBuffers[lcSerial] = _newLcBuf();
    updateLcCounter(null);
    // 返回 Promise：调用方据此判断后端是否真的启动了（失败要回滚按钮态）
    // 注意：关键字只在前端做即时过滤（见 linePassesFilter / renderLogcat），
    // 不再下发给后端 logcat_start。原因：后端按「启动那一刻」的关键字预过滤后，
    // 缓冲里只剩当时命中的行 —— 之后改关键字只能越缩越窄、清掉关键字也回不来，
    // 正是用户反映「输入账号绑定下方不显示」的根因之一。后端只按级别 + 仅异常
    // 预过滤（这俩是流量闸门，仍需要它控制总线体量）；关键字交给前端对完整
    // 缓冲做实时过滤，既能搜到较早被裁剪出视图的行，也能在清空后还原全部。
    return callApi(api.logcat_start(lcSerial, buffers(),
      Array.from(els.lcLevels.querySelectorAll("input:checked")).map((c) => c.value),
      "", els.lcOnlyExc.checked));
  }

  /* ---------------- 状态信息选中复制 ----------------
     优先复制用户在状态信息区（弹窗内的 #status）框选的文本；无选区则复制全部状态文本。
     WebView2 下 navigator.clipboard 可能不可用，回退 execCommand('copy')。 */
  function copyStatus() {
    const text = getStatusSelectionOrAll();
    if (!text) { flashCopy(false); return; }
    copyToClipboard(text);
  }
  function getStatusSelectionOrAll() {
    const sel = window.getSelection && window.getSelection();
    const text = sel ? sel.toString() : "";
    if (text && sel.anchorNode && els.status.contains(sel.anchorNode)) return text;
    const lines = els.status.querySelectorAll(".line");
    if (!lines.length) return "";
    return Array.from(lines).map((d) => d.textContent).join("\n");
  }
  function copyToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => flashCopy(true))
        .catch(() => fallbackCopy(text));
    } else {
      fallbackCopy(text);
    }
  }
  function fallbackCopy(text) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text; ta.style.position = "fixed"; ta.style.top = "-1000px";
      document.body.appendChild(ta); ta.focus(); ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      flashCopy(ok);
    } catch (e) { flashCopy(false); }
  }
  // 「复制」提示的连点保护：同一个按钮只维护一个计时器与一份原文案。
  // 旧实现每次点击都重新记住「当前文案」当作原文案 —— 第二次点击会把「已复制」
  // 记成原文案，其计时器又在第一次的计时器之后恢复，按钮就永久停在「已复制」。
  let copyFlashTimer = null;
  let copyFlashOrig = null;
  function flashCopy(ok) {
    const b = els.btnCopyStatus;
    if (!b) return;
    if (copyFlashTimer === null) {
      copyFlashOrig = b.textContent;   // 只在没有进行中的提示时记录原文案
    } else {
      clearTimeout(copyFlashTimer);    // 连点：复用同一个计时器，不重复记录
    }
    b.textContent = ok ? "已复制" : "复制失败";
    copyFlashTimer = setTimeout(() => {
      copyFlashTimer = null;
      b.textContent = copyFlashOrig;
      copyFlashOrig = null;
    }, 1200);
  }

  // 脚本位于 body 末尾，此时静态 DOM 已就绪，直接给按钮补图标（幂等，可安全重跑）
  decorateIcons(document);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else { start(); }
})();
