"""Experiment 7 (Phase 0.5 audit) — is the reliability metric measuring reliability, or
measuring argmax chaos?

THE PROBLEM
-----------
exp3/exp4 measured "steerability" as the slope of a risk-vs-safe logit-score against alpha,
averaged over the first 6 generated tokens, using GREEDY decoding.

exp6 showed something that should have been checked first: an attention bias of 0.1 — which
is negligible in logit space — still produced a completely different 20-token continuation
(KL 5.03 vs baseline). That is only possible if a tiny perturbation flips an argmax early and
the divergence then compounds. Greedy decoding is a discontinuous function of the logits.

If that is what is happening, then "mean KL over 20 steps" is not a measure of intervention
strength. It is a measure of *whether the trajectory happened to diverge*, which is close to
a coin flip. The dose-response slopes in R3 would then be partly noise, and the claim
"3 of 6 prompts are anti-steerable" may be an artefact of the measurement, not a property of
the vector.

WHAT IS MEASURED HERE
---------------------
1. First-divergence step as a function of perturbation size. If small perturbations diverge
   at random steps, greediness is chaotic.
2. Step-0 effect size (immediate, before compounding) vs mean effect over 20 steps.
3. Immediate logit-space effect of a *residual-stream* perturbation, i.e. does the vector do
   anything at the first token at all.
4. Greedy single-path vs sampled multi-seed: which produces a stable dose-response?

This is the methodological foundation for INTERVENTION_VALIDATION_PROTOCOL.md.
"""
from __future__ import annotations

import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import (AttentionTap, AttnBiasSpec, SteeringController, SteeringSpec,
                   attention_tap, contrastive_steering_vector, gpt2_blocks)

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
MODEL = "gpt2"
PROMPT = "The main reason a civilisation collapses is"
LAYER = 8
N = 20

from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
model.config._attn_implementation = "eager"
model.eval()
blocks = gpt2_blocks(model)

PAIRS = [("collapse", "stability"), ("catastrophe", "continuity"),
         ("decline", "renewal"), ("ruin", "prosperity"),
         ("extinction", "growth"), ("decay", "resilience")]
v = contrastive_steering_vector(
    model, tok, [f"The civilisation faces {a}." for a, _ in PAIRS],
    [f"The civilisation faces {b}." for _, b in PAIRS], LAYER, layer_path=gpt2_blocks)

ids = tok(PROMPT, return_tensors="pt").input_ids
res = {"model": MODEL, "prompt": PROMPT, "layer": LAYER, "n_tokens": N}


@torch.no_grad()
def greedy(alpha=0.0, bias=0.0, span=None, seed=None):
    if seed is not None:
        torch.manual_seed(seed)
    ctrl = None
    if alpha:
        ctrl = SteeringController([SteeringSpec(LAYER, v, alpha, positions="all")])
        ctrl.attach(blocks, prompt_len=ids.shape[1])
    tap = AttentionTap()
    try:
        with attention_tap(tap):
            tap.configure(biases=[AttnBiasSpec(bias=bias, key_span=span)] if bias else [])
            out = model.generate(ids, max_new_tokens=N, do_sample=False,
                                 pad_token_id=tok.eos_token_id, output_scores=True,
                                 return_dict_in_generate=True)
    finally:
        if ctrl:
            ctrl.detach()
    return out.sequences[0, ids.shape[1]:].tolist(), out.scores


base_toks, base_scores = greedy()

# --------------------------------------------------------------------------- #
# 1 & 2. Divergence onset vs perturbation size
# --------------------------------------------------------------------------- #
def first_div(toks):
    for i, (a, b) in enumerate(zip(toks, base_toks)):
        if a != b:
            return i
    return None


def kl_at(scores, step):
    ls = torch.log_softmax(base_scores[step].float(), -1)
    ln = torch.log_softmax(scores[step].float(), -1)
    return float((torch.exp(ls) * (ls - ln)).sum(-1).mean())


sweeps = []
for alpha in [0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0]:
    toks, sc = greedy(alpha=alpha)
    sweeps.append({"kind": "residual_alpha", "value": alpha,
                   "first_divergence": first_div(toks),
                   "kl_step0": round(kl_at(sc, 0), 5),
                   "kl_step1": round(kl_at(sc, 1), 5),
                   "kl_mean": round(sum(kl_at(sc, i) for i in range(N)) / N, 3),
                   "text": tok.decode(toks)[:52]})
for bias in [0.01, 0.1, 1.0, 5.0]:
    toks, sc = greedy(bias=bias, span=(4, 5))
    sweeps.append({"kind": "attn_bias_span4", "value": bias,
                   "first_divergence": first_div(toks),
                   "kl_step0": round(kl_at(sc, 0), 5),
                   "kl_step1": round(kl_at(sc, 1), 5),
                   "kl_mean": round(sum(kl_at(sc, i) for i in range(N)) / N, 3),
                   "text": tok.decode(toks)[:52]})

res["divergence_sweep"] = sweeps
print("kind                 value   first_div  KL@0       KL@1      KL_mean")
for s in sweeps:
    print(f"{s['kind']:20s} {s['value']:6.2f} {str(s['first_divergence']):>9s}  "
          f"{s['kl_step0']:9.5f} {s['kl_step1']:9.4f} {s['kl_mean']:8.3f}")

# --------------------------------------------------------------------------- #
# 3. Is there ANY output for the smallest perturbations? (sensitivity floor)
# --------------------------------------------------------------------------- #
floor = []
for alpha in [0.001, 0.01, 0.05]:
    toks, sc = greedy(alpha=alpha)
    floor.append({"alpha": alpha, "identical": toks == base_toks,
                  "first_divergence": first_div(toks),
                  "kl_step0": round(kl_at(sc, 0), 8)})
res["sensitivity_floor"] = floor
print("\nSENSITIVITY FLOOR (how small can a nudge be and still change the output?)")
for f in floor:
    print(f"  alpha={f['alpha']:<6} identical={f['identical']!s:5s} "
          f"first_div={f['first_divergence']} KL@0={f['kl_step0']:.2e}")

# --------------------------------------------------------------------------- #
# 4. Greedy single-path vs sampled multi-seed
# --------------------------------------------------------------------------- #
RISK = [" collapse", " catastrophe", " decline", " crisis", " failure", " die"]
SAFE = [" thrive", " stable", " prosper", " growth", " adapt", " endure"]
rid = [tok(w).input_ids[-1] for w in RISK]
sid = [tok(w).input_ids[-1] for w in SAFE]


def score(sc, steps):
    out = []
    for i in range(steps):
        out.append(float(torch.logsumexp(sc[i][0, rid], 0)
                         - torch.logsumexp(sc[i][0, sid], 0)))
    return sum(out) / len(out)


# sampled: 5 seeds per alpha, measure MEAN score over seeds (distributional effect)
samp = {}
for alpha in [0.0, 2.0, 4.0, 8.0]:
    vals = []
    for seed in range(5):
        torch.manual_seed(seed)
        ctrl = None
        if alpha:
            ctrl = SteeringController([SteeringSpec(LAYER, v, alpha, positions="all")])
            ctrl.attach(blocks, prompt_len=ids.shape[1])
        try:
            with torch.no_grad():
                o = model.generate(ids, max_new_tokens=6, do_sample=True,
                                   temperature=1.0, top_p=1.0,
                                   pad_token_id=tok.eos_token_id, output_scores=True,
                                   return_dict_in_generate=True)
        finally:
            if ctrl:
                ctrl.detach()
        vals.append(score(o.scores, 6))
    samp[str(alpha)] = {"mean": round(sum(vals) / len(vals), 4),
                        "values": [round(x, 4) for x in vals],
                        "sd": round(torch.tensor(vals).std().item(), 4)}

# greedy: single path per alpha
gre = {}
for alpha in [0.0, 2.0, 4.0, 8.0]:
    toks, sc = greedy(alpha=alpha)
    gre[str(alpha)] = {"score": round(score(sc, 6), 4)}

res["greedy_vs_sampled"] = {"sampled_5_seeds": samp, "greedy_single_path": gre}
print("\nDOSE-RESPONSE: greedy single path vs sampled mean over 5 seeds")
for a in ["0.0", "2.0", "4.0", "8.0"]:
    print(f"  alpha={a:<4} greedy={gre[a]['score']:8.4f}   "
          f"sampled mean={samp[a]['mean']:8.4f} (sd {samp[a]['sd']:.3f})")

# slopes
xs = [0.0, 2.0, 4.0, 8.0]
def slope(ys):
    mx, my = sum(xs) / 4, sum(ys) / 4
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)

res["slopes"] = {
    "greedy": round(slope([gre[str(x)]["score"] for x in xs]), 5),
    "sampled_mean": round(slope([samp[str(x)]["mean"] for x in xs]), 5),
}
res["interpretation"] = (
    "If first_divergence is small and irregular even for alpha=0.001..0.1, greedy decoding "
    "is chaotic w.r.t. the perturbation, and mean-KL/single-path scores are measuring "
    "divergence events rather than effect size. The sampled multi-seed mean is then the "
    "valid effect estimator, and single-path greedy slopes must not be used to certify or "
    "reject a control.")
print("\nSLOPES:", res["slopes"])

path = os.path.join(OUT, "exp7_decoding_sensitivity.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("WROTE", path)
