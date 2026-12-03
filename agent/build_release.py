"""Build a personalized release from the unmodified C sources."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import zipfile

from build_native import build, run, ROOT, OBJCOPY
from manual_sms import normalize_sender
from render_adb_guide import render_adb_guide

def render_installer(manifest):
    source = (ROOT/'install_native.py').read_text()
    marker='EMBEDDED_MANIFEST = None'
    if source.count(marker)!=1:raise ValueError('Installer embedding marker changed')
    return source.replace(marker,'EMBEDDED_MANIFEST = '+repr(manifest))


def release(owner, out):
    owner=normalize_sender(owner);out=Path(out).resolve()
    if out.exists():raise ValueError('Output already exists; choose a new directory')
    archive=out.with_suffix('.zip')
    if archive.exists():raise ValueError('Archive already exists')
    # Build only inside a private temporary directory: never ship intermediates.
    with tempfile.TemporaryDirectory(prefix='aito-release-') as temporary:
        directory=Path(temporary)/'build'
        manifest = build(directory, owner, host_tests=False)
        agent = directory / 'agent'
        terms = ROOT.parent / 'LICENSE_TEST.txt'
        run([OBJCOPY, '--add-section', f'.aito_license={terms}', agent])
        manifest.update(sha256=hashlib.sha256(agent.read_bytes()).hexdigest(),
                        release_id=secrets.token_hex(16),
                        license_sha256=hashlib.sha256(terms.read_bytes()).hexdigest())
        out.mkdir(mode=0o700,parents=True)
        shutil.copyfile(directory/'agent',out/'agent');(out/'agent').chmod(0o700)
        (out/'install.py').write_text(render_installer(manifest),encoding='utf-8')
        shutil.copyfile(ROOT/'RELEASE_INSTALL.txt',out/'Инструкция.txt')
        (out/'Инструкция_ADB.txt').write_text(render_adb_guide(manifest),encoding='utf-8')
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as package:
            for path in sorted(out.iterdir()):package.write(path,arcname=out.name+'/'+path.name)
        archive.chmod(0o600)
    return {'output':str(out),'archive':str(archive),'sha256':manifest['sha256'],
            'release_id':manifest['release_id'],'installed':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--phone',help='International phone; visible in shell history. Prefer prompt or --owner-file.')
    group.add_argument('--owner-file',type=Path,help='Private JSON with owner_phone')
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args();os.umask(0o077)
    owner=args.phone
    if args.owner_file:owner=json.loads(args.owner_file.read_text())['owner_phone']
    if owner is None:owner=getpass.getpass('Owner phone (+international): ')
    try:print(json.dumps(release(owner,args.out),ensure_ascii=False))
    except subprocess.CalledProcessError as exc:raise SystemExit(exc.stderr.decode(errors='replace')) from exc


if __name__=='__main__':main()
