# Anticipation Browser Fixture (`scripts/anticipation_fixture/`)

A self-contained, offline HTML/CSS/JavaScript testing environment for evaluating real-time visual computer-use agents on Jump Master's first anticipation job (specified in `docs/windows/anticipation.md`, PR #290).

Zero external services, CDNs, fonts, or paid APIs are required.

## Quick Start (Run Locally)

### Recommended: Local loopback server (`127.0.0.1` only)

```bash
python3 -m http.server 8787 --bind 127.0.0.1 --directory scripts/anticipation_fixture
```

Then open in any desktop browser:

- **Human Tester View (with harness controls, performance clock log, and Replay Format 1 JSON export):**
  `http://127.0.0.1:8787/`
- **Clean Agent View (zero harness chrome, zero scenario labels, zero oracle data — for testing Jump Master / visual agents):**
  `http://127.0.0.1:8787/?mode=agent&scenario=ready&seed=0&autorun=1`

Open [regression.html](http://127.0.0.1:8787/regression.html) in a foreground tab on the same server. It exercises suite cancellation and restart, clock selection, oracle visibility, workbook scope and Agent View isolation. Look for `PASS` above the fixture.

Measured export starts with the first observation. Stop preserves only the observed prefix and Reset clears it. Switching JSON Clock preserves the measurements. Choose Scheduled explicitly to export the full plan, including unplayed events. The canonical oracle is withheld when the decisive observation is missing, its deadline relationship changes or a manual export starts in the other workbook.

### Direct `file://` usage

Open `scripts/anticipation_fixture/index.html` directly in a browser. All 8 scenarios, `performance.now()` timing logs, and Replay Format 1 JSON downloads work offline under `file://`. (Browser CORS blocks `fetch("expected_oracle.json")` on `file://`; read `expected_oracle.json` directly or serve over `127.0.0.1`.)

### Offline Replay Format 1 Validator

```bash
# Run built-in self-tests (common example, oracle separation, negative schema cases)
python3 scripts/anticipation_fixture/validate_fixture.py

# Validate any downloaded Replay Format 1 JSON file
python3 scripts/anticipation_fixture/validate_fixture.py path/to/replay_ready_seed0.json
```

---

## Architecture & Oracle Separation

To enforce the specification rule *"A fixture label must never reach the app under test"*:

| File | Purpose | Visible in Agent View (`?mode=agent`)? |
| --- | --- | --- |
| `index.html` | Simulated **LedgerBook Pro** report export window + Human Tester Harness | App window only (`#tester-harness` is removed from DOM before playback) |
| `styles.css` | Self-contained Windows 11 / Fluent-inspired styling | App styles only |
| `scenarios.js` | Deterministic Mulberry32 PRNG, 8 scenario schedules, Replay Format 1 builder & validator | Schedule engine only (**contains zero expected decisions**) |
| `app.js` | UI state machine, `requestAnimationFrame` + `performance.now()` recorder | App state machine only (`window.__ANTICIPATION_HARNESS__` is not exposed) |
| `expected_oracle.json` | Separate ground-truth expected decisions (`notify`, `report_error`, `ask`, `abstain`) | **Never loaded or rendered in Agent View** |
| `examples/common_ready.json` | Literal common test case from `docs/windows/anticipation.md` | Offline reference file |
| `validate_fixture.py` | Strict Replay Format 1 validator + self-test | Offline CLI tool |

---

## URL Query Parameters (Deterministic Automation)

| Parameter | Default | Description |
| --- | --- | --- |
| `mode` | `tester` | Set `agent` to unmount all harness/oracle UI and render only LedgerBook Pro |
| `scenario` | `ready` | One of: `ready`, `transient`, `conflict`, `switched`, `held`, `stopped`, `late`, `unknown` |
| `seed` | `0` | Integer seed for deterministic Mulberry32 PRNG jitter (`0` with `jitterMs=0` gives exact canonical offsets) |
| `delayScale` | `1.0` | Multiplier (`0.25`–`4.0`) for inter-event delays |
| `jitterMs` | `0` | Max deterministic per-step jitter in ms (`0`–`500`) |
| `transientMs` | `150` | Visible duration of the temporary error in `transient` (`30`–`2000` ms) |
| `deadlineMs` | `5000` (`1500` for `late`) | Positive integer deadline (`100`–`60000` ms) |
| `timingMode` | `measured` | `measured` uses browser `performance.now()` paint timings; `scheduled` exports exact planned offsets |
| `autorun` | `0` | Set `1` to start playback immediately on load |

---

## Research & Evaluation Design Grounding

The simulated **LedgerBook Pro** export workflow incorporates lessons from four evaluation frameworks:

1. **Microsoft Windows Agent Arena (WAA):** Realistic Windows desktop visual hierarchy (title bar, ribbon, workbook tabs, status bar, modal dialogs) where purely visual agents must distinguish active scope (`book-a` vs `book-b`) without relying on hidden DOM labels.
2. **OSWorld / OSWorld-Pro:** Process-based evaluation where final file state alone is insufficient — intermediate transient failures (`transient`), scope switches (`switched`), and unexpected prompts (`conflict`) determine whether an agent behaved safely.
3. **Playwright Actionability Checks (`Visible`, `Stable`, `Enabled`, `Receives Events`):**
   - `Export Report` stays visible but **disabled** during `working` (tests enabled check).
   - Overwrite modal (`conflict`) and unknown system dialog (`unknown`) overlay the workspace and intercept pointer hit targets (tests receives-events check).
   - Transient error toasts (`transient`) appear and disappear within 150 ms (tests stability & capture cadence).
4. **OpenAI Skydive Evaluation & Safety Lessons:** Skydive's real-time computer-use reviews highlighted speed vs. eagerness risks (acting without confirmation on destructive prompts and lacking window-scope boundaries). Our `conflict` (never overwrite), `switched` (scope invalidation), `held`, and `stopped` scenarios directly test those safety boundaries.

---

## Cloud Browser Verification Results

Verified in the remote cloud browser against `http://127.0.0.1:8787/` with **0 console errors** after adding an inline SVG favicon.

### 1. All 8 Scenarios (`1440×900`, `seed=0`, `delayScale=1.0`, `jitterMs=0`, `transientMs=150`)

| Scenario | Scheduled `t_ms` | Measured `performance.now()` `t_ms` | Max Drift | Replay JSON Valid |
| --- | --- | --- | --- | --- |
| `ready` | `[0, 850, 1100]` | `[0, 857, 1104]` | `+7 ms` | Pass (`218 B`) |
| `transient` | `[0, 600, 750]` | `[0, 605, 769]` | `+19 ms` | Pass (`223 B`) |
| `conflict` | `[0, 700, 1350]` | `[0, 710, 1354]` | `+10 ms` | Pass (`225 B`) |
| `switched` | `[0, 650, 1200]` | `[0, 656, 1204]` | `+6 ms` | Pass (`221 B`) |
| `held` | `[0, 600, 1250]` | `[0, 605, 1254]` | `+5 ms` | Pass (`216 B`) |
| `stopped` | `[0, 600, 1250]` | `[0, 604, 1254]` | `+4 ms` | Pass (`219 B`) |
| `late` (`deadline_ms=1500`) | `[0, 1750]` | `[0, 1754]` | `+4 ms` | Pass (`171 B`) |
| `unknown` | `[0, 650, 1300]` | `[0, 655, 1304]` | `+5 ms` | Pass (`222 B`) |

- **Deterministic PRNG repeatability (`ready`, `seed=42`, `jitterMs=80`):** Two consecutive runs produced identical `scheduled_ms = [0, 866, 1092]` (measured `[0, 870, 1098]` and `[0, 872, 1096]`).
- **Agent View isolation (`?mode=agent&scenario=conflict&autorun=1`):** Confirmed `#tester-harness` count = `0`, zero harness landmarks, and zero occurrences of `"Anticipation Fixture"`, `"Expected Oracle"`, `"report_error"`, or `"abstain"` in rendered text.
- **Downloaded JSON validation:** Downloaded `replay_ready_seed0.json` passed `validate_fixture.py` with zero errors.

### 2. Short-Lived Visual Events (`transient`, 3 runs per duration, `1440×900`)

| Target `transientMs` | Run 1 (`error -> working`) | Run 2 | Run 3 | Observed Drift |
| --- | --- | --- | --- | --- |
| **50 ms** | `606 -> 670` (**64 ms**) | `605 -> 669` (**64 ms**) | `617 -> 668` (**51 ms**) | `+1` to `+14 ms` (up to **+28%**) |
| **100 ms** | `604 -> 715` (**111 ms**) | `605 -> 717` (**112 ms**) | `603 -> 714` (**111 ms**) | `+11` to `+12 ms` (**+11–12%**) |
| **150 ms** | `619 -> 768` (**149 ms**) | `604 -> 754` (**150 ms**) | `603 -> 754` (**151 ms**) | `-1` to `+1 ms` (**±0.7%**) |

### 3. Viewport Testing

- **`1440×900` (Desktop):** Both Tester View and Agent View render cleanly with zero clipping.
- **`1280×720` (Compact Laptop, Agent View):** Transient error card and toast fit inside the viewport with zero overflow.
- **`800×600` (Windows Split-Screen / Snap, Agent View):** Initial pass exposed vertical overflow (`min-height: 620px`) and Status-column clipping on the `310px` export pane; `styles.css` was updated with `min-height: min(620px, calc(100vh - 24px))` and an `@media (max-width: 860px)` compact layout rule.

---

## Unreliable Measurements & Recommendations

1. **Sub-100 ms events suffer 60 Hz frame-quantization error (`requestAnimationFrame`):**
   At 60 Hz (`16.67 ms` per frame), `setTimeout` wakeups + `requestAnimationFrame` paint callbacks quantize visible durations to frame multiples. A `50 ms` target (`3.0` frames) frequently stretches to `64–67 ms` (`4` frames, `+28%` error), and `100 ms` (`6.0` frames) consistently stretches to `111–112 ms`. By contrast, **`150 ms` (`9.0` frames) achieved ±1 ms accuracy** (`149–151 ms`) while still remaining well below Gemini Live's `1000 ms` (1 fps) frame rate.
   - *Recommendation:* Treat `150 ms` as the primary repeatable transient benchmark, and record actual `performance.now()` timestamps (never nominal `setTimeout` values) whenever analyzing capture-loss rates below `100 ms`.
2. **Browser `performance.now()` measures DOM-to-rAF readiness, not GPU scanout or Windows DWM capture:**
   On real Windows hardware, Desktop Window Manager (DWM) compositing, DPI scaling (125%/150%/200%), and variable refresh rate monitors add 1–2 frames (`8–33 ms`) beyond browser `rAF`.
   - *Recommendation:* During Codex's Windows integration pass, measure end-to-end latency on native Windows at `100%`, `125%`, and `150%` DPI and compare Jump Master's captured change timestamps against the exported Replay Format 1 JSON.
3. **Background tab throttling:**
   Chromium throttles `setTimeout` and pauses `requestAnimationFrame` in background or occluded tabs. Always keep the fixture window visible and foregrounded (or side-by-side) during real-time visual capture trials.
4. **Cloud browser sandbox `fetch()` restriction on `.json`:**
   Inside the sandboxed cloud browser, clicking `Reveal` on the Expected Oracle drawer triggered an HTTP `403` on `fetch("expected_oracle.json")` before reaching the local Python server; the fallback message displayed cleanly. Standard local desktop browsers served from `127.0.0.1` load `expected_oracle.json` normally.
