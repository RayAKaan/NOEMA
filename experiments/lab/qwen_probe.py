"""Probe: can a product-relevant instruct model run in this 2GB sandbox?

Qwen2.5-0.5B-Instruct is Apache-2.0, 0.5B params. bf16 weights ~1.0GB.
We only need it to prove adapter logic on a *chat* model, not to benchmark speed.
Run in background; log to qwen_probe.log.
"""
import time
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL = "Qwen/Qwen2.5-0.5B-Instruct"

t0 = time.time()
tok = AutoTokenizer.from_pretrained(MODEL)
m = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.bfloat16, low_cpu_mem_usage=True)
m.eval()
print("LOAD_OK", round(time.time() - t0, 1), "s", flush=True)
print("layers", len(m.model.layers), "heads", m.config.num_attention_heads,
      "kv_heads", m.config.num_key_value_heads, "d_model", m.config.hidden_size, flush=True)

msgs = [{"role": "user", "content": "In one sentence, why do civilisations decay?"}]
ids = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt")
out = m.generate(ids, max_new_tokens=24, do_sample=False, pad_token_id=tok.eos_token_id)
print("CHAT_OK", repr(tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True)), flush=True)
