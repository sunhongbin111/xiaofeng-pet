# -*- coding: utf-8 -*-
"""梦幻西游「战斗改动」页：把门派增强/削弱、法宝灵宝、召唤兽改动整合到一个类别。"""
import html as _html

from PySide6.QtCore import Qt, QSize, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

import ui_theme as T
import mhxy_balance_api as B

CATEGORY_ALL = '全部'
# 门派下拉的展示顺序（经典十八门派在前，新门派在后；未列出的殿后按名称排）
SECT_ORDER = (
    '大唐官府', '方寸山', '化生寺', '女儿村',
    '天宫', '普陀山', '龙宫', '五庄观',
    '阴曹地府', '魔王寨', '狮驼岭', '盘丝洞',
    '神木林', '凌波城', '无底洞', '花果山', '女魃墓', '天机城',
    '九黎城', '东海渊', '弥勒山',
)


def extra_qss():
    return f'''
        QLabel#editionLabel {{ color: #8c7d68; font-size: 11.5px; }}
        QPushButton#catPill {{
            background: transparent; border: 1px solid transparent; border-radius: 14px;
            padding: 5px 14px; color: #7a6c59; font-size: 12.5px; font-family: {T.FONT};
        }}
        QPushButton#catPill:hover {{
            background: #fffdf8; border-color: #eadfc9; color: {T.GOLD_INK};
        }}
        QPushButton#catPill:checked {{
            background: #f6dca6; border-color: #e6c584;
            color: #5a3707; font-weight: 700;
        }}
        QScrollArea#balanceDetailScroll {{
            background: transparent; border: none;
        }}
        QScrollArea#balanceDetailScroll > QWidget > QWidget {{
            background: transparent;
        }}
        QFrame#diffBefore {{
            background: #fbf6ee; border: 1px solid #e8ddcc; border-radius: 12px;
        }}
        QFrame#diffAfter {{
            background: #f3fbf5; border: 1px solid #cfe5d7; border-radius: 12px;
        }}
        QFrame#diffEffect {{
            background: #fff9ed; border: 1px solid #ecd5a6; border-radius: 12px;
        }}
        QFrame#diffNote {{
            background: #faf5ea; border: 1px solid #e8dcc8; border-radius: 10px;
        }}
        QLabel#diffTagBefore {{
            color: #86643d; background: #efe1cb; border-radius: 7px;
            padding: 2px 9px; font-size: 11px; font-weight: 700;
        }}
        QLabel#diffTagAfter {{
            color: #177a45; background: #ddf1e4; border-radius: 7px;
            padding: 2px 9px; font-size: 11px; font-weight: 700;
        }}
        QLabel#diffTagEffect {{
            color: {T.GOLD_INK}; background: #f6e1b8; border-radius: 7px;
            padding: 2px 9px; font-size: 11px; font-weight: 700;
        }}
        QLabel#diffTextBefore {{
            color: #625543; font-size: 13px; font-family: {T.FONT};
        }}
        QLabel#diffTextAfter {{
            color: #2c382f; font-size: 13px; font-family: {T.FONT};
        }}
        QLabel#diffTextEffect {{
            color: #3c3327; font-size: 13px; font-family: {T.FONT};
        }}
        QLabel#diffNoteTitle {{ color: #8a7658; font-size: 11.5px; font-weight: 700; }}
        QLabel#diffNoteText {{
            color: #7d6e5a; font-size: 12px; font-family: {T.FONT};
        }}
        QComboBox#sectFilter {{
            background: #fffdf9; border: 1px solid #d9c7a6; border-radius: 9px;
            padding: 4px 26px 4px 11px; min-height: 22px;
            color: #4a3a25; font-size: 12.5px; font-weight: 600; font-family: {T.FONT};
        }}
        QComboBox#sectFilter:hover {{ border-color: #dfb25f; background: #fffaf0; }}
        QComboBox#sectFilter:focus {{ border-color: {T.GOLD}; background: #fffdf8; }}
        QComboBox#sectFilter:disabled {{ color: #b7a88e; background: #f7f1e6; border-color: #eadfc9; }}
        QComboBox#sectFilter::drop-down {{
            border: none; width: 24px;
            subcontrol-origin: padding; subcontrol-position: center right;
        }}
        QComboBox#sectFilter QAbstractItemView {{
            background: #fffdf9; border: 1px solid #d9c7a6; border-radius: 8px;
            padding: 4px; color: #3f3222; font-size: 12.5px; outline: 0;
            selection-background-color: #f6dca6; selection-color: #5a3707;
        }}
        QComboBox#sectFilter QAbstractItemView::item {{
            min-height: 28px; padding: 2px 8px; border-radius: 6px;
        }}
    '''


class _SectCombo(QComboBox):
    """门派下拉框：在右侧自绘暖金色小箭头，保证无原生主题时也清晰可见。"""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        color = QColor('#8c7350') if self.isEnabled() else QColor('#c6b79f')
        pen = QPen(color, 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        cx = self.width() - 15
        cy = self.height() / 2 + 1
        p.drawLine(int(cx - 4), int(cy - 2), int(cx), int(cy + 2))
        p.drawLine(int(cx), int(cy + 2), int(cx + 4), int(cy - 2))
        p.end()


def _short(text, limit=46):
    s = ' '.join(str(text or '').split())
    if len(s) <= limit:
        return s
    return s[:limit].rstrip('，。；；、 ') + '…'


def _entry_meta(entry):
    parts = []
    if entry.get('sect'):
        parts.append(entry['sect'])
    if entry.get('school'):
        parts.append(entry['school'])
    if entry.get('section') and entry.get('category') != '门派':
        parts.append(entry['section'])
    return ' · '.join(parts) or entry.get('server_name') or ''


def _card_preview(entry):
    text = entry.get('after') or entry.get('effect') or entry.get('before') or ''
    return _short(text, 50) or '暂无详细说明'


class _ChangeCard(QFrame):
    def __init__(self, entry, parent=None):
        super().__init__(parent)
        self.setObjectName('feedCard')
        self.setProperty('active', False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(8)
        meta = QLabel(_short(_entry_meta(entry), 18))
        meta.setObjectName('feedCardDate')
        meta.setToolTip(_entry_meta(entry))
        top.addWidget(meta, 1)
        tag = QLabel(str(entry.get('category') or ''))
        tag.setObjectName('feedCardTag')
        tag.setAlignment(Qt.AlignCenter)
        top.addWidget(tag, 0)
        lay.addLayout(top)

        name = QLabel(_short(entry.get('name') or '未命名改动', 22))
        name.setObjectName('feedCardTitle')
        name.setToolTip(str(entry.get('name') or ''))
        lay.addWidget(name)

        desc_text = _card_preview(entry)
        desc = QLabel(desc_text)
        desc.setObjectName('feedCardDesc')
        desc.setWordWrap(True)
        desc.setFixedHeight(34)
        desc.setToolTip(str(entry.get('after') or entry.get('effect') or entry.get('before') or ''))
        lay.addWidget(desc)

        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_active(self, active):
        active = bool(active)
        if self.property('active') == active:
            return
        self.setProperty('active', active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class BalancePage(QWidget):
    """门派调整 / 法宝·灵宝 / 召唤兽 / 其他：官方门派调整页整合视图。"""

    def __init__(self, center, parent=None):
        super().__init__(parent)
        self.center = center
        self._server = 'time'
        self._category = CATEGORY_ALL
        self._sect = ''
        self._data = {}
        self._items = []
        self._cards = []
        self._current = None
        self._current_url = ''
        self.setObjectName('balancePage')

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # ---- 工具栏：时间服 / 畅玩服 + 搜索 + 计数 + 刷新
        toolbar = QFrame()
        toolbar.setObjectName('feedToolbar')
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(10, 7, 10, 7)
        bar.setSpacing(8)
        seg = QFrame()
        seg.setObjectName('segControl')
        seg_lay = QHBoxLayout(seg)
        seg_lay.setContentsMargins(3, 3, 3, 3)
        seg_lay.setSpacing(2)
        self.btn_time = QPushButton('时间服')
        self.btn_time.setObjectName('segBtn')
        self.btn_time.setCheckable(True)
        self.btn_time.setChecked(True)
        self.btn_cw = QPushButton('畅玩服')
        self.btn_cw.setObjectName('segBtn')
        self.btn_cw.setCheckable(True)
        self._seg_group = QButtonGroup(self)
        self._seg_group.setExclusive(True)
        self._seg_group.addButton(self.btn_time)
        self._seg_group.addButton(self.btn_cw)
        seg_lay.addWidget(self.btn_time)
        seg_lay.addWidget(self.btn_cw)
        bar.addWidget(seg)

        self.edit_search = QLineEdit()
        self.edit_search.setPlaceholderText('搜索门派 / 技能 / 法宝 / 召唤兽')
        self.edit_search.setClearButtonEnabled(True)
        self.edit_search.setMinimumWidth(180)
        bar.addWidget(self.edit_search, 1)

        self.combo_sect = _SectCombo()
        self.combo_sect.setObjectName('sectFilter')
        self.combo_sect.setToolTip('按门派筛选改动')
        self.combo_sect.setCursor(Qt.PointingHandCursor)
        self.combo_sect.setFixedWidth(156)
        self.combo_sect.setFixedHeight(32)
        self.combo_sect.setMaxVisibleItems(16)
        self.combo_sect.addItem('全部门派', '')
        self.combo_sect.setEnabled(False)
        self.combo_sect.setVisible(False)
        bar.addWidget(self.combo_sect)

        self.lbl_count = QLabel('')
        self.lbl_count.setObjectName('feedCount')
        bar.addWidget(self.lbl_count)

        self.btn_refresh = QPushButton('刷新')
        self.btn_refresh.setObjectName('feedRefresh')
        bar.addWidget(self.btn_refresh)
        root.addWidget(toolbar)

        # ---- 类别筛选：全部 / 门派 / 法宝·灵宝 / 召唤兽 / 其他
        cat_row = QHBoxLayout()
        cat_row.setContentsMargins(2, 0, 2, 0)
        cat_row.setSpacing(4)
        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        self.cat_buttons = {}
        for cat in (CATEGORY_ALL,) + B.CATEGORIES:
            btn = QPushButton(cat)
            btn.setObjectName('catPill')
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if cat == CATEGORY_ALL:
                btn.setChecked(True)
            btn.clicked.connect(lambda checked=False, c=cat: self._set_category(c))
            self._cat_group.addButton(btn)
            self.cat_buttons[cat] = btn
            cat_row.addWidget(btn)
        cat_row.addStretch(1)
        self.lbl_edition = QLabel('')
        self.lbl_edition.setObjectName('editionLabel')
        cat_row.addWidget(self.lbl_edition)
        root.addLayout(cat_row)

        # ---- 主区域：左侧改动列表 + 右侧对比详情
        shell = QFrame()
        shell.setObjectName('feedShell')
        shell_lay = QHBoxLayout(shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)

        self.list = QListWidget()
        self.list.setObjectName('feedList')
        self.list.setFixedWidth(392)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.StrongFocus)
        shell_lay.addWidget(self.list)

        div = QFrame()
        div.setObjectName('feedDivider')
        div.setFixedWidth(1)
        shell_lay.addWidget(div)

        detail = QFrame()
        detail.setObjectName('detailPane')
        detail_lay = QVBoxLayout(detail)
        detail_lay.setContentsMargins(0, 0, 0, 0)
        detail_lay.setSpacing(0)

        self.detail_scroll = QScrollArea()
        self.detail_scroll.setObjectName('balanceDetailScroll')
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setFrameShape(QFrame.NoFrame)
        self.detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName('balanceDetailContent')
        content.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        dlay = QVBoxLayout(content)
        dlay.setContentsMargins(22, 16, 22, 16)
        dlay.setSpacing(10)

        self.lbl_title = QLabel('选择左侧改动查看详情')
        self.lbl_title.setObjectName('detailTitle')
        self.lbl_title.setWordWrap(True)
        dlay.addWidget(self.lbl_title)
        self.lbl_meta = QLabel('门派增强削弱、法宝灵宝、召唤兽改动已整合到这里')
        self.lbl_meta.setObjectName('detailMeta')
        self.lbl_meta.setWordWrap(True)
        dlay.addWidget(self.lbl_meta)

        self.before_frame, self.before_text = self._diff_card('调整前', 'diffTagBefore', 'diffTextBefore', 'diffBefore')
        self.after_frame, self.after_text = self._diff_card('调整后', 'diffTagAfter', 'diffTextAfter', 'diffAfter')
        self.effect_frame, self.effect_text = self._diff_card('改动内容', 'diffTagEffect', 'diffTextEffect', 'diffEffect')
        for frame in (self.before_frame, self.after_frame, self.effect_frame):
            dlay.addWidget(frame)
            frame.hide()

        self.note_frame = QFrame()
        self.note_frame.setObjectName('diffNote')
        note_lay = QVBoxLayout(self.note_frame)
        note_lay.setContentsMargins(12, 9, 12, 10)
        note_lay.setSpacing(4)
        note_title = QLabel('补充说明')
        note_title.setObjectName('diffNoteTitle')
        note_lay.addWidget(note_title)
        self.note_text = QLabel('')
        self.note_text.setObjectName('diffNoteText')
        self.note_text.setWordWrap(True)
        self.note_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.note_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        note_lay.addWidget(self.note_text)
        self.note_frame.hide()
        dlay.addWidget(self.note_frame)
        dlay.addStretch(1)

        self.detail_scroll.setWidget(content)
        detail_lay.addWidget(self.detail_scroll, 1)

        foot = QWidget()
        foot_lay = QHBoxLayout(foot)
        foot_lay.setContentsMargins(20, 8, 16, 12)
        foot_lay.setSpacing(10)
        self.lbl_hint = QLabel('来源：梦幻西游电脑版官网公开门派调整页')
        self.lbl_hint.setObjectName('detailHint')
        foot_lay.addWidget(self.lbl_hint, 1)
        self.btn_open = QPushButton('查看官方原文')
        self.btn_open.setObjectName('openOfficial')
        self.btn_open.setCursor(Qt.PointingHandCursor)
        self.btn_open.setEnabled(False)
        foot_lay.addWidget(self.btn_open)
        detail_lay.addWidget(foot)
        shell_lay.addWidget(detail, 1)
        root.addWidget(shell, 1)

        self.empty_lbl = QLabel('', parent=self.list.viewport())
        self.empty_lbl.setObjectName('feedEmpty')
        self.empty_lbl.setAlignment(Qt.AlignCenter)
        self.empty_lbl.setWordWrap(True)
        self.empty_lbl.hide()

        self.btn_time.clicked.connect(lambda: self._change_server('time'))
        self.btn_cw.clicked.connect(lambda: self._change_server('cw'))
        self.btn_refresh.clicked.connect(self._refresh)
        self.edit_search.textChanged.connect(self._apply_filter)
        self.combo_sect.currentIndexChanged.connect(self._on_sect_changed)
        self.list.currentRowChanged.connect(self._on_row_changed)
        self.btn_open.clicked.connect(self._open_official)
        self.lbl_edition.setText('正在读取官方门派调整…')

    # ------------------------------------------------------------- 小部件
    def _diff_card(self, tag_text, tag_obj, text_obj, frame_obj):
        frame = QFrame()
        frame.setObjectName(frame_obj)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)
        tag_row = QHBoxLayout()
        tag_row.setContentsMargins(0, 0, 0, 0)
        tag = QLabel(tag_text)
        tag.setObjectName(tag_obj)
        tag.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        tag_row.addWidget(tag)
        tag_row.addStretch(1)
        lay.addLayout(tag_row)
        text = QLabel('')
        text.setObjectName(text_obj)
        text.setWordWrap(True)
        text.setTextFormat(Qt.PlainText)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay.addWidget(text)
        return frame, text

    # ------------------------------------------------------------- 数据入口
    def activate(self):
        data = self._data.get(self._server) or self.center.balance_cache.get(self._server)
        if data is not None:
            self.render_balance(self._server, data)
        else:
            self.center.ensure_balance(self._server)

    def ensure_if_needed(self):
        if self._server not in self._data and self._server not in self.center.balance_cache:
            self.center.ensure_balance(self._server)

    def _change_server(self, server):
        if server == self._server:
            return
        self._server = server
        self._current = None
        self._current_url = ''
        self._data.pop(server, None)
        cached = self.center.balance_cache.get(server)
        if cached is not None:
            self.render_balance(server, cached)
        else:
            self._show_loading('正在读取官方门派调整…')
            self.center.ensure_balance(server)

    def _refresh(self):
        self._current = None
        self._current_url = ''
        self._show_loading('正在刷新官方门派调整…')
        self.center.ensure_balance(self._server, force=True)

    def _set_category(self, cat):
        if cat == self._category:
            return
        self._category = cat
        self._populate_sect_filter()
        self._apply_filter()

    def _available_sects(self):
        """当前分类下实际有改动的门派 -> 条数，按固定门派顺序排列。"""
        counts = {}
        for e in self._items:
            if self._category != CATEGORY_ALL and e.get('category') != self._category:
                continue
            sect = str(e.get('sect') or '').strip()
            if sect:
                counts[sect] = counts.get(sect, 0) + 1
        order = {name: i for i, name in enumerate(SECT_ORDER)}
        return sorted(counts.items(), key=lambda kv: (order.get(kv[0], len(order)), kv[0]))

    def _populate_sect_filter(self):
        """根据当前分类更新门派下拉；分类没有门派属性时隐藏下拉并复位。"""
        opts = self._available_sects()
        valid = [s for s, _ in opts]
        if self._sect not in valid:
            self._sect = ''
        self.combo_sect.blockSignals(True)
        self.combo_sect.clear()
        self.combo_sect.addItem('全部门派', '')
        for sect, n in opts:
            self.combo_sect.addItem(f'{sect}（{n}）', sect)
        idx = self.combo_sect.findData(self._sect)
        self.combo_sect.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_sect.blockSignals(False)
        self.combo_sect.setEnabled(bool(opts))
        self.combo_sect.setVisible(bool(opts))

    def _reset_sect_filter(self):
        self._sect = ''
        self.combo_sect.blockSignals(True)
        self.combo_sect.clear()
        self.combo_sect.addItem('全部门派', '')
        self.combo_sect.setCurrentIndex(0)
        self.combo_sect.blockSignals(False)
        self.combo_sect.setEnabled(False)
        self.combo_sect.setVisible(False)

    def _on_sect_changed(self, index):
        sect = str(self.combo_sect.itemData(index) or '') if index >= 0 else ''
        if sect == self._sect:
            return
        self._sect = sect
        self._apply_filter()

    def _show_loading(self, text='正在读取官方门派调整，请稍候…'):
        self._items = []
        self._cards = []
        self.list.clear()
        self._reset_sect_filter()
        self.lbl_count.setText('')
        self.lbl_edition.setText(text)
        self.btn_refresh.setEnabled(False)
        self._set_list_message(text)
        self._show_empty_detail('正在读取官方改动…', '正在连接梦幻西游电脑版官网，请稍候。')
        self.lbl_hint.setText('来源：梦幻西游电脑版官网公开门派调整页')
        self._current_url = ''
        self.btn_open.setEnabled(False)

    def _set_list_message(self, text):
        self.empty_lbl.setText(text)
        self.empty_lbl.show()
        self.empty_lbl.raise_()
        self.empty_lbl.setGeometry(12, 18, self.list.width() - 24, 76)

    def _hide_list_message(self):
        self.empty_lbl.hide()

    # ------------------------------------------------------------- 渲染
    def render_balance(self, server, data):
        if server != self._server:
            return
        self._data[server] = data
        self.btn_refresh.setEnabled(True)
        self._items = list(data.get('entries') or [])
        counts = data.get('counts') or {}
        total = len(self._items)
        self.lbl_edition.setText(
            f"{data.get('server_name', '')} · {data.get('title', '')} · 共 {total} 项")

        # 类别按钮带上数量（例如「门派 141」），全部则只显示「全部」
        for cat, btn in self.cat_buttons.items():
            if cat == CATEGORY_ALL:
                btn.setText('全部')
            else:
                btn.setText(f'{cat} {counts.get(cat, 0)}')
        self._populate_sect_filter()
        self._apply_filter()

    def _filtered(self):
        kw = self.edit_search.text().strip().lower()
        out = []
        for e in self._items:
            if self._category != CATEGORY_ALL and e.get('category') != self._category:
                continue
            if self._sect and str(e.get('sect') or '').strip() != self._sect:
                continue
            if kw:
                head = ' '.join(str(e.get(k) or '') for k in (
                    'section', 'sect', 'school', 'name')).lower()
                hay = ' '.join(str(e.get(k) or '') for k in (
                    'category', 'section', 'sect', 'school', 'name',
                    'before', 'after', 'effect', 'extra')).lower()
                if kw not in hay:
                    continue
                # 名称/门派/流派命中的排在仅正文命中的前面
                out.append((0 if kw in head else 1, len(out), e))
            else:
                out.append((0, len(out), e))
        out.sort(key=lambda t: (t[0], t[1]))
        return [t[2] for t in out]

    def _apply_filter(self):
        items = self._filtered()
        self.list.blockSignals(True)
        self.list.clear()
        self._cards = []
        for e in items:
            li = QListWidgetItem()
            li.setSizeHint(QSize(364, 102))
            self.list.addItem(li)
            card = _ChangeCard(e)
            self.list.setItemWidget(li, card)
            self._cards.append(card)
        self.list.blockSignals(False)
        total = len(self._items)
        filtering = (self._category != CATEGORY_ALL or bool(self._sect)
                     or bool(self.edit_search.text().strip()))
        if filtering:
            self.lbl_count.setText(f'{len(items)} / {total} 项')
        else:
            self.lbl_count.setText(f'{total} 项')
        if not items:
            self._current = None
            if not total:
                msg = '官方门派调整页暂时没有可解析的改动。'
            elif self.edit_search.text().strip():
                msg = '没有匹配的改动，试试清空搜索词或切换类别。'
            elif self._sect:
                msg = f'「{self._sect}」在当前分类下没有改动，试试切回全部门派。'
            else:
                msg = f'「{self._category}」分类下暂无可显示的改动。'
            self._set_list_message(msg)
            self._show_empty_detail('暂无内容', '可以切换类别、清空搜索，或点右上角「刷新」重新读取官网。')
            self._current_url = ''
            self.btn_open.setEnabled(False)
            return
        self._hide_list_message()
        self.list.setCurrentRow(0)
        self._on_row_changed(0)

    def _on_row_changed(self, row):
        items = self._filtered()
        for i, card in enumerate(self._cards):
            card.set_active(i == row)
        if row < 0 or row >= len(items):
            return
        self._select_entry(items[row])

    def _show_empty_detail(self, title, meta):
        self.lbl_title.setText(title)
        self.lbl_meta.setText(meta)
        for frame in (self.before_frame, self.after_frame, self.effect_frame, self.note_frame):
            frame.hide()
        self.detail_scroll.verticalScrollBar().setValue(0)

    def _select_entry(self, entry):
        self._current = entry
        self._current_url = str(entry.get('source_url') or '')
        self.btn_open.setEnabled(bool(self._current_url))

        name = str(entry.get('name') or '改动详情')
        self.lbl_title.setText(name)
        meta_parts = [
            str(entry.get('server_name') or ''),
            str(entry.get('source_title') or ''),
            str(entry.get('category') or ''),
        ]
        if entry.get('sect'):
            meta_parts.append(str(entry['sect']))
        if entry.get('school'):
            meta_parts.append(str(entry['school']))
        if entry.get('section') and entry.get('category') != '门派':
            meta_parts.append(str(entry['section']))
        self.lbl_meta.setText(' · '.join([p for p in meta_parts if p]))

        before = str(entry.get('before') or '').strip()
        after = str(entry.get('after') or '').strip()
        effect = str(entry.get('effect') or '').strip()
        extra = str(entry.get('extra') or '').strip()

        self.before_text.setText(before)
        self.before_frame.setVisible(bool(before))
        self.after_text.setText(after)
        self.after_frame.setVisible(bool(after))
        self.effect_text.setText(effect)
        self.effect_frame.setVisible(bool(effect))
        self.note_text.setText(extra)
        self.note_frame.setVisible(bool(extra))
        self.detail_scroll.verticalScrollBar().setValue(0)
        self.lbl_hint.setText('内容摘自官网门派调整页 · 以游戏内最终生效为准')

    # ------------------------------------------------------------- 状态回调
    def set_balance_loading(self, server):
        if server != self._server:
            return
        self.btn_refresh.setEnabled(False)
        if not self._data.get(server):
            self._show_loading('正在读取官方门派调整…')

    def on_balance_loaded(self, server, data):
        self.render_balance(server, data)

    def on_balance_failed(self, server, message):
        if server != self._server:
            return
        self.btn_refresh.setEnabled(True)
        self._items = []
        self._cards = []
        self.list.clear()
        self._reset_sect_filter()
        self.lbl_count.setText('')
        self.lbl_edition.setText('读取失败')
        self._set_list_message('暂时连不上梦幻西游官网，点右上角「刷新」重试。')
        self._show_empty_detail('读取失败', (message or '网络错误'))
        self.lbl_hint.setText('读取失败 · ' + (message or '网络错误'))
        self._current_url = ''
        self.btn_open.setEnabled(False)

    def _open_official(self):
        if self._current_url:
            QDesktopServices.openUrl(QUrl(self._current_url))