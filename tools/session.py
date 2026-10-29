"""Foreground Nueve session supervisor: python3 -m tools.session [--no-vm]."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

from agentfs.guestfiles import GuestFiles
from agentfs.ninep import ASSETS
from agentfs.workspace import WorkspaceConfig
from agentfs.policy import Budgets
from tools.p9client import Client

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / ".runtime"
PORTS = {"setup": 5643, "bridge": 5644, "agent": 5645}


def reachable(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=.3):
            return True
    except OSError:
        return False


def read_agent(port, path):
    with socket.create_connection(("127.0.0.1", port), timeout=1) as sock:
        client = Client(timeout=1, sock=sock)
        return client.get(path)


def processes():
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                argv = (entry / "cmdline").read_bytes().decode().split("\0")[:-1]
                yield int(entry.name), argv, (entry / "cwd").resolve()
            except (OSError, UnicodeError):
                pass


def vm_running(disk):
    return any(argv and Path(argv[0]).name == "qemu-system-x86_64"
               and any(f"file={disk}," in arg or arg == str(disk) for arg in argv)
               for _, argv, _ in processes())


def vm_command(disk, audio=None):
    if audio not in (None, "pa", "pipewire", "alsa", "none"):
        raise ValueError("unsupported VM audio backend")
    command = ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-m", "1024",
            "-device", "virtio-scsi-pci,id=scsi", "-drive",
            f"if=none,id=vd0,file={disk},format=qcow2", "-device", "scsi-hd,drive=vd0",
            "-boot", "order=c", "-vga", "std", "-rtc", "base=localtime", "-nic",
            "user,model=virtio,hostfwd=tcp:127.0.0.1:1564-:564"]
    if audio:
        command += ["-audiodev", f"{audio},id=nueve-audio", "-device", "intel-hda",
                    "-device", "hda-output,audiodev=nueve-audio"]
    return command


def ollama_ready():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11434/api/tags", timeout=1) as response:
            data = json.loads(response.read(1048576))
        return isinstance(data.get("models"), list)
    except (OSError, ValueError):
        return False


class Session:
    def __init__(self):
        self.children = {}
        self.logs = []
        self.mount = RUNTIME / "guest"
        self.bridge_started = False

    def start(self, name, argv):
        log = open(RUNTIME / f"{name}.log", "wb", buffering=0)
        self.logs.append(log)
        # Legacy per-service environment defaults must not override this session.
        env = {k: v for k, v in os.environ.items()
               if k not in {"AGENT9_BACKEND", "AGENT9_MODEL", "AGENT9_GUEST_ROOT",
                            "AGENT9_GUEST_PATH", "AGENT9_CODEX_WORKDIR"}}
        # The existing private subreaper also cleans up backend jobs that
        # detach into their own sessions; killing only agentfs would orphan them.
        if name != "qemu":
            argv = [sys.executable, str(ROOT / "agentfs/_codex_runner.py"), *argv]
        proc = subprocess.Popen(argv, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log, start_new_session=True)
        self.children[name] = proc
        return proc

    def check(self):
        for name, proc in self.children.items():
            if proc.poll() is not None:
                raise RuntimeError(f"{name} exited ({proc.returncode}); see {RUNTIME / (name + '.log')}")

    def wait(self, predicate, seconds, description):
        end = time.monotonic() + seconds
        while True:
            self.check()
            try:
                if predicate():
                    return
            except (OSError, ValueError, RuntimeError, EOFError):
                pass
            if time.monotonic() >= end:
                raise RuntimeError(f"Timed out waiting for {description}. See {RUNTIME}/*.log")
            time.sleep(.25)

    def stop(self):
        # Stop agent jobs first so pinned mount descriptors can be released.
        for name in reversed(list(self.children)):
            if name == "qemu":
                continue  # disk stays open: shutdown is a guest/user decision
            proc = self.children[name]
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
        if self.bridge_started and os.path.ismount(self.mount):
            helper = shutil.which("fusermount3") or shutil.which("fusermount")
            if helper:
                result = subprocess.run([helper, "-u", str(self.mount)], capture_output=True, timeout=5)
                if result.returncode:
                    print(f"Mount still busy; unmount {self.mount} after other clients exit.", flush=True)
        for log in self.logs:
            log.close()


def ensure_setup(session):
    if reachable(PORTS["setup"]):
        if read_agent(PORTS["setup"], "backends") != b"echo\n":
            raise RuntimeError("Port 5643 belongs to another service; refusing to replace it")
        try:
            if all(read_agent(PORTS["setup"], name) == path.read_bytes()
                   for name, path in ASSETS.items()):
                print("Reusing the existing setup service.", flush=True)
                return
        except RuntimeError:
            pass
        # Upgrade only an exact local echo setup process, never an arbitrary
        # listener or a combined agent server with active conversations.
        expected = ["-m", "agentfs", "--backend", "echo", "--port", "5643"]
        candidates = [pid for pid, argv, cwd in processes()
                      if cwd == ROOT and argv[1:] == expected and Path(argv[0]).name.startswith("python")]
        if len(candidates) != 1:
            raise RuntimeError("Old setup service on 5643: stop its terminal and retry")
        os.kill(candidates[0], signal.SIGTERM)
        session.wait(lambda: not reachable(PORTS["setup"]), 5, "old setup service to stop")
    session.start("setup", [sys.executable, "-m", "agentfs", "--backend", "echo", "--port", "5643"])
    session.wait(lambda: read_agent(5643, "start.rc") == (ROOT / "guest/start.rc").read_bytes(),
                 10, "setup service")


def workspace_arguments(args):
    """Validate the host-selected profile before starting services."""
    if args.guest_workspace == 'none':
        if args.guest_device or args.guest_service:
            raise ValueError('device/service mappings require a workspace profile')
        return []
    devices = tuple(tuple(value.rsplit(':', 1)) for value in args.guest_device)
    services = tuple(tuple(value.split(':')) for value in args.guest_service)
    try:
        WorkspaceConfig(args.guest_workspace, '/usr/glenda/nueve', devices,
                        args.guest_seconds, args.guest_output_bytes, args.guest_jobs, services,
                        network_policy=getattr(args, 'guest_network_policy', 'optional'),
                        audio_policy=getattr(args, 'guest_audio_policy', 'optional'),
                        plumbing_policy=getattr(args, 'guest_plumbing_policy', 'optional'),
                        sources_policy=getattr(args, 'guest_sources_policy', 'optional'))
    except (ValueError, TypeError) as exc:
        raise ValueError(f'invalid guest workspace configuration: {exc}') from None
    result = ['--guest-workspace', args.guest_workspace, '--guest-cwd', '/usr/glenda/nueve',
              '--guest-seconds', str(args.guest_seconds), '--guest-output-bytes', str(args.guest_output_bytes),
              '--guest-jobs', str(args.guest_jobs),
              '--guest-network-policy', getattr(args, 'guest_network_policy', 'optional'),
              '--guest-audio-policy', getattr(args, 'guest_audio_policy', 'optional'),
              '--guest-plumbing-policy', getattr(args, 'guest_plumbing_policy', 'optional'),
              '--guest-sources-policy', getattr(args, 'guest_sources_policy', 'optional')]
    for value in args.guest_device:
        result += ['--guest-device', value]
    for value in args.guest_service:
        result += ['--guest-service', value]
    return result


def prepare_host_workspace(target):
    target=Path(target).resolve()
    if target.exists():
        if not target.is_dir():raise ValueError('host workdir is not a directory')
        return target
    target.parent.mkdir(parents=True,exist_ok=True)
    def excluded(directory,names):
        hidden={'.git','.runtime','.aws','.codex','.agents','.venv','venv','__pycache__','.env','.pytest_cache'}
        return [n for n in names if n in hidden or n.startswith('.env.') or n.endswith('.pyc') or Path(directory,n).is_symlink()]
    shutil.copytree(ROOT,target,ignore=excluded)
    return target


def run(args):
    if args.vm_audio and args.no_vm:
        raise ValueError('--vm-audio configures a newly launched VM; omit it with --no-vm')
    if args.vm_audio and vm_running(args.disk):
        raise RuntimeError('VM already running: audio hardware requires a clean guest shutdown and VM restart; no running VM was changed')
    Budgets.configured(args.budget_preset,tool_calls=args.tool_calls,model_replies=args.model_replies,
                       generated_tokens=args.generated_tokens,context_tokens=args.context_tokens)
    workspace_args = workspace_arguments(args)
    host_workspace=None if args.no_host_workspace else prepare_host_workspace(args.host_workdir)
    for executable in ("ollama", "codex", "bwrap"):
        if not shutil.which(executable):
            raise RuntimeError(f"Required program missing: {executable}")
    helper = shutil.which("fusermount3") or shutil.which("fusermount")
    if not helper or not Path("/dev/fuse").exists():
        raise RuntimeError("The workspace bridge requires FUSE and fusermount")
    if os.path.ismount(RUNTIME / "guest"):
        raise RuntimeError("Workspace already mounted: stop its old services and unmount it before restarting")
    for name in ("bridge", "agent"):
        if reachable(PORTS[name]):
            raise RuntimeError(f"Port {PORTS[name]} already in use; refusing to replace an existing {name}")
    session = Session()
    session.mount.mkdir(exist_ok=True)
    try:
        if not ollama_ready():
            if reachable(11434):
                raise RuntimeError("Port 11434 is occupied but Ollama is not responding")
            session.start("ollama", ["ollama", "serve"])
            session.wait(ollama_ready, 15, "Ollama")
        ensure_setup(session)
        session.start("bridge", [sys.executable, "-m", "tools.guest_mount", str(session.mount),
                                 "--listen-port", "5644"])
        session.bridge_started = True
        # Readiness must not consume the bridge's single accepted connection.
        session.wait(lambda: "Waiting for scoped guest export" in (RUNTIME / "bridge.log").read_text(),
                     10, "workspace listener")
        if not args.no_vm and not vm_running(args.disk):
            if not args.disk.is_file():
                raise RuntimeError(f"Existing VM disk not found: {args.disk}")
            if reachable(1564):
                raise RuntimeError("Port 1564 is occupied; refusing to launch another VM")
            session.start("qemu", vm_command(args.disk, args.vm_audio))
        print("Host services ready. In rio run your saved launcher: gerard", flush=True)
        print("First boot only, enter these lines in rio:", flush=True)
        print("  ip/ipconfig\n  ndb/cs\n  srv -n tcp!10.0.2.2!5643 nueve-bootstrap /n/nueve-setup\n"
              "  rc /n/nueve-setup/start.rc", flush=True)
        print(f"Waiting up to {args.guest_timeout:g}s for the guest workspace...", flush=True)
        session.wait(lambda: os.path.ismount(session.mount), args.guest_timeout, "guest workspace export")
        files = GuestFiles(str(session.mount), "/usr/glenda/nueve")
        try:
            files.verify_mount()
        finally:
            files.close()
        command = [sys.executable, "-m", "agentfs", "--backend", "codex", "--enable-backend", "ollama",
                   "--port", "5645", "--guest-root", str(session.mount), "--guest-path", "/usr/glenda/nueve",
                   "--web-fetch", "--resources-rio", '--policy', args.policy, '--budget-preset', args.budget_preset, '--timeout', str(args.timeout),
                   '--model-io-timeout', str(args.model_io_timeout), '--vision-policy', args.vision_policy]
        command += workspace_args
        for name in ('tool_calls','model_replies','generated_tokens','context_tokens'):
            if getattr(args,name) is not None:command+=['--'+name.replace('_','-'),str(getattr(args,name))]
        if host_workspace:command+=['--host-workdir',str(host_workspace)]
        if args.ollama_model:
            command += ["--ollama-model", args.ollama_model]
        session.start("agent", command)
        session.wait(lambda: set(read_agent(5645, "backends").split()) == {b"codex", b"ollama"},
                     15, "combined Codex/Qwen server")
        print(f"Ready: Codex + Qwen on 5645; workspace /usr/glenda/nueve; policy={args.policy}, budgets={args.budget_preset}, vision={args.vision_policy}, guest-workspace={args.guest_workspace}, task-deadline={args.timeout or 'none'}. Ctrl-C stops host services; QEMU stays running.", flush=True)
        while True:
            session.check()
            if not os.path.ismount(session.mount):
                raise RuntimeError("Guest mount disappeared; restart the session and run gerard again")
            time.sleep(1)
    finally:
        session.stop()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--no-vm", action="store_true", help="use an already running VM")
    p.add_argument('--vm-audio', nargs='?', const='pa', choices=('pa','pipewire','alsa','none'),
                   help='add output-only HDA sound on a new VM launch (default backend: pa)')
    p.add_argument("--disk", type=Path, default=Path.home() / "VMs/9front/disk.qcow2")
    p.add_argument("--ollama-model", default=os.getenv("AGENT9_OLLAMA_MODEL","qwen3-vl:4b-instruct-q4_K_M"), help="exact installed model; otherwise discover Qwen")
    p.add_argument("--guest-timeout", type=float, default=1800)
    p.add_argument("--timeout", type=float, default=0, help="overall task deadline; 0 (default) waits until completion/cancel")
    p.add_argument("--model-io-timeout", type=float, default=600, help="finite Ollama socket I/O wait")
    p.add_argument('--host-workdir',type=Path,default=RUNTIME/'host-work',help='isolated build/project-copy directory')
    p.add_argument('--no-host-workspace',action='store_true',help='disable Debian build/artifact resource')
    p.add_argument('--context-tokens',type=int,default=8192)
    for flag in ('tool-calls','model-replies','generated-tokens'):
        p.add_argument('--'+flag,type=int)
    p.add_argument('--policy' , choices=('strict', 'experimental'), default='experimental')
    p.add_argument('--budget-preset', choices=('standard', 'development'), default='development')
    p.add_argument('--guest-workspace', choices=('bounded', 'full', 'none'), default='bounded',
                   help='selected guest environment; none retains the original desktop client')
    p.add_argument('--guest-plumbing-policy', choices=('optional', 'disabled'), default='optional')
    p.add_argument('--guest-sources-policy', choices=('optional', 'disabled'), default='optional')
    p.add_argument('--guest-audio-policy', choices=('optional', 'disabled'), default='optional')
    p.add_argument('--guest-network-policy', choices=('optional', 'disabled'), default='optional')
    p.add_argument('--vision-policy', choices=('optional', 'disabled'), default='optional')
    p.add_argument('--guest-device', action='append', default=[], help='/dev/NAME:read|readwrite (bounded)')
    p.add_argument('--guest-service', action='append', default=[], help='/srv/NAME:/n/NAME:read|readwrite (bounded)')
    p.add_argument('--guest-seconds', type=int, default=300)
    p.add_argument('--guest-output-bytes', type=int, default=1024)
    p.add_argument('--guest-jobs', type=int, default=4)
    args = p.parse_args()
    if not 1 <= args.guest_timeout <= 3600:
        p.error("guest timeout must be from 1 to 3600 seconds")
    if not math.isfinite(args.timeout) or args.timeout < 0:
        p.error("timeout must be finite and nonnegative")
    if not math.isfinite(args.model_io_timeout) or args.model_io_timeout <= 0:
        p.error("model I/O timeout must be finite and positive")
    args.disk = args.disk.expanduser().resolve()
    RUNTIME.mkdir(exist_ok=True)
    with open(RUNTIME / "session.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("A Nueve session launcher is already running. Use its terminal.")
            return 0
        try:
            run(args)
        except KeyboardInterrupt:
            print("Host session stopped. QEMU was left running.")
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Nueve startup: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
