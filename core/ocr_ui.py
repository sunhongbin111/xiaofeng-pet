# -*- coding: utf-8 -*-
"""基于 OCR 的界面驱动：识文字 -> 后台点击"""
import os, time, re, difflib
import numpy as np
from rapidocr_onnxruntime import RapidOCR
import dywin

_ocr = None


def _engine():
    global _ocr
    if _ocr is None:
        _ocr = RapidOCR()
    return _ocr


class Screen:
    def __init__(self, img, items):
        self.img = img
        self.items = items          # [(text, cx, cy, score, box)]

    def texts(self):
        return [i[0] for i in self.items]

    def find(self, keyword, min_score=0.5, exclude=()):
        """精确包含匹配，返回 [(cx,cy,text)]"""
        out = []
        for text, cx, cy, sc, box in self.items:
            if sc is not None and isinstance(sc, float) and sc < min_score:
                continue
            if keyword in text and not any(e in text for e in exclude):
                out.append((cx, cy, text))
        return out

    def find_fuzzy(self, keyword, threshold=0.6, min_score=0.4):
        out = []
        for text, cx, cy, sc, box in self.items:
            if sc is not None and isinstance(sc, float) and sc < min_score:
                continue
            if keyword in text or difflib.SequenceMatcher(None, keyword, text).ratio() >= threshold:
                out.append((cx, cy, text))
        return out

    def has(self, keyword):
        return len(self.find(keyword)) > 0

    def find_re(self, pattern):
        out = []
        for text, cx, cy, sc, box in self.items:
            if re.search(pattern, text):
                out.append((cx, cy, text))
        return out


def read(img):
    arr = np.array(img.convert('RGB'))[:, :, ::-1]  # BGR
    res, _ = _engine()(arr)
    items = []
    for box, txt, score in (res or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        cx = int((min(xs) + max(xs)) / 2); cy = int((min(ys) + max(ys)) / 2)
        try:
            sc = float(score)
        except Exception:
            sc = 1.0
        items.append((txt, cx, cy, sc, box))
    return Screen(img, items)


def grab(hwnd=None):
    if hwnd is None:
        w = dywin.find_douyin_window()
        if not w:
            return None, None
        hwnd = w[0]
    try:
        img = dywin.capture(hwnd)
    except Exception:
        # 抖音窗口中途被关掉/换了句柄：别抛异常把整轮任务崩掉，交给调用方按"抓不到"处理
        return hwnd, None
    return hwnd, read(img)


def tap(hwnd, x, y):
    dywin.click(hwnd, x, y)


def tap_text(hwnd, keyword, wait=1.6, index=0, exclude=(), offset=(0, 0)):
    """识别关键字并点击，成功返回 True"""
    _, scr = grab(hwnd)
    if scr is None:
        return False
    hits = scr.find(keyword, exclude=exclude)
    if not hits:
        return False
    hits.sort(key=lambda h: h[1])
    x, y, _ = hits[min(index, len(hits) - 1)]
    tap(hwnd, x + offset[0], y + offset[1])
    time.sleep(wait)
    return True


def back(hwnd):
    tap(hwnd, 45, 52)
    time.sleep(1.2)


def dump(scr, limit=60):
    for text, cx, cy, sc, box in scr.items[:limit]:
        print(f'  {text!r:40s} ({cx},{cy}) {sc}')