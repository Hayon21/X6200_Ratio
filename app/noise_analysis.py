"""按扫频记录估计底噪，筛查等间距峰并汇总本地小时。"""
from collections import defaultdict
from datetime import datetime
from math import isfinite
from statistics import median

from .scan_analysis import analyze_scan


def _find_combs(peaks, missing):
    """只报告实测峰，等间距载波也可能来自正常信道规划。"""
    # 用整数 Hz 判定周期，避免 MHz 浮点差造成误判。
    frequencies = sorted({round(mhz * 1e6) for mhz, _ in peaks})
    present = set(frequencies)
    candidates = []
    for index, first in enumerate(frequencies):
        # 从相邻两峰或隔一个杂峰的两峰估算间距，限制长扫描的搜索量。
        for second in frequencies[index + 1:index + 3]:
            gap = second - first
            if first - gap in present:
                continue
            # 缺测也可能出现在第一个间距，先向前回查一次。
            skipped = first - gap in missing and first - 2 * gap in present
            run = [first - 2 * gap, first, second] if skipped else [first, second]
            while True:
                target = run[-1] + gap
                # 仅跨过一次明确缺测，不能把正常的低读数假定成峰。
                if target in missing and not skipped:
                    target += gap
                    skipped = True
                if target not in present:
                    break
                run.append(target)
            if len(run) >= 4:
                candidates.append((gap, run))

    # 优先保留长序列，抑制同一组峰按两倍间距被重复统计。
    results = []
    used = set()
    for gap, run in sorted(candidates, key=lambda item: (-len(item[1]), item[0])):
        if all(hz in used for hz in run):
            continue
        used.update(run)
        results.append({"spacing_khz": gap / 1000, "frequencies": [hz / 1e6 for hz in run]})
    return results


def summarize(data):
    """峰值与全段中位数的差值用于比较接收条件，单位 dB。"""
    samples = sorted(data, key=lambda pair: pair[0])
    levels = [db for _, db in samples if db is not None and isfinite(db)]
    missing = {round(mhz * 1e6) for mhz, db in samples if db is None or not isfinite(db)}
    analysis = analyze_scan(samples)
    floor = analysis["baseline"]
    peak = max(levels, default=None)
    return {
        "floor": floor,
        "peak": peak,
        "contrast": peak - floor if levels else None,
        "valid": len(levels),
        "peaks": len(analysis["peaks"]),
        "combs": _find_combs(analysis["peaks"], missing),
    }


def hourly(records):
    """以每轮为一个样本，按波段和采样时的本地小时跨日汇总。"""
    groups = defaultdict(list)
    metrics = ("floor", "contrast", "peaks")
    for record in records:
        if not record.get("valid") or not record.get("band"):
            continue
        if any(record.get(key) is None or not isfinite(record[key]) for key in metrics):
            continue
        try:
            hour = datetime.fromisoformat(record.get("timestamp", "")).hour
        except (TypeError, ValueError):
            continue
        groups[record["band"], hour].append(record)

    results = []
    for (band, hour), rows in groups.items():
        entry = {"band": band, "hour": hour, "count": len(rows)}
        for metric in metrics:
            entry[metric] = median(row[metric] for row in rows)
        results.append(entry)
    # 优先选择对比度高、候选峰多的时段，再比较底噪和采样轮数。
    return sorted(results, key=lambda r: (
        r["band"], -r["contrast"], -r["peaks"], r["floor"], -r["count"], r["hour"]
    ))
