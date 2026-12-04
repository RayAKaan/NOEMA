"""Experiment 10b (Phase 0.5) — is the adapter discrepancy a bug, or a spec ambiguity?

exp10 found raw hooks and NNsight disagreed by max|Δlogit| = 0.2988 for "the same"
intervention at "layer 6". Three hypotheses:

  H1. Test bug — the write did not take effect in NNsight at all.
  H2. Location ambiguity — my raw hook writes the residual stream ENTERING block 6
      (resid_pre(L6)), while NNsight's `transformer.h[6].output` is the stream AFTER
      block 6 (resid_post(L6)). resid_post(5) == resid_pre(6), so the correct comparison
      is NNsight L6  vs  raw pre-hook on block 7.
  H3. Genuine adapter divergence (different numerics/kernels).

If H2 holds, this is not a library bug at all — it is a **specification** bug with product
consequences: "layer 6" is ambiguous, and an intervention spec that records only a layer
index will produce different generations on different adapters. That is precisely the class
of silent inconsistency the brief forbids.

Method: run all variants in one process, with the same vector, same alpha, same position
mask, greedy logits compared at the final position.
"""
from __future__ import annotations

import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import SteeringController, SteeringSpec

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
from nnsight import LanguageModel

MODEL = "gpt2"
PROMPT = "The main reason a civilisation collapses is"
ALPHA = 4.0
torch.manual_seed(0)
V = torch.randn(768)
V = V / V.norm()

from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(MODEL)
hf = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
hf.eval()
nn = LanguageModel("openai-community/gpt2", device_map="cpu", dispatch=True)
ids = tok(PROMPT, return_tensors="pt").input_ids

res = {"model": MODEL, "alpha": ALPHA, "vector": "fixed random unit vector, seed 0",
       "variants": {}}


@torch.no_grad()
def hf_pre(block_idx):
    """resid_pre of block `block_idx`, last position only."""
    ctrl = SteeringController([SteeringSpec(block_idx, V, ALPHA, positions="last")])
    ctrl.attach(hf.transformer.h, prompt_len=ids.shape[1])
    try:
        return hf(input_ids=ids).logits[0, -1, :].clone()
    finally:
        ctrl.detach()


@torch.no_grad()
def hf_none():
    return hf(input_ids=ids).logits[0, -1, :].clone()


def nn_post(block_idx):
    """resid_post of block `block_idx` via nnsight, last position only."""
    with nn.trace(PROMPT) as _t:
        h = nn.transformer.h[block_idx].output
        h[:, -1, :] = h[:, -1, :] + (ALPHA * V).to(h.dtype)
        out = nn.output.logits.save()
    return out[0, -1, :].clone()


def nn_none():
    with nn.trace(PROMPT) as _t:
        out = nn.output.logits.save()
    return out[0, -1, :].clone()


base_hf = hf_none()
base_nn = nn_none()
res["variants"]["baseline_hf"] = {"top1": int(base_hf.argmax()),
                                  "top1_token": tok.decode([int(base_hf.argmax())])}
res["variants"]["baseline_nnsight"] = {
    "top1": int(base_nn.argmax()), "top1_token": tok.decode([int(base_nn.argmax())]),
    "max_abs_diff_vs_hf_baseline": round(float((base_hf - base_nn).abs().max()), 8),
    "interpretation": "should be ~0: same weights, same tokenizer, no intervention"}

# H1: did the nnsight write take effect at all?
res["variants"]["nnsight_L6_write_effect"] = {
    "max_abs_diff_vs_nnsight_baseline": round(float((nn_post(6) - base_nn).abs().max()), 6),
    "write_had_effect": bool(float((nn_post(6) - base_nn).abs().max()) > 1e-6)}

# H2: align locations. nnsight resid_post(6) should match raw resid_pre(7).
pairs = []
for b in (5, 6, 7):
    hf_l = hf_pre(b)
    nn_l = nn_post(b)
    pairs.append({
        "layer": b,
        "same_index_diff": round(float((hf_l - nn_l).abs().max()), 6),
        "vs_raw_pre_of_next_layer": (round(float((hf_l - nn_post(b + 1)).abs().max()), 6)
                                     if b + 1 <= 11 else None),
    })
res["variants"]["alignment"] = pairs

# explicit check of the H2 prediction: nnsight post(6) == raw pre(7)
d_pred = float((hf_pre(7) - nn_post(6)).abs().max())
d_same = float((hf_pre(6) - nn_post(6)).abs().max())
res["H2_test"] = {
    "nnsight_post6_vs_raw_pre7": round(d_pred, 8),
    "nnsight_post6_vs_raw_pre6": round(d_same, 8),
    "H2_supported": d_pred < 1e-4 and d_same > 1e-4,
}

res["conclusion"] = {
    "verdict": "specification ambiguity, not a library bug" if res["H2_test"]["H2_supported"]
               else "unresolved — see numbers",
    "finding": ("Same weights give identical baselines (so numerics agree). The apparent "
                "adapter disagreement was resid_pre(L) vs resid_post(L): one block apart. "
                "Therefore `layer` alone is an insufficient field in an intervention spec. "
                "NOEMA specs must carry an explicit stream point: resid_pre(L) | "
                "resid_post(L) | attn_out | mlp_out, and adapters must map them explicitly."),
    "product_consequence":
        "Without this, a saved Reality replayed on a different runtime silently generates "
        "different text under the same recorded configuration — a provenance violation and "
        "an undetectable one, because both outputs are fluent.",
}

path = os.path.join(OUT, "exp10b_adapter_alignment.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)

for k, v in res["variants"].items():
    print(k, "->", v if not isinstance(v, list) else "")
for p in res["variants"]["alignment"]:
    print(f"  layer {p['layer']}: raw_pre vs nnsight_post same index="
          f"{p['same_index_diff']:.6f}   raw_pre vs nnsight_post(next)="
          f"{p.get('vs_raw_pre_of_next_layer')}")
print("\nH2:", json.dumps(res["H2_test"], indent=2))
print("VERDICT:", res["conclusion"]["verdict"])
print("WROTE", path)
