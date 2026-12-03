#ifndef AITO_PLATFORM_H
#define AITO_PLATFORM_H
#include <stddef.h>
#include <stdint.h>
#ifdef HOST_TEST
#include <unistd.h>
#include <fcntl.h>
#include <sys/file.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <time.h>
#include <dlfcn.h>
#else
extern int open(const char *,int,...),close(int),fcntl(int,int,...),flock(int,int);
extern int chdir(const char *),unlink(const char *),rmdir(const char *),pipe(int *);
extern long read(int,void *,size_t),write(int,const void *,size_t),readlink(const char *,char *,size_t),lseek(int,long,int);
extern int fork(void),waitpid(int,int*,int),kill(int,int),usleep(unsigned);
extern int fsync(int),snprintf(char *,size_t,const char *,...),strcmp(const char *,const char *);
extern void *memcpy(void *,const void *,size_t),*memset(void *,int,size_t);
extern size_t strlen(const char *);
extern unsigned sleep(unsigned),alarm(unsigned);
extern void (*signal(int,void (*)(int)))(int);
extern void _exit(int) __attribute__((noreturn));
extern void *dlopen(const char *,int),*dlsym(void *,const char *);
struct timespec {long tv_sec,tv_nsec;};
extern int clock_gettime(int,struct timespec *);
#define O_RDONLY 0
#define O_WRONLY 1
#define O_CREAT 64
#define O_EXCL 128
#define O_APPEND 1024
#define O_NONBLOCK 2048
#define O_NOFOLLOW 131072
#define F_GETFL 3
#define F_SETFL 4
#define LOCK_EX 2
#define LOCK_NB 4
#define SEEK_END 2
#define SIGINT 2
#define SIGTERM 15
#define SIGALRM 14
#define SIGHUP 1
#define SIGPIPE 13
#define SIG_IGN ((void (*)(int))1)
#endif
#endif
