#ifndef AITO_RPC_WATCH_H
#define AITO_RPC_WATCH_H
#include <stddef.h>
#include <stdint.h>
struct rpc_snapshot {long received_at;int valid,hvac,bcm,soc_tenths,fuel,target_left_raw,target_right_raw;long engine_received_at;int engine_valid,rpm;};
struct rpc_result {long received_at;uint32_t header_time_a,header_time_b;unsigned subtype,flag,reason;};
/* 1=status, 2=result, 3=engine, 0=unhandled, -1=malformed. No actuation decisions. */
int rpc_decode(const unsigned char *,size_t,long,struct rpc_snapshot *,struct rpc_result *);
/* Guarded climate and experimental comfort; no engine or raw CAN interface. */
int rpc_off_admit(const struct rpc_snapshot *,int,long);
int rpc_off_result(const struct rpc_result *,long,uint32_t);
int rpc_watch_off_send(void);
int rpc_watch_climate_send(int,int);
int rpc_watch_speed(void);
/* Owner policy: unknown speed allowed; valid motion blocked. */
int rpc_speed_allows_stationary(int speed);
struct comfort_state;
const struct comfort_state *rpc_watch_comfort(void);
int rpc_watch_comfort_send(int,int);
uint32_t rpc_watch_header(void);
int rpc_watch_open(void);
void rpc_watch_poll(void);
void rpc_watch_close(void);
int rpc_watch_online(void);
int rpc_watch_status(void);
const struct rpc_snapshot *rpc_watch_snapshot(void);
int rpc_watch_take_result(struct rpc_result *);
#endif
