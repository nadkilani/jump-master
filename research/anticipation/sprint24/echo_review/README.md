# What Echo can teach Jump Master

21 Dec 2026. Static review of [Echo at 7efeb0e](https://github.com/deegolol/echo/tree/7efeb0e7453027d64bb20a5d14aee60b1ace3050) and an independent browser experiment. No Echo executable or model ran. Both projects extend Freefall. Our best bet is to **overlap local visual lookup with accessibility retries on the first miss**. Keep successful direct hits cheap. Require fresh evidence and independent authorization before acting.

## Evidence and limits

| Workload | Echo reports | Jump Master evidence |
|---|---|---|
| Desktop | 16/16 core in 100.1 s, 1.69 planner calls/task, 96.2% of clicks via UI Automation. 9/10 broader Windows tasks including five adapted Windows Agent Arena cases. | No same suite. 0.5.17 scored 46/50 longer simulated tasks including 7/10 interrupted forms. |
| Voice | 8/9, 1,172 ms median speech end to first action | 294/300 short simulated requests, 680 ms median with the real Live service. Different tasks, builds and hardware. |
| Visual target selection | Q4 single 51/72 at 220 ms, zoom 58/72 at 825 ms. Q8 single 56/72 at 345 ms, zoom 60/72 at 1,142 ms. | No same targets. Our [browser study](../occlusion/) measures DOM-assisted recovery on intentionally obstructed buttons. |
| MiniWoB++ typed | No matching result located | [Six-task pilot](../typed_bridge/) with 0.5.19 Brain and Gemma 4 scored 4/6. Skydive and Freefall both scored 6/6 on those IDs in the archive. |

Sources include [Echo's summary](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/README.md#L67-L76), [model card](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/MODEL-CARD.md#L33-L43) and [Jump Master report](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/docs/benchmarks.md). The workloads cannot establish an overall winner. Echo's visual test allows ±4 px around target bounds on an RX 7800 XT. Its [chart inputs](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/charts/bench_grid.py#L28-L33) pair 83.3% with 958 ms. The release table and model card pair Q8 at that accuracy with 1,142 ms. We found no per-target trace resolving the configuration difference. Use the model-card numbers as self-reports. The 3.51× reference is a human on the core suite.

## What to try

1. [Start vision on an accessibility miss](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/src/freefall/live/resolve.py#L917-L975). Jump already matches names, retries, handles ambiguity and caches within a frame. Benchmark serial fallback against always-eager and first-miss local vision on delayed and permanently missing controls. Count wasted inference, stale results, total elapsed time and exact outcomes. Stop speculative work on revocation. A win must survive changes to layout and delay. A cloud request is never an automatic fallback for this proposal.
2. [Use a second crop selectively](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/src/freefall/live/swoop.py#L182-L201). Echo adapts MiniCPM-o-4_5 with rank-32 LoRA and uses target properties and confidence to choose a native crop. Q4 gained seven net hits for a 605 ms difference in medians. Q8 gained four for 797 ms. Even the fastest single pass exceeds 100 ms. Test only on demonstrated unresolved targets. The [app is MIT](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/CREDITS.md), while [Echo Vision 1 is research and non-commercial only](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/MODEL-CARD.md#L23). For a redistributable model, verify all licenses and generate synthetic screenshot and rectangle pairs with separate held-out apps and layouts.
3. [Prepare one upcoming named target](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/src/freefall/live/lookahead.py#L245-L324) within a stable view. Flush on navigation or change of intent. [Echo's pending action check](https://github.com/deegolol/echo/blob/7efeb0e7453027d64bb20a5d14aee60b1ace3050/src/freefall/live/pending.py#L94-L130) checks request, foreground, window and endpoint pixels. Jump already has [stale-point protection](https://github.com/nadkilani/jump-master/blob/13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad/src/freefall/server/dispatch.py#L86-L110). Recheck even young proposals. Preserve the normal safety gate and validate the actual recipient.

## Can we reuse a prepared field after a dialog?

Independent read-only stress test of a **signal**, not an evaluation of Echo's entire guard. In Chromium 156.0.8078.79, each field is focused before a connection dialog opens and closes. Compare 17×17 decoded JPEG patches in a fixed window, then add live checks. Each of 16 cases repeats at three points in the same field. The repeated positions are correlated. The scorer treats any intervening edit as invalidating a cached proposal even if the value returns to empty. Stop and privacy cases skip the second observation for all rules. No proposed input is executed.

| Rule | Useful proposals retained /15 | Invalid proposals retained /33 |
|---|---:|---:|
| Same pixels with stop and privacy veto | 12 | 27 |
| Also require same focused node, record, label, hit target, value and enabled state | 12 | 9 |
| Also reject observed input and known observation gaps | 9 | 3 |

An invisible cover, a record switch and an identical replacement node all fooled the patch check. Browser input events caught a typed character followed by Backspace, but closing on a known gap discarded three quiet cases. Every check missed a script setting and clearing the value with no input event. A harmless repaint lost three useful proposals under all rules. Browser events alone cannot certify unchanged intent. Require reliable version or ownership evidence for interrupted writes and preserve the draft if unavailable. These constructed cases measure counterexamples, not population rates.

Reproduce with Python 3.12, Pillow, Playwright 1.62.0 and system Chromium. Run `python -B reuse.py` in this directory. The first seven lines report version and counts, followed by the [48 observations](observations.jsonl). No network or key is required.
