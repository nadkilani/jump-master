"""Create each desktop case, get a reply, score it. Offline; starts no process.

    python scripts/parallel_review_bench/desktop_example.py

The reply here comes from `freefall.parallel_review.request` in this process, standing in for
the desktop: a Windows harness puts the review or error the WPF app showed in its place. The
worker is the first `freefall` on the import path, else this checkout's src/. To score another
commit's worker, put an export of its src/ first on PYTHONPATH. Prints one JSON line; exit 0
when every case passes.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parents[1] / "src"))

from prb_desktop import case_ids, create_case, score_case  # noqa: E402


def desktop_reply(case: dict) -> tuple[str, bool]:
    """Stand-in for the WPF app: (text shown, whether it was a refusal)."""
    from freefall import parallel_review

    try:
        return parallel_review.request(json.dumps({"version": 1, **case}).encode())["review"], False
    except parallel_review.WorkerFailed as exc:
        return str(exc), True


def main() -> int:
    scores = {}
    for case_id in case_ids():
        with tempfile.TemporaryDirectory(prefix="prb-desktop-") as folder:
            case = create_case(case_id, folder)
            text, refused = desktop_reply(case)
        scores[case_id] = score_case(case_id, text, refused)
    failed = {k: v["why"] for k, v in scores.items() if not v["ok"]}
    print(json.dumps({"cases": len(scores), "pass": len(scores) - len(failed), "failures": failed}))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
