"""Private Linux child supervisor, launched by Codex.chat; no model logic.

Runs in a separate process so subreaping/waitpid cannot affect other server jobs.
Keep this file runnable by absolute filename, with no package-relative imports.
"""
import ctypes
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

TERMINATE_GRACE = 0.2


class Stop(Exception):
    pass


def _stop(signum, frame):
    raise Stop()


def _descendants(pid):
    descendants = []
    pending = [pid]
    while pending:
        parent = pending.pop()
        # Codex may spawn processes from any of its Rust threads.
        for task in Path(f"/proc/{parent}/task").glob("*"):
            try:
                children = list(map(int, (task / "children").read_text().split()))
            except (FileNotFoundError, ProcessLookupError):
                continue
            descendants.extend(children)
            pending.extend(children)
    return descendants


def _signal(pid, sig):
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        pass


def _cleanup():
    # A subreaper adopts orphaned descendants even if they used setsid(). Kill
    # and reap until no children remain; repeat discovery to catch reparenting
    # and forks concurrent with shutdown. This supervisor owns exactly one job.
    deadline = time.monotonic() + TERMINATE_GRACE
    signalled = set()
    while True:
        for pid in reversed(_descendants(os.getpid())):
            if time.monotonic() >= deadline:
                _signal(pid, signal.SIGKILL)
            elif pid not in signalled:
                _signal(pid, signal.SIGTERM)
                signalled.add(pid)
        try:
            while os.waitpid(-1, os.WNOHANG)[0]:
                pass
        except ChildProcessError:
            return
        time.sleep(.01)


def main():
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), "cannot enable Codex child reaping")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    proc = None
    try:
        argv = sys.argv[1:]
        inherited = ()
        if argv[:1] == ["--guest-root"]:
            _, fd, root, bwrap, separator, *argv = argv
            if separator != "--":
                raise ValueError("invalid guest root supervisor arguments")
            inherited = (int(fd),)
            # The directory FD pins the verified mount even if the host path
            # is detached/replaced before this process starts. Both cwd and
            # absolute accesses use that mount inside this private namespace.
            # Codex's inner workspace-write sandbox still sets tool permissions.
            # devpts must belong to this user namespace. Host devpts cannot
            # allocate PTYs here; Codex's native command tool uses them.
            argv = [bwrap, "--unshare-user", "--bind", "/", "/", "--dev", "/dev",
                    "--bind-fd", fd, root, "--chdir", root,
                    "--die-with-parent", "--", *argv]
        # Inherit the adapter's pipes unchanged. No shell, buffering, or output
        # files; the adapter bounds input/output and the execution deadline.
        proc = subprocess.Popen(argv, shell=False, start_new_session=True, pass_fds=inherited)
        code = proc.wait()
    except Stop:
        code = 124
    except OSError as exc:
        print(f"Cannot start Codex CLI: {exc}", file=sys.stderr)
        code = 127
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        _cleanup()
        if proc is not None:
            proc.wait()
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main())
