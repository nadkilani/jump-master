"""The fixed allowlist of in-process workers, and the synthetic fixtures they use.

Every worker is a plain function of a scheduler Context. They read and write
only through the sandbox, by file names fixed in workflow_plans. None of them
starts a process, imports code by name, opens a socket or touches an app.

Three kinds:

- fixture writers stand in for the app that exports. They write synthetic
  bytes and a provenance manifest, and inject one named fault when asked;
- watchers wait for an artifact the way the request watches an export;
- checkers read the actual bytes back and decide from them alone. A checker
  never trusts what a writer or an earlier step said about a file.
"""

from __future__ import annotations

import difflib
import json
import re
import time
from collections.abc import Mapping
from typing import Any

from workflow_sandbox import sha256
from workflow_scheduler import Context, TransientError, WorkerFailed

# Faults a fixture writer can inject. The CLI only accepts these names.
FAULTS = (
    "none",
    "absent",
    "late",
    "corrupted",
    "stale",
    "out_of_scope",
    "conflicting",
    "canceled",
    "flaky",
    "transient",
)
STALE_REQUEST = "0" * 16
POLL_S = 0.01
_MANIFEST_KEYS = {"artifact", "request", "scope", "sha256", "bytes"}
_INT = re.compile(r"-?(0|[1-9][0-9]{0,11})")

# Synthetic data. Accounts and amounts are made up; nothing here is anyone's.
LEDGER_HEADER = "account,entry,amount_cents"
SUMMARY_HEADER = "account,amount_cents"
LEDGER_ROWS = (
    ("north", "n-001", 125000),
    ("north", "n-002", -2500),
    ("south", "s-001", 98000),
    ("south", "s-002", 15050),
    ("west", "w-001", 40000),
)
REVISION_1 = (
    "Quarterly export notes",
    "Section 1: the export covers three regions.",
    "Section 2: totals are in cents.",
    "Section 3: review before sending.",
    "Section 4: nothing is overwritten.",
)
REVISION_2 = (
    "Quarterly export notes",
    "Section 1: the export covers three regions.",
    "Section 2: totals are in whole cents.",
    "Section 3: review before sending.",
    "Section 3a: reconcile ledger and summary.",
    "Section 4: nothing is overwritten.",
)


def _by_account(rows: tuple[tuple[str, str, int], ...]) -> dict[str, int]:
    out: dict[str, int] = {}
    for account, _, cents in rows:
        out[account] = out.get(account, 0) + cents
    return out


def ledger_bytes() -> bytes:
    lines = [LEDGER_HEADER] + [f"{a},{e},{c}" for a, e, c in LEDGER_ROWS]
    lines.append(f"TOTAL,,{sum(c for _, _, c in LEDGER_ROWS)}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def summary_bytes(conflicting: bool = False) -> bytes:
    totals = _by_account(LEDGER_ROWS)
    if conflicting:
        # Internally consistent, so it passes on its own; only reconciling catches it.
        totals["north"] += 100
    lines = [SUMMARY_HEADER] + [f"{a},{c}" for a, c in sorted(totals.items())]
    lines.append(f"TOTAL,{sum(totals.values())}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def revision_bytes(lines: tuple[str, ...]) -> bytes:
    return ("\n".join(lines) + "\n").encode("utf-8")


def _fixture(artifact: str, fault: str) -> bytes:
    if artifact == "ledger":
        return ledger_bytes()
    if artifact == "summary":
        return summary_bytes(conflicting=fault == "conflicting")
    if artifact == "rev-1":
        return revision_bytes(REVISION_1)
    if artifact == "rev-2":
        return revision_bytes(REVISION_2)
    raise WorkerFailed("unknown_artifact")


def _manifest(artifact: str, request: str, scope: str, data: bytes) -> bytes:
    doc = {"artifact": artifact, "request": request, "scope": scope, "sha256": sha256(data), "bytes": len(data)}
    return json.dumps(doc, separators=(",", ":")).encode("utf-8")


# --- fixture writers -------------------------------------------------------


def write_fixture(ctx: Context) -> Mapping[str, Any]:
    """Stand-in for the exporting app: the data file, then its manifest."""
    artifact, ext, fault = ctx.params["artifact"], ctx.params["ext"], ctx.params["fault"]
    request, scope = ctx.params["request"], ctx.params["scope"]
    box = ctx.sandbox
    data = _fixture(artifact, fault)
    ctx.sleep(ctx.params["delay_s"])
    if fault == "absent":
        return {"wrote": False}
    if fault == "canceled":
        ctx.cancel_run("stop")  # the person pressed stop while the export ran
        ctx.check()
    if fault in ("flaky", "transient"):
        # Still held open by the exporter: a reader gets a sharing violation.
        box.write(f"{artifact}-lock.txt", b"1" if fault == "flaky" else b"99")
    if fault == "stale":
        request = STALE_REQUEST  # a file left from an earlier request
    if fault == "out_of_scope":
        scope = ctx.params["other_scope"]
    manifest = _manifest(artifact, request, scope, data)
    if fault == "corrupted":
        data = bytes([data[0] ^ 1]) + data[1:]  # one bit flipped: bytes no longer match the manifest
    box.write(f"{artifact}.{ext}", data)
    if fault == "late":
        ctx.sleep(ctx.params["late_s"])  # the data is there; the manifest comes too late
    box.write(f"{artifact}.json", manifest)
    return {"wrote": True}


# --- watchers --------------------------------------------------------------


def watch_artifact(ctx: Context) -> Mapping[str, Any]:
    """Wait for an artifact's data and manifest. Every watcher in a group must be in flight together."""
    ctx.rendezvous()
    artifact, ext = ctx.params["artifact"], ctx.params["ext"]
    # A clock deadline, not a count of polls: a Windows timer tick can stretch each poll.
    deadline = time.monotonic() + ctx.params["timeout_s"]
    while time.monotonic() < deadline:
        if ctx.sandbox.exists(f"{artifact}.json") and ctx.sandbox.exists(f"{artifact}.{ext}"):
            return {"artifact": artifact, "seen": True}
        ctx.sleep(POLL_S)
    if ctx.sandbox.exists(f"{artifact}.{ext}"):
        raise WorkerFailed("late")
    raise WorkerFailed("absent")


# --- checkers --------------------------------------------------------------


def _wait_for_lock(ctx: Context, artifact: str) -> None:
    """A lock file holds how many more reads it refuses. Each refusal is transient."""
    name = f"{artifact}-lock.txt"
    if not ctx.sandbox.exists(name):
        return
    raw = ctx.sandbox.read(name)
    if not raw.isdigit():
        raise WorkerFailed("bad_lock")
    left = int(raw)
    if left > 0:
        ctx.sandbox.write(name, str(left - 1).encode())
        raise TransientError("locked")


def _provenance(ctx: Context, artifact: str, ext: str) -> tuple[bytes, dict[str, Any]]:
    """Read the actual bytes and check them against the manifest and this request."""
    _wait_for_lock(ctx, artifact)
    raw = ctx.sandbox.read(f"{artifact}.json")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise WorkerFailed("bad_manifest") from None
    if not isinstance(doc, dict) or doc.keys() != _MANIFEST_KEYS or doc["artifact"] != artifact:
        raise WorkerFailed("bad_manifest")
    data = ctx.sandbox.read(f"{artifact}.{ext}")
    if type(doc["bytes"]) is not int or doc["bytes"] != len(data) or doc["sha256"] != sha256(data):
        raise WorkerFailed("corrupted")
    if doc["request"] != ctx.params["request"]:
        raise WorkerFailed("stale")
    if doc["scope"] != ctx.params["scope"]:
        raise WorkerFailed("out_of_scope")
    return data, doc


def _lines(data: bytes) -> list[str]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise WorkerFailed("not_utf8") from None
    if not text.endswith("\n") or "\r" in text:
        raise WorkerFailed("malformed")
    return text[:-1].split("\n")


def _cents(text: str) -> int:
    if not _INT.fullmatch(text):
        raise WorkerFailed("malformed")
    return int(text)


def verify_csv(ctx: Context) -> Mapping[str, Any]:
    """Recompute the table from its bytes: header, every row, and the totals row."""
    artifact = ctx.params["artifact"]
    data, _ = _provenance(ctx, artifact, "csv")
    lines = _lines(data)
    ledger = artifact == "ledger"
    header, width = (LEDGER_HEADER, 3) if ledger else (SUMMARY_HEADER, 2)
    if len(lines) < 3 or lines[0] != header:
        raise WorkerFailed("malformed")
    by_account: dict[str, int] = {}
    for line in lines[1:-1]:
        cells = line.split(",")
        if len(cells) != width or not re.fullmatch(r"[a-z]{1,16}", cells[0]):
            raise WorkerFailed("malformed")
        if not ledger and cells[0] in by_account:
            raise WorkerFailed("malformed")
        by_account[cells[0]] = by_account.get(cells[0], 0) + _cents(cells[-1])
    total = lines[-1].split(",")
    if len(total) != width or total[0] != "TOTAL" or any(total[1:-1]):
        raise WorkerFailed("malformed")
    if _cents(total[-1]) != sum(by_account.values()):
        raise WorkerFailed("totals_mismatch")
    return {
        "artifact": artifact,
        "sha256": sha256(data),
        "bytes": len(data),
        "rows": len(lines) - 2,
        "total_cents": _cents(total[-1]),
        "by_account": by_account,
    }


def reconcile(ctx: Context) -> Mapping[str, Any]:
    """The ledger, summed by account, must equal the summary line for line."""
    ledger, summary = ctx.inputs["verify-ledger"], ctx.inputs["verify-summary"]
    if ledger["by_account"] != summary["by_account"] or ledger["total_cents"] != summary["total_cents"]:
        raise WorkerFailed("conflicting")
    return {"accounts": len(ledger["by_account"]), "total_cents": ledger["total_cents"], "matched": True}


def verify_text(ctx: Context) -> Mapping[str, Any]:
    artifact = ctx.params["artifact"]
    data, _ = _provenance(ctx, artifact, "txt")
    lines = _lines(data)
    return {"artifact": artifact, "sha256": sha256(data), "bytes": len(data), "lines": len(lines)}


def compare_revisions(ctx: Context) -> Mapping[str, Any]:
    """Line diff of the two verified revisions, as a patch over line ranges."""
    old_meta, new_meta = ctx.inputs["verify-rev-1"], ctx.inputs["verify-rev-2"]
    old = ctx.sandbox.read("rev-1.txt")
    new = ctx.sandbox.read("rev-2.txt")
    # Re-read, so the bytes compared are the bytes verified, not a later write.
    if sha256(old) != old_meta["sha256"] or sha256(new) != new_meta["sha256"]:
        raise WorkerFailed("changed_after_verify")
    a, b = _lines(old), _lines(new)
    patch = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag != "equal":
            patch.append({"tag": tag, "old": [i1, i2], "new": [j1, j2], "lines": b[j1:j2]})
    return {
        "added": sum(p["new"][1] - p["new"][0] for p in patch if p["tag"] == "insert"),
        "removed": sum(p["old"][1] - p["old"][0] for p in patch if p["tag"] == "delete"),
        "changed": sum(p["old"][1] - p["old"][0] for p in patch if p["tag"] == "replace"),
        "patch": patch,
    }


def check_comparison(ctx: Context) -> Mapping[str, Any]:
    """Independent check: the patch applied to revision 1 must give revision 2 byte for byte."""
    diff, new_meta = ctx.inputs["compare"], ctx.inputs["verify-rev-2"]
    a = _lines(ctx.sandbox.read("rev-1.txt"))
    out, at = [], 0
    for hunk in diff["patch"]:
        start, end = hunk["old"]
        if start < at or end < start or end > len(a):
            raise WorkerFailed("bad_patch")
        out += a[at:start] + list(hunk["lines"])
        at = end
    out += a[at:]
    rebuilt = ("\n".join(out) + "\n").encode("utf-8")
    if sha256(rebuilt) != new_meta["sha256"]:
        raise WorkerFailed("patch_does_not_rebuild")
    return {"rebuilt": True, "hunks": len(diff["patch"])}


# --- the review draft ------------------------------------------------------


def _write_review(ctx: Context, lines: list[str]) -> Mapping[str, Any]:
    data = ("\n".join(lines) + "\n").encode("utf-8")
    ctx.sandbox.write("review.md", data)
    return {"sha256": sha256(data), "bytes": len(data)}


def draft_export_review(ctx: Context) -> Mapping[str, Any]:
    ledger, summary = ctx.inputs["verify-ledger"], ctx.inputs["verify-summary"]
    lines = [
        "# Export review (draft)",
        "",
        f"Scope: {ctx.params['scope']}. Both exports were read back and checked. Nothing was sent or overwritten.",
        "",
        "| Export | Rows | Total (cents) | SHA-256 |",
        "| --- | --- | --- | --- |",
        f"| ledger | {ledger['rows']} | {ledger['total_cents']} | {ledger['sha256']} |",
        f"| summary | {summary['rows']} | {summary['total_cents']} | {summary['sha256']} |",
        "",
        "| Account | Ledger (cents) | Summary (cents) |",
        "| --- | --- | --- |",
    ]
    for account in sorted(ledger["by_account"]):
        lines.append(f"| {account} | {ledger['by_account'][account]} | {summary['by_account'][account]} |")
    return _write_review(ctx, lines)


def draft_revision_review(ctx: Context) -> Mapping[str, Any]:
    diff, old, new = ctx.inputs["compare"], ctx.inputs["verify-rev-1"], ctx.inputs["verify-rev-2"]
    lines = [
        "# Revision review (draft)",
        "",
        f"Scope: {ctx.params['scope']}. Both revisions were read back and the comparison rebuilt the second.",
        "",
        "| Revision | Lines | SHA-256 |",
        "| --- | --- | --- |",
        f"| rev-1 | {old['lines']} | {old['sha256']} |",
        f"| rev-2 | {new['lines']} | {new['sha256']} |",
        "",
        "| Change | Old lines | New lines |",
        "| --- | --- | --- |",
    ]
    for hunk in diff["patch"]:
        lines.append(
            f"| {hunk['tag']} | {hunk['old'][0] + 1}-{hunk['old'][1]} | {hunk['new'][0] + 1}-{hunk['new'][1]} |"
        )
    return _write_review(ctx, lines)


def _table(text: str, header: str) -> list[list[str]]:
    lines = text.split("\n")
    try:
        at = lines.index(header)
    except ValueError:
        raise WorkerFailed("review_incomplete") from None
    rows = []
    for line in lines[at + 2 :]:
        if not line.startswith("| "):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows


def verify_review(ctx: Context) -> Mapping[str, Any]:
    """Read the draft back and parse it. Every figure in it must equal a verified figure."""
    data = ctx.sandbox.read("review.md")
    if sha256(data) != ctx.inputs["draft"]["sha256"]:
        raise WorkerFailed("review_changed")
    text = data.decode("utf-8")
    if f"Scope: {ctx.params['scope']}." not in text:
        raise WorkerFailed("review_scope")
    if ctx.params["kind"] == "exports":
        ledger, summary = ctx.inputs["verify-ledger"], ctx.inputs["verify-summary"]
        want = [
            ["ledger", str(ledger["rows"]), str(ledger["total_cents"]), ledger["sha256"]],
            ["summary", str(summary["rows"]), str(summary["total_cents"]), summary["sha256"]],
        ]
        accounts = [
            [a, str(ledger["by_account"][a]), str(summary["by_account"][a])] for a in sorted(ledger["by_account"])
        ]
        ok = _table(text, "| Export | Rows | Total (cents) | SHA-256 |") == want and accounts == _table(
            text, "| Account | Ledger (cents) | Summary (cents) |"
        )
    else:
        old, new = ctx.inputs["verify-rev-1"], ctx.inputs["verify-rev-2"]
        want = [["rev-1", str(old["lines"]), old["sha256"]], ["rev-2", str(new["lines"]), new["sha256"]]]
        hunks = len(_table(text, "| Change | Old lines | New lines |"))
        ok = _table(text, "| Revision | Lines | SHA-256 |") == want and hunks == ctx.inputs["check"]["hunks"]
    if not ok:
        raise WorkerFailed("review_mismatch")
    return {"sha256": sha256(data), "bytes": len(data), "verified": True}


# The allowlist. A task naming anything else is refused before the run starts.
REGISTRY = {
    "write_fixture": write_fixture,
    "watch_artifact": watch_artifact,
    "verify_csv": verify_csv,
    "reconcile": reconcile,
    "verify_text": verify_text,
    "compare_revisions": compare_revisions,
    "check_comparison": check_comparison,
    "draft_export_review": draft_export_review,
    "draft_revision_review": draft_revision_review,
    "verify_review": verify_review,
}
