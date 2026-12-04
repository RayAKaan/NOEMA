"""The manuscript's contract, checked against the routes that serve it.

A client that calls a route the server does not expose is the failure mode this guards: it
compiles, it type-checks, and it fails at runtime in front of the user.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "api" / "app.py"
CLIENT = ROOT / "web" / "src" / "lib" / "api.ts"


def _routes() -> set[str]:
    text = API.read_text(encoding="utf-8")
    found = set()
    for match in re.finditer(r'@app\.(get|post|patch|delete|put)\("([^"]+)"', text):
        found.add(re.sub(r"\{[^}]*\}", "{}", match.group(2)))
    return found


def test_every_document_route_the_client_calls_exists():
    routes = _routes()
    client = CLIENT.read_text(encoding="utf-8")
    called = set()
    for raw in re.findall(r'`(\/api\/documents[^`]*)`', client):
        # Only an `encodeURIComponent(...)` interpolation is a path segment; anything else is a
        # query string being appended (`/api/documents${query}`).
        path = re.sub(r"\$\{[^}]*encodeURIComponent[^}]*\}", "{}", raw)
        path = re.sub(r"\$\{[^}]*\}", "", path).split("?")[0]
        called.add(path)
    assert called, "no document calls found — the client was renamed without updating this test"
    for path in called:
        assert path in routes, f"{path} is called by the client but not served"


def test_the_document_routes_are_the_four_we_expect():
    routes = _routes()
    assert "/api/documents" in routes            # list + create
    assert "/api/documents/{}" in routes         # get + patch
    assert "/api/documents/{}/export" in routes


def test_the_patch_route_is_the_only_mutator():
    """A second write path would be a second set of authorship rules."""
    text = API.read_text(encoding="utf-8")
    document_routes = re.findall(r'@app\.(\w+)\("(\/api\/documents[^"]*)"', text)
    mutators = [(method, path) for method, path in document_routes if method in {"patch", "put", "delete"}]
    assert mutators == [("patch", "/api/documents/{document_id}")], mutators
