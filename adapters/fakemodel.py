"""Deterministic fake model adapter (Track D).

Purpose: let the entire product — compiler, Reality engine, API, UI — be built and tested
on CPU with **zero** dependence on a real transformer, while still reproducing the failure
modes that real adapters exhibit.

Three things this adapter is careful about:

1. **It is explicitly fake.** `is_simulated = True`, and `ModelIdentity.family == "fake"`.
   Any number produced through it must never be quoted as model behaviour. The API carries
   the flag so the UI can label it.
2. **It can be made to fail in the specific way real caches fail.** `cache_mode_decayed`
   reproduces Contract B: the model silently serves stale KV while the caller believes the
   configuration changed. `contract_violation=True` raises instead, so tests can assert the
   *guard* works in both directions.
3. **Its arithmetic is a real, small computation.** Hidden states are a deterministic
   function of token ids and interventions, so the compiler's reuse/recompute predictions
   can be checked against actual outputs: if the compiler says "reuse is safe", the fake
   adapter's output must be bit-identical.

Not a language model. It does not know words. That is the point: any behaviour observed
here is a property of *our* code, which is exactly what Phase 0.75 tests.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from core.errors import CacheInvalidated, CapabilityUnsupported, NoemaError
from core.schema.intervention import Config, InterventionSpec, Stream

HIDDEN = 16
VOCAB = 258   # id 0 unused, 1 = empty marker, 2..257 = bytes 0..255


# --------------------------------------------------------------------------- #
# Deterministic primitives
# --------------------------------------------------------------------------- #
def _hash_float(*parts: object) -> float:
    """Stable pseudo-random in [-1, 1) from arbitrary parts. No RNG state, no torch."""
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return (int.from_bytes(h[:8], "big") / 2**63) - 1.0


def token_vector(token_id: int, dim: int = HIDDEN) -> list[float]:
    return [_hash_float("tok", token_id, i) for i in range(dim)]


def intervention_vector(spec: InterventionSpec, dim: int = HIDDEN) -> list[float]:
    """A stable unit-ish direction per intervention identity, scaled later by alpha."""
    if spec.vector is not None:
        vec = list(spec.vector)
        if len(vec) >= dim:
            return vec[:dim]
        return vec + [0.0] * (dim - len(vec))
    key = spec.vector_ref or spec.identity_hash
    raw = [_hash_float("vec", key, i) for i in range(dim)]
    norm = sum(v * v for v in raw) ** 0.5 or 1.0
    return [v / norm for v in raw]


# --------------------------------------------------------------------------- #
# Cache representation (a stand-in for KV)
# --------------------------------------------------------------------------- #
@dataclass
class FakeCache:
    """One hidden-state vector per token position: the fake analogue of a KV cache."""
    states: list[list[float]] = field(default_factory=list)
    tokens: list[int] = field(default_factory=list)
    frozen_config_hash: str | None = None      # the config the states were computed under
    prompt_len: int = 0
    digests: dict[str, str] = field(default_factory=dict)

    def clone(self) -> FakeCache:
        return FakeCache(states=[list(s) for s in self.states],
                         tokens=list(self.tokens),
                         frozen_config_hash=self.frozen_config_hash,
                         prompt_len=self.prompt_len, digests=dict(self.digests))

    def truncate(self, length: int, *, token_ids: list[int] | None = None) -> FakeCache:
        """Keep the first `length` positions. Exact: position i's state depends only on
        tokens 0..i, so dropping the tail cannot change the surviving prefix.

        `token_ids` exists for interface parity with `HFCheckpoint.truncate`, where it restamps
        the context digest over what the cropped handle now covers. This cache keeps its own
        `tokens` list, so it slices that instead - and the parameter is accepted rather than
        refused because the engine calls both adapters the same way. It was *refused* at first
        (a plain `TypeError`), which the engine caught by dropping the handle: a guardrail
        stop then had no checkpoint and no child could continue it.
        """
        if length >= self.length:
            return self
        out = self.clone()
        out.states = out.states[:length]
        out.tokens = out.tokens[:length]
        return out

    @property
    def length(self) -> int:
        return len(self.states)

    def digest(self) -> str:
        h = hashlib.sha256()
        for state in self.states:
            h.update(f"{0.0:.12f},".encode())        # separator, keeps shape in the digest
            for v in state:
                h.update(f"{v:.9f}".encode())
        return "sha256:" + h.hexdigest()[:32]


@dataclass
class StepResult:
    step: int
    token_id: int
    top1_margin: float
    alpha_applied: tuple[tuple[int, str, float], ...]
    from_cache: bool


@dataclass
class FakeModel:
    """A deterministic transformer-shaped function. Not an LLM."""

    model_id: str = "fake-16"
    revision: str = "fake-r1"
    precision: str = "float32"
    hidden: int = HIDDEN
    vocab: int = VOCAB
    # -- failure injection ---------------------------------------------------
    cache_mode_decayed: bool = False       # serve stale KV: the Contract B silent error
    contract_violation: bool = False       # raise instead of silently reusing stale KV
    forgets_interventions: bool = False    # ignore interventions entirely (capability lie)
    is_simulated: bool = True

    # -- identity -------------------------------------------------------------
    @property
    def weight_hash(self) -> str:
        return "fake:" + hashlib.sha256(
            f"{self.model_id}:{self.revision}:{self.hidden}:{self.vocab}".encode()
        ).hexdigest()[:16]

    @property
    def tokenizer_hash(self) -> str:
        return "faketok:" + hashlib.sha256(f"{self.vocab}".encode()).hexdigest()[:16]

    def compatibility_key(self) -> tuple[str, ...]:
        return (self.model_id, self.revision, self.weight_hash,
                self.tokenizer_hash, self.precision)

    # -- capability declaration (declared, and tested to be truthful) ----------
    def capabilities(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "family": "fake",
            "revision": self.revision,
            "precision": self.precision,
            # Identity the client needs to build a Config. Published rather than duplicated
            # in client code, so there is one source of truth.
            "tokenizer_hash": self.tokenizer_hash,
            "weight_hash": self.weight_hash,
            "supported_kinds": ["activation_steer", "activation_ablate", "logit_bias"],
            # The fake model has no attention scores and no MLP split. Declaring them would
            # be a lie, and the compiler would let an impossible control execute.
            "supported_streams": [Stream.RESID_PRE.value, Stream.RESID_POST.value,
                                  Stream.LOGITS.value],
            "supported_layers": list(range(4)),
            "alpha_envelope": (-64.0, 64.0),
            "kv_reuse_after_edit": ["future_only"],
            "per_sequence_interventions": True,
            "batch_isolated": True,
            # The fake adapter persists `kv_cache` (its states are its cache) and refuses
            # `hidden` (it has no separate capture). Declaring only what it can do keeps the
            # engine's kind-preference loop honest in tests as well as in production.
            "checkpoint_kinds": ["kv_cache", "metadata_only"],
            "simulated": True,
            # The stub has no positional limit, and says so rather than inventing one: a
            # continuation bound check against a made-up number would refuse legitimate work
            # in tests and prove nothing.
            "context_window": None,
        }

    # -- cache truth ----------------------------------------------------------
    def cache_truth(self) -> dict[str, Any]:
        """What this adapter can actually do with a cache, measured by test not asserted.

        `tests/unit/test_fakemodel.py` builds a cache, continues it from a token, and
        checks the states are the recorded prefix. The engine reads this before telling a
        Reality that a cache was reused, so "reused" can only be written when a call that
        accepts a prefix will really receive one.
        """
        return {
            "supports_prefix_restart": True,
            # The fake model's cache is guarded by `_assert_reusable`, which refuses a
            # different config outright, so it never accepts a prefix across a config
            # change either.
            "accepts_prefix_on_config_change": False,
            "supports_crop": True,
            # Its states round-trip through JSON exactly (`save_checkpoint` /
            # `load_checkpoint`, pinned in `tests/unit/test_fakemodel.py`), so the fake is
            # durable for the same reason the real adapter is: restore was demonstrated,
            # not asserted.
            "durable": True,
            "durable_within_process": True,
            "checkpoint_kinds": ["kv_cache", "metadata_only"],
        }

    def kv_shape(self, checkpoint: FakeCache) -> dict[str, int]:
        """The fake cache's measured geometry: one 'layer', one 'head', `dim` wide.

        Reported rather than left at zero so the checkpoint shape guard is not vacuous in
        the fast test suite. A guard that always compares zeros to zeros would pass while
        a real shape change went unnoticed.
        """
        dim = len(checkpoint.states[0]) if checkpoint.states else 0
        return {"layers": 1 if checkpoint.states else 0, "heads": 1, "head_dim": dim,
                "seq_len": checkpoint.length}

    # -- checkpoints ----------------------------------------------------------
    #: The fake adapter implements the same durable contract as the real one so the engine's
    #: checkpoint path is exercised by the fast test suite, not only by the `real`-marked
    #: tests. It is JSON, and it is only honest because the fake cache really is its states:
    #: restoring them restores exactly what the model would have had.
    def save_checkpoint(self, checkpoint: FakeCache, *, kind: str = "kv_cache",
                        context_digest: str | None = None) -> bytes:
        if kind not in ("kv_cache", "hidden", "metadata_only"):
            raise CapabilityUnsupported(f"checkpoint kind {kind!r}", adapter="fakemodel")
        if kind == "metadata_only":
            return b""
        if kind == "hidden":
            # No hidden-state tensor exists in the fake model: its states *are* the cache.
            # Refusing is the honest answer; pretending to store something would make the
            # fake adapter advertise a capability the real one does not share.
            raise CapabilityUnsupported(
                "the fake adapter has no separate hidden-state capture; use kv_cache",
                adapter="fakemodel")
        payload = {
            "format": "noema.fake_checkpoint/1",
            "kind": "kv_cache",
            "model_id": self.model_id,
            "revision": self.revision,
            "position": checkpoint.length,
            "frozen_config_hash": checkpoint.frozen_config_hash,
            "prompt_len": checkpoint.prompt_len,
            # The fake cache holds its own tokens, so it can describe its own coverage
            # exactly. The caller's digest wins when supplied, so both adapters honour the
            # same contract: the digest describes what the bytes cover, not the prefill.
            "context_digest": context_digest or _digest_tokens(checkpoint.tokens),
            "digests": dict(checkpoint.digests),
            # Not rounded. `json.dumps` writes floats with `repr`, which round-trips a
            # binary64 exactly; rounding to 12 places made the restored states differ from
            # the originals in the last digits (caught by
            # `test_checkpoint_round_trip_reproduces_the_cache_exactly`).
            "states": [[float(v) for v in state] for state in checkpoint.states],
            "tokens": list(checkpoint.tokens),
        }
        return json.dumps(payload, sort_keys=True).encode()

    def load_checkpoint(self, payload: bytes, *, kind: str = "kv_cache",
                        expect_position: int | None = None,
                        expect_config_hash: str | None = None,
                        expect_context_digest: str | None = None) -> FakeCache:
        if kind != "kv_cache":
            raise CapabilityUnsupported(f"the fake adapter can only persist kv_cache, "
                                        f"not {kind!r}", adapter="fakemodel")
        if not payload:
            raise NoemaError("checkpoint payload is empty")
        try:
            data = json.loads(payload)
        except Exception as exc:
            raise NoemaError(f"fake checkpoint is not valid JSON: {exc}") from exc
        if data.get("format") != "noema.fake_checkpoint/1":
            raise NoemaError(f"unknown fake checkpoint format {data.get('format')!r}")
        if (data.get("model_id"), data.get("revision")) != (self.model_id, self.revision):
            raise NoemaError(
                f"checkpoint belongs to {data.get('model_id')!r}@{data.get('revision')!r}, "
                f"not {self.model_id!r}@{self.revision!r}")
        states = [[float(v) for v in row] for row in data["states"]]
        tokens = [int(t) for t in data["tokens"]]
        if len(states) != len(tokens):
            raise NoemaError(
                f"checkpoint has {len(states)} states and {len(tokens)} tokens")
        position = int(data["position"])
        if position != len(states):
            raise NoemaError(
                f"checkpoint claims {position} positions but holds {len(states)}")
        if expect_position is not None and position != int(expect_position):
            raise NoemaError(
                f"checkpoint covers {position} positions, expected {expect_position}")
        if (expect_config_hash is not None
                and data.get("frozen_config_hash") != expect_config_hash):
            raise NoemaError("checkpoint config hash differs")
        if (expect_context_digest is not None
                and data.get("context_digest") != expect_context_digest):
            raise NoemaError("checkpoint context digest differs")
        return FakeCache(states=states, tokens=tokens,
                         frozen_config_hash=data.get("frozen_config_hash"),
                         prompt_len=int(data.get("prompt_len", 0)),
                         digests=dict(data.get("digests") or {}))

    # -- tokenization ---------------------------------------------------------
    def encode(self, text: str) -> list[int]:
        """Byte-wise, deterministic and *lossless*: each UTF-8 byte b becomes id b+2.

        Id 1 is reserved for the empty string so that an empty prompt is still one token
        (which is what real tokenizers do) without breaking the inverse.
        """
        raw = text.encode()
        return [b + 2 for b in raw] or [1]

    def decode(self, ids: list[int]) -> str:
        """Exact inverse of `encode`, and total over any id the model can emit.

        Generated ids are not necessarily byte ids (a model picks from the whole vocab), so
        ids that do not map to a byte are rendered as a U+FFFD placeholder rather than
        raising. `decode(encode(s)) == s` still holds exactly for real text, which is all
        I-2 needs.
        """
        out = bytearray()
        for i in ids:
            if i == 1:
                continue
            if 2 <= i < 258:
                out.append(i - 2)
            else:
                out.extend("\ufffd".encode())
        return out.decode(errors="replace")

    # -- forward --------------------------------------------------------------
    def _hidden_at(
        self,
        token_id: int,
        position: int,
        prompt_len: int,
        specs: tuple[InterventionSpec, ...],
        tokens: list[int] | None = None,
    ) -> list[float]:
        """One position's hidden state.

        Three terms, all deterministic:

        * the token itself,
        * a *history* term keyed on the running token sum and the position, so the map is not
          a function of the last token alone (which collapses to a fixed point within a few
          steps — observed during development and the reason this term exists), and
        * the intervention directions.

        This is not attention and not a language model. It is a small dynamical system with
        the same *interface* as a transformer, which is what the rest of NOEMA needs in order
        to be built and tested without a GPU.
        """
        history_sum = (sum(tokens) if tokens else 0) % 9973
        base = []
        for i in range(self.hidden):
            base.append(
                0.50 * token_vector(token_id, self.hidden)[i]
                + 0.50 * _hash_float("mix", position, history_sum, i)
            )

        if self.forgets_interventions:
            return base
        for spec in specs:
            if spec.target.stream is Stream.LOGITS:
                continue
            start, end = spec.target.positions.resolve(prompt_len, position + 1)
            if not (start <= position < end):
                continue
            step = max(0, position - prompt_len)
            alpha = spec.alpha_for_step(step)
            if alpha == 0.0:
                continue
            direction = intervention_vector(spec, self.hidden)
            # residual-stream addition: the mechanism we claim, nothing else
            # `strict=True`: the direction is built over the same hidden width as `base`,
            # so an unequal length is a bug, not a truncation to absorb silently.
            base = [b + alpha * d for b, d in zip(base, direction, strict=True)]
        return base

    # Printable characters the stub prefers, purely so its output is legible on screen.
    # This is a rendering convenience of the stub, not a claim about language models.
    READABLE = b"etaoinshrdlucmfwypvbgkjqxz .,\n"

    def _logits(self, hidden: list[float], specs: tuple[InterventionSpec, ...]) -> list[float]:
        # A fixed linear read-out; deterministic and sensitive to every coordinate.
        scale = 1.0 + 0.06 * len(hidden)     # keeps larger steered states from dominating
        logits = [sum(h * _hash_float("out", j, i) for i, h in enumerate(hidden)) / scale
                  for j in range(self.vocab)]
        for byte in self.READABLE:
            logits[byte + 2] += 6.0
        for spec in specs:
            if spec.target.stream is not Stream.LOGITS:
                continue
            # logit_bias: a token ban is a large negative alpha on the target token
            bias = spec.alpha if spec.alpha else 10.0
            target = int(spec.provenance.extraction_layer or 0)
            logits[target % self.vocab] -= bias
        return logits

    def _pick(self, logits: list[float], temperature: float, seed: int | None) -> int:
        if temperature == 0.0:
            return max(range(len(logits)), key=lambda j: (logits[j], -j))
        # Deterministic pseudo-sampling: no RNG, so tests never flake.
        weights = [pow(2.718281828, (lg - max(logits)) / temperature) for lg in logits]
        total = sum(weights)
        r = (abs(_hash_float("sample", seed, len(logits), total)) * 0.5 + 0.5) * total
        acc = 0.0
        for j, w in enumerate(weights):
            acc += w
            if acc >= r:
                return j
        return len(weights) - 1

    # -- generation -----------------------------------------------------------
    def prefill(
        self,
        prompt_ids: list[int],
        config: Config,
        *,
        reuse: FakeCache | None = None,
        reuse_from: int = 0,
    ) -> FakeCache:
        """Build a cache for the prompt, optionally reusing a compatible prefix."""
        specs = config.interventions
        cache = FakeCache(prompt_len=len(prompt_ids), frozen_config_hash=config.config_hash)

        if reuse is not None and reuse_from > 0:
            _assert_reusable(reuse, config, reuse_from, self)
            if self.cache_mode_decayed or self.contract_violation:
                raise CacheInvalidated(
                    "cache was built under a different configuration",
                    frozen=reuse.frozen_config_hash, requested=config.config_hash)
            cache.states = [list(s) for s in reuse.states[:reuse_from]]
            cache.tokens = list(reuse.tokens[:reuse_from])

        for position in range(len(cache.states), len(prompt_ids)):
            cache.tokens.append(prompt_ids[position])
            cache.states.append(
                self._hidden_at(prompt_ids[position], position, len(prompt_ids), specs,
                                cache.tokens))
        return cache

    def generate(
        self,
        prompt_ids: list[int],
        config: Config,
        *,
        max_new_tokens: int = 40,
        cache: FakeCache | None = None,
        on_token: Any = None,
    ) -> tuple[list[int], FakeCache, list[StepResult]]:
        """Token-by-token generation from a cache. Deterministic given the inputs."""
        cache = cache.clone() if cache is not None else self.prefill(prompt_ids, config)
        prompt_len = cache.prompt_len
        generated: list[int] = []
        steps: list[StepResult] = []
        specs = config.interventions

        for step in range(max_new_tokens):
            position = prompt_len + len(generated) - 1
            if position < 0:
                position = 0
            # Decode from the last position's state, which already carries interventions.
            hidden = cache.states[position] if cache.length > position else \
                self._hidden_at(1, position, prompt_len, specs, cache.tokens)

            logits = self._logits(hidden, specs)
            token = self._pick(logits, config.temperature, config.seed)
            ordered = sorted(logits, reverse=True)
            margin = ordered[0] - ordered[1] if len(ordered) > 1 else 0.0

            applied = []
            for spec in specs:
                for layer in spec.target.layers:
                    applied.append((layer, spec.target.stream.value, spec.alpha_for_step(step)))

            generated.append(token)
            new_position = prompt_len + len(generated) - 1
            cache.tokens.append(token)
            cache.states.append(
                self._hidden_at(token, new_position, prompt_len, specs, cache.tokens))
            steps.append(StepResult(step=step, token_id=token, top1_margin=margin,
                                    alpha_applied=tuple(applied), from_cache=False))
            if on_token is not None:
                on_token(len(generated) - 1, token)

        return generated, cache, steps


def _digest_tokens(tokens: list[int]) -> str:
    """Digest of a token sequence. The fake's own record of what its states cover."""
    text = ",".join(str(int(t)) for t in tokens)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:32]


def _assert_reusable(cache: FakeCache, config: Config, reuse_from: int, model: FakeModel) -> None:
    """The guard the real adapter must also carry: refuse to reuse KV built under a
    different configuration. Present here so the *guard* can be tested against an adapter
    that is trying to violate it."""
    if cache.frozen_config_hash is not None and cache.frozen_config_hash != config.config_hash:
        raise CacheInvalidated(
            "refusing to reuse a cache built under a different configuration",
            frozen=cache.frozen_config_hash, requested=config.config_hash)
    if reuse_from > cache.length:
        raise CacheInvalidated(
            f"cannot reuse {reuse_from} tokens from a cache of {cache.length}")


# --------------------------------------------------------------------------- #
# Convenience: the adapter must be able to refuse what it cannot do
# --------------------------------------------------------------------------- #
def require_supported(model: FakeModel, specs: tuple[InterventionSpec, ...]) -> None:
    caps = model.capabilities()
    for spec in specs:
        if spec.kind.value not in caps["supported_kinds"]:
            raise CapabilityUnsupported(f"kind {spec.kind.value}", model=model.model_id)
        if spec.target.stream.value not in caps["supported_streams"]:
            raise CapabilityUnsupported(
                f"stream {spec.target.stream.value} is not supported by "
                f"{model.model_id}", model=model.model_id)
