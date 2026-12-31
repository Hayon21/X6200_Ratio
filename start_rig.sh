#!/usr/bin/env bash
# ============================================================
# X6200 一键启动脚本
# 自动检测 X6200 的 CAT 串口 -> 启动 rigctld (端口 4532)
# 用法:
#   bash start_rig.sh           # 启动（自动检测串口）
#   bash start_rig.sh stop      # 停止 rigctld
#   bash start_rig.sh status    # 查看状态
#   bash start_rig.sh -p COM5   # 指定串口启动
# ============================================================

# ---------- 配置 ----------
HAMLIB_BIN="tools/hamlib/hamlib-w64-4.7.2/bin"
RIGCTLD="$HAMLIB_BIN/rigctld.exe"
RIGCTL="$HAMLIB_BIN/rigctl.exe"
X6200_MODEL=3091          # X6200 的 Hamlib 模型 ID
BAUD=19200                 # X6200 CAT 串口波特率 (SERIAL-B)
PORT=4532                  # rigctld 监听端口
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# ---------- 工具函数 ----------
say() { echo "[*] $*"; }
err() { echo "[!] $*"; }

# 检查端口 4532 是否已被占用(rigctld 是否在跑)
is_running() {
    netstat -an 2>/dev/null | grep -q ":${PORT}.*LISTEN"
    return $?
}

# 检测 X6200 CAT 串口:遍历 COM1-COM9, 找到能读回频率的串口
detect_serial() {
    say "正在检测 X6200 CAT 串口..."
    local freq
    for com in COM1 COM2 COM3 COM4 COM5 COM6 COM7 COM8 COM9; do
        freq=$(timeout 5 "$RIGCTL" -m $X6200_MODEL -r "$com" -s $BAUD f 2>/dev/null | tr -d '[:space:]')
        if [ -n "$freq" ] && echo "$freq" | grep -qE '^[0-9]+$'; then
            say "找到 CAT 串口: $com (频率 $freq Hz)"
            SERIAL="$com"
            return 0
        fi
    done
    err "未检测到 X6200 CAT 串口! 请确认:"
    err "  1) X6200 已通过 DEV 口连接电脑并开机"
    err "  2) CH342 驱动已安装 (设备管理器有 COM 口)"
    return 1
}

# ---------- 子命令 ----------
cmd_stop() {
    say "停止 rigctld..."
    powershell -NoProfile -Command "Get-Process rigctld -ErrorAction SilentlyContinue | Stop-Process -Force"
    sleep 1
    if is_running; then
        err "停止失败, 端口 $PORT 仍被占用"
    else
        say "rigctld 已停止"
    fi
}

cmd_status() {
    if is_running; then
        say "rigctld 正在运行 (端口 $PORT)"
        local freq
        freq=$("$RIGCTL" -m 2 -r "127.0.0.1:$PORT" f 2>/dev/null | tr -d '[:space:]')
        if [ -n "$freq" ] && echo "$freq" | grep -qE '^[0-9]+$'; then
            say "✅ X6200 当前频率: $freq Hz"
        else
            err "rigctld 运行中但读频率失败"
        fi
    else
        say "rigctld 未运行"
    fi
}

cmd_start() {
    # 若已运行则提示
    if is_running; then
        err "rigctld 已在运行 (端口 $PORT)。如需重启请先: bash start_rig.sh stop"
        return 1
    fi

    # 指定串口 or 自动检测
    if [ -n "$ARG_COM" ]; then
        SERIAL="$ARG_COM"
        say "使用指定串口: $SERIAL"
    else
        detect_serial || return 1
    fi

    # 手动指定串口时仅接受 Windows 串口名。
    if [[ ! "$SERIAL" =~ ^[Cc][Oo][Mm][0-9]+$ ]]; then
        err "串口名无效"
        return 1
    fi
    say "启动 rigctld (模型 $X6200_MODEL, 串口 $SERIAL, $BAUD baud, 端口 $PORT)..."
    # 用 PowerShell Start-Process 启动, 使其脱离当前 shell 独立运行
    powershell -NoProfile -Command "Start-Process -FilePath '$RIGCTLD' -ArgumentList '-m','$X6200_MODEL','-r','$SERIAL','-s','$BAUD','-T','127.0.0.1','-t','$PORT' -WindowStyle Hidden"
    sleep 3

    if is_running; then
        say "rigctld 启动成功, 监听端口 $PORT"
        local freq
        freq=$("$RIGCTL" -m 2 -r "127.0.0.1:$PORT" f 2>/dev/null | tr -d '[:space:]')
        if [ -n "$freq" ] && echo "$freq" | grep -qE '^[0-9]+$'; then
            say "✅ 验证通过: X6200 当前频率 $freq Hz"
            say "Claude Code 现在可以通过 MCP 控制电台 (rigctl-mcp 连 127.0.0.1:$PORT)"
        else
            err "rigctld 已启动但读频率失败, 请检查串口是否正确"
        fi
    else
        err "rigctld 启动失败!"
        return 1
    fi
}

# ---------- 参数解析 ----------
ARG_COM=""
case "$1" in
    stop)   cmd_stop; exit $? ;;
    status) cmd_status; exit $? ;;
    -h|--help)
        say "用法: bash start_rig.sh [stop|status] [-p COMx]"
        exit 0 ;;
    -p|--port)
        ARG_COM="$2"
        cmd_start; exit $? ;;
    "")
        # 无参数: 默认启动
        cmd_start; exit $? ;;
    *)
        # 未知参数, 默认启动
        cmd_start; exit $? ;;
esac
