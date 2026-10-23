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
