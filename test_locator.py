"""Offline FLASH/FIND contracts only. Never sends commands to a vehicle."""
import ctypes,tempfile,unittest
from pathlib import Path
from build_native import build
from test_native import Snapshot,Result,Command
from commands import parse

class LocatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();out=Path(cls.tmp.name)/'build';build(out,'+12025550123',demo=True)
        cls.lib=ctypes.CDLL(str(out/'libcore.dylib'))
        cls.lib.locator_frame.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int]
        cls.lib.locator_admit.argtypes=[ctypes.POINTER(Snapshot),ctypes.c_int,ctypes.c_long,ctypes.c_int,ctypes.c_int]
        cls.lib.locator_result.argtypes=[ctypes.POINTER(Result),ctypes.c_long,ctypes.c_uint32,ctypes.c_int]
        cls.lib.parse_command.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(Command)]
        cls.lib.command_allowed_disabled.argtypes=[ctypes.POINTER(Command)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_exact_whitelisted_frames(self):
        out=ctypes.create_string_buffer(12)
        for kind,hexdata in [(13,'000890043107000000000d01'),(10,'000890043107000000000a01')]:
            self.assertEqual(self.lib.locator_frame(out,12,kind),12);self.assertEqual(out.raw.hex(),hexdata)
        for kind in (0,1,3,7,33,255):self.assertEqual(self.lib.locator_frame(out,12,kind),-1)
        self.assertEqual(self.lib.locator_frame(out,11,10),-1)
    def test_parser_disabled_and_excluded_security_commands(self):
        for text,kind in [(b'flash',10),(b'FIND',11),(b' FiNd ',11)]:
            c=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),0);self.assertEqual(c.kind,kind);self.assertEqual(self.lib.command_allowed_disabled(ctypes.byref(c)),0)
            self.assertEqual(parse(text.decode())[0],text.decode().strip().upper())
        for text in (b'lock',b'unlock',b'trunk',b'trunk0',b'find flash',b'test find',b'flash1',b'find0',b'cp find'):
            c=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),-1)
    def test_fresh_remote_admission_unknown_speed_and_excluded_types(self):
        s=Snapshot();s.valid=1;s.received_at=100;s.bcm=0
        check=lambda now=101,online=1,speed=0,kind=10:self.lib.locator_admit(ctypes.byref(s),online,now,speed,kind)
        for kind in (10,13):
            for speed in (0,-1,8191,65535):self.assertEqual(check(speed=speed,kind=kind),1)
        for kwargs in [dict(now=104),dict(now=99),dict(online=0),dict(speed=1),dict(speed=4800),dict(speed=-2),dict(kind=1),dict(kind=3)]:self.assertEqual(check(**kwargs),0)
        s.bcm=1;self.assertEqual(check(),0);s.bcm=2;self.assertEqual(check(),1);s.valid=0;self.assertEqual(check(),0)
    def test_completion_subtype_reason_and_temporal_bounds(self):
        for kind in (10,13):
            r=Result(102,1000,1000,kind,1,0x1000)
            check=lambda:self.lib.locator_result(ctypes.byref(r),100,1000,kind)
            self.assertEqual(check(),1)
            for field,value in [('subtype',5),('reason',0x1097),('reason',0x1008),('flag',2),('received_at',99),('received_at',121),('header_time_a',999),('header_time_b',1031)]:
                old=getattr(r,field);setattr(r,field,value);self.assertEqual(check(),0);setattr(r,field,old)
            r.flag=0;r.reason=0x1004;self.assertEqual(check(),-1)

if __name__=='__main__':unittest.main()
