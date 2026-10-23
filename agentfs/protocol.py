"""Filesystem-independent request state machine. All mutation is on one event loop."""
import asyncio
import time
from dataclasses import dataclass, field

MAX_REQUEST = 16384
MAX_RESPONSE = 262144


@dataclass
class Session:
    id: int
    request: bytearray = field(default_factory=bytearray)
    response: bytes = b""
    error: str = ""
    state: str = "idle"
    sequence: int = 0
    history: list = field(default_factory=list)
    completion: object = None
    task: object = None
    touched: float = field(default_factory=time.monotonic)
    writer: object = None


class Agent:
    def __init__(self, backend, timeout=120, max_sessions=64, max_jobs=2, ttl=1800):
        self.backend, self.timeout = backend, timeout
        self.max_sessions, self.max_jobs, self.ttl = max_sessions, max_jobs, ttl
        self.sessions = {}
        self.next_id = 1
        self.jobs = set()

    def allocate(self):
        now = time.monotonic()
        for sid, s in list(self.sessions.items()):
            if s.state != "running" and now - s.touched > self.ttl:
                self.close(s)
        if len(self.sessions) >= self.max_sessions:
            raise ValueError("conversation limit reached; close an unused conversation")
        s = Session(self.next_id)
        self.next_id += 1
        self.sessions[s.id] = s
        return s

    def get(self, sid):
        try:
            s = self.sessions[int(sid)]
        except (KeyError, ValueError):
            raise ValueError("conversation does not exist") from None
        s.touched = time.monotonic()
        return s

    def stage(self, s, offset, data):
        if s.state == "running":
            raise ValueError("request is running")
        if offset != len(s.request):
            raise ValueError("request writes must be sequential")
        if offset + len(data) > MAX_REQUEST:
            raise ValueError("request exceeds 16384 bytes")
        s.request.extend(data)

    def submit(self, s):
        if s.state == "running":
            raise ValueError("request is running")
        if s.writer is not None:
            raise ValueError("close request before submit")
        try:
            prompt = s.request.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("request must be UTF-8") from None
        if not prompt.strip() or "\0" in prompt:
            raise ValueError("request must contain nonempty text without NUL")
        if len(self.jobs) >= self.max_jobs:
            raise ValueError("model busy; try again later")
        s.sequence += 1
        s.state, s.error, s.response = "running", "", b""
        s.completion = asyncio.get_running_loop().create_future()
        messages = s.history + [{"role": "user", "content": prompt}]
        # Reserve capacity synchronously, before another submit can race us.
        job = asyncio.create_task(asyncio.to_thread(self.backend.chat, messages))
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)
        job.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
        s.task = asyncio.create_task(self._complete(s, job, messages, s.sequence))

    async def _complete(self, s, job, messages, sequence):
        try:
            answer = await asyncio.wait_for(asyncio.shield(job), self.timeout)
            if s.sequence != sequence:
                return
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("backend returned an empty or invalid answer")
            data = (answer.rstrip() + "\n").encode()
            if len(data) > MAX_RESPONSE:
                raise ValueError("answer exceeds response limit")
            s.response, s.state = data, "done"
            s.history = (messages + [{"role": "assistant", "content": answer}])[-20:]
        except asyncio.TimeoutError:
            s.error, s.state = "model deadline exceeded", "error"
        except asyncio.CancelledError:
            return  # cancel() settles completion even if this task never started
        except Exception as exc:
            s.error, s.state = str(exc)[:512], "error"
        finally:
            if s.sequence == sequence:
                if not s.completion.done():
                    s.completion.set_result((s.error, s.response))
                s.touched = time.monotonic()

    def cancel(self, s):
        if s.state == "running":
            s.error, s.state = "request cancelled", "error"
            s.completion.set_result((s.error, b""))
            s.task.cancel()

    def close(self, s):
        self.cancel(s)
        self.sessions.pop(s.id, None)

    async def result(self, s):
        if s.state == "idle":
            raise ValueError("submit a request first")
        error, response = await asyncio.shield(s.completion)
        if error:
            raise ValueError(error)
        return response
