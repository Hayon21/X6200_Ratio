"""频率调谐控件：等宽数字显示 + QDial 旋钮 + 步进下拉 + 直接输入。

发出 tune_requested(hz) 信号请求电台调谐；外部通过 set_frequency() 更新显示。
"""
from PyQt5.QtCore import Qt, pyqtSignal, QPointF
from PyQt5.QtGui import QColor, QPainter, QPen, QLinearGradient, QConicalGradient, QFont
from PyQt5.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout,
                             QDial, QComboBox, QPushButton, QLineEdit, QLabel)


class TuningDial(QDial):
    """保留原生键盘、滚轮和鼠标操作，绘制金属表圈和相对位置刻度。"""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(42, 42)
        accent = QColor("#45dfca" if self.isEnabled() else "#8097ad")
        for i in range(40):
            major = i % 5 == 0
            p.setPen(QPen(accent if i == 0 else QColor("#62798f" if major else "#35475e"), 1.6 if major else 1))
            p.drawLine(0, -40, 0, -35 if major else -38)
            p.rotate(9)
        rim = QConicalGradient(0, 0, 35)
        for i, shade in enumerate(["#233346", "#a6b8ca", "#273747", "#8195a8", "#233346"]):
            rim.setColorAt(i / 4, QColor(shade))
        p.setBrush(rim)
        p.setPen(QPen(accent if self.hasFocus() else QColor("#080f17"), 1.5))
        p.drawEllipse(QPointF(), 33, 33)
        face = QLinearGradient(0, -29, 0, 29)
        face.setColorAt(0, QColor("#384b62"))
        face.setColorAt(1, QColor("#142030"))
        p.setBrush(face)
        p.setPen(QPen(QColor("#101927"), 2))
        p.drawEllipse(QPointF(), 29, 29)
        p.rotate(self.angle)
        p.setPen(QPen(accent, 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(0, -24, 0, -14)
        p.end()

    angle = 0


class FrequencyDisplay(QLabel):
    """按可用宽度自适应字号，三位 MHz 也显示到 Hz。"""

    def display(self, value):
        self.setText(value)

    def paintEvent(self, event):
        p = QPainter(self)
        font = QFont("Consolas")
        font.setBold(True)
        for size in range(38, 12, -1):
            font.setPixelSize(size)
            p.setFont(font)
            if p.fontMetrics().horizontalAdvance("108.000000") <= self.width():
                break
        p.setPen(QColor("#45dfca" if self.isEnabled() else "#8aa3b8"))
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.text())
        p.end()


class FreqControlWidget(QWidget):
    """频率调谐组合控件。

    Signals:
        tune_requested(int): 请求调谐到指定频率 (Hz)。
    """
    tune_requested = pyqtSignal(int)

    def __init__(self, step_choices_hz, parent=None):
        super().__init__(parent)
        self._freq_hz = 0
        self.step_choices = step_choices_hz

        # ---- LCD 频率显示 ----
        self.lcd = FrequencyDisplay("---.------")
        self.lcd.setFixedHeight(46)

        # ---- 旋钮 + 步进 ----
        self.dial = TuningDial()
        self.dial.setFixedSize(84, 84)
        self.dial.setToolTip("旋转或滚动鼠标滚轮调谐")
        self.dial.setRange(-100, 100)          # 相对旋转，不是绝对位置
        self.dial.setNotchesVisible(True)
        self.dial.setSingleStep(1)
        self.dial.setWrapping(True)
        self.dial.valueChanged.connect(self._on_dial)

        self.step_combo = QComboBox()
        self.step_combo.addItems([self._fmt_step(s) for s in step_choices_hz])
        self.step_combo.setCurrentIndex(5)     # 默认 5 kHz
        self.step_combo.setToolTip("调谐步进")

        # ---- 直接输入 ----
        self.freq_input = QLineEdit()
        self.freq_input.setPlaceholderText("输入 MHz 如 14.200")
        self.freq_input.returnPressed.connect(self._on_enter)
        self.tune_btn = QPushButton("调谐")
        self.tune_btn.clicked.connect(self._on_enter)

        # ---- 布局 ----
        input_row = QHBoxLayout()
        input_row.addWidget(self.freq_input, 1)
        input_row.addWidget(self.tune_btn)

        # 数值与步进共用左栏，旋钮占据右栏两行。
        dial_row = QHBoxLayout()
        dial_row.addWidget(QLabel("步进"))
        dial_row.addWidget(self.step_combo)
        dial_row.addStretch()
        unit = QLabel("MHz")
        unit.setStyleSheet("color:#8faac0; font:bold 15px Consolas")
        dial_row.addWidget(unit)
        readout = QVBoxLayout()
        readout.setSpacing(2)
        readout.addWidget(self.lcd)
        readout.addLayout(dial_row)
        lcd_row = QHBoxLayout()
        lcd_row.addLayout(readout, 1)
        lcd_row.addWidget(self.dial)

        vbox = QVBoxLayout()
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(9)
        vbox.addLayout(lcd_row)
        vbox.addLayout(input_row)
        self.setLayout(vbox)

    # ---------- 工具 ----------
    @staticmethod
    def _fmt_step(hz: int) -> str:
        """格式化步进显示：<1kHz 用 Hz，>=1kHz 用 kHz。"""
        if hz >= 1000:
            return f"{hz // 1000} kHz" if hz % 1000 == 0 else f"{hz/1000:.1f} kHz"
        return f"{hz} Hz"

    def _current_step(self) -> int:
        """当前选择的步进值 (Hz)。"""
        idx = self.step_combo.currentIndex()
        if 0 <= idx < len(self.step_choices):
            return self.step_choices[idx]
        return 5000

    # ---------- 交互 ----------
    def _on_dial(self, value: int):
        """旋钮旋转：value 是相对量，换算成步进并请求调谐，然后归零。"""
        if value == 0:
            return
        step = self._current_step()
        delta = step * value
        self.dial.angle = (self.dial.angle + value * 9) % 360
        self.dial.blockSignals(True)
        self.dial.setValue(0)
        self.dial.blockSignals(False)
        if delta != 0:
            self.tune_requested.emit(self._freq_hz + delta)

    def _on_enter(self):
        """直接输入：解析 MHz 文本，发出调谐请求。"""
        text = self.freq_input.text().strip()
        try:
            mhz = float(text)
            self.tune_requested.emit(round(mhz * 1_000_000))
        except (ValueError, OverflowError):
            self.freq_input.setText("格式错误")
            self.freq_input.selectAll()

    # ---------- 外部更新 ----------
    def set_frequency(self, hz: int):
        """更新显示频率 (Hz)。"""
        self._freq_hz = hz
        if not hz:
            self.lcd.display("---.------")
            return
        mhz = hz / 1_000_000.0
        self.lcd.display(f"{mhz:.6f}")
