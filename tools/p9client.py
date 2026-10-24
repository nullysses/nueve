"""Tiny synchronous 9P diagnostic client; also used by transport tests."""
import socket
import struct
from agentfs.ninep import Reader, pack, string


class Client:
    def __init__(self, host="127.0.0.1", port=5640, timeout=150, sock=None):
        self.sock = sock or socket.create_connection((host, port), timeout)
        self.sock.settimeout(timeout)
        self.tag, self.nextfid = 0, 1
        version = self.rpc(100, pack("I", 65536) + string("9P2000"))
        self.msize = version.unpack("I")[0]
        self.rpc(104, pack("II", 0, 0xffffffff) + string("glenda") + string(""))

    def exact(self, count):
        out = b""
        while len(out) < count:
            chunk = self.sock.recv(count - len(out))
            if not chunk:
                raise EOFError("9P connection closed")
            out += chunk
        return out

    def rpc(self, kind, data=b""):
        self.tag = (self.tag + 1) % 65535
        self.sock.sendall(pack("IBH", len(data)+7, kind, self.tag) + data)
        size, = struct.unpack("<I", self.exact(4))
        r = Reader(self.exact(size-4))
        reply, tag = r.unpack("BH")
        if tag != self.tag:
            raise ValueError("unexpected response tag")
        if reply == 107:
            raise RuntimeError(r.text())
        if reply != kind+1:
            raise ValueError("unexpected response type")
        return r

    def open(self, path, mode=0):
        fid = self.nextfid
        self.nextfid += 1
        names = path.strip("/").split("/") if path.strip("/") else []
        r = self.rpc(110, pack("IIH", 0, fid, len(names)) + b"".join(map(string, names)))
        if r.unpack("H")[0] != len(names):
            raise RuntimeError("incomplete walk")
        try:
            self.rpc(112, pack("IB", fid, mode))
        except Exception:
            self.clunk(fid)
            raise
        return fid

    def read(self, fid, offset=0, count=8192):
        r = self.rpc(116, pack("IQI", fid, offset, count))
        return r.take(r.unpack("I")[0])

    def write(self, fid, data, offset=0):
        return self.rpc(118, pack("IQI", fid, offset, len(data)) + data).unpack("I")[0]

    def clunk(self, fid):
        self.rpc(120, pack("I", fid))

    def get(self, path):
        fid = self.open(path)
        try:
            result = b""
            while True:
                chunk = self.read(fid, len(result))
                if not chunk:
                    return result
                result += chunk
        finally:
            self.clunk(fid)

    def put(self, path, data, mode=1):
        fid = self.open(path, mode)
        try:
            for offset in range(0, len(data), 4096):
                chunk = data[offset:offset+4096]
                if self.write(fid, chunk, offset) != len(chunk):
                    raise RuntimeError("short write")
        finally:
            self.clunk(fid)

    def ask(self, sid, prompt):
        self.put(f"{sid}/request", prompt.encode(), 17)
        self.put(f"{sid}/ctl", b"submit")
        return self.get(f"{sid}/response").decode()

    def close(self):
        self.sock.close()


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("prompt")
    p.add_argument("--port", type=int, default=5640)
    args = p.parse_args()
    client = Client(port=args.port)
    sid = client.get("clone").decode().strip()
    try:
        print(client.ask(sid, args.prompt), end="")
    finally:
        client.put(f"{sid}/ctl", b"close")
        client.close()
