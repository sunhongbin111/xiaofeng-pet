# -*- coding: utf-8 -*-
"""桌宠窗口：无边框、透明、置顶、不占任务栏

动画层做了三件事，让它不再是贴在桌面上的纸片：
  1. 整个人会「站」在一条影子线上——底部有软阴影，跳起来影子变小变淡
  2. 待机时轻轻漂浮 + 不定时蹦一下（蹲下→腾空→落地压扁再回弹）
  3. 睡觉会翻身：左右拖动、压一下、翻面，头上飘 Z
所有动作都遵守挤压拉伸（squash & stretch），以脚底为锚点，所以不会飘离地面。
"""
import os, random, math, threading, sys
from functools import lru_cache
from PySide6.QtCore import Qt, QTimer, QPoint, QPointF, Signal
from PySide6.QtGui import (QPixmap, QTransform, QAction, QPainter, QColor,
                           QFont, QPen, QBrush, QTextCursor)
from PySide6.QtWidgets import (QWidget, QLabel, QMenu, QVBoxLayout, QApplication,
                               QGraphicsDropShadowEffect)

import ui_theme as T
import window_pin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAME_DIR = os.path.join(ROOT, 'assets', 'frames')
try:
    from app_paths import log as _log, SHOT_DIR
except Exception:
    _log = lambda n: os.path.join(ROOT, n)
    SHOT_DIR = os.path.join(ROOT, 'shots')

# 动画清单：(键名, 菜单里显示的名字)。缺帧的也列出来，选上去只播待机
ANIMS = [
    ('attention', '立正'),
    ('salute', '敬礼'),
    ('wave', '挥手'),
    ('happy', '开心'),
    ('shout', '喊话'),
    ('hongbao', '收红包'),
    ('idle', '发呆'),
    ('work', '干活'),
    ('sleep', '睡觉'),
    # 以下几项只有 3D 骨骼版有；2D 模式会显示「缺帧」
    ('scratch', '挠头'),
    ('lookshoes', '看鞋'),
    ('glasses', '扶眼镜'),
    ('stretch', '伸懒腰'),
    ('yawn', '打哈欠'),
    ('angry', '生气'),
    ('sit', '坐下'),
]
PRE_SLEEP_MS = 1500     # 睡前乱序播放，每个动画停留多久

CHANGELOG_TEXT = """小疯桌宠 · 更新日志

v1.0.11
· 3D 骨骼桌宠升级 V6：81 根骨骼、41 个动作、26 个脸部形态键；支持摸头、双击生气、互动、眨眼、视线跟随、自动走动等实时反应。
· 新增「小疯衣柜…」：黑金开衫、蝙蝠侠、经典小疯、棒球少年、酒红礼服、街头节拍六套预设，可单独更换发型、发色、上衣、裤子、鞋子、眼镜和配饰；支持拖动试衣镜转身、收藏搭配、恢复原版。
· 衣柜 V6.1：去掉眼周贴图原有的镜片色块，不戴眼镜时更自然；三款发型更新发束和鬓角。
· 新增右键「3D 动画」：可以点播日常动作和互动动作，新增「自动小动作和表情」开关，还能跳约 19.2 秒的 Q 版《小野猫》舞蹈（原视频同款配乐）。
· 新增右键「3D 表情」：17 种表情可单独点播，也能在做动作时切换，几秒后自动淡出。
· 新增「功能模块…」：开播榜、粉丝团签到、AI 聊天、语音唤醒、检查更新等按需勾选，保存后自动重启生效；新安装默认只有基础桌宠。
· 模块窗口新增「测试中」分组：AI 聊天、AI 成长拆成两个独立模块放在里面，可以单独勾选。
· 「小疯衣柜」也改成功能模块，可在「功能模块…」里勾选或取消，老配置自动保留。
· 「功能模块…」支持在线下载：右侧「在线可下载」会列出尚未安装的模块，把卡片拖到左侧「运行中」就自动下载、校验、装好依赖并启用。
· 右键菜单「使用说明」「更新日志」「运行日志」折叠进「帮助与日志」子菜单。
· 删除本地开播监控后台进程，开播统计统一用云端服务器数据；粉丝团签到、语音唤醒移到「测试中」分组。
· 右键菜单按模式精简：3D 桌宠隐藏「动画·打钩」「动画·单击演示」，经典 2D 桌宠隐藏「3D 动画」「3D 表情」。
· 开播榜窗口换成小程序 1:1 复刻前端：开播榜 / 时长统计 / 说明 / 主播详情 / 粉丝趋势，支持三套外观、搜索、置顶/复制右键菜单；只读云端数据，移除添加主播、删除、签到、抢福袋等权限入口。
· 开播榜数据迁到云端，桌宠和小程序看同一份名单与在播状态，本机不再登录抖音。

v1.0.7
· 首次启动增加来源安全提示：请从本人 GitHub 下载。

v1.0.6
· 新增使用说明窗口：右键菜单打开。

v1.0.5
· 主播名单新增本地数据库：启动先读本地快照，新电脑安装自带初始名单。

v1.0.4
· 新增「更新日志」窗口：右键 → 更新日志，按版本查看新增功能。
· 新增安装器，支持自定义安装目录和国内下载线路。
· 桌宠进程名改为 xiaofengpet，任务管理器里可直接找到。

v1.0.3
· 新增「粉丝团签到」：检测到应用宝抖音时才显示，只签灯牌亮着的主播。
· 新增「粉丝团签到自检」。
· 右键状态显示连接检测结果。

v1.0.2
· 新增大锤砸头、大巴掌扇脸动画。
· 立正和敬礼分开，只有敬礼喊 99412。
· 语音支持「敬礼」。
· 停用旧版应用宝自动化。
"""

HELP_TEXT = """小疯桌宠 · 使用说明

一、基本操作
· 左键按住拖动：移动桌宠位置（3D 版会记住位置，下次重启还在原地）。
· 3D 版可在「功能模块」中启用。单击头部摸头，双击身体蹦一下，鼠标靠近会先转眼再转头看你。
· 经典 2D 版：双击头顶大锤砸头；双击脸部大巴掌扇脸；双击身体摸头、蹦一下。

二、右键菜单（模块化）
· 基础项（一个功能模块都不开也一直有）：3D/2D 切换、功能模块…、帮助与日志（使用说明、更新日志、运行日志）、动画设置、署名、退出。
· 功能模块…  打开模块库，把卡片拖到左侧启用，拖回右侧停用。点「保存并重启」后生效。
· 轻量版初次使用会自动下载所选模块和缺少的依赖。已安装的模块可离线启用。停用并重启后可卸载模块。
· 以下功能项只有勾选对应模块后才会出现：
  - 狮心会开播榜：菜单「狮心会开播榜」、小程序同款开播榜/时长统计/说明窗口。
  - 粉丝团签到：状态行、粉丝团签到、粉丝团签到自检、停止当前任务、恢复工作。
  - 小疯衣柜：3D 骨骼版专属，菜单/托盘「小疯衣柜…」，六套预设与自由换装。
  - AI 聊天（测试中）：菜单「AI 聊天…」，首次使用先在窗口里点「AI 设置」填接口和模型。
  - AI 成长（测试中）：菜单「AI 成长…」，本地记录互动偏好、心情作息和反思日记，不配模型也能用。
  - 语音唤醒：麦克风接收开关、麦克风灵敏度。
  - 检查更新：菜单「检查更新 v版本号」手动检查，确认后下载并覆盖代码，不动主播数据、登录态和音色；旧代码文件会备份到 data\\updates\\backup-时间\\。
· 动画·打钩（仅经典 2D 桌宠显示）：设置待机时随机播放的动画。
· 动画·单击演示（仅经典 2D 桌宠显示）：立刻演示一次指定动画；切换成 3D 骨骼版后这两项会隐藏。

三、狮心会开播榜
· 界面与小程序一致：底部「开播榜 / 时长统计 / 说明」三个页签，点主播进详情（开播时长、录播、粉丝趋势、最近场次），点粉丝趋势看折线图。
· 数据只读云端：名单、粉丝数、在播状态和时长都来自服务器；添加/删除主播、直播间签到、抢福袋已迁到小程序/服务器端，桌宠不提供这些权限入口。
· 筛选：顶部搜索主播名或抖音号；「全部 / 在播 / 置顶」筛选；右上角「换肤」切三套外观。
· 右键主播（或长按）：置顶/取消置顶、管理下次开播提醒、复制名字、复制抖音号。
· 开播语音提醒：以前在本地勾选过提醒的名单会保留，新开播时小疯仍会用语音喊你。

四、数据位置
· 主播名单、粉丝历史和签到设置：data\\lionheart.json
· 自动备份：data\\lionheart.json.bak
· 换电脑时复制 data 目录，就能保留名单和设置。

五、连接条件
只有同时检测到应用宝进程、抖音窗口、窗口可见，才会显示粉丝团签到。

六、3D 骨骼桌宠
· 默认模型 V6（assets\\3d\\xiaofeng-v6.glb）包含 81 根骨骼、26 个脸部形态键和 41 个动作。
· 右键「小疯衣柜」选套装、换发型和发色，也能分别搭配上衣、裤子、鞋子、眼镜和配饰。拖动试衣镜里的人物可转身。点「穿戴并保存」会记住这套穿着，点「取消」会还原。
· 右键「3D 动画」（仅 3D 骨骼版显示）里的「日常动作」和「互动动作」可以点播 18 个新动作。「自动小动作和表情」控制新增的待机与轻触反应，关闭后仍可手动点播。
· 右键「3D 表情」（仅 3D 骨骼版显示）可单独点播 17 种表情，也能在做动作时切换。表情几秒后淡出，点「恢复自然表情」可提前结束。跳《小野猫》时点的表情会在舞蹈结束后播放。
· 由 Godot 4 透明置顶窗口实时渲染；平时会呼吸、眨眼、视线跟随鼠标，没人理会自动走动、坐下、挠头、扶眼镜、伸懒腰、打盹。
· 拖起来会悬空乱蹬、放下屈膝缓冲；睡觉冒 Zzz；说话时下颌做口型并配小手势；喊「99412，到！」会立正敬礼。
· 右键「3D 动画 → 小野猫」：小疯会跳约 19.2 秒的 Q 版「小野猫」舞蹈，配原视频同款音乐（assets\\audio\\xiaoyemao_dance.wav，原视频音轨 0–19.2s），跳完自动回待机；中途拖动或换动作会停止音乐。
· 3D 窗口起不来（或找不到 engine\\godot\\Godot_v4.8-stable_win64.exe）会自动切回经典 2D 并气泡提示。
· 想强制用经典 2D：启动参数加 --2d；想彻底切换：右键菜单「切换为经典 2D 桌宠（重启生效）」。
· 相关文件：pet3d\\（Godot 工程）、engine\\godot\\（引擎）、logs\\pet3d_host.log、logs\\pet3d_godot.log。

七、功能模块（modules 目录）
· 每个功能是一个 modules\\<模块id>\\ 目录：module.json（名称/版本/分类/排序/依赖/说明）+ module.py（入口 create(ctx)）。
· 是否启用写在 data\\config.json 的 "modules": {"enabled": ["guild", "voice", ...]}；旧版配置首次启动会自动迁移并保留原有功能。
· 轻量版自带检查更新。3D 小疯、小疯衣柜、狮心会开播榜、粉丝团签到、语音唤醒、AI 聊天和 AI 成长可按需下载。
· 右侧模块库显示本版本的模块和下载大小。点「下载并启用」或将卡片拖到左侧，依赖会一起下载，保存并重启后生效。
· 停用会保留下载文件。重启后可在模块库卸载，个人设置保存在 data 目录。
· 相关文件：core\\module_system.py（模块框架）、core\\module_ui.py（功能模块窗口）、core\\module_store.py（在线模块下载安装）、core\\updater.py（检查更新）、tools\\module_pack.py（模块打包与在线清单）。
"""

FRAME_MS = 33          # 约 30fps，再高对这种图看不出差别，纯粹烧 CPU
# 序列动画每张图停留多少个 tick（33ms 一个）：attention 是 10fps 的实拍帧
SEQ_STEP = {'work': 9, 'attention': 3, 'salute': 3, 'hammer': 2, 'slap': 2}
ATT_FPS = 10           # assets/frames/attention 的原始帧率
SHADOW_H = 26          # 窗口底部留给影子的高度
TAU = math.pi * 2


class Bubble(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(f'''
            QLabel {{
                background: rgba(255, 253, 247, 244);
                color: {T.INK};
                border: 1px solid {T.GOLD_LINE};
                border-radius: 14px;
                padding: 8px 13px;
                font-size: 13px;
                font-family: {T.FONT};
            }}''')
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(70, 48, 16, 42))
        self.setGraphicsEffect(shadow)
        self.hide()

    def popup(self, text, ms=6000):
        pw = self.parent()
        c = getattr(pw, 'pet3d', None) if pw is not None else None
        if c is not None and getattr(pw, '_use3d', False):
            c.send({'cmd': 'say_bubble', 'text': str(text), 'ms': int(ms)})
            return
        self.setText(text)
        self.setFixedWidth(260)
        self.adjustSize()
        self.show()
        QTimer.singleShot(ms, self.hide)


@lru_cache(maxsize=6)
def _frame(path, height):
    # Decode only frames being displayed and bound the working set during long loops.
    from PySide6.QtGui import QImageReader
    reader = QImageReader(path)
    size = reader.size()
    if size.isValid():
        reader.setScaledSize(size.scaled(10000, height, Qt.KeepAspectRatio))
    return QPixmap.fromImage(reader.read())


class _ClipFrames:
    def __init__(self, files, height):
        self.files, self.height = files, height

    def __len__(self):
        return len(self.files)

    def __getitem__(self, index):
        return _frame(self.files[index], self.height)


class PetWindow(QWidget):
    upd = Signal(dict)        # 更新流程各阶段的结果，从线程回到界面
    signchk = Signal(dict)    # 签到自检结果

    @property
    def mood(self):
        c = self.__dict__.get('pet3d')
        if c is not None and self.__dict__.get('_use3d'):
            return c.mood
        return self.__dict__.get('_mood', 'idle')

    @mood.setter
    def mood(self, value):
        self.__dict__['_mood'] = value

    def __init__(self, engine=None, cfg=None):
        super().__init__()
        self.cfg = cfg or {}
        self.engine = engine
        self.pet3d = None
        self._wardrobe_window = None
        self._context_menu = None
        self._use3d = False
        self._want_show = False
        self._visible3d = True
        self._mood = 'idle'
        self._updating = False
        self.upd.connect(self._on_upd)
        self.signchk.connect(self._on_signchk)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self.height_px = int(self.cfg.get('pet', {}).get('height', 260))
        self.frames = {}
        self.seq = {}
        self.seq_i = 0
        self.seq_t = 0
        self._load_frames()

        self.mood = 'idle'
        self.dragging = False
        self.drag_off = QPoint()
        self.idle_seconds = 0
        self._busy = False

        # ---- 动画状态
        self.t = 0.0            # 全局时间（秒）
        self.sx = 1.0
        self.sy = 1.0
        self.lift = 0.0         # 离地高度（px）
        self.tilt = 0.0         # 倾斜角度
        self.flip = 1           # -1 = 镜像（翻身换边）
        self._jump = None       # 蹦跳
        self._flipanim = None   # 睡觉翻身
        self._pop = 0.0         # 换表情时的弹入倒计时
        self._next_jump_at = random.uniform(2.0, 4.5)
        self._next_flip_at = random.uniform(5.0, 8.0)
        self._zphase = 0.0
        self._last_sig = None
        self._last_lift = 0
        self._lock_until = 0.0   # 立正/敬礼这种「正在演的戏」，期间不许别的状态顶掉
        # 站着的时候随机插入的动画（来自菜单里打钩的那些）
        self._picked_cache = [k for k in ((cfg or {}).get('pet', {}).get('sleep_anims') or [])
                              if k in dict(ANIMS) and k != 'sleep']
        self._next_anim_at = random.uniform(12.0, 28.0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, SHADOW_H)
        lay.setSpacing(2)
        self.bubble = Bubble(self)
        lay.addWidget(self.bubble, 0, Qt.AlignHCenter)
        self.img = QLabel(self)
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.img.setFixedSize(self.max_w, self.max_h)
        lay.addWidget(self.img, 0, Qt.AlignHCenter)
        self._render()
        self.adjustSize()

        pos = self.cfg.get('pet', {}).get('pos') or {}
        if 'x' in pos and 'y' in pos:
            self.move(int(pos['x']), int(pos['y']))
        else:
            scr = QApplication.primaryScreen().availableGeometry()
            self.move(scr.width() - 320, scr.height() - 420)
        self._bx, self._by = self.x(), self.y()

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.timer.start(FRAME_MS)

        self.idle_timer = QTimer(self)
        self.idle_timer.timeout.connect(self._random_idle)
        self.idle_timer.start(9000)

        # 启动后先把「应用宝/抖音是否链接」预热一次，第一次右键不用再等扫描
        if 'fansclub' in (self.cfg.get('modules') or {}).get('enabled', []):
            QTimer.singleShot(800, lambda: self._app_state(force=True))

        QApplication.instance().aboutToQuit.connect(self._shutdown_3d)
        # ---- 3D 骨骼桌宠（Godot 4）：配置默认开启，找不到引擎/启动失败会自动回退 2D
        p3cfg = (self.cfg or {}).get('pet3d') or {}
        if p3cfg.get('enabled', True) and '--2d' not in sys.argv:
            try:
                from pet3d_ui import Pet3DController, find_godot
                if find_godot(p3cfg):
                    self.pet3d = Pet3DController(self, p3cfg)
                    self.pet3d.readySig.connect(self._on_3d_ready)
                    self.pet3d.failedSig.connect(self._on_3d_failed)
                    self._use3d = True
                    self.timer.stop()
                    self.idle_timer.stop()

                else:
                    print('[3D] 没找到 Godot 4 主程序，先用经典 2D 模式', flush=True)
            except Exception as e:
                print('[3D] 初始化失败，先用经典 2D 模式：', e, flush=True)

    # ------------------------------------------------------------ 3D 模式桥接
    def _3d_on(self):
        return bool(self._use3d and self.pet3d is not None)

    def switch_renderer(self, enable):
        if enable == self._3d_on():
            return
        visible = self.isVisible()
        self._dismiss_context_menu()
        if enable:
            from pet3d_ui import Pet3DController, find_godot
            opts = self.cfg.setdefault('pet3d', {})
            if not find_godot(opts):
                raise RuntimeError('未找到 3D 引擎，请检查模块文件')
            controller = Pet3DController(self, opts)
            controller.readySig.connect(self._on_3d_ready)
            controller.failedSig.connect(self._on_3d_failed)
            growth = getattr(getattr(self, 'modules', None), 'instances', {}).get('ai_growth')
            if growth and growth.companion:
                controller.eventSig.connect(growth.companion.on_event)
            super().setVisible(False)
            self.timer.stop()
            self.idle_timer.stop()
            self.pet3d = controller
            self._want_show = self._visible3d = visible
            self._use3d = True
            controller.start()
        else:
            self._shutdown_3d()
            self.timer.start(FRAME_MS)
            self.idle_timer.start(9000)
            super().setVisible(visible)
        self._want_show = visible

    def _on_3d_ready(self):
        if self.sender() is not self.pet3d:
            return
        self._visible3d = self._want_show
        if not self._visible3d:
            self.pet3d.set_visible(False)
        print('[3D] 小疯 3D 实时窗口已就绪', flush=True)

    def _on_3d_failed(self, reason):
        if self.sender() is not None and self.sender() is not self.pet3d:
            return
        mgr = getattr(self, 'modules', None)
        if mgr and 'pet3d' in mgr.enabled:
            try:
                mgr.apply_enabled([m for m in mgr.enabled if m not in ('wardrobe', 'pet3d')])
                if mgr._ui:
                    mgr._ui._active = {m: m in mgr.enabled for m in mgr._ui._order}
                    mgr._ui._render()
                    mgr._ui._set_status('3D 启动失败，已切回 2D。' + str(reason)[:70], 'warn', 7000)
            except Exception as exc:
                mgr.ctx.log(str(exc))
        self._dismiss_context_menu()
        if self._wardrobe_window is not None:
            self._wardrobe_window.reject()
        print('[3D] 启动失败，切回 2D：', reason, flush=True)
        self._use3d = False
        try:
            if self.pet3d is not None:
                self.pet3d.shutdown()
        except Exception:
            pass
        self.pet3d = None
        self._mood = 'idle'
        if not self.timer.isActive():
            self.timer.start(FRAME_MS)
        if not self.idle_timer.isActive():
            self.idle_timer.start(9000)
        if self._want_show:
            super().show()
            QTimer.singleShot(500, lambda: self.bubble.popup(
                '3D 没启动起来，先用 2D 陪着你：' + str(reason)[:70], 6500))

    def _on_3d_position(self, x, base_y):
        self._bx, self._by = int(x), int(base_y)
        if not self.cfg:
            return
        try:
            from app_paths import save_config
            p3 = self.cfg.setdefault('pet3d', {})
            p3['x'] = int(x)
            p3['base_y'] = round(float(base_y), 1)
            save_config(self.cfg)
        except Exception as e:
            print('[3D] 保存位置失败：', e, flush=True)

    def _on_3d_context_menu(self, gx, gy):
        if not self._3d_on() or not self._visible3d:
            return
        try:
            app = QApplication.instance()
            dpr = app.primaryScreen().devicePixelRatio() if app and app.primaryScreen() else 1.0
            pt = QPoint(int(round(gx / max(0.5, dpr))), int(round(gy / max(0.5, dpr))))
        except Exception:
            pt = QPoint(int(gx), int(gy))
        # Pet3DController._poll 已在 Qt 主线程，直接处理，不排队重开旧菜单。
        self._menu(pt)

    def _shutdown_3d(self):
        self._dismiss_context_menu()
        if self._wardrobe_window is not None:
            self._wardrobe_window.reject()
        c = self.__dict__.get('pet3d')
        if c is not None:
            try:
                c.shutdown()
            except Exception:
                pass
        self.__dict__['pet3d'] = None
        self._use3d = False

    def show(self):
        self._want_show = True
        if self._3d_on():
            if not self.pet3d.started:
                self.pet3d.start()
            return
        super().show()

    def hide(self):
        self._dismiss_context_menu()
        self._want_show = False
        if self._3d_on():
            self._visible3d = False
            self.pet3d.set_visible(False)
            return
        super().hide()

    def setVisible(self, visible):
        if not visible:
            self._dismiss_context_menu()
        if self._3d_on():
            self._want_show = bool(visible)
            self._visible3d = bool(visible)
            self.pet3d.set_visible(bool(visible))
            return
        super().setVisible(visible)

    def isVisible(self):
        if self._use3d:
            return bool(self.__dict__.get('_visible3d', True))
        try:
            return super().isVisible()
        except Exception:
            return True

    def raise_(self):
        if self._3d_on():
            return
        super().raise_()

    def activateWindow(self):
        if self._3d_on():
            return
        super().activateWindow()

    def closeEvent(self, e):
        self._shutdown_3d()
        try:
            super().closeEvent(e)
        except Exception:
            pass

    # ---------------------------------------------------------------- 素材
    def _load_frames(self):
        for name in ('idle', 'wave', 'happy', 'sleep', 'hongbao', 'shout',
                     'attention', 'salute'):
            p = os.path.join(FRAME_DIR, f'{name}.png')
            if os.path.isfile(p):
                self.frames[name] = _frame(p, self.height_px)
        if 'idle' not in self.frames:
            ph = QPixmap(160, self.height_px)
            ph.fill(Qt.transparent)
            self.frames['idle'] = ph
        for name in ('work', 'attention', 'salute', 'hammer', 'slap'):
            sdir = os.path.join(FRAME_DIR, name)
            if not os.path.isdir(sdir):
                continue
            seq = []
            for f in sorted(f for f in os.listdir(sdir) if f.lower().endswith('.png')):
                p = os.path.join(sdir, f)
                if os.path.isfile(p):
                    seq.append(p)
            if seq:
                self.seq[name] = _ClipFrames(seq, self.height_px)
                self.frames[name] = self.seq[name][0]
        self.max_w = max(pm.width() for pm in self.frames.values())
        self.max_h = max(pm.height() for pm in self.frames.values())

    # ---------------------------------------------------------------- 绘制
    def _render(self):
        """以「脚底中心」为锚点做缩放/旋转/镜像，保证怎么动都踩在地上"""
        seq = self.seq.get(self.mood)
        if seq:
            pm0 = seq[min(self.seq_i, len(seq) - 1)]
        else:
            pm0 = self.frames.get(self.mood) or self.frames['idle']
        W, H = self.max_w, self.max_h
        canvas = QPixmap(W, H)
        canvas.fill(Qt.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        tr = QTransform()
        tr.translate(W / 2.0, float(H))
        tr.scale(self.sx * self.flip, self.sy)
        tr.rotate(self.tilt * (1 if self.flip > 0 else -1))
        tr.translate(-pm0.width() / 2.0, -float(pm0.height()))
        p.setTransform(tr)
        p.drawPixmap(0, 0, pm0)
        p.end()
        self.img.setPixmap(canvas)

    def _paint(self, sx=1.0, sy=1.0):
        """兼容老调用：只改缩放后重绘"""
        self.sx, self.sy = sx, sy
        self._render()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        g = self.img.geometry()
        cx, cy = g.center().x(), g.bottom() + 6
        sleeping = self.mood == 'sleep'
        # 影子：跳得越高越小越淡，落地瞬间最深——有了它人才像站在桌上
        k = max(0.0, 1.0 - self.lift / 90.0)
        wide = 1.10 if sleeping else 1.0      # 躺着的人影是横向一片
        flat = 0.60 if sleeping else 1.0
        for ws, a in ((0.46, 0.10), (0.32, 0.13), (0.20, 0.17)):
            w = g.width() * ws * wide * (0.78 + 0.32 * k)
            h = 18.0 * flat * (0.72 + 0.35 * k)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(26, 22, 38, int(255 * a * (0.62 + 0.38 * k)) + 10)))
            p.drawEllipse(QPointF(cx, cy), w / 2.0, h / 2.0)
        # 睡觉时头顶飘 Z
        if sleeping:
            f = QFont('Arial', 12)
            f.setBold(True)
            p.setFont(f)
            x0 = g.left() + g.width() * 0.44
            y0 = g.top() + g.height() * 0.34
            for i in range(3):
                ph = (self._zphase + i / 3.0) % 1.0
                x = x0 + 22 * ph + 6 * math.sin(ph * 7)
                y = y0 - 52 * ph
                alpha = int(200 * math.sin(ph * math.pi))
                p.setPen(QPen(QColor(90, 126, 205, max(0, alpha))))
                p.drawText(QPointF(x, y), 'Z' if i % 2 == 0 else 'z')
        p.end()

    # ---------------------------------------------------------------- 动画
    def _tick(self):
        dt = FRAME_MS / 1000.0
        self.t += dt
        sx, sy, lift, tilt = self._breath()

        # 睡觉：翻身（不定时）
        if self.mood == 'sleep':
            if self._flipanim is None and self.t > self._next_flip_at:
                self._flipanim = {'t': 0.0, 'sign': random.choice((-1, 1)),
                                  'dur': random.uniform(1.0, 1.35), 'done': False}
                self._next_flip_at = self.t + random.uniform(4.5, 9.0)
            if self._flipanim:
                a = self._flipanim
                a['t'] += dt
                u = min(1.0, a['t'] / a['dur'])
                # 0.1→0.95 之间起落，中间那一下换边
                env = math.sin(math.pi * max(0.0, min(1.0, (u - 0.08) / 0.84)))
                tilt += a['sign'] * 11.0 * env
                sy *= 1.0 - 0.07 * env
                sx *= 1.0 + 0.03 * env
                lift -= 2.5 * env
                if not a['done'] and u > 0.5:
                    self.flip *= -1
                    a['done'] = True
                if u >= 1.0:
                    self._flipanim = None
            self._zphase = (self._zphase + dt * 0.42) % 1.0

        # 待机小跳：蹲 -> 腾空 -> 落地压扁回弹
        # 站着的时候，隔一阵子随机演一个打钩的动画（频率不高，绝不打断睡觉/干活）
        if (self.mood == 'idle' and not self._busy and not self._locked()
                and self._jump is None and self._picked_cache and self.t > self._next_anim_at):
            self._random_idle_anim()

        if self._jump is None and self._can_fidget() and self.t > self._next_jump_at:
            self._jump = {'t': 0.0, 'h': random.uniform(9, 17),
                          'dur': random.uniform(0.52, 0.68)}
            self._next_jump_at = self.t + random.uniform(2.6, 7.4)
        if self._jump:
            j = self._jump
            j['t'] += dt
            tt, pre, air, land = j['t'], 0.13, j['dur'], 0.22
            if tt < pre:
                u = tt / pre
                s = math.sin(u * math.pi / 2)
                sy *= 1 - 0.11 * s
                sx *= 1 + 0.08 * s
            elif tt < pre + air:
                u = (tt - pre) / air
                lift += 4 * j['h'] * u * (1 - u)
                st = 1 + 0.05 * math.sin(u * math.pi)
                sy *= st
                sx *= 2 - st
            elif tt < pre + air + land:
                u = (tt - pre - air) / land
                c = math.sin(u * math.pi) * math.exp(-2.6 * u)
                sy *= 1 - 0.17 * c
                sx *= 1 + 0.13 * c
            else:
                self._jump = None

        # 换表情时弹一下，别硬切
        if self._pop > 0:
            self._pop = max(0.0, self._pop - dt)
            s = math.sin((self._pop / 0.26) * math.pi)
            sy *= 1 + 0.055 * s
            sx *= 1 - 0.035 * s

        # 被拎起来：拉长一点，脚离地
        if self.dragging:
            sy *= 0.97
            sx *= 1.03
            lift = 0.0

        self.sx, self.sy, self.lift, self.tilt = sx, sy, lift, tilt

        # 序列动画：work 循环，attention/salute 播一遍就停在最后一帧
        seq = self.seq.get(self.mood)
        if seq:
            self.seq_t += 1
            if self.seq_t >= SEQ_STEP.get(self.mood, 3):
                self.seq_t = 0
                if self.mood == 'work':
                    self.seq_i = (self.seq_i + 1) % len(seq)
                else:
                    self.seq_i = min(self.seq_i + 1, len(seq) - 1)

        # 只在参数真的变了才重绘/挪窗口，30fps 全量刷会白烧 CPU
        sig = (round(self.sx, 3), round(self.sy, 3), round(self.tilt, 1),
               self.flip, self.mood, self.seq_i)
        if sig != self._last_sig:
            self._last_sig = sig
            self._render()
        if not self.dragging:
            q = int(round(self.lift))
            if q != self._last_lift:
                self._last_lift = q
                self.move(int(self._bx), int(round(self._by - self.lift)))
            elif self.x() != int(self._bx):
                self.move(int(self._bx), int(round(self._by - self.lift)))
        self.update()

    def _breath(self):
        """呼吸：胸口起伏 + 轻微漂浮。睡觉更慢更深，工作更急一点"""
        if self.mood == 'work':
            ph = math.sin(self.t * 3.4 - math.pi / 2)
            return (1 - 0.006 * ph, 1 + 0.010 * ph,
                    1.5 + 1.5 * math.sin(self.t * 3.4 - math.pi / 2), 0.0)
        sleep = self.mood == 'sleep'
        period = 4.8 if sleep else 3.6
        amp = 0.030 if sleep else 0.017
        ph = math.sin((self.t % period) / period * TAU - math.pi / 2)
        sy = 1 + amp * ph
        sx = 1 - amp * 0.62 * ph
        lift = 0.0 if sleep else 2.2 + 2.2 * math.sin(self.t * TAU / 5.4 - math.pi / 2)
        return (sx, sy, lift, 0.0)

    def _can_fidget(self):
        # 立正/敬礼是正经事，别在这时候蹦跶
        return self.mood in ('idle', 'happy', 'wave', 'shout')

    def _random_idle_anim(self):
        """站街时随便演一个打钩的动画，演完自己回待机"""
        keys = [k for k in self._picked_cache if k in self.frames and k != 'idle']
        self._next_anim_at = self.t + random.uniform(26.0, 55.0)   # 下次隔久一点
        if not keys:
            return
        k = random.choice(keys)
        print(f'[动画] 站街随机播 {k}', flush=True)
        self.set_mood(k, hold_ms=random.randint(1500, 2600))

    def _lock(self, sec):
        self._lock_until = max(self._lock_until, self.t + sec)

    def _locked(self):
        return self.t < self._lock_until

    def _random_idle(self):
        self.idle_seconds += 9
        if self.mood != 'idle':
            return
        if self.idle_seconds > 200:
            self.set_mood('sleep')
            return
        if random.random() < 0.45:
            self.set_mood('wave' if random.random() < 0.5 else 'happy', 3800)

    # ---------------------------------------------------------------- 接口
    def set_mood(self, mood, hold_ms=0, force=False):
        if self._3d_on():
            self.pet3d.set_mood(mood, hold_ms, force)
            return
        if mood not in self.frames:
            mood = 'idle'
        # 正在演立正敬礼：任务状态、闲聊气泡都不许改姿势，只能换气泡
        if not force and self._locked() and mood != self.mood and mood != 'sleep':
            return
        changed = mood != self.mood
        self.mood = mood
        if changed:
            self.seq_i = 0            # 序列动画（立正喊到等）从头播
            self.seq_t = 0
            self._pop = 0.26
            self._jump = None
            self._flipanim = None
            if mood == 'sleep':
                self._next_flip_at = self.t + random.uniform(2.2, 4.0)
        self._render()
        if hold_ms:
            QTimer.singleShot(hold_ms, self._back_home)

    def set_work(self, on):
        """执行任务时切到工作动画，任务结束回到待机"""
        if self._3d_on():
            self.pet3d.set_work(on)
            return
        self._busy = bool(on)
        if self._locked():          # 立正敬礼期间先记账，演完再看
            return
        if on:
            if self.mood == 'sleep' or 'work' not in self.frames:
                return
            self.mood = 'work'
            self.seq_i = 0
            self.seq_t = 0
            self._pop = 0.26
            self._render()
        elif self.mood == 'work':
            self.set_mood('idle')

    def _demo_work(self):
        self.set_work(True)
        QTimer.singleShot(5000, lambda: self.set_work(False))

    # ---------------------------------------------------------------- 睡前动画
    def _picked_anims(self):
        """打钩的动画（睡觉本身不算）"""
        lst = (self.cfg.get('pet', {}) or {}).get('sleep_anims') or []
        return [k for k in lst if k in dict(ANIMS) and k != 'sleep']

    def _save_pet_cfg(self):
        try:
            from app_paths import save_config
            save_config(self.cfg)
        except Exception:
            pass

    def _toggle_anim(self, key, on):
        lst = self._picked_anims()
        if on and key not in lst:
            lst.append(key)
        if not on and key in lst:
            lst.remove(key)
        self.cfg.setdefault('pet', {})['sleep_anims'] = lst
        self._picked_cache = [k for k in lst if k in dict(ANIMS) and k != 'sleep']
        self._next_anim_at = self.t + random.uniform(3.0, 8.0)
        self._save_pet_cfg()
        print(f'[动画] 站街随机播放：{lst or "空"}', flush=True)

    def clear_pre_sleep(self):
        self.cfg.setdefault('pet', {})['sleep_anims'] = []
        self._picked_cache = []
        self._save_pet_cfg()
        self.bubble.popup('动画都取消了', 2500)

    def preview_pre_sleep(self):
        keys = self._picked_anims()
        if not keys:
            self.bubble.popup('还没打钩呢，右键 → 动画 里选几个', 3500)
            return
        random.shuffle(keys)
        self._run_pre_sleep(keys, lambda: self.set_mood('idle', force=True))

    def _run_pre_sleep(self, keys, done):
        """把打钩的动画乱序播一遍，播完再进睡觉"""
        if not keys:
            if done:
                done()
            return
        k = keys[0]
        if k in self.frames:
            self.set_mood(k, force=True)
        QTimer.singleShot(PRE_SLEEP_MS, lambda: self._run_pre_sleep(keys[1:], done))

    def demo_anim(self, key, ms=2200):
        """菜单里单击演示：不管当前在干嘛，演 2.2 秒再回原本的状态"""
        if self._3d_on():
            self.idle_seconds = 0
            self.pet3d.demo_anim(key, ms)
            return
        if key not in self.frames:
            self.bubble.popup(f'「{dict(ANIMS).get(key, key)}」的图还没做', 2500)
            return
        self.idle_seconds = 0
        back = 'work' if self._busy else 'idle'
        self.set_mood(key, force=True)
        QTimer.singleShot(ms, lambda: self.set_mood(back, force=True))

    def _do_sleep(self, from_work=False):
        self.set_mood('sleep', force=True)
        self.bubble.popup('小疯累了不干活了睡觉去了！' if from_work else '那我睡会儿', 6000)
        self.raise_()

    def sleep_now(self, from_work=False):
        """睡觉指令：先把打钩的动画乱序演一遍，再躺下"""
        self.idle_seconds = 0
        if self._3d_on():
            keys = self._picked_anims()
            random.shuffle(keys)
            self.pet3d.sleep_now(from_work=from_work, keys=keys)
            return
        keys = self._picked_anims()
        if keys and self.mood != 'sleep':
            random.shuffle(keys)
            self._run_pre_sleep(keys, lambda: self._do_sleep(from_work))
            return
        self._do_sleep(from_work)

    def sleep_with(self, text, voice=True):
        """干完活说一句再睡（气泡 + 疯少音色）"""
        self.idle_seconds = 0
        if self._3d_on():
            self.pet3d.sleep_with(text)
            if voice:
                try:
                    from tts import speak
                    speak(text)
                except Exception:
                    pass
            return
        self.set_mood('sleep')
        self.bubble.popup(text, 7000)
        self.raise_()
        if voice:
            try:
                from tts import speak
                speak(text)
            except Exception:
                pass

    # ---------------------------------------------------------------- 交互
    def say(self, text, mood='idle', ms=7000):
        self.idle_seconds = 0
        if self._3d_on():
            self.pet3d.say(text, mood, ms)
            return
        # 干活时、或正在立正敬礼：只弹气泡，别用说话表情把动作顶掉
        if self.mood == 'work' or self._locked():
            self.bubble.popup(text, ms)
            self.raise_()
            return
        self.set_mood(mood, hold_ms=min(ms, 9000))
        self.bubble.popup(text, ms)
        self.raise_()

    def _stop_task(self):
        """真停：把正在跑的签到/看播掐掉，不只是挂个"暂停"的牌子"""
        if not self.engine:
            return
        self.engine.hard_stop()
        self.say('收到，停手了', 'wave', 3000)

    def _resume_task(self):
        if self.engine:
            self.engine.resume_work()
        self.say('好，继续待命', 'wave', 3000)

    def _back_home(self):
        if self._busy and 'work' in self.frames and self.mood != 'sleep':
            self.set_mood('work')
        else:
            self.set_mood('idle', force=True)

    def wake(self):
        if self._3d_on():
            self.pet3d.wake()
            return
        if self.mood == 'sleep':
            self._jump = {'t': 0.0, 'h': 16.0, 'dur': 0.6}   # 惊醒弹一下
            self.set_mood('wave', 3000)
            self.bubble.popup('嗯？我醒着呢！', 2500)

    def attention(self, text=''):
        """立正：只做动作，不喊「99412」（喊到留给敬礼）"""
        if self._3d_on():
            self.idle_seconds = 0
            self.pet3d.attention(text)
            return
        seq = self.seq.get('attention')
        dur = (len(seq) / float(ATT_FPS)) if seq else 1.2
        self.idle_seconds = 0
        self._lock(dur + 0.2)
        self.raise_()
        self._jump = None
        self._flipanim = None
        self.mood = 'attention' if 'attention' in self.frames else 'idle'
        self.seq_i = 0
        self.seq_t = 0
        self._pop = 0.3
        self._render()
        if text:
            self.bubble.popup(text, int(dur * 1000))
        QTimer.singleShot(int(dur * 1000) + 120, self._back_home)

    def salute(self, text='99412，到！', voice=True):
        """敬礼：摆敬礼姿势，只有这里喊「99412，到！」"""
        if self._3d_on():
            self.idle_seconds = 0
            self.pet3d.salute(text)
            if voice:
                try:
                    from tts import speak, VOICE_DIR
                    clip = os.path.join(VOICE_DIR, 'salute_clip.wav')
                    speak(text, file=clip if os.path.exists(clip) else None)
                except Exception:
                    pass
            return
        dur = 4.0
        self.idle_seconds = 0
        self._lock(dur + 0.2)
        self.raise_()
        self._jump = None
        self._flipanim = None
        if 'salute' in self.frames:
            self.mood = 'salute'
        else:
            self.mood = 'attention' if 'attention' in self.frames else 'idle'
        self.seq_i = 0
        self.seq_t = 0
        self._pop = 0.3
        self._render()
        self.bubble.popup(text, int(dur * 1000))
        if voice:
            try:
                from tts import speak, VOICE_DIR
                clip = os.path.join(VOICE_DIR, 'salute_clip.wav')
                speak(text, file=clip if os.path.exists(clip) else None)
            except Exception:
                pass
        QTimer.singleShot(int(dur * 1000) + 120, self._back_home)

    def _play_fx(self, key, dur, text=''):
        if self._locked() or key not in self.seq:
            return
        self.idle_seconds = 0
        self.raise_()
        self._lock(dur + 0.15)
        self._jump = None
        self._flipanim = None
        self.mood = key
        self.seq_i = 0
        self.seq_t = 0
        self._pop = 0.25
        self._render()
        if text:
            self.bubble.popup(text, int(dur * 1000))
        QTimer.singleShot(int(dur * 1000), self._back_home)

    def hammer_hit(self):
        if self._3d_on():
            self.pet3d.hammer_hit()
            return
        self._play_fx('hammer', len(self.seq.get('hammer') or []) * 0.066, '咚！')

    def slap_face(self):
        if self._3d_on():
            self.pet3d.slap_face()
            return
        self._play_fx('slap', len(self.seq.get('slap') or []) * 0.066, '啪！')

    def _jump_once(self):
        if self._3d_on():
            self.pet3d.demo_anim('jump', 1000)
            return
        self._jump = {'t': 0.0, 'h': 15.0, 'dur': 0.6}

    def _toggle_3d_mode(self):
        if os.path.isfile(os.path.join(ROOT, 'module-lock.json')):
            self.open_module_manager()
            dlg = getattr(getattr(self,'modules',None), '_ui', None)
            if dlg:
                dlg.select_renderer(not self._3d_on())
            return
        p3 = self.cfg.setdefault('pet3d', {})
        try:
            self.switch_renderer(not self._3d_on())
            p3['enabled'] = self._3d_on()
            self._save_pet_cfg()
        except Exception as exc:
            self.bubble.popup(str(exc), 4500)

    def _toggle_everyday_auto(self, enabled):
        self.cfg.setdefault('pet3d', {})['everyday_auto'] = bool(enabled)
        if self._3d_on():
            self.pet3d.set_everyday_auto(enabled)
        self._save_pet_cfg()

    def _add_everyday_menu(self, menu, animations):
        pet = self.pet3d
        if not pet.daily_actions or not pet.expressions:
            return
        animations.addSeparator()
        for group in ('日常', '互动'):
            sub = animations.addMenu(group + '动作')
            for name, entry in pet.daily_actions.items():
                if entry['group'] == group:
                    action = sub.addAction(entry['title'])
                    action.triggered.connect(lambda _=False, k=name: self._chosen_3d('move',k))
        animations.addSeparator()
        automatic = animations.addAction('自动小动作和表情')
        automatic.setCheckable(True)
        automatic.setChecked(bool((self.cfg.get('pet3d') or {}).get('everyday_auto', True)))
        automatic.toggled.connect(self._toggle_everyday_auto)
        faces = menu.addMenu('3D 表情')
        faces.addAction('恢复自然表情', lambda: pet.show_expression(''))
        for name, entry in pet.expressions.items():
            if name in ('smile', 'shy', 'focus'):
                faces.addSeparator()
            action = faces.addAction(entry['title'])
            action.triggered.connect(lambda _=False, k=name: self._chosen_3d('face',k))

    def _chosen_3d(self, kind, key):
        if not self._3d_on():
            return
        if kind == 'face':
            self.pet3d.show_expression(key)
        else:
            self.demo_anim(key, 19200 if key=='xiaoyemao' else 2200)
        if getattr(self,'growth',None):
            self.growth.event(kind,key)

    def _app_state(self, force=False):
        """三项都认到（应用宝进程 / 抖音窗口 / 窗口可见）才算已链接"""
        try:
            import dywin
            return dywin.app_link_state(force=force)
        except Exception:
            return {'androws': False, 'douyin': False, 'visible': False, 'linked': False}

    def fan_club_sign(self):
        """粉丝团签到：进钱包 → 粉丝团，只在手动点、且已检测到应用宝抖音时执行一次"""
        eng = getattr(self, 'engine', None)
        if not eng:
            self.say('签到引擎还没准备好', 'sleep', 4000)
            return
        if not self._app_state(force=True).get('linked'):
            self.say('没检测到应用宝抖音，先把抖音打开再点', 'sleep', 4500)
            return
        self.say('好，我去钱包里签到', 'wave', 4000)
        eng.run_once('sign')

    def _salute_step2(self):
        """第二步：敬礼。锁定期内直接改姿势，绕过 set_mood 的拦截"""
        if self._locked() or self.mood in ('salute', 'sleep'):
            self.mood = 'salute' if 'salute' in self.frames else 'attention'
            self.seq_i = 0
            self.seq_t = 0
            self._render()

    def mousePressEvent(self, e):
        self.idle_seconds = 0
        if self.mood == 'sleep':
            self.wake()
        if e.button() == Qt.LeftButton:
            self.dragging = True
            self.drag_off = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.raise_()
        elif e.button() == Qt.RightButton:
            self._menu(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self.dragging:
            np = e.globalPosition().toPoint() - self.drag_off
            self.move(np)
            self._bx, self._by = np.x(), np.y()

    def mouseReleaseEvent(self, e):
        if self.dragging:
            self.dragging = False
            self._bx, self._by = self.x(), self.y() + int(self.lift)
            self._jump = {'t': 0.0, 'h': 7.0, 'dur': 0.42}   # 放下时轻轻落地
            self._save_pos()

    def mouseDoubleClickEvent(self, e):
        # 摸头（头顶）→ 大锤；摸脸（眼睛/脸颊）→ 大巴掌；摸身上 → 原来那样嘿嘿笑
        y = e.position().y() / float(max(1, self.height()))
        if y < 0.30:
            self.hammer_hit()
        elif y < 0.55:
            self.slap_face()
        else:
            self._jump = {'t': 0.0, 'h': 18.0, 'dur': 0.6}
            self.say('嘿嘿，摸摸头～', 'happy', 3000)

    def _save_pos(self):
        if not self.cfg:              # 预览/测试用的空实例，别把真配置写没了
            return
        try:
            from app_paths import save_config
            self.cfg.setdefault('pet', {})
            self.cfg['pet']['pos'] = {'x': int(self._bx), 'y': int(self._by)}
            save_config(self.cfg)
        except Exception:
            pass

    def _menu(self, gpos):
        # Godot 独立接收右键。用非阻塞菜单，避免 exec() 嵌套事件循环。
        self._dismiss_context_menu()
        menu = self._build_menu()
        self._context_menu = menu
        menu.aboutToHide.connect(self._on_context_menu_hidden)
        menu.popup(gpos)

    def _dismiss_context_menu(self):
        menu = self._context_menu
        if menu is not None:
            menu.close()

    def _on_context_menu_hidden(self):
        menu = self.sender()
        if self._context_menu is menu:
            self._context_menu = None
        # 等当前信号和菜单项的 triggered 回调处理完再释放所有子菜单。
        menu.deleteLater()

    def open_module_manager(self):
        """打开功能模块窗口：勾选/取消要显示和运行的功能，保存后自动重启"""
        mgr = getattr(self, 'modules', None)
        if mgr is None:
            self.bubble.popup('模块系统还没准备好', 3000)
            return
        try:
            mgr.open_ui()
        except Exception as e:
            print('[modules] 打开功能模块窗口失败：', e, flush=True)
            self.bubble.popup('打开功能模块窗口失败：' + str(e)[:60], 5000)

    def open_log_window(self):
        """活日志：每秒把新写的行接进来，不用每次重新打开文件"""
        from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
                                       QPushButton, QCheckBox, QLabel)
        old = getattr(self, '_logdlg', None)
        if old is not None:
            try:
                old.show()
                old.raise_()
                old.activateWindow()
                return
            except Exception:
                self._logdlg = None

        path = _log('app.log')
        dlg = QDialog(self)
        dlg.setWindowTitle('运行日志 · 实时')
        dlg.resize(800, 580)
        dlg.setStyleSheet(T.dialog_qss(console=True))
        v = QVBoxLayout(dlg)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(10)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        title = QLabel('运行日志')
        title.setObjectName('dlgTitle')
        tcol.addWidget(title)
        tip = QLabel('正在监听 app.log，新内容会自动接在末尾')
        tip.setObjectName('dlgSub')
        tcol.addWidget(tip)
        head.addLayout(tcol)
        head.addStretch(1)
        auto = QCheckBox('自动滚到底')
        auto.setChecked(True)
        head.addWidget(auto)
        head.addWidget(window_pin.make_pin_button(dlg, 'log'))
        v.addLayout(head)

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setMaximumBlockCount(4000)      # 只留最近 4000 行，久了也不卡
        v.addWidget(view, 1)

        state = {'pos': 0}

        def read_new(first=False):
            try:
                with open(path, 'rb') as f:
                    if first:
                        f.seek(0, 2)
                        size = f.tell()
                        f.seek(max(0, size - 120000))
                        state['pos'] = size
                    else:
                        f.seek(state['pos'])
                    data = f.read()
                    if not first:
                        state['pos'] = f.tell()
                    return data.decode('utf-8', 'ignore')
            except Exception:
                return ''

        first = read_new(True)
        if first:
            view.setPlainText(first)
            view.moveCursor(QTextCursor.End)

        def tick():
            data = read_new()
            if not data:
                return
            sb = view.verticalScrollBar()
            stick = auto.isChecked() and sb.value() >= sb.maximum() - 8
            view.moveCursor(QTextCursor.End)
            view.insertPlainText(data)
            if stick:
                sb.setValue(sb.maximum())

        timer = QTimer(dlg)
        timer.setInterval(800)
        timer.timeout.connect(tick)
        timer.start()

        foot = QHBoxLayout()
        foot_tip = QLabel('日志文件：app.log')
        foot_tip.setObjectName('dlgFoot')
        foot.addWidget(foot_tip)
        foot.addStretch(1)
        b_open = QPushButton('打开所在文件夹')
        b_open.setAutoDefault(False)
        b_open.clicked.connect(lambda: os.startfile(ROOT))
        b_clear = QPushButton('清屏')
        b_clear.setAutoDefault(False)
        b_clear.setToolTip('只清这个窗口的显示，不会删日志文件')
        b_clear.clicked.connect(view.clear)
        b_close = QPushButton('关闭')
        b_close.setDefault(True)
        b_close.clicked.connect(dlg.close)
        foot.addWidget(b_open)
        foot.addWidget(b_clear)
        foot.addWidget(b_close)
        v.addLayout(foot)

        def bye():
            timer.stop()
            self._logdlg = None

        dlg.finished.connect(bye)
        dlg.setAttribute(Qt.WA_DeleteOnClose, False)
        self._logdlg = dlg
        dlg.show()

    # ------------------------------------------------------------ 使用说明
    def open_help_window(self):
        """使用说明：窗口样式跟运行日志、更新日志一致"""
        from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
                                       QPushButton, QLabel)
        old = getattr(self, '_helpdlg', None)
        if old is not None:
            try:
                old.show()
                old.raise_()
                old.activateWindow()
                return
            except Exception:
                self._helpdlg = None

        dlg = QDialog(self)
        dlg.setWindowTitle('使用说明')
        dlg.resize(760, 620)
        dlg.setStyleSheet(T.dialog_qss(console=False))
        v = QVBoxLayout(dlg)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        head_row = QHBoxLayout()
        hcol = QVBoxLayout()
        hcol.setSpacing(2)
        title = QLabel('使用说明')
        title.setObjectName('dlgTitle')
        hcol.addWidget(title)
        sub = QLabel('右键菜单和狮心会开播榜的用法，都在这儿')
        sub.setObjectName('dlgSub')
        hcol.addWidget(sub)
        head_row.addLayout(hcol, 1)
        head_row.addWidget(window_pin.make_pin_button(dlg, 'help'), 0, Qt.AlignTop)
        v.addLayout(head_row)

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(HELP_TEXT)
        view.moveCursor(QTextCursor.Start)
        v.addWidget(view, 1)

        foot = QHBoxLayout()
        foot_tip = QLabel('小疯桌宠 · 使用说明')
        foot_tip.setObjectName('dlgFoot')
        foot.addWidget(foot_tip)
        foot.addStretch(1)
        b_data = QPushButton('打开数据目录')
        b_data.setAutoDefault(False)
        b_data.clicked.connect(lambda: os.startfile(os.path.join(ROOT, 'data')))
        b_close = QPushButton('关闭')
        b_close.setDefault(True)
        b_close.clicked.connect(dlg.close)
        foot.addWidget(b_data)
        foot.addWidget(b_close)
        v.addLayout(foot)

        def bye():
            self._helpdlg = None

        dlg.finished.connect(bye)
        dlg.setAttribute(Qt.WA_DeleteOnClose, False)
        self._helpdlg = dlg
        dlg.show()

    # ------------------------------------------------------------ 更新日志
    def open_changelog_window(self):
        """更新日志：窗口样式跟运行日志一致，内容按版本从新到旧"""
        from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
                                       QPushButton, QLabel)
        old = getattr(self, '_changelogdlg', None)
        if old is not None:
            try:
                old.show()
                old.raise_()
                old.activateWindow()
                return
            except Exception:
                self._changelogdlg = None

        dlg = QDialog(self)
        dlg.setWindowTitle('更新日志')
        dlg.resize(760, 580)
        dlg.setStyleSheet(T.dialog_qss(console=False))
        v = QVBoxLayout(dlg)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        head_row = QHBoxLayout()
        hcol = QVBoxLayout()
        hcol.setSpacing(2)
        title = QLabel('更新日志')
        title.setObjectName('dlgTitle')
        hcol.addWidget(title)
        sub = QLabel('最近版本改了什么，按时间从新到旧')
        sub.setObjectName('dlgSub')
        hcol.addWidget(sub)
        head_row.addLayout(hcol, 1)
        head_row.addWidget(window_pin.make_pin_button(dlg, 'changelog'), 0, Qt.AlignTop)
        v.addLayout(head_row)

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(CHANGELOG_TEXT)
        view.moveCursor(QTextCursor.Start)
        v.addWidget(view, 1)

        foot = QHBoxLayout()
        try:
            import updater
            ver = updater.local_version()
        except Exception:
            ver = ''
        foot_tip = QLabel(f'当前版本：v{ver}' if ver else '小疯桌宠')
        foot_tip.setObjectName('dlgFoot')
        foot.addWidget(foot_tip)
        foot.addStretch(1)
        b_close = QPushButton('关闭')
        b_close.setDefault(True)
        b_close.clicked.connect(dlg.close)
        foot.addWidget(b_close)
        v.addLayout(foot)

        dlg.setAttribute(Qt.WA_DeleteOnClose, False)
        self._changelogdlg = dlg
        dlg.show()

    # ------------------------------------------------------------ 检查更新
    def check_update(self):
        if self._updating:
            self.bubble.popup('正在更新呢，等它跑完', 3000)
            return
        self.bubble.popup('正在检查更新…', 3000)

        def job():
            try:
                import updater
                info = updater.check()
            except Exception as e:
                info = {'ok': False, 'reason': f'检查失败：{e}'}
            info['stage'] = 'check'
            self.upd.emit(info)

        threading.Thread(target=job, daemon=True).start()

    def _on_upd(self, info):
        from PySide6.QtWidgets import QMessageBox
        stage = info.get('stage')
        if stage == 'check':
            if not info.get('ok'):
                self.bubble.popup(info.get('reason') or '检查更新失败', 9000)
                return
            if not info.get('newer'):
                self.bubble.popup(f'已是最新版本 v{info.get("current")}', 5000)
                return
            notes = ('\n' + info['notes']) if info.get('notes') else ''
            ask = (f'发现新版本 v{info["version"]}（当前 v{info["current"]}）{notes}\n\n'
                   f'只覆盖代码，名单、登录态、音色都不动。现在更新吗？')
            if QMessageBox.question(self, '检查更新', ask,
                                    QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.Yes) != QMessageBox.Yes:
                return
            self._updating = True
            self.bubble.popup('正在下载新版本…', 8000)

            def job():
                try:
                    import updater
                    p = updater.download(info)
                    n = updater.apply_zip(p)
                    try:
                        os.remove(p)
                    except Exception:
                        pass
                    self.upd.emit({'stage': 'done', 'version': info['version'], 'n': n})
                except Exception as e:
                    self.upd.emit({'stage': 'fail', 'reason': str(e)})

            threading.Thread(target=job, daemon=True).start()
        elif stage == 'done':
            self._updating = False
            ans = QMessageBox.question(
                self, '更新完成',
                f'已经更新到 v{info.get("version")}，覆盖了 {info.get("n")} 个代码文件。\n'
                f'现在重启桌宠生效？',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if ans == QMessageBox.Yes:
                try:
                    import updater
                    updater.restart()
                except Exception:
                    pass
                QApplication.instance().quit()
        elif stage == 'fail':
            self._updating = False
            self.bubble.popup('更新失败：' + (info.get('reason') or '未知原因'), 10000)

    # ------------------------------------------------------------ 签到自检
    def check_sign(self):
        self.bubble.popup('正在自检签到…', 5000)

        def job():
            try:
                import dywin
                info = dywin.diagnose()
            except Exception as e:
                info = {'androws_running': False, 'windows': [], 'picked': None, 'error': str(e)}
            info['stage'] = 'sign'
            self.signchk.emit(info)

        threading.Thread(target=job, daemon=True).start()

    def _on_signchk(self, info):
        from PySide6.QtWidgets import QMessageBox
        wins = info.get('windows') or []
        picked = info.get('picked')
        if not info.get('androws_running'):
            title = '没找到应用宝（Androws.exe）'
            body = '先手动打开应用宝里的抖音，停在首页，再点一次「粉丝团签到自检」。'
        elif picked:
            title = '认到了抖音窗口'
            ocr = info.get('ocr') or {}
            seen = '、'.join(k for k, v in ocr.items() if v) if ocr else ''
            body = (f'标题：{picked.get("title") or "（空）"}\n'
                    f'位置：{picked.get("x")},{picked.get("y")}　尺寸：{picked.get("w")}×{picked.get("h")}\n'
                    + (f'截图里看到：{seen}\n' if seen else
                       ('截图 OCR 没认出关键词，可能停在别的页面\n' if ocr else ''))
                    + '截图：docs\\screenshots\\sign_check.png')
        else:
            title = '应用宝开着，但没认到抖音窗口'
            body = f'扫到 {len(wins)} 个窗口，都不是竖屏/标题含抖音。看 docs\\screenshots\\sign_check.txt 里的清单。'
        detail = '\n'.join(
            f'{w.get("title") or "（无标题）"} | {w.get("cls")} | {w.get("w")}x{w.get("h")}'
            f' | {"显示" if w.get("visible") else "隐藏"}'
            for w in wins[:20]) or '（没扫到窗口）'
        box = QMessageBox(self)
        box.setWindowTitle('粉丝团签到自检')
        box.setIcon(QMessageBox.Information)
        box.setText(title)
        box.setInformativeText(body)
        box.setDetailedText(detail)
        open_btn = box.addButton('打开截图文件夹', QMessageBox.ActionRole)
        box.addButton('知道了', QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            try:
                os.startfile(SHOT_DIR)
            except Exception:
                pass

    def _toggle_mic(self, on):
        v = getattr(self, 'voice', None)
        if not v:
            return
        v.set_paused(not on)
        try:
            v.log('[语音] 麦克风接收：' + ('开' if on else '关'))
        except Exception:
            pass
        self._save_voice_cfg(mic=bool(on))

    def _set_mic_level(self, lv):
        v = getattr(self, 'voice', None)
        if not v:
            return
        v.set_sensitivity(lv)
        try:
            v.log('[语音] 灵敏度改成：' + {1: '低', 2: '中', 3: '高'}.get(int(lv), '中'))
        except Exception:
            pass
        self._save_voice_cfg(mic_level=int(lv))

    def _save_voice_cfg(self, **kw):
        """把麦克风开关/灵敏度记进 config.json，下次启动照旧"""
        try:
            from app_paths import load_config, save_config
            cfg = load_config()
            cfg.setdefault('voice', {}).update(kw)
            save_config(cfg)
        except Exception as e:
            print('[语音] 设置没存上：', e, flush=True)

    # ------------------------------------------------------------ 菜单
    def _open_wardrobe(self):
        """小疯衣柜由 wardrobe 模块提供；没挂模块系统时（开发测试）直接开旧窗口。"""
        mods = getattr(self, 'modules', None)
        if mods is not None:
            inst = getattr(mods, 'instances', {}).get('wardrobe')
            if inst is not None and hasattr(inst, 'open'):
                inst.open()
            return
        self._wardrobe_dialog_open()

    def _wardrobe_dialog_open(self):
        if not self._3d_on() or not self.pet3d.wardrobe_ready:
            return
        if self._wardrobe_window is None:
            from wardrobe import Wardrobe
            self._wardrobe_window = Wardrobe(self.pet3d)
            self._wardrobe_window.finished.connect(self._wardrobe_closed)
        dialog = self._wardrobe_window
        dialog.showNormal()
        dialog.raise_()
        dialog.activateWindow()

    def _wardrobe_closed(self, result):
        if result and getattr(self,'growth',None) and self._3d_on():
            self.growth.event('outfit',self.pet3d.closet.current.get('top'))
        self._wardrobe_window = None

    def _build_menu(self):
        m = QMenu(self)
        m.setWindowFlags(m.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        m.setAttribute(Qt.WA_TranslucentBackground)
        m.setStyleSheet(T.menu_qss())
        m.setMinimumWidth(220)
        # ---- 功能模块（所有已启用模块的入口统一折叠到「功能模块」子菜单；没勾选就不出现） ----
        mods = getattr(self, 'modules', None)
        fm = m.addMenu('功能模块')
        added_mods = False
        if mods is not None:
            added_mods = mods.build_menu(fm)
        elif self._3d_on() and self.pet3d.wardrobe_ready:
            # 没挂模块系统（开发测试单独建 PetWindow）时保留旧的衣柜入口
            fm.addAction('小疯衣柜…', self._open_wardrobe)
            added_mods = True
        if added_mods:
            fm.addSeparator()
        fm.addAction('管理功能模块…', self.open_module_manager)
        p3on = bool((self.cfg.get('pet3d') or {}).get('enabled', True))
        label = '切换2D桌宠' if p3on else '切换3D桌宠'
        if os.path.isfile(os.path.join(ROOT, 'module-lock.json')):
            label = '切换到 2D…' if self._3d_on() else ('启用 3D 小疯…' if 'pet3d' in getattr(mods,'manifests',{}) else '下载 3D 小疯…')
        m.addAction(label,
                    self._toggle_3d_mode)
        m.addSeparator()
        hm = m.addMenu('帮助与日志')
        hm.addAction('使用说明', self.open_help_window)
        hm.addAction('更新日志', self.open_changelog_window)
        hm.addAction('运行日志', self.open_log_window)
        m.addSeparator()
        if self._3d_on():
            # ---- 3D 骨骼版：只显示 3D 动画 / 3D 表情，2D 的旧动画菜单不显示 ----
            m3d = m.addMenu('3D 动画')
            a_dance = QAction('小野猫（Q版舞蹈 · 原创配乐）', m3d)
            a_dance.triggered.connect(lambda _=False: self._chosen_3d('move','xiaoyemao'))
            m3d.addAction(a_dance)
            self._add_everyday_menu(m, m3d)
        else:
            # ---- 经典 2D：只显示 2D 的动画菜单，3D 动画 / 3D 表情不显示 ----
            # ---- 动画 A：打钩（站街随机播 + 睡前乱序播） ----
            am = m.addMenu('动画 · 打钩')
            picked = self._picked_anims()
            for key, label in ANIMS:
                a = QAction(label, am)
                if key == 'sleep':
                    a.setEnabled(False)     # 睡觉是收尾，不用勾
                    a.setText('睡觉')
                    am.addAction(a)
                    continue
                a.setCheckable(True)
                a.setChecked(key in picked)
                if key not in self.frames:
                    a.setText(label + ' · 缺帧')
                a.toggled.connect(lambda on, k=key: self._toggle_anim(k, on))
                am.addAction(a)
            am.addSeparator()
            am.addAction('试播一遍', self.preview_pre_sleep)
            am.addAction('全部取消打钩', self.clear_pre_sleep)

            # ---- 动画 B：演示（点一下立刻演一次） ----
            dm = m.addMenu('动画 · 单击演示')
            for key, label in ANIMS:
                if key == 'sleep':
                    dm.addAction('睡觉', lambda: self.sleep_now(from_work=(self.mood == 'work')))
                elif key == 'work':
                    dm.addAction('干活', self._demo_work)
                elif key == 'attention':
                    dm.addAction('立正', lambda: self.attention())
                elif key == 'salute':
                    dm.addAction('敬礼', lambda: self.salute())
                else:
                    a = QAction(label + (' · 缺帧' if key not in self.frames else ''), dm)
                    a.triggered.connect(lambda _=False, k=key: self.demo_anim(k))
                    dm.addAction(a)
            dm.addSeparator()
            dm.addAction('大锤砸头', self.hammer_hit)
            dm.addAction('大巴掌扇脸', self.slap_face)
            dm.addSeparator()
            dm.addAction('跳一下', self._jump_once)
        m.addSeparator()
        by = QAction('by 绝不不好色之图', m)
        by.setEnabled(False)          # 只作署名，点不动
        m.addAction(by)
        m.addAction('退出桌宠', QApplication.quit)
        # 动作分组也沿用右键菜单的皮肤。
        for sub in m.findChildren(QMenu):
            sub.setStyleSheet(m.styleSheet())
            sub.setWindowFlags(sub.windowFlags() | Qt.FramelessWindowHint
                               | Qt.NoDropShadowWindowHint)
            sub.setAttribute(Qt.WA_TranslucentBackground)
        return m
