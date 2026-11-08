#include "core.h"

static int same(const char *a,const char *b){while(*a&&*a==*b){a++;b++;}return *a==*b;}
static size_t length(const char *s){size_t n=0;while(s[n])n++;return n;}
static int temp(const char *s){
 size_t n=length(s);if(n!=2&&n!=4)return -1;
 if(s[0]<'0'||s[0]>'9'||s[1]<'0'||s[1]>'9')return -1;
 int v=((s[0]-'0')*10+s[1]-'0')*2;
 if(n==4){if((s[2]!='.'&&s[2]!=',')||(s[3]!='0'&&s[3]!='5'))return -1;v+=s[3]=='5';}
 return v>=35&&v<=65?v:-1;
}
int parse_command(const unsigned char *input,size_t size,struct command *out){
 if(!input||!out||!size||size>80)return -1;
 char text[81];size_t n=0;int space=1;
 for(size_t i=0;i<size;i++){
  unsigned char c=input[i];
  if(c<32||c>126)return -1; /* ASCII/GSM-compatible command alphabet only. */
  if(c==' '){if(!space){text[n++]=' ';space=1;}continue;}
  if(c>='a'&&c<='z')c=(unsigned char)(c-'a'+'A');
  text[n++]=(char)c;space=0;
 }
 if(n&&text[n-1]==' ')n--;text[n]=0;if(!n)return -1;
 struct command result={0,0,0,0,0};
 const char *names[]={"S","OFF","DIS","ENA","DEL","TEST","CP","FLASH","FIND"};
 const int kinds[]={CMD_STATUS,CMD_OFF,CMD_DISABLE,CMD_ENABLE,CMD_DELETE,CMD_TEST,CMD_CHARGE_LID,CMD_FLASH,CMD_FIND};
 for(unsigned i=0;i<sizeof(kinds)/sizeof(kinds[0]);i++)if(same(text,names[i])){result.kind=kinds[i];*out=result;return 0;}
 if(text[0]=='I'){
  const char *q=text+1;if(*q==' ')q++;
  int value=0,digits=0;
  while(*q>='0'&&*q<='9'){if(++digits>2)return -1;value=value*10+(*q++-'0');}
  if(*q||!digits||value<6||value>32)return -1;
  result.kind=CMD_CURRENT;result.heat=value;*out=result;return 0;
 }
 result.kind=CMD_SCENARIO;
 if(text[0]=='W'||text[0]=='C'){
  int t=n==1?(text[0]=='W'?48:44):temp(text+1);if(t<0)return -1;
  result.temperature_half_c=t;
  if(text[0]=='W'){result.features=F_CLIMATE|F_HEAT|F_FRONT|F_REAR|F_MIRROR;result.heat=2;}
  else{result.features=F_CLIMATE|F_VENT;result.vent=2;}
  *out=result;return 0;
 }
 char *token=text;
 while(*token){
  char *end=token;while(*end&&*end!=' ')end++;
  int more=*end!=0;*end=0;unsigned f=0;
  if(token[0]=='A'&&token[1]=='C'){
   int t=temp(token+2);if(t<0)return -1;result.temperature_half_c=t;f=F_CLIMATE;
  }else if((token[0]=='H'||token[0]=='V')&&token[1]>='0'&&token[1]<='3'&&!token[2]){
   if(token[0]=='H'){f=F_HEAT;result.heat=token[1]-'0';}else{f=F_VENT;result.vent=token[1]-'0';}
  }else if(same(token,"DF"))f=F_FRONT;
  else if(same(token,"DF0"))f=F_FRONT_OFF;
  else if(same(token,"RR"))f=F_REAR;
  else if(same(token,"RR0"))f=F_REAR_OFF;
  else if(same(token,"MR"))f=F_MIRROR;
  else return -1;
  if((f==F_FRONT&&(result.features&F_FRONT_OFF))||(f==F_FRONT_OFF&&(result.features&F_FRONT)))return -1;
  if((f==F_REAR&&(result.features&F_REAR_OFF))||(f==F_REAR_OFF&&(result.features&F_REAR)))return -1;
  if(result.features&f)return -1;result.features|=f;
  if((result.features&(F_HEAT|F_VENT))==(F_HEAT|F_VENT))return -1;
  if(!more)break;token=end+1;
 }
 if(!result.features)return -1;*out=result;return 0;
}
static int number(const char *s,size_t capacity,const char **digits,size_t *count){
 if(!s||!capacity)return -1;size_t n=0;
 while(n<capacity&&s[n])n++;
 if(n==capacity)return -1;
 size_t start=n&&s[0]=='+'?1:0;
 if(n-start<8||n-start>15||s[start]<'1'||s[start]>'9')return -1;
 for(size_t i=start;i<n;i++)if(s[i]<'0'||s[i]>'9')return -1;
 *digits=s+start;*count=n-start;return 0;
}
int sender_allowed(const char *sender,size_t cap,const char *owner){
 const char *a=0,*b=0;size_t an=0,bn=0;
 if(number(sender,cap,&a,&an)||number(owner,32,&b,&bn)||an!=bn)return 0;
 unsigned difference=0;for(size_t i=0;i<an;i++)difference|=(unsigned char)a[i]^(unsigned char)b[i];
 return difference==0;
}
static uint32_t le32(const unsigned char *p){return (uint32_t)p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24;}
int parse_event(uint32_t event,const void *data,size_t size,const char *owner,struct command *out){
 if(event!=0x707||!data||size!=448||!owner)return -1;
 const unsigned char *p=data;
 if(le32(p)!=0||le32(p+4)>80||!sender_allowed((const char *)p+168,256,owner))return -1;
 return parse_command(p+8,le32(p+4),out)?-2:0;
}
int command_allowed_disabled(const struct command *c){return c&&c->kind>=CMD_STATUS&&c->kind<=CMD_DELETE;}
