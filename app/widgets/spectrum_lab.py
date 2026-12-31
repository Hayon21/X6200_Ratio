"""基于重复 CAT 扫频的统计分析，缺测点不计入占用率。"""
import csv
from collections import deque

import numpy as np
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox,
                             QSpinBox, QPushButton, QFileDialog, QMessageBox)

from ..console_theme import style_axes
from .scan_review import read_scan_csv


class SpectrumLab(QWidget):
    """同一频率网格保留最近 100 轮，网格变化时重置。"""
    tune_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = deque(maxlen=100)
        self.grid = ()
        self.markers = []
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.lines = []
        for name in ("最大", "最小", "平均", "追峰"):
            box = QCheckBox(name)
            box.setChecked(True)
            box.toggled.connect(self.draw)
            self.lines.append(box)
            bar.addWidget(box)
        bar.addWidget(QLabel("占用门限"))
        self.limit = QSpinBox()
        self.limit.setRange(-54, 60)
        self.limit.setSuffix(" dB")
        self.limit.setValue(-18)
        self.limit.valueChanged.connect(self.draw)
        bar.addWidget(self.limit)
        bar.addStretch()
        for title, action in (("叠加 CSV", self.load), ("截图", self.capture),
                              ("导出", self.export), ("清空", self.reset)):
            btn = QPushButton(title)
            btn.clicked.connect(action)
            bar.addWidget(btn)
        self.info = QLabel()
        layout.addWidget(self.info)
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(6, 3), tight_layout=True))
        self.ax, self.occ = self.canvas.figure.subplots(2, sharex=True,
                                                     gridspec_kw={"height_ratios": [3, 1]})
        self.canvas.mpl_connect("button_press_event", self.click)
        layout.addWidget(self.canvas, 1)
        self.footer = QLabel()
        layout.addWidget(self.footer)
        self.draw()

    def reset(self):
        self.rows.clear()
        self.grid = ()
        self.markers.clear()
        self.draw()

    def add_scan(self, data):
        """按整数 Hz 对齐历史记录，避免浮点误差。"""
        if not data:
            return
        grid = tuple(round(f * 1e6) for f, _ in data)
        if grid != self.grid:
            self.rows.clear()
            self.markers.clear()
            self.grid = grid
        values = np.asarray([v for _, v in data], dtype=float)
        values[~np.isfinite(values)] = np.nan
        self.rows.append(values)
        self.draw()

    def stats(self):
        """逐点统计有效次数，以有效次数为占用率分母。"""
        a = np.stack(self.rows)
        n = np.isfinite(a).sum(axis=0)
        denom = np.where(n, n, np.nan)
        return (a[-1], np.fmax.reduce(a), np.fmin.reduce(a), np.nansum(a, axis=0)/denom,
                100 * (a >= self.limit.value()).sum(axis=0)/denom, n)

    def draw(self):
        for ax in (self.ax, self.occ):
            ax.clear()
            style_axes(ax)
            ax.grid(alpha=.15)
            ax.tick_params(labelsize=8)
            ax.ticklabel_format(useOffset=False, style="plain")
        self.ax.set_ylabel("dB / S9")
        self.occ.set_ylabel("%")
        self.occ.set_ylim(-4, 104)
        self.occ.set_xlabel("MHz")
        self.footer.setText("单击设 A / B 标记 · 右击清除 · 双击回听 · 网格变化时重置统计")
        self.info.setText("等待完整扫频或导入 CSV · 占用率为达到门限的有效样本比例")
        if self.rows:
            x = np.array(self.grid)/1e6
            cur, high, low, avg, occ, _ = self.stats()
            for box, y, color in zip(self.lines, (high, low, avg), ("#ffba62", "#709bdd", "#bc96ff")):
                if box.isChecked():
                    self.ax.plot(x, y, color=color, lw=1, label=box.text())
            self.ax.plot(x, cur, ".-", ms=3, color="#45dfca", label="本轮")
            self.ax.axhline(self.limit.value(), color="#a8bcd2", ls=":", lw=1)
            self.ax.legend(ncol=4, prop={"family": "Microsoft YaHei", "size": 8},
                           facecolor="#111b29", labelcolor="#dbe6f5")
            self.occ.plot(x, occ, ".-", ms=3, color="#45dfca")
            self.occ.fill_between(x, 0, occ, color="#45dfca", alpha=.18)
            msg = f"最近 {len(self.rows)} 轮 / 100 · 每轮 {len(x)} 点"
            if self.lines[-1].isChecked() and np.isfinite(cur).any():
                i = np.nanargmax(cur)
                self.ax.scatter(x[i], cur[i], color="#ffba62", zorder=5)
                msg += f"   本轮峰值 {x[i]:.6f} MHz  {cur[i]:+g} dB"
                if len(self.rows)>1 and np.isfinite(self.rows[-2]).any():
                    msg += f"   较上轮 {(x[i]-x[np.nanargmax(self.rows[-2])])*1000:+g} kHz"
            self.info.setText(msg)
            labels = []
            for i, name, color in zip(self.markers, "AB", ("#ffba62", "#bc96ff")):
                for ax in (self.ax, self.occ):
                    ax.axvline(x[i], color=color, ls="--")
                labels.append(f"{name} {x[i]:.6f} MHz " + (f"{cur[i]:+g} dB" if np.isfinite(cur[i]) else "缺测"))
            if len(labels)==2:
                a, b = self.markers
                labels.append(f"B−A {(self.grid[b]-self.grid[a])/1000:+g} kHz")
            if labels:
                self.footer.setText("    ·    ".join(labels))
        self.canvas.draw_idle()

    def click(self, event):
        if not self.grid or event.inaxes not in (self.ax, self.occ) or event.xdata is None:
            return
        i = int(np.argmin(abs(np.array(self.grid)-event.xdata*1e6)))
        if event.button == 3:
            self.markers.clear()
        elif event.button == 1 and event.dblclick:
            if np.isfinite(self.rows[-1][i]):
                self.tune_requested.emit(self.grid[i])
            return
        elif event.button == 1:
            self.markers = [i] if len(self.markers)==2 else self.markers+[i]
        self.draw()

    def load(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "叠加同一网格的扫描", "", "CSV (*.csv)")
        try:
            for path in paths:
                self.add_scan(read_scan_csv(path))
        except (OSError, ValueError, csv.Error) as exc:
            QMessageBox.warning(self, "读取失败", str(exc))

    def capture(self):
        path, _ = QFileDialog.getSaveFileName(self, "截图", "spectrum.png", "PNG (*.png)")
        if path and not self.grab().save(path, "PNG"):
            QMessageBox.warning(self, "保存失败", path)

    def export(self):
        if not self.rows:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出统计", "spectrum.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(["Hz", "current_dB", "max_dB", "min_dB", "mean_dB",
                                 "occupancy_pct", "valid", "threshold_dB", "rounds"])
                for row in zip(self.grid, *self.stats()):
                    writer.writerow([v if np.isfinite(v) else "" for v in row]+[self.limit.value(), len(self.rows)])
        except OSError as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
