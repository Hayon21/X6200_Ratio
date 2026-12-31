"""离线按日期汇总扫频记录。示例 python -m app.reception_report --date 2026-12-18"""
import argparse
import csv
import json
import math
import re
from datetime import datetime
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .scan_analysis import MARGIN_DB, analyze_scan


ROOT = Path(__file__).resolve().parents[1]
RECORD = re.compile(r"scan-([a-zA-Z0-9_+-]+)-(\d{8}-\d{6})\.csv")


def read_scan(path):
    """保留缺测点以断开曲线，拒绝会破坏局部窗口的重复频率。"""
    levels = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for i, row in enumerate(csv.reader(stream), 1):
            if not row:
                continue
            try:
                khz, value = row
                hz = float(khz) * 1000
                db = None if value.strip().upper() in ("", "N/A") else float(value)
                if not math.isfinite(hz) or hz <= 0 or hz in levels:
                    raise ValueError
                levels[hz] = db if db is not None and math.isfinite(db) else None
            except ValueError:
                raise ValueError(f"{path.name} 第 {i} 行格式不正确或频率重复") from None
    if not levels:
        raise ValueError(f"{path.name} 没有采样点")
    return [(hz / 1e6, levels[hz]) for hz in sorted(levels)]


def plot_scan(path, data, floors, peaks):
    """两个语言版本共用单位标注，右图统计局部底噪而非原始强度。"""
    fig = Figure(figsize=(10, 3.2), tight_layout=True)
    FigureCanvasAgg(fig)
    left, right = fig.subplots(1, 2, gridspec_kw={"width_ratios": [3, 1]})
    freq, levels = zip(*data)
    left.plot(freq, levels, ".-", color="#1266a5", lw=1, ms=4)
    left.plot(freq, floors, "--", color="#13805e", lw=1.5)
    if peaks:
        left.scatter(*zip(*peaks), color="#c54216", s=24, zorder=4)
    left.set(xlabel="MHz", ylabel="dB (S9)")
    left.ticklabel_format(useOffset=False, style="plain")
    valid = [v for v in floors if v is not None]
    if valid:
        right.hist(valid, bins="auto", color="#13805e", rwidth=.9, orientation="horizontal")
    right.set(xlabel="n", ylabel="dB (S9)")
    for ax in (left, right):
        ax.grid(axis="y", alpha=.2)
        ax.set_axisbelow(True)
    fig.savefig(path, dpi=140)
    fig.clear()


def report(day, records, output):
    """按扫描分别排名，避免直接比较不同模式或天线条件下的强度。"""
    output.mkdir(parents=True, exist_ok=True)
    zh = [f"# X6200 接收日报 · {day}", "",
          f"共 {len(records)} 次扫描。单位为相对 S9 的 dB。全段中位数用于估算底噪。"
          f"候选峰需高出局部中位数至少 {MARGIN_DB} dB，连续达标点合并，尚未听音确认。", "",
          "左图蓝线为实测值，绿虚线为局部底噪，橙点为候选峰。右图为局部底噪分布。"]
    en = [f"# X6200 daily reception report · {day}", "",
          f"{len(records)} scans. Levels are in dB relative to S9. The scan median estimates the noise floor. "
          f"Candidates rise at least {MARGIN_DB} dB above the local median. Adjacent hits are merged. "
          "Audio has not been verified.", "",
          "The left plot shows readings in blue, local floor in dashed green and candidates in orange. "
          "The right plot shows the distribution of local floor estimates."]
    # 仅引用同日已登记的测量条件，不将本次天线信息套用到未来记录。
    conditions = records[0][2].parent / f"conditions-{day}.json"
    if conditions.exists():
        notes = json.loads(conditions.read_text(encoding="utf-8"))
        zh.extend(["", notes["zh"]])
        en.extend(["", notes["en"]])
    for index, (stamp, label, path) in enumerate(records, 1):
        data = read_scan(path)
        stats = analyze_scan(data)
        peaks = stats["peaks"]
        floors = [t - MARGIN_DB if t is not None else None for t in stats["thresholds"]]
        lookup = dict(zip((f for f, _ in data), floors))
        valid = [d for _, d in data if d is not None]
        chart = path.stem + ".png"
        plot_scan(output / chart, data, floors, peaks)
        counts = f"{len(valid)}/{len(data)}"
        base = f"{stats['baseline']:+g}" if valid else "—"
        high = f"{max(valid):+g}" if valid else "—"
        head = f"## {index}. {stamp:%H:%M:%S} · {label} · {data[0][0]:.6f}–{data[-1][0]:.6f} MHz"
        for lines, chinese in ((zh, True), (en, False)):
            lines.extend(["", head, "", f"`{path.name}`", "",
                          (f"有效点 {counts}，中位数 {base} dB，峰值 {high} dB，候选峰 {len(peaks)} 个。"
                           if chinese else
                           f"Valid readings {counts}, median {base} dB, maximum {high} dB, candidates {len(peaks)}."),
                          "", f"![{label} · MHz / dB]({chart})"])
            # 连续触底时无法由仪表数值推断实际噪声和收台能力。
            if valid and max(valid) <= -54:
                lines.extend(["", "**全部触底，无法估计实际底噪或判断是否有台。**" if chinese else
                              "**All readings hit the meter floor. Noise level and station presence are undetermined.**"])
            if peaks:
                lines.extend(["", "| 排名 | MHz | 强度 (dB) | 高出局部底噪 (dB) |" if chinese
                              else "| Rank | MHz | Level (dB) | Above local floor (dB) |",
                              "|---:|---:|---:|---:|"])
                for rank, (f, d) in enumerate(peaks, 1):
                    lines.append(f"| {rank} | {f:.6f} | {d:+g} | {d - lookup[f]:g} |")
    for language, lines in (("zh", zh), ("en", en)):
        file = output / f"reception-{day}.{language}.md"
        file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(file)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", help="YYYY-MM-DD 或 YYYYMMDD，默认按天汇总所有记录")
    parser.add_argument("--input", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    groups = {}
    try:
        selected = datetime.strptime(args.date.replace("-", ""), "%Y%m%d").date() if args.date else None
        for path in args.input.glob("scan-*.csv"):
            match = RECORD.fullmatch(path.name)
            if match:
                stamp = datetime.strptime(match[2], "%Y%m%d-%H%M%S")
                if selected is None or selected == stamp.date():
                    groups.setdefault(stamp.date(), []).append((stamp, match[1], path))
        if not groups:
            parser.error("没有符合日期及文件名的扫频记录")
        for day in sorted(groups):
            report(day, sorted(groups[day]), args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
