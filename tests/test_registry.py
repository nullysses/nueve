"""Milestone 2: fake inference, real state machine and 9P wire exchanges."""
import asyncio
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from agentfs.backends import Echo, Ollama
from agentfs.codex import Codex
from agentfs.guestfiles import GuestFiles
from agentfs.ninep import serve
from agentfs.protocol import Agent
from agentfs.registry import BackendRegistry
from tools.p9client import Client


class Recording:
    def __init__(self, name):
        self.name, self.seen = name, []

    def chat(self, messages):
        self.seen.append(copy.deepcopy(messages))
        return self.name + ":" + messages[-1]["content"]


class Blocking(Recording):
    def __init__(self, name):
        super().__init__(name)
        self.started, self.release = threading.Event(), threading.Event()

    def chat(self, messages):
        self.started.set()
        if not self.release.wait(3):
            raise RuntimeError("test worker not released")
        return super().chat(messages)


def snapshot(s):
    return (s.backend, bytes(s.request), s.response, s.error, s.state,
            s.sequence, copy.deepcopy(s.history), s.writer, s.completion, s.task)


class SelectionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.codex, self.qwen = Recording("codex"), Recording("qwen")
        self.agent = Agent(backends={"codex": self.codex, "ollama": self.qwen}, default_backend="codex")

    async def ask(self, s, prompt):
        s.request = bytearray(prompt.encode())
        self.agent.submit(s)
        return await self.agent.result(s)

    async def test_default_independence_history_and_reset_switch(self):
        a, b = self.agent.allocate(), self.agent.allocate()
        self.assertEqual((a.backend, b.backend), ("codex", "codex"))
        self.agent.select_backend(b, "ollama")
        self.assertEqual(await self.ask(a, "codex secret"), b"codex:codex secret\n")
        self.assertEqual(await self.ask(b, "qwen secret"), b"qwen:qwen secret\n")
        self.assertEqual(await self.ask(a, "followup"), b"codex:followup\n")
        self.assertEqual(len(self.codex.seen[-1]), 3)
        self.assertNotIn("qwen secret", str(self.codex.seen))
        self.assertNotIn("codex secret", str(self.qwen.seen))
        before = snapshot(a)
        with self.assertRaisesRegex(ValueError, "reset"):
            self.agent.select_backend(a, "ollama")
        self.assertEqual(snapshot(a), before)
        self.agent.reset(a)
        self.assertEqual(a.backend, "codex")
        self.assertEqual((a.request, a.response, a.error, a.history, a.state), (b"", b"", "", [], "idle"))
        self.agent.select_backend(a, "ollama")
        await self.ask(a, "fresh")
        self.assertEqual(self.qwen.seen[-1], [{"role": "user", "content": "fresh"}])
        self.assertEqual(b.history[0]["content"], "qwen secret")
        self.assertEqual(self.agent.allocate().backend, "codex")

    async def test_unknown_writer_staged_and_running_rejections_are_atomic(self):
        s = self.agent.allocate()
        for name in ("missing", "/bin/sh", "codex --sandbox danger", "", "CODEX"):
            before = snapshot(s)
            with self.assertRaisesRegex(ValueError, "unknown backend"):
                self.agent.select_backend(s, name)
            self.assertEqual(snapshot(s), before)
        s.writer = object()
        before = snapshot(s)
        with self.assertRaisesRegex(ValueError, "writer"):
            self.agent.select_backend(s, "ollama")
        self.assertEqual(snapshot(s), before)
        s.writer = None
        self.agent.stage(s, 0, b"staged")
        before = snapshot(s)
        with self.assertRaisesRegex(ValueError, "reset"):
            self.agent.select_backend(s, "ollama")
        self.assertEqual(snapshot(s), before)
        self.agent.submit(s)
        before = snapshot(s)
        with self.assertRaisesRegex(ValueError, "busy"):
            self.agent.select_backend(s, "ollama")
        self.assertEqual(snapshot(s), before)
        await self.agent.result(s)

    async def test_capacity_is_global_across_backends_and_cancelled_cleanup(self):
        codex, qwen = Blocking("codex"), Blocking("qwen")
        self.addCleanup(codex.release.set)
        self.addCleanup(qwen.release.set)
        self.agent = Agent(backends={"codex": codex, "ollama": qwen}, default_backend="codex", max_jobs=2)
        a, b, c = (self.agent.allocate() for _ in range(3))
        self.agent.select_backend(b, "ollama")
        for s in (a, b):
            s.request = bytearray(b"first")
            self.agent.submit(s)
        self.assertTrue(await asyncio.to_thread(codex.started.wait, 1))
        self.assertTrue(await asyncio.to_thread(qwen.started.wait, 1))
        self.agent.cancel(a)
        self.agent.reset(a)
        self.assertEqual(a.backend, "codex")
        with self.assertRaisesRegex(ValueError, "cleanup"):
            self.agent.select_backend(a, "ollama")
        self.agent.select_backend(c, "ollama")
        c.request = bytearray(b"new conversation")
        with self.assertRaisesRegex(ValueError, "busy"):
            self.agent.submit(c)
        self.assertEqual(len(self.agent.jobs), 2)
        codex.release.set()
        await asyncio.gather(*a.jobs)
        await asyncio.sleep(0)
        self.assertEqual(len(self.agent.jobs), 1)
        self.agent.select_backend(a, "ollama")
        a.request = bytearray(b"fresh")
        self.agent.submit(a)
        self.assertEqual(len(self.agent.jobs), 2)
        qwen.release.set()
        self.assertEqual(await self.agent.result(a), b"qwen:fresh\n")
        await self.agent.result(b)
        self.assertEqual(a.history[0]["content"], "fresh")
        self.assertEqual(a.state, "done")

    async def test_deadline_cleanup_blocks_switch_and_other_backend_jobs(self):
        slow = Blocking("codex")
        self.addCleanup(slow.release.set)
        agent = Agent(backends={"codex": slow, "ollama": self.qwen}, default_backend="codex",
                      timeout=.02, max_jobs=1)
        s, other = agent.allocate(), agent.allocate()
        s.request = bytearray(b"timeout")
        agent.submit(s)
        with self.assertRaisesRegex(ValueError, "deadline"):
            await agent.result(s)
        agent.reset(s)
        with self.assertRaisesRegex(ValueError, "cleanup"):
            agent.select_backend(s, "ollama")
        agent.select_backend(other, "ollama")
        other.request = bytearray(b"hello")
        with self.assertRaisesRegex(ValueError, "busy"):
            agent.submit(other)
        slow.release.set()
        await asyncio.gather(*agent.jobs)
        await asyncio.sleep(0)
        agent.select_backend(s, "ollama")
        s.request = bytearray(b"after cleanup")
        agent.submit(s)
        self.assertEqual(await agent.result(s), b"qwen:after cleanup\n")


class RegistryWireTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.agent = Agent(backends={"codex": Recording("codex"), "ollama": Recording("qwen")},
                           default_backend="ollama")
        self.server = await serve(self.agent, port=0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def test_discovery_switch_history_rejections_reset_and_legacy_turn(self):
        def run():
            c = Client(port=self.port)
            try:
                self.assertEqual(c.get("backends"), b"codex\nollama\n")
                sid, other = (c.get("clone").decode().strip() for _ in range(2))
                backend, caps = sid + "/backend", sid + "/capabilities"
                self.assertEqual(c.get(backend), b"ollama\n")
                self.assertEqual(json.loads(c.get(caps))["name"], "ollama")
                for readonly in ("backends", caps):
                    with self.assertRaisesRegex(RuntimeError, "permission"):
                        c.open(readonly, 1)
                c.put(backend, b"codex\n", 17)
                self.assertEqual(c.get(backend), b"codex\n")
                self.assertEqual(c.get(other + "/backend"), b"ollama\n")
                self.assertEqual(c.ask(sid, "hello"), "codex:hello\n")
                self.assertEqual(c.ask(other, "legacy"), "qwen:legacy\n")
                before = {name: c.get(sid + "/" + name) for name in ("backend", "status", "request", "error", "response")}
                for data in (b"ollama", b"missing", b"codex --cd /tmp", b"\xff"):
                    with self.assertRaises(RuntimeError):
                        c.put(backend, data, 17)
                    for name, value in before.items():
                        self.assertEqual(c.get(sid + "/" + name), value)
                c.put(sid + "/ctl", b"reset")
                self.assertEqual(c.get(backend), b"codex\n")
                c.put(backend, b"ollama")
                self.assertEqual(c.ask(sid, "fresh"), "qwen:fresh\n")
                self.assertEqual(json.loads(c.get(caps))["name"], "ollama")
                self.assertIn(b"capabilities", c.get(sid))
            finally:
                c.close()
        await asyncio.to_thread(run)

    async def test_open_writer_cross_connection_and_metadata_snapshots(self):
        def run():
            c, other = Client(port=self.port), Client(port=self.port)
            try:
                sid = c.get("clone").decode().strip()
                caps = c.open(sid + "/capabilities")
                first = c.read(caps, 0, 7)
                writer = c.open(sid + "/request", 17)
                with self.assertRaisesRegex(RuntimeError, "writer"):
                    other.put(sid + "/backend", b"codex")
                c.clunk(writer)
                other.put(sid + "/backend", b"codex")
                captured = first + c.read(caps, len(first))
                self.assertEqual(json.loads(captured)["name"], "ollama")
                self.assertEqual(json.loads(c.get(sid + "/capabilities"))["name"], "codex")
                c.clunk(caps)
                fid = c.open(sid + "/backend", 2)
                with self.assertRaisesRegex(RuntimeError, "offset zero"):
                    c.write(fid, b"ollama", 1)
                with self.assertRaisesRegex(RuntimeError, "1–64 bytes"):
                    c.write(fid, b"x" * 65)
                self.assertEqual(c.get(sid + "/backend"), b"codex\n")
                c.clunk(fid)
                # A disconnected request writer must release the switch guard.
                writer = other.open(sid + "/request", 17)
                other.close()
                return sid
            finally:
                c.close()
                other.close()
        sid = await asyncio.to_thread(run)
        for _ in range(100):
            if self.agent.get(sid).writer is None:
                break
            await asyncio.sleep(.001)
        self.agent.select_backend(self.agent.get(sid), "ollama")


class RegistryMetadataTests(unittest.TestCase):
    def test_capabilities_curated_permissions_and_no_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            files = GuestFiles(directory, "/usr/glenda/nueve")
            self.addCleanup(files.close)
            codex = Codex(directory, executable="private-cli-secret", model="codex-test", files=files)
            qwen = Ollama("qwen-test", url="https://user:secret@private.example/token-secret", files=files)
            agent = Agent(backends={"codex": codex, "ollama": qwen, "echo": Echo()}, default_backend="codex")
            s = agent.allocate()
            c = agent.capabilities(s)
            self.assertEqual(c["model"], "codex-test")
            self.assertEqual(c["writable_scope"], "/usr/glenda/nueve")
            self.assertEqual(c["guest_namespace"]["host_path"], directory)
            self.assertEqual(c["permissions"]["sandbox"], "workspace-write")
            self.assertEqual(c["protocol"]["global_jobs"], 2)
            self.assertEqual(c["limits"]["file_bytes"], 8*1024*1024)
            self.assertNotIn("private-cli-secret", json.dumps(c))
            agent.select_backend(s, "ollama")
            c = agent.capabilities(s)
            self.assertEqual(c["model"], "qwen-test")
            self.assertIn("guest_edit", c["operations"])
            self.assertEqual(c["limits"]["path_components"], 32)
            self.assertNotIn("secret", json.dumps(c))
            self.assertNotIn("private", json.dumps(c))
            agent.select_backend(s, "echo")
            self.assertIsNone(agent.capabilities(s)["writable_scope"])
            self.assertEqual(agent.capabilities(s)["operations"], ["chat"])
            readonly = Codex(directory).capabilities()
            self.assertIsNone(readonly["model"])
            self.assertIsNone(readonly["guest_namespace"])
            self.assertEqual(readonly["permissions"]["sandbox"], "read-only")

    def test_registry_validation_and_legacy_default(self):
        for backends, default in (({}, "echo"), ({"bad name": Echo()}, "bad name"),
                                  ({"echo": Echo()}, "absent"),
                                  ({f"b{i}": Echo() for i in range(17)}, "b0")):
            with self.assertRaises(ValueError):
                BackendRegistry(backends, default)
        self.assertEqual(Agent(Echo()).allocate().backend, "echo")


class RegistryStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_multiple_backends_model_options_and_default_compatibility(self):
        from agentfs import __main__ as app
        with tempfile.TemporaryDirectory() as directory:
            for default in ("ollama", "codex"):
                args = ["agentfs", "--backend", default, "--enable-backend", "codex",
                        "--enable-backend", "ollama", "--enable-backend", "echo",
                        "--codex-workdir", directory, "--model", "default-model"]
                with patch.object(sys, "argv", args), patch.dict(os.environ, {}, clear=True), \
                     patch.object(app, "discover_model", return_value="discovered-qwen") as discover, \
                     patch.object(app,"model_features",return_value={"completion","tools"}), patch.object(app, "serve", side_effect=RuntimeError("before listen")) as start:
                    with self.assertRaisesRegex(RuntimeError, "before listen"):
                        await app.main()
                    agent = start.call_args.args[0]
                    self.assertEqual(set(agent.registry.backends), {"codex", "ollama", "echo"})
                    self.assertEqual(agent.allocate().backend, default)
                    self.assertEqual(agent.registry.get(default).model, "default-model")
                    if default == "ollama":
                        self.assertIsNone(agent.registry.get("codex").model)
                        discover.assert_not_called()
                    else:
                        self.assertEqual(agent.registry.get("ollama").model, "discovered-qwen")
                        discover.assert_called_once()
            args += ["--ollama-model", "explicit-qwen", "--codex-model", "explicit-codex"]
            with patch.object(sys, "argv", args), patch.dict(os.environ, {}, clear=True), \
                 patch.object(app, "discover_model") as discover, \
                 patch.object(app,"model_features",return_value={"completion","tools"}), patch.object(app, "serve", side_effect=RuntimeError("before listen")) as start:
                with self.assertRaises(RuntimeError):
                    await app.main()
                agent = start.call_args.args[0]
                self.assertEqual(agent.registry.get("ollama").model, "explicit-qwen")
                self.assertEqual(agent.registry.get("codex").model, "explicit-codex")
                discover.assert_not_called()
