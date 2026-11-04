"""Mount one subtree of an existing 9P export using Debian python3-fuse.

Foreground, unprivileged, uncached; no guest runtime dependencies. This module
can be imported for transport tests without importing the optional FUSE module.
"""
import errno
import os
from pathlib import PurePosixPath
import stat

from agentfs.ninep import Reader, pack, string
from tools.p9client import Client

MAX_FILE = 8 * 1024 * 1024


def decode_stat(data):
    r = Reader(data)
    r.unpack("HHI")  # size, type, dev
    qtype, version, qpath = r.unpack("BIQ")
    mode, atime, mtime, length = r.unpack("IIIQ")
    name, uid, gid, muid = (r.text() for _ in range(4))
    r.end()
    return dict(mode=mode, atime=atime, mtime=mtime, length=length, name=name, qpath=qpath)


class FileClient(Client):
    def __init__(self, host, port, subtree, timeout=10, sock=None):
        super().__init__(host, port, timeout, sock=sock)
        parts = self.parts(subtree)
        if not parts and sock is None:
            self.close()
            raise ValueError("remote subtree must be explicit and nonempty")
        fid = self.walk("/".join(parts))
        self.rpc(120, pack("I", 0))
        self.rootfid = fid

    @staticmethod
    def parts(path):
        p = PurePosixPath(path)
        if ".." in p.parts or "\0" in str(path):
            raise OSError(errno.EACCES, "parent traversal is forbidden")
        return [part for part in p.parts if part not in ("/", ".")]

    def rpc(self, kind, data=b""):
        try:
            return super().rpc(kind, data)
        except (EOFError, TimeoutError, ConnectionError) as exc:
            self.sock.close()
            raise OSError(errno.ETIMEDOUT if isinstance(exc, TimeoutError) else errno.EIO,
                          "guest 9P connection failed") from exc
        except RuntimeError as exc:
            message = str(exc)
            code = errno.EIO
            for token, value in (("does not exist", errno.ENOENT), ("not found", errno.ENOENT),
                                 ("permission", errno.EACCES), ("exist", errno.EEXIST),
                                 ("not a directory", errno.ENOTDIR)):
                if token in message:
                    code = value
                    break
            raise OSError(code, message) from exc

    def walk(self, path):
        names = self.parts(path)
        fid = self.nextfid
        self.nextfid += 1
        source, allocated = getattr(self, "rootfid", 0), False
        try:
            for offset in range(0, max(1, len(names)), 16):
                chunk = names[offset:offset+16]
                r = self.rpc(110, pack("IIH", source, fid, len(chunk))
                             + b"".join(map(string, chunk)))
                if r.unpack("H")[0] != len(chunk):
                    raise OSError(errno.ENOENT, "incomplete 9P walk")
                allocated, source = True, fid
            return fid
        except BaseException:
            if allocated:
                try:
                    self.clunk(fid)
                except OSError:
                    pass  # preserve the original traversal/transport error
            raise

    def opened(self, path, mode):
        fid = self.walk(path)
        try:
            self.rpc(112, pack("IB", fid, mode))
        except BaseException:
            self.clunk(fid)
            raise
        return fid

    def info(self, path):
        fid = self.walk(path)
        try:
            r = self.rpc(124, pack("I", fid))
            return decode_stat(r.take(r.unpack("H")[0]))
        finally:
            self.clunk(fid)

    def entries(self, path):
        fid = self.opened(path, 0)
        try:
            offset, result, pending = 0, [], b""
            while True:
                chunk = self.read(fid, offset, 4096)
                if not chunk:
                    if pending:
                        raise OSError(errno.EIO, "incomplete directory stat record")
                    return result
                offset += len(chunk)
                pending += chunk
                while len(pending) >= 2:
                    length = int.from_bytes(pending[:2], "little") + 2
                    if len(pending) < length:
                        break
                    item = decode_stat(pending[:length])
                    result.append(item["name"])
                    pending = pending[length:]
        finally:
            self.clunk(fid)

    def create_file(self, path, mode=0o600, directory=False):
        parts = self.parts(path)
        if not parts:
            raise OSError(errno.EACCES, "cannot create root")
        fid = self.walk("/".join(parts[:-1]))
        try:
            self.rpc(114, pack("I", fid) + string(parts[-1])
                     + pack("IB", (mode & 0o777) | (0x80000000 if directory else 0),
                            0 if directory else 2))
        finally:
            self.clunk(fid)

    def resize(self, path, size):
        if not 0 <= size <= MAX_FILE:
            raise OSError(errno.EFBIG, "guest artifact exceeds 8 MiB")
        fid = self.walk(path)
        try:
            # Twstat: all-ones numeric fields and empty strings mean unchanged.
            body = pack("HI", 0xffff, 0xffffffff) + b"\xff" * 13
            body += pack("IIIQ", 0xffffffff, 0xffffffff, 0xffffffff, size)
            body += string("") * 4
            st = pack("H", len(body)) + body
            self.rpc(126, pack("IH", fid, len(st)) + st)
        finally:
            self.clunk(fid)

    def remove(self, path):
        if not self.parts(path):
            raise OSError(errno.EACCES, "cannot remove mount root")
        fid = self.walk(path)
        # Tremove clunks the fid whether or not removal succeeds.
        self.rpc(122, pack("I", fid))


def main():
    import argparse
    import fuse
    fuse.fuse_python_api = (0, 2)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mountpoint")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1564)
    parser.add_argument("--subtree", default="", help="relative subtree of an existing guest export")
    parser.add_argument("--listen-port", type=int, help="accept a scoped guest-initiated export instead")
    args = parser.parse_args()
    sock = None
    if args.listen_port:
        import socket
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", args.listen_port))
            listener.listen(1)
            print(f"Waiting for scoped guest export on 127.0.0.1:{args.listen_port}", flush=True)
            sock, _ = listener.accept()
    client = FileClient(args.host, args.port, args.subtree, sock=sock)

    class GuestMount(fuse.Fuse):
        def getattr(self, path):
            info = client.info(path)
            directory = bool(info["mode"] & 0x80000000)
            return fuse.Stat(st_mode=(stat.S_IFDIR if directory else stat.S_IFREG) | (info["mode"] & 0o777),
                             st_nlink=2 if directory else 1, st_uid=os.getuid(), st_gid=os.getgid(),
                             st_size=info["length"], st_atime=info["atime"], st_mtime=info["mtime"],
                             st_ctime=info["mtime"], st_ino=info["qpath"])

        def readdir(self, path, offset):
            return [fuse.Direntry(name) for name in [".", "..", *client.entries(path)]]

        def open(self, path, flags):
            mode = flags & os.O_ACCMODE
            fid = client.opened(path, mode)
            client.clunk(fid)
            return 0

        def create(self, path, flags, mode):
            client.create_file(path, mode)
            return 0

        def mknod(self, path, mode, dev):
            if not stat.S_ISREG(mode):
                return -errno.EACCES
            client.create_file(path, mode)
            return 0

        def mkdir(self, path, mode):
            client.create_file(path, mode, directory=True)
            return 0

        def rmdir(self, path):
            # 9P refuses nonempty directories. Needed for Codex sandbox cleanup.
            client.remove(path)
            return 0

        def unlink(self, path):
            client.remove(path)
            return 0

        def truncate(self, path, length):
            client.resize(path, length)
            return 0

        def read(self, path, size, offset):
            if offset > MAX_FILE or client.info(path)["length"] > MAX_FILE:
                return -errno.EFBIG
            fid = client.opened(path, 0)
            try:
                out = b""
                while len(out) < min(size, MAX_FILE - offset):
                    data = client.read(fid, offset + len(out), min(4096, size - len(out), MAX_FILE - offset - len(out)))
                    if not data:
                        break
                    out += data
                return out
            finally:
                client.clunk(fid)

        def write(self, path, data, offset):
            if offset + len(data) > MAX_FILE:
                return -errno.EFBIG
            fid = client.opened(path, 2)
            try:
                done = 0
                while done < len(data):
                    count = client.write(fid, data[done:done+4096], offset + done)
                    if count <= 0:
                        raise OSError(errno.EIO, "short 9P write")
                    done += count
                return done
            finally:
                client.clunk(fid)

        def release(self, path, flags):
            return 0

        def flush(self, path):
            return 0  # every 9P Twrite has already been acknowledged

        def fsync(self, path, datasync):
            return 0

    server = GuestMount(dash_s_do="setsingle")
    server.parse([args.mountpoint, "-f", "-s", "-o",
                  "fsname=nueve9p,attr_timeout=0,entry_timeout=0,negative_timeout=0,default_permissions"])
    try:
        server.main()
    finally:
        client.close()


if __name__ == "__main__":
    main()
