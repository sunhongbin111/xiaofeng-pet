# -*- coding: utf-8 -*-
"""在线模块仓库。轻量版以随包 module-lock.json 固定模块、分片及完整 SHA256。

仅保留开发版对旧格式的兼容。新版下载源的 modules.json 为 schema 2，直接由
受保护的打包目录生成，应用不需要联网就可以浏览本批次可用的模块。

仓库根目录的 modules.json 格式（由 tools/module_pack.py 生成）：
{
  "schema": 1,
  "modules": [
    {
      "id": "weather",
      "name": "天气提醒",
      "version": "1.0.0",
      "category": "工具",
      "order": 70,
      "description": "...",
      "author": "小疯",
      "requires": [],
      "entry": "module.py",
      "download": "module-packages/weather-v1.0.0.zip",
      "sha256": "...",
      "size": 12345
    }
  ]
}
模块 zip 根目录直接是 module.json + module.py；下载地址相对清单所在 base。
清单和安装包复用 update 配置里的更新源（base / gitee / repo 多线路依次尝试）。
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor, as_completed
import zipfile

try:
    from . import updater
except Exception:
    import updater

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES_DIR = os.path.join(ROOT, 'modules')
MODULE_INDEX = 'modules.json'
MAX_MODULE_ZIP = 256 * 1024 * 1024
MAX_MODULE_UNCOMPRESSED = 750 * 1024 * 1024
MAX_MODULE_FILES = 12000
_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,48}$')
_SHA = re.compile('[a-f0-9]{64}')
_INSTALL_LOCK = threading.Lock()
_LOCK = Path(ROOT, 'module-lock.json')
_DEV_INDEX = Path(ROOT, 'dev', 'published-modules.json')


def bundled_renderer():
    return (not _LOCK.is_file() and _DEV_INDEX.is_file()
            and Path(ROOT, 'engine/godot/Godot_v4.8-stable_win64.exe').is_file()
            and Path(ROOT, 'assets/3d/xiaofeng-v6.glb').is_file())


def locked_catalog(path=_LOCK):
    """The local release pins the exact add-ons compatible with this build."""
    raw = json.loads(Path(path).read_text('utf-8'))
    rows = raw['modules']
    if raw.get('schema') != 2 or not isinstance(rows, list):
        raise ValueError('模块清单不兼容，请更新桌宠')
    ids = set()
    for row in rows:
        mid = row['id']
        if (not _ID_RE.fullmatch(mid) or mid in ids or mid == 'updater'
                or row['build'] != raw['build'] or not _SHA.fullmatch(row['sha256'])
                or row['entry'] not in ('module.py', 'xf_module_' + mid + '.pyd')
                or not 0 < row['size'] <= MAX_MODULE_ZIP or not row['parts']
                or sum(p['size'] for p in row['parts']) != row['size']):
            raise ValueError('模块清单格式错误')
        ids.add(mid)
        for part in row['parts']:
            if (not _SHA.fullmatch(part['sha256']) or part['size'] < 1 or
                    not re.fullmatch(r'module-packages/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+', part['file'])
                    or '..' in part['file']):
                raise ValueError('下载分片格式错误')
    if any(dep not in ids for row in rows for dep in row['requires']):
        raise ValueError('模块依赖清单不完整')
    return rows


def describe_size(n):
    return f'{n / 1048576:.1f} MB' if n >= 1048576 else f'{max(1, (n+1023)//1024)} KB'


def _source_ok(url):
    u = urllib.parse.urlsplit(url)
    return bool(u.hostname) and (u.scheme == 'https' or
        (u.scheme == 'http' and u.hostname in ('localhost', '127.0.0.1', '::1')))


class DownloadCancelled(RuntimeError):
    """Raised when an in-flight module download is aborted."""


class DownloadControl:
    """Thread-safe pause/resume controller for one module download task."""

    def __init__(self):
        self._cond = threading.Condition()
        self._paused = False
        self._cancelled = False

    def pause(self):
        with self._cond:
            if not self._cancelled:
                self._paused = True

    def resume(self):
        with self._cond:
            self._paused = False
            self._cond.notify_all()

    def cancel(self):
        with self._cond:
            self._cancelled = True
            self._paused = False
            self._cond.notify_all()

    def is_paused(self):
        with self._cond:
            return self._paused

    def is_cancelled(self):
        with self._cond:
            return self._cancelled

    def wait_if_paused(self):
        with self._cond:
            while self._paused and not self._cancelled:
                self._cond.wait(0.5)
            if self._cancelled:
                raise DownloadCancelled('下载已取消')


def _rate_text(bps):
    bps = int(max(0, bps))
    if bps < 1024:
        return f'{bps} B/s'
    return describe_size(bps) + '/s'


class _DownloadProgress:
    """Aggregate progress from parallel part workers, throttled for the UI."""

    def __init__(self, callback, total, name):
        self.callback = callback
        self.total = max(1, int(total))
        self.name = str(name or '模块')
        self._lock = threading.Lock()
        self._parts = {}
        self._last_emit = 0.0
        self._last_t = time.monotonic()
        self._last_done = 0
        self._speed = 0.0

    def set_part(self, index, written):
        text = ''
        with self._lock:
            self._parts[index] = max(0, int(written))
            done = min(self.total, sum(self._parts.values()))
            now = time.monotonic()
            if self.callback and (done >= self.total or now - self._last_emit >= 0.2):
                dt = now - self._last_t
                if dt > 1.5 or done < self._last_done:
                    self._speed = 0.0
                elif dt > 0:
                    inst = (done - self._last_done) / dt
                    self._speed = inst if self._speed <= 0 else self._speed * 0.65 + inst * 0.35
                self._last_t = now
                self._last_done = done
                self._last_emit = now
                pct = min(99, 100 * done // self.total)
                speed = ('  ·  ' + _rate_text(self._speed)) if self._speed > 0 else ''
                text = '正在下载「%s」 %d%%  ·  %s / %s%s' % (
                    self.name, pct, describe_size(done), describe_size(self.total), speed)
        if text:
            try:
                self.callback(text)
            except RuntimeError:
                pass  # 下载还在后台继续，窗口对象可能已经关闭


def _part_sources(remote, rel, bases, github, api):
    sources = []
    if remote.get('build') and _LOCK.is_file():
        for folder in (Path(ROOT, 'offline-modules'), Path(ROOT).parent / 'online'):
            if (folder / rel).is_file():
                sources.append(folder / rel)
    for base in bases:
        if not base:
            continue
        if base.rstrip('/') == github and remote.get('build'):
            sources.append(api + rel + '?ref=main')
        sources.append(urllib.parse.urljoin(base.rstrip('/') + '/', rel))
    return list(dict.fromkeys(sources))


def _verify_part(path, size, sha):
    try:
        if path.stat().st_size != size:
            return False
        if not sha:
            return True
        with path.open('rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest() == str(sha).lower()
    except OSError:
        return False


def _download_one_part(part, sources, dest, control, on_bytes, api=''):
    """Download one bounded part, resuming from disk after pause or mirror retry."""
    part_size = int(part['size'])
    part_sha = str(part.get('sha256') or '').lower()

    def have():
        try:
            return dest.stat().st_size
        except OSError:
            return 0

    if have() > part_size:
        dest.unlink(missing_ok=True)
    if have() == part_size:
        if _verify_part(dest, part_size, part_sha):
            on_bytes(part_size)
            return
        dest.unlink(missing_ok=True)
    on_bytes(have())
    reason = '没有可用的下载源'

    for source in sources:
        failures = 0
        while True:
            control.wait_if_paused()
            before = have()
            if before > part_size:
                dest.unlink(missing_ok=True)
                before = 0
                on_bytes(0)
            attempt_before = before
            paused = False
            stream = None
            append = False
            try:
                if isinstance(source, Path):
                    stream = source.open('rb')
                    append = before > 0
                    stream.seek(before)
                else:
                    if not _source_ok(source):
                        raise ValueError('请使用 HTTPS 下载源')
                    req = urllib.request.Request(source, headers={'User-Agent': 'XiaoFengPet-modules/2'})
                    if before > 0:
                        req.add_header('Range', 'bytes=%d-' % before)
                    if api and source.startswith(api):
                        req.add_header('Accept', 'application/vnd.github.raw+json')
                    try:
                        stream = urllib.request.urlopen(req, timeout=12)
                    except urllib.error.HTTPError as exc:
                        if exc.code == 416 and before == part_size:
                            stream = None
                            append = True
                        else:
                            raise
                    if stream is not None:
                        if hasattr(stream, 'geturl') and not _source_ok(stream.geturl()):
                            raise ValueError('不安全的下载重定向')
                        if before > 0 and getattr(stream, 'status', 200) == 206:
                            append = True
                        else:
                            append = False
                            before = 0
                            on_bytes(0)
                if stream is not None:
                    with closing(stream):
                        with dest.open('ab' if append else 'wb') as out:
                            read = getattr(stream, 'read1', stream.read)
                            while before < part_size:
                                if control.is_cancelled():
                                    raise DownloadCancelled('下载已取消')
                                if control.is_paused():
                                    paused = True
                                    break
                                try:
                                    chunk = read(min(512 * 1024, part_size - before))
                                except (TimeoutError, socket.timeout, OSError, http.client.HTTPException):
                                    if control.is_paused():
                                        paused = True
                                        break
                                    if control.is_cancelled():
                                        raise DownloadCancelled('下载已取消')
                                    raise
                                if not chunk:
                                    break
                                if before + len(chunk) > part_size:
                                    raise ValueError('下载大小超出清单')
                                out.write(chunk)
                                before += len(chunk)
                                on_bytes(before)
                if control.is_cancelled():
                    raise DownloadCancelled('下载已取消')
                if paused:
                    control.wait_if_paused()
                    continue
                if before == part_size:
                    if _verify_part(dest, part_size, part_sha):
                        return
                    dest.unlink(missing_ok=True)
                    on_bytes(0)
                    raise ValueError('下载校验未通过')
                raise OSError('连接中断')
            except DownloadCancelled:
                raise
            except (OSError, ValueError, http.client.HTTPException) as exc:
                if control.is_cancelled():
                    raise DownloadCancelled('下载已取消')
                if control.is_paused():
                    control.wait_if_paused()
                    continue
                code = getattr(exc, 'code', 0)
                reason = '服务器尚未提供该版本' if code == 404 else (str(exc) or type(exc).__name__)
                failures += 1
                # 没拿到任何字节（例如 503/连接失败）就立刻换下一条线路，不在这条线上空等。
                made_progress = before > attempt_before
                if (isinstance(exc, ValueError) or code in (404, 416)
                        or failures >= 2 or not made_progress):
                    break
                continue
    raise RuntimeError('下载失败，请重试或检查下载源。' + reason)


def _stage_zip_path(mid, remote, modules_dir):
    sha = str(remote.get('sha256') or '').lower()
    token = sha[:16] if _SHA.fullmatch(sha) else 'invalid'
    return Path(modules_dir) / ('.dl-%s-%s.zip' % (mid, token))


def partial_progress(remote, modules_dir=None):
    """返回已落盘的下载进度 (bytes, percent)，用于重启后继续下载。"""
    modules_dir = modules_dir or MODULES_DIR
    mid = str(remote.get('id') or '').strip()
    if not _ID_RE.fullmatch(mid):
        return 0, 0
    expected = int(remote.get('size') or 0)
    if expected <= 0:
        return 0, 0
    stage = _stage_zip_path(mid, remote, modules_dir)
    try:
        if stage.is_file() and stage.stat().st_size == expected:
            return expected, 100
    except OSError:
        pass
    parts = remote.get('parts') or [dict(size=expected)]
    done = 0
    for i, part in enumerate(parts):
        size = max(0, int(part.get('size') or 0))
        try:
            n = Path(str(stage) + '.part%03d' % i).stat().st_size
        except OSError:
            n = 0
        done += min(max(0, n), size)
    done = min(done, expected)
    return done, min(99, done * 100 // expected) if done else 0


def _download_to(remote, path, progress, control=None):
    """Stream bounded parts to disk in parallel, pause/resume and verify the whole ZIP."""
    if not _SHA.fullmatch(str(remote.get('sha256') or '')):
        raise RuntimeError('缺少有效的模块校验值')
    expected = int(remote.get('size') or 0)
    if not 0 < expected <= MAX_MODULE_ZIP:
        raise RuntimeError('模块包大小不合法')
    parts = remote.get('parts') or [dict(file=remote['download'], size=expected, sha256=remote['sha256'])]
    if sum(int(p.get('size') or 0) for p in parts) != expected:
        raise RuntimeError('模块分片大小与整包不一致')
    control = control or DownloadControl()
    bases = remote.get('bases') or [remote.get('base', '')]
    github = 'https://raw.githubusercontent.com/sunhongbin111/xiaofeng-pet/main'
    api = 'https://api.github.com/repos/sunhongbin111/xiaofeng-pet/contents/'
    prog = _DownloadProgress(progress, expected, remote.get('name') or remote.get('id') or '模块')
    path = Path(path)
    part_paths = [Path(str(path) + '.part%03d' % i) for i in range(len(parts))]
    merge_path = Path(str(path) + '.merge')

    # 上一次已经下载完但还没安装的整包，直接复用，避免重新下载。
    try:
        if path.is_file():
            if path.stat().st_size == expected and _verify_part(path, expected, remote['sha256']):
                merge_path.unlink(missing_ok=True)
                for pp in part_paths:
                    pp.unlink(missing_ok=True)
                if progress:
                    try:
                        progress('正在安装「%s」…' % (remote.get('name') or '模块'))
                    except RuntimeError:
                        pass
                return
            path.unlink(missing_ok=True)
    except OSError:
        path.unlink(missing_ok=True)

    def run(i):
        part = parts[i]
        sources = _part_sources(remote, part['file'], bases, github, api)
        if not sources:
            raise RuntimeError('没有可用的下载源')
        _download_one_part(part, sources, part_paths[i], control,
                           lambda n, idx=i: prog.set_part(idx, n), api)

    completed = False
    try:
        if len(parts) == 1:
            run(0)
        else:
            # 分片是独立文件，多个连接同时下能明显提高国内访问速度。
            # 不限速，保留当前连接的数据；暂停时线程会停在分片边界并保留已下载字节。
            with ThreadPoolExecutor(max_workers=min(4, len(parts)), thread_name_prefix='xf-dl') as pool:
                futures = [pool.submit(run, i) for i in range(len(parts))]
                try:
                    for fut in as_completed(futures):
                        fut.result()
                except BaseException:
                    control.cancel()
                    for fut in futures:
                        fut.cancel()
                    raise
        if len(part_paths) == 1:
            os.replace(part_paths[0], path)
        else:
            with merge_path.open('wb') as out:
                for pp in part_paths:
                    with pp.open('rb') as src:
                        shutil.copyfileobj(src, out, 1024 * 1024)
            os.replace(merge_path, path)
        with path.open('rb') as fp:
            if path.stat().st_size != expected or hashlib.file_digest(fp, 'sha256').hexdigest() != remote['sha256']:
                path.unlink(missing_ok=True)
                for pp in part_paths:
                    pp.unlink(missing_ok=True)
                raise RuntimeError('模块包校验失败')
        completed = True
    finally:
        merge_path.unlink(missing_ok=True)
        if completed:
            for pp in part_paths:
                try:
                    pp.unlink()
                except OSError:
                    pass
        # 未完成时保留分片文件，下次启动后按已下载字节续传。
    if progress:
        try:
            progress('正在安装「%s」…' % (remote.get('name') or '模块'))
        except RuntimeError:
            pass


def _version_tuple(v):
    return updater._vt(v)


def _norm_remote(row, base):
    if not isinstance(row, dict):
        return None
    mid = str(row.get('id') or '').strip()
    if not mid or not _ID_RE.match(mid):
        return None
    dl = str(row.get('download') or row.get('url') or '').strip()
    if not dl:
        return None
    try:
        order = int(row.get('order', 100) or 100)
    except Exception:
        order = 100
    req = row.get('requires') or []
    if isinstance(req, str):
        req = [req]
    return {
        'id': mid,
        'name': str(row.get('name') or mid),
        'version': str(row.get('version') or '0.0.0'),
        'category': str(row.get('category') or ''),
        'order': order,
        'description': str(row.get('description') or ''),
        'author': str(row.get('author') or ''),
        'requires': [str(x) for x in req if str(x).strip()],
        'entry': str(row.get('entry') or 'module.py'),
        'download': dl,
        'sha256': str(row.get('sha256') or '').strip().lower(),
        'size': int(row.get('size') or 0),
        'base': base,
    }


def fetch_catalog(cfg=None):
    """拉在线模块清单：{ok:True, modules:[...], base} 或 {ok:False, reason}"""
    upd = updater._cfg_part(cfg)
    bases = updater._bases(upd)
    # A full development checkout has its own renderer. Never install another
    # renderer beside it, or trust an unverified remote list of executable parts.
    if (not _LOCK.is_file() and _DEV_INDEX.is_file()
            and upd.get('repo') == 'sunhongbin111/xiaofeng-pet' and not upd.get('base')):
        rows = locked_catalog(_DEV_INDEX)
        if bundled_renderer():
            rows = [m for m in rows if m['id'] != 'pet3d']
        if upd.get('module_base'):
            bases.insert(0, str(upd['module_base']).rstrip('/'))
        return {'ok': True, 'modules': [dict(m, bases=bases) for m in rows], 'pinned': True}
    if _LOCK.is_file():
        # Show the built-in index even on a slow/offline connection. All mirrors serve identical parts.
        if upd.get('module_base'):
            bases.insert(0, str(upd['module_base']).rstrip('/'))
        return {'ok': True, 'modules': [dict(m, bases=bases) for m in locked_catalog()], 'pinned': True}
    if not bases:
        return {'ok': False, 'reason': '还没配更新源：在 data/config.json 的 update.repo 或 update.gitee 里填仓库名'}
    last = ''
    all_404 = True
    for base in bases:
        try:
            raw = updater._get(base + '/' + MODULE_INDEX, timeout=10)
            all_404 = False
            data = json.loads(raw.decode('utf-8'))
            rows = data.get('modules') if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise ValueError('modules.json 里没有 modules 列表')
            out = []
            seen = set()
            for row in rows:
                r = _norm_remote(row, base)
                if r and r['id'] not in seen:
                    seen.add(r['id'])
                    out.append(r)
            out.sort(key=lambda r: (int(r.get('order', 100) or 100), r.get('name') or r['id']))
            return {'ok': True, 'modules': out, 'base': base}
        except urllib.error.HTTPError as e:
            if e.code != 404:
                all_404 = False
            last = f'HTTP {e.code}'
        except Exception as e:
            all_404 = False
            last = f'{type(e).__name__}: {e}'
    if all_404:
        return {'ok': False, 'reason': '在线仓库还没有发布模块清单（modules.json），发版后这里会出现可下载模块'}
    return {'ok': False, 'reason': f'连不上在线模块清单（{last}）'}


def _zip_rel(name):
    n = str(name).replace('\\', '/')
    while n.startswith('./'):
        n = n[2:]
    if not n or n.startswith('/') or ':' in n.split('/')[0]:
        raise RuntimeError(f'模块包里有可疑路径：{name}')
    parts = n.split('/')
    if any(not s or s in ('.','..') or ':' in s or s.endswith((' ','.'))
           or os.path.isreserved(s) for s in parts):
        raise RuntimeError(f'模块包里有可疑路径：{name}')
    return n


def install_remote_module(remote, modules_dir=None, progress=None, control=None):
    """下载并安装单个模块，返回安装后的清单 dict"""
    mid = str(remote.get('id') or '').strip()
    if not _ID_RE.fullmatch(mid) or os.path.isreserved(mid):
        raise RuntimeError('模块 id 不合法')
    modules_dir = modules_dir or MODULES_DIR
    os.makedirs(modules_dir, exist_ok=True)
    if _LOCK.is_file() or (remote.get('build') and _DEV_INDEX.is_file()):
        index = _LOCK if _LOCK.is_file() else _DEV_INDEX
        expected = next((m for m in locked_catalog(index) if m['id']==mid), None)
        if not expected or any(remote.get(k) != v for k,v in expected.items()):
            raise RuntimeError('模块与当前桌宠版本不匹配')
    zip_path = str(_stage_zip_path(mid, remote, modules_dir))
    # 兼容旧版随机临时名：它们无法续传，顺手清理，只保留当前校验值对应的分片。
    stage_name = os.path.basename(zip_path)
    try:
        for old in Path(modules_dir).glob('.dl-%s-*' % mid):
            if old.is_file() and not old.name.startswith(stage_name):
                old.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        _download_to(remote, zip_path, progress, control)
        if control is not None and control.is_cancelled():
            raise DownloadCancelled('下载已取消')
        with zipfile.ZipFile(zip_path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if not infos:
                raise RuntimeError('模块包是空的')
            if len(infos) > MAX_MODULE_FILES:
                raise RuntimeError('模块包文件太多')
            total = 0
            for i in infos:
                # 拒绝符号链接
                mode = (int(i.external_attr or 0) >> 16) & 0o170000
                if mode == 0o120000:
                    raise RuntimeError('模块包里不能有符号链接')
                total += max(0, int(i.file_size or 0))
            if total > MAX_MODULE_UNCOMPRESSED:
                raise RuntimeError('模块包解压后过大')
            names = [_zip_rel(i.filename) for i in infos]
            if len(set(s.casefold() for s in names)) != len(names):
                raise RuntimeError('模块包包含重复路径')
            # 允许包根目录直接是模块，也允许外面套一层目录
            prefix = ''
            entry_manifest = 'module.json'
            if entry_manifest not in names:
                tops = {n.split('/')[0] for n in names}
                if len(tops) == 1:
                    t = next(iter(tops))
                    if t + '/module.json' in names:
                        prefix = t + '/'
                if not prefix:
                    raise RuntimeError('模块包里没有 module.json')
            by_name = {}
            for i, n in zip(infos, names):
                if n.startswith(prefix):
                    by_name[n[len(prefix):]] = i
            if 'module.json' not in by_name:
                raise RuntimeError('模块包里没有 module.json')
            if by_name['module.json'].file_size > 65536:
                raise RuntimeError('模块描述文件过大')
            mf = json.loads(z.read(by_name['module.json']).decode('utf-8'))
            if not isinstance(mf, dict):
                raise RuntimeError('module.json 格式不对')
            pkg_id = str(mf.get('id') or '').strip()
            if pkg_id != mid or mf.get('version') != remote.get('version'):
                raise RuntimeError(f'模块 id 对不上：清单是 {mid}，包里是 {pkg_id}')
            mf['id'] = mid
            entry = str(mf.get('entry') or remote.get('entry') or 'module.py').replace('\\', '/')
            if (entry != remote.get('entry', 'module.py') or mf.get('build') != remote.get('build')
                    or (mf.get('requires') or []) != (remote.get('requires') or [])):
                raise RuntimeError('模块入口、依赖或构建版本与清单不符')
            if entry.startswith('/') or '..' in entry.split('/'):
                raise RuntimeError('模块入口路径不合法')
            if entry not in by_name:
                raise RuntimeError(f'模块包里缺少入口文件 {entry}')
            if not entry.lower().endswith(('.py', '.pyd')):
                raise RuntimeError('模块入口必须是 .py 或 .pyd')

            tmpdir = tempfile.mkdtemp(prefix=f'.install-{mid}-', dir=modules_dir)
            try:
                for rel, info in by_name.items():
                    if rel.endswith('/') or rel.startswith('__pycache__/') or '/__pycache__/' in rel:
                        continue
                    dst = os.path.join(tmpdir, rel.replace('/', os.sep))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with z.open(info) as src, open(dst, 'xb') as out:
                        shutil.copyfileobj(src, out, 64 * 1024)
                if mid == 'guild' and _LOCK.is_file():
                    # The Chromium child process must find Qt beside its executable.
                    # Reuse the base client's DLLs without another download.
                    qt = Path(tmpdir, 'site/PySide6')
                    base_qt = Path(ROOT, 'runtime/Lib/site-packages/PySide6')
                    for dll in base_qt.glob('*.dll'):
                        if not (qt/dll.name).exists():
                            shutil.copyfile(dll, qt/dll.name)
                target = os.path.join(modules_dir, mid)
                if os.path.islink(target) or os.path.isjunction(target):
                    raise RuntimeError('模块目录不能是链接')
                old = ''
                if os.path.exists(target):
                    if not (local_manifest(mid, modules_dir) or {}).get('build'):
                        raise RuntimeError('保留已有的自定义模块，请先将它移至其他目录')
                    old = os.path.join(modules_dir, f'.old-{mid}-{time.time_ns()}')
                    os.replace(target, old)
                try:
                    os.replace(tmpdir, target)
                    tmpdir = ''
                except Exception:
                    if old and not os.path.exists(target):
                        os.replace(old, target)
                        old = ''
                    raise
                if old:
                    shutil.rmtree(old, ignore_errors=True)
            finally:
                if tmpdir and os.path.isdir(tmpdir):
                    shutil.rmtree(tmpdir, ignore_errors=True)
        out = dict(mf)
        out['_dir'] = os.path.join(modules_dir, mid)
        out['_entry'] = os.path.join(out['_dir'], entry.replace('/', os.sep))
        return out
    finally:
        try:
            os.remove(zip_path)
        except Exception:
            pass


def local_manifest(mid, modules_dir=None):
    if not _ID_RE.fullmatch(str(mid)):
        return None
    modules_dir = modules_dir or MODULES_DIR
    p = os.path.join(modules_dir, mid, 'module.json')
    try:
        with open(p, 'r', encoding='utf-8') as f:
            mf = json.load(f)
        return mf if isinstance(mf, dict) else None
    except Exception:
        return None


def install_bundle(catalog, mid, modules_dir=None, progress=None, control=None):
    """安装 mid 及其缺失的依赖；catalog 可为清单 list 或 {id: row}。返回已安装的 id 列表"""
    modules_dir = modules_dir or MODULES_DIR
    if isinstance(catalog, dict):
        by_id = dict(catalog)
    else:
        by_id = {str(r.get('id')): r for r in (catalog or []) if isinstance(r, dict)}
    if mid not in by_id:
        raise RuntimeError('在线清单里找不到这个模块')
    installed = []
    seen = set()
    pending = set()
    planned = []

    def walk(m, depth=0):
        if depth > 12:
            raise RuntimeError('模块依赖层级过深')
        if m['id'] in seen:
            return
        if m['id'] in pending:
            raise RuntimeError('模块出现循环依赖')
        pending.add(m['id'])
        for dep in (m.get('requires') or []):
            dep = str(dep)
            if not dep:
                continue
            if dep == 'pet3d' and m.get('build') and bundled_renderer():
                continue
            if dep in by_id:
                walk(by_id[dep], depth + 1)
            elif local_manifest(dep, modules_dir) is None:
                raise RuntimeError(f'缺少依赖模块：{dep}')
        pending.remove(m['id'])
        seen.add(m['id'])
        local = local_manifest(m['id'], modules_dir)
        if (local is None or local.get('build') != m.get('build') or
                not Path(modules_dir, m['id'], m.get('entry', 'module.py')).is_file()):
            planned.append(m)

    with _INSTALL_LOCK:
        walk(by_id[mid])
        for m in planned:
            if control is not None:
                control.wait_if_paused()
            if callable(progress):
                progress(f'正在连接「{m.get("name") or m["id"]}」的下载源…')
            install_remote_module(m, modules_dir, progress, control=control)
            installed.append(m['id'])
    return installed


def remove_module(mid, modules_dir, enabled):
    """Remove the disabled module on disk, never its shared dependencies or user data."""
    if not isinstance(mid, str) or not _ID_RE.fullmatch(mid) or os.path.isreserved(mid):
        raise ValueError('模块名称不合法')
    if mid.lower() == 'updater' or mid in enabled:
        raise ValueError('系统更新模块和运行中的模块不能删除')
    root = Path(modules_dir)
    if root.is_symlink() or root.is_junction():
        raise ValueError('无法删除链接目录中的模块')
    base = root.resolve(strict=True)
    target = base/mid
    with _INSTALL_LOCK:
        if (not target.is_dir() or target.is_symlink() or target.is_junction()
                or target.resolve().parent != base or (target/'module.json').is_symlink()):
            raise ValueError('模块目录不合法')
        mf = local_manifest(mid, base)
        if not mf or mf.get('id') != mid:
            raise ValueError('模块清单与目录不匹配')
        lock = base.parent/'module-lock.json'
        if lock.is_file():
            rows = locked_catalog(lock)
            expected = next((m for m in rows if m['id'] == mid), None)
            if not expected or mf.get('build') != expected['build']:
                raise ValueError('模块版本与当前桌宠不匹配')
            dependents = [m for m in rows if (base/m['id']).is_dir()]
        else:
            dependents = [local_manifest(d.name, base) or {} for d in base.iterdir()
                          if d.is_dir() and not d.is_symlink() and not d.is_junction()]
        if any(mid in (m.get('requires') or []) for m in dependents):
            raise ValueError('请先删除依赖该模块的其他模块')
        old = base/('.removed-' + mid + '-' + str(time.time_ns()))
        pending = base / ('.pending-delete-' + mid)
        try:
            target.rename(old)
        except PermissionError:
            # A Windows DLL handle can block the directory rename itself.
            if not pending.exists():
                with pending.open('x', encoding='ascii') as file:
                    file.write(_identity(target))
            return False
        pending.unlink(missing_ok=True)
        return _purge_removed(old)


def _identity(target):
    stat = (target / 'module.json').stat()
    return f'{target.stat().st_ino}:{stat.st_ino}:{stat.st_mtime_ns}'


def _purge_removed(folder):
    # Keep the manifest until the end so a locked DLL can be retried safely.
    try:
        for child in folder.iterdir():
            if child.name == 'module.json':
                continue
            if child.is_symlink():
                child.unlink()
            elif child.is_junction():
                child.rmdir()
            elif child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        (folder/'module.json').unlink()
        folder.rmdir()
        return True
    except OSError:
        return False


def resume_removals(modules_dir, enabled=()):
    root = Path(modules_dir)
    if root.is_symlink() or root.is_junction():
        return
    base = root.resolve()
    for pending in base.glob('.pending-delete-*'):
        mid = pending.name[len('.pending-delete-'):]
        if not _ID_RE.fullmatch(mid) or pending.is_symlink() or not pending.is_file():
            continue
        try:
            target = base / mid
            if (mid in enabled or not target.is_dir() or target.is_symlink() or target.is_junction()
                    or pending.read_text('ascii') != _identity(target)):
                pending.unlink()
                continue
            remove_module(mid, base, enabled)
        except (OSError, ValueError):
            continue
    for d in base.glob('.removed-*'):
        match = re.fullmatch(r'\.removed-([A-Za-z0-9_-]+)-\d+', d.name)
        if (match and d.is_dir() and not d.is_junction() and not d.is_symlink()
                and d.resolve().parent == base and not (d/'module.json').is_symlink()
                and (local_manifest_file(d) or {}).get('id') == match[1]):
            _purge_removed(d)


def local_manifest_file(d):
    try:
        return json.loads((d/'module.json').read_text('utf-8'))
    except (ValueError, OSError):
        return {}
