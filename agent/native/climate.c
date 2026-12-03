#include "climate.h"
int climate_admit(const struct rpc_snapshot *s,int online,long now,int speed,int temperature){
 /* Sleep stops telemetry. Owner policy permits an aged valid snapshot for
  * admission; post-command verification still requires fresh feedback. */
 if(temperature<35||temperature>65||!rpc_speed_allows_stationary(speed)||!s||!online||!s->valid||
    now<0||s->received_at<0||now<s->received_at)return 0;
 if((s->bcm!=0&&s->bcm!=2)||s->hvac!=1||s->soc_tenths<0||s->soc_tenths>1000||s->fuel<0||s->fuel>100)return 0;
 return s->soc_tenths>=150||s->fuel>=20;
}
int climate_frame(unsigned char *out,size_t cap,int action,int temperature){
 if(!out||cap<13||(action!=0&&action!=1)||temperature<35||temperature>65)return -1;
 const unsigned char frame[13]={0,9,144,4,0x31,7,0,0,0,0,5,(unsigned char)action,(unsigned char)temperature};
 for(unsigned i=0;i<13;i++)out[i]=frame[i];return 13;
}
int climate_result(const struct rpc_result *r,long sent,uint32_t header,int action){
 /* MCU header clocks and cached 2201 timestamps can diverge after sleep.
  * They are not request IDs. Associate only within the active local receive
  * window; the caller also requires fresh state and rejects duplicate ACKs. */
 (void)header;
 if(!r||sent<0||r->received_at<sent||r->received_at-sent>20||r->subtype!=5)return 0;
 if(r->flag==0)return -1;
 if(r->flag!=1)return 0;
 /* Preflight may only authorize ON when MCU confirms already OFF. */
 return (action==0&&r->reason==0x1097)||(action==1&&r->reason==0x1000)?1:-2;
}
int climate_observed(const struct rpc_snapshot *s,int online,long now,long ack,int temperature){
 return s&&online&&s->valid&&now>=s->received_at&&now-s->received_at<=3&&
  s->received_at>ack&&s->bcm==2&&s->hvac==2&&temperature>=35&&temperature<=65&&
  s->target_left_raw==temperature-35&&s->target_right_raw==temperature-35;
}
