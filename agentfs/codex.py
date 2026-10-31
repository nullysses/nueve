"""One-shot Codex CLI adapter for the Debian host (Linux, stdlib only)."""
import json
import math
import re
import os
from pathlib import Path
import selectors
import shutil
import signal
import subprocess
import sys
import time

from .protocol import MAX_RESPONSE
from .registry import guest_capabilities
from .guestfiles import MAX_ARTIFACT
from .resources import current_resources, drain_resources
from .policy import Policy, Budgets, current_vision

MAX_STDOUT = MAX_RESPONSE - 1  # protocol adds a trailing newline
MAX_STDERR = 65536
MAX_CONTEXT = 4 * 1024 * 1024


class Codex:
    backend_name = "codex"

    def __init__(self, workdir, executable="codex", model=None, timeout=120,
                 max_stdout=MAX_STDOUT, max_stderr=MAX_STDERR, files=None, resources=None, policy=None, budgets=None):
        if not workdir or not Path(workdir).is_absolute() or not Path(workdir).is_dir():
            raise ValueError("Codex workdir must be an explicit existing absolute directory")
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Codex timeout must be finite and nonnegative (0 disables the overall deadline)")
        if not 0 < max_stdout <= MAX_STDOUT or not 0 < max_stderr <= MAX_STDERR:
            raise ValueError("invalid Codex output limits")
        if sys.platform != "linux":
            raise ValueError("Codex backend requires the Linux host")
        self.workdir = str(Path(workdir).resolve())
        if files and self.workdir != files.root:
            raise ValueError("Codex workdir must equal the configured guest root in writable mode")
        self.files = files
        self.resources = resources
        self.policy, self.budgets = policy or Policy(), budgets or Budgets()
        self.executable, self.model, self.timeout = executable, model, timeout
        self.max_stdout, self.max_stderr = max_stdout, max_stderr
        self.reported_model = None

    def capabilities(self):
        limits = {"context_bytes": MAX_CONTEXT, "stdout_bytes": self.max_stdout,
                  "stderr_bytes": self.max_stderr, "timeout_seconds": self.timeout or None, "deadline_enabled": bool(self.timeout)}
        if self.files:
            limits.update(file_bytes=MAX_ARTIFACT, directory_entries=128)
        guest = guest_capabilities(self.files, native=True)
        if self.resources:
            guest["operations"] += list(self.resources.names)
            limits.update(resource_calls=self.budgets.tool_calls)
        return {"kind": "codex", "model": self.model or self.reported_model,
                "vision": {"input": "native view_image on host-mapped workspace PNGs", "model_support_verified": False, "capture": "topng through guest workspace execution"}, 'policy': self.policy.public(),
                'budget_scope': 'one CLI invocation; resource MCP calls counted; native CLI tool/reply/token counts not observed',
                "windows": {"configured": False},
                "resource_tools": self.resources.capabilities() if self.resources else {"configured": False},
                "model_source": "configured" if self.model else "CLI startup report" if self.reported_model else "CLI default (pending first invocation)",
                **guest,
                "host_operations": ["native read-only tools"] if not self.files else ["native tools"],
                "permissions": {"sandbox": "workspace-write" if self.files else "read-only",
                                "host_read_isolation": False, "web_search": False,
                                "extra_writable_roots": []}, "limits": limits}

    def chat(self, messages):
        try:
            if self.files:
                with self.files.pinned_root() as root_fd:
                    return self._chat(messages, root_fd)
            return self._chat(messages)
        finally:
            context = current_resources.get()
            if self.resources and context is not None:
                drain_resources(context)

    def _chat(self, messages, root_fd=None):
        # JSON preserves roles, order, Unicode, and multiline content without
        # letting prompt text become argv or shell syntax. No resume/session ID.
        environment = (self.files.instructions(codex=True) if self.files else
                       f"You run on Debian in {self.workdir}, answering a 9front rio user through 9P. "
                       "Your native file tools are read-only. No guest subtree is configured; "
                       "do not claim you can inspect or edit the guest filesystem.")
        environment += '\n' + self.policy.instructions(self.budgets, native=True)
        vision_enabled = current_vision.get()
        if self.files and vision_enabled is False:
            environment += "\nHost-selected visual input is off for this conversation. Codex view_image is disabled for this invocation; do not claim to inspect pixels. "
        elif self.files and vision_enabled is True:
            environment += "\nHost-selected visual input is on for this conversation. Codex view_image is enabled; inspect only authorized guest-workspace images and do not claim visual inspection without a successful tool result. "
        environment += ("\n" + self.resources.instructions(self.policy.mode) +
                        " Use the configured nueve MCP resource_* tools for namespace I/O; "
                        "native document editing/redirection is not the control interface."
                        if self.resources else
                        "\nNo rio window-control tool is available to this Codex adapter; do not claim to open guest windows. ")
        prompt = (environment +
                  "\nAnswer the latest user message in the following Nueve conversation. "
                  "Use earlier messages as conversation context. Return only your final "
                  "answer to the user.\nConversation (JSON):\n"
                  + json.dumps(messages, ensure_ascii=False)).encode("utf-8")
        if len(prompt) > MAX_CONTEXT:
            raise RuntimeError("Codex context exceeds 4 MiB limit")
        executable = shutil.which(self.executable)
        if executable is None:
            raise RuntimeError(f"Codex CLI not found or not executable: {self.executable}")
        executable = os.path.abspath(executable)
        argv = [executable, "exec", "--ignore-user-config", "--ephemeral",
                "--sandbox", "workspace-write" if self.files else "read-only", "--cd", self.workdir,
                "--skip-git-repo-check", "--color", "never",
                "-c", 'approval_policy="never"', "-c", 'web_search="disabled"']
        if vision_enabled is not None:
            argv += ["--enable" if vision_enabled else "--disable", "view_image"]
        if self.files:
            argv += ["-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
                     "-c", "sandbox_workspace_write.exclude_slash_tmp=true",
                     "-c", "sandbox_workspace_write.writable_roots=[]",
                     "-c", "sandbox_workspace_write.network_access=false"]
        if self.model:
            argv += ["--model", self.model]
        deadline = time.monotonic() + self.timeout if self.timeout else float("inf")
        if self.resources:
            context = current_resources.get()
            if context is None or context[2] is None:
                raise RuntimeError("Codex namespace resources require a running Nueve conversation")
            scope, _, address = context
            proxy = str(Path(__file__).with_name("resource_mcp.py"))
            # Project files are guest-writable. Do not merge their server/env
            # or plugin declarations into this host-owned resource connection.
            argv += ["-c", "mcp_servers={}", "-c", "plugins={}"]
            # Absolute trusted code + isolated Python: never import guest cwd
            # modules or persist account/user MCP configuration.
            values = {"command": sys.executable,
                      "args": ["-I", proxy, "--host", address[0], "--port", str(address[1]),
                               "--session", scope.sid, "--deadline", str(deadline if self.timeout else 0),
                               "--max-calls", str(self.budgets.tool_calls)],
                      "cwd": str(Path(__file__).resolve().parent.parent),
                      "enabled_tools": list(self.resources.names), "required": True,
                      "startup_timeout_sec": 5, "tool_timeout_sec": 8,
                      "default_tools_approval_mode": "approve"}
            for key, value in values.items():
                argv += ["-c", f"mcp_servers.nueve.{key}=" + json.dumps(value)]
        argv.append("-")
        runner_args = []
        if self.files:
            bubblewrap = shutil.which("bwrap")
            if bubblewrap is None:
                raise RuntimeError("Writable Codex requires bubblewrap (bwrap with --bind-fd support)")
            runner_args = ["--guest-root", str(root_fd), self.workdir,
                           os.path.abspath(bubblewrap), "--"]
            self.files.assert_live()
        try:
            runner = str(Path(__file__).with_name("_codex_runner.py"))
            proc = subprocess.Popen([sys.executable, runner, *runner_args, *argv],
                                    cwd="/" if self.files else self.workdir, shell=False,
                                    pass_fds=(root_fd,) if self.files else (),
                                    env={k: v for k, v in os.environ.items() if k != "AGENT9_BRAVE_API_KEY"},
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, start_new_session=True)
        except OSError as exc:
            raise RuntimeError(f"Cannot start Codex CLI: {exc}") from exc
        try:
            stdout, stderr = self._exchange(proc, prompt, deadline)
            # The CLI startup header is host diagnostics, never assistant text.
            # Stop before the prompt/tool transcript to avoid accepting a model's claim.
            header = stderr.decode("utf-8", errors="replace").split("--------")
            if len(header) >= 3:
                match = re.search(r"(?m)^model: ([A-Za-z0-9._:/-]{1,128})\s*$", header[1])
                if match:
                    self.reported_model = match.group(1)
            if self.files:
                self.files.assert_live()
            if proc.returncode:
                detail = " ".join(stderr.decode("utf-8", errors="replace").split())
                detail = "".join(c for c in detail if c.isprintable())[-384:]
                raise RuntimeError(f"Codex exited with status {proc.returncode}: {detail or 'no diagnostics'}")
            try:
                answer = stdout.decode("utf-8")
            except UnicodeDecodeError:
                raise RuntimeError("Codex final response is not valid UTF-8") from None
            if not answer.strip():
                raise RuntimeError("Codex returned an empty final response")
            return answer
        finally:
            try:
                # SIGTERM asks the private subreaper to terminate its entire
                # tree, escalate after 200 ms, and reap even detached children.
                # Wait for that cleanup before releasing backend capacity.
                if proc.poll() is None:
                    proc.send_signal(signal.SIGTERM)
                proc.wait()
            finally:
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    stream.close()

    def _exchange(self, proc, prompt, deadline):
        buffers = {"stdout": bytearray(), "stderr": bytearray()}
        limits = {"stdout": self.max_stdout, "stderr": self.max_stderr}
        offset = 0
        with selectors.DefaultSelector() as selector:
            for stream, name in ((proc.stdin, "stdin"), (proc.stdout, "stdout"),
                                 (proc.stderr, "stderr")):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_WRITE if name == "stdin"
                                  else selectors.EVENT_READ, name)
            while selector.get_map() or proc.poll() is None:
                if self.files:
                    self.files.assert_live()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("Codex execution deadline exceeded")
                for key, _ in selector.select(min(remaining, 0.05)):
                    stream, name = key.fileobj, key.data
                    if name == "stdin":
                        try:
                            offset += os.write(stream.fileno(), prompt[offset:offset+4096])
                        except BrokenPipeError:
                            offset = len(prompt)
                        except BlockingIOError:
                            continue
                        if offset == len(prompt):
                            selector.unregister(stream)
                            stream.close()
                    else:
                        try:
                            data = os.read(stream.fileno(), min(8192, limits[name] - len(buffers[name]) + 1))
                        except BlockingIOError:
                            continue
                        if not data:
                            selector.unregister(stream)
                            continue
                        if len(buffers[name]) + len(data) > limits[name]:
                            raise RuntimeError(f"Codex {name} exceeds {limits[name]} byte limit")
                        buffers[name].extend(data)
            return bytes(buffers["stdout"]), bytes(buffers["stderr"])
