/* Fixed native rio executor. Linked into client.c; no command comes from a tool. */
#include <u.h>
#include <libc.h>

extern int agentopen(char*, int);
static int expired;
static int controlfd;

static void
windowalarm(void*, char *message)
{
	if(strcmp(message, "alarm") == 0){
		expired = 1;
		noted(NCONT);
	}
	noted(NDFLT);
}

static int
number(char *s, int low, int high)
{
	char *end;
	long n;

	if(s == nil || *s == 0)
		return -1;
	n = strtol(s, &end, 10);
	if(*end != 0 || n < low || n > high)
		return -1;
	return n;
}

static int
writeall(int fd, char *text, int length)
{
	int n, off;

	for(off = 0; off < length; off += n){
		n = write(fd, text+off, length-off > 4096 ? 4096 : length-off);
		if(n <= 0)
			return -1;
	}
	return 0;
}

static void
childfailure(int reply, char *what)
{
	fprint(reply, "error %s: %r", what);
	exits("window failure");
}

static int
verifytext(char *text, int length)
{
	char buf[4096];
	int fd, n, off;

	fd = open("/dev/text", OREAD);
	if(fd < 0)
		return -1;
	for(off = 0; off < length; off += n){
		n = read(fd, buf, length-off > sizeof buf ? sizeof buf : length-off);
		if(n <= 0 || memcmp(buf, text+off, n) != 0){
			close(fd);
			werrstr("new window text does not match file snapshot");
			return -1;
		}
	}
	n = read(fd, buf, 1);
	close(fd);
	if(n != 0){
		werrstr("new window has unexpected extra text");
		return -1;
	}
	return 0;
}

static void
windowchild(int reply, char *wsys, int width, int height, int show, char *text, int length, char *label)
{
	char spec[160], fdpath[40], id[32], *idfields[2];
	int srv, fd, n, out, winid;

	close(controlfd);
	/* A pipe reopened with OCEXEC proves that exec succeeded via EOF. */
	snprint(fdpath, sizeof fdpath, "/fd/%d", reply);
	fd = open(fdpath, OWRITE|OCEXEC);
	if(fd < 0)
		childfailure(reply, "open reply");
	close(reply);
	reply = fd;
	alarm(4000);
	snprint(spec, sizeof spec, "new -pid %d", getpid());
	/* Text/cons writes share rio's flow control. Never wait for human scrolling
	 * while loading a bounded snapshot into this new window. */
	if(show)
		strcat(spec, " -scroll");
	if(width)
		snprint(spec+strlen(spec), sizeof spec-strlen(spec), " -dx %d", width);
	if(height)
		snprint(spec+strlen(spec), sizeof spec-strlen(spec), " -dy %d", height);
	/* Attach to the exact inherited rio service, never an outer export. */
	srv = open(wsys, ORDWR|OCEXEC);
	if(srv < 0)
		childfailure(reply, "open rio service");
	if(mount(srv, -1, "/mnt/wsys", MREPL, spec) < 0)
		childfailure(reply, "create rio window");
	close(srv);
	if(bind("/mnt/wsys", "/dev", MBEFORE) < 0)
		childfailure(reply, "bind rio window");
	fd = open("/dev/winid", OREAD);
	if(fd < 0 || (n = read(fd, id, sizeof id-1)) <= 0)
		childfailure(reply, "read new window ID");
	close(fd);
	id[n] = 0;
	/* rio returns winid as a space-padded fixed-width number, not a line. */
	if(tokenize(id, idfields, nelem(idfields)) != 1
	|| (winid = number(idfields[0], 1, 2147483647)) < 0)
		childfailure(reply, "invalid new window ID");
	snprint(id, sizeof id, "%d", winid);
	close(0);
	close(1);
	close(2);
	if(open("/dev/cons", OREAD) != 0 || open("/dev/cons", OWRITE) != 1 || open("/dev/cons", OWRITE) != 2)
		childfailure(reply, "open new console");
	if(show){
		out = open("/dev/text", OWRITE);
		if(out < 0 || writeall(out, text, length) < 0)
			childfailure(reply, "display file snapshot");
		close(out);
		if(verifytext(text, length) < 0)
			childfailure(reply, "verify displayed text");
		fd = open("/dev/label", OWRITE);
		if(fd >= 0){
			writeall(fd, label, strlen(label));
			close(fd);
		}
	}
	if(fprint(reply, "ready %s\n", id) < 0)
		exits("reply disconnected");
	alarm(0);
	execl("/bin/rc", "rc", "-i", nil);
	childfailure(reply, "start interactive rc");
}

static int
createwindow(char *wsys, int width, int height, int show, char *text, int length, char *label, char *result, int size)
{
	int p[2], pid, n, off;
	char buf[512], *newline;

	if(pipe(p) < 0){
		snprint(result, size, "error pipe: %r");
		return -1;
	}
	pid = rfork(RFPROC|RFFDG|RFNAMEG|RFENVG|RFNOTEG|RFNOWAIT);
	if(pid == 0){
		close(p[0]);
		windowchild(p[1], wsys, width, height, show, text, length, label);
		exits("unexpected child return");
	}
	close(p[1]);
	if(pid < 0){
		close(p[0]);
		snprint(result, size, "error fork: %r");
		return -1;
	}
	expired = 0;
	alarm(4500);
	for(off = 0; off < sizeof buf-1; off += n){
		n = read(p[0], buf+off, sizeof buf-1-off);
		if(n <= 0)
			break;
	}
	alarm(0);
	close(p[0]);
	buf[off] = 0;
	newline = strchr(buf, '\n');
	if(!expired && n == 0 && strncmp(buf, "ready ", 6) == 0 && newline != nil && newline[1] == 0){
		*newline = 0;
		snprint(result, size, "ok %s", buf+6);
		return 0;
	}
	/* This group belongs only to the just-created window/child, never chat. */
	postnote(PNGROUP, pid, "kill");
	snprint(result, size, "error %s", expired ? "guest window operation timed out; outcome unknown" :
		(buf[0] ? buf : "guest child exited before reporting readiness"));
	return -1;
}

/* Show bounded, already-captured guest command output in a separate native
 * rio window. This does not put stdout/stderr into Gerard's chat history. */
int
guestoutputwindow(char *text, int length, char *result, int size)
{
	char *wsys;
	int n;

	if(text == nil || length < 0 || length > 65536 || memchr(text, 0, length) != nil){
		snprint(result, size, "error invalid result text");
		return -1;
	}
	wsys = getenv("wsys");
	if(wsys == nil || strncmp(wsys, "/srv/rio.", 9) != 0){
		free(wsys);
		snprint(result, size, "error no selected rio service");
		return -1;
	}
	n = createwindow(wsys, 0, 0, 1, text, length, "Gerard command result", result, size);
	free(wsys);
	return n;
}

void
runwindows(int channel)
{
	char header[129], *fields[7], *wsys, *text, result[400], ack[512];
	int n, width, height, length, i, show;

	alarm(0);
	notify(windowalarm);
	controlfd = channel;
	wsys = getenv("wsys");
	if(wsys == nil || strncmp(wsys, "/srv/rio.", 9) != 0)
		exits("no inherited rio service");
	for(;;){
		seek(channel, 0, 0);
		if(readn(channel, header, 128) != 128)
			break;
		header[128] = 0;
		n = tokenize(header, fields, nelem(fields));
		if(n != 6 || strcmp(fields[0], "v1") != 0 || strlen(fields[1]) != 32)
			break;
		for(i = 0; i < 32; i++)
			if(strchr("0123456789abcdef", fields[1][i]) == nil)
				exits("invalid operation token");
		show = strcmp(fields[2], "show") == 0;
		if(!show && strcmp(fields[2], "open") != 0)
			break;
		width = number(fields[3], 0, 1600);
		height = number(fields[4], 0, 1200);
		length = number(fields[5], 0, 65536);
		if(width < 0 || (width && width < 160) || height < 0 || (height && height < 100)
		|| length < 0 || (!show && length != 0))
			break;
		text = malloc(length+1);
		if(text == nil)
			break;
		if(readn(channel, text, length) != length){
			free(text);
			break;
		}
		text[length] = 0;
		if(memchr(text, 0, length) != nil){
			free(text);
			break;
		}
		createwindow(wsys, width, height, show, text, length, "nueve text", result, sizeof result);
		free(text);
		for(i = 0; result[i]; i++)
			if(result[i] == '\n' || result[i] == '\r')
				result[i] = ' ';
		snprint(ack, sizeof ack, "%s %s", fields[1], result);
		/* The server clears this fid's request snapshot only after a valid ack. */
		if(pwrite(channel, ack, strlen(ack), 0) != strlen(ack))
			break;
	}
	close(channel);
	free(wsys);
	exits(nil);
}

void
startwindows(void)
{
	int fd, pid;
	char *base, program[600], number[32];

	fd = agentopen("windows", ORDWR);
	if(fd < 0){
		fprint(2, "Gerard rio executor unavailable: %r\n");
		return; /* chat remains compatible with old/disabled servers */
	}
	pid = rfork(RFPROC|RFFDG|RFNAMEG|RFNOWAIT);
	if(pid == 0){
		base = getenv("GERARD_BASE");
		if(base != nil){
			snprint(program, sizeof program, "%s/gate", base);
			snprint(number, sizeof number, "%d", fd);
			execl(program, "workspace", "windows", number, nil);
			exits("workspace window executor");
		}
		runwindows(fd);
	}
	close(fd);
	if(pid < 0)
		fprint(2, "Gerard cannot start rio executor: %r\n");
	else
		print("rio window executor started\n");
}
