# -*- coding: utf-8 -*-
"""AI 模块共享大脑：AI 聊天与 AI 成长各自独立启用，但共用同一个 AiBrain。

- AI 聊天：ChatDialog（模型对话、AI 设置、工具动作）
- AI 成长：Companion / Growth（本地学习、心情作息、反思日记）

两个模块单独勾选任意一个都能工作；同时启用时共享 brain，
聊天会带上成长摘要，成长反思也沿用同一份 AI 设置。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
if CORE not in sys.path:
    sys.path.insert(0, CORE)

from PySide6.QtCore import QTimer  # noqa: E402


def _on_ai_action(ctx, kind, args=None):
    args = args or {}
    pet = ctx.pet
    if kind == 'pet':
        act = args.get('action')
        if act == 'sleep':
            pet.sleep_now(from_work=False)
        elif act == 'wake':
            if pet.mood == 'sleep':
                pet.wake()
            else:
                pet.say('我醒着呢！', 'wave', 2500)
        elif act in ('wave', 'happy', 'shout', 'attention', 'salute', 'work'):
            pet.demo_anim(act, 2400)
        elif act == 'idle':
            pet.set_mood('idle', force=True)
    elif kind == 'open':
        panel = args.get('panel')
        g = ctx.guild
        if g is None:
            return
        if panel == 'guild':
            g.show_centered()
        elif panel == 'stats':
            g.show_centered()
            QTimer.singleShot(200, g.open_stats)


def get_brain(ctx, log=None):
    """取当前进程共享的 AiBrain；没有就创建一份并挂到 ctx / pet / bridge。"""
    brain = getattr(ctx, 'ai_brain', None)
    if brain is not None:
        return brain
    from ai_brain import AiBrain
    bridge = getattr(ctx, 'bridge', None)
    log = log or (lambda msg: ctx.log(msg))
    brain = AiBrain(
        action_cb=lambda kind, args=None: bridge.aiActionSig.emit(kind, args or {}) if bridge is not None else None,
        log_cb=log,
    )
    if bridge is not None:
        bridge.aiActionSig.connect(lambda kind, args=None: _on_ai_action(ctx, kind, args))
    brain.on_settings_saved = lambda settings: ctx.cfg.update(ai=settings)
    ctx.ai_brain = brain
    try:
        ctx.pet.ai_brain = brain
    except Exception:
        pass
    return brain