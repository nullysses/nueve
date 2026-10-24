"""Bounded, per-conversation guest window requests over the existing 9P mount."""
import asyncio
import hashlib
from contextvars import ContextVar
import math
import secrets
import time

current_window = ContextVar("nueve_window", default=None)
MAX_SECONDS = 5
MAX_TEXT = 65536
MAX_PENDING = 4


class WindowChannel:
    """Event-loop-owned channel; a single open executor fid owns the lease."""
    def __init__(self, broker):
        self.broker = broker
        self.owner = None
        self.pending = None
        self.changed = asyncio.Event()
        self.closed = False

    def claim(self, owner):
        if self.closed or self.owner is not None:
            raise ValueError("rio executor unavailable or already registered")
        self.owner = owner

    def disconnect(self, owner=None):
        if owner is not None and self.owner is not owner:
            return
        self.owner = None
        if self.pending is not None and not self.pending[2].done():
            self.pending[2].set_exception(ValueError("rio executor disconnected; operation outcome may be unknown"))
        self.changed.set()

    def close(self):
        self.closed = True
        self.disconnect()

    async def read(self, owner):
        while True:
            if self.closed or self.owner is not owner:
                raise ValueError("rio executor unavailable; reconnect the native client")
            if self.pending is not None and not self.pending[2].done():
                return self.pending[1]
            self.changed.clear()
            await self.changed.wait()

    def acknowledge(self, owner, data):
        if self.owner is not owner or self.pending is None:
            raise ValueError("no matching window operation")
        try:
            token, status, detail = data.decode("utf-8").strip().split(" ", 2)
        except (ValueError, UnicodeError):
            raise ValueError("invalid window acknowledgment") from None
        if token != self.pending[0] or status not in ("ok", "error") or len(data) > 512:
            raise ValueError("invalid or stale window acknowledgment")
        future = self.pending[2]
        if future.done():
            raise ValueError("window operation already completed")
        if status == "ok":
            if not detail.isascii() or not detail.isdigit() or not 0 < int(detail) <= 2147483647:
                raise ValueError("invalid created window ID")
            future.set_result({"created": True, "window_id": int(detail)})
        else:
            future.set_exception(ValueError("rio window creation failed: " + detail[:384]))

    async def request(self, operation, width, height, text, deadline):
        if self.closed or self.owner is None:
            raise ValueError("rio executor unavailable; start the updated native client in rio")
        if self.pending is not None or self.broker.active >= MAX_PENDING:
            raise ValueError("rio window operation capacity reached; try later")
        seconds = min(MAX_SECONDS, deadline - time.monotonic())
        if seconds <= 0:
            raise ValueError("window operation deadline exceeded")
        token = secrets.token_hex(16)
        packet = f"v1 {token} {operation} {width} {height} {len(text)}".encode().ljust(128, b" ") + text
        future = asyncio.get_running_loop().create_future()
        self.pending = (token, packet, future)
        self.broker.active += 1
        self.changed.set()
        try:
            return await asyncio.wait_for(asyncio.shield(future), seconds)
        except asyncio.TimeoutError:
            # Never redeliver an uncertain operation or let an old executor act
            # on the next turn. Reconnect creates a fresh lease/conversation.
            self.disconnect()
            raise ValueError("rio executor timed out; outcome unknown; do not retry automatically; reconnect client") from None
        except asyncio.CancelledError:
            self.disconnect()
            raise
        finally:
            if not future.done():
                future.cancel()
            elif not future.cancelled():
                future.exception()  # consume a disconnect error after timeout
            self.pending = None
            self.broker.active -= 1
            self.changed.set()


class WindowBroker:
    def __init__(self):
        self.active = 0

    def channel(self):
        return WindowChannel(self)


class WindowTools:
    def __init__(self, files=None):
        self.files = files

    def capabilities(self):
        return {"configured": True, "requires": "native client executor in this conversation's rio namespace",
                "operations": [s["function"]["name"] for s in self.schemas()],
                "file_scope": self.files.guest_path if self.files else None,
                "text_bytes": MAX_TEXT, "operation_seconds": MAX_SECONDS,
                "global_pending": MAX_PENDING, "per_conversation_pending": 1,
                "width_pixels": [160, 1600], "height_pixels": [100, 1200]}

    def instructions(self, policy='strict'):
        return ("Guest rio tools: window_open creates a real interactive shell window; window_show_file "
                "displays an authorized UTF-8 text file snapshot in a new interactive window. "
                "Call the tool, do not just explain commands. No shell command argument is accepted. "
                "The executor uses this conversation's rio namespace, including nested rio. "
                "Dimensions are optional: width 160–1600 and height 100–1200 pixels; rio chooses placement. "
                "Only a successful tool acknowledgment proves creation. Do not invent window IDs. "
                "On timeout the outcome is unknown: do not retry automatically. No resize/delete tools exist. "
                + ("After web retrieval, experimental policy permits current-user-requested windows with a host warning. "
                   if policy == 'experimental' else
                   "Window tools are blocked after web retrieval in the same turn under strict policy. ")
                + (f"File paths must be within {self.files.guest_path}; text is limited to 65536 bytes, no links or binary files."
                   if self.files else "File display is unavailable: no authorized guest workspace is configured."))

    def schemas(self):
        dimensions = {"width": {"type": "integer", "minimum": 160, "maximum": 1600},
                      "height": {"type": "integer", "minimum": 100, "maximum": 1200}}
        definitions = [("window_open", "Create a native interactive rio window", dimensions, [])]
        if self.files:
            definitions.append(("window_show_file", "Display an authorized text file in a new rio window",
                                {**dimensions, "path": {"type": "string"}}, ["path"]))
        return [{"type": "function", "function": {"name": name, "description": description,
                 "parameters": {"type": "object", "properties": properties, "required": required,
                                "additionalProperties": False}}}
                for name, description, properties, required in definitions]

    def execute(self, name, args, deadline):
        if not isinstance(args, dict) or name not in ("window_open", "window_show_file"):
            raise ValueError("invalid window operation or arguments")
        allowed = {"width", "height"} | ({"path"} if name == "window_show_file" else set())
        if args.keys() - allowed or (name == "window_show_file" and "path" not in args):
            raise ValueError("unexpected or missing window arguments")
        for key, low, high in (("width", 160, 1600), ("height", 100, 1200)):
            if key in args and (type(args[key]) is not int or not low <= args[key] <= high):
                raise ValueError(f"{key} must be an integer between {low} and {high}")
        if not math.isfinite(deadline) or deadline <= time.monotonic():
            raise ValueError("window operation deadline exceeded")
        context = current_window.get()
        if context is None:
            raise ValueError("rio executor unavailable; use the updated native client")
        channel, loop = context
        text = b""
        if name == "window_show_file":
            if not self.files:
                raise ValueError("no guest workspace is configured for file display")
            content = self.files.execute("guest_read", {"path": args["path"]})["content"]
            if any(not c.isprintable() and c not in "\n\r\t" for c in content):
                raise ValueError("window display supports plain UTF-8 text only")
            text = content.encode("utf-8")
            if len(text) > MAX_TEXT:
                raise ValueError("window text exceeds 65536 bytes")
        result = asyncio.run_coroutine_threadsafe(
            channel.request("show" if name == "window_show_file" else "open",
                            args.get("width", 0), args.get("height", 0), text, deadline), loop)
        # request() owns the deadline and capacity until its finally completes.
        outcome = result.result()
        if name == 'window_show_file':
            # The acknowledgment follows native text readback. Retain evidence
            # for that exact transmitted snapshot, not a later pathname read.
            outcome = {**outcome, 'displayed_bytes': len(text),
                       'displayed_sha256': hashlib.sha256(text).hexdigest()}
        return outcome
