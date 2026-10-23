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
* `agentfs/registry.py`: bounded host-configured backend names and curated public
  capabilities. Guest input resolves names only, never constructs adapters.
* `agentfs/codex.py`: optional host-side `Backend.chat(messages)` adapter using
  bounded, one-shot `codex exec`, a configured cwd, explicit sandbox, and final
  stdout text. Read-only by default; workspace-write on the explicit guest mount.
* `agentfs/guestfiles.py`: bounded descriptor-relative guest text operations and
  tool schemas shared with Ollama; host/guest mapping instructions for both models.
* `agentfs/web.py`: optional host-side Brave search, public HTTP(S) retrieval,
  readable text extraction, source attribution, and curated web capabilities.
* `agentfs/_web_worker.py`: one-operation subprocess, containing all DNS/TLS/HTTP
  and extraction work; the host adapter kills/reaps it at its hard deadline.
* `tools/guest_mount.py`: optional unprivileged 9P-to-FUSE bridge using Debian's
  fuse-python bindings. A guest-initiated export avoids QEMU forwarding changes.
* `agentfs/_codex_runner.py`: private per-invocation Linux supervisor; a child
  subreaper which terminates/reaps the CLI and descendants, including helpers
  that create separate sessions. No shell or Codex conversation state lives here.
* `guest/client.c`: native 9front C client using open/read/write and libbio.
  It reads the window console and prints responses to the same rio window.

No HTTP client, Python runtime, or model is installed in the guest. Model output
is displayed as text and is never interpreted as a command. The filesystem
exports only agent files and three fixed installation assets, never a host path or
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

## Optional Qwen web evidence

The host opts in using `--web-search brave` (search plus fetch, private API key
required) or `--web-fetch` (fetch only, no credentials). Only Ollama receives the
web schemas. Capabilities/instructions report actual configured availability,
provider name and bounds; keys never enter model messages, results, logs or
metadata. Brave's endpoint is fixed, authenticated by an HTTPS header, with no
provider redirects. The new token is stripped from child environments; the web
worker receives it only over its private stdin. Codex's existing native web
search setting remains disabled and its invocation/process cleanup is preserved.

The Ollama loop dispatches web and guest tools under one deadline and one
16-call/9-reply budget. Results are structured tool data, tagged as snippets or
fetched pages, not promoted to system messages. A per-turn guard refuses guest
mutations after a web call; guest reads still work and subsequent explicit
file-only turns retain existing tools. Pinned mount identity, descriptor-relative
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

Only successful retrieved URLs count as sources. Final web answers must include
at least one of them and cannot introduce unreturned URLs; failed fetch URLs
may be mentioned without counting as evidence. A bounded host-generated source
record labels cited snippets versus fetched pages. This is provenance tracking,
not semantic fact checking or complete prompt-injection resistance. No document
cache, dedicated 9front documentation retriever, web UI, new guest protocol,
streaming, or packaging layer is added.
