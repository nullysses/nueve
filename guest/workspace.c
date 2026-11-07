/* Guest-native process supervisor and private-rio rc namespace gate. */
#ifdef GERARD_WIRE_TEST
#include <string.h>
#else
#include <u.h>
#include <libc.h>
#include <draw.h>
#endif

int
workspaceseen(char *tokens, int count, char *token)
{
 int i;
 if(strlen(token)!=32 || strspn(token,"0123456789abcdef")!=32)return -2;
 for(i=0;i<count;i++)if(!memcmp(tokens+i*33,token,32) && tokens[i*33+32]==0)return i;
 return -1;
}

#ifndef GERARD_WIRE_TEST

enum { Maxcmd=384, Maxout=1024, Maxjobs=8 };
typedef struct Config Config;
struct Config {
 char identity[33], profile[16], cwd[193], base[512], wsys[128];
 int seconds, output, jobs, version, network, audio, plumbing, sources;
};
static Config cfg;
static int channel=-1, stopped, cancelled, alarmed, keepproviders;
static char *root, *sid;
void runwindows(int);

int
agentopen(char *name, int mode)
{
 char p[600];
 if(!root || !sid)return -1;
 snprint(p,sizeof p,"%s/%s/%s",root,sid,name);return open(p,mode);
}

static void
notice(void*, char *s)
{
 if(!strcmp(s,"alarm")){alarmed=1;noted(NCONT);}
 if(!strcmp(s,"cancel")){cancelled=1;noted(NCONT);}
 if(!strcmp(s,"workspace closed")){stopped=1;noted(NCONT);}
 noted(NDFLT);
}

static void
fail(char *what)
{
 sysfatal("Gerard workspace %s: %r",what);
}

static void
path(char *out, int size, char *name)
{
 snprint(out,size,"%s/%s",cfg.base,name);
}

static int
readfile(char *name, char *out, int size)
{
 int fd,n;
 fd=open(name,OREAD);
 if(fd<0)return -1;
 n=readn(fd,out,size-1);close(fd);
 if(n>=0)out[n]=0;
 return n;
}

static void
writefile(char *name, char *text)
{
 int fd,n;
 fd=create(name,OWRITE,0600);
 if(fd<0)fail("create private state");
 n=strlen(text);
 if(write(fd,text,n)!=n)fail("write private state");
 close(fd);
}

static void
copyfile(char *from, char *to, int perm)
{
 char data[8192];int in,out,n;
 in=open(from,OREAD);out=create(to,OWRITE,perm);
 if(in<0 || out<0)fail("copy launch asset");
 while((n=read(in,data,sizeof data))>0)if(write(out,data,n)!=n)fail("copy asset bytes");
 if(n<0)fail("read launch asset");
 close(in);close(out);
}

static void
readconfig(char *text, int publish)
{
 char *line,*next,*fields[9], file[600], devices[2048],services[2048];
 int n;
 devices[0]=services[0]=0;cfg.network=0;cfg.audio=0;cfg.plumbing=0;cfg.sources=0;
 next=strchr(text,'\n');if(next)*next++=0;
 n=tokenize(text,fields,nelem(fields));
 if(n!=7 || (strcmp(fields[0],"v1") && strcmp(fields[0],"v2")) || strlen(fields[1])!=32)sysfatal("invalid workspace config");
 cfg.version=!strcmp(fields[0],"v2")?2:1;
 strecpy(cfg.identity,cfg.identity+sizeof cfg.identity,fields[1]);
 strecpy(cfg.profile,cfg.profile+sizeof cfg.profile,fields[2]);
 strecpy(cfg.cwd,cfg.cwd+sizeof cfg.cwd,fields[3]);
 cfg.seconds=atoi(fields[4]);cfg.output=atoi(fields[5]);cfg.jobs=atoi(fields[6]);
 if((strcmp(cfg.profile,"bounded") && strcmp(cfg.profile,"full")) || cfg.cwd[0]!='/' ||
 cfg.seconds<1 || cfg.seconds>3600 || cfg.output<64 || cfg.output>Maxout || cfg.jobs<1 || cfg.jobs>Maxjobs)
  sysfatal("unsupported workspace configuration");
 snprint(cfg.base,sizeof cfg.base,"/tmp/gerard-workspace.%s",cfg.identity);
 for(line=next;line && *line;line=next){
  next=strchr(line,'\n');if(next)*next++=0;
  n=tokenize(line,fields,5);
  if(n==2 && !strcmp(fields[0],"plumbing") && !strcmp(fields[1],"on")){cfg.plumbing=1;continue;}
  if(n==2 && !strcmp(fields[0],"sources") && !strcmp(fields[1],"on")){cfg.sources=1;continue;}
  if(n==2 && !strcmp(fields[0],"audio") && !strcmp(fields[1],"on")){cfg.audio=1;continue;}
  if(n==2 && !strcmp(fields[0],"network") && !strcmp(fields[1],"on")){cfg.network=1;continue;}
  if(n==4 && !strcmp(fields[0],"service")){
   n=strlen(services);snprint(services+n,sizeof services-n,"%s:%s:%s\n",fields[1],fields[2],fields[3]);continue;
  }
  if(n!=2 || strncmp(fields[1],"/dev/",5))sysfatal("invalid device mapping");
  n=strlen(devices);
  snprint(devices+n,sizeof devices-n,"%s:%s\n",!strcmp(fields[0],"read")?"read":"write",fields[1]);
 }
 if(publish && access(cfg.base,AEXIST)==0){path(file,sizeof file,"devices");writefile(file,devices);path(file,sizeof file,"services");writefile(file,services);}
}

static void
closeextras(int keep)
{
 Dir *d;int fd,n,i,x;
 fd=open("/fd",OREAD);
 if(fd<0)fd=open("#d",OREAD);
 if(fd<0)fail("enumerate inherited descriptors");
 n=dirreadall(fd,&d);close(fd);
 if(n<0)fail("read descriptor table");
 for(i=0;i<n;i++){
  x=atoi(d[i].name);
  if(x>2 && x!=keep)close(x);
 }
 free(d);
}

/* Native webfs uses this selected namespace, not an outer authenticated mount.
 * Its launcher shares our namespace so its mount is visible to the caller;
 * lib9p gives the serving process a private namespace and exits on last close. */
static void
startwebfs(void)
{
 int pid,fd,n;Waitmsg *w;char probe[32];
 if(access("/bin/webfs",AEXIST)<0)sysfatal("networking requires installed /bin/webfs for /mnt/web");
 pid=rfork(RFPROC|RFFDG|RFENVG); /* intentionally share this selected namespace */
 if(pid<0)fail("fork native webfs");
 if(pid==0){
  closeextras(-1);
  /* A persistent server must not hold the command's capture pipes open. */
  close(0);close(1);close(2);
  fd=open("/dev/null",ORDWR);
  if(fd!=0 || dup(fd,1)<0 || dup(fd,2)<0)exits("webfs standard descriptors");
  execl("/bin/webfs","webfs","-m","/mnt/web",nil);
  exits("exec native webfs");
 }
 alarm(3000);
 for(;;){
  w=wait();if(w==nil)break;
  if(w->pid==pid)break;
  free(w);
 }
 alarm(0);
 if(w==nil){postnote(PNPROC,pid,"kill");sysfatal("native webfs startup interrupted/timed out; not retried");}
 if(w->msg[0])sysfatal("native webfs startup failed: %s",w->msg);
 free(w);
 if(access("/mnt/web/clone",AEXIST)<0)sysfatal("native webfs did not mount /mnt/web; not retried");
 alarm(1000);fd=open("/mnt/web/clone",ORDWR);
 if(fd<0)fail("native webfs clone");
 n=read(fd,probe,sizeof probe);close(fd);alarm(0);
 if(n<=0)sysfatal("native webfs clone is unavailable");
}

/* All provider descriptors are opened before the clean namespace is selected.
 * Each export is cropped; no ancestor contains a hidden full-guest root. */
static void
bounded(char *window)
{
 char file[600], buf[8192], *line,*next,*words[3], *targets[32], service[128], target[256];
 int fds[32], n, count, i, drivers, ws;
 char *user,*arch;
 if(!strcmp(cfg.profile,"full")){
  if(chdir(cfg.cwd)<0)fail("guest working directory");
  return;
 }
 path(file,sizeof file,"mounts");
 if(readfile(file,buf,sizeof buf)<=0)fail("namespace mount configuration");
 count=0;
 for(line=buf;line && *line;line=next){
  next=strchr(line,'\n');if(next)*next++=0;
  if(tokenize(line,words,3)!=2 || count==nelem(fds))sysfatal("invalid namespace mount record");
  targets[count]=strdup(words[0]);fds[count]=open(words[1],ORDWR|OCEXEC);
  if(fds[count]<0)fail("open selected namespace provider");
  count++;
 }
 drivers=open("#c/drivers",OWRITE|OCEXEC);
 ws=open(cfg.wsys,ORDWR|OCEXEC);
 if(drivers<0 || ws<0 || count<2 || strcmp(targets[0],"/"))fail("namespace prerequisites");
 user=getuser();arch=getenv("objtype");
 if(rfork(RFCNAMEG|RFCENVG|RFREND)<0)fail("clean namespace");
 for(i=0;i<count;i++){
  if(mount(fds[i],-1,targets[i],MREPL|MCREATE,"")<0)fail("mount selected tree");
  close(fds[i]);free(targets[i]);
 }
 /* TLS fd commands must run in this process, not through an exportfs proxy. */
 if(cfg.network){
  if(bind("#a","/net",MBEFORE)<0)fail("native guest TLS device");
  if(access("/net.alt",AEXIST)==0 && bind("#a","/net.alt",MBEFORE)<0)fail("alternate guest TLS device");
 }
 if(bind("#e","/env",MREPL|MCREATE)<0 || bind("#d","/fd",MREPL)<0)fail("private env/fd");
 if(bind("#s","/mnt/bootstrap",MREPL)<0)fail("temporary service lookup");
 snprint(service,sizeof service,"/mnt/bootstrap/%s",strrchr(cfg.wsys,'/')+1);
 snprint(target,sizeof target,"/srv/%s",strrchr(cfg.wsys,'/')+1);
 n=create(target,OWRITE,0600);if(n<0)fail("inner service placeholder");close(n);
 if(bind(service,target,MREPL)<0)fail("pin inner rio service");
 if(unmount(nil,"/mnt/bootstrap")<0)fail("hide global services");
 /* Read/write null plus read-only configured system/device endpoints. */
 n=create("/dev/null",OWRITE,0600);if(n<0)fail("null placeholder");close(n);
 if(bind("#c/null","/dev/null",MREPL)<0)fail("null device");
 if(bind("#i","/dev",MBEFORE)<0)fail("selected shared draw device");
 if(bind("/mnt/devread","/dev",MBEFORE)<0 || bind("/mnt/devwrite","/dev",MBEFORE)<0)fail("device projections");
 /* libthread uses /proc/PID/note to stop its other native processes on exit.
  * Use the kernel process device directly: proxying ctl/note files would alter
  * caller identity and process-control semantics. Access is guest-identity-wide. */
 if(bind("#p","/proc",MREPL)<0)fail("native guest process device");
 /* Mask new raw-device attaches; the selected /proc binding remains usable. */
 if(write(drivers,"chdev & |deM",12)!=12)fail("one-way device restrictions");
 close(drivers);
 if(putenv("wsys",cfg.wsys)<0 || putenv("home",cfg.cwd)<0 || putenv("path","/bin")<0 ||
 putenv("user",user)<0 || putenv("objtype",arch?arch:"amd64")<0 || putenv("cputype",arch?arch:"amd64")<0)
  fail("selected environment variables");free(arch);
 if(chdir(cfg.cwd)<0)fail("bounded working directory");
 /* Background webfs must inherit only the selected service namespace, not
  * a per-window rio attachment. Rio keeps windows until their last fid closes;
  * starting webfs after this mount pins a dead program's window indefinitely. */
 if(cfg.network)startwebfs();
 if(mount(ws,-1,"/mnt/wsys",MREPL,window)<0)fail("inner window namespace");
 close(ws);
 if(bind("/mnt/wsys","/dev",MBEFORE)<0)fail("inner window devices");
}

static void
loadprivate(void)
{
 char *base,file[600],buf[4096];
 base=getenv("GERARD_BASE");if(base==nil)sysfatal("workspace launch configuration missing");
 snprint(file,sizeof file,"%s/config",base);free(base);
 if(readfile(file,buf,sizeof buf)<=0)fail("private config");
 readconfig(buf,0);
 path(file,sizeof file,"wsys");if(readfile(file,cfg.wsys,sizeof cfg.wsys)<=0)fail("inner service identity");
 cfg.wsys[strcspn(cfg.wsys,"\n")]=0;
}

static void
gate(int argc, char **argv)
{
 char *initial,*base,lock[600],realrc[600],window[32];int fd,n;
 base=getenv("GERARD_BASE");initial=getenv("GERARD_INIT");
 if(base==nil)sysfatal("missing private rio gate configuration");
 snprint(realrc,sizeof realrc,"%s/realrc",base);
 if(argc==3 && !strcmp(argv[1],"-c") && initial && !strcmp(argv[2],initial)){
  snprint(lock,sizeof lock,"%s/initialized",base);
  fd=create(lock,OREAD,DMDIR|0700);
  if(fd>=0){close(fd);exec(realrc,argv);fail("initial interpreter");}
 }
 free(base);free(initial);loadprivate();
 if(readfile("/dev/winid",window,sizeof window)<=0)strcpy(window,"none");
 else{char *f[2];n=tokenize(window,f,2);if(n==1)memmove(window,f[0],strlen(f[0])+1);else strcpy(window,"none");}
 bounded(window);closeextras(-1);
 exec(!strcmp(cfg.profile,"full")?realrc:"/bin/rc",argv);fail("selected interpreter");
}

static int
ack(char *token, char *kind, char *detail)
{
 char packet[12288];int n;
 n=snprint(packet,sizeof packet,"v1 %s %s %s",token,kind,detail);
 return pwrite(channel,packet,n,0)==n ? 0 : -1;
}

static char*
hex(char *bytes, int n)
{
 static char digits[]="0123456789abcdef";
 char *s;int i;
 if(!n)return strdup("-");
 s=malloc(n*2+1);if(s==nil)sysfatal("hex memory");
 for(i=0;i<n;i++){s[2*i]=digits[((uchar*)bytes)[i]>>4];s[2*i+1]=digits[((uchar*)bytes)[i]&15];}
 s[n*2]=0;return s;
}

static int
collector(int source, char *destination)
{
 char buf[4096],flag[600];int pid,out,n,total,cut;
 pid=rfork(RFPROC|RFFDG);
 if(pid!=0)return pid;
 if(channel>=0)close(channel);
 out=create(destination,OWRITE,0600);if(out<0)exits("capture create");
 total=cut=0;
 while((n=read(source,buf,sizeof buf))>0){
  if(total+n>cfg.output){n=cfg.output-total;cut=1;}
  if(n>0 && write(out,buf,n)!=n)exits("capture write");
  total+=n;
 }
 close(source);close(out);
 if(cut){snprint(flag,sizeof flag,"%s.cut",destination);writefile(flag,"truncated");}
 exits(nil);return -1;
}

static void
reopenconsole(void)
{
 close(0);close(1);close(2);
 if(open("/dev/cons",OREAD)!=0 || open("/dev/cons",OWRITE)!=1 || open("/dev/cons",OWRITE)!=2)fail("workspace console");
}

/* Kill only members of this owned command's note group, using kernel ctl so
 * an application cannot turn timeout into an unbounded ignored user note. */
static int
groupmembers(int group, int terminate)
{
 Dir *d;char file[128],buf[64];int fd,n,i,pid,count;
 fd=open("/proc",OREAD);if(fd<0)return -1;
 n=dirreadall(fd,&d);close(fd);if(n<0)return -1;
 count=0;
 for(i=0;i<n;i++){
  pid=atoi(d[i].name);if(pid<=0)continue;
  snprint(file,sizeof file,"/proc/%d/noteid",pid);
  if(readfile(file,buf,sizeof buf)<=0 || atoi(buf)!=group)continue;
  count++;
  if(terminate){
   snprint(file,sizeof file,"/proc/%d/ctl",pid);fd=open(file,OWRITE);
   if(fd>=0){write(fd,"kill",4);close(fd);}
  }
 }
 free(d);return count;
}

static int
ownedworker(int pid, char *token)
{
 char file[128],buf[128],expected[80],*mark;
 snprint(file,sizeof file,"/proc/%d/args",pid);
 snprint(expected,sizeof expected,"[gerard-job %s]",token);
 if(readfile(file,buf,sizeof buf)<=0)return 0;
 mark=strchr(buf,'[');
 return mark && !strcmp(mark,expected);
}

static void
worker(char *token, char *command, char *cwd, int seconds, int graphical, int launched)
{
 int out[2],err[2],ready[2],pid,oc,ec,fd,n,cut,finished,windowid,cleanup;
 char *rf[3];
 char stdout[600],stderr[600],flag[620],buf[Maxout+1],detail[10000],state[16],window[32],error[256],realrc[600];
 char *a,*b,*c;Waitmsg *w;
 vlong until,cleanupend;
 notify(notice);cancelled=alarmed=0;
 snprint(flag,sizeof flag,"/proc/%d/args",getpid());fd=open(flag,OWRITE);
 if(fd>=0){fprint(fd,"gerard-job %s",token);close(fd);}
 until=nsec()+(vlong)seconds*1000000000LL;
 snprint(stdout,sizeof stdout,"%s/%s.stdout",cfg.base,token);
 snprint(stderr,sizeof stderr,"%s/%s.stderr",cfg.base,token);
 writefile(stdout,"");writefile(stderr,"");
 if(pipe(out)<0 || pipe(err)<0 || pipe(ready)<0)exits("job pipe failed");
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFENVG|RFNOTEG|RFREND);
 if(pid==0){
  close(ready[0]);
  /* Reopen readiness with close-on-exec; EOF proves interpreter exec. */
  snprint(flag,sizeof flag,"/fd/%d",ready[1]);fd=open(flag,OWRITE|OCEXEC);close(ready[1]);
  if(fd<0)exits("readiness descriptor");
  close(channel);channel=-1;
  if(graphical){
   snprint(flag,sizeof flag,"-pid %d -scroll -dx 650 -dy 420",getpid());
   if(newwindow(flag)<0){fprint(fd,"new window: %r");exits("window");}
   reopenconsole();
  }else{
   close(out[0]);close(err[0]);dup(out[1],1);dup(err[1],2);
   close(0);open("/dev/null",OREAD);
  }
  if(!graphical || readfile("/dev/winid",window,sizeof window)<=0)strcpy(window,"none");
  else{char *f[2];if(tokenize(window,f,2)==1)memmove(window,f[0],strlen(f[0])+1);else strcpy(window,"none");}
  bounded(window);
  if(chdir(cwd)<0){fprint(fd,"guest cwd: %r");exits("cwd");}
  path(realrc,sizeof realrc,"realrc");
  closeextras(fd);
  fprint(fd,"ready %s\n",window);
  execl(!strcmp(cfg.profile,"full")?realrc:"/bin/rc","rc","-c",command,nil);
  fprint(fd,"interpreter exec: %r");exits("exec");
 }
 close(ready[1]);close(out[1]);close(err[1]);
 if(pid<0){ack(token,"error","666f726b206661696c6564");exits("fork failed");}
 if(graphical){close(out[0]);close(err[0]);oc=ec=-1;}
 else{oc=collector(out[0],stdout);close(out[0]);ec=collector(err[0],stderr);close(err[0]);}
 alarm(4000);n=readn(ready[0],error,sizeof error-1);alarm(0);close(ready[0]);
 error[n>0?n:0]=0;windowid=0;
 if(n>0 && tokenize(error,rf,3)==2 && !strcmp(rf[0],"ready")){
  windowid=atoi(rf[1]);snprint(detail,sizeof detail,"%s %d %d",token,pid,windowid);
  if(ack(token,"launched",detail)<0)cancelled=1;
 }else{groupmembers(pid,1);a=hex("interpreter did not confirm exec; outcome unknown",strlen("interpreter did not confirm exec; outcome unknown"));ack(token,"error",a);free(a);}
 write(launched,cancelled?"0":"1",1);close(launched);
 alarmed=0;alarm(seconds*1000);strcpy(state,"exited");finished=0;cleanupend=0;
 if(cancelled){strcpy(state,"cancelled");groupmembers(pid,1);alarm(250);cleanupend=nsec()+3000000000LL;}
 while(!finished){
  w=wait();
  if(w){
   if(w->pid==pid){strecpy(error,error+sizeof error,w->msg);finished=1;}
   if(w->pid==oc)oc=-1;if(w->pid==ec)ec=-1;
   free(w);
  }else if(cancelled || alarmed){
   strcpy(state,cancelled?"cancelled":"timedout");groupmembers(pid,1);
   if(!cleanupend)cleanupend=nsec()+3000000000LL;
   if(nsec()>=cleanupend){strcpy(state,"unknown");strcpy(error,"command cleanup could not be confirmed");break;}
   alarm(250);
  }else{strcpy(state,"unknown");strcpy(error,"wait failed; process outcome unknown");break;}
 }
 alarm(0);
 cleanupend=0;
 while(groupmembers(pid,0)>0){
  if(cancelled || nsec()>=until){
   strcpy(state,cancelled?"cancelled":"timedout");groupmembers(pid,1);
   if(!cleanupend)cleanupend=nsec()+3000000000LL;
   if(nsec()>=cleanupend){strcpy(state,"unknown");strcpy(error,"owned process group cleanup not confirmed");break;}
  }
  sleep(50);
 }
 if(groupmembers(pid,0)<0){strcpy(state,"unknown");strcpy(error,"process group inspection unavailable");}
 /* Captures drain bounded files; never put raw unbounded pipe output in a frame. */
 alarmed=0;alarm(3000);cleanup=1;
 while(oc>0 || ec>0){
  w=wait();if(!w){cleanup=0;break;}
  if(w->pid==oc)oc=-1;if(w->pid==ec)ec=-1;free(w);
 }
 alarm(0);
 if(!cleanup){
  if(oc>0){snprint(flag,sizeof flag,"/proc/%d/ctl",oc);fd=open(flag,OWRITE);if(fd>=0){write(fd,"kill",4);close(fd);}}
  if(ec>0){snprint(flag,sizeof flag,"/proc/%d/ctl",ec);fd=open(flag,OWRITE);if(fd>=0){write(fd,"kill",4);close(fd);}}
  strcpy(state,"unknown");strecpy(error,error+sizeof error,"capture cleanup not confirmed; detached descendants may remain");
 }
 cut=0;snprint(flag,sizeof flag,"%s.cut",stdout);cut|=access(flag,AEXIST)==0;
 snprint(flag,sizeof flag,"%s.cut",stderr);cut|=access(flag,AEXIST)==0;
 n=readfile(stdout,buf,sizeof buf);a=hex(buf,n<0?0:n);
 n=readfile(stderr,buf,sizeof buf);b=hex(buf,n<0?0:n);
 c=hex(error,strlen(error));
 snprint(detail,sizeof detail,"%s %d %s %s %s %d",state,pid,c,a,b,cut);
 ack(token,"done",detail);free(a);free(b);free(c);exits(nil);
}

static void
unpostproviders(void)
{
 static char *owned[]={"root","bin","rc","lib","man","include","syslib","gamelib","sources","amd64","386","amd64lib","386lib","plumb","work","devread","devwrite",
  "service1","service2","service3","service4","service5","service6","service7","service8","net","netalt"};
 char p[256];int i;
 for(i=0;i<nelem(owned);i++){
  snprint(p,sizeof p,"/srv/gerard.%s.%s",cfg.identity,owned[i]);remove(p);
 }
}

static void
initcleanup(void)
{
 if(!keepproviders)unpostproviders();
}

static void
executor(void)
{
 char header[129],*f[9],cmd[Maxcmd+1],cwd[193],detail[256],tokens[16][33];
 int workers[16],n,i,slot,seconds,clen,dlen,pid,watch,parent,launch[2];
 char launchmark;
 memset(workers,0,sizeof workers);memset(tokens,0,sizeof tokens);parent=getpid();
 watch=rfork(RFPROC|RFFDG|RFNOWAIT);
 if(watch==0){
  char p[256];
  close(channel);
  while(access(cfg.wsys,AEXIST)==0){
   snprint(p,sizeof p,"/proc/%d/status",parent);
   if(access(p,AEXIST)<0)parent=0;
   sleep(500);
  }
  if(parent>0)postnote(PNPROC,parent,"workspace closed");
  unpostproviders();
  exits(nil);
 }
 while(!stopped){
  seek(channel,0,0);
  if(readn(channel,header,128)!=128)break;
  header[128]=0;n=tokenize(header,f,nelem(f));
  if(n<3 || strcmp(f[0],"v1") || strlen(f[1])!=32)break;
  if(!strcmp(f[2],"cancel") && n==4){
   for(i=0;i<nelem(workers);i++)if(workers[i]>0 && !strcmp(tokens[i],f[3]))break;
   if(i==nelem(workers) || !ownedworker(workers[i],tokens[i]) || postnote(PNPROC,workers[i],"cancel")<0){ack(f[1],"error","6a6f62206e6f742072756e6e696e67");continue;}
   ack(f[1],"cancel_requested",f[3]);continue;
  }
  if(n!=7 || strcmp(f[2],"run"))break;
  /* A delivered action is never executed twice, even if a peer repeats offset zero. */
  if(workspaceseen(&tokens[0][0],nelem(workers),f[1])!=-1)break;
  seconds=atoi(f[4]);clen=atoi(f[5]);dlen=atoi(f[6]);
  if(seconds<1 || seconds>cfg.seconds || clen<1 || clen>Maxcmd || dlen<1 || dlen>=sizeof cwd)break;
  if(strcmp(f[3],"capture") && strcmp(f[3],"window"))break;
  if(readn(channel,cmd,clen)!=clen || readn(channel,cwd,dlen)!=dlen)break;
  cmd[clen]=0;cwd[dlen]=0;
  if(memchr(cmd,0,clen) || memchr(cwd,0,dlen))break;
  for(slot=0;slot<nelem(workers);slot++){
   snprint(detail,sizeof detail,"/proc/%d/status",workers[slot]);
   if(workers[slot]==0 || access(detail,AEXIST)<0)break;
  }
  if(slot==nelem(workers)){ack(f[1],"error","6775657374206a6f62206361706163697479");continue;}
  if(pipe(launch)<0){ack(f[1],"error","6c61756e63682070697065206661696c6564");break;}
  pid=rfork(RFPROC|RFFDG|RFNAMEG|RFENVG|RFNOTEG|RFNOWAIT);
  if(pid==0){close(launch[0]);worker(f[1],cmd,cwd,seconds,!strcmp(f[3],"window"),launch[1]);}
  close(launch[1]);
  if(pid<0){ack(f[1],"error","6a6f6220666f726b206661696c6564");continue;}
  workers[slot]=pid;strecpy(tokens[slot],tokens[slot]+33,f[1]);
  /* Do not read another packet until the launch acknowledgment was delivered. */
  alarmed=0;alarm(4500);n=readn(launch[0],&launchmark,1);alarm(0);close(launch[0]);
  if(n!=1 || launchmark!='1')break;
 }
 for(i=0;i<nelem(workers);i++)if(workers[i]>0 && ownedworker(workers[i],tokens[i]))postnote(PNPROC,workers[i],"cancel");
 /* The owner watcher remains until the human closes this exact rio. */
 USED(watch);
 close(channel);exits("workspace disconnected");
}

static void
initialize(char *agentroot, char *session)
{
 char *wsys,*outer,configfile[600],readyfile[600],text[4096],setup[600],realrc[600],node[600],detail[256];
 int pid,fd,container;Waitmsg *w;
 root=agentroot;sid=session;
 path(configfile,sizeof configfile,"config");
 /* cfg.base is not initialized in this new exec yet. */
 outer=getenv("GERARD_BASE");if(!outer)sysfatal("missing workspace base");
 snprint(configfile,sizeof configfile,"%s/startup.err",outer);
 fd=create(configfile,OWRITE,0600);if(fd>=0){dup(fd,2);close(fd);}
 snprint(configfile,sizeof configfile,"%s/config",outer);free(outer);
 if(readfile(configfile,text,sizeof text)<=0)fail("configuration");readconfig(text,0);atexit(initcleanup);
 wsys=getenv("wsys");outer=getenv("GERARD_OUTERWSYS");
 if(!wsys || !outer || !strcmp(wsys,outer) || strncmp(wsys,"/srv/rio.",9))sysfatal("nested rio identity not established");
 strecpy(cfg.wsys,cfg.wsys+sizeof cfg.wsys,wsys);free(wsys);free(outer);
 path(configfile,sizeof configfile,"wsys");writefile(configfile,cfg.wsys);
 snprint(node,sizeof node,"%s/%s/workspace",root,sid);channel=open(node,ORDWR|OCEXEC);
 if(channel<0)fail("executor registration");
 path(setup,sizeof setup,"setup.rc");path(realrc,sizeof realrc,"realrc");
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFENVG);
 if(pid==0){close(channel);execl(realrc,"rc",setup,nil);fail("namespace setup script");}
 do{w=wait();}while(w && w->pid!=pid);
 if(!w || w->msg[0])sysfatal("namespace setup failed: %s",w?w->msg:"no wait status");free(w);
 /* Validate the selected profile and actual interpreter before advertising it. */
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFENVG);
 if(pid==0){
  close(channel);bounded("none");
  if(!strcmp(cfg.profile,"bounded"))strcpy(node,"/tmp/.gerard-namespace-preflight");
  else path(node,sizeof node,"preflight");
  fd=create(node,OWRITE,0600);if(fd<0 || write(fd,"checked",7)!=7)fail("namespace scratch write");
  close(fd);if(remove(node)<0)fail("namespace scratch cleanup");
  fd=open("/dev/null",OWRITE);if(fd<0)fail("preflight output");dup(fd,1);close(fd);
  closeextras(-1);
  execl(!strcmp(cfg.profile,"full")?realrc:"/bin/rc","rc","-c","whatis rc",nil);
  fail("profile interpreter preflight");
 }
 do{w=wait();}while(w && w->pid!=pid);
 if(!w || w->msg[0])sysfatal("selected namespace preflight failed: %s",w?w->msg:"no wait status");free(w);
 path(node,sizeof node,"container");container=readfile(node,text,sizeof text)>0?atoi(text):0;
 if(cfg.version>=2)snprint(detail,sizeof detail,"%s %d %s %d",cfg.profile,atoi(strrchr(cfg.wsys,'.')+1),cfg.wsys,container);
 else snprint(detail,sizeof detail,"%s %d %s",cfg.profile,atoi(strrchr(cfg.wsys,'.')+1),cfg.wsys);if(ack(cfg.identity,"ready",detail)<0)exits("workspace readiness rejected");
 path(readyfile,sizeof readyfile,"ready");writefile(readyfile,cfg.wsys);
 /* The frontend creates its input and response windows in this service.
  * The human can create additional shells through rio's normal New menu. */
 keepproviders=1;executor();
}

static void
start(char *agentroot, char *session)
{
 char cwd[512],binary[600],file[600],text[4096],saved[4096],configfile[600],init[1800],*wsys,*realinterpreter,ready[128];
 int fd,pid,i,outer;
 char audiosource[600];
 static char *audiofiles[]={"audio","audioctl","audiostat","volume"};
 if(getwd(cwd,sizeof cwd)==nil)fail("build directory");
 snprint(configfile,sizeof configfile,"%s/%s/workspace-config",agentroot,session);
 if(readfile(configfile,text,sizeof text)<=0)fail("host workspace configuration");
 /* Preserve the literal configuration for init and gates. */
 strecpy(saved,saved+sizeof saved,text);readconfig(text,0);
 fd=create(cfg.base,OREAD,DMDIR|0700);if(fd<0)fail("private workspace directory");close(fd);
 path(file,sizeof file,"config");writefile(file,saved);readconfig(saved,1);
 snprint(binary,sizeof binary,"%s/workspace",cwd);path(file,sizeof file,"gate");copyfile(binary,file,0500);
 path(file,sizeof file,"realrc");realinterpreter=getenv("GERARD_REALRC");
 copyfile(realinterpreter?realinterpreter:"/bin/rc",file,0500);free(realinterpreter);
 putenv("GERARD_REALRC",file);
 snprint(binary,sizeof binary,"%s/workspace-setup.rc",cwd);path(file,sizeof file,"setup.rc");copyfile(binary,file,0400);
 putenv("GERARD_BASE",cfg.base);putenv("gerard_base",cfg.base);putenv("gerard_profile",cfg.profile);
 putenv("gerard_identity",cfg.identity);putenv("gerard_cwd",cfg.cwd);
 putenv("gerard_network",cfg.network?"on":"off");
 putenv("gerard_audio",cfg.audio?"on":"off");
 putenv("gerard_plumbing",cfg.plumbing?"on":"off");
 putenv("gerard_sources",cfg.sources?"on":"off");
 if(cfg.audio && !strcmp(cfg.profile,"bounded")){
  strcpy(audiosource,"/dev");
  if(access("/dev/audio",AEXIST)<0){
   path(audiosource,sizeof audiosource,"audio-source");
   fd=create(audiosource,OREAD,DMDIR|0700);if(fd<0)fail("audio staging directory");close(fd);
   if(bind("#A",audiosource,MREPL)<0)sysfatal("Gerard audio unavailable: no configured /dev/audio and cannot attach #A: %r");
  }
  for(i=0;i<nelem(audiofiles);i++){
   snprint(file,sizeof file,"%s/%s",audiosource,audiofiles[i]);
   if(access(file,AEXIST)<0)sysfatal("Gerard audio unavailable: %s is missing in the selected guest audio source",file);
  }
  putenv("gerard_audio_source",audiosource);
 }
 wsys=getenv("wsys");if(!wsys)sysfatal("no invoking rio service");putenv("GERARD_OUTERWSYS",wsys);free(wsys);
 snprint(init,sizeof init,"exec %s/gate init %s %s",cfg.base,agentroot,session);putenv("GERARD_INIT",init);
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFENVG|RFNOTEG|RFNOWAIT);
 if(pid==0){
  /* Like any native graphical program, rio takes the invoking window.
   * The shell launcher uses window -m when a fresh container is wanted. */
  if(readfile("/dev/winid",ready,sizeof ready)<=0)fail("container window identity");
  path(file,sizeof file,"container");writefile(file,ready);reopenconsole();
  path(file,sizeof file,"gate");if(bind(file,"/bin/rc",MREPL)<0)fail("private rio rc gate");
  closeextras(-1);execl("/bin/rio","rio","-i",init,nil);fail("nested rio");
 }
 if(pid<0)fail("rio process");
 path(file,sizeof file,"ready");
 for(i=0;i<280;i++){
  if(readfile(file,ready,sizeof ready)>0){
   char id[32],label[100],*parentservice;
   path(configfile,sizeof configfile,"container");
   if(readfile(configfile,id,sizeof id)>0){
    parentservice=getenv("GERARD_OUTERWSYS");outer=open(parentservice,ORDWR);free(parentservice);
    snprint(text,sizeof text,"%d",atoi(id));
    if(outer>=0 && mount(outer,-1,"/mnt/wsys",MREPL,text)>=0){
     fd=open("/mnt/wsys/label",OWRITE);
     snprint(label,sizeof label,"Gerard workspace (%s) %.8s",cfg.profile,cfg.identity);
     if(fd>=0){write(fd,label,strlen(label));close(fd);}
    }
    if(outer>=0)close(outer);
   }
   print("%s\n",ready);exits(nil);
  }
  sleep(100);
 }
 postnote(PNGROUP,pid,"kill");
 path(file,sizeof file,"startup.err");
 if(readfile(file,text,sizeof text)>0)fprint(2,"%s",text);
 sysfatal("nested workspace did not become ready; not recreated");
}

void
main(int argc, char **argv)
{
 char *name;
 notify(notice);
 name=strrchr(argv[0],'/');name=name?name+1:argv[0];
 /* #! preserves the script's argv[0], e.g. window, rather than spelling rc.
  * Only our explicit executable roles bypass the interpreter gate. */
 if(strcmp(name,"workspace") && strcmp(name,"gate"))gate(argc,argv);
 if(argc==3 && !strcmp(argv[1],"windows")){
  channel=atoi(argv[2]);loadprivate();bounded("none");closeextras(channel);runwindows(channel);
 }
 if(argc==4 && !strcmp(argv[1],"start"))start(argv[2],argv[3]);
 if(argc==4 && !strcmp(argv[1],"init"))initialize(argv[2],argv[3]);
 sysfatal("usage: workspace start|init agent-root conversation");
}

#endif
