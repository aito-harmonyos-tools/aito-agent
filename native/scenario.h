#ifndef AITO_SCENARIO_H
#define AITO_SCENARIO_H
#include "core.h"
struct scenario { struct command steps[3]; int count,index,active,waiting; long started,due; };
int scenario_begin(struct scenario *,const struct command *,long);
const struct command *scenario_next(struct scenario *,long);
int scenario_complete(struct scenario *,int,long);
void scenario_cancel(struct scenario *);
#endif
