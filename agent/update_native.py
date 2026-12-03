"""Explicit update of an identified /tmp research receiver; no vehicle command.

Requires both old and new packages. Stops only the verified agent PID, preserves
SMS budget and control markers, and checks OEM processes and boot identity.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time
from datetime import datetime, timezone
from install_native import Adb, load_package, tmp_is_volatile, REMOTE, upload_manifest


def update(adb, old_package, package):
    old, new = load_package(old_package), load_package(package)
    def require(ok, message):
        if not ok: raise RuntimeError(message)
    def digest(data):return hashlib.sha256(data).hexdigest()
    require(old['owner_fingerprint']==new['owner_fingerprint'],'Owner mismatch')
    require(adb.shell('id -u')==b'0' and adb.shell('uname -m')==b'armv7l','Wrong target')
    require(tmp_is_volatile(adb.shell('readlink -f /tmp').decode(),adb.read_file('/proc/mounts').decode()),'Not volatile tmpfs')
    for path, expected in new['firmware_sha256'].items():
        require(digest(adb.read_file('/'+path))==expected,'Firmware mismatch: '+path)
    require(json.loads(adb.read_file(REMOTE+'/manifest.json'))['sha256']==old['sha256'],'Unexpected live manifest')
    require(digest(adb.read_file(REMOTE+'/agent'))==old['sha256'],'Unexpected live binary')
    require(not adb.shell('pidof sms_probe || true'),'Another receiver present')
    pid=adb.shell('pidof agent').decode();require(pid.isdecimal(),'Ambiguous agent PID')
    require(adb.shell('readlink /proc/'+pid+'/exe').decode() in (REMOTE+'/agent','/var/volatile/tmp/aito_sms_v2/agent'),'Unexpected executable path')
    boot=adb.read_file('/proc/sys/kernel/random/boot_id')
    names=('magic','RpcService','mcm_ril_service');oem={n:adb.shell('pidof '+n).decode() for n in names}
    budget=adb.read_file(REMOTE+'/.sms-budget')
    run=Path('runs')/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_UPDATE');run.mkdir(mode=0o700)
    (run/'before.json').write_text(json.dumps(dict(boot_id=boot.decode().strip(),pid=pid,oem_pids=oem,sha256=old['sha256']),indent=2))
    (run/'before.log').write_bytes(adb.read_file(REMOTE+'/agent.log'))
    for filename in ('agent.next','manifest.next'):
        adb.shell('test ! -e '+REMOTE+'/'+filename+' && test ! -L '+REMOTE+'/'+filename)
    adb.call('push',str(package/'agent'),REMOTE+'/agent.next')
    upload_manifest(adb,new,REMOTE+'/manifest.next')
    require(digest(adb.read_file(REMOTE+'/agent.next'))==new['sha256'],'Upload mismatch')
    require(adb.read_file(REMOTE+'/manifest.next')==(json.dumps(new,ensure_ascii=False,indent=2)+'\n').encode(),'Manifest upload mismatch')
    adb.shell('chmod 700 '+REMOTE+'/agent.next && chmod 600 '+REMOTE+'/manifest.next')
    require(adb.read_file('/proc/sys/kernel/random/boot_id')==boot,'Boot changed')
    require(digest(adb.read_file('/proc/'+pid+'/exe'))==old['sha256'],'PID changed')
    adb.shell('kill -TERM '+pid)
    for _ in range(48):
        if not adb.shell('pidof agent || true'):break
        time.sleep(.25)
    else:raise RuntimeError('Agent still running; staged files retained')
    require(adb.read_file('/proc/sys/kernel/random/boot_id')==boot,'Boot changed after stop')
    require(adb.read_file(REMOTE+'/.sms-budget').startswith(budget),'SMS budget changed')
    adb.shell('mv '+REMOTE+'/agent.next '+REMOTE+'/agent && mv '+REMOTE+'/manifest.next '+REMOTE+'/manifest.json')
    adb.shell('cd '+REMOTE+' && (nohup ./agent --run </dev/null >/dev/null 2>&1 & )')
    time.sleep(3)
    pid=adb.shell('pidof agent').decode();require(pid.isdecimal(),'New receiver not running')
    require(digest(adb.read_file('/proc/'+pid+'/exe'))==new['sha256'],'New process hash mismatch')
    require(adb.read_file('/proc/sys/kernel/random/boot_id')==boot,'Boot changed after start')
    require({n:adb.shell('pidof '+n).decode() for n in names}==oem,'OEM processes changed')
    log=adb.read_file(REMOTE+'/agent.log');(run/'after.log').write_bytes(log)
    events=[json.loads(line) for line in log.decode().splitlines()]
    start=max(i for i,e in enumerate(events) if e['event']=='started_no_install_expiry')
    last={e['event']:e['value'] for e in events[start:]}
    require(last.get('sms_reply_journal_ready')==1,'SMS budget unavailable')
    require(last.get('sms_subscribed_research_comfort_trial')==1,'Subscription unavailable')
    require(last.get('rpc_watch_open_result')==0,'RPC watcher unavailable')
    result=dict(installed=True,agent_pid=int(pid),boot_id=boot.decode().strip(),sha256=new['sha256'],oem_unchanged=True,budget_preserved=True,run=str(run),vehicle_commands_sent_by_installer=False)
    (run/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--serial',required=True);p.add_argument('--old-package',type=Path,required=True);p.add_argument('--package',type=Path,required=True)
    args=p.parse_args();print(json.dumps(update(Adb(args.serial),args.old_package,args.package)))
