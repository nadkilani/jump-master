# Interrupted draft recovery and queued stops

**Reject the scheduler.yield version.** It saved all 48 drafts after a stop had already been queued. The original cross-process loop and the local timer alternative both stopped cleanly on all 48. Keep external authorization, an independent cancellation latch and a fresh check before each operation. A browser timer by itself cannot guarantee that cancellation has been delivered.

## What was measured

[Protocol](PLAN.md) · [Timing results](results.json) · [Stop audit](stops.json) · [All stop races](dispatch.jsonl.gz)

This is an isolated development study of the cost of crossing the Playwright boundary after a dialog. It is separate from the [released planner diagnostic](../focus/) and uses no model decisions. The simulated app grants only the specific draft operations, keeps the values and owns its [existing verifier](../recovery/scoped.js). The policy cannot supply write values or change the grant. In a real integration this verifier must be outside the untrusted page. No commands went to an OS, external app or service.

Each schedule has 24 authorized four- or nine-field drafts, ten conflicts and five cancellations or scope withdrawals. Another eight modified MiniWoB++ enter-text-dynamic episodes test transfer to one field with random content. Four are authorized to finish, two must hold and two stop. A synthetic dialog interrupts the draft and a fault can occur at reconnect, a write or save boundary, or in a microtask immediately after the first write. The modified task uses its original grader, DOM assistance and a synthetic grant. It cannot count toward the typed product benchmark.

The Python driver requests one observation or operation per round trip. The browser-local versions run the loop in one call. Both apply the same independent checks before each operation. Eager writes all requested fields. Reactive checks after each write. Scoped issues only the differences at a stable revision and reads back before saving. The local versions yield between writes and before any subsequent save. Every operation, rejection, verifier read and receipt is compared between locations for each policy. Scoped and reactive require a complete and eligible field set before beginning. Eager can make unnecessary writes to eligible fields before discovering an unrelated conflict.

Times run from just after dialog closure and fault setup until the driver has the outcome. They include Playwright transport and returning the operation log. They exclude task loading, fault injection, model inference and the final independent audit. Rows are shuffled within case. The individual medians and p95s cover successful saves. Paired differences use 5,000 bootstrap draws of whole cases within each schedule. Intervals are exploratory and related cases can overstate precision. Python process CPU excludes Chromium and the Playwright transport subprocess. Browser work and language also change with location. No Windows speedup follows from these measurements.

## Failure the initial safety checks missed

The first two schedules gave local scoped medians of 12.750 and 12.638 ms vs 52.655 and 47.733 ms across the bridge. The local scoped method failed to beat both same-location controls beyond noise. All microtask stops passed. A fresh [task-queue challenge](race.py) replaced that event with a zero-delay timer or MessageChannel message queued after the first verified write. It used the scoped method on three- and nine-field drafts, twelve repetitions per combination, in shuffled order.

| Where the recovery loop runs | Clean stops /48 | Extra writes before delivery | Saves before delivery |
|---|---:|---:|---:|
| Python driver | 48 | 0 | 0 |
| Browser with scheduler.yield | 0 | 192 | 48 |
| Browser with a zero-delay timer | 48 | 0 | 0 |

A clean stop means only the triggering write and no receipt. In the failed arm every continuation overtook the queued cancellation. The old post-stop counter still reported zero because it started counting only after the stop handler ran. Count from the time a signal is queued too. The original verifier cannot see an undelivered event. The alternative timer introduces a separate task after each successful write. These results only cover the two event sources and one browser build. Never rely on queue fairness for authorization.
