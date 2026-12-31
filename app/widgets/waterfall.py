"""按轮次叠加 CAT 扫频结果，按实际频点间距绘制瀑布图。"""
from collections import deque
import math

import numpy as np
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize, LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from PyQt5.QtCore import pyqtSignal

from .scan_plot import _plot_level, _style_axes, _hint, _show_chart, PANEL, TRACE, AMBER, MUTED


class WaterfallWidget(FigureCanvas):
    """保留同一采样网格最近 60 轮，最上方为最新一轮。"""

    tune_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        figure = Figure(figsize=(6, 3.5), dpi=100, layout="constrained", facecolor=PANEL)
        super().__init__(figure)
        self.setParent(parent)
        self.ax = figure.add_subplot(111)
        _style_axes(self.ax)
        self.ax.set_ylabel("轮次")
        self.ax.ticklabel_format(axis="x", useOffset=False, style="plain")
        self.ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=6))
        self._hints = []
        # 固定同一套颜色映射，便于比较不同轮次；超出范围时使用两端颜色。
        colors = LinearSegmentedColormap.from_list("Receive",
                ["#1b2a44", "#254e86", "#15849b", TRACE, "#f4df8b", AMBER])
        self._scale = ScalarMappable(norm=Normalize(-54, 12), cmap=colors)
        bar = figure.colorbar(self._scale, ax=self.ax, extend="both", pad=.025)
        bar.set_label("相对 S9   /   dB", color=MUTED, fontsize=9)
        bar.ax.tick_params(colors=MUTED, length=0, labelsize=8)
        bar.outline.set_visible(False)
        self._rows = deque(maxlen=60)
        self._mesh = None
        self.mpl_connect("button_press_event", self._on_click)
        self.clear()

    def clear(self):
        """清除所有历史和轮次，保留色标。"""
        self._rows.clear()
        self._round = 0
        self._grid = ()
        if self._mesh is not None:
            self._mesh.remove()
            self._mesh = None
        self.ax.set_xlim(0, 1)
        self.ax.set_ylim(0.5, 1.5)
        self.ax.set_title("", loc="left")
        self.ax.grid(True)
        if not self._hints:
            self._hints = _hint(self.ax, "等待首轮扫描", "开启循环扫频可连续观察信号变化")
        self.draw_idle()

    def add_scan(self, data):
        """按 Hz 对齐频率，重复点采用最后一次采样，缺失值留空。"""
        samples = {round(f * 1e6): _plot_level(db) for f, db in data if math.isfinite(f)}
        if not samples:
            return
        grid = tuple(sorted(samples))
        if grid != self._grid:
            self.clear()
            self._grid = grid
            # 非均匀采样以相邻中心的中点为边界，单点时暂用 1 kHz 宽度。
            mhz = np.asarray(grid) / 1e6
            half_steps = np.diff(mhz) / 2 if len(grid) > 1 else np.array([0.0005])
            self._edges = np.r_[mhz[0] - half_steps[0], mhz[:-1] + half_steps,
                                mhz[-1] + half_steps[-1]]
            self.ax.set_xlim(self._edges[0], self._edges[-1])

        _show_chart(self.ax, self._hints)
        self.ax.grid(False)
        self._rows.append([samples[f] for f in grid])
        self._round += 1
        self._first = self._round - len(self._rows) + 1
        if self._mesh is not None:
            self._mesh.remove()
        boundaries = np.arange(self._first, self._round + 2) - 0.5
        self._mesh = self.ax.pcolormesh(self._edges, boundaries, np.asarray(self._rows),
                                        cmap=self._scale.cmap, norm=self._scale.norm)
        self.ax.set_ylim(boundaries[0], boundaries[-1])
        self.ax.set_title(f"扫频瀑布图    ·    第 {self._first}–{self._round} 轮",
                          loc="left", pad=10, color="#dae9f6", fontsize=10)
        self.draw_idle()

    def _on_click(self, event):
        """按绘制时的格子边界定位，跳过缺失值和色标。"""
        if not event.dblclick or event.button != 1 or event.inaxes != self.ax:
            return
        if not self._rows or event.xdata is None or event.ydata is None:
            return
        col = np.searchsorted(self._edges, event.xdata, side="right") - 1
        row = math.floor(event.ydata + 0.5) - self._first
        if 0 <= row < len(self._rows) and 0 <= col < len(self._grid):
            if math.isfinite(self._rows[row][col]):
                self.tune_requested.emit(self._grid[col])
