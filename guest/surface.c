#include <u.h>
#include <libc.h>
#include "surface.h"

void responseviewer(char*, char*, char*, int, int);
static char *directory;
static int viewer, serial, snapshot=-1, size, enabled, snapshotfailed;
static char snapshotname[512];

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

void
surfacestartup(char *root, char *id)
{
 char cwd[512], ready;
 int p[2], parent;
 if(getwd(cwd,sizeof cwd)==nil || pipe(p)<0){fprint(2,"Gerard response view unavailable: %r\n");return;}
 directory=strdup(cwd);
 state("Idle");
 parent=getpid();
 viewer=rfork(RFPROC|RFFDG|RFNAMEG|RFNOTEG|RFNOWAIT);
 if(viewer==0){
  close(p[0]); responseviewer(directory,root,id,p[1],parent);exits(nil);
 }
 close(p[1]);
 if(viewer>0 && read(p[0],&ready,1)==1 && ready=='1') enabled=1;
 close(p[0]);
 if(!enabled){
  if(viewer>0) postnote(PNGROUP,viewer,"kill");
  fprint(2,"Gerard graphical view unavailable; using console\n");
 }
 else print("Gerard response view ready; raw snapshots in %s/response.N\n",directory);
}

void
surfacebegin(void)
{
 if(directory==nil){
  char cwd[512];
  if(getwd(cwd,sizeof cwd)==nil) return;
  directory=strdup(cwd);
 }
 serial++;size=0;snapshotfailed=0;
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
 /* Closing the drawing window does not close the conversation. */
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
 if(error){
  /* Error snapshot is separate from any partial response bytes. */
  snprint(file,sizeof file,"%s/error.%d",directory,serial);
  fd=create(file,OWRITE,0600);
  if(fd>=0){write(fd,error,strlen(error));close(fd);}
  state("Error");
  fprint(2,"Gerard: %s\n",error);
 }else{
  state("Done");
  print("\nGerard raw response: %s\n",snapshotname);
 }
}

void
surfaceclose(void)
{
 if(directory) state("Idle");
 if(viewer>0) postnote(PNGROUP,viewer,"kill");
 if(snapshot>=0) close(snapshot);
}
