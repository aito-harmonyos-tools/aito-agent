#include "locator.h"
static int supported(int kind){return kind==LOC_FLASH||kind==LOC_FIND||kind==LOC_CURRENT;}
int locator_admit(const struct rpc_snapshot *s,int online,long now,int speed,int kind){
 return supported(kind)&&online&&s&&s->valid&&now>=0&&now>=s->received_at&&now-s->received_at<=3&&(s->bcm==0||s->bcm==2)&&rpc_speed_allows_stationary(speed);
}
int locator_frame(unsigned char *out,size_t cap,int kind){
 if(!out||cap<12||(!supported(kind)||kind==LOC_CURRENT))return -1;
 const unsigned char bytes[12]={0,8,144,4,0x31,7,0,0,0,0,0,1};
 for(int i=0;i<12;i++)out[i]=bytes[i];out[10]=(unsigned char)kind;return 12;
}
int locator_result(const struct rpc_result *r,long sent,uint32_t header,int kind){
 if(!r||!supported(kind)||r->subtype!=(unsigned)kind)return 0;
 if(kind==LOC_CURRENT){
  if(sent<0||r->received_at<sent||r->received_at-sent>20||r->header_time_a<header||r->header_time_a>header+30u||r->header_time_b<header||r->header_time_b>header+30u)return 0;
  if(r->flag==0)return -1;
  return r->flag==1&&r->reason==0?1:-1;
 }
 struct rpc_result copy=*r;copy.subtype=5;
 int matched=rpc_off_result(&copy,sent,header);
 if(matched<0)return -1;
 /* Callback24 writes1000. Do not treat climate's already-off1097 as success. */
 return matched==1&&r->reason==0x1000?1:0;
}

/* Experimental numeric setting, not a declaration of electrical limits. */
int current_frame(unsigned char *out,size_t cap,int value){
 if(!out||cap<13||value<6||value>32)return -1;
 const unsigned char b[13]={0,9,144,4,0x31,7,0,0,0,0,20,1,(unsigned char)value};
 for(int i=0;i<13;i++)out[i]=b[i];return 13;
}
