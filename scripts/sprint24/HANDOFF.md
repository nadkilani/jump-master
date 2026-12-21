# Windows handoff for the anticipation lab

Start with one disposable application window and an inert result log.
Keep the existing desktop behavior and permission checks intact. The
[development journal](JOURNAL.md) records synthetic trials on Linux.
The 111–179 ms Windows medians are historical reports from another
machine. We have no comparable Skydive run.

## Current decision

Keep the existing product checks. Use the captured observer and boosted
ranker as **lab controls**. The [confirmed read policy](README.md#learn-the-value-of-the-last-observation)
requested 18.5% fewer group reads in simulation, with no saving in one
of three fits. Test the [delivery experiment](README.md#verify-during-delivery)
on disposable downloads before attempting to reduce reads. Compare
old and fresh observations at the same delivery time with the same
list of independently verified completions. Never put a stop or a
failure alert behind that measurement.

For a [correction replay](README.md#repairing-an-interrupted-prediction),
replace a download with a same-name job while a warning is in flight.
Keep the original verifier identity through completion. Invalidate all
affected scores before accepting a reply. Bind warning and retry data
at collection as well as at delivery. A current ticket can carry another
job's status. Log any mismatch and stop the experiment. Reusing three
scores saved under 0.04 ms on Linux and consumed more total CPU. Measure
observation and verification delays first.

## First experiment

Repeat the [five-app baseline](../forecast/HANDOFF.md) with typing in
a separate synthetic window. Alternate matched jobs between the current
watcher and the same watcher with a read-only condition prepared before
the event. Use generated files and local pages. Keep speech and rendering
outside the original reaction clock. Record them separately if measured.

1. The [Live wait](../../src/freefall/live/agent.py#L2888) already wakes
   on changed elements and frames. Trace the time spent awaiting an
   event, acquiring fresh elements, matching the target, crossing a
   process boundary and independently verifying the application's
   response. Use monotonic times, log clock domains and avoid subtracting
   clocks across processes without checking their offset.
2. In parallel with the normal check, let a trusted worker next to the
   event source evaluate one previously registered predicate. Return
   only a candidate identity and observation generation. Revalidate
   identity, scope, freshness, cancellation and permissions at the
   existing gate. A renderer or model cannot approve anything. Compare
   the result with normal resolution on the *same* observation.
3. Test a warning followed immediately by a plausible success, two
   matching names, an old document with the right name, a changed
   last cell and a corrected target while a result is queued. Reject
   unexplained sequence gaps and collect fresh evidence. No inference
   can prove a missed update was harmless.
4. Report per-app median and p95 through verified response, all misses,
   correction and cancellation outcomes, focus loss, CPU and memory.
   A fast candidate match alone earns no completed job. Stop on any
   stale acceptance, hidden failure, lost stop or focus theft.

## Which experiments to carry over

- **Late results.** Keep a local [ticket](interrupt.py) with the submitted
  future. Recheck after the final await. Reproduce stop followed by empty
  speech with the [mock intake probe](live_probe.py). Test downstream
  gates independently. No stale product action was demonstrated.
- **Evidence binding.** Record whether warnings and retry counts are
  demonstrably from the watched job, whether the clock starts at job
  launch, and whether progress is a byte count or a display estimate.
  Use only anonymous synthetic measurements. Missing evidence and a
  negative reading have different meanings.
- **Delayed signals.** Log each source's monotonic capture and receipt
  times plus the decision time. Preserve missing timestamps and the
  oldest and newest ages in each batch. A recent frame cannot establish
  the age of a file event. Exercise delays with the [age probe](freshness.py).
  Record stop receipt, invalidation, last accepted input and actual
  release separately. Continued telemetry cannot prove control stopped.
- **Preparation.** First determine whether initializing the verifier or
  parsing committed bytes costs significant time. Test a shared warm
  verifier before prediction. The [worksheet experiment](preparse.py)
  assumes an immutable complete snapshot is available early. It is
  deliberately unsuitable for real or untrusted office files.
- **Ranking.** If four jobs compete for one expensive verifier setup,
  follow the [portable example](README.md#windows-shadow-handoff).
  Compare shortest ETA, boosted and direct on the same pending group.
  Keep checking every failure, including unselected jobs. Do not deploy
  an experimental ranker on the strength of synthetic recall alone.

## Native event traps to reproduce

Microsoft documents that a [UI Automation event can arrive after
unsubscribe](https://github.com/MicrosoftDocs/win32/blob/bc82a65f74ef2c4f2f44a3d7db5f7cfebfdc3583/desktop-src/WinAuto/uiauto-eventsforclients.md#L90-L92).
Revoke the old subscription's ticket before unregistering. Keep the
handler alive under the COM reference-count rules. Deliver an old
callback after registering a new watch on the same target. It must
never be attributed to the replacement. Serialize registration and
removal on the [same non-UI MTA thread](https://github.com/MicrosoftDocs/win32/blob/bc82a65f74ef2c4f2f44a3d7db5f7cfebfdc3583/desktop-src/WinAuto/uiauto-threading.md#L34-L40).

Also test a [text change event with unchanged text](https://github.com/MicrosoftDocs/win32/blob/bc82a65f74ef2c4f2f44a3d7db5f7cfebfdc3583/desktop-src/WinAuto/uiauto-eventsoverview.md#L42).
Use the event to trigger a fresh read. A locally incremented callback
counter cannot prove the provider emitted every meaningful transition.

## Related work to reuse

[The real-PC scorecard proposal](https://github.com/nadkilani/jump-master/pull/353)
tracks correctness, time from end of speech and cost. Keep those
separate from the application event clock. Do not run paid tasks as part
of this lab. [The interruption stress harness](https://github.com/nadkilani/jump-master/pull/359)
has useful scenarios. In the [reviewed revision](https://github.com/nadkilani/jump-master/blob/640cf5f8a1d0a8890c3de00e3ea9c9bd67e64a8d/scripts/sprint24/stress_interruption.py#L66-L74),
two early accepts could end a trial before the final correction fired.
Use the [corrected harness](https://github.com/nadkilani/jump-master/commit/0b07b472ee4f0ccb0b5410634567e5205a73e73b)
for the four stress cases. Require evidence that each intervention actually arrived before crediting
the corresponding test. Never penalize a correct response retroactively
for an instruction that had yet to arrive.

## Last queue before recording

Run the [two-process diagnostic](README.md#revocation-across-a-process-boundary)
on Windows before adding a desktop adapter. Preserve both negative controls.
In the disposable native shadow log, hold a prepared result while revoking
its watch. Repeat with a replacement that reuses the same filename and
label. Release the old callback both before and after the worker learns
about the revocation. A host check made before the last queue can go stale.
Keep the ticket with the originating operation. Have one owner serialize
revocation, ticket consumption and the inert append. Verify that an old
reply cannot consume the replacement and an independent failure still
arrives. Count each stale first record even if a later one is correct.

Trace separately the physical interruption, first host detection and log
commit. The Linux test starts at detection and ends at the append. It
cannot establish a bound on stop delivery or make an external input atomic.

## Measure whether the scheduler pays for itself

Use the [selection experiment](README.md#confidence-after-selection)
to export a synthetic model locally. Run the reader on Windows with
the recorded synthetic four-job groups before shadowing a real worker.
Load once outside the critical path. Compare the frozen boosted tree,
the randomized tree and the temporal blend. Time the whole ranking
call, including input checks and queue waits. Record CPU and elapsed
time separately. A missing clock origin or unrelated warning feed is
a separate cohort.

On a disposable watch measure how much verified work each correct
preparation actually saves. Subtract scheduling cost that blocks the
response and account separately for wasted background CPU. A model
can win more slots and still slow the workflow. In particular, the
Linux temporal blend took about 0.6 ms longer per group than boosted.
Do not delay a stop, failure check or ordinary verification for a
ranking. The confidence study only recalibrates simulated outcomes.
Neither probability nor rank proves a document is ready.

## Stalls and speculative parsing

First run the [ordered observer test](README.md#ordered-observation-during-driver-stalls).
Use a separate synthetic window to pause and correct a request while
the driver is blocked. Repeat with a stop. Log whether the ordered
source retained the pause, whether the host saw it, which generation
each result came from and the first irreversible boundary. A latest
snapshot can look correct while missing an earlier revocation. If
ordering is uncertain invalidate the plan, preserve failures and
wait for fresh trusted state. Never infer a missing transition was idle.

Run [the worksheet experiment](README.md#does-preparation-save-time-under-contention)
before considering read-ahead. In a disposable export fixture first
measure the fraction of jobs with a **complete immutable** provisional
artifact legally available at the decision point. Do not read an open
user document, follow file paths from model output or weaken a lock.
Group by size, staging time and replacement rate. Same name or size
is insufficient. Check final identity, permission, bytes and expected
content independently. Include stop during parsing and replacement
with a corrupt last cell. Time copying and acquiring the final bytes
separately from parsing. The Linux experiment starts with bytes in
memory. Extra CPU outstripped the latency saved, even when 75% of
the provisional artifacts were unchanged.

## Separate completion evidence from acknowledgement

Use a generated local operation with a known application outcome.
Timestamp command acknowledgement, the first independently verified
postcondition, arrival of the ordinary notice and the final inert report
on comparable clocks. Include a missing notice, an early acknowledgement
with a later failure and a stop during verification. Report incomplete
evidence explicitly. Do not repeat a completed operation just because
task reporting timed out.

First test whether the observer can subscribe before requesting work
and retain ordered changes during a driver stall. Count installation
time and CPU from before subscription. Replay the same visible label
on a different operation. Require fresh source identity and a witnessed
start even if the screen looks identical. Never infer continuity from
label, path, elapsed time or a forecast.

The [timing study](README.md#forecast-the-observation-time) estimates
the value of a single extra check. Replay actual notice delays on
disposable fixtures before prototyping it. Compare that estimate with
a fixed 300 ms read, measured inference cost, the read itself and the
cost of queueing other checks. With a simulated 50 ms delay, joint
selection added less than 0.1 ms/group on average over boosted with
a fixed time. Do not alter the independent notification, cancellation
or failure paths to make speculative work useful.

## Amendments during target resolution

Run the [fake-session barrier probe](README.md#interruption-while-a-target-is-resolving)
against the intended integration commit. Hold the result of a
described-target lookup, amend an unfinished transcript midway, then
let the lookup return. Repeat with an explicit cancellation of that
call, an unrelated cancellation and a server interruption.

Record a request revision separately from the utterance count. A
new transcript fragment can change intent without starting another
utterance. Keep a local revocation marker even if task cancellation
was requested. Recheck the original marker at the last trusted
boundary after waits. Test the cost of holding an innocuous trailing
word and require a trusted resolution before resuming. A provider's
voice interruption alone has ambiguous scope.

The [second probe](README.md#correction-between-approval-checks-and-acknowledgement)
pauses during the Working label or after an in-memory transport
receives the dry-run request. Even on #347 a transcript correction
during Working reached the recorder. Recheck after the final wait
both before submitting to the client and before attributing success.
Test with an inert Windows receiver, including acknowledgement loss,
duplicate replacement calls and a fresh utterance. Keep a receipt
even if the task is cancelled. Require independent state verification
before considering any retry.

## Choose a download predictor separately

On verified loopback downloads a small [ETA table](README.md#learn-which-meter-estimates-to-trust)
beat both plain extrapolation and the general model on several links.
It performed poorly on the general workflow benchmark. Only compare
this specialist on trusted byte counters, with an independent job
identifier, verified length and a known transfer origin. Start in
shadow mode. Log stale meters, missing files, zero-length intervals,
restarts and changes of source. Compare equal numbers of samples on
shared links and test early failures. Preserve all normal notices.
Never use a predicted time to identify, open or accept a file.

On [paired Linux waves](README.md#replace-the-last-periodic-observation)
the full byte table with a refreshed final reading found 540/647
opportunities, up from 468. Four groups took more than 10 ms to
refresh and one took 44 ms. Keep file queries off the cancellation
and input paths. Test a separate reader with a deadline, discarding
late results by generation. Log missing readings as unknown. Of seven
missing final observations, three were followed by verified failures.
This replay used one common decision time, so the saved latency is
still unknown.

## Check whether anticipation pays for itself

For a generated export with every expected value known, time three
paths on the same files. Compare full parsing, a reference computed on
demand, and the same reference prepared on a predicted job. Include the
cost of ranking, misses, reference creation, memory and work left
running when a stop arrives. Require all committed failures in every
path. Measure time from commit through verified response and the
failure tail separately. Preserve ordinary verification for unknown
content, encoding changes and partial evidence. The [lab reference](manifest.py)
only handles a generated integer sheet. Never substitute this parser
for Office validation. Check actual queue contention before reserving
a worker. The synthetic gain over on-demand was small and inconsistent.

For corrections record nominal cue end, authoritative receipt,
revocation, last prior-task input, worker completion and first correct
response on separate timestamps. Inject receipt delay and stop during
a nonpreemptible check. Use an inert recorder. Check that revoked work
cannot report success even if its computation finishes. A successful
switch can still have late old-task inputs.

## Future paired comparison

Use identical disposable tasks, independently judged postconditions
and counterbalanced order. Record speech end, first valid response,
first observed success, settled success, failures and every retry.
Report intended waits separately from reactions to external events.
Keep successful-only durations beside attempts and completion rate.
When using [the proposed PC driver](https://github.com/nadkilani/jump-master/blob/bc205d23fd211e1730fdae9829276b82dc1e0608/benchmarks/realpc/run.py#L517-L528),
its 100 ms polling interval cannot resolve the sub-100 ms target.
Add a separate monotonic application event trace for that question.
Use matching clocks for both agents. Show the number of runs with
known costs, and leave total spend per success unknown if costs are
missing. The current lab requires no real accounts or model calls.

## Distinguish hesitation from a wrong replacement

Pair an explicit correction with a short acknowledgement such as
“okay” at the same wait. Use inert targets and log the last verified
step before speech. Score missed continuations, unexpected switches,
duplicate replacement receipts and resumption of the previous job
separately. A stalled job might already have stopped before speech.
Keep explicit cancellation independent of recognition and ranking.
See the [third-party interruption audit](README.md#independent-interruption-evidence).

For mixed workloads, [keep the source fixed](README.md#compare-a-download-specialist-against-visual-watches)
as a control. Record opportunities, picks, useful failures and longest
wait separately for each sensor. The highest aggregate hit count on
Linux captured just 3/78 eligible visual failures. Never replace
failure reporting with the slot scheduler. The 14-tree pilot is worth
timing offline alongside boosted. Its raw forecasts had about twice
the calibration error in the short replication. Do not use
the score as a probability threshold.

## When a feed is shared or a reply disappears

Start a watcher late, while another job on the same desktop raises
a warning. Record whether the event identifies a job, process or
whole window. Use the [status experiment](README.md#status-from-another-job)
only to rank read-only preparation. The faster model missed some
late-start failures. Keep ordinary warning handling, cancellation
and independent verification active for every job.

Run the [lost acknowledgement check](README.md#lost-acknowledgement-after-a-receipt)
against a disposable receiver. Withhold its reply after a dry-run
receipt, cancel, then deliver the reply. Separately test a committed
synthetic change and a rejected change with the same missing reply.
Require exactly one receipt, no automatic retry and a check of the
actual application state. A command already received can outlive
a cancelled request. A late success cannot revive an older instruction.

## Separate a late clock from a short history

Replay the same disposable watch three ways. Start normally, then
reset its clock while preserving readings, then attach after work
starts and retain only readings actually delivered. Record how many
job-specific observations remain, whether another job shares its
warning feed, and who owns each completion or failure.

Compare boosted and the [failure-weighted ranker](README.md#late-subscriptions-and-failure-coverage)
in shadow mode only. Report useful ready and failed picks separately
for each app. In 60,000 synthetic groups it gained 289 failure picks
and lost 28 ready picks. Unrelated warnings during a short watch cost
13 Calendar failures in a separate stress test. Keep independent
failure alerts active throughout. Never use an unchanged screenshot
as evidence that a previous request failed or as authority to retry.

Time the final observation at the source, when the ranker receives
it, and when an independent verifier finishes. Do this with and
without the read, using matched jobs and the same deadline. Use a
separate completion observer so a blocking read cannot delay the
timestamp itself. The [Linux replay](README.md#charge-the-final-read-against-preparation-time)
gained 72 useful picks with local costs but lost 36 with 50 ms
of simulated delivery delay. This is a sensitivity test. Measure
the Windows crossover before deciding where to run the ranker.
