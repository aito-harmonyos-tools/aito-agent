"""ADB installer with read-only TBox discovery. Default is read-only preflight.

No action on import, no OEM restarts, no GPIO or boot scripts. Checksums detect
accidental corruption, not malicious package substitution. A public release
additionally needs pinned package signatures and live compatibility validation.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

EMBEDDED_MANIFEST = None

REMOTE = '/tmp/aito_sms_v2'
ALLOWED_FW = {'lib/libc-2.22.so', 'lib/libdl-2.22.so', 'usr/lib/libmcm.so.0.0.0', 'usr/lib/libql_peripheral.so.0.0.0',
              'usr/bin/mcm_ril_service', 'oemapp/magic', 'oemapp/RpcService'}


class Adb:
    def __init__(self, serial):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', serial):
            raise ValueError('Explicit USB device serial required')
        self.serial = serial

    def call(self, *args):
        return subprocess.run(['adb', '-s', self.serial, *args], check=True,
                              capture_output=True, timeout=30).stdout

    def shell(self, command):
        # Legacy adb may lose shell exit codes; also verify a success marker.
        output = self.call('exec-out', 'sh', '-c', command + ' && echo AITO_CHECK_OK')
        if not output.rstrip().endswith(b'AITO_CHECK_OK'):
            raise ValueError('Remote command failed: ' + command)
        return output[:output.rfind(b'AITO_CHECK_OK')].strip()

    def read_file(self, path):
        return self.call('exec-out', 'cat', path)


def identify_tbox(adb):
    """Small read-only identity check, independent of install directory state."""
    if adb.shell('id -u') != b'0' or adb.shell('uname -m') != b'armv7l':
        raise ValueError('Not a root ARMv7 TBox')
    adb.shell('test -f /oemapp/magic && test -f /oemapp/RpcService '
              '&& test -f /usr/lib/libmcm.so.0.0.0 '
              '&& test -S /tmp/dbus-neu && test -f /tmp/mcm_service_ready.flag')
    for name in ('magic', 'RpcService', 'mcm_ril_service'):
        pids = adb.shell('pidof ' + name).split()
        if not pids or not all(pid.isdigit() for pid in pids):
            raise ValueError('TBox service unavailable: ' + name)


def discover_tbox():
    listing = subprocess.run(['adb', 'devices', '-l'], check=True,
                             capture_output=True, timeout=15).stdout.decode(errors='replace')
    candidates, seen = [], set()
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] != 'device':
            continue
        serial = fields[0]
        if serial.startswith('emulator-') or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', serial):
            continue
        if serial in seen:
            raise ValueError('Ambiguous ADB listing; disconnect duplicate devices')
        seen.add(serial)
        adb = Adb(serial)
        try:
            identify_tbox(adb)
        except (ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            continue
        candidates.append(adb)
    if not candidates:
        raise ValueError('TBox не найден. Проверьте USB-подключение, разрешение ADB и включён ли автомобиль')
    if len(candidates) > 1:
        raise ValueError('Multiple TBoxes found: ' + ', '.join(a.serial for a in candidates) +
                         '. Disconnect the others or use --serial SERIAL')
    return candidates[0]


def tmp_is_volatile(resolved, mounts):
    matches = []
    for line in mounts.splitlines():
        fields = line.split()
        if len(fields) < 4: continue
        mount = fields[1]
        if resolved == mount or resolved.startswith(mount.rstrip('/') + '/'):
            matches.append((len(mount), fields[2], fields[3].split(',')))
    if not matches: return False
    _, filesystem, flags = max(matches)
    return filesystem == 'tmpfs' and 'rw' in flags


def load_package(package):
    if EMBEDDED_MANIFEST is not None:
        m = EMBEDDED_MANIFEST
    elif (package / 'manifest.json').is_file():
        m = json.loads((package / 'manifest.json').read_text())
    else:
        # Read data from a compact package without executing its installer.
        tree = ast.parse((package / 'install.py').read_text(encoding='utf-8'))
        values = [ast.literal_eval(node.value) for node in tree.body
                  if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'EMBEDDED_MANIFEST' for t in node.targets)]
        if len(values) != 1 or not isinstance(values[0], dict):
            raise ValueError('Package compatibility data missing')
        m = values[0]
    if m.get('version') != '0.2.0-research' or m.get('vehicle_executor') not in (False, 'climate_off_only', 'climate_ac_off', 'climate_comfort_trial'):
        raise ValueError('Unrecognized research package')
    if m.get('demo') is not False:
        raise ValueError('Demo phone build cannot be installed')
    if m.get('installation_root') != REMOTE or m.get('install_expiry') is not None:
        raise ValueError('Unexpected install policy')
    if set(m.get('firmware_sha256', {})) != ALLOWED_FW:
        raise ValueError('Unexpected firmware paths')
    if hashlib.sha256((package / 'agent').read_bytes()).hexdigest() != m['sha256']:
        raise ValueError('Agent checksum mismatch')
    return m


def verify_process(adb, pid, expected_hash):
    if not re.fullmatch(r'[1-9][0-9]{0,9}', pid):
        raise ValueError('Ambiguous agent PID')
    if adb.shell('readlink /proc/'+pid+'/exe').decode() not in (REMOTE+'/agent','/var/volatile/tmp/aito_sms_v2/agent'):
        raise ValueError('Agent PID belongs to another program')
    if hashlib.sha256(adb.read_file('/proc/'+pid+'/exe')).hexdigest()!=expected_hash:
        raise ValueError('Agent process checksum mismatch')


def stop_verified(adb, pid, expected_hash):
    verify_process(adb,pid,expected_hash)
    adb.shell('kill -TERM '+pid)
    for _ in range(48):
        if not adb.shell('pidof agent || true'):return
        time.sleep(.25)
    raise ValueError('Agent did not stop; replacement cancelled')


def start_verified(adb, expected_hash):
    offset=len(adb.read_file(REMOTE+'/agent.log'))
    adb.shell('cd '+REMOTE+' && (nohup ./agent --run </dev/null >/dev/null 2>&1 & )')
    for _ in range(32):
        time.sleep(.25)
        pid=adb.shell('pidof agent || true').decode()
        if not pid:continue
        verify_process(adb,pid,expected_hash)
        added=adb.read_file(REMOTE+'/agent.log')[offset:]
        try:events=[json.loads(line) for line in added.decode().splitlines()]
        except (ValueError,UnicodeError):continue
        last={e.get('event'):e.get('value') for e in events}
        if last.get('started_no_install_expiry') is not None and last.get('rpc_watch_open_result')==0 and last.get('sms_reply_journal_ready')==1 and last.get('sms_subscribed_research_comfort_trial')==1:
            return pid
    raise ValueError('New agent startup not confirmed')


def replace_agent(adb, package, manifest, before):
    old=before['old_manifest'];old_hash=old['sha256'];new_hash=manifest['sha256']
    boot=before['boot_id'];names=tuple(before['oem_pids'])
    def unchanged():
        if adb.read_file('/proc/sys/kernel/random/boot_id').decode().strip()!=boot:
            raise ValueError('TBox rebooted during update')
        if {n:adb.shell('pidof '+n).decode() for n in names}!=before['oem_pids']:
            raise ValueError('OEM processes changed during update')
    unchanged()
    for name in ('agent.next','manifest.next','agent.prev','manifest.prev'):
        adb.shell('test ! -e '+REMOTE+'/'+name+' && test ! -L '+REMOTE+'/'+name)
    staged=False;stopped=False;promoting=False
    try:
        staged=True
        adb.call('push',str(package/'agent'),REMOTE+'/agent.next')
        upload_manifest(adb,manifest,REMOTE+'/manifest.next')
        if hashlib.sha256(adb.read_file(REMOTE+'/agent.next')).hexdigest()!=new_hash:
            raise ValueError('Staged binary checksum mismatch')
        if json.loads(adb.read_file(REMOTE+'/manifest.next'))!=manifest:
            raise ValueError('Staged metadata mismatch')
        adb.shell('chmod 700 '+REMOTE+'/agent.next && chmod 600 '+REMOTE+'/manifest.next')
        unchanged()
        pid=adb.shell('pidof agent || true').decode()
        if pid!=before['old_pid']:raise ValueError('Agent changed during update')
        if pid:stop_verified(adb,pid,old_hash)
        stopped=True
        has_budget=adb.shell('if test -f '+REMOTE+'/.sms-budget; then echo EXISTS; fi')==b'EXISTS'
        budget=adb.read_file(REMOTE+'/.sms-budget') if has_budget else None
        unchanged();promoting=True
        adb.shell('mv '+REMOTE+'/agent '+REMOTE+'/agent.prev')
        adb.shell('mv '+REMOTE+'/manifest.json '+REMOTE+'/manifest.prev')
        adb.shell('mv '+REMOTE+'/agent.next '+REMOTE+'/agent')
        adb.shell('mv '+REMOTE+'/manifest.next '+REMOTE+'/manifest.json')
        new_pid=start_verified(adb,new_hash)
        unchanged()
        if budget is not None and not adb.read_file(REMOTE+'/.sms-budget').startswith(budget):
            raise ValueError('SMS budget changed unexpectedly')
    except Exception as error:
        # Restore only this receiver's verified files. Never kill OEM or unknown PIDs.
        try:
            unchanged()
            if promoting:
                pid=adb.shell('pidof agent || true').decode()
                if pid:stop_verified(adb,pid,new_hash)
                backup=adb.read_file(REMOTE+'/agent.prev')
                if hashlib.sha256(backup).hexdigest()!=old_hash:
                    raise ValueError('Rollback backup checksum mismatch')
                adb.shell('mv '+REMOTE+'/agent.prev '+REMOTE+'/agent')
                # The metadata move may have failed before it created a backup.
                present=adb.shell('if test -f '+REMOTE+'/manifest.prev; then echo EXISTS; fi')
                if present==b'EXISTS':
                    if json.loads(adb.read_file(REMOTE+'/manifest.prev'))!=old:
                        raise ValueError('Rollback metadata mismatch')
                    adb.shell('mv '+REMOTE+'/manifest.prev '+REMOTE+'/manifest.json')
            if stopped and before['old_pid']:
                start_verified(adb,old_hash)
            if staged:adb.shell('rm -f '+REMOTE+'/agent.next '+REMOTE+'/manifest.next')
        except Exception as rollback_error:
            raise ValueError('Update interrupted; recovery needs inspection: '+str(rollback_error)) from error
        raise ValueError('Update cancelled; previous installation preserved: '+str(error)) from error
    adb.shell('rm '+REMOTE+'/agent.prev '+REMOTE+'/manifest.prev')
    return {'updated':True,'installed':True,'agent_pid':int(new_pid),'subscription_confirmed':True,
            'settings_preserved':True,'car_commands_sent':False}


def preflight(adb, manifest):
    identify_tbox(adb)
    resolved = adb.shell('readlink -f /tmp').decode()
    if not tmp_is_volatile(resolved, adb.read_file('/proc/mounts').decode()):
        raise ValueError('/tmp is not verified writable tmpfs')
    adb.shell('test ! -L ' + REMOTE)
    existing = adb.shell('if test -e ' + REMOTE + '; then echo EXISTS; fi') == b'EXISTS'
    if adb.shell('pidof sms_probe || true'):
        raise ValueError('Existing WEEK1/probe receiver; do not install a second controller')
    adb.shell('test -S /tmp/dbus-neu && test -f /tmp/mcm_service_ready.flag')
    if adb.read_file('/data/mcm-core/log_config.txt').strip() not in (b'0', b'1'):
        raise ValueError('Unsupported logger mode; will not change OEM setting')
    for path, expected in manifest['firmware_sha256'].items():
        if hashlib.sha256(adb.read_file('/' + path)).hexdigest() != expected:
            raise ValueError('Firmware mismatch: ' + path)
    pids = {name: adb.shell('pidof ' + name).decode() for name in ('magic', 'RpcService', 'mcm_ril_service')}
    boot = adb.read_file('/proc/sys/kernel/random/boot_id').decode().strip()
    result = {'boot_id': boot, 'oem_pids': pids, 'resolved_tmp': resolved}
    if existing:
        adb.shell('test -d '+REMOTE+' && test ! -L '+REMOTE+'/agent && test ! -L '+REMOTE+'/manifest.json')
        old = json.loads(adb.read_file(REMOTE+'/manifest.json'))
        if old.get('installation_root')!=REMOTE or old.get('version')!='0.2.0-research':
            raise ValueError('Existing directory is not a recognized AITO agent')
        if not old.get('owner_fingerprint') or old['owner_fingerprint']!=manifest.get('owner_fingerprint'):
            raise ValueError('Update belongs to a different phone number')
        if hashlib.sha256(adb.read_file(REMOTE+'/agent')).hexdigest()!=old.get('sha256'):
            raise ValueError('Existing agent checksum mismatch')
        pid=adb.shell('pidof agent || true').decode()
        if pid:
            verify_process(adb,pid,old['sha256'])
        result.update(existing=True,old_manifest=old,old_pid=pid)
    return result


def upload_manifest(adb, manifest, destination):
    # Internal TBox metadata is generated on demand, not shipped as a separate file.
    with tempfile.TemporaryDirectory(prefix='aito-install-') as directory:
        path = Path(directory) / 'manifest.json'
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        adb.call('push', str(path), destination)


def install(adb, package, manifest, before):
    if before.get('existing'):
        return replace_agent(adb,package,manifest,before)
    # Atomic directory reservation for a first install.
    adb.shell('umask 077; mkdir ' + REMOTE)
    adb.call('push', str(package / 'agent'), REMOTE + '/agent')
    upload_manifest(adb, manifest, REMOTE + '/manifest.json')
    if hashlib.sha256(adb.read_file(REMOTE + '/agent')).hexdigest() != manifest['sha256']:
        raise ValueError('Upload mismatch; agent not started')
    adb.shell('chmod 700 ' + REMOTE + '/agent && chmod 600 ' + REMOTE + '/manifest.json')
    if adb.read_file('/proc/sys/kernel/random/boot_id').decode().strip() != before['boot_id']:
        raise ValueError('Device rebooted during install; no automatic restart')
    adb.shell('cd ' + REMOTE + ' && (nohup ./agent --run </dev/null >/dev/null 2>&1 & )')
    after = {name: adb.shell('pidof ' + name).decode() for name in before['oem_pids']}
    if after != before['oem_pids']:
        raise ValueError('OEM processes changed; inspect logs, do not retry')
    return {'launch_requested': True, 'subscription_confirmed': False,
            'next_check': REMOTE + '/agent.log', 'car_commands_sent': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--serial', help='Optional explicit USB serial; default: detect the only TBox')
    parser.add_argument('--install', action='store_true', help='Default: read-only preflight')
    args = parser.parse_args()
    try:
        manifest = load_package(args.package)
        adb = Adb(args.serial) if args.serial else discover_tbox()
        adb.shell('test ! -e ' + REMOTE + '/.persistent && test ! -e /oemdata/aito-autostart')
        before = preflight(adb, manifest)
        result = install(adb, args.package, manifest, before) if args.install else {'preflight_passed': True, 'installed': False}
        result['serial'] = adb.serial
    except FileNotFoundError as exc:
        parser.exit(2, 'Error: adb or a package file is missing: ' + str(exc) + '\n')
    except (ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, 'Error: ' + str(exc) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__': main()
