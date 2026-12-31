"""仅在手动启动后读取指定电台输入，按 UTC 时隙处理音频。"""
from datetime import datetime
from pathlib import Path
from time import time, monotonic
import tempfile
import wave
import numpy as np
from PyQt5.QtCore import QProcess, QTimer
from PyQt5.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QComboBox, QLabel,
                             QPushButton, QSpinBox, QPlainTextEdit, QFileDialog)
from . import recorder as sound
from ..cw import CwDecoder


class Decoder(QWidget):
    """与门限录音互斥，收发状态未知时立即停止。"""
    def __init__(self, recorder):
        super().__init__()
        self.rec = recorder
        self.audio = self.folder = self.station = None
        self.last = 0
        layout = QVBoxLayout(self)
        if sound.QAudio is None:
            layout.addWidget(QLabel("缺少 Qt Multimedia"))
            return
        layout.addWidget(QLabel("在录音与回放页选择电台输入。CW 请对准音调，FT8 请校准电脑时钟并使用 USB 模式。"))
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.kind = QComboBox()
        self.kind.addItems(["CW","FT8"])
        self.tone, self.speed = QSpinBox(), QSpinBox()
        for spin, low, high, val, unit in ((self.tone,200,2000,700," Hz"),(self.speed,5,45,18," WPM")):
            spin.setRange(low,high)
            spin.setValue(val)
            spin.setSuffix(unit)
        # 仅执行用户明确选取的解码器，避免误执行当前目录中的同名程序。
        self.exe = None
        self.pick = QPushButton("选择 jt9.exe")
        self.pick.clicked.connect(self.choose)
        self.button = QPushButton("开始实时解码")
        self.button.clicked.connect(self.toggle)
        clear = QPushButton("清空")
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumBlockCount(1000)
        clear.clicked.connect(self.out.clear)
        for w in (self.kind,self.tone,self.speed,self.pick,self.button,clear):
            bar.addWidget(w)
        self.status = QLabel("未采集")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(self.out)
        self.job = QProcess(self)
        self.job.finished.connect(self.results)
        self.job.errorOccurred.connect(self.failed)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.job.kill)
        self.timer = QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.read)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self,"选择可信 WSJT-X 安装中的 jt9.exe","","jt9.exe (jt9.exe)")
        if path and Path(path).name.lower()=="jt9.exe":
            self.exe = path
            self.status.setText(path)

    def update_radio(self,hz,mode):
        if self.audio and self.station != (hz,mode):
            self.shutdown()
        self.station = (hz,mode)
        self.last = monotonic()

    def toggle(self):
        if self.audio:
            self.shutdown()
            return
        dev = self.rec.input.currentData()
        if not dev or not self.station or monotonic()-self.last>4 or self.rec.arm.isChecked():
            self.status.setText("请先连接电台、确认接收、解除录音布防并选择电台输入")
            return
        self.ft8 = self.kind.currentText()=="FT8"
        if self.ft8 and (not self.exe or self.station[1]!="USB"):
            self.status.setText("FT8 需要 USB 模式和 WSJT-X 的 jt9.exe")
            return
        fmt = sound.QAudioFormat()
        fmt.setCodec("audio/pcm")
        fmt.setSampleSize(16)
        fmt.setSampleType(fmt.SignedInt)
        fmt.setByteOrder(fmt.LittleEndian)
        for rate,ch in ((48000,1),(48000,2),(12000,1),(44100,1),(44100,2)):
            fmt.setSampleRate(rate)
            fmt.setChannelCount(ch)
            if dev.isFormatSupported(fmt):
                break
        else:
            self.status.setText("输入不支持 PCM16")
            return
        if rate != 12000:
            try:
                from scipy.signal import resample_poly
                self.resample = resample_poly
            except ImportError:
                self.status.setText("重采样需要 scipy，请安装后重试")
                return
        self.rec.shutdown()
        self.rec.setEnabled(False)
        for w in (self.kind,self.tone,self.speed,self.pick):
            w.setEnabled(False)
        self.cw = CwDecoder(self.tone.value(), self.speed.value())
        self.rate,self.ch = rate,ch
        self.raw = self.pcm = b""
        self.audio = sound.QAudioInput(dev,fmt,self)
        self.stream = self.audio.start()
        if self.stream is None:
            self.shutdown()
            self.status.setText("无法打开指定音频设备")
            return
        self.slot = (int(time())//15+1)*15
        self.skip = max(0,round((self.slot-time())*12000))
        self.button.setText("停止解码")
        self.out.appendPlainText(f"{dev.deviceName()}  ·  {self.station[0]} Hz  ·  {self.kind.currentText()}")
        self.timer.start()

    def read(self):
        if not self.audio:
            return
        if monotonic()-self.last>4 or self.audio.error()!=sound.QAudio.NoError:
            self.shutdown()
            self.status.setText("音频或 CAT 中断，已停止")
            return
        self.raw += bytes(self.stream.readAll())
        # 整百毫秒分块，避免重采样时逐块取整造成时隙漂移。
        block = self.rate//10*self.ch*2
        n = len(self.raw)//block*block
        if not n:
            return
        x = np.frombuffer(self.raw[:n],'<i2').reshape(-1,self.ch).mean(axis=1)
        self.raw = self.raw[n:]
        db = 20*np.log10(max(1,np.max(np.abs(x)))/32768)
        if self.rate!=12000:
            x = self.resample(x,12000,self.rate)
        data = x.clip(-32768,32767).astype('<i2').tobytes()
        self.status.setText(f"{self.rec.input.currentText()}   ·   峰值 {db:.1f} dBFS")
        if not self.ft8:
            txt = self.cw.feed(data)
            if txt:
                self.out.moveCursor(self.out.textCursor().End)
                self.out.insertPlainText(txt)
            return
        cut = min(self.skip,len(data)//2)
        self.skip -= cut
        self.pcm += data[cut*2:]
        self.status.setText(self.status.text()+f"   ·   UTC {datetime.utcfromtimestamp(self.slot):%H:%M:%S}   {len(self.pcm)/24000:.1f}/15 s")
        if len(self.pcm)>=360000:
            self.decode(self.slot,self.pcm[:360000])
            self.slot += 15
            self.pcm = self.pcm[360000:]

    def decode(self,slot,pcm):
        """异步执行单时隙解码，结束即删除临时音频。"""
        if self.folder:
            self.out.appendPlainText("上一时隙仍在解码，跳过本次")
            return
        try:
            self.folder = tempfile.TemporaryDirectory()
            name = datetime.utcfromtimestamp(slot).strftime("%y%m%d_%H%M%S.wav")
            with wave.open(str(Path(self.folder.name)/name),"wb") as f:
                f.setparams((1,2,12000,0,"NONE","NONE"))
                f.writeframes(pcm)
            self.job.setWorkingDirectory(self.folder.name)
            self.job.start(self.exe,["-8",name])
            self.timeout.start(14000)
        except (OSError,wave.Error) as exc:
            self.out.appendPlainText(str(exc))
            self.cleanup()

    def failed(self,error):
        self.out.appendPlainText(self.job.errorString())
        if error==QProcess.FailedToStart:
            self.cleanup()

    def results(self,code,status):
        msg = bytes(self.job.readAllStandardOutput()).decode(errors="replace").strip()
        err = bytes(self.job.readAllStandardError()).decode(errors="replace").strip()
        self.out.appendPlainText(msg or err or ("未检出报文" if not code else f"jt9 返回 {code}"))
        self.cleanup()

    def cleanup(self):
        self.timeout.stop()
        if self.folder:
            self.folder.cleanup()
            self.folder = None

    def shutdown(self):
        self.station = None
        if not self.audio:
            return
        self.timer.stop()
        self.audio.stop()
        self.audio.deleteLater()
        self.audio = self.stream = None
        self.raw = self.pcm = b""
        if self.job.state():
            self.job.kill()
            self.job.waitForFinished(1500)
        self.rec.setEnabled(True)
        for w in (self.kind,self.tone,self.speed,self.pick):
            w.setEnabled(True)
        self.button.setText("开始实时解码")
        self.status.setText("已停止")
