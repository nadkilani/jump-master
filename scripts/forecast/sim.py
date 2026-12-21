"""One forecast per independent synthetic job, conditioned on still being pending.

Each sample holds elapsed ms, visible progress (-1 if absent), busy indicator,
warning cue, observed retries and unrelated activity. Only the simulator sees
true progress, resource pressure, conflicts and commit state. A ready label
means a fresh result committed for this job. An apparent 100% never proves it.
These are hypothetical stress profiles, not estimates of application behavior.
"""

from collections.abc import Iterator
from random import Random
from typing import NamedTuple

Sample = tuple[int, float, bool, bool, int, bool]
Example = tuple[tuple[Sample, ...], str, int]


class _Job(NamedTuple):
    work_ms: int
    commit_ms: int
    steps: int  # display granularity, zero for spinner-only
    conflict: float  # chance of a conflicting version, path or slot
    resume: float  # fraction of completed work retained after retry
    retries: int


_JOBS = {
    "gmail": _Job(1150, 350, 10, 0.04, 0, 1),  # attach and autosave draft
    "drive": _Job(2900, 530, 20, 0.12, 0.9, 3),  # upload and sync new version
    "calendar": _Job(580, 440, 0, 0.25, 0, 1),  # check availability and save
    "chrome": _Job(2450, 180, 100, 0.07, 0.95, 2),  # download and finalize
    "word": _Job(1260, 240, 6, 0.14, 0, 0),  # paginate and replace PDF
    "excel": _Job(2080, 310, 25, 0.09, 0.4, 1),  # recalculate and save
    "powerpoint": _Job(3100, 380, 12, 0.13, 0, 0),  # render slides and export
}


def generate(app: str, n: int, seed: int) -> Iterator[Example]:
    """Sample an observation index before starting each job.

    Discard jobs that ended before or at that index, so long jobs are
    overrepresented. Never choose the cut relative to a future outcome.
    Forecast the first event in (0, 2000] ms. Quiet is right-censored at
    2000 ms, encoded as 2001. Revised includes cancellation or correction,
    interrupted means blocked by a dialog, and failed is terminal.
    """
    job = _JOBS[app]
    rng = Random(f"{app}/{seed}")
    for _ in range(n):
        example = None
        while example is None:
            example = _attempt(job, rng, rng.randint(1, 26))
        yield example


def _attempt(job: _Job, rng: Random, cut: int) -> Example | None:
    draw = rng.random
    work_ms = rng.lognormvariate(0, 0.65) * job.work_ms
    commit_ms = rng.lognormvariate(0, 0.75) * job.commit_ms
    conflict = draw() < job.conflict
    stressed = draw() < 0.22
    steps = job.steps if draw() > 0.15 else 0
    elapsed = retries = stalled_until = 0
    progress = 0.0
    activity = False
    history: list[Sample] = []
    while True:
        # Unrelated changes can distract the user or look like success.
        activity = draw() < (0.67 if activity else 0.055)
        stalled = elapsed < stalled_until
        if len(history) <= cut:
            misleading = activity and draw() < 0.2
            busy = draw() < (0.4 if stalled else 0.97) and not misleading
            danger = stalled or stressed or (conflict and progress > 0.7)
            warning = draw() < (0.43 if danger else 0.025)
            shown = -1.0
            if steps and draw() > 0.07:
                shown = 1.0 if misleading else int(steps * progress) / steps
            history.append((elapsed, shown, busy, warning, retries, activity))

        dt = rng.randint(40, 140)
        elapsed += dt
        pending = len(history) <= cut
        delay = elapsed - history[-1][0]
        if not pending and delay > 2000:
            return tuple(history), "quiet", 2001

        # Exogenous events preempt ongoing work, including a pending commit.
        if draw() < (0.045 if activity else 0.004):
            event = "revised"
        elif draw() < (0.014 if stressed else 0.003):
            event = "interrupted"
        elif stalled:
            if elapsed < stalled_until:
                continue
            if retries < job.retries and draw() < 0.8:
                retries += 1
                progress *= job.resume
                stressed = draw() < 0.43
                continue
            event = "failed"
        elif progress < 1:
            if draw() < (0.075 if stressed else 0.008):
                stalled_until = elapsed + rng.randint(150, 1300)
            else:
                speed = rng.uniform(0.55, 1.45) * (0.53 if stressed else 1)
                progress = min(1.0, progress + dt * speed / work_ms)
            continue
        else:
            # Finishing the visible task leaves a hidden write or server ack.
            commit_ms -= dt
            if commit_ms > 0:
                continue
            if conflict:
                event = "interrupted"
            elif draw() < (0.36 if stressed else 0.045):
                event = "failed"
            else:
                event = "ready"
        return None if pending else (tuple(history), event, delay)
