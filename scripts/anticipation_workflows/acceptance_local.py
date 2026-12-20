"""Acceptance for local mode: the #311 observed traces on real local files. Offline.

    python scripts/anticipation_workflows/acceptance_local.py

Works on copies of examples/ in a fresh temporary folder, which it removes, so
the committed examples are never touched. Prints one line per check and exits
0 only if every check passed. Prints no file text and no path.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from workflow_local import LocalInputError  # noqa: E402
from workflow_run import execute_local, prepare_local, run_local_file  # noqa: E402
from workflow_sandbox import sha256  # noqa: E402

OBSERVED = HERE / "traces" / "observed-311"
EXAMPLES = HERE / "examples"
FILES = ("report-draft-v1.md", "report-draft-v2.md", "ledger.csv", "summary.csv")


def main() -> int:
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name:<34} {detail}")

    before = {name: sha256((EXAMPLES / name).read_bytes()) for name in FILES}
    # Resolved: a temp folder named through a short name (RUNNER~1) or a link would be refused as redirected.
    work = Path(tempfile.mkdtemp(prefix="jm-accept-")).resolve()
    try:
        for name in FILES:
            shutil.copyfile(EXAMPLES / name, work / name)
        v1, v2 = str(work / "report-draft-v1.md"), str(work / "report-draft-v2.md")
        ledger, summary = str(work / "ledger.csv"), str(work / "summary.csv")
        ready = OBSERVED / "ready.json"

        s, review = run_local_file(ready, "revisions", v1, v2)
        v = s["verified"] or {}
        check(
            "ready: report draft revisions",
            s["accept"] and s["outcome"] == "review_ready" and s["originals_unchanged"] is True and review is not None,
            f"{s['outcome']} added={v.get('added')} changed={v.get('changed')} overlap={s['scheduler']['overlap']['proven']}",
        )

        s, review = run_local_file(ready, "exports", ledger, summary)
        v = s["verified"] or {}
        check(
            "ready: paired CSV, same scheduler",
            s["accept"] and s["outcome"] == "review_ready" and v.get("reconciled") is True,
            f"{s['outcome']} accounts={v.get('accounts')} total_cents={v.get('total_cents')}",
        )

        # Paths that do not exist: had the gate looked at them, it would have refused them as missing.
        for name, want in (("late", "abstain"), ("conflict", "ask")):
            s, review = run_local_file(
                OBSERVED / f"{name}.json", "revisions", str(work / "no-1.md"), str(work / "no-2.md")
            )
            check(
                f"{name}: refused before data access",
                s["outcome"] == want and s["data_accessed"] is False and review is None and s["scheduler"] is None,
                f"{s['outcome']} ({s['replay_reason']}) data_accessed={s['data_accessed']}",
            )

        prep = prepare_local(ready, "revisions", v1, v2)
        with Path(v2).open("ab") as handle:
            handle.write(b"A late edit.\n")
        s, review = execute_local(prep)
        check(
            "source edited after selection",
            s["outcome"] == "withheld" and review is None and s["reason"] == "intake-rev-2:source_changed",
            f"{s['outcome']} {s['reason']}",
        )

        s2, _ = run_local_file(ready, "revisions", v1, v2)
        check(
            "re-selected after the edit",
            s2["outcome"] == "review_ready" and s2["inputs"]["right"]["sha256"] != before["report-draft-v2.md"],
            f"{s2['outcome']} right sha256 changed={s2['inputs']['right']['sha256'] != before['report-draft-v2.md']}",
        )

        link = work / "link.md"
        try:
            os.symlink(v1, link)
        except OSError:
            check("link refused", True, "skipped: cannot make a link here")
        else:
            try:
                run_local_file(ready, "revisions", str(link), v2)
                check("link refused", False, "a link was accepted")
            except LocalInputError as exc:
                check("link refused", exc.code == "link", str(exc))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    after = {name: sha256((EXAMPLES / name).read_bytes()) for name in FILES}
    check("committed examples unchanged", after == before, f"{len(after)} files, same SHA-256")
    check("temporary folder removed", not work.exists(), "")
    failed = sum(not ok for _, ok, _ in results)
    print(f"{len(results) - failed}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
