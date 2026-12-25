@echo off
chcp 65001 >nul
set "ROOT=%~dp0.."
cd /d "%ROOT%"
set PATH=%ROOT%\bin;%PATH%
set HF_ENDPOINT=https://hf-mirror.com
echo 正在用克隆音色生成台词（首次每句约 1-2 分钟，生成过的会跳过）…
echo.
if "%~1"=="" (
    "%ROOT%\dev\voice_env\Scripts\python.exe" "%ROOT%\tools\build_voice.py"
) else (
    "%ROOT%\dev\voice_env\Scripts\python.exe" "%ROOT%\tools\build_voice.py" %*
)
echo.
echo 完成，重启桌宠后生效。
pause
