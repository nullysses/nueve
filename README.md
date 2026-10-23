# 9agent

A native rio conversation with a Debian-hosted model backend, through a synthetic
9P2000 filesystem. Python 3.10+ standard library on Debian; standard 9front tools
and its C compiler in the guest. The core service uses the standard library;
the optional guest mount bridge uses Debian's `python3-fuse`. No SSH or web UI
is required.
Ollama and echo run locally without paid inference; the optional Codex backend
uses the Debian user's Codex account and its applicable usage/billing limits.

The original transcript-polling `agent9.py` is unchanged. See
[ARCHITECTURE.md](ARCHITECTURE.md) for the inspected baseline and component split.

## Restart a development session

From Debian, run this in one terminal and leave it open:

```sh
cd /home/ulises/projects/9agent
python3 -m tools.session
```

The foreground supervisor starts Ollama if needed, the echo setup service on
5643, the guest-initiated workspace bridge on 5644, and (after the mount is
verified) a combined Codex/Qwen service on 5645 with Qwen web fetching enabled.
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

The script saves `/usr/glenda/bin/nueve` on the guest disk, restores the optional
`agent9` window export, exports only `/usr/glenda/nueve` to the waiting bridge,
waits for the combined server, then compiles and opens the native chat client.
On subsequent boots, start the host supervisor and run **`nueve`** in rio
(or `rc /usr/glenda/bin/nueve` if the guest bin directory is not on your path).
Networking and connection-service initialization are included in that saved
launcher. No profile or boot files are modified. Window IDs are discovered;
yesterday's ID is not reused.

The optional window-export listener writes diagnostics to the guest file
`/tmp/nueve-export.log`, keeping connection messages out of the chat console.
Quitting the chat client leaves that export and the workspace bridge running;
filesystem access does not require the chat client. The saved launcher remains
owner-writable so later runs can update it.

Host startup waits up to five minutes for the guest step (`--guest-timeout`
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
mount. Restart the supervisor and rerun `nueve` after repairing a lost export.
In-memory chat histories are not restored. The host cannot type into an
unexported rio window: the first guest bootstrap remains manual.

## Native rio windows (Qwen)

The session supervisor enables window tools for Qwen. For a standalone server,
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

Operations share the existing 16-call/9-reply turn budget, inference capacity,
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

After a web call, both window tools are refused for that turn, preserving source
isolation and preventing retrieved text from causing UI operations. Use a separate
explicit user turn. Codex retains its current sandbox and file tools but has **no
window tool** in this milestone; its CLI contract does not supply function calls
to Nueve. The 9P executor channel is backend-agnostic, available to future adapters
without a second guest protocol. There are no resize/delete tools or persistent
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
names. `/backend` shows the current name and JSON capabilities. `/backend ollama`
or `/backend codex` selects that backend for this conversation and prints the
new selection. After a completed turn, use `/reset` before `/backend NAME`.
Other conversations and their defaults are unaffected; no port change or
reconnection is needed. Existing clients that never select a backend use the
server default exactly as before.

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

From rio, select Ollama (reset before switching an established conversation):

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
instructions. After any web call, Nueve rejects `guest_write`, `guest_edit` and
`guest_mkdir` for the rest of that turn, even if the model requests them in the
same batch. Guest reads/listings may coexist with web tools; file-only turns
retain all five original tools. To save research, ask for a separate explicit
file-edit turn. Page text cannot grant file permissions, change the mapping,
or bypass mount checks. This guard reduces direct page-driven mutations; it is
not a proof that model reasoning or later answers are immune to prompt injection.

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
existing 16-call / 9-model-reply budget, turn deadline, and global two-job pool.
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
There is no Qwen shell/deletion tool. Each turn permits 9 model replies / 16 tool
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

## Start inside the agent9 rio window

QEMU user networking exposes host loopback as `10.0.2.2`; no additional port
forward is needed for guest-to-host connections. The existing host:1564 →
guest:564 export remains independent. `chat.rc` accepts an optional
`tcp!host!port` argument; its default is `tcp!10.0.2.2!5640`.

```rc
srv -n tcp!10.0.2.2!5640 agentfs /n/agent
rc /n/agent/chat.rc
```

`chat.rc` establishes a fresh mount, copies the fixed client source into a new
`/tmp/agent9.<pid>` directory, compiles with 6c/6l or 8c/8l, and starts the client
in this window. It removes its temporary `/srv` entry after mounting. Type a
question at `you>`. `/reset` clears the model's history; `/quit` closes the
conversation. `/backends` and `/backend [NAME]` discover and select registered
backends as described above. Each line is one question. Filesystem clients can submit multiline
questions directly. Build directories are intentionally retained for inspection.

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
/<id>/request           staged UTF-8 prompt, read/write
/<id>/ctl               submit, cancel, reset, close (one command per write)
/<id>/response          read-only answer; read blocks until completion
/<id>/status            read-only: <sequence> idle|running|done|error
/<id>/error             read-only diagnostic text
/<id>/backend           read selected name; write one registered name to select
/<id>/capabilities      read-only JSON for the selected backend
/<id>/windows           exclusive ORDWR executor lease; requests and acknowledgments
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
tokens. Default inference deadline is 120 seconds. The native client also uses
alarms (15 seconds to open, 150 seconds per exchange, 5 seconds on exit/cleanup)
to interrupt stalled filesystem operations. Keep the service deadline below the
client's 150-second exchange limit.

This initial filesystem has no authentication or encryption and is scoped to
local trusted use. Keep the default loopback binding. It exports agent files,
not a shell endpoint or arbitrary host/guest files. The optional Codex backend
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
