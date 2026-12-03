#include "scenario.h"
/* Pure queue: no I/O, retry or restart persistence. Canonical order AC,H,DF. */
int scenario_begin(struct scenario *s,const struct command *c,long now){
 unsigned f=c->features,allowed=F_CLIMATE|F_HEAT|F_FRONT|F_FRONT_OFF;
 if(s->active||now<0||c->kind!=CMD_SCENARIO||!f||(f&~allowed)||
    ((f&F_FRONT)&&(f&F_FRONT_OFF))||
    ((f&F_CLIMATE)&&(c->temperature_half_c<35||c->temperature_half_c>65))||
    ((f&F_HEAT)&&(c->heat<0||c->heat>3)))return -1;
 struct scenario n={0};
 unsigned order[3]={F_CLIMATE,F_HEAT,f&(F_FRONT|F_FRONT_OFF)};
 for(int i=0;i<3;i++)if(order[i]&&(f&order[i])){n.steps[n.count]=*c;n.steps[n.count++].features=order[i];}
 if(n.count<2)return -1;
 n.active=1;n.started=n.due=now;*s=n;return 0;
}
const struct command *scenario_next(struct scenario *s,long now){
 if(!s->active||s->waiting||now<s->due)return 0;
 if(now<s->started||now-s->started>180)return 0;
 s->waiting=1;return &s->steps[s->index];
}
/* -1 stopped, 0 next step pending, 1 fully confirmed. */
int scenario_complete(struct scenario *s,int success,long now){
 if(!s->active||!s->waiting)return -1;
 s->waiting=0;
 if(!success||now<s->started||now-s->started>180){s->active=0;return -1;}
 if(++s->index==s->count){s->active=0;return 1;}
 s->due=now+8;return 0;
}
void scenario_cancel(struct scenario *s){s->active=s->waiting=0;}
