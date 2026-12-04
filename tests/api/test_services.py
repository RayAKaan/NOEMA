"""Phase 1.12 §14: the API's behaviour, tested without a web framework.

`api/services.py` holds every route's logic and imports no FastAPI, so the API's *decisions*
are verified on a machine where the transport cannot be imported. `api/app.py` is then a thin
adapter — and `test_routes.py` (skipped when FastAPI is absent) covers the wiring.
"""
from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from api.errors import ConversationNotFound, StoreNotReady, payload_for, status_for
from api.services import (
    conversation_turns,
    export_conversation,
    get_conversation,
    hide_conversation,
    list_conversations,
    rename_conversation,
    require_writable,
    unhide_conversation,
)
from core.engine import BranchRequest, Engine
from core.errors import NoemaError
from core.schema.intervention import Config
from store.attempts import AttemptStore
from store.conversations import ConversationStore
from store.reality_store import RealityStore, StoreReadOnly


def config() -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
                  interventions=())


@pytest.fixture()
def rig(tmp_path):
    engine = Engine(FakeModel())
    store = RealityStore(tmp_path)
    conversations = ConversationStore(tmp_path, decode=lambda ids: "A first idea")
    attempts = AttemptStore(tmp_path)
    for prompt in ("A first idea", "A second turn"):
        store.put(engine.run(BranchRequest(conversation_id="c1", prompt=prompt,
                                           config=config(), max_new_tokens=3)).reality)
    yield tmp_path, store, conversations, attempts
    attempts.close()
    conversations.close()
    store.close()


# ------------------------------------------------------------------- errors
def test_every_documented_code_has_a_status():
    assert status_for(StoreNotReady("x")) == 503
    assert status_for(ConversationNotFound("x")) == 404
    assert status_for(NoemaError("x")) == 500


def test_an_untyped_error_does_not_leak_its_text():
    body = payload_for(RuntimeError("/home/someone/secret/path failed"))
    assert body == {"code": "INTERNAL_ERROR", "detail": "an unexpected error occurred"}


def test_a_typed_error_carries_its_context():
    body = payload_for(NoemaError("no", attempt_id="a_1", status="running"))
    assert body["code"] == "NOEMA_ERROR"
    assert body["context"] == {"attempt_id": "a_1", "status": "running"}


def test_a_read_only_store_refuses_writes_with_a_503_code():
    with pytest.raises(StoreNotReady) as excinfo:
        require_writable(degraded=False, read_only=True)
    assert excinfo.value.code == "STORE_NOT_READY"
    assert status_for(excinfo.value) == 503


def test_writes_are_allowed_in_normal_mode():
    require_writable(degraded=False, read_only=False)


# -------------------------------------------------------------- conversations
def test_listing_returns_the_documented_shape(rig):
    _, _, conversations, _ = rig
    payload = list_conversations(conversations)
    assert set(payload) == {"conversations", "count", "include_hidden", "limit", "offset"}
    assert payload["count"] == 1
    assert payload["conversations"][0]["conversation_id"] == "c1"


def test_the_limit_is_clamped_rather_than_trusted(rig):
    _, _, conversations, _ = rig
    assert list_conversations(conversations, limit=0)["limit"] == 1
    assert list_conversations(conversations, limit=100_000)["limit"] == 200
    assert list_conversations(conversations, offset=-5)["offset"] == 0


def test_a_missing_conversation_is_a_typed_404(rig):
    _, _, conversations, _ = rig
    with pytest.raises(ConversationNotFound) as excinfo:
        get_conversation(conversations, "nope")
    assert status_for(excinfo.value) == 404


def test_turns_carry_what_the_ui_draws(rig):
    _, store, _, _ = rig
    payload = conversation_turns(store, "c1")
    assert payload["count"] == 2
    turn = payload["turns"][0]
    for key in ("reality_id", "turn_index", "label", "state", "relation", "parent_ids", "text",
                "stop_reason", "gen_tokens", "prompt_len", "token_provenance", "config_hash",
                "simulated"):
        assert key in turn
    assert turn["simulated"] is True


def test_an_unknown_conversation_has_no_turns_rather_than_an_error(rig):
    _, store, _, _ = rig
    assert conversation_turns(store, "ghost") == {"conversation_id": "ghost", "count": 0,
                                                  "turns": []}


def test_rename_trims_and_persists(rig):
    _, _, conversations, _ = rig
    payload = rename_conversation(conversations, "c1", "  Tidal   notes ")
    assert payload["title"] == "Tidal notes"
    assert payload["title_source"] == "user"
    assert get_conversation(conversations, "c1")["title"] == "Tidal notes"


def test_rename_rejects_an_empty_title(rig):
    _, _, conversations, _ = rig
    with pytest.raises(NoemaError):
        rename_conversation(conversations, "c1", "   ")


def test_rename_of_an_unknown_conversation_is_a_404(rig):
    _, _, conversations, _ = rig
    with pytest.raises(ConversationNotFound):
        rename_conversation(conversations, "ghost", "x")


def test_hide_and_unhide_are_explicit_and_idempotent(rig):
    _, _, conversations, _ = rig
    first = hide_conversation(conversations, "c1")
    second = hide_conversation(conversations, "c1")
    assert first["changed"] is True and second["changed"] is False
    assert list_conversations(conversations)["count"] == 0
    assert list_conversations(conversations, include_hidden=True)["count"] == 1
    assert unhide_conversation(conversations, "c1")["changed"] is True


def test_a_hidden_conversation_still_exports(rig):
    _, _, conversations, _ = rig
    hide_conversation(conversations, "c1")
    payload = export_conversation(conversations, "c1")
    assert payload["schema"] == 1
    assert len(payload["realities"]) == 2
    assert payload["conversation"]["hidden"] is True


def test_export_of_an_unknown_conversation_is_a_404(rig):
    _, _, conversations, _ = rig
    with pytest.raises(ConversationNotFound):
        export_conversation(conversations, "ghost")


def test_every_mutation_is_refused_while_degraded(rig):
    _, _, conversations, _ = rig
    for call in (
        lambda: rename_conversation(conversations, "c1", "x", degraded=True),
        lambda: hide_conversation(conversations, "c1", degraded=True),
        lambda: unhide_conversation(conversations, "c1", degraded=True),
    ):
        with pytest.raises(StoreNotReady):
            call()
    # …and reading still works, which is the entire point of degraded mode.
    assert get_conversation(conversations, "c1")["reality_count"] == 2


# ------------------------------------------------------------- read-only store
def test_a_read_only_store_refuses_every_write_path(rig):
    path, store, _, _ = rig
    real = store.all()[0]
    store.close()
    read_only = RealityStore(path, read_only=True)
    try:
        assert read_only.count() == 2
        assert read_only.get(real.reality_id).reality_id == real.reality_id
        with pytest.raises(StoreReadOnly):
            read_only.put(real)
        with pytest.raises(StoreReadOnly):
            read_only.append_event({"kind": "x"})
        with pytest.raises(StoreReadOnly):
            read_only._init_schema()
    finally:
        read_only.close()


def test_a_read_only_store_creates_nothing(tmp_path):
    target = tmp_path / "absent"
    with pytest.raises(StoreReadOnly):
        RealityStore(target, read_only=True)
    assert not target.exists()
