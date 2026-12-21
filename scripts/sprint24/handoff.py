"""Replace one pending watch without restarting the other three.

Only the synthetic harness sees labels or future times. Rank inputs and the
host's opaque one-use tickets have separate lifetimes.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random

from .board import Board, Rank
from .shadow import Shadow


def choose(ranks):
    fastest = min(range(4), key=lambda i: ranks[i].eta)
    return max((i for i in range(4) if ranks[i].byte == ranks[fastest].byte), key=lambda i: ranks[i].utility)


def prepare(ranks, sensors, changed, order):
    """An independent task or its reply can outlive the original request."""
    board = Board()
    tickets = [board.submit(i, sensors[i]) for i in range(4)]
    for i, rank in enumerate(ranks):
        if i != changed or order == 0:
            if not board.accept(i, tickets[i], rank):
                raise RuntimeError("lost current result")
    return board, tickets[changed]


def repair(board, ticket, old, index, order, byte, score):
    turn = board.hold(index)

    def stale():
        if board.accept(index, ticket, old):
            raise RuntimeError("accepted superseded advisory")

    if order == 1:
        stale()
    board.resolve(index, turn, "replace")
    current = board.submit(index, byte)
    if order == 2:
        stale()
    if not board.accept(index, current, score()):
        raise RuntimeError("lost replacement advisory")
    if order == 3:
        stale()
    return board.take()


def rank(prefix, byte, visual, meter):
    from .slots import _eta

    return Rank(byte, _eta(prefix), (meter if byte else visual).probability(prefix))


def experiment(tagged, seed, models, cluster):
    import numpy as np

    from .reliability import paired_report
    from .slots import _eta
    from .status import overlay
    from .uncertainty import useful

    boosted, direct, weighted, meter = models
    names = ("eta", "boosted", "direct", "specialist", "repaired", "unbound", "quarantine")
    if not tagged or len(tagged) % (4 * cluster) or cluster not in (2, 4):
        raise ValueError("incomplete comparison cluster")
    sensor, rows = zip(*tagged)
    rng = Random(f"replace/{seed}")
    diagnostics = Counter()
    choices = []
    for start in range(0, len(rows), 4):
        lane, order = rng.randrange(4), rng.randrange(4)
        # The neighbouring group supplies one retiring input inside
        # the same bootstrap block. Only its observed history is reused.
        source, retired = tagged[(start + lane) ^ 4]
        group = tagged[start : start + 4]
        old = list(group)
        old[lane] = (source, retired)
        byte, (prefix, _, _) = group[lane]
        old_scores = [rank(job[0], flag, weighted, meter) for flag, job in old]
        winner = choose(old_scores)
        diagnostics["old_lane_selected"] += winner == lane
        diagnostics["source_changed"] += byte != source
        diagnostics[f"order_{order}"] += 1
        board, ticket = prepare(old_scores, [flag for flag, _ in old], lane, order)
        winner_new = repair(
            board,
            ticket,
            old_scores[lane],
            lane,
            order,
            byte,
            lambda prefix=prefix, byte=byte: rank(prefix, byte, weighted, meter),
        )
        current = [rank(job[0], flag, weighted, meter) for flag, job in group]
        if winner_new != choose(current):
            raise RuntimeError("selective repair differed from complete recomputation")
        diagnostics["winning_lane_changed"] += winner != winner_new
        diagnostics["winning_job_changed"] += winner != winner_new or winner == lane
        shortest = min(range(4), key=lambda i: _eta(group[i][1][0]))
        if group[winner_new][0] != group[shortest][0]:
            raise RuntimeError("crossed ETA source boundary")
        ordinary = [rank(job[0], flag, direct, meter) for flag, job in group]
        # Negative control: even after a valid replacement request, the
        # producer can misattribute a delayed warning from the retired job.
        swapped = list(current)
        masked = list(current)
        if not byte:
            contaminated = overlay(prefix, retired[0])
            diagnostics["changed_visual_status"] += contaminated != tuple(map(tuple, prefix))
            swapped[lane] = rank(contaminated, False, weighted, meter)
            masked[lane] = rank([(t, p, b, False, 0, n) for t, p, b, _, _, n in prefix], False, weighted, meter)
        prefixes = [job[0] for _, job in group]
        choices.append(
            [
                shortest,
                boosted.pick(prefixes),
                direct.pick(prefixes),
                choose(ordinary),
                winner_new,
                choose(swapped),
                choose(masked),
            ]
        )
    indices = np.asarray(choices) + np.arange(len(choices))[:, None] * 4
    valid = useful(rows)
    failure = valid & np.asarray([e == "failed" for _, e, _ in rows])
    possible = valid.reshape(-1, 4).any(axis=1)
    counts = np.stack((valid[indices], failure[indices], indices != indices[:, [2]]), axis=-1)
    report = paired_report([(possible, counts)], names, references=names, cluster=cluster)
    for i, name in enumerate(names):
        idx = indices[:, i]
        visual = ~np.asarray(sensor)[idx]
        report[name].update(visual_picks=int(visual.sum()), visual_failures=int(failure[idx[visual]].sum()))
    return dict(report=report, checks=diagnostics)


def run(root, seed, fit, cohort):
    from . import cadence, competition, lead, refresh, source_mix
    from .backoff import Table
    from .slots import _jobs

    models = (
        Shadow.load((root / "portable/boosted.json").read_bytes()),
        Shadow.load((root / "portable/direct.json").read_bytes()),
        Shadow.load((root / f"partial/{fit}/weighted.json").read_bytes()),
        competition.ByteETA(Table.load((root / "backoff/247/byte.json").read_bytes())),
    )
    if cohort is None:
        jobs = [(False, row) for i in range(seed, seed + 10) for row in _jobs(i, 2000)]
        return experiment(jobs, seed, models, 2)
    _, pairs = cadence.load(root, first=lead.FIRST[cohort], folder=cohort, transform=refresh.pair)
    transfers = [new[:3] for _, new in pairs[: len(pairs) // 8 * 8]]
    return experiment(list(source_mix.interleave(transfers, seed)), seed, models, 4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--fit", type=int, choices=(263, 264, 265), required=True)
    parser.add_argument("--cohort", choices=("refresh", "drop", "recover"))
    args = parser.parse_args()
    if not 2669 <= args.seed <= 99999990:
        parser.error("use a fresh development seed")
    print(json.dumps(run(args.root, args.seed, args.fit, args.cohort)))
