"""全局配置常量：路径、X6200 参数、波段表、模式表、步进等。

所有路径/参数集中在此，方便调试与替换（如 SIMULATE 模拟模式）。
"""
from dataclasses import dataclass
from pathlib import Path

# ---------- 路径 ----------
ROOT = Path(__file__).resolve().parent.parent
HAMLIB_BIN = ROOT / "tools/hamlib/hamlib-w64-4.7.2/bin"
RIGCTLD    = HAMLIB_BIN / "rigctld.exe"
RIGCTL     = HAMLIB_BIN / "rigctl.exe"

# ---------- X6200 参数 ----------
X6200_MODEL = 3091    # Hamlib 模型 ID（直连电台用）
NET_MODEL   = 2       # 连 rigctld 网络端口用的模型 ID（-m 2）
BAUD        = 19200   # X6200 CAT 串口波特率
HOST        = "127.0.0.1"
PORT        = 4532    # rigctld 监听端口

# 串口检测参数（超时放宽到 3s，避免 X6200 首次握手慢导致漏检）
DETECT_COMS      = [f"COM{i}" for i in range(1, 10)]
DETECT_TIMEOUT_S = 3.0

# 命令超时（每次 subprocess 调用）
CMD_TIMEOUT_S = 2.0

# 模拟模式：无电台时置 True，用假数据跑通 GUI/图表
SIMULATE = False

# 发射硬开关：默认关闭，v1 不提供发射按钮
ALLOW_TX = False


@dataclass(frozen=True)
class Band:
    """波段定义：名称、起止频率(MHz)、默认频率(Hz)、默认模式"""
    name: str
    start_mhz: float
    end_mhz: float
    default_hz: int
    default_mode: str


# ---------- 波段快捷映射表 ----------
BANDS = [
    Band("160m",   1.800,  2.000,   1_900_000, "LSB"),
    Band("80m",    3.500,  4.000,   3_750_000, "LSB"),
    Band("40m",    7.000,  7.300,   7_150_000, "LSB"),
    Band("20m",   14.000, 14.350,  14_200_000, "USB"),
    Band("15m",   21.000, 21.450,  21_250_000, "USB"),
    Band("10m",   28.000, 29.700,  28_500_000, "USB"),
    Band("6m",    50.000, 54.000,  50_125_000, "USB"),
    Band("FM广播", 88.000,108.000, 100_000_000, "WFM"),
]

# ---------- 模式映射 ----------
# 显示名 -> Hamlib 模式字符串（\set_mode 使用）
MODES = ["USB", "LSB", "CW", "AM", "FM", "WFM"]

# ---------- FT8 常用频率预设 (MHz, USB) ----------
# WSJT-X 标准 FT8 频段中心频率
FT8_FREQS = [
    (1.840, "160m"),
    (3.573, "80m"),
    (7.074, "40m"),
    (10.136, "30m"),
    (14.074, "20m"),
    (18.100, "17m"),
    (21.074, "15m"),
    (24.915, "12m"),
    (28.074, "10m"),
    (50.313, "6m"),
]

# ---------- 步进档位（Hz） ----------
STEP_CHOICES_HZ = [10, 50, 100, 500, 1000, 5000, 10000, 50000, 100000]

# ---------- 轮询 / 扫频参数 ----------
POLL_INTERVAL_MS = 500          # S 表/频率轮询周期
SCAN_SETTLE_S    = 0.3          # 扫频每点停留（默认）

# Hamlib 强度以 S9 为零点，单位为 dB。
S_METER_MIN_DB = -54.0
S_METER_MAX_DB = 60.0
