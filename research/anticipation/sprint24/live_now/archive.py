"""Recompute neighboring product evidence from the archived Live service trials."""
import json
import math
from statistics import median
import subprocess

REV = "4dca7df40bc95acd8d237815e9009f5b18838481"
ROOT = "benchmarks/live-gemini/round20/runs/"


def rows(*files):
    trials = []
    for name in files:
        data = subprocess.check_output(["git", "show", f"{REV}:{ROOT}{name}.jsonl"])
        trials.extend(json.loads(line) for line in data.splitlines())
    assert all(r["model"] == "gemini-live-1" and not r["errors"] for r in trials)
    return trials


def delay_stats(seconds):
    ms = sorted(round(1000*s, 3) for s in seconds)
    return dict(n=len(ms), median_ms=median(ms), p95_ms=ms[math.ceil(.95*len(ms))-1],
                within_100_ms=sum(t <= 100 for t in ms), within_500_ms=sum(t <= 500 for t in ms))


def summary():
    card = rows("card-final")
    known = rows("final-302")
    five = rows("final-303-15230", "final-303-5710")
    unknown = rows("final-301") + five
    jobs = rows("final-401", "final-402", "final-403-20112", "final-404-19401", "final-405-20286")
    interrupted = [r for r in jobs if r["scenario"] == "405"]
    assert list(map(len, (card, known, five, unknown, jobs, interrupted))) == [300,10,10,20,50,10]
    assert all(r["passed"] for r in known + unknown)
    assert all(len(r["react_s"]) == 5 for r in five)
    def count(rs):
        return dict(correct=sum(r["passed"] for r in rs), total=len(rs))
    def react(rs):
        return delay_stats(t for r in rs for t in r["react_s"])
    # Some multi-turn tasks start before the last utterance. Never count those
    # negative timestamps as sub-100 ms reactions to that utterance.
    first = [next(a[0] for a in r["acts"] if a[0] >= 0) for r in card
             if any(a[0] >= 0 for a in r["acts"])]
    return dict(source=REV, short=count(card),
                first_action_at_or_after_final_speech_end=delay_stats(first),
                no_post_speech_action=len(card)-len(first),
                named_ready=react(known), unexpected=react(unknown),
                sequence_reactions=react(five),
                sequence_speech_end_to_last_action=delay_stats(r["end_to_last_act_s"] for r in five),
                sequence_sum_of_reactions=delay_stats(sum(r["react_s"]) for r in five),
                long=count(jobs), interrupted=count(interrupted))


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2))
