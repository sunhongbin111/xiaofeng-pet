# -*- coding: utf-8 -*-
"""小疯桌宠 · 界面设计令牌与公共样式

一套「暖纸 + 狮金」的视觉：米白纸面、深墨文字、琥珀金强调，直播中只用一枚玫红。
桌宠右键菜单、开播榜、统计/添加弹窗、日志与说明窗口都从这里取样式，
以后想统一换色或调圆角，只改这个文件就行。
"""

# ---- 颜色
PAPER = '#f7f1e6'          # 窗口底色（暖纸）
SURFACE = '#fffdf9'        # 卡片 / 输入框 / 菜单
SURFACE_HOVER = '#fffaf0'  # 悬停
INK = '#2a231b'            # 主文字
INK_SOFT = '#4f4538'       # 次文字
MUTED = '#8c7d68'          # 辅助说明
FAINT = '#b3a590'          # 占位 / 最弱信息
LINE = '#eadfc9'           # 细边框
LINE_STRONG = '#d9c7a6'    # 强一点的边框
GOLD = '#e5961a'           # 主强调色
GOLD_DEEP = '#b06d08'
GOLD_SOFT = '#fdf0d4'
GOLD_LINE = '#efcf95'
GOLD_INK = '#7a4c05'
LIVE = '#d92550'           # 直播中
LIVE_SOFT = '#fff0f4'
LIVE_LINE = '#f5c5d2'
GREEN = '#178a4c'          # 今日已看 / 签到已开
GREEN_SOFT = '#eaf6ef'
GREEN_LINE = '#bfe0cc'

# 微软雅黑 UI 优先，变量名 FONT 就是 QSS 里的 font-family 值
FONT = '"Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC"'


def scrollbar_qss():
    """细滚动条：轨道透明，滑块暖灰。"""
    return f'''
        QScrollBar:vertical {{
            background: transparent; width: 10px; margin: 2px 2px 2px 0;
        }}
        QScrollBar::handle:vertical {{
            background: {LINE_STRONG}; border-radius: 4px; min-height: 36px;
        }}
        QScrollBar::handle:vertical:hover {{ background: #c9b28b; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    '''


def menu_qss():
    """右键菜单 / 托盘菜单 / 行内右键菜单共用。"""
    return f'''
        QMenu {{
            background: {SURFACE};
            border: 1px solid {LINE_STRONG};
            border-radius: 12px;
            padding: 6px 5px;
            font-family: {FONT};
            font-size: 13px;
            color: {INK};
        }}
        QMenu::item {{
            padding: 8px 22px 8px 30px;
            margin: 1px 3px;
            border-radius: 8px;
            color: {INK};
        }}
        QMenu::item:selected {{
            background: #fbeed2;
            color: {GOLD_INK};
        }}
        QMenu::item:disabled {{ color: {FAINT}; }}
        QMenu::separator {{
            height: 1px; background: {LINE}; margin: 5px 12px;
        }}
        QMenu::right-arrow {{ width: 10px; height: 10px; margin-right: 10px; }}
        QMenu::icon {{ left: 10px; }}
    '''


def dialog_qss(console=False):
    """弹窗公共样式。

    console=True 用深色终端面板（运行日志），False 用暖纸浅色面板（说明、更新日志、统计、添加主播）。
    """
    if console:
        edit = f'''
            QPlainTextEdit {{
                background: #26221c; color: #eae2d4;
                border: 1px solid #3b332a; border-radius: 10px;
                font-family: Consolas, {FONT}; font-size: 12.5px;
                padding: 12px;
                selection-background-color: {GOLD_DEEP}; selection-color: #ffffff;
            }}
        '''
    else:
        edit = f'''
            QPlainTextEdit {{
                background: {SURFACE}; color: #3c3327;
                border: 1px solid {LINE}; border-radius: 10px;
                font-family: {FONT}; font-size: 13px;
                padding: 14px 16px;
                selection-background-color: #ffe2a8; selection-color: {INK};
            }}
        '''
    return f'''
        QDialog {{ background: {PAPER}; }}
        QLabel {{ color: {MUTED}; font-size: 12px; font-family: {FONT}; }}
        QLabel#dlgTitle {{ color: {INK}; font-size: 17px; font-weight: 700; }}
        QLabel#dlgSub {{ color: {MUTED}; font-size: 11.5px; }}
        QLabel#dlgFoot {{ color: {FAINT}; font-size: 11.5px; }}
        QLineEdit {{
            background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
            padding: 8px 12px; font-size: 12.5px; color: {INK};
            font-family: {FONT};
            selection-background-color: #ffe2a8; selection-color: {INK};
        }}
        QLineEdit:focus {{ border-color: #e2b25f; }}
        {edit}
        QPushButton {{
            background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
            padding: 6px 14px; font-size: 12.5px; color: {INK_SOFT};
            font-family: {FONT};
        }}
        QPushButton:hover {{ background: {SURFACE_HOVER}; border-color: {GOLD_LINE}; }}
        QPushButton:pressed {{ background: {GOLD_SOFT}; }}
        QPushButton:default {{
            background: {GOLD}; border: 1px solid {GOLD}; color: #ffffff; font-weight: 700;
        }}
        QPushButton:default:hover {{ background: #f0a52c; border-color: #f0a52c; }}
        QCheckBox {{ color: {INK_SOFT}; font-size: 12px; spacing: 6px; font-family: {FONT}; }}
        {scrollbar_qss()}
    '''


def msgbox_qss():
    """QMessageBox 的自绘样式。"""
    return f'''
        QMessageBox {{ background: {PAPER}; }}
        QMessageBox QLabel {{ color: {INK}; font-size: 13px; font-family: {FONT}; }}
        QPushButton {{
            background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
            padding: 6px 16px; font-size: 12.5px; color: {INK_SOFT}; min-width: 60px;
            font-family: {FONT};
        }}
        QPushButton:hover {{ background: {SURFACE_HOVER}; border-color: {GOLD_LINE}; }}
        QPushButton:default {{
            background: {GOLD}; border: 1px solid {GOLD}; color: #ffffff; font-weight: 700;
        }}
        QPushButton:default:hover {{ background: #f0a52c; border-color: #f0a52c; }}
    '''


def ask_yes_no(parent, title, text, yes_text='确定', no_text='取消', default_yes=True):
    """统一的确认弹窗，返回 True / False。"""
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.NoIcon)
    box.setText(text)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.button(QMessageBox.Yes).setText(yes_text)
    box.button(QMessageBox.No).setText(no_text)
    box.setDefaultButton(QMessageBox.Yes if default_yes else QMessageBox.No)
    box.setStyleSheet(msgbox_qss())
    return box.exec() == QMessageBox.Yes