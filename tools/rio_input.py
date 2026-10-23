"""Installation/test helper for the existing rio export, never part of agentfs.

Temporarily selects the window labeled agent9, injects keyboard characters, then
closes the global keyboard tap immediately. No transcript parsing or daemon.
"""
import argparse
import os
from pathlib import Path
from tools.p9client import Client


def send(text, mount=None):
    events = b"".join(b"c" + ch.encode() + b"\0" for ch in text)
    if mount:
        root = Path(mount)
        if (root / "label").read_text().strip() != "agent9":
            raise RuntimeError("exported window is not labeled agent9")
        for name, data in (("wctl", b"current"), ("kbdtap", events)):
            fd = os.open(root / name, os.O_WRONLY)
            try:
                if os.write(fd, data) != len(data):
                    raise RuntimeError("short rio input write")
            finally:
                os.close(fd)
        return
    c = Client(port=1564, timeout=10)
    try:
        if c.get("label").decode().strip() != "agent9":
            raise RuntimeError("exported window is not labeled agent9")
        c.put("wctl", b"current")
        c.put("kbdtap", events)
    finally:
        c.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("text")
    p.add_argument("--enter", action="store_true")
    p.add_argument("--mount", help="use an existing mounted export instead of a fresh TCP connection")
    args = p.parse_args()
    send(args.text + ("\n" if args.enter else ""), args.mount)
