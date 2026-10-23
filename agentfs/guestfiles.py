"""Bounded text tools over one explicitly mapped guest directory."""
from contextlib import contextmanager
import os
from pathlib import Path, PurePosixPath
import stat
import threading

MAX_FILE = 65536
MAX_ENTRIES = 128


class GuestFiles:
    def __init__(self, root, guest_path):
        if not root or not Path(root).is_absolute() or not Path(root).is_dir():
            raise ValueError("guest root must be an existing absolute host mount path")
        guest = PurePosixPath(guest_path or "")
        if not guest.is_absolute() or str(guest) == "/" or ".." in guest.parts:
            raise ValueError("guest path must name an explicit absolute guest subtree, not /")
        self.root, self.guest_path = str(Path(root).resolve()), str(guest)
        self.lock = threading.RLock()

    def verify_mount(self):
        """Refuse a plain local directory if an export/mount has not started."""
        selected = None
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            left, right = line.split(" - ", 1)
            mount = left.split()[4]
            for escape, char in ((r"\040", " "), (r"\011", "\t"), (r"\012", "\n"), (r"\134", "\\")):
                mount = mount.replace(escape, char)
            if self.root == mount or self.root.startswith(mount.rstrip("/") + "/"):
                if selected is None or len(mount) > len(selected[0]):
                    selected = mount, right.split()[:2]
        if not selected or not (selected[1][0] == "9p" or selected[1] == ["fuse", "nueve9p"]):
            raise ValueError("guest root must be on a mounted 9p or nueve9p filesystem; refusing a local directory")
        if os.statvfs(self.root).f_flag & os.ST_RDONLY:
            raise ValueError("guest filesystem is mounted read-only")

    def instructions(self, codex=False):
        tools = ("Only your native shell/file tools are available; there are no guest_* functions. "
                 "Use the host alias for file operations. Your sandbox is workspace-write on this "
                 "mount, excluding extra /tmp and TMPDIR write roots. The bridge supports read, "
                 "create, write, truncate, mkdir, and remove; directories must be empty for removal. "
                 "Rename, links, devices, and ownership changes are unsupported. File I/O is "
                 "limited to 65536 bytes, directory listing to 128 entries."
                 if codex else
                 "Available host-executed tools: guest_list, guest_read, guest_write, guest_edit, guest_mkdir. "
                 "Call tools to inspect or change files; a text reply does not perform an operation. "
                 "Use guest-relative paths or absolute paths below the guest subtree, never host paths. "
                 "Text tools accept UTF-8 regular files up to 65536 bytes and listings of 128 entries. "
                 "No symlinks, hard links, devices, deletion, or shell execution through guest_* tools. "
                 "guest_write creates by default; overwriting requires overwrite=true. guest_edit "
                 "replaces exactly one occurrence of old text. At most 16 calls and 9 model replies per turn.")
        return (f"You run on Debian, answering a user in a 9front rio window through 9P. "
                f"The configured writable guest subtree is {self.guest_path}, exposed live over 9P "
                f"at host path {self.root}. These are aliases for the SAME files, not copies. "
                f"{tools} Do not access or change other guest paths. "
                "Changes are immediate and not rolled back on error, timeout, or cancellation. "
                "Read back files after writing; report actual tool results, never pretend success.")

    def _parts(self, path):
        if not isinstance(path, str) or "\0" in path or ".." in PurePosixPath(path).parts:
            raise ValueError("invalid guest path or parent traversal")
        p = PurePosixPath(path)
        if p.is_absolute():
            try:
                p = p.relative_to(self.guest_path)
            except ValueError:
                raise ValueError("path is outside the configured guest subtree") from None
        parts = p.parts
        if any(len(x.encode()) > 255 for x in parts) or len(parts) > 32:
            raise ValueError("guest path too long")
        return parts

    @contextmanager
    def _parent(self, parts):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in parts[:-1]:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            yield fd, parts[-1] if parts else "."
        finally:
            os.close(fd)

    def _check(self, fd):
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError("only regular files without hard links are allowed")
        if st.st_size > MAX_FILE:
            raise ValueError("file exceeds 65536 byte limit")

    def _read(self, fd):
        self._check(fd)
        chunks, count = [], 0
        while True:
            data = os.read(fd, min(8192, MAX_FILE + 1 - count))
            if not data:
                return b"".join(chunks).decode("utf-8")
            count += len(data)
            if count > MAX_FILE:
                raise ValueError("file exceeds 65536 byte limit")
            chunks.append(data)

    def _write(self, fd, content):
        if not isinstance(content, str):
            raise ValueError("content must be a string")
        data = content.encode("utf-8")
        if len(data) > MAX_FILE:
            raise ValueError("content exceeds 65536 byte limit")
        self._check(fd)
        os.lseek(fd, 0, os.SEEK_SET)
        offset = 0
        while offset < len(data):
            count = os.write(fd, data[offset:])
            if count <= 0:
                raise OSError("short guest write")
            offset += count
        os.ftruncate(fd, len(data))
        os.lseek(fd, 0, os.SEEK_SET)
        result = self._read(fd)
        if result != content:
            raise OSError("guest write readback mismatch")
        return {"bytes": len(data), "content": result}

    def execute(self, name, arguments):
        with self.lock:
            if not isinstance(arguments, dict):
                raise ValueError("tool arguments must be an object")
            fields = {"guest_list": ({"path"}, set()), "guest_read": ({"path"}, {"path"}),
                      "guest_write": ({"path", "content", "overwrite"}, {"path", "content"}),
                      "guest_edit": ({"path", "old", "new"}, {"path", "old", "new"}),
                      "guest_mkdir": ({"path"}, {"path"})}
            if name not in fields:
                raise ValueError("unknown guest tool")
            allowed, required = fields[name]
            if arguments.keys() - allowed or required - arguments.keys():
                raise ValueError("unexpected or missing tool arguments")
            parts = self._parts(arguments.get("path", "."))
            if not parts and name not in ("guest_list",):
                raise ValueError("operation requires a file or subdirectory path")
            with self._parent(parts) as (parent, leaf):
                if name == "guest_mkdir":
                    os.mkdir(leaf, 0o700, dir_fd=parent)
                    return {"created": True}
                if name == "guest_list":
                    fd = os.open(leaf, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                    try:
                        with os.scandir(fd) as entries:
                            out = []
                            for entry in entries:
                                if len(out) >= MAX_ENTRIES:
                                    raise ValueError("directory exceeds 128 entry limit")
                                out.append({"name": entry.name,
                                            "directory": entry.is_dir(follow_symlinks=False)})
                        return sorted(out, key=lambda x: x["name"])
                    finally:
                        os.close(fd)
                flags = os.O_RDONLY if name == "guest_read" else os.O_RDWR
                if name == "guest_write":
                    content = arguments["content"]
                    if not isinstance(content, str) or len(content.encode()) > MAX_FILE:
                        raise ValueError("content must be UTF-8 text up to 65536 bytes")
                    overwrite = arguments.get("overwrite", False)
                    if not isinstance(overwrite, bool):
                        raise ValueError("overwrite must be boolean")
                    flags |= os.O_CREAT | (0 if overwrite else os.O_EXCL)
                fd = os.open(leaf, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
                try:
                    if name == "guest_read":
                        return {"content": self._read(fd)}
                    if name == "guest_write":
                        return self._write(fd, arguments["content"])
                    old, new = arguments["old"], arguments["new"]
                    if not isinstance(old, str) or not old or not isinstance(new, str):
                        raise ValueError("old must be nonempty text and new must be text")
                    text = self._read(fd)
                    if text.count(old) != 1:
                        raise ValueError("old text must match exactly once")
                    return self._write(fd, text.replace(old, new, 1))
                finally:
                    os.close(fd)

    def schemas(self):
        string = {"type": "string"}
        definitions = [
            ("guest_list", "List a directory in the configured guest subtree", {"path": string}, []),
            ("guest_read", "Read a UTF-8 guest file", {"path": string}, ["path"]),
            ("guest_write", "Create a guest file; overwrite only when explicitly true",
             {"path": string, "content": string, "overwrite": {"type": "boolean"}}, ["path", "content"]),
            ("guest_edit", "Replace exactly one occurrence of old with new in a guest file",
             {"path": string, "old": string, "new": string}, ["path", "old", "new"]),
            ("guest_mkdir", "Create one guest directory", {"path": string}, ["path"])]
        return [{"type": "function", "function": {"name": name, "description": description,
                 "parameters": {"type": "object", "properties": properties, "required": required,
                                "additionalProperties": False}}}
                for name, description, properties, required in definitions]
