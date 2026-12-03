import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from install_native import Adb, ALLOWED_FW, REMOTE, load_package, tmp_is_volatile


class InstallerTests(unittest.TestCase):
    def test_longest_mount_match_and_readonly(self):
        self.assertTrue(tmp_is_volatile('/var/volatile/tmp', 'tmpfs /var/volatile tmpfs rw 0 0'))
        self.assertFalse(tmp_is_volatile('/var/volatile/tmp', 'root / ext4 rw 0 0'))
        self.assertFalse(tmp_is_volatile('/var/volatile/tmp', 'tmpfs /var/volatile tmpfs ro 0 0'))
        self.assertFalse(tmp_is_volatile('/var/volatile/tmp', 'tmpfs /var/volatile tmpfs rw 0 0\nx /var/volatile/tmp ext4 rw 0 0'))

    def test_explicit_serial(self):
        for serial in ('', 'afc; reboot', 'bad serial', '127.0.0.1:5555'):
            with self.assertRaises(ValueError): Adb(serial)

    def test_demo_and_corrupt_packages_refused_before_adb(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp); (p / 'agent').write_bytes(b'test')
            m = dict(version='0.2.0-research', demo=True, vehicle_executor=False,
                     installation_root=REMOTE, install_expiry=None,
                     sha256=hashlib.sha256(b'test').hexdigest(), firmware_sha256={x: '0'*64 for x in ALLOWED_FW})
            (p / 'manifest.json').write_text(json.dumps(m))
            with self.assertRaises(ValueError): load_package(p)
            m['demo']=False;(p/'manifest.json').write_text(json.dumps(m))
            self.assertFalse(load_package(p)['vehicle_executor'])
            (p/'agent').write_bytes(b'corrupt')
            with self.assertRaises(ValueError): load_package(p)


class DiscoveryTests(unittest.TestCase):
    def discover(self, listing, configurations):
        from unittest.mock import patch
        from install_native import discover_tbox
        calls=[]
        class Device:
            def __init__(self,serial):self.serial=serial
            def shell(self,command):
                calls.append((self.serial,command))
                profile=configurations[self.serial]
                if command=='id -u':return profile.get('uid',b'0')
                if command=='uname -m':return profile.get('arch',b'armv7l')
                if command.startswith('test '):
                    if not profile.get('files',True):raise ValueError('Not TBox')
                    return b''
                if command.startswith('pidof '):return profile.get('pids',b'123')
                raise AssertionError('Unexpected command: '+command)
        with patch('install_native.subprocess.run') as run,patch('install_native.Adb',Device):
            run.return_value.stdout=listing.encode()
            result=discover_tbox()
            self.assertEqual(run.call_args.args[0],['adb','devices','-l'])
        self.assertTrue(all('mkdir' not in command and 'push' not in command for _,command in calls))
        return result

    def test_select_tbox_among_hu_and_phone(self):
        selected=self.discover('List of devices attached\nhu device\nphone device\ntbox device usb:1-2\n',
                              {'hu':{'arch':b'aarch64'},'phone':{'uid':b'2000'},'tbox':{}})
        self.assertEqual(selected.serial,'tbox')

    def test_arm_linux_without_tbox_services_is_rejected(self):
        for profile in ({'files':False},{'pids':b''},{'pids':b'error'},{'uid':b'2000'},{'arch':b'x86_64'}):
            with self.subTest(profile=profile),self.assertRaisesRegex(ValueError,'TBox не найден'):
                self.discover('other device\n',{'other':profile})

    def test_offline_unauthorized_network_emulator_are_not_probed(self):
        with self.assertRaisesRegex(ValueError,'TBox не найден'):
            self.discover('a offline\nb unauthorized\n127.0.0.1:5555 device\nemulator-5554 device\n',{})

    def test_two_tboxes_do_not_choose_first(self):
        with self.assertRaisesRegex(ValueError,'Multiple TBoxes'):
            self.discover('one device\ntwo device\n',{'one':{},'two':{}})

    def test_duplicate_serial_is_ambiguous(self):
        with self.assertRaisesRegex(ValueError,'Ambiguous ADB'):
            self.discover('one device\none device\n',{'one':{}})

    def test_full_firmware_check_remains_mandatory(self):
        from install_native import preflight
        class Device:
            def __init__(self):self.commands=[]
            def shell(self,cmd):
                self.commands.append(cmd)
                if cmd=='id -u':return b'0'
                if cmd=='uname -m':return b'armv7l'
                if cmd=='readlink -f /tmp':return b'/var/volatile/tmp'
                if cmd=='pidof sms_probe || true':return b''
                if cmd.startswith('pidof '):return b'123'
                return b''
            def read_file(self,path):
                if path=='/proc/mounts':return b'tmpfs /var/volatile tmpfs rw 0 0\n'
                if path=='/data/mcm-core/log_config.txt':return b'0'
                return b'incompatible firmware'
        device=Device()
        with self.assertRaisesRegex(ValueError,'Firmware mismatch'):
            preflight(device,{'firmware_sha256':{p:'0'*64 for p in ALLOWED_FW}})
        self.assertFalse(any('mkdir' in cmd or 'chmod' in cmd for cmd in device.commands))

    def test_explicit_serial_cannot_bypass_identity_checks(self):
        from unittest.mock import patch
        from install_native import preflight
        with patch.object(Adb,'shell',return_value=b'2000'):
            with self.assertRaisesRegex(ValueError,'Not a root ARMv7 TBox'):
                preflight(Adb('headunit'),{})

    def test_one_command_cli_detects_and_checks_before_install(self):
        import contextlib
        import io
        from unittest.mock import patch, Mock
        from install_native import main
        adb=Mock(serial='tbox');manifest={'verified':True};before={'boot_id':'same'}
        with patch('sys.argv',['install.py','--install']), patch('install_native.load_package',return_value=manifest), patch('install_native.discover_tbox',return_value=adb) as discover, patch('install_native.preflight',return_value=before) as check, patch('install_native.install',return_value={'launch_requested':True}) as write, contextlib.redirect_stdout(io.StringIO()) as output:
            main()
        discover.assert_called_once_with();check.assert_called_once_with(adb,manifest)
        self.assertEqual(write.call_args.args[0],adb)
        self.assertEqual(write.call_args.args[2:],(manifest,before))
        self.assertEqual(json.loads(output.getvalue())['serial'],'tbox')


class EmbeddedPackageTests(unittest.TestCase):
    def test_manifest_upload_materializes_then_removes_local_file(self):
        from unittest.mock import Mock
        from install_native import upload_manifest
        uploaded=[]
        def capture(*args):
            self.assertEqual(args[0],'push')
            uploaded.append((Path(args[1]),json.loads(Path(args[1]).read_text(encoding='utf-8')),args[2]))
        adb=Mock();adb.call.side_effect=capture
        m={'sha256':'test','copyright':'Воронов'}
        upload_manifest(adb,m,'/tmp/manifest.next')
        self.assertEqual(uploaded[0][1:],(m,'/tmp/manifest.next'))
        self.assertFalse(uploaded[0][0].exists())

    def test_compact_manifest_is_data_not_executable_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'agent').write_bytes(b'test')
            m=dict(version='0.2.0-research',demo=False,vehicle_executor=False,
                   installation_root=REMOTE,install_expiry=None,
                   sha256=hashlib.sha256(b'test').hexdigest(),firmware_sha256={x:'0'*64 for x in ALLOWED_FW})
            sentinel=p/'must-not-exist'
            (p/'install.py').write_text('EMBEDDED_MANIFEST = '+repr(m)+'\nraise RuntimeError("never execute")\n')
            self.assertEqual(load_package(p),m)
            self.assertFalse(sentinel.exists())

if __name__ == '__main__': unittest.main()
