#include <u.h>
#include <libc.h>
#include "workspace.h"
extern int agentopen(char*, int);
extern char *root;
extern char id[];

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
  print("Gerard coordinated-window workspace: %s\n",result);
  return 1;
 }else fprint(2,"Gerard workspace did not become ready; see launcher diagnostics\n");
 return -1;
}
