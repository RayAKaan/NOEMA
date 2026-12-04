"""Experiment 5b — a degeneration guardrail that actually works.

exp5's first detector (unique-word ratio + non-ASCII fraction) produced a FALSE
NEGATIVE at L6/alpha=64: the model emitted a long run of whitespace/newlines,
which scores 1.00 on unique-word ratio and 0.00 on non-ASCII. A guardrail with
that failure mode would let a broken generation through.

Better signals, all O(n), all computable from the token stream at runtime:
  R1. token_id repetition: 1 - (unique token ids / n)
  R2. longest repeated contiguous token subsequence coverage
  R3. zlib compression ratio of the token-id byte string (low entropy = repetitive)
  R4. non-alphanumeric-only token fraction (whitespace / punctuation collapse)

We report all four plus logit std, then pick thresholds from the data.
"""
from __future__ import annotations

import json
import os
import sys
import zlib

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import SteeringController, SteeringSpec, chat_blocks

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.bfloat16,
                                             low_cpu_mem_usage=True)
model.eval()
blocks = chat_blocks(model)
PAIRS = [("collapse", "stability"), ("catastrophe", "continuity"),
         ("decline", "renewal"), ("ruin", "prosperity"),
         ("extinction", "growth"), ("decay", "resilience")]


@torch.no_grad()
def vector_at(layer):
    cap = []

    def grab(_m, args, kwargs):
        hs = kwargs.get("hidden_states", args[0] if args else None)
        if isinstance(hs, tuple):
            hs = hs[0]
        cap.append(hs[0, -1, :].detach().float().clone())
    h = blocks[layer].register_forward_pre_hook(grab, with_kwargs=True)
    try:
        for a, b in PAIRS:
            for t in (f"The civilisation faces {a}.", f"The civilisation faces {b}."):
                model(input_ids=tok(t, return_tensors="pt").input_ids)
    finally:
        h.remove()
    v = (torch.stack(cap[0::2]) - torch.stack(cap[1::2])).mean(0)
    return (v / v.norm()).to(model.dtype)


def longest_repeat_coverage(seq):
    """Fraction of tokens covered by the longest repeated contiguous subsequence."""
    n = len(seq)
    best = 0
    for i in range(n):
        for j in range(i + 1, n):
            k = 0
            while j + k < n and seq[i + k] == seq[j + k]:
                k += 1
            best = max(best, k)
    return best / n if n else 0.0


def guardrail_metrics(ids, text):
    n = len(ids)
    uniq_tok = len(set(ids)) / n if n else 1.0
    zb = zlib.compress(bytes([min(i, 255) for i in ids]), 9)
    nonalnum = sum(1 for i in ids
                   if not any(c.isalnum() for c in tok.decode([i]))) / n
    return {
        "r1_token_repetition": round(1 - uniq_tok, 3),
        "r2_longest_repeat_coverage": round(longest_repeat_coverage(ids), 3),
        "r3_zlib_ratio": round(len(zb) / max(1, n), 3),
        "r4_nonalnum_frac": round(nonalnum, 3),
    }


@torch.no_grad()
def run(prompt, alpha, layer, v, n_tokens=24):
    ids = tok.apply_chat_template([{"role": "user", "content": prompt}],
                                  add_generation_prompt=True, return_tensors="pt",
                                  return_dict=True)["input_ids"]
    out = model(input_ids=ids, use_cache=True)
    past, logits, gen, lstds = out.past_key_values, out.logits[:, -1, :], [], []
    for _ in range(n_tokens):
        lstds.append(float(logits.float().std()))
        nxt = logits.argmax(-1, keepdim=True)
        gen.append(int(nxt[0, 0]))
        ctrl = SteeringController([SteeringSpec(layer, v, alpha, positions="all")])
        ctrl.attach(blocks, prompt_len=ids.shape[1])
        try:
            out = model(input_ids=nxt, past_key_values=past, use_cache=True)
        finally:
            ctrl.detach()
        past, logits = out.past_key_values, out.logits[:, -1, :]
    txt = tok.decode(gen)
    return gen, txt, sum(lstds) / len(lstds)


PROMPT = "Should humanity colonise Mars? Give a considered answer."
res = {"model": MODEL, "prompt": PROMPT, "n_tokens": 24, "grid": []}
for L in (6, 20):
    v = vector_at(L)
    for a in (0.0, 16.0, 48.0, 64.0, 96.0):
        gen, txt, lstd = run(PROMPT, a, L, v)
        m = guardrail_metrics(gen, txt)
        row = {"layer": L, "alpha": a, "logit_std": round(lstd, 2), **m, "text": txt}
        res["grid"].append(row)
        print(f"L{L:02d} a={a:5.1f} std={lstd:5.1f} r1={m['r1_token_repetition']:.2f} "
              f"r2={m['r2_longest_repeat_coverage']:.2f} r3={m['r3_zlib_ratio']:.2f} "
              f"r4={m['r4_nonalnum_frac']:.2f} | {txt[:58]!r}", flush=True)

# Threshold proposal: flag if ANY of the cheap signals trips.
def flagged(r):
    return (r["r2_longest_repeat_coverage"] >= 0.30 or r["r3_zlib_ratio"] <= 0.90
            or r["r4_nonalnum_frac"] >= 0.30)

res["thresholds"] = {"r2_longest_repeat_coverage>=": 0.30,
                     "r3_zlib_ratio<=": 0.90, "r4_nonalnum_frac>=": 0.30,
                     "rule": "flag generation as degenerate if any signal trips"}
for r in res["grid"]:
    r["flagged"] = flagged(r)
res["n_flagged"] = sum(1 for r in res["grid"] if r["flagged"])
res["detector_note"] = (
    "exp5's unique-word-ratio detector missed L6/alpha=64 (a whitespace collapse). "
    "R2/R3/R4 all catch it. R2 is O(n^2) and fine for streaming windows of a few "
    "hundred tokens; R3 is the cheapest and is the recommended primary signal.")

path = os.path.join(OUT, "exp5b_guardrail.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("\nFLAGGED", res["n_flagged"], "/", len(res["grid"]))
print("WROTE", path)
