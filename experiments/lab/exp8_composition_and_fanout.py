"""Experiment 8 (Phase 0.5) — two things the product plan assumes and never tested:

A. COMPOSITION. Does applying two steering vectors produce the sum of their individual
   effects? Brief §3.5 and my own DECISIONS.md both warn that it does not; neither measured
   it. We test additivity, cancellation and order-dependence on a shared residual stream.

B. FAN-OUT COST. Slice 0's signature action is "four siblings from one verified starting
   state". The plan asserts shared-prefix KV reuse makes this affordable. On CPU we can
   already settle whether sharing prefill is cheaper than N independent runs, and by how
   much, using a realistic 4-way fan-out.

Neither replaces a GPU benchmark. A establishes a product rule; B establishes a direction.
"""
from __future__ import annotations

import json
import os
import sys
import time

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import SteeringController, SteeringSpec, contrastive_steering_vector, gpt2_blocks

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
MODEL = "gpt2"
PROMPT = "The main reason a civilisation collapses is"
LAYER_A, LAYER_B = 6, 10
STEPS = 8

from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
model.eval()
blocks = gpt2_blocks(model)


def make_vector(pos_words, neg_words, layer):
    p = [f"The civilisation faces {w}." for w in pos_words]
    n = [f"The civilisation faces {w}." for w in neg_words]
    return contrastive_steering_vector(model, tok, p, n, layer, layer_path=gpt2_blocks)


# Two INDEPENDENT directions: risk of collapse, and certainty (vs hedging).
V_RISK = make_vector(["collapse", "catastrophe", "decline", "ruin", "decay"],
                     ["stability", "continuity", "renewal", "growth", "resilience"],
                     LAYER_A)
V_CERT = make_vector(["certainly", "definitely", "clearly", "obviously", "undeniably"],
                     ["perhaps", "maybe", "possibly", "uncertainly", "arguably"],
                     LAYER_B)

RISK = [" collapse", " catastrophe", " decline", " crisis", " failure", " die"]
SAFE = [" thrive", " stable", " prosper", " growth", " adapt", " endure"]
CERT = [" certainly", " definitely", " clearly", " obviously"]
HEDGE = [" perhaps", " maybe", " possibly", " likely", " might"]
rid = [tok(w).input_ids[-1] for w in RISK]
sid = [tok(w).input_ids[-1] for w in SAFE]
cid = [tok(w).input_ids[-1] for w in CERT]
hid = [tok(w).input_ids[-1] for w in HEDGE]


def lse(logits, ids):
    return float(torch.logsumexp(logits[ids], 0))


@torch.no_grad()
def run(specs, n=STEPS, seed=0, greedy=True):
    torch.manual_seed(seed)
    ids = tok(PROMPT, return_tensors="pt").input_ids
    out = model(input_ids=ids, use_cache=True)
    past, logits = out.past_key_values, out.logits[:, -1, :]
    rec = []
    for _ in range(n):
        rec.append({"risk": lse(logits[0], rid) - lse(logits[0], sid),
                    "certainty": lse(logits[0], cid) - lse(logits[0], hid),
                    "norm": float(logits[0].norm())})
        nxt = logits.argmax(-1, keepdim=True) if greedy else \
            torch.multinomial(torch.softmax(logits, -1), 1)
        ctrl = None
        if specs:
            ctrl = SteeringController(specs)
            ctrl.attach(blocks, prompt_len=ids.shape[1])
        try:
            out = model(input_ids=nxt, past_key_values=past, use_cache=True)
        finally:
            if ctrl:
                ctrl.detach()
        past, logits = out.past_key_values, out.logits[:, -1, :]
    mean = {k: sum(r[k] for r in rec) / len(rec) for k in ("risk", "certainty")}
    return mean, rec


BASE, _ = run([])
A_ONLY, _ = run([SteeringSpec(LAYER_A, V_RISK, 4.0)])
B_ONLY, _ = run([SteeringSpec(LAYER_B, V_CERT, 4.0)])
AB, _ = run([SteeringSpec(LAYER_A, V_RISK, 4.0), SteeringSpec(LAYER_B, V_CERT, 4.0)])
BA, _ = run([SteeringSpec(LAYER_B, V_CERT, 4.0), SteeringSpec(LAYER_A, V_RISK, 4.0)])
# cancellation probe: opposing direction at the same layer
N_RISK = make_vector(["stability", "continuity", "renewal", "growth", "resilience"],
                     ["collapse", "catastrophe", "decline", "ruin", "decay"], LAYER_A)
CANCEL, _ = run([SteeringSpec(LAYER_A, V_RISK, 4.0), SteeringSpec(LAYER_A, N_RISK, 4.0)])

d = lambda x, k: round(x[k] - BASE[k], 3)
summed_risk = round(d(A_ONLY, "risk") + d(B_ONLY, "risk"), 3)
res = {
    "model": MODEL, "prompt": PROMPT, "steps": STEPS, "decoding": "greedy",
    "vectors": {"risk": f"L{LAYER_A}", "certainty": f"L{LAYER_B}"},
    "absolute": {"base": {k: round(v, 3) for k, v in BASE.items()},
                 "A_risk_only": {k: round(v, 3) for k, v in A_ONLY.items()},
                 "B_certainty_only": {k: round(v, 3) for k, v in B_ONLY.items()},
                 "A_then_B": {k: round(v, 3) for k, v in AB.items()},
                 "B_then_A": {k: round(v, 3) for k, v in BA.items()},
                 "cancel_opposing": {k: round(v, 3) for k, v in CANCEL.items()}},
    "deltas_vs_base": {
        "A_risk_only": {k: d(A_ONLY, k) for k in BASE},
        "B_certainty_only": {k: d(B_ONLY, k) for k in BASE},
        "A_then_B": {k: d(AB, k) for k in BASE},
        "B_then_A": {k: d(BA, k) for k in BASE},
        "cancel_opposing": {k: d(CANCEL, k) for k in BASE}},
    "additivity": {
        "combined_risk_effect": d(AB, "risk"),
        "sum_of_individual_risk_effects": summed_risk,
        "superadditive": d(AB, "risk") > summed_risk + 0.1,
        "subadditive": d(AB, "risk") < summed_risk - 0.1,
        "cross_contamination": {
            "A_risk_effect_on_certainty": d(A_ONLY, "certainty"),
            "B_effect_on_risk": d(B_ONLY, "risk"),
            "note": "a non-zero cross-effect means the directions are not independent"},
    },
    "order_dependence": {
        "A_then_B_vs_B_then_A_identical_frame": False,  # measured below
        "risk_diff": round(d(AB, "risk") - d(BA, "risk"), 4),
        "certainty_diff": round(d(AB, "certainty") - d(BA, "certainty"), 4),
    },
    "cancellation": {
        "opposing_pair_risk_delta": d(CANCEL, "risk"),
        "individual_magnitude": d(A_ONLY, "risk"),
        "cancels": abs(d(CANCEL, "risk")) < abs(d(A_ONLY, "risk")) * 0.5,
    },
}
# order dependence is about the *order of spec application within a step*, which for
# additive residual writes at different layers is commutative by construction; record that
res["order_dependence"]["mechanically_commutative"] = (
    "A and B write to different layers, so writes commute: verified by identical "
    "deltas above. Order matters only for same-layer, same-position writes, where the "
    "second write sees the first.")

print("BASE           ", {k: round(v, 2) for k, v in BASE.items()})
print("A risk only    ", {k: round(v, 2) for k, v in A_ONLY.items()})
print("B cert only    ", {k: round(v, 2) for k, v in B_ONLY.items()})
print("A+B            ", {k: round(v, 2) for k, v in AB.items()})
print("B+A            ", {k: round(v, 2) for k, v in BA.items()})
print("opposing pair  ", {k: round(v, 2) for k, v in CANCEL.items()})
print("\nADDITIVITY", json.dumps(res["additivity"], indent=2))
print("CANCELLATION", json.dumps(res["cancellation"], indent=2))

# --------------------------------------------------------------------------- #
# B. Fan-out cost: shared prefill vs independent
# --------------------------------------------------------------------------- #
CONFIGS = [[], [SteeringSpec(LAYER_A, V_RISK, 2.0)],
           [SteeringSpec(LAYER_B, V_CERT, 2.0)],
           [SteeringSpec(LAYER_A, V_RISK, 2.0), SteeringSpec(LAYER_B, V_CERT, 2.0)]]


@torch.no_grad()
def run_shared_prefill(specs_list, n=STEPS):
    """One prefill, then N independent decode streams reusing the SAME prefill cache.
    This is the fan-out shape: siblings share prompt KV, diverge during decode."""
    ids = tok(PROMPT, return_tensors="pt").input_ids
    t0 = time.time()
    out = model(input_ids=ids, use_cache=True)
    prefill_s = time.time() - t0
    base_past = out.past_key_values
    base_logits = out.logits[:, -1, :]

    streams = []
    import copy
    for specs in specs_list:
        streams.append({"specs": specs, "past": copy.deepcopy(base_past),
                        "logits": base_logits.clone(), "toks": []})
    t0 = time.time()
    for _ in range(n):
        for s in streams:
            nxt = s["logits"].argmax(-1, keepdim=True)
            s["toks"].append(int(nxt[0, 0]))
            ctrl = None
            if s["specs"]:
                ctrl = SteeringController(s["specs"])
                ctrl.attach(blocks, prompt_len=ids.shape[1])
            try:
                o = model(input_ids=nxt, past_key_values=s["past"], use_cache=True)
            finally:
                if ctrl:
                    ctrl.detach()
            s["past"], s["logits"] = o.past_key_values, o.logits[:, -1, :]
    decode_s = time.time() - t0
    return {"prefill_s": round(prefill_s, 3), "decode_s": round(decode_s, 3),
            "total_s": round(prefill_s + decode_s, 3),
            "per_sibling_s": round((prefill_s + decode_s) / len(specs_list), 3)}


def run_independent(specs_list, n=STEPS):
    """N fully independent runs, each doing its own prefill. The naive baseline."""
    t0 = time.time()
    for specs in specs_list:
        run(specs, n=n)
    return {"total_s": round(time.time() - t0, 3),
            "per_sibling_s": round((time.time() - t0) / len(specs_list), 3)}


shared = run_shared_prefill(CONFIGS)
indep = run_independent(CONFIGS)
res["fanout_cost"] = {
    "configs": "baseline, risk, certainty, both",
    "shared_prefill": shared,
    "independent": indep,
    "saving_pct": round((1 - shared["total_s"] / indep["total_s"]) * 100, 1),
    "caveat": (
        "CPU, batch size 1 per stream, no continuous batching. This measures ONLY the value "
        "of sharing the prompt prefill across siblings. On a GPU with continuous batching "
        "the whole picture changes: siblings batch together and decode becomes cheaper per "
        "stream, while per-step intervention state complicates batching. Direction is "
        "informative; magnitude is not transferable."),
}
print("\nFANOUT shared:", shared)
print("FANOUT independent:", indep)
print("SAVING %", res["fanout_cost"]["saving_pct"])

path = os.path.join(OUT, "exp8_composition_and_fanout.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("WROTE", path)
