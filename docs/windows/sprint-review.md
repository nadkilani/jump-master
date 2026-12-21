# Independent review of the Jump Master queue

## Release-mode follow-up at 03:22 UTC

Both Windows jobs on [#337](https://github.com/nadkilani/jump-master/pull/337)
passed at `cac0f18`. The extra Linux Rust release test finished after the
earlier review. At that commit, run
`cargo test --locked --release --manifest-path clients/Cargo.toml -p freefall-gate --test backtracking`
with Rust 1.98.1. The limit check passed. The timing and growth check
failed after 434 seconds, with 20 reported cap violations. The largest
reported time at the cap was 80.47 ms against a 15 ms limit. This machine
was shared with other tests and training for part of the run. The gate
directory has no diff from main `13159a7`, so the result does not attribute
a regression to the new observer. Confirm on idle hardware against main
before making a performance claim. Keep both assertions and thresholds.

Both Windows jobs also passed on [#344](https://github.com/nadkilani/jump-master/pull/344)
and [#345](https://github.com/nadkilani/jump-master/pull/345). The open issue
criteria still need real session-lock and bundled-runtime validation.

## Follow-up at 03:09 UTC

GitHub showed no unresolved inline review threads across 42 open PRs at
03:07 UTC. The remaining agent review on [#294](https://github.com/nadkilani/jump-master/pull/294)
identified a disabled Export button after a mid-run settings change. The
new Chromium regression failed on `ea42f65` and passed on `319eb82`.
Both [earlier Windows jobs](https://github.com/nadkilani/jump-master/actions/runs/50716675717)
finished before that follow-up was pushed. Check the new run separately.

- Both [#291 Windows jobs](https://github.com/nadkilani/jump-master/actions/runs/50716939421)
  passed at `cf9309d`. A [#295 run](https://github.com/nadkilani/jump-master/actions/runs/50716608324)
  passed both jobs at `7e3dc09`. The duplicate branch checks also passed.
- All Windows checks passed for [#306](https://github.com/nadkilani/jump-master/actions/runs/50716640484),
  [#310](https://github.com/nadkilani/jump-master/actions/runs/50716635453) and
  [#312](https://github.com/nadkilani/jump-master/actions/runs/50716640464).
- The [#344 Windows build, package and verify job](https://github.com/nadkilani/jump-master/actions/runs/50717451136/job/156501752790)
  passed at `6758067`. This does not establish physical session-lock delivery.
- [#337](https://github.com/nadkilani/jump-master/pull/337) passed 537 Linux Rust tests. One extra timing case is release-only.
  The isolated Linux PC suites for #337, #343, #320 and #325 each had 851
  passes, 26 skips and the same managed-browser policy failure described below.
  The #344 full run started before the last reader regression was added.
  Its separate 57-case focused run covered that final code.

## Changes at 02:59 UTC on 21 December 2026

Main is still `13159a7`. GitHub lists 42 open PRs and five open issues.
The earlier review below describes the old heads. This section supersedes its
recommendations where work has since landed on a development branch.

### Closed or integrated

- Closed [#324](https://github.com/nadkilani/jump-master/pull/324) and [#329](https://github.com/nadkilani/jump-master/pull/329) as superseded after confirming that both heads are ancestors of [#334](https://github.com/nadkilani/jump-master/pull/334). First moved [#336](https://github.com/nadkilani/jump-master/pull/336) onto [#334](https://github.com/nadkilani/jump-master/pull/334) and verified its two-file diff. All branches retained.
- Integrated [#308](https://github.com/nadkilani/jump-master/pull/308) into [#306](https://github.com/nadkilani/jump-master/pull/306) at `58e4d3c`. The workbook ZIP creator field is deterministic. Carried the same correction through [#310](https://github.com/nadkilani/jump-master/pull/310) at `56e4479`. The original Windows byte mismatch reproduced with a simulated Windows ZIP platform. The corrected combined cases passed 255 and 302 tests with [#299](https://github.com/nadkilani/jump-master/pull/299).
- Integrated [#320](https://github.com/nadkilani/jump-master/pull/320) into [#318](https://github.com/nadkilani/jump-master/pull/318) at `73a2f5f`. A compiled C# reader check failed before the fix and passed with all three trailing whitespace patterns. [#316](https://github.com/nadkilani/jump-master/pull/316) already quotes some examples. The new reader preserves raw replies too.
- Integrated [#325](https://github.com/nadkilani/jump-master/pull/325) into [#321](https://github.com/nadkilani/jump-master/pull/321) at `f62f3ad`. PowerShell 7.4.19 reproduced binding failures on the first success and first failure in the old harness. The fixed self-test passed 3/3. Four synthetic worker replies matched expectations. Run the staged harness with [#316](https://github.com/nadkilani/jump-master/pull/316) and Windows PowerShell 5.1 before promoting this stack.

These three integrations advanced draft parents to the exact child commits. GitHub shows the child PRs merged. No changes landed on main. No branch protection, workflow or test threshold was changed.

### Published fixes still under review

| PR | New head | Evidence and outstanding check |
|---|---|---|
| [#291](https://github.com/nadkilani/jump-master/pull/291) | `cf9309d` | A skipped frame triggers a fresh comparison. The original regression failed before the fix. All 628 scoped Python cases passed across runs. Check gap recovery and cross-display clearing on Windows. |
| [#294](https://github.com/nadkilani/jump-master/pull/294) | `ea42f65` | Addressed eight fixture findings. Chromium regression and validator checks passed. Check measured exports against [#295](https://github.com/nadkilani/jump-master/pull/295). |
| [#295](https://github.com/nadkilani/jump-master/pull/295) | `7e3dc09` | Reject duplicate cases and fix sampling offsets. 92 tests and eight scheduled canonical traces passed. The separate browser schedule keeps its own answer key. |
| [#312](https://github.com/nadkilani/jump-master/pull/312) | `368d714` | Copied the LF rule from [#315](https://github.com/nadkilani/jump-master/pull/315). Simulated Windows checkout and 159 tests passed. Both [#315](https://github.com/nadkilani/jump-master/pull/315) and [#316](https://github.com/nadkilani/jump-master/pull/316) still contain distinct work. |
| [#313](https://github.com/nadkilani/jump-master/pull/313) | `7f4bfcf` | Reject five baseline-only false passes, require same-observation evidence and count stray false positives. 16 intact simulations passed. Linux passed 26 tests plus a separate Roslyn check. Run both real Windows toolkits before adopting this into [#311](https://github.com/nadkilani/jump-master/pull/311). |
| [#334](https://github.com/nadkilani/jump-master/pull/334) | `c70bdd2` | Reject stale picker and approval results when scope changes, block tasks during private review and fix interface wording. Exercise session changes during native dialogs. |
| [#336](https://github.com/nadkilani/jump-master/pull/336) | `6747460` | Bound setup by the original watch clock, ignore raw event payloads and clean up partial subscriptions. Both branches together compiled and passed 13 focused checks. Exercise slow UI Automation providers and Stop on Windows. |
| [#337](https://github.com/nadkilani/jump-master/pull/337) | `cac0f18` | Reconciled main's password-mask hold with the Live early capture. GitHub reports the conflict resolved. Linux passed 517 Live tests, focused Rust regressions and Windows-target Clippy. Native capture, timing and focus remain unverified. |

### Issues and verification

- [#27](https://github.com/nadkilani/jump-master/issues/27) has [draft [#344](https://github.com/nadkilani/jump-master/pull/344)](https://github.com/nadkilani/jump-master/pull/344). Simulate session lock against the packaged gateway and prevent the reader from scheduling late callbacks. Linux passed 57 focused tests with thread warnings treated as errors. Actual session lock and safety review of observe and act remain open.
- [#43](https://github.com/nadkilani/jump-master/issues/43) has [draft [#345](https://github.com/nadkilani/jump-master/pull/345)](https://github.com/nadkilani/jump-master/pull/345). All nine existing parity tests pass on Linux Python 3.13.17 and 3.14.11. Four speech preprocessing graphs passed. Review the stricter malformed-role rejection, then test the Windows interpreter, DLLs and offline recognition. No pin changed.
- [#35](https://github.com/nadkilani/jump-master/issues/35) still needs the owner's signing setup and verified clean-machine install lifecycle. [#36](https://github.com/nadkilani/jump-master/issues/36) needs interactive and SSH Windows capture and Notepad binding. [#65](https://github.com/nadkilani/jump-master/issues/65) requires hands-on Windows 11 and upgrade checks.
- [Draft [#343](https://github.com/nadkilani/jump-master/pull/343)](https://github.com/nadkilani/jump-master/pull/343) clears the 25 existing Ruff diagnostics. The next gate, formatting, still reports 158 files, identical to the original main archive. Full Linux PC checks encountered a managed Chromium policy that blocks the DeskLink test's local data URL. Keep the test intact. Two missing-CLI tests require a PATH without the installed host CLI.
- At the next review, check fresh Windows runs by head SHA, including [#306](https://github.com/nadkilani/jump-master/pull/306), [#310](https://github.com/nadkilani/jump-master/pull/310) and [#312](https://github.com/nadkilani/jump-master/pull/312). Earlier green runs do not certify the new heads. Keep issue closure tied to acceptance evidence on main.

## Initial review

Snapshot 21 December 2026, 02:36 UTC. Main `13159a7`, 44 open PRs, 40 drafts and five open issues. All PR head hashes matched the fetched GitHub refs. I checked changed paths against each PR's declared base, commit ancestry, trial merges against main, selected pairwise merges, relevant source hunks, checks and failure annotations. This review prioritizes the queue. It grants no approvals. Windows CI alone does not establish the documented `make ci` gate. The latest [#342](https://github.com/nadkilani/jump-master/pull/342) run was in progress at inventory time.

## Merge decision

Hold all four ready PRs for now. Only [#290](https://github.com/nadkilani/jump-master/pull/290) passed substantive review.
I tested its prospective merge into main locally. It adds one document,
applies cleanly, and passes `git diff --check`. Both GitHub Windows checks
passed. The separate [merge gate](../../CONTRIBUTING.md#the-merge-gate-make-ci)
still fails on the same 25 existing Ruff findings as main. No checks were waived.

A second reviewer reproduced these issues despite green Windows checks.

| PR and head | Before integration |
|---|---|
| [#291](https://github.com/nadkilani/jump-master/pull/291) `82cb423` | A change persisted while metadata was delayed 150 ms. The next unchanged frame returned no changes. Recompare after a gap and test A → B pending → B unchanged. |
| [#294](https://github.com/nadkilani/jump-master/pull/294) `cce0d4b` | All eight measured exports could validate before any events were recorded. Require actual observations, settle interrupted playback and handle malformed scope types. |
| [#295](https://github.com/nadkilani/jump-master/pull/295) `721125a` | The evaluator accepted a duplicate ready case with a wrong result and still scored 8/8. Enforce one-to-one case identity and verify sampling phases at 15 ms. |

The [#294](https://github.com/nadkilani/jump-master/pull/294) and [#295](https://github.com/nadkilani/jump-master/pull/295) planned scenarios agree on all eight actions and indices,
but only one exact timestamp. Keep independent expected times per fixture
and retain strict canonical tests. Do not count planned events as observations.

## Consolidate first

- **[#324](https://github.com/nadkilani/jump-master/pull/324) and [#329](https://github.com/nadkilani/jump-master/pull/329) are the only clear closure candidates.** Both heads are exact ancestors of [#334](https://github.com/nadkilani/jump-master/pull/334). Its author explicitly says the commits need no separate application. Both older packaging checks failed. [#334](https://github.com/nadkilani/jump-master/pull/334) passed both Windows checks. Keep [#334](https://github.com/nadkilani/jump-master/pull/334) as the review unit. Verify the heads still match before closing either duplicate.
- **Preserve [#336](https://github.com/nadkilani/jump-master/pull/336) first.** It targets [#329](https://github.com/nadkilani/jump-master/pull/329) but its two unique files only add local status watching. A trial merge onto [#334](https://github.com/nadkilani/jump-master/pull/334) was clean. Move its base to [#334](https://github.com/nadkilani/jump-master/pull/334) to preserve the small diff, or isolate just the status commits on current main. Changing the base straight to main without separating ancestry would also include the update work. Check identity revocation, private fields and expired sessions before integration.
- **[#334](https://github.com/nadkilani/jump-master/pull/334) needs a dedicated review.** It touches 28 files across Excel, Desks, the worker and Live. Verify confirmation, corrections, provenance and draft-only behavior. It conflicts with each of [#291](https://github.com/nadkilani/jump-master/pull/291), [#292](https://github.com/nadkilani/jump-master/pull/292) and [#314](https://github.com/nadkilani/jump-master/pull/314) in Live tool registration and logging. Preserve both host-tool argument redaction and the recent-history result redaction.

## Anticipation and reusable work

- **Prioritize [#290](https://github.com/nadkilani/jump-master/pull/290) then [#295](https://github.com/nadkilani/jump-master/pull/295).** The documentation pins the format and scope policy. The offline one-shot replay only proposes notify, error or ask and aborts at expiry or interruption. Repair the evaluator first, then rerun all eight answer-key cases. Bring **[#294](https://github.com/nadkilani/jump-master/pull/294)** alongside as a separate browser fixture after fixing the measured exports, inspecting its large screenshots and checking the observer cannot read the answer key. These three have green Windows checks and are open for review.
- **[#293](https://github.com/nadkilani/jump-master/pull/293) → [#311](https://github.com/nadkilani/jump-master/pull/311) → [#313](https://github.com/nadkilani/jump-master/pull/313)** is the Windows observer stack. Carry the observer-ready clock fix in [#313](https://github.com/nadkilani/jump-master/pull/313) into any serious measurement. The original smoke script could exit successfully with missed signals. Repeat on real Windows. These are drafts.
- **[#337](https://github.com/nadkilani/jump-master/pull/337)** has the only direct textual conflict with this main snapshot, in `clients/core/src/session.rs`. Preserve the main `MASK_HOLD` constant while reconciling the borrowed-frame rate cap comments. Retest password-mask failure, capture limits, stale matches, cancellation, overlapping success/failure labels and foreground focus before adopting the wakeup path. Prior green checks predate that conflict.
- **[#291](https://github.com/nadkilani/jump-master/pull/291) → [#292](https://github.com/nadkilani/jump-master/pull/292) → [#314](https://github.com/nadkilani/jump-master/pull/314)** should be reviewed in order as opt-in history. [#291](https://github.com/nadkilani/jump-master/pull/291) alone is open for review, the rest drafts. Keep historical labels separate from action authority. Test clearing on hold, switch and stop. Resolve the [#334](https://github.com/nadkilani/jump-master/pull/334) conflict described above. **[#296](https://github.com/nadkilani/jump-master/pull/296)** is a separate local file watcher, defer it until stale output and focus behavior have native evidence. It combines textually with [#336](https://github.com/nadkilani/jump-master/pull/336).
- **[#340](https://github.com/nadkilani/jump-master/pull/340)** is a standalone PDF startup probe. **[#341](https://github.com/nadkilani/jump-master/pull/341) → [#342](https://github.com/nadkilani/jump-master/pull/342)** are the synthetic prediction and paired benchmark stack. Keep all three as research, check the documented experiments separately from Windows packaging, and keep [#342](https://github.com/nadkilani/jump-master/pull/342) open during the sprint. Do not claim a product comparison from these fixtures.
- **[#297](https://github.com/nadkilani/jump-master/pull/297)** removes duplicate Windows branch-push runs for Claude branches and retains PR, main and manual triggers. Review separately after the sprint if pre-PR coverage can be given up. No workflow changes during these experiments.

## Other stacks

- **[#312](https://github.com/nadkilani/jump-master/pull/312)** fails Windows byte equality because `ready.json` gained CRLF (job 156213795106). Both **[#315](https://github.com/nadkilani/jump-master/pull/315)** and **[#316](https://github.com/nadkilani/jump-master/pull/316)** independently pin the trace directory to LF. Bring that fix into [#312](https://github.com/nadkilani/jump-master/pull/312) before landing it on [#295](https://github.com/nadkilani/jump-master/pull/295). Prefer [#316](https://github.com/nadkilani/jump-master/pull/316) for the packaged worker, keep [#315](https://github.com/nadkilani/jump-master/pull/315)'s distinct replay/local mode optional. A pairwise trial merge was clean. Validate imports and path checks on the combined tree.
- **[#317](https://github.com/nadkilani/jump-master/pull/317) → [#318](https://github.com/nadkilani/jump-master/pull/318)** require [#316](https://github.com/nadkilani/jump-master/pull/316) for the packaged comparison worker despite [#317](https://github.com/nadkilani/jump-master/pull/317) targeting main. Carry **[#320](https://github.com/nadkilani/jump-master/pull/320)** to preserve significant trailing spaces. **[#321](https://github.com/nadkilani/jump-master/pull/321) → [#325](https://github.com/nadkilani/jump-master/pull/325)** are the acceptance harness and its PowerShell binding fix. Verify the packaged pair and stale inputs. **[#323](https://github.com/nadkilani/jump-master/pull/323)** adds optional Explorer intake, defer until those tests pass.
- **[#319](https://github.com/nadkilani/jump-master/pull/319) → [#322](https://github.com/nadkilani/jump-master/pull/322) → [#326](https://github.com/nadkilani/jump-master/pull/326)** build the benchmark on [#316](https://github.com/nadkilani/jump-master/pull/316). Include the updated output oracle in [#322](https://github.com/nadkilani/jump-master/pull/322) and check actual displayed results with [#326](https://github.com/nadkilani/jump-master/pull/326). Avoid treating a worker response alone as UI success.
- **[#299](https://github.com/nadkilani/jump-master/pull/299)** is the supplier comparison engine. **[#302](https://github.com/nadkilani/jump-master/pull/302) and [#304](https://github.com/nadkilani/jump-master/pull/304)** cover mapping UI and conversion. Defer quote integration until after the anticipation sprint. **[#306](https://github.com/nadkilani/jump-master/pull/306) and [#310](https://github.com/nadkilani/jump-master/pull/310)** fail generated workbook equality on Windows (jobs 156190375626 and 156200414683). **[#308](https://github.com/nadkilani/jump-master/pull/308)** pins the ZIP creator platform and both reported tests use its helper. Apply it to [#306](https://github.com/nadkilani/jump-master/pull/306), update [#310](https://github.com/nadkilani/jump-master/pull/310) and recheck both sheets. A trial merge of [#308](https://github.com/nadkilani/jump-master/pull/308) and [#310](https://github.com/nadkilani/jump-master/pull/310) was clean.
- **[#303](https://github.com/nadkilani/jump-master/pull/303) → [#307](https://github.com/nadkilani/jump-master/pull/307) → [#309](https://github.com/nadkilani/jump-master/pull/309)** are the native quote review, revision and export path. **[#301](https://github.com/nadkilani/jump-master/pull/301) → [#305](https://github.com/nadkilani/jump-master/pull/305)** provide the exporter with exact-file binding. Require [#307](https://github.com/nadkilani/jump-master/pull/307)'s decision hash and [#305](https://github.com/nadkilani/jump-master/pull/305)'s verification together before exposing [#309](https://github.com/nadkilani/jump-master/pull/309). The standalone HTML **[#298](https://github.com/nadkilani/jump-master/pull/298) → [#300](https://github.com/nadkilani/jump-master/pull/300)** demonstrates a different review path. Defer or archive after confirming the native path covers renewal comparison. The HTML tip does not emit the same `report_sha256` field. It is not a verified duplicate yet.

## Issues

Keep all five open.

| Issue | Next evidence |
|---|---|
| [#65](https://github.com/nadkilani/jump-master/issues/65) | Hands-on Windows 11 acceptance on the current release. Record exact build and outcomes, including spoken corrections. |
| [#36](https://github.com/nadkilani/jump-master/issues/36) | PLAN.md still leaves upstream #1266 capture launch across signed-in and SSH sessions, and #1240 Notepad binding, for native Windows. |
| [#43](https://github.com/nadkilani/jump-master/issues/43) | PLAN.md confirms release status, but pc/engine.ps1 still pins Python 3.13.17. Resolve Windows ONNX Runtime wheels and parity tests before migration. |
| [#35](https://github.com/nadkilani/jump-master/issues/35) | The owner still needs a signing identity, verified update activation and clean-machine install/upgrade/uninstall evidence. Do not access keys or release here. |
| [#27](https://github.com/nadkilani/jump-master/issues/27) | The desktop bridge and pc/tests/test_mcp.py still exclude observe/act. Distinguish the generic Python MCP implementation. Resolve the product scope explicitly and verify lock revocation. |
