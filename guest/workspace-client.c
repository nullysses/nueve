/* Initial native window placement, shared by the guest and portable tests. */
int
workspacebounds(int width, int height, int *rects)
{
 int bottom;
 if(width<348 || height<240 || width>32768 || height>32768)return -1;
 bottom=height/3;
 if(bottom<96)bottom=96;
 rects[0]=8;rects[1]=height-bottom;rects[2]=width/3-8;rects[3]=height-8;
 rects[4]=8;rects[5]=8;rects[6]=width/3-8;rects[7]=height-bottom-8;
 return 0;
}

#ifndef GERARD_LAYOUT_TEST
#include <u.h>
#include <libc.h>
#include <draw.h>
#include "workspace.h"
extern int agentopen(char*, int);
extern char *root;
extern char id[];
extern int control(char*);

int
startworkspace(void)
{
 char cwd[512], program[600], result[256], configtext[512], *fields[8], *oldbase, *realrc;
 int config,p[2],pid,n,off;
 config=agentopen("workspace-config",OREAD);
 if(config<0) return 0; /* disabled or older host: preserve ordinary Gerard */
 n=read(config,configtext,sizeof configtext-1);close(config);
 if(n<0){fprint(2,"Gerard workspace configuration read failed: %r\n");return -1;}
 if(n==0)return 0;configtext[n]=0;
 if(tokenize(configtext,fields,8)<2 || strlen(fields[1])!=32)return -1;
 oldbase=getenv("GERARD_BASE");realrc=getenv("GERARD_REALRC");
 if(realrc==nil && oldbase!=nil){
  snprint(program,sizeof program,"%s/realrc",oldbase);
  if(access(program,AREAD)==0)putenv("GERARD_REALRC",program);
 }
 free(oldbase);free(realrc);
 snprint(program,sizeof program,"/tmp/gerard-workspace.%s",fields[1]);
 putenv("GERARD_BASE",program);
 if(getwd(cwd,sizeof cwd)==nil || pipe(p)<0){fprint(2,"Gerard workspace: %r\n");return -1;}
 snprint(program,sizeof program,"%s/workspace",cwd);
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFENVG|RFNOTEG|RFNOWAIT);
 if(pid==0){
  close(p[0]);dup(p[1],1);close(p[1]);
  execl(program,"workspace","start",root,id,nil);
  fprint(2,"Gerard workspace launcher: %r\n");exits("workspace exec");
 }
 close(p[1]);
 alarm(30000);off=0;
 while(off<sizeof result-1 && (n=read(p[0],result+off,sizeof result-1-off))>0){
  off+=n;if(memchr(result,'\n',off))break;
 }
 alarm(0);close(p[0]);result[off]=0;
 if(off && result[off-1]=='\n')result[off-1]=0;
 if(strncmp(result,"/srv/rio.",9)==0 && strchr(result,' ')==nil){
  putenv("wsys",result);
  return 1;
 }else fprint(2,"Gerard workspace did not become ready; see launcher diagnostics\n");
 return -1;
}

/* The launcher remains in the container until its actual rio closes. Its one
 * chat child moves into a native inner window, retaining the same conversation.
 * A separate process keeps the caller's shell from drawing over the desktop. */
int
enterworkspace(int graphical)
{
 char state[128], *fields[8], spec[160], *wsys;
 int fd,n,width,height,rects[8],p[2],pid;
 char ready;
 Waitmsg *w;
 fd=open("/dev/wctl",OREAD);
 if(fd<0)return -1;
 n=read(fd,state,sizeof state-1);close(fd); /* one snapshot, not an EOF loop */
 if(n<=0)return -1;state[n]=0;
 if(tokenize(state,fields,nelem(fields))<4){werrstr("invalid container rectangle");return -1;}
 width=atoi(fields[2])-atoi(fields[0]);height=atoi(fields[3])-atoi(fields[1]);
 if(workspacebounds(width,height,rects)<0){werrstr("enlarge Gerard's window to at least 348 by 240");return -1;}
 wsys=getenv("wsys");
 if(wsys==nil || strncmp(wsys,"/srv/rio.",9)){free(wsys);werrstr("missing actual Gerard rio service");return -1;}
 if(pipe(p)<0){free(wsys);return -1;}
 pid=rfork(RFPROC|RFFDG|RFNAMEG|RFENVG|RFNOTEG);
 if(pid==0){
  close(p[0]);
  snprint(spec,sizeof spec,"-pid %d -scroll -r %d %d %d %d",getpid(),rects[0],graphical?rects[5]:rects[1],rects[2],rects[3]);
  if(newwindow(spec)<0){write(p[1],"0",1);exits("input window");}
  close(0);close(1);close(2);
  if(open("/dev/cons",OREAD)!=0 || open("/dev/cons",OWRITE)!=1 || open("/dev/cons",OWRITE)!=2){
   write(p[1],"0",1);exits("input console");
  }
  fd=open("/dev/label",OWRITE);
  if(fd<0 || fprint(fd,graphical?"Gerard — chat":"Gerard — input")<0){write(p[1],"0",1);exits("input label");}
  close(fd);
  if(graphical)putenv("GERARD_CHAT_HERE","1");
  snprint(spec,sizeof spec,"-r %d %d %d %d",rects[4],rects[5],rects[6],rects[7]);
  if(putenv("GERARD_RESPONSE_SPEC",spec)<0){write(p[1],"0",1);exits("response placement");}
  if(write(p[1],"1",1)!=1)exits("input readiness");
  close(p[1]);free(wsys);return 0;
 }
 close(p[1]);
 if(pid<0){close(p[0]);free(wsys);return -1;}
 alarm(5000);n=read(p[0],&ready,1);alarm(0);close(p[0]);
 if(n!=1 || ready!='1'){
  free(wsys);werrstr("Gerard input did not become ready; not retried");return -1;
 }
 /* Do not write anything to the original console while rio owns its drawing. */
 for(;;){
  w=wait();if(w==nil)break;
  n=w->pid;free(w);if(n==pid)break;
 }
 alarm(5000);control("close");alarm(0);
 while(access(wsys,AEXIST)==0)sleep(250);
 free(wsys);exits(nil);return -1;
}
/* Used only if startup failed before the chat child became usable. */
void
stopworkspace(void)
{
 char *wsys,*last;int pid,i;
 wsys=getenv("wsys");
 if(wsys && !strncmp(wsys,"/srv/rio.",9) && (last=strrchr(wsys,'.')) && last[1]
 && strspn(last+1,"0123456789")==strlen(last+1) && (pid=atoi(last+1))>0){
  if(access(wsys,AEXIST)==0){
   postnote(PNPROC,pid,"kill");
   for(i=0;i<60 && access(wsys,AEXIST)==0;i++)sleep(50);
  }
 }
 free(wsys);
}
#endif
