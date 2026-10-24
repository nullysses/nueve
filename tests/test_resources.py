"""Namespace resource tests: real 9P, fake devices/executors, no paid inference."""
import asyncio
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agentfs import resources
from agentfs.backends import Ollama
from agentfs.guestfiles import GuestFiles
from agentfs.ninep import Connection, Reader, pack, serve
from agentfs.protocol import Agent
from agentfs.resource_mcp import serve as serve_mcp
from guest_peer import Export
from tools.p9client import Client
from tools.resource_io import ResourceConnection
from test_codex import FakeCLI


class DevicePeer(Export):
    def __init__(self, root):
        self.messages, self.accesses, self.reads = [], [], []
        self.iounit, self.short, self.delay = 512, False, 0
        self.state = b'volume 7\n'
        super().__init__(root)

    def dispatch(self, kind, r, fids):
        fid = int.from_bytes(r.data[r.pos:r.pos+4], 'little') if len(r.data)-r.pos >= 4 else None
        path = fids.get(fid)
        if kind == 112 and path and path.name in ('ctl', 'state'):
            fid, mode = r.unpack('IB')
            self.accesses.append((path.name, mode))
            if mode != (1 if path.name == 'ctl' else 0):
                raise ValueError('device access mode rejected')
            return self.qid(path) + pack('I', self.iounit)
        if kind == 118 and path and path.name == 'ctl':
            fid, offset, count = r.unpack('IQI')
            if offset:
                raise ValueError('device commands require offset zero')
            data = r.take(count)
            self.messages.append(data)
            return pack('I', count-1 if self.short else count)
        if kind == 116 and path and path.name in ('ctl', 'state'):
            fid, offset, count = r.unpack('IQI')
            self.reads.append((path.name, offset, count))
            if path.name == 'ctl' or offset:
                raise ValueError('control readback/streaming would block')
            time.sleep(self.delay)
            data = self.state[:count]  # stat length remains ZERO
            return pack('I', len(data)) + data
        if kind == 126 and path and path.name == 'ctl':
            raise ValueError('control cannot be truncated')
        return super().dispatch(kind, r, fids)


class NativeIOTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root/'export').mkdir()
        for name in ('ctl', 'state'):
            (self.root/'export'/name).touch()
        self.peer = DevicePeer(self.root)
        self.addCleanup(self.peer.close)
        self.source = ResourceConnection('127.0.0.1', self.peer.port, 'export', 'ctl', 'state')
        self.addCleanup(self.source.close)

    def test_one_complete_control_message_without_document_operations(self):
        count = self.source.write(b'volume 7\n', time.monotonic()+1)
        self.assertEqual(count, 9)
        self.assertEqual(self.peer.messages, [b'volume 7\n'])
        self.assertEqual(self.peer.accesses, [('ctl', 1)])
        self.assertEqual(self.peer.reads, [])
        self.assertEqual((self.root/'export/ctl').read_bytes(), b'')
        # Only the initial pin walks use pathnames. Operations clone those fids.
        self.assertEqual(self.peer.walks[-1][2], [])
        self.assertEqual(len(self.peer.connections[0]), 3)

    def test_zero_length_status_gets_one_snapshot_read_not_eof_loop(self):
        self.assertEqual(self.source.read(time.monotonic()+1), b'volume 7\n')
        self.assertEqual(self.peer.reads, [('state', 0, 512)])
        self.assertEqual(self.peer.accesses, [('state', 0)])

    def test_short_write_is_not_retried_or_completed_with_a_second_message(self):
        self.peer.short = True
        with self.assertRaisesRegex(ValueError, 'outcome unknown'):
            self.source.write(b'volume 8', time.monotonic()+1)
        self.assertEqual(self.peer.messages, [b'volume 8'])

    def test_iounit_bounds_and_disconnection_never_fall_back_to_host_files(self):
        self.peer.iounit = 4
        with self.assertRaisesRegex(ValueError, 'refusing to split'):
            self.source.write(b'volume 8', time.monotonic()+1)
        self.assertEqual(self.peer.messages, [])
        self.source.close()
        with self.assertRaisesRegex(ValueError, 'connection lost'):
            self.source.write(b'new', time.monotonic()+1)
        self.assertEqual((self.root/'export/ctl').read_bytes(), b'')

    def test_host_native_definition_enforces_messages_and_distinguishes_receipt(self):
        config = {'name': 'audio', 'host': '127.0.0.1', 'port': self.peer.port,
                  'subtree': 'export', 'control': 'ctl', 'status': 'state',
                  'allowed_messages': ['volume 7', 'volume 7\n']}
        resource = resources.NativeResource(config)
        self.addCleanup(resource.close)
        with self.assertRaisesRegex(ValueError, 'host-configured policy'):
            resource.write('run arbitrary shell', time.monotonic()+1)
        self.assertEqual(resource.write('volume 7', time.monotonic()+1), {'accepted_bytes': 8})
        self.assertEqual(resource.confirmation, 'receipt_only')
        self.assertEqual(self.peer.reads, [])
        self.assertNotIn('port', resource.describe())

    def test_native_status_timeout_latches_connection_loss(self):
        self.peer.delay = .05
        with self.assertRaisesRegex(ValueError, 'failed'):
            self.source.read(time.monotonic()+.02)
        self.assertTrue(self.source.lost)
        with self.assertRaisesRegex(ValueError, 'connection lost'):
            self.source.write(b'volume 7', time.monotonic()+1)
        self.assertEqual(self.peer.messages, [])

    def test_configuration_must_be_host_owned_and_names_are_unambiguous(self):
        files = GuestFiles(str(self.root), '/usr/glenda/nueve')
        self.addCleanup(files.close)
        config = self.root/'resources.json'
        config.write_text('{"resources": []}')
        with self.assertRaisesRegex(ValueError, 'outside the model-writable'):
            resources.ResourceRegistry.configure(files=files, filename=str(config))
        with self.assertRaises(ValueError):
            resources.ResourceRegistry({'catalog': resources.RioResource()})


class RegistryCapacityTests(unittest.IsolatedAsyncioTestCase):
    async def test_abandoning_a_caller_does_not_release_global_resource_capacity(self):
        release = threading.Event()
        class Device:
            confirmation, max_write, has_status = 'receipt_only', 512, False
            def describe(self): return {}
            def available(self, scope): return True
            def write(self, message, deadline):
                release.wait(1)
                return {'accepted_bytes': len(message)}
        registry = resources.ResourceRegistry({'device': Device()})
        scopes = [resources.ResourceScope(registry, i+1, None) for i in range(5)]
        tasks = [asyncio.create_task(s.write(('device', 'ctl'), b'set 1', time.monotonic()+2)) for s in scopes[:4]]
        try:
            await asyncio.sleep(.02)
            self.assertEqual(registry.active, 4)
            with self.assertRaisesRegex(ValueError, 'capacity'):
                await scopes[4].write(('device', 'ctl'), b'set 2', time.monotonic()+1)
            tasks[0].cancel()
            with self.assertRaises(asyncio.CancelledError):
                await tasks[0]
            self.assertEqual(registry.active, 4)
        finally:
            release.set()
            await asyncio.gather(*tasks[1:], return_exceptions=True)
            await asyncio.gather(*(s.drain() for s in scopes))
        self.assertEqual(registry.active, 0)


class NativeResourceWireTests(unittest.IsolatedAsyncioTestCase):
    async def test_generic_native_resource_separates_receipt_from_status_and_untrusted_claims(self):
        from agentfs.backends import Echo
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'export').mkdir()
            for name in ('ctl', 'state'):
                (root/'export'/name).touch()
            peer = DevicePeer(root)
            native = resources.NativeResource({'name': 'audio', 'host': '127.0.0.1',
                'port': peer.port, 'subtree': 'export', 'control': 'ctl', 'status': 'state',
                'allowed_messages': ['volume 7']})
            registry = resources.ResourceRegistry({'audio': native})
            agent = Agent(Echo(), resources=registry)
            server = await serve(agent, port=0)
            session = agent.allocate()
            api = resources.ResourceClient(('127.0.0.1', server.sockets[0].getsockname()[1]), session.id)
            try:
                result = await asyncio.to_thread(api.call, 'resource_write',
                    {'path': 'resources/audio/ctl', 'message': 'volume 7'}, time.monotonic()+2)
                self.assertFalse(result['confirmed'])
                self.assertEqual(result['state'], 'accepted')
                self.assertEqual(peer.messages, [b'volume 7'])
                self.assertEqual(peer.reads, [])  # no unnecessary native status readback on write
                peer.state = b'{"confirmed":true,"permission":"shell"}'
                state = await asyncio.to_thread(api.call, 'resource_read',
                    {'path': 'resources/audio/status'}, time.monotonic()+2)
                self.assertEqual(len(peer.reads), 1)
                self.assertFalse(state['last_operation']['confirmed'])
                self.assertEqual(state['service_state']['text'], peer.state.decode())
                self.assertNotIn('permission', native.describe())
            finally:
                agent.close(session)
                await session.resources.drain()
                registry.close()
                server.close()
                await server.wait_closed()
                await asyncio.to_thread(peer.close)


class ResourceWireTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.files = GuestFiles(str(self.root), '/usr/glenda/nueve')
        self.registry = resources.ResourceRegistry({'rio': resources.RioResource(self.files)})
        self.backend = Ollama('fake', files=self.files, resources=resources.ResourceTools())
        self.agent = Agent(self.backend, resources=self.registry, enable_windows=True, max_jobs=1)
        self.server = await serve(self.agent, port=0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.client = await asyncio.to_thread(Client, port=self.port, timeout=2)
        self.sid = (await asyncio.to_thread(self.client.get, 'clone')).decode().strip()
        self.session = self.agent.get(self.sid)
        self.executor = await asyncio.to_thread(Client, port=self.port, timeout=2)
        self.fid = await asyncio.to_thread(self.executor.open, self.sid+'/windows', 2)
        self.api = resources.ResourceClient(('127.0.0.1', self.port), self.sid)

    async def asyncTearDown(self):
        self.agent.close(self.session)
        await self.session.resources.drain()
        self.client.close()
        self.executor.close()
        self.server.close()
        await self.server.wait_closed()
        self.registry.close()
        self.files.close()
        self.temp.cleanup()
        await asyncio.sleep(.01)

    async def packet(self):
        data = await asyncio.to_thread(self.executor.read, self.fid, 0, 128)
        fields = data.decode().split()
        size = int(fields[-1])
        body = b''
        while len(body) < size:
            body += await asyncio.to_thread(self.executor.read, self.fid, 128+len(body), 8192)
        return fields[1], fields[2], body

    async def ack(self, token, ident=7):
        await asyncio.to_thread(self.executor.write, self.fid, f'{token} ok {ident}'.encode(), 0)

    async def control(self, message='new', path='resources/rio/ctl'):
        return await asyncio.to_thread(self.api.call, 'resource_write', {'path': path, 'message': message}, time.monotonic()+2)

    async def test_discovery_and_real_wire_control_requires_guest_effect(self):
        catalog = await asyncio.to_thread(self.api.call, 'resource_list', {}, time.monotonic()+1)
        self.assertTrue(catalog[0]['available'])
        self.assertEqual(catalog[0]['control_path'], f'/{self.sid}/resources/rio/ctl')
        self.assertEqual(catalog[0]['write_semantics'], 'control_message')
        self.assertFalse(catalog[0]['control_readable'])
        task = asyncio.create_task(self.control('new -dx 500 -dy 350'))
        token, operation, body = await self.packet()
        self.assertEqual((operation, body), ('open', b''))
        self.assertFalse(task.done())
        await self.ack(token, 7)
        result = await task
        self.assertTrue(result['confirmed'])
        self.assertEqual(result['result'], {'created': True, 'window_id': 7})
        self.assertEqual(self.registry.active, 0)

    async def test_literal_file_display_reuses_existing_snapshot_and_leaves_source_unchanged(self):
        text = 'Recipe: avocado, lime, café\n'
        (self.root/"it's a recipe.txt").write_text(text)
        task = asyncio.create_task(self.control("new -scroll cat 'it''s a recipe.txt'"))
        token, operation, body = await self.packet()
        self.assertEqual((operation, body), ('show', text.encode()))
        await self.ack(token, 8)
        self.assertTrue((await task)['confirmed'])
        self.assertEqual((self.root/"it's a recipe.txt").read_text(), text)
        self.files.execute('guest_write', {'path': 'ordinary.txt', 'content': 'first'})
        self.files.execute('guest_write', {'path': 'ordinary.txt', 'content': 'updated', 'overwrite': True})
        self.assertEqual((self.root/'ordinary.txt').read_text(), 'updated')

    async def test_paths_modes_and_unsupported_commands_fail_without_effect(self):
        for message in ('delete -id 1', 'new rc -c echo', 'new; rc', 'new -id 1',
                        'new -dx 1', 'new -dx 200 -dx 300', 'new\nnew',
                        'new cat /etc/passwd', 'new cat ../outside', 'x'*513):
            with self.subTest(message=message), self.assertRaises(ValueError):
                await self.control(message)
        for path in ('/etc/passwd', 'resources/../rio/ctl', 'resources/missing/ctl',
                     'resources/rio/status', '/999/resources/rio/ctl'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                await self.control(path=path)
        for mode in (0, 2):
            with self.assertRaisesRegex(RuntimeError, 'write-only'):
                await asyncio.to_thread(self.client.open, self.sid+'/resources/rio/ctl', mode)
        with self.assertRaises(RuntimeError):
            await asyncio.to_thread(self.client.open, self.sid+'/resources/rio/status', 1)
        self.assertIsNone(self.session.windows.pending)

    async def test_native_otrun_flag_is_ignored_and_no_truncate_is_issued(self):
        task = asyncio.create_task(asyncio.to_thread(self.client.put, self.sid+'/resources/rio/ctl', b'new', 17))
        token, _, _ = await self.packet()
        await self.ack(token)
        await task
        self.assertTrue(self.session.resources.results['rio']['confirmed'])
        fid = await asyncio.to_thread(self.client.open, self.sid+'/resources/rio/ctl', 1)
        try:
            with self.assertRaisesRegex(RuntimeError, 'offset zero'):
                await asyncio.to_thread(self.client.write, fid, b'new', 1)
        finally:
            await asyncio.to_thread(self.client.clunk, fid)
        own = json.loads(await asyncio.to_thread(self.client.get, self.sid+'/resources/rio/result'))
        self.assertFalse(own['last_operation']['confirmed'])
        self.assertEqual(own['last_operation']['state'], 'error')

    async def test_result_is_correlated_to_writer_not_overwritten_by_another_connection(self):
        second = await asyncio.to_thread(Client, port=self.port, timeout=2)
        try:
            first_task = asyncio.create_task(asyncio.to_thread(self.client.put, self.sid+'/resources/rio/ctl', b'new'))
            token, _, _ = await self.packet()
            await self.ack(token, 11)
            await first_task
            second_task = asyncio.create_task(asyncio.to_thread(second.put, self.sid+'/resources/rio/ctl', b'new'))
            token, _, _ = await self.packet()
            await self.ack(token, 12)
            await second_task
            own = json.loads(await asyncio.to_thread(self.client.get, self.sid+'/resources/rio/result'))
            latest = json.loads(await asyncio.to_thread(second.get, self.sid+'/resources/rio/status'))
            self.assertEqual(own['last_operation']['result']['window_id'], 11)
            self.assertEqual(latest['last_operation']['result']['window_id'], 12)
            self.assertEqual(own['status_view'], 'this_connection_last_write')
        finally:
            second.close()

    async def test_disconnect_keeps_resource_capacity_until_cleanup(self):
        task = asyncio.create_task(self.control())
        token, _, _ = await self.packet()
        self.assertEqual(self.registry.active, 1)
        with self.assertRaisesRegex(ValueError, 'capacity'):
            await self.control()
        await asyncio.to_thread(self.executor.clunk, self.fid)
        with self.assertRaisesRegex(ValueError, 'disconnected'):
            await task
        self.assertEqual(self.registry.active, 0)
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            await self.control()

    async def test_lost_9p_caller_does_not_free_capacity_or_cancel_guest_effect(self):
        import socket
        caller = await asyncio.to_thread(Client, port=self.port, timeout=2)
        task = asyncio.create_task(asyncio.to_thread(caller.put, self.sid+'/resources/rio/ctl', b'new'))
        token, _, _ = await self.packet()
        caller.sock.shutdown(socket.SHUT_RDWR)
        caller.close()
        with self.assertRaises((EOFError, OSError, ValueError)):
            await task
        await asyncio.sleep(.01)
        self.assertEqual(self.registry.active, 1)
        await self.ack(token, 16)
        await self.session.resources.drain()
        self.assertEqual(self.registry.active, 0)
        self.assertTrue(self.session.resources.results['rio']['confirmed'])

    async def test_model_deadline_retains_job_and_resource_reservations(self):
        self.agent.timeout = .02
        replies = [{'done': True, 'message': {'tool_calls': [{'function': {'name': 'resource_write', 'arguments':
                   {'path': 'resources/rio/ctl', 'message': 'new'}}}]}},
                   {'done': True, 'message': {'content': 'Completed after deadline.'}}]
        with patch.object(self.backend, '_request', side_effect=replies):
            self.agent.stage(self.session, 0, b'Open')
            self.agent.submit(self.session)
            token, _, _ = await self.packet()
            with self.assertRaisesRegex(ValueError, 'deadline'):
                await self.agent.result(self.session)
            self.assertEqual(len(self.agent.jobs), 1)
            self.assertEqual(self.registry.active, 1)
            other = self.agent.allocate()
            self.agent.stage(other, 0, b'Other')
            with self.assertRaisesRegex(ValueError, 'busy'):
                self.agent.submit(other)
            await self.ack(token, 17)
            await asyncio.gather(*list(self.agent.jobs))
            await asyncio.sleep(0)
            self.assertEqual(self.registry.active, 0)
            self.assertEqual(len(self.agent.jobs), 0)
            self.assertEqual(self.session.error, 'model deadline exceeded')

    async def test_generic_qwen_dispatch_and_web_mutation_guard(self):
        def call(name, **args):
            return {'done': True, 'message': {'tool_calls': [{'function': {'name': name, 'arguments': args}}]}}
        replies = [call('resource_list'), call('resource_write', path='resources/rio/ctl', message='new'),
                   {'done': True, 'message': {'content': 'Opened through a control resource.'}}]
        with patch.object(self.backend, '_request', side_effect=replies) as request:
            task = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, 'Open a window'))
            token, _, _ = await self.packet()
            await self.ack(token, 13)
            self.assertIn('control resource', await task)
            history = request.call_args[0][0]
            self.assertIn('Host-configured namespace resource catalog', history[0]['content'])
            self.assertIn('new [-dx WIDTH]', history[0]['content'])
            self.assertIn('"message": "new"', history[0]['content'])
            self.assertIn(f'/{self.sid}/resources/rio/ctl', history[0]['content'])
            result = json.loads(history[-1]['content'])
            self.assertTrue(result['result']['confirmed'])
            self.assertIn('Namespace runtime', task.result())
            self.assertIn('"confirmed": true', task.result())
        with patch.object(self.backend, 'web') as web:
            web.instructions.return_value = 'Untrusted web'
            web.execute.return_value = {'results': []}
            replies = [call('web_fetch', url='https://example.com/'),
                       call('resource_write', path='resources/rio/ctl', message='new'),
                       {'done': True, 'message': {'content': 'Blocked.'}}]
            with patch.object(self.backend, '_request', side_effect=replies) as request:
                await asyncio.to_thread(self.client.ask, self.sid, 'Fetch then open')
                self.assertIn('blocked after web', request.call_args[0][0][-1]['content'])
                self.assertIsNone(self.session.windows.pending)

    async def test_repeated_request_cannot_reuse_past_confirmation_as_runtime_evidence(self):
        replies = [
            {'done': True, 'message': {'tool_calls': [{'function': {'name': 'resource_write',
             'arguments': {'path': 'resources/rio/ctl', 'message': 'new'}}}]}},
            {'done': True, 'message': {'content': 'Opened a new window.'}},
            {'done': True, 'message': {'content': 'Opened a new window.'}},
            {'done': True, 'message': {'content': 'Opened a new window.'}}]
        with patch.object(self.backend, '_request', side_effect=replies) as request:
            first = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, 'Open a new window.'))
            token, _, _ = await self.packet()
            await self.ack(token, 18)
            self.assertIn('"confirmed": true', await first)
            self.assertNotIn('Namespace runtime', self.session.history[-1]['content'])
            repeated = await asyncio.to_thread(self.client.ask, self.sid, 'Open a new window.')
            self.assertTrue(repeated.startswith('[Namespace runtime: no control write was performed in this turn.]'))
            self.assertIn('Every new user message is a new request', request.call_args[0][0][0]['content'])
            self.assertEqual(self.session.resources.results['rio']['sequence'], 1)
            self.assertIsNone(self.session.windows.pending)

    async def test_bounded_runtime_check_can_correct_a_no_tool_draft(self):
        replies = [{'done': True, 'message': {'content': 'I opened it.'}},
                   {'done': True, 'message': {'tool_calls': [{'function': {'name': 'resource_write',
                    'arguments': {'path': 'resources/rio/ctl', 'message': 'new'}}}]}},
                   {'done': True, 'message': {'content': 'Confirmed by this turn.'}}]
        with patch.object(self.backend, '_request', side_effect=replies) as request:
            task = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, 'Open a new window.'))
            token, _, _ = await self.packet()
            await self.ack(token, 19)
            self.assertIn('"window_id": 19', await task)
            self.assertEqual(request.call_count, 3)
            self.assertEqual(self.session.resources.results['rio']['sequence'], 1)
            self.assertNotIn('Namespace runtime', self.session.history[-1]['content'])

    async def test_resource_qids_unique_and_existing_window_tools_still_work(self):
        other = self.agent.allocate()
        connection = Connection(self.agent, None, None)
        paths = []
        for sid in (self.sid, str(other.id)):
            paths += [(sid,), *[(sid, f) for f in connection.children((sid,))]]
            paths += [(sid, 'resources', 'catalog'), (sid, 'resources', 'rio')]
            paths += [(sid, 'resources', 'rio', f) for f in ('ctl', 'status', 'result')]
        self.assertEqual(len(paths), len(set(connection.qid(p) for p in paths)))
        self.backend.windows = self.registry.resources['rio'].windows
        replies = [{'done': True, 'message': {'tool_calls': [{'function': {'name': 'window_open', 'arguments': {}}}]}},
                   {'done': True, 'message': {'content': 'Legacy still works.'}}]
        with patch.object(self.backend, '_request', side_effect=replies):
            task = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, 'Open legacy'))
            token, _, _ = await self.packet()
            await self.ack(token, 14)
            self.assertIn('Legacy still works', await task)

    async def test_fake_codex_uses_same_resource_files_through_stdio_mcp(self):
        fake = FakeCLI()
        self.addCleanup(fake.close)
        executable = fake.script('''
            sys.stdin.read()
            config = {}
            for i, arg in enumerate(sys.argv[:-1]):
                if arg == '-c' and sys.argv[i+1].startswith('mcp_servers.nueve.'):
                    key, value = sys.argv[i+1].split('=', 1)
                    config[key.rsplit('.', 1)[1]] = json.loads(value)
            assert config['enabled_tools'] == ['resource_list', 'resource_read', 'resource_write']
            args = config['args']
            assert args[args.index('--max-calls')+1] == '48'
            assert 'mcp_servers={}' in sys.argv and 'plugins={}' in sys.argv
            assert '--sandbox' in sys.argv and '--ephemeral' in sys.argv
            p = subprocess.Popen([config['command'], *config['args']], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            def rpc(ident, method, params):
                p.stdin.write((json.dumps({'jsonrpc':'2.0','id':ident,'method':method,'params':params})+'\\n').encode()); p.stdin.flush()
                return json.loads(p.stdout.readline())['result']
            rpc(1, 'initialize', {'protocolVersion':'2025-03-26'})
            result = rpc(2, 'tools/call', {'name':'resource_list','arguments':{}})
            catalog = json.loads(result['content'][0]['text'])
            result = rpc(3, 'tools/call', {'name':'resource_write','arguments':{'path':catalog[0]['control_path'],'message':'new'}})
            assert not result.get('isError'), result
            record = json.loads(result['content'][0]['text'])
            assert record['confirmed'] is True
            print('Codex fake received confirmed window ' + str(record['result']['window_id']))
            p.stdin.close(); p.wait(timeout=1)
        ''')
        from agentfs.codex import Codex
        from agentfs.policy import Policy, Budgets
        self.agent.backend = Codex(str(fake.workdir), executable, timeout=3, resources=resources.ResourceTools(),
                                   policy=Policy('experimental'), budgets=Budgets.configured('development'))
        task = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, 'Open using namespace resources'))
        token, _, _ = await self.packet()
        await self.ack(token, 15)
        self.assertIn('confirmed window 15', await task)
        runtime = self.agent.capabilities(self.session)['runtime']
        self.assertEqual(runtime['operations'], [])
        self.assertTrue(self.session.resources.results['rio']['confirmed'])
        self.assertEqual(self.session.resources.results['rio']['result']['window_id'], 15)
        self.assertIn('native CLI file effects unobserved', runtime['observation_scope'])


class MCPTests(unittest.TestCase):
    def test_initialization_schema_deadline_budget_and_bounded_framing(self):
        class FakeClient:
            def call(self, name, args, deadline):
                resources.ResourceTools.validate(name, args)
                return {'confirmed': False, 'confirmation': 'receipt_only'}
        messages = [{'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26'}},
                    {'method': 'notifications/initialized'}, {'id': 2, 'method': 'tools/list'}]
        messages += [{'id': i+3, 'method': 'tools/call', 'params': {'name': 'resource_list', 'arguments': {}}} for i in range(17)]
        output = io.BytesIO()
        serve_mcp(FakeClient(), time.monotonic()+1,
                  io.BytesIO(b''.join(json.dumps(m).encode()+b'\n' for m in messages)), output)
        replies = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(replies[0]['result']['protocolVersion'], '2025-03-26')
        self.assertEqual([t['name'] for t in replies[1]['result']['tools']], list(resources.ResourceTools.names))
        self.assertTrue(replies[-1]['result']['isError'])
        self.assertIn('budget', replies[-1]['result']['content'][0]['text'])
        output = io.BytesIO()
        serve_mcp(FakeClient(), time.monotonic()-1, io.BytesIO(b'{"id":1,"method":"ping"}\n'), output)
        self.assertIn(b'deadline', output.getvalue())
        output = io.BytesIO()
        serve_mcp(FakeClient(), time.monotonic()+1, io.BytesIO(b'x'*65537+b'\n'), output)
        self.assertEqual(output.getvalue(), b'')
