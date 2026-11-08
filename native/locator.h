#ifndef AITO_LOCATOR_H
#define AITO_LOCATOR_H
#include "rpc_watch.h"
enum locator_kind { LOC_FLASH=13,LOC_FIND=10,LOC_CURRENT=20 };
int locator_admit(const struct rpc_snapshot *,int,long,int,int);
int locator_frame(unsigned char *,size_t,int);
int locator_result(const struct rpc_result *,long,uint32_t,int);
int rpc_watch_locator_send(int);
int current_frame(unsigned char *,size_t,int);
int rpc_watch_current_send(int);
#endif
