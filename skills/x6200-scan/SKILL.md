---
name: x6200-scan
description: Xiegu X6200 专用扫频找台。仅针对本机或相关接收记录。
---

# 扫频找台

目录 E:/IC_EDA_All/virtual_share/claude_project/ETC/X6200_Ratio。实机子命令前缀为 `python -m app.radio_cli`，看板入口为 `python -m app.main`。离线工作不连接电台。禁止争抢串口、发射、天调、驻波扫描和功率调整。未确认接收状态不调频。未经明确授权不得录音。

运行scan 起始Hz 结束Hz 步进Hz 模式。示例为scan 14000000 14350000 5000 USB。广播段用WFM。列出有效点与候选，最后status核对恢复。

区分历史与实测，给出文件路径，失败时说明已知状态及未完成操作。
