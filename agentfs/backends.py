"""Backend contract and adapters; Ollama's HTTP details stay in this module."""
import json
import logging
import time
import urllib.error
import urllib.request
from typing import Protocol

from .codex import Codex
from .registry import guest_capabilities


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

    def __init__(self, model, url="http://127.0.0.1:11434", timeout=120, files=None):
        self.model, self.url, self.timeout = model, url.rstrip("/"), timeout
        self.files = files
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def capabilities(self):
        limits = {"context_bytes": 4 * 1024 * 1024, "http_response_bytes": 1024 * 1024,
                  "generated_tokens": 1024, "timeout_seconds": self.timeout}
        if self.files:
            limits.update(file_bytes=65536, directory_entries=128, path_components=32,
                          tool_calls=16, model_replies=9)
        return {"kind": "ollama", "model": self.model, **guest_capabilities(self.files),
                "permissions": {"file_tools": bool(self.files), "shell": False, "web": False},
                "limits": limits}

    def chat(self, messages):
        history = list(messages)
        instructions = (self.files.instructions() if self.files else
                        "You run on Debian, answering a 9front rio user through 9P. "
                        "No filesystem or web tools are configured for this backend. "
                        "You cannot inspect or modify guest files; do not pretend to perform operations.")
        history.insert(0, {"role": "system", "content": instructions})
        deadline, calls = time.monotonic() + self.timeout, 0
        for _ in range(9):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("Ollama tool execution deadline exceeded")
            obj = self._request(history, remaining)
            message = obj.get("message")
            if not isinstance(message, dict) or obj.get("done") is not True:
                raise RuntimeError("Ollama failure: incomplete or malformed model response")
            tool_calls = message.get("tool_calls")
            if tool_calls:
                if not self.files or not isinstance(tool_calls, list) or calls + len(tool_calls) > 16:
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
                        name = function["name"]
                        result = {"ok": True, "result": self.files.execute(name, function["arguments"])}
                    except (KeyError, TypeError, ValueError, OSError) as exc:
                        result = {"ok": False, "error": str(exc)[:512]}
                    logging.info("guest tool %s ok=%s", name, result["ok"])
                    history.append({"role": "tool", "tool_name": name,
                                    "content": json.dumps(result, ensure_ascii=False)})
                continue
            answer = message.get("content")
            if not isinstance(answer, str) or not answer.strip():
                raise RuntimeError("Ollama failure: incomplete or empty model response")
            return answer
        raise RuntimeError("Ollama tool round limit exceeded")

    def _request(self, messages, timeout):
        request = {"model": self.model, "messages": messages,
                   "stream": False, "options": {"num_predict": 1024}}
        if self.files:
            request["tools"] = self.files.schemas()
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
