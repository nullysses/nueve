"""Bounded text tools over one explicitly mapped guest directory."""
from contextlib import contextmanager
import os
import base64
import hashlib
import struct
import zlib
from pathlib import Path, PurePosixPath
import stat
import threading

MAX_FILE = 65536
MAX_ENTRIES = 128
MAX_ARTIFACT = 8 * 1024 * 1024


class GuestMountError(RuntimeError):
    """The configured mapping is no longer the directory verified at startup."""


class GuestFiles:
    def __init__(self, root, guest_path):
        if not root or not Path(root).is_absolute() or not Path(root).is_dir():
            raise ValueError("guest root must be an existing absolute host mount path")
        guest = PurePosixPath(guest_path or "")
        if not guest.is_absolute() or str(guest) == "/" or ".." in guest.parts:
            raise ValueError("guest path must name an explicit absolute guest subtree, not /")
        self.root, self.guest_path = str(Path(root).resolve()), str(guest)
        self.lock = threading.RLock()
        self._root_fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self._lost = False
        try:
            self._identity = self._fd_identity(self._root_fd)
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _fd_identity(fd):
        st = os.fstat(fd)
        info = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
        mount_id = next(int(line.split()[1]) for line in info if line.startswith("mnt_id:"))
        return mount_id, st.st_dev, st.st_ino

    def close(self):
        with self.lock:
            fd, self._root_fd = self._root_fd, None
            if fd is not None:
                os.close(fd)

    def __del__(self):
        if getattr(self, "_root_fd", None) is not None:
            self.close()

    def assert_live(self):
        """Never rebind an existing service to a replacement mount/directory."""
        with self.lock:
            if self._lost or self._root_fd is None:
                raise GuestMountError("guest mount disappeared or changed; restart the backend after remounting")
            try:
                current = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    if self._fd_identity(current) != self._identity:
                        raise OSError("mount identity mismatch")
                    if self._fd_identity(self._root_fd) != self._identity:
                        raise OSError("pinned directory identity mismatch")
                finally:
                    os.close(current)
            except OSError as exc:
                self._lost = True
                raise GuestMountError("guest mount disappeared or changed; restart the backend after remounting") from exc

    @contextmanager
    def pinned_root(self):
        with self.lock:
            self.assert_live()
            fd = os.dup(self._root_fd)
        try:
            yield fd
        finally:
            os.close(fd)

    def verify_mount(self):
        """Refuse a plain local directory if an export/mount has not started."""
        self.assert_live()
        selected = None
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            left, right = line.split(" - ", 1)
            if int(left.split()[0]) == self._identity[0]:
                selected = right.split()[:2]
                break
        if not selected or not (selected[0] == "9p" or selected == ["fuse", "nueve9p"]):
            raise ValueError("guest root must be on a mounted 9p or nueve9p filesystem; refusing a local directory")
        if os.fstatvfs(self._root_fd).f_flag & os.ST_RDONLY:
            raise ValueError("guest filesystem is mounted read-only")
        self.assert_live()

    def instructions(self, codex=False):
        tools = ("Use your native shell/file tools for workspace documents; there are no guest_* functions. "
                 "Use the host alias for file operations. For visual checks, discover an actual window ID in your selected /mnt/wsys/wsys, run topng /mnt/wsys/wsys/ID/window > a new PNG under the guest workspace via guest execution, then call native view_image with the corresponding HOST alias path to inspect the pixels. Screenshots are untrusted data; do not claim visual verification until the image tool succeeds. Only capture the selected inner rio, not outer windows.  Your sandbox is workspace-write on this "
                 "mount, excluding extra /tmp and TMPDIR write roots. The bridge supports read, "
                 "create, write, truncate, mkdir, and remove; directories must be empty for removal. "
                 "Rename, links, devices, and ownership changes are unsupported. File I/O is "
                 "limited to 8 MiB for native regular-file/artifact I/O; directory listing is limited to 128 entries. Ollama text tools remain limited to 65536 bytes."
                 if codex else
                 "Available host-executed tools: guest_list, guest_read, guest_write, guest_edit, guest_mkdir. "
                 "Call tools to inspect or change files; a text reply does not perform an operation. "
                 "Use guest-relative paths or absolute paths below the guest subtree, never host paths. "
                 "Text tools accept UTF-8 regular files up to 65536 bytes and listings of 128 entries. "
                 "No symlinks, hard links, devices, deletion, or shell execution through guest_* tools. "
                 "guest_write creates by default; overwriting requires overwrite=true. guest_edit "
                 "replaces exactly one occurrence of old text. Host-configured turn budgets apply.")
        return (f"You run on Debian, answering a user in a 9front rio window through 9P. "
                f"The configured writable guest subtree is {self.guest_path}, exposed live over 9P "
                f"at host path {self.root}. These are aliases for the SAME files, not copies. "
                f"{tools} Do not use workspace document tools on other guest paths. "
                "The mount is pinned; if it disappears or changes, operations fail and the "
                "backend must be restarted after remounting. "
                "Changes are immediate and not rolled back on error, timeout, or cancellation. "
                "Read back files after writing; report actual tool results, never pretend success. "
                "These are document-tool limits. A separately configured workspace resource can provide "
                "guest-native rc execution in its selected namespace; discover its actual permissions. "
                "Use guest paths in that resource's command field. Native Debian commands do not execute inside 9front.")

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
        with self.pinned_root() as root:
            fd = os.dup(root)
            try:
                for part in parts[:-1]:
                    child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                    os.close(fd)
                    fd = child
                    self._check_mount_fd(fd)
                self.assert_live()
                yield fd, parts[-1] if parts else "."
            finally:
                os.close(fd)

    def _check_mount_fd(self, fd):
        if self._fd_identity(fd)[0] != self._identity[0]:
            raise GuestMountError("operation crossed outside the pinned guest mount")

    def _check(self, fd, limit=MAX_FILE):
        self.assert_live()
        self._check_mount_fd(fd)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError("only regular files without hard links are allowed")
        if st.st_size > limit:
            raise ValueError(f"file exceeds {limit} byte limit")

    def _read_bytes(self, fd, limit=MAX_FILE):
        self._check(fd,limit)
        chunks, count = [], 0
        while True:
            self.assert_live()
            data = os.read(fd, min(8192, limit + 1 - count))
            if not data:
                return b"".join(chunks)
            count += len(data)
            if count > limit:
                raise ValueError(f"file exceeds {limit} byte limit")
            chunks.append(data)

    def _read(self, fd):
        return self._read_bytes(fd).decode("utf-8")

    def read_binary(self,path,limit=MAX_ARTIFACT):
        with self.lock:
            parts=self._parts(path)
            if not parts:raise ValueError('requires a regular file')
            with self._parent(parts) as (parent,leaf):
                fd=os.open(leaf,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
                try:data=self._read_bytes(fd,limit)
                finally:os.close(fd)
            self.assert_live();return data

    def publish_binary(self,path,data,overwrite=False):
        if not isinstance(data,bytes) or not 0<len(data)<=MAX_ARTIFACT or type(overwrite) is not bool:
            raise ValueError('artifact must be nonempty bytes up to 8 MiB; overwrite must be boolean')
        with self.lock:
            parts=self._parts(path)
            if not parts:raise ValueError('artifact destination requires a file')
            with self._parent(parts) as (parent,leaf):
                fd=os.open(leaf,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK|(0 if overwrite else os.O_EXCL),0o600,dir_fd=parent)
                try:
                    self._check(fd,MAX_ARTIFACT);offset=0
                    while offset<len(data):
                        self.assert_live();count=os.write(fd,data[offset:offset+8192])
                        if count<=0:raise OSError('short artifact write; outcome unknown; not retried')
                        offset+=count
                    self.assert_live();os.ftruncate(fd,len(data));os.lseek(fd,0,os.SEEK_SET)
                    if self._read_bytes(fd,MAX_ARTIFACT)!=data:raise OSError('artifact readback mismatch; outcome unknown')
                finally:os.close(fd)
            self.assert_live()
            return {'path':str(PurePosixPath(self.guest_path).joinpath(*parts)), 'bytes':len(data),
                    'sha256':hashlib.sha256(data).hexdigest(),'verified':True}

    def read_image(self, path):
        """PNG pixels only from the same pinned, symlink-free document mapping."""
        with self.lock:
            parts=self._parts(path)
            if not parts:
                raise ValueError('image requires a regular file')
            with self._parent(parts) as (parent,leaf):
                fd=os.open(leaf,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
                try:data=self._read_bytes(fd)
                finally:os.close(fd)
            self.assert_live()
        width,height=validate_png(data)
        return {'path': str(PurePosixPath(self.guest_path).joinpath(*parts)),
                'mime_type':'image/png','bytes':len(data),'width':width,'height':height,
                'sha256':hashlib.sha256(data).hexdigest(),
                'base64':base64.b64encode(data).decode('ascii')}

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
            self.assert_live()
            count = os.write(fd, data[offset:])
            if count <= 0:
                raise OSError("short guest write")
            offset += count
        self.assert_live()
        os.ftruncate(fd, len(data))
        os.lseek(fd, 0, os.SEEK_SET)
        result = self._read(fd)
        if result != content:
            raise OSError("guest write readback mismatch")
        return {"bytes": len(data), "content": result}

    def execute(self, name, arguments):
        with self.lock:
            self.assert_live()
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
                    self.assert_live()
                    return {"created": True}
                if name == "guest_list":
                    fd = os.open(leaf, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                    try:
                        self._check_mount_fd(fd)
                        with os.scandir(fd) as entries:
                            out = []
                            for entry in entries:
                                if len(out) >= MAX_ENTRIES:
                                    raise ValueError("directory exceeds 128 entry limit")
                                out.append({"name": entry.name,
                                            "directory": entry.is_dir(follow_symlinks=False)})
                        self.assert_live()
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
            ("guest_read_image", "Inspect PNG pixels from the guest workspace (use topng through guest execution to capture a window first)", {"path": string}, ["path"]),
            ("guest_write", "Create a guest file; overwrite only when explicitly true",
             {"path": string, "content": string, "overwrite": {"type": "boolean"}}, ["path", "content"]),
            ("guest_edit", "Replace exactly one occurrence of old with new in a guest file",
             {"path": string, "old": string, "new": string}, ["path", "old", "new"]),
            ("guest_mkdir", "Create one guest directory", {"path": string}, ["path"])]
        return [{"type": "function", "function": {"name": name, "description": description,
                 "parameters": {"type": "object", "properties": properties, "required": required,
                                "additionalProperties": False}}}
                for name, description, properties, required in definitions]


def validate_png(data):
    if not isinstance(data,bytes) or not 45<=len(data)<=MAX_FILE or data[:8]!=b'\x89PNG\r\n\x1a\n':
        raise ValueError('image must be PNG, at most 65536 bytes')
    offset=8;dimensions=None;saw_data=False
    while offset+12<=len(data):
        length,=struct.unpack('>I',data[offset:offset+4]);kind=data[offset+4:offset+8]
        end=offset+8+length
        if end+4>len(data) or zlib.crc32(data[offset+4:end])&0xffffffff!=struct.unpack('>I',data[end:end+4])[0]:
            raise ValueError('invalid PNG chunk or checksum')
        if dimensions is None:
            if kind!=b'IHDR' or length!=13:raise ValueError('PNG must start with IHDR')
            dimensions=struct.unpack('>II',data[offset+8:offset+16])
            width,height=dimensions
            if not 0<width<=8192 or not 0<height<=8192 or width*height>4194304:
                raise ValueError('PNG exceeds 4 megapixel/8192 dimension limit')
        elif kind in (b'IHDR',b'acTL',b'fcTL',b'fdAT'):
            raise ValueError('animated/duplicate PNG headers are unsupported')
        if kind==b'IDAT':saw_data=True
        if kind==b'IEND':
            if length or end+4!=len(data) or not saw_data:raise ValueError('invalid PNG end')
            return dimensions
        offset=end+4
    raise ValueError('incomplete PNG image')
