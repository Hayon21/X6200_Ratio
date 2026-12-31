"""离线 FT8 网格图。仅记录带明确发送呼号和网格的接收消息。"""
import csv
import math
import re
from datetime import datetime
from pathlib import Path

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit,
    QFileDialog, QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox,
    QAbstractItemView,
)

from ..console_theme import style_axes


def center(grid):
    """四位或六位 Maidenhead 网格的中心，经度在前。"""
    grid = grid.strip().upper()
    if not re.fullmatch(r"[A-R]{2}[0-9]{2}(?:[A-X]{2})?", grid):
        raise ValueError("请输入四位或六位网格")
    lon = (ord(grid[0])-65)*20 + int(grid[2])*2 - 180
    lat = (ord(grid[1])-65)*10 + int(grid[3]) - 90
    if len(grid) == 4:
        return lon+1, lat+.5
    return lon+(ord(grid[4])-64.5)/12, lat+(ord(grid[5])-64.5)/24


def distance(home, remote):
    """球面大圆距离，仅表示网格中心之间的估算。"""
    x, y, a, b = map(math.radians, (*home, *remote))
    h = math.sin((b-y)/2)**2 + math.cos(y)*math.cos(b)*math.sin((a-x)/2)**2
    return round(12742*math.asin(math.sqrt(min(1, max(h, 0)))))


def parse(line):
    """标准 ALL.TXT 行，排除本机发射、无定位的应答及多报文行。"""
    cols = line.upper().split()
    if len(cols) < 10 or cols[2:4] != ["RX", "FT8"] or ";" in line:
        return
    call, grid = cols[-2:]
    if grid == "RR73" or not re.fullmatch(r"(?=.*[A-Z])(?=.*[0-9])[A-Z0-9/]{3,15}", call):
        return
    try:
        center(grid)
        stamp = datetime.strptime(cols[0], "%y%m%d_%H%M%S")
        mhz = float(cols[1])
        if 0 < mhz < 100000:
            return stamp.isoformat(" "), mhz, int(cols[6]), call, grid, int(cols[4])
    except (ValueError, OverflowError):
        return


# 手绘大陆轮廓仅供方向参考，坐标投影与经纬网格保持一致。
LAND = [
    [(-168,65),(-152,72),(-126,69),(-94,74),(-60,60),(-78,53),(-65,47),(-80,31),(-81,25),(-85,30),(-96,29),(-90,19),(-77,9),(-83,8),(-105,20),(-124,40),(-124,54),(-144,61),(-165,55)],
    [(-80,10),(-62,11),(-50,1),(-35,-6),(-42,-23),(-55,-35),(-67,-55),(-74,-43),(-72,-17),(-81,-5)],
    [(-72,79),(-24,83),(-19,71),(-45,59),(-54,68)],
    [(-17,15),(-7,36),(12,37),(33,31),(44,12),(51,12),(42,-2),(35,-21),(25,-35),(16,-32),(10,-4),(0,5),(-15,6)],
    [(-10,36),(-9,44),(7,54),(5,59),(22,71),(48,66),(92,77),(136,72),(177,66),(163,60),(159,51),(141,54),(130,41),(119,36),(121,27),(108,20),(106,9),(98,16),(103,2),(91,22),(78,7),(68,24),(57,26),(47,13),(36,30),(26,40),(15,45),(12,39),(4,43)],
    [(113,-22),(128,-15),(137,-16),(142,-11),(153,-27),(148,-38),(132,-32),(116,-35)],
    [(130,31),(140,41),(144,44),(140,35)],[(96,5),(115,-4),(129,-9),(106,-7)],
    [(166,-47),(174,-37),(179,-37),(171,-45)],[(-8,50),(-5,59),(1,52)],
    [(-180,-74),(-65,-65),(0,-72),(92,-67),(180,-74),(180,-90),(-180,-90)]
]


class Ft8Map(QWidget):
    """离线导入、去重、展示和导出，重复刷新不会累计旧记录。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.source = None
        self.settings = QSettings("X6200", "Ft8Map")
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.home = QLineEdit(str(self.settings.value("home", "")))
        self.home.setPlaceholderText("如 OM89")
        self.home.setMaximumWidth(105)
        self.home.editingFinished.connect(self.refresh)
        bar.addWidget(QLabel("本地网格"))
        bar.addWidget(self.home)
        bar.addStretch()
        for label, slot in [("导入 ALL.TXT", self.choose), ("重新读取", self.reload),
                            ("导出 CSV", self.export)]:
            button = QPushButton(label)
            button.clicked.connect(slot)
            bar.addWidget(button)
        self.status = QLabel()
        layout.addWidget(self.status)
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(6, 2.5), layout="constrained"))
        self.ax = self.canvas.figure.subplots()
        layout.addWidget(self.canvas, 3)
        self.table = QTableWidget(0, 7)
        self.headers = ["UTC", "拨盘 MHz", "音频 Hz", "呼号", "网格", "SNR dB", "约 km"]
        self.table.setHorizontalHeaderLabels(self.headers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setMinimumHeight(75)
        self.table.itemSelectionChanged.connect(self.highlight)
        layout.addWidget(self.table, 1)
        self.refresh()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "WSJT-X 接收日志", "", "日志 (*.txt *.TXT);;所有文件 (*)")
        if path:
            self.read(Path(path))

    def reload(self):
        if self.source:
            self.read(self.source)
        else:
            self.choose()

    def read(self, path):
        try:
            with path.open(encoding="utf-8-sig", errors="replace") as stream:
                data = {record for line in stream if (record := parse(line))}
        except OSError as exc:
            QMessageBox.warning(self, "读取失败", str(exc))
            return
        self.source = path
        self.rows = sorted(data, reverse=True)
        self.refresh()

    def refresh(self):
        raw = self.home.text().strip().upper()
        try:
            location = center(raw) if raw else None
        except ValueError:
            location = None
        if not raw or location:
            self.settings.setValue("home", raw)
        points = {row[4]: center(row[4]) for row in self.rows}
        self.records = [(*r, distance(location, points[r[4]]) if location else "") for r in self.rows]
        ax = self.ax
        ax.clear()
        style_axes(ax)
        ax.set(xlim=(-180, 180), ylim=(-90, 90), xticks=range(-180,181,60), yticks=range(-60,61,30))
        ax.tick_params(labelsize=8)
        ax.grid(alpha=.13)
        for polygon in LAND:
            ax.fill(*zip(*polygon), color="#253b50", edgecolor="#385977", lw=.6)
        if points:
            ax.scatter(*zip(*points.values()), color="#45dfca", s=18, zorder=3)
        if location:
            ax.scatter(*location, marker="*", color="#ffba62", s=90, zorder=4)
        self.marker, = ax.plot([], [], "o", mfc="none", mec="#ffffff", ms=10, zorder=5)
        self.canvas.draw_idle()
        self.table.clearSelection()
        self.table.setRowCount(min(len(self.records), 500))
        for i, record in enumerate(self.records[:500]):
            for j, item in enumerate(record):
                self.table.setItem(i, j, QTableWidgetItem(str(item)))
        msg = "导入 WSJT-X 日志，显示含网格的 FT8 接收记录" if not self.source else (
            f"接收 {len(self.rows)} 条    呼号 {len({r[3] for r in self.rows})}    网格 {len(points)}")
        if location and self.rows:
            msg += f"    最远约 {max(r[-1] for r in self.records)} km"
        if raw and not location:
            msg = "网格无效，请输入四位或六位网格"
        self.status.setText(msg + "    ·    大陆轮廓示意")
        self.table.setToolTip("表格显示最近 500 条，地图与导出包含全部有效记录。选择行定位网格。")

    def highlight(self):
        i = self.table.currentRow()
        if 0 <= i < len(self.records):
            x, y = center(self.records[i][4])
            self.marker.set_data([x], [y])
            self.canvas.draw_idle()

    def export(self):
        if not self.records:
            QMessageBox.information(self, "FT8", "请先导入含网格的接收记录")
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出接收记录", "ft8.csv", "CSV (*.csv)")
        if path:
            try:
                with open(path, "w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(self.headers)
                    writer.writerows(self.records)
            except OSError as exc:
                QMessageBox.warning(self, "导出失败", str(exc))
