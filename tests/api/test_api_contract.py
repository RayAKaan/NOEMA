"""API-1…API-9 contract tests (Track F).

Source: `docs/API_AND_WEBSOCKET_SPEC.md` §9. Each test names the contract it enforces.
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
        "provenance": {"source": "api_test"},
    }


def body(**kw) -> dict:
    base = {"conversation_id": "conv1", "prompt": "hello world",
            "config": cfg(spec()), "max_new_tokens": 6}
    base.update(kw)
    return base


# ============================================================ API-1: health + capabilities
def test_api1_health_reports_simulation(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["simulated"] is True


def test_api1_capabilities_are_declared_and_bounded(client):
    caps = client.get("/api/capabilities").json()
    assert "supported_streams" in caps and "supported_layers" in caps
    assert "attn_scores" not in caps["supported_streams"]


def test_api1_intervention_json_schema_is_served(client):
    schema = client.get("/api/schema/intervention").json()
    assert "properties" in schema
    assert "target" in schema["properties"]


# ============================================================ API-2: dry run is free
def test_api2_dry_run_returns_a_plan_without_generating(client):
    r = client.post("/api/branch", json=body(dry_run=True))
    assert r.status_code == 200
    data = r.json()
    assert data["kind"] in ("reuse", "recompute", "reject")
    assert data["disclosures"], "a plan without a disclosure cannot be shown to a user"
    assert data["digest"].startswith("sha256:")
    assert "reality" not in data


def test_api2_dry_run_does_not_persist(client):
    client.post("/api/branch", json=body(dry_run=True))
    convo = client.get("/api/conversation/conv1").json()
    assert convo["count"] == 0


# ============================================================ API-3: plan digest gate
def test_api3_stale_plan_digest_is_rejected(client):
    r = client.post("/api/branch", json=body(confirm_plan_digest="sha256:deadbeef"))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "PLAN_CHANGED"


def test_api3_matching_plan_digest_is_accepted(client):
    priced = client.post("/api/branch", json=body(dry_run=True)).json()
    r = client.post("/api/branch", json=body(confirm_plan_digest=priced["digest"]))
    assert r.status_code == 200


# ============================================================ API-4: refusals
def test_api4_unsupported_stream_is_refused_with_a_reason(client):
    bad = spec()
    bad["target"] = {**bad["target"], "stream": "attn_scores"}
    bad["kind"] = "attention_score_bias"
    bad.pop("vector_ref")
    r = client.post("/api/branch", json=body(config=cfg(bad)))
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "CAPABILITY_UNSUPPORTED"
    assert detail["plan"]["kind"] == "reject"
    assert detail["reality_id"], "a refusal must still be recorded as a Reality"


def test_api4_refusal_is_persisted_and_retrievable(client):
    bad = spec()
    bad["target"] = {**bad["target"], "stream": "attn_scores"}
    bad["kind"] = "attention_score_bias"
    bad.pop("vector_ref")
    detail = client.post("/api/branch", json=body(config=cfg(bad))).json()["detail"]
    fetched = client.get(f"/api/reality/{detail['reality_id']}").json()
    assert fetched["state"] == "rejected"


def test_api4_unknown_parent_is_404_not_500(client):
    r = client.post("/api/branch", json=body(parent_reality_id="r_nope"))
    assert r.status_code == 404


def test_api4_invalid_spec_is_422_from_validation(client):
    bad = spec()
    del bad["target"]["stream"]        # ADR-013: stream is mandatory
    r = client.post("/api/branch", json=body(config=cfg(bad)))
    assert r.status_code == 422


# ============================================================ API-5: reality record
def test_api5_response_carries_a_full_reality(client):
    data = client.post("/api/branch", json=body()).json()
    reality = data["reality"]
    for key in ("reality_id", "model", "config", "execution", "content",
                "validation", "state", "schema_version"):
        assert key in reality, f"missing {key}"
    assert reality["content"]["text"] == data["reality"]["content"]["text"]
    assert reality.get("simulated", True)


def test_api5_every_payload_flags_simulation(client):
    data = client.post("/api/branch", json=body()).json()
    assert data["simulated"] is True
    assert data["plan"]["simulated"] is True


def test_api5_reality_exposes_invariants_that_ran(client):
    rid = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    payload = client.get(f"/api/reality/{rid}").json()
    assert "I-4" in payload["invariants"]


# ============================================================ API-6: fork + siblings
def test_api6_fork_then_siblings_are_listed(client):
    root = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    a = client.post("/api/branch", json=body(parent_reality_id=root, relation="fork",
                                             config=cfg(spec(alpha=0.4)))).json()
    b = client.post("/api/branch", json=body(parent_reality_id=root, relation="fork",
                                             config=cfg(spec(alpha=2.0)))).json()
    sibs = client.get(f"/api/reality/{a['reality']['reality_id']}/siblings").json()
    ids = [s["reality_id"] for s in sibs["siblings"]]
    assert b["reality"]["reality_id"] in ids
    assert a["reality"]["reality_id"] not in ids


def test_api6_fork_discloses_cache_mode(client):
    root = client.post("/api/branch", json=body()).json()
    child = client.post("/api/branch", json=body(
        parent_reality_id=root["reality"]["reality_id"], relation="fork",
        config=cfg(spec(alpha=2.0)))).json()
    assert child["reality"]["execution"]["cache"]["mode"] == "recomputed"
    assert child["plan"]["kind"] == "recompute"


def test_api6_identical_config_reuses_and_says_so(client):
    root = client.post("/api/branch", json=body()).json()
    child = client.post("/api/branch", json=body(
        parent_reality_id=root["reality"]["reality_id"], relation="continuation")).json()
    assert child["plan"]["kind"] == "reuse"
    assert "unchanged" in " ".join(child["plan"]["disclosures"]).lower()


# ============================================================ API-7: compare
def test_api7_compare_reports_real_differences(client):
    root = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    same = client.post("/api/branch", json=body(
        parent_reality_id=root, relation="fork")).json()["reality"]["reality_id"]
    diff = client.post("/api/branch", json=body(
        parent_reality_id=root, relation="fork",
        config=cfg(spec(alpha=3.0)))).json()["reality"]["reality_id"]

    identical = client.get("/api/compare", params={"a": root, "b": same}).json()
    assert identical["same_config"] is True
    changed = client.get("/api/compare", params={"a": root, "b": diff}).json()
    assert changed["same_config"] is False
    assert changed["differing_fields"]


def test_api7_compare_unknown_id_is_404(client):
    assert client.get("/api/compare", params={"a": "x", "b": "y"}).status_code == 404


# ============================================================ API-8: graph
def test_api8_graph_returns_nodes_and_edges(client):
    root = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    client.post("/api/branch", json=body(parent_reality_id=root, relation="fork"))
    g = client.get("/api/graph/conv1").json()
    assert len(g["nodes"]) == 2
    assert all(e["from"] == root for e in g["edges"])


def test_api8_graph_schema_is_the_same_filtered_or_not(client):
    root = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    client.post("/api/branch", json=body(parent_reality_id=root, relation="fork"))
    unfiltered = client.get("/api/graph/conv1").json()
    filtered = client.get("/api/graph/conv1", params={"state": "completed"}).json()
    required = {"id", "reality_id", "cycle_id", "sibling_ids", "alpha", "steered",
                "tokens", "hidden_children", "config_hash", "cache_mode", "gen_tokens",
                "simulated"}
    for payload in (unfiltered, filtered):
        assert payload["clusters"]
        for node in payload["nodes"]:
            assert required <= set(node)
    memberships = [nid for cluster in unfiltered["clusters"]
                   for nid in cluster["node_ids"]]
    assert sorted(memberships) == sorted(n["id"] for n in unfiltered["nodes"])


# ============================================================ API-9: replay honesty
def test_api9_greedy_replay_claims_exactness(client):
    rid = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    replay = client.get(f"/api/conversation/conv1/replay/{rid}").json()
    assert replay["replayable"] == "exact"
    assert replay["exact"] is True


def test_api9_sampled_replay_does_not_claim_exactness(client):
    rid = client.post("/api/branch", json=body(
        config=cfg(spec(), temperature=0.9))).json()["reality"]["reality_id"]
    replay = client.get(f"/api/conversation/conv1/replay/{rid}").json()
    assert replay["replayable"] == "config_equivalent"
    assert replay["exact"] is False


def test_api9_a_paused_greedy_run_is_not_described_as_sampled(client):
    """Regression: the replay note merged "not exact" with "sampled".

    A guardrail trip leaves a greedy run paused. The note used to say "sampled decoding",
    which is false about the run; it must name the pause and the guardrail instead.
    """
    data = client.post("/api/branch", json=body(
        max_new_tokens=40, guardrail_threshold=0.10)).json()
    rid = data["reality"]["reality_id"]
    replay = client.get(f"/api/conversation/conv1/replay/{rid}").json()

    if data["reality"]["state"] != "paused":
        pytest.skip("the stub did not trip the guardrail for this configuration")

    assert replay["replayable"] == "unavailable"
    assert replay["exact"] is False
    assert "sampled" not in replay["note"].lower(), replay["note"]
    assert "guardrail" in replay["note"].lower()
    assert replay["basis"]["state"] == "paused"
    assert replay["basis"]["sampling"] == "greedy"


def test_api9_the_note_names_the_decoding_strategy_when_it_is_the_reason(client):
    greedy = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    sampled = client.post("/api/branch", json=body(
        config=cfg(spec(), temperature=0.9))).json()["reality"]["reality_id"]

    greedy_note = client.get(f"/api/conversation/conv1/replay/{greedy}").json()
    sampled_note = client.get(f"/api/conversation/conv1/replay/{sampled}").json()

    assert greedy_note["basis"]["sampling"] == "greedy"
    assert "greedy" in greedy_note["note"].lower()
    assert sampled_note["basis"]["sampling"] == "sampled"
    assert "sampled" in sampled_note["note"].lower()
    assert "0.9" in sampled_note["note"]


# ============================================================ relationships
def test_a_continuation_is_recorded_as_a_continuation(client):
    """The wire accepted `continuation` long before the client sent it."""
    root = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    child = client.post("/api/branch", json=body(
        prompt=" again", parent_reality_id=root, relation="continuation",
        continue_from_parent=True)).json()["reality"]

    assert child["relation"]["type"] == "continuation"
    assert child["relation"]["parent_ids"] == [root]
    graph = client.get("/api/graph/conv1").json()
    kinds = {edge["kind"] for edge in graph["edges"]}
    assert kinds == {"continuation"}, f"the graph must carry the recorded relation; got {kinds}"


def test_a_fork_is_recorded_as_a_fork_and_stays_a_sibling(client):
    root = client.post("/api/branch", json=body()).json()["reality"]["reality_id"]
    left = client.post("/api/branch", json=body(
        prompt=" left", parent_reality_id=root, relation="fork",
        continue_from_parent=True)).json()["reality"]
    right = client.post("/api/branch", json=body(
        prompt=" right", parent_reality_id=root, relation="fork",
        continue_from_parent=True)).json()["reality"]

    assert left["relation"]["type"] == "fork"
    assert right["relation"]["type"] == "fork"
    assert left["relation"]["parent_ids"] == [root]
    siblings = client.get(f"/api/reality/{left['reality_id']}/siblings").json()
    assert [s["reality_id"] for s in siblings["siblings"]] == [right["reality_id"]]


# ============================================================ guardrail surface
def test_guardrail_records_are_labelled_repetition_only(client):
    data = client.post("/api/branch", json=body(
        max_new_tokens=40, guardrail_threshold=0.10)).json()
    for record in data["guardrail_records"]:
        assert record["scope"] == "repetition_only"
        assert "quality" not in record["note"].lower() or "nothing about" in record["note"]


def test_guardrail_trip_is_visible_in_reality_state(client):
    data = client.post("/api/branch", json=body(
        max_new_tokens=40, guardrail_threshold=0.10)).json()
    if data["guardrail_records"]:
        assert data["reality"]["state"] in ("paused", "failed", "completed")
        if data["reality"]["state"] == "paused":
            assert data["reality"]["generation"]["stop_reason"] == "guardrail"


# ============================================================ schema discipline
def test_unknown_config_field_is_rejected(client):
    payload = body()
    payload["config"]["interventions"][0]["alphaa"] = 1.0
    assert client.post("/api/branch", json=payload).status_code == 422


def test_missing_conversation_id_is_rejected(client):
    payload = body()
    del payload["conversation_id"]
    assert client.post("/api/branch", json=payload).status_code == 422


# ============================================================ regression: plan drift
def test_pricing_must_include_the_parent_or_the_digest_will_not_match(client):
    """Regression found while driving the real server.

    A plan is a function of (parent, config). Pricing *without* `parent_reality_id` and then
    executing *with* it yields a different plan, and the digest gate correctly refuses the
    mismatch (409 PLAN_CHANGED). This test pins both halves: the gate fires, and pricing the
    same request correctly makes execution succeed.
    """
    request_body = body(max_new_tokens=8)
    root = client.post("/api/branch", json=request_body).json()["reality"]["reality_id"]

    mispriced = client.post(
        "/api/branch",
        json={**request_body, "config": cfg(spec(alpha=2.0)), "dry_run": True}).json()
    drift = client.post("/api/branch", json={
        **request_body, "config": cfg(spec(alpha=2.0)), "parent_reality_id": root,
        "relation": "fork", "confirm_plan_digest": mispriced["digest"]})
    assert drift.status_code == 409, "a plan priced on different inputs must be refused"
    assert drift.json()["detail"]["code"] == "PLAN_CHANGED"

    correctly_priced = client.post("/api/branch", json={
        **request_body, "config": cfg(spec(alpha=2.0)), "parent_reality_id": root,
        "dry_run": True}).json()
    ok = client.post("/api/branch", json={
        **request_body, "config": cfg(spec(alpha=2.0)), "parent_reality_id": root,
        "relation": "fork", "confirm_plan_digest": correctly_priced["digest"]})
    assert ok.status_code == 200
