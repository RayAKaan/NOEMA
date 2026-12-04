"""Phase 1.12 §14: the route wiring, exercised through the real application object.

Skipped when FastAPI is unavailable (it is not installed in the planning environment), and
the *logic* it covers is already verified without it by `tests/api/test_services.py`. This
file exists so that the transport half — status codes, body shapes, the health payload — is
checked the moment a machine can import the framework.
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


pytest.importorskip("fastapi", reason="the API transport needs fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from adapters.fakemodel import FakeModel  # noqa: E402
from api.app import create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    app = create_app(store_dir=str(tmp_path / "store"))
    with TestClient(app) as test_client:
        yield test_client, app


def config_body() -> dict:
    return {"model_id": "fake-16", "model_revision": "fake-r1",
            "tokenizer_hash": FakeModel().tokenizer_hash, "precision": "float32",
            "interventions": []}


def generate(client, prompt: str = "an idea") -> dict:
    response = client.post("/api/branch", json={
        "conversation_id": "c1", "prompt": prompt, "config": config_body(),
        "max_new_tokens": 4})
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------------- health
def test_health_reports_the_store_it_actually_opened(client, tmp_path):
    test_client, _ = client
    payload = test_client.get("/api/health").json()
    assert payload["read_only"] is False
    assert payload["store_dir"] == str(tmp_path / "store")
    assert payload["store_dir_source"] == "env"
    assert payload["migration"]["state"] in ("not_required_no_source", "not_required_env")
    assert payload["attempts_in_flight"] == 0


# ------------------------------------------------------------ conversations
def test_a_generated_reality_appears_in_the_conversation_list(client):
    test_client, _ = client
    generate(test_client)
    payload = test_client.get("/api/conversations").json()
    assert payload["count"] == 1
    summary = payload["conversations"][0]
    assert summary["conversation_id"] == "c1"
    assert summary["reality_count"] == 1
    assert summary["title_source"] in ("derived", "unavailable", "derived_fallback")


def test_conversation_detail_includes_the_turns(client):
    test_client, _ = client
    reality = generate(test_client)["reality"]
    detail = test_client.get("/api/conversations/c1").json()
    assert detail["count"] == 1
    assert detail["turns"][0]["reality_id"] == reality["reality_id"]


def test_an_unknown_conversation_is_404_with_a_code(client):
    test_client, _ = client
    response = test_client.get("/api/conversations/nope")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "CONVERSATION_NOT_FOUND"


def test_rename_round_trips(client):
    test_client, _ = client
    generate(test_client)
    response = test_client.patch("/api/conversations/c1", json={"title": "  Tidal notes "})
    assert response.status_code == 200
    assert response.json()["title"] == "Tidal notes"
    assert test_client.get("/api/conversations/c1").json()["title"] == "Tidal notes"


def test_hide_and_unhide_change_the_listing(client):
    test_client, _ = client
    generate(test_client)
    assert test_client.post("/api/conversations/c1/hide").json()["hidden"] is True
    assert test_client.get("/api/conversations").json()["count"] == 0
    assert test_client.get("/api/conversations?include_hidden=true").json()["count"] == 1
    assert test_client.post("/api/conversations/c1/unhide").json()["hidden"] is False


def test_export_contains_the_records(client):
    test_client, _ = client
    generate(test_client)
    payload = test_client.get("/api/conversations/c1/export").json()
    assert payload["schema"] == 1
    assert len(payload["realities"]) == 1
    assert payload["missing_reality_files"] == []


# ---------------------------------------------------------------- attempts
def test_a_generated_reality_reports_no_attempt_when_it_predates_them(client):
    """`/api/branch` does not record attempts yet; the field says so instead of guessing."""
    test_client, _ = client
    reality = generate(test_client)["reality"]
    payload = test_client.get(f"/api/reality/{reality['reality_id']}/attempt").json()
    assert payload["attempt"] is None


def test_retrying_an_unknown_attempt_is_404(client):
    test_client, _ = client
    response = test_client.post("/api/attempt/a_missing/retry")
    assert response.status_code == 404


# ------------------------------------------------------------------ graph
def test_the_graph_endpoint_returns_the_same_node_identities_as_the_listing(client):
    test_client, _ = client
    reality = generate(test_client)["reality"]
    graph = test_client.get("/api/graph/c1").json()
    assert [n["id"] for n in graph["nodes"]] == [reality["reality_id"]]
    assert graph["edges"] == []


# ------------------------------------------------------------------ export
def test_export_excludes_other_conversations(client):
    test_client, _ = client
    generate(test_client, "one")
    test_client.post("/api/branch", json={"conversation_id": "c2", "prompt": "two",
                                          "config": config_body(), "max_new_tokens": 3})
    payload = test_client.get("/api/conversations/c1/export").json()
    assert {r["conversation_id"] for r in payload["realities"]} == {"c1"}
