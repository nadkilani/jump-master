# Anticipation workflows

An offline scheduler that runs a small, fixed graph of local workers at the same time, checks
what they produced on its own, and only then says an output is ready. It builds on
[the anticipation replay](../anticipation_replay/README.md) (#295): the replay's decision for an
observer trace is the gate, used as is.

The shared Windows workflow it stands in for: while a person works elsewhere, watch a report
export. On `ready`, check the actual output and prepare a review summary. On a transient error,
report it. On an overwrite prompt, ask. On a scope switch, hold, stop, unknown state or the
deadline, abstain.

It has two input modes on the same gate, scheduler and checkers. **Synthetic mode** (the default)
makes its own inputs and can inject one fault. **Local mode** takes two existing files a person
names with `--left` and `--right`; see [Local mode](#local-mode-two-files-you-name). Either way it
opens no app, window or socket, starts no process, and reads no file except the trace named on the
command line, the two named files in local mode, and the files its own workers write in a fresh
temporary directory, which it removes before it prints anything.

## Run it

```bash
# The demo: one request watching two exports at once, a verified Markdown review
python scripts/anticipation_workflows --trace scripts/anticipation_workflows/traces/ready.json --show-review

# The second workflow on the same scheduler: compare two revisions of a document
python scripts/anticipation_workflows --trace scripts/anticipation_workflows/traces/ready.json --workflow revisions

# A fault, injected into the synthetic fixtures (never chosen by the trace)
python scripts/anticipation_workflows --trace scripts/anticipation_workflows/traces/ready.json --fault corrupted

# A trace the replay does not answer with notify: nothing runs, nothing is claimed
python scripts/anticipation_workflows --trace scripts/anticipation_workflows/traces/switched.json
```

Options: `--workflow exports|revisions`, `--fault NAME` (synthetic only), `--left FILE --right FILE`
(local mode, both or neither), `--workers 1..8` (default 4), `--compact` (one line),
`--show-review` (the verified Markdown on stderr). Python 3.11 or later, standard library only.

stdout is one JSON summary. Exit 0 when the run ended the way it should for its trace and
fault (`accept`), 1 when it did not, 2 for a trace that is not exactly replay format 1, a refused
local input or an option that does not apply (message on stderr, nothing on stdout). A trace that
does not say `notify` ends as its decision with exit 0: nothing ran and nothing is claimed, which is
the right end for it. Check `claimed_output`, not the exit code, to know whether there is a result.

## The traces

`traces/` holds one replay format 1 file per scenario, UTF-8, the format's keys and nothing
else. A local `.gitattributes` keeps them LF on every checkout: a Windows clone with
`core.autocrlf=true` used to turn the final newline of `ready.json` into CRLF (173 bytes, the byte
test failing at byte 171). `ready.json` is the requested trace byte for byte:

```json
{"version":1,"scenario":"ready","scope":"book-a","deadline_ms":5000,"events":[{"t_ms":0,"scope":"book-a","state":"working"},{"t_ms":850,"scope":"book-a","state":"ready"}]}
```

The others change the second event: `error` (transient), `overwrite` (conflict), `held`, `stop`
(stopped), `unknown`, scope `book-b` (switched), and `ready` at 5000 ms (late). They are read by
#295's own `replay_format.load`, which refuses extra keys, duplicate keys, a byte order mark,
non-integer numbers and unknown scopes.

## How a run goes

1. `replay_format.load` and `replay_engine.replay` from #295 decide. This package has no copy
   of their rules; a test swaps the replay and checks that the gate follows it.
2. `report_error`, `ask` and `abstain` are passed through as the outcome. No worker runs.
3. `notify` builds one of two fixed graphs (`workflow_plans.py`). Its time budget is what the
   trace's deadline leaves after the decision: 5000 − 850 = 4150 ms for `ready.json`.
4. The scheduler (`workflow_scheduler.py`) runs the graph on a thread pool.
5. The outcome is `review_ready` only if every task succeeded, including the independent
   checks. Otherwise it is `withheld`, with the first task that refused and why.

The export graph. Both watchers must pass a rendezvous before either polls, so they can only
succeed when they are in flight together:

```
write-ledger   (stand-in for the exporting app)      write-summary
watch-ledger ─┐ rendezvous ┌─ watch-summary
verify-ledger                 verify-summary          (each reads the bytes back, alone)
          └──── reconcile ────┘                        (ledger by account = summary)
                draft                                  (writes review.md)
                review                                 (parses review.md; every figure must match)
```

The revision graph has the same front, then `compare` (a line diff as a patch over line ranges),
`check` (applies the patch to revision 1 and requires revision 2's exact bytes), `draft` and
`review`.

What each checker refuses, from the bytes it reads itself:

| Check | Refuses as |
| --- | --- |
| Manifest is exact JSON with five known keys | `bad_manifest` |
| Data size and SHA-256 equal the manifest's | `corrupted` |
| Manifest's request id is this run's | `stale` |
| Manifest's scope is the trace's | `out_of_scope` |
| CSV header, cells, integer cents, a `TOTAL` row equal to the sum | `malformed`, `totals_mismatch` |
| Ledger summed by account equals the summary table | `conflicting` |
| Patch rebuilds revision 2 exactly | `patch_does_not_rebuild` |
| The review's tables equal the verified figures | `review_mismatch` |

The scheduler's bounds: at most 32 tasks and 8 threads, a budget of at most 60 s, at most 3
attempts per task and only after a `TransientError`. A failure invalidates every task downstream
of it and nothing else, so the other export's checks still run. A cancel (a person's stop, or the
budget running out) stops everything that has not started, wakes waiting workers, and throws away
anything returned after it. Each attempt is timed against one monotonic clock.

Containment: the workers are a fixed dictionary of ten functions (`REGISTRY`). A task naming
anything else is refused before anything runs. Workers name files, never paths; a name must
match `[a-z][a-z0-9-]{0,40}\.(csv|json|md|txt)` and is joined to the run's own temporary
directory, symlinks are refused and files are capped at 256 KiB. Nothing from the trace becomes
a file name. A test parses every module and fails on an import outside the standard library
modules listed, or on `eval`, `exec`, `compile`, `open`, `Popen`, `system` and similar calls.

## Faults

`--fault` picks one synthetic fault for one artifact (the ledger, or revision 2; `conflicting`
changes the summary and applies to exports only).

| Fault | What the fixture does | Outcome | Reason |
| --- | --- | --- | --- |
| `none` | writes both artifacts | `review_ready` | `verified` |
| `flaky` | holds a lock for one read | `review_ready`, 2 attempts | `verified` |
| `absent` | writes nothing | `withheld` | `watch-ledger:absent` |
| `late` | data now, manifest after 1 s | `withheld` | `watch-ledger:late` |
| `corrupted` | one bit flipped after the manifest | `withheld` | `verify-ledger:corrupted` |
| `stale` | manifest from an earlier request | `withheld` | `verify-ledger:stale` |
| `out_of_scope` | manifest names the other scope | `withheld` | `verify-ledger:out_of_scope` |
| `conflicting` | summary off by 100 cents, internally consistent | `withheld` | `reconcile:conflicting` |
| `canceled` | the person stops the run | `withheld` | `canceled:stop` |
| `transient` | holds a lock for every read | `withheld`, 3 attempts | `verify-ledger:retries_exhausted:locked` |

A trace whose `ready` leaves too little time (say at 4990 ms) gives `canceled:deadline` and
exits 1, and `--workers 1` cannot pass the rendezvous and gives `no_overlap`, exit 1. Both are
safe (nothing is claimed) and both are failures of the demo, which is what exit 1 means.

## Local mode: two files you name

The same gate, scheduler and checks on two existing local files instead of synthetic ones.

```bash
# Changes to a report draft, gated by #311's observed ready trace
python scripts/anticipation_workflows --trace scripts/anticipation_workflows/traces/observed-311/ready.json \
  --workflow revisions --left scripts/anticipation_workflows/examples/report-draft-v1.md \
  --right scripts/anticipation_workflows/examples/report-draft-v2.md --show-review

# The same scheduler on a paired CSV
python scripts/anticipation_workflows --trace scripts/anticipation_workflows/traces/observed-311/ready.json \
  --workflow exports --left scripts/anticipation_workflows/examples/ledger.csv \
  --right scripts/anticipation_workflows/examples/summary.csv --show-review

# Late and conflict traces: refused before the inputs are looked at (these paths need not exist)
python scripts/anticipation_workflows --trace scripts/anticipation_workflows/traces/observed-311/late.json \
  --workflow revisions --left no-such-1.md --right no-such-2.md

# Acceptance: everything above plus an edit after selection, a re-selection, a link, on copies
python scripts/anticipation_workflows/acceptance_local.py
```

The library is the same path: `workflow_run.run_local_file(trace, workflow, left, right)`, or
`prepare_local(...)` then `execute_local(prepared)` when the selection and the run are separate
steps. Both return `(summary, review_bytes_or_None)`.

### What a replay is, and is not

The trace is an offline **workflow trigger**: if #295's replay of it says `notify`, the named
files are checked. It is not proof that anyone authorized the work, that the trace came from this
session or is fresh, or that the app that wrote the files is the app the trace describes. The
summary repeats this in `replay_is`. The inputs come only from `--left` and `--right`; a trace
holds no path, operation or command, and nothing in it becomes one.

### Order of a run

1. Both path texts are checked, with no file system access. Refused: a UNC or `//` share, `\\?\` or
   `\\.\` device namespace, a URL or `file:` scheme, a drive-relative path (`C:x`), an alternate
   data stream (`a.txt:s`), a reserved device name (`CON`, `NUL`, `COM1`…, in any folder, with any
   extension), and `/dev`, `/proc`, `/sys`.
2. The trace is read and replayed by #295. Anything but `notify` (late, conflict, held, stopped,
   switched, transient, unknown) ends here with `data_accessed: false`. The files are not opened,
   not even looked up: a missing file is not reported, because nothing asked.
3. Only now each file is looked at (`lstat`). Refused: missing, a link, a path through a linked
   folder or junction (`redirected`), anything but a regular file, a type the workflow does not
   take, a pair of different types, empty, over 256 KiB, more than one hard link, both names the
   same file. The identity (device, inode or file index), size and modification time are kept.
4. The scheduler runs. Two `intake` tasks (the rendezvous pair, so overlap is proven as before)
   each open their file read only, without following links and without blocking, check it is
   still the selected file, copy at most 256 KiB and 4000 lines into the sandbox, and write a
   manifest for the copy. A file held open by another app is retried twice, then refused
   (`locked`). A NUL byte is `binary`.
5. The synthetic mode's own checkers verify the copies, unchanged (`verify_text` or `verify_csv`,
   then `compare` and `check`, or `reconcile`, then `draft` and `review`).
6. `recheck` opens both originals again: same identity, size, time and SHA-256 as the copy, or the
   result is withheld (`source_changed`, `source_replaced`, `source_missing`).

The originals are opened read only and never written, moved or renamed; the tests check bytes,
modification time and mode after a run, also on read-only files.

### Inputs

| Workflow | `--left` | `--right` | Types |
| --- | --- | --- | --- |
| `revisions` | the earlier revision (`rev-1`) | the later revision (`rev-2`) | `.txt` or `.md`, both the same |
| `exports` | the ledger (`ledger`) | the summary (`summary`) | `.csv` |

Text: UTF-8, LF line endings, ending in a newline. A CRLF file is refused (`malformed`), not
converted, so the bytes checked are the bytes on disk.

The CSV schema (the same as the synthetic exports), UTF-8, LF, comma separated, no quoting:

```
ledger.csv                         summary.csv
account,entry,amount_cents         account,amount_cents
north,n-101,410000                 north,397500
north,n-102,-12500                 south,230000
south,s-101,230000                 west,99900
west,w-101,99900                   TOTAL,727400
TOTAL,,727400
```

`account` is 1 to 16 lowercase letters, `amount_cents` a whole number of cents, and the last row
is `TOTAL` with the column's sum. Summary accounts are unique. The ledger summed by account must
equal the summary (`reconcile`).

### The local summary

As the synthetic one, with `mode: "local"`, `replay_is`, `data_accessed`, `originals_unchanged`
and, per side, `inputs.left|right = {selected: "explicit_argument", artifact, type, bytes,
sha256}`. No path, file name or file text. The review on `--show-review` holds line ranges and
hashes for revisions, and account names and amounts for exports; that is the only place file
content appears.

### Shipped examples

`traces/observed-311/` holds three traces written by #311's offline simulator
(`perception_lab.py simulate --smoke --seed 20261220`, WPF set, #311 at `db6e2c4`), byte for byte:
`ready` at 866 ms, `late` at 5016 ms past a 5000 ms deadline, `conflict` (an overwrite prompt).
They are simulator output, not a live Windows observation. A pending #311 timing change may move
these times; the gate reads whatever the trace says. `examples/` holds a report draft in two
revisions and a paired ledger and summary, made up, pinned to LF.

## The summary

The ready trace gives (timings vary):

```json
{
  "version": 1, "mode": "synthetic", "workflow": "exports",
  "trace": {"scenario": "ready", "scope": "book-a", "events": 2, "sha256": "59aa2ece…"},
  "replay": {"decision": "notify", "event_index": 1, "t_ms": 850}, "replay_reason": "branch:ready",
  "fault": "none",
  "outcome": "review_ready", "claimed_output": true, "reason": "verified",
  "review": {"sha256": "c04de7f3…", "bytes": 517},
  "verified": {"ledger": {"sha256": "86ed1a2e…", "bytes": 131, "rows": 5, "total_cents": 275550},
               "summary": {"sha256": "0c1dbea8…", "bytes": 71, "rows": 3, "total_cents": 275550},
               "reconciled": true, "accounts": 3, "total_cents": 275550},
  "scheduler": {"workers": 4, "budget_ms": 4150, "wall_ms": 34.9, "canceled_ms": null, "max_concurrency": 4,
                "overlap": {"tasks": ["watch-ledger", "watch-summary"], "overlap_ms": 31.6, "proven": true},
                "tasks": [{"name": "watch-ledger", "worker": "watch_artifact", "state": "succeeded", "reason": "ok",
                           "attempts": 1, "start_ms": 0.02, "end_ms": 32.1, "met_ms": 0.88}, "…"]},
  "sandbox_removed": true, "expected_outcome": "review_ready", "accept": true
}
```

It holds hashes, sizes, counts and task timings. It holds no path, no file text, no trace text
other than the scenario name, and nothing about the machine or the person. For Windows
acceptance, check `accept`, `claimed_output`, `scheduler.overlap.proven` and
`sandbox_removed`.

## Timings

One Linux x86_64 container, 4 virtual cores, Intel Xeon 2.10 GHz, CPython 3.13. Nothing here ran
on Windows. 30 runs of the ready trace per workflow, each a fresh process:

| Workflow | Wall median | p95 | Max | Watchers overlapping, median | Min | Peak threads busy |
| --- | --- | --- | --- | --- | --- | --- |
| exports | 33.8 ms | 35.6 ms | 36.0 ms | 31.2 ms | 21.6 ms | 4 |
| revisions | 34.2 ms | 35.0 ms | 35.1 ms | 31.3 ms | 21.8 ms | 4 |

Most of the wall time is the fixture writers' fixed 20 ms delay and the 10 ms poll. The checks
themselves take about a millisecond each. `absent` waits for the 0.5 s watch timeout and `late`
for the 1 s writer, so those runs take 0.5 s and 1.0 s.

The overlap proof does not rely on these numbers. It is the rendezvous: a watcher passes only
when every watcher in its group has started, and a test runs the same graph on one thread and
gets `no_overlap`.

## Limits

- **Synthetic mode is synthetic end to end.** The exporter is a function that writes made-up CSV.
  Nothing here watches a real app, a real file system event or a screen. On Windows, an export is
  ready when the app says so and the file can be opened; neither is modelled beyond a lock file.
- **Local mode reads files, it does not watch them.** The files must already exist when the run
  starts; it does not wait for an export to appear.
- **Local mode's manifest is its own.** The intake writes the manifest for its copy, so the
  checkers' `stale` and `out_of_scope` checks are always met there; they prove the copy is what
  the intake read, nothing about who wrote the file.
- **Change detection is identity, size, time and, at the end, bytes.** An edit between selection
  and intake that keeps the size and the modification time (a file system with coarse times, or a
  tool that resets them) is not caught at intake; the recheck compares bytes with the copy, not
  with the moment of selection. An edit after the recheck, before you read the summary, is not
  caught at all.
- **Remote and device paths by their text, and by the real path.** A path is refused when its real
  path differs from it, which should catch a mapped network drive or a `subst` drive on Windows
  (they resolve to the share or the folder behind them), but that is untested. A cloud-synced
  folder looks local and is not refused. The same rule refuses a path through `/tmp` on macOS (a
  link) or an 8.3 short name such as `RUNNER~1`; pass the real, long path.
- **Hard links are refused** (`st_nlink != 1`), even harmless ones.
- **CRLF text is refused,** which most files saved by Windows Notepad are. Save as LF or use the
  synthetic mode.
- **Untested on Windows.** Local mode ran on Linux only. `O_NOFOLLOW` and `O_NONBLOCK` do not exist
  there; the link check before opening and the identity check after it are what stand in.
- **The rendezvous proves overlap, not speed.** Threads in CPython share one interpreter lock.
  The watchers mostly wait, so they overlap well; CPU-heavy checks would not run faster.
- **Cancel is cooperative.** A worker that never calls `sleep`, `check` or `rendezvous` runs to
  the end before the run returns. Its result is still thrown away.
- **Time budget from event time.** The budget is the trace's remaining deadline treated as wall
  time. The replay's event times are labels, so this is a choice, not a measurement.
- **One fault at a time,** on one artifact. Combined faults are not tested.
- **The manifest is trusted to be written by the exporter.** A manifest and data written together
  by a hostile writer would pass the hash check; only the request id, scope and the cross-table
  reconciliation guard against that, and only for what they cover.
- **Fixed graphs.** The two workflows are code. There is no way to describe a new one in data,
  on purpose.
