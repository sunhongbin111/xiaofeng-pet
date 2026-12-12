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

try:
    from app_paths import data as _data, log as _log
except Exception:
    _data = lambda n: os.path.join(HERE, n)
    _log = lambda n: os.path.join(HERE, n)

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
    saluteSig = Signal(str)      # 敬礼应答（只有这里喊 99412）
    attentionSig = Signal(str)   # 立正（不喊）
    workSig = Signal(bool)       # 执行任务时切工作动画
    sleepSig = Signal(bool)      # 睡觉指令，参数=是不是从工作中被打断
    signSleepSig = Signal(str)   # 签到干完 -> 说这句 -> 进睡觉动画


def main():
    no_engine = '--no-engine' in sys.argv

    # 单实例：重复双击不会再开一个
    from PySide6.QtCore import QLockFile
    lock = QLockFile(_data('.pet.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    cfg = engine_mod.load_config()
    pet = PetWindow(engine=None, cfg=cfg)
    bridge = Bridge()

    # 开播监控独立进程：桌宠关掉它也继续每分钟记一笔，统计才准
    def _ensure_monitor():
        try:
            sys.path.insert(0, os.path.join(HERE, 'core'))
            import live_monitor
            if live_monitor.alive():
                return
            import subprocess
            exe = os.path.join(HERE, 'runtime', 'xiaofengpet.exe')
            if not os.path.exists(exe):
                exe = os.path.join(HERE, 'runtime', 'pythonw.exe')
            subprocess.Popen([exe,
                              os.path.join(HERE, 'core', 'live_monitor.py')],
                             cwd=HERE, creationflags=0x08000000)   # CREATE_NO_WINDOW
        except Exception as e:
            print('[monitor] 启动失败', e)

    from PySide6.QtCore import QTimer as _QT
    _QT.singleShot(8000, _ensure_monitor)
    _mon = _QT()
    _mon.setInterval(45000)          # 监控挂了 45 秒内自己补起来
    _mon.timeout.connect(_ensure_monitor)
    _mon.start()

    bridge.saySig.connect(lambda text, mood, ms: pet.say(text, mood, ms))
    bridge.liveSig.connect(lambda name: (
        pet.say(f'{name} 开播了！', 'shout', 12000),
        cfg.get('notify', {}).get('voice', True) and speak(f'{name}开播了，快去看')
    ))
    bridge.redpacketSig.connect(lambda t: pet.set_mood('hongbao', 2500))
    bridge.pausedSig.connect(lambda p: pet.say('停手了' if p else '继续工作', 'wave', 3000))
    bridge.saluteSig.connect(lambda t: pet.salute(t))
    bridge.attentionSig.connect(lambda t: pet.attention(t))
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

        # 引擎常驻，菜单里的「粉丝团签到（钱包）」才能用；
        # 但 app.enabled=false 时绝不 start()，不会自己跑任何 App 任务
        eng = engine_mod.Engine(on_event=on_event)
        pet.engine = eng
        if cfg.get('app', {}).get('enabled', False):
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
                    with open(_log('app.log'), 'a', encoding='utf-8') as f:
                        f.write(line + '\n')
                except Exception:
                    pass
                print(line, flush=True)

            def _wake():
                # 被叫到先立正（不喊 99412），然后安静等命令
                bridge.attentionSig.emit('我在')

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
                elif cmd == 'salute':
                    # 只有「敬礼」才喊 99412；被叫名字只是立正
                    bridge.saluteSig.emit('99412，到！')
                elif cmd == 'sign':
                    # 「签到」这句话由 voice.replies 已经播过了，别再说一遍
                    if not eng:
                        bridge.saySig.emit('应用宝签到已经停了，用开播榜里的直播间签到', 'sleep', 5000)
                        return
                    import time as _t
                    if _t.time() - _said['at'] > 3:
                        bridge.saySig.emit('小疯去干活了！', 'attention', 4000)
                    if eng:
                        eng.run_once('sign')
                elif cmd == 'live':
                    if not eng:
                        bridge.saySig.emit('应用宝巡检已经停了，开播榜会自己看', 'sleep', 5000)
                        return
                    bridge.saySig.emit('收到，去巡开播', 'attention', 4000)
                    if eng:
                        eng.run_once('live')
                elif cmd == 'watch':
                    if not eng:
                        bridge.saySig.emit('应用宝看播已经停了，用开播榜里的签到', 'sleep', 5000)
                        return
                    bridge.saySig.emit('收到，去看播', 'attention', 4000)
                    if eng:
                        eng.run_once('watch')
                elif cmd == 'hangout':
                    if not eng:
                        bridge.saySig.emit('应用宝挂机已经停了', 'sleep', 5000)
                        return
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
            try:
                voice.set_paused(not bool(vcfg.get('mic', True)))   # 上次关掉的，这次还是关着
                voice.set_sensitivity(vcfg.get('mic_level', 2))
            except Exception:
                pass
            voice.start()
            pet.voice = voice
        except Exception as e:
            print('[voice] 启动失败：', e)

    icon_path = os.path.join(HERE, 'assets', 'frames', 'idle.png')
    app_icon_path = os.path.join(HERE, 'assets', 'icon.ico')
    if os.path.exists(app_icon_path):
        icon = QIcon(app_icon_path)
        app.setWindowIcon(icon)          # 任务栏、Alt+Tab 都用这张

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
    tm.addAction('开/关 直播间签到', lambda: guild.toggle_sign_from_menu())
    if eng:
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