# Parallel review benchmark

Scores `freefall.parallel_review`, the worker the Windows app uses to compare two selected
files, on 100 seeded synthetic cases. It covers both workflows (`revisions` for two `.txt`
files, `exports` for a ledger and summary `.csv`), with inputs that should get a review and
inputs that should be refused. Prints one compact JSON scoreboard.

It is offline. It writes each case into a new temporary folder, deletes the folder afterwards
and never opens an existing file. The only program it starts is the Python running it. It makes
no network call and no model call, and it does not capture the desktop. The scoreboard holds
no file content and no paths.

## Run it

Windows, PowerShell, from the repository root, with Python 3.11 or later:

```powershell
py -3 scripts\parallel_review_bench --smoke                       # the first 10 cases, about 1 s
py -3 scripts\parallel_review_bench --out "$env:TEMP\prb.json"    # all 100, about 10 s
```

Linux or macOS:

```bash
python3 scripts/parallel_review_bench --smoke
python3 scripts/parallel_review_bench --out /tmp/prb.json
python3 scripts/parallel_review_bench --case 40 --show   # one case; its synthetic inputs go to stderr only
python3 scripts/parallel_review_bench --review-format historical   # the display format before #316
```

To score the #316 worker at `592666a` without touching this checkout (git must have the commit:
`git fetch origin 592666a219ca8a95b249e54206d9a8eeba1b15c2`):

```bash
python3 scripts/parallel_review_bench/demo.py            # exports that commit's src/ to a temporary folder, runs there, deletes it
python3 scripts/parallel_review_bench/demo.py REV --smoke   # another commit; extra arguments go to the bench
```

Expected today, seed 316: 97 of 100 pass with the desktop format. Cases 35 (U+2028) and 36
(U+0085) fail as `not_a_patch`, because the worker splits lines where a text editor does not,
and case 73 (14-digit amounts) fails as `false_refusal`. Those are worker faults, not oracle
ones. Scored with `--review-format historical`, the same worker gets 93, because it no longer
prints that format; the worker at this branch's base gets 96 with `historical` (35, 36, 40, 73).

The #316 worker at `4a159e7` gets 100 of 100 with the desktop format, before and after the
quoting rule below was added to the oracle.

Exit 0 when every case passes, 1 when any fails, 2 for bad arguments. `--seed N` changes the
generated content but keeps the case plan (default 316). `--review-format` picks the display
format the revisions oracle reads, `desktop` (default) or `historical`. `--budget-s` stops new cases after that
many seconds (default 600). Cases left out are `not_run`, and a `not_run` case fails. Each
launched worker has 20 s.

## What one case does

1. Writes the two inputs into `<temp>/prb-*/case NNN/` under names with spaces.
2. Sends the real version 1 request, `{"version":1,"workflow":…,"left":…,"right":…}`, on stdin to
   a new `python -B -s -P -m freefall.parallel_review`, as the app does. **Launch time** is the
   wall time of that process, including interpreter start.
3. Sends the same request bytes to `parallel_review.request` in this process. **App time** is that
   call alone. The scheduler class is replaced by a subclass that calls the original and keeps its
   `RunResult`. That gives the shared scheduler's own evidence: whether both loads passed their
   rendezvous (`met`), how long they ran at once (`overlap_ms`) and its wall time (`sched_ms`).
4. Checks that the two answers agree and that every input file is byte for byte unchanged, with
   no file added or removed. It also checks that the reply has the documented shape: one line,
   exit 0 with `ok`, `parallel`, `verified`, or exit 1 with one of the fixed messages, and
   nothing on stderr.
5. Scores the reply against ground truth from `prb_oracle.py`, which imports nothing from
   `freefall`.

## Ground truth

- **Revisions.** A line ends at CRLF, LF or a lone CR, as in a text editor. A leading byte order
  mark is not text. The review must read as a patch that turns the left file into the right one.
  Each Before block must be the left file's text at the line it names, and each After block the
  right file's text at its line. Unchanged lines must separate the sections, the header must count
  them, and applying them must give the right file exactly. Identical text must give "Both
  documents have the same text.". No section may show lines that did not change. Lines that
  differ only in their endings must be labelled "Line ending changed". The extra lines a review
  marks beyond the smallest edit are counted (`excess`) but not judged.
- **Display format.** `desktop`, the default, is what the worker in #316 prints. A Before or After
  block shows each line without its ending, joined with LF, and each blank line as its own
  `(blank)`. As in `4a159e7`, a line that is the literal text `(blank)`, starts with `"`, or ends
  in whitespace is shown as a JSON string with non-ASCII kept (`"(blank)"`, `"\"q\""`, `"end "`).
  One line whose ending alone changed is `Line N · Line ending changed`; two or more
  in a row are `Lines X–Y · Line endings changed`, with an en dash, the exact first and last
  line, and every line in the run changed. A skipped `(blank)`, a span one line short or long,
  or a label on a line whose ending did not change is rejected. `historical` reads the earlier
  format (blocks keep their internal endings, one `(blank)` for a wholly blank block, and one
  `Line N` label may cover a run). It is used only when asked for, and its verdicts are as before.
- **Exports.** Each account's total in cents is fixed when the case is built. The review must
  show exactly those accounts and amounts and the grand total. Mismatched accounts with the same
  grand total must be refused as a conflict.
- **Refusals.** Each invalid case lists the messages that count as correct. A different message
  is `wrong_reason`.

## Outcomes

| `out` | Meaning |
| --- | --- |
| `successful` | A review that matches the ground truth, with both loads met and overlapping |
| `refused` | One of the worker's fixed messages. It passes only if a refusal was expected and the message is one listed for the case |
| `incorrect` | A review that is wrong or should have been withheld, a malformed reply, disagreeing answers, a changed input, or a path in the output |
| `not_run` | The time budget ran out |

`exp` is `review`, `refusal`, or `either` for the four race cases. In those, the right file is
rewritten in place, at the same size, while the request runs. A refusal passes. A review passes
only if it is correct for one of the two versions.

## The 100 cases

| Ids | What |
| --- | --- |
| 1-10 | Smoke: an edit, an agreeing export, identical text, a same-total swap, a removed final newline, invalid UTF-8, a missing file, swapped export roles, a Unicode edit, request version 2 |
| 11-20 | Edits: several sections, inserts at either end, deletions, block replacement, 200 lines |
| 21-28 | Repeated lines and blank lines |
| 29-36 | Unicode: accents, CJK, emoji sequences, combining marks, NFC against NFD, Arabic, U+2028, U+0085 |
| 37-44 | Byte order marks, CRLF, LF, CR and mixed endings |
| 45-60 | Text that must be refused: NUL, a direction override, empty, too large, too many lines, bad encodings, wrong type, same file, hard link, relative path, folder, missing file, unknown workflow. Case 58 replaces the file after selection; the review must show the new bytes |
| 61-64 | The race cases |
| 65-76 | Exports that agree: line endings, BOM, Unicode and quoted names, zero, negative and 14-digit amounts |
| 77-82 | The same grand total with different accounts: swapped, one cent moved, rotated, renamed, merged, split |
| 83-96 | Malformed CSV |
| 97-100 | Malformed requests |

## Scoring what the desktop showed

`prb_desktop.py` lets an external Windows harness score the review the WPF app showed, against
the same generated truth. It starts no process and takes no user input.

- `create_case(case_id, folder, seed=316)` writes the case's two files into `folder`, which must
  be an existing, empty, absolute folder, and returns `{"workflow", "left", "right"}` with the
  two paths. Only 58 stable cases are offered: the reviews and account conflicts in 1-44 and
  65-82 (`case_ids()` lists them). Anything else raises `ValueError`.
- `score_case(case_id, review, refused, seed=316)` returns `{"ok": bool, "why": code}`, with no
  path or file text. `refused` must be a bool. With `refused=False`, `review` is the review text
  exactly as in the reply's `review`; with `refused=True`, it is the error text exactly as in the
  reply's `error`. No newline or whitespace is normalised. A refusal passes only for an account
  conflict whose generated files really hold different per-account totals, and only with the
  conflict message.

| `why` | Meaning |
| --- | --- |
| `ok` | Correct |
| `bad_argument`, `empty` | `refused` not a bool, `review` not a str, or blank text |
| `unknown_error` | Refused with text that is not one of the worker's fixed messages |
| `false_refusal`, `wrong_reason`, `no_mismatch` | A refusal where a review was due, the wrong message, or no real mismatch |
| `error_as_review`, `accepted_invalid` | A fixed message passed as a review, or a review of a conflict |
| oracle codes | `not_a_patch`, `unreadable`, `false_change`, `wrong_amount` and the rest above |

```python
import sys, tempfile

sys.path.insert(0, r"scripts\parallel_review_bench")
from prb_desktop import case_ids, create_case, score_case

for case_id in case_ids():
    with tempfile.TemporaryDirectory() as folder:
        case = create_case(case_id, folder)
        text, refused = ...  # select case["left"] and case["right"] in the app; read what it shows
    print(case_id, score_case(case_id, text, refused))
```

`desktop_example.py` runs that loop with `freefall.parallel_review.request` in process standing in
for the app. With this checkout's older worker it gets 51 of 58; with `4a159e7` on the import
path it gets 58 of 58:

```bash
python3 scripts/parallel_review_bench/desktop_example.py
mkdir /tmp/w && git archive 4a159e7 src | tar -x -C /tmp/w
PYTHONPATH=/tmp/w/src python3 scripts/parallel_review_bench/desktop_example.py
```

## The scoreboard

`pass`, `fail`, `outcomes`, `by_expectation` and `failures` (id, category, reason) come first.
`launch.ms` and `app.ms` are separate distributions (min, p50, p90, max): launch time includes
interpreter start and app time does not. `app.scheduler_ms` and `app.overlap_ms` come from the
scheduler's records. `module` holds the first 16 hex digits of the SHA-256 of the two measured
source files. `host` holds the OS, release, machine, Python version and CPU count, and nothing
that names the machine or a person. `rows` has one entry per case.

These are local measurements of one worker on one machine. They do not compare it with
anything else.
