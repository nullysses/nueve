#include <u.h>
#include <libc.h>
#include "surface.h"

void responseviewer(char*, char*, char*, int, int, int);
static char *directory;
static int viewer, serial, snapshot=-1, size, enabled, snapshotfailed;
static char snapshotname[512];
static int question, savedout=-1, savederr=-1, terminal;

static void
state(char *s)
{
 char file[512], buf[64];
 int fd,n;
 snprint(file,sizeof file,"%s/view.state",directory);
 fd=create(file,OWRITE,0600);
 if(fd<0){
  fprint(2,"Gerard view state: %r\n");
  if(enabled){postnote(PNGROUP,viewer,"kill");enabled=0;}
  return;
 }
 n=snprint(buf,sizeof buf,"%d %s\n",serial,s);
 if(write(fd,buf,n)!=n){
  fprint(2,"Gerard view state write: %r\n");
  if(enabled){postnote(PNGROUP,viewer,"kill");enabled=0;}
 }
 close(fd);
}

int
surfacestartup(char *root, char *id)
{
 char cwd[512], ready;
 int p[2], input[2], parent;
 if(getwd(cwd,sizeof cwd)==nil || pipe(p)<0 || pipe(input)<0){fprint(2,"Gerard response view unavailable: %r\n");return -1;}
 directory=strdup(cwd);
 state("Idle");
 parent=getpid();
 viewer=rfork(RFPROC|RFFDG|RFNAMEG|RFNOTEG|RFNOWAIT);
 if(viewer==0){
  close(p[0]); close(input[0]); responseviewer(directory,root,id,p[1],parent,input[1]);exits(nil);
 }
 close(p[1]);close(input[1]);
 if(viewer>0 && read(p[0],&ready,1)==1 && ready=='1') enabled=1;
 close(p[0]);
 if(!enabled){
  if(viewer>0) postnote(PNGROUP,viewer,"kill");
  fprint(2,"Gerard graphical view unavailable; using console\n");
 }
 if(!enabled){close(input[0]);return -1;}
 return input[0];
}

/* Local input/diagnostics are separate from exact assistant snapshots. */
void
surfacequestion(char *text)
{
 char file[512];int fd;
 if(!enabled)return;
 serial++;question=1;terminal=0;
 snprint(file,sizeof file,"%s/question.%d",directory,serial);
 if(text){fd=create(file,OWRITE,0600);
 if(fd>=0){write(fd,text,strlen(text));close(fd);}}
 snprint(file,sizeof file,"%s/notice.%d",directory,serial);
 fd=create(file,OWRITE,0600);
 if(fd>=0){savedout=dup(1,-1);savederr=dup(2,-1);dup(fd,1);dup(fd,2);close(fd);}
 state("Working");
}
void
surfacefinish(void)
{
 if(!question)return;
 if(savedout>=0){dup(savedout,1);close(savedout);savedout=-1;}
 if(savederr>=0){dup(savederr,2);close(savederr);savederr=-1;}
 state(terminal==2?"Error":"Done");
 question=0;
}

void
surfacebegin(void)
{
 if(directory==nil){
  char cwd[512];
  if(getwd(cwd,sizeof cwd)==nil) return;
  directory=strdup(cwd);
 }
 if(!question)serial++;
 size=0;snapshotfailed=0;
 snprint(snapshotname,sizeof snapshotname,"%s/response.%d",directory,serial);
 snapshot=create(snapshotname,OWRITE,0600);
 if(snapshot<0){snapshotfailed=1;fprint(2,"Gerard cannot retain raw response: %r\n");}
 state("Working");
 if(!enabled) print("Gerard> ");
}

void
surfaceappend(char *s, int n)
{
 if(snapshot>=0){
  if(size+n>262144 || write(snapshot,s,n)!=n){
   fprint(2,"Gerard raw snapshot failed or exceeds response limit\n");close(snapshot);snapshot=-1;snapshotfailed=1;
  }else size+=n;
 }
 /* Renderer loss is observed here and by EOF on its local input pipe. */
 if(enabled){
  char proc[64];
  snprint(proc,sizeof proc,"/proc/%d/status",viewer);
  if(access(proc,AEXIST)<0) enabled=0;
 }
 if(!enabled) write(1,s,n);
}

void
surfaceend(char *error)
{
 char file[512];
 int fd;
 if(error==nil && snapshotfailed) error="Raw response snapshot failed; see partial response and console diagnostics";
 if(snapshot>=0){close(snapshot);snapshot=-1;}
 terminal=1;
 if(error){
  /* Error snapshot is separate from any partial response bytes. */
  snprint(file,sizeof file,"%s/error.%d",directory,serial);
  fd=create(file,OWRITE,0600);
  if(fd>=0){write(fd,error,strlen(error));close(fd);}
  terminal=2;if(!question)state("Error");
  fprint(2,"Gerard: %s\n",error);
 }else{
  if(!question)state("Done");
  if(!enabled)print("\nGerard raw response: %s\n",snapshotname);
 }
}

void
surfaceclose(void)
{
 surfacefinish();
 if(directory) state("Idle");
 if(viewer>0) postnote(PNGROUP,viewer,"kill");
 if(snapshot>=0) close(snapshot);
}

char*
surfaceinput(int fd, int *action)
{
	unsigned char header[4];char *text;unsigned int n;int typed;
 if(readn(fd,header,4)!=4)return nil;
	*action=0;typed=(header[0]&0x80)!=0;
	n=((unsigned int)(header[0]&0x7f)<<24)|(header[1]<<16)|(header[2]<<8)|header[3];
	if(n<1 || n>16384 || (typed && n<2))return nil;
	text=malloc(n+1);if(text==nil)return nil;
	if(readn(fd,text,n)!=(int)n || memchr(text,0,n)){free(text);return nil;}
	text[n]=0;
	if(typed){
		if(text[0]!='C' && text[0]!='W'){free(text);return nil;}
		*action=text[0];memmove(text,text+1,n);
	}
	return text;
}
