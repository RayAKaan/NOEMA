import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

M = "Qwen/Qwen2.5-0.5B-Instruct"
tok = AutoTokenizer.from_pretrained(M)
m = AutoModelForCausalLM.from_pretrained(M, dtype=torch.bfloat16, low_cpu_mem_usage=True)
m.eval()
msgs = [{"role": "user", "content": "In one sentence, why do civilisations decay?"}]
enc = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt",
                              return_dict=True)
ids = enc["input_ids"]
t0 = time.time()
with torch.no_grad():
    out = m.generate(ids, max_new_tokens=40, do_sample=False, pad_token_id=tok.eos_token_id)
print("gen_s", round(time.time() - t0, 1), "prompt_tokens", ids.shape[1])
print("CHAT:", tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True))
