#include "platform.h"
#include "rpc_watch.h"
#include "climate.h"
#include "comfort.h"
#include "lid.h"
#include "locator.h"
static uint32_t be32(const unsigned char *p){return (uint32_t)p[0]<<24|(uint32_t)p[1]<<16|(uint32_t)p[2]<<8|p[3];}
int rpc_speed_allows_stationary(int speed){
 /* OEM valid raw range is 0..4800. -1 means no sample; larger uint16
  * values are unavailable, not zero. Reject malformed caller values. */
 return speed>=-1&&speed<=65535&&!(speed>0&&speed<=4800);
}
int rpc_decode(const unsigned char *p,size_t n,long now,struct rpc_snapshot *snapshot,struct rpc_result *result){
 if(!p||!snapshot||!result||now<0||n<6||n>8196)return -1;
 unsigned declared=(unsigned)p[0]*256+p[1];if(declared<2||n!=declared+4u)return -1;
 unsigned service=(unsigned)p[4]*256+p[5];
 if(service==0x2201){
  if(n!=183)return -1;
  struct rpc_snapshot value={now,1,p[76],p[59],(int)p[52]+(int)p[53]*256,p[62],p[77],p[78],snapshot->engine_received_at,snapshot->engine_valid,snapshot->rpm};
  if(value.soc_tenths>1000)value.soc_tenths=-1;
  if(value.fuel>100)value.fuel=-1;
  *snapshot=value;return 1;
 }
 if(service==0x0302){
  /* Same structural walk as the saved, live-tested RMS decoder. */
  snapshot->engine_valid=0;
  if(n<43||p[20]!=1||p[41]!=2||(p[42]!=1&&p[42]!=2))return -1;
  size_t pos=43+12u*p[42];
  if(n<=pos)return -1;
  if(p[pos]!=4)return 3; /* Engine section absent; do not reuse old RPM. */
  if(n<pos+6)return -1;
  unsigned rpm=(unsigned)p[pos+2]*256+p[pos+3];
  snapshot->engine_received_at=now;snapshot->rpm=(int)rpm;
  snapshot->engine_valid=rpm<=8000;return 3;
 }
 if(service==0x3108){
  if(n!=18)return -1; /* Extended booking variant is different and unverified. */
  struct rpc_result value={now,be32(p+6),be32(p+10),p[14],p[15],(unsigned)p[16]*256+p[17]};
  *result=value;return 2;
 }
 return 0;
}
/* Return 1 for already off, 0 for a remote-mode OFF attempt, -1 otherwise. */
int rpc_off_admit(const struct rpc_snapshot *s,int connected,long now){
 if(!s||!connected||!s->valid||now<0||now<s->received_at||now-s->received_at>3)return -1;
 if(s->bcm!=0&&s->bcm!=2)return -1;
 if(s->hvac==1)return 1;
 return s->bcm==2&&s->hvac==2?0:-1;
}
/* No request ID exists: this is only a temporal association, never proof alone.
 * A later fresh HVAC=OFF is also required by the caller. */
int rpc_off_result(const struct rpc_result *r,long sent,uint32_t header){
 if(!r||sent<0||r->received_at<sent||r->received_at-sent>20||
    r->header_time_a<header||r->header_time_a>header+30u||
    r->header_time_b<header||r->header_time_b>header+30u||r->subtype!=5)return 0;
 if(r->flag==0)return -1;
 return r->flag==1&&(r->reason==0x1000||r->reason==0x1097)?1:0;
}
#ifndef HOST_TEST
typedef void (*signal_callback)(void *,const char *,const char *,const char *,const char *,void *,void *);
static void *(*bus_get)(int,void *,void **);
static void *(*call_sync)(void *,const char *,const char *,const char *,const char *,void *,const void *,int,int,void *,void **);
static void *(*variant_new)(const char *,...);
static void *(*fixed_new)(const void *,const void *,size_t,size_t);
static void *(*child_get)(void *,size_t),*(*variant_get)(void *);
static const char *(*string_get)(void *,size_t *),*(*type_get)(void *);
static const void *(*fixed_get)(void *,size_t *,size_t);
static void (*variant_unref)(void *),(*object_unref)(void *),(*error_free)(void *);
static unsigned (*subscribe_signal)(void *,const char *,const char *,const char *,const char *,const char *,int,signal_callback,void *,void *);
static void (*unsubscribe_signal)(void *,unsigned);
static int (*iterate)(void *,int);
static int (*connection_closed)(void *);
extern int setenv(const char *,const char *,int);
static void *bus;
static unsigned data_subscription,owner_subscription,queue_head,queue_count;
static struct rpc_result result_queue[64];
static int queue_overflow;
static int online;
static char owner[64];
static struct rpc_snapshot snapshot;
static struct comfort_state comfort;
static struct lid_state lid;
static uint32_t latest_header;
static int latest_speed=-1;
static struct rpc_result result;
static long now_boot(void){struct timespec t;return clock_gettime(7,&t)?-1:t.tv_sec;}
static void invalidate(void){online=0;snapshot.valid=0;snapshot.engine_valid=0;comfort.valid=0;lid.valid=0;}
static void changed(void *connection,const char *sender,const char *path,const char *iface,const char *name,void *params,void *user){
 (void)connection;(void)sender;(void)path;(void)iface;(void)name;(void)user;
 if(strcmp(type_get(params),"(sss)")){invalidate();return;}
 void *value=child_get(params,2);const char *current=string_get(value,0);
 if(!current||strcmp(current,owner))invalidate();
 variant_unref(value);
}
static void incoming(void *connection,const char *sender,const char *path,const char *iface,const char *name,void *params,void *user){
 (void)connection;(void)user;
 if(!online||!sender||strcmp(sender,owner)||strcmp(path,"/neusoft/Tbox/GDbus/RPCInterface")||
    strcmp(iface,"neusoft.tbox.gdbus.service.rpc")||strcmp(name,"MagicRecvSignal")||strcmp(type_get(params),"(v)"))return;
 void *wrapped=child_get(params,0),*value=variant_get(wrapped);
 if(!strcmp(type_get(value),"ay")){
  size_t n=0;const unsigned char *p=fixed_get(value,&n,1);
  int decoded=rpc_decode(p,n,now_boot(),&snapshot,&result);
  if(n>=6&&p[4]==0x54&&p[5]==4&&lid_decode(p,n,now_boot(),&lid)<0)lid.valid=0;
  if(decoded==1){comfort_decode(p,n,now_boot(),&comfort);latest_header=be32(p+6);latest_speed=(int)p[54]+256*(int)p[55];}
  if(decoded==2){
   if(queue_count==64){queue_overflow=1;invalidate();}
   else{result_queue[(queue_head+queue_count)%64]=result;queue_count++;}
  }
 }
 variant_unref(value);variant_unref(wrapped);
}
static int get_owner(int initial){
 void *error=0;
 void *reply=call_sync(bus,"org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus",
   "GetNameOwner",variant_new("(s)","neusoft.Tbox.GDbus.RPCInterface"),0,0,2500,0,&error);
 if(error)error_free(error);if(!reply)return -1;
 int ok=0;
 if(!strcmp(type_get(reply),"(s)")){
  void *value=child_get(reply,0);size_t n=0;const char *text=string_get(value,&n);
  if(text&&n>1&&n<sizeof(owner)&&text[0]==':'){
   if(initial){memcpy(owner,text,n+1);ok=1;}else ok=!strcmp(owner,text);
  }
  variant_unref(value);
 }
 variant_unref(reply);return ok?0:-1;
}
int rpc_watch_open(void){
 if(setenv("DBUS_SESSION_BUS_ADDRESS","unix:path=/tmp/dbus-neu",1))return -1;
 void *lib=dlopen("libgio-2.0.so.0",2);if(!lib)return -1;
#define LOAD(x,n) do{*(void **)(&(x))=dlsym(lib,n);if(!(x))return -1;}while(0)
 LOAD(bus_get,"g_bus_get_sync");LOAD(call_sync,"g_dbus_connection_call_sync");
 LOAD(fixed_new,"g_variant_new_fixed_array");LOAD(variant_new,"g_variant_new");LOAD(child_get,"g_variant_get_child_value");
 LOAD(variant_get,"g_variant_get_variant");LOAD(string_get,"g_variant_get_string");
 LOAD(type_get,"g_variant_get_type_string");LOAD(fixed_get,"g_variant_get_fixed_array");
 LOAD(variant_unref,"g_variant_unref");LOAD(object_unref,"g_object_unref");LOAD(error_free,"g_error_free");
 LOAD(subscribe_signal,"g_dbus_connection_signal_subscribe");
 LOAD(unsubscribe_signal,"g_dbus_connection_signal_unsubscribe");LOAD(iterate,"g_main_context_iteration");
 LOAD(connection_closed,"g_dbus_connection_is_closed");
#undef LOAD
 void *error=0;bus=bus_get(2,0,&error);if(error)error_free(error);
 if(!bus||get_owner(1))return -1;
 owner_subscription=subscribe_signal(bus,"org.freedesktop.DBus","org.freedesktop.DBus","NameOwnerChanged",
  "/org/freedesktop/DBus","neusoft.Tbox.GDbus.RPCInterface",0,changed,0,0);
 data_subscription=subscribe_signal(bus,owner,"neusoft.tbox.gdbus.service.rpc","MagicRecvSignal",
  "/neusoft/Tbox/GDbus/RPCInterface",0,0,incoming,0,0);
 /* Synchronous roundtrip after AddMatch requests; pin and recheck unique owner. */
 if(!owner_subscription||!data_subscription||get_owner(0))return -1;
 online=1;return 0;
}
void rpc_watch_poll(void){
 if(bus&&iterate){
  if(connection_closed(bus)){invalidate();return;}
  for(unsigned i=0;i<64&&iterate(0,0);i++){}
 }
}
const struct lid_state *rpc_watch_lid(void){return &lid;}
uint32_t rpc_watch_header(void){return latest_header;}
int rpc_watch_speed(void){return latest_speed;}
int rpc_watch_status(void){
 if(!online||get_owner(0))return -1;
 void *error=0,*r=call_sync(bus,owner,"/neusoft/Tbox/GDbus/RPCInterface","neusoft.tbox.gdbus.service.rpc","CtrlRPCAction",variant_new("(s)","Status"),0,1,2500,0,&error);
 if(error)error_free(error);if(!r)return -1;
 int state=-1;
 if(!strcmp(type_get(r),"(s)")){
  void *v=child_get(r,0);const char *s=string_get(v,0);
  if(s&&strlen(s)==8&&s[0]=='S'&&s[1]=='t'&&s[2]=='a'&&s[3]=='t'&&s[4]=='u'&&s[5]=='s'&&s[6]==':'&&s[7]>='0'&&s[7]<='4')state=s[7]-'0';
  variant_unref(v);
 }
 variant_unref(r);return state;
}
static int climate_send(int action,int temperature,int preflight,int kind,int value){
 if(!online||get_owner(0))return -1;
 void *error=0;
 void *r=call_sync(bus,owner,"/neusoft/Tbox/GDbus/RPCInterface","neusoft.tbox.gdbus.service.rpc",
  "CtrlRPCAction",variant_new("(s)","Status"),0,1,2500,0,&error);
 if(error)error_free(error);
 if(!r)return -1;
 int ready=0;
 if(!strcmp(type_get(r),"(s)")){
  void *v=child_get(r,0);const char *s=string_get(v,0);ready=s&&!strcmp(s,"Status:1");variant_unref(v);
 }
 variant_unref(r);rpc_watch_poll();
 if(!ready||!online||queue_count||queue_overflow)return -1;
 if(kind==LOC_FLASH||kind==LOC_FIND){if(!locator_admit(&snapshot,online,now_boot(),latest_speed,kind))return -1;}
 else if(kind==101){if(value<6||value>32||!locator_admit(&snapshot,online,now_boot(),latest_speed,LOC_CURRENT))return -1;}
 else if(kind==100){if(lid_admit(&snapshot,&lid,online,now_boot(),latest_speed)!=0)return -1;}
 else if(kind){if(!comfort_admit(&snapshot,&comfort,online,now_boot(),latest_speed,kind,value))return -1;}
 else if(preflight){if(!climate_admit(&snapshot,online,now_boot(),latest_speed,temperature))return -1;}
 else if(action!=0||rpc_off_admit(&snapshot,online,now_boot())!=0)return -1;
 unsigned char bytes[14];int length=kind==101?current_frame(bytes,sizeof(bytes),value):(kind==LOC_FLASH||kind==LOC_FIND)?locator_frame(bytes,sizeof(bytes),kind):kind==100?lid_frame(bytes,sizeof(bytes)):kind?comfort_frame(bytes,sizeof(bytes),kind,value):climate_frame(bytes,sizeof(bytes),action,temperature);
 if(length<0)return -1;
 error=0;r=call_sync(bus,owner,"/neusoft/Tbox/GDbus/RPCInterface","neusoft.tbox.gdbus.service.rpc",
  "SendRPCData",variant_new("(v)",fixed_new("y",bytes,(size_t)length,1)),0,1,2500,0,&error);
 if(error)error_free(error);
 if(!r)return -2; /* Possibly sent. Never retry. */
 int rc=-2;
 if(!strcmp(type_get(r),"(v)")){
  void *w=child_get(r,0),*v=variant_get(w);
  if(!strcmp(type_get(v),"ay")){size_t n=0;const unsigned char *p=fixed_get(v,&n,1);if(p&&n==1&&!p[0])rc=0;}
  variant_unref(v);variant_unref(w);
 }
 variant_unref(r);return rc;
}
int rpc_watch_current_send(int value){return climate_send(0,0,0,101,value);}
int rpc_watch_locator_send(int kind){if(kind!=LOC_FLASH&&kind!=LOC_FIND)return -1;return climate_send(0,0,0,kind,0);}
int rpc_watch_lid_send(void){return climate_send(0,0,0,100,0);}
int rpc_watch_off_send(void){return climate_send(0,48,0,0,0);}
int rpc_watch_climate_send(int action,int temperature){return climate_send(action,temperature,1,0,0);}
const struct comfort_state *rpc_watch_comfort(void){return &comfort;}
int rpc_watch_comfort_send(int kind,int value){return climate_send(0,48,0,kind,value);}
void rpc_watch_close(void){
 invalidate();if(!bus)return;
 if(data_subscription)unsubscribe_signal(bus,data_subscription);
 if(owner_subscription)unsubscribe_signal(bus,owner_subscription);
 object_unref(bus);bus=0;
}
int rpc_watch_online(void){return online;}
const struct rpc_snapshot *rpc_watch_snapshot(void){return &snapshot;}
int rpc_watch_take_result(struct rpc_result *out){
 if(queue_overflow){queue_count=0;queue_overflow=0;return -1;}
 if(!queue_count)return 0;*out=result_queue[queue_head];queue_head=(queue_head+1)%64;queue_count--;return 1;
}
#endif
