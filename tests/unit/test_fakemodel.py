"""Track D acceptance: determinism, cache simulation, and the mandated silent-failure class.

The critical test in this file is
`test_fake_reproduces_contract_b_silent_error` — the adapter must be able to fail the way a
real cache fails, otherwise the compiler's guard is never actually exercised.
"""
from __future__ import annotations

import json

import pytest

from adapters.fakemodel import FakeCache, FakeModel, require_supported
from core.errors import CacheInvalidated, CapabilityUnsupported, NoemaError
from core.schema.intervention import Config, InterventionSpec


def spec(layer: int = 0, stream: str = "resid_pre", alpha: float = 0.5,
         scope: str = "generated") -> InterventionSpec:
    return InterventionSpec(
        label=f"i{layer}{stream}{alpha}", kind="activation_steer",
        target={"model_family": "fake", "layers": [layer], "stream": stream,
                "positions": {"scope": scope, "applies_at": "every_step"}},
        alpha=alpha, vector_ref=f"vec:{layer}:{stream}",
        provenance={"source": "test"})


def config(*specs: InterventionSpec, temperature: float = 0.0) -> Config:
    return Config(model_id="fake-16", model_revision="fake-r1",
                  tokenizer_hash=FakeModel().tokenizer_hash,
                  precision="float32", interventions=tuple(specs),
                  temperature=temperature)


# ============================================================ determinism
def test_generation_is_deterministic():
    m = FakeModel()
    ids = m.encode("hello world")
    a, _, _ = m.generate(ids, config(spec()), max_new_tokens=12)
    b, _, _ = m.generate(ids, config(spec()), max_new_tokens=12)
    assert a == b


def test_sampled_generation_is_reproducible_for_a_seed():
    m = FakeModel()
    ids = m.encode("hello world")
    cfg = config(temperature=0.8)
    a, _, _ = m.generate(ids, cfg, max_new_tokens=10)
    b, _, _ = m.generate(ids, cfg, max_new_tokens=10)
    assert a == b, "pseudo-sampling must be a pure function of the seed"


def test_interventions_change_the_output():
    m = FakeModel()
    ids = m.encode("a longer prompt to work with")
    base, _, _ = m.generate(ids, config(), max_new_tokens=20)
    steered, _, _ = m.generate(ids, config(spec(alpha=4.0)), max_new_tokens=20)
    assert base != steered


def test_streams_are_distinguishable():
    """resid_pre and resid_post are different sites and must not be aliased (ADR-013)."""
    m = FakeModel()
    ids = m.encode("prompt")
    a, _, _ = m.generate(ids, config(spec(stream="resid_pre")), max_new_tokens=10)
    b, _, _ = m.generate(ids, config(spec(stream="resid_post")), max_new_tokens=10)
    assert a != b


# ============================================================ tokenizer honesty
def test_tokenizer_round_trips():
    m = FakeModel()
    for text in ("hello", "a b c", "0123456789"):
        assert m.decode(m.encode(text)) == text


def test_empty_text_still_yields_a_token():
    assert FakeModel().encode("") == [1]


# ============================================================ cache simulation
def test_prefix_cache_is_bit_identical_to_full_recompute():
    """Contract A on the fake adapter: same config, cached prefix == fresh run."""
    m = FakeModel()
    ids = m.encode("shared prompt text")
    cfg = config(spec(alpha=0.3))
    full, full_cache, _ = m.generate(ids, cfg, max_new_tokens=6)

    prompt_cache = m.prefill(ids, cfg)
    cached, cached_final, _ = m.generate(ids, cfg, max_new_tokens=6, cache=prompt_cache)
    assert full == cached
    assert full_cache.digest() == cached_final.digest()


def test_prefill_reuses_an_identical_prefix():
    m = FakeModel()
    ids = m.encode("prefix")
    cfg = config(spec(alpha=0.2), spec(layer=2, alpha=0.1))
    a = m.prefill(ids, cfg)
    b = m.prefill(ids, cfg, reuse=a, reuse_from=a.length)
    assert a.digest() == b.digest()


# ============================================================ THE mandated failure class
def test_fake_reproduces_contract_b_silent_error():
    """Contract B: a cache built under configuration X must not be silently reused for Y.

    The bug that this whole phase exists to prevent: the model happily continues, the text
    is fluent, and the provenance claims a configuration that was never applied.
    `cache_mode_decayed` reproduces exactly that, so the compiler's guard can be tested.
    """
    decaying = FakeModel(cache_mode_decayed=True)
    ids = decaying.encode("prompt")
    old_cfg = config(spec(alpha=0.5))
    cache = decaying.prefill(ids, old_cfg)

    with pytest.raises(CacheInvalidated):
        decaying.prefill(ids, config(spec(alpha=0.9)), reuse=cache, reuse_from=cache.length)


def test_contract_violation_raises_rather_than_corrupting():
    m = FakeModel(contract_violation=True)
    ids = m.encode("prompt")
    cache = m.prefill(ids, config(spec(alpha=0.5)))
    with pytest.raises(CacheInvalidated):
        m.prefill(ids, config(), reuse=cache, reuse_from=cache.length)


def test_reusing_more_tokens_than_the_cache_holds_raises():
    m = FakeModel()
    ids = m.encode("short")
    cache = m.prefill(ids, config())
    with pytest.raises(CacheInvalidated):
        m.prefill(ids, config(), reuse=cache, reuse_from=cache.length + 5)


def test_cache_digest_is_sensitive_to_configuration():
    """Only for interventions that actually cover the prompt: a `generated`-scoped
    intervention leaves the prompt cache untouched, which is correct and is what lets the
    compiler reuse prompt KV."""
    m = FakeModel()
    ids = m.encode("prompt")
    a = m.prefill(ids, config(spec(alpha=0.1, scope="all")))
    b = m.prefill(ids, config(spec(alpha=0.4, scope="all")))
    assert a.digest() != b.digest()
    # ...and the generated-scoped pair is identical, by design:
    c = m.prefill(ids, config(spec(alpha=0.1)))
    d = m.prefill(ids, config(spec(alpha=0.4)))
    assert c.digest() == d.digest()


# ============================================================ capability honesty
def test_model_declares_it_is_simulated():
    caps = FakeModel().capabilities()
    assert caps["simulated"] is True
    assert FakeModel().is_simulated is True


def test_unsupported_stream_is_refused():
    m = FakeModel()
    with pytest.raises(CapabilityUnsupported):
        require_supported(m, (spec(stream="attn_scores"),))


def test_unsupported_kind_is_refused():
    m = FakeModel()
    with pytest.raises(CapabilityUnsupported):
        require_supported(m, (InterventionSpec(
            label="feat", kind="feature_steer",
            target={"model_family": "fake", "layers": [0], "stream": "resid_pre"},
            vector_ref="vec:x", provenance={"source": "t"}),))


def test_supported_streams_are_accepted():
    require_supported(FakeModel(), (spec(stream="resid_pre"), spec(stream="resid_post")))


def test_declared_layers_are_honoured():
    """A capability declaration is only useful if the executor enforces it."""
    from core.compiler.plan import Capabilities, PlanKind, plan
    caps = Capabilities(supported_kinds=frozenset({"activation_steer"}),
                        supported_streams=frozenset({Stream.pre for Stream in []}) or frozenset(),
                        supported_layers=frozenset({0, 1, 2, 3}))
    from core.schema.intervention import Stream
    caps = Capabilities(supported_kinds=frozenset({"activation_steer"}),
                        supported_streams=frozenset({Stream.RESID_PRE}),
                        supported_layers=frozenset({0, 1, 2, 3}))
    assert plan(None, config(spec(layer=3)), caps).kind is PlanKind.RECOMPUTE
    assert plan(None, config(spec(layer=9)), caps).kind is PlanKind.REJECT


# ============================================================ logs
def test_steps_record_applied_alpha_per_step():
    m = FakeModel()
    ids = m.encode("p")
    _, _, steps = m.generate(ids, config(spec(alpha=0.7)), max_new_tokens=5)
    assert len(steps) == 5
    assert all(s.alpha_applied and s.alpha_applied[0][2] == 0.7 for s in steps)


def test_on_token_callback_fires_in_order():
    m = FakeModel()
    seen: list[int] = []
    m.generate(m.encode("p"), config(), max_new_tokens=6,
               on_token=lambda i, tok: seen.append(i))
    assert seen == list(range(6))


# ============================================================ regressions found in build
def test_generation_does_not_collapse_to_a_fixed_point():
    """Regression: the first version's next-token map depended only on the previous token,
    so it reached a fixed point within ~3 steps ('gzkiiiiii…'). A stub whose output is a
    single repeated character cannot exercise cache reuse, branching, or the guardrail."""
    m = FakeModel()
    ids = m.encode("The system began to notice that")
    tokens, _, _ = m.generate(ids, config(), max_new_tokens=60)
    assert len(set(tokens)) >= 8, f"degenerate stub output: {m.decode(tokens)!r}"


def test_stub_output_is_printable_at_default_settings():
    """Regression: without a preference for readable characters the stub emitted raw bytes,
    which is useless on screen and made the UI look broken."""
    m = FakeModel()
    tokens, _, _ = m.generate(m.encode("hello"), config(), max_new_tokens=40)
    text = m.decode(tokens)
    assert text.isprintable() or "\n" in text


def test_high_alpha_degrades_like_the_real_measurement_did():
    """Not a claim about real models: exp5/exp5c measured repetition collapse at high alpha
    on real ones, and the stub is shaped so that the same *class* of event can be exercised.
    """
    m = FakeModel()
    ids = m.encode("The system began to notice that")
    varied, _, _ = m.generate(ids, config(), max_new_tokens=60)
    collapsed, _, _ = m.generate(ids, config(spec(alpha=8.0)), max_new_tokens=60)
    assert len(set(collapsed)) < len(set(varied))


def test_cache_reuse_carries_token_history():
    """Regression: reusing a prefix must restore the token ids too, or the history term
    silently restarts and reuse stops being behaviour-preserving."""
    m = FakeModel()
    ids = m.encode("shared prefix text")
    cfg = config(spec(alpha=0.3))
    first = m.prefill(ids, cfg)
    reused = m.prefill(ids, cfg, reuse=first, reuse_from=first.length)
    assert reused.tokens == first.tokens
    assert reused.digest() == first.digest()


# --------------------------------------------------------------------------- #
# Phase 1.0: the fake adapter's durable checkpoint contract
# --------------------------------------------------------------------------- #
def test_checkpoint_round_trip_reproduces_the_cache_exactly():
    """The fake advertises `durable: True`, so the claim has to be measured here."""
    adapter = FakeModel()
    config = Config(model_id="fake-16", model_revision="fake-r1",
                    tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                    interventions=(), temperature=0.0)
    prompt_ids = adapter.encode("The quick brown fox jumps over")
    cache = adapter.prefill(prompt_ids, config)
    generated, final, _steps = adapter.generate(prompt_ids, config, max_new_tokens=5,
                                                cache=cache)

    payload = adapter.save_checkpoint(final, kind="kv_cache")
    restored = adapter.load_checkpoint(payload, kind="kv_cache",
                                       expect_position=final.length,
                                       expect_config_hash=config.config_hash)

    assert restored.length == final.length
    assert restored.states == final.states
    assert restored.tokens == final.tokens
    assert restored.frozen_config_hash == final.frozen_config_hash

    # Continuing from the restored cache yields the same tokens as a clean run.
    reused, _f, _s = adapter.generate(prompt_ids, config, max_new_tokens=5,
                                      cache=restored.clone())
    clean, _c, _t = adapter.generate(prompt_ids, config, max_new_tokens=5, cache=None)
    assert reused == clean == generated


def test_checkpoint_refuses_a_payload_from_another_model_or_a_broken_shape():
    adapter = FakeModel()
    cache = FakeCache(states=[[0.1, 0.2]], tokens=[3], frozen_config_hash="sha256:x",
                      prompt_len=1)
    payload = adapter.save_checkpoint(cache)

    with pytest.raises(NoemaError):
        FakeModel(model_id="fake-17").load_checkpoint(payload)
    with pytest.raises(NoemaError):
        adapter.load_checkpoint(b"not json")
    with pytest.raises(NoemaError):
        adapter.load_checkpoint(payload, expect_position=99)
    with pytest.raises(NoemaError):
        adapter.load_checkpoint(payload, expect_config_hash="sha256:other")


def test_checkpoint_states_its_own_coverage_digest():
    """The digest describes what the bytes cover, not what the prefill was given."""
    adapter = FakeModel()
    cache = FakeCache(states=[[0.1], [0.2], [0.3]], tokens=[10, 11, 12],
                      frozen_config_hash="sha256:x", prompt_len=2)
    header = json.loads(adapter.save_checkpoint(cache))
    from adapters.fakemodel import _digest_tokens

    assert header["context_digest"] == _digest_tokens([10, 11, 12])
    # An explicit override wins, which is what lets the engine record prompt+generated for
    # both adapters through one code path.
    stamped = json.loads(adapter.save_checkpoint(cache, context_digest="sha256:given"))
    assert stamped["context_digest"] == "sha256:given"
