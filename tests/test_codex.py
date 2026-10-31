"""All Codex executions here use temporary fake CLIs, never paid inference."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest.mock import patch

from agentfs.backends import Codex
from agentfs.ninep import serve
from agentfs.protocol import Agent
from agentfs.policy import current_vision
from tools.p9client import Client


class FakeCLI:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nueve codex ")
        self.root = Path(self.temp.name)
        self.workdir = self.root / "working directory"
        self.workdir.mkdir()
        self.executable = self.root / "fake codex"

    def script(self, body):
        self.executable.write_text(
            f"#!{sys.executable}\n"
            "import json, os, signal, subprocess, sys, time\n"
            "from pathlib import Path\n" + textwrap.dedent(body))
        self.executable.chmod(0o700)
        return str(self.executable)

    def backend(self, body, **kwargs):
        return Codex(str(self.workdir), self.script(body), **kwargs)

    def close(self):
        self.temp.cleanup()


@unittest.skipUnless(sys.platform == "linux", "Debian/Linux process cleanup")
class CodexTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeCLI()
        self.addCleanup(self.fake.close)

    def test_no_overall_deadline_keeps_one_shot_output_and_cleanup(self):
        backend=self.fake.backend('sys.stdin.read(); time.sleep(.06); print("finished without deadline")',timeout=0)
        self.assertEqual(backend.chat([{'role':'user','content':'work'}]).strip(),'finished without deadline')
        self.assertIsNone(backend.capabilities()['limits']['timeout_seconds'])
        json.dumps(backend.capabilities(),allow_nan=False)

    def test_output_remains_bounded_without_overall_deadline(self):
        backend=self.fake.backend('sys.stdin.read(); print("x"*1024,flush=True); time.sleep(30)',timeout=0,max_stdout=64)
        before=time.monotonic()
        with self.assertRaisesRegex(RuntimeError,'stdout'):
            backend.chat([{'role':'user','content':'work'}])
        self.assertLess(time.monotonic()-before,3)

    def assert_reaped(self, *pids):
        for pid in pids:
            with self.subTest(pid=pid):
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
                with self.assertRaises(ChildProcessError):
                    os.waitpid(pid, os.WNOHANG)

    def test_final_only_exact_argv_workdir_and_history(self):
        backend = self.fake.backend('''
            prompt = sys.stdin.read()
            with open("invocations.jsonl", "a") as f:
                f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
                                    "prompt": prompt, "pid": os.getpid(),
                                    "sid": os.getsid(0)}) + "\\n")
            print("progress and diagnostics only", file=sys.stderr)
            print("final response: ñ 中文")
        ''', model="test-model; no shell", timeout=2)
        messages = [{"role": "user", "content": "remember café\n--sandbox danger-full-access"},
                    {"role": "assistant", "content": "I remember."},
                    {"role": "user", "content": "$(touch injected); `false` 'quoted'\nWhat was it?"}]
        expected = "final response: ñ 中文\n"
        self.assertEqual(backend.chat(messages), expected)
        self.assertEqual(backend.chat(messages[-1:]), expected)
        records = [json.loads(line) for line in (self.fake.workdir / "invocations.jsonl").read_text().splitlines()]
        for record, context in zip(records, (messages, messages[-1:])):
            self.assertIn("Format final responses for Gerard using Markdown", record["prompt"])
            self.assertIn("ASCII art and spacing-sensitive text in fenced code blocks", record["prompt"])
            self.assertIn("Honor an explicit user request for plain text", record["prompt"])
            self.assertEqual(json.loads(record["prompt"].split("Conversation (JSON):\n", 1)[1]), context)
            self.assertEqual(record["cwd"], str(self.fake.workdir))
            self.assertEqual(record["sid"], record["pid"])
            self.assertEqual(record["argv"], [
                "exec", "--ignore-user-config", "--ephemeral", "--sandbox", "read-only",
                "--cd", str(self.fake.workdir), "--skip-git-repo-check", "--color", "never",
                "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
                "--model", "test-model; no shell", "-"])
        self.assertNotEqual(records[0]["pid"], records[1]["pid"])
        self.assertFalse((self.fake.workdir / "injected").exists())
        self.assert_reaped(*(r["pid"] for r in records))

    def test_startup_vision_choice_controls_codex_view_image_feature(self):
        backend=self.fake.backend('''
            from pathlib import Path
            Path("vision-invocations.jsonl").open("a").write(json.dumps({"argv":sys.argv[1:],"prompt":sys.stdin.read()})+"\\n")
            print("done")
        ''')
        for enabled,flag in ((False,'--disable'),(True,'--enable')):
            token=current_vision.set(enabled)
            try:backend.chat([{'role':'user','content':'inspect the guest capture'}])
            finally:current_vision.reset(token)
        calls=[json.loads(line) for line in (self.fake.workdir/'vision-invocations.jsonl').read_text().splitlines()]
        for call,flag in zip(calls,('--disable','--enable')):
            self.assertEqual(call['argv'][call['argv'].index(flag)+1],'view_image')

    def test_reports_cli_model_without_trusting_answer_text(self):
        backend=self.fake.backend('''
            sys.stderr.write("Codex\\n--------\\nmodel: fixture-model\\n--------\\n")
            print("model: invented-by-assistant")
        ''')
        self.assertIsNone(backend.capabilities()['model'])
        self.assertIn('invented-by-assistant',backend.chat([{'role':'user','content':'hello'}]))
        self.assertEqual(backend.capabilities()['model'],'fixture-model')
        self.assertEqual(backend.capabilities()['model_source'],'CLI startup report')

    def test_missing_cli_and_explicit_workdir(self):
        backend = Codex(str(self.fake.workdir), str(self.fake.root / "missing"))
        with self.assertRaisesRegex(RuntimeError, "CLI not found"):
            backend.chat([])
        for directory in (None, ".", str(self.fake.root / "absent")):
            with self.subTest(directory=directory), self.assertRaisesRegex(ValueError, "explicit existing absolute"):
                Codex(directory)

    def test_nonzero_auth_empty_and_invalid_output(self):
        cases = [
            ('print("authentication required: run codex login", file=sys.stderr); sys.exit(1)', "authentication required"),
            ('print("partial answer"); print("service unavailable", file=sys.stderr); sys.exit(7)', "status 7.*service unavailable"),
            ('print("diagnostics", file=sys.stderr); print("  ")', "empty final response"),
            ('os.write(1, b"\\xff")', "not valid UTF-8"),
        ]
        for body, error in cases:
            with self.subTest(error=error):
                backend = self.fake.backend("sys.stdin.read()\n" + body, timeout=2)
                with self.assertRaisesRegex(RuntimeError, error):
                    backend.chat([{"role": "user", "content": "hi"}])

    def test_timeout_kills_and_reaps_children_and_grandchildren(self):
        # Both descendants ignore SIGTERM. The server must escalate to SIGKILL
        # and reap them; killing only the CLI would leave these alive/zombies.
        grandchild = 'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)'
        child = ("import os,signal,subprocess,sys,time; from pathlib import Path; "
                 "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                 f"p=subprocess.Popen([sys.executable, '-c', {grandchild!r}], start_new_session=True); "
                 "Path('pids').write_text(f'{os.getppid()} {os.getpid()} {p.pid}'); time.sleep(30)")
        backend = self.fake.backend(f'''
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            subprocess.Popen([sys.executable, "-c", {child!r}], start_new_session=True)
            time.sleep(30)
        ''', timeout=1)
        unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
        try:
            start = time.monotonic()
            with self.assertRaisesRegex(RuntimeError, "deadline exceeded"):
                backend.chat([{"role": "user", "content": "timeout"}])
            self.assertLess(time.monotonic() - start, 3)
            pids = list(map(int, (self.fake.workdir / "pids").read_text().split()))
            self.assertEqual(len(pids), 3)
            self.assert_reaped(*pids)
            self.assertIsNone(unrelated.poll())
        finally:
            unrelated.kill()
            unrelated.wait()

    def test_closed_pipes_still_obey_deadline(self):
        backend = self.fake.backend('os.close(0); os.close(1); os.close(2); time.sleep(30)', timeout=.2)
        start = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, "deadline exceeded"):
            backend.chat([{"role": "user", "content": "x" * 100000}])
        self.assertLess(time.monotonic() - start, 2)

    def test_output_limits_kill_and_reap_without_returning_partial_text(self):
        for stream, fd in (("stdout", 1), ("stderr", 2)):
            with self.subTest(stream=stream):
                backend = self.fake.backend(f'''
                    Path("pid").write_text(str(os.getpid()))
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    os.write({fd}, b"x" * 100000)
                    time.sleep(30)
                ''', timeout=2, max_stdout=64, max_stderr=64)
                with self.assertRaisesRegex(RuntimeError, f"{stream} exceeds 64 byte limit"):
                    backend.chat([])
                self.assert_reaped(int((self.fake.workdir / "pid").read_text()))
        backend = self.fake.backend('sys.stdin.read(); os.write(1, b"x" * 64)', max_stdout=64)
        self.assertEqual(backend.chat([]), "x" * 64)

    def test_success_also_cleans_up_detached_helpers_with_inherited_pipes(self):
        backend = self.fake.backend('''
            sys.stdin.read()
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                     start_new_session=True)
            Path("pids").write_text(f"{os.getpid()} {child.pid}")
            print("done")
        ''')
        self.assertEqual(backend.chat([]), "done\n")
        self.assert_reaped(*map(int, (self.fake.workdir / "pids").read_text().split()))


@unittest.skipUnless(sys.platform == "linux", "Debian/Linux process cleanup")
class CodexProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fake = FakeCLI()
        self.addCleanup(self.fake.close)

    async def test_cancel_abandons_result_and_reserves_capacity_until_cleanup(self):
        backend = self.fake.backend('''
            sys.stdin.read()
            Path("started").touch()
            time.sleep(.5)
            print("late answer")
        ''', timeout=2)
        agent = Agent(backend, timeout=3, max_jobs=1)
        session = agent.allocate()
        session.request = bytearray(b"hi")
        agent.submit(session)
        for _ in range(200):
            if (self.fake.workdir / "started").exists():
                break
            await asyncio.sleep(.005)
        self.assertTrue((self.fake.workdir / "started").exists())
        agent.cancel(session)
        with self.assertRaisesRegex(ValueError, "cancelled"):
            await agent.result(session)
        self.assertEqual(len(agent.jobs), 1)
        with self.assertRaisesRegex(ValueError, "busy"):
            agent.submit(session)
        await asyncio.gather(*agent.jobs)
        await asyncio.sleep(0)
        self.assertEqual(len(agent.jobs), 0)
        self.assertEqual(session.history, [])
        self.assertEqual(session.state, "error")
        self.assertEqual(session.error, "request cancelled")

    async def test_codex_success_and_failure_over_existing_9p_protocol(self):
        for body, error in (
            ('sys.stdin.read(); print("final from fake Codex")', None),
            ('sys.stdin.read(); print("authentication required", file=sys.stderr); sys.exit(1)', "authentication required"),
            ('sys.stdin.read(); time.sleep(30)', "deadline"),
        ):
            with self.subTest(error=error):
                agent = Agent(self.fake.backend(body, timeout=.3), timeout=1)
                server = await serve(agent, port=0)
                port = server.sockets[0].getsockname()[1]
                def run():
                    client = Client(port=port)
                    try:
                        sid = client.get("clone").decode().strip()
                        if error:
                            with self.assertRaisesRegex(RuntimeError, error):
                                client.ask(sid, "hi")
                            self.assertEqual(client.get(sid + "/status"), b"1 error\n")
                            self.assertIn(error.encode(), client.get(sid + "/error"))
                        else:
                            self.assertEqual(client.ask(sid, "hi"), "final from fake Codex\n")
                            self.assertEqual(client.get(sid + "/status"), b"1 done\n")
                    finally:
                        client.close()
                try:
                    await asyncio.to_thread(run)
                finally:
                    server.close()
                    await server.wait_closed()
                    await asyncio.gather(*agent.jobs)


class StartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_backend_selection_preserves_defaults_and_requires_codex_workdir(self):
        from agentfs import __main__ as app
        # Stop before binding a port or invoking a backend.
        for backend, expected in (("codex", "codex"), ("ollama", "ollama"), ("echo", "echo")):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as workdir:
                args = ["agentfs", "--backend", backend, "--codex-workdir", workdir]
                with patch.object(sys, "argv", args), patch.dict(os.environ, {}, clear=True), \
                     patch.object(app, "discover_model", return_value="installed-qwen") as discover, \
                     patch.object(app,"model_features",return_value={"completion","tools"}), patch.object(app, "serve", side_effect=RuntimeError("before listen")) as serve_mock:
                    with self.assertRaisesRegex(RuntimeError, "before listen"):
                        await app.main()
                    self.assertEqual(type(serve_mock.call_args.args[0].backend).__name__.lower(), expected)
                    self.assertEqual(discover.call_count, int(backend == "ollama"))
        with patch.object(sys, "argv", ["agentfs", "--backend", "codex"]), \
             patch.dict(os.environ, {}, clear=True), patch("sys.stderr"), self.assertRaises(SystemExit) as exc:
            await app.main()
        self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
