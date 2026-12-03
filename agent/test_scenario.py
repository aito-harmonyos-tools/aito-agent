"""Offline sequencing and production orchestration with fake vehicle I/O."""
import ctypes
import subprocess
import tempfile
import unittest
from pathlib import Path
from build_native import build, CC, ROOT
from test_native import Command

class Scenario(ctypes.Structure):
    _fields_=[('steps',Command*3),('count',ctypes.c_int),('index',ctypes.c_int),('active',ctypes.c_int),('waiting',ctypes.c_int),('started',ctypes.c_long),('due',ctypes.c_long)]

class ScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.out=Path(cls.tmp.name)/'build';build(cls.out,'+12025550123',demo=True)
        cls.lib=ctypes.CDLL(str(cls.out/'libcore.dylib'))
        cls.lib.parse_command.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(Command)]
        cls.lib.scenario_begin.argtypes=[ctypes.POINTER(Scenario),ctypes.POINTER(Command),ctypes.c_long]
        cls.lib.scenario_next.argtypes=[ctypes.POINTER(Scenario),ctypes.c_long];cls.lib.scenario_next.restype=ctypes.POINTER(Command)
        cls.lib.scenario_complete.argtypes=[ctypes.POINTER(Scenario),ctypes.c_int,ctypes.c_long]
        cls.lib.scenario_cancel.argtypes=[ctypes.POINTER(Scenario)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def plan(self,text):
        c=Command();self.assertEqual(self.lib.parse_command(text,len(text),ctypes.byref(c)),0)
        s=Scenario();rc=self.lib.scenario_begin(ctypes.byref(s),ctypes.byref(c),100);return s,rc
    def test_canonical_order_case_and_temperature(self):
        for text in (b'ac24 h2 df',b'DF H2 AC24',b' h2   Ac24 dF '):
            s,rc=self.plan(text);self.assertEqual(rc,0);self.assertEqual([s.steps[i].features for i in range(s.count)],[1,2,8])
            self.assertEqual(s.steps[0].temperature_half_c,48);self.assertEqual(s.steps[1].heat,2)
        for text,half in ((b'ac17.5 df',35),(b'ac32,5 h0 df0',65)):
            s,rc=self.plan(text);self.assertEqual(rc,0);self.assertEqual(s.steps[0].temperature_half_c,half)
    def test_reject_entire_unsupported_plan(self):
        for text in (b'w24',b'c22',b'ac24 rr',b'ac24 mr',b'ac24 v2',b'h2',b'find',b'cp'):
            s,rc=self.plan(text);self.assertEqual(rc,-1,text);self.assertFalse(s.active)
    def test_wait_for_confirmation_and_spacing(self):
        s,_=self.plan(b'ac24 h2 df');p=ctypes.byref(s)
        self.assertEqual(self.lib.scenario_next(p,100).contents.features,1)
        self.assertFalse(self.lib.scenario_next(p,110))
        self.assertEqual(self.lib.scenario_complete(p,1,110),0)
        self.assertFalse(self.lib.scenario_next(p,117))
        self.assertEqual(self.lib.scenario_next(p,118).contents.features,2)
        self.assertEqual(self.lib.scenario_complete(p,1,120),0)
        self.assertEqual(self.lib.scenario_next(p,128).contents.features,8)
        self.assertEqual(self.lib.scenario_complete(p,1,130),1)
        self.assertFalse(self.lib.scenario_next(p,200));self.assertEqual(s.index,3)
    def test_failure_cancel_timeout_and_no_restart(self):
        for fail_at in range(3):
            s,_=self.plan(b'ac24 h2 df');p=ctypes.byref(s)
            for step in range(fail_at+1):
                self.assertTrue(self.lib.scenario_next(p,100+10*step))
                result=self.lib.scenario_complete(p,step<fail_at,101+10*step)
            self.assertEqual(result,-1);self.assertEqual(s.index,fail_at)
            self.assertFalse(self.lib.scenario_next(p,150))
        s,_=self.plan(b'h2 df');p=ctypes.byref(s)
        self.lib.scenario_next(p,100);self.lib.scenario_cancel(p)
        self.assertEqual(self.lib.scenario_complete(p,1,101),-1);self.assertFalse(self.lib.scenario_next(p,110))
        s,_=self.plan(b'h2 df');p=ctypes.byref(s)
        self.lib.scenario_next(p,100);self.assertEqual(self.lib.scenario_complete(p,1,281),-1)
        self.assertFalse(self.lib.scenario_next(ctypes.byref(Scenario()),110))
    def test_production_orchestration_with_mock_rpc(self):
        source=(ROOT/'native/agent.c').read_text()
        # Enable actual ARM control flow with host libc; replace only external I/O.
        source=source.replace('#ifndef HOST_TEST','#if !defined(HOST_TEST) || defined(AGENT_FLOW_TEST)')
        start=source.index('static void reply(const char *text){')
        end=source.index('struct queued_command',start)
        source=source[:start]+'''static char last_reply[200];static int replies;
static void reply(const char *text){snprintf(last_reply,sizeof(last_reply),"%s",text);replies++;}
'''+source[end:]
        source=source.replace('int main(int argc,char **argv){','int unused_agent_main(int argc,char **argv){')
        fixture=(ROOT/'scenario_flow_fixture.c').read_text()
        path=Path(self.tmp.name)/'flow.c';path.write_text('#define AGENT_FLOW_TEST 1\n#define clock_gettime fake_clock\n'+source+fixture)
        exe=Path(self.tmp.name)/'flow'
        names=('core','rpc_watch','sms_reply','climate','comfort','lid','locator','scenario')
        cmd=[CC,'-std=c11','-DHOST_TEST','-I',str(ROOT/'native'),'-I',str(self.out),str(path),*[str(ROOT/f'native/{n}.c') for n in names],'-o',str(exe)]
        result=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
        directory=Path(self.tmp.name)/'state';directory.mkdir()
        result=subprocess.run([str(exe)],cwd=directory,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__=='__main__':unittest.main()
