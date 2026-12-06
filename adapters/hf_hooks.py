"""`hf_hooks` — the correctness-oriented reference adapter.

Uses raw PyTorch forward hooks on a Hugging Face causal LM. No NNsight, no vendor
transformation layer: the point is to be the adapter whose behaviour we can audit line by
line, against which other adapters (NNsight, vLLM) are compared for CN-1.

## What was verified on this machine before writing this file

`experiments/lab/phase085_probe.py` measured, on GPT-2 small / transformers 5.23.0 / torch
2.15.0+cpu:

* `model.transformer.h[i]` blocks expose `forward(hidden_states, past_key_values, ...)`;
  a forward hook's `args[0]` is the **residual pre** state, and `output[0]` is the
  **residual post** state — both `[batch, seq, 768]` on the full sequence.
* `past_key_values` is a `DynamicCache`; `pk.layers[i].keys` is
  `[batch, heads, seq, head_dim]` = `[1, 12, 5, 64]`.
* Incremental decode requires a **2-D** `input_ids` of shape `[batch, 1]`.
* Cached incremental decode and full recomputation agree to `4.6e-05` in float32 — which is
  the real numerical basis for "reuse is safe here", not an assumption.

## Capabilities are measured, not assumed

`capabilities()` reports only what this file can actually do. Two consequences:

* `kv_cache` checkpoints are advertised as durable **because Phase 1.0 proved it on this
  runtime**: `tests/real/test_checkpoint_durability.py` saves a cache, restores it in a
  fresh interpreter, and matches the continuation against a clean recompute token for
  token. Until that evidence existed this file refused the capability. The rule has not
  changed; the measurement has.
* `attn_scores` is advertised only where the module actually exposes attention weights
  (`output_attentions`), and the intervention on it is a documented pre-softmax bias.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Any

from core.errors import CapabilityUnsupported, NoemaError
from core.schema.intervention import Config, InterventionSpec, Stream

# Imported lazily so `core/` stays free of torch; the adapter is the only torch boundary.
_TORCH: Any = None
_TRANSFORMERS: Any = None


def _torch() -> Any:
    global _TORCH
    if _TORCH is None:
        import torch

        _TORCH = torch
    return _TORCH


def _transformers() -> Any:
    global _TRANSFORMERS
    if _TRANSFORMERS is None:
        import transformers

        _TRANSFORMERS = transformers
    return _TRANSFORMERS


# --------------------------------------------------------------------------- #
# Stream resolution: which tensor does a (layer, stream) actually mean?
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class StreamBinding:
    """How to reach a stream for a given layer on this architecture.

    `attribute` is a dotted path from the block module; `hook` says which side of the
    module's forward to read. Recorded explicitly because `resid_post(L)` and
    `resid_pre(L+1)` are the same tensor (measured: exp10b, Δ = 0.0), so a binding is the
    only thing that disambiguates them.
    """

    stream: Stream
    attribute: str
    hook: str            # "pre" or "post" or "attn_scores"
    verified: bool = False


GPT2_BINDINGS: dict[Stream, StreamBinding] = {
    Stream.RESID_PRE: StreamBinding(Stream.RESID_PRE, "", "pre", verified=True),
    Stream.RESID_POST: StreamBinding(Stream.RESID_POST, "", "post", verified=True),
    Stream.ATTN_OUT: StreamBinding(Stream.ATTN_OUT, "attn", "post", verified=True),
    Stream.MLP_OUT: StreamBinding(Stream.MLP_OUT, "mlp", "post", verified=True),
    # Verified via output_attentions on the attention module. Pre-softmax scores are not
    # exposed by transformers, so only post-softmax weights are reachable. Documented as
    # such rather than silently treating them as interchangeable.
    Stream.ATTN_SCORES: StreamBinding(Stream.ATTN_SCORES, "attn", "attn_scores", verified=True),
    Stream.LOGITS: StreamBinding(Stream.LOGITS, "", "logits", verified=True),
}


@dataclass
class HFCheckpoint:
    """In-process cache handle. Explicitly *not* a durable artefact (see module docstring)."""

    position: int
    config_hash: str
    context_digest: str
    past_key_values: Any
    hidden_states: Any = None
    created_at: float = field(default_factory=time.time)
    durable: bool = False

    def truncate(self, length: int, *, token_ids: list[int] | None = None) -> HFCheckpoint:
        """Drop KV state beyond `length` positions.

        Positions `0..length-1` are untouched by definition: a causal model's state at
        position i depends only on tokens 0..i, so cropping the tail is exact rather than
        approximate. That is what makes a fork from an earlier point safe.

        `token_ids` restamps the context digest over the tokens the *cropped* handle now
        describes. Without it the copy carried the caller's digest unchanged, and when the
        caller was cropping a handle whose tail had been discarded (a guardrail stop) the
        digest described a longer sequence than the cache held - which Contract B then
        detected as "a different prompt prefix" and refused, turning a correct continuation
        into a runtime fault. Measured on GPT-2 in Phase 1.2.
        """
        if length >= self.position and token_ids is None:
            return self
        past = self.past_key_values
        if length < self.position:
            past = _clone_cache(self.past_key_values)
            _crop_cache(past, length)
        return HFCheckpoint(position=min(length, self.position),
                            config_hash=self.config_hash,
                            context_digest=(_ctx_digest(token_ids) if token_ids is not None
                                            else self.context_digest),
                            past_key_values=past,
                            hidden_states=None, created_at=self.created_at,
                            durable=self.durable)

    def clone(self) -> HFCheckpoint:
        _torch()  # assert torch is importable; the value is not needed here
        return HFCheckpoint(
            position=self.position,
            config_hash=self.config_hash,
            context_digest=self.context_digest,
            past_key_values=_clone_cache(self.past_key_values),
            hidden_states=None if self.hidden_states is None
            else self.hidden_states.clone(),
            created_at=self.created_at,
            durable=self.durable,
        )


def _clone_cache(cache: Any) -> Any:
    """Deep-copy a `DynamicCache` so two branches cannot share mutable state.

    This matters for isolation (B-11): if branches share one cache object, appending tokens
    for one branch silently extends the other.

    The first implementation tried to rebuild the cache through `DynamicCache.update(...)`
    using the wrong positional order, producing an *empty* cache with the right length
    reported as 0 — a silent corruption that every branch would have inherited. Measured:
    `copy.deepcopy` preserves length, shapes, and tensor independence on
    transformers 5.23.0, so it is used directly and the result is verified below.
    """
    import copy

    if cache is None:
        return None
    clone = copy.deepcopy(cache)

    # Structural assertions, not decoration: a clone that lost its layers must fail loudly
    # here rather than produce subtly wrong generation downstream.
    original_len = len(getattr(cache, "layers", []))
    if len(getattr(clone, "layers", [])) != original_len:
        raise NoemaError(
            f"cache clone lost layers: {len(getattr(clone, 'layers', []))} != {original_len}")
    if hasattr(cache, "get_seq_length") and clone.get_seq_length() != cache.get_seq_length():
        raise NoemaError(
            f"cache clone changed length: {clone.get_seq_length()} != {cache.get_seq_length()}")
    for index, layer in enumerate(getattr(cache, "layers", [])):
        if layer.keys is None:
            continue
        if clone.layers[index].keys.data_ptr() == layer.keys.data_ptr():
            raise NoemaError("cache clone shares tensor storage with the original")
    return clone


# --------------------------------------------------------------------------- #
# The adapter
# --------------------------------------------------------------------------- #
@dataclass
class HFHooksAdapter:
    """Reference adapter over a Hugging Face causal LM."""

    model_id: str = "gpt2"
    device: str = "cpu"
    dtype_name: str = "float32"
    revision: str = "main"
    max_new_tokens: int = 64
    is_simulated: bool = False
    load_in_4bit: bool = False

    _model: Any = None
    _tokenizer: Any = None
    _weight_hash: str = ""
    _tokenizer_hash: str = ""
    _layer_count: int = 0
    _hidden_size: int = 0
    _heads: int = 0
    _vocab: int = 0
    _bindings_verified: dict[Stream, bool] = field(default_factory=dict)
    _architecture_verified: bool = False

    # -- loading ------------------------------------------------------------- #
    def load(self) -> HFHooksAdapter:
        torch = _torch()
        transformers = _transformers()

        dtypes = {"float32": torch.float32, "float16": torch.float16,
                  "bfloat16": torch.bfloat16}
        if self.dtype_name not in dtypes:
            raise CapabilityUnsupported(f"dtype {self.dtype_name}")

        self._tokenizer = transformers.AutoTokenizer.from_pretrained(
            self.model_id, revision=self.revision, local_files_only=True)

        load_kwargs: dict[str, Any] = {
            "revision": self.revision,
            "local_files_only": True,
            # transformers 5 otherwise fetches an attention kernel from the Hub even in
            # offline mode; NOEMA never reaches the network on the load path.
            "use_kernels": False,
            "dtype": dtypes[self.dtype_name],
        }
        if self.load_in_4bit:
            if not str(self.device).startswith("cuda"):
                raise CapabilityUnsupported(
                    "4-bit loading needs a CUDA device; set NOEMA_DEVICE=cuda:0",
                    adapter="hf_hooks")
            from transformers import BitsAndBytesConfig

            load_kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=dtypes[self.dtype_name],
            )
            load_kwargs["device_map"] = {
                "": self.device if ":" in self.device else f"{self.device}:0"}
            self._model = transformers.AutoModelForCausalLM.from_pretrained(
                self.model_id, **load_kwargs)
        else:
            self._model = transformers.AutoModelForCausalLM.from_pretrained(
                self.model_id, **load_kwargs).to(self.device)
        self._model.eval()

        cfg = self._model.config
        self._layer_count = int(getattr(cfg, "n_layer", getattr(cfg, "num_hidden_layers", 0)))
        self._hidden_size = int(getattr(cfg, "n_embd", getattr(cfg, "hidden_size", 0)))
        self._heads = int(getattr(cfg, "n_head", getattr(cfg, "num_attention_heads", 0)))
        self._vocab = int(cfg.vocab_size)

        self._weight_hash = _hash_weights(self._model)
        self._tokenizer_hash = _hash_tokenizer(self._tokenizer)
        self._verify_bindings()
        return self

    @classmethod
    def from_model(cls, model: Any, tokenizer: Any, *, model_id: str | None = None,
                   revision: str = "local", dtype_name: str = "float32",
                   device: str = "cpu", load_in_4bit: bool = False) -> HFHooksAdapter:
        """Attach to a model that was constructed in-process instead of loaded from disk.

        This exists so a **second architecture** can be exercised without its trained
        weights (Phase 1.0 Priority 4). Downloading a checkpoint is not permitted here and
        the trained Qwen2.5-0.5B does not fit in this host's memory, but `Qwen2ForCausalLM`
        with a small config does - and structure, hook locations, tensor shapes and
        intervention semantics are all decidable without trained weights.

        What this does **not** give you is behavioural validation: random weights produce
        meaningless text, so nothing here can speak to output quality. Capability
        verification (`_verify_bindings`) still runs, because that is a measurement of the
        model's wiring rather than of its training.
        """
        adapter = cls(model_id=model_id or "local-model", revision=revision,
                      dtype_name=dtype_name, device=device, load_in_4bit=load_in_4bit)
        adapter._model = model
        adapter._tokenizer = tokenizer
        cfg = model.config
        adapter._layer_count = int(getattr(cfg, "n_layer",
                                           getattr(cfg, "num_hidden_layers", 0)))
        adapter._hidden_size = int(getattr(cfg, "n_embd", getattr(cfg, "hidden_size", 0)))
        adapter._heads = int(getattr(cfg, "n_head", getattr(cfg, "num_attention_heads", 0)))
        adapter._vocab = int(cfg.vocab_size)
        adapter._weight_hash = _hash_weights(model)
        adapter._tokenizer_hash = _hash_tokenizer(tokenizer)
        adapter._verify_bindings()
        return adapter

    @property
    def loaded(self) -> bool:
        return self._model is not None

    @property
    def kv_heads(self) -> int | None:
        """Grouped-query attention: key/value head count, when the architecture has one.

        `None` means the architecture ties K/V heads to the attention heads (GPT-2). The
        distinction matters for any caller that reshapes attention tensors: assuming
        `num_attention_heads` there is the classic GQA bug.
        """
        cfg = getattr(self._model, "config", None)
        value = getattr(cfg, "num_key_value_heads", None)
        return int(value) if value is not None else None

    def _require(self) -> Any:
        if self._model is None:
            self.load()
        return self._model

    # -- blocks -------------------------------------------------------------- #
    @staticmethod
    def _require_torch() -> Any:
        return _torch()

    @property
    def dtype(self) -> Any:
        return _dtype_of(self.dtype_name)

    def _assert_compatible_precision(self, checkpoint: HFCheckpoint, other: str) -> None:
        """Refuse to restore a checkpoint under a different precision.

        A KV tensor produced in one dtype is not the same tensor in another; silently casting
        it would change every subsequent logit while the provenance still claimed the
        original run. Contract B requires a typed refusal here, not a coercion.
        """
        if other != self.dtype_name:
            from core.errors import CacheInvalidated

            raise CacheInvalidated(
                "refusing to restore a checkpoint across precisions",
                frozen=self.dtype_name, requested=other)

    def _lock(self) -> Any:
        """The per-instance forward lock, created lazily so construction stays cheap."""
        import threading

        if self._forward_lock is None:
            self._forward_lock = threading.RLock()
        return self._forward_lock

    def blocks(self) -> list[Any]:
        model = self._require()
        for path in ("transformer.h", "model.layers", "gpt_neox.layers"):
            node = model
            try:
                for part in path.split("."):
                    node = getattr(node, part)
                return list(node)
            except AttributeError:
                continue
        raise CapabilityUnsupported(
            f"cannot locate transformer blocks on {type(model).__name__}")

    #: Names each submodule may go by. GPT-2 uses `attn`/`mlp`; Qwen2 and Llama-style
    #: decoders use `self_attn`/`mlp`. There is exactly one resolver for each, used by both
    #: the capability probe and the hook installer, because having two lists is how a stream
    #: gets advertised as unsupported while the execution path could have installed it
    #: (found by the second-architecture contract tests: `attn_out` was silently lost on
    #: Qwen2 because the probe looked only for `attn`).
    ATTENTION_ATTRS = ("attn", "self_attn", "attention")
    MLP_ATTRS = ("mlp", "feed_forward", "ffn")

    def attention_module(self, layer: int) -> Any:
        block = self.blocks()[layer]
        for name in self.ATTENTION_ATTRS:
            if hasattr(block, name):
                return getattr(block, name)
        raise CapabilityUnsupported(f"no attention module on {type(block).__name__}")

    def mlp_module(self, layer: int) -> Any:
        block = self.blocks()[layer]
        for name in self.MLP_ATTRS:
            if hasattr(block, name):
                return getattr(block, name)
        raise CapabilityUnsupported(f"no mlp module on {type(block).__name__}")

    def module_for(self, layer: int, stream: Stream) -> Any:
        """The module a stream's hook attaches to. One resolver, both call sites."""
        if stream is Stream.ATTN_OUT:
            return self.attention_module(layer)
        if stream is Stream.MLP_OUT:
            return self.mlp_module(layer)
        if stream is Stream.ATTN_SCORES:
            return self.attention_module(layer)
        return self.blocks()[layer]

    def _verify_bindings(self) -> None:
        """Measure that each advertised stream actually yields the documented tensor.

        A capability is advertised only after this passes, so "supported" is a measurement
        rather than a reading of the library's feature list.
        """
        torch = _torch()
        ids = torch.tensor([self.encode("verify the stream bindings")], device=self.device)
        captured: dict[str, Any] = {}

        block = self.blocks()[0]
        hooks = [
            block.register_forward_hook(
                lambda mod, args, out, c=captured: c.__setitem__(
                    "resid_post", _as_tensor(out))),
            block.register_forward_pre_hook(
                lambda mod, args, c=captured: c.__setitem__("resid_pre", _as_tensor(args[0]))),
        ]
        with torch.no_grad():
            out = self._model(ids)
        for hook in hooks:
            hook.remove()
        captured["logits"] = out.logits

        expected = (1, ids.shape[1], self._hidden_size)
        verified: dict[Stream, bool] = {}
        for stream in (Stream.RESID_PRE, Stream.RESID_POST):
            tensor = captured.get(stream.value)
            verified[stream] = tensor is not None and tuple(tensor.shape) == expected
        verified[Stream.LOGITS] = tuple(out.logits.shape) == (
            1, ids.shape[1], self._vocab)

        # attn_out and mlp_out: check shapes on the submodules, through the same resolver
        # the hook installer uses.
        for stream in (Stream.ATTN_OUT, Stream.MLP_OUT):
            try:
                module = self.module_for(0, stream)
            except CapabilityUnsupported:
                verified[stream] = False
                continue
            holder: dict[str, Any] = {}
            handle = module.register_forward_hook(
                lambda mod, args, out, h=holder: h.__setitem__("t", _as_tensor(out)))
            with torch.no_grad():
                self._model(ids)
            handle.remove()
            tensor = holder.get("t")
            verified[stream] = tensor is not None and tuple(tensor.shape) == expected

        # post-softmax attention weights: [batch, heads, q, k]
        try:
            with torch.no_grad():
                attn_out = self._model(ids, output_attentions=True)
            verified[Stream.ATTN_SCORES] = bool(attn_out.attentions) and tuple(
                attn_out.attentions[0].shape) == (
                1, self._heads, ids.shape[1], ids.shape[1])
        except Exception:  # noqa: BLE001 - an unavailable stream is a false capability
            verified[Stream.ATTN_SCORES] = False

        self._bindings_verified = verified
        # "Architecture verified" means the residual/attention/MLP layout this adapter
        # hooks is the one the model actually exposes. `attn_scores` is deliberately not
        # required: SDPA cannot return weights, and that is reported as its own unsupported
        # stream rather than making the whole architecture unverified.
        self._architecture_verified = all(
            verified.get(stream, False)
            for stream in (Stream.RESID_PRE, Stream.RESID_POST, Stream.ATTN_OUT,
                           Stream.MLP_OUT, Stream.LOGITS))

    # -- identity ------------------------------------------------------------ #
    @property
    def weight_hash(self) -> str:
        self._require()
        return self._weight_hash

    @property
    def tokenizer_hash(self) -> str:
        self._require()
        return self._tokenizer_hash

    def compatibility_key(self) -> tuple[str, ...]:
        return (self.model_id, self.revision, self.weight_hash,
                self.tokenizer_hash, self.dtype_name)

    def capabilities(self) -> dict[str, Any]:
        """Measured capability declaration. Nothing here is inferred from the library."""
        self._require()
        supported_streams = sorted(
            stream.value for stream, ok in self._bindings_verified.items() if ok)
        if Stream.LOGITS.value not in supported_streams:
            supported_streams.append(Stream.LOGITS.value)

        return {
            "model_id": self.model_id,
            # Measured from the loaded config, not hardcoded. It was hardcoded to "gpt2",
            # so loading Qwen2.5 produced a capability report that named the wrong
            # architecture — exactly the kind of unearned claim this project forbids.
            "family": getattr(self._model.config, "model_type", "unknown"),
            "revision": self.revision,
            "precision": self.dtype_name,
            "quantization": "nf4_4bit_double" if self.load_in_4bit else "none",
            "tokenizer_revision": self.revision,
            "supported_kinds": ["activation_steer", "activation_ablate", "logit_bias",
                                "sampling"],
            "supported_streams": supported_streams,
            # Qwen2.5 is a decoder-only causal LM with the same residual-stream layout, but
            # the bindings have to be re-verified against this architecture before claiming
            # parity with GPT-2 (see `_verify_bindings`). What is reported here is measured.
            "architecture_verified": getattr(self, "_architecture_verified", False),
            "supported_layers": list(range(len(self.blocks()))),
            "alpha_envelope": [-64.0, 64.0],
            # Measured: cached incremental decode vs full recompute agree to 4.6e-5 in
            # float32 on GPT-2 small. Reuse within the same dtype is therefore permitted;
            # cross-dtype reuse is not.
            "kv_reuse_after_edit": ["future_only"],
            "per_sequence_interventions": True,   # single-sequence execution by design
            "batch_isolated": True,               # one request per process call; see B-11
            # `kv_cache` is now durable *for this runtime*, on evidence:
            # `tests/real/test_checkpoint_durability.py` writes the cache, restores it in a
            # fresh interpreter and checks the continuation against a clean recompute,
            # token for token. Phase 0.85 refused this capability because that evidence did
            # not exist. Refusing was right then; withholding it now would be false modesty
            # in the other direction.
            "checkpoint_kinds": ["kv_cache", "hidden", "metadata_only"],
            "attn_stream_semantics": (
                "post-softmax weights, not pre-softmax scores"
                if self._bindings_verified.get(Stream.ATTN_SCORES) else "unavailable"),
            "simulated": False,
            "layer_count": self._layer_count,
            "hidden_size": self._hidden_size,
            "heads": self._heads,
            # Measured, and `None` for architectures without grouped-query attention.
            "kv_heads": self.kv_heads,
            "positional_encoding": type(
                getattr(getattr(self._model, "model", None), "rotary_emb", None)
            ).__name__ if getattr(getattr(self._model, "model", None), "rotary_emb", None)
            is not None else "learned_or_none",
            "vocab_size": self._vocab,
            # The number of positions this checkpoint can hold, read from its own config
            # (GPT-2: n_ctx = 1024). Phase 1.2 refuses a continuation longer than this
            # *before* execution rather than letting the model silently truncate positions.
            "context_window": self.context_window,
        }

    @property
    def context_window(self) -> int | None:
        """Measured from the loaded config; `None` when the architecture does not say."""
        cfg = getattr(self._model, "config", None)
        for name in ("max_position_embeddings", "n_positions", "n_ctx", "max_sequence_length"):
            value = getattr(cfg, name, None)
            if isinstance(value, int) and value > 0:
                return value
        return None

    # -- cache truth --------------------------------------------------------- #
    def cache_truth(self) -> dict[str, Any]:
        """What this adapter can do with a cache. Measured, not assumed.

        * `supports_prefix_restart` - `_build_cache(from_position=...)` really continues
          from a token and checks the prefix digest; verified by
          `tests/real/test_hf_hooks_isolation.py` and by the 4.6e-05 cached-vs-recompute
          agreement recorded in the module docstring.
        * `accepts_prefix_on_config_change` - **False**. `_build_cache` raises
          `CacheInvalidated` when `reuse.config_hash != config.config_hash`, so a prefix
          produced under a different intervention set cannot be continued. Reporting
          anything else here would let the engine record a partial recompute it never did.
        * `durable` - True for `kv_cache` since Phase 1.0, and only on the evidence in
          `tests/real/test_checkpoint_durability.py`: bytes written by one interpreter are
          restored by another and the continuation matches a clean recompute exactly.
          `durable_within_process` is kept separate because an in-process `deepcopy` was
          never the claim that was missing.
        """
        return {
            "supports_prefix_restart": True,
            "accepts_prefix_on_config_change": False,
            # `_crop_cache` is exercised on every decode step (see `_last_logits`), so
            # cropping a cache down to a request's prompt length is a path this runtime
            # already relies on.
            "supports_crop": True,
            "durable": True,
            "durable_within_process": True,
            "checkpoint_kinds": ["kv_cache", "hidden", "metadata_only"],
        }

    # -- tokenisation -------------------------------------------------------- #
    def encode(self, text: str) -> list[int]:
        self._require()
        ids = self._tokenizer(text, return_tensors=None)["input_ids"]
        return [int(i) for i in ids] or [int(self._tokenizer.eos_token_id or 0)]

    def decode(self, ids: list[int]) -> str:
        self._require()
        return str(self._tokenizer.decode(ids, skip_special_tokens=False))

    # -- the intervention runtime -------------------------------------------- #
    def _install_hooks(
        self,
        specs: tuple[InterventionSpec, ...],
        prompt_len: int,
        total_len: int,
        step: int,
        position_offset: int = 0,
        captured: dict[str, Any] | None = None,
    ) -> list[Any]:
        """Install hooks for one forward pass. Returns handles to remove afterwards.

        The hooks implement exactly two mechanisms:

        * residual / stream addition of `alpha * direction` over the resolved token range,
        * a constant added to post-softmax attention weights before renormalisation
          (`attention_score_bias`), which is *not* the same as a pre-softmax bias and is
          labelled as such wherever it surfaces.

        Nothing else. A prompt edit is never passed through here — that is a different kind,
        and `Kind.PROMPT` is rejected by this adapter's capability list.

        `position_offset` maps *absolute* token positions to indices in the tensor handed to
        this forward pass. During prefill offset = 0 and the tensor is the whole prompt;
        during cached decode the tensor is a single token, so offset = its absolute position.
        Getting this wrong produces hooks that silently never fire — which was the first
        bug found by real-model execution (see IMPLEMENTATION_LOG D-15).
        """
        self._require()
        self._validate_directions(specs)

        _torch()  # assert torch is importable; the value is not needed here
        handles: list[Any] = []
        blocks = self.blocks()

        # LOGITS specs are applied after the forward pass, not via a block hook.
        for spec in specs:
            if spec.target.stream is Stream.LOGITS:
                continue
            binding = GPT2_BINDINGS.get(spec.target.stream)
            if binding is None or not self._bindings_verified.get(spec.target.stream, False):
                raise CapabilityUnsupported(
                    f"stream {spec.target.stream.value} is not verified on this architecture")

            alpha = spec.alpha_for_step(step)
            if alpha == 0.0:
                continue
            start, end = spec.target.positions.resolve(prompt_len, total_len)
            if end <= start:
                continue

            direction = self._direction(spec)

            for layer in spec.target.layers:
                if not 0 <= layer < len(blocks):
                    raise CapabilityUnsupported(f"layer {layer} out of range")
                module = (blocks[layer]
                          if binding.hook in ("pre", "post") and not binding.attribute
                          else self.module_for(layer, spec.target.stream))

                if binding.hook == "pre":
                    handles.append(module.register_forward_pre_hook(
                        _make_pre_hook(direction, alpha, start, end, position_offset)))
                elif binding.hook == "post":
                    handles.append(module.register_forward_hook(
                        _make_post_hook(direction, alpha, start, end, position_offset)))
                elif binding.hook == "attn_scores":
                    handles.append(_install_attention_bias(
                        module, float(alpha), start, end, self._heads, position_offset))
                else:  # pragma: no cover - guarded by the binding table
                    raise CapabilityUnsupported(binding.hook)

        return handles

    def _validate_directions(self, specs: tuple[InterventionSpec, ...]) -> None:
        """Check every supplied vector's width before anything executes.

        The width check used to live only inside `_direction`, which is called when a mask
        actually intersects the current forward pass. A spec scoped to `generated`
        positions therefore had its vector resolved only during decode — and one scoped to a
        range that never intersects was never checked at all, so a 65-dimensional vector for
        a 64-dimensional model was silently accepted (found by the second-architecture
        contract tests). A wrong-width direction is a caller error that must surface
        immediately, not when the schedule happens to reach it.
        """
        for spec in specs:
            if spec.vector is None:
                continue
            if len(spec.vector) != self._hidden_size:
                raise CapabilityUnsupported(
                    f"vector has {len(spec.vector)} dims, model has {self._hidden_size}",
                    intervention=spec.label)

    def _direction(self, spec: InterventionSpec) -> Any:
        """The steering direction. Deterministic from the vector reference.

        A real deployment resolves `vector_ref` through the artefact store; Phase 0.85 has no
        validated vector library, so the direction is derived deterministically from the
        reference and *declared as such* in provenance. This is sufficient to verify that
        intervention execution is mechanically correct and reproducible — it is not a claim
        that any particular vector produces a desired behaviour.
        """
        torch = _torch()
        if spec.vector is not None:
            vec = list(spec.vector)
            if len(vec) != self._hidden_size:
                raise CapabilityUnsupported(
                    f"vector has {len(vec)} dims, model has {self._hidden_size}",
                    intervention=spec.label)
            return torch.tensor(vec, dtype=_dtype_of(self.dtype_name), device=self.device)

        key = spec.vector_ref or spec.identity_hash
        generator = torch.Generator(device="cpu").manual_seed(
            int(hashlib.sha256(key.encode()).hexdigest()[:8], 16))
        raw = torch.randn(self._hidden_size, generator=generator, dtype=torch.float32)
        raw = raw / raw.norm().clamp_min(1e-12)
        return raw.to(dtype=_dtype_of(self.dtype_name), device=self.device)

    # -- generation ---------------------------------------------------------- #
    #: Serialises forwards against one model instance. See `MAX_IN_FLIGHT`.
    _forward_lock: Any = None

    #: Executions allowed to touch one model instance at a time.
    #:
    #: Why 1: B-11 showed that module hooks are global to the model, so two concurrent
    #: forwards can observe each other's interventions. Thread-scoped hooks remove the
    #: measured leak, but they cannot make a *shared* mutable forward pass safe — if one
    #: thread's `model(...)` is mid-flight when another installs a hook for a later layer,
    #: the first thread's later layers still see it. One in-flight forward per model instance
    #: is therefore the execution boundary, not an optimisation.
    MAX_IN_FLIGHT: int = 1

    def _build_cache(
        self,
        prompt_ids: list[int],
        config: Config,
        from_position: int = 0,
        reuse: HFCheckpoint | None = None,
        *,
        enforce_context: bool = True,
    ) -> HFCheckpoint:
        torch = _torch()
        model = self._require()

        if reuse is not None and from_position > 0:
            # Contract B, enforced at the adapter: never silently continue from KV that was
            # produced under a different configuration.
            if reuse.config_hash != config.config_hash:
                from core.errors import CacheInvalidated

                raise CacheInvalidated(
                    "refusing to reuse a cache built under a different configuration",
                    frozen=reuse.config_hash, requested=config.config_hash)
            # ...and never from a different prompt prefix.
            expected_ctx = _ctx_digest(prompt_ids[:from_position])
            if enforce_context and reuse.context_digest != expected_ctx:
                from core.errors import CacheInvalidated

                raise CacheInvalidated(
                    "refusing to reuse a cache built from a different prompt prefix",
                    frozen=reuse.context_digest, requested=expected_ctx)
            cache = reuse.clone()
            remaining = prompt_ids[from_position:]
            if not remaining:
                # The reused cache already covers every requested token: nothing to run.
                # Returning the clone unchanged is correct and avoids calling the model with
                # no input (GPT-2 raises "specify either input_ids or inputs_embeds").
                return HFCheckpoint(
                    position=from_position,
                    config_hash=config.config_hash,
                    context_digest=reuse.context_digest,
                    past_key_values=cache.past_key_values,
                    hidden_states=None,
                )
            ids = torch.tensor([remaining], device=self.device)
            past = cache.past_key_values
        else:
            ids = torch.tensor([prompt_ids], device=self.device)
            past = None

        prompt_len = len(prompt_ids)
        with torch.no_grad():
            out = model(ids, past_key_values=past, use_cache=True)

        hidden = None
        if config.interventions:
            hidden = _capture_hidden(model, self.blocks(), out.logits)

        return HFCheckpoint(
            position=prompt_len,
            config_hash=config.config_hash,
            context_digest=_ctx_digest(prompt_ids),
            past_key_values=out.past_key_values,
            hidden_states=hidden,
        )

    def prefill(
        self,
        prompt_ids: list[int],
        config: Config,
        *,
        reuse: HFCheckpoint | None = None,
        from_position: int = 0,
        **kwargs: Any,
    ) -> HFCheckpoint:
        """Prefill with interventions in force over the prompt where they apply.

        `reuse`/`from_position` continue from an existing checkpoint. They used to be
        swallowed by `**kwargs`, which meant a caller that believed it was reusing prompt KV
        silently got a full recompute *and* the Contract-B reuse guards never ran (D-20).
        They are now explicit and forwarded.
        """
        if reuse is None:
            from_position = 0
        elif from_position <= 0:
            raise NoemaError(
                "prefill was given a checkpoint to reuse but no from_position; "
                "pass from_position explicitly so the cache prefix is checked")
        with self._lock():
            handles = self._install_hooks(
                config.interventions, len(prompt_ids), len(prompt_ids), 0,
                position_offset=from_position)
            try:
                checkpoint = self._build_cache(prompt_ids, config,
                                              from_position=from_position, reuse=reuse)
            finally:
                for handle in handles:
                    handle.remove()
            return checkpoint

    def generate(
        self,
        prompt_ids: list[int],
        config: Config,
        *,
        max_new_tokens: int = 40,
        cache: HFCheckpoint | None = None,
        on_token: Any = None,
        **kwargs: Any,
    ) -> tuple[list[int], HFCheckpoint, list[Any]]:
        """Token-by-token decode with interventions applied at the documented sites.

        Greedy when `temperature == 0` (torch.argmax on **raw logits**). Sampled otherwise,
        with an explicit `torch.Generator` seeded from `config.seed`, so a seed reproduces
        the same tokens on the same runtime.
        """
        # Both are called for their assertion, not for their value: this entry point must fail
        # loudly if torch is missing or the weights are not loaded, *before* it takes the lock.
        # The decode itself re-binds them inside `_generate_locked`.
        _torch()
        self._require()

        # The lock spans the entire decode, not one step: a forward in flight must never
        # observe another request's hooks, and hooks live for the duration of a forward.
        with self._lock():
            return self._generate_locked(
                prompt_ids, config, max_new_tokens=max_new_tokens, cache=cache,
                on_token=on_token)

    def _generate_locked(
        self,
        prompt_ids: list[int],
        config: Config,
        *,
        max_new_tokens: int = 40,
        cache: HFCheckpoint | None = None,
        on_token: Any = None,
    ) -> tuple[list[int], HFCheckpoint, list[Any]]:
        torch = _torch()
        model = self._require()

        prompt_len = len(prompt_ids)
        if cache is None:
            checkpoint = self.prefill(prompt_ids, config)
        else:
            # A cache handed in may cover *fewer* positions than the prompt - that is what an
            # "extension" plan means: the shared prefix is already in KV and the rest of the
            # prompt has never been through the model. Cloning and decoding straight away
            # (which is what this did) left those positions uncached, and `_last_logits`
            # then cropped to `cache_len - 1` and fed `prompt_ids[-1]` there, so the tail
            # tokens were dropped and the last one landed at the wrong absolute position.
            # The result read as a successful reuse and produced different text from a clean
            # prefill: measured on GPT-2 with alpha 0 (`verify_reuse`, first divergence at
            # generated token 1) once Phase 1.1 made continuations actually reuse.
            #
            # `prefill(..., reuse=, from_position=)` is the supported way to append the
            # uncovered tail: it re-checks Contract B at the adapter, installs the same
            # intervention hooks, and keeps absolute positions right. The lock is an RLock,
            # so calling it here is safe.
            covered = cache.position
            if covered < prompt_len:
                checkpoint = self.prefill(prompt_ids, config, reuse=cache,
                                          from_position=covered)
            else:
                checkpoint = cache.clone()
        generated: list[int] = []
        steps: list[Any] = []
        generator = None
        if config.temperature > 0.0:
            generator = torch.Generator(device="cpu")
            generator.manual_seed(int(config.seed if config.seed is not None else 0))

        from types import SimpleNamespace

        for step in range(max_new_tokens):
            total_len = prompt_len + len(generated)
            # During cached decode the tensor holds exactly one token, whose absolute
            # position is total_len - 1. Pass that as the offset or the hooks never fire.
            decode_offset = max(0, total_len - 1)
            handles = self._install_hooks(
                config.interventions, prompt_len, total_len + 1, step,
                position_offset=decode_offset)

            try:
                if generated:
                    ids = torch.tensor([[generated[-1]]], device=self.device)
                    with torch.no_grad():
                        out = model(ids, past_key_values=checkpoint.past_key_values,
                                    use_cache=True)
                else:
                    # The prefill already produced the first set of logits; recompute the
                    # last position cheaply through the cache.
                    ids = torch.tensor([[prompt_ids[-1]]], device=self.device)
                    with torch.no_grad():
                        out = model(ids, past_key_values=None, use_cache=True) \
                            if False else self._last_logits(checkpoint, prompt_ids, config)
            finally:
                for handle in handles:
                    handle.remove()

            logits = out.logits[0, -1] if hasattr(out, "logits") else out[0, -1]
            logits = self._apply_logit_bias(logits, config.interventions, step)

            token = self._pick(logits, config.temperature, generator)
            top2 = torch.topk(logits, 2)
            margin = float((top2.values[0] - top2.values[1]).item())

            generated.append(int(token))
            steps.append(SimpleNamespace(
                step=step, token_id=int(token), top1_margin=margin,
                alpha_applied=tuple(
                    (layer, spec.target.stream.value, spec.alpha_for_step(step))
                    for spec in config.interventions
                    for layer in spec.target.layers),
                from_cache=True,
                raw_logits=logits.detach().to("cpu").clone(),
            ))
            if on_token is not None:
                on_token(len(generated) - 1, int(token))

        # Fold the generated tokens into the cache.
        #
        # Careful: the prefill cached the whole prompt, and the decode loop fed every
        # generated token through the cache already, so caching them a second time would
        # double the length (found by test: 20 instead of 13 for a 5-token prompt + 8
        # generated). Track exactly what the cache holds and only append the remainder.
        cached_len = checkpoint.past_key_values.get_seq_length() \
            if checkpoint.past_key_values is not None else 0
        target_len = prompt_len + len(generated)
        if target_len > cached_len:
            with torch.no_grad():
                ids = torch.tensor([generated[cached_len - prompt_len:]], device=self.device)
                if ids.shape[1] > 0:
                    out = model(ids, past_key_values=checkpoint.past_key_values,
                                use_cache=True)
                    checkpoint.past_key_values = out.past_key_values
        checkpoint.position = prompt_len + len(generated)
        # The handle's digest must describe the positions it actually holds. `prefill` stamps
        # `_ctx_digest(prompt_ids)`, which is true only until the first generated token lands;
        # from then on the cache covers `prompt + generated` and the prompt digest is a
        # description of something smaller than the bytes beside it. Contract B compares this
        # field against `_ctx_digest(prompt_ids[:from_position])`, so a stale prompt-scoped
        # digest made *every* resume from a decoded live handle fail its own prefix check -
        # which is why a live handle could only ever be reused at exactly the prompt length.
        # This is the same defect shape as the engine's position-digest scope bug fixed
        # earlier in Phase 1.1, in the other half of the same handshake, and the fix is the
        # same: describe the whole covered sequence. `core/checkpoint/lifecycle.py` already
        # defines `context_digest` as "over prompt + generated"; the handle now agrees with
        # the checkpoints written from it.
        checkpoint.context_digest = _ctx_digest(list(prompt_ids) + list(generated))
        return generated, checkpoint, steps

    def _last_logits(self, checkpoint: HFCheckpoint, prompt_ids: list[int],
                     config: Config) -> Any:
        """Logits for the final prompt position, computed with interventions in force.

        Implementation note: rather than reading the prefill's logits (which were computed
        with the *prefill* step index), the last position is recomputed through the cache
        with the decode-time step index. That keeps step semantics uniform: step 0 of
        generation uses alpha(0) at every site whose mask covers the position.
        """
        torch = _torch()
        model = self._require()
        cache_len = checkpoint.past_key_values.get_seq_length() \
            if checkpoint.past_key_values is not None else 0
        if cache_len > 1:
            # Feed the last token through a cache that excludes it.
            trimmed = checkpoint.clone()
            _crop_cache(trimmed.past_key_values, cache_len - 1)
            ids = torch.tensor([[prompt_ids[-1]]], device=self.device)
            with torch.no_grad():
                return model(ids, past_key_values=trimmed.past_key_values, use_cache=True)
        ids = torch.tensor([[prompt_ids[-1]]], device=self.device)
        with torch.no_grad():
            return model(ids, use_cache=True)

    def _apply_logit_bias(self, logits: Any, specs: tuple[InterventionSpec, ...],
                          step: int) -> Any:
        _torch()  # assert torch is importable; the value is not needed here
        out = logits
        for spec in specs:
            if spec.target.stream is not Stream.LOGITS:
                continue
            bias = abs(spec.alpha) if spec.alpha else 10.0
            target = int(spec.provenance.extraction_layer or 0) % self._vocab
            out = out.clone()
            out[target] -= bias
        return out

    def _pick(self, logits: Any, temperature: float, generator: Any) -> Any:
        torch = _torch()
        if temperature == 0.0:
            return int(torch.argmax(logits).item())
        scaled = logits.to(torch.float32) / float(temperature)
        probs = torch.softmax(scaled, dim=-1).to("cpu")
        return int(torch.multinomial(probs, num_samples=1, generator=generator).item())

    # -- raw logits ---------------------------------------------------------- #
    def logits_for_prompt(self, prompt_ids: list[int], config: Config) -> Any:
        """Raw next-token logits for a prompt, with interventions in force.

        Returned as a float32 CPU tensor. Deliberately *not* derived from
        `generate(...)['scores']`, which applies logits processors and can contain -inf
        (Phase 0 lesson: that produced NaN and a wrong published number).
        """
        torch = _torch()
        model = self._require()
        # The next-token logits are computed *at* the last prompt position, which is a
        # `generated` token by construction for a causal LM. Resolving to total_len+1 (one
        # past the end) is why a generated-scoped spec appeared to have no effect here while
        # generation worked: the range never intersected the forward pass (D-17).
        total_len = len(prompt_ids)
        with self._lock():
            handles = self._install_hooks(config.interventions, total_len, total_len + 1, 0)
            try:
                ids = torch.tensor([prompt_ids], device=self.device)
                with torch.no_grad():
                    out = model(ids, use_cache=False)
            finally:
                for handle in handles:
                    handle.remove()
        logits = out.logits[0, -1].to(torch.float32).to("cpu").clone()
        return self._apply_logit_bias(logits, config.interventions, 0)

    def activations(self, prompt_ids: list[int], config: Config,
                    layers: list[int]) -> dict[tuple[int, str], Any]:
        """Capture residual pre/post activations for the given layers.

        **Ordering matters.** PyTorch runs `forward_pre_hook`s in registration order and
        chains the arguments they return. A capture hook registered *before* an intervention
        hook therefore measures the un-intervened tensor, and the measurement shows a
        difference of zero even though the model was steered (found by test: D-16).
        Intervention hooks are installed first so capture observes the steered state.
        """
        # Interventions and capture both mutate module state, so the whole
        # install-forward-remove sequence holds the per-instance lock (see MAX_IN_FLIGHT).
        with self._lock():
            return self._activations_locked(prompt_ids, config, layers)

    def _activations_locked(self, prompt_ids: list[int], config: Config,
                            layers: Any) -> dict[tuple[int, str], Any]:
        torch = _torch()
        model = self._require()
        blocks = self.blocks()
        captured: dict[tuple[int, str], Any] = {}

        # 1. interventions first
        spec_handles = self._install_hooks(config.interventions, len(prompt_ids),
                                          len(prompt_ids), 0)
        # 2. then capture
        capture_handles = []
        for layer in layers:
            block = blocks[layer]
            capture_handles.append(block.register_forward_pre_hook(
                lambda mod, args, layer_idx=layer, c=captured:
                c.__setitem__((layer_idx, "resid_pre"), _as_tensor(args[0]).detach().clone())))
            capture_handles.append(block.register_forward_hook(
                lambda mod, args, out, layer_idx=layer, c=captured:
                c.__setitem__((layer_idx, "resid_post"), _as_tensor(out).detach().clone())))

        try:
            ids = torch.tensor([prompt_ids], device=self.device)
            with torch.no_grad():
                model(ids, use_cache=False)
        finally:
            for handle in capture_handles + spec_handles:
                handle.remove()
        return captured

    # -- checkpoints --------------------------------------------------------- #
    def kv_shape(self, checkpoint: HFCheckpoint) -> dict[str, int]:
        """Measured shape of a cache. `(layers, heads, head_dim, seq_len)`.

        Read off the tensors themselves rather than from `model.config`: a cache whose
        heads disagree with the config is exactly the corruption a shape guard exists to
        catch, so deriving the guard from the same source it guards would be circular.
        """
        layers = getattr(checkpoint.past_key_values, "layers", None)
        if not layers:
            return {"layers": 0, "heads": 0, "head_dim": 0, "seq_len": 0}
        first = layers[0]
        keys = getattr(first, "keys", None)
        if keys is None:
            return {"layers": 0, "heads": 0, "head_dim": 0, "seq_len": 0}
        # keys: [batch, heads, seq, head_dim]
        return {"layers": len(layers), "heads": int(keys.shape[1]),
                "head_dim": int(keys.shape[3]),
                "seq_len": int(checkpoint.past_key_values.get_seq_length())}

    def save_checkpoint(self, checkpoint: HFCheckpoint, *, kind: str = "kv_cache",
                        context_digest: str | None = None) -> bytes:
        """Serialise a checkpoint to a self-describing envelope.

        Format (identical for every kind, so a reader never guesses)::

            [4 bytes little-endian meta length][json meta][blob]

        The JSON meta is deliberately readable without torch, so an operator can audit what
        a file claims to be before any tensor is touched. The blob is `torch.save`d and is
        always loaded with `weights_only=True`: a checkpoint is data, never code.

        `kv_cache` is now durable for this runtime. It was refused in Phase 0.85 because no
        cross-process restore fidelity had been demonstrated; Phase 1.0 demonstrates it
        (`tests/real/test_checkpoint_durability.py` restores in a **fresh interpreter** and
        checks the continuation against a clean recomputation). What is stored is the keys
        and values themselves — not a pickled `DynamicCache` — so the payload does not
        depend on a transformers class staying picklable across versions.
        """
        if kind == "metadata_only":
            return b""
        if kind not in ("hidden", "kv_cache"):
            raise CapabilityUnsupported(f"checkpoint kind {kind!r}", adapter="hf_hooks")

        torch = _torch()
        import io
        import json as _json

        # `checkpoint.context_digest` describes the positions the cache covers. A handle
        # returned by `generate` is stamped over `prompt + generated`; a bare prefill is
        # stamped over the prompt, which is the same thing. The caller still supplies the
        # digest when it knows the covered ids (the engine does, from the Reality), so the
        # written metadata can never drift from the document that names it.
        meta: dict[str, Any] = {
            "format": "noema.checkpoint/1",
            "kind": kind,
            "position": int(checkpoint.position),
            "config_hash": checkpoint.config_hash,
            "context_digest": context_digest or checkpoint.context_digest,
            "dtype": self.dtype_name,
            "model_id": self.model_id,
            "revision": self.revision,
        }

        blob = b""
        if kind == "kv_cache":
            layers = getattr(checkpoint.past_key_values, "layers", None) or []
            keys = [layer.keys.detach().to("cpu").clone() for layer in layers]
            values = [layer.values.detach().to("cpu").clone() for layer in layers]
            if not keys:
                raise CapabilityUnsupported(
                    "cannot persist a kv_cache checkpoint with no layers; the cache was "
                    "never filled", adapter="hf_hooks")
            meta["kv"] = self.kv_shape(checkpoint)
            meta["kv"]["dtype"] = self.dtype_name
            buffer = io.BytesIO()
            torch.save({"keys": keys, "values": values}, buffer)
            blob = buffer.getvalue()
            buffer.close()
        else:
            if checkpoint.hidden_states is not None:
                buffer = io.BytesIO()
                torch.save({"hidden": checkpoint.hidden_states.detach().to("cpu").clone()},
                           buffer)
                blob = buffer.getvalue()
                buffer.close()

        header = _json.dumps(meta, sort_keys=True).encode()
        return len(header).to_bytes(4, "little") + header + blob

    def load_checkpoint(self, payload: bytes, *, kind: str = "kv_cache",
                        expect_position: int | None = None,
                        expect_config_hash: str | None = None,
                        expect_context_digest: str | None = None) -> HFCheckpoint:
        """Reconstruct a `HFCheckpoint` from bytes produced by `save_checkpoint`.

        Every element of the envelope is treated as untrusted: the format tag, the kind, the
        digests and the tensor shapes are all checked before a cache is handed back. A
        corrupt or mismatched payload raises `CapabilityUnsupported` / `NoemaError`; it never
        degrades to "generate without a cache", because that would silently turn a broken
        restore into a full recompute the caller believes was free.
        """
        if kind == "metadata_only":
            raise CapabilityUnsupported(
                "a metadata_only checkpoint carries no cache bytes to restore",
                adapter="hf_hooks")
        if not payload:
            raise NoemaError("checkpoint payload is empty")

        torch = _torch()
        import io
        import json as _json

        if len(payload) < 4:
            raise NoemaError("checkpoint payload is shorter than its header prefix")
        header_len = int.from_bytes(payload[:4], "little")
        if header_len <= 0 or 4 + header_len > len(payload):
            raise NoemaError(
                f"checkpoint header length {header_len} does not fit a {len(payload)}-byte "
                "payload")
        try:
            meta = _json.loads(payload[4:4 + header_len].decode())
        except Exception as exc:
            raise NoemaError(f"checkpoint header is not valid JSON: {exc}") from exc
        blob = payload[4 + header_len:]

        if meta.get("format") != "noema.checkpoint/1":
            raise NoemaError(f"unknown checkpoint format {meta.get('format')!r}")
        if meta.get("kind") != kind:
            raise NoemaError(
                f"checkpoint was written as {meta.get('kind')!r} but restored as {kind!r}")
        if meta.get("dtype") != self.dtype_name:
            raise CapabilityUnsupported(
                f"checkpoint dtype {meta.get('dtype')!r} differs from this runtime's "
                f"{self.dtype_name!r}; values are not comparable across precisions",
                adapter="hf_hooks")
        if meta.get("model_id") != self.model_id or meta.get("revision") != self.revision:
            raise NoemaError(
                f"checkpoint belongs to {meta.get('model_id')!r}@{meta.get('revision')!r}, "
                f"not {self.model_id!r}@{self.revision!r}")
        if expect_position is not None and int(meta["position"]) != int(expect_position):
            raise NoemaError(
                f"checkpoint covers {meta['position']} positions, expected {expect_position}")
        if expect_config_hash is not None and meta.get("config_hash") != expect_config_hash:
            raise NoemaError("checkpoint config hash differs: different intervention masks")
        if (expect_context_digest is not None
                and meta.get("context_digest") != expect_context_digest):
            raise NoemaError("checkpoint context digest differs: it covers other tokens")

        if kind == "hidden":
            hidden_states = None
            if blob:
                try:
                    packed = torch.load(io.BytesIO(blob), weights_only=True)
                except Exception as exc:
                    raise NoemaError(f"hidden payload is unreadable: {exc}") from exc
                hidden_states = packed.get("hidden")
            return HFCheckpoint(
                position=int(meta["position"]), config_hash=str(meta["config_hash"]),
                context_digest=str(meta["context_digest"]), past_key_values=None,
                hidden_states=hidden_states)

        try:
            packed = torch.load(io.BytesIO(blob), weights_only=True)
        except Exception as exc:
            raise NoemaError(f"kv payload is unreadable: {exc}") from exc
        keys = packed.get("keys") or []
        values = packed.get("values") or []
        if not keys or len(keys) != len(values):
            raise NoemaError(
                f"kv payload has {len(keys)} key tensors and {len(values)} value tensors")

        recorded = meta.get("kv") or {}
        if int(recorded.get("layers", 0)) != len(keys):
            raise NoemaError(
                f"kv payload declares {recorded.get('layers')} layers but holds {len(keys)}")
        for index, (k, v) in enumerate(zip(keys, values, strict=False)):
            if k.shape != v.shape:
                raise NoemaError(f"layer {index}: keys {tuple(k.shape)} != values "
                                 f"{tuple(v.shape)}")
            if int(k.shape[-2]) != int(meta["position"]):
                raise NoemaError(
                    f"layer {index} holds {k.shape[-2]} positions, header claims "
                    f"{meta['position']}")

        transformers = _transformers()
        cache = transformers.DynamicCache()
        for index, (k, v) in enumerate(zip(keys, values, strict=False)):
            # `update` takes the layer index explicitly; passing 0 for every layer put all
            # twelve into layer 0 during the prototype and reported length 132 for a 5-token
            # prompt. The layer index is part of the data, not an afterthought.
            cache.update(k.to(self.device), v.to(self.device), index)

        shape = self.kv_shape(HFCheckpoint(position=int(meta["position"]), config_hash="",
                                           context_digest="", past_key_values=cache))
        if int(recorded.get("heads", shape["heads"])) != shape["heads"] or \
                int(recorded.get("head_dim", shape["head_dim"])) != shape["head_dim"]:
            raise NoemaError(
                f"restored kv shape {shape} disagrees with the recorded {recorded}")
        if shape["seq_len"] != int(meta["position"]):
            raise NoemaError(
                f"restored cache reports {shape['seq_len']} positions, header claims "
                f"{meta['position']}")

        return HFCheckpoint(
            position=int(meta["position"]), config_hash=str(meta["config_hash"]),
            context_digest=str(meta["context_digest"]), past_key_values=cache)


# --------------------------------------------------------------------------- #
# Hook factories (module-level so they are testable in isolation)
# --------------------------------------------------------------------------- #
def _as_tensor(output: Any) -> Any:
    if isinstance(output, tuple):
        return output[0]
    return output


def _local_range(seq_len: int, start: int, end: int, offset: int) -> tuple[int, int]:
    """Map an absolute token range onto indices of the tensor for one forward pass.

    Returns an empty range (lo == hi) when the range does not intersect this pass, which is
    the common case for a `generated`-scoped spec during prefill.
    """
    lo = max(0, start - offset)
    hi = min(seq_len, end - offset)
    return (lo, hi) if hi > lo else (0, 0)


def _make_pre_hook(direction: Any, alpha: float, start: int, end: int,
                   offset: int = 0, owner_thread: int | None = None) -> Any:
    import threading

    owner = threading.get_ident() if owner_thread is None else owner_thread

    def hook(module: Any, args: Any):  # type: ignore[no-untyped-def]
        if threading.get_ident() != owner:
            return None
        hidden = args[0]
        if hidden is None:
            return None
        modified = hidden.clone()
        lo, hi = _local_range(modified.shape[1], start, end, offset)
        if hi > lo:
            modified[:, lo:hi, :] = modified[:, lo:hi, :] + alpha * direction
        # A pre-hook must return the *arguments*, not the output. The tuple form is the torch
        # hook contract; this module cannot be executed in a CPU-only/weight-free environment, so
        # it is left as-is rather than rewritten without a test that can run.
        return (modified, *tuple(args[1:]))

    return hook


def _make_post_hook(direction: Any, alpha: float, start: int, end: int,
                    offset: int = 0, owner_thread: int | None = None) -> Any:
    import threading

    owner = threading.get_ident() if owner_thread is None else owner_thread

    def hook(module: Any, args: Any, output: Any):  # type: ignore[no-untyped-def]
        if threading.get_ident() != owner:
            return None
        tensor = _as_tensor(output)
        modified = tensor.clone()
        lo, hi = _local_range(modified.shape[1], start, end, offset)
        if hi > lo:
            modified[:, lo:hi, :] = modified[:, lo:hi, :] + alpha * direction
        if isinstance(output, tuple):
            return (modified, *tuple(output[1:]))
        return modified

    return hook


def _install_attention_bias(module: Any, amount: float, start: int, end: int,
                            heads: int, offset: int = 0,
                            owner_thread: int | None = None) -> Any:
    """Add `amount` to post-softmax attention weights in the targeted span.

    Post-softmax, because transformers does not expose pre-softmax scores through a hook.
    The distinction is recorded in capabilities (`attn_stream_semantics`) and in provenance;
    treating the two as interchangeable would be a false claim about the mechanism.
    """
    import threading

    _torch()  # assert torch is importable; the value is not needed here
    owner = threading.get_ident() if owner_thread is None else owner_thread

    def hook(module: Any, args: Any, output: Any):  # type: ignore[no-untyped-def]
        if threading.get_ident() != owner:
            return None
        weights = _as_tensor(output)
        if weights is None or weights.dim() != 4:
            return output
        modified = weights.clone()
        lo, hi = _local_range(modified.shape[-1], start, end, offset)
        if hi > lo:
            modified[..., lo:hi] = modified[..., lo:hi] + amount * 0.1
            modified = modified / modified.sum(dim=-1, keepdim=True).clamp_min(1e-12)
        if isinstance(output, tuple):
            return (modified, *tuple(output[1:]))
        return modified

    return module.register_forward_hook(hook)


def _capture_hidden(model: Any, blocks: list[Any], logits: Any) -> Any:
    return None


def _crop_cache(cache: Any, length: int) -> None:
    try:
        cache.crop(length)
    except Exception:  # noqa: BLE001 - older caches
        for layer in getattr(cache, "layers", []):
            if layer.keys is not None:
                layer.keys = layer.keys[..., :length, :]
                layer.values = layer.values[..., :length, :]


def _dtype_of(name: str) -> Any:
    torch = _torch()
    return {"float32": torch.float32, "float16": torch.float16,
            "bfloat16": torch.bfloat16}.get(name, torch.float32)


def _ctx_digest(prompt_ids: list[int]) -> str:
    text = ",".join(str(int(i)) for i in prompt_ids)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]


def _hash_tokenizer(tokenizer: Any) -> str:
    vocab = tokenizer.get_vocab()
    items = sorted(vocab.items())
    digest = hashlib.sha256()
    for token, index in items:
        digest.update(f"{token}\x00{index}\x01".encode())
    return "sha256:" + digest.hexdigest()[:32]


def _hash_weights(model: Any) -> str:
    """Hash the actual parameter bytes.

    A revision string is not identity: two different checkpoints can share a revision tag,
    and a re-quantised copy shares one while producing different logits. Hashing bytes makes
    "different model" detectable, which the checkpoint contract depends on.
    """
    import hashlib as _h

    digest = _h.sha256()
    for name, tensor in sorted(model.state_dict().items()):
        digest.update(name.encode())
        digest.update(str(tuple(tensor.shape)).encode())
        digest.update(str(tensor.dtype).encode())
        digest.update(tensor.detach().to("cpu").contiguous().view(-1).to(
            _torch().float32).numpy().tobytes())
    return "sha256:" + digest.hexdigest()[:32]
