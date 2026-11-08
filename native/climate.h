#ifndef AITO_CLIMATE_H
#define AITO_CLIMATE_H
#include "rpc_watch.h"
/* Pure admission/result logic; no transport and no engine commands. */
int climate_admit(const struct rpc_snapshot *,int,long,int,int);
int climate_frame(unsigned char *,size_t,int,int);
int climate_result(const struct rpc_result *,long,uint32_t,int);
int climate_observed(const struct rpc_snapshot *,int,long,long,int);
#endif
