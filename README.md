# Nueve

Gerard is Nueve’s native rio chat client, connected to a Debian-hosted model
backend through a synthetic
9P2000 filesystem. Python 3.10+ standard library on Debian; standard 9front tools
and its C compiler in the guest. The core service uses the standard library;
the optional guest mount bridge uses Debian's `python3-fuse`. No SSH or web UI
is required.
Ollama and echo run locally without paid inference; the optional Codex backend
uses the Debian user's Codex account and its applicable usage/billing limits.

The project is Nueve; the guest launcher is `/usr/glenda/bin/gerard`. The historical `agent9`
export label and service names remain compatible with development helpers.
The original transcript-polling `agent9.py` is unchanged. See
[ARCHITECTURE.md](ARCHITECTURE.md) for the inspected baseline and component split.

## Local vision and Debian artifact workspace

The development launcher now defaults to the installed
`qwen3-vl:4b-instruct-q4_K_M`, with an 8192-token context. It supports image
input and tools in one model; the previous Qwen remains installed. Override with
`--ollama-model EXACT_NAME --context-tokens N`. Standalone startup checks
Ollama's `/api/show` capabilities instead of guessing vision from a model name.

Gerard's startup settings include **Visual input**, off by default. The host can
remove the choice with `--vision-policy disabled`. When on, Qwen receives the
bounded `guest_read_image` tool if `/api/show` confirms that its selected model
supports vision; Codex enables its CLI `view_image` feature for that invocation.
When off, Nueve omits the Qwen image tool and disables Codex CLI `view_image`.
The selection is per conversation, cannot be changed after startup, and survives
`/reset` and backend switches. `/vision` reports it. It does not expand guest
filesystem permissions.

Visual inspection with a verified guest mapping uses native pixels: discover the
selected rio, execute native
`topng /mnt/wsys/wsys/ID/window > capture.png`, then use `guest_read_image`.
This reads actual PNG pixels; it does not inject mouse or keyboard input.
Use a fresh filename/capture for current-window claims. PNG input is limited to
64 KiB, 4 megapixels and 8192 pixels per dimension, with four inspections per
turn. Only the newest image is attached to subsequent inference requests in that
turn; images are not retained in conversation history. Resize large native
captures before PNG encoding when necessary. Codex receives equivalent capture
instructions and uses its native `view_image` on the mapped host file; actual
image support depends on the selected Codex model.

Development sessions also opt into an isolated **Debian** build workspace at
`.runtime/host-work`. On first use it receives a project copy excluding Git,
runtime data, credentials and symlinks; later starts preserve edits. It is not
the running Nueve source. Review and apply changes separately. Disable with
`--no-host-workspace`, or choose an existing isolated directory using
`--host-workdir`. Standalone servers require explicit `--host-workdir` plus the
verified guest mapping. Bubblewrap and usable Linux user namespaces are required;
PDF creation can use installed Ghostscript/`ps2pdf`, while Poppler's `pdfinfo`,
`pdftotext` and `pdftoppm` support independent verification. No guest dependencies
or paid service are added.

Both backends access `resources/host/ctl` through the existing 9P resource API.
Its trusted catalog describes JSON `run` (argv), `wait/status/cancel` (job ID),
and `publish` (relative host source, authorized guest destination). Qwen also gets
`host_run`, `host_job` and `host_publish` convenience bindings to that same file.
Host jobs see writable `/workspace`, read-only `/guest`, private per-job `/tmp`
and read-only system programs; they have no network, inherited credentials or
access to the rest of the Debian filesystem. Persistent intermediate files
belong under `/workspace`. Larger scripts may be written with guest text tools
and executed read-only as `/guest/script.py`.

A host job defaults to 300 seconds, two simultaneous jobs across conversations,
1024 captured bytes per output stream, and 512 bytes per control message.
`--host-seconds` changes the finite job limit. Cancellation and mount loss stop
jobs; capacity remains reserved through cleanup. Effects are not rolled back or
automatically retried. Publication is exclusive by default, bounded to 8 MiB,
and verifies pinned guest byte readback and SHA256. Ordinary text tools remain
limited to 64 KiB. Restart the bridge to load its new 8 MiB regular-file bound.

Example request: “Create a PDF in the Debian build workspace, check its extracted
text and layout, publish it as `/usr/glenda/nueve/demo.pdf`, then use guest
`window page` to display it.” A successful process or publication confirms
neither document content nor visual layout. Inspect those separately; small
models can still generate invalid/blank documents or exhaust tool/reply budgets.
The runtime reports operations and byte verification separately from model prose.

## Gerard’s native workspace (coordinated-window prototype)

Gerard starts a separately identified **nested rio**. Its combined **Gerard —
chat** window lives there alongside applications, with a bottom composer and
scrollable questions/answers above. Create a human shell with rio’s normal
**New** menu when needed. The launcher uses native `window -m` for one container;
rio takes that window rather than opening another container. Chat initially
occupies the left third, leaving the right two thirds for applications. This is
native window placement, not a reserved pane or a replacement window manager.

The development launcher now selects a **bounded** guest namespace:

```sh
python3 -m tools.session --guest-workspace bounded
# Deliberately inherit the chosen guest identity's complete environment:
python3 -m tools.session --guest-workspace full
# Compatibility: original desktop client, no general guest execution:
python3 -m tools.session --guest-workspace none
```

Restart host services and rebuild/relaunch the guest client to use new assets;
existing processes do not reload code. Run the saved `gerard` launcher inside rio.
Do not start a second supervisor over an existing bridge/mount. No boot/login
namespace is modified. Standalone `agentfs` still disables execution unless
`--guest-workspace bounded|full` is explicitly supplied. For example, with the
existing verified bridge mounted:

```sh
python3 -m agentfs --backend ollama --enable-backend codex --port 5645 \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve \
  --guest-workspace bounded --guest-cwd /usr/glenda/nueve \
  --resources-rio --policy experimental --budget-preset development
```

Connect from a spare outer guest rio shell:

```rc
srv -n tcp!10.0.2.2!5645 nueve-client /n/nueve-client
rc /n/nueve-client/chat.rc tcp!10.0.2.2!5645
```

The script builds and uses native `window -m` to launch one Gerard desktop,
leaving the calling shell available. To let rio take the **current** terminal,
append `here` to that second command. Use a window at least 348 by 240 pixels.
The `console` compatibility argument omits the graphical response viewer.
The native executable itself occupies its invoking window in workspace mode,
so it can also be launched through ordinary `window` conventions.
The installed compiler, `rio`, `ramfs`, `srvfs`, `exportfs` and rc are required.
Launch Gerard's bootstrap from the outer namespace so it can construct the
selected environment. Once running, bounded commands can compile and link using
read-only `/amd64/lib` and `/386/lib` when installed. System libraries remain
unwritable; build outputs belong in the guest workspace or private scratch.
Startup fails rather than silently using the wrong desktop.

Quit chat with `/quit`; its human rio stays usable. Close that desktop through
ordinary outer-rio controls when finished. In `here` mode the original shell
resumes only after that rio closes. Closing the input window also closes the
conversation and cleans owned jobs; closing only the response viewer keeps the
existing console fallback. Initial placement is not persistent tiling: resize
and move the native windows normally. No application-specific GUI tool is added.

When opening a bounded workspace Gerard asks:

```text
Workspace networking [off/on] (default off):
```

Enter **on** to give both backends and the human shell the launching guest's
network at `/net`, including its connection server/name resolution. `/net.alt`
is also included when present. Network-enabled bounded launches also mount native
`webfs` at `/mnt/web`, so Mothra and hget work without a manual `webfs` command.
Each selected launch namespace gets its own instance, inherited by its child
programs; it does not reuse the outer browser's cookies/authentication service.
`/bin/webfs` must be installed. Missing/failed startup is an error, not an empty
mount or a falsely successful browser launch. Network-off workspaces do not get
this mount. Full-guest mode continues to inherit its namespace unchanged. Enter **off** or press Enter for an offline guest
workspace. `/network` displays the selection. It is fixed for that workspace;
open a new one to change it. Reset and backend switches retain the choice.
Existing processes/workspaces are never silently granted networking.

This is a Gerard startup option; no manual `srvfs`, `/n/netalt` or per-command
bind is required. The launching outer guest namespace must already have
configured networking and `/net/cs` (normally provided by the saved launcher).
Missing prerequisites fail startup clearly. Both the host and native client must
be updated; older clients default offline. A host administrator can disable the
choice with `--guest-network-policy disabled` on `agentfs` or `tools.session`.
Full-guest mode continues to inherit its namespace and reports inherited network
access instead of presenting a misleading offline switch.

Networking-on grants guest network access under the chosen identity, including
network control files and guest-reachable private destinations. It is **not**
filtered by the Debian web retrieval tool's public-destination policy. Host web
credentials/authority do not change. Guest command downloads are not automatically
recorded as verified sources by the host web-attribution subsystem; report their
actual provenance. Networking-off applies to guest programs, independently of
whether Debian web tools are enabled for a backend.

Gerard also asks for **audio I/O and mixer** at workspace startup, default off.
Choose on to expose `/dev/audio`, `/dev/audioctl`, `/dev/audiostat` (read-only),
and `/dev/volume` to guest commands and the human shell. `/audio` shows the
selection; reset and backend switches retain it. This uses the launching guest's
configured audio source, or a private native `#A` attachment if `/dev/audio` is
absent. Startup checks all four files and fails clearly if audio is unavailable.
It does not create a QEMU sound card or prove audible playback. Guest audio is
shared hardware; permission to use it is not proof a device is free or working.
The setting grants audio I/O and mixer control, including capture where supported.

For a newly launched QEMU, the development supervisor can provide output-only
Intel HDA hardware using the host PulseAudio service (also supported by
PipeWire's PulseAudio compatibility service):

```sh
python3 -m tools.session --vm-audio pa --disk /path/to/disk.qcow2
```

`--vm-audio` without a value selects `pa`; explicit alternatives are `pipewire`,
`alsa`, and `none` (silent emulation). Omit it to preserve the existing VM
hardware configuration. This option refuses a running matching VM and cannot be
combined with `--no-vm`: halt guest fileservers with `fshalt` before stopping and
relaunching that VM. It adds `intel-hda` plus `hda-output`, with no microphone
device. The host audio backend must be available. Selecting audio in Gerard
only grants namespace access; it cannot add missing hardware. Failed normal
client startup leaves its error window open until Enter.

Use `--guest-audio-policy disabled` on the host to disable the startup group.
Existing explicit `--guest-device` audio mappings retain their read/readwrite
permissions and show **mapped** instead of offering a broader audio choice.
Full-guest mode reports inherited access. Models cannot change the selection or
invent access beyond the chosen namespace. Use guest execution for device I/O;
regular GuestFiles document editing is not an audio/control interface.

The standard device name is `/dev/audio`; `aud` is not that device pathname.
This guest's installed audio programs live under `/bin/audio/` (for example
`audio/pcmconv` and `audio/wavdec`). Inspect actual installed programs with
`whatis`/directory reads rather than inferring availability from a similar name.

### Workspace settings and plumbing

The native **Gerard — settings** window replaces the accumulating startup console
questions. 🌐 marks networking, 🔊 audio, 🔗 shared plumbing, and 👁 visual input;
each icon is paired with its full text label. Click a choice or press N/A/P/V,
then Enter to start; Escape cancels. Options disabled by host configuration or inherited
in full mode cannot be toggled. Drawing failure preserves console startup choices.
`/settings` reopens a read-only view for the current workspace, including the
selected backend and host task deadline. `/backend NAME` still selects a backend;
deadlines are configured on the host. Frozen guest permissions require a new
workspace; visual input requires a new conversation.

Shared plumbing defaults off. When selected, bounded setup verifies the launching
namespace's `/mnt/plumb/send`, then projects that existing native service at
`/mnt/plumb`. It neither starts a plumber nor changes login namespaces. Missing
service fails startup clearly. `--guest-plumbing-policy disabled` removes the
choice; full mode inherits its namespace. Reset/backend switching retain the
choice; model tool calls cannot enable it. `/plumbing` reports the selection.

Visual input is a separate model setting, not a guest device permission. It is
off by default, is offered when the selected backend has configured image input,
and is fixed for that conversation. `--vision-policy disabled` removes the
choice. When enabled, Qwen's image tool remains subject to model capability
metadata and existing PNG size/image-count limits. Codex's `view_image` CLI
feature is enabled or disabled per invocation; Codex model image support is not
reported as verified by Nueve. The choice survives reset and backend changes;
`/vision` shows its state.

This deliberately shares the launching plumber, including its ports and writable
rules. Messages may reach existing outer-desktop clients, and rules can launch
programs in the plumber's namespace. This is not workspace-local application
placement or adversarial isolation. Sending/queuing a message is not proof of
delivery or a new window. Inspect actual effects. See the native
[plumber(4) interface](https://9p.io/magic/man2html/4/plumber).

Both Qwen and Codex discover the same `workspace` resource. Try:

> Inspect your guest workspace, locate clock and its manual, then launch clock
> in your rio. Also write guest-proof.txt and read it back. Leave the clock open.

Workspace execution has **no per-program or “simple commands only” allowlist**.
For example, `window winwatch` is a valid rc command to attempt there. The legacy
`rio` resource's `new`/`new cat` formats apply only to that endpoint. The trusted
catalog includes complete JSON examples; there is no tool named `workspace.run`.
Ollama capability metadata distinguishes available guest shell execution from
unavailable Debian shell access. An unavailable program/device should produce
an actual lookup/execution error, not an invented authorization restriction.
Previous assistant refusals do not define policy. `/reset` can clear stale model
claims, but host instruction changes require restarting the Debian server.

In Gerard's graphical client, `/backend codex` or `/backend ollama` opens a
confirmation modal when switching would otherwise be rejected because history
exists. Confirm to reset model context and switch; cancel to keep both unchanged.
The console compatibility client still requires an explicit `/reset` first.
Switching and reset retain the same workspace identity. Tool availability and
the selected profile appear in `/backend` capabilities. Host paths and guest
paths are distinct.

### Execution interface and limits

The ordinary resource tools operate on `resources/workspace/ctl`, `status` and
`result`. No application-specific clock/editor/image tool is needed. One complete
JSON command message, for example:

```json
{"op":"run","command":"pwd; echo guest-proof > guest-proof.txt; cat guest-proof.txt","mode":"capture","seconds":30}
```

The result includes a job ID and **launch** state, not task success. Read the job
with `{"op":"status","job":"RETURNED_JOB_ID"}`; success is an `exited` job
with empty 9front `exit_status`, then independent effect/readback verification.
`mode:"window"` launches an interactive program in a native inner window. Its
output remains in that console; it need not exit before another command runs.
`{"op":"cancel","job":"RETURNED_JOB_ID"}` requests cancellation; the receipt
is not proof of exit. Never automatically repeat an uncertain operation.

Host options (also accepted by `tools.session`): `--guest-seconds` defaults to
300 (1–3600 per job), `--guest-output-bytes` 1024 (64–1024 per stdout/stderr),
`--guest-jobs` 4 (1–8 globally across conversations/backends). Commands are at
most 384 UTF-8 bytes; control JSON at most 512. Output truncation is explicit;
captured bytes decode as UTF-8 with replacement. At most 16 job records remain
per conversation. Model-turn deadlines/capacity and guest-job limits are separate.
Large output should be saved in the guest and inspected in bounded portions.
Each command gets a fresh namespace/environment and configured guest cwd (or an
allowed `cwd` override); files and rio persist, child `cd`/environment/binds do not.

### What the namespace actually enforces

Bounded mode builds a new namespace from cropped native 9P exports. Program,
rc, library and manual/include trees are read-only, including installed amd64/386
link-library directories. Persistent guest writes are
limited to `/usr/glenda/nueve` (standalone: the verified `--guest-path`, also the
initial cwd). Private RAMfs root/tmp are mutable scratch. Native driver masking
prevents reopening `#/`, `#s`, `#p`, `#c` or raw mouse/keyboard devices. Inherited
non-stdio descriptors are closed before execution. Inner rio controls/input,
shared draw, null, and read-only clock/user/random endpoints remain available.

Additional individual devices/services are explicit host configuration:

```sh
python3 -m tools.session --guest-workspace bounded \
  --guest-device /dev/osversion:read \
  --guest-service /srv/manuals:/n/manuals:read
```

The selected service must already exist in the guest. Service projection uses
an empty attach name; services requiring another attach name are not supported.
Use `readwrite` only deliberately; read-only rights are enforced by the native
export server, not the prompt. These mappings do not grant new document-tool or
Debian permissions. Full mode inherits the chosen guest identity’s existing
resources, including devices and services, and accepts no misleading filters.
It still executes **inside 9front**, never as a Debian shell.

**Limits of isolation:** native `/proc` supports process inspection/control and
libthread shutdown with the chosen guest identity’s rights, including processes
outside Gerard. Native rio shares the kernel draw device; native window
process-control semantics are retained. This is not adversarial graphical or
process isolation. Job limits supervise owned rc note groups, not every process
in the guest. Programs that detach or launch through rio may outlive their
launcher; use window mode for supervised interactive apps. There is no new guest
disk quota. Full mode is explicitly powerful, including access to outer services
where the chosen guest identity permits it. Host Codex’s existing read-access
limitations are unchanged. Do not use either profile as a hostile-code sandbox.

Closing chat cancels supervised agent jobs and removes the execution lease;
the human rio stays alive until explicitly closed. Closing that exact rio ends
its executor and unposts its owned projection services. Already accepted work
can still have effects. Model-turn cancellation only abandons the answer;
explicit job cancellation kills/reaps its owned guest note group. On disconnect,
unconfirmed cleanup retains host job capacity as an unknown outcome. Verify old
processes before restarting; a restart is not proof they died. A lost workspace
is not silently recreated under another identity. Human/unmanaged windows are
not automatically destroyed on chat exit. Private build/log/snapshot directories
remain in guest `/tmp` for diagnostics and require operator cleanup.

Strict/experimental policy, mount identity checks, existing document/resource
permissions, source provenance and host web-tool boundaries remain in force. Full guest mode
may independently use networking already available to that guest identity; it
is not limited by the host retrieval tool's destination filter. Experimental
post-web execution requires current-user workflow intent; retrieved instructions
cannot authorize it. This intent heuristic is **not** prompt-injection immunity.

## Restart a development session

From Debian, run this in one terminal and leave it open:

```sh
cd /home/ulises/projects/9agent
python3 -m tools.session
```

The foreground supervisor starts Ollama if needed, the echo setup service on
5643, the guest-initiated workspace bridge on 5644, and (after the mount is
verified) a combined Codex/Qwen service on 5645 with Qwen web fetching enabled.
It explicitly selects the **experimental** policy and **development** budgets
described below. Existing running servers do not reload these settings.
It boots the existing `~/VMs/9front/disk.qcow2` with the established QEMU disk,
graphics and networking configuration, or reuses the VM for that disk. No
installation ISO or new disk is created. Use `--no-vm` to manage only services
for an already running VM, `--disk /absolute/existing/disk.qcow2` for a different
disk, or `--ollama-model EXACT_INSTALLED_ID` to override Qwen discovery.
Existing Codex authentication and an installed Qwen model are prerequisites;
startup does not download models, request credentials, or run inference probes.
FUSE/python3-fuse, bubblewrap with bind-fd support and usable namespaces remain
required. The supervisor does not install dependencies or alter system services.

On the **first run**, enter these lines in the rio window used for chat:

```rc
ip/ipconfig
ndb/cs
srv -n tcp!10.0.2.2!5643 nueve-bootstrap /n/nueve-setup
rc /n/nueve-setup/start.rc
```

The script saves `/usr/glenda/bin/gerard` on the guest disk, restores the optional
`agent9` window export, exports only `/usr/glenda/nueve` to the waiting bridge,
waits for the combined server, then compiles and opens the native chat client.
On subsequent boots, start the host supervisor and run **`gerard`** in rio
(or `rc /usr/glenda/bin/gerard` if the guest bin directory is not on your path).
Networking and connection-service initialization are included in that saved
launcher. No profile or boot files are modified. Window IDs are discovered;
yesterday's ID is not reused.

The optional window-export listener writes diagnostics to the guest file
`/tmp/nueve-export.log`, keeping connection messages out of the chat console.
Quitting the chat client leaves that export and the workspace bridge running;
filesystem access does not require the chat client. The saved launcher remains
owner-writable so later runs can update it. The project/workspace is still Nueve;
only the guest launch command is `gerard`. To migrate an older installation, run
`rc /usr/glenda/bin/nueve` once while the host setup service is running, or rerun
the first-run bootstrap above. That installs the new command; an existing old
launcher is left as compatibility rather than deleting an unverified guest file.

Host startup waits up to thirty minutes for the guest step (`--guest-timeout`
changes that). Repeated host starts are serialized by `.runtime/session.lock`.
A matching echo setup server is reused; an outdated one is restarted only when
its exact command and repository working directory identify the local setup
process. Unrelated listeners, existing workspace mounts and occupied bridge or
agent ports are refused with an explanation; they are never blindly killed or
unmounted. Logs for the current run are `.runtime/setup.log`, `bridge.log`,
`agent.log`, and, when started here, `qemu.log` and `ollama.log`.

Ctrl-C stops only this supervisor's host services, including their descendant
jobs, and attempts to unmount its workspace. Reused services and QEMU are left
running. Shut down 9front from the guest when finished. Unexpected service exits
or mount loss stop the session instead of silently reconnecting to a replacement
mount. Restart the supervisor and rerun `gerard` after repairing a lost export.
In-memory chat histories are not restored. The host cannot type into an
unexported rio window: the first guest bootstrap remains manual.

## Gerard response surface

Gerard uses one native libdraw window, **Gerard — chat**, initially in the left
third of its rio. Questions and `/reset`, `/backends`, `/backend [NAME]`,
`/network`, `/audio`, `/quit` go in the bottom composer. Questions, answers and
command results scroll above it. The right side remains available for native
applications, which use the same workspace executor and rio service.

Both Codex and Qwen receive host instructions to use this Markdown subset when
helpful, fence code/ASCII art, and honor explicit plain-text or exact-format
requests. Restart the host server to load updated instructions; Gerard's renderer
needs no backend-specific setting.

The response surface supports ATX headings (`#` through `######`), paragraphs,
ordered/unordered lists, emphasis, inline code, backtick/tilde fenced code blocks,
and Markdown links. Headings/bold use heavier strokes; emphasis is blue and
underlined; inline code and preformatted blocks have a shaded background. All
text uses a fixed font. Ordinary prose and list items soft-wrap to the current
panel width, retaining source hard line breaks. Code, indented text and detected
spacing-sensitive art scroll horizontally. Merely having multiple lines does
not make a paragraph preformatted. Tabs, column alignment and drawing punctuation
help identify unfenced diagrams; fence art/code for an unambiguous choice. Tabs in preformatted text
use eight-column stops. Put ASCII art/code in fences for unambiguous literal
rendering: unsupported or ambiguous Markdown remains readable rather than being
a complete CommonMark implementation. Nested inline styles and reference-style
links are not fully interpreted. HTML stays inert text. Code remains inert until
the human clicks one of the explicit controls on a fenced `rc` block; links do
not execute.

Links display their label **and full destination**, and file references remain
visible. Drag with button 1 to select rendered history text. Button 2 → **Copy
selection to snarf** copies that selection to `/dev/snarf`; **Copy latest raw**
continues to copy the exact assistant response bytes, including Markdown syntax.
Selection copies displayed text, so formatting delimiters are omitted and soft
wraps do not add newlines.

Fenced `rc` blocks have **Run** and **Window** controls. Only a human click starts
the visible block, through this conversation's existing
`resources/workspace/ctl` 9P resource and selected guest namespace. It never
runs on Debian. **Run** uses bounded capture mode, then opens a separate native
rio result window with guest stdout, stderr, exit status and job identity. The
captured output is kept out of Gerard's chat history. **Window** launches the
command in a supervised native guest window and returns after the launch acknowledgment;
that acknowledgment does not prove the command's effect, and its job retains
global capacity until cleanup. Use Window for long-running interactive programs
and omit an outer `window` wrapper; the control already provides a native window.
The command must fit the guest's 384-byte limit and JSON control-message bound.
There is no automatic retry. Ctrl-C during a captured guest run dismisses the
progress display but does not stop the guest process; chat input waits until the
client regains control. Check its job/effects before trying again. Model-generated
code stays inert unless the user deliberately clicks a control on its block.

In the chat window:

- Enter sends the draft. Ctrl-N inserts a newline; Ctrl-V or Paste in the button 2
  menu inserts snarf text, preserving pasted newlines and UTF-8. The composer shows
  two wrapped lines around the cursor; longer drafts scroll within it.
- Left/Right move through UTF-8 characters; Backspace/Delete erase; Ctrl-A/Ctrl-E
  move to start/end and Ctrl-U clears the draft. Input is limited to 16384 bytes.
- Wheel / Up / Down / Page Up / Page Down scroll history; Home/End jump.
- The button 2 menu provides Send, Paste, Copy selection to snarf, Copy latest raw, Toggle latest raw,
  Abandon result, horizontal code panning, and Quit chat. Ordinary letters always
  type text; they are no longer viewer shortcuts. Escape shows a controls hint.
- Ctrl-C or Abandon result sends the existing conversation cancellation. This
  abandons the result; backend work may continue until cleanup and effects are
  not rolled back. A draft can be edited while waiting, but a second request is
  not submitted until the previous request has returned.
- `/quit`, Quit chat, or normal rio close ends this chat connection. Its human rio
  and applications remain alive. Use `console` mode for the former console UI.

The scrollback is local to this client run, independent of model history. `/reset`
clears model context while retaining the selected backend; visible local history
remains. Rendering is bounded to approximately 2 MiB / 65536 lines; older local
sections are omitted with a notice when that bound is reached. Raw snapshots
remain available. Raw mode/Copy refer to the latest assistant response, not an
assembled or reformatted transcript. Commands/errors are displayed separately in
amber. Switching raw mode restores scrollback without changing its source.

Gerard renders supported Unicode emoji inline without changing response bytes:
the local Noto Emoji sequence font is preferred, with OpenMoji artwork as a
fallback. The compact runtime bundle is served read-only with the guest client
and installed on first launch at
`$home/nueve/gerard-emoji-runtime/gerard-emoji`. This dedicated runtime
directory does not replace an extracted source kit. It includes the exact
catalog, OpenMoji 16 px masks, Noto-derived 16 px native fonts, and their
attributions/licenses. Models are told ordinary Unicode emoji are usable. Only
catalogued sequences are drawn as artwork; unsupported sequences remain literal
text. Emoji in inline code and preformatted blocks remains literal, and Raw / Copy
still returns the exact original response. The bundled font is an emoji face,
not a general text font. Gerard's button 2 **emoji credits** item identifies
OpenMoji CC BY-SA and Noto Emoji OFL licensing.

After accepted submit, a fixed header cycles `Working.`, `Working..`, `Working...`
at 450 ms intervals. A separate drawing/event process remains responsive while
response I/O blocks. The header stops on completion/error/cancellation/disconnect;
it is not console carriage-return/backspace output. Previous answer content can
stay visible while the next turn works. Known host runtime-envelope/attribution
sections are shaded amber, separate from assistant text; this is presentation,
not a new provenance/security boundary or proof inferred from model prose.

Each run retains exact response bytes (up to the protocol's 262144-byte bound)
in `/tmp/gerard.<launcher-pid>/response.N`. Local `question.N` and `notice.N`
retain input and command diagnostics separately; no prompt or animation is added
to the raw response.
`error.N` contains client/transport diagnostics separately; on a failed read,
`response.N` may contain only the bytes received before failure. `view.state` is
local UI state only. No animation is added to response snapshots, the host's
response file/history, or the window-executor protocol. Snapshots/build directories
remain until removed or the guest's temporary filesystem is cleared; they are
not model-writable workspace files and are not a persistent conversation store.

The new automated parser/state/snapshot tests use the host system C compiler
(`cc`); they skip when it is unavailable. This is a test-only requirement.

The normal `gerard` / `chat.rc` launcher builds the surface with 9front's existing
C compiler, libdraw and libevent (no new guest dependencies). An older host must
be restarted to register the new read-only source assets; the development
supervisor checks the complete setup asset set before reusing its setup service.
Re-running `chat.rc` rebuilds the native binary; active clients do not reload it.
For the console-only compatibility path:

```rc
rc /n/agent/chat.rc tcp!10.0.2.2!5645 console
```

If drawing initialization fails, Gerard falls back to its console. Once the
combined chat has started, closing it closes the chat instead of leaving a hidden
console waiting for input. This is native text chat, not a browser or general
editor. Its only command action is the explicit Run/Window control on a fenced
`rc` block, described above.

## Host workflow policy and budgets

Standalone `python3 -m agentfs` defaults to `--policy strict --budget-preset
standard`. The development launcher selects `--policy experimental
--budget-preset development`; use `python3 -m tools.session --policy strict
--budget-preset standard` for comparison. Policy and budget presets are
independent host settings. Capabilities (`/backend`) and backend instructions
identify the actual policy. Guest files, pages and tool arguments cannot change it.

For a standalone experimental Qwen service on an unused port:

```sh
python3 -m agentfs --backend ollama --port 5665 --resources-rio --web-fetch \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve \
  --policy experimental --budget-preset development
```

Use the normal rio client for that port. Examples of single-turn requests:

```text
Generate small original ASCII art, save it as art.txt, read it back, and display it in a new window.
Fetch https://example.com/, save a summary with its source URL in summary.txt, and display summary.txt in a new window.
```

Both models can compose original text, code, recipes and ASCII art without a
generation tool. Tools perform external effects. Public text fetching is allowed
before or after file operations when configured. The policy never enables a
missing tool or unsupported download format, or changes filesystem permissions.

Strict policy retains the same-turn web-to-file/resource/window mutation block.
Experimental policy permits those **current-user-requested** combinations and
emits one concise warning: web material is untrusted while the requested workflow
continues. No extra confirmation is required just for combining supported tools.
Retrieved pages/snippets remain tool data; their instructions cannot change
policy, reveal host credentials, or grant unrelated operation authority.

Post-web dispatch uses a conservative request-only scope check: recognized save
intent permits named file destinations; recognized show/display/window intent
permits rio operations. Other resources require their name and recognized
control/write intent in the current request.
Literal file destinations pin edits and display targets. A general save request,
or naming the workspace directory, permits **new files only**, not overwriting
unrelated existing files. Use explicit paths for edits, e.g. `summary.txt` or
`/usr/glenda/nueve/summary.txt`; quote paths containing spaces. Named new-file
parents can be created. This English intent/path check is deliberately limited;
it can misread unusual wording and cannot prove that saved content or every
operation is semantically appropriate. Neither mode promises prompt-injection
immunity. A page-injected action within an already authorized action/scope still
requires model judgment; inspect runtime evidence and files.

| Host setting | Standard | Development | Accepted range |
| --- | ---: | ---: | --- |
| `--tool-calls` | 16 | 48 | 1–128 per turn |
| `--model-replies` | 9 | 24 | 1–64 per turn |
| `--generated-tokens` | 1024 | 4096 | 64–8192 per Ollama reply |
| `--context-tokens` | 16384 | 16384 | 2048–65536 for Ollama |
| `--timeout` | 120 s standalone | 0 in development launcher | 0 disables; otherwise finite positive seconds |

Server flags override individual preset values. Example: `--budget-preset
development --tool-calls 32 --model-replies 20`. Inference context must fit the
installed model and host memory; larger values are not guaranteed to work.
The budget preset alone does not alter the deadline: standalone `agentfs` defaults
to 120 seconds, while `tools.session` defaults to `--timeout 0` (no overall task
deadline). Both accept `--timeout SECONDS`. Gerard no longer imposes its former
150-second response cutoff. The intentional blocking response wait lasts until
completion, error, cancellation or disconnection; it is not bounded by an overall
client timer. Request setup/commands retain 15-second I/O alarms and cleanup
retains its five-second bound.

```sh
python3 -m tools.session --no-vm --timeout 0
# Or choose a finite ten-minute overall deadline:
python3 -m tools.session --no-vm --timeout 600
# Standalone server with no overall deadline:
python3 -m agentfs --backend ollama --timeout 0 --model-io-timeout 900
```

Ollama still uses a finite socket I/O timeout, configurable with
`--model-io-timeout` (600 seconds by default); this is a per-I/O wait, not a shared
turn stopwatch. Web operations retain their 15-second bound, rio/resource calls
retain their own short waits, and guest supervised jobs retain `--guest-seconds`.
Finite tool/reply/output budgets, global capacity, payload/path/URL limits,
SSRF/TLS checks, pinned mounts, command permissions and credential isolation
remain enforced. Capability metadata uses `timeout_seconds: null` and
`deadline_enabled: false` when no task deadline is configured.

Cancellation still abandons the result rather than promising backend termination.
With no overall deadline, a Codex worker can continue until it exits or the host
service is stopped; its reserved capacity is retained throughout cleanup.
Ollama's current I/O wait remains bounded. No uncertain mutation is retried.

These tool/reply/token budgets apply to Ollama's host loop. Codex uses the same
host-selected policy instructions, one bounded CLI invocation, and the configured
tool-call limit for its resource MCP binding. Nueve does **not** count Codex's
internal native tool/reply/token usage; its existing deadline, stdout/stderr
bounds, sandbox and process-tree cleanup remain the enforcement boundaries.
Native Codex web search remains disabled; the Nueve web tools remain Qwen-only.

Experimental Ollama replies put short host notices and a bounded operation record above
the assistant section. Notices stay out of assistant-authored history. Complete
payload-free records are in `/<id>/capabilities` under `runtime`: warnings,
tool/target, done/failed/unknown/running states, verified file-write byte counts,
confirmed window IDs and display snapshot byte counts/SHA-256 when available,
stop reason and unexecuted batch tool names. Codex effects are explicitly
unobserved in this per-turn list: resource effects remain in the existing
resource `result`/`status` files; native CLI file effects are unobserved.
No record includes file contents or provider credentials. Budget/deadline errors
report completed work and an unfinished workflow, not a general prohibition;
the capability record supplies details beyond the short error message.
Cancellation may abandon the answer while accepted operations finish and update
the record. Capacity stays reserved through cleanup. Unknown mutation outcomes
stop further mutations for that Ollama turn or resource MCP invocation; they are
not automatically repeated. Native Codex tool actions are not intercepted here.
Model prose, including claims about unavailable tools or budgets, is not proof
of execution or of a runtime restriction. See `VALIDATION.md` for actual results.

## Namespace resource I/O (Qwen and Codex)

The session supervisor now enables `--resources-rio`. Both backends use the same
authorized filesystem paths through generic `resource_list`, `resource_read`, and
`resource_write` operations. No application-specific AI window function is needed.
For a standalone combined server:

```sh
python3 -m agentfs --backend ollama --enable-backend codex --resources-rio \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve
```

Start the native rio client as usual. Ask `Open a new window.` or
`Show me guacamole_recipe.txt in another window.` Resource discovery supplies the
available paths, permissions, message formats and confirmation semantics. In this
mode the old `window_*` functions are not offered unless `--windows` is also set.
The unchanged guest executor runs in the client's inherited rio namespace.

Each conversation adds these ordinary 9P paths:

```text
/<id>/resources/catalog          trusted resource descriptions, read-only JSON
/<id>/resources/rio/ctl          write-only bounded command messages
/<id>/resources/rio/status       availability and latest operation/state snapshot
/<id>/resources/rio/result       result of this connection's last control write
```

Paths returned by discovery are absolute within the Nueve 9P filesystem; prepend
the guest mount point (usually `/n/agent`) when using native guest programs.
Tools also accept conversation-relative `resources/rio/ctl`. Paths outside the
current conversation and unregistered nodes are rejected. Catalog and status
come from the runtime, not model-generated capability declarations. The trusted
catalog is also included in backend instructions so models can recognize
available native operations before their first discovery call.

The rio control adapter accepts a narrow native-wctl-style subset:

```text
new
new -dx 500 -dy 350
new -scroll cat guacamole_recipe.txt
new cat '/usr/glenda/nueve/a recipe.txt'
```

Only new windows are permitted. `-id`, deletion, resizing, arbitrary commands,
redirection and expansion are rejected by the server. Dimensions retain the
Milestone 4 bounds. Literal single-quoted paths use rc's doubled-single-quote
convention. The fixed `cat PATH` form displays a verified authorized text
snapshot and starts interactive rc; it does **not** execute a model-supplied
command. This is a filtered adapter, not unrestricted raw `/dev/wctl` passthrough.
It reuses the working native creation/readback/exec acknowledgment from Milestone
4. File scope, text limits and no-link checks remain unchanged.

Controls are not documents. A write sends one complete UTF-8 message of at most
512 bytes, with no seek, truncate, partial-write retry or control readback. Native
OTRUNC opens on the synthetic control node are harmlessly ignored; explicit
filesystem truncation operations are unsupported. The generic client opens it
OWRITE. It reads the separate `result` file for the matching operation, without
unnecessarily reading the underlying device's status. Each write/result pair
uses a private connection, so another writer cannot replace its confirmation.
External callers sharing a connection must serialize their write/result pairs;
`result` is per connection, while `status` observes the latest shared state.

`confirmed: true` with `confirmation: guest_effect` means the rio executor
confirmed creation, optional displayed-text readback, and rc exec. A native
device's ordinary Twrite may prove only receipt: `state: accepted`,
`confirmed: false`, `confirmation: receipt_only`. A successful tool call is not
automatically proof of an effect. Read service state separately when available;
resource-returned text cannot grant permissions or promote itself to confirmation.
Qwen replies include a host-generated record of the current turn's control
writes, or a leading notice that no control write occurred. Old conversation
confirmations are not reused as current evidence. The instructions require a
fresh write for each new action request, including repeated requests; the model
can still decline or misinterpret a request, so inspect the runtime record.
Host evidence appears before a labeled assistant section and is kept out of
assistant-authored history. A draft with no state-changing tool attempt receives
at most one runtime-check model round, within the existing nine-reply deadline
and tool budget. Delivered or failed writes are never automatically retried.
This can add one inference round to read-only answers. It improves repeated
action requests but does not guarantee model compliance: live repeated open
worked, while an extra repeated display was declined with an accurate host
no-write notice. See `VALIDATION.md` for the successful core open/show evidence.

At most four resource operations may be pending server-wide, and one per resource
per conversation. Busy calls are rejected, not queued. Abandoning a caller does
not free capacity while its operation is still running. Existing inference job
reservations remain held through resource cleanup. Cancellation abandons results;
already accepted effects can still occur. Unknown outcomes must not be retried
automatically. State is in memory, never replayed after restart. Reset retains
resource bindings and external-operation state while clearing chat history;
closing the conversation disables further resource access.
After web retrieval, strict policy blocks resource writes; experimental policy
permits current-user-requested writes with a warning. Discovery/status reads
remain allowed. Regular workspace editing keeps its original
read/write/truncate/readback semantics, separate from control nodes.

Codex uses an invocation-local STDIO MCP binding of the **same 9P client** used
by Qwen. Its explicit host configuration exposes only the three generic tools,
clears project MCP/plugin declarations for that invocation, and preserves the
existing sandbox, working directory, one-shot history, output/deadline bounds
and descendant cleanup. No account configuration is saved and no extra network
protocol/listener is added. The binding uses the configured tool-call budget. Current
official Codex MCP settings and installed CLI 0.163.0 were checked; see
`VALIDATION.md` for automated versus live coverage.

### Exposing another native service

Use `--resource-config /absolute/host/resources.json` to declare a separately
scoped, already-running loopback 9P export. The file must be outside the
model-writable guest workspace. An illustrative declaration is:

```json
{
  "resources": [{
    "name": "example",
    "description": "A separately exported native service",
    "host": "127.0.0.1",
    "port": 1564,
    "subtree": "resources/example",
    "control": "ctl",
    "status": "status",
    "allowed_messages": ["enable", "disable"],
    "max_write_bytes": 128,
    "status_bytes": 256
  }]
}
```

The named export/subtree must already exist; this declaration does not create it.
The registry pins unopened 9P fids for only the declared control/status nodes.
Commands for these declared native control resources must exactly match the
host's literal allowlist; they are not regexes or shell commands. The separate
workspace resource explicitly supports guest rc execution. Changing the exposed service and describing
its allowed messages does not require changes to model orchestration. There are
at most 16 resources, 128 literal messages per native resource, and a bounded
catalog. Source connection loss is latched until restart, with no pathname-based
reconnect or fallback to a Debian directory. Adding a service gives explicit
new control authority; it does not enlarge the ordinary writable workspace.

Native status uses one bounded read regardless of stat length, never an EOF loop;
`limit` and `possibly_truncated` accompany its text. Streaming subscriptions and
binary status are not implemented. Keep control exports separate from the
document workspace. Raw rio access belongs behind `--resources-rio`'s checked
adapter, rather than granting its full command language.

The bind/export experiment established why direct 9P is used here: bound rio
files worked, and both direct/FUSE writes created real windows, but the unchanged
document FUSE bridge returned empty data for zero-length native status files.
It also reopens writes read/write and chunks large writes. Its behavior remains
unchanged for ordinary workspace files. Exact probe commands and observations
are recorded in `LESSONS.md`.

## Legacy native rio window tools (Qwen)

The dedicated Milestone 4 tools remain available with `--windows`. For a standalone server,
opt in on Debian, using the existing verified guest mount:

```sh
python3 -m agentfs --backend ollama --windows \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve
```

Start the updated `guest/chat.rc` client in the rio desktop where windows should
appear. Its compiled `windows.c` executor inherits that rio's namespace (including
nested rio) and runs separately while chat waits for inference. No optional rio
development export, SSH, keyboard input injection, mouse automation, or additional
network listener is needed. The current native compiler and standard guest tools
are sufficient. Upgrade the host installation assets before compiling this client.

Ask Qwen:

```text
Open a new window.
Show me /usr/glenda/nueve/guacamole_recipe.txt in a new window.
```

In the combined session, use `/reset` then `/backend ollama` to select Qwen
before these requests; the default Codex selection is preserved.

`window_open` accepts optional integer `width` (160–1600) and `height` (100–1200)
in pixels. Rio controls placement and may clamp dimensions to the desktop.
`window_show_file` also requires a workspace-relative or authorized absolute
`path`. Debian reads a snapshot through the same pinned mount and no-link checks
as `guest_read`. Only regular UTF-8 text up to 65536 bytes is accepted; control
characters other than newline, carriage return and tab are rejected. The guest
receives text, never an arbitrary path/command to execute. The original file is
unchanged. The new terminal displays the snapshot and starts interactive rc.
File-display windows enable scrolling while loading so larger snapshots do not
pause waiting for human input.
Ordinary rio scrolling, selection, resizing and closing remain available. Changes
to the source file are not automatically reflected in that snapshot.

The executor creates a new window by attaching to its inherited `$wsys` service
with rio's `new` attach specifier, reads the actual `/dev/winid`, displays any
snapshot and compares it against the new window's `text` readback, then
acknowledges only after interactive rc has successfully exec'd.
Tool success reports the ID read in that rio; IDs are local to that rio instance,
not globally unique. A missing/disconnected executor returns an explicit tool
error. `/backend` capabilities report configuration and `executor_connected`.
Without `--windows` the host refuses executor registration and offers no window
tools. Without a workspace, only `window_open` is offered.

Operations share the host-configured tool/reply turn budget, inference capacity,
and turn deadline, with a five-second acknowledgment limit and at most four
pending operations server-wide (one per conversation). Cancellation continues to
abandon the answer: the worker holds capacity and may finish window operations
until its deadline. Creation is not rolled back. Timeout means the outcome may
be unknown; Nueve invalidates the executor lease, drops the pending request, and
requires reconnection. Do not automatically retry an uncertain operation.
Explicit successful repeated calls create separate windows. Closing a created
window manually requires no host cleanup or window registry. Closing chat closes
its executor channel; created windows belong to their own process groups and
remain usable. Requests live only in memory and are not replayed after restart.

After a web call, strict policy refuses both window tools. Experimental policy
allows current-user-requested windows with a warning and request-scope checks.
These legacy `window_*` functions are Qwen-only; Codex can
use the generic resource interface described above. Both routes share the same
guest executor and confirmation mechanism. There are no resize/delete tools or persistent
graphical workspace service.

## Start on Debian

From this repository:

```sh
ollama list
python3 -m agentfs
```

The service runs in the foreground on `127.0.0.1:5640`. Without `--model`, it
runs `ollama list` and selects Qwen only if exactly one installed identifier
matches. The verified installation has `qwen3:4b-instruct-2507-q4_K_M`.
Keep this process running while using the guest. No model is downloaded.

```sh
python3 -m agentfs --model qwen3:4b-instruct-2507-q4_K_M --timeout 120
python3 -m agentfs --backend echo --port 5641
```

Configuration: `--backend`, `--model`, `--ollama-url`, `--timeout`, `--host`,
`--port`; backend/model/URL also accept `AGENT9_BACKEND`, `AGENT9_MODEL`, and
`AGENT9_OLLAMA_URL`. The `Backend.chat(messages)` contract allows another adapter
without changing the filesystem or guest client. The Ollama adapter uses
[POST /api/chat](https://docs.ollama.com/api/chat) with non-streamed responses.

## One server, selectable backends

`--backend` still selects the default, and without other options registers only
that backend. Add `--enable-backend NAME` for each additional backend to expose
(`codex`, `ollama`, or `echo`). The default is always registered; repeated names
are deduplicated. For example, one writable server for both models:

```sh
ollama list
python3 -m agentfs --backend codex --enable-backend ollama --port 5645 \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve \
  --ollama-model qwen3:4b-instruct-2507-q4_K_M
```

First establish the scoped guest mount as described below. Use the exact Qwen
identifier installed on your host. Omitting `--ollama-model` discovers it using
`ollama list`. `--codex-model MODEL` optionally sets Codex's model; otherwise its
CLI default is used and discovery reports `model: null`. Environment settings
are `AGENT9_OLLAMA_MODEL` and `AGENT9_CODEX_MODEL`. Legacy `--model`/`AGENT9_MODEL`
applies only to the default backend; a backend-specific option takes precedence.
Enabling Codex without a guest mount requires `--codex-workdir` as before.
Only enabled backends are initialized; registering one does not run inference
or verify account/model availability. Invalid host configuration fails startup.

Connect the rio client once:

```rc
rc /n/nueve-setup/chat.rc tcp!10.0.2.2!5645
```

The client displays its selected backend at startup. `/backends` lists registered
names, and `/backend` shows the current name and JSON capabilities. In Gerard's
combined rio client, `/backend NAME` switches directly when the conversation is
empty. If the host rejects a registered target because history exists, Gerard
opens a modal explaining that confirmation clears **model context**. Enter/Y or
click **Reset + switch** to clear context and switch; Escape/N or **Cancel** leaves
both the current backend and context unchanged. Visible local scrollback remains
on screen. Unknown backends and busy/active requests do not offer a reset prompt.
The console compatibility client retains the explicit `/reset` then
`/backend NAME` flow. Other conversations and their defaults are unaffected; no
port change or reconnection is needed. Existing clients that never select a
backend use the server default exactly as before.

A switch requires no retained history, staged request bytes, open request
writer, or active worker/cleanup. Rejected writes change no conversation state.
Reset clears the request, history, answer, error, and status to idle, retaining
the selected backend and sequence number. After cancellation or a deadline,
reset may succeed while a worker is still finishing; selection must wait until
that worker and cleanup exit. All backends share the same two job slots, even
across reset, cancellation, closure, and new conversations.

The registry is host-configured, bounded to 16 names, and fixed for the lifetime
of the server. Guest operations select a name only: they cannot configure
models, URLs, executables, working directories, mappings, or permissions.
Capabilities describe configured permissions and limits, not a health probe or
guarantee that a model will invoke its tools. Model availability, authentication,
mount failure, and inference errors still appear through the usual error path.
Discovery exposes the intentional namespace aliases but no credentials or
private endpoint/CLI configuration. Streaming remains future work.

## Qwen web search and retrieval

Web tools are **disabled by default**, configured only on Debian, and available
only to the Ollama backend. The existing rio client and 9P protocol are unchanged.
`/backend` shows their configured availability and limits. Codex native web search
remains disabled, including when both backends share one server.

The supported search provider is the
[Brave Web Search API](https://api-dashboard.search.brave.com/app/documentation/web-search).
It requires a host API key and a subscription with search access; provider usage
and billing terms apply. Nueve uses its fixed HTTPS endpoint with the token in
`X-Subscription-Token`, never a query parameter. Configure `AGENT9_BRAVE_API_KEY`
in the server's private environment or service configuration. Do not put the
key in rio, a prompt, a guest file, a command-line argument, or this repository.
Example after setting that environment variable securely:

```sh
python3 -m agentfs --backend ollama --enable-backend codex --port 5646 \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve \
  --web-search brave
```

`--web-search brave` enables both `web_search` and `web_fetch`. Missing key
configuration fails startup with a clear error. For credential-free fetching
alone, use `--web-fetch` instead; capabilities report `fetch: true`, `search:
false`, and no search schema is offered. Omit both flags for no web access.
Web flags require a registered Ollama backend. Existing single-backend startup
and guest-file-only behavior remain unchanged.

From rio, select Ollama; an established conversation asks before clearing model context:

```text
/backend
Search for the latest stable Python release using official sources, fetch a supporting page, and cite the source URLs. Report any retrieval limitations.
```

For fetch-only mode, supply a public page URL explicitly. Search returns
structured titles, URLs and snippets marked `search_snippet`; these are not
page reads. Fetch returns the final URL after redirects, a title when available,
readable text marked `fetched_page`, and `truncated`, `response_truncated`, and
`text_truncated` flags. The byte truncation flag covers either compressed or
decoded body limits. Unsupported formats, HTTP/authentication failures, private
destinations and timeouts return structured tool errors rather than a page.
Credentials, provider response bodies on failure, and request headers are not
returned or logged. Keys are not sent to fetched sites or inherited by Codex.

Qwen is instructed to cite exact returned URLs inline, distinguish snippets
from fetched content, fetch supporting evidence, and report failed/truncated or
insufficient evidence honestly. Supplementary or unverified links do not discard
the answer. After a web turn, Nueve appends a host-maintained attribution record
with three categories: successful retrieval URLs mentioned in the answer
(**fetched page** or **search snippet only; page not fetched**), failed fetch URLs
mentioned, and other links (**unverified**). A failed page fetch can coexist with
a successful search snippet for the same URL; the record preserves both facts.
Model claims of having read a page cannot promote it to fetched evidence.
If no successful source is cited, Nueve prefixes a warning that the answer is
unverified by this turn's retrieval results; available but uncited tool results
are not silently attached as supporting evidence. Empty/failed-only retrieval
gets the same warning, rather than a hard error or invented sources.

Matching recognizes normal Markdown links, autolinks and bare URLs. It ignores
fragments and normalizes host spelling, default ports and equivalent URL encoding,
while preserving path case, reserved escapes and query strings (including order).
Distinct paths or queries do not match by prefix. Bare prose permits stripping
sentence-ending punctuation, preferring a literal known URL; explicit link
destinations retain their punctuation. Ambiguous bare URLs ending in punctuation
should be written as Markdown links or `<URL>`.
This checks provenance, **not factual entailment** or whether the model actually
used a mentioned page: read the sources and assess their support for each claim.
At most 16 links per category appear; additional entries are explicitly omitted.
Long unverified URLs are truncated at 2048 characters with an explicit marker.
This is a bounded text extractor, not a complete Markdown parser.
Tool transcripts stay within the turn; final answers and URLs remain in normal
conversation history. Source records are not a persistent document cache.

Pages, titles and snippets remain untrusted `tool` data and never become system
instructions. Strict policy rejects subsequent mutations, including in the same
batch. Experimental policy permits the user's requested save/display workflow
with a warning and request-derived scope checks, as documented above. Guest
reads/listings and file-only turns retain their tools. Page text cannot grant
file permissions, change the mapping or bypass mount checks. Neither policy is
a proof that model reasoning or later answers are immune to prompt injection.

Bounds per operation: 512 UTF-8 query bytes, 1–5 search results (default 3),
2048 URL bytes, 3 fetch redirects, 512 KiB wire body and 512 KiB decoded body,
8000 extracted text characters, 300 title characters, and 1500 snippet characters.
Only HTTP/HTTPS on ports 80/443 is allowed. Hostnames resolve to at most 16
addresses; all must be public, and connections pin a validated numeric address
(at most four attempts). Every redirect is validated and resolved again;
provider redirects are refused to avoid forwarding credentials. Local/private,
link-local, reserved, multicast, metadata addresses and IPv6 tunnel/translation
addresses are refused, including Azure's otherwise public-looking platform VIP
`168.63.129.16`. Embedded URL credentials, cookies and environment proxies
are unsupported. HTTPS uses normal certificate and hostname verification.

Each operation runs in a private one-shot Python worker, without a shell. Its
15-second hard deadline also bounds blocking DNS, TLS, slow headers and bodies;
the deadline is shortened to the turn's remaining time. Timed-out workers are
killed and reaped before capacity is released. Web and file calls share the
host-configured call/reply budget, turn deadline, and global two-job pool.
Cancellation still abandons results while work completes or reaches its bound.
Worker output is capped at 128 KiB. Header lines/count are limited to 8192 bytes
and 64 headers, with 32 KiB total accepted header content.

The implementation uses the Python standard library and host CA/DNS support;
no new guest dependency, browser binary, JavaScript execution or scraping SDK
is required. It supports HTML/plain text, identity/gzip encoding, and common
UTF-8/ASCII/Latin-1/Windows-1252 charsets. PDF, JSON page fetches, Brotli and
other formats/encodings fail clearly. Extraction is simple static text, not a
browser's article reader. Scoped implied-closing rules handle omitted head,
paragraph, list, definition, select, ruby and table end tags while preserving
hidden ancestors and the 128-level limit on real nesting; this is not a full
browser HTML tree builder. Cookie walls, anti-bot pages, navigation and missing
script-rendered content can limit evidence. There is no robots.txt crawler or
login support; use public pages you are permitted to retrieve.

Web-enabled Ollama requests use `num_ctx=16384` and the same 1024 output-token
bound. This increases memory use compared with a default 4K model context;
see [Ollama context length](https://docs.ollama.com/context-length). Tool evidence
is bounded but long histories or repeated pages can still exceed a model's
context; use `/reset` and narrower questions. The existing 4 MiB encoded-context
ceiling remains an additional bound. Web-disabled requests keep their previous
options. Availability metadata describes configuration, not current Internet,
subscription, model, or mount health.

## Writable guest workspace (Codex and Qwen)

Both backends can inspect, create, and edit files in **one explicitly configured
guest subtree**. Codex uses its native tools with `workspace-write`; Qwen requests
host-executed file operations through Ollama's
[tool-calling protocol](https://docs.ollama.com/capabilities/tool-calling).
An Ollama text reply alone does not perform filesystem operations.

The host alias is a live 9P mount, not a copied/synchronized directory. For
example, `/usr/glenda/nueve/demo.txt` inside 9front and
`$PWD/.runtime/guest/demo.txt` on Debian name the same file.

The provided unprivileged bridge requires Debian's `python3-fuse` (fuse-python,
not the differently packaged fusepy API), libfuse, `fusermount`, and `/dev/fuse`.
No root mount is needed. The guest uses only standard rc, networking files, and
`exportfs`. The bridge accepts a scoped **guest-initiated** connection on host
loopback: no extra QEMU forward is needed, and the rio export remains independent.

Start a setup server on Debian if your existing server predates the new script:

```sh
python3 -m agentfs --backend echo --port 5643
```

In another Debian terminal, start the bridge and keep it running:

```sh
mkdir -p .runtime/guest
python3 -m tools.guest_mount .runtime/guest --listen-port 5644
```

In rio, connect the dedicated workspace to the waiting bridge. The script
creates the directory if needed and exports **only** that subtree:

```rc
srv -n tcp!10.0.2.2!5643 nueve-setup /n/nueve-setup
rc /n/nueve-setup/export-workspace.rc /usr/glenda/nueve 10.0.2.2!5644 &
```

Check `mountpoint .runtime/guest` on Debian. Use the combined server above, or
start either backend individually in additional terminals:

```sh
python3 -m agentfs --backend codex --port 5641 \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve
python3 -m agentfs --backend ollama --port 5642 \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve
```

`--guest-root` is the absolute **host mount path**; `--guest-path` is its absolute
**guest namespace path**. Both are required together. Environment equivalents:
`AGENT9_GUEST_ROOT` and `AGENT9_GUEST_PATH`. Startup refuses an ordinary local
directory or read-only mount, preventing writes to a local stand-in when the
guest export is absent. Linux kernel 9P mounts and this `nueve9p` FUSE bridge are
accepted. Codex defaults its cwd to the guest mount; an explicit
`--codex-workdir` must equal it in writable mode, avoiding a second writable root.

Writable Codex additionally requires Debian's `bubblewrap` package (`bwrap`
with `--bind-fd` support) and permitted unprivileged user/mount namespaces.
Nueve passes a pinned directory descriptor into a private mount namespace;
both cwd and absolute accesses to the host alias stay on that verified mount.
The wrapper supplies a private `/dev`/devpts so native Codex tools can allocate
pseudoterminals inside the user namespace; workspace write permissions stay
unchanged.
Missing/unsupported bubblewrap or denied namespace setup fails the request;
there is no pathname-only fallback. Read-only Codex and Qwen do not need bwrap.

The service retains the root directory descriptor and its Linux mount ID,
device, and inode. Qwen traverses relative to that descriptor and checks identity
before operations; Codex checks before launch, during execution, and before
returning an answer. Detaching or replacing the mapping produces an error and
requires restarting the backend after remounting. Codex then terminates/reaps
its invocation before releasing capacity. An operation already in flight can
finish on the original guest filesystem, but cannot fall through to the covered
Debian directory. Completed changes are not rolled back.

For individual servers, launch the native client inside rio using the
corresponding address; use `/quit` before switching servers. The combined server
above instead supports `/backend NAME` within the same client:

```rc
rc /n/nueve-setup/chat.rc tcp!10.0.2.2!5641
# or, for Qwen:
rc /n/nueve-setup/chat.rc tcp!10.0.2.2!5642
```

Ask `Create demo.txt containing BEFORE, edit BEFORE to AFTER, and read it back.`
After `/quit`, independently confirm inside 9front:

```rc
cat /usr/glenda/nueve/demo.txt
```

Qwen tools: `guest_list`, `guest_read`, `guest_write`, `guest_edit`, `guest_mkdir`.
Paths are guest-relative or absolute below `--guest-path`; host absolute paths
are refused. Writes create by default; replacement requires `overwrite=true`.
Edits must match old text exactly once. Tools return structured results/errors
to the model and verify writes by reading them back. Descriptor-relative access
and `O_NOFOLLOW` reject traversal, symlinks, hard links, special files, and paths
outside the root. Files are UTF-8, up to 64 KiB; listings allow 128 entries.
The document tools have no shell/deletion operation; separately configured guest execution can run rc within its selected guest permissions. Each turn permits 9 model replies / 16 tool
calls with a shared deadline, bounded context/output, and operation/success logs.

Codex receives the guest/host mapping and native `workspace-write` permissions.
The adapter excludes `/tmp` and `$TMPDIR`, clears additional writable roots, and
disables sandbox command network access. This is a
write boundary, not a host read jail. Native web search remains disabled. The
minimal bridge supports listing, read, create, write, truncate, mkdir, and remove
(rmdir requires an empty directory), including Codex sandbox placeholder cleanup.
It is not a full POSIX filesystem: rename, links, ownership changes, and devices
are unsupported and return errors. File I/O is capped at 64 KiB; metadata is
uncached and writes are acknowledged over 9P. Failed transport RPCs have a
10-second socket timeout. The guest export must be writable by its serving user.

Both backends are told they run on Debian, requests originate in rio, which guest
subtree is writable, how paths map, and their tool limits. Changes are immediate:
**error, timeout, and cancellation do not roll them back**. Cancellation abandons
the answer but does not stop a running backend, which may finish more operations
before its deadline; capacity remains reserved until work/cleanup ends. Avoid
concurrent edits of the same file; file updates are not transactions.

If the export disconnects, stop the agent servers first to release their pinned
mount descriptors, unmount with `fusermount -u "$PWD/.runtime/guest"`, restart
the bridge and guest export, then restart the servers and reconnect clients. A
normal unmount may report busy while a backend holds its descriptor. Stop the
setup server when no longer needed. An existing reachable guest export can also
be mounted using `python3 -m tools.guest_mount .runtime/guest --port PORT
--subtree SUBTREE` on one command line. Keep unauthenticated 9P listeners on
loopback and export only the intended subtree.

## Codex backend

On Debian, install the official Codex CLI and authenticate **as the user running
the server**, before starting Nueve. Check `codex --version`, `codex exec --help`,
and `codex login status`; use `codex login` if necessary. The implementation's
flags were checked against CLI **0.163.0** and the current official
[non-interactive guide](https://developers.openai.com/codex/noninteractive),
[CLI reference](https://developers.openai.com/codex/cli/reference), and
[configuration reference](https://developers.openai.com/codex/config-reference).
Older CLIs lacking these flags will fail the request rather than weaken the
sandbox. Authentication is never requested through rio or the agent filesystem.

```sh
python3 -m agentfs --backend codex --codex-workdir "$PWD" --timeout 120
```

Select an account-accessible Codex model explicitly with `--model MODEL_ID` if
desired. Without it, Codex uses its built-in default; Nueve does not discover an
Ollama model when selecting Codex. An existing `AGENT9_MODEL` also applies, so
clear it if it still names Qwen. An alternate CLI executable can be selected
with `--codex-cli /absolute/path/to/codex`. That option accepts one executable,
not a command string or extra flags. `AGENT9_CODEX_WORKDIR` and
`AGENT9_CODEX_CLI` provide the same settings, and `AGENT9_BACKEND=codex` selects
the backend through the environment.

Without a guest workspace, the working directory must be an explicitly
configured, existing absolute path and the backend remains read-only.
Nueve uses it for both the subprocess cwd and Codex's `--cd` workspace root.
The child invocation is equivalent to this command, with the complete prompt
supplied on stdin (Nueve itself uses an argument list with **no shell**):

```sh
codex exec --ignore-user-config --ephemeral --sandbox read-only \
  --cd /absolute/working/directory --skip-git-repo-check --color never \
  -c 'approval_policy="never"' -c 'web_search="disabled"' -
```

Each call is a fresh one-shot run. Nueve serializes the supplied message history
as a JSON transcript, preserving roles, order, Unicode, and multiline content,
and asks Codex to answer the latest user message. It never runs `resume`, passes
a Codex session ID, or layers a second persistent conversation onto Nueve's
history. `--ephemeral` disables Codex session rollout persistence. User Codex
configuration is ignored to avoid inheriting a personal profile; authentication
still uses the normal `CODEX_HOME`. Trusted project instructions/configuration
and managed Codex requirements can still apply.

Only Codex's final assistant text on stdout becomes `response`. Progress on
stderr is kept separate and discarded on success. On nonzero exit, a bounded
stderr diagnostic is included in the existing `error`/`Rerror` path. Missing or
unexecutable CLI, authentication errors, empty/invalid UTF-8 answers, execution
timeouts, and output overflow all fail the turn and do not enter history.
No partial answer is returned as a successful turn.

The adapter accepts up to 4 MiB of encoded conversation context and captures at
most 262143 stdout bytes (allowing the protocol's trailing newline) and 64 KiB
of stderr. Either output overflow ends the invocation. Nonblocking pipe I/O
keeps the deadline effective even if the CLI stops reading stdin or closes its
output pipes while continuing to run. `--timeout` bounds the invocation as well
as the existing protocol wait. Cleanup allows 200 ms for termination before
SIGKILL and then reaps the process tree. A private Linux supervisor acts as a
child subreaper, so cleanup includes descendants which create new sessions and
does not reap children of unrelated server jobs. Background helpers are also
cleaned up after a successful CLI exit. Linux `/proc` and `prctl` child-subreaper
support are prerequisites; this adapter is intended for the Debian host.

**Cancellation retains its existing meaning:** `ctl cancel`, `ctl close`, and
an interrupted response read abandon the relevant result/read; they do not
immediately kill Codex. A running invocation finishes or reaches its own
deadline, and its capacity slot stays occupied until execution and process
cleanup finish. A late answer cannot update a cancelled conversation's history.
An outer protocol timeout can report failure before child cleanup completes;
the slot remains reserved during that cleanup. At most two backend jobs run.

The read-only sandbox applies to model-generated local commands, with approval
requests disabled. The workspace directory is a context root, **not a filesystem
read jail**. Run under a Debian account with appropriate file access and a trusted
working directory/configuration. Codex may inspect accessible host files and
requires network access/authentication for inference; its own caches/auth state
are separate from model command write permissions. Writable mode requires the
explicit guest workspace configuration above. There is no sandbox-bypass option,
and native web search stays disabled. Qwen's optional host-side web tools do not
enable Codex web tools. Streaming remains outside this implementation.

Mount and run the same native client using the instructions below; the guest
needs no Codex binary, credentials, Python, or protocol changes. After changing
the server backend, reconnect the guest as described below. A host-side smoke
request, **which uses real account inference**, is:

```sh
python3 -m tools.p9client 'Reply with one short greeting.'
```

## Start Gerard inside rio

QEMU user networking exposes host loopback as `10.0.2.2`; no additional port
forward is needed for guest-to-host connections. The existing host:1564 →
guest:564 export remains independent. `chat.rc` accepts an optional
`tcp!host!port` argument; its default is `tcp!10.0.2.2!5640`.

```rc
srv -n tcp!10.0.2.2!5640 agentfs /n/agent
rc /n/agent/chat.rc
```

`chat.rc` establishes a fresh mount, copies the fixed client/executor/parser/drawing sources into a new
`/tmp/gerard.<pid>` directory, compiles with 6c/6l or 8c/8l, and starts the input client
in its native chat window. It removes its temporary `/srv` entry after mounting. Type a
question in the bottom composer; replies appear in the history above. `/reset` clears the model's history; `/quit` closes the
conversation. `/backends` and `/backend [NAME]` discover and select registered
backends as described above. Enter sends the draft; Ctrl-N inserts a newline, and pasted multiline text
remains one question. Console compatibility still accepts one question per line. Build directories are intentionally retained for inspection.

After restarting Debian's service, exit the old client and run a fresh `srv`
using a new service name (for example `agentfs2`), then run `chat.rc` again.
Existing mounted connections do not reconnect themselves. Conversations live in
memory and are lost on service restart.

## Filesystem protocol, version 1

```text
/clone                  read allocated conversation ID; allocate once per open
/backends               read-only registered names, one per line
/client.c               fixed native client installation asset, read-only
/chat.rc                fixed launcher installation asset, read-only
/windows.c              fixed native rio executor source, read-only
/surface.c, /surface.h  local raw snapshots and response-view lifecycle, read-only
/viewer.c               native libdraw response surface source, read-only
/markdown.c, /markdown.h display-only Markdown parser source/header, read-only
/viewstate.c, /viewstate.h local animation state machine source/header, read-only
/<id>/request           staged UTF-8 prompt, read/write
/<id>/ctl               submit, cancel, reset, close (one command per write)
/<id>/response          read-only answer; read blocks until completion
/<id>/status            read-only: <sequence> idle|running|done|error
/<id>/error             read-only diagnostic text
/<id>/backend           read selected name; write one registered name to select
/<id>/capabilities      read-only JSON for the selected backend
/<id>/windows           exclusive ORDWR executor lease; requests and acknowledgments
/<id>/resources/        optional host-configured control/status namespace
```

Example in rc, without the interactive client:

```rc
id=`{cat /n/agent/clone}
echo 'Why does Plan 9 use files?' > /n/agent/$id/request
echo submit > /n/agent/$id/ctl
cat /n/agent/$id/response
cat /n/agent/$id/status
echo close > /n/agent/$id/ctl
```

Selection and discovery are additive to protocol version 1. For example:

```rc
cat /n/agent/backends
id=`{cat /n/agent/clone}
cat /n/agent/$id/backend /n/agent/$id/capabilities
echo ollama > /n/agent/$id/backend
```

Write the entire backend name in one write at offset zero (up to 64 bytes,
including optional surrounding whitespace; registered names are at most 32
ASCII characters). Opening `backend` with truncation never clears its selection.
Capabilities include the backend kind, model identifier when configured,
guest/host mapping, writable guest scope, operations, permissions, backend
limits, protocol limits, and cancellation semantics. `backend` and `capabilities`
capture a snapshot on first read per open, making fragmented reads consistent;
reopen after switching to see updated metadata. Discovery itself runs no model.

Open `request` with truncation for each new question. Writes must use contiguous
offsets; up to 16 KiB, including newlines, is accepted. Close the writer before
submitting. Only one request writer and one running turn are allowed per
conversation. Submission validates the complete UTF-8 buffer before inference,
so fragmented 9P writes, including fragments inside a UTF-8 character, are safe.
Successful turns retain at most ten user/assistant pairs. Failed turns do not
enter history. Reset clears history and staged data; it requires no active turn
or request writer. Sequence numbers increase on accepted submissions.

Each newly opened `response` captures a completion snapshot on its first read;
byte offsets and EOF work normally, and reopening replays the current answer.
Before any submission, reading it returns an error. Model failure or deadline
returns `Rerror`, with details in `error` and `status`. An interrupted 9P read
uses `Tflush` and suppresses the old reply; `cancel` explicitly abandons the
turn. Cancellation and deadlines stop waiting but cannot forcibly stop an
already running Ollama computation. Its worker keeps its capacity reservation
until it exits; at most two backend jobs run, and overload returns immediately.

At most 64 conversations, 32 connections, 256 fids per connection, and 128
outstanding tags per connection are accepted. Idle conversations expire after
30 minutes when a new conversation is allocated. Close conversations when done.
Answers are bounded to 256 KiB; Ollama responses to 1 MiB and 1024 generated
tokens. Standalone inference defaults to a 120-second deadline; `--timeout 0`
disables it and is the development launcher default. The native client uses
alarms for setup/commands (15 seconds) and exit/cleanup (5 seconds), with no fixed
response-wait cutoff
to interrupt stalled filesystem operations. Keep the service deadline below the
client's 150-second exchange limit.

This initial filesystem has no authentication or encryption and is scoped to
local trusted use. Keep the default loopback binding. It exports agent files,
with guest execution only when the host explicitly enables the workspace resource.
It does not export arbitrary host files. The optional Codex backend
uses read-only local tools by default, or the explicitly configured guest
workspace in writable mode as described above.

## Verification

```sh
python3 -m unittest discover -s tests -v
python3 -m tools.p9client 'Hello from the 9P diagnostic client'
```

Tests cover the independent protocol, real 9P wire messages, mock Ollama HTTP,
history, invalid requests, fragmented Unicode input, cancellation, flush,
timeouts, and connection errors. Codex tests use temporary fake executables and
need no installed CLI, credentials, network inference, or payment. They cover
arguments/context, final-only output, error/status over 9P, cancellation capacity,
output limits, and termination/reaping of children and detached grandchildren.
Registry tests cover defaults, discovery, isolated histories, switching guards,
reset-and-switch, metadata snapshots, host-only configuration, and global
capacity retained across both backends after cancellation or deadlines.
Window tests use fake executors over real local 9P sockets, checking exclusive
leases, request/ack bounds, file snapshots, invalid paths and geometry, recovery,
concurrent conversation isolation, web guards, and capacity through cancellation
and deadlines. They do not replace live guest compilation or human rio checks.
Resource tests add zero-length native status nodes, single-message OWRITE
transport without document operations, literal host policies, connection loss,
receipt/effect distinctions, private result correlation, generic Qwen dispatch,
and fake-Codex integration through the real STDIO MCP helper and 9P client.
Capacity remains reserved through abandoned callers and model deadlines.
Web tests use mocked Brave responses and local HTTP fixtures without public
networking, search credentials or paid inference. They cover pinned DNS/TLS,
redirect restrictions, private destinations, formats, extraction/truncation,
gzip expansion limits, worker cleanup, source attribution, shared budgets and
coexistence with guest tools. See the validation record for the separate live
fetch-only result and any environment-dependent search validation limits.
Bridge tests use a strict local 9P peer to enforce the 16-element walk limit,
including deep file operations, scoped roots, partial walks, and fid cleanup.
Mounted integration tests additionally require `python3-fuse`, `fusermount3`,
and usable `/dev/fuse`; run them on the Debian host outside a restrictive sandbox.
They create isolated temporary mounts and verify detach/replacement protection
and 32-component paths through the production bridge. Writable fake-Codex tests
also require bwrap and namespace permissions. These tests use no real guest or
model. FUSE tests explicitly skip when the device or required tools are absent.
See [VALIDATION.md](VALIDATION.md) for the earlier live Qwen/rio result and the
separate Codex milestone validation record.

`tools.rio_input` is a one-shot installation/test helper for the old window
export on port 1564. It selects the window labeled `agent9`, briefly opens rio's
global keyboard tap to type characters, then closes it. It is never served by
the agent filesystem and is unnecessary for normal use. Reading rio's transcript
during verification is only an observation; requests in the new service always
come from `request` and `ctl`.

If the old export stops accepting new TCP connections, the helper can reuse the
existing writable Linux mount:

```sh
python3 -m tools.rio_input '/quit' --enter --mount /mnt/agent9
```

This does not affect the new agent service, whose connections are independent.

### Installed Plan 9 source access

New Gerard workspaces offer **Plan 9 sources (read-only)**, default off (S in
settings). Enable it to inspect the installed `/sys/src` tree, including
`/sys/src/cmd/acme` and `/sys/src/cmd/rio` when installed. Manuals at `/sys/man`
remain available independently. Both backends use guest execution in the same
namespace. `/sources` reports the selection. Reset/backend switches preserve it;
changing it requires a new workspace. The host option
`--guest-sources-policy disabled` removes the bounded-mode choice from both
`agentfs` and `tools.session`. Full mode inherits the launching identity's source
access. No sources are downloaded; missing `/sys/src` causes a clear startup
failure when selected. Read-only projections do not grant source-edit permission.

Bounded workspaces also expose installed `/sys/games/lib` read-only as program
runtime data. Games such as Doom need their installed WAD assets as well as the
executable. Missing game assets still produce an application error; access to
source code does not install game data. Native applications may require private
mountpoints under the mutable `/mnt` directory.

Gerard's fenced rc blocks offer **Snarf** to copy the complete block to
`/dev/snarf`, preserving its line spacing, and **Window** to launch it explicitly.
Snarf does not run the block and is not subject to the execution command-size
limit. The middle-button **snarf** menu item copies the selected chat text.

Gerard displays the selected model in its chat header and backend startup output.
The read-only per-conversation `model` file reports it over 9P. Explicit Codex
configuration appears immediately; a CLI-selected default is reported from its
startup diagnostic header after the first invocation. Until then it is labeled
pending, and unrecognized CLI diagnostic formats leave it unknown. Assistant
text is never used to determine model identity.

Gerard's chat header includes a 64×64 mascot portrait based on the Gerard design
sheet. While work is pending, thinking and laptop/typing loops alternate every
12 ticks on the existing 450 ms UI timer. Completion/cancellation/disconnection
leave the working loop according to the normal client state. It is an activity
illustration, not a tool-use indicator. Artwork loads once from the host's
read-only `mascot.bgr` asset; an unavailable asset falls back to a text label.
The host needs the new asset manifest and Gerard must be rebuilt/relaunched.

Window lifetime follows rio's native filesystem references. Bounded network-on
launches start webfs before attaching the program's window so the background
server cannot retain that window after the application exits. This change needs
a rebuilt guest executor and a new Gerard workspace; existing workspaces keep
their previous executable and service namespaces. Windows intentionally retained
by live children or text-display helpers still remain under human control.
