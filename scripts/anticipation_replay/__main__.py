"""Replay format 1 files through the prepared plan. Offline, proposals only.

    python scripts/anticipation_replay replay FILE [--explain]
    python scripts/anticipation_replay evaluate [DIR] [--browser-schedule]
    python scripts/anticipation_replay bench [--iterations N]
    python scripts/anticipation_replay compare [--sample-ms N] [--latency-ms N]

`replay` prints the one JSON object format 1 asks for, and exits 2 with a
message on stderr, and nothing on stdout, for a file it refuses.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from replay_bench import benchmark, compare
from replay_engine import replay
from replay_format import ReplayError, load

HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / "scenarios"
# Independent answer key for #294's default scheduled traces. Never learn
# the expected first-decision time from the file we are about to score.
BROWSER_TIMES_MS = {
    "ready": 850,
    "transient": 600,
    "conflict": 700,
    "switched": 650,
    "held": 600,
    "stopped": 600,
    "late": 1750,
    "unknown": 650,
}


def _compact(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"))


def _load_all(folder: Path) -> list:
    return [load(path) for path in sorted(folder.glob("*.json"))]


def _replay(args: argparse.Namespace) -> int:
    decision = replay(load(args.file))
    print(_compact(decision.output()))
    if args.explain:
        print(decision.reason, file=sys.stderr)
    return 0


def _evaluate(args: argparse.Namespace) -> int:
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    if args.browser_schedule:
        for name, want in expected.items():
            want["t_ms"] = BROWSER_TIMES_MS[name]
    traces = {}
    for trace in _load_all(args.folder):
        if trace.scenario in traces:
            raise ReplayError(f"duplicate scenario {trace.scenario!r}")
        if trace.scenario not in expected:
            raise ReplayError(f"unexpected scenario {trace.scenario!r}")
        traces[trace.scenario] = trace
    rows = []
    for name, want in expected.items():
        got = replay(traces[name]).output() if name in traces else None
        rows.append({"scenario": name, "expected": want, "got": got, "pass": got == want})
    passed = sum(row["pass"] for row in rows)
    print(json.dumps({"passed": passed, "total": len(rows), "scenarios": rows}, indent=2))
    return 0 if passed == len(rows) else 1


def _bench(args: argparse.Namespace) -> int:
    print(json.dumps(benchmark(_load_all(SCENARIOS), args.iterations), indent=2))
    return 0


def _compare(args: argparse.Namespace) -> int:
    print(json.dumps(compare(_load_all(SCENARIOS), args.sample_ms, args.latency_ms), indent=2))
    return 0


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anticipation_replay", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("replay", help="decide one file")
    one.add_argument("file", type=Path)
    one.add_argument("--explain", action="store_true", help="also print the reason on stderr")
    one.set_defaults(run=_replay)
    every = commands.add_parser("evaluate", help="run the eight scenarios against expected.json")
    every.add_argument("folder", type=Path, nargs="?", default=SCENARIOS)
    every.add_argument(
        "--browser-schedule", action="store_true", help="use the browser fixture's default scheduled times"
    )
    every.set_defaults(run=_evaluate)
    bench = commands.add_parser("bench", help="measure local decision time")
    bench.add_argument("--iterations", type=_positive, default=20000)
    bench.set_defaults(run=_bench)
    versus = commands.add_parser("compare", help="model prepared against reactive under delivery limits")
    versus.add_argument("--sample-ms", type=_positive, default=1000)
    versus.add_argument("--latency-ms", type=_positive, default=300)
    versus.set_defaults(run=_compare)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except ReplayError as exc:
        print(f"rejected: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
