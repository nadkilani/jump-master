"""One explicit, offline comparison for the desktop. No replay or model authorization."""

from __future__ import annotations

import csv
import difflib
import io
import json
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from .workflow_scheduler import Context, Scheduler, Task, WorkerFailed

INPUT_LIMIT = 256 * 1024
MAX_LINES = 3000
REQUEST_LIMIT = 32 * 1024
OUTPUT_LIMIT = 256 * 1024
INVALID = "Choose two different local files of the expected type."
CHANGED = "A file changed during the comparison. Compare the files again."
TOO_BIG = "Choose smaller files. Each file can have up to 3,000 lines and 256 KB."
BAD_TEXT = "Choose plain UTF-8 files."
BAD_CSV = "Check the CSV headers, amounts in cents and TOTAL row."
CONFLICT = "The amounts by account do not match. Check the ledger and summary."
ONLINE_ONLY = "This file is only online. Right-click it and choose: Always keep on this device."
FAILED = "Could not verify this comparison. Check the files and try again."
MESSAGES = (INVALID, CHANGED, TOO_BIG, BAD_TEXT, BAD_CSV, CONFLICT, ONLINE_ONLY)
NAME_SURROGATE = 0x20000000  # set in the reparse tag of a symlink or junction
NOT_ON_DISK = 0x00400000 | stat.FILE_ATTRIBUTE_OFFLINE  # reading would start a download


@dataclass(frozen=True)
class Snapshot:
    identity: tuple[int, int, int, int]
    data: bytes


def _device_name(part: str) -> bool:
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(part)
    return Path(part).is_reserved()


def _reparse_tag(path: Path) -> int:
    """The tag Windows keeps for path, or 0 when it cannot be read.

    os.lstat follows a cloud file and then reports tag 0, so it cannot tell one from a failure.
    """
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.FindFirstFileW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.WIN32_FIND_DATAW)]
    kernel32.FindFirstFileW.restype = wintypes.HANDLE
    kernel32.FindClose.argtypes = [wintypes.HANDLE]
    found = wintypes.WIN32_FIND_DATAW()
    handle = kernel32.FindFirstFileW(str(path), ctypes.byref(found))
    if handle in (None, wintypes.HANDLE(-1).value):
        return 0
    kernel32.FindClose(handle)
    return found.dwReserved0 if found.dwFileAttributes & stat.FILE_ATTRIBUTE_REPARSE_POINT else 0


def _is_link(path: Path, info: os.stat_result) -> bool:
    """True for a symlink or junction, and when the tag cannot be read. OneDrive's own tags are not links."""
    if not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return stat.S_ISLNK(info.st_mode)
    tag = _reparse_tag(path)
    return not tag or bool(tag & NAME_SURROGATE)


def _check_path(path: Path, suffix: str) -> None:
    if not path.is_absolute() or path.suffix.lower() != suffix or ".." in path.parts:
        raise WorkerFailed(INVALID)
    if os.name == "nt":
        import ctypes

        if not re.fullmatch(r"[a-zA-Z]:", path.drive) or ":" in str(path)[2:]:
            raise WorkerFailed(INVALID)
        if any(part.endswith((" ", ".")) or _device_name(part) for part in path.parts[1:]):
            raise WorkerFailed(INVALID)
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise WorkerFailed(INVALID)
    elif str(path).startswith("//"):
        raise WorkerFailed(INVALID)
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if _is_link(part, info):
            raise WorkerFailed(INVALID)
    if not stat.S_ISREG(info.st_mode):
        raise WorkerFailed(INVALID)
    if getattr(info, "st_file_attributes", 0) & NOT_ON_DISK:
        raise WorkerFailed(ONLINE_ONLY)
    if info.st_size > INPUT_LIMIT:
        raise WorkerFailed(TOO_BIG)


def _identity(info: os.stat_result) -> tuple[int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _snapshot(path: Path, suffix: str, ctx: Context | None = None) -> Snapshot:
    _check_path(path, suffix)
    with path.open("rb") as stream:
        identity = _identity(os.fstat(stream.fileno()))
        if ctx is not None:
            # Both files must be open together before either is processed.
            ctx.rendezvous()
            ctx.check()
        data = stream.read(INPUT_LIMIT + 1)
        if len(data) > INPUT_LIMIT:
            raise WorkerFailed(TOO_BIG)
        if _identity(os.fstat(stream.fileno())) != identity or len(data) != identity[2]:
            raise WorkerFailed(CHANGED)
    if _identity(path.lstat()) != identity:
        raise WorkerFailed(CHANGED)
    return Snapshot(identity, data)


def _read(ctx: Context) -> dict:
    snapshot = _snapshot(ctx.params["path"], ctx.params["suffix"], ctx)
    try:
        text = snapshot.data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise WorkerFailed(BAD_TEXT) from None
    if not text or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", text):
        raise WorkerFailed(BAD_TEXT)
    if len(text.splitlines()) > MAX_LINES:
        raise WorkerFailed(TOO_BIG)
    return {"snapshot": snapshot, "text": text}


def _display_line(line: str) -> str:
    """Quote ambiguous lines, including literal quotes, so each display is reversible."""
    if not line:
        return "(blank)"
    if line == "(blank)" or line.startswith('"') or line[-1].isspace():
        return json.dumps(line, ensure_ascii=False)
    return line


def _revisions(before: str, after: str) -> str:
    # Match editor line numbers. Only CRLF, CR and LF start a new line.
    old = list(io.StringIO(before, newline=""))
    new = list(io.StringIO(after, newline=""))
    # SequenceMatcher can classify a long run of repeated lines as junk.
    # Keep known unchanged edges out of the diff, even on heavily templated files.
    prefix = 0
    while prefix < min(len(old), len(new)) and old[prefix] == new[prefix]:
        prefix += 1
    a, b = len(old), len(new)
    while a > prefix and b > prefix and old[a - 1] == new[b - 1]:
        a -= 1
        b -= 1
    matcher = difflib.SequenceMatcher(None, old[prefix:a], new[prefix:b])
    changes = [
        (prefix + i, prefix + j, prefix + start, prefix + end)
        for tag, i, j, start, end in matcher.get_opcodes()
        if tag != "equal"
    ]
    # Independently apply every edit in reverse order, preserving line endings.
    rebuilt = old.copy()
    for i, j, start, end in reversed(changes):
        rebuilt[i:j] = new[start:end]
    if rebuilt != new:
        raise WorkerFailed(FAILED)
    if not changes:
        return "Both documents have the same text."
    sections = [f"{len(changes)} changed section" + ("s" if len(changes) != 1 else "")]
    for i, j, start, end in changes:
        left = [line.rstrip("\r\n") for line in old[i:j]]
        right = [line.rstrip("\r\n") for line in new[start:end]]
        if left == right:
            if len(left) == 1:
                sections.append(f"Line {i + 1} · Line ending changed")
            else:
                sections.append(f"Lines {i + 1}–{j} · Line endings changed")
        else:
            for label, number, lines in (("Before", i + 1, left), ("After", start + 1, right)):
                if lines:
                    body = "\n".join(_display_line(line) for line in lines)
                    sections.append(f"{label} · line {number}\n{body}")
    return "\n\n".join(sections)


def _accounts(text: str, ledger: bool) -> dict[str, int]:
    columns = ["account", "entry", "amount_cents"] if ledger else ["account", "amount_cents"]
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        raise WorkerFailed(BAD_CSV) from None
    if len(rows) < 3 or rows[0] != columns or not rows[-1] or rows[-1][0] != "TOTAL":
        raise WorkerFailed(BAD_CSV)
    totals: dict[str, int] = {}
    seen = set()
    for index, row in enumerate(rows[1:], 1):
        # Up to 2,998 signed 14-digit amounts can sum to an 18-digit total.
        final = index == len(rows) - 1
        pattern = r"-?[0-9]{1,18}" if final else r"-?[0-9]{1,14}"
        if len(row) != len(columns) or not re.fullmatch(pattern, row[-1]):
            raise WorkerFailed(BAD_CSV)
        name, amount = row[0], int(row[-1])
        if final:
            if (ledger and row[1]) or sum(totals.values()) != amount:
                raise WorkerFailed(BAD_CSV)
            break
        if not name.strip() or name != name.strip() or name == "TOTAL" or len(name) > 80 or not name.isprintable():
            raise WorkerFailed(BAD_CSV)
        key = (name, row[1] if ledger else "")
        if key in seen or (ledger and not row[1].strip()):
            raise WorkerFailed(BAD_CSV)
        seen.add(key)
        totals[name] = totals.get(name, 0) + amount
    return totals


def _amount(cents: int) -> str:
    units, fraction = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{units:,}.{fraction:02d}"


def _compare(ctx: Context) -> dict:
    left, right = (ctx.inputs[name] for name in ("left", "right"))
    if left["snapshot"].identity[:2] == right["snapshot"].identity[:2]:
        raise WorkerFailed(INVALID)
    if ctx.params["workflow"] == "exports":
        accounts = left["accounts"]
        if accounts != right["accounts"]:
            raise WorkerFailed(CONFLICT)
        lines = [f"Totals match · {_amount(sum(accounts.values()))}", ""]
        lines.extend(f"{name}    {_amount(value)}" for name, value in sorted(accounts.items()))
        return {"review": "\n".join(lines)}
    return {"review": _revisions(left["text"], right["text"])}


def _load(ctx: Context) -> dict:
    doc = _read(ctx)
    if ctx.params["suffix"] == ".csv":
        doc["accounts"] = _accounts(doc["text"], ctx.task == "left")
    return doc


def _fresh(ctx: Context) -> dict:
    side = ctx.params["side"]
    if ctx.inputs[side]["snapshot"] != _snapshot(ctx.params["path"], ctx.params["suffix"]):
        raise WorkerFailed(CHANGED)
    return {"current": True}


def compare(workflow: str, left: Path, right: Path):
    """Return the report and local timing evidence. Never log source data."""
    if workflow not in ("revisions", "exports") or left == right:
        raise WorkerFailed(INVALID)
    suffix = ".csv" if workflow == "exports" else ".txt"
    tasks = []
    for side, path in (("left", left), ("right", right)):
        params = {"path": path, "suffix": suffix, "side": side}
        tasks.append(Task(side, "load", params=params, rendezvous="pair"))
        tasks.append(Task("check-" + side, "fresh", deps=(side, "compare"), params=params))
    tasks.append(Task("compare", "review", deps=("left", "right"), params={"workflow": workflow}))
    scheduler = Scheduler({"load": _load, "review": _compare, "fresh": _fresh}, workers=2)
    run = scheduler.run(tasks, None)
    if not run.all_succeeded() or not run.met(("left", "right")):
        raise WorkerFailed(next((r.reason for r in run.records if r.reason in MESSAGES), FAILED))
    return run.results["compare"]["review"], run


def _unique(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def request(raw: bytes) -> dict:
    if len(raw) > REQUEST_LIMIT:
        raise ValueError
    doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    if type(doc) is not dict or doc.keys() != {"version", "workflow", "left", "right"}:
        raise ValueError
    if type(doc["version"]) is not int or doc["version"] != 1:
        raise ValueError
    if not all(isinstance(doc[k], str) and doc[k] for k in ("workflow", "left", "right")):
        raise ValueError
    review, _ = compare(doc["workflow"], Path(doc["left"]), Path(doc["right"]))
    return {"version": 1, "ok": True, "review": review, "parallel": True, "verified": True}


def main() -> int:
    try:
        result = request(sys.stdin.buffer.readline(REQUEST_LIMIT + 1))
        output = json.dumps(result, ensure_ascii=False).encode("utf-8") + b"\n"
        if len(output) > OUTPUT_LIMIT:
            raise WorkerFailed(TOO_BIG)
    except (ValueError, RecursionError, OSError, WorkerFailed) as exc:
        message = str(exc) if isinstance(exc, WorkerFailed) and str(exc) in MESSAGES else FAILED
        output = json.dumps({"version": 1, "ok": False, "error": message}).encode("utf-8") + b"\n"
        sys.stdout.buffer.write(output)
        return 1
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
