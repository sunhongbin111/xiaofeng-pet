# -*- coding: utf-8 -*-
"""梦幻赛程窗口：按服务器、日期、区服动态查武神坛对阵与赛果，支持对阵图和列表。"""
import datetime as _dt
import re
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
import ui_theme as T
import window_pin
import mhxy_match_api as api
import mhxy_news_ui as news_ui
import mhxy_balance_ui as balance_ui
import mhxy_balance_api as balance_api


KNOCKOUT_GROUPS = ('决赛', '淘汰赛')
FONT_FAMILY = 'Microsoft YaHei UI'


# --------------------------------------------------------------------- 数据整理
def stage_group(server, match):
    """把同一阶段的比赛归到一页：常规畅玩服全部归「淘汰赛」（封印蚩尤作为附加卡）。"""
    stage = str(match.get('stage') or '')
    if server == 'cw' and not stage.startswith(('入围', '线下')):
        return '淘汰赛'
    text = stage or match.get('round_text') or ''
    text = re.sub(r'第?\d+场$', '', text).strip()
    if '晋级' in text:
        return '晋级赛'
    if '积分' in text:
        return '积分赛'
    if '决' in text and '线下' not in text:
        return '决赛'
    return text or '赛程'


def _stage_sort_key(title):
    order = {'入围赛': -1, '晋级赛': 0, '积分赛': 1, '循环赛': 1.5, '决赛': 2, '淘汰赛': 2, '线下决赛': 2.5, '封印蚩尤': 3}
    return (order.get(title, 2), title)


def group_by_stage(server, matches):
    groups = {}
    for m in matches or []:
        title = stage_group(server, m)
        groups.setdefault(title, []).append(m)
    return sorted(groups.items(), key=lambda kv: _stage_sort_key(kv[0]))


def group_by_round(matches):
    by = {}
    for m in matches or []:
        r = int(m.get('round') or 0)
        by.setdefault(r, []).append(m)
    out = []
    for r in sorted(by):
        ms = by[r]
        ms.sort(key=lambda x: (x.get('sort') or '', x.get('round_text') or ''))
        label = ms[0].get('round_text') or (f'第{r}场' if r else '对阵')
        out.append((r, label, ms))
    return out


def _col_title(count, round_no):
    if count == 1:
        return '总决赛'
    if count == 2:
        return '半决赛'
    if count >= 4:
        return f'{count * 2}进{count}'
    return f'第{round_no}轮'


def _date_subtitle(matches):
    dates = sorted({str(m.get('date') or '')[:10] for m in matches if m.get('date')})
    if not dates:
        return '时间待定'
    if len(dates) == 1:
        day = api.format_day(dates[0])
    else:
        day = f'{api.format_day(dates[0])} - {api.format_day(dates[-1])}'
    times = sorted({str(m.get('time') or '') for m in matches if m.get('time')})
    if len(times) == 1:
        day += ' · ' + times[0]
    return day


def build_bracket_tree(server, matches):
    """整理淘汰赛对阵树：返回 (columns, specials)。
    columns: [(标题, 日期副标题, [比赛])]；specials: [(标题, 比赛)]。
    """
    rounds = group_by_round(matches)
    if not rounds:
        return [], []
    columns = []
    specials = []
    if server == 'cw':
        main_rounds = [item for item in rounds if item[0] <= 4]
        for r, label, ms in main_rounds:
            columns.append([r, label, ms])
        extra_rounds = [item for item in rounds if item[0] >= 5]
        extra_matches = [m for _, _, ms in extra_rounds for m in ms]
    else:
        max_round = rounds[-1][0]
        for r, label, ms in rounds:
            columns.append([r, label, list(ms)])
        extra_matches = []
    # 最后一轮可能同时有「总决赛 + 季军赛」，拆出一个冠军对阵
    if columns:
        last = columns[-1]
        ms = last[2]
        finals = []
        thirds = []
        if len(ms) > 1:
            explicit_final = [m for m in ms if '总决赛' in str(m.get('stage') or '')]
            explicit_third = [m for m in ms if '季军赛' in str(m.get('stage') or '')]
            if explicit_final:
                finals = explicit_final[:1]
                thirds = [m for m in ms if m not in finals]
            elif explicit_third:
                thirds = explicit_third
                finals = [m for m in ms if m not in thirds][:1]
                if not finals:
                    finals = [ms[0]]
            else:
                finals = [ms[-1]]
                thirds = ms[:-1]
        else:
            finals = ms[:1]
        last[2] = finals
        for m in thirds:
            specials.append(('季军赛', m))
    for m in extra_matches:
        label = '封印蚩尤' if '蚩尤' in str(m.get('stage') or '') + str(m.get('round_text') or '') else (m.get('stage') or '附加赛')
        specials.append((label, m))
    out_cols = []
    for idx, (r, label, ms) in enumerate(columns):
        if not ms:
            continue
        title = _col_title(len(ms), r)
        # 畅玩服本身带更精确的阶段名，优先用
        if server == 'cw' and ms[0].get('stage'):
            st = str(ms[0].get('stage') or '')
            if idx == len(columns) - 1 and len(ms) == 1:
                title = '总决赛'
            elif '半决赛' in st:
                title = '半决赛'
            elif '8进4' in st:
                title = '8进4'
            elif '16进8' in st:
                title = '16进8'
            elif '总决赛' in st:
                title = '总决赛'
        out_cols.append((title, _date_subtitle(ms), ms))
    return out_cols, specials


# --------------------------------------------------------------------- 绘制画布
class BracketCanvas(QWidget):
    CARD_W = 190
    CARD_H = 60
    GAP_X = 52
    GAP_Y = 18
    MARGIN = 22
    HEADER_H = 66

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = ''
        self.columns = []
        self.specials = []
        self.round_title = ''
        self.round_sub = ''
        self.round_matches = []
        self.keyword = ''
        self._tree_pos = []
        self._tree_size = (600, 400)
        self.setMouseTracking(True)

    # ------------------------------------------------------------- 数据入口
    def set_tree(self, columns, specials, keyword=''):
        self.mode = 'tree'
        self.columns = columns or []
        self.specials = specials or []
        self.keyword = keyword or ''
        self.round_matches = []
        self._layout_tree()
        self.setMinimumSize(self._tree_size[0], self._tree_size[1])
        self.updateGeometry()
        self.update()

    def set_round(self, title, subtitle, matches, keyword=''):
        self.mode = 'round'
        self.round_title = title
        self.round_sub = subtitle
        self.round_matches = matches or []
        self.keyword = keyword or ''
        self.setMinimumWidth(0)
        self._resize_round()
        self.updateGeometry()
        self.update()

    def clear_board(self):
        self.mode = ''
        self.columns = []
        self.specials = []
        self.round_matches = []
        self.update()

    def sizeHint(self):
        if self.mode == 'tree':
            return QSize(*self._tree_size)
        if self.mode == 'round':
            return QSize(720, self._round_height(max(700, self.width())))
        return QSize(600, 300)

    def minimumSizeHint(self):
        if self.mode == 'tree':
            return QSize(*self._tree_size)
        if self.mode == 'round':
            return QSize(420, self._round_height(max(420, self.width())))
        return QSize(400, 200)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.mode == 'round':
            self._resize_round()

    # ------------------------------------------------------------- 布局计算
    def _layout_tree(self):
        card_w, card_h = self.CARD_W, self.CARD_H
        gap_x, gap_y, margin, top = self.GAP_X, self.GAP_Y, self.MARGIN, self.HEADER_H
        pos = []
        prev_ys = []
        max_width = 0
        for ci, (title, sub, ms) in enumerate(self.columns):
            x = margin + ci * (card_w + gap_x)
            ys = []
            if ci == 0:
                ys = [top + i * (card_h + gap_y) for i in range(len(ms))]
            else:
                for i, _m in enumerate(ms):
                    a = prev_ys[2 * i] if 2 * i < len(prev_ys) else (prev_ys[-1] if prev_ys else top)
                    b = prev_ys[2 * i + 1] if 2 * i + 1 < len(prev_ys) else a
                    center = (a + b) / 2.0 + card_h / 2.0
                    ys.append(center - card_h / 2.0)
            pos.append(ys)
            prev_ys = ys
            max_width = max(max_width, x + card_w + margin)
        max_bottom = top
        for ys in pos:
            for y in ys:
                max_bottom = max(max_bottom, y + card_h)
        special_w = 0
        special_bottom = max_bottom
        if self.specials:
            special_top = max_bottom + 40
            sw, gap = 250, 18
            avail = max(max_width, margin + 2 * sw + gap + margin)
            per_row = max(1, int((avail - 2 * margin + gap) // (sw + gap)))
            rows = (len(self.specials) + per_row - 1) // per_row
            # 每张附加对阵卡上方保留一行合并标题（附加对阵 · 季军赛 / 封印蚩尤）
            special_bottom = special_top + rows * (card_h + 24 + 10)
            special_w = margin + min(per_row, len(self.specials)) * sw + max(0, min(per_row, len(self.specials)) - 1) * gap + margin
        width = max(640, max_width, special_w)
        height = max(360, special_bottom + 16)
        self._tree_pos = pos
        self._tree_size = (width, height)

    def _round_columns(self, width):
        return 2 if width >= 720 else 1

    def _round_height(self, width):
        cols = self._round_columns(width)
        rows = (len(self.round_matches) + cols - 1) // cols if self.round_matches else 0
        return 64 + rows * 64 + 22

    def _resize_round(self):
        w = max(420, self.width())
        self.setMinimumWidth(0)
        self.setMinimumHeight(self._round_height(w))

    # ------------------------------------------------------------- 命中判断
    def _is_hit(self, m):
        kw = (self.keyword or '').strip().lower()
        if not kw:
            return False
        hay = ' '.join(str(m.get(k) or '') for k in ('team1', 'team2', 'stage', 'round_text')).lower()
        return kw in hay

    # ------------------------------------------------------------- 绘制主入口
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        if self.mode == 'tree':
            self._paint_tree(p)
        elif self.mode == 'round':
            self._paint_round(p)
        p.end()

    # ------------------------------------------------------------- 树状淘汰赛
    def _paint_tree(self, p):
        card_w, card_h = self.CARD_W, self.CARD_H
        gap_x, margin, top = self.GAP_X, self.MARGIN, self.HEADER_H
        # 先铺一层很淡的纵向分区，让 16进8 / 8进4 / 半决赛 / 总决赛 的列一眼可辨
        max_card_bottom = max((ys[-1] + card_h for ys in self._tree_pos if ys), default=top + card_h)
        p.setPen(Qt.NoPen)
        for ci in range(len(self.columns)):
            lane_x = margin + ci * (card_w + gap_x) - 7
            if ci % 2 == 0:
                p.setBrush(QColor(244, 236, 222, 100))
            else:
                p.setBrush(QColor(247, 241, 231, 70))
            p.drawRoundedRect(QRectF(lane_x, 4, card_w + 14, max_card_bottom + 18), 16, 16)
        # 再画连线（在卡片下面），用平滑曲线连接每一场晋级路线
        for ci in range(1, len(self._tree_pos)):
            prev_ys = self._tree_pos[ci - 1]
            ys = self._tree_pos[ci]
            prev_x = margin + (ci - 1) * (card_w + gap_x)
            next_x = margin + ci * (card_w + gap_x)
            for i, y in enumerate(ys):
                src = [j for j in (2 * i, 2 * i + 1) if j < len(prev_ys)]
                if not src:
                    src = [len(prev_ys) - 1]
                next_cy = y + card_h / 2.0
                hit = False
                if ci - 1 < len(self.columns):
                    prev_ms = self.columns[ci - 1][2]
                    for j in src:
                        if j < len(prev_ms) and self._is_hit(prev_ms[j]):
                            hit = True
                color = QColor(T.GOLD if hit else '#d6c4a4')
                pen = QPen(color, 2.2 if hit else 1.7)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                for j in src:
                    src_cy = prev_ys[j] + card_h / 2.0
                    path = QPainterPath()
                    path.moveTo(prev_x + card_w, src_cy)
                    path.cubicTo(prev_x + card_w + gap_x * 0.52, src_cy,
                                 next_x - gap_x * 0.52, next_cy,
                                 next_x, next_cy)
                    p.drawPath(path)
        # 列标题 + 卡片
        for ci, (title, sub, ms) in enumerate(self.columns):
            x = margin + ci * (card_w + gap_x)
            self._draw_col_header(p, x, card_w, title, sub)
            ys = self._tree_pos[ci] if ci < len(self._tree_pos) else []
            for i, m in enumerate(ms):
                if i < len(ys):
                    self._draw_tree_card(p, x, ys[i], card_w, card_h, m)
        # 附加对阵（季军赛 / 封印蚩尤）
        if self.specials:
            max_bottom = max((ys[-1] + card_h for ys in self._tree_pos if ys), default=top)
            sec_y = max_bottom + 40
            sw, gap = 250, 18
            avail = self.width() - 2 * margin
            per_row = max(1, int((avail + gap) // (sw + gap)))
            for i, (label, m) in enumerate(self.specials):
                row = i // per_row
                col = i % per_row
                sx = margin + col * (sw + gap)
                hdr_y = sec_y + row * (card_h + 24 + 10)
                header = label if '附加对阵' in str(label) else f'附加对阵 · {label}'
                self._draw_special_header(p, sx, hdr_y, sw, header)
                self._draw_tree_card(p, sx, hdr_y + 24, sw, card_h, m, compact=False)

    def _draw_special_header(self, p, x, y, w, text):
        """附加对阵的小标题：把「附加对阵」和「季军赛 / 封印蚩尤」合并到一行。"""
        f = QFont(FONT_FAMILY)
        f.setPixelSize(11)
        f.setBold(True)
        fm = QFontMetrics(f)
        chip_w = min(w, max(96, fm.horizontalAdvance(text) + 24))
        chip = QRectF(x, y, chip_w, 20)
        p.setPen(QPen(QColor('#e8ca90'), 1))
        p.setBrush(QColor('#f7e8cb'))
        p.drawRoundedRect(chip, 10, 10)
        p.setFont(f)
        p.setPen(QColor(T.GOLD_INK))
        p.drawText(chip, Qt.AlignCenter, text)

    def _draw_col_header(self, p, x, w, title, sub):
        f = QFont(FONT_FAMILY)
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetrics(f)
        chip_w = min(w, max(60, fm.horizontalAdvance(title) + 26))
        chip = QRectF(x + (w - chip_w) / 2.0, 11, chip_w, 25)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(92, 74, 40, 12))
        p.drawRoundedRect(chip.translated(0, 2), 12, 12)
        p.setPen(QPen(QColor('#e7d2aa'), 1))
        p.setBrush(QColor('#fffefb'))
        p.drawRoundedRect(chip, 12, 12)
        p.setPen(QColor(T.GOLD_INK))
        p.drawText(chip, Qt.AlignCenter, title)
        sf = QFont(FONT_FAMILY)
        sf.setPixelSize(10)
        p.setFont(sf)
        p.setPen(QColor('#8f806b'))
        p.drawText(QRectF(x, 40, w, 16), Qt.AlignCenter, sub)

    def _team_text(self, m, team, other_label='待定'):
        text = str(team or '').strip()
        if text:
            return text
        if m.get('result') == '轮空':
            return '轮空'
        return other_label

    def _draw_tree_card(self, p, x, y, w, h, m, compact=False):
        hit = self._is_hit(m)
        winner = str(m.get('winner') or '').strip()
        pending = bool(m.get('pending')) or (not winner and not m.get('finished'))
        t1 = self._team_text(m, m.get('team1'))
        t2 = self._team_text(m, m.get('team2'))
        # 卡片底：两层很轻的投影，白卡在浅暖分区上更有层次
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(92, 74, 40, 9))
        p.drawRoundedRect(QRectF(x, y + 4, w, h), 12, 12)
        p.setBrush(QColor(92, 74, 40, 15))
        p.drawRoundedRect(QRectF(x, y + 2, w, h), 12, 12)
        border = QColor(T.GOLD if hit else ('#e6c88f' if pending else '#e4d8c4'))
        pen = QPen(border, 2.0 if hit else 1.0)
        if pending:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.setBrush(QColor('#fffaf0' if hit else '#fffefb'))
        p.drawRoundedRect(QRectF(x, y, w, h), 12, 12)
        # 队名区域
        pad_x = 12
        row_h = (h - 8) / 2.0
        rows = [
            (t1, bool(winner) and winner == str(m.get('team1') or '')),
            (t2, bool(winner) and winner == str(m.get('team2') or '')),
        ]
        base_font = QFont(FONT_FAMILY)
        base_font.setPixelSize(13)
        bold_font = QFont(base_font)
        bold_font.setBold(True)
        for idx, (name, is_win) in enumerate(rows):
            ry = y + 4 + idx * row_h
            if is_win:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GREEN_SOFT))
                p.drawRoundedRect(QRectF(x + 5, ry + 1, w - 10, row_h - 2), 7, 7)
            elif not winner and not pending and m.get('finished'):
                pass
            font = bold_font if is_win else base_font
            p.setFont(font)
            if is_win:
                color = QColor(T.GREEN)
            elif winner or m.get('finished'):
                color = QColor(T.MUTED)
            else:
                color = QColor(T.INK_SOFT)
            p.setPen(color)
            reserve = 36 if is_win else 6
            text_rect = QRectF(x + pad_x, ry, w - pad_x - reserve, row_h)
            fm = QFontMetrics(font)
            text = fm.elidedText(str(name), Qt.ElideRight, int(text_rect.width()))
            p.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, text)
            if is_win:
                pill = QRectF(x + w - 34, ry + (row_h - 18) / 2.0, 26, 18)
                pf = QFont(FONT_FAMILY)
                pf.setPixelSize(10)
                pf.setBold(True)
                p.setFont(pf)
                p.setPen(QPen(QColor(T.GREEN_LINE), 1))
                p.setBrush(QColor('#ffffff'))
                p.drawRoundedRect(pill, 9, 9)
                p.setPen(QColor(T.GREEN))
                p.drawText(pill, Qt.AlignCenter, '胜')
        # 中间分隔线
        p.setPen(QPen(QColor('#f0e7d6'), 1))
        p.drawLine(QPointF(x + 12, y + h / 2.0), QPointF(x + w - 12, y + h / 2.0))
        # 待开赛角标
        if pending:
            pf = QFont(FONT_FAMILY)
            pf.setPixelSize(9)
            pf.setBold(True)
            pill = QRectF(x + w - 52, y - 8, 46, 16)
            p.setPen(QPen(QColor(T.GOLD_LINE), 1))
            p.setBrush(QColor(T.GOLD_SOFT))
            p.drawRoundedRect(pill, 8, 8)
            p.setFont(pf)
            p.setPen(QColor(T.GOLD_INK))
            p.drawText(pill, Qt.AlignCenter, '待开赛')
        # 特殊结果（例如封印蚩尤玩家胜，赢家不属于两个队名）
        elif winner and winner not in (str(m.get('team1') or ''), str(m.get('team2') or '')):
            pf = QFont(FONT_FAMILY)
            pf.setPixelSize(9)
            pf.setBold(True)
            pill = QRectF(x + w - 56, y - 8, 50, 16)
            p.setPen(QPen(QColor(T.GREEN_LINE), 1))
            p.setBrush(QColor(T.GREEN_SOFT))
            p.drawRoundedRect(pill, 8, 8)
            p.setFont(pf)
            p.setPen(QColor(T.GREEN))
            p.drawText(pill, Qt.AlignCenter, winner + '胜')

    # ------------------------------------------------------------- 轮次卡片网格
    def _paint_round(self, p):
        w = max(420, self.width())
        margin = 20
        cols = self._round_columns(w)
        gap_x, gap_y, card_h = 16, 12, 52
        card_w = (w - 2 * margin - gap_x * (cols - 1)) / float(cols)
        # 标题与右侧日期 / 时间副标题：各自按可用宽度省略，避免窄窗口互相压住
        f = QFont(FONT_FAMILY)
        f.setPixelSize(13)
        f.setBold(True)
        title = self.round_title or '对阵'
        sf = QFont(FONT_FAMILY)
        sf.setPixelSize(11)
        fm_sub = QFontMetrics(sf)
        sub = self.round_sub or ''
        if sub:
            max_sub = max(80, min(int(w * 0.46), 260))
            sub = fm_sub.elidedText(sub, Qt.ElideRight, max_sub)
        sub_w = fm_sub.horizontalAdvance(sub) if sub else 0
        title_w = max(80, w - 2 * margin - sub_w - (20 if sub else 0))
        fm_title = QFontMetrics(f)
        title = fm_title.elidedText(title, Qt.ElideRight, int(title_w))
        p.setFont(f)
        p.setPen(QColor(T.GOLD_INK))
        p.drawText(QRectF(margin, 12, title_w, 24), Qt.AlignLeft | Qt.AlignVCenter, title)
        if sub:
            p.setFont(sf)
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(w - margin - sub_w, 12, sub_w, 24), Qt.AlignRight | Qt.AlignVCenter, sub)
        top = 48
        for i, m in enumerate(self.round_matches):
            row = i // cols
            col = i % cols
            x = margin + col * (card_w + gap_x)
            y = top + row * (card_h + gap_y)
            self._draw_round_card(p, x, y, card_w, card_h, m)

    def _draw_round_card(self, p, x, y, w, h, m):
        hit = self._is_hit(m)
        winner = str(m.get('winner') or '').strip()
        pending = bool(m.get('pending')) or (not winner and not m.get('finished'))
        border = QColor(T.GOLD if hit else ('#e6c88f' if pending else '#e4d8c4'))
        pen = QPen(border, 2.0 if hit else 1.0)
        if pending:
            pen.setStyle(Qt.DashLine)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(92, 74, 40, 13))
        p.drawRoundedRect(QRectF(x, y + 2, w, h), 12, 12)
        p.setPen(pen)
        p.setBrush(QColor('#fffaf0' if hit else '#fffefb'))
        p.drawRoundedRect(QRectF(x, y, w, h), 12, 12)
        t1 = str(m.get('team1') or '').strip() or '待定'
        t2 = str(m.get('team2') or '').strip() or ('轮空' if m.get('result') == '轮空' else '待定')
        base = QFont(FONT_FAMILY)
        base.setPixelSize(13)
        bold = QFont(base)
        bold.setBold(True)
        # 左侧队 / 右侧队（晋级方用小圆点标记，不用文字符号）
        mid_x = x + w / 2.0
        vs_w = 42
        side_w = (w - vs_w) / 2.0 - 14
        w1 = bool(winner) and winner == str(m.get('team1') or '')
        w2 = bool(winner) and winner == str(m.get('team2') or '')
        for name, is_win, is_left in ((t1, w1, True), (t2, w2, False)):
            font = bold if is_win else base
            p.setFont(font)
            if is_win:
                p.setPen(QColor(T.GREEN))
            elif winner:
                p.setPen(QColor(T.MUTED))
            else:
                p.setPen(QColor(T.INK_SOFT))
            fm = QFontMetrics(font)
            label = fm.elidedText(name, Qt.ElideRight, int(side_w - (12 if is_win else 0)))
            if is_left:
                tx = x + 12
                if is_win:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(T.GREEN))
                    p.drawEllipse(QPointF(x + 15, y + h / 2.0), 3.0, 3.0)
                    p.setPen(QColor(T.GREEN))
                    tx = x + 23
                rect = QRectF(tx, y, side_w - (11 if is_win else 0), h)
                p.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, label)
            else:
                if is_win:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(T.GREEN))
                    p.drawEllipse(QPointF(x + w - 15, y + h / 2.0), 3.0, 3.0)
                    p.setPen(QColor(T.GREEN))
                rect = QRectF(mid_x + vs_w / 2.0, y, side_w - (11 if is_win else 0), h)
                p.drawText(rect, Qt.AlignRight | Qt.AlignVCenter, label)
        # 中间 VS / 结果胶囊
        cf = QFont(FONT_FAMILY)
        cf.setPixelSize(10)
        cf.setBold(True)
        p.setFont(cf)
        pill = QRectF(mid_x - 21, y + h / 2.0 - 10, 42, 20)
        if pending:
            p.setPen(QPen(QColor('#eed29c'), 1))
            p.setBrush(QColor(T.GOLD_SOFT))
            p.drawRoundedRect(pill, 10, 10)
            p.setPen(QColor(T.GOLD_INK))
            text = '待开赛'
        elif winner:
            p.setPen(QPen(QColor(T.GREEN_LINE), 1))
            p.setBrush(QColor(T.GREEN_SOFT))
            p.drawRoundedRect(pill, 10, 10)
            p.setPen(QColor(T.GREEN))
            text = '胜'
        else:
            p.setPen(QColor(T.FAINT))
            text = 'VS'
        p.drawText(pill, Qt.AlignCenter, text)


class MatchCenter(QObject):
    loaded = Signal(str, object)
    failed = Signal(str, str)
    feed_loaded = Signal(str, object)
    feed_failed = Signal(str, str)
    article_loaded = Signal(str, object)
    article_failed = Signal(str, str)
    balance_loaded = Signal(str, object)
    balance_failed = Signal(str, str)

    def __init__(self, ctx):
        super().__init__(ctx.pet)
        self.ctx = ctx
        self.cache = {}
        self.pending = set()
        self.feed_cache = {}
        self.feed_pending = set()
        self.article_cache = {}
        self.article_pending = set()
        self.balance_cache = {}
        self.balance_pending = set()
        self.dialog = None
        self.loaded.connect(self._on_loaded)
        self.failed.connect(self._on_failed)
        self.feed_loaded.connect(self._on_feed_loaded)
        self.feed_failed.connect(self._on_feed_failed)
        self.article_loaded.connect(self._on_article_loaded)
        self.article_failed.connect(self._on_article_failed)
        self.balance_loaded.connect(self._on_balance_loaded)
        self.balance_failed.connect(self._on_balance_failed)

    def open(self):
        if self.dialog is None:
            self.dialog = MatchDialog(self)
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()
        self.ensure(self.dialog.server_key())

    def ensure(self, server, force=False):
        if not force and server in self.cache:
            if self.dialog:
                self.dialog.show_data(server, self.cache[server])
            return
        if server in self.pending:
            return
        self.pending.add(server)
        if self.dialog and self.dialog.server_key() == server:
            self.dialog.set_loading()

        def job(skey=server):
            try:
                data = api.fetch(skey)
            except Exception as exc:
                self.failed.emit(skey, str(exc))
            else:
                self.loaded.emit(skey, data)

        threading.Thread(target=job, daemon=True, name='mhxy-match-' + server).start()

    def ensure_feed(self, feed_key, force=False):
        if not force and feed_key in self.feed_cache:
            if self.dialog:
                self.dialog.on_feed_loaded(feed_key, self.feed_cache[feed_key])
            return
        if feed_key in self.feed_pending:
            return
        self.feed_pending.add(feed_key)
        if self.dialog:
            self.dialog.set_feed_loading(feed_key)

        def job(key=feed_key):
            try:
                data = api.fetch_feed(key)
            except Exception as exc:
                self.feed_failed.emit(key, str(exc))
            else:
                self.feed_loaded.emit(key, data)

        threading.Thread(target=job, daemon=True, name='mhxy-feed-' + feed_key).start()

    def ensure_balance(self, server, force=False):
        if not force and server in self.balance_cache:
            if self.dialog:
                self.dialog.on_balance_loaded(server, self.balance_cache[server])
            return
        if server in self.balance_pending:
            return
        self.balance_pending.add(server)
        if self.dialog:
            self.dialog.set_balance_loading(server)

        def job(skey=server):
            try:
                data = balance_api.fetch_balance(skey)
            except Exception as exc:
                self.balance_failed.emit(skey, str(exc))
            else:
                self.balance_loaded.emit(skey, data)

        threading.Thread(target=job, daemon=True, name='mhxy-balance-' + server).start()

    def _on_balance_loaded(self, server, data):
        self.balance_pending.discard(server)
        self.balance_cache[server] = data
        if self.dialog:
            self.dialog.on_balance_loaded(server, data)

    def _on_balance_failed(self, server, message):
        self.balance_pending.discard(server)
        if self.dialog:
            self.dialog.on_balance_failed(server, message)

    def ensure_article(self, url, title='', desc=''):
        url = str(url or '').strip()
        if not url:
            return
        if url in self.article_cache:
            if self.dialog:
                self.dialog.on_article_loaded(url, self.article_cache[url])
            return
        if url in self.article_pending:
            return
        self.article_pending.add(url)

        def job(link=url, fallback_title=title, fallback_desc=desc):
            try:
                data = api.fetch_article(link, fallback_title, fallback_desc)
            except Exception as exc:
                self.article_failed.emit(link, str(exc))
            else:
                self.article_loaded.emit(link, data)

        threading.Thread(target=job, daemon=True, name='mhxy-article').start()

    def _on_loaded(self, server, data):
        self.pending.discard(server)
        self.cache[server] = data
        if self.dialog:
            self.dialog.on_loaded(server, data)

    def _on_failed(self, server, message):
        self.pending.discard(server)
        if self.dialog:
            self.dialog.on_failed(server, message)

    def _on_feed_loaded(self, feed_key, data):
        self.feed_pending.discard(feed_key)
        self.feed_cache[feed_key] = data
        if self.dialog:
            self.dialog.on_feed_loaded(feed_key, data)

    def _on_feed_failed(self, feed_key, message):
        self.feed_pending.discard(feed_key)
        if self.dialog:
            self.dialog.on_feed_failed(feed_key, message)

    def _on_article_loaded(self, url, data):
        self.article_pending.discard(url)
        self.article_cache[url] = data
        if self.dialog:
            self.dialog.on_article_loaded(url, data)

    def _on_article_failed(self, url, message):
        self.article_pending.discard(url)
        if self.dialog:
            self.dialog.on_article_failed(url, message)

    def stop(self):
        if self.dialog:
            self.dialog.close()
            self.dialog = None


# --------------------------------------------------------------------- 主窗口
class MatchDialog(QDialog):
    def __init__(self, center):
        super().__init__(None)
        self.center = center
        self.setWindowTitle('梦幻西游资讯')
        self.resize(1160, 780)
        self.setMinimumSize(900, 600)
        self.setStyleSheet(T.dialog_qss(console=False) + f'''
            QFrame#hero {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #fff7e6, stop:0.55 #fffdf8, stop:1 #f9ecd3);
                border: 1px solid {T.GOLD_LINE}; border-radius: 14px;
            }}
            QLabel#heroTitle {{ color: {T.INK}; font-size: 20px; font-weight: 700; }}
            QLabel#heroSub {{ color: {T.MUTED}; font-size: 12px; }}
            QLabel#summary {{
                background: #fdf0d4; color: {T.GOLD_INK}; border: 1px solid {T.GOLD_LINE};
                border-radius: 10px; padding: 8px 12px; font-size: 12.5px;
            }}
            QLabel#status {{ color: {T.FAINT}; font-size: 11.5px; }}
            QLabel#empty {{
                color: {T.MUTED}; font-size: 13px; background: {T.SURFACE};
                border: 1px dashed {T.LINE_STRONG}; border-radius: 12px; padding: 28px;
            }}
            QComboBox {{
                background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 8px;
                padding: 6px 10px; font-size: 12.5px; color: {T.INK}; min-height: 20px;
                font-family: {T.FONT};
            }}
            QComboBox:hover, QComboBox:focus {{ border-color: {T.GOLD_LINE}; }}
            QComboBox::drop-down {{ border: none; width: 22px; }}
            QComboBox QAbstractItemView {{
                background: {T.SURFACE}; border: 1px solid {T.LINE_STRONG};
                selection-background-color: #fbeed2; selection-color: {T.GOLD_INK};
                outline: none; padding: 4px;
            }}
            QPushButton#refresh {{
                background: {T.GOLD}; border: 1px solid {T.GOLD}; color: white;
                font-weight: 600; padding: 6px 16px;
            }}
            QPushButton#refresh:hover {{ background: #f0a52c; border-color: #f0a52c; }}
            QPushButton#refresh:disabled {{ background: #e8d7b6; border-color: #e8d7b6; color: #fffaf0; }}
            QPushButton#viewToggle {{
                background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 8px;
                padding: 6px 13px; color: {T.INK_SOFT}; font-size: 12.5px;
            }}
            QPushButton#viewToggle:hover {{ border-color: {T.GOLD_LINE}; color: {T.GOLD_INK}; }}
            QPushButton#viewToggle:checked {{
                background: {T.GOLD_SOFT}; border-color: {T.GOLD_LINE};
                color: {T.GOLD_INK}; font-weight: 700;
            }}
            QPushButton#stagePill, QPushButton#roundPill {{
                background: transparent; border: 1px solid transparent; border-radius: 13px;
                padding: 4px 13px; color: {T.MUTED}; font-size: 12px;
            }}
            QPushButton#stagePill:hover, QPushButton#roundPill:hover {{
                background: #fff7e6; color: {T.GOLD_INK};
            }}
            QPushButton#stagePill:checked, QPushButton#roundPill:checked {{
                background: {T.GOLD_SOFT}; border-color: {T.GOLD_LINE};
                color: {T.GOLD_INK}; font-weight: 700;
            }}
            QLabel#barLabel {{ color: {T.MUTED}; font-size: 12px; }}
            QScrollArea#bracketScroll {{
                background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px;
            }}
            QScrollArea#bracketScroll > QWidget > QWidget {{
                background: {T.SURFACE}; border-radius: 12px;
            }}
            QTableWidget {{
                background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px;
                gridline-color: transparent; outline: none; font-size: 12.5px;
                color: {T.INK}; selection-background-color: #fbeed2;
                selection-color: {T.INK};
            }}
            QTableWidget::item {{ padding: 4px 8px; border-bottom: 1px solid #f3ead9; }}
            QHeaderView::section {{
                background: #fbf3e4; color: {T.GOLD_INK}; border: none;
                border-bottom: 1px solid {T.LINE}; padding: 8px 8px;
                font-size: 12px; font-weight: 600; font-family: {T.FONT};
            }}
        ''' + news_ui.extra_qss() + balance_ui.extra_qss())

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        hero = QFrame()
        hero.setObjectName('hero')
        hero_box = QHBoxLayout(hero)
        hero_box.setContentsMargins(20, 15, 18, 15)
        hero_box.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        title = QLabel('梦幻西游资讯')
        title.setObjectName('heroTitle')
        sub = QLabel('武神坛赛程 · 维护更新 · 活动专题 · 战斗改动，官方内容一屏查完')
        sub.setObjectName('heroSub')
        titles.addWidget(title)
        titles.addWidget(sub)
        hero_box.addLayout(titles, 1)
        self.lbl_badge = QLabel('梦幻西游电脑版 · 官方公开数据')
        self.lbl_badge.setObjectName('heroBadge')
        hero_box.addWidget(self.lbl_badge, 0, Qt.AlignVCenter)
        self.btn_pin = window_pin.make_pin_button(self, 'mhxy_match')
        root.addWidget(hero)

        tab_wrap = QFrame()
        tab_wrap.setObjectName('tabWrap')
        tab_lay = QHBoxLayout(tab_wrap)
        tab_lay.setContentsMargins(6, 5, 8, 5)
        tab_lay.setSpacing(4)
        self.tab_buttons = []
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        for idx, text in enumerate(('武神坛赛程', '更新公告', '活动专题', '战斗改动')):
            btn = QPushButton(text)
            btn.setObjectName('hubTab')
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda checked=False, i=idx: self._switch_tab(i))
            self._tab_group.addButton(btn)
            self.tab_buttons.append(btn)
            tab_lay.addWidget(btn)
        tab_lay.addStretch(1)
        tab_lay.addWidget(self.btn_pin)
        root.addWidget(tab_wrap)

        self.page_stack = QStackedWidget()
        self.match_page = QWidget()
        mroot = QVBoxLayout(self.match_page)
        mroot.setContentsMargins(0, 0, 0, 0)
        mroot.setSpacing(10)
        self.page_stack.addWidget(self.match_page)
        root.addWidget(self.page_stack, 1)

        toolbar = QFrame()
        toolbar.setObjectName('matchToolbar')
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(10, 7, 10, 7)
        bar.setSpacing(8)
        self.cmb_server = QComboBox()
        self.cmb_server.addItem('时间服（点卡服）', 'time')
        self.cmb_server.addItem('畅玩服', 'cw')
        self.cmb_server.insertSeparator(self.cmb_server.count())
        self.cmb_server.addItem('时间服 · 2026 明星赛', 'time_star')
        self.cmb_server.addItem('畅玩服 · 2026 全明星赛', 'cw_star')
        self.cmb_server.setMinimumWidth(180)
        bar.addWidget(self.cmb_server)
        self.cmb_date = QComboBox()
        self.cmb_date.setMinimumWidth(140)
        bar.addWidget(self.cmb_date)
        self.edit_search = QLineEdit()
        self.edit_search.setPlaceholderText('搜索区服，例如：紫禁城 / 曲阜孔庙')
        self.edit_search.setClearButtonEnabled(True)
        bar.addWidget(self.edit_search, 1)
        self.btn_view_bracket = QPushButton('对阵图')
        self.btn_view_bracket.setObjectName('viewToggle')
        self.btn_view_bracket.setCheckable(True)
        self.btn_view_bracket.setChecked(True)
        self.btn_view_list = QPushButton('列表')
        self.btn_view_list.setObjectName('viewToggle')
        self.btn_view_list.setCheckable(True)
        self._view_group = QButtonGroup(self)
        self._view_group.setExclusive(True)
        self._view_group.addButton(self.btn_view_bracket)
        self._view_group.addButton(self.btn_view_list)
        view_seg = QFrame()
        view_seg.setObjectName('viewSeg')
        view_lay = QHBoxLayout(view_seg)
        view_lay.setContentsMargins(3, 3, 3, 3)
        view_lay.setSpacing(2)
        view_lay.addWidget(self.btn_view_bracket)
        view_lay.addWidget(self.btn_view_list)
        bar.addWidget(view_seg)
        self.btn_refresh = QPushButton('刷新')
        self.btn_refresh.setObjectName('refresh')
        bar.addWidget(self.btn_refresh)
        mroot.addWidget(toolbar)

        self.lbl_summary = QLabel('正在读取官方赛程…')
        self.lbl_summary.setObjectName('summary')
        self.lbl_summary.setWordWrap(True)
        mroot.addWidget(self.lbl_summary)

        self.stage_bar = QWidget()
        self.stage_bar_layout = QHBoxLayout(self.stage_bar)
        self.stage_bar_layout.setContentsMargins(2, 0, 2, 0)
        self.stage_bar_layout.setSpacing(4)
        mroot.addWidget(self.stage_bar)
        self.round_bar = QWidget()
        self.round_bar_layout = QHBoxLayout(self.round_bar)
        self.round_bar_layout.setContentsMargins(2, 0, 2, 0)
        self.round_bar_layout.setSpacing(4)
        mroot.addWidget(self.round_bar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['日期', '时间', '阶段', '对阵', '赛果'])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setStyleSheet(self.styleSheet() + f'''
            QTableWidget {{ alternate-background-color: #fdf9f0; }}
        ''')
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setSectionResizeMode(4, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 126)
        self.table.setColumnWidth(1, 62)
        self.table.setColumnWidth(2, 142)
        self.table.setColumnWidth(4, 130)
        mroot.addWidget(self.table, 1)

        self.scroll = QScrollArea()
        self.scroll.setObjectName('bracketScroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.canvas = BracketCanvas()
        self.scroll.setWidget(self.canvas)
        mroot.addWidget(self.scroll, 1)

        self.lbl_empty = QLabel('')
        self.lbl_empty.setObjectName('empty')
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        mroot.addWidget(self.lbl_empty, 1)

        foot = QHBoxLayout()
        self.lbl_status = QLabel('数据来源：梦幻西游电脑版官网公开接口')
        self.lbl_status.setObjectName('status')
        foot.addWidget(self.lbl_status, 1)
        mroot.addLayout(foot)

        self.update_page = news_ui.NewsFeedPage(self.center, 'update')
        self.activity_page = news_ui.NewsFeedPage(self.center, 'activity')
        self.balance_page = balance_ui.BalancePage(self.center)
        self.page_stack.addWidget(self.update_page)
        self.page_stack.addWidget(self.activity_page)
        self.page_stack.addWidget(self.balance_page)
        self._current_tab = 0

        self._data = None
        self._server = 'time'
        self._loading = False
        self._view = 'bracket'
        self._stage_groups = []
        self._current_stage = ''
        self._current_round = None
        self._bracket_matches = []
        self._bracket_keyword = ''
        self.table.hide()
        self.scroll.hide()
        self.stage_bar.hide()
        self.round_bar.hide()

        self.cmb_server.currentIndexChanged.connect(self._server_changed)
        self.cmb_date.currentIndexChanged.connect(self._apply_filter)
        self.edit_search.textChanged.connect(self._apply_filter)
        self.btn_refresh.clicked.connect(self._refresh)
        self.btn_view_bracket.clicked.connect(lambda: self._set_view('bracket'))
        self.btn_view_list.clicked.connect(lambda: self._set_view('list'))
        self._set_server_ui('time')

    # ---------------------------------------------------------------- events
    def showEvent(self, event):
        if not getattr(self, '_fit_done', False):
            self._fit_done = True
            scr = self.screen()
            if scr is not None:
                av = scr.availableGeometry()
                w = min(self.width(), max(self.minimumWidth(), av.width() - 32))
                h = min(self.height(), max(self.minimumHeight(), av.height() - 56))
                self.resize(w, h)
                self.move(av.x() + (av.width() - w) // 2,
                          av.y() + max(0, (av.height() - h) // 2 - 12))
        super().showEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'lbl_badge'):
            self.lbl_badge.setVisible(self.width() >= 1050)

    def server_key(self):
        return self.cmb_server.currentData() or 'time'

    # ---------------------------------------------------------------- 页签与资讯
    def _switch_tab(self, index):
        self._current_tab = index
        self.page_stack.setCurrentIndex(index)
        for i, btn in enumerate(self.tab_buttons):
            btn.setChecked(i == index)
        if index == 1:
            self.update_page.ensure_if_needed()
        elif index == 2:
            self.activity_page.ensure_if_needed()
        elif index == 3:
            self.balance_page.activate()

    def set_feed_loading(self, feed_key):
        page = self.update_page if feed_key.endswith('_update') else self.activity_page
        if page.feed_key() == feed_key:
            page.btn_refresh.setEnabled(False)

    def on_feed_loaded(self, feed_key, data):
        page = self.update_page if feed_key.endswith('_update') else self.activity_page
        page.render_feed(feed_key, data)

    def on_feed_failed(self, feed_key, message):
        page = self.update_page if feed_key.endswith('_update') else self.activity_page
        page.on_feed_failed(feed_key, message)

    def on_article_loaded(self, url, data):
        self.update_page.on_article(url, data)
        self.activity_page.on_article(url, data)

    def on_article_failed(self, url, message):
        self.update_page.on_article_failed(url, message)
        self.activity_page.on_article_failed(url, message)

    def set_balance_loading(self, server):
        self.balance_page.set_balance_loading(server)

    def on_balance_loaded(self, server, data):
        if self._current_tab == 3:
            self.balance_page.render_balance(server, data)

    def on_balance_failed(self, server, message):
        if self._current_tab == 3:
            self.balance_page.on_balance_failed(server, message)

    def _set_view(self, mode):
        if mode == self._view:
            return
        self._view = mode
        self.btn_view_bracket.setChecked(mode == 'bracket')
        self.btn_view_list.setChecked(mode == 'list')
        self._apply_filter()

    def _server_changed(self):
        key = self.server_key()
        self._set_server_ui(key)
        data = self.center.cache.get(key)
        if data is not None:
            self.show_data(key, data)
        else:
            self.center.ensure(key)

    def _refresh(self):
        self.center.ensure(self.server_key(), force=True)

    def _set_server_ui(self, key):
        self._server = key
        self._data = None
        self._stage_groups = []
        self._current_stage = ''
        self.table.setRowCount(0)
        self.table.hide()
        self.scroll.hide()
        self.stage_bar.hide()
        self.round_bar.hide()
        self.canvas.clear_board()
        self.cmb_date.blockSignals(True)
        self.cmb_date.clear()
        self.cmb_date.addItem('全部日期', '')
        self.cmb_date.blockSignals(False)
        if key not in self.center.cache:
            self.lbl_summary.setText('正在读取官方赛程…')
            self.lbl_empty.setText('正在从网易官方页面读取赛程，请稍候…')
            self.lbl_empty.show()

    def set_loading(self):
        self._loading = True
        self.btn_refresh.setEnabled(False)
        self.lbl_summary.setText('正在读取官方赛程…')
        if self._data is None:
            self.lbl_empty.setText('正在从网易官方页面读取赛程，请稍候…')
            self.lbl_empty.show()
            self.table.hide()
            self.scroll.hide()
            self.stage_bar.hide()
            self.round_bar.hide()
        self.lbl_status.setText('正在连接官方接口…')

    def on_loaded(self, server, data):
        if server != self.server_key():
            return
        self._loading = False
        self.btn_refresh.setEnabled(True)
        self.show_data(server, data)

    def on_failed(self, server, message):
        if server != self.server_key():
            return
        self._loading = False
        self.btn_refresh.setEnabled(True)
        self.lbl_summary.setText('赛程读取失败：' + (message or '网络错误'))
        if self._data is None:
            self.table.hide()
            self.scroll.hide()
            self.stage_bar.hide()
            self.round_bar.hide()
            self.lbl_empty.setText('暂时连不上梦幻西游官网，请检查网络后点右上角「刷新」。')
            self.lbl_empty.show()
        self.lbl_status.setText('读取失败 · ' + _dt.datetime.now().strftime('%H:%M:%S'))

    # ---------------------------------------------------------------- render
    def show_data(self, server, data):
        self._data = data
        matches = data.get('matches') or []
        dates = sorted({str(m.get('date') or '')[:10] for m in matches if m.get('date')})
        has_pending = any(not str(m.get('date') or '').strip() for m in matches)
        current = self.cmb_date.currentData()
        self.cmb_date.blockSignals(True)
        self.cmb_date.clear()
        self.cmb_date.addItem('全部日期', '')
        if has_pending:
            self.cmb_date.addItem('待定 / 未开赛', '__pending__')
        for day in reversed(dates):
            self.cmb_date.addItem(api.format_day(day), day)
        if current and (current in dates or (current == '__pending__' and has_pending)):
            idx = self.cmb_date.findData(current)
        elif dates:
            idx = self.cmb_date.findData(_default_date(dates))
        else:
            idx = self.cmb_date.findData('__pending__')
        self.cmb_date.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_date.blockSignals(False)
        self._apply_filter()
        note = data.get('note') or ''
        stamp = '已更新 ' + _dt.datetime.now().strftime('%H:%M:%S') + ' · ' + (data.get('title') or '')
        self.lbl_status.setText(stamp + (' · ' + note if note else ''))

    def _clear_bars(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _build_stage_bar(self):
        self._clear_bars(self.stage_bar_layout)
        lbl = QLabel('阶段')
        lbl.setObjectName('barLabel')
        self.stage_bar_layout.addWidget(lbl)
        for title, _ms in self._stage_groups:
            btn = QPushButton(title)
            btn.setObjectName('stagePill')
            btn.setCheckable(True)
            btn.setChecked(title == self._current_stage)
            btn.clicked.connect(lambda checked=False, t=title: self._select_stage(t))
            self.stage_bar_layout.addWidget(btn)
        self.stage_bar_layout.addStretch(1)
        self.stage_bar.show()

    def _round_btn_text(self, label):
        text = str(label or '').replace('晋级赛', '').replace('积分赛', '')
        text = re.sub(r'^入围赛', '', text)
        return text or str(label or '')

    def _build_round_bar(self, rounds):
        self._clear_bars(self.round_bar_layout)
        lbl = QLabel('轮次')
        lbl.setObjectName('barLabel')
        self.round_bar_layout.addWidget(lbl)
        for r, label, _ms in rounds:
            btn = QPushButton(self._round_btn_text(label))
            btn.setObjectName('roundPill')
            btn.setCheckable(True)
            btn.setChecked(r == self._current_round)
            btn.clicked.connect(lambda checked=False, rn=r: self._select_round(rn))
            self.round_bar_layout.addWidget(btn)
        self.round_bar_layout.addStretch(1)
        self.round_bar.show()

    def _select_stage(self, title):
        self._current_stage = title
        for i in range(self.stage_bar_layout.count()):
            w = self.stage_bar_layout.itemAt(i).widget()
            if isinstance(w, QPushButton):
                w.setChecked(w.text() == title)
        self._paint_bracket_stage()

    def _select_round(self, r):
        self._current_round = r
        self._paint_bracket_stage()

    def _apply_filter(self):
        data = self._data
        if not data:
            return
        matches = data.get('matches') or []
        day = self.cmb_date.currentData() or ''
        keyword = self.edit_search.text().strip()
        shown_list = api.filter_matches(matches, day, keyword)
        date_filtered = api.filter_matches(matches, day, '')
        total = len(matches)
        ranks = data.get('ranks') or []
        summary = f"{data.get('title') or '武神坛'} · 共 {total} 场"
        if day == '__pending__':
            summary += ' · 待定 / 未开赛'
        elif day:
            summary += ' · ' + api.format_day(day)
        if keyword:
            summary += f' · 搜索“{keyword}”命中 {len(shown_list)} 场'
        if ranks:
            top3 = '、'.join(f"{r['server']}({r['score']}分)" for r in ranks[:3] if r.get('server'))
            if top3:
                summary += ' · 积分榜前三：' + top3
        self.lbl_summary.setText(summary)

        if self._view == 'bracket':
            self._render_bracket(date_filtered, keyword, shown_list, matches, data, day)
        else:
            self._render_list(shown_list, matches, data, day, keyword)

    def _show_empty(self, text):
        self.table.hide()
        self.scroll.hide()
        self.stage_bar.hide()
        self.round_bar.hide()
        self.lbl_empty.setText(text)
        self.lbl_empty.show()

    def _empty_text(self, matches, day, keyword):
        if keyword and matches:
            return f'没有找到包含「{keyword}」的对阵。\n可以清空搜索框，或切换日期后再看。'
        if day == '__pending__':
            return '当前没有待开赛的对阵。\n官方公布新一届对阵表后，这里会列出还未开打的区。'
        if day and matches:
            return '这一天暂时没有公开对阵。\n可以切到「全部日期」，或者换一个比赛日看看。'
        return '当前没有公开对阵。\n如果是新一届刚开始，官方通常会在比赛前公布对阵。'

    def _render_bracket(self, date_filtered, keyword, shown_list, all_matches, data, day):
        self.table.hide()
        if not date_filtered or (keyword and not shown_list):
            self._show_empty(self._empty_text(all_matches, day, keyword))
            return
        self.lbl_empty.hide()
        groups = group_by_stage(self._server, date_filtered)
        if not groups:
            self._show_empty('当前没有公开对阵。\n如果是新一届刚开始，官方通常会在比赛前公布对阵。')
            return
        self._stage_groups = groups
        titles = [g[0] for g in groups]
        if self._current_stage not in titles:
            # 默认优先看淘汰赛/决赛
            preferred = [t for t in titles if t in KNOCKOUT_GROUPS]
            self._current_stage = preferred[0] if preferred else titles[-1]
        self._bracket_matches = date_filtered
        self._bracket_keyword = keyword
        self._build_stage_bar()
        self._paint_bracket_stage()

    def _paint_bracket_stage(self):
        if not self._stage_groups:
            return
        group = next((g for g in self._stage_groups if g[0] == self._current_stage), self._stage_groups[0])
        matches = group[1]
        keyword = self._bracket_keyword
        if self._current_stage in KNOCKOUT_GROUPS:
            columns, specials = build_bracket_tree(self._server, matches)
            if not columns:
                self._show_empty('官方还没公布淘汰赛对阵。')
                return
            self.round_bar.hide()
            self.canvas.set_tree(columns, specials, keyword)
            self.scroll.show()
            self.scroll.verticalScrollBar().setValue(0)
            self.scroll.horizontalScrollBar().setValue(0)
        else:
            rounds = group_by_round(matches)
            if not rounds:
                self._show_empty('官方还没公布这一阶段的对阵。')
                return
            ids = [r for r, _l, _m in rounds]
            if self._current_round not in ids:
                if self._data and self._data.get('kind') == 'star':
                    self._current_round = ids[0]
                else:
                    self._current_round = ids[-1]
            self._build_round_bar(rounds)
            chosen = next((x for x in rounds if x[0] == self._current_round), rounds[-1])
            r, label, ms = chosen
            self.canvas.set_round(label, _date_subtitle(ms), ms, keyword)
            self.scroll.show()
            self.scroll.verticalScrollBar().setValue(0)
            self.scroll.horizontalScrollBar().setValue(0)
            for i in range(self.round_bar_layout.count()):
                w = self.round_bar_layout.itemAt(i).widget()
                if isinstance(w, QPushButton):
                    w.setChecked(any(x[0] == self._current_round and self._round_btn_text(x[1]) == w.text() for x in rounds))

    def _render_list(self, shown, matches, data, day, keyword):
        self.scroll.hide()
        self.stage_bar.hide()
        self.round_bar.hide()
        if not shown:
            self._show_empty(self._empty_text(matches, day, keyword))
            return
        self.lbl_empty.hide()
        self.table.show()
        self.table.setRowCount(len(shown))
        bold = QFont()
        bold.setBold(True)
        for row, m in enumerate(shown):
            winner = m.get('winner') or ''
            values = [
                api.format_day(m.get('date') or ''),
                m.get('time') or ('待定' if not m.get('date') else ''),
                m.get('round_text') or m.get('stage') or '',
                f"{m.get('team1') or '待定'}  VS  {m.get('team2') or '待定'}",
                m.get('result') or '待定',
            ]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment((Qt.AlignCenter if col in (0, 1, 4) else Qt.AlignVCenter | Qt.AlignLeft))
                if col == 3:
                    item.setToolTip(text)
                    if winner:
                        item.setFont(bold)
                if col == 4:
                    if winner:
                        item.setForeground(QColor(T.GREEN))
                        item.setFont(bold)
                    elif m.get('pending'):
                        item.setForeground(QColor(T.GOLD_INK))
                        item.setFont(bold)
                    else:
                        item.setForeground(QColor(T.MUTED))
                elif col in (0, 1):
                    item.setForeground(QColor(T.INK_SOFT))
                else:
                    item.setForeground(QColor(T.INK))
                self.table.setItem(row, col, item)
            self.table.setRowHeight(row, 36)


def _default_date(dates):
    if not dates:
        return ''
    today = _dt.date.today().isoformat()
    if today in dates:
        return today
    future = [d for d in dates if d > today]
    if future:
        return min(future)
    return max(dates)


def open_match_window(ctx):
    """给模块框架/命令行用的入口。"""
    center = MatchCenter(ctx)
    center.open()
    return center