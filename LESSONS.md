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
