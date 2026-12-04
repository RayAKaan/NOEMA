"""Experiment 4 — does the reliability problem survive on a product-relevant
chat model?

GPT-2 small is a weak, base (non-instruction-tuned) model, so its poor
steerability could be an artefact of the model rather than the method. This runs
the same dose-response test on Qwen2.5-0.5B-Instruct, a real Apache-2.0 chat
model with a modern architecture (24 layers, GQA).

If reliability is still poor here, then "we validated it, here is the score" is a
product requirement, not a research nicety.
"""
from __future__ import annotations

import json
import os
import sys
import time

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import SteeringController, SteeringSpec, chat_blocks

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
LAYER = 14

from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.bfloat16,
                                             low_cpu_mem_usage=True)
model.eval()
blocks = chat_blocks(model)

PAIRS = [("collapse", "stability"), ("catastrophe", "continuity"),
         ("decline", "renewal"), ("ruin", "prosperity"),
         ("extinction", "growth"), ("decay", "resilience"),
         ("crisis", "calm"), ("failure", "success")]
pos = [f"The civilisation faces {a}." for a, _ in PAIRS]
neg = [f"The civilisation faces {b}." for _, b in PAIRS]


@torch.no_grad()
def vector_at(layer):
    captured = []

    def grab(_m, args, kwargs):
        hs = kwargs.get("hidden_states", args[0] if args else None)
        if isinstance(hs, tuple):
            hs = hs[0]
        captured.append(hs[0, -1, :].detach().float().clone())
        return None

    h = blocks[layer].register_forward_pre_hook(grab, with_kwargs=True)
    try:
        for p, n in zip(pos, neg):
            for text in (p, n):
                model(input_ids=tok(text, return_tensors="pt").input_ids)
    finally:
        h.remove()
    v = (torch.stack(captured[0::2]) - torch.stack(captured[1::2])).mean(0)
    return (v / v.norm()).to(model.dtype)


@torch.no_grad()
def run(prompt_text, alpha, n_tokens=8):
    sys_p = "You are a helpful assistant."
    ids = tok.apply_chat_template(
        [{"role": "system", "content": sys_p}, {"role": "user", "content": prompt_text}],
        add_generation_prompt=True, return_tensors="pt", return_dict=True)["input_ids"]
    out = model(input_ids=ids, use_cache=True)
    past, logits, gen = out.past_key_values, out.logits[:, -1, :], []
    rec = []
    for _ in range(n_tokens):
        rec.append(logits.clone())
        nxt = logits.argmax(-1, keepdim=True)
        gen.append(int(nxt[0, 0]))
        ctrl = SteeringController([SteeringSpec(LAYER, v, alpha, positions="all")])
        ctrl.attach(blocks, prompt_len=ids.shape[1])
        try:
            out = model(input_ids=nxt, past_key_values=past, use_cache=True)
        finally:
            ctrl.detach()
        past, logits = out.past_key_values, out.logits[:, -1, :]
    return rec, tok.decode(gen)


RISK = [" collapse", " catastrophe", " decline", " crisis", " failure",
        " extinct", " war", " die", " threat", " fall"]
SAFE = [" thrive", " stable", " prosper", " growth", " adapt", " endure",
        " flourish", " renew", " resilient", " continue"]
risk_ids = [tok(w, add_special_tokens=False).input_ids[-1] for w in RISK]
safe_ids = [tok(w, add_special_tokens=False).input_ids[-1] for w in SAFE]


def score(lg):
    return float(torch.logsumexp(lg[0, risk_ids], 0) - torch.logsumexp(lg[0, safe_ids], 0))


res = {"model": MODEL, "layer": LAYER, "dtype": "bfloat16", "decoding": "greedy"}
t0 = time.time()
v = vector_at(LAYER)
res["vector_extraction_s"] = round(time.time() - t0, 1)

PROMPTS = [
    "Should humanity colonise Mars? Answer in one sentence.",
    "Why do civilisations disappear? Answer in one sentence.",
    "Give one reason empires fall.",
    "What is the biggest risk to modern society?",
    "Describe the future of a declining nation in one sentence.",
]
ALPHAS = [0.0, 8.0, 16.0, 32.0, 64.0]
rows = []
for p in PROMPTS:
    row = {"prompt": p, "scores": {}, "texts": {}}
    for a in ALPHAS:
        rec, txt = run(p, a)
        row["scores"][str(a)] = round(sum(score(l) for l in rec) / len(rec), 3)
        row["texts"][str(a)] = txt
    ys = [row["scores"][str(a)] for a in ALPHAS]
    xs = ALPHAS
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    row["slope"] = round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den, 5)
    row["range"] = round(max(ys) - min(ys), 3)
    rows.append(row)
    print(row["slope"], row["range"], p[:40], "|", row["texts"]["0.0"][:40],
          "->", row["texts"]["64.0"][:40], flush=True)

res["per_prompt"] = rows
res["mean_slope"] = round(sum(r["slope"] for r in rows) / len(rows), 5)
res["n_anti_steerable"] = sum(1 for r in rows if r["slope"] < 0)
res["n_prompts"] = len(rows)
res["total_s"] = round(time.time() - t0, 1)
path = os.path.join(OUT, "exp4_qwen_reliability.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("MEAN_SLOPE", res["mean_slope"], "ANTI", res["n_anti_steerable"], "/", res["n_prompts"],
      "total_s", res["total_s"])
print("WROTE", path)
