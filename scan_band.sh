#!/usr/bin/env bash
# 起止频率单位为 kHz，步进单位为 kHz。使用与看板相同的分析和恢复逻辑。
cd "$(dirname "$0")" || exit 1
exec python -m app.scan_cli band "$@"
