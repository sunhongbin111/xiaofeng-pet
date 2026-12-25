# -*- coding: utf-8 -*-
"""功能窗口的置顶开关。

每个窗口独立记住自己的选择，默认置顶（保持原有行为）；右上角图钉图标点击即可
切换置顶，图钉直立实心表示已置顶，倾斜空心表示未置顶。
"""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QPushButton


def _load_prefs():
    try:
        import app_paths
        cfg = app_paths.load_config() or {}
        ui = cfg.get('ui') if isinstance(cfg.get('ui'), dict) else {}
        raw = ui.get('window_topmost')
    except Exception:
        return {}
    if isinstance(raw, bool):
        return {'*': raw}
    return dict(raw) if isinstance(raw, dict) else {}


def _save_pref(key, on):
    try:
        import app_paths
        cfg = app_paths.load_config() or {}
        ui = cfg.get('ui') if isinstance(cfg.get('ui'), dict) else {}
        raw = ui.get('window_topmost')
        if isinstance(raw, bool):
            prefs = {'*': raw}
        elif isinstance(raw, dict):
            prefs = dict(raw)
        else:
            prefs = {}
        prefs[str(key)] = bool(on)
        ui['window_topmost'] = prefs
        cfg['ui'] = ui
        app_paths.save_config(cfg)
    except Exception:
        pass


def pin_preference(key):
    prefs = _load_prefs()
    if key in prefs:
        return bool(prefs[key])
    if '*' in prefs:
        return bool(prefs['*'])
    return True


class PinButton(QPushButton):
    """图钉图标按钮：直立实心=已置顶，倾斜空心=未置顶。"""

    def __init__(self, window, key='window'):
        super().__init__(window)
        self._key = key
        self._pinned = True
        self.setObjectName('pinToggle')
        self.setFixedSize(28, 28)
        self.setAutoDefault(False)
        self.setDefault(False)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setFlat(True)
        self.setStyleSheet(
            'QPushButton#pinToggle{border:none;background:transparent;padding:0;margin:0;}')
        self.clicked.connect(lambda: toggle_pin(window, self, key))
        window._pin_button = self
        apply_pin(window, pin_preference(key), self)

    def is_pinned(self):
        return bool(self._pinned)

    def set_pinned(self, on):
        self._pinned = bool(on)
        label = '取消置顶' if self._pinned else '置顶窗口'
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setProperty('pinned', self._pinned)
        self.update()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    @staticmethod
    def _pin_path():
        path = QPainterPath()
        head = QPainterPath()
        head.addEllipse(QPointF(0, -4.6), 3.3, 3.3)
        collar = QPainterPath()
        collar.addRoundedRect(QRectF(-5.1, -1.4, 10.2, 2.3), 1.1, 1.1)
        needle = QPainterPath()
        needle.moveTo(-1.5, 0.8)
        needle.lineTo(1.5, 0.8)
        needle.lineTo(0.75, 4.4)
        needle.lineTo(0, 6.9)
        needle.lineTo(-0.75, 4.4)
        needle.closeSubpath()
        path.addPath(head)
        path.addPath(collar)
        path.addPath(needle)
        return path

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if self.underMouse() or self.isDown():
            if self._pinned:
                bg = QColor(163, 106, 27, 55 if self.isDown() else 28)
            else:
                bg = QColor(80, 95, 78, 55 if self.isDown() else 24)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 7, 7)
        p.save()
        p.translate(self.width() / 2.0, self.height() / 2.0)
        path = self._pin_path()
        if self._pinned:
            p.setPen(QPen(QColor('#8c5a12'), 0.6))
            p.setBrush(QColor('#a36a1b'))
            p.drawPath(path)
        else:
            p.rotate(38)
            p.setPen(QPen(QColor('#6f7d68'), 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.restore()
        p.end()


def apply_pin(window, on, btn=None):
    """切换置顶标志，保持窗口可见性与位置。"""
    on = bool(on)
    btn = btn or getattr(window, '_pin_button', None)
    visible = window.isVisible()
    window.setWindowFlag(Qt.WindowStaysOnTopHint, on)
    window._is_pinned = on
    if visible:
        window.show()
        window.raise_()
        window.activateWindow()
    if btn is not None:
        if hasattr(btn, 'set_pinned'):
            btn.set_pinned(on)
        else:
            btn.setText('取消置顶' if on else '置顶窗口')
            btn.setToolTip('取消置顶' if on else '置顶窗口')


def toggle_pin(window, btn=None, key=None):
    on = not bool(getattr(window, '_is_pinned', False))
    apply_pin(window, on, btn)
    if key:
        _save_pref(key, on)
    return on


def make_pin_button(window, key='window'):
    """创建图钉置顶按钮，按窗口类型读取上次保存的选择。"""
    return PinButton(window, key)