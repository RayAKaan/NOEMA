"""HTTP route matrix for the shipped surface.

`test_api_contract.py` pins the branch/compare/graph/replay contracts. This file walks the rest
of the routes a client actually calls — fan-out, SSE lifecycle, documents, runtime transparency,
selection classification, conversation management and run cancellation — through the real
FastAPI app and a real temporary store. It exists because those handlers were only exercised by
the browser (or not at all), so a missing import or a wrong status code could ship unnoticed.

The adapter is the fake provider: these tests assert routing, persistence and honest labelling,
never model quality.
"""
from __future__ import annotations

import pytest

pytest.importorskip(
    "fastapi",
    reason="FastAPI is not installed; the transport is deferred (DW-TRANSPORT)",
)

from fastapi.testclient import TestClient

from adapters.fakemodel import FakeModel
from api.app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(str(tmp_path / "store"))
    with TestClient(app) as c:
        yield c


def cfg(*specs, temperature: float = 0.0) -> dict:
    return {
        "model_id": "fake-16", "model_revision": "fake-r1",
        "tokenizer_hash": FakeModel().tokenizer_hash, "precision": "float32",
        "interventions": [s for s in specs], "temperature": temperature,
    }


def spec(alpha: float = 0.6, layer: int = 0, stream: str = "resid_pre") -> dict:
    return {
        "label": f"s{alpha}", "kind": "activation_steer",
        "target": {"model_family": "fake", "layers": [layer], "stream": stream,
                   "positions": {"scope": "generated", "applies_at": "every_step"}},
        "alpha": alpha, "vector_ref": f"vec:{alpha}:{layer}:{stream}",
        "provenance": {"source": "route_matrix"},
    }


def body(**kw) -> dict:
    base = {"conversation_id": "conv1", "prompt": "hello world",
            "config": cfg(spec()), "max_new_tokens": 6, "with_guardrail": False}
    base.update(kw)
    return base


def branch(client, **kw) -> dict:
    response = client.post("/api/branch", json=body(**kw))
    assert response.status_code == 200, response.text
    return response.json()


def reality_id(client, **kw) -> str:
    return branch(client, **kw)["reality"]["reality_id"]


# ---------------------------------------------------------------- read-only surfaces
def test_steering_and_shadow_are_labelled(client):
    steering = client.get("/api/steering")
    assert steering.status_code == 200 and isinstance(steering.json(), dict)
    shadow = client.get("/api/decision/shadow")
    assert shadow.status_code == 200 and isinstance(shadow.json(), dict)


def test_decision_preview_has_no_side_effects(client):
    response = client.post("/api/decision/preview",
                           json={"user_request": "show me the alternatives",
                                 "current_mode": "explore"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["actionable"] is False
    assert client.get("/api/conversation/conv1").json()["count"] == 0


# ---------------------------------------------------------------- fan-out
def test_fanout_plan_then_execute_creates_children(client):
    parent = reality_id(client)
    request = {"conversation_id": "conv1", "parent_reality_id": parent,
               "config": cfg(spec()), "n": 2, "alphas": [0.4, 2.0],
               "max_new_tokens": 4, "budget": 1000}

    plan = client.post("/api/fanout/plan", json=request)
    assert plan.status_code == 200, plan.text
    priced = plan.json()
    assert len(priced["variants"]) == 2

    executed = client.post("/api/fanout", json=request)
    assert executed.status_code == 200, executed.text
    outcome = executed.json()
    assert outcome["complete"] is True
    assert len(outcome["ids"]) == 2
    # Planning and execution are separate calls, so each mints its own cycle id; the executed
    # payload must agree with itself.
    assert outcome["plan"]["cycle_id"] == outcome["cycle_id"]
    assert outcome["run"]["status"] == "completed"
    assert outcome["run"]["finished_at"] is not None

    graph = client.get("/api/graph/conv1").json()
    assert len(graph["nodes"]) == 3  # the parent and two children


# ---------------------------------------------------------------- SSE
def test_branch_stream_says_it_is_a_lifecycle_not_tokens(client):
    response = client.post("/api/branch/stream", json=body())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    text = response.text
    assert "streaming_real_tokens=false" in text
    assert "run.started" in text and "run.completed" in text


# ---------------------------------------------------------------- runtime transparency
def test_runtime_document_and_reuse_verification(client):
    root = reality_id(client)
    runtime = client.get(f"/api/reality/{root}/runtime")
    assert runtime.status_code == 200
    document = runtime.json()
    for key in ("planned", "actual", "agreement", "checkpoint", "tokens"):
        assert key in document

    # A fresh run has nothing reused, so verification is a typed refusal, not a fake success.
    refused = client.post(f"/api/reality/{root}/verify-reuse")
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "VERIFICATION_NOT_APPLICABLE"

    # A continuation of the same config reuses the prefix; that run can be verified.
    child = branch(client, parent_reality_id=root, relation="continuation")
    reused = child["reality"]["reality_id"]
    assert child["reality"]["execution"]["cache"]["mode"] == "reused"
    verified = client.post(f"/api/reality/{reused}/verify-reuse")
    assert verified.status_code == 200, verified.text
    assert verified.json()["reality_id"] == reused


def test_selection_is_classified_against_the_stored_sequence(client):
    rid = reality_id(client)
    reality = client.get(f"/api/reality/{rid}").json()
    text = reality["content"]["text"]
    verdict = client.post(f"/api/reality/{rid}/selection",
                          json={"start": 0, "end": len(text), "text": text})
    assert verdict.status_code == 200
    payload = verdict.json()
    assert payload["status"] == "verified_span"
    assert payload["actions"]["inspect_tokens"] is True
    assert payload["reality_id"] == rid


# ---------------------------------------------------------------- documents
def test_document_lifecycle_keeps_authorship_on_the_server(client):
    rid = reality_id(client)
    created = client.post("/api/documents", json={"conversation_id": "conv1",
                                                  "title": "Notes"})
    assert created.status_code == 200, created.text
    document = created.json()
    document_id = document["document_id"]

    appended = client.patch(f"/api/documents/{document_id}",
                            json={"op": "append", "kind": "generated",
                                  "reality_id": rid}).json()
    generated = appended["segments"][0]
    assert generated["kind"] == "generated"
    assert generated["exact_tokens"] is True

    edited = client.patch(f"/api/documents/{document_id}",
                          json={"op": "edit", "segment_id": generated["id"],
                                "text": "rewritten by a person"}).json()
    assert edited["segments"][0]["kind"] == "edited"
    assert edited["segments"][0]["exact_tokens"] is False

    with_user = client.patch(f"/api/documents/{document_id}",
                             json={"op": "append", "kind": "user",
                                   "text": "a note"}).json()
    user_segment = with_user["segments"][-1]
    assert user_segment["kind"] == "user"

    renamed = client.patch(f"/api/documents/{document_id}",
                           json={"op": "rename", "title": "Renamed"}).json()
    assert renamed["title"] == "Renamed"

    removed = client.patch(f"/api/documents/{document_id}",
                           json={"op": "remove",
                                 "segment_id": user_segment["id"]}).json()
    assert all(s["id"] != user_segment["id"] for s in removed["segments"])

    export = client.get(f"/api/documents/{document_id}/export")
    assert export.status_code == 200
    assert "rewritten by a person" in export.text
    assert document_id in [d["document_id"] for d in
                           client.get("/api/documents",
                                      params={"conversation_id": "conv1"}).json()["documents"]]


# ---------------------------------------------------------------- conversations
def test_conversation_management_round_trip(client):
    reality_id(client)
    listing = client.get("/api/conversations").json()
    assert "conv1" in [c["conversation_id"] for c in listing["conversations"]]

    detail = client.get("/api/conversations/conv1")
    assert detail.status_code == 200
    assert detail.json()["count"] >= 1

    assert client.patch("/api/conversations/conv1",
                        json={"title": "Renamed conversation"}).status_code == 200
    assert client.post("/api/conversations/conv1/hide").status_code == 200
    visible = [c["conversation_id"] for c in
               client.get("/api/conversations").json()["conversations"]]
    assert "conv1" not in visible
    hidden = [c["conversation_id"] for c in
              client.get("/api/conversations",
                         params={"include_hidden": True}).json()["conversations"]]
    assert "conv1" in hidden
    assert client.post("/api/conversations/conv1/unhide").status_code == 200

    exported = client.get("/api/conversations/conv1/export")
    assert exported.status_code == 200
    assert isinstance(exported.json(), dict)


# ---------------------------------------------------------------- errors + filters
def test_unknown_run_cancel_is_404(client):
    assert client.post("/api/runs/nope/cancel").status_code == 404


def test_graph_filters_are_applied_server_side(client):
    reality_id(client)
    filtered = client.get("/api/graph/conv1", params={"state": "completed"})
    assert filtered.status_code == 200
    assert isinstance(filtered.json()["nodes"], list)
    searched = client.get("/api/graph/conv1", params={"q": "hello"})
    assert searched.status_code == 200
    assert isinstance(searched.json()["nodes"], list)
