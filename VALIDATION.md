# Live validation — 2026-10-22

Host: Debian `itztli`. Guest: running QEMU 9front, rio window 19, label `agent9`.

* `ollama list` returned `qwen3:4b-instruct-2507-q4_K_M` (ID `0edcdef34593`).
* Debian started `python3 -m agentfs` on `127.0.0.1:5640` with that discovered model.
* Inside rio, `srv -n tcp!10.0.2.2!5640 agentfs /n/agent` mounted the service;
  `ls /n/agent` showed `chat.rc`, `client.c`, and `clone`.
* The guest compiled the native client and opened conversation 2.
* A question entered in that client traveled via 9P request/ctl operations to
  Debian's Ollama adapter, and its response appeared in the same rio window.

Observed successful interaction:

```text
agent9 conversation 2; /reset clears history, /quit exits
you> Hello Qwen. Explain in one short sentence why files are a useful interface in Plan 9.
agent> In Plan 9, files are a useful interface because they provide a unified, consistent way to access and manipulate all system resources—such as devices, processes, and network services—through a single, simple model, making the system more flexible and easier to use.
you> Which operating system did I just ask about? Answer with its name only.
agent> Plan 9
you>
```

No inference service outside the host was used. The old transcript-polling
prototype was not used in this interaction. The exported rio keyboard was used
only to enter installation/test input; the compiled client performed all agent
IPC through the new mounted filesystem.

After the final fixes, the service was restarted, the guest reconnected through
`agentfs-final`, and `chat.rc` compiled the final client into a fresh directory.
The new conversation returned `Hello! 🌟` after being asked to remember `cacao`.
Asked for the remembered word in a follow-up, it returned `cacao`.
The final client was left running in the `agent9` window.

Automated validation: `python3 -m unittest discover -s tests -v` — 9 tests pass,
including real TCP 9P exchanges, a flushed blocking read, and model deadline
errors surfaced through 9P while the connection remains usable.

## Codex milestone — automated validation only

The repository instructions, architecture, implementation, guest client, and
existing tests were inspected before changes. `origin/master` matched the local
initial commit. There were no additional `AGENTS.md` instructions or checked-in
roadmap files; the requested milestone scope came from the task description.

Checked the official Codex non-interactive, CLI, and configuration documentation
and the locally installed CLI (`codex-cli 0.163.0`, `codex --help`,
`codex exec --help`). CLI help was inspected without invoking model inference.

`python3 -m unittest discover -s tests -v` passes all 19 tests: the original nine
and ten Codex/startup tests, with subcases for failures and output limits. Tests
use fake executables, including real Linux subprocess trees and TCP 9P exchanges.
They verify timeout/output cleanup, SIGKILL escalation, reaping of detached
children/grandchildren, unrelated-process isolation, full message context,
final-only responses, authentication/nonzero/empty-output errors, and accurate
capacity accounting after cancellation.

No live Codex model request or new live 9front/rio validation was performed for
this milestone. The Qwen/rio interaction above belongs to the earlier Ollama
implementation and is not evidence of a live Codex round trip. The native guest
client and filesystem protocol did not change.

## Writable guest workspace — independent live Codex and Qwen verification

Host: Debian `itztli`; guest: the same running 9front VM and `agent9` rio window.
The installed model was rediscovered with `ollama list` as
`qwen3:4b-instruct-2507-q4_K_M`. Codex CLI 0.163.0 was authenticated through
ChatGPT. These tests **did use live model inference**, unlike the earlier Codex
milestone's fake-executable checks.

Configured mapping:

* Guest: `/usr/glenda/nueve`
* Host: `/home/ulises/projects/9agent/.runtime/guest`
* Guest-initiated `exportfs -r` connection to Debian loopback:5644, mapped by
  `tools.guest_mount` through FUSE (`SOURCE=nueve9p`, writable, uncached metadata).
* Codex agent server: port 5641, explicit workspace-write on that guest mount.
* Ollama/Qwen agent server: port 5642, host-executed tools on the same mount.

Both tests were submitted **inside the native rio client** over the existing 9P
request/response filesystem. For Qwen, Debian logged successful `guest_write`,
`guest_edit`, and `guest_read` calls. It created `qwen-rio.txt` with
`QWEN_INITIAL`, edited `INITIAL` to `VERIFIED`, read it back, and returned the
final content and guest path. Codex independently created `codex-rio.txt` with
`CODEX_INITIAL`, edited it, and read the result using native file operations.
Its final response reported `CODEX_VERIFIED` and the full guest path.

After exiting each client, the guest's own `cat` confirmed the files:

```text
term% echo CODEX_GUEST_READBACK; cat /usr/glenda/nueve/codex-rio.txt; echo; echo QWEN_GUEST_READBACK; cat /usr/glenda/nueve/qwen-rio.txt; echo
CODEX_GUEST_READBACK
CODEX_VERIFIED
QWEN_GUEST_READBACK
QWEN_VERIFIED
```

A separate read through the host 9P mount returned exactly `CODEX_VERIFIED` and
`QWEN_VERIFIED` (both without trailing newline). The files remain in the guest
for inspection; preliminary test files were removed.

During setup, new connections to the old guest-forwarded export timed out. The
final workspace connection is guest-initiated and independent of that forward.
The original rio-only `/srv/agent9` export was restored after the experiment.
An early live Codex test exposed missing directory removal for sandbox temporary
placeholders; the bridge was fixed, restarted, and the successful rio test above
ran afterward without that cleanup error.

Automated regression checks: `python3 -m unittest discover -s tests -v` — 27
tests pass. The added cases exercise path confinement, symlink/hard-link/device
rejection, byte limits, overwrite/edit validation, structured Ollama tool results,
tool loop bounds, native Codex workspace-write arguments/file operations, mount
verification, and 9P stat parsing. These remain credential-free fake/local tests;
the live model and guest readbacks above are separate evidence.

The writable services were reloaded with the final capability instructions and
Codex sandbox settings (no additional writable roots, `/tmp`/`TMPDIR` excluded,
command network access disabled). The `agent9` rio client was left connected to
Codex on port 5641 at `you>`; Qwen remains available on port 5642. The original
read-only server on 5640 was left untouched. The 9P/FUSE bridge and setup asset
service remain running for this session; setup/export commands are in README.

## Review fixes: mount identity and deep walks (2026-10-22)

Automated check: `python3 -m unittest discover -s tests -v` — **36 tests pass,
no skips** on Debian, outside the restrictive execution sandbox. Also ran
`git diff --check` successfully.

New regression coverage uses a strict local 9P2000 export peer and the production
FUSE bridge on isolated temporary mounts. No running guest workspace was
unmounted or changed. Tests cover 16-, 17-, and 32-component paths, a long scoped
root, real create/write/stat/resize/read traffic, the 16-name Twalk ceiling,
partial/error continuation cleanup, and continued use of the scoped root fid.
The Qwen tool implementation creates, edits, and reads a 32-component file
through that bridge; after lazy detachment it refuses create, overwrite, edit,
read, and mkdir without changing the covered host directory. A replacement
mount requires a new backend instance. Ordinary directory replacement and a
replacement during leaf opening are also exercised.

Fake Codex executable tests exercise the actual bubblewrap supervisor. Detaching
after preflight but before namespace setup fails closed (this host's bwrap
rejects the changed binding). Detaching after the CLI starts leaves relative and
absolute accesses on the original guest export inside its private namespace;
the host mapping monitor then reports mount loss and terminates/reaps the CLI.
Tests assert that covered host files stay unchanged and the CLI PID is reaped.
Missing bwrap also fails closed before process launch. Existing deadline,
output-limit, detached-descendant cleanup, cancellation, and capacity tests pass.

These checks use fake inference only: **no live Codex or Qwen inference, real
9front export, or rio interaction was repeated for these review fixes**. Earlier
live validation above describes the preceding implementation. Running services
were left untouched; restart them (and the bridge for chunked walks) to load the
fixes. Writable Codex now needs bwrap with `--bind-fd` and permitted unprivileged
namespaces. Stop backend services before normal unmount to release pinned root
descriptors. Already-started operations may complete on the original mount;
changes remain nontransactional and are not rolled back.

## Milestone 2 — per-conversation selection and capabilities

Automated: `python3 -m unittest discover -s tests -v` — **45 tests pass, no
skips** on Debian. `git diff --check` passes. The nine new tests use fake
inference and real 9P sockets, covering default selection, discovery, separate
conversation histories, successful/reset-and-switch transitions, unknown names,
staged/open-writer/running/cleanup rejection without mutation, metadata read
snapshots, backend-specific startup models, curated credential-free capabilities,
and global capacity across both backends after cancellation and deadlines. All
mount detach/replacement, 32-component bridge walk, bounded subprocess output,
timeout, and detached-descendant cleanup regressions remain passing.

Live validation **did use real model inference**, independently of those tests:

* Rediscovered Ollama model `qwen3:4b-instruct-2507-q4_K_M` using `ollama list`.
  Codex CLI 0.163.0 reported authenticated through ChatGPT. Its model identifier
  was not explicitly configured; capabilities accurately report `model: null`
  with `model_source: CLI default (not discovered)`.
* Started one server on `127.0.0.1:5645`, default `codex`, with additional
  `ollama` and `echo` registrations, shared host mount
  `/home/ulises/projects/9agent/.runtime/guest` and guest subtree
  `/usr/glenda/nueve`. Existing servers and the workspace bridge were left
  running. The bridge's previously running process was not reloaded; current
  chunked-walk code was exercised by the automated isolated mounts above.
* Ran `rc /n/nueve-setup/chat.rc tcp!10.0.2.2!5645` inside the `agent9` rio
  window. 9front successfully compiled the updated C client. Conversation 1
  displayed `backend: codex`; `/backends` listed `codex`, `echo`, `ollama`.
  `/backend` displayed Codex's configured writable mapping, sandbox and limits.
* Codex independently created `m2-codex.txt` containing `M2_CODEX_BEFORE`, changed
  `BEFORE` to `VERIFIED`, read it back, and returned `M2_CODEX_VERIFIED` and the
  guest path. An attempted `/backend ollama` before reset was rejected with
  `reset the conversation before switching backend`.
* In that same conversation and client, `/reset` followed by `/backend ollama`
  printed `backend: ollama`. `/backend` showed the installed Qwen identifier,
  the same mapping, five guest tools, and limits. Qwen called `guest_write`,
  `guest_edit`, and `guest_read` successfully (confirmed by host tool logs),
  changing `m2-qwen.txt` from `M2_QWEN_BEFORE` to `M2_QWEN_VERIFIED` and returning
  its guest path. No reconnection or port change occurred between models.

After `/quit`, a separate guest-side command confirmed both results:

```text
term% echo M2_CODEX_GUEST_READBACK; cat /usr/glenda/nueve/m2-codex.txt; echo; echo M2_QWEN_GUEST_READBACK; cat /usr/glenda/nueve/m2-qwen.txt; echo
M2_CODEX_GUEST_READBACK
M2_CODEX_VERIFIED
M2_QWEN_GUEST_READBACK
M2_QWEN_VERIFIED
term%
```

The files remain for inspection. The combined server remains running on 5645;
rio is at the shell after the independent readback. Existing servers on
5640–5643 and the mounted workspace remain untouched.

The first live Codex file attempt exposed a wrapper compatibility issue:
native tool execution returned `Permission denied`, so that attempt did not
verify a write. A credential-free `pty.openpty()` probe reproduced failure when
the outer user namespace inherited host devpts, and success with a private
`--dev /dev`. The supervisor now supplies private devpts without changing the
workspace-write policy or pinned mount binding. The fake writable-Codex test
now allocates a PTY, and the successful live Codex test above ran after this
fix. The final full suite includes that regression. The old rio input cursor
also initially pointed into prior transcript text; moving it to the end allowed
normal native-client input. Transcript observation and keyboard injection were
installation/validation helpers only; every model request used request/ctl and
response over the mounted 9P service.

Remaining limits: registry/model/mapping configuration requires server restart;
selection waits for abandoned workers and cleanup; reset does not undo guest
file changes. Capabilities describe configuration rather than runtime health.
No new web tools, documentation retrieval, streaming, write permissions, or
packaging were added.
