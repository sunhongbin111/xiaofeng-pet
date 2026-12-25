# -*- coding: utf-8 -*-
"""微信 PC（4.x）界面操作的最小封装：找窗口、截图、OCR、真实鼠标键盘"""
import os
import re
import time

import numpy as np
import psutil
import win32api
import win32clipboard
import win32con
import win32gui
import win32process
from PIL import ImageGrab

import ocr_ui

WECHAT_TITLES = ('微信', 'WeChat', 'Weixin')


def find_window():
    """返回微信主窗口 (hwnd, rect)，找不到返回 (0, None)。收进托盘的也算，优先可见的"""
    pids = set()
    for p in psutil.process_iter(['pid', 'name']):
        n = (p.info.get('name') or '').lower()
        if n in ('weixin.exe', 'wechat.exe'):
            pids.add(p.info['pid'])
    found = []

    def cb(hwnd, _):
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid not in pids:
            return
        title = win32gui.GetWindowText(hwnd)
        cls = win32gui.GetClassName(hwnd)
        if cls.startswith('Qt') and title in WECHAT_TITLES:
            r = win32gui.GetWindowRect(hwnd)
            if r[2] - r[0] > 500 and r[3] - r[1] > 400:
                found.append((0 if win32gui.IsWindowVisible(hwnd) else 1, hwnd, r))

    win32gui.EnumWindows(cb, None)
    if not found:
        return 0, None
    found.sort(key=lambda x: x[0])
    _, hwnd, r = found[0]
    return hwnd, r


def show_window(hwnd):
    if not win32gui.IsWindowVisible(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        time.sleep(0.35)


def set_rect(hwnd, rect):
    win32gui.SetWindowPos(hwnd, 0, rect[0], rect[1],
                          rect[2] - rect[0], rect[3] - rect[1],
                          win32con.SWP_NOZORDER)
    time.sleep(0.45)


def activate(hwnd):
    """把微信弄到前台。SetForegroundWindow 经常被系统挡，补 ALT 技巧 + 点标题栏"""
    show_window(hwnd)
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    for _ in range(3):
        if win32gui.GetForegroundWindow() == hwnd:
            time.sleep(0.35)
            return True
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        time.sleep(0.3)
    if win32gui.GetForegroundWindow() != hwnd:
        r = win32gui.GetWindowRect(hwnd)
        click((r[0] + r[2]) / 2, r[1] + 12)
        time.sleep(0.4)
    ok = win32gui.GetForegroundWindow() == hwnd
    time.sleep(0.2)
    return ok


def shot(rect):
    return ImageGrab.grab(bbox=rect, all_screens=True)


def click(x, y, pause=0.25):
    win32api.SetCursorPos((int(x), int(y)))
    time.sleep(0.08)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(pause)


def _key(vk, up=False):
    win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP if up else 0, 0)


def hotkey(*vks, gap=0.05):
    for v in vks:
        _key(v)
        time.sleep(gap)
    for v in reversed(vks):
        _key(v, up=True)
        time.sleep(gap)


def paste(text):
    win32clipboard.OpenClipboard()
    win32clipboard.EmptyClipboard()
    win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
    win32clipboard.CloseClipboard()
    hotkey(win32con.VK_CONTROL, ord('V'))


def type_at():
    """Shift+2 打一个 @（美式键盘布局）"""
    hotkey(win32con.VK_SHIFT, 0x32)


def clear_input():
    hotkey(win32con.VK_CONTROL, ord('A'))
    hotkey(win32con.VK_DELETE)


def norm(s):
    return re.sub(r'\s+', '', s or '')


def ocr_items(img, region=None):
    """region: (left, top, right, bottom) 相对截图；返回 [(text, cx, cy, score)] 绝对截图坐标"""
    crop = img
    ox = oy = 0
    if region:
        ox, oy = region[0], region[1]
        crop = img.crop(region)
    scr = ocr_ui.read(crop)
    out = []
    for text, cx, cy, sc, box in scr.items:
        out.append((text, cx + ox, cy + oy, sc))
    return out


def find_text(img, needle, region=None, exact=False, min_score=0.45):
    needle = norm(needle)
    hits = []
    for text, cx, cy, sc in ocr_items(img, region):
        if sc < min_score:
            continue
        t = norm(text)
        if (t == needle) if exact else (needle in t):
            hits.append((text, cx, cy, sc))
    return hits
