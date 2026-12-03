/* Native research agent: real MCM reception and own DIS/ENA/DEL lifecycle.
 * Guarded climate AC/OFF and experimental comfort trial; no engine start.
 * No install lifetime, timed self-deletion, shell, GPIO or OEM service changes.
 */
#include "platform.h"
#include "core.h"
#include "rpc_watch.h"
#include "owner.h"
#include "sms_reply.h"
#include "climate.h"
#include "comfort.h"
#include "lid.h"
#include "locator.h"
#include "scenario.h"
static void reply(const char *text);
#ifndef HOST_TEST
static struct scenario sequence;
static long recovery_until;
static long boot_time(void);
static void recovery_startup(void);
static void sequence_start(const struct command *);
static void sequence_tick(void);
static void step_reply(const char *,int);
static void off_request(void);
static void ac_request(const struct command *);
static void ac_cancel(void);
static void comfort_request(int,int);
static void comfort_cancel(void);
static void batch_start(void);
static int wake_gate(const struct command *);
static void wake_tick(void);
static void lid_request(void);
static void locator_request(int);
#endif
static volatile int stopped;
static int disabled,delete_requested,logfd=-1,lockfd=-1,queuefd[2]={-1,-1};
static void stop(int sig){(void)sig;stopped=1;}
static void deadline(int sig){(void)sig;_exit(124);}
static void emit(const char *event,int value){
 if(logfd<0)return;
 long size=lseek(logfd,0,SEEK_END);if(size<0||size>1048000)return;
 char line[240];int n=snprintf(line,sizeof(line),"{\"event\":\"%s\",\"value\":%d}\n",event,value);
 if(n>0&&(size_t)n<sizeof(line))(void)write(logfd,line,(size_t)n);
}

#include "persistent.h"
static int state_disabled(int value){
 if(persistent_action(value?"dis":"ena"))return -1;
 if(value){
  int fd=open(".disabled",O_WRONLY|O_CREAT|O_NOFOLLOW,0600);
  if(fd<0)return -1;
  int rc=fsync(fd);close(fd);if(rc)return -1;
 }else{
  /* Failure must not enable the agent. Existing state is established at startup. */
  if(disabled&&unlink(".disabled"))return -1;
 }
 disabled=value;return 0;
}
static int setup(void){
 lockfd=open(".lock",O_WRONLY|O_CREAT|O_NOFOLLOW,0600);
 if(lockfd<0||flock(lockfd,LOCK_EX|LOCK_NB))return -1;
 logfd=open("agent.log",O_WRONLY|O_CREAT|O_APPEND|O_NOFOLLOW,0600);
 if(logfd<0)return -1;
 int fd=open(".disabled",O_RDONLY|O_NOFOLLOW);
 if(fd>=0){disabled=1;close(fd);}
 else{
  /* Create a marker to distinguish absence from inaccessible/symlink state. */
  fd=open(".disabled",O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
  if(fd<0)return -1;
  close(fd);if(unlink(".disabled"))return -1;
 }
 emit("started_no_install_expiry",disabled);return 0;
}
static void process(const struct command *c){
 if(disabled&&!command_allowed_disabled(c)){emit("disabled_command_rejected",c->kind);reply("AITO ERR DISABLED. Use ena");return;}
#ifndef HOST_TEST
 if(sequence.active&&c->kind!=CMD_STATUS&&c->kind!=CMD_DISABLE&&c->kind!=CMD_ENABLE&&c->kind!=CMD_DELETE&&c->kind!=CMD_OFF){reply("AITO ERR SEQUENCE BUSY. Use S or DIS");return;}
 if(c->kind==CMD_DISABLE||c->kind==CMD_DELETE||c->kind==CMD_OFF){
  if(sequence.active)emit("sequence_cancelled",sequence.index);
  scenario_cancel(&sequence);
 }
#endif
#ifndef HOST_TEST
 if((c->kind==CMD_SCENARIO||c->kind==CMD_OFF||c->kind==CMD_TEST||c->kind==CMD_CHARGE_LID||c->kind==CMD_FLASH||c->kind==CMD_FIND||c->kind==CMD_CURRENT)&&boot_time()<recovery_until){
  char text[100];snprintf(text,sizeof(text),"AITO ERR WAIT %lds. Previous result unknown; then send new command",recovery_until-boot_time());reply(text);return;
 }
#endif
#ifndef HOST_TEST
 if(wake_gate(c))return;
#endif
 switch(c->kind){
 case CMD_DISABLE: {
#ifndef HOST_TEST
 ac_cancel();comfort_cancel();
#endif
 int rc=state_disabled(1);emit("disable_result",rc);reply(rc?"AITO ERR DIS STATE":"AITO OK DIS");break;}
 case CMD_ENABLE: {int rc=state_disabled(0);emit("enable_result",rc);reply(rc?"AITO ERR ENA STATE":"AITO OK ENA");break;}
 case CMD_DELETE:
  if(state_disabled(1)){emit("uninstall_disable_failed",1);break;}
  if(persistent_action("del")){reply("AITO ERR DEL PERSISTENT CLEANUP FAILED. Agent disabled");break;}
  delete_requested=1;stopped=1;emit("uninstall_requested",1);break;
 case CMD_STATUS:
  emit("agent_disabled",disabled);
#ifndef HOST_TEST
  {
   const struct rpc_snapshot *s=rpc_watch_snapshot();struct timespec now;
   char message[141];long time=clock_gettime(7,&now)?-1:now.tv_sec;
   if(!sms_status(message,sizeof(message),s,rpc_watch_online(),time,disabled))reply(message);
   if(!rpc_watch_online()||!s->valid||time<0||time<s->received_at){emit("vehicle_status_unavailable",1);break;}
   emit("snapshot_receipt_age_seconds",(int)(now.tv_sec-s->received_at));
   emit("can_measurement_age_unknown",1);emit("hvac_raw",s->hvac);emit("bcm_raw",s->bcm);
   emit("soc_tenths",s->soc_tenths);emit("fuel_percent",s->fuel);
   emit("target_left_raw",s->target_left_raw);emit("target_right_raw",s->target_right_raw);
  }
#else
  emit("vehicle_status_unavailable",1);
#endif
  break;
 case CMD_OFF:
#ifndef HOST_TEST
  off_request();
#else
  emit("off_simulation_no_action",1);
#endif
  break;
 case CMD_CURRENT:
#ifndef HOST_TEST
  locator_request(1000+c->heat);
#else
  emit("current_simulation_no_actions",c->heat);
#endif
  break;
 case CMD_FLASH:
 case CMD_FIND:
#ifndef HOST_TEST
  locator_request(c->kind==CMD_FLASH?LOC_FLASH:LOC_FIND);
#else
  emit("locator_simulation_no_actions",c->kind);
#endif
  break;
 case CMD_CHARGE_LID:
#ifndef HOST_TEST
  lid_request();
#else
  emit("lid_simulation_no_actions",1);
#endif
  break;
 case CMD_TEST:
#ifndef HOST_TEST
  batch_start();
#else
  emit("test_simulation_no_actions",1);
#endif
  break;
 case CMD_INVALID: reply("AITO ERR COMMAND. Use s off dis ena del");break;
 default:
#ifndef HOST_TEST
  if(c->features&&(c->features&(c->features-1)))sequence_start(c);else ac_request(c);
#else
  emit("scenario_not_verified_no_actions_sent",(int)c->features);
#endif
  break;
 }
}
static int remove_owned_files(void){
 /* Whitelist, never recursive removal. Unknown files cause rmdir to fail. */
 const char *names[]={".persistent","manifest.json",".disabled",".sms-budget",".off-pending",".ac-pending",".comfort-pending",".lid-pending",".locator-pending","agent.log","agent",".lock"};
 int failed=0;
 for(unsigned i=0;i<sizeof(names)/sizeof(names[0]);i++){
  int fd=open(names[i],O_RDONLY|O_NOFOLLOW);
  if(fd<0)continue; /* An unexpected symlink is left intact; never traverse it. */
  close(fd);if(unlink(names[i]))failed=1;
 }
 return failed;
}
#ifndef HOST_TEST
typedef void (*ind_cb)(uint32_t,uint32_t,void *,uint32_t);
typedef int (*init_fn)(uint32_t *,ind_cb,void *);
typedef int (*exec_fn)(uint32_t,uint32_t,void *,uint32_t,void *,uint32_t);
typedef int (*release_fn)(uint32_t);
static exec_fn sms_exec;
static uint32_t sms_handle;
static struct sms_budget budget;
static int budgetfd=-1;
/* Append-only attempt journal survives receiver restarts in the same tmpfs boot.
 * Any malformed/full/unwritable journal disables sending, not command handling. */
static int budget_open(void){
 int fd=open(".sms-budget",O_RDONLY|O_NOFOLLOW);
 if(fd<0){
  fd=open(".sms-budget",O_WRONLY|O_CREAT|O_EXCL|O_APPEND|O_NOFOLLOW,0600);
  return fd;
 }
 uint32_t stamp;long n;unsigned records=0;
 while((n=read(fd,&stamp,sizeof(stamp)))>0){
  if(n!=sizeof(stamp)||++records>262144||sms_budget_take(&budget,(long)stamp)){close(fd);return -1;}
 }
 close(fd);if(n<0)return -1;
 return open(".sms-budget",O_WRONLY|O_APPEND|O_NOFOLLOW);
}
static void reply(const char *text){
 unsigned char request[SMS_REQUEST_SIZE];struct timespec now;
 if(!sms_exec||budgetfd<0||sms_request(request,sizeof(request),OWNER_NUMBER,text)||clock_gettime(7,&now)){
  emit("sms_reply_unavailable",1);return;
 }
 if(sms_budget_take(&budget,now.tv_sec)){emit("sms_reply_rate_limited",1);return;}
 uint32_t stamp=(uint32_t)now.tv_sec;long size=lseek(budgetfd,0,SEEK_END);
 if(size<0||size>=1048576||write(budgetfd,&stamp,sizeof(stamp))!=sizeof(stamp)||fsync(budgetfd)){
  close(budgetfd);budgetfd=-1;emit("sms_reply_journal_failed",1);return;
 }
 uint32_t response[2]={~0u,~0u};
 emit("sms_send_attempt_no_retry",1);(void)fsync(logfd);
 /* Timeout exits this receiver; a pending attempt is never replayed. */
 alarm(15);int rc=sms_exec(sms_handle,0x702,request,sizeof(request),response,sizeof(response));alarm(0);
 emit("sms_send_transport_result",rc);emit("sms_send_result",(int)response[0]);emit("sms_send_error",(int)response[1]);
}
struct queued_command {struct command command;long received_at;};
static long boot_time(void){struct timespec t;return clock_gettime(7,&t)?-1:t.tv_sec;}
/* Allow later owner commands after an uncertain result. A short quiet window
 * drains late uncorrelated MCU responses; never replay failed actions. */
static void recovery_unknown(void){
 long now=boot_time();if(now>=0&&recovery_until<now+30)recovery_until=now+30;
 emit("unknown_result_recovery_wait_seconds",30);
}
static void recovery_startup(void){
 const char *legacy[]={".ac-pending",".off-pending",".comfort-pending",".lid-pending",".locator-pending"};
 for(unsigned i=0;i<sizeof(legacy)/sizeof(legacy[0]);i++)
  if(!unlink(legacy[i]))emit("legacy_fault_latch_removed",(int)i+1);
 /* Also covers process death before a result could be logged. */
 recovery_unknown();
}
static int locator_pending,locator_kind,locator_ack,locator_matches,current_value;
static long locator_sent=-1,locator_last=-100;
static uint32_t locator_header;
static int lid_pending,lid_ack,lid_matches;
static long lid_sent=-1,lid_ack_time,lid_last=-100;
static uint32_t lid_header;
static int off_pending,off_ack,off_matches;
static int ac_phase,ac_temperature,ac_matches;
static int comfort_pending,comfort_kind,comfort_value,comfort_ack,comfort_matches_count;
static long comfort_sent=-1,comfort_ack_time,comfort_last=-100;
static uint32_t comfort_header;
static struct comfort_state comfort_before;
static int batch_active,batch_step;
static long batch_due,batch_started;
static long ac_sent=-1,ac_ack,ac_last=-100;
static uint32_t ac_header;
static long off_sent=-1,off_ack_time,off_last=-100;
static uint32_t off_header;
static const char *locator_name(void){return locator_kind==LOC_CURRENT?"CURRENT":locator_kind==LOC_FLASH?"FLASH":"FIND";}
static void locator_finish(const char *detail,int definite){
 char text[141];snprintf(text,sizeof(text),"AITO %s %s. %s",detail[0]=='O'?"OK":"ERR",locator_name(),detail+(detail[0]=='O'?3:4));
 if(!definite&&locator_pending)recovery_unknown();
 locator_pending=0;reply(text);
}
static void locator_request(int kind){
 int value=kind>=1000?kind-1000:0;if(value)kind=LOC_CURRENT;
 long now=boot_time();
 if(locator_pending||lid_pending||off_pending||ac_phase||comfort_pending||batch_active||now<locator_last||now-locator_last<30){reply("AITO ERR FLASH/FIND BUSY. Wait 30s");return;}
 locator_kind=kind;current_value=value;
 if(!locator_admit(rpc_watch_snapshot(),rpc_watch_online(),now,rpc_watch_speed(),kind)){locator_finish("ERR NEED FRESH BCM=0/2; VALID SPEED MUST BE 0",0);return;}
 locator_pending=1;locator_ack=locator_matches=0;locator_sent=locator_last=now;locator_header=rpc_watch_header();
 if(kind==LOC_CURRENT)emit("current_requested_value",current_value);
 emit("locator_kind",kind);emit("locator_sent_seconds",(int)now);emit("locator_attempt_no_retry",1);(void)fsync(logfd);
 alarm(8);int rc=kind==LOC_CURRENT?rpc_watch_current_send(current_value):rpc_watch_locator_send(kind);alarm(0);emit("locator_transport_result",rc);
 if(rc)locator_finish(rc==-1?"ERR NOT SENT. STATE OR RPC NOT READY":"ERR RESULT UNKNOWN. No retry",rc==-1);
}
static void locator_result_received(const struct rpc_result *r){
 if(!locator_pending)return;
 int matched=locator_result(r,locator_sent,locator_header,locator_kind);if(!matched)return;
 if(++locator_matches>1){locator_finish("ERR AMBIGUOUS RESULT. No retry",0);return;}
 if(matched<0){char detail[70];snprintf(detail,sizeof(detail),"ERR MCU REJECTED CODE=%04X",r->reason);locator_finish(detail,1);return;}
 locator_ack=1;
}
static void locator_tick(void){
 if(!locator_pending)return;
 long now=boot_time();const struct rpc_snapshot *s=rpc_watch_snapshot();
 if(!rpc_watch_online()||now<locator_sent||now-locator_sent>20){locator_finish("ERR RESULT UNKNOWN. No retry",0);return;}
 if(s->valid&&s->received_at>=locator_sent&&((s->bcm!=0&&s->bcm!=2)||!rpc_speed_allows_stationary(rpc_watch_speed()))){locator_finish("ERR MODE CHANGED. Check car",0);return;}
 /* MCU result only: no independent sound/light readback claimed. */
 if(locator_ack){
  if(locator_kind==LOC_CURRENT){char msg[90];snprintf(msg,sizeof(msg),"OK SET=%d MCU ACK. ACTUAL CURRENT NOT VERIFIED",current_value);locator_finish(msg,1);}
  else locator_finish("OK MCU CONFIRMED",1);
 }
}
static void lid_finish(const char *message,int definite){
 if(!definite&&lid_pending)recovery_unknown();
 lid_pending=0;reply(message);
}
static void lid_request(void){
 long now=boot_time();
 if(locator_pending||lid_pending||off_pending||ac_phase||comfort_pending||batch_active||now<lid_last||now-lid_last<30){reply("AITO ERR CP BUSY. Wait 30s");return;}
 int admission=lid_admit(rpc_watch_snapshot(),rpc_watch_lid(),rpc_watch_online(),now,rpc_watch_speed());
 if(admission<0){reply("AITO ERR CP NEED FRESH BCM=0/2 LID STATUS; VALID SPEED MUST BE 0");return;}
 if(admission==1){reply("AITO OK CP ALREADY OPEN");return;}
 lid_pending=1;lid_ack=lid_matches=0;lid_sent=lid_last=now;lid_header=rpc_watch_header();
 emit("lid_before_open",rpc_watch_lid()->open);emit("lid_sent_seconds",(int)now);emit("lid_attempt_no_retry",1);(void)fsync(logfd);
 alarm(8);int rc=rpc_watch_lid_send();alarm(0);emit("lid_transport_result",rc);
 if(rc)lid_finish(rc==-1?"AITO ERR CP NOT SENT. STATE OR RPC NOT READY":"AITO ERR CP RESULT UNKNOWN. Check lid",rc==-1);
}
static void lid_result_received(const struct rpc_result *r){
 if(!lid_pending)return;
 int matched=lid_result(r,lid_sent,lid_header);if(!matched)return;
 if(++lid_matches>1){lid_finish("AITO ERR CP AMBIGUOUS RESULT. Check lid",0);return;}
 if(matched<0){char text[90];snprintf(text,sizeof(text),"AITO ERR CP MCU REJECTED CODE=%04X",r->reason);lid_finish(text,1);return;}
 lid_ack=1;lid_ack_time=r->received_at;
}
static void lid_tick(void){
 if(!lid_pending)return;
 long now=boot_time();const struct rpc_snapshot *s=rpc_watch_snapshot();
 if(!rpc_watch_online()||now<lid_sent||now-lid_sent>20){lid_finish("AITO ERR CP RESULT UNKNOWN. Check lid",0);return;}
 if(s->valid&&s->received_at>=lid_sent&&((s->bcm!=0&&s->bcm!=2)||!rpc_speed_allows_stationary(rpc_watch_speed()))){lid_finish("AITO ERR CP MODE CHANGED. Check lid",0);return;}
 if(lid_ack&&lid_observed(rpc_watch_lid(),rpc_watch_online(),now,lid_ack_time)){
  emit("lid_open_observed",1);lid_finish("AITO OK CP OPEN. STATE VERIFIED",1);
 }
}
static void off_finish(const char *message,int definite){
 if(!definite&&off_pending)recovery_unknown();
 off_pending=0;reply(message);
}
static void off_request(void){
 long now=boot_time();
 if(locator_pending||lid_pending){reply("AITO ERR OFF AUX BUSY. Wait for result");return;}
 if(batch_active){batch_active=0;emit("batch_cancelled_by_off",1);}
 if(comfort_pending){reply("AITO ERR OFF COMFORT IN FLIGHT. Wait for result then OFF");return;}
 if(ac_phase){ac_cancel();off_last=now;reply("AITO ERR AC CANCELLED. Pending result unknown. Wait 30s then OFF");return;}
 if(off_pending||now<off_last||now-off_last<30){reply("AITO ERR OFF BUSY. Wait 30s");return;}
 int admission=rpc_off_admit(rpc_watch_snapshot(),rpc_watch_online(),now);
 if(admission<0){reply("AITO ERR OFF NEED FRESH REMOTE MODE BCM=2");return;}
 if(admission==1){reply("AITO OK OFF ALREADY OFF");return;}
 off_last=off_sent=now;off_header=rpc_watch_header();off_ack=off_matches=0;
 emit("off_attempt_no_retry",1);(void)fsync(logfd);
 off_pending=1;
 alarm(8);int rc=rpc_watch_off_send();alarm(0);emit("off_transport_result",rc);
 if(rc==-1){off_finish("AITO ERR OFF NOT SENT. RPC NOT READY",1);return;}
 if(rc){off_finish("AITO ERR OFF RESULT UNKNOWN. Check car",0);return;}
 off_pending=1;
}
static void off_result(const struct rpc_result *r){
 if(!off_pending)return;
 int matched=rpc_off_result(r,off_sent,off_header);
 if(!matched)return;
 if(++off_matches>1){off_finish("AITO ERR OFF AMBIGUOUS RESULT. Check car",0);return;}
 if(matched<0){char text[100];snprintf(text,sizeof(text),"AITO ERR OFF MCU REJECTED CODE=%04X",r->reason);off_finish(text,1);return;}
 off_ack=1;off_ack_time=r->received_at;
}
static void off_tick(void){
 if(!off_pending)return;
 long now=boot_time();const struct rpc_snapshot *s=rpc_watch_snapshot();
 if(!rpc_watch_online()||now<off_sent||now-off_sent>20){off_finish("AITO ERR OFF RESULT UNKNOWN. Check car",0);return;}
 if(off_ack&&s->valid&&s->received_at>off_ack_time&&now>=s->received_at&&now-s->received_at<=3&&s->hvac==1)
  off_finish("AITO OK OFF. HVAC=OFF",1);
}
/* Phases: 1 wait preflight OFF; 2 ready for ON; 3 wait ON result; 4 readback.
 * Errors end only this operation; no persistent fault latch or automatic retry. */
static void ac_finish(const char *message,int definite,int success){
 if(!definite&&ac_phase)recovery_unknown();
 ac_phase=0;step_reply(message,success);
}
static void ac_cancel(void){
 if(ac_phase){recovery_unknown();ac_phase=0;emit("ac_cancelled_by_disable",1);}
}
static void ac_request(const struct command *c){
 if(batch_active){step_reply("AITO ERR TEST BUSY. Use DIS to cancel",0);return;}
 if(c->features==F_HEAT){comfort_request(COM_HEAT,c->heat);return;}
 if(c->features==F_VENT){comfort_request(COM_VENT,c->vent);return;}
 if(c->features==F_FRONT||c->features==F_FRONT_OFF){comfort_request(COM_FRONT,c->features==F_FRONT);return;}
 if(c->features&(F_REAR|F_REAR_OFF)){step_reply("AITO ERR RR DISABLED. No actions sent",0);return;}
 if(c->features!=F_CLIMATE){
  emit("scenario_missing_contract_no_actions",(int)c->features);
  step_reply("AITO ERR COMBINED SCENARIOS AND MR NOT IMPLEMENTED. No actions sent",0);return;
 }
 long now=boot_time();
 if(locator_pending||lid_pending||batch_active||comfort_pending||ac_phase||off_pending||now<ac_last||now-ac_last<60||now<off_last||now-off_last<30){step_reply("AITO ERR AC BUSY. Wait 60s",0);return;}
 if(!climate_admit(rpc_watch_snapshot(),rpc_watch_online(),now,rpc_watch_speed(),c->temperature_half_c)){
  step_reply("AITO ERR AC NEED BCM=0/2 HVAC=OFF ENERGY; VALID SPEED MUST BE 0",0);return;
 }
 ac_temperature=c->temperature_half_c;ac_last=ac_sent=now;ac_header=rpc_watch_header();ac_matches=0;
 emit("ac_preflight_off_no_retry",ac_temperature);(void)fsync(logfd);
 ac_phase=1;
 alarm(8);int rc=rpc_watch_climate_send(0,ac_temperature);alarm(0);emit("ac_preflight_transport",rc);
 if(rc){ac_finish(rc==-1?"AITO ERR AC NOT SENT. RPC NOT READY":"AITO ERR AC PREFLIGHT UNKNOWN. Check car",rc==-1,0);return;}
 ac_phase=1;
}
static void ac_result(const struct rpc_result *r){
 if(!ac_phase)return;
 int action=ac_phase<=2?0:1;
 int matched=climate_result(r,ac_sent,ac_header,action);
 if(r->subtype==5){
  emit("ac_result_phase",ac_phase);emit("ac_result_match",matched);
  emit("ac_result_sent_seconds",(int)ac_sent);emit("ac_result_received_seconds",(int)r->received_at);
  emit("ac_request_snapshot_header",(int)ac_header);
  emit("ac_result_header_a",(int)r->header_time_a);emit("ac_result_header_b",(int)r->header_time_b);
 }
 if(!matched)return;
 if(++ac_matches>1){ac_finish("AITO ERR AC AMBIGUOUS RESULT. Check car",0,0);return;}
 if(matched<0){char text[110];snprintf(text,sizeof(text),"AITO ERR AC %s CODE=%04X. No retry",matched==-1?"MCU REJECTED":"UNEXPECTED RESULT",r->reason);ac_finish(text,matched==-1,0);return;}
 ac_ack=r->received_at;
 ac_phase=action?4:2;
 emit(action?"ac_on_mcu_accepted":"ac_preflight_already_off",(int)r->reason);
}
static void ac_tick(void){
 if(!ac_phase)return;
 long now=boot_time();const struct rpc_snapshot *s=rpc_watch_snapshot();
 if(!rpc_watch_online()||now<ac_sent||now-ac_sent>20){ac_finish("AITO ERR AC RESULT UNKNOWN. Check car; no retry",0,0);return;}
 if(s->valid&&s->received_at>=ac_sent&&s->bcm==1){ac_finish("AITO ERR AC LOCAL CONTROL. Check car",0,0);return;}
 if(ac_phase==2){
  /* A cached OFF snapshot must not authorize ON after a sleep-time ACK.
   * Wait within the existing deadline for post-ACK remote telemetry. */
  if(!s->valid||s->received_at<=ac_ack||now<s->received_at||now-s->received_at>3)return;
  if(!climate_admit(s,rpc_watch_online(),now,rpc_watch_speed(),ac_temperature)){
   ac_finish("AITO ERR AC STATE CHANGED. ON NOT SENT",1,0);return;
  }
  /* Main-loop control messages DIS/DEL are consumed before advancing to ON. */
  ac_sent=now;ac_header=rpc_watch_header();ac_matches=0;
  emit("ac_on_attempt_no_retry",ac_temperature);(void)fsync(logfd);
  alarm(8);int rc=rpc_watch_climate_send(1,ac_temperature);alarm(0);emit("ac_on_transport",rc);
  if(rc){ac_finish(rc==-1?"AITO ERR AC ON NOT SENT. RPC NOT READY":"AITO ERR AC ON RESULT UNKNOWN. Check car",rc==-1,0);return;}
  ac_phase=3;
 }else if(ac_phase==4&&climate_observed(s,rpc_watch_online(),now,ac_ack,ac_temperature)){
  char text[90];snprintf(text,sizeof(text),"AITO OK AC%d%s. HVAC=ON TARGET VERIFIED",ac_temperature/2,ac_temperature%2?".5":"");
  emit("ac_target_observed",ac_temperature);ac_finish(text,1,1);
 }
}
static const int batch_kinds[6]={COM_HEAT,COM_HEAT,COM_HEAT,COM_HEAT,COM_FRONT,COM_FRONT};
static const int batch_values[6]={1,2,3,0,1,0};
static const char *batch_names[6]={"H1","H2","H3","H0","DF","DF0"};
static void comfort_cancel(void){
 batch_active=0;
 if(comfort_pending){recovery_unknown();comfort_pending=0;emit("comfort_cancelled_unknown",1);}
}
static void comfort_log_state(void){
 const struct comfort_state *c=rpc_watch_comfort();const struct rpc_snapshot *v=rpc_watch_snapshot();
 emit("comfort_snapshot_valid",c->valid);emit("comfort_snapshot_seconds",(int)c->received_at);
 emit("comfort_front_heat",c->heat_left+16*c->heat_right);emit("comfort_front_vent",c->vent_left+16*c->vent_right);
 emit("comfort_rear_heat",c->rear_left+16*c->rear_right);emit("comfort_defrost",c->front+16*c->rear);
 emit("comfort_bcm",v->bcm);emit("comfort_hvac",v->hvac);
}
static void comfort_finish(const char *message,int definite,int success){
 comfort_log_state();
 if(!definite&&comfort_pending)recovery_unknown();
 comfort_pending=0;
 if(sequence.active&&sequence.waiting){step_reply(message,success);return;}
 if(batch_active){
  emit("batch_step_result",success?batch_step+1:-(batch_step+1));
  if(!success){
   char text[141];snprintf(text,sizeof(text),"AITO TEST STOP %s. %s",batch_names[batch_step],message);
   batch_active=0;reply(text);
  }else if(++batch_step==6){batch_active=0;emit("batch_complete",6);reply("AITO TEST OK 6/6. H0 DF0 observed. Check climate with S; use OFF");}
  else batch_due=boot_time()+8;
 }else reply(message);
}
static void comfort_request(int kind,int value){
 long now=boot_time();
 if(locator_pending||lid_pending||comfort_pending||ac_phase||off_pending||now<comfort_last||now-comfort_last<5){
  if(batch_active)comfort_finish("ERR BUSY. No retry",0,0);else step_reply("AITO ERR COMFORT BUSY",0);return;
 }
 const struct comfort_state *c=rpc_watch_comfort();
 if(!comfort_admit(rpc_watch_snapshot(),c,rpc_watch_online(),now,rpc_watch_speed(),kind,value)){
  comfort_finish("ERR COMFORT STATE. Need fresh remote HVAC ON; opposite function and rear seats OFF",0,0);return;
 }
 if(comfort_matches(c,kind,value)){comfort_finish("AITO OK COMFORT ALREADY SET",0,1);return;}
 comfort_kind=kind;comfort_value=value;comfort_sent=comfort_last=now;comfort_header=rpc_watch_header();comfort_before=*c;comfort_ack=comfort_matches_count=0;
 comfort_log_state();emit("comfort_kind",kind);emit("comfort_value",value);emit("comfort_sent_seconds",(int)now);emit("comfort_attempt_no_retry",1);(void)fsync(logfd);
 comfort_pending=1;
 alarm(8);int rc=rpc_watch_comfort_send(kind,value);alarm(0);emit("comfort_transport_result",rc);
 if(rc){comfort_finish(rc==-1?"ERR COMFORT NOT SENT. RPC NOT READY":"ERR COMFORT RESULT UNKNOWN. Check car",rc==-1,0);return;}
 comfort_pending=1;
}
static void comfort_result_received(const struct rpc_result *r){
 if(!comfort_pending)return;
 int matched=comfort_result(r,comfort_sent,comfort_header,comfort_kind);
 if(!matched)return;
 if(++comfort_matches_count>1){comfort_finish("ERR COMFORT AMBIGUOUS RESULT. Check car",0,0);return;}
 if(matched<0){char text[90];snprintf(text,sizeof(text),"ERR COMFORT MCU %s CODE=%04X",matched==-1?"REJECTED":"UNEXPECTED",r->reason);comfort_finish(text,matched==-1,0);return;}
 comfort_ack=1;comfort_ack_time=r->received_at;
}
static void comfort_tick(void){
 if(!comfort_pending)return;
 long now=boot_time();const struct rpc_snapshot *s=rpc_watch_snapshot();const struct comfort_state *c=rpc_watch_comfort();
 if(!rpc_watch_online()||now<comfort_sent||now-comfort_sent>20){comfort_finish("ERR COMFORT RESULT UNKNOWN. Check car",0,0);return;}
 if(s->valid&&s->received_at>=comfort_sent&&(s->bcm!=2||!rpc_speed_allows_stationary(rpc_watch_speed()))){comfort_finish("ERR COMFORT MODE CHANGED. Check car",0,0);return;}
 if(c->valid&&c->received_at>comfort_sent&&(c->rear_left!=comfort_before.rear_left||c->rear_right!=comfort_before.rear_right||(comfort_kind!=COM_REAR&&c->rear!=comfort_before.rear)||(comfort_kind==COM_REAR&&c->front!=comfort_before.front))){
  comfort_finish("ERR COMFORT UNEXPECTED OTHER FUNCTION CHANGE. Check car",0,0);return;
 }
 if(comfort_ack&&c->received_at>comfort_ack_time&&now>=c->received_at&&now-c->received_at<=3&&comfort_matches(c,comfort_kind,comfort_value)){
  char text[90];snprintf(text,sizeof(text),"AITO OK %s%d. STATE VERIFIED",comfort_kind==COM_HEAT?"H":comfort_kind==COM_VENT?"V":comfort_kind==COM_REAR?"RR":"DF",comfort_value);
  emit("comfort_state_observed",comfort_kind*10+comfort_value);comfort_finish(text,1,1);
 }
}
static void batch_start(void){
 long now=boot_time();const struct comfort_state *c=rpc_watch_comfort();
 if(locator_pending||lid_pending||batch_active||comfort_pending||ac_phase||off_pending){reply("AITO ERR TEST BUSY");return;}
 if(disabled||!comfort_admit(rpc_watch_snapshot(),c,rpc_watch_online(),now,rpc_watch_speed(),COM_HEAT,1)||c->heat_left!=5||c->heat_right!=5||c->front!=1){
  reply("AITO ERR TEST NEED REMOTE HVAC ON; ALL SEATS AND FRONT DEFROST OFF");return;
 }
 batch_active=1;batch_step=0;batch_started=now;batch_due=now+5;
 emit("batch_started",6);reply("AITO TEST START 6 steps: H1 H2 H3 H0 DF DF0. Stop on error");
}
static void batch_tick(void){
 if(!batch_active||comfort_pending)return;
 long now=boot_time();
 if(now<batch_started||now-batch_started>300){comfort_finish("ERR TEST TIMEOUT",0,0);return;}
 if(now>=batch_due){emit("batch_step",batch_step+1);comfort_request(batch_kinds[batch_step],batch_values[batch_step]);}
}
/* One final SMS avoids rate-limit loss between already-satisfied steps. */
static void sequence_names(char *text,size_t size){
 int n=0;
 for(int i=0;i<sequence.count;i++){
  const struct command *c=&sequence.steps[i];
  if(c->features==F_CLIMATE)n+=snprintf(text+n,size-(size_t)n,"%sAC%d%s",i?" ":"",c->temperature_half_c/2,c->temperature_half_c%2?".5":"");
  else if(c->features==F_HEAT)n+=snprintf(text+n,size-(size_t)n,"%sH%d",i?" ":"",c->heat);
  else n+=snprintf(text+n,size-(size_t)n,"%s%s",i?" ":"",c->features==F_FRONT?"DF":"DF0");
 }
}
static void step_reply(const char *message,int success){
 if(!sequence.active||!sequence.waiting){reply(message);return;}
 int step=sequence.index+1;
 int result=scenario_complete(&sequence,success,boot_time());
 emit("sequence_step_result",success?step:-step);
 if(result==0)return;
 char text[141],names[40]={0};sequence_names(names,sizeof(names));
 if(result==1)snprintf(text,sizeof(text),"AITO OK %s. %d/%d VERIFIED",names,sequence.count,sequence.count);
 else snprintf(text,sizeof(text),"AITO ERR SEQ %d/%d VERIFIED. STOP STEP %d. %.75s",sequence.index,sequence.count,step,message);
 reply(text);
}
/* One authenticated command retained in RAM for at most 25 seconds. */
#define logevent emit
#include "mcu_wake.h"
#undef logevent
static struct command wake_command;
static int wake_pending,wake_dispatch;
static long wake_started,wake_next;
static int wake_gate(const struct command *c){
 if(c->kind==CMD_DISABLE||c->kind==CMD_DELETE||c->kind==CMD_OFF){
  if(wake_pending)emit("wake_cancelled",c->kind);wake_pending=0;
 }
 int physical=c->kind==CMD_SCENARIO||c->kind==CMD_OFF||c->kind==CMD_CHARGE_LID||c->kind==CMD_FLASH||c->kind==CMD_FIND||c->kind==CMD_CURRENT||c->kind==CMD_TEST;
 if(!physical||wake_dispatch)return 0;
 if(wake_pending){reply("AITO ERR WAKE BUSY. Use DIS to cancel");return 1;}
 if(sequence.active||ac_phase||off_pending||comfort_pending||lid_pending||locator_pending||batch_active)return 0;
 alarm(8);int state=rpc_watch_status();alarm(0);emit("wake_rpc_status",state);
 if(state==1)return 0;
 if(state!=3){reply("AITO ERR RPC NOT READY. No command sent");return 1;}
 if(!rpc_speed_allows_stationary(rpc_watch_speed())){reply("AITO ERR MOVING. No wake sent");return 1;}
 alarm(8);state=rpc_watch_status();alarm(0);
 if(state!=3){reply("AITO ERR RPC STATE CHANGED. Send new command");return 1;}
 /* No outer alarm across pulse: parent must finish rollback after child failure. */
 int rc=sms_wake_pulse();emit("wake_pulse_result",rc);
 if(rc){reply("AITO ERR WAKE FAILED. No command sent");return 1;}
 wake_command=*c;wake_started=boot_time();wake_next=wake_started;wake_pending=1;
 return 1;
}
static void wake_tick(void){
 if(!wake_pending||stopped||disabled)return;
 long now=boot_time();
 if(now<wake_started||now-wake_started>=25){wake_pending=0;emit("wake_timeout",1);reply("AITO ERR WAKE TIMEOUT. Send new command");return;}
 if(now<wake_next)return;wake_next=now+2;
 alarm(8);int state=rpc_watch_status();alarm(0);emit("wake_wait_rpc_status",state);rpc_watch_poll();
 now=boot_time();const struct rpc_snapshot *s=rpc_watch_snapshot();
 if(now-wake_started>=25)return;
 if(state==1&&mcu_awake()&&s->valid&&s->received_at>wake_started&&now>=s->received_at&&now-s->received_at<=3){
  struct command c=wake_command;wake_pending=0;emit("wake_ready",1);wake_dispatch=1;process(&c);wake_dispatch=0;
 }else if(state<0||state==4){wake_pending=0;reply("AITO ERR WAKE RPC FAILED. Send new command");}
}
static void sequence_start(const struct command *c){
 struct scenario plan={0};long now=boot_time();
 if(scenario_begin(&plan,c,now)){reply("AITO ERR COMBINATION. Use AC17.5..32.5 H0..3 DF/DF0. No actions sent");return;}
 if(locator_pending||lid_pending||batch_active||comfort_pending||ac_phase||off_pending){reply("AITO ERR SEQUENCE BUSY. No actions sent");return;}
 sequence=plan;emit("sequence_started",sequence.count);
}
static void sequence_tick(void){
 if(!sequence.active||sequence.waiting)return;
 long now=boot_time();
 if(now<sequence.started||now-sequence.started>180){sequence.waiting=1;step_reply("TIMEOUT. Remaining steps cancelled",0);return;}
 const struct command *c=scenario_next(&sequence,now);
 if(c){emit("sequence_step",sequence.index+1);ac_request(c);}
}
static void incoming(uint32_t handle,uint32_t event,void *data,uint32_t size){
 (void)handle;if(stopped)return;
 struct queued_command q;
 memset(&q,0,sizeof(q));
 int parsed=parse_event(event,data,size,OWNER_NUMBER,&q.command);
 if(parsed==-1)return;if(parsed==-2)q.command.kind=CMD_INVALID;
 q.received_at=boot_time();if(q.received_at<0)return;
 /* <=PIPE_BUF: atomic, nonblocking, bounded, no callback-thread vehicle work. */
 (void)write(queuefd[1],&q,sizeof(q));
}
static int subscribe(exec_fn exec,uint32_t handle,int enabled){
 uint8_t request[2]={1,(uint8_t)enabled};uint32_t response[2]={~0u,~0u};
 int result=exec(handle,0x706,request,sizeof(request),response,sizeof(response));
 return result||response[0]||response[1];
}
static int logger_safe(void){
 int fd=open("/data/mcm-core/log_config.txt",O_RDONLY);if(fd<0)return 0;
 char data[16];long n=read(fd,data,sizeof(data));close(fd);
 if(n<=0||n==(long)sizeof(data))return 0;int found=0;
 for(long i=0;i<n;i++){
  if(data[i]==' '||data[i]=='\r'||data[i]=='\n'||data[i]=='\t')continue;
  if(found||(data[i]!='0'&&data[i]!='1'))return 0;found=1;
 }
 return found;
}
int main(int argc,char **argv){
 if(argc!=2||strcmp(argv[1],"--run"))return 2;
 char exe[160];long n=readlink("/proc/self/exe",exe,sizeof(exe)-1);
 if(n<=0||n>=(long)sizeof(exe)-1)return 3;exe[n]=0;
 if(strcmp(exe,"/tmp/aito_sms_v2/agent")&&strcmp(exe,"/var/volatile/tmp/aito_sms_v2/agent"))return 3;
 exe[n-6]=0; /* remove exactly /agent from validated absolute path */
 if(chdir(exe)||setup())return 4;
 recovery_startup();
 signal(SIGINT,stop);signal(SIGTERM,stop);signal(SIGHUP,SIG_IGN);signal(SIGPIPE,SIG_IGN);signal(SIGALRM,deadline);
 if(!logger_safe()||pipe(queuefd))return 5;
 for(int i=0;i<2;i++){int f=fcntl(queuefd[i],F_GETFL);if(f<0||fcntl(queuefd[i],F_SETFL,f|O_NONBLOCK)<0)return 5;}
 void *lib=dlopen("/usr/lib/libmcm.so.0",2);if(!lib)return 6;
 init_fn init=(init_fn)dlsym(lib,"mcm_client_init");
 exec_fn exec=(exec_fn)dlsym(lib,"mcm_client_execute_command_sync");
 release_fn release=(release_fn)dlsym(lib,"mcm_client_release");
 if(!init||!exec||!release)return 6;
 alarm(15);emit("rpc_watch_open_result",rpc_watch_open());alarm(0);
 uint32_t handle=0;alarm(15);
 if(init(&handle,incoming,0)||!handle)return 7;
 int failed=subscribe(exec,handle,1);alarm(0);
 if(!failed){
  sms_exec=exec;sms_handle=handle;budgetfd=budget_open();emit("sms_reply_journal_ready",budgetfd>=0);
  emit("sms_subscribed_research_comfort_trial",1);
  while(!stopped){
   rpc_watch_poll();struct rpc_result result;int next;
   while((next=rpc_watch_take_result(&result))>0){emit("rpc_result_subtype",(int)result.subtype);emit("rpc_result_flag",(int)result.flag);emit("rpc_result_reason",(int)result.reason);off_result(&result);ac_result(&result);comfort_result_received(&result);lid_result_received(&result);locator_result_received(&result);}
   if(next<0){emit("rpc_result_queue_overflow",1);if(locator_pending)locator_finish("ERR RESULT UNKNOWN. No retry",0);if(lid_pending)lid_finish("AITO ERR CP RESULT UNKNOWN. Check lid",0);if(off_pending)off_finish("AITO ERR OFF RESULT UNKNOWN. Check car",0);if(ac_phase)ac_finish("AITO ERR AC RESULT UNKNOWN. Check car",0,0);if(comfort_pending)comfort_finish("ERR COMFORT RESULT UNKNOWN. Check car",0,0);}
   off_tick();comfort_tick();lid_tick();locator_tick();
   struct queued_command q;long nread=read(queuefd[0],&q,sizeof(q));
   if(nread==(long)sizeof(q)){
    long now=boot_time();if(now<q.received_at||now-q.received_at>10)emit("queued_command_expired",1);
    else process(&q.command);
   }else sleep(1);
   if(!stopped)wake_tick();
   if(!stopped&&(ac_phase!=2||nread!=(long)sizeof(q)))ac_tick();
   if(!stopped&&nread!=(long)sizeof(q)){batch_tick();sequence_tick();}
  }
 }
 /* Cleanup call timeout is NOT installation expiry. Never delete on signal/error. */
 alarm(10);rpc_watch_close();failed|=subscribe(exec,handle,0);failed|=release(handle)!=0;alarm(0);
 emit("stopped",failed);
 if(delete_requested){failed|=remove_owned_files();close(logfd);close(lockfd);if(chdir("..")||rmdir("aito_sms_v2"))failed=1;}
 _exit(failed?8:0);
}
#else
static void reply(const char *text){(void)text;emit("sms_reply_simulated",1);}
/* Simulation consumes raw synthetic MCM events from stdin; not present in ARM. */
int main(int argc,char **argv){
 if(argc!=2||chdir(argv[1])||setup())return 4;
 unsigned char event[448];
 while(!stopped){
  size_t used=0;while(used<sizeof(event)){long n=read(0,event+used,sizeof(event)-used);if(n<=0)break;used+=(size_t)n;}
  if(!used)break;if(used!=sizeof(event))return 9;
  struct command c;if(!parse_event(0x707,event,sizeof(event),OWNER_NUMBER,&c))process(&c);
 }
 if(delete_requested){int rc=remove_owned_files();close(logfd);close(lockfd);return rc;}
 close(logfd);close(lockfd);return 0;
}
#endif
