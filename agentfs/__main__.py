import argparse
import asyncio
import logging
import math
import os
import subprocess

from .backends import Codex, Echo, Ollama
from .ninep import serve
from .protocol import Agent
from .guestfiles import GuestFiles, GuestMountError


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
    p.add_argument("--backend", choices=("ollama", "echo", "codex"), default=os.getenv("AGENT9_BACKEND", "ollama"))
    p.add_argument("--model", default=os.getenv("AGENT9_MODEL"))
    p.add_argument("--ollama-url", default=os.getenv("AGENT9_OLLAMA_URL", "http://127.0.0.1:11434"))
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("--guest-root", default=os.getenv("AGENT9_GUEST_ROOT"),
                   help="absolute host path of the writable 9P guest subtree")
    p.add_argument("--guest-path", default=os.getenv("AGENT9_GUEST_PATH"),
                   help="corresponding absolute path inside 9front")
    p.add_argument("--codex-workdir", default=os.getenv("AGENT9_CODEX_WORKDIR"),
                   help="absolute Codex cwd (required without --guest-root; must match it in writable mode)")
    p.add_argument("--codex-cli", default=os.getenv("AGENT9_CODEX_CLI", "codex"),
                   help="Codex executable path or command name, without arguments")
    args = p.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        p.error("timeout must be finite and positive")
    files = None
    if args.guest_root or args.guest_path:
        try:
            files = GuestFiles(args.guest_root, args.guest_path)
            files.verify_mount()
        except (OSError, ValueError, GuestMountError) as exc:
            p.error(str(exc))
    if args.backend == "codex":
        try:
            backend = Codex(args.codex_workdir or (files.root if files else None),
                            args.codex_cli, args.model, args.timeout, files=files)
        except (ValueError, OSError) as exc:
            p.error(str(exc))
        model = args.model or "CLI default"
    elif args.backend == "echo":
        backend, model = Echo(), args.model or "echo"
    else:
        model = args.model or discover_model()
        backend = Ollama(model, args.ollama_url, args.timeout, files=files)
    server = await serve(Agent(backend, args.timeout), args.host, args.port)
    logging.warning("agent9 listening on %s:%s backend=%s model=%s", args.host, args.port, args.backend, model)
    async with server:
        try:
            await server.serve_forever()
        finally:
            if files:
                files.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
