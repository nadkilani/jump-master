# MiniWoB++ typed browser bridge

**The release's single-control matcher covered 3/130 prompts (2.31%).** All three reached full reward in a disposable page. The other 127 prompts were deferred without a planner call. This is a narrow coverage measurement. It cannot be used as Jump Master's typed model score or ranked against Skydive.

[Final observations](native.jsonl) record a pass on click-button, sign-agreement and unicode-test. The second is a synthetic benchmark button with no external effect. [The first pass](first.jsonl) matched 129 references and withheld the Unicode case before dispatch. The sole HTML file with non-ASCII bytes lacked an encoding declaration. Serving those bytes explicitly as UTF-8 restored the exact reference text. We reran only that unscored input via [retry_encoding.py](retry_encoding.py). Neither the instruction nor the expected reward was changed. No task was trained on. The test for click-button also ran separately in a two-prompt pilot.

The study uses the 130 paired task IDs and SHA-256-checked HTML pages, numeric seed 1, 2× zoom, 900×600 browser, 65-second episode limit and completion with full raw reward. We verify the displayed prompt against the public reference before evaluating a task. No recorded actions or product decisions are replayed. All pages are isolated from the network. Chrome blocks file URLs here, so Playwright serves the pinned assets from an in-memory origin. No desktop input, private screen or user browser session is involved.

## Two different checks

1. [Local single-click coverage](bridge.py). Render every fixture and supply the visible button and link labels, roles and rectangles as a synthetic accessibility table. The unmodified 0.5.19 `instant.match_element` decides if the request is a unique, recognized click. A matching request goes through `Session`, a generated JPEG and element table, typed input, the normal instant handler, local decision and dry-run command transport. Only one scoped element press against an unchanged page, instruction and table may be replayed in Chromium. Normal Playwright click checks remain active. No automatic confirmation. A nonmatch means this narrow route needs another handler. It does not exhaust all local commands. The control table is DOM-assisted, so this is not a screenshot-only benchmark.
2. [Planner transport check](provider_check.py). A clean, pinned ActTempo checkout supplies the actual browser trial and grader. `Suite.evaluate(browser,task,provider)` accepts a provider for one task and refuses automatic confirmation. Only the local asset transport and matching exact origin guard are adapted. The executable test supplies a scripted Gemini stream with a click from a separate copy of the generated button page. It verifies the released Gemini request contains the correct instruction and a 900×600 JPEG, then checks response parsing, normalized coordinates, the Jump Master brain and a full browser receipt. This is a wiring test with a known answer, excluded from every score. Neither runner requires credentials.

## Live planner pilot on 21 December

An initial preflight failed before authentication. The later retry worked. We ran the released 0.5.19 Brain with its Gemini adapter, Google's **Gemma 4 31B IT** and the pinned ActTempo browser trial on six deliberately simple, previously seen tasks. Only synthetic content went to the Google API. This was a typed planner test, separate from the Live voice product. [Google pricing](https://ai.google.dev/gemini-api/docs/pricing#gemma-4) listed free input and output and no paid tier for this model at run time.

| [Episode](gemma4.jsonl) | Full reward | Elapsed ms | Input events | Confirmation requests |
|---|---:|---:|---:|---:|
| click-button | yes | 9,338 | 3 | 0 |
| click-link | yes | 5,757 | 3 | 0 |
| click-test-2 | yes | 21,780 | 3 | 0 |
| click-button-sequence | yes | 6,482 | 6 | 0 |
| enter-text | no | 7,370 | 0 | 1 |
| enter-text-2 | no | 7,008 | 0 | 1 |

**4/6** full rewards. Both missed tasks stopped for confirmation before any browser input. We did not store the proposed actions or reasons, so we cannot attribute the stops to a specific gate rule. Reproduce the reason locally before changing anything. Keep confirmation behavior intact. Times cover the browser trial from its initial frame through exit including remote inference and network time. They do not measure local click latency.

Skydive and Freefall each have full reward on these six IDs in [pinned ActTempo evidence](../references.py) (standalone, typed, done and raw equal to 1). These are historical observations with different agents and authorization conditions. The selection was unrepresentative, only one episode each, with no estimate for the other 124. Keep the 130-task product column open.

## Reproduce

Use Python 3.12, Jump Master dependencies and Playwright 1.62.0 with system Chromium. Use clean clones of [MiniWoB++](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457), [ActTempo site](https://github.com/lexmount/acttempo-site/tree/382df0aac477a8034944b4cdcee4f6cedb93aea2) and [ActTempo](https://github.com/lexmount/acttempo/tree/2db1083a357251220cecc3c8b3815a5d3d5e2fe4) at those revisions. The native runner refuses to overwrite an existing file.

```sh
test "$(git rev-parse HEAD:src/freefall)" = 191713b75c7f8f7487cc9364e93d702e95b95ab7 || exit 1
export PYTHONPATH="$PWD/src"
out=$(mktemp -d)
cd research/anticipation/sprint24/typed_bridge
python -B bridge.py "$MINIWOB" "$SITE" "$out/pilot.jsonl" --pilot
python -B bridge.py "$MINIWOB" "$SITE" "$out/native.jsonl"
diff -u native.jsonl "$out/native.jsonl"
python -B provider_check.py "$MINIWOB" "$SITE" "$ACTTEMPO"
```

The separate [pilot runner](free_pilot.py) makes **real remote requests**. Only run interactively with explicit authorization for these synthetic inputs after verifying current free availability. Do not use in CI or an automation. From the same directory and environment run `python -B free_pilot.py "$MINIWOB" "$SITE" "$ACTTEMPO" "$out/live.jsonl"`. It uses a hidden terminal prompt, refuses existing output files and records only episode counters and categorical errors. There is no automatic retry. The checked-in runner adds a hard stop if the terminal cannot hide input and validates fixtures before prompting. The model alias, network and inference results can change.
