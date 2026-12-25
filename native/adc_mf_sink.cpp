/*
 * adc_mf_sink.cpp —— 同源录屏 native 实现（Windows only, x64）
 * =============================================================
 * 视频（设备端 screenrecord 输出的裸 H264 ES）与麦克风（本机 WASAPI capture）
 * 在**同一个 Media Foundation SinkWriter** 里按统一 QPC(100ns) 时基写入，
 * 直接产出 H264+AAC 的 MP4，去掉 ffmpeg 后处理。多设备并发时每设备一个
 * SinkWriter，麦克风采集一次后**广播**给所有会话（全场共用一条）。
 *
 * 依赖：仅 Windows 系统 DLL（mfplat/mfreadwrite/mf / ole32 / propsys /
 *       mmdevapi / avrt）。MSVC 编译。**无第三方二进制、无 GPL。**
 * 链接库：mfplat.lib mfreadwrite.lib mfuuid.lib ole32.lib propsys.lib
 *         uuid.lib advapi32.lib
 *
 * ┌─────────────────────────────────────────────────────────────────────┐
 * │ [NEEDS-VERIFY] 本文件在 Linux 沙箱内编写，无法用 MSVC 编译验证。     │
 * │ 必须在 Win11 x64 真机上按 Microsoft Learn 逐条核对：                 │
 * │  1. [已移除] 原用 moov 前置属性让 moov 写在 mdat 前，真机 Finalize   │
 * │     二次 seek/remux 时稳定报 E_ACCESSDENIED(0x80070005)。本地播放    │
 * │     无需 faststart，已改回 sink 默认的 moov-after-mdat 布局。         │
 * │  2. [已修复] H264 的 SPS/PPS（MF_MT_MPEG_SEQUENCE_HEADER）必须在      │
 * │     AddStream 前注入；旧实现在 create() 提前建首段 writer 致 header 空，│
 * │     真机首段收尾报 0xC00D4A45。已改为收到 SPS+PPS 后才创建首段 writer。│
 * │  3. 系统 AAC MFT 的 PCM 输入位深/采样率矩阵（音频已用 AAC 目标规避    │
 * │     裸 PCM 喂 MP4 sink 的 0xC00D4A45）。                              │
 * │  4. WASAPI 共享模式 + IAudioClient/IMMDeviceEnumerator 线程模型；    │
 * │     默认设备热切换（GetId 变化）重建 client 的时序。                 │
 * │  5. H264 ES 无内建时间戳：native 按 AU 顺序补 QPC 时间戳，60min 漂移 │
 * │     须实测；AAC 编码器是否要求 sample 严格等距。                     │
 * └─────────────────────────────────────────────────────────────────────┘
 */

#include "adc_mf_sink.h"

#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <mferror.h>
#include <propsys.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <objbase.h>
#include <mmreg.h>       // WAVEFORMATEXTENSIBLE（SubFormat GUID 的权威偏移来源）
#include <string>
#include <vector>
#include <deque>
#include <mutex>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <cstddef>       // offsetof

#pragma comment(lib, "mfplat.lib")
#pragma comment(lib, "mfreadwrite.lib")
#pragma comment(lib, "mfuuid.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "propsys.lib")
#pragma comment(lib, "uuid.lib")
#pragma comment(lib, "advapi32.lib")

#define IF_FAILED_RETURN(hr, msg) do { HRESULT __hr = (hr); if (FAILED(__hr)) { set_error(__hr, msg); return __hr; } } while (0)

/* [构建指纹] 每次改动本文件语义时必须更新本串。Python 在启动提示里显示，
 * 真机日志据此判断运行的是不是重新编译过的 DLL —— 本文件所有修复都必须
 * 重新 cmake --build + cmake --install 才会生效。 */
// v17: native 录制逻辑未变（v10~v16 全部保留）；本轮修复在 Python worker 队列
// 层（超时 drain 撤销 + 排空容错 + 放宽 drain 超时），升指纹仅为让真机日志能
// 明确显示"已换成含本轮修复的整包"，避免再次拿旧 exe 验证。
// v20: 分段旋转的重量操作（Finalize+刷盘+重建 SinkWriter）从 write_video 的
// 30s 临界路径移出，改由 Python 收到 ADC_ROTATE_PENDING 后显式调用 adc_session_rotate
// （独立长超时）；close_writer 去掉 WRITE_THROUGH 强制刷盘。根治 3min+ 长录制
// 跨 170s 分段时 write_video 超时（真机"写入 H264 流失败 30s"元凶）。
// v23: native 语义未动（v21/v22 均为纯 Python 编排层修复），仅升指纹——让真机
// 日志能确认已换入含 v21（write_video 超时降级）+ v22（收尾撤销排队 drain +
// 超时捞回成片）修复的整包，避免拿旧 exe 反复验证。纯升指纹的先例见 v17。
// v24: 纯 Python 编排层续流修复（screenrecord 180s 到期自动续接）。
// v25: native 语义仍未动 —— 单文件完整录制由 Python 编排层忽略切段请求实现，
// 仅升指纹让真机确认整包含 v24（续流）+ v25（不再切段、产出 1 个完整视频）。
// v26: native 语义仍未动 —— 三处纯 Python 编排层录制缺陷修复：续流 NAL 残段
// 污染、多设备共享 work_dir 兜底捞回串味、续流窗口与 stop 竞态孤儿进程。仅升
// 指纹让真机确认整包含 v24~v26 全部录制修复。
// v27: native 语义仍未动 —— 两处纯 Python 编排层收尾缺陷：finally 尾帧 write_video
// 的"MF worker 调用超时"误判为致命失败（应降级为非致命，与主循环一致）、停止时
// 撤销排队 drain 太晚（提前到等读线程之前）。根治 12min 长录制"写入 H264 尾帧
// 失败"假警告 + 收尾 160s+。仅升指纹让真机确认整包含 v24~v27 全部录制修复。
// v28: native 语义仍未动 —— 三处纯 Python 编排层"真成片丢失 + 谎报成功"修复：
// ① finalize 超时后捞回屏障只用默认 30s（短于 finalize 的 60s 预算）→ 成片尚是
//    .tmp.mp4 就被放弃、随后被 worker.stop() 丢弃烂在 TEMP，改为显式 90s；
// ② "未捞回成片"致命错误被先前尾帧超时用 `err or ...` 短路掩盖，改为直接上抛；
// ③ controller 无视频成片却因 files 里有 logcat txt 谎报"已完成：1 个文件"，改为
//    据实报录屏失败并返回 ok=False。仅升指纹让真机确认整包含 v24~v28 全部录制修复。
// v29: native 语义仍未动 —— 根治 write_video 僵尸堆积顶住 finalize（长录制收尾
// 224s、成片丢失的真正病根）。write_video 是非 cancelable 高频调用，v21 超时降级
// 让读线程继续投递、每次超时留一个僵尸 task 在单 FIFO worker 队列；长录制 worker
// 掉速后僵尸堆积，finalize 投队尾被逐个执行顶过 60s、屏障 90s 也排不上。修复：
// MFWorker.call 增加 owner 标记，收尾（读线程已退出）时按会话句柄精准撤销队列里
// 残留的 write_video 僵尸，finalize 立即执行落盘；多设备共享 worker 不误伤他机。
// 仅升指纹让真机确认整包含 v24~v29 全部录制修复。
// v30: native 语义真改动 —— 根治长录制"快进/拖进度条花屏"。此前的实现从未给
// 视频 sample 设 MFSampleExtension_CleanPoint，MP4 sink 生成的 stss(sync sample
// table) 缺关键帧锚点；播放器 seek 只能落到非 IDR 的 P 帧、缺参考帧解不出 →
// 马赛克花屏（顺序播放参考链完整、正常，正是"快进才花屏"症状）。修复：
// flush_pending_au 检测 AU 内 IDR(NAL type=5)，push_sample 对该 sample 打
// CleanPoint + Discontinuity，让 stss 正确记录 seek 随机访问点。长录制每次
// screenrecord 续流的新 IDR 同样被标记。音画"一点点延迟"经审查属 v15/v16
// 累加式时钟在续流空档的固有残余，无实测数据不盲改（详见 FIX_NOTES）。
// v31: native 语义仍未动 —— 纯 Python 编排层多设备收尾修复。真机两台设备、
// 其中一台中途卡死重启时收尾 249s 仍丢成片：单 worker 单 FIFO，v29 只清本会话
// write_video，先 stop 的设备 finalize 被另一台仍在投递的写入顶过 60s。修复：
// stop_all 改两阶段（先停所有 producer → 全局清队列 → 逐个 finalize），新增按
// 全会话撤销 write_video 的能力。仅升指纹让真机确认整包含 v24~v31 全部录制修复。
// v32: native 语义仍未动 —— 纯 Python 编排层录制保全修复。真机录屏期间对别的
// 设备下发 adb 命令 + 满缓冲全级别 logcat(472MB) 占满 USB 带宽，设备轮询连续
// 超时触发 adb start-server 自愈，掐断在途 screenrecord H264 连接 → 收尾 237s
// "未捞回成片"。根因：adb server 自愈守卫 _has_inflight_adb_sessions 只查老路径
// video + logcat，漏了 MF 会话。修复：把 _rec_session(mf=True) 与
// mf_capture._sessions 纳入守卫，录制期间暂缓自愈。仅升指纹让真机确认整包含
// v24~v32 全部录制修复。
// v33: native 语义仍未动 —— 纯 Python 编排层收尾结构性修复 + 诊断落地。真机
// 单设备 224s 录制收尾 231s"未捞回成片"复发：finalize 超时后投递的 worker_barrier
// 本身也是 worker.call，worker 被卡住的 native 调用占住时屏障与 finalize 一起超时、
// 随 worker.stop() 被丢弃，无法证明成片落盘。修复：屏障超时后改用纯文件系统轮询
// 观察 .tmp.mp4→.mp4 改名，并首次把 native stats（video_bytes/audio_frames/dropped/
// queue_peak_ms）采集进失败文案，让下一次真机失败能定位病根、不再盲改。仅升指纹
// 让真机确认整包含 v24~v33 全部录制修复。
// v34: 带外 phase 诊断 —— 真机 681s 录制仍"未捞回成片"，诊断里连 native stats
// 都没有（session_stats 也是 worker.call，worker 卡死时同样超时降级）。根因：
// worker 被"正在执行的 native 同步调用"占死时，Python 的一切超时/清队列/轮询
// 都够不到它，且现有诊断通道本身也走 worker，永远拿不到卡死点。修复：加一个
// 纯原子、不经 worker、不碰 COM 的 phase 标记 adc_diag_phase()，在 write/drain/
// flush/WriteSample/Finalize/MoveFile 各阶段更新，卡死时带外直读即可一锤定音。
// 配合 Python 侧 moov 成片抢救（.tmp.mp4 已 Finalize 时直接改名捞回）。
// v35: 收尾卡死根治 —— v34 探针带出的真机日志一锤定音：6min 录制收尾 271s，
// phase=5(写音频样本 WriteSample-a) 全程无返回、.tmp.mp4 仅 3.2MB 无 moov，
// worker 被**单次 WriteSample 调用**彻底占死。根因（Microsoft Learn 权威文档）：
// SinkWriter 默认开启节流，"By default, the sink writer's WriteSample method
// limits the data rate by **blocking the calling thread**"。本程序所有写入走
// 单一 MTA worker，sink 落盘线程一旦被拖慢（EDR 实时扫描持续增长的 .tmp.mp4 /
// 慢盘 / 系统卡顿），节流阻塞发生在 WriteSample 内部且无任何超时——worker 被
// 无限期占死，finalize/屏障/文件轮询全部失效。修复三件套：
//   ① 创建 SinkWriter 时设 MF_SINK_WRITER_DISABLE_THROTTLING=TRUE：WriteSample
//     只把样本排进 sink 内部队列立即返回，永不阻塞 worker；积压由 Finalize 统一
//     冲刷。这是微软文档给出的唯一官方开关。
//   ② 音频时间戳门控：前置音频（writer 未建时积压、ts<seg_start）由"clamp 到 0"
//     改为丢弃——旧实现把一批样本全压在 t=0、相互重叠，污染 AAC 编码器/sink
//     时间轴；另加单调门控（rel_ts 非递减），杜绝设备热切换/乱序块的时间回退。
//   ③ dropped_/queue_peak_ms_ 改原子：它们被 WASAPI 采集线程与 worker 并发写、
//     stats 跨线程读，原来是非原子 long long/int（数据竞争 UB）。
// v36: 全走 MF —— 录屏不再依赖 ffmpeg，未勾麦克风时走"无音轨纯视频"模式。
// 约定 adc_session_create 的 arate<=0（Python mic_fmt=None）表示无音轨：
//   ① create() 不订阅 g_audio（不启动 WASAPI 回调，绝不"偷偷录音"）；
//   ② ensure_writer() 跳过 config_audio_stream（不建 AAC 轨，MP4 只有视频流）；
//   ③ drain_audio() 无音轨时跳过排空与补静音（无 AAC 流可写，补静音会向
//      astream_=0 写样本导致 E_INVALIDARG / 假失败）；
//   ④ finalize()/close_writer() 照常 Finalize + 发布：单视频流 MP4 合法可播。
// 带声路径（arate>0）行为与 v35 完全一致，一行未动。长视频靠 v24 续流 +
// v25 单文件（MF_SINGLE_FILE）写成 1 个完整 MP4，不需要 ffmpeg 分段合并。
// v37: 麦克风声道下混 —— 真机 48000Hz/**4 声道**阵列麦（双麦 + 双参考通道）
// 在 Python 侧被 AAC 的「1/2/6 声道」校验直接拒掉，用户勾了麦克风就整场录不了像
// （"录屏未能启动"、一个文件都没有）。根因是原生层把 WASAPI mix format 的声道数
// 原样上报/原样打包：AAC MFT 不支持 4 声道，就算放行也会 0xC00D4A45。
// 现在原生统一 aac_out_channels()：非 1/2/6 一律下混为立体声（同名左右折叠取
// 均值，不削顶），并把**下混后**的声道数报给 Python，保证声明格式 = 写入格式。
// 采集循环的 float32→PCM16 与位深分支合并进 convert_to_pcm16()（一次成型，
// 顺带消除"下混了却按原声道数打包"这类错位风险）。
// v38: WASAPI 目标格式下混 —— v37 的手动下混按索引 (0+2)/2、(1+3)/2 猜通道排列，
// 没读 dwChannelMask，对"双麦 + 双参考通道"阵列麦会把参考通道混进人声。现在优先
// 让 audio engine 直接输出 48k/16bit/2ch 目标格式：它内置重采样/声道下混，阵列麦
// 的波束成形 APO 就在这一层。目标格式被拒时自动回退 v37 路径（必须重新 Activate
// 新 client，否则 AUDCLNT_E_ALREADY_INITIALIZED 彻底无声）。
// v39: 音画绝对同步 —— v15/v16 的帧长校准只调「速度」：视频 ts 是帧长的累加，
// 某段时间帧到得比音频慢（录制开始同时抓 -b all 历史日志 / USB 被打满 / 设备
// 卡顿）会让观测帧长虚高、时间轴被拉长，且没有任何机制把多走的时长收回来 ——
// 偏差只增不减。真机物证：一段 97.5s 视频配 89.5s 音频（音频一路领先、越到
// 后面越早），用户反馈「前段能同步、后段音频稍早」。修复：①用
// 「sync_audio_hns_ + 上次排空至今的墙钟」作连续音频时钟（排空 200ms 一次，
// 直接用它会有台阶）；②在速度校准之外加「绝对位置回拉」：与音频时钟的偏差按
// ~25 帧吃掉、单帧最多 1/3 名义帧长，相邻 sample 仍严格递增。纯视频（无音轨）
// 走原累加逻辑，一行未动。
static const char* const kBuildId = "mf-20261225-lowfps-avsync-v40";

extern "C" const char* adc_build_id(void) { return kBuildId; }

/* [诊断 phase v34] 卡死点带外探针：纯 std::atomic<int>，任何线程可读、不加锁、
 * 不碰 COM/MF、不经 worker 队列。worker 被某个 native 同步调用占死时，Python
 * 用 adc_diag_phase() 直接读它即可知道最后停在哪一步——这是唯一在"worker 全卡"
 * 病态场景下仍然可靠的诊断通道（stats/最后错误都因走 worker 或加锁而失效）。
 * 阶段码与 backend/mf_native.py 的 PHASE_NAMES 严格对齐。
 * 0=空闲 1=write_video 2=drain_audio 3=flush_au 4=push_sample_v
 * 5=push_sample_a 6=ensure_writer 7=sink_finalize 8=movefile 9=finalize_done
 */
static std::atomic<int> g_diag_phase{0};
static inline void diag_phase(int p) { g_diag_phase.store(p, std::memory_order_relaxed); }
extern "C" int adc_diag_phase(void) {
    return g_diag_phase.load(std::memory_order_relaxed);
}

// [收尾慢根治 v20] write_video 的返回码约定（与 backend/mf_native.py 的
// ADC_OK / ADC_ROTATE_PENDING 严格对齐）：
// - 0：本帧写入成功、无需切段；
// - 1：本帧写入成功、但该切段了，请调用 adc_session_rotate。
// 用小正整数，绝不与 HRESULT（0x8xxxxxxx 高位为 1，转成 int 为负）冲突。
static const int ADC_OK = 0;
static const int ADC_ROTATE_PENDING = 1;

static std::mutex g_err_mtx;
static std::string g_last_error;

static void set_error(HRESULT hr, const char* what) {
    char buf[64];
    _snprintf_s(buf, sizeof(buf), "HRESULT 0x%08X", (unsigned int)hr);
    std::lock_guard<std::mutex> lk(g_err_mtx);
    g_last_error = std::string(what ? what : "MF 错误") + "（" + buf + "）";
}
static void set_error_text(const char* what) {
    std::lock_guard<std::mutex> lk(g_err_mtx);
    g_last_error = what ? what : "未知错误";
}
/* [诊断 v8] 0xC00D4A45 分路定位：把每路 WriteSample 实际成功数、各自最后一次
 * HRESULT、AAC 真实配置、SPS/PPS/seq-header 长度、float32 转换状态全写进错误文本。
 * 关键区别：a=是"尝试写入的 PCM 采样帧"，而 aws=是 AAC 流真正 WriteSample 成功的
 * 次数 —— 若 aws=0 说明 AAC 编码链一个样本都没被 sink 接受（esds 根因在音频）；
 * vws=0 则是视频流（avcC 根因）。两者区分后即可一锤定音，不再盲修。 */
static void append_error_stats(long long vb, long long af, long long dr,
                               long long vws, long long aws, long long vwf, long long awf,
                               HRESULT vlhr, HRESULT alhr, int ar, int ac, int ab,
                               int sps, int pps, int seqh, int flt, int ovf, int uns,
                               long long vfc, HRESULT vsim) {
    char buf[768];
    _snprintf_s(buf, sizeof(buf),
        " [诊断 v=%lldB a=%lldF d=%lld | vws=%lld vwf=%lld vlhr=0x%08X | "
        "aws=%lld awf=%lld alhr=0x%08X | aac=%dHz/%dch/%dbit | sps=%dB pps=%dB seqh=%dB | "
        "f32=%d ovf=%d uns=%d vfc=%lld vsim=0x%08X]",
        vb, af, dr,
        vws, vwf, (unsigned int)vlhr,
        aws, awf, (unsigned int)alhr,
        ar, ac, ab,
        sps, pps, seqh,
        flt, ovf, uns, vfc, (unsigned int)vsim);
    std::lock_guard<std::mutex> lk(g_err_mtx);
    g_last_error += buf;
}

extern "C" int adc_last_error(char* out, int out_cap) {
    if (!out || out_cap <= 0) return 0;
    std::lock_guard<std::mutex> lk(g_err_mtx);
    size_t n = g_last_error.size();
    if ((int)n > out_cap - 1) n = (size_t)(out_cap - 1);
    memcpy(out, g_last_error.c_str(), n);
    out[n] = '\0';
    return (int)n;
}

/* ------------------------- 全局 MF 生命周期 --------------------------- */

static void qpc_init();   // 前向声明（定义在"QPC 时基"小节）

static std::atomic<bool> g_mf_ready{false};
static DWORD g_owner_tid = 0;

extern "C" int adc_init(void) {
    // COM 单元：MTA 专用 worker 线程。若调用线程已 STA，返回 RPC_E_CHANGED_MODE，
    // 交给 Python 转中文提示——这就是"GUI 线程直接初始化立刻失败"的根因处理。
    HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    if (hr == RPC_E_CHANGED_MODE) {
        set_error_text("媒体基础必须在多线程单元(MTA)初始化：当前线程已是 STA。"
                       "请在专用后台 worker 线程初始化，不要在 UI 线程调用。");
        return (int)(HRESULT)RPC_E_CHANGED_MODE;
    }
    if (FAILED(hr) && hr != S_FALSE) { set_error(hr, "CoInitializeEx(MTA) 失败"); return (int)hr; }
    hr = MFStartup(MF_VERSION, MFSTARTUP_NOSOCKET);
    if (FAILED(hr)) { set_error(hr, "MFStartup 失败"); CoUninitialize(); return (int)hr; }
    qpc_init();   // 无论有没有麦克风都要初始化时基
    g_mf_ready.store(true);
    g_owner_tid = GetCurrentThreadId();
    return 0;
}

extern "C" void adc_shutdown(void) {
    if (!g_mf_ready.load()) return;
    if (g_owner_tid && GetCurrentThreadId() != g_owner_tid) {
        set_error_text("adc_shutdown 必须在 adc_init 的同一线程调用（线程关联错误，已跳过）");
        return;
    }
    MFShutdown();
    CoUninitialize();
    g_mf_ready.store(false);
    g_owner_tid = 0;
}

/* ------------------- QPC 时基 / annex-B 工具 -------------------------- */

static LARGE_INTEGER g_qpc_freq = {0};
static LARGE_INTEGER g_qpc_origin = {0};
static std::mutex g_qpc_mtx;

void qpc_init() {
    std::lock_guard<std::mutex> lk(g_qpc_mtx);
    if (g_qpc_freq.QuadPart == 0) {
        QueryPerformanceFrequency(&g_qpc_freq);
        QueryPerformanceCounter(&g_qpc_origin);
    }
}
static LONGLONG qpc_now_hns() {
    LARGE_INTEGER now; QueryPerformanceCounter(&now);
    std::lock_guard<std::mutex> lk(g_qpc_mtx);
    if (g_qpc_freq.QuadPart == 0) return 0;
    return (now.QuadPart - g_qpc_origin.QuadPart) * 10000000LL / g_qpc_freq.QuadPart;
}

/* annex-B → 单个 NAL（去起始码，保留 NAL header）。返回 NAL type 或 -1。 */
static int next_annexb_nal(const unsigned char* p, size_t len, size_t& pos,
                           const unsigned char** nal, size_t& nal_len) {
    while (pos + 3 <= len) {
        size_t sc = 0;
        if (p[pos] == 0 && p[pos+1] == 0 && p[pos+2] == 1) sc = 3;
        else if (pos + 4 <= len && p[pos] == 0 && p[pos+1] == 0 &&
                 p[pos+2] == 0 && p[pos+3] == 1) sc = 4;
        if (!sc) { ++pos; continue; }
        size_t start = pos + sc, end = start;
        // [根因修复 v13·花屏] 原循环 `while (end + 3 <= len)` 在 buffer 末尾会
        // 提前 2 字节退出：end 最多停在 len-3，导致每条 NAL 尾部被截掉 1~2 个
        // 真实载荷字节。切片(slice)尾部被截 → 解码出现马赛克/花屏。本地解码
        // 实证：17/17 条 NAL 被截、帧解码报 non-existing PPS；改为扫到 len 并对
        // 起始码判断逐项加长度守卫后 0/17 截断、15 帧全部正常解码。
        while (end < len) {
            if (end + 3 <= len && p[end] == 0 && p[end+1] == 0 && p[end+2] == 1) break;
            if (end + 4 <= len && p[end] == 0 && p[end+1] == 0 &&
                p[end+2] == 0 && p[end+3] == 1) break;
            ++end;
        }
        // end 已指向本 NAL 结束处（下一个起始码前，或数据块末尾）
        while (end > start && p[end-1] == 0) --end;   // trailing zero
        pos = end;
        *nal = p + start;
        nal_len = end - start;
        if (nal_len == 0) return -1;
        return (*nal)[0] & 0x1F;
    }
    return -1;
}

/* [根因修复 v12] Annex B 格式：微软 MPEG-4 文件接收器文档明确要求
 * "For h264/h265, MF_MT_MPEG_SEQUENCE_HEADER blob contains concatenated NAL
 *  units in Annex B format, along with their start codes"、以及
 * "bitstream must conform to H.264 Annex B: NALUs separated by 3/4-byte start
 *  codes"。此前实现把序列头和样本都改成 AVCC(4 字节长度前缀)，与文档相反：
 * sink 在 mdat 里原样写入了 AVCC 字节、找不到任何 AnnexB 起始码，视频流始终
 * 无法被解析 → WriteSample 从首帧后全报 E_UNEXPECTED(0x8000FFFF)、Finalize
 * 生成不了 avcC/stsd → 0xC00D4A45。改为统一输出 4 字节起始码的 AnnexB。 */
static const unsigned char kAnnexBStartCode[4] = {0x00, 0x00, 0x00, 0x01};

static void append_annexb_nal(std::vector<unsigned char>& out,
                              const std::vector<unsigned char>& nal) {
    if (nal.empty()) return;
    out.insert(out.end(), kAnnexBStartCode, kAnnexBStartCode + 4);
    out.insert(out.end(), nal.begin(), nal.end());
}

/* SPS/PPS → AnnexB 序列头：[00 00 00 01][SPS][00 00 00 01][PPS] */
static std::vector<unsigned char> make_seq_header(const std::vector<unsigned char>& sps,
                                                  const std::vector<unsigned char>& pps) {
    std::vector<unsigned char> h;
    append_annexb_nal(h, sps);
    append_annexb_nal(h, pps);
    return h;
}

/* 一个完整 AU 的所有 NAL → AnnexB 样本：[SC][NAL]... */
static std::vector<unsigned char> to_annexb(const std::vector<std::vector<unsigned char>>& nals) {
    std::vector<unsigned char> out;
    for (const auto& nal : nals) append_annexb_nal(out, nal);
    return out;
}

/* ------------------- 音频：WASAPI capture + 广播 ---------------------- */

struct AudioBlock {
    std::vector<unsigned char> pcm;
    LONGLONG ts_hns;
    LONGLONG dur_hns;
};
static const LONGLONG AUDIO_QUEUE_LIMIT_HNS = 5 * 10000000LL;   // 5s 上限

/* [修复-0xC00D4A45] 判断 WASAPI mix format 是否为 IEEE float。
 * Windows AAC 编码器的输入只接受 MFAudioFormat_PCM / 16-bit；但 WASAPI 共享
 * 模式 GetMixFormat 默认返回 32-bit float。旧实现把 float32 原始字节当成
 * PCM/32bit 喂给 AAC 编码器，WriteSample 失败被静默计 dropped_，音频流全程
 * 0 sample → sink 生成不了 esds(AudioSpecificConfig) box → Finalize 报
 * 0xC00D4A45。这里用数值常量判断源格式，避免新增 ksmedia 头文件依赖。
 *
 * [二次修复-静音] WAVE_FORMAT_EXTENSIBLE 的 SubFormat(GUID) 并非紧跟在
 * WAVEFORMATEX 之后，中间还隔着 Samples(WORD) + dwChannelMask(DWORD) 共 6 字节：
 *   offsetof(WAVEFORMATEXTENSIBLE, SubFormat) == 24（packed）/ 28（默认对齐）
 * 旧代码用 `f + sizeof(WAVEFORMATEX)`(=18) 读 GUID，实际读到的是 Samples 和
 * dwChannelMask 的字节，memcmp 永不命中。后果：现代 Windows 共享模式最常见的
 * "EXTENSIBLE + 32-bit IEEE float" 被误判成「不支持的位深」→ 全程静音，上一轮
 * 的 float32→PCM16 转换形同虚设。改用 offsetof 精确定位，并把 cbSize 下限按
 * SDK 文档规定的 22 字节校验（旧值 sizeof(GUID)=16 过宽，可能越过缓冲区读）。 */
static bool is_ieee_float_format(const WAVEFORMATEX* f) {
    if (!f) return false;
    if (f->wFormatTag == 0x0003 /* WAVE_FORMAT_IEEE_FLOAT */) return true;
    if (f->wFormatTag == 0xFFFE /* WAVE_FORMAT_EXTENSIBLE */ &&
        f->cbSize >= 22 /* SDK: WAVE_FORMAT_EXTENSIBLE 的 cbSize 至少 22 */) {
        // KSDATAFORMAT_SUBTYPE_IEEE_FLOAT = {00000003-0000-0010-8000-00AA00389B71}
        static const GUID k_float_sub = {
            0x00000003, 0x0000, 0x0010,
            {0x80, 0x00, 0x00, 0xAA, 0x00, 0x38, 0x9B, 0x71}};
        // SubFormat 相对结构起点有 Samples(2B)+dwChannelMask(4B) 的前缀，绝不能拿
        // WAVEFORMATEX 结构本身的大小当偏移：那会读在 Samples/mask 上，永远匹配不到 GUID。
        const GUID* sub = reinterpret_cast<const GUID*>(
            reinterpret_cast<const BYTE*>(f)
            + offsetof(WAVEFORMATEXTENSIBLE, SubFormat));
        if (memcmp(sub, &k_float_sub, sizeof(GUID)) == 0) return true;
    }
    return false;
}

/* float32 [-1,1] → 16-bit PCM，clamp 防溢出并兼治 NaN。
 * 输出写进 out（交错声道，小端），样本数 = frames * channels。 */
static void float32_to_pcm16(const BYTE* src, size_t frames, int channels,
                             std::vector<unsigned char>& out) {
    size_t count = frames * (size_t)channels;
    out.resize(count * 2);
    const float* s = reinterpret_cast<const float*>(src);
    for (size_t i = 0; i < count; ++i) {
        float v = s[i];
        // NaN 时 (v > -1.0f) 为 false → 落入 -1.0f 分支；顺带 clamp 下界。
        short iv;
        if (!(v > -1.0f)) iv = -32768;
        else if (v > 1.0f) iv = 32767;
        else iv = (short)(v < 0 ? v * 32768.0f : v * 32767.0f);
        memcpy(out.data() + i * 2, &iv, 2);
    }
}

/* [v37 声道下混] AAC 编码器只接受 1/2/6 声道（见 config_audio_stream 的说明）。
 * WASAPI mix format 的声道数由**设备**决定，不是我们能选的：真机实测存在
 * 48000Hz/4 声道的阵列麦（双麦 + 双参考通道）。旧实现把源声道数原样上报给
 * Python 并原样打包 PCM，Python 侧校验 1/2/6 后直接拒绝启动 —— 用户勾了
 * 「同步录制电脑麦克风」就整场录不了像（"录屏未能启动"，一个文件都没有）。
 * 现在统一按「AAC 不支持的声道数一律下混为立体声」处理，并且**上报给 Python 的
 * 也是下混后的声道数**：声明格式必须与真正写入的 PCM 完全一致，否则
 * MF_MT_AUDIO_NUM_CHANNELS / BLOCK_ALIGNMENT 与实际样本错位，AAC 照样报
 * 0xC00D4A45、甚至写坏音轨。 */
static int aac_out_channels(int src_ch) {
    if (src_ch == 1 || src_ch == 2 || src_ch == 6) return src_ch;   // AAC 原生支持
    return 2;                                                       // 4/8/… → 立体声
}

/* [v38] 用 Python mic_start 传入的目标格式构造 WAVEFORMATEXTENSIBLE。
 *
 * WASAPI 共享模式下 IAudioClient::Initialize 允许传入与 GetMixFormat 不同的格式，
 * audio engine 会负责重采样 / 声道转换 / 位深转换（MSDN 明确保证）。这比采集后
 * 自己对 4 个通道做算术平均更可靠：阵列麦的波束成形 / 降噪 APO 就在 audio engine
 * 这一层，让系统下混不会把参考通道当成人声混进去。
 *
 * 只接受 AAC MFT 能吃的规格；任一字段非法返回 false，调用方回退 raw mix format
 * + 手动下混（v37 路径），保证带声能力不会因本增强而倒退。 */
static bool build_target_format(int rate, int bits, int channels,
                                WAVEFORMATEXTENSIBLE& tgt) {
    if (rate != 44100 && rate != 48000) return false;
    if (bits != 16) return false;                          // AAC MFT 输入硬性要求
    if (channels != 1 && channels != 2 && channels != 6) return false;
    memset(&tgt, 0, sizeof(tgt));
    tgt.Format.wFormatTag = WAVE_FORMAT_EXTENSIBLE;
    tgt.Format.nChannels = (WORD)channels;
    tgt.Format.nSamplesPerSec = (DWORD)rate;
    tgt.Format.wBitsPerSample = (WORD)bits;
    tgt.Format.nBlockAlign = (WORD)(channels * bits / 8);
    tgt.Format.nAvgBytesPerSec = (DWORD)(rate * channels * bits / 8);
    tgt.Format.cbSize = (WORD)(sizeof(WAVEFORMATEXTENSIBLE) - sizeof(WAVEFORMATEX));
    tgt.Samples.wValidBitsPerSample = (WORD)bits;
    // 声道掩码告诉 audio engine 目标布局，触发标准下混矩阵而非简单截断。
    tgt.dwChannelMask =
        (channels == 1) ? SPEAKER_FRONT_CENTER :
        (channels == 2) ? (SPEAKER_FRONT_LEFT | SPEAKER_FRONT_RIGHT) :
        (SPEAKER_FRONT_LEFT | SPEAKER_FRONT_RIGHT | SPEAKER_FRONT_CENTER |
         SPEAKER_LOW_FREQUENCY | SPEAKER_BACK_LEFT | SPEAKER_BACK_RIGHT);
    tgt.SubFormat = KSDATAFORMAT_SUBTYPE_PCM;
    return true;
}

/* [v38] 读一个交错 PCM 样本并归一化到 [-1,1]。不做 float/short 指针解引用：
 * WASAPI 管道缓冲区不保证 4/2 字节对齐。NaN / 越界统一 clamp。 */
static float read_pcm_sample(const BYTE* src, size_t idx, bool is_f32) {
    if (is_f32) {
        float v = 0.0f;
        memcpy(&v, src + idx * 4, 4);
        if (!(v > -1.0f)) return -1.0f;   // NaN / 越界下界
        if (v > 1.0f) return 1.0f;
        return v;
    }
    short iv = 0;
    memcpy(&iv, src + idx * 2, 2);
    return (float)iv / 32768.0f;
}

/* [v38 回退路径音质增强] 标准 4.0 → 2.0 下混矩阵。
 * WAVEFORMATEXTENSIBLE 规定声道按 dwChannelMask 从左到右排列；只有 mask 明确是
 * FL/FR/BL/BR 才用标准矩阵（后环绕 -3dB），其余（含 mask=0 的"双麦+双参考"阵列麦）
 * 保持 v37 的均值折叠，避免音质倒退。权重已含归一化，调用方不再除以声道数。 */
static bool standard_quad_downmix(DWORD mask, int src_ch, int out_ch,
                                  float m[2][8]) {
    if (src_ch != 4 || out_ch != 2) return false;
    const DWORD quad = SPEAKER_FRONT_LEFT | SPEAKER_FRONT_RIGHT |
                       SPEAKER_BACK_LEFT | SPEAKER_BACK_RIGHT;
    if (mask != quad) return false;
    const float rear = 0.707f;                 // 后环绕 -3dB
    const float norm = 1.0f / (1.0f + rear);   // 归一化，防同相叠加削顶
    memset(m, 0, sizeof(float) * 2 * 8);
    m[0][0] = norm; m[0][2] = rear * norm;     // L = (FL + 0.707*BL)/1.707
    m[1][1] = norm; m[1][3] = rear * norm;     // R = (FR + 0.707*BR)/1.707
    return true;
}

/* 源 PCM（float32 / 16-bit）→ PCM16 交错，必要时把声道数折到 out_ch。
 *   * v38：mask 明确为 FL/FR/BL/BR 的 4→2 走标准矩阵（后环绕 -3dB）；
 *   * 其余（含 mask=0 的阵列麦）取同名声道均值：多路同相叠加会削顶，均值
 *     保持原始音量；单声道→立体声时左右复制（起点 c%src_ch 落到源 0）。
 * 原位深（24/32-bit 整型等）返回 false，由调用方静音降级 —— 绝不把错位深的
 * 字节直接喂给 AAC。采样率由 Python 启动前校验兜底。 */
static bool convert_to_pcm16(const BYTE* src, size_t frames, int src_ch, int src_bits,
                             bool src_float, int out_ch, DWORD channel_mask,
                             std::vector<unsigned char>& out) {
    if (!src || src_ch <= 0 || out_ch <= 0) return false;
    const bool is_f32 = (src_float && src_bits == 32);
    if (!is_f32 && src_bits != 16) return false;   // 不支持的源位深
    out.assign(frames * (size_t)out_ch * 2, 0);
    if (src_ch == out_ch) {
        // 声道数一致（绝大多数设备 / 系统重混后）：float32 转换 / 16-bit 原样拷贝。
        if (is_f32) float32_to_pcm16(src, frames, src_ch, out);
        else memcpy(out.data(), src, frames * (size_t)src_ch * 2);
        return true;
    }
    float mtx[2][8] = {};
    const bool standard = standard_quad_downmix(channel_mask, src_ch, out_ch, mtx);
    for (size_t f = 0; f < frames; ++f) {
        const size_t base = f * (size_t)src_ch;
        for (int c = 0; c < out_ch; ++c) {
            float acc = 0.0f;
            int n = 0;
            if (standard) {
                // 标准矩阵：权重已归一化，不再除以声道数。
                for (int s = 0; s < src_ch && s < 8; ++s) {
                    const float w = mtx[c][s];
                    if (w == 0.0f) continue;
                    acc += read_pcm_sample(src, base + (size_t)s, is_f32) * w;
                }
            } else {
                // 起点取 c%src_ch：目标声道多于源声道时（单声道→立体声）也落到源 0 上，
                // 不会出现"右声道永远静音"的半边空。
                for (int s = c % src_ch; s < src_ch; s += out_ch) {
                    acc += read_pcm_sample(src, base + (size_t)s, is_f32);
                    ++n;
                }
                if (n > 1) acc /= (float)n;
            }
            short iv2;
            if (!(acc > -1.0f)) iv2 = -32768;
            else if (acc > 1.0f) iv2 = 32767;
            else iv2 = (short)(acc < 0 ? acc * 32768.0f : acc * 32767.0f);
            // 落盘走 memcpy 而不是 short* 解引用：vector<unsigned char> 的缓冲区
            // 只保证 1 字节对齐，按 short 写入属于严格别名/对齐违规（x64 能跑，
            // 但没必要留这种 UB）。
            memcpy(out.data() + (f * (size_t)out_ch + (size_t)c) * 2, &iv2, 2);
        }
    }
    return true;
}

/* 订阅者：每个 RecordSession 一个，采集到的 PCM 广播给所有订阅者。 */
class AudioSink {
public:
    virtual ~AudioSink() {}
    virtual void on_audio(const AudioBlock& blk) = 0;
};

class AudioCapture {
public:
    AudioCapture() : running_(false), stop_(false), thread_(nullptr),
                     device_events_(0), rate_(0), bits_(0), channels_(0) {}
    ~AudioCapture() { stop(); }

    int start(const wchar_t* endpoint_id, int rate, int bits, int channels) {
        if (running_.load()) return 0;
        HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        if (FAILED(hr) && hr != RPC_E_CHANGED_MODE && hr != S_FALSE) {
            set_error(hr, "WASAPI 线程 CoInitializeEx 失败"); return (int)hr;
        }
        stop_.store(false);
        fmt_ready_.store(false);   // 新一轮录制：格式需重新回读，避免拿到上一次的陈旧值
        engine_remix_.store(false); // 诊断状态同上，避免沿用上一轮的路径
        endpoint_id_ = endpoint_id ? endpoint_id : L"";
        want_rate_ = rate; want_bits_ = bits; want_ch_ = channels;
        thread_ = CreateThread(nullptr, 0, &AudioCapture::thread_proc, this, 0, nullptr);
        if (!thread_) { set_error_text("创建音频采集线程失败"); return (int)HRESULT_FROM_WIN32(GetLastError()); }
        running_.store(true);
        return 0;
    }
    void stop() {
        if (!running_.exchange(false)) return;
        stop_.store(true);
        if (thread_) { WaitForSingleObject(thread_, 5000); CloseHandle(thread_); thread_ = nullptr; }
    }
    int format(int* r, int* b, int* c) {
        // [修复] mic_start() 只负责 CreateThread 就立即返回；真实 mix format 要等
        // 采集线程跑 GetMixFormat 才有。若此刻直接回读，rate_/bits_/channels_ 仍
        // 是初始的 0 —— 会话用它建音频流时 MF_MT_AUDIO_SAMPLES_PER_SECOND=0，
        // AddStream 失败，导致整场同源录制根本无法启动（启动竞态）。
        // 这里等格式就绪（有界 ~3s），拿不到就明确报错让 Python 回退，绝不返回 0。
        for (int i = 0; i < 300 && !fmt_ready_.load(); ++i) Sleep(10);
        if (!fmt_ready_.load()) {
            set_error_text("麦克风采集线程未在 3s 内回读到 PCM 格式"
                           "（无输入设备 / 设备被占用 / 权限未授予？）");
            return MF_E_UNEXPECTED;
        }
        std::lock_guard<std::mutex> lk(fmt_mtx_);
        *r = rate_; *b = bits_; *c = channels_; return 0;
    }
    int device_events() const { return device_events_.load(); }
    // 诊断：采集到 AAC 编码器不支持的源位深（已静音降级，不会让 Finalize 失败）
    bool unsupported_src() const { return unsupported_src_.load(); }
    // [v38] 诊断：本次采集走 WASAPI 系统重混（true）还是手动下混回退（false）
    bool engine_remix() const { return engine_remix_.load(); }

    void subscribe(AudioSink* s) { std::lock_guard<std::mutex> lk(subs_mtx_); subs_.push_back(s); }
    void unsubscribe(AudioSink* s) {
        std::lock_guard<std::mutex> lk(subs_mtx_);
        subs_.erase(std::remove(subs_.begin(), subs_.end(), s), subs_.end());
    }

private:
    static DWORD WINAPI thread_proc(LPVOID self) {
        ((AudioCapture*)self)->capture_loop();
        return 0;
    }

    void publish(const AudioBlock& blk) {
        std::lock_guard<std::mutex> lk(subs_mtx_);
        for (AudioSink* s : subs_) s->on_audio(blk);   // 广播，所有设备各持副本
    }

    void capture_loop() {
        // [修复] 本方法运行在 CreateThread 新建的采集线程上，COM 单元不继承
        // 调用线程的状态 —— 必须在本线程自行初始化 MTA，否则下面的
        // CoCreateInstance(MMDeviceEnumerator) 直接返回 CO_E_NOTINITIALIZED，
        // 音频全程静音。退出时配对 CoUninitialize。
        HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        if (FAILED(hr) && hr != RPC_E_CHANGED_MODE && hr != S_FALSE) {
            set_error(hr, "WASAPI 采集线程 CoInitializeEx(MTA) 失败"); return;
        }
        bool com_inited = SUCCEEDED(hr);   // S_FALSE/RPC_E_CHANGED_MODE 不需本线程反初始化
        // [NEEDS-VERIFY] 显式 capture endpoint / 禁用 loopback / 热切换重建。
        // 共享模式只采麦克风（不设 AUDCLNT_STREAMFLAGS_LOOPBACK，绝不混入回放声）。
        // 每 200ms 检查默认设备 GetId 是否变化，变化则重建 IAudioClient，
        // 期间持续 publish，不静音、不崩。
        IMMDeviceEnumerator* enumerator = nullptr;
        hr = CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                              __uuidof(IMMDeviceEnumerator), (void**)&enumerator);
        if (FAILED(hr)) {
            set_error(hr, "创建 IMMDeviceEnumerator 失败");
            if (com_inited) CoUninitialize();
            return;
        }

        std::wstring current_id;
        while (!stop_.load()) {
            IMMDevice* dev = nullptr;
            hr = endpoint_id_.empty()
                ? enumerator->GetDefaultAudioEndpoint(eCapture, eMultimedia, &dev)
                : enumerator->GetDevice(endpoint_id_.c_str(), &dev);
            if (FAILED(hr) || !dev) { device_events_.fetch_add(1); Sleep(300); continue; }

            LPWSTR id = nullptr; dev->GetId(&id);
            bool changed = id && (current_id != id);
            if (changed) {
                current_id = id;
                device_events_.fetch_add(1);
                // 回读真实 PCM 格式给 Python（Python 用 adc_mic_format 建会话音频流）。
                IAudioClient* tmpc = nullptr;
                if (SUCCEEDED(dev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, (void**)&tmpc))) {
                    WAVEFORMATEX* f = nullptr;
                    if (SUCCEEDED(tmpc->GetMixFormat(&f)) && f) {
                        {
                            std::lock_guard<std::mutex> lk(fmt_mtx_);
                            // [v38] 优先上报目标格式：capture_until_change 里目标格式
                            // Initialize 成功时真正写入 AAC 的就是 want_*，两处必须
                            // 一致，否则 Python 按预读格式建流会与样本错位（0xC00D4A45）。
                            // 目标格式非法时仍回退到设备原始 rate + 下混后声道数（v37）。
                            const int report_ch =
                                (want_ch_ > 0) ? aac_out_channels(want_ch_)
                                               : aac_out_channels((int)f->nChannels);
                            rate_ = (want_rate_ > 0) ? want_rate_ : (int)f->nSamplesPerSec;
                            bits_ = 16;
                            channels_ = report_ch;
                        }
                        // [v38] 此处不再 fmt_ready_.store(true)：设备刚变化、
                        // Initialize 尚未成功时宣告格式有效，会让 Python 拿到
                        // 虚假格式建流（最终 Finalize 0xC00D4A45 无声坏片）。
                        // 统一由 capture_until_change 在 Start() 成功后置位。
                        CoTaskMemFree(f);
                    }
                    tmpc->Release();
                }
            }
            if (id) CoTaskMemFree(id);

            hr = capture_until_change(dev);
            dev->Release();
            if (FAILED(hr) && !stop_.load()) Sleep(200);
        }
        enumerator->Release();
        if (com_inited) CoUninitialize();
    }

    /* 对一个设备持续采集，直到：stop / 默认设备变化 / 错误。 */
    HRESULT capture_until_change(IMMDevice* dev) {
        IAudioClient* client = nullptr;
        HRESULT hr = dev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, (void**)&client);
        if (FAILED(hr)) return hr;
        WAVEFORMATEX* fmt = nullptr;
        hr = client->GetMixFormat(&fmt);
        if (FAILED(hr) || !fmt) {
            hr = FAILED(hr) ? hr : E_OUTOFMEMORY;
            client->Release(); return hr;
        }

        // 设备 mix format 的真实位深/类型：目标格式被拒时，回退路径仍要把
        // float32 转成 PCM16 再喂 AAC（原 0xC00D4A45 根因）。
        const bool src_float = is_ieee_float_format(fmt);
        const int src_bits = (int)fmt->wBitsPerSample;
        const int src_channels = (int)fmt->nChannels;
        const int out_ch = aac_out_channels(src_channels);
        // [v38] 设备 mix format 的声道掩码：回退路径按它选择标准下混矩阵。
        // 只有 EXTENSIBLE 且 cbSize 足够时才有 dwChannelMask，否则按 0（未知），
        // 走 v37 均值折叠，绝不按未初始化内存解读。
        DWORD mix_mask = 0;
        if (fmt->wFormatTag == WAVE_FORMAT_EXTENSIBLE &&
            fmt->cbSize >= (WORD)(sizeof(WAVEFORMATEXTENSIBLE) - sizeof(WAVEFORMATEX))) {
            mix_mask = reinterpret_cast<const WAVEFORMATEXTENSIBLE*>(fmt)->dwChannelMask;
        }

        REFERENCE_TIME dur = 10000000; // 1s 缓冲（共享模式）
        // [v38 首选] 让 WASAPI audio engine 直接输出 AAC 可接受的规格：
        // 它内置重采样/声道下混，阵列麦的波束成形 APO 也在这一层，比我们在
        // 采集后对 4 通道做算术平均更可靠。
        WAVEFORMATEXTENSIBLE tgt = {};
        const bool want_target = build_target_format(want_rate_, want_bits_,
                                                     want_ch_, tgt);
        HRESULT ihr = E_FAIL;
        if (want_target) {
            ihr = client->Initialize(AUDCLNT_SHAREMODE_SHARED,
                                     AUDCLNT_STREAMFLAGS_EVENTCALLBACK,
                                     dur, 0, (WAVEFORMATEX*)&tgt, nullptr);
        }
        const bool engine_remix = SUCCEEDED(ihr);
        int loop_src_ch = 0, loop_src_bits = 0, loop_out_ch = 0;
        bool loop_src_float = false;
        if (engine_remix) {
            // WASAPI 已把设备源重混成目标格式（48k/16bit/2ch），采集循环原样拷贝。
            loop_src_ch = loop_out_ch = (int)tgt.Format.nChannels;
            loop_src_bits = (int)tgt.Format.wBitsPerSample;
            loop_src_float = false;
            {
                std::lock_guard<std::mutex> lk(fmt_mtx_);
                rate_ = (int)tgt.Format.nSamplesPerSec; bits_ = 16;
                channels_ = loop_out_ch;
            }
        } else {
            // [异常] Initialize 每个 client 实例只能成功调用一次，目标格式被拒后
            // 必须重新 Activate 新实例再回退 raw mix format，否则会得到
            // AUDCLNT_E_ALREADY_INITIALIZED 而彻底无声。
            client->Release(); client = nullptr;
            hr = dev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr,
                               (void**)&client);
            if (FAILED(hr)) { CoTaskMemFree(fmt); return hr; }
            hr = client->Initialize(AUDCLNT_SHAREMODE_SHARED,
                                    AUDCLNT_STREAMFLAGS_EVENTCALLBACK,
                                    dur, 0, fmt, nullptr);
            if (FAILED(hr)) { client->Release(); CoTaskMemFree(fmt); return hr; }
            loop_src_ch = src_channels; loop_src_bits = src_bits;
            loop_src_float = src_float; loop_out_ch = out_ch;
            {
                std::lock_guard<std::mutex> lk(fmt_mtx_);
                rate_ = fmt->nSamplesPerSec; bits_ = 16; channels_ = out_ch;
            }
        }
        CoTaskMemFree(fmt);
        engine_remix_.store(engine_remix);   // 诊断：系统重混 or 手动下混

        IAudioCaptureClient* cap = nullptr;
        hr = client->GetService(__uuidof(IAudioCaptureClient), (void**)&cap);
        if (FAILED(hr)) { client->Release(); return hr; }
        HANDLE evt = CreateEvent(nullptr, FALSE, FALSE, nullptr);
        if (!evt) {
            cap->Release(); client->Release();
            set_error(HRESULT_FROM_WIN32(GetLastError()), "创建 WASAPI 事件句柄失败");
            return E_OUTOFMEMORY;
        }
        hr = client->SetEventHandle(evt);
        if (FAILED(hr)) { CloseHandle(evt); cap->Release(); client->Release(); return hr; }
        hr = client->Start();
        if (FAILED(hr)) { CloseHandle(evt); cap->Release(); client->Release(); return hr; }
        // [v38] 只有采集链路完全就绪（GetService/SetEventHandle/Start 全成功）
        // 才宣告格式有效：早置位会让 Python 拿到"看似可用"的格式建流，而实际
        // 没有音频样本写入，最终 Finalize 报 0xC00D4A45 无声坏片。
        fmt_ready_.store(true);

        while (!stop_.load()) {
            DWORD wait = WaitForSingleObject(evt, 200);
            if (wait == WAIT_TIMEOUT) continue;   // 每 200ms 回到循环，外层可重查设备
            if (wait != WAIT_OBJECT_0) break;
            UINT32 n = 0; DWORD flags = 0; BYTE* data = nullptr; UINT64 devpos = 0, ts = 0;
            while (SUCCEEDED(cap->GetBuffer(&data, &n, &flags, &devpos, &ts))) {
                if (!n) { cap->ReleaseBuffer(n); break; }
                AudioBlock blk;
                blk.ts_hns = qpc_now_hns();
                blk.dur_hns = (LONGLONG)n * 10000000LL / rate_;
                if (flags & AUDCLNT_BUFFERFLAGS_SILENT) {
                    // 静音帧：PCM16 全零，按实际下混后的声道数
                    blk.pcm.assign((size_t)n * (size_t)loop_out_ch * 2, 0);
                } else if (!convert_to_pcm16(data, n, loop_src_ch, loop_src_bits,
                                             loop_src_float, loop_out_ch, mix_mask,
                                             blk.pcm)) {
                    // 不支持的源位深：静音代替并计数，绝不把错位深字节喂给 AAC。
                    unsupported_src_.store(true);
                    blk.pcm.assign((size_t)n * (size_t)loop_out_ch * 2, 0);
                }
                cap->ReleaseBuffer(n);
                publish(blk);   // 广播：每个订阅会话自行判 5s 上限
            }
        }
        client->Stop();
        CloseHandle(evt);
        cap->Release(); client->Release();
        return S_OK;
    }

    std::atomic<bool> running_, stop_;
    HANDLE thread_;
    std::wstring endpoint_id_;
    int want_rate_, want_bits_, want_ch_;
    int rate_, bits_, channels_;
    std::atomic<bool> fmt_ready_{false};   // 采集线程是否已回读到真实 mix format
    std::atomic<bool> unsupported_src_{false};  // 出现 AAC 不支持的源位深（诊断）
    std::atomic<bool> engine_remix_{false};     // [v38] 本次采集是否由 WASAPI 重混
    std::mutex fmt_mtx_;
    std::atomic<int> device_events_;
    std::vector<AudioSink*> subs_;
    std::mutex subs_mtx_;
};

static AudioCapture g_audio;

extern "C" int adc_mic_start(const wchar_t* endpoint_id, int rate, int bits, int channels) {
    qpc_init();
    return g_audio.start(endpoint_id, rate, bits, channels);
}
extern "C" void adc_mic_stop(void) { g_audio.stop(); }
extern "C" int adc_mic_format(int* r, int* b, int* c) { return g_audio.format(r, b, c); }
extern "C" int adc_mic_device_events(void) { return g_audio.device_events(); }
// [v38] 诊断：1=目标格式被 WASAPI 接受（系统重混），0=回退手动下混
extern "C" int adc_mic_engine_remix(void) { return g_audio.engine_remix() ? 1 : 0; }

/* ------------------- 录制会话：SinkWriter + 分段 ---------------------- */

class RecordSession : public AudioSink {
public:
    RecordSession(const std::string& out_dir, const std::string& stem,
                  int width, int height, int fps_num, int fps_den,
                  int arate, int abits, int ach)
        : out_dir_(out_dir), stem_(stem), width_(width), height_(height),
          fps_num_(fps_num > 0 ? fps_num : 30), fps_den_(fps_den > 0 ? fps_den : 1),
          arate_(arate), abits_(abits), ach_(ach),
          writer_(nullptr), vstream_(0), astream_(0), writing_(false),
          seg_no_(0), seg_start_hns_(0), rotate_pending_(false),
          video_bytes_(0), audio_frames_(0), dropped_(0), queue_peak_ms_(0),
          queued_hns_(0), last_audio_end_(0), last_audio_rel_ts_(0),
          video_frame_count_(0),
          video_ts_hns_(0), video_frame_dur_hns_(10000000LL * (fps_den > 0 ? fps_den : 1) / (fps_num > 0 ? fps_num : 30)),
          sync_audio_hns_(0), last_drain_qpc_(0),
          vws_(0), aws_(0), vwf_(0), awf_(0), vlhr_(S_OK), alhr_(S_OK),
          diag_vsim_(S_OK),
          diag_sps_(0), diag_pps_(0), diag_seqh_(0) {}

    ~RecordSession() { unsubscribe_(); close_writer(false); }

    int create(std::string& first_tmp) {
        // [修复] 必须同步置位 subscribed_，否则 unsubscribe_() 里的
        // `if (!subscribed_) return` 永远跳过真正的退订，session 销毁后
        // 采集线程仍持有本对象指针并回调 on_audio → use-after-free 崩溃。
        // [v36 无音轨模式] arate<=0 表示纯视频录制：不订阅 WASAPI 采集，
        // 绝不在用户未勾麦克风时"偷偷录音"，也省去无意义的音频队列回调。
        // unsubscribe_() 靠 subscribed_ 门控，未订阅时是 no-op，安全。
        if (arate_ > 0) {
            g_audio.subscribe(this);
            subscribed_.store(true);
        }
        // [修复-首段 0xC00D4A45] 首段 writer 不再在此提前创建。此刻还没有视频帧，
        // SPS/PPS 为空；若此时 AddStream 视频流，config_video_stream 无法注入
        // MF_MT_MPEG_SEQUENCE_HEADER，MP4 sink 在 Finalize 时生成不了 stsd box →
        // 报 0xC00D4A45（"required headers were not provided to the sink"）。
        // 改为只预算首段临时名返回上层（纯字符串，前端展示用），writer 延迟到
        // write_video 收到 SPS+PPS 后在其中内联创建。第 2 段起 check_rotate
        // 正常切段、缓存已有 SPS/PPS，不受影响。
        first_tmp = seg_tmp_path(1);
        return 0;
    }

    /* AudioSink：采集线程回调，把 PCM 放进本会话的有界队列。 */
    void on_audio(const AudioBlock& blk) override {
        std::lock_guard<std::mutex> lk(audio_q_mtx_);
        if (finalized_ || discarded_) return;
        // [修复-收尾慢] 队列累计时长用原子计数维护，O(1)；原实现每次回调遍历
        // 整个 audio_q_ 求和，长录制队列积压时采集线程被 O(n) 遍历拖慢，入队
        // 竞争 audio_q_mtx_ 的时间变长，间接放大 drain 锁竞争。语义完全等价：
        // 入队 +=，drain 移出 -=，overflow 判定用同一个累计值。
        LONGLONG queued = queued_hns_;
        if (queued + blk.dur_hns > AUDIO_QUEUE_LIMIT_HNS) {
            // [修复-真机 overflow] 原实现置 overflow_=true 并让 finalize 直接失败，
            // 结果是整段视频报废（.tmp 不发布、无 moov、无法播放）——为了几秒钟
            // 的音频积压毁掉用户一分多钟的录制，代价完全不可接受。改为**丢弃当前
            // 音频块并计数**：队列恒有界（≤5s），不再有致命 overflow；视频/已入队
            // 音频照常 finalize 成可播放的 MP4。dropped_ 会在 stats 里暴露，便于
            // 事后诊断音频是否曾经积压。定时器每 200ms 排空，正常情况永不触发此处。
            overflow_.store(true);   // 保留为诊断标记，不再让 finalize 失败
            dropped_++;
            return;
        }
        audio_q_.push_back(blk);
        queued_hns_ = queued + blk.dur_hns;
        LONGLONG peak = queued_hns_ / 10000;
        // [数据竞争修复 v35] queue_peak_ms_ 已改原子：采集线程写、worker 读。
        int cur_peak = queue_peak_ms_.load(std::memory_order_relaxed);
        if ((int)peak > cur_peak)
            queue_peak_ms_.store((int)peak, std::memory_order_relaxed);
    }

    int write_video(const unsigned char* data, int len) {
        diag_phase(1);   // [诊断 v34] PH=write_video
        if (finalized_ || discarded_) return E_FAIL;
        video_bytes_ += len;
        // [修复] 每个视频 sample 到来时顺带把音频队列排空写入 writer。
        // 原实现只在 finalize 才 drain，但采集线程一直在入队、又有 5s 上限，
        // 于是任何超过 5s 的录制都会 overflow 失败 —— 等于录不了长视频。
        // 视频帧由 screenrecord 持续产出（~30fps），借此周期性 drain 音频，
        // 队列正常只积压一帧时间（~33ms），5s 上限退化为真正的"卡死保护"。
        // 注意：write_video 由 MTA worker 线程调用，与 finalize 同一线程，
        // 满足 SinkWriter 单线程写入约束。
        drain_audio_queued();
        // [修复-首段 0xC00D4A45] SPS/PPS 到达后、写首个视频 sample 之前，
        // 若 writer 尚未创建（首段被延迟），此刻创建：config_video_stream 能
        // 从缓存注入 sequence header，从根上消除 Finalize 缺 header 的错误。
        // video_bytes_ 已累加首字节，音频可能已入队，但都只是内存缓冲，writer
        // 一建好即可正常写入（音频块在 writer 创建前 drain 会被跳过，下个 tick
        // 继续，不丢）。SPS/PPS 可能分帧到达，故每帧都检查，两者齐备才建。
        if (!writer_) {
            bool have_seq = false;
            {
                std::lock_guard<std::mutex> lk(seq_mtx_);
                have_seq = !sps_.empty() && !pps_.empty();
            }
            if (have_seq) {
                std::string dummy;
                HRESULT hr = ensure_writer(dummy);
                if (FAILED(hr)) return (int)hr;
            }
        }
        size_t pos = 0;
        const unsigned char* p = data;
        size_t total = (size_t)len;
        while (pos < total) {
            const unsigned char* nal = nullptr; size_t nal_len = 0;
            int type = next_annexb_nal(p, total, pos, &nal, nal_len);
            if (type < 0 || !nal) break;
            std::vector<unsigned char> n(nal, nal + nal_len);
            if (type == 7) {           // SPS：缓存，供首段 writer 注入 sequence header
                std::lock_guard<std::mutex> lk(seq_mtx_);
                sps_ = n;
                continue;
            }
            if (type == 8) {           // PPS
                std::lock_guard<std::mutex> lk(seq_mtx_);
                pps_ = n;
                continue;
            }
            if (type == 9) {           // AUD：显式 AU 边界，冲刷上一帧
                flush_pending_au();
                continue;
            }
            // 新的 VCL NAL 到来且当前 AU 已有 VCL，说明上一帧结束。
            if (type >= 1 && type <= 5 && has_vcl(pending_au_)) flush_pending_au();
            // SEI/SPS-ext/PPS-ext 等非 VCL 与随后的 VCL 必须留在同一个样本里，
            // 微软要求样本包含"单个呈现时间对应的全部切片与数据 NALU"。
            pending_au_.push_back(std::move(n));
        }
        // [根因修复 v12] 不在每个 native 调用末尾 flush：Python 侧每次只送一条
        // NAL，一帧的 AUD/SEI/VCL 常跨多次调用，旧实现把 SEI 等纯非 VCL 单独
        // 写成样本，sink 收到无效 AU 后进入 sticky 错误态。改为跨调用累积，
        // 只在 AU 边界 / 切段 / 收尾冲刷（见 flush_pending_au 调用点）。
        // [收尾慢根治 v20] 不再在此同步做重量切段，只返回"请求切段"信号。
        return should_rotate() ? ADC_ROTATE_PENDING : ADC_OK;
    }

    int mark_mic_stop() { mic_stopped_.store(true); return 0; }

    // [收尾慢根治 v20] public 转发：供 C ABI adc_session_rotate 调用（do_rotate
    // 本身在 private 区，全局函数无权访问，必须经本 public 方法转发）。
    HRESULT rotate_segment() { return do_rotate(); }

    /* [音画同步 v39] 视频时间轴相对音频时钟的残差（毫秒，正=视频偏长）。
     * 绝对位置回拉生效后应收敛在几百毫秒内；收尾时由 Python 记进运行日志，
     * 真机据此确认修复是否生效（不必用 ffprobe 解析成片）。无音频（纯视频）
     * 时没有参考时钟，返回 0。只在 worker 线程调用（与写路径串行，无竞态）。 */
    long long sync_drift_ms() {
        if (sync_audio_hns_ <= 0) return 0;
        return (long long)((video_ts_hns_ - sync_audio_hns_) / 10000);
    }

    // [修复-真机 overflow] 音频队列的排空不能再只靠 write_video 驱动：
    // 真机上 screenrecord 的 H264 流可能长时间稀疏甚至中断（录制 1min+ 只写出
    // 几十 KB），此时 write_video 极少被调用，音频采集线程持续入队 → 队列 5s
    // 积压 → overflow → finalize 失败 → .tmp.mp4 不发布/无 moov → 视频报废。
    // 改为由 Python 层定时器经 worker 线程（满足 SinkWriter 单线程约束）周期性
    // 调用本方法主动排空，音频写入与视频帧解耦。定时器在 worker 线程执行，
    // 与 write_video/finalize 串行，无数据竞争。
    int drain_audio_tick() { drain_audio_queued(); return 0; }

    /* 只把队列里已有的音频块写入 writer（不补静音）。由 write_video 高频
     * 调用，也由 finalize 在补静音前调用一次。写完后 last_audio_end_ 记录
     * 最后一块的结束时刻，供补静音使用。 */
    size_t drain_audio_queued() {
        diag_phase(2);   // [诊断 v34] PH=drain_audio（同步 AAC WriteSample 在此）
        // [修复-收尾慢/排空超时] 关键：绝不能持 audio_q_mtx_ 做 WriteSample。
        // 旧实现在锁内逐块 write_audio_block（内含同步的 MF SinkWriter::WriteSample
        // → AAC 编码），高负载下单次可达数十毫秒；持锁期间 WASAPI 采集线程 on_audio
        // 被堵在锁外 → 入队延迟 → worker 队列里的 drain 调用堆积 → 某次排空卡满 15s
        // → Python 报"MF worker 调用超时"并停止排空，同时 finalize 排队 → 收尾变慢。
        // 修复：持锁只做 O(1) 的 buffer swap（拿走全部待写块），立即释放锁，再在锁外
        // 逐块 WriteSample。采集线程入队与编码解耦，锁竞争降到最低。块顺序/时间戳不变。
        // [修复-收尾慢·v18] 单次排空必须再有"批上限"：v17 让超时 drain 可取消后，高负载
        // 下被 cancel 的 drain 不再执行 → 音频队列积压到 5s 上限(~234 块)。旧实现一次
        // swap 走全部并逐块同步 AAC WriteSample(每块数~数十 ms)，234 块累计可达 15s+，
        // 直接把 write_video() 内部这次 drain 顶过 15s → Python 误报"写入 H264 流失败"、
        // 录制提前终止、收尾 finalize 再啃剩余积压 → 耗时 1min+。每批封顶使单次调用耗时
        // 有硬上界；剩余块留队列，由 200ms 定时器/后续视频帧分批追上(生产 ~47 块/s，
        // 排空上限 5×48=240 块/s 绰绰有余)。finalize 内循环排空至空，绝不丢音频。
        // 返回本批写出的块数：>0 表示队列可能还有残留，finalize 据此继续排空。
        static const size_t kAudioDrainBatchMax = 48;   // ≈1s 音频 @48kHz/1024
        std::deque<AudioBlock> batch;   // 类型须与 audio_q_ 一致
        {
            std::lock_guard<std::mutex> lk(audio_q_mtx_);
            // [修复-真机 overflow] 删除 `if (overflow_.load()) return;`：overflow_ 现在
            // 只是"曾丢过音频块"的诊断标记，不能再阻断排空，否则队列里已入队的音频会
            // 永远留在内存、收尾也写不进成片。丢弃策略在 on_audio 已完成，这里只管把
            // 队列里剩下的块正常写入。
            // [修复-首段延迟创建] writer 未建（等 SPS/PPS）时不取块：write_audio_block
            // 会因 !writer_ 静默丢弃导致开头音频丢失；留在有界队列，下个 tick 再写。
            if (!writer_) return 0;
            // [修复-收尾慢·v18] 只取有界的一批，剩余留在 audio_q_ 等待后续 tick。
            size_t n = (audio_q_.size() < kAudioDrainBatchMax)
                           ? audio_q_.size() : kAudioDrainBatchMax;
            LONGLONG batch_hns = 0;
            for (size_t i = 0; i < n; ++i) {
                batch_hns += audio_q_.front().dur_hns;
                batch.push_back(std::move(audio_q_.front()));
                audio_q_.pop_front();
            }
            queued_hns_ -= batch_hns;   // 只减去本批移出的时长，剩余仍计入队列上限
            if (queued_hns_ < 0) queued_hns_ = 0;
        }
        // 锁外执行同步编码；audio_frames_ / last_audio_end_ 只由 worker 线程访问，无竞态。
        for (const AudioBlock& blk : batch) {
            write_audio_block(blk);
            // 采集端已统一转 PCM16，帧数按 16-bit block align 统计（与写入格式一致）
            audio_frames_ += (LONGLONG)(blk.pcm.size() / (size_t)(ach_ * 16 / 8));
            LONGLONG this_end = blk.ts_hns + blk.dur_hns;
            if (this_end > last_audio_end_) last_audio_end_ = this_end;
            // [音画同步 v16] 只累加采集时刻在视频段起点之后的音频时长，作为帧长
            // 校准的干净观测源。麦克风常早于 screenrecord 启动，这些前置音频块
            // (ts<seg_start) 不属于任何视频帧，计入会系统性抬高观测帧长(v15 的 bug)。
            if (blk.ts_hns >= seg_start_hns_) sync_audio_hns_ += blk.dur_hns;
        }
        // [音画同步 v39] 记下本次排空的时刻：push_sample 用它把 sync_audio_hns_
        // 外推成连续时钟（详见成员声明与 push_sample 的说明）。
        last_drain_qpc_ = qpc_now_hns();
        return batch.size();   // [修复-收尾慢·v18] 供 finalize 判断是否还有残留
    }

    /* 最终排空 + 补静音到 stop 时刻（不改已有时间戳）。 */
    int drain_audio() {
        // [v36 无音轨模式] 纯视频会话没有 AAC 轨，既无队列可排也不能补静音
        // （补静音会向 astream_=0 写样本 → E_INVALIDARG / 假失败）。直接返回。
        if (arate_ <= 0) return 0;
        // [修复-真机 overflow] 移除 overflow 致命分支：即使中途丢过音频块，也要
        // 把队列里剩的正常写入并 close_writer 发布成可播放 MP4。丢块数由 dropped_
        // 统计暴露（stats），用户保住视频远比"因几秒音频积压整段报废"重要。
        // [修复-收尾慢·v19] v18 的致命回归：这里用 `while(drain_audio_queued()>0){}`
        // 循环排空，但 stop_all 的顺序是「先 sess.stop()(内含 finalize)→后 _stop_mic()」，
        // finalize 执行时 WASAPI 采集线程仍在 on_audio() 持续入队；而 on_audio 只检查
        // finalized_/discarded_(此时都还是 false)，于是生产者不停→队列永不空→忙等
        // 死循环→卡住 worker→Python finalize 60s 超时(本次真机症状)。
        // 修复两步：①先退订本会话(unsubscribe_)，采集线程从此不再往本会话 audio_q_
        // 入队，生产者一停，队列必然有限步见底；②循环再加硬上限兜底(队列上限5s≈
        // 234块/每批48≈5批，给 64 批余量)，即便未来有别处继续入队也绝不忙等死循环。
        unsubscribe_();   // ① 停止音频生产者：g_audio 不再广播给本会话
        const int kMaxDrainBatches = 64;   // ② 64 批 × 48 块 = 3072 块，远超 5s 队列容量
        for (int i = 0; i < kMaxDrainBatches; ++i) {
            if (drain_audio_queued() == 0) break;   // 队列见底即退出
        }
        // [修复-0xC00D4A45 第二根因] 旧实现对 last_audio_end_ 正值门控，导致
        // "全程没有任何音频块写入"(麦克风设备无声/被占用)时该值恒为 0，
        // 补静音被整体跳过 → AAC 流一个 sample 都没有 → sink 生成不了 esds
        // → Finalize 报 0xC00D4A45。改为：从未写入音频时从段起点补一段保底
        // 静音，确保 AAC 编码器至少编码出 1 帧、产出 header。
        // 上限 2s：长录制全程无声时若一路补到 stop 会分配数百 MB 静音而 OOM；
        // 保底 2s 足以让音轨可播放、拿到 esds，音轨内容本就是静音，无损体验。
        LONGLONG last_end = last_audio_end_;
        LONGLONG stop_t = qpc_now_hns();
        const bool no_audio_at_all = (last_end <= 0);
        LONGLONG anchor = no_audio_at_all ? seg_start_hns_ : last_end;
        if (anchor <= 0) anchor = stop_t - 2000000LL;   // 异常兜底，约 0.2s
        LONGLONG fill = stop_t - anchor;
        const LONGLONG SILENCE_CAP_HNS = 2 * 10000000LL;
        // [修复-本轮] 上限判断不再限于 no_audio_at_all：中途曾有音频但音频在
        // 结束前很早就停了（设备热切换/被占用）时，last_end 停在很早，fill 可达
        // 整段录制时长 → frames*nb 巨大 → 一次性分配上百 MB 静音 → OOM。统一封顶。
        if (fill > SILENCE_CAP_HNS) fill = SILENCE_CAP_HNS;
        if (fill > 0) {
            const int pcm_bits = 16;   // 与采集转换、SetInputMediaType 一致
            size_t frames = (size_t)(fill * arate_ / 10000000LL);
            // AAC 一帧 1024 samples：保底 2 帧，确保 MFT 输出音频样本与 header。
            const size_t MIN_FRAMES = 2048;
            if (frames < MIN_FRAMES) frames = MIN_FRAMES;
            size_t nb = frames * (size_t)(ach_ * pcm_bits / 8);
            if (nb > 0) {
                std::vector<unsigned char> silence(nb, 0);
                // [修复-本轮] duration 必须与实际帧数一致：原实现塞入 fill（墙钟
                // 差），而 fill 已被封顶/帧数被 MIN_FRAMES 抬高，二者不再相等。
                // duration 与实际样本数不符会让 AAC MFT / sink 时间轴错乱。
                LONGLONG dur = (LONGLONG)frames * 10000000LL / arate_;
                AudioBlock b{silence, anchor, dur};
                write_audio_block(b);
                audio_frames_ += (LONGLONG)frames;
            }
        }
        return 0;
    }

    int finalize(std::string& published) {
        if (finalized_) return 0;
        if (!mic_stopped_.load()) mark_mic_stop();
        int rc = drain_audio();               // 麦克风先停、先排空，替代 -shortest
        if (FAILED(rc)) return rc;
        // [修复-首段延迟创建] 若全程未收到 SPS/PPS，writer 从未创建、published_
        // 为空；close_writer(true) 会因 !writer_ 直接返回 S_OK，造成"报成功但无
        // 产物"的假成功。这里显式转成可读错误，让上层如实提示用户。
        if (!writer_ && published_.empty()) {
            set_error(E_FAIL, "未收到有效 H264 视频帧（缺 SPS/PPS），无可发布录制");
            finalized_ = true;
            unsubscribe_();
            return E_FAIL;
        }
        HRESULT hr = close_writer(true);
        if (FAILED(hr)) return (int)hr;
        diag_phase(9);   // [诊断 v34] PH=finalize_done（成片已改名发布）
        finalized_ = true;
        unsubscribe_();
        for (size_t i = 0; i < published_.size(); ++i) {
            if (i) published += ';';
            published += published_[i];
        }
        return 0;
    }

    void discard() {
        if (finalized_ || discarded_) return;
        discarded_ = true;
        unsubscribe_();
        close_writer(false);
        // [修复] 段切换（170s）已原子发布的 .mp4 在 published_ 里，取消时也必须
        // 删除，否则用户点"取消"后目录里仍残留前面已发布的段（语义矛盾）。
        auto delete_utf8 = [](const std::string& path) {
            wchar_t w[2048];
            MultiByteToWideChar(CP_UTF8, 0, path.c_str(), -1, w, 2048);
            DeleteFileW(w);
        };
        for (const auto& t : tmp_files_) delete_utf8(t);
        tmp_files_.clear();
        for (const auto& p : published_) delete_utf8(p);
        published_.clear();
    }

    void stats(long long* vb, long long* af, long long* dr, int* qp) {
        // [数据竞争修复 v35] dropped_/queue_peak_ms_ 原子读。
        *vb = video_bytes_; *af = audio_frames_;
        *dr = dropped_.load(std::memory_order_relaxed);
        *qp = queue_peak_ms_.load(std::memory_order_relaxed);
    }

private:
    void unsubscribe_() {
        if (!subscribed_) return;
        g_audio.unsubscribe(this); subscribed_ = false;
    }
    static bool has_vcl(const std::vector<std::vector<unsigned char>>& au) {
        for (const auto& n : au)
            if (!n.empty() && ((n[0] & 0x1F) >= 1 && (n[0] & 0x1F) <= 5)) return true;
        return false;
    }
    /* 冲刷跨 native 调用累积的当前 AU。只有至少含一个 VCL NAL 才是有效帧，
     * 纯非 VCL（如只有 SEI/AUD）残片直接丢弃，绝不作为独立 sample 写入 sink。 */
    void flush_pending_au() {
        diag_phase(3);   // [诊断 v34] PH=flush_au
        if (pending_au_.empty()) return;
        if (has_vcl(pending_au_)) {
            std::vector<unsigned char> sample = to_annexb(pending_au_);
            LONGLONG ts = qpc_now_hns();
            LONGLONG dur = 10000000LL * fps_den_ / fps_num_;   // 名义帧率估算
            // [快进花屏根治 v30] 判断当前 AU 是否含 IDR（NAL type=5）。IDR 是
            // 随机访问点，必须显式打 MFSampleExtension_CleanPoint，MP4 SinkWriter
            // 才会把该 sample 写进 stss(sync sample table) 关键帧表。缺此标记时
            // stss 不含关键帧（或只有首帧），播放器快进/拖进度条只能落到最近的
            // P 帧、缺参考帧解不出 → 马赛克花屏（顺序播放因参考链完整而正常，
            // 正是用户"快进才花屏"的症状）。typ=5 判断不受续流影响：每次
            // screenrecord 续流的新进程首帧也是 IDR，会被同样正确标记。
            bool is_keyframe = false;
            for (const auto& nal : pending_au_) {
                if (!nal.empty() && (nal[0] & 0x1F) == 5) { is_keyframe = true; break; }
            }
            push_sample(vstream_, false, sample.data(), (UINT32)sample.size(),
                        ts, dur, is_keyframe);
        }
        pending_au_.clear();
    }
    void write_audio_block(const AudioBlock& blk) {
        if (!writer_ || !writing_ || blk.pcm.empty()) return;
        // [收尾卡死根治 v35] 音频时间戳门控：
        // ① 前置音频丢弃：麦克风先于 screenrecord 启动，writer 建立前积压的块
        //    ts < seg_start_hns_。旧实现 push_sample 把 rel_ts clamp 到 0，一批
        //    样本全部压在 t=0 且相互重叠——AAC 编码器/MP4 sink 收到大量时间相同
        //    的样本，时间轴被污染（收尾卡死与音画错位的共同诱因）。这些块本就
        //    属于录制起点之前，丢弃无损。
        // ② 单调门控：rel_ts 小于上一写入样本的时间戳（WASAPI 设备热切换、块
        //    乱序）时抬到上一时间戳——sink 音频时间轴严格非递减，绝不回退。
        //    push_sample 内部的 clamp 只保留作防御，正常路径不再触达。
        LONGLONG rel = blk.ts_hns - seg_start_hns_;
        if (rel < 0) return;                       // ① 前置音频：丢弃
        if (rel < last_audio_rel_ts_) rel = last_audio_rel_ts_;   // ② 单调非递减
        last_audio_rel_ts_ = rel;
        push_sample(astream_, true, blk.pcm.data(), (UINT32)blk.pcm.size(),
                    seg_start_hns_ + rel, blk.dur_hns);
    }
    void push_sample(DWORD stream, bool audio, const unsigned char* data, UINT32 len,
                     LONGLONG ts, LONGLONG dur, bool is_keyframe = false) {
        if (!writer_ || !writing_) return;
        IMFSample* sample = nullptr;
        if (FAILED(MFCreateSample(&sample))) { dropped_++; return; }
        // [快进花屏根治 v30] 仅视频 IDR sample 设 CleanPoint/Discontinuity：
        // CleanPoint 让 MP4 sink 把它写进 stss 关键帧表（seek 随机访问点）；
        // Discontinuity 提示解码器此处参考链重置。顺序解码下 IDR 本就清参考链，
        // 故不影响正常播放；只对 keyframe 设，普通 P 帧保持默认 FALSE。
        if (!audio && is_keyframe) {
            sample->SetUINT32(MFSampleExtension_CleanPoint, TRUE);
            sample->SetUINT32(MFSampleExtension_Discontinuity, TRUE);
        }
        IMFMediaBuffer* buf = nullptr;
        if (FAILED(MFCreateMemoryBuffer(len, &buf))) { sample->Release(); dropped_++; return; }
        BYTE* dst = nullptr;
        // [修复-未初始化内存] Lock 失败或拿不到写指针时,绝不能把未初始化的 buffer
        // 当有效 sample 写进 MP4(否则向音视频流写入随机字节、污染产物)。丢弃本块。
        if (FAILED(buf->Lock(&dst, nullptr, nullptr)) || !dst) {
            buf->Release(); sample->Release(); dropped_++; return;
        }
        memcpy(dst, data, len);
        buf->Unlock();
        buf->SetCurrentLength(len);
        sample->AddBuffer(buf); buf->Release();
        // [修复] 每段是独立 MP4，sample 时间戳必须相对本段起点（seg_start_hns_），
        // 否则第二段起全局 QPC 已走过 170s+，写进去会让播放器显示 170s 黑屏开头、
        // 时长错乱。上一段残留、采集早于 writer 创建的块可能为负，clamp 到 0。
        LONGLONG rel_ts = ts - seg_start_hns_;
        if (rel_ts < 0) rel_ts = 0;
        // [视频时间戳 v15] 累加式主钟 + 音频真实时长校准，解决"声音快画面慢"。
        // 背景：H264 裸流无时间戳，v10 用「帧号×固定33.33ms」合成时间轴，虽然严格
        // 单调无 gap(满足 sink)，但真机实测屏幕录制真实帧率约 29.27fps 而非 30，
        // 导致视频时间轴比音频真实墙钟短 2.4%，且偏差随录制时长线性累积(15s 差
        // 0.38s)——表现就是"声音快、画面慢"。成品 ffprobe 物证：视频 459 帧=15.300s
        // (硬编码30fps)、音频 735×1024/48000=15.680s，差 0.38s，坐实此因。
        // 修复：视频 ts 改为累加式(video_ts_hns_ += 当前帧长)，每帧用「与视频同时段
        // 的音频真实时长」观测实时帧长 observed=sync_audio_hns_/N(N=已写帧数)，
        // 对帧长做步长受限的渐进校准。要点：
        //   1) 观测源用 sync_audio_hns_——只统计采集时刻>=seg_start 的音频时长。
        //      v15 误用全局 audio_frames_(含麦克风先启动的前置音频)，真机实证前置
        //      约1.3s 使观测帧长虚高4%→视频被拉长1.3s(声音反而变晚)。按 ts 过滤后
        //      观测帧长=真实帧长。音频样本来自独立 WASAPI，不受 adb 传输抖动污染。
        //   2) 帧长钳制在 [名义×0.7, 名义×1.4]、每帧调整步长 ≤ 名义/50，保证时间戳
        //      严格单调、平滑渐变，绝不产生重叠/向前 gap 触发 sink 的 E_UNEXPECTED
        //      (0x8000FFFF) sticky 错误(v8/v9 的教训)。
        //   3) 音频路完全不动(真实 QPC + 按样本数 dur，已验证自洽)。
        // 校准有短暂滞后(音频每 200ms drain 一次)，只影响收敛速度不影响终值。
        if (!audio) {
            const LONGLONG nominal = 10000000LL * fps_den_ / fps_num_;
            // [音画同步 v39] 连续的音频时钟：排空是 200ms 一次的，sync_audio_hns_
            // 只在那时才增长，直接拿它当标尺会让时间轴一步一台阶。加上「上次排空
            // 至今的墙钟」即得平滑、且与音频同一时基的实时时长（外推误差只有一个
            // 排空间隔内的采集延迟，是常量偏移、不累积）。
            LONGLONG audio_ref = 0;
            if (sync_audio_hns_ > 0) {
                audio_ref = sync_audio_hns_;
                if (last_drain_qpc_ > 0) {
                    LONGLONG extra = qpc_now_hns() - last_drain_qpc_;
                    if (extra > 0) audio_ref += extra;
                }
            }
            // [低帧率根治 v40] 真机物证：85.707s 音频只配到 674 帧/31.384s
            // 视频（实际约 7.9fps），每帧间隔被钳死在名义 30fps 的 1.4 倍
            // (46.67ms≈21.4fps)，视频时间轴永远追不上音频时钟，整段被 2.7×
            // 快放、音画差 54.3s。帧长上限必须允许真实低帧率（这里放到 6×
            // 名义≈5fps@30fps）；下限对称放宽到 0.4×名义（≈75fps@30fps），
            // 否则真机 50fps 时真实帧长 20ms < 0.7×名义(23.3ms) 会把时间轴拉长。
            // 窗口 [0.4, 6]×名义 均为正值且相邻帧严格递增，满足 sink 单调性要求。
            const LONGLONG dur_min = nominal * 4 / 10;
            const LONGLONG dur_max = nominal * 6;
            if (video_frame_count_ >= 5 && audio_ref > 0) {
                // 与视频同时段的音频真实时长(100ns)——已排除前置音频，无抖动标尺
                LONGLONG observed = audio_ref / video_frame_count_;  // 实测平均帧长
                if (observed < dur_min) observed = dur_min;
                if (observed > dur_max) observed = dur_max;
                LONGLONG step = nominal / 25;
                LONGLONG delta = observed - video_frame_dur_hns_;
                if (delta > step) delta = step;
                if (delta < -step) delta = -step;
                video_frame_dur_hns_ += delta;
            }
            LONGLONG dur_now = video_frame_dur_hns_;
            if (video_frame_count_ >= 5 && audio_ref > 0) {
                // [音画同步 v39·绝对位置回拉] 上面那条只校准「速度」：ts 是帧长的
                // 累加，一旦某段时间帧到得比音频慢（录制开始同时抓 -b all 历史
                // 日志 / USB 被打满 / 设备卡顿 / 续流空档），observed 会被抬高、
                // 时间轴被拉长，而且**永远拉不回来**——校准只改后续帧长，已经多走
                // 的时长没有任何机制收回。真机物证：用户 97.5s 视频配 89.5s 音频
                // （音频一路领先、越到后面越早），正是「后段音画不同步」。
                // 这里在「速度」之外再加一层「位置」修正：与音频时钟的偏差按约
                // 25 帧的节奏吃掉，单帧最多改名义帧长的 1/3（相邻 sample 仍严格
                // 递增、不会重叠或回退，避开 sink 的 E_UNEXPECTED 粘滞错误）；
                // 偏差越小修正越轻，回到原位后立即恢复成校准帧长。
                LONGLONG ahead = video_ts_hns_ - audio_ref;   // 正=时间轴走长了
                LONGLONG fix = ahead / 25;
                const LONGLONG fix_lim = nominal;   // [v40] 单帧最多改 1×名义帧长
                if (fix > fix_lim) fix = fix_lim;
                if (fix < -fix_lim) fix = -fix_lim;
                dur_now -= fix;
                if (dur_now < dur_min) dur_now = dur_min;
                if (dur_now > dur_max) dur_now = dur_max;
            }
            rel_ts = video_ts_hns_;
            dur = dur_now;                      // sample duration 同步为实际帧长
            video_ts_hns_ += dur_now;
            ++video_frame_count_;
        }
        sample->SetSampleTime(rel_ts); sample->SetSampleDuration(dur);
        // 必须真正把 sample 写进 sink；hr 供下方分路统计与错误上报使用。
        diag_phase(audio ? 5 : 4);   // [诊断 v34] PH=push_sample_a / push_sample_v（WriteSample 卡死点）
        HRESULT hr = writer_->WriteSample(stream, sample);
        sample->Release();
        // [诊断 v8] 按流分别统计：哪一路 WriteSample 真正被 sink 接受。
        // 用调用方传入的 audio 标志判断，不依赖 stream id 数值（可能为 0）。
        // 只记计数，不改变原有 Failed 时的 set_error + dropped_ 行为。
        if (audio) {
            if (SUCCEEDED(hr)) { ++aws_; alhr_ = hr; } else { ++awf_; alhr_ = hr; }
        } else {
            if (SUCCEEDED(hr)) { ++vws_; vlhr_ = hr; } else { ++vwf_; vlhr_ = hr; }
        }
        if (FAILED(hr)) { set_error(hr, "WriteSample 失败"); dropped_++; }
    }

    // 段临时文件名：create() 预算首段名与 ensure_writer() 实际写入名共用，
    // 保证两者一致（首段延迟创建后，上层拿到的 first_tmp 仍指向正确路径）。
    std::string seg_tmp_path(int n) {
        char name[1024];
        _snprintf_s(name, sizeof(name), "%s_p%d.tmp.mp4", stem_.c_str(), n);
        return std::string(out_dir_) + "\\" + name;
    }

    HRESULT ensure_writer(std::string& first_tmp_out) {
        diag_phase(6);   // [诊断 v34] PH=ensure_writer（建 sink/配置流/BeginWriting）
        ++seg_no_;
        std::string tmp = seg_tmp_path(seg_no_);
        wchar_t wtmp[2048];
        MultiByteToWideChar(CP_UTF8, 0, tmp.c_str(), -1, wtmp, 2048);

        // [修复-真机 E_ACCESSDENIED] 不再设置 moov 前置（faststart）属性。
        // 真机现象：开启录音走同源路径时，收尾稳定报
        // "SinkWriter::Finalize 失败（HRESULT 0x80070005）"，.tmp 不发布、无 moov。
        // 根因：moov 前置要求 sink 在 Finalize 阶段对同一输出文件做二次 seek/remux，
        // 把 moov 从尾部搬到头部；这一步在真机被拒（拒绝访问）。此前几轮的音频
        // overflow 修复让 finalize 第一次真正走到 Finalize()，才暴露出这个一直
        // 被 overflow 提前 return 掩盖的问题。
        // 本项目录屏保存在本地、由本机播放器双击播放，moov 在尾部完全可播，
        // 不需要 faststart；用 sink 默认布局即可从根上消除该二次文件访问。
        // pAttributes 此前传 nullptr（SDK 文档允许）。[收尾卡死根治 v35] 现在
        // 必须传属性：**禁用 SinkWriter 默认节流**。Microsoft Learn
        // 「MF_SINK_WRITER_DISABLE_THROTTLING」原文：默认情况下 SinkWriter 的
        // WriteSample 通过**阻塞调用线程**来限制数据速率。本程序全部写入走单一
        // MTA worker，sink 落盘线程被拖慢（EDR 实时扫描持续增长的 .tmp.mp4 /
        // 慢盘 / 系统卡顿）时，节流阻塞发生在 WriteSample 内部、无任何超时——
        // 真机 v34 日志：6min 录制收尾 271s，phase=5(WriteSample-a) 全程无返回，
        // worker 被占死，finalize/屏障/文件轮询全部失效、成片丢失。禁用节流后
        // WriteSample 只把样本排进 sink 内部队列立即返回，永不阻塞 worker；积压
        // 由 Finalize 统一冲刷。注意：这里**只**设节流开关，绝不重新引入 moov
        // 前置属性（MF_MPEG4SINK_MOOV_BEFORE_MDAT：真机 Finalize 二次 seek/remux
        // 报 0x80070005，见上方历史注释）。attrs 创建失败退回 nullptr 旧行为。
        IMFAttributes* attrs = nullptr;
        if (SUCCEEDED(MFCreateAttributes(&attrs, 1))) {
            attrs->SetUINT32(MF_SINK_WRITER_DISABLE_THROTTLING, TRUE);
        }
        HRESULT hr = MFCreateSinkWriterFromURL(wtmp, nullptr, attrs, &writer_);
        if (attrs) attrs->Release();
        if (FAILED(hr)) { set_error(hr, "MFCreateSinkWriterFromURL 失败"); return hr; }
        tmp_files_.push_back(tmp);
        if (seg_no_ == 1) first_tmp_out = tmp;

        IF_FAILED_RETURN(config_video_stream(), "配置视频流失败");
        // [v36 无音轨模式] arate<=0 时不建 AAC 轨：MP4 只有单个视频流，
        // 合法可播。带声路径（arate>0）行为不变。
        if (arate_ > 0) IF_FAILED_RETURN(config_audio_stream(), "配置音频流失败");
        IF_FAILED_RETURN(writer_->BeginWriting(), "BeginWriting 失败");
        writing_ = true;
        seg_start_hns_ = qpc_now_hns();
        // 新段是独立 MP4，视频时间轴从 0 重新起算，
        // 否则上段的帧号/累加时间戳会让新段首帧时间戳从很大的值开始。
        video_frame_count_ = 0;
        video_ts_hns_ = 0;
        video_frame_dur_hns_ = 10000000LL * fps_den_ / fps_num_;
        sync_audio_hns_ = 0;
        last_drain_qpc_ = 0;      // [v39] 新段的时间轴归零，外推基准同步复位
        last_audio_rel_ts_ = 0;   // [v35] 新段时间轴归零，单调门控基准复位
        return S_OK;
    }

    HRESULT config_video_stream() {
        // 压缩输入 + 相同压缩输出（remux，不解码重编码）。
        IMFMediaType* vin = nullptr;
        IF_FAILED_RETURN(MFCreateMediaType(&vin), "MFCreateMediaType(video in) 失败");
        vin->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
        vin->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_H264);
        vin->SetUINT32(MF_MT_AVG_BITRATE, 8000000);
        MFSetAttributeSize(vin, MF_MT_FRAME_SIZE, width_, height_);
        MFSetAttributeRatio(vin, MF_MT_FRAME_RATE, fps_num_, fps_den_);
        MFSetAttributeRatio(vin, MF_MT_PIXEL_ASPECT_RATIO, 1, 1);
        // H264→MP4 remux 必须带 AnnexB 起始码风格的 sequence header（SPS/PPS），
        // 否则 Finalize 报 0xC00D4A45 "required headers were not provided to the sink"
        // 或产出无法解码的文件。真机曾现首段 _p1.tmp.mp4 收尾稳定报此错：根因是
        // 旧实现在 create() 里提前建 writer，那时 SPS/PPS 尚未到达、header 为空。
        // [修复] 首段 writer 已延迟到 write_video 收到 SPS+PPS 后才创建，故走到
        // 这里缓存必然齐备；缺任一项说明调用路径异常，返回明确错误而非写入一个
        // 注定 Finalize 失败的流。
        {
            std::lock_guard<std::mutex> lk(seq_mtx_);
            if (sps_.empty() || pps_.empty()) {
                vin->Release();
                set_error(E_FAIL, "创建视频流时缺少 SPS/PPS（无法注入 sequence header）");
                return E_FAIL;
            }
            std::vector<unsigned char> hdr = make_seq_header(sps_, pps_);
            diag_sps_ = (int)sps_.size();
            diag_pps_ = (int)pps_.size();
            diag_seqh_ = (int)hdr.size();
            IF_FAILED_RETURN(vin->SetBlob(MF_MT_MPEG_SEQUENCE_HEADER,
                                          hdr.data(), (UINT32)hdr.size()),
                             "设置 MF_MT_MPEG_SEQUENCE_HEADER 失败");
        }
        // 目标格式就是 H264 本身（remux 不重编码）：AddStream 的 pTargetMediaType
        // 即写入文件的格式，SinkWriter 对 compressed-in 流直接以它作为输出。
        // 不存在 SetOutputMediaType；原实现调用了幻想 API，MSVC 编译直接失败。
        IF_FAILED_RETURN(writer_->AddStream(vin, &vstream_), "AddStream(video) 失败");
        // [根因修复 v11] 视频流必须 SetInputMediaType —— MSDN 标准序列
        // AddStream → SetInputMediaType → BeginWriting，此前视频流只调了 AddStream，
        // 从未设输入类型（音频流 945 行有 → aws 全成功，视频缺 → vws=1 后 sticky 全败）。
        // SinkWriter 生成 avcC/stsd 依赖输入媒体类型上的 sequence header；输入类型缺失
        // 时 sink 在写 sample 阶段报 E_UNEXPECTED(0x8000FFFF)、Finalize 报
        // 0xC00D4A45(MF_E_SINK_HEADERS_NOT_FOUND)，半成品 mp4 无 moov/avcC。
        // remux 的输入/输出同为 H264，复用带 sequence header 的 vin 作为输入类型。
        // 用显式 hr 记录而非 IF_FAILED_RETURN：即使此机型 sink 拒绝该调用，也不让
        // 录制直接起不来，同时把 HRESULT 写进诊断供真机判断。
        diag_vsim_ = writer_->SetInputMediaType(vstream_, vin, nullptr);
        vin->Release();
        if (FAILED(diag_vsim_)) {
            set_error(diag_vsim_, "SetInputMediaType(video/H264) 失败");
            return diag_vsim_;
        }
        return S_OK;
    }

    HRESULT config_audio_stream() {
        // PCM 输入 + MFAudioFormat_AAC 目标：让系统 AAC MFT 编码，
        // 避免裸 PCM 直接喂 MP4 sink 在 Finalize 报 0xC00D4A45。
        //
        // IMFSinkWriter 正确用法（无 SetOutputMediaType 这个方法）：
        //   1) AddStream(目标类型=AAC) 建流；pTargetMediaType 描述"写进文件"的格式；
        //   2) SetInputMediaType(输入类型=PCM) 告诉 SinkWriter 喂进来的样本格式。
        // 原实现把 PCM 当目标、AAC 当输出并调用幻想的 SetOutputMediaType，
        // MSVC 编译直接失败（C2039）。
        IMFMediaType* aout = nullptr;   // 目标/编码格式：AAC
        IF_FAILED_RETURN(MFCreateMediaType(&aout), "MFCreateMediaType(audio AAC) 失败");
        aout->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
        aout->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_AAC);
        aout->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, ach_);
        aout->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, arate_);
        aout->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
        aout->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, 128000 / 8);
        // [修复-0xC00D4A45] 显式声明 raw AAC payload（值必须为 0）。MP4 sink
        // 据此生成 esds(AudioSpecificConfig) box；缺省虽默认 0，但真机部分
        // sink 实现下缺失该属性导致 Finalize 拿不到 header 报错，明确设置消除歧义。
        aout->SetUINT32(MF_MT_AAC_PAYLOAD_TYPE, 0);
        IF_FAILED_RETURN(writer_->AddStream(aout, &astream_), "AddStream(audio/AAC) 失败");

        IMFMediaType* ain = nullptr;    // 输入格式：采集线程已统一转成 16-bit PCM
        IF_FAILED_RETURN(MFCreateMediaType(&ain), "MFCreateMediaType(audio PCM) 失败");
        const int pcm_bits = 16;   // AAC MFT 输入硬性要求 16-bit PCM，与采集转换一致
        ain->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
        ain->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_PCM);
        ain->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, ach_);
        ain->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, arate_);
        ain->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, pcm_bits);
        ain->SetUINT32(MF_MT_AUDIO_BLOCK_ALIGNMENT, ach_ * pcm_bits / 8);
        ain->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, arate_ * ach_ * pcm_bits / 8);
        IF_FAILED_RETURN(writer_->SetInputMediaType(astream_, ain, nullptr),
                         "SetInputMediaType(audio/PCM16) 失败（系统 AAC 编码器不可用/格式不支持）");
        ain->Release(); aout->Release();
        return S_OK;
    }

    // [收尾慢根治 v20] 到点只"请求"切段，不做重量操作。write_video 因此恢复
    // 轻量（每帧有界），不再被 Finalize+刷盘+重建 SinkWriter 顶过 30s 超时。
    // 重量操作交给 Python 收到 ADC_ROTATE_PENDING 后显式调 do_rotate()（独立长超时）。
    bool should_rotate() {
        // [修复-首段延迟创建] writer 未建立（仍在等 SPS/PPS）时 seg_start_hns_
        // 尚为 0，此刻做差会得到巨大的伪经过时间而误触发切段。首段还没开始写，
        // 无需切段。
        if (!writer_ || rotate_pending_) return false;
        LONGLONG seg_limit = (LONGLONG)SEGMENT_SECONDS_ * 10000000LL;
        if (qpc_now_hns() - seg_start_hns_ < seg_limit) return false;
        rotate_pending_ = true;   // 只置位一次，避免每帧都返回 PENDING 刷屏
        return true;
    }

    // [收尾慢根治 v20] 真正的分段旋转：Finalize 当前段→原子发布→重建 writer。
    // 由 adc_session_rotate 经 worker 线程显式调用，超时预算独立于 write_video。
    HRESULT do_rotate() {
        if (!rotate_pending_) return S_OK;   // 无待处理请求（幂等）
        HRESULT hr = close_writer(true);     // 内部 flush_pending_au + Finalize + 发布
        if (FAILED(hr)) return hr;
        std::string dummy;
        hr = ensure_writer(dummy);           // 重建新段 SinkWriter，重置 seg_start_hns_
        if (SUCCEEDED(hr)) rotate_pending_ = false;
        return hr;
    }

    HRESULT close_writer(bool publish) {
        if (!writer_) return S_OK;
        // [根因修复 v12] 把尚未写到 AU 边界的最后一帧冲刷进当前段再 Finalize，
        // 否则录屏末尾这帧永远丢失；切段路径同样走这里，新段从空 AU 开始。
        if (writing_) flush_pending_au();
        HRESULT hr = S_OK;
        // [修复-半成品发布] Finalize 会把 writing_ 置回 false，先捕获"本段是否
        // 真正进入过 writing"。ensure_writer 在 BeginWriting 之前失败(AAC 编码器
        // 不可用/流配置失败)时 writer 已建、tmp 已入列、磁盘 tmp 已生成，但从未
        // BeginWriting —— 该 tmp 无 moov、不可播放，绝不能当成功产物发布。
        const bool was_writing = writing_;
        diag_phase(7);   // [诊断 v34] PH=sink_finalize（SinkWriter::Finalize 是最可能的卡死点）
        if (writing_) { hr = writer_->Finalize(); writing_ = false; }
        writer_->Release(); writer_ = nullptr;
        if (FAILED(hr)) {
            set_error(hr, "SinkWriter::Finalize 失败");
            // [诊断 v8] 分路定位 0xC00D4A45：看 aws/vws 谁没被 sink 接受。
            const int uns = g_audio.unsupported_src() ? 1 : 0;
            append_error_stats(video_bytes_, audio_frames_, dropped_,
                               vws_, aws_, vwf_, awf_, vlhr_, alhr_,
                               arate_, ach_, abits_,
                               diag_sps_, diag_pps_, diag_seqh_,
                               uns ? 0 : 1, overflow_.load() ? 1 : 0, uns,
                               video_frame_count_, diag_vsim_);
            return hr;
        }
        if (publish && !tmp_files_.empty()) {
            std::string tmp = tmp_files_.back();
            if (!was_writing) {
                // 半成品：删磁盘 tmp、出列并报错，避免发布损坏 MP4 且 finalize 假成功。
                wchar_t wt[2048];
                MultiByteToWideChar(CP_UTF8, 0, tmp.c_str(), -1, wt, 2048);
                DeleteFileW(wt);
                tmp_files_.pop_back();
                set_error(E_FAIL, "录制段未完成初始化（未能进入 writing 状态），已丢弃半成品");
                return E_FAIL;
            }
            std::string final = tmp;
            size_t p = final.find(".tmp.mp4");
            if (p != std::string::npos) final.replace(p, std::string(".tmp.mp4").size(), ".mp4");
            wchar_t wt[2048], wf[2048];
            MultiByteToWideChar(CP_UTF8, 0, tmp.c_str(), -1, wt, 2048);
            MultiByteToWideChar(CP_UTF8, 0, final.c_str(), -1, wf, 2048);
            diag_phase(8);   // [诊断 v34] PH=movefile（改名发布，已 Finalize 完）
            // [收尾慢根治 v20] 去掉 MOVEFILE_WRITE_THROUGH：它是同卷改名却强制把
            // 几十~上百 MB 的 tmp 刷到物理盘，在慢盘/EDR 实时扫描下可达数十秒，
            // 是切段与收尾卡顿的元凶。同卷 rename 本身是元数据操作、天然原子，
            // MOVEFILE_REPLACE_EXISTING 已足够；崩溃残留的 tmp 由下次启动
            // core.tmpfiles.sweep_workdirs 兜底清理，无需用 WRITE_THROUGH 换。
            if (!MoveFileExW(wt, wf, MOVEFILE_REPLACE_EXISTING)) {
                HRESULT eh = HRESULT_FROM_WIN32(GetLastError());
                set_error(eh, "原子发布临时文件失败");
                return eh;
            }
            published_.push_back(final);
        }
        return S_OK;
    }

    std::string out_dir_, stem_;
    int width_, height_, fps_num_, fps_den_;
    int arate_, abits_, ach_;
    IMFSinkWriter* writer_;
    DWORD vstream_, astream_;
    bool writing_;
    std::atomic<bool> subscribed_{false};
    int seg_no_;
    // 跨线程读写：on_audio 在采集线程检查，write_video/finalize 在 worker
    // 线程写入 —— 必须是原子，否则数据竞争（未定义行为）。
    std::atomic<bool> finalized_{false}, discarded_{false};
    LONGLONG seg_start_hns_;
    // [收尾慢根治 v20] 到分段阈值时由 should_rotate 置位，Python 调 do_rotate 执行
    // 重量切段后清除。只由 worker 线程读写（write_video/rotate 都在 worker），无竞态。
    bool rotate_pending_;
    static const int SEGMENT_SECONDS_ = 170;   // 与 core.constants.REC_SEGMENT_S 一致
    std::vector<std::string> tmp_files_, published_;
    long long video_bytes_, audio_frames_;
    // [数据竞争修复 v35] dropped_ 被 WASAPI 采集线程（on_audio 队列满丢块）与
    // worker（push_sample 写入失败）并发写、stats() 跨线程读——必须原子，否则
    // 是数据竞争（未定义行为）。queue_peak_ms_ 同理（on_audio 写 / stats 读）。
    std::atomic<long long> dropped_;
    std::atomic<int> queue_peak_ms_;
    // [诊断 v8] 分路写入统计：vws/aws=各路 WriteSample 成功数；vwf/awf=失败数；
    // vlhr/alhr=各路最后一次 HRESULT。0xC00D4A45 据此判断是哪一路没喂进 sink。
    long long vws_, aws_, vwf_, awf_;
    HRESULT vlhr_, alhr_;
    HRESULT diag_vsim_;   // 诊断：SetInputMediaType(video) 的 HRESULT，S_OK=输入类型被接受
    int diag_sps_, diag_pps_, diag_seqh_;   // 诊断：注入 sink 的 sequence header 长度
    std::deque<AudioBlock> audio_q_;
    std::mutex audio_q_mtx_;
    // [修复-收尾慢] 与 audio_q_ 同锁维护的累计时长(100ns)：on_audio 入队时 +=，
    // drain 移出时归零。用于把 overflow 判定从 O(n) 遍历降为 O(1)。
    LONGLONG queued_hns_;
    // [根因修复 v12] 跨 native 调用累积的当前 AU 的 NAL。Python 每次只送一条
    // AnnexB NAL，一帧的 SEI/VCL 常跨多次调用，必须攒齐再写成一个完整 sample。
    std::vector<std::vector<unsigned char>> pending_au_;
    std::atomic<bool> overflow_{false}, mic_stopped_{false};
    LONGLONG last_audio_end_;   // 已写入音频的最后结束时刻（100ns，QPC 时基）
    // [收尾卡死根治 v35] 已写入音频样本的最大段内相对时间戳（100ns）。
    // write_audio_block 用它做单调门控：音频时间轴绝不回退（设备热切换/乱序块
    // 时把 rel_ts 抬到上一值）。切段时随新段时间轴归零。
    LONGLONG last_audio_rel_ts_;
    // [视频时间戳 v15] 帧号主钟 + 音频真实时长校准。H264 裸流无时间戳，且屏幕录制
    // 真实帧率随设备/负载漂移（真机实测 29.27fps，非硬编码的 30fps）。v10 用
    // 帧号×固定33.33ms 合成时间轴 → 视频比音频短 2.4% 且随录制时长线性累积，
    // 表现为"声音快、画面慢"。v15 改为累加式时间戳 + 用音频样本时长做观测源
    // 实时校准每帧帧长：既保持严格单调等间隔(sink 要求)，又让视频时间轴收敛到
    // 音频真实时长。切段时全部归零/重置（每段独立 MP4）。
    long long video_frame_count_;
    LONGLONG video_ts_hns_;        // 累加式视频时间戳(相对段起点,100ns)
    LONGLONG video_frame_dur_hns_; // 校准后的当前帧长(100ns), 初值=名义帧长
    // [音画同步 v16] 干净的帧长观测源：只累加「采集时刻 >= 视频段起点」的音频
    // 时长。v15 用 audio_frames_ 全局累计，包含麦克风先于 screenrecord 启动的
    // 前置音频(真机实证约1.3s)，导致观测帧长虚高4%、视频被拉长。按 ts 过滤后
    // 只统计与视频帧同时段的音频，观测帧长=真实帧长。
    LONGLONG sync_audio_hns_;
    // [音画同步 v39] 上次音频排空（drain_audio_queued）时的 QPC 时刻（0=尚未排空）。
    // sync_audio_hns_ 只在排空时增长（200ms 一次），直接拿它当时钟会呈锯齿状；
    // 「sync_audio_hns_ + (now - last_drain_qpc_)」可外推出连续的音频时钟，
    // 既保持与音频同一时基，又不会因排空间隔产生台阶。见 push_sample 的
    // 「绝对位置回拉」。
    LONGLONG last_drain_qpc_;
    // 视频 SPS/PPS 缓存：采集线程(write_video)写，worker 线程(config_video_stream)读。
    std::vector<unsigned char> sps_, pps_;
    std::mutex seq_mtx_;
};

/* --------------------------- 句柄表 & C ABI --------------------------- */

static std::mutex g_sessions_mtx;
static std::vector<RecordSession*> g_sessions;
static RecordSession* find_session(long long h) {
    std::lock_guard<std::mutex> lk(g_sessions_mtx);
    for (auto* s : g_sessions) if ((long long)s == h) return s;
    return nullptr;
}

extern "C" long long adc_session_create(const char* out_dir, const char* stem,
        int width, int height, int fps_num, int fps_den,
        int arate, int abits, int ach, char* first_tmp, int first_tmp_cap) {
    if (!g_mf_ready.load()) { set_error_text("MF 未初始化：请先调用 adc_init（MTA worker 线程）"); return 0; }
    auto* s = new RecordSession(out_dir, stem, width, height, fps_num, fps_den, arate, abits, ach);
    std::string first;
    if (FAILED(s->create(first))) { delete s; return 0; }
    { std::lock_guard<std::mutex> lk(g_sessions_mtx); g_sessions.push_back(s); }
    if (first_tmp && first_tmp_cap > 0) {
        size_t n = first.size(); if ((int)n > first_tmp_cap - 1) n = (size_t)(first_tmp_cap - 1);
        memcpy(first_tmp, first.c_str(), n); first_tmp[n] = '\0';
    }
    return (long long)s;
}
extern "C" int adc_session_write_video(long long h, const unsigned char* data, int len) {
    RecordSession* s = find_session(h);
    if (!s) { set_error_text("会话句柄无效"); return E_INVALIDARG; }
    return s->write_video(data, len);
}
// [收尾慢根治 v20] Python 收到 write_video 的 ADC_ROTATE_PENDING 后显式调用，
// 在独立（长超时）worker 调用里完成 Finalize+刷盘+重建，不占用 write 的 30s 预算。
extern "C" int adc_session_rotate(long long h) {
    RecordSession* s = find_session(h);
    if (!s) { set_error_text("会话句柄无效"); return E_INVALIDARG; }
    HRESULT hr = s->rotate_segment();   // public 转发（do_rotate 在 private 区）
    return (int)hr;
}
extern "C" int adc_session_mark_mic_stop(long long h) {
    RecordSession* s = find_session(h);
    return s ? s->mark_mic_stop() : E_INVALIDARG;
}
// [修复-真机 overflow] 供 Python 定时器经 worker 线程周期调用，主动排空音频队列，
// 使音频写入与 video sample 解耦；视频流稀疏/中断时音频仍能持续写入 SinkWriter。
extern "C" int adc_session_drain_audio(long long h) {
    RecordSession* s = find_session(h);
    return s ? s->drain_audio_tick() : E_INVALIDARG;
}
extern "C" int adc_session_finalize(long long h, char* published, int cap) {
    RecordSession* s = find_session(h);
    if (!s) return E_INVALIDARG;
    std::string pub;
    int rc = s->finalize(pub);
    if (rc == 0 && published && cap > 0) {
        size_t n = pub.size(); if ((int)n > cap - 1) n = (size_t)(cap - 1);
        memcpy(published, pub.c_str(), n); published[n] = '\0';
    }
    return rc;
}
extern "C" void adc_session_discard(long long h) {
    RecordSession* s = find_session(h);
    if (s) s->discard();
}
extern "C" void adc_session_destroy(long long h) {
    std::lock_guard<std::mutex> lk(g_sessions_mtx);
    for (auto it = g_sessions.begin(); it != g_sessions.end(); ++it) {
        if ((long long)*it == h) { delete *it; g_sessions.erase(it); break; }
    }
}
extern "C" int adc_session_stats(long long h, long long* vb, long long* af, long long* dr, int* qp) {
    RecordSession* s = find_session(h);
    if (!s) return E_INVALIDARG;
    s->stats(vb, af, dr, qp); return 0;
}

/* [音画同步 v39] 收尾时的时间轴残差（毫秒，正=视频时间轴比音频长）。
 * 只用于真机验证：绝对位置回拉生效后该值应收敛在几百毫秒内，修复前会随录制
 * 时长一路涨到数秒（用户那段 97.5s 视频配 89.5s 音频即 +8s）。 */
extern "C" int adc_session_sync_drift(long long h, long long* drift_ms) {
    RecordSession* s = find_session(h);
    if (!s) return E_INVALIDARG;
    if (drift_ms) *drift_ms = s->sync_drift_ms();
    return 0;
}
