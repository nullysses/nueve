"""Exercise the actual guest parser/state machine as portable C, without inference."""
import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from agentfs.ninep import ASSETS, Connection, Reader
from agentfs.protocol import Agent
from agentfs.backends import Echo

ROOT = Path(__file__).resolve().parents[1]


class Line(ctypes.Structure):
    _fields_ = [('text', ctypes.c_void_p), ('style', ctypes.POINTER(ctypes.c_ubyte)), ('kind', ctypes.c_int)]


class Doc(ctypes.Structure):
    _fields_ = [('lines', ctypes.POINTER(Line)), ('count', ctypes.c_int)]


class View(ctypes.Structure):
    _fields_ = [('sequence', ctypes.c_int), ('phase', ctypes.c_int), ('pending', ctypes.c_int), ('state', ctypes.c_char * 16)]


class WorkspaceLayoutTests(unittest.TestCase):
    def test_actual_native_initial_window_geometry(self):
        compiler=shutil.which('cc')
        if not compiler:self.skipTest('host C compiler required')
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'layout.so'
            subprocess.run([compiler,'-shared','-fPIC','-Wall','-Wextra','-Werror',
                '-DGERARD_LAYOUT_TEST',str(ROOT/'guest/workspace-client.c'),'-o',str(target)],
                check=True,capture_output=True)
            native=ctypes.CDLL(str(target));native.workspacebounds.argtypes=[ctypes.c_int,ctypes.c_int,ctypes.POINTER(ctypes.c_int)]
            for width,height in ((348,240),(640,480),(1000,720),(1920,1080),(32768,32768)):
                rects=(ctypes.c_int*8)()
                self.assertEqual(native.workspacebounds(width,height,rects),0)
                input_rect,response_rect=list(rects[:4]),list(rects[4:])
                for x1,y1,x2,y2 in (input_rect,response_rect):
                    self.assertGreaterEqual(x1,0);self.assertGreaterEqual(y1,0)
                    self.assertGreaterEqual(x2-x1,100);self.assertLess(y1,y2)
                    self.assertLessEqual(x2,width);self.assertLessEqual(y2,height)
                self.assertEqual(input_rect[0],response_rect[0])
                self.assertEqual(input_rect[2],width//3-8)
                self.assertEqual(response_rect[2],width//3-8)
                self.assertLessEqual(input_rect[2],width//3)
                self.assertGreater(input_rect[1],response_rect[3])
                self.assertGreaterEqual(input_rect[3]-input_rect[1],80)
                self.assertGreaterEqual(response_rect[3]-response_rect[1],100)
            for width,height in ((347,240),(348,239),(0,0),(-1,720),(2147483647,720)):
                rects=(ctypes.c_int*8)()
                self.assertEqual(native.workspacebounds(width,height,rects),-1)


class GerardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('cc')
        if not compiler:
            raise unittest.SkipTest('host C compiler required for native parser tests')
        cls.tmp = tempfile.TemporaryDirectory()
        lib = Path(cls.tmp.name) / 'gerard.so'
        subprocess.run([compiler, '-shared', '-fPIC', '-Wall', '-Wextra', '-Werror',
                        '-DGERARD_HOST_TEST', str(ROOT/'guest/markdown.c'),
                        str(ROOT/'guest/viewstate.c'), '-o', str(lib)], check=True, capture_output=True)
        cls.c = ctypes.CDLL(str(lib))
        cls.c.mdparse.argtypes = [ctypes.c_char_p, ctypes.POINTER(Doc), ctypes.c_int]
        cls.c.mdfree.argtypes = [ctypes.POINTER(Doc)]
        cls.c.viewinit.argtypes = [ctypes.POINTER(View)]
        cls.c.viewupdate.argtypes = [ctypes.POINTER(View), ctypes.c_char_p]
        cls.c.viewtick.argtypes = [ctypes.POINTER(View)]
        cls.c.viewtick.restype = ctypes.c_char_p
        cls.c.viewabandon.argtypes = [ctypes.POINTER(View)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def parse(self, text, literal=False):
        buf = ctypes.create_string_buffer(text.encode())
        original = bytes(buf)
        doc = Doc()
        self.assertEqual(self.c.mdparse(buf, ctypes.byref(doc), literal), 0)
        try:
            result = []
            for i in range(doc.count):
                line = doc.lines[i]
                value = ctypes.string_at(line.text)
                result.append((value.decode(), line.kind, bytes(line.style[:len(value)])))
            self.assertEqual(bytes(buf), original, 'rendering changed original bytes')
            return result
        finally:
            self.c.mdfree(ctypes.byref(doc))

    def test_headings_lists_paragraphs_inline_styles(self):
        lines = self.parse('# Heading\n\nParagraph **bold** *italic* `code`.\n\n- One\n  + Two\n1. First\n2) Second')
        self.assertEqual(lines[0][:2], ('Heading', 1))
        self.assertEqual(lines[2][0], 'Paragraph bold italic code.')
        self.assertIn(1, lines[2][2]); self.assertIn(2, lines[2][2]); self.assertIn(4, lines[2][2])
        self.assertEqual([x[1] for x in lines[4:]], [2, 2, 2, 2])
        bullets = self.parse('* **bold**\n* *italic*\n1. **bold**')
        self.assertEqual([x[0] for x in bullets], ['* bold', '* italic', '1. bold'])
        self.assertEqual(bullets[0][2][:2], b'\x00\x00')

    def test_code_ascii_spacing_tabs_blank_lines_and_html_are_inert(self):
        art = '  /\\_/\\\n ( o.o )\n\t> ^ <   \n\n'
        lines = self.parse('```text\n' + art + '```\n<script>danger()</script>')
        self.assertEqual('\n'.join(x[0] for x in lines[:-1])+'\n', art)
        self.assertTrue(all(x[1] == 3 for x in lines[:-1]))
        self.assertEqual(lines[-1][0], '<script>danger()</script>')
        unfenced = self.parse('   /\\\n  /  \\\n | x |\n +---+')
        self.assertEqual([x[0] for x in unfenced], ['   /\\', '  /  \\', ' | x |', ' +---+'])
        self.assertTrue(all(x[1] == 4 for x in unfenced))

    def test_multiline_prose_and_lists_remain_wrappable(self):
        text=('A long paragraph with café and 日本語 should wrap inside the narrow panel.\n'
              'This is another ordinary line, not ASCII art.  Two spaces are prose.  \n'
              'Third line keeps its hard break.\n\n'
              '- A long list item stays wrappable, with **bold** and `inline code`.')
        lines=self.parse(text)
        self.assertEqual([line[1] for line in lines[:3]],[0,0,0])
        self.assertEqual(lines[1][0],'This is another ordinary line, not ASCII art.  Two spaces are prose.  ')
        self.assertEqual(lines[-1][1],2)
        self.assertTrue(all(line[1]==4 for line in self.parse(text,True)))

    def test_diagram_evidence_preserves_neighbors_without_spreading_to_prose(self):
        diagram='Diagram title\nSource -> Destination\nDiagram footer'
        lines=self.parse('Ordinary prose line.\nAnother prose line.\n  \n'+diagram)
        self.assertEqual([line[1] for line in lines[:2]],[0,0])
        self.assertTrue(all(line[1]==4 for line in lines[-3:]))
        columns=self.parse('Heading\nleft     right\nFooter')
        self.assertTrue(all(line[1]==4 for line in columns))
        two_spaces=self.parse('a  b\nc  d')
        self.assertEqual([line[1] for line in two_spaces],[4,4])
        self.assertEqual([line[0] for line in two_spaces],['a  b','c  d'])

    def test_utf8_links_parentheses_and_file_references(self):
        lines = self.parse('## café 日本語\n[recipe](https://example.com/a_(b)?x=1&y=2#part).\n`/usr/glenda/nueve/a.txt`')
        self.assertEqual(lines[0][0], 'café 日本語')
        self.assertEqual(lines[1][0], 'recipe <https://example.com/a_(b)?x=1&y=2#part>.')
        self.assertIn(8, lines[1][2])
        self.assertEqual(lines[2][0], '/usr/glenda/nueve/a.txt')

    def test_malformed_incomplete_unsupported_and_literal_view(self):
        text = '**open\n[bad](url\n_name_inside_word\n| table | cell |\n~~~c\n  **not bold**'
        lines = self.parse(text)
        self.assertEqual(lines[0][0], '**open')
        self.assertEqual(lines[1][0], '[bad](url')
        self.assertEqual(lines[-1][:2], ('  **not bold**', 3))
        self.assertEqual('\n'.join(x[0] for x in self.parse(text, True)), text)

    def test_host_notice_is_separate_from_assistant(self):
        lines = self.parse('[Nueve experimental]\nRuntime: [{"tool":"guest_write"}]\n\nAssistant:\n# Answer\n\nWeb source attribution (host record; provenance, not fact checking):\n- https://example.com/')
        self.assertEqual([x[1] for x in lines[:3]], [5, 5, 5])
        self.assertEqual(lines[4][:2], ('Answer', 1))
        self.assertEqual([x[1] for x in lines[-2:]], [5, 5])
        # An arbitrary Assistant label does not turn the whole document into an envelope.
        self.assertNotEqual(self.parse('Assistant:\nhello')[0][1], 5)

    def test_raw_bytes_retained_for_large_utf8_response_and_unclosed_fence(self):
        text = '# Title\n' + 'é日本語\n' * 10000 + '```\n  ASCII   art\n'
        lines = self.parse(text)
        self.assertEqual(lines[-1][:2], ('  ASCII   art', 3))
        self.assertEqual(len(lines), 10002)

    def test_animation_sequence_and_every_terminal_outcome(self):
        for outcome in ('success', 'backend failure', 'timeout', 'cancellation', 'disconnect'):
            with self.subTest(outcome=outcome):
                v = View(); self.c.viewinit(ctypes.byref(v))
                self.assertIsNone(self.c.viewtick(ctypes.byref(v)))
                self.assertEqual(self.c.viewupdate(ctypes.byref(v), b'1 Working\n'), 1)
                self.assertEqual([self.c.viewtick(ctypes.byref(v)) for _ in range(4)],
                                 [b'Working.', b'Working..', b'Working...', b'Working.'])
                if outcome == 'cancellation':
                    self.c.viewabandon(ctypes.byref(v))
                    self.assertIsNone(self.c.viewtick(ctypes.byref(v)))
                terminal = b'1 Done\n' if outcome == 'success' else b'1 Error\n'
                self.assertEqual(self.c.viewupdate(ctypes.byref(v), terminal), 1)
                self.assertIsNone(self.c.viewtick(ctypes.byref(v)))
                self.assertEqual(self.c.viewupdate(ctypes.byref(v), b'1 Working\n'), -1)
                self.assertEqual(self.c.viewupdate(ctypes.byref(v), b'2 Working\n'), 1)
                self.assertEqual(self.c.viewtick(ctypes.byref(v)), b'Working.')

    def test_partial_invalid_stale_display_state_never_invents_work(self):
        v = View(); self.c.viewinit(ctypes.byref(v))
        for bad in (b'', b'1', b'1 Working', b'1 Working\nextra', b'-1 Working\n', b'999999999999 Working\n', b'1 Unknown\n'):
            self.assertEqual(self.c.viewupdate(ctypes.byref(v), bad), -1)
            self.assertFalse(v.pending)
        self.c.viewupdate(ctypes.byref(v), b'3 Done\n')
        self.assertEqual(self.c.viewupdate(ctypes.byref(v), b'2 Working\n'), -1)
        self.assertFalse(v.pending)

    def test_build_assets_have_distinct_qids_and_exist(self):
        connection = Connection(Agent(Echo()), None, None)
        paths = [('clone',), ('backends',), *[(name,) for name in ASSETS]]
        qids = [Reader(connection.qid(path)).unpack('BIQ')[2] for path in paths]
        self.assertEqual(len(qids), len(set(qids)))
        for name in ('markdown.c','markdown.h','viewer.c','surface.c','surface.h','viewstate.c','viewstate.h'):
            self.assertTrue(ASSETS[name].is_file())


class SnapshotTests(unittest.TestCase):
    """Run the actual surface writer with POSIX syscall shims, no fake renderer."""
    @classmethod
    def setUpClass(cls):
        cc = shutil.which('cc')
        if not cc:
            raise unittest.SkipTest('host C compiler required')
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        (base/'u.h').write_text('#include <stddef.h>\n#define nil NULL\n')
        (base/'libc.h').write_text(r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdarg.h>
static inline int testfprint(int fd,const char *fmt,...){va_list ap;int n;va_start(ap,fmt);n=vdprintf(fd,fmt,ap);va_end(ap);return n;}
#define OWRITE O_WRONLY
#define OREAD O_RDONLY
#define AEXIST F_OK
#define RFPROC 1
#define RFFDG 2
#define RFNAMEG 4
#define RFNOTEG 8
#define RFNOWAIT 16
#define PNGROUP 2
#define snprint snprintf
#define fprint testfprint
#define print printf
#define getwd getcwd
static inline int create(const char *p,int mode,int perm){return open(p,mode|O_CREAT|O_TRUNC,perm);}
static inline int rfork(int flags){(void)flags;return -1;}
static inline int postnote(int group,int pid,const char *s){(void)group;(void)pid;(void)s;return 0;}
static inline void exits(const char *s){exit(s ? 1 : 0);}
''')
        (base/'driver.c').write_text(r'''
#include <u.h>
#include <libc.h>
#include "surface.h"
void responseviewer(char *d,char *r,char *id,int fd,int parent){(void)d;(void)r;(void)id;(void)fd;(void)parent;}
int main(int argc,char **argv){
 FILE *in;
 char bytes[4096];int n;
 if(argc!=3 && argc!=4)return 2;
 surfacebegin();puts("accepted");fflush(stdout);getchar();
 in=fopen(argv[1],"rb");if(!in)return 3;
 while((n=fread(bytes,1,sizeof bytes,in))>0)surfaceappend(bytes,n);
 fclose(in);surfaceend(strcmp(argv[2],"success") ? argv[2] : NULL);
 if(argc==4){
  surfacebegin();getchar();in=fopen(argv[3],"rb");if(!in)return 3;
  while((n=fread(bytes,1,sizeof bytes,in))>0)surfaceappend(bytes,n);
  fclose(in);surfaceend(NULL);
 }
 return 0;
}
''')
        cls.exe = base/'writer'
        subprocess.run([cc, '-Wall', '-Wextra', '-Werror', '-I', str(base), '-I', str(ROOT/'guest'),
                        str(ROOT/'guest/surface.c'), str(base/'driver.c'), '-o', str(cls.exe)],
                       check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_exact_raw_files_and_pending_terminal_snapshots(self):
        raw = ('# café 日本語\n\n```\n\t  /\\  \n  | x |\n```\n').encode() + b'x'*10000
        for outcome in ('success','backend failure','timeout','cancelled; worker may continue','disconnected'):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                (base/'input').write_bytes(raw)
                process = subprocess.Popen([str(self.exe), str(base/'input'), outcome], cwd=base,
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    self.assertEqual(process.stdout.readline(), b'Gerard> accepted\n')
                    self.assertEqual((base/'view.state').read_bytes(), b'1 Working\n')
                    self.assertEqual((base/'response.1').read_bytes(), b'')
                    _, stderr = process.communicate(b'\n', timeout=5)
                    self.assertEqual(process.returncode, 0, stderr)
                    self.assertEqual((base/'response.1').read_bytes(), raw)
                    self.assertNotIn(b'Working.', (base/'response.1').read_bytes())
                    expected = b'1 Done\n' if outcome == 'success' else b'1 Error\n'
                    self.assertEqual((base/'view.state').read_bytes(), expected)
                    if outcome != 'success':
                        self.assertEqual((base/'error.1').read_text(), outcome)
                finally:
                    if process.poll() is None:
                        process.kill(); process.communicate()

    def test_consecutive_responses_keep_distinct_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            first, second = b'# First\n  art   spacing\n', '# Second\ncafé 日本語\n'.encode()
            (base/'first').write_bytes(first); (base/'second').write_bytes(second)
            process = subprocess.run([str(self.exe), str(base/'first'), 'success', str(base/'second')],
                                     cwd=base, input=b'\n\n', capture_output=True, timeout=5)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual((base/'response.1').read_bytes(), first)
            self.assertEqual((base/'response.2').read_bytes(), second)
            self.assertEqual((base/'view.state').read_bytes(), b'2 Done\n')

    def test_snapshot_write_failure_is_not_reported_as_done(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base/'input').write_bytes(b'x'*262145)
            process = subprocess.run([str(self.exe), str(base/'input'), 'success'], cwd=base,
                                     input=b'\n', capture_output=True, timeout=5)
            self.assertEqual(process.returncode, 0)
            self.assertEqual((base/'view.state').read_bytes(), b'1 Error\n')
            self.assertIn('snapshot failed', (base/'error.1').read_text())
            self.assertLessEqual((base/'response.1').stat().st_size, 262144)
