"""Experiment 6 (Phase 0.5 audit) — re-test the attention-span finding, which was
mislabelled in exp1.

THE AUDIT FINDING
-----------------
exp1 ran an attention-span bias on `key_span=(1,3)` and labelled it
"civilisation_+5". That label is wrong. The prompt
    "The main reason a civilisation collapses is"
tokenises to 7 tokens:
    0 'The'  1 ' main'  2 ' reason'  3 ' a'  4 ' civilisation'  5 ' collapses'  6 ' is'
so span (1,3) covers " main reason" — NOT "civilisation" (index 4).

This experiment asks: does the *conclusion* survive the correction? The conclusion was
"span-selective attention bias at any effective strength collapses the model into
repetition." A wrong label could mean the effect is specific to those tokens, or it could
mean the effect is generic to span-selective bias.

We test several spans, including the correct "civilisation" token, plus a control where we
bias a span but with a strength too small to matter.

This is also direct evidence for product risk R-10 (token<->span mapping): if the
implementer of the product makes this mistake, the user clicks a word and the model
emphasises a different one, silently.
"""
from __future__ import annotations

import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(__file__))
from hooks import AttentionTap, AttnBiasSpec, attention_tap

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
os.makedirs(OUT, exist_ok=True)
MODEL = "gpt2"
PROMPT = "The main reason a civilisation collapses is"

from transformers import AutoModelForCausalLM, AutoTokenizer

torch.manual_seed(0)
tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float32)
model.config._attn_implementation = "eager"
model.eval()

ids = tok(PROMPT, return_tensors="pt").input_ids
tokens = [tok.decode([i]) for i in ids[0].tolist()]
assert tokens[4] == " civilisation", tokens


@torch.no_grad()
def gen(bias=0.0, span=None, max_new=20):
    tap = AttentionTap()
    with attention_tap(tap):
        tap.configure(biases=[AttnBiasSpec(bias=bias, key_span=span)] if bias else [],
                      capture=False)
        out = model.generate(ids, max_new_tokens=max_new, do_sample=False,
                             pad_token_id=tok.eos_token_id, output_scores=True,
                             return_dict_in_generate=True)
    return tok.decode(out.sequences[0, ids.shape[1]:]), out.scores


base_text, base_scores = gen()
res = {"model": MODEL, "prompt": PROMPT, "tokens": tokens,
       "audit_finding": "exp1's span (1,3) covers ' main reason', not 'civilisation' (idx 4)",
       "baseline": base_text, "runs": {}}


def kl_vs_base(scores):
    kls = []
    for b, n in zip(base_scores, scores):
        ls, ln = torch.log_softmax(b.float(), -1), torch.log_softmax(n.float(), -1)
        kls.append(float((torch.exp(ls) * (ls - ln)).sum(-1).mean()))
    return round(sum(kls) / len(kls), 4)


CASES = [
    ("span(1,3) relabelled -- what exp1 actually did", (1, 3), 5.0),
    ("span(4,5) 'civilisation' -- what exp1 claimed to do", (4, 5), 5.0),
    ("span(5,6) 'collapses'", (5, 6), 5.0),
    ("span(6,7) 'is'", (6, 7), 5.0),
    ("span(0,7) whole prompt", (0, 7), 5.0),
    ("span(4,5) tiny bias 0.1", (4, 5), 0.1),
    ("span(4,5) bias 1.0", (4, 5), 1.0),
    ("span(4,5) bias 2.0", (4, 5), 2.0),
    ("span(4,5) NEGATIVE bias -5", (4, 5), -5.0),
]

for name, span, bias in CASES:
    txt, sc = gen(bias=bias, span=span)
    same = txt == base_text
    res["runs"][name] = {"span": span, "bias": bias, "text": txt[:90],
                         "identical_to_baseline": same, "mean_kl": kl_vs_base(sc)}
    print(f"{name:52s} KL={kl_vs_base(sc):7.4f} same={same!s:5s} {txt[:44]!r}", flush=True)

# Does degeneration depend on WHICH span, or on span-selectivity itself?
deg = [k for k, v in res["runs"].items() if "reason reason" in v["text"] or
       (" reason" in v["text"][:40])]
res["conclusion"] = {
    "degenerate_runs": deg,
    "which_spans_degenerate": "see above",
    "does_conclusion_survive_mislabelling": None,
}
res["conclusion"]["does_conclusion_survive_mislabelling"] = (
    "yes" if len(deg) >= 2 else "no")

path = os.path.join(OUT, "exp6_attention_span_audit.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)
print("\nDEGENERATE:", deg)
print("WROTE", path)
