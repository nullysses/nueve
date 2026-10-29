"""Image pixels, binary publishing and sandboxed host jobs; fake inference."""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from agentfs.backends import Ollama
from agentfs.guestfiles import GuestFiles,GuestMountError,MAX_ARTIFACT
from agentfs.hostworkspace import HostWorkspace,host_tool_arguments
from agentfs.policy import Budgets, current_vision
from agentfs.protocol import Agent
from agentfs.resources import ResourceRegistry,ResourceClient
from agentfs.ninep import serve
from tools.p9client import Client


def png(width=1,height=1):
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\0\0\0\0'))+chunk(b'IEND',b'')


class ImageArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'guest';self.root.mkdir()
        self.files=GuestFiles(str(self.root),'/usr/glenda/nueve');self.addCleanup(self.files.close)
        (self.root/'screen.png').write_bytes(png())

    def test_png_metadata_pixels_and_path_boundaries(self):
        image=self.files.read_image('screen.png')
        self.assertEqual(base64.b64decode(image['base64']),png())
        self.assertEqual(image['width'],1);self.assertEqual(image['height'],1)
        self.assertEqual(image['sha256'],hashlib.sha256(png()).hexdigest())
        (self.root/'link.png').symlink_to(self.root/'screen.png')
        for path in ('../screen.png','/etc/passwd','link.png'):
            with self.assertRaises((ValueError,OSError)):self.files.read_image(path)
        for data in (b'not png',png()[:-1],png(8192,8192),png()+b'extra',b'0'*65537):
            (self.root/'bad.png').write_bytes(data)
            with self.assertRaises(ValueError):self.files.read_image('bad.png')

    def test_binary_publish_readback_limits_and_no_implicit_overwrite(self):
        data=b'%PDF-1.4\n'+bytes(range(256))*1024+b'\n%%EOF\n'
        out=self.files.publish_binary('demo.pdf',data)
        self.assertEqual((self.root/'demo.pdf').read_bytes(),data)
        self.assertEqual(out['sha256'],hashlib.sha256(data).hexdigest());self.assertTrue(out['verified'])
        self.assertEqual(self.files.read_binary('demo.pdf'),data)
        with self.assertRaises(FileExistsError):self.files.publish_binary('demo.pdf',b'new')
        for path in ('../outside','/etc/file'):
            with self.assertRaises(ValueError):self.files.publish_binary(path,b'new')
        with self.assertRaises(ValueError):self.files.publish_binary('huge',b'x'*(MAX_ARTIFACT+1))
        with self.assertRaises(ValueError):self.files.execute('guest_read',{'path':'demo.pdf'})

    def test_mount_identity_loss_refuses_image_and_binary_publication(self):
        self.root.rename(self.root.with_name('old'));self.root.mkdir()
        with self.assertRaises(GuestMountError):self.files.read_image('screen.png')
        with self.assertRaises(GuestMountError):self.files.publish_binary('new.pdf',b'new')
        self.assertFalse((self.root/'new.pdf').exists())

    def test_image_tool_delivers_images_separately_and_preserves_history(self):
        backend=Ollama('fake-vision',files=self.files,vision=True)
        messages=[{'role':'user','content':'Inspect screen.png'}];requests=[]
        responses=[{'done':True,'message':{'content':'','tool_calls':[{'function':{'name':'guest_read_image','arguments':{'path':'screen.png'}}}]}},
                   {'done':True,'message':{'content':'Observed black pixel'}}]
        def request(history,timeout):
            requests.append(json.loads(json.dumps(history)));return responses.pop(0)
        with patch.object(backend,'_request',side_effect=request):self.assertEqual(backend.chat(messages),'Observed black pixel')
        tool=requests[-1][-1]
        self.assertEqual(tool['role'],'tool');self.assertEqual(base64.b64decode(tool['images'][0]),png())
        self.assertNotIn('base64',tool['content']);self.assertIn('sha256',tool['content'])
        self.assertEqual(messages,[{'role':'user','content':'Inspect screen.png'}])
        self.assertTrue(backend.capabilities()['vision']['supported'])
        self.assertFalse(Ollama('text').capabilities()['vision']['supported'])

    def test_startup_vision_choice_gates_qwen_image_tool_and_instruction(self):
        backend=Ollama('fake-vision',files=self.files,vision=True)
        requests=[]
        replies=[
            {'done':True,'message':{'content':'','tool_calls':[{'function':{'name':'guest_read_image','arguments':{'path':'screen.png'}}}]}},
            {'done':True,'message':{'content':'image tool correctly unavailable'}},
            {'done':True,'message':{'content':'image input enabled'}},
        ]
        class Response:
            def __init__(self,data):self.data=data
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,_):return self.data
        def open_request(request,timeout):
            requests.append(json.loads(request.data))
            return Response(json.dumps(replies.pop(0)).encode())
        with patch.object(backend.opener,'open',side_effect=open_request):
            token=current_vision.set(False)
            try:backend.chat([{'role':'user','content':'look at screen.png'}])
            finally:current_vision.reset(token)
            token=current_vision.set(True)
            try:backend.chat([{'role':'user','content':'look at screen.png'}])
            finally:current_vision.reset(token)
        # The first off request attempted an unadvertised image call; it got a
        # host error without attaching pixels, then the model returned normally.
        off, rejected_image_call, on = requests
        self.assertNotIn('guest_read_image',[t['function']['name'] for t in off['tools']])
        self.assertIn('visual input is off',off['messages'][0]['content'])
        self.assertIn('disabled for this conversation',rejected_image_call['messages'][-1]['content'])
        self.assertIn('guest_read_image',[t['function']['name'] for t in on['tools']])
        self.assertIn('visual input is on',on['messages'][0]['content'])
        self.assertNotIn('temperature',off['options']);self.assertEqual(on['options']['temperature'],.2)

    def test_incomplete_token_limited_reply_reports_budget_not_permission(self):
        backend=Ollama('vision',files=self.files,vision=True)
        with patch.object(backend,'_request',return_value={'done':True,'done_reason':'length','message':{'content':''}}):
            with self.assertRaisesRegex(RuntimeError,'generated-token budget exhausted'):
                backend.chat([{'role':'user','content':'create'}])

    def test_host_bindings_preserve_model_call_history(self):
        from agentfs.resources import ResourceTools
        resources=ResourceTools()
        backend=Ollama('fake',files=self.files,resources=resources)
        arguments={'argv':['python3','-c',"print('proof')"]}
        call={'function':{'name':'host_run','arguments':arguments}}
        responses=[{'done':True,'message':{'content':'','tool_calls':[call]}},
                   {'done':True,'message':{'content':'Launched; completion not yet known.'}}]
        histories=[]
        def request(history,timeout):
            histories.append(json.loads(json.dumps(history)));return responses.pop(0)
        with patch.object(backend,'_request',side_effect=request),patch.object(resources,'execute',return_value={'confirmed':False,'result':{'state':'accepted','job_id':'abc'}}) as execute:
            backend.chat([{'role':'user','content':'Run the host proof'}])
        self.assertEqual(call['function']['arguments'],arguments)
        assistant=next(m for m in histories[-1] if m.get('tool_calls'))
        self.assertEqual(assistant['tool_calls'][0]['function']['arguments'],arguments)
        self.assertEqual(histories[-1][-1]['tool_name'],'host_run')
        name,args,_=execute.call_args.args
        self.assertEqual(name,'resource_write');self.assertEqual(args['path'],'resources/host/ctl')
        self.assertEqual(json.loads(args['message']),{'op':'run',**arguments})
        self.assertEqual(host_tool_arguments('host_job',{'job':'abc','action':'wait'})['message'],{'op':'wait','job':'abc'})
        self.assertEqual(host_tool_arguments('host_publish',{'source':'a.pdf','path':'a.pdf'})['message']['op'],'publish')
        with self.assertRaises(ValueError):host_tool_arguments('host_run',{'argv':['true'],'host_root':'/'})

    def test_publication_notice_distinguishes_bytes_from_content(self):
        from agentfs.policy import TurnReport
        report=TurnReport('experimental')
        event=report.begin('resource_write',{'path':'resources/host/ctl','message':'{}'})
        value={'state':'published','execution_host':'Debian','path':'/usr/glenda/nueve/demo.pdf',
               'bytes':4,'sha256':'digest','bytes_verified':True,'content_verified':False}
        report.finish(event,{'ok':True,'result':{'state':'done','confirmed':True,'result':value}},True)
        record=report.public()['operations'][0]
        self.assertEqual(record['artifact_path'],value['path']);self.assertEqual(record['sha256'],'digest')
        self.assertEqual(record['host_state'],'published')
        self.assertTrue(record['bytes_verified']);self.assertFalse(record['content_verified'])

    def test_image_budget_errors_do_not_attach_old_image_again(self):
        backend=Ollama('vision',files=self.files,vision=True)
        calls=[{'function':{'name':'guest_read_image','arguments':{'path':'screen.png'}}} for _ in range(5)]
        requests=[];responses=[{'done':True,'message':{'content':'','tool_calls':calls}},{'done':True,'message':{'content':'done'}}]
        def request(history,timeout):requests.append(json.loads(json.dumps(history)));return responses.pop(0)
        with patch.object(backend,'_request',side_effect=request):backend.chat([{'role':'user','content':'inspect'}])
        tools=[m for m in requests[-1] if m['role']=='tool']
        self.assertEqual(sum('images' in m for m in tools),1)
        self.assertFalse(json.loads(tools[-1]['content'])['ok']);self.assertNotIn('images',tools[-1])

    def test_development_project_copy_excludes_secrets_and_preserves_edits(self):
        from tools.session import prepare_host_workspace
        source=Path(self.temp.name)/'source';source.mkdir()
        (source/'app.py').write_text('original')
        (source/'.env').write_text('secret');(source/'.git').mkdir()
        (source/'link').symlink_to(source/'app.py')
        target=Path(self.temp.name)/'copy'
        with patch('tools.session.ROOT',source):
            prepare_host_workspace(target)
            self.assertEqual((target/'app.py').read_text(),'original')
            for name in ('.env','.git','link'):self.assertFalse((target/name).exists())
            (target/'app.py').write_text('model edit');prepare_host_workspace(target)
            self.assertEqual((target/'app.py').read_text(),'model edit')


class HostJobsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if not shutil.which('bwrap'):self.skipTest('bubblewrap required')
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name);self.root=base/'host';self.guest=base/'guest';self.root.mkdir();self.guest.mkdir()
        self.files=GuestFiles(str(self.guest),'/usr/glenda/nueve');self.addCleanup(self.files.close)
        self.host=HostWorkspace(self.root,self.files,seconds=3,max_jobs=1);self.addCleanup(self.host.close)
        self.scope=SimpleNamespace(sid='1',closed=False)

    async def ctl(self,obj,scope=None):return await self.host.write_scope(scope or self.scope,json.dumps(obj),time.monotonic()+5)
    async def terminal(self,result):
        while result['state'] in ('accepted','running'):result=await self.ctl({'op':'wait','job':result['job_id']})
        return result

    async def test_host_build_is_scoped_and_publication_is_binary_verified(self):
        result=await self.terminal(await self.ctl({'op':'run','argv':['python3','-c',"from pathlib import Path;Path('a.pdf').write_bytes(b'%PDF-1.4\\nproof\\n%%EOF\\n');print('built')"]}))
        self.assertEqual(result.get('exit_status'),0,result)
        self.assertEqual(result['stdout'],'built\n');self.assertFalse(self.host.active)
        pub=await self.ctl({'op':'publish','source':'a.pdf','path':'a.pdf'})
        self.assertTrue(pub['confirmed']);self.assertEqual((self.guest/'a.pdf').read_bytes(),(self.root/'a.pdf').read_bytes())
        with self.assertRaises(FileExistsError):await self.ctl({'op':'publish','source':'a.pdf','path':'a.pdf'})
        with self.assertRaises(ValueError):await self.ctl({'op':'publish','source':'../outside','path':'x'})

    async def test_no_credentials_network_or_inherited_root_fds(self):
        script="import os,json;print(os.path.exists('/home/ulises/.codex'));print(os.environ.get('AGENT9_BRAVE_API_KEY'));print([n for n in ['3','4','5','6'] if os.path.exists('/proc/self/fd/'+n)])"
        with patch.dict(os.environ,{'AGENT9_BRAVE_API_KEY':'must-not-inherit'}):
            result=await self.terminal(await self.ctl({'op':'run','argv':['python3','-c',script]}))
        self.assertEqual(result.get('exit_status'),0,result)
        self.assertEqual(result['stdout'],"False\nNone\n[]\n")
        self.assertIn('--unshare-all',self.host.argv(['true'],10,11))
        self.assertNotIn('--share-net',self.host.argv(['true'],10,11))

    async def test_capacity_ownership_cancel_and_output_limits(self):
        active=await self.ctl({'op':'run','argv':['python3','-c','import time;time.sleep(30)']})
        with self.assertRaisesRegex(ValueError,'capacity'):await self.ctl({'op':'run','argv':['true']},SimpleNamespace(sid='2',closed=False))
        with self.assertRaisesRegex(ValueError,'belong'):await self.ctl({'op':'status','job':active['job_id']},SimpleNamespace(sid='2',closed=False))
        await self.ctl({'op':'cancel','job':active['job_id']});result=await self.terminal(active)
        self.assertEqual(result['state'],'error');self.assertFalse(self.host.active)
        result=await self.terminal(await self.ctl({'op':'run','argv':['python3','-c',"print('x'*4096,flush=True);import time;time.sleep(30)"]}))
        self.assertIn('output limit',result['error']);self.assertLessEqual(len(result['stdout'].encode()),1024);self.assertFalse(self.host.active)

    async def test_deadline_and_mount_loss_keep_capacity_until_cleanup(self):
        job=await self.ctl({'op':'run','argv':['python3','-c','import time;time.sleep(30)'],'seconds':1})
        result=await self.terminal(job)
        self.assertIn('deadline',result['error']);self.assertFalse(self.host.active)
        job=await self.ctl({'op':'run','argv':['python3','-c','import time;time.sleep(30)']})
        await asyncio.sleep(.05)
        self.guest.rename(self.guest.with_name('old'));self.guest.mkdir()
        result=await self.terminal(job)
        self.assertIn('mount',result['error']);self.assertFalse(self.host.active)

    async def test_real_9p_resource_is_shared_and_reports_host_scope(self):
        from agentfs.backends import Echo
        agent=Agent(Echo(),resources=ResourceRegistry({'host':self.host}))
        server=await serve(agent,port=0);self.addAsyncCleanup(server.wait_closed);self.addCleanup(server.close)
        client=await asyncio.to_thread(Client,port=server.sockets[0].getsockname()[1]);self.addCleanup(client.close)
        sid=(await asyncio.to_thread(client.get,'clone')).decode().strip()
        resource=ResourceClient(('127.0.0.1',server.sockets[0].getsockname()[1]),sid)
        catalog=await asyncio.to_thread(resource.call,'resource_list',{},time.monotonic()+5)
        self.assertIn('Debian',json.dumps(catalog))
        caps=json.loads(await asyncio.to_thread(client.get,sid+'/capabilities'))
        self.assertTrue(caps['permissions']['host_shell']);self.assertIn('host_workspace',caps)
        start=await asyncio.to_thread(resource.call,'resource_write',{'path':'resources/host/ctl','message':{'op':'run','argv':['python3','-c',"print('wire proof')"]}},time.monotonic()+5)
        job=start['result']['job_id']
        while True:
            result=await asyncio.to_thread(resource.call,'resource_write',{'path':'resources/host/ctl','message':json.dumps({'op':'wait','job':job})},time.monotonic()+5)
            if result['result']['state'] not in ('accepted','running'):break
        self.assertEqual(result['result']['stdout'],'wire proof\n');self.assertTrue(result['confirmed'])

    async def test_fake_codex_uses_same_host_resource_and_publication(self):
        from test_codex import FakeCLI
        from agentfs.codex import Codex
        from agentfs.resources import ResourceTools
        fake=FakeCLI();self.addCleanup(fake.close)
        executable=fake.script('''
            prompt=sys.stdin.read()
            assert "Host build/edit/artifact resource 'host' is configured" in prompt
            config={}
            for i,arg in enumerate(sys.argv[:-1]):
                if arg=='-c' and sys.argv[i+1].startswith('mcp_servers.nueve.'):
                    key,value=sys.argv[i+1].split('=',1);config[key.rsplit('.',1)[1]]=json.loads(value)
            p=subprocess.Popen([config['command'],*config['args']],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
            def rpc(i,method,params):
                p.stdin.write((json.dumps({'jsonrpc':'2.0','id':i,'method':method,'params':params})+'\\n').encode());p.stdin.flush()
                result=json.loads(p.stdout.readline())['result']
                assert not result.get('isError'),result
                return result
            def ctl(i,message):
                result=rpc(i,'tools/call',{'name':'resource_write','arguments':{'path':'resources/host/ctl','message':message}})
                return json.loads(result['content'][0]['text'])
            rpc(1,'initialize',{'protocolVersion':'2025-03-26'})
            job=ctl(2,{'op':'run','argv':['python3','-c',"from pathlib import Path;Path('codex.txt').write_text('host proof')"]})['result']['job_id']
            result=ctl(3,{'op':'wait','job':job})
            assert result['result']['exit_status']==0,result
            result=ctl(4,{'op':'publish','source':'codex.txt','path':'codex.txt'})
            assert result['confirmed'] and result['result']['bytes_verified'],result
            assert not result['result']['content_verified']
            print('Shared host publication completed')
            p.stdin.close();p.wait(timeout=1)
        ''')
        backend=Codex(str(fake.workdir),executable,resources=ResourceTools(),timeout=8)
        agent=Agent(backend,resources=ResourceRegistry({'host':self.host}))
        server=await serve(agent,port=0);self.addAsyncCleanup(server.wait_closed);self.addCleanup(server.close)
        client=await asyncio.to_thread(Client,port=server.sockets[0].getsockname()[1]);self.addCleanup(client.close)
        sid=(await asyncio.to_thread(client.get,'clone')).decode().strip()
        answer=await asyncio.to_thread(client.ask,sid,'Create and publish the proof')
        self.assertIn('Shared host publication completed',answer)
        self.assertEqual((self.guest/'codex.txt').read_text(),'host proof')
        self.assertFalse(self.host.active)
