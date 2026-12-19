# Round 19: the 0.3 s is the screen frame; a slim setup without it

- Commit under test: `01ccc4beee59466c1b20c0a2986b5e451991a3b3` (`origin/main` when the round started), exported to a scratch folder, `round17/speed.patch` not applied. Its Live code (`src/freefall/live`, `src/freefall/providers`, `elements.py`, `commands.py`) is byte for byte the same as round 16's `a8910dbb` and round 18's `3ae0da2` (`git diff --stat` prints nothing). Model `gemini-live-1`. Date 2026-12-19, Linux cloud container through the HTTPS proxy.
- **Sessions used: 478 of 480**, counted by hand and checked against the run files (478 lines in `runs/*.jsonl`, one line per session): 2 probes, 48 + 12 in step 1, 36 + 50 in step 3 (148 for steps 1 to 3), 330 in the full pass.
- **Quota:** no quota answer and no `run error` in any run (`grep -ci quota` and `grep -ci "run error"` over every file print 0). `SCORECARD_NO_QUOTA_RETRY=1` was set for every run. No run was retried.
- **Was 0.50 s at 285 or better reached? No.** The best pair that holds its accuracy is the slim patch with the service's own end of speech: **0.70 s median at 296/300** on the full pass (round 16, same Live code without the patch: 0.89 s at 297/300). The only arms near 0.50 s end the turn on the client and lose right answers (see "The answer").

## Step 1: what the product sends, and when

From `src/freefall/live/gemini.py`, `src/freefall/live/agent.py` and `src/freefall/providers/gemini_live.py`, with the times measured in two probe sessions (`runs/probe-sends-task*.jsonl`, the new `sent` field: every client message except audio, in seconds from the end of the clip; the client ended the turn in these probes, `manual=0`).

At setup, once, before anything else (`build_setup_message`, `LiveAgent.start`):
- `model` `models/gemini-live-1`.
- `generationConfig`: `responseModalities ["AUDIO"]`, `mediaResolution MEDIA_RESOLUTION_MEDIUM`. No thinking level, no output cap.
- `systemInstruction`: the Live prompt, 4,323 characters on Windows with `check`; 4,183 in the simulation, which has no `check` decider.
- `tools`: one `functionDeclarations` list with `act`, `find`, `check` (only with a decider that sees images), `say`, `draw`, `task`; 1,323 characters of names, descriptions and schemas in the simulation.
- `outputAudioTranscription {}`, `inputAudioTranscription {}`.
- `realtimeInputConfig`: `activityHandling START_OF_ACTIVITY_INTERRUPTS`, `automaticActivityDetection {silenceDurationMs 400}`.
- `contextWindowCompression {slidingWindow {}}`, `sessionResumption {}`.

Before the turn:
- The screen list: a `clientContent` user turn with `turnComplete false`. It goes when Live starts and again after each frame that went out, after an act, and when the client pushes a new element table, at most one per second and only when the text changed. In the probes it was 2,364 characters (task 1) or 1,241 (task 8), sent 3.87 s and 3.68 s before the end of the clip. That is about 2.5 s before the user starts speaking.
- The screen frame: `realtimeInput.video`, a JPEG at medium resolution, about 24 KB as sent. It goes when the screen changed, at most one per second while the user talks or just after an act, otherwise at most one per 3 s. In the probes it went out 0.01 s after the list, also about 2.5 s before speech. The simulated screen does not change while the user talks, so only one frame went out per probe. On a real PC a frame and a list follow every visible change, also during speech.
- Notes to the model (`realtimeInput.text`): the nudge goes after a turn that agreed but sent no tool call, and the silent-turn note is off by default. Neither goes before the first tool call of a request.

During and right after the user's speech:
- Microphone audio, 40 ms chunks, continuously.
- With the service's own end of speech (as shipped), nothing else. No message goes at the end of the turn.
- In the experiment arms only, `activityStart` before the clip and `activityEnd` 0.05 s after it (`manual=0`), or at the client's own end of speech (`cvad=120`).

So nothing is sent close to the end of speech. What can cost time is what the context already holds when the turn ends.

### What each part costs

Tasks 1 and 8, the client ending the turn 0.05 s after the clip, arms rotated run by run in four processes. Time is from the client's `activityEnd` to the first `toolCall` message. `bare` means a one-sentence instruction, the `act` tool only, no list, no frame and no notes. "+ part" puts one part of the shipped context back. Source: `runs/step1-*.jsonl` and `runs/step1b-*.jsonl`, read with `scripts/aend.py`.

| Arm | Tries with a tool call | Right | `activityEnd` to tool call, median [quarter marks] | By task (1 / 8) |
|---|---:|---:|---|---|
| bare | 8 of 8 | 6/8 | 0.46 [0.43–0.49] | 0.43 / 0.49 |
| bare + full system instruction | 8 of 8 | 8/8 | 0.46 [0.43–0.50] | 0.46 / 0.46 |
| bare + all six tool declarations | 8 of 8 | 7/8 | 0.46 [0.44–0.50] | 0.44 / 0.48 |
| bare + screen list | 8 of 8 | 8/8 | 0.45 [0.44–0.46] | 0.46 / 0.45 |
| bare + screen frame | **6 of 8** | 4/8 | **0.60 [0.60–0.62]** | 0.60 / 0.61 |
| full shipped setup | 8 of 8 | 8/8 | **0.75 [0.71–0.80]** | 0.73 / 0.76 |
| full setup without the frame (instruction, tools, list, notes) | 4 of 4 | 4/4 | **0.48 [0.45–0.51]** | 0.49 / 0.48 |
| full setup, frame at `MEDIA_RESOLUTION_LOW` | 4 of 4 | 4/4 | 0.69 [0.60–0.74] | 0.64 / 0.69 |
| full setup, frame sent as a context image (`clientContent` inline image, `turnComplete false`) instead of video | 4 of 4 | 4/4 | 0.62 [0.58–0.70] | 0.61 / 0.70 |

Reading it:
- The instruction, the tool list and the screen list each cost nothing that these arms can see: all three are within 0.01 s of bare, well inside the ±0.07 s that arms of this size move by chance.
- The frame is the cost. Alone it adds 0.14 s, and two of its eight tries brought no tool call at all. With everything else it adds 0.27 s: the full setup is 0.75 s, and the same setup without the frame is 0.48 s. That 0.27 s against bare's 0.46 s is the round-18 gap of 0.28 s.
- A smaller frame (low resolution) or the same picture as a context image instead of video still cost 0.16 to 0.21 s at n=4. Any picture in the context costs time; I found no form of it that is free.
- The frame is sent about 2.5 s before speech, so sending it earlier is not the lever: it is already early. The step-1 arms of 4 tries (the last three rows) were not repeated. The difference they show (0.48 against 0.62 to 0.75) is more than twice the noise of an arm of 8 to 12, and step 3 and the full pass confirm it.

The bare and bare+tools failures are the known judge fails without a screen (task 8: `Alt+F` instead of a click on File). The frame-alone fails are runs with no tool call.

## Step 2: the slim setup (`slim.patch`)

What it changes (`src/freefall/live/agent.py`, `src/freefall/live/resolve.py`, two test files):
- New switch `resolve.LIVE_FRAMES_WITH_LIST`, off by default. `FREEFALL_LIVE_FRAMES_WITH_LIST=1` turns it on and restores the old behaviour.
- When the switch is off and screen lists go out, a changed frame no longer goes to the model. Before deciding, the list is brought up to date, waiting at most 1 s. The frame stays with the client when the newest list has entries and the client does not report the app in front as not answering. Otherwise the frame goes as before: no list yet, an empty list, a front app that is not answering, or a backend that takes no context (`lists_ok` false). A withheld frame still advances the change gate and the pacing, wakes the list, and is counted in `metrics.frames_withheld`.
- Frames still reach everything else. The resolver (`@"description"` targets), `check`, the frame hold and the change gate all read the ring as before. Only the copy sent to Gemini is held back.
- When the same act repeats, the agent used to send a frame ("The screen now, after the step that already ran."). It now sends the refreshed list instead while the list stands in, and the frame otherwise.
- The first sentence of the system instruction says how the model knows the screen. With frames withheld it reads: "You hear the user live. You know their screen from the numbered screen list the app sends; when the list cannot show the app in front you get a picture of the screen instead (the newest is the current screen)." With frames sent it reads as before ("...see their screen as a video..."). Every other rule of the prompt is unchanged, character for character.
- Untouched: the risk gate, stop words, Esc handling, barge-in, the spoke-again guard, the hold (`settle_s`), the end-of-speech default (400 ms), the tool declarations, the list format. No new dependency or host. The Windows app needs no change: the frames it pushes are used as before, and only the server-side copy to Gemini is skipped. No C# change is needed.

What a person using the app would notice:
- The first action comes about 0.2 s sooner after they stop speaking (0.70 s against 0.89 s at the median of the full pass).
- The model no longer sees the screen while the app's own list can describe it. It cannot answer questions about what only the picture shows: an image, a chart, a canvas, or colours. It can only aim at things that are not in the list by the words the person used. In the simulation that cost nothing measurable except possibly task 10 (below).
- Fewer image tokens are billed per session.

Tests:
- `tests/test_live_frames_by_list.py` (new, 4 tests):
  - A changed frame is not sent while the list stands in, and a list goes out instead.
  - With the switch on, frames go as before.
  - A frame goes when the list has nothing to show.
  - The prompt names the right way of seeing, and the agent starts with the list wording.
  - On the old code the file fails at import, because `SIGHT_LIST` does not exist. The behaviour test alone also fails on the old code: no `LIVE_FRAMES_WITH_LIST` attribute.
- `tests/test_live_send_failures.py`: its frame-send tests now set `LIVE_FRAMES_WITH_LIST` on, because they test the send path itself.
- My first version used `asyncio.wait_for`, which the repo's rule test (`test_no_wait_for.py`) forbids. The patch now uses `asyncio.timeout`. Step 3 ran on the first version; the full pass ran on the final one. The two behave the same here.
- Results on the final patch:
  - `pytest tests -k live`: **617 passed**.
  - The tests of the touched files and their neighbours (`test_live_send_failures`, `test_live_frames_by_list`, `test_live_screen_list`, `test_live_out_of_view`, `test_live_page_mark`, `test_assistant_name`, `test_live_repeat`, `test_live_burst`, `test_live`): **207 passed**.
  - The whole suite: **6,521 passed, 46 skipped, 0 failed**.
  - `ruff check` passes.
- `git apply slim.patch` succeeds at the root of a clean `git archive` of `01ccc4b`.

## Step 3: subsets, the service's own end of speech

### Speed subset (tasks 1, 3, 8, 14, 19, 23)

Three arms alternated run by run, one process per task, 2 tries per task per arm, 12 tries per arm (`runs/step3a-task*.jsonl`, read with `scripts/arms19.py`). `fwl=1` is the shipped behaviour (every frame to the model). `fwl=0` is the patch. Times are seconds after the end of the clip; quarter marks are in brackets.

| Arm | Right | First act (scorecard time) | Service turn end | Turn end to tool call | Tool call to act | First acts the hold delayed | Frames to the model per run |
|---|---:|---|---|---|---|---:|---|
| shipped | 12/12 | 0.90 [0.79–1.07] | 0.59 [0.57–0.62] | 0.27 [0.18–0.47] | 0.02 | 0 | 1 or 2 |
| slim | 12/12 | **0.68 [0.64–0.69]** | 0.60 [0.58–0.62] | **0.05 [0.02–0.07]** | 0.02 | 0 | 0 |
| slim, `sil=100` | 12/12 | 0.67 [0.64–0.71] | 0.38 [0.36–0.43] | 0.26 [0.24–0.27] | 0.02 | 0 | 0 |

With the frame gone, the tool call follows the service's turn end almost at once: 0.05 s, against 0.27 s. A shorter silence (`sil=100`) ends the turn 0.22 s sooner, but the tool call does not come sooner: it still arrives about 0.65 s after the clip. With the service's own end of speech the slim setup is at about 0.65 s whatever the silence setting. The best slim arm on the service's own end of speech is therefore the patch as it is (`sil=400`), 0.22 s under shipped, with no right answer lost.

### Twelve other tasks

Slim only, 2 tries per task (`runs/step3b-other-task*.jsonl`). **Departure from the brief:** the brief asked for the shipped arm alternated beside it, 2 tries per task. That would have cost 24 more sessions, and steps 1 to 3 could not fit in 150 with everything else the brief asked. Instead the shipped reference is round 16's full pass from the same day. It ran on the same Live code and the same judges, with 10 tries per task, but was not alternated.

| Task | Slim (step 3) | Shipped (round 16, n=10) |
|---|---:|---:|
| 2 | 2/2 | 10/10 |
| 5 | 2/2 | 10/10 |
| 7 | 2/2 | 10/10 |
| 9 | 2/2 | 9/10 |
| 10 | 2/2 | 9/10 |
| 11 | 2/2 | 10/10 |
| 13 | 2/2 | 10/10 |
| 15 | 2/2 | 10/10 |
| 16 | 2/2 | 10/10 |
| 17 | 2/2 | 10/10 |
| 22 | 2/2 | 10/10 |
| 24 | 2/2 | 9/10 |
| All | **24/24** | 117/120 |

Slim on these tasks: first act 0.77 [0.67–0.84], service turn end 0.63 [0.58–0.66], turn end to tool call 0.06 [0.03–0.15], tool call to act 0.02. The hold delayed no first act. No frame went to the model; 1 to 3 per run were withheld.

### For the owner's decision (driver settings only, not in the patch)

The brief asked for at least 12 tries per measurement and for every arm in step 3. With 148 of the 150 sessions spent on steps 1 to 3, these got 14 and 12 tries. Every try is listed in `runs/step3b-cvad-*.jsonl` and `runs/step3b-hold-*.jsonl`.

**Slim, the client ends the turn (`cvad=120`), shipped hold.** Tasks 1, 3, 8, 14, 19, 23 and 17, 2 tries each, 14 tries.

| Part | Right | First act | Client turn end | Turn end to tool call | Tool call to act | First acts the hold delayed |
|---|---:|---|---|---|---|---:|
| speed subset | 10/12 | 0.57 [0.56–0.62] | −0.04 [−0.04–0.01] | 0.48 [0.45–0.50] | 0.12 [0.10–0.17] | 10 of 12 (82 to 166 ms) |
| task 17 | 0/2 | 0.46 and 0.73 | | | | 0 |
| all | 10/14 | 0.57 [0.54–0.62] | | | | |

- The client's turn end sits at the clip's end (−0.04 s) because the clip's last 0.12 s is unvoiced.
- The tool call then comes 0.45 s after the clip's end, and the hold now binds: it held 10 of 12 first acts for 82 to 166 ms.
- Failures:
  - Task 14 failed twice: the client ended the turn in the pause before "three times", and the model pressed once at −1.0 s.
  - Task 17 failed twice. Name and email stayed empty, and the rest of the form was filled and saved. In one try a tool call came 6.96 s before the end.

**Slim, `cvad=120` and `hold=0.6`.** The speed subset and tasks 13, 15, 24, 28, 30 and 2860, 1 try each, 12 tries.

| Part | Right | First act | Client turn end | Turn end to tool call | Tool call to act | First acts the hold delayed |
|---|---:|---|---|---|---|---:|
| speed subset | 6/6 | **0.52 [0.48–0.53]** | −0.01 | 0.50 | 0.02 | 1 of 6 |
| pause tasks | 4/6 | 0.47 (first acts of multi-request tasks count from the second request) | | | | 3 of 6 |
| all | 10/12 | | | | | 4 of 12 |

- A tool call came while the request was still being spoken (inside a pause) in 3 of 12 tries: tasks 24, 28 and 2860.
- **The act itself ran inside a pause in 1 of 12 tries.** That was task 2860, which clicked Export as PDF at −3.16 s and so failed.
- In the other two the act waited for the end. Task 28 was right. In task 24 the first act came at 0.47 s, but the dictation was typed twice (fail).

## Step 4: the full pass

Step 3 met the bar: the slim arm on the service's own end of speech was 0.22 s under shipped on the speed subset, with no right answer lost. So one full pass ran on the patched export.
- Settings: 30 scored tasks plus 115, 129 and 200, 10 tries each, `--jobs 4`, `--compare` against round 16.
- The card is `SCORECARD-01ccc4beee59466c1b20c0a2986b5e451991a3b3-slim.md`. The runs are `runs/full-pass-01ccc4beee59466c1b20c0a2986b5e451991a3b3-slim.jsonl` (330 lines).

- **Total: 296/300** (round 16, same Live code unpatched: 297/300).
- **Median, end of speech to first act, all counted tries: 0.70 s [0.65–0.77], n=289** (round 16: 0.89 s [0.76–0.99], n=288). This is `round17/scripts/breakdown.py` over both files.
- End of speech to the first tool call (without tasks 9, 18 and 29): 0.67 [0.62–0.74], against 0.86 [0.74–0.96] on round 16.
- Service turn end 0.62 [0.58–0.65]; turn end to tool call 0.05 [0.02–0.08]; tool call to act 0.02. Round 16's runs do not carry these fields. Round 17 measured the same code at about 0.6 s and 0.3 s.
- The hold delayed 4 of 269 first acts, by a median 0.03 s. No frame went to the model in any of the 269 counted tries.
- Every failed try, one per line:
  - Task 10: clicked row "beta-notes" once and said "Opening the beta notes file for you now"; no double click or Enter.
  - Task 10: clicked the row, then double-clicked it in a second act (an extra click).
  - Task 10: clicked the row once ("Sure, let's open that file up"); no double click or Enter.
  - Task 15: first turn clicked Export as PDF; after "the other one" nothing was clicked.
  - Task 115 (not scored), 9 of 10 tries: nothing clicked in the first turn, then Export as CSV after "the other one" (round 16: 2/10).
- Tasks that moved by 2 or more against round 16: **task 10, 9/10 then, 7/10 now.**
  - All three failures click the file row once instead of opening it. That may be the missing picture (the model no longer sees that it is a file list), or chance at n=10.
  - Step 3 had task 10 at 2/2.
  - I did not re-run it.
- **A stall, and how it was handled.** Workers for tasks 2 and 3 sat for about 12.5 minutes while all others finished in 2 to 4. They were blocked in `anon_pipe_write`, not waiting on the service: the driver reads a worker's output only after the worker exits, and here each blocked with less than its whole output written (44 and 48 KB in all, below the usual 64 KB pipe size, so this container's pipes are smaller). I did not kill them. I drained each worker's stdout pipe to a file (no session was repeated or added), both finished their 10 tries, and I merged the 20 lines and rebuilt the card with `--render`. The log is `runs/full-pass-drain.log`. No task is missing. The driver now writes worker output to a temporary file instead of a pipe; this was checked offline with `--runs 0` (no session).

## The answer: was 0.50 s at 285 or better reached?

**No.** Every pair this round measured:

| Setup | Median, end of speech to first act | Right | Source |
|---|---|---|---|
| shipped (round 16) | 0.89 s | 297/300 | round 16 full pass |
| **slim patch, service end of speech** | **0.70 s** | **296/300** | this round's full pass |
| slim, `cvad=120`, shipped hold | 0.57 s | 10/14 on 7 tasks | step 3, not a full pass |
| slim, `cvad=120`, `hold=0.6` | 0.52 s (speed subset only) | 10/12 on 12 tasks | step 3, not a full pass |

The best honest pair is **0.70 s at 296/300**. What stands between it and 0.50 s:
- With the service's own end of speech, the service ends the turn 0.62 s after the clip; with the frame gone the model's own time after that is only 0.05 s. Almost all of the remaining 0.70 s is the service's end-of-speech wait.
- A shorter silence does not help: at `sil=100` the turn ended 0.22 s sooner and the tool call came no sooner (0.67 s against 0.68 s). The model appears to need about 0.45 to 0.5 s of its own after the last speech either way.
- That floor matches the client-ended arms: the tool call comes 0.45 to 0.48 s after `activityEnd` with the slim context (0.48 in step 1, 0.48 and 0.50 in step 3). So 0.50 s from the end of speech is reachable only if the turn ends within about 0.05 s of the last word. That is the client ending the turn.
- Ending the turn on the client is what loses right answers. It broke a request with a pause in it (task 14 twice, task 2860, task 24's double typing) and a long one (task 17, 0/2). At 0.52 s the 12 tries had 2 wrong. At that rate the full card would land well under 285.
- To reach the goal the product would need a client end of speech that tells a pause from the end of a request: something better than a 120 ms energy hangover. Or the service would need to answer faster than about 0.45 s after the turn ends. Neither is in this patch.

## Driver changes (`scorecard/scorecard.py`, in place)

- Combo key `parts=` (with `bare=1`): puts single parts of the shipped context back (`sys`, `tools`, `list`, `frame`, `notes`, joined by `+`).
- Combo key `fas=content`: sends the frame as a `clientContent` image instead of video.
- Combo key `fwl=0|1`: sets `resolve.LIVE_FRAMES_WITH_LIST` per run on a checkout that has the switch; unset, the checkout's default.
- Each run now records:
  - `sent`: every client message but audio, with time and size.
  - `setup_chars`, `parts`, `frames_with_list`, `frames_withheld` and `frames_to_model`.
- Worker output now goes to a temporary file, not a pipe (the stall above).

## Not checked

- A real Windows PC. The simulated screen does not change while the user speaks, so frames and lists sent during speech, which happen on a real PC, were not measured. With the patch they become list updates, which step 1 found free. That was not measured during speech.
- Whether an old frame, sent many turns before, still costs time. In the slim setup no frame went out at all in the simulation.
- Apps whose list is empty or whose front window is not answering, where the patch sends frames again and the cost should return.
- Questions that need the picture (images, charts, colours). No task in the card asks one. Task 9 (zoom level) passed 10/10 from the list.
- Task 10's drop to 7/10, at larger n, and whether a sentence in the prompt about opening files with a double click would fix it.
- A frame at other sizes than medium and low, or sent once and then never again.
- The shipped arm alternated beside slim on the twelve other tasks (replaced by round 16's runs, as said above).
- The owner measurements at full size: 14 and 12 tries instead of at least 12 per sub-arm, and no full pass of any client-end setup.
- Larger n for the step-1 arms of 4 tries (low resolution, context image, full without frame). Step 3 and the full pass back the last one.
