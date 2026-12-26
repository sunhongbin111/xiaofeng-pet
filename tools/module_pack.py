"""Build minimal desktop clients and matching, self-contained add-ons from a protected stage.

The developer's modules/ directory is never published directly. Each release has
an immutable download prefix so changing the model keys cannot break older pets.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SITE = 'runtime/Lib/site-packages/'
CHUNK = 24 * 1024 * 1024
CORE = {'app_paths', 'module_system', 'module_store', 'module_ui', 'pet_ui', 'tts', 'ui_theme', 'updater', 'window_pin'}
QT_BASE = {'__init__.py', 'pyside6.abi3.dll', 'concrt140.dll',
           'QtCore.pyd', 'QtGui.pyd', 'QtWidgets.pyd', 'QtNetwork.pyd',
           'Qt6Core.dll', 'Qt6Gui.dll', 'Qt6Widgets.dll', 'Qt6Network.dll', 'Qt6Svg.dll',
           'Qt6DBus.dll','Qt6OpenGL.dll','Qt6Xml.dll','Qt6Concurrent.dll'}
QT_WEB = {'QtWebEngineProcess.exe','pyside6qml.abi3.dll','opengl32sw.dll'}
for component in ('Positioning','WebChannel','WebEngineCore','WebEngineWidgets','PrintSupport',
                  'Quick','QuickWidgets','Qml','QmlModels','QmlMeta','QmlNetwork','QmlWorkerScript',
                  'OpenGLWidgets','ShaderTools','WebSockets','QmlCore','OpenGL','Pdf'):
    QT_WEB.update(('Qt6'+component+'.dll', 'Qt'+component+'.pyd'))

BASE_LIBS = {'shiboken6','win32','win32com','win32comext','pywin32_system32','pywin32.pth',
             'pythoncom.py','psutil'}
COMMON = {'numpy','numpy.libs','packaging'}
FANS_LIBS = COMMON | {'PIL','yaml','_yaml','cv2','onnxruntime','rapidocr_onnxruntime',
                     'shapely','shapely.libs','pyclipper','six.py','google','flatbuffers'}
VOICE_LIBS = COMMON | {'_sounddevice_data','_sounddevice.py','sounddevice.py','vosk','cffi',
                       'pycparser','_cffi_backend.cp313-win_amd64.pyd','requests','certifi',
                       'charset_normalizer','idna','urllib3','srt.py','tqdm','colorama'}
ADDONS = {
    'pet3d': ('pet3d_ui',),
    'wardrobe': ('wardrobe',),
    'guild': ('_guild_files','cloud_api','guild_ui','web_guild','guest_web','live_rules'),
    'fansclub': ('engine','live_rules','robot','adbdev','dywin','ocr_ui'),
    'voice': ('voice',),
    'ai_chat': ('ai_shared','ai_brain','ai_ui'),
    'ai_growth': ('ai_shared','ai_brain','ai_ui','growth','growth_ui'),
}
PET3D = {'id':'pet3d','name':'3D 小疯','category':'互动','order':1,'author':'小疯',
         'description':'切换到立体小疯，解锁骨骼动作、表情和小野猫舞蹈。停用后回到轻量 2D 模式。',
         'entry':'module.py','version':'1.0.0'}
PET_ENTRY = b'"""The renderer starts in PetWindow after module mounting."""\nclass Renderer:\n    id = "pet3d"\n\ndef create(ctx):\n    return Renderer()\n'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', 'utf-8')


def qt_group(name):
    if name in QT_BASE or name.startswith(('msvcp140', 'vcruntime140', 'plugins/platforms/',
                 'plugins/styles/', 'plugins/tls/', 'plugins/networkinformation/','plugins/iconengines/')):
        return 'base'
    if name.startswith('plugins/imageformats/') and not name.endswith('qpdf.dll'):
        return 'base'
    if name in QT_WEB:
        return 'guild'
    if name.startswith('resources/') and '.debug.' not in name and 'devtools' not in name:
        return 'guild'
    if name.startswith('translations/qtwebengine_locales/') and Path(name).name in ('en-US.pak','zh-CN.pak','zh-TW.pak'):
        return 'guild'


def distribute(stage):
    """Explicitly select runtime files. No source backup, dev tool or personal data participates."""
    groups = {k:{} for k in ['base', *ADDONS]}
    for f in stage.rglob('*'):
        if not f.is_file() or '__pycache__' in f.parts or f.suffix.lower() in ('.pyc','.bak','.pdb'):
            continue
        n = f.relative_to(stage).as_posix()
        if n.startswith(SITE):
            rel = n[len(SITE):]
            lib = rel.split('/')[0]
            if lib == 'PySide6':
                kind = qt_group(rel[8:])
                if kind:
                    groups[kind][n if kind=='base' else 'site/'+rel] = f
                continue
            if any(p in ('tests','test','benchmarks','examples') for p in rel.split('/')[:-1]):
                continue
            if rel in ('pythonwin/win32ui.pyd', 'pythonwin/License.txt'):
                groups['fansclub']['site/'+f.name] = f
            elif lib.endswith('.dist-info'):
                dist = lib.split('-',1)[0].lower()
                if dist.startswith(('pyside6','shiboken','pywin32','psutil')):
                    groups['base'][n] = f
                for mid, libs in [('fansclub',FANS_LIBS),('voice',VOICE_LIBS)]:
                    if dist in {x.lower().removesuffix('.py') for x in libs} or (mid=='fansclub' and dist in ('opencv_python','opencv_python_headless','pillow','pyyaml','protobuf')):
                        groups[mid]['site/'+rel] = f
            elif lib in BASE_LIBS:
                groups['base'][n] = f
            else:
                for mid, libs in [('fansclub',FANS_LIBS),('voice',VOICE_LIBS)]:
                    if lib in libs:
                        groups[mid]['site/'+rel] = f
                if lib in ('websocket','websockets'):
                    groups['guild']['site/'+rel] = f
        elif n.startswith('runtime/'):
            if not n.startswith(('runtime/libs/','runtime/Lib/ensurepip/','runtime/Lib/idlelib/',
                                 'runtime/Lib/test/', 'runtime/NEWS.txt')):
                groups['base'][n] = f
        elif n.startswith('core/'):
            if f.stem in CORE:
                groups['base'][n] = f
            for mid, stems in ADDONS.items():
                if f.stem in stems:
                    groups[mid][n] = f
        elif n.startswith('modules/'):
            _, mid, rel = n.split('/', 2)
            if mid == 'updater':
                groups['base'][n] = f
            elif mid in ADDONS and rel != 'module.json':
                groups[mid][rel] = f
        elif n.startswith('assets/3d/wardrobe/'):
            groups['wardrobe'][n] = f
            if f.name == 'catalog.json':
                groups['ai_growth'][n] = f
        elif n.startswith(('engine/', 'pet3d/', 'assets/3d/', 'assets/audio/')):
            groups['pet3d'][n] = f
            if n == 'pet3d/everyday.json':
                groups['ai_growth'][n] = f
        elif n.startswith(('assets/guild_web/', 'tools/')):
            if n != 'tools/gen_live_lines.py':
                groups['guild'][n] = f
        elif n.startswith('models/'):
            groups['voice'][n] = f
        elif n.startswith(('assets/frames/', 'assets/voice/', 'assets/icon.', 'docs/', 'scripts/')) or n in (
                'data/config.json','data/state.json','data/live_stats.json','main.py','VERSION','README.md',
                '小疯桌宠.exe','启动桌宠.bat','小疯桌宠安装器.exe'):
            groups['base'][n] = f
    groups['pet3d']['module.py'] = PET_ENTRY
    return groups


def populate(files, folder):
    for rel, src in files.items():
        dst = folder/rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(src, bytes):
            dst.write_bytes(src)
        else:
            shutil.copyfile(src, dst)


def zip_files(files, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for rel, f in sorted(files.items()):
            if isinstance(f, bytes):
                z.writestr(rel, f)
            else:
                z.write(f, rel, compress_type=zipfile.ZIP_STORED if rel.endswith(('.enc','.png')) else zipfile.ZIP_DEFLATED)


def client_zip(client, target):
    files = {f.relative_to(client.parent).as_posix():f for f in client.rglob('*') if f.is_file()}
    zip_files(files, target)
    with zipfile.ZipFile(target) as z:
        if z.testzip() is not None or client.name+'/小疯桌宠.exe' not in z.namelist():
            raise ValueError('桌宠压缩包校验失败')


def split(stage, out, include_3d=False, alternate=False):
    from model_protection.protect import audit
    stage, out = Path(stage).resolve(), Path(out).resolve()
    if not any(stage.is_relative_to(ROOT/k) for k in ('release','dist','dev')) or stage == out:
        raise ValueError('请指定加密打包产生的独立目录')
    audit(stage)
    version = (stage/'VERSION').read_text('utf-8').strip()
    build_id = version+'-'+digest(stage/'assets/3d/xiaofeng-v6.glb.enc')[:16]
    online = out/'online'
    folder = online/'module-packages'/build_id
    folder.mkdir(parents=True, exist_ok=False)
    groups = distribute(stage)
    rows = []
    for mid in ADDONS:
        manifest = dict(PET3D) if mid=='pet3d' else json.loads((stage/'modules'/mid/'module.json').read_text('utf-8-sig'))
        manifest['requires'] = ['pet3d'] if mid=='wardrobe' else manifest.get('requires', [])
        manifest['build'] = build_id
        # Compact catalogue copy for desktop cards. Development manifests stay untouched.
        descriptions = {
            'wardrobe':'六套穿搭，可换发型、眼镜和服装。首次使用会自动安装 3D 小疯。',
            'guild':'查开播名单、时长和粉丝趋势，接收开播提醒。无需登录抖音。',
            'fansclub':'通过应用宝里的抖音签到、看播或送灯牌。默认不自动执行。',
            'voice':'本地识别“小疯同学”和动作口令。麦克风可随时关闭。',
            'ai_chat':'和小疯聊天、做动作。可选配模型，查榜需启用开播榜。',
            'ai_growth':'在本地记录互动、心情和偏好。可单独启用，无需配置模型。',
        }
        if mid in descriptions:
            manifest['description'] = descriptions[mid]
        files = groups[mid]
        files['module.json'] = json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8')
        if manifest['entry'] not in files or any(n.endswith(('.glb','.png.enc','.bak','.pyc')) for n in files):
            raise RuntimeError('模块内容异常 '+mid)
        if mid=='guild' and (any(n in files for n in ('module.py','core/guild_ui.py','core/anchor_seed.json','core/cloud_api.py','core/web_guild.py'))
                or 'assets/guild_web/board.enc' not in files):
            raise RuntimeError('开播榜包未保护')
        archive = folder/(mid+'.zip')
        zip_files(files,archive)
        size = archive.stat().st_size
        row = dict(manifest, size=size, sha256=digest(archive), parts=[])
        if size <= CHUNK:
            row['parts'].append(dict(file=archive.relative_to(online).as_posix(),size=size,sha256=row['sha256']))
        else:
            with archive.open('rb') as f:
                while chunk:=f.read(CHUNK):
                    part = folder/(mid+'.zip.%03d' % (len(row['parts'])+1))
                    part.write_bytes(chunk)
                    row['parts'].append(dict(file=part.relative_to(online).as_posix(),size=len(chunk),
                                             sha256=hashlib.sha256(chunk).hexdigest()))
            archive.unlink()
        print('Package',mid,'%.2f MiB'%(size/1048576),len(files),'files',flush=True)
        rows.append(row)
    index = dict(schema=2,version=version,build=build_id,modules=rows)
    client = out/stage.name
    client.mkdir(exist_ok=False,parents=True)
    populate(groups['base'],client)
    for name in ('logs','backup','data/chrome_profiles'):
        (client/name).mkdir(exist_ok=True,parents=True)
    cfg = json.loads((client/'data/config.json').read_text('utf-8-sig'))
    cfg['modules'] = dict(version=2,enabled=['updater'])
    cfg['pet3d']['enabled'] = include_3d
    if include_3d:
        cfg['modules']['enabled'].insert(0,'pet3d')
        populate(groups['pet3d'],client/'modules/pet3d')
    write_json(client/'data/config.json',cfg)
    write_json(client/'module-lock.json',index)
    write_json(online/'modules.json',index)
    if any((client/f).exists() for f in ('core/engine.py','core/guild_ui.py','assets/3d','assets/guild_web',
            'runtime/Lib/site-packages/PySide6/Qt6WebEngineCore.dll','models','bin','modules/wardrobe')):
        raise ValueError('基础包不应包含可选模块')
    archive = out/('XiaoFengPet-'+version+'.zip')
    client_zip(client, archive)
    print('Client',archive,'%.2f MiB'%(archive.stat().st_size/1048576),flush=True)
    if alternate and not include_3d:
        alt = out/('XiaoFengPet-3D-'+version+'.zip')
        top = '小疯桌宠-3D-'+version+'/'
        extra = {top+f.relative_to(client).as_posix():f for f in client.rglob('*') if f.is_file()}
        extra.update({top+'modules/pet3d/'+n:f for n,f in groups['pet3d'].items()})
        cfg['modules']['enabled']=['pet3d','updater']
        cfg['pet3d']['enabled']=True
        extra[top+'data/config.json']=json.dumps(cfg, ensure_ascii=False, indent=2).encode('utf-8')
        zip_files(extra, alt)
        with zipfile.ZipFile(alt) as z:
            if z.testzip() is not None:
                raise ValueError('3D 版校验失败')
        print('3D client',alt,'%.2f MiB'%(alt.stat().st_size/1048576),flush=True)
    return client


def build(out_dir=None, quiet=False):
    """Sync already protected packages only. Never export a source-only guild module."""
    source = ROOT/'release/online'
    index = json.loads((source/'modules.json').read_text('utf-8'))
    version = (ROOT/'VERSION').read_text('utf-8').strip()
    if index.get('schema')!=2 or index.get('version')!=version:
        raise ValueError('请先运行 scripts/build_release.ps1 生成同版本的模块包')
    out = Path(out_dir or ROOT.parent/'xiaofeng-pet')
    for m in index['modules']:
        for part in m['parts']:
            rel = part['file']
            if not re.fullmatch(r'module-packages/[\w.-]+/[\w.-]+',rel) or '..' in rel or digest(source/rel) != part['sha256']:
                raise ValueError('在线分片校验失败')
            (out/rel).parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(source/rel,out/rel)
    write_json(out/'modules.json',index)
    return str(out/'modules.json'),index['modules']


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--stage',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--include-3d',action='store_true')
    parser.add_argument('--alternate',action='store_true')
    parser.add_argument('--quiet',action='store_true')
    args=parser.parse_args()
    if args.stage:
        split(args.stage,args.out,args.include_3d,args.alternate)
    else:
        build(args.out,args.quiet)
