"""两个 Bash 入口共用的命令行扫频与报告生成。"""
import argparse
import csv
from datetime import datetime
from pathlib import Path
from threading import Event

from .rigctl import RigctlClient, RigctlError
from .scan_analysis import MARGIN_DB, analyze_scan, iter_scan


def render_report(data, csv_path, timestamp, step_khz):
    """报告分别列出最强读数和达到判据的候选峰，便于复核。"""
    result = analyze_scan(data)
    valid = [(mhz, db) for mhz, db in data if db is not None]
    lines = [
        "=== X6200 波段扫频报告 ===",
        f"时间: {timestamp}",
        f"实际采样范围: {data[0][0]:g}–{data[-1][0]:g} MHz",
        f"步进: {step_khz} kHz | 有效点: {len(valid)}/{len(data)}",
        f"原始数据: {csv_path.name} (频率 kHz, 相对 S9 的 dB)",
    ]
    if valid:
        mhz, db = max(valid, key=lambda point: point[1])
        lines.extend([
            f"全段中位数: {result['baseline']:+g} dB",
            f"最强读数: {mhz:g} MHz ({db:+g} dB)",
            f"候选峰: 高于局部底噪至少 {MARGIN_DB} dB，连续频点合并",
        ])
        for mhz, db in result["peaks"]:
            lines.append(f"  {mhz:g} MHz ({db:+g} dB)")
        if not result["peaks"]:
            lines.append("  无达到阈值的候选峰")
    else:
        lines.append("强度读取全部失败，无法判断信号")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="X6200 波段扫频")
    parser.add_argument("preset", choices=("band", "fm"))
    parser.add_argument("start", type=int, nargs="?")
    parser.add_argument("end", type=int, nargs="?")
    parser.add_argument("step", type=int, nargs="?", help="步进 kHz")
    args = parser.parse_args()
    fm = args.preset == "fm"
    defaults = (88, 108, 100) if fm else (14000, 14350, 5)
    start, end, step = [
        default if value is None else value
        for value, default in zip((args.start, args.end, args.step), defaults)
    ]
    if start <= 0 or end < start or step <= 0 or (fm and not 88 <= start <= end <= 108):
        parser.error("请检查起止频率和步进，广播频段限 88–108 MHz")
    scale = 1_000_000 if fm else 1_000
    now = datetime.now()
    try:
        with RigctlClient(connect_now=False) as client:
            data = list(iter_scan(client, start * scale, end * scale, step * 1000,
                                  0.3 if fm else 0.5, Event()))
    except KeyboardInterrupt:
        parser.exit(130, "扫频已取消\n")
    except (RigctlError, OSError, ValueError) as error:
        parser.exit(1, f"扫频或恢复失败，请检查电台状态。{error}\n")

    # 已有记录保留原名，重复扫描时给新文件加时间戳。
    name = f"scan_{'fm_' if fm else ''}{start}-{end}"
    if Path(name + ".csv").exists() or Path(name + "_report.txt").exists():
        name += now.strftime("_%Y%m%d_%H%M%S_%f")
    csv_path = Path(name + ".csv")
    with csv_path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        for mhz, db in data:
            writer.writerow([round(mhz * 1000), "N/A" if db is None else f"{db:g}"])
    report = render_report(data, csv_path, now.strftime("%Y-%m-%d %H:%M"), step)
    with Path(name + "_report.txt").open("x", encoding="utf-8") as stream:
        stream.write(report)
    print(report, end="")
    if not any(db is not None for _, db in data):
        parser.exit(1)


if __name__ == "__main__":
    main()
