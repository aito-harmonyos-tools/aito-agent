"""Mock TBox filesystem: update staging, swap, rollback, preserved user state."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from install_native import REMOTE, replace_agent, verify_process, preflight

H=lambda data:hashlib.sha256(data).hexdigest()
class FakeDevice:
    def __init__(self,old):
        self.files={REMOTE+'/agent':b'old',REMOTE+'/manifest.json':json.dumps(old).encode(),
                    REMOTE+'/.sms-budget':b'budget',REMOTE+'/.disabled':b'',
                    REMOTE+'/agent.log':b'log',REMOTE+'/.comfort-pending':b'keep'}
        self.pid='100';self.calls=[];self.corrupt_stage=False;self.changed_boot=False
    def shell(self,c):
        self.calls.append(c)
        if c=='pidof agent || true':return self.pid.encode()
        if c.startswith('pidof '):return b'50'
        if c.startswith('test ! -e '):
            name=c.split()[3]
            if name in self.files:raise ValueError('staged file exists')
            return b''
        if c.startswith('chmod '):return b''
        if c.startswith('mv '):
            _,src,dst=c.split();self.files[dst]=self.files.pop(src);return b''
        if c.startswith('rm '):
            for name in c.split()[1:]:
                if name=='-f':continue
                self.files.pop(name,None)
            return b''
        if c.startswith('if test -f '):return b'EXISTS' if c.split()[3].rstrip(';') in self.files else b''
        raise AssertionError('Unexpected command '+c)
    def read_file(self,p):
        if p=='/proc/sys/kernel/random/boot_id':return b'other' if self.changed_boot else b'boot'
        return self.files[p]
    def call(self,*args):
        assert args[0]=='push'
        content=Path(args[1]).read_bytes()
        if self.corrupt_stage and args[2].endswith('/agent.next'):content=b'bad'
        self.files[args[2]]=content

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.package=Path(self.tmp.name);(self.package/'agent').write_bytes(b'new')
        self.old={'sha256':H(b'old'),'owner_fingerprint':'same'}
        self.new={'sha256':H(b'new'),'owner_fingerprint':'same'}
        self.before={'old_manifest':self.old,'old_pid':'100','boot_id':'boot','oem_pids':{'magic':'50','RpcService':'50','mcm_ril_service':'50'}}
        self.adb=FakeDevice(self.old);self.stops=[];self.starts=[]
    def tearDown(self):self.tmp.cleanup()
    def stop(self,adb,pid,expected):
        self.assertIn(expected,(self.old['sha256'],self.new['sha256']))
        self.stops.append((pid,expected));adb.pid=''
    def start(self,adb,expected):
        self.starts.append(expected);adb.pid='200' if expected==self.new['sha256'] else '300';return adb.pid
    def run_update(self,start=None):
        with patch('install_native.stop_verified',side_effect=self.stop),patch('install_native.start_verified',side_effect=start or self.start):
            return replace_agent(self.adb,self.package,self.new,self.before)
    def test_success_preserves_budget_disabled_marker_log_and_other_state(self):
        retained={k:v for k,v in self.adb.files.items() if not k.endswith('/agent') and not k.endswith('/manifest.json')}
        result=self.run_update();self.assertTrue(result['updated']);self.assertEqual(self.adb.files[REMOTE+'/agent'],b'new')
        for k,v in retained.items():self.assertEqual(self.adb.files[k],v)
        self.assertFalse(any(k.endswith(('.next','.prev')) for k in self.adb.files))
        self.assertEqual(self.stops,[('100',self.old['sha256'])])
    def test_stopped_installation_without_sms_budget_can_be_updated(self):
        self.before['old_pid']='';self.adb.pid=''
        self.adb.files.pop(REMOTE+'/.sms-budget')
        self.assertTrue(self.run_update()['updated'])
        self.assertFalse(self.stops)

    def test_bad_upload_never_stops_running_old_agent(self):
        self.adb.corrupt_stage=True
        with self.assertRaisesRegex(ValueError,'previous installation preserved'):self.run_update()
        self.assertEqual(self.stops,[]);self.assertEqual(self.adb.files[REMOTE+'/agent'],b'old');self.assertEqual(self.adb.pid,'100')
    def test_new_start_failure_rolls_back_and_restarts_old(self):
        def fail(adb,h):
            if h==self.new['sha256']:
                adb.pid='200';raise ValueError('new startup failed')
            return self.start(adb,h)
        with self.assertRaisesRegex(ValueError,'previous installation preserved'):self.run_update(fail)
        self.assertEqual(self.adb.files[REMOTE+'/agent'],b'old')
        self.assertEqual(json.loads(self.adb.files[REMOTE+'/manifest.json']),self.old)
        self.assertEqual(self.adb.pid,'300');self.assertEqual(len(self.stops),2)
    def test_unknown_staged_files_and_reboot_prevent_replacement(self):
        self.adb.files[REMOTE+'/agent.next']=b'unrelated'
        with self.assertRaisesRegex(ValueError,'staged file exists'):self.run_update()
        self.assertFalse(self.stops);self.adb.files.pop(REMOTE+'/agent.next');self.adb.changed_boot=True
        with self.assertRaisesRegex(ValueError,'rebooted'):self.run_update()
        self.assertFalse(self.stops)
    def test_process_pid_path_and_hash_must_all_match(self):
        class Device:
            def shell(self,c):return b'/oemapp/magic'
            def read_file(self,p):return b'old'
        for pid in ('', '1;reboot','100 101'):
            with self.assertRaises(ValueError):verify_process(Device(),pid,H(b'old'))
        with self.assertRaisesRegex(ValueError,'another program'):verify_process(Device(),'100',H(b'old'))

class UpdateAdmissionTests(unittest.TestCase):
    def test_other_owner_is_rejected_before_mutation(self):
        class Device:
            def shell(self,c):
                if c=='readlink -f /tmp':return b'/var/volatile/tmp'
                if c.startswith('if test -e '):return b'EXISTS'
                if c=='pidof sms_probe || true':return b''
                if c.startswith('pidof '):return b'50'
                if c.startswith('test '):return b''
                raise AssertionError(c)
            def read_file(self,p):
                if p=='/proc/mounts':return b'tmpfs /var/volatile tmpfs rw 0 0'
                if p=='/data/mcm-core/log_config.txt':return b'0'
                if p=='/proc/sys/kernel/random/boot_id':return b'boot'
                if p==REMOTE+'/manifest.json':return json.dumps({'version':'0.2.0-research','installation_root':REMOTE,'owner_fingerprint':'other'}).encode()
                raise AssertionError(p)
        with patch('install_native.identify_tbox'),self.assertRaisesRegex(ValueError,'different phone'):
            preflight(Device(),{'firmware_sha256':{},'owner_fingerprint':'same'})

if __name__=='__main__':unittest.main()
