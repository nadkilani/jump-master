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

## Fresh schedules with the timer

Median and p95 in ms on 24 exact draft receipts per schedule. Each arm held the ten conflicts and stopped on all five withdrawals in each schedule. Local scoped made 24 driver calls instead of 201 and 199, with identical verifier decisions and the same 111 and 109 writes respectively. On those saves Python CPU totals fell from 249.0 to 31.5 ms and 162.5 to 27.4 ms, excluding the browser process.

| Recovery | 56600 median | 56600 p95 | 56800 median | 56800 p95 |
|---|---:|---:|---:|---:|
| Bridge reactive | 108.876 | 188.950 | 69.898 | 156.194 |
| Bridge eager | 79.966 | 189.406 | 58.441 | 131.059 |
| Bridge scoped | 77.084 | 135.631 | 48.307 | 97.787 |
| Local reactive | 18.530 | 81.708 | 15.868 | 77.210 |
| Local eager | 26.737 | 90.812 | 29.910 | 98.907 |
| Local scoped | 22.486 | 41.118 | 19.105 | 29.141 |

**The change in execution location replicated.** Paired median differences in ms for local scoped minus bridge scoped were −47.890 [−65.456, −37.619] and −31.416 [−38.514, −25.137]. Reactive and eager benefited too. Against local eager, scoped was faster by 7.293 and 11.456 ms with both intervals excluding zero. Against local reactive the paired estimates were −2.168 [−8.057, 3.640] and −1.824 [−4.115, 1.026]. The medians of the two groups can rank differently from the median of pairwise differences. No policy passed the two-control promotion test. Eager made 23 and 27 writes on held drafts, compared with 9 and 11 for scoped. Work before late invalidation still costs something.

**Single-field limits.** On modified MiniWoB++ every policy and location earned 4/4 authorized rewards in each schedule with two holds and two stops. Local scoped vs bridge scoped paired differences for 56600 and 56800 were −13.085 [−28.132, −5.678] and −10.805 [−38.732, 1.133] ms. Local scoped lost to local eager on the second schedule by 4.108 [0.462, 26.590] ms. Four successful pairs per schedule cannot establish generality. No original release confirmations were bypassed. These synthetic outcomes never count as Jump Master product scores.

Across all four schedules the 1,128 rows have matching operation traces between locations for every policy and case. No overwritten edits, foreign writes, protected reads or operations after a delivered stop were observed. The 144 additional queue challenges are separate and include the 48 unsafe outcomes above. A prior test of delivered stops alone would have missed all of them.

## Reproduce

Python 3.12, [sprint dependencies](../../requirements.txt), Jump Master dependencies, system Chromium 156.0.8078.79 and clean [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457). Run from the repo root with MINIWOB pointing to the checkout. Run wall-clock work alone. Each pair of schedules was set before running that comparison. Only the latter two use a timer. Their driver selects the implementation before the episode starts. The policies have no access to seeds.

```sh
export PYTHONPATH="$PWD/src"
cd research/anticipation/sprint24/locality
python -B assess.py run1.jsonl.gz run2.jsonl.gz run3.jsonl.gz run4.jsonl.gz | diff -u results.json -
python -B stop_audit.py dispatch.jsonl.gz | diff -u stops.json -
out=$(mktemp -d)
for base in 56200 56400 56600 56800; do
    python -B bench.py "$MINIWOB" "$out/$base.jsonl" "$base"
done
python -B assess.py "$out/56200.jsonl" "$out/56400.jsonl" "$out/56600.jsonl" "$out/56800.jsonl"
python -B race.py "$out/race.jsonl"
python -B stop_audit.py "$out/race.jsonl"
```

Review the raw observations for [56200](run1.jsonl.gz), [56400](run2.jsonl.gz), [56600](run3.jsonl.gz) and [56800](run4.jsonl.gz). Different event scheduling and machine load can change outcomes. Keep any failures.
