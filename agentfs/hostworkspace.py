"""Host-selected Linux build workspace; publishes verified binary artifacts over 9P.

The model edits an isolated project copy, never the running service's code.
"""
import asyncio
import json
import os
from pathlib import Path
import shutil
import signal
import time
import uuid
import tempfile
import stat
from .guestfiles import GuestFiles, MAX_ARTIFACT


class HostWorkspace:
    confirmation='host_operation'
    has_status=False
    max_write=512
    max_status=32768

    def __init__(self,root,files,seconds=300,max_jobs=2):
        root=Path(root).resolve()
        if not root.is_dir() or Path(__file__).resolve().is_relative_to(root):
            raise ValueError('host workdir must be an existing isolated directory, not the running Nueve source tree')
        if not files or root==Path(files.root) or Path(files.root).is_relative_to(root):
            raise ValueError('host workdir must be separate from the verified guest mapping')
        if type(seconds) is not int or not 1<=seconds<=3600 or type(max_jobs) is not int or not 1<=max_jobs<=4:
            raise ValueError('host limits require 1..3600 seconds and 1..4 jobs')
        self.root=str(root);self.source=GuestFiles(str(root),'/workspace');self.files=files
        self.seconds=seconds;self.max_jobs=max_jobs;self.jobs={};self.active=set();self.closed=False
        self.mask=tempfile.TemporaryDirectory(prefix="nueve-host-mask-")
        self.bwrap=shutil.which('bwrap')
        if not self.bwrap:raise ValueError('host workspace requires bubblewrap')

    def describe(self):
        description={'description':'Debian build/edit workspace, separate from guest rc and the running server source; publish artifacts into the guest',
                'execution_host':'Debian Linux','cwd':'/workspace','host_path':self.root,
                'guest_source_alias':'/guest (read-only pinned mapping)', 'network':False,
                'scratch':'/tmp is private per job and disappears; use /workspace for cross-job files',
                'programs':{name:bool(shutil.which(name,path='/usr/bin:/bin')) for name in ('python3','gs','ps2pdf','pdfinfo','pdftotext','pdftoppm','cc','make')},
                'write_scope':'/workspace and private /tmp; project copy edits require review before applying to running Nueve',
                'write_semantics':'control_message','read_semantics':'job_status_snapshot',
                'verification':'run exit confirms process success; publication confirms byte identity only, not document content/layout',
                'accepted_formats':['JSON op=run argv=[program,args...] [seconds]','JSON op=status job=ID',
                                    'JSON op=wait job=ID','JSON op=cancel job=ID',
                                    'JSON op=publish source=host-relative-file path=guest-file [overwrite=false]'],
                'examples':[{'message':json.dumps({'op':'run','argv':['python3','-c',"from pathlib import Path;import subprocess;Path('demo.ps').write_text(chr(10).join(['%!PS','/Helvetica findfont 18 scalefont setfont','72 720 moveto (Demo) show','72 690 moveto (Built on Debian.) show','showpage','']));subprocess.run(['ps2pdf','demo.ps','demo.pdf'],check=True)"]})},
                            {'message':json.dumps({'op':'run','argv':['pdftotext','demo.pdf','-']})},
                            {'message':json.dumps({'op':'run','argv':['python3','/guest/make_artifact.py']})},
                            {'message':json.dumps({'op':'publish','source':'demo.pdf','path':'demo.pdf'})}],
                'limits':{'seconds':self.seconds,'global_jobs':self.max_jobs,'output_bytes_per_stream':1024,'artifact_bytes':MAX_ARTIFACT}}

        for example in description['examples']:
            example['message']=json.loads(example['message'])
        return description

    def available(self,scope):return not self.closed

    def snapshot(self,scope):
        values=[j['result'] for j in self.jobs.values() if j['owner']==scope.sid]
        return {'jobs':values[-4:],'reserved_jobs':len(self.active)}

    def argv(self,command,rootfd,guestfd):
        args=[self.bwrap,'--unshare-all','--die-with-parent','--new-session','--clearenv']
        for path in ('/usr','/bin','/lib','/lib64'):
            if Path(path).exists():args+=['--ro-bind',path,path]
        args+=['--proc','/proc','--dev','/dev','--tmpfs','/tmp','--dir','/tmp/home',
               '--bind-fd',str(rootfd),'/workspace','--ro-bind-fd',str(guestfd),'/guest']
        for name in ('.git','.runtime','.aws','.codex','.agents'):
            protected=Path(self.root,name)
            if protected.is_symlink():raise ValueError('protected host-workspace paths cannot be symlinks')
            if protected.exists() and stat.S_ISREG(protected.lstat().st_mode):args+=['--ro-bind','/dev/null','/workspace/'+name]
            else:args+=['--ro-bind',self.mask.name,'/workspace/'+name]
        args+=['--setenv','PATH','/usr/bin:/bin','--setenv','HOME','/tmp/home',
               '--setenv','LANG','C.UTF-8','--setenv','PYTHONNOUSERSITE','1',
               '--setenv','PYTHONDONTWRITEBYTECODE','1','--chdir','/workspace','--remount-ro','/','--cap-drop','ALL','--',*command]
        return args

    async def write_scope(self,scope,message,deadline):
        obj=json.loads(message)
        if not isinstance(obj,dict):raise ValueError('host control requires JSON object')
        op=obj.get('op')
        if op=='run':
            if set(obj)-{'op','argv','seconds'}:raise ValueError('unknown host run fields')
            command=obj.get('argv');seconds=obj.get('seconds',self.seconds)
            if (not isinstance(command,list) or not 1<=len(command)<=32 or
                any(not isinstance(s,str) or '\0' in s for s in command) or not command[0] or
                type(seconds) is not int or not 1<=seconds<=self.seconds):
                raise ValueError('invalid host argv or time limit')
            if len(self.active)>=self.max_jobs:raise ValueError('global host job capacity reached; not queued')
            if len(self.jobs)>=64:
                old=next((key for key in self.jobs if key not in self.active),None)
                if old is None:raise ValueError('host job history capacity reached')
                del self.jobs[old]
            token=uuid.uuid4().hex
            job={'owner':scope.sid,'cancel':False,'result':{'job_id':token,'execution_host':'Debian','state':'accepted','confirmed':False,'program':Path(command[0]).name}}
            self.jobs[token]=job;self.active.add(token)
            job['task']=asyncio.create_task(self._run(scope,job,token,command,seconds))
            return dict(job['result'])
        if op=='publish':
            if set(obj)-{'op','source','path','overwrite'} or 'source' not in obj or 'path' not in obj:
                raise ValueError('publish requires source/path and optional overwrite')
            if self.active:raise ValueError('wait for host jobs to finish before publishing artifacts')
            self.files.assert_live();self.source.assert_live()
            data=await asyncio.to_thread(self.source.read_binary,obj['source'])
            value=await asyncio.to_thread(self.files.publish_binary,obj['path'],data,obj.get('overwrite',False))
            return {'state':'published','confirmed':True,'execution_host':'Debian','source':obj['source'],'bytes_verified':True,'content_verified':False,**value}
        if op not in ('status','wait','cancel') or set(obj)!={'op','job'}:raise ValueError('unknown host operation')
        job=self.jobs.get(obj['job'])
        if job is None or job['owner']!=scope.sid:raise ValueError('host job does not belong to this conversation')
        if op=='cancel':job['cancel']=True
        if op=='wait' and not job['task'].done():
            await asyncio.wait([job['task']],timeout=max(0,min(3,deadline-time.monotonic())))
        return dict(job['result'])

    async def _run(self,scope,job,token,command,seconds):
        proc=None;buffers={'stdout':bytearray(),'stderr':bytearray()};overflow=False;readers=[]
        async def collect(stream,name):
            nonlocal overflow
            while True:
                data=await stream.read(4096)
                if not data:return
                remaining=1024-len(buffers[name]);buffers[name].extend(data[:remaining])
                if len(data)>remaining:overflow=True;return
        try:
            with self.source.pinned_root() as rootfd,self.files.pinned_root() as guestfd:
                proc=await asyncio.create_subprocess_exec(*self.argv(command,rootfd,guestfd),
                    stdin=asyncio.subprocess.DEVNULL,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,
                    env={'PATH':'/usr/bin:/bin'},pass_fds=(rootfd,guestfd),start_new_session=True)
                job['result'].update(state='running',pid=proc.pid)
                readers=[asyncio.create_task(collect(proc.stdout,'stdout')),asyncio.create_task(collect(proc.stderr,'stderr'))]
                end=time.monotonic()+seconds
                while proc.returncode is None:
                    self.source.assert_live();self.files.assert_live()
                    if overflow:raise RuntimeError('host output limit exceeded; job stopped')
                    if self.closed or scope.closed or job['cancel']:raise RuntimeError('host job cancelled; effects not rolled back')
                    if time.monotonic()>=end:raise RuntimeError('host job deadline exceeded')
                    await asyncio.sleep(.025)
                try:await asyncio.wait_for(asyncio.gather(*readers),1)
                except asyncio.TimeoutError:raise RuntimeError('host capture streams stayed open; output incomplete; not retried') from None
                if overflow:raise RuntimeError('host output limit exceeded')
                job['result'].update(state='exited',exit_status=proc.returncode,confirmed=proc.returncode==0)
        except asyncio.CancelledError:
            job['result'].update(state='cancelled',confirmed=False,error='service shutdown; effects not rolled back')
        except Exception as exc:
            job['result'].update(state='error',confirmed=False,error=str(exc)[:512])
        finally:
            if proc and proc.returncode is None:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            # Close our capture ends even if another job was handed a pipe fd.
            # Process.wait alone can otherwise wait for inherited pipe EOF.
            if proc:
                proc._transport.close()
                await proc.wait() # retain capacity until PID namespace teardown actually completes
            for reader in readers:
                if not reader.done():reader.cancel()
            await asyncio.gather(*readers,return_exceptions=True)
            for name,data in buffers.items():job['result'][name]=data.decode('utf-8',errors='replace')
            self.active.discard(token)
            if self.closed and not self.active:self.source.close();self.mask.cleanup()

    def close(self):
        self.closed=True
        if not self.active:self.source.close();self.mask.cleanup()
        for token in list(self.active):self.jobs[token]['cancel']=True


def host_tool_schemas():
    """Ollama convenience bindings; each maps to the same host ctl file."""
    definitions=[
        ('host_run','Run Debian argv in the configured isolated /workspace. No shell is implied. Control is limited to512 bytes: write larger scripts with guest_write and run /guest/script.py. Returns a job ID; use host_job wait for completion.',
         {'argv':{'type':'array','items':{'type':'string'}},'seconds':{'type':'integer'}},['argv']),
        ('host_job','Inspect/wait for or cancel a host job; wait yields after at most 3 seconds.',
         {'job':{'type':'string'},'action':{'type':'string','enum':['status','wait','cancel']}},['job','action']),
        ('host_publish','Publish an existing /workspace binary file into the authorized guest subtree over 9P; verifies byte readback only, not content/layout.',
         {'source':{'type':'string'},'path':{'type':'string'},'overwrite':{'type':'boolean'}},['source','path'])]
    return [{'type':'function','function':{'name':name,'description':description,
            'parameters':{'type':'object','properties':properties,'required':required,'additionalProperties':False}}}
            for name,description,properties,required in definitions]


def host_tool_arguments(name,args):
    if not isinstance(args,dict):raise ValueError('host tool requires object arguments')
    if name=='host_run':
        if set(args)-{'argv','seconds'} or 'argv' not in args:raise ValueError('invalid host_run fields')
        operation={'op':'run',**args}
    elif name=='host_job':
        if set(args)!={'job','action'} or args['action'] not in ('status','wait','cancel'):raise ValueError('invalid host_job fields')
        operation={'op':args['action'],'job':args['job']}
    elif name=='host_publish':
        if set(args)-{'source','path','overwrite'} or not {'source','path'}<=set(args):raise ValueError('invalid host_publish fields')
        operation={'op':'publish',**args}
    else:raise ValueError('unknown host binding')
    return {'path':'resources/host/ctl','message':operation}
