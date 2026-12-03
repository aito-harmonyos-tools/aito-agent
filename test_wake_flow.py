"""Run the actual wake gate/tick against deterministic RPC, GPIO and clock doubles."""
from pathlib import Path
import subprocess,tempfile,unittest
from build_native import CC,ROOT
class WakeFlow(unittest.TestCase):
 def test_gate_and_expiry(self):
  s=(ROOT/'native/agent.c').read_text();s=s[s.index('static struct command wake_command;'):s.index('static void sequence_start(const struct command *c){')]
  pre='''#include <string.h>
#include <stdio.h>
#include "core.h"
#include "rpc_watch.h"
struct {int active;} sequence;
int ac_phase,off_pending,comfort_pending,lid_pending,locator_pending,batch_active,stopped,disabled;
static long clock_value=100;static int state=3,pulses,executed,replies;static struct rpc_snapshot snap;
static long boot_time(void){return clock_value;}
static unsigned alarm(unsigned x){return x;}
static void emit(const char*x,int y){(void)x;(void)y;}
static void reply(const char*x){(void)x;replies++;}
int rpc_watch_status(void){return state;}
int rpc_watch_speed(void){return 0;}
int rpc_speed_allows_stationary(int x){return x==0;}
static int sms_wake_pulse(void){pulses++;return 0;}
static int mcu_awake(void){return 1;}
void rpc_watch_poll(void){}
const struct rpc_snapshot *rpc_watch_snapshot(void){return &snap;}
static void process(const struct command*x){(void)x;executed++;}
#define CHECK(x) do{if(!(x)){printf("failed line %d\\n",__LINE__);return 1;}}while(0)
'''
  main='''int main(void){struct command c={0};c.kind=CMD_SCENARIO;
CHECK(wake_gate(&c)==1&&pulses==1&&wake_pending);CHECK(wake_gate(&c)==1&&pulses==1);
state=1;snap.valid=1;snap.received_at=99;wake_tick();CHECK(executed==0);
clock_value=103;snap.received_at=103;wake_tick();CHECK(executed==1&&!wake_pending);
state=3;CHECK(wake_gate(&c)==1);clock_value=128;snap.received_at=128;state=1;wake_tick();CHECK(executed==1&&!wake_pending);
state=3;clock_value=130;CHECK(wake_gate(&c)==1);struct command dis={0};dis.kind=CMD_DISABLE;wake_gate(&dis);CHECK(!wake_pending);state=1;wake_tick();CHECK(executed==1);
state=4;CHECK(wake_gate(&c)==1&&!wake_pending&&pulses==3);
state=1;CHECK(wake_gate(&c)==0&&pulses==3);return 0;}
'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'test.c').write_text(pre+s+main)
   subprocess.run([CC,'-I',ROOT/'native',p/'test.c','-o',p/'test'],check=True)
   subprocess.run([p/'test'],check=True)
if __name__=='__main__':unittest.main()
