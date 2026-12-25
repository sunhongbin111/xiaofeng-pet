"""Qt bridge for the optional AI module and its local growth journal."""
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QLabel, QHBoxLayout, QVBoxLayout,
                               QPushButton, QCheckBox, QGridLayout, QFrame, QTextBrowser)
import ui_theme as T
import window_pin
from growth import Growth


class Companion(QObject):
    finished = Signal(str)

    def __init__(self, pet, brain):
        super().__init__(pet)
        self.pet, self.brain = pet, brain
        self.model = Growth()
        brain.growth = pet.growth = self.model
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.dialog = None
        self.sent = None
        self.running = False
        self.active = False
        self.finished.connect(self.done)

    def start(self):
        self.active = True
        if self.pet._3d_on():
            self.pet.pet3d.eventSig.connect(self.on_event)
        self.timer.start(3000)
        self.refresh()

    def stop(self):
        self.active = False
        self.timer.stop()
        if self.dialog:
            self.dialog.close()
        self.pet.growth = self.brain.growth = None
        if self.pet._3d_on():
            self.pet.pet3d.eventSig.disconnect(self.on_event)
            self.pet.pet3d.send({'cmd':'growth','profile':{}})

    def on_event(self, event):
        if event['event']=='click':
            kind = 'knock' if event.get('count',1)>1 else 'pat' if event.get('zone')=='head' else 'tap'
            self.model.event(kind)
        elif event['event']=='ready':
            self.sent = None
        else:
            return
        self.refresh()

    def refresh(self):
        if not self.active:
            return
        view = self.model.snapshot()
        if self.pet._3d_on() and self.pet.pet3d.ready and self.sent!=view['profile']:
            self.sent = view['profile']
            self.pet.pet3d.send({'cmd':'growth','profile':self.sent})
        if self.dialog and self.dialog.isVisible():
            self.dialog.render(view)
        if (view['reflect'] and not self.running and not view['attempted'] and view['today']
                and not view['error'] and self.model.clock().hour>=21 and self.brain.configured()[0]):
            self.reflect(False)

    def reflect(self,manual):
        if self.running or not self.active:
            return
        self.running = True
        def job():
            try:
                result = self.model.reflection(self.brain,manual)
            except Exception:
                result = '反思未完成，请检查 AI 设置。'
            if self.active:
                self.finished.emit(result)
        threading.Thread(target=job,daemon=True,name='pet-reflection').start()

    def done(self, text):
        self.running = False
        self.refresh()
        if self.dialog and self.dialog.isVisible():
            self.dialog.status.setText(text)

    def open(self):
        if self.dialog is None:
            self.dialog = GrowthDialog(self)
        self.dialog.render(self.model.snapshot())
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()


class GrowthDialog(QDialog):
    def __init__(self,controller):
        super().__init__()
        self.ctrl = controller
        self.setWindowTitle('AI 成长')
        self.setStyleSheet(T.dialog_qss(console=False)+'''
          QFrame#card { background:#fffaf0; border:1px solid #eddbb5; border-radius:13px; }
          QLabel#value { font-size:16px; font-weight:600; color:#513719; background:transparent; }
          QLabel#hint { color:#776956; font-size:12px; background:transparent; }
          QPushButton#primary { background:#704a17; color:white; border-radius:8px; padding:8px 15px; }
          QTextBrowser { border:1px solid #e9e1d4; background:white; padding:6px; border-radius:8px; }
          QCheckBox { spacing:8px; font-size:14px; }
        ''')
        self.resize(526,575)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22,18,22,18)
        layout.setSpacing(10)
        def label(text='',name='hint'):
            item = QLabel(text)
            item.setObjectName(name)
            item.setTextFormat(Qt.PlainText)
            return item
        def row():
            box = QHBoxLayout()
            layout.addLayout(box)
            return box
        def button(box,text,fn):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            box.addWidget(b)
            return b
        heading = row()
        heading.addWidget(label('AI 成长','dlgTitle'))
        heading.addStretch()
        self.btn_pin = window_pin.make_pin_button(self, 'ai_growth')
        heading.addWidget(self.btn_pin)
        self.quiet = button(heading,'安静一小时',self.toggle_quiet)
        self.summary = label()
        layout.addWidget(self.summary)
        card = QFrame()
        card.setObjectName('card')
        layout.addWidget(card)
        grid = QGridLayout(card)
        grid.setContentsMargins(16,12,16,14)
        grid.setVerticalSpacing(5)
        self.fields = {}
        for i,(key,name) in enumerate([('mood','当前心情'),('bond','亲密度'),('peak','常互动时间'),
                                      ('move','常点动作'),('face','常选表情'),('top','常穿上装')]):
            r,c = (i//3)*2,i%3
            grid.setColumnStretch(c,1)
            grid.addWidget(label(name),r,c)
            self.fields[key] = label('','value')
            grid.addWidget(self.fields[key],r+1,c)
        self.options = {}
        for key,title in [('learn','本地学习 · 记录互动和偏好，调整动作与表情'),
                          ('greet','偶尔主动问候 · 使用本地台词，每小时最多一次'),
                          ('reflect','AI 反思 · 有互动的当天 21 点后尝试一次')]:
            check = QCheckBox(title)
            check.clicked.connect(lambda on,k=key:self.change(k,on))
            layout.addWidget(check)
            self.options[key] = check
        hint = label('反思只发送当天各类互动次数，不发对话原文。手动和自动合计每天最多一次，可能产生费用。21 点后开启可能立即调用。')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        line = row()
        line.addWidget(label('最近的反思','value'))
        line.addStretch()
        self.run = button(line,'现在反思',self.run_once)
        self.notes = QTextBrowser()
        self.notes.setMaximumHeight(104)
        self.notes.setMinimumHeight(65)
        self.notes.setPlaceholderText('还没有反思记录。只开本地学习也能成长。')
        layout.addWidget(self.notes)
        self.usage = label()
        layout.addWidget(self.usage)
        self.status = label()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        bottom = row()
        button(bottom,'重置成长',self.reset)
        bottom.addStretch()
        button(bottom,'AI 设置',self.settings)
        button(bottom,'完成',self.accept).setObjectName('primary')

    def settings(self):
        from ai_ui import SettingsDialog
        dlg = SettingsDialog(self,self.ctrl.brain)
        if dlg.exec():
            self.ctrl.brain.reload()
            self.ctrl.refresh()

    def change(self,key,on):
        self.ctrl.model.configure(**{key:on})
        self.ctrl.refresh()

    def toggle_quiet(self):
        self.ctrl.model.event('welcome' if self.ctrl.model.snapshot()['mute'] else 'quiet')
        self.ctrl.refresh()

    def run_once(self):
        self.ctrl.reflect(True)
        self.ctrl.refresh()

    def reset(self):
        if T.ask_yes_no(self,'重置成长','清除互动、偏好和反思日记，恢复默认开关？聊天记录、衣柜和反思用量会保留。',
                        yes_text='重置',default_yes=False):
            self.ctrl.model.reset()
            self.ctrl.refresh()

    def render(self,v):
        active = bool(v['profile'])
        for k,check in self.options.items():
            check.setChecked(v[k])
            check.setEnabled(k=='learn' or active)
        for k,item in self.fields.items():
            item.setText(str(v[k])+(' / 100' if k=='bond' else ''))
        self.quiet.setEnabled(active)
        self.quiet.setText('恢复互动' if v['mute'] else '安静一小时')
        mode = v['style'] if active else '学习已暂停'
        if v['busy'] and active:
            mode += '（常忙时段）'
        self.summary.setText(f'今天互动 {v["today"]} 次    ·    {mode}    ·    设置即时生效')
        notes = '\n'.join(v['diary'])
        if self.notes.toPlainText()!=notes:
            self.notes.setPlainText(notes)
        n = v['used'] if v['used']>=0 else '未知'
        suffix = '（另有未返回用量的请求）' if v['unknown'] else ''
        self.usage.setText(f'反思 Token    今日 {n}    ·    本月已知 {v["month"]}{suffix}    ·    不含聊天')
        configured = self.ctrl.brain.configured()[0]
        self.run.setEnabled(bool(active and v['reflect'] and v['today'] and configured
                                 and not self.ctrl.running and not v['attempted']))
        status = '本地学习不调用模型。' if not v['reflect'] else (
            '请先在 AI 设置中配置模型。' if not configured else
            '今天还没有互动，暂不调用模型。' if not v['today'] else '等待今晚反思。')
        if v['attempted'] and v['status']:
            status = v['status']
        if not active:
            status = '已暂停学习和个性化行为，保留原有成长记录。'
        self.status.setText(v['error'] or ('正在反思，请稍候…' if self.ctrl.running else status))
