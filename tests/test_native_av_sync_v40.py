"""v40 低帧率音画同步算法的数学等价回归。

现场物证（用户成片 record_141B333558334316_20261225_110128_p1.mp4）：
- 音频 85.707s 连续，视频 674 帧、时间轴 31.384s（每帧 46.667ms = 1.4×名义30fps）
- 实际送帧率约 7.9fps；v39 的帧长上限 1.4×名义把时间轴锁死，整段 2.7× 快放。

本测试用与 native/adc_mf_sink.cpp push_sample() 完全一致的公式模拟帧时钟，
并核对源码关键常量未被回退，确保真机低帧率不会再被钳死。
"""

from pathlib import Path

import pytest

CPP = Path(__file__).resolve().parents[1] / "native" / "adc_mf_sink.cpp"
HNS = 10_000_000  # 100ns 单位
NOMINAL = HNS * 1 // 30  # 名义 30fps = 333333 (100ns)


def simulate(frame_times_hns, *, v40=True):
    """按 native push_sample 的视频分支逐帧推进，返回 (帧长列表, 末帧时间轴)。"""
    dur_min = NOMINAL * 7 // 10 if not v40 else NOMINAL * 4 // 10
    dur_max = NOMINAL * 6 if v40 else NOMINAL * 14 // 10
    step = NOMINAL // 25 if v40 else NOMINAL // 50
    fix_lim = NOMINAL if v40 else NOMINAL // 3

    frame_dur = NOMINAL
    video_ts = 0
    durs = []
    for count, audio_ref in enumerate(frame_times_hns):
        if count >= 5 and audio_ref > 0:
            observed = audio_ref // (count + 1)
            observed = max(dur_min, min(dur_max, observed))
            delta = max(-step, min(step, observed - frame_dur))
            frame_dur += delta
        dur_now = frame_dur
        if count >= 5 and audio_ref > 0:
            ahead = video_ts - audio_ref
            fix = max(-fix_lim, min(fix_lim, ahead // 25))
            dur_now -= fix
            dur_now = max(dur_min, min(dur_max, dur_now))
        durs.append(dur_now)
        video_ts += dur_now
    return durs, video_ts


def test_v39_reproduces_user_evidence_31s_video_vs_857s_audio():
    """对照组：旧上限确实把 674 帧压成 ~31.4s，复现用户物证。"""
    total = int(85.707021 * HNS)
    n = 674
    times = [total * (i + 1) // n for i in range(n)]
    durs, video_ts = simulate(times, v40=False)
    assert abs(video_ts / HNS - 31.384) < 0.3
    assert abs(durs[-1] - NOMINAL * 14 // 10) <= 1
    assert total / HNS - video_ts / HNS > 50


def test_v40_low_fps_converges_to_audio_clock():
    """v40：同一份 7.9fps 真机物证下，视频时间轴贴合 85.707s 音频时钟。"""
    total = int(85.707021 * HNS)
    n = 674
    times = [total * (i + 1) // n for i in range(n)]
    durs, video_ts = simulate(times, v40=True)
    assert abs(video_ts / HNS - total / HNS) < 1.0
    assert all(d > 0 for d in durs), "帧长必须严格为正，保证 sink 时间戳递增"
    assert all(NOMINAL * 4 // 10 <= d <= NOMINAL * 6 for d in durs)
    # 收敛后每帧时长应贴近真实 127ms，而非 46.7ms 上限
    assert abs(durs[-1] - total // n) < 0.01 * HNS


@pytest.mark.parametrize(
    "total_s,n,label",
    [
        (85.707, 2571, "正常 30fps"),
        (85.707, 4285, "偏高 50fps"),
        (120.0, 900, "低帧 7.5fps"),
    ],
)
def test_v40_various_frame_rates_stay_synced(total_s, n, label):
    """不同真实帧率下 v40 都能把视频时间轴对齐到音频时钟。"""
    total = int(total_s * HNS)
    times = [total * (i + 1) // n for i in range(n)]
    _, video_ts = simulate(times, v40=True)
    assert abs(video_ts / HNS - total_s) < 1.0, label


def test_v40_recovers_from_burst_stall():
    """前 10s 设备卡顿只有 2fps、后 75s 恢复 30fps：不锁死、不永久超前。"""
    times_hns = []
    t = 0
    for _ in range(20):
        t += HNS // 2
        times_hns.append(t)
    for _ in range(2250):
        t += NOMINAL
        times_hns.append(t)
    durs, video_ts = simulate(times_hns, v40=True)
    assert abs(video_ts - t) < 1.0 * HNS
    assert all(d > 0 for d in durs)


def test_cpp_constants_match_simulation():
    """守卫 cpp 真实常量与模拟一致，防止源码回退后测试仍绿。"""
    code = "\n".join(
        ln.split("//")[0] for ln in CPP.read_text(encoding="utf-8").splitlines()
    )
    assert "const LONGLONG dur_min = nominal * 4 / 10;" in code
    assert "const LONGLONG dur_max = nominal * 6;" in code
    assert "LONGLONG step = nominal / 25;" in code
    assert "const LONGLONG fix_lim = nominal;" in code
    assert "dur_now > dur_max" in code
    assert "dur_now < dur_min" in code
    assert "video_ts_hns_ += dur_now;" in code
