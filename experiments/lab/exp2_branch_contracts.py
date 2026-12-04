"""Experiment 2 — KV cache correctness for branching.

This is the experiment that decides whether NOEMA's branching can be cheap or
must sometimes be expensive, and where the product must tell the truth to users.

All runs are greedy, so any difference between paths is causal, not sampling.
"""
from __future__ import annotations

import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(__file__))
from generation_core import StreamState, decode_steps, prefill, text_of
from hooks import contrastive_steering_vector, gpt2_blocks

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
os.makedirs(OUT, exist_ok=True)
MODEL = "gpt2"
PROMPT = "The main reason a civilisation collapses is"
K = 12          # tokens generated before the fork
N = 10          # tokens generated after the fork
LAYER = 8

from transformers import AutoModelForCausalLM, AutoTokenizer

torch.manual_seed(0)
tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
model.eval()
blocks = gpt2_blocks(model)

pos = [f"The civilisation faces {w}." for w in
       ["collapse", "catastrophe", "decline", "ruin", "extinction", "decay"]]
neg = [f"The civilisation faces {w}." for w in
       ["stability", "continuity", "renewal", "prosperity", "growth", "resilience"]]
v = contrastive_steering_vector(model, tok, pos, neg, LAYER, layer_path=gpt2_blocks)

res = {"model": MODEL, "prompt": PROMPT, "K_prefork": K, "N_postfork": N,
       "decoding": "greedy", "layer": LAYER, "contracts": {}}


def toks(s):
    return [int(t) for t in s.ids[0, s.prompt_len:]]


# --------------------------------------------------------------------------- #
# Reference paths
# --------------------------------------------------------------------------- #
clean = decode_steps(model, prefill(model, tok, PROMPT), K + N)
res["reference_clean"] = text_of(tok, clean)

st = prefill(model, tok, PROMPT)
st = decode_steps(model, st, K + N, blocks=blocks, vector=v, layer=LAYER,
                  alpha_by_step={"default": 8.0})
res["reference_steady_alpha8"] = text_of(tok, st)

st = prefill(model, tok, PROMPT)
st = decode_steps(model, st, K, blocks=blocks, vector=v, layer=LAYER,
                  alpha_by_step={"default": 8.0})
st = decode_steps(model, st, N, blocks=blocks, vector=v, layer=LAYER,
                  alpha_by_step={"default": 0.0})
res["reference_prefix_alpha8_then_0"] = text_of(tok, st)
res["reference_prefix_alpha8_then_0_tokens"] = toks(st)

# --------------------------------------------------------------------------- #
# CONTRACT A — fork, change only the future.
# Cached path vs from-scratch path must MATCH (cache reuse is sound).
# --------------------------------------------------------------------------- #
pre = prefill(model, tok, PROMPT)
pre = decode_steps(model, pre, K, blocks=blocks, vector=v, layer=LAYER,
                   alpha_by_step={"default": 8.0})
fork_A = pre.clone()
fork_A = decode_steps(model, fork_A, N, blocks=blocks, vector=v, layer=LAYER,
                      alpha_by_step={"default": 0.0})
cached_A = toks(fork_A)

scratch_A = decode_steps(model, prefill(model, tok, PROMPT), K, blocks=blocks,
                         vector=v, layer=LAYER, alpha_by_step={"default": 8.0})
scratch_A = decode_steps(model, scratch_A, N, blocks=blocks, vector=v, layer=LAYER,
                         alpha_by_step={"default": 0.0})
scratch_A_toks = toks(scratch_A)

res["contracts"]["A_fork_future_only_change"] = {
    "claim": "changing an intervention that only applies after the fork point "
             "may reuse the KV cache",
    "cached_tokens": cached_A, "recompute_tokens": scratch_A_toks,
    "match": cached_A == scratch_A_toks,
    "text": text_of(tok, fork_A),
}

# --------------------------------------------------------------------------- #
# CONTRACT B — fork, retroactive change to an earlier intervention.
# Cached (naive) path vs recompute must DIFFER; recompute is the correct one.
# --------------------------------------------------------------------------- #
fork_B = pre.clone()
fork_B = decode_steps(model, fork_B, N, blocks=blocks, vector=v, layer=LAYER,
                      alpha_by_step={"default": 0.0})
cached_B = toks(fork_B)

# Correct: the first K tokens were produced under alpha=8, and that intervention
# altered the residual stream. Under the *new* configuration (alpha=0 from the
# start) those tokens must be regenerated. We replay from the prompt.
recompute_B = decode_steps(model, prefill(model, tok, PROMPT), K,
                           blocks=blocks, vector=v, layer=LAYER,
                           alpha_by_step={"default": 0.0})
recompute_B = decode_steps(model, recompute_B, N, blocks=blocks, vector=v,
                           layer=LAYER, alpha_by_step={"default": 0.0})
recompute_B_toks = toks(recompute_B)
res["contracts"]["B_fork_retroactive_change"] = {
    "claim": "if the edit changes an intervention that was active while cached "
             "tokens were produced, the cache is INVALID and the prefix must be "
             "recomputed",
    "cached_tokens_naively_reused": cached_B,
    "recompute_tokens": recompute_B_toks,
    "cached_equals_recompute": cached_B == recompute_B_toks,
    "cache_reuse_is_WRONG_here": cached_B != recompute_B_toks,
    "text_recomputed": text_of(tok, recompute_B),
}

# --------------------------------------------------------------------------- #
# CONTRACT C — intervention applied to a *targeted span* only.
# Shows why span restoration matters: reusing a cache whose span differs
# silently changes meaning.
# --------------------------------------------------------------------------- #
from hooks import SteeringController, SteeringSpec

span_st = prefill(model, tok, PROMPT)
ctrl = SteeringController([SteeringSpec(layer=LAYER, vector=v, alpha=12.0,
                                        positions="last")])
ctrl.attach(blocks, prompt_len=span_st.ids.shape[1])
try:
    with torch.no_grad():
        o = model(input_ids=span_st.ids, use_cache=True)
    last_token_only = o.logits[:, -1, :].argmax(-1).item()
finally:
    ctrl.detach()

allpos_st = prefill(model, tok, PROMPT)
ctrl2 = SteeringController([SteeringSpec(layer=LAYER, vector=v, alpha=12.0,
                                         positions="all")])
ctrl2.attach(blocks, prompt_len=allpos_st.ids.shape[1])
try:
    with torch.no_grad():
        o2 = model(input_ids=allpos_st.ids, use_cache=True)
    all_token = o2.logits[:, -1, :].argmax(-1).item()
finally:
    ctrl2.detach()

with torch.no_grad():
    clean_next = model(input_ids=prefill(model, tok, PROMPT).ids).logits[:, -1, :].argmax(-1).item()

res["contracts"]["C_position_scope_matters"] = {
    "claim": "the same vector and strength at the same layer produce different "
             "next-token outcomes depending on which positions receive it",
    "clean_next_token": tok.decode([clean_next]),
    "steered_last_position_only": tok.decode([last_token_only]),
    "steered_all_positions": tok.decode([all_token]),
    "same_next_token": last_token_only == all_token,
    "decode_step_note": "in KV-cached decoding the prompt is processed once; a "
                        "positions='prompt' spec is therefore only applied at "
                        "prefill, which is a silent no-op if the implementation "
                        "assumes it runs every step",
}

# --------------------------------------------------------------------------- #
# Cost accounting: what does each branch actually cost?
# --------------------------------------------------------------------------- #
import time

def timed(fn, reps=3):
    ts = []
    for _ in range(reps):
        t0 = time.time(); fn(); ts.append(time.time() - t0)
    return round(sum(ts) / len(ts), 3)

t_prefill = timed(lambda: prefill(model, tok, PROMPT))
def full_regen():
    s = prefill(model, tok, PROMPT)
    decode_steps(model, s, K + N, blocks=blocks, vector=v, layer=LAYER,
                 alpha_by_step={"default": 8.0})
t_full = timed(full_regen, reps=2)
pre_cached = decode_steps(model, prefill(model, tok, PROMPT), K, blocks=blocks,
                          vector=v, layer=LAYER, alpha_by_step={"default": 8.0})
def fork_reuse():
    f = pre_cached.clone()
    decode_steps(model, f, N, blocks=blocks, vector=v, layer=LAYER,
                 alpha_by_step={"default": 0.0})
t_fork = timed(fork_reuse)

res["cost"] = {
    "prefill_s": t_prefill, "full_regen_s": t_full, "cached_fork_s": t_fork,
    "speedup_cache_reuse": round(t_full / t_fork, 1) if t_fork else None,
    "note": "CPU, seq<=32, GPT-2 small. Illustrates the ratio, not production "
            "numbers; on batched GPU serving the ratio changes completely.",
}

path = os.path.join(OUT, "exp2_branch_contracts.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print(json.dumps({k: v for k, v in res["contracts"].items()}, indent=2))
print("COST", res["cost"])
print("WROTE", path)
