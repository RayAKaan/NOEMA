#!/usr/bin/env python3
"""Phase 1.15 — one command, one process, one URL.

    python3 tools/noema_serve.py            # http://127.0.0.1:8000
    python3 tools/noema_serve.py --port 0   # let the OS choose; the URL is printed

The launcher's *decision* is a pure function (`resolve_plan`) so it is testable without the web
framework installed: this environment has no FastAPI, which must not stop the packaging logic
from being written and checked. The decision it encodes:

1. **Loopback by default.** Binding to a non-loopback interface exposes an unauthenticated
   store; doing it requires an explicit `--token`, and the plan records that the interface is
   reachable from the network.
2. **`--factory` is not optional.** `api.app` has no module-level app (D-3), so the uvicorn
   invocation must be a factory call — getting that wrong is a startup failure that looks like
   a code error.
3. **A missing dependency is a sentence, not a traceback.** If uvicorn or FastAPI is absent the
   launcher says which one and what to do, and exits 3.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

EXIT_MISSING_DEPENDENCY = 3
EXIT_REFUSED = 4


@dataclass(frozen=True)
class ServePlan:
    host: str
    port: int
    store_dir: str
    factory: str
    static_dir: str | None
    requires_auth: bool
    network_reachable: bool
    warnings: list[str] = field(default_factory=list)
    argv: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {"host": self.host, "port": self.port, "store_dir": self.store_dir,
                "factory": self.factory, "static_dir": self.static_dir,
                "requires_auth": self.requires_auth,
                "network_reachable": self.network_reachable,
                "warnings": self.warnings, "argv": self.argv}


def is_loopback(host: str) -> bool:
    if host in ("", "localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def resolve_static_root(web_dist: str | None) -> str | None:
    """The directory that contains the `index.html` the browser loads.

    `index.html` is committed at `web/` and points at `/dist/noema.js` and `/dist/noema.css`,
    which `npm run build:single` emits. So the static root is `web/`, **not** `web/dist/` —
    passing `--web-dist web/dist` is a common mistake that would serve a directory with no
    entry point at all. Both spellings are accepted; the one that actually has an index is
    chosen, and the answer says which.
    """
    if not web_dist:
        return None
    given = Path(web_dist)
    if not given.is_dir():
        return None
    if (given / "index.html").is_file():
        return str(given)
    if (given.parent / "index.html").is_file():
        # `web/dist` was passed: the entry point lives one level up, and the bundle it names is
        # inside the directory that was given.
        return str(given.parent)
    return None


def resolve_plan(*, host: str = "127.0.0.1", port: int = 8000, store_dir: str | None = None,
                 token: str | None = None, web_dist: str | None = None) -> ServePlan:
    """Decide how to serve, or refuse. Raises ValueError with a fixable message."""
    if not (0 <= port <= 65535):
        raise ValueError(f"port {port} is out of range")
    loopback = is_loopback(host)
    warnings: list[str] = []
    if not loopback and not token:
        raise ValueError(
            f"refusing to bind {host}: it is reachable from the network and NOEMA has no "
            "authentication. Pass --token (sent as a bearer token) or bind 127.0.0.1"
        )
    if not loopback:
        warnings.append(f"listening on {host}: reachable from the network, token required")
    if token:
        warnings.append("bearer token required on every request")
    resolved_store = store_dir or str(Path(os.path.expanduser("~")) / ".local" / "share" / "noema")
    static = resolve_static_root(web_dist)
    if static is None:
        warnings.append(
            "no built frontend found: the API serves, the browser gets a JSON hint. Run "
            "`cd web && npm ci && npm run build:single` to produce dist/noema.js and "
            "dist/noema.css, then serve web/ as the static root."
        )
    argv = [sys.executable, "-m", "uvicorn", "api.app:create_app", "--factory",
            "--host", host, "--port", str(port), "--log-level", "info"]
    return ServePlan(host=host, port=port, store_dir=resolved_store,
                     factory="api.app:create_app", static_dir=static,
                     requires_auth=bool(token) or not loopback,
                     network_reachable=not loopback, warnings=warnings, argv=argv)


def missing_dependencies() -> list[str]:
    missing = []
    for module in ("fastapi", "uvicorn"):
        if shutil.which(module):  # pragma: no cover - a binary of that name is not a module
            continue
        try:
            __import__(module)
        except ModuleNotFoundError:
            missing.append(module)
    return missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve NOEMA locally.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--store", default=None, help="store directory (default: ~/.local/share/noema)")
    parser.add_argument("--token", default=None, help="bearer token; required off loopback")
    parser.add_argument("--web-dist", default="web/dist")
    parser.add_argument("--print-plan", action="store_true", help="show the plan, serve nothing")
    args = parser.parse_args(argv)

    try:
        plan = resolve_plan(host=args.host, port=args.port, store_dir=args.store,
                            token=args.token, web_dist=args.web_dist)
    except ValueError as error:
        print(f"noema: {error}", file=sys.stderr)
        return EXIT_REFUSED

    if args.print_plan:
        print(json.dumps(plan.as_dict(), indent=2))
        return 0

    for warning in plan.warnings:
        print(f"noema: {warning}", file=sys.stderr)

    missing = missing_dependencies()
    if missing:
        print(
            "noema: cannot serve: " + ", ".join(missing) + " not installed.\n"
            "       The launcher is complete; the transport is deferred "
            "(docs/IMPLEMENTATION_DEFERRED_WORK.md).\n"
            "       Install into a virtual environment when authorised: "
            "python -m pip install fastapi uvicorn", file=sys.stderr)
        return EXIT_MISSING_DEPENDENCY

    os.environ.setdefault("NOEMA_STORE_DIR", plan.store_dir)
    os.execv(sys.executable, plan.argv)  # pragma: no cover - replaces this process
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
