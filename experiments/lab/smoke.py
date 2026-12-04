import time
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

t0 = time.time()
tok = AutoTokenizer.from_pretrained("gpt2")
m = AutoModelForCausalLM.from_pretrained("gpt2", dtype=torch.float32)
m.eval()
print("load_s", round(time.time() - t0, 1),
      "params_M", round(sum(p.numel() for p in m.parameters()) / 1e6, 1))
print("n_layers", len(m.transformer.h), "n_heads", m.config.n_head, "d_model", m.config.n_embd)

ids = tok("The reason civilisations collapse is", return_tensors="pt").input_ids
torch.manual_seed(0)
t0 = time.time()
out = m.generate(ids, max_new_tokens=16, do_sample=False, pad_token_id=tok.eos_token_id)
print("gen_s", round(time.time() - t0, 2))
print(repr(tok.decode(out[0][ids.shape[1]:])))
