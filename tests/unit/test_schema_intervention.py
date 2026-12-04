"""Track A acceptance: invalid specs rejected, stream mandatory, round-trip deterministic.

Every test here maps to an explicit Track A acceptance criterion or to a defect found in the
Phase 0.5 audit (noted inline).
"""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from core.schema.intervention import (
    Config,
    Guardrails,
    InterventionSpec,
    Positions,
    Schedule,
    Segment,
    Stream,
    Target,
    hash_payload,
)


def make_spec(**overrides):
    base = {
        "label": "Perspective · mid",
        "kind": "activation_steer",
        "target": {"model_family": "qwen2", "layers": [14], "stream": "resid_pre"},
        "alpha": 0.35,
        "vector_ref": "vec:perspective:qwen2.5-0.5b:L14:v3",
        "provenance": {"source": "caa_contrastive", "pairs_file": "vec/pairs.v1.jsonl"},
    }
    base.update(overrides)
    return InterventionSpec(**base)


# ---------------------------------------------------------------- stream mandatory (ADR-013)
def test_missing_stream_is_rejected():
    with pytest.raises(ValidationError) as exc:
        Target(model_family="qwen2", layers=[14])
    assert "stream" in str(exc.value)


def test_invalid_stream_name_is_rejected():
    with pytest.raises(ValidationError):
        Target(model_family="qwen2", layers=[14], stream="residual_stuff")


def test_phase0_streamless_spec_cannot_be_constructed():
    """The exact Phase 0 mistake: a spec that only recorded a layer."""
    with pytest.raises(ValidationError):
        InterventionSpec(
            label="old style", kind="activation_steer",
            target={"model_family": "gpt2", "layers": [8]},
            alpha=4.0, vector=(0.1, 0.2),
            provenance={"source": "caa_contrastive"},
        )


# ---------------------------------------------------------------- kind/stream coherence
def test_steering_requires_a_vector():
    with pytest.raises(ValidationError, match="vector_ref or vector"):
        make_spec(vector_ref=None)


def test_steering_cannot_target_logits():
    with pytest.raises(ValidationError):
        make_spec(target={"model_family": "qwen2", "layers": [-1], "stream": "logits"})


def test_logit_bias_must_target_logits_and_carry_no_vector():
    InterventionSpec(
        label="ban hedges", kind="logit_bias",
        target={"model_family": "qwen2", "layers": [-1], "stream": "logits"},
        provenance={"source": "manual"},
    )  # ok
    with pytest.raises(ValidationError):
        InterventionSpec(
            label="bad", kind="logit_bias",
            target={"model_family": "qwen2", "layers": [3], "stream": "resid_pre"},
            provenance={"source": "manual"},
        )
    with pytest.raises(ValidationError, match="must not carry a steering vector"):
        InterventionSpec(
            label="bad", kind="logit_bias",
            target={"model_family": "qwen2", "layers": [-1], "stream": "logits"},
            vector_ref="vec:x", provenance={"source": "manual"},
        )


def test_both_vector_and_ref_is_ambiguous_and_rejected():
    with pytest.raises(ValidationError, match="not both"):
        make_spec(vector=(0.1, 0.2))


def test_nan_alpha_rejected():
    with pytest.raises(ValidationError):
        make_spec(alpha=float("nan"))


# ---------------------------------------------------------------- positions (R5 Contract C)
def test_prompt_scope_with_every_step_is_rejected():
    """A prompt-scoped spec that claims every_step silently never fires during cached
    decoding. Reject at construction rather than no-op at runtime."""
    with pytest.raises(ValidationError, match="prefill_only"):
        Positions(scope="prompt", applies_at="every_step")


def test_prompt_scope_with_prefill_only_is_accepted():
    p = Positions(scope="prompt", applies_at="prefill_only")
    assert p.resolve(prompt_len=7, total_len=20) == (0, 7)


def test_span_requires_bounds():
    with pytest.raises(ValidationError):
        Positions(scope="span")
    with pytest.raises(ValidationError):
        Positions(scope="span", span=(5, 5))
    assert Positions(scope="span", span=(2, 4)).resolve(7, 20) == (2, 4)


def test_span_forbidden_outside_span_scope():
    with pytest.raises(ValidationError, match="only valid when scope='span'"):
        Positions(scope="all", span=(1, 2))


@pytest.mark.parametrize(
    "scope,expected",
    [("all", (0, 20)), ("prompt", (0, 7)), ("generated", (7, 20)), ("last", (19, 20))],
)
def test_scope_resolution(scope, expected):
    applies = "prefill_only" if scope == "prompt" else "every_step"
    assert Positions(scope=scope, applies_at=applies).resolve(7, 20) == expected


def test_span_clamped_to_total_length():
    assert Positions(scope="span", span=(15, 99)).resolve(7, 20) == (15, 20)


# ---------------------------------------------------------------- schedules
def test_schedule_alpha_at_is_total_and_monotone_in_step():
    s = Schedule(type="step_piecewise", segments=(
        Segment(from_step=0, to_step=40, alpha=0.0),
        Segment(from_step=40, to_step=None, alpha=0.35),
    ))
    assert s.alpha_at(0) == 0.0
    assert s.alpha_at(39) == 0.0
    assert s.alpha_at(40) == 0.35
    assert s.alpha_at(10_000) == 0.35


def test_schedule_must_start_at_zero():
    with pytest.raises(ValidationError, match="start at step 0"):
        Schedule(type="step_piecewise", segments=(Segment(from_step=5, to_step=None, alpha=1.0),))


def test_schedule_segments_must_not_overlap():
    with pytest.raises(ValidationError, match="overlap"):
        Schedule(type="step_piecewise", segments=(
            Segment(from_step=0, to_step=10, alpha=0.0),
            Segment(from_step=5, to_step=None, alpha=1.0),
        ))


def test_unimplemented_schedule_types_are_rejected():
    """Registered but unimplemented must fail loudly, not silently behave as static."""
    for kind in ("token_class", "state_gated"):
        with pytest.raises(ValidationError, match="not implemented"):
            Schedule(type=kind, segments=(Segment(from_step=0, to_step=None, alpha=1.0),))


def test_spec_alpha_for_step_uses_schedule_when_present():
    spec = make_spec(schedule={
        "type": "step_piecewise",
        "segments": [{"from_step": 0, "to_step": 8, "alpha": 0.0},
                     {"from_step": 8, "to_step": None, "alpha": 0.5}],
    })
    assert spec.alpha_for_step(3) == 0.0
    assert spec.alpha_for_step(8) == 0.5


# ---------------------------------------------------------------- hashing & round-trip
def test_spec_hash_is_deterministic_and_key_order_independent():
    a = make_spec()
    payload = json.loads(json.dumps(a.model_dump(mode="json")))
    reordered = dict(reversed(list(payload.items())))
    assert a.spec_hash == make_spec().spec_hash
    assert hash_payload(payload) == hash_payload(reordered)


def test_different_alpha_changes_hash():
    assert make_spec(alpha=0.35).spec_hash != make_spec(alpha=0.55).spec_hash


def test_different_stream_changes_hash():
    """ADR-013: resid_pre vs resid_post are different interventions and must not collide."""
    pre = make_spec(target={"model_family": "qwen2", "layers": [14], "stream": "resid_pre"})
    post = make_spec(target={"model_family": "qwen2", "layers": [14], "stream": "resid_post"})
    assert pre.spec_hash != post.spec_hash


def test_spec_round_trips_through_json_exactly():
    spec = make_spec(schedule={
        "type": "step_piecewise",
        "segments": [{"from_step": 0, "to_step": None, "alpha": 0.2}]})
    dumped = spec.model_dump(mode="json")
    restored = InterventionSpec.model_validate(dumped)
    assert restored == spec
    assert restored.spec_hash == spec.spec_hash


def test_schema_version_is_pinned_and_enforced():
    assert make_spec().spec_version == "2.0"
    with pytest.raises(ValidationError):
        make_spec(spec_version="1.0")


def test_unknown_fields_are_rejected_not_ignored():
    """extra='forbid' everywhere: a typo must not silently configure nothing."""
    with pytest.raises(ValidationError):
        make_spec(alphaa=0.5)


# ---------------------------------------------------------------- Config
def test_config_groups_by_layer_and_stream():
    cfg = Config(
        model_id="qwen", model_revision="r1", tokenizer_hash="t", precision="bf16",
        interventions=(make_spec(), make_spec(
            target={"model_family": "qwen2", "layers": [14], "stream": "resid_post"})),
    )
    grouped = cfg.by_layer()
    assert set(grouped) == {(14, Stream.RESID_PRE), (14, Stream.RESID_POST)}


def test_config_dedupe_removes_identical_specs_only():
    a, b = make_spec(), make_spec()
    c = make_spec(alpha=0.9)
    cfg = Config(model_id="q", model_revision="r", tokenizer_hash="t", precision="bf16",
                 interventions=(a, b, c))
    assert len(cfg.dedupe().interventions) == 2


def test_config_hash_changes_with_model_revision():
    def cfg(rev):
        return Config(model_id="q", model_revision=rev, tokenizer_hash="t",
                      precision="bf16").config_hash
    assert cfg("r1") != cfg("r2")


def test_sampling_mode_derived_from_temperature():
    base = dict(model_id="q", model_revision="r", tokenizer_hash="t", precision="bf16")
    assert Config(**base).sampling_mode == "greedy"
    assert Config(**base, temperature=0.9).sampling_mode == "sampled"


# ---------------------------------------------------------------- taxonomy (brief §10.1)
def test_kinds_are_classified_so_ui_cannot_mislabel():
    assert make_spec().is_activation_intervention
    logit = InterventionSpec(
        label="ban", kind="logit_bias",
        target={"model_family": "q", "layers": [-1], "stream": "logits"},
        provenance={"source": "manual"})
    assert not logit.is_activation_intervention
    attn = InterventionSpec(
        label="span", kind="attention_score_bias",
        target={"model_family": "q", "layers": [3], "stream": "attn_scores"},
        provenance={"source": "manual"})
    assert not attn.is_activation_intervention


def test_guardrail_defaults_match_measured_threshold():
    """exp5c derived 0.40 from labelled data; the default must be that number."""
    assert Guardrails().max_repeat_ratio == 0.40
