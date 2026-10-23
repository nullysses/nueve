import json
import os
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agentfs.backends import Ollama
from agentfs.codex import Codex
from agentfs.guestfiles import GuestFiles, GuestMountError, MAX_FILE
from tools.guest_mount import FileClient, decode_stat
from agentfs.ninep import pack, string


class GuestFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.files = GuestFiles(str(self.root), "/usr/glenda/nueve")
        self.addCleanup(self.files.close)

    def test_directory_replacement_latches_failure_and_preserves_host_files(self):
        old = self.root / "original"
        mapped = self.root / "mapped"
        mapped.mkdir()
        files = GuestFiles(str(mapped), "/usr/glenda/nueve")
        self.addCleanup(files.close)
        mapped.rename(old)
        mapped.mkdir()
        (mapped / "protected").write_text("HOST")
        with self.assertRaises(GuestMountError):
            files.execute("guest_write", {"path": "protected", "content": "bad", "overwrite": True})
        self.assertEqual((mapped / "protected").read_text(), "HOST")
        (mapped / "protected").unlink()
        mapped.rmdir()
        old.rename(mapped)
        with self.assertRaises(GuestMountError):
            files.execute("guest_write", {"path": "new", "content": "bad"})

    def test_pinned_traversal_cannot_fall_back_during_leaf_open(self):
        mapped = self.root / "mapped"
        mapped.mkdir()
        files = GuestFiles(str(mapped), "/usr/glenda/nueve")
        self.addCleanup(files.close)
        original_open = os.open
        def race(path, flags, *args, **kwargs):
            if path == "new" and kwargs.get("dir_fd") is not None:
                mapped.rename(self.root / "detached")
                mapped.mkdir()
            return original_open(path, flags, *args, **kwargs)
        with patch("agentfs.guestfiles.os.open", side_effect=race):
            with self.assertRaises(GuestMountError):
                files.execute("guest_write", {"path": "new", "content": "bad"})
        self.assertFalse((mapped / "new").exists())
        self.assertEqual((self.root / "detached/new").read_bytes(), b"")

    def test_create_edit_read_and_directory(self):
        self.files.execute("guest_mkdir", {"path": "notes"})
        self.files.execute("guest_write", {"path": "notes/test", "content": "hello 中文\n"})
        self.files.execute("guest_edit", {"path": "/usr/glenda/nueve/notes/test", "old": "hello", "new": "hola"})
        self.assertEqual(self.files.execute("guest_read", {"path": "notes/test"}), {"content": "hola 中文\n"})
        self.assertEqual(self.files.execute("guest_list", {}), [{"name": "notes", "directory": True}])
        self.assertEqual((self.root / "notes/test").read_text(), "hola 中文\n")

    def test_escape_symlinks_hardlinks_and_special_files(self):
        (self.root / "link").symlink_to("/etc/passwd")
        (self.root / "directory").symlink_to("/tmp")
        (self.root / "original").write_text("original")
        os.link(self.root / "original", self.root / "hard")
        os.mkfifo(self.root / "fifo")
        for path in ("../outside", "/etc/passwd", "/usr/glenda/nueve-other/file", "link", "directory/outside", "hard", "fifo"):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                self.files.execute("guest_read", {"path": path})

    def test_validation_preserves_existing_data_and_limits(self):
        self.files.execute("guest_write", {"path": "file", "content": "abc abc"})
        for name, args in (
            ("guest_write", {"path": "file", "content": "oops"}),
            ("guest_write", {"path": "file", "content": "x" * (MAX_FILE + 1), "overwrite": True}),
            ("guest_write", {"path": "file", "content": "oops", "overwrite": "yes"}),
            ("guest_edit", {"path": "file", "old": "abc", "new": "bad"}),
            ("guest_edit", {"path": "file", "old": "", "new": "bad"}),
            ("guest_read", {"path": "file", "extra": "bad"}),
            ("shell", {"path": "file"}),
        ):
            with self.subTest(name=name, args=str(args)[:70]), self.assertRaises((ValueError, OSError)):
                self.files.execute(name, args)
        self.assertEqual((self.root / "file").read_text(), "abc abc")
        self.files.execute("guest_write", {"path": "file", "content": "z", "overwrite": True})
        self.assertEqual((self.root / "file").read_text(), "z")
        (self.root / "big").write_bytes(b"x" * (MAX_FILE + 1))
        with self.assertRaisesRegex(ValueError, "limit"):
            self.files.execute("guest_read", {"path": "big"})

    def test_ollama_executes_tools_and_returns_results_to_model(self):
        def response(name, **args):
            return {"done": True, "message": {"role": "assistant", "content": "",
                    "tool_calls": [{"function": {"name": name, "arguments": args}}]}}
        replies = [response("guest_write", path="qwen.txt", content="before"),
                   response("guest_edit", path="qwen.txt", old="before", new="after"),
                   response("guest_read", path="qwen.txt"),
                   {"done": True, "message": {"content": "verified after"}}]
        snapshots = []
        def request(messages, timeout):
            snapshots.append(json.loads(json.dumps(messages)))
            return replies.pop(0)
        backend = Ollama("fake-qwen", files=self.files)
        with patch.object(backend, "_request", side_effect=request):
            self.assertEqual(backend.chat([{"role": "user", "content": "create and edit"}]), "verified after")
        self.assertEqual((self.root / "qwen.txt").read_text(), "after")
        self.assertIn("/usr/glenda/nueve", snapshots[0][0]["content"])
        self.assertEqual(json.loads(snapshots[-1][-1]["content"])["result"]["content"], "after")
        self.assertEqual(len(self.files.schemas()), 5)

    def test_tool_errors_and_loop_bounds(self):
        backend = Ollama("fake", files=self.files)
        response = {"done": True, "message": {"content": "", "tool_calls": [
            {"function": {"name": "guest_write", "arguments": {"path": "../escape", "content": "bad"}}}]}}
        with patch.object(backend, "_request", return_value=response) as request:
            with self.assertRaisesRegex(RuntimeError, "round limit"):
                backend.chat([{"role": "user", "content": "test"}])
        self.assertEqual(request.call_count, 9)
        self.assertFalse(json.loads(request.call_args.args[0][-1]["content"])["ok"])
        response["message"]["tool_calls"] *= 17
        with patch.object(backend, "_request", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "16-call"):
                backend.chat([])

    def test_codex_workspace_mode_instructions_and_native_file_operations(self):
        if not shutil.which("bwrap"):
            self.skipTest("writable Codex integration requires bubblewrap")
        from test_codex import FakeCLI
        fake = FakeCLI()
        self.addCleanup(fake.close)
        files = GuestFiles(str(fake.workdir), "/usr/glenda/nueve")
        self.addCleanup(files.close)
        executable = fake.script('''
            import pty
            master, slave = pty.openpty()
            os.close(master)
            os.close(slave)
            prompt = sys.stdin.read()
            assert "/usr/glenda/nueve" in prompt and os.getcwd() in prompt
            assert sys.argv[sys.argv.index("--sandbox") + 1] == "workspace-write"
            assert "sandbox_workspace_write.exclude_slash_tmp=true" in sys.argv
            Path("codex.txt").write_text("before")
            Path("codex.txt").write_text(Path("codex.txt").read_text().replace("before", "after"))
            print(Path("codex.txt").read_text())
        ''')
        backend = Codex(str(fake.workdir), executable, files=files)
        self.assertEqual(backend.chat([{"role": "user", "content": "edit"}]), "after\n")
        self.assertEqual(files.execute("guest_read", {"path": "codex.txt"}), {"content": "after"})
        with self.assertRaisesRegex(ValueError, "must equal"):
            Codex(str(self.root), executable, files=files)

    def test_codex_missing_namespace_helper_fails_closed(self):
        executable = shutil.which("true")
        backend = Codex(str(self.root), executable, files=self.files)
        which = shutil.which
        with patch("agentfs.codex.shutil.which", side_effect=lambda name: None if name == "bwrap" else which(name)):
            with patch("agentfs.codex.subprocess.Popen") as spawn:
                with self.assertRaisesRegex(RuntimeError, "requires bubblewrap"):
                    backend.chat([])
                spawn.assert_not_called()

    def test_9p_stat_decode_and_path_confinement(self):
        body = pack("HI", 0, 0) + pack("BIQ", 0, 0, 42)
        body += pack("IIIQ", 0o600, 1, 2, 9) + string("test") + string("glenda") * 3
        info = decode_stat(pack("H", len(body)) + body)
        self.assertEqual((info["name"], info["length"], info["qpath"]), ("test", 9, 42))
        for path in ("../x", "/../x", "a/../../x"):
            with self.assertRaises(OSError):
                FileClient.parts(path)

    def test_startup_mount_check_refuses_a_plain_host_directory(self):
        with self.assertRaisesRegex(ValueError, "refusing a local directory"):
            self.files.verify_mount()
