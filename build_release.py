"""Personal test releases; OLLVM is enabled by default. Never ADB.

OLLVM setup (project-local dependency; LLVM/lld/cmake/ninja from Homebrew):
  git clone https://github.com/vertigo-z/ollvm private/obfuscator-src
  git -C private/obfuscator-src checkout f3338c9b9ee816d80e33391a22ac5c6c71889bf7
  cmake -S private/obfuscator-src/obfuscation -B private/obfuscator-build -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=/opt/homebrew/opt/llvm/bin/clang \
    -DCMAKE_CXX_COMPILER=/opt/homebrew/opt/llvm/bin/clang++ \
    -DLLVM_DIR=/opt/homebrew/opt/llvm/lib/cmake/llvm
  cmake --build private/obfuscator-build --parallel 4

AITO_OLLVM_SOURCE and AITO_OLLVM_PLUGIN may point to existing local dependencies.
--no-ollvm is an explicit development override; string masking remains enabled.
"""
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

from build_native import build, run, ROOT, REPO, FS, CC, LD, OBJCOPY, READELF
from manual_sms import normalize_sender
from protect_native import protect_source, protected_owner_header
from render_adb_guide import render_adb_guide

NAMES = ('core','agent','rpc_watch','sms_reply','climate','comfort','lid','locator','scenario')
OLLVM_SOURCE = Path(os.environ.get('AITO_OLLVM_SOURCE', ROOT/'private/obfuscator-src')).resolve()
OLLVM_PLUGIN = Path(os.environ.get('AITO_OLLVM_PLUGIN', ROOT/'private/obfuscator-build/libObfuscation.so')).resolve()


def protected_build(directory, owner, demo=False, plugin=None):
    # Reuse unchanged normal builder for compatibility manifest and host fixtures.
    manifest = build(directory, owner, demo)
    (directory/'owner.h').write_text(protected_owner_header(owner))
    generated = directory/'generated';generated.mkdir(mode=0o700)
    init = '\n'.join(f'void aito_literals_init_{n}(void);' for n in NAMES if n != 'agent')
    calls = ''.join(f'aito_literals_init_{n}();' for n in NAMES if n != 'agent')
    for name in NAMES:
        source = protect_source((ROOT/f'native/{name}.c').read_text(), name)
        if name == 'agent':
            source = init+'\n'+source
            source = source.replace('int main(int argc,char **argv){',
                'int main(int argc,char **argv){aito_literals_init_owner();aito_literals_init_agent();'+calls)
        (generated/f'{name}.c').write_text(source)
    common = ['-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-unused-variable',
              '-I', directory,'-I',ROOT/'native']
    def extra(name):
        # Confine experimental CFG transforms to parser/allowlist logic.
        return [f'-fpass-plugin={plugin}', '-mllvm', '-fla', '-mllvm', '-sub'] if plugin and name=='core' else []
    # Match host semantic tests to the same per-module plugin profile as ARM.
    for name in NAMES:
        run([CC,*common,*extra(name),'-DHOST_TEST','-fPIC','-c',generated/f'{name}.c','-o',directory/f'{name}.host.o'])
    run([CC,*[directory/f'{n}.host.o' for n in NAMES],'-o',directory/'agent_host'])
    run([CC,'-shared',*[directory/f'{n}.host.o' for n in NAMES if n!='agent'],'-o',directory/'libcore.dylib'])
    arm = ['--target=arm-linux-gnueabi','-march=armv7-a','-mfloat-abi=soft',
           '-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pie',
           '-flto','-fvisibility=hidden','-ffunction-sections','-fdata-sections']
    for name in NAMES:
        run([CC,*common,*arm,*extra(name),'-c',generated/f'{name}.c','-o',directory/f'{name}.o'])
    run([LD,'-m','armelf_linux_eabi','--dynamic-linker=/lib/ld-linux.so.3',
         '--entry=_start','-z','relro','-z','now','-z','noexecstack','--gc-sections',
         '--strip-all','--build-id=sha1','-o',directory/'agent',directory/'start.o',
         *[directory/f'{n}.o' for n in NAMES],FS/'lib/libc-2.22.so',FS/'lib/libdl-2.22.so',
         '--allow-shlib-undefined'])
    terms=(ROOT/'LICENSE_TEST.txt').read_bytes()
    if plugin:terms+=b'\n\n'+(OLLVM_SOURCE/'LICENSE.txt').read_bytes()
    notice=directory/'terms.bin';notice.write_bytes(terms)
    run([OBJCOPY,
         '--add-section',f'.aito_license={notice}',
         '--set-section-flags','.aito_license=readonly,contents',directory/'agent'])
    data=(directory/'agent').read_bytes()
    if data[:6]!=b'\x7fELF\x01\x01' or int.from_bytes(data[18:20],'little')!=40:
        raise ValueError('Not an ARM little-endian ELF')
    for needle in (owner.encode(),b'AITO OK',b'neusoft.Tbox.GDbus.RPCInterface'):
        if needle in data:raise ValueError('Unmasked protected string')
    sections=subprocess.run([READELF,'-S',directory/'agent'],check=True,capture_output=True,text=True).stdout
    if '.symtab' in sections or '.debug_' in sections:raise ValueError('Debug/static symbols found')
    manifest.update(sha256=hashlib.sha256(data).hexdigest(),release_id=secrets.token_hex(16),
        license_sha256=hashlib.sha256(terms).hexdigest(),
        binary_protection='Build-only string masking, LTO, hidden internal symbols, stripped ELF',
        protection_limits='Obfuscation only; root runtime memory and RPC remain inspectable. No cryptographic SMS authentication.')
    if plugin:
        manifest['llvm_obfuscator']={'repository':'https://github.com/vertigo-z/ollvm',
            'commit':'f3338c9b9ee816d80e33391a22ac5c6c71889bf7',
            'plugin_sha256':hashlib.sha256(Path(plugin).read_bytes()).hexdigest(),
            'profile':'core.c only: flattening + substitution',
            'vehicle_validation':'pending'}
    manifest.pop('source_sha256',None)
    return manifest


def render_installer(manifest):
    source = (ROOT/'install_native.py').read_text()
    marker='EMBEDDED_MANIFEST = None'
    if source.count(marker)!=1:raise ValueError('Installer embedding marker changed')
    return source.replace(marker,'EMBEDDED_MANIFEST = '+repr(manifest))


def release(owner, out, ollvm=True):
    owner=normalize_sender(owner);out=Path(out).resolve()
    if out.exists():raise ValueError('Output already exists; choose a new directory')
    archive=out.with_suffix('.zip')
    if archive.exists():raise ValueError('Archive already exists')
    # Build only inside a private temporary directory: never ship intermediates.
    with tempfile.TemporaryDirectory(prefix='aito-release-') as temporary:
        directory=Path(temporary)/'build'
        plugin=OLLVM_PLUGIN if ollvm else None
        if plugin and not plugin.is_file():raise ValueError('OLLVM is required by default. Build the pinned plugin (see build_release.py), or set AITO_OLLVM_SOURCE/AITO_OLLVM_PLUGIN. No fallback was used.')
        if plugin:
            commit=subprocess.run(['git','-C',OLLVM_SOURCE,'rev-parse','HEAD'],check=True,capture_output=True,text=True).stdout.strip()
            if commit!='f3338c9b9ee816d80e33391a22ac5c6c71889bf7':raise ValueError('Unreviewed OLLVM revision')
        manifest=protected_build(directory,owner,plugin=plugin)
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
    parser.add_argument('--ollvm',action=argparse.BooleanOptionalAction,default=True,
                        help='Pinned OLLVM obfuscation (default: enabled); --no-ollvm for development only')
    args=parser.parse_args();os.umask(0o077)
    owner=args.phone
    if args.owner_file:owner=json.loads(args.owner_file.read_text())['owner_phone']
    if owner is None:owner=getpass.getpass('Owner phone (+international): ')
    try:print(json.dumps(release(owner,args.out,args.ollvm),ensure_ascii=False))
    except subprocess.CalledProcessError as exc:raise SystemExit(exc.stderr.decode(errors='replace')) from exc


if __name__=='__main__':main()
