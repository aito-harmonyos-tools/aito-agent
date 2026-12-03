/* Appended to production agent.c by test_scenario.py. No device access. */
#include <assert.h>
static long fake_now=100;
static struct rpc_snapshot mock_status;
static struct comfort_state mock_comfort;
static struct lid_state mock_lid;
static int sent_count,last_kind,online_mock=1,mock_send_rc;
int fake_clock(clockid_t clock,struct timespec *t){(void)clock;t->tv_sec=fake_now;t->tv_nsec=0;return 0;}
int rpc_watch_status(void){return online_mock?1:-1;}
int rpc_watch_open(void){return 0;}
void rpc_watch_poll(void){}
void rpc_watch_close(void){}
int rpc_watch_online(void){return online_mock;}
const struct rpc_snapshot *rpc_watch_snapshot(void){return &mock_status;}
const struct comfort_state *rpc_watch_comfort(void){return &mock_comfort;}
const struct lid_state *rpc_watch_lid(void){return &mock_lid;}
int rpc_watch_speed(void){return 0;}
uint32_t rpc_watch_header(void){return 1000;}
int rpc_watch_take_result(struct rpc_result *r){(void)r;return 0;}
int rpc_watch_climate_send(int action,int temp){(void)temp;sent_count++;last_kind=action?51:50;return mock_send_rc;}
int rpc_watch_off_send(void){sent_count++;last_kind=5;return mock_send_rc;}
int rpc_watch_comfort_send(int kind,int value){sent_count++;last_kind=kind*10+value;return mock_send_rc;}
int rpc_watch_lid_send(void){sent_count++;return mock_send_rc;}
int rpc_watch_current_send(int value){(void)value;sent_count++;return mock_send_rc;}
int rpc_watch_locator_send(int kind){(void)kind;sent_count++;return mock_send_rc;}
static void sms(const char *text){struct command c;assert(!parse_command((const unsigned char *)text,strlen(text),&c));process(&c);}
static void fresh(void){mock_status.received_at=mock_comfort.received_at=fake_now;}
static void reset_mock(void){
 const char *files[]={".ac-pending",".off-pending",".comfort-pending",".lid-pending",".locator-pending",".disabled"};
 for(unsigned i=0;i<sizeof(files)/sizeof(files[0]);i++)unlink(files[i]);
 memset(&sequence,0,sizeof(sequence));ac_phase=comfort_pending=off_pending=batch_active=locator_pending=lid_pending=disabled=0;
 ac_last=comfort_last=off_last=locator_last=lid_last=-100;stopped=delete_requested=0;fake_now=100;sent_count=replies=0;online_mock=1;recovery_until=0;mock_send_rc=0;
 mock_status=(struct rpc_snapshot){.received_at=100,.valid=1,.hvac=1,.bcm=2,.soc_tenths=560,.fuel=78};
 mock_comfort=(struct comfort_state){.received_at=100,.valid=1,.heat_left=5,.heat_right=5,.rear_left=5,.rear_right=5,.vent_left=5,.vent_right=5,.front=1,.rear=1};
}
static void ac_confirm(void){
 struct rpc_result r={101,1000,1000,5,1,0x1097};fake_now=101;fresh();ac_result(&r);ac_tick();assert(last_kind==50);
 fake_now=102;fresh();ac_tick();assert(last_kind==51);
 r.received_at=102;r.reason=0x1000;ac_result(&r);
 fake_now=103;fresh();mock_status.hvac=2;mock_status.target_left_raw=mock_status.target_right_raw=13;ac_tick();
}
static void comfort_confirm(int kind){
 struct rpc_result r={fake_now,1000,1000,kind==COM_HEAT?4:15,1,0x1000};comfort_result_received(&r);
 fake_now++;fresh();if(kind==COM_HEAT)mock_comfort.heat_left=mock_comfort.heat_right=2;else mock_comfort.front=2;
 comfort_tick();
}
int main(void){
 /* Sleep clock discontinuity: ACK accepted, but cached state never sends ON. */
 reset_mock();sms("ac24 h2");sequence_tick();
 struct rpc_result sleep_ack={101,90000,90000,5,1,0x1097};
 fake_now=101;ac_result(&sleep_ack);ac_tick();assert(ac_phase==2&&sent_count==1);
 fake_now=102;fresh();ac_tick();assert(ac_phase==3&&sent_count==2&&last_kind==51);
 sleep_ack.received_at=103;sleep_ack.reason=0x1000;ac_result(&sleep_ack);
 fake_now=104;fresh();mock_status.hvac=2;mock_status.target_left_raw=mock_status.target_right_raw=13;
 ac_tick();assert(sequence.index==1&&sent_count==2);
 /* No fresh telemetry: expire without ON or a delayed replay. */
 reset_mock();sms("ac24");sleep_ack.reason=0x1097;sleep_ack.received_at=101;
 fake_now=101;ac_result(&sleep_ack);fake_now=121;ac_tick();
 assert(!ac_phase&&sent_count==1);fake_now=122;fresh();ac_tick();assert(sent_count==1);
 /* Two preflight replies are ambiguous, even with matching header clocks. */
 reset_mock();sms("ac24");fake_now=101;ac_result(&sleep_ack);ac_result(&sleep_ack);
 assert(!ac_phase&&sent_count==1);
 reset_mock();sms("df h2 ac24");sequence_tick();assert(sent_count==1&&last_kind==50);ac_confirm();
 assert(sequence.index==1&&replies==0);sequence_tick();assert(sent_count==2);
 fake_now=111;fresh();sequence_tick();assert(last_kind==12);comfort_confirm(COM_HEAT);
 fake_now=120;fresh();sequence_tick();assert(last_kind==31);comfort_confirm(COM_FRONT);
 assert(!sequence.active&&sent_count==4&&replies==1);assert(!strcmp(last_reply,"AITO OK AC24 H2 DF. 3/3 VERIFIED"));
 /* Upgrade removes legacy latch; recovery expires without manual reset. */
 reset_mock();int fd=open(".comfort-pending",O_WRONLY|O_CREAT,0600);assert(fd>=0);close(fd);
 recovery_startup();assert(open(".comfort-pending",O_RDONLY)<0);sms("ac24 h2 df");assert(!sequence.active&&sent_count==0);
 fake_now=130;fresh();sms("ac24 h2 df");sequence_tick();assert(sequence.active&&sent_count==1);
 reset_mock();sms("ac24 h2 rr");sequence_tick();assert(!sequence.active&&sent_count==0);
 /* Immediate AC admission error stops future steps. */
 reset_mock();mock_status.bcm=1;sms("ac24 h2 df");sequence_tick();assert(!sequence.active&&sent_count==0&&replies==1);
 /* Failure after successful AC reports partial completion; no DF request. */
 reset_mock();sms("ac24 h2 df");sequence_tick();ac_confirm();fake_now=111;fresh();sequence_tick();
 struct rpc_result rejected={112,1000,1000,4,0,0x1008};comfort_result_received(&rejected);
 assert(!sequence.active&&sent_count==3);assert(strstr(last_reply,"1/3 VERIFIED"));fake_now=130;sequence_tick();assert(sent_count==3);
 /* Busy command cannot replace active plan. DIS prevents next steps. */
 reset_mock();sms("ac24 h2 df");sequence_tick();sms("cp");assert(sent_count==1&&sequence.active);sms("dis");
 assert(!sequence.active&&!ac_phase&&disabled);fake_now=120;sequence_tick();assert(sent_count==1);
 /* OFF cancels future steps while preserving in-flight uncertainty. */
 reset_mock();sms("ac24 h2 df");sequence_tick();sms("off");assert(!sequence.active&&!ac_phase&&sent_count==1);
 /* Already-set comfort fields count as observed without transmissions. */
 reset_mock();mock_status.hvac=2;mock_comfort.heat_left=mock_comfort.heat_right=2;mock_comfort.front=2;
 sms("h2 df");sequence_tick();fake_now=108;fresh();sequence_tick();assert(!sequence.active&&sent_count==0&&replies==1);
 /* Disconnect between steps stops at fresh guard; no replay. */
 reset_mock();sms("ac24 h2 df");sequence_tick();ac_confirm();online_mock=0;fake_now=111;sequence_tick();assert(!sequence.active&&sent_count==2);
 /* Timeout reports error, stops the sequence, and permits a later new SMS. */
 reset_mock();sms("ac24 h2 df");sequence_tick();ac_confirm();fake_now=111;fresh();sequence_tick();
 fake_now=132;fresh();comfort_tick();assert(!sequence.active&&sent_count==3);
 assert(open(".comfort-pending",O_RDONLY)<0);assert(replies==1);sms("h2 df");assert(!sequence.active);
 fake_now=162;fresh();sms("h2 df");sequence_tick();assert(sequence.active&&sent_count==4);
 /* Owner/local mode takeover between steps is never overridden. */
 reset_mock();sms("ac24 h2 df");sequence_tick();ac_confirm();fake_now=111;fresh();mock_status.bcm=1;
 sequence_tick();assert(!sequence.active&&sent_count==2);
 /* Administrative deletion cancels without sending a vehicle command. */
 reset_mock();sms("h2 df");sms("del");assert(!sequence.active&&delete_requested&&sent_count==0);
 /* Every uncertain operation releases its busy flag and recovers automatically. */
 reset_mock();locator_pending=1;locator_kind=LOC_FLASH;locator_finish("ERR RESULT UNKNOWN",0);
 assert(!locator_pending&&recovery_until==130&&replies==1);fake_now=130;fresh();sms("flash");assert(locator_pending&&sent_count==1);
 reset_mock();lid_pending=1;lid_finish("AITO ERR CP RESULT UNKNOWN",0);
 assert(!lid_pending&&recovery_until==130&&replies==1);
 fake_now=130;fresh();mock_lid=(struct lid_state){.received_at=130,.valid=1,.open=0};sms("cp");assert(lid_pending&&sent_count==1);
 reset_mock();off_pending=1;off_finish("AITO ERR OFF RESULT UNKNOWN",0);
 assert(!off_pending&&recovery_until==130&&replies==1);fake_now=130;fresh();mock_status.hvac=2;sms("off");assert(off_pending&&sent_count==1);
 reset_mock();ac_phase=1;ac_finish("AITO ERR AC RESULT UNKNOWN",0,0);
 assert(!ac_phase&&recovery_until==130&&replies==1);fake_now=160;fresh();sms("ac24");assert(ac_phase==1&&sent_count==1);
 /* Definite MCU refusal does not create an uncertainty wait or durable latch. */
 reset_mock();mock_status.hvac=2;sms("h2");rejected.received_at=101;comfort_result_received(&rejected);
 assert(!comfort_pending&&!recovery_until&&replies==1);fake_now=106;fresh();sms("h1");assert(comfort_pending&&sent_count==2);
 /* Transport may have sent a request without returning its ACK. No latch/retry. */
 const char *commands[]={"ac24","off","h2","cp","flash"};
 for(int i=0;i<5;i++){
  reset_mock();mock_send_rc=-2;
  if(i==1||i==2)mock_status.hvac=2;
  mock_lid=(struct lid_state){.received_at=100,.valid=1,.open=0};
  sms(commands[i]);assert(sent_count==1&&replies==1&&recovery_until==130);
  assert(!ac_phase&&!off_pending&&!comfort_pending&&!lid_pending&&!locator_pending);
 }
 return 0;
}
