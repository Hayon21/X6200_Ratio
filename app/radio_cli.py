"""技能专用接收命令。只管理本进程启动的服务。"""
import argparse
import csv
import json
import re
import time
from datetime import datetime
from threading import Event

from .config import ROOT, MODES
from .rigctl import RigctlClient, RigctlError
from .rigctl_manager import RigctldManager
from .scan_analysis import iter_scan, analyze_scan


def validate(start, end, step, mode):
    """只允许单一接收频段，限制批量规模以避免误输入。"""
    if not any(a <= start <= end <= b for a, b in (
            (500000, 30000000), (50000000, 54000000),
            (88000000, 108000000), (108000000, 136000000))):
        raise ValueError("频率超出接收范围或跨段")
    if mode not in MODES or not 1 <= step <= 136000000 or (end-start)//step >= 10000:
        raise ValueError("模式、步进或点数不合法")
    if (mode == "WFM") != (88000000 <= start <= end <= 108000000):
        raise ValueError("广播段使用 WFM，其余频段禁用 WFM")
    if end > 108000000 and mode != "AM":
        raise ValueError("航空接收仅允许 AM")


def rx(client):
    if client.get_ptt() is not False:
        raise RigctlError("未确认接收状态")


class Receiver:
    """逐次写入前核实 PTT，禁止直接访问其他控制接口。"""
    def __init__(self, client):
        self.get_mode = client.get_mode
        self.get_freq = client.get_freq
        self.get_strength = client.get_strength
        self.get_ptt = client.get_ptt
        self.client = client

    def set_freq(self, hz):
        rx(self)
        self.client.set_freq(hz)

    def set_mode(self, mode, width=0):
        rx(self)
        self.client.set_mode(mode, width)


def run(args, client):
    radio = Receiver(client)
    rx(radio)
    hz = radio.get_freq()
    mode, width = radio.get_mode()
    info = dict(hz=hz, mode=mode, width=width, ptt=False)
    if args.action in ("status", "diagnose"):
        info["strength"] = radio.get_strength()
        if args.action == "diagnose":
            started = time.monotonic()
            info["samples"] = [radio.get_strength() for _ in range(5)]
            info["mean_ms"] = round((time.monotonic()-started)*200, 2)
        return info
    if args.action == "save":
        validate(hz, hz, 1, mode)
        args.path.parent.mkdir(exist_ok=True)
        with args.path.open("x", encoding="utf-8") as out:
            json.dump(info, out)
        return dict(path=str(args.path), **info)
    if args.action == "scan":
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = ROOT / f"scan-{args.mode.lower()}-{stamp}.csv"
        data = list(iter_scan(radio, args.start, args.end, args.step, .35, Event(), mode=args.mode))
        with path.open("x", newline="", encoding="utf-8") as out:
            csv.writer(out).writerows((round(f*1e6)/1000, d) for f, d in data)
        stats = analyze_scan(data)
        return dict(path=str(path), count=len(data), baseline=stats["baseline"], peaks=stats["peaks"])
    # 手动调谐成功时保留新频率；异常时尝试恢复。
    try:
        radio.set_freq(args.start)
        radio.set_mode(args.mode, args.width)
        time.sleep(1.6)
        current = radio.get_freq()
        actual, bandwidth = radio.get_mode()
        if current != args.start or actual != args.mode or (args.width and args.width != bandwidth):
            raise RigctlError("调谐读回不符")
        return dict(hz=current, mode=actual, width=bandwidth)
    except (Exception, KeyboardInterrupt):
        radio.set_freq(hz)
        radio.set_mode(mode, width)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action in ("status", "diagnose", "save", "restore", "scan", "tune"):
        sub = subs.add_parser(action)
        if action in ("save", "restore"):
            sub.add_argument("name")
        if action in ("scan", "tune"):
            sub.add_argument("start", type=int)
            if action == "scan":
                sub.add_argument("end", type=int)
                sub.add_argument("step", type=int)
            sub.add_argument("mode", type=str.upper, choices=MODES)
    args = parser.parse_args()
    manager = RigctldManager()
    try:
        args.width = 0
        if args.action in ("save", "restore"):
            if not re.fullmatch(r"[A-Za-z0-9_\u4e00-\u9fff-]{1,48}", args.name):
                raise ValueError("场景名称不合法")
            args.path = ROOT / "profiles" / ("rx-"+args.name+".json")
            if args.action == "restore":
                record = json.loads(args.path.read_text(encoding="utf-8"))
                args.start, args.mode, args.width = record["hz"], record["mode"], record["width"]
                if type(args.start) is not int or type(args.width) is not int or not 0 <= args.width <= 500000:
                    raise ValueError("场景参数不合法")
        if args.action in ("tune", "restore", "scan"):
            validate(args.start, getattr(args, "end", args.start), getattr(args, "step", 1), args.mode)
        if manager.is_running():
            raise RigctlError("服务已占用，请先退出看板")
        port = manager.detect_serial()
        if not port or not manager.start(port) or manager._process is None or manager._process.poll() is not None:
            raise RigctlError("无法独占启动 X6200 服务")
        with RigctlClient(connect_now=False) as client:
            print(json.dumps(dict(port=port, **run(args, client)), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, RigctlError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    finally:
        if manager._process is not None and not manager.stop():
            parser.exit(1, "未能释放服务\n")


if __name__ == "__main__":
    main()
