"""单线程串行执行连接、轮询、控制命令和扫频。"""
from queue import Empty, Queue
from contextlib import closing
from threading import Event, Lock
from time import monotonic

from PyQt5.QtCore import QThread, pyqtSignal

from .config import HOST, PORT, POLL_INTERVAL_MS
from .rigctl import RigctlClient, RigctlError
from .rigctl_manager import RigctldManager
from .scan_analysis import analyze_scan, iter_scan


class RadioWorker(QThread):
    """只有 run 所在线程能访问 CAT 客户端，界面通过队列提交任务。"""

    message = pyqtSignal(str)
    ready = pyqtSignal()
    lost = pyqtSignal(str)
    diagnostic = pyqtSignal(str)
    readings = pyqtSignal(object)
    rx_sample = pyqtSignal(int, str, object, bool)
    result = pyqtSignal(object, object, str)
    point = pyqtSignal(float, object)
    scanned = pyqtSignal(list, dict, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.commands = Queue()
        self.closing = Event()
        self.cancel_scan = Event()
        self._gate = Lock()
        self._online = False

    def submit(self, action, callback=None):
        """回调只在界面线程执行，避免跨线程操作控件。"""
        with self._gate:
            if self._online and not self.closing.is_set():
                self.commands.put((action, callback))

    def _offline(self):
        """和入队共用一把锁，避免断线前的调谐命令在重连后执行。"""
        with self._gate:
            self._online = False
            while True:
                try:
                    self.commands.get_nowait()
                except Empty:
                    break

    def shutdown(self):
        """唤醒等待中的线程，正在扫频时先让生成器恢复电台。"""
        self.closing.set()
        self.cancel_scan.set()
        self.commands.put(None)

    def scan(self, start, end, step, settle, mode=None, limit=None, blocked=()):
        """清除取消标志后再入队，保留用户立即点击停止的请求。"""
        self.cancel_scan.clear()

        def collect(client):
            data = []
            status = "完成"
            try:
                # 连续越限只停一次，取消时立即唤醒，关闭生成器会恢复原设置。
                held = False
                with closing(iter_scan(client, start, end, step, settle, self.cancel_scan,
                                       mode=mode)) as points:
                    for mhz, level in points:
                        data.append((mhz, level))
                        self.point.emit(mhz, level)
                        if limit is None or level is None:
                            continue
                        if level < limit:
                            held = False
                        elif not held and round(mhz * 1e6) not in blocked:
                            held = True
                            self.message.emit(f"自动搜台 {mhz:.6f} MHz，停听 5 秒")
                            if self.cancel_scan.wait(5):
                                break
                if self.cancel_scan.is_set():
                    status = "已取消"
            except (RigctlError, OSError, ValueError, RuntimeError) as exc:
                status = f"失败（{exc}）"
            self.scanned.emit(data, analyze_scan(data), status)

        self.submit(collect)

    def _poll(self, client):
        """设定值始终用比例表示，仅在确认发射时读取实际输出和驻波。"""
        hz = client.get_freq()
        mode, _ = client.get_mode()
        tx = client.get_ptt()
        level = client.get_strength()
        self.rx_sample.emit(hz, mode, level, tx is False)
        self.readings.emit((hz, mode, level, client.get_power_setting(),
                            client.get_power() if tx else None,
                            client.get_swr() if tx else None))

    def _progress(self, text):
        """同时输出简要日志和独立的链路诊断。"""
        self.diagnostic.emit(text)
        self.message.emit(text)

    def _serve(self, client):
        """串行执行命令，每次操作后先刷新状态，再处理下一条命令。"""
        while not self.closing.is_set():
            try:
                task = self.commands.get(timeout=POLL_INTERVAL_MS / 1000)
            except Empty:
                self._poll(client)
                continue
            if task is None or self.closing.is_set():
                return
            action, callback = task
            try:
                value = action(client)
                self.result.emit(callback, value, "")
            except (RigctlError, OSError, ValueError) as exc:
                self.result.emit(callback, None, str(exc))
            if not self.closing.is_set():
                self._poll(client)

    def run(self):
        """首次连接失败直接退出，仅对已建立过的连接执行可取消的退避重试。"""
        client = RigctlClient(connect_now=False)
        manager = RigctldManager()
        manager.cancel = self.closing
        connected_once = False
        attempt = 0
        while not self.closing.is_set():
            started = monotonic()
            try:
                self.diagnostic.emit(f"检查 rigctld 服务 {HOST}:{PORT}")
                ok, msg = manager.connect(self._progress)
                if self.closing.is_set():
                    return
                if not ok:
                    raise RigctlError(msg)
                client.connect()
                # 使用工作连接验证读数，避免仅凭服务端口开启就放行控制。
                self._poll(client)
                if self.closing.is_set():
                    return
                elapsed = (monotonic() - started) * 1000
                self.diagnostic.emit(f"握手及首次轮询完成，耗时 {elapsed:.0f} ms")
                self._progress("重连成功，" + msg if connected_once else msg)
                with self._gate:
                    self._online = True
                connected_once = True
                attempt = 0
                self.ready.emit()
                self._serve(client)
                return
            except (RigctlError, OSError, ValueError) as exc:
                self._offline()
                if self.closing.is_set():
                    return
                if not connected_once:
                    self._progress(f"连接失败，{exc}")
                    return
                if attempt == 0:
                    self.lost.emit(str(exc))
                    self._progress(f"电台掉线，{exc}")
                else:
                    self._progress(f"第 {attempt} 次重连失败，{exc}")
            finally:
                self._offline()
                client.disconnect()
                manager.stop()  # 仅清理本实例启动的服务，释放已拔出的串口
            delay = min(2 ** min(attempt, 4), 15)
            attempt += 1
            self.diagnostic.emit(f"{delay} 秒后尝试第 {attempt} 次重连")
            if self.closing.wait(delay):
                return
