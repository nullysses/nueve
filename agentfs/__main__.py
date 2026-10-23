import argparse
import asyncio
import logging
import os
import subprocess

from .backends import Echo, Ollama
from .ninep import serve
from .protocol import Agent


def discover_model():
    result = subprocess.run(["ollama", "list"], check=True, capture_output=True, text=True, timeout=10)
    models = [line.split()[0] for line in result.stdout.splitlines()[1:] if line.strip()]
    qwen = [name for name in models if "qwen" in name.lower()]
    if len(qwen) != 1:
        raise ValueError("set --model to an exact installed model identifier from ollama list")
    return qwen[0]


async def main():
    p = argparse.ArgumentParser(description="Serve a scoped agent filesystem over 9P2000")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5640)
    p.add_argument("--backend", choices=("ollama", "echo"), default=os.getenv("AGENT9_BACKEND", "ollama"))
    p.add_argument("--model", default=os.getenv("AGENT9_MODEL"))
    p.add_argument("--ollama-url", default=os.getenv("AGENT9_OLLAMA_URL", "http://127.0.0.1:11434"))
    p.add_argument("--timeout", type=float, default=120)
    args = p.parse_args()
    if args.timeout <= 0:
        p.error("timeout must be positive")
    model = args.model or (discover_model() if args.backend == "ollama" else "echo")
    backend = Echo() if args.backend == "echo" else Ollama(model, args.ollama_url, args.timeout)
    server = await serve(Agent(backend, args.timeout), args.host, args.port)
    logging.warning("agent9 listening on %s:%s backend=%s model=%s", args.host, args.port, args.backend, model)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
