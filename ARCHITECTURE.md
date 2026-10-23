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
* `agentfs/codex.py`: optional host-side `Backend.chat(messages)` adapter using
  bounded, one-shot `codex exec`, a configured cwd, explicit sandbox, and final
  stdout text. Read-only by default; workspace-write on the explicit guest mount.
* `agentfs/guestfiles.py`: bounded descriptor-relative guest text operations and
  tool schemas shared with Ollama; host/guest mapping instructions for both models.
* `tools/guest_mount.py`: optional unprivileged 9P-to-FUSE bridge using Debian's
  fuse-python bindings. A guest-initiated export avoids QEMU forwarding changes.
* `agentfs/_codex_runner.py`: private per-invocation Linux supervisor; a child
  subreaper which terminates/reaps the CLI and descendants, including helpers
  that create separate sessions. No shell or Codex conversation state lives here.
* `guest/client.c`: native 9front C client using open/read/write and libbio.
  It reads the window console and prints responses to the same rio window.

No HTTP client, Python runtime, or model is installed in the guest. Model output
is displayed as text and is never interpreted as a command. The filesystem
exports only agent files and two fixed installation assets, never a host path or
shell endpoint. Loopback binding is intentional: this initial unauthenticated
service is for this local QEMU guest, not a multi-user or public network service.

Codex selection is server-wide and does not alter any filesystem files or
operations. Nueve's history is supplied once as JSON context to each fresh CLI
run; `--ephemeral` prevents a second persistent Codex session history. Model
commands use an explicit sandbox. Without guest file access it is read-only.
With `--guest-root` and `--guest-path`, cwd is the configured mounted subtree and
the sandbox is workspace-write, excluding extra `/tmp` and `$TMPDIR` write roots.
The configured working directory is
a context root, not read isolation from the rest of the host. Authentication,
inference network access, and CLI state stay with the Debian user.

The synchronous backend runs in the existing bounded worker slot. User
cancellation abandons its result without cancelling that worker. Codex enforces
its own invocation deadline and output limits; the slot is held until the
supervisor has terminated/reaped the process tree, even if the protocol has
already returned a cancellation or timeout error. The default Ollama behavior
and the original polling prototype remain unchanged.

## Writable guest namespace

The guest runs `guest/export-workspace.rc <guest-path> <host!port>` in the
background. It opens a TCP connection through `/net/tcp/clone` and serves
`exportfs -r <guest-path>` on that connection. Debian's loopback-only
`tools.guest_mount --listen-port` accepts it, acts as the 9P client, and maps the
scoped export into a real writable FUSE mount. No entire namespace or shell is
exported, no file copies are synchronized, and the old rio export is independent.
Existing kernel 9P mounts can also be used. Backend startup verifies the mount,
rejecting a local directory masquerading as a guest workspace.

GuestFiles pins the verified directory with an open descriptor, recording its
Linux mount ID, device, and inode. Path identity is rechecked during operations;
loss/replacement latches an error until the backend is restarted. Qwen opens
children relative to the pinned descriptor, never reopening its root by name
for traversal. Writable Codex's supervisor uses bubblewrap's `--bind-fd` to bind
that descriptor over the configured alias inside a private mount namespace.
This closes the race between checking the mount and using cwd/absolute paths;
namespace setup must succeed before the CLI runs. The adapter monitors the host
mapping and terminates/reaps the job on loss. Already-started operations can
finish on the original mount, without falling through to a host directory.
Normal unmount requires stopping services to release their pinned descriptors.

The bridge splits paths into Twalk requests of at most 16 names, including the
initial scoped subtree. Continuations reuse an unopened fid. A failed or partial
continuation clunks the intermediate fid without disturbing the scoped root.

Codex uses native host file tools on this mount. Ollama receives five function
schemas; Qwen requests operations, Nueve executes them on the same mount and
adds structured tool results to the next model call. Only final assistant text
returns to rio. Tool transcripts stay within the turn; retained conversation
history remains user/assistant pairs. Invalid tool paths/arguments return tool
errors and cannot escape the configured root. Loops, bytes, and time are bounded.

Model instructions explicitly identify Debian as the execution host, rio/9front
as the user interface, both namespace aliases, available operations, permissions,
and limits. The 9P request/response protocol is unchanged, with one additional
fixed installation asset (`export-workspace.rc`) and an optional server-address
argument to the guest launcher. Cancelling a turn still abandons its result;
completed file operations are durable and future operations may finish before
the backend deadline. No rollback or multi-client transaction is promised.
