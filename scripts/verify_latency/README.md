# How much preparation can a verifier reuse?

Load a parser once for an active, scoped watch and reread the output after
each event. Compare this with spawning a new process on demand or giving
it a perfect 100 ms warning. This isolates a possible source of latency.
Jump Master already warms a Live worker. We have no evidence that its
Windows response currently pays a PDF process startup cost.

Run from the repository root in a disposable Python 3.12 environment.

```sh
python -m pip install pypdf==6.21.4
python -m scripts.verify_latency.bench --rounds 10 --lead-ms 100
```

The script makes its own temporary 12-page blank PDFs. It shuffles six
cases and the three modes each round. It times from just after writing
(or leaving a stale file) through dispatch, read, parse, checks and return
to the caller, including any unfinished startup. Shutdown is outside the
timer. The resident pool remains open throughout. No watching, speech,
desktop automation or display work runs here.

| Linux, Python 3.12.14, Xeon Platinum 8573C | Trials | Reaction p50 ms | p95 ms | Under 100 ms |
| --- | ---: | ---: | ---: | ---: |
| Spawn at event | 60 | 218.75 | 306.73 | 0 |
| Start early, median measured lead 102.64 ms | 60 | 106.89 | 272.67 | 14 |
| Reuse one loaded worker | 60 | 2.16 | 5.16 | 60 |

Resident startup (first submission to import reply) took 270.19 ms once.
All 180 verdicts matched. Only a fresh valid export passed. A stale file
has identical geometry but an earlier marker. A truncated file and a
wrong page size fail separately. Two valid files are discarded because
the test changes the current instruction after dispatch and before
consuming the result. That last test is a deterministic ordering check.
It cannot establish race freedom or cancellation latency in Live.

## Windows handoff

1. Run the same command on the target machine. Split existing reaction
   times into event dispatch, queue, initialization, fresh read, validation
   and reporting. Estimate removable work before introducing a worker.
2. Compare a session-scoped parser with cold and early startup, including
   memory, idle CPU, concurrent jobs and interruption during parsing. Keep
   scope checks and the stop path independent. Drop pending replies on
   revision, stop, expiry, scope or process identity change. Never cache
   file contents as evidence for a later event.
3. Use fresh synthetic files only. A fixture marker proves this controlled
   replacement. It cannot establish the identity, safety or correctness of
   arbitrary PDFs. Avoid long-lived parsers for untrusted documents without
   addressing isolation and retained state. No product integration here.
