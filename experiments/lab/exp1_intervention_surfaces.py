"""Experiment 1 — does each intervention surface actually change generation?

Produces experiments/results/exp1_*.json so the numbers in the docs are
generated, not remembered.

Design notes:
* Greedy decoding (do_sample=False) so any difference is attributable to the
  intervention, not sampling noise.
* We report BOTH token-level agreement and per-step KL/top-1 flips against a
  clean baseline run of the same model instance.
* We test each surface for "did it change anything" AND "did it do what the
  naive expectation says".
"""
from __future__ import annotations

import json
import os
import sys
import time

import torch

sys.path.insert(0, os.path.dirname(__file__))

from hooks import (AttentionTap, AttnBiasSpec, LogitBias, SteeringController,
                   SteeringSpec, attention_tap, contrastive_steering_vector,
                   gpt2_blocks)

torch.manual_seed(0)
OUT = os.path.join(os.path.dirname(__file__), "..", "results")
os.makedirs(OUT, exist_ok=True)

MODEL = "gpt2"


def load():
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MODEL)
    m = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
    m.config._attn_implementation = "eager"   # required for the attention tap
    m.eval()
    return tok, m


@torch.no_grad()
def greedy(model, tok, prompt, max_new=20, logits_processor=None, steer=None,
           prompt_len=None):
    ids = tok(prompt, return_tensors="pt").input_ids
    gen_kwargs = dict(max_new_tokens=max_new, do_sample=False,
                      pad_token_id=tok.eos_token_id,
                      output_scores=True, return_dict_in_generate=True)
    if logits_processor is not None:
        gen_kwargs["logits_processor"] = [logits_processor]
    if steer is not None:
        steer.attach(gpt2_blocks(model), prompt_len or ids.shape[1])
    try:
        out = model.generate(ids, **gen_kwargs)
    finally:
        if steer is not None:
            steer.detach()
    return out.sequences[0, ids.shape[1]:], out.scores


def compare(base_scores, new_scores):
    """Per-step KL(base||new) and top-1 agreement."""
    kls, flips = [], 0
    for b, n in zip(base_scores, new_scores):
        ls = torch.log_softmax(b.float(), -1)
        ln = torch.log_softmax(n.float(), -1)
        kl = (torch.exp(ls) * (ls - ln)).sum(-1)   # handles (B,V) robustly
        kls.append(float(kl.mean()))
        if int(b.argmax(-1).reshape(-1)[0]) != int(n.argmax(-1).reshape(-1)[0]):
            flips += 1
    return {"mean_kl": sum(kls) / len(kls), "max_kl": max(kls),
            "top1_flips": flips, "steps": len(kls)}


PROMPT = "The main reason a civilisation collapses is"
results = {"model": MODEL, "prompt": PROMPT, "device": "cpu",
           "torch": torch.__version__, "experiments": {}}

t_start = time.time()
tok, model = load()
print("loaded", MODEL, flush=True)

# ---- 0. baseline -------------------------------------------------------- #
t0 = time.time()
base_seq, base_scores = greedy(model, tok, PROMPT, max_new=20)
print("baseline:", repr(tok.decode(base_seq)), flush=True)
results["experiments"]["baseline"] = {
    "text": tok.decode(base_seq), "seconds": round(time.time() - t0, 2)}

# ---- 1. residual-stream steering ---------------------------------------- #
# Build a real contrastive direction at layer 8: "risk / collapse / threat"
# vs "stability / endurance / continuity". Normalised to unit length.
LAYER = 8
pos = [f"The civilisation faces {w}." for w in
       ["collapse", "catastrophe", "decline", "ruin", "extinction", "decay"]]
neg = [f"The civilisation faces {w}." for w in
       ["stability", "continuity", "renewal", "prosperity", "growth", "resilience"]]
t0 = time.time()
v = contrastive_steering_vector(model, tok, pos, neg, LAYER,
                                layer_path=gpt2_blocks)
print("vector built", tuple(v.shape), "norm", float(v.norm()),
      "s", round(time.time() - t0, 1), flush=True)
torch.save(v, os.path.join(OUT, "exp1_steer_vec_L8.pt"))

steer_results = {}
for alpha in [0.0, 2.0, 5.0, 10.0, 20.0]:
    spec = SteeringSpec(layer=LAYER, vector=v, alpha=alpha)
    ctrl = SteeringController([spec])
    seq, scores = greedy(model, tok, PROMPT, max_new=20, steer=ctrl)
    txt = tok.decode(seq)
    steer_results[f"alpha={alpha}"] = {
        "text": txt, "identical_to_baseline": txt == tok.decode(base_seq),
        **compare(base_scores, scores), "hook_fires": ctrl.fire_count}
    print(f"steer a={alpha}:", repr(txt[:70]), flush=True)
results["experiments"]["residual_steering"] = {
    "mechanism": "forward_pre_hook on transformer.h[L], h' = h + alpha*v",
    "layer": LAYER, "vector_source": "contrastive activation addition (6 pairs)",
    "runs": steer_results}

# ---- 2. attention-score intervention ------------------------------------ #
# Try to up-weight the token "collapse"-adjacent span words in the prompt: the
# prompt words "civilisation" (idx 2..3) and "collapses" (4..6) region.
ids = tok(PROMPT).input_ids
tokens = [tok.decode([i]) for i in ids]
print("prompt tokens:", tokens, flush=True)
attn_results = {}
tap = AttentionTap()
for name, span, bias in [
    ("none", None, 0.0),
    ("all_keys_+3", None, 3.0),
    ("civilisation_+5", (1, 3), 5.0),
    ("civilisation_+5_x4", (1, 3), 20.0),
]:
    with attention_tap(tap):
        tap.configure(biases=[AttnBiasSpec(bias=bias, key_span=span)] if bias else [],
                      capture=True)
        seq, scores = greedy(model, tok, PROMPT, max_new=20)
        # per-layer attention mass placed on the selected span, first step
        mass = {}
        for layer, probs in tap.captured.items():
            p = probs[0]
            if span is None:
                mass[layer] = None
            else:
                s, e = span
                mass[layer] = round(float(p[..., s:e].sum(-1).mean()), 4)
    txt = tok.decode(seq)
    attn_results[name] = {"bias": bias, "key_span": span, "text": txt,
                          "identical_to_baseline": txt == tok.decode(base_seq),
                          **compare(base_scores, scores),
                          "span_attention_mass_L0_L5_L11":
                              [mass.get(f"L{i}") for i in (0, 5, 11)]}
    print(f"attn {name}:", repr(txt[:70]), flush=True)
results["experiments"]["attention_score_bias"] = {
    "mechanism": "replaced ALL_ATTENTION_FUNCTIONS['eager']; "
                 "scores += bias on selected key span, then softmax",
    "runs": attn_results}

# ---- 3. logit-space intervention --------------------------------------- #
logit_results = {}
banned = [" because", " due", " when"]
ban_ids = [tok(w).input_ids[-1] for w in banned]
bias = torch.zeros(model.config.vocab_size)
bias[ban_ids] = -20.0
lp = LogitBias(bias)
t0 = time.time()
seq, scores = greedy(model, tok, PROMPT, max_new=20, logits_processor=lp)
logit_results["ban_connectives"] = {
    "banned": banned, "text": tok.decode(seq),
    "identical_to_baseline": tok.decode(seq) == tok.decode(base_seq),
    **compare(base_scores, scores)}
print("logit ban:", repr(tok.decode(seq)[:70]), flush=True)

# windowed logit bias: only suppress during the first 3 steps
lp2 = LogitBias(bias, active_steps=(0, 3))
seq2, scores2 = greedy(model, tok, PROMPT, max_new=20, logits_processor=lp2)
logit_results["ban_connectives_steps_0_3"] = {
    "text": tok.decode(seq2), "identical_to_baseline": tok.decode(seq2) == tok.decode(base_seq),
    **compare(base_scores, scores2)}
print("logit window:", repr(tok.decode(seq2)[:70]), flush=True)
results["experiments"]["logit_intervention"] = {
    "mechanism": "HF LogitsProcessor, z' = z + dz",
    "runs": logit_results}

# ---- 4. multi-layer + composed ----------------------------------------- #
v6 = contrastive_steering_vector(model, tok, pos, neg, 6, layer_path=gpt2_blocks)
combo = SteeringController([
    SteeringSpec(layer=6, vector=v6, alpha=8.0),
    SteeringSpec(layer=LAYER, vector=v, alpha=8.0),
])
seq, scores = greedy(model, tok, PROMPT, max_new=20, steer=combo)
results["experiments"]["multi_layer_steering"] = {
    "mechanism": "two residual interventions, layers 6 and 8, alpha=8 each",
    "text": tok.decode(seq), "hook_fires": combo.fire_count,
    **compare(base_scores, scores)}
print("multi-layer:", repr(tok.decode(seq)[:70]), flush=True)

results["total_seconds"] = round(time.time() - t_start, 1)
path = os.path.join(OUT, "exp1_intervention_surfaces.json")
with open(path, "w") as f:
    json.dump(results, f, indent=2)
print("WROTE", path, flush=True)
