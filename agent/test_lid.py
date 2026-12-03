"""Charge-port contract tests; no vehicle I/O."""
import ctypes,tempfile,unittest
from pathlib import Path
from build_native import build
from test_native import Snapshot,Result,Command
from commands import parse

class Lid(ctypes.Structure):
    _fields_=[('received_at',ctypes.c_long),('valid',ctypes.c_int),('open',ctypes.c_int)]

class LidTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();out=Path(cls.tmp.name)/'build';build(out,'+12025550123',demo=True)
        cls.lib=ctypes.CDLL(str(out/'libcore.dylib'))
        cls.lib.lid_decode.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_long,ctypes.POINTER(Lid)]
        cls.lib.lid_admit.argtypes=[ctypes.POINTER(Snapshot),ctypes.POINTER(Lid),ctypes.c_int,ctypes.c_long,ctypes.c_int]
        cls.lib.lid_result.argtypes=[ctypes.POINTER(Result),ctypes.c_long,ctypes.c_uint32]
        cls.lib.lid_observed.argtypes=[ctypes.POINTER(Lid),ctypes.c_int,ctypes.c_long,ctypes.c_long]
        cls.lib.lid_frame.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
        cls.lib.parse_command.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(Command)]
        cls.lib.command_allowed_disabled.argtypes=[ctypes.POINTER(Command)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def packet(self,states):
        p=bytearray(3164);p[:6]=bytes.fromhex('0c58049f5404')
        for i,state in enumerate(states):
            start=158+424*i;p[start:start+8]=b'\xff'*8 if state is None else bytes([0,0,0,0,state<<5,0,0,0])
        for k in range(4):
            x=0
            for v in p[6+k*788:6+(k+1)*788]:x^=v
            p[6+3154+k]=x
        return bytes(p)
    def test_feedback_checksum_unavailable_and_disagreement(self):
        for states,valid,opened in [([0]*5,1,0),([1]*5,1,1),([None]*5,0,0),([None,1,None,None,None],1,1),([0,0,1,1,1],0,1)]:
            p=self.packet(states);s=Lid();self.assertEqual(self.lib.lid_decode(p,len(p),100,ctypes.byref(s)),0);self.assertEqual((s.valid,s.open),(valid,opened))
        p=bytearray(self.packet([1]*5));p[100]^=1;s=Lid(99,1,1)
        self.assertEqual(self.lib.lid_decode(bytes(p),len(p),100,ctypes.byref(s)),-1);self.assertEqual(s.valid,0)
        self.assertEqual(self.lib.lid_decode(bytes(p),183,100,ctypes.byref(s)),-1)
    def test_one_open_frame_and_standalone_case_insensitive_command(self):
        out=ctypes.create_string_buffer(12);self.assertEqual(self.lib.lid_frame(out,12),12)
        self.assertEqual(out.raw.hex(),'000890043107000000002101')
        self.assertEqual(self.lib.lid_frame(out,11),-1)
        for text in (b'cp',b'CP',b' Cp '):
            c=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),0);self.assertEqual(c.kind,9);self.assertEqual(self.lib.command_allowed_disabled(ctypes.byref(c)),0)
        for text in (b'cp0',b'cp ac24',b'fp'):
            c=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),-1)
        self.assertEqual(parse('cp')[0],'CP')
    def test_admission_remote_fresh_and_shared_speed_policy(self):
        s=Snapshot();s.valid=1;s.received_at=100;s.bcm=0;l=Lid(100,1,0)
        check=lambda online=1,now=101,speed=0:self.lib.lid_admit(ctypes.byref(s),ctypes.byref(l),online,now,speed)
        for speed in (0,-1,8191):self.assertEqual(check(speed=speed),0)
        for kwargs in [dict(speed=1),dict(now=104),dict(now=99),dict(online=0)]:self.assertEqual(check(**kwargs),-1)
        s.bcm=1;self.assertEqual(check(),-1);s.bcm=2;l.open=1;self.assertEqual(check(),1)
        l.valid=0;self.assertEqual(check(),-1)
    def test_result_and_fresh_post_ack_readback_both_needed(self):
        r=Result(102,1000,1000,33,1,0x1000)
        self.assertEqual(self.lib.lid_result(ctypes.byref(r),100,1000),1)
        r.reason=0x1097;self.assertEqual(self.lib.lid_result(ctypes.byref(r),100,1000),1)
        r.subtype=5;self.assertEqual(self.lib.lid_result(ctypes.byref(r),100,1000),0)
        r.subtype=33;r.received_at=121;self.assertEqual(self.lib.lid_result(ctypes.byref(r),100,1000),0)
        r.received_at=102;r.flag=0;r.reason=0x1004;self.assertEqual(self.lib.lid_result(ctypes.byref(r),100,1000),-1)
        l=Lid(103,1,1)
        self.assertEqual(self.lib.lid_observed(ctypes.byref(l),1,104,102),1)
        for online,now,ack in [(0,104,102),(1,107,102),(1,104,103)]:self.assertEqual(self.lib.lid_observed(ctypes.byref(l),online,now,ack),0)
        l.open=0;self.assertEqual(self.lib.lid_observed(ctypes.byref(l),1,104,102),0)

if __name__=='__main__':unittest.main()
