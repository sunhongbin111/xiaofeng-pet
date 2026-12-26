# -*- coding: utf-8 -*-
"""梦幻赛程模块：右键打开武神坛赛程/对阵查询窗口。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORE = os.path.join(ROOT, 'core')
if CORE not in sys.path:
    sys.path.insert(0, CORE)


class MhxyMatchModule:
    id = 'mhxy_match'

    def __init__(self, ctx):
        self.ctx = ctx
        self.center = None

    def setup(self):
        try:
            from mhxy_match_ui import MatchCenter
            self.center = MatchCenter(self.ctx)
        except Exception as exc:
            self.ctx.log(f'[modules] 梦幻赛程初始化失败：{exc}')

    def build_menu(self, menu):
        if self.center:
            menu.addAction('梦幻西游资讯…', self.center.open)
            return True
        return False

    def build_tray(self, menu):
        return self.build_menu(menu)

    def stop(self):
        if self.center:
            self.center.stop()
            self.center = None


def create(ctx):
    return MhxyMatchModule(ctx)