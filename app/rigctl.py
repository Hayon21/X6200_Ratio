"""rigctl 通信层：通过 socket 直连 rigctld 网络协议 (端口 4532)。

v1 实现：TCP 直连 rigctld，发送 rigctld 网络命令（单字母，如 F/f/M/m/l/L），
解析 RPRT 响应。一次常驻连接复用，避免 subprocess 调 rigctl.exe 的管道编码问题，
也无进程开销。

rigctld 网络协议要点：
- 命令: 大写=设置，小写=查询（如 F 设频率 / f 查频率）
- 响应: "RPRT 0"=成功, 负数=错误; 数据行用 \\n 分隔
"""
import math
import re
import threading
import socket
from typing import Optional

from .config import HOST, PORT, CMD_TIMEOUT_S


class RigctlError(Exception):
    """rigctl 通信异常"""


class RigctlClient:
    """向 rigctld 发送命令并解析结果。

    Args:
        host: rigctld 地址（默认 127.0.0.1）。
        port: rigctld 端口（默认 4532）。
        allow_tx: 是否允许发射（默认关闭）。
    """

    def __init__(self, host=HOST, port=PORT, allow_tx=False, connect_now=True):
        self.host = host
        self.port = port
        self.allow_tx = allow_tx
        self._sock = None
        self._reader = None
        self._lock = threading.RLock()
        self._unsupported = set()
        if connect_now:
            self.connect()

    # ---------- 连接管理 ----------
    def connect(self) -> None:
        """建立 TCP 连接。失败抛 RigctlError。"""
        with self._lock:
            if self._sock is not None:
                return
            try:
                self._sock = socket.create_connection((self.host, self.port), timeout=3)
                self._sock.settimeout(CMD_TIMEOUT_S)
                self._reader = self._sock.makefile("rb")
                self._unsupported.clear()
            except OSError as e:
                self.disconnect()
                raise RigctlError(f"无法连接 rigctld ({self.host}:{self.port}): {e}") from None

    def disconnect(self) -> None:
        """同时关闭缓冲区和套接字，丢弃上一条命令的迟到响应。"""
        with self._lock:
            for stream in (self._reader, self._sock):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
            self._reader = self._sock = None
            self._unsupported.clear()

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.disconnect()

    # ---------- 底层命令 ----------
    def _cmd(self, command: str) -> str:
        """发送单条命令，返回去掉换行的原始响应文本。

        Args:
            command: 如 'f'（查频率）、'F 14074000'（设频率）。
        """
        if "\n" in command or "\r" in command:
            raise RigctlError("每次只能发送一条命令")
        # 简单协议按行分帧。模式查询需读取两行，错误响应始终只占一行。
        with self._lock:
            self.connect()
            if command in self._unsupported:
                raise RigctlError(f"电台不支持 {command}")
            try:
                self._sock.sendall((command + "\n").encode("ascii"))
                lines = []
                for _ in range(2 if command == "m" else 1):
                    raw = self._reader.readline(4096)
                    if not raw.endswith(b"\n"):
                        raise OSError("响应不完整或超长")
                    line = raw.decode("ascii", errors="replace").strip()
                    if line.startswith("RPRT"):
                        # 仅缓存“未实现”和“不可用”，通信故障仍允许重试。
                        if line in ("RPRT -4", "RPRT -11") and command.startswith(("l ", "t")):
                            self._unsupported.add(command)
                        if line != "RPRT 0" or command[0].islower():
                            raise RigctlError(f"命令 {command} 返回 {line}")
                        return line
                    if command[0].isupper():
                        raise OSError(f"设置命令响应异常 {line!r}")
                    lines.append(line)
                return "\n".join(lines)
            except OSError as e:
                self.disconnect()
                raise RigctlError(f"命令 {command} 通信失败: {e}") from None

    def get_freq(self) -> int:
        """只接受正频率，允许 Hamlib 返回小数格式的整赫兹。"""
        out = self._cmd("f")
        if not re.fullmatch(r"\d+(?:\.0+)?", out) or float(out) <= 0:
            raise RigctlError(f"get_freq 无法解析: '{out}'")
        return int(out.split(".")[0])

    def set_freq(self, hz: int) -> None:
        """设置频率 (Hz)。"""
        self._cmd(f"F {hz}")

    def get_mode(self) -> tuple:
        """返回模式、带宽，避免将缺失带宽当作默认值恢复。"""
        mode, width = self._cmd("m").split("\n")
        if not mode or not re.fullmatch(r"-?\d+", width):
            raise RigctlError(f"模式或带宽无效: {mode!r} {width!r}")
        return mode, int(width)

    def set_mode(self, mode: str, passband: int = 0) -> None:
        """协议要求显式发送带宽，0 表示默认带宽。"""
        self._cmd(f"M {mode} {passband}")

    def get_strength(self) -> Optional[float]:
        """读取相对 S9 的信号强度（dB）。"""
        return self.get_level("STRENGTH")

    def get_level(self, level: str) -> Optional[float]:
        """不可用或非有限的读数不参与显示和统计。"""
        try:
            value = float(self._cmd(f"l {level}"))
            return value if math.isfinite(value) else None
        except (RigctlError, ValueError):
            return None

    def get_ptt(self) -> Optional[bool]:
        """读取收发状态，区分接收、发射和未知状态。"""
        try:
            state = self._cmd("t")
        except RigctlError:
            return None
        return {"0": False, "1": True, "2": True, "3": True}.get(state)

    def get_power_setting(self) -> Optional[float]:
        """读取归一化功率设定，供界面换算百分比。"""
        value = self.get_level("RFPOWER")
        return value if value is not None and 0 <= value <= 1 else None

    def get_power(self) -> Optional[float]:
        """仅使用以瓦为单位的实测功率。"""
        value = self.get_level("RFPOWER_METER_WATTS")
        return value if value is not None and value >= 0 else None

    def get_swr(self) -> Optional[float]:
        """读取驻波比，忽略无效值。"""
        value = self.get_level("SWR")
        return value if value is not None and value >= 1 else None

    # ---------- 电平设置 / 功能触发 ----------
    def set_level(self, level: str, value) -> None:
        """设置电平/开关值（如 ATT、PREAMP、NR）。"""
        self._cmd(f"L {level} {value}")

    def set_func(self, func: str, state: bool) -> None:
        """设置功能开关（如 TUNER 调谐）。"""
        self._cmd(f"U {func} {1 if state else 0}")

    def tune_atu(self) -> bool:
        """触发内置天调 ATU 调谐，成功返回 True。

        X6200 内置天调：set_func TUNER=1 触发，调谐完成后自动回到 0。
        """
        try:
            self._cmd("U TUNER 1")
            return True
        except RigctlError:
            return False

    # ---------- 其它 ----------
    def get_info(self) -> str:
        """读取电台标识信息。"""
        return self._cmd("_")

    def set_ptt(self, state: bool) -> None:
        """发射开关。默认禁止；若 ALLOW_TX 关闭则抛异常拒绝。"""
        if not self.allow_tx:
            raise RigctlError("发射被禁用 (ALLOW_TX=False)，拒绝 PTT")
        self._cmd(f"T {'1' if state else '0'}")


if __name__ == "__main__":
    # 冒烟测试：python -m app.rigctl（需 rigctld 已在 4532 监听）
    c = RigctlClient()
    print("freq:", c.get_freq())
    print("mode:", c.get_mode())
    print("strength:", c.get_strength())
    c.disconnect()
