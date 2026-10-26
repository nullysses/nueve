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
