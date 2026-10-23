import os
import re
import time
from pathlib import Path

root = Path("/mnt/agent9")
pattern = re.compile(r"^AGENT\? (\d+) (.+)$", re.M)

def requests():
    text = (root / "text").read_text(errors="replace")
    return {
        int(m.group(1)): m.group(2)
        for m in pattern.finditer(text)
    }

def reply(message):
    fd = os.open(root / "cons", os.O_WRONLY)
    try:
        os.write(fd, (message + "\n").encode())
    finally:
        os.close(fd)

seen = set(requests())

print("Agent9 bridge listening...")

while True:
    try:
        for number, question in requests().items():
            if number in seen:
                continue
            seen.add(number)

            answer = "pong" if question == "ping" else f"Received: {question}"
            reply(f"[agent9 #{number}] {answer}")
    except OSError as exc:
        print(f"9P error: {exc}")

    time.sleep(0.5)
