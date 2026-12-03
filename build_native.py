"""Build personalized native research agent OFFLINE. Never invokes ADB.

Guarded climate OFF and AC temperature commands are compiled. --demo uses a documented fictitious number.
Real owner input is a JSON file to avoid placing the phone in the process list.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil

from manual_sms import normalize_sender

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
FS = Path(os.environ.get('AITO_TBOX_SYSROOT', ROOT / 'sdk/tbox')).expanduser().resolve()
def tool(variable, name, formula):
    if os.environ.get(variable):
        return os.environ[variable]
    for prefix in ('/opt/homebrew', '/usr/local'):
        path = Path(prefix) / 'opt' / formula / 'bin' / name
        if path.is_file():
            return str(path)
    return shutil.which(name) or name

CC = tool('AITO_CC', 'clang', 'llvm')
LD = tool('AITO_LD', 'ld.lld', 'lld')
OBJCOPY = tool('AITO_OBJCOPY', 'llvm-objcopy', 'llvm')
READELF = tool('AITO_READELF', 'llvm-readelf', 'llvm')
FIRMWARE_FILES = ('lib/libc-2.22.so', 'lib/libdl-2.22.so',
                  'usr/lib/libmcm.so.0.0.0', 'usr/bin/mcm_ril_service',
                  'oemapp/magic', 'oemapp/RpcService')


def run(args):
    subprocess.run([str(x) for x in args], check=True, capture_output=True)


def build(out, owner, demo=False, *, host_tests=True):
    owner = normalize_sender(owner)
    missing = [name for name in FIRMWARE_FILES if not (FS / name).is_file()]
    if missing:
        raise ValueError('Set AITO_TBOX_SYSROOT to your local TBox SDK directory. Missing: ' + ', '.join(missing))
    out = Path(out).resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / 'owner.h').write_text('#define OWNER_NUMBER ' + json.dumps(owner) + '\n')

    common = ['-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
              '-Wno-unused-variable', '-I', out, '-I', ROOT / 'native']
    try:
        if host_tests:
            run([CC, *common, '-DHOST_TEST', ROOT / 'native/core.c', ROOT / 'native/agent.c', ROOT / 'native/rpc_watch.c', ROOT / 'native/sms_reply.c', ROOT / 'native/climate.c', ROOT / 'native/comfort.c', ROOT / 'native/lid.c', ROOT / 'native/locator.c', ROOT / 'native/scenario.c', '-o', out / 'agent_host'])
            run([CC, *common, '-DHOST_TEST', '-shared', '-fPIC', ROOT / 'native/core.c', ROOT / 'native/rpc_watch.c', ROOT / 'native/sms_reply.c', ROOT / 'native/climate.c', ROOT / 'native/comfort.c', ROOT / 'native/lid.c', ROOT / 'native/locator.c', ROOT / 'native/scenario.c', '-o', out / 'libcore.dylib'])
        arm = ['--target=arm-linux-gnueabi', '-march=armv7-a', '-mfloat-abi=soft',
               '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-fno-pie']
        for name in ('core', 'agent', 'rpc_watch', 'sms_reply', 'climate', 'comfort', 'lid', 'locator', 'scenario'):
            run([CC, *common, *arm, '-c', ROOT / f'native/{name}.c', '-o', out / f'{name}.o'])
        run([CC, *arm, '-c', ROOT / 'native/start_arm.S', '-o', out / 'start.o'])
        run([LD, '-m', 'armelf_linux_eabi', '--dynamic-linker=/lib/ld-linux.so.3',
             '--entry=_start', '-z', 'relro', '-z', 'now', '-z', 'noexecstack',
             '--strip-all', '--build-id=sha1', '-o', out / 'agent', out / 'start.o',
             out / 'core.o', out / 'agent.o', out / 'rpc_watch.o', out / 'sms_reply.o', out / 'climate.o', out / 'comfort.o', out / 'lid.o', out / 'locator.o', out / 'scenario.o', FS / 'lib/libc-2.22.so', FS / 'lib/libdl-2.22.so',
             '--allow-shlib-undefined'])
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(exc.stderr.decode(errors='replace')) from exc
    target = (out / 'agent').read_bytes()
    assert target[:6] == b'\x7fELF\x01\x01' and int.from_bytes(target[18:20], 'little') == 40
    files = FIRMWARE_FILES
    manifest = {'version': '0.2.0-research', 'demo': demo, 'architecture': 'ARMv7 EABI soft-float',
                'sha256': hashlib.sha256(target).hexdigest(), 'installation_root': '/tmp/aito_sms_v2',
                'install_expiry': None, 'automatic_timed_uninstall': False,
                'vehicle_executor': 'climate_comfort_trial', 'sms_reply': True,
                'admin_commands': ['DIS', 'ENA', 'DEL'],
                'status_scope': 'passive RPC status with BCM; bounded owner SMS response',
                'ac_admission_snapshot_age_limit': None,
                'ac_verification_snapshot_max_age_seconds': 3,
                'owner_fingerprint': hashlib.sha256(owner.encode()).hexdigest(),
                'firmware_sha256': {f: hashlib.sha256((FS / f).read_bytes()).hexdigest() for f in files},
                'limitations': ['Owner status, SMS OFF and SMS AC24 verified; new combinations pending live test',
                                'AC/H/DF combinations, AC/OFF and experimental H/V DF/DF0 CP FLASH FIND in guarded remote mode; RR/RR0 disabled after unknown live result; no wake, mirror or engine commands',
                                'Unknown outcomes end current operation; 30-second quiet window then new owner commands allowed; no automatic retry',
                                'MCU result has no request ID; temporal matching plus observed HVAC OFF is not exclusive command attribution',
                                'No claim of encryption or resistance to root reverse engineering',
                                'Research build is not ready for public vehicle use'],
                'source_sha256': {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                                  for f in sorted((ROOT / 'native').glob('*'))}}
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    for p in out.iterdir():
        p.chmod(0o700 if p.name in ('agent', 'agent_host') else 0o600)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--owner-file', type=Path, help='JSON with owner_phone in international format')
    group.add_argument('--demo', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    owner = '+12025550123' if args.demo else json.loads(args.owner_file.read_text())['owner_phone']
    m = build(args.out, owner, args.demo)
    print(json.dumps({'output': str(args.out), 'sha256': m['sha256'], 'demo': m['demo'],
                      'vehicle_executor': m['vehicle_executor'], 'installed': False}))


if __name__ == '__main__':
    main()
