"""Experiment 10 (Phase 0.5) — verify the NNsight claim instead of trusting its docs.

My Phase 0 report (R7) asserted, from documentation only:
  (a) NNsight can read/write residual-stream activations at named layers
  (b) it exposes per-generation-step iteration (`tracer.iter[slice]`)
  (c) it exposes final logits (`model.logits`) for logit-space work
  (d) a `VLLM` wrapper exists with a compatible trace API

(a)-(c) are testable on CPU with GPT-2 right now. (d) is not (needs GPU) and must stay
marked unverified. This script tests what can be tested, and records exact version numbers
so the claim is pinned to an artefact rather than a web page.

The point is not to admire the library: it is to establish whether NOEMA can standardise on
its API for the production adapter, or must write its own hooks.
"""
from __future__ import annotations

import json
import os

import torch

OUT = os.path.join(os.path.dirname(__file__), "..", "results")
os.makedirs(OUT, exist_ok=True)

import nnsight
from nnsight import LanguageModel

res = {"nnsight_version": nnsight.__version__,
       "torch_version": torch.__version__,
       "checks": {}, "errors": {}}

model = LanguageModel("openai-community/gpt2", device_map="cpu", dispatch=True)
PROMPT = "The main reason a civilisation collapses is"

# --------------------------------------------------------------------------- #
# (a) read residual stream at a named layer
# --------------------------------------------------------------------------- #
try:
    with model.trace(PROMPT):
        hs = model.transformer.h[6].output.save()
    res["checks"]["a_read_residual"] = {
        "ok": True, "shape": list(hs.shape),
        "norm_last": round(float(hs[0, -1, :].norm()), 4),
        "note": "transformers.h[6].output is the residual stream AFTER block 6; in nnsight 0.8.2 .output is the raw (1,T,d) tensor (0.6 docs show [0] first)"}
except Exception as e:  # noqa: BLE001
    res["checks"]["a_read_residual"] = {"ok": False}
    res["errors"]["a"] = f"{type(e).__name__}: {e}"

# --------------------------------------------------------------------------- #
# (b) write residual stream (steering) via NNsight's API
# --------------------------------------------------------------------------- #
try:
    V = torch.randn(768)
    V = V / V.norm()
    ALPHA = 4.0
    with model.trace(PROMPT):
        model.transformer.h[6].output[:] += (ALPHA * V).to(hs.dtype)
        out = model.output.logits.save()
    res["checks"]["b_write_residual"] = {
        "ok": True, "logits_shape": list(out.shape),
        "top1": int(out[0, -1, :].argmax())}
except Exception as e:  # noqa: BLE001
    res["checks"]["b_write_residual"] = {"ok": False}
    res["errors"]["b"] = f"{type(e).__name__}: {e}"

# --------------------------------------------------------------------------- #
# (b2) equivalence check: does NNsight's write produce the same effect as raw hooks?
# This is the important one. If the two mechanisms differ, my CPU experiments do not
# transfer to the production adapter.
# --------------------------------------------------------------------------- #
try:
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from hooks import SteeringController, SteeringSpec

    hf = AutoModelForCausalLM.from_pretrained("gpt2", dtype=torch.float32)
    hf.eval()
    tok = AutoTokenizer.from_pretrained("gpt2")
    ids = tok(PROMPT, return_tensors="pt").input_ids

    with torch.no_grad():
        ctrl = SteeringController([SteeringSpec(6, V, ALPHA, positions="last")])
        ctrl.attach(hf.transformer.h, prompt_len=ids.shape[1])
        try:
            hf_logits = hf(input_ids=ids).logits
        finally:
            ctrl.detach()

    # same intervention through nnsight: only the LAST position
    with model.trace(PROMPT) as tracer:
        h = model.transformer.h[6].output
        h[:, -1, :] = h[:, -1, :] + (ALPHA * V).to(h.dtype)
        nn_logits = model.output.logits.save()

    d = (hf_logits[0, -1, :].float() - nn_logits[0, -1, :].float()).abs().max().item()
    res["checks"]["b2_equivalence"] = {
        "ok": d < 1e-3, "max_abs_logit_diff": round(d, 6),
        "note": "raw hooks (dev adapter) vs nnsight (prod adapter) must agree, otherwise "
                "every measured effect in this project is adapter-specific"}
except Exception as e:  # noqa: BLE001
    res["checks"]["b2_equivalence"] = {"ok": False}
    res["errors"]["b2"] = f"{type(e).__name__}: {e}"

# --------------------------------------------------------------------------- #
# (c) per-step iteration during generation (the dynamic-steering primitive)
# --------------------------------------------------------------------------- #
try:
    steps = []
    with model.trace(PROMPT) as tracer:
        logits_seq = list().save()
        for step in tracer.iter[:5]:
            logits_seq.append(model.output.logits)
        out2 = model.output.logits.save()
    res["checks"]["c_per_step_iter"] = {
        "ok": len(logits_seq) >= 1,
        "n_saved": len(logits_seq),
        "note": "tracer.iter[:5] should run the body on 5 generation steps"}
except Exception as e:  # noqa: BLE001
    res["checks"]["c_per_step_iter"] = {"ok": False}
    res["errors"]["c"] = f"{type(e).__name__}: {e}"

# --------------------------------------------------------------------------- #
# (d) does the VLLM wrapper exist as an importable, documented surface?
# --------------------------------------------------------------------------- #
try:
    from nnsight.modeling.vllm import VLLM  # noqa: F401
    res["checks"]["d_vllm_wrapper"] = {
        "ok": True, "importable": True,
        "note": "importable; NOT executed (needs GPU). Existence proven, behaviour not."}
except Exception as e:  # noqa: BLE001
    res["checks"]["d_vllm_wrapper"] = {"ok": False, "importable": False}
    res["errors"]["d"] = f"{type(e).__name__}: {e}"

ok = [k for k, v in res["checks"].items() if v.get("ok")]
res["summary"] = {
    "verified": ok,
    "unverified": [k for k, v in res["checks"].items() if not v.get("ok")],
    "conclusion": None,
}

path = os.path.join(OUT, "exp10_nnsight_verify.json")
with open(path, "w") as f:
    json.dump(res, f, indent=2)

print("nnsight", res["nnsight_version"])
for k, v in res["checks"].items():
    print(f"  {'PASS' if v.get('ok') else 'FAIL'}  {k}  "
          f"{ {kk: vv for kk, vv in v.items() if kk != 'ok'} }")
if res["errors"]:
    print("\nERRORS:")
    for k, v in res["errors"].items():
        print(f"  [{k}] {v}")
print("\nWROTE", path)
