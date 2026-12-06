"""Static file server for the NOEMA web client.

Serves `web/` and proxies `/api/*` to the FastAPI app so the browser only ever talks to one
origin. That matters because the preview iframe cannot reach localhost directly: all
browser-facing code uses relative URLs, and this server forwards them.

Run: python3 -m web.static_server --port 8000
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import posixpath
import socketserver
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
#: The vendored type files live in Vite's static directory. Serving them from there means the
#: repository holds exactly one copy of each `.woff2` (the single-file build copies them into
#: `dist/fonts/`), instead of the hand-maintained duplicate this server used to require.
FONT_DIR = ROOT / "public" / "fonts"
#: The built bundle. Deliberately not committed (see web/.gitignore) — a stale bundle in git is
#: how a "fixed" defect reappears on someone else's machine.
#: Only these paths are ever served as files. Everything else in `web/` — `src/`, `node_modules/`,
#: `package.json`, `tsconfig.json`, the `.py` sources, the raw `public/` tree — exists for
#: development and is not part of the shipped site. An allow-list is used rather than a deny-list
#: because the failure mode of forgetting a name should be "404", not "served the dependency
#: tree over a 0.0.0.0 socket". Measured on this server before the change: a request for
#: `/fonts/..%2f..%2fpackage.json` returned `web/package.json`.
PUBLIC_PREFIXES = ("/dist/", "/fonts/")
PUBLIC_EXACT = ("/", "/index.html")

BUILD_HINT = (
    "The web bundle has not been built.\n"
    "Run: npm --prefix web install && npm --prefix web run build:single\n"
)
#: Where `/api/*` is forwarded. Override with `--api` (the Playwright suite points it at its
#: own throwaway API instance so it can never run against a developer's live server).
API_BASE = os.environ.get("NOEMA_API_BASE", "http://127.0.0.1:8001")


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"{self.address_string()} - {fmt % args}\n")

    def translate_path(self, path: str) -> str:
        """Resolve a request path inside the document root, or refuse it.

        Measured vulnerability this closes: `GET /fonts/..%2f..%2fpackage.json` returned
        `web/package.json` with 200. The font handler rejected the name (it is not a `.woff2`),
        and then `SimpleHTTPRequestHandler` unquoted `%2f` and walked out of the document root.
        In this repository that leaked a manifest; the same hole would serve anything the
        process can read, so it is fixed at the resolver rather than at each caller.

        The base implementation already normalises `..` segments and percent-escapes, but it
        does so *after* unquoting, and it never checks the result against the root. This version
        unquotes once, normalises, and then resolves the candidate path and compares it to the
        document root — an escaped path resolves outside and is refused.
        """
        raw = urllib.parse.unquote(path.split("?", 1)[0].split("#", 1)[0])
        # Collapse duplicate slashes and resolve `..`/`.` lexically before touching the disk.
        cleaned = posixpath.normpath("/" + raw.replace("\\", "/").lstrip("/")).lstrip("/")
        candidate = (ROOT / cleaned)
        try:
            resolved = candidate.resolve()
        except OSError:  # pragma: no cover - defensive
            return str(ROOT / "__refused__")
        if resolved != ROOT.resolve() and ROOT.resolve() not in resolved.parents:
            return str(ROOT / "__refused__")
        return str(candidate)

    def _proxy(self, method: str) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        url = API_BASE + self.path
        req = urllib.request.Request(url, data=body, method=method)
        for header in ("Content-Type", "Accept"):
            if self.headers.get(header):
                req.add_header(header, self.headers[header])
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type",
                                 resp.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            self.send_response(exc.code)
            self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except urllib.error.URLError as exc:
            payload = json.dumps({"detail": {"code": "UPSTREAM_DOWN",
                                             "detail": str(exc)}}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    def _serve_font(self) -> bool:
        """Serve `/fonts/<name>.woff2` from the Vite static directory.

        Returns False when the path is not a font this server knows about, so the caller falls
        through to the normal document root.
        """
        name = urllib.parse.unquote(self.path.split("?", 1)[0]).rsplit("/", 1)[-1]
        # A font name is one path segment ending in `.woff2`. Anything with a separator left in
        # it, or a leading dot, is not a font this server knows about.
        if not name.endswith(".woff2") or name.startswith(".") or "/" in name or "\\" in name:
            return False
        candidate = FONT_DIR / name
        if not candidate.is_file():
            return False
        payload = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "font/woff2")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        return True

    def _missing_bundle(self, path: str) -> bool:
        """Answer 503 with instructions when `/dist/noema.*` is requested and absent.

        Without this the server returned 404 for the script, the page stayed blank, and the
        only symptom was "the UI is white". A build instruction in the response body is a
        better failure than a silent one, and the browser suite asserts on it.
        """
        if not path.startswith("/dist/noema."):
            return False
        if (ROOT / path.lstrip("/")).is_file():
            return False
        payload = BUILD_HINT.encode()
        self.send_response(503)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        return True

    def _is_public(self, path: str) -> bool:
        """True when `path` names something the shipped site is allowed to serve."""
        # `normpath` keeps the leading `//` of an absolute path (POSIX allows it to mean
        # implementation-defined), so the double slash is collapsed explicitly before use.
        raw = "/" + urllib.parse.unquote(path.split("?", 1)[0]).lstrip("/")
        clean = posixpath.normpath(raw)
        while clean.startswith("//"):
            clean = clean[1:]
        clean = "/" if clean in ("", ".") else clean
        if ".." in clean.split("/"):
            return False
        if clean in PUBLIC_EXACT:
            return True
        return any(clean.startswith(prefix) for prefix in PUBLIC_PREFIXES)

    def do_GET(self) -> None:
        if self.path.startswith("/api/"):
            return self._proxy("GET")
        if self.path.startswith("/fonts/") and self._serve_font():
            return None
        if self._missing_bundle(self.path.split("?", 1)[0]):
            return None
        if not self._is_public(self.path):
            # Not part of the site: answer like any other absent file. No body, so a probe
            # learns nothing about what does exist in the working tree.
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        return super().do_GET()

    def do_POST(self) -> None:
        if self.path.startswith("/api/"):
            return self._proxy("POST")
        self.send_error(405)

    # The API is not GET/POST only: documents are updated with PATCH (append/edit), and the
    # proxy is the browser's single origin. Before these existed, `PATCH /api/documents/{id}`
    # reached `BaseHTTPRequestHandler`, which answers 501 with an HTML error page; the client
    # then failed to parse it as JSON and the manuscript silently never gained the segment.
    def do_PATCH(self) -> None:
        if self.path.startswith("/api/"):
            return self._proxy("PATCH")
        self.send_error(405)

    def do_PUT(self) -> None:
        if self.path.startswith("/api/"):
            return self._proxy("PUT")
        self.send_error(405)

    def do_DELETE(self) -> None:
        if self.path.startswith("/api/"):
            return self._proxy("DELETE")
        self.send_error(405)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--api", default=None,
                        help="API base URL to proxy /api/* to (default $NOEMA_API_BASE)")
    args = parser.parse_args()
    global API_BASE
    if args.api:
        API_BASE = args.api
    with ThreadedServer((args.host, args.port), Handler) as httpd:
        print(f"NOEMA web on http://{args.host}:{args.port} (proxying /api -> {API_BASE})")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
