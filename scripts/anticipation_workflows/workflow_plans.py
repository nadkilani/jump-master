"""The two workflow graphs. Every name, parameter and file name is fixed here.

The only values that vary are the request id (made fresh for each run), the
scope (one of the two the replay format allows) and the injected fault (one
of workflow_workers.FAULTS, chosen on the command line, never by a trace).
"""

from __future__ import annotations

from workflow_scheduler import MAX_ATTEMPTS, Task, WorkflowError
from workflow_workers import FAULTS

WRITE_DELAY_S = 0.02
WATCH_TIMEOUT_S = 0.5
LATE_S = 1.0  # twice WATCH_TIMEOUT_S, so a late manifest is never seen in time
OVERLAP_GROUP = "watch"

# Which artifact a fault lands on, per workflow. Conflicting needs two tables.
_TARGETS = {
    "exports": {fault: ("summary" if fault == "conflicting" else "ledger") for fault in FAULTS},
    "revisions": {fault: "rev-2" for fault in FAULTS if fault != "conflicting"},
}
WORKFLOWS = tuple(_TARGETS)


def _watched(artifact: str, ext: str, request: str, scope: str, other: str, fault: str) -> list[Task]:
    common = {"artifact": artifact, "ext": ext}
    writer = {
        **common,
        "fault": fault,
        "request": request,
        "scope": scope,
        "other_scope": other,
        "delay_s": WRITE_DELAY_S,
        "late_s": LATE_S,
    }
    return [
        Task(f"write-{artifact}", "write_fixture", params=writer),
        Task(
            f"watch-{artifact}",
            "watch_artifact",
            params={**common, "timeout_s": WATCH_TIMEOUT_S},
            rendezvous=OVERLAP_GROUP,
        ),
    ]


def _checked(artifact: str, worker: str, request: str, scope: str) -> Task:
    return Task(
        f"verify-{artifact}",
        worker,
        deps=(f"watch-{artifact}",),
        params={"artifact": artifact, "request": request, "scope": scope},
        attempts=MAX_ATTEMPTS,
    )


def build(workflow: str, request: str, scope: str, other_scope: str, fault: str) -> tuple[Task, ...]:
    if workflow not in _TARGETS:
        raise WorkflowError(f"workflow must be one of {list(WORKFLOWS)}")
    if fault not in _TARGETS[workflow]:
        raise WorkflowError(f"fault {fault!r} does not apply to {workflow}")
    target = _TARGETS[workflow][fault]

    def fault_for(artifact: str) -> str:
        return fault if artifact == target else "none"

    review = {"scope": scope, "kind": workflow}
    if workflow == "exports":
        tasks = []
        for artifact in ("ledger", "summary"):
            tasks += _watched(artifact, "csv", request, scope, other_scope, fault_for(artifact))
            tasks.append(_checked(artifact, "verify_csv", request, scope))
        verified = ("verify-ledger", "verify-summary")
        tasks += [
            Task("reconcile", "reconcile", deps=verified),
            Task("draft", "draft_export_review", deps=(*verified, "reconcile"), params=review),
            Task("review", "verify_review", deps=(*verified, "draft"), params=review),
        ]
        return tuple(tasks)
    tasks = []
    for artifact in ("rev-1", "rev-2"):
        tasks += _watched(artifact, "txt", request, scope, other_scope, fault_for(artifact))
        tasks.append(_checked(artifact, "verify_text", request, scope))
    verified = ("verify-rev-1", "verify-rev-2")
    tasks += [
        Task("compare", "compare_revisions", deps=verified),
        Task("check", "check_comparison", deps=("compare", "verify-rev-2")),
        Task("draft", "draft_revision_review", deps=(*verified, "compare", "check"), params=review),
        Task("review", "verify_review", deps=(*verified, "check", "draft"), params=review),
    ]
    return tuple(tasks)


def watchers(tasks: tuple[Task, ...]) -> tuple[str, ...]:
    return tuple(t.name for t in tasks if t.rendezvous == OVERLAP_GROUP)
