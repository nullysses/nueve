# 9agent

A native rio conversation with a Debian-hosted model, through a synthetic
9P2000 filesystem. Python 3.10+ standard library on Debian; standard 9front tools
and its C compiler in the guest. No Python packages, paid API, SSH, or web UI.

The original transcript-polling `agent9.py` is unchanged. See
[ARCHITECTURE.md](ARCHITECTURE.md) for the inspected baseline and component split.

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

## Start inside the agent9 rio window

QEMU user networking exposes host loopback as `10.0.2.2`; no additional port
forward is needed for guest-to-host connections. The existing host:1564 →
guest:564 export remains independent.

```rc
srv -n tcp!10.0.2.2!5640 agentfs /n/agent
rc /n/agent/chat.rc
```

`chat.rc` establishes a fresh mount, copies the fixed client source into a new
`/tmp/agent9.<pid>` directory, compiles with 6c/6l or 8c/8l, and starts the client
in this window. It removes its temporary `/srv` entry after mounting. Type a
question at `you>`. `/reset` clears the model's history; `/quit` closes the
conversation. Each line is one question. Filesystem clients can submit multiline
questions directly. Build directories are intentionally retained for inspection.

After restarting Debian's service, exit the old client and run a fresh `srv`
using a new service name (for example `agentfs2`), then run `chat.rc` again.
Existing mounted connections do not reconnect themselves. Conversations live in
memory and are lost on service restart.

## Filesystem protocol, version 1

```text
/clone                  read allocated conversation ID; allocate once per open
/client.c               fixed native client installation asset, read-only
/chat.rc                fixed launcher installation asset, read-only
/<id>/request           staged UTF-8 prompt, read/write
/<id>/ctl               submit, cancel, reset, close (one command per write)
/<id>/response          read-only answer; read blocks until completion
/<id>/status            read-only: <sequence> idle|running|done|error
/<id>/error             read-only diagnostic text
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
local trusted use. Keep the default loopback binding. It provides no shell,
tool execution, or arbitrary host/guest files.

## Verification

```sh
python3 -m unittest discover -s tests -v
python3 -m tools.p9client 'Hello from the 9P diagnostic client'
```

Tests cover the independent protocol, real 9P wire messages, mock Ollama HTTP,
history, invalid requests, fragmented Unicode input, cancellation, flush,
timeouts, and connection errors. See [VALIDATION.md](VALIDATION.md) for the live
Qwen/rio result.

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
