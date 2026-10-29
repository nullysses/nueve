"""Filesystem-independent request state machine. All mutation is on one event loop."""
import asyncio
import math
import time
from dataclasses import dataclass, field

from .registry import BackendRegistry
from .windows import WindowBroker, current_window
from .resources import ResourceScope, current_resources
from .policy import TurnReport, current_report, current_vision
from .workspace import WorkspaceBroker

MAX_REQUEST = 16384
MAX_RESPONSE = 262144


@dataclass
class Session:
    id: int
    backend: str = "default"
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
    jobs: set = field(default_factory=set)
    windows: object = None
    resources: object = None
    runtime: object = None
    workspace: object = None
    vision_enabled: bool = False


class Agent:
    def __init__(self, backend=None, timeout=120, max_sessions=64, max_jobs=2, ttl=1800,
                 backends=None, default_backend=None, enable_windows=False, resources=None, workspace=None,
                 vision_policy='optional'):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("task timeout must be finite and nonnegative")
        if backends is None:
            if backend is None:
                raise ValueError("a backend is required")
            default_backend = default_backend or getattr(backend, "backend_name", "default")
            backends = {default_backend: backend}
        self.registry = BackendRegistry(backends, default_backend or next(iter(backends), None))
        if vision_policy not in ('optional', 'disabled'):
            raise ValueError('vision policy must be optional or disabled')
        self.vision_policy = vision_policy
        self.timeout = timeout
        self.max_sessions, self.max_jobs, self.ttl = max_sessions, max_jobs, ttl
        self.sessions = {}
        self.next_id = 1
        self.jobs = set()
        self.windows = WindowBroker() if enable_windows else None
        self.resources = resources
        self.workspaces = (workspace if isinstance(workspace, WorkspaceBroker) else WorkspaceBroker(workspace)) if workspace else None
        self.resource_address = None

    @property
    def backend(self):
        """Compatibility with existing host code configuring a single backend."""
        return self.registry.get(self.registry.default)

    @backend.setter
    def backend(self, backend):
        self.registry.backends[self.registry.default] = backend

    def select_backend(self, s, name):
        self.registry.get(name)  # validate everything before mutating any state
        if s.state == "running" or any(not job.done() for job in s.jobs):
            raise ValueError("backend busy: wait for inference and cleanup before switching")
        if s.writer is not None:
            raise ValueError("close the open request writer before switching backend")
        if s.history or s.request:
            raise ValueError("reset the conversation before switching backend")
        s.backend = name

    def capabilities(self, s):
        result = self.registry.describe(s.backend)
        backend = self.registry.get(s.backend)
        kind = result.get('kind')
        native_vision = kind == 'codex' and bool(getattr(backend, 'files', None))
        ollama_vision = kind == 'ollama' and bool(getattr(backend, 'vision', False) and getattr(backend, 'files', None))
        available = native_vision or ollama_vision
        enabled = self.vision_policy == 'optional' and available and s.vision_enabled
        result['vision_selection'] = {
            'policy': self.vision_policy if available else ('disabled' if self.vision_policy == 'disabled' else 'unavailable'),
            'available_for_selected_backend': available,
            'enabled': enabled,
            'selection': 'on' if s.vision_enabled else 'off',
            'startup_only': True,
            'host_selected': True,
            'guest_configurable': False,
        }
        if kind == 'ollama' and isinstance(result.get('vision'), dict):
            result['vision']['enabled'] = enabled and ollama_vision
            result['vision']['image_tool'] = 'guest_read_image' if enabled and ollama_vision else None
            if not result['vision']['image_tool']:
                result['operations'] = [op for op in result.get('operations', []) if op != 'guest_read_image']
        elif kind == 'codex' and isinstance(result.get('vision'), dict):
            result['vision']['enabled'] = enabled and native_vision
            result['vision']['selection'] = 'Codex CLI view_image feature'
        result["protocol"] = {"request_bytes": MAX_REQUEST, "response_bytes": MAX_RESPONSE,
                              "history_pairs": 10, "timeout_seconds": self.timeout or None, "deadline_enabled": bool(self.timeout),
                              "global_jobs": self.max_jobs, "conversations": self.max_sessions}
        result["cancellation"] = "abandons result; capacity reserved until worker and cleanup finish"
        if "windows" in result:
            result["windows"]["executor_connected"] = bool(s.windows and s.windows.owner is not None)
        if s.resources:
            result["resources"] = {"configured": True, "catalog": s.resources.catalog()}
        if s.resources and 'host' in s.resources.registry.resources:
            host=s.resources.registry.resources['host']
            result['host_workspace']=host.describe()
            result['permissions']=dict(result.get('permissions',{}),host_shell=True,host_shell_scope='isolated Debian /workspace; via resources/host/ctl')
        if s.workspace:
            result["workspace"] = s.workspace.snapshot()
            result["permissions"] = dict(result.get("permissions", {}),
                guest_shell={"configured": True, "available": result["workspace"]["available"],
                             "execution_host": "9front", "interface": f"/{s.id}/resources/workspace/ctl"})
            if result.get("kind") == "ollama":
                result["permissions"]["shell"] = result["workspace"]["available"]
        if s.runtime:
            result['runtime'] = s.runtime.public()
        return result

    def network_state(self, s):
        if s.workspace is None:
            return 'unavailable off\n'
        network = s.workspace.networking()
        return f"{network['policy']} {'on' if network['enabled'] else 'off'}\n"

    def select_network(self, s, value):
        if value not in ('on', 'off'):
            raise ValueError('network selection must be on or off')
        if s.state == 'running' or s.writer is not None or s.history or s.request:
            raise ValueError('choose networking before starting the workspace or conversation')
        if s.workspace is None:
            raise ValueError('guest workspace execution is not configured')
        s.workspace.select_network(value == 'on')

    def plumbing_state(self, s):
        if s.workspace is None:
            return 'unavailable off\n'
        plumbing = s.workspace.plumbing()
        return f"{plumbing['policy']} {plumbing['selection']}\n"

    def select_plumbing(self, s, value):
        if value not in ('on', 'off'):
            raise ValueError('plumbing selection must be on or off')
        if s.state == 'running' or s.writer is not None or s.history or s.request:
            raise ValueError('choose plumbing before starting the workspace or conversation')
        if s.workspace is None:
            raise ValueError('guest workspace execution is not configured')
        s.workspace.select_plumbing(value == 'on')

    def sources_state(self, s):
        if s.workspace is None:
            return 'unavailable off\n'
        sources = s.workspace.sources()
        return f"{sources['policy']} {sources['selection']}\n"

    def select_sources(self, s, value):
        if value not in ('on', 'off'):
            raise ValueError('sources selection must be on or off')
        if s.state == 'running' or s.writer is not None or s.history or s.request:
            raise ValueError('choose sources before starting the workspace or conversation')
        if s.workspace is None:
            raise ValueError('guest workspace execution is not configured')
        s.workspace.select_sources(value == 'on')

    def audio_state(self, s):
        if s.workspace is None:
            return 'unavailable off\n'
        audio = s.workspace.audio()
        return f"{audio['policy']} {audio['selection']}\n"

    def vision_state(self, s):
        backend = self.registry.get(s.backend)
        kind = getattr(backend, 'backend_name', None)
        available = ((kind == 'ollama' and bool(getattr(backend, 'vision', False) and getattr(backend, 'files', None)))
                     or (kind == 'codex' and bool(getattr(backend, 'files', None))))
        if self.vision_policy == 'disabled':
            return 'disabled off\n'
        return f"{'optional' if available else 'unavailable'} {'on' if s.vision_enabled else 'off'}\n"

    def select_vision(self, s, value):
        if value not in ('on', 'off'):
            raise ValueError('vision selection must be on or off')
        if s.state == 'running' or s.writer is not None or s.history or s.request:
            raise ValueError('choose vision before starting the conversation')
        if s.workspace and (s.workspace.config_frozen or s.workspace.owner or s.workspace.ready or s.workspace.closed):
            raise ValueError('vision is a startup choice; open a new conversation to change it')
        if self.vision_policy == 'disabled' and value == 'on':
            raise ValueError('vision is disabled by host configuration')
        if value == 'on' and self.vision_state(s).startswith('unavailable'):
            raise ValueError('selected backend has no configured image input')
        s.vision_enabled = value == 'on'

    def select_audio(self, s, value):
        if value not in ('on', 'off'):
            raise ValueError('audio selection must be on or off')
        if s.state == 'running' or s.writer is not None or s.history or s.request:
            raise ValueError('choose audio before starting the workspace or conversation')
        if s.workspace is None:
            raise ValueError('guest workspace execution is not configured')
        s.workspace.select_audio(value == 'on')

    def reset(self, s):
        if s.state == "running" or s.writer is not None:
            raise ValueError("request busy")
        s.history.clear()
        s.runtime = None
        s.request.clear()
        s.state, s.response, s.error = "idle", b"", ""

    def allocate(self):
        now = time.monotonic()
        for sid, s in list(self.sessions.items()):
            if s.state != "running" and now - s.touched > self.ttl:
                self.close(s)
        if len(self.sessions) >= self.max_sessions:
            raise ValueError("conversation limit reached; close an unused conversation")
        s = Session(self.next_id, backend=self.registry.default)
        if self.windows:
            s.windows = self.windows.channel()
        if self.workspaces:
            s.workspace = self.workspaces.channel()
        if self.resources:
            s.resources = ResourceScope(self.resources, s.id, s.windows, s.workspace)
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
        backend = self.registry.get(s.backend)
        native = getattr(backend, 'backend_name', None) == 'codex'
        s.runtime = TurnReport(getattr(getattr(backend, 'policy', None), 'mode', 'strict'), native=native)
        report_token = current_report.set(s.runtime)
        token = current_window.set((s.windows, asyncio.get_running_loop()) if s.windows else None)
        resource_token = current_resources.set((s.resources, asyncio.get_running_loop(), self.resource_address)
                                               if s.resources else None)
        vision_token = current_vision.set(s.vision_enabled and self.vision_policy == 'optional')
        try:
            job = asyncio.create_task(asyncio.to_thread(backend.chat, messages))
        finally:
            current_window.reset(token)
            current_resources.reset(resource_token)
            current_report.reset(report_token)
            current_vision.reset(vision_token)
        self.jobs.add(job)
        s.jobs.add(job)
        job.add_done_callback(self.jobs.discard)
        job.add_done_callback(s.jobs.discard)
        job.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
        s.task = asyncio.create_task(self._complete(s, job, messages, s.sequence))

    async def _complete(self, s, job, messages, sequence):
        try:
            answer = await asyncio.wait_for(asyncio.shield(job), self.timeout or None)
            if s.sequence != sequence:
                return
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("backend returned an empty or invalid answer")
            data = (answer.rstrip() + "\n").encode()
            if len(data) > MAX_RESPONSE:
                raise ValueError("answer exceeds response limit")
            s.response, s.state = data, "done"
            # Backend-added host evidence is rendered to the user, not fed back
            # as assistant-authored text that a model could imitate next turn.
            history_answer = getattr(answer, "history_text", answer)
            s.history = (messages + [{"role": "assistant", "content": history_answer}])[-20:]
        except asyncio.TimeoutError:
            s.runtime.stop('model deadline exceeded; worker cleanup may still be running')
            s.error, s.state = ("model deadline exceeded" + (s.runtime.summary() if s.runtime.mode == 'experimental' else ''))[:512], "error"
        except asyncio.CancelledError:
            return  # cancel() settles completion even if this task never started
        except Exception as exc:
            detail = str(exc)
            if '; completed ' not in detail:
                detail += s.runtime.summary()
            s.error, s.state = detail[:512], "error"
        finally:
            if s.sequence == sequence:
                if not s.completion.done():
                    s.completion.set_result((s.error, s.response))
                s.touched = time.monotonic()

    def cancel(self, s):
        if s.state == "running":
            if s.runtime:
                s.runtime.stop('request cancelled; worker may still complete accepted operations')
            s.error, s.state = ("request cancelled" + (s.runtime.summary() if s.runtime and s.runtime.mode == 'experimental' else ''))[:512], "error"
            s.completion.set_result((s.error, b""))
            s.task.cancel()

    def close(self, s):
        self.cancel(s)
        if s.resources:
            s.resources.closed = True
        if s.workspace:
            s.workspace.close()
        if s.windows:
            s.windows.close()
        self.sessions.pop(s.id, None)

    async def result(self, s):
        if s.state == "idle":
            raise ValueError("submit a request first")
        error, response = await asyncio.shield(s.completion)
        if error:
            raise ValueError(error)
        return response
