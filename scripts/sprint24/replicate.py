"""Replicate the early-arrival override on fresh transfer and development blocks."""

import argparse
import json
from pathlib import Path

from threadpoolctl import threadpool_limits

from .reliability import evaluate, report
from .slots import _jobs
from .window import train


def run(root: Path):
    with threadpool_limits(limits=1):
        model = train(32000, 201)[0]
        for cohort, offset in (("stable", 60000), ("variable", 70000)):
            blocks = []
            early = retained = 0
            for i in range(6):
                path = root / f"{offset + 256 * i}.jsonl"
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                if len(rows) > 256 or len(rows) % 8:
                    raise ValueError(f"invalid batch {path}")
                retained += len(rows)
                early += sum(delay <= 100 for _, _, delay in rows)
                if rows:
                    blocks.append(evaluate(rows, model, early=True))
            result = {"retained": retained, "early": early, "discarded": 1536 - retained, **report(blocks, early=True)}
            print(json.dumps({cohort: result}), flush=True)
        for first in (1826, 1836):
            blocks = [evaluate(list(_jobs(seed, 2000)), model, early=True) for seed in range(first, first + 10)]
            print(json.dumps({str(first): report(blocks, early=True)}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    run(parser.parse_args().root)
