"""Update an existing persistent installation without changing USB boot scripts.

Stages and verifies a complete payload, retains Mac backups, verifies runtime
subscription before promoting persistent files. No reboot or vehicle commands.
The two directory renames are not a power-loss-atomic exchange: the previous
payload remains recoverable until promotion completes.
"""
import argparse, hashlib, json, os
from pathlib import Path
from datetime import datetime, timezone
from install_native import Adb, REMOTE, load_package, preflight, install, verify_process

STORE='/oemdata/aito-autostart'
HOOK='/data/usb/boot_hsusb_composition'
ROOT=Path(__file__).resolve().parent

BOOT_SCRIPT_HASHES = {'/data/aito-autostart/launch.sh': '4a0bdd0428f2c35b5e413bfb53e6fc908d1581e03724b1234e57919bc1cdabff', '/oemdata/aito-autostart/lifecycle.sh': 'cb33259d7150b2436a940e321913d511745f25d4b6682e778340d60c9f1d5d3c', '/data/aito-autostart/usb-wrapper.sh': 'fd43a1ecb561ef56274d5eb1ca66f44357a896145cda6f6890199799c634bbed'}

def check_persistent(adb, before):
    if not before.get('existing'):raise ValueError('Persistent update requires existing agent')
    if adb.read_file(REMOTE+'/.persistent')!=(STORE+'\n').encode():raise ValueError('Unexpected persistence marker')
    if adb.shell('readlink '+HOOK)!=b'/data/aito-autostart/usb-wrapper.sh':raise ValueError('Unexpected boot hook')
    for path, digest in BOOT_SCRIPT_HASHES.items():
        if hashlib.sha256(adb.read_file(path)).hexdigest() != digest:
            raise ValueError('Unrecognized autostart script: ' + path)
    adb.shell('test -f '+STORE+'/enabled && test ! -e '+STORE+'/deleted && test -d /run/aito-autostart.once')
    adb.shell('cd '+STORE+'/payload && sha256sum -c SHA256SUMS')
    old=before['old_manifest']
    if hashlib.sha256(adb.read_file(STORE+'/payload/agent')).hexdigest()!=old['sha256']:raise ValueError('Runtime/persistent mismatch')
    for d in ('payload.next','payload.previous'):
        adb.shell('test ! -e '+STORE+'/'+d+' && test ! -L '+STORE+'/'+d)

def update(adb, package):
    manifest=load_package(package)
    before=preflight(adb,manifest)
    check_persistent(adb, before)
    backup_root = Path(os.environ.get('AITO_BACKUP_DIR', ROOT.parent / 'runs'))
    run=backup_root/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_PERSISTENT_UPDATE')
    run.mkdir(parents=True, mode=0o700); backup=run/'previous';backup.mkdir()
    for name in ('agent','manifest.json','agent.log','.persistent','.sms-budget'):
        (backup/name).write_bytes(adb.read_file(REMOTE+'/'+name))
    (run/'before.json').write_text(json.dumps(before,indent=2)+'\n')
    for name in ('agent','manifest.json','SHA256SUMS'):
        (run/('persistent-old-'+name)).write_bytes(adb.read_file(STORE+'/payload/'+name))
    stage=STORE+'/payload.next'
    newmeta=run/'manifest.json';newmeta.write_bytes((json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
    checks=run/'SHA256SUMS';checks.write_bytes((manifest['sha256']+'  agent\n'+hashlib.sha256(newmeta.read_bytes()).hexdigest()+'  manifest.json\n').encode('ascii'))
    adb.shell('umask 077; mkdir '+stage)
    for source,name in ((package/'agent','agent'),(newmeta,'manifest.json'),(checks,'SHA256SUMS')):
        adb.call('push',str(source),stage+'/'+name)
        if hashlib.sha256(adb.read_file(stage+'/'+name)).digest()!=hashlib.sha256(source.read_bytes()).digest():raise ValueError('Staged checksum mismatch')
    adb.shell('chmod 700 '+stage+'/agent && chmod 600 '+stage+'/manifest.json '+stage+'/SHA256SUMS && cd '+stage+' && sha256sum -c SHA256SUMS && sync')
    result=install(adb,package,manifest,before)
    # The runtime updater preserves .persistent and lifecycle control files.
    if not result.get('subscription_confirmed'):raise ValueError('Runtime subscription missing; persistent version not changed')
    if adb.read_file(REMOTE+'/.persistent')!=(STORE+'\n').encode():raise ValueError('Persistence marker changed')
    try:
        adb.shell('test -f '+STORE+'/enabled && test ! -e '+STORE+'/deleted && mv '+STORE+'/payload '+STORE+'/payload.previous && (mv '+stage+' '+STORE+'/payload || { mv '+STORE+'/payload.previous '+STORE+'/payload; exit 1; }) && sync')
        adb.shell('cd '+STORE+'/payload && sha256sum -c SHA256SUMS')
        if hashlib.sha256(adb.read_file(STORE+'/payload/agent')).hexdigest()!=manifest['sha256']:raise ValueError('Persistent verification failed')
        verify_process(adb,str(result['agent_pid']),manifest['sha256'])
        if adb.read_file('/proc/sys/kernel/random/boot_id').decode().strip()!=before['boot_id']:raise ValueError('Boot changed')
        if adb.shell('readlink '+HOOK)!=b'/data/aito-autostart/usb-wrapper.sh':raise ValueError('Hook changed')
    except Exception:
        # Leave complete payloads and Mac backups intact for inspection.
        (run/'RECOVERY.txt').write_text('Inspect payload/payload.previous and running process before recovery. Mac previous/ contains original runtime. Do not reboot.\n')
        raise
    # Remove only the three known previous payload files. DEL remains complete.
    adb.shell('rm '+STORE+'/payload.previous/agent '+STORE+'/payload.previous/manifest.json '+STORE+'/payload.previous/SHA256SUMS && rmdir '+STORE+'/payload.previous && sync')
    (run/'after.log').write_bytes(adb.read_file(REMOTE+'/agent.log'))
    result.update(persistent_updated=True,sha256=manifest['sha256'],backup=str(run),cold_boot_verified=False)
    (run/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--package',type=Path,required=True);ap.add_argument('--serial',required=True)
    args=ap.parse_args();print(json.dumps(update(Adb(args.serial),args.package),indent=2))
