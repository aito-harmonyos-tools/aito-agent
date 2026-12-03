/* V5: verified OEM SMS wake pulse only; never change GPIO direction/export. */
#ifndef HOST_TEST
extern int usleep(unsigned);
#endif
static int pin_value(unsigned pin){
#if defined(HOST_TEST) && !defined(PULSE_FIXTURE)
 (void)pin;return 0;
#else
 char p[80],b[4];snprintf(p,sizeof(p),"/sys/class/gpio/gpio%u/value",pin);int f=open(p,0);if(f<0)return -1;
 long n=read(f,b,sizeof(b));close(f);return n>0&&(b[0]=='0'||b[0]=='1')?b[0]-'0':-1;
#endif
}
static int mcu_awake(void){
#if defined(HOST_TEST) && !defined(PULSE_FIXTURE)
 const char *s=getenv("MCU_TEST_AWAKE");return !s||!strcmp(s,"1");
#else
 int in=pin_value(74),out=pin_value(24);logevent("mcu_wake_in",in);logevent("soc_wake_out",out);
 return in==0&&out==1;
#endif
}
static int sms_wake_pulse(void){
#if defined(HOST_TEST) && !defined(PULSE_FIXTURE)
 logevent("dry_mcu_pulse",1);const char *f=getenv("MCU_TEST_PULSE_FAIL");return f?52:0;
#else
 /* Exact source: magic2c4a4..2c4b8, vendor59->gpio38 in libql_peripheral. */
 if(pin_value(38)!=0||pin_value(74)!=1||pin_value(24)!=0)return 50;
 char direction[8];int d=open("/sys/class/gpio/gpio38/direction",0);if(d<0)return 50;
 long n=read(d,direction,sizeof(direction));close(d);if(n<3||direction[0]!='o'||direction[1]!='u'||direction[2]!='t')return 50;
 /* Pre-open all descriptors before asserting the pulse. Parent owns rollback. */
 int high=open("/sys/class/gpio/gpio38/value",1),low=open("/sys/class/gpio/gpio38/value",1),rollback=open("/sys/class/gpio/gpio38/value",1);
 if(high<0||low<0||rollback<0){if(high>=0)close(high);if(low>=0)close(low);if(rollback>=0)close(rollback);return 51;}
 int pid=fork();if(pid<0){close(high);close(low);close(rollback);return 51;}
 if(!pid){
  signal(15,(void (*)(int))0);signal(2,(void (*)(int))0);signal(14,(void (*)(int))0);alarm(1);
  int a=write(high,"1",1)==1;int b=write(low,"0",1)==1;_exit(a&&b?0:52);
 }
 close(high);close(low);int st=0,done=0;
 for(unsigned i=0;i<100;i++){int w=waitpid(pid,&st,1);if(w==pid){done=1;break;}if(w<0)break;usleep(10000);}
 if(!done){kill(pid,9);(void)waitpid(pid,&st,0);}
 /* Restore the initially-low line before any DBus or vehicle command. */
 int level=pin_value(38);int reset=0;if(level!=0)reset=write(rollback,"0",1)==1?0:53;close(rollback);
 level=pin_value(38);logevent("sms_wake_line_restored",level==0?1:0);
 logevent("sms_wake_pulse_result",done&&st==0&&!reset&&level==0?0:52);
 return done&&st==0&&!reset&&level==0?0:52;
#endif
}
