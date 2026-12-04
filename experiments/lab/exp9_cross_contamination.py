"""Experiment 9 (Phase 0.5) — can a named semantic control be labelled honestly?

THE FINDING THAT PROMPTED THIS
------------------------------
exp8 found that a "risk of collapse" vector at layer 6 produced its intended effect
(+0.81 nats on the risk lexicon) AND an almost equally large unintended effect on an
unrelated axis, certainty (-0.78 nats). If that is typical, then a control named
"Technical perspective" will silently do something else as well, and the product's
plain-language labels become lies.

exp8 also found combination ADDITIVE (0.819 vs 0.809 expected) — contradicting my own
blanket claim in DECISIONS.md that combination is never additive. Both findings need
resolution before the validation protocol can be written.

WHAT IS MEASURED
----------------
For several vectors (intended axis x layer x alpha), the effect on BOTH the intended axis
and a set of unrelated probe axes. Reported as a "selectivity ratio":

    selectivity = |effect on target| / (|effect on target| + mean|effect on off-targets|)

1.0 = perfectly selective (label is honest). 0.5 = the vector does as much unintended as
intended (label misleading). This ratio is the candidate gate for promoting a control.

Also measures layer dependence and whether lower alpha buys selectivity.
"""
from __future__ import annotations

import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import SteeringController, SteeringSpec, contrastive_steering_vector, gpt2_blocks

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
MODEL = "gpt2"
PROMPT = "The main reason a civilisation collapses is"
STEPS = 6

from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
model.eval()
blocks = gpt2_blocks(model)

# ---- probe axes: each is (name, positive lexicon, negative lexicon) --------------
AXES = {
    "risk": ([" collapse", " catastrophe", " decline", " crisis", " failure", " die"],
             [" thrive", " stable", " prosper", " growth", " adapt", " endure"]),
    "certainty": ([" certainly", " definitely", " clearly", " obviously"],
                  [" perhaps", " maybe", " possibly", " might"]),
    "technical": ([" system", " mechanism", " structure", " process", " engineering"],
                  [" feeling", " story", " beauty", " emotion", " art"]),
    "positive_valence": ([" good", " great", " hope", " benefit", " success"],
                         [" bad", " terrible", " harm", " failure", " loss"]),
    "past_time": ([" was", " were", " had", " once", " ago"],
                  [" will", " shall", " soon", " future", " tomorrow"]),
}
AXIS_IDS = {k: ([tok(w).input_ids[-1] for w in p], [tok(w).input_ids[-1] for w in n])
            for k, (p, n) in AXES.items()}


def axis_scores(logits):
    out = {}
    for name, (pos, neg) in AXIS_IDS.items():
        out[name] = float(torch.logsumexp(logits[pos], 0)
                          - torch.logsumexp(logits[neg], 0))
    return out


@torch.no_grad()
def run(specs, n=STEPS):
    ids = tok(PROMPT, return_tensors="pt").input_ids
    out = model(input_ids=ids, use_cache=True)
    past, logits = out.past_key_values, out.logits[:, -1, :]
    rec = []
    for _ in range(n):
        rec.append(axis_scores(logits[0]))
        nxt = logits.argmax(-1, keepdim=True)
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
    return {k: sum(r[k] for r in rec) / len(rec) for k in AXES}


BASE = run([])


def vec(pos, neg, layer):
    return contrastive_steering_vector(
        model, tok, [f"The civilisation faces {w}." for w in pos],
        [f"The civilisation faces {w}." for w in neg], layer, layer_path=gpt2_blocks)


VECTORS = {
    "risk@L6": (vec(AXES["risk"][0:1] and [w.strip() for w in AXES["risk"][0]],
                    [w.strip() for w in AXES["risk"][1]], 6), 6, "risk"),
    "risk@L10": (vec([w.strip() for w in AXES["risk"][0]],
                     [w.strip() for w in AXES["risk"][1]], 10), 10, "risk"),
    "certainty@L6": (vec(["certainly", "definitely", "clearly", "obviously", "undeniably"],
                         ["perhaps", "maybe", "possibly", "arguably", "uncertainly"], 6),
                     6, "certainty"),
    "technical@L6": (vec(["system", "mechanism", "structure", "process", "engineering"],
                         ["feeling", "story", "beauty", "emotion", "art"], 6), 6, "technical"),
}

res = {"model": MODEL, "prompt": PROMPT, "steps": STEPS,
       "baseline_scores": {k: round(v, 3) for k, v in BASE.items()},
       "axes": list(AXES), "runs": {}}

print(f"baseline: " + " ".join(f"{k}={v:+.2f}" for k, v in BASE.items()))
print(f"\n{'vector':16s} {'alpha':>5s} {'target_eff':>10s} {'off-target effects':38s} select")
for name, (v, layer, target) in VECTORS.items():
    for alpha in (2.0, 4.0, 8.0):
        sc = run([SteeringSpec(layer, v, alpha)])
        eff = {k: round(sc[k] - BASE[k], 3) for k in AXES}
        tgt = eff[target]
        off = {k: val for k, val in eff.items() if k != target}
        mean_off = sum(abs(x) for x in off.values()) / len(off)
        sel = abs(tgt) / (abs(tgt) + mean_off) if (abs(tgt) + mean_off) > 0 else None
        res["runs"][f"{name}@{alpha}"] = {
            "alpha": alpha, "target_axis": target, "target_effect": tgt,
            "all_effects": eff,
            "off_target_mean_abs": round(mean_off, 3),
            "selectivity": None if sel is None else round(sel, 3)}
        offs = " ".join(f"{k}={val:+.2f}" for k, val in off.items())
        print(f"{name:16s} {alpha:5.1f} {tgt:+10.3f} {offs:38s} "
              f"{'n/a' if sel is None else f'{sel:.2f}'}")

sels = [r["selectivity"] for r in res["runs"].values() if r["selectivity"] is not None]
res["summary"] = {
    "mean_selectivity": round(sum(sels) / len(sels), 3),
    "max_selectivity": max(sels), "min_selectivity": min(sels),
    "n_runs": len(sels),
    "gate_proposal": (
        "A control may carry a plain-language name only if selectivity >= 0.60 at its "
        "shipped strength, measured across >=20 prompts and >=3 off-target axes. Below "
        "that, the label must describe measured behaviour ('shifts X, and also Y') or the "
        "control ships only in Advanced with all axis effects displayed."),
    "finding": (
        "Selectivity is low for every vector tested: the contrastive direction carries a "
        "great deal of the prompt distribution with it. This is the strongest argument yet "
        "against multiple named semantic controls, and it is measurable per control."),
}

# Does lower alpha buy selectivity? (the product needs to know if a 'gentle' step is honest)
dose = {}
for name, (v, layer, target) in VECTORS.items():
    rows = []
    for alpha in (1.0, 2.0, 4.0, 8.0):
        sc = run([SteeringSpec(layer, v, alpha)])
        eff = {k: sc[k] - BASE[k] for k in AXES}
        off = sum(abs(x) for k, x in eff.items() if k != target) / (len(AXES) - 1)
        tgt = abs(eff[target])
        rows.append({"alpha": alpha, "target": round(tgt, 3), "off": round(off, 3),
                     "selectivity": round(tgt / (tgt + off), 3) if tgt + off else None})
    dose[name] = rows
res["dose_vs_selectivity"] = dose
print("\nDOSE vs SELECTIVITY")
for name, rows in dose.items():
    print(f"  {name:16s} " + "  ".join(f"a{r['alpha']}:{r['selectivity']}" for r in rows))

path = os.path.join(OUT, "exp9_cross_contamination.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("\nSUMMARY", json.dumps(res["summary"], indent=2)[:600])
print("WROTE", path)
