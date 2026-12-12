# 小疯桌宠 · 狮心会开播榜

一个 Windows 桌面宠物，专门伺候抖音：会趴在你桌面上站岗、敬礼、睡觉翻身，也能帮你盯主播开播、自动进直播间挂灯牌。

形象和动画是「小疯」，业务是「抖音直播间」，两件事合在一个 exe 里。

## 它能干什么

**桌面上那只是活的**

- 站街待机时会自己随机演一段：立正、敬礼、挥手、开心、喊话、收红包、发呆、干活
- 晚上会自己走到床边，把睡前动画乱序播一遍再躺下，睡觉会翻身
- 右键菜单两级：一级管「打钩」（哪些动画在站街时随机播），一级管「单击演示」（点一下看效果）
- 先喊一声「小疯同学」，它应你之后才开始听你说话，不会一直偷听

**开播榜**

- 按 `置顶 → 直播中 → 粉丝数降序` 排序，右键可以置顶/取消置顶
- 每行显示头像、昵称、`@抖音号`、粉丝数、昨日涨跌（绿色↑/红色↓）、月度对比、曾用名（可手动删）
- 添加主播只要填名字或抖音号，一个也行，后台自动补全头像、粉丝数、直播间号
- 双击头像直接跳进直播间
- 点铃铛 🔔 后弹确认，确认了才会开语音提醒：主播一开播就用语音播报「XXX 开播了」

**直播间签到**

- 勾上之后，打过铃铛的主播一开播就自动静音进直播间，挂满 20 分钟拿粉丝团灯牌，挂完自动关掉页面
- 多个主播同时开播按榜单顺序挨个看，看完的在 ID 后面标「今日已看」
- 看播期间顺手点福袋（网页版直播间大多没有福袋入口，有就点，没有就跳过）

**粉丝团签到**

这块是唯一需要应用宝里那个抖音 App 的路子：找窗口、截图、OCR 定位按钮。不装应用宝不影响其它所有功能。

## 直接用它

去 [Releases](../../releases) 下载 `小疯桌宠-*.zip`（约 465 MB，解压后约 1 GB）。

里面自带 Python 运行时和语音识别模型，**解压就能跑，不用装 Python**。

1. 解压到一个**路径不含特殊字符**的目录
2. 双击 `启动桌宠.bat`
3. 第一次用要先扫码登录抖音网页（后台会拉起一个看不见的 Chrome，跟着提示扫一次就行）
4. 开播榜里「＋ 添加主播」，填名字或抖音号

需要电脑装了 Chrome（后台用的是它，窗口完全隐藏，不占任务栏）。

## 从源码跑

```powershell
# 需要 Python 3.11+，建议 3.13
pip install PySide6 pillow numpy opencv-python-headless pywin32 rapidocr-onnxruntime vosk websocket-client

# 语音识别模型（65 MB），放到 models/vosk-model-small-cn-0.22
# https://alphacephei.com/vosk/models  ->  vosk-model-small-cn-0.22.zip

python main.py
```

自己打包成绿色版发给别人：

```powershell
pwsh -File build_share.ps1
# 产物：dist\小疯桌宠-<日期>\ 和同名 .zip
```

## 自动更新

右键桌宠 →「检查更新」，更新器会读取仓库根目录的 `version.json`，只下载并覆盖代码文件：

- 会更新：`main.py`、`VERSION`、`core/`、`tools/`
- 不会动：`config.json`、`lionheart.json`、登录态 / cookies、`assets/`、`runtime/`、`models/`

下载后会先校验 SHA256，确认没被截断再覆盖；更新完成提示重启。

发布新版本时：

```powershell
# 1. 改 VERSION
# 2. 生成 code-v<版本>.zip + version.json
python build_update.py "这次改了什么"
# 3. 提交并推送 version.json、code-v<版本>.zip
```

更新源默认走 jsDelivr，失败会自动换 GitHub raw 和加速代理。

## 目录

```
main.py              入口，托盘、单实例锁
core/pet_ui.py       桌宠窗口、动画状态机、右键菜单
core/voice.py        vosk 语音唤醒（喊「小疯同学」）
core/tts.py          语音播报（有克隆音色用克隆，没有退回 Windows SAPI）
core/guild_ui.py     开播榜窗口、签到队列、右键菜单
core/web_guild.py    抖音网页接口（搜索、资料、开播检测）
core/watch_live.py   直播间挂机（静音、计时、抢福袋）
core/dywin.py        找应用宝里的抖音窗口
core/ocr_ui.py       截图 + OCR 找按钮坐标
tools/web.py         CDP 封装，连无窗口 Chrome
assets/frames/       动画帧
assets/voice/        预生成的播报语音
```

## 几个坑，写下来省得再踩

- **vosk 打不开中文路径**。模型放在 `D:\我的桌宠\models\...` 会直接报 `does not contain model files`，看起来像文件缺失，其实是路径编码问题。代码里会自动把模型复制到 `%LOCALAPPDATA%\XiaoFengPet\vosk` 再用。
- **Chrome 的 cookie 不能跨机复制**。`--user-data-dir` 里的登录态是 DPAPI 按「本机+账户」加密的，换电脑必须重新扫码。
- **置顶和排序不要按名字去重**。名单里可能有好几个昵称都叫「狮心」的不同主播，去重得按 `sec_uid`。
- **网页版直播间没有福袋**。福袋是 App 端功能，网页侧只保留了「有就点、没有静默跳过」的兜底。

## 许可

MIT
