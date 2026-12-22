# Jump Master • Windows 11 x64

Based on walidboulanouar/freefall 4ddb9ab, MIT. Independent Windows edition. The development repository is public.

## Local preview delivered

The [Windows guide](pc/README.md) covers first launch, model setup, privacy, controls and rebuilds. Open `dist/JumpMaster/JumpMaster.exe` or use the MSI or ZIP under `dist`. The installer is scoped to the current Windows user. This build is Jump Master 0.5.17, after Freefall PC 0.4.0 and Jump Master 0.5.0.

### 0.4.0 scope and remaining checks

- #1 uses a one-use review over the desktop pipe. The Send fixture checks decline, changed fields, a valid grant, a repeated reply, an unknown ID and a disconnected parent. A conservative screen comparison can also reject harmless animation.
- #2 discards the worker on takeover. Resume is a new approved task with an updated screen and recent results. The queue test injects input events into the core. Test the physical keyboard and mouse with more apps before claiming universal support.
- #6 adds adaptive capture and a pre-dispatch check. Run the embedded Python with `pc/bench_screen.py OLD.exe NEW.exe` after building the disposable fixture. Each client sees twelve changes to a field and a button replacement. Times cover the fixture and native protocol, excluding model latency.
- #10 Drive is a normal mode in every build, as in the original's Mac app. It uses the real pointer and keyboard on the whole desktop or on one app. Esc twice stops it and releases held keys, and the person's own mouse or keyboard takes over. Its Windows tests run on the GitHub runner. The maintainer has used it by hand in 0.5.7 on one PC.
- #3 to #5 use on-device English recognition and per-request workers. The synthetic test checks directed and unrelated speech, a simulated playback flag, mute, a typed turn, cancellation and a delayed preview. Test physical audio, alternate playback devices and actual lock events separately.

### Verification on Windows 11 Pro x64

| Check | Result |
| --- | --- |
| Rust client and core | 66 Windows tests and 24 core tests passed |
| Desktop policies | Five tests passed covering consent, action scope, demo isolation and provider validation |
| Guide and Dry run | Local simulated model received a real private fixture image and accessibility controls. No change to the Name field or button press in either mode |
| Background | The disposable test app received the expected text and one press from each of two independent commands, one from the simulated model and one from Local commands. The test password value was absent from the model request |
| Packaging | Both SHA-256 digests matched. The MSI shortcut targets the app. The administratively extracted MSI and unpacked ZIP each launched the GUI and completed the offline demo |
| Interface | Reviewed the home, settings and results screens. Exercised the floating control and pointer overlay. The normal desktop process launched and responded |

Run `./pc/verify.ps1 -Fixture` to repeat. The fixture opens a temporary test window and acts only on it. The test does not contact external models. Real microphone input, provider credentials, mixed-DPI positioning, login launch, and a full install, upgrade and uninstall cycle remain unverified. The MSI and portable build are unsigned.

## Interaction study and 0.3.0 changes

Reviewed sampled frames from OpenAI’s [short product video](https://www.youtube.com/watch?v=PTuBIC_1tmc) and [launch demonstration](https://www.youtube.com/watch?v=suIHOhNhgao), alongside the [Mac usage guide](https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac). The references informed the following Windows interactions. No video footage, third-party branding or reference graphics ship in the app.

| Observed moment | Windows implementation |
| --- | --- |
| Launch demo, 2:27–3:21. A compact control stays above the application and changes labels as work progresses. | Original animated blue orb, task label, always-visible Stop while busy, top-center and corner docking |
| Launch demo, 3:40–4:39. The assistant asks a question and continues editing the same draft. | Expand without leaving the target app, type or dictate a correction, review sharing again, pass bounded recent context for the same model and target |
| Launch demo, 10:11. Labels with arrows explain several edits in one view. | Guide shows up to five labeled pointers on the primary display. These clear on a timer, a new task or an explicit clear command. |
| Short video, 1:40–2:05. The active app remains the main work surface. | Run and review tasks from the small companion, then return to the dashboard for detail. |

The companion uses Windows desktop dictation with an explicit submission step. The synthetic voice check transcribed “Scroll down” into an editable draft without executing it. A live desktop test confirmed the companion shortcut display, keyboard submission, follow-up input and return to the dashboard. The fixture test exposed a repeated button press on a verification turn. Local commands now emit only a completion line on that turn.

## Goal

Launch from an ordinary Windows shortcut. Type or dictate a request, choose what the model may see, and let it work on the whole desktop or inside a single app. Keep the Stop control visible. A fresh install must be useful without a key, network, microphone or screen access.

## Build sequence and acceptance criteria

1. **Reproduce the engine.** Compile the Rust client with its locked dependencies and the installed MSVC toolchain. Bundle the pinned Python 3.13 x64 embedded runtime and hash-checked Windows wheels. Verify that imports work away from the checkout. Keep build tools local.
2. **Connect one task at a time.** Use a short-lived Python process, private loopback port and authenticated WebSocket. Pass the task and credentials over private process channels. Stream readable steps and errors. Terminate the client and server on Stop, exit or timeout. Test with the scripted planner and synthetic screen before enabling real capture.
3. **Build the desktop experience.** Native WPF, task entry, activity view, model settings, app picker, tray, compact floating companion and optional startup. Default to scripted Demo. Include editable model IDs for OpenAI, Anthropic, Gemini, OpenRouter, Ollama and LM Studio. Store preferences under the current user's profile with Windows data protection for keys. No task history on disk by default.
4. **Add voice and guidance.** Use Windows desktop speech recognition while holding a configurable shortcut or microphone button. Put the transcript in the editor for review. Offer local spoken replies. Preview proposed pointer locations with a temporary click-through highlight and arrow. Keep synthetic coordinates inside the demo. Check high DPI and avoid misleading guidance on unsupported displays.
5. **Bound real actions.** Dry run and Guide never type or click. Identify the provider and capture scope before starting a real session. Background requires a selected application and fresh approval for each run. Keep Freefall's risk gate, password protections and double-Esc emergency stop. Refuse confirmations that cannot be safely shown. Drive and Live are normal modes, as in the original's Mac app.
6. **Ship a local build.** Produce a portable app and per-user setup with a Start menu shortcut. Include the upstream license, run instructions and checksums. Exercise the built artifacts with offline smoke tests, Rust unit tests, an isolated test window for Windows capture where available, and a visual review. Record what requires user hardware, paid services or manual testing.

## Follow-up gates

- Validate specific hosted models with an authorized test key and a nonsensitive test app. Check cancellation during a slow reply and confirm a refused action cannot be retried as approved.
- Check dictation on the user's installed language and microphone. Test mixed DPI, multi-monitor layouts, sleeping and resuming, Store apps and elevated-window boundaries.
- Extend Guide to full shape/card rendering and drawing dismissal.
- Before wider distribution, test upgrade/uninstall on clean Windows machines, review dependency licenses and sign the binaries. Keep startup opt-in and do not publish or enable automatic updates without release credentials.

## Upstream reports checked (#36)

Checked on this branch, by test, with the configuration the PC app sends (`decider="local"`). The local decider's completion check always returns 0.5, so when the model says a task is finished nothing independently confirms it. The app must never present a finished task as verified.

| Upstream report | Status | Evidence |
|---|---|---|
| `1573` Direct commands press Send or Confirm without asking under the local decider | Was partly present: Send asked, but Confirm and Approve ran. Fixed: those names now ask, by click, by Return or Space on the focused control, and by direct command. Recheck after the 0.4.0 merge (confirmations shown in the app). | `tests/test_upstream_reports_36.py::test_1573_*` |
| `1503` Lines after a rejected line still run | Fixed. Nothing after a parser-rejected, off-frame, gate-denied or declined line runs. | `test_1503_nothing_after_a_rejected_line_runs`, `tests/test_rejected_line_stops_turn.py`, `tests/test_rejected_plan.py` |
| `1483` A cut-off reply's last line runs | Fixed. The half-written last line never runs, and the model gets another turn. | `test_1483_*`, `tests/test_reply_cut_off.py`, `tests/test_reply_cutoff.py` |
| `1220` A local-model setup sends screenshots to OpenAI | Fixed for the PC app's Ollama and LM Studio settings. With OpenAI and Gemini keys set, a network-level test sees one connection only: to the local model, which receives the screenshot. | `test_1220_a_local_model_task_connects_to_nothing_but_the_local_model`, `tests/test_local_planner_keeps_jobs_local_1220.py` |
| `1226` `KeyError 'cmd_id'` ends every task | Fixed. A refused line never gets a command ID, and the update report skips it. | `tests/test_refused_command_report.py::test_report_updates_skips_timings_without_cmd_id` (fails with the guard removed) |
| `1260` `freefall run --live` posts macOS keycodes on Windows | Not applicable. The PC app sends input through the Rust client and never uses `run --live`. | `tests/test_windows_input.py` |
| `1266` "Windows.Graphics.Capture is not supported here" at launch | Not seen on the one Windows 11 x64 PC tried: capture worked there in the 0.4.1 checks. Still open: devices without capture support, and remote sessions. The client's error names session 0 when it is the cause. To decide remote sessions: run `freefall-windows` on Windows 11 over SSH and record what capture support reports. | `pc/QA-0.4.1.md`, "Upstream report checks"; `clients/windows` `frame.rs` unit test (fakes only) |
| `1240` A session bound to Notepad does not find its window | Cannot be decided from Linux. The lookup by executable name and by process ID passes with fakes. To decide: bind Notepad from the app picker on Windows 11 and run a Guide task. | `clients/windows` `winlist.rs` unit tests (fakes only) |

A gate denial or a declined confirmation now reaches the person as the task's error, with the gate's reason redacted and without the typed text (`test_upstream_reports_36.py`). Recheck after the 0.4.0 merge.

## Bundled Python (#43)

python.org, checked on 17 December 2026: 3.13.17 (21 October 2026) is the last 3.13 release with Windows binaries; 3.13.18 and later are source only (PEP 719). 3.13 security fixes continue until October 2029, but not as a Windows package.

The engine still bundles **Python 3.13.17**. The [3.13 schedule](https://peps.python.org/pep-0719/) records its exceptional binary release. The [3.14 schedule](https://peps.python.org/pep-0745/) still lists October 2027 as the end of regular binary builds. Rechecked both schedules on 21 December 2026.

`pc/engine.ps1` stops the build from **1 October 2029**, the month 3.13 security fixes end. Until then it warns on every build that Windows gets no more of them. The last Windows build was on 21 October 2026, so a stop on that date would already block every build until the move to 3.14 is done. To stop sooner, set an earlier `$pythonEnds` in that script. The release notes state the version and both dates.

### 3.14.11 migration check, 21 December 2026

- **Windows wheels.** [ONNX Runtime 1.23.2](https://pypi.org/project/onnxruntime/1.23.2/#files) lacks a CPython 3.14 Windows wheel. In a disposable copy of `scripts/brain-lock-windows.txt`, replacing its stanza with `onnxruntime==1.24.1 --hash=sha256:ea4942104805e868f3ddddfa1fbb58b04503a534d489ab2d1452bbfa345c78c2` let pip download and verify all 46 wheels from Linux. That hash covers only the [CPython 3.14 win_amd64 wheel](https://pypi.org/project/onnxruntime/1.24.1/#files). Reproduce with `python -I -m pip download --platform win_amd64 --implementation cp --abi cp314 --python-version 3.14.11 --only-binary=:all: --no-deps --require-hashes -r probe.txt -d wheels`.
- **Dependency closure.** The download alone misses a Windows dependency. The wheel metadata for `humanfriendly` requires `pyreadline3` on Windows. Runtime 1.24.1 no longer needs `coloredlogs`, the sole consumer of `humanfriendly` in this set. Removing both from the candidate left 44 wheels satisfying all their default Windows `Requires-Dist` entries. Keep the old speech pins for Intel Macs. The current `local-stt` markers exclude 3.14, so change those and the Windows lock target together.
- **Speech.** Run `python -I scripts/check_speech_runtime.py` inside the environment under test. On Linux x64, both Python 3.13.17 with Runtime 1.23.2 and 3.14.11 with 1.24.1 ran all four bundled Whisper and NeMo preprocessing graphs using `onnx-asr` 0.13.0 and NumPy 2.5.5. Both returned the same peak bands for two synthetic tones. This leaves model loading, decoding and Windows DLL resolution untested.
- **Parser parity.** Before the fix Linux CPython 3.14.11 passed the URL sweep but failed the accessibility fixture. Unicode 16 preserves U+1C89 and U+1C8A where Rust's Unicode 15.1 tables put a space. Role identifiers now use those same word breaks for the 9,988 printable additions in Unicode 16 and 17. Labels, values and other human text retain the host's Unicode handling.

One intentional difference remains for malformed roles. If replacing these additions with spaces would leave a single token such as `AXTextField`, Python rejects the table or drops the out-of-view entry. Rust can trim those spaces into a valid role. Matching that result could give an unknown control the privileges of a text field. A role that becomes empty stays invalid. The change covers role strings in accessibility tables and out-of-view entries only.

To regenerate the ranges, install pytest in CPython 3.15 and run `PYTHONPATH=src python3.15 tests/test_element_text.py` from the repository root. The script prints the lines inside `_NEW_ROLE_CHARS` in `src/freefall/elements.py` by subtracting Rust's `PRINTABLE_RANGES` in `clients/brain/pycompat/src/pyclass.rs` from Unicode 17's printable set. Review both tables on future Unicode upgrades. Run `python -m pytest tests/test_element_text.py tests/test_lines_parity_fixture.py` on both versions. The range test checks all code points against the host interpreter and the Rust table. All nine existing parity tests passed on Linux x64 with Python 3.13.17 and 3.14.11. Python 3.15.2 reproduced the ranges byte for byte.

On Windows, use a clean build directory, update the interpreter hash and lock in a test branch, run `./pc/engine.ps1`, then `./dist/JumpMaster/runtime/python.exe -I scripts/check_speech_runtime.py`. Run offline recognition on a known utterance and `./pc/verify.ps1 -Fixture` on the built app. With the version, change its hash and end date in `pc/engine.ps1` and the dates in `pc/RELEASE_NOTES.md`.

Facts for that change, checked on 17 December 2026:

- `python-3.14.11-embed-amd64.zip` has SHA-256 `52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964` on python.org's release page. PEP 745 expects the last 3.14 release with Windows binaries (3.14.16) on 2027-10-05.
- 3.15.3 also has Windows builds, and PEP 790 expects its last Windows binary release on 2028-10-03.
- python.org signs the 3.14.11 binaries with new certificates (thumbprints `08A33A287CA01E05C03351222BA1A5DDCC7B6AD5` for python.exe and the core files, `B1162FD41DE9094EABD2F80ECB50283B374443C4` for OpenSSL). The upstream MSI build (`clients/windows/packaging/build-msi.ps1`) would need them.
- Without the offline speech packages, every other pin in `scripts/brain-lock-windows.txt` has a hashed wheel for 3.14 on win_amd64. `websockets` 15.0.1 has no compiled 3.14 wheel, so its pure-Python wheel installs.
