"""Fake guest executors over real 9P; no GUI, model credentials or inference."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from agentfs import windows
from agentfs.backends import Echo, Ollama
from agentfs.guestfiles import GuestFiles
from agentfs.ninep import Connection, serve
from agentfs.protocol import Agent
from tools.p9client import Client


def call(name, **args):
    return {"done": True, "message": {"tool_calls": [{"function": {"name": name, "arguments": args}}]}}


class WindowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.files = GuestFiles(str(self.root), "/usr/glenda/nueve")
        self.tools = windows.WindowTools(self.files)
        self.broker = windows.WindowBroker()
        self.channel = self.broker.channel()
        self.owner = object()
        self.channel.claim(self.owner)

    async def asyncTearDown(self):
        self.channel.close()
        self.files.close()
        self.tmp.cleanup()

    async def execute(self, name="window_open", args=None, channel=None, deadline=None):
        token = windows.current_window.set((channel or self.channel, asyncio.get_running_loop()))
        try:
            return await asyncio.to_thread(self.tools.execute, name, args or {}, deadline or time.monotonic()+2)
        finally:
            windows.current_window.reset(token)

    async def receive(self, channel=None, owner=None):
        data = await asyncio.wait_for((channel or self.channel).read(owner or self.owner), 1)
        version, token, operation, width, height, size = data[:128].decode().split()
        self.assertEqual(version, "v1")
        self.assertEqual(int(size), len(data)-128)
        return token, operation, int(width), int(height), data[128:]

    async def test_creation_requires_matching_acknowledgment(self):
        task = asyncio.create_task(self.execute(args={"width": 500, "height": 350}))
        token, op, width, height, text = await self.receive()
        self.assertEqual((op, width, height, text), ("open", 500, 350, b""))
        self.assertFalse(task.done())
        for ack in (b"bad ok 4", f"{token} ok unknown".encode(), f"{token} maybe 4".encode()):
            with self.assertRaises(ValueError):
                self.channel.acknowledge(self.owner, ack)
            self.assertFalse(task.done())
        self.channel.acknowledge(self.owner, f"{token} ok 42".encode())
        self.assertEqual(await task, {"created": True, "window_id": 42})
        self.assertEqual(self.broker.active, 0)
        with self.assertRaises(ValueError):
            self.channel.acknowledge(self.owner, f"{token} ok 42".encode())

    async def test_file_snapshot_preserves_bytes_and_file(self):
        content = "avocado, lime, salt\n¡Buen provecho!\n"
        path = self.root / "recipe.txt"
        path.write_text(content)
        task = asyncio.create_task(self.execute("window_show_file", {"path": "/usr/glenda/nueve/recipe.txt"}))
        token, op, _, _, data = await self.receive()
        self.assertEqual((op, data), ("show", content.encode()))
        self.channel.acknowledge(self.owner, f"{token} ok 2".encode())
        await task
        self.assertEqual(path.read_text(), content)

    async def test_reject_arguments_paths_links_binary_and_oversize(self):
        (self.root / "binary").write_bytes(b"binary\0text")
        (self.root / "large").write_bytes(b"x" * 65537)
        os.symlink("/etc/passwd", self.root / "link")
        os.symlink("/etc", self.root / "linked-dir")
        for name, args in [
            ("window_open", {"width": True}), ("window_open", {"width": 159}),
            ("window_open", {"height": 1201}), ("window_open", {"command": "rm file"}),
            ("window_open", {"width": "500"}), ("window_show_file", {}),
            *[("window_show_file", {"path": path}) for path in
              ("../outside", "/etc/passwd", "link", "linked-dir/passwd", "binary", "large", ".")],
        ]:
            with self.subTest(name=name, args=args), self.assertRaises((ValueError, OSError)):
                await self.execute(name, args)
        self.assertEqual(self.broker.active, 0)
        self.assertIsNone(self.channel.pending)
        with self.assertRaisesRegex(ValueError, "deadline"):
            await self.execute(deadline=time.monotonic()-1)

    async def test_disabled_or_missing_executor_and_disconnect_recovery(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            await asyncio.to_thread(self.tools.execute, "window_open", {}, time.monotonic()+1)
        task = asyncio.create_task(self.execute())
        await self.receive()
        self.channel.disconnect(self.owner)
        with self.assertRaisesRegex(ValueError, "disconnected"):
            await task
        self.assertEqual(self.broker.active, 0)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            await self.execute()
        self.owner = object()
        self.channel.claim(self.owner)
        task = asyncio.create_task(self.execute())
        token, *_ = await self.receive()
        self.channel.acknowledge(self.owner, f"{token} ok 3".encode())
        await task

    async def test_guest_error_then_repeated_request(self):
        first = asyncio.create_task(self.execute())
        token, *_ = await self.receive()
        self.channel.acknowledge(self.owner, f"{token} error rio allocation failed".encode())
        with self.assertRaisesRegex(ValueError, "allocation failed"):
            await first
        second = asyncio.create_task(self.execute())
        new_token, *_ = await self.receive()
        self.assertNotEqual(token, new_token)
        self.channel.acknowledge(self.owner, f"{new_token} ok 4".encode())
        await second
        # Human closing that window needs no host state update: no window registry.
        third = asyncio.create_task(self.execute())
        new_token, *_ = await self.receive()
        self.channel.acknowledge(self.owner, f"{new_token} ok 5".encode())
        await third

    async def test_timeout_invalidates_lease_and_drops_stale_work(self):
        with patch.object(windows, "MAX_SECONDS", .03):
            task = asyncio.create_task(self.execute())
            token, *_ = await self.receive()
            with self.assertRaisesRegex(ValueError, "outcome unknown"):
                await task
        self.assertIsNone(self.channel.owner)
        self.assertIsNone(self.channel.pending)
        self.assertEqual(self.broker.active, 0)
        with self.assertRaises(ValueError):
            self.channel.acknowledge(self.owner, f"{token} ok 1".encode())
        self.channel.claim(self.owner)
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(self.channel.read(self.owner), .02)

    async def test_channel_shutdown_cancellation_releases_capacity_and_lease(self):
        task = asyncio.create_task(self.channel.request("open", 0, 0, b"", time.monotonic()+2))
        await self.receive()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.broker.active, 0)
        self.assertIsNone(self.channel.owner)
        self.assertIsNone(self.channel.pending)

    async def test_global_and_per_conversation_capacity(self):
        channels = [self.channel] + [self.broker.channel() for _ in range(4)]
        for channel in channels[1:]:
            channel.claim(self.owner)
        tasks = [asyncio.create_task(self.execute(channel=c)) for c in channels[:4]]
        packets = [await self.receive(c) for c in channels[:4]]
        self.assertEqual(self.broker.active, 4)
        for channel in (channels[0], channels[4]):
            with self.assertRaisesRegex(ValueError, "capacity"):
                await self.execute(channel=channel)
        for channel, packet in zip(channels, packets):
            channel.acknowledge(self.owner, f"{packet[0]} ok 1".encode())
        await asyncio.gather(*tasks)
        self.assertEqual(self.broker.active, 0)

    async def test_web_guard_and_tool_call_budget(self):
        backend = Ollama("fake", web=object(), windows=self.tools)
        with patch.object(backend, "web") as web:
            web.instructions.return_value = "untrusted web"
            web.execute.return_value = {"results": []}
            replies = [call("web_search", query="test"), call("window_open"),
                       {"done": True, "message": {"content": "Cannot open after web."}}]
            with patch.object(backend, "_request", side_effect=replies) as request, \
                 patch.object(self.tools, "execute") as execute:
                await asyncio.to_thread(backend.chat, [])
                execute.assert_not_called()
                history = request.call_args[0][0]
                self.assertIn("blocked after web", history[-1]["content"])
        reply = call("window_open")
        reply["message"]["tool_calls"] *= 17
        backend.web = None
        with patch.object(backend, "_request", return_value=reply):
            with self.assertRaisesRegex(RuntimeError, "16-call"):
                await asyncio.to_thread(backend.chat, [])


class WindowWireTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tools = windows.WindowTools()
        self.backend = Ollama("fake", windows=self.tools)
        self.agent = Agent(self.backend, enable_windows=True, max_jobs=1)
        self.server = await serve(self.agent, port=0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.client = await asyncio.to_thread(Client, port=self.port, timeout=2)
        self.sid = (await asyncio.to_thread(self.client.get, "clone")).decode().strip()
        self.executor = await asyncio.to_thread(Client, port=self.port, timeout=2)
        self.fid = await asyncio.to_thread(self.executor.open, self.sid + "/windows", 2)

    async def asyncTearDown(self):
        self.client.close()
        self.executor.close()
        self.agent.close(self.agent.get(self.sid))
        self.server.close()
        await self.server.wait_closed()
        await asyncio.sleep(.02)

    async def packet(self):
        data = await asyncio.to_thread(self.executor.read, self.fid, 0, 128)
        self.assertEqual(len(data), 128)
        return data.decode().split()[1]

    async def test_tool_dispatch_real_wire_ack_and_isolation(self):
        replies = [call("window_open", width=500), {"done": True, "message": {"content": "Opened."}}]
        with patch.object(self.backend, "_request", side_effect=replies) as request:
            task = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, "Open a window"))
            token = await self.packet()
            self.assertFalse(task.done())
            other = self.agent.allocate()
            self.assertIsNone(other.windows.pending)
            duplicate = await asyncio.to_thread(Client, port=self.port, timeout=2)
            try:
                with self.assertRaisesRegex(RuntimeError, "already registered"):
                    await asyncio.to_thread(duplicate.open, self.sid + "/windows", 2)
            finally:
                duplicate.close()
            await asyncio.to_thread(self.executor.write, self.fid, f"{token} ok 7".encode(), 0)
            self.assertEqual(await task, "Opened.\n")
            result = json.loads(request.call_args[0][0][-1]["content"])
            self.assertEqual(result, {"ok": True, "result": {"created": True, "window_id": 7}})
        self.assertTrue(self.agent.capabilities(self.agent.get(self.sid))["windows"]["executor_connected"])
        connection = Connection(self.agent, None, None)
        paths = [(str(s.id), name) for s in self.agent.sessions.values() for name in connection.children((str(s.id),))]
        qids = [connection.qid(path) for path in paths]
        self.assertEqual(len(qids), len(set(qids)))

    async def test_cancel_holds_model_capacity_until_window_ack(self):
        replies = [call("window_open"), {"done": True, "message": {"content": "Opened."}}]
        with patch.object(self.backend, "_request", side_effect=replies):
            await asyncio.to_thread(self.client.put, self.sid + "/request", b"Open", 17)
            await asyncio.to_thread(self.client.put, self.sid + "/ctl", b"submit")
            token = await self.packet()
            session = self.agent.get(self.sid)
            self.agent.cancel(session)
            self.assertEqual(len(self.agent.jobs), 1)
            other = self.agent.allocate()
            self.agent.stage(other, 0, b"Other")
            with self.assertRaisesRegex(ValueError, "busy"):
                self.agent.submit(other)
            await asyncio.to_thread(self.executor.write, self.fid, f"{token} ok 8".encode(), 0)
            await asyncio.gather(*list(self.agent.jobs))
            await asyncio.sleep(0)
            self.assertEqual(len(self.agent.jobs), 0)
            self.assertEqual(session.error, "request cancelled")

    async def test_large_file_packet_offsets_and_ack_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            content = "x" * 65535 + "\n"
            Path(directory, "text").write_text(content)
            files = GuestFiles(directory, "/usr/glenda/nueve")
            self.backend.windows = windows.WindowTools(files)
            replies = [call("window_show_file", path="text"),
                       {"done": True, "message": {"content": "Shown."}}]
            try:
                with patch.object(self.backend, "_request", side_effect=replies):
                    task = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, "Show text"))
                    token = await self.packet()
                    data = b""
                    while len(data) < len(content):
                        chunk = await asyncio.to_thread(self.executor.read, self.fid, 128+len(data), 8192)
                        self.assertTrue(chunk)
                        data += chunk
                    self.assertEqual(data.decode(), content)
                    with self.assertRaisesRegex(RuntimeError, "offset zero"):
                        await asyncio.to_thread(self.executor.write, self.fid, f"{token} ok 9".encode(), 1)
                    await asyncio.to_thread(self.executor.write, self.fid, f"{token} ok 9".encode(), 0)
                    self.assertEqual(await task, "Shown.\n")
                    self.assertEqual(Path(directory, "text").read_text(), content)
            finally:
                files.close()

    async def test_shared_backend_routes_each_conversation_to_its_executor(self):
        tools = self.tools
        class Backend:
            def chat(self, messages):
                return json.dumps(tools.execute("window_open", {}, time.monotonic()+2))
        self.agent.backend = Backend()
        self.agent.max_jobs = 2
        other = self.agent.allocate()
        client = await asyncio.to_thread(Client, port=self.port, timeout=2)
        executor = await asyncio.to_thread(Client, port=self.port, timeout=2)
        try:
            fid = await asyncio.to_thread(executor.open, f"{other.id}/windows", 2)
            a = asyncio.create_task(asyncio.to_thread(self.client.ask, self.sid, "A"))
            b = asyncio.create_task(asyncio.to_thread(client.ask, str(other.id), "B"))
            first = await self.packet()
            second = (await asyncio.to_thread(executor.read, fid, 0, 128)).decode().split()[1]
            self.assertNotEqual(first, second)
            await asyncio.to_thread(executor.write, fid, f"{second} ok 12".encode(), 0)
            await asyncio.to_thread(self.executor.write, self.fid, f"{first} ok 11".encode(), 0)
            self.assertEqual(json.loads(await a)["window_id"], 11)
            self.assertEqual(json.loads(await b)["window_id"], 12)
            self.assertEqual(self.agent.get(self.sid).history[-1]["content"],
                             '{"created": true, "window_id": 11}')
        finally:
            client.close()
            executor.close()
            self.agent.close(other)

    async def test_agent_deadline_retains_capacity_until_window_timeout_cleanup(self):
        self.agent.timeout = .01
        replies = [call("window_open"), {"done": True, "message": {"content": "Outcome unknown."}}]
        with patch.object(windows, "MAX_SECONDS", .1), \
             patch.object(self.backend, "_request", side_effect=replies):
            session = self.agent.get(self.sid)
            self.agent.stage(session, 0, b"Open")
            self.agent.submit(session)
            await self.packet()
            with self.assertRaisesRegex(ValueError, "deadline"):
                await self.agent.result(session)
            self.assertEqual(len(self.agent.jobs), 1)
            self.assertEqual(self.agent.windows.active, 1)
            await asyncio.gather(*list(self.agent.jobs))
            await asyncio.sleep(0)
            self.assertEqual(len(self.agent.jobs), 0)
            self.assertEqual(self.agent.windows.active, 0)
            self.assertIsNone(session.windows.owner)

    async def test_disconnect_and_reset_lifecycle(self):
        session = self.agent.get(self.sid)
        self.agent.reset(session)
        self.assertIsNotNone(session.windows.owner)
        await asyncio.to_thread(self.executor.clunk, self.fid)
        self.assertIsNone(session.windows.owner)
        self.agent.close(session)
        self.assertTrue(session.windows.closed)
        replacement = self.agent.allocate()
        self.assertIsNone(replacement.windows.pending)
        self.assertIsNone(replacement.windows.owner)
        self.sid = str(replacement.id)

    async def test_disabled_server_preserves_echo_and_rejects_executor(self):
        agent = Agent(Echo())
        server = await serve(agent, port=0)
        client = await asyncio.to_thread(Client, port=server.sockets[0].getsockname()[1], timeout=2)
        try:
            sid = (await asyncio.to_thread(client.get, "clone")).decode().strip()
            with self.assertRaisesRegex(RuntimeError, "disabled"):
                await asyncio.to_thread(client.open, sid + "/windows", 2)
            self.assertEqual(await asyncio.to_thread(client.ask, sid, "ping"), "pong\n")
        finally:
            client.close()
            server.close()
            await server.wait_closed()
