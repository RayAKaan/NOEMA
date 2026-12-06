"""Integration tests: the LAYA HTTP adapter against a stub service, and the API surface.

No LAYA weights are involved. The stub speaks `laya[serve]` 0.5.6's documented wire contract —
`POST /v1/systemone` with `{state, questions, model?}` and a Jev-shaped `{model, answers, usage}`
— so what is tested here is **NOEMA's adapter, mapping and policy gate**, which is the part this
phase can establish on this machine. Whether the real model is accurate is a separate question
that cannot be answered without the weights (see `docs/PHASE_1_3_UPSTREAM_AUDIT.md`).

The stub is deliberately hostile in places: it returns unknown labels, unnormalised
probabilities, truncated usage and 5xx errors, and the tests assert that each one is refused
rather than smoothed over.
"""
from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "fastapi",
    reason="FastAPI is not installed; "
    "the transport is deferred (DW-TRANSPORT), the logic is tested elsewhere",
)

import json

import httpx
from fastapi.testclient import TestClient

from api.app import create_app
from core.decision import (
    DecisionOrchestrator,
    Mode,
    PolicyConfig,
    Status,
    build_request,
    evaluate_policy,
)
from core.decision.errors import (
    InvalidDecisionResponse,
    ProviderTimeout,
    ProviderUnavailable,
)
from core.decision.providers.laya_http import QUESTION_ID, LayaHTTPDecisionProvider
from core.decision.records import DecisionRecordStore
from core.decision.taxonomy import question_definition

CHECKPOINT = "convaiinnovations/laya"
REVISION = "55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851"


def _answer(label: str = "compare_realities", **extra) -> dict:
    payload = {
        "type": "choice",
        "choice": label,
        "confidence": 0.91,
        "probabilities": {label: 0.91, "inspect_reality": 0.09},
    }
    payload.update(extra)
    return payload


def make_client(*, health: dict | None = None, body: dict | None = None,
                status_code: int = 200, delay: float = 0.0,
                seen: list[dict] | None = None) -> httpx.AsyncClient:
    """A stub LAYA service. Records what it was sent so the tests can inspect the wire."""
    health_payload = health if health is not None else {
        "status": "ok", "loaded": ["english"],
        "revisions": {"english": REVISION}, "device": "cpu", "device_is_preference": True,
    }
    response_body = body if body is not None else {
        "model": "english",
        "answers": {QUESTION_ID: _answer()},
        "usage": {"input_tokens": 24, "output_tokens": 0},
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append({"path": request.url.path, "body": request.content.decode()})
        if request.url.path == "/health":
            return httpx.Response(200, json=health_payload)
        if request.url.path == "/v1/systemone":
            if delay:
                import asyncio

                await asyncio.sleep(delay)
            if status_code >= 400:
                return httpx.Response(status_code, json={"detail": "nope"})
            return httpx.Response(200, json=response_body)
        return httpx.Response(404, json={"detail": "unknown path"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler),
                             base_url="http://127.0.0.1:8731")


def provider(**kwargs) -> LayaHTTPDecisionProvider:
    client = make_client(**kwargs)
    return LayaHTTPDecisionProvider(base_url="http://127.0.0.1:8731", model="english",
                                    expected_revision=None, client=client)


# --------------------------------------------------------------------------- health
def test_a_ready_service_reports_the_loaded_checkpoint_and_revision():
    instance = provider()
    health = __import__("asyncio").run(instance.health())
    assert health.ready is True
    assert health.state == "ready"
    assert health.checkpoint_revision == REVISION


def test_a_service_with_no_checkpoint_resident_is_not_ready():
    instance = provider(health={"status": "ok", "loaded": [], "revisions": {}})
    health = __import__("asyncio").run(instance.health())
    assert health.ready is False
    assert health.state == "model_not_loaded"


def test_a_service_serving_another_checkpoint_is_refused():
    instance = provider(health={"status": "ok", "loaded": ["multilingual"], "revisions": {}})
    health = __import__("asyncio").run(instance.health())
    assert health.ready is False
    assert health.state == "wrong_checkpoint"
    assert "multilingual" in health.detail


def test_a_revision_mismatch_is_refused_rather_than_used():
    instance = LayaHTTPDecisionProvider(
        base_url="http://127.0.0.1:8731", model="english",
        expected_revision="0" * 40, client=make_client())
    health = __import__("asyncio").run(instance.health())
    assert health.ready is False
    assert health.state == "wrong_checkpoint"
    assert REVISION in health.detail


def test_an_unauthenticated_service_reports_unauthorized():
    async_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(401)),
        base_url="http://127.0.0.1:8731")
    instance = LayaHTTPDecisionProvider(base_url="http://127.0.0.1:8731", client=async_client)
    health = __import__("asyncio").run(instance.health())
    assert health.state == "unauthorized"


# --------------------------------------------------------------------------- mapping
def test_a_choice_answer_is_mapped_with_its_probabilities():
    instance = provider()
    request = build_request(user_request="compare the last two branches")
    result = __import__("asyncio").run(instance.decide(request))
    assert result.decision.label == "compare_realities"
    assert result.decision.probabilities == {"compare_realities": 0.91, "inspect_reality": 0.09}
    assert result.decision.confidence == 0.91
    assert result.status is Status.SUGGESTED
    assert result.checkpoint_revision == REVISION


def test_the_request_sent_carries_only_the_compact_state_and_a_static_question():
    seen: list[dict] = []
    instance = provider(seen=seen)
    request = build_request(user_request="inspect r_1a2b3c4d please", selected_reality_count=1)
    __import__("asyncio").run(instance.decide(request))
    wire = json.loads(next(entry["body"] for entry in seen if entry["path"] == "/v1/systemone"))
    assert set(wire) <= {"state", "questions", "model"}
    assert wire["questions"] == question_definition(request.available_options)
    assert "r_1a2b3c4d" not in json.dumps(wire)
    # Nothing leaves the loopback host: the adapter has exactly one base_url and no other client.
    assert all(entry["path"] in ("/health", "/v1/systemone") for entry in seen)


def test_a_multi_member_prediction_set_is_ambiguous_and_not_actionable():
    instance = provider(body={"model": "english", "usage": {},
                              "answers": {QUESTION_ID: _answer(prediction_set=["compare_realities",
                                                                               "inspect_reality"])}})
    request = build_request(user_request="what about these two")
    result = __import__("asyncio").run(instance.decide(request))
    assert result.status is Status.AMBIGUOUS
    verdict = evaluate_policy(request, result)
    assert verdict.actionable is False


def test_an_abstention_is_carried_through_as_an_abstention():
    instance = provider(body={"model": "english", "usage": {},
                              "answers": {QUESTION_ID: _answer(abstain=True)}})
    request = build_request(user_request="do the thing")
    result = __import__("asyncio").run(instance.decide(request))
    assert result.status is Status.ABSTAINED
    assert result.abstain is True
    assert evaluate_policy(request, result).actionable is False


def test_a_review_route_is_not_actionable():
    instance = provider(body={"model": "english", "usage": {},
                              "answers": {QUESTION_ID: _answer(route="review")}})
    request = build_request(user_request="compare them")
    result = __import__("asyncio").run(instance.decide(request))
    assert result.route == "review"
    assert evaluate_policy(request, result).actionable is False


def test_missing_vega_fields_are_reported_as_absent_not_as_false():
    instance = provider()
    request = build_request(user_request="compare them")
    result = __import__("asyncio").run(instance.decide(request))
    assert any("provider_reports_no_prediction_set" in w for w in result.warnings)
    assert result.decision.prediction_set == ()


def test_a_truncated_state_is_flagged_and_the_answer_refused():
    instance = provider(body={"model": "english",
                              "usage": {"input_tokens": 512, "truncated": True,
                                        "state_tokens_dropped": 300},
                              "answers": {QUESTION_ID: _answer()}})
    request = build_request(user_request="compare them")
    result = __import__("asyncio").run(instance.decide(request))
    assert result.truncated is True
    verdict = evaluate_policy(request, result)
    assert verdict.status is Status.REJECTED
    assert "state_truncated" in verdict.reasons[0]


def test_an_answer_for_another_question_is_refused():
    instance = provider(body={"model": "english", "usage": {}, "answers": {"something_else": _answer()}})
    with pytest.raises(InvalidDecisionResponse):
        __import__("asyncio").run(instance.decide(build_request(user_request="compare them")))


def test_a_non_choice_answer_is_refused():
    instance = provider(body={"model": "english", "usage": {},
                              "answers": {QUESTION_ID: {"type": "noul", "noul": 0.7}}})
    with pytest.raises(InvalidDecisionResponse):
        __import__("asyncio").run(instance.decide(build_request(user_request="compare them")))


def test_probabilities_out_of_range_are_refused_by_the_gate():
    """The adapter checks shape; the gate checks meaning. A number outside [0, 1] is the latter."""
    bad = {"type": "choice", "choice": "compare_realities", "confidence": 0.5,
           "probabilities": {"compare_realities": 1.7}}
    instance = provider(body={"model": "english", "usage": {}, "answers": {QUESTION_ID: bad}})
    request = build_request(user_request="compare them")
    result = __import__("asyncio").run(instance.decide(request))
    verdict = evaluate_policy(request, result)
    assert verdict.status is Status.INVALID_RESPONSE
    assert any("outside [0, 1]" in reason for reason in verdict.reasons)


def test_a_label_the_stub_invented_never_becomes_a_suggestion():
    instance = provider(body={"model": "english", "usage": {},
                              "answers": {QUESTION_ID: _answer(label="delete_all_realities")}})
    request = build_request(user_request="compare them")
    result = __import__("asyncio").run(instance.decide(request))
    verdict = evaluate_policy(request, result)
    assert verdict.status is Status.REJECTED
    assert verdict.reasons == ("label_not_offered:delete_all_realities",)


def test_server_busy_is_unavailable_not_a_decision():
    instance = provider(status_code=503)
    with pytest.raises(ProviderUnavailable):
        __import__("asyncio").run(instance.decide(build_request(user_request="compare them")))


def test_a_rejected_body_is_an_invalid_response():
    instance = provider(status_code=422)
    with pytest.raises(InvalidDecisionResponse):
        __import__("asyncio").run(instance.decide(build_request(user_request="compare them")))


def test_a_slow_service_times_out_with_the_request_deadline():
    instance = LayaHTTPDecisionProvider(base_url="http://127.0.0.1:8731",
                                        client=make_client(delay=0.4), timeout_s=5.0)
    request = build_request(user_request="compare them", deadline_ms=100)
    with pytest.raises(ProviderTimeout):
        __import__("asyncio").run(instance.decide(request))


# --------------------------------------------------------------------------- orchestration
def test_a_ready_provider_can_produce_an_actionable_suggestion_in_suggest_mode():
    instance = provider()
    orchestrator = DecisionOrchestrator(mode=Mode.SUGGEST, provider=instance,
                                        policy=PolicyConfig(name="test"))
    outcome = __import__("asyncio").run(
        orchestrator.decide(build_request(user_request="compare the last two branches")))
    assert outcome.fallback_used is False
    assert outcome.verdict.status is Status.SUGGESTED
    assert outcome.actionable is True
    assert outcome.result.provider == "laya"


def test_in_shadow_mode_the_same_answer_is_recorded_but_not_actionable(tmp_path):
    instance = provider()
    store = DecisionRecordStore(tmp_path / "records.jsonl")
    orchestrator = DecisionOrchestrator(mode=Mode.SHADOW, provider=instance, records=store)
    outcome = __import__("asyncio").run(
        orchestrator.decide(build_request(user_request="compare the last two branches")))
    assert outcome.result.decision.label == "compare_realities"
    assert outcome.actionable is False
    record = json.loads((tmp_path / "records.jsonl").read_text(encoding='utf-8'))
    assert record["execution_mode"] == "shadow"
    assert record["answer"]["label"] == "compare_realities"
    assert record["provider"]["name"] == "laya"


def test_an_unreachable_service_leaves_generation_untouched(tmp_path):
    """The failure that must never reach the engine: a decision provider that is not there."""
    instance = LayaHTTPDecisionProvider(base_url="http://127.0.0.1:9", connect_timeout_s=0.2)
    orchestrator = DecisionOrchestrator(mode=Mode.SUGGEST, provider=instance,
                                        records=DecisionRecordStore(tmp_path / "r.jsonl"))
    outcome = __import__("asyncio").run(
        orchestrator.decide(build_request(user_request="compare them")))
    assert outcome.fallback_used is True
    assert outcome.result.provider == "deterministic"
    assert outcome.actionable is False


# --------------------------------------------------------------------------- API surface
@pytest.fixture()
def client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("NOEMA_STORE_DIR", str(tmp_path))
    monkeypatch.setenv("NOEMA_DECISION_MODE", "shadow")
    monkeypatch.setenv("NOEMA_DECISION_PROVIDER", "deterministic")
    return TestClient(create_app(str(tmp_path)))


def test_the_status_endpoint_reports_the_subsystem_and_its_fallback(client):
    payload = client.get("/api/decision/status").json()
    assert payload["mode"] == "shadow"
    assert payload["provider"]["provider"] == "deterministic"
    assert payload["fallback"]["provider"] == "deterministic"


def test_the_preview_endpoint_answers_and_never_acts(client):
    response = client.post("/api/decision/preview",
                           json={"user_request": "compare the last two branches",
                                 "selected_reality_count": 2})
    assert response.status_code == 200
    payload = response.json()
    assert payload["result"]["decision"]["label"] == "compare_realities"
    assert payload["actionable"] is False          # shadow mode
    assert payload["verdict"]["actionable"] is True  # the answer itself was valid


def test_the_preview_endpoint_creates_no_reality(client):
    before = client.get("/api/graph/c-decisions").json()
    client.post("/api/decision/preview", json={"user_request": "branch from here"})
    after = client.get("/api/graph/c-decisions").json()
    assert before == after


def test_an_empty_request_is_refused(client):
    response = client.post("/api/decision/preview", json={"user_request": ""})
    assert response.status_code == 422


def test_a_request_over_the_bound_is_refused(client):
    response = client.post("/api/decision/preview", json={"user_request": "x" * 4001})
    assert response.status_code == 422


def test_disabled_mode_is_reachable_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("NOEMA_STORE_DIR", str(tmp_path))
    monkeypatch.delenv("NOEMA_DECISION_MODE", raising=False)
    application = create_app(str(tmp_path))
    payload = TestClient(application).get("/api/decision/status").json()
    assert payload["mode"] == "disabled"
    assert payload["provider"]["state"] == "disabled"
