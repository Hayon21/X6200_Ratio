"""噪声监测记录与 CSV 导出。"""
import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from .config import ROOT


class NoiseStore:
    """一轮采样与其分析结果在同一事务保存，历史记录按采样时间排序。"""

    def __init__(self, path=ROOT / "noise-monitor.sqlite3"):
        self.path = Path(path)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS scans(
                id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, payload TEXT NOT NULL
            )""")

    def add(self, record):
        """保持完整的采样配置及缺测点，插入成功后返回记录号。"""
        payload = json.dumps(record, ensure_ascii=False, allow_nan=False)
        with closing(sqlite3.connect(self.path)) as db, db:
            cursor = db.execute("INSERT INTO scans(timestamp, payload) VALUES (?, ?)",
                                (record["timestamp"], payload))
            return cursor.lastrowid

    def records(self):
        """同秒写入的多条记录以自增编号作为次序。"""
        records = []
        with closing(sqlite3.connect(self.path)) as db:
            for key, payload in db.execute("SELECT id, payload FROM scans ORDER BY timestamp, id"):
                record = json.loads(payload)
                record["id"] = key
                record["data"] = [tuple(point) for point in record["data"]]
                records.append(record)
        return records


def export_csv(path, records, *, raw=False):
    """汇总表供电子表格分析，单轮原始点可直接用看板的历史导入功能读取。"""
    path = Path(path)
    if raw and len(records) != 1:
        raise ValueError("原始点导出需选择一条记录")
    # 同目录写好再替换，避免写入中断导致旧的 CSV 损坏。
    stream = NamedTemporaryFile("w", encoding="utf-8-sig", newline="", dir=path.parent,
                                delete=False)
    try:
        with stream:
            writer = csv.writer(stream)
            if raw:
                writer.writerow(["频率(MHz)", "强度(dB 相对 S9)"])
                writer.writerows(records[0]["data"])
            else:
                writer.writerow(["编号", "本地时间", "波段", "天线", "角度(°)", "USB", "电源",
                                 "起始(Hz)", "结束(Hz)", "步进(Hz)", "模式", "带宽(Hz)",
                                 "停留(s)", "底噪(dB 相对 S9)", "峰值(dB 相对 S9)",
                                 "峰值高出底噪(dB)", "候选峰数", "有效点数", "总点数",
                                 "等间隔候选(kHz 间距 / MHz 频率)", "备注"])
                for r in records:
                    values = [r.get(key) for key in (
                        "id", "timestamp", "band", "antenna", "angle", "usb", "power",
                        "start_hz", "end_hz", "step_hz", "mode", "width", "settle_s",
                        "floor", "peak", "contrast", "peaks", "valid")]
                    values.extend([len(r["data"]), format_combs(r), r.get("note", "")])
                    # 将可能被表格软件解释为公式的用户文本作为字面量保存。
                    writer.writerow("'" + v if isinstance(v, str) and
                                    v.lstrip().startswith(("=", "+", "-", "@")) else v
                                    for v in values)
        Path(stream.name).replace(path)
    finally:
        Path(stream.name).unlink(missing_ok=True)


def format_combs(record):
    """界面和导出共用相同的等间距候选频率格式。"""
    return "\n".join(
        f"{group['spacing_khz']:g} kHz / " +
        ", ".join(f"{mhz:.6f}" for mhz in group["frequencies"]) + " MHz"
        for group in record["combs"])
