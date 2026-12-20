# Jump Master for Windows

## Your computer can work while you do.

Keep the name, app icon and download identity. Change the story from a list of voice controls to one job you can follow. Imagine reading a report while several browser Desks check prices. Ask about a change in a chart, inspect the questionable figures, and decide what to share.

## First release

1. Establish the baseline. Record the published build, its signing status, the site's download paths and what the current Live session sends when an app exposes controls. Preserve the faster control list path by default.
2. Start with sight. Let people switch on changed pictures for a Gemini Live session. Ask again before sharing. Compare color as well as brightness, even during silence. Keep control IDs available. Test a chart with unchanged controls, a same-brightness change, a static screen, a resize and a pause.
3. Check the result. Find where Jump Master can mistake an attempted action or a matching fragment for success. Fix that path and test the counterexample alongside a true match.
4. Shorten review. Put the work that needs a human decision within reach in Desks. Keep all results available, preserve their order and leave the choice to export with the user.
5. Cut a Windows preview. Run desktop checks and the Windows build. Check the packaged app, version, release notes, installer, portable ZIP and SHA-256 file. Publish as a preview until signing and release checks qualify it for general availability.
6. Redesign the first screen. One sentence, one primary download and a real look at the product. Follow with a short example of each capability. Show costs, Windows requirements, permissions and build status before installation. Distinguish earlier footage from today's features.
7. Check keyboard use, narrow layouts, reduced motion, download URLs and public checksums. Publish Pages and check the deployed copy. Revert the site change to restore the earlier download if anything breaks.

## How to decide whether to train

8. Collect 100 consented or synthetic short tasks across charts, forms, changing status lights, small labels and interruptions. Include unchanged screens and misleading content. Keep raw personal screens out of training. Hold out whole apps for the final test.
9. Replay the same tasks with controls alone, changed pictures, then focused crops plus controls. Label what actually changed and when. Measure correct answers, missed changes, false alerts per hour, voice latency at the median and 95th percentile, cost per active minute and frames sent outside scope. Any scope leak blocks release.
10. Inspect failures before buying compute. If pictures arrive late, improve capture. If details disappear, improve resolution. If the model misreads clear pictures, compare a stronger existing model. If mistakes repeat across apps, try a small change classifier or adapter on a Colab GPU with synthetic examples. Compare it blind on held-out apps. Reserve pretraining for a demonstrated gap that these options cannot close.
11. Before wider rollout, run paired real Windows sessions with spoken interruptions and a second display. Target at least 95 of 100 changes correctly described, zero unintended actions and zero out-of-scope frames. Publish the misses, costs and timing alongside the demo. These are goals, not measured results.
12. Sign and timestamp the Windows binaries and installer, verify on a clean machine, then update the stable download, release notes and README together. Review support reports after the first day and first week.

## First measurements on Windows

The preview samples changes during a shared Gemini Live session. It gives the existing model more visual context. It does not train a model, keep a screen history on disk or run a watcher after Live ends.

For each of four JPEG sizes from 1280 × 720 to 3840 × 2160, we generated five pairs per condition. The status light changed from red to green at nearly equal brightness. The chart test grew a bar. The control cases were duplicates and a single stray pixel. The numbers count pairs flagged as changed by the local detector.

| Input | Pairs | 0.5.18 preview | Higher detail prototype |
| --- | ---: | ---: | ---: |
| Chart bar grew | 20 | 20 | 20 |
| 16 or 32 pixel light | 40 | 40 | 40 |
| 8 pixel light | 20 | 10 | 20 |
| Static or single-pixel noise | 40 | 0 | 0 |

The prototype is [a separate change](https://github.com/nadkilani/jump-master/pull/288). An in-progress sharing hold prevented a frame from going out in both scripted runs. These trials do not measure what a person would see in a real app, how well Gemini answers, or whether a downstream action succeeds.

## Resources for the next decision

- Start with the existing Windows computer and synthetic windows. Collect labels for where a change happened, what the correct answer is and whether an action was requested.
- For an end-to-end pilot, use a dedicated Gemini project with a limited key stored in the app. Begin with 10 synthetic tasks. Capture usage after each session and stop at the agreed spending limit. Estimate the cost of the full 100 tasks from that pilot.
- Use a clean Windows VM and a signing identity before general availability. A second monitor helps test that only the chosen view is shared.
- No Colab allocation is needed for this detector. If model errors persist with clear frames, use a small, consented dataset and a single GPU trial before deciding whether a training run is worth funding.
