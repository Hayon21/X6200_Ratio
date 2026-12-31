---
name: x6200-profile
description: Xiegu X6200 专用接收场景。仅针对本机或相关接收记录。
---

# 接收场景

目录 E:/IC_EDA_All/virtual_share/claude_project/ETC/X6200_Ratio。实机子命令前缀为 `python -m app.radio_cli`，看板入口为 `python -m app.main`。离线工作不连接电台。禁止争抢串口、发射、天调、驻波扫描和功率调整。未确认接收状态不调频。未经明确授权不得录音。

使用save 英文名称保存频率模式带宽，检查profiles文件。按要求用restore 名称并验证读回。

区分历史与实测，给出文件路径，失败时说明已知状态及未完成操作。
