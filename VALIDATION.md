# Live validation — 2026-10-22

## Experimental workflow policy — 2026-10-23

Final automated check:

```sh
python3 -m unittest discover -s tests -v
git diff --check
```

**148 tests pass, no skips** (15.211 seconds). All inference/provider responses
in the automated suite are fake or fixture-backed; no inference credentials,
Brave credentials or paid service are required. The 18 new policy tests cover:
ASCII composition without a tool/workspace; generated ASCII save/read/show;
public-text fetch/save-with-source/show; a 20-tool search/fetch/summarize/save/show
workflow within development budgets; strict rejection versus experimental
permission/warnings; legacy window coexistence; unrelated page-injected paths
and policy-change requests; create-only generic saves and named output
directories; file-before-web; host defaults/overrides/frozen configuration;
actual Ollama generation/context options; MCP call limits; failed/unknown
outcomes, known create collisions, guest errors after dispatch without automatic
retry, mount loss, budgets, deadlines, cancellation
and capacity. The existing FUSE/mount-replacement, 16-component walks, SSRF/TLS,
web attribution, process cleanup and backend-selection tests also pass.

The existing fake-Codex/real-STDIO-MCP/real-local-9P integration now checks the
48-call development override and records the confirmed fake resource effect.
Native Codex file/tool/reply/token use remains explicitly unobserved; Nueve
enforces CLI deadline/output/process cleanup and its resource-call budget,
without claiming a native internal-call limit. **No live Codex inference ran.**
No environmental failures occurred in the final automated suite. Earlier
implementation regressions caught during development (strict exact error
messages, request-only summary destination recognition, and omitted context
options without web tools) were corrected before this final run.

Separate real-model preflight used installed local
`qwen3:4b-instruct-2507-q4_K_M`, discovered with `ollama list`, with a temporary
ordinary-directory fixture and a **fake guest executor**. Initial cat requests
failed after mkdir with Ollama HTTP 500. The captured provider detail was
`invalid tool call arguments for "guest_write": unexpected end of JSON input`.
This is a generated-argument/provider failure, not a filesystem policy refusal
or proven out-of-memory condition. A smaller star request with 16K context
completed mkdir/write/read/show; the corrected checker read Qwen's actual
runtime-recorded path `art/art.txt`, compared its 83 bytes with the fake display
snapshot, and passed. Fake ID 101 is not a guest window. These real inference
diagnostics are separate from the automated count above.

Actual guest validation used the existing verified FUSE workspace, an isolated
combined server on **5665**, `--policy experimental --budget-preset development
--resources-rio --web-fetch`, and the unchanged native guest client/executor.
The user kept the original chat alive and started a second rio client:

```rc
srv -n tcp!10.0.2.2!5665 nueve-policy /n/nueve-policy
rc /n/nueve-policy/chat.rc tcp!10.0.2.2!5665
```

Filesystem queries confirmed conversation 1 idle, experimental mode,
48 calls / 24 replies / 4096 generated tokens / 16384 context, public fetch
enabled, search disabled and executor available. The native console request
was not entered during the bounded observation period. The agent then submitted
the following prompts through that conversation's **9P request files**, not
injected keyboard input or claims of user typing:

1. Generate a small ASCII star, save `/usr/glenda/nueve/policy-art.txt`, read it
   back and display it. Qwen created `/usr/glenda/nueve/policy`, wrote **272
   bytes** with mandatory write-readback verification, then received native
   creation acknowledgment **31**. Its content contained literal backslash-n
   sequences and was poorly formatted. A diagnostic incorrectly required an
   additional explicit `guest_read` and failed; actual `guest_write` already
   reads/compares the bytes. Independent filesystem read and a known complete
   `new cat '/usr/glenda/nueve/policy-art.txt'` command confirmed exact-file
   display in **32**, with the file unchanged. This proves I/O, not artwork
   quality. The host did not silently unescape or rewrite the generated content.
2. A fresh request asked for an ASCII diamond using only asterisks, spaces and
   **actual line breaks**, saved as `/usr/glenda/nueve/policy-pattern.txt`, read
   back and displayed. Runtime recorded `guest_write` done/verified, `guest_read`
   done and `resource_write` done/confirmed with native ID **33**. This was one
   turn (`2 done`) with **43 bytes and five actual lines**. Independent pinned
   file read found only the requested ASCII characters and SHA-256
   `b2411c67603bd89e28bd017cb05dd3bb97ea48d5a9f28243d70b0c9b3f3f4a57`.
   A separate exact-file display command confirmed native ID **34**; the source
   bytes were unchanged afterward. These are actual local Qwen/guest effects,
   not model claims or fake acknowledgments.

The independent displays reuse the native executor's text-snapshot comparison
and fixed shell-exec acknowledgment. No mouse/keyboard automation, arbitrary
guest commands or transcript scraping was used. No new manual scrolling,
resizing or closing check is claimed for this revision; native window code is
unchanged from Milestone 4. No live web research/save workflow or Brave search
was run here; those combinations use automated fixtures. Both warnings and
strict-mode rejection are verified automatically, not asserted from these
web-free live turns.

The live 5665 process was started before the final snapshot-digest reporting,
named-directory and known-collision/uncertain-outcome refinements. Those final
details are covered by the final automated suite; the running process did not
hot-reload them. Its tested core experimental policy/budgets and ASCII dispatch
were unchanged. New show results can carry exact snapshot bytes/SHA-256;
**those new fields were not claimed as live evidence above**. The live check
instead used independent reads and known exact-file control commands. Restart
and reconnect when ready to load every final change; the active test client,
original conversation, generated files and windows were left available.

Remaining limitations: the request-only English/path check is conservative and
cannot prove semantic task relevance or prompt-injection immunity. Generic save
requests allow new files; literal destinations are needed for post-web edits.
Models can still refuse, choose unnecessary mkdir steps, produce poor formatting
or invalid tool JSON. Runtime evidence, not prose, identifies actual effects.
Context/output/deadline limits can still interrupt work; completed effects are
not rolled back and uncertain mutations are never automatically repeated.

Changed files: `AGENTS.md`, `README.md`, `ARCHITECTURE.md`, `LESSONS.md`,
`VALIDATION.md`, `agentfs/policy.py`, `agentfs/__main__.py`, `agentfs/backends.py`,
`agentfs/codex.py`, `agentfs/guestfiles.py`, `agentfs/protocol.py`,
`agentfs/resource_mcp.py`, `agentfs/resources.py`, `agentfs/web.py`,
`agentfs/windows.py`, `tools/session.py`, `tests/test_policy.py`, and
`tests/test_resources.py`. Guest source, 9P opcodes and network transport are
unchanged; configured writable path scopes and resource command authority were
not expanded.

## Milestone 5 — namespace resource I/O, 2026-10-23

Automated checks on the final capability-catalog change:

```sh
python3 -m unittest discover -s tests -v
git diff --check
```

**130 tests pass, no skips** (14.502 seconds); the 23 new resource tests use
fake inference and a fake guest executor. Coverage includes unchanged document
editing, actual 9P control/status exchanges, zero-length device snapshots,
OWRITE and single complete Twrite semantics, negotiated iounit limits, no
truncate/readback/retry, pinned-fid connection loss, literal host policy,
untrusted state versus receipt/effect confirmation, acknowledgments, private
connection results (including failed writes replacing previous success), invalid
paths/commands/geometry, global capacity through lost callers and deadlines,
legacy window tools, Qwen dispatch and the web-mutation guard. The model receives
the trusted per-conversation catalog in its system instructions; discovery also
remains available through the filesystem/tool interface.

A fake Codex CLI launched the actual isolated STDIO MCP helper and used the
same 9P resource paths, through discovery and a fake guest acknowledgment.
Installed `codex-cli 0.163.0` help and current official MCP settings were checked.
**No live Codex inference or account-authenticated MCP invocation was run.**
The automated suite needs no inference credentials or external search service;
all FUSE tests passed in this environment after authorized execution.

Live namespace experiment: the user ran a process-private `rfork n` probe in
the intended rio shell. It bound `/dev/wctl`, `/dev/winid`, and `/dev/wsys` into
a temporary directory exported over the existing 9P transport. Direct native
9P reported ctl mode 0600/length 0, source window 5, and a 72-byte wctl status
snapshot. One `new -dx 420 -dy 220` write created window 12, independently
observed in the exported window directory. Through the unchanged document FUSE
bridge, a single OWRITE `new -dx 430 -dy 230` created window 13, but reads of
zero-length sourceid/status returned empty. This proves binding/export works,
and separately demonstrates why document bridge semantics must not be assumed
for control/status nodes. Probe-owned mounts and listeners were closed; no
persistent broad device export was installed. Exact commands/source references
are in `LESSONS.md`.

The checked rio resource therefore reuses the existing namespace-local executor
and its creation/text-readback/rc-exec acknowledgment. Arbitrary native resources
use pinned direct 9P fids and report receipt only; they do not infer effects from
device text. No new guest code, keyboard input helper, mouse automation, or
additional guest network protocol was introduced.

Live model debugging is recorded separately from passing tests: first on 5653,
then on 5655 with generic discovery instructions alone, Qwen declined ordinary
open/show requests without calling tools. The runtime stayed at sequence zero;
no creation was claimed. On 5655 an explicit discovery request succeeded:
`Use resource_list to discover the authorized namespace resources, then use the
rio control resource to open a new window.` The guest confirmed window 14:
`sequence: 1`, `state: done`, `confirmed: true`, `confirmation: guest_effect`.
This proves the generic mechanism works, but by itself does not establish the
plain-request acceptance scenario. The final instruction change includes the
trusted catalog up front rather than relying on a small model to infer that
undiscovered generic controls can manage windows.

On 5657 that change caused a plain request to reach `resource_write`, but Qwen
constructed an unsupported command. The parser rejected it before guest
dispatch; status was `sequence: 1`, `state: error`, `confirmed: false`. It then
incorrectly inferred a missing capability from the rejection. The catalog now
includes literal message examples (`new`, `new cat guacamole_recipe.txt`) and
explains that a shell name must not be appended; rejection feedback includes the
valid forms and explicitly identifies a pre-dispatch rejection. This changes
descriptions/feedback, without relaxing accepted commands or execution authority.

Final live retry on **5659**, with local
`qwen3:4b-instruct-2507-q4_K_M`, succeeded in fresh native conversation 1.
Host-submitted 9P requests were exactly `Open a new window.` and
`Show me guacamole_recipe.txt in another window.` The server offered the generic
resource tools, not legacy `window_*` functions. Logs recorded
`resource_write ok=True`, then `guest_read ok=True` and `resource_write ok=True`.
Independent reads of `/1/resources/rio/status` reported respectively:

```text
sequence 1: state done, confirmed true, confirmation guest_effect,
            accepted_bytes 3, created true, window_id 15
sequence 2: state done, confirmed true, confirmation guest_effect,
            accepted_bytes 46, created true, window_id 16
```

Both conversation turns finished `done`. The existing native executor supplies
these acknowledgments after creation, optional text-snapshot comparison and
successful interactive rc exec. They are not inferred from Qwen's response.
The recipe was independently read through the pinned GuestFiles mount before
and after: 697 bytes, unchanged SHA-256
`d6eb8372240e18ce200884ed25319d7a5b9b3c3c6088d8ba898ccbbd750f15dc`.
These are real local Qwen inference and real guest window effects, submitted
by a Debian diagnostic client over 9P while the native executor was connected;
they are not evidence of the user typing those requests or manual controls.
The optional `--web-fetch` flag preserves coexistence, but these turns used no web
retrieval and no Brave credentials. See `LESSONS.md` for reproduction commands.

The user's subsequent native-client check **failed**: success prose appeared
without new windows. Independent 9P state established chat sequence 4/done but
resource sequence still 2/confirmed/window 16, and logs showed no new control
tool calls. This was model replay of prior success, not a client transport or
executor failure. The final change requires fresh execution for each new action
request, including repeated ones, and adds host-generated current-turn control
write evidence to Qwen replies. If no write ran, a leading runtime notice says
so, independently of any unsupported model claim. The new repeated-request
regression confirms past results never populate the current runtime record.
Further live validation uses a fresh client on 5661, with the native user making
the first requests rather than following host-submitted requests.

That 5661 native check also failed after its first actual creation (window 17):
chat sequence reached 3, but resource sequence remained 1. Qwen copied a
plausible old confirmation/ID into its prose; the leading host notice correctly
reported no new control write. Runtime records are now placed **before** a
separately labeled assistant section and excluded from assistant-authored history
through the string-compatible `RenderedReply.history_text`. A draft with no
state-changing tool attempt gets at most one runtime-check model round, within
the original nine-reply/16-call/deadline bounds. This check never retries a
delivered or failed write. Tests cover both correction and an uncorrected draft
receiving an accurate no-write record.

Before another guest reconnect, real installed Qwen was tested against the
production agent/9P stack with a **fake** guest executor and a temporary local
workspace. Two identical open requests followed by two identical show requests
produced four simulated effects (IDs 101–104). Logs showed the second open and
second show initially copying past answers; the bounded runtime check elicited
fresh writes. These are real local inference results, not real guest windows
and not part of the credential-free automated test count.

Final actual-guest validation used combined server **5663**, native conversation
1, and the unchanged guest executor. Requests were submitted over 9P after
automatically detecting executor availability:

| Request | Runtime evidence |
| --- | --- |
| `Open a new window.` | sequence 1, done/confirmed/guest_effect, window **18** |
| `Open a new window.` | sequence 2, done/confirmed/guest_effect, window **19** |
| `Show me guacamole_recipe.txt in another window.` | sequence 3, done/confirmed/guest_effect, window **20** |
| Same show request again | **No write**, no new effect; leading host no-write notice |

The fourth request was declined by Qwen even after the bounded check, so the
four-effect diagnostic assertion **failed**. This is a remaining model action
selection limitation, not an unavailable executor or an environmental test
failure. Qwen's prose blamed budgets without a tool error; that explanation is
not validated. The host record did not claim success or reuse a past operation.
Do not describe this as four successful live requests. The requested core
open/show effects and repeated open were confirmed through the native executor;
the repeated display was not performed.

Independent final filesystem checks found chat `4 done`, resource sequence
3/window 20/confirmed, both registered backends (`codex`, `ollama`), and the
recipe still 697 bytes with the unchanged SHA-256 above. The final requests were
host-submitted through the filesystem, not typed by the agent into rio. No new
manual scroll/resize/close test was claimed for this revision; the guest window
implementation is unchanged from the separately recorded Milestone 4 checks.
No paid/live Codex or live Brave inference was performed. Empty owned M5 test
servers on 5653/5655/5657/5659/5661 were stopped after verifying exact process
ownership and absence of conversations. Server 5663 and the human-controlled
windows remain available; main session services were not stopped.

Exact changed files: `AGENTS.md`, `LESSONS.md`, `ARCHITECTURE.md`, `README.md`,
`VALIDATION.md`, `agentfs/__main__.py`, `agentfs/backends.py`, `agentfs/codex.py`,
`agentfs/guestfiles.py` (instructions only), `agentfs/ninep.py`,
`agentfs/protocol.py`, `agentfs/resources.py`, `agentfs/resource_mcp.py`,
`tools/p9client.py`, `tools/resource_io.py`, `tools/session.py`, and
`tests/test_resources.py`. No production guest source or export script changed.

Limits remain: finite UTF-8 status snapshots, bounded literal native command
allowlists, four pending operations, no subscriptions/binary streams or general
shell interface. Cancellation can abandon a result after an effect was accepted;
unknown outcomes are not retried. A separate nested-rio live test was not run.
The rio adapter retains the Milestone 4 64 KiB plain-text workspace snapshot
limits and human-controlled windows. Native service receipt is not effect proof.

## Development restart supervisor — 2026-10-23

Added `python3 -m tools.session` and the served `start.rc` guest installer.
The host supervises setup/bridge/backend startup, gates backend launch on a
verified guest mount, reuses a matching VM/setup process, and leaves QEMU
running on shutdown. The guest installer saves `nueve` for subsequent boots.

Automated validation: `python3 -m unittest discover -s tests -v` — **76 tests
pass, no skips**, including the four isolated FUSE mount checks and seven new
startup checks. New coverage includes exact VM/disk matching, setup reuse and
refusal of unrelated services, prompt failure detection, cleanup without VM
termination, a real supervised subprocess, the new installation asset over 9P,
and unique root-file QIDs. `git diff --check` passes.

The VM and live services were not started, stopped or modified by this check;
no live inference was invoked. The complete `start.rc` installer has not yet
been executed in the rebooted guest. Its first installation still needs the
documented manual rio bootstrap; later boots use the saved guest launcher.
Existing services must load the new code to serve `start.rc`; the supervisor
can upgrade an exact identified local echo setup process automatically.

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

## Milestone 3 — Qwen web tools and source attribution

Automated checks use fake inference, mocked Brave responses and local HTTP/9P
fixtures, with no public networking, search credentials or paid inference.
`python3 -m unittest discover -s tests -v` passes **64 tests, no skips** on
Debian outside the restrictive execution sandbox; `git diff --check` passes.
The 19 new tests cover search fields/provider requests, host configuration and
disabled defaults, HTTP/HTML/plain-text extraction, titles/final URLs, explicit
truncation, body/header/output limits, gzip expansion, unsupported formats,
verified TLS/SNI, DNS pinning and mixed/private answers, numeric aliases,
redirect revalidation/limits, metadata destinations, worker timeout/reaping,
credential redaction/isolation, citations available in tool messages, rejected
unreturned/missing source URLs, page-driven guest mutation refusal, preserved
file-only turns, a combined file/web call budget and deadline/capacity cleanup.
All preceding mount-identity, deep 9P walk, backend-selection, history,
bounded Codex execution and detached-process cleanup tests remain passing.

Live validation was **fetch-only**, not a live search-provider test:

* `ollama list` again returned `qwen3:4b-instruct-2507-q4_K_M`. Checking only
  whether `AGENT9_BRAVE_API_KEY` was configured returned false; no credential
  values were inspected or printed. Brave search therefore remains unvalidated
  against the real provider. Missing configuration is an environmental limit,
  separate from the mocked provider tests; no paid Codex inference was used.
* Started one test server on `127.0.0.1:5646`, default Ollama with Codex also
  registered, the existing verified guest mount, and `--web-fetch`. Existing
  services on other ports and the guest export were left untouched. The native
  rio client connected using `rc /n/nueve-setup/chat.rc tcp!10.0.2.2!5646`.
  `/backend` showed `fetch: true`, `search: false`, and no search provider.
* In rio, asked Qwen to fetch `https://www.python.org/downloads/`, identify the
  stable version promoted there, cite the exact returned URL, disclose
  truncation, and make no guest changes or claim to have searched. Host logs
  confirmed a successful `web_fetch`. The final answer identified Python
  3.15.1, cited the official URL, and explicitly reported `text_truncated: true`.
  Nueve appended its source record labeling that URL as a fetched page.
* Independently opened the cited
  [official Python downloads page](https://www.python.org/downloads/) through
  the separate browsing tool. It lists Python 3.15.1 dated October 21, 2026 at
  the head of its release list and labels Python 3.15 as a bugfix release,
  supporting the answer. A separate direct safe-worker fetch also found the
  promoted download version. This verifies the cited claim, not every statement
  the model might make from truncated evidence.

The final rio answer included:

```text
Source: [Download Python | Python.org](https://www.python.org/downloads/)

Retrieved sources cited in this answer (untrusted evidence):
- https://www.python.org/downloads/ (fetched page)
```

Two live compatibility issues were found and fixed before the successful turn:
the public site returned gzip despite `Accept-Encoding: identity`, and the
initial larger extraction exceeded the installed model's default 4096-token
context (Ollama reported 8927 input tokens). Gzip now has bounded decoding and
an expansion-limit regression; extracted page text is capped at 8000 characters
and web-enabled model requests explicitly request a 16384-token context. The
server was reloaded and rio reconnected before the successful final turn.
Web-disabled Ollama requests keep their prior options. These were implementation
compatibility fixes; the missing Brave key remains an untested live dependency.

The fetch-enabled server is left running on 5646 and rio is at `you>` using
Ollama. No guest files were changed during this live web turn. A complete live
search → fetch → answer validation still needs a host Brave subscription/key
and `--web-search brave`; it was not simulated or claimed as completed.
Codex native web search remains disabled and was not invoked for this milestone.

Limitations are documented in README: static HTML/plain text only, bounded
identity/gzip bodies, no authenticated browsing or scripts, possible context
overflow on long research/history, structural citation checks rather than
semantic verification, and separate user turns for guest writes after web use.
There is no dedicated 9front documentation retrieval or packaging layer.

## Review fix — HTML optional closing tags

The extractor now applies scoped implied closures before computing inherited
visibility, following the relevant
[HTML optional-tag rules](https://html.spec.whatwg.org/multipage/syntax.html#optional-tags).
An omitted head end tag no longer suppresses body text (including omitted body
start tags), a hidden list item no longer hides its siblings, and a flat list
of 130 items with omitted `</li>` tags no longer exceeds the nesting bound.
Related paragraph, definition-list, select, ruby and table closures are covered.
Nested-container tests ensure hidden ancestors stay hidden, and truly nested
129-element markup still fails the original depth limit. This remains a bounded
static extractor, not a complete browser HTML tree builder.

Added three checked-in HTML fixtures, exercised through the local HTTP fetch
transport, and four direct parser tests with related cases. Automated check:
`python3 -m unittest discover -s tests -v` — **69 tests pass, no skips** on this
Debian host, including the four FUSE tests. `git diff --check` passes. The
reviewer's separate environment denied FUSE mounting during setup; that result
is an environmental restriction, not evidence of an extractor failure. No
live inference, rio interaction or live Brave search was repeated for this fix.
Running services and guest files were left untouched.

## Restart-session repair — window export and guest input (2026-10-23)

Redirected the optional window listener's stderr to `/tmp/nueve-export.log`.
Live repair replaced only the identified window listener, preserving the
workspace mount and host services. A fresh 9P connection succeeded and added
zero `incoming call` messages to the exported window transcript. Corrected the
saved launcher's owner write permission so repeated installation can replace
the earlier read-only copy; guest `cmp` verified the installed script matches
the updated repository asset.

Live UI retry: changing focus and injecting `kbdtap` characters did not launch
rio. Paced characters through the guest `/dev/kbdin` did launch nested rio in
the existing window 6. The captured screen showed its desktop; rio PID 6112's
namespace contained `mount /srv/rio.glenda.338 /mnt/wsys 6`, confirming the
original window was used. Temporary guest diagnostic files were removed.
This was a manual development-input test, not a change to the AI filesystem
protocol or a durable repair of `tools.rio_input` for arbitrary window focus.
The chat client remained exited; no model inference was run in this check.

Automated verification: `python3 -m unittest discover -s tests -v` — **76 tests
passed**, including session startup and FUSE tests. These checks do not automate
the live keyboard/rio interaction above.

## Web attribution repair (2026-10-23)

Root cause: `Sources.attribute()` mixed citation discovery with an all-or-nothing
URL whitelist. Raw string/regex checks rejected ordinary fragments and URL
spellings, and any supplementary link could discard a useful answer. Missing
citations also raised a hard error instead of communicating the evidence gap.

The host now extracts normal Markdown, autolink and bare URLs and compares full,
conservatively normalized identities. Fragments, default ports, hostname spelling
and equivalent percent encoding are normalized; reserved escapes, path case and
query contents/order remain distinct. No prefix matching or network lookup is
used for attribution. Literal URL spelling takes precedence over bare-prose
punctuation removal; explicit link destinations retain punctuation as URL data.

Answers are preserved with a bounded host-generated record separating cited
successful retrieval sources (fetched pages versus snippet-only evidence), failed
fetch URLs mentioned, and unverified other links. A search result whose page
fetch failed remains snippet-only and also has its failed attempt recorded.
Model claims do not affect these labels. If no successful source is cited,
a leading warning explicitly marks the answer unverified by this turn's tool
results, including failed-only/empty retrieval. Uncited available sources are
not falsely attached as supporting evidence. Ordinary turns without web calls
retain their previous output behavior.

Added **15 regression tests** covering fetched and snippet citations, model
overclaims, Markdown punctuation and balanced parentheses, autolinks, fragments,
Unicode/percent encoding and reserved separators, prefix collisions, query
mismatches, supplementary links, missing citations, failed fetches (including a
failed fetch of a search result), empty results, record limits, and a multi-link
guacamole recipe. A fake search → fetch → final-answer Ollama tool-loop test
confirms the recipe content survives with separate fetched and unverified links.
Updated earlier hard-failure expectations to assert the explicit fallback.

Automated: `python3 -m unittest discover -s tests -v` — **91 tests passed, no
skips**, including existing SSRF/DNS/redirect/TLS limits, tool budgets/deadlines,
guest mutation isolation, FUSE mount identity, capacity and process cleanup.
`git diff --check` passed. An initial sandboxed web-test attempt could not create
local HTTP/9P fixture sockets (`PermissionError: Operation not permitted`);
the web tests and full suite passed with the required local socket/FUSE access.
That setup restriction was environmental, not an attribution failure.

No live Brave search, Qwen/Codex inference, or rio validation was performed for
this repair. Running services were not reloaded or reconfigured. The source
record checks provenance, not factual support or whether a mentioned source was
actually used in reasoning. The extractor is not a complete Markdown parser;
ambiguous bare URLs ending in punctuation should use explicit Markdown or
autolink destinations. Display remains bounded to 16 links per category with
explicit omission/truncation markers. No networking/security or guest protocol
changes were made.

## Milestone 4 — native rio windows (2026-10-23)

Implemented opt-in Qwen `window_open` and `window_show_file`, dispatched through
an exclusive per-conversation 9P executor file. The native client forks the
executor in its inherited rio namespace. It creates a new native window using
rio's `new` attach specifier, obtains that window's real ID, and starts fixed
interactive rc. For display, Debian reads an authorized text snapshot through
GuestFiles; the guest writes and verifies only the newly created window's text.
No SSH, keyboard/mouse automation, arbitrary guest commands, new networking
protocol, or expanded guest write scope is introduced. The host session enables
the feature for Qwen; Codex explicitly advertises it as unavailable.

Automated: `python3 -m unittest discover -s tests -v` — **107 tests passed, no
skips**, including **16 new window tests**. Fake guest executors use actual local
9P sockets and cover dispatch, exclusive registration, matching/stale/malformed
acks, IDs, byte offsets and a 65536-byte snapshot, unchanged source files,
invalid dimensions and arguments, escaping paths, links, binary/oversize files,
disconnect/recovery, repeated operations, absent/disabled executors, per-channel
and global capacity, web isolation/call budgets, concurrent conversation routing,
and cancellation/deadline/shutdown cleanup. Existing Codex process cleanup,
mount-identity/FUSE/deep-walk, backend selection, file tools, web defenses and
source-attribution tests remain passing. `git diff --check` passed.

Live evidence so far is deliberately narrower than automated coverage:

- `ollama list` confirmed the installed model
  `qwen3:4b-instruct-2507-q4_K_M`. A separate Qwen server was started on 5648
  using the existing verified workspace, with `--windows --web-fetch`. Existing
  servers, conversations, workspace exports and windows were not replaced.
- The user identified target shell `rc 23669` and launched the updated client.
  Guest compilation succeeded; its executor was independently observed through
  `/<id>/capabilities` as connected. The optional development window export was
  hung up and was not used to implement or bootstrap window operations.
- A host-submitted natural-language request over 9P asked Qwen to open a window.
  The model called `window_open`. The guest returned failure because the first
  parser mishandled rio's space-padded `/dev/winid`. Qwen reported failure; this
  is **not a successful live window-creation validation**. The parser was fixed
  to tokenize and validate the padded ID, and the error path remains recorded.
- The user rebuilt the native client and confirmed `rio window executor started`.
  Conversation 2 independently reported a connected executor. Installed `rio(1)`
  and `rio(4)` were copied through the scoped workspace and inspected (23541
  characters combined); their documented `new` attach/`-pid` behavior matches
  the executor. Upstream rio source, including `xfid.c`'s padded `Qwinid` format,
  was also inspected. See `LESSONS.md` for exact commands.

Successful live retry after rebuilding: host-submitted 9P requests in the fresh
native conversation 2 were exactly `Open a new window.` and
`Show me /usr/glenda/nueve/guacamole_recipe.txt in a new window.` Qwen invoked the
corresponding tools; host logs reported `agent tool window_open ok=True` and
`agent tool window_show_file ok=True`. These statuses follow matching native
acknowledgments, not inference from the assistant's prose. The rebuilt guest
acknowledges only after reading the new ID, comparing any displayed snapshot to
the new window's text, and successful interactive rc exec. The file-display
response reported window ID 8; IDs are local to that rio instance.

The existing recipe was independently read through GuestFiles before and after:
697 bytes, SHA-256
`d6eb8372240e18ce200884ed25319d7a5b9b3c3c6088d8ba898ccbbd750f15dc`, unchanged.
Both turns finished with conversation status `2 done`. These were real local
Qwen inference and native guest operations, submitted by a Debian diagnostic
client over 9P while the rio client executor was connected. They were **not**
keystrokes injected into rio or claims that the questions were typed there.
The existing combined server on 5645 still served `codex` and `ollama` afterward.
The temporary installed-manual copy was removed through the verified pinned
workspace descriptor; the recipe and other user files were kept.

Human rio-client validation: the user then entered both natural-language
requests through the native client and explicitly confirmed: “Both requests
work; contents and controls are correct; existing windows/chat still work.”
The requested checks included appearance, matching recipe contents, scrolling,
resizing and closing. This is user-reported manual evidence, separate from host
acknowledgments and automated tests; the agent did not automate mouse input or
inspect pixels to assert those controls. Core live acceptance is confirmed.

A subsequent source review of rio's `wind.c` found that text/console writes can
pause beyond the visible viewport when scrolling is off. The native `show`
attachment now adds `-scroll` so larger snapshots load without human input.
The small recipe validation predates this final flag addition. The user rebuilt
again, and fresh conversation 3 was observed idle with a connected executor.
A host-created temporary fixture was exactly **65536 bytes**, including an `é`
whose UTF-8 bytes cross the guest's 4096-byte write boundary. Qwen was asked to
show that path with `window_show_file`, without reading/quoting it into model
context. The host logged `agent tool window_show_file ok=True`; the native
text readback and rc-exec acknowledgment completed, and status was `1 done`.
The fixture was independently read back unchanged (SHA-256
`630f565d86aacc7bc27f433a781cf07d1046c83f5798ce0b21c9c1120af59edf`), then removed
through the verified workspace descriptor. Its rendered window was left intact
under human control. This exercises actual large-file transport, scrolling and
UTF-8 preservation, separately from the fake-executor boundary test. The model
reported requested geometry; actual clamped dimensions were not independently
measured and are not asserted here.

The core rio-client and manual-control acceptance checks are complete with the
user's confirmation; the final large-file native change was also live-tested.
A separate nested-rio live test was not performed: namespace targeting follows
the inherited `$wsys` and documented new-attach semantics, rather than a cached
outer window ID.

Limitations: UTF-8 regular-file snapshots only (65536 bytes), no live file updates,
no resize/delete/model shell tools, no Codex window integration, and no persistent
window registry. Creation can outlive cancellation; a timed-out delivered request
has unknown outcome and must not be retried automatically. The local trusted-guest
assumption of the existing 9P service is unchanged. The isolated 5648 test service
is left available for the rebuilt client; it is separate from normal session
services and does not enable Brave search or paid inference.

## Gerard client naming (2026-10-24)

The native rio client is now Gerard: startup banner, assistant prompt, error
messages, temporary build directory and executable use the new name. The project
remains Nueve; `nueve`, protocol paths and the historical `agent9` export label
remain compatible. No backend, transport or executor behavior changed.

Automated: `python3 -m unittest discover -s tests -v` — **148 tests passed**,
15.169 seconds with host socket/FUSE access. The initial sandboxed attempt could
not access required test facilities; it is not a passing run. `git diff --check`
passed. No guest rebuild, live inference or rio appearance validation was
performed for this naming change. Restarting `chat.rc` rebuilds Gerard from the
updated served sources; an already-running client keeps its old labels.

## Gerard Markdown response surface and working animation (2026-10-24)

Implemented a focused native libdraw/libevent companion to the existing input
console. The console preserves conversation/control behavior and the separate
namespace-local window executor; the response surface displays the latest answer,
styles the supported Markdown subset, scrolls and copies exact raw bytes to snarf.
The existing 9P conversation protocol, policies, tools, mount/resource boundaries,
backend history and bounded worker/cancellation behavior are unchanged.

The parent retains bounded byte-exact `response.N` snapshots separately from
`error.N` diagnostics and local `view.state`. A 450 ms event timer redraws only a
fixed header (`Working.`, `Working..`, `Working...`), without console escape
sequences or transcript edits. Rendering never edits the raw snapshot or host
history. Known runtime/attribution sections receive separate amber shading. New
read-only build assets have distinct QIDs; setup reuse checks the complete asset
set so a stale server cannot supply an unbuildable new launcher.

Automated: `python3 -m unittest discover -s tests -v` — **161 tests passed**, no
skips. Twelve new tests in `tests/test_gerard.py` compile and exercise the actual
portable guest C parser/state machine and actual surface writer with POSIX syscall
shims. Coverage includes headings/lists/emphasis/code/links, UTF-8, malformed and
unsupported syntax, HTML as inert text, whitespace/tabs/ASCII art, large raw
retention, successive response snapshots, animation cycle/terminal cleanup,
partial/stale state records, byte limits and snapshot failure reporting. Final
parser review also regression-tested asterisk bullets next to emphasis, so inline
formatting cannot consume list markers; that final edge-case fix was automated,
not a separate native visual check. One new
startup test checks that missing viewer assets prevent stale setup reuse.
Existing 148 backend, transport, policy, file/web attribution, mount/FUSE, resource,
window and capacity/cleanup tests continue passing. `git diff --check` passed.
These tests use no credentials, paid inference or external search provider.

Native and human visual evidence (separate from automated simulation):

- The user copied installed `event(2)`, `graphics(2)`, and `window(2)` manuals
  through the authorized workspace; 26457 bytes were independently read and
  inspected. Upstream 9front drawing/event source and headers were also inspected.
- An isolated temporary server on 5667 registered a deterministic delayed
  `preview` backend and the installed local Qwen
  `qwen3:4b-instruct-2507-q4_K_M`, with the existing verified workspace and rio
  resource. The normal 5645 session was not replaced. The operator ran
  `srv -n tcp!10.0.2.2!5667 gerard-preview /n/gerard-preview` followed by
  `rc /n/gerard-preview/chat.rc tcp!10.0.2.2!5667` in a spare rio shell. Native
  compilation succeeded, and the filesystem showed a connected executor.
- After initially trying to type into the drawn surface, the user was directed
  to the original console's `you>` prompt. A visible input-location hint was then
  added. The user explicitly confirmed “got it, animation works.” The `preview`
  fixture contains headings, paragraphs, lists, inline styles/code, a fenced cat,
  links, UTF-8, literal HTML, and 99 additional scroll-test lines. This was fake
  inference displayed by the actual native client, not a screenshot inferred from
  a protocol acknowledgment.
- The user rebuilt, submitted `preview`, reset, selected `/backend ollama`, and
  asked to show `guacamole_recipe.txt` in a new window. When asked about readable
  formatting, preserved cat spacing, scrolling and the recipe window, they
  answered yes. They briefly reported that subsequent responses were absent,
  then explicitly corrected that report: “never mind seems to work now.” No
  display fault was reproduced or speculative fix/inference-delay diagnosis
  asserted from that exchange.
- Independent filesystem inspection showed native conversation 2 selected
  `ollama`, latest request **3 done**, and rio operation sequence **1**, state
  **done**, `confirmed: true`, `confirmation: guest_effect`, created window **8**,
  `displayed_bytes: 697`, SHA-256
  `d6eb8372240e18ce200884ed25319d7a5b9b3c3c6088d8ba898ccbbd750f15dc`.
  That hash matches the recipe independently read via pinned GuestFiles. This is
  the retained confirmation of the earlier display operation, **not** a claim
  that request 3 performed another control write (its runtime tool list is empty).
  The later completed turn and user correction support successive-response use.

Limits of live evidence: Copy/snarf and raw-toggle shortcuts, error/timeout/
cancellation/disconnection appearance, and normal close/fallback were not all
separately human-confirmed. Their state/snapshot logic is covered automatically;
visual equivalence to simulation is not claimed. No live Codex inference, Brave
search, paid inference or new nested-rio check was performed. Code/ASCII spacing
and long-response scrolling were human-reported; no pixel automation was used.
The normal input console and original session were preserved. The isolated 5667
server was left available for the test client; its `preview` provider is a
host-only temporary diagnostic, not a committed production backend.

Remaining scope: latest-response viewer plus console input, not the full Gerard
workspace; fixed-font Markdown subset, no clickable lookup, arbitrary text
selection in the drawn view, executable code blocks or interactive terminal.
For ambiguous literal content use fences or raw view; multiline/preformatted text
pans horizontally. Original response bytes remain available for native copying,
saving and diagnostics. Cancellation abandons the result and never claims that
backend work or previously delivered effects were stopped/rolled back.

## Shared Gerard Markdown response guidance (2026-10-24)

Both backend prompts now receive shared `Policy.instructions` guidance to use
Gerard's supported Markdown when helpful: ATX headings, paragraphs, simple lists,
emphasis, inline code and explicit link destinations. Code/ASCII art and
spacing-sensitive content belong in fences with original spaces and actual line
breaks; unsupported HTML/tables/deep nesting are discouraged. Explicit plain-text
or exact-format requests take precedence. Presentation does not imply execution
or authorize invented runtime evidence. Durable guidance is also in `AGENTS.md`.

Automated: **161 tests passed** (`python3 -m unittest discover -s tests -v`,
15.317 seconds), no skips; `git diff --check` passed. Existing fake Codex and
mocked Ollama payload tests now verify actual delivery of the guidance; supplied
conversation JSON remains unchanged. No CLI flags, tool authority, protocol,
renderer or raw-response behavior changed. No live/paid Codex invocation or new
rio visual validation was performed. Running host processes must restart to load
these prompt changes; the existing Gerard renderer already supports both backends.

## Recovery from stale served Gerard assets (2026-10-24)

The guest reported `can't stat /n/agent/surface.c` when connecting to the normal
combined server. Direct 9P inspection found that both existing services on 5643
and 5645 still lacked that asset, while the isolated 5667 preview service served
it. These were old in-memory asset tables, not a missing repository file.

To preserve active conversations and the verified workspace export, a fresh
combined server was started on loopback 5669, with Codex default, Ollama enabled,
`--guest-root /home/ulises/projects/9agent/.runtime/guest`,
`--guest-path /usr/glenda/nueve --web-fetch --resources-rio --policy experimental
--budget-preset development`. Independent checks verified mount identity, both
backend names, default Codex, experimental mode, discovered Qwen
`qwen3:4b-instruct-2507-q4_K_M`, and byte-for-byte equality of **all 12** served
build assets with the working tree. The temporary metadata conversation was
closed. No inference, paid API use or new native visual validation occurred.

Guest connection for this running service:
` srv -n tcp!10.0.2.2!5669 gerard-current /n/gerard-current `, then
`rc /n/gerard-current/chat.rc tcp!10.0.2.2!5669` in the intended rio shell.
Old services, guest exports and VM were left running. This extra port is a
non-disruptive session recovery, not a new default; normal startup remains 5645
when its host processes are restarted from the current code.

## Gerard native workspace / general guest execution (2026-10-24)

### Automated evidence

`python3 -m unittest discover -s tests -v`: **180 passed**, no skips
(15.970 seconds, final rerun). This includes
**19 new workspace tests**: profile/path/device/service validation, launcher
configuration, exact UTF-8 command/cwd framing over real local 9P, readiness and
operation identities, stale acknowledgments, independent conversations/shared
backend environment, retained workspace through reset/switch, global capacity,
cancel receipt vs exit, timeout/loss quarantine, output bounds and metadata
isolation, pinned mount loss before launch, cleanup acknowledgment after session
removal, completion during partial packet reads, actual guest duplicate-token C
logic compiled on the host, real Ollama dispatch and fake Codex using the actual
STDIO MCP/resource bridge. Fake web fixtures verify strict rejection,
experimental current-user execution intent and rejection of page-only authority.
No inference credentials or paid calls are needed by these automated tests.
Existing transport/FUSE pinning, deep walks, web/provenance, policy, Markdown/raw,
animation, backend switching and window/resource tests also pass.

The first unprivileged suite attempt could not open local sockets in the execution
sandbox and was interrupted; rerunning with local socket/FUSE access succeeded.
During test development two new test assertions were corrected: Mock required an
explicit `assert_live` spec, and searching a complete JSON string for `stdout`
incorrectly matched the static documentation sentence. These were test issues,
not ignored implementation failures. `git diff --check` passed; final rerun
outcome is the 180-test result above. Final configuration checks also reject
oversized native service records; an explicitly empty disabled configuration is
distinguished from a failed configuration read, which fails startup closed.

### Actual guest execution and namespace evidence

Installed 9front manuals and source were read via the independent read-only
inspection export (see LESSONS.md for paths, commands and failures). Native C
compiled and the client started in actual rio, without input injection, shell
transcript parsing, SSH or Debian execution standing in for rc.

A manually launched nested rio worked before integration: the user confirmed its
shell, stats, mouse/keyboard and resize behavior. It had a distinct actual service
from the outer desktop. The integrated full-mode client on test port **5673**,
conversation 1, used workspace **614fd7581c6ef231bfe928853eba883b**, actual
**/srv/rio.glenda.5399**. Subsequent commands reused that environment.

The final integrated bounded client on **5675**, conversation 1, used workspace
**71b8207488febceaee712c10501a4abf**, actual **/srv/rio.glenda.6092**, container
13 in its invoking rio. Host config explicitly added read-only `/dev/osversion`
and `/srv/gerard-man-ro` at `/n/manuals`. These IDs/ports are dated test evidence,
not launcher defaults. Working client/executor stayed responsive during jobs.

- A captured rc pipeline ran `pwd`, wrote `gerard-bounded-final.txt`, read it
  back, read `/dev/osversion`, and located `/n/manuals/1/rio`. Independent pinned
  GuestFiles readback returned exactly `bounded-proof\n`.
- Separate append commands produced `gerard-repeat-final.txt` containing exactly
  `one\ntwo\n`, independently verified over the pinned bridge. No repeated action
  was inferred from old status. Manual output exceeded the capture limit and
  returned explicit truncation at 1024 bytes.
- Bounded raw access to `#c/kmesg`, `#s`, `#p`, `#/` failed with mount/attach
  disallowed. Creates in `/bin` and `/n/manuals` failed read-only; writing the
  original sysname back to `/dev/sysname` also failed read-only. Full-mode
  `ls '#c/kmesg'` succeeded as the same guest identity.
- Unmounting the child root removed its program/env access rather than restoring
  the inherited full root; the following job again had the configured environment.
  Only that child namespace was altered.
- `sleep 5` with a one-second limit returned timedout; `sleep 30` plus explicit
  cancel returned cancel_requested, then cancelled. Independent full-guest
  inspection found PID6319/PID6323 absent. Reservations returned to zero only
  after terminal cleanup.
- A separate native lifecycle client (workspace d7b6c6ee…, actual rio .6400,
  owned container17) ran sleep PID6537. Closing its conversation removed that
  process but preserved its human rio service. Explicitly closing only that
  owned container then removed the exact rio service and its owned root export.
  The user's main bounded workspace remained alive. A preliminary direct start
  inside a short captured job timed out before ready; it was not counted as
  success or blindly retried. A fresh normal launcher provided the test client.
- Legacy rio resource `new cat gerard-bounded-final.txt` returned runtime-confirmed
  window4, 14 displayed bytes and SHA256
  `688521e55f3ee48b93623af9e7420133a6bbc3da71e767ec2ba67b8879f3f740`.
  This is native snapshot/readback evidence; no additional human visual claim
  is made for that file-display window.

### Live inference, separately from automated tests

Host-submitted 9P turns to the running full-mode native conversation used actual
local Qwen (`qwen3:4b-instruct-2507-q4_K_M`) and the authenticated Debian Codex
CLI, resetting before switching. Both used the same generic workspace resource
and guest rc environment to create/read files; completed job state had empty
successful 9front exit status and no stderr. Independent pinned file readback:

| Backend | File / exact content | SHA256 |
| --- | --- | --- |
| Qwen | `gerard-workspace-ollama-5673.txt`: `ollama-guest-proof\n` | `953be948e18594e8c32f6a08bc94dab1bb61780c823d4f75adfae070905b57ca` |
| Codex | `gerard-workspace-codex-5673.txt`: `codex-guest-proof\n` | `50f776e19858ee3852dc9ad78ee0001107cf776a53135f7ed7b4118d6ea00185` |

This was real inference, including an authenticated Codex invocation, **not** an
automated fake and **not** a claim that the user typed those turns in rio. It
proved backend parity in full mode; no additional live model parity claim is made
for bounded mode. An earlier transport-failure experiment on 5672 had uncertain
outcomes and Qwen inaccurately claimed no file existed; independent inspection
found its partial effect. The corrected packet handling was tested with fresh
filenames, never automatic retries of that uncertain action.

### Human-confirmed graphical evidence

General window-mode command
`echo Gerard-native-clock-test > /dev/label; clock` launched job
b2d90709be0b7710dd56925877f64ca2, PID6333, native inner window3 in rio .6092.
Independent `/proc/6333/ns` inspection showed the actual inner service mounted
for that window. The user explicitly answered **“Clock, shell, input and resizing
work”** for the labeled bounded desktop `Gerard workspace (bounded) 71b82074`.
This is the integrated graphical proof. Full-mode stats was independently placed
inside rio .5399, but the user's earlier “I assume” answer is not counted as a
visual check. Program discovery used `whatis stats` and the actual installed
manual section, then generic execution; no stats-specific AI tool was added.

The existing response viewer is launched inside the selected rio. Its parser,
raw retention, animation and subsequent-response regressions pass; this record
does not claim a fresh comprehensive human Markdown/backend-menu visual review.
Existing independent chat/export sessions were preserved. New native assets were
compiled in the guest; final host-only metadata/prompt/launcher changes require
fresh host processes rather than being hot-reloaded into the test servers.

### Remaining limits

Coordinated windows only, no reserved-pane embedding. Shared draw/native rio
process-control semantics are not hostile-code isolation. Supervised rc note
groups are not a whole-guest process quota; detached/rio-owned apps can outlive
the launcher. No new disk quota. Fresh child namespaces do not persist `cd`/env/
binds between commands. Capture is UTF-8 text with replacement, at most 1 KiB per
stream; inspect larger files in portions. Service projection assumes empty attach
names. Unknown disconnected cleanup holds capacity; a restart does not prove old
processes died. Human rio and diagnostic `/tmp` directories can outlive chat.
Live unexpected-network-loss cleanup was not separately forced; automated loss/
cleanup tests cover retained reservations. The updated session supervisor was
checked through configuration tests/help and its existing regressions, not by
restarting the user's already running bridge/VM. No boot/login changes or commit.

Final native compile check: the exact final `workspace-client.c` was installed
through pinned GuestFiles with byte-for-byte readback, then compiled using
`6c workspace-client.c` in the existing guest build directory. An initial copy
from a mount confined to another command namespace was unavailable; copying over
the old read-only source then failed permission checks. Restoring owner write
permission and using `&&` for each step produced empty successful rc exit status,
no stdout/stderr. No failed copy was treated as evidence of compiling new source.
`git diff --check` passed after documentation edits. No commit or push performed.
The final frontend object also linked successfully as a complete native binary:
`6l -o gerard-final gerard.6 windows.6 surface.6 workspace-client.6 viewer.6 markdown.6 viewstate.6`
in the same guest build directory, with empty exit status and no diagnostics.
The already-running client was not replaced by this compile/link check.

## Correct guest execution authority and false command restrictions (2026-10-24)

**183 tests passed**, no skips, in 16.094 seconds with
`python3 -m unittest discover -s tests -v`; `git diff --check` passed.
Three new tests verify literal `window winwatch` forwarding through real local
9P, readiness-dependent shell metadata and scoped host instructions, and recovery
from a stale refusal via the existing bounded reminder with exactly one command
delivery. Existing Ollama and fake-Codex prompt-delivery tests also assert the
shared general-command authority. These checks use fake inference/executors.

Independent live observations: active bounded workspace dc248950… was ready on
5681, conversation2. A host-submitted literal `window winwatch` launcher exited
successfully without diagnostics; that exit alone does not confirm an app. The
user reported persuading Qwen to create the window, separately from this exit
record. An attempted inspection through an old full-mode executor failed because
that executor was unavailable; no successful process-placement check is claimed
for this incident, and no additional window was requested after the user's update.

A separate local-Qwen **tool-choice-only** probe used the installed
`qwen3:4b-instruct-2507-q4_K_M`, corrected shared instructions, simulated ready
resource discovery, and an earlier false-refusal history. The first clarification
still refused. With concrete complete JSON examples and restated execution
authority, it selected the correct workspace `resource_write` for `window winwatch`.
The probe intercepted the request before effects; it did not execute a guest
command or prove graphical success. No new paid/live Codex invocation occurred.
This is an observed improvement, not a guarantee against future hallucinations.

Changes are host metadata/prompt/discovery presentation only: no native rebuild,
new tool, permission expansion, altered policy or process-lifecycle change.
Existing running hosts retain old instructions until restarted. Preserve active
sessions when arranging that restart. Detailed causes, failures and commands are
recorded in LESSONS.md. No commit or push requested for this correction.
A fresh corrected host was started on loopback 5682 with the same bounded profile,
experimental policy and development budgets. Direct 9P discovery verified the
new command-policy text, complete examples and host-shell=false metadata; the
probe conversation was closed. The existing 5681 conversation/desktop was left
running. No native client or new window was started on 5682 by this host check.

## Gerard startup networking option (2026-10-24)

The user selected networking **when opening a new workspace**, rather than a
runtime toggle. Implemented a native off/on startup prompt (default off), `/network`
state display, host optional/disabled policy and fixed per-conversation selection.
The choice freezes when native config is read, before executor registration;
rejected changes preserve state. Both backends and human shells use the selected
namespace. Networking-on projects configured guest `/net`, existing resolvers,
and optional `/net.alt`; native TLS is local, not proxied fd commands. It does
not change host web tools, expose additional Debian files or alter guest IP setup.

Automated: **185 tests passed**, no skips, 16.164 seconds, using
`python3 -m unittest discover -s tests -v`. Tests cover default/off/on, disabled
policy, startup/configuration locking, invalid writes/offsets, isolation, reset
retention, model-operation rejection, readiness metadata and distinct QIDs,
alongside the established suite. `git diff --check` passed after edits.

Native compile: actual 9front `6c` compiled updated executor and frontend sources.
A bounded-namespace link failed because `/amd64/lib/libc.a` is deliberately absent;
this was not counted as a successful link. The outer launcher remains responsible
for the complete build. No library namespace expansion was made for this check.
The updated host on 5683 preserves existing 5681/5682 sessions. The native rebuild,
human startup choice and actual DNS/connection checks are pending the operator's
new-client launch; no live networking success is claimed from metadata or mocks.
No additional paid/model inference was needed for networking tests. No commit.

## Gerard native desktop and left chat panel (2026-10-25)

Implemented native `window -m` launch, rio occupying its invoking window, and
separate labeled input/response windows **inside** that actual rio. The `here`
option uses the current terminal; `console` omits the graphical viewer. A launch
controller waits for the chat child and exact rio lifetime; startup failure has
bounded cleanup of only this owned desktop. Default UI is two chat windows,
stacked in the left third, with right-side space for applications. This is not
pane embedding, a new window manager, persistent tiling or an exclusive area.
Human shells remain available through rio's New menu.

Automated: **188 tests passed**, no skips, in 16.346 seconds using
`python3 -m unittest discover -s tests -v`; `git diff --check` passed. New portable
C coverage exercises actual initial rectangle calculation, nonoverlap, the
one-third width and native minimum width; Markdown regressions cover ordinary
multiline prose, sentence/hard-break spacing, list wrapping eligibility,
alignment-detected drawings, exact code/ASCII spacing, UTF-8 and raw retention.
Existing protocol, backend switching, network choice, web/source provenance,
namespace protection, job accounting, response state and animation tests pass.
These automated checks do not establish graphical appearance by themselves.

Live: the operator built/launched the native client from an outer rio shell on
the isolated current-code host5684, confirmed both chat windows inside its rio,
requested the left-third layout, then reported it worked but prose did not wrap.
Independent 9P/guest execution identified actual service `/srv/rio.glenda.48752`
and labeled windows1/input and2/responses. Existing windows were resized only
once known: input succeeded, response failed because it was not current. After
checking the installed source/readback, only response was selected/resized and
focus restored to input. No keyboard injection, transcript input, unrelated window
replacement or unverified “success” was used. Full error/readback details are in
LESSONS.md; the first compound command's final success did not erase its error.

The wrapping root cause was parser-wide promotion of adjacent prose lines into
preformatted blocks. It now soft-wraps ordinary prose/list rows to the current
width while preserving source hard lines. True code/diagram/raw rows retain fixed
spacing and horizontal scrolling. A comparison on the existing 603-byte completed
answer changed four wrongly preformatted lines into wrappable text without
changing raw response bytes or running inference. Art recognition remains a
conservative heuristic; explicit fences are preferred for ambiguous material.

After an actual outer-shell rebuild, the user explicitly confirmed **“Layout and
prose wrapping work.”** Host discovery independently found conversation1 closed,
conversation2 ready, networking on, workspace **93797df989fdbb438b8be621b7d20bdf**,
actual inner **/srv/rio.glenda.49045**, parent container22. The newly created
windows were already x=36..353, input y=532..764/current, response y=60..524,
without post-start resize commands. Native state was `2 done`, confirming repeated
completed turns. Labels and geometry came from its own native window filesystem;
UI appearance came from the user's separate confirmation.

Final C sources were installed/read back through verified GuestFiles and compiled
with actual 9front `6c`; the outer launcher performed the complete native link
for the user's rebuild. The final additional two-space-column heuristic is
covered by portable tests; no additional visual claim is made for every possible
unfenced diagram. No new paid/live Codex inference or broad live backend-switch,
forced startup-failure, or `here`-mode lifecycle test was performed. No unrelated
server, mount, export or desktop was stopped. Existing bounds and permissions
remain. Host-side placement guidance changes require a fresh host process; served
native files were rebuilt from the existing host's unchanged asset manifest.
No commit or push requested.

Networking follow-up: after the prior committed networking option, the user had
reported “its working.” That is user-confirmed live operation, separately from
this record's metadata (`networking on`); no independent DNS/TLS packet check is
claimed by that earlier confirmation.

# 2026-10-25: bounded linker libraries and optional startup audio

`python3 -m unittest discover -s tests -v` passed **192 tests in 16.472s**
with local networking/FUSE access. `git diff --check` passed. The initial
sandboxed run encountered local-network errors and was interrupted; it is not
counted as a passing run. New tests cover startup audio selection/default off,
configuration locking, backend/reset retention, independent conversations,
disabled/explicitly mapped permissions, malformed 9P writes, model-operation
rejection, QID separation, and output-only VM audio argument construction.

Before restart, actual guest `6c` compiled the changed frontend and workspace
executor from sources installed/read back through the verified mount. Independent
guest commands confirmed missing architecture libraries and audio device files
in the earlier bounded workspace. Post-restart compile/link/readback evidence
is recorded below.

The operator's first audio-on launch failed with `cannot attach #A: no free
devices`; host inspection found no emulated sound hardware. A paused diskless
QEMU test accepted the PulseAudio backend and Intel HDA output codec, showed
the controller in PCI state, and exited zero without stderr. The operator then
reported outer-shell `fshalt` complete and authorized restart. QEMU was relaunched
on the same disk using `tools.session --vm-audio pa`; its actual arguments and
empty startup stderr were independently checked. After the operator reported
`nueve` running, fresh mount identity verification succeeded. Conversation1 on
5645 selected Codex, networking on and audio on; its bounded workspace was
`c59bcf5f1e6eb0fa4ec463ab7376ba41`, actual rio `/srv/rio.glenda.508`.

Live guest execution compiled `proof.c` with `6c`, linked it with `6l`, and ran
it, returning `Gerard linker proof` with empty stderr and successful exit.
Independent pinned-mount readback of
`gerard-audio-link-proof-20261025/proof.txt` matched. An attempted create under
`/amd64/lib` failed with `File system read only`. All four audio nodes existed:
audio/volume read-write, audioctl write-only, audiostat read-only. Bounded status
reads showed codec0/output pin3 and mixer values; no truncation or stderr.
All three jobs exited and global reserved capacity returned to zero. These are
direct guest execution checks, not live model inference or auditory evidence.
After these checks the user reported **“wow! im hearing music!”** This is
human-confirmed audible playback in the restarted setup, distinct from the
automated tests and independent device/status checks. The agent did not initiate
playback or recording, identify the playing program, or perform new live model
inference. See LESSONS.md for exact commands and primary source references.


## 2026-10-26: combined Gerard chat and launcher rename (live check pending)

Automated: **196 tests passed in 16.367s**, using
`python3 -m unittest discover -s tests -v` with required local network/FUSE access.
`git diff --check` passed. New checks cover UTF-8 insertion/character deletion,
atomic input limits, multiline framed input, oversized/truncated/NUL frames,
independent Markdown sections across turns, literal questions, exact raw bytes,
local command output, repeated generations, and partial/error response retention.
The existing backend, namespace, resource, policy, web, mount and animation tests
continue to pass. The wire bootstrap test now verifies `/usr/glenda/bin/gerard`
and explicit installation checks. Portable tests use the actual C helper code
and controller framing/snapshot implementation; they do not draw a rio window.

Live: the old 5645 listener was absent and `.runtime/guest` was unmounted. No
writes were made through it. QEMU and bootstrap services were started on the
existing disk with `--vm-audio pa --guest-timeout 1800`. At this record the guest
export has not reconnected: native compilation, installed-launcher comparison,
combined-window typing/scrolling/resizing/animation, backend switching and native
window/execution validation remain pending. No live model inference was run.
The launcher name changes; project/workspace and 9P paths remain Nueve.

### Optional deadlines, native settings and plumbing follow-up — 2026-10-26

**206 automated tests pass in 16.578 seconds**; `git diff --check` passes. This
includes new no-overall-deadline wait/cancel/global-capacity tests, fake Codex
execution/output-limit checks, bounded Ollama I/O, invalid deadline values,
MCP budgets, complete settings-record parsing, and plumbing state/wire tests.
Positive-deadline timeout/reaping tests remain passing. All inference is fake;
no credentials or paid/live model calls are used. CLI help checks expose
`--timeout`, `--model-io-timeout` and `--guest-plumbing-policy`.

The native settings dialog and combined input/history source are implemented,
but have not yet been compiled or visually checked in the restarted guest.
Shared plumbing's native srvfs projection has not been exercised in the guest;
ports/rules, routing and actual delivery remain unverified. Its opt-in scope is
the launching plumber, not a new workspace-local service. No audible or other
new graphical effect is claimed for this change.

The guest briefly connected during the first supervisor reload; the reload
closed that session while leaving QEMU alive. Updated host services were started
with `--no-vm --timeout 0 --guest-timeout 1800`. The bridge currently awaits the
outer-shell launcher. Live native build/UI and per-backend regression checks
remain pending; saved files were not changed through an unmounted pathname.

## 2026-10-26: automatic native webfs verified in rio

209 tests passed in 16.572 seconds; git diff --check passed. Tests cover actual
webfs startup helper code against mocked Plan9 operations, shared launch namespace,
closed capture/extra descriptors, finite startup/probe waits, failure/no-retry
paths, network-off discovery and full-mode inherited/unknown availability.
Final native executor/helper sources compiled and linked with actual 6c/6l.

Live workspace2 `4dc3877a7965899f15ea057c1c525149`, rio `/srv/rio.glenda.1208`,
networking on: /mnt/web/clone and ctl were available without a manual webfs
command. hget saved the local fixture; independent pinned 9P readback matched.
Mothra launched via native window, its inner-rio label and HTTP200 were checked,
and the operator confirmed the page displayed correctly. Original workspace1
remained unchanged. Temporary HTTP fixture stopped after proof. Actual topng
capture of its window2 produced a 4092-byte PNG, inspected successfully on host.
This verifies native HTTP and image capture; no HTTPS/browser-wide compatibility
or live model inference is claimed by this specific webfs record.

## 2026-10-26: local vision, isolated host jobs and artifact publication

Automated: **225 tests passed in 18.730s** with
`python3 -m unittest discover -s tests -v`; git diff --check passed.
New tests cover PNG validation/pixel transport, latest-image retention and
turn-local history, image limits, incomplete token-budget replies, original
tool-call argument retention, byte-versus-content publication notices, binary publication/exclusive creation/hash readback,
mount-loss rejection, project-copy exclusions/preservation, real bubblewrap
credential/environment/fd boundaries, global job capacity/ownership/cancellation,
output/deadline cleanup, real 9P resource publication, and fake Codex through the
actual STDIO MCP helper. Real FUSE tests exercised publication above 64 KiB and
detach safety. Inference in these tests was fake; no paid service was used.

Installed local model: qwen3-vl:4b-instruct-q4_K_M, ID 84f7ed8042fa. Ollama 0.40.8
reported completion/vision/tools; ollama ps showed 4.3 GB, 100% GPU, 8192 context on
the 10 GB RTX3080 during inference. This is observed residency, not a guarantee
for all context/image workloads. Old Qwen retained. Native topng exists although
its guessed installed manpage path did not.

Live local inference: Qwen read both phrases from the actual Mothra PNG through
guest_read_image. A separate real 9P host-resource turn then created demo.pdf,
waited for process exit, ran pdftotext and published 3154 bytes to
/usr/glenda/nueve/qwen-vl-artifact-catalog-20261026.pdf. Independent pinned guest
readback SHA256 was 359e77a77c81160a59cf37e897a1648b52ed74a21f643013aee920e37b5160de.
Independent pdfinfo confirmed one letter page; pdftotext found Demo and Built
on Debian. A Poppler rendering was inspected and contained both lines legibly.

The operator started a fresh native Gerard on isolated listener 5688, leaving
existing 5645 sessions running. Its actual workspace was
53b8fdd067d7312907341ba6a4b5926a, rio /srv/rio.glenda.1863, container 12,
bounded with networking/audio/plumbing chosen on. These are recorded evidence,
not future configuration. An initial host-submitted Qwen request to open and
capture the PDF exhausted its generated-token budget after resource_list; no
control write occurred. A subsequent explicit development resource request ran
native window page on that PDF. Rediscovery found inner window 2 with the PDF
label. Native topng produced a fresh 3504-byte,600x400 PNG at
/usr/glenda/nueve/vision-live-pdf-20261026.png. Host image inspection verified the
visible page, and another host-submitted Qwen turn on this same native client's
conversation read its exact two lines using actual pixel input. Runtime image
SHA256: c57ad7f0f2007404c80a49a73b54b2269c8419b350079a525adb1c155eda3836.
This proves native rendering and image interpretation separately; it does not
claim Qwen autonomously completed the whole open/capture sequence, nor a
human-typed end-to-end workflow or new manual input/resize verification.

Earlier unsuccessful experiments are retained in LESSONS.md: valid-but-blank
PDFs, per-job /tmp confusion, incomplete tool generation, a history-normalization
bug and mismatched catalog example paths. They were not accepted as success or
automatically retried after unknown effects. The final simple catalog-based
workflow succeeded; arbitrary document quality/model reliability remain limited.

Deployment: updated server 5688 has Qwen/Codex, vision/host resources and fetch-only
web access. It has no newly configured Brave key. Existing5645 server is not
hot-reloaded. The original live FUSE daemon still has its 64 KiB file bound; all
live PDFs/captures above were smaller. The 8 MiB bridge is tested but requires a
coordinated host/bridge restart to activate in the main session. No live Codex
image/artifact inference, remote inference or audible playback/recording was
performed. New settings/device switches were not introduced by these features.
## 2026-10-26: Gerard inline emoji and bundled Noto font

Implemented display-only support for catalogued Unicode emoji. The supplied
`gerard-emoji-1.0.tar.gz` kit was inspected for its sequence catalog, native
OpenMoji masks, code license, artwork/Unicode attribution and documented font
build process. Its README explicitly says Noto font files are not included. The
pinned Noto Emoji source and OpenMoji SVG source were locally hash-checked
against the kit lock file and used to generate a native Plan 9 16 px sequence
font and matching 16 px k8 masks. The runtime bundle packages them with the
exact catalog and font notices. Archive SHA256:
`443f90ed9f8d264f59783177969a078102483c13b205e04f684a8620927f2fe0`.

Checks performed: runtime archive passed `gzip -t`; its tar listing contains
the `gerard-emoji/` root and required catalog/font/license paths; the 16 px
sequence font exists (611 bytes), generated with 3,857 Noto glyph entries, and
catalog/font data were compared byte-for-byte after conversion.
`guest/chat.rc` installs it from a read-only 9P asset on launch; the native
viewer substitutes only catalogued sequences while painting and retains source
UTF-8 bytes. Inline code and preformatted blocks stay literal. Host prompt guidance now
allows ordinary Unicode emoji, not private glyph IDs.

An isolated updated Nueve host process was started on `127.0.0.1:5689` with
the verified guest mount, Ollama `qwen3-vl:4b-instruct-q4_K_M` (from `ollama
list`), Codex, bounded workspace and updated asset manifest. It logged
`agent9 listening on 127.0.0.1:5689`; existing services were left untouched.
The guest has not yet fetched the new asset, rebuilt Gerard, or displayed a
sample. No live model inference was run. The existing automated suite was not
run for this change; `git diff --check` passed.

## 2026-10-26: Confirm before graphical backend reset

The native response viewer now watches for the host's exact reset-required
backend-selection error and presents a modal. Confirm queues the ordinary
`/reset` then `/backend NAME` commands; Cancel leaves the selected backend and
model context unchanged. Unknown backend, busy and other errors do not trigger
the prompt. The host remains authoritative for the actual reset and switch.

Source/documentation inspection only; `git diff --check` passed. The unit suite
was not run. This client change has not yet been compiled by 9front or visually
verified in rio. The updated source is served by the isolated test Nueve listener
on port 5689; starting `chat.rc` there will rebuild the native client. No live
backend switch was performed.

## 2026-10-26: Selectable Gerard history and explicit command controls

Implemented source changes for button-1 drag selection, button-2 copy-to-snarf,
and Run/Window controls on explicitly tagged rc fences. Both controls use the
existing workspace 9P resource; capture mode polls bounded guest results, while
Window mode reports only launch acknowledgment and leaves the process under rio
control. The internal UI frame has a distinct action bit so pasted chat text
cannot masquerade as a click.

`git diff --check` passed. I found the host session lock held; `tools.session`
reported that a Nueve launcher is already running. A read-only 9P connection to
the active host listener on 5645 confirmed that its `viewer.c` and `client.c`
assets match this working tree. The existing conversation reported guest
workspace execution disabled. The rio desktop was not visible to the available
UI tool, so no 9front compile, guest interaction, or visual selection/action
check was performed. The automated suite was not run. The sources are available
from the active 9P listener; rebuild Gerard from a guest rio shell before
treating the controls as live-verified.
### Startup permission selector emoji — 2026-10-26

Added the bundled 🌐 networking, 🔊 audio and 🔗 plumbing icons to the native
settings selector. Each remains paired with its text label, and missing emoji
assets fall back to the existing text-only selector. This change uses the local
emoji catalog/font/masks and does not change the trusted setting values or
startup permissions. Source inspection only; no guest compile or visual check
has been performed for this revision.

### Run-block output window — 2026-10-26

Changed the native **Run** control to keep the bounded guest capture semantics,
but display its confirmed stdout/stderr/state in a separate rio result window.
The existing native window helper verifies the displayed text and leaves the
window under human control. Captured command output is no longer appended to
Gerard's chat history; **Window** remains the interactive launch action. Guest
output control bytes are escaped before display. `git diff --check` passed. No
guest rebuild, automated test run or live rio visual check was performed.

### Startup setting write diagnostics — 2026-10-26

After a reported generic “Settings write failed/unknown” message, the active
5645 listener had no remaining conversation to inspect. A separate 5688 session
was unrelated and recorded all three choices on. Updated the selector to name
the specific permission and show the 9P error or short-write count; it still
blocks further Apply attempts after an uncertain write. This is diagnostic
improvement, not a confirmed repair of that lost attempt. No guest rebuild or
live retry was performed.

### Startup network-choice write failure — 2026-10-27

Reproduced the host protocol independently with a disposable conversation on
5645: initial `optional off`, one `on` write returned 2 bytes, and a separate
read returned `optional on`. The host mount and server were present. Source
inspection found the native startup dialog called `emojiinit`, which read
`workspace-config`; that read intentionally freezes launch choices before the
user presses Apply. Changed startup emoji initialization to use the established
default asset path without reading the frozen snapshot. Established/current
workspace views still resolve assets from `workspace-config`. Added a regression
check for that startup call and extended the 9P selection test to read all other
settings/capability discovery files before writing network. Both focused tests
passed; `git diff --check` passed. Restarted the exact 5645
agent process after confirming it had no active conversations, then read
`viewer.c` over live 9P and confirmed it contains the startup fix. The guest has
not rebuilt/launched that source, so there is no live rio confirmation. The full
suite was attempted
twice and exits with signal 11 in the pre-existing Markdown parser test
`test_code_ascii_spacing_tabs_blank_lines_and_html_are_inert`, at
`ctypes.string_at` in `tests/test_gerard.py:101`; it fails before the new
settings check in discovery order. This change does not touch the Markdown
parser.

### Visual input startup choice — 2026-10-28

Added a per-conversation **Visual input** startup setting, initially off, to the
native settings selector and the compatible console startup path. The host can
remove the option with `--vision-policy disabled`. The 9P `/vision` node and
capability metadata report the selected state; host context gates Ollama's
`guest_read_image` schema and Codex's per-invocation `view_image` feature flag.
Reset and backend switching retain the selection. Added host tests for selector
framing/state isolation, default and disabled policy, capability reporting,
Qwen tool gating and Codex CLI flags.

`test_workspace.py` passed (31 tests), `test_vision_artifacts.py` passed (16),
and `test_codex.py` passed (13), each run with the local socket/host-job
permissions those suites require. The complete discovery run stopped with signal
11 at the existing Markdown C parser case
`test_code_ascii_spacing_tabs_blank_lines_and_html_are_inert` in
`tests/test_gerard.py:101`; it did not reach the rest of discovery. `git diff
--check` passed. No QEMU/9front session was running, so the updated guest client
was not compiled or visually checked in rio. Codex CLI flags were checked by a
fake executable test; no live Codex or Ollama inference was performed.

### Installed Plan 9 sources startup choice — 2026-10-28

Added default-off read-only `/sys/src` access for bounded launches, selected in
Gerard settings or console startup and reported by `/sources`. The host controls
availability with `--guest-sources-policy optional|disabled`; full mode inherits
its guest namespace. Both backend instructions and the resource catalog report
the selected source scope. Native setup uses the existing `srvfs -R` projection
and provider cleanup rather than granting access to all `/sys`.

`python3 -m unittest discover -s tests -p test_workspace.py -v` passed 33 tests,
including source selection isolation, malformed/offset writes, frozen snapshot,
reset/backend retention, host disable, full-mode inheritance and read-only setup
coverage. Python compilation and `git diff --check` passed. The earlier full
suite attempt remains blocked by the pre-existing Markdown parser signal 11
recorded above. This revision has not been rebuilt or checked inside live rio;
the user's running Gerard/server have not been interrupted to install it.

### Doom exits with I_Error — 2026-10-28

Live 9P status on 5689 conversation 2 recorded Doom exiting with `I_Error`, while
ordinary guest commands completed. A single capture-mode reproduction using
`games/doom -nosound -nomusic` returned `W_InitFiles: no files found`. Source
inspection of `/sys/src/games/doom/i_system.c` confirmed its lookup includes
`/sys/games/lib/doom`; guest `ls` confirmed `/sys/games` was absent in the bounded
namespace. Added a read-only `/sys/games/lib` projection using the existing
`srvfs -R` helper and tracked its provider for cleanup. Source access and game
data access remain separate. This repairs namespace configuration for future
launches; Doom gameplay and successful graphical startup after the change have
not been verified. Existing workspace namespace was not changed in place.

### Snarf code blocks — 2026-10-29

Replaced the viewer's Run button with Snarf. Its handler assembles the complete
rc block and writes it to `/dev/snarf` without sending an execution frame.
Window retains explicit interactive launch. The middle-button selection action
is now labeled `snarf`. `git diff --check` passed. No native rebuild or live rio
selection/clipboard validation was performed for this revision.

### Model display — 2026-10-30

Added a read-only `model` node and native header/startup display. Codex reports
its configured model immediately or the startup-header model after invocation;
assistant response text cannot supply it. Fake CLI regression covers this
separation. No live inference or native rebuild/visual confirmation performed.

### Gerard mascot portrait — 2026-10-30

Added a 64×64 libdraw header portrait and two pending-state loops (thinking and
laptop typing), sharing the existing 450 ms UI timer and pending-state lifecycle.
Generated artwork from the supplied character sheet, inspected the atlas, then
trimmed/resized cells proportionally and inspected the actual 64px atlas. Runtime
asset is 98304 bytes (256×128×3 BGR). The original design sheet is unchanged.
No inference/protocol history contains animation frames. Python compilation and
`git diff --check` passed. Native guest compilation and human visual checks
remain pending; host artwork inspection does not prove rio rendering.

### Mouse-wheel help — 2026-10-31

Removed the `wheel: history` composer hint after the user reported no wheel
input in the current 9front/QEMU environment. Gerard still accepts wheel button
bits when delivered; no VM/input-driver changes were made. This label-only
change does not establish whether the missing events originate in QEMU or the
guest input stack. `git diff --check` passed; native rebuild remains required.

### Remove persistent UI help hints — 2026-10-31

Removed composer mouse instructions, working-state shortcut hints, settings
checkbox click hints and explanatory footer, and shortcut annotations from
settings/backend dialog buttons. Action labels, model/status, actual errors and
confirmation consequences remain visible. Reclaimed the composer help row for
history. The human confirmed IntelliMouse mode fixed wheel input; no wheel hint
was restored. `git diff --check` passed. Guest rebuild and visual check pending.

### Host directory listing repair — 2026-11-03

Removed the bridge's 128-entry directory rejection. Directory stat decoding now
retains a partial record across transport reads and reports a truncated record
at EOF. Added a 513-entry real-9P regression verifying all names and fid cleanup.
All eight `test_guest_mount.py` tests passed, including live FUSE mount-loss and
host-fallback protections. `git diff --check` passed. Restarted the host launcher
to activate the bridge; actual guest directory readback awaits reconnection.
Linux inotify-instance exhaustion is separate from this directory-listing cap.

### Windows retained after application exit — 2026-11-06

Source investigation found that bounded network-on launches started a background
webfs after mounting `/mnt/wsys` and binding `/dev` to the command's window.
Closing descriptors alone does not drop an inherited mount; upstream rio
`wind.c:wclose` deletes only on last reference. Moved webfs startup ahead of the
window-specific mount/bind, preserving its selected networking, namespace-shared
mount publication, probe and descriptor cleanup. Full mode is unchanged.

Four `test_guest_webfs.py` tests passed, including a new host-compiled test of
the actual native `bounded()` builder against mocked OS mount state: network
on/off, full inheritance, and failed window attachment. All 33 workspace tests
passed; `git diff --check` passed. No full-suite rerun: the documented pre-existing
Markdown-parser crash is unrelated to these native namespace changes. No model
inference was used. Live 5645 inspection returned connection refused and host
process inspection found no QEMU, so guest compilation and real window-lifetime
confirmation were unavailable. This is a source-supported fix with simulated
regression evidence, not yet confirmation of the user's graphical symptom.

Next native validation: build a new workspace with networking on; run
`window rc -c 'sleep 2'` in its human shell and launch an equivalent short
command via the workspace Window mode. Confirm the new window appears and then
its ID disappears from that same rio's `/mnt/wsys/wsys`, while existing windows
remain. Repeat with networking off and verify `/mnt/web/clone` remains usable
when networking is on. Test exit of a real interactive application separately;
do not delete windows still owned by live children or intentional text viewers.

### Follow-up: application windows still retained — 2026-11-06

The user reported that the webfs-ordering change did not resolve their symptom.
Live 5645 conversation 1 identified bounded workspace
`5d8307feb1ede5b41a720e1d749e57af`, inner rio `/srv/rio.glenda.550`, networking
on. Through its existing 9P workspace executor, native
`window rc -c 'echo lifecycle-proof; sleep 2'` exited and left no new window.
Supervised `echo supervised-lifecycle-proof; sleep 2` ran as PID897, window6,
exited successfully; later enumeration of that same rio showed window6 absent.
A test-owned stats launch (PID969/window7) failed with `stats ...: sysname`
before cancellation; independent `test -d` reported its window removed. This is
failure cleanup evidence, not successful graphical stats validation.

The existing Acme window4 remained, and its console snapshot contained
`child: can't mount /dev/cons: permission denied`. Installed Acme source locates
this at `exec.c`'s failed `fsysmount` call; it is not proof that Acme itself
exited. User confirmed the last test used Acme's Exit command and that other
applications also leave windows. Installed `/sys/src/lib9p/post.c` confirms its
server forks with RFNAMEG, consistent with private webfs server namespaces.
No unrelated window or application was killed. Requested an operator `ps`
snapshot from the outer namespace because `/proc` is absent in bounded mode.
The real-application exit symptom remains unresolved; successful short-window
checks must not be presented as a completed repair of it.

### Restore native process control — 2026-11-06

User approved guest-identity-wide `/proc` access after the surviving-Acme process
snapshot and installed libthread shutdown-source inspection. Added native `#p`
binding before the driver mask, a scratch `/proc` mountpoint, and explicit host
capability/instruction metadata. The native namespace harness now checks that
process access is installed before masking and remains present at completion.
Four native-webfs/namespace tests and 33 workspace tests passed; Python
compilation and `git diff --check` passed. Started an isolated echo-backend test
server on 5690 and requested a fresh native guest build/workspace. Real Acme
Exit, peer-process termination and window disappearance remain pending; existing
workspaces are not retroactively changed.

### Live native libthread shutdown after /proc restoration — 2026-11-06

Fresh echo test conversation 1 on 5690, workspace
`a5d891ae770e30682488396a42e5b93f`, inner `/srv/rio.glenda.1518`, has native
`/proc` and networking on. Guest `ls /proc/1` and `ps` worked. Compiled a
small native Plan 9 program with `6c`/`6l`: threadmain starts a proccreate worker
sleeping for 60 seconds, sleeps 200 ms, then calls threadexitsall(nil). Both
capture PID1729 and window PID1738/window2 exited successfully in under a second.
Independent subsequent `ps | grep nt1518` returned no matching processes,
`test -d /mnt/wsys/wsys/2` reported removed, and `/mnt/web/clone` remained
available. This verifies real native multithread shutdown and window filesystem
lifetime; no pixels or human graphical interaction were inferred from it.
Launched test Acme PID1758/window3, job `390ad0524b3e8c54b2bf3b9347c723cb`,
and requested human Exit to verify the reported application path separately.
That result is pending. Echo intentionally offers no visual-input capability.

### Acme Exit confirmed with native /proc — 2026-11-06

Human confirmed that Acme's Exit removed the entire new window in the echo test
workspace. Independent 9P job inspection recorded PID1758/window3 as exited with
empty exit status. A subsequent guest command reported `window-removed` for
`/mnt/wsys/wsys/3` and `process-exited` for `/proc/1758`; `ps | grep acme` showed
only the three older Acme workers (1377/1379/1381) from the previous workspace.
Those unrelated old processes were left untouched. The normal 5645 server's
`workspace.c` and `workspace-setup.rc` assets exactly matched the tested sources;
new normal-launcher workspaces will rebuild the fix. Existing workspaces are
unchanged. Cleaned only the three test-owned `.nt1518` source/object/program
files via guest execution. This validates human Acme Exit plus independent
process/window removal, not live model inference or every installed program.
