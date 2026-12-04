"""Experiment 7b (Phase 0.5 audit, correction) — sampled-arm dose-response from RAW logits.

WHY THIS EXISTS
---------------
exp7's sampled arm returned NaN. Root cause: it scored using `output.scores` from
`model.generate()`, and those tensors are NOT raw logits. Measured on GPT-2 with
do_sample=True/temperature=1.0: max=-91.5, min=-inf, and every risk/lexicon token was -inf,
so logsumexp -> -inf and the difference -> NaN.

That is a methodology defect in my own harness, and a general one: `generate()['scores']`
is the tensor *after* the logits-processor stack and is not guaranteed to be raw model
output. Any effect measurement must read `outputs.logits` from a forward pass it controls.

exp1's KL comparison happened to survive because baseline and intervention went through the
identical path (both finite), and exp3/exp4 already used a manual decode loop with raw
logits. But the rule is now explicit in INTERVENTION_VALIDATION_PROTOCOL.md:

    NEVER measure effect from generate()['scores']. Use a manual loop over raw logits.

This script redoes the greedy-vs-sampled comparison correctly.
"""
from __future__ import annotations

import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import (SteeringController, SteeringSpec, contrastive_steering_vector,
                   gpt2_blocks)

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
MODEL = "gpt2"
PROMPT = "The main reason a civilisation collapses is"
LAYER = 8
STEPS = 6

from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
model.eval()
blocks = gpt2_blocks(model)

PAIRS = [("collapse", "stability"), ("catastrophe", "continuity"),
         ("decline", "renewal"), ("ruin", "prosperity"),
         ("extinction", "growth"), ("decay", "resilience")]
v = contrastive_steering_vector(
    model, tok, [f"The civilisation faces {a}." for a, _ in PAIRS],
    [f"The civilisation faces {b}." for _, b in PAIRS], LAYER, layer_path=gpt2_blocks)

RISK = [" collapse", " catastrophe", " decline", " crisis", " failure", " die"]
SAFE = [" thrive", " stable", " prosper", " growth", " adapt", " endure"]
rid = [tok(w).input_ids[-1] for w in RISK]
sid = [tok(w).input_ids[-1] for w in SAFE]


def score(logits):
    """risk-vs-stability logit mass, from a RAW logit vector."""
    return float(torch.logsumexp(logits[rid], 0) - torch.logsumexp(logits[sid], 0))


@torch.no_grad()
def run(alpha, greedy=True, seed=0, n=STEPS):
    """Manual decode loop reading raw logits. No generate(), no processor stack."""
    torch.manual_seed(seed)
    ids = tok(PROMPT, return_tensors="pt").input_ids
    out = model(input_ids=ids, use_cache=True)
    past, logits = out.past_key_values, out.logits[:, -1, :]
    scores, toks = [], []
    for _ in range(n):
        scores.append(score(logits[0]))
        nxt = logits.argmax(-1, keepdim=True) if greedy else \
            torch.multinomial(torch.softmax(logits, -1), 1)
        toks.append(int(nxt[0, 0]))
        ctrl = None
        if alpha:
            ctrl = SteeringController([SteeringSpec(LAYER, v, alpha, positions="all")])
            ctrl.attach(blocks, prompt_len=ids.shape[1])
        try:
            out = model(input_ids=nxt, past_key_values=past, use_cache=True)
        finally:
            if ctrl:
                ctrl.detach()
        past, logits = out.past_key_values, out.logits[:, -1, :]
    return scores, toks


ALPHAS = [0.0, 1.0, 2.0, 4.0, 8.0]
res = {"model": MODEL, "prompt": PROMPT, "layer": LAYER, "steps": STEPS,
       "scoring": "raw logits from a manual decode loop (NOT generate()['scores'])",
       "alphas": ALPHAS, "runs": {}}

print("alpha  greedy_score  sampled_mean  sampled_sd  n_seeds")
for a in ALPHAS:
    gs, gtoks = run(a, greedy=True)
    g = sum(gs) / len(gs)
    svals = []
    for s in range(8):
        sc, _ = run(a, greedy=False, seed=s)
        svals.append(sum(sc) / len(sc))
    mean = sum(svals) / len(svals)
    sd = float(torch.tensor(svals).std())
    res["runs"][str(a)] = {"greedy_mean_score": round(g, 4),
                           "sampled_mean": round(mean, 4),
                           "sampled_sd": round(sd, 4),
                           "sampled_values": [round(x, 4) for x in svals],
                           "greedy_first_scores": [round(x, 3) for x in gs]}
    print(f"{a:5.1f}  {g:11.4f}  {mean:12.4f}  {sd:10.4f}  {len(svals)}")


def slope(ys, xs):
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


g_slope = slope([res["runs"][str(a)]["greedy_mean_score"] for a in ALPHAS], ALPHAS)
s_slope = slope([res["runs"][str(a)]["sampled_mean"] for a in ALPHAS], ALPHAS)
res["slopes"] = {"greedy": round(g_slope, 5), "sampled_mean": round(s_slope, 5)}

# Does the sampled estimator agree in SIGN with greedy? (does the reliability verdict change?)
signs_agree = (g_slope > 0) == (s_slope > 0)
res["verdict"] = {
    "greedy_slope": round(g_slope, 5),
    "sampled_slope": round(s_slope, 5),
    "signs_agree": signs_agree,
    "effect_size_nats_at_max_alpha": {
        "greedy": round(res["runs"]["8.0"]["greedy_mean_score"]
                        - res["runs"]["0.0"]["greedy_mean_score"], 3),
        "sampled": round(res["runs"]["8.0"]["sampled_mean"]
                         - res["runs"]["0.0"]["sampled_mean"], 3)},
    "interpretation": (
        "The sampled arm is the valid effect estimator: it averages over trajectories "
        "instead of reading one. Greedy is retained only as a cheap screen. Both are "
        "reported in the validation protocol, and a control is promoted only on the "
        "sampled statistic with >=8 seeds per alpha and >=20 prompts."),
}

path = os.path.join(OUT, "exp7b_sampled_dose_response.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("\nSLOPES", res["slopes"], "signs_agree", signs_agree)
print("EFFECT @max alpha", res["verdict"]["effect_size_nats_at_max_alpha"])
print("WROTE", path)
