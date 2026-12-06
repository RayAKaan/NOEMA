"""Phase 1.12 T7: conversation listing, title derivation and soft deletion.

Spec: `docs/planning/plans/super-plan-mode-1795913063-rev3.md` §13.
"""
from __future__ import annotations

import json

import pytest

from adapters.fakemodel import FakeModel
from core.engine import BranchRequest, Engine
from core.schema.intervention import Config
from store.conversations import TITLE_LIMIT, ConversationStore
from store.reality_store import RealityStore


def config() -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash, precision="float32",
                  interventions=())


def put_turn(store: RealityStore, engine: Engine, prompt: str, *, conversation: str = "c1"):
    reality = engine.run(BranchRequest(conversation_id=conversation, prompt=prompt,
                                       config=config(), max_new_tokens=4)).reality
    store.put(reality)
    return reality


@pytest.fixture()
def rig(tmp_path):
    engine = Engine(FakeModel())
    store = RealityStore(tmp_path)
    first = put_turn(store, engine, "Write about tides")
    put_turn(store, engine, "Write about tides and the moon")
    conversations = ConversationStore(tmp_path, decode=lambda ids: "Write about tides")
    yield tmp_path, store, conversations, first
    conversations.close()
    store.close()


# ------------------------------------------------------------------- listing
def test_a_conversation_is_listed_from_its_realities(rig):
    _, _, conversations, first = rig
    listed = conversations.list()
    assert len(listed) == 1
    summary = listed[0]
    assert summary.conversation_id == "c1"
    assert summary.reality_count == 2
    assert summary.root_reality_id == first.reality_id
    assert summary.states == {"completed": 2}
    assert summary.hidden is False


def test_metadata_without_realities_is_invisible(rig):
    """The integrity rule: drive every listing from `realities`, so no orphan row can appear."""
    _, _, conversations, _ = rig
    conversations.ensure_meta("ghost")
    assert conversations.get("ghost") is None
    assert [c.conversation_id for c in conversations.list()] == ["c1"]


def test_an_unknown_conversation_returns_none(rig):
    _, _, conversations, _ = rig
    assert conversations.get("nope") is None


def test_listing_is_bounded(rig):
    _, _, conversations, _ = rig
    assert conversations.list(limit=0)  # clamped, never "no rows because limit is 0"
    assert len(conversations.list(limit=1)) == 1


# ------------------------------------------------------------------- titles
def test_title_comes_from_the_prompt_ids_not_the_generated_text(rig):
    path, _store, _, _ = rig
    calls: list[list[int]] = []

    def decode(ids):
        calls.append(list(ids))
        return "Write about tides"

    conversations = ConversationStore(path, decode=decode)
    try:
        summary = conversations.get("c1")
        assert summary.title == "Write about tides"
        assert summary.title_source == "derived"
        assert calls and len(calls[0]) > 0
    finally:
        conversations.close()


def test_a_long_first_line_is_truncated_with_an_ellipsis(tmp_path):
    store = RealityStore(tmp_path)
    put_turn(store, Engine(FakeModel()), "hi")
    store.close()
    conversations = ConversationStore(tmp_path, decode=lambda ids: "x" * 200 + "\nsecond line")
    try:
        summary = conversations.get("c1")
        assert summary.title.endswith("…")
        assert len(summary.title) == TITLE_LIMIT + 1
    finally:
        conversations.close()


def test_whitespace_is_collapsed(rig):
    path, _, _, _ = rig
    conversations = ConversationStore(path, decode=lambda ids: "  spaced \t  out \n\n more")
    try:
        assert conversations.get("c1").title == "spaced out"
    finally:
        conversations.close()


def test_a_missing_tokenizer_degrades_the_title_not_the_list(tmp_path):
    store = RealityStore(tmp_path)
    put_turn(store, Engine(FakeModel()), "hello")
    store.close()
    conversations = ConversationStore(tmp_path, decode=None)
    try:
        listed = conversations.list()
        assert len(listed) == 1
        assert listed[0].title == "Untitled conversation · 1 realities"
        assert listed[0].title_source == "unavailable"
        assert "no_tokenizer" in listed[0].warnings
    finally:
        conversations.close()


def test_a_decode_failure_degrades_one_row_only(rig):
    path, _, _, _ = rig

    def explode(ids):
        raise RuntimeError("tokenizer went away")

    conversations = ConversationStore(path, decode=explode)
    try:
        summary = conversations.get("c1")
        assert summary.title_source == "unavailable"
        assert "decode_failed" in summary.warnings
    finally:
        conversations.close()


def test_a_record_without_prompt_ids_is_unavailable_never_guessed(rig):
    """Legacy records without ids: the title says so rather than inventing one from `text`."""
    path, _, _, first = rig
    payload_path = next((path / "realities").glob(f"{first.reality_id}.json"))
    payload = json.loads(payload_path.read_text(encoding='utf-8'))
    payload["content"]["prompt_token_ids"] = []
    payload_path.write_text(json.dumps(payload, sort_keys=True, indent=2))

    conversations = ConversationStore(path, decode=lambda ids: "should never be used")
    try:
        summary = conversations.get("c1")
        assert summary.title_source == "unavailable"
        assert summary.title == "Untitled conversation · 2 realities"
        assert "no_prompt_ids" in summary.warnings
    finally:
        conversations.close()


def test_a_user_title_wins_permanently(rig):
    _, _, conversations, _ = rig
    conversations.set_title("c1", "Tidal notes")
    assert conversations.get("c1").title == "Tidal notes"
    assert conversations.get("c1").title_source == "user"
    conversations.set_title("c1", "Renamed")
    assert conversations.get("c1").title == "Renamed"


# ------------------------------------------------------------ hidden state
def test_delete_hides_and_is_idempotent(rig):
    _, _, conversations, _ = rig
    assert conversations.hide("c1") is True
    assert conversations.hide("c1") is False
    assert conversations.get("c1").hidden is True


def test_a_hidden_conversation_is_excluded_but_still_retrievable(rig):
    _, _, conversations, first = rig
    conversations.hide("c1")
    assert conversations.list() == []
    assert [c.conversation_id for c in conversations.list(include_hidden=True)] == ["c1"]
    assert conversations.get("c1") is not None
    exported = {r["reality_id"] for r in conversations.export("c1")["realities"]}
    assert first.reality_id in exported, "an export names the conversation explicitly" 


def test_unhide_restores_it(rig):
    _, _, conversations, _ = rig
    conversations.hide("c1")
    assert conversations.unhide("c1") is True
    assert conversations.unhide("c1") is False
    assert conversations.list()[0].hidden is False


def test_hiding_removes_nothing_from_the_store(rig):
    _, store, conversations, _ = rig
    before = store.count()
    conversations.hide("c1")
    assert store.count() == before


# ------------------------------------------------------------------- export
def test_export_contains_every_record_and_the_meta(rig):
    _, _, conversations, first = rig
    payload = conversations.export("c1")
    assert payload["schema"] == 1
    assert len(payload["realities"]) == 2
    assert payload["realities"][0]["reality_id"] == first.reality_id
    assert payload["conversation"]["reality_count"] == 2
    assert payload["missing_reality_files"] == []


def test_export_reports_missing_files_instead_of_failing(rig):
    path, _, conversations, first = rig
    (path / "realities" / f"{first.reality_id}.json").unlink()
    payload = conversations.export("c1")
    assert payload["missing_reality_files"] == [first.reality_id]
    assert len(payload["realities"]) == 1


def test_a_missing_record_file_does_not_break_the_listing(rig):
    path, _, conversations, first = rig
    (path / "realities" / f"{first.reality_id}.json").unlink()
    listed = conversations.list()
    assert listed[0].reality_count == 2
    assert conversations.missing_files("c1") == [first.reality_id]
