import ctypes,json,tempfile,unittest
from pathlib import Path
from build_native import build
from test_native import Snapshot,Result,Command
from commands import parse

class Comfort(ctypes.Structure):
    _fields_=[('received_at',ctypes.c_long)]+[(x,ctypes.c_int) for x in ('valid','heat_left','heat_right','rear_left','rear_right','vent_left','vent_right','front','rear')]

class ComfortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();out=Path(cls.tmp.name)/'build';build(out,'+12025550123',demo=True)
        cls.lib=ctypes.CDLL(str(out/'libcore.dylib'))
        cls.lib.comfort_frame.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_int]
        cls.lib.comfort_decode.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_long,ctypes.POINTER(Comfort)]
        cls.lib.comfort_admit.argtypes=[ctypes.POINTER(Snapshot),ctypes.POINTER(Comfort),ctypes.c_int,ctypes.c_long,ctypes.c_int,ctypes.c_int,ctypes.c_int]
        cls.lib.comfort_result.argtypes=[ctypes.POINTER(Result),ctypes.c_long,ctypes.c_uint32,ctypes.c_int]
        cls.lib.comfort_matches.argtypes=[ctypes.POINTER(Comfort),ctypes.c_int,ctypes.c_int]
        cls.lib.parse_command.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(Command)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_synthetic_off_snapshot_rear_getter_offset(self):
        raw=bytes.fromhex((Path(__file__).parent/'fixtures/comfort_all_off_synthetic.hex').read_text())
        c=Comfort();self.assertEqual(self.lib.comfort_decode(raw,len(raw),100,ctypes.byref(c)),0)
        self.assertEqual(c.valid,1)
        self.assertEqual((c.heat_left,c.heat_right,c.rear_left,c.rear_right,c.vent_left,c.vent_right,c.front,c.rear),(5,5,5,5,5,5,1,1))
    def test_explicit_seat_close_codes_and_extra_byte(self):
        out=ctypes.create_string_buffer(14)
        for kind,level,nibble in [(1,0,5),(1,1,1),(1,2,2),(1,3,3),(2,0,10),(2,1,6),(2,2,7),(2,3,8)]:
            self.assertEqual(self.lib.comfort_frame(out,14,kind,level),14)
            self.assertEqual(out.raw[:11],bytes.fromhex('000a900431070000000004'))
            self.assertEqual(out.raw[11:],bytes([nibble*17,0,0]))
        for level in (0,1):
            self.assertEqual(self.lib.comfort_frame(out,14,3,level),12)
            self.assertEqual(out.raw[:12],bytes.fromhex('000890043107000000000f')+bytes([level]))
        for kind,level,cap in [(1,4,14),(2,-1,14),(3,2,14),(5,1,14),(1,1,13)]:self.assertEqual(self.lib.comfort_frame(out,cap,kind,level),-1)
    def raw(self):
        p=bytearray(183);p[:6]=bytes.fromhex('00b301902201');p[72]=p[132]=p[182]=0x55;p[99]=0x11;return p
    def test_feedback_validity_and_unsupported_values(self):
        p=self.raw();c=Comfort()
        self.assertEqual(self.lib.comfort_decode(bytes(p),183,100,ctypes.byref(c)),0);self.assertEqual(c.valid,1)
        self.assertEqual(self.lib.comfort_matches(ctypes.byref(c),1,0),1)
        for offset in (72,132,182,99):
            q=p.copy();q[offset]=0xff;self.lib.comfort_decode(bytes(q),183,100,ctypes.byref(c));self.assertEqual(c.valid,0)
        p[72]=0x23;p[182]=0x12;p[99]=0x21
        self.lib.comfort_decode(bytes(p),183,100,ctypes.byref(c));self.assertEqual((c.heat_left,c.heat_right,c.vent_left,c.vent_right,c.front,c.rear),(3,2,2,1,1,2))
        self.assertEqual(self.lib.comfort_matches(ctypes.byref(c),1,3),0)
    def test_admission_and_no_opposite_function_or_rear_changes(self):
        s=Snapshot();s.valid=1;s.bcm=2;s.hvac=2;s.received_at=100;s.soc_tenths=450;s.fuel=77
        c=Comfort();self.lib.comfort_decode(bytes(self.raw()),183,100,ctypes.byref(c))
        check=lambda online=1,now=101,speed=0,kind=1,value=1:self.lib.comfort_admit(ctypes.byref(s),ctypes.byref(c),online,now,speed,kind,value)
        self.assertEqual(check(),1)
        for kwargs in [dict(online=0),dict(now=104),dict(now=99),dict(speed=1),dict(kind=3,value=2)]:self.assertEqual(check(**kwargs),0)
        for obj,field,val in [(s,'bcm',1),(s,'hvac',1),(c,'rear_left',2),(c,'vent_right',1),(c,'valid',0),(s,'soc_tenths',-1)]:
            old=getattr(obj,field);setattr(obj,field,val);self.assertEqual(check(),0);setattr(obj,field,old)
        c.heat_right=3;self.assertEqual(check(kind=2),0)
    def test_unknown_speed_policy_for_all_active_comfort_kinds(self):
        s=Snapshot();s.valid=1;s.bcm=2;s.hvac=2;s.received_at=100;s.soc_tenths=450;s.fuel=77
        c=Comfort();self.lib.comfort_decode(bytes(self.raw()),183,100,ctypes.byref(c))
        for kind in (1,2,3):
            check=lambda speed,now=101:self.lib.comfort_admit(ctypes.byref(s),ctypes.byref(c),1,now,speed,kind,1)
            for speed in (-1,0,4801,8191,65535):self.assertEqual(check(speed),1)
            for speed in (-2,1,4800,65536):self.assertEqual(check(speed),0)
            self.assertEqual(check(8191,104),0)
            for obj,field,value in [(s,'bcm',1),(s,'hvac',1),(s,'valid',0),(c,'valid',0),(c,'rear_left',2)]:
                old=getattr(obj,field);setattr(obj,field,value);self.assertEqual(check(8191),0);setattr(obj,field,old)
        # The same shared predicate is used by in-flight monitoring.
        self.lib.rpc_speed_allows_stationary.argtypes=[ctypes.c_int]
        for speed,want in [(0,1),(1,0),(4800,0),(8191,1),(-1,1),(65535,1),(-2,0),(65536,0)]:
            self.assertEqual(self.lib.rpc_speed_allows_stationary(speed),want)
    def test_results_require_matching_subtype_and_time(self):
        r=Result(102,1000,1000,4,1,0x1000)
        check=lambda kind:self.lib.comfort_result(ctypes.byref(r),100,1000,kind)
        self.assertEqual(check(1),1);self.assertEqual(check(2),1);self.assertEqual(check(3),0)
        r.subtype=15;self.assertEqual(check(1),0);self.assertEqual(check(3),1)
        r.flag=0;r.reason=0x1004;self.assertEqual(check(3),-1)
        r.flag=1;r.reason=0x1097;self.assertEqual(check(3),-2)
        r.received_at=99;self.assertEqual(check(3),0)
    def test_rear_disabled_at_wire_and_admission_with_readback_retained(self):
        out=ctypes.create_string_buffer(14)
        for on in (0,1):
            self.assertEqual(self.lib.comfort_frame(out,14,4,on),-1)
        p=self.raw();p[99]=0x21;c=Comfort()
        self.lib.comfort_decode(bytes(p),183,100,ctypes.byref(c))
        self.assertEqual(self.lib.comfort_matches(ctypes.byref(c),4,1),1)
        self.assertEqual(self.lib.comfort_matches(ctypes.byref(c),3,1),0)
        s=Snapshot();s.valid=1;s.received_at=100;s.bcm=2;s.hvac=2;s.soc_tenths=400;s.fuel=77
        self.assertEqual(self.lib.comfort_admit(ctypes.byref(s),ctypes.byref(c),1,101,0,4,0),0)
        c.front=2
        self.assertEqual(self.lib.comfort_admit(ctypes.byref(s),ctypes.byref(c),1,101,0,4,0),0)
        self.assertEqual(parse('rr0')[1][0].value,False)
        for text in (b'rr',b'rr0'):
            cmd=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(cmd)),0)
    def test_new_test_and_defrost_off_syntax(self):
        self.assertEqual(parse("df0")[1][0].value,False)
        self.assertEqual(parse("test")[0],"TEST")
        c=Command()
        for text in (b'test',b'TeSt',b'df0',b'DF'):
            self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),0)
        for text in (b'df df0',b'df0 df',b'test h3',b'rr rr0',b'rr0 rr'):
            self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),-1)

if __name__=='__main__':unittest.main()
