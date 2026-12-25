# -*- coding: utf-8 -*-
"""小疯 3D 桌宠控制器（Python 主程序 <-> Godot 4 实时窗口）

主程序还是原来的 PySide6 这一套：托盘、菜单、气泡文字、AI 聊天窗、开播榜、
语音唤醒、签到全都保留；只是把「画小疯」这件事交给 Godot 4 的透明窗口，
通过本机 127.0.0.1 的 TCP 行协议发指令、收鼠标事件。

协议：一行一个 UTF-8 JSON，详见 pet3d/pet.gd 顶部注释。
启动不来会自动回退到原来的 2D 桌宠（Classic PetWindow）。
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QGuiApplication

try:
    from app_paths import data as _data, log as _log
except Exception:
    _ROOT0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _data = lambda n: os.path.join(_ROOT0, 'data', n)
    _log = lambda n: os.path.join(_ROOT0, n)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 2D 动画键 -> 3D 骨肉动画名
CLIP_MAP = {
    'attention': 'Attention', 'salute': 'Salute', 'wave': 'Wave',
    'happy': 'Happy', 'shout': 'Shout', 'hongbao': 'Hongbao',
    'idle': 'Idle', 'work': 'Work', 'sleep': 'Sleep', 'wake': 'Wake',
    'pat': 'Pat', 'angry': 'Angry', 'stretch': 'Stretch',
    'scratch': 'ScratchHead', 'glasses': 'AdjustGlasses',
    'lookshoes': 'LookShoes', 'yawn': 'Yawn', 'jump': 'Jump',
    'sit': 'Sit', 'run': 'Run', 'dragged': 'Dragged',
    # 3D 专属特殊动作（Q版舞蹈，带原创配乐，单次约 19.2 秒）
    'xiaoyemao': 'XiaoyeMao', 'dance': 'XiaoyeMao',
}


def find_godot(p3cfg=None):
    """按优先级找 Godot 4 可执行文件；找不到返回空字符串。"""
    cands = []
    g = (p3cfg or {}).get('godot')
    if g:
        cands.append(g if os.path.isabs(g) else os.path.join(ROOT, g))
    for rel in (
        os.path.join('engine', 'godot', 'Godot_v4.8-stable_win64.exe'),
        os.path.join('dev', '3d_tools', 'godot', 'Godot_v4.8-stable_win64.exe'),
        os.path.join('tools', 'godot', 'Godot_v4.8-stable_win64.exe'),
        os.path.join('runtime', 'godot', 'Godot_v4.8-stable_win64.exe'),
    ):
        cands.append(os.path.join(ROOT, rel))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ''


def _pick_free_port(preferred=17890):
    for p in range(int(preferred), int(preferred) + 12):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(('127.0.0.1', p))
            s.close()
            return p
        except OSError:
            try:
                s.close()
            except Exception:
                pass
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Pet3DController(QObject):
    readySig = Signal()
    failedSig = Signal(str)
    eventSig = Signal(dict)

    def __init__(self, host, p3cfg=None):
        super().__init__(host)
        self.host = host
        self.p3cfg = dict(p3cfg or {})
        self.daily_actions = {}
        self.expressions = {}
        self.wardrobe_ready = False
        self.closet = None
        self.proc = None
        self.sock = None
        self.buf = ''
        self.queue = []
        self.started = False
        self.ready = False
        self.closing = False
        self.failed = False
        self.port = 0
        self.mood = 'idle'
        self.working = False
        self.visible = True
        self._logf = None
        self._log_path = ''
        self._hb_path = _log('pet3d_heartbeat.txt')
        self._hostlog_path = _log('pet3d_host.log')
        self._last_hb = 0.0
        self._lock = threading.Lock()
        # Qt 的屏幕信息只能在主线程里取，启动线程里直接用这两个默认值
        self._default_x = 2900
        self._default_base_y = 1392
        try:
            scr = QGuiApplication.primaryScreen()
            if scr is not None:
                avail = scr.availableGeometry()
                self._default_x = avail.x() + avail.width() - 420 - 64
                self._default_base_y = avail.y() + avail.height()
        except Exception:
            pass
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(80)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()

    # ------------------------------------------------------------ 启动
    def _flog(self, msg):
        try:
            with open(self._hostlog_path, 'a', encoding='utf-8') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + str(msg) + '\n')
        except Exception:
            pass

    def _touch_hb(self):
        try:
            with open(self._hb_path, 'wb') as f:
                f.write(b'1')
            self._last_hb = time.time()
        except Exception:
            pass

    def start(self):
        if self.started or self.closing:
            return
        self.started = True
        self._touch_hb()
        threading.Thread(target=self._boot, daemon=True).start()

    def _boot(self):
        try:
            exe = find_godot(self.p3cfg)
            if not exe:
                self._fail('没找到 Godot 4 主程序（engine/godot/Godot_v4.8-stable_win64.exe）')
                return
            proj = os.path.join(ROOT, 'pet3d')
            if not os.path.isdir(proj):
                self._fail('缺少 pet3d 工程目录')
                return
            sealed = any(os.path.isfile(os.path.join(proj,f)) for f in ('xf_model.gdextension','xf_model.dll'))
            names = ('xiaofeng-v6.glb',) if sealed else ('xiaofeng-v6.glb', 'xiaofeng-v53.glb', 'xiaofeng-v52.glb', 'xiaofeng-v51.glb', 'xiaofeng-v5.glb', 'xiaofeng.glb')
            for name in names:
                glb = os.path.join(ROOT, 'assets', '3d', name)
                if sealed or (not os.path.isfile(glb) and os.path.isfile(glb + '.enc')):
                    glb = glb + '.enc'
                if os.path.isfile(glb):
                    break
            else:
                self._fail('在 assets/3d 中找不到小疯的 3D 模型')
                return
            port = _pick_free_port(self.p3cfg.get('port', 17890))
            self.port = port

            x = self.p3cfg.get('x')
            base_y = self.p3cfg.get('base_y')
            if x is None:
                x = self._default_x
            if base_y is None:
                base_y = self._default_base_y

            try:
                self._log_path = _log('pet3d_godot.log')
                self._logf = open(self._log_path, 'wb')
            except Exception:
                self._logf = None
            args = [
                exe, '--path', proj, '--',
                '--glb', glb,
                '--port', str(port),
                '--x', str(int(x)),
                '--base-y', str(int(base_y)),
                '--heartbeat', self._hb_path,
            ]
            dance_wav = os.path.join(ROOT, 'assets', 'audio', 'xiaoyemao_dance.wav')
            if os.path.isfile(dance_wav):
                args += ['--dance-audio', dance_wav]
            self._flog(f'boot exe={exe} model={os.path.basename(glb)} port={port} x={x} base_y={base_y}')
            cflags = 0x08000000 if os.name == 'nt' else 0   # CREATE_NO_WINDOW
            self.proc = subprocess.Popen(
                args, cwd=ROOT,
                stdout=self._logf if self._logf else subprocess.DEVNULL,
                stderr=subprocess.STDOUT if self._logf else subprocess.DEVNULL,
                creationflags=cflags if os.name == 'nt' else 0,
            )

            deadline = time.time() + 18.0
            sock = None
            while time.time() < deadline and not self.closing:
                if self.proc.poll() is not None:
                    break
                try:
                    sock = socket.create_connection(('127.0.0.1', port), timeout=0.3)
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    sock.setblocking(False)
                    break
                except OSError:
                    time.sleep(0.22)
            if self.closing:
                if sock:
                    try:
                        sock.close()
                    except Exception:
                        pass
                self._terminate_proc()
                return
            if sock is None:
                tail = self._tail_log()
                self._terminate_proc()
                self._fail('3D 窗口没有响应' + ('：' + tail if tail else ''))
                return
            self.sock = sock
            self.ready = True
            self.readySig.emit()
        except Exception as e:
            self._terminate_proc()
            self._fail(str(e))

    def _tail_log(self):
        try:
            with open(self._log_path, 'rb') as f:
                f.seek(0, 2)
                n = f.tell()
                f.seek(max(0, n - 600))
                txt = f.read().decode('utf-8', 'ignore').strip()
            lines = [ln for ln in txt.splitlines() if ln.strip() and 'Godot Engine' not in ln]
            return ' / '.join(lines[-3:])[:260]
        except Exception:
            return ''

    def _fail(self, reason):
        if self.failed or self.closing:
            return
        self.failed = True
        self._flog('fail: ' + str(reason)[:300])
        self.failedSig.emit(str(reason))

    def _terminate_proc(self):
        p = self.proc
        if p is None:
            return
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=1.2)
                except Exception:
                    p.kill()
        except Exception:
            pass
        self.proc = None

    # ------------------------------------------------------------ 主线程轮询
    def _poll(self):
        if self.closing:
            return
        if time.time() - self._last_hb > 1.5:
            self._touch_hb()
        if self.proc is not None and self.ready and self.proc.poll() is not None:
            self._on_closed('3D 窗口已退出')
            return
        if self.sock is None:
            return
        try:
            while True:
                try:
                    chunk = self.sock.recv(65536)
                except BlockingIOError:
                    break
                if not chunk:
                    self._on_closed('3D 窗口连接断开')
                    return
                self.buf += chunk.decode('utf-8', 'ignore')
        except OSError:
            self._on_closed('3D 窗口连接出错')
            return
        while '\n' in self.buf:
            line, self.buf = self.buf.split('\n', 1)
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if isinstance(ev, dict):
                if not self.closing:
                    self._on_event(ev)

    def _on_closed(self, reason):
        if self.closing or self.failed:
            return
        self._flog('closed: ' + str(reason))
        self._terminate_proc()
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.ready = False
        self._fail(reason)

    def _on_event(self, ev):
        t = ev.get('event')
        if t in ('ready', 'wardrobe_ready'):
            self.port = int(ev.get('port', self.port) or self.port)
            self._flog(f'ready port={self.port} event={ev}')
            if ev.get('wardrobe'):
                try:
                    from wardrobe import Closet
                    self.closet = Closet()
                    self.wardrobe_ready = True
                    ctx = getattr(getattr(self.host, 'modules', None), 'ctx', None)
                    if getattr(ctx, 'refresh_tray', None):
                        ctx.refresh_tray()
                    self.send({'cmd': 'wardrobe', 'look': self.closet.current.copy()})
                except (ImportError, OSError, KeyError, ValueError, TypeError) as exc:
                    self._flog(f'wardrobe catalog: {exc}')
            if t == 'wardrobe_ready':
                if not self.wardrobe_ready:
                    self.host.bubble.popup('衣柜加载失败，请检查模块文件。', 4500)
                return
            # Only advertise actions the renderer can play. A V5.2 fallback
            # continues to use the old menus without showing dead entries.
            if ev.get('everyday') and ev.get('expressions'):
                try:
                    with open(os.path.join(ROOT, 'pet3d', 'everyday.json'), encoding='utf-8') as f:
                        book = json.load(f)
                    if len(book['actions']) == ev['everyday'] and len(book['expressions']) == ev['expressions']:
                        self.daily_actions = book['actions']
                        self.expressions = book['expressions']
                        self.set_everyday_auto(self.p3cfg.get('everyday_auto', True))
                except (OSError, KeyError, ValueError, TypeError) as exc:
                    self._flog(f'everyday catalog: {exc}')
            self._flush_queue()
            self.eventSig.emit(ev)
        elif t in ('dressed', 'wardrobe_error', 'fitting'):
            if t != 'fitting':
                self._flog(f'wardrobe {ev}')
            self.eventSig.emit(ev)
        elif t == 'state':
            self.mood = str(ev.get('mood', 'idle') or 'idle')
            self.eventSig.emit(ev)
        elif t == 'closing':
            pass
        elif t in ('drag_end', 'position'):
            try:
                self.host._on_3d_position(int(ev.get('x', 0)), float(ev.get('base_y', 0)))
            except Exception as e:
                print('[3D] 保存位置失败：', e, flush=True)
        elif t == 'context_menu':
            try:
                self.host._on_3d_context_menu(int(ev.get('x', 0)), int(ev.get('y', 0)))
            except Exception as e:
                print('[3D] 弹出菜单失败：', e, flush=True)
        elif t == 'click':
            self.eventSig.emit(ev)

    # ------------------------------------------------------------ 发送
    def _raw_send(self, line):
        if self.sock is None or not self.ready:
            return False
        try:
            self.sock.sendall(line.encode('utf-8'))
            return True
        except OSError:
            return False

    def send(self, obj):
        if self.closing:
            return
        line = json.dumps(obj, ensure_ascii=False) + '\n'
        if not self._raw_send(line):
            with self._lock:
                if len(self.queue) < 120:
                    self.queue.append(line)

    def _flush_queue(self):
        with self._lock:
            items = self.queue
            self.queue = []
        for line in items:
            if not self._raw_send(line):
                with self._lock:
                    self.queue.insert(0, line)
                break

    # ------------------------------------------------------------ 对主程序暴露的接口
    def set_mood(self, mood, hold_ms=0, force=False):
        mood = str(mood or 'idle').lower()
        if mood == 'sleep':
            self.mood = 'sleep'
            self.working = False
            self.send({'cmd': 'sleep', 'on': True})
            return
        if mood == 'work':
            self.set_work(True)
            return
        if mood == 'idle':
            self.mood = 'idle'
            self.send({'cmd': 'mood', 'mood': 'idle', 'force': True})
            return
        if self.mood not in ('sleep', 'work') or force:
            self.mood = mood
        self.send({'cmd': 'mood', 'mood': mood, 'hold_ms': int(hold_ms or 0), 'force': bool(force)})

    def say(self, text, mood='idle', ms=7000):
        mood = str(mood or 'idle').lower()
        ms = int(ms or 5000)
        self.send({'cmd': 'say', 'text': str(text), 'mood': mood, 'ms': ms, 'speech_ms': ms})
        if mood == 'sleep':
            if self.mood != 'work':
                self.mood = 'sleep'
        elif mood in ('idle', ''):
            pass
        elif mood == 'wake':
            if self.mood == 'sleep':
                self.mood = 'wake'
        elif self.mood not in ('work', 'sleep'):
            self.mood = mood

    def say_bubble(self, text, ms=4000):
        self.send({'cmd': 'say_bubble', 'text': str(text), 'ms': int(ms)})

    def set_work(self, on):
        on = bool(on)
        self.working = on
        if on:
            if self.mood != 'sleep':
                self.mood = 'work'
        elif self.mood == 'work':
            self.mood = 'idle'
        self.send({'cmd': 'work', 'on': on})

    def demo_anim(self, key, ms=2200):
        if key in self.daily_actions:
            self.send({'cmd': 'demo', 'anim': key, 'ms': 0})
            return
        key = str(key or 'idle').lower()
        ms = int(ms or 2200)
        if key == 'sleep':
            self.send({'cmd': 'nap', 'ms': ms})
            return
        clip = CLIP_MAP.get(key, key)
        self.send({'cmd': 'demo', 'anim': clip, 'ms': ms})

    def show_expression(self, name):
        if not name or name in self.expressions:
            self.send({'cmd': 'expression', 'name': name})

    def set_everyday_auto(self, enabled):
        self.p3cfg['everyday_auto'] = bool(enabled)
        self.send({'cmd': 'everyday_auto', 'on': bool(enabled)})

    def sleep_now(self, from_work=False, keys=None):
        text = '小疯累了不干活了睡觉去了！' if from_work else '那我睡会儿'
        self.mood = 'sleep'
        self.working = False
        keys = [k for k in (keys or []) if k in CLIP_MAP and k != 'sleep']
        delay = 0
        for k in keys:
            clip = CLIP_MAP.get(k, '')
            if not clip:
                continue
            QTimer.singleShot(delay, lambda c=clip: self.send({'cmd': 'demo', 'anim': c, 'ms': 1400}))
            delay += 1500
        def _do():
            self.send({'cmd': 'say_bubble', 'text': text, 'ms': 6000})
            self.send({'cmd': 'sleep', 'on': True})
        if delay == 0:
            _do()
        else:
            QTimer.singleShot(delay, _do)

    def sleep_with(self, text):
        self.mood = 'sleep'
        self.working = False
        self.send({'cmd': 'sleep', 'on': True})
        self.send({'cmd': 'say_bubble', 'text': str(text), 'ms': 7000})

    def wake(self):
        if self.mood == 'sleep':
            self.mood = 'wake'
            self.send({'cmd': 'wake'})
            self.send({'cmd': 'say_bubble', 'text': '嗯？我醒着呢！', 'ms': 2500})
        else:
            self.send({'cmd': 'wake'})

    def attention(self, text=''):
        self.mood = 'attention'
        self.send({'cmd': 'attention', 'text': str(text or ''), 'ms': 1400})

    def salute(self, text='99412，到！'):
        self.mood = 'salute'
        self.send({'cmd': 'salute', 'text': str(text or ''), 'ms': 3800})

    def hammer_hit(self):
        self.send({'cmd': 'demo', 'anim': 'Angry', 'ms': 1000, 'text': '咚！'})

    def slap_face(self):
        self.send({'cmd': 'demo', 'anim': 'Angry', 'ms': 1000, 'text': '啪！'})

    def _find_hwnd(self):
        """按进程号找 Godot 窗口句柄（Win32），用于真正隐藏/显示桌面窗口"""
        if os.name != 'nt' or self.proc is None:
            return 0
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
            user32.EnumWindows.restype = wintypes.BOOL
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            user32.GetWindowThreadProcessId.restype = wintypes.DWORD
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowTextW.restype = ctypes.c_int
            target = int(self.proc.pid)
            found = []

            @enum_proc
            def _cb(hwnd, _lp):
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == target:
                    buf = ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(hwnd, buf, 256)
                    if buf.value.startswith('XiaoFeng 3D Pet'):
                        found.append(hwnd)
                        return False
                return True

            user32.EnumWindows(_cb, 0)
            return found[0] if found else 0
        except Exception:
            return 0

    def set_visible(self, on):
        self.visible = bool(on)
        if os.name == 'nt':
            hwnd = self._find_hwnd()
            if hwnd:
                try:
                    import ctypes
                    from ctypes import wintypes
                    u32 = ctypes.windll.user32
                    u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
                    u32.ShowWindow.restype = wintypes.BOOL
                    u32.ShowWindow(hwnd, 4 if self.visible else 0)  # SW_SHOWNOACTIVATE / SW_HIDE
                    return
                except Exception:
                    pass
        self.send({'cmd': 'visible', 'on': self.visible})

    def set_position(self, x=None, base_y=None):
        d = {'cmd': 'set_pos'}
        if x is not None:
            d['x'] = int(x)
        if base_y is not None:
            d['base_y'] = float(base_y)
        self.send(d)

    def shutdown(self):
        if self.closing:
            return
        self.closing = True
        self.setParent(None)
        self._flog('shutdown')
        try:
            self._poll_timer.stop()
        except Exception:
            pass
        try:
            if self.sock is not None:
                self._raw_send(json.dumps({'cmd': 'quit'}) + '\n')
        except Exception:
            pass
        try:
            if self.sock is not None:
                self.sock.close()
        except Exception:
            pass
        self.sock = None
        self.ready = False
        p = self.proc
        if p is not None:
            try:
                p.wait(timeout=0.6)
            except Exception:
                try:
                    p.terminate()
                except Exception:
                    pass
        self.proc = None
        try:
            if self._logf:
                self._logf.close()
        except Exception:
            pass
        self._logf = None
