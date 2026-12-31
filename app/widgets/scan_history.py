"""当前收听频率的实时趋势和精确到 Hz 的干扰名单。"""
import json
from collections import deque
from math import isfinite
from pathlib import Path
from time import monotonic

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt5.QtCore import QSaveFile, QIODevice, pyqtSignal
from PyQt5.QtWidgets import (
    QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QVBoxLayout, QWidget,
)

from ..config import ROOT
from ..console_theme import style_axes


class ScanHistory(QWidget):
    """随调谐切换频率，保留最近 300 次轮询，不混入扫频数据。"""

    blocked_changed = pyqtSignal()

    def __init__(self, parent=None, path=None):
        super().__init__(parent)
        self.path = Path(path) if path is not None else ROOT / "blocked-frequencies.json"
        self._hz = None
        self._samples = deque(maxlen=300)
        self._blocked = set()
        layout = QVBoxLayout(self)
        self.status = QLabel("等待收听读数 · 调频后自动重置趋势")
        layout.addWidget(self.status)
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(5, 2.4), tight_layout=True))
        self.axes = self.canvas.figure.subplots()
        self.axes.set_xlabel("s")
        self.axes.set_ylabel("dB / S9")
        self.axes.grid(alpha=0.25)
        style_axes(self.axes)
        self.line, = self.axes.plot([], [], ".-", color="#45dfca", linewidth=1.4)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(QLabel("干扰黑名单 · 精确匹配到 1 Hz，原始测量数据仍保留"))
        row = QHBoxLayout()
        layout.addLayout(row)
        self.frequency = QDoubleSpinBox()
        self.frequency.setDecimals(6)
        self.frequency.setRange(0.000001, 999.999999)
        self.frequency.setSingleStep(0.001)
        self.frequency.setSuffix(" MHz")
        self.current = QPushButton("填入当前")
        self.current.setEnabled(False)
        self.current.clicked.connect(lambda: self.frequency.setValue(self._hz / 1e6))
        self.add = QPushButton("加入")
        self.add.clicked.connect(lambda: self._save(self._blocked | {round(self.frequency.value() * 1e6)}))
        self.entries = QComboBox()
        self.remove = QPushButton("移除")
        self.remove.clicked.connect(lambda: self._save(self._blocked - {self.entries.currentData()}))
        for widget in (self.frequency, self.current, self.add, self.entries, self.remove):
            row.addWidget(widget)

        # 文件损坏时禁用写入，避免把原名单覆盖为空。
        try:
            values = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(values, list) or not all(
                    type(hz) is int and 0 < hz < 1_000_000_000 for hz in values):
                raise ValueError("需要整数 Hz 数组")
            self._blocked = set(values)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            self.add.setEnabled(False)
            warning = QLabel(f"未加载黑名单，请检查 {self.path} 并重启。{exc}")
            warning.setWordWrap(True)
            layout.addWidget(warning)
        self._refresh()

    def _refresh(self):
        self.entries.clear()
        for hz in sorted(self._blocked):
            self.entries.addItem(f"{hz / 1e6:.6f} MHz", hz)
        self.remove.setEnabled(bool(self._blocked))

    def _save(self, values):
        """原子替换成功后再同步内存及告警筛选。"""
        if values == self._blocked or not self.add.isEnabled():
            return
        out = QSaveFile(str(self.path))
        payload = json.dumps(sorted(values)).encode("utf-8")
        if not out.open(QIODevice.WriteOnly) or out.write(payload) != len(payload) or not out.commit():
            QMessageBox.warning(self, "黑名单未保存", out.errorString())
            return
        self._blocked = values
        self._refresh()
        self.blocked_changed.emit()

    def blocked_snapshot(self):
        """后台搜台只读本轮开始时的名单，避免跨线程读取控件。"""
        return frozenset(self._blocked)

    def is_blocked(self, mhz):
        """统一按整数 Hz 匹配，避免浮点误差。"""
        return round(mhz * 1e6) in self._blocked

    def add_reading(self, hz, db):
        """使用单调时钟记录真实间隔，缺失值和长时间停采处断线。"""
        if not hz or hz <= 0:
            return
        if hz != self._hz:
            self._samples.clear()
            self._hz = hz
            self.current.setEnabled(True)
        value = db if db is not None and isfinite(db) else float("nan")
        self._samples.append((monotonic(), value))
        if self.isVisible():
            self._draw()

    def showEvent(self, event):
        super().showEvent(event)
        if self._samples:
            self._draw()

    def _draw(self):
        # 横轴向过去回溯，最右端为最近一次读取。
        end = self._samples[-1][0]
        x, y = [], []
        for timestamp, value in self._samples:
            if x and timestamp - end - x[-1] > 5:
                x.append(timestamp - end)
                y.append(float("nan"))
            x.append(timestamp - end)
            y.append(value)
        valid = [v for v in y if isfinite(v)]
        latest = f"{y[-1]:+g} dB" if isfinite(y[-1]) else "--"
        self.status.setText(f"{self._hz / 1e6:.6f} MHz · 最近读数 {latest} · "
                            f"有效 {len(valid)}/{len(self._samples)} · 0 秒为最新采样")
        self.line.set_data(x, y)
        self.axes.set_xlim(min(-10, x[0]), 0)
        if valid:
            self.axes.set_ylim(min(valid) - 2, max(valid) + 2)
        self.canvas.draw_idle()
