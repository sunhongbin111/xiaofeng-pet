"""Local wardrobe. The renderer retains the live skeleton while we try on pieces."""
import base64
import json
import os
import random
import tempfile
from pathlib import Path
from itertools import count

from PySide6.QtCore import Qt, QPointF, QRectF, QRect, QTimer, QBuffer, QIODevice
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QAbstractButton, QDialog, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QMessageBox, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget, QSizePolicy)
from app_paths import data

ASSETS = Path(__file__).resolve().parents[1] / 'assets' / '3d' / 'wardrobe'
STATE = Path(data('wardrobe.json'))
CATEGORIES = {'set':'套装', 'hair':'发型', 'top':'上衣', 'pants':'裤子',
              'shoes':'鞋子', 'eyes':'眼镜', 'extra':'配饰', 'saved':'收藏'}
TOKENS = count(1)


class Closet:
    def __init__(self):
        self.book = json.loads((ASSETS / 'catalog.json').read_text(encoding='utf-8'))
        self.outfits = self.book['outfits']
        self.items = self.book['items']
        self.dyes = self.book['dyes']
        self.default = self.outfits[self.book['default']]['look']
        self.original = self.outfits['original']['look']
        self.saved = {}
        self.current = self.default.copy()
        if STATE.is_file():
            try:
                state = json.loads(STATE.read_text(encoding='utf-8'))
                self.current = self.valid(state.get('current')) or self.current
                for name, entry in state.get('saved', {}).items():
                    if isinstance(entry, dict) and self.valid(entry.get('look')):
                        self.saved[name] = entry
            except (ValueError, AttributeError, TypeError, OSError):
                pass

    def valid(self, value):
        if not isinstance(value, dict):
            return None
        keys = {**self.items, 'dye': self.dyes}
        if all(isinstance(value.get(k), str) and value[k] in options for k, options in keys.items()):
            return {k:value[k] for k in keys}

    def write(self, current, saved):
        state = {'current': current, 'saved': saved}
        STATE.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=STATE.parent,
                                               prefix='.wardrobe-', delete=False)
        try:
            with handle:
                json.dump(state, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(handle.name, STATE)
        finally:
            Path(handle.name).unlink(missing_ok=True)
        self.current, self.saved = current.copy(), saved.copy()


STYLE = """
QDialog#Wardrobe {background:#fcfaf6;}
QWidget {color:#302a24; font:14px "Microsoft YaHei UI";}
QLabel#Heading {font-size:23px; font-weight:bold;}
QLabel#Name {font-size:18px; font-weight:bold; color:#412c1c;}
QLabel#Muted {font-size:13px; color:#756a5e;}
QFrame#Divider {background:#e7dfd3; max-height:1px; min-height:1px;}
QPushButton {background:#fffefa; border:1px solid #dfd7cb; border-radius:9px;
    min-height:34px; padding:0 14px;}
QPushButton:hover {color:#874509; background:#fff1dc; border-color:#dfaa63;}
QPushButton:pressed {background:#f9ddb2;}
QPushButton:disabled {color:#b8afa2; background:#f3eee6; border-color:#e8dfd4;}
QPushButton#Save {background:#ec961e; font-weight:bold; color:#231a0b;
    border:1px solid #d88c21; min-height:39px; padding:0 24px;}
QPushButton#Save:hover {background:#f7ad43;}
QPushButton#Save:disabled {background:#ede3d4; color:#887c6a; border-color:#dbd1c3;}
QPushButton#Tab {font-size:14px; padding:0 3px; min-height:33px; border:none;
    border-radius:9px; color:#665d53; background:transparent;}
QPushButton#Tab:hover {background:#f7eddd;}
QPushButton#Tab:checked {background:#302820; color:#fff9f0; font-weight:bold;}
QPushButton#Quiet {background:transparent;border:none; color:#725338; padding:0 7px; min-height:30px;}
QPushButton#Quiet:hover {color:#a85a00; background:#f6ead8;}
QScrollArea, QWidget#Cards {background:transparent;border:0;}
QScrollBar:vertical {width:7px; background:transparent;}
QScrollBar::handle:vertical {background:#d5c8b6; border-radius:3px; min-height:30px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QSlider::groove:horizontal {background:#e2d5c3; height:4px; border-radius:2px;}
QSlider::handle:horizontal {background:#a36527; border:2px solid #fcfaf6;
    width:14px; margin:-7px 0; border-radius:9px;}
"""

def button(label, fn, style=''):
    b = QPushButton(label)
    b.setObjectName(style)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(fn)
    return b

def caption(text, style='Muted'):
    b = QLabel(text)
    b.setObjectName(style)
    return b

def box(parent, layout=QVBoxLayout, spacing=10):
    root = layout(parent)
    root.setContentsMargins(0,0,0,0)
    root.setSpacing(spacing)
    return root

def png_from_bytes(raw):
    pic = QPixmap()
    if isinstance(raw,str):
        try:
            pic.loadFromData(base64.b64decode(raw, validate=True),'PNG')
        except (ValueError, TypeError):
            pass
    return pic

def draw_image(p, rect, img):
    if img.isNull():
        return
    size=img.size().scaled(rect.size(),Qt.KeepAspectRatio)
    dst=QRect(0,0,size.width(),size.height())
    dst.moveCenter(rect.center())
    p.drawPixmap(dst,img)

class Mirror(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(266,305)
        self.pic=QPixmap()
        self.start=None
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip('按住鼠标左右拖动，查看不同角度')

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.start = event.position().x(), self.slider.value()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self,event):
        if self.start:
            x,a=self.start
            new=a+round((event.position().x()-x)*1.17)
            self.slider.setValue((new+180)%360-180)

    def mouseReleaseEvent(self,event):
        self.start=None
        self.setCursor(Qt.OpenHandCursor)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r=self.rect()
        bg=QLinearGradient(0,0,self.width()*.58,self.height())
        bg.setColorAt(0,QColor('#f7e5c7'))
        bg.setColorAt(.64,QColor('#fcf4e8'))
        bg.setColorAt(1,QColor('#f2dec2'))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(r),19,19)
        p.setBrush(QColor(255,255,255,88))
        p.drawEllipse(QPointF(r.center().x(),r.height()*.465),r.width()*.46,r.width()*.46)
        if self.pic.isNull():
            p.setPen(QColor('#785b3c'))
            p.drawText(r,Qt.AlignCenter,'正在准备试衣镜…')
            return
        dest=r.adjusted(4,5,-4,-6)
        scaled=self.pic.size().scaled(dest.size(),Qt.KeepAspectRatio)
        p.save()
        p.translate(r.width()*.5,(r.height()+scaled.height()*.885)*.5)
        p.scale(1,.134)
        shadow=QRadialGradient(0,0,scaled.width()*.35)
        shadow.setColorAt(0,QColor(61,43,21,95))
        shadow.setColorAt(1,QColor(76,55,20,0))
        p.setBrush(shadow)
        p.drawEllipse(QPointF(),scaled.width()*.35,scaled.width()*.35)
        p.restore()
        draw_image(p,dest,self.pic)


class Tile(QAbstractButton):
    crops={'set':(56,94,308,416), 'hair':(91,88,238,175), 'top':(78,263,264,159),
           'pants':(102,393,216,80), 'shoes':(103,437,210,77),
           'eyes':(103,173,214,109), 'extra':(99,174,223,127)}

    def __init__(self,slot,key,title,entry=None):
        super().__init__()
        self.key=key
        self.setText(title)
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(115,122)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        if slot=='saved':
            self.pic=png_from_bytes(entry.get('preview'))
        else:
            self.pic=QPixmap(str(ASSETS/'thumbs'/(slot+'_'+key+'.png')))
            crop=self.crops[slot]
            if slot=='eyes' and key=='bat':crop=(109,95,202,163)
            if not self.pic.isNull():self.pic=self.pic.copy(*crop)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        active=self.isChecked()
        p.setBrush(QColor('#fff2dc' if active else '#fffefa'))
        p.setPen(QPen(QColor('#dd8212' if active else '#d5a663' if self.underMouse() or self.hasFocus() else '#e6ded3'),2 if active else 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5,1.5,-1.5,-1.5),13,13)
        draw_image(p,self.rect().adjusted(10,8,-10,-33),self.pic)
        font=self.font()
        font.setBold(active)
        font.setPixelSize(14)
        p.setFont(font)
        p.setPen(QColor('#834700' if active else '#40372e'))
        title=p.fontMetrics().elidedText(self.text(),Qt.ElideRight,self.width()-20)
        p.drawText(QRect(6,self.height()-32,self.width()-12,23),Qt.AlignCenter,title)
        if active:
            x=self.width()-17
            p.setBrush(QColor('#df8517'))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x,17),9,9)
            p.setPen(QPen(QColor('#fffdfa'),2,Qt.SolidLine,Qt.RoundCap))
            p.drawLine(x-4,17,x-1,20)
            p.drawLine(x-1,20,x+4,14)


class Wardrobe(QDialog):
    def __init__(self,controller):
        super().__init__(None,Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)
        self.setObjectName('Wardrobe')
        self.setWindowTitle('小疯衣柜')
        self.setStyleSheet(STYLE)
        self.ctl=controller
        self.store=controller.closet
        self.look=self.store.current.copy()
        self.tab='set'
        self.tiles={}
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.request_preview)
        self.token=0
        self.raw=''
        self.finished.connect(self._finish)
        self.ctl.eventSig.connect(self.on_event)
        self._layout()
        self.resize(874,615)
        self.switch('set')
        self.change()
        screen=self.screen()
        if screen:
            space=screen.availableGeometry()
            self.resize(min(self.width(),space.width()-28),min(self.height(),space.height()-42))
            self.move(space.center()-self.rect().center())

    def _layout(self):
        layout=QVBoxLayout(self)
        layout.setContentsMargins(23,17,23,18)
        layout.setSpacing(13)
        head=QHBoxLayout()
        head.addWidget(caption('小疯衣柜','Heading'))
        head.addSpacing(7)
        head.addWidget(caption('试穿时，桌面上的小疯会同步换装'))
        head.addStretch()
        self.roll=button('随机搭配',self.shuffle)
        self.reset=button('恢复原版',lambda:self.choose('set','original'))
        head.addWidget(self.roll)
        head.addWidget(self.reset)
        layout.addLayout(head)
        divider=QFrame()
        divider.setObjectName('Divider')
        layout.addWidget(divider)
        content=QHBoxLayout()
        content.setSpacing(22)
        layout.addLayout(content,1)
        left=QVBoxLayout()
        left.setSpacing(6)
        content.addLayout(left,38)
        self.name=caption('','Name')
        self.name.setAlignment(Qt.AlignCenter)
        self.mirror=Mirror()
        left.addWidget(self.mirror,1)
        left.addWidget(self.name)
        rot=QHBoxLayout()
        self.angle=QSlider(Qt.Horizontal)
        self.mirror.slider=self.angle
        self.angle.setRange(-180,180)
        self.angle.setPageStep(45)
        self.angle.setAccessibleName('试穿角度')
        self.angle.valueChanged.connect(self.change)
        rot.addWidget(button('正面',lambda:self.angle.setValue(0),'Quiet'))
        rot.addWidget(self.angle,1)
        rot.addWidget(button('侧面',lambda:self.angle.setValue(90),'Quiet'))
        rot.addWidget(button('背面',lambda:self.angle.setValue(180),'Quiet'))
        left.addLayout(rot)
        right=QVBoxLayout()
        right.setSpacing(9)
        content.addLayout(right,62)
        tabs=QHBoxLayout()
        tabs.setSpacing(2)
        self.tabs={}
        for key,label in CATEGORIES.items():
            b=button(label,lambda _,k=key:self.switch(k),'Tab')
            b.setCheckable(True)
            tabs.addWidget(b,1)
            self.tabs[key]=b
        right.addLayout(tabs)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setMinimumSize(404,268)
        right.addWidget(self.scroll,1)
        self.bottom=QHBoxLayout()
        self.hint=caption('')
        self.bottom.addWidget(self.hint,1)
        self.remove=button('删除收藏',self.delete_favourite,'Quiet')
        self.bottom.addWidget(self.remove)
        self.colours={}
        for key,(label,code) in self.store.dyes.items():
            b=button('',lambda _,k=key:self.choose('dye',k))
            b.setCheckable(True)
            b.setToolTip(label)
            b.setAccessibleName(label)
            b.setFixedSize(29,29)
            b.setStyleSheet('QPushButton {min-height:23px; padding:0; border:2px solid #fcfaf6;'
                          'border-radius:14px; background:'+code+';}'
                          'QPushButton:hover {border:2px solid #d3ac79;}'
                          'QPushButton:checked {border:3px solid #d87a0d;}')
            self.colours[key]=b
            self.bottom.addWidget(b)
        right.addLayout(self.bottom)
        divider=QFrame()
        divider.setObjectName('Divider')
        layout.addWidget(divider)
        actions=QHBoxLayout()
        self.star=button('收藏搭配',self.favourite)
        actions.addWidget(self.star)
        self.notice=caption('拖动人物可转身')
        actions.addSpacing(6)
        actions.addWidget(self.notice,1)
        self.cancel=button('取消',self.reject)
        self.apply_btn=button('穿戴并保存',self.commit,'Save')
        actions.addWidget(self.cancel)
        actions.addWidget(self.apply_btn)
        layout.addLayout(actions)

    def switch(self,key):
        self.tab=key
        for k,b in self.tabs.items():b.setChecked(key==k)
        self.tiles={}
        cards=QWidget()
        cards.setObjectName('Cards')
        grid=box(cards,QGridLayout,9)
        grid.setContentsMargins(0,0,2,0)
        items=self.store.outfits if key=='set' else self.store.saved if key=='saved' else self.store.items[key]
        if not items:
            empty=caption('还没有收藏的搭配\n\n试穿后，点左下角的「收藏搭配」')
            empty.setAlignment(Qt.AlignCenter)
            grid.addWidget(empty,0,0,2,3)
        for i,(code,entry) in enumerate(items.items()):
            title=entry['title'] if key=='set' else code if key=='saved' else entry
            b=Tile(key,code,title,entry)
            b.clicked.connect(lambda _,k=key,c=code:self.choose(k,c))
            self.tiles[code]=b
            grid.addWidget(b,i//3,i%3)
        for i in range(3):grid.setColumnStretch(i,1)
        for i in range(max(2,(len(items)+2)//3)):
            grid.setRowMinimumHeight(i,125)
            grid.setRowStretch(i,1)
        self.scroll.setWidget(cards)
        self.remove.setVisible(key=='saved')
        for b in self.colours.values():b.setVisible(key=='hair')
        self.mark()

    def mark(self):
        active='自由搭配'
        for values in (self.store.outfits,self.store.saved):
            for k,v in values.items():
                if v['look']==self.look:
                    active=v.get('title',k)
        self.name.setText(self.name.fontMetrics().elidedText(active,Qt.ElideRight,258))
        self.name.setTextFormat(Qt.PlainText)
        self.remove.setEnabled(False)
        for k,b in self.tiles.items():
            if self.tab in ('set','saved'):
                options=self.store.outfits if self.tab=='set' else self.store.saved
                chosen=options[k]['look']==self.look
            else:chosen=k==self.look.get(self.tab)
            b.setChecked(chosen)
            if self.tab=='saved' and chosen:self.remove.setEnabled(True)
        for k,b in self.colours.items():b.setChecked(self.look['dye']==k)
        hints={'set':'选一整套，再切换分类自由搭配。', 'top':'披风、腰带和手套会随战衣一起穿脱。',
               'pants':'裤子和鞋子可以分开搭配。', 'shoes':'拖动左侧人物，看看鞋子的侧面。',
               'eyes':'戴上面罩会收起刘海，摘下后恢复发型。', 'extra':'配饰可与任意造型搭配。',
               'saved':'点选已收藏的造型即可试穿。', 'hair':'发色  ·  '+self.store.dyes[self.look['dye']][0]}
        self.hint.setText(hints[self.tab])

    def choose(self,key,code):
        if key=='set':self.look=self.store.outfits[code]['look'].copy()
        elif key=='saved':self.look=self.store.saved[code]['look'].copy()
        else:
            self.look[key]=code
            if key=='hair' and self.look['eyes']=='bat':
                self.look['eyes']='none'
        self.mark()
        self.change()

    def shuffle(self):
        self.look={k:random.choice(list(v)) for k,v in self.store.items.items()}
        self.look['dye']=random.choice(list(self.store.dyes))
        self.mark()
        self.change()

    def change(self,*args):
        self.raw=''
        self.star.setEnabled(False)
        self.apply_btn.setEnabled(False)
        self.token=next(TOKENS)
        self.timer.start(65)
        self.notice.setText('正在试穿…')

    def request_preview(self):
        self.ctl.send({'cmd':'wardrobe','look':self.look.copy(),'preview':self.token,
                       'angle':self.angle.value()})

    def on_event(self,ev):
        if ev.get('event')=='wardrobe_error':
            self.notice.setText('这件暂时无法试穿，请选择其他款式')
        if ev.get('event')!='fitting' or ev.get('id')!=self.token:
            return
        pic=png_from_bytes(ev.get('png'))
        if pic.isNull():
            self.notice.setText('试衣镜暂时无法加载，请重新选择')
            return
        self.raw=ev['png']
        self.mirror.pic=pic
        self.mirror.update()
        self.star.setEnabled(True)
        self.apply_btn.setEnabled(True)
        self.notice.setText('拖动人物可转身，取消会还原之前的穿着')

    def _write(self,current,saved):
        try:
            self.store.write(current,saved)
            return True
        except OSError:
            QMessageBox.warning(self,'无法保存','衣柜数据没能写入，请检查文件夹权限或磁盘空间。')
            return False

    def favourite(self):
        if not self.raw:return
        name,ok=QInputDialog.getText(self,'收藏搭配','给这套搭配起个名字',text='我的搭配 '+str(len(self.store.saved)+1))
        if ok and name.strip():self.save_favourite(name.strip()[:32])

    def save_favourite(self,name):
        if not self.raw:return
        if name in self.store.saved and QMessageBox.question(self,'替换收藏','已经有同名搭配，要替换它吗？')!=QMessageBox.Yes:return
        saved={k:v for k,v in self.store.saved.items() if v['look']!=self.look}
        buffer=QBuffer()
        buffer.open(QIODevice.WriteOnly)
        self.mirror.pic.scaledToHeight(230,Qt.SmoothTransformation).save(buffer,'PNG')
        preview=base64.b64encode(bytes(buffer.data())).decode('ascii')
        saved[name]={'look':self.look.copy(),'preview':preview}
        if self._write(self.store.current,saved):
            self.switch('saved')
            self.notice.setText('已收藏这套搭配')

    def delete_favourite(self):
        selected=next((k for k,b in self.tiles.items() if b.isChecked()),None)
        if self.tab!='saved' or selected is None:return
        if QMessageBox.question(self,'删除收藏','要移除这套收藏吗？当前穿着会保留。')!=QMessageBox.Yes:return
        saved=self.store.saved.copy()
        del saved[selected]
        if self._write(self.store.current,saved):
            self.switch('saved')
            self.notice.setText('已移除收藏')

    def commit(self):
        if self.raw and self._write(self.look,self.store.saved):self.accept()

    def _finish(self,*args):
        self.timer.stop()
        self.ctl.eventSig.disconnect(self.on_event)
        self.ctl.send({'cmd':'close_fitting'})
        self.ctl.send({'cmd':'wardrobe','look':self.store.current.copy()})
        self.deleteLater()
