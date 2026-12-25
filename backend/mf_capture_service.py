"""
backend.mf_capture_service —— 同源录屏编排（adb 裸 H264 流 + native SinkWriter）
================================================================================
把两台设备各自的一条 adb `exec-out screenrecord --output-format=h264 -` 流，
接到 native 的一个 `adc_session`（SinkWriter，H264+AAC 同源写入）里；麦克风
由 native 内部 WASAPI 采集并广播给所有会话。直接产出带声 MP4，无第三方后处理。
未勾选麦克风时 native 走无音轨模式（arate=0，不订阅 WASAPI、不建 AAC 轨），
产出纯视频 MP4——录屏全路径自 v36 起统一由本模块承担，不再有其它兜底。

职责边界：
  * 本模块只管"视频流 → native session"这条数据通路与会话生命周期；
  * 设备选择 / overlay / logcat / 打包 / 状态文案仍由 controller 负责；

沙箱/单测（Linux、无 dll）：`MFCaptureService(available=False)` 走纯 Python
替身，记录调用序列供断言；真机由 backend.mf_native.MFNative 驱动。
"""
import contextlib
import os
import shutil
import subprocess
import tempfile
import threading
import time

from backend.screen_service import device_present
from core import runtime_log as _rlog
from core.constants import (
    REC_REBOOT_POLL_S,
    REC_REBOOT_WAIT_S,
    no_window_flags,
    safe_name,
    unique_path,
)
from core.longpath import long_path, path_getsize, path_isfile
from core.tmpfiles import MF_WORKDIR_PREFIX

# 首帧等待：screenrecord 秒退（ROM 不支持 --output-format=h264）要能快速报错。
FIRST_DATA_TIMEOUT_S = 6.0
# stdout 单次读上限（64KB）：H264 ES 无内建时间戳，native 按 sample 到达时刻打
# QPC 时间戳。用 read1 只按当前可用量返回（稀疏流常常只有几 KB），此值只是上限；
# 若上限取得过大（如 1MB），突发大块会让多帧挤到同一时刻、时间轴压缩。
# 64KB 兼顾系统调用次数与时间精度。
READ_CHUNK = 64 * 1024
# 音频队列排空周期（秒）：远小于 native 的 5s 队列上限，留出充足余量。
# 音频写入因此不依赖 video sample 到达——视频流稀疏/中断时音频仍能持续写盘。
AUDIO_DRAIN_INTERVAL_S = 0.2
# [收尾慢根治 v21] stop() 等读线程退出的预算：须覆盖一次最坏 session_rotate
# （native 切段 120s 独立超时）+ 尾部几帧 write_video 的排队，留 ~10s 余量。
# 正常切段只需几秒，这个上界仅在 worker 真挂死的病态场景才会用满，避免界面
# 无限期卡住；届时读线程是 daemon，进程退出不受阻。
READ_DONE_BUDGET_S = 130.0
# [真失败根治 v28] finalize 超时后，投递屏障等 finalize task 真正跑完并落盘的
# 预算。必须 >= finalize 自身最坏耗时（mf_native.FINALIZE_CALL_TIMEOUT_S=60s，
# 含 SinkWriter::Finalize 编码器 flush + 慢盘/EDR 下 MoveFile 改名），否则屏障
# 先于 finalize 超时 → 捞回时成片还是 .tmp.mp4（被排除）→ 随后 worker.stop()
# 把队列里未跑完的 finalize task 丢弃 → 成片永远烂在 TEMP。真机 12min 录制
# 收尾 162s 却无文件即此病根。留 30s 余量取 90s。
BARRIER_RECOVER_TIMEOUT_S = 90.0
# [诊断落地 v33] 扫描工作目录等待成片原子落盘的轮询间隔/追加预算。用于替代
# "屏障 worker.call" 作为 finalize 超时后的落盘判据：屏障本身也是 worker 调用，
# worker 被卡死的 native 调用占住时它一起超时、且会随 worker.stop() 被丢弃，
# 无法可靠证明成片已落盘。改为直接观察文件系统，绕开被污染的 worker 队列。
PUBLISH_POLL_INTERVAL_S = 0.25
PUBLISH_POLL_EXTRA_S = 20.0
# [长录制续流根治] screenrecord 有 180s 硬上限（core.constants.REC_MAX_S），
# 到点自行退出、视频流断。投屏路径 mirror_service 早已实现续流，但同源录制
# 的 _read_loop 读到空就 break —— 于是 3min+ 录制后面全部丢画面、切段由
# write_video 驱动也随之中止（只剩 p1）。这里给续流次数设上限（约 20×170s
# ≈ 57min，与 REC_MAX_SEGMENTS 对齐），防设备端反复秒退时无限空转。
MF_RESTART_MAX = 20
# [车机重启续录] 设备掉线 / 重启期间等待恢复的窗口与轮询间隔（复用 REC_REBOOT_*，
# 与旧 VideoRecorder 的「等重启再续录」同一套口径：300 秒覆盖车机冷启动）。
# 等待**不占**上面的续流次数：设备回来就继续往同一个 SinkWriter 写，整场录制
# 不中断。旧实现不看设备状态也不退避，重启的二三十秒里每次拉起的 adb 都立刻
# EOF，MF_RESTART_MAX 在 1~2 秒内就烧光 → 判死 → controller 自动收尾，车机
# 「录制期间重启」因此 100% 失效。
MF_REBOOT_WAIT_S = REC_REBOOT_WAIT_S
MF_REBOOT_POLL_S = REC_REBOOT_POLL_S
# 设备仍在线、screenrecord 却退出的退避（秒，逐次翻倍封顶）：立刻重连往往撞上
# 同一个诱因（USB 带宽被满缓冲日志拉满 / 系统刚起来还没就绪 / logd 重启）。
MF_RESTART_BACKOFF_S = 1.0
MF_RESTART_BACKOFF_MAX_S = 8.0
# 「拉起来却一帧都没产出」的连续上限：设备在线但录屏不可用（ROM 拒绝、系统
# 未就绪）时别无限空转。按退避梯度算约覆盖数分钟。
MF_QUICK_FAIL_MAX = 40
# 「健康段落」的时长门槛（秒）：一段录满这么久才断，说明链路正常（正常续流是
# 180s 一滚），**不消耗**续流额度。重日志 / USB 带宽紧张时可能一分钟断好几次，
# 若每次断都计数，MF_RESTART_MAX(20) 会在二十来分钟内烧光，整场录制被判死 ——
# 用户反馈的「车机因为日志的原因，经常性录制失效」就是这一档。
MF_HEALTHY_SEG_S = 60.0
# [v25 单文件完整录制] native 每 170s 的墙钟切段（ADC_ROTATE_PENDING）初衷是
# 配合旧架构「screenrecord 180s 退出即断流」——每段对应一次进程生命周期。v24
# 续流后视频流全程连续、同一个 SinkWriter 可持续写，切段反而把一条连续流切成
# p1/p2 多文件。默认忽略切段请求、整场写单个 writer，finalize 自然产出 1 个
# 从头到尾的完整 MP4（无拼接、无缺口）。置 False 可恢复分段（诊断用）。
MF_SINGLE_FILE = True
# [修复-长录制收尾·v17] 排空连续失败次数只作诊断统计（写入 stats），不再是
# 停止排空的阈值。旧实现达阈值就 break + 记 _error，长录制下把 worker 繁忙
# 造成的偶发 drain 超时误判成 worker 死亡，永久关闭排空并误报收尾失败。
# 现在超时只丢本轮、下个 tick 继续；连续失败数仅用于真机观测 worker 健康度。
# 名义帧率（H264 ES 无时间戳，native 用它估 duration；真机核对）。
FPS_NUM, FPS_DEN = 30, 1
# 默认麦克风目标格式 (rate, bits, channels)，与 native adc_mic_start /
# adc_mic_format / adc_session_create 的参数顺序一致。native 回读实际 mix
# format 后以实际值为准。
DEFAULT_MIC = (48000, 16, 2)


def h264_cmd(adb, serial, size=None, bitrate_mbps=8):
    """构造裸 H264 流命令（与 mirror_service 的投屏命令同源，只去掉播放器）。"""
    cmd = [adb, "-s", serial, "exec-out", "screenrecord", "--output-format=h264"]
    if size:
        cmd += ["--size", size]
    cmd += ["--bit-rate", str(int(bitrate_mbps) * 1000000), "-"]
    return cmd


class MFCaptureSession:
    """单设备的同源录制会话：一个 adb 进程 + 一个 native session。"""

    def __init__(self, native, serial, save_dir, stem, width, height,
                 mic_fmt=DEFAULT_MIC, adb="adb", size=None, work_dir=None):
        self.native = native
        self.serial = serial
        self.save_dir = save_dir
        # [EDR 误报缓解] native 的工作目录：.tmp.mp4 的写入、Finalize 改名、
        # 取消删除都发生在这里。默认落系统 TEMP（EDR 对安装器/进程在 TEMP 的
        # 批量读写天然高容忍），只在 stop 成功后把成品 copy 回 save_dir。
        # work_dir=None 时退回 save_dir（保留旧行为，便于兼容/调试）。
        self.work_dir = work_dir
        self.stem = stem
        # [串味根治 v26] 仅多设备共享 work_dir 时才按 stem 严格过滤兜底捞回。
        # 单设备（含测试替身）work_dir 里只有本会话产物，保持原行为不过滤。
        self._strict_recover = False
        self.width = int(width)
        self.height = int(height)
        self.mic_fmt = mic_fmt
        self.adb = adb
        self.size = size
        self._proc = None
        self._handle = 0
        self._stop = threading.Event()
        # 是否是「用户主动停止 / 取消」。用于区分读线程自然结束与异常结束：
        # 用户停止时 _error 可能为空、也可能带着收尾错误，但绝不能反过来被
        # 自动死亡收尾当成「意外中断」再收一次。
        self._user_stop = False
        self._read_thread = None
        self._err_thread = None
        # [修复-真机 overflow] 音频排空定时器：独立于视频帧，周期把 native 音频
        # 队列写入 SinkWriter，避免视频流稀疏时队列积压 5s 而 overflow。
        self._drain_thread = None
        self._drain_stop = threading.Event()
        self._first_data = threading.Event()
        # [音画同步根治] 「会话已建好、可以写视频了」的信号。读线程拿到首块
        # H264 后要先等它，再继续把数据写进 native —— 见 start() 的排序说明。
        self._handle_ready = threading.Event()
        # [音画同步根治] 首块 H264「已尝试写入」的信号：start() 据此在同一次调用里
        # 拿到 native 的写失败（旧顺序下首写就发生在 start() 返回前，凭 _error 判
        # 成败；顺序一调，早退会让这类启动期失败推迟到自动死亡收尾才暴露）。
        self._first_write = threading.Event()
        # [收尾慢根治 v21] 读线程"真正跑完"的信号：_read_loop 的 finally 末尾置位。
        # stop() 据此等待，而不是盲 join 固定秒数——读线程可能正阻塞在 120s 的
        # session_rotate 里，等它退出才能保证它投递的所有 write_video/rotate 都已
        # 排进 worker 队列、位于 finalize 之前，杜绝 write_video 被 finalize 顶超时。
        self._read_done = threading.Event()
        self._error = ""
        # stderr 只作诊断信息，单独存放。它绝不能写进 _error：_error 是主流程
        # 错误通道，正常 stop 时 terminate 进程会让 stderr 读到 EOF/退出日志，
        # 若写进 _error 会（a）覆盖读线程记录的首个真实错误（overflow/WriteSample
        # 失败），（b）即使录制完全成功也可能在收尾时报一句无关的"警告"。
        self._stderr_tail = ""
        self._lock = threading.Lock()
        self._stats = {"bytes": 0, "raw_bytes": 0, "first_ok": False,
                       "reconnects": 0, "gap_s": 0.0, "quick_fails": 0}
        self._tmp_first = ""
        # [车机重启续录] 「正在等设备回来」标记：controller 据此豁免「设备已移除
        # → 强停录屏」，也有 one-shot 标记供自动轮询播报（进入等待一次、恢复一次）。
        self.reboot_wait = False
        self._reboot_wait_note = False
        self._resumed_note = False

    def _spawn_proc(self):
        """拉起一条 adb exec-out screenrecord H264 进程 + stderr 消费者。

        [长录制续流根治] 抽成独立方法，供 start() 首次启动与 _read_loop 续流
        复用。H264 是二进制流，stdout 必须保持 bytes 模式（不能用 adb_popen_
        kwargs 的 text=True，会按 UTF-8 解码损坏码流）；stderr 是文本，由
        _drain_stderr 按 utf-8/replace 解码，且必须有消费者，否则 64KB 写满
        会把设备端阻塞。每次调用都新建 stderr 线程，绑定新进程的 stderr。
        """
        proc = subprocess.Popen(
            h264_cmd(self.adb, self.serial, self.size),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, creationflags=no_window_flags())
        self._proc = proc
        self._err_thread = threading.Thread(
            target=self._drain_stderr, daemon=True,
            name=f"mf-h264-err-{safe_name(self.serial)}")
        self._err_thread.start()
        return proc

    # ---- 启动 ----------------------------------------------------------
    def start(self):
        """返回 (ok, 错误原因)。同步等首字节，秒退立即报错。

        [v36 无音轨模式] mic_fmt=None 表示纯视频录制：给 native 传 arate=0，
        native 据此不订阅 WASAPI、不建 AAC 轨、不补静音，产出单视频流 MP4。
        带声路径 mic_fmt=(rate,bits,ch) 行为与 v35 完全一致。
        """
        self._read_done.clear()   # 防御会话复用：每次 start 重置读线程完成信号
        self._first_write.clear()
        arate, abits, ach = self.mic_fmt if self.mic_fmt else (0, 0, 0)
        # [EDR 误报缓解] native 只在 work_dir 里写 .tmp.mp4 / 改名 / 删除，
        # 用户保存目录不再出现"高熵半成品写入 → 改名 → 批量删"的勒索特征信号。
        native_dir = self.work_dir or self.save_dir
        # [音画同步根治 v38] **先拉视频流、拿到首块 H264，再建 native 会话**。
        #
        # 旧顺序（先 session_create 再 spawn）把音画起点拆成了两个时刻：
        #   * native 的音频时间轴基准 = session_create 那一刻（WASAPI 早在
        #     start_all 里就跑起来了）；
        #   * 视频时间轴从「第一块 H264 到达」算 0。
        # screenrecord 从 spawn 到吐出第一帧要几秒，车机更久（推二进制、等 I 帧），
        # 这段时间的音频全被写进音轨，画面却从 0 开始 —— 现场成片就是
        # 「音频 40.7s / 视频 25.9s，差 15s，全程音画不同步」。
        # 先等首块再建会话，两条时间轴的 0 点落在同一刻（相差 < 1 帧）。
        # 首块到会话建好之间不再读管道（数据留在内核缓冲），不丢帧、不溢出。
        self._handle_ready.clear()
        try:
            proc = self._spawn_proc()
        except Exception as ex:  # noqa: BLE001  启动失败转成可读原因
            return False, f"无法启动 screenrecord H264 流：{ex}"
        self._read_thread = threading.Thread(
            target=self._read_loop, daemon=True,
            name=f"mf-h264-read-{safe_name(self.serial)}")
        self._read_thread.start()
        if not self._first_data.wait(timeout=FIRST_DATA_TIMEOUT_S):
            self._error = self._error or (
                f"screenrecord 未在 {FIRST_DATA_TIMEOUT_S:.0f}s 内输出 H264 数据"
                f"（退出码 {proc.poll()}；请确认设备屏幕已点亮且未锁屏，"
                "部分车机 ROM 不支持 --output-format=h264）")
            # stderr 只在启动失败诊断时拼进原因；正常路径绝不把它当错误。
            if self._stderr_tail and self._stderr_tail not in self._error:
                self._error = f"{self._error}（{self._stderr_tail}）"
            self._stop.set()
            self._close_proc()
            return False, self._error
        # [缺陷修复] session_create 走 worker.call，可能抛 MFNativeError（worker
        # 未启动/已死、native 崩溃）。start() 的契约是返回 (ok, 原因)——异常必须
        # 在此转成可读失败，绝不能冒泡：start_all 的调用循环没有 try，异常会一路
        # 穿透到 controller 变成 API 500，多设备场景还会让已启动的会话收不到收尾。
        create_err = None
        with self._lock:
            try:
                self._handle, self._tmp_first = self.native.session_create(
                    native_dir, self.stem, self.width, self.height,
                    FPS_NUM, FPS_DEN, arate, abits, ach)
            except Exception as ex:  # noqa: BLE001  异常转可读失败原因
                self._handle = 0
                self._tmp_first = ""
                create_err = ex
        if create_err is not None:
            # 放行读线程（它正拿着首块等会话）：否则要多等一个首帧超时；关闭
            # 进程必须放在锁外——_close_proc 自己也要拿这把不可重入的锁。
            self._handle_ready.set()
            self._stop.set()
            self._close_proc()
            return False, f"创建同源录制会话失败：{create_err}"
        # 放行读线程：它手里的首块 H264 从这里开始按到达时刻打时间戳写进 native，
        # 与音频 0 点（本会话创建时刻）对齐。
        self._handle_ready.set()
        # 等首块真正写一次（正常几毫秒）再判成败：写失败必须在本调用内报出。
        # 只认「写入 H264 流失败」：这一秒里若还冒出续流耗尽这类**流中断**错误，
        # 它属于运行时失败（failed_serials / 自动死亡收尾）的范畴，不该把
        # 「首帧已成功写入」的启动判成失败。
        self._first_write.wait(1.0)
        if self._error.startswith("写入 H264 流失败"):
            return False, self._error
        # [修复-真机 overflow] 启动音频排空定时器：每 200ms 经 worker 线程主动
        # 排空 native 音频队列。这样即使 screenrecord 的 H264 流稀疏/中断、
        # write_video 几乎不被调用，音频也持续写入 SinkWriter，不会积压溢出。
        # [v36 无音轨模式] 纯视频会话没有音频队列，不启定时器（省一次每 200ms
        # 的 worker 调用，也避免对单视频流会话做无意义的 drain）。
        if self.mic_fmt:
            self._drain_stop.clear()
            self._drain_thread = threading.Thread(
                target=self._drain_loop, daemon=True,
                name=f"mf-audio-drain-{safe_name(self.serial)}")
            self._drain_thread.start()
        return True, ""

    def _drain_loop(self):
        """周期性排空音频队列（经 worker 线程）。尽力而为，超时绝不致命。

        [修复-长录制收尾慢/排空失败·v17] 三处缺陷一并根治：
          1) 旧实现一次超时就 break，把高负载下 write_video 挤占 worker 造成的
             drain 排队误判为 worker 死亡，永久关闭排空 → 剩余录制音频无人写 →
             native 队列 overflow 丢音频；
          2) v14 改成"连续 3 次超时才 break 并记 _error"，3 分钟长录制仍会触发，
             收尾把这条误报当失败展示给用户（文件其实已成功发布）；
          3) 超时 task 在 worker 队列里变僵尸、堆积拖慢收尾 finalize。

        现策略：drain 是尽力维护调用——超时只丢本轮（超时 task 已由
        MFWorker.call(cancelable=True) 标记跳过、不留僵尸），下一个 tick 继续重试，
        成功即清零；绝不写 _error、绝不永久停排空。真正能判定失败的是 finalize：
        worker 若真挂死，finalize 调用自身会超时并上报可读错误，无需这里抢判。
        这样既保证整段音频持续排空（不 overflow），又消除收尾的假失败提示。
        """
        while not self._drain_stop.wait(AUDIO_DRAIN_INTERVAL_S):
            h = self._handle
            if not h:
                continue
            try:
                self.native.session_drain_audio(h)
                self._stats["drain_fail_streak"] = 0   # 成功即清零
            except Exception:  # noqa: BLE001  尽力调用：超时只丢本轮，继续重试
                self._stats["drain_fail_streak"] = self._stats.get("drain_fail_streak", 0) + 1

    def _wait_device_back(self):
        """设备掉线（重启 / 拔线）后等它回来，返回是否恢复。

        重启窗口内的等待**不占**续流次数：车机冷启动常 60~180 秒，若按续流次数
        计，二三十秒的重启就会把额度烧光、整场录制被判死。等待期间 `reboot_wait`
        置位，controller 据此豁免「设备已从列表消失 → 强停录屏」，并各播报一次
        「等待恢复 / 已恢复」。用户点「停止」时 `_stop` 立刻生效，不会干等窗口。
        """
        t0 = time.time()
        self.reboot_wait = True
        self._reboot_wait_note = True
        while not self._stop.is_set():
            if device_present(self.adb, self.serial) is True:
                gap = max(0.0, time.time() - t0)
                self.reboot_wait = False
                self._resumed_note = True
                self._stats["reconnects"] = self._stats.get("reconnects", 0) + 1
                self._stats["gap_s"] = self._stats.get("gap_s", 0.0) + gap
                return True
            if time.time() - t0 >= MF_REBOOT_WAIT_S:
                break
            # wait 而不是 sleep：用户点「停止」要能立刻打断这段等待。
            self._stop.wait(MF_REBOOT_POLL_S)
        self.reboot_wait = False
        return False

    def _read_loop(self):
        nal_buf = __import__("backend.mf_native", fromlist=["NalBuffer"]).NalBuffer()
        restarts = 0
        # 本段进程拉起时已收到的原始字节数：用来区分「真录过东西又断了」与
        # 「拉起来一帧都没产出就退」。按**读到的字节**算，不按写进 native 的
        # 字节算 —— 一条 NAL 会留在 NalBuffer 里等下一个起始码，进程 EOF 时
        # 它还没落盘，按写入量算会把「录到了东西」误判成「什么都没录到」。
        read_at_spawn = self._stats.get("raw_bytes", 0)
        # 本段进程拉起的时刻：用来判断这一段算不算「健康段落」（见 MF_HEALTHY_SEG_S）。
        seg_start = time.time()
        try:
            # [长录制续流根治] 外层循环：screenrecord 有 180s 硬上限，到点进程
            # 自行退出、stdout EOF。旧实现读到空就 break，视频流断后再无
            # write_video → 切段停止 → 只留下第一段（真机录 5min/8min 只剩 p1，
            # 收尾还拖满 _join_threads 的 130s 预算）。与投屏 mirror_service.
            # _feed_loop 对齐：检测到进程确实退出且未 stop，就重拉一条
            # screenrecord 继续喂**同一个** native session（handle 不变、
            # SinkWriter 不重建），画面短暂卡一下即恢复，切段/音频都不受影响。
            while not self._stop.is_set():
                proc = self._proc
                stream = proc.stdout if proc is not None else None
                if stream is None:
                    break
                try:
                    while not self._stop.is_set():
                        # [修复-首帧超时] 必须用 read1，绝不能退回 read：
                        #   BufferedReader.read(64KB) 在管道上会阻塞到「凑满 64KB
                        #   或 EOF」。车机静止/低码率画面下 H264 可能只有几 KB/s，
                        #   read 会憋住首帧导致 start 误报超时；read1 有多少读多少。
                        #   投屏 mirror_service._feed_loop 同样用 read1，对齐。
                        chunk = stream.read1(READ_CHUNK)
                        if not chunk:
                            break
                        self._stats["raw_bytes"] = self._stats.get("raw_bytes", 0) + len(chunk)
                        if not self._first_data.is_set():
                            self._first_data.set()
                            # [音画同步根治 v38] 会话还没建好（start() 正是等到
                            # 这个信号才建）：先拿着这一块等它，期间不再读管道。
                            # 内核缓冲区兜住这点数据，既不会丢帧也不会溢出；
                            # 等不到就跳过——绝不拿 handle=0 去写 native。
                            self._handle_ready.wait(FIRST_DATA_TIMEOUT_S)
                            if not self._handle:
                                # 会话没建起来（start() 已判定失败并置 _stop）：
                                # 直接收工，绝不在这里空转续流——否则秒退的假流/
                                # 异常流会在 start() 还没收尾时刷满续流上限，
                                # 把「启动失败」误报成「续流次数耗尽」。
                                return
                        # 按 NAL 边界切块，避免跨块 NAL 被 native 截断。
                        for nal in nal_buf.feed(chunk):
                            if self._stop.is_set():
                                break
                            # [修复] native 写入失败（overflow / WriteSample 失败）
                            # 必须记录，不能被 suppress 吞成"假成功"。首错为准。
                            try:
                                need_rotate = self.native.session_write_video(
                                    self._handle, nal)
                                self._stats["bytes"] += len(nal)
                                self._first_write.set()
                                # [收尾慢根治 v20] native 到 170s 只回"请求"信号，
                                # 重量切段用独立 120s 超时显式执行。老 DLL 不返回
                                # True（内部同步切段），此分支自动跳过，向后兼容。
                                #
                                # [v25 单文件完整录制] 默认忽略该请求：native 的
                                # should_rotate() 在 rotate_pending_ 置位后恒返回
                                # false，所以忽略这一次后整场不再请求切段，后续帧
                                # 继续写同一个 SinkWriter。时间戳基准（视频从 0
                                # 累加、音频相对 seg_start_hns_）在单段下天然对齐，
                                # finalize 直接产出 1 个完整 MP4。
                                # 只有显式关闭 MF_SINGLE_FILE（诊断）才切段。
                                if need_rotate:
                                    if MF_SINGLE_FILE:
                                        self._stats["rotate_skipped"] = \
                                            self._stats.get("rotate_skipped", 0) + 1
                                    else:
                                        self.native.session_rotate(self._handle)
                                        self._stats["rotations"] = \
                                            self._stats.get("rotations", 0) + 1
                            except Exception as ex:  # noqa: BLE001
                                self._first_write.set()   # 写失败也要放行 start() 的成败判定
                                # [收尾慢根治 v21] 真 native 错误才上报；"MF worker
                                # 调用超时"是单 worker 被重量操作挤占的排队等待，
                                # task 非 cancelable、最终仍执行、数据不丢，只记统计。
                                if "MF worker 调用超时" in str(ex):
                                    self._stats["write_timeout_streak"] = \
                                        self._stats.get("write_timeout_streak", 0) + 1
                                else:
                                    self._error = self._error or f"写入 H264 流失败：{ex}"
                                    self._stop.set()
                                    break
                finally:
                    with contextlib.suppress(Exception):
                        stream.close()

                if self._stop.is_set():
                    break

                # 流读到 EOF。先 wait 给本地 adb 客户端一点时间退出（设备端
                # screenrecord 先退、adb exec-out 后退，mirror 留 2s 余量同理）；
                # 之后 poll() 非 None 才判定"进程确实退出→续流"。测试替身
                # FakeProc.poll() 恒 None、wait 立即返回，故不续流，保持既有
                # 测试"读空即静默结束"的行为不变。
                with contextlib.suppress(Exception):
                    proc.wait(timeout=2)
                if proc.poll() is None:
                    # 进程仍活着却 EOF：非正常到期的异常中断，按旧行为退出。
                    break

                # 清理旧进程残留句柄（进程已退出，只 close 流 + 回收 wait）。
                for name in ("stdout", "stderr"):
                    with contextlib.suppress(Exception):
                        s = getattr(proc, name, None)
                        if s is not None:
                            s.close()
                with contextlib.suppress(Exception):
                    proc.wait(timeout=2)

                # [车机重启续录] 先分清「设备掉了（重启 / 拔线）」与「设备还在、
                # screenrecord 自己崩了」。旧实现不看设备状态也不退避：重启的
                # 二三十秒里每次拉起的 adb 都立刻 EOF，MF_RESTART_MAX(20) 在一两
                # 秒内就被烧光 → 判死 → controller 自动收尾，整场录制结束。
                # 「录制期间重启车机」因此 100% 失效，这是本轮要修的主症状。
                online = device_present(self.adb, self.serial)
                if online is False:
                    # 掉线等待**不占**续流次数：设备回来就继续往同一个 writer 写。
                    if not self._wait_device_back():
                        if self._stop.is_set():
                            break
                        self._error = self._error or (
                            f"设备在 {MF_REBOOT_WAIT_S:g} 秒重连窗口内未恢复，"
                            "已停止录制（此前已录内容保留）")
                        break
                else:
                    got_bytes = self._stats.get("raw_bytes", 0) > read_at_spawn
                    seg_s = max(0.0, time.time() - seg_start)
                    if got_bytes and seg_s >= MF_HEALTHY_SEG_S:
                        # 段落得够久：链路是健康的（正常 180s 一滚也是走这里），
                        # 不算「续流失败」，不消耗额度、并清掉偶发退避计数。
                        self._stats["quick_fails"] = 0
                    elif got_bytes:
                        # 短暂断续（重日志拉满 USB 带宽 / adb 抖动）：计数并限次，
                        # 防止病态链路无限空转。
                        restarts += 1
                        self._stats["quick_fails"] = 0
                        if restarts > MF_RESTART_MAX:
                            self._error = self._error or (
                                f"screenrecord 已续流 {MF_RESTART_MAX} 次后仍中断，停止录制")
                            break
                    else:
                        # 拉起来了却一帧都没有：设备在线但录屏不可用（系统刚重启
                        # 还没就绪 / ROM 拒绝）。按「未就绪」计次，另给一份更宽的
                        # 额度，别把正常续流次数白白烧在空转上。
                        self._stats["quick_fails"] = self._stats.get("quick_fails", 0) + 1
                        if self._stats["quick_fails"] > MF_QUICK_FAIL_MAX:
                            self._error = self._error or (
                                f"screenrecord 连续 {MF_QUICK_FAIL_MAX} 次没有产出任何画面"
                                "（设备在线但录屏不可用），已停止录制")
                            break
                        # 退避：立刻重连往往撞上同一个诱因（系统尚未就绪 / USB
                        # 带宽被满缓冲日志拉满 / logd 重启）。梯度 1s→2s→…→8s 封顶。
                        delay = min(
                            MF_RESTART_BACKOFF_S * (2 ** min(
                                self._stats["quick_fails"] - 1, 6)),
                            MF_RESTART_BACKOFF_MAX_S)
                        if self._stop.wait(delay):
                            break
                if self._stop.is_set():
                    break
                # 重拉新进程，继续喂同一个 native session（handle 不变）。
                try:
                    read_at_spawn = self._stats.get("raw_bytes", 0)
                    seg_start = time.time()
                    new_proc = self._spawn_proc()
                    self._stats["restarts"] = restarts
                    # [竞态根治 v26] spawn 期间 stop 若恰好置位，_close_proc 可能
                    # 已先于 new_proc 赋值执行（terminate 旧进程并把 _proc 置空），
                    # 那新进程就无人关闭。这里复查：若 _proc 仍指向刚拉起的进程，
                    # 说明 _close_proc 没覆盖到它，主动关闭；若已被置空/替换，说明
                    # stop 已处理，不重复。两种情况都不留孤儿进程。
                    if self._stop.is_set():
                        with self._lock:
                            current = self._proc
                        if current is new_proc:
                            self._close_proc()
                        break
                    # [续流残段根治 v26] nal_buf 只吐"遇到下一起始码"的完整 NAL，
                    # 上一段进程 EOF 时末尾那条仍留在缓冲里。若直接让新进程的
                    # 数据续写进去，旧残段会与新进程首个 NAL 粘成畸形帧（实测
                    # 残段 65aabbcc 粘到新 SPS 前）。正确做法：先把旧残段作为本段
                    # 尾帧 flush 写入 native（不丢帧），再重建缓冲让新进程从关键帧
                    # 干净开始。仅在没有错误时才写尾帧，与正常收尾语义一致。
                    if not self._error:
                        for tail in nal_buf.flush():
                            with contextlib.suppress(Exception):
                                self.native.session_write_video(self._handle, tail)
                                self._stats["bytes"] += len(tail)
                    nal_buf = __import__(
                        "backend.mf_native", fromlist=["NalBuffer"]).NalBuffer()
                except Exception as ex:  # noqa: BLE001
                    self._error = self._error or f"screenrecord 续流失败：{ex}"
                    break
        except Exception as ex:  # noqa: BLE001  读线程异常记录原因，不吞
            self._error = self._error or f"读取 H264 流失败：{ex}"
        finally:
            # 正常 stop 时也要把缓冲里的最后一帧写入（[修复]：原实现用
            # `if not self._stop.is_set()` 挡住，而 stop() 会先置该标志，导致
            # 末帧永久丢失）。仅在记录过错误时才跳过尾部写入。
            if not self._error:
                for tail in nal_buf.flush():
                    try:
                        self.native.session_write_video(self._handle, tail)
                        self._stats["bytes"] += len(tail)
                    except Exception as ex:  # noqa: BLE001
                        # [收尾根治 v27] 与主循环(v21)口径一致："MF worker 调用超时"
                        # 是单 worker 被残留 drain / 重量操作挤占的排队等待；该
                        # write_video task 非 cancelable、仍在队列里最终执行，尾帧
                        # 数据不丢，finalize（FIFO 排在其后）能拿到完整数据。
                        # [结论更正 v28] 上一轮曾据此断言"成片已保存、只是假警告"——
                        # 这是误判：真机 12min 录制 finalize 同样超时且屏障(30s)先于
                        # finalize(60s)放弃，成片烂在 TEMP 真的丢了。尾帧超时本身仍
                        # 不应写成致命（否则掩盖真正失败），但"成片丢失"由 stop() 的
                        # 未捞回成片错误据实上报，绝不静默成功。真 native 错误仍上报。
                        if "MF worker 调用超时" in str(ex):
                            self._stats["write_timeout_streak"] = \
                                self._stats.get("write_timeout_streak", 0) + 1
                        else:
                            self._error = self._error or f"写入 H264 尾帧失败：{ex}"
                            break
            self._first_data.set()   # 即使失败也唤醒 wait，避免等满超时
            # [收尾慢根治 v21] 通知 stop()：本读线程的所有 native 调用（含切段
            # rotate 与上面的尾刷 write_video）都已投递完毕。stop() 等此信号后再
            # finalize，保证 worker 队列顺序为 [...write_video, rotate, finalize]，
            # 而非 [...finalize, 迟到的 write_video]（后者会顶过 30s 超时）。
            self._read_done.set()

    def _drain_stderr(self):
        # [缺陷修复·竞态] 先在本锁内快照 proc 引用，再取 stderr。旧实现
        # `stream = self._proc.stderr if self._proc is not None else None` 的
        # 判空与取属性是两步：stop/cancel 的 _close_proc 可在两步之间把 _proc
        # 置 None → AttributeError 抛在本方法 try 之外 → 消费线程无声死亡。
        # stderr 无人读时 adb 管道 64KB 写满会反向阻塞设备端，而线程死了连
        # 诊断痕迹都没有。快照后即使 _proc 被置空，本线程仍持有有效引用正常
        # 消费到 EOF（进程已 terminate，很快退出）。
        with self._lock:
            proc = self._proc
        stream = proc.stderr if proc is not None else None
        if stream is None:
            return
        try:
            tail = b""
            while not self._stop.is_set():
                line = stream.readline()
                if not line:
                    break
                tail = (tail + line)[-2048:]
            if tail:
                self._stderr_tail = tail.decode("utf-8", "replace").strip()[-300:]
        except Exception:  # noqa: BLE001, S110  后台读 stderr，失败不影响主流程
            pass

    # ---- 停止 / 取消 ---------------------------------------------------
    @property
    def failed(self):
        """读线程已自行结束且记录了错误（用户没点停止）。

        这种情况必须由 controller 自动收尾：否则 `_sessions` 永远留着，
        `_has_inflight_adb_sessions()` 会一直为真、压住 adb 自愈，界面也
        永远停在「录制中」。
        """
        return bool(self._error and self._read_done.is_set()
                    and not self._user_stop)

    @property
    def error(self):
        """首个失败原因（没有错误时为空串），供 controller 据实播报。"""
        return self._error

    def take_reboot_wait_note(self):
        """取走「刚进入等待重启」标记（一次性，给 controller 播报用）。"""
        if not self._reboot_wait_note:
            return False
        self._reboot_wait_note = False
        return True

    def take_resumed_note(self):
        """取走「刚恢复连接、已继续录制」标记（一次性，给 controller 播报用）。"""
        if not self._resumed_note:
            return False
        self._resumed_note = False
        return True

    def _stop_producers(self):
        """[多设备收尾根治 v31·阶段1] 停 adb 进程 + 停音频定时器 + 等读线程退出。

        执行完后本会话不再向 worker 投递任何 write_video / drain。stop_all 先对
        所有会话跑完本阶段，再全局清队列、最后逐个 finalize，杜绝 A 的 finalize
        被设备 B（尤其卡死重启那台）仍在投递的 write_video 顶过 60s——真机 2 台
        设备收尾 249s 仍丢成片即此病根。单设备 stop() 行为完全不变。
        """
        self._user_stop = True
        self._stop.set()
        self._stop_drain()          # 先停音频排空定时器，再 finalize
        # [收尾根治 v27] 停定时器后立刻撤销 worker 队列里尚未执行的 drain。
        # 读线程 finally 的尾帧 write_video 在 _join_threads() 期间投递；旧实现
        # 把撤销 drain 放在 _join_threads() 之后、finalize 之前，尾帧 write_video
        # 会先排在残留 drain 后面被顶过 30s → 超时误报 + 收尾拖慢。此处提前撤销，
        # 让尾帧与 finalize 都不被挤占。定时器已停、不会再投新 drain；音频完整性
        # 仍由 finalize 内部的 drain_audio() 有界排空保证，撤销不丢音频。
        drop = getattr(self.native, "drop_queued_drains", None)
        if drop is not None:
            with contextlib.suppress(Exception):
                drop()
        self._close_proc()
        self._join_threads()

    def stop(self):
        """单设备收尾入口：停 producer → finalize（多设备走 stop_all 三阶段）。"""
        self._stop_producers()
        return self._finalize()

    def _finalize(self):
        """[多设备收尾根治 v31·阶段3] mark mic stop → finalize → barrier → publish。"""
        if not self._handle:
            _rlog.event("mf", "finalize_skipped", level="WARNING",
                        serial=getattr(self, "serial", ""),
                        reason=self._error or "会话未创建")
            return [], self._error or "会话未创建"
        _rlog.event("mf", "finalize_begin", serial=getattr(self, "serial", ""),
                    stem=getattr(self, "stem", ""))
        with self._lock:
            with contextlib.suppress(Exception):
                self.native.session_mark_mic_stop(self._handle)
        paths = []
        err = self._error
        # [收尾根治 v22] finalize 之前，撤销 worker 队列里尚未执行的音频 drain。
        # 长录制切段（do_rotate，重量 Finalize+MoveFile+重建 writer，数十秒）占住
        # 单 worker 期间，200ms 定时器持续投递 drain；它们只在各自 call() 超时
        # （10s）后才被标 cancelled，切段结束时队尾仍有一批会真正执行的 drain
        # 排在 finalize 前面，把 finalize 顶过 60s 超时——这是超时点第 5 次转移
        # （drain→write15s→finalize60s→write30s→finalize60s）的真正病根：重量操作
        # 与高频 drain 共用单 FIFO 队列。drain 是尽力维护调用，音频完整性由
        # finalize 内部的 drain_audio() 有界排空保证，撤销排队 drain 不丢音频。
        drop = getattr(self.native, "drop_queued_drains", None)
        if drop is not None:
            with contextlib.suppress(Exception):
                drop()
        # [真失败根治 v29] 撤销本会话残留的 write_video 僵尸，让 finalize 立即
        # 排到队首执行。root cause：write_video 是非 cancelable 的高频调用，超时
        # 后 v21 降级策略让读线程继续投递，每次超时留一个僵尸 task 在队列里；
        # 长录制（真机 10min）worker 掉速 → 僵尸堆积 → finalize 投队尾被逐个执行
        # 顶过 60s → 屏障 90s 也排不上 → 成片来不及改名落盘 → "未捞回成片"、
        # 收尾 224s。此时读线程已退出（_join_threads 保证）、不会再生新帧，队列
        # 里残留的全是迟到僵尸；按本会话句柄精准撤销（多设备共享 worker 不误伤
        # 他机在途帧），finalize 随即执行。尾部最多丢已在队列未执行的几帧，远好
        # 过整段成片丢失 + 收尾卡死。老 native/替身无此接口时静默降级。
        drop_video = getattr(self.native, "drop_queued_video_writes", None)
        if drop_video is not None:
            with contextlib.suppress(Exception):
                drop_video(self._handle)
        # [修复] finalize 失败（overflow / SinkWriter::Finalize 报错）必须转成
        # 可读原因上抛，否则 paths=[] + err="" 会被 controller 当成"正常停止但
        # 无产物"，用户看不到任何失败提示。
        timed_out = False
        try:
            paths = self.native.session_finalize(self._handle)
        except Exception as ex:  # noqa: BLE001
            # [收尾根治 v22] 区分"worker 调用超时"与真 native 错误。超时时 finalize
            # task 仍非 cancelable 地留在 worker 队列里、随后会执行并落盘 .mp4；
            # 只是调用方已放弃、拿不到 out buffer 里的路径。此时不能马上 teardown：
            # 先投递屏障等该 finalize 真正跑完，再从 work_dir 捞出已发布产物，
            # 避免"明明成片了却报失败、产物还丢在 TEMP"的老问题。真 native 错误
            # （overflow / Finalize 报错）task 已执行且失败，无需屏障兜底。
            if "MF worker 调用超时" in str(ex):
                timed_out = True
                _rlog.event("mf", "finalize_timeout", level="WARNING",
                            serial=getattr(self, "serial", ""))
            else:
                err = err or f"同源合成失败：{ex}"
                _rlog.error("mf", ex, scope_detail="finalize",
                            serial=getattr(self, "serial", ""))
        if timed_out:
            # [结构性根治 v33] finalize 超时后，旧实现投递 worker_barrier 等 task
            # 跑完。但屏障本身就是一次 worker.call，与卡住的 finalize 同在单 FIFO
            # 队列里：worker 被"正在执行的 native 调用"占住时，屏障跟着一起超时，
            # 既不证明成片已落盘，又随 worker.stop() 一起被丢弃——这是 v27~v32
            # 反复"未捞回成片"却屡修不中的结构性病根。
            # 新策略：屏障仍投一次（worker 健康时能最快确认 finalize 跑完），但
            # **不作为唯一落盘判据**；随后直接轮询工作目录观察 .tmp.mp4→.mp4 的
            # 原子改名（绕开被污染的 worker 队列）。只要 native 的 finalize task
            # 最终执行到 MoveFile，文件系统轮询就能捞回成片，不再因屏障自身超时
            # 而误判"未捞回"。
            barrier_ok = False
            barrier = getattr(self.native, "worker_barrier", None)
            if barrier is not None:
                with contextlib.suppress(Exception):
                    barrier_ok = bool(barrier(timeout=BARRIER_RECOVER_TIMEOUT_S))
            if barrier_ok:
                # 屏障成功返回 = worker 健康、队列已排到屏障，finalize task 必已跑完；
                # 单次扫描即可，无需额外轮询（不让健康路径的收尾变慢）。
                recovered = self._recover_published_from_workdir()
            else:
                # 屏障超时/失败 = worker 可能被卡死的 native 调用占住；改用纯文件
                # 系统轮询兜底，等待 finalize task 最终把 .tmp.mp4 改名落盘。
                _rlog.event("mf", "finalize_barrier_timeout", level="WARNING",
                            serial=getattr(self, "serial", ""))
                recovered = self._wait_published_in_workdir(
                    self._recover_published_from_workdir, PUBLISH_POLL_EXTRA_S)
            _rlog.event("mf", "finalize_recovered",
                        level="INFO" if recovered else "WARNING",
                        serial=getattr(self, "serial", ""), recovered=bool(recovered))
            if not recovered:
                # [成片抢救 v34] 正式 .mp4 没出现，但 .tmp.mp4 可能已写完 moov
                # （SinkWriter::Finalize 完成、只差 MoveFile 改名，而 worker 正卡在
                # 改名或之后）。此前明确排除 .tmp.mp4 导致"成片明明在磁盘上却报丢"。
                # 这里就地把它原子改名为正式 .mp4 捞回——纯文件系统操作，不碰卡死的
                # worker，且改名前必验 moov，绝不发半成品（v28 据实失败原则不变）。
                recovered = self._recover_finalized_tmp()
            if recovered:
                # 成片确实已落盘：超时只是"等不及回传路径"的假失败，按正常产物搬运。
                # err 在超时分支未写，保持为 self._error；捞回成功不新增错误。
                paths = list(paths) + recovered
            else:
                # [真失败根治 v28] 既没拿到回传路径也没捞到成片：如实上报，绝不
                # 静默报成功。用直接赋值覆盖作为主错误上抛——旧实现 `err or ...`
                # 会被前面记下的尾帧超时等诊断错误短路，把"没成片"这一致命结果
                # 掩盖成一条无害警告，controller 再据 files 里的 logcat 谎报成功。
                # [诊断落地 v33/v34] 附上带外 phase 卡死点、native 统计与工作目录
                # 快照，让真机日志一锤定音定位病根（不再盲改）。
                err = "同源合成失败：MF worker 调用超时，未捞回已发布成片"
                diag = self._failure_diagnostics()
                if diag:
                    err = f"{err}（诊断：{diag}）"
        # [EDR 误报缓解] native 产物在 TEMP 工作目录里：只在 finalize 成功后
        # 把成品 copy 回用户保存目录。copy 失败或未落盘的产物不入列表并明确
        # 上报（work_dir 留待下次启动清理，返回 TEMP 路径没有意义），绝不误报成功。
        published, pub_err = self._publish_to_save_dir(paths)
        _rlog.event("mf", "finalize_done",
                    level="INFO" if published and not err else "WARNING",
                    serial=getattr(self, "serial", ""),
                    published=len(published), err=err or pub_err or "")
        err = err or pub_err
        # session_destroy 同样经 worker.call 投递，FIFO 保证它排在 finalize 之后，
        # finalize 执行时 handle 仍有效，无 use-after-free；worker 真挂死时 destroy
        # 自身也会超时，被 _teardown_native 的 suppress 吞掉，不冒崩溃风险。
        self._teardown_native(discard=False)
        return published, err

    def _recover_published_from_workdir(self):
        """[收尾根治 v22] 扫描工作目录里已原子发布的 .mp4（排除 .tmp.mp4）。

        finalize 超时兜底：native 已把 .tmp.mp4 改名为 .mp4 并记入 published_，
        但 Python 侧因超时丢失了回传路径。这里直接扫描工作目录把成片捞回。
        只认正式 .mp4、不认 .tmp.mp4 半成品，避免把损坏文件当用户产物。
        """
        if not self.work_dir:
            return []
        try:
            import glob
            # [串味根治 v26] 所有设备会话共享一个 work_dir（start_all 里共建），
            # 各设备靠 stem 前缀隔离。若按 *.mp4 全捞，设备 A finalize 超时时会把
            # 设备 B 的成片也当自己的产物发布（重复/错配给用户）。只捞本会话 stem
            # 开头的正式 .mp4——native 命名规则是 {stem}_pN.mp4。
            pat = os.path.join(long_path(self.work_dir), "*.mp4")
            all_published = [p for p in glob.glob(pat)
                             if not p.lower().endswith(".tmp.mp4")]
            if not getattr(self, "_strict_recover", False):
                return sorted(all_published)
            # 多设备共享 work_dir：native 文件名是 {stem}_pN.mp4，stem 用原生值
            # （controller 传入时已净化），必须与之一致、不可二次净化，否则前缀
            # 失配反而捞不到成片。只保留本会话 stem 的成片，杜绝串味。
            prefix = self.stem + "_p"
            return sorted(p for p in all_published
                          if os.path.basename(p).startswith(prefix))
        except Exception:  # noqa: BLE001  扫描失败不影响主流程
            return []

    def _wait_published_in_workdir(self, recover_fn, budget_s):
        """[结构性根治 v33] 轮询工作目录等待成片原子落盘，绕开被污染的 worker 队列。

        与"投递 worker 屏障再扫一次"的本质区别：屏障本身是 worker.call，worker
        被卡死的 native 调用占住时它一起超时、且随 worker.stop() 被丢弃，无法
        可靠证明 finalize task 是否跑到 MoveFile。本方法只观察文件系统——native
        的 finalize task 一旦真正执行到 close_writer 里的 MoveFileExW，.tmp.mp4
        就会原子改名为正式 .mp4，这里随即捞回。不向 worker 追加任何任务，不依赖
        屏障的存活，让"慢但没死"的 finalize 有机会靠文件事实被救回。

        recover_fn 是 _recover_published_from_workdir 的引用（注入便于单测）。
        预算含首次立即扫描；仅在没有产物且预算未耗尽时短间隔轮询。任何异常都
        按"本轮未捞回"处理，绝不让诊断逻辑反过来打断收尾。
        """
        deadline = time.monotonic() + max(0.0, budget_s)
        while True:
            try:
                found = recover_fn()
            except Exception:  # noqa: BLE001
                found = []
            if found:
                return found
            if time.monotonic() >= deadline:
                return []
            time.sleep(min(PUBLISH_POLL_INTERVAL_S,
                           max(0.0, deadline - time.monotonic())))

    def _has_moov(self, path):
        """[成片抢救 v34] 判断 MP4 是否已写入 moov atom（= 已 Finalize、可播放）。

        判据：moov 在文件尾部，只扫头/尾各 4MB，长路径安全。无 moov 的
        .tmp.mp4 是未 Finalize 的半成品，绝不能当用户产物。
        """
        try:
            lpath = long_path(path)
            size = path_getsize(lpath)
            if size < 64:
                return False
            scan = 4 * 1024 * 1024
            with open(lpath, "rb") as f:
                if b"moov" in f.read(min(size, scan)):
                    return True
                f.seek(max(0, size - scan))
                return b"moov" in f.read()
        except Exception:  # noqa: BLE001  判据失败按"无 moov"处理，绝不误发半成品
            return False

    def _recover_finalized_tmp(self):
        """[成片抢救 v34] 把已 Finalize 却未改名的 .tmp.mp4 原子发布为正式 .mp4。

        病根：worker 被 native 同步调用占死时，finalize task 永远排不到 MoveFileEx，
        磁盘上只剩 .tmp.mp4（可能已写完 moov）。此前 Python 只认正式 .mp4、明确
        排除 .tmp.mp4，于是"成片明明在磁盘上、却报未捞回"。本方法绕开卡死的 worker
        直接检查：本会话的 .tmp.mp4 若已含 moov（说明 SinkWriter::Finalize 已完成、
        只差改名这一步），就地原子改名为 .mp4 并纳入产物。这是纯文件系统操作，不
        向 worker 投递任何任务、不碰 COM；改名前必须确认 moov，绝不把无 moov 的
        半成品当用户视频（坚守 v28 据实失败原则）。

        返回捞回的正式 .mp4 路径列表（可能为空）。多设备共享 work_dir 时按本会话
        stem 前缀隔离，杜绝串味。
        """
        if not self.work_dir:
            return []
        recovered = []
        try:
            import glob
            pat = os.path.join(long_path(self.work_dir), "*.tmp.mp4")
            for tmp in sorted(glob.glob(pat)):
                base = os.path.basename(tmp)
                if not base.startswith(self.stem):
                    continue
                if not self._has_moov(tmp):
                    continue
                final = tmp[:-len(".tmp.mp4")] + ".mp4"
                try:
                    os.replace(long_path(tmp), long_path(final))
                    recovered.append(final)
                except Exception:  # noqa: BLE001  改名失败不该成片，跳过
                    continue
        except Exception:  # noqa: BLE001, S110  扫描失败不影响主流程
            pass
        return recovered

    def _failure_diagnostics(self):
        """[诊断落地 v33] 收尾失败时采集 native 统计 + 工作目录文件快照。

        六轮"未捞回成片"都只有一句超时文案、没有任何内部数据，无法判断究竟是
        视频流断（video_bytes=0）、音频没写（audio_frames=0）、音频溢出（dropped
        很大）还是 worker 严重积压（queue_peak_ms 很大）。这里把 native 早已暴露
        却从未采集的 stats 和工作目录里 .tmp.mp4/.mp4 的尺寸快照拼成一段可读串，
        附到错误文案里，让下一次真机日志一锤定音定位病根，避免继续盲改。
        全程防御式访问：拿不到就返回空串，绝不影响失败上报本身。
        """
        parts = []
        # [诊断 phase v34] 带外读卡死点：不经 worker，worker 全卡时仍能拿到。
        # 它比 stats 更可靠——stats 走 worker 队列、卡死时超时降级为空（本次真机
        # 日志就没有 native 部分），phase 用原子读不受影响。
        try:
            code, name = self.native.diag_phase()
            parts.append(f"phase={code}({name})")
        except Exception:  # noqa: BLE001, S110  诊断绝不打断失败上报
            pass
        try:
            stats = self.native.session_stats(self._handle) if self._handle else {}
        except Exception:  # noqa: BLE001
            stats = {}
        if stats:
            parts.append(
                "native(video_bytes={video_bytes},audio_frames={audio_frames},"
                "dropped={dropped},queue_peak_ms={queue_peak_ms}ms)".format(**stats))
        if self.work_dir:
            try:
                import glob
                pat = os.path.join(long_path(self.work_dir), "*")
                names = []
                for p in sorted(glob.glob(pat)):
                    base = os.path.basename(p)
                    if not base.startswith(self.stem):
                        continue
                    try:
                        size = path_getsize(p)
                    except Exception:  # noqa: BLE001
                        size = -1
                    names.append(f"{base}={size}B")
                if names:
                    parts.append("workdir(" + ",".join(names) + ")")
            except Exception:  # noqa: BLE001, S110  诊断扫描失败不影响上报
                pass
        return ";".join(parts)

    def _publish_to_save_dir(self, paths):
        """把工作目录里的成品 copy 回用户保存目录。

        返回 (路径列表, 错误串)。设计要点：
          * work_dir=None（未启用 A 方案 / 老行为）：原样返回，零副作用；
          * 源文件是工作目录内的占位但不存在：过滤 + 上报，绝不误报成功；
          * 源文件不在工作目录（测试替身）：原样返回，由上层 path_exists 过滤；
          * 跨卷安全：用 shutil.copy2 而非 os.replace（TEMP 与保存目录常不同盘）；
          * copy 失败：不入产物列表并汇总错误上抛（work_dir 随后被删）。
        """
        if not paths or not self.work_dir:
            return list(paths or []), ""
        try:
            os.makedirs(long_path(self.save_dir), exist_ok=True)
        except Exception as ex:  # noqa: BLE001
            return list(paths), f"创建保存目录失败：{ex}"
        work_abs = os.path.abspath(self.work_dir)
        out, errs = [], []
        for p in paths:
            if not p:
                continue
            try:
                p_abs = os.path.abspath(p)
                # 是否位于工作目录内：真机产物在这里，测试替身的占位路径不在。
                try:
                    in_work = os.path.commonpath([p_abs, work_abs]) == work_abs
                except ValueError:  # 不同盘符（Windows）
                    in_work = False
                if not path_isfile(p):
                    if in_work:
                        # finalize 报了产物却没落盘：work_dir 留待下次启动清理，
                        # 绝不能把悬空 TEMP 路径当成功产物，过滤并明确上报。
                        errs.append(f"同源产物未落盘：{os.path.basename(p)}")
                    else:
                        out.append(p)   # 占位/替身路径，原样保留（上层 path_exists 过滤）
                    continue
                # [修复-防覆盖] 与项目其它产物链路（截图/logcat/perf/命令导出/wav）
                # 一致走 unique_path：保存目录已有同名文件时补 _2/_3...，绝不静默
                # 覆盖上一场用户已拿到的视频（"停止→立刻再开始"落在同一秒、stem
                # 时间戳相同即可触发）。suffixes 把后续打包的 .zip 一并视为占用。
                dst = unique_path(
                    os.path.join(self.save_dir, os.path.basename(p)),
                    suffixes=(".zip",))
                if p_abs != os.path.abspath(dst):
                    shutil.copy2(long_path(p), long_path(dst))
                out.append(dst)
            except Exception as ex:  # noqa: BLE001
                # 不加入产物列表：work_dir 留待下次启动清理，返回 TEMP 原路径
                # 没有意义且可能让上层误报成功；改为明确上报搬运失败。
                errs.append(f"搬运 {os.path.basename(str(p))} 失败：{ex}")
        return out, "; ".join(errs)

    def cancel(self):
        """取消：停 adb → native discard（不发布）→ 删临时文件。"""
        self._user_stop = True
        self._stop.set()
        self._stop_drain()          # 先停音频排空定时器，再 discard
        self._close_proc()
        self._join_threads()
        if self._handle:
            with contextlib.suppress(Exception):
                self.native.session_discard(self._handle)
        self._teardown_native(discard=False)
        return []

    def _close_proc(self):
        proc = self._proc
        if proc is None:
            return
        with contextlib.suppress(Exception):
            if proc.poll() is None:
                proc.terminate()
        with contextlib.suppress(Exception):
            proc.wait(timeout=5)
        with contextlib.suppress(Exception):
            if proc.poll() is None:
                proc.kill()
        for name in ("stdout", "stderr"):
            with contextlib.suppress(Exception):
                stream = getattr(proc, name, None)
                if stream is not None:
                    stream.close()
        with self._lock:
            self._proc = None

    def _join_threads(self):
        # [收尾慢根治 v21] 读线程必须"真正跑完"才能往下走 finalize。旧实现对所有
        # 线程一律 join 6s：长录制切段时读线程正阻塞在 120s 的 session_rotate 里，
        # 6s 超时后 stop() 就把 finalize 投递到 worker；读线程从 rotate 返回后迟到
        # 的尾刷 write_video 排在重量 finalize 后面被顶过 30s → 误报"写入 H264 流
        # 失败"、收尾拖 106s（真机 v20 症状，短录制无切段故正常）。
        # 修复：等 _read_done 信号（读线程在 finally 末尾置位），预算覆盖一次最坏
        # rotate(120s)+尾刷余量；stderr/drain 线程不投递 native 写调用，仍短 join。
        read = self._read_thread
        if read is not None and read.is_alive():
            # 预算需覆盖 session_rotate 的 120s 超时 + 尾刷几次 write_video。
            if not self._read_done.wait(timeout=READ_DONE_BUDGET_S):
                # 病态兜底：worker 真挂死时不能无限等界面；此时读线程仍活着，但
                # 再用一个短 join 收尾，避免留下非 daemon 线程（本线程均 daemon）。
                with contextlib.suppress(Exception):
                    read.join(timeout=2)
        for t in (self._err_thread, self._drain_thread):
            if t is not None and t.is_alive():
                with contextlib.suppress(Exception):
                    t.join(timeout=6)

    def _stop_drain(self):
        """通知并等待音频排空定时器退出（幂等）。"""
        self._drain_stop.set()
        t = self._drain_thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            with contextlib.suppress(Exception):
                t.join(timeout=6)
        self._drain_thread = None

    def _teardown_native(self, discard):
        if not self._handle:
            return
        with contextlib.suppress(Exception):
            if discard:
                self.native.session_discard(self._handle)
            self.native.session_destroy(self._handle)
        self._handle = 0

    def stats(self):
        return dict(self._stats)


class MFCaptureService:
    """多设备会话集合 + 进程级 native worker 生命周期。"""

    def __init__(self, native=None, adb="adb"):
        # [启动提速] native DLL 延迟到首次真正需要时才加载。
        # WebApi/__init__ 在程序启动同步路径上构造本服务；旧实现这里直接
        # MFNative() → ctypes.CDLL(adc_mf_sink.dll)，Windows 上加载一个依赖
        # Media Foundation/WASAPI 的 DLL 可达数百 ms，还要在杀毒实时扫描下
        # 更慢。但启动期没有任何代码读 available/error/build_id（唯一读
        # build_id 的地方是录屏开始时的播报 record.py），用户可能开程序后
        # 根本不录屏——这几百 ms 是纯白付。
        # 改为存 None + @property 懒加载：首次访问 self.native 时才构造，
        # 双检锁保证并发（两台设备同时点录屏）也只加载一次。显式传 native
        # （测试替身 / 注入）时行为不变，构造即固定。
        self._native = native
        self._native_lock = threading.Lock()
        self.adb = adb
        self._sessions = {}          # serial -> MFCaptureSession
        self._lock = threading.Lock()
        self._mic_started = False
        # [v37] 最近一次 start_all 的降级说明（麦克风不可用 → 本次纯视频）。
        # 空串 = 没有降级：带声录制或用户本来就没勾麦克风。
        self.degrade_note = ""
        # [EDR 误报缓解] 本次录制共用的系统 TEMP 工作目录（所有设备会话共享，
        # 各设备 stem 不同天然隔离）。收尾不删，留待下次启动 sweep_workdirs 清理。
        self._work_dir = None

    @property
    def native(self):
        """首次访问才加载 native DLL（启动提速）；显式注入的替身原样返回。"""
        if self._native is None:
            with self._native_lock:
                if self._native is None:
                    from backend.mf_native import MFNative  # 局部导入避免循环
                    self._native = MFNative()
        return self._native

    @native.setter
    def native(self, value):
        self._native = value

    @property
    def available(self):
        return self.native.available

    @property
    def error(self):
        return self.native.error

    @property
    def build_id(self):
        """native DLL 构建指纹（老 DLL 返回空串），供启动日志自证版本。"""
        try:
            return self.native.build_id()
        except Exception:  # noqa: BLE001  测试替身/老封装无此接口时降级为空
            return ""

    def start_all(self, serials, save_dir, stems, sizes, mic_endpoint=None,
                  with_audio=True):
        """启动全部设备会话；任一失败撤销全部，返回 (ok, 原因, 首路径映射)。

        `stems`/`sizes` 是与 serials 等长的序列或 serial->值 的字典。
        [v36 全走 MF] with_audio=False 表示纯视频录制：不启动 WASAPI 麦克风、
        不校验音频格式，给会话传 mic_fmt=None（→ native arate=0 无音轨模式）。
        [v37 麦克风降级] with_audio=True 但麦克风不可用 / 格式超出 AAC 支持范围时，
        **不再让整场录制失败**，而是降级为纯视频并把原因放进 self.degrade_note，
        由 controller 大声播报。详见 _start_mic_checked 的说明。
        """
        self.degrade_note = ""      # 每次启动都重置：不留上一次的降级说明
        _rlog.event("mf", "start", serials=",".join(serials),
                    with_audio=bool(with_audio), save_dir=save_dir,
                    build_id=self.build_id)
        if not self.available:
            _rlog.event("mf", "start_unavailable", level="ERROR",
                        error=self.error or "同源录制不可用")
            return False, self.error or "同源录制不可用", {}
        worker = self.native.start_worker()
        mic_fmt = None
        if with_audio:
            mic_fmt, note = self._start_mic_checked(mic_endpoint)
            if note:
                self.degrade_note = note
                _rlog.event("mf", "audio_degraded", level="WARNING",
                            reason=note, serials=",".join(serials))
            else:
                _rlog.event("mf", "audio_ready", mic_fmt=mic_fmt)
        # [EDR 误报缓解] 建系统 TEMP 工作目录：native 的所有 .tmp.mp4 写入、
        # 改名、取消删除都落这里，用户保存目录不再出现勒索特征文件操作。
        # 所有设备会话共享一个目录（stem 不同天然隔离）；收尾不删，留待下次
        # 启动由 tmpfiles.sweep_workdirs 后台清理，让"点停止"瞬间零批量删除。
        self._work_dir = tempfile.mkdtemp(prefix=MF_WORKDIR_PREFIX)
        # [串味根治 v26] 多设备共享同一 work_dir 时，兜底捞回必须按 stem 隔离，
        # 否则 A 超时捞回会把 B 的成片当 A 的产物发布。
        multi_device = len(serials) > 1
        started, first_err = {}, None
        for s in serials:
            stem = self._value(stems, s, f"record_{safe_name(s)}")
            size = self._value(sizes, s, None)
            width, height = self._parse_size(size, 1080, 1920)
            session = MFCaptureSession(
                self.native, s, save_dir, stem, width, height,
                mic_fmt=mic_fmt, adb=self.adb, size=size,
                work_dir=self._work_dir)
            session._strict_recover = multi_device
            ok, err = session.start()
            if ok:
                started[s] = session
                _rlog.event("mf", "session_started", serial=s, stem=stem,
                            size=size or "", with_audio=bool(mic_fmt))
            else:
                first_err = first_err or f"{s}：{err}"
                _rlog.event("mf", "session_failed", level="WARNING",
                            serial=s, stem=stem, reason=err)
                session.cancel()
        if not started:
            _rlog.event("mf", "start_failed", level="ERROR", reason=first_err)
            self._stop_mic()
            worker.stop()
            self.native.worker = None
            self._drop_work_dir()
            return False, first_err or "所有设备 H264 流启动失败", {}
        with self._lock:
            self._sessions.update(started)
        firsts = {s: sess._tmp_first for s, sess in started.items()}
        _rlog.event("mf", "start_done", count=len(started),
                    degraded=bool(self.degrade_note))
        return True, "", firsts

    def failed_serials(self):
        """返回「读线程已因错误自行结束」的在线会话 serial。

        只读快照，不清会话：真正的收尾走 stop_all（由 controller 的自动
        死亡收尾调用），避免这里消费掉错误后会话仍挂在 `_sessions` 里。
        """
        with self._lock:
            pairs = list(self._sessions.items())
        return [s for s, sess in pairs if getattr(sess, "failed", False)]

    def failed_reasons(self):
        """{serial: 首个失败原因}：给「意外中断」的收尾提示提供准确原因。"""
        with self._lock:
            pairs = list(self._sessions.items())
        return {s: getattr(sess, "error", "") for s, sess in pairs
                if getattr(sess, "failed", False) and getattr(sess, "error", "")}

    def reboot_wait_serials(self):
        """正在等设备重启后自动续录的设备（controller 据此豁免「设备移除强停」）。"""
        with self._lock:
            pairs = list(self._sessions.items())
        return [s for s, sess in pairs if getattr(sess, "reboot_wait", False)]

    def reboot_wait_notes(self):
        """取走「刚进入等待重启」的设备（一次性，controller 轮询播报）。"""
        with self._lock:
            pairs = list(self._sessions.items())
        return [s for s, sess in pairs if sess.take_reboot_wait_note()]

    def resumed_serials(self):
        """取走「刚恢复连接、已继续录制」的设备（一次性，controller 轮询播报）。"""
        with self._lock:
            pairs = list(self._sessions.items())
        return [s for s, sess in pairs if sess.take_resumed_note()]

    def stop_all(self):
        """[多设备收尾根治 v31] 三阶段收尾，返回 {serial: ([路径], 错误)}。

        旧实现串行 `sess.stop()`：A 停完 producer 才轮到 B，而 B 在读线程退出前
        仍在往共享 worker 投递 write_video；A 的 finalize 排在 B 的迟到帧后面被
        顶过 60s → 屏障 90s 也超时 → A 成片丢失。真机两台设备、其中一台中途卡死
        重启（读线程卡在续流、投递更持久）时收尾 249s 仍"未捞回成片"即此病根。

        三阶段：
          1) 对所有会话停 producer（置 stop / 停 drain / close proc / join 读线程），
             之后没有任何设备再投递新写入；
          2) 全局清空 worker 队列里所有会话残留的 drain + write_video 僵尸
             （此刻队列是静态的，撤销绝对安全）；
          3) 逐个 finalize —— 每个 finalize 都排到干净队首，立即执行落盘。
        """
        out = {}
        with self._lock:
            sessions = list(self._sessions.items())
            self._sessions.clear()
        try:
            # 阶段1：先停掉所有设备的 producer，杜绝收尾期间任何新写入投递。
            for _s, sess in sessions:
                sess._stop_producers()
            # 阶段2：全局清空共享 worker 队列的僵尸（drain + 所有会话的 write_video）。
            drop = getattr(self.native, "drop_queued_drains", None)
            if drop is not None:
                with contextlib.suppress(Exception):
                    drop()
            drop_all = getattr(self.native, "drop_all_video_writes", None)
            if drop_all is not None:
                with contextlib.suppress(Exception):
                    drop_all()
            # 阶段3：队列已净，逐个 finalize，成片及时落盘、互不顶。
            for s, sess in sessions:
                out[s] = sess._finalize()
        finally:
            self._stop_mic()
            if self.native.worker is not None:
                self.native.worker.stop()
                self.native.worker = None
            self._drop_work_dir()
        return out

    def cancel_all(self):
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        try:
            for sess in sessions:
                sess.cancel()
        finally:
            self._stop_mic()
            if self.native.worker is not None:
                self.native.worker.stop()
                self.native.worker = None
            self._drop_work_dir()

    def _drop_work_dir(self):
        """放弃本次工作目录的引用，**不在收尾瞬间删除**（幂等）。

        [EDR 误报缓解] 旧实现在此处对 TEMP 工作目录做一次集中 rmtree。亚信
        「未授权文件加密」盯的正是"写高熵 MP4 → 改名 → 批量删"的行为序列；
        即使前两步已搬进 TEMP，"点停止"这一刻仍紧跟一次目录级批量删除，仍是
        可疑信号。现在收尾只清引用、不碰磁盘：TEMP 里的中间态留给下次启动
        由 core.tmpfiles.sweep_workdirs 后台清理 —— 那时没有活跃录制会话，
        删除不会与写入/改名挤在同一瞬间。

        在 stop_all（成品已 copy 回保存目录）/ cancel_all（丢弃半成品）/ 启动
        全失败三种收尾调用。目录残留由下次启动兜底清理，绝不影响本次结果。
        """
        self._work_dir = None

    def _stop_mic(self):
        if self._mic_started:
            with contextlib.suppress(Exception):
                self.native.mic_stop()
            self._mic_started = False

    def _start_mic_checked(self, mic_endpoint=None):
        """启动 WASAPI 麦克风并校验 AAC 可接受性；不可用时**降级为纯视频**。

        返回 (mic_fmt, note)：
          * (rate, bits, ch) + 空串 —— 带声录制，会话按该格式建 AAC 流；
          * None + 非空串 —— 本次降级纯视频，note 是给用户看的原因。

        为什么改成降级而不是拒绝启动
        ----------------------------
        旧实现在这条链路上有四道「直接 return False」：mic_start 失败、mic_format
        抛错、格式为 0、rate/ch 超出 AAC 支持范围。任何一道命中，用户点「开始录屏」
        得到的都是「⚠ 录屏未能启动（本次未产生视频）」——画面和声音**一起**没了。
        真机日志（48000Hz/**4 声道**阵列麦）就是这条路径：4 声道只是 AAC 编码器
        不接受的一种混音格式，却让一整场录制无法开始。
        画面才是录制的主体：声音拿不到应当降级 + 大声说明，而不是让用户一分钟
        视频都拿不到。

        降级前必须把已起来的采集停掉：不停会留下常驻 WASAPI 采集线程，下次录制
        复用它、格式还是上一次的（串味）。

        格式校验保留（而不是直接信任 native）：老 DLL 仍然会把设备的原始声道数
        （4/8…）原样报上来，不做校验就会按 4 声道声明 AAC 输入流，最终在
        Finalize 报 0xC00D4A45 —— 那才是真正的「无声坏片」。v37 的 native 已把
        非 1/2/6 声道下混成立体声后再上报，正常不会走到这里。
        """
        # 麦克风：native 内部采集；先启动并用其回读的真实格式建会话。
        # 降级路径**只停麦克风、绝不停 worker**：worker 是常驻 MTA 线程（已
        # MFStartup），紧接着就要用它建纯视频会话；停掉的话 write_video /
        # finalize 全部会超时，等于把刚降级救回来的录制又废掉。
        def _drop_mic():
            # 幂等停采集：mic_start 未成功时 native 侧是 no-op，调用安全。
            with contextlib.suppress(Exception):
                self.native.mic_stop()
            self._mic_started = False

        try:
            rc = self.native.mic_start(mic_endpoint, *DEFAULT_MIC)
        except Exception as ex:  # noqa: BLE001  异常转成降级说明，绝不冒泡成 500
            _drop_mic()
            return None, f"麦克风采集启动异常（{ex}），本次只录画面、不含声音"
        if rc != 0:
            # 先取原因再停：mic_stop 可能覆盖 native 的末次错误文本。
            reason = self.native.last_error() or f"错误码 {rc}"
            _drop_mic()
            return None, (
                f"麦克风不可用（{reason}），本次只录画面、不含声音"
                "；请在系统声音设置里确认输入设备可用后重试")
        self._mic_started = True
        # native 回读真实 mix format，顺序 (rate, bits, channels) 原样传给会话，
        # 保证音频流媒体类型与实际采集一致（否则 Finalize 0xC00D4A45）。
        try:
            mic_fmt = self.native.mic_format()
        except Exception as ex:  # noqa: BLE001
            _drop_mic()
            return None, f"读取麦克风格式失败（{ex}），本次只录画面、不含声音"
        # 记 native 回读的真实格式：4 声道 / 96kHz 阵列麦是否是「带声降级」的
        # 根因，光看用户描述永远猜不出来，这一行能直接定性。
        _rlog.event("mf", "mic_format",
                    rate=mic_fmt[0] if isinstance(mic_fmt, (tuple, list)) and len(mic_fmt) >= 3 else "?",
                    bits=mic_fmt[1] if isinstance(mic_fmt, (tuple, list)) and len(mic_fmt) >= 3 else "?",
                    channels=mic_fmt[2] if isinstance(mic_fmt, (tuple, list)) and len(mic_fmt) >= 3 else "?",
                    endpoint=bool(mic_endpoint))
        if (not isinstance(mic_fmt, (tuple, list)) or len(mic_fmt) != 3
                or any(not isinstance(x, int) or x <= 0 for x in mic_fmt)):
            _drop_mic()
            return None, (
                f"麦克风格式非法（{mic_fmt}），无法建音频流，"
                "本次只录画面、不含声音")
        # [修复-0xC00D4A45 第三根因] 系统 AAC 编码器只接受 44100/48000 Hz、
        # 1/2/6 声道。WASAPI mix format 若为 96000/192000 等或非常规声道数，
        # SetInputMediaType/WriteSample 会失败 → 音频流 0 sample → Finalize
        # 生成不了 esds box 报 0xC00D4A45。故启动前先判，命中则纯视频降级
        # （native 已把位深统一为 16，这里只校验 rate/ch）。
        mic_rate, _mic_bits, mic_ch = tuple(mic_fmt)[:3]
        if mic_rate not in (44100, 48000):
            _drop_mic()
            return None, (
                f"麦克风采样率 {mic_rate}Hz 超出系统 AAC 编码器支持范围"
                "（44.1/48kHz），本次只录画面、不含声音"
                "；可在系统声音设置里把输入设备改为 48kHz 后重试")
        if mic_ch not in (1, 2, 6):
            _drop_mic()
            return None, (
                f"麦克风声道数 {mic_ch} 超出系统 AAC 编码器支持范围"
                "（1/2/6 声道），本次只录画面、不含声音"
                "；如需带声录制，请在系统声音设置里改用双声道输入设备")
        return tuple(mic_fmt)[:3], ""

    @staticmethod
    def _value(src, key, default):
        if src is None:
            return default
        if isinstance(src, dict):
            return src.get(key, default)
        return default

    @staticmethod
    def _even(v):
        """H264/MP4 编码要求宽高为偶数：向下取偶。"""
        v = int(v)
        return v if v % 2 == 0 else v - 1

    @classmethod
    def _parse_size(cls, size, dw, dh):
        if not size:
            return cls._even(dw), cls._even(dh)
        try:
            w, h = str(size).lower().split("x")
            return cls._even(w), cls._even(h)
        except Exception:  # noqa: BLE001  非法尺寸退回默认
            return cls._even(dw), cls._even(dh)

    def stats(self):
        with self._lock:
            return {s: sess.stats() for s, sess in self._sessions.items()}

    def sync_drifts(self):
        """[音画同步 v41] 各会话「视频时间轴 - 音频时钟」的残差（毫秒，正=视频偏长）。

        收尾前调用（stop_all 会清空会话表），由 controller 记进运行日志：真机据此
        确认「绝对位置回拉」是否把偏差压住（修复前会随录制时长涨到数秒），不必用
        ffprobe 解析成片。native 无此导出（老 DLL）/ 测试替身时返回空 dict。
        """
        fn = getattr(getattr(self, "native", None), "session_drift_ms", None)
        if fn is None:
            return {}
        with self._lock:
            items = list(self._sessions.items())
        out = {}
        for serial, sess in items:
            handle = getattr(sess, "_handle", None)
            if not handle:
                continue
            with contextlib.suppress(Exception):
                ms = fn(handle)
                if ms is not None:
                    out[serial] = int(ms)
        return out
