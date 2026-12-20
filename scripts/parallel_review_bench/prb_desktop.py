"""Score a review the desktop showed against the same generated truth as the benchmark.

An external harness drives the real Windows app and imports two functions:

    create_case(case_id, folder, seed=316) -> {"workflow": ..., "left": path, "right": path}
    score_case(case_id, review, refused, seed=316) -> {"ok": bool, "why": code}

`create_case` writes one case's two synthetic files into `folder`, which must be an existing,
empty, absolute folder the harness made for this case and deletes afterwards. Only the stable
cases are offered: the reviews and account conflicts among ids 1-44 and 65-82. Others raise
ValueError.

`score_case` takes what the desktop showed, as one of two shapes:

    refused=False, review=<the review text, exactly as in the reply's "review">
    refused=True,  review=<the error text, exactly as in the reply's "error">

`refused` must be a bool. A refusal passes only for an account conflict whose per-account totals
really differ in the generated files, and only with the conflict message. The result holds a
fixed code, never a path or file text. Nothing here starts a process or reads a file it did not
write.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from prb_cases import CODES, build_cases
from prb_oracle import Verdict, check_exports, check_revisions

IDS = (*range(1, 45), *range(65, 83))
_CACHE: dict[int, dict] = {}


def _stable(case) -> bool:
    plain = (case.request, case.stale, case.race, case.left_ext, case.right_ext) == (None,) * 5
    files = case.left_kind == case.right_kind == "file"
    return plain and files and (case.expect == "review" or case.codes == ("conflict",))


def _case(case_id, seed):
    if type(seed) is not int or type(case_id) is not int:
        raise ValueError("case_id and seed must be int")
    if seed not in _CACHE:
        _CACHE[seed] = {c.id: c for c in build_cases(seed) if c.id in IDS and _stable(c)}
    case = _CACHE[seed].get(case_id)
    if case is None:
        raise ValueError(f"case {case_id} is not offered for desktop scoring")
    return case


def case_ids(seed: int = 316) -> list[int]:
    """The ids create_case and score_case accept."""
    _case(1, seed)
    return sorted(_CACHE[seed])


def create_case(case_id: int, folder, seed: int = 316) -> dict:
    case = _case(case_id, seed)
    folder = Path(folder)
    if not folder.is_absolute() or folder.is_symlink() or not folder.is_dir() or any(folder.iterdir()):
        raise ValueError("folder must be an existing, empty, absolute folder")
    ext = ".csv" if case.workflow == "exports" else ".txt"
    paths = []
    for name, data in (("Draft one", case.left), ("Draft two", case.right)):
        path = folder / (name + ext)
        with open(path, "xb") as stream:
            stream.write(data)
        paths.append(str(path))
    return {"workflow": case.workflow, "left": paths[0], "right": paths[1]}


def _accounts(data: bytes) -> dict:
    """Per-account totals in cents from a generated ledger or summary; TOTAL excluded."""
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    out: dict = {}
    for row in rows[1:]:
        if row[0] != "TOTAL":
            out[row[0]] = out.get(row[0], 0) + int(row[-1])
    return out


def _conflict(case) -> bool:
    """True only when the generated files hold the same grand total but different accounts."""
    left, right = _accounts(case.left), _accounts(case.right)
    return left != right and sum(left.values()) == sum(right.values())


def score_case(case_id: int, review, refused, seed: int = 316) -> dict:
    case = _case(case_id, seed)

    def result(why: str) -> dict:
        return {"ok": why == "ok", "why": why}

    if type(refused) is not bool or type(review) is not str:
        return result("bad_argument")
    if not review.strip():
        return result("empty")
    conflict = case.codes == ("conflict",)
    if refused:
        if CODES.get(review) is None:
            return result("unknown_error")
        if not conflict:
            return result("false_refusal")
        if CODES[review] != "conflict":
            return result("wrong_reason")
        return result("ok" if _conflict(case) else "no_mismatch")
    if review in CODES:
        return result("error_as_review")
    if conflict:
        return result("accepted_invalid")
    try:
        if case.workflow == "exports":
            check_exports(review, case.truth)
        else:
            check_revisions(review, case.left, case.right, "desktop")
    except Verdict as exc:
        return result(str(exc))
    return result("ok")
