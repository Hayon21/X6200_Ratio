"""天线实验历史、同频 A/B 对比和离线回放入口。"""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..noise_store import export_csv, format_combs


def _db(value):
    return "—" if value is None else f"{value:+g}"


def _conditions(record):
    """同时用于展示设置和列出对照变量。"""
    angle = record["angle"]
    return {"天线": record["antenna"], "角度": "未记" if angle is None else f"{angle:g}°",
            "USB": "接入" if record["usb"] else "断开", "电源": record["power"]}


def compare(a, b):
    """两轮只有在有效频率相同时才能直接相减，手工单点可以和同频采样对照。"""
    changes = []
    left, right = _conditions(a), _conditions(b)
    for key in left:
        if left[key] != right[key]:
            changes.append(f"{key} {left[key]} → {right[key]}")
    lines = ["  ·  ".join(changes) or "天线、角度、USB 和供电设置相同"]
    if len(changes) > 1:
        lines.append("多个条件同时变化，建议每次只改一个条件。")

    def grid(record):
        return {round(mhz * 1e6): level is not None for mhz, level in record["data"]}

    if not a["valid"] or not b["valid"]:
        return "缺少有效读数，无法比较。"
    if grid(a) != grid(b):
        return "频率网格或缺测位置不同，请选择有效频点一致的记录。"
    if a["mode"] != b["mode"]:
        return "接收模式不同，请使用同一模式比较。"
    for key, name in (("width", "带宽"), ("settle_s", "停留时间")):
        if not a[key] or not b[key]:
            lines.append(f"{name}未完整记录，差值仅供参考。")
        elif a[key] != b[key]:
            return f"{name}不同，请选择相同设置的记录。"
    # 单个频点只有信号读数，无法从中分离环境底噪和目标信号。
    metrics = [("peak", "单点强度")] if a["valid"] == 1 else [
        ("floor", "底噪"), ("peak", "峰值"), ("contrast", "峰值高出底噪")]
    deltas = [f"{name} {_db(b[key] - a[key])} dB" for key, name in metrics
              if a[key] is not None and b[key] is not None]
    lines.insert(0, "B − A    " + "    ".join(deltas))
    return "\n".join(lines)


class NoiseHistory(QWidget):
    """固定任意一行作为 A，随后单击其他行即可改变 B。"""
    replay_requested = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.records = []
        self.baseline = None
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.status = QLabel()
        bar.addWidget(self.status, 1)
        self.pin = QPushButton("设为 A")
        self.clear = QPushButton("清除 A")
        self.replay = QPushButton("回放选中记录")
        self.raw = QPushButton("导出本轮 CSV")
        self.summary = QPushButton("导出汇总 CSV")
        for button in (self.pin, self.clear, self.replay, self.raw, self.summary):
            bar.addWidget(button)
        layout.addLayout(bar)
        headers = ["编号", "本地时间", "波段", "天线", "角度", "USB", "电源",
                   "模式", "有效点", "底噪", "峰值", "峰噪差"]
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(25)
        self.table.horizontalHeader().setMinimumSectionSize(36)
        for i, width in enumerate((48, 158, 65, 106, 58, 52, 85, 62, 75, 60, 60, 65)):
            self.table.setColumnWidth(i, width)
        layout.addWidget(self.table, 3)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 2)
        self.table.itemSelectionChanged.connect(self._refresh)
        self.pin.clicked.connect(lambda: self._set_baseline(self._selected()))
        self.clear.clicked.connect(lambda: self._set_baseline(None))
        self.replay.clicked.connect(lambda: self.replay_requested.emit(self._selected()))
        self.raw.clicked.connect(lambda: self._export(True))
        self.summary.clicked.connect(lambda: self._export(False))
        self.set_records([])

    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        return self.records[rows[0].row()] if rows else None

    def _set_baseline(self, record):
        self.baseline = record
        self._refresh()

    def set_records(self, records):
        """最新在前，监测更新时保留手动选择的对照组。"""
        previous = self._selected()
        pinned_id = self.baseline["id"] if self.baseline else None
        self.baseline = None
        self.records = list(reversed(records))
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.records))
        selection = 0
        for row, r in enumerate(self.records):
            if r["id"] == pinned_id:
                self.baseline = r
            if previous and previous["id"] == r["id"] and (pinned_id or row > 1):
                selection = row
            values = [r["id"], r["timestamp"].replace("T", " "), r["band"],
                      *_conditions(r).values(), r["mode"], f"{r['valid']}/{len(r['data'])}",
                      _db(r["floor"]) if r["valid"]>1 else "—", _db(r["peak"]),
                      _db(r["contrast"]) if r["valid"]>1 else "—"]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignCenter)
                item.setToolTip(str(value))
                self.table.setItem(row, col, item)
        if self.records:
            self.table.selectRow(selection)
        self.table.blockSignals(False)
        self._refresh()

    def _refresh(self):
        r = self._selected()
        for button in (self.pin, self.replay, self.raw):
            button.setEnabled(bool(r))
        self.clear.setEnabled(bool(self.baseline))
        self.summary.setEnabled(bool(self.records))
        self.status.setText(f"共 {len(self.records)} 条  ·  强度相对 S9（dB）")
        if not r:
            self.details.setPlainText("选择记录查看测量条件和等间距干扰候选。")
            return
        lines = []
        if self.baseline:
            self.status.setText(f"A #{self.baseline['id']}    B #{r['id']}   ·   单位 dB")
            lines.append(compare(self.baseline, r) if r != self.baseline else "请选择另一行作为 B。")
        else:
            lines.append("将当前行设为 A，再选择另一行作为 B，可查看 B 相对 A 的变化。")
        width = f"{r['width']} Hz" if r["width"] else "未知"
        settle = f"{r['settle_s']:g} s" if r["settle_s"] else "未知"
        lines.append(f"#{r['id']}   {r['start_hz']/1e6:.6f}–{r['end_hz']/1e6:.6f} MHz"
                     f"   步进 {r['step_hz']} Hz   带宽 {width}   停留 {settle}   候选峰 {r['peaks']}")
        if r.get("note"):
            lines.append(r["note"])
        lines.append("等间距干扰候选（间距 / 频率）")
        lines.append(format_combs(r) or "未检出候选")
        self.details.setPlainText("\n".join(lines))

    def _export(self, raw):
        """打开对话框前获取快照，避免定时刷新改变导出对象。"""
        records = [self._selected()] if raw else self.records
        name = f"scan-{records[0]['id']}.csv" if raw else "noise-summary.csv"
        path, _ = QFileDialog.getSaveFileName(self, "导出监测记录", name, "CSV (*.csv)")
        if path:
            try:
                export_csv(path, records, raw=raw)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "导出失败", str(exc))
