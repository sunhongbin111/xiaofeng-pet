# -*- coding: utf-8 -*-
"""桌宠窗口：无边框、透明、置顶、不占任务栏

动画层做了三件事，让它不再是贴在桌面上的纸片：
  1. 整个人会「站」在一条影子线上——底部有软阴影，跳起来影子变小变淡
  2. 待机时轻轻漂浮 + 不定时蹦一下（蹲下→腾空→落地压扁再回弹）
  3. 睡觉会翻身：左右拖动、压一下、翻面，头上飘 Z
所有动作都遵守挤压拉伸（squash & stretch），以脚底为锚点，所以不会飘离地面。
"""
import os, random, math
from PySide6.QtCore import Qt, QTimer, QPoint, QPointF
from PySide6.QtGui import (QPixmap, QTransform, QAction, QPainter, QColor,
                           QFont, QPen, QBrush)
from PySide6.QtWidgets import (QWidget, QLabel, QMenu, QVBoxLayout, QApplication)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAME_DIR = os.path.join(ROOT, 'assets', 'frames')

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
]
PRE_SLEEP_MS = 1500     # 睡前乱序播放，每个动画停留多久

FRAME_MS = 33          # 约 30fps，再高对这种图看不出差别，纯粹烧 CPU
SHADOW_H = 26          # 窗口底部留给影子的高度
TAU = math.pi * 2


class Bubble(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet('''
            QLabel {
                background: rgba(255,255,255,238);
                color: #2b2b2b;
                border: 2px solid #ffd05a;
                border-radius: 14px;
                padding: 8px 12px;
                font-size: 13px;
            }''')
        self.hide()

    def popup(self, text, ms=6000):
        self.setText(text)
        self.setFixedWidth(240)
        self.adjustSize()
        self.show()
        QTimer.singleShot(ms, self.hide)


class PetWindow(QWidget):
    def __init__(self, engine=None, cfg=None):
        super().__init__()
        self.cfg = cfg or {}
        self.engine = engine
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

    # ---------------------------------------------------------------- 素材
    def _load_frames(self):
        for name in ('idle', 'wave', 'happy', 'sleep', 'hongbao', 'shout',
                     'attention', 'salute'):
            p = os.path.join(FRAME_DIR, f'{name}.png')
            if os.path.exists(p):
                self.frames[name] = QPixmap(p).scaledToHeight(self.height_px, Qt.SmoothTransformation)
        if 'idle' not in self.frames:
            ph = QPixmap(160, self.height_px)
            ph.fill(Qt.transparent)
            self.frames['idle'] = ph
        wdir = os.path.join(FRAME_DIR, 'work')
        if os.path.isdir(wdir):
            seq = []
            for f in sorted(os.listdir(wdir)):
                if f.lower().endswith('.png'):
                    seq.append(QPixmap(os.path.join(wdir, f))
                               .scaledToHeight(self.height_px, Qt.SmoothTransformation))
            if seq:
                self.seq['work'] = seq
                self.frames['work'] = seq[0]
        self.max_w = max(pm.width() for pm in self.frames.values())
        self.max_h = max(pm.height() for pm in self.frames.values())

    # ---------------------------------------------------------------- 绘制
    def _render(self):
        """以「脚底中心」为锚点做缩放/旋转/镜像，保证怎么动都踩在地上"""
        if self.mood == 'work' and self.seq.get('work'):
            pm0 = self.seq['work'][self.seq_i]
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

        # 工作循环：一帧约 300ms，保留原来的节奏
        if self.mood == 'work' and self.seq.get('work'):
            self.seq_t += 1
            if self.seq_t >= 9:
                self.seq_t = 0
                self.seq_i = (self.seq_i + 1) % len(self.seq['work'])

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
        if mood not in self.frames:
            mood = 'idle'
        # 正在演立正敬礼：任务状态、闲聊气泡都不许改姿势，只能换气泡
        if not force and self._locked() and mood != self.mood and mood != 'sleep':
            return
        changed = mood != self.mood
        self.mood = mood
        if changed:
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
            from engine import save_config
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
        keys = self._picked_anims()
        if keys and self.mood != 'sleep':
            random.shuffle(keys)
            self._run_pre_sleep(keys, lambda: self._do_sleep(from_work))
            return
        self._do_sleep(from_work)

    def sleep_with(self, text, voice=True):
        """干完活说一句再睡（气泡 + 疯少音色）"""
        self.idle_seconds = 0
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
        self.say('收到，停手了', 'attention', 3000)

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
        if self.mood == 'sleep':
            self._jump = {'t': 0.0, 'h': 16.0, 'dur': 0.6}   # 惊醒弹一下
            self.set_mood('wave', 3000)
            self.bubble.popup('嗯？我醒着呢！', 2500)

    def salute(self, text='九九四二一，到！', voice=True):
        """点名应答：立正 -> 敬礼 -> 保持一下 -> 回待机
        这 3.6 秒里锁住姿势，任务状态和别的气泡都顶不掉（之前会夹进打字/蹦跳）"""
        self.idle_seconds = 0
        self._lock(3.6)
        self.raise_()
        self._jump = None
        self._flipanim = None
        self.mood = 'attention' if 'attention' in self.frames else 'idle'
        self._pop = 0.3
        self._render()
        QTimer.singleShot(260, self._salute_step2)
        self.bubble.popup(text, 4000)
        if voice:
            try:
                from tts import speak
                speak(text)
            except Exception:
                pass
        QTimer.singleShot(3800, self._back_home)

    def _salute_step2(self):
        """第二步：敬礼。锁定期内直接改姿势，绕过 set_mood 的拦截"""
        if self._locked() or self.mood in ('salute', 'sleep'):
            self.mood = 'salute' if 'salute' in self.frames else 'attention'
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
        self._jump = {'t': 0.0, 'h': 18.0, 'dur': 0.6}
        self.say('嘿嘿，摸摸头～', 'happy', 3000)

    def _save_pos(self):
        try:
            from engine import save_config
            self.cfg.setdefault('pet', {})
            self.cfg['pet']['pos'] = {'x': int(self._bx), 'y': int(self._by)}
            save_config(self.cfg)
        except Exception:
            pass

    def _menu(self, gpos):
        self._build_menu().exec(gpos)

    def _build_menu(self):
        m = QMenu()
        m.setStyleSheet('''
            QMenu { background: #ffffff; border: 1px solid #ffd05a; border-radius: 10px; padding: 6px; }
            QMenu::item { padding: 7px 22px; border-radius: 6px; font-size: 13px; }
            QMenu::item:selected { background: #fff3cf; }
            QMenu::separator { height: 1px; background: #eeeeee; margin: 4px 8px; }
        ''')
        m.addAction('状态：' + (self.engine.status if self.engine else '待机')).setEnabled(False)
        m.addSeparator()
        if getattr(self, 'guild', None):
            m.addAction('狮心会开播榜', lambda: self.guild.show_centered())
            m.addAction('开/关 直播间签到', lambda: self.guild.toggle_sign_from_menu())
        if self.engine:
            m.addAction('立刻做粉丝团签到', lambda: self.engine.run_once('sign'))
            m.addAction('立刻开始看播', lambda: self.engine.run_once('watch'))
            m.addSeparator()
            a = QAction('停止当前任务', m)
            a.triggered.connect(self._stop_task)
            m.addAction(a)
            b = QAction('恢复工作', m)
            b.triggered.connect(self._resume_task)
            m.addAction(b)
        m.addAction('打开运行日志', lambda: os.startfile(os.path.join(ROOT, 'app.log')))
        m.addSeparator()
        # ---- 动画 A：打钩（站街随机播 + 睡前乱序播） ----
        am = m.addMenu('动画 · 打钩（站街/睡前播）')
        picked = self._picked_anims()
        for key, label in ANIMS:
            a = QAction(label, am)
            if key == 'sleep':
                a.setEnabled(False)     # 睡觉是收尾，不用勾
                a.setText('睡觉（最后的收尾）')
                am.addAction(a)
                continue
            a.setCheckable(True)
            a.setChecked(key in picked)
            if key not in self.frames:
                a.setText(label + '（缺帧）')
            a.toggled.connect(lambda on, k=key: self._toggle_anim(k, on))
            am.addAction(a)
        am.addSeparator()
        am.addAction(f'试播一遍（{len(picked)} 个，乱序）', self.preview_pre_sleep)
        am.addAction('全部取消打钩', self.clear_pre_sleep)

        # ---- 动画 B：演示（点一下立刻演一次） ----
        dm = m.addMenu('动画 · 单击演示')
        for key, label in ANIMS:
            if key == 'sleep':
                dm.addAction('睡觉（走完整流程）', lambda: self.sleep_now(from_work=(self.mood == 'work')))
            elif key == 'work':
                dm.addAction('干活（5 秒）', self._demo_work)
            elif key == 'salute':
                dm.addAction('敬礼（立正+敬礼，3.6 秒）', lambda: self.salute())
            else:
                a = QAction(label + ('（缺帧）' if key not in self.frames else ''), dm)
                a.triggered.connect(lambda _=False, k=key: self.demo_anim(k))
                dm.addAction(a)
        dm.addSeparator()
        dm.addAction('跳一下', lambda: setattr(self, '_jump', {'t': 0.0, 'h': 15.0, 'dur': 0.6}))
        m.addSeparator()
        m.addAction('退出桌宠', QApplication.quit)
        return m
