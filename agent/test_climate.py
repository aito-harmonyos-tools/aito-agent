"""AC frame fixtures and guards: no vehicle I/O."""
import ctypes
import tempfile
import unittest
from pathlib import Path
from build_native import build
from test_native import Snapshot, Result

class ClimateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();out=Path(cls.tmp.name)/'build'
        build(out,'+12025550123',demo=True);cls.lib=ctypes.CDLL(str(out/'libcore.dylib'))
        cls.lib.climate_admit.argtypes=[ctypes.POINTER(Snapshot),ctypes.c_int,ctypes.c_long,ctypes.c_int,ctypes.c_int]
        cls.lib.climate_frame.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_int]
        cls.lib.climate_result.argtypes=[ctypes.POINTER(Result),ctypes.c_long,ctypes.c_uint32,ctypes.c_int]
        cls.lib.climate_observed.argtypes=[ctypes.POINTER(Snapshot),ctypes.c_int,ctypes.c_long,ctypes.c_long,ctypes.c_int]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def snapshot(self):
        s=Snapshot();s.received_at=100;s.valid=1;s.bcm=0;s.hvac=1;s.soc_tenths=450;s.fuel=77
        return s
    def test_exact_supervised_frames_and_temperature_bounds(self):
        out=ctypes.create_string_buffer(13)
        for action,fixture in [(0,'00099004310700000000050030'),(1,'00099004310700000000050130')]:
            self.assertEqual(self.lib.climate_frame(out,13,action,48),13)
            self.assertEqual(out.raw.hex(),fixture)
        for half in range(35,66):
            self.assertEqual(self.lib.climate_frame(out,13,1,half),13)
            self.assertEqual(out.raw[-1],half)
        for action,temp,cap in [(1,34,13),(1,66,13),(2,48,13),(1,48,12)]:
            self.assertEqual(self.lib.climate_frame(out,cap,action,temp),-1)
    def test_admission_power_motion_age_and_energy(self):
        s=self.snapshot();check=lambda online=1,now=101,speed=0,temp=48:self.lib.climate_admit(ctypes.byref(s),online,now,speed,temp)
        self.assertEqual(check(),1)
        for bcm in [1,255]:s.bcm=bcm;self.assertEqual(check(),0)
        s.bcm=2;self.assertEqual(check(),1)
        for kwargs in [dict(online=0),dict(now=99),dict(speed=1),dict(speed=-2),dict(speed=65536),dict(temp=34),dict(temp=66)]:self.assertEqual(check(**kwargs),0)
        s.hvac=2;self.assertEqual(check(),0);s.hvac=1
        for soc,fuel,want in [(149,19,0),(150,19,1),(149,20,1),(-1,77,0),(450,-1,0),(1001,77,0),(450,101,0)]:
            s.soc_tenths=soc;s.fuel=fuel;self.assertEqual(check(),want)
    def test_unknown_speed_does_not_bypass_other_ac_guards(self):
        s=self.snapshot()
        check=lambda speed,now=101,online=1:self.lib.climate_admit(ctypes.byref(s),online,now,speed,48)
        for speed in (-1,0,4801,8191,65535):self.assertEqual(check(speed),1)
        for speed in (1,100,4799,4800):self.assertEqual(check(speed),0)
        for speed in (-1,8191):
            self.assertEqual(check(speed,now=104),1)
            self.assertEqual(check(speed,online=0),0)
            for field,value in [('valid',0),('bcm',1),('hvac',2),('soc_tenths',-1)]:
                old=getattr(s,field);setattr(s,field,value);self.assertEqual(check(speed),0);setattr(s,field,old)
            s.soc_tenths=149;s.fuel=19;self.assertEqual(check(speed),0)
            s.soc_tenths=450;s.fuel=77
    def test_sleeping_snapshot_can_admit_but_cannot_verify_start(self):
        s=self.snapshot();now=s.received_at+22283
        check=lambda:self.lib.climate_admit(ctypes.byref(s),1,now,-1,48)
        self.assertEqual(check(),1)
        # Historical running state is neither a new command admission nor
        # post-ACK confirmation, even when its temperature already matches.
        s.bcm=2;s.hvac=2;s.target_left_raw=s.target_right_raw=13
        self.assertEqual(check(),0)
        self.assertEqual(self.lib.climate_observed(ctypes.byref(s),1,now,now-1,48),0)
        s.hvac=1;s.received_at=-1;self.assertEqual(check(),0)
    def test_off_completion_must_not_restart_running_climate(self):
        r=Result(102,1000,1000,5,1,0x1097)
        check=lambda action:self.lib.climate_result(ctypes.byref(r),100,1000,action)
        self.assertEqual(check(0),1);self.assertEqual(check(1),-2)
        r.reason=0x1000;self.assertEqual(check(0),-2);self.assertEqual(check(1),1)
        r.flag=0;r.reason=0x1004;self.assertEqual(check(0),-1)
        r.received_at=99;self.assertEqual(check(0),0)
        r.received_at=121;self.assertEqual(check(0),0)
    def test_success_requires_post_ack_both_targets_and_remote_hvac(self):
        s=self.snapshot();s.bcm=2;s.hvac=2;s.target_left_raw=s.target_right_raw=13
        check=lambda now=101,ack=99,online=1:self.lib.climate_observed(ctypes.byref(s),online,now,ack,48)
        self.assertEqual(check(),1)
        for kwargs in [dict(ack=100),dict(now=104),dict(now=99),dict(online=0)]:self.assertEqual(check(**kwargs),0)
        for field,value in [('valid',0),('bcm',1),('hvac',1),('target_left_raw',12),('target_right_raw',14)]:
            old=getattr(s,field);setattr(s,field,value);self.assertEqual(check(),0);setattr(s,field,old)

    def test_sleep_clock_discontinuity_does_not_drop_current_ack(self):
        for a,b,header in [(90000,90000,1000),(0,0,90000),(100,90000,50000),(0xffffffff,0,0xffffffff)]:
            r=Result(102,a,b,5,1,0x1097)
            self.assertEqual(self.lib.climate_result(ctypes.byref(r),100,header,0),1)
            r.reason=0x1000
            self.assertEqual(self.lib.climate_result(ctypes.byref(r),100,header,1),1)
            for received in (99,121):
                r.received_at=received
                self.assertEqual(self.lib.climate_result(ctypes.byref(r),100,header,1),0)
        for subtype,flag,reason,want in [(4,1,0x1097,0),(5,2,0x1097,0),(5,0,0x1004,-1),(5,1,0x1234,-2)]:
            r=Result(102,90000,90000,subtype,flag,reason)
            self.assertEqual(self.lib.climate_result(ctypes.byref(r),100,1000,0),want)

if __name__=='__main__':unittest.main()
