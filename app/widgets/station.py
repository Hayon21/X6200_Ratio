"""观测计划和基于本地实测记录的收听建议。"""
import csv
from datetime import datetime
from pathlib import Path
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                             QCheckBox, QSpinBox, QTableWidget, QTableWidgetItem,
                             QHeaderView, QAbstractItemView, QLineEdit)
from ..config import ROOT
from ..scan_analysis import analyze_scan
from .scan_review import read_scan_csv


def row(layout, *widgets):
    line = QHBoxLayout()
    for widget in widgets:
        line.addWidget(widget)
    layout.addLayout(line)


class Station(QWidget):
    """按段串行调度，每段结束恢复电台后再安排下一段。"""
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.running = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.next_band)
        layout = QVBoxLayout(self)
        self.info = QLabel("自动观测台   /   每段结束后恢复电台，完整轮次保存到项目目录")
        self.info.setObjectName("subtitle")
        layout.addWidget(self.info)
        self.bands = {}
        for band in (("40m", 7000, 7200, 5, "LSB"), ("20m", 14000, 14350, 5, "USB"),
                     ("10m", 28000, 29700, 25, "USB"), ("FM", 88000, 108000, 100, "WFM")):
            box = QCheckBox(band[0])
            box.setChecked(band[0] == "20m")
            box.setToolTip(f"{band[1]}–{band[2]} kHz · {band[3]} kHz · {band[4]}")
            self.bands[box] = band
        self.rounds = QSpinBox()
        self.rounds.setRange(1, 500)
        self.delay = QSpinBox()
        self.delay.setRange(1, 1440)
        self.delay.setValue(15)
        row(layout, *self.bands, QLabel("轮数"), self.rounds, QLabel("轮间隔 / 分"), self.delay)
        self.start = QPushButton("开始观测")
        self.start.setObjectName("primary")
        self.stop = QPushButton("停止观测")
        self.stop.setObjectName("stop")
        self.stop.setEnabled(False)
        self.start.clicked.connect(self.begin)
        self.stop.clicked.connect(window.on_scan_stop)
        self.status = QLabel("待机")
        row(layout, self.start, self.stop, self.status)
        layout.addWidget(QLabel("收听助手    /    从历史扫频中找台，双击记录查看频谱"))
        self.query = QLineEdit()
        self.query.setPlaceholderText("例如：今晚听什么、白天、20m、FM、短波、全部")
        search = QPushButton("分析记录")
        search.clicked.connect(self.refresh)
        self.query.returnPressed.connect(self.refresh)
        self.listen = QPushButton("回听选中峰")
        self.listen.clicked.connect(self.tune)
        row(layout, self.query, search, self.listen)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["采样时间", "范围 / MHz", "模式", "中位 dB", "候选数", "推荐 MHz"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.open_record)
        layout.addWidget(self.table)
        self.refresh()

    def refresh(self):
        """只读本地文件，按关键词筛选，排除黑名单和无效采样。"""
        text = self.query.text().lower()
        self.items = []
        skipped = 0
        for path in sorted(ROOT.glob("scan-*-????????-??????.csv"), key=lambda p:p.stem[-15:], reverse=True):
            try:
                stamp = datetime.strptime(path.stem[-15:], "%Y%m%d-%H%M%S")
                data = read_scan_csv(path)
            except (ValueError, OSError, csv.Error):
                skipped += 1
                continue
            mode = path.name.split("-")[1].upper()
            f = data[0][0]
            if any(key in text and not low <= f < high for key, low, high in (
                    ("fm",88,109),("短波",3,30),("40m",7,7.3),("20m",14,14.36),
                    ("10m",28,30),("晚",0,10),("白天",10,30))):
                continue
            stats = self.w._filtered(analyze_scan(data))
            peaks = stats["peaks"]
            self.items.append((path, mode, peaks, stamp, f, data[-1][0], stats["baseline"]))
        self.table.setRowCount(len(self.items))
        best = None
        for i, (path, mode, peaks, stamp, f, end, floor) in enumerate(self.items):
            if peaks and best is None:
                best = i
            for j, val in enumerate((stamp.strftime("%m-%d %H:%M"), f"{f:g}–{end:g}", mode,
                    "—" if floor is None else "触底" if floor <= -54 else f"{floor:g}",
                    len(peaks), f"{peaks[0][0]:.4f}" if peaks else "—")):
                cell = QTableWidgetItem(str(val))
                cell.setTextAlignment(Qt.AlignCenter)
                cell.setToolTip(path.name)
                self.table.setItem(i,j,cell)
        self.note.setText(("优先回听最近有峰记录中的最强候选，尚未确认节目内容。" if best is not None
                           else "暂无符合条件的候选峰，可尝试其他时段或频段。") +
                          f" 共 {len(self.items)} 条，跳过 {skipped} 个异常文件。")
        if best is not None:
            self.table.selectRow(best)

    def open_record(self, i, column):
        if not self.w.scanning:
            path = self.items[i][0]
            try:
                self.w._history_loaded(read_scan_csv(path), path.name)
                self.w.pages.setCurrentIndex(0)
            except (ValueError, OSError, csv.Error) as exc:
                self.note.setText(str(exc))

    def tune(self):
        i = self.table.currentRow()
        if i < 0 or not self.items[i][2]:
            self.note.setText("请选择有候选峰的记录")
            return
        _, mode, peaks, *_ = self.items[i]
        if mode in ("USB","LSB","WFM","AM","FM","CW") and not self.w.history.is_blocked(peaks[0][0]):
            self.w._listen(round(peaks[0][0]*1e6), mode)

    def begin(self):
        w = self.w
        self.plan = [band for box, band in self.bands.items() if box.isChecked()]
        if not self.plan or not w.connected or w.scanning or (w.monitor and w.monitor.running):
            self.status.setText("请先连接，选择频段并结束其他测量")
            return
        self.running = w.scanning = True
        w.stop_requested = False
        w.playback.stop()
        w.decoder.shutdown()
        w.recorder.shutdown()
        w._enable_controls()
        self.start.setEnabled(False)
        self.stop.setEnabled(True)
        self.index = 0
        self.total = len(self.plan)*self.rounds.value()
        self.pause = self.delay.value()*60000
        self.next_band()

    def next_band(self):
        if not self.running:
            return
        name, a, b, step, mode = self.plan[self.index % len(self.plan)]
        self.status.setText(f"{self.index+1}/{self.total}   {name}  ·  {mode}")
        self.w.scan_mode = mode
        self.w.plot.clear()
        self.stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.w.radio.scan(a*1000,b*1000,step*1000,0.35,mode)

    def complete(self, data, status):
        if status != "完成" or not any(v is not None for _,v in data):
            self.finish(status if status != "完成" else "无有效读数")
            return
        try:
            path = ROOT / f"scan-{self.w.scan_mode.lower()}-{self.stamp}.csv"
            with path.open("x",newline="") as out:
                csv.writer(out).writerows((round(f*1000),v) for f,v in data)
        except OSError as exc:
            self.finish(str(exc))
            return
        self.index += 1
        self.refresh()
        if self.index == self.total or self.w.stop_requested or self.w.closing:
            self.finish(f"已保存 {self.index} 段")
        else:
            delay = self.pause if self.index % len(self.plan)==0 else 500
            self.status.setText(f"已保存 {self.index}/{self.total}，等待下一段")
            self.timer.start(delay)

    def finish(self, reason):
        self.timer.stop()
        self.running = self.w.scanning = False
        self.start.setEnabled(True)
        self.stop.setEnabled(False)
        self.status.setText(reason)
        self.w._enable_controls()
