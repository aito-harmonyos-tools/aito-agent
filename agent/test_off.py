"""OFF admission/completion safety checks using captured MCU frames."""
import ctypes
import tempfile
import unittest
from pathlib import Path
from build_native import build
from test_native import Snapshot, Result

class OffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        out=Path(cls.tmp.name)/'build';build(out,'+12025550123',demo=True)
        cls.lib=ctypes.CDLL(str(out/'libcore.dylib'))
        cls.lib.rpc_off_admit.argtypes=[ctypes.POINTER(Snapshot),ctypes.c_int,ctypes.c_long]
        cls.lib.rpc_off_result.argtypes=[ctypes.POINTER(Result),ctypes.c_long,ctypes.c_uint32]
        cls.lib.rpc_decode.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_long,ctypes.POINTER(Snapshot),ctypes.POINTER(Result)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_admission_rejects_stale_normal_and_unknown_modes(self):
        s=Snapshot();s.valid=1;s.received_at=100;s.bcm=2;s.hvac=2
        check=lambda online=1,now=101:self.lib.rpc_off_admit(ctypes.byref(s),online,now)
        self.assertEqual(check(),0)
        for online,now in [(0,101),(1,104),(1,99)]:self.assertEqual(check(online,now),-1)
        for bcm,hvac in [(1,2),(255,2),(0,2),(2,255)]:
            s.bcm=bcm;s.hvac=hvac;self.assertEqual(check(),-1)
        for bcm in (0,2):
            s.bcm=bcm;s.hvac=1;self.assertEqual(check(),1)
        s.valid=0;self.assertEqual(check(),-1)
    def test_captured_success_refusal_and_stale_completion(self):
        s=Snapshot();r=Result()
        for hexdata,expected in [('000e019031086aee16926aee169205011097',1),('000e019031086aee08c06aee08c005001004',-1)]:
            raw=bytes.fromhex(hexdata)
            self.assertEqual(self.lib.rpc_decode(raw,len(raw),103,ctypes.byref(s),ctypes.byref(r)),2)
            header=r.header_time_a
            check=lambda sent=100,h=header:self.lib.rpc_off_result(ctypes.byref(r),sent,h)
            self.assertEqual(check(),expected)
            for sent,h in [(104,header),(82,header),(100,header+1),(100,header-31)]:self.assertEqual(check(sent,h),0)
            r.subtype=7;self.assertEqual(check(),0)
            r.subtype=5;r.flag=2;self.assertEqual(check(),0)
        r.flag=1;r.reason=0x1004;self.assertEqual(check(),0)
        r.reason=0x1000;self.assertEqual(check(),1)
        r.header_time_b=header-1;self.assertEqual(check(),0)

if __name__=='__main__':unittest.main()
