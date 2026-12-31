---
name: x6200-status
description: Xiegu X6200 专用电台状态。仅针对本机或相关接收记录。
---

# 电台状态

目录 E:/IC_EDA_All/virtual_share/claude_project/ETC/X6200_Ratio。实机子命令前缀为 `python -m app.radio_cli`，看板入口为 `python -m app.main`。离线工作不连接电台。禁止争抢串口、发射、天调、驻波扫描和功率调整。未确认接收状态不调频。未经明确授权不得录音。

运行status，展示Hz、模式、带宽、PTT和强度，缺项标未知。

区分历史与实测，给出文件路径，失败时说明已知状态及未完成操作。
