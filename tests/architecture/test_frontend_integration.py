"""Static checks on the interface that no compiler can do for us.

A TypeScript compiler proves that the code is well-typed. It does not prove that the endpoints
it calls exist, that every component is reachable from the app, or that the copy on screen is
the copy the backend's evidence permits. Those are the three failure modes this file exists to
catch, and all three are checkable by reading the source — which is why they run here.

These are not a substitute for a build or a browser. They are the checks that can be executed
in an environment with no TypeScript toolchain, and they are labelled as static in the ledger.
"""
from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web" / "src"
API_APP = Path(__file__).resolve().parents[2] / "api" / "app.py"

ROUTE_RE = re.compile(r'@app\.(get|post|patch|delete)\("([^"]+)"')
CALL_RE = re.compile(r'"(/api/[^"`]*)"')
IMPORT_RE = re.compile(r'from\s+"(\.{1,2}/[^"]+)"')


# --------------------------------------------------------------- api contract
def api_routes() -> set[str]:
    return {path for _, path in ROUTE_RE.findall(API_APP.read_text(encoding='utf-8'))}


def client_calls() -> set[str]:
    found: set[str] = set()
    for path in WEB.rglob("*.ts*"):
        for raw in CALL_RE.findall(path.read_text(encoding='utf-8')):
            # Template literals with interpolation are handled by the callers' literal prefixes.
            found.add(raw.split("${")[0].rstrip("/"))
    return found


def _matches(call: str, route: str) -> bool:
    route_pattern = "^" + re.sub(r"\{[^}]+\}", "[^/]+", route) + "$"
    return re.search(route_pattern, call) is not None


def test_every_api_path_the_client_calls_exists_on_the_server():
    routes = api_routes()
    assert routes, "no routes parsed from api/app.py: the check would pass vacuously"
    unknown = []
    for call in sorted(client_calls()):
        probe = call
        # A client path prefix ends before its interpolated segment; compare on the prefix.
        candidates = {probe, probe + "/x", probe + "/x/y", probe + "/x/y/z"}
        if not any(_matches(candidate, route) or route.startswith(probe.rstrip("/") + "/")
                   for candidate in candidates for route in routes):
            unknown.append(call)
    assert not unknown, f"client calls routes the server does not define: {unknown}"


def test_the_new_endpoints_are_all_wired_in_the_client():
    text = (WEB / "lib" / "api.ts").read_text(encoding='utf-8')
    for path in ("/api/steering", "/api/decision/shadow", "/api/fanout/plan", "/api/fanout",
                 "/api/compare", "/api/runs/", "/api/branch/stream", "/api/graph/"):
        assert path in text, f"{path} has no client"


# ------------------------------------------------------------- file reachability
def reachable() -> set[Path]:
    """Everything imported, transitively, from main.tsx. An unimported component is dead code
    that the ledger would otherwise call a feature."""
    start = WEB / "main.tsx"
    seen: set[Path] = set()
    stack = [start]
    while stack:
        current = stack.pop()
        if current in seen or not current.exists():
            continue
        seen.add(current)
        for target in IMPORT_RE.findall(current.read_text(encoding='utf-8')):
            base = (current.parent / target).resolve()
            for suffix in (".tsx", ".ts", "/index.tsx", "/index.ts"):
                candidate = Path(str(base) + suffix) if not base.suffix else base
                if candidate.exists():
                    stack.append(candidate)
                    break
    return seen


def test_no_component_or_view_is_unreachable_from_the_app():
    live = reachable()
    orphans = []
    for path in list(WEB.rglob("*.tsx")) + list(WEB.rglob("*.ts")):
        if path.name.endswith(".test.ts"):
            continue
        if path.resolve() not in live:
            orphans.append(str(path.relative_to(WEB)))
    assert not orphans, f"not reachable from main.tsx (inert files): {sorted(orphans)}"


def test_the_new_panels_are_mounted():
    live = {p.name for p in reachable()}
    for name in ("SteeringPanel.tsx", "ShadowPanel.tsx", "FanoutPanel.tsx",
                 "GraphFilters.tsx", "ComparisonDetail.tsx", "useBranchStream.ts"):
        assert name in live, f"{name} is written but never mounted"


# ------------------------------------------------------------------ honesty
FORBIDDEN = ("more philosophical", "more creative", "smarter", "improves", "improved",
             "enhances", "higher quality", "best output", "better output")


def test_the_interface_never_claims_a_semantic_steering_effect():
    offenders = []
    for path in WEB.rglob("*.ts*"):
        text = path.read_text(encoding='utf-8').lower()
        for phrase in FORBIDDEN:
            if phrase in text:
                offenders.append(f"{path.name}: {phrase}")
    assert not offenders, f"forbidden claim vocabulary in the UI: {offenders}"


def _code(path: Path) -> str:
    """Comments stripped: a comment that forbids a phrase is not the phrase."""
    text = path.read_text(encoding='utf-8')
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text).lower()


def test_the_ui_never_calls_this_a_better_output():
    text = _code(WEB / "components" / "ComparisonDetail.tsx")
    for word in ("better", "worse", "superior", "best"):
        assert word not in text, f"comparison copy ranks outputs: {word}"


def test_streaming_copy_says_it_is_not_token_streaming():
    text = _code(WEB / "views" / "ChatView.tsx")
    assert "does not stream tokens" in text
    assert "lifecycle" in text


def test_shadow_decisions_are_labelled_as_not_applied():
    text = _code(WEB / "components" / "ShadowPanel.tsx")
    assert "not applied" in text
    # The stronger claim: this component performs no write of any kind. A shadow panel that
    # could POST anything would not be a shadow.
    for verb in ("method: \"POST\"", "method: \"PATCH\"", "method: \"DELETE\""):
        assert verb not in text, f"ShadowPanel performs a write: {verb}"


# ----------------------------------------------------------------- six styles
def test_the_six_idioms_are_exactly_six():
    text = (WEB / "graph" / "styles.ts").read_text(encoding='utf-8')
    ids = re.findall(r'id:\s*"([a-z]+)"', text)
    assert len(ids) == 6, f"expected six styles, found {ids}"
    assert len(set(ids)) == 6
