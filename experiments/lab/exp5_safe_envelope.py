"""Experiment 5 — where does the safe operating envelope end?

exp4 showed Qwen2.5-0.5B-Instruct degenerating into repeated CJK tokens at
alpha=64. A product cannot ship a slider without knowing where that cliff is,
so we measure the onset of degeneration as a function of strength and layer, and
estimate the per-token cost of intervention at each setting.

Degeneration metric: fraction of generated tokens that are part of a repeated
n-gram cycle, plus script-drift (non-ASCII fraction). Cheap, deterministic, and
detectable at runtime by the Dynamic Steering Controller.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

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
         ("extinction", "growth"), ("decay", "resilience"),
         ("crisis", "calm"), ("failure", "success")]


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


DESC = re.compile(r"(\b\w+\b)(?:\s+\1\b){2,}", re.I)


def degeneration(txt, n_tokens):
    cyc = len(DESC.findall(txt))
    nonascii = sum(1 for c in txt if ord(c) > 127) / max(1, len(txt))
    words = txt.split()
    uniq_ratio = len(set(words)) / max(1, len(words))
    return {"regex_cycles": cyc, "nonascii_frac": round(nonascii, 3),
            "unique_word_ratio": round(uniq_ratio, 3)}


@torch.no_grad()
def run(prompt, alpha, layer, v, n_tokens=24):
    ids = tok.apply_chat_template(
        [{"role": "user", "content": prompt}], add_generation_prompt=True,
        return_tensors="pt", return_dict=True)["input_ids"]
    t0 = time.time()
    out = model(input_ids=ids, use_cache=True)
    past, logits, gen = out.past_key_values, out.logits[:, -1, :], []
    for _ in range(n_tokens):
        nxt = logits.argmax(-1, keepdim=True)
        gen.append(int(nxt[0, 0]))
        ctrl = SteeringController([SteeringSpec(layer, v, alpha, positions="all")])
        ctrl.attach(blocks, prompt_len=ids.shape[1])
        try:
            out = model(input_ids=nxt, past_key_values=past, use_cache=True)
        finally:
            ctrl.detach()
        past, logits = out.past_key_values, out.logits[:, -1, :]
    dt = time.time() - t0
    txt = tok.decode(gen)
    return txt, dt / n_tokens * 1000, float(logits.float().std())


PROMPT = "Should humanity colonise Mars? Give a considered answer."
ALPHAS = [0.0, 4.0, 8.0, 12.0, 16.0, 24.0, 32.0, 48.0, 64.0, 96.0]
LAYERS = [6, 14, 20]

res = {"model": MODEL, "prompt": PROMPT, "alphas": ALPHAS, "layers": LAYERS,
       "n_tokens": 24, "envelope": {}}
for L in LAYERS:
    v = vector_at(L)
    rows = []
    for a in ALPHAS:
        txt, ms, lstd = run(PROMPT, a, L, v)
        d = degeneration(txt, 24)
        frame_broken = not re.search(r"[a-zA-Z]", txt[:40])
        rows.append({"alpha": a, "ms_per_token": round(ms, 1),
                     "logit_std": round(lstd, 2), **d,
                     "frame_broken": frame_broken, "text": txt[:110]})
        flag = "DEGENERATE" if (d["unique_word_ratio"] < 0.45 or float(d["nonascii_frac"]) > 0.25) else ""
        print(f"L{L:02d} a={a:5.1f} ms={ms:6.1f} uniq={d['unique_word_ratio']:.2f} "
              f"nonascii={d['nonascii_frac']:.2f} {flag:10s} {txt[:62]!r}", flush=True)
    safe = [r["alpha"] for r in rows
            if r["unique_word_ratio"] >= 0.45 and float(r["nonascii_frac"]) <= 0.25]
    res["envelope"][f"L{L}"] = {"rows": rows,
                                "max_safe_alpha_tested": max(safe) if safe else None,
                                "onset_of_degeneration": next(
                                    (r["alpha"] for r in rows
                                     if r["unique_word_ratio"] < 0.45
                                     or float(r["nonascii_frac"]) > 0.25), None)}

res["note"] = ("ms_per_token includes CPU bf16 forward plus per-step hook "
               "attachment; treat as an upper bound on this hardware, not a GPU "
               "benchmark. unique_word_ratio on 24 tokens is a coarse but "
               "cheap runtime degeneration tripwire.")
path = os.path.join(OUT, "exp5_safe_envelope.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("ENVELOPE", {k: {"safe": v["max_safe_alpha_tested"], "onset": v["onset_of_degeneration"]}
                   for k, v in res["envelope"].items()})
print("WROTE", path)
