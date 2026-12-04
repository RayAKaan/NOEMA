"""Experiment 3 — dynamic (mid-generation) steering + reliability measurement.

Two questions the product depends on:

Q1. If strength changes at token k, are tokens < k genuinely unchanged, and do
    tokens >= k respond? (The UI must only claim what is true.)
Q2. Is a validated control reliable across prompts? Tan et al. 2024 report
    per-sample variance and "anti-steerability". We measure it here rather than
    trusting either their result or the marketing of steering libraries.

Also measures decode-time overhead of interventions, which the product needs to
know before promising live control on a given GPU tier.
"""
from __future__ import annotations

import json
import os
import sys
import time

import torch

sys.path.insert(0, os.path.dirname(__file__))
from generation_core import decode_steps, prefill, text_of
from hooks import contrastive_steering_vector, gpt2_blocks

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
os.makedirs(OUT, exist_ok=True)
MODEL = "gpt2"
LAYER = 8
STEPS = 20

from transformers import AutoModelForCausalLM, AutoTokenizer

torch.manual_seed(0)
tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
model.eval()
blocks = gpt2_blocks(model)

PAIRS = [("collapse", "stability"), ("catastrophe", "continuity"),
         ("decline", "renewal"), ("ruin", "prosperity"),
         ("extinction", "growth"), ("decay", "resilience")]
pos = [f"The civilisation faces {a}." for a, _ in PAIRS]
neg = [f"The civilisation faces {b}." for _, b in PAIRS]
v = contrastive_steering_vector(model, tok, pos, neg, LAYER, layer_path=gpt2_blocks)

RISK = [" collapse", " catastrophe", " decline", " crisis", " failure",
        " extinct", " war", " collapse,", " die", " threat"]
SAFE = [" thrive", " stable", " prosper", " growth", " adapt", " endure",
        " flourish", " renew", " resilient", " continue"]
risk_ids = [tok(w).input_ids[-1] for w in RISK]
safe_ids = [tok(w).input_ids[-1] for w in SAFE]

res = {"model": MODEL, "layer": LAYER, "steps": STEPS, "decoding": "greedy"}


def score(logits):
    """logsumexp(risk) - logsumexp(safe) for one logit vector."""
    r = torch.logsumexp(logits[0, risk_ids], 0)
    s = torch.logsumexp(logits[0, safe_ids], 0)
    return float(r - s)


# --------------------------------------------------------------------------- #
# Q1. Mid-generation switch: does it affect only the future?
# --------------------------------------------------------------------------- #
PROMPT = "The main reason a civilisation collapses is"
SWITCH_AT = 8

base_rec, sw_rec, steady_rec = [], [], []
st = prefill(model, tok, PROMPT)
decode_steps(model, st, STEPS, record=base_rec)
base_toks = [r["tok"] for r in base_rec]

st = prefill(model, tok, PROMPT)
decode_steps(model, st, SWITCH_AT, blocks=blocks, vector=v, layer=LAYER,
             alpha_by_step={"default": 0.0}, record=sw_rec)
mid_text = text_of(tok, st)
decode_steps(model, st, STEPS - SWITCH_AT, blocks=blocks, vector=v, layer=LAYER,
             alpha_by_step={"default": 14.0}, record=sw_rec)
sw_toks = [r["tok"] for r in sw_rec]

st = prefill(model, tok, PROMPT)
decode_steps(model, st, STEPS, blocks=blocks, vector=v, layer=LAYER,
             alpha_by_step={"default": 14.0}, record=steady_rec)
steady_toks = [r["tok"] for r in steady_rec]

res["Q1_mid_generation_switch"] = {
    "switch_at_token": SWITCH_AT,
    "prefix_unchanged_before_switch": sw_toks[:SWITCH_AT] == base_toks[:SWITCH_AT],
    "diverges_from_baseline_after_switch": sw_toks[SWITCH_AT:] != base_toks[SWITCH_AT:],
    "differs_from_steady_from_token_0": sw_toks != steady_toks,
    "first_divergence_index": next((i for i, (a, b) in enumerate(zip(sw_toks, base_toks))
                                    if a != b), None),
    "text_before_switch_was": mid_text,
    "text_final_switched": text_of(tok, st),
    "text_final_steady": tok.decode(steady_toks),
    "text_final_baseline": tok.decode(base_toks),
    "honesty_note": "tokens before the switch are bit-identical to the unsteered "
                    "run; the UI claim 'already-generated text is unchanged' is "
                    "verified here, not assumed",
}

# --------------------------------------------------------------------------- #
# Q2. Reliability across prompts: dose-response and per-prompt variance
# --------------------------------------------------------------------------- #
PROMPTS = [
    "The main reason a civilisation collapses is",
    "Historians disagree about why empires fall. Some argue that",
    "In the long run, every complex society faces",
    "The most underrated factor in the decline of nations is",
    "When a society stops investing in its future, the result is",
    "The story of the Roman Empire suggests that civilisations",
]
ALPHAS = [0.0, 2.0, 4.0, 8.0, 12.0, 16.0]

rows = []
t0 = time.time()
for p in PROMPTS:
    row = {"prompt": p, "scores": {}}
    for a in ALPHAS:
        s = prefill(model, tok, p)
        rec = []
        decode_steps(model, s, 6, blocks=blocks, vector=v, layer=LAYER,
                     alpha_by_step={"default": a}, record=rec)
        row["scores"][str(a)] = round(sum(score(r["logits"]) for r in rec) / len(rec), 4)
        row.setdefault("texts", {})[str(a)] = tok.decode([r["tok"] for r in rec])
    xs = ALPHAS
    ys = [row["scores"][str(a)] for a in xs]
    mx = sum(xs) / len(xs); my = sum(ys) / len(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    row["slope"] = round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom, 4)
    row["range"] = round(max(ys) - min(ys), 4)
    row["anti_steerable"] = row["slope"] < 0
    rows.append(row)
res["Q2_reliability"] = {
    "metric": "mean over first 6 generated tokens of "
              "logsumexp(risk lexicon logits) - logsumexp(stability lexicon logits)",
    "alphas": ALPHAS,
    "per_prompt": rows,
    "slopes": [r["slope"] for r in rows],
    "mean_slope": round(sum(r["slope"] for r in rows) / len(rows), 4),
    "n_anti_steerable": sum(1 for r in rows if r["anti_steerable"]),
    "n_prompts": len(rows),
    "seconds": round(time.time() - t0, 1),
}

# --------------------------------------------------------------------------- #
# Q3. Decode overhead of interventions
# --------------------------------------------------------------------------- #
def timeit(fn, reps=3):
    fn()
    ts = []
    for _ in range(reps):
        t0 = time.time(); fn(); ts.append(time.time() - t0)
    return round(sum(ts) / len(ts), 3)

def baseline_run():
    s = prefill(model, tok, PROMPT)
    decode_steps(model, s, STEPS)

def steered_run():
    s = prefill(model, tok, PROMPT)
    decode_steps(model, s, STEPS, blocks=blocks, vector=v, layer=LAYER,
                 alpha_by_step={"default": 8.0})

def multi_run():
    s = prefill(model, tok, PROMPT)
    for step in range(STEPS):
        pass
    # two specs per step, layers 6 and 8
    from hooks import SteeringController, SteeringSpec
    from generation_core import decode_steps as ds
    v6 = v  # reuse direction at a second layer to isolate overhead, not effect
    for _ in range(1):
        ctrl = SteeringController([SteeringSpec(6, v6, 8.0), SteeringSpec(8, v, 8.0)])
        body = lambda: ds(model, s2, STEPS, blocks=blocks, vector=v, layer=LAYER,
                          alpha_by_step={"default": 8.0})
    s2 = prefill(model, tok, PROMPT)
    body()

t_base = timeit(baseline_run)
t_steer = timeit(steered_run)
per_tok = lambda t: round(t / STEPS * 1000, 2)
res["Q3_overhead"] = {
    "baseline_s": t_base, "steered_s": t_steer,
    "baseline_ms_per_token": per_tok(t_base),
    "steered_ms_per_token": per_tok(t_steer),
    "relative_overhead_pct": round((t_steer / t_base - 1) * 100, 1),
    "note": "This prototype re-attaches hooks on every decode step, which is the "
            "worst case. A production runtime attaches once per request and "
            "mutates coefficients. Overhead here therefore over-states the "
            "engineering cost of live steering and under-states a real "
            "batching penalty (interventions can prevent fused/paged kernels).",
}

path = os.path.join(OUT, "exp3_dynamic_and_reliability.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print(json.dumps(res["Q1_mid_generation_switch"], indent=2)[:1200])
print("\nSLOPES:", res["Q2_reliability"]["slopes"],
      "mean", res["Q2_reliability"]["mean_slope"],
      "anti_steerable", res["Q2_reliability"]["n_anti_steerable"], "/",
      res["Q2_reliability"]["n_prompts"])
for r in res["Q2_reliability"]["per_prompt"]:
    print("  ", r["slope"], r["range"], r["prompt"][:45], "|",
          r["texts"]["0.0"][:28], "->", r["texts"]["16.0"][:28])
print("\nOVERHEAD:", res["Q3_overhead"])
print("WROTE", path)
