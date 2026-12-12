# -*- coding: utf-8 -*-
"""从 GitHub 仓库拉版本信息，只覆盖代码，不动数据和登录态

version.json 放在仓库根目录，长这样：
{
  "version": "1.0.1",
  "notes": "修了签到识别",
  "code": "code-v1.0.1.zip",
  "sha256": "..."
}
code 可以是仓库里的相对路径（走 jsDelivr），也可以是完整 URL（GitHub Release）。
包里只认 main.py / VERSION / core/ / tools/，其余一概不覆盖。
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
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


def local_version():
    try:
        with open(VERSION_FILE, 'r', encoding='utf-8') as f:
            return f.read().strip() or '0.0.0'
    except Exception:
        return '0.0.0'


def _update_cfg():
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return (json.load(f) or {}).get('update', {}) or {}
    except Exception:
        return {}


def _bases(cfg):
    """按顺序试：自定义 base / 国内镜像 → jsDelivr → GitHub raw → 加速代理

    配置示例：
      "update": {
        "repo": "sunhongbin111/xiaofeng-pet",
        "branch": "main",
        "gitee": "sunhongbin111/xiaofeng-pet",
        "mirrors": ["https://example.com/xiaofeng"]
      }
    """
    repo = (cfg.get('repo') or '').strip().strip('/')
    branch = (cfg.get('branch') or 'main').strip() or 'main'
    out = []

    def add(u):
        u = str(u or '').strip().rstrip('/')
        if u and u not in out:
            out.append(u)

    # 1) 自己填的完整 base，可以是 Quark/对象存储/Gitee Pages 等任意静态地址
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

    # 3) GitHub 的几条线路：raw/代理优先，jsDelivr 放最后（它有缓存，可能还是旧清单）
    if repo:
        add(f'https://raw.githubusercontent.com/{repo}/{branch}')
        add(f'https://gh-proxy.com/https://raw.githubusercontent.com/{repo}/{branch}')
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


def check():
    """查有没有新版：返回 {ok, version, current, notes, code, sha256, base, newer} 或 {ok:False, reason}"""
    cfg = _update_cfg()
    bases = _bases(cfg)
    if not bases:
        return {'ok': False,
                'reason': '还没配更新源：在 data/config.json 的 update.repo 或 update.gitee 里填仓库名'}
    last = ''
    for base in bases:
        try:
            data = json.loads(_get(base + '/version.json').decode('utf-8'))
            remote = str(data.get('version') or '').strip()
            if not remote:
                raise ValueError('version.json 里没有 version')
            cur = local_version()
            return {'ok': True, 'version': remote, 'current': cur,
                    'notes': str(data.get('notes') or '').strip(),
                    'code': str(data.get('code') or f'code-v{remote}.zip'),
                    'sha256': str(data.get('sha256') or '').strip(),
                    'base': base, 'newer': _vt(remote) > _vt(cur)}
        except Exception as e:
            last = f'{type(e).__name__}: {e}'
    return {'ok': False, 'reason': f'连不上更新源（{last}）'}


def download(info):
    """下代码包到临时文件，返回路径"""
    base = info.get('base') or ''
    code = str(info.get('code') or '').strip()
    if not code:
        raise RuntimeError('version.json 里没写 code')
    url = code if code.startswith('http') else base + '/' + code.lstrip('/')
    data = _get(url, timeout=90)
    sha = (info.get('sha256') or '').lower()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError('下载的包和校验值对不上，可能被截断')
    fd, path = tempfile.mkstemp(prefix='pet_update_', suffix='.zip')
    os.close(fd)
    with open(path, 'wb') as f:
        f.write(data)
    return path


def _safe_targets(names, prefix):
    """只挑代码文件：main.py / VERSION / core/**, tools/**"""
    out = []
    for n in names:
        rel = n[len(prefix):] if prefix and n.startswith(prefix) else n
        if not rel or rel.endswith('/'):
            continue
        parts = rel.split('/')
        if rel.startswith('/') or '..' in parts or ':' in parts[0]:
            raise RuntimeError(f'包里有可疑路径：{n}')
        if rel in ('main.py', 'VERSION', '小疯桌宠.exe', 'runtime/xiaofengpet.exe') \
                or rel.startswith('core/') or rel.startswith('tools/'):
            out.append((n, rel))
    return out


def apply_zip(path):
    """把代码覆盖进程序目录，返回覆盖的文件数。数据、runtime、登录态都不碰"""
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if not n.endswith('/')]
        if not names:
            raise RuntimeError('包里是空的')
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
        for n, rel in targets:
            dst = os.path.join(ROOT, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with z.open(n) as src, open(dst, 'wb') as out:
                while True:
                    chunk = src.read(64 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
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
