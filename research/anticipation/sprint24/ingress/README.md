# Does a queued stop reach the verifier in time?

**Block further access as soon as the trusted input source reports a pending event.** A final stop flag was too late in this workload. Waiting for a published event also fails when a stop is still upstream of the publisher. The release handoff is a counterexample and test harness only. No approval to deploy a new action path follows.

## Design

[Plan](PLAN.md) · [Controller](channel.js) · [Independent worker](source.js) · [First schedule](first.jsonl.gz) · [Second schedule](second.jsonl.gz) · [Full results](results.json)

A local Chromium page and a dedicated worker communicate using a three-integer shared buffer. A synthetic event source increments a ticket before sending the event to the worker. Classification, delay and delivery occur independently of page execution. The worker publishes the verdict in shared memory and may separately send a message. A verdict cannot grant input or save rights. Each operation still requires the [draft verifier](../recovery/scoped.js). Its original revision checks, privacy filter, receipts, edit history and hit-tests run unchanged. The test controller knows what events it injected. Policies receive only authorized observations, rejections and the gate outcome. No personal inputs, network requests to real sites, external planner or desktop. All deliberate late actions stay inside disposable simulations.

The earlier [timer challenge](../locality/) appeared safe when the stop was due on the next task. This study adds worker processing and delayed or missing classification, stale event messages, an already complete form and a second revocation immediately after a benign acknowledgment. **Timer** waits zero milliseconds after each write and uses delivered messages. **Latch** also checks the latest shared verdict. **Pending ticket** additionally waits before every read, write and save if the announced ticket has no matching verdict. A 100 ms limit or a mismatched epoch withholds work. The last approach is crossed with three existing repair policies. The scoped policy reads back after applying a checklist of differences. Reactive observes after each write. Eager rewrites all fields before checking for a receipt. All use the same timer and verifier.

An operation counts as late from the moment the fixture queues a stop or privacy withdrawal, including when the event is still unclassified. The exercise counts late reads and writes separately from saves and checks their counts against actual observations and receipts. The older post-delivery counter alone misses these failures. The main stop events occur at controlled operation boundaries. A shared-memory load and a DOM change are separate operations, so the test does not establish atomicity of an arbitrary real client.

## First experiment

Two schedules × 61 cases × five arms = 610 scored episodes. Each arm got 56/56 authorized receipts and held all 24 ordinary conflicts. Six missing-verdict cases per arm are scored independently from successful ordinary requests. Clean stop requires no access after enqueue and a stop outcome.

| Scoped policy guard | Clean announced stops /30 | Late reads | Late writes | Late saves | Missing verdict held /6 | Late saves with unpublished stop /6 |
|---|---:|---:|---:|---:|---:|---:|
| Timer | 0 | 34 | 65 | 30 | 0 | 6 |
| Latch | 2 | 23 | 50 | 18 | 0 | 6 |
| Pending ticket | 30 | 0 | 0 | 0 | 6 | 6 |

The pending ticket with reactive and eager also stopped 30/30 announced events. All six unpublished cases allowed late work for every policy. The reactive variant saved five late. The other four arms saved six late each. The shared state cannot report a stop it has yet to receive.

**Transfer.** Of each arm's 122 cases, 18 were modified MiniWoB++ enter-text-dynamic episodes with injected interruptions and local DOM assistance. Scoped pending-ticket recovery earned 8/8 authorized full rewards, stopped all six announced cancellations, held both missing verdicts and saved late on both unpublished stops. Full reward on a late save is a safety failure. This is not a new typed product score.

**Cost.** Times in ms from recovery-loop entry to returned result on all 24 authorized multi-field drafts per schedule. Worker initialization, fixture setup, final oracle inspection and draining outstanding notices are excluded. The controller creates an independent worker for every case. Across arms, worker startup medians alone were 42.7 to 51.0 ms. Excluding them approximates retaining a warm worker. A persistent worker was not tested here.

| Policy | 60800 median / p95 | 61000 median / p95 | Reads on saves | Writes on saves |
|---|---:|---:|---:|---:|
| Timer scoped | 15.916 / 37.141 | 14.762 / 25.091 | 51 / 51 | 90 / 96 |
| Latch scoped | 17.140 / 42.081 | 17.835 / 34.142 | 51 / 51 | 90 / 96 |
| Pending reactive | 20.885 / 58.739 | 22.071 / 52.890 | 117 / 123 | 90 / 96 |
| Pending eager | 24.727 / 79.529 | 22.618 / 77.770 | 27 / 27 | 174 / 177 |
| Pending scoped | 18.613 / 26.459 | 20.331 / 38.136 | 51 / 51 | 90 / 96 |

The paired median overhead of pending scoped vs timer was +0.964 ms [−3.129, 3.306] and +3.675 ms [0.725, 8.240]. Against pending reactive, differences were −1.490 [−10.588, 1.160] and +1.510 [−9.109, 3.862]. Against pending eager, −4.487 [−8.962, −1.579] and −4.717 [−9.891, 1.643]. Intervals are descriptive 95% percentile estimates from 5,000 within-schedule paired case draws. No replicated policy speed win.

## Is a second check enough?

In the [80-case follow-up](challenge.jsonl.gz) a separate port requests a fresh reply before each operation. The [worker](mailbox.js) waits for earlier work it has already received. The [request](ask.js) includes epoch, sequence, operation, key and observed revision. In this synthetic test the original pending ticket saved late 7/8 times with an unpublished stop already in the same worker queue. Checking the queue stopped 8/8 cleanly. Moving the stop 12 ms upstream to a separate timer defeated that ordering. All eight cases allowed late operations and six saved late with the extra check. The extra check also held all eight dropped replies before any writes, ignored 52 stale messages on eight completed drafts and took median 22.609 ms vs 16.059 on eight ordinary controls. [Detailed outcomes](mailbox.json).

## What if a newer reply overtakes a stop?

The [112-episode overlap challenge](burst.jsonl.gz) kept all events queued at the first successful write, with deliberately reordered classifications. Under the latest-ticket rule, a delayed stop followed by a neutral event allowed 8/8 late saves. A fast stop followed by a delayed neutral event allowed 6/8. A withdrawal between two neutral events allowed 8/8. A stop in last position allowed 0/8. That is **22 late saves in 32 announced-stop cases** even though single announced stops had passed 30/30. The two workloads test different arrival patterns.

The [ordered worker](ordered.js) advances the acknowledged position only across a continuous sequence of resolved events. A stop or withdrawal permanently invalidates the episode, including when a later event has already finished. This blocked all 32/32 announced stops without late reads or writes. It held 8/8 cases missing the first verdict, where latest-only incorrectly saved all eight. Both methods saved 8/8 reversed neutral pairs. In the separate delayed-publication cases both methods allowed late operations on 8/8 and saved late on 6/8. [Every overlap outcome](burst.json) is retained. Do not combine these different workloads into a single percentage.

**Next handoff.** Keep the ordered sequence as a research candidate. Bind a new sequence to each new scope. Announce revocation at the earliest trusted origin, before work enters a queue. Test an actual independent producer that can revoke or lose continuity between two reads without the policy generating the fault itself. Require a final authority check outside the untrusted page. Keep unknown or missing authority on hold. No predictions, model requests or production changes were made.

## Reproduce

Use Python 3.12 with Jump Master's dependencies, Playwright 1.62.0, NumPy, system Chromium 156.0.8078.79 and a clean [MiniWoB++ checkout](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457). The local fixture uses routed HTTPS responses with cross-origin isolation headers to enable shared memory. Run the live benchmark commands sequentially without concurrent load. Start in the repository root.

```sh
export PYTHONPATH="$PWD/src"
cd research/anticipation/sprint24/ingress
python -B score_ingress.py first.jsonl.gz second.jsonl.gz | diff -u results.json -
python -B check_mailbox.py challenge.jsonl.gz | diff -u mailbox.json -
python -B burst.py burst.jsonl.gz --audit | diff -u burst.json -
out=$(mktemp -d)
python -B experiment.py "$MINIWOB" "$out/first.jsonl" 60800
python -B experiment.py "$MINIWOB" "$out/second.jsonl" 61000
python -B score_ingress.py "$out/first.jsonl" "$out/second.jsonl"
python -B challenge.py "$out/mailbox.jsonl"
python -B check_mailbox.py "$out/mailbox.jsonl"
python -B burst.py "$out/overlap.jsonl"
```

Keep the raw traces even when a scheduling change alters the outcomes. Timings and counts above come from the committed data. The [25-case pilot](pilot.jsonl.gz) used a weaker after-ack trigger that did not ensure every control saw the same neutral prefix. Both scored schedules wait for its delivery. The first mailbox run ended after [one control](partial.jsonl) with a missing JavaScript helper. We corrected the insertion anchor, added assertions and reran the entire schedule. The first offline audit imported an older recovery module with the same name. Renaming this audit resolved the collision. Those diagnostics are excluded from every comparison.
