"""记忆频道持久化：JSON 文件存储 (频率, 模式) 收藏。

文件位置：项目根目录下 channels.json，跨会话保留。
"""
import json
from pathlib import Path
from typing import List, Dict, Optional

from .config import ROOT

CHANNELS_FILE = ROOT / "channels.json"


class ChannelStore:
    """记忆频道存取。

    数据结构：{"channels": [{"name": str, "freq_hz": int, "mode": str}, ...]}
    """

    def __init__(self, path: Optional[Path] = None):
        self.path = path or CHANNELS_FILE
        self._channels: List[Dict] = self._load()

    # ---------- 读写 ----------
    def _load(self) -> List[Dict]:
        """从 JSON 加载，文件不存在/损坏则返回空列表。"""
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                return data.get("channels", [])
        except (json.JSONDecodeError, OSError):
            pass
        return []

    def _save(self, channels) -> None:
        """写入 JSON，原子化（先写临时文件再替换）。"""
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"channels": channels}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.path)
        # 磁盘替换成功后才更新内存，写入失败时保留原有收藏。
        self._channels = channels

    # ---------- 增删查 ----------
    def add(self, name: str, freq_hz: int, mode: str) -> None:
        """新增频道。重名则替换（同名覆盖）。"""
        channels = [c for c in self._channels if c["name"] != name]
        channels.append({"name": name, "freq_hz": freq_hz, "mode": mode})
        self._save(channels)

    def remove(self, name: str) -> None:
        """删除频道。"""
        channels = [c for c in self._channels if c["name"] != name]
        self._save(channels)

    def get(self, name: str) -> Optional[Dict]:
        """按名称取频道，不存在返回 None。"""
        for c in self._channels:
            if c["name"] == name:
                return c
        return None

    @property
    def channels(self) -> List[Dict]:
        """全部频道列表。"""
        return list(self._channels)

    def names(self) -> List[str]:
        """全部频道名称。"""
        return [c["name"] for c in self._channels]


if __name__ == "__main__":
    # 冒烟测试：python -m app.channel_store
    s = ChannelStore(Path("channels_test.json"))
    s.add("20m 主力", 14_200_000, "USB")
    s.add("FT8", 14_074_000, "USB")
    print("names:", s.names())
    print("get:", s.get("FT8"))
    s.remove("FT8")
    print("after remove:", s.names())
    # 清理测试文件
    Path("channels_test.json").unlink(missing_ok=True)
    print("OK")
