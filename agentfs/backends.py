"""Backend contract and adapters; Ollama's HTTP details stay in this module."""
import json
import logging
import time
import urllib.error
import urllib.request
from typing import Protocol

from .codex import Codex
from .registry import guest_capabilities
from .web import Sources

WEB_CONTEXT_TOKENS = 16384


class RenderedReply(str):
    """User-visible runtime evidence is not assistant-authored history."""
    def __new__(cls, rendered, history_text):
        reply = super().__new__(cls, rendered)
        reply.history_text = history_text
        return reply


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

    def __init__(self, model, url="http://127.0.0.1:11434", timeout=120, files=None, web=None, windows=None, resources=None):
        self.model, self.url, self.timeout = model, url.rstrip("/"), timeout
        self.files = files
        self.web = web
        self.windows = windows
        self.resources = resources
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def capabilities(self):
        limits = {"context_bytes": 4 * 1024 * 1024, "http_response_bytes": 1024 * 1024,
                  "generated_tokens": 1024, "timeout_seconds": self.timeout}
        if self.files:
            limits.update(file_bytes=65536, directory_entries=128, path_components=32,
                          tool_calls=16, model_replies=9)
        if self.web:
            limits.update(tool_calls=16, model_replies=9, requested_context_tokens=WEB_CONTEXT_TOKENS)
        if self.windows or self.resources:
            limits.update(tool_calls=16, model_replies=9)
        guest = guest_capabilities(self.files)
        guest["operations"] += [s["function"]["name"] for s in self.web.schemas()] if self.web else []
        guest["operations"] += [s["function"]["name"] for s in self.windows.schemas()] if self.windows else []
        guest["operations"] += list(self.resources.names) if self.resources else []
        return {"kind": "ollama", "model": self.model, **guest,
                "web": self.web.capabilities() if self.web else {"fetch": False, "search": False, "search_provider": None},
                "windows": self.windows.capabilities() if self.windows else {"configured": False},
                "resource_tools": self.resources.capabilities() if self.resources else {"configured": False},
                "permissions": {"file_tools": bool(self.files), "shell": False, "web": bool(self.web)},
                "limits": limits}

    def chat(self, messages):
        history = list(messages)
        instructions = (self.files.instructions() if self.files else
                        "You run on Debian, answering a 9front rio user through 9P. "
                        "No guest filesystem tools are configured for this backend. "
                        "You cannot inspect or modify guest files; do not pretend to perform operations.")
        instructions += "\n" + (self.web.instructions() if self.web else
                                  "Web access is disabled; no web_search or web_fetch tools are configured.")
        if self.windows:
            instructions += "\n" + self.windows.instructions()
        elif not self.resources:
            instructions += "\nGuest window tools are disabled."
        if self.resources:
            instructions += "\n" + self.resources.instructions()
        history.insert(0, {"role": "system", "content": instructions})
        deadline, calls = time.monotonic() + self.timeout, 0
        sources, web_seen = Sources(), False
        resource_activity = []
        reviewed, mutation_attempted = False, False
        for round_index in range(9):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("Ollama tool execution deadline exceeded")
            obj = self._request(history, remaining)
            if time.monotonic() >= deadline:
                raise RuntimeError("Ollama tool execution deadline exceeded")
            message = obj.get("message")
            if not isinstance(message, dict) or obj.get("done") is not True:
                raise RuntimeError("Ollama failure: incomplete or malformed model response")
            tool_calls = message.get("tool_calls")
            if tool_calls:
                if not (self.files or self.web or self.windows or self.resources) or not isinstance(tool_calls, list) or calls + len(tool_calls) > 16:
                    raise RuntimeError("Ollama tool calls unavailable, malformed, or over 16-call limit")
                history.append({"role": "assistant", "content": message.get("content", ""),
                                "tool_calls": tool_calls})
                for call in tool_calls:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Ollama tool execution deadline exceeded")
                    calls += 1
                    name = "invalid"
                    try:
                        function = call["function"]
                        if not isinstance(function["name"], str):
                            raise ValueError("tool name must be a string")
                        requested = function["name"]
                        if requested in ("web_fetch", "web_search"):
                            name = requested
                            if not self.web:
                                raise ValueError("web access is disabled on the host")
                            web_seen = True
                            value = self.web.execute(name, function["arguments"], deadline)
                            sources.record(value)
                        elif requested in ("resource_list", "resource_read", "resource_write"):
                            name = requested
                            if not self.resources:
                                raise ValueError("resource tools are disabled on the host")
                            if web_seen and name == "resource_write":
                                raise ValueError("resource writes are blocked after web retrieval; use a separate user turn")
                            value = self.resources.execute(name, function["arguments"], deadline)
                        elif requested in ("window_open", "window_show_file"):
                            name = requested
                            if not self.windows:
                                raise ValueError("window tools are disabled on the host")
                            if web_seen:
                                raise ValueError("window operations are blocked after web retrieval; request in a separate user turn")
                            value = self.windows.execute(name, function["arguments"], deadline)
                        elif requested in ("guest_list", "guest_read", "guest_write", "guest_edit", "guest_mkdir"):
                            name = requested
                            if not self.files:
                                raise ValueError("guest file tools are not configured")
                            if web_seen and name in ("guest_write", "guest_edit", "guest_mkdir"):
                                raise ValueError("guest changes are blocked after web retrieval; request edits in a separate user turn")
                            value = self.files.execute(name, function["arguments"])
                        else:
                            raise ValueError("unknown or unavailable tool")
                        result = {"ok": True, "result": value}
                    except (KeyError, TypeError, ValueError, OSError) as exc:
                        if name in ("web_fetch", "web_search"):
                            sources.failure(name, function.get("arguments"))
                        result = {"ok": False, "error": str(exc)[:512]}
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
            if self.resources and not mutation_attempted and not reviewed and round_index < 8:
                # One bounded check before accepting a draft that may have
                # copied a past action. Never retry a delivered/failed write.
                reviewed = True
                history.append({"role": "assistant", "content": answer})
                history.append({"role": "system", "content":
                    "Nueve runtime check: no state-changing tool was called in this turn. "
                    "Past assistant confirmations and window IDs are not evidence of a new action. "
                    "If the current user requested an allowed action, perform it now using the discovered resource. "
                    "Otherwise answer without claiming a new action. Respect all permissions, web guards and budgets. "
                    "Do not copy or invent host runtime records. Current user request: " +
                    json.dumps(messages[-1]["content"])})
                continue
            answer = sources.attribute(answer)
            if self.resources:
                # This turn's actual tool results, never model prose or an old
                # conversation status, establish namespace operation evidence.
                if not resource_activity:
                    evidence = "[Namespace runtime: no control write was performed in this turn.]"
                else:
                    evidence = "Namespace runtime (host; control writes in this turn):\n" + json.dumps(resource_activity, ensure_ascii=False)
                return RenderedReply(evidence + "\n\nAssistant:\n" + answer, answer)
            return answer
        raise RuntimeError("Ollama tool round limit exceeded")

    def _request(self, messages, timeout):
        request = {"model": self.model, "messages": messages,
                   "stream": False, "options": {"num_predict": 1024}}
        if self.web:
            request["options"]["num_ctx"] = WEB_CONTEXT_TOKENS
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
