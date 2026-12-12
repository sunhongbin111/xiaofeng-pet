# 小疯桌宠

一个 Windows 桌面宠物，兼抖音直播管家：开播榜、直播间签到、粉丝团签到、语音唤醒、动画互动。

形象是「小疯」，业务是抖音直播间，两件事合在一个程序里。

## 安装

### 方式一：安装器（推荐）

双击 `小疯桌宠安装器.exe`：

1. 选择安装目录（默认 `%LOCALAPPDATA%\XiaoFengPet`，可以装到 D 盘）
2. 选择下载线路：国内加速 / GitHub / Gitee / 本地安装包
3. 勾选「创建桌面快捷方式」，点「开始安装」
4. 安装完自动启动；覆盖安装会先关闭正在运行的小疯桌宠

安装包约 500 MB，自带 Python 运行环境、PySide6、OpenCV、语音识别模型，**不需要另装 Python**。GitHub Release 里拆成 7 个分卷，安装器会自动下载、合并并做 SHA256 校验。

### 方式二：绿色包

下载 `XiaoFengPet-<版本>.zip`，解压到任意目录，双击 `小疯桌宠.exe`。

### 国内下载

- Gitee 镜像：`https://gitee.com/shb123001/xiaofeng-pet-mirror`，代码和自动更新可用
- 夸克网盘：`https://pan.quark.cn/s/7174fc693d59?pwd=9MWB`，下载 zip 后选「本地安装包」
- GitHub 加速：安装器默认走 `gh-proxy`，不需要能直连 GitHub

## 目录结构

```
小疯桌宠/
├─ 小疯桌宠.exe          启动器
├─ 小疯桌宠安装器.exe    安装器
├─ main.py               程序入口
├─ VERSION               版本号
├─ core/                 业务代码
├─ tools/                网页/CDP/语音生成工具
├─ assets/               动画帧、音色、图标
├─ bin/                  ffmpeg 等外部工具
├─ launcher/             启动器源码
├─ models/               语音识别模型
├─ runtime/              自带 Python 运行时
├─ data/                 配置、名单、签到记录、浏览器登录档案
│  ├─ config.json
│  ├─ lionheart.json
│  ├─ live_stats.json
│  ├─ state.json
│  └─ chrome_profiles/
├─ logs/                 app.log、monitor.log
├─ docs/                 使用说明、截图
├─ scripts/              启动、开机自启、语音生成
├─ backup/               手工备份
└─ 启动桌宠.bat
```

`data/` 是唯一需要备份的目录；升级只覆盖代码，不动 `data/`。

### 主播数据库

主播名单先读本地 `data/lionheart.json`，界面显示后再后台查开播、粉丝数并写回。文件不存在或 `members` 为空时，用随包的 `core/anchor_seed.json` 初始化；安装器首次安装也会写入内置快照，所以新电脑不会是一张空名单。详见 `docs/主播数据说明.md`。

## 功能

- **开播榜**：按粉丝数排序，置顶 > 直播中 > 粉丝数；双击头像进直播间
- **直播间签到**：打铃铛的主播开播后静音进直播间，挂满 20 分钟拿灯牌
- **粉丝团签到**：右键菜单，走应用宝里的抖音 App；不装应用宝不影响其它功能
- **语音唤醒**：喊「小疯同学」立正，再说「签到 / 看播 / 敬礼 / 睡觉 / 退出」
- **动画**：右键「动画 · 打钩」选择站街随机动画，「单击演示」单独看效果
- **检查更新**：右键「检查更新」，只下载代码包，校验 SHA256 后覆盖 `main.py / VERSION / core / tools`

## 自动更新

更新器读取 `data/config.json` 的 `update` 配置，按顺序尝试：

1. `update.base` / `update.mirrors`（自定义静态地址，可接 Gitee Pages、对象存储、夸克直链）
2. `update.gitee`（Gitee 仓库，国内）
3. `update.repo`（GitHub：raw → gh-proxy → jsDelivr）

发布新版本：

```powershell
# 1. 改 VERSION
# 2. 生成 code-v<版本>.zip + version.json
python build_update.py "这次新增了什么"
# 3. 提交并推送到 GitHub/Gitee
```

## 从源码运行

```powershell
# Python 3.11+，建议 3.13
pip install PySide6 pillow numpy opencv-python-headless pywin32 rapidocr-onnxruntime vosk websocket-client

python main.py
```

语音模型放到 `models/vosk-model-small-cn-0.22`，下载地址：https://alphacephei.com/vosk/models

## 打包

```powershell
pwsh -File scripts/build_release.ps1
# 产物：release\小疯桌宠-<版本>\ 和 release\XiaoFengPet-<版本>.zip
```

## 许可

MIT License，见 `LICENSE`。
