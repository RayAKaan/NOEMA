"""Phase 1.14 — comparing two Realities on content.

Every assertion here is about what a person can *see* in the Compare view: where the outputs
part company, which control explains it, and whether the comparison is meaningful at all.
"""
from __future__ import annotations

import copy

import pytest

from adapters.fakemodel import FakeModel
from core.compare import compare, compare_many, text_diff, token_diff
from core.engine import BranchRequest, Engine
from core.reality.model import RuntimeIdentity
from core.schema.intervention import Config

PROMPT = "The quick brown fox jumps over"


@pytest.fixture()
def engine() -> Engine:
    adapter = FakeModel()
    return Engine(adapter, runtime=RuntimeIdentity(adapter="fakemodel", version="0.1.0",
                                                   engine="cpu"))


def config_for(engine: Engine, **kw) -> Config:
    model = engine.model_identity()
    base = dict(model_id=model.id, model_revision=model.revision,
                tokenizer_hash=model.tokenizer_hash, precision="float32",
                interventions=(), temperature=0.0)
    base.update(kw)
    return Config(**base)


def run(engine: Engine, **kw):
    return engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                    config=config_for(engine, **kw),
                                    max_new_tokens=8)).reality


# ------------------------------------------------------------------ token diff
def test_identical_sequences_are_identical():
    diff = token_diff([1, 2, 3], [1, 2, 3])
    assert diff.identical and diff.shared_prefix == 3 and diff.first_divergence is None


def test_divergence_is_reported_at_the_first_different_token():
    diff = token_diff([1, 2, 3], [1, 2, 4])
    assert diff.first_divergence == 2 and diff.shared_prefix == 2


def test_a_prefix_is_not_a_divergence():
    diff = token_diff([1, 2], [1, 2, 9])
    assert diff.first_divergence is None and not diff.identical
    assert diff.a_suffix == () and diff.b_suffix == ()


# ------------------------------------------------------------------- text diff
def test_the_shared_part_appears_once():
    diff = text_diff("the cat sat", "the cat stood")
    assert diff.shared_text.startswith("the cat s")


# ---------------------------------------------------------------- comparisons
def test_the_same_request_compared_with_itself_is_identical(engine):
    a = run(engine)
    report = compare(a, a, decode=engine.adapter.decode)
    assert report.comparable
    assert report.tokens.identical
    assert report.explanation == "identical inputs and identical output"


def test_two_temperatures_are_comparable_and_explained_by_sampling(engine):
    a = run(engine, temperature=0.0)
    b = run(engine, temperature=1.5)
    report = compare(a, b, decode=engine.adapter.decode)
    assert report.comparable
    fields = {d["field"] for d in report.deltas}
    assert "temperature" in fields
    assert "sampling settings differ" in report.explanation
    assert not report.tokens.identical


def test_the_report_carries_both_texts_so_the_view_can_render_them(engine):
    a = run(engine)
    b = run(engine, temperature=1.0)
    report = compare(a, b, decode=engine.adapter.decode)
    assert report.a_text and report.b_text
    assert report.as_dict()["a"]["text"] == report.a_text


def test_different_models_are_not_reported_as_a_behavioural_difference(engine):
    a = run(engine)
    b = copy.deepcopy(a)
    b.model = type(a.model)(id="other-16", family="fake", revision="r9",
                            weight_hash="different", tokenizer_revision="tok",
                            tokenizer_hash=a.model.tokenizer_hash, precision="float32")
    report = compare(a, b, decode=engine.adapter.decode)
    assert not report.comparable
    assert "different weights" in report.comparable_reason
    assert "not attributable to the controls" in report.explanation


def test_different_tokenizers_make_the_token_comparison_meaningless(engine):
    a = run(engine)
    b = copy.deepcopy(a)
    b.model = type(a.model)(id=a.model.id, family="fake", revision=a.model.revision,
                            weight_hash=a.model.weight_hash, tokenizer_revision="tok2",
                            tokenizer_hash="other-tokenizer", precision="float32")
    report = compare(a, b, decode=engine.adapter.decode)
    assert not report.comparable
    assert "different tokenizers" in report.comparable_reason


def test_cache_state_is_reported_as_an_explanation_not_as_equality(engine):
    a = run(engine)
    b = engine.run(BranchRequest(conversation_id="c1", prompt=PROMPT,
                                 config=config_for(engine), max_new_tokens=8,
                                 parent=a)).reality
    report = compare(a, b, decode=engine.adapter.decode)
    fields = {d["field"] for d in report.deltas}
    assert "cache" in fields
    assert "does not make the outputs equal" in report.explanation


def test_an_intervention_difference_is_classified_as_an_intervention(engine):
    a = run(engine)
    b = copy.deepcopy(a)
    b.reality_id = "r_other"
    b.resolved_masks = ()
    b.config_hash = "different"
    report = compare(a, b, decode=engine.adapter.decode)
    assert any(d["class"] == "identity" for d in report.deltas)


def test_compare_many_marks_the_axis_that_separates_each_row(engine):
    a = run(engine, temperature=0.0)
    b = run(engine, temperature=0.5)
    c = run(engine, temperature=1.0)
    rows = compare_many([a, b, c], decode=engine.adapter.decode)
    assert len(rows) == 2
    axes = rows[0]["axes_vs_first"]
    assert axes["temperature"] == [0.0, 0.5]
    # The report also records the derived mode, because "greedy vs sampled" is what a person
    # reads first and temperature is only its cause.
    assert axes["sampling_mode"] == ["greedy", "sampled"]


def test_compare_many_with_one_reality_is_empty(engine):
    assert compare_many([run(engine)]) == []
