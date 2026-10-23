"""Strict test-only 9P2000 file export, backed by a temporary directory."""
from pathlib import Path
import socketserver
import threading

from agentfs.ninep import Reader, pack, string


class Export:
    def __init__(self, root):
        self.root = Path(root)
        self.walks, self.connections = [], []
        owner = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                fids = {}
                owner.connections.append(fids)
                stream = self.request.makefile("rb")
                try:
                    while header := stream.read(4):
                        size = Reader(header).unpack("I")[0]
                        r = Reader(stream.read(size - 4))
                        kind, tag = r.unpack("BH")
                        try:
                            body = owner.dispatch(kind, r, fids)
                            reply = kind + 1
                        except (OSError, ValueError, KeyError) as exc:
                            reply, body = 107, string(str(exc))
                        self.request.sendall(pack("IBH", len(body) + 7, reply, tag) + body)
                finally:
                    stream.close()
                    fids.clear()

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    @staticmethod
    def qid(path):
        st = path.stat()
        return pack("BIQ", 128 if path.is_dir() else 0, 0, st.st_ino)

    def stat(self, path):
        st = path.stat()
        mode = (st.st_mode & 0o777) | (0x80000000 if path.is_dir() else 0)
        body = pack("HI", 0, 0) + self.qid(path)
        body += pack("IIIQ", mode, int(st.st_atime), int(st.st_mtime), st.st_size)
        body += string(path.name) + string("glenda") * 3
        return pack("H", len(body)) + body

    def dispatch(self, kind, r, fids):
        if kind == 100:
            return pack("I", 65536) + string("9P2000")
        if kind == 104:
            fid, = r.unpack("I")
            fids[fid] = self.root
            return self.qid(self.root)
        if kind == 110:
            fid, newfid, count = r.unpack("IIH")
            names = [r.text() for _ in range(count)]
            self.walks.append((fid, newfid, names))
            if count > 16:
                raise ValueError("too many walk elements")
            path, qids = fids[fid], []
            for name in names:
                if name in ("..", "") or "/" in name:
                    raise ValueError("invalid name")
                path = path / name
                if not path.exists():
                    if not qids:
                        raise ValueError("file does not exist")
                    break
                qids.append(self.qid(path))
            if len(qids) == count:
                fids[newfid] = path
            return pack("H", len(qids)) + b"".join(qids)
        fid, = r.unpack("I")
        path = fids[fid]
        if kind == 120:
            del fids[fid]
            return b""
        if kind == 112:
            return self.qid(path) + pack("I", 4096)
        if kind == 114:
            name = r.text()
            mode, access = r.unpack("IB")
            path = path / name
            if mode & 0x80000000:
                path.mkdir(mode=mode & 0o777)
            else:
                path.touch(mode=mode & 0o777, exist_ok=False)
            fids[fid] = path
            return self.qid(path) + pack("I", 4096)
        if kind == 116:
            offset, count = r.unpack("QI")
            data = (b"".join(self.stat(p) for p in sorted(path.iterdir()))
                    if path.is_dir() else path.read_bytes())
            data = data[offset:offset+count]
            return pack("I", len(data)) + data
        if kind == 118:
            offset, count = r.unpack("QI")
            with path.open("r+b") as stream:
                stream.seek(offset)
                stream.write(r.take(count))
            return pack("I", count)
        if kind == 124:
            data = self.stat(path)
            return pack("H", len(data)) + data
        if kind == 126:
            r.unpack("H")  # nstat
            r.take(2 + 2 + 4 + 13 + 12)  # size, type, dev, qid, mode, atime, mtime
            length, = r.unpack("Q")
            with path.open("r+b") as stream:
                stream.truncate(length)
            return b""
        if kind == 122:
            del fids[fid]
            path.rmdir() if path.is_dir() else path.unlink()
            return b""
        raise ValueError(f"unsupported test message {kind}")
