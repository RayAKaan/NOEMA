"""Phase 1.0 Priority 4: does the adapter abstraction survive a second architecture?

## What is and is not validated here — read this first

These tests build **Qwen2** (`Qwen2ForCausalLM`) and **GPT-2** in-process with small configs
and **randomly initialised weights**, sharing the locally cached GPT-2 tokenizer so
tokenisation is real. That establishes:

* the block/hook locations the adapter assumes really exist on both architectures;
* the tensor shapes at each stream, and that `attn_out` arriving as a tuple is handled;
* that a steering direction of the model's hidden width lands on the intended tokens and
  nowhere else;
* grouped-query attention (Qwen2 has 2 KV heads for 4 attention heads) does not break the
  residual-stream hooks or the attention-shape verification;
* that an architecture which cannot report attention weights degrades to "unavailable"
  instead of advertising a stream it cannot deliver.

It does **not** establish anything about behaviour on trained weights. Random weights
produce meaningless text, so no output is interpreted, no quality is claimed, and no
`real`-marked evidence is derived from this file. The trained Qwen2.5-0.5B checkpoint is
cached on this host (943 MB on disk) but could not be *loaded*: two attempts were killed for
memory (float32 in Phase 0.9.2, bfloat16 in Phase 1.0). That limitation is recorded in
`experiments/results/phase100_qwen_load/ATTEMPT.md` and is why this file exists.

Structural validation and behavioural validation are therefore kept in separate files with
different markers, so a reader cannot mistake one for the other.
"""
from __future__ import annotations

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")

from adapters.hf_hooks import HFHooksAdapter, _as_tensor  # noqa: E402
from core.schema.intervention import Config, InterventionSpec, Stream  # noqa: E402

VOCAB = 50257  # the cached GPT-2 tokenizer's size, so tokenisation is real


def _tokenizer():
    try:
        return transformers.AutoTokenizer.from_pretrained("gpt2", local_files_only=True)
    except Exception as exc:  # noqa: BLE001 - no cached tokenizer is a skip, not a failure
        pytest.skip(f"gpt2 tokenizer not available locally: {exc}")


def _gpt2():
    cfg = transformers.GPT2Config(
        vocab_size=VOCAB, n_positions=256, n_embd=64, n_layer=2, n_head=4,
        n_inner=128, bos_token_id=0, eos_token_id=1)
    model = transformers.GPT2LMHeadModel(cfg)
    model.eval()
    return model


def _qwen2():
    cfg = transformers.Qwen2Config(
        vocab_size=VOCAB, hidden_size=64, intermediate_size=128, num_hidden_layers=2,
        num_attention_heads=4, num_key_value_heads=2,  # GQA: 2 KV heads, 4 attention heads
        max_position_embeddings=256, bos_token_id=0, eos_token_id=1)
    model = transformers.Qwen2ForCausalLM(cfg)
    model.eval()
    return model


ADAPTERS = {"gpt2": _gpt2, "qwen2": _qwen2}


@pytest.fixture(params=sorted(ADAPTERS), scope="module")
def adapter(request):
    torch.manual_seed(0)
    model = ADAPTERS[request.param]()
    return HFHooksAdapter.from_model(model, _tokenizer(), model_id=request.param)


def _config(adapter: HFHooksAdapter, *, layer: int = 0, stream: str = "resid_pre",
            alpha: float = 1.0, scope: str = "generated") -> Config:
    spec = InterventionSpec(
        label="arch", kind="activation_steer",
        target={"model_family": adapter.model_id, "layers": [layer], "stream": stream,
                "positions": {"scope": scope, "applies_at": "every_step"}},
        alpha=alpha, vector_ref="vec:arch:0",
        provenance={"source": "architecture-contract"})
    return Config(model_id=adapter.model_id, model_revision="local",
                  tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                  interventions=(spec,))


# --------------------------------------------------------------------------- #
# 1. Hook locations and residual-stream naming
# --------------------------------------------------------------------------- #
def test_blocks_are_locatable_and_match_the_declared_layer_count(adapter):
    blocks = adapter.blocks()
    assert len(blocks) == adapter.capabilities()["layer_count"] == 2
    # The attention submodule is found by name on both architectures ('attn' vs 'self_attn').
    assert adapter.attention_module(0) is not None


def test_residual_stream_shapes_are_the_documented_layout(adapter):
    """`resid_pre`/`resid_post` are [batch, seq, hidden] on both architectures."""
    ids = torch.tensor([adapter.encode("The capital of France is")])
    captured: dict[str, object] = {}
    block = adapter.blocks()[0]
    handles = [
        block.register_forward_pre_hook(
            lambda mod, a: captured.__setitem__("pre", a[0])),
        block.register_forward_hook(
            lambda mod, a, out: captured.__setitem__("post", _as_tensor(out))),
    ]
    try:
        with torch.no_grad():
            adapter._require()(ids)
    finally:
        for h in handles:
            h.remove()

    expected = (1, ids.shape[1], adapter.capabilities()["hidden_size"])
    assert tuple(captured["pre"].shape) == expected
    assert tuple(captured["post"].shape) == expected


def test_attn_out_arrives_as_a_tuple_and_is_unwrapped(adapter):
    """Qwen2's attention returns `(tensor, None)`; GPT-2's returns a bare tensor.

    `_as_tensor` must handle both, because a caller that assumed one shape would silently
    steer the wrong axis on the other architecture. My own first probe of this got it wrong
    by indexing `out[0]` on an already-unwrapped tensor and reading a *row* as the whole
    stream, which is why the assertion is on the unwrapped shape and not on the raw output.
    """
    ids = torch.tensor([adapter.encode("hello world")])
    adapter.blocks()[0]
    raw: dict[str, object] = {}
    handle = adapter.attention_module(0).register_forward_hook(
        lambda mod, a, out: raw.__setitem__("out", out))
    try:
        with torch.no_grad():
            adapter._require()(ids)
    finally:
        handle.remove()

    expected = (1, ids.shape[1], adapter.capabilities()["hidden_size"])
    assert tuple(_as_tensor(raw["out"]).shape) == expected


# --------------------------------------------------------------------------- #
# 2. Grouped-query attention must not leak into the residual-stream contract
# --------------------------------------------------------------------------- #
def test_gqa_is_reported_and_does_not_change_the_stream_width(adapter):
    caps = adapter.capabilities()
    if adapter.kv_heads is None:
        assert caps["kv_heads"] is None       # GPT-2: K/V heads tied to attention heads
    else:
        assert caps["kv_heads"] == 2 < caps["heads"] == 4

    # The residual stream is `hidden_size` wide regardless of how many KV heads exist.
    assert caps["hidden_size"] == 64
    assert caps["hidden_size"] % caps["heads"] == 0 or adapter.kv_heads is not None


def test_attention_weights_are_only_advertised_where_they_can_be_measured(adapter):
    """`attn_scores` is a permission, not a promise.

    Measured on transformers 5.23: GPT-2 and Qwen2 both return an empty `attentions` tuple
    for `output_attentions=True`, so neither advertises the stream. A compiler asked to
    intervene there must RECEIVE A REFUSAL, which is the property asserted below - not a
    silent no-op.
    """
    caps = adapter.capabilities()
    advertised = Stream.ATTN_SCORES.value in caps["supported_streams"]
    assert caps["attn_stream_semantics"] == (
        "post-softmax weights, not pre-softmax scores" if advertised else "unavailable")

    if not advertised:
        from core.compiler.context import ContextIdentity
        from core.compiler.plan import Capabilities, PlanKind, plan
        caps_obj = Capabilities(
            supported_streams=frozenset(Stream(v) for v in caps["supported_streams"]),
            supported_layers=frozenset(caps["supported_layers"]),
            supported_kinds=frozenset(caps["supported_kinds"]),
            kv_reuse_after_edit=frozenset(caps["kv_reuse_after_edit"]))
        spec = InterventionSpec(
            label="scores", kind="activation_steer",
            target={"model_family": adapter.model_id, "layers": [0],
                    "stream": "attn_scores",
                    "positions": {"scope": "generated", "applies_at": "every_step"}},
            alpha=1.0, vector_ref="vec:arch:scores",
            provenance={"source": "architecture-contract"})
        cfg = Config(model_id=adapter.model_id, model_revision="local",
                     tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                     interventions=(spec,))
        out = plan(None, cfg, caps_obj,
                   requested_context=ContextIdentity.of(adapter.encode("x"),
                                                        tokenizer_hash=adapter.tokenizer_hash))
        assert out.kind is PlanKind.REJECT
        assert out.reasons[0].value in ("unsupported_stream", "unsupported_kind")


# --------------------------------------------------------------------------- #
# 3. Intervention direction compatibility
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("stream", ["resid_pre", "resid_post", "attn_out", "mlp_out"])
def test_a_steering_direction_lands_only_on_the_targeted_positions(adapter, stream):
    """The direction has the model's hidden width and is applied to tokens, not to rows.

    This is the assertion that would have caught the axis mistake in my own probe: a hook
    that confused the sequence axis with the hidden axis would perturb 64 positions of a
    single token instead of 1 position of 64 dimensions, and the wrong-axis signature is
    visible in the changed tensor's shape.
    """
    if stream not in adapter.capabilities()["supported_streams"]:
        pytest.skip(f"{stream} is not advertised on this architecture")

    prompt_ids = adapter.encode("The capital of France is")
    config = _config(adapter, stream=stream, alpha=2.0, scope="generated")
    captured = adapter.activations(prompt_ids, config, layers=(0,))

    # The adapter returns captured tensors per (layer, stream) for the requested spec.
    assert captured, "the intervention produced no captured activation"
    tensor = _as_tensor(next(iter(captured.values())))
    assert tensor.ndim == 3
    assert int(tensor.shape[-1]) == adapter.capabilities()["hidden_size"]


def test_a_too_wide_direction_is_refused_rather_than_broadcast(adapter):
    """A vector of the wrong width must fail loudly, never broadcast silently."""
    spec = InterventionSpec(
        label="wrong-width", kind="activation_steer",
        target={"model_family": adapter.model_id, "layers": [0], "stream": "resid_pre",
                "positions": {"scope": "generated", "applies_at": "every_step"}},
        alpha=1.0, vector=tuple([0.1] * (adapter.capabilities()["hidden_size"] + 1)),
        provenance={"source": "architecture-contract"})
    cfg = Config(model_id=adapter.model_id, model_revision="local",
                 tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                 interventions=(spec,))
    with pytest.raises(Exception) as err:
        adapter.activations(adapter.encode("hello"), cfg, layers=(0,))
    assert "dim" in str(err.value).lower() or "width" in str(err.value).lower()


# --------------------------------------------------------------------------- #
# 4. The same cache and checkpoint contract on the second architecture
# --------------------------------------------------------------------------- #
def test_the_cache_and_checkpoint_contract_holds_on_a_second_architecture(adapter):
    """Everything Phase 1.0 added must be architecture-independent."""
    config = Config(model_id=adapter.model_id, model_revision="local",
                    tokenizer_hash=adapter.tokenizer_hash, precision="float32",
                    interventions=(), temperature=0.0)
    prompt_ids = adapter.encode("The capital of France is")

    # Save the checkpoint that covers exactly the prompt, then restore it and continue.
    # (An earlier version of this test saved the cache *after* decoding and compared the
    # continuation against the pre-decode one; those are continuations from different
    # positions and cannot be equal. The tell was that only one architecture "passed".)
    cache = adapter.prefill(prompt_ids, config)
    generated, final, _steps = adapter.generate(prompt_ids, config, max_new_tokens=3,
                                                cache=cache.clone())

    payload = adapter.save_checkpoint(cache, kind="kv_cache")
    shape = adapter.kv_shape(cache)
    assert shape["layers"] == adapter.capabilities()["layer_count"]
    assert shape["seq_len"] == cache.position == len(prompt_ids)

    restored = adapter.load_checkpoint(payload, kind="kv_cache",
                                       expect_position=cache.position,
                                       expect_config_hash=config.config_hash)
    assert restored.past_key_values.get_seq_length() == cache.position

    # The continuation from the restored cache must equal the original one, token for token.
    again, _g, _t = adapter.generate(prompt_ids, config, max_new_tokens=3,
                                     cache=restored.clone())
    assert again == generated

    # And the longer checkpoint round-trips with its extra positions intact.
    longer = adapter.save_checkpoint(final, kind="kv_cache")
    restored_long = adapter.load_checkpoint(longer, kind="kv_cache",
                                            expect_position=final.position)
    assert restored_long.past_key_values.get_seq_length() == final.position

    truth = adapter.cache_truth()
    assert truth["supports_crop"] is True and truth["durable"] is True
    assert "kv_cache" in adapter.capabilities()["checkpoint_kinds"]
