"""Bounded 9P2000 transport for the synthetic agent namespace (stdlib only)."""
import asyncio
import json
import logging
import struct
import time
from dataclasses import dataclass
from pathlib import Path

MSIZE = 65536
DMDIR = 0x80000000
FILES = ("request", "response", "status", "error", "ctl", "backend", "capabilities", "windows", "workspace", "workspace-config", "network", "audio", "plumbing", "vision", "sources", "model")
ASSETS = {"client.c": Path(__file__).parent.parent / "guest/client.c",
          "chat.rc": Path(__file__).parent.parent / "guest/chat.rc",
          "gerard-emoji-runtime.tar.gz": Path(__file__).parent.parent / "guest/gerard-emoji-runtime.tar.gz",
          "export-workspace.rc": Path(__file__).parent.parent / "guest/export-workspace.rc",
          "start.rc": Path(__file__).parent.parent / "guest/start.rc",
          "windows.c": Path(__file__).parent.parent / "guest/windows.c",
          **{name: Path(__file__).parent.parent / "guest" / name for name in
             ("surface.c", "surface.h", "viewer.c", "markdown.c", "markdown.h", "viewstate.c", "viewstate.h", "emoji.c", "emoji.h", "emoji-license.txt", "workspace.c", "workspace.h", "workspace-client.c", "workspace-setup.rc")}}
ASSETS["mascot.bgr"] = Path(__file__).parent.parent / "guest/mascot.bgr"


def pack(fmt, *values):
    return struct.pack("<" + fmt, *values)


def string(value):
    data = value.encode()
    return pack("H", len(data)) + data


class Reader:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise ValueError("short 9P message")
        out = self.data[self.pos:self.pos+n]
        self.pos += n
        return out

    def unpack(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))

    def text(self):
        return self.take(self.unpack("H")[0]).decode("utf-8")

    def end(self):
        if self.pos != len(self.data):
            raise ValueError("trailing 9P data")


@dataclass
class Fid:
    path: tuple
    mode: object = None
    snapshot: object = None
    session: object = None


class Connection:
    def __init__(self, agent, reader, writer):
        self.agent, self.reader, self.writer = agent, reader, writer
        self.msize, self.fids, self.pending = MSIZE, {}, {}
        self.resource_results = {}

    def children(self, path):
        if not path:
            return ["clone", "backends", *ASSETS, *map(str, self.agent.sessions)]
        if len(path) == 1 and path[0].isdigit():
            s = self.agent.get(path[0])
            return [*FILES, *(["resources"] if s.resources else [])]
        if len(path) >= 2 and path[1] == "resources":
            scope = self.agent.get(path[0]).resources
            if scope:
                return scope.children(path[2:])
        raise ValueError("not a directory")

    def isdir(self, path):
        if len(path) >= 2 and path[1] == "resources":
            scope = self.agent.get(path[0]).resources
            return bool(scope and (len(path) == 2 or (len(path) == 3 and path[2] in scope.registry.resources)))
        return not path or (len(path) == 1 and path[0].isdigit())

    def qid(self, path):
        if not path:
            number = 0
        elif path[0] == "clone":
            number = 1
        elif path[0] in ASSETS:
            index = list(ASSETS).index(path[0])
            number = (2 + index if index < 5 else 16 + index - 5 if index < 12 else (1 << 40) + index)
        elif path == ("backends",):
            number = 8
        elif len(path) >= 2 and path[1] == "resources":
            scope = self.agent.get(path[0]).resources
            number = (1 << 49) + int(path[0])*128
            if len(path) >= 3:
                number += (1 if path[2] == "catalog" else
                           2 + sorted(scope.registry.resources).index(path[2])*4)
            if len(path) == 4:
                number += {"ctl": 1, "status": 2, "result": 3}[path[-1]]
        elif len(path) == 2 and path[-1] == "plumbing":
            number = (1 << 44) + int(path[0])
        elif len(path) == 2 and path[-1] == "model":
            number = (1 << 41) + int(path[0])
        elif len(path) == 2 and path[-1] == "sources":
            number = (1 << 42) + int(path[0])
        elif len(path) == 2 and path[-1] == "vision":
            number = (1 << 43) + int(path[0])
        elif len(path) == 2 and path[-1] == "audio":
            number = (1 << 45) + int(path[0])
        elif len(path) == 2 and path[-1] == "network":
            number = (1 << 46) + int(path[0])
        elif len(path) == 2 and path[-1] in ("workspace", "workspace-config"):
            number = (1 << 47) + int(path[0])*2 + (path[-1] == "workspace-config")
        elif len(path) == 2 and path[-1] == "windows":
            number = (1 << 48) + int(path[0])
        else:
            number = 16 + int(path[0]) * 8
            if len(path) == 2:
                number += 1 + FILES.index(path[1])
        return pack("BIQ", 128 if self.isdir(path) else 0, 0, number)

    def stat(self, path):
        directory = self.isdir(path)
        mode = DMDIR | 0o500 if directory else (0o600 if path[-1] in ("request", "ctl", "backend", "windows", "workspace", "network", "audio", "plumbing", "vision", "sources") else 0o400)
        if len(path) >= 2 and path[1] == "resources" and not directory:
            mode = 0o200 if path[-1] == "ctl" else 0o400
        body = pack("HI", 0, 0) + self.qid(path)
        body += pack("IIIQ", mode, 0, 0, 0)
        body += string(path[-1] if path else "/") + string("agent") * 3
        return pack("H", len(body)) + body

    def fid(self, number):
        if number not in self.fids:
            raise ValueError("unknown fid")
        return self.fids[number]

    def release(self, fid):
        if fid.session is not None and fid.path[-1:] == ("workspace",) and fid.session.workspace:
            fid.session.workspace.disconnect(fid)
        if fid.session is not None and fid.path[-1] == "windows" and fid.session.windows:
            fid.session.windows.disconnect(fid)
        if fid.session is not None and fid.session.writer is fid:
            fid.session.writer = None

    def remember_resource_result(self, path, result):
        self.resource_results[path] = result
        if len(self.resource_results) > 1024:
            self.resource_results.pop(next(iter(self.resource_results)))

    async def send(self, kind, tag, body=b""):
        self.writer.write(pack("IBH", 7 + len(body), kind, tag) + body)
        await self.writer.drain()

    async def run(self):
        try:
            while True:
                size = struct.unpack("<I", await self.reader.readexactly(4))[0]
                if not 7 <= size <= self.msize:
                    break
                raw = await self.reader.readexactly(size - 4)
                kind, tag = struct.unpack("<BH", raw[:3])
                if tag in self.pending or len(self.pending) >= 128:
                    break
                if kind == 100:  # version is a connection barrier
                    for task in self.pending.values():
                        task.cancel()
                    await asyncio.gather(*self.pending.values(), return_exceptions=True)
                    self.pending.clear()
                task = asyncio.create_task(self.respond(kind, tag, raw[3:]))
                self.pending[tag] = task
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        finally:
            for task in self.pending.values():
                task.cancel()
            await asyncio.gather(*self.pending.values(), return_exceptions=True)
            for fid in self.fids.values():
                self.release(fid)
            self.writer.close()
            await self.writer.wait_closed()

    async def respond(self, kind, tag, data):
        try:
            body = await self.dispatch(kind, Reader(data))
            await self.send(kind + 1, tag, body)
        except (ValueError, UnicodeError, struct.error) as exc:
            error = str(exc).encode("utf-8", errors="replace")[:min(512, self.msize - 9)]
            await self.send(107, tag, pack("H", len(error)) + error)
        except asyncio.CancelledError:
            pass  # Tflush suppresses the old reply
        except Exception:
            logging.exception("9P request failed")
            await self.send(107, tag, string("internal server error"))
        finally:
            if self.pending.get(tag) is asyncio.current_task():
                self.pending.pop(tag, None)

    async def dispatch(self, kind, r):
        if kind == 100:
            size, = r.unpack("I")
            version = r.text()
            r.end()
            if size < 256:
                raise ValueError("msize too small")
            for fid in self.fids.values():
                self.release(fid)
            self.fids.clear()
            self.resource_results.clear()
            self.msize = min(size, MSIZE)
            return pack("I", self.msize) + string("9P2000" if version.startswith("9P2000") else "unknown")
        if kind == 102:
            raise ValueError("authentication not required")
        if kind == 104:
            fid, afid = r.unpack("II")
            r.text()  # uname: local trusted connection
            aname = r.text()
            r.end()
            if afid != 0xffffffff or aname:
                raise ValueError("attach requires no auth and empty aname")
            if fid in self.fids or len(self.fids) >= 256:
                raise ValueError("fid in use or limit reached")
            self.fids[fid] = Fid(())
            return self.qid(())
        if kind == 108:
            oldtag, = r.unpack("H")
            r.end()
            task = self.pending.get(oldtag)
            if task is not None and task is not asyncio.current_task():
                task.cancel()
                await task
            return b""
        if kind == 110:
            number, new, count = r.unpack("IIH")
            if count > 16:
                raise ValueError("too many walk elements")
            names = [r.text() for _ in range(count)]
            r.end()
            fid = self.fid(number)
            if fid.mode is not None or (new != number and new in self.fids):
                raise ValueError("cannot walk open fid or reuse fid")
            if new != number and len(self.fids) >= 256:
                raise ValueError("fid limit reached")
            path, qids = fid.path, []
            for name in names:
                try:
                    children = self.children(path)
                    if name == "..":
                        path = path[:-1]
                    elif name == ".":
                        pass
                    elif name in children:
                        path += (name,)
                    else:
                        raise ValueError("file does not exist")
                    qids.append(self.qid(path))
                except ValueError:
                    if not qids:
                        raise
                    break
            if len(qids) == count:
                self.fids[new] = Fid(path)
            return pack("H", len(qids)) + b"".join(qids)
        if kind == 112:
            number, mode = r.unpack("IB")
            r.end()
            fid = self.fid(number)
            if (fid.mode is not None or mode & ~0x13 or mode & 3 == 3
                    or (mode & 16 and mode & 3 == 0)):
                raise ValueError("invalid open mode")
            resource = len(fid.path) >= 2 and fid.path[1] == "resources"
            writable = ((len(fid.path) == 2 and fid.path[-1] in ("request", "ctl", "backend", "windows", "workspace", "network", "audio", "plumbing", "vision", "sources"))
                        or (resource and len(fid.path) == 4 and fid.path[-1] == "ctl"))
            if resource:
                if writable:
                    if mode not in (1, 17):
                        raise ValueError("control resources require write-only access")
                    mode = 1  # native control semantics: OTRUNC never truncates a document
                elif mode != 0:
                    raise ValueError("resource snapshots are read-only")
            if (mode & 3 != 0 or mode & 16) and not writable:
                raise ValueError("permission denied")
            if fid.path == ("clone",):
                s = self.agent.allocate()
                fid.snapshot = f"{s.id}\n".encode()
            elif fid.path and fid.path[0].isdigit():
                s = self.agent.get(fid.path[0])
                fid.session = s
                if len(fid.path) == 2 and fid.path[-1] == "workspace":
                    if mode != 2 or s.workspace is None:
                        raise ValueError("guest workspace disabled or invalid mode")
                    s.workspace.claim(fid)
                if len(fid.path) == 2 and fid.path[-1] == "windows":
                    if mode != 2 or s.windows is None:
                        raise ValueError("rio executor disabled or invalid mode (requires ORDWR)")
                    s.windows.claim(fid)
                if len(fid.path) == 2 and fid.path[-1] == "request" and mode & 3 in (1, 2):
                    if s.state == "running" or s.writer is not None:
                        raise ValueError("request busy")
                    s.writer = fid
                    if mode & 16:
                        s.request.clear()
            fid.mode = mode
            return self.qid(fid.path) + pack("I", self.msize - 24)
        if kind == 116:
            number, offset, count = r.unpack("IQI")
            r.end()
            fid = self.fid(number)
            if fid.mode is None or fid.mode & 3 == 1:
                raise ValueError("fid not open for reading")
            count = min(count, self.msize - 11)
            if count == 0:
                return pack("I", 0)
            if self.isdir(fid.path):
                if offset == 0 or fid.snapshot is None:
                    fid.snapshot = [self.stat(fid.path + (n,)) for n in self.children(fid.path)]
                boundaries = {0}
                for record in fid.snapshot:
                    boundaries.add(max(boundaries) + len(record))
                if offset not in boundaries:
                    raise ValueError("invalid directory offset")
                pos, chunks = 0, []
                for record in fid.snapshot:
                    if pos >= offset and len(record) <= count:
                        chunks.append(record)
                        count -= len(record)
                    elif pos >= offset:
                        if not chunks:
                            raise ValueError("directory read buffer too small")
                        break
                    pos += len(record)
                data = b"".join(chunks)
            else:
                if fid.path[0] in ASSETS:
                    if fid.snapshot is None:
                        fid.snapshot = ASSETS[fid.path[0]].read_bytes()
                    data = fid.snapshot
                elif fid.path == ("clone",):
                    data = fid.snapshot
                elif fid.path == ("backends",):
                    data = ("\n".join(sorted(self.agent.registry.backends)) + "\n").encode()
                else:
                    s = self.agent.get(fid.path[0])
                    name = fid.path[-1]
                    if len(fid.path) >= 2 and fid.path[1] == "resources":
                        if fid.snapshot is None:
                            own = self.resource_results.get(fid.path[:-1]) if fid.path[-1] == "result" else None
                            fid.snapshot = await s.resources.read(fid.path[2:], own)
                        data = fid.snapshot
                    elif name == "response":
                        if fid.snapshot is None:
                            fid.snapshot = await self.agent.result(s)
                        data = fid.snapshot
                    elif name == "plumbing":
                        if fid.snapshot is None:
                            fid.snapshot = self.agent.plumbing_state(s).encode()
                        data = fid.snapshot
                    elif name == "sources":
                        if fid.snapshot is None:
                            fid.snapshot = self.agent.sources_state(s).encode()
                        data = fid.snapshot
                    elif name == "audio":
                        if fid.snapshot is None:
                            fid.snapshot = self.agent.audio_state(s).encode()
                        data = fid.snapshot
                    elif name == "network":
                        if fid.snapshot is None:
                            fid.snapshot = self.agent.network_state(s).encode()
                        data = fid.snapshot
                    elif name == "model":
                        caps = self.agent.capabilities(s)
                        data = ((caps.get("model") or caps.get("model_source") or "unknown") + "\n").encode()
                    elif name == "vision":
                        if fid.snapshot is None:
                            fid.snapshot = self.agent.vision_state(s).encode()
                        data = fid.snapshot
                    elif name == "workspace-config":
                        data = s.workspace.config_bytes() if s.workspace else b""
                    elif name == "workspace":
                        if fid.snapshot is None:
                            if offset != 0:
                                raise ValueError("workspace packet must start at offset zero")
                            fid.snapshot = await s.workspace.read(fid)
                        data = fid.snapshot
                    elif name == "windows":
                        if fid.snapshot is None:
                            if offset != 0:
                                raise ValueError("window request must start at offset zero")
                            fid.snapshot = await s.windows.read(fid)
                        data = fid.snapshot
                    elif name == "request":
                        data = bytes(s.request)
                    elif name == "status":
                        data = f"{s.sequence} {s.state}\n".encode()
                    elif name == "error":
                        data = (s.error + "\n").encode()
                    elif name in ("backend", "capabilities"):
                        if fid.snapshot is None:
                            fid.snapshot = ((s.backend + "\n").encode() if name == "backend" else
                                            (json.dumps(self.agent.capabilities(s), indent=2) + "\n").encode())
                        data = fid.snapshot
                    else:
                        data = b"submit\ncancel\nreset\nclose\n"
                data = data[offset:offset+count]
            return pack("I", len(data)) + data
        if kind == 118:
            number, offset, count = r.unpack("IQI")
            data = r.take(count)
            r.end()
            fid = self.fid(number)
            if fid.mode is None or fid.mode & 3 not in (1, 2):
                raise ValueError("fid not open for writing")
            s = (fid.session if fid.path[-1:] == ("workspace",) and fid.session is not None
                 else self.agent.get(fid.path[0]))
            if len(fid.path) >= 2 and fid.path[1] == "resources":
                try:
                    if offset != 0:
                        raise ValueError("control messages require one complete write at offset zero")
                    result = await s.resources.write(fid.path[2:], data, time.monotonic()+5)
                except ValueError as exc:
                    self.remember_resource_result(fid.path[:-1],
                        {"state": "error", "confirmed": False, "error": str(exc)[:512]})
                    raise
                self.remember_resource_result(fid.path[:-1], result)
            elif fid.path[-1] == "workspace":
                if offset != 0 or not 1 <= len(data) <= 12288:
                    raise ValueError("workspace acknowledgment must be one bounded write")
                if s.workspace.acknowledge(fid, data):
                    fid.snapshot = None
            elif fid.path[-1] == "windows":
                if offset != 0 or not 1 <= len(data) <= 512:
                    raise ValueError("window acknowledgment must be one bounded write at offset zero")
                s.windows.acknowledge(fid, data)
                fid.snapshot = None
            elif fid.path[-1] == "request":
                self.agent.stage(s, offset, data)
            elif fid.path[-1] == "plumbing":
                if offset != 0 or data not in (b"on", b"off", b"on\n", b"off\n"):
                    raise ValueError("plumbing selection must be one on/off write at offset zero")
                self.agent.select_plumbing(s, data.decode().strip())
                fid.snapshot = None
            elif fid.path[-1] == "sources":
                if offset != 0 or data not in (b"on", b"off", b"on\n", b"off\n"):
                    raise ValueError("sources selection must be one on/off write at offset zero")
                self.agent.select_sources(s, data.decode().strip())
                fid.snapshot = None
            elif fid.path[-1] == "audio":
                if offset != 0 or data not in (b"on", b"off", b"on\n", b"off\n"):
                    raise ValueError("audio selection must be one on/off write at offset zero")
                self.agent.select_audio(s, data.decode().strip())
                fid.snapshot = None
            elif fid.path[-1] == "network":
                if offset != 0 or data not in (b"on", b"off", b"on\n", b"off\n"):
                    raise ValueError("network selection must be one on/off write at offset zero")
                self.agent.select_network(s, data.decode().strip())
                fid.snapshot = None
            elif fid.path[-1] == "vision":
                if offset != 0 or data not in (b"on", b"off", b"on\n", b"off\n"):
                    raise ValueError("vision selection must be one on/off write at offset zero")
                self.agent.select_vision(s, data.decode().strip())
                fid.snapshot = None
            elif fid.path[-1] == "backend":
                if offset != 0 or not 1 <= len(data) <= 64:
                    raise ValueError("backend name must be one write at offset zero (1–64 bytes)")
                self.agent.select_backend(s, data.decode("utf-8").strip())
                fid.snapshot = None
            elif fid.path[-1] == "ctl":
                command = data.decode().strip()
                if offset != 0:
                    raise ValueError("control command must be one write at offset zero")
                if command == "submit":
                    self.agent.submit(s)
                elif command == "cancel":
                    self.agent.cancel(s)
                elif command == "reset":
                    self.agent.reset(s)
                elif command == "close":
                    self.agent.close(s)
                else:
                    raise ValueError("unknown control command")
            else:
                raise ValueError("permission denied")
            return pack("I", count)
        if kind == 120:
            number, = r.unpack("I")
            r.end()
            self.release(self.fid(number))
            del self.fids[number]
            return b""
        if kind == 124:
            number, = r.unpack("I")
            r.end()
            stat = self.stat(self.fid(number).path)
            return pack("H", len(stat)) + stat
        raise ValueError("operation not supported")


async def serve(agent, host="127.0.0.1", port=5640):
    active = set()

    async def accept(reader, writer):
        if len(active) >= 32:
            writer.close()
            await writer.wait_closed()
            return
        connection = Connection(agent, reader, writer)
        active.add(connection)
        try:
            await connection.run()
        finally:
            active.discard(connection)

    server = await asyncio.start_server(accept, host, port, limit=MSIZE)
    address = server.sockets[0].getsockname()
    agent.resource_address = ("127.0.0.1" if address[0] == "0.0.0.0" else
                              "::1" if address[0] == "::" else address[0], address[1])
    return server
