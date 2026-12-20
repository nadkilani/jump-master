"""Score the worker from one commit, in a disposable copy. Offline; changes nothing here.

    python scripts/parallel_review_bench/demo.py                 # the #316 worker at 592666a
    python scripts/parallel_review_bench/demo.py REV --smoke     # another commit; extra arguments go to the bench

It exports that commit's src/ with `git archive` into a new temporary folder, copies this
benchmark next to it, runs the benchmark there with the same Python, prints a short summary on
stderr and the scoreboard on stdout, and deletes the folder. The commit must already be in the
local repository (`git fetch origin REV`). The exit code is the benchmark's.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_REV = "592666a219ca8a95b249e54206d9a8eeba1b15c2"


def main(argv: list[str]) -> int:
    rev = argv[0] if argv and not argv[0].startswith("-") else DEFAULT_REV
    extra = argv[1:] if argv and not argv[0].startswith("-") else argv
    found = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", rev + "^{commit}"], capture_output=True, text=True
    )
    if found.returncode != 0:
        print(f"commit {rev} is not in this repository; run: git fetch origin {rev}", file=sys.stderr)
        return 2
    commit = found.stdout.strip()
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "--format=tar", commit, "src"], capture_output=True, check=True
    ).stdout
    with tempfile.TemporaryDirectory(prefix="prb-demo-") as base:
        copy = Path(base)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            if hasattr(tarfile, "data_filter"):
                tar.extractall(copy, filter="data")
            else:  # Python before 3.11.4; the archive comes from this repository's own history
                tar.extractall(copy)
        bench = copy / "scripts" / "parallel_review_bench"
        shutil.copytree(HERE, bench, ignore=shutil.ignore_patterns("__pycache__"))
        proc = subprocess.run([sys.executable, str(bench), *extra], capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    try:
        board = json.loads(proc.stdout)
    except ValueError:
        return proc.returncode
    print(
        f"worker {commit[:7]}, {board['review_format']} format: {board['pass']}/{board['cases']} pass; "
        f"failures {[(f['id'], f['why']) for f in board['failures']]}",
        file=sys.stderr,
    )
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
