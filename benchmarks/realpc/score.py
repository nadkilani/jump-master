"""The real-PC scorecard's three numbers, from the runs run.py wrote.

  right    tasks done right, judged from the PC's state (of all runs)
  seconds  end of speech to the moment the check first passed, over right runs (median, p90)
  dollars  the Live session's own cost estimate per run (mean), and per right run

    python score.py RESULTS.jsonl [--compare BASELINE.jsonl] [--out SCORECARD.md]
    python score.py RESULTS.jsonl --full    exits 1 unless every task has a measured run

Standard library only, so it runs anywhere, including on Linux against downloaded results.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path


def load(path):
    """The run records in a JSONL file, skipping blank lines."""
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def pct(values, q):
    """The q-th percentile (0..100) by nearest rank, or None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, math.ceil(q / 100 * len(ordered)) - 1))
    return ordered[k]


def numbers(runs):
    """The three numbers for a list of run records."""
    scored = [r for r in runs if not r.get("skipped")]
    right = [r for r in scored if r.get("right")]
    secs = [r["seconds"] for r in right if isinstance(r.get("seconds"), (int, float))]
    costs = [r["usd"] for r in scored if isinstance(r.get("usd"), (int, float))]
    return {
        "runs": len(scored),
        "right": len(right),
        "share": len(right) / len(scored) if scored else None,
        "median_s": statistics.median(secs) if secs else None,
        "p90_s": pct(secs, 90),
        "usd_per_run": sum(costs) / len(costs) if costs else None,
        "usd_per_right": sum(costs) / len(right) if costs and right else None,
        "usd_total": sum(costs) if costs else None,
        "costed": len(costs),
        "unmeasured": sum(1 for r in scored if r.get("unmeasured")),
    }


def by_task(runs):
    out = {}
    for r in runs:
        out.setdefault(r["task"], []).append(r)
    return out


def unmeasured(runs, ids):
    """The task ids with no measured run. A run of a few tasks, or one cut short, has some."""
    return [i for i in ids if not any(r["task"] == i and not r.get("unmeasured") for r in runs)]


def _s(v, fmt="{:.2f}"):
    return "–" if v is None else fmt.format(v)


def render(runs, baseline=None, title="Real-PC scorecard"):
    """A markdown page: the three numbers, the change from a baseline, then one row per task."""
    n = numbers(runs)
    meta = runs[0] if runs else {}
    provider = next((r["provider"] for r in runs if r.get("provider")), "?")
    inputs = {r.get("input") for r in runs if not r.get("unmeasured")}
    spoken = "spoken" if inputs == {"speech"} else "typed" if inputs == {"typed"} else "mixed"
    lines = [f"# {title}", ""]
    lines.append(
        f"Commit {meta.get('commit', '?')}, {meta.get('when', '?')}, {meta.get('machine', '?')}. "
        f"Live provider {provider}, requests {spoken}. "
        f"{n['unmeasured']} of {n['runs']} runs could not be measured and count as wrong."
    )
    lines += ["", "| | right | median s | p90 s | $ per run | $ per right task |", "|---|---|---|---|---|---|"]

    def row(label, k):
        share = "–" if k["share"] is None else f"{k['right']} of {k['runs']} ({k['share']:.0%})"
        return (
            f"| {label} | {share} | {_s(k['median_s'])} | {_s(k['p90_s'])} | "
            f"{_s(k['usd_per_run'], '{:.4f}')} | {_s(k['usd_per_right'], '{:.4f}')} |"
        )

    lines.append(row("this run", n))
    if baseline:
        b = numbers(baseline)
        lines.append(row(f"baseline {baseline[0].get('commit', '?')}", b))
    lines += [
        "",
        "Seconds run from the end of the last spoken sentence to the first moment the check passed, "
        "over right runs only. Dollars are the Live session's own estimate (`cost_usd` in its usage line); "
        f"{n['costed']} of {n['runs']} runs reported one.",
        "",
    ]
    if baseline:
        moved = []
        base = by_task(baseline)
        for task, rs in sorted(by_task(runs).items()):
            if task in base:
                a, b = numbers(rs), numbers(base[task])
                if a["runs"] and b["runs"] and abs((a["share"] or 0) - (b["share"] or 0)) >= 0.34:
                    moved.append(f"{task} {b['right']}/{b['runs']} → {a['right']}/{a['runs']}")
        lines += ["Tasks whose share right moved by a third or more: " + (", ".join(moved) or "none") + ".", ""]
    lines += ["| task | app | right | median s | $ per run | last wrong run: why |", "|---|---|---|---|---|---|"]
    for task, rs in sorted(by_task(runs).items(), key=lambda kv: (kv[1][0].get("app", ""), kv[0])):
        k = numbers(rs)
        wrong = [r for r in rs if not r.get("right") and not r.get("skipped")]
        why = (wrong[-1].get("note") or wrong[-1].get("error") or "")[:110] if wrong else ""
        why = why.replace("|", "/").replace("\n", " ")
        if all(r.get("skipped") for r in rs):
            why = "skipped: " + (rs[-1].get("note") or "")[:100]
        right = f"{k['right']} of {k['runs']}" if k["runs"] else "–"
        lines.append(
            f"| {task} | {rs[0].get('app', '')} | {right} | {_s(k['median_s'])} | "
            f"{_s(k['usd_per_run'], '{:.4f}')} | {why} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("results")
    ap.add_argument("--compare", help="a baseline results file")
    ap.add_argument("--out", help="write the page here as well as printing it")
    ap.add_argument("--full", action="store_true", help="only check that every task has a measured run")
    args = ap.parse_args(argv)
    if args.full:
        sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves the script's folder off the path
        import tasks

        lacks = unmeasured(load(args.results), [t.id for t in tasks.TASKS])
        sys.exit("Not a full run, nothing measured for: " + ", ".join(lacks) if lacks else 0)
    page = render(load(args.results), load(args.compare) if args.compare else None)
    print(page)
    if args.out:
        Path(args.out).write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
