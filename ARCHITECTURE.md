# Architecture

## Native guest workspace and execution

The host-selected `WorkspaceConfig` defines bounded/full, guest cwd, optional
read/readwrite device/service projections and finite job/output limits.
Standalone execution is opt-in; `tools.session` selects bounded by default and
supports full or the legacy no-workspace path. This deliberately supersedes the
old blanket prohibition on guest execution. It never grants Debian execution.

`guest/chat.rc` builds and launches the executable with native `window -m`.
The `here` option lets the executable occupy the current terminal. Rio takes
that invoking window; `guest/workspace.c` does not allocate a second container.
The actual nested `/srv/rio.USER.PID` is established as before.

`guest/workspace-client.c` forks one chat child into a native inner window,
reopening stdio and retaining the same conversation and namespace mount. For the
normal graphical client this window occupies the left third from top to bottom.
The renderer inherits that window and calls `initdraw`, without creating a second
response window. This is one native chat surface, not simulated pane embedding
or enforced tiling. Console mode retains a native console compatibility path.
The human uses rio's New menu for additional shells rather than receiving an
extra automatic terminal behind the chat UI. Both backends launch apps in the
same inner service, normally through native `window PROGRAM` rc commands.

A launch controller stays in the container, waits for the chat child, closes its
conversation when it dies, then remains until the exact rio service disappears.
This prevents the calling shell from drawing over a still-running desktop.
Quitting/closing input leaves human rio alive; closing the desktop restores the
calling terminal in `here` mode. The response viewer still has independent close
and raw-console fallback behavior. Input startup uses a bounded acknowledgment;
failed startup closes only this conversation and its just-created rio, with no
retry or replacement. The native client’s environment/namespace stays private
from the calling shell. No backend protocol or authority is changed.

Rio launches `/bin/rc` for human/new-window processes. Only in this rio's private
namespace, that path binds a trusted native rc gate. The gate invokes the saved
real rc after installing the selected namespace and closing inherited extra
fds. It handles both ordinary `rc` argv and rc script `#!` argv. The one initial
startup command is consumed once; no window/process number from old logs is
configuration. The supervisor retains its trusted cleanup namespace privately.

Bounded setup (`guest/workspace-setup.rc`) starts cropped `srvfs`/`exportfs -R`
providers and a private RAMfs root. C opens those fds, clears the inherited mount
table with `RFCNAMEG`, mounts selected trees with required `MCREATE` flags,
creates private env/fd mounts and exposes only the actual inner rio service.
It binds the native process device at `/proc` for libthread notes and normal
application shutdown. Process access follows the guest identity and includes
processes outside Gerard; this is not a workspace process-isolation boundary.
It then applies a one-way `#c/drivers` mask (`chdev & |deM`), retaining pipes,
environment, descriptor duplication and 9P mounting, while denying raw root,
service/proc/console/mouse-driver reopening. Read-only providers enforce rights
even after unmount/bind attempts. Explicit `/srv/NAME` projections are reexported
read-only or readwrite at `/n/NAME`. Mutable RAMfs is scratch; the only default
persistent writable export is the verified guest subtree. A preflight checks
mounts, writable scratch and real rc/program lookup before readiness.

These are filesystem/device boundaries, **not** adversarial isolation of draw,
processes or disk consumption. Rio shares draw, and its normal process-control
facilities remain. Full mode deliberately inherits the selected identity's guest
namespace and rights. Detached/new-rio-owned processes are not a whole-guest job
quota. The configured namespace is reapplied for each command; child namespace
changes do not persist. Both human shell and agent commands share files/rio.

Shared execution guidance explicitly scopes legacy rio allowlists to their own
endpoint and describes workspace commands as general rc, not a program enum.
Discovery includes complete run-control JSON examples. The existing bounded
no-action reminder repeats this trusted authority without executing/retrying
anything itself. Both backends receive the same guidance. Ollama's per-session
shell metadata follows executor readiness; `host_shell` remains false. These
presentation corrections add no runtime permissions or command-specific tools.

### Linking and audio access

Bounded setup projects installed `/amd64/lib` and `/386/lib` through read-only
srvfs providers, in addition to existing headers/bin/library data. This fixes
compilation succeeding while the guest linker could not open libc.a. These
providers share the existing lifecycle/cleanup and never grant writable system
libraries or a Debian compiler execution path. The maximum provider set remains
within the existing 24-fd native bound, including eight custom services and both
network projections. Architecture trees absent from the guest are skipped.

Audio follows the same human-at-startup choice as networking: default off, a
per-conversation `audio` node, optional/disabled host policy, exact single on/off
writes and the shared config freeze before native startup. Reset/switch retain
it. Existing explicit per-device audio mappings use configured/mapped mode;
startup cannot widen a host read-only mapping. Full guest mode inherits audio.
The generic startup prompt helper handles both choices; `/audio` is informational.
Model resource tools have no enable-audio operation. Capabilities report selected
permissions separately from actual hardware availability.

When requested, trusted native bootstrap selects a complete configured `/dev`
audio source or privately attaches `#A` when `/dev/audio` is absent, then verifies
audio/audioctl/audiostat/volume before rio starts. Setup projects only those named
files: audiostat through the read-only device provider, others through the
readwrite device provider. It never enables raw #A reopening inside bounded
commands or exposes unrelated device files. Source failure is reported instead
of claiming audio works. The guest identity's shared audio/mixer and possible
capture rights are explicit; QEMU hardware/backend configuration is separate.

### Networking selected in Gerard

The native console prompts for on/off **before** starting a bounded workspace,
with Enter selecting off. A per-conversation `network` file accepts one exact
on/off write before startup; reads report policy/state. The host checks that no
writer, turn/history, job or executor has established the environment. Reading
`workspace-config` freezes the choice before C consumes it, closing a race before
executor registration. Rejected changes leave state intact. Reset/backend changes
retain selection. `/network` is informational once running. Model resource tools
have no networking-selection operation. `--guest-network-policy disabled` can
forbid enabling it; default optional still starts offline without human selection.
This is a trusted-local control interface, not cryptographic proof of human origin.
Full mode inherits its network and does not pretend to enforce an offline option.

The selected configuration carries a literal `network on` record. Trusted native
setup exports the invoking guest's `/net` (and `/net.alt` when present), including
its existing cs/DNS mounts, into every selected child namespace. It requires
`/net/tcp/clone` and `/net/cs`; no guest IP configuration is rewritten. The network
providers are owned by this workspace and cleaned with its other projections.
Network access can reach the guest identity's destinations/control files, including
private addresses; the separate host web-tool destination filter does not govern
arbitrary guest commands. This adds no Debian execution or filesystem roots.

TLS is a significant native semantic boundary: `/net/tls/*/ctl` accepts a process
file descriptor (`tls(3)`), which cannot be proxied through exportfs as though the
number referred to the caller. Network exports exclude `/tls`; the native C
namespace binds `#a` locally at `/net` before driver masking (and at alternate
network mount when present). Existing masks still deny reopening raw drivers.
This preserves caller-side descriptor semantics instead of executing TLS fd
commands in the export server. Actual connectivity, DNS and TLS failures remain
operational results; a selected-on flag alone does not prove Internet access.

The backend-independent resource `workspace` reuses `resource_list/read/write`
and Codex's existing MCP bridge. Its `ctl` accepts bounded run/status/cancel JSON;
`status` exposes observable job state; `result` is the existing per-connection
last-operation record. This is not the document FUSE bridge. A separate
per-conversation ORDWR `workspace` fid leases the native executor; read-only
`workspace-config` supplies trusted startup config. Read packets have a fixed
128-byte version/token/length header followed by exact UTF-8 command/cwd bytes.
Native acknowledgments correlate workspace/token/PID, separate launch from
terminal state, and hex-frame bounded output. Completion events cannot clear
another partially read packet. Duplicate delivered tokens do not execute twice.
New assets and channel nodes have separate QID ranges; old QIDs remain stable.

`WorkspaceBroker` shares job capacity across conversations/backends independently
of inference capacity. Run reserves before delivery. Only confirmed terminal
cleanup releases it; cancel receipt, caller deadline, close and disconnect do
not. Retained owner fids may deliver cleanup proof even after conversation
removal. Missing executors fail, disconnected identities cannot re-register,
and unknown outcomes are never redelivered. Output/error bytes are absent from
capability metadata; readable job state is tool data, never new authority.

`guest/workspace.c` launches real guest rc processes, never text into cons.
Capture uses null stdin, independent bounded stdout/stderr collectors and an
exec-readiness pipe. Window mode creates a native window tied to its process and
launches there. A supervisor checks exit plus the owned note group, kills via
native `/proc/PID/ctl` on deadline/cancel, reaps, and reports unknown if cleanup
cannot be established. Collector cleanup is bounded. Process launch/exit do not
by themselves verify task effects. Detached processes remain a documented limit.
The executor can accept later requests while an app is running. A watcher tracks
the exact rio service, stops owned workers on closure and unposts only its own
providers. Chat exit keeps human rio alive; transport loss quarantines uncertain
capacity. No silent workspace replacement or automatic action retries occur.

The existing Markdown renderer, raw snapshots, working animation, backend/history
selection and strict/experimental rules remain separate. Runtime notices record
job identity/state/control operation without copying stdout into assistant
history. User intent gates experimental post-web execution; external text is
untrusted. This is a conservative heuristic, not semantic command validation or
prompt-injection immunity.

## Development session startup

`tools.session` is a foreground host supervisor. It serializes startup with a
file lock, starts owned services under the existing private child subreaper,
and uses bounded readiness checks. It never probes the bridge's one-shot
listener by connecting to it. A verified guest mount gates combined-backend
startup. Existing VMs and matching setup services can be reused; unrelated
listeners and stale mounts require explicit recovery. Cleanup leaves QEMU
running and stops only owned host processes.

The fixed `start.rc` setup asset installs a persistent guest launcher, restores
guest networking and the scoped exports, waits for the combined service and
launches the native client. The first guest command is manual; no login or boot
profile is changed. The added installation asset uses a distinct QID from the
backend-discovery file.

The optional `listen1` window export redirects stderr to the guest's
`/tmp/nueve-export.log`; its per-connection diagnostics must not share the chat
console. This export and the writable workspace bridge remain independent of
the native chat client's lifetime. Launcher installation restores owner write
permission before replacing a previously installed read-only copy.

## Gerard display boundary

Shared host policy instructions ask both Codex and Qwen to format answers using
Gerard's supported Markdown subset, preserving literal code/ASCII in fences and
honoring explicit plain/exact output requests. This changes prompt guidance only;
the same renderer consumes either backend's unchanged response bytes.

The event process draws scrollback above a two-line bottom composer in the same
native window. The network/controller process remains separate, so inference
cannot block keyboard, mouse, resize or the 450 ms working timer. The controller
and renderer communicate through a local pipe with a four-byte big-endian length
and at most 16384 input bytes (not newline-delimited: pasted newlines are kept).
Its high header bit distinguishes an explicit viewer action from composer text;
payload bytes or pasted control characters cannot synthesize a Run/Window click.
The action still travels through the existing 9P resource; no 9P or guest
execution protocol changed.
The renderer allows one outstanding submission and retains an editable next
draft. Startup choices still occur in the launcher console before namespace
construction. Neither backend gains a new execution/input-injection mechanism.

The input process reads the existing bounded response to EOF and retains exactly
those bytes in local `response.N` files. Only a completed snapshot is published
as `Done`; errors publish `error.N` separately and retain any partial raw bytes.
The viewer polls **local UI state**, not rio transcripts or remote inference
status, and never rewrites source bytes. Complete sequence/state records ignore
partial reads and stale generations. Working animation occupies only a drawing
header and never enters response/history/executor files. Inference, resources,
policies, cancellation semantics and capacity accounting stay on the host.
Drawing initialization can fail into console compatibility; closing an active
combined window ends the chat connection and leaves its human rio alive. The parent
cleans up its response-view process group; the view also checks parent liveness.

The display parser preserves code/indented/multiline spacing and uses a fixed
font. Prose and list rows soft-wrap to the current panel width, including ordinary
multiline paragraphs; code and alignment-detected art pan horizontally. Adjacent
prose lines alone are not preformatting evidence. Raw response bytes remain
unchanged, with literal raw mode retaining fixed rows. Inline markup is
styled locally, HTML remains literal, link destinations stay visible and inert.

Catalogued Unicode emoji are display-time substitutions only. `guest/emoji.c`
matches exact supported sequences; `viewer.c` draws their private Noto glyph from
the local 16 px `sequence.font`, falling back to a cached OpenMoji native mask.
The original UTF-8 stays intact in response snapshots, conversation history,
raw mode and copy-to-snarf. Inline-code and preformatted/code lines remain literal. A compact,
read-only 9P build asset carries the catalog, masks, generated Noto font and
license notices; `chat.rc` installs it under the dedicated guest workspace's
`gerard-emoji-runtime` directory on first launch. Host prompt guidance allows
ordinary Unicode emoji but never asks
models to emit private-use glyph IDs.
Independent question/assistant/notice sections are appended to bounded local
scrollback with fresh parser state, so an unclosed code fence cannot style the
next question. Original `response.N`, `question.N` and `notice.N` remain separate.
Rendering evicts old local sections at about 2 MiB/65536 lines; it never edits
host conversation history. A completed state is published after command capture
closes. Button-1 drag selects displayed line text; button 2 copies that selection
to `/dev/snarf`, while Copy latest raw retains its exact-byte behavior. A fenced
`rc` block carries parser metadata for its code region. The viewer adds explicit
Run (capture) and Window controls; only a click on those controls emits a typed
action frame distinct from composer text. The chat process sends one bounded
JSON write through the existing per-conversation `resources/workspace/ctl` 9P
resource, then reads its operation result. It uses the host-selected workspace
deadline and the guest runtime's 384-byte command limit. Run/capture mode polls
the runtime-issued job ID, then opens a native rio window containing bounded
stdout/stderr/exit status; command output is not appended to chat history. The
existing window creation helper confirms the displayed text before leaving the
result window under human control. Window mode launches the command interactively
and reports launch acknowledgment and job identity without claiming an effect,
allowing the chat loop to continue while the guest process retains global
capacity. Ctrl-C abandons the local wait, not the guest job.
Neither mode changes raw assistant bytes, model history, or the legacy window
protocol. Known runtime and source-attribution envelopes receive separate amber
presentation. These unstructured labels are not authentication: execution truth
still comes from host records and guest operation results, never the renderer.

Additional read-only build assets use a separate QID range starting at 16, leaving
existing assets and backend-discovery QIDs unchanged. Setup reuse validates all
assets, preventing an old server's static asset table from serving a new launcher
that it cannot fully build. The display layer itself adds no authority; the separately configured workspace execution resource is described above.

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
* `agentfs/registry.py`: bounded host-configured backend names and curated public
  capabilities. Guest input resolves names only, never constructs adapters.
* `agentfs/codex.py`: optional host-side `Backend.chat(messages)` adapter using
  bounded, one-shot `codex exec`, a configured cwd, explicit sandbox, and final
  stdout text. Read-only by default; workspace-write on the explicit guest mount.
* `agentfs/guestfiles.py`: bounded descriptor-relative guest text operations and
  tool schemas shared with Ollama; host/guest mapping instructions for both models.
* `agentfs/resources.py`: trusted resource definitions, per-conversation control/
  status namespace, bounded operation lifecycle and the shared 9P resource client.
  Its trusted catalog also enters backend instructions; tool discovery refreshes
  availability without making model-generated declarations authoritative.
* `tools/resource_io.py`: pinned native 9P control/status fids, one message write
  and single-read snapshots without document semantics or FUSE assumptions.
* `agentfs/resource_mcp.py`: invocation-local STDIO binding of that same client
  for Codex; no separate guest protocol or resource semantics.
* `agentfs/web.py`: optional host-side Brave search, public HTTP(S) retrieval,
  readable text extraction, source attribution, and curated web capabilities.
* `agentfs/_web_worker.py`: one-operation subprocess, containing all DNS/TLS/HTTP
  and extraction work; the host adapter kills/reaps it at its hard deadline.
* `tools/guest_mount.py`: optional unprivileged 9P-to-FUSE bridge using Debian's
  fuse-python bindings. A guest-initiated export avoids QEMU forwarding changes.
* `agentfs/_codex_runner.py`: private per-invocation Linux supervisor; a child
  subreaper which terminates/reaps the CLI and descendants, including helpers
  that create separate sessions. No shell or Codex conversation state lives here.
* `guest/client.c`: Gerard, Nueve’s native 9front C client using open/read/write and libbio.
  It reads framed questions/commands from the local GUI pipe (or console) and preserves its
  existing conversation and independently forked window executor.
* `guest/surface.c`: retains bounded, byte-exact local response snapshots and
  publishes complete sequence/state records for the combined native chat surface.
* `guest/viewer.c`: a libdraw/libevent process sharing the native chat window; 450 ms
  timer redraws only a fixed status header while the parent blocks on 9P response
  reads. It lays out bounded local history and a bottom composer, copies raw bytes to snarf,
  and sends the existing cancel control; no backend logic or shell execution.
* `guest/markdown.c`, `guest/viewstate.c`: independently testable display-only C
  parser and local sequence/animation lifecycle. The source buffer is immutable.

No HTTP client, Python runtime, or model is installed in the guest. Model output
is displayed as text and is never interpreted as a command. The filesystem
exports only agent files and fixed installation assets, never a host path or
shell endpoint. Loopback binding is intentional: this initial unauthenticated
service is for this local QEMU guest, not a multi-user or public network service.

Backend configuration is server-wide; each conversation selects a registered
backend, defaulting to the host's `--backend`. Nueve's history is supplied once as JSON context to each fresh CLI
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
Its private `/dev` includes devpts owned by that user namespace, allowing Codex's
native command tool to allocate pseudoterminals without using host devpts.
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

## Backend selection and capability discovery

`--enable-backend` adds adapters alongside the existing default. Backend-specific
model settings keep Ollama and Codex identifiers independent; legacy `--model`
applies to the default only. Both adapters share the same verified GuestFiles
object and explicit mapping. Echo has no guest tools. No adapter settings can be
changed through the served filesystem, and credentials are never serialized.

`/backends` lists registered names. `/<id>/backend` reads/selects the conversation
backend; `/<id>/capabilities` returns its curated JSON description, including
model (null when unknown), aliases, writable scope, operations, permissions, and
limits. Metadata is snapshotted per open on first read. Existing qid assignments
and request/response behavior remain intact; the new files use unused qid slots.
The native client implements `/backends`, `/backend`, and `/backend NAME` through
these files, displaying selection at startup and after switching.

In the combined graphical client, a registered backend selection first reaches
the authoritative host. If it is rejected specifically because conversation
history exists, Gerard recognizes that host status and shows an input-capturing
modal. Confirm queues the ordinary `/reset` and `/backend NAME` commands in order;
cancel does not alter backend or host history. Unknown names and active/cleanup
errors are not converted into reset prompts. The host continues to enforce the
same idle/writer/history checks; the modal adds informed user consent, not a
server-side bypass. Console compatibility retains explicit `/reset`.

Selection is a synchronous event-loop state transition: validate the registered
name and reject active inference/cleanup, an open request writer, staged bytes,
or retained history before mutation. Reset clears conversation data and keeps
the backend. Every submit captures that adapter and that conversation's history.
Each session tracks all unfinished jobs, including abandoned jobs after cancel
or timeout; a switch waits for their cleanup. The single Agent.jobs pool still
reserves capacity synchronously across every registered backend. Reset, close,
selection, and new conversations cannot release or bypass those reservations.
Cancellation and deadlines retain their previous meaning. Capabilities describe
configuration; they neither invoke models nor certify backend/mount health.

## Host policy, budgets and turn evidence

`agentfs/policy.py` holds frozen host `Policy`/`Budgets` values. Standalone startup
defaults to strict/standard; `tools.session` explicitly chooses experimental/
development. Flags are host-only: no tool, guest file, page or resource command
can reconfigure them. Backend capabilities/instructions identify the selected
mode and actual limits. Generation of text/code/recipes/ASCII art needs no tool;
external effects use only configured tools. Web-after-file is allowed in either
mode; only strict mode imposes the reverse same-turn mutation guard.

Experimental dispatch replaces that guard with a warning and a conservative
request-only post-web scope check. Recognized English save/display intent and
literal destinations come from the latest user request, never tool output.
Named file targets constrain edits/displays; a general save allows create-only
files, while named output directories allow new files/directories in that scope.
Unrequested file/window/resource effects are refused; generic resources still
enforce their own registered names and literal command policies. This is not
semantic proof against injection: ambiguous language, already authorized action
classes and the meaning of content still require model judgment. It adds no
authority outside the existing GuestFiles/mount/resource/network boundaries.

Standard budgets are 16 tool calls, 9 model replies and 1024 generated tokens;
development uses 48/24/4096. Both select 16K Ollama context and the existing
120-second default deadline. Host flags override bounded counts/context; all
tool families share one call counter and absolute deadline. Web/rio per-operation
deadlines, global job/resource limits and cleanup are unchanged. Codex's MCP call
budget is configurable; Nueve does not count native CLI internal tool/reply/token
use, which stays bounded by one-shot execution time/output and process cleanup.

`TurnReport` is allocated at submit and propagated through the worker ContextVar.
It records bounded payload-free operations, warnings, confirmed/verified results,
failures, uncertainty and unfinished batches. Existing capabilities expose a
locked snapshot under `runtime`. Experimental Ollama replies show a short host record
above assistant prose; `RenderedReply.history_text` keeps notices out of retained
assistant history. Budget/deadline errors summarize completed work and mark the
workflow unfinished. Cancellation/deadline can precede physical completion;
accepted jobs keep capacity and may update their report during cleanup. Unknown
mutations stop further mutations in the same turn rather than being retried.
Codex effects are explicitly unobserved in the per-turn report; resource effects
remain in ResourceScope's existing result/status files, while native CLI file
effects are unobserved. No mutable per-conversation collector attributes an old
cancelled CLI worker's effects to a newer invocation. The MCP helper separately
latches uncertain resource writes and refuses further mutations for that
invocation. Show acknowledgments can include
the transmitted snapshot's bytes/SHA-256, calculated only after native text
readback/exec confirmation, allowing comparison with an independent file read.

## Native rio executor

`--windows` still configures the legacy `WindowTools` on Ollama and a shared
`WindowBroker` on Agent. `tools.session` now selects `--resources-rio` instead,
reusing this executor through generic resource paths. Each conversation
has its own channel; the native client opens `/<id>/windows` ORDWR exclusively,
then forks `guest/windows.c` in the client's existing rio namespace. Inference
and its blocking response read remain in the parent. No model sees an executable,
mount target, shell argument, rio service path, or general command endpoint.
The dedicated `window_*` functions remain Qwen-only; Codex reaches the same
executor through the resource filesystem and its local MCP binding below.

The 9P file uses an exclusive open fid as executor lease. Reads snapshot one
request, supporting ordinary byte offsets; after an acknowledged operation the
executor seeks to zero to wait for the next request. A packet has a 128-byte
space-padded ASCII header `v1 TOKEN open|show WIDTH HEIGHT TEXT_BYTES` followed by
exactly that many UTF-8 bytes (at most 65536). Width/height zero select rio's
defaults. Tokens are fresh 128-bit random identifiers. The executor writes one
bounded acknowledgment at offset zero: `TOKEN ok WINDOW_ID` or
`TOKEN error DIAGNOSTIC` (at most 512 bytes). Wrong tokens, offsets, duplicate
acks and invalid IDs are rejected. All request/response framing stays within 9P.
Existing conversation qids retain their assignments; the added control file uses
a separate qid range rather than overflowing the old eight-slot layout.

The guest creates a child with a private namespace and process/note group,
attaches to its inherited `$wsys` with `new -pid CHILD_PID` and optional numeric
geometry, binds the new window files over `/dev`, and reads `/dev/winid` from that
attachment. For display it writes the validated snapshot to the **new** window's
`text` file and compares the readback against the snapshot before launching rc.
It never opens a model-supplied guest path. A close-on-exec pipe
returns the ID and proves successful exec of the fixed interactive `/bin/rc -i`;
only then does the executor acknowledge. Guest operation alarms bound creation.
Rio continues managing the resulting terminals; no window registry or custom GUI
event loop is introduced. The executor never opens mouse or keyboard devices.

`WindowTools` uses a per-job ContextVar, propagated by `asyncio.to_thread`, to
route synchronous `Backend.chat(messages)` calls to the originating conversation
without changing that contract. Tools validate schemas, read file snapshots
through GuestFiles' existing pinned/no-link access, and submit to the event loop
with `run_coroutine_threadsafe`. Reads waiting for executor work are asyncio
waits, not occupied inference worker threads. One pending operation per
conversation and four globally are enforced under the event loop. The five-second
ack deadline is capped by the remaining turn deadline. Failure releases window
capacity; original job capacity remains held until backend processing completes.
Cancellation still abandons results rather than stopping the worker. A delivered
operation may finish despite cancellation or timeout; automatic retry is unsafe.

Clunk/disconnect fails pending work; timeout invalidates the lease. Late replies
cannot acknowledge later operations, and no pending requests survive server
restart. Conversation close invalidates its channel; reset/backend selection keep
the namespace binding. New windows outlive the chat client in independent groups.
After web use strict policy blocks window tools; experimental policy warns and
permits current-user-requested effects within scope. File permissions, mount identity checks, web provenance,
global inference reservations and Codex cleanup remain unchanged.

## Namespace-native resource I/O

Regular workspace documents remain under GuestFiles' seek/write/truncate/readback
contract. Control messages and status snapshots are separate types, never routed
through that document writer. Resources are host-configured, not registered by
model declarations. Each conversation has `resources/catalog` and, for each named
resource, a write-only `ctl`, read-only `status`, and read-only `result` file.
Qwen's final reply includes host-maintained current-turn control-write results,
or a leading no-write notice. Past assistant text/status never counts as current
execution evidence, even for an identical repeated request. This evidence is
separate from the model's prose and does not promote receipt-only device writes
to confirmed effects.
`RenderedReply` remains a string under `Backend.chat(messages)` but supplies
assistant-only `history_text` so host evidence is not learned as an assistant
reply to imitate. Resource-enabled Qwen drafts with no state-changing tool
attempt get at most one bounded runtime-check round. This consumes the existing
model-reply/deadline budget, never retries an attempted mutation, and does not
guarantee model cooperation. An uncorrected draft retains a host no-write notice.
These are real nodes in the existing 9P server, with stable separate qids, access
modes, offset validation and message bounds. No guest client/protocol opcode was
changed. Streaming and binary interfaces are explicitly unsupported.

`resource_list/read/write` are model-neutral filesystem operations implemented
by ResourceClient. Both Ollama's function dispatch and Codex's STDIO binding use
that exact client, not independent implementations. A control call opens OWRITE,
sends one Twrite, then reads its separate operation result on a private connection.
The server snapshots each connection's most recent result, preventing a different
writer from replacing the confirmation between write and read. Failed writes
replace any previous successful per-connection result. External clients sharing
a connection must serialize write/result pairs. Status observes current service
state and the latest operation; it is not a streaming subscription.

The rio resource is a checked wctl-style adapter with a closed grammar: `new`,
optional bounded `-dx/-dy`, and a fixed `cat PATH` display form. No `-id`, arbitrary
programs, operators, resizing or deletion are allowed. Its implementation reuses
WindowTools and the existing native executor's new-attach, text readback and
rc-exec confirmation. It is intentionally not unrestricted raw wctl passthrough.
The `cat` spelling denotes verified snapshot display followed by interactive rc,
not an instruction for the guest to execute model-supplied arguments.

Other native services can be declared through a bounded host JSON manifest:
explicit loopback 9P source, subtree, control/status nodes, literal allowed command
messages and byte limits. No changes to model orchestration are needed. The
manifest must be outside the model-writable workspace. Native source nodes are
pinned as unopened 9P fids; operations clone those identities rather than re-walk
pathnames after replacement. Control opens OWRITE and sends exactly one Twrite
at offset zero, bounded by both msize/iounit and configuration. Short writes are
not retried. Status opens separately and reads once, ignoring stat length and
avoiding a potentially blocking EOF loop. Connection loss is latched; there is
no automatic reconnection or ordinary Debian pathname fallback. The document
FUSE bridge is unchanged.

The pre-implementation guest experiment bound rio wctl, winid and wsys under a
temporary exported directory. Direct 9P reads and window creation worked. The
ordinary FUSE bridge accepted a small control write but returned empty ID/status
data because the native files report zero length. Raw wctl also accepts broader
commands than the intended model authority and its local status does not prove
which new shell started. Those findings justify the checked rio adapter and
dedicated native control/status transport. Exact evidence is in LESSONS.md.

Results distinguish `receipt_only` (bytes accepted, effect not confirmed) from
`guest_effect` (`confirmed: true` after native executor proof). Device-returned
text cannot declare permissions or promote its own confirmation. Per-conversation
resource records are distinct from model history and survive chat reset; external
effects are not undone. Close disables access. No requests persist or replay
across server restart. Four operations globally and one per resource/conversation
are allowed; busy writes fail rather than queue. Caller flush/disconnection
abandons its reply while accepted work retains capacity through completion.
Backend cleanup drains accepted resource work before releasing its job slot.
After web retrieval strict policy refuses generic writes; experimental policy
permits user-requested writes with a warning. Reads/discovery remain available.
Existing cancellation, pinned workspace and source-provenance
boundaries are preserved.

Codex receives only an invocation-local, host-owned MCP configuration, using
isolated Python and an absolute trusted script. MCP/plugin tables are cleared
before adding the three resource tools, so guest project declarations cannot
change their executable/environment. No persistent user config is written.
The proxy uses newline-delimited STDIO JSON-RPC, the host-configured call budget and the turn
deadline, then the same 9P paths. Existing CLI sandbox, one-shot message history,
bounded stdout/stderr and descendant cleanup remain intact. No new network
protocol/listener or model provider is introduced. Real Codex inference is a
separate validation question from the fake-CLI end-to-end tests.

## Optional Qwen web evidence

The host opts in using `--web-search brave` (search plus fetch, private API key
required) or `--web-fetch` (fetch only, no credentials). Only Ollama receives the
web schemas. Capabilities/instructions report actual configured availability,
provider name and bounds; keys never enter model messages, results, logs or
metadata. Brave's endpoint is fixed, authenticated by an HTTPS header, with no
provider redirects. The new token is stripped from child environments; the web
worker receives it only over its private stdin. Codex's existing native web
search setting remains disabled and its invocation/process cleanup is preserved.

The Ollama loop dispatches web/guest/resource tools under one deadline and the
host-configured call/reply budget. Results are structured tool data, tagged as
snippets or fetched pages, not promoted to system messages. Strict policy refuses
mutations after a web call; experimental policy permits the user's requested
save/display workflow with a warning and request-derived scope checks. Guest
reads and file-only turns retain their tools. Pinned mount identity, descriptor-relative
access and Codex's private mount view are unchanged. No page can configure a
backend or expand permissions.

Transport validates HTTP/HTTPS URLs and public addresses, rejects credentials
and private/local/reserved/tunnel destinations, connects to a validated numeric
sockaddr, and uses the original hostname for Host/SNI/certificate verification.
It uses no cookies, proxy environment or second connection-time DNS lookup.
Redirects repeat the policy. A worker hard deadline contains blocking resolver
and HTTP-header behavior; body bytes, gzip expansion, extracted text, results,
redirects and output are separately bounded. Workers do not spawn commands or
browser processes. Timeout cleanup occurs inside the existing backend job slot,
so cancellation/reset/backend changes cannot bypass global capacity accounting.

Only static HTML/plain text and identity/gzip bodies are supported. Extraction
strips scripts/styles and common hidden/navigation elements without execution;
scoped implied end tags prevent omitted closures from retaining hidden state
or counting flat sibling lists as deep nesting. Truncation is explicit.
Web-enabled model calls request a bounded 16K context to
accommodate evidence, while ordinary Ollama options stay unchanged. Repeated
pages/history may still exceed model context and report an error.

Only successful tool-returned URLs count as retrieval sources. A host-generated
record labels mentioned fetched pages, search snippets, failed fetch attempts and
other (unverified) links. Conservative URL identities ignore fragments and
equivalent encodings but preserve queries and reserved escapes; matching never
uses URL prefixes. Extra links do not discard the answer. If no successful source
is cited, a leading warning marks the answer unverified by this turn's retrieval;
uncited tool results are not presented as support. Records have 16-link limits
per category, with explicit omissions. This is provenance tracking,
not semantic fact checking or complete prompt-injection resistance. No document
cache, dedicated 9front documentation retriever, web UI, new guest protocol,
streaming, or packaging layer is added.


## Startup settings, shared plumbing and optional task deadlines

`gerardsettings` runs a native libdraw/libevent dialog in its own child namespace
and note group before workspace creation. It reads trusted `network`, `audio`,
`plumbing`, `vision`, `backend` and capability files. Only complete startup
records permit checkboxes. Visual input is host-configured separately from guest
device permissions; its initial selection is off and fixed in the conversation.
Qwen's image tool is available only when the selected Ollama model reports vision
and the human enabled it. Codex's CLI `view_image` feature is enabled/disabled on
each invocation according to that selection; model support remains unverified.
Reset/backend switches preserve it. It must not read `workspace-config` while startup choices are being
edited: that file is a frozen launch snapshot, and reading it commits the
current choices. The startup dialog therefore uses the known default emoji
asset path; established views may resolve the selected workspace path. The
bundled emoji renderer draws 🌐, 🔊, 🔗 and 👁 beside the textual network, audio,
plumbing and visual-input labels; the icons are presentation only. Apply writes
exact on/off values before the existing configuration freeze. Cancel closes the unstarted
conversation. Unknown writes are not retried.
`/settings` opens a read-only current-workspace view. The dialog does not grant
model tools access to startup policy or hot-enable frozen permissions. Backend and
host deadline information are displayed; existing backend commands still apply.

The new per-conversation `plumbing` node follows the existing network/audio
selection guards, snapshot behavior and separate QID range. Host optional/disabled
policy is authoritative. On selection, native setup projects only the already
mounted `/mnt/plumb` service through an owned srvfs provider and fails if send is
missing. The private root has no such mount when off. Provider capacity is now 32
(maximum 25 with configured services, libraries, both networks and plumbing).
Cleanup removes only this workspace's provider, never the shared plumber. Port
reads and command-message writes remain native 9P, never document-FUSE editing.
This explicitly shares the launcher's routing/rules namespace; it is not a new
plumber in the inner rio, and may address outer clients or launch there.

The per-conversation `vision` node uses the same exact one-write `on`/`off`
framing. Host `--vision-policy optional|disabled` decides whether startup may
enable it; the choice is separate from workspace `workspace-config` and survives
reset/backend selection. `/vision` reads its status. Conversation-scoped context
gates Qwen's image tool and Codex's CLI `view_image` feature without changing
shared backend instances. Instructions and capability metadata show the selected
state; Qwen support comes from Ollama metadata, while Codex model support remains
unverified. Images stay bounded and turn-local.

`--timeout 0` disables the overall task deadline. Protocol wait_for uses None,
Codex polls its process with finite select waits but no overall expiry, and
Ollama uses no shared turn stopwatch while keeping a finite per-I/O model wait.
Codex's MCP adapter receives an explicit zero sentinel, converts it internally
and retains finite per-call I/O and call/output budgets. Public capabilities emit
null/false, never JSON Infinity. Finite positive deadlines preserve the original
termination/reaping behavior. Negative/NaN/infinite configuration is rejected.
The standalone default remains 120; the development launcher forwards 0 by default.
Gerard removes the 150-second response alarm while retaining setup/cleanup alarms.
Cancellation, mount-loss handling and capacity reservations are unchanged: an
abandoned no-deadline Codex invocation can retain its slot until actual exit or
service shutdown. Guest job limits are separate and remain finite/configurable.


## Native webfs with guest networking

Network-on bounded setup creates `/mnt/web` in the cropped root. After selecting
that root, binding native TLS, masking drivers, setting the clean environment and
entering the configured cwd, `bounded()` launches `/bin/webfs -m /mnt/web`. The
launcher shares the selected namespace (no RFNAMEG) so the mount reaches its
caller; the native serving process uses lib9p's private namespace. An open/read
of clone confirms readiness before the user command or interactive shell runs.
Startup wait is3 seconds, the clone probe1 second. Failure aborts that launch;
there is no retry of an uncertain startup.

This is a new native service per selected launch namespace, not a proxy to an
outer webfs or a daemon started with the full outer namespace. It inherits only
the configured network, filesystem/device projections and clean environment;
outer factotum/webcookies mounts and authentication state are not added. Extra
fds and standard capture pipes are dropped before server exec to avoid keeping
job output collectors open. Programs inherit the mount normally; subsequent
execution namespaces get new instances. Native webfs closes its server group
when its last client namespace/descriptor goes away. Detached native apps can
retain their own mounts; existing process-accounting limitations still apply.
Full mode inherits unchanged; off does not auto-mount webfs. The Debian web-tool
public-destination restrictions do not apply to this explicitly enabled guest
network service, and its browser results are not host retrieval-source records.

## Vision and host artifact boundary

Startup queries Ollama model capabilities. An optional, host-controlled
conversation setting gates the image path: Qwen receives `guest_read_image` only
when both model metadata and the setting allow it; Codex receives the per-run
`--enable/--disable view_image` feature choice. The Ollama tool loop attaches a
validated pinned PNG as an image on its tool result, keeping base64 out of
JSON diagnostics/runtime records. New images replace older attachments; parent
conversation history remains text-only. Codex uses its existing native image
viewer on the same guest mapping when enabled; model support is not verified by
Nueve. Screenshot text is untrusted observation. The option defaults off and is
preserved by reset/backend selection.

HostWorkspace is another configured resource, not a second execution protocol.
The registry owns it across backends/conversations; jobs carry owner IDs, global
capacity, bounded output/deadlines and explicit terminal states. Qwen convenience
bindings normalize into the same resource_write without rewriting the model's
original tool-call arguments in history. JSON message objects serialize to one
bounded Twrite; literal native control strings retain their old semantics.

Bubblewrap unshares namespaces, drops capabilities/environment/extra fds, pins
workspace and guest root descriptors, exposes /workspace read-write and /guest
read-only, and masks project metadata. The root and system programs are read-only.
/tmp is a fresh mount for each job. This is a separate editable project copy;
models cannot edit the live server by this interface. Linux job teardown precedes
capacity release. No host network or credentials are supplied.

Binary publication uses pinned regular-file access, exclusive creation by default,
8 MiB bounds and hash/readback verification. The regular-file bridge now accepts
8 MiB; UTF-8 editing remains 64 KiB, control resources still bypass the document
bridge. Verified bytes are distinct from semantic document verification. Host job
status/capabilities name Debian explicitly; guest rc remains a separate resource.

## Optional installed guest sources

The startup `sources` 9P node follows the existing exact on/off write framing and
workspace freeze rules. `WorkspaceConfig.sources_policy` is host-selected;
`WorkspaceChannel` retains its per-conversation selection through reset/backend
switches and emits `sources on` in the trusted launch snapshot. The native
executor passes that selection to `workspace-setup.rc`, which checks `/sys/src`
and exports it with `srvfs -R` at `/sys/src` in the cropped namespace. Its provider
is tracked with the existing workspace cleanup list. The off namespace contains
only an empty mountpoint. Full mode inherits its namespace. Shared resource
catalogs/instructions report sources independently of manuals and model vision.

Model reporting uses the read-only conversation `model` node. Codex capabilities
report an explicitly configured model or the model parsed from the bounded CLI
startup header between its diagnostic separators. This diagnostic is separate
from final assistant output. The shared backend's resolved default is descriptive
metadata; conversation history is unchanged. Gerard refreshes the display after
completed operations and backend changes. Unknown defaults remain labeled pending.

For bounded network-on launches, webfs starts before the per-window rio
attachment. Its daemon must not inherit `/mnt/wsys` or `/dev` bound to a command's
window: those namespace references keep the window alive after the command
exits. Only after webfs has mounted and passed its clone probe does `bounded()`
attach the selected window and bind its devices. Full mode remains inherited.
This uses native last-reference window lifetime rather than forcing window
deletion on a PID's exit, which could delete windows still used by children.
