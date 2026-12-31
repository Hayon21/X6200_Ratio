"""管理本地 rigctld，复用已有服务，仅停止自己启动的进程。"""
import subprocess
import time
from threading import Event
from typing import Callable, Optional

from .config import (RIGCTLD, RIGCTL, X6200_MODEL, BAUD, PORT, HOST,
                     HAMLIB_BIN, DETECT_COMS, DETECT_TIMEOUT_S)
from .rigctl import RigctlClient, RigctlError


class RigctldManager:
    """负责检测串口、启动/停止 rigctld、一键连接验证。"""

    def __init__(self):
        self.cancel = Event()
        self._process = None
        self.serial = None   # 记录当前串口

    # ---------- 状态查询 ----------
    def is_running(self) -> bool:
        """检查 rigctld 是否监听 4532 端口。"""
        try:
            # 某些 Windows 版本的 rigctld 遇到空连接会阻塞后续请求。
            # 仅检查同一行的本地地址及监听状态，避免探测连接干扰服务。
            result = subprocess.run(
                ["netstat", "-an", "-p", "tcp"], capture_output=True, timeout=3,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            addresses = {f"{HOST}:{PORT}", f"0.0.0.0:{PORT}"}
            for line in result.stdout.decode("ascii", errors="ignore").splitlines():
                fields = line.split()
                if len(fields) >= 4 and fields[1] in addresses and fields[3] == "LISTENING":
                    return True
            return False
        except (OSError, subprocess.TimeoutExpired):
            return False

    # ---------- 串口检测 ----------
    def detect_serial(self, progress_cb: Optional[Callable[[str], None]] = None) -> Optional[str]:
        """遍历串口，找到能读回频率的 CAT 口。

        CH342 双串口优先检测常用 CAT 口 COM4，使用子进程超时限制等待。
        """
        for com in self._ordered_coms():
            if self.cancel.is_set():
                return None
            if progress_cb:
                progress_cb(f"检测 {com}...")
            try:
                proc = subprocess.run(
                    [str(RIGCTL), "-m", str(X6200_MODEL), "-r", com,
                     "-s", str(BAUD),
                     # 本机 rigctl 命令行使用短命令读频，长命令可能成功退出却无输出。
                     "f"],
                    capture_output=True, timeout=DETECT_TIMEOUT_S + 1.0,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    cwd=str(HAMLIB_BIN),   # 关键：rigctl.exe 依赖同目录 DLL，须在该目录运行
                )
                freq = proc.stdout.decode("ascii", errors="replace").strip()
                if proc.returncode == 0 and freq.isdigit() and int(freq) > 0:
                    self.serial = com
                    if progress_cb:
                        progress_cb(f"找到 CAT 串口 {com} (频率 {freq} Hz)")
                    return com
            except subprocess.TimeoutExpired:
                continue
            except OSError as e:
                raise RigctlError(f"无法启动 rigctl: {e}") from None
        return None

    @staticmethod
    def _ordered_coms():
        """优先常用串口，并包含系统已分配的高编号串口。"""
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
                ports = {winreg.EnumValue(key, index)[1].upper()
                         for index in range(winreg.QueryInfoKey(key)[1])}
        except (ImportError, OSError):
            ports = set()
        ports = ports or set(DETECT_COMS)
        return sorted(ports, key=lambda port: (port != "COM4", port != "COM3", port))

    def start(self, serial: str) -> bool:
        """直接保留子进程句柄，避免关闭时误停外部客户端的服务。"""
        if self.is_running():
            return True
        if self._process is not None and self._process.poll() is None:
            self.stop()
        try:
            self._process = subprocess.Popen(
                [str(RIGCTLD), "-m", str(X6200_MODEL), "-r", serial,
                 "-s", str(BAUD), "-T", HOST, "-t", str(PORT)],
                cwd=str(HAMLIB_BIN), creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError:
            return False
        for _ in range(25):
            if self._process.poll() is not None:
                return False
            if self.is_running():
                self.serial = serial
                return True
            if self.cancel.wait(0.2):
                break
        self.stop()
        return False

    def stop(self) -> bool:
        """仅停止本实例启动的服务。"""
        if self._process is None:
            return True
        try:
            if self._process.poll() is None:
                self._process.terminate()
                self._process.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return False
        self._process = None
        self.serial = None
        return True

    # ---------- 一键连接 ----------
    def connect(self, progress_cb: Optional[Callable[[str], None]] = None) -> tuple:
        """一键连接主流程。返回 (成功与否, 消息)。"""
        # 1) 若 rigctld 已运行，跳过串口检测（避免争串口）
        if self.is_running():
            if progress_cb:
                progress_cb("rigctld 已在运行，直接连接...")
        else:
            # 2) 检测串口
            if progress_cb:
                progress_cb("检测 CAT 串口...")
            serial = self.detect_serial(progress_cb)
            if not serial:
                return False, "未检测到 X6200 CAT 串口！请确认：① DEV 口连接 ② 电台开机 ③ CH342 驱动"
            # 3) 启动 rigctld
            if progress_cb:
                progress_cb(f"启动 rigctld ({serial})...")
            if self.cancel.is_set() or not self.start(serial):
                return False, f"rigctld 启动失败 (串口 {serial})"

        # 4) 验证频率
        if progress_cb:
            progress_cb(f"验证 {HOST}:{PORT} CAT 握手...")
        if self.cancel.is_set():
            return False, "连接已取消"
        started = time.monotonic()
        try:
            with RigctlClient(HOST, PORT) as client:
                freq = client.get_freq()
            if freq <= 0:
                return False, "rigctld 已启动但读频率失败，请检查串口"
            if progress_cb:
                elapsed = (time.monotonic() - started) * 1000
                progress_cb(f"读频握手成功，{freq} Hz，往返耗时 {elapsed:.0f} ms")
            mhz = freq / 1_000_000.0
            return True, f"已连接 ({self.serial} @ {mhz:.3f} MHz)" if self.serial else \
                       f"已连接 @ {mhz:.3f} MHz"
        except RigctlError as e:
            return False, f"连接验证失败: {e}"


if __name__ == "__main__":
    # 冒烟测试：python -m app.rigctl_manager
    mgr = RigctldManager()
    ok, msg = mgr.connect(print)
    print("connect:", ok, msg)
