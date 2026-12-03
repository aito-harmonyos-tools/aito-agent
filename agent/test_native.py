"""Build and test native code on Mac, with synthetic MCM events only."""
import ctypes
import json
import random
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from build_native import build
from commands import parse


class Command(ctypes.Structure):
    _fields_ = [('kind', ctypes.c_int), ('features', ctypes.c_uint),
                ('temperature_half_c', ctypes.c_int), ('heat', ctypes.c_int), ('vent', ctypes.c_int)]


class Snapshot(ctypes.Structure):
    _fields_ = [('received_at', ctypes.c_long)] + [(n, ctypes.c_int) for n in
                ('valid', 'hvac', 'bcm', 'soc_tenths', 'fuel', 'target_left_raw', 'target_right_raw')] + [('engine_received_at', ctypes.c_long), ('engine_valid', ctypes.c_int), ('rpm', ctypes.c_int)]


class Result(ctypes.Structure):
    _fields_ = [('received_at', ctypes.c_long)] + [(n, ctypes.c_uint32) for n in
                ('header_time_a', 'header_time_b', 'subtype', 'flag', 'reason')]


def event(text, sender='+12025550123', fmt=0):
    body = text.encode('ascii')
    b = bytearray(448)
    struct.pack_into('<II', b, 0, fmt, len(body))
    b[8:8 + len(body)] = body
    b[168:168 + len(sender)] = sender.encode()
    return bytes(b)


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / 'build'
        cls.manifest = build(cls.out, '+12025550123', demo=True)
        cls.lib = ctypes.CDLL(str(cls.out / 'libcore.dylib'))
        cls.lib.parse_command.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(Command)]
        cls.lib.parse_event.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.c_char_p, ctypes.POINTER(Command)]
        cls.lib.rpc_decode.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_long,
                                      ctypes.POINTER(Snapshot), ctypes.POINTER(Result)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def native(self, text):
        body = text.encode('ascii'); result = Command()
        rc = self.lib.parse_command(body, len(body), ctypes.byref(result))
        if rc: raise ValueError('native rejected')
        return result

    def test_all_temperatures_match_reference(self):
        for half in range(35, 66):
            for prefix in ('W', 'C', 'AC'):
                t = str(half // 2) + ('.5' if half % 2 else '')
                for separator in ('.', ','):
                    text = prefix + t.replace('.', separator)
                    native = self.native(text)
                    _, actions = parse(text)
                    self.assertEqual(native.temperature_half_c, actions[0].value)

    def test_scenarios_admin_conflicts_and_bounds(self):
        self.assertEqual(self.native('AC24 H2 DF RR MR').features, 59)
        self.assertEqual(self.native('  v3   ac22,5 ').features, 5)
        for text in ('', 'AC33', 'W17', 'H4', 'H2 V2', 'DEL S', 'AC24 AC22',
                     'AC24+H2', 'AC24\nH2', 'S;reboot', 'MR MR', 'X'*81):
            with self.assertRaises(ValueError): self.native(text)
        for i, text in enumerate(('S', 'OFF', 'DIS', 'ENA', 'DEL'), 2):
            self.assertEqual(self.native(text).kind, i)

    def test_lowercase_and_mixed_case_over_sms(self):
        for command in ('W24', 'C22.5', 'AC24 H2 DF RR MR', 'V3', 'S', 'OFF', 'DIS', 'ENA', 'DEL'):
            expected = self.native(command)
            mixed = ''.join(c.lower() if i % 2 else c for i, c in enumerate(command))
            for variant in (command.lower(), mixed):
                raw = event(variant)
                actual = Command()
                self.assertEqual(self.lib.parse_event(0x707, raw, len(raw), b'+12025550123', ctypes.byref(actual)), 0)
                for field, _ in Command._fields_:
                    self.assertEqual(getattr(actual, field), getattr(expected, field))

    def test_sender_envelope_rejection(self):
        cases = [(event('W24'), 0), (event('W24', '12025550123'), 0),
                 (event('W24', '+12025550124'), -1), (event('S', 'SMS-CENTER'), -1),
                 (event('S', fmt=99), -1), (event('S')[:-1], -1)]
        unterminated = bytearray(event('S')); unterminated[168:424] = b'1'*256
        cases.append((bytes(unterminated), -1))
        for raw, expected in cases:
            result = Command()
            self.assertEqual(self.lib.parse_event(0x707, raw, len(raw), b'+12025550123', ctypes.byref(result)), expected)

    def simulate(self, root, *texts, sender='+12025550123'):
        return subprocess.run([str(self.out / 'agent_host'), str(root)],
                              input=b''.join(event(t, sender) for t in texts), capture_output=True, timeout=5)

    def test_disabled_survives_process_restart_no_actuators(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(self.simulate(root, 'DIS', 'W24', 'S').returncode, 0)
            self.assertTrue((root / '.disabled').exists())
            self.assertEqual(self.simulate(root, 'C22', 'ENA', 'AC24').returncode, 0)
            self.assertFalse((root / '.disabled').exists())
            logs = [json.loads(x) for x in (root / 'agent.log').read_text().splitlines()]
            self.assertEqual(sum(x['event'] == 'disabled_command_rejected' for x in logs), 2)
            self.assertEqual(sum(x['event'] == 'scenario_not_verified_no_actions_sent' for x in logs), 1)

    def test_delete_only_named_owned_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'agent').write_bytes(b'dummy')
            (root / 'manifest.json').write_text('{}')
            (root / 'unrelated.txt').write_text('preserve')
            self.assertEqual(self.simulate(root, 'DEL').returncode, 0)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ['unrelated.txt'])
            self.assertTrue((self.out / 'agent_host').exists())

    def test_unauthorized_delete_and_symlink_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(self.simulate(root, 'DEL', sender='+12025550124').returncode, 0)
            self.assertTrue((root / 'agent.log').exists())
            outside = root / 'outside'; outside.write_text('keep')
            (root / '.disabled').symlink_to(outside)
            self.assertNotEqual(self.simulate(root, 'ENA').returncode, 0)
            self.assertEqual(outside.read_text(), 'keep')

    def test_random_bounded_inputs_do_not_crash(self):
        rng = random.Random(123)
        for _ in range(5000):
            raw = rng.randbytes(rng.randrange(0, 500))
            output = Command()
            self.lib.parse_command(raw, len(raw), ctypes.byref(output))
            self.lib.parse_event(0x707, raw, len(raw), b'+12025550123', ctypes.byref(output))

    def test_live_rpc_results_and_malformed_frames(self):
        snapshot, result = Snapshot(), Result()
        for text, flag, reason in [('000e019031086aee16926aee169205011097', 1, 0x1097),
                                   ('000e019031086aee08c06aee08c005001004', 0, 0x1004)]:
            raw = bytes.fromhex(text)
            self.assertEqual(self.lib.rpc_decode(raw, len(raw), 123, ctypes.byref(snapshot), ctypes.byref(result)), 2)
            self.assertEqual((result.subtype, result.flag, result.reason, result.received_at), (5, flag, reason, 123))
            for broken in (raw[:-1], raw+b'\x00', bytes.fromhex('001001903108')+raw[6:]+b'\x00\x00'):
                self.assertEqual(self.lib.rpc_decode(broken, len(broken), 123, ctypes.byref(snapshot), ctypes.byref(result)), -1)

    def test_snapshot_fields_and_invalid_sentinels(self):
        raw = bytearray(183); raw[:6] = bytes.fromhex('00b301902201')
        raw[52:54] = (515).to_bytes(2, 'little');raw[62]=77;raw[76]=2;raw[77]=13;raw[78]=9
        snapshot, result = Snapshot(), Result()
        def decode(): return self.lib.rpc_decode(bytes(raw), len(raw), 456, ctypes.byref(snapshot), ctypes.byref(result))
        self.assertEqual(decode(), 1)
        self.assertEqual((snapshot.soc_tenths,snapshot.fuel,snapshot.hvac,snapshot.target_left_raw), (515,77,2,13))
        raw[52:54]=b'\xff\xff';raw[62]=255;raw[76]=255
        self.assertEqual(decode(), 1)
        self.assertEqual((snapshot.soc_tenths,snapshot.fuel,snapshot.hvac), (-1,-1,255))


if __name__ == '__main__': unittest.main()
