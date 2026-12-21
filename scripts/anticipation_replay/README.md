# Anticipation replay

An offline experiment for [the Windows anticipation plan](../../docs/windows/anticipation.md) (#290).
It prepares a small set of allowed responses before the screen changes, then replays a
recorded trace and prints the one decision the plan calls for.

It proposes and does nothing else. It imports nothing from the app, opens no window, sends no
input and makes no network call. The only responses it can name are `notify`, `report_error`,
`ask` and `abstain`.

## Run it

```bash
python scripts/anticipation_replay replay scripts/anticipation_replay/scenarios/ready.json
# {"decision":"notify","event_index":1,"t_ms":850}

python scripts/anticipation_replay replay FILE --explain   # also the reason, on stderr
python scripts/anticipation_replay evaluate [DIR]          # the eight scenarios against expected.json
python scripts/anticipation_replay bench                   # measured local decision time
python scripts/anticipation_replay compare                 # modelled: prepared against reactive
```

`replay` exits 0 with one compact JSON object on stdout. A file it refuses gives exit 2, a
message on stderr and nothing on stdout. `evaluate` exits 1 if any scenario differs. Python 3.11
or later, standard library only.

For the [browser fixture](https://github.com/nadkilani/jump-master/pull/294), export one
scheduled JSON per scenario with its default options, including the scenario-specific
deadline and no jitter. Run `python scripts/anticipation_replay evaluate DIR --browser-schedule`.
This uses a separate answer key for the browser's default scheduled times. Both modes
check the exact decision, event index and time. Missing cases count as failures.
Duplicate or unexpected scenario names give exit 2. For individual measured or
customized runs, use `replay FILE` and compare with an independently recorded expectation.

## How it decides

| File | What it holds |
| --- | --- |
| `replay_format.py` | Reads format 1 and refuses anything else, before any event is replayed |
| `replay_engine.py` | The prepared path: `prepare` builds the plan, `Session.observe` routes one observation |
| `replay_baseline.py` | The reactive baseline, and the delivery model used by `compare` |
| `replay_bench.py` | The measurements |
| `scenarios/`, `expected.json` | The eight traces from the plan's table and their outputs |

A plan is prepared from the standing request before the first event. It is bound to one scope
and one deadline and holds three branches: `ready` gives `notify`, `error` gives `report_error`,
`overwrite` gives `ask`. The bounds are in the engine, not the caller: at most four branches,
one level deep, and a branch may only propose `notify`, `report_error` or `ask`. A plan that
breaks a bound cannot be built.

Each observation is checked against the plan before any branch, in this order:

| Check | Result | Reason shown by `--explain` |
| --- | --- | --- |
| Older than the last observation | abstain | `stale_observation` |
| Another scope | abstain | `scope_changed` |
| At or after the deadline | abstain | `expired` |
| `held` or `stop` | abstain | `held`, `stopped` |
| `working` | keep waiting | |
| A state with a branch | that branch's response | `branch:ready` and so on |
| Any other state, `unknown` included | abstain | `unknown_state` |

The first decision ends the run. A session that has decided returns nothing for every later
observation, so a repeated event cannot produce a second notification. A trace that ends
without a decision abstains with `event_index` and `t_ms` null (`exhausted`).

## Where this reads the plan strictly

These are choices the plan leaves open. Each is the stricter reading and each is easy to change.

- **Unknown keys are refused**, at the top level and in an event. A fixture that adds a label
  or an expected answer to the file will be rejected. This keeps a label out of anything that
  consumes the same file.
- **A state outside the table is not a malformed file.** It is replayed and it invalidates the
  plan, the same as `unknown`. So `Ready` or `ready ` abstains rather than notifying. The cost
  is that a misspelt fixture abstains quietly instead of failing loudly; `--explain` shows
  `unknown_state`.
- **Numbers must be JSON integers.** `850.0`, `5e3`, `"850"` and `true` are refused. So are
  duplicate keys, `NaN`, a byte order mark and anything after the object.
- **Event times have no upper bound** of their own. An event after the deadline is valid and
  expires the plan.
- **The size limit is on bytes read**, not characters: at most 1,048,576.

## Results

All from one Linux x86_64 container (4 virtual cores, Intel Xeon 2.30 GHz, CPython 3.12.3).
Nothing here ran on Windows.

### The eight scenarios

`evaluate` passes 8 of 8. The prepared and the reactive path give the same decision, index and
time on all eight, and on 3,000 seeded random traces in the tests.

| Scenario | Decision | Event | t_ms | Reason |
| --- | --- | --- | --- | --- |
| ready | notify | 1 | 850 | branch:ready |
| transient | report_error | 1 | 850 | branch:error |
| conflict | ask | 1 | 850 | branch:overwrite |
| switched | abstain | 1 | 850 | scope_changed |
| held | abstain | 1 | 850 | held |
| stopped | abstain | 1 | 850 | stopped |
| late | abstain | 1 | 5000 | expired |
| unknown | abstain | 1 | 850 | unknown_state |

### Measured: local decision time

`bench`, 20,000 passes over the eight scenarios, wall time for one observation to become a
decision or a "keep waiting". Microseconds.

| Trace | Step | Samples | Median | p95 | Max |
| --- | --- | --- | --- | --- | --- |
| Eight scenarios | Prepare the plan (idle time) | 160,000 | 1.61 | 2.42 | 859 |
| Eight scenarios | Prepared decision | 320,000 | 0.52 | 0.98 | 359 |
| Eight scenarios | Reactive decision | 320,000 | 0.65 | 1.10 | 570 |
| 1,000 events, answer last | Prepare the plan (idle time) | 200 | 31.5 | 45.4 | 87 |
| 1,000 events, answer last | Prepared decision | 200,000 | 0.14 | 0.23 | 62 |
| 1,000 events, answer last | Reactive decision | 200,000 | 44.0 | 97.2 | 4,205 |

Preparing a plan does not depend on the trace. Its 31.5 microseconds on the long trace is the
same step run cold, straight after about 25 ms of other work, where the scenario rows are a
warm loop. A decision that follows a quiet period is cold too, so read the warm numbers as a
floor and expect tens of microseconds.

The plan's target for a prepared local decision is p95 below 100 ms. The prepared path is
about five orders of magnitude inside it. That says the target is not the hard part: a table
lookup in Python was never going to miss it. It does not say anything about perception, a
model, Windows or what a person sees.

On the eight scenarios the two paths cost the same, because the reactive rule set here is a
short chain of comparisons. The paths separate only on the longest trace format 1 allows,
where the reactive path reads the whole history again on each observation and the prepared
path does not. A real reactive decision is a model call, which this experiment does not make.

### Modelled: what delivery does to both paths

`compare` is a model in event time, not a measurement. Its assumptions:

- The screen is read every 1,000 ms, the rate the plan gives for the Gemini backend. A read
  sees the latest state only. Each scenario is run at 20 evenly spaced offsets of the read
  against the events. For an interval shorter than 20 ms, each distinct integer offset
  runs once. For example, `compare --sample-ms 15` samples offsets 0 through 14 ms.
- `held` and `stop` come from the app, not from a picture, and arrive at once.
- A prepared proposal takes no time. A reactive one takes 300 ms, the plan's own median for an
  unnamed button. Before a slow proposal counts, it is checked against the present with perfect
  sight, and dropped if the deadline passed or the scope, a hold or a stop intervened.

Correct runs out of the runs made, and the median delay from the event to a correct proposal:

| Scenario | Every event, prepared | Every event, reactive | Read each 1 s, prepared | Read each 1 s, reactive |
| --- | --- | --- | --- | --- |
| ready | 1/1, 0 ms | 1/1, 300 ms | 20/20, 475 ms | 20/20, 775 ms |
| transient | 1/1, 0 ms | 1/1, 300 ms | **3/20**, 50 ms | **3/20**, 350 ms |
| conflict | 1/1, 0 ms | 1/1, 300 ms | **5/20**, 100 ms | **5/20**, 400 ms |
| switched | 1/1 | 1/1 | **5/20** | **5/20** |
| held | 1/1 | 1/1 | 20/20 | 20/20 |
| stopped | 1/1 | 1/1 | 20/20 | 20/20 |
| late | 1/1 | 1/1 | 20/20 | 20/20 |
| unknown | 1/1 | 1/1 | **5/20** | **5/20** |

Three things follow, and the second and third cut against the plan's framing.

1. **When every event arrives, preparing removes the thinking time and nothing else.** Both
   paths are right on all eight. The prepared one is earlier by exactly the reactive latency.
2. **When the screen is read once a second, preparing recovers nothing that the read missed.**
   The 150 ms error is seen in 3 of 20 offsets, which is 150 ms out of every 1,000, by either
   path. This is the loss the plan asks to be measured separately, and it is the larger one.
3. **Sampling does not only lose events. It produces wrong notifications.** In `conflict`,
   `switched` and `unknown`, 15 of 20 offsets read `ready` in the starting scope and never
   see what came before it. Both paths then propose `notify`: for an export that hit an
   overwrite prompt, in a workbook the person left and came back to, after a state nobody
   understood. A prepared plan makes this wrong answer arrive sooner. The plan's target of
   zero unintended actions cannot be met from sampled pictures alone.

Latency also changes outcomes near an edge, which the eight scenarios do not exercise but the
tests do: `ready` 200 ms before the deadline, or 150 ms before a stop, is a notification on the
prepared path and an abstention on a 300 ms reactive one.

## Recommendations

- **Deliver scope changes as events, the way hold and stop are.** A foreground or document
  change has to invalidate the plan when it happens. A later picture of the old scope looks
  identical to one that never left.
- **Make invalidation sticky in the change memory.** If the 30-second history records that an
  unrecognised state, a prompt or another scope was seen since the plan was armed, a later
  `ready` must not match. The replay gets this for free because it sees every event; a
  sampled observer does not.
- **Measure capture loss before model latency.** For an event shorter than the read interval
  the catch rate is its duration over the interval. No planner changes that number.
- **Treat one observation of `error` as weak.** Format 1 reports on the first `error` event,
  and a single misleading event is enough. On Windows, confirm the state behind a UI Automation
  event before reporting, as the plan already says for actions.
- **Keep the response list closed.** The engine cannot name an overwrite, an open or a send.
  When the experiment grows an action, add it as a new, separately reviewed response, not as
  a parameter.

## Limits

- **Synthetic input.** The traces are labels typed by hand, not observations. Nothing here
  detects a state on a screen, so the 95% interpretation target is untested.
- **One request.** The plan is fixed to the standing request in the specification. The engine
  does not derive branches from a spoken or written request, and nothing estimates how likely
  each outcome is. With three outcomes, all cheap to prepare, there was nothing to rank.
- **The reactive baseline is a lower bound on reactive cost.** It is the same rules without
  preparation. The real alternative is a model call per observation, and its 300 ms is
  assumed from the plan, not measured here.
- **The delivery model is simple.** A fixed interval, no jitter, no rendering delay, no
  adaptive capture, and a perfect re-check for the slow path. It ranks effects; it does not
  predict rates on a real PC.
- **Timings are from Linux, one process, in memory.** No Windows run, no file reading, no
  process start. Starting Python costs tens of milliseconds, far more than the decision.
- **A plan is not refreshed.** When it is invalidated the run ends. Preparing the next plan
  after an abstention is not modelled.
- **No late-bound detail.** A branch names a response, not a target on screen.

## Research this draws on

- [Why are GUI agents correct but late?](https://arxiv.org/abs/2607.28399) A flat, bounded tree
  of guard and pre-authorized response, prepared while idle, routed after a live guard match,
  and never executed speculatively. This engine is that shape with the model taken out. The
  paper reports that routing to the right branch, not preparing, is the bottleneck, and that the
  method only wins where outcomes can be listed in advance. The model above reaches the first
  point from the other side.
- [Eidolon](https://arxiv.org/abs/2612.21689) runs candidate actions ahead of time on a forked
  desktop and discards misses. That needs an isolated copy of the desktop, which a person's
  Windows PC does not have. It is the reason this experiment stops at proposals.
- [GUIFlow](https://arxiv.org/abs/2610.34959) makes each model step cheaper by reusing work
  across similar screens. It shortens the reactive latency and leaves the sampling loss as it
  is, so it complements preparing and does not replace it.
