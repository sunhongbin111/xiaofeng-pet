# -*- coding: utf-8 -*-
"""小疯桌宠 · 功能模块框架

模块放在 <ROOT>/modules/<id>/ 目录：
  module.json   清单：id / name / version / category / order / description / requires / entry
  module.py     入口：create(ctx) 返回模块实例；可选 stop_when_disabled(ctx) 在模块被关闭时
                清理它以前留下的常驻内容

配置 data/config.json：
  "modules": {"enabled": ["guild", "voice", ...]}

规则：
- 桌宠本体只保留基础能力（2D/3D 显示、拖动、点击互动、动画、说明、退出）。
- 轻量包自带检查更新，右键「功能模块…」选择其他需要的功能。
- 旧版配置没有 modules 字段时，自动按旧开关迁移一次，默认保留老用户原本就有的功能。
- 模块窗口里勾选/取消，切换后即时生效。
- 轻量包按 module-lock.json 校验模块版本，仅把启用的模块依赖加入运行环境。
"""
import importlib.util
import json
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES_DIR = os.path.join(ROOT, 'modules')

# 旧模块 id → 新拆分后的模块 id（老配置里的 'ai' 自动迁移成「AI 聊天 + AI 成长」）
LEGACY_ALIASES = {
    'ai': ('ai_chat', 'ai_growth'),
}
# 模块配置结构版本：2 起把原先内置的「小疯衣柜」迁进模块系统，老用户自动补勾 wardrobe
MODULES_SCHEMA = 2

import app_paths as _engine
from pathlib import Path

LOCK = Path(ROOT, 'module-lock.json')
_dll_handles = []


def prepare_modules(cfg, *, startup=True):
    """Only the small distribution has module-local code and native libraries."""
    from module_store import locked_catalog, resume_removals
    if startup:
        resume_removals(MODULES_DIR, (cfg.get("modules") or {}).get("enabled") or [])
    if not LOCK.is_file():
        return
    rows = locked_catalog(LOCK)
    available = {r['id']: r for r in rows}
    prefs = cfg.get('modules') or {}
    requested = set(prefs.get('enabled') or [])
    ready = set()
    def mount(mid, stack):
        if mid in ready:
            return True
        if mid not in available or mid in stack:
            return False
        folder = Path(MODULES_DIR, mid)
        row = available[mid]
        manifest = _load_json(folder/'module.json')
        if (not isinstance(manifest,dict) or manifest.get('build') != row['build'] or manifest.get('id') != mid
                or manifest.get('entry') != row['entry']
                or not (folder/row['entry']).is_file()):
            return False
        if mid == 'guild' and not (folder/'site/PySide6/QtWebEngineProcess.exe').is_file():
            return False
        if not all(mount(dep, stack | {mid}) for dep in row.get('requires', [])):
            return False
        for sub in ('core', 'site', 'tools'):
            p = folder/sub
            if p.is_dir() and str(p) not in sys.path:
                sys.path.insert(1, str(p))
        if mid == 'guild':
            import PySide6
            qt = folder/'site/PySide6'
            if str(qt) not in PySide6.__path__:
                PySide6.__path__.append(str(qt))
            base_qt = os.path.dirname(PySide6.__file__)
            if os.name == 'nt' and not _dll_handles:
                for path in (base_qt, str(qt)):
                    _dll_handles.append(os.add_dll_directory(path))
            if str(qt) not in os.environ.get('PATH', '').split(os.pathsep):
                os.environ['PATH'] = os.pathsep.join((str(qt), base_qt, os.environ.get('PATH', '')))
            os.environ['QTWEBENGINEPROCESS_PATH'] = str(qt/'QtWebEngineProcess.exe')
            os.environ['QTWEBENGINE_RESOURCES_PATH'] = str(qt/'resources')
            os.environ['QTWEBENGINE_LOCALES_PATH'] = str(qt/'translations/qtwebengine_locales')
        ready.add(mid)
        return True
    for mid in sorted(requested):
        mount(mid, set())
    # The original configuration is retained for full and development builds.
    cfg.setdefault('pet3d', {})['enabled'] = 'pet3d' in ready
    os.environ['XF_WARDROBE_DIR'] = (str(Path(MODULES_DIR, 'wardrobe/assets/3d/wardrobe'))
                                     if 'wardrobe' in ready else '')


def _load_json(path, default=None):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


class PetContext:
    """交给模块使用的主程序上下文：桌宠窗口、配置、信号桥、日志和常用动作"""

    def __init__(self, app, cfg, pet, bridge=None):
        self.app = app
        self.cfg = cfg
        self.pet = pet
        self.bridge = bridge
        self.modules = None
        self.engine = None          # fansclub 模块创建后挂到这里
        self.guild = None           # guild 模块创建后挂到这里
        self.ai_brain = None
        self.no_engine = False
        self.restart_requested = False
        self._cleanups = []

    # ---- 日志（写入 logs/app.log 并打印）
    def log(self, msg):
        import datetime
        line = f'[{datetime.datetime.now():%H:%M:%S}] {msg}'
        try:
            from app_paths import log as _log
            with open(_log('app.log'), 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        except Exception:
            pass
        try:
            print(line, flush=True)
        except Exception:
            pass

    # ---- 常用动作
    def say(self, text, mood='idle', ms=7000):
        try:
            self.pet.say(str(text), mood, int(ms))
        except Exception:
            pass

    def speak(self, text):
        try:
            from tts import speak
            speak(str(text))
        except Exception:
            pass

    def on_cleanup(self, fn):
        if callable(fn):
            self._cleanups.append(fn)

    def request_restart(self):
        self.restart_requested = True
        try:
            self.app.quit()
        except Exception:
            pass

    def shutdown(self):
        if self.modules is not None:
            try:
                self.modules.shutdown()
            except Exception:
                pass
        for fn in reversed(self._cleanups):
            try:
                fn()
            except Exception:
                pass
        self._cleanups = []


class ModuleManager:
    def __init__(self, ctx):
        self.ctx = ctx
        self.manifests = {}       # id -> manifest dict（含 _dir/_entry）
        self.instances = {}       # id -> module instance
        self.enabled = []         # 本次启动启用的模块 id（按 order 排好）
        self.errors = {}          # id -> 错误文本
        self._ui = None
        self.modules_dir = MODULES_DIR

    # ---------------------------------------------------------- 发现
    def scan(self):
        self.manifests = {}
        base_dir = getattr(self, 'modules_dir', MODULES_DIR) or MODULES_DIR
        lock = Path(base_dir).parent/'module-lock.json'
        locked = None
        if lock.is_file():
            from module_store import locked_catalog
            locked = {m['id']: m for m in locked_catalog(lock)}
        if not os.path.isdir(base_dir):
            return []
        for name in sorted(os.listdir(base_dir)):
            if name.startswith('.'):
                continue  # 下载临时目录 / 备份目录
            d = os.path.join(base_dir, name)
            if not os.path.isdir(d):
                continue
            mf = _load_json(os.path.join(d, 'module.json'), None)
            if not isinstance(mf, dict):
                continue
            mid = str(mf.get('id') or name).strip()
            if mid != name or not mf:
                continue
            if locked is not None and mid != 'updater':
                row = locked.get(mid)
                if (not row or mf.get('build') != row['build'] or mf.get('entry') != row['entry']
                        or not os.path.isfile(os.path.join(d, row['entry']))):
                    continue
                mf['requires'] = row['requires']
            if locked is None and mid == 'wardrobe' and mf.get('build'):
                from module_store import bundled_renderer
                if bundled_renderer():
                    mf['requires'] = [x for x in mf.get('requires', []) if x != 'pet3d']
            mf['id'] = mid
            mf['_dir'] = d
            mf['_entry'] = os.path.join(d, str(mf.get('entry') or 'module.py'))
            self.manifests[mid] = mf
        if locked is not None:
            for mid in list(self.manifests):
                if any(dep not in self.manifests for dep in self.manifests[mid].get('requires', [])):
                    self.manifests.pop(mid)
        return self.sorted_ids()

    def rescan(self):
        """在线安装模块后重新扫描磁盘并返回最新清单（不动已启用状态）"""
        self.scan()
        return self.catalog()

    def sorted_ids(self):
        return sorted(self.manifests.keys(),
                      key=lambda i: (int(self.manifests[i].get('order', 100) or 100),
                                     str(self.manifests[i].get('name') or i)))

    # ---------------------------------------------------------- 配置 / 迁移
    def resolve_enabled(self, save=True):
        """读 cfg['modules']['enabled']；旧配置没有 modules 字段时按旧功能开关迁移一次"""
        cfg = self.ctx.cfg
        mods = cfg.get('modules')
        changed = False
        if not isinstance(mods, dict) or 'enabled' not in mods:
            mods = {'enabled': self._legacy_enabled(), 'version': MODULES_SCHEMA}
            cfg['modules'] = mods
            changed = True
        raw = mods.get('enabled')
        if not isinstance(raw, list):
            raw = []
            mods['enabled'] = raw
            changed = True
        raw_ids = [str(x) for x in raw if str(x)]
        try:
            schema = int(mods.get('version') or 1)
        except Exception:
            schema = 1
        if schema < MODULES_SCHEMA:
            # 老用户的模块列表非空，说明以前就装着内置功能（衣柜原先内置），自动补上 wardrobe；
            # 全新安装默认 enabled=[] 不补，保持只开基础桌宠。
            if raw_ids and 'wardrobe' in self.manifests and 'wardrobe' not in raw_ids:
                raw_ids.append('wardrobe')
            mods['version'] = MODULES_SCHEMA
            changed = True
        out, _ = self.expand_enabled(raw_ids)
        if out != raw_ids:
            mods['enabled'] = out
            changed = True
        if changed and save and _engine is not None:
            try:
                _engine.save_config(cfg)
            except Exception as e:
                self.ctx.log(f'[modules] 保存配置失败：{e}')
        self.enabled = out
        return out

    def _legacy_enabled(self):
        """老版本没有 modules 字段：恢复用户原本就有的功能，避免升级后功能突然消失"""
        cfg = self.ctx.cfg or {}
        got = ['guild', 'fansclub', 'updater']
        if 'wardrobe' in self.manifests:
            got.append('wardrobe')
        if (cfg.get('voice') or {}).get('enabled', True):
            got.append('voice')
        if (cfg.get('ai') or {}).get('enabled', True):
            got.extend(x for x in LEGACY_ALIASES['ai'] if x in self.manifests)
        return got

    def expand_enabled(self, ids):
        """展开旧 id 别名与 depends（requires），按 order 排序，去掉不存在的模块 id"""
        seeds = []
        for i in ids:
            i = str(i)
            if i in self.manifests:
                seeds.append(i)
            elif i in LEGACY_ALIASES:
                seeds.extend(x for x in LEGACY_ALIASES[i] if x in self.manifests)
        wanted = set(seeds)
        changed = True
        while changed:
            changed = False
            for mid in list(wanted):
                for dep in (self.manifests[mid].get('requires') or []):
                    dep = str(dep)
                    if dep in self.manifests and dep not in wanted:
                        wanted.add(dep)
                        changed = True
        return [i for i in self.sorted_ids() if i in wanted], []

    def _ordered(self, ids):
        order, visiting = [], set()
        def visit(mid):
            if mid in order:
                return
            if mid in visiting or mid not in self.manifests:
                raise RuntimeError('模块依赖缺失或循环引用 ' + mid)
            visiting.add(mid)
            for dep in self.manifests[mid].get('requires', []):
                visit(dep)
            visiting.remove(mid)
            order.append(mid)
        for mid in ids:
            visit(mid)
        return order

    def _activate(self, mid):
        inst = self._load_entry(mid).create(self.ctx)
        if inst is None:
            raise RuntimeError('模块初始化失败 ' + mid)
        self.instances[mid] = inst
        try:
            inst.manifest = self.manifests[mid]
        except AttributeError:
            pass
        if mid == 'pet3d':
            self.ctx.pet.switch_renderer(True)
        for phase in ('setup', 'start'):
            hook = getattr(inst, phase, None)
            if hook:
                hook()
        self.errors.pop(mid, None)

    def _deactivate(self, mid):
        inst = self.instances.pop(mid, None)
        if hasattr(inst, 'stop'):
            inst.stop()
        if mid == 'pet3d':
            self.ctx.pet.switch_renderer(False)
        self.errors.pop(mid, None)

    def apply_enabled(self, ids):
        """Apply only the delta, dependencies first on start and last on stop."""
        if getattr(self, '_switching', False):
            raise RuntimeError('正在切换模块，请稍后重试')
        target, _ = self.expand_enabled(ids)
        previous = list(self.enabled)
        before, after = self._ordered(previous), self._ordered(target)
        if previous == target:
            return previous
        cfg = self.ctx.cfg
        old_prefs = dict(cfg.get('modules') or {})
        old_mode = (cfg.get('pet3d') or {}).get('enabled', True)
        started, stopped = [], []
        self._switching = True
        try:
            cfg.setdefault('modules', {})['enabled'] = list(target)
            prepare_modules(cfg, startup=False)
            for mid in after:
                if mid not in previous:
                    started.append(mid)
                    self._activate(mid)
            for mid in reversed(before):
                if mid not in target:
                    stopped.append(mid)
                    self._deactivate(mid)
            self.enabled = self.save_enabled(target)
        except Exception:
            cfg['modules'] = old_prefs
            cfg.setdefault('pet3d', {})['enabled'] = old_mode
            for mid in reversed(started):
                try:
                    self._deactivate(mid)
                except Exception as exc:
                    self.ctx.log(f'清理 {mid} 失败 {exc}')
            prepare_modules(cfg, startup=False)
            for mid in reversed(stopped):
                try:
                    self._activate(mid)
                except Exception as exc:
                    self.errors[mid] = str(exc)
                    self.ctx.log(f'恢复 {mid} 失败 {exc}')
            raise
        finally:
            self._switching = False
            refresh = getattr(self.ctx, 'refresh_tray', None)
            if refresh:
                refresh()
        return self.enabled

    def save_enabled(self, ids):
        """模块窗口点保存：写配置（自动补齐依赖），返回最终启用列表"""
        out, _ = self.expand_enabled(ids)
        cfg = self.ctx.cfg
        cfg.setdefault('modules', {})['enabled'] = list(out)
        if LOCK.is_file():
            cfg['modules']['version'] = MODULES_SCHEMA
            cfg.setdefault('pet3d', {})['enabled'] = 'pet3d' in out
        if _engine is not None:
            try:
                _engine.save_config(cfg)
            except Exception as e:
                self.ctx.log(f'[modules] 保存配置失败：{e}')
                raise
        return out

    # ---------------------------------------------------------- 加载 / 启动
    def _load_entry(self, mid):
        mf = self.manifests[mid]
        path = mf['_entry']
        if not os.path.isfile(path):
            raise RuntimeError('缺少入口文件 ' + os.path.basename(path))
        modname = 'xf_module_' + mid
        if path.lower().endswith('.pyd') and modname in sys.modules:
            return sys.modules[modname]
        spec = importlib.util.spec_from_file_location(modname, path)
        if spec is None or spec.loader is None:
            raise RuntimeError('模块入口无法加载')
        mod = importlib.util.module_from_spec(spec)
        sys.modules[modname] = mod
        mdir = mf['_dir']
        sys.path.insert(0, mdir)
        try:
            spec.loader.exec_module(mod)
        finally:
            try:
                sys.path.remove(mdir)
            except ValueError:
                pass
        return mod

    def load(self):
        self.scan()
        enabled = self.resolve_enabled(save=True)
        # 被关闭的模块如果留下过常驻内容，让模块自己收拾干净
        for mid in self.sorted_ids():
            if mid in enabled:
                continue
            # 只对声明了 stop_when_disabled 的模块执行清理钩子，避免无谓导入被关闭的模块
            try:
                entry = self.manifests[mid].get('_entry') or ''
                if entry.lower().endswith('.pyd'):
                    continue  # Compiled leaderboard has no disabled-state cleanup hook.
                with open(entry, 'r', encoding='utf-8') as f:
                    if 'stop_when_disabled' not in f.read():
                        continue
                mod = self._load_entry(mid)
                hook = getattr(mod, 'stop_when_disabled', None)
                if callable(hook):
                    hook(self.ctx)
            except Exception:
                pass
        for mid in enabled:
            try:
                mod = self._load_entry(mid)
                create = getattr(mod, 'create', None)
                if not callable(create):
                    raise RuntimeError('模块没有 create(ctx)')
                inst = create(self.ctx)
                if inst is None:
                    raise RuntimeError('create(ctx) 返回空')
                try:
                    inst.manifest = self.manifests[mid]
                except Exception:
                    pass
                self.instances[mid] = inst
            except Exception as e:
                self.errors[mid] = f'{type(e).__name__}: {e}'
                self.ctx.log(f'[modules] 模块 {mid} 加载失败：{e}')
                try:
                    traceback.print_exc()
                except Exception:
                    pass
        return self.instances

    def setup_all(self):
        for mid in list(self.instances.keys()):
            inst = self.instances[mid]
            try:
                if hasattr(inst, 'setup'):
                    inst.setup()
            except Exception as e:
                self.errors[mid] = f'setup: {e}'
                self.ctx.log(f'[modules] 模块 {mid} setup 失败：{e}')
                try:
                    traceback.print_exc()
                except Exception:
                    pass

    def start_all(self):
        for mid in list(self.instances.keys()):
            inst = self.instances[mid]
            try:
                if hasattr(inst, 'start'):
                    inst.start()
            except Exception as e:
                self.errors[mid] = f'start: {e}'
                self.ctx.log(f'[modules] 模块 {mid} 启动失败：{e}')
                try:
                    traceback.print_exc()
                except Exception:
                    pass

    def shutdown(self):
        for mid in reversed(list(self.instances.keys())):
            inst = self.instances[mid]
            try:
                if hasattr(inst, 'stop'):
                    inst.stop()
            except Exception as e:
                self.ctx.log(f'[modules] 模块 {mid} 停止失败：{e}')
        self.instances.clear()

    # ---------------------------------------------------------- 菜单
    def build_menu(self, menu):
        """按模块顺序往右键菜单加功能项，模块之间自动插分隔线"""
        added_any = False
        for mid in self.enabled:
            inst = self.instances.get(mid)
            if inst is None:
                continue
            fn = getattr(inst, 'build_menu', None)
            if not callable(fn):
                continue
            before = len(menu.actions())
            try:
                fn(menu)
            except Exception as e:
                self.ctx.log(f'[modules] 模块 {mid} 菜单失败：{e}')
            acts = menu.actions()
            if len(acts) > before:
                if added_any:
                    try:
                        menu.insertSeparator(acts[before])
                    except Exception:
                        pass
                added_any = True
        return added_any

    def build_tray(self, menu):
        added = False
        for mid in self.enabled:
            inst = self.instances.get(mid)
            if inst is None:
                continue
            fn = getattr(inst, 'build_tray', None)
            if not callable(fn):
                continue
            before = len(menu.actions())
            try:
                fn(menu)
            except Exception as e:
                self.ctx.log(f'[modules] 模块 {mid} 托盘菜单失败：{e}')
            if len(menu.actions()) > before:
                added = True
        return added

    # ---------------------------------------------------------- 模块管理窗口
    def catalog(self):
        """模块窗口数据：已安装模块清单 + 当前是否启用 + 加载状态"""
        enabled = set(self.enabled)
        rows = []
        for mid in self.sorted_ids():
            mf = self.manifests[mid]
            rows.append({
                'id': mid,
                'name': str(mf.get('name') or mid),
                'version': str(mf.get('version') or ''),
                'category': str(mf.get('category') or ''),
                'description': str(mf.get('description') or ''),
                'requires': [str(x) for x in (mf.get('requires') or [])],
                'enabled': mid in enabled,
                'installed': True,
                'has_error': mid in self.errors,
                'error': self.errors.get(mid, ''),
                'author': str(mf.get('author') or ''),
            })
        return rows

    def open_ui(self):
        try:
            if self._ui is not None:
                self._ui.show()
                self._ui.raise_()
                self._ui.activateWindow()
                return
        except Exception:
            self._ui = None
        from module_ui import ModuleManagerDialog
        dlg = ModuleManagerDialog(self)
        self._ui = dlg
        dlg.finished.connect(lambda _: setattr(self, '_ui', None))
        dlg.finished.connect(dlg.deleteLater)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
