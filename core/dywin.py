# -*- coding: utf-8 -*-
"""抖音（应用宝 Androws 容器）窗口后台操作核心库 —— 不抢焦点、不动鼠标"""
import os, time, ctypes, subprocess, json, threading
from ctypes import wintypes
import win32gui, win32con, win32ui, win32api, win32process
from PIL import Image

IS_ADB = False
user32 = ctypes.windll.user32
ADB_PATHS = [r'E:\腾讯应用宝\Androws\Application\5.10.8100.6910\adb.exe']
try:
    from app_paths import SHOT_DIR
except Exception:
    SHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'shots')

_PID_CACHE = {}
_PID_CACHE_LOCK = threading.Lock()
_PID_TTL = 1.5
_STATE_CACHE = {'ts': 0.0, 'value': None}


def _pids_tasklist(name):
    # 注意：pythonw 下不开窗口跑 tasklist，否则每查一次都会闪一个黑框（用户会看到"莫名其妙弹窗"）
    try:
        out = subprocess.run(['tasklist', '/FI', f'IMAGENAME eq {name}', '/FO', 'CSV', '/NH'],
                             capture_output=True, text=True, encoding='gbk', errors='ignore',
                             creationflags=0x08000000).stdout
    except Exception:
        return set()
    pids = set()
    for line in out.strip().splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == name.lower():
            try:
                pids.add(int(parts[1]))
            except Exception:
                pass
    return pids


def _pids(name, force=False):
    """按进程名取 PID：psutil 走系统快照，比每次 tasklist 快一个数量级；带短缓存"""
    key = name.lower()
    now = time.time()
    with _PID_CACHE_LOCK:
        hit = _PID_CACHE.get(key)
        if not force and hit and now - hit[1] < _PID_TTL:
            return set(hit[0])
    pids = set()
    try:
        import psutil
        for p in psutil.process_iter(['name']):
            try:
                if (p.info.get('name') or '').lower() == key:
                    pids.add(p.pid)
            except Exception:
                pass
    except Exception:
        pids = _pids_tasklist(name)
    with _PID_CACHE_LOCK:
        _PID_CACHE[key] = (set(pids), now)
    return pids


def find_douyin_window(pids=None):
    """找应用宝里抖音的安卓窗口（Qt 窗口，标题=抖音）
    注意：应用宝自己的主窗口/容器窗口也是 Qt5152QWindowIcon，尺寸也够大，
    以前会把 "Androws" 当成抖音窗口，然后对着应用宝界面乱点。
    这里只认标题含"抖音"，或者竖屏比例（h/w≥1.4）的手机窗口。"""
    if pids is None:
        pids = _pids('Androws.exe')
    if not pids:
        return None
    best = None
    best_score = -1

    def cb(hwnd, _):
        nonlocal best, best_score
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid not in pids:
            return
        title = win32gui.GetWindowText(hwnd)
        cls = win32gui.GetClassName(hwnd)
        r = win32gui.GetWindowRect(hwnd)
        w, h = r[2] - r[0], r[3] - r[1]
        if w < 300 or h < 400:
            return
        if not win32gui.IsWindowVisible(hwnd):
            return
        # 应用宝改版后类名可能变：只要标题写着抖音就认；没标题的退一步看竖屏比例
        if '抖音' in title:
            score = 10
        elif h / max(w, 1) >= 1.4 and (cls.startswith('Qt') or 'Androws' in title or not title):
            score = 5          # 竖屏手机窗口，标题可能还没刷出来
        else:
            return
        if score > best_score:
            best_score = score
            best = (hwnd, title, r, w, h)
    win32gui.EnumWindows(cb, None)
    return best


def app_link_state(force=False):
    """右键菜单/状态用：应用宝进程、抖音窗口、窗口可见，三项都认到才算「已链接」
    结果缓存 1.5 秒，右键不会每次都去扫进程/窗口。"""
    now = time.time()
    cached = _STATE_CACHE.get('value')
    if not force and cached is not None and now - _STATE_CACHE.get('ts', 0) < 1.5:
        return dict(cached)
    try:
        pids = _pids('Androws.exe')
    except Exception:
        pids = set()
    pick = None
    try:
        pick = find_douyin_window(pids)
    except Exception:
        pass
    visible = bool(pick and win32gui.IsWindowVisible(pick[0]))
    value = {'androws': bool(pids), 'douyin': bool(pick), 'visible': visible,
             'linked': bool(pids and pick and visible)}
    _STATE_CACHE['ts'] = now
    _STATE_CACHE['value'] = value
    return dict(value)


def _ensure(hwnd):
    """窗口可能被容器重建，句柄失效时自动重新获取"""
    try:
        if hwnd and win32gui.IsWindow(hwnd):
            return hwnd
    except Exception:
        pass
    w = find_douyin_window()
    return w[0] if w else None


def capture(hwnd, path=None):
    hwnd = _ensure(hwnd)
    if not hwnd:
        raise RuntimeError('抖音窗口不存在')
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    w, h = right - left, bottom - top
    hwndDC = win32gui.GetWindowDC(hwnd)
    mfcDC = win32ui.CreateDCFromHandle(hwndDC)
    saveDC = mfcDC.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(mfcDC, w, h)
    saveDC.SelectObject(bmp)
    ctypes.windll.user32.PrintWindow(hwnd, saveDC.GetSafeHdc(), 2)
    info = bmp.GetInfo()
    bits = bmp.GetBitmapBits(True)
    img = Image.frombuffer('RGB', (info['bmWidth'], info['bmHeight']), bits, 'raw', 'BGRX', 0, 1).copy()
    win32gui.DeleteObject(bmp.GetHandle()); saveDC.DeleteDC(); mfcDC.DeleteDC()
    win32gui.ReleaseDC(hwnd, hwndDC)
    if path:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img.save(path)
    return img


def shot(tag='now'):
    win = find_douyin_window()
    if not win:
        return None
    hwnd = win[0]
    os.makedirs(SHOT_DIR, exist_ok=True)
    p = os.path.join(SHOT_DIR, f'{tag}.png')
    img = capture(hwnd, p)
    return p, img.size


def click(hwnd, x, y, hold_ms=50, double=False):
    hwnd = _ensure(hwnd)
    if not hwnd:
        return False
    lp = win32api.MAKELONG(int(x), int(y))
    user32.PostMessageW(hwnd, win32con.WM_MOUSEMOVE, 0, lp)
    user32.PostMessageW(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
    time.sleep(hold_ms / 1000.0)
    user32.PostMessageW(hwnd, win32con.WM_LBUTTONUP, 0, lp)
    if double:
        time.sleep(0.06)
        user32.PostMessageW(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
        time.sleep(hold_ms / 1000.0)
        user32.PostMessageW(hwnd, win32con.WM_LBUTTONUP, 0, lp)


def swipe(hwnd, x1, y1, x2, y2, dur=0.35, steps=18):
    user32.PostMessageW(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, win32api.MAKELONG(int(x1), int(y1)))
    for i in range(1, steps + 1):
        x = int(x1 + (x2 - x1) * i / steps); y = int(y1 + (y2 - y1) * i / steps)
        user32.PostMessageW(hwnd, win32con.WM_MOUSEMOVE, win32con.MK_LBUTTON, win32api.MAKELONG(x, y))
        time.sleep(dur / steps)
    user32.PostMessageW(hwnd, win32con.WM_LBUTTONUP, 0, win32api.MAKELONG(int(x2), int(y2)))


def input_text(hwnd, text, delay=0.06, backspace=0):
    """往当前焦点输入框打字（WM_CHAR，抖音的 Qt 窗口认这个）。
    backspace: 先按几次退格清空"""
    hwnd = _ensure(hwnd)
    if not hwnd:
        return False
    for _ in range(int(backspace)):
        user32.PostMessageW(hwnd, win32con.WM_KEYDOWN, 0x08, 0)
        user32.PostMessageW(hwnd, win32con.WM_KEYUP, 0x08, 0)
        time.sleep(0.04)
    for ch in str(text):
        user32.PostMessageW(hwnd, win32con.WM_CHAR, ord(ch), 0)
        time.sleep(delay)
    return True


def activate_window(hwnd):
    """把窗口移到屏幕外但仍保持渲染，实现“后台运行不打扰”"""
    user32.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
    user32.SetWindowPos(hwnd, 0, -4000, 0, 0, 0,
                        win32con.SWP_NOSIZE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)


def bring_visible(hwnd, x=100, y=60):
    user32.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
    user32.SetWindowPos(hwnd, 0, x, y, 0, 0,
                        win32con.SWP_NOSIZE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)


def restore_offscreen(hwnd, x=-4000, y=80):
    """把最小化的窗口（比如用户收在任务栏的应用宝）恢复到屏幕外：
    能截图、能后台点击，又不会突然蹦到用户脸上。返回恢复后的窗口矩形。"""
    pl = win32gui.GetWindowPlacement(hwnd)
    rc = pl[4]
    w = rc[2] - rc[0] if rc[2] > rc[0] else 1200
    h = rc[3] - rc[1] if rc[3] > rc[1] else 800
    w = max(w, 900); h = max(h, 600)
    user32.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
    time.sleep(0.5)
    user32.SetWindowPos(hwnd, 0, x, y, w, h,
                        win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW)
    time.sleep(0.9)
    return win32gui.GetWindowRect(hwnd)


def minimize(hwnd):
    """操作完把它还回任务栏，跟用户本来放着的样子一致"""
    try:
        user32.ShowWindow(hwnd, win32con.SW_MINIMIZE)
    except Exception:
        pass


def restore_onscreen(hwnd):
    """恢复正常位置（仍然不抢焦点）：有些显卡/合成器下窗口在屏幕外截出来是白的"""
    pl = win32gui.GetWindowPlacement(hwnd)
    rc = pl[4]
    w = max(rc[2] - rc[0], 900)
    h = max(rc[3] - rc[1], 600)
    x = 0 if rc[0] < -10000 else rc[0]
    y = 0 if rc[1] < -10000 else rc[1]
    user32.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
    time.sleep(0.4)
    user32.SetWindowPos(hwnd, 0, x, y, w, h,
                        win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW)
    time.sleep(0.9)
    return win32gui.GetWindowRect(hwnd)


def back(hwnd, wait=0):
    """按一次返回（ESC 在安卓里就是 BACK）"""
    user32.PostMessageW(hwnd, win32con.WM_KEYDOWN, 0x1B, 0x00010001)
    user32.PostMessageW(hwnd, win32con.WM_KEYUP, 0x1B, 0xC0010001)
    if wait:
        time.sleep(wait)


def looks_blank(img, thresh=8.0):
    """截图是不是一片白/黑（屏幕外截图常见）"""
    try:
        import numpy as np
        a = np.asarray(img.convert('L').resize((80, 50)), dtype='float32')
        return float(a.std()) < thresh
    except Exception:
        return False


def diagnose():
    """签到自检：把应用宝的窗口都列出来、挑中的是哪个、顺手截一张，写进 shots/ 方便排查改版"""
    pids = _pids('Androws.exe')
    wins = []

    def cb(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid not in pids:
                return
            title = win32gui.GetWindowText(hwnd)
            cls = win32gui.GetClassName(hwnd)
            r = win32gui.GetWindowRect(hwnd)
            w, h = r[2] - r[0], r[3] - r[1]
            if not title and not cls.startswith('Qt'):
                return
            wins.append({'hwnd': hwnd, 'title': title, 'cls': cls,
                         'x': r[0], 'y': r[1], 'w': w, 'h': h,
                         'visible': bool(win32gui.IsWindowVisible(hwnd))})
        except Exception:
            pass
    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass

    info = {'when': time.strftime('%Y-%m-%d %H:%M:%S'),
            'androws_running': bool(pids), 'pids': sorted(pids),
            'windows': wins, 'picked': None, 'shot': '', 'error': ''}
    pick = find_douyin_window()
    if pick:
        hwnd, title, rect, w, h = pick
        info['picked'] = {'title': title, 'x': rect[0], 'y': rect[1], 'w': w, 'h': h}
        try:
            os.makedirs(SHOT_DIR, exist_ok=True)
            p = os.path.join(SHOT_DIR, 'sign_check.png')
            capture(hwnd, p)
            info['shot'] = p
        except Exception as e:
            info['error'] = f'截图失败：{e}'
        # 顺手 OCR 一下：能看到「签到 / 粉丝团」这类字样，说明界面识别这条路还通
        try:
            from ocr_ui import grab as _grab
            _, scr = _grab(hwnd)
            if scr:
                kws = ('签到', '粉丝团', '打卡', '我的钱包', '编辑主页', '获赞', '直播')
                info['ocr'] = {k: scr.has(k) for k in kws}
                info['ocr_texts'] = scr.texts()[:40]
        except Exception as e:
            info['ocr_error'] = str(e)
    try:
        os.makedirs(SHOT_DIR, exist_ok=True)
        with open(os.path.join(SHOT_DIR, 'sign_check.txt'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return info