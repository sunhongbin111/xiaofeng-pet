@echo off
chcp 65001 >nul
set "ROOT=%~dp0.."
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\小疯桌宠.lnk"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%LNK%'); $s.TargetPath='%ROOT%\小疯桌宠.exe'; $s.WorkingDirectory='%ROOT%'; $s.WindowStyle=7; $s.Description='小疯桌宠'; $s.Save()"
echo 已加入开机启动：%LNK%
pause
