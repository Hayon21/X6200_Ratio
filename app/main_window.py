"""主窗口：组装频率调谐、S 表、扫频图、波段/模式切换、一键连接。

负责把后台线程(QThread)的结果路由到各控件，并处理连接/扫频生命周期。
"""
from datetime import datetime

from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QPushButton, QComboBox, QLabel, QGroupBox,
                             QGridLayout, QPlainTextEdit, QMessageBox,
                             QSpinBox, QDoubleSpinBox, QListWidget,
                             QInputDialog, QFileDialog, QListWidgetItem,
                             QCheckBox, QTabWidget, QScrollArea, QApplication)

from .config import (BANDS, MODES, STEP_CHOICES_HZ, SIMULATE,
                     SCAN_SETTLE_S, FT8_FREQS, HOST, PORT, BAUD, RIGCTL, RIGCTLD)
from .console_theme import apply_theme
from .rigctl import RigctlError
from .channel_store import ChannelStore
from .workers import RadioWorker
from .scan_analysis import analyze_scan
from .widgets.scan_review import ScanReviewWidget
from .widgets.waterfall import WaterfallWidget
from .widgets.scan_history import ScanHistory
from .widgets.freq_control import FreqControlWidget
from .widgets.meter import SMeterWidget
from .widgets.scan_plot import ScanPlotWidget
from .widgets.station import Station
from .widgets.recorder import Recorder
from .widgets.audio_decoder import Decoder
from .widgets.ft8_map import Ft8Map
from .widgets.spectrum_lab import SpectrumLab


class MainWindow(QMainWindow):
    """X6200 离线看板主窗口。"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("X6200 无线电控制台")
        self.brand_mark = apply_theme(self)
        area = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1440, area.width()-30), min(960, area.height()-60))

        # ---- 状态 ----
        self.connected = False
        self.radio = None
        self.monitor = None
        self.scanning = False
        self.closing = False
        self.scan_mode = None
        # 轮间等待交给 Qt，停止或断线时可以立即取消下一轮。
        self.repeat_timer = QTimer(self)
        self.repeat_timer.setSingleShot(True)
        self.repeat_timer.timeout.connect(self._start_round)
        self.stop_requested = False
        # 历史回放使用独立定时器，整个过程只读取内存中的采样点。
        self.playback = QTimer(self)
        self.playback.setInterval(80)
        self.playback.timeout.connect(self._replay_step)
        self.round_number = 0
        self.alerted = set()
        self.live_alert_hz = None
        self.store = ChannelStore()
        self.last_scan_data = None  # 最近一次扫频结果，供 CSV 导出

        self._build_ui()
        self._enable_controls()
        self._load_channels()
        self.log("X6200 看板已启动。请点击 [连接电台]。")

        # 模拟模式：无电台时用假数据跑通界面
        if SIMULATE:
            self._simulate()

    # ================= UI 构建 =================
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout()
        root.setContentsMargins(18, 12, 18, 14)
        root.setSpacing(12)

        # ---- 顶栏：连接 + 状态 + FT8 + ATU ----
        top = QHBoxLayout()
        top.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(self.brand_mark)
        top.addWidget(mark)
        brand = QLabel("X6200")
        brand.setObjectName("brand")
        top.addWidget(brand)
        subtitle = QLabel("无线电控制台")
        subtitle.setObjectName("subtitle")
        top.addWidget(subtitle)
        top.addSpacing(12)
        self.connect_btn = QPushButton("连接电台")
        self.connect_btn.clicked.connect(self.on_connect_clicked)
        self.status_label = QLabel("未连接")
        self.status_label.setObjectName("status")
        top.addWidget(self.status_label)
        top.addStretch()
        self.connect_btn.setObjectName("primary")
        self.connect_btn.setMinimumWidth(106)

        # 离线也能录入无 USB 对照组，查看历史曲线。
        self.monitor_btn = QPushButton("天线与干扰测试")
        self.monitor_btn.clicked.connect(self._open_monitor)
        top.addWidget(self.monitor_btn)

        # FT8 预设
        self.ft8_combo = QComboBox()
        self.ft8_combo.addItem("FT8 预设")
        for mhz, band in FT8_FREQS:
            self.ft8_combo.addItem(f"{mhz:.3f} MHz ({band})")
        self.ft8_combo.setEnabled(False)
        self.ft8_combo.currentIndexChanged.connect(self.on_ft8_selected)
        top.addWidget(self.ft8_combo)

        # ATU 一键调谐
        self.atu_btn = QPushButton("ATU 调谐")
        self.atu_btn.setEnabled(False)
        self.atu_btn.clicked.connect(self.on_atu_clicked)
        top.addWidget(self.atu_btn)
        top.addSpacing(6)
        top.addWidget(self.connect_btn)
        root.addLayout(top)

        # ---- 中栏：左控制 | 右图表 ----
        mid = QHBoxLayout()
        mid.setSpacing(14)

        # 左侧优先显示调谐和扫频，停止按钮无需翻到频道列表下方
        left = QVBoxLayout()
        left.addWidget(self._build_freq_group())
        left.setContentsMargins(0, 0, 5, 0)
        left.setSpacing(8)
        left.addWidget(self._build_meter_group())
        left.addWidget(self._build_scan_group())
        left.addWidget(self._build_band_mode_group())
        left.addWidget(self._build_frontend_group())
        left.addWidget(self._build_channel_group())
        # 收紧分组内边距，常规桌面高度下可直接访问记忆频道。
        for index in range(left.count()):
            left.itemAt(index).widget().layout().setContentsMargins(9, 6, 9, 7)
        left.addStretch(1)
        # 小屏幕可滚动左侧控制区，保证停止按钮可达。
        controls = QWidget()
        controls.setLayout(left)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(controls)
        scroll.setFixedWidth(max(392, controls.minimumSizeHint().width() + 18))
        mid.addWidget(scroll, 2)

        # 右：扫频图 + 日志
        # 分页共享左侧硬件控制区和唯一的 CAT 工作线程。
        outer = QVBoxLayout()
        self.pages = QTabWidget()
        outer.addWidget(self.pages)
        pane = QWidget()
        right = QVBoxLayout(pane)
        self.pages.addTab(pane, "接收控制")
        right.setSpacing(10)
        right.addWidget(self._build_monitor_bar())
        right.addWidget(self._build_plot_group(), 1)
        self.review = ScanReviewWidget()
        self.review.listen_requested.connect(self._listen)
        self.review.favorite_requested.connect(self._favorite)
        self.review.history_loaded.connect(self._history_loaded)
        self.review.reference_changed.connect(self.plot.set_reference)
        right.addWidget(self.review)
        self.tabs.addTab(self._build_log_group(), "运行日志")
        self.activity = QLabel("等待连接")
        self.activity.setObjectName("subtitle")
        self.activity.setMinimumWidth(0)
        self.activity.setSizePolicy(self.activity.sizePolicy().Ignored, self.activity.sizePolicy().Fixed)
        self.station = Station(self)
        self.spectrum = SpectrumLab()
        self.spectrum.tune_requested.connect(self._listen)
        self.recorder = Recorder()
        self.decoder = Decoder(self.recorder)
        for widget, label in ((self.station,"自动观测台"), (self.spectrum,"频谱分析"),
                              (Ft8Map(),"FT8 全球地图"), (self.recorder,"录音与回放"),
                              (self.decoder,"音频解码")):
            self.pages.addTab(widget,label)
        outer.addWidget(self.activity)
        mid.addLayout(outer, 3)

        root.addLayout(mid, 1)
        central.setLayout(root)

    def _build_freq_group(self):
        """频率调谐组。"""
        box = QGroupBox("频率调谐")
        self.freq_ctl = FreqControlWidget(STEP_CHOICES_HZ)
        self.freq_ctl.tune_requested.connect(self.on_tune_requested)
        layout = QVBoxLayout()
        layout.addWidget(self.freq_ctl)
        box.setLayout(layout)
        return box

    def _build_meter_group(self):
        """S 表组：表盘 + 功率/SWR 读数。"""
        box = QGroupBox("信号强度 / 功率")
        self.smeter = SMeterWidget()
        layout = QVBoxLayout()
        layout.addWidget(self.smeter)

        # 功率 / SWR 读数行
        info = QHBoxLayout()
        self.setting_label = QLabel("--")
        info.addWidget(QLabel("设定"))
        info.addWidget(self.setting_label)
        info.addWidget(QLabel("实测"))
        self.power_label = QLabel("-- W")
        self.power_label.setStyleSheet("font-weight: bold; color: #ffba62;")
        info.addWidget(self.power_label)
        info.addWidget(QLabel("  SWR:"))
        self.swr_label = QLabel("--")
        self.swr_label.setStyleSheet("font-weight: bold; color: #ffba62;")
        info.addWidget(self.swr_label)
        info.addStretch(1)
        layout.addLayout(info)

        box.setLayout(layout)
        return box

    def _build_band_mode_group(self):
        """波段 + 模式切换组。"""
        box = QGroupBox("波段 / 模式")
        grid = QGridLayout()

        grid.addWidget(QLabel("波段:"), 0, 0)
        self.band_combo = QComboBox()
        self.band_combo.addItems([b.name for b in BANDS])
        self.band_combo.setCurrentIndex(-1)
        self.band_combo.activated.connect(self.on_band_changed)
        grid.addWidget(self.band_combo, 0, 1)

        grid.addWidget(QLabel("模式"), 0, 2)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(MODES)
        self.mode_combo.setCurrentIndex(-1)
        self.mode_combo.activated.connect(self.on_mode_changed)
        grid.addWidget(self.mode_combo, 0, 3)

        box.setLayout(grid)
        return box

    def _build_frontend_group(self):
        """前端开关组：衰减 / 前置放大 / 降噪。"""
        box = QGroupBox("前端开关")
        layout = QHBoxLayout()
        self.att_btn = self._make_toggle("衰减 ATT", "ATT", 12)
        self.preamp_btn = self._make_toggle("前置放大", "PREAMP", 10)
        self.nr_btn = self._make_toggle("降噪 NR", "NR", 1)
        self.nb_btn = self._make_toggle("消噪 NB", "NB", 1)
        for btn in (self.att_btn, self.preamp_btn, self.nr_btn, self.nb_btn):
            btn.setEnabled(False)
            layout.addWidget(btn)
        layout.addStretch(1)
        box.setLayout(layout)
        return box

    def _make_toggle(self, text: str, level: str, on_value: int) -> QPushButton:
        """创建一个可切换的开关按钮（setCheckable + set_level 下发）。"""
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn._level_name = level          # 对应的 rigctl 电平名
        btn._on_value = on_value         # 开时下发值
        btn.clicked.connect(lambda _=None, b=btn: self._on_frontend_toggle(b))
        return btn

    def _build_channel_group(self):
        """记忆频道组：列表 + 保存/调取/删除。"""
        box = QGroupBox("记忆频道")
        layout = QVBoxLayout()

        self.channel_list = QListWidget()
        self.channel_list.setMaximumHeight(90)
        self.channel_list.itemDoubleClicked.connect(lambda _: self.on_channel_load())
        layout.addWidget(self.channel_list)

        btns = QHBoxLayout()
        save_btn = QPushButton("保存当前")
        save_btn.clicked.connect(self.on_channel_save)
        load_btn = QPushButton("调取")
        load_btn.clicked.connect(self.on_channel_load)
        del_btn = QPushButton("删除")
        del_btn.clicked.connect(self.on_channel_delete)
        for b in (save_btn, load_btn, del_btn):
            btns.addWidget(b)
        layout.addLayout(btns)

        box.setLayout(layout)
        return box

    def _build_scan_group(self):
        """扫频参数 + 控制组。"""
        box = QGroupBox("扫频")
        layout = QGridLayout()

        layout.addWidget(QLabel("起 (MHz):"), 0, 0)
        self.scan_start = QDoubleSpinBox()
        self.scan_start.setDecimals(3)
        self.scan_start.setRange(0.5, 136)
        self.scan_start.setSingleStep(0.005)
        self.scan_start.setValue(14)
        layout.addWidget(self.scan_start, 0, 1)

        layout.addWidget(QLabel("止 (MHz):"), 0, 2)
        self.scan_end = QDoubleSpinBox()
        self.scan_end.setDecimals(3)
        self.scan_end.setRange(0.5, 136)
        self.scan_end.setSingleStep(0.005)
        self.scan_end.setValue(14.35)
        layout.addWidget(self.scan_end, 0, 3)

        layout.addWidget(QLabel("步进 (kHz):"), 1, 0)
        self.scan_step = QSpinBox()
        self.scan_step.setRange(1, 1000)
        self.scan_step.setValue(5)
        layout.addWidget(self.scan_step, 1, 1)

        layout.addWidget(QLabel("停留 (s):"), 1, 2)
        self.scan_settle = QDoubleSpinBox()
        self.scan_settle.setRange(0.1, 5.0)
        self.scan_settle.setSingleStep(0.1)
        self.scan_settle.setValue(SCAN_SETTLE_S)
        layout.addWidget(self.scan_settle, 1, 3)

        self.scan_btn = QPushButton("开始扫频")
        self.scan_btn.setObjectName("primary")
        self.scan_btn.setEnabled(False)
        self.scan_btn.clicked.connect(self.on_scan_clicked)
        layout.addWidget(self.scan_btn, 2, 0, 1, 2)

        self.scan_stop_btn = QPushButton("停止扫频")
        self.scan_stop_btn.setObjectName("stop")
        self.scan_stop_btn.setEnabled(False)
        self.scan_stop_btn.clicked.connect(self.on_scan_stop)
        layout.addWidget(self.scan_stop_btn, 2, 2, 1, 2)

        self.export_btn = QPushButton("导出 CSV")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.on_export_csv)
        layout.addWidget(self.export_btn, 3, 0, 1, 4)

        box.setLayout(layout)
        return box

    def _build_monitor_bar(self):
        """门限与 S 表采用同一单位，区分定频监听和扫频告警。"""
        bar = QWidget()
        row = QHBoxLayout(bar)
        bar.setObjectName("toolbar")
        bar.setAttribute(Qt.WA_StyledBackground)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(10)
        self.loop_box = QCheckBox("循环扫频")
        self.interval = QSpinBox()
        self.interval.setRange(1, 3600)
        self.interval.setValue(3)
        self.interval.setSuffix(" 秒")
        self.loop_box.toggled.connect(self._loop_changed)
        self.live_alert = QCheckBox("定频告警")
        self.scan_alert = QCheckBox("候选台告警")
        self.seek = QCheckBox("越限停听 5 秒")
        self.seek.setToolTip("每段连续达到门限的频点停听一次，黑名单频点跳过")
        self.alert_level = QSpinBox()
        self.alert_level.setRange(-54, 60)
        self.alert_level.setValue(-18)
        self.alert_level.setSuffix(" dB")
        self.alert_level.setToolTip("相对 S9，达到此强度时提醒")
        self.live_alert.toggled.connect(self._reset_alerts)
        self.scan_alert.toggled.connect(self._reset_alerts)
        self.alert_level.valueChanged.connect(self._reset_alerts)
        for widget in (self.loop_box, QLabel("轮间隔"), self.interval, self.live_alert,
                       self.scan_alert, self.seek, QLabel("门限"), self.alert_level):
            row.addWidget(widget)
        row.addStretch()
        return bar

    def _build_plot_group(self):
        """曲线、逐轮瀑布及连接诊断共用图表区域。"""
        self.tabs = QTabWidget()
        self.replay_btn = QPushButton("逐点回放")
        self.replay_btn.setEnabled(False)
        self.replay_btn.clicked.connect(self._toggle_replay)
        self.tabs.setCornerWidget(self.replay_btn)
        self.plot = ScanPlotWidget()
        self.waterfall = WaterfallWidget()
        for chart, title in ((self.plot, "扫频曲线"), (self.waterfall, "瀑布图")):
            chart.tune_requested.connect(self._listen)
            chart.setToolTip("双击有效采样点回听")
            self.tabs.addTab(chart, title)
        self.history = ScanHistory()
        self.history.blocked_changed.connect(self._refresh_candidates)
        self.tabs.addTab(self.history, "趋势与黑名单")
        self.diagnostics = QPlainTextEdit()
        self.diagnostics.setReadOnly(True)
        self.diagnostics.setMaximumBlockCount(300)
        self.tabs.addTab(self.diagnostics, "连接诊断")
        self._diagnose(f"CAT 服务 {HOST}:{PORT}  串口速率 {BAUD} baud")
        for path in (RIGCTL, RIGCTLD):
            self._diagnose(f"{path.name}  {'已找到' if path.is_file() else '缺失'}  {path}")
        return self.tabs

    def _diagnose(self, message):
        self.diagnostics.appendPlainText(f"[{datetime.now():%H:%M:%S}] {message}")

    def _reset_alerts(self):
        """改变监听条件后重新判断首次越限。"""
        self.alerted.clear()
        self.live_alert_hz = None

    def _notify(self, text):
        """同一轮的多个新信号合并成一次提示。"""
        self.log(f"信号告警 · {text}")
        QApplication.beep()
        QApplication.alert(self, 3000)

    def _check_peaks(self, peaks):
        if not self.scan_alert.isChecked():
            return
        active = {mhz for mhz, db in peaks if db >= self.alert_level.value()}
        new = active - self.alerted
        self.alerted = active
        if new:
            labels = [f"{mhz:.3f} MHz ({db:+g} dB)" for mhz, db in peaks if mhz in new]
            self._notify(f"{len(new)} 个新候选台，" + "、".join(labels[:5]))

    def _build_log_group(self):
        """日志面板。"""
        box = QWidget()
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(500)
        layout = QVBoxLayout()
        layout.addWidget(self.log_view)
        box.setLayout(layout)
        return box

    # ================= 日志 =================
    def log(self, msg: str):
        """在日志面板追加一条带时间戳的消息。"""
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{ts}] {msg}")
        self.activity.setText(f"{ts}    {msg}")
        self.activity.setToolTip(msg)
        # 保持滚动到底部
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ================= 连接流程 =================
    def _open_monitor(self):
        self.decoder.shutdown()
        self.recorder.shutdown()
        """按需初始化历史库和分析视图。"""
        from .noise_monitor import NoiseMonitor
        import sqlite3
        if self.monitor is None:
            try:
                self.monitor = NoiseMonitor(self)
            except (sqlite3.Error, OSError, ValueError) as exc:
                QMessageBox.warning(self, "无法打开测量记录", str(exc))
                return
        self.monitor.sync()
        self.monitor.show()
        self.monitor.raise_()
        self.monitor.activateWindow()

    def _enable_controls(self):
        """扫频独占电台，避免手动调频改变采样点。"""
        self.status_label.setProperty("online", self.connected)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        active = self.connected and not self.scanning
        for control in (self.freq_ctl, self.band_combo, self.mode_combo, self.ft8_combo,
                        self.atu_btn, self.att_btn, self.preamp_btn, self.nr_btn, self.nb_btn, self.scan_btn):
            control.setEnabled(active)
        for field in (self.scan_start, self.scan_end, self.scan_step, self.scan_settle):
            field.setEnabled(not self.scanning)
        self.scan_stop_btn.setEnabled(self.scanning)
        self.monitor_btn.setEnabled(not self.scanning)
        if self.monitor is not None:
            self.monitor.sync()
        self.review.set_busy(self.scanning)
        self.replay_btn.setEnabled(bool(self.last_scan_data) and not self.scanning)

    def on_connect_clicked(self):
        """串口探测和握手在后台完成。"""
        if self.radio is not None:
            self.connect_btn.setEnabled(False)
            self.connect_btn.setText("正在断开…")
            self.repeat_timer.stop()
            self.stop_requested = True
            self.radio.shutdown()
            return
        self.connect_btn.setText("取消连接")
        self.radio = RadioWorker(self)
        self.radio.message.connect(self.log)
        self.radio.diagnostic.connect(self._diagnose)
        self.radio.lost.connect(self._lost)
        self.radio.ready.connect(self._connected)
        self.radio.finished.connect(self._disconnected)
        self.radio.readings.connect(self._readings)
        self.radio.rx_sample.connect(self._receive_audio)
        self.radio.result.connect(self._result)
        self.radio.point.connect(self.plot.add_point)
        self.radio.scanned.connect(self._on_scan_finished)
        self.radio.start()

    def _connected(self):
        self.connected = True
        self.connect_btn.setText("断开连接")
        self.status_label.setToolTip("")
        self._enable_controls()

    def _lost(self, reason):
        """断线时取消本次循环，重连后只恢复轮询。"""
        self.repeat_timer.stop()
        self.stop_requested = True
        self.connected = self.scanning = False
        self._reset_alerts()
        self.connect_btn.setText("取消重连")
        self.status_label.setText("连接中断，正在重连…")
        self.status_label.setToolTip(reason)
        self._clear_readings()
        self._enable_controls()

    def _disconnected(self):
        """线程退出后才允许重新连接或销毁窗口。"""
        self.connected = self.scanning = False
        self.radio.deleteLater()
        self.radio = None
        self.connect_btn.setText("连接电台")
        self.connect_btn.setEnabled(True)
        self.status_label.setText("未连接")
        self.repeat_timer.stop()
        self._reset_alerts()
        self._clear_readings()
        self._enable_controls()
        if self.closing:
            self.close()

    def _clear_readings(self):
        """取消显示断线前的仪表数值。"""
        self.recorder.shutdown()
        if self.station.running:
            self.station.finish("连接中断，计划已停止")
        self.freq_ctl.set_frequency(0)
        self.band_combo.setCurrentIndex(-1)
        self.mode_combo.setCurrentIndex(-1)
        self.smeter.set_level(None)
        self.decoder.shutdown()
        self.setting_label.setText("--")
        self.power_label.setText("-- W")
        self.swr_label.setText("--")

    def _receive_audio(self, hz, mode, level, rx):
        """只有明确处于接收状态时才允许门限录音。"""
        if not rx:
            self.decoder.shutdown()
            self.recorder.shutdown()
        elif self.connected and not self.scanning and not self.closing:
            self.decoder.update_radio(hz,mode)
            self.recorder.update_radio(hz,mode,level)

    def _readings(self, readings):
        hz, mode, level, setting, watts, swr = readings
        self.freq_ctl.set_frequency(hz)
        self.status_label.setText(f"已连接  ·  {mode}  ·  {hz/1e6:.6f} MHz")
        self.mode_combo.setCurrentIndex(self.mode_combo.findText(mode))
        band = next((i for i, b in enumerate(BANDS)
                     if b.start_mhz <= hz / 1e6 <= b.end_mhz), -1)
        self.band_combo.setCurrentIndex(band)
        self.smeter.set_level(level)
        if not self.scanning:
            self.history.add_reading(hz, level)
        # 同频信号下降 2 dB 后才重新布防，抑制门限附近的抖动。
        measuring = self.monitor is not None and self.monitor.running
        if (self.live_alert.isChecked() and not self.scanning and not measuring
                and level is not None and not self.history.is_blocked(hz / 1e6)):
            limit = self.alert_level.value()
            if hz != self.live_alert_hz or level <= limit - 2:
                self.live_alert_hz = None
            if level >= limit and self.live_alert_hz is None:
                self.live_alert_hz = hz
                self._notify(f"{hz/1e6:.6f} MHz  {level:+g} dB")
        self.setting_label.setText("--" if setting is None else f"{setting:.0%}")
        self.power_label.setText("-- W" if watts is None else f"{watts:.1f} W")
        self.swr_label.setText("--" if swr is None else f"{swr:.2f}")

    def _submit(self, action, callback=None):
        if self.connected and not self.scanning and not self.closing:
            self.radio.submit(action, callback)

    def _result(self, callback, value, error):
        """在主线程处理命令结果。"""
        if error:
            self.log(f"命令失败，{error}")
        if callback:
            callback(value, error)

    def _tune(self, hz, mode=None):
        """频率和模式作为一个队列任务，读回验证模式。"""
        def tune(client):
            client.set_freq(hz)
            if mode:
                client.set_mode(mode)
                if client.get_mode()[0] != mode:
                    raise RigctlError(f"模式读回与 {mode} 不符")
        self._submit(tune)

    def on_ft8_selected(self, idx):
        if idx > 0:
            self._tune(round(FT8_FREQS[idx - 1][0] * 1e6), "USB")
            self.ft8_combo.setCurrentIndex(0)

    def on_atu_clicked(self):
        """仅报告命令响应，调谐结果以电台显示为准。"""
        self.atu_btn.setEnabled(False)

        def done(ok, error):
            self.atu_btn.setEnabled(self.connected and not self.scanning)
            if not error:
                self.log("ATU 命令已接受，请核对电台状态" if ok else "ATU 请求失败")
        self._submit(lambda client: client.tune_atu(), done)

    def _on_frontend_toggle(self, btn):
        """失败时回滚开关。"""
        value = btn._on_value if btn.isChecked() else 0
        level = btn._level_name
        btn.setEnabled(False)

        def done(_, error):
            btn.setEnabled(self.connected and not self.scanning)
            if error:
                btn.setChecked(not value)
        # 后端把降噪开关定义为功能，放大和衰减档位以 dB 表示。
        if level in ("NR", "NB"):
            self._submit(lambda client: client.set_func(level, bool(value)), done)
        else:
            self._submit(lambda client: client.set_level(level, value), done)

    # ================= 记忆频道 =================
    def _load_channels(self):
        """启动时加载已有频道到列表。"""
        for ch in self.store.channels:
            self._add_channel_item(ch)

    def _add_channel_item(self, ch):
        """把一条频道加入列表控件。"""
        item = QListWidgetItem(
            f"{ch['name']}  {ch['freq_hz']/1e6:.3f} MHz {ch['mode']}")
        item.setData(Qt.UserRole, ch["name"])
        self.channel_list.addItem(item)

    def on_channel_save(self):
        """保存当前频率/模式为频道。"""
        if not self.connected or self.scanning:
            return
        name, ok = QInputDialog.getText(self, "保存频道",
                                        "频道名称:", text="")
        if not ok or not name.strip():
            return
        name = name.strip()
        # 在队列内读取同一次快照，文件操作留在主线程。
        def save(snapshot, error):
            if error:
                return
            freq, mode = snapshot
            try:
                self.store.add(name, freq, mode)
            except OSError as exc:
                self.log(f"保存失败，{exc}")
                return
            self.channel_list.clear()
            self._load_channels()
            self.log(f"已保存频道 {name} {freq/1e6:.6f} MHz {mode}")
        self._submit(lambda client: (client.get_freq(), client.get_mode()[0]), save)

    def on_channel_load(self):
        """调取选中频道：跳转频率 + 模式。"""
        if not self.connected or self.scanning:
            return
        item = self.channel_list.currentItem()
        if not item:
            self.log("请先选择频道")
            return
        name = item.data(Qt.UserRole)
        ch = self.store.get(name)
        if not ch:
            return
        self._tune(ch["freq_hz"], ch["mode"])

    def on_channel_delete(self):
        """删除选中频道。"""
        item = self.channel_list.currentItem()
        if not item:
            self.log("请先选择频道")
            return
        name = item.data(Qt.UserRole)
        try:
            self.store.remove(name)
        except OSError as exc:
            self.log(f"删除失败，{exc}")
            return
        self.channel_list.clear()
        for ch in self.store.channels:
            self._add_channel_item(ch)
        self.log(f"已删除频道 {name}")

    # ================= 调谐 / 波段 / 模式 =================
    def on_tune_requested(self, hz):
        self._tune(hz)

    def _listen(self, hz, mode=None):
        """图表默认使用本轮模式，候选表允许指定模式。"""
        if not self.connected:
            self.log("回听前请连接电台")
        elif self.scanning:
            self.log("请先停止扫频再回听")
        else:
            self._tune(hz, mode or self.scan_mode)

    def _favorite(self, hz, mode):
        """离线历史记录也能收藏，覆盖同名频道前先确认。"""
        name, ok = QInputDialog.getText(self, "收藏候选台", "频道名称",
                                        text=f"{hz/1e6:.3f} MHz {mode}")
        name = name.strip()
        if not ok or not name:
            return
        if self.store.get(name) and QMessageBox.question(
                self, "同名频道", f"覆盖已有频道 {name}？") != QMessageBox.Yes:
            return
        try:
            self.store.add(name, hz, mode)
        except OSError as exc:
            self.log(f"收藏失败，{exc}")
            return
        self.channel_list.clear()
        self._load_channels()
        self.log(f"已收藏 {name}")

    def _history_loaded(self, data, label):
        """历史数据只用于展示与分析，不触发电台操作或告警。"""
        self.playback.stop()
        self.scan_mode = next((band.default_mode for band in BANDS
                               if band.start_mhz <= data[0][0] <= data[-1][0] <= band.end_mhz),
                              "USB")
        # 历史记录与实时电台互相独立，图表标明数据来源。
        self._display_scan(data, analyze_scan(data), f"历史记录   /   {label}")
        self.spectrum.add_scan(data)
        self.waterfall.add_scan(data)
        self.tabs.setCurrentWidget(self.plot)
        self.log(f"已载入 {label}，共 {len(data)} 点，回听默认模式 {self.scan_mode}")

    def _toggle_replay(self):
        """按频率顺序回放，长记录每帧显示一组点，最多约 16 秒。"""
        data = self.last_scan_data
        if self.scanning or not data:
            return
        if self.playback.isActive():
            self._display_scan(data, analyze_scan(data), self.replay_title)
            return
        self.tabs.setCurrentWidget(self.plot)
        self.plot.clear()
        self.replay_index = 0
        self.replay_btn.setText("结束回放")
        self.playback.start()

    def _replay_step(self):
        data = self.last_scan_data
        end = min(len(data), self.replay_index + (len(data) + 199) // 200)
        self.plot.add_points(data[self.replay_index:end], f"回放 {end}/{len(data)}")
        self.replay_index = end
        if end == len(data):
            self._display_scan(data, analyze_scan(data), self.replay_title)

    def on_band_changed(self, idx):
        band = BANDS[idx]
        self._tune(band.default_hz, band.default_mode)
        self.scan_start.setValue(band.start_mhz)
        self.scan_end.setValue(band.end_mhz)
        self.scan_step.setValue(100 if band.default_mode == "WFM" else 5)

    def on_mode_changed(self, idx):
        self._submit(lambda client: client.set_mode(MODES[idx]))

    def on_scan_clicked(self):
        """冻结本轮参数，在同一个 CAT 队列中执行整个扫描。"""
        if not self.connected or self.scanning:
            return
        start = round(self.scan_start.value() * 1e6)
        end = round(self.scan_end.value() * 1e6)
        if end < start:
            QMessageBox.warning(self, "参数错误", "结束频率不能小于起始频率")
            return
        self.playback.stop()
        self.replay_btn.setText("逐点回放")
        self.last_scan_data = None
        self.decoder.shutdown()
        self.recorder.shutdown()
        self.scanning = True
        self.stop_requested = False
        self.round_number = 0
        self.alerted.clear()
        self._enable_controls()
        self.export_btn.setEnabled(False)
        self.scan_mode = "WFM" if 88e6 <= start <= end <= 108e6 else self.mode_combo.currentText()
        self.scan_params = (start, end, self.scan_step.value() * 1000, self.scan_settle.value())
        self.review.set_scan([], analyze_scan([]), self.scan_mode)
        if self.tabs.currentWidget() not in (self.plot, self.waterfall):
            self.tabs.setCurrentWidget(self.plot)
        self._start_round()

    def _start_round(self):
        """每轮都通过原有队列采样，上一轮完成恢复后才计时。"""
        if not self.scanning or self.stop_requested or self.closing or not self.connected:
            return
        self.round_number += 1
        start, end, step, settle = self.scan_params
        self.plot.clear()
        self.radio.scan(start, end, step, settle, self.scan_mode,
                        self.alert_level.value() if self.seek.isChecked() else None,
                        self.history.blocked_snapshot())
        self.log(f"第 {self.round_number} 轮扫频 {start/1e6:.3f}–{end/1e6:.3f} MHz")

    def _loop_changed(self, enabled):
        if not enabled and self.repeat_timer.isActive():
            self.on_scan_stop()

    def on_scan_stop(self):
        """轮间停止不再等待线程回调，采样中停止则等恢复完毕。"""
        if not self.scanning:
            return
        self.stop_requested = True
        if self.station.running and self.station.timer.isActive():
            self.station.finish("观测已停止")
            return
        if self.repeat_timer.isActive():
            self.repeat_timer.stop()
            self.scanning = False
            self._enable_controls()
            self.log("已停止循环扫频")
        else:
            self.radio.cancel_scan.set()
            self.scan_stop_btn.setEnabled(False)
            self.log("正在停止扫频并恢复电台…")

    def _filtered(self, stats):
        """黑名单仅影响候选与提醒，不改变曲线原始强度和底噪。"""
        return dict(stats, peaks=[p for p in stats["peaks"] if not self.history.is_blocked(p[0])])

    def _refresh_candidates(self):
        self._reset_alerts()
        if self.last_scan_data and not self.scanning:
            self._display_scan(self.last_scan_data, analyze_scan(self.last_scan_data), self.replay_title)

    def _display_scan(self, data, stats, title):
        """实测和历史文件共用相同的曲线、表格和导出数据。"""
        self.playback.stop()
        self.replay_title = title
        self.replay_btn.setText("逐点回放")
        self.replay_btn.setEnabled(bool(data) and not self.scanning)
        self.last_scan_data = data
        self.export_btn.setEnabled(bool(data))
        stats = self._filtered(stats)
        self.plot.plot_scan(data, title, threshold_db=stats["thresholds"], peaks=stats["peaks"])
        self.review.set_scan(data, stats, self.scan_mode)

    def _on_scan_finished(self, data, stats, status):
        """保留中止前的采样点，只有完整轮次参与瀑布图和告警。"""
        stats = self._filtered(stats)
        valid = sum(level is not None for _, level in data)
        self.log(f"扫频{status}，有效 {valid}/{len(data)} 点，候选峰 {len(stats['peaks'])} 个")
        if data:
            self._display_scan(data, stats, f"{data[0][0]:.3f}–{data[-1][0]:.3f} MHz")
        elif self.last_scan_data:
            self._display_scan(self.last_scan_data, analyze_scan(self.last_scan_data), "上一轮")
        if data and not valid:
            self.log("所有强度读数均缺失，无法判定信号")
        if status == "完成" and valid:
            self.spectrum.add_scan(data)
            self.waterfall.add_scan(data)
            self._check_peaks(stats["peaks"])
        if self.station.running:
            self.station.complete(data,status)
            return
        if status == "完成" and valid:
            if self.loop_box.isChecked() and not self.stop_requested and not self.closing:
                self.repeat_timer.start(self.interval.value() * 1000)
                return
        self.scanning = False
        self._enable_controls()

    def on_export_csv(self):
        """导出最近一次扫频结果为 CSV。"""
        if not self.last_scan_data:
            self.log("还没有扫频数据可导出")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出扫频结果", "scan.csv", "CSV 文件 (*.csv)")
        if not path:
            return
        try:
            lines = ["频率(MHz),强度(dB 相对 S9)"]
            for mhz, level in self.last_scan_data:
                val = "" if level is None else f"{level:.1f}"
                lines.append(f"{mhz:.3f},{val}")
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write("\n".join(lines))
            self.log(f"已导出 {len(self.last_scan_data)} 点到 {path}")
        except OSError as e:
            self.log(f"导出失败: {e}")

    # ================= 模拟 / 清理 =================
    def _simulate(self):
        """模拟模式：假数据跑通界面。"""
        self.log("模拟模式：使用假数据")
        self.status_label.setText("模拟模式")
        self.connect_btn.setEnabled(False)
        self.freq_ctl.set_frequency(14_200_000)
        self.smeter.set_level(-45)
        self._sim_timer = QTimer(self)
        self._sim_timer.timeout.connect(self._sim_tick)
        self._sim_timer.start(500)

    def _sim_tick(self):
        """模拟数据定时器。"""
        import random
        hz = self.freq_ctl._freq_hz + random.choice([-5, 0, 5]) * 1000
        self.freq_ctl.set_frequency(hz)
        level = -50 + random.random() * 60
        self.smeter.set_level(level)

    def closeEvent(self, event):
        """异步等待恢复与断开，避免销毁运行中的 QThread。"""
        self.recorder.shutdown()
        self.station.timer.stop()
        self.decoder.shutdown()
        if self.radio is not None:
            self.closing = True
            if self.monitor is not None:
                self.monitor.stop()
            self.repeat_timer.stop()
            self.setEnabled(False)
            self.radio.shutdown()
            event.ignore()
            return
        event.accept()
