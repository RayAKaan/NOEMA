"""The manuscript model and its store.

The tests that matter here are the authorship ones. A document that records "generated" on text
a person rewrote is worse than no record at all, because the interface will then offer an exact
continuation from text the model never produced.
"""

from __future__ import annotations

import pytest

from adapters.fakemodel import FakeModel
from core.document import (
    KIND_EDITED,
    KIND_GENERATED,
    KIND_USER,
    DocumentError,
    append_generated,
    append_user,
    digest_of,
    edit_segment,
    export_text,
    new_document,
    remove_segment,
    summary_of,
)
from core.engine import BranchRequest, Engine
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config
from store.documents import DocumentReadOnly, DocumentStore


@pytest.fixture()
def reality():
    adapter = FakeModel()
    engine = Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                     engine="cpu"))
    m = engine.model_identity()
    cfg = Config(model_id=m.id, model_revision=m.revision, tokenizer_hash=m.tokenizer_hash,
                 precision="float32")
    return engine.run(BranchRequest(conversation_id="c1", prompt="the harbour at dusk",
                                    config=cfg, max_new_tokens=6)).reality


def make_document(now: float = 1.0):
    return new_document(conversation_id="c1", title="Harbour", now=now)


# ------------------------------------------------------------------ identity
def test_a_new_document_is_empty_and_revisioned_from_zero():
    document = make_document()
    assert document["segments"] == []
    assert document["revision"] == 0
    assert document["schema"] == "noema.document/1"
    assert document["document_id"].startswith("doc-")


def test_a_document_needs_a_conversation():
    with pytest.raises(DocumentError) as caught:
        new_document(conversation_id="", now=1.0)
    assert caught.value.code == "DOCUMENT_NO_CONVERSATION"


# ------------------------------------------------------------------ user text
def test_user_text_carries_no_token_span():
    document = append_user(make_document(), "I began here.", now=2.0)
    segment = document["segments"][0]
    assert segment["kind"] == KIND_USER
    assert segment["token_span"] is None
    assert segment["exact_tokens"] is False
    assert segment["reality_id"] is None
    assert document["revision"] == 1


def test_an_empty_append_is_refused():
    with pytest.raises(DocumentError) as caught:
        append_user(make_document(), "   ", now=2.0)
    assert caught.value.code == "DOCUMENT_EMPTY_SEGMENT"


# ------------------------------------------------------------------ generated text
def test_a_generated_segment_takes_its_text_and_span_from_the_reality(reality):
    document = append_generated(make_document(), reality, now=2.0)
    segment = document["segments"][0]
    assert segment["kind"] == KIND_GENERATED
    assert segment["text"] == reality.text
    assert segment["reality_id"] == reality.reality_id
    assert segment["token_span"] == {"start": reality.prompt_len,
                                    "end": reality.token_history.total_len}
    assert segment["exact_tokens"] is True


def test_a_reality_without_text_is_refused_rather_than_shown_empty():
    class Bare:
        reality_id = "r-x"
        text = None
        state = type("S", (), {"value": "completed"})()
        token_history = type("H", (), {"generated_ids": ()})()
        prompt_len = 3

    with pytest.raises(DocumentError) as caught:
        append_generated(make_document(), Bare(), now=2.0)
    assert caught.value.code == "DOCUMENT_REALITY_NO_TEXT"


def test_an_unfinished_reality_is_refused():
    class Running:
        reality_id = "r-y"
        text = "partial"
        state = type("S", (), {"value": "executing"})()
        token_history = type("H", (), {"generated_ids": (1, 2)})()
        prompt_len = 3

    with pytest.raises(DocumentError) as caught:
        append_generated(make_document(), Running(), now=2.0)
    assert caught.value.code == "DOCUMENT_REALITY_NOT_COMPLETED"


def test_a_guardrail_paused_run_is_terminal_and_keeps_its_exact_text():
    """A guardrail stop is terminal with an exact token history, not an unfinished run.

    The fake provider trips the repetition guard at the UI's default length, so if a paused run
    could not be kept, the ordinary compose flow would never reach the manuscript.
    """
    class Paused:
        reality_id = "r-p"
        text = "partial but real"
        state = type("S", (), {"value": "paused"})()
        token_history = type("H", (), {"generated_ids": (1, 2, 3)})()
        prompt_len = 4

    document = append_generated(make_document(), Paused(), now=2.0)
    segment = document["segments"][0]
    assert segment["kind"] == KIND_GENERATED
    assert segment["text"] == "partial but real"
    assert segment["token_span"] == {"start": 4, "end": 7}
    assert segment["exact_tokens"] is True


# ------------------------------------------------------------------ the authorship rule
def test_editing_generated_text_drops_its_token_span():
    document = new_document(conversation_id="c1", now=1.0)
    document = append_user(document, "opening", now=2.0)
    segment_id = document["segments"][0]["id"]

    # Simulate a generated segment with a span, then edit it.
    document["segments"][0].update({
        "kind": KIND_GENERATED, "reality_id": "r-1", "exact_tokens": True,
        "token_span": {"start": 4, "end": 9},
    })
    edited = edit_segment(document, segment_id, "a person rewrote this", now=3.0)
    segment = edited["segments"][0]
    assert segment["kind"] == KIND_EDITED
    assert segment["token_span"] is None
    assert segment["exact_tokens"] is False
    # The origin is still recorded: the text descended from that Reality.
    assert segment["reality_id"] == "r-1"
    assert segment["edited_at"] == 3.0


def test_editing_user_text_does_not_claim_a_model_produced_it():
    document = append_user(make_document(), "mine", now=2.0)
    edited = edit_segment(document, document["segments"][0]["id"], "still mine", now=3.0)
    assert edited["segments"][0]["kind"] == KIND_USER
    assert edited["segments"][0]["exact_tokens"] is False


def test_reverting_to_the_generated_characters_restores_the_span():
    document = append_user(make_document(), "seed", now=2.0)
    segment_id = document["segments"][0]["id"]
    document["segments"][0].update({
        "kind": KIND_GENERATED, "reality_id": "r-1", "exact_tokens": True,
        "token_span": {"start": 4, "end": 9},
    })
    edited = edit_segment(document, segment_id, "changed", now=3.0)
    restored = edit_segment(edited, segment_id, "seed", now=4.0)
    segment = restored["segments"][0]
    assert segment["kind"] == KIND_GENERATED
    assert segment["token_span"] == {"start": 4, "end": 9}
    assert segment["exact_tokens"] is True


def test_an_identical_edit_is_not_a_revision():
    document = append_user(make_document(), "same", now=2.0)
    before = document["revision"]
    same = edit_segment(document, document["segments"][0]["id"], "same", now=3.0)
    assert same["revision"] == before


def test_editing_an_unknown_segment_is_refused():
    with pytest.raises(DocumentError) as caught:
        edit_segment(make_document(), "seg-nope", "x", now=2.0)
    assert caught.value.code == "DOCUMENT_NO_SEGMENT"


# ------------------------------------------------------------------ history
def test_every_operation_is_recorded_in_history_oldest_first():
    document = append_user(make_document(), "one", now=2.0)
    document = append_user(document, "two", now=3.0)
    document = remove_segment(document, document["segments"][0]["id"], now=4.0)
    assert [entry["op"] for entry in document["history"]] == ["append_user", "append_user", "remove"]
    assert [entry["revision"] for entry in document["history"]] == [1, 2, 3]
    assert all(entry["digest"].startswith("sha256:") for entry in document["history"])


def test_the_digest_changes_when_the_content_changes():
    first = append_user(make_document(), "one", now=2.0)
    second = edit_segment(first, first["segments"][0]["id"], "one more", now=3.0)
    assert digest_of(first) != digest_of(second)


def test_a_summary_counts_authorship():
    document = append_user(make_document(), "two words", now=2.0)
    summary = summary_of(document)
    assert summary["user"] == 1
    assert summary["generated"] == 0
    assert summary["words"] == 2


def test_export_keeps_the_provenance_markers():
    document = append_user(make_document(), "mine", now=2.0)
    text = export_text(document)
    assert "[written]" in text
    assert "mine" in text
    assert "revision 1" in text


# ------------------------------------------------------------------ persistence
def test_a_document_round_trips_through_the_store(tmp_path):
    store = DocumentStore(str(tmp_path))
    created = store.create(conversation_id="c1", title="Harbour", now=1.0)
    updated = store.save(append_user(created, "first line", now=2.0))
    reread = store.get(updated["document_id"])
    assert reread["segments"][0]["text"] == "first line"
    assert reread["revision"] == 1


def test_listing_filters_by_conversation_and_sorts_newest_first(tmp_path):
    store = DocumentStore(str(tmp_path))
    a = store.create(conversation_id="c1", title="A", now=1.0)
    store.create(conversation_id="c2", title="B", now=2.0)
    store.save(append_user(a, "changed", now=9.0))
    listed = store.list("c1")
    assert [item["title"] for item in listed] == ["A"]
    assert len(store.list()) == 2


def test_an_unknown_document_raises_keyerror(tmp_path):
    with pytest.raises(KeyError):
        DocumentStore(str(tmp_path)).get("doc-missing")


def test_a_path_like_document_id_is_refused(tmp_path):
    store = DocumentStore(str(tmp_path))
    with pytest.raises(DocumentError):
        store.get("../../etc/passwd")


def test_a_read_only_store_serves_reads_and_refuses_writes(tmp_path):
    writable = DocumentStore(str(tmp_path))
    created = writable.create(conversation_id="c1", title="A", now=1.0)
    read_only = DocumentStore(str(tmp_path), read_only=True)
    assert read_only.get(created["document_id"])["title"] == "A"
    with pytest.raises(DocumentReadOnly):
        read_only.save(created)


def test_a_corrupt_file_is_reported_not_hidden(tmp_path):
    store = DocumentStore(str(tmp_path))
    (store.root / "doc-broken.json").write_text("{not json", encoding="utf-8")
    listed = store.list()
    assert any(item.get("unreadable") for item in listed)


def test_an_interrupted_write_leaves_the_previous_revision_readable(tmp_path, monkeypatch):
    store = DocumentStore(str(tmp_path))
    created = store.create(conversation_id="c1", title="A", now=1.0)
    store.save(append_user(created, "keep me", now=2.0))

    def explode(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", explode)
    with pytest.raises(OSError):
        store.save(append_user(store.get(created["document_id"]), "lost", now=3.0))
    monkeypatch.undo()

    recovered = store.get(created["document_id"])
    assert recovered["segments"][0]["text"] == "keep me"
    assert len(recovered["segments"]) == 1
    # The temporary file did not survive as a stray document.
    assert not list(store.root.glob("*.tmp"))
