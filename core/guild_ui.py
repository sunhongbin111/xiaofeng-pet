# -*- coding: utf-8 -*-
"""狮心会 · 开播榜

点开就是一个窗口：谁在播、粉丝多少、头像长什么样，按粉丝数从高到低排。
勾上「开播通知」的主播，后台每分钟用网页版静静查一次（不碰你的抖音 App），
一开播就用疯少的音色喊一声。
"""
import os
import re
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal, QObject, QUrl
from PySide6.QtGui import QPixmap, QImage, QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QCheckBox, QLineEdit, QFrame)

import web_guild

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AVATAR_DIR = os.path.join(ROOT, 'assets', 'guild_avatars')
os.makedirs(AVATAR_DIR, exist_ok=True)


class AvatarLabel(QLabel):
    """头像：双击进直播间"""

    def __init__(self, on_double=None, parent=None):
        super().__init__(parent)
        self._on_double = on_double

    def mouseDoubleClickEvent(self, e):
        if self._on_double:
            try:
                self._on_double()
            except Exception as ex:
                print('[直播] 打开失败', ex, flush=True)
        e.accept()


class _Sig(QObject):
    refreshed = Signal()
    live_done = Signal(dict)
    msg = Signal(str)            # 工作线程 -> 状态栏
    added = Signal(object)       # 工作线程 -> 主线程（查到了这个人）
    filled = Signal()            # 工作线程 -> 主线程（资料补全了，存一下）
    search_done = Signal(object)  # 搜索完成，带结果列表
    open_live = Signal(str)      # web_rid -> 打开直播间
    open_home = Signal(str)      # sec_uid -> 打开主页
    watch_tick = Signal(object)  # (名字, 已看秒, 总秒)
    watch_done = Signal(object)  # (名字, 是否挂满, 秒数)


class GuildWindow(QWidget):
    def __init__(self, on_live=None, check_seconds=60):
        super().__init__()
        self.setWindowTitle('狮心会 · 开播榜')
        self.resize(700, 760)
        self.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
        self.on_live = on_live or (lambda name, title='': None)
        self.data = web_guild.load()
        self.live_map = dict(self.data.get('live') or {})   # 上次查到的，先把界面点亮
        self.last_check = float(self.data.get('live_at') or 0)
        self._busy = False
        self._sign_on = bool((self.data.get('sign') or {}).get('on'))
        self._grab_on = bool((self.data.get('sign') or {}).get('grab', True))
        self._grab_cur = 0
        self._watching = None        # 正在挂的那场
        self._watch_second = 0
        self._voice_q = __import__('queue').Queue()
        self._voice_todo = set()
        self.sig = _Sig()
        self.sig.refreshed.connect(self._rebuild)
        self.sig.live_done.connect(self._on_live_done)
        self.sig.msg.connect(self._set_status)
        self.sig.added.connect(self._add_from_lookup)
        self.sig.filled.connect(self._after_fill)
        self.sig.search_done.connect(self._on_search_done)
        self.sig.watch_tick.connect(self._on_watch_tick)
        self.sig.watch_done.connect(self._on_watch_done)
        self.sig.open_live.connect(
            lambda rid: QDesktopServices.openUrl(QUrl(f'https://live.douyin.com/{rid}')))
        self.sig.open_home.connect(
            lambda sec: QDesktopServices.openUrl(QUrl(f'https://www.douyin.com/user/{sec}')))
        self._build()
        # 每分钟查一次开播（窗口不显示也照跑）
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_live)
        self.timer.start(max(30, int(check_seconds)) * 1000)
        QTimer.singleShot(4000, self.check_live)
        threading.Thread(target=self._voice_worker, daemon=True).start()
        # 每天第一次打开，自动刷一次粉丝数（这样粉丝历史能一天天攒起来）
        try:
            last = (self.data.get('fans_refresh_at') or '')[:10]
            if last != web_guild.today():
                QTimer.singleShot(40000, self.refresh_list)
        except Exception:
            pass

    # ---------------------------------------------------------------- UI
    def _build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)

        head = QHBoxLayout()
        t = QLabel('🦁 狮心会 · 开播榜')
        t.setStyleSheet('font-size:18px;font-weight:600;')
        head.addWidget(t)
        head.addStretch(1)
        self.status = QLabel('')
        self.status.setStyleSheet('color:#888;font-size:12px;')
        head.addWidget(self.status)
        v.addLayout(head)

        bar = QHBoxLayout()
        self.btn_refresh = QPushButton('刷新名单')
        self.btn_refresh.setToolTip('重新搜一遍狮心会，并把所有人的粉丝数、名字、头像更新一遍')
        self.btn_refresh.clicked.connect(self.refresh_list)
        bar.addWidget(self.btn_refresh)
        self.btn_live = QPushButton('查一次开播')
        self.btn_live.setToolTip('马上查一遍谁在直播（平时每 1 分钟也会自动查）')
        self.btn_live.clicked.connect(self.check_live)
        bar.addWidget(self.btn_live)
        self.btn_sign = QPushButton('🎯 直播间签到')
        self.btn_sign.setCheckable(True)
        self.btn_sign.setCursor(Qt.PointingHandCursor)
        self.btn_sign.setToolTip('打钩：订阅（🔔）的主播一开播，就静音进去挂 20 分钟，挂完自动关掉')
        self.btn_sign.setChecked(self._sign_on)
        self.btn_sign.toggled.connect(self._toggle_sign)
        self._style_sign()
        bar.addWidget(self.btn_sign)
        self.btn_grab = QPushButton('🎁 抢福袋')
        self.btn_grab.setCheckable(True)
        self.btn_grab.setCursor(Qt.PointingHandCursor)
        self.btn_grab.setToolTip('看播的 20 分钟里顺手点福袋（只点「抢/参与/领取」这种小按钮，不会乱点）')
        self.btn_grab.setChecked(self._grab_on)
        self.btn_grab.toggled.connect(self._toggle_grab)
        self._style_grab()
        bar.addWidget(self.btn_grab)
        bar.addStretch(1)
        self.btn_add = QPushButton('＋ 添加主播')
        self.btn_add.setStyleSheet('QPushButton{background:#1a9c4a;color:#fff;border:none;'
                                   'border-radius:6px;padding:5px 12px;font-weight:600;}'
                                   'QPushButton:hover{background:#158a41;}')
        self.btn_add.clicked.connect(self.open_add_dialog)
        bar.addWidget(self.btn_add)
        v.addLayout(bar)

        flt = QHBoxLayout()
        self.inp = QLineEdit()
        self.inp.setPlaceholderText('筛选名单：输入名字或抖音号，边打边筛')
        self.inp.setClearButtonEnabled(True)
        self.inp.textChanged.connect(self._on_filter)
        flt.addWidget(self.inp)
        self.btn_search = QPushButton('搜索')
        self.btn_search.setToolTip('拿这个词去抖音搜主播，搜到的加进名单')
        self.btn_search.clicked.connect(self.search_by_keyword)
        flt.addWidget(self.btn_search)
        v.addLayout(flt)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.host = QWidget()
        self.host_v = QVBoxLayout(self.host)
        self.host_v.setContentsMargins(0, 0, 0, 0)
        self.host_v.setSpacing(6)
        self.host_v.addStretch(1)
        self.scroll.setWidget(self.host)
        v.addWidget(self.scroll, 1)

        self.foot = QLabel('')
        self.foot.setStyleSheet('color:#888;font-size:12px;')
        v.addWidget(self.foot)
        self._rebuild()

    def _on_filter(self, text):
        self._filter = (text or '').strip()
        self._rebuild()

    def _members(self):
        """排序：置顶永远在最前；然后正在播的压过没播的；再按粉丝数从高到低"""
        ms = self._dedupe(self.data.get('members', []))
        kw = (getattr(self, '_filter', '') or '').strip().lower()
        if kw:
            ms = [m for m in ms
                  if kw in (m.get('name') or '').lower() or kw in (m.get('uid') or '').lower()]

        def key(m):
            pin = 0 if m.get('pin') else 1
            live = 0 if (m.get('name') and self._live_of(m['name'])) else 1
            return (pin, live, -int(m.get('fans') or 0))

        return sorted(ms, key=key)

    def _rebuild(self):
        # 清空
        while self.host_v.count():
            it = self.host_v.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        self._row_widgets = {}
        members = [m for m in self._members() if m.get('name')]
        if not members:
            tip = QLabel('名单是空的，点「刷新名单」从抖音网页搜一遍')
            tip.setStyleSheet('color:#999;padding:20px;')
            self.host_v.addWidget(tip)
        for m in members:
            row = self._row(m)
            self._row_widgets[self._k(m)] = row
            self.host_v.addWidget(row)
        self.host_v.addStretch(1)
        n_live = sum(1 for m in members if self._live_of(m['name']))
        self.foot.setText(f'共 {len(members)} 位 · 正在播 {n_live} 位 · '
                          f'上次检测 {time.strftime("%H:%M:%S", time.localtime(self.last_check)) if self.last_check else "还没查"}')
        if not self._watching:       # 看播中，界面别处刷新不要覆盖进度
            self.status.setText('正在查…' if self._busy else '')

    @staticmethod
    def _mkey(name):
        """把名字归一化后比较：去掉 emoji、括号里的公会名、空格"""
        s = re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', name or '')
        s = re.sub(r'[（(][^)）]*[)）]', '', s)
        return s.lower()

    def _live_of(self, name):
        k = self._mkey(name)
        if not k:
            return None
        for kk, v in self.live_map.items():
            k2 = self._mkey(kk)
            if k == k2 or (k and k in k2) or (k2 and k2 in k):
                return v
        return None

    def open_live(self, m):
        """双击头像：开播中直接进直播间，没开播就打开主页"""
        rid = (m.get('web_rid') or '').strip()
        if rid:
            self.sig.open_live.emit(rid)
            self.status.setText(f'打开 {m.get("name")} 的直播间')
            return
        sec = (m.get('sec_uid') or '').strip()
        if not sec:
            self.status.setText(f'{m.get("name")} 还没有主页信息，先刷新一次名单')
            return
        self.status.setText(f'正在找 {m.get("name")} 的直播间…')

        def job():
            info = {}
            try:
                info = (web_guild.profiles_fast([sec]) or {}).get(sec) or {}
            except Exception:
                info = {}
            r2 = (info.get('web_rid') or '').strip()
            if r2:
                m['web_rid'] = r2
                self.sig.msg.emit(f'{m.get("name")} 正在直播，进直播间')
                self.sig.open_live.emit(r2)
                self.sig.filled.emit()
            else:
                self.sig.msg.emit(f'{m.get("name")} 没在直播，先看他主页')
                self.sig.open_home.emit(sec)

        threading.Thread(target=job, daemon=True).start()

    def toggle_sign_from_menu(self):
        """桌宠右键 / 托盘里点一下，等于点这个按钮"""
        self.btn_sign.setChecked(not self.btn_sign.isChecked())
        if not self.isVisible():
            self.show_centered()

    def _style_sign(self):
        if self.btn_sign.isChecked():
            self.btn_sign.setText('🎯 直播间签到 · 已开')
            self.btn_sign.setStyleSheet(
                'QPushButton{background:#1a9c4a;color:#fff;border:none;border-radius:6px;'
                'padding:5px 12px;font-weight:600;}'
                'QPushButton:hover{background:#158a41;}')
        else:
            self.btn_sign.setText('🎯 直播间签到')
            self.btn_sign.setStyleSheet('')

    def _style_grab(self):
        if self.btn_grab.isChecked():
            self.btn_grab.setStyleSheet(
                'QPushButton{background:#fff1d6;color:#a8631a;border:1px solid #f0c47a;'
                'border-radius:6px;padding:5px 10px;font-weight:600;}')
        else:
            self.btn_grab.setStyleSheet('QPushButton{color:#9aa0a6;}')

    def _toggle_grab(self, on):
        self._grab_on = bool(on)
        self.data.setdefault('sign', {})['grab'] = self._grab_on
        self._save()
        self._style_grab()
        self.status.setText('看播时会顺手抢福袋' if on else '看播不抢福袋了')

    def _toggle_sign(self, on):
        self._sign_on = bool(on)
        self.data.setdefault('sign', {})['on'] = self._sign_on
        self._save()
        self._style_sign()
        if on:
            self.status.setText('签到已开：订阅的主播一开播就静音进去挂 20 分钟，挂完自动关掉')
            QTimer.singleShot(800, self.check_live)      # 马上查一轮，不用等一分钟
        else:
            self.status.setText('签到已关，正在挂的那场也停了')
            self._watching = None

    # ---------------------------------------------------------- 直播间签到
    def _watch_queue(self):
        """打钩订阅、正在播、今天还没挂过的，按界面顺序排"""
        today = web_guild.today()
        out = []
        for m in self._members():
            if not (m.get('notify') and m.get('name')):
                continue
            if self._live_of(m['name']) is None:
                continue
            if m.get('watched_day') == today:
                continue
            out.append(m)
        return out

    def _maybe_watch(self):
        if not self._sign_on or self._watching:
            return
        q = self._watch_queue()
        if not q:
            return
        self._start_watch(q[0])

    def _start_watch(self, m):
        name = m.get('name') or ''
        self._watching = m
        self._watch_second = 0
        self.status.setText(f'进 {name} 的直播间，看 20 分钟…')

        def job():
            rid = (m.get('web_rid') or '').strip()
            if not rid:
                sec = (m.get('sec_uid') or '').strip()
                try:
                    info = (web_guild.profiles_fast([sec]) or {}).get(sec) or {}
                    rid = (info.get('web_rid') or '').strip()
                    if rid:
                        m['web_rid'] = rid
                except Exception:
                    rid = ''
            if not rid:
                self.sig.watch_done.emit((name, False, 0))
                return
            import watch_live
            mins = getattr(self, '_watch_minutes', 20)
            self._grab_cur = 0
            ok, used = watch_live.watch(
                rid, mins,
                on_tick=lambda el, tot, st: self.sig.watch_tick.emit((name, el, tot, self._grab_cur)),
                should_stop=lambda: not self._sign_on,
                grab=self._grab_on,
                on_grab=lambda n, t: setattr(self, '_grab_cur', t),
                log=lambda s: print(s, flush=True))
            self.sig.watch_done.emit((name, ok, used, self._grab_cur))

        threading.Thread(target=job, daemon=True).start()

    def _on_watch_tick(self, payload):
        name, el, tot = payload[0], payload[1], payload[2]
        grabbed = payload[3] if len(payload) > 3 else 0
        tail = f' ｜ 🎁 {grabbed}' if grabbed else ''
        self.status.setText(f'正在看 {name} ｜ 已看 {el // 60}:{el % 60:02d} ｜ '
                            f'还差 {(tot - el) // 60}:{(tot - el) % 60:02d}{tail}')
        if self.btn_sign.isChecked():
            self.btn_sign.setText(f'🎯 看{name[:5]} {el // 60}:{el % 60:02d}')

    def _on_watch_done(self, payload):
        name, ok, used = payload[0], payload[1], payload[2]
        grabbed = payload[3] if len(payload) > 3 else 0
        self._watching = None
        today = web_guild.today()
        if ok:
            for m in self.data.get('members', []):
                if self._mkey(m.get('name')) == self._mkey(name):
                    m['watched_day'] = today
            self._save()
            self._rebuild()
            extra = f'，顺手抢了 {grabbed} 次福袋' if grabbed else ''
            self.status.setText(f'{name} 看完 20 分钟{extra}，灯牌任务应该到手了，直播间已关')
        else:
            self.status.setText(f'{name} 只看了 {used // 60} 分钟就停了')
        self._style_sign()
        QTimer.singleShot(5000, self._maybe_watch)      # 接着排下一个

    def _row(self, m):
        w = QFrame()
        w.setStyleSheet('QFrame{background:#fafafa;border-radius:8px;}')
        w.setContextMenuPolicy(Qt.CustomContextMenu)
        w.customContextMenuRequested.connect(lambda pos, mm=m, ww=w: self._row_menu(mm, ww, pos))
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 6, 8, 6)
        h.setSpacing(8)

        # 铃铛：点一下才问要不要开播提醒
        on = bool(m.get('notify'))
        bell = QPushButton('🔔' if on else '🔕')
        bell.setFixedSize(30, 30)
        bell.setCursor(Qt.PointingHandCursor)
        bell.setToolTip('开播时语音提醒我' if not on else '已开启，点一下可取消')
        bell.setStyleSheet(
            'QPushButton{border:none;border-radius:15px;font-size:16px;background:%s;}'
            % ('#ffe9ef' if on else '#f0f0f0'))
        bell.clicked.connect(lambda _, mm=m: self._ask_notify(mm))
        h.addWidget(bell)

        av = AvatarLabel(lambda mm=m: self.open_live(mm))
        av.setFixedSize(44, 44)
        av.setStyleSheet('background:#e8e8e8;border-radius:22px;')
        av.setScaledContents(True)
        av.setCursor(Qt.PointingHandCursor)
        av.setToolTip('双击进直播间')
        pm = self._avatar(m)
        if pm:
            av.setPixmap(pm)
        h.addWidget(av)

        col = QVBoxLayout()
        col.setSpacing(1)
        pin_mark = '📌 ' if m.get('pin') else ''
        uid = (m.get('uid') or '').strip()
        watched = (m.get('watched_day') == web_guild.today())
        seen_tag = ('<span style="color:#158a41;background:#e7f7ee;border:1px solid #b8e6cb;'
                    'border-radius:7px;padding:0px 6px;font-size:10px;">今日已看</span>　'
                    if watched else '')
        name = QLabel(f'{pin_mark}<b style="font-size:14px;">{self._esc(m["name"])}</b>'
                      + (f' <span style="color:#9aa0a6;font-size:11px;">@{self._esc(uid)}</span>' if uid else '')
                      + ('　' + seen_tag if seen_tag else ''))
        name.setTextFormat(Qt.RichText)
        col.addWidget(name)

        parts = []
        fans = int(m.get('fans') or 0)
        parts.append(f'{fans/10000:.1f}万粉' if fans >= 10000 else f'{fans}粉')
        d1, dm = web_guild.fans_delta(m)
        if m.get('hist') and len(m['hist']) >= 2:
            if d1 > 0:
                parts.append(f'<span style="color:#1a9c4a;">↑{d1:,}</span>')
            elif d1 < 0:
                parts.append(f'<span style="color:#e0245e;">↓{abs(d1):,}</span>')
        if dm:
            arrow = '↑' if dm > 0 else '↓'
            color = '#1a9c4a' if dm > 0 else '#e0245e'
            val = f'{abs(dm)/10000:.1f}万' if abs(dm) >= 10000 else f'{abs(dm)}'
            parts.append(f'<span style="color:#9aa0a6;">月</span>'
                         f'<span style="color:{color};">{arrow}{val}</span>')
        else:
            parts.append('<span style="color:#c9ccd1;">月—</span>')
        sub = QLabel('　'.join(parts))
        sub.setTextFormat(Qt.RichText)
        sub.setStyleSheet('color:#9aa0a6;font-size:11px;')
        sub.setToolTip('↑/↓ 是跟昨天比；「月—」表示还没攒够两个月的数据，跨月后自动出现')
        col.addWidget(sub)
        h.addLayout(col, 1)

        # 曾用名（改名了才提示，右上角小 × 可以删掉这条记录）
        olds = [x for x in (m.get('old_names') or []) if x and x != m['name']]
        if olds:
            prev = olds[-1]
            show = prev if len(prev) <= 8 else prev[:7] + '…'
            box = QWidget()
            hb = QHBoxLayout(box)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(1)
            old_lab = QLabel(f'曾用名 {show}')
            old_lab.setStyleSheet('color:#b8860b;font-size:11px;')
            old_lab.setToolTip('曾用名：' + ' / '.join(olds))
            hb.addWidget(old_lab)
            xo = QPushButton('×')
            xo.setFixedSize(14, 14)
            xo.setCursor(Qt.PointingHandCursor)
            xo.setStyleSheet('QPushButton{border:none;color:#c9a227;font-size:11px;padding:0;}')
            xo.setToolTip('删掉这条曾用名记录')
            xo.clicked.connect(lambda _, mm=m, pv=prev: self._drop_old(mm, pv))
            hb.addWidget(xo)
            box.setFixedWidth(126)
            h.addWidget(box)

        live_title = self._live_of(m['name'])
        st = QLabel('● 直播中' if live_title is not None else '○ 未开播')
        st.setFixedWidth(62)
        st.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        st.setStyleSheet('color:#e0245e;font-weight:600;font-size:12px;' if live_title is not None
                         else 'color:#bbb;font-size:12px;')
        h.addWidget(st)

        rm = QPushButton('×')
        rm.setFixedSize(24, 24)
        rm.setStyleSheet('border:none;color:#bbb;font-size:16px;')
        rm.setToolTip('从名单里移除')
        rm.clicked.connect(lambda _, mm=m: self._remove(mm))
        h.addWidget(rm)
        return w

    @staticmethod
    def _esc(s):
        return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

    def _row_menu(self, m, widget, pos):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        if m.get('pin'):
            act = menu.addAction('取消置顶')
        else:
            act = menu.addAction('置顶')
        act2 = menu.addAction('开播语音提醒' if not m.get('notify') else '取消开播提醒')
        menu.addSeparator()
        act_live = menu.addAction('进直播间' if (m.get('web_rid') or self._live_of(m['name']) is not None)
                                  else '打开主页（没开播）')
        menu.addSeparator()
        uid = (m.get('uid') or '').strip()
        copy_name = menu.addAction('复制名字')
        copy_uid = menu.addAction(f'复制抖音号  {uid}' if uid else '复制抖音号（没有）')
        copy_uid.setEnabled(bool(uid))
        got = menu.exec(widget.mapToGlobal(pos))
        if got is act:
            m['pin'] = not m.get('pin')
            self._save()
            self._rebuild()
        elif got is act2:
            self._ask_notify(m)
        elif got is act_live:
            self.open_live(m)
        elif got is copy_name:
            self._copy(m.get('name') or '')
            self.status.setText(f'已复制名字：{m.get("name")}')
        elif got is copy_uid and uid:
            self._copy(uid)
            self.status.setText(f'已复制抖音号：{uid}')

    def _copy(self, text):
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(text or '')
        except Exception:
            pass

    def _avatar(self, m):
        path = os.path.join(AVATAR_DIR, (m.get('sec_uid') or m['name'])[:40] + '.png')
        if os.path.exists(path):
            pm = QPixmap(path)
            if not pm.isNull():
                return pm.scaled(44, 44, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        url = m.get('avatar') or ''
        if url and not m.get('_av_tried'):
            m['_av_tried'] = True
            threading.Thread(target=self._fetch_avatar, args=(url, path), daemon=True).start()
        return None

    def _fetch_avatar(self, url, path):
        try:
            import requests
            r = requests.get(url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            if r.ok and len(r.content) > 800:
                open(path, 'wb').write(r.content)
                QTimer.singleShot(0, self._rebuild)
        except Exception:
            pass

    # ---------------------------------------------------------------- 操作
    @staticmethod
    def _k(m):
        """成员的唯一键：优先 sec_uid（有人同名不同号）"""
        return (m.get('sec_uid') or '') or ('name:' + (m.get('name') or ''))

    @staticmethod
    def _is_ph(name):
        """是不是「待补全 xxx」这种占位名"""
        return (name or '').startswith('待补全')

    @staticmethod
    def _dedupe(ms):
        """同一个 sec_uid 或同一个抖音号的记录合并成一条（同名不同号的人不动）"""
        keep = []
        for m in ms:
            if not isinstance(m, dict):
                continue
            su = (m.get('sec_uid') or '').strip()
            uid = (m.get('uid') or '').strip().lower()
            tgt = None
            for t in keep:
                tsu = (t.get('sec_uid') or '').strip()
                tuid = (t.get('uid') or '').strip().lower()
                if (su and tsu and su == tsu) or (uid and tuid and uid == tuid):
                    tgt = t
                    break
            if tgt is None:
                keep.append(dict(m))
                continue
            # 合并：先来的为准，缺的用后来的补
            if not tgt.get('sec_uid') and su:
                tgt['sec_uid'] = su
            if not tgt.get('uid') and m.get('uid'):
                tgt['uid'] = m['uid']
            if not tgt.get('avatar') and m.get('avatar'):
                tgt['avatar'] = m['avatar']
            if GuildWindow._is_ph(tgt.get('name')) and not GuildWindow._is_ph(m.get('name')):
                tgt['name'] = m.get('name')
            tgt['pin'] = bool(tgt.get('pin') or m.get('pin'))
            tgt['notify'] = bool(tgt.get('notify') or m.get('notify'))
            tgt['manual'] = bool(tgt.get('manual') or m.get('manual'))
            if (m.get('fans') or 0) > (tgt.get('fans') or 0):
                tgt['fans'] = m['fans']
            olds = [x for x in (tgt.get('old_names') or []) if x and not GuildWindow._is_ph(x)]
            for x in (m.get('old_names') or []):
                if x and not GuildWindow._is_ph(x) and x != tgt.get('name') and x not in olds:
                    olds.append(x)
            tgt['old_names'] = olds
            h = {x.get('d'): x for x in (tgt.get('hist') or []) if isinstance(x, dict)}
            for x in (m.get('hist') or []):
                if isinstance(x, dict):
                    h[x.get('d')] = x
            if h:
                tgt['hist'] = sorted(h.values(), key=lambda x: x.get('d') or '')
            if not tgt.get('following') and m.get('following'):
                tgt['following'] = m['following']
        return keep

    def _save(self):
        """写盘前先跟磁盘上的名单对一遍，别把别处新加的人冲掉"""
        try:
            self.data['members'] = self._dedupe(self.data.get('members', []))
            disk = web_guild.load()
            dmap = {self._k(m): m for m in disk.get('members', [])}
            # 没有 sec_uid 的按抖音号兜底匹配，别把同一个人存成两条
            uidmap = {}
            for x in disk.get('members', []):
                u = (x.get('uid') or '').strip().lower()
                if u:
                    uidmap[u] = x
            for m in self.data.get('members', []):
                if not m.get('name'):
                    continue
                k = self._k(m)
                tgt = dmap.get(k)
                if tgt is None:
                    u = (m.get('uid') or '').strip().lower()
                    if u and u in uidmap:
                        tgt = uidmap[u]
                        k = self._k(tgt)
                if tgt is not None:
                    tgt['name'] = m.get('name') or tgt.get('name')
                    tgt['notify'] = bool(m.get('notify'))
                    tgt['pin'] = bool(m.get('pin'))
                    for kk in ('fans', 'uid', 'avatar', 'sec_uid', 'web_rid', 'watched_day'):
                        if m.get(kk):
                            tgt[kk] = m[kk]
                    if m.get('hist'):
                        tgt['hist'] = m['hist']
                    if 'old_names' in m:
                        tgt['old_names'] = m.get('old_names') or []
                else:
                    dmap[k] = m
            ms = self._dedupe(list(dmap.values()))
            for x in ms:
                x['old_names'] = [n for n in (x.get('old_names') or []) if n and not self._is_ph(n) and n != x.get('name')]
            disk['members'] = sorted(ms, key=lambda x: -(x.get('fans') or 0))
            disk['live'] = self.data.get('live', disk.get('live') or {})
            disk['live_at'] = self.data.get('live_at', disk.get('live_at') or 0)
            web_guild.save(disk)
            self.data = disk
        except Exception as e:
            print('[名单] 保存失败', e, flush=True)
            try:
                web_guild.save(self.data)
            except Exception:
                pass

    def _ask_notify(self, m):
        """点铃铛：先问一句，确认了才真的开语音提醒"""
        from PySide6.QtWidgets import QMessageBox
        name = m.get('name') or ''
        if m.get('notify'):
            r = QMessageBox.question(self, '关闭提醒', f'不再语音提醒「{name}」开播？',
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if r == QMessageBox.Yes:
                m['notify'] = False
                self._save()
                self._rebuild()
            return
        r = QMessageBox.question(self, '开播语音提醒',
                                 f'「{name}」开播时，用小疯的声音喊你一声？\n\n'
                                 f'（会每分钟查一次直播状态）',
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            m['notify'] = True
            self._save()
            self._ensure_voice(m)
            self._rebuild()

    def _ensure_voice(self, m):
        """勾了通知，就保证它的「XXX开播了」是疯少音色；缺了就排进合成队列（一次只跑一个，CPU 顶不住并发）"""
        import re
        short = re.sub(r'[（(][^)）]*[)）]', '', m.get('name') or '').strip() or (m.get('name') or '')
        if not short:
            return
        text = f'{short}开播了'
        try:
            import tts
            if tts.wav_for(text):
                return
        except Exception:
            pass
        if text in self._voice_todo:
            return
        self._voice_todo.add(text)
        self._voice_q.put((short, text))

    def _voice_worker(self):
        import subprocess
        py = os.path.join(ROOT, 'voice_env', 'Scripts', 'python.exe')
        script = os.path.join(ROOT, 'tools', 'gen_live_lines.py')
        while True:
            short, text = self._voice_q.get()
            try:
                self.sig.msg.emit(f'正在给「{short}」合成语音…（约 45 秒）')
                subprocess.run([py, script, text], cwd=ROOT, timeout=900,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
            finally:
                self._voice_todo.discard(text)
                self._voice_q.task_done()
                self.sig.msg.emit('')

    def _drop_old(self, m, prev):
        """手动删掉某条曾用名"""
        m['old_names'] = [x for x in (m.get('old_names') or []) if x != prev]
        self._save()
        self._rebuild()

    def _remove(self, m):
        key = self._k(m)
        self.data['members'] = [x for x in self.data.get('members', []) if x is not m]
        try:
            disk = web_guild.load()
            disk['members'] = [x for x in disk.get('members', []) if self._k(x) != key]
            web_guild.save(disk)
            self.data = disk
        except Exception:
            self._save()
        self._rebuild()

    def _set_status(self, text):
        try:
            # 看播中状态栏只留给进度，别的提示（正在查开播/合成语音）都别抢
            if self._watching and not (text or '').startswith('正在看'):
                return
            self.status.setText(text or '')
        except Exception:
            pass

    def _scroll_to(self, key):
        """把某一行滚到眼前，省得人以为没加进来"""
        w = getattr(self, '_row_widgets', {}).get(key)
        if w is not None:
            try:
                self.scroll.ensureWidgetVisible(w, 0, 60)
            except Exception:
                pass

    # ---------------------------------------------------------------- 添加
    def open_add_dialog(self):
        """弹个小窗：名字、抖音号，填一个或两个都填"""
        from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel as _L)
        dlg = QDialog(self)
        dlg.setWindowTitle('添加主播')
        dlg.setMinimumWidth(360)
        form = QFormLayout(dlg)
        form.setSpacing(8)
        n_in = QLineEdit()
        n_in.setPlaceholderText('主播名字，可以先不填')
        i_in = QLineEdit()
        i_in.setPlaceholderText('抖音号，也可以不填')
        form.addRow('名字', n_in)
        form.addRow('抖音号', i_in)
        tip = _L('填一个就行，两个都填最好。加进名单后会自动去补名字、头像和粉丝数。')
        tip.setWordWrap(True)
        tip.setStyleSheet('color:#999;font-size:11px;')
        form.addRow(tip)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText('添加')
        bb.button(QDialogButtonBox.Cancel).setText('取消')
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        n_in.setFocus()
        if dlg.exec() != QDialog.Accepted:
            return
        name = (n_in.text() or '').strip()
        uid = (i_in.text() or '').strip().lstrip('@')
        if not name and not uid:
            self.status.setText('名字和抖音号得填一个')
            return
        self._add_member(name, uid)

    def _add_member(self, name, uid):
        u = (uid or '').strip().lstrip('@').strip().lower()
        for x in self.data.get('members', []):
            if u:
                xu = (x.get('uid') or '').strip().lower()
                xs = (x.get('sec_uid') or '').strip().lower()
                if u == xu or u == xs:
                    self.status.setText(f'抖音号 {uid} 已经在名单里了（{x.get("name")}）')
                    QTimer.singleShot(60, lambda k=self._k(x): self._scroll_to(k))
                    return
            if name and not u and (x.get('name') == name):
                self.status.setText(f'「{name}」已经在名单里了')
                QTimer.singleShot(60, lambda k=self._k(x): self._scroll_to(k))
                return
        m = {'name': name or f'待补全 {uid}', 'uid': uid, 'sec_uid': '', 'avatar': '', 'fans': 0,
             'following': True, 'manual': True, 'notify': False, 'pin': False}
        self.data.setdefault('members', []).append(m)
        self._save()
        self._rebuild()
        self.status.setText(f'已加「{m["name"]}」，稍后自动补全资料')
        QTimer.singleShot(60, lambda k=self._k(m): self._scroll_to(k))
        # 后台再把真名/头像/粉丝数补上（刷新时也会兜底）
        threading.Thread(target=self._lookup_and_fill, args=(m, uid or name), daemon=True).start()

    def search_by_keyword(self):
        """拿筛选框里的词去抖音搜，搜到的人加进名单"""
        kw = (self.inp.text() or '').strip()
        if not kw:
            self.status.setText('先在上面输入要搜的名字或抖音号')
            return
        if self._busy:
            self.status.setText('正在忙，稍等一下')
            return
        self._busy = True
        self.btn_search.setEnabled(False)
        self.sig.msg.emit(f'正在抖音搜「{kw}」…')

        def job():
            rows = []
            try:
                rows = web_guild.search_users_api(kw)
            except Exception:
                rows = []
            if not rows:
                self._busy = False
                self.sig.search_done.emit([])
                return
            self._busy = False
            self.sig.search_done.emit(rows)

        threading.Thread(target=job, daemon=True).start()

    def _on_search_done(self, rows):
        self.btn_search.setEnabled(True)
        if not rows:
            self.status.setText('没搜到，换个词试试')
            return
        kw = (self.inp.text() or '').strip().lower()
        mine = {self._k(x) for x in self.data.get('members', [])}
        uids = {(x.get('uid') or '') for x in self.data.get('members', [])}
        added = 0
        for r in rows:
            if kw and kw not in (r.get('name') or '').lower() and kw not in (r.get('uid') or '').lower():
                continue
            if r['sec_uid'] in mine or (r.get('uid') and r['uid'] in uids):
                continue
            m = {'name': r['name'], 'sec_uid': r['sec_uid'], 'uid': r.get('uid') or '',
                 'avatar': r.get('avatar') or '', 'fans': 0,
                 'following': False, 'manual': False, 'notify': False, 'pin': False}
            web_guild.note_fans(m, r.get('fans') or 0)
            self.data.setdefault('members', []).append(m)
            added += 1
        self._save()
        self._rebuild()
        self.status.setText(f'搜到 {len(rows)} 个，新加入 {added} 位' if added else '搜到的人名单里都有了')

    def _add_from_lookup(self, m):
        m.update({'following': True, 'manual': False, 'notify': False, 'pin': False})
        cur = None
        for x in self.data.get('members', []):
            if x.get('sec_uid') and x.get('sec_uid') == m['sec_uid']:
                cur = x
                break
        if cur is not None:
            cur.update({k: v for k, v in m.items() if v})
            web_guild.note_fans(cur, m.get('fans'))
            self.status.setText(f'「{cur["name"]}」已经在名单里了')
            target = cur
        else:
            web_guild.note_fans(m, m.get('fans'))
            self.data.setdefault('members', []).append(m)
            self.status.setText(f'已添加 {m["name"]}')
            target = m
        self._save()
        self._rebuild()
        QTimer.singleShot(60, lambda k=self._k(target): self._scroll_to(k))

    def _lookup_and_fill(self, m, q):
        """按昵称搜一下，能搜到就补全抖音号和头像"""
        try:
            row = web_guild.resolve_uid(q)
        except Exception:
            row = None
        if not row:
            return
        info = {}
        try:
            info = (web_guild.profiles_fast([row['sec_uid']]) or {}).get(row['sec_uid']) or {}
        except Exception:
            info = {}
        m['sec_uid'] = row['sec_uid']
        m['uid'] = info.get('uid') or row.get('uid') or ''
        m['avatar'] = info.get('avatar') or row.get('avatar') or ''
        real = (info.get('name') or row.get('name') or '').strip()
        if real and real != m.get('name'):
            old = m.get('name') or ''
            if old and not old.startswith('待补全'):
                m.setdefault('old_names', []).append(old)
            m['name'] = real
        if info.get('fans') or row.get('fans'):
            web_guild.note_fans(m, info.get('fans') or row.get('fans'))
        if info.get('web_rid'):
            m['web_rid'] = info['web_rid']
        self.sig.msg.emit(f'「{m.get("name")}」资料已补全')
        self.sig.filled.emit()

    def _after_fill(self, m=None):
        self._save()
        self._rebuild()
        if m is not None:
            self.status.setText(f'「{m.get("name")}」资料已补全')
            QTimer.singleShot(60, lambda k=self._k(m): self._scroll_to(k))

    def refresh_list(self):
        """刷新：补新名单 + 更新每个人的粉丝数（走接口，几十秒）"""
        if self._busy:
            return
        self._busy = True
        self.status.setText('正在刷新名单和粉丝数…')
        self.btn_refresh.setEnabled(False)

        def job():
            try:
                web_guild.refresh_members('狮心会')
            except Exception:
                pass
            d = web_guild.load()
            # 手动加的、只有抖音号/名字没有 sec_uid 的，先解析出主页
            for m in d.get('members', []):
                if m.get('sec_uid'):
                    continue
                q = (m.get('uid') or '').strip() or (m.get('name') or '').strip()
                if not q or q.startswith('待补全'):
                    continue
                self.sig.msg.emit(f'补全 {m.get("name")}…')
                try:
                    row = web_guild.resolve_uid(q)
                except Exception:
                    row = None
                if row:
                    m['sec_uid'] = row['sec_uid']
                    m['uid'] = row.get('uid') or m.get('uid') or ''
                    if row.get('avatar'):
                        m['avatar'] = row['avatar']
                    if row.get('name') and row['name'] != m['name']:
                        if not self._is_ph(m.get('name')):
                            m.setdefault('old_names', []).append(m['name'])
                        m['name'] = row['name']
            secs = [m.get('sec_uid') for m in d.get('members', []) if m.get('sec_uid')]
            try:
                infos = web_guild.profiles_fast(
                    secs, progress=lambda i, n, nm: self.sig.msg.emit(f'更新粉丝数 {i}/{n} {nm}'))
                changed = 0
                for m in d.get('members', []):
                    info = infos.get(m.get('sec_uid'))
                    if not info:
                        continue
                    if info.get('name') and info['name'] != m['name']:
                        olds = m.setdefault('old_names', [])
                        if m['name'] not in olds and not self._is_ph(m.get('name')):
                            olds.append(m['name'])
                        m['name'] = info['name']
                        changed += 1
                    if info.get('uid'):
                        m['uid'] = info['uid']
                    if info.get('web_rid'):
                        m['web_rid'] = info['web_rid']
                    if info.get('avatar'):
                        m['avatar'] = info['avatar']
                    if info.get('fans'):
                        web_guild.note_fans(m, info['fans'])
                web_guild.save(d)
                print(f'[名单] 刷新完成，改名 {changed} 位', flush=True)
            except Exception as e:
                print('[名单] 刷新出错', e, flush=True)
            self.data = web_guild.load()
            try:
                self.data['fans_refresh_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
                web_guild.save(self.data)
            except Exception:
                pass
            self._busy = False
            self.btn_refresh.setEnabled(True)
            if not self._watching:
                QTimer.singleShot(0, lambda: self.status.setText(''))
            self.sig.refreshed.emit()

        threading.Thread(target=job, daemon=True).start()

    def check_live(self):
        if self._busy:
            return
        # 没人订阅提醒时不必每分钟都查，5 分钟一次就够看状态
        self._tick = getattr(self, '_tick', 0) + 1
        has_notify = any(m.get('notify') for m in self.data.get('members', []))
        if not has_notify and self._tick % 5 != 0:
            return
        self._busy = True
        self.status.setText('正在查开播…')

        def job():
            names = []
            try:
                names = web_guild.live_now()
            except Exception:
                names = []
            new = {}
            for n in names:
                if n and n != '我的关注':
                    new[n] = '直播中'
            self.sig.live_done.emit(new)

        threading.Thread(target=job, daemon=True).start()

    def _on_live_done(self, new_map):
        old = self.live_map
        self.live_map = new_map
        self.last_check = time.time()
        self._busy = False
        self._rebuild()
        # 新开播 + 勾了通知 -> 喊一嗓子
        for m in self.data.get('members', []):
            if not m.get('notify'):
                continue
            name = m.get('name')
            if not name:
                continue
            was = self._live_of_in(name, old)
            now = self._live_of_in(name, new_map)
            if now and not was:
                try:
                    self.on_live(name, now)
                except Exception:
                    pass
        self.data['live'] = new_map
        self.data['live_at'] = self.last_check
        self._save()
        # 谁刚开播、我又开着签到 -> 排队进去挂 20 分钟
        self._maybe_watch()

    @staticmethod
    def _live_of_in(name, mp):
        a = GuildWindow._mkey(name)
        if not a:
            return None
        for k, v in mp.items():
            b = GuildWindow._mkey(k)
            if a == b or (b and a in b) or (b and b in a):
                return v
        return None

    def show_centered(self):
        self._rebuild()
        self.show()
        self.raise_()
        self.activateWindow()

