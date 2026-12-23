# -*- coding: utf-8 -*-
"""core.tmpfiles 的单测：清理边界必须「宁可留，也不误删」。

这些文件是「查看大文件」时 pull 到系统临时目录的副本，堆积起来能吃掉几个 GB；
但同一目录下还有别的程序的文件、以及用户正在看的那一份 —— 删错比不删更糟。
本文件的用例即把「什么必须留着」钉死。
"""
import os
import time

from core import tmpfiles


def _mk(dirp, name, age_s=0, size=10):
    p = os.path.join(str(dirp), name)
    with open(p, "wb") as f:
        f.write(b"x" * size)
    t = time.time() - age_s
    os.utime(p, (t, t))
    return p


def test_removes_old_view_files(tmp_path):
    old = _mk(tmp_path, "adb_view_aaaa_a.log", age_s=7200)
    stat = tmpfiles.sweep_view_files(keep_newest=0, min_age_s=0,
                                     directory=str(tmp_path))
    assert stat["removed"] == 1 and not os.path.exists(old)
    assert stat["freed"] == 10


def test_keeps_newest_n(tmp_path):
    paths = [_mk(tmp_path, "adb_view_%d_a.log" % i, age_s=1000 * (i + 1))
             for i in range(5)]
    # 最新的 2 个（age 最小）必须留着
    stat = tmpfiles.sweep_view_files(keep_newest=2, min_age_s=0,
                                     directory=str(tmp_path))
    assert stat["removed"] == 3
    alive = [p for p in paths if os.path.exists(p)]
    assert len(alive) == 2
    assert paths[0] in alive and paths[1] in alive


def test_respects_min_age(tmp_path):
    """刚生成的文件一律不删：系统查看器可能正开着它。"""
    fresh = _mk(tmp_path, "adb_view_fresh_a.log", age_s=5)
    stat = tmpfiles.sweep_view_files(keep_newest=0, min_age_s=600,
                                     directory=str(tmp_path))
    assert stat["removed"] == 0
    assert os.path.exists(fresh)


def test_ignores_other_files_and_dirs(tmp_path):
    other = _mk(tmp_path, "report.docx", age_s=99999)
    d = os.path.join(str(tmp_path), "adb_view_iamadir")
    os.makedirs(d)
    stat = tmpfiles.sweep_view_files(keep_newest=0, min_age_s=0,
                                     directory=str(tmp_path))
    assert stat["removed"] == 0
    assert os.path.exists(other) and os.path.isdir(d)


def test_default_prefixes_only_touch_view_files(tmp_path):
    mine = _mk(tmp_path, "adb_view_x", age_s=99999)
    stat = tmpfiles.sweep(prefixes=(tmpfiles.VIEW_PREFIX,), keep_newest=0,
                          min_age_s=0, directory=str(tmp_path))
    assert stat["removed"] == 1 and not os.path.exists(mine)


def test_failed_removal_is_counted_not_raised(tmp_path, monkeypatch):
    """Windows 上文件被查看器占用时删除会抛 OSError：只跳过，不影响调用方。"""
    _mk(tmp_path, "adb_view_locked", age_s=99999)

    def boom(path):
        raise OSError(13, "in use")

    monkeypatch.setattr(tmpfiles.os, "remove", boom)
    stat = tmpfiles.sweep_view_files(keep_newest=0, min_age_s=0,
                                     directory=str(tmp_path))
    assert stat["failed"] == 1 and stat["removed"] == 0


def test_missing_dir_is_silent(tmp_path):
    stat = tmpfiles.sweep_view_files(directory=str(tmp_path / "nope"))
    assert stat["removed"] == 0 and stat["scanned"] == 0


def test_boot_sweep_keeps_recent_leftovers(tmp_path):
    """启动清理只动「一小时前的」：上一轮刚导出的文件可能还在被别的程序打开。"""
    recent = _mk(tmp_path, "adb_view_recent", age_s=60)
    old = _mk(tmp_path, "adb_view_old", age_s=7200)
    stat = tmpfiles.boot_sweep(directory=str(tmp_path))
    assert stat["removed"] == 1
    assert os.path.exists(recent) and not os.path.exists(old)


def test_stats_keys(tmp_path):
    stat = tmpfiles.sweep_view_files(directory=str(tmp_path))
    assert set(stat) == {"removed", "freed", "kept", "failed", "scanned"}


def test_symlink_is_not_followed(tmp_path):
    """临时目录里可能有指向别处的符号链接：绝不跟进去删。"""
    target = _mk(tmp_path, "real_file", age_s=99999)
    link = os.path.join(str(tmp_path), "adb_view_link")
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        return          # 平台不支持符号链接（无权限的 Windows）时跳过
    stat = tmpfiles.sweep_view_files(keep_newest=0, min_age_s=0,
                                     directory=str(tmp_path))
    assert stat["removed"] == 0
    assert os.path.exists(target)


def test_boot_sweep_covers_upload_and_devaudio_leftovers(tmp_path):
    """启动清理必须覆盖另外两类本程序产物，否则崩溃一次就留下几百 MB 孤儿。

    adb_up_*（上传中转）与 adb_devaudio_*.wav（录屏时的设备音频）正常路径都由
    调用方删掉，只在进程被强杀 / 异常退出时残留 —— 恰恰是用户既不知道文件名、
    也不知道它们在哪的那一类。此前 DEFAULT_PREFIXES 只有 adb_view_，这两类
    永远清不掉。
    """
    keep = _mk(tmp_path, "别删我.txt", age_s=7200)
    up = _mk(tmp_path, "adb_up_deadbeef_a.apk", age_s=7200)
    wav = _mk(tmp_path, "adb_devaudio_A1_121845.wav", age_s=7200)
    view = _mk(tmp_path, "adb_view_ab_log.txt", age_s=7200)
    stat = tmpfiles.boot_sweep(min_age_s=3600.0, directory=str(tmp_path))
    assert stat["removed"] == 3, stat
    assert os.path.exists(keep), "非本程序的文件一个都不能动"
    for p in (up, wav, view):
        assert not os.path.exists(p), "应删除：%s" % p


def test_boot_sweep_covers_scrcpy_logs(tmp_path):
    """scrcpy 日志也要纳入启动清理。

    ScrcpyLauncher 正常路径会删自己的日志，但进程被强杀 / 崩溃时删不掉：
    每台设备一个 adc_scrcpy_<序列号>.log，长期下来没人知道它们是什么。
    """
    log = _mk(tmp_path, "adc_scrcpy_A1.log", age_s=7200)
    keep = _mk(tmp_path, "scrcpy-A1.txt", age_s=7200)     # 前缀不同，不能碰
    stat = tmpfiles.boot_sweep(min_age_s=3600.0, directory=str(tmp_path))
    assert stat["removed"] == 1, stat
    assert not os.path.exists(log)
    assert os.path.exists(keep)


def test_boot_sweep_covers_shot_preview(tmp_path):
    """关闭「自动保存文件」时的截图也纳入启动清理。

    screen_service 注释承诺这些 adc_shot_*.png「随程序退出/启动被清理」，但它们
    既不在保存目录、正常路径也没人主动删；此前不在 DEFAULT_PREFIXES 里，等于
    永久堆积在 %TEMP%（每张数 MB，关掉自动保存反复截图会越积越多）。
    """
    shot = _mk(tmp_path, "adc_shot_A1_112133_1.png", age_s=7200)
    keep = _mk(tmp_path, "screenshot_A1_112133_1.png", age_s=7200)  # 保存目录那种，前缀不同
    stat = tmpfiles.boot_sweep(min_age_s=3600.0, directory=str(tmp_path))
    assert stat["removed"] == 1, stat
    assert not os.path.exists(shot), "预览截图应被启动清理"
    assert os.path.exists(keep), "非预览前缀的文件不能动"


def _mk_workdir(dirp, name, age_s=0):
    """造一个带 .tmp.mp4 中间态的工作目录，并可选地回拨 mtime。"""
    d = os.path.join(str(dirp), name)
    os.makedirs(d)
    with open(os.path.join(d, "seg.tmp.mp4"), "wb") as f:
        f.write(b"MP4" * 10)
    t = time.time() - age_s
    for p in (d, os.path.join(d, "seg.tmp.mp4")):
        os.utime(p, (t, t))
    return d


def test_sweep_workdirs_removes_old_only(tmp_path):
    """只递归删除足够旧的 adc_mf_ 目录，新的（另一实例活跃）保留。"""
    old = _mk_workdir(tmp_path, "adc_mf_old_1", age_s=7200)
    fresh = _mk_workdir(tmp_path, "adc_mf_fresh_2", age_s=5)
    stat = tmpfiles.sweep_workdirs(
        min_age_s=600, directory=str(tmp_path), now=time.time())
    assert stat["removed"] == 1 and stat["kept"] == 1, stat
    assert not os.path.exists(old), "旧工作目录应被递归删除"
    assert os.path.isdir(fresh), "刚生成的目录（可能正被录制）不能删"
    assert stat["scanned"] == 2


def test_sweep_workdirs_skips_files_and_other_prefixes(tmp_path):
    """普通文件、其它前缀、符号链接一律不碰（宁可留，也不误删）。"""
    work = _mk_workdir(tmp_path, "adc_mf_dead_1", age_s=7200)
    other_dir = os.path.join(str(tmp_path), "adb_view_something")
    os.makedirs(other_dir)
    plain = _mk(tmp_path, "report.docx", age_s=7200)
    stat = tmpfiles.sweep_workdirs(
        min_age_s=0, directory=str(tmp_path), now=time.time())
    assert stat["removed"] == 1, stat
    assert not os.path.exists(work)
    assert os.path.isdir(other_dir), "前缀不符的目录不能删"
    assert os.path.exists(plain), "普通文件不能删"

    # 符号链接伪装成 adc_mf_ 目录：不跟随、不删除（Windows 上创建可能需权限，
    # 失败则跳过该分支，不算测试失败）。
    target = os.path.join(str(tmp_path), "keep_target")
    os.makedirs(target)
    link = os.path.join(str(tmp_path), "adc_mf_link")
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        return
    stat2 = tmpfiles.sweep_workdirs(
        min_age_s=0, directory=str(tmp_path), now=time.time())
    assert stat2["removed"] == 0, stat2
    assert os.path.isdir(target), "符号链接的目标绝不能被删"


def test_boot_sweep_cleans_chunk_upload_parts(tmp_path):
    """分片上传的 adc_up_*.part 中转文件属于本程序，崩溃残留后启动清理要收掉。"""
    chunk = _mk(tmp_path, "adc_up_t1_1a2b3c4d.part", age_s=7200)
    plain = _mk(tmp_path, "my_report.part", age_s=7200)
    stat = tmpfiles.boot_sweep(directory=str(tmp_path), now=time.time())
    assert stat["removed"] == 1, stat
    assert not os.path.exists(chunk)
    assert os.path.exists(plain), "非本程序前缀的文件不能碰"
