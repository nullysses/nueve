"""Backend contract and adapters; Ollama's HTTP details stay in this module."""
import json
import urllib.error
import urllib.request
from typing import Protocol

from .codex import Codex


class Backend(Protocol):
    def chat(self, messages: list[dict[str, str]]) -> str: ...


class Echo:
    def chat(self, messages):
        return "pong" if messages[-1]["content"].strip() == "ping" else messages[-1]["content"]


class Ollama:
    def __init__(self, model, url="http://127.0.0.1:11434", timeout=120):
        self.model, self.url, self.timeout = model, url.rstrip("/"), timeout
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def chat(self, messages):
        payload = json.dumps({"model": self.model, "messages": messages,
                              "stream": False, "options": {"num_predict": 1024}}).encode()
        req = urllib.request.Request(self.url + "/api/chat", payload,
                                     {"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("model response too large")
            obj = json.loads(raw)
            answer = obj["message"]["content"]
            if obj.get("done") is not True or not isinstance(answer, str) or not answer.strip():
                raise ValueError("incomplete or empty model response")
            return answer
        except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError(f"Ollama failure: {exc}") from exc
