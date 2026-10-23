"""Private one-operation network worker; supervisor enforces the hard deadline."""
import http.client
import json
from pathlib import Path
import sys
import time

# Runnable by absolute filename, independently of the server's cwd.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agentfs.web import MAX_OUTPUT, WebError, fetch, search


def main():
    # Stdlib bounds header lines/count; additionally cap total accepted headers.
    http.client._MAXLINE = 8192
    http.client._MAXHEADERS = 64
    try:
        payload = json.loads(sys.stdin.buffer.read(16385))
        deadline = time.monotonic() + min(15, float(payload["timeout"]))
        args = payload["arguments"]
        if payload["name"] == "web_fetch":
            result = fetch(args["url"], deadline)
        elif payload["name"] == "web_search":
            result = search(args["query"], args["count"], payload["key"], deadline)
        else:
            raise WebError("unknown web operation")
        reply = {"ok": True, "result": result}
    except WebError as exc:
        reply = {"ok": False, "error": str(exc)}
    except Exception:
        # Never return exception repr(), HTTP error bodies, queries or headers.
        reply = {"ok": False, "error": "web retrieval failed (DNS, network, TLS or malformed response)"}
    raw = json.dumps(reply, ensure_ascii=False).encode()
    if len(raw) > MAX_OUTPUT:
        raw = b'{"ok":false,"error":"web result exceeds output limit"}'
    sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    main()
