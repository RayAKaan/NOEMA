"""Phase 1.8 — the honesty layer around steering.

The rule these tests defend: the product may say what it measured, and nothing else. The
placeholder direction the fake adapter uses *does* move output, which is exactly why it needs a
type that cannot carry a semantic claim.
"""
from __future__ import annotations

import pytest

from core.steering.claims import (
    EXPLORATORY_COPY,
    ClaimRefused,
    ClaimStatus,
    DirectionManifest,
    DirectionRegistry,
    DirectionSource,
    is_semantic_claim,
    placeholder_direction,
)


def measured(**overrides) -> DirectionManifest:
    from core.steering.claims import Measurement

    base = dict(
        direction_id="d.curiosity", version="1", source=DirectionSource.MEASURED_ARTEFACT,
        hidden_width=768, layer=6, stream="resid_post", vector_digest="sha256:abc",
        derived_by="contrastive extraction over 40 pairs",
        status=ClaimStatus.MEASURED,
        claim="alpha=+2 moves the curiosity metric by +0.18 on 9 prompts, 3 seeds, 11% failure",
        measurement=Measurement(prompt_set_digest="sha256:p", prompts=9,
                                alphas=(-2.0, -1.0, 0.0, 1.0, 2.0), seeds=3,
                                metric="curiosity", axis="curiosity", effect=0.18,
                                failure_rate=0.11),
    )
    base.update(overrides)
    return DirectionManifest(**base)


# --------------------------------------------------------------- placeholders
def test_a_placeholder_cannot_claim_to_be_measured():
    with pytest.raises(ClaimRefused):
        DirectionManifest(
            direction_id="p", version="0", source=DirectionSource.SYNTHETIC_PLACEHOLDER,
            hidden_width=64, layer=1, stream="resid_post", vector_digest="d",
            derived_by="hash", status=ClaimStatus.MEASURED,
        )


def test_a_placeholder_cannot_carry_a_claim():
    with pytest.raises(ClaimRefused):
        DirectionManifest(
            direction_id="p", version="0", source=DirectionSource.SYNTHETIC_PLACEHOLDER,
            hidden_width=64, layer=1, stream="resid_post", vector_digest="d",
            derived_by="hash", claim="makes the model more philosophical",
        )


def test_the_placeholder_badge_says_exploratory_and_not_measured():
    manifest = placeholder_direction(64, 1, "resid_post", "digest")
    assert manifest.badge == "exploratory · not measured"
    assert manifest.disclosure == EXPLORATORY_COPY


def test_the_disclosure_never_mentions_a_direction_being_effective():
    manifest = placeholder_direction(64, 1, "resid_post", "digest")
    assert not is_semantic_claim(manifest.disclosure)


# ------------------------------------------------------------------- claims
def test_a_bounded_measured_claim_is_accepted():
    manifest = measured()
    assert manifest.badge == "measured"
    assert manifest.as_dict()["measurement"]["prompts"] == 9


@pytest.mark.parametrize("claim", [
    "steering works",
    "makes the model more philosophical",
    "better outputs",
    "improves reasoning",
    "higher quality",
])
def test_the_forbidden_vocabulary_is_refused(claim):
    with pytest.raises(ClaimRefused):
        measured(claim=claim)


def test_a_claim_without_a_number_or_axis_is_refused():
    with pytest.raises(ClaimRefused):
        measured(claim="the direction has an effect on the axis we care about")


def test_a_measured_status_requires_a_measurement():
    with pytest.raises(ClaimRefused):
        measured(measurement=None)


def test_a_measured_direction_must_state_its_claim():
    with pytest.raises(ClaimRefused):
        measured(claim="")


def test_an_unmeasured_artefact_may_exist_but_not_boast():
    manifest = measured(status=ClaimStatus.UNMEASURED, claim="", measurement=None)
    assert manifest.badge == "not measured"
    with pytest.raises(ClaimRefused):
        measured(status=ClaimStatus.UNMEASURED, claim="steering works", measurement=None)


def test_a_direction_without_a_digest_is_refused():
    with pytest.raises(ClaimRefused):
        measured(vector_digest="")


# ----------------------------------------------------------------- registry
def test_the_registry_refuses_a_duplicate_direction():
    registry = DirectionRegistry([measured()])
    with pytest.raises(ClaimRefused):
        registry.register(measured())


def test_the_registry_reports_the_phase_outcome_honestly():
    registry = DirectionRegistry([placeholder_direction(64, 1, "resid_post", "d")])
    payload = registry.as_payload()
    assert payload["measured_any"] is False
    assert "exploratory" in payload["outcome"]


def test_the_registry_payload_is_json_ready():
    import json

    registry = DirectionRegistry([measured(), placeholder_direction(64, 1, "resid_post", "d")])
    json.dumps(registry.as_payload())
    assert len(registry) == 2
    assert len(registry.measured()) == 1


def test_an_unknown_direction_is_a_typed_refusal():
    with pytest.raises(ClaimRefused):
        DirectionRegistry().get("nope")
