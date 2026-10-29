import argparse
import asyncio
import logging
import math
import os
import json
import urllib.request
import subprocess

from .backends import Codex, Echo, Ollama
from .ninep import serve
from .protocol import Agent
from .guestfiles import GuestFiles, GuestMountError
from .web import WebTools
from .windows import WindowTools
from .resources import ResourceRegistry, ResourceTools
from .policy import Policy, Budgets
from .workspace import WorkspaceConfig, WorkspaceBroker, WorkspaceResource


def discover_model():
    result = subprocess.run(["ollama", "list"], check=True, capture_output=True, text=True, timeout=10)
    models = [line.split()[0] for line in result.stdout.splitlines()[1:] if line.strip()]
    qwen = [name for name in models if "qwen" in name.lower()]
    if len(qwen) != 1:
        raise ValueError("set --model to an exact installed model identifier from ollama list")
    return qwen[0]


def model_features(url,model):
    request=urllib.request.Request(url.rstrip('/')+'/api/show',json.dumps({'model':model}).encode(),{'Content-Type':'application/json'})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request,timeout=10) as response:
        raw=response.read(1048577)
    if len(raw)>1048576:raise ValueError('Ollama model metadata exceeds 1 MiB')
    obj=json.loads(raw);features=obj.get('capabilities')
    if not isinstance(features,list) or any(not isinstance(x,str) for x in features):
        raise ValueError('Ollama model metadata has no valid capability list')
    return frozenset(features)


async def main():
    p = argparse.ArgumentParser(description="Serve a scoped agent filesystem over 9P2000")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5640)
    p.add_argument("--backend", choices=("ollama", "echo", "codex"), default=os.getenv("AGENT9_BACKEND", "ollama"))
    p.add_argument("--model", default=os.getenv("AGENT9_MODEL"))
    p.add_argument("--enable-backend", choices=("ollama", "echo", "codex"), action="append", default=[],
                   help="register an additional selectable backend; repeat as needed")
    p.add_argument("--ollama-model", default=os.getenv("AGENT9_OLLAMA_MODEL"),
                   help="Ollama model (otherwise discover installed Qwen)")
    p.add_argument("--codex-model", default=os.getenv("AGENT9_CODEX_MODEL"),
                   help="Codex model (otherwise CLI default)")
    p.add_argument("--ollama-url", default=os.getenv("AGENT9_OLLAMA_URL", "http://127.0.0.1:11434"))
    p.add_argument("--timeout", type=float, default=120, help="overall task seconds; 0 disables the deadline")
    p.add_argument("--model-io-timeout", type=float, default=600, help="finite Ollama socket I/O timeout in seconds")
    p.add_argument('--policy', choices=('strict', 'experimental'), default='strict', help='host-owned workflow policy')
    p.add_argument('--budget-preset', choices=('standard', 'development'), default='standard')
    for flag in ('tool-calls', 'model-replies', 'generated-tokens', 'context-tokens'):
        p.add_argument('--' + flag, type=int, help='finite host override of the budget preset')
    p.add_argument("--web-fetch", action="store_true", help="enable bounded public web fetching for Ollama")
    p.add_argument("--windows", action="store_true", help="enable native-client rio window tools for Ollama")
    p.add_argument("--resources-rio", action="store_true", help="expose filtered rio control/status resources to both backends")
    p.add_argument("--resource-config", help="trusted host JSON file declaring additional bounded native 9P resources")
    p.add_argument("--web-search", choices=("brave",),
                   help="enable Brave search and fetching for Ollama; requires AGENT9_BRAVE_API_KEY")
    p.add_argument("--guest-root", default=os.getenv("AGENT9_GUEST_ROOT"),
                   help="absolute host path of the writable 9P guest subtree")
    p.add_argument("--guest-path", default=os.getenv("AGENT9_GUEST_PATH"),
                   help="corresponding absolute path inside 9front")
    p.add_argument("--codex-workdir", default=os.getenv("AGENT9_CODEX_WORKDIR"),
                   help="absolute Codex cwd (required without --guest-root; must match it in writable mode)")
    p.add_argument("--codex-cli", default=os.getenv("AGENT9_CODEX_CLI", "codex"),
                   help="Codex executable path or command name, without arguments")
    p.add_argument('--host-workdir', help='isolated Debian build/project-copy directory; opt-in host execution and artifact publishing')
    p.add_argument('--host-seconds', type=int, default=300)
    p.add_argument('--guest-workspace', choices=('bounded', 'full'), help='explicit guest execution namespace; disabled unless selected')
    p.add_argument('--guest-plumbing-policy', choices=('optional', 'disabled'), default='optional', help='allow shared guest plumbing at startup')
    p.add_argument('--guest-sources-policy', choices=('optional', 'disabled'), default='optional', help='allow read-only guest sources at startup')
    p.add_argument('--guest-audio-policy', choices=('optional', 'disabled'), default='optional', help='bounded mode: allow Gerard audio startup selection, or forbid it')
    p.add_argument('--guest-network-policy', choices=('optional', 'disabled'), default='optional', help='bounded mode: allow Gerard to choose guest networking at startup, or forbid it')
    p.add_argument('--vision-policy', choices=('optional', 'disabled'), default='optional', help='allow or disable the per-conversation startup choice for model image input')
    p.add_argument('--guest-cwd', help='absolute guest execution working directory; defaults to --guest-path')
    p.add_argument('--guest-device', action='append', default=[], help='/dev/NAME:read or :readwrite, bounded mode only')
    p.add_argument('--guest-service', action='append', default=[], help='/srv/NAME:/n/NAME:read or :readwrite, bounded only')
    p.add_argument('--guest-seconds', type=int, default=300)
    p.add_argument('--guest-output-bytes', type=int, default=1024)
    p.add_argument('--guest-jobs', type=int, default=4)
    args = p.parse_args()
    if not math.isfinite(args.timeout) or args.timeout < 0:
        p.error("timeout must be finite and nonnegative (0 disables the deadline)")
    if not math.isfinite(args.model_io_timeout) or args.model_io_timeout <= 0:
        p.error("model I/O timeout must be finite and positive")
    try:
        policy = Policy(args.policy)
        budgets = Budgets.configured(args.budget_preset, tool_calls=args.tool_calls, model_replies=args.model_replies,
                                     generated_tokens=args.generated_tokens, context_tokens=args.context_tokens)
    except ValueError as exc:
        p.error(str(exc))
    if not args.guest_workspace and (args.guest_cwd or args.guest_device or args.guest_service):
        p.error('guest cwd/device/service configuration requires --guest-workspace')
    files = None
    if args.guest_root or args.guest_path:
        try:
            files = GuestFiles(args.guest_root, args.guest_path)
            files.verify_mount()
        except (OSError, ValueError, GuestMountError) as exc:
            p.error(str(exc))
    resources = None
    workspace = None
    try:
        backends = {}
        if args.guest_workspace:
            if not files:
                p.error('guest execution requires an explicitly verified --guest-root/--guest-path workspace')
            devices = []
            for value in args.guest_device:
                if ':' not in value:
                    p.error('guest device requires /dev/NAME:read or :readwrite')
                devices.append(tuple(value.rsplit(':', 1)))
            services = []
            for value in args.guest_service:
                parts = value.split(':')
                if len(parts) != 3:
                    p.error('guest service requires /srv/NAME:/n/NAME:read or :readwrite')
                services.append(tuple(parts))
            if args.guest_workspace == 'full' and (devices or services):
                p.error('full-guest mode inherits guest identity permissions; device filters apply only in bounded mode')
            cwd = args.guest_cwd or files.guest_path
            if args.guest_workspace == 'bounded' and cwd != files.guest_path:
                p.error('initial bounded profile cwd must match the verified --guest-path subtree')
            workspace = WorkspaceBroker(WorkspaceConfig(args.guest_workspace, cwd, tuple(devices),
                args.guest_seconds, args.guest_output_bytes, args.guest_jobs, services=tuple(services), network_policy=args.guest_network_policy, audio_policy=args.guest_audio_policy, plumbing_policy=args.guest_plumbing_policy, sources_policy=args.guest_sources_policy), files=files)
        if args.resources_rio or args.resource_config:
            resources = ResourceRegistry.configure(args.resources_rio, files, args.resource_config)
        if workspace:
            if resources:
                if 'workspace' in resources.resources:
                    p.error('workspace resource name is reserved when guest execution is enabled')
                resources.resources['workspace'] = WorkspaceResource(workspace)
                resources = ResourceRegistry(resources.resources)
            else:
                resources = ResourceRegistry({'workspace': WorkspaceResource(workspace)})
        if args.host_workdir:
            from .hostworkspace import HostWorkspace
            try:hostwork=HostWorkspace(args.host_workdir,files,args.host_seconds)
            except (ValueError,OSError) as exc:p.error(str(exc))
            configured=dict(resources.resources) if resources else {}
            if 'host' in configured:p.error('host resource name is reserved')
            configured['host']=hostwork;resources=ResourceRegistry(configured)
        if (args.web_fetch or args.web_search or args.windows) and "ollama" not in [args.backend, *args.enable_backend]:
            p.error("web/window tools require a registered Ollama backend")
        web = WebTools(args.web_search, os.getenv("AGENT9_BRAVE_API_KEY")) if args.web_fetch or args.web_search else None
        for name in dict.fromkeys([args.backend, *args.enable_backend]):
            # Legacy --model belongs only to the default backend. Never pass
            # an Ollama identifier to Codex simply because both are registered.
            model = args.model if name == args.backend else None
            if name == "codex":
                backends[name] = Codex(args.codex_workdir or (files.root if files else None),
                                       args.codex_cli, args.codex_model or model,
                                       args.timeout, files=files, resources=ResourceTools() if resources else None,
                                       policy=policy, budgets=budgets)
            elif name == "echo":
                backends[name] = Echo()
            else:
                selected_model=args.ollama_model or model or discover_model()
                try:features=model_features(args.ollama_url,selected_model)
                except (OSError,ValueError) as exc:p.error(f'Cannot inspect Ollama model capabilities: {exc}')
                backends[name] = Ollama(selected_model,
                                        args.ollama_url, args.timeout, files=files, web=web,
                                        windows=WindowTools(files) if args.windows else None,
                                        resources=ResourceTools() if resources else None, policy=policy, budgets=budgets, io_timeout=args.model_io_timeout, vision="vision" in features)
        agent = Agent(timeout=args.timeout, backends=backends, default_backend=args.backend,
                      enable_windows=args.windows or args.resources_rio, resources=resources, workspace=workspace,
                      vision_policy=args.vision_policy)
        server = await serve(agent, args.host, args.port)
        logging.warning("agent9 listening on %s:%s default=%s backends=%s policy=%s tool_calls=%s model_replies=%s",
                        args.host, args.port, args.backend, ",".join(backends), policy.mode, budgets.tool_calls, budgets.model_replies)
        async with server:
            await server.serve_forever()
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    finally:
        if resources:
            resources.close()
        if files:
            files.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
