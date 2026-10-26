#include <u.h>
#include <libc.h>
#include <bio.h>
#include "surface.h"
#include "workspace.h"

char *root = "/n/agent";
char id[32];
char path[256];
void startwindows(void);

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
	int console, workspace, gui, settings;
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
	print("/backends lists names; /backend shows capabilities; /backend NAME selects; /network shows networking; /audio shows audio\n");
	showbackend();
	Binit(&input,0,OREAD);
	alarm(0);
 settings=console?-1:gerardsettings(root,id,1);
 if(settings==0){alarm(5000);control("close");exits(nil);}
 if(settings<0 && (choosestartup(&input,"network","networking")<0 || choosestartup(&input,"audio","audio I/O and mixer")<0 || choosestartup(&input,"plumbing","shared plumbing")<0)){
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
	}
	startwindows();
	gui=-1;
	if(!console)
		gui=surfacestartup(root, id);
	if(gui>=0){
  Bterm(&input);Binit(&input,gui,OREAD);
  surfacequestion(nil);
  print("Gerard conversation %s\n",id);showbackend();
  print("/reset /backends /backend [NAME] /network /audio /plumbing /settings /quit\n");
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
		line = gui>=0 ? surfaceinput(gui) : Brdstr(&input, '\n', 1);
		if(line == nil)
			break;
		if(strcmp(line, "/quit") == 0){
			free(line);
			break;
		}
		if(line[0] == 0){
			free(line);
			continue;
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
