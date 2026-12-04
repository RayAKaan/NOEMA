"""Probe: is ALL_ATTENTION_FUNCTIONS resolution cached, making per-run
install/uninstall unsafe? This is a real correctness question for the
Intervention Compiler — if the patch is process-global and sticky, then
attention intervention cannot be scoped to a single request naively.
"""
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS

tok = AutoTokenizer.from_pretrained("gpt2")
model = AutoModelForCausalLM.from_pretrained("gpt2", dtype=torch.float32)
model.config._attn_implementation = "eager"
model.eval()
ids = tok("The main reason a civilisation collapses is", return_tensors="pt").input_ids


def run(tag):
    with torch.no_grad():
        out = model.generate(ids, max_new_tokens=12, do_sample=False,
                             pad_token_id=tok.eos_token_id)
    txt = tok.decode(out[0, ids.shape[1]:])
    print(f"{tag:28s} {txt!r}", flush=True)
    return txt


base = run("clean")

orig = ALL_ATTENTION_FUNCTIONS.get("eager")


def patched(module, query, key, value, attention_mask, scaling=None,
            dropout=0.0, **kw):
    if scaling is None:
        scaling = query.size(-1) ** -0.5
    scores = torch.matmul(query, key.transpose(-1, -2)) * scaling
    if attention_mask is not None:
        scores = scores + attention_mask
    scores[..., 1:3] += 20.0          # hard bias on prompt tokens 1..2
    p = torch.softmax(scores, dim=-1).type(value.dtype)
    return torch.matmul(p, value).transpose(1, 2), p


ALL_ATTENTION_FUNCTIONS.register("eager", patched)
biased = run("patched")

ALL_ATTENTION_FUNCTIONS.register("eager", orig)
after = run("after_restore")

print("\nRESULT: contamination =", after != base,
      "| restore_effective =", after == base)
print("get_interface is cached?", hasattr(ALL_ATTENTION_FUNCTIONS.get_interface, "cache_info"))
