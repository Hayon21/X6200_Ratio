@echo off
rem X6200 离线看板启动脚本（双击即可用，无需 AI/MCP）
rem 使用 Python 3.8（已装 PyQt5 + matplotlib）
rem 用 -m 方式启动：任意 cwd 都能正确解析 app 包，避免相对导入问题
cd /d "%~dp0"
python -m app.main
if errorlevel 1 pause
