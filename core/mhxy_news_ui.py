# -*- coding: utf-8 -*-
"""梦幻西游 · 更新公告与活动专题页面。

配合 mhxy_match_ui 的「梦幻西游」窗口使用：
- 左侧列表展示官方更新 / 活动条目；
- 右侧阅读官方正文（更新公告）或摘要（活动专题）；
- 支持时间服 / 畅玩服切换、关键词过滤、刷新与打开官方原文。
"""
import html as _html
import re

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QTextBrowser,
    QVBoxLayout, QWidget,
)
import ui_theme as T
import mhxy_match_api as api


def extra_qss():
    """梦幻西游窗口的扩展样式：深墨金顶栏、模块页签、公告 / 活动双栏阅读。"""
    return f'''
        QDialog {{ background: #eeeae2; }}
        QFrame#hero {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #241c14, stop:0.58 #35281a, stop:1 #4a3520);
            border: 1px solid #5a4328;
            border-radius: 16px;
        }}
        QLabel#heroTitle {{ color: #fff8ea; font-size: 23px; font-weight: 700; }}
        QLabel#heroSub {{ color: #d9c8ac; font-size: 12px; }}
        QLabel#heroBadge {{
            color: #f3d9a4; background: #4a3822; border: 1px solid #6b5231;
            border-radius: 10px; padding: 4px 10px; font-size: 11px;
        }}
        QFrame#tabWrap {{
            background: #fffdf8; border: 1px solid #e0d5c2; border-radius: 13px;
        }}
        QPushButton#hubTab {{
            background: transparent; border: none; border-radius: 9px;
            padding: 9px 20px; color: #6f6252; font-size: 13px; font-weight: 600;
            font-family: {T.FONT};
        }}
        QPushButton#hubTab:hover {{ background: #f6efe2; color: {T.GOLD_INK}; }}
        QPushButton#hubTab:checked {{ background: #f6dca6; color: #5a3707; font-weight: 700; }}
        QPushButton#hubTab:focus {{ outline: none; border: 1px solid {T.GOLD_LINE}; }}

        QFrame#matchToolbar, QFrame#feedToolbar {{
            background: #fffdf8; border: 1px solid #e1d7c6; border-radius: 12px;
        }}
        QFrame#viewSeg {{
            background: #f3ecdf; border: 1px solid #e7ddcc; border-radius: 9px;
        }}
        QPushButton#viewToggle {{
            background: transparent; border: 1px solid transparent; border-radius: 7px;
            padding: 5px 14px; color: #766857; font-size: 12.5px; font-family: {T.FONT};
        }}
        QPushButton#viewToggle:hover {{ color: {T.GOLD_INK}; border-color: transparent; }}
        QPushButton#viewToggle:checked, QPushButton#viewToggle:checked:hover {{
            background: #fffdf8; border-color: #e5c98f;
            color: {T.GOLD_INK}; font-weight: 700;
        }}
        QPushButton#refresh {{
            background: {T.GOLD}; border: 1px solid {T.GOLD}; border-radius: 8px;
            color: #ffffff; font-weight: 600; padding: 6px 18px;
            font-size: 12.5px; font-family: {T.FONT};
        }}
        QPushButton#refresh:hover {{ background: #f0a52c; border-color: #f0a52c; }}
        QPushButton#refresh:disabled {{ background: #e7d7b8; border-color: #e7d7b8; color: #fffaf0; }}
        QLabel#summary {{
            background: #fffdf8; color: #5d4c35; border: 1px solid #e7dcc8;
            border-radius: 10px; padding: 9px 14px; font-size: 12.5px;
        }}
        QLabel#status {{ color: #8d7f6b; font-size: 11.5px; }}
        QComboBox, QLineEdit {{
            min-height: 22px; border-radius: 9px;
        }}
        QComboBox {{ padding: 5px 10px; }}
        QLineEdit {{ padding: 6px 12px; }}
        QLabel#barLabel {{ color: #8c7d68; font-size: 11.5px; padding-right: 2px; }}
        QPushButton#stagePill, QPushButton#roundPill {{
            border-radius: 14px; padding: 4px 14px; color: #7a6c59; font-size: 12px;
            font-family: {T.FONT};
        }}
        QPushButton#stagePill:checked, QPushButton#roundPill:checked {{
            background: #f6dca6; border-color: #e6c584; color: #5a3707; font-weight: 700;
        }}
        QLabel#empty {{
            color: #8a7c68; font-size: 13px; background: #fffdf8;
            border: 1px dashed #d8c8ac; border-radius: 14px; padding: 30px;
        }}
        QScrollArea#bracketScroll {{
            background: #fffdf8; border: 1px solid #e3d9c8; border-radius: 14px;
        }}

        QFrame#feedPage {{ background: transparent; }}
        QFrame#segControl {{
            background: #fffdf8; border: 1px solid #e0d5c2; border-radius: 10px;
        }}
        QPushButton#segBtn {{
            background: transparent; border: none; border-radius: 7px;
            padding: 6px 16px; color: #6f6252; font-size: 12.5px; font-family: {T.FONT};
        }}
        QPushButton#segBtn:hover {{ color: {T.GOLD_INK}; }}
        QPushButton#segBtn:checked {{ background: #f6dca6; color: #5a3707; font-weight: 700; }}
        QPushButton#feedRefresh {{
            background: {T.GOLD}; border: 1px solid {T.GOLD}; border-radius: 8px;
            color: #ffffff; font-weight: 600; padding: 6px 16px; font-size: 12.5px;
            font-family: {T.FONT};
        }}
        QPushButton#feedRefresh:hover {{ background: #f0a52c; border-color: #f0a52c; }}
        QPushButton#feedRefresh:disabled {{ background: #e7d7b8; border-color: #e7d7b8; color: #fffaf0; }}
        QLabel#feedCount {{ color: #8c7d68; font-size: 12px; }}

        QFrame#feedShell {{
            background: #fffdf8; border: 1px solid #e3d9c8; border-radius: 14px;
        }}
        QListWidget#feedList {{
            background: transparent; border: none; outline: none;
            padding: 8px 6px; font-family: {T.FONT};
        }}
        QListWidget#feedList::item {{
            border: none; background: transparent; margin: 3px 2px;
        }}
        QListWidget#feedList::item:selected {{ background: transparent; }}
        QFrame#feedCard {{
            background: transparent; border: 1px solid transparent; border-radius: 10px;
        }}
        QFrame#feedCard[active="true"] {{
            background: #fbf0dc; border: 1px solid #e7cb94;
        }}
        QLabel#feedCardDate {{ color: #9b6b1e; font-size: 11.5px; font-weight: 700; }}
        QLabel#feedCardTitle {{ color: {T.INK}; font-size: 13px; font-weight: 700; }}
        QLabel#feedCardDesc {{ color: #80725f; font-size: 11.5px; }}
        QLabel#feedCardTag {{
            color: #7a5a25; background: #f1e7d4; border-radius: 6px;
            padding: 2px 7px; font-size: 10.5px;
        }}
        QFrame#feedDivider {{ background: #eee4d2; border: none; }}
        QFrame#detailPane {{ background: transparent; }}
        QLabel#detailTitle {{ color: {T.INK}; font-size: 18px; font-weight: 700; }}
        QLabel#detailMeta {{ color: #8c7d68; font-size: 11.5px; }}
        QTextBrowser#articleView {{
            background: #fffdf8; border: none;
            border-top: 1px solid #eee4d2;
            padding: 16px 20px 12px 20px;
            color: #3c3327; font-family: {T.FONT}; font-size: 13px;
            selection-background-color: #ffe2a8; selection-color: {T.INK};
        }}
        QPushButton#openOfficial {{
            background: #fffaf0; border: 1px solid #e7cb94; border-radius: 8px;
            color: {T.GOLD_INK}; padding: 6px 14px; font-size: 12px; font-weight: 600;
            font-family: {T.FONT};
        }}
        QPushButton#openOfficial:hover {{ background: #fdf0d4; border-color: {T.GOLD}; }}
        QLabel#detailHint {{ color: #9a8c78; font-size: 11px; }}
        QLabel#feedEmpty {{
            color: #8c7d68; font-size: 13px; padding: 30px 20px;
        }}
    '''


def _date_label(date_text):
    date = str(date_text or '')[:10]
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', date)
    if not m:
        return date_text or '日期待定'
    return f'{m.group(1)}年{int(m.group(2))}月{int(m.group(3))}日'


def _short_desc(text, max_len=36):
    text = str(text or '').strip()
    if len(text) <= max_len:
        return text
    cut = text[:max_len]
    idx = max(cut.rfind(ch) for ch in '，。；！？')
    if idx >= max_len // 2:
        return cut[:idx + 1] + '…'
    return cut + '…'


def _article_html(data, item):
    """把解析出的段落渲染成阅读版 HTML；QTextBrowser 仅支持基础标签与内联样式。"""
    blocks = data.get('blocks') or []
    parts = []
    for b in blocks:
        text = _html.escape(str(b.get('text') or ''))
        if not text:
            continue
        kind = b.get('type') or 'p'
        if kind in ('h1', 'h2'):
            parts.append(
                '<p style="margin:18px 0 8px 0; font-size:15px; font-weight:700; '
                'color:#7a4c05;">' + text + '</p>')
        elif kind in ('h3', 'h4'):
            parts.append(
                '<p style="margin:14px 0 6px 0; font-size:13.5px; font-weight:700; '
                'color:#2a231b;">' + text + '</p>')
        elif kind == 'li':
            parts.append(
                '<p style="margin:0 0 7px 0; font-size:13px; color:#3c3327;">'
                '&nbsp;&nbsp;•&nbsp; ' + text + '</p>')
        else:
            parts.append(
                '<p style="margin:0 0 10px 0; font-size:13px; color:#3c3327; '
                'line-height:175%;">' + text.replace('\n', '<br />') + '</p>')
    if not parts:
        desc = str(item.get('desc') or '').strip()
        if desc:
            parts.append(
                '<p style="margin:0 0 12px 0; font-size:13px; color:#3c3327; '
                'line-height:175%;">' + _html.escape(desc) + '</p>')
    if not data.get('has_body'):
        parts.append(
            '<p style="margin:16px 0 0 0; padding:10px 12px; font-size:12px; '
            'color:#7a5a25; background:#fdf3e0;">该条目是官方活动专题页，'
            '上方为官方摘要。完整活动时间、规则与奖励请点右下角「打开官方原文」。</p>')
    body = ''.join(parts) or (
        '<p style="font-size:13px; color:#8c7d68;">官方页面暂未提供正文内容，'
        '请点右下角「打开官方原文」查看。</p>')
    return ('<html><body style="font-family:\'Microsoft YaHei UI\'; color:#3c3327; '
            'margin:0;">' + body + '</body></html>')


class _FeedCard(QFrame):
    def __init__(self, item, parent=None):
        super().__init__(parent)
        self.setObjectName('feedCard')
        self.setProperty('active', False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)

        top = QHBoxLayout()
        top.setSpacing(8)
        date_lbl = QLabel(_date_label(item.get('date')))
        date_lbl.setObjectName('feedCardDate')
        top.addWidget(date_lbl)
        top.addStretch(1)
        tag_text = item.get('channel') or ''
        if tag_text:
            tag = QLabel(tag_text)
            tag.setObjectName('feedCardTag')
            tag.setAlignment(Qt.AlignCenter)
            top.addWidget(tag)
        lay.addLayout(top)

        title = QLabel(str(item.get('title') or ''))
        title.setObjectName('feedCardTitle')
        title.setWordWrap(True)
        title.setMaximumHeight(44)
        title.setToolTip(str(item.get('title') or ''))
        lay.addWidget(title)

        desc_text = str(item.get('desc') or '').strip()
        if desc_text:
            short_desc = _short_desc(desc_text)
            desc = QLabel(short_desc)
            desc.setObjectName('feedCardDesc')
            desc.setWordWrap(True)
            desc.setFixedHeight(36)
            desc.setToolTip(desc_text)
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


class NewsFeedPage(QWidget):
    """更新公告 / 活动专题双栏页。channel 为 'update' 或 'activity'。"""

    def __init__(self, center, channel, parent=None):
        super().__init__(parent)
        self.center = center
        self.channel = channel
        self._server = 'time'
        self._data = {}
        self._items = []
        self._cards = []
        self._loading = set()
        self._current_item = None
        self.setObjectName('feedPage')

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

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
        self.edit_search.setPlaceholderText(
            '搜索公告或活动标题' if channel == 'update' else '搜索活动标题或摘要')
        self.edit_search.setClearButtonEnabled(True)
        self.edit_search.setMinimumWidth(200)
        bar.addWidget(self.edit_search, 1)

        self.lbl_count = QLabel('')
        self.lbl_count.setObjectName('feedCount')
        bar.addWidget(self.lbl_count)

        self.btn_refresh = QPushButton('刷新')
        self.btn_refresh.setObjectName('feedRefresh')
        bar.addWidget(self.btn_refresh)
        root.addWidget(toolbar)

        shell = QFrame()
        shell.setObjectName('feedShell')
        shell_lay = QHBoxLayout(shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)

        self.list = QListWidget()
        self.list.setObjectName('feedList')
        self.list.setFixedWidth(386)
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
        head = QWidget()
        head_lay = QVBoxLayout(head)
        head_lay.setContentsMargins(20, 16, 20, 12)
        head_lay.setSpacing(5)
        self.lbl_title = QLabel('选择左侧条目查看内容')
        self.lbl_title.setObjectName('detailTitle')
        self.lbl_title.setWordWrap(True)
        self.lbl_meta = QLabel('')
        self.lbl_meta.setObjectName('detailMeta')
        head_lay.addWidget(self.lbl_title)
        head_lay.addWidget(self.lbl_meta)
        detail_lay.addWidget(head)

        self.browser = QTextBrowser()
        self.browser.setObjectName('articleView')
        self.browser.setOpenExternalLinks(False)
        self.browser.setFrameShape(QFrame.NoFrame)
        self.browser.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        detail_lay.addWidget(self.browser, 1)

        foot = QWidget()
        foot_lay = QHBoxLayout(foot)
        foot_lay.setContentsMargins(20, 8, 16, 12)
        foot_lay.setSpacing(10)
        self.lbl_hint = QLabel('内容来自梦幻西游电脑版官网公开栏目')
        self.lbl_hint.setObjectName('detailHint')
        foot_lay.addWidget(self.lbl_hint, 1)
        self.btn_open = QPushButton('打开官方原文')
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
        self.list.currentRowChanged.connect(self._on_row_changed)
        self.btn_open.clicked.connect(self._open_official)
        self.lbl_title.setText('正在读取官方内容…')
        self.browser.setHtml(self._state_html('正在读取官方内容，请稍候…'))

    # ------------------------------------------------------------- 数据入口
    def feed_key(self):
        return f'{self._server}_{self.channel}'

    def activate(self):
        key = self.feed_key()
        data = self._data.get(key) or self.center.feed_cache.get(key)
        if data is not None:
            self.render_feed(key, data)
        else:
            self.center.ensure_feed(key)

    def ensure_if_needed(self):
        key = self.feed_key()
        if key not in self._data:
            self.center.ensure_feed(key)

    def _change_server(self, server):
        if server == self._server:
            return
        self._server = server
        self._current_item = None
        self._show_loading('正在读取官方内容…')
        self.ensure_if_needed()

    def _refresh(self):
        self._current_item = None
        self._show_loading('正在刷新官方内容…')
        self.center.ensure_feed(self.feed_key(), force=True)

    def _show_loading(self, text='正在读取官方内容，请稍候…'):
        self._items = []
        self._cards = []
        self.list.clear()
        self.lbl_count.setText('')
        self.lbl_title.setText('正在读取官方内容…')
        self.lbl_meta.setText('')
        self.lbl_hint.setText('内容来自梦幻西游电脑版官网公开栏目')
        self.btn_open.setEnabled(False)
        self.browser.setHtml(self._state_html(text))
        self._set_list_message(text)

    def _state_html(self, text):
        return (
            '<html><body style="font-family:\'Microsoft YaHei UI\'; margin:0; '
            'color:#8c7d68; font-size:13px;"><p style="line-height:170%;">'
            + _html.escape(text) + '</p></body></html>')

    def _set_list_message(self, text):
        self.empty_lbl.setText(text)
        self.empty_lbl.show()
        self.empty_lbl.raise_()
        self.empty_lbl.setGeometry(12, 18, self.list.width() - 24, 72)

    def _hide_list_message(self):
        self.empty_lbl.hide()

    # ------------------------------------------------------------- 列表渲染
    def render_feed(self, key, data):
        if key != self.feed_key():
            return
        self._data[key] = data
        self._loading.discard(key)
        self.btn_refresh.setEnabled(True)
        self._items = list(data.get('items') or [])
        self._apply_filter()
        self.lbl_hint.setText(
            '共取到 %d 条官方内容 · 点击左侧条目在右侧阅读' % len(self._items))

    def _filtered(self):
        kw = self.edit_search.text().strip().lower()
        if not kw:
            return self._items
        out = []
        for it in self._items:
            hay = ' '.join(str(it.get(k) or '') for k in ('title', 'desc', 'channel')).lower()
            if kw in hay:
                out.append(it)
        return out

    def _apply_filter(self):
        items = self._filtered()
        self.list.blockSignals(True)
        self.list.clear()
        self._cards = []
        for it in items:
            li = QListWidgetItem()
            li.setSizeHint(QSize(360, 122))
            self.list.addItem(li)
            card = _FeedCard(it)
            self.list.setItemWidget(li, card)
            self._cards.append(card)
        self.list.blockSignals(False)
        total = len(self._items)
        if self.edit_search.text().strip():
            self.lbl_count.setText(f'{len(items)} / {total} 条')
        else:
            self.lbl_count.setText(f'{total} 条')
        if not items:
            self._current_item = None
            msg = '没有匹配的内容，试试清空搜索词。' if total else '官方栏目暂时没有可显示的内容。'
            self._set_list_message(msg)
            self.lbl_title.setText('暂无内容')
            self.lbl_meta.setText('')
            self.btn_open.setEnabled(False)
            self.browser.setHtml(self._state_html('可以点右上角「刷新」重新读取官网。'))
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
        self._select_item(items[row])

    def _select_item(self, item):
        self._current_item = item
        self.lbl_title.setText(str(item.get('title') or '官方内容'))
        date_text = _date_label(item.get('date'))
        channel = item.get('channel') or ('更新公告' if self.channel == 'update' else '活动专题')
        self.lbl_meta.setText(f'{date_text} · {channel} · 来源：梦幻西游电脑版官网')
        self.btn_open.setEnabled(bool(item.get('url')))
        self.lbl_hint.setText('正在读取官方正文…')
        url = str(item.get('url') or '')
        cached = self.center.article_cache.get(url)
        if cached is not None:
            self.on_article(url, cached)
        else:
            self.browser.setHtml(self._state_html('正在加载官方内容…'))
            self.center.ensure_article(url, item.get('title') or '', item.get('desc') or '')

    def on_article(self, url, data):
        if not self._current_item or url != self._current_item.get('url'):
            return
        item = self._current_item
        self.lbl_title.setText(str(data.get('title') or item.get('title') or '官方内容'))
        self.browser.setHtml(_article_html(data, item))
        self.browser.verticalScrollBar().setValue(0)
        if data.get('has_body'):
            self.lbl_hint.setText('内容摘录自官方公告 · 以游戏内实际更新为准')
        else:
            self.lbl_hint.setText('展示官方专题摘要 · 完整活动规则请打开官方原文')

    def on_article_failed(self, url, message):
        if not self._current_item or url != self._current_item.get('url'):
            return
        item = self._current_item
        desc = str(item.get('desc') or '').strip()
        tip = '正文读取失败：' + (message or '网络错误') + '。可点右下角「打开官方原文」查看。'
        body = _html.escape(desc) if desc else '暂时没有正文内容。'
        self.browser.setHtml(
            '<html><body style="font-family:\'Microsoft YaHei UI\'; margin:0;">'
            '<p style="font-size:13px; color:#3c3327; line-height:175%;">' + body + '</p>'
            '<p style="margin-top:14px; font-size:12px; color:#9b6b1e;">' + _html.escape(tip) + '</p>'
            '</body></html>')
        self.lbl_hint.setText('正文读取失败 · 可打开官方原文')

    def on_feed_failed(self, key, message):
        if key != self.feed_key():
            return
        self._loading.discard(key)
        self.btn_refresh.setEnabled(True)
        self._items = []
        self.list.clear()
        self._cards = []
        self.lbl_count.setText('')
        self._set_list_message('暂时连不上梦幻西游官网，点右上角「刷新」重试。')
        self.lbl_title.setText('读取失败')
        self.lbl_meta.setText('')
        self.btn_open.setEnabled(False)
        self.lbl_hint.setText('读取失败 · ' + (message or '网络错误'))
        self.browser.setHtml(self._state_html('暂时连不上官网，请检查网络后点「刷新」。'))

    def _open_official(self):
        url = str((self._current_item or {}).get('url') or '')
        if url:
            QDesktopServices.openUrl(QUrl(url))