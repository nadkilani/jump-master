# Which work should start before a desktop event?

I checked the linked source and project reports on 21 December 2026. External
numbers are the authors' results. No external agents or services ran here.
Paper pages were inaccessible from this environment, so the claims below
are limited to the linked repositories.

- [DeepHit (AAAI 2018)](https://github.com/chl8856/DeepHit/blob/ecd4e5743e018fa43779ed4a0a0697c8d5ebfe5a/class_DeepHit.py)
  normalizes over event and time together. A single distribution lets us
  sum the chance of a particular outcome inside a useful interval. Our
  fixed horizon includes an explicit quiet outcome. When a Windows trace
  ends early without an event, the remainder is unknown. Exclude or model
  that censoring before training on such traces.
- [WebDreamer (2024)](https://github.com/OSU-NLP-Group/WebDreamer/tree/e58941109170ca9f12658116d8e65bc70c1c57f3)
  simulates candidate actions with a language model. On VisualWebArena it
  reports 23.6% success versus 17.6% reactive and 26.2% with tree search.
  This supports investigating simulation for plan choice. It gives no
  timing distribution for an export already in progress.
- [Speculative Actions (2025)](https://github.com/naimengye/speculative-action/tree/dc938b9ef7474caf07fe4ad16549c1fa8c7d268c)
  overlaps likely future calls with authoritative validation. Its rollback
  assumption breaks for a sent email. Keep speculation inside memory and
  discard prepared work on correction, cancellation or scope change.
- [SpecAgent (October 2026)](https://github.com/LARK-AI-Lab/SpecAgent/tree/4b0684fff5da8cb613ccc9fc2262981ececaa04f)
  holds the first write for model review. On AutomationBench with H20 GPUs
  it reports 0.57× the strong model's wall time while pass@1 drops from
  15.2% to 10.5%. A reviewer model can make mistakes. Verify outcomes and
  retain the existing permission checks regardless of prediction quality.

## What to carry into Windows

- [Microsoft UFO](https://github.com/microsoft/UFO/tree/eae3c0a8d168c47cb10df0652e293e092eda1078)
  combines visual detection with UI Automation and supports native APIs.
  [UI-TARS](https://github.com/bytedance/UI-TARS/tree/582f3a7ea5d285ee8ed9e2e84048d1ab01453c49)
  demonstrates multimodal GUI grounding with a 7B model. First measure
  where anonymous native cues go missing. Test a visual teacher offline
  on synthetic examples of those gaps before adding capture cost.
- [Playwright's download event](https://github.com/microsoft/playwright/blob/ba4fc3602541909f603dd18c3eef8d82c4935b81/packages/playwright-core/src/server/download.ts)
  can fire when the filename becomes available. Its [usage example](https://github.com/microsoft/playwright/blob/ba4fc3602541909f603dd18c3eef8d82c4935b81/docs/src/downloads.md)
  waits separately for saving. Subscribe before triggering the job, time
  both stages, and verify the fresh artifact against the current request.
- [Windows Agent Arena](https://github.com/microsoft/WindowsAgentArena/blob/eb220c4dcf64babefc1bfc287edda91ab04132ed/src/win-arena-container/client/desktop_env/evaluators/metrics/pdf.py)
  and [OSWorld](https://github.com/xlang-ai/OSWorld/blob/ecd798ee4e88f66c1ed6e9fe73b885b05aaf3a42/desktop_env/evaluators/metrics/pdf.py)
  share the same PDF page-count check. An old export with the right number
  of pages could pass both. Embed a per-trial marker in synthetic documents
  and deliberately leave a stale file in place on failed replacement.
- [Browser Use's Jev](https://github.com/browser-use/jev-ultrafast/tree/86e0096bf086cc327dccfc365e6cf06af38ac7e6)
  predicts targets for multiple operations together, then checks freshness.
  [OpenAI's public example](https://github.com/openai/openai-cua-sample-app/tree/6dd34b40acc1d002696ccd41aaf0a1f2f2be290c)
  reuses a runtime across calls. Compare against keeping a verifier warm
  unconditionally. Neither source establishes Skydive reaction times.
