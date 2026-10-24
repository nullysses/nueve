"""Pinned 9P control/status nodes. No document, seek, truncate, or retry semantics."""
import errno
import threading
import time

from agentfs.ninep import pack
from tools.guest_mount import FileClient


class ResourceConnection:
    def __init__(self, host, port, subtree, control, status=None, max_write=512, read_bytes=4096):
        self.lock = threading.Lock()
        self.lost = False
        self.max_write, self.read_bytes = max_write, read_bytes
        self.client = FileClient(host, port, subtree, timeout=5)
        try:
            # Retain unopened fids, not pathnames to reopen after replacement.
            self.control = self.client.walk(control)
            self.status = self.client.walk(status) if status else None
        except BaseException:
            self.client.close()
            raise

    def close(self):
        self.lost = True
        self.client.close()

    def _remaining(self, deadline):
        if self.lost or self.client.sock.fileno() < 0:
            raise ValueError("resource 9P connection lost; restart after restoring its export")
        seconds = min(5, deadline-time.monotonic())
        if seconds <= 0:
            raise ValueError("resource deadline exceeded")
        self.client.sock.settimeout(seconds)
        return seconds

    def _open(self, source, mode, deadline):
        client = self.client
        fid = client.nextfid
        client.nextfid += 1
        self._remaining(deadline)
        client.rpc(110, pack("IIH", source, fid, 0))
        try:
            self._remaining(deadline)
            reply = client.rpc(112, pack("IB", fid, mode))
            reply.take(13)  # qid
            iounit = reply.unpack("I")[0]
            return fid, min(iounit or client.msize, client.msize-24)
        except BaseException:
            self._clunk(fid, deadline)
            raise

    def _clunk(self, fid, deadline):
        try:
            self._remaining(deadline)
            self.client.clunk(fid)
        except (ValueError, OSError):
            self.close()  # no reconnect/re-walk onto a different object

    def _operation(self, source, data, deadline):
        seconds = min(5, deadline-time.monotonic())
        if seconds <= 0:
            raise ValueError("resource deadline exceeded")
        if not self.lock.acquire(timeout=seconds):
            raise ValueError("resource busy; deadline exceeded")
        try:
            fid, limit = self._open(source, 1 if data is not None else 0, deadline)
            try:
                self._remaining(deadline)
                if data is None:
                    # One snapshot read. Length=0 does not mean empty, and a
                    # second read might wait for an event rather than EOF.
                    self.last_read_limit = min(self.read_bytes, limit)
                    return self.client.read(fid, 0, self.last_read_limit)
                if len(data) > limit:
                    raise ValueError("control message exceeds negotiated iounit; refusing to split it")
                count = self.client.write(fid, data, 0)  # exactly ONE Twrite
                if count != len(data):
                    raise ValueError("short control write; outcome unknown; message was not retried")
                return count
            finally:
                self._clunk(fid, deadline)
        except OSError as exc:
            if self.client.sock.fileno() < 0 or exc.errno in (errno.ETIMEDOUT, errno.ECONNRESET):
                self.close()
            raise ValueError("resource 9P operation failed: " + str(exc)[:256]) from None
        finally:
            self.lock.release()

    def write(self, data, deadline):
        if not isinstance(data, bytes) or not 1 <= len(data) <= self.max_write:
            raise ValueError("control message is empty or exceeds its byte limit")
        return self._operation(self.control, data, deadline)

    def read(self, deadline):
        if self.status is None:
            raise ValueError("resource has no readable service state")
        return self._operation(self.status, None, deadline)
