# What the closed pull requests found

On 22 December 2026 the open pull requests were combined into one branch or closed. This page keeps what the closed
ones learned and says where their code is. Each head commit stays on GitHub at `refs/pull/<number>/head`.

## Finished research, not merged

Its code is probes and benchmarks that the app does not use. **Every number is from made-up fixtures on Linux or in a
headless browser. None shows that the Windows app got faster.**

| Pull request | Finding | Limit |
| --- | --- | --- |
| #340 `442220db` | A checking process that stays running answered in 2.2 ms (median). Started cold it took 219 ms, with 100 ms of warning 107 ms | Blank PDFs. Nothing shows Jump Master pays this cost today |
| #341 `a4f10614` | With one job to prepare, a small network guessed right 26.4% of the time, boosted trees 27.4%, a plain table 22.7%. On new downloads a simple time-left rule (43 of 44) beat the network (42 of 44) | Generated training data. It missed all 2,991 revised files |
| #342 `8660af55` | Listening for changes instead of checking on a timer cut slow reactions (p95) from 55.5 to 0.4 ms and the median job from 505 to 366 ms. A 50 ms delay in delivery turned the gain of preparing early into a loss | Development examples only; the blind test never ran |
| #348 `8e1449ed` | Undoing a form fill was safe in 42 of 42 trials when it tracked who wrote each field, and in 14 of 42 when it did not | Six kinds of form |
| #349 `058223df` | Clicking a clear part of a partly covered control hit 80 of 80; clicking the centre hit none | Does not say how often real apps overlap. The idea is in the app through #365 |
| #350 `b47f50e0` | The streaming filter gave the same answers as the offline one on 24,000 jobs | Shows they agree, not that it helps |
| #358 `99aff340` | Preparing the whole control table early gave no clear gain (−1.45 ms, 95% interval −3.75 to +1.3) for 2.2 times the reads | Order of the runs was partly fixed |
| #359 `0b07b472` | Under interruptions: timer 38 of 40, events 39 to 40, grouped events 40 of 40, nothing unsafe proposed | An earlier claim of 40 of 40 for all was withdrawn |
| #360 `e67a3c37` | Sending only changed controls cut the median from 42.7 to 8.2 ms with 240 controls | No Windows client sends changes this way, which is why #361 and #366 were not merged either |
| #362 `94002edf` | Reading text from only the changed region got 35 of 48, the full screen 17 of 48, in about half the time | Ignore its "47 of 48 at 0.2 ms": that arm read the answer from the fixture and the time was a constant in the code |
| #363 `c3174adf` | The control matcher passed 16 of 20 small web tasks and failed 4 completely | No voice or model. The missing dropdown and list names came in with #367 |
| #364 `78004bf5` | On unfamiliar timing, simple trend rules (57.2%, 53.1%) beat the learned forests (41 to 48%) | Some "unseen" shapes were in training |

**Together:** listen for changes, share one running checker, and use simple rules before learned predictions. Measure on
a real PC before building any of it.

## Set aside, could come back

| Pull requests | What it is | What it needs first |
| --- | --- | --- |
| #299, #305, #309, #310 (they contain #301, #303, #304, #306, #307) | Compare supplier quotes | A screen inside Desks that picks the files and matches the columns. Without it nobody using the app can reach the 12,400 lines |
| #337 | Wait for something to change, then act | Split into three. Today it breaks ordinary waits: names must match exactly, and a late transcript cancels the wait |
| #336 | Remembers status messages in the local-only mode | A test with real Windows notifications, and a choice between it and #291 |
| #292, #314 | Name what changed after an export | Built on an older #291, for a fixed list of English phrases |
| #326 (contains #319 and #322) | Benchmark of the file comparison | Nothing; run it from its commit. The worker now in the app got 100 of 100 |
| #321 | Steps to try the file comparison by hand | A Windows PC |
| #313 (contains #293 and #311) | Windows probes for screen changes | A question it should answer |

## Replaced

- #298, #300 and #302 were browser prototypes, replaced by the Windows versions above.
- #290 was the plan for the change-watching work, which is finished. #294, #295, #312 and #315 were its fixtures and
  offline replays. #316's worker is in the app without them.
- #351 is part of #365, and #317 is part of #318.
- #354's workflow came in rewritten. As it was, a stranger's pull request could have used the Gemini key.
- #355's direction for agents is in [AGENTS.md](../AGENTS.md), without the claim that the scorecard already runs.

## Known faults that are still open

- In the middle of an action, a correction that arrives only as text (found with a stand-in model in #342) now stops
  the action, but only when it is plainly a later request. It matters only where the service never reports speech, as
  Gemini Live may not. The action still goes on when the correction comes within 1.5 s of the request's last words with
  no end of turn between them, when the agent's voice had just played, or when the request's own words had not arrived
  before its action. A transcript of the same request looks the same then. It also goes on when the correction is spoken
  in two parts and the first is written down as the second begins. The other way round, an action can stop although
  nothing changed: the request's last words come late, after a cough or other sound. The agent is told it was
  interrupted. Not checked with a real service.
- An action that ends because a later line's target was not found leaves the lines that did run out of the Undo count.
