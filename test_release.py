"""No vehicle I/O: release obfuscation, phone admission and archive contents."""
import ctypes
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from build_release import protected_build, release, NAMES, OLLVM_PLUGIN
from test_native import Command, event
from commands import parse

class ReleaseDefaultsTests(unittest.TestCase):
    def test_missing_plugin_blocks_default_release_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch('build_release.OLLVM_PLUGIN',root/'missing.so'), patch('build_release.protected_build') as builder:
                with self.assertRaisesRegex(ValueError,'No fallback'):
                    release('+12025550123',root/'release')
                builder.assert_not_called()
            self.assertFalse((root/'release').exists())
            self.assertFalse((root/'release.zip').exists())

    def test_cli_enables_ollvm_by_default_with_explicit_development_override(self):
        from build_release import main
        for flags,expected in (([],True),(['--ollvm'],True),(['--no-ollvm'],False)):
            with self.subTest(flags=flags), patch('sys.argv',['build_release.py','--phone','+12025550123','--out','unused',*flags]), patch('build_release.release',return_value={}) as builder, patch('builtins.print'):
                main()
                self.assertIs(builder.call_args.args[2],expected)

class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.out=Path(cls.tmp.name)/'build'
        cls.manifest=protected_build(cls.out,'+12025550123',demo=True,plugin=getattr(cls,'plugin',None))
        cls.lib=ctypes.CDLL(str(cls.out/'libcore.dylib'))
        for name in NAMES:
            if name!='agent':getattr(cls.lib,'aito_literals_init_'+name)()
        cls.lib.parse_command.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.POINTER(Command)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_parser_reference_all_temperatures(self):
        for half in range(35,66):
            t=str(half//2)+('.5' if half%2 else '')
            for prefix in ('AC','W','C'):
                text=(prefix+t).lower().encode();c=Command()
                self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),0)
                self.assertEqual(c.temperature_half_c,parse(text.decode())[1][0].value)
        for text in (b'AC24 H2 DF',b'h0 df0',b's',b'CP',b'flash',b'find',b'I16',b'i 6',b'i32'):
            c=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),0)
        for text in (b'lock',b'ac99',b'del s',b'ac24+h2',b'launch',b'engine',b'dummy',b'I0',b'I33',b'I16 AC24'):
            c=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),-1)
    def test_owner_only_and_admin_after_masking(self):
        for number,accepted in [('+12025550123',True),('12025550123',True),('+12025550124',False)]:
            root=Path(self.tmp.name)/('state'+number);root.mkdir()
            result=subprocess.run([str(self.out/'agent_host'),str(root)],input=event('DIS',number)+event('ENA',number)+event('DIS',number),capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual((root/'.disabled').exists(),accepted)
    def test_binary_has_no_plain_phone_or_static_symbols(self):
        data=(self.out/'agent').read_bytes()
        for text in (b'+12025550123',b'AITO OK',b'AITO ERR',b'MagicRecvSignal',b'/tmp/dbus-neu'):
            self.assertNotIn(text,data)
        self.assertEqual(data[:6],b'\x7fELF\x01\x01')
        self.assertEqual(self.manifest['sha256'],__import__('hashlib').sha256(data).hexdigest())
    def test_wire_allowlists_unchanged(self):
        self.lib.comfort_frame.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_int]
        for kind,value,expected in [(1,2,'000a900431070000000004220000'),(3,1,'000890043107000000000f01')]:
            buf=ctypes.create_string_buffer(14);n=self.lib.comfort_frame(buf,14,kind,value)
            self.assertEqual(buf.raw[:n].hex(),expected)
        self.assertEqual(self.lib.comfort_frame(ctypes.create_string_buffer(14),14,4,1),-1)
    def test_distribution_has_no_sources_or_owner_header(self):
        out=Path(self.tmp.name)/'friend'
        result=release('+12025550124',out,ollvm=bool(getattr(self,'plugin',None)))
        expected={'agent','install.py','Инструкция.txt','Инструкция_ADB.txt'}
        self.assertEqual({p.name for p in out.iterdir()},expected)
        from install_native import load_package
        metadata=load_package(out)
        self.assertNotIn('+12025550124',json.dumps(metadata))
        self.assertFalse((out/'manifest.json').exists())
        with zipfile.ZipFile(result['archive']) as z:self.assertEqual({Path(n).name for n in z.namelist()},expected)
        self.assertEqual((out/'Инструкция.txt').read_bytes(), (Path(__file__).parent/'RELEASE_INSTALL.txt').read_bytes())
        installer=(out/'install.py').read_text()
        self.assertNotIn('LICENSE_TEXT',installer)
        self.assertNotIn('декомпиляция',installer)
        self.assertNotIn('--license',installer)
        data=(out/'agent').read_bytes()
        self.assertIn('Воронов Алексей Сергеевич'.encode(),data)
        self.assertIn('декомпиляция'.encode(),data)
        # Embedded checks run before discovery; a modified binary must be rejected.
        (out/'agent').write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError,'checksum mismatch'):load_package(out)
        cli=subprocess.run([__import__('sys').executable,str(out/'install.py')],capture_output=True,text=True)
        self.assertNotEqual(cli.returncode,0);self.assertIn('checksum mismatch',cli.stderr)
        with self.assertRaises(ValueError):release('+12025550124',out)

class OLLVMReleaseTests(ReleaseTests):
    plugin=OLLVM_PLUGIN
    @classmethod
    def setUpClass(cls):
        if not cls.plugin.is_file():raise unittest.SkipTest('Optional local OLLVM plugin not built')
        super().setUpClass()
    def test_plugin_profile_recorded(self):
        self.assertEqual(self.manifest['llvm_obfuscator']['profile'],'core.c only: flattening + substitution')

if __name__=='__main__':unittest.main()
