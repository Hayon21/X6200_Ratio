"""扫频图表，逐点更新强度，结束后显示判定阈值和候选峰。"""
import math

import matplotlib
import numpy as np
from matplotlib.image import BboxImage
from matplotlib.path import Path
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PyQt5.QtCore import pyqtSignal

# 在 Windows 上优先使用中文字体。
matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False

PANEL = "#111b29"
TRACE = "#45dfca"
AMBER = "#ffc062"
MUTED = "#a0b4ca"


def _style_axes(ax):
    """统一频谱与瀑布图的标尺、栅格及文字。"""
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=MUTED, length=0, pad=7, labelsize=8)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for axis in (ax.xaxis, ax.yaxis):
        axis.label.set_color(MUTED)
        axis.label.set_size(9)
    ax.set_axisbelow(True)
    ax.grid(True, color="#34465b", linewidth=.55, alpha=.58)
    ax.ticklabel_format(axis="x", useOffset=False, style="plain")
    ax.set_xlabel("频率   /   MHz")


def _hint(ax, title, subtitle):
    """等待采样时隐藏数值刻度，保留背景网格。"""
    ax.tick_params(labelbottom=False, labelleft=False)
    ax.xaxis.label.set_visible(False)
    ax.yaxis.label.set_visible(False)
    return [
        ax.text(.5, y, text, color=color, ha="center", va="center",
                transform=ax.transAxes, fontsize=size,
                bbox=dict(facecolor=PANEL, edgecolor="none", pad=5))
        for y, text, size, color in ((.57, title, 13, "#dbeaf8"), (.42, subtitle, 9, MUTED))
    ]


def _show_chart(ax, hints):
    """恢复实时刻度，数据区内不保留引导文字。"""
    while hints:
        hints.pop().remove()
    ax.tick_params(labelbottom=True, labelleft=True)
    ax.xaxis.label.set_visible(True)
    ax.yaxis.label.set_visible(True)


def _plot_level(value):
    """无效读数在曲线上留空，不参与坐标轴缩放。"""
    return value if value is not None and math.isfinite(value) else math.nan


class ScanPlotWidget(FigureCanvas):
    """双击图内有效采样位置发出调谐请求，频率单位为 Hz。"""

    tune_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        self.fig = Figure(figsize=(6, 3.5), dpi=100, facecolor=PANEL, layout="constrained")
        super().__init__(self.fig)
        self.setParent(parent)
        self.ax = self.fig.add_subplot(111)
        self._reference = []
        self._reference_label = ""
        self.mpl_connect("button_press_event", self._on_click)
        self.clear()

    def _on_click(self, event):
        """吸附到最近的采样点，忽略空白图和无效读数。"""
        if not event.dblclick or event.button != 1 or event.inaxes != self.ax:
            return
        if self._fmhz and event.xdata is not None:
            idx = min(range(len(self._fmhz)), key=lambda i: abs(self._fmhz[i] - event.xdata))
            # 参考线可能延伸到本轮频段外，超出采样范围时只容许端点附近的点击。
            if not min(self._fmhz) <= event.xdata <= max(self._fmhz):
                tolerance = 6 * (self.ax.get_xlim()[1] - self.ax.get_xlim()[0]) / self.ax.bbox.width
                if abs(self._fmhz[idx] - event.xdata) > tolerance:
                    return
            if math.isfinite(self._levels[idx]):
                self.tune_requested.emit(round(self._fmhz[idx] * 1e6))

    def clear(self):
        """每轮仅重建一次坐标轴，扫描时复用曲线。"""
        self._fmhz = []
        self._levels = []
        self.ax.clear()
        _style_axes(self.ax)
        self.ax.set_ylabel("相对 S9   /   dB")
        self.ax.margins(x=.015, y=.14)
        self._hints = _hint(self.ax, "等待扫频", "连接电台开始扫描，或载入历史 CSV")
        # 渐变跟随绘图窗口缩放，由有效数据段裁剪，不干预坐标轴自动缩放。
        self._shade = BboxImage(self.ax.bbox, zorder=1, interpolation="bilinear")
        rgba = np.empty((256, 1, 4))
        rgba[:, :, :3] = matplotlib.colors.to_rgb(TRACE)
        rgba[:, 0, 3] = np.linspace(.34, .015, 256)
        self._shade.set_data(rgba)
        self._shade.set_visible(False)
        self.ax.add_artist(self._shade)
        self._line, = self.ax.plot([], [], ".-", color=TRACE, linewidth=1.45, markersize=3,
                                   label="当前扫频")
        self._ref_line, = self.ax.plot([], [], ".--", color="#ad9fff", linewidth=1,
                                       markersize=3, zorder=1.8)
        self._draw_reference()
        self.draw_idle()

    def set_reference(self, data, label=""):
        """保存参考曲线副本，避免下一轮扫描清空或修改原始数据。"""
        self._reference = list(data)
        self._reference_label = label
        self._draw_reference()
        self.draw_idle()

    def _draw_reference(self):
        """以各自的实际频率叠加两条曲线，无需对齐采样网格。"""
        self._ref_line.set_data([f for f, _ in self._reference],
                                [_plot_level(db) for _, db in self._reference])
        if self._reference:
            self._ref_line.set_label(f"参考 {self._reference_label}".strip())
            self.ax.legend(handles=[self._line, self._ref_line], fontsize=8, loc="upper left",
                           facecolor=PANEL, edgecolor="#314359", labelcolor="#dceaf8")
        elif self.ax.get_legend() is not None:
            self.ax.get_legend().remove()
        self.ax.relim()
        self.ax.autoscale_view()
        if self._reference or self._fmhz:
            _show_chart(self.ax, self._hints)
        elif not self._hints:
            self._hints = _hint(self.ax, "等待扫频", "连接电台开始扫描，或载入历史 CSV")
        self._fill()

    def _fill(self):
        """每段有效曲线独立闭合到图底，避免跨越缺测值填色。"""
        valid = np.isfinite(self._levels)
        edges = np.flatnonzero(np.diff(np.r_[False, valid, False]))
        regions = []
        bottom = self.ax.get_ylim()[0]
        for start, end in edges.reshape(-1, 2):
            if end - start < 2:
                continue
            pts = [(self._fmhz[start], bottom)]
            pts.extend(zip(self._fmhz[start:end], self._levels[start:end]))
            pts.extend([(self._fmhz[end-1], bottom), pts[0]])
            regions.append(Path(pts, closed=True))
        self._shade.set_visible(bool(regions))
        if regions:
            self._shade.set_clip_path(Path.make_compound_path(*regions), self.ax.transData)

    def _refresh(self, title):
        """重算信号曲线和阈值的可见范围。"""
        self._line.set_data(self._fmhz, self._levels)
        self.ax.relim()
        self.ax.autoscale_view()
        if self._fmhz:
            _show_chart(self.ax, self._hints)
        self._fill()
        self.ax.set_title(f"{title}    ·    {len(self._fmhz)} 点", color="#dae9f6",
                          fontsize=10, loc="left", pad=10)
        self.draw_idle()

    def add_point(self, mhz, db):
        """追加一个采样点。"""
        self.add_points([(mhz, db)], "扫频")

    def add_points(self, points, title):
        """回放时批量追加，避免每一帧都重建坐标轴和参考图例。"""
        for mhz, db in points:
            self._fmhz.append(mhz)
            self._levels.append(_plot_level(db))
        self._refresh(title)

    def plot_scan(self, data, title, threshold_db=None, peaks=None):
        """支持固定阈值、逐点阈值和共享分析模块返回的候选峰列表。"""
        self.clear()
        self._fmhz = [mhz for mhz, _ in data]
        self._levels = [_plot_level(db) for _, db in data]
        if threshold_db is not None and self._fmhz:
            if isinstance(threshold_db, (int, float)):
                self.ax.axhline(threshold_db, color="#7797bc", linestyle="--", linewidth=1)
            else:
                thresholds = [_plot_level(db) for db in threshold_db]
                self.ax.plot(self._fmhz, thresholds, color="#7797bc", linestyle="--", linewidth=1)
            self.ax.set_title("虚线  ·  判定门限", loc="right", color=MUTED, fontsize=8)

        # 原有调用未提供候选列表时仍标出最大值，传入空列表则表示未发现候选峰。
        if peaks is None:
            valid = [(f, db) for f, db in zip(self._fmhz, self._levels) if math.isfinite(db)]
            peaks = [max(valid, key=lambda pair: pair[1])] if valid else []
        if peaks:
            freqs, levels = zip(*peaks)
            self.ax.plot(freqs, levels, "o", color=AMBER, markeredgecolor=PANEL, markersize=7)
            mhz, db = max(peaks, key=lambda pair: pair[1])
            align = "right" if mhz > (self._fmhz[0] + self._fmhz[-1]) / 2 else "left"
            self.ax.annotate(f"{mhz:.3f} MHz  {db:+g} dB", (mhz, db), ha=align,
                             textcoords="offset points", xytext=(0, -16),
                             fontsize=8, color=AMBER,
                             bbox=dict(boxstyle="round,pad=.35", fc="#302a24", ec="#87633b"))
        self._refresh(title)
