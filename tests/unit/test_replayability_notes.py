"""Replayability is two facts, and the interface used to merge them.

The route that publishes a run's replayability classified every non-exact verdict as
"sampled decoding". A run halted by the repetition guardrail — greedy, unfinished — was
therefore described as sampled, which is false about the run rather than merely imprecise.

These tests pin the separation: completion first, fault second, decoding strategy third. They
assert the *sentence* as well as the verdict, because the defect was in the sentence.
"""
from __future__ import annotations

import pytest

from core.reality.model import (
    Fault,
    FaultKind,
    ModelIdentity,
    Reality,
    RealityState,
    RelationType,
    Replayability,
    RuntimeIdentity,
    StopReason,
    TokenHistory,
)


def _reality(
    *,
    state: RealityState = RealityState.COMPLETED,
    stop_reason: StopReason | None = StopReason.LENGTH,
    sampling_mode: str = "greedy",
    temperature: float = 0.0,
    fault: Fault | None = None,
) -> Reality:
    return Reality(
        reality_id="r_replay", conversation_id="conv-replay", turn_index=0, label="run",
        model=ModelIdentity(
            id="fake-16", family="fake", revision="fake-r1", weight_hash="w",
            tokenizer_revision="tok-r1", tokenizer_hash="tok", precision="float32"),
        runtime=RuntimeIdentity(adapter="fakemodel", version="1", engine="cpu"),
        config_hash="cfg", resolved_fingerprint="fp",
        token_history=TokenHistory(prompt_ids=(3, 1, 4), generated_ids=(1, 5, 9)),
        sampling_mode=sampling_mode, temperature=temperature,
        relation_type=RelationType.ROOT, state=state, stop_reason=stop_reason, fault=fault,
    )


# --------------------------------------------------------------------- the verdicts
def test_a_finished_greedy_run_is_exact():
    r = _reality()
    assert r.replayable() is Replayability.EXACT
    assert r.replay_note().startswith("exact:")
    assert "greedy" in r.replay_note()


def test_a_finished_sampled_run_is_configuration_only():
    r = _reality(sampling_mode="sampled", temperature=0.9)
    assert r.replayable() is Replayability.CONFIG_EQUIVALENT
    assert "sampled" in r.replay_note()
    assert "0.9" in r.replay_note()


def test_a_finished_run_interrupted_by_a_fault_is_approximate():
    r = _reality(fault=Fault(kind=FaultKind.GUARDRAIL, detail="repetition"))
    assert r.replayable() is Replayability.APPROXIMATE
    note = r.replay_note()
    assert note.startswith("approximate:")
    assert "guardrail" in note


# --------------------------------------------------------------------- the defect
def test_a_paused_greedy_run_is_never_called_sampled():
    """The exact regression: a paused, greedy, guardrail-halted run."""
    r = _reality(
        state=RealityState.PAUSED, stop_reason=StopReason.GUARDRAIL,
        fault=Fault(kind=FaultKind.GUARDRAIL, detail="repetition"),
    )
    assert r.replayable() is Replayability.UNAVAILABLE
    note = r.replay_note()
    assert "sampled" not in note.lower(), (
        f"a greedy run must not be described as sampled; got: {note!r}")
    assert "stopped before finishing" in note
    assert "guardrail" in note


def test_a_failed_run_names_the_failure_and_not_a_decoding_strategy():
    r = _reality(
        state=RealityState.FAILED, stop_reason=StopReason.ERROR,
        fault=Fault(kind=FaultKind.RUNTIME, detail="boom"),
    )
    note = r.replay_note()
    assert r.replayable() is Replayability.UNAVAILABLE
    assert "failed" in note and "runtime" in note
    assert "sampled" not in note.lower()


@pytest.mark.parametrize("state", [RealityState.PLANNED, RealityState.VALIDATED,
                                   RealityState.EXECUTING, RealityState.REJECTED])
def test_an_unfinished_or_refused_run_is_unavailable_for_replay(state):
    r = _reality(state=state, stop_reason=None)
    assert r.replayable() is Replayability.UNAVAILABLE
    note = r.replay_note()
    assert note.startswith("not replayable:")
    assert "does not change that" in note


def test_the_basis_is_the_recorded_metadata_and_nothing_else():
    r = _reality(
        state=RealityState.PAUSED, stop_reason=StopReason.GUARDRAIL,
        fault=Fault(kind=FaultKind.GUARDRAIL, detail="repetition"),
    )
    basis = r.replay_basis()
    assert basis["state"] == "paused"
    assert basis["stop_reason"] == "guardrail"
    assert basis["sampling"] == "greedy"
    assert basis["fault_kind"] == "guardrail"


def test_the_document_publishes_the_note_and_the_basis():
    doc = _reality().as_dict()
    validation = doc["validation"]
    assert validation["replayable"] == "exact"
    assert validation["replay_note"].startswith("exact:")
    assert validation["replay_basis"]["sampling"] == "greedy"
