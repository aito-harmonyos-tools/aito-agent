#ifndef AITO_SMS_REPLY_H
#define AITO_SMS_REPLY_H
#include "rpc_watch.h"
#define SMS_REQUEST_SIZE 1708
struct sms_budget {long times[30];unsigned count,next;};
int sms_request(unsigned char *,size_t,const char *,const char *);
int sms_budget_take(struct sms_budget *,long);
int sms_status(char *,size_t,const struct rpc_snapshot *,int,long,int);
#endif
