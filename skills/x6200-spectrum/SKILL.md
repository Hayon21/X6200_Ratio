---
name: x6200-spectrum
description: Xiegu X6200 专用智能频谱。仅针对本机或相关接收记录。
---

# 智能频谱

目录 E:/IC_EDA_All/virtual_share/claude_project/ETC/X6200_Ratio。实机子命令前缀为 `python -m app.radio_cli`，看板入口为 `python -m app.main`。离线工作不连接电台。禁止争抢串口、发射、天调、驻波扫描和功率调整。未确认接收状态不调频。未经明确授权不得录音。

导入同网格扫描，进入频谱分析，比较极值平均、双标记与门限占用率，导出CSV。明确逐点扫频并非IQ。

区分历史与实测，给出文件路径，失败时说明已知状态及未完成操作。
