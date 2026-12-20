"""Score freefall.parallel_review on 100 seeded, synthetic cases. Offline.

    python scripts/parallel_review_bench                 # all 100 cases, JSON on stdout
    python scripts/parallel_review_bench --smoke         # the first 10
    python scripts/parallel_review_bench --out score.json
    python scripts/parallel_review_bench --case 40 --show   # one case, its synthetic inputs on stderr
    python scripts/parallel_review_bench --review-format historical   # score the earlier display format

Exit 0 when every case passes, 1 when any fails, 2 for bad arguments.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from prb_cases import SMOKE, build_cases
from prb_oracle import FORMATS
from prb_run import run_all

DEFAULT_SEED = 316


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parallel_review_bench", description=__doc__.splitlines()[0])
    parser.add_argument("--smoke", action="store_true", help=f"run the first {SMOKE} cases only")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--case", type=int, action="append", metavar="ID", help="run only this case (repeatable)")
    parser.add_argument("--show", action="store_true", help="print the chosen cases' synthetic inputs on stderr")
    parser.add_argument("--out", type=Path, help="also write the scoreboard to this file")
    parser.add_argument("--budget-s", type=float, default=600.0, help="stop starting new cases after this")
    parser.add_argument(
        "--review-format",
        choices=FORMATS,
        default=FORMATS[0],
        help="the revisions display format to score: the desktop format (default) or the historical one",
    )
    args = parser.parse_args(argv)
    if not 0 < args.budget_s <= 3600:
        parser.error("--budget-s must be above 0 and at most 3600")
    cases = build_cases(args.seed)
    if args.case:
        unknown = set(args.case) - {c.id for c in cases}
        if unknown:
            parser.error(f"no case {sorted(unknown)}")
        cases = [c for c in cases if c.id in args.case]
    elif args.smoke:
        cases = cases[:SMOKE]
    if args.show:
        for c in cases:
            print(
                json.dumps(
                    {
                        "id": c.id,
                        "cat": c.cat,
                        "note": c.note,
                        "left": repr(c.left),
                        "right": repr(c.right),
                        "stale": repr(c.stale),
                    },
                    ensure_ascii=False,
                ),
                file=sys.stderr,
            )
    board = run_all(cases, args.seed, args.smoke, args.budget_s, args.review_format)
    text = json.dumps(board, separators=(",", ":"), ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")
    return 0 if board["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
