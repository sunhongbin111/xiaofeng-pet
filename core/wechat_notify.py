# -*- coding: utf-8 -*-
"""主播开播 -> 微信群通知（微信 PC 4.x，走界面自动化）

为什么要碰界面：微信 PC 没有对外的发消息接口，网页版也早就关了；
只能在已经登录的微信窗口里搜索群、把话打进输入框、回车发出去。

安全线：
- 只认「群名完全一致」的搜索结果，不点第一条碰运气；
- 发之前 OCR 群标题复核，认不出来就放弃，绝不乱发；
- 有权限就点真正的「所有人」提及，没有就退化成纯文本「@所有人」；
- 默认关着，只有右键菜单打开、且主播在名单里才发。
"""
import os
import re
import time

import win32api
import win32con
import win32gui

import wechat_lib as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOT_DIR = os.path.join(ROOT, 'shots')


def _log(msg):
    try:
        import datetime
        line = f'[{datetime.datetime.now():%H:%M:%S}] [群通知] {msg}'
        with open(os.path.join(ROOT, 'app.log'), 'a', encoding='utf-8') as f:
            f.write(line + '\n')
        print(line, flush=True)
    except Exception:
        pass


def _shot(img, name):
    try:
        os.makedirs(SHOT_DIR, exist_ok=True)
        p = os.path.join(SHOT_DIR, name)
        img.save(p)
        return p
    except Exception:
        return ''


def _ocr_zoom(img, box, scale=2, min_score=0.4):
    """放大后 OCR，小字号（群标题/名单）才认得出来；坐标已换算回整张截图"""
    x1, y1, x2, y2 = box
    crop = img.crop(box)
    crop = crop.resize((crop.width * scale, crop.height * scale))
    hits = []
    for text, cx, cy, sc in W.ocr_items(crop):
        if sc < min_score:
            continue
        hits.append((text, x1 + cx / scale, y1 + cy / scale, sc))
    return hits


def _find(hits, needle, exact=True):
    needle = W.norm(needle)
    out = []
    for text, cx, cy, sc in hits:
        t = W.norm(text)
        if (t == needle) if exact else (needle in t):
            out.append((text, cx, cy, sc))
    return out


def available():
    hwnd, rect = W.find_window()
    return bool(hwnd)


def send_group(group, text, keyword=None, dry_run=False, shot_prefix='wechat_group', mention=True):
    """在微信里给指定群发一条消息。

    group: 群名（必须和微信里完全一致）
    text:  正文（不含 @所有人；是否真提及由函数自己判断）
    返回 dict: ok / reason / shot / mentioned
    """
    hwnd, rect = W.find_window()
    if not hwnd:
        return {'ok': False, 'reason': '微信没开（找不到微信窗口）'}
    was_visible = bool(win32gui.IsWindowVisible(hwnd))
    prev = win32gui.GetForegroundWindow()
    if not W.activate(hwnd):
        return {'ok': False, 'reason': '微信窗口没能切到前台，这次不发'}
    orig_rect = win32gui.GetWindowRect(hwnd)
    L0, T0, R0, B0 = orig_rect
    resized = False
    rect0 = orig_rect
    if (R0 - L0) < 900 or (B0 - T0) < 620:      # 窗口被拖窄时坐标全会错位，先临时拉回来
        W.set_rect(hwnd, (L0, T0, L0 + 1200, T0 + 800))
        rect0 = win32gui.GetWindowRect(hwnd)
        resized = True
        W.activate(hwnd)                         # 拉宽后重新激活，等它重绘完再点
        time.sleep(0.6)
        rect0 = win32gui.GetWindowRect(hwnd)
    L, T, R, B = rect0
    Wd, Ht = R - L, B - T
    try:
        # 1) 搜索并打开群（点搜索结果里文字完全一致的那一行）
        W.click(L + int(Wd * 0.20), T + int(Ht * 0.064))
        W.hotkey(win32con.VK_CONTROL, ord('A'))
        W.hotkey(win32con.VK_DELETE)
        W.paste(keyword or group)
        time.sleep(1.3)
        img = W.shot(rect)
        _shot(img, f'{shot_prefix}_search.png')
        hits = _ocr_zoom(img, (60, 70, 470, 470), scale=1)
        exact = _find(hits, group, exact=True)
        if not exact:
            near = [h for h in hits if W.norm(group)[:3] in W.norm(h[0])]
            return {'ok': False, 'reason': f'搜不到群「{group}」',
                    'reason_detail': [h[0] for h in near]}
        _, cx, cy, _ = exact[0]
        W.click(L + cx, T + cy, pause=1.3)

        # 2) 复核群标题：认不出来就不发
        img = W.shot(rect)
        _shot(img, f'{shot_prefix}_open.png')
        header = _ocr_zoom(img, (460, 25, 1050, 100), scale=2)
        if not _find(header, group, exact=False):
            return {'ok': False, 'reason': '打开的群标题对不上，已放弃',
                    'reason_detail': [h[0] for h in header[:6]]}

        # 3) 输入框里准备内容
        W.click(L + int(Wd * 0.55), T + Ht - 95)
        W.clear_input()
        mentioned = False
        if mention:
            W.type_at()
            time.sleep(0.8)
            img = W.shot(rect)
            pop = _ocr_zoom(img, (380, Ht - 330, 820, Ht - 150), scale=2)
            all_hit = [h for h in pop if '所有人' in W.norm(h[0])]
            if all_hit:
                _, ax, ay, _ = all_hit[0]
                W.click(L + ax, T + ay, pause=0.5)
                mentioned = True
                W.paste(' ' + text)
            else:
                # 这个号在群里没有 @所有人 权限：退化成纯文本，别空发
                win32api.keybd_event(win32con.VK_ESCAPE, 0, 0, 0)
                win32api.keybd_event(win32con.VK_ESCAPE, 0, win32con.KEYEVENTF_KEYUP, 0)
                time.sleep(0.2)
                W.clear_input()
                W.paste('@所有人 ' + text)
        else:
            W.paste(text)
        time.sleep(0.4)
        img = W.shot(rect)
        shot = _shot(img, f'{shot_prefix}_filled.png')
        if dry_run:
            W.clear_input()
            return {'ok': True, 'reason': '预览模式，没有发出去', 'shot': shot,
                    'mentioned': mentioned}

        # 4) 发送并确认输入框清空
        win32api.keybd_event(win32con.VK_RETURN, 0, 0, 0)
        win32api.keybd_event(win32con.VK_RETURN, 0, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(1.0)
        img2 = W.shot(rect)
        _shot(img2, f'{shot_prefix}_sent.png')
        log_hits = _ocr_zoom(img2, (460, 100, R - L - 20, Ht - 130), scale=1, min_score=0.35)
        left = [h[0] for h in log_hits if text[:4] in W.norm(h[0])]
        return {'ok': True, 'reason': '已发送' if left else '已发送（没回读到消息，可能已发出）',
                'shot': shot, 'mentioned': mentioned}
    except Exception as e:
        return {'ok': False, 'reason': f'出错：{e}'}
    finally:
        try:
            if resized:                          # 还回用户原来的窗口大小
                W.set_rect(hwnd, orig_rect)
        except Exception:
            pass
        try:
            if prev and prev != hwnd and win32gui.IsWindow(prev):
                win32gui.SetForegroundWindow(prev)
        except Exception:
            pass
        if not was_visible:                     # 本来收在托盘里，发完还收回去
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
            except Exception:
                pass

def send_self(text, dry_run=False):
    """给「文件传输助手」发一条（自测通道，无 @）"""
    return send_group('文件传输助手', text, dry_run=dry_run, shot_prefix='test_self', mention=False)
