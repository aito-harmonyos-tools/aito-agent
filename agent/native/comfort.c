#include "comfort.h"
static int seat_valid(int n){return n==1||n==2||n==3||n==5;}
int comfort_decode(const unsigned char *p,size_t n,long now,struct comfort_state *out){
 if(!p||!out||now<0||n!=183||p[0]!=0||p[1]!=179||p[4]!=0x22||p[5]!=1)return -1;
 struct comfort_state s={now,1,p[72]&15,p[72]>>4,p[132]&15,p[132]>>4,p[182]&15,p[182]>>4,p[99]&15,p[99]>>4};
 s.valid=seat_valid(s.heat_left)&&seat_valid(s.heat_right)&&seat_valid(s.rear_left)&&seat_valid(s.rear_right)&&seat_valid(s.vent_left)&&seat_valid(s.vent_right)&&(s.front==1||s.front==2)&&(s.rear==1||s.rear==2);
 *out=s;return 0;
}
int comfort_frame(unsigned char *out,size_t cap,int kind,int value){
 if(!out||cap<14||kind<1||kind>3||value<0||value>(kind>=COM_FRONT?1:3))return -1;
 int length=kind>=COM_FRONT?12:14;
 for(int i=0;i<14;i++)out[i]=0;
 out[1]=(unsigned char)(length-4);out[2]=144;out[3]=4;out[4]=0x31;out[5]=7;
 out[10]=(unsigned char)(kind>=COM_FRONT?15:4);
 if(kind>=COM_FRONT)out[11]=(unsigned char)(kind==COM_REAR?value<<4:value);
 else{
  int nibble=kind==COM_HEAT?(value?value:5):(value?value+5:10);
  out[11]=(unsigned char)(nibble|(nibble<<4));
  /* Rear requests=0 (no selected level); explicit extra byte=0 avoids
   * omitted request+3 observed in static MCU parser. Experimental wire variant. */
  out[12]=0;out[13]=0;
 }
 return length;
}
int comfort_matches(const struct comfort_state *s,int kind,int value){
 if(!s||!s->valid)return 0;
 if(kind==COM_HEAT)return s->heat_left==(value?value:5)&&s->heat_right==(value?value:5);
 if(kind==COM_VENT)return s->vent_left==(value?value:5)&&s->vent_right==(value?value:5);
 if(kind==COM_REAR)return s->rear==(value?2:1);
 return kind==COM_FRONT&&s->front==(value?2:1);
}
int comfort_admit(const struct rpc_snapshot *s,const struct comfort_state *c,int online,long now,int speed,int kind,int value){
 if(!s||!c||!online||!s->valid||!c->valid||now<0||now<s->received_at||now<c->received_at||now-s->received_at>3||now-c->received_at>3||!rpc_speed_allows_stationary(speed)||s->bcm!=2||s->hvac!=2)return 0;
 if(kind<1||kind>3||value<0||value>(kind>=COM_FRONT?1:3))return 0;
 if(s->soc_tenths<0||s->soc_tenths>1000||s->fuel<0||s->fuel>100||(s->soc_tenths<150&&s->fuel<20))return 0;
 /* First research trial starts with rear seats off; verify they stay off. */
 if(c->rear_left!=5||c->rear_right!=5)return 0;
 /* Packed RR writes first/front flag0; trial requires it already OFF. */
 if(kind==COM_REAR&&c->front!=1)return 0;
 if(kind==COM_HEAT&&(c->vent_left!=5||c->vent_right!=5))return 0;
 if(kind==COM_VENT&&(c->heat_left!=5||c->heat_right!=5))return 0;
 return 1;
}
int comfort_result(const struct rpc_result *r,long sent,uint32_t header,int kind){
 if(!r||kind<1||kind>4||r->subtype!=(unsigned)(kind>=COM_FRONT?15:4))return 0;
 struct rpc_result copy=*r;copy.subtype=5;
 int matched=rpc_off_result(&copy,sent,header);
 if(matched<0)return -1;
 if(r->flag==1&&r->reason!=0x1000&&r->received_at>=sent&&r->received_at-sent<=20&&r->header_time_a>=header&&r->header_time_a<=header+30u&&r->header_time_b>=header&&r->header_time_b<=header+30u)return -2;
 return matched==1&&r->reason==0x1000?1:0;
}
