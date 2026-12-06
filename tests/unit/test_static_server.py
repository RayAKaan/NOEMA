"""Tests for the static file server that serves the built web client.

Why this file exists
--------------------
`web/dist/` is a generated artifact and is deliberately **not** committed. That choice is only
safe if the server fails in a way a developer can act on when the artifact is missing, and if
the server serves the vendored type files without needing a duplicate copy of them in the
repository. Both are asserted here, with no browser required.

Run: python3 -m pytest tests/unit/test_static_server.py -q
"""
from __future__ import annotations

import http.client
import json
import socket
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from web import static_server

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def server() -> Iterator[str]:
    """Serve the real `web/` tree on a throwaway port for this module."""
    port = _free_port()
    httpd = static_server.ThreadedServer(("127.0.0.1", port), static_server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def get(host: str, path: str) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, timeout=10)
    conn.request("GET", path)
    resp = conn.getresponse()
    body = resp.read()
    headers = {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    return resp.status, headers, body


def test_index_is_served(server: str) -> None:
    status, _headers, body = get(server, "/")
    assert status == 200
    assert b"<div id=\"root\">" in body
    # No third-party origin may be referenced by the document that ships.
    lowered = body.lower()
    assert b"fonts.googleapis.com" not in lowered
    assert b"fonts.gstatic.com" not in lowered


def test_fonts_are_served_from_the_vite_static_directory(server: str) -> None:
    """`web/public/fonts/` is the only copy; the server must reach into it."""
    expected = sorted(p.name for p in (WEB / "public" / "fonts").glob("*.woff2"))
    assert expected, "the vendored font set is missing from web/public/fonts"
    for name in expected:
        status, headers, body = get(server, f"/fonts/{name}")
        assert status == 200, f"{name} did not serve: {status}"
        assert headers["content-type"] == "font/woff2"
        assert len(body) > 1000
        assert headers.get("cache-control") == "no-store"


def test_traversal_cannot_leave_the_document_root(server: str) -> None:
    """A traversal attempt must not read the repository outside `web/`.

    Measured before the allow-list existed: `/fonts/..%2f..%2fpackage.json` was normalised to
    `web/package.json` and served with 200. Nothing escaped `web/` (the resolver clamps at the
    root), but the working tree — manifests, sources, and the dependency directory — was
    reachable over a socket bound to 0.0.0.0. These paths must all be refused now.
    """
    attempts = (
        "/fonts/..%2f..%2f..%2fpackage.json",  # resolves above web/
        "/..%2fpackage.json",
        "/package.json",
        "/tsconfig.json",
        "/src/main.tsx",
        "/node_modules/react/package.json",
        "/public/fonts/inter.woff2",  # served at /fonts/, not from its Vite location
        "/static_server.py",
    )
    for attempt in attempts:
        status, _, body = get(server, attempt)
        assert status in (403, 404, 405), f"{attempt} was served: {status}"
        assert b"devDependencies" not in body, f"{attempt} leaked a manifest"


def test_only_site_paths_are_public(server: str) -> None:
    """The allow-list is the contract: document, built bundle, vendored fonts."""
    assert get(server, "/")[0] == 200
    assert get(server, "/index.html")[0] == 200
    for name in sorted(p.name for p in (WEB / "public" / "fonts").glob("*.woff2")):
        assert get(server, f"/fonts/{name}")[0] == 200


def test_missing_bundle_fails_loudly_and_says_how_to_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A blank page is the worst possible failure mode; a build hint is the best cheap one.

    `web/dist/` is not committed, so a fresh clone reaches this path before it reaches any
    other. The case is simulated against an empty document root rather than by deleting the
    developer's build, so the test is independent of local state.
    """
    (tmp_path / "index.html").write_text("<!DOCTYPE html><div id=\"root\"></div>")
    monkeypatch.setattr(static_server, "ROOT", tmp_path)
    monkeypatch.setattr(static_server, "FONT_DIR", tmp_path / "missing-fonts")

    port = _free_port()
    httpd = static_server.ThreadedServer(("127.0.0.1", port), static_server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        status, headers, body = get(f"127.0.0.1:{port}", "/dist/noema.js")
    finally:
        httpd.shutdown()
        httpd.server_close()

    assert status == 503, "a missing bundle must not masquerade as a 404"
    assert b"build:single" in body, "the failure must say how to build"
    assert headers["content-type"].startswith("text/plain")


def test_api_paths_are_proxied_not_served_from_disk(server: str) -> None:
    """`/api/*` must never fall through to the file server."""
    status, headers, body = get(server, "/api/health")
    # The upstream in this test process may or may not be running; either way the response is
    # JSON from the proxy layer, never an HTML file listing.
    assert headers["content-type"].startswith("application/json")
    payload = json.loads(body)
    assert status in (200, 502), payload


# --------------------------------------------------------------------------- design tokens
def test_css_tokens_agree_with_the_documented_python_module() -> None:
    """`web/design_tokens.py` is the documented source of truth; the CSS must mirror it.

    They drifted in Phase 0.9.1: the contrast fix raised three values in `tokens.css` and left
    the Python module — the file whose docstring says it is the source of truth — describing the
    old, failing palette. Anything (or anyone) reading that module would have got the wrong
    numbers, so the two are now compared here rather than trusted to stay in step.
    """
    import re

    from web.design_tokens import DESIGN_TOKENS

    css = (WEB / "src" / "styles" / "tokens.css").read_text(encoding='utf-8')
    live = {
        name: value.lower().replace(" ", "")
        for name, value in re.findall(r"(--[a-z-]+):\s*(#[0-9a-fA-F]{6}|rgba?\([^)]+\))", css)
    }
    mismatched = []
    for group in DESIGN_TOKENS.values():
        for py_name, py_value in group.items():
            if not py_name.startswith("--noema-"):
                continue
            short = "--" + py_name[len("--noema-"):]
            if short not in live:
                continue
            if live[short] != py_value.lower().replace(" ", ""):
                mismatched.append((short, py_value, live[short]))
    assert mismatched == [], f"tokens.css disagrees with design_tokens.py: {mismatched}"
