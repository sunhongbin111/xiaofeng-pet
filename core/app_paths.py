# -*- coding: utf-8 -*-
"""统一路径：程序根、数据、日志、截图、备份

目录约定（安装版和开发版一致）：
  data/     运行数据（config.json、state.json、lionheart.json、live_stats.json、登录档案）
  logs/     运行日志（app.log、monitor.log）
  docs/     说明文档与截图
  scripts/  启动/安装等脚本
  backup/   手工备份
"""
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, 'data')
LOG_DIR = os.path.join(ROOT, 'logs')
DOCS_DIR = os.path.join(ROOT, 'docs')
SHOT_DIR = os.path.join(DOCS_DIR, 'screenshots')
BACKUP_DIR = os.path.join(ROOT, 'backup')
CHROME_DIR = os.path.join(DATA_DIR, 'chrome_profiles')

for _d in (DATA_DIR, LOG_DIR, DOCS_DIR, SHOT_DIR, BACKUP_DIR, CHROME_DIR):
    try:
        os.makedirs(_d, exist_ok=True)
    except Exception:
        pass


def _move_if_missing(src, dst):
    """老版本升级：根目录文件还在、data 里没有时，挪进新目录"""
    try:
        if os.path.exists(src) and not os.path.exists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
    except Exception:
        pass


def _migrate_legacy():
    for _n in ('config.json', 'state.json', 'lionheart.json',
               '.chrome.pid', '.dy_cookies.json', '.pet.lock'):
        _move_if_missing(os.path.join(ROOT, _n), os.path.join(DATA_DIR, _n))
    for _n in ('app.log',):
        _move_if_missing(os.path.join(ROOT, _n), os.path.join(LOG_DIR, _n))
    for _old, _new in (('.chrome_dy', os.path.join(CHROME_DIR, 'chrome')),
                       ('.edge_dy', os.path.join(CHROME_DIR, 'edge')),
                       ('shots', SHOT_DIR),
                       ('voice_env', os.path.join(ROOT, 'dev', 'voice_env')),
                       ('voice_src', os.path.join(ROOT, 'dev', 'voice_src'))):
        _move_if_missing(os.path.join(ROOT, _old), _new)


_migrate_legacy()


def data(name):
    return os.path.join(DATA_DIR, name)


def load_config():
    with open(data('config.json'), encoding='utf-8-sig') as fp:
        return json.load(fp)


def save_config(cfg):
    """The desktop, updater and module manager need no OCR engine to save settings."""
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix='.config-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fp:
            json.dump(cfg, fp, ensure_ascii=False, indent=2)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp, data('config.json'))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def log(name):
    return os.path.join(LOG_DIR, name)


def shot(name=''):
    return os.path.join(SHOT_DIR, name) if name else SHOT_DIR


def backup(name=''):
    return os.path.join(BACKUP_DIR, name) if name else BACKUP_DIR
