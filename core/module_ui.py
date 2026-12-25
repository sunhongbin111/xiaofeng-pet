# -*- coding: utf-8 -*-
"""功能模块管理窗口：拖拽模块卡片在「运行中」与「模块库」之间移动，即时生效"""
import os
import threading

from PySide6.QtCore import Qt, QTimer, QEvent, QMimeData, QRectF, QPoint, Signal
from PySide6.QtGui import (QIcon, QPainter, QColor, QPen, QBrush, QPixmap, QDrag,
                           QFont)
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QWidget, QFrame, QGridLayout, QSizePolicy,
                               QApplication, QGraphicsDropShadowEffect, QMessageBox)

import ui_theme as T
import window_pin
try:
    import module_store
except Exception:
    module_store = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MIME_MODULE = 'application/x-xiaofeng-module'
MIME_FROM = 'application/x-xiaofeng-module-from'

# 局部补充色（沿用 ui_theme 的暖纸 + 狮金世界）
PANEL_INK = '#2a231b'
PANEL_INK_DEEP = '#211a13'
PANEL_INK_LINE = '#43372a'
PANEL_TEXT = '#fff7e8'
PANEL_HINT = '#cdbda4'
CARD_IDLE = '#fbf5e9'
CARD_DASH = '#d3bf9c'
STATUS_WARN = '#b01a3d'
STATUS_OK = '#178a4c'
STATUS_INFO = '#7a4c05'
DEFAULT_FOOT = '在「模块下载」获取新功能，下载后可从右侧拖到左侧启用。'


def _repolish(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def _mix(c1, c2, t):
    return QColor(
        int(c1.red() * (1 - t) + c2.red() * t),
        int(c1.green() * (1 - t) + c2.green() * t),
        int(c1.blue() * (1 - t) + c2.blue() * t),
    )


class BrandMark(QWidget):
    """标题旁的装配槽标记：深墨方块里镶两枚实心模块、两枚空槽。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(38, 38)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(PANEL_INK))
        p.drawRoundedRect(QRectF(0, 0, 38, 38), 10, 10)
        block = 11
        gap = 4
        ox = (38 - (block * 2 + gap)) / 2
        oy = (38 - (block * 2 + gap)) / 2
        p.setBrush(QColor(T.GOLD))
        p.drawRoundedRect(QRectF(ox, oy, block, block), 3, 3)
        p.setBrush(QColor('#fdf0d4'))
        p.drawRoundedRect(QRectF(ox + block + gap, oy, block, block), 3, 3)
        p.setBrush(QColor('#fdf0d4'))
        p.drawRoundedRect(QRectF(ox, oy + block + gap, block, block), 3, 3)
        pen = QPen(QColor(PANEL_HINT), 1.4, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(ox + block + gap + 0.7, oy + block + gap + 0.7,
                                 block - 1.4, block - 1.4), 2.4, 2.4)


class DragHandle(QWidget):
    """卡片左侧的六点抓手。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(12, 30)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(143, 124, 98, 150))
        for yy in (5, 15, 25):
            for xx in (3, 9):
                p.drawEllipse(QRectF(xx - 1.5, yy - 1.5, 3, 3))


class PlusMark(QWidget):
    """空槽里的加号。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.GOLD), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(2, 2, 26, 26))
        p.drawLine(15, 9, 15, 21)
        p.drawLine(9, 15, 21, 15)


class ModuleCard(QFrame):
    """单个模块卡片：整张卡片按住就能拖动，在两区之间移动来启用 / 停用。"""

    def __init__(self, dialog, row, active):
        super().__init__(dialog)
        self.dialog = dialog
        self.row = row
        self.mid = row['id']
        self.active = bool(active)
        self._press_local = None
        self._press_global = None

        self.setObjectName('modCard')
        self.setProperty('state', 'active' if active else 'idle')
        self.setProperty('tone', 'test' if row.get('category') == '测试中' else 'normal')
        self.setProperty('attention', False)
        self.setProperty('grabbing', False)
        self.online = not bool(row.get('installed', True))
        self.installing = bool(row.get('installing'))
        self.paused = bool(row.get('paused'))
        self.setProperty('online', self.online)
        self.setProperty('installing', self.installing)
        self.setCursor(Qt.ArrowCursor if self.online else Qt.OpenHandCursor)
        if self.installing:
            self.setToolTip('下载已暂停，点底部「继续下载」恢复。' if self.paused else '正在下载这个在线模块…')
        elif self.online:
            self.setToolTip('点击继续下载，已下载的部分会保留' if int(row.get('saved_pct') or 0) > 0
                            else '点击下载，安装后可在模块库启用')
        else:
            self.setToolTip('按住卡片任意位置拖动：拖到左侧启用，拖回右侧停用')
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.setFocusPolicy(Qt.NoFocus)

        if active:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(20)
            eff.setOffset(0, 6)
            eff.setColor(QColor(15, 10, 5, 105))
            self.setGraphicsEffect(eff)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 11)
        outer.setSpacing(8)
        handle = DragHandle()
        outer.addWidget(handle, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        outer.addLayout(col, 1)

        top = QHBoxLayout()
        top.setSpacing(6)
        name = QLabel(row.get('name') or row['id'])
        name.setObjectName('modName')
        name.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        top.addWidget(name, 0, Qt.AlignVCenter)
        if row.get('version'):
            ver = QLabel('v' + str(row['version']))
            ver.setObjectName('modVer')
            ver.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            top.addWidget(ver, 0, Qt.AlignVCenter)
        top.addStretch(1)
        cat_text = row.get('category') or ''
        if cat_text:
            cat = QLabel(cat_text)
            cat.setObjectName('modCat')
            cat.setProperty('tone', 'test' if cat_text == '测试中' else 'normal')
            cat.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            top.addWidget(cat, 0, Qt.AlignVCenter)
        col.addLayout(top)

        desc = QLabel(row.get('description') or '暂无说明')
        desc.setObjectName('modDesc')
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        desc.setTextInteractionFlags(Qt.NoTextInteraction)
        desc.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        col.addWidget(desc)

        if row.get('has_error') or row.get('online_error'):
            err_txt = row.get('error') if row.get('has_error') else row.get('online_error')
            warn = QLabel(('加载失败：' if row.get('has_error') else '下载失败：') + str(err_txt or '未知错误'))
            warn.setObjectName('modWarn')
            warn.setWordWrap(True)
            warn.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            col.addWidget(warn)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        meta_bits = []
        deps = [str(d) for d in (row.get('requires') or [])]
        if deps:
            names = []
            for d in deps:
                mf = dialog.manager.manifests.get(d) or getattr(dialog, '_remote', {}).get(d) or {}
                names.append(str(mf.get('name') or d))
            meta_bits.append('需要：' + '、'.join(names))
        saved_pct = int(row.get('saved_pct') or 0)
        if not row.get('installed', True):
            if saved_pct > 0:
                meta_bits.append('已下载 %d%% · 可继续下载' % saved_pct)
            else:
                meta_bits.append('未下载 · ' + module_store.describe_size(dialog._download_size(self.mid)))
        elif not active:
            meta_bits.append('已安装')
        meta = QLabel('  ·  '.join(meta_bits) if meta_bits else ' ')
        meta.setObjectName('modMeta')
        meta.setWordWrap(True)
        meta.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        bottom.addWidget(meta, 1, Qt.AlignBottom)
        # 拖拽去向提示：整张卡片按住拖动即可，在线模块只允许点击下载
        if not active and not self.online and self.mid != 'updater':
            remove = QPushButton('删除')
            self.remove_btn = remove
            remove.setObjectName('removeModule')
            remove.setMinimumHeight(28)
            remove.setAutoDefault(False)
            remove.setCursor(Qt.PointingHandCursor)
            remove.clicked.connect(lambda: dialog._uninstall(self.mid))
            bottom.addWidget(remove, 0, Qt.AlignBottom)
        text = '停用' if active else ('下载' if self.online else '启用')
        if self.online and not self.installing and saved_pct > 0:
            text = '继续下载'
        drag_tip = QPushButton(('已暂停' if self.paused else '下载中…') if self.installing else text)
        drag_tip.setObjectName('getModule' if self.online else 'linkBtn')
        drag_tip.setAutoDefault(False)
        drag_tip.setMinimumHeight(28)
        drag_tip.setEnabled(not self.installing)
        drag_tip.setCursor(Qt.PointingHandCursor)
        drag_tip.clicked.connect(lambda: dialog._start_install(self.mid) if self.online
                                 else dialog._handle_drop(self.mid, 'library' if active else 'active'))
        self.drag_tip = drag_tip
        bottom.addWidget(drag_tip, 0, Qt.AlignBottom | Qt.AlignRight)
        col.addLayout(bottom)
        # QScrollArea may otherwise shrink word-wrapped labels below their line
        # height when all seven downloads almost fit in the viewport.
        self._summary = desc
        self._meta = meta
        self._warning = warn if row.get('has_error') or row.get('online_error') else None
        self._update_card_height(255 if active else 320)

    def _update_card_height(self, width):
        usable = max(155, width - 48)
        summary = max(17, self._summary.heightForWidth(usable))
        meta = max(28, self._meta.heightForWidth(max(85, usable - 108)))
        warning = max(18, self._warning.heightForWidth(usable))+6 if self._warning else 0
        height = max(116, 63 + summary + meta + warning)
        if self.minimumHeight() != height:
            self.setMinimumHeight(height)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_summary'):
            self._update_card_height(event.size().width())

    # ---- 拖拽：整张卡片都是拖动把手（没有开关，移动即切换状态）
    def _set_grabbing(self, on):
        self.setCursor(Qt.ClosedHandCursor if on else Qt.OpenHandCursor)
        self.setProperty('grabbing', bool(on))
        _repolish(self)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_local = event.position().toPoint()
            self._press_global = event.globalPosition().toPoint()
            self._set_grabbing(True)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press_local is not None and (event.buttons() & Qt.LeftButton):
            cur = event.globalPosition().toPoint()
            if (cur - self._press_global).manhattanLength() >= QApplication.startDragDistance():
                press_local = self._press_local
                self._press_local = None
                self._press_global = None
                self.dialog._start_drag(self, press_local)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._press_local = None
        self._press_global = None
        self._set_grabbing(False)
        super().mouseReleaseEvent(event)


class ModuleBay(QFrame):
    """模块投放区：active=运行中（深色机架），library=模块库（纸面抽屉）。"""

    def __init__(self, dialog, kind, title, hint, columns=1):
        super().__init__(dialog)
        self.dialog = dialog
        self.kind = kind
        self._default_hint = hint
        self.columns = columns
        self.setObjectName('activeZone' if kind == 'active' else 'libraryZone')
        self.setProperty('dropHot', False)
        self.setAcceptDrops(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 16)
        outer.setSpacing(10)

        head = QVBoxLayout()
        head.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.title_label = QLabel(title)
        self.title_label.setObjectName('bayTitle')
        row.addWidget(self.title_label)
        self.count_label = QLabel('0')
        self.count_label.setObjectName('bayCount')
        row.addWidget(self.count_label)
        row.addStretch(1)
        head.addLayout(row)
        self.hint_label = QLabel(hint)
        self.hint_label.setObjectName('bayHint')
        self.hint_label.setProperty('hot', False)
        self.hint_label.setWordWrap(True)
        head.addWidget(self.hint_label)
        outer.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setObjectName('activeScroll' if kind == 'active' else 'libraryScroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        self.scroll.viewport().setAutoFillBackground(False)
        self.body = QWidget()
        self.body.setObjectName('bayBody')
        self.body.setAutoFillBackground(False)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)

        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(0, 0, 2, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        self.grid.setAlignment(Qt.AlignTop)

        for w in (self, self.body, self.scroll.viewport()):
            w.setAcceptDrops(True)
            w.installEventFilter(self)

    def set_count(self, n):
        self.count_label.setText(str(n))

    def set_hot(self, hot, online=False):
        online = bool(online) and self.kind == 'active'
        if bool(self.property('dropHot')) == bool(hot) and getattr(self, '_hot_online', False) == online:
            return
        self._hot_online = online
        self.setProperty('dropHot', bool(hot))
        self.hint_label.setProperty('hot', bool(hot))
        if hot:
            if self.kind == 'active':
                text = '松开即可下载' if online else '松开即可启用'
            else:
                text = '松开即可停用'
        else:
            text = self._default_hint
        self.hint_label.setText(text)
        _repolish(self)
        _repolish(self.hint_label)

    def _mime_ok(self, event):
        if self.kind == 'downloads':
            return False
        mime = event.mimeData()
        if mime is None or not mime.hasFormat(MIME_MODULE):
            return False
        if mime.hasFormat(MIME_FROM):
            try:
                source_kind = bytes(mime.data(MIME_FROM)).decode('utf-8')
            except Exception:
                source_kind = ''
            if source_kind == self.kind:
                return False  # 同区拖动不处理，避免无意义的高亮
        return True

    def _handle_drag_event(self, event):
        et = event.type()
        if et in (QEvent.DragEnter, QEvent.DragMove):
            if self._mime_ok(event):
                online = False
                try:
                    mid = bytes(event.mimeData().data(MIME_MODULE)).decode('utf-8')
                    online = mid not in self.dialog._rows
                except Exception:
                    pass
                self.set_hot(True, online=online)
                event.acceptProposedAction()
                return True
            event.ignore()
            return True
        if et == QEvent.DragLeave:
            self.set_hot(False)
            return True
        if et == QEvent.Drop:
            if self._mime_ok(event):
                self.set_hot(False)
                try:
                    mid = bytes(event.mimeData().data(MIME_MODULE)).decode('utf-8')
                except Exception:
                    mid = ''
                event.acceptProposedAction()
                if mid:
                    self.dialog._handle_drop(mid, self.kind)
                return True
            self.set_hot(False)
            return True
        return False

    def eventFilter(self, obj, event):
        if obj in (self.body, self.scroll.viewport()) or obj is self:
            if event.type() in (QEvent.DragEnter, QEvent.DragMove, QEvent.DragLeave, QEvent.Drop):
                if self._handle_drag_event(event):
                    return True
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event):
        self._handle_drag_event(event)

    def dragMoveEvent(self, event):
        self._handle_drag_event(event)

    def dragLeaveEvent(self, event):
        self.set_hot(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._handle_drag_event(event)


class ModuleManagerDialog(QDialog):
    progressSig = Signal(str)
    catalogSig = Signal(dict)             # 在线模块清单拉取结果（后台线程 -> 界面）
    installSig = Signal(str, bool, str)   # 模块下载结果：id, 是否成功, 错误文本

    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.ctx = manager.ctx
        self.setObjectName('modDialog')
        self.setWindowTitle('功能模块')
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint)
        ico = os.path.join(ROOT, 'assets', 'icon.ico')
        if os.path.exists(ico):
            self.setWindowIcon(QIcon(ico))
        self.resize(1060, 940)
        self.setMinimumSize(920, 720)

        rows = self.manager.catalog()
        self._rows = {r['id']: r for r in rows}
        self._order = [r['id'] for r in rows]
        self._active = {r['id']: bool(r.get('enabled')) for r in rows}
        self._cards = {}
        self._flash_ids = set()
        self._status_seq = 0
        self._drag_card = None
        self._remote = {}
        self._remote_loaded = False
        self._remote_loading = False
        self._remote_error = ''
        self._manual_refresh = False
        self._installing = set()
        self._control = None
        self._install_err = {}
        self._downloading_page = False
        self.catalogSig.connect(self._on_catalog)
        self.installSig.connect(self._on_install_done)
        self.progressSig.connect(self._on_progress)

        self.setStyleSheet(T.dialog_qss(console=False) + self._extra_qss())

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(14)

        # ---------------- 顶部标题
        header = QHBoxLayout()
        header.setSpacing(12)
        mark = BrandMark()
        header.addWidget(mark, 0, Qt.AlignVCenter)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel('功能模块')
        title.setObjectName('heroTitle')
        title_col.addWidget(title)
        sub = QLabel('拖动卡片即可启用或停用，设置自动保存。')
        sub.setObjectName('heroSub')
        sub.setWordWrap(True)
        title_col.addWidget(sub)
        header.addLayout(title_col, 1)

        stats = QHBoxLayout()
        stats.setSpacing(18)
        self._stat_on = self._make_stat('运行中', T.GOLD)
        self._stat_off = self._make_stat('待启用', T.GOLD_INK)
        stats.addLayout(self._stat_on['box'])
        stats.addLayout(self._stat_off['box'])
        header.addLayout(stats, 0)
        self.btn_pin = window_pin.make_pin_button(self, 'module_manager')
        header.addWidget(self.btn_pin, 0, Qt.AlignTop)
        root.addLayout(header)

        # ---------------- 主区域：左侧运行中机架 + 右侧模块库
        main = QHBoxLayout()
        main.setSpacing(14)
        self.active_bay = ModuleBay(
            self, 'active', '运行中', '按住卡片任意位置拖到右侧停用 · 拖回左侧即可重新启用', columns=2)
        self.library_bay = ModuleBay(
            self, 'library', '模块库', '已安装的模块会出现在这里，拖到左侧即可启用', columns=1)
        main.addWidget(self.active_bay, 3)
        main.addWidget(self.library_bay, 2)
        self.download_bay = ModuleBay(self, 'downloads', '模块下载',
            '下载大小包含所需依赖。下载后会自动校验，回到右侧模块库等待启用。', columns=2)
        main.addWidget(self.download_bay, 5)
        self.download_bay.hide()
        root.addLayout(main, 1)

        # ---------------- 底栏
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.foot_tip = QLabel(DEFAULT_FOOT)
        self.foot_tip.setObjectName('footTip')
        self.foot_tip.setWordWrap(True)
        foot.addWidget(self.foot_tip, 1)
        self.btn_refresh = QPushButton('刷新列表')
        self.btn_refresh.hide()
        self.btn_refresh.setObjectName('linkBtn')
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.clicked.connect(lambda: self._refresh_online(manual=True))
        foot.addWidget(self.btn_refresh)
        self.btn_pause = QPushButton('暂停下载')
        self.btn_pause.setObjectName('cancelBtn')
        self.btn_pause.setCursor(Qt.PointingHandCursor)
        self.btn_pause.setAutoDefault(False)
        self.btn_pause.clicked.connect(self._toggle_pause)
        self.btn_pause.hide()
        foot.addWidget(self.btn_pause)
        self.btn_cancel = QPushButton('关闭')
        self.btn_cancel.setObjectName('cancelBtn')
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        foot.addWidget(self.btn_cancel)
        self.btn_download = QPushButton('模块下载')
        self.btn_download.setObjectName('saveBtn')
        self.btn_download.setCursor(Qt.PointingHandCursor)
        self.btn_download.setDefault(True)
        self.btn_download.setAutoDefault(True)
        self.btn_download.clicked.connect(self._toggle_downloads)
        foot.addWidget(self.btn_download)
        root.addLayout(foot)

        self._render()


    # ------------------------------------------------------------ 顶部统计
    def _make_stat(self, label_text, color):
        box = QVBoxLayout()
        box.setSpacing(0)
        num = QLabel('0')
        num.setObjectName('statNum')
        num.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        num.setStyleSheet(f'color: {color};')
        lbl = QLabel(label_text)
        lbl.setObjectName('statLbl')
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        box.addWidget(num)
        box.addWidget(lbl)
        return {'box': box, 'num': num}

    # ------------------------------------------------------------ 样式
    def _extra_qss(self):
        return f'''
            QDialog#modDialog {{ background: transparent; }}
            QLabel {{ font-family: {T.FONT}; color: {T.INK_SOFT}; }}
            QLabel#heroTitle {{ color: {T.INK}; font-size: 25px; font-weight: 800; }}
            QLabel#heroSub {{ color: #6b5d4a; font-size: 12px; }}
            QLabel#statNum {{ font-size: 19px; font-weight: 800; }}
            QLabel#statLbl {{ color: #7a6c58; font-size: 10.5px; font-weight: 600; }}

            QFrame#activeZone {{
                background: {PANEL_INK};
                border: 2px solid {PANEL_INK_LINE};
                border-radius: 18px;
            }}
            QFrame#activeZone[dropHot="true"] {{
                background: #31281e;
                border: 2px solid {T.GOLD};
            }}
            QFrame#libraryZone {{
                background: #ede1cd;
                border: 2px solid #dfcfb2;
                border-radius: 18px;
            }}
            QFrame#libraryZone[dropHot="true"] {{
                background: #f4ead8;
                border: 2px solid {T.GOLD};
            }}
            QLabel#bayTitle {{ font-size: 13px; font-weight: 800; }}
            #activeZone QLabel#bayTitle {{ color: {PANEL_TEXT}; }}
            #libraryZone QLabel#bayTitle {{ color: {T.INK}; }}
            QLabel#bayCount {{
                font-size: 11px; font-weight: 800; border-radius: 9px;
                padding: 1px 8px; min-width: 16px;
            }}
            #activeZone QLabel#bayCount {{
                color: #241b10; background: {T.GOLD}; border: 1px solid {T.GOLD};
            }}
            #libraryZone QLabel#bayCount {{
                color: {T.INK_SOFT}; background: #fff8ec; border: 1px solid #d9c7a6;
            }}
            QLabel#bayHint {{ font-size: 11.5px; }}
            #activeZone QLabel#bayHint {{ color: {PANEL_HINT}; }}
            #libraryZone QLabel#bayHint {{ color: #756752; }}
            #activeZone QLabel#bayHint[hot="true"] {{ color: #ffd58a; font-weight: 700; }}
            #libraryZone QLabel#bayHint[hot="true"] {{ color: {T.GOLD_DEEP}; font-weight: 700; }}

            QScrollArea {{ background: transparent; border: none; }}
            QWidget#bayBody {{ background: transparent; }}
            #activeZone QScrollBar:vertical {{
                background: transparent; width: 8px; margin: 2px 0 2px 2px;
            }}
            #activeZone QScrollBar::handle:vertical {{
                background: #5f4f3c; border-radius: 4px; min-height: 32px;
            }}
            #activeZone QScrollBar::handle:vertical:hover {{ background: #806b51; }}
            #activeZone QScrollBar::add-line:vertical, #activeZone QScrollBar::sub-line:vertical {{ height: 0; }}
            #activeZone QScrollBar::add-page:vertical, #activeZone QScrollBar::sub-page:vertical {{ background: transparent; }}
            #libraryZone QScrollBar:vertical {{
                background: transparent; width: 8px; margin: 2px 0 2px 2px;
            }}
            #libraryZone QScrollBar::handle:vertical {{
                background: #cdb793; border-radius: 4px; min-height: 32px;
            }}
            #libraryZone QScrollBar::handle:vertical:hover {{ background: #b99c70; }}
            #libraryZone QScrollBar::add-line:vertical, #libraryZone QScrollBar::sub-line:vertical {{ height: 0; }}
            #libraryZone QScrollBar::add-page:vertical, #libraryZone QScrollBar::sub-page:vertical {{ background: transparent; }}

            QFrame#modCard {{ border-radius: 12px; }}
            QFrame#modCard[state="active"] {{
                background: {T.SURFACE};
                border: 1px solid #e8d9c0;
            }}
            QFrame#modCard[state="active"]:hover {{
                background: #ffffff;
                border: 1px solid #eec074;
            }}
            QFrame#modCard[state="idle"] {{
                background: {CARD_IDLE};
                border: 1px dashed {CARD_DASH};
            }}
            QFrame#modCard[state="idle"]:hover {{
                background: #fffdf8;
                border: 1px dashed {T.GOLD};
            }}
            QFrame#modCard[online="true"] {{
                background: #fffaf0;
                border: 1px dashed #d59a37;
            }}
            QFrame#modCard[online="true"]:hover {{
                background: #fff6e4;
                border: 1px dashed {T.GOLD_DEEP};
            }}
            QFrame#modCard[installing="true"] {{
                background: #f6ecd8;
                border: 1px dashed #c9a468;
            }}
            QFrame#modCard[attention="true"] {{ border: 2px solid {T.LIVE}; }}
            QFrame#modCard[grabbing="true"],
            QFrame#modCard[state="active"][grabbing="true"],
            QFrame#modCard[state="idle"][grabbing="true"] {{
                background: #fffaf0;
                border: 1px solid {T.GOLD};
            }}

            QLabel#modName {{ color: {T.INK}; font-size: 14px; font-weight: 800; }}
            QLabel#modVer {{
                color: #74644f; font-size: 10.5px; font-weight: 600;
                background: #f5ecdc; border-radius: 6px; padding: 1px 6px;
            }}
            QLabel#modDesc {{ color: {T.INK_SOFT}; font-size: 11.5px; }}
            QLabel#modMeta {{ color: #756651; font-size: 10.5px; }}
            QLabel#modDrag {{
                color: #6f604c; font-size: 10px; font-weight: 700;
                background: #f2e7d3; border: 1px solid #decbaa; border-radius: 8px;
                padding: 2px 7px;
            }}
            QLabel#modDrag[state="active"] {{
                color: {T.GOLD_INK}; background: #fdf1da; border-color: #eccb96;
            }}
            QLabel#modDrag[state="download"] {{
                color: #6b3f05; background: #fbe7c2; border-color: #dda94a;
            }}
            QLabel#modWarn {{ color: {STATUS_WARN}; font-size: 10.5px; font-weight: 700; }}
            QLabel#modCat {{
                font-size: 10.5px; font-weight: 700; border-radius: 7px; padding: 2px 8px;
            }}
            QLabel#modCat[tone="normal"] {{
                color: {T.GOLD_INK}; background: {T.GOLD_SOFT}; border: 1px solid {T.GOLD_LINE};
            }}
            QLabel#modCat[tone="test"] {{
                color: #a3143a; background: {T.LIVE_SOFT}; border: 1px solid {T.LIVE_LINE};
            }}

            QLabel#sectionTitle {{ font-size: 11.5px; font-weight: 800; }}
            #activeZone QLabel#sectionTitle {{ color: #ffadc0; }}
            #libraryZone QLabel#sectionTitle {{ color: #a3143a; }}
            #libraryZone QLabel#sectionTitle[tone="online"] {{ color: {T.GOLD_INK}; }}
            QLabel#sectionHint {{ font-size: 11px; }}
            #activeZone QLabel#sectionHint {{ color: #b9a98f; }}
            #libraryZone QLabel#sectionHint {{ color: #7a6c58; }}
            QFrame#sectionLine {{ border: none; max-height: 1px; min-height: 1px; }}
            #activeZone QFrame#sectionLine {{ background: #4c3f30; }}
            #libraryZone QFrame#sectionLine {{ background: #d9c6a6; }}
            #libraryZone QFrame#sectionLine[tone="online"] {{ background: #d9b77e; }}
            QLabel#onlineNote {{ color: #7a6c58; font-size: 11px; padding: 2px 2px 4px 2px; }}

            QFrame#modSlot {{
                background: transparent;
                border: 1px dashed #5a4c3c;
                border-radius: 12px;
                min-height: 118px;
            }}
            QLabel#slotText {{ color: #ad9d85; font-size: 11.5px; }}
            QLabel#emptyState {{
                color: #756651; font-size: 12px; padding: 26px 12px;
            }}

            QPushButton {{
                background: {T.SURFACE}; border: 1px solid #d9c7a6; border-radius: 10px;
                padding: 9px 18px; font-size: 12.5px; color: #3e3427; font-weight: 600;
                font-family: {T.FONT};
            }}
            QPushButton:hover {{ background: #fff4de; border-color: #e2b25f; }}
            QPushButton:pressed {{ background: #f9e6c4; }}
            QPushButton:focus {{ border: 2px solid {T.GOLD_DEEP}; }}
            QPushButton#saveBtn {{
                background: {T.GOLD}; border: 1px solid #d9890c; color: #241b10;
                font-weight: 800; padding: 9px 22px; min-width: 104px;
            }}
            QPushButton#saveBtn:hover {{ background: #f0a52c; border-color: #f0a52c; }}
            QPushButton#saveBtn:pressed {{ background: #cf8411; }}
            QPushButton#saveBtn:focus {{ border: 2px solid {T.GOLD_INK}; }}
            QPushButton#getModule {{
                background: #fff2d7; border: 1px solid #ebc17e; border-radius: 7px;
                color: #834700; font-size: 11.5px; font-weight: 700; padding: 5px 9px;
            }}
            QPushButton#getModule:hover {{ background: #ffe5af; border-color: #d69c43; }}
            QPushButton#getModule:disabled {{ color: #887662; background: #eee4d4; }}
            QPushButton#removeModule {{
                background: transparent; border: none; border-radius: 6px;
                color: #ac4036; font-size: 11.5px; font-weight: 700; padding: 5px 8px;
            }}
            QPushButton#removeModule:hover {{ background: #fce5de; }}
            QPushButton#linkBtn {{
                background: transparent; border: none; border-radius: 6px;
                color: {T.GOLD_INK}; font-size: 11.5px; font-weight: 700;
                padding: 5px 8px; min-width: 0;
            }}
            QPushButton#linkBtn:hover {{ color: {T.GOLD_DEEP}; background: #f4e6cc; }}
            QPushButton#linkBtn:pressed {{ color: #5f3a04; background: #ecd9b7; }}
            QLabel#footTip {{ color: #7a6c58; font-size: 11px; }}
        '''

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.PAPER))
        # 极浅的点阵纸纹：给装配台一点手作台面的触感
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(140, 122, 96, 24))
        for yy in range(16, self.height(), 26):
            for xx in range(16, self.width(), 26):
                p.drawEllipse(QRectF(xx, yy, 1.3, 1.3))

    # ------------------------------------------------------------ 状态操作
    def _active_ids(self):
        return [mid for mid in self._order if self._active.get(mid)]

    def _idle_ids(self):
        return [mid for mid in self._order if not self._active.get(mid)]

    def _dep_closure(self, mid, seen=None):
        """mid 直接或间接依赖的全部模块 id（按清单，不考虑当前是否启用）"""
        seen = set() if seen is None else seen
        mf = self.manager.manifests.get(mid) or {}
        for dep in (mf.get('requires') or []):
            dep = str(dep)
            if dep in self.manager.manifests and dep not in seen:
                seen.add(dep)
                self._dep_closure(dep, seen)
        return seen

    def _active_dependents(self, mid):
        return [other for other in self._active_ids()
                if other != mid and mid in self._dep_closure(other)]

    def _name(self, mid):
        row = self._rows.get(mid) or {}
        return str(row.get('name') or self.manager.manifests.get(mid, {}).get('name') or mid)

    def _enable(self, mid, announce=True):
        if mid not in self._rows or self._active.get(mid):
            return []
        added = []
        todo = [mid]
        while todo:
            cur = todo.pop(0)
            if self._active.get(cur):
                continue
            self._active[cur] = True
            added.append(cur)
            mf = self.manager.manifests.get(cur) or {}
            for dep in (mf.get('requires') or []):
                dep = str(dep)
                if dep in self.manager.manifests and not self._active.get(dep):
                    todo.append(dep)
        if announce:
            extra = [m for m in added if m != mid]
            if extra:
                self._set_status('已启用「%s」，并自动带上依赖：%s' % (
                    self._name(mid), '、'.join(self._name(m) for m in extra)))
            else:
                self._set_status('已启用「%s」' % self._name(mid))
        return added

    def _disable(self, mid, announce=True):
        if mid not in self._rows or not self._active.get(mid):
            return False
        blockers = self._active_dependents(mid)
        if blockers:
            names = '、'.join('「%s」' % self._name(b) for b in blockers)
            self._set_status('「%s」还被%s依赖，先停用依赖它的模块' % (self._name(mid), names),
                             'warn', 4200)
            self._flash_ids = set(blockers)
            self._render()
            QTimer.singleShot(1400, self._clear_flash)
            return False
        self._active[mid] = False
        if announce:
            self._set_status('已停用「%s」，需要时随时从右侧模块库拖回' % self._name(mid))
        return True

    def _clear_flash(self):
        if not self._flash_ids:
            return
        self._flash_ids = set()
        for mid, card in self._cards.items():
            try:
                card.setProperty('attention', False)
                _repolish(card)
            except Exception:
                pass

    # ------------------------------------------------------------ 在线模块下载
    def select_renderer(self, enable):
        if self._installing:
            return
        if not enable:
            for mid in ('wardrobe','pet3d'):
                self._disable(mid, announce=False)
            self._set_status('已切换到 2D，保留已下载的 3D 和衣柜。', 'ok', 6500)
            self._apply()
        elif 'pet3d' in self._rows:
            self._handle_drop('pet3d', 'active')
        else:
            self._show_downloads(True)
            self._set_status('请先下载「3D 小疯」，再从右侧启用。')

    def _download_size(self, mid, seen=None):
        seen = set() if seen is None else seen
        if mid in seen or mid in self._rows:
            return 0
        seen.add(mid)
        row = self._remote.get(mid, {})
        return int(row.get('size') or 0) + sum(
            self._download_size(dep, seen) for dep in row.get('requires', []))

    def _uninstall(self, mid):
        if mid == 'updater' or mid not in self._rows or self._installing:
            return
        if mid in self.manager.enabled or self._active.get(mid):
            self._set_status('请先停用，再删除模块。', 'warn')
            return
        blockers = [self._name(m) for m in self._rows if mid in self._dep_closure(m) and m != mid]
        if blockers:
            self._set_status('请先删除依赖它的模块「' + '、'.join(blockers) + '」。', 'warn', 6000)
            return
        folder = os.path.abspath(os.path.join(self.manager.modules_dir, mid))
        detail = f'将永久删除以下目录及其全部文件，无法从本地恢复。\n{folder}'
        if not os.path.isfile(os.path.join(self.manager.modules_dir, '..', 'module-lock.json')):
            detail += '\n当前是开发目录，该模块的源码也会删除，可能影响打包。'
        if QMessageBox.question(self, '删除模块', f'确定删除「{self._name(mid)}」？\n{detail}\n保留目录外的个人设置和使用记录。',
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            complete = module_store.remove_module(mid, self.manager.modules_dir, self.manager.enabled)
            self._reload_rows(self.manager.rescan())
            self._render()
            if complete:
                self._set_status('本地模块文件已删除。', 'ok')
            else:
                self._set_status('文件被占用，尚未完全删除。请保持停用，下次启动会重试。', 'warn', 8000)
        except Exception as e:
            self._set_status(str(e), 'warn', 6000)

    def reject(self):
        if self._installing:
            # 下载线程与窗口解耦：关闭只隐藏，后台继续；从托盘再次打开能看到实时进度。
            self._set_status('模块正在后台下载，重新打开「功能模块」可查看进度或暂停。', 'info', 0)
            self.hide()
            return
        super().reject()

    def _on_progress(self, text):
        if self._control is not None and self._control.is_paused():
            return
        self._set_status(text, 'info', 0)

    def _toggle_pause(self):
        control = self._control
        if not self._installing or control is None:
            return
        mid = next(iter(self._installing), '')
        name = str((self._remote.get(mid) or {}).get('name') or mid or '模块')
        if control.is_paused():
            control.resume()
            self.btn_pause.setText('暂停下载')
            self._set_status(f'继续下载「{name}」…', 'info', 0)
        else:
            control.pause()
            self.btn_pause.setText('继续下载')
            self._set_status(f'已暂停「{name}」：已下载的数据会保留，关闭窗口也不会丢失。', 'info', 0)
        self._render()

    def _online_ids(self):
        return sorted([mid for mid in self._remote if mid not in self._rows],
                      key=lambda mid: (int(self._remote[mid].get('order', 100) or 100),
                                       str(self._remote[mid].get('name') or mid)))

    def _online_row(self, mid):
        r = dict(self._remote.get(mid) or {})
        saved_bytes, saved_pct = 0, 0
        try:
            saved_bytes, saved_pct = module_store.partial_progress(
                r, getattr(self.manager, 'modules_dir', None))
        except Exception:
            pass
        r.update({
            'installed': False, 'enabled': False, 'has_error': False, 'error': '',
            'installing': mid in self._installing,
            'paused': bool(mid in self._installing and self._control is not None and self._control.is_paused()),
            'online_error': self._install_err.get(mid, ''),
            'saved_bytes': saved_bytes, 'saved_pct': saved_pct,
        })
        return r

    def _refresh_online(self, manual=False):
        if self._remote_loading:
            return
        if module_store is None:
            self._remote_loaded = True
            self._remote_error = '缺少模块下载组件 module_store.py'
            if manual:
                self._set_status('获取在线模块失败：' + self._remote_error, 'warn', 6000)
            self._render()
            return
        self._remote_loading = True
        self._manual_refresh = bool(manual)
        if manual:
            self._set_status('正在获取在线模块列表…', 'info', 2500)

        def job():
            try:
                res = module_store.fetch_catalog(self.ctx.cfg)
                if not isinstance(res, dict):
                    res = {'ok': False, 'reason': '返回格式不对'}
            except Exception as e:
                res = {'ok': False, 'reason': f'{type(e).__name__}: {e}'}
            try:
                self.catalogSig.emit(res)
            except RuntimeError:
                pass  # Window closed while fetching the index.

        threading.Thread(target=job, daemon=True, name='xf-module-catalog').start()

    def _on_catalog(self, res):
        self._remote_loading = False
        manual = self._manual_refresh
        self._manual_refresh = False
        if isinstance(res, dict) and res.get('ok'):
            self._remote = {}
            for m in (res.get('modules') or []):
                if isinstance(m, dict) and m.get('id'):
                    self._remote[str(m['id'])] = m
            self._remote_error = ''
            self._remote_loaded = True
            n = len(self._online_ids())
            if manual or (n and not res.get('pinned')):
                txt = f'在线模块已刷新：可下载 {n} 个' if n else '在线模块已刷新：暂无新模块'
                self._set_status(txt, 'ok' if n else 'info', 4200)
        else:
            self._remote_error = str((res or {}).get('reason') or '未知错误')
            self._remote_loaded = True
            if manual:
                self._set_status('获取在线模块失败：' + self._remote_error, 'warn', 6500)
        self._render()

    def _reload_rows(self, rows=None):
        if rows is None:
            try:
                rows = self.manager.catalog()
            except Exception:
                rows = list(self._rows.values())
        old_active = dict(self._active)
        self._rows = {r['id']: r for r in rows}
        self._order = [r['id'] for r in rows]
        self._active = {mid: old_active.get(mid, bool(self._rows[mid].get('enabled')))
                        for mid in self._order}
        self._cards = {}

    def _start_install(self, mid):
        if mid in self._rows or mid in self._installing or mid not in self._remote:
            return
        if module_store is None:
            self._set_status('下载失败：缺少模块下载组件', 'warn', 6000)
            return
        if self._installing:
            self._set_status('请等当前模块安装完成。', 'info')
            return
        name = str(self._remote[mid].get('name') or mid)
        packages = dict(self._remote)
        control = module_store.DownloadControl()
        self._control = control
        self._installing.add(mid)
        self.btn_download.setEnabled(False)
        self.btn_refresh.setEnabled(False)
        self.btn_pause.setText('暂停下载')
        self.btn_pause.setEnabled(True)
        self.btn_pause.show()
        self.btn_cancel.setToolTip('关闭后下载会在后台继续，从托盘重新打开可查看进度')
        self._install_err.pop(mid, None)
        try:
            _, saved_pct = module_store.partial_progress(
                self._remote.get(mid) or {}, getattr(self.manager, 'modules_dir', None))
        except Exception:
            saved_pct = 0
        self._set_status(f'正在继续下载「{name}」…' if saved_pct > 0
                         else f'正在下载「{name}」…', 'info', 0)
        self._render()

        def job():
            try:
                mod_dir = getattr(self.manager, 'modules_dir', None)
                module_store.install_bundle(packages, mid, modules_dir=mod_dir,
                                            progress=self.progressSig.emit, control=control)
                self.installSig.emit(mid, True, '')
            except Exception as e:
                try:
                    self.installSig.emit(mid, False, str(e) or type(e).__name__)
                except RuntimeError:
                    pass  # 窗口已销毁，下载在后台结束

        threading.Thread(target=job, daemon=True, name=f'xf-module-install-{mid}').start()

    def _on_install_done(self, mid, ok, err):
        self._installing.discard(mid)
        self._control = None
        self.btn_pause.hide()
        self.btn_cancel.setToolTip('')
        for button in (self.btn_download, self.btn_refresh, self.btn_cancel):
            button.setEnabled(True)
        name = str((self._remote.get(mid) or {}).get('name') or mid)
        if not ok:
            self._reload_rows(self.manager.rescan())
            self._install_err[mid] = err or '未知错误'
            self._set_status(f'下载「{name}」失败：{self._install_err[mid]}', 'warn', 8000)
            self._render()
            return
        try:
            if hasattr(self.manager, 'rescan'):
                rows = self.manager.rescan()
            else:
                if hasattr(self.manager, 'scan'):
                    self.manager.scan()
                rows = self.manager.catalog()
        except Exception:
            rows = None
        self._reload_rows(rows)
        if mid not in self._rows:
            self._set_status(f'「{name}」下载完成，但没有读到模块清单', 'warn', 7000)
            self._render()
            return
        self._active[mid] = False
        self._flash_ids = {mid}
        self._show_downloads(False)
        self._set_status(f'「{name}」已下载，拖到左侧即可启用。', 'ok', 5600)
        QTimer.singleShot(0, self, lambda: self.library_bay.scroll.ensureWidgetVisible(
            self._cards[mid]) if mid in self._cards and not self._downloading_page else None)
        QTimer.singleShot(1800, self, self._clear_flash)

    def _handle_drop(self, mid, target):
        if self._installing or mid not in self._rows or self._downloading_page:
            return
        if target == 'active' and self._enable(mid):
            self._apply()
        elif target == 'library' and self._disable(mid):
            self._apply()

    def _start_drag(self, card, press_local):
        if card.online:
            return
        if card is None or getattr(card, 'mid', None) in self._installing:
            return
        mime = QMimeData()
        mime.setData(MIME_MODULE, card.mid.encode('utf-8'))
        mime.setData(MIME_FROM, ('active' if card.active else 'library').encode('utf-8'))
        drag = QDrag(self)
        drag.setMimeData(mime)
        pix = card.grab()
        drag.setPixmap(pix)
        drag.setHotSpot(press_local)
        card.setCursor(Qt.ClosedHandCursor)
        self._drag_card = card
        try:
            drag.exec(Qt.MoveAction)
        finally:
            self._drag_card = None
            try:
                card.setCursor(Qt.OpenHandCursor)
                card.setProperty('grabbing', False)
                _repolish(card)
            except RuntimeError:
                pass  # 投放成功后旧卡片已被 _render 替换

    def _set_status(self, text, tone='info', ms=3800):
        self._status_seq += 1
        seq = self._status_seq
        color = {'warn': STATUS_WARN, 'ok': STATUS_OK, 'info': STATUS_INFO}.get(tone, STATUS_INFO)
        self.foot_tip.setStyleSheet(f'color: {color}; font-size: 11.5px; font-weight: 700;')
        self.foot_tip.setText(text)

        def _restore():
            if seq != self._status_seq:
                return
            self.foot_tip.setStyleSheet('')
            self.foot_tip.setText(DEFAULT_FOOT)

        if ms > 0:
            QTimer.singleShot(int(ms), self, _restore)

    # ------------------------------------------------------------ 渲染
    def _clear_grid(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for r in range(layout.rowCount()):
            layout.setRowStretch(r, 0)

    def _make_section_band(self, title, hint, tone='test'):
        box = QWidget()
        box.setObjectName('sectionBand')
        box.setProperty('tone', tone)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 8, 0, 2)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        t = QLabel(title)
        t.setObjectName('sectionTitle')
        t.setProperty('tone', tone)
        top.addWidget(t)
        top.addStretch(1)
        lay.addLayout(top)
        line = QFrame()
        line.setObjectName('sectionLine')
        line.setProperty('tone', tone)
        lay.addWidget(line)
        if hint:
            h = QLabel(hint)
            h.setObjectName('sectionHint')
            h.setWordWrap(True)
            lay.addWidget(h)
        return box

    def _make_slot(self, full_width=False):
        slot = QFrame()
        slot.setObjectName('modSlot')
        if full_width:
            slot.setMinimumHeight(190)
        lay = QVBoxLayout(slot)
        lay.setContentsMargins(12, 14, 12, 14)
        lay.setSpacing(6)
        lay.addStretch(1)
        plus = PlusMark()
        lay.addWidget(plus, 0, Qt.AlignHCenter)
        txt = QLabel('把右侧的模块拖到这里启用')
        txt.setObjectName('slotText')
        txt.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        txt.setWordWrap(True)
        lay.addWidget(txt)
        lay.addStretch(1)
        return slot

    def _fill_grid(self, bay, ids, active_side):
        grid = bay.grid
        self._clear_grid(grid)
        for c in range(bay.columns):
            grid.setColumnStretch(c, 1)
        row, col = 0, 0

        def place(w, span=None):
            nonlocal row, col
            if span is None:
                span = 1
            grid.addWidget(w, row, col, 1, span)
            if span >= bay.columns:
                row += 1
                col = 0
            else:
                col += span
                if col >= bay.columns:
                    col = 0
                    row += 1

        normal = [m for m in ids if (self._rows[m].get('category') or '') != '测试中']
        beta = [m for m in ids if (self._rows[m].get('category') or '') == '测试中']


        def place_card(mid):
            row_data = self._rows.get(mid)
            if row_data is None:
                if mid not in self._remote:
                    return
                row_data = self._online_row(mid)
            is_active = bool(active_side and row_data.get('installed', True))
            card = ModuleCard(self, row_data, is_active)
            if mid in self._flash_ids:
                card.setProperty('attention', True)
            self._cards[mid] = card
            place(card)
        if bay is self.download_bay:
            for mid in self._online_ids():
                place_card(mid)
            if not self._online_ids():
                msg = ('正在获取模块列表…' if self._remote_loading else
                       '获取失败，请点击「刷新列表」重试。' if self._remote_error else
                       '当前没有可下载的新模块。')
                empty = QLabel(msg)
                empty.setObjectName('emptyState')
                empty.setAlignment(Qt.AlignCenter)
                place(empty, span=bay.columns)
        elif active_side:
            if not ids:
                place(self._make_slot(full_width=True), span=bay.columns)
            else:
                for mid in normal:
                    place_card(mid)
                if beta:
                    if col != 0:
                        col = 0
                        row += 1
                    band = self._make_section_band(
                        '测试中', '新功能试运行中，可能还会调整；用着不顺手可以拖回右侧。')
                    place(band, span=bay.columns)
                    for mid in beta:
                        place_card(mid)
                # 补一个空槽，提示还能继续拖入
                if col != 0:
                    place(self._make_slot(), span=max(1, bay.columns - col))
                else:
                    place(self._make_slot())
        else:
            if not ids:
                txt = '还没有待启用的模块。\n点击下方「模块下载」添加功能。' 
                empty = QLabel(txt)
                empty.setObjectName('emptyState')
                empty.setAlignment(Qt.AlignCenter)
                empty.setWordWrap(True)
                place(empty, span=bay.columns)
            else:
                for mid in normal:
                    place_card(mid)
                if beta:
                    if col != 0:
                        col = 0
                        row += 1
                    band = self._make_section_band(
                        '测试中', '新功能试运行中，可能还会调整；拖到左侧即可试运行。')
                    place(band, span=bay.columns)
                    for mid in beta:
                        place_card(mid)



        # 把卡片顶到上方，剩余空间留白
        grid.setRowStretch(row + 1, 1)

    def _render(self):
        self._cards = {}
        active_ids = self._active_ids()
        idle_ids = self._idle_ids()
        self.active_bay.set_count(len(active_ids))
        available = len(idle_ids)
        self.library_bay.set_count(available)
        self._stat_on['num'].setText(str(len(active_ids)))
        self._stat_off['num'].setText(str(available))
        self.download_bay.set_count(len(self._online_ids()))
        if self._downloading_page:
            self._fill_grid(self.download_bay, [], False)
        else:
            self._fill_grid(self.active_bay, active_ids, True)
            self._fill_grid(self.library_bay, idle_ids, False)

    def _toggle_downloads(self):
        self._show_downloads(not self._downloading_page)

    def _show_downloads(self, show):
        self._downloading_page = show
        self.active_bay.setVisible(not show)
        self.library_bay.setVisible(not show)
        self.download_bay.setVisible(show)
        self.btn_refresh.setVisible(show)
        self.btn_download.setText('返回模块管理' if show else '模块下载')
        if show and not self._remote_loaded:
            self._refresh_online()
        self._render()

    def _apply(self):
        try:
            self.manager.apply_enabled(self._active_ids())
        except Exception as exc:
            self._set_status('切换失败，' + str(exc), 'warn', 8000)
        self._active = {mid: mid in self.manager.enabled for mid in self._order}
        self._reload_rows()
        self._render()
