"""Host-owned registry. Guest input can select names, never configure adapters."""
import re


class BackendRegistry:
    def __init__(self, backends, default):
        if (not 1 <= len(backends) <= 16 or default not in backends
                or any(not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name)
                       for name in backends)):
            raise ValueError("registry requires 1–16 backend names and a registered default")
        self.backends = dict(backends)
        self.default = default

    def get(self, name):
        if name not in self.backends:
            raise ValueError("unknown backend; read /backends for registered names")
        return self.backends[name]

    def describe(self, name):
        backend = self.get(name)
        describe = getattr(backend, "capabilities", None)
        # Explicit adapter metadata only; never serialize adapter attributes,
        # endpoints, environment, executable argv, authentication, or repr().
        return {"name": name, **(describe() if describe else {
            "kind": "custom", "model": None, "guest_namespace": None,
            "writable_scope": None, "operations": ["chat"], "limits": {}})}


def guest_capabilities(files, native=False):
    if files is None:
        return {"guest_namespace": None, "writable_scope": None,
                "operations": ["chat"]}
    return {
        "guest_namespace": {"guest_path": files.guest_path, "host_path": files.root},
        "writable_scope": files.guest_path,
        "operations": (["chat", "list", "read", "create", "write", "truncate", "mkdir", "remove"]
                       if native else ["chat", "guest_list", "guest_read", "guest_write",
                                       "guest_edit", "guest_mkdir"]),
    }
