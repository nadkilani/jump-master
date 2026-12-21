"""Time three complete checks of generated worksheets without a provisional file.

Only a local, immutable reference can be prepared. The producer always commits
a separate archive. This diagnostic assumes that every expected cell is known.
"""

import argparse
from dataclasses import asdict, dataclass
from io import BytesIO
import json
from pathlib import Path
from random import Random
from xml.etree import ElementTree
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

from .interrupt import Watch
from .preparse import OUTCOMES, finish, timed, workbook

SIZES = (1000, 3000, 12000)
RANKERS = ("eta", "boosted", "hard")


@dataclass(frozen=True)
class Plan:
    expected: tuple
    body: bytes

    @classmethod
    def build(cls, expected):
        # Only trusted immutable manifests for the generated integer sheet.
        _, cells = expected
        if type(cells) is not tuple:
            raise ValueError("mutable manifest")
        values = "</v><v>".join(map(str, cells))
        return cls(expected, ("<sheet><v>" + values + "</v></sheet>").encode())


def check(data, expected, plan=None, once=False):
    """Precompute the reference only. Always verify the actual generation and body."""
    build = plan is None or plan.expected is not expected
    if build and not once:
        plan = Plan.build(expected)
    try:
        with ZipFile(BytesIO(data)) as archive:
            body = archive.read("sheet.xml")
            token = archive.read("generation")
    except BadZipFile:
        return "truncated"
    if token != expected[0]:
        return "stale"
    if build and once:
        plan = Plan.build(expected)
    if body == plan.body:
        return "ready"
    # Different serialization may still describe the right values.
    if once:
        cells = tuple(int(node.text) for node in ElementTree.fromstring(body))
        return "ready" if cells == expected[1] else "corrupt"
    return ordinary(data, expected)


def ordinary(data, expected):
    owner = Watch()
    return finish(owner, owner.submit(), data, expected)[0]


def produce(expected, event, rewrite):
    """An independent serializer can change whitespace or the final cell."""
    token, cells = expected
    if event == "stale":
        token = bytes([token[0] ^ 1]) + token[1:]
    if event == "corrupt":
        cells = cells[:-1] + (cells[-1] + 1,)
    if rewrite:
        stream = BytesIO()
        with ZipFile(stream, "w", compression=ZIP_DEFLATED) as doc:
            doc.writestr(ZipInfo("generation"), token)
            body = "<sheet>\n" + "\n".join(f"<v>{n}</v>" for n in cells) + "\n</sheet>"
            doc.writestr(ZipInfo("sheet.xml"), body, compress_type=ZIP_DEFLATED)
        data = stream.getvalue()
    else:
        data = workbook(token, cells)
    return data[:-40] if event == "truncated" else data


@dataclass(frozen=True)
class Job:
    event: str
    delay: int
    stop: int | None
    rewrite: bool
    size: int
    build: tuple
    plain: tuple
    demand: tuple
    planned: tuple

    @property
    def commits(self):
        return self.event in OUTCOMES

    @property
    def useful(self):
        return self.commits and 100 < self.delay <= 500


def measure(row, rng, rewrite_rate, once=False):
    _, kind, delay = row
    event = rng.choice(OUTCOMES[1:]) if kind == "failed" else kind
    stop = rng.randint(1, 500) if rng.random() < 0.125 else None
    size = rng.choice(SIZES)
    rewrite = rng.random() < rewrite_rate
    expected = rng.randbytes(16), tuple(rng.randrange(100000, 900000) for _ in range(size))
    plan, *build = timed(Plan.build, expected)
    costs = dict(plain=(), demand=(), planned=())
    if event in OUTCOMES:
        data = produce(expected, event, rewrite)
        arms = dict(
            plain=(ordinary, data, expected),
            demand=(check, data, expected, None, once),
            planned=(check, data, expected, plan, once),
        )
        for name in rng.sample(list(arms), len(arms)):
            verdict, *cost = timed(*arms[name])
            if verdict != event:
                raise RuntimeError(f"unexpected {name} verdict {verdict} for {event}")
            costs[name] = tuple(cost)
    return Job(event, delay, stop, rewrite, size, tuple(build), **costs)


def collect(root, seed, rewrite_rate, once):
    from .shadow import Shadow
    from .slots import _eta, _jobs

    def eta(prefixes):
        return min(range(4), key=lambda i: _eta(prefixes[i]))

    boosted = Shadow.load((root / "portable/boosted.json").read_bytes())
    hard = Shadow.load((root / "origin/244/hard.json").read_bytes())
    rank = dict(eta=eta, boosted=boosted.pick, hard=hard.pick)
    rng = Random(f"manifest/{seed}")
    stream = iter(_jobs(seed, 2000))
    for _ in range(2000):
        rows = [next(stream) for _ in range(4)]
        prefixes = [p for p, _, _ in rows]
        choices = {name: timed(rank[name], prefixes) for name in rng.sample(RANKERS, len(rank))}
        jobs = [asdict(measure(row, rng, rewrite_rate, once)) for row in rows]
        print(json.dumps(dict(choices=choices, jobs=jobs)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--rewrite", type=float, required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not 2396 <= args.seed < 100000000 or not 0 <= args.rewrite <= 1:
        parser.error("expected a development seed and a probability")
    collect(args.root, args.seed, args.rewrite, args.once)
