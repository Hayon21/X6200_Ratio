"""以 S9 为零点的 Hamlib 信号强度表。"""
import math

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QFont
from PyQt5.QtWidgets import QWidget

from ..config import S_METER_MIN_DB, S_METER_MAX_DB


class SMeterWidget(QWidget):
    """当前强度与手动复位的峰值指针。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_db = None
        self.peak_db = None
        self.setMinimumSize(220, 72)
        self.setMaximumHeight(80)

    def set_level(self, db):
        """读数中断时隐藏指针，避免把缺失值误画为 S0。"""
        self.current_db = db if db is not None and math.isfinite(db) else None
        if self.current_db is None or self.peak_db is None or db > self.peak_db:
            self.peak_db = self.current_db
        self.update()

    def reset_peak(self):
        """将峰值复位到当前读数。"""
        self.peak_db = self.current_db
        self.update()

    @staticmethod
    def _db_to_s(db):
        """S9 以下每档 6 dB，超过 S9 时直接显示超出的分贝值。"""
        if db > 0:
            return f"S9+{db:g}"
        return f"S{max(0, 9 + db / 6):.1f}".rstrip("0").rstrip(".")

    def mouseDoubleClickEvent(self, event):
        """双击表头复位峰值。"""
        self.reset_peak()

    def paintEvent(self, event):
        """左半区按 S 级、右半区按超出 S9 的分贝标注，共用线性量程。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        font = QFont("Consolas")
        font.setBold(True)
        font.setPixelSize(18)
        p.setFont(font)
        accent, peak = QColor("#45dfca"), QColor("#ffba62")
        p.setPen(accent)
        value = self.current_db
        current = "—  dB" if value is None else f"{self._db_to_s(value)}   {value:+g} dB"
        p.drawText(QRectF(0, 0, w, 25), Qt.AlignVCenter | Qt.AlignLeft, current)
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(peak)
        maximum = "—" if self.peak_db is None else f"{self.peak_db:+g}"
        p.drawText(QRectF(0, 0, w, 25), Qt.AlignVCenter | Qt.AlignRight, f"PEAK  {maximum}")
        # 每格 2 dB，零点对应 S9。无信号读数时仅显示暗色底槽。
        span = S_METER_MAX_DB - S_METER_MIN_DB
        pitch = w / (span / 2)
        for i in range(int(span / 2)):
            db = S_METER_MIN_DB + i * 2
            lit = value is not None and db < value
            color = (accent if db < 0 else peak) if lit else QColor("#2b4055" if db < 0 else "#403943")
            p.fillRect(QRectF(i * pitch, 31, pitch - 1.5, 13), color)
        if self.peak_db is not None:
            x = (self.peak_db - S_METER_MIN_DB) / span * w
            p.fillRect(QRectF(max(0, min(w - 2, x - 1)), 28, 2, 19), peak)
        font.setPixelSize(11)
        p.setFont(font)
        for db in (-54, -42, -30, -18, 0, 20, 40, 60):
            x = (db - S_METER_MIN_DB) / span * w
            label = self._db_to_s(db) if db <= 0 else f"+{db}"
            p.setPen(QColor("#a6b9ce" if db <= 0 else "#dbac76"))
            p.drawText(QRectF(max(0, min(w - 22, x - 11)), 48, 22, 18), Qt.AlignCenter, label)
        p.end()
