"""流式 CW 解码，输入 12 kHz、单声道、小端有符号 16 位 PCM。"""
import numpy as np


_CODES = dict(zip(
    (".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. "
     "--.- .-. ... - ..- ...- .-- -..- -.-- --.. "
     "----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----. "
     "-..-. ..--.. .-.-.- --..-- -...- .-.-. -....-").split(),
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/?.,=+-"))


class CwDecoder:
    """用指定音调做窄带相关检测，按给定发报速度切分点、划和间隔。"""

    def __init__(self, tone=700, wpm=20):
        if not 100 <= tone <= 5500 or not 3 <= wpm <= 80:
            raise ValueError("音调需在 100–5500 Hz，速度需在 3–80 WPM")
        # 每点约八次判定，最长窗口 24 ms。相关幅值与总能量比抑制宽带噪声。
        self.dot = 12000 * 1.2 / wpm
        self.hop = min(96, round(self.dot / 8))
        n = self.hop * 3
        window = np.hanning(n)
        self.kernel = window * np.exp(-2j * np.pi * tone * np.arange(n) / 12000) / window.sum()
        self.buf = b""
        self.peak = 0.
        self.on = False
        self.duration = 0
        self.code = ""
        self.word = False

    def feed(self, pcm):
        """仅返回新字符。保留不完整样本与重叠窗口，连续静音只输出一个空格。"""
        data = self.buf + bytes(pcm)
        x = np.frombuffer(data, dtype="<i2", count=len(data)//2).astype(float)
        result = []
        n = len(self.kernel)
        pos = 0
        while pos + n <= len(x):
            frame = x[pos:pos+n]
            pos += self.hop
            amp = abs(frame @ self.kernel)
            rms = np.sqrt((frame @ frame) / n)
            self.peak = max(amp, self.peak * .99)
            # 双门限减少包络边缘反复翻转。极低电平时按静音处理。
            key = amp > max(2., self.peak * (.18 if self.on else .32),
                            rms * (.19 if self.on else .26))
            if key != self.on:
                if self.on and self.duration >= self.dot * .35:
                    self.code = (self.code + ("-" if self.duration >= 2*self.dot else "."))[:8]
                self.on = key
                self.duration = 0
            self.duration += self.hop
            if not self.on:
                if self.code and self.duration >= 2*self.dot:
                    result.append(_CODES.get(self.code, "?"))
                    self.code = ""
                    self.word = True
                if self.word and self.duration >= 5*self.dot:
                    result.append(" ")
                    self.word = False
        self.buf = data[2*pos:]
        return "".join(result)
