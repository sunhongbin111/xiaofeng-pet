# -*- coding: utf-8 -*-
"""疯少人气票助手模块：从桌宠「功能模块」菜单打开人气票悬浮窗控制台。"""
import ctypes
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORKSPACE = os.path.dirname(os.path.dirname(ROOT))
CORE = os.path.join(ROOT, 'core')
if CORE not in sys.path:
    sys.path.insert(0, CORE)

APP_TITLE = '疯少人气票助手'
EXE_NAME = '疯少人气票助手-1.5.0-便携版.exe'


def _candidates():
    home = os.path.expanduser('~')
    return [
        os.path.join(ROOT, 'data', 'ticket_helper', '疯少人气票助手.exe'),
        os.path.join(ROOT, 'data', 'ticket_helper', EXE_NAME),
        os.path.join(ROOT, '模块', EXE_NAME),
        os.path.join(ROOT, 'assets', 'apps', EXE_NAME),
        os.path.join(home, 'Desktop', EXE_NAME),
        os.path.join(WORKSPACE, '2026-12-17', 'new-chat-1', 'release', EXE_NAME),
    ]


def _find_exe():
    for path in _candidates():
        if os.path.isfile(path):
            return path
    return None


def _focus_existing():
    """把已在运行的疯少人气票助手窗口（优先控制台）提到前台；没有窗口则返回 False。"""
    try:
        user32 = ctypes.windll.user32
        found = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def cb(hwnd, _lparam):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                title = buf.value
                if APP_TITLE in title and ('控制台' in title or '悬浮窗' in title):
                    found.append((hwnd, title))
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        if not found:
            return False
        target = next((h for h, t in found if '控制台' in t), found[0][0])
        user32.ShowWindow(target, 9)  # SW_RESTORE
        try:
            user32.SetForegroundWindow(target)
        except Exception:
            pass
        return True
    except Exception:
        return False


class TicketHelperModule:
    id = 'ticket_helper'

    def __init__(self, ctx):
        self.ctx = ctx

    def open(self):
        if _focus_existing():
            return
        exe = _find_exe()
        if not exe:
            self.ctx.log('[ticket_helper] 没找到疯少人气票助手可执行文件')
            try:
                self.ctx.say('没找到疯少人气票助手，请确认 data/ticket_helper 里有程序文件', 'sad', 7000)
            except Exception:
                pass
            return
        try:
            flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True, creationflags=flags)
            self.ctx.log(f'[ticket_helper] 已启动疯少人气票助手：{exe}')
        except Exception as exc:
            self.ctx.log(f'[ticket_helper] 启动失败：{exc}')
            try:
                self.ctx.say(f'人气票助手启动失败：{exc}', 'sad', 6000)
            except Exception:
                pass

    def build_menu(self, menu):
        menu.addAction('疯少人气票助手…', self.open)
        return True

    def build_tray(self, menu):
        return self.build_menu(menu)

    def stop(self):
        pass


def create(ctx):
    return TicketHelperModule(ctx)