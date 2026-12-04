"""NOEMA feasibility lab — a manual decoding loop that can pause, fork and
re-steer. This is a throwaway prototype of the Generation Coordinator, written
to answer one question with evidence:

    Which mid-generation edits may reuse the KV cache, and which must recompute?

The three branch contracts tested in exp2_branch_contracts.py are:

  A. Fork, no retroactive change            -> must equal from-scratch generation
  B. Fork, retroactive change to an earlier intervention
                                            -> must equal recompute-from-prefix,
                                               and MUST NOT equal the cached path
  C. Fork, change effective only after the fork point
                                            -> cache reuse is sound

Nothing here is inferred; exp2 measures each claim.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

import torch

from hooks import SteeringController, SteeringSpec


@dataclass
class StreamState:
    """Minimal stand-in for a Reality's execution state."""
    ids: torch.Tensor                     # (1, T) all tokens so far
    past: object | None = None            # DynamicCache or None
    prompt_len: int = 0
    step: int = 0
    logits: torch.Tensor | None = None
    tokens: list = field(default_factory=list)

    def clone(self):
        return StreamState(ids=self.ids.clone(),
                           past=copy.deepcopy(self.past),
                           prompt_len=self.prompt_len,
                           step=self.step,
                           logits=None if self.logits is None else self.logits.clone(),
                           tokens=list(self.tokens))

    def truncate_to(self, n_tokens: int):
        """Keep the first n_tokens tokens; drop KV entries beyond that.

        This is the operation a "branch from the middle" needs. It is only sound
        when nothing that produced tokens < n_tokens changes.
        """
        keep = self.ids[:, :n_tokens].clone()
        if self.past is not None and hasattr(self.past, "crop"):
            self.past.crop(n_tokens)
        self.ids = keep
        self.tokens = self.tokens[: max(0, n_tokens - self.prompt_len)]
        self.step = max(0, n_tokens - self.prompt_len)
        return self


@torch.no_grad()
def prefill(model, tok, prompt: str) -> StreamState:
    ids = tok(prompt, return_tensors="pt").input_ids
    out = model(input_ids=ids, use_cache=True)
    st = StreamState(ids=ids, past=out.past_key_values, prompt_len=ids.shape[1])
    st.logits = out.logits[:, -1, :]
    return st


@torch.no_grad()
def decode_steps(model, state: StreamState, n: int, blocks=None,
                 alpha_by_step: dict | None = None, vector=None, layer=None,
                 greedy: bool = True, temperature: float = 1.0,
                 seed: int | None = None, record=None) -> StreamState:
    """Advance `state` by n tokens. Mutates and returns it.

    alpha_by_step: {step_index_within_this_call: alpha}. Allows the steering
    strength to change *between* decode steps without re-prefilling — this is
    what "live steering" actually means mechanically.
    """
    if seed is not None:
        torch.manual_seed(seed)
    for i in range(n):
        alpha = None
        if alpha_by_step is not None:
            alpha = alpha_by_step.get(i, alpha_by_step.get("default"))
        ctrl = None
        if alpha is not None and vector is not None and blocks is not None:
            ctrl = SteeringController(
                [SteeringSpec(layer=layer, vector=vector, alpha=alpha,
                              positions="all")])
            ctrl.attach(blocks, prompt_len=state.ids.shape[1])
        try:
            out = model(input_ids=state.ids[:, -1:], past_key_values=state.past,
                        use_cache=True)
        finally:
            if ctrl is not None:
                ctrl.detach()
        state.past = out.past_key_values
        logits = out.logits[:, -1, :]
        if greedy:
            nxt = logits.argmax(-1, keepdim=True)
        else:
            probs = torch.softmax(logits / temperature, -1)
            nxt = torch.multinomial(probs, 1)
        if record is not None:
            record.append({"step": state.step, "logits": logits.clone(),
                           "alpha": alpha, "tok": int(nxt[0, 0])})
        state.ids = torch.cat([state.ids, nxt], dim=1)
        state.tokens.append(int(nxt[0, 0]))
        state.logits = logits
        state.step += 1
    return state


def text_of(tok, state: StreamState) -> str:
    return tok.decode(state.ids[0, state.prompt_len:])
