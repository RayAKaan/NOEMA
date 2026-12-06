"""Phase 1.2 through the wire: continuations that carry token identity.

The unit file (`tests/unit/test_continuation_contract.py`) proves the resolver's rules. This
file proves the *product*: that `POST /api/branch` with `continue_from_parent` prices and
executes the same exact sequence, records how it got it, and refuses — with a typed code —
every sequence it cannot establish.

It runs on the stub adapter, which is the right instrument here: the stub's tokenizer is
byte-wise lossless and its ids are exactly predictable, so a test can assert the precise
sequence rather than "something plausible". The behaviour that only a real tokenizer can
exhibit (a lossy round trip, and its cost) is in `tests/real/test_token_continuation.py`.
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
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import create_app

PROMPT = "alpha beta gamma"


@pytest.fixture()
def app(tmp_path):
    return create_app(str(tmp_path / "store"))


@pytest.fixture()
def client(app):
    return TestClient(app)


@pytest.fixture()
def cfg(app):
    caps = app.state.adapter.capabilities()
    return {"model_id": caps["model_id"], "model_revision": caps["revision"],
            "tokenizer_hash": app.state.adapter.tokenizer_hash,
            "precision": caps["precision"], "interventions": [], "temperature": 0.0}


def _body(cfg, **over):
    body = {"conversation_id": "c1", "prompt": PROMPT, "config": cfg,
            "max_new_tokens": 6, "with_guardrail": True}
    body.update(over)
    return body


def _root(client, cfg, prompt=PROMPT, **over):
    response = client.post("/api/branch", json=_body(cfg, prompt=prompt, **over))
    assert response.status_code == 200, response.text
    return response.json()


def _continue(client, cfg, parent_id, text="", **over):
    return client.post("/api/branch", json=_body(
        cfg, prompt=text, parent_reality_id=parent_id, relation="fork",
        continue_from_parent=True, **over))


def _ids(reality: dict) -> list[int]:
    content = reality["content"]
    return list(content["prompt_token_ids"]) + list(content["token_ids"])


def _rewrite_document(app, reality_id: str, mutate) -> None:
    """Edit a stored document on disk.

    Realities are immutable through `store.put`, which is right — but a *store* can still find
    itself describing a model it no longer serves (a checkpoint swap behind a live database)
    or holding a document written by an older release. Those are the states §4 asks us not to
    silently reinterpret, so the tests have to be able to reach them, and rewriting the file
    is the only honest way to: it is what a different process would have written.
    """
    path: Path = app.state.store.root / "realities" / f"{reality_id}.json"
    payload = json.loads(path.read_text(encoding='utf-8'))
    mutate(payload)
    path.write_text(json.dumps(payload, sort_keys=True, indent=2))


# --------------------------------------------------------------------------- the contract
def test_a_continuation_carries_the_parents_exact_ids(client, cfg):
    root = _root(client, cfg)
    response = _continue(client, cfg, root["reality"]["reality_id"], text=" delta")
    assert response.status_code == 200, response.text
    child = response.json()["reality"]

    parent_ids = _ids(root["reality"])
    child_prompt_ids = child["content"]["prompt_token_ids"]
    assert child_prompt_ids[:len(parent_ids)] == parent_ids, (
        "the continuation's prompt does not start with the parent's exact sequence")
    assert len(child_prompt_ids) > len(parent_ids), "the appended text vanished"

    provenance = child["token_provenance"]
    assert provenance["source"] == "parent_history+appended_text"
    assert provenance["exact"] is True
    assert provenance["parent_reality_id"] == root["reality"]["reality_id"]
    assert provenance["parent_token_count"] == len(parent_ids)
    assert provenance["appended_tokens"] == len(child_prompt_ids) - len(parent_ids)


def test_the_continuation_reuses_the_cache_and_the_plan_says_so(client, cfg):
    root = _root(client, cfg)
    payload = _continue(client, cfg, root["reality"]["reality_id"], text="").json()

    assert payload["plan"]["kind"] == "reuse"
    assert payload["plan"]["coverage"]["relation"] == "exact"
    assert payload["plan"]["coverage"]["reusable_tokens"] == len(_ids(root["reality"]))
    assert payload["reality"]["execution"]["cache"]["mode"] == "reused"


def test_an_extension_reuses_every_cached_position_and_prices_only_the_tail(client, cfg):
    root = _root(client, cfg)
    payload = _continue(client, cfg, root["reality"]["reality_id"], text=" delta").json()
    coverage = payload["plan"]["coverage"]
    parent_len = len(_ids(root["reality"]))

    assert payload["plan"]["kind"] == "reuse"
    assert coverage["relation"] == "extension"
    assert coverage["reusable_tokens"] == parent_len
    assert (coverage["tokens_to_rebuild"]
            == len(payload["reality"]["content"]["prompt_token_ids"]) - parent_len)
    assert payload["reality"]["execution"]["cache"]["from_token"] == parent_len


def test_the_runtime_document_reports_token_provenance(client, cfg):
    root = _root(client, cfg)
    child = _continue(client, cfg, root["reality"]["reality_id"], text=" delta").json()

    doc = client.get(f"/api/reality/{child['reality']['reality_id']}/runtime").json()
    tokens = doc["tokens"]
    assert tokens["recorded"] is True
    assert tokens["exact"] is True
    assert tokens["source"] == "parent_history+appended_text"
    assert tokens["reconstructed_from_text"] is False
    assert tokens["parent_reality_id"] == root["reality"]["reality_id"]


def test_a_text_run_is_reported_as_inexact(client, cfg):
    """The old path still works and is never dressed up as exact."""
    payload = client.post("/api/branch", json=_body(cfg)).json()
    doc = client.get(f"/api/reality/{payload['reality']['reality_id']}/runtime").json()
    assert doc["tokens"]["recorded"] is True
    assert doc["tokens"]["exact"] is False
    assert doc["tokens"]["reconstructed_from_text"] is True


# --------------------------------------------------------------------------- the twelve cases
@pytest.mark.parametrize("case,prompt", [
    ("trailing_newline", "alpha beta\n\n"),
    ("leading_whitespace", "   alpha beta"),
    ("unicode", "héllo wörld — naïve façade 日本語"),
    ("multibyte_emoji", "alpha 🜁 beta"),
])
def test_boundary_text_is_appended_as_tokens_not_reinterpreted(client, cfg, case, prompt):
    """§5 cases 4-6: the boundary text only ever *appends*; it never redefines the prefix."""
    root = _root(client, cfg)
    parent_ids = _ids(root["reality"])
    payload = _continue(client, cfg, root["reality"]["reality_id"], text=prompt).json()
    child_ids = payload["reality"]["content"]["prompt_token_ids"]

    assert child_ids[:len(parent_ids)] == parent_ids, f"{case}: the prefix changed"
    assert payload["reality"]["execution"]["cache"]["mode"] == "reused", (
        f"{case}: an appended continuation must reuse the cached prefix")
    assert payload["plan"]["coverage"]["relation"] == "extension"


def test_a_truncated_parent_is_continued_from_its_stored_tokens(client, cfg):
    """§5 case 8/12: a guardrail stop leaves fewer tokens than max_new_tokens asked for."""
    root = _root(client, cfg, max_new_tokens=12, guardrail_threshold=0.2)
    parent_ids = _ids(root["reality"])
    assert len(root["reality"]["content"]["token_ids"]) <= 12

    payload = _continue(client, cfg, root["reality"]["reality_id"], text=" delta").json()
    assert payload["reality"]["content"]["prompt_token_ids"][:len(parent_ids)] == parent_ids
    assert payload["reality"]["execution"]["cache"]["from_token"] == len(parent_ids)


def test_an_unrelated_parent_context_is_refused_not_reused(client, cfg):
    """§5 case 9. A prompt that shares no tokens is not a branch, and is refused as such.

    The alternative outcome (a priced recompute with `context_diverged`) is the divergent case
    covered below; what must never happen is silence — a branch that quietly inherits a cache
    it shares nothing with.
    """
    root = _root(client, cfg, prompt="alpha beta gamma")
    response = client.post("/api/branch", json=_body(
        cfg, prompt="something else entirely", parent_reality_id=root["reality"]["reality_id"],
        relation="fork"))

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "CAPABILITY_UNSUPPORTED"
    assert detail["plan"]["kind"] == "reject"
    assert "context_unrelated" in detail["reasons"]
    assert detail["plan"]["coverage"]["reusable_tokens"] == 0


def test_a_divergent_token_sequence_is_refused_rather_than_reused(client, cfg):
    """§5: a client that supplies ids disagreeing with the parent gets a typed refusal."""
    root = _root(client, cfg)
    parent_ids = _ids(root["reality"])
    tampered = [*list(parent_ids[:-1]), parent_ids[-1] + 1, 7]

    response = _continue(client, cfg, root["reality"]["reality_id"],
                         prompt_token_ids=tampered)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "CONTINUATION_TOKEN_SEQUENCE_MISMATCH"
    assert detail["first_divergence"] == len(parent_ids) - 1
    # Nothing was stored: a refused continuation must not leave a phantom Reality.
    assert client.get("/api/graph/c1").json()["nodes"].__len__() == 1


def test_client_supplied_ids_are_accepted_when_they_match(client, cfg):
    """§4: ids may cross the boundary, and are then validated — never trusted."""
    root = _root(client, cfg)
    parent_ids = _ids(root["reality"])
    adapter = client.app.state.adapter
    supplied = list(parent_ids) + list(adapter.encode(" delta"))

    payload = _continue(client, cfg, root["reality"]["reality_id"],
                        prompt_token_ids=supplied).json()
    assert payload["reality"]["content"]["prompt_token_ids"] == supplied
    assert payload["reality"]["token_provenance"]["source"] == "request_ids"
    assert payload["reality"]["token_provenance"]["exact"] is True


def test_branching_from_an_intermediate_reality_uses_that_realitys_ids(client, cfg):
    """§6: not the last sibling's, not the newest branch's — the selected one's."""
    root = _root(client, cfg)
    first = _continue(client, cfg, root["reality"]["reality_id"], text=" one").json()["reality"]
    second = _continue(client, cfg, root["reality"]["reality_id"], text=" two").json()["reality"]

    payload = _continue(client, cfg, first["reality_id"], text=" three").json()
    child_ids = payload["reality"]["content"]["prompt_token_ids"]
    first_ids, second_ids = _ids(first), _ids(second)

    assert child_ids[:len(first_ids)] == first_ids
    if len(second_ids) <= len(child_ids):
        assert child_ids[:len(second_ids)] != second_ids, (
            "the branch inherited its sibling's sequence")


def test_ancestry_is_recorded_independently_of_text(client, cfg):
    root = _root(client, cfg)
    child = _continue(client, cfg, root["reality"]["reality_id"], text=" delta").json()["reality"]

    assert child["relation"]["parent_ids"] == [root["reality"]["reality_id"]]
    assert child["token_provenance"]["sequence_digest"].startswith("sha256:")
    assert (child["token_provenance"]["sequence_digest"]
            != root["reality"]["token_provenance"]["sequence_digest"])


# --------------------------------------------------------------------------- refusals
def test_a_continuation_without_a_parent_is_refused(client, cfg):
    response = client.post("/api/branch", json=_body(cfg, continue_from_parent=True))
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "CONTINUATION_PARENT_REQUIRED"


def test_an_unknown_parent_is_a_404(client, cfg):
    response = _continue(client, cfg, "r_does_not_exist", text=" delta")
    assert response.status_code == 404


def test_a_stale_parent_length_is_refused(client, cfg):
    root = _root(client, cfg)
    response = _continue(client, cfg, root["reality"]["reality_id"], text=" delta",
                         expect_parent_token_count=3)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "CONTINUATION_PARENT_STALE"
    assert detail["expected"] == len(_ids(root["reality"]))


def test_a_tokenizer_mismatch_is_refused_with_both_fingerprints(client, cfg):
    root = _root(client, cfg)
    # A parent written by a different tokenizer: a model swap behind an existing store.
    _rewrite_document(app=client.app, reality_id=root["reality"]["reality_id"],
                      mutate=lambda doc: doc["model"].__setitem__(
                          "tokenizer_hash", "sha256:other-tokenizer"))

    response = _continue(client, cfg, root["reality"]["reality_id"], text=" delta")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "CONTINUATION_TOKENIZER_MISMATCH"
    assert detail["parent_tokenizer_hash"] == "sha256:other-tokenizer"
    assert detail["runtime_tokenizer_hash"] == cfg["tokenizer_hash"]


def test_client_ids_may_extend_the_parent_beyond_its_sequence(client, cfg):
    """A caller's own tail is accepted *when it starts with the parent's exact sequence*.

    The stub publishes no context window (`context_window: None`), so nothing bounds the
    length here; the bound is exercised in `tests/unit/test_continuation_contract.py` and
    against GPT-2 in `tests/real`. What is enforced everywhere is the prefix: ids that do not
    begin with the parent's stored tokens are refused, ids that do are the caller's business
    and are labelled `request_ids` rather than passed off as server history.
    """
    assert client.app.state.adapter.capabilities()["context_window"] is None
    root = _root(client, cfg)
    root_ids = _ids(root["reality"])
    supplied = list(root_ids) + [1] * 20
    payload = _continue(client, cfg, root["reality"]["reality_id"],
                        prompt_token_ids=supplied).json()

    assert payload["reality"]["content"]["prompt_token_ids"] == supplied
    assert payload["reality"]["token_provenance"]["source"] == "request_ids"
    assert payload["reality"]["token_provenance"]["appended_tokens"] == 20


# --------------------------------------------------------------------------- persistence
def test_token_provenance_survives_a_reload(client, cfg, app):
    root = _root(client, cfg)
    child = _continue(client, cfg, root["reality"]["reality_id"], text=" delta").json()["reality"]

    reloaded = app.state.store.get(child["reality_id"])
    assert reloaded.token_provenance["source"] == "parent_history+appended_text"
    assert reloaded.token_provenance["exact"] is True
    assert reloaded.token_provenance["sequence_digest"].startswith("sha256:")


def test_a_document_without_provenance_reports_recorded_false(client, cfg, app):
    """§4: an old record must not be reinterpreted as having stronger provenance."""
    root = _root(client, cfg)
    rid = root["reality"]["reality_id"]
    _rewrite_document(app=app, reality_id=rid,
                      mutate=lambda doc: doc.pop("token_provenance", None))

    doc = client.get(f"/api/reality/{rid}/runtime").json()
    assert doc["tokens"]["recorded"] is False
    assert doc["tokens"]["exact"] is None
    assert "before token provenance was recorded" in doc["tokens"]["reason"]
