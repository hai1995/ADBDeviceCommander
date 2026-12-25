"""v41 音频时钟直驱视频时间轴的数学等价回归。

两份真机物证：
1. record_141B333558334316_20261225_110128_p1.mp4：674 帧视频 31.384s / 音频 85.707s
   （v39 帧长上限 1.4×名义锁死，残差 54.3s）。
2. record_f44b169a_20261225_155000_p1.mp4：848 帧视频 106.896s / 音频 120.661s
   （v40 把上限放到 6×名义仍有 13.9s 残差，后段真实帧率跌到 3.9fps）。

v41 取消名义帧率窗口与增益调参，直接让每帧时间戳贴合连续音频时钟。
"""

from pathlib import Path

import pytest

CPP = Path(__file__).resolve().parents[1] / "native" / "adc_mf_sink.cpp"
HNS = 10_000_000
NOMINAL = HNS // 30


def simulate_legacy(frame_times_hns, version):
    """v39 / v40 的「速度校准 + 位置回拉」原算法，用于对照复现真机残差。"""
    assert version in ("v39", "v40")
    if version == "v39":
        dur_min, dur_max = NOMINAL * 7 // 10, NOMINAL * 14 // 10
        step, fix_lim = NOMINAL // 50, NOMINAL // 3
    else:
        dur_min, dur_max = NOMINAL * 4 // 10, NOMINAL * 6
        step, fix_lim = NOMINAL // 25, NOMINAL
    frame_dur = NOMINAL
    video_ts = 0
    for count, audio_ref in enumerate(frame_times_hns):
        if count >= 5 and audio_ref > 0:
            observed = audio_ref // (count + 1)
            observed = max(dur_min, min(dur_max, observed))
            frame_dur += max(-step, min(step, observed - frame_dur))
        dur_now = frame_dur
        if count >= 5 and audio_ref > 0:
            ahead = video_ts - audio_ref
            fix = max(-fix_lim, min(fix_lim, ahead // 25))
            dur_now -= fix
            dur_now = max(dur_min, min(dur_max, dur_now))
        video_ts += dur_now
    return video_ts


def simulate_v41(frame_times_hns):
    """与 native/adc_mf_sink.cpp v41 push_sample() 视频分支一致的逐帧推进。"""
    dur_min = NOMINAL // 10
    dur_cap = 2 * HNS
    frame_dur = NOMINAL
    video_ts = 0
    durs = []
    for count, audio_ref in enumerate(frame_times_hns):
        dur_now = frame_dur
        if count >= 5 and audio_ref > 0:
            dur_now = audio_ref - video_ts
            dur_now = max(dur_min, min(dur_cap, dur_now))
            frame_dur = dur_now
        durs.append(dur_now)
        video_ts += dur_now
    return durs, video_ts


def frame_times(total_s, n, lag_hns=0):
    """生成 n 帧的真实到达时刻（= 连续音频时钟 audio_ref），可附加恒定队列滞后。"""
    total = int(total_s * HNS)
    return [total * (i + 1) // n - lag_hns for i in range(n)]


def real_evidence_frame_times():
    """按物证2 逐 10s 实测帧率构造的非均匀到达时刻（累计 848 帧 / 120.661s）。"""
    rates = [8.7, 9.5, 20.6, 7.0, 6.9, 6.5, 5.1, 5.4, 5.5, 5.7, 3.9, 5.0]
    counts = [round(r * 10) for r in rates]
    times, t = [], 0
    for c in counts:
        for i in range(1, c + 1):
            times.append(t + int(10 * HNS * i / c))
        t += 10 * HNS
    # 等距抽样到精确 848 帧，再线性拉伸到物证的 120.661s（保持非均匀帧率分布）
    picked = [times[i * (len(times) - 1) // 847] for i in range(848)]
    scale = 120.660958 * HNS / picked[-1]
    return [int(x * scale) for x in picked]


def test_v39_v40_reproduce_both_user_evidence():
    """对照组：旧算法在非均匀低帧率下大幅失步，回归能捕获回退。"""
    t1 = frame_times(85.707021, 674)
    assert abs(simulate_legacy(t1, "v39") / HNS - 31.384) < 0.3
    t2 = real_evidence_frame_times()
    assert len(t2) == 848
    assert 120.661 - simulate_legacy(t2, "v40") / HNS > 5.0
    _, v41_end = simulate_v41(t2)
    assert abs(v41_end / HNS - 120.661) < 0.2


@pytest.mark.parametrize(
    "total_s,n,label",
    [
        (85.707021, 674, "物证1：7.9fps"),
        (120.660958, 848, "物证2：7.0fps"),
        (120.0, 3600, "30fps"),
        (120.0, 6000, "50fps"),
        (120.0, 360, "3fps 极低帧率"),
        (120.0, 240, "2fps 极端卡顿"),
    ],
)
def test_v41_converges_across_frame_rates(total_s, n, label):
    """v41：从 2fps 到 50fps，视频时间轴始终贴合连续音频时钟。"""
    times = frame_times(total_s, n)
    durs, video_ts = simulate_v41(times)
    assert abs(video_ts / HNS - total_s) < 0.2, label
    assert all(d > 0 for d in durs), label
    assert all(d <= 2 * HNS for d in durs), label


def test_v41_tolerates_audio_clock_lag():
    """音频排空队列有 0.3s 恒定滞后时，残差也不超过该滞后 + 一帧。"""
    times = frame_times(120.660958, 848, lag_hns=3_000_000)
    durs, video_ts = simulate_v41(times)
    assert 0.25 < (int(120.660958 * HNS) - video_ts) / HNS < 0.6
    assert all(d > 0 for d in durs)


def test_v41_recovers_from_burst_stall():
    """前 10s 卡顿 2fps、后 110s 恢复 30fps：不锁死、不永久超前。"""
    times = []
    t = 0
    for _ in range(20):
        t += HNS // 2
        times.append(t)
    for _ in range(3300):
        t += NOMINAL
        times.append(t)
    durs, video_ts = simulate_v41(times)
    assert abs(video_ts - t) < HNS // 10
    assert all(d > 0 for d in durs)


def test_cpp_constants_match_simulation():
    """守卫 cpp 真实公式未被回退到名义帧率窗口。"""
    code = "\n".join(
        ln.split("//")[0] for ln in CPP.read_text(encoding="utf-8").splitlines()
    )
    assert "dur_now = audio_ref - video_ts_hns_;" in code
    assert "const LONGLONG dur_min = nominal / 10;" in code
    assert "const LONGLONG dur_cap = 2 * 10000000LL;" in code
    assert "video_frame_dur_hns_ = dur_now;" in code
    assert "video_ts_hns_ += dur_now;" in code
    assert "rel_ts = video_ts_hns_;" in code
    assert "dur = dur_now;" in code
    assert "nominal * 6" not in code
