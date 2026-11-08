#include "lid.h"
/* Pinned magic VHR5404 mapping: CAN0x2a1, group2 index18, five samples.
 * Body comprises 4 XOR regions of788 bytes; final two flags are separate.
 * all-FF is unavailable. Require all available samples to agree. Receipt age
 * is not ECU measurement age; success additionally requires MCU completion. */
int lid_decode(const unsigned char *p,size_t n,long now,struct lid_state *out){
 if(!p||!out||now<0||n!=3164||p[0]!=0x0c||p[1]!=0x58||p[4]!=0x54||p[5]!=4)return -1;
 struct lid_state s={now,0,0};
 for(int k=0;k<4;k++){
  unsigned char x=0;for(int i=0;i<788;i++)x^=p[6+k*788+i];
  if(x!=p[6+3154+k]){*out=s;return -1;}
 }
 int seen=0,conflict=0;
 for(int sample=0;sample<5;sample++){
  const unsigned char *b=p+158+sample*424;int unavailable=1;
  for(int j=0;j<8;j++)if(b[j]!=255)unavailable=0;
  if(unavailable)continue;
  int open=(b[4]>>5)&1;
  if(seen&&s.open!=open)conflict=1;
  s.open=open;seen++;
 }
 s.valid=seen>0&&!conflict;*out=s;return 0;
}
int lid_admit(const struct rpc_snapshot *s,const struct lid_state *l,int online,long now,int speed){
 if(!online||!s||!l||!s->valid||!l->valid||now<0||now<s->received_at||now<l->received_at||now-s->received_at>3||now-l->received_at>3)return -1;
 if((s->bcm!=0&&s->bcm!=2)||!rpc_speed_allows_stationary(speed))return -1;
 return l->open?1:0; /* already open vs one open request */
}
int lid_frame(unsigned char *out,size_t cap){
 const unsigned char bytes[12]={0,8,144,4,0x31,7,0,0,0,0,33,1};
 if(!out||cap<12)return -1;for(int i=0;i<12;i++)out[i]=bytes[i];return 12;
}
int lid_result(const struct rpc_result *r,long sent,uint32_t header){
 if(!r||r->subtype!=33)return 0;
 struct rpc_result copy=*r;copy.subtype=5;
 return rpc_off_result(&copy,sent,header);
}
int lid_observed(const struct lid_state *l,int online,long now,long ack){
 return online&&l&&l->valid&&l->open&&l->received_at>ack&&now>=l->received_at&&now-l->received_at<=3;
}
