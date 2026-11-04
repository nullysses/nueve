import os
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from agentfs.codex import Codex
from agentfs.guestfiles import GuestFiles, GuestMountError
from guest_peer import Export
from tools.guest_mount import FileClient


class TransportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "export").mkdir()
        self.peer = Export(self.root)
        self.addCleanup(self.peer.close)
        self.client = FileClient("127.0.0.1", self.peer.port, "export")
        self.addCleanup(self.client.close)

    def test_directory_listing_exceeds_old_limit_over_transport(self):
        names = {f"item-{i:04d}" for i in range(513)}
        for name in names:
            (self.root / "export" / name).touch()
        self.assertEqual(set(self.client.entries("/")), names)
        self.assertEqual(set(self.peer.connections[0]), {self.client.rootfid})

    def test_deep_paths_create_write_stat_read_and_clone_over_wire(self):
        for depth in (16, 17, 32):
            with self.subTest(depth=depth):
                relative = "/".join(f"d{i}" for i in range(depth - 1))
                (self.root / "export" / relative).mkdir(parents=True, exist_ok=True)
                path = relative + "/test"
                self.client.create_file(path)
                fid = self.client.opened(path, 2)
                try:
                    self.assertEqual(self.client.write(fid, b"deep"), 4)
                    self.assertEqual(self.client.read(fid), b"deep")
                finally:
                    self.client.clunk(fid)
                self.assertEqual(self.client.info(path)["length"], 4)
                self.client.resize(path, 2)
                self.assertEqual((self.root / "export" / path).read_bytes(), b"de")
        self.client.clunk(self.client.walk("/"))
        counts = [len(names) for _, _, names in self.peer.walks]
        self.assertIn(16, counts)
        self.assertIn(0, counts)
        self.assertLessEqual(max(counts), 16)
        self.assertEqual(set(self.peer.connections[0]), {self.client.rootfid})

    def test_long_scoped_root_and_failure_cleanup(self):
        names = [f"s{i}" for i in range(20)]
        (self.root / "/".join(names)).mkdir(parents=True)
        scoped = FileClient("127.0.0.1", self.peer.port, "/".join(names))
        self.addCleanup(scoped.close)
        self.assertEqual(scoped.info("/")["name"], "s19")
        # Failure on the second walk: both Rerror (first name missing) and
        # partial Rwalk (one existing name then missing) must clunk the prefix.
        prefix = [f"d{i}" for i in range(17)]
        (self.root / "export" / "/".join(prefix)).mkdir(parents=True)
        for path in (prefix[:16] + ["absent"], prefix + ["absent"]):
            with self.assertRaises(OSError):
                self.client.walk("/".join(path))
            self.assertEqual(set(self.peer.connections[0]), {self.client.rootfid})
            self.assertEqual(self.client.info("/")["name"], "export")


class MountedTests(unittest.TestCase):
    """Real isolated FUSE + real wire peer; no running guest or model needed."""
    def setUp(self):
        if (not Path("/dev/fuse").exists() or not shutil.which("fusermount3")
                or importlib.util.find_spec("fuse") is None):
            self.skipTest("requires /dev/fuse, python3-fuse and fusermount3 (run outside the sandbox)")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.mount = self.base / "mount"
        self.mount.mkdir()
        underlying = os.open(self.mount, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, underlying)
        self.export = self.base / "export"
        self.export.mkdir()
        (self.export / "protected").write_text("GUEST")
        self.peer = Export(self.base)
        self.addCleanup(self.peer.close)
        self.processes = []
        self.addCleanup(self.stop_mounts)
        self.start_mount()
        # Populate the covered host directory without requiring a nonempty
        # mount option in the production bridge.
        fd = os.open("protected", os.O_WRONLY | os.O_CREAT, 0o600, dir_fd=underlying)
        with os.fdopen(fd, "w") as stream:
            stream.write("HOST")
        self.files = GuestFiles(str(self.mount), "/usr/glenda/nueve")
        self.addCleanup(self.files.close)
        self.files.verify_mount()

    def start_mount(self):
        proc = subprocess.Popen([sys.executable, "-m", "tools.guest_mount", str(self.mount),
                                 "--port", str(self.peer.port), "--subtree", "export"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.processes.append(proc)
        deadline = time.monotonic() + 5
        while not os.path.ismount(self.mount):
            if proc.poll() is not None:
                self.fail("test FUSE bridge failed: " + proc.stderr.read().decode())
            if time.monotonic() > deadline:
                self.fail("test FUSE bridge did not mount within 5 seconds")
            time.sleep(.01)

    def detach(self):
        subprocess.run(["fusermount3", "-uz", str(self.mount)], check=True,
                       capture_output=True, timeout=5)

    def stop_mounts(self):
        if os.path.ismount(self.mount):
            self.detach()
        for proc in self.processes:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stderr.close()

    def test_binary_artifact_round_trip_above_text_limit_and_detach(self):
        payload=b'%PDF-1.4\n'+bytes(range(256))*1024+b'\n%%EOF\n'
        result=self.files.publish_binary('large-artifact.pdf',payload)
        self.assertTrue(result['verified'])
        self.assertEqual((self.export/'large-artifact.pdf').read_bytes(),payload)
        self.assertEqual(self.files.read_binary('large-artifact.pdf'),payload)
        self.detach()
        with self.assertRaises(GuestMountError):self.files.publish_binary('host-fallback.pdf',payload)
        self.assertFalse((self.mount/'host-fallback.pdf').exists())

    def test_tools_deep_path_and_detach_refuse_host_fallback(self):
        path = "/".join(f"d{i}" for i in range(31))
        (self.export / path).mkdir(parents=True)
        path += "/file"
        self.files.execute("guest_write", {"path": path, "content": "before"})
        self.files.execute("guest_edit", {"path": path, "old": "before", "new": "after"})
        self.assertEqual(self.files.execute("guest_read", {"path": path}), {"content": "after"})
        self.detach()
        for name, args in (
            ("guest_write", {"path": "new", "content": "bad"}),
            ("guest_write", {"path": "protected", "content": "bad", "overwrite": True}),
            ("guest_edit", {"path": "protected", "old": "HOST", "new": "bad"}),
            ("guest_read", {"path": "protected"}),
            ("guest_mkdir", {"path": "newdir"}),
        ):
            with self.subTest(name=name), self.assertRaises(GuestMountError):
                self.files.execute(name, args)
        self.assertEqual((self.mount / "protected").read_text(), "HOST")
        self.assertFalse((self.mount / "new").exists())
        self.assertFalse((self.mount / "newdir").exists())

    def test_replacement_mount_requires_new_backend(self):
        self.detach()
        (self.mount / "protected").unlink()
        self.start_mount()
        with self.assertRaises(GuestMountError):
            self.files.execute("guest_write", {"path": "new", "content": "bad"})
        replacement = GuestFiles(str(self.mount), "/usr/glenda/nueve")
        self.addCleanup(replacement.close)
        replacement.verify_mount()
        self.assertEqual(replacement.execute("guest_read", {"path": "protected"}), {"content": "GUEST"})
        self.assertFalse((self.export / "new").exists())

    def test_codex_spawn_race_uses_pinned_mount_then_reports_loss(self):
        self.codex_race(before_spawn=True)

    def test_codex_running_process_cannot_fall_back_after_detach(self):
        self.codex_race(before_spawn=False)

    def codex_race(self, before_spawn):
        if not shutil.which("bwrap"):
            self.skipTest("writable Codex integration requires bubblewrap")
        from test_codex import FakeCLI
        fake = FakeCLI()
        self.addCleanup(fake.close)
        executable = fake.script(f'''
            Path({str(self.base / "ready")!r}).write_text(str(os.getpid()))
            while not Path({str(self.base / "continue")!r}).exists():
                time.sleep(.01)
            Path("relative").write_text("guest relative")
            Path({str(self.mount / "protected")!r}).write_text("guest absolute")
            Path({str(self.base / "finished")!r}).write_text("done")
            time.sleep(30)
        ''')
        backend = Codex(str(self.mount), executable, files=self.files, timeout=5)
        spawn = subprocess.Popen
        diagnostics = []
        def race(*args, **kwargs):
            if args[0][0] != sys.executable:
                return spawn(*args, **kwargs)
            if before_spawn:
                # Detach after preflight, before the supervisor exists. bwrap
                # may refuse a detached source; it must never use the host dir.
                self.detach()
            proc = spawn(*args, **kwargs)
            deadline = time.monotonic() + 3
            while not (self.base / "ready").exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.01)
            if not before_spawn:
                self.detach()
            (self.base / "continue").touch()
            while not (self.base / "finished").exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.01)
            if proc.poll() is not None:
                diagnostics.append(proc.stderr.read().decode())
            return proc
        with patch("agentfs.codex.subprocess.Popen", side_effect=race):
            with self.assertRaises(GuestMountError):
                backend.chat([{"role": "user", "content": "test"}])
        self.assertEqual((self.mount / "protected").read_text(), "HOST")
        self.assertFalse((self.mount / "relative").exists())
        if (self.base / "ready").exists():
            pid = int((self.base / "ready").read_text())
            self.assertFalse(Path(f"/proc/{pid}").exists(), "mount-loss cleanup must reap the CLI")
        if before_spawn and not (self.base / "finished").exists():
            self.assertTrue(diagnostics, "namespace setup must fail closed")
        else:
            self.assertTrue((self.base / "finished").exists(), str(diagnostics))
            self.assertEqual((self.export / "relative").read_text(), "guest relative")
            self.assertEqual((self.export / "protected").read_text(), "guest absolute")
