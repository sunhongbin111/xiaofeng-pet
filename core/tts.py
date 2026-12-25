# -*- coding: utf-8 -*-
"""桌宠的声音：优先用克隆音色（assets/voice 里预生成的 wav），没有就退回 Windows SAPI。

音色来自用户指定的一段视频（梦幻小二哥，11~14 秒），用 F5-TTS 零样本克隆。
新增台词：把句子加进 voice_src/phrases.json，再跑 tools/build_voice.py 即可。
"""
import hashlib
import threading

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICE_DIR = os.path.join(ROOT, 'assets', 'voice')


def key_of(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:16]


def wav_for(text):
    p = os.path.join(VOICE_DIR, key_of(text) + '.wav')
    return p if os.path.exists(p) else None


def _play(path):
    try:
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME)
    except Exception:
        pass


def _sapi(text, rate=0, volume=90):
    try:
        import win32com.client
        v = win32com.client.Dispatch('SAPI.SpVoice')
        v.Rate = rate
        v.Volume = volume
        v.Speak(text)
    except Exception:
        pass


def speak(text, rate=0, volume=90, file=None):
    """file: 指定要播的音频（比如主播名动态拼出来的），不给就按文本查缓存"""
    wav = file or wav_for(text)
    if wav and os.path.exists(wav):
        threading.Thread(target=_play, args=(wav,), daemon=True).start()
    else:
        threading.Thread(target=_sapi, args=(text, rate, volume), daemon=True).start()
