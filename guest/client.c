#include <u.h>
#include <libc.h>
#include <bio.h>
#include "surface.h"
#include "workspace.h"

char *root = "/n/agent";
char id[32];
char path[256];
void startwindows(void);
int guestoutputwindow(char*, int, char*, int);
int agentopen(char*, int);
static char guestresult[65536];

static int
appendjson(char *dst, int cap, int *n, char *s)
{
	int i;uchar c;char esc[8];
	if(*n+2>=cap)return -1;dst[(*n)++]='"';
	for(i=0;s[i];i++){
		c=s[i];
		if(c=='"' || c=='\\'){if(*n+2>=cap)return -1;dst[(*n)++]='\\';dst[(*n)++]=c;}
		else if(c=='\n' || c=='\r' || c=='\t'){
			if(*n+2>=cap)return -1;dst[(*n)++]='\\';dst[(*n)++]=c=='\n'?'n':c=='\r'?'r':'t';
		}else if(c<32){snprint(esc,sizeof esc,"\\u%04x",c);if(*n+6>=cap)return -1;memcpy(dst+*n,esc,6);*n+=6;}
		else{if(*n+1>=cap)return -1;dst[(*n)++]=c;}
	}
	if(*n+1>=cap)return -1;dst[(*n)++]='"';dst[*n]=0;return 0;
}

static char*
jsonstring(char *start, char *out, int cap)
{
	int n,v,h,i;char c;Rune r;char b[UTFmax];
	if(*start!='"')return nil;n=0;
	for(start++;*start && *start!='"';start++){
		c=*start;
		if(c=='\\'){
			c=*++start;if(!c)return nil;
			switch(c){case '"':case '\\':case '/':break;case 'n':c='\n';break;case 'r':c='\r';break;case 't':c='\t';break;
			case 'b':c='\b';break;case 'f':c='\f';break;
			case 'u':
				v=0;for(i=0;i<4;i++){c=*++start;if(c>='0'&&c<='9')h=c-'0';else if(c>='a'&&c<='f')h=c-'a'+10;else if(c>='A'&&c<='F')h=c-'A'+10;else return nil;v=(v<<4)|h;}
				if(v==0)v='?';
				r=v;h=runetochar(b,&r);if(n+h>=cap)return nil;memcpy(out+n,b,h);n+=h;continue;
			default:return nil;}
		}
		if(n+1>=cap)return nil;out[n++]=c;
	}
	if(*start!='"')return nil;out[n]=0;return start+1;
}

static char*
jsonskip(char *start)
{
	int i;char c;
	if(*start!='"')return nil;
	for(start++;*start && *start!='"';start++){
		if(*start!='\\')continue;
		c=*++start;if(!c)return nil;
		if(c=='u'){
			for(i=0;i<4;i++)if(!*++start)return nil;
		}else if(!strchr("\\\"/bfnrt",c))return nil;
	}
	return *start=='"'?start+1:nil;
}

/* Extract an exact named JSON string (first or last occurrence). */
static int
jsonfield(char *json, char *key, char *out, int cap, int last)
{
	char *p,*q,*value,name[128];int found;
	p=json;found=0;
	while(*p){
		if(*p!='"'){p++;continue;}
		q=jsonskip(p);if(q==nil)return -1;
		while(*q==' '||*q=='\t'||*q=='\r'||*q=='\n')q++;
		if(*q==':' && jsonstring(p,name,sizeof name)!=nil && !strcmp(name,key)){
			q++;while(*q==' '||*q=='\t'||*q=='\r'||*q=='\n')q++;
			if(*q=='"'){
				value=jsonstring(q,out,cap);if(value==nil)return -1;found=1;if(!last)return 1;p=value;continue;
			}
		}
		p=q;
	}
	return found;
}

static int
jsontrue(char *json, char *key)
{
	char *p,*q,name[128];int yes;
	p=json;yes=0;
	while(*p){
		if(*p!='"'){p++;continue;}
		q=jsonskip(p);if(q==nil)return 0;
		while(*q==' '||*q=='\t'||*q=='\r'||*q=='\n')q++;
		if(*q==':' && jsonstring(p,name,sizeof name)!=nil && !strcmp(name,key)){
			q++;while(*q==' '||*q=='\t'||*q=='\r'||*q=='\n')q++;
			yes=!strncmp(q,"true",4);p=q+strlen(q);continue;
		}
		p=q;
	}
	return yes;
}

/* Make command output inert before putting untrusted bytes in a rio text file.
 * Preserve UTF-8, tabs and line breaks; render terminal/control bytes visibly. */
static int
appendvisible(char *dst, int cap, int used, char *src)
{
	static char hex[]="0123456789abcdef";
	uchar c;
	int i;

	for(i=0;src[i];i++){
		c=src[i];
		if(c=='\n' || c=='\t' || (c>=0x20 && c!=0x7f)){
			if(used+1>=cap)break;
			dst[used++]=c;
		}else{
			if(used+4>=cap)break;
			dst[used++]='\\';dst[used++]='x';
			dst[used++]=hex[c>>4];dst[used++]=hex[c&15];
		}
	}
	dst[used]=0;
	return used;
}

static int
resourcecall(char *request, char *result, int cap)
{
	char ctl[512],res[512];int fd,n,total;
	snprint(ctl,sizeof ctl,"%s/%s/resources/workspace/ctl",root,id);
	snprint(res,sizeof res,"%s/%s/resources/workspace/result",root,id);
	alarm(5000);fd=open(ctl,OWRITE);
	if(fd<0){alarm(0);return -1;}
	n=strlen(request);n=write(fd,request,n);close(fd);alarm(0);
	if(n!=(int)strlen(request))return -1;
	alarm(5000);fd=open(res,OREAD);if(fd<0){alarm(0);return -1;}
	total=0;
	while(total<cap-1 && (n=read(fd,result+total,cap-1-total))>0)total+=n;
	close(fd);alarm(0);
	if(n<0 || total==cap-1)return -1;result[total]=0;return total;
}

static int
workspace_seconds(void)
{
	char buf[1024],*fields[8];int fd,n,seconds;
	fd=agentopen("workspace-config",OREAD);if(fd<0)return -1;
	n=readn(fd,buf,sizeof buf-1);close(fd);if(n<=0)return -1;buf[n]=0;
	if(tokenize(buf,fields,nelem(fields))<6 || strcmp(fields[0],"v2"))return -1;
	seconds=0;for(n=0;fields[4][n];n++){if(fields[4][n]<'0'||fields[4][n]>'9')return -1;seconds=seconds*10+fields[4][n]-'0';if(seconds>3600)return -1;}
	return seconds>=1?seconds:-1;
}

static void
run_guest_block(char *command, int graphical)
{
	char request[1024],job[80],state[40],poll[160],out[4096],errout[4096],exitstatus[300];
	char display[10000],windowresult[256];
	int n,used,seconds,shown;vlong until;
	seconds=workspace_seconds();
	if(seconds<1){fprint(2,"Guest command not started: cannot read the host-configured workspace deadline.\n");return;}
	used=snprint(request,sizeof request,"{\"op\":\"run\",\"mode\":\"%s\",\"seconds\":%d,\"command\":",graphical?"window":"capture",seconds);
	if(appendjson(request,sizeof request,&used,command)<0 || used+2>512){fprint(2,"Guest command not started: encoded request exceeds the control-message limit.\n");return;}
	request[used++]='}';request[used]=0;
	n=resourcecall(request,guestresult,sizeof guestresult);
	if(n<0){fprint(2,"Guest command launch failed or is unknown; do not retry without checking workspace status.\n");return;}
	if(jsonfield(guestresult,"job_id",job,sizeof job,0)!=1 || strlen(job)!=32){fprint(2,"Guest command launch returned no valid job identity; outcome unknown.\n");return;}
	if(graphical){print("Guest process launched in a native workspace window; job %s. Launch acknowledgment is not proof of the requested effect. The window is human-controlled and the guest job retains capacity until cleanup.\n",job);return;}
	out[0]=errout[0]=exitstatus[0]=0;
	print("Guest command accepted; job %s. Waiting for the configured guest deadline (Ctrl-C abandons this wait; it does not stop the guest process).\n",job);
	snprint(poll,sizeof poll,"{\"op\":\"status\",\"job\":\"%s\"}",job);
	until=nsec()+(vlong)(seconds+10)*1000000000LL;
	for(;;){
		sleep(300);
		if(nsec()>=until){fprint(2,"Guest command wait exceeded its bounded cleanup margin; job outcome unknown, do not retry. Job %s.\n",job);return;}
		n=resourcecall(poll,guestresult,sizeof guestresult);
		if(n<0){fprint(2,"Guest command job %s status unavailable; outcome unknown, do not retry.\n",job);return;}
		if(jsonfield(guestresult,"state",state,sizeof state,1)<1){fprint(2,"Guest command job %s returned malformed status; outcome unknown.\n",job);return;}
		if(!strcmp(state,"exited") || !strcmp(state,"cancelled") || !strcmp(state,"timedout") || !strcmp(state,"unknown"))break;
	}
	jsonfield(guestresult,"stdout",out,sizeof out,1);jsonfield(guestresult,"stderr",errout,sizeof errout,1);jsonfield(guestresult,"exit_status",exitstatus,sizeof exitstatus,1);
	used=snprint(display,sizeof display,"Guest command result\nJob: %s\nState: %s\nExit status: %s%s\n",
		job,state,exitstatus[0]?exitstatus:!strcmp(state,"exited")?"clean":"not reported",
		jsontrue(guestresult,"truncated")?" (output truncated)":"");
	if(out[0]){
		used+=snprint(display+used,sizeof display-used,"\nstdout:\n");
		used=appendvisible(display,sizeof display,used,out);
		if(used>0 && display[used-1]!='\n' && used+1<sizeof display)display[used++]='\n',display[used]=0;
	}
	if(errout[0]){
		used+=snprint(display+used,sizeof display-used,"\nstderr:\n");
		used=appendvisible(display,sizeof display,used,errout);
		if(used>0 && display[used-1]!='\n' && used+1<sizeof display)display[used++]='\n',display[used]=0;
	}
	if(!out[0] && !errout[0])used+=snprint(display+used,sizeof display-used,"\n(no output)\n");
	shown=guestoutputwindow(display,used,windowresult,sizeof windowresult);
	if(shown<0)fprint(2,"Guest job %s completed; could not open its result window: %s. The command result remains subject to the reported state; inspect before retrying.\n",job,windowresult);
}

int
agentopen(char *name, int mode)
{
	snprint(path, sizeof path, "%s/%s/%s", root, id, name);
	return open(path, mode);
}

int
control(char *command)
{
	int fd, n, saved;
	char err[ERRMAX];

	fd = agentopen("ctl", OWRITE);
	if(fd < 0)
		return -1;
	n = strlen(command);
	saved = write(fd, command, n);
	rerrstr(err, sizeof err);
	close(fd);
	werrstr("%s", err);
	return saved == n ? 0 : -1;
}

int
showfile(char *name, int global)
{
	char buf[4096];
	int fd, n;

	if(global){
		snprint(path, sizeof path, "%s/%s", root, name);
		fd = open(path, OREAD);
	}else
		fd = agentopen(name, OREAD);
	if(fd < 0)
		return -1;
	while((n = read(fd, buf, sizeof buf)) > 0)
		write(1, buf, n);
	close(fd);
	return n < 0 ? -1 : 0;
}

void
showbackend(void)
{
	print("backend: ");
	if(showfile("backend", 0) < 0)
		fprint(2, "Gerard backend: %r\n");
    print("model: ");
    if(showfile("model",0)<0)print("unknown\n");
}

int
selectbackend(char *name)
{
	char err[ERRMAX];
	int fd, n, wrote;

	n = strlen(name);
	if(n < 1 || n > 32){
		werrstr("use /backend NAME from /backends (at most 32 characters)");
		return -1;
	}
	fd = agentopen("backend", OWRITE);
	if(fd < 0)
		return -1;
	wrote = write(fd, name, n);
	rerrstr(err, sizeof err);
	close(fd);
	werrstr("%s", err);
	return wrote == n ? 0 : -1;
}

/* Human startup selection; never sent to the model as a request. */
int
choosestartup(Biobuf *input, char *name, char *label)
{
	char state[96], *fields[3], *line, *choice;
	int fd, n;
	fd=agentopen(name,OREAD);
	if(fd<0)return 0; /* older host */
	n=read(fd,state,sizeof state-1);close(fd);
	if(n<0)return -1;
	if(n==0){werrstr("empty %s configuration",label);return -1;}state[n]=0;
	if(tokenize(state,fields,3)!=2){werrstr("invalid %s configuration",label);return -1;}
	if(strcmp(fields[0],"optional")!=0){
		print("Guest %s: %s (%s)\n",label,fields[1],fields[0]);
		return 0;
	}
	alarm(0); /* wait for the human, not a network operation */
	for(;;){
		print("Workspace %s [off/on] (default off): ",label);
		line=Brdstr(input,'\n',1);
		if(line==nil){werrstr("%s selection cancelled",label);return -1;}
		choice=line[0]?line:"off";
		if(strcmp(choice,"on")==0 || strcmp(choice,"off")==0)break;
		free(line);print("Enter on or off.\n");
	}
	alarm(15000);
	fd=agentopen(name,OWRITE);
	if(fd<0){free(line);return -1;}
	n=strlen(choice);
	if(write(fd,choice,n)!=n){close(fd);free(line);return -1;}
	close(fd);print("Guest %s: %s (selected for this workspace)\n",label,choice);
	free(line);return 0;
}

void
interrupted(void*, char *message)
{
	if(strcmp(message, "alarm") == 0){
		werrstr("agent operation timed out");
		alarm(5000); /* also bound cleanup/clunk after an interrupted operation */
		noted(NCONT);
	}
	surfaceclose();
	noted(NDFLT);
}

void
main(int argc, char **argv)
{
	Biobuf input;
	char *line, buf[4096], error[ERRMAX];
	int console, workspace, gui, settings, inputaction;
	int fd, n, length, off, wrote;

	if(rfork(RFENVG)<0)
		sysfatal("private Gerard environment: %r");
	console = argc > 1 && strcmp(argv[1], "-c") == 0;
	if(argc > 1 && !console)
		root = argv[1];
	notify(interrupted);
	alarm(15000);
	snprint(path, sizeof path, "%s/clone", root);
	fd = open(path, OREAD);
	if(fd < 0)
		sysfatal("open clone: %r");
	n = read(fd, id, sizeof id - 1);
	close(fd);
	if(n <= 0)
		sysfatal("read clone: %r");
	id[n] = 0;
	if(id[n-1] == '\n')
		id[n-1] = 0;
	print("Gerard conversation %s; /reset clears history, /quit exits\n", id);
	print("/backends lists names; /backend shows capabilities; /backend NAME selects; /network, /audio, /vision show startup selections\n");
	showbackend();
	Binit(&input,0,OREAD);
	alarm(0);
 settings=console?-1:gerardsettings(root,id,1);
 if(settings==0){alarm(5000);control("close");exits(nil);}
 if(settings<0 && (choosestartup(&input,"network","networking")<0 || choosestartup(&input,"audio","audio I/O and mixer")<0 || choosestartup(&input,"plumbing","shared plumbing")<0 || choosestartup(&input,"vision","visual input")<0 || choosestartup(&input,"sources","read-only Plan 9 sources")<0)){
  fprint(2,"Gerard workspace selection: %r\n");alarm(5000);control("close");exits("workspace selection failed");
 }
 alarm(15000);
	workspace=startworkspace();
	if(workspace<0){
		control("close");
		exits("workspace startup failed; no outer-desktop fallback");
	}
	if(workspace>0){
		Bterm(&input); /* discard the old console before moving into inner rio */
		if(enterworkspace(!console)<0){
			rerrstr(error,sizeof error);
			alarm(5000);control("close");stopworkspace();
			sysfatal("Gerard input startup: %s",error);
		}
		Binit(&input,0,OREAD);
		print("Gerard input — conversation %s\n",id);
		print("/reset /backends /backend [NAME] /network /audio /plumbing /settings /quit\n");
		showbackend();
		print("Guest networking: ");showfile("network",0);
		print("Guest audio: ");showfile("audio",0);
		print("Model visual input: ");showfile("vision",0);
	}
	startwindows();
	gui=-1;
	if(!console)
		gui=surfacestartup(root, id);
	if(gui>=0){
  Bterm(&input);Binit(&input,gui,OREAD);
  surfacequestion(nil);
  print("Gerard conversation %s\n",id);showbackend();
  print("/reset /backends /backend [NAME] /network /audio /plumbing /vision /sources /settings /quit\n");
  surfacefinish();
 }
	if(workspace>0){
		fd=open("/dev/wctl",OWRITE);
		if(fd>=0){write(fd,"current",7);close(fd);}
	}
	alarm(0);
	for(;;){
		surfacefinish();
		if(gui<0)print("you> ");
		inputaction=0;
		line = gui>=0 ? surfaceinput(gui,&inputaction) : Brdstr(&input, '\n', 1);
		if(line == nil)
			break;
		if(inputaction==0 && strcmp(line, "/quit") == 0){
			free(line);
			break;
		}
		if(line[0] == 0){
			free(line);
			continue;
		}
		if(gui>=0 && (inputaction=='C' || inputaction=='W')){
			surfacequestion("Run clicked rc block in the selected 9front guest workspace.");
			alarm(0);run_guest_block(line,inputaction=='W');surfacefinish();free(line);continue;
		}
		if(gui>=0)surfacequestion(line);
		alarm(15000);
		if(strcmp(line,"/settings")==0){
   alarm(0);gerardsettings(root,id,0);
   print("Settings closed. Startup permissions require a new workspace.\n");
   free(line);continue;
  }
  if(strcmp(line,"/plumbing")==0){
   if(showfile("plumbing",0)<0)fprint(2,"Gerard plumbing: %r\n");
   print("Shared plumbing is selected when opening a new workspace.\n");
   alarm(0);free(line);continue;
  }
		if(strcmp(line,"/vision")==0){
			if(showfile("vision",0)<0)fprint(2,"Gerard visual input: %r\n");
			print("Visual input is selected at startup and retained across reset/backend changes.\n");
			alarm(0);free(line);continue;
		}
		if(strcmp(line,"/sources")==0){
			if(showfile("sources",0)<0)fprint(2,"Gerard Plan 9 sources: %r\n");
			print("Plan 9 source access is selected at startup and retained across reset/backend changes.\n");
			alarm(0);free(line);continue;
		}
		if(strcmp(line, "/backends") == 0){
			if(showfile("backends", 1) < 0)
				fprint(2, "Gerard backends: %r\n");
			alarm(0);
			free(line);
			continue;
		}
		if(strcmp(line, "/backend") == 0 || strncmp(line, "/backend ", 9) == 0){
			if(line[8] == 0){
				showbackend();
				if(showfile("capabilities", 0) < 0)
					fprint(2, "Gerard capabilities: %r\n");
			}else if(selectbackend(line+9) < 0)
				fprint(2, "Gerard backend switch rejected: %r\n");
			else
				showbackend();
			alarm(0);
			free(line);
			continue;
		}
		if(strcmp(line,"/audio")==0 || strncmp(line,"/audio ",7)==0){
			if(showfile("audio",0)<0)fprint(2,"Gerard audio: %r\n");
			print("Audio is selected when opening a workspace; open a new workspace to change it.\n");
			alarm(0);free(line);continue;
		}
		if(strcmp(line,"/network")==0 || strncmp(line,"/network ",9)==0){
			if(showfile("network",0)<0)fprint(2,"Gerard networking: %r\n");
			print("Networking is selected when opening a workspace; open a new workspace to change it.\n");
			alarm(0);free(line);continue;
		}
		if(strcmp(line, "/reset") == 0){
			if(control("reset") < 0)
				fprint(2, "Gerard: %r\n");
			else print("Conversation reset; selected backend retained.\n");
			alarm(0);
			free(line);
			continue;
		}
		length = strlen(line);
		if(length > 16384){
			fprint(2, "Gerard: question exceeds 16384 bytes\n");
			alarm(0);
			free(line);
			continue;
		}
		fd = agentopen("request", OWRITE|OTRUNC);
		if(fd < 0){
			fprint(2, "Gerard request: %r\n");
			alarm(0);
			free(line);
			continue;
		}
		for(off = 0; off < length; off += wrote){
			wrote = write(fd, line+off, length-off);
			if(wrote <= 0)
				break;
		}
		close(fd);
		free(line);
		if(off != length || control("submit") < 0){
			fprint(2, "Gerard submit: %r\n");
			alarm(0);
			continue;
		}
		surfacebegin();
		alarm(0); /* response is a task wait, not a fixed-duration I/O operation */
		fd = agentopen("response", OREAD);
		if(fd < 0){
			rerrstr(error, sizeof error);
			surfaceend(error);
			alarm(0);
			continue;
		}
		while((n = read(fd, buf, sizeof buf)) > 0)
			surfaceappend(buf, n);
		if(n < 0){
			rerrstr(error, sizeof error);
			surfaceend(error);
		}else
			surfaceend(nil);
		close(fd);
		alarm(0);
	}
	surfaceclose();
	alarm(5000);
	control("close");
	alarm(0);
	Bterm(&input);
	exits(nil);
}
