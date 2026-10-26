"""Startup orchestration checks; no VM, guest mount, or paid inference."""
import asyncio
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from agentfs.backends import Echo
from agentfs.ninep import ASSETS, Connection, serve
from agentfs.protocol import Agent
from tools import session


class StartupTests(unittest.TestCase):
    def test_vm_reuse_requires_matching_disk_and_binary(self):
        disk = Path("/tmp/9front.qcow2")
        argv = session.vm_command(disk)
        self.assertIn("user,model=virtio,hostfwd=tcp:127.0.0.1:1564-:564", argv)
        for command, expected in ((argv, True), (["echo", *argv[1:]], False),
                                  (session.vm_command(Path("/tmp/other.qcow2")), False)):
            with patch.object(session, "processes", return_value=iter([(123, command, Path("/"))])):
                self.assertEqual(session.vm_running(disk), expected)

    def test_setup_reuses_matching_service_without_spawning_or_stopping(self):
        manager = Mock()
        assets = [path.read_bytes() for path in ASSETS.values()]
        with patch.object(session, "reachable", return_value=True), \
             patch.object(session, "read_agent", side_effect=[b"echo\n", *assets]), \
             patch.object(session.os, "kill") as kill:
            session.ensure_setup(manager)
        manager.start.assert_not_called()
        kill.assert_not_called()

    def test_setup_missing_new_client_asset_is_not_reused(self):
        def read(port, name):
            if name == "backends":
                return b"echo\n"
            if name == "viewer.c":
                raise RuntimeError("file does not exist")
            return ASSETS[name].read_bytes()
        with patch.object(session, "reachable", return_value=True), \
             patch.object(session, "read_agent", side_effect=read), \
             patch.object(session, "processes", return_value=iter([])), \
             patch.object(session.os, "kill") as kill:
            with self.assertRaisesRegex(RuntimeError, "Old setup service"):
                session.ensure_setup(Mock())
            kill.assert_not_called()

    def test_setup_will_not_replace_unrelated_or_unidentified_service(self):
        for names, args in ((b"codex\nollama\n", None), (b"echo\n", [])):
            replies = [names] if args is None else [names, b"outdated"]
            with patch.object(session, "reachable", return_value=True), \
                 patch.object(session, "read_agent", side_effect=replies), \
                 patch.object(session, "processes", return_value=iter(args or [])), \
                 patch.object(session.os, "kill") as kill:
                with self.assertRaises(RuntimeError):
                    session.ensure_setup(Mock())
                kill.assert_not_called()

    def test_child_failure_is_reported_before_wait_timeout(self):
        manager = session.Session()
        child = Mock(returncode=9)
        child.poll.return_value = 9
        manager.children["bridge"] = child
        with self.assertRaisesRegex(RuntimeError, "bridge exited.*9"):
            manager.wait(lambda: False, 100, "mount")

    def test_managed_process_cleanup_keeps_vm_alive(self):
        manager = session.Session()
        agent, vm = Mock(), Mock()
        agent.poll.return_value = None
        manager.children = {"qemu": vm, "agent": agent}
        manager.stop()
        agent.terminate.assert_called_once()
        agent.wait.assert_called_once()
        vm.terminate.assert_not_called()

    def test_real_supervised_process_starts_and_stops_without_stale_logs(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(session, "RUNTIME", Path(directory)):
            (Path(directory) / "probe.log").write_text("stale ready message")
            manager = session.Session()
            try:
                proc = manager.start("probe", [sys.executable, "-c", "import time; print('ready', flush=True); time.sleep(30)"])
                manager.wait(lambda: "ready" in (Path(directory) / "probe.log").read_text(), 3, "probe")
                self.assertNotIn("stale", (Path(directory) / "probe.log").read_text())
            finally:
                manager.stop()
            self.assertIsNotNone(proc.poll())


class BootstrapWireTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_asset_is_readable_and_qids_stay_unique(self):
        agent = Agent(Echo())
        server = await serve(agent, port=0)
        try:
            port = server.sockets[0].getsockname()[1]
            content = await asyncio.to_thread(session.read_agent, port, "start.rc")
            self.assertEqual(content, ASSETS["start.rc"].read_bytes())
            self.assertIn(b"/usr/glenda/bin/gerard", content)
            self.assertIn(b"if(! chmod u+wx /usr/glenda/bin/gerard)", content)
            self.assertIn(b"if(! cmp /n/nueve-setup/start.rc /usr/glenda/bin/gerard)", content)
            self.assertNotIn(b"/usr/glenda/bin/nueve", content)
            self.assertIn(b"ip/ipconfig", content)
            connection = Connection(agent, None, None)
            names = connection.children(())
            qids = [connection.qid((name,)) for name in names]
            self.assertEqual(len(qids), len(set(qids)))
        finally:
            server.close()
            await server.wait_closed()
