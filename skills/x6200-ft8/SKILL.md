---
name: x6200-ft8
description: Xiegu X6200 专用数字接收解码。仅针对本机或相关接收记录。
---

# 数字接收解码

目录 E:/IC_EDA_All/virtual_share/claude_project/ETC/X6200_Ratio。实机子命令前缀为 `python -m app.radio_cli`，看板入口为 `python -m app.main`。离线工作不连接电台。禁止争抢串口、发射、天调、驻波扫描和功率调整。未确认接收状态不调频。未经明确授权不得录音。

读docs/audio-probe.zh.md，运行python -m app.audio_probe，按文档用--check验证WAV再调用可信jt9，区分解码与日志导入。

区分历史与实测，给出文件路径，失败时说明已知状态及未完成操作。
