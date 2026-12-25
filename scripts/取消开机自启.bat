@echo off
chcp 65001 >nul
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\小疯桌宠.lnk"
if exist "%LNK%" (
    del "%LNK%"
    echo 已取消开机启动。
) else (
    echo 当前没有设置开机启动。
)
pause
