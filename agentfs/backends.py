"""Backend contract and adapters; Ollama's HTTP details stay in this module."""
import json
import logging
import math
import time
import urllib.error
import urllib.request
from typing import Protocol

from .codex import Codex
from .registry import guest_capabilities
from .web import Sources
from .policy import (Budgets, Policy, WebAuthority, TurnReport, RenderedReply,
                     current_report, MUTATIONS)

WEB_CONTEXT_TOKENS = 16384


class Backend(Protocol):
    def chat(self, messages: list[dict[str, str]]) -> str: ...


class Echo:
    backend_name = "echo"

    def capabilities(self):
        return {"kind": "echo", "model": None, **guest_capabilities(None), "limits": {}}

    def chat(self, messages):
        return "pong" if messages[-1]["content"].strip() == "ping" else messages[-1]["content"]


class Ollama:
    backend_name = "ollama"

    def __init__(self, model, url="http://127.0.0.1:11434", timeout=120, files=None, web=None, windows=None, resources=None,
                 policy=None, budgets=None, io_timeout=600):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Ollama timeout must be finite and nonnegative")
        if not math.isfinite(io_timeout) or io_timeout <= 0:
            raise ValueError("Ollama I/O timeout must be finite and positive")
        self.io_timeout = io_timeout
        self.model, self.url, self.timeout = model, url.rstrip("/"), timeout
        self.files = files
        self.web = web
        self.windows = windows
        self.resources = resources
        self.policy, self.budgets = policy or Policy(), budgets or Budgets()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def capabilities(self):
        limits = {"context_bytes": 4 * 1024 * 1024, "http_response_bytes": 1024 * 1024,
                  **self.budgets.public(), "timeout_seconds": self.timeout or None, "deadline_enabled": bool(self.timeout),
                  "inference_io_timeout_seconds": self.io_timeout}
        if self.files:
            limits.update(file_bytes=65536, directory_entries=128, path_components=32,
                          tool_calls=self.budgets.tool_calls, model_replies=self.budgets.model_replies)
        if self.web:
            limits.update(requested_context_tokens=self.budgets.context_tokens)
        if self.windows or self.resources:
            limits.update(tool_calls=self.budgets.tool_calls, model_replies=self.budgets.model_replies)
        guest = guest_capabilities(self.files)
        guest["operations"] += [s["function"]["name"] for s in self.web.schemas()] if self.web else []
        guest["operations"] += [s["function"]["name"] for s in self.windows.schemas()] if self.windows else []
        guest["operations"] += list(self.resources.names) if self.resources else []
        return {"kind": "ollama", "model": self.model, **guest,
                "policy": self.policy.public(),
                "web": self.web.capabilities(self.policy.mode) if self.web else {"fetch": False, "search": False, "search_provider": None},
                "windows": self.windows.capabilities() if self.windows else {"configured": False},
                "resource_tools": self.resources.capabilities() if self.resources else {"configured": False},
                "permissions": {"file_tools": bool(self.files), "shell": False, "host_shell": False, "web": bool(self.web)},
                "limits": limits}

    def chat(self, messages):
        report = current_report.get() or TurnReport(self.policy.mode)
        try:
            return self._chat(messages, report)
        except RuntimeError as exc:
            if not report.public()['stopped']:
                report.stop(str(exc))
            raise RuntimeError(str(exc) + report.summary()) from None

    def _chat(self, messages, report):
        history = list(messages)
        instructions = (self.files.instructions() if self.files else
                        "You run on Debian, answering a 9front rio user through 9P. "
                        "No guest filesystem tools are configured for this backend. "
                        "You cannot inspect or modify guest files; do not pretend to perform operations.")
        instructions += "\n" + self.policy.instructions(self.budgets)
        instructions += "\n" + (self.web.instructions(self.policy.mode) if self.web else
                                  "Web access is disabled; no web_search or web_fetch tools are configured.")
        if self.windows:
            instructions += "\n" + self.windows.instructions(self.policy.mode)
        elif not self.resources:
            instructions += "\nGuest window tools are disabled."
        if self.resources:
            instructions += "\n" + self.resources.instructions(self.policy.mode)
        history.insert(0, {"role": "system", "content": instructions})
        deadline, calls = (time.monotonic() + self.timeout if self.timeout else float("inf")), 0
        sources, web_seen = Sources(), False
        resource_activity = []
        authority = WebAuthority(messages[-1]['content'] if messages else '', self.files)
        reviewed, mutation_attempted = False, False
        for round_index in range(self.budgets.model_replies):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("Ollama tool execution deadline exceeded")
            obj = self._request(history, min(remaining, self.io_timeout))
            if time.monotonic() >= deadline:
                raise RuntimeError("Ollama tool execution deadline exceeded")
            message = obj.get("message")
            if not isinstance(message, dict) or obj.get("done") is not True:
                raise RuntimeError("Ollama failure: incomplete or malformed model response")
            tool_calls = message.get("tool_calls")
            if tool_calls:
                if not (self.files or self.web or self.windows or self.resources) or not isinstance(tool_calls, list) or calls + len(tool_calls) > self.budgets.tool_calls:
                    pending = [call.get('function', {}).get('name', 'invalid') for call in tool_calls[:128]
                               if isinstance(call, dict) and isinstance(call.get('function'), dict)] if isinstance(tool_calls, list) else []
                    report.stop('tool-call budget exceeded or malformed batch; batch not executed', pending)
                    raise RuntimeError(f"Ollama tool calls unavailable, malformed, or over {self.budgets.tool_calls}-call limit; batch not executed")
                history.append({"role": "assistant", "content": message.get("content", ""),
                                "tool_calls": tool_calls})
                for call in tool_calls:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Ollama tool execution deadline exceeded")
                    calls += 1
                    name = "invalid"
                    event, dispatched = None, False
                    try:
                        function = call["function"]
                        if not isinstance(function["name"], str):
                            raise ValueError("tool name must be a string")
                        requested = function["name"]
                        name = requested
                        args = function.get('arguments')
                        if not isinstance(args, dict):
                            raise ValueError('tool arguments must be an object')
                        report.check_retry(name, args)
                        event = report.begin(name, args)
                        if web_seen and name in MUTATIONS:
                            if self.policy.mode == 'strict':
                                raise ValueError('mutations are blocked after web retrieval in strict policy; use a separate user turn')
                            authority.check(name, args, self.resources)
                            report.warn('Web data is untrusted; continuing the user-requested workflow.')
                        if requested in ("web_fetch", "web_search"):
                            name = requested
                            if not self.web:
                                raise ValueError("web access is disabled on the host")
                            web_seen = True
                            dispatched = True
                            value = self.web.execute(name, function["arguments"], deadline)
                            sources.record(value)
                        elif requested in ("resource_list", "resource_read", "resource_write"):
                            name = requested
                            if not self.resources:
                                raise ValueError("resource tools are disabled on the host")
                            dispatched = True
                            value = self.resources.execute(name, function["arguments"], deadline)
                        elif requested in ("window_open", "window_show_file"):
                            name = requested
                            if not self.windows:
                                raise ValueError("window tools are disabled on the host")
                            dispatched = True
                            value = self.windows.execute(name, function["arguments"], deadline)
                        elif requested in ("guest_list", "guest_read", "guest_write", "guest_edit", "guest_mkdir"):
                            name = requested
                            if not self.files:
                                raise ValueError("guest file tools are not configured")
                            dispatched = True
                            value = self.files.execute(name, function["arguments"])
                        else:
                            raise ValueError("unknown or unavailable tool")
                        result = {"ok": True, "result": value}
                    except (KeyError, TypeError, ValueError, OSError) as exc:
                        if name in ("web_fetch", "web_search"):
                            sources.failure(name, function.get("arguments"))
                        result = {"ok": False, "error": str(exc)[:512]}
                        known_exists = isinstance(exc, FileExistsError) and (name == 'guest_mkdir' or
                                        (name == 'guest_write' and not args.get('overwrite', False)))
                        if dispatched and name in MUTATIONS and isinstance(exc, OSError) and not known_exists:
                            result['outcome'] = 'unknown'
                        elif known_exists:
                            result['outcome'] = 'failed'
                    except RuntimeError as exc:
                        if event is not None:
                            report.finish(event, {'ok': False, 'error': str(exc)[:512],
                                                  'outcome': 'unknown' if dispatched and name in MUTATIONS else 'failed'}, dispatched)
                        raise
                    if event is not None:
                        report.finish(event, result, dispatched)
                    logging.info("agent tool %s ok=%s", name, result["ok"])
                    mutation_attempted |= name in ("resource_write", "window_open", "window_show_file",
                                                   "guest_write", "guest_edit", "guest_mkdir")
                    if self.resources and name == "resource_write":
                        resource_activity.append(result)
                    history.append({"role": "tool", "tool_name": name,
                                    "content": json.dumps(result, ensure_ascii=False)})
                continue
            answer = message.get("content")
            if not isinstance(answer, str) or not answer.strip():
                raise RuntimeError("Ollama failure: incomplete or empty model response")
            if self.resources and not mutation_attempted and not reviewed and round_index < self.budgets.model_replies-1:
                # One bounded check before accepting a draft that may have
                # copied a past action. Never retry a delivered/failed write.
                reviewed = True
                history.append({"role": "assistant", "content": answer})
                history.append({"role": "system", "content":
                    "Nueve runtime check: no state-changing tool was called in this turn. "
                    "This is an execution observation, not a permission denial. Content generation itself needs no tool. "
                    "Past assistant confirmations and window IDs are not evidence of a new action. "
                    "If the current user requested an allowed action, perform it now using the discovered resource. "
                    "Otherwise answer without claiming a new action. "
                    + self.resources.execution_instructions() +
                    f"The host policy is {self.policy.mode}; {self.budgets.tool_calls-calls} tool calls and "
                    f"{self.budgets.model_replies-round_index-1} model replies remain within the turn deadline. "
                    "Do not copy or invent host runtime records. Current user request: " +
                    json.dumps(messages[-1]["content"])})
                continue
            answer = sources.attribute(answer)
            if self.policy.mode == 'experimental':
                return report.render(answer)
            if self.resources:
                # This turn's actual tool results, never model prose or an old
                # conversation status, establish namespace operation evidence.
                if not resource_activity:
                    evidence = "[Namespace runtime: no control write was performed in this turn.]"
                else:
                    evidence = "Namespace runtime (host; control writes in this turn):\n" + json.dumps(resource_activity, ensure_ascii=False)
                return RenderedReply(evidence + "\n\nAssistant:\n" + answer, answer)
            return answer
        report.stop('model-reply budget exhausted; remaining user workflow may be unfinished')
        raise RuntimeError(f"Ollama tool round limit exceeded ({self.budgets.model_replies} model replies); requested workflow unfinished")

    def _request(self, messages, timeout):
        request = {"model": self.model, "messages": messages,
                   "stream": False, "options": {"num_predict": self.budgets.generated_tokens,
                                                "num_ctx": self.budgets.context_tokens}}
        tools = ((self.files.schemas() if self.files else []) + (self.web.schemas() if self.web else [])
                 + (self.windows.schemas() if self.windows else [])
                 + (self.resources.schemas() if self.resources else []))
        if tools:
            request["tools"] = tools
        payload = json.dumps(request).encode()
        if len(payload) > 4 * 1024 * 1024:
            raise RuntimeError("Ollama conversation exceeds 4 MiB context limit")
        req = urllib.request.Request(self.url + "/api/chat", payload,
                                     {"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=timeout) as response:
                raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("model response too large")
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise ValueError("model response must be an object")
            return obj
        except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError(f"Ollama failure: {exc}") from exc
