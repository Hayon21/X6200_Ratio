"""看板与命令行共用的扫频流程和候选峰分析。"""
import math
from statistics import median

from .rigctl import RigctlError


MARGIN_DB = 5
WINDOW_RADIUS = 10


def analyze_scan(data):
    """按频率递增的 (MHz, 相对 S9 的 dB) 序列计算阈值和候选峰。"""
    levels = [db if db is not None and math.isfinite(db) else None for _, db in data]
    valid = [db for db in levels if db is not None]
    baseline = median(valid) if valid else None
    thresholds = []
    peaks = []
    in_peak = False
    for i, (mhz, _) in enumerate(data):
        # 滑动中位数跟踪底噪变化，局部有效点不足时退回全段估计。
        window = levels[max(0, i - WINDOW_RADIUS):i + WINDOW_RADIUS + 1]
        nearby = [db for db in window if db is not None]
        floor = median(nearby) if len(nearby) >= 3 else baseline
        threshold = floor + MARGIN_DB if floor is not None else None
        thresholds.append(threshold)
        db = levels[i]
        if db is None or db < threshold:
            in_peak = False
            continue
        # 同一连续过阈区间只保留最强点，等强时保留较低频率。
        if not in_peak:
            peaks.append((mhz, db))
        elif db > peaks[-1][1]:
            peaks[-1] = (mhz, db)
        in_peak = True
    peaks.sort(key=lambda item: item[1], reverse=True)
    return {
        "baseline": baseline,
        "threshold": baseline + MARGIN_DB if baseline is not None else None,
        "thresholds": thresholds,
        "peaks": peaks,
    }


def iter_scan(client, start_hz, end_hz, step_hz, settle_s, cancel_event, *, mode=None, settings=None):
    """逐点采样，取消、通信失败或生成器关闭时均尝试恢复电台。"""
    if not 0 < start_hz <= end_hz or step_hz <= 0:
        raise ValueError("请检查起止频率和步进")
    if not math.isfinite(settle_s) or settle_s < 0:
        raise ValueError("停留时间必须为非负有限值")
    if cancel_event.is_set():
        return
    # 自动观测不得在发射或收发状态未知时开始调频。
    if client.get_ptt() is not False:
        raise RigctlError("未确认接收状态，取消扫描")
    original_hz = client.get_freq()
    original_mode, original_width = client.get_mode()
    requested = "WFM" if 88_000_000 <= start_hz <= end_hz <= 108_000_000 else mode
    try:
        for hz in range(start_hz, end_hz + 1, step_hz):
            if cancel_event.is_set():
                return
            client.set_freq(hz)
            if hz == start_hz and requested:
                # 进入目标波段后再设模式，记录实际读回的滤波带宽。
                client.set_mode(requested)
                # 切换模式后 Hamlib 可能短暂返回旧带宽，跨过缓存期再确认。
                if cancel_event.wait(1.5):
                    return
                actual, width = client.get_mode()
                for _ in range(3):
                    if cancel_event.wait(0.2):
                        return
                    latest = client.get_mode()
                    if latest == (actual, width) and actual == requested:
                        break
                    actual, width = latest
                else:
                    raise RigctlError(f"模式或带宽未稳定，最后读回 {actual} {width} Hz")
                if actual != requested:
                    raise RigctlError(f"模式读回 {actual}，需要 {requested}")
                if settings is not None:
                    settings.update(mode=actual, width=width)
            if cancel_event.wait(settle_s):
                return
            yield hz / 1e6, client.get_strength()
    finally:
        # 跨波段时调频可能改变模式，故先恢复频率，再恢复模式和带宽。
        try:
            client.set_freq(original_hz)
        finally:
            client.set_mode(original_mode, original_width)
        # 写命令被接受后再次读回，避免静默停留在最后一个扫描频点。
        restored_hz = client.get_freq()
        mode, width = client.get_mode()
        if restored_hz != original_hz or mode != original_mode or (
                original_width > 0 and width != original_width):
            raise RigctlError(f"恢复读回不符，当前为 {restored_hz} Hz {mode} {width} Hz")
