/* Optional fixed-path lifecycle. Never execute SMS text as shell input. */
#ifndef HOST_TEST
extern int execv(const char *,char *const []);
static int persistent_action(const char *action){
 int fd=open(".persistent",O_RDONLY|O_NOFOLLOW);
 if(fd<0)return 0;
 char marker[64];long n=read(fd,marker,sizeof(marker)-1);close(fd);
 if(n<=0||n>=(long)sizeof(marker))return -1;marker[n]=0;
 if(strcmp(marker,"/oemdata/aito-autostart\n"))return -1;
 int pid=fork();if(pid<0)return -1;
 if(!pid){
  alarm(15);
  char *args[]={"/bin/sh","/oemdata/aito-autostart/lifecycle.sh",(char *)action,0};
  execv(args[0],args);_exit(127);
 }
 int status=0;return waitpid(pid,&status,0)==pid&&status==0?0:-1;
}
#else
static int persistent_action(const char *action){(void)action;return 0;}
#endif
