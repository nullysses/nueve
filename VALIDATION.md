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
