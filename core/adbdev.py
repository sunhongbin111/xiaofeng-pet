# -*- coding: utf-8 -*-
"""真机后端：用 ADB 截图 + 模拟点击，替代应用宝容器。

对外接口与 dywin 保持一致，robot.py 不需要区分设备。
坐标一律按"设计基准" 777x1332 传入，内部换算成真机像素。
"""
import io, os, subprocess, time
from PIL import Image
from dywin import looks_blank  # noqa: F401  复用同一套白屏判定

IS_ADB = True
PKG = 'com.ss.android.ugc.aweme'      # 抖音
DW, DH = 777, 1332                    # 设计基准（与应用宝窗口一致）

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADB = os.path.join(HERE, 'tools', 'platform-tools', 'adb.exe')
if not os.path.isfile(ADB):
    ADB = 'adb'
try:
    from app_paths import SHOT_DIR
except Exception:
    SHOT_DIR = os.path.join(HERE, 'shots')

SERIAL = ''
_real = None          # 真机截图尺寸 (w, h)


# ------------------------------------------------------------------ 底层
def _adb(args, timeout=25, raw=False):
    cmd = [ADB] + (['-s', SERIAL] if SERIAL else []) + list(args)
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except Exception:
        return b'' if raw else ''
    return p.stdout if raw else p.stdout.decode('utf-8', 'ignore')


def devices():
    out = _adb(['devices'])
    devs = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split('\t')
        if len(parts) >= 2 and parts[1].strip() == 'device':
            devs.append(parts[0])
    return devs


def connected():
    """返回可用序列号；没有设备返回 None。"""
    global SERIAL
    ds = devices()
    if not ds:
        return None
    if SERIAL not in ds:
        SERIAL = ds[0]
        _adb(['shell', 'svc', 'power', 'stayon', 'true'])
    return SERIAL


def _size():
    global _real
    if _real:
        return _real
    w = h = 0
    for line in _adb(['shell', 'wm', 'size']).splitlines():
        if line.lower().startswith('physical size') and 'x' in line:
            try:
                a, b = line.split(':')[1].strip().split('x')
                w, h = int(a), int(b)
            except Exception:
                pass
    _real = (w or 1080, h or 2400)
    return _real


def current_activity():
    out = _adb(['shell', 'dumpsys', 'activity', 'activities'])
    for line in out.splitlines():
        if 'mResumedActivity' in line or 'topResumedActivity' in line:
            return line.strip()
    return ''


def front_is_douyin():
    return PKG in current_activity()


# ------------------------------------------------------------------ 兼容接口
def _pids(name):
    return []


def find_douyin_window():
    return 'adb' if connected() else None


def find_store_window(log=None, allow_iconic=False):
    return find_douyin_window()


def _ensure(hwnd):
    if connected() and front_is_douyin():
        return 'adb'
    return ensure_app_ready()


def ensure_app_ready(log=print):
    """真机上把抖音拉到前台，返回伪句柄 'adb'。"""
    if not connected():
        log('[!] 手机没连上（adb devices 是空的），插线并允许 USB 调试')
        return None
    if front_is_douyin():
        return 'adb'
    log('[.] 抖音不在前台，拉起来')
    _adb(['shell', 'monkey', '-p', PKG, '-c', 'android.intent.category.LAUNCHER', '1'], timeout=40)
    for _ in range(10):
        time.sleep(1.2)
        if front_is_douyin():
            return 'adb'
    log('[!] 启动抖音失败，手机上手动点一下抖音')
    return None


def capture(hwnd=None, path=None):
    """截图并缩放到设计基准 777x1332，这样所有标定坐标原样可用。"""
    global _real
    png = _adb(['exec-out', 'screencap', '-p'], raw=True)
    if not png:
        if path:
            Image.new('RGB', (DW, DH), 'white').save(path)
        return Image.new('RGB', (DW, DH), 'white')
    img = Image.open(io.BytesIO(png)).convert('RGB')
    _real = img.size
    img = img.resize((DW, DH), Image.LANCZOS)
    if path:
        img.save(path)
    return img


def shot(tag='now'):
    path = os.path.join(SHOT_DIR, f'adb_{tag}.png')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    capture(None, path)
    return path


def click(hwnd, x, y, hold_ms=50, double=False):
    rw, rh = _size()
    rx, ry = int(round(x * rw / DW)), int(round(y * rh / DH))
    _adb(['shell', 'input', 'tap', str(rx), str(ry)])
    if double:
        time.sleep(0.09)
        _adb(['shell', 'input', 'tap', str(rx), str(ry)])


def swipe(hwnd, x1, y1, x2, y2, dur=0.35, steps=18):
    rw, rh = _size()
    p = lambda a, b: (int(round(a * rw / DW)), int(round(b * rh / DH)))
    ax, ay = p(x1, y1)
    bx, by = p(x2, y2)
    _adb(['shell', 'input', 'swipe', str(ax), str(ay), str(bx), str(by), str(int(dur * 1000))])


def input_text(hwnd, text, delay=0.06, backspace=0):
    for _ in range(backspace):
        _adb(['shell', 'input', 'keyevent', '67'])
    safe = text.replace(' ', '%s').replace('"', '\\"')
    _adb(['shell', 'input', 'text', safe])


def back(hwnd=None, wait=1.2):
    _adb(['shell', 'input', 'keyevent', '4'])
    time.sleep(wait)


def activate_window(hwnd):
    pass


def bring_visible(hwnd, x=100, y=60):
    pass


def restore_offscreen(hwnd, x=-4000, y=80):
    pass


def minimize(hwnd):
    pass


def restore_onscreen(hwnd):
    pass


def set_background(hwnd, flag=True, log=print):
    pass
