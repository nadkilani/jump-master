"""Tinker trains q, k and v of the linear attention apart; llama.cpp's converter wants them as one.

`python merge_layers.py ADAPTER_DIR OUT_DIR`, then llama.cpp's convert_lora_to_gguf.py on OUT_DIR.
"""

import sys
import json
import re
import torch
from safetensors.torch import load_file, save_file
import os

src, dst = sys.argv[1:]
os.makedirs(dst, exist_ok=True)
d = load_file(src + "/adapter_model.safetensors")
o = {}
for k, v in d.items():
    if not re.search(r"in_proj_[qkv]\.", k):
        o[k] = v.contiguous()
        continue
    if "in_proj_q.lora_A" in k:
        b = k.replace("in_proj_q.lora_A.weight", "")
        A = [d[b + f"in_proj_{x}.lora_A.weight"] for x in "qkv"]
        B = [d[b + f"in_proj_{x}.lora_B.weight"] for x in "qkv"]
        o[b + "in_proj_qkv.lora_A.weight"] = torch.cat(A, 0).contiguous()
        o[b + "in_proj_qkv.lora_B.weight"] = (3 * torch.block_diag(*B)).contiguous()  # rank 96, so x3 keeps the scale
save_file(o, dst + "/adapter_model.safetensors")
c = json.load(open(src + "/adapter_config.json"))
c["base_model_name_or_path"] = "Qwen/Qwen3.5-4B"
json.dump(c, open(dst + "/adapter_config.json", "w"))
print(len(o))
