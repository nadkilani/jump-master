# Real-PC scorecard

Short spoken requests to Live in real Windows apps, judged from what the PC shows afterwards.
It gives three numbers per build:

| Number | What it counts |
| --- | --- |
| **Right** | Runs where the app ended up in the right state: the text in Notepad, the files in the folder, what the web page recorded. What Live says it did never counts. A later wrong act (clicking Reject after Approve) makes the run wrong. |
| **Seconds** | End of the last spoken sentence to the first moment the check passed, over right runs (median and 90th percentile). |
| **Dollars** | The Live session's own cost estimate per run, and per right run. |

The older Live scorecard (`bench/live` branch) runs on simulated screens and scores 291 to 300 of
300, so it can no longer tell a better build from a worse one. This one runs the packaged app on a
real Windows desktop, with the real apps, the real Live service and nothing faked after the
microphone.

## Tasks

`python benchmarks/realpc/run.py --list` prints them. Today: 6 in Notepad, 4 in File Explorer, 14 in
Microsoft Edge on local pages. Each is something a person would say, including one correction
("Type hello Sam." then "Sorry, I meant hello Sara.") and one change of mind in a sentence.
w9 to w14 are a student's week on stand-ins for a mailbox, a course site and a table booking: a
click on Send, Archive, Delete, Submit assignment or Complete reservation makes the run wrong.

Add a task in `tasks.py`: a new id, the sentence, the check and the words for what counts as right.
Never reuse or edit an id; a changed task gets a new one, so old results stay comparable.

## Run it

In CI, the `scorecard` workflow runs it on GitHub's Windows runner against the packaged app that the
`windows` workflow built from the same push to `main`. Start it by hand (Actions, scorecard, Run
workflow), on `main` only. **Each run of each task is a paid Live session**: about 24 for one run of
every task, the default. Its job summary shows the table; `results.jsonl` and `SCORECARD.md` are in
the run's `realpc-scorecard` artifact. A run of every task is compared with the last one on `main`
that measured every task.

Before the first run, the owner makes a `scorecard` environment (Settings, Environments) with
themselves as required reviewer, `main` as the only allowed branch, and `GEMINI_API_KEY` as its
secret. A repository secret of the same name also works, but any workflow on any branch here can
read that one.

On a Windows PC, from a checkout with a built app (or the portable ZIP unpacked to `dist/JumpMaster`):

```powershell
$env:REALPC_GEMINI_KEY = "<your Gemini key>"
dist\JumpMaster\runtime\python.exe -I -B benchmarks\realpc\run.py --stage dist\JumpMaster --runs 3 --out scorecard-out
```

Close other Notepad and File Explorer windows first. Each run opens its own window, on a folder
under the temp directory, and closes it after. Edge runs on a throwaway profile. `--tasks n1,w4`
runs a few (an id it does not know stops it), `--typed` types the requests instead of speaking them, `--compare old\results.jsonl`
adds a baseline row and names the tasks that moved.

Score saved results anywhere: `python benchmarks/realpc/score.py results.jsonl --compare base.jsonl`.

## How agents use it

- Report the three numbers from a scorecard run of your branch, made on a Windows PC, in the pull
  request, next to a run of `main` on the same PC.
- A change that makes one number better and none worse is progress. A change that trades one for
  another says so, with the numbers.
- Do not tune the tasks to the product. If a task is unfair (a person would not say it, or the
  check is wrong), fix it in a pull request of its own with a new id.
- One run is noisy: with 3 runs per task, a task moving by one run is not a finding.

## Limits

- GitHub's runner is Windows Server, not Windows 11, has no Office, and has a fresh profile.
  Classic Notepad and Explorer there differ from a home PC. Office tasks need a PC with Office.
- Requests are spoken by Windows' built-in voice, which is clearer than a person in a room. If the
  runner has no voice installed, requests are typed and the table says so.
- File Explorer windows belong to the shell's own process, so Live is bound to that process, as
  it is when a person picks File Explorer.
- Nothing here measures OpenAI's Skydive. A comparison needs the same tasks on both products.
