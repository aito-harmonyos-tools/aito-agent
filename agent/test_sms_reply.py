"""Exercise real native SMS builder, limits and status text without a modem."""
import ctypes as C
import struct
import tempfile
import unittest
from pathlib import Path
from build_native import build
from test_native import Snapshot, Command, event

class Budget(C.Structure):
    _fields_ = [('times', C.c_long * 30), ('count', C.c_uint), ('next', C.c_uint)]

class ReplyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = Path(cls.tmp.name) / 'build'
        build(out, '+12025550123', demo=True)
        cls.lib = C.CDLL(str(out / 'libcore.dylib'))
        cls.lib.sms_request.argtypes = [C.c_void_p, C.c_size_t, C.c_char_p, C.c_char_p]
        cls.lib.sms_budget_take.argtypes = [C.POINTER(Budget), C.c_long]
        cls.lib.sms_status.argtypes = [C.c_void_p, C.c_size_t, C.POINTER(Snapshot), C.c_int, C.c_long, C.c_int]
        cls.lib.parse_event.argtypes = [C.c_uint32, C.c_void_p, C.c_size_t, C.c_char_p, C.POINTER(Command)]

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    def test_request_layout_bounds_and_alphabet(self):
        out = C.create_string_buffer(1708)
        owner = b'+12025550123'
        text = b'AITO S BAT=48.7% FUEL=77% CANAGE=?'
        self.assertEqual(self.lib.sms_request(out, len(out), owner, text), 0)
        self.assertEqual(struct.unpack_from('<II', out.raw), (0, len(text)))
        self.assertEqual(out.raw[8:8+len(text)], text)
        self.assertEqual(out.raw[1448:1448+len(owner)+1], owner+b'\0')
        self.assertFalse(any(out.raw[8+len(text):1448]))
        for invalid in (b'', b'X'*141, b'X_Y', b'\xff', b'hi\n', b'\x1b', b'{x}'):
            self.assertEqual(self.lib.sms_request(out, len(out), owner, invalid), -1)
        self.assertEqual(self.lib.sms_request(out, len(out), owner, b'X'*140), 0)
        self.assertEqual(self.lib.sms_request(out, len(out)-1, owner, text), -1)
        self.assertEqual(self.lib.sms_request(out, len(out), b'123', text), -1)

    def test_sliding_budget_no_burst_at_hour_boundary(self):
        b = Budget()
        take = lambda t: self.lib.sms_budget_take(C.byref(b), t)
        self.assertEqual(take(100), 0)
        for t in (99, 100, 104): self.assertEqual(take(t), -1)
        for i in range(1, 30): self.assertEqual(take(100+i*5), 0)
        self.assertEqual(take(3699), -1)
        self.assertEqual(take(3700), 0)
        self.assertEqual(take(3701), -1)
        self.assertEqual(take(3705), 0)

    def test_status_unknowns_stale_and_invalid_clock(self):
        s = Snapshot(100, 1, 2, 1, 487, 77, 13, 13)
        out = C.create_string_buffer(141)
        def status(now=100, online=1):
            self.assertEqual(self.lib.sms_status(out, len(out), C.byref(s), online, now, 0), 0)
            self.assertTrue(out.value.endswith(b' author: t.me/alvoronoff'))
            return out.value
        self.assertIn(b'BAT=48.7%', status())
        self.assertIn(b'MODE=2', status())
        self.assertIn(b'SMS=ENA', status())
        for removed in (b'RXAGE', b'CANAGE', b'HVACRAW', b'AIR TEMP', b'GPS', b'N/A', b'?'):
            self.assertNotIn(removed, status())
        self.assertIn(b'STALE', status(106))
        self.assertIn(b'UNAVAILABLE', status(99))
        self.assertIn(b'UNAVAILABLE', status(online=0))
        s.soc_tenths = -1; s.fuel = 255
        s.hvac = 255; s.bcm = 255
        for absent in (b'BAT=', b'FUEL=', b'MODE=', b'BCM=', b'N/A', b'?'):
            self.assertNotIn(absent, status())
        s.soc_tenths = 0; s.fuel = 0; s.bcm = 0
        self.assertIn(b'BAT=0.0%', status())
        self.assertIn(b'FUEL=0%', status())
        self.assertIn(b'BCM=0', status())
        for code in (1, 2):
            s.bcm = code
            self.assertIn(('BCM='+str(code)).encode(), status())
        self.assertEqual(self.lib.sms_status(out, 8, C.byref(s), 1, 100, 0), -1)
        self.assertEqual(self.lib.sms_request(C.create_string_buffer(1708), 1708, b'+12025550123', status()), 0)

    def test_invalid_command_only_authenticated_envelope_gets_error(self):
        c = Command()
        for sender, expected in (('+12025550123', -2), ('+12025550124', -1)):
            raw = event('nonsense', sender)
            self.assertEqual(self.lib.parse_event(0x707, raw, len(raw), b'+12025550123', C.byref(c)), expected)

    def test_rpm_structural_decode_and_conditional_reply(self):
        s = Snapshot(100, 1, 2, 1, 487, 77, 13, 13)
        from test_native import Result
        result = Result()
        self.lib.rpc_decode.argtypes = [C.c_void_p, C.c_size_t, C.c_long, C.POINTER(Snapshot), C.POINTER(Result)]
        out = C.create_string_buffer(141)
        def text(now=100):
            self.assertEqual(self.lib.sms_status(out, 141, C.byref(s), 1, now, 0), 0)
            return out.value
        for motors in (1, 2):
            pos = 43 + 12*motors
            raw = bytearray(pos+6)
            raw[:2] = (len(raw)-4).to_bytes(2, 'big'); raw[4:6] = b'\x03\x02'
            raw[20] = 1; raw[41] = 2; raw[42] = motors; raw[pos] = 4
            for rpm in (0, 900, 1080, 8000, 8001, 65535):
                raw[pos+2:pos+4] = rpm.to_bytes(2, 'big')
                self.assertEqual(self.lib.rpc_decode(bytes(raw), len(raw), 100, C.byref(s), C.byref(result)), 3)
                self.assertEqual(b' RPM=' in text(), 0 < rpm <= 8000)
                self.assertNotIn(b' RPM=', text(106))
                self.assertNotIn(b' RPM=', text(99))
            raw[pos] = 5
            self.assertEqual(self.lib.rpc_decode(bytes(raw), len(raw), 100, C.byref(s), C.byref(result)), 3)
            self.assertFalse(s.engine_valid)
            raw[42] = 3
            self.assertEqual(self.lib.rpc_decode(bytes(raw), len(raw), 100, C.byref(s), C.byref(result)), -1)
