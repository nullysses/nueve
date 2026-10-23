#include <u.h>
#include <libc.h>
#include <bio.h>

char *root = "/n/agent";
char id[32];
char path[256];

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

void
interrupted(void*, char *message)
{
	if(strcmp(message, "alarm") == 0){
		werrstr("agent operation timed out");
		alarm(5000); /* also bound cleanup/clunk after an interrupted operation */
		noted(NCONT);
	}
	noted(NDFLT);
}

void
main(int argc, char **argv)
{
	Biobuf input;
	char *line, buf[4096];
	int fd, n, length, off, wrote;

	if(argc > 1)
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
	alarm(0);
	print("agent9 conversation %s; /reset clears history, /quit exits\n", id);
	Binit(&input, 0, OREAD);
	for(;;){
		print("you> ");
		line = Brdstr(&input, '\n', 1);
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
		alarm(150000);
		if(strcmp(line, "/reset") == 0){
			if(control("reset") < 0)
				fprint(2, "agent9: %r\n");
			alarm(0);
			free(line);
			continue;
		}
		length = strlen(line);
		if(length > 16384){
			fprint(2, "agent9: question exceeds 16384 bytes\n");
			alarm(0);
			free(line);
			continue;
		}
		fd = agentopen("request", OWRITE|OTRUNC);
		if(fd < 0){
			fprint(2, "agent9 request: %r\n");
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
			fprint(2, "agent9 submit: %r\n");
			alarm(0);
			continue;
		}
		fd = agentopen("response", OREAD);
		if(fd < 0){
			fprint(2, "agent9 response: %r\n");
			alarm(0);
			continue;
		}
		print("agent> ");
		while((n = read(fd, buf, sizeof buf)) > 0)
			write(1, buf, n);
		if(n < 0)
			fprint(2, "\nagent9: %r\n");
		close(fd);
		alarm(0);
	}
	alarm(5000);
	control("close");
	alarm(0);
	Bterm(&input);
	exits(nil);
}
