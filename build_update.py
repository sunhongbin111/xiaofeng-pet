# -*- coding: utf-8 -*-
"""打一个「只含代码」的更新包，并写 version.json。

用法：
    python build_update.py "本次更新说明"

产物：
    code-v<版本>.zip   只含 main.py / VERSION / core / tools
    version.json       更新器读取的版本清单（含 sha256）
"""
import hashlib
import json
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
VERSION_FILE = os.path.join(ROOT, 'VERSION')

EXCLUDE_NAMES = {'__pycache__'}
EXCLUDE_SUFFIX = ('.pyc', '.pyo', '.bak')


def version():
    with open(VERSION_FILE, 'r', encoding='utf-8') as f:
        return f.read().strip() or '0.0.0'


def code_files():
    out = ['main.py', 'VERSION']
    for folder in ('core', 'tools'):
        base = os.path.join(ROOT, folder)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if name in EXCLUDE_NAMES or name.endswith(EXCLUDE_SUFFIX):
                continue
            path = os.path.join(base, name)
            if not os.path.isfile(path):
                continue
            # 这些是排查/截图脚本，不随更新包发出去
            if folder == 'tools' and (name.startswith('test_') or name.startswith('probe_')
                                      or name.startswith('shot_') or name == 'build_update.py'):
                continue
            out.append(f'{folder}/{name}')
    # 功能模块：modules/<id>/module.json + module.py（递归）
    mod_base = os.path.join(ROOT, 'modules')
    if os.path.isdir(mod_base):
        for dirpath, dirnames, filenames in os.walk(mod_base):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_NAMES]
            for name in sorted(filenames):
                if name.endswith(EXCLUDE_SUFFIX):
                    continue
                src = os.path.join(dirpath, name)
                rel = os.path.relpath(src, ROOT).replace(os.sep, '/')
                out.append(rel)
    return out


def main():
    ver = version()
    notes = (sys.argv[1] if len(sys.argv) > 1 else '').strip()
    zip_name = f'code-v{ver}.zip'
    zip_path = os.path.join(ROOT, zip_name)
    files = code_files()
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            z.write(os.path.join(ROOT, rel.replace('/', os.sep)), rel)
    with open(zip_path, 'rb') as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    manifest = {
        'version': ver,
        'notes': notes,
        'code': zip_name,
        'sha256': sha,
    }
    with open(os.path.join(ROOT, 'version.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(f'version.json -> v{ver}, {len(files)} files, {os.path.getsize(zip_path)} bytes')
    print(f'sha256 {sha}')


if __name__ == '__main__':
    main()
