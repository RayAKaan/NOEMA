#!/usr/bin/env python3
"""Launch NOEMA locally: one command, one URL, clean shutdown.

    .\\noema.ps1                      # http://127.0.0.1:8000
    .\\noema.ps1 --open               # ...and open the browser
    .\\noema.ps1 --store D:\\noema-data # choose where Realities are persisted
    .\\noema.ps1 --api-port 8011 --web-port 8010

Why two processes
-----------------
The API is FastAPI/uvicorn. The web client is plain files (`web/`) plus a tiny static server that
also proxies `/api/*`, so the browser only ever talks to one origin. This launcher starts both,
waits for the *proxied* `/api/health` (not an arbitrary sleep), and stops both on Ctrl+C.

The default inference adapter is the project's deterministic `fakemodel`: generation is
simulated and labelled as such in the UI. Real weights are a separate, explicit opt-in.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(sys.executable)
DEFAULT_STORE = ROOT / "data"


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def health(url: str, timeout: float = 2.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            if r.status == 200:
                return json.loads(r.read())
    except (OSError, ValueError):
        return None
    return None


def tail(path: Path, lines: int = 25) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(text[-lines:])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch NOEMA locally.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--api-port", type=int, default=8001)
    parser.add_argument("--web-port", type=int, default=8000)
    parser.add_argument("--store", default=str(DEFAULT_STORE),
                        help=f"where Realities persist (default: {DEFAULT_STORE})")
    parser.add_argument("--open", action="store_true", help="open the browser when ready")
    args = parser.parse_args(argv)

    if not (ROOT / "web" / "dist" / "noema.js").is_file():
        print("noema: the web bundle is missing.\n"
              "       Build it once:  cd web && npm ci && npm run build:single", file=sys.stderr)
        return 2

    for port, name in ((args.api_port, "API"), (args.web_port, "web")):
        if not port_free(args.host, port):
            print(f"noema: port {port} ({name}) is already in use. Stop that process, or pass "
                  f"--{'api-' if name == 'API' else 'web-'}port to choose another.", file=sys.stderr)
            return 4

    store = Path(args.store).resolve()
    logs = store / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, NOEMA_STORE_DIR=str(store), PYTHONIOENCODING="utf-8")

    api_log = open(logs / "api.log", "a", encoding="utf-8")  # noqa: SIM115 - closed in finally
    web_log = open(logs / "web.log", "a", encoding="utf-8")  # noqa: SIM115 - closed in finally
    api = subprocess.Popen(
        [str(PY), "-m", "uvicorn", "api.app:create_app", "--factory",
         "--host", args.host, "--port", str(args.api_port), "--log-level", "info"],
        cwd=str(ROOT), env=env, stdout=api_log, stderr=subprocess.STDOUT)
    web = subprocess.Popen(
        [str(PY), "web/static_server.py", "--port", str(args.web_port),
         "--host", args.host, "--api", f"http://{args.host}:{args.api_port}"],
        cwd=str(ROOT), env=env, stdout=web_log, stderr=subprocess.STDOUT)

    url = f"http://{args.host}:{args.web_port}"
    try:
        info = None
        deadline = time.time() + 60
        while time.time() < deadline:
            if api.poll() is not None:
                print("noema: the API exited during startup:\n" + tail(logs / "api.log"),
                      file=sys.stderr)
                return 5
            if web.poll() is not None:
                print("noema: the web server exited during startup:\n" + tail(logs / "web.log"),
                      file=sys.stderr)
                return 5
            info = health(f"{url}/api/health")
            if info:
                break
            time.sleep(0.5)
        if not info:
            print("noema: the servers did not become healthy within 60s.\n"
                  "--- api.log ---\n" + tail(logs / "api.log") + "\n"
                  "--- web.log ---\n" + tail(logs / "web.log"), file=sys.stderr)
            return 6

        print("\nNOEMA is running")
        print(f"  open:    {url}")
        print(f"  adapter: {info.get('adapter')} ({info.get('model')})"
              + ("  [simulated]" if info.get("simulated") else ""))
        print(f"  store:   {info.get('store_dir')}")
        print(f"  logs:    {logs}")
        print("  stop:    press Ctrl+C\n")

        if args.open:
            webbrowser.open(url)

        while True:
            if api.poll() is not None:
                print("noema: the API stopped:\n" + tail(logs / "api.log"), file=sys.stderr)
                return 5
            if web.poll() is not None:
                print("noema: the web server stopped:\n" + tail(logs / "web.log"), file=sys.stderr)
                return 5
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nnoema: stopping...")
        return 0
    finally:
        for proc in (web, api):
            if proc.poll() is None:
                proc.terminate()
        for proc in (web, api):
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        api_log.close()
        web_log.close()


if __name__ == "__main__":
    raise SystemExit(main())
