# 打包一个能直接发给朋友的"绿色版"小疯桌宠
# 用法：右键"使用 PowerShell 运行"，或  pwsh -File build_share.ps1
# 产物：dist\小疯桌宠-<日期>\  和  dist\小疯桌宠-<日期>.zip

$ErrorActionPreference = 'Stop'
$src = $PSScriptRoot
$stamp = Get-Date -Format 'yyyyMMdd'
$dist = Join-Path $src "dist\小疯桌宠-$stamp"
$zip = "$dist.zip"

if (Test-Path $dist) { throw "已经存在 $dist ，先手动改名或删掉再来" }
New-Item -ItemType Directory -Path $dist -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $src 'dist') -Force | Out-Null

Write-Host '[1/5] 复制程序代码和素材…'
Copy-Item (Join-Path $src 'main.py') $dist
Copy-Item (Join-Path $src 'VERSION') $dist          # 检查更新用的版本号
Copy-Item (Join-Path $src 'core') $dist -Recurse
Copy-Item (Join-Path $src 'tools') $dist -Recurse
Copy-Item (Join-Path $src 'assets') $dist -Recurse
if (Test-Path (Join-Path $src '小疯桌宠.exe')) {
    Copy-Item (Join-Path $src '小疯桌宠.exe') $dist      # 双击就能开，带图标
}
# 工具脚本里的探测/测试文件不必带，只留运行需要的
Get-ChildItem (Join-Path $dist 'tools') -Filter 'test_*.py' -ErrorAction SilentlyContinue | Remove-Item -Force
Get-ChildItem (Join-Path $dist 'tools') -Filter 'probe_*.py' -ErrorAction SilentlyContinue | Remove-Item -Force
Get-ChildItem (Join-Path $dist 'tools') -Filter 'shot_*.py' -ErrorAction SilentlyContinue | Remove-Item -Force

Write-Host '[2/5] 复制语音识别小模型（65MB）…'
New-Item -ItemType Directory -Path (Join-Path $dist 'models') -Force | Out-Null
robocopy (Join-Path $src 'models\vosk-model-small-cn-0.22') (Join-Path $dist 'models\vosk-model-small-cn-0.22') /E /NFL /NDL /NJH /NJS /NP | Out-Null

Write-Host '[3/5] 复制 Python 运行环境（瘦身：去掉 pip / 文档 / 用不到的大库）…'
$exclude = @(
    (Join-Path $src 'runtime\Lib\site-packages\cv2'),
    (Join-Path $src 'runtime\Lib\site-packages\pip'),
    (Join-Path $src 'runtime\Lib\site-packages\imageio_ffmpeg'),
    (Join-Path $src 'runtime\Lib\site-packages\yt_dlp'),
    (Join-Path $src 'runtime\Lib\site-packages\rapidocr_onnxruntime'),
    (Join-Path $src 'runtime\Doc'),
    (Join-Path $src 'runtime\Scripts'),
    (Join-Path $src 'runtime\tcl'),
    (Join-Path $src 'runtime\include')
)
$rcArgs = @((Join-Path $src 'runtime'), (Join-Path $dist 'runtime'), '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XF', '*.pdb')
$rcArgs += '/XD'
$rcArgs += $exclude
$rcArgs += '__pycache__'
& robocopy @rcArgs | Out-Null

Write-Host '[4/5] 写默认配置和给朋友的说明…'
$cfg = @'
{
  "pet": {
    "height": 260,
    "sleep_anims": []
  },
  "app": {
    "background": true,
    "mute_douyin": true
  },
  "schedule": {
    "sign_time": "09:00",
    "watch_start": "00:00",
    "watch_end": "23:59",
    "live_poll_minutes": 15
  },
  "watch": {
    "minutes": 20,
    "hangout_minutes": 60
  },
  "tasks": {
    "sign": true,
    "watch": true,
    "send_lamp": true,
    "grab_redpacket": true,
    "hangout": true,
    "auto_detect": false,
    "auto_watch": false,
    "auto_hangout": false,
    "auto_sign": false
  },
  "notify": {
    "voice": true,
    "bubble": true
  },
  "anchors": [],
  "hangout_rooms": [],
  "voice": {
    "enabled": true,
    "device": null,
    "model_dir": null,
    "call_names": ["小疯", "小疯同学"],
    "replies": {
      "签到": "小疯去干活了！",
      "打卡": "小疯去干活了！"
    }
  }
}
'@
[System.IO.File]::WriteAllText((Join-Path $dist 'config.json'), $cfg, (New-Object System.Text.UTF8Encoding($false)))
'{"members": [], "live": {}, "live_at": 0}' | Set-Content (Join-Path $dist 'lionheart.json') -Encoding UTF8

@'
@echo off
chcp 65001 >nul
cd /d %~dp0
start "" "%~dp0runtime\pythonw.exe" "%~dp0main.py"
if errorlevel 1 (
  echo 启动失败，用带控制台的模式看看报错：
  "%~dp0runtime\python.exe" "%~dp0main.py"
  pause
)
'@ | Set-Content (Join-Path $dist '启动桌宠.bat') -Encoding Default

@'
小疯桌宠 · 使用说明
==================

一、怎么启动
  双击 "启动桌宠.bat"。第一次会慢几秒（要拉起后台的无窗口 Chrome）。
  桌宠出现在桌面右上角，左键拖动，右键出菜单。

二、第一次要做的两件事
  1) 登录抖音网页
     右键桌宠 → 狮心会开播榜 → 点"查一次开播"或"刷新名单"，
     它会在后台拉起一个看不见的 Chrome。这时候它会提示要登录，
     你需要在弹出的窗口里扫码登录一次（只此一次，之后长期记住）。
  2) 加几个主播
     开播榜右上角 "＋ 添加主播"，填名字或抖音号，它会自己补全头像和粉丝数。
     想收开播语音提醒，就点主播左边的铃铛 🔔。

三、功能
  · 开播榜：按粉丝数排，置顶 > 直播中 > 粉丝数；双击头像进直播间
  · 直播间签到：勾上后，打铃铛的主播一开播就静音进直播间挂 20 分钟，挂完自动关
  · 抢福袋：看播时顺手点福袋（网页版直播间大多没有福袋，有才抢）
  · 语音：先喊"小疯同学"，它应你之后再说话
  · 动画面板：右键 → 动画 · 打钩 / 单击演示

四、注意事项
  · 需要电脑装了 Chrome（后台用的是它，窗口是隐藏的，不占任务栏）
  · 语音用的是 Windows 自带发音，音色一般；想换音色需要另外装语音克隆环境
  · 粉丝团签到（那个要点应用宝里抖音 App 的）需要你自己装应用宝+抖音并登录，
    不装也不影响其他功能
  · 所有数据都在这个文件夹里，删掉文件夹 = 完全卸载

五、出问题看哪
  出问题先看 app.log（同目录），里面记了每一步在干什么。
'@ | Set-Content (Join-Path $dist '使用说明.txt') -Encoding UTF8

Write-Host '[5/5] 压缩…'
Compress-Archive -Path (Join-Path $dist '*') -DestinationPath $zip -CompressionLevel Optimal -Force

$mb = [math]::Round((Get-Item $zip).Length / 1MB, 0)
Write-Host ""
Write-Host "完成：$zip  （$mb MB）"
Write-Host "解压后大小：$([math]::Round(((Get-ChildItem $dist -Recurse -File | Measure-Object Length -Sum).Sum)/1MB,0)) MB"
