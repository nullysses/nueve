# Architecture

## Inspected baseline (2026-10-22)

The repository initially contained only `agent9.py` and an empty editor backup.
The prototype reads all of `/mnt/agent9/text` every 500 ms, matches
`AGENT? <number> <question>`, deduplicates numbers in memory, and writes a canned
answer to `cons`. It is preserved unchanged.

The host mount is a 9P2000 TCP connection to localhost:1564, forwarding to
9front:564. The guest exports rio window 19 (`agent9`) through srvfs/exportfs.
This couples requests to editable terminal history, has no explicit transaction
boundary or error channel, and loses its deduplication state on restart.

`ollama list` found `qwen3:4b-instruct-2507-q4_K_M` on Debian.

## Structured interface

The new direction is guest → Debian: Debian serves a synthetic 9P2000 filesystem
on loopback:5640, and 9front mounts it at `/n/agent`. QEMU user networking makes
host loopback reachable as `10.0.2.2`. The old window export remains available
for the prototype and installation/testing; the new agent never reads rio text.

* `agentfs/ninep.py`: wire codec, fids, offsets, directory stat records, tags,
  flush, connection cleanup; no model logic.
* `agentfs/protocol.py`: bounded conversations, staged requests, explicit submit,
  completion/error state, cancellation, history; no 9P wire operations.
* `agentfs/backends.py`: configurable backend contract, local Ollama HTTP adapter,
  deterministic echo adapter for independent tests.
* `guest/client.c`: native 9front C client using open/read/write and libbio.
  It reads the window console and prints responses to the same rio window.

No HTTP client, Python runtime, or model is installed in the guest. Model output
is displayed as text and is never interpreted as a command. The filesystem
exports only agent files and two fixed installation assets, never a host path or
shell endpoint. Loopback binding is intentional: this initial unauthenticated
service is for this local QEMU guest, not a multi-user or public network service.
