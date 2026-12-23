/* AArch64 VM-only PID1 smoke. No disk, USB, network or device passthrough. */
typedef unsigned long U;
static long call(long n,long a,long b,long c,long d,long e,long f)
{
    register long x0 asm("x0")=a,x1 asm("x1")=b,x2 asm("x2")=c,x3 asm("x3")=d;
    register long x4 asm("x4")=e,x5 asm("x5")=f,x8 asm("x8")=n;
    asm volatile("svc 0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory");
    return x0;
}
static long len(const char *s){long i=0;while(s[i]) i++;return i;}
static void print(const char *s){call(64,1,(long)s,len(s),0,0,0);}
__attribute__((noreturn)) static void shutdown(void)
{
    /* Linux reboot magic and POWER_OFF, only used in guest PID1. */
    call(142,0xfee1dead,0x28121969,0x4321fedc,0,0,0);
    for(;;) call(93,1,0,0,0,0,0);
}
static void require(int ok,const char *where){if(!ok){print("RODIN_CONTROL_VM_FAIL:");print(where);print("\n");shutdown();}}
static long open(const char *path,long flags){return call(56,-100,(long)path,flags,0,0,0);}
static long readf(const char *path,char *buf,long max){
    long fd=open(path,0);if(fd<0)return fd;
    long n=call(63,fd,(long)buf,max-1,0,0,0);
    call(57,fd,0,0,0,0,0);if(n>=0)buf[n]=0;return n;
}
static int writef(const char *path,const char *val){
    long fd=open(path,1);if(fd<0)return 0;
    long n=call(64,fd,(long)val,len(val),0,0,0);call(57,fd,0,0,0,0,0);return n==len(val);
}
static int exists(const char *path){long fd=open(path,0);if(fd<0)return 0;call(57,fd,0,0,0,0,0);return 1;}
static int starts(const char *s,const char *p){while(*p)if(*s++!=*p++)return 0;return 1;}
static int contains(const char *s,const char *p){for(;*s;s++)if(starts(s,p))return 1;return 0;}
static int mountfs(const char *type,const char *path){return call(40,(long)type,(long)path,(long)type,0,0,0)==0;}
static char buf[2048];
#define CG "/sys/fs/cgroup"
#define TEST CG "/rodin-micro"
#ifndef EXPECT_QUOTA
#define EXPECT_QUOTA 1
#endif
#ifndef EXPECT_PRESSURE
#define EXPECT_PRESSURE 1
#endif
#ifndef CHECK_MODULE
#define CHECK_MODULE 1
#endif
static void quota_test(void)
{
    require(exists(TEST "/cpu.max")==EXPECT_QUOTA,"cpu.max presence");
#if EXPECT_QUOTA
    require(writef(TEST "/cpu.max","20000 100000"),"cpu.max write");
    require(readf(TEST "/cpu.max",buf,sizeof(buf))>0 && starts(buf,"20000 100000"),"cpu.max read");
    require(writef(TEST "/cpu.max","max 100000"),"cpu.max clear");
    print("RODIN_CONTROL_VM_QUOTA_INTERFACE\n");
#endif
}
void _start(void)
{
    require(call(172,0,0,0,0,0,0)==1,"not PID1");
    require(mountfs("proc","/proc"),"proc mount");
    require(mountfs("sysfs","/sys"),"sys mount");
    require(mountfs("cgroup2",CG),"cgroup mount");
    require(readf(CG "/cgroup.controllers",buf,sizeof(buf))>0,"controllers");
    const char *ctrl[]={"cpu","cpuset","memory","pids","io"};
    for(int i=0;i<5;i++) require(contains(buf,ctrl[i]),ctrl[i]);
    require(writef(CG "/cgroup.subtree_control","+cpu +cpuset +memory +pids +io"),"subtree");
    require(call(34,-100,(long)TEST,0755,0,0,0)==0,"mkdir");
    require(writef(TEST "/cpu.weight","50"),"weight");
    require(readf(TEST "/cpu.weight",buf,sizeof(buf))>0&&starts(buf,"50"),"weight read");
    require(writef(TEST "/memory.max","67108864"),"mem");
    require(readf(TEST "/memory.max",buf,sizeof(buf))>0&&starts(buf,"67108864"),"mem read");
    require(writef(TEST "/pids.max","8"),"pids");
    require(readf(TEST "/pids.max",buf,sizeof(buf))>0&&starts(buf,"8"),"pids read");
    require(readf(CG "/cpuset.mems.effective",buf,sizeof(buf))>0,"mems");
    require(writef(TEST "/cpuset.mems",buf),"mems write");
    require(writef(TEST "/cpuset.cpus","0"),"cpus");
    require(readf(TEST "/cpuset.cpus.effective",buf,sizeof(buf))>0&&starts(buf,"0"),"cpuset read");
    require(exists(TEST "/io.max")&&exists(TEST "/io.stat"),"io files");
    quota_test();
    const char *pressure[]={TEST "/cpu.pressure",TEST "/memory.pressure",TEST "/io.pressure",TEST "/cgroup.pressure"};
    for(int i=0;i<4;i++)require(exists(pressure[i])==EXPECT_PRESSURE,"pressure");
    require(exists("/proc/pressure/cpu"),"global psi");
#if CHECK_MODULE
    long fd=open("/lib/libarc4.ko",0);require(fd>=0,"module open");
    require(call(273,fd,(long)"",0,0,0,0)==0,"module load");
    print("RODIN_CONTROL_VM_LIBARC4\n");
#endif
    print("RODIN_CONTROL_VM_PASS\n");shutdown();
}
