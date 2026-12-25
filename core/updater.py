# -*- coding: utf-8 -*-
"""从发布仓库拉版本信息，只覆盖代码，不动数据和登录态

version.json 放在仓库根目录，长这样：
{
  "version": "1.0.1",
  "notes": "修了签到识别",
  "code": "code-v1.0.1.zip",
  "sha256": "..."
}
code 可以是仓库里的相对路径（走镜像源），也可以是完整 URL（GitHub Release）。
包里只认 main.py / VERSION / core/ / tools/，其余一概不覆盖。

检查更新只在用户点右键「检查更新 vX」时手动触发；覆盖前把旧文件备份到
data/updates/backup-<时间>/，单个文件先写 .xfnew 再 os.replace，
即使中途失败也不会留下写了一半的 .py。
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    from .app_paths import data as _data
except Exception:
    try:
        from app_paths import data as _data
    except Exception:
        _data = lambda n: os.path.join(ROOT, n)
VERSION_FILE = os.path.join(ROOT, 'VERSION')
CONFIG_FILE = _data('config.json')

MAX_ZIP_UNCOMPRESSED = 120 * 1024 * 1024  # 代码包解压后上限，防 zip 炸弹


def _version_file(root=None):
    return os.path.join(root, 'VERSION') if root else VERSION_FILE


def local_version(root=None):
    try:
        with open(_version_file(root), 'r', encoding='utf-8') as f:
            return f.read().strip() or '0.0.0'
    except Exception:
        return '0.0.0'


def _update_cfg():
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return (json.load(f) or {}).get('update', {}) or {}
    except Exception:
        return {}


def _cfg_part(cfg):
    """允许传整份 config，也允许直接传 update 段"""
    if cfg is None:
        return _update_cfg()
    if not isinstance(cfg, dict):
        return {}
    if isinstance(cfg.get('update'), dict):
        return cfg.get('update') or {}
    return cfg


def _bases(cfg):
    """按顺序试：自定义 base / 国内镜像 → Gitee → GitHub raw/代理 → jsDelivr

    配置示例：
      "update": {
        "repo": "sunhongbin111/xiaofeng-pet",
        "branch": "main",
        "gitee": "shb123001/xiaofeng-pet-mirror",
        "mirrors": ["https://example.com/xiaofeng"]
      }
    """
    cfg = _cfg_part(cfg)
    repo = (cfg.get('repo') or '').strip().strip('/')
    branch = (cfg.get('branch') or 'main').strip() or 'main'
    out = []

    def add(u):
        u = str(u or '').strip().rstrip('/')
        if u and u not in out:
            out.append(u)

    # 1) 自己填的完整 base，可以是对象存储、Gitee Pages 等任意静态地址
    for u in (cfg.get('base'), cfg.get('mirror')):
        if isinstance(u, (list, tuple)):
            for x in u:
                add(x)
        else:
            add(u)
    for u in (cfg.get('mirrors') or []):
        add(u)

    # 2) Gitee 仓库（国内，不需要 GitHub）
    gitee = (cfg.get('gitee') or '').strip().strip('/')
    if gitee:
        add(f'https://gitee.com/{gitee}/raw/{branch}')

    # 3) GitHub 线路：国内代理放前面，raw / jsDelivr 作为最后兜底（直连在部分网络会卡很久）
    if repo:
        raw = f'https://raw.githubusercontent.com/{repo}/{branch}'
        for proxy in ('https://gh-proxy.org/', 'https://gh-proxy.com/', 'https://ghproxy.net/'):
            add(proxy + raw)
        add(raw)
        add(f'https://cdn.jsdelivr.net/gh/{repo}@{branch}')
    return out


def _get(url, timeout=8):
    req = urllib.request.Request(url, headers={'User-Agent': 'XiaoFengPet-updater'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _vt(v):
    out = []
    for p in re.split(r'[._+\-]', str(v)):
        m = re.match(r'\d+', p)
        out.append(int(m.group()) if m else 0)
    return tuple(out)


def check(cfg=None):
    """查有没有新版：返回 {ok, version, current, notes, code, sha256, base, newer} 或 {ok:False, reason}"""
    upd = _cfg_part(cfg)
    bases = _bases(upd)
    if not bases:
        return {'ok': False,
                'reason': '还没配更新源：在 data/config.json 的 update.repo 或 update.gitee 里填仓库名'}
    last = ''
    best = None
    cur = local_version()
    cur_v = _vt(cur)

    # 先查国内可用线路，raw GitHub / jsDelivr 放最后兜底。Gitee 镜像可能滞后：
    # 旧于本地的版本不能当成“已是最新”，要继续往后面的线路找。
    def slow_base(base):
        return ('raw.githubusercontent.com' in base or 'cdn.jsdelivr.net' in base)

    for group in ([b for b in bases if not slow_base(b)],
                  [b for b in bases if slow_base(b)]):
        for base in group:
            try:
                data = json.loads(_get(base + '/version.json').decode('utf-8'))
                remote = str(data.get('version') or '').strip()
                if not remote:
                    raise ValueError('version.json 里没有 version')
                info = {'ok': True, 'version': remote, 'current': cur,
                        'notes': str(data.get('notes') or '').strip(),
                        'code': str(data.get('code') or f'code-v{remote}.zip'),
                        'sha256': str(data.get('sha256') or '').strip(),
                        'base': base, 'newer': _vt(remote) > cur_v}
                if info['newer']:
                    return info
                if best is None or _vt(remote) > _vt(best['version']):
                    best = info
            except Exception as e:
                last = f'{type(e).__name__}: {e}'
        if best:
            if _vt(best['version']) >= cur_v:
                return best
            # 国内线路都正常返回但最高版本仍比本地旧：别再去卡直连 GitHub。
            return {'ok': False,
                    'reason': f'更新源版本比当前旧（{best["version"]} < {cur}），可能镜像还没同步'}
    return {'ok': False, 'reason': f'连不上更新源（{last}）'}


def download(info, dest_dir=None):
    """下代码包；dest_dir 为空时放系统临时目录。返回 zip 路径"""
    base = info.get('base') or ''
    code = str(info.get('code') or '').strip()
    if not code:
        raise RuntimeError('version.json 里没写 code')
    url = code if code.startswith('http') else base + '/' + code.lstrip('/')
    data = _get(url, timeout=90)
    if len(data) > MAX_ZIP_UNCOMPRESSED:
        raise RuntimeError('下载的代码包过大')
    sha = (info.get('sha256') or '').lower()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError('下载的包和校验值对不上，可能被截断')
    if not data.startswith(b'PK'):
        raise RuntimeError('下载的不是 zip 代码包')
    if dest_dir:
        os.makedirs(dest_dir, exist_ok=True)
        ver = re.sub(r'[^0-9A-Za-z._-]+', '_', str(info.get('version') or 'tmp'))
        path = os.path.join(dest_dir, f'code-v{ver}-{int(time.time())}.zip')
        with open(path, 'wb') as f:
            f.write(data)
        return path
    fd, path = tempfile.mkstemp(prefix='pet_update_', suffix='.zip')
    os.close(fd)
    with open(path, 'wb') as f:
        f.write(data)
    return path


def _safe_targets(names, prefix):
    """只挑代码文件：main.py / VERSION / core/** / tools/**"""
    out = []
    for n in names:
        rel = n[len(prefix):] if prefix and n.startswith(prefix) else n
        if not rel or rel.endswith('/'):
            continue
        rel = rel.replace('\\', '/')
        parts = rel.split('/')
        if rel.startswith('/') or '..' in parts or ':' in parts[0]:
            raise RuntimeError(f'包里有可疑路径：{n}')
        # 代码更新不能把受保护模块的源码重新带回编译版旁边。
        if os.path.isfile(os.path.join(ROOT, 'module-lock.json')):
            # Optional code and native libraries come only from the matching module bundle.
            if rel.startswith(('core/', 'tools/')) and rel not in {
                    'core/app_paths.py', 'core/tts.py', 'core/pet_ui.py', 'core/ui_theme.py',
                    'core/updater.py', 'core/module_store.py', 'core/module_system.py', 'core/module_ui.py',
                    'core/window_pin.py'}:
                continue
        if os.path.isfile(os.path.join(ROOT, 'core', '_guild_files.pyd')):
            if rel.lower() in {
                    'core/guild_ui.py', 'core/web_guild.py', 'core/cloud_api.py', 'core/anchor_seed.json',
                    'core/guild_ui.pyd', 'core/web_guild.pyd', 'core/cloud_api.pyd', 'core/_guild_files.pyd',
                    'core/secure_assets.py'}:
                continue
        if rel in ('main.py', 'VERSION', '小疯桌宠.exe', 'runtime/xiaofengpet.exe') \
                or rel.startswith('core/') or rel.startswith('tools/'):
            out.append((n, rel))
    return out


def _updates_dir():
    return os.path.join(os.path.dirname(CONFIG_FILE), 'updates')


def apply_zip(path, root=None, backup=True):
    """把代码覆盖进程序目录，返回覆盖的文件数。数据、runtime、登录态都不碰。

    root 默认程序根目录；测试时可指向临时目录。
    """
    root = root or ROOT
    with zipfile.ZipFile(path) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if not infos:
            raise RuntimeError('包里是空的')
        total = sum(max(0, int(i.file_size or 0)) for i in infos)
        if total > MAX_ZIP_UNCOMPRESSED:
            raise RuntimeError('代码包解压后过大，已拒绝')
        names = [i.filename.replace('\\', '/') for i in infos]
        tops = {n.split('/')[0] for n in names}
        prefix = ''
        if len(tops) == 1:
            t = next(iter(tops))
            if t not in ('main.py', 'core', 'tools', 'VERSION', 'assets') \
                    and all(n.startswith(t + '/') for n in names):
                prefix = t + '/'
        targets = _safe_targets(names, prefix)
        if not any(rel == 'main.py' for _, rel in targets):
            raise RuntimeError('包里没有 main.py，不像代码包')

        backup_dir = ''
        if backup:
            try:
                stamp = time.strftime('%Y%m%d-%H%M%S')
                backup_dir = os.path.join(_updates_dir(), f'backup-{stamp}')
                os.makedirs(backup_dir, exist_ok=True)
            except Exception:
                backup_dir = ''
        done = []
        by_name = {i.filename.replace('\\', '/'): i for i in infos}
        try:
            for n, rel in targets:
                dst = os.path.join(root, rel.replace('/', os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if backup_dir and os.path.isfile(dst):
                    bp = os.path.join(backup_dir, rel.replace('/', os.sep))
                    os.makedirs(os.path.dirname(bp), exist_ok=True)
                    try:
                        shutil.copy2(dst, bp)
                    except Exception:
                        pass
                tmp = dst + '.xfnew'
                with z.open(by_name[n]) as src, open(tmp, 'wb') as out:
                    shutil.copyfileobj(src, out, 64 * 1024)
                os.replace(tmp, dst)
                done.append(dst)
        except Exception:
            for dst in done:
                try:
                    if os.path.exists(dst + '.xfnew'):
                        os.remove(dst + '.xfnew')
                except Exception:
                    pass
            raise
        return len(targets)


def restart():
    """用启动器重新拉起桌宠（当前进程由调用方退出）"""
    exe = os.path.join(ROOT, '小疯桌宠.exe')
    flags = 0x08000000 if os.name == 'nt' else 0
    try:
        if os.path.exists(exe):
            subprocess.Popen([exe], cwd=ROOT, creationflags=flags)
        else:
            subprocess.Popen([sys.executable, 'main.py'], cwd=ROOT, creationflags=flags)
        return True
    except Exception:
        return False
