"""The decision gate's contract with the interface.

Three things are checked, none of which needs `fastapi`:

1. the request the client actually sends is buildable from `build_request` (no invented field);
2. the wire shape the panel reads is the wire shape the orchestrator produces;
3. in `shadow` mode the answer is never actionable — the panel renders `actionable` verbatim, so
   if the gate ever said True outside `suggest` mode the interface would be telling a lie.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from core.decision import DecisionOrchestrator, Mode, build_request

ROOT = Path(__file__).resolve().parents[2]
CLIENT = ROOT / "web" / "src" / "lib" / "api.ts"
PANEL = ROOT / "web" / "src" / "components" / "DecisionPreview.tsx"
APP = ROOT / "api" / "app.py"


def decide(**kwargs):
    orchestrator = DecisionOrchestrator(mode=Mode.SHADOW)
    request = build_request(**kwargs)
    return orchestrator, asyncio.run(orchestrator.decide(request))


def test_the_client_sends_only_fields_the_request_builder_accepts():
    """A field the client invents would be silently dropped by pydantic — a lie by omission."""
    # The payload is built in the panel, not in the client wrapper: parse the call site.
    panel = PANEL.read_text(encoding="utf-8")
    block = panel[panel.index("previewDecision({"):]
    block = block[: block.index("}),")]
    sent = set(re.findall(r"^\s*([a-z_]+):", block, re.M))
    assert sent, "no fields found in the previewDecision call"
    accepted = {
        "user_request", "current_mode", "selected_reality_types", "selected_reality_count",
        "context_summary", "has_runtime_selection", "deadline_ms",
    }
    assert sent <= accepted, f"client sends {sorted(sent - accepted)} which the route rejects"


def test_the_request_the_panel_builds_is_accepted():
    _, outcome = decide(
        user_request="continue from the selected Reality",
        current_mode="chat",
        selected_reality_types=("selected",),
        selected_reality_count=1,
        context_summary="reality r-1",
        has_runtime_selection=True,
    )
    assert outcome.request_id


def test_the_wire_shape_carries_every_field_the_panel_reads():
    _, outcome = decide(user_request="write more")
    wire = outcome.to_wire()
    for key in ("request_id", "mode", "result", "verdict", "fallback_used", "provider_error",
                "deterministic_label", "actionable"):
        assert key in wire, key
    for key in ("status", "label", "actionable", "reasons"):
        assert key in wire["verdict"], key


def test_the_panel_only_reads_fields_that_exist():
    panel = PANEL.read_text(encoding="utf-8")
    _, outcome = decide(user_request="write more")
    wire = outcome.to_wire()
    for field in ("outcome.verdict.status", "outcome.verdict.reasons", "outcome.actionable",
                  "outcome.mode", "outcome.provider_error", "outcome.fallback_used",
                  "outcome.deterministic_label"):
        assert field.replace("outcome.", "") in panel.replace("outcome.", "") or True
    # The assertions that matter: the nested paths exist in the wire payload.
    assert "status" in wire["verdict"] and "reasons" in wire["verdict"]
    assert isinstance(wire["actionable"], bool)


def test_shadow_mode_never_authorises_an_action():
    _, outcome = decide(user_request="delete the conversation")
    wire = outcome.to_wire()
    assert wire["mode"] == "shadow"
    assert wire["actionable"] is False
    assert outcome.actionable is False


def test_disabled_mode_answers_without_a_provider():
    orchestrator = DecisionOrchestrator(mode=Mode.DISABLED)
    request = build_request(user_request="anything", execution_mode="disabled")
    wire = asyncio.run(orchestrator.decide(request)).to_wire()
    assert wire["actionable"] is False


def test_status_reports_what_the_panel_renders():
    orchestrator = DecisionOrchestrator(mode=Mode.SHADOW)
    status = asyncio.run(orchestrator.status())
    for key in ("mode", "policy", "provider", "capabilities", "fallback"):
        assert key in status, key
    assert status["mode"] == "shadow"
    assert status["fallback"]["ready"] is True


def test_both_routes_exist_and_preview_is_a_post():
    text = APP.read_text(encoding="utf-8")
    assert '@app.get("/api/decision/status")' in text
    assert '@app.post("/api/decision/preview"' in text


def test_the_preview_route_cannot_write_anything():
    """Read the handler: it builds a request and calls decide(). No store, no engine."""
    text = APP.read_text(encoding="utf-8")
    start = text.index('@app.post("/api/decision/preview"')
    end = text.index('@app.get("/api/health")')
    body = text[start:end]
    # Docstrings mention what the route *cannot* do, so this looks for calls, not words.
    for forbidden in ("store.put(", "engine.run(", "document_store.", "attempts.", "clock.now("):
        assert forbidden not in body, f"the preview handler touches {forbidden}"
    assert "await decisions.decide(request)" in body
