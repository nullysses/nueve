# Guest integration lessons

## 2026-10-23: quiet exports and running rio in an existing window

### Scope and environment

Debian `itztli`, QEMU 9front; the user wanted `rio` run in the **existing window
6**. The native chat client in the exported `agent9` window had been exited.
The optional guest TCP 564 window export remained reachable through host
`127.0.0.1:1564`. The independent workspace bridge mapped guest
`/usr/glenda/nueve` at host `/home/ulises/projects/9agent/.runtime/guest`.

Window 6, rc PID 2502, old listener PID 439, replacement listener PID 5431,
outer rio PID 338, and nested rio PID 6112 are historical observations. Discover
current values before reproducing. These instructions require an already
authorized development export and host-owner device permissions in the guest;
they are not a new tool available to either model backend.

### What failed, and what that establishes

| Attempt | Observed result | Lesson / limits of the evidence |
| --- | --- | --- |
| Create another window running `rio` | Nested rio ran, but in a replacement/new window | Does not satisfy running a command in an existing shell; the user rejected this substitution. |
| Edit window body or write `cons` | Can display text | Display output is not shell input. This was not the successful execution route. |
| Walk `wsys/6` through the existing window export | `file does not exist '//mnt/exportfs/0/wsys/6'` | Listing `wsys` did not establish descendant access through that export. `wctl -id` worked without that walk. |
| Focus window 6, inject `c<rune>\0` through `kbdtap` | No nested rio; no command-created marker | A completed 9P write is not execution evidence. |
| Keep `kbdtap` open for one second after writing | Still no nested rio | Immediate clunk was not a sufficient explanation/fix in this case. |
| Write NUL-framed `c` events, then `r`/`R` events to guest `kbdin` in a burst | Helper reported completion, but no marker/rio was observed | Those encodings/timing were not validated here. Their exact failure mechanism remains unresolved. |
| Write a button field to ordinary `mouse` | Not a usable click route | Use `mousein` for actual press/release events; see source below. |
| Guest helper using `printf` | Command unavailable | Use installed guest commands, here `echo -n`. |
| Diagnostic words such as `echo mouse_status=$status` | rc `token '=' syntax error` | Use separate arguments: `echo mouse_status $status`. A syntax error can prevent the intended experiment. |
| Search `/proc/*/args` for an unquoted TCP address | No matches | Observed args contained `'tcp!*!564'`; a failed pattern match is not proof the listener is absent. |
| Copy over the saved launcher without fixing permissions | `cp: can't create /usr/glenda/bin/nueve: permission denied` followed by `repaired` | The last echo was misleading. Earlier installation had left the file read-only. Check errors and compare actual contents. |

Rio's `keyboardtap()` tracks an input context and drops an injected message
when it differs from the current input window. This provides a source-backed
explanation for why changing focus alone need not make injection work, but we
did not instrument that branch in the running guest. Do not claim the precise
cause of every dropped message was measured. See [rio keyboardtap source][rio].

### Fix 1: listener diagnostics and persistent launcher

`listen1` prints connection diagnostics to stderr before invoking `exportfs`
and preserves stderr for that child. Its `-t` option selects trusted operation;
it does not enable tracing. Repeated connections polluted the chat console.
Console backpressure was a plausible contributor to observed handshake stalls;
the experiment did not independently isolate every timeout. See
[listen1 argument handling and accept/exec code][listen1].

The durable command in [`guest/start.rc`](guest/start.rc) is guest **rc**:

```rc
aux/listen1 -t tcp!*!564 /bin/exportfs -S /srv/agent9 >[2]/tmp/nueve-export.log &
```

The live repair first read `/proc/439/args` and verified it contained `listen1`,
`564`, and `/srv/agent9`. Only that identified old listener was stopped. The
repair helper then executed these historical commands (do not reuse PID 439):

```rc
echo kill > /proc/439/ctl
sleep 1
aux/listen1 -t tcp!*!564 /bin/exportfs -S /srv/agent9 >[2]/tmp/nueve-export.log &
```

Existing export connections, the workspace mount, and host services were kept.
The final persistent installation used a temporary copy of the repository asset
in the scoped guest workspace:

```rc
chmod u+w /usr/glenda/bin/nueve
cp /usr/glenda/nueve/.nueve-fixed-launcher.rc /usr/glenda/bin/nueve
chmod u+wx /usr/glenda/bin/nueve
cmp /usr/glenda/nueve/.nueve-fixed-launcher.rc /usr/glenda/bin/nueve
echo compare_status $status
```

`cmp` emitted no differences; `compare_status` had an empty success status.
The repository launcher handles the first installation too: it checks whether
the destination exists before restoring its write permission, then copies
`/n/nueve-setup/start.rc` and applies `chmod u+wx`.

This host **Python** check was used to distinguish a working, quiet listener
from merely hiding old console text (run from the repository):

```python
from tools.p9client import Client

c = Client(port=1564, timeout=4)
try:
    before = c.get('text').count(b'incoming call')
    other = Client(port=1564, timeout=4)
    try:
        print('Listener:', other.get('label'))
    finally:
        other.close()
    print('New console diagnostics:',
          c.get('text').count(b'incoming call') - before)
finally:
    c.close()
```

Observed: `Listener: b'agent9\n'` and `New console diagnostics: 0`. This was a
sequential manual check; the transcript counter is not a concurrency-safe test
or a protocol dependency. Historical console messages remained visible.

### Fix 2: guest-side input in the original window

The successful input sequence was plain UTF-8 characters, one second apart,
through guest `/dev/kbdin`. The helper ran hidden so it did not take focus. The
exact successful keyboard portion, in guest **rc**, was:

```rc
sleep 1
echo -n r > /dev/kbdin
sleep 1
echo -n i > /dev/kbdin
sleep 1
echo -n o > /dev/kbdin
sleep 1
echo > /dev/kbdin
echo keyboard_done
```

The actual `.nueve-final-retry.rc` also performed launcher chmod/copy operations
before this sequence. The later final installation and `cmp` check above verified
the corrected asset. No claim is made that one-second spacing is the minimum
required; this was the sequence that worked. In
[kbdfs `kbdin()`][kbdfs], writes without a trailing NUL take the legacy UTF-8
input route. NUL-framed events use different routes. This explains the intended
distinction, not a measured diagnosis of the earlier burst failures.

For a future authorized reproduction, this host script recreates **only** the
successful fixed keyboard helper and launches it through the existing export.
It is a reproduction recipe, not an additional experiment run for this record.
Confirm the target window currently has a shell awaiting input first; focus
changes by a user during the delay can redirect keyboard input. Verify the mount
and target ID afresh. The helper is fixed text, never constructed from model input.

```sh
python3 - <<'PY'
from agentfs.guestfiles import GuestFiles
from tools.p9client import Client

script = '''#!/bin/rc
sleep 1
echo -n r > /dev/kbdin
sleep 1
echo -n i > /dev/kbdin
sleep 1
echo -n o > /dev/kbdin
sleep 1
echo > /dev/kbdin
echo keyboard_done
'''
f = GuestFiles('/home/ulises/projects/9agent/.runtime/guest',
               '/usr/glenda/nueve')
c = None
try:
    f.verify_mount()
    f.execute('guest_write', {'path': '.nueve-final-retry.rc',
                             'content': script})
    c = Client(port=1564, timeout=4)
    c.put('wctl', b'current -id 6')  # replace with the verified current ID
    c.put('wctl', b'new -hide rc /usr/glenda/nueve/.nueve-final-retry.rc '
                  b'> /usr/glenda/nueve/.nueve-final-retry.log >[2=1]')
finally:
    if c is not None:
        c.close()
    f.close()
PY
```

`guest_write` intentionally refuses to overwrite an existing file unless
`overwrite: True` is explicitly supplied. Do not treat that error as failed
inference or broken input. Use a fresh experiment filename or inspect the existing
file first. The original attempts, scripts, event files, and logs were removed
after validation; no persistent keyboard-input service was added.

### Guest-side mouse experiment

This guest **rc** sequence selected window 6 at its then-current coordinates:

```rc
echo 'A 200 110 0' > '#m/mousein'
sleep 1
echo 'A 200 110 1' > '#m/mousein'
sleep 1
echo 'A 200 110 0' > '#m/mousein'
```

Observed: the pointer moved to `(200,110)`, window 6 acquired the active border,
and the previously active exported window became noncurrent. That verified a
guest-side click, not execution of `rio`. Coordinates must be recalculated for
the current layout. The host owner restriction and absolute `A` / relative `m`
formats are documented in [mouse(3)][mouse]. Ordinary `mouse` writes ignore the
button field; see also [rio's device write implementation][xfid]. This does not
require host mouse emulation, and does not establish that mouse clicks fix
`kbdtap` context. The eventual successful keyboard retry used `wctl` selection.

### How the final result was verified

1. The helper log said `keyboard_done`. This establishes helper completion only.
2. Read the exported `screen` file over 9P and decoded its 60-byte image header.
   It was `r5g6b5`, rectangle `(0,0)-(1024,768)`. The screenshot showed the
   nested rio desktop inside the original window rectangle.
3. A guest `ps` showed the original rc PID 2502 waiting and a new rio group,
   including PID 6112. A fixed hidden helper read the new process namespace:

   ```python
   c.put('wctl', b'new -hide cat /proc/6112/ns '
                 b'> /usr/glenda/nueve/.nueve-rio-ns')
   ```

   The file, read back through `GuestFiles.guest_read`, contained:

   ```text
   mount -b /srv/cons /dev
   mount  /srv/rio.glenda.338 /mnt/wsys 6
   ```

   That mount's attach argument identifies original outer-rio window **6**.
   Together with the screenshot it distinguishes this result from launching a
   replacement window. PIDs and service names in this evidence are historical.
4. Removed only experiment-owned guest files using `pinned_root()`, checking
   `assert_live()` before each descriptor-relative `os.unlink`. No unchecked
   pathname cleanup was used after possible mount loss.

The exact screen decoding used on the host (requires Pillow for this diagnostic,
not for the guest or core agent service) was:

```python
from PIL import Image

raw = c.get('screen')
h = [raw[i:i+12].decode().strip() for i in range(0, 60, 12)]
assert h[0] == 'r5g6b5'  # this session's format; do not assume other formats
size = (int(h[3]) - int(h[1]), int(h[4]) - int(h[2]))
Image.frombytes('RGB', size, raw[60:], 'raw', 'BGR;16').save(
    '/tmp/nueve-final-retry.png')
```

The image was inspected, not just saved. `/tmp/nueve-final-retry.png` is a
temporary artifact, not a checked-in durable fixture. Device/window IDs and
pixel formats should be rediscovered, not assumed from this entry.

### Checks, applicability, and remaining uncertainty

`python3 -m unittest discover -s tests -v`: **76 tests passed**, including FUSE
and session-startup tests. `git diff --check`: passed. Those checks were run
after the repair; they do not automate physical focus, kernel keyboard input,
or nested rio. The chat client remained exited, and no live model inference was
run. Filesystem access worked independently of the chat client.

Apply these lessons when repairing the optional development export, updating
the saved guest launcher, or entering a command into an existing rio shell with
explicit authorization. Do not add keyboard/mouse injection, arbitrary shell
execution, or wider namespace exposure to Nueve's model capabilities. The
existing `tools.rio_input` was not repaired for arbitrary-window focus. The
successful legacy-input fallback is sensitive to active focus and was verified
in this guest only. Honor the user's time box rather than iterating through
unbounded input experiments.

### Source references

The upstream links below use the moving `front` branch, consulted during this
investigation and rechecked when writing this record. They explain behavior;
they do not identify the exact revision of the installed guest. Consult the
guest's corresponding source files if its behavior differs.

- [Rio `keyboardtap()` and window creation][rio]: cached context, injected input
  rejection, and hidden window focus handling.
- [Rio wctl parser and dispatcher][wctl]: `-id`, `current`, and `new -hide`.
- [kbdfs `kbdin()`][kbdfs]: legacy UTF-8 versus NUL-framed keyboard routes.
- [mouse(3)][mouse]: real events via `mousein`, pointer-only `mouse` writes,
  host-owner permission, and coordinate/button formats.
- [Rio xfid handlers][xfid]: window-device I/O implementation.
- [listen1 source][listen1]: `-t`/`-v`, connection diagnostics, and inherited stderr.
- Local implementation: [`tools/p9client.py`](tools/p9client.py),
  [`tools/rio_input.py`](tools/rio_input.py),
  [`agentfs/guestfiles.py`](agentfs/guestfiles.py),
  [`guest/start.rc`](guest/start.rc). Outcome summary:
  [`VALIDATION.md`](VALIDATION.md#restart-session-repair--window-export-and-guest-input-2026-10-23).

[rio]: https://github.com/9front/9front/blob/front/sys/src/cmd/rio/rio.c#L324-L402
[wctl]: https://github.com/9front/9front/blob/front/sys/src/cmd/rio/wctl.c
[kbdfs]: https://github.com/9front/9front/blob/front/sys/src/cmd/aux/kbdfs/kbdfs.c
[mouse]: https://github.com/9front/9front/blob/front/sys/man/3/mouse
[xfid]: https://github.com/9front/9front/blob/front/sys/src/cmd/rio/xfid.c
[listen1]: https://github.com/9front/9front/blob/front/sys/src/cmd/aux/listen1.c#L59-L179

## Milestone 4: native windows through a per-conversation 9P executor

The window feature uses rio's existing filesystem, not the earlier keyboard
experiments. `guest/windows.c` is linked into the native chat client and forked
as a separate executor after conversation allocation. Its inherited `$wsys`
identifies the intended rio, including a nested instance. Attaching to that
service with `new -pid CHILD_PID` creates a real window with its own process
and note group. Geometry is optional and numeric. No tool accepts commands,
service names, executable paths, arbitrary mounts, or existing window targets.

The executor owns an exclusive ORDWR `/<id>/windows` fid on the existing agent
mount. It reads bounded packets, performs the operation, and writes a matching
random-token acknowledgment. Inference does not block this child process. A
successful acknowledgment requires a new `/dev/winid`, optional text write and
matching new-window readback, then successful exec of fixed `/bin/rc -i` (proved
by EOF on a close-on-exec readiness pipe). A model's assertion is insufficient.

Use the existing verified GuestFiles access for `window_show_file`. Debian sends
a UTF-8 snapshot of a regular authorized file, not a guest pathname that might
be redirected between validation and guest opening. This reuses mount identity,
descriptor-relative traversal and no-link protections without increasing the
writable scope. Writing the **new** window's `text` file displays the data; it
is deliberately not keyboard input. The original file is not edited. The
resulting terminal remains a normal interactive rio window under human control.

Do not carry control requests or acknowledgments in the model-writable workspace:
that would confuse data permissions with the authority to report successful
operations. Keep the channel in the host's synthetic 9P namespace and scoped to
one conversation. The existing service assumes a trusted local guest; the
exclusive executor fid and operation tokens are lifecycle/correlation checks,
not a new authentication boundary against other users of that trusted service.

The native client now needs `windows.c` as an installation asset. The guest
launcher compiles and links it with `client.c`; the host session opts in via
`--windows`. Standalone hosts must opt in explicitly. Codex does not advertise
window tools: its current one-shot final-text contract has no Nueve function-call
loop, and a separate command or MCP bridge was not added for this milestone.
The 9P channel itself has no Ollama/model-specific encoding.

### Exact test startup commands

Debian, preserving the existing servers and mounted workspace:

```sh
ollama list
python3 -m agentfs --backend ollama --port 5648 \
  --guest-root /home/ulises/projects/9agent/.runtime/guest \
  --guest-path /usr/glenda/nueve --windows --web-fetch
```

`ollama list` reported `qwen3:4b-instruct-2507-q4_K_M`. The updated server
rediscovered that installed identifier. In the user's target shell (`rc 23669`
was the historical label; do not assume that PID survives restart):

```rc
srv -n tcp!10.0.2.2!5648 nueve-m4 /n/nueve-m4
rc /n/nueve-m4/chat.rc tcp!10.0.2.2!5648
```

The native executor connected and was independently visible through
`/<id>/capabilities` as `windows.executor_connected: true`. No optional development
window export was needed; that old export was hung up at the start of this task.
No keyboard/mouse injection or manual window-creation command was used.

### First live failure: padded winid

The first host-submitted Qwen request through the mounted 9P conversation was:
`Open a new window. Use window_open and report the actual result.` The model
called the tool, but the guest rejected its window-ID parsing and returned an
error. Qwen reported failure; the attempt was **not** counted as successful live
validation. The original parser assumed a newline-terminated ID. Rio actually
formats `winid` as a padded numeric field (`Qwinid` in xfid.c). The fix tokenizes
that field, validates the single positive integer, and formats a canonical ID
for the acknowledgment. This is separate from model/tool dispatch, which worked.

The executor binary must be rebuilt after native code changes; reloading Python
alone cannot change a running guest process. The rebuild and installed-manual
collection commands supplied for the live retry were:

```rc
# Enter /quit in the client first, then run these in its shell:
cat /sys/man/1/rio /sys/man/4/rio > /usr/glenda/nueve/.nueve-rio-manuals
rc /n/nueve-m4/chat.rc tcp!10.0.2.2!5648
```

### Lifecycle and verification lessons

One pending request per conversation, four globally, five seconds per ack, and
the existing turn deadline/call budget bound the feature. Requests exist only in
server memory. Disconnect fails pending work; timeout invalidates the lease and
drops the operation. A delivered operation's outcome may be unknown: do not
retry it automatically. User cancellation retains Nueve's original semantics:
result abandonment, with model capacity held until worker cleanup. New terminals
have independent groups and can outlive normal chat exit. Human closing of a
created window needs no host window-registry update.

After any web operation, both window tools are blocked for that turn. A retrieved
page cannot cause UI operations any more than it can authorize guest writes.
Ask for a new explicit user turn instead. Keep these boundaries if adding an
adapter later; do not repurpose a window text display as command execution.

Automated checks use fake executors over real local 9P sockets: matching ack
required before success, malformed/stale acknowledgments, file snapshot readback
and unchanged originals, 64-KiB packet offsets, invalid geometry/paths, links and
binary/oversize files, disconnection and recovery, timeout/stale-work cleanup,
repeated operations, concurrent conversation isolation, global pending limits,
web isolation, disabled-server compatibility and inference capacity retention
through cancellation/deadlines. These do not validate actual rio rendering or
native C ABI/field formatting; live checks are necessary for those aspects.

Sources: installed `/sys/man/1/rio` and `/sys/man/4/rio` were collected and
inspected for the retry (23541 characters combined). Their documented `new`
attach and `-pid` behavior matches this implementation. Also consulted upstream [rio(1)](https://github.com/9front/9front/blob/front/sys/man/1/rio)
and [rio(4)](https://github.com/9front/9front/blob/front/sys/man/4/rio),
[xfid.c](https://github.com/9front/9front/blob/front/sys/src/cmd/rio/xfid.c)
(`xfidattach`, `Qwinid`, `Qtext`), and
[fsys.c](https://github.com/9front/9front/blob/front/sys/src/cmd/rio/fsys.c)
(service posting and attach). Upstream `front` links move; check the installed
files for version-specific differences. Final automated/live outcomes belong
in `VALIDATION.md`; the first failed attempt above is retained as evidence.

Automated outcome after final cleanup coverage: **107 tests passed**, including
16 new window tests, and `git diff --check` passed. The installed manuals were subsequently collected and inspected, and the user
confirmed that the rebuilt client starts its executor. Successful live
window/file-display/manual-interaction checks are recorded in `VALIDATION.md`. Do not turn the
first failed attempt or a fake-executor test into a claim of live acceptance.


### Successful live retry after rebuilding

The installed manuals were read and the user confirmed the client starts its
executor. A fresh conversation 2 then accepted these host-submitted requests:

```python
from tools.p9client import Client
c = Client(port=5648, timeout=135)
try:
    # Historical conversation 2: rediscover a fresh idle connected client first.
    print(c.ask("2", "Open a new window."))
    print(c.ask("2", "Show me /usr/glenda/nueve/guacamole_recipe.txt in a new window."))
finally:
    c.close()
```

Host tool logs showed `window_open ok=True` and `window_show_file ok=True`, so
matching native acknowledgments were received after creation/rc exec and, for
display, the new-window text comparison. The original recipe remained exactly
697 bytes, SHA-256
`d6eb8372240e18ce200884ed25319d7a5b9b3c3c6088d8ba898ccbbd750f15dc`, checked
through GuestFiles before/after. Both turns completed normally. These live Qwen
requests used 9P from Debian, not keyboard injection or text scraped from rio.
Human-visible/client-typed/manual-control confirmation was requested separately;
see the final status in `VALIDATION.md` before claiming that part is complete.


The user subsequently entered both natural-language requests through the rio
client and confirmed that both work, recipe contents and normal controls are
correct, and existing windows/chat still work. That is explicit human-reported
manual evidence; it is not an agent-observed screenshot or simulated mouse test.

### Large snapshots need scrolling during loading

Review of [rio wind.c](https://github.com/9front/9front/blob/front/sys/src/cmd/rio/wind.c)
(`winctl`, `WCwrite`) showed that console/text output can pause after filling a
non-scrolling window. The 697-byte recipe and a fake 64-KiB executor do not prove
that native multi-write loading is reliable. The guest executor therefore adds
`-scroll` when attaching a **new file-display window**, while `window_open` keeps
rio's ordinary default. This changes no existing window. Always keep the new
window's text readback comparison; an acknowledged write alone is not enough.
The final flag requires a native rebuild, just like the padded-winid parser fix.
A live full-size snapshot check was requested after this change; consult the
final validation entry before claiming the large-file path was exercised.


Final large-file result: after another native rebuild, conversation 3 successfully
used Qwen/window_show_file to display a 65536-byte fixture. Its `é` spans bytes
4095/4096, exercising partial UTF-8 writes as well as the viewport flow-control
case. Native text readback and rc exec acknowledged successfully; host source
readback matched SHA-256
`630f565d86aacc7bc27f433a781cf07d1046c83f5798ce0b21c9c1120af59edf`.
The temporary source `.nueve-m4-window-limit.txt` was removed through a pinned
workspace descriptor; the rendered window remained usable independently of the
source. The final full suite passed **107 tests**, and `git diff --check` passed.
Do not equate model-reported requested dimensions with measured rio geometry;
rio can clamp them. No separate nested-rio live test was performed; that targeting
is supported by the inherited service binding and the documented attach behavior.

## Milestone 5: control messages are not documents

### Prove the namespace and transport before changing model tools

The working tree began clean at `77dd466`. Existing document I/O opens read/write,
seeks, writes chunks, truncates, then reads back. That contract remains useful
for workspace files and is wrong for command devices. The unchanged FUSE bridge
also reopens writes ORDWR, chunks at 4096 bytes, and loops reads toward EOF.
Those are code observations, not assumptions about every native service.

An operator-only probe was placed temporarily in the verified workspace and run
from the target rio shell after exiting chat. Its exact guest rc body was:

```rc
#!/bin/rc
rfork n
if(! test -e /dev/wctl){
 echo 'Run this probe from the target rio shell.'
 exit rio
}
probe=/tmp/nueve-resource-probe.$pid
mkdir $probe
for(name in ctl status sourceid)
 echo -n > $probe/$name
mkdir $probe/windows
bind /dev/wctl $probe/ctl
bind /dev/wctl $probe/status
bind /dev/winid $probe/sourceid
bind /dev/wsys $probe/windows
echo 'Exporting the bound probe files over 9P; wait for the host checks.'
for(port in 5651 5652){
 <>[3]/net/tcp/clone {
  netdir=/net/tcp/^`{cat /fd/3}
  echo connect 10.0.2.2!$port >[1=3]
  if(! ~ $status '')
   exit $status
  exportfs -r $probe <$netdir/data >$netdir/data
 } &
}
wait
echo 'Probe exports finished.'
```

`rfork n` isolates the experiment's bindings from the parent shell. On Debian,
one temporary loopback listener accepted a direct `FileClient` connection on
5651; the unchanged FUSE bridge listened on 5652:

```sh
mkdir -p /tmp/nueve-resource-probe
python3 -m tools.guest_mount /tmp/nueve-resource-probe --listen-port 5652
```

The direct listener accepted a scoped guest-initiated socket and used:

```python
client = FileClient('', 0, '', sock=accepted_socket, timeout=5)
fid = client.opened('sourceid', 0)
print(client.read(fid, 0, 128))
client.clunk(fid)
fid = client.opened('status', 0)
print(client.read(fid, 0, 128))  # ONE read; do not wait for EOF
client.clunk(fid)
before = set(client.entries('windows'))
fid = client.opened('ctl', 1)  # OWRITE, not ORDWR/OTRUNC
print(client.write(fid, b'new -dx 420 -dy 220', 0))
client.clunk(fid)
after = set(client.entries('windows'))
```

Actual observations, not simulated:

- Bound `ctl` stat: mode 0600, length **0**, qpath 3. The connection and pinned
  fid identify the object; qpath alone is not globally unique.
- Source ID: `b'          5 '`. Source wctl returned **72 bytes** containing
  rectangle `(129,62)-(882,669)`, `current`, `visible`.
- Windows before: `1, 2, 3, 5, 10, 11`; after the single **19-byte** write,
  ID **12** appeared. This demonstrates a real native creation in that rio.
- Through FUSE, `sourceid.read_bytes()` returned **empty**, while direct 9P had
  returned the padded ID. `os.open(ctl, os.O_WRONLY)` followed by one
  `os.write(fd, b'new -dx 430 -dy 230')` returned 19, and ID **13** appeared.
  The bridge's status stat length was 0; one `os.read(fd, 128)` also returned
  **empty immediately**. This was not evidence that rio lacked status data.

Thus file binding into an ordinary exported directory **does work here**. The
native 9P operations preserve that namespace association. The document FUSE view
is insufficient for status, and its mode/chunk behavior is inappropriate for a
reusable control API. No hypothetical blocking second read was run: the installed
bridge's zero-length behavior already demonstrated the concrete problem.

The source wctl is local to window 5 for reads and ordinary local operations;
`new` creates a sibling in that rio, while `-id` addresses other windows. Reading
that local geometry is not proof of which new shell started, especially with
concurrent creators. Raw wctl can also run arbitrary commands and affect existing
windows. Therefore it is not exposed unrestricted to a model.

Afterward `fusermount3 -u /tmp/nueve-resource-probe` stopped only the temporary
bridge, both probe connections closed, and the fixed probe launcher was removed
through a pinned workspace descriptor. The process-private bindings expired;
ordinary `/tmp` placeholders may remain until guest reboot. Existing workspace
exports and services were not restarted. Probe-created windows remain ordinary
human-controlled rio windows, not a new persistent control service.

### Reuse the working executor behind an ordinary control filesystem

The host 9P server now provides `/<id>/resources/catalog` and per-resource
`ctl`, `status`, and `result` nodes. Control is a single bounded message write,
not a stored document. Both model bindings use ResourceClient and the same
9P file operations. The rio adapter accepts only a wctl-style `new` subset and
fixed `cat PATH` snapshot form, dispatching through the proven Milestone 4
executor. It does not forward arbitrary commands or reimplement window management.
`cat PATH` deliberately keeps the window interactive after displaying the verified
snapshot; it is an adapter form, not a claim of unrestricted wctl compatibility.

A separate read-only result file is necessary: a Twrite can acknowledge receipt
without proving an effect, and reading the control file back is not meaningful.
Each backend call uses a private connection for write/result correlation.
Connection-local results cannot be overwritten by another connection's operation;
failed writes replace older successful connection-local results. Shared external
connections must serialize write/result pairs. The host status record labels
`guest_effect`/`confirmed: true` versus `receipt_only`/`confirmed: false`.

For another service, trusted host JSON declares a scoped loopback 9P export,
control/status node paths, a bounded literal command allowlist, and byte limits.
Native ResourceConnection pins unopened fids, clones them per access, opens
OWRITE, and sends exactly one complete Twrite within the negotiated iounit. It
never seeks, truncates, completes a short write with a second command, or reads
control back. Status is one separately requested bounded read even when stat
length is zero. Data length/possible truncation are explicit. Lost connections
are latched rather than silently reconnecting onto a replacement object or an
ordinary Debian pathname. The source's response text cannot declare permissions
or promote its own confirmation. Manifests inside model-writable guest files
are rejected; they are host configuration, not a model registration mechanism.

The generic orchestration has no audio/network/window-specific dispatch cases.
Adding another declared native service changes namespace/configuration and
metadata, not the resource tool loop. It does not make the document workspace
wider or expose the guest's whole `/dev` tree. The default session uses
`--resources-rio`; `--windows` still offers the old functions when requested.

### Codex is a binding, not another resource implementation

The locally installed CLI reported **0.163.0**. `codex exec --help` and current
[official Codex MCP configuration](https://developers.openai.com/codex/mcp/)
were checked before selecting flags. The adapter uses invocation-local `-c`
settings for an absolute isolated-Python STDIO server, with only the three generic
resource tools. MCP/plugin tables are cleared before the owned configuration is
added, preventing project declarations from supplying extra server/environment
settings. User account configuration is not written. Sandbox, cwd, one-shot JSON
history, deadline/output bounds and descendant reaping remain unchanged.

The MCP helper is a small binding to ResourceClient, which performs the same
control/result/status 9P operations as Qwen. It has no alternate guest semantics,
HTTP listener, cloud provider, or shell endpoint. STDIO messages follow the
[MCP transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports):
UTF-8 JSON-RPC delimited by newlines, no diagnostic text on protocol stdout.
A fake Codex executable launched the actual helper, discovered resources, wrote
`new`, waited for a fake guest's effect acknowledgment, and returned the confirmed
window ID. That is real subprocess/MCP/9P integration with fake inference, not a
claim that paid/credentialed Codex inference was run.

### First live model failure: capability denial before discovery

The first resource-only Qwen server on 5653 reported a live available rio
resource and offered no `window_*` functions. The natural-language open/show
requests nevertheless returned denials. No resource tool calls occurred and
runtime status stayed `sequence: 0, state: idle`: **no effect was claimed**.
The system text still emphasized disabled legacy window functions. Removing that
misleading negative statement and instructing discovery before capability denials
fixes the mechanism description without bypassing runtime checks or adding a
window-specific AI tool. A corrected server on 5655 was prepared for a fresh
conversation; final automated/live results are recorded in `VALIDATION.md`.

On 5655, generic discovery-first instructions alone still produced denials for
plain open/show requests, without tool calls. An explicit request to use
`resource_list` succeeded through `resource_write`: native acknowledgment
confirmed window 14. The transport/executor was therefore working; the small
model was not associating generic discovery with the requested operation.
The final implementation includes the trusted per-conversation resource catalog
in system instructions as well as exposing it through discovery. This is generic
capability information from the registry, not a special window function or a
model-authored authority declaration. Apply this lesson when replacing a
specific function name with generic filesystem I/O: describe available resources
up front, then require runtime results before claiming effects.

The 5657 plain-request retry reached `resource_write` but produced an unsupported
command: the runtime returned the fixed-display-form validation error, sequence
1/error/confirmed=false, before any guest dispatch. Qwen incorrectly generalized
that error into a missing capability. Merely listing a grammar such as
`new [-dx WIDTH] [-dy HEIGHT]` was insufficient for this model. The catalog now
includes literal examples and explicitly says `new` already opens an interactive
shell, without appending a program name. Validation errors give the valid forms
and distinguish rejection before dispatch from an unknown delivered outcome.
The parser and guest authority were not broadened. No uncertain operation was
automatically repeated. The recipe remained 697 bytes with its prior SHA-256.

Final live retry (5659) used these commands:

```sh
python3 -m agentfs --backend ollama --enable-backend codex --port 5659 \
  --guest-root /home/ulises/projects/9agent/.runtime/guest \
  --guest-path /usr/glenda/nueve --resources-rio --web-fetch
```

```rc
srv -n tcp!10.0.2.2!5659 nueve-m5d /n/nueve-m5d
rc /n/nueve-m5d/chat.rc tcp!10.0.2.2!5659
```

With the native executor connected, the host diagnostic was:

```python
from tools.p9client import Client
c = Client(port=5659, timeout=150)
for prompt in ('Open a new window.',
               'Show me guacamole_recipe.txt in another window.'):
    print(c.ask('1', prompt))
    print(c.get('1/resources/rio/status').decode())
    print(c.get('1/status').decode())
c.close()
```

Both plain requests succeeded through generic `resource_write`, with no
`window_*` functions offered. Native acknowledgments reported windows 15 and
16, respectively; both statuses were done/confirmed=true/guest_effect, with
3 and 46 accepted command bytes. The second turn also used `guest_read`.
GuestFiles independently read the recipe before/after (697 bytes, unchanged
SHA-256 `d6eb8372240e18ce200884ed25319d7a5b9b3c3c6088d8ba898ccbbd750f15dc`).
The guest executor's text comparison and close-on-exec acknowledgment establish
the requested display and shell effect; assistant prose alone does not. Exact
runtime sources are `RioResource.write`/`ResourceScope._perform` in
`agentfs/resources.py`, `WindowTools.execute` in `agentfs/windows.py`, and
the unchanged native worker in `guest/windows.c`. The catalog and examples are
configuration data; adding another already-exposed native resource uses a host
manifest rather than another model-specific orchestration branch.

The following native-client check exposed a distinct failure: the user reported
success prose but no windows. Host state showed chat sequence 4 while resource
sequence remained 2/window 16; no new tool calls were logged. Prior successful
assistant replies had become examples that Qwen could repeat without execution.
Do not label host-submitted success as complete native-client validation.
The final instructions explicitly require a fresh write on every new action
request, including identical repeats. Qwen output also carries a host-generated
current-turn record: actual control-write results, or a leading no-write notice.
It does not infer fresh work from past confirmations or the latest shared status.
A regression supplies an old successful turn followed by success prose without
a tool call and verifies the runtime says no control write occurred. This lesson
applies to state-changing tools in multi-turn conversations: operation evidence
must be turn-local, even when a model emits plausible repeated confirmations.

The first turn-local-record revision (5661) exposed another trap: Qwen could
copy the host record itself from earlier assistant history. User requests
advanced chat to sequence 3, but native resource state remained sequence 1 /
window 17. The leading host no-write notice was accurate; copied IDs/records in
assistant prose were not. Final rendering puts host evidence first, labels the
assistant section, and uses `RenderedReply.history_text` in `agentfs/backends.py`
and `Agent._complete` in `agentfs/protocol.py` to keep host evidence out of
assistant history. A no-mutation draft receives at most one explicit runtime
check within existing reply/deadline limits. Any attempted mutation disables
this correction; a delivered/failed operation is never retried by it.

Before asking for another reconnect, a host-only diagnostic used real installed
Qwen and the production 9P service with the fake executor from
`tests/test_resources.py:ResourceWireTests`. Two open and two show requests all
produced simulated effects; IDs 101–104 were test acknowledgments, not guest
windows. Model logs showed initial copied drafts on the repeats, followed by
actual writes after the runtime check. The temporary diagnostic command was
`python3 -u /tmp/nueve-m5-qwen-simulation.py`; its log was
`/tmp/nueve-m5-qwen-simulation.log`. The reproducible credential-free regression
counterparts are `test_repeated_request_cannot_reuse_past_confirmation_as_runtime_evidence`
and `test_bounded_runtime_check_can_correct_a_no_tool_draft`; the whole suite
finished **130 tests, no skips**. Tests do not require the temporary diagnostic.

Final real-guest startup used the same host command above with `--port 5663`,
and these guest commands (operator reconnect only):

```rc
srv -n tcp!10.0.2.2!5663 nueve-m5f /n/nueve-m5f
rc /n/nueve-m5f/chat.rc tcp!10.0.2.2!5663
```

The host queried the filesystem for executor availability, then used
`Client(port=5663).ask('1', prompt)` and separate status reads, as in the diagnostic
above. Two identical open requests created **18** and **19**; the first recipe
display created **20**, all done/confirmed/guest_effect. The extra repeated
display was declined: no tool write, resource sequence stayed 3, host no-write
notice. The four-effect assertion in `/tmp/nueve-m5-final-live.py` therefore
failed on its fourth turn; this is remaining model variability, not four passing
guest effects. Do not invent a capacity failure from Qwen's prose: no runtime
tool error supported its budget explanation. The original recipe was separately
verified unchanged. Full evidence is in `VALIDATION.md`.

This also establishes when human confirmation is unnecessary: filesystem
operation counters, matching native acknowledgments and snapshot readback can
verify effects directly. Reconnecting a client after host code changes still
requires its namespace-local launcher; do not turn that need into repeated
requests for manual result inspection. Manual controls were verified in M4,
not re-claimed for this revision. Earlier empty owned M5 test services were
stopped; the final 5663 service and native windows were left available.

Sources for the namespace decision: installed rio manuals examined in Milestone
4, current upstream [bind(1)](https://github.com/9front/9front/blob/front/sys/man/1/bind),
[exportfs(4)](https://github.com/9front/9front/blob/front/sys/man/4/exportfs),
and [rio(4)](https://github.com/9front/9front/blob/front/sys/man/4/rio), plus the
actual guest/FUSE experiment above. Moving upstream links are explanations, not
proof of the installed kernel revision. Apply these lessons to explicitly scoped
control/status services; streaming subscriptions, arbitrary commands and generic
GUI frameworks remain outside this implementation.

## Experimental workflow policy — 2026-10-23

The previous loop had a real one-way guard: **after a web call**, file mutations,
legacy window tools and generic resource writes were blocked. It never forbade
web fetching after file operations or composition of original text/ASCII art.
Those broader claims were model inventions. Sources: the former branches in
`Ollama.chat` (`agentfs/backends.py`), and the old web/window/resource instruction
strings. Do not explain a refusal as a runtime limit without checking the actual
tool result and host configuration.

`agentfs/policy.py` now owns frozen policy/budget values. Standalone startup stays
strict/standard; `tools.session` selects experimental/development. The latter
permits requested post-web file/resource/window effects with one host warning,
under current-request intent/path checks and the original lower-level boundaries.
Named file targets constrain edits and displays; a general save creates new files
only. Literal output directories constrain new output to that directory. Pages
and guest files do not supply policy or intent. This is a conservative English
request/path check, not semantic authorization proof or injection immunity.
Instructions may still misread ambiguous wording or misuse an already authorized
scope. Regression fixtures explicitly cover unrelated named-file mutations,
research-only requests and attempted policy changes.

Exact strict/development comparison commands (with the existing verified mount):

```sh
python3 -m agentfs --backend ollama --port 5665 --resources-rio --web-fetch \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve \
  --policy experimental --budget-preset development
# For a separate comparison run on an unused port:
python3 -m agentfs --backend ollama --port 5667 --resources-rio --web-fetch \
  --guest-root "$PWD/.runtime/guest" --guest-path /usr/glenda/nueve \
  --policy strict --budget-preset standard
```

The second command is a reproduction example, not a claim that a strict live
comparison server was run. Budget and policy presets are independent. Development
uses 48 calls, 24 model replies, 4096 generated tokens, 16K context and the existing
120-second deadline. Host overrides remain finite. Codex counts resource MCP
calls; its internal native calls/tokens remain unobserved, bounded by the existing
one-shot process deadline/output limits rather than an invented native-call cap.

`TurnReport` supplies payload-free current-turn evidence in capabilities.runtime:
verified writes, confirmed resource effects, failed/unknown/running operations,
warnings and unfinished batches. Experimental rendering keeps notices separate
from assistant history. On cancellation the worker may finish already accepted
effects; the report can update, but the abandoned answer does not become a new
success. An unknown mutation stops further mutations in that turn. Native Codex
resource operations retain their existing filesystem result/status records;
per-turn Codex effects and native CLI file effects are explicitly unobserved.
A mutable per-conversation collector could misattribute an older cancelled
worker's effects to a newer invocation, so it is not used. The MCP helper latches
uncertain writes per invocation. `WindowTools.execute` attaches SHA-256/byte evidence
for the exact show snapshot only after its existing native text-readback/exec
acknowledgment; comparing a later pathname alone would not identify that snapshot.

Automated fake-inference workflows use real local 9P and the existing fake guest
executor in `tests/test_policy.py`. A 20-tool search/fetch/read/save/display fixture
exceeds the former 16-call budget and completes inside the development budget.
Tests also cover strict rejection, ASCII composition without tools, mount loss,
deadline/cancellation capacity, unknown outcomes, budget exhaustion and MCP budget
propagation. Run `python3 -m unittest discover -s tests -v` and
`git diff --check`; final counts/evidence are in `VALIDATION.md`.

Real-Qwen preflight used an isolated temporary local workspace and a fake guest:
`python3 -u /tmp/nueve-policy-qwen-simulation.py`. Initial cat requests with 32K
context failed after a directory creation. The captured Ollama response was:

```text
llama-server returned invalid tool call arguments for "guest_write": unexpected end of JSON input
```

This was HTTP 500 from generated tool arguments, not Nueve denying ASCII art,
not evidence that file writing was forbidden, and not proof of out-of-memory.
The completed mkdir and unfinished workflow were reported accurately. No guest
files/windows were involved. A smaller ASCII-star preflight with 16K context
performed mkdir/write/read/show; its first diagnostic assumed a root-level file,
but Qwen chose `art/art.txt`. That assumption failed despite actual simulated
display. The corrected checker read the verified path from the runtime record
and compared its bytes to the fake executor's snapshot:
`python3 -u /tmp/nueve-policy-qwen-simulation-4.py` succeeded with 83 ASCII bytes,
SHA-256 `3dba6f2457f2248d73511fa012a8b96c62f9e7f662fb8a3f590f05c68b08b2da`.
ID 101 was a **fake** acknowledgment. Both the prompt and context changed, so do
not attribute the recovery solely to context size. The preset retains the known
16K context; callers can explicitly choose larger contexts supported by their host.

A second rio conversation can coexist with the old one; no `/quit` is required
in the original client. The user started the experimental client using:

```rc
srv -n tcp!10.0.2.2!5665 nueve-policy /n/nueve-policy
rc /n/nueve-policy/chat.rc tcp!10.0.2.2!5665
```

This only reconnects the namespace-local executor. Filesystem queries independently
confirmed conversation 1, experimental policy, 48/24/4096/16384 limits, public
fetch enabled, search disabled and the rio executor available. The operator was
asked to enter the ASCII workflow in that client. Subsequent observed effects
are recorded separately in `VALIDATION.md`; startup alone is not a passed workflow.

The bounded native-console observation found no submitted turn, so live prompts
were subsequently host-submitted through `Client(port=5665).ask('1', prompt)`.
Record that distinction: connected rio executor does not mean a question was
typed into the console. The first star workflow saved 272 ASCII bytes and got
window 31, but its file included literal `\\n` sequences. Do not universally
unescape `guest_write` strings: that would corrupt intentional code/JSON. Also,
`guest_write` already reads and compares bytes; a verifier requiring a separate
`guest_read` can falsely reject a correctly read-back write.

Independent exact-file display verification used the ordinary resource client:

```python
import time
from agentfs.resources import ResourceClient
result = ResourceClient(('127.0.0.1', 5665), '1').call(
    'resource_write', {'path': 'resources/rio/ctl',
                       'message': "new cat '/usr/glenda/nueve/policy-pattern.txt'"},
    time.monotonic() + 8)
```

That command followed a new model request to generate a small diamond using only
asterisks, spaces and actual line breaks, save the absolute path without
overwriting, read it and display it. Qwen's runtime recorded verified write,
explicit read and confirmed native window **33**. Pinned GuestFiles independently
read **43 bytes/five lines**, SHA-256
`b2411c67603bd89e28bd017cb05dd3bb97ea48d5a9f28243d70b0c9b3f3f4a57`.
The separate known control command produced **34**, with unchanged source bytes.
The initial star's independent display was **32**. Temporary host diagnostics
were `/tmp/nueve-policy-submit-live.py`, `/tmp/nueve-policy-live-verified.log`,
and `/tmp/nueve-policy-pattern-live.py`/`.log`; durable reproductions are the
startup/control commands here and fixture regressions in the repository.
No live Brave or paid Codex call was used. Manual controls were not re-claimed.

The 5665 process did not hot-reload final host-only digest-reporting and minor
guard refinements; their evidence is automated, not live. The independent
display checks above use known commands plus the unchanged C text-readback/exec
contract, not nonexistent digest fields. Keep active conversations alive; apply
all code changes by restarting the host and reconnecting when the user is ready.
Known atomic create collisions are failures, not uncertain writes: treating an
existing directory as unknown would unnecessarily stop ordinary follow-up work.
Actual short writes, mount loss and lost/timeout acknowledgments remain uncertain
and must never trigger an automatic mutation retry.

## 2026-10-24: Gerard formatting and a native working indicator

### Mechanism and source inspection

A rio console is not an ANSI terminal. Gerard does not attempt carriage-return,
backspace, transcript-replacement or keystroke animation. Questions/commands stay
in the original console; a separate native libdraw/libevent response surface
redraws its own fixed header. Code/ASCII uses fixed-width text; raw response bytes
are retained separately and never changed by Markdown styling.

Installed manuals were collected by the operator through the existing authorized
workspace (26457 bytes), then inspected through pinned GuestFiles:

```rc
cat /sys/man/2/event /sys/man/2/graphics /sys/man/2/window > /usr/glenda/nueve/gerard-draw-manuals.txt
```

Relevant upstream sources, also inspected, are the 9front
[`event(2)` manual](https://github.com/9front/9front/blob/front/sys/man/2/event),
[`graphics(2)` manual](https://github.com/9front/9front/blob/front/sys/man/2/graphics),
[`newwindow.c`](https://github.com/9front/9front/blob/front/sys/src/libdraw/newwindow.c),
[`event.c`](https://github.com/9front/9front/blob/front/sys/src/libdraw/event.c), and
[`keyboard.h`](https://github.com/9front/9front/blob/front/sys/include/keyboard.h).
`newwindow` attaches through inherited `$wsys` with its own namespace;
`initdraw`/`getwindow` connect/reconnect drawing; `einit` opens the new window's
console/mouse; `etimer` provides a repeating millisecond event with no accumulating
timer backlog. The existing window executor forks **before** the response view,
so the latter cannot retarget the executor into its own newly created window.

The input process still reads the existing response file to EOF. It writes raw
`response.N` files in its private build directory, then publishes a complete
local `N Done` record; error text uses `error.N`/`N Error`. The viewer accepts only
complete, known sequence/state records and polls this local UI state every 450 ms.
It does not poll the remote transcript, change history or send animation through
window requests. A state publication failure closes the view instead of leaving
a misleading busy indicator. Parent/viewer exit cleanup and ordinary console
fallback remain independent of the host's bounded worker/cancellation accounting.

### Reproduction and evidence boundaries

Normal build (after restarting a host with the new read-only asset table):

```rc
rc /n/agent/chat.rc tcp!10.0.2.2!5645
# Console-only compatibility:
rc /n/agent/chat.rc tcp!10.0.2.2!5645 console
```

An isolated test server was started from the repository with
`python3 /tmp/nueve-gerard-preview.py`, listening on 5667. Its `preview` backend
waits four seconds and returns a fixed Markdown/UTF-8/HTML/code/cat/99-line scroll
fixture; `fail` raises an intentional backend error; `slow` exceeds its 12-second
protocol deadline. It also registers the installed local Qwen and the existing
scoped rio resource. This temporary diagnostic is not a production provider or
new committed feature. The operator built it in a spare rio shell:

```rc
srv -n tcp!10.0.2.2!5667 gerard-preview /n/gerard-preview
rc /n/gerard-preview/chat.rc tcp!10.0.2.2!5667
```

The operator reported the build looked fine, then clarified they could not type
into the response window. The response surface is intentionally read-only;
questions must go into `you>` in the original console. A permanent header hint
was added after that usability finding. The operator then explicitly confirmed:
“got it, animation works.” Filesystem inspection independently showed preview
conversation 1, request `1 done`, and a connected namespace resource. Those checks
prove native compilation/connection and user-observed animation; they do not by
themselves prove all styling, copy, scrolling, failure or cancellation appearances.
Final verification details belong in `VALIDATION.md`.

A new client source asset table must not collide with `/backends`' existing QID 8.
The new files use QIDs starting at 16, preserving the original five asset QIDs.
Setup reuse checks **all** current assets, not just unchanged `start.rc`: an old
server's static path table could otherwise return the new launcher yet reject its
new parser/viewer files. Only the already identified local setup process may be
upgraded; unrelated listeners and active combined servers remain untouched.

Automated reproduction uses the actual portable guest C parser/state machine,
plus the actual surface writer with POSIX syscall shims (not a second Python
implementation). Tests cover immutable originals, raw byte snapshots, terminal
states, partial/stale records, UTF-8, malformed markup, code spacing and limits:

```sh
python3 -m unittest discover -s tests -p test_gerard.py -v
python3 -m unittest discover -s tests -v
git diff --check
```

Use these lessons when extending drawn client surfaces: label where input goes,
keep raw content independent, distinguish UI lifecycle from inference lifecycle,
and require human visual evidence for appearance. A matching protocol result is
still insufficient evidence that a drawn page or animation looks correct.

Final live retry: the user rebuilt from the same isolated server, sent the
formatting fixture, then `/reset`, `/backend ollama`, and
`Show me guacamole_recipe.txt in a new window.` They confirmed readability,
spacing, scrolling and the new file window. The initially reported missing later
response was explicitly retracted; no root cause was inferred. Filesystem query
of conversation 2 showed request `3 done` and retained rio operation sequence 1,
confirmed native window 8, displayed 697 bytes with SHA-256
`d6eb8372240e18ce200884ed25319d7a5b9b3c3c6088d8ba898ccbbd750f15dc`, matching
pinned source readback. The latest turn had no resource writes: the old result is
proof of that earlier display, not fresh evidence for request 3. A consecutive
snapshot regression was added. Copy/raw and all terminal-state appearances were
not separately human-validated; keep their automated evidence distinct.

## 2026-10-24: a native Gerard workspace and subsequent guest processes

### Mechanism and applicable sources

Use this when launching programs in a **new, explicitly selected** Gerard guest
workspace. It does not change the earlier lesson about using an existing shell:
`window` creates/launches a process; it does not feed an existing shell commands.
The successful composition is a new outer window running nested rio, whose init
records its actual `$wsys`. The frontend and executor then use that exact service.
This is a coordinated-window prototype, not embedded pane composition.

Installed sources were inspected through a separate read-only scoped export:
`/sys/man/1/rio`, `/sys/man/4/rio`, `/sys/man/2/fork`, `/sys/man/2/bind`,
`/sys/man/1/chdev`, `/sys/man/3/cons`, `/sys/man/6/namespace`, exec/wait/graphics;
`/sys/src/cmd/rio/{rio,fsys,wctl,xfid,util}.c`, kernel
`sysproc.c`, `chan.c`, `pgrp.c`, `devproc.c`, `devcons.c`, libc `getpid.c`,
libauth `newns.c`, and installed `/rc/bin/window`. Online source references:
[9front rio](https://git.9front.org/plan9front/plan9front/HEAD/sys/src/cmd/rio/f.html),
[kernel port](https://git.9front.org/plan9front/plan9front/HEAD/sys/src/9/port/f.html),
[manual tree](https://git.9front.org/plan9front/plan9front/HEAD/sys/man/f.html).
`/sys/man/1/window`, `/sys/man/2/rfork` and `/sys/man/2/namespace` did **not**
exist here; `window` is in rio(1), rfork in fork(2), namespace syscalls in bind(2).

The operator started `.gerard-man-export.rc` (outside model tools). It used
`srvfs -R` for manuals/source, bound those providers in `.gerard-inspect`, and
exported only that scoped tree to the inspection bridge. Killing Gerard did not
stop this export. The Linux inspection mount was `.runtime/inspect`; an attempted
create under its manual tree failed. These were independent of chat/inference.

### Experiments, failures and corrections

| Experiment | Observation and correction |
| --- | --- |
| `window -m -dx 900 -dy 650 rio -i 'echo $wsys > /usr/glenda/nueve/.gerard-inner-wsys; window -m rc'` then `echo manual-native-proof; stats` in the inner shell | Human confirmed keyboard/mouse, stats and resizing. Inner `/srv/rio.glenda.3062` differed from outer `.338`; these are historical observations only. |
| RFCNAMEG vs RFNOMNT | A clean mount table plus cropped providers worked. RFNOMNT blocks needed GUI mounts and retains special device exceptions; it was not used as the boundary. Native one-way `chdev & \|deM` supplies raw-driver restrictions after mounting. |
| Writable providers mounted without MCREATE | Guest create/env writes failed. Add MCREATE at writable mount/env boundaries; read-only exportfs still denies writes. Fail startup on preflight errors. |
| Creating `/dev/null` after draw/device union | Creation selected the wrong server. Make/pin the placeholder before overlaying device directories. |
| `putenv("path", ". /bin")` | A scalar is not an rc list: commands were not found and one test created an empty file. Use `/bin`; invoke local programs with `./program`. An empty created file is a partial effect, not a successful workflow. |
| Nested launch copied `/bin/rc` | That pathname can be the outer Gerard gate. Preserve the actual real interpreter through `GERARD_REALRC` and frontend startup before copying it. |
| Gate dispatched only argv0 `rc` | Installed `window` is an rc script and #! preserves script argv0. Route interpreter/script invocation through the gate; only explicit workspace executable roles bypass it. |
| Completion acknowledgment cleared an unrelated partial request | Repeated native requests could re-execute a stale packet. Only the matching launch/cancel acknowledgment invalidates that packet; unsolicited terminal events do not. Native duplicate-token guard and real-wire regression added. Never retry an uncertain earlier effect. |
| Proc args ownership checked as bare command text | Native proc args include `[gerard-job TOKEN]`; match the actual suffix before sending worker cancellation. |
| Automatic launch before selected profile was usable | Add a scratch-create/remove plus `whatis rc` preflight before readiness. Hide preflight stdout from rio drawing. |
| Assumed `/sys/man/1/stats` | Missing; discover the actual `/sys/man/8/stats` section using `for(page in /sys/man/*/stats) { echo $page; sed -n 1,18p $page }`. |
| Direct isolated supervisor launch inside a 15-second captured job | Did not become ready before its supervised deadline; no successful workspace was claimed. A separate native client launched through the proven chat launcher provided the lifecycle test. No uncertain operation was automatically resubmitted. |

### Reproducible native verification

With a host configured for bounded mode, `/dev/osversion:read` and
`/srv/gerard-man-ro:/n/manuals:read`, submit the following rc command strings as
JSON `run` operations on the discovered `resources/workspace/ctl`, inspect the
returned job ID via JSON `status`, and independently read workspace files over
the existing pinned bridge. Each command gets a fresh selected namespace.

```rc
pwd; echo bounded-proof > gerard-bounded-final.txt; cat gerard-bounded-final.txt; cat /dev/osversion; ls /n/manuals/1/rio
ls '#c/kmesg' '#s' '#p' '#/'
echo denied-proof > /bin/.gerard-denial
echo denied-proof > /n/manuals/.gerard-denial
cat /dev/sysname > /dev/sysname
unmount /; ls /usr/glenda/nueve; ls '#s' '#/'
pwd; cat gerard-bounded-final.txt; cat /n/manuals/1/rio
echo one >> gerard-repeat-final.txt
echo two >> gerard-repeat-final.txt
cat gerard-repeat-final.txt
```

The first command succeeded; forbidden drivers and creates were denied. Readonly
sysname rejected even writing its original value. Unmounting the child root
removed its programs/env, rather than revealing the original root; the next
command got the selected environment again. Large manual output was explicitly
truncated to 1024 captured bytes. Independent pinned reads returned
`bounded-proof\n` and exactly `one\ntwo\n`. One test-helper used a nonexistent
Python `GuestFiles.read`; the corrected independent verification used
`execute('guest_read', {'path': ...})`, without rerunning mutations.

`run` of `sleep 5` with `seconds:1` reported timedout; `sleep 30` followed by
explicit job cancel first reported cancel_requested, then cancelled. Both PID
6319 and 6323 were absent on independent full-guest `/proc` inspection, and
bounded workspace reservations returned to zero. Full guest `ls '#c/kmesg'`
succeeded where bounded denied it.

A generic window-mode command
`echo Gerard-native-clock-test > /dev/label; clock` launched process 6333,
window 3 in actual `/srv/rio.glenda.6092`, workspace `71b82074…`. Independent
`grep rio.glenda.6092 /proc/6333/ns` showed its exact inner mount. The user
confirmed **clock, shell, input and resizing work**. The earlier full-mode stats
launch had placement evidence but only an “I assume” visual answer; do not count
that as visual confirmation. The integrated bounded clock is the visual proof.

Both real Qwen and Codex independently executed guest rc create/read pipelines
in the same full-guest workspace `614fd758…`/rio `.5399`, resetting between model
switches. Host-submitted 9P turns, not human-typed questions, drove these checks.
Pinned reads verified `ollama-guest-proof\n` and `codex-guest-proof\n`; see
VALIDATION.md. No Debian shell stood in for guest execution.

A separate native lifecycle client (workspace `d7b6c6ee…`, rio `.6400`, container
17) launched sleep PID6537. Closing only its conversation removed that process
but kept `/srv/rio.glenda.6400`. Explicitly deleting that owned container through
its parent rio then removed both that service and its projection root service.
The user's working bounded desktop was left intact. IDs are evidence, never
future cleanup targets; rediscover exact ownership before deleting anything.

### Limits to carry forward

Rio(4) says draw multiplexes itself; rio does not isolate it. Preserve native
behavior and state this limit. A wsys service is not an execution API: our native
executor forks/execs rc, while window mode supplies the window namespace.
Supervised note-group limits do not cover deliberately detached/new-rio-owned
applications, and do not impose a disk quota. Unknown disconnected work retains
host capacity; restart does not prove its processes died. Human rio remains on
chat exit. Do not silently recreate it, expand host permissions or infer task
success from launch, exit, model prose or successful protocol writes alone.

Final frontend compile lesson: a `srv` mounted in one captured command's private
namespace does not exist in the next. Do not assume that `/n` mount persists;
use the selected profile or expose an explicit service. For the last native
source check, pinned GuestFiles installed `.gerard-final-workspace-client.c` and
read it back exactly. The copied build source had inherited read-only permissions.
The successful command was:

```rc
chmod u+w /tmp/gerard.6062/workspace-client.c && cp /usr/glenda/nueve/.gerard-final-workspace-client.c /tmp/gerard.6062/workspace-client.c && cd /tmp/gerard.6062 && 6c workspace-client.c
```

A prior failed copy followed by an old-source compilation was not counted as
final-source verification. Use conditional chaining and check the terminal job's
stderr/exit status, not only the last command or launch receipt. Build directory
6062 is historical, not a future configuration value.

## 2026-10-24: general execution mistaken for a command allowlist

The native client showed Qwen refusing `window winwatch` as unauthorized, with
`Runtime: []`. The active 5681 conversation's host-owned workspace record was
ready (bounded, dc248950…, actual rio .7271); its request bytes were exactly
`run the command 'window winwatch'`. This was a model refusal before dispatch,
not a guest/runtime rejection. The user later reported successfully persuading
it to run the window, while it continued inventing restrictions.

Presentation problems: `Ollama.capabilities()` still declared `shell: false`
without distinguishing guest vs host, the legacy `RioResource.describe()` said
“No arbitrary command runs” without clearly scoping that to its own endpoint,
and the workspace catalog described formats with placeholders rather than full
control examples. A 4B model treated those formats as allowed program names.

Corrections in `agentfs/{backends,protocol,resources,workspace}.py`: derive
per-session guest-shell availability from readiness, keep host shell false,
scope legacy restrictions locally, state general rc authority, and publish exact
JSON examples through the existing shared resource interface. The existing
one-shot no-action reminder repeats this trusted information, never performs a
command itself and never retries a delivered/uncertain operation. Guest paths,
mount pins, strict/experimental policy, output/deadline/capacity and credentials
are unchanged. No `workspace.run` function or per-application tool was introduced.

Evidence and limitations:

- Host-submitted `python3 /tmp/gerard-exec.py 5681 2 'window winwatch'` returned
  launcher job 08f7fb85…, exited with empty successful status and no diagnostics.
  That alone was not proof of a graphical effect. The old full-mode inspection
  executor was unavailable; no broad namespace access was added to repair it.
  The user's successful-window report is separate visual evidence.
- `ollama list` identified `qwen3:4b-instruct-2507-q4_K_M`. A tool-choice probe
  supplied the real shared prompt/schema plus a simulated ready namespace and
  stale assistant refusal. The first prompt-only clarification still refused
  after `resource_list`. Do not count that as a successful fix.
- After exact control examples and the authority reminder, the same local-model
  probe chose `resource_write` with path `/1/resources/workspace/ctl` and message
  `{"op":"run","command":"window winwatch","mode":"capture"}`. The harness
  intercepted effects: no guest command, window or file mutation was dispatched.
  This establishes a tool decision, not completed guest execution or universal
  model reliability. No paid inference was used.
- Regressions run with `python3 -m unittest discover -s tests -v` cover real 9P
  forwarding of the literal command, accurate ready/disconnected/disabled
  metadata, scoped legacy guidance, delivered Ollama/fake-Codex instructions,
  and the existing bounded reminder recovering from a stale false refusal with
  exactly one delivered command. Never rewrite earlier history as if it had
  contained correct evidence. Restart the host to load changed instructions;
  do not silently kill active clients to achieve that.

Apply this lesson when the model confuses document/control-format restrictions
with general configured execution. Inspect actual runtime records first. Missing
programs/devices and real namespace failures remain possible; neither prompts
nor a successful launcher establish an application's state.

## 2026-10-24: networking as a Gerard workspace startup choice

The user clarified that the desired capability was guest networking in Gerard,
not an exposed alternate network directory or another host-only recipe. They
selected **“Choose networking when opening a new workspace.”** Accordingly the
client asks `Workspace networking [off/on] (default off):` before launching rio.
`/network` reports the fixed selection; it does not hot-modify existing processes.

Host policy allows optional selection or disables it. A per-conversation network
file accepts exact on/off before startup. Reading workspace-config freezes the
selection before native code consumes it, rather than waiting for later executor
registration. Guest tool calls cannot change the setting. Reset/backend switches
retain it; networking-off remains the default. Full guest mode inherits networking.

Native mechanism: use the launching guest's configured `/net` including `/net/cs`
and any mounted DNS service, plus `/net.alt` if present. No per-command binds or
IP reconfiguration are performed. Each workspace owns its scoped srvfs providers;
its native gate reapplies those mounts to human shells and agent commands.
Missing `/net/tcp/clone` or `/net/cs` fails startup instead of reporting working
networking. Guest networking reaches the guest identity's private/public
addresses and control files; the host web-fetch destination filter does not
apply to arbitrary guest programs. Do not describe this as public-only access.

Important exception to exporting files blindly: installed `/sys/man/3/tls`
documents `/net/tls/*/ctl` command `fd open-fd vers`. That integer refers to the
caller's descriptor table. Proxying it through exportfs would use the server's
fds, which is incorrect. Setup excludes `^/tls($|/)` with srvfs `-P` and native
namespace code binds local `#a` at `/net` (and `/net.alt` when present) before raw
driver restrictions. Native TLS keeps correct fd semantics without adding raw
network-driver reopening. Installed `/sys/man/4/exportfs`, `/sys/man/3/ip`,
`/sys/man/8/ndb`, `/sys/man/8/ipconfig`, `/sys/man/1/hget` and
`/sys/man/2/pushtls` supplied syntax and behavior references.

Automated command: `python3 -m unittest discover -s tests -v` passed 185 tests
(16.164 seconds). New tests exercise initial off/on selection, freezing, host
disable, full inheritance, model-op rejection, invalid writes/offsets, writer and
startup guards, independent conversations, reset retention, metadata and QIDs.
They use fake executors; they do not establish real guest connectivity.

Native compile experiment: verified GuestFiles installed 13 sources in
`/usr/glenda/nueve/gerard-network-build`. In the existing offline bounded
workspace, `6c windows.c` and `6c workspace.c` succeeded; linking stopped at
`cannot open file: /amd64/lib/libc.a`. That profile includes system headers but
not link libraries. This is an actual namespace limitation, not a ban on building.
Separate `6c gerard.c && 6c workspace-client.c` succeeded after installing the
final frontend source. Full link/startup must run via the normal outer-shell
launcher; no broader guest paths were exposed merely to make the test pass.

The updated host was started on 5683 without replacing existing sessions. The
operator was asked to run `srv -n tcp!10.0.2.2!5683 gerard-network /n/gerard-network`
and `rc /n/gerard-network/chat.rc tcp!10.0.2.2!5683`, select on, and leave it idle
for independent filesystem-driven DNS/connection checks. Until those checks
complete, selected-on metadata and compilation are not live network evidence.

## 2026-10-25: one native Gerard desktop, left chat panel and prose wrapping

### Requested composition and native mechanism

The user confirmed one rio desktop containing input, responses and applications,
then requested both chat windows stacked in the left third so the right two
thirds remain free. Use ordinary native windows, not embedded panels or a new
window manager. The executable lets rio take its invoking terminal, like other
9front graphical programs. `guest/chat.rc` uses fixed native
`window -m -dx 1000 -dy 720 ./gerard` for a clean new container; its `here`
argument uses the current terminal instead. `console` remains the no-viewer path.

`workspace.c` now records that actual invoking window instead of creating another
container. After the new actual rio service is ready, `workspace-client.c` forks
one chat child into an inner input window, reopens stdio, and retains the same
conversation. The response viewer opens a separately labeled inner window.
Initial geometry comes from one bounded `/dev/wctl` snapshot. The launch
controller waits for chat, closes its conversation on exit, then waits for the
exact rio service to disappear, keeping a shell prompt from drawing over rio.
Input startup has a bounded acknowledgment and no retry; failed startup closes
only its just-created rio. Human rio remains after chat quits. Additional human
shells use rio's New menu; no extra shell is automatically opened behind the UI.

References: installed rio(1)/rio(4), `/rc/bin/window`, and rio's `wctl.c`,
`fsys.c`, `xfid.c` and `rio.c`, previously copied into
`/tmp/gerard-workspace-sources/installed_*`. The separate inspection mount was
hung up during this run; do not restart the working workspace bridge merely to
repair that optional export. The verified writable guest mount remained usable.
Actual build/startup was subsequently confirmed by the operator. Native source
`wctl.c:goodrect` requires width >=100, so a one-third panel needs container
width >=348 after margins; the pure placement function rejects smaller geometry.

### Live geometry checks and the current-window rule

The first native build on host test port5684 produced actual inner service
`/srv/rio.glenda.48752`, workspace c6cf06cc…, container21 in its parent rio.
The user reported both input and responses inside it (“yes, very nice”).
Independent guest filesystem reads identified window1 `Gerard — input` and
window2 `Gerard — responses`, with no automatic third shell.

To read geometry, use **one bounded read**, not `cat wctl` (a second read waits
for a state change). `/sys/man/1/read` was absent; the installed command was
`/bin/read`, documented in `/sys/man/1/cat`:

```rc
for(w in /mnt/wsys/wsys/*/label) { echo $w; cat $w; echo }
read -c 72 /mnt/wsys/wsys/1/wctl
read -c 72 /mnt/wsys/wsys/2/wctl
```

A global `screen` header was unavailable in this rio instance; no display image
or geometry was fabricated from that failed read. The actual initial window
rectangles matched the 1000x720 startup calculation. Input was current; resizing
it succeeded. Resizing the noncurrent response returned **window not current**.
A later successful read had masked that earlier error in the compound rc exit
status. Inspect stderr and each effect, not just the last command's status.
Installed `wctl.c:wctlcmd` explicitly requires the window to be current to resize.
Only the unchanged response operation was repaired, without repeating input:

```rc
echo 'current -id 2' > /mnt/wsys/wctl && echo 'resize -id 2 -r 8 8 325 472' > /mnt/wsys/wctl
echo 'current -id 1' > /mnt/wsys/wctl
read -c 72 /mnt/wsys/wsys/1/wctl
read -c 72 /mnt/wsys/wsys/2/wctl
```

Readback showed both windows x=36..353, with input y=532..764 and responses
y=60..524; input remained current. This was native control, no keyboard injection
or pixels. IDs are dated observations, not future cleanup/resize targets.

### Wrapping failure and correction

After the left panel worked, the user reported Ollama prose needed horizontal
scrolling. This was backend-independent renderer behavior: `mdparse` promoted
**every** adjacent group of prose lines to `MdPre`. The viewer correctly avoided
wrapping preformatted rows, but that classification was wrong for paragraphs.

Keep multiline prose/list rows wrappable and preserve their hard line breaks.
Only real preformatting evidence spreads to adjacent diagram lines: fenced or
indented code, tabs, internal column gaps, matching two-space columns, pipes,
arrows and drawing punctuation. Ordinary double sentence spaces and trailing
Markdown hard-break spaces do not force a paragraph into preformatted mode.
Code/art remain fixed-width with horizontal scrolling; raw mode/response bytes
and conversation history remain unchanged. Fences are the unambiguous choice
for art or code; heuristics cannot identify every possible unfenced drawing.

A read-only comparison on the user's completed 603-byte response found old
parser kinds `{5:3, 4:4, 0:4}` versus corrected `{5:3, 0:8}`: four falsely
preformatted rows became wrappable, without changing source bytes. No new model
inference was run for this comparison. The initial diagnostic mistakenly tested
status as starting with done; the protocol actually returned `3 done` (sequence
then state). Correcting that check required no action retry.

### Verification and applicability

`python3 -m unittest discover -s tests -v` passed **188 tests**. Portable C tests
compile the actual placement function, including the one-third/nonoverlap/native
minimum checks, and exercise prose vs diagrams, UTF-8, hard breaks, raw retention,
code/ASCII spacing and the existing animation/state suite. Actual 9front `6c`
compiled final frontend/executor/viewer sources installed through pinned
GuestFiles in `/usr/glenda/nueve/gerard-inner-build`.

The operator rebuilt from the outer shell using
`rc /n/gerard-inner/chat.rc tcp!10.0.2.2!5684`, then explicitly confirmed
**“Layout and prose wrapping work.”** Independent checks found old conversation1
closed and new conversation2 ready in `/srv/rio.glenda.49045`, workspace93797df9…,
container22, networking on. Its startup window1/input and window2/responses had
the same left-third rectangles above, without any new resize commands. The
same native query worked after repeated completed turns. This confirms startup
placement rather than merely reusing the manually resized first instance.

Apply these lessons to native UI composition and readable prose: keep the shell
and input lifecycle distinct from rio drawing, inspect actual window identities,
respect current-window control rules, and distinguish classification bugs from
backend permissions. This is initial placement, not enforced reserved space or
persistent tiling; native application placement remains under rio/user control.

## 2026-10-25: link libraries and audio omitted from bounded experiments

The active experiment was Codex on host5684/conversation3, actual
`/srv/rio.glenda.49468`, workspace42f112fc…. Its host device list was empty.
Independent guest execution confirmed `/amd64/lib/libc.a` and all four normal
audio files were absent; this was namespace construction, not a Codex refusal.
The installed `/sys/man/3/audio` lists `/dev/audio`, `/dev/audioctl`,
`/dev/audiostat` and `/dev/volume`. `aud` is not that standard device pathname;
installed audio programs were listed under `/bin/audio`, including pcmconv,
wavdec and mixfs. No unsupported alias or new per-application tool was invented.

The profile had exposed `/amd64/include` and `/386/include`, but not architecture
link libraries. Setup now adds read-only srvfs projections for installed
`/amd64/lib` and `/386/lib`, and cleans their owned services with the workspace.
This grants no write access to guest system libraries and does not route guest
compilers to Debian. Existing 24 native provider descriptors still suffice for
the maximum eight custom services, both network trees and both library trees.

The user chose **“Startup audio choice, default off.”** Native startup now uses
the same small prompt helper for networking and audio, selecting before the
shared config freeze. `/audio` reports state; it cannot hot-enable the group.
The host can disable the optional group. Explicit host audio device mappings
remain mapped with their existing read/readwrite rights; the UI cannot turn a
read-only mapping into broad audio I/O. Full guest mode inherits audio as before.
Model resource tools cannot select audio policy.

For on, native bootstrap selects complete configured `/dev` audio files, or a
private `#A` attachment if `/dev/audio` is absent. It checks all four paths before
starting rio; no boot/login namespace or QEMU hardware is modified. Only the
named files are projected, audiostat read-only and the others with their native
I/O/control rights. Raw driver reopening remains masked. Selected access does
not prove a working card, free/exclusive device, successful writes or audible
playback. Do not read raw audio or play samples merely to inspect availability.

The initial inspected guest commands were:

```rc
ls -l /dev/aud /dev/audio /dev/audioctl /dev/audiostat /dev/volume /amd64/lib/libc.a
whatis aud
sed -n 1,65p /sys/man/3/audio
sed -n 60,145p /sys/man/3/audio
ls /bin/*audio*
```

Their stderr confirmed omissions. Later successful commands can mask an earlier
failure in compound rc exit status; read stderr and operation-specific evidence.
The read-only installed manual describes audioctl as driver-specific and
undocumented; do not invent accepted control commands from that description.
No playback or recording was performed during inspection.

Automated `python3 -m unittest discover -s tests -v` passed 191 tests
(16.260 seconds before a final instruction-only clarification). New audio tests
cover default off, selection, independent sessions/network choice, config/startup
locking, malformed writes/offsets, disabled and explicitly mapped permissions,
model-op rejection, reset/backend retention and distinct QIDs. Actual `6c`
compiled updated native frontend and executor from sources installed and read
back through the verified guest mount. Full library-link and device/status
checks await the freshly selected workspace; mocks and compilation alone are
not live linking or audio evidence.

The first audio-on launch closed its window. The operator's subsequent `here`
launch reported `cannot attach #A: no free devices`; the redirected diagnostic
file itself was empty, so it is not independent evidence of that message.
The actual QEMU command line had no sound hardware. In the upstream
[audio driver](https://github.com/9front/9front/blob/front/sys/src/9/port/devaudio.c),
`audioattach` returns Enodev when no matching controller exists; busy opens have
a separate error. The [pc64 configuration](https://github.com/9front/9front/blob/front/sys/src/9/pc64/pc64)
includes audiohda. Binding cannot manufacture a missing controller.

`qemu-system-x86_64 -audiodev help` and `-device help` confirmed local support.
`-audiodev pa,help` was not a supported help form. `pactl info` identified the
host PulseAudio compatibility service on PipeWire. A paused, diskless test:

```sh
qemu-system-x86_64 -machine pc,accel=tcg -m 32 -nodefaults \
  -display none -serial none -S -monitor stdio \
  -audiodev pa,id=nueve-audio -device intel-hda \
  -device hda-output,audiodev=nueve-audio
```

accepted `info pci` then `quit`, exited zero with no stderr, and showed controller
8086:2668. This tests host wiring, not guest audio or audible playback. See
[QEMU invocation documentation](https://www.qemu.org/docs/master/system/invocation.html).
The development supervisor now accepts `--vm-audio pa` and deliberately uses
output-only hardware; it rejects changing a running VM or use with `--no-vm`.

The operator authorized a VM restart and ran outer-namespace `fshalt` without
`-r`, reporting file servers halted. The old optional development export reported
`window deleted`; no console/keyboard injection was attempted. Identified test
hosts were stopped; the prior supervisor and VM were already absent when checked.
After verifying the workspace was unmounted and listeners free, restart used:

```sh
python3 -m tools.session --vm-audio pa \
  --disk /home/ulises/VMs/9front/disk.qcow2 --guest-timeout 600
```

Host inspection confirmed the same disk and the HDA/output-only arguments, with
no QEMU startup stderr. This is not yet evidence that the guest driver attached.
Rediscover mounts and workspace identities after restart. Apply this lesson when
an audio namespace attach fails: distinguish namespace rights, missing virtual
hardware, native device contention, and actual playback. Never treat one as proof
of the others. The normal launcher now retains failed startup diagnostics until
Enter; `here` remains a direct diagnostic path.

After the operator ran `nueve`, fresh mount identity verification succeeded and
conversation1/5645 reported bounded workspace `c59bcf5f1e6eb0fa4ec463ab7376ba41`,
rio `/srv/rio.glenda.508`, audio/networking on. Through the shared workspace
resource, actual guest commands were:

```rc
cd gerard-audio-link-proof-20261025; 6c proof.c && 6l -o proof proof.6 && ./proof > proof.txt && cat proof.txt
ls -l /dev/audio /dev/audioctl /dev/audiostat /dev/volume; read -c 300 /dev/audiostat; echo; read -c 250 /dev/volume; echo
echo denied > /amd64/lib/.gerard-audio-ro-proof-20261025
```

The test source included u.h/libc.h, printed `Gerard linker proof`, and exited
successfully. Compilation/link/run succeeded with empty stderr; separate
GuestFiles readback of proof.txt matched. The library write failed read-only.
Audio status identified codec0, output pin3 and output amplifier; mixer state
was readable. Permissions were audio/volume0666, audioctl0222, audiostat0444.
Do not diagnose audioctl's deliberate write-only mode as missing access. All jobs
exited; global capacity returned to zero. No samples were played or recorded,
and no live model inference or new human visual check was used for these proofs.


## 2026-10-26: combine native chat input and history

The former console reader and libdraw viewer were independent processes. Keeping
that scheduling boundary permits an editable composer while the controller blocks
on the existing response read. `enterworkspace(1)` now places one native window
in the union of the former left-column rectangles. The renderer inherits that
window (`GERARD_CHAT_HERE`) and uses `initdraw` without a second `newwindow`.
Console compatibility uses the existing console path. This is an actual shared
native draw surface, not cons text injection or terminal escape editing.

The local pipe uses a four-byte big-endian size and 1..16384 payload bytes.
Newlines in pasted text must not become extra requests. A renderer submission
remains outstanding until a new completed display generation is observed; the
next draft can be edited but not sent during inference. No operation is retried
on an uncertain pipe write. Native event/timer APIs were inspected in the saved
installed `/sys/man/2/event`, graphics/window manual export
(`/tmp/gerard-installed-manuals.txt`) and libevent source
(`/tmp/gerard-event-source.c`, `einit`/`ekill`). Libevent's exit hook terminates its
reader children; pipe EOF then releases the chat controller on view closure.
Actual guest lifecycle verification is still pending.

History sections use independent parser calls. An unfinished assistant fence
must not consume the following question or a runtime diagnostic. Raw assistant
bytes stay in response.N; question.N and notice.N are distinct local files.
Completion is published after diagnostics capture closes. Rendering retains a
bounded local history, not a modified host/model conversation. Copy/raw refer to
the latest assistant snapshot. Literal letters now edit input; the button2 menu
provides the old viewer actions and horizontal code panning.

The user also requested the launcher name `gerard`. The actual old installer
used `/usr/glenda/bin/nueve`, not `/usr/glenda/bin/rc/nueve`; the initial guessed
location was corrected after inspecting `guest/start.rc`. Installation now uses
`/usr/glenda/bin/gerard`, checks copy/chmod/cmp and preserves owner write access.
Do not rename `/usr/glenda/nueve`, protocol names, or the hardcoded bootstrap
mount. A proposed `/n/gerard-setup` bootstrap mount was corrected before use:
start.rc deliberately still reads assets under `/n/nueve-setup`. Exact bootstrap:

```rc
ip/ipconfig
ndb/cs
srv -n tcp!10.0.2.2!5643 gerard-bootstrap /n/nueve-setup
rc /n/nueve-setup/start.rc
```

Automated: `python3 -m unittest discover -s tests -v` passed 196 tests in
16.367s; `git diff --check` passed. New portable tests run actual input editing,
section merging, framed controller reads, repeated questions/local commands,
partial responses/errors and separate snapshots. They do not prove libdraw
appearance or native compilation. An earlier failure was a test still expecting
the old launcher pathname; it was updated to check the new path and install error
checks. At the first live attempt, 5645 refused connections and no VM/export was
running. The existing disk was started using the previously validated output-only
HDA session command, with a 1800-second guest connection deadline. The host is
waiting for the operator bootstrap; no guest source or launcher was written
through the unmounted host directory. No new live inference, graphical success,
or installed-launcher readback is claimed at this point.

### Follow-up: optional task deadline, settings window and shared plumbing

The user explicitly requested no arbitrary overall task cutoff, a native settings
window instead of accumulating startup prompts, and plumbing as another startup
option. `--timeout 0` now means no overall deadline in Agent, Ollama and Codex;
`tools.session` forwards it by default. Standalone agentfs keeps 120 by default.
Ollama still bounds each socket I/O wait (`--model-io-timeout`, default 600), and
all existing tool/output limits and supervised guest job limits remain. Gerard
no longer alarms after 150 seconds while awaiting a response. Its timer shows
elapsed time; setup/commands and cleanup retain their short alarms.

Do not pass `inf` as public configuration or JSON. Codex uses zero on the trusted
MCP argv, converting it internally; capabilities use null and deadline_enabled
false. With no task deadline, an abandoned Codex worker may retain its slot until
exit or service shutdown. Cancellation is still abandonment, not termination.
The GUI Quit action sends the bounded existing close control before exiting so
an unlimited response read can settle; a failed/unknown close is not retried.

The settings dialog uses a separate native window/process/note group with bounded
metadata I/O and a human-duration event wait. Networking, audio and plumbing can
only be selected before the same existing config freeze. `/settings` is a fixed
current-workspace view; backend and task-deadline fields are information, with
backend commands/host CLI retaining authority. Partial startup records do not
authorize a checkbox. Cancel aborts the unstarted conversation. Unknown apply
writes are not retried. The settings child installs its own note handler rather
than inheriting the controller's renderer-cleanup handler.

Plumbing on means sharing the launcher's actual mounted `/mnt/plumb` using an
owned srvfs projection, not starting a new plumber or pretending its namespace
is the inner rio. Startup requires `/mnt/plumb/send`. This includes writable
rules and messages may route/launch outside the inner desktop. Full mode inherits
its namespace; bounded/off has no projection. Provider storage expanded from 24
to 32 for the maximum 25 providers. Cleanup removes only owned projections.
The primary [plumber(4) manual](https://9p.io/magic/man2html/4/plumber) describes
send/rules/output ports and rule-driven launches. Attempts to fetch the upstream
9front source/manual URLs through the web tool failed; no installed 9front
plumbing inspection or live message-delivery proof is claimed.

Automated final command:

```sh
python3 -m unittest discover -s tests -v
git diff --check
```

206 tests passed (16.578s). New fake checks include no-deadline waiting and cancel
capacity retention, finite Ollama I/O, invalid configuration, fake Codex one-shot
output/cleanup and output bounds, MCP call budgets with zero sentinel, plumbing
state/guards/reset/backend retention, fragmented 9P reads, invalid writes and
complete settings-record parsing. An initial no-deadline output test buffered
its fake stdout until sleeping 30 seconds; `flush=True` makes it test emitted
output rather than interpreter buffering. Earlier new-test failures used a
nonexistent Client.clone helper and expected the wrong existing busy message;
the fixtures now use the actual clone file and a second conversation for global
capacity. These were automated harness failures, not live inference failures.

The initial supervisor was reloaded to pick up the new host flags/policy. Its
output then showed that the guest had connected between inspections; the reload
closed that connection and left QEMU running. The updated host now waits using:

```sh
python3 -m tools.session --no-vm --timeout 0 --guest-timeout 1800
```

The operator was asked to relaunch `rc /usr/glenda/bin/gerard` from an outer shell.
At this record the bridge is waiting again. Native C build, visual layout/input,
settings interaction and plumbing transport/delivery still need that connection;
do not treat the 206 passing host tests as those proofs. Do not write through the
unmounted host path or silently restart a guest workspace to repair this.

## 2026-10-26: network-on needs native webfs; topng is a visual observation

The active bounded workspace1 (`d4a306e2…`, `/srv/rio.glenda.516`) had networking
on and /net but no /mnt/web. Installed manuals were copied with guest execution
into `gerard-webfs-manuals-20261026.txt` and read through the verified mount.
`/sys/man/4/webfs` and `/sys/man/1/mothra` confirm Mothra's default /mnt/web and
webfs clone/ctl/body semantics. The actual webfs implementation is
[fs.c](https://github.com/9front/9front/blob/front/sys/src/cmd/webfs/fs.c), not the
guessed main.c (404). Official http.c and lib9p/post.c were also inspected.

An outer webfs service could carry outer cookies/authentication state. The fix
starts `/bin/webfs -m /mnt/web` only after bounded namespace selection, native
TLS binding, driver masking, environment setup and cwd. Its launcher must share
the caller's namespace; RFNAMEG here would hide the mount. It closes inherited
extra fds and redirects standard fds to null so the serving process cannot keep
job capture collectors open. Startup/clone checks are bounded; failures are not
silently retried. Each selected launch namespace gets its own service, inherited
by ordinary children. Full mode inherits unchanged; network-off does not mount it.
Native fsstart unmounts the server's own mount reference and fsend ends its group
when client references disappear. Detached apps may retain their mounts.

The actual final workspace.c/windows.c and extracted helper were compiled/linked
with 9front 6c/6l in experiment directory `gerard-webfs-build-20261026`. A native
helper fetched a loopback-only fixture via hget and a separately pinned 9P
readback matched its HTML. The first test command lost inner rc quotes through
host shell concatenation: hget printed usage, despite the compound final exit
being empty. It was not a successful fetch. Subsequent commands used argv lists
and unique output files; no uncertain mutation was retried.

The initial extra-client command assumed /n/nueve-setup existed in the operator's
outer namespace. It did not. The corrected commands were:

```rc
srv -n tcp!10.0.2.2!5645 gerard-webfs /n/gerard-webfs
rc /n/gerard-webfs/chat.rc tcp!10.0.2.2!5645
```

The operator started networking on, producing workspace2
`4dc3877a7965899f15ea057c1c525149`, actual `/srv/rio.glenda.1208`, container7.
Without manually starting webfs, these commands succeeded:

```rc
ls -l /mnt/web/clone; cat /mnt/web/ctl
hget http://10.0.2.2:42583/ > gerard-webfs-build-20261026/automatic-fresh.html
window mothra -k http://10.0.2.2:42583/
```

Separate mounted-file readback matched the fixture, the HTTP server recorded 200,
and that rio's window2 label identified Mothra and its URL. Original workspace1
still lacked webfs; it was not hot-modified. The user confirmed the page displayed
correctly. The temporary fixture has since been stopped; its historical port is
not configuration. No external website, HTTPS, or paid inference was used for
this webfs proof. 209 tests passed in 16.572 seconds including actual helper code
compiled with mocked Plan9 primitives for fd hygiene, mount readiness and errors.

The user then explicitly required standard visual inspection, not a startup
option. This real guest command captured only the identified Mothra window:

```rc
topng /mnt/wsys/wsys/2/window > gerard-webfs-build-20261026/mothra-window.png
```

The file was 4092 bytes and was copied through a verified/pinned mount to
/tmp/gerard-mothra-window.png. Actual image inspection showed the expected
heading and sentence. /sys/man/1/topng did not exist; do not claim that manual was
read. This is a scoped native window capture, not a screenshot of the Debian
host or an outer rio desktop. Rediscover window/service identities for new work.

## 2026-10-26: actual pixels and host artifact creation

Applied when adding local vision and Debian-generated artifacts to Gerard.
The actual installed `/bin/topng` worked even though `/sys/man/1/topng` was
absent. In the selected live workspace, the successful command was:

```rc
topng /mnt/wsys/wsys/2/window > gerard-webfs-build-20261026/mothra-window.png
```

Window 2 was rediscovered in that workspace, not assumed from historical logs.
Pinned GuestFiles.read_binary copied the 4092-byte PNG to the host; direct image
inspection showed the Mothra fixture. Local qwen3-vl:4b-instruct-q4_K_M then
read the same two page phrases through guest_read_image, with actual pixels on
the Ollama tool message's images field. Do not substitute a filename or model
prose for image input. `ollama ps` subsequently showed 4.3 GB, 100% GPU, 8192 context
on this 10 GB RTX3080; this is a residency check, not a worst-case VRAM guarantee.

References: https://ollama.com/library/qwen3-vl:4b-instruct-q4_K_M and
https://docs.ollama.com/capabilities/vision ; official Codex native view_image
guidance: https://developers.openai.com/cookbook/examples/gpt-5/codex_prompting_guide .
Installed Codex 0.164.0 help was inspected; no new invocation flags were guessed.
No live Codex model call was made.

The first host sandbox launch failed because an empty masking directory inside
the new sandbox was used as a ro-bind source: bwrap sources are host paths.
A host-owned TemporaryDirectory outside the writable worker root fixed it.
Host jobs now see /workspace writable, /guest read-only and per-job /tmp.
This matters for all generic build programs; placing intermediates in /tmp
and reading them from a later job failed correctly. Inherit neither environment
credentials nor extra descriptors. Test these boundaries with real bubblewrap.

The first Qwen PDF publication copied 2565 bytes correctly but pdftotext returned
only a formfeed: valid PDF, blank page. Model success prose did not establish
content. Later diagnostics exposed a reply-token exhaustion, original tool-call
arguments being overwritten during alias normalization, and inconsistent example
paths (creation demo.pdf vs publication artifacts/demo.pdf). Keep dispatch
normalization separate from model history, and keep examples executable together.
No automatic mutation retry was added.

After those corrections, a fresh one-turn local-Qwen test over real 9P ran the
Python/PostScript example through host_run, waited using host_job, extracted text
with pdftotext, and host_publish copied demo.pdf into the guest. Independent
readback gave 3154 bytes, SHA256
359e77a77c81160a59cf37e897a1648b52ed74a21f643013aee920e37b5160de.
The exact guest path is /usr/glenda/nueve/qwen-vl-artifact-catalog-20261026.pdf.
Independent host validation of the pinned published copy:

```sh
pdfinfo /tmp/gerard-qwen-published.pdf
pdftotext /tmp/gerard-qwen-published.pdf -
pdftoppm -scale-to 900 -png -singlefile /tmp/gerard-qwen-published.pdf /tmp/gerard-qwen-published
```

One letter page contained Demo and Built on Debian.; the rendered PNG was
visually inspected without clipping. This proves this small workflow, not
arbitrary PDF quality or live native-page drawing. Model attempts/failures were
local and unpaid. The generic host resource, binary publication and fake-Codex
MCP path have automated coverage; live Codex image/artifact inference is separate.

The fresh native-client test on 5688 also demonstrated a limitation: the combined
open-and-capture Qwen request exhausted its generated-token budget after discovery
and made no control write. Do not label that an unavailable filesystem tool or
pretend the viewer opened. An explicit development resource call then executed
window page; rediscovered window 2 was captured with topng, and Qwen successfully
read both lines from the fresh 3504-byte image. These are separate tests, not
proof of one autonomous multi-step turn. Existing chat/main bridge were preserved;
the latter needs a coordinated restart before its new 8 MiB bound applies.
# 2026-10-26: Local emoji rendering and Noto runtime bundle

The Gerard emoji kit's source archive intentionally omits Noto font binaries.
Its `README.md`, `sources.lock.json`, `tools/build.py`, and `install-fonts.rc`
document the reproducible local build and matching catalog requirement. For the
client, build the pinned Noto source locally into native Plan 9 fonts, then ship
the generated fonts with the matching catalog and OpenMoji native masks. The
runtime uses the Noto sequence face first and a bounded cache of icon images as
fallback; never store its private glyph IDs in semantic responses. Keep original
UTF-8 for raw/copy/history and skip substitutions in inline-code and
preformatted rows.

Use `guest/gerard-emoji-runtime.tar.gz` as the read-only 9P asset, not the large
source kit: `chat.rc` extracts it to
`$home/nueve/gerard-emoji-runtime/gerard-emoji` unless the install marker is
present. It writes that marker only after `gunzip | tar x` succeeds, so an
interrupted extraction is completed on the next startup. This dedicated runtime
path avoids replacing an extracted source kit.
This lets an already-open client enable rendering when
the next response arrives after installation: the viewer retries initialization
once for that response, rather than parsing the 570 KiB catalog on every paint.
The payload includes OpenMoji/Unicode and Noto OFL notices. Check its gzip/tar
integrity and catalog/font provenance before changing it. The font may increase
line height on displays whose base fixed font is shorter; code art retains normal
fixed-font metrics.

The reproducible local generation command used the extracted source kit and
SHA256-verified inputs from its `sources.lock.json`:

```sh
/tmp/gerard-emoji-build-venv/bin/python \
  /tmp/gerard-emoji-kit/gerard-emoji/tools/build.py \
  --svg-zip /tmp/gerard-emoji-build-cache/openmoji-svg-black.zip \
  --font /tmp/gerard-emoji-build-cache/NotoEmoji.ttf \
  --local-font-out /tmp/gerard-emoji-local-overlay-16full --sizes 16 48
```

The generated catalog was compared byte-for-byte with the kit catalog before
packaging. The runtime archive contains only `icons/16/k8`, `fonts/16`, the
catalog and required license/attribution files; it is not a font download or a
general source/build environment.

No live guest installation, C compilation, or rio visual verification is claimed
by package/source inspection alone. After serving a new asset manifest, restart
the host process; restart/rebuild the native client to load changed renderer code.

## 2026-10-26: Backend switching confirmation in Gerard

Keep the host's backend/history invariant authoritative. The graphical client
first issues the normal backend write; only the specific host rejection
`reset the conversation before switching backend` opens the modal. Unknown
names, active cleanup and unrelated errors therefore never trigger a destructive
reset prompt. Confirm queues the existing `/reset` followed by `/backend NAME`
in one small framed pipe write; cancel leaves the rejected host state untouched.
The host independently validates the name and rechecks idle/writer/history for
each operation. An incomplete pipe write is reported as uncertain and never
automatically retried. Local scrollback is intentionally preserved after model
context reset.

This UI change is in `guest/viewer.c`; the legacy console flow remains explicit.
Automated suite and real 9front compilation/interaction were not run here. Use
the updated `chat.rc` build and visually verify the modal, then exercise Cancel
and Confirm with an established conversation, an unknown backend and a busy
request. `VALIDATION.md` records only the evidence actually obtained.

# 2026-10-26: Select and explicitly run displayed Gerard commands

Keep rendered Markdown separate from actions. Only code fences explicitly tagged
`rc` receive Run/Window controls; showing or copying the text never runs it. The
viewer sends the click through a typed frame bit, not a magic string in composer
text, so pasted/user/model text cannot impersonate that UI event. Both modes use
the existing per-conversation `/resources/workspace/ctl` endpoint and host-owned
workspace limits. Capture mode reports guest stdout/stderr/exit status; Window
mode reports launch acknowledgment and leaves an interactive guest process
running under its existing capacity reservation. Neither is proof of a requested
file or graphical effect. Ctrl-C abandons only the capture wait, so inspect job
state/effects before retrying.

Button-1 drag selects the text as drawn, and button 2 → Copy selection to snarf
writes that display text to `/dev/snarf`; Copy latest raw remains byte-exact and
includes Markdown syntax. For a manual check after the guest source assets are
served and rebuilt, run `rc /usr/glenda/bin/gerard`, submit a response containing
both ordinary prose and an explicitly labeled rc fence, drag across lines, use button 2 → Copy
selection to snarf, then paste into a guest editor. Click Run on a harmless block
such as `echo gerard-click-proof`; check the runtime notice. Click Window on a
bounded interactive command such as `winwatch` and confirm chat remains usable.

Implementation references: `guest/markdown.c` tags executable display regions;
`guest/viewer.c` owns selection and click controls; `guest/surface.c` frames the
internal typed event; `guest/client.c` writes/polls the host-configured workspace
resource. This entry documents the source design, not a live test: compile and
human rio verification remain pending until recorded separately in
`VALIDATION.md`.

# 2026-10-27: Do not read the frozen workspace snapshot in startup settings

The startup selector's emoji initialization used to read
`/CONVERSATION/workspace-config` to locate the icon bundle. The host deliberately
freezes network/audio/plumbing choices when that snapshot is read, so clicking
Apply afterward returned a truthful “write failed/unknown” even though the
checkbox looked editable. Keep startup rendering on the default
`/usr/glenda/nueve/gerard-emoji-runtime/gerard-emoji` path; resolve
`workspace-config` only after the choice is committed. To confirm the host side,
read the 9P `network`/`audio`/`plumbing`/capabilities files, write one `on` value
to a disposable conversation's `network`, and read it back before reading
`workspace-config`. The fixed selector call is in `guest/viewer.c`; never infer
that a setting write succeeded from the dialog or model text alone.

# 2026-10-28: Model visual input is a startup choice

Keep optional model image input in the human startup selector, separate from
guest audio/device permissions. The host owns the `/vision` selection; it must be
written before conversation history or the workspace launch snapshot freezes
settings. Use `--vision-policy disabled` to remove the option for a deployment.
Apply it to each inference through context-local state: omit Qwen's image tool
when off and pass Codex CLI `--disable view_image`; enable only when the host
selection and backend configuration allow it. This avoids changing a shared
backend instance when conversations choose different settings. Reset and backend
switching preserve the startup choice. Capability metadata describes current
availability; it must not claim that Codex model-level image support was
verified just because the installed CLI exposes the feature.

# 2026-10-28: Expose sources separately from manuals

Bounded namespaces already project `/sys/man`; they do not imply source access.
The trusted `sources on` launch record now selects `/sys/src` through the same
`readonly` (`srvfs -R`) helper in `guest/workspace-setup.rc`. Keep this default
off and freeze it with the other namespace choices. Source lookup uses guest
execution at `/sys/src/cmd/acme` or `/sys/src/cmd/rio` when installed; a Debian
pathname or historical export is not evidence those guest sources exist. The
workspace protocol regression test verifies the on/off record and retention;
actual guest mounting and compiler/UI behavior still require guest validation.

# 2026-11-06: Background services can retain a rio window after its program exits

Rio deletes a window when the last filesystem reference is released, not merely
when the `-pid` process exits. Its `fsyswalk` clones window references, and
`wind.c:wclose` removes the window only when its reference count reaches zero.
In Gerard, `bounded()` previously attached `/mnt/wsys` to the program's window,
bound it onto `/dev`, then started native webfs. Even with stdio redirected to
null and extra fds closed, a webfs server inherits that namespace and can keep
the window attached. This is a namespace reference, not a missing rc/rio exit
flag. It can affect native `window PROGRAM` and supervised Window launches when
bounded guest networking is on.

Start webfs after selecting the cropped filesystem/network environment but
BEFORE the window-specific rio mount and `/dev` bind. Preserve the shared mount
group needed to publish `/mnt/web`; changing to a private launcher namespace
would hide webfs from the caller. The eventual webfs server receives its usual
private namespace, with no program-window attachment. Do not add a process-exit
poller that blindly deletes windows: live children and intentionally persistent
text viewers can legitimately retain references.

Sources inspected: `guest/workspace.c:bounded/startwebfs`, native startup helper
tests, and upstream rio `fsys.c`/`wind.c`:
https://github.com/9front/9front/blob/front/sys/src/cmd/rio/fsys.c
https://github.com/9front/9front/blob/front/sys/src/cmd/rio/wind.c

Regression command:
`python3 -m unittest discover -s tests -p test_guest_webfs.py -v`.
The test compiles the actual bounded namespace builder with simulated OS mount
state, rejecting webfs startup after a window attachment. It covers network on,
network off, full mode, and failed window mount; existing helper tests check
stdio/extra-fd cleanup and startup failure. This establishes launch ordering,
not visible rio deletion. QEMU and the 5645 service were unavailable during
this investigation, so guest-native rebuild/visual verification remain pending.

# 2026-11-06: Native libthread shutdown requires /proc

The operator's outer `ps` snapshot showed Acme processes still present after
Exit. The selected bounded workspace had no `/proc`. Installed
`/sys/src/libthread/exit.c:threadexitsall` uses `postnote(PNPROC, pid, "threadint")`
to stop peer processes. Hiding process control breaks native application exit,
and surviving workers retain rio references. Short rc/sleep windows do not
exercise this path and their successful deletion was insufficient validation.

With explicit user approval, bounded setup now creates `/proc`, and `bounded()`
binds `#p` directly before applying the raw-driver mask. Do not proxy process
ctl/note writes through exportfs; native caller semantics matter. The selected
guest identity can inspect/control other guest processes according to normal
kernel permissions. Capabilities and instructions report this expanded process
scope honestly; it is not workspace-only isolation. The filesystem/device
projections and inner rio identity remain as selected.
