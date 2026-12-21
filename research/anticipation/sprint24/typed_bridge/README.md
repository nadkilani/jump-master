# MiniWoB++ typed browser bridge

**The release's single-control matcher covered 3/130 prompts (2.31%).** All three reached full reward in a disposable page. The other 127 prompts were deferred without a planner call. This is a narrow coverage measurement. It cannot be used as Jump Master's typed model score or ranked against Skydive.

[Final observations](native.jsonl) record a pass on click-button, sign-agreement and unicode-test. The second is a synthetic benchmark button with no external effect. [The first pass](first.jsonl) matched 129 references and withheld the Unicode case before dispatch. The sole HTML file with non-ASCII bytes lacked an encoding declaration. Serving those bytes explicitly as UTF-8 restored the exact reference text. We reran only that unscored input via [retry_encoding.py](retry_encoding.py). Neither the instruction nor the expected reward was changed. No task was trained on. The test for click-button also ran separately in a two-prompt pilot.

The study uses the 130 paired task IDs and SHA-256-checked HTML pages, numeric seed 1, 2× zoom, 900×600 browser, 65-second episode limit and completion with full raw reward. We verify the displayed prompt against the public reference before evaluating a task. No recorded actions or product decisions are replayed. All pages are isolated from the network. Chrome blocks file URLs here, so Playwright serves the pinned assets from an in-memory origin. No desktop input, private screen or user browser session is involved.

## Two different checks

1. [Local single-click coverage](bridge.py). Render every fixture and supply the visible button and link labels, roles and rectangles as a synthetic accessibility table. The unmodified 0.5.19 `instant.match_element` decides if the request is a unique, recognized click. A matching request goes through `Session`, a generated JPEG and element table, typed input, the normal instant handler, local decision and dry-run command transport. Only one scoped element press against an unchanged page, instruction and table may be replayed in Chromium. Normal Playwright click checks remain active. No automatic confirmation. A nonmatch means this narrow route needs another handler. It does not exhaust all local commands. The control table is DOM-assisted, so this is not a screenshot-only benchmark.
2. [Planner transport check](provider_check.py). A clean, pinned ActTempo checkout supplies the actual browser trial and grader. `Suite.evaluate(browser,task,provider)` accepts a provider for one task and refuses automatic confirmation. Only the local asset transport and matching exact origin guard are adapted. The executable test supplies a scripted Gemini stream with a click from a separate copy of the generated button page. It verifies the released Gemini request contains the correct instruction and a 900×600 JPEG, then checks response parsing, normalized coordinates, the Jump Master brain and a full browser receipt. This is a wiring test with a known answer, excluded from every score. Neither runner requires credentials.

The cloud endpoint preflight failed before authentication. There was no live model inference or product head-to-head run. To compare a full agent, use an authorized provider for each fresh episode under consistent scope, retain decisions, errors and timing, and verify that the benchmark's original task bindings and authorization conditions are met. Keep the whole product row empty until then.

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
