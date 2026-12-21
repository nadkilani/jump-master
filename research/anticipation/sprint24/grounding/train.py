"""Train only on seeded synthetic crops, fixed schedule, no scene labels."""

from pathlib import Path
import json
import sys
import numpy as np
import torch
from model import net
from locate import normalize


def train(path, out):
    torch.set_num_threads(2)
    torch.manual_seed(23635)
    torch.use_deterministic_algorithms(True)
    with np.load(path, allow_pickle=False) as data:
        x, y = torch.from_numpy(normalize(data["train"])), torch.from_numpy(data["y"])
        val, z = torch.from_numpy(normalize(data["val"])), torch.from_numpy(data["z"])
    model = net()
    opt = torch.optim.AdamW(model.parameters(), lr=0.003)
    steps = 10
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 0.004, epochs=steps, steps_per_epoch=len(y) // 128)
    for epoch in range(steps):
        model.train()
        hits = 0
        for idx in torch.randperm(len(y)).split(128):
            pred = model(x[idx].contiguous(memory_format=torch.channels_last))
            hits += int((pred.argmax(1) == y[idx]).sum())
            loss = torch.nn.functional.cross_entropy(pred, y[idx])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            sched.step()
        model.eval()
        with torch.no_grad():
            score = int((model(val).argmax(1) == z).sum())
        print(json.dumps(dict(epoch=epoch + 1, train=hits, validation=score)), flush=True)
        with out.with_suffix(".tmp").open("wb") as file:
            np.savez_compressed(file, **{k: v.numpy() for k, v in model.state_dict().items()})
        out.with_suffix(".tmp").replace(out)


if __name__ == "__main__":
    train(Path(sys.argv[1]), Path(sys.argv[2]))
