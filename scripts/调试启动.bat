@echo off
chcp 65001 >nul
cd /d "%~dp0.."
echo 控制台模式启动，能看到报错信息（关窗口即退出）
if exist "runtime\python.exe" (
    "runtime\python.exe" main.py
) else (
    python main.py
)
echo.
echo ==== 程序已退出 ====
pause
