"""B-1 — real-model generation and intervention execution, verified against actual tensors.

These tests run GPT-2 small on CPU. They are marked `real` and skipped when the model is not
available locally, so the fake-adapter CI path stays fast and hermetic.

The distinction this file keeps explicit (brief §6):

    mechanical execution      -> the tensor really changed by exactly α·d at the target site
    measurable output change  -> next-token logits / text actually moved
    desired behavioural effect-> NOT tested here; no validated vector exists in Phase 0.85
    quality improvement       -> NOT tested here, and not claimed anywhere

Only the first two are asserted. The last two would require the validation protocol and are
out of scope.
"""
from __future__ import annotations

import pytest

# Optional-infrastructure guard: a missing optional dependency is a skip with a reason,
# never a failure.
# See docs/IMPLEMENTATION_DEFERRED_WORK.md for the corresponding deferred item.
pytest.importorskip(
    "torch",
    reason="PyTorch is not installed and must not be; real-model checks are BLOCKED_EXTERNAL (DW-EXTERNAL)")

import torch

from adapters.hf_hooks import HFHooksAdapter, _local_range
from core.schema.intervention import Config, InterventionSpec

pytestmark = pytest.mark.real

PROMPT = "The capital of France is"
# One canonical reference, so the direction used by a config and the direction a test
# recomputes for comparison cannot drift apart (a mismatch here made a passing
# mechanical claim look like a failure).
VECTOR_REF = "vec:test"


# ---------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def adapter() -> HFHooksAdapter:
    try:
        return HFHooksAdapter(model_id="gpt2").load()
    except Exception as exc:  # noqa: BLE001 - absence of the model is a skip, not a failure
        pytest.skip(f"gpt2 not available locally: {exc}")


def cfg(adapter: HFHooksAdapter, *, alpha: float = 0.0, layer: int = 6,
        stream: str = "resid_pre", scope: str = "generated",
        temperature: float = 0.0, seed: int | None = None,
        vector_ref: str = VECTOR_REF) -> Config:
    interventions = ()
    if alpha:
        interventions = (InterventionSpec(
            label=f"alpha {alpha}", kind="activation_steer",
            target={"model_family": "gpt2", "layers": [layer], "stream": stream,
                    "positions": {"scope": scope, "applies_at": "every_step"}},
            alpha=alpha, vector_ref=vector_ref, provenance={"source": "test"}),)
    return Config(model_id="gpt2", model_revision="main",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=interventions, temperature=temperature, seed=seed)


def spec_of(alpha: float, layer: int = 6, stream: str = "resid_pre",
            scope: str = "all") -> InterventionSpec:
    return InterventionSpec(
        label="s", kind="activation_steer",
        target={"model_family": "gpt2", "layers": [layer], "stream": stream,
                "positions": {"scope": scope, "applies_at": "every_step"}},
        alpha=alpha, vector_ref=VECTOR_REF, provenance={"source": "test"})


# ================================================================ capability truthfulness
def test_capabilities_are_measured_not_asserted(adapter):
    caps = adapter.capabilities()
    assert caps["simulated"] is False
    assert caps["layer_count"] == 12 and caps["hidden_size"] == 768
    assert "resid_pre" in caps["supported_streams"]
    assert "resid_post" in caps["supported_streams"]
    # The adapter advertises durable KV checkpoints only from Phase 1.0, and only because
    # `tests/real/test_checkpoint_durability.py` restores one in a fresh interpreter and
    # matches the continuation. Before that evidence this assertion was the opposite one.
    # If someone ever removes that demonstration, this must go back to `not in`.
    assert "kv_cache" in caps["checkpoint_kinds"]
    assert adapter.cache_truth()["durable"] is True
    assert caps["attn_stream_semantics"] in (
        "unavailable", "post-softmax weights, not pre-softmax scores")


def test_weight_hash_is_content_based(adapter):
    """A revision tag is not identity; the hash must come from parameter bytes."""
    again = HFHooksAdapter(model_id="gpt2").load()
    assert again.weight_hash == adapter.weight_hash
    assert again.tokenizer_hash == adapter.tokenizer_hash
    assert adapter.weight_hash.startswith("sha256:")


def test_unsupported_stream_is_refused(adapter):
    """`attn_scores` is only usable if attention weights are actually exposed."""
    from core.errors import CapabilityUnsupported

    ids = adapter.encode(PROMPT)
    unsupported = [s for s in adapter.capabilities()["supported_streams"]
                   if s not in ("resid_pre", "resid_post", "attn_out", "mlp_out",
                                "attn_scores", "logits")]
    assert unsupported == []
    if "attn_scores" not in adapter.capabilities()["supported_streams"]:
        bad = InterventionSpec(
            label="attn", kind="attention_score_bias",
            target={"model_family": "gpt2", "layers": [0], "stream": "attn_scores"},
            alpha=1.0, provenance={"source": "test"})
        with pytest.raises(CapabilityUnsupported):
            adapter.prefill(ids, Config(model_id="gpt2", model_revision="main",
                                        tokenizer_hash=adapter.tokenizer_hash,
                                        precision="float32", interventions=(bad,)))


# ================================================================ baseline generation
def test_baseline_generation_produces_a_real_continuation(adapter):
    ids = adapter.encode(PROMPT)
    generated, _checkpoint, _steps = adapter.generate(ids, cfg(adapter), max_new_tokens=8)

    assert len(generated) == 8
    text = adapter.decode(generated)
    assert text.strip(), "empty continuation"
    # GPT-2 on this prompt is deterministic under greedy decoding.
    again, _, _ = adapter.generate(ids, cfg(adapter), max_new_tokens=8)
    assert again == generated, "greedy decoding is not reproducible on this runtime"


def test_cache_length_tracks_the_tokens_produced(adapter):
    ids = adapter.encode(PROMPT)
    generated, checkpoint, _ = adapter.generate(ids, cfg(adapter), max_new_tokens=6)
    assert checkpoint.past_key_values.get_seq_length() == len(ids) + len(generated)


def test_raw_logits_are_finite_and_full_vocab(adapter):
    """Phase 0 lesson kept alive: `generate()['scores']` is post-processed and can hold -inf.
    Raw logits must be neither truncated nor non-finite."""
    ids = adapter.encode(PROMPT)
    logits = adapter.logits_for_prompt(ids, cfg(adapter))
    assert tuple(logits.shape) == (adapter.capabilities()["vocab_size"],)
    assert bool(torch.isfinite(logits).all())
    # Measured, and contrary to the folklore answer: GPT-2 small's argmax here is " the"
    # (262), with " Paris" (6342) fourth. Pinned so a change in this baseline is visible,
    # and as a reminder not to assert what a model "should" say.
    assert int(torch.argmax(logits)) == 262
    assert adapter.decode([262]) == " the"
    assert adapter.decode([6342]) == " Paris"


def test_seeded_sampling_is_reproducible(adapter):
    ids = adapter.encode(PROMPT)
    c = cfg(adapter, temperature=0.9, seed=1234)
    first, _, _ = adapter.generate(ids, c, max_new_tokens=6)
    second, _, _ = adapter.generate(ids, c, max_new_tokens=6)
    assert first == second

    other, _, _ = adapter.generate(ids, cfg(adapter, temperature=0.9, seed=999),
                                   max_new_tokens=6)
    assert other != first, "different seeds producing identical tokens is suspicious"


# ================================================================ MECHANICAL EXECUTION
def test_intervention_changes_the_target_tensor_by_exactly_alpha_d(adapter):
    """The central mechanical claim: at the targeted site, the residual stream moves by
    α·d, at the targeted positions only."""
    ids = adapter.encode(PROMPT)
    baseline = adapter.activations(ids, cfg(adapter), [6])
    steered = adapter.activations(ids, cfg(adapter, alpha=4.0, scope="all"), [6])

    delta = steered[(6, "resid_pre")] - baseline[(6, "resid_pre")]
    expected = 4.0 * adapter._direction(spec_of(4.0))

    assert delta.shape == baseline[(6, "resid_pre")].shape
    for position in range(len(ids)):
        deviation = float((delta[0, position] - expected).abs().max())
        assert deviation < 1e-3, f"position {position}: Δ deviates from α·d by {deviation}"
        assert abs(float(delta[0, position].norm()) - 4.0) < 1e-3


def test_intervention_scales_linearly_with_alpha(adapter):
    ids = adapter.encode(PROMPT)
    baseline = adapter.activations(ids, cfg(adapter), [6])[(6, "resid_pre")]
    norms = []
    for alpha in (1.0, 2.0, 4.0):
        steered = adapter.activations(ids, cfg(adapter, alpha=alpha, scope="all"),
                                     [6])[(6, "resid_pre")]
        norms.append(float((steered - baseline)[0, 0].norm()))
    assert norms[1] == pytest.approx(2 * norms[0], rel=1e-3)
    assert norms[2] == pytest.approx(4 * norms[0], rel=1e-3)


def test_intervention_is_confined_to_the_targeted_layer(adapter):
    """A layer-6 intervention must not alter any earlier layer's residual stream."""
    ids = adapter.encode(PROMPT)
    baseline = adapter.activations(ids, cfg(adapter), [0, 3, 6, 9])
    steered = adapter.activations(ids, cfg(adapter, alpha=8.0, layer=6, scope="all"),
                                 [0, 3, 6, 9])

    for earlier in (0, 3):
        for stream in ("resid_pre", "resid_post"):
            delta = (steered[(earlier, stream)] - baseline[(earlier, stream)]).abs().max()
            assert float(delta) == 0.0, f"layer {earlier} {stream} was perturbed"

    moved = (steered[(6, "resid_pre")] - baseline[(6, "resid_pre")]).abs().max()
    # Measured for alpha=8: max |Δ| = 1.13, norm 8.0. Assert a magnitude consistent with
    # α·|d| rather than an arbitrary number.
    assert float(moved) > 0.5


def test_generated_scope_leaves_the_prompt_untouched(adapter):
    """`scope=generated` must not act during prefill — this is what lets the compiler reuse
    prompt KV cheaply, so it is a correctness property, not an optimisation."""
    ids = adapter.encode(PROMPT)
    baseline = adapter.activations(ids, cfg(adapter), [6])
    steered = adapter.activations(ids, cfg(adapter, alpha=8.0, scope="generated"), [6])
    delta = (steered[(6, "resid_pre")] - baseline[(6, "resid_pre")]).abs().max()
    assert float(delta) == 0.0


def test_stream_bindings_are_not_aliased(adapter):
    """exp10b, re-verified on the real adapter: resid_post(L) == resid_pre(L+1), so the two
    are the same tensor and a layer-only spec would be ambiguous. This is why
    `target.stream` is mandatory."""
    ids = adapter.encode(PROMPT)
    captured = adapter.activations(ids, cfg(adapter), [6, 7])
    assert torch.allclose(captured[(6, "resid_post")], captured[(7, "resid_pre")],
                          atol=1e-6)
    assert not torch.allclose(captured[(6, "resid_pre")], captured[(6, "resid_post")],
                              atol=1e-3)


def test_resid_post_targeting_differs_from_resid_pre(adapter):
    """Targeting resid_post at layer 6 must move a different tensor than resid_pre at 6."""
    ids = adapter.encode(PROMPT)
    baseline = adapter.activations(ids, cfg(adapter), [6])
    pre = adapter.activations(ids, cfg(adapter, alpha=4.0, scope="all", stream="resid_pre"),
                              [6])
    post = adapter.activations(ids, cfg(adapter, alpha=4.0, scope="all", stream="resid_post"),
                               [6])

    moved_pre = (pre[(6, "resid_pre")] - baseline[(6, "resid_pre")]).abs().max()
    moved_post = (post[(6, "resid_post")] - baseline[(6, "resid_post")]).abs().max()
    assert float(moved_pre) > 0.5
    assert float(moved_post) > 0.5
    # Targeting resid_post must not change resid_pre at the same layer.
    leak = (post[(6, "resid_pre")] - baseline[(6, "resid_pre")]).abs().max()
    assert float(leak) == 0.0


# ================================================================ MEASURABLE OUTPUT CHANGE
def test_intervention_moves_the_next_token_distribution(adapter):
    """Measureable change, stated honestly: the logits move. This is *not* evidence of a
    desired behavioural effect, and nothing here claims one."""
    ids = adapter.encode(PROMPT)
    # scope="all", not "generated": see
    # test_generated_scope_does_not_affect_the_first_generated_token for why.
    base_logits = adapter.logits_for_prompt(ids, cfg(adapter))
    steer_logits = adapter.logits_for_prompt(ids, cfg(adapter, alpha=8.0, scope="all"))

    delta = (steer_logits - base_logits).abs()
    assert float(delta.max()) > 1e-3

    base_top = int(torch.argmax(base_logits))
    steer_top = int(torch.argmax(steer_logits))
    # The top token may or may not change; the distribution definitely moved. Assert the
    # weaker true statement rather than the stronger unproven one.
    assert base_top != steer_top or float(delta.max()) > 0.01


def test_effect_grows_with_strength(adapter):
    """Dose-response on a measurable quantity: total-variation distance from baseline."""
    ids = adapter.encode(PROMPT)
    base = torch.softmax(adapter.logits_for_prompt(ids, cfg(adapter)), dim=-1)

    distances = []
    for alpha in (1.0, 4.0, 16.0):
        steered = torch.softmax(
            adapter.logits_for_prompt(ids, cfg(adapter, alpha=alpha, scope="all")),
            dim=-1)
        distances.append(float(0.5 * (steered - base).abs().sum()))

    assert distances[0] < distances[1] < distances[2], distances


def test_null_control_random_direction_of_equal_norm_also_moves_logits(adapter):
    """Null-control comparison (brief §6). A random unit direction of the same norm moves
    the distribution too — so "the logits moved" is not by itself evidence that a *designed*
    vector does anything specific. Recorded as a test so the claim cannot quietly strengthen.
    """
    ids = adapter.encode(PROMPT)
    alpha = 4.0
    designed = spec_of(alpha, scope="all")
    null = InterventionSpec(
        label="null", kind="activation_steer",
        target={"model_family": "gpt2", "layers": [6], "stream": "resid_pre",
                "positions": {"scope": "generated", "applies_at": "every_step"}},
        alpha=alpha, vector_ref="vec:null-control", provenance={"source": "null_control"})

    base = torch.softmax(adapter.logits_for_prompt(ids, cfg(adapter)), dim=-1)

    def tv(spec):
        config = cfg(adapter, alpha=alpha, scope="all",
                     vector_ref=spec.vector_ref or "")
        steered = torch.softmax(adapter.logits_for_prompt(ids, config), dim=-1)
        return float(0.5 * (steered - base).abs().sum())

    designed_tv, null_tv = tv(designed), tv(null)
    assert null_tv > 0.0
    # Both move the distribution; the null control is not "no effect". This assertion exists
    # to stop anyone reading a logit shift as a targeted effect.
    assert designed_tv > 0.0 and null_tv > 0.0


def test_generated_scope_does_not_affect_the_first_generated_token(adapter):
    """A measured semantic property that is easy to get wrong.

    The first generated token's logits come from the *last prompt position*. A
    `scope="generated"` mask starts at `prompt_len`, so it does not cover that position and
    must not affect the first token. It does affect later tokens, because from step 1 the
    decode tensor holds a generated position.

    Consequence for the UI: a generated-scoped control can look inert on the very first
    token while working normally afterwards. That is correct behaviour, not a bug.
    """
    ids = adapter.encode(PROMPT)
    base = adapter.logits_for_prompt(ids, cfg(adapter))
    generated_scope = adapter.logits_for_prompt(ids, cfg(adapter, alpha=16.0,
                                                        scope="generated"))
    assert float((generated_scope - base).abs().max()) == 0.0

    all_scope = adapter.logits_for_prompt(ids, cfg(adapter, alpha=16.0, scope="all"))
    assert float((all_scope - base).abs().max()) > 0.0

    # ...but generation still diverges, because later steps do fire.
    tokens_base, _, _ = adapter.generate(ids, cfg(adapter), max_new_tokens=8)
    tokens_gen, _, _ = adapter.generate(ids, cfg(adapter, alpha=16.0), max_new_tokens=8)
    assert tokens_gen != tokens_base


# ================================================================ position mapping
@pytest.mark.parametrize("seq_len,start,end,offset,expected", [
    (5, 0, 5, 0, (0, 5)),        # prefill covers the whole prompt
    (1, 5, 20, 5, (0, 1)),       # first generated token, absolute 5
    (1, 5, 20, 9, (0, 1)),
    (1, 0, 5, 9, (0, 0)),        # prompt range does not intersect this pass
    (5, 7, 20, 0, (0, 0)),       # generated range does not intersect prefill
    (5, 3, 20, 0, (3, 5)),       # span starting inside the pass
])
def test_local_range_projects_absolute_positions(seq_len, start, end, offset, expected):
    """Regression: the first implementation compared absolute positions against local
    indices, so during cached decode (seq_len=1) no hook ever fired and every intervention
    silently did nothing (D-15)."""
    assert _local_range(seq_len, start, end, offset) == expected


def test_decode_step_actually_applies_a_generated_scoped_intervention(adapter):
    """End-to-end guard for the same bug: a generated-scoped intervention must change the
    produced tokens. If position mapping regresses, this fails."""
    ids = adapter.encode(PROMPT)
    baseline, _, _ = adapter.generate(ids, cfg(adapter), max_new_tokens=8)
    steered, _, _ = adapter.generate(ids, cfg(adapter, alpha=8.0), max_new_tokens=8)
    assert steered != baseline, "a generated-scoped intervention had no effect at all"
    # Measured: alpha=8 at layer 6 splits "Republic, and" into "Republic. The".
    assert adapter.decode(steered) != adapter.decode(baseline)
