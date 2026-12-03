#ifndef AITO_LID_H
#define AITO_LID_H
#include "rpc_watch.h"
struct lid_state {long received_at;int valid,open;};
int lid_decode(const unsigned char *,size_t,long,struct lid_state *);
int lid_admit(const struct rpc_snapshot *,const struct lid_state *,int,long,int);
int lid_frame(unsigned char *,size_t);
int lid_result(const struct rpc_result *,long,uint32_t);
int lid_observed(const struct lid_state *,int,long,long);
const struct lid_state *rpc_watch_lid(void);
int rpc_watch_lid_send(void);
#endif
