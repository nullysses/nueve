"""Compile the actual webfs startup helper against mocked Plan 9 primitives."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]

class NativeWebfsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which('cc')
        if not cc:raise unittest.SkipTest('host C compiler required')
        cls.tmp=tempfile.TemporaryDirectory();base=Path(cls.tmp.name)
        source=(ROOT/'guest/workspace.c').read_text()
        helper=source[source.index('static void\nstartwebfs'):source.index('/* All provider descriptors')]
        prefix=r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <setjmp.h>
#define nil NULL
#define AEXIST 0
#define RFPROC 1
#define RFFDG 2
#define RFENVG 4
#define RFNAMEG 8
#define ORDWR 2
#define PNPROC 1
#define execl fakeexecl
typedef struct Waitmsg { int pid; char msg[128]; } Waitmsg;
static jmp_buf jump;
static int scenario,flags,closemask,dupmask,cleaned,killed,waited,probed;
static char error[256];
static void fail(const char *s){snprintf(error,sizeof error,"%s",s);longjmp(jump,1);}
static void sysfatal(const char *format,...){va_list ap;va_start(ap,format);vsnprintf(error,sizeof error,format,ap);va_end(ap);longjmp(jump,1);}
static int access(const char *path,int mode){(void)mode;if(!strcmp(path,"/bin/webfs"))return scenario==1?-1:0;return scenario==5?-1:0;}
static int rfork(int f){flags=f;return scenario==2?-1:scenario==3?0:42;}
static void closeextras(int keep){if(keep!=-1)fail("unexpected keep descriptor");cleaned=1;}
static int close(int fd){if(fd>=0 && fd<=2)closemask|=1<<fd;return 0;}
static int open(const char *path,int mode){if(mode!=ORDWR)fail("wrong open mode");if(!strcmp(path,"/dev/null"))return 0;return scenario==6?-1:7;}
static int dup(int old,int target){if(old!=0)fail("not null source");dupmask|=1<<target;return target;}
static void execl(const char *path,const char *name,...){va_list ap;const char *a,*b;void *end;va_start(ap,name);a=va_arg(ap,const char*);b=va_arg(ap,const char*);end=va_arg(ap,void*);va_end(ap);
 if(strcmp(path,"/bin/webfs") || strcmp(name,"webfs") || strcmp(a,"-m") || strcmp(b,"/mnt/web") || end)fail("unexpected exec arguments");
 longjmp(jump,2);
}
static void exits(const char *s){fail(s);}
static void alarm(int ms){if(ms!=0 && ms!=1000 && ms!=3000)fail("unbounded startup alarm");}
static Waitmsg *wait(void){Waitmsg *w;waited++;if(scenario==4)return nil;w=calloc(1,sizeof *w);w->pid=42;if(scenario==7)strcpy(w->msg,"bad native mount");return w;}
static void postnote(int type,int pid,const char *note){if(type!=PNPROC || pid!=42 || strcmp(note,"kill"))fail("wrong process cleanup");killed++;}
static int read(int fd,void *buf,int count){if(fd!=7 || count!=32)fail("wrong clone read");probed++;if(scenario==8)return -1;memcpy(buf,"0\n",2);return 2;}
'''
        suffix=r'''
int main(int argc,char **argv){int outcome;if(argc!=2)return 9;scenario=atoi(argv[1]);outcome=setjmp(jump);if(outcome==0)startwebfs();
 printf("{\"outcome\":%d,\"flags\":%d,\"closed\":%d,\"dups\":%d,\"cleaned\":%d,\"killed\":%d,\"waited\":%d,\"probed\":%d,\"error\":\"%s\"}\n",outcome,flags,closemask,dupmask,cleaned,killed,waited,probed,error);return 0;
}
'''
        (base/'driver.c').write_text(prefix+helper+suffix);cls.exe=base/'driver'
        subprocess.run([cc,'-Wall','-Wextra','-Werror',str(base/'driver.c'),'-o',str(cls.exe)],check=True,capture_output=True)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def run_case(self,number):
        return json.loads(subprocess.run([str(self.exe),str(number)],check=True,capture_output=True,text=True).stdout)

    def test_success_waits_for_mount_and_probes_clone(self):
        result=self.run_case(0)
        self.assertEqual(result['outcome'],0);self.assertEqual(result['waited'],1);self.assertEqual(result['probed'],1)
        self.assertEqual(result['flags'],7,'launcher must share selected namespace')

    def test_child_drops_extra_descriptors_and_capture_pipes_before_native_exec(self):
        result=self.run_case(3)
        self.assertEqual(result['outcome'],2);self.assertEqual(result['cleaned'],1)
        self.assertEqual(result['closed'],7);self.assertEqual(result['dups'],6)
        self.assertFalse(result['flags']&8)

    def test_failures_do_not_claim_mount_or_retry(self):
        for case,message in ((1,'installed /bin/webfs'),(2,'fork'),(4,'interrupted/timed out'),
                             (5,'did not mount'),(6,'clone'),(7,'bad native mount'),(8,'clone is unavailable')):
            with self.subTest(case=case):
                result=self.run_case(case)
                self.assertEqual(result['outcome'],1);self.assertIn(message,result['error'])
                self.assertLessEqual(result['waited'],1)
                self.assertEqual(result['killed'],1 if case==4 else 0)

class NativeWindowNamespaceTests(unittest.TestCase):
    """Exercise the real namespace builder with simulated Plan 9 mount state."""
    def test_persistent_webfs_inherits_no_program_window(self):
        cc=shutil.which('cc')
        if not cc:self.skipTest('host C compiler required')
        source=(ROOT/'guest/workspace.c').read_text()
        builder=source[source.index('static void\nbounded('):source.index('static void\nloadprivate(')]
        harness=r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define nil NULL
#define ORDWR 2
#define OWRITE 1
#define OCEXEC 32
#define MREPL 0
#define MCREATE 4
#define MBEFORE 8
#define AEXIST 0
#define RFCNAMEG 1
#define RFCENVG 2
#define RFREND 4
#define nelem(a) (sizeof(a)/sizeof((a)[0]))
#define snprint snprintf
#define putenv(a,b) (0)
#define getenv fakegetenv
struct { char *profile,*cwd,*wsys; int network; } cfg;
static int attached,webstarted,windowbound,wsclosed,scenario,procavailable;
static void fail(const char *s){fprintf(stderr,"%s\n",s);exit(1);}
#define sysfatal fail
static char *fakegetenv(const char *s){(void)s;return strdup("amd64");}
static char *getuser(void){return "glenda";}
static void path(char *s,int n,char *v){snprintf(s,n,"/private/%s",v);}
static int readfile(char *p,char *out,int n){(void)p;snprintf(out,n,"/ /srv/root\n/work /srv/work\n");return strlen(out);}
static int tokenize(char *s,char **v,int n){int i=0;char *t=strtok(s," ");while(t && i<n){v[i++]=t;t=strtok(NULL," ");}return i;}
static int open(const char *p,int f){(void)f;return !strcmp(p,cfg.wsys)?99:42;}
static int close(int fd){if(fd==99)wsclosed=1;return 0;}
static int create(const char *p,int f,int m){(void)p;(void)f;(void)m;return 42;}
static int rfork(int f){(void)f;attached=0;return 0;}
static int mount(int fd,int afd,char *dst,int mode,char *aname){
 (void)afd;(void)mode;
 if(!strcmp(dst,"/mnt/wsys")){
  if(fd!=99 || wsclosed || strcmp(aname,"23"))fail("wrong window attachment");
  if(cfg.network && !webstarted)fail("webfs will inherit window reference");
  attached=1;if(scenario==3)return -1;
 }
 return 0;
}
static int bind(const char *src,const char *dst,int flags){(void)flags;
 if(!strcmp(src,"#p") && !strcmp(dst,"/proc"))procavailable=1;
 if(!strcmp(src,"/mnt/wsys") && !strcmp(dst,"/dev")){if(!attached)fail("missing window mount");windowbound=1;}
 return 0;
}
static int unmount(void *src,const char *dst){(void)src;(void)dst;return 0;}
static int access(const char *s,int mode){(void)s;(void)mode;return -1;}
static int write(int fd,const char *s,int n){(void)fd;(void)s;if(!procavailable)fail("masked drivers before native proc binding");return n;}
static int chdir(const char *s){(void)s;return 0;}
static void startwebfs(void){if(attached)fail("background server pins program window");webstarted++;}
'''
        main=r'''
int main(int argc,char **argv){
 if(argc!=2)return 9;scenario=atoi(argv[1]);
 cfg.profile=scenario==2?"full":"bounded";cfg.cwd="/work";cfg.wsys="/srv/rio.glenda.123";cfg.network=scenario!=0;
 bounded("23");
 if(scenario==2)return (attached || webstarted || windowbound)?2:0;
 if(!attached || !windowbound || !wsclosed || !procavailable)return 3;
 return webstarted!=(scenario==0?0:1)?4:0;
}
'''
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);(base/'test.c').write_text(harness+builder+main)
            subprocess.run([cc,str(base/'test.c'),'-o',str(base/'test')],check=True,capture_output=True)
            for scenario in (0,1,2):
                result=subprocess.run([str(base/'test'),str(scenario)],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([str(base/'test'),'3'],capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('inner window namespace',result.stderr)
