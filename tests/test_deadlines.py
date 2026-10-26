"""Optional task deadlines; real accounting and fake inference only."""
import asyncio
import io
import json
import math
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agentfs.backends import Echo, Ollama
from agentfs.codex import Codex
from agentfs.protocol import Agent
from agentfs.resource_mcp import serve as mcp_serve
from agentfs.workspace import WorkspaceBroker, WorkspaceConfig


class DeadlineTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_deadline_waits_until_release_and_preserves_capacity(self):
        release = threading.Event()
        class Backend:
            def chat(self, messages):
                release.wait(2)
                return 'finished'
        agent = Agent(Backend(), timeout=0, max_jobs=1)
        session = agent.allocate();session.request = bytearray(b'work')
        agent.submit(session)
        try:
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(agent.result(session), .03)
            self.assertEqual(session.state, 'running')
            self.assertEqual(len(agent.jobs), 1)
            other=agent.allocate();other.request=bytearray(b'other')
            with self.assertRaisesRegex(ValueError, 'busy'):
                agent.submit(other)
            caps = agent.capabilities(session)
            self.assertIsNone(caps['protocol']['timeout_seconds'])
            self.assertFalse(caps['protocol']['deadline_enabled'])
            json.dumps(caps, allow_nan=False)
        finally:
            release.set()
            await asyncio.gather(*agent.jobs)
        self.assertEqual(await agent.result(session), b'finished\n')
        self.assertFalse(agent.jobs)

    async def test_cancel_without_deadline_still_reserves_worker_slot(self):
        release = threading.Event()
        class Backend:
            def chat(self, messages):
                release.wait(2)
                return 'late'
        agent = Agent(Backend(), timeout=0, max_jobs=1)
        session = agent.allocate();session.request=bytearray(b'work');agent.submit(session)
        await asyncio.sleep(.01)
        agent.cancel(session)
        try:
            with self.assertRaisesRegex(ValueError, 'cancelled'):
                await agent.result(session)
            with self.assertRaisesRegex(ValueError, 'busy'):
                agent.submit(session)
        finally:
            release.set();await asyncio.gather(*agent.jobs)
        self.assertFalse(session.history)
        agent.backend=Echo();agent.submit(session)
        self.assertEqual(await agent.result(session),b'work\n')


class BackendDeadlineTests(unittest.TestCase):
    def test_ollama_no_overall_deadline_keeps_finite_inference_io(self):
        backend=Ollama('fake',timeout=0,io_timeout=.25)
        with patch.object(backend,'_request',return_value={'done':True,'message':{'content':'answer'}}) as request:
            self.assertEqual(backend.chat([{'role':'user','content':'hi'}]),'answer')
        self.assertEqual(request.call_args.args[1],.25)
        caps=backend.capabilities()['limits']
        self.assertIsNone(caps['timeout_seconds']);self.assertFalse(caps['deadline_enabled'])
        self.assertEqual(caps['inference_io_timeout_seconds'],.25)
        json.dumps(caps,allow_nan=False)

    def test_invalid_timeout_and_io_values_are_rejected(self):
        for value in (-1,float('nan'),float('inf')):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):Agent(Echo(),timeout=value)
                with self.assertRaises(ValueError):Ollama('fake',timeout=value)
                with tempfile.TemporaryDirectory() as directory:
                    with self.assertRaises(ValueError):Codex(directory,timeout=value)
        for value in (0,-1,float('nan'),float('inf')):
            with self.assertRaises(ValueError):Ollama('fake',io_timeout=value)

    def test_mcp_zero_deadline_retains_call_budget(self):
        class Client:
            def call(self,name,args,deadline):
                self.deadline=deadline
                return {'ok':True}
        client=Client();output=io.BytesIO()
        lines=[{'jsonrpc':'2.0','id':i,'method':'tools/call','params':{'name':'resource_list','arguments':{}}} for i in (1,2)]
        mcp_serve(client,0,io.BytesIO(('\n'.join(json.dumps(x) for x in lines)+'\n').encode()),output,max_calls=1)
        replies=[json.loads(x) for x in output.getvalue().splitlines()]
        self.assertTrue(math.isinf(client.deadline))
        self.assertTrue(replies[1]['result']['isError'])
        self.assertIn('budget',replies[1]['result']['content'][0]['text'])

    def test_plumbing_selection_is_host_bounded_and_frozen(self):
        channel=WorkspaceBroker(WorkspaceConfig('bounded','/work')).channel()
        self.assertFalse(channel.plumbing()['enabled'])
        channel.select_plumbing(True)
        self.assertIn(b'plumbing on\n',channel.config_bytes())
        self.assertEqual(channel.plumbing()['paths'],['/mnt/plumb'])
        with self.assertRaisesRegex(ValueError,'startup'):
            channel.select_plumbing(False)
        disabled=WorkspaceBroker(WorkspaceConfig('bounded','/work',plumbing_policy='disabled')).channel()
        with self.assertRaisesRegex(ValueError,'disabled'):disabled.select_plumbing(True)
        inherited=WorkspaceBroker(WorkspaceConfig('full','/work')).channel()
        self.assertEqual(inherited.plumbing()['selection'],'inherited')
        with self.assertRaisesRegex(ValueError,'inherits'):inherited.select_plumbing(False)
