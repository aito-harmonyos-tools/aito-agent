#include "platform.h"
#include "core.h"
#include "sms_reply.h"
/* RIL 0x702: format=0 (GSM7), length, body[1440], destination at 1448.
 * Encode only the common ASCII/GSM alphabet; no extensions or multipart. */
int sms_request(unsigned char *out,size_t cap,const char *owner,const char *text){
 if(!out||cap!=SMS_REQUEST_SIZE||!text||!sender_allowed(owner,32,owner))return -1;
 size_t n=0;while(n<=140&&text[n]){
  unsigned char c=text[n];
  if(!((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||c==' '||c=='.'||c==','||c==':'||c==';'||c=='='||c=='!'||c=='?'||c=='%'||c=='/'||c=='-'))return -1;
  n++;
 }
 if(!n||n>140)return -1;
 memset(out,0,cap);out[4]=(unsigned char)n;
 memcpy(out+8,text,n);memcpy(out+1448,owner,strlen(owner));return 0;
}
/* Sliding hour: count failed/uncertain attempts too; five seconds between sends. */
int sms_budget_take(struct sms_budget *b,long now){
 if(!b||now<0||b->count>30||b->next>=30)return -1;
 if(b->count){long last=b->times[(b->next+29)%30];if(now<last||now-last<5)return -1;}
 if(b->count==30&&(now<b->times[b->next]||now-b->times[b->next]<3600))return -1;
 b->times[b->next]=now;b->next=(b->next+1)%30;if(b->count<30)b->count++;return 0;
}
/* Append only complete fields; never return a truncated status as success. */
static int add_field(char *out,size_t cap,const char *field){
 size_t used=strlen(out),extra=strlen(field);
 if(used+extra>=cap||used+extra>140)return -1;
 memcpy(out+used,field,extra+1);return 0;
}
/* AIR TEMP/GPS have no validated TBox source yet: omit them entirely. */
int sms_status(char *out,size_t cap,const struct rpc_snapshot *s,int online,long now,int disabled){
 if(!out||!cap)return -1;
 int n=snprintf(out,cap,"AITO S SMS=%s",disabled?"DIS":"ENA");
 if(n<0||(size_t)n>=cap||n>140)return -1;
 const char *author=" author: t.me/alvoronoff";
 if(!s||!online||!s->valid||now<0||now<s->received_at){
  if(add_field(out,cap," ERR=STATUS UNAVAILABLE"))return -1;
  return add_field(out,cap,author);
 }
 char field[48];
 if(s->soc_tenths>=0&&s->soc_tenths<=1000){
  snprintf(field,sizeof(field)," BAT=%d.%d%%",s->soc_tenths/10,s->soc_tenths%10);
  if(add_field(out,cap,field))return -1;
 }
 if(s->fuel>=0&&s->fuel<=100){
  snprintf(field,sizeof(field)," FUEL=%d%%",s->fuel);
  if(add_field(out,cap,field))return -1;
 }
 if(s->hvac==1||s->hvac==2){
  snprintf(field,sizeof(field)," MODE=%d",s->hvac);
  if(add_field(out,cap,field))return -1;
 }
 if(s->bcm>=0&&s->bcm<=2){
  snprintf(field,sizeof(field)," BCM=%d",s->bcm);
  if(add_field(out,cap,field))return -1;
 }
 if(now-s->received_at>5&&add_field(out,cap," STALE"))return -1;
 if(now-s->received_at<=5&&s->engine_valid&&s->rpm>0&&s->rpm<=8000&&
    now>=s->engine_received_at&&now-s->engine_received_at<=5){
  snprintf(field,sizeof(field)," RPM=%d",s->rpm);
  if(add_field(out,cap,field))return -1;
 }
 return add_field(out,cap,author);
}
