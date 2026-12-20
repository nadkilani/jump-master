"""Run one observer trace through a verified local workflow. Offline.

    python scripts/anticipation_workflows --trace FILE [--workflow exports|revisions]
        [--fault NAME] [--workers N] [--compact] [--show-review]
    python scripts/anticipation_workflows --trace FILE --workflow revisions
        --left BEFORE.txt --right AFTER.txt [--workers N] [--compact] [--show-review]

Without --left/--right the inputs are synthetic. With both, they are the two
named local files, read only and only if the replay says notify.

Prints one JSON summary on stdout. Exit 0 when the run ended as it should for
its trace (and fault) (`accept`), 1 when it did not, 2 for a trace that is not
exactly replay format 1 or a refused input or option (message on stderr,
nothing on stdout).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workflow_plans import WORKFLOWS  # noqa: E402
from workflow_local import LocalInputError  # noqa: E402
from workflow_run import ReplayError, run_file, run_local_file  # noqa: E402
from workflow_scheduler import MAX_WORKERS, WorkflowError  # noqa: E402
from workflow_workers import FAULTS  # noqa: E402


def _workers(text: str) -> int:
    value = int(text)
    if not 1 <= value <= MAX_WORKERS:
        raise argparse.ArgumentTypeError(f"must be 1 to {MAX_WORKERS}")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anticipation_workflows", description=__doc__.splitlines()[0])
    parser.add_argument("--trace", type=Path, required=True, help="a replay format 1 file")
    parser.add_argument("--workflow", choices=WORKFLOWS, default="exports")
    parser.add_argument("--fault", choices=FAULTS, help="inject one synthetic fault (synthetic mode only)")
    parser.add_argument("--left", metavar="FILE", help="local mode: the earlier revision, or the ledger CSV")
    parser.add_argument("--right", metavar="FILE", help="local mode: the later revision, or the summary CSV")
    parser.add_argument("--workers", type=_workers, default=4)
    parser.add_argument("--compact", action="store_true", help="one line of JSON")
    parser.add_argument("--show-review", action="store_true", help="also print a verified review on stderr")
    args = parser.parse_args(argv)
    local = args.left is not None or args.right is not None
    if local and (args.left is None or args.right is None):
        parser.error("local mode needs both --left and --right")
    if local and args.fault is not None:
        parser.error("--fault applies to synthetic inputs only")
    try:
        if local:
            summary, review = run_local_file(args.trace, args.workflow, args.left, args.right, args.workers)
        else:
            summary, review = run_file(args.trace, args.workflow, args.fault or "none", args.workers)
    except (ReplayError, WorkflowError, LocalInputError) as exc:
        print(f"rejected: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, separators=(",", ":")) if args.compact else json.dumps(summary, indent=2))
    if args.show_review and review is not None:
        print(review.decode("utf-8"), file=sys.stderr, end="")
    return 0 if summary["accept"] else 1


if __name__ == "__main__":
    sys.exit(main())
