@echo off
chcp 65001 >nul
cd /d "%~dp0.."
if exist "小疯桌宠.exe" (
    start "" "小疯桌宠.exe"
    exit /b
)
if exist "runtime\pythonw.exe" (
    start "" "runtime\pythonw.exe" "main.py"
    exit /b
)
echo 没有找到运行环境，请先用安装器安装完整版。
pause
