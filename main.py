# -*- coding: utf-8 -*-
"""桌宠启动入口

用法：
    python main.py              # 正常启动（桌宠 + 后台任务引擎）
    python main.py --no-engine  # 只开桌宠，不跑任务

注意：任务引擎在独立线程里跑，所有界面更新都通过 Qt 信号回到主线程，
绝不能在引擎线程里直接操作控件（会卡死 UI）。
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'core'))

from PySide6.QtCore import Qt, QTimer, QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu

import engine as engine_mod
from pet_ui import PetWindow
from tts import speak
from guild_ui import GuildWindow


class Bridge(QObject):
    """引擎线程 -> 界面主线程 的唯一通道"""
    saySig = Signal(str, str, int)
    liveSig = Signal(str)
    redpacketSig = Signal(str)
    pausedSig = Signal(bool)
    saluteSig = Signal(str)      # 点名应答（立正敬礼）
    workSig = Signal(bool)       # 执行任务时切工作动画
    sleepSig = Signal(bool)      # 睡觉指令，参数=是不是从工作中被打断
    signSleepSig = Signal(str)   # 签到干完 -> 说这句 -> 进睡觉动画


def main():
    no_engine = '--no-engine' in sys.argv

    # 单实例：重复双击不会再开一个
    from PySide6.QtCore import QLockFile
    lock = QLockFile(os.path.join(HERE, '.pet.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    cfg = engine_mod.load_config()
    pet = PetWindow(engine=None, cfg=cfg)
    bridge = Bridge()

    bridge.saySig.connect(lambda text, mood, ms: pet.say(text, mood, ms))
    bridge.liveSig.connect(lambda name: (
        pet.say(f'{name} 开播了！', 'shout', 12000),
        cfg.get('notify', {}).get('voice', True) and speak(f'{name}开播了，快去看')
    ))
    bridge.redpacketSig.connect(lambda t: pet.set_mood('hongbao', 2500))
    bridge.pausedSig.connect(lambda p: pet.say('停手了' if p else '继续工作', 'wave', 3000))
    bridge.saluteSig.connect(lambda t: pet.salute(t))
    bridge.workSig.connect(lambda on: pet.set_work(on))
    bridge.sleepSig.connect(lambda busy: pet.sleep_now(from_work=busy))
    bridge.signSleepSig.connect(lambda t: pet.sleep_with(t))

    eng = None
    if not no_engine:
        def on_event(kind, payload=None):
            # 这里运行在引擎线程：只发信号，不碰控件
            try:
                if kind == 'say':
                    text, mood = payload
                    bridge.saySig.emit(text, mood, 7000)
                elif kind == 'live':
                    bridge.liveSig.emit(payload)
                elif kind == 'redpacket':
                    bridge.redpacketSig.emit(str(payload))
                elif kind == 'paused':
                    bridge.pausedSig.emit(bool(payload))
                elif kind == 'status':
                    s = str(payload or '')
                    bridge.workSig.emit(bool(s) and s != '待机')
                elif kind == 'sign_done':
                    bridge.signSleepSig.emit(str(payload or '小疯干完了，小疯要去睡觉了'))
                elif kind == 'log':
                    print('[engine]', payload)
            except Exception:
                pass

        eng = engine_mod.Engine(on_event=on_event)
        pet.engine = eng
        eng.start()

    pet.show()
    pet.raise_()
    pet.activateWindow()

    # ------------------------------------------------------------ 语音唤醒
    voice = None
    if cfg.get('voice', {}).get('enabled', True):
        try:
            from voice import Voice
            import datetime

            def _vlog(msg):
                line = f'[{datetime.datetime.now():%H:%M:%S}] {msg}'
                try:
                    with open(os.path.join(HERE, 'app.log'), 'a', encoding='utf-8') as f:
                        f.write(line + '\n')
                except Exception:
                    pass
                print(line, flush=True)

            def _wake():
                # 跟小爱同学一样：只应一声「我在！」，然后安静等命令
                bridge.saluteSig.emit('我在！')

            _said = {'at': 0.0}

            def _say_reply(text):
                """语音回调：用疯少音色说一句 + 气泡同步显示"""
                import time as _t
                _said['at'] = _t.time()
                speak(text)
                bridge.saySig.emit(text, 'attention', 5000)

            def _cmd(cmd):
                if cmd == 'quit':
                    bridge.saySig.emit('那我先歇着，随时喊我', 'sleep', 5000)
                    QTimer.singleShot(1200, app.quit)
                elif cmd == 'pause':
                    # 「暂停」改成真停：当前任务当场掐掉，不再挂着假暂停
                    if eng:
                        eng.hard_stop()
                    bridge.saySig.emit('收到，停手了', 'attention', 3000)
                elif cmd == 'resume':
                    if eng:
                        eng.resume_work()
                    bridge.saySig.emit('收到，继续', 'attention', 3000)
                elif cmd == 'sleep':
                    busy = bool(eng and (getattr(eng, 'busy', False)
                                         or getattr(eng, 'status', '待机') != '待机'))
                    if eng:
                        eng.hard_stop()      # 睡觉=停手，别留个任务在背后偷偷点
                    bridge.sleepSig.emit(busy)
                elif cmd == 'sign':
                    # 「签到」这句话由 voice.replies 已经播过了，别再说一遍
                    import time as _t
                    if _t.time() - _said['at'] > 3:
                        bridge.saySig.emit('小疯去干活了！', 'attention', 4000)
                    if eng:
                        eng.run_once('sign')
                elif cmd == 'live':
                    bridge.saySig.emit('收到，去巡开播', 'attention', 4000)
                    if eng:
                        eng.run_once('live')
                elif cmd == 'watch':
                    bridge.saySig.emit('收到，去看播', 'attention', 4000)
                    if eng:
                        eng.run_once('watch')
                elif cmd == 'hangout':
                    bridge.saySig.emit('收到，去挂着抢福袋', 'attention', 4000)
                    if eng:
                        eng.run_once('hangout')
                else:
                    bridge.saySig.emit('这个我还不会', 'sleep', 3000)

            def _warn(msg):
                bridge.saySig.emit(msg, 'sleep', 8000)

            vcfg = cfg.get('voice', {})
            voice = Voice(on_wake=_wake, on_command=_cmd, on_warning=_warn,
                          on_say=_say_reply,
                          call_names=vcfg.get('call_names'),
                          replies=vcfg.get('replies'),
                          vocab=vcfg.get('vocab'),
                          log=_vlog,
                          device=vcfg.get('device'),
                          model_dir=vcfg.get('model_dir'))
            voice.start()
            pet.voice = voice
        except Exception as e:
            print('[voice] 启动失败：', e)

    icon_path = os.path.join(HERE, 'assets', 'frames', 'idle.png')

    # ---------------- 狮心会开播榜（后台每分钟静默查开播，不碰抖音 App）----------------
    def _guild_live(name, title=''):
        # 「梦幻纷裂（狮心会）」这种，念出来只留「梦幻纷裂」，别把公会名也念了
        import re as _re
        short = _re.sub(r'[（(][^)）]*[)）]', '', name).strip() or name
        text = f'{short}开播了'
        bridge.saySig.emit(text, 'shout', 12000)
        if cfg.get('notify', {}).get('voice', True):
            speak(text)

    guild = GuildWindow(on_live=_guild_live)
    pet.guild = guild

    tray = QSystemTrayIcon(QIcon(icon_path), app)
    tray.setToolTip('抖音桌宠')
    tm = QMenu()
    tm.addAction('显示/隐藏桌宠', lambda: pet.setVisible(not pet.isVisible()))
    tm.addAction('狮心会开播榜', lambda: guild.show_centered())
    if eng:
        tm.addAction('立刻粉丝团签到', lambda: eng.run_once('sign'))
        tm.addAction('开/关 直播间签到', lambda: guild.toggle_sign_from_menu())
        tm.addAction('停止当前任务', lambda: eng and eng.hard_stop())
    tm.addSeparator()
    tm.addAction('退出', app.quit)
    tray.setContextMenu(tm)
    tray.show()

    QTimer.singleShot(600, lambda: bridge.saySig.emit('我是你的抖音管家，右键我看看菜单～', 'wave', 8000))
    code = app.exec()
    lock.unlock()
    sys.exit(code)


if __name__ == '__main__':
    main()