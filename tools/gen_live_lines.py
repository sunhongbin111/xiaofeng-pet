# -*- coding: utf-8 -*-
"""给狮心会名单里的每位主播预生成一句「XXX开播了」（疯少音色）

用法（必须 voice_env 的 python）：
  voice_env\\Scripts\\python.exe tools\\gen_live_lines.py
已生成过的会跳过，可以反复跑。
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'voice_src')
REF_WAV = os.path.join(SRC, 'ref_clean.wav')
REF_TXT = os.path.join(SRC, 'ref_text.txt')
VOICE_DIR = os.path.join(ROOT, 'assets', 'voice')
DATA = os.path.join(ROOT, 'lionheart.json')
INDEX = os.path.join(VOICE_DIR, 'index.json')

sys.path.insert(0, os.path.join(ROOT, 'core'))
import hashlib


def key_of(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:16]


def patch_audio_io():
    import soundfile as sf
    import torch
    import torchaudio

    def _load(path, **kw):
        data, sr = sf.read(str(path), dtype='float32', always_2d=True)
        return torch.from_numpy(data.T), sr

    torchaudio.load = _load


def targets():
    d = json.load(open(DATA, encoding='utf-8'))
    out = []
    for m in d.get('members', []):
        name = m.get('name') or ''
        short = re.sub(r'[（(][^)）]*[)）]', '', name).strip() or name
        if short:
            out.append(f'{short}开播了')
    # 手工补几个常听的
    for extra in ('疯少开播了', '方知圆开播了'):
        if extra not in out:
            out.append(extra)
    return list(dict.fromkeys(out))


def main():
    os.makedirs(VOICE_DIR, exist_ok=True)
    idx = {}
    if os.path.exists(INDEX):
        idx = json.load(open(INDEX, encoding='utf-8'))

    if len(sys.argv) > 1:                      # 只生成指定句子（勾选通知时按需生成）
        todo = [t for t in sys.argv[1:] if t and not os.path.exists(os.path.join(VOICE_DIR, key_of(t) + '.wav'))]
    else:
        todo = [t for t in targets() if not os.path.exists(os.path.join(VOICE_DIR, key_of(t) + '.wav'))]
    print(f'要生成 {len(todo)} 句：{todo}', flush=True)
    if not todo:
        print('都齐了', flush=True)
        return

    with open(REF_TXT, encoding='utf-8') as f:
        ref_text = f.read().strip()
    from f5_tts.api import F5TTS
    patch_audio_io()
    tts = F5TTS(device='cpu')
    print('模型加载完了', flush=True)

    for i, text in enumerate(todo, 1):
        out = os.path.join(VOICE_DIR, key_of(text) + '.wav')
        try:
            tts.infer(ref_file=REF_WAV, ref_text=ref_text, gen_text=text,
                      file_wave=out, nfe_step=32, cfg_strength=2.0,
                      speed=1.0, remove_silence=True)
            idx[key_of(text)] = text
            print(f'[{i}/{len(todo)}] OK {text} {os.path.getsize(out)//1024}KB', flush=True)
        except Exception as e:
            print(f'[{i}/{len(todo)}] 失败 {text}: {type(e).__name__} {e}', flush=True)
        json.dump(idx, open(INDEX, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('DONE', flush=True)


if __name__ == '__main__':
    main()
