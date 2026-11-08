#ifndef AITO_SMS_CORE_H
#define AITO_SMS_CORE_H
#include <stdint.h>
#include <stddef.h>
enum command_kind { CMD_SCENARIO=1, CMD_STATUS, CMD_OFF, CMD_DISABLE, CMD_ENABLE, CMD_DELETE, CMD_INVALID, CMD_TEST, CMD_CHARGE_LID, CMD_FLASH, CMD_FIND, CMD_CURRENT };
enum feature { F_CLIMATE=1, F_HEAT=2, F_VENT=4, F_FRONT=8, F_REAR=16, F_MIRROR=32, F_FRONT_OFF=64, F_REAR_OFF=128 };
struct command { int kind; unsigned features; int temperature_half_c, heat, vent; };
int parse_command(const unsigned char *,size_t,struct command *);
int sender_allowed(const char *,size_t,const char *);
int parse_event(uint32_t,const void *,size_t,const char *,struct command *);
int command_allowed_disabled(const struct command *);
#endif
