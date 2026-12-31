"""只列举 Windows 音频输入，或使用可信的本地 jt9 解码现有 FT8 WAV。"""
import argparse
import ctypes
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave


class WaveInCaps(ctypes.Structure):
    """Windows WAVEINCAPSW，设备名称最长 31 个字符。"""
    _fields_ = [("mid", ctypes.c_uint16), ("pid", ctypes.c_uint16),
                ("version", ctypes.c_uint32), ("name", ctypes.c_wchar * 32),
                ("formats", ctypes.c_uint32), ("channels", ctypes.c_uint16),
                ("reserved", ctypes.c_uint16)]


def list_inputs():
    """只查询设备能力，不打开录音流。"""
    if sys.platform != "win32":
        print("仅在 Windows 下列举输入设备")
        return
    winmm = ctypes.WinDLL("winmm")
    for index in range(winmm.waveInGetNumDevs()):
        caps = WaveInCaps()
        error = winmm.waveInGetDevCapsW(index, ctypes.byref(caps), ctypes.sizeof(caps))
        print(index, caps.name if not error else f"读取失败 ({error})")


def validate_wav(path):
    """接受单时隙 PCM，检查实际数据长度，防止截断文件被当作完整采样。"""
    with wave.open(str(path), "rb") as src:
        if (src.getnchannels(), src.getframerate(), src.getsampwidth()) != (1, 12000, 2):
            raise ValueError("需要单声道 12000 Hz 16 位 PCM WAV")
        frames = src.getnframes()
        if not 12 * 12000 <= frames <= 15 * 12000:
            raise ValueError("需要单个 FT8 时隙的 12–15 秒音频")
        pcm = src.readframes(frames)
        if len(pcm) != 2 * frames:
            raise ValueError("WAV 数据截断")
        return pcm


def decode(exe, pcm):
    """隔离解码器输出文件，使用规范化文件名及静音补齐的 15 秒帧。"""
    with tempfile.TemporaryDirectory() as folder:
        name = "000101_000000.wav"
        with wave.open(str(Path(folder) / name), "wb") as out:
            out.setparams((1, 2, 12000, 0, "NONE", "NONE"))
            out.writeframes(pcm.ljust(360000, b"\0"))
        return subprocess.run([str(exe), "-8", name], cwd=folder,
                              stdin=subprocess.DEVNULL, timeout=60).returncode


def main():
    """默认仅探测，指定 WAV 才进入文件检查与可选解码。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", nargs="?", type=Path)
    parser.add_argument("--jt9", type=Path, help="可信的 WSJT-X jt9.exe 绝对路径")
    parser.add_argument("--check", action="store_true", help="只验证 WAV")
    args = parser.parse_args()
    # 禁止自动执行当前目录中同名程序，自动发现只用于显示。
    if args.wav is None:
        list_inputs()
        print("jt9 (PATH):", shutil.which("jt9") or "未找到")
        return 0
    try:
        pcm = validate_wav(args.wav)
        print(f"WAV OK: {len(pcm)/24000:.3f} s", flush=True)
        if args.check:
            return 0
        exe = args.jt9
        if not exe or not exe.is_absolute() or exe.name.lower() != "jt9.exe" or not exe.is_file():
            parser.error("请用 --jt9 指定可信的 jt9.exe 绝对路径")
        return decode(exe, pcm)
    except (OSError, ValueError, EOFError, wave.Error, subprocess.TimeoutExpired) as error:
        parser.error(f"处理失败 ({type(error).__name__}) {error}")


if __name__ == "__main__":
    sys.exit(main())
