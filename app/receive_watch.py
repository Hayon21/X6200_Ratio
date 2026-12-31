"""只读接收监测。请退出看板后运行 python -m app.receive_watch --seconds 3600 --interval 2"""
import argparse
import csv
import ctypes
import math
import os
import time
from datetime import datetime
from pathlib import Path

from .rigctl import RigctlClient, RigctlError
from .rigctl_manager import RigctldManager


class MemoryCounters(ctypes.Structure):
    """Windows PROCESS_MEMORY_COUNTERS 布局，兼容 32 位和 64 位 Python。"""
    _fields_ = [("size", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                ("peak", ctypes.c_size_t), ("working_set", ctypes.c_size_t),
                ("other", ctypes.c_size_t * 6)]


def working_set():
    """当前采集进程的常驻内存，单位 MiB。"""
    if os.name != "nt":
        return None
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    counters = MemoryCounters()
    counters.size = ctypes.sizeof(counters)
    if ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(kernel.GetCurrentProcess()), ctypes.byref(counters), counters.size):
        return round(counters.working_set / (1024 ** 2), 3)
    return None


def monitor(client, stream, seconds, interval):
    """逐行落盘，超时时跳过已过期的采样时刻，不连续补发请求。"""
    writer = csv.writer(stream)
    writer.writerow(["local_time", "frequency_hz", "mode", "width_hz", "strength_db_s9",
                     "ptt", "batch_ms", "watch_cpu_pct_one_core", "watch_rss_mib", "error"])
    previous = due = time.monotonic()
    cpu = time.process_time()
    end = due + seconds
    total = good = 0
    while due < end:
        time.sleep(max(0, due - time.monotonic()))
        start = time.monotonic()
        if start >= end:
            break
        stamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
        freq = mode = width = level = ptt = None
        error = ""
        try:
            freq = client.get_freq()
            mode, width = client.get_mode()
            level = client.get_strength()
            ptt = client.get_ptt()
            if level is None or ptt is None:
                error = "missing strength or PTT"
        except RigctlError as exc:
            error = str(exc)
            client.disconnect()
        now, used = time.monotonic(), time.process_time()
        load = round(100 * (used - cpu) / (now - previous), 3) if now > previous else None
        previous, cpu = now, used
        writer.writerow([stamp, freq, mode, width, level, None if ptt is None else int(ptt),
                         round(1000 * (now - start), 2), load, working_set(), error])
        stream.flush()
        total += 1
        good += not error
        due += interval * max(1, math.ceil((time.monotonic() - due) / interval))
    return good, total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=3600, help="采集时长，单位秒")
    parser.add_argument("--interval", type=float, default=2, help="采样周期，单位秒")
    parser.add_argument("--output", type=Path, help="新 CSV 路径，已有文件不会被覆盖")
    args = parser.parse_args()
    if not all(math.isfinite(v) and v >= 0.1 for v in (args.seconds, args.interval)):
        parser.error("时长和周期均需至少 0.1 秒")
    output = args.output or Path(datetime.now().strftime("receive-watch-%Y%m%d-%H%M%S.csv"))
    manager = RigctldManager()
    try:
        # 只使用本次启动的服务，避免把其他电台的读数记入本机日志。
        if manager.is_running():
            raise RigctlError("本地端口已占用，请先退出看板或其他 rigctld 实例")
        port = manager.detect_serial(print)
        if not port or not manager.start(port) or manager.serial != port:
            raise RigctlError("未能独占启动 X6200 服务")
        print(f"监测 {port}，保存到 {output}，Ctrl+C 停止", flush=True)
        with output.open("x", encoding="utf-8-sig", newline="") as stream:
            with RigctlClient(connect_now=False) as client:
                good, total = monitor(client, stream, args.seconds, args.interval)
        print(f"完整采样 {good}/{total}")
        if not good:
            raise RigctlError("没有完整采样，请检查日志")
    except KeyboardInterrupt:
        print("监测已中断，已写入的数据保留")
    except (OSError, RigctlError) as exc:
        parser.exit(1, f"{exc}\n")
    finally:
        if not manager.stop():
            parser.exit(1, "本次启动的服务未正常退出，请检查串口占用\n")


if __name__ == "__main__":
    main()
