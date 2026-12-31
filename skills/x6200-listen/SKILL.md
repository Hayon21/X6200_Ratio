---
name: x6200-listen
description: Xiegu X6200 专用候选回听。仅针对本机或相关接收记录。
---

# 候选回听

目录 E:/IC_EDA_All/virtual_share/claude_project/ETC/X6200_Ratio。实机子命令前缀为 `python -m app.radio_cli`，看板入口为 `python -m app.main`。离线工作不连接电台。禁止争抢串口、发射、天调、驻波扫描和功率调整。未确认接收状态不调频。未经明确授权不得录音。

在自动观测台筛选已有扫频，排除blocked-frequencies.json中整数Hz。明确要求回听再选择候选并调谐。

区分历史与实测，给出文件路径，失败时说明已知状态及未完成操作。
