"""接收录音：仅手动布防后，在 CAT 越限时打开指定音频输入。"""
import json
import wave
from datetime import datetime
from time import monotonic

from PyQt5.QtCore import Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QComboBox,
                             QLabel, QPushButton, QSpinBox, QListWidget, QListWidgetItem)
try:
    from PyQt5.QtMultimedia import (QAudio, QAudioDeviceInfo, QAudioFormat,
                                    QAudioInput, QMediaPlayer, QMediaContent)
except ImportError:
    QAudio = None

from ..config import ROOT


class Recorder(QWidget):
    """每段最长两分钟，连续低于门限三秒或丢失轮询时停止。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.folder = ROOT / "recordings"
        self.audio = self.stream = self.writer = None
        self.player = None
        self.last = 0
        self.held = False
        layout = QVBoxLayout(self)
        if QAudio is None:
            layout.addWidget(QLabel("缺少 PyQt5.QtMultimedia，录音功能不可用。"))
            return
        layout.addWidget(QLabel("仅接收音频  ·  请先确认输入来自电台。越限后录音，低于门限 3 秒结束。"))
        row = QHBoxLayout()
        layout.addLayout(row)
        self.input = QComboBox()
        self.input.setMinimumWidth(130)
        self.input.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.refresh = QPushButton("刷新输入")
        self.refresh.clicked.connect(self._devices)
        self.limit = QSpinBox()
        self.limit.setRange(-54, 60)
        self.limit.setValue(-18)
        self.limit.setSuffix(" dB")
        self.arm = QPushButton("启用自动录音")
        self.arm.setCheckable(True)
        self.arm.toggled.connect(self._toggle)
        row.addWidget(self.input, 1)
        for w in (self.refresh, QLabel("门限"), self.limit, self.arm):
            row.addWidget(w)
        self.status = QLabel("未布防  ·  不会打开音频输入")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#45dfca")
        layout.addWidget(self.status)
        self.files = QListWidget()
        layout.addWidget(self.files, 1)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.play = QPushButton("播放选中")
        self.play.clicked.connect(self._play)
        self.files.itemDoubleClicked.connect(lambda _: self._play())
        self.stop = QPushButton("停止播放")
        self.stop.clicked.connect(self._stop_play)
        self.open = QPushButton("打开录音目录")
        self.open.clicked.connect(self._open)
        for w in (self.play, self.stop, self.open):
            controls.addWidget(w)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._tick)
        self._devices()
        self._list()

    def _devices(self):
        self.input.clear()
        self.input.addItem("选择电台音频输入…")
        # Windows 的两个后端可能重复列出同一输入，显示后端以便核对。
        for d in QAudioDeviceInfo.availableDevices(QAudio.AudioInput):
            self.input.addItem(d.deviceName() + " · " + d.realm(), d)

    def _toggle(self, on):
        if on and self.input.currentIndex() < 1:
            self.arm.setChecked(False)
            self.status.setText("请先选择电台音频输入")
            return
        self.arm.setText("解除布防" if on else "启用自动录音")
        for w in (self.input, self.limit, self.refresh, self.play):
            w.setEnabled(not on)
        self.held = False
        if on:
            self._stop_play()
            self.status.setText("已布防  ·  等待接收读数达到门限")
        else:
            self.status.setText("已解除布防")
            self._finish()

    def update_radio(self, hz, mode, level):
        """只响应新的接收读数；换频或切换模式立即分段。"""
        if QAudio is None or not self.arm.isChecked():
            return
        if self.audio and (hz, mode) != self.station:
            self._finish()
            self.held = False
        if level is None or not hz:
            return
        self.last = monotonic()
        if level < self.limit.value():
            self.held = False
            return
        self.hot = self.last
        if self.audio:
            self.meta["peak_db_s9"] = max(self.meta["peak_db_s9"], level)
        elif not self.held:
            try:
                self._start(hz, mode, level)
            except (OSError, RuntimeError, wave.Error) as exc:
                self.arm.setChecked(False)
                self.status.setText("无法录音 · " + str(exc))

    def _start(self, hz, mode, level):
        device = self.input.currentData()
        fmt = QAudioFormat()
        fmt.setSampleType(QAudioFormat.SignedInt)
        fmt.setSampleSize(16)
        fmt.setCodec("audio/pcm")
        fmt.setByteOrder(QAudioFormat.LittleEndian)
        # 先尝试单声道；不偷偷回退到系统默认麦克风。
        for rate, channels in ((48000, 1), (48000, 2), (44100, 1), (44100, 2), (12000, 1)):
            fmt.setChannelCount(channels)
            fmt.setSampleRate(rate)
            if device.isFormatSupported(fmt):
                break
        else:
            raise RuntimeError("输入不支持 16 位 PCM")
        stamp = datetime.now().astimezone()
        self.path = self.folder / stamp.strftime("%Y-%m-%d") / (stamp.strftime("%H%M%S-%f") + f"-{hz}.wav")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.station = (hz, mode)
        self.meta = dict(start=stamp.isoformat(), frequency_hz=hz, mode=mode,
                         device=self.input.currentText(), threshold_db_s9=self.limit.value(),
                         peak_db_s9=level, sample_rate=rate, channels=channels)
        self.audio = QAudioInput(device, fmt, self)
        self.stream = self.audio.start()
        if self.stream is None or self.audio.error() != QAudio.NoError:
            raise RuntimeError("无法打开指定输入，请检查权限和设备占用")
        self.writer = wave.open(str(self.path), "wb")
        self.writer.setparams((channels, 2, rate, 0, "NONE", "NONE"))
        self.started = monotonic()
        self.timer.start()

    def _tick(self):
        # 定期排空 Qt 缓冲，监控断线和磁盘错误。
        now = monotonic()
        try:
            if self.audio.error() != QAudio.NoError:
                raise RuntimeError("音频输入中断")
            self.writer.writeframesraw(bytes(self.stream.readAll()))
            elapsed = now - self.started
            self.status.setText(f"● 正在录音  ·  {self.station[0]/1e6:.6f} MHz   {elapsed:.1f} / 120 秒")
            if elapsed > 2 and not self.writer.getnframes():
                raise RuntimeError("未收到音频数据")
            if now - self.last > 4:
                self.arm.setChecked(False)
                self.status.setText("接收读数中断，已解除布防")
            elif elapsed >= 120 or now - self.hot >= 3:
                self.held = elapsed >= 120
                self._finish()
        except (OSError, RuntimeError, wave.Error) as exc:
            self.arm.setChecked(False)
            self.status.setText("录音中断 · " + str(exc))

    def _finish(self):
        self.timer.stop()
        if self.audio:
            self.audio.stop()
            self.audio.deleteLater()
            self.audio = self.stream = None
        if self.writer:
            writer, self.writer = self.writer, None
            try:
                self.meta["duration_s"] = round(writer.getnframes() / self.meta["sample_rate"], 3)
                writer.close()
                self.path.with_suffix(".json").write_text(
                    json.dumps(self.meta, ensure_ascii=False, indent=2), encoding="utf8")
                state = "仍在布防" if self.arm.isChecked() else "已解除布防"
                self.status.setText(f"{state}  ·  已保存 {self.path.name}")
                self._list()
            except (OSError, wave.Error) as exc:
                self.arm.setChecked(False)
                self.status.setText("归档失败 · " + str(exc))

    def _list(self):
        self.files.clear()
        for path in sorted(self.folder.glob("*/*.wav"), reverse=True):
            detail = ""
            try:
                m = json.loads(path.with_suffix(".json").read_text(encoding="utf8"))
                detail = f"   {m['mode']}   {m['duration_s']} 秒   峰值 {m['peak_db_s9']} dB"
            except (OSError, ValueError, KeyError, TypeError):
                pass
            item = QListWidgetItem(f"{path.parent.name}   {path.name}{detail}")
            item.setData(Qt.UserRole, str(path))
            self.files.addItem(item)
        self.files.setCurrentRow(0)

    def _open(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))
        except OSError as exc:
            self.status.setText(str(exc))

    def _play(self):
        item = self.files.currentItem()
        if not item or self.arm.isChecked():
            return
        if self.player is None:
            self.player = QMediaPlayer(self)
            self.player.error.connect(lambda _: self.status.setText(self.player.errorString()))
            self.player.stateChanged.connect(lambda state: self.status.setText(
                "正在播放" if state == QMediaPlayer.PlayingState else "播放已停止"))
        self.player.setMedia(QMediaContent(QUrl.fromLocalFile(item.data(Qt.UserRole))))
        self.player.play()

    def _stop_play(self):
        if self.player:
            self.player.stop()

    def shutdown(self):
        """主窗口退出、断线和扫频前释放音频设备。"""
        if QAudio is not None:
            self.arm.setChecked(False)
            self._stop_play()
