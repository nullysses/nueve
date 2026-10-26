"""Small STDIO MCP binding of the same resource filesystem client used by Qwen.

No API credentials, inference, shell execution, or alternate guest protocol.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time

# Invoked as an absolute script with python -I, outside the guest workspace.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agentfs.resources import ResourceClient, ResourceTools

MAX_LINE = 65536


def serve(client, deadline, input_stream, output_stream, max_calls=16):
    if type(max_calls) is not int or not 1 <= max_calls <= 128:
        raise ValueError('invalid resource call budget')
    deadline = deadline if deadline else float("inf")
    calls = 0
    mutation_unknown = False
    while True:
        line = input_stream.readline(MAX_LINE+1)
        if not line:
            return
        if len(line) > MAX_LINE or not line.endswith(b"\n"):
            return
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError("expected a JSON-RPC object")
        except (ValueError, UnicodeError):
            return
        if "id" not in message:
            continue  # notifications, including initialized; shutdown kills/reaps the process
        ident, method = message["id"], message.get("method")
        params = message.get("params", {})
        response = {"jsonrpc": "2.0", "id": ident}
        try:
            if not isinstance(params, dict):
                raise ValueError("invalid MCP parameters")
            if time.monotonic() >= deadline:
                raise ValueError("Nueve resource turn deadline exceeded")
            if method == "initialize":
                version = params.get("protocolVersion")
                supported = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
                response["result"] = {"protocolVersion": version if version in supported else supported[-1],
                                      "capabilities": {"tools": {}},
                                      "serverInfo": {"name": "nueve-resources", "version": "1"}}
            elif method == "ping":
                response["result"] = {}
            elif method == "tools/list":
                response["result"] = {"tools": [
                    {"name": schema["function"]["name"], "description": schema["function"]["description"],
                     "inputSchema": schema["function"]["parameters"],
                     "annotations": {"readOnlyHint": schema["function"]["name"] != "resource_write"}}
                    for schema in ResourceTools().schemas()]}
            elif method == "tools/call":
                calls += 1
                try:
                    if calls > max_calls:
                        raise ValueError(f"Nueve resource call budget exceeded ({max_calls} per turn)")
                    if mutation_unknown and params.get('name') == 'resource_write':
                        raise ValueError('previous resource outcome unknown; no automatic mutation retry in this invocation')
                    result = client.call(params.get("name"), params.get("arguments", {}), deadline)
                    response["result"] = {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
                except (ValueError, OSError) as exc:
                    if params.get('name') == 'resource_write' and (isinstance(exc, OSError) or any(
                            phrase in str(exc).lower() for phrase in ('timed out', 'outcome unknown', 'outcome may be unknown',
                                'disconnected', 'short control write', 'short resource write', 'rio window creation failed',
                                'resource 9p operation failed', 'connection failed', 'connection closed'))):
                        mutation_unknown = True
                    response["result"] = {"isError": True, "content": [{"type": "text", "text": str(exc)[:512]}]}
            else:
                response["error"] = {"code": -32601, "message": "method not supported"}
        except (ValueError, TypeError) as exc:
            response["error"] = {"code": -32602, "message": str(exc)[:512]}
        output_stream.write((json.dumps(response, ensure_ascii=False)+"\n").encode())
        output_stream.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("127.0.0.1", "::1"), required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--deadline", type=float, required=True)
    parser.add_argument('--max-calls', type=int, default=16)
    args = parser.parse_args()
    if (not args.session.isascii() or not args.session.isdigit() or not 1 <= args.port <= 65535
            or not math.isfinite(args.deadline) or args.deadline < 0 or not 1 <= args.max_calls <= 128):
        parser.error("invalid Nueve resource endpoint")
    serve(ResourceClient((args.host, args.port), args.session), args.deadline,
          sys.stdin.buffer, sys.stdout.buffer, args.max_calls)


if __name__ == "__main__":
    main()
