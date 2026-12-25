# -*- coding: utf-8 -*-
"""小疯 AI 聊天窗口 + AI 设置窗口（Phase 1，暖纸 + 狮金主题）"""
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QScrollArea,
    QWidget, QFrame, QCheckBox, QComboBox, QFormLayout, QSizePolicy,
)

import ui_theme as T
import window_pin
from ai_brain import BrainError

PRESETS = [
    ('自定义', '', '', ''),
    ('DeepSeek', 'https://api.deepseek.com/v1', 'deepseek-chat', '例如 deepseek-chat'),
    ('通义千问（兼容模式）', 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-plus',
     '例如 qwen-plus'),
    ('豆包 · 火山方舟', 'https://ark.cn-beijing.volces.com/api/v3', '',
     '填写方舟推理接入点 ID（ep-...）或模型名'),
    ('本地 Ollama', 'http://127.0.0.1:11434/v1', '',
     '例如 qwen2.5:7b 或 deepseek-r1:7b'),
]


class SettingsDialog(QDialog):
    testSig = Signal(bool, str)

    def __init__(self, parent, brain):
        super().__init__(parent)
        self.brain = brain
        self._testing = False
        self.setWindowTitle('AI 设置')
        self.resize(600, 430)
        self.setStyleSheet(T.dialog_qss(console=False))
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(12)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title = QLabel('AI 设置')
        title.setObjectName('dlgTitle')
        title_row.addWidget(title)
        title_row.addStretch(1)
        self.btn_pin = window_pin.make_pin_button(self, 'ai_settings')
        title_row.addWidget(self.btn_pin, 0, Qt.AlignTop)
        v.addLayout(title_row)
        sub = QLabel('兼容 OpenAI 格式的接口：DeepSeek、通义千问、豆包方舟、本地 Ollama 等')
        sub.setObjectName('dlgSub')
        v.addWidget(sub)

        box = QFrame()
        box.setStyleSheet(
            f'QFrame#aiFormBox{{background:{T.SURFACE};border:1px solid {T.LINE};border-radius:12px;}}')
        box.setObjectName('aiFormBox')
        form = QFormLayout(box)
        form.setContentsMargins(16, 14, 16, 14)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.preset = QComboBox()
        self.preset.setStyleSheet(
            f'''QComboBox{{background:{T.SURFACE};border:1px solid {T.LINE};border-radius:8px;
                padding:7px 10px;color:{T.INK};font-family:{T.FONT};font-size:12.5px;}}
                QComboBox:focus{{border-color:#e2b25f;}}
                QComboBox QAbstractItemView{{background:{T.SURFACE};color:{T.INK};
                selection-background-color:{T.GOLD_SOFT};border:1px solid {T.LINE_STRONG};}}''')
        for p in PRESETS:
            self.preset.addItem(p[0])
        self.preset.currentIndexChanged.connect(self._on_preset)

        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText('例如 https://api.deepseek.com/v1')
        self.model = QLineEdit()
        self.model.setPlaceholderText('模型名，例如 deepseek-chat')
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText('云端接口必填；本地 Ollama 可留空')
        self.show_key = QCheckBox('显示 API Key')
        self.show_key.toggled.connect(
            lambda on: self.api_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        key_row = QWidget()
        kh = QHBoxLayout(key_row)
        kh.setContentsMargins(0, 0, 0, 0)
        kh.setSpacing(8)
        kh.addWidget(self.api_key, 1)
        kh.addWidget(self.show_key)

        form.addRow(self._label('预设'), self.preset)
        form.addRow(self._label('接口地址'), self.base_url)
        form.addRow(self._label('模型名'), self.model)
        form.addRow(self._label('API Key'), key_row)

        opts = QWidget()
        oh = QHBoxLayout(opts)
        oh.setContentsMargins(0, 0, 0, 0)
        oh.setSpacing(16)
        self.enabled = QCheckBox('启用 AI 聊天')
        self.speak = QCheckBox('回复时朗读')
        oh.addWidget(self.enabled)
        oh.addWidget(self.speak)
        oh.addStretch(1)
        form.addRow(self._label('开关'), opts)
        v.addWidget(box)

        self.test_status = QLabel('')
        self.test_status.setWordWrap(True)
        self.test_status.setStyleSheet(f'color:{T.MUTED};font-size:11.5px;')
        v.addWidget(self.test_status)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        b_clear = QPushButton('清空长期记忆')
        b_clear.setAutoDefault(False)
        b_clear.setToolTip('只清掉小疯记住的偏好，不动主播名单和开播数据')
        b_clear.clicked.connect(self._clear_facts)
        foot.addWidget(b_clear)
        foot.addStretch(1)
        self.b_test = QPushButton('测试连接')
        self.b_test.setAutoDefault(False)
        self.b_test.clicked.connect(self._test)
        b_cancel = QPushButton('取消')
        b_cancel.setAutoDefault(False)
        b_cancel.clicked.connect(self.reject)
        b_save = QPushButton('保存')
        b_save.setDefault(True)
        b_save.clicked.connect(self._save)
        foot.addWidget(self.b_test)
        foot.addWidget(b_cancel)
        foot.addWidget(b_save)
        v.addLayout(foot)

        tip = QLabel('配置只保存在本机 data/config.json；AI 只会查开播榜单和做动作，不能执行命令或删文件。')
        tip.setWordWrap(True)
        tip.setStyleSheet(f'color:{T.FAINT};font-size:11px;')
        v.addWidget(tip)

        self.testSig.connect(self._on_test_done)
        self._load()

    @staticmethod
    def _label(text):
        lab = QLabel(text)
        lab.setStyleSheet(f'color:{T.INK_SOFT};font-size:12.5px;font-weight:600;')
        return lab

    def _load(self):
        ai = self.brain.ai
        self.base_url.setText(ai.get('base_url') or '')
        self.model.setText(ai.get('model') or '')
        self.api_key.setText(ai.get('api_key') or '')
        self.enabled.setChecked(bool(ai.get('enabled', True)))
        self.speak.setChecked(bool(ai.get('voice_reply', True)))
        # 不自动切预设，避免覆盖已有自定义配置
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(0)
        self.preset.blockSignals(False)

    def _on_preset(self, idx):
        if idx <= 0 or idx >= len(PRESETS):
            return
        _name, base, model, hint = PRESETS[idx]
        if base:
            self.base_url.setText(base)
        if model:
            self.model.setText(model)
        if hint:
            self.model.setPlaceholderText(hint)
        if idx == 4:  # 本地 Ollama
            self.test_status.setText('本地模型不需要 API Key，确认 Ollama 已启动即可测试连接。')
            self.test_status.setStyleSheet(f'color:{T.MUTED};font-size:11.5px;')
        else:
            self.test_status.setText('填好 API Key 后可以点「测试连接」。')
            self.test_status.setStyleSheet(f'color:{T.MUTED};font-size:11.5px;')

    def _values(self):
        return {
            'enabled': bool(self.enabled.isChecked()),
            'base_url': self.base_url.text().strip(),
            'model': self.model.text().strip(),
            'api_key': self.api_key.text().strip(),
            'voice_reply': bool(self.speak.isChecked()),
        }

    def _set_status(self, text, ok=None):
        color = T.MUTED if ok is None else (T.GREEN if ok else T.LIVE)
        self.test_status.setText(text)
        self.test_status.setStyleSheet(f'color:{color};font-size:11.5px;')

    def _test(self):
        if self._testing:
            return
        vals = self._values()
        if not vals['base_url'] or not vals['model']:
            self._set_status('先填接口地址和模型名，再测试连接。', False)
            return
        if not vals['api_key'] and not self.brain._is_local_url(vals['base_url']):
            self._set_status('云端接口需要 API Key。', False)
            return
        self._testing = True
        self.b_test.setEnabled(False)
        self._set_status('正在测试连接…')
        brain = self.brain

        def job():
            ok, msg = brain.test_connection(settings_override=vals, timeout=20)
            self.testSig.emit(bool(ok), str(msg))

        threading.Thread(target=job, daemon=True).start()

    def _on_test_done(self, ok, msg):
        self._testing = False
        self.b_test.setEnabled(True)
        if ok:
            self._set_status('连接成功：' + (msg or '模型有响应'), True)
        else:
            self._set_status(msg or '连接失败', False)

    def _clear_facts(self):
        if T.ask_yes_no(self, '清空长期记忆', '确定清空小疯记住的长期偏好吗？\n对话记录不会一起删。',
                        yes_text='清空', no_text='取消', default_yes=False):
            self.brain.clear_facts()
            self._set_status('长期记忆已清空。', True)

    def _save(self):
        vals = self._values()
        if vals['enabled']:
            if not vals['base_url'] or not vals['model']:
                self._set_status('启用 AI 至少需要填写接口地址和模型名。', False)
                return
            if not vals['api_key'] and not self.brain._is_local_url(vals['base_url']):
                self._set_status('云端接口需要 API Key。', False)
                return
        old = dict(self.brain.ai)
        old.update(vals)
        try:
            self.brain.save_settings(old)
        except Exception as e:
            self._set_status('保存失败：%s' % e, False)
            return
        self.accept()


class ChatDialog(QDialog):
    replySig = Signal(str)
    errorSig = Signal(str)

    def __init__(self, parent, brain, on_reply=None):
        super().__init__(parent)
        self.brain = brain
        self.on_reply = on_reply
        self._busy = False
        self._settings_dlg = None
        self._welcomed = False
        self.setWindowTitle('AI 聊天')
        self.resize(580, 660)
        self.setStyleSheet(T.dialog_qss(console=False))

        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(10)
        try:
            from PySide6.QtGui import QPixmap
            import os
            from app_paths import ROOT as root
            pm = QPixmap(os.path.join(root, 'assets', 'frames', 'happy.png'))
            if not pm.isNull():
                av = QLabel()
                av.setFixedSize(42, 42)
                av.setPixmap(pm.scaled(42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                av.setStyleSheet(f'background:{T.GOLD_SOFT};border:1px solid {T.GOLD_LINE};border-radius:21px;')
                head.addWidget(av)
        except Exception:
            pass
        tcol = QVBoxLayout()
        tcol.setSpacing(1)
        title = QLabel('AI 聊天')
        title.setObjectName('dlgTitle')
        self.sub = QLabel('')
        self.sub.setObjectName('dlgSub')
        tcol.addWidget(title)
        tcol.addWidget(self.sub)
        head.addLayout(tcol, 1)
        self.btn_pin = window_pin.make_pin_button(self, 'ai_chat')
        head.addWidget(self.btn_pin, 0, Qt.AlignTop)
        v.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(f'QScrollArea{{background:{T.PAPER};}}')
        self.msgs_host = QWidget()
        self.msgs_host.setStyleSheet(f'background:{T.PAPER};')
        self.msgs_lay = QVBoxLayout(self.msgs_host)
        self.msgs_lay.setContentsMargins(2, 4, 6, 4)
        self.msgs_lay.setSpacing(10)
        self.msgs_lay.addStretch(1)
        self.scroll.setWidget(self.msgs_host)
        v.addWidget(self.scroll, 1)

        self.typing = QLabel('')
        self.typing.setStyleSheet(f'color:{T.MUTED};font-size:11.5px;padding-left:4px;')
        v.addWidget(self.typing)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.input = QLineEdit()
        self.input.setPlaceholderText('问小疯：现在谁在播？今天谁播得最久？')
        self.input.setMinimumHeight(38)
        self.input.returnPressed.connect(self.send)
        self.btn_send = QPushButton('发送')
        self.btn_send.setDefault(True)
        self.btn_send.setMinimumHeight(38)
        self.btn_send.clicked.connect(self.send)
        row.addWidget(self.input, 1)
        row.addWidget(self.btn_send)
        v.addLayout(row)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        b_clear = QPushButton('清空对话')
        b_clear.setAutoDefault(False)
        b_clear.setToolTip('清空最近聊天记录，长期记忆保留')
        b_clear.clicked.connect(self._clear_chat)
        self.b_settings = QPushButton('AI 设置')
        self.b_settings.setAutoDefault(False)
        self.b_settings.clicked.connect(self.open_settings)
        b_close = QPushButton('关闭')
        b_close.setAutoDefault(False)
        b_close.clicked.connect(self.hide)
        foot.addWidget(b_clear)
        foot.addStretch(1)
        foot.addWidget(self.b_settings)
        foot.addWidget(b_close)
        v.addLayout(foot)

        self.replySig.connect(self._on_reply)
        self.errorSig.connect(self._on_error)
        self._refresh_status()
        self._load_history()

    def _refresh_status(self):
        ok, why = self.brain.configured()
        if ok:
            ai = self.brain.ai
            guess = '本地模型' if self.brain._is_local_url(ai.get('base_url') or '') else '云端模型'
            self.sub.setText(f'已连接：{ai.get("model") or ""} · {guess} · 能查开播榜和做动作')
            self.sub.setStyleSheet(f'color:{T.GREEN};font-size:11.5px;')
        else:
            self.sub.setText(why)
            self.sub.setStyleSheet(f'color:{T.LIVE};font-size:11.5px;')

    def _clear_messages(self):
        while self.msgs_lay.count() > 1:
            item = self.msgs_lay.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                w.deleteLater()
            elif item and item.layout():
                sub = item.layout()
                while sub.count():
                    it = sub.takeAt(0)
                    if it and it.widget():
                        it.widget().deleteLater()

    def _load_history(self):
        mem = self.brain.load_memory()
        hist = mem.get('history') or []
        for m in hist[-20:]:
            self._add_bubble('user' if m.get('role') == 'user' else 'assistant', m.get('content') or '')
        if not hist:
            self._welcome()
        self._scroll_bottom()

    def _welcome(self):
        self._add_bubble('assistant',
                         '嗨，我是小疯～ 你可以问我“现在谁在播”“今天谁播得最久”，也可以让我敬个礼、去睡觉。')
        ok, why = self.brain.configured()
        if not ok:
            self._add_system('还没配置 AI 模型：点下方「AI 设置」填接口地址、模型名和 API Key 就能开聊。')
        if self.brain.growth and self.brain.growth.snapshot()['profile']:
            self._add_system('说「我在忙」可安静一小时，说「忙完了」恢复互动。这两句离线也能用。')

    def _scroll_bottom(self):
        def go():
            sb = self.scroll.verticalScrollBar()
            sb.setValue(sb.maximum())
        QTimer.singleShot(30, go)

    def _add_bubble(self, role, text):
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        lab = QLabel(text)
        lab.setTextFormat(Qt.PlainText)
        lab.setWordWrap(True)
        lab.setMaximumWidth(390)
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lab.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Minimum)
        if role == 'user':
            lab.setStyleSheet(
                f'background:{T.GOLD_SOFT};color:{T.INK};border:1px solid {T.GOLD_LINE};'
                f'border-radius:12px;padding:9px 12px;font-size:13px;font-family:{T.FONT};')
            row.addStretch(1)
            row.addWidget(lab)
        else:
            lab.setStyleSheet(
                f'background:{T.SURFACE};color:{T.INK};border:1px solid {T.LINE};'
                f'border-left:3px solid {T.GOLD};border-radius:12px;padding:9px 12px;'
                f'font-size:13px;font-family:{T.FONT};')
            row.addWidget(lab)
            row.addStretch(1)
        self.msgs_lay.insertWidget(self.msgs_lay.count() - 1, holder)
        self._scroll_bottom()
        return lab

    def _add_system(self, text):
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        lab = QLabel(text)
        lab.setTextFormat(Qt.PlainText)
        lab.setWordWrap(True)
        lab.setAlignment(Qt.AlignCenter)
        lab.setStyleSheet(f'color:{T.MUTED};font-size:11.5px;padding:2px 12px;')
        row.addStretch(1)
        row.addWidget(lab, 4)
        row.addStretch(1)
        self.msgs_lay.insertWidget(self.msgs_lay.count() - 1, holder)
        self._scroll_bottom()

    def _set_busy(self, busy):
        self._busy = busy
        self.btn_send.setEnabled(not busy)
        self.input.setEnabled(not busy)
        if busy:
            self.typing.setText('小疯正在想…')
        else:
            self.typing.setText('')
            self.input.setFocus()

    def send(self):
        if self._busy:
            return
        text = self.input.text().strip()
        if not text:
            return
        self._add_bubble('user', text)
        self.input.clear()
        local = self.brain.local_reply(text)
        if local:
            self._add_bubble('assistant',local)
            return
        ok, why = self.brain.configured()
        if not ok:
            self._add_system(why)
            self.open_settings()
            return
        self._set_busy(True)
        brain = self.brain

        def job():
            try:
                reply = brain.chat(text)
                self.replySig.emit(reply)
            except BrainError as e:
                self.errorSig.emit(str(e))
            except Exception as e:
                self.errorSig.emit('聊天出错了：%s' % str(e)[:180])

        threading.Thread(target=job, daemon=True).start()

    def _on_reply(self, text):
        self._set_busy(False)
        self._add_bubble('assistant', text)
        if callable(self.on_reply):
            try:
                self.on_reply(text)
            except Exception:
                pass

    def _on_error(self, msg):
        self._set_busy(False)
        self._add_system('出错了：' + msg)
        if '配置' in msg or 'API Key' in msg or '接口' in msg:
            self.typing.setText('可点下方「AI 设置」检查配置')

    def _clear_chat(self):
        if not T.ask_yes_no(self, '清空对话', '确定清空最近聊天记录吗？\n长期记忆和主播数据不受影响。',
                            yes_text='清空', no_text='取消', default_yes=False):
            return
        self.brain.clear_history()
        self._clear_messages()
        self._welcome()

    def open_settings(self):
        old = self._settings_dlg
        if old is not None:
            try:
                old.show()
                old.raise_()
                old.activateWindow()
                return
            except Exception:
                self._settings_dlg = None
        dlg = SettingsDialog(self, self.brain)
        self._settings_dlg = dlg
        dlg.accepted.connect(self._on_settings_saved)

        def bye():
            self._settings_dlg = None
        dlg.finished.connect(bye)
        dlg.setAttribute(Qt.WA_DeleteOnClose, False)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_settings_saved(self):
        self.brain.reload()
        self._refresh_status()
        self._add_system('AI 设置已更新，现在可以继续聊了。')
