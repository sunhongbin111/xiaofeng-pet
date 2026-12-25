# -*- coding: utf-8 -*-
"""桌宠启动入口（模块化版）

用法：
    python main.py              # 正常启动（基础桌宠 + 已勾选的功能模块）
    python main.py --no-engine  # 只开桌宠，不加载粉丝团签到引擎
    python main.py --2d         # 强制经典 2D 桌宠（不启动 Godot 3D）

模块化约定：
- 本体只保留基础桌宠（2D/3D 显示、拖动、点击互动、动画、功能模块、说明、退出）。
- 功能都在 modules/<id>/ 下，是否显示/运行由 data/config.json 的
  modules.enabled 决定；右键 →「功能模块…」勾选，保存后自动重启生效。
- 轻量包默认启用检查更新，旧配置没有 modules 字段时自动迁移一次，
  保留老用户原本就有的功能，可在功能模块窗口里关掉。
- 后台线程、模块回调都不直接碰控件：统一走 Qt 信号回到主线程。
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'core'))

try:
    from app_paths import data as _data, log as _log
except Exception:
    _data = lambda n: os.path.join(HERE, n)
    _log = lambda n: os.path.join(HERE, n)

from PySide6.QtCore import Qt, QTimer, QObject, Signal, QCoreApplication
from PySide6.QtGui import QIcon, QFont
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu

import app_paths
from pet_ui import PetWindow
from tts import speak
import ui_theme as T
from module_system import PetContext, ModuleManager


class Bridge(QObject):
    """引擎/语音线程 -> 界面主线程 的唯一通道"""
    saySig = Signal(str, str, int)
    liveSig = Signal(str)
    redpacketSig = Signal(str)
    pausedSig = Signal(bool)
    saluteSig = Signal(str)      # 敬礼应答（只有这里喊 99412）
    attentionSig = Signal(str)   # 立正（不喊）
    workSig = Signal(bool)       # 执行任务时切工作动画
    sleepSig = Signal(bool)      # 睡觉指令，参数=是不是从工作中被打断
    signSleepSig = Signal(str)   # 签到干完 -> 说这句 -> 进睡觉动画
    aiActionSig = Signal(str, object)  # AI 工具动作（后台线程 -> 主线程）


def _show_first_run_notice(parent=None):
    """首次启动的一次性来源提醒：只在 data 下留一个标记，之后不再弹。"""
    marker = _data('.security_notice_seen')
    if os.path.exists(marker):
        return
    try:
        from PySide6.QtWidgets import QMessageBox
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        github = 'https://github.com/sunhongbin111/xiaofeng-pet'
        box = QMessageBox(parent)
        box.setWindowTitle('使用前请确认来源')
        box.setIcon(QMessageBox.Warning)
        box.setTextFormat(Qt.PlainText)
        box.setText(
            '小疯桌宠免费使用。3D 模型和狮心会开播榜受到资源保护。\n\n'
            '如果有人二次打包，可能会被植入病毒或恶意程序。\n'
            '请使用者注意软件来源，最好在本人 GitHub 下载。\n\n'
            'GitHub：' + github
        )
        box.setStyleSheet(T.msgbox_qss())
        ok = box.addButton('我已知晓', QMessageBox.AcceptRole)
        gh = box.addButton('打开 GitHub', QMessageBox.ActionRole)
        box.setDefaultButton(ok)
        gh.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(github)))
        try:
            box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        except Exception:
            pass
        box.exec()
    except Exception as e:
        print('[first-run] 提示框显示失败：', e, flush=True)
    try:
        with open(marker, 'w', encoding='utf-8') as f:
            f.write('seen\n')
    except Exception:
        pass


def main():
    no_engine = '--no-engine' in sys.argv

    # 单实例：重复双击不会再开一个
    from PySide6.QtCore import QLockFile
    lock = QLockFile(_data('.pet.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return

    try:
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setFont(QFont('Microsoft YaHei UI', 9))

    cfg = app_paths.load_config()
    # Mount only enabled add-ons before constructing the pet (including the renderer).
    from module_system import prepare_modules
    prepare_modules(cfg)
    pet = PetWindow(engine=None, cfg=cfg)
    bridge = Bridge()
    if '--wardrobe' in sys.argv and pet._3d_on():
        # A restart can restore an open fitting room after the renderer loads its catalogue.
        def open_closet_when_ready(event):
            if event.get('event') == 'ready':
                pet.pet3d.eventSig.disconnect(open_closet_when_ready)
                QTimer.singleShot(0, pet._open_wardrobe)
        pet.pet3d.eventSig.connect(open_closet_when_ready)

    # 第一次启动先提醒用户核对来源；只在 data 下留一个标记，之后不再弹
    QTimer.singleShot(600, lambda: _show_first_run_notice(pet))

    # ---- 界面信号桥：模块（引擎/语音/AI）发出的动作统一走这里回到桌宠
    bridge.saySig.connect(lambda text, mood, ms: pet.say(text, mood, ms))
    bridge.liveSig.connect(lambda name: (
        pet.say(f'{name} 开播了！', 'shout', 12000),
        (cfg.get('notify') or {}).get('voice', True) and speak(f'{name}开播了，快去看')
    ))
    bridge.redpacketSig.connect(lambda t: pet.set_mood('hongbao', 2500))
    bridge.pausedSig.connect(lambda p: pet.say('停手了' if p else '继续工作', 'wave', 3000))
    bridge.saluteSig.connect(lambda t: pet.salute(t))
    bridge.attentionSig.connect(lambda t: pet.attention(t))
    bridge.workSig.connect(lambda on: pet.set_work(on))
    bridge.sleepSig.connect(lambda busy: pet.sleep_now(from_work=busy))
    bridge.signSleepSig.connect(lambda t: pet.sleep_with(t))

    # ---- 模块系统：本体只带基础桌宠，功能模块按 data/config.json 的 modules.enabled 加载
    ctx = PetContext(app, cfg, pet, bridge)
    ctx.no_engine = no_engine
    mgr = ModuleManager(ctx)
    ctx.modules = mgr
    pet.modules = mgr

    mgr.load()          # 扫描 modules/、迁移旧配置、实例化已勾选模块
    mgr.setup_all()     # 创建模块对象/窗口（此时还没显示桌宠）

    pet.show()
    pet.raise_()
    pet.activateWindow()
    mgr.start_all()     # 模块开始跑后台线程/定时器（桌宠窗口已经就绪）

    # ---- 图标 & 系统托盘
    icon_path = os.path.join(HERE, 'assets', 'frames', 'idle.png')
    app_icon_path = os.path.join(HERE, 'assets', 'icon.ico')
    if os.path.exists(app_icon_path):
        icon = QIcon(app_icon_path)
        app.setWindowIcon(icon)          # 任务栏、Alt+Tab 都用这张

    tray = QSystemTrayIcon(QIcon(icon_path), app)
    tray.setToolTip('小疯桌宠')
    tm = QMenu()
    tm.aboutToShow.connect(pet._dismiss_context_menu)
    tm.setStyleSheet(T.menu_qss())
    def refresh_tray():
        tm.clear()
        tm.addAction('显示/隐藏桌宠', lambda: pet.setVisible(not pet.isVisible()))
        if mgr.build_tray(tm):
            tm.addSeparator()
        tm.addAction('功能模块…', pet.open_module_manager)
        tm.addSeparator()
        tm.addAction('退出', app.quit)
    ctx.refresh_tray = refresh_tray
    refresh_tray()
    tray.setContextMenu(tm)
    tray.show()

    QTimer.singleShot(600, lambda: bridge.saySig.emit('我是小疯，右键我可以挑功能模块～', 'wave', 8000))

    code = app.exec()
    try:
        ctx.shutdown()
    except Exception:
        pass
    try:
        lock.unlock()
    except Exception:
        pass

    # 功能模块窗口点「保存并重启」：旧进程释放锁、关掉 3D 窗口后再拉起新进程
    if getattr(ctx, 'restart_requested', False):
        try:
            import time, subprocess
            time.sleep(0.5)
            exe = os.path.join(HERE, 'runtime', 'xiaofengpet.exe')
            if not os.path.exists(exe):
                exe = sys.executable
            subprocess.Popen([exe, os.path.join(HERE, 'main.py')], cwd=HERE,
                             creationflags=0x08000000 if os.name == 'nt' else 0)
        except Exception as e:
            print('[restart] 重启失败：', e, flush=True)
    sys.exit(code)


if __name__ == '__main__':
    main()
