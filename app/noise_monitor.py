"""接收环境测量窗口，自动轮测和手动对照共用一份记录格式。"""
import csv
import math
import re
import sqlite3
from datetime import datetime
from time import monotonic

from PyQt5.QtCore import QDateTime, QTimer, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDoubleSpinBox, QFileDialog,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QTabWidget, QVBoxLayout,
    QWidget,
)

from .config import BANDS, MODES
from .noise_analysis import summarize
from .noise_store import NoiseStore
from .rigctl import RigctlError
from .scan_analysis import analyze_scan, iter_scan
from .widgets.noise_charts import NoiseCharts
from .widgets.noise_history import NoiseHistory
from .widgets.scan_review import read_scan_csv


def band_name(start, end):
    """不同的自定义频段保留范围，避免合并到同一个标签。"""
    for band in BANDS:
        if band.start_mhz * 1e6 <= start <= end <= band.end_mhz * 1e6:
            return band.name
    return f"{start/1e6:g}–{end/1e6:g} MHz"


def measure(client, plan, cancel, progress):
    """在 CAT 线程执行一段完整测量，先恢复原状态再返回结果。"""
    if cancel.is_set():
        return None
    if client.get_ptt():
        raise RigctlError("电台正在发射，测量中止")
    record = dict(plan)
    record["timestamp"] = datetime.now().isoformat(timespec="seconds")
    start, end, step = (plan[key] for key in ("start_hz", "end_hz", "step_hz"))
    data = []
    for point in iter_scan(client, start, end, step, plan["settle_s"], cancel,
                           mode=plan["mode"], settings=record):
        data.append(point)
        progress(len(data))
    if cancel.is_set():
        return None
    record["data"] = data
    return record


class NoiseMonitor(QDialog):
    """测量时暂时独占看板，断线后停止计划，避免混入不同条件的数据。"""

    progress = pyqtSignal(int)

    def __init__(self, dashboard, store=None):
        super().__init__(dashboard)
        self.dashboard = dashboard
        self.store = store if store is not None else NoiseStore()
        self.setWindowTitle("X6200 · 天线与干扰测试")
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)
        self.resize(1100, 740)
        self.running = False
        self.pending = False
        self.limit = QTimer(self)
        self.limit.setSingleShot(True)
        self.limit.setTimerType(Qt.PreciseTimer)
        self.limit.timeout.connect(self.stop)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._round)
        self.deadline = None
        self.tabs = QTabWidget()
        self.history = NoiseHistory()
        self.charts = NoiseCharts()
        self.tabs.addTab(self._setup(), "测量")
        self.tabs.addTab(self.history, "历史与 A/B 对比")
        self.tabs.addTab(self.charts, "趋势与收听时段")
        self.history.replay_requested.connect(self._replay)
        self.status = QLabel("准备就绪")
        self.status.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.progress.connect(self.bar.setValue)
        self.cancel_btn = QPushButton("停止测量")
        self.cancel_btn.clicked.connect(self.stop)
        footer = QHBoxLayout()
        footer.addWidget(self.bar, 1)
        footer.addWidget(self.cancel_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addWidget(self.status)
        layout.addLayout(footer)
        # 防止在手动录入框按回车时触发自动轮测。
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self._refresh()
        self.sync()

    def _setup(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.conditions = QGroupBox("接收条件")
        grid = QGridLayout(self.conditions)
        self.antenna = QLineEdit("10 cm 玻璃钢天线")
        self.power = QComboBox()
        self.power.addItems(["内置电池", "外接电源"])
        self.angle = QSpinBox()
        self.angle.setRange(-1, 359)
        self.angle.setValue(-1)
        self.angle.setSpecialValueText("未记录")
        self.angle.setSuffix("°")
        self.note = QLineEdit()
        self.note.setPlaceholderText("例如 客厅窗边，前放关，衰减关，RF 增益固定")
        for col, (label, field) in enumerate((("天线", self.antenna), ("供电", self.power),
                                               ("相对角度", self.angle))):
            grid.addWidget(QLabel(label), 0, 2*col)
            grid.addWidget(field, 0, 2*col+1)
        grid.addWidget(QLabel("备注"), 1, 0)
        grid.addWidget(self.note, 1, 1, 1, 5)
        layout.addWidget(self.conditions)

        self.auto = QGroupBox("自动轮测 · 使用 USB 连接，仅接收")
        grid = QGridLayout(self.auto)
        self.bands = []
        for col, band in enumerate(BANDS):
            box = QCheckBox(band.name)
            box.setToolTip(f"{band.start_mhz}–{band.end_mhz} MHz  {band.default_mode}")
            box.setChecked(band.name in ("40m", "20m"))
            self.bands.append(box)
            grid.addWidget(box, 0, col)
        self.custom = QCheckBox("使用看板扫频范围、模式、步进和停留时间")
        self.custom.toggled.connect(self._custom_changed)
        grid.addWidget(self.custom, 1, 0, 1, 5)
        self.interval = QSpinBox()
        self.interval.setRange(1, 1440)
        self.interval.setValue(15)
        self.interval.setSuffix(" 分钟")
        self.single = QPushButton("测量一轮")
        self.day = QPushButton("开始 24 小时监测")
        self.single.clicked.connect(lambda: self.start(False))
        self.day.clicked.connect(lambda: self.start(True))
        grid.addWidget(QLabel("轮次间隔"), 2, 0, 1, 2)
        grid.addWidget(self.interval, 2, 2, 1, 2)
        grid.addWidget(self.single, 2, 4, 1, 2)
        grid.addWidget(self.day, 2, 6, 1, 2)
        # 自动与手抄共用相同的频率和模式，便于初次排查 USB 干扰。
        self.quick = QPushButton("40m 五点快测")
        self.quick.clicked.connect(lambda: self.start(False, quick=True))
        grid.addWidget(self.quick, 1, 5, 1, 3)
        self.estimate = QLabel()
        grid.addWidget(self.estimate, 3, 0, 1, 8)
        for box in self.bands:
            box.toggled.connect(self._estimate)
        layout.addWidget(self.auto)

        self.manual = QGroupBox("手动记录或导入 CSV · 拔掉 USB 后可在电台上读数")
        grid = QGridLayout(self.manual)
        self.when = QDateTimeEdit(QDateTime.currentDateTime())
        self.when.setToolTip("手动录入或导入历史 CSV 前，请设置实际采样时间")
        self.when.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.when.setCalendarPopup(True)
        self.usb = QCheckBox("采样时接有 USB")
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setToolTip("接收模式。USB 在此表示上边带，与数据线状态分别记录")
        self.width = QSpinBox()
        self.width.setRange(0, 500000)
        self.width.setSpecialValueText("带宽未知")
        self.width.setSuffix(" Hz")
        self.dwell = QDoubleSpinBox()
        self.dwell.setRange(0, 60)
        self.dwell.setSpecialValueText("停留未知")
        self.dwell.setSuffix(" 秒")
        for col, field in enumerate((self.when, self.usb, self.mode, self.width, self.dwell)):
            grid.addWidget(field, 0, col)
        self.values = QPlainTextEdit()
        self.values.setMaximumHeight(90)
        self.values.setPlaceholderText("每行输入 MHz 和相对 S9 的 dB 或 S 档，例如\n7.100 S4\n7.105 -29\n7.110 S9+5")
        grid.addWidget(self.values, 1, 0, 1, 5)
        self.now = QPushButton("当前时间")
        self.now.clicked.connect(lambda: self.when.setDateTime(QDateTime.currentDateTime()))
        self.save = QPushButton("保存手动读数")
        self.save.clicked.connect(lambda: self._import(False))
        self.csv = QPushButton("导入扫频 CSV")
        self.csv.clicked.connect(lambda: self._import(True))
        # 同一组频率供 USB 连接和断开两次人工抄表，避免测量口径不同。
        self.template = QPushButton("填入 40m 对照频点")
        self.template.clicked.connect(self._template)
        grid.addWidget(self.template, 2, 1, 1, 2)
        grid.addWidget(self.now, 2, 0)
        grid.addWidget(self.save, 2, 3)
        grid.addWidget(self.csv, 2, 4)
        layout.addWidget(self.manual)
        hint = QLabel("对比时只改变一项条件。单点读数代表该频率的强度，多点中位数用于估算底噪。"
                      "等间隔峰仅提示可能存在干扰。长期监测时请保持看板运行和电脑唤醒。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()
        return page

    def _template(self):
        """仅填入频率，所有读数由用户从面板抄录。"""
        if self.values.toPlainText().strip():
            self.status.setText("请先保存或清空当前读数，再填入频点")
            return
        self.mode.setCurrentText("LSB")
        self.values.setPlainText("\n".join(f"{khz/1000:.3f} " for khz in range(7100,7121,5)))
        self.when.setDateTime(QDateTime.currentDateTime())
        self.status.setText("在每个频率后填入面板读数，例如 7.100 S4。保持模式、带宽和位置一致。")

    def _refresh(self):
        records = self.store.records()
        self.history.set_records(records)
        self.charts.set_records(records)

    def _replay(self, record):
        if self.running or self.dashboard.scanning:
            self.status.setText("请先停止测量或扫频")
            return
        data = record["data"]
        self.dashboard.scan_mode = record["mode"]
        self.dashboard._display_scan(data, analyze_scan(data), record["timestamp"])
        self.dashboard.tabs.setCurrentWidget(self.dashboard.plot)
        self.hide()

    def _custom_changed(self, checked):
        for box in self.bands:
            box.setEnabled(not checked)
        self._estimate()

    def _ranges(self):
        """大波段使用较粗步进，精细测试可直接使用看板指定的范围。"""
        if self.custom.isChecked():
            ui = self.dashboard
            start = round(ui.scan_start.value()*1e6)
            end = round(ui.scan_end.value()*1e6)
            mode = ui.mode_combo.currentText()
            if 88e6 <= start <= end <= 108e6:
                mode = "WFM"
            if end < start or not mode:
                raise ValueError("请检查看板的起止频率和模式")
            yield start, end, ui.scan_step.value()*1000, mode, ui.scan_settle.value()
            return
        for box, band in zip(self.bands, BANDS):
            if box.isChecked():
                step = {"FM广播": 100000, "6m": 50000, "10m": 25000}.get(band.name, 5000)
                yield round(band.start_mhz*1e6), round(band.end_mhz*1e6), step, band.default_mode, 0.3

    def _estimate(self):
        try:
            spans = list(self._ranges())
            seconds = sum(((b-a)//step+1)*delay for a,b,step,_,delay in spans)
            self.estimate.setText(f"每轮 {len(spans)} 段，采样至少 {seconds:.1f} 秒，另计 CAT 通信时间。")
        except ValueError as exc:
            self.estimate.setText(str(exc))

    def sync(self):
        """同步主窗口连接状态，手工录入在离线时仍可用。"""
        ui = self.dashboard
        if self.running and not ui.connected:
            self._finish("已断线，监测终止，请核对电台设置")
            return
        self.conditions.setEnabled(not self.running)
        self.manual.setEnabled(not self.running)
        self.auto.setEnabled(not self.running)
        self.cancel_btn.setEnabled(self.running)
        self.single.setEnabled(ui.connected and not ui.scanning)
        self.day.setEnabled(self.single.isEnabled())
        self.quick.setEnabled(self.single.isEnabled())
        self._estimate()
        if not ui.connected and not self.running:
            self.estimate.setText("自动轮测需要先在主窗口连接电台。离线可保存手动读数或导入 CSV。")

    def _conditions(self):
        antenna = self.antenna.text().strip()
        if not antenna:
            raise ValueError("请输入天线名称")
        return dict(antenna=antenna, power=self.power.currentText(), note=self.note.text().strip(),
                    angle=None if self.angle.value()<0 else self.angle.value())

    def _record(self, record):
        record.update(summarize(record["data"]))
        if not record["valid"]:
            raise ValueError("本段没有有效强度读数，未保存")
        self.store.add(record)
        self._refresh()
        self.status.setText(f"{record['band']} · {record['valid']} 个有效点 · 中位数 {record['floor']:+g} dB"
                            f" · 等间距候选 {len(record['combs'])} 组 · 已保存")

    def _import(self, from_csv):
        """先完整校验再写入，断开 USB 时也可用同一频点做对照。"""
        try:
            record = self._conditions()
            if from_csv:
                path, _ = QFileDialog.getOpenFileName(self, "导入测量", "", "CSV (*.csv)")
                if not path:
                    return
                data = read_scan_csv(path)
            else:
                data = manual_samples(self.values.toPlainText())
            grid = [round(mhz*1e6) for mhz, _ in data]
            steps = {b-a for a,b in zip(grid, grid[1:])}
            record.update(timestamp=self.when.dateTime().toString("yyyy-MM-ddTHH:mm:ss"),
                          band=band_name(grid[0], grid[-1]), usb=self.usb.isChecked(),
                          mode=self.mode.currentText(), width=self.width.value(),
                          settle_s=self.dwell.value(), start_hz=grid[0], end_hz=grid[-1],
                          step_hz=steps.pop() if len(steps)==1 else 0, data=data)
            self._record(record)
            self.when.setDateTime(QDateTime.currentDateTime())
            if not from_csv:
                self.values.clear()
        except (ValueError, OSError, sqlite3.Error, csv.Error) as exc:
            QMessageBox.warning(self, "无法保存测量", str(exc))

    def start(self, daily, quick=False):
        """冻结测量参数，按开始时间计算轮次，避免慢扫描挤压后续轮次。"""
        if self.running or not self.dashboard.connected or self.dashboard.scanning:
            return
        try:
            conditions = self._conditions()
            ranges = [(7100000, 7120000, 5000, "LSB", 0.3)] if quick else self._ranges()
            self.plans = [
                dict(conditions, band=band_name(a,b), start_hz=a, end_hz=a+(b-a)//step*step,
                     step_hz=step, mode=mode, settle_s=delay, usb=True)
                for a,b,step,mode,delay in ranges
            ]
            if not self.plans:
                raise ValueError("请至少选择一个波段")
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.running = True
        self.cancel = self.dashboard.radio.cancel_scan
        self.cancel.clear()
        self.period = self.interval.value()*60
        self.deadline = monotonic()+86400 if daily else None
        if daily:
            self.limit.start(86400000)
        self.next_start = monotonic()
        self.dashboard.centralWidget().setEnabled(False)
        self.dashboard.status_label.setToolTip("测量期间请在天线与干扰测试窗口停止")
        self.sync()
        self._round()

    def _round(self):
        if not self.running:
            return
        if self.deadline and monotonic() >= self.deadline:
            self._finish("24 小时监测完成")
            return
        self.index = 0
        self._next_band()

    def _next_band(self):
        plan = self.plans[self.index]
        count = (plan["end_hz"]-plan["start_hz"])//plan["step_hz"]+1
        self.bar.setRange(0, count)
        self.bar.setValue(0)
        self.status.setText(f"测量 {self.index+1}/{len(self.plans)} · {plan['band']} · {plan['mode']}")
        self.pending = True
        cancel = self.cancel
        self.dashboard.radio.submit(lambda client: measure(client, plan, cancel, self.progress.emit),
                                    self._received)

    def _received(self, record, error):
        """只把完整波段写入数据库，已完成的波段在中止后仍可查看。"""
        self.pending = False
        if not self.running:
            return
        if error:
            self._finish(f"测量中断，请核对电台状态。{error}")
            return
        if self.cancel.is_set() or record is None:
            self._finish("测量已停止")
            return
        try:
            self._record(record)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self._finish(str(exc))
            return
        self.index += 1
        if self.index < len(self.plans):
            self._next_band()
        elif self.deadline is None:
            self._finish("本轮完成。"+self.status.text())
        else:
            now = monotonic()
            while self.next_start <= now:
                self.next_start += self.period
            delay = max(0, min(self.next_start,self.deadline)-now)
            self.status.setText(self.status.text()+f" · {delay:.0f} 秒后继续或结束")
            self.timer.start(math.ceil(delay*1000))

    def stop(self):
        if not self.running:
            return
        self.timer.stop()
        self.cancel.set()
        if self.pending:
            self.status.setText("正在停止并恢复原频率、模式与带宽…")
            self.cancel_btn.setEnabled(False)
        else:
            self._finish("测量已停止")

    def _finish(self, message):
        self.timer.stop()
        self.limit.stop()
        self.running = self.pending = False
        self.dashboard.centralWidget().setEnabled(True)
        self.dashboard.status_label.setToolTip("")
        self.sync()
        if self.deadline and monotonic() >= self.deadline and message == "测量已停止":
            message = "24 小时监测完成"
        self.status.setText(message)
        self.dashboard.log(message)

    def reject(self):
        """关闭窗口或按 Esc 时先停止测量，防止后台持续调频。"""
        self.stop()
        super().reject()


def manual_samples(text):
    """将面板 S 档换算成相对 S9 的近似 dB，保留直接输入的 dB。"""
    samples = {}
    for number, line in enumerate(text.upper().splitlines(), 1):
        if not line.strip():
            continue
        try:
            freq, value = line.replace(",", " ").replace("，", " ").split()
            hz = round(float(freq)*1e6)
            match = re.fullmatch(r"S([0-9])(?:[+]([0-9]+))?", value)
            if match:
                if match[2] and match[1] != "9":
                    raise ValueError
                level = (int(match[1])-9)*6 + int(match[2] or 0)
            else:
                level = float(value)
            if not 500000 <= hz <= 136000000 or hz in samples or not math.isfinite(level):
                raise ValueError
            samples[hz] = level
        except (ValueError, OverflowError):
            raise ValueError(f"第 {number} 行有误，请检查频率、重复点和读数。") from None
    if not samples:
        raise ValueError("请先输入读数")
    return [(hz/1e6, samples[hz]) for hz in sorted(samples)]

