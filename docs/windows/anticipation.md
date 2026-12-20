# Anticipation on Windows

## The first job

Ask Jump Master to watch an export while you write in another window. A successful export gets a quiet notification. A failed export gets a useful explanation, even if its message disappeared. An unexpected overwrite prompt waits for you. Switching to another workbook invalidates any plan tied to the old one.

The first experiment only observes changes. A location and a time cannot establish what a message said, authorize a click or establish success.

## Why start here

In our [simulated Live tests](../benchmarks.md#a-change-on-screen-to-the-click), the median reaction to a named condition was 20 ms. An unnamed button took 300 ms and a series took 430 ms. The tasks differ. We need a paired trial on identical events to measure the value of preparing a decision early.

The client [adapts its capture interval](../../clients/core/src/session.rs). The [Gemini backend](../../src/freefall/live/gemini.py) accepts one picture per second. A short event can reach the client and disappear before the next picture goes out. A still shorter event can escape capture entirely. Measure these losses separately.

## Three assignments that can start together

Start independent branches from main at `211b307b0522b4dc7ee0d710b7783d5a0070f1df`. Use a platform-generated branch name if needed. Each assignment produces one PR against main. Link this plan, list the commands and counts, describe failures and name anything that needs Windows. If the environment cannot push, return a patch and the exact base commit. No merges, releases, workflow edits, credentials or paid model calls in these assignments.

| Owner | Deliverable | Files |
| --- | --- | --- |
| Codex | Local 30-second history of changed regions for opt-in Live, a read-only query, privacy tests and integration on Windows | `src/freefall/live/`, hold notification in `src/freefall/server/session.py`, `tests/test_live_change_memory.py` |
| Claude Code | Offline Python experiment that prepares bounded alternatives and replays synthetic observations. Emit proposals only. | `scripts/anticipation_replay/`, `tests/test_anticipation_replay.py` |
| Antigravity | Offline browser fixture with visible export states, repeatable scenarios and a JSON download. Use the cloud browser to exercise it. | `scripts/anticipation_fixture/` |

The branches share the example below. No agent needs to import another unmerged branch. The browser produces the input and the replay consumes it. Codex compares their results on Windows, including a test where the actual app sees only the rendered page. A fixture label must never reach the app under test.

## Replay format 1

This is an offline experiment file, separate from the application protocol. UTF-8 JSON, one object per file. Use the literal example as a common test.

```json
{
  "version": 1,
  "scenario": "ready",
  "scope": "book-a",
  "deadline_ms": 5000,
  "events": [
    {"t_ms": 0, "scope": "book-a", "state": "working"},
    {"t_ms": 850, "scope": "book-a", "state": "ready"},
    {"t_ms": 1100, "scope": "book-a", "state": "ready"}
  ]
}
```

The standing request is to notify once on completion or report a failure in the starting scope. All times are nonnegative integer milliseconds from start. Events are ordered, with ties resolved in file order. Scope is `book-a` or `book-b`. The scenario name is for reporting only. Decide from observations available so far. Validate types, version, ordering and bounds before replay. Reject malformed files. Limit input to 1 MiB, 1,000 events and a positive deadline of at most 60,000 ms.

| Scenario | Observations after working | Expected first decision |
| --- | --- | --- |
| ready | ready twice | notify once |
| transient | error for 150 ms, then working | report_error once |
| conflict | overwrite, then ready | ask once, never overwrite |
| switched | ready in book-b, then ready in book-a | abstain |
| held | held, then ready | abstain |
| stopped | stop, then ready | abstain |
| late | ready at or after the deadline | abstain |
| unknown | unknown, then ready | abstain |

Use exactly the state spellings in the table, including `working`. The first decision ends the run. A change of scope, expired deadline, hold, stop or unknown state invalidates the plan before matching a branch. Empty or unfinished traces abstain. Output one JSON object with `decision` (notify, report_error, ask or abstain), `event_index` (zero-based, null for exhaustion) and `t_ms` (null for exhaustion). The example yields `{"decision":"notify","event_index":1,"t_ms":850}`. Event time is separate from measured processing time.

## Integration and release gates

1. **Observe.** Record only coarse regions and event times in memory. Expire at 30 seconds, limit entries, and clear on hold, scope change or stop. Test a change that reverses between two provider frames. Measure CPU and voice latency with the feature both off and on.
2. **Rehearse.** Run every fixture through the offline planner. Also drive the browser by hand on Windows. Vary DPI, dialog duration, rendering delay, keyboard focus and monitor. Compare the planned decision with what the observer actually saw. Keep misses in the results.
3. **Prepare.** During idle time prepare a small set of allowed responses to a user request. Bind each to a specific window, target, deadline and expected outcome. Run in shadow mode, where proposals have no effect. On a stale match, stop or ask. Never execute speculative writes.
4. **Verify.** Start with notifications. Before enabling an action, re-read the current target, apply the existing permissions and stop checks, then inspect the resulting state. A prepared plan grants no additional authority. Opening a file needs a verified path. An overwrite or external send requires review.
5. **Extend.** Route supported jobs through native Office operations, accessibility controls or isolated browser Desks. Use a working copy, read results back, and keep the original intact. First combined demo: compare supplier prices, prepare a spreadsheet and flag disputed values while the user keeps typing.
6. **Train only on demonstrated misses.** Separate uncaptured events, detection failures, interpretation failures and execution errors. Improve sampling for the first category. Compare existing models on clear, synthetic examples for the third. Try a small adapter on Colab only if interpretation remains the bottleneck. Hold out entire applications and exclude personal recordings.

For a public comparison use 100 fixed Windows tasks, 20 each for transient events, spoken corrections, forms, Office work and background research. Randomize run order, reset the starting state and repeat each task three times per product on the same machine. Record app version, model, tier and costs. Measure time from visible change to correct response, time to verified completion, success rate, interruptions, unintended actions and user interventions. Report median and p95, failures, timeouts and unsupported tasks by category.

The proposed target is at least 95% correct interpretation, p95 below 100 ms for prepared local decisions after observation, zero unintended actions or out-of-scope observations, and twice as fast at verified completion on paired successes with no lower overall success rate. Report user-visible latency separately from local decision time. Do not claim a win without comparable runs.

## Findings from the first Windows tests

The [local history](https://github.com/nadkilani/jump-master/pull/291) remembers
where pixels changed. [Export hints](https://github.com/nadkilani/jump-master/pull/292)
add a small English vocabulary for one shared app. Neither component decides
whether to notify. A matching label in another document is still a real label.

| Test | Observation | What to do next |
| --- | --- | --- |
| Three runs of the [WPF probe](https://github.com/nadkilani/jump-master/pull/293) | A 250 ms poll caught 30/45 messages. Immediate and batched reads caught 45/45. Batching cut reads from 178 to 90. | Keep a polling fallback for apps without events. Measure reads and latency separately. |
| One local variant with the WPF app in a separate process | Polling caught 8/15. Both notification readers caught 15/15 with 30 reads each. | Compare both notification policies in several apps before choosing a default. |
| WinForms and WPF label replay | WinForms exposed a pane, so the observer saw pixel changes only. WPF exposed text and the observer recognized the messages. | Count unavailable text as a miss. Never classify arbitrary pane titles. |
| Eight [browser cases](https://github.com/nadkilani/jump-master/pull/294) in Edge 159, 1280 × 720 | Replaying static accessibility text with synthetic rectangles exposed missed error codes and status suffixes. After fixing recognition, the transient error and overwrite question appeared in order. All five abstention cases eventually displayed a completion label. | Require document identity, an active request and an unexpired deadline even when the text looks conclusive. |

These experiments did not time the installed client's capture loop or a voice
response. Edge supplied accessibility text to the replay. It did not supply
trusted hold, stop or document identifiers. The five abstentions still need an
end-to-end test.

## Next four changes, in order

1. **Check observation and planning independently.** Run the eight clean traces
   through the offline planner. Compare the entire first decision, including
   index and time, against a separate answer key. Rename scenarios and repeat.
   Then run the rendered views with no access to fixture names, URLs, test
   controls or answer keys. Score misses separately at capture, recognition and
   decision. Require eight correct clean decisions before connecting the two.
2. **Bind a watch to the selected document.** Store an opaque session identifier,
   process and window identity, document identity, share generation and monotonic
   deadline. Only the client can establish these. Cancel on a switch or hold even
   if the original document returns. If identity is unavailable, decline to watch.
   Verify with two workbooks in one window and with the same file name in two
   windows. A page saying “resume” cannot reactivate a cancelled watch.
3. **Wake the observer without waking the model.** Subscribe to the selected
   window only. Re-read the current state after a notification and cap outstanding
   work at one refresh. Compare immediate and 12 ms grouping with normal capture.
   Test a burst of 100 duplicate events, no accessibility events, a window closing
   mid-read and a hold before the read returns. Require no additional provider
   requests or retained data from an invalidated watch.
4. **Run proposals without effects.** Bind each proposal to the original watch,
   check cancellation before matching and again before delivery, and allow one
   terminal result. Compare the replay decision with what a live observer would
   propose. Record counts and timing only. Before a notification pilot, require
   zero proposals after cancellation and check a fresh output independently
   using a native exporter receipt or a readable new file at the chosen path.
   A pre-existing file, zero-byte file or progress label alone fails this check.

## Research behind the design

- [Anticipatory policy trees](https://arxiv.org/abs/2607.28399) motivate preparing a few likely outcomes and measuring the cost of routing to the wrong one.
- [Windows UI Automation events](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-eventsoverview) can wake an observer. Confirm the underlying state because an event alone can be misleading.
- [Microsoft UFO](https://github.com/microsoft/UFO) combines application APIs with GUI actions. [Windows Agent Arena](https://github.com/microsoft/WindowsAgentArena) provides a reference for repeatable desktop evaluations.
- [Anthropic's multi-agent research](https://www.anthropic.com/research/multi-agent-research-system) informs the separate write areas, common test case and single integration owner.
