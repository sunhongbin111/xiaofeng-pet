# -*- coding: utf-8 -*-
"""检查更新模块：右键菜单显示「检查更新 vX」，点击后走 pet_ui.check_update() 手动检查。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORE = os.path.join(ROOT, 'core')
if CORE not in sys.path:
    sys.path.insert(0, CORE)

from PySide6.QtCore import QObject


class UpdaterModule(QObject):
    id = 'updater'

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    def setup(self):
        pass

    def start(self):
        pass

    def stop(self):
        pass

    def build_menu(self, menu):
        try:
            import updater as _up
            ver = _up.local_version()
        except Exception:
            ver = ''
        menu.addAction(f'检查更新 v{ver}' if ver else '检查更新', self.ctx.pet.check_update)
        return True


def create(ctx):
    return UpdaterModule(ctx)