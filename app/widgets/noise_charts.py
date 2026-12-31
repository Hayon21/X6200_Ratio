"""按实测条件分组，查看底噪、天线方向和历史收听时段。"""
from collections import defaultdict
from datetime import datetime, timedelta
from math import isfinite
from statistics import median

from matplotlib import dates
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from ..console_theme import style_axes
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QSizePolicy,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..noise_analysis import hourly


def _condition(record):
    """旋转角度单独分组，保留其余影响可比性的采样参数。"""
    fields = ("band", "antenna", "usb", "power", "mode", "width",
              "start_hz", "end_hz", "step_hz", "settle_s")
    return tuple(record.get(field) for field in fields)


def _description(key):
    band, antenna, usb, power, mode, width, start, end, step, settle = key
    usb_text = {True: "USB 已接", False: "USB 未接"}.get(usb, "USB 未知")
    span = f"{start/1e6:.6f}–{end/1e6:.6f} MHz" if start and end else "范围未知"
    if start and start == end:
        span = f"{start/1e6:.6f} MHz"
    resolution = f"{step/1000:g} kHz" if step else ("单频" if start == end else "非均匀步进")
    dwell = f"{settle:g} s" if settle else "停留未知"
    filt = f"{width:g} Hz" if width else "带宽未知"
    return " · ".join((band, antenna or "天线未知", usb_text, power or "供电未知",
                       mode or "模式未知", filt, span, resolution, dwell))


def _angle_text(angle):
    return "角度未记录" if angle is None else f"{angle:g}°"


class NoiseCharts(QWidget):
    """趋势和小时统计固定角度，角度对比仅改变方位。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.view = QComboBox()
        self.view.addItems(["24 小时底噪", "角度与接收效果", "各波段推荐时段", "分小时明细"])
        self.condition = QComboBox()
        self.condition.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.angle = QComboBox()
        bar.addWidget(self.view)
        bar.addWidget(self.condition, 1)
        bar.addWidget(self.angle)
        self.info = QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.chart = FigureCanvasQTAgg(Figure(figsize=(7, 3), layout="constrained"))
        self.ax = self.chart.figure.add_subplot(111)
        layout.addWidget(self.chart, 1)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["波段及条件", "本地小时", "样本数", "底噪 (dB)", "峰值差 (dB)", "候选峰数"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        layout.addWidget(self.table, 1)
        self.view.currentIndexChanged.connect(self._refresh)
        self.condition.currentIndexChanged.connect(self._choose_angles)
        self.angle.currentIndexChanged.connect(self._refresh)
        self.set_records([])

    def set_records(self, records):
        """按时间倒序建立筛选项，采集刷新时保留当前选择。"""
        previous = self.condition.currentData()
        self.groups = defaultdict(lambda: defaultdict(list))
        for row in sorted(records, key=lambda r: r.get("timestamp") or "", reverse=True):
            if not row.get("band") or not row.get("valid"):
                continue
            try:
                stamp = datetime.fromisoformat(row["timestamp"])
                if not isfinite(row["floor"]):
                    continue
                angle = row.get("angle")
                if angle is not None and not isfinite(angle):
                    angle = None
            except (KeyError, TypeError, ValueError):
                continue
            self.groups[_condition(row)][angle].append((stamp, row))
        self.condition.blockSignals(True)
        self.condition.clear()
        for key in self.groups:
            self.condition.addItem(_description(key), key)
            if previous == key:
                self.condition.setCurrentIndex(self.condition.count() - 1)
        self.condition.blockSignals(False)
        self._choose_angles()

    def _choose_angles(self):
        old = self.angle.currentData()
        self.angle.blockSignals(True)
        self.angle.clear()
        self.condition.setToolTip(self.condition.currentText())
        for angle in self.groups.get(self.condition.currentData(), {}):
            self.angle.addItem(_angle_text(angle), angle)
            if old == angle:
                self.angle.setCurrentIndex(self.angle.count() - 1)
        self.angle.blockSignals(False)
        self._refresh()

    def _refresh(self):
        view = self.view.currentIndex()
        key = self.condition.currentData()
        angle = self.angle.currentData()
        groups = self.groups.get(key, {})
        self.condition.setVisible(view != 2)
        self.angle.setVisible(view in (0, 3))
        self.table.setVisible(view >= 2)
        self.chart.setVisible(view < 2)
        if view >= 2:
            self._hours(view == 2, key, angle)
            return
        self.ax.clear()
        style_axes(self.ax)
        self.ax.grid(True, alpha=0.25)
        if view == 0:
            self._trend(groups.get(angle, []))
        else:
            self._directions(groups)
        self.chart.draw_idle()

    def _trend(self, series):
        """按所选条件最后一次采样回看 24 小时，保留真实时间间隔。"""
        if not series:
            self.info.setText("暂无有效底噪记录")
            return
        end = series[0][0]
        start = end - timedelta(hours=24)
        points = [(t, r["floor"]) for t, r in reversed(series) if t >= start]
        self.info.setText(f"{start:%m-%d %H:%M} 至 {end:%m-%d %H:%M}（本地）"
                          f" · {len(points)} 次采样 · 中位数 {median(y for _, y in points):+.1f} dB")
        self.ax.plot(*zip(*points), ".-", color="#45dfca", linewidth=1)
        self.ax.set_xlim(start, end)
        self.ax.xaxis.set_major_locator(dates.HourLocator(interval=3))
        self.ax.xaxis.set_major_formatter(dates.DateFormatter("%H:%M"))
        # 单频只能反映该频点强度，不能推断整段底噪。
        label = "单点强度" if series[0][1]["start_hz"] == series[0][1]["end_hz"] else "底噪"
        self.ax.set_ylabel(f"{label}相对 S9 (dB)")

    def _directions(self, groups):
        """按角度取中位数，避免一次强脉冲主导比较结果。"""
        angles = sorted(a for a in groups if a is not None)
        if not angles:
            self.info.setText("请记录天线角度后再比较，未记录的角度不会计入 0°")
            return
        for field, label, color in (("floor", "底噪", "#45dfca"), ("peak", "最强读数", "#ffba62")):
            values = []
            for a in angles:
                samples = [r[field] for _, r in groups[a]
                           if r.get(field) is not None and isfinite(r[field])]
                values.append(median(samples) if samples else float("nan"))
            self.ax.plot(angles, values, "o-", label=label, color=color, linewidth=1)
        self.ax.legend()
        self.ax.set_xlabel("天线角度 (°)")
        self.ax.set_ylabel("中位数相对 S9 (dB)")
        counts = [len(groups[a]) for a in angles]
        self.info.setText(f"{len(angles)} 个角度 · 共 {sum(counts)} 次 · 每个角度 "
                          f"{min(counts)}–{max(counts)} 次 · 全部历史记录，最强读数可能来自不同频点")

    def _hours(self, overview, selected, direction):
        """总览按相同采样条件分别排名，只有一个小时的数据时提示待比较。"""
        self.table.setRowCount(0)
        for key, groups in self.groups.items():
            for angle, series in groups.items():
                if not overview and (key != selected or angle != direction):
                    continue
                ranks = hourly([r for _, r in series if r["valid"] >= 2])
                for row in ranks[:1] if overview else ranks:
                    pos = self.table.rowCount()
                    self.table.insertRow(pos)
                    name = f"{_description(key)} · {_angle_text(angle)}"
                    hour = f"{row['hour']:02d} 时"
                    if len(ranks) == 1:
                        hour += "（仅此时段）"
                    values = [name, hour, str(row["count"]), f"{row['floor']:+g}",
                              f"{row['contrast']:g}", f"{row['peaks']:g}"]
                    for col, text in enumerate(values):
                        item = QTableWidgetItem(text)
                        item.setToolTip(name)
                        if col:
                            item.setTextAlignment(Qt.AlignCenter)
                        self.table.setItem(pos, col, item)
        self.info.setText("同条件跨日取中位数，优先峰值高出底噪多、候选峰多、底噪低的小时。"
                          "单一时段仅供参考。" if self.table.rowCount() else "时段统计需要每轮至少两个有效频点")
