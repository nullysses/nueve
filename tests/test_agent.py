import asyncio
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agentfs.backends import Echo, Ollama
from agentfs.ninep import Reader, pack, serve, string
from agentfs.protocol import Agent
from tools.p9client import Client


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_validation_history_and_reset_staging(self):
        class Remember:
            def chat(self, messages):
                return str(len(messages))
        a = Agent(Remember())
        s = a.allocate()
        for data in (b"", b"\xff", b"a\0b"):
            s.request = bytearray(data)
            with self.assertRaises(ValueError):
                a.submit(s)
        s.request.clear()
        a.stage(s, 0, "hé".encode())
        with self.assertRaises(ValueError):
            a.stage(s, 0, b"overwrite")
        a.submit(s)
        with self.assertRaises(ValueError):
            a.submit(s)
        self.assertEqual(await a.result(s), b"1\n")
        s.request = bytearray(b"follow up")
        a.submit(s)
        self.assertEqual(await a.result(s), b"3\n")

    async def test_timeout_retains_capacity_and_recovers(self):
        class Slow:
            def chat(self, messages):
                time.sleep(.08)
                return "late"
        a = Agent(Slow(), timeout=.01, max_jobs=1)
        s = a.allocate()
        s.request = bytearray(b"hello")
        a.submit(s)
        with self.assertRaisesRegex(ValueError, "deadline"):
            await a.result(s)
        with self.assertRaisesRegex(ValueError, "busy"):
            a.submit(s)
        await asyncio.gather(*a.jobs)
        await asyncio.sleep(0)
        self.assertEqual(s.state, "error")
        a.backend = Echo()
        a.submit(s)
        self.assertEqual(await a.result(s), b"hello\n")

    async def test_cancel_before_start_then_resubmit(self):
        a = Agent(Echo())
        s = a.allocate()
        s.request = bytearray(b"first")
        a.submit(s)
        a.cancel(s)
        with self.assertRaisesRegex(ValueError, "cancelled"):
            await a.result(s)
        s.request = bytearray(b"second")
        a.submit(s)
        self.assertEqual(await a.result(s), b"second\n")

    async def test_cancel_and_session_limit(self):
        a = Agent(Echo(), max_sessions=1)
        s = a.allocate()
        with self.assertRaises(ValueError):
            a.allocate()
        s.request = bytearray(b"hello")
        a.submit(s)
        a.cancel(s)
        with self.assertRaisesRegex(ValueError, "cancelled"):
            await a.result(s)
        a.close(s)
        self.assertNotEqual(a.allocate().id, s.id)


class WireTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.agent = Agent(Echo())
        self.server = await serve(self.agent, port=0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def test_real_wire_roundtrip_and_errors(self):
        def run():
            c = Client(port=self.port)
            try:
                sid = c.get("clone").decode().strip()
                self.assertEqual(c.ask(sid, "ping"), "pong\n")
                self.assertEqual(c.ask(sid, "multiline\nUnicode: ñ 中文"), "multiline\nUnicode: ñ 中文\n")
                self.assertEqual(c.get(sid + "/status"), b"2 done\n")
                self.assertIn(b"#include", c.get("client.c"))
                directory = c.get("")
                self.assertIn(b"clone", directory)
                with self.assertRaises(RuntimeError):
                    c.open("/etc/passwd")
                with self.assertRaises(RuntimeError):
                    c.open(sid + "/response", 1)
                with self.assertRaises(RuntimeError):
                    c.put(sid + "/ctl", b"bogus")
                c.put(sid + "/request", b"\xff", 17)
                with self.assertRaisesRegex(RuntimeError, "UTF-8"):
                    c.put(sid + "/ctl", b"submit")
                self.assertEqual(c.ask(sid, "recovered"), "recovered\n")
                c.put(sid + "/request", ("中文\n" * 2000).encode(), 17)
                c.put(sid + "/ctl", b"submit")
                self.assertEqual(c.get(sid + "/response"), ("中文\n" * 2000).encode())
                c.put(sid + "/ctl", b"reset")
                self.assertEqual(c.get(sid + "/status"), b"4 idle\n")
                c.put(sid + "/ctl", b"close")
            finally:
                c.close()
        await asyncio.to_thread(run)

    async def test_flush_blocked_read_leaves_connection_usable(self):
        class Slow:
            def chat(self, messages):
                time.sleep(.12)
                return "done"
        self.agent.backend = Slow()
        c = await asyncio.to_thread(Client, port=self.port)
        sid = (await asyncio.to_thread(c.get, "clone")).decode().strip()
        await asyncio.to_thread(c.put, sid + "/request", b"hello", 17)
        await asyncio.to_thread(c.put, sid + "/ctl", b"submit")
        fid = await asyncio.to_thread(c.open, sid + "/response")
        oldtag = 60000
        data = pack("IQI", fid, 0, 8192)
        c.sock.sendall(pack("IBH", len(data)+7, 116, oldtag) + data)
        await asyncio.to_thread(c.rpc, 108, pack("H", oldtag))
        self.assertIn(b"running", await asyncio.to_thread(c.get, sid + "/status"))
        self.assertEqual(await asyncio.to_thread(c.get, sid + "/response"), b"done\n")
        await asyncio.to_thread(c.clunk, fid)
        c.close()

    async def test_backend_deadline_and_recovery_on_wire(self):
        class Slow:
            def chat(self, messages):
                time.sleep(.04)
                return "too late"
        self.agent.timeout = .005
        self.agent.backend = Slow()
        def run():
            c = Client(port=self.port)
            try:
                sid = c.get("clone").decode().strip()
                with self.assertRaisesRegex(RuntimeError, "deadline"):
                    c.ask(sid, "hello")
                self.assertEqual(c.get(sid + "/status"), b"1 error\n")
                self.assertIn(b"deadline", c.get(sid + "/error"))
                c.put(sid + "/ctl", b"reset")
                self.assertEqual(c.get(sid + "/status"), b"1 idle\n")
            finally:
                c.close()
        await asyncio.to_thread(run)
        await asyncio.gather(*self.agent.jobs)


class BackendTests(unittest.TestCase):
    def test_ollama_http_payload_and_malformed_response(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"done":true,"message":{"content":"answer"}}' if len(seen) == 1 else b'{"message":42}')
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            b = Ollama("test-qwen", f"http://127.0.0.1:{server.server_port}", .5)
            self.assertEqual(b.chat([{"role": "user", "content": "hi"}]), "answer")
            self.assertEqual(seen[0][0], "/api/chat")
            self.assertFalse(seen[0][1]["stream"])
            self.assertEqual(seen[0][1]["model"], "test-qwen")
            with self.assertRaisesRegex(RuntimeError, "Ollama failure"):
                b.chat([])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_connection_failure_is_bounded(self):
        import socket
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        with self.assertRaisesRegex(RuntimeError, "Ollama failure"):
            Ollama("missing", f"http://127.0.0.1:{port}", .1).chat([])


if __name__ == "__main__":
    unittest.main()
