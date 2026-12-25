# 打包完整绿色版 + installer.json
# 用法：pwsh -File scripts\build_release.ps1
$ErrorActionPreference = 'Stop'
$src = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $src 'VERSION') -Raw).Trim()
$out = Join-Path $src "release\小疯桌宠-$version"
$zip = Join-Path $src "release\XiaoFengPet-$version.zip"

if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Recurse -Force }
New-Item -ItemType Directory -Path $out -Force | Out-Null
foreach ($d in 'data', 'logs', 'docs', 'scripts', 'backup') {
    New-Item -ItemType Directory -Path (Join-Path $out $d) -Force | Out-Null
}
Copy-Item (Join-Path $src 'main.py'), (Join-Path $src 'VERSION'), (Join-Path $src 'README.md'), (Join-Path $src '小疯桌宠.exe') -Destination $out -Force
Copy-Item (Join-Path $src 'installer\小疯桌宠安装器.exe') $out -Force

foreach ($d in 'core', 'assets', 'bin', 'launcher') {
    robocopy (Join-Path $src $d) (Join-Path $out $d) /E /NFL /NDL /NJH /NJS /NP /XD __pycache__ | Out-Null
}
New-Item -ItemType Directory -Path (Join-Path $out 'tools') -Force | Out-Null
foreach ($f in 'web.py', 'cdp.py', 'gen_live_lines.py') {
    Copy-Item (Join-Path $src "tools\$f") (Join-Path $out "tools\$f") -Force
}
robocopy (Join-Path $src 'models\vosk-model-small-cn-0.22') (Join-Path $out 'models\vosk-model-small-cn-0.22') /E /NFL /NDL /NJH /NJS /NP | Out-Null

$exclude = @('pip', 'Scripts', 'Doc', 'include', 'tcl', '__pycache__')
$rc = @((Join-Path $src 'runtime'), (Join-Path $out 'runtime'), '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XF', '*.pdb', '/XD') + $exclude
& robocopy @rc | Out-Null

Copy-Item (Join-Path $src 'scripts\*.bat') (Join-Path $out 'scripts') -Force
$rootBat = @'
@echo off
chcp 65001 >nul
cd /d "%~dp0"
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
'@
[System.IO.File]::WriteAllText((Join-Path $out '启动桌宠.bat'), $rootBat, (New-Object System.Text.UTF8Encoding($false)))
Copy-Item (Join-Path $src 'docs\使用说明.txt') (Join-Path $out 'docs') -Force

$cfg = @'
{
  "pet": { "height": 260, "sleep_anims": ["wave", "happy", "attention", "salute", "hongbao"] },
  "app": { "enabled": false, "background": true, "mute_douyin": true },
  "schedule": { "sign_time": "09:00", "watch_start": "00:00", "watch_end": "23:59", "live_poll_minutes": 15 },
  "watch": { "minutes": 20, "hangout_minutes": 60 },
  "tasks": { "sign": false, "watch": false, "send_lamp": false, "grab_redpacket": false, "hangout": false },
  "notify": { "voice": true, "bubble": true },
  "anchors": [],
  "hangout_rooms": [],
  "voice": { "enabled": true, "device": null, "model_dir": null, "mic": false, "mic_level": 2 },
  "update": { "repo": "sunhongbin111/xiaofeng-pet", "branch": "main", "gitee": "shb123001/xiaofeng-pet-mirror" }
}
'@
[System.IO.File]::WriteAllText((Join-Path $out 'data\config.json'), $cfg, (New-Object System.Text.UTF8Encoding($false)))
Copy-Item (Join-Path $src 'core\anchor_seed.json') (Join-Path $out 'data\lionheart.json') -Force
'{"days": {}}' | Set-Content (Join-Path $out 'data\live_stats.json') -Encoding utf8
'{}' | Set-Content (Join-Path $out 'data\state.json') -Encoding utf8
New-Item -ItemType Directory -Path (Join-Path $out 'data\chrome_profiles\chrome'), (Join-Path $out 'data\chrome_profiles\edge') -Force | Out-Null

if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Push-Location (Join-Path $src 'release')
try { tar.exe -a -c -f (Split-Path -Leaf $zip) (Split-Path -Leaf $out) } finally { Pop-Location }

$hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLower()
$size = (Get-Item -LiteralPath $zip).Length
$manifest = [ordered]@{
    version = $version
    package = "XiaoFengPet-$version.zip"
    sha256 = $hash
    size = $size
    sources = [ordered]@{
        github = "https://github.com/sunhongbin111/xiaofeng-pet/releases/download/v$version/XiaoFengPet-$version.zip"
        ghproxy = "https://gh-proxy.com/https://github.com/sunhongbin111/xiaofeng-pet/releases/download/v$version/XiaoFengPet-$version.zip"
        gitee = ""
    }
    quark = "https://pan.quark.cn/s/7174fc693d59?pwd=9MWB"
}
$json = $manifest | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText((Join-Path $src 'installer.json'), $json, (New-Object System.Text.UTF8Encoding($false)))
Copy-Item (Join-Path $src 'installer.json') $out -Force
Write-Host "完成：$zip"
Write-Host "SHA256：$hash"
Write-Host "installer.json 已更新"
