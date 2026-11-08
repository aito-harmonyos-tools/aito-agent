#ifndef AITO_COMFORT_H
#define AITO_COMFORT_H
#include "rpc_watch.h"
/* Experimental remote comfort request kinds. Never raw CAN or engine commands. */
enum comfort_kind { COM_HEAT=1,COM_VENT=2,COM_FRONT=3,COM_REAR=4 };
struct comfort_state {long received_at;int valid,heat_left,heat_right,rear_left,rear_right,vent_left,vent_right,front,rear;};
int comfort_decode(const unsigned char *,size_t,long,struct comfort_state *);
int comfort_frame(unsigned char *,size_t,int,int);
int comfort_matches(const struct comfort_state *,int,int);
int comfort_admit(const struct rpc_snapshot *,const struct comfort_state *,int,long,int,int,int);
int comfort_result(const struct rpc_result *,long,uint32_t,int);
#endif
