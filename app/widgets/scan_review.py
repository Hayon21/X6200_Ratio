"""历史扫频、同频比较与候选峰回听。"""
import csv
import math
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHeaderView, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ..config import MODES
from ..scan_analysis import MARGIN_DB


def read_scan_csv(path):
    """命令行无表头文件为 kHz，看板导出的新旧表头均以 MHz 标频。"""
    samples = {}
    scale = 1000
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        for row in rows:
            if not row or not any(field.strip() for field in row):
                continue
            if not samples and "mhz" in row[0].lower():
                scale = 1_000_000
                continue
            try:
                freq, value = row
                hz = round(float(freq) * scale)
                db = None if value.strip().upper() in ("", "N/A", "NA") else float(value)
                if not 0 < hz <= 136_000_000 or hz in samples:
                    raise ValueError("频率重复或超出接收范围")
                if db is not None and not math.isfinite(db):
                    raise ValueError("强度无效")
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"第 {rows.line_num} 行数据有误，请检查频率和强度。") from exc
            samples[hz] = db
    if not samples:
        raise ValueError("文件中没有采样点。")
    return [(hz / 1e6, samples[hz]) for hz in sorted(samples)]


class ScanReviewWidget(QWidget):
    """共享峰值分析结果，参考记录仅参与同频差值计算。"""
    listen_requested = pyqtSignal(int, str)
    favorite_requested = pyqtSignal(int, str)
    history_loaded = pyqtSignal(list, str)
    reference_changed = pyqtSignal(list, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.peaks = []
        self.reference = {}
        self.busy = False
        self.setMinimumHeight(170)
        self.setMaximumHeight(186)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        layout.addLayout(bar)
        self.count = QLabel("候选峰 0")
        self.count.setObjectName("count")
        # 统计量取自当前图表，离线加载也可查看。
        self.summary = QLabel()
        self.summary.setObjectName("subtitle")
        self.summary.setMinimumWidth(0)
        self.summary.setSizePolicy(self.summary.sizePolicy().Ignored, self.summary.sizePolicy().Fixed)
        self.history = QPushButton("打开历史")
        self.compare = QPushButton("导入对比")
        self.clear = QPushButton("清除对比")
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setToolTip("回听和收藏使用的模式")
        self.listen = QPushButton("回听")
        self.favorite = QPushButton("收藏")
        bar.addWidget(self.count)
        bar.addWidget(self.summary, 1)
        for control in (self.history, self.compare, self.clear, self.mode,
                        self.listen, self.favorite):
            bar.addWidget(control)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["频率 (MHz)", "相对 S9 (dB)", "高出底噪 (dB)", "较参考 (dB)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setToolTip("双击候选峰回听。较参考为当前读数减去参考记录中的同频读数。")
        layout.addWidget(self.table)
        self.history.clicked.connect(lambda: self._open(False))
        self.compare.clicked.connect(lambda: self._open(True))
        self.clear.clicked.connect(lambda: self._set_reference([], ""))
        self.listen.clicked.connect(lambda: self._request(self.listen_requested))
        self.favorite.clicked.connect(lambda: self._request(self.favorite_requested))
        self.table.cellDoubleClicked.connect(
            lambda row, col: self._request(self.listen_requested))
        self.table.itemSelectionChanged.connect(self._update_actions)
        self.set_busy(False)

    def set_busy(self, busy):
        """扫描期间保持表格可查看，避免覆盖本轮数据或改变电台状态。"""
        self.busy = busy
        self.history.setEnabled(not busy)
        self.compare.setEnabled(not busy)
        self._update_actions()

    def _update_actions(self):
        selected = bool(self.table.selectedItems())
        self.listen.setEnabled(selected and not self.busy)
        self.favorite.setEnabled(selected and not self.busy)
        self.clear.setEnabled(bool(self.reference) and not self.busy)

    def _request(self, signal):
        row = self.table.currentRow()
        if row >= 0 and self.table.selectedItems() and not self.busy:
            signal.emit(round(self.peaks[row][0] * 1e6), self.mode.currentText())

    def set_scan(self, data, stats, mode):
        """以采样时的逐点阈值还原峰值所在位置的局部底噪。"""
        self.mode.setCurrentText(mode)
        self.peaks = stats["peaks"]
        self.count.setText(f"候选峰 {len(self.peaks)}")
        levels = [v for _, v in data if v is not None]
        self.summary.setText(f"   中位数 {stats['baseline']:+g} dB    最强 {max(levels):+g} dB"
                             if levels else "")
        thresholds = dict(zip((mhz for mhz, _ in data), stats["thresholds"]))
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.peaks))
        for row, (mhz, db) in enumerate(self.peaks):
            excess = db - thresholds[mhz] + MARGIN_DB
            self._cell(row, 0, f"{mhz:.6f}")
            self._cell(row, 1, f"{db:+g}")
            self._cell(row, 2, f"{excess:+g}")
        self._refresh_delta()
        if self.peaks:
            self.table.selectRow(0)
        self._update_actions()

    def _cell(self, row, col, text):
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row, col, item)

    def _refresh_delta(self):
        # 以整数 Hz 精确匹配，避免浮点表示差异或相邻频点误配。
        for row, (mhz, db) in enumerate(self.peaks):
            ref = self.reference.get(round(mhz * 1e6))
            self._cell(row, 3, "—" if ref is None else f"{db - ref:+g}")

    def _set_reference(self, data, label):
        self.reference = {round(mhz * 1e6): db for mhz, db in data}
        self.clear.setToolTip(label)
        self._refresh_delta()
        self._update_actions()
        self.reference_changed.emit(data, label)

    def _open(self, compare):
        """完整解析后再替换记录，导入失败时保留原图和选中峰。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "导入对比" if compare else "打开历史", "", "扫频数据 (*.csv)")
        if not path or self.busy:
            return
        try:
            data = read_scan_csv(path)
        except (OSError, csv.Error, ValueError) as exc:
            QMessageBox.warning(self, "无法读取扫频记录", str(exc))
            return
        if compare:
            self._set_reference(data, Path(path).name)
        else:
            self.history_loaded.emit(data, Path(path).name)
