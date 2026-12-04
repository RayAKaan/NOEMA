"""NOEMA feasibility lab — real intervention primitives on HF transformers.

Nothing here is a mock. Each mechanism is applied at a genuine point in the
forward pass, and the point is named precisely (see INFERENCE_CONTROL_SPEC.md).

Verified mechanisms implemented here
------------------------------------
1. Residual-stream steering (activation addition): forward_pre_hook on a decoder
   block writes h' = h + alpha * v to the residual stream entering that block.
2. Attention-score intervention (pre-softmax bias): replaces the registered
   "eager" attention function with one that adds a per-(query,key) bias to the
   pre-softmax scores. This is *not* steering and *not* a prompt change.
3. Attention capture (post-softmax probabilities): same wrapped function records
   the softmax distributions, so capture and intervention share one code path.
4. Logit-space intervention: a HF LogitsProcessor adding a bias vector to the
   next-token logits. Distinct from 1 and 2.

Honest notes
------------
* Attention bias is applied identically to every decode step in a run unless a
  schedule is supplied. Schedules are evaluated per step (see AttnBiasSchedule).
* All interventions here are "static within a forward pass", except the logit
  processor which is inherently per-step. Dynamic (mid-generation) steering is
  implemented at the *step* level in the dynamic steering experiment.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field

import torch


# --------------------------------------------------------------------------- #
# 1. Residual-stream steering
# --------------------------------------------------------------------------- #
@dataclass
class SteeringSpec:
    """A single residual-stream intervention: h' = h + alpha * v at layer L."""
    layer: int
    vector: torch.Tensor          # shape (d_model,), unit-normalised
    alpha: float
    positions: str = "all"        # "all" | "last" | "prompt" | "generated"


class SteeringController:
    """Applies residual-stream steering to named decoder blocks.

    One controller can hold several specs (multi-layer steering). Strength can
    be mutated between decode steps (this is what makes live steering possible
    without re-tokenising anything).
    """

    def __init__(self, specs: list[SteeringSpec]):
        self.specs = list(specs)
        self.handles: list = []
        self.fire_count = 0
        self.applied_delta_norm: list[float] = []

    def _make_hook(self, spec: SteeringSpec, prompt_len: int):
        """Forward pre-hook on a decoder block: read and rewrite the residual
        stream *entering* the block.

        Contract note (learned the hard way): a pre-hook registered with
        with_kwargs=True must return None or (new_args: tuple, new_kwargs: dict).
        Returning a bare tuple raises RuntimeError. We therefore resolve where
        hidden_states lives and return the matching pair.
        """
        def hook(_module, args, kwargs):
            in_kwargs = "hidden_states" in kwargs
            hs = kwargs.get("hidden_states") if in_kwargs else (args[0] if args else None)
            if hs is None:
                return None
            if isinstance(hs, tuple):
                hs = hs[0]
            delta = spec.alpha * spec.vector.to(device=hs.device, dtype=hs.dtype)
            sel = torch.zeros(hs.shape[1], dtype=torch.bool, device=hs.device)
            if spec.positions == "all":
                sel[:] = True
            elif spec.positions == "last":
                sel[-1] = True
            elif spec.positions == "prompt":
                sel[:prompt_len] = True
            elif spec.positions == "generated":
                sel[prompt_len:] = True
            new = hs.clone()
            new[:, sel, :] = new[:, sel, :] + delta
            self.fire_count += 1
            self.applied_delta_norm.append(float(delta.norm()))
            if in_kwargs:
                kwargs = dict(kwargs)
                kwargs["hidden_states"] = new
                return args, kwargs
            return (new,) + tuple(args[1:]), kwargs
        return hook

    def attach(self, blocks: list, prompt_len: int):
        for spec in self.specs:
            self.handles.append(
                blocks[spec.layer].register_forward_pre_hook(
                    self._make_hook(spec, prompt_len), with_kwargs=True
                )
            )
        return self

    def set_alpha(self, layer: int, alpha: float):
        for s in self.specs:
            if s.layer == layer:
                s.alpha = alpha

    def detach(self):
        for h in self.handles:
            h.remove()
        self.handles = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.detach()
        return False


# --------------------------------------------------------------------------- #
# 2/3. Attention intervention + capture via the pluggable attention interface
# --------------------------------------------------------------------------- #
@dataclass
class AttnBiasSpec:
    """Add `bias` to pre-softmax scores.

    key_span: (start, end) token indices in the key axis, or None for all keys.
    heads:    list of head indices, or None for all heads.
    """
    bias: float
    key_span: tuple[int, int] | None = None
    heads: list[int] | None = None


@dataclass
class AttentionTap:
    """Global attention backend that can bias scores and record probabilities.

    Attach once per process; configure per-run with `configure()`.
    """
    biases: list[AttnBiasSpec] = field(default_factory=list)
    capture: bool = False
    captured: dict = field(default_factory=dict)
    _orig: object = None
    _installed: bool = False

    def configure(self, biases=None, capture: bool = False):
        self.biases = biases or []
        self.capture = capture
        if capture:
            self.captured = {}

    def _forward(self, module, query, key, value, attention_mask,
                 scaling=None, dropout=0.0, **kwargs):
        if scaling is None:
            scaling = query.size(-1) ** -0.5
        scores = torch.matmul(query, key.transpose(-1, -2)) * scaling
        if attention_mask is not None:
            scores = scores + attention_mask

        if self.biases:
            for spec in self.biases:
                add = torch.zeros_like(scores)
                if spec.key_span is None:
                    add += spec.bias
                else:
                    s, e = spec.key_span
                    add[..., s:e] += spec.bias
                if spec.heads is not None:
                    mask = torch.zeros_like(scores)
                    mask[:, spec.heads, :, :] = 1.0
                    add = add * mask
                scores = scores + add

        probs = torch.nn.functional.softmax(scores, dim=-1)
        probs = probs.type(value.dtype)
        probs = torch.nn.functional.dropout(probs, p=dropout, training=module.training)
        out = torch.matmul(probs, value).transpose(1, 2)

        if self.capture:
            key_name = f"L{getattr(module, 'layer_idx', -1)}"
            self.captured.setdefault(key_name, []).append(probs.detach().float().cpu())
        return out, probs

    def install(self):
        """Swap the process-global 'eager' attention implementation.

        Findings (measured, probe_attn_cache.py), all of which bite an
        intervention layer that naively patches and restores:
        1. 'eager' is NOT in AttentionInterface._global_mapping by default. Model
           code passes eager_attention_forward as the get_interface *default*.
           So get("eager") is None before installation.
        2. register() writes to the CLASS-LEVEL _global_mapping, while
           MutableMapping.pop() -> __delitem__ only touches the per-instance
           _local_mapping. So `register('eager', None)` breaks every later
           forward pass, and `pop('eager')` raises KeyError after a register.
           Correct restore therefore edits the class dict directly.
        3. The patch is process-global, not request-scoped. A multi-tenant
           runtime must dispatch inside the wrapper on request context, or hold
           one model instance per intervention regime. Constraint recorded for
           the Runtime Adapter Layer.
        """
        from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS
        if not self._installed:
            gmap = type(ALL_ATTENTION_FUNCTIONS)._global_mapping
            self._key_was_present = "eager" in gmap
            self._orig = gmap.get("eager")
            ALL_ATTENTION_FUNCTIONS.register("eager", self._forward)
            self._installed = True
        return self

    def uninstall(self):
        from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS
        if not self._installed:
            return
        gmap = type(ALL_ATTENTION_FUNCTIONS)._global_mapping
        if getattr(self, "_key_was_present", False) and self._orig is not None:
            gmap["eager"] = self._orig
        else:
            gmap.pop("eager", None)
        ALL_ATTENTION_FUNCTIONS._local_mapping.pop("eager", None)
        self._installed = False


@contextlib.contextmanager
def attention_tap(tap: AttentionTap):
    tap.install()
    try:
        yield tap
    finally:
        tap.uninstall()


# --------------------------------------------------------------------------- #
# 4. Logit-space intervention
# --------------------------------------------------------------------------- #
class LogitBias:
    """HF-style logits processor: z' = z + delta_z."""
    def __init__(self, bias: torch.Tensor, active_steps: tuple[int, int] | None = None):
        self.bias = bias
        self.active_steps = active_steps
        self.step = 0

    def __call__(self, input_ids, scores):
        s = self.step
        self.step += 1
        if self.active_steps is not None:
            lo, hi = self.active_steps
            if not (lo <= s < hi):
                return scores
        return scores + self.bias.to(scores.device, scores.dtype)


# --------------------------------------------------------------------------- #
# Steering-vector construction (contrastive activation addition, real)
# --------------------------------------------------------------------------- #
@torch.no_grad()
def contrastive_steering_vector(model, tok, pos_prompts, neg_prompts, layer,
                               layer_path=None, normalize=True):
    """v = mean_i( h_i(pos) - h_i(neg) ) at `layer`, last token position.

    Reads the residual stream *entering* the block (forward_pre_hook), which is
    the same location SteeringController writes to, so extraction and
    application are consistent. This matters: a mismatch here produces a vector
    that looks fine numerically but steers the wrong subspace.
    """
    assert len(pos_prompts) == len(neg_prompts)
    block = layer_path(model)[layer]
    captured = []

    def grab(_m, args, kwargs):
        hs = kwargs.get("hidden_states", args[0] if args else None)
        if isinstance(hs, tuple):
            hs = hs[0]
        captured.append(hs[0, -1, :].detach().float().clone())
        return None

    h = block.register_forward_pre_hook(grab, with_kwargs=True)
    try:
        for p, n in zip(pos_prompts, neg_prompts):
            for text in (p, n):
                ids = tok(text, return_tensors="pt").input_ids
                model(input_ids=ids)
    finally:
        h.remove()

    pos = torch.stack(captured[0::2])
    neg = torch.stack(captured[1::2])
    v = (pos - neg).mean(0)
    if normalize:
        v = v / v.norm()
    return v


def gpt2_blocks(model):
    return model.transformer.h


def chat_blocks(model):
    """Qwen2/Llama-family decoder block list."""
    return model.model.layers
