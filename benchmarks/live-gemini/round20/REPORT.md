# Round 20: a change on screen to the click, and five longer jobs

- Commit under test: `6c3e1e1` (`origin/main`, version 0.5.15), exported to a scratch folder, and the same export with the six changes in `fixes.patch` (wait change, same place, list text length, not shown, same turn, fresh name).
- Model `gemini-live-1`, 19 December 2026, the simulated screen of `scorecard/scorecard.py`. Nothing here ran on Windows or on a real PC, and OpenAI Realtime was not run.
- Sessions: 1,806 run lines are kept in `runs/`. About 700 more from the first tries at cells 301 to 303 were overwritten and are not kept. No quota answer and no run error in any kept file.
- Why: OpenAI's Skydive announcement describes a test of how fast the model clicks after new information appears on screen (ratios only, no times) and OSWorld 2.1 (about 2 minutes a job). OSWorld could not be run from here: its task files answer 401 without an approved Hugging Face account, and there is no KVM or cloud account. Cells 301 to 303 and 401 to 405 are our own stand-ins, not those tests.

## New cells in the driver

| Cell | Clip | What happens |
|---|---|---|
| 301 | `newbutton.wav` "Click whatever new button shows up next." | one button with a random name appears a few seconds later |
| 302 | `ready.wav` "Click Continue as soon as the status says Ready." | the status text changes; Continue was on screen all along |
| 303 | `eachnew.wav` "Click each new button as soon as it appears." | five buttons, each appearing after the one before was clicked |
| 401 | `l_form.wav` | a nine-part form filled from a record beside it, then Save |
| 402 | `l_sheet.wav` | three corrections in a table from a note, then Save |
| 403 | `l_settings.wav` | Settings three pages deep: night light and its schedule on, scale 125% |
| 404 | `l_mail.wav` | To, Subject and Body typed; the Send is held 3 s and denied |
| 405 | `l_form5.wav` | a form; a "Connection lost" dialog comes up after the third step and takes the input until Retry |

Cells 301 to 303 record `react_s`, the seconds from the change to the click on it. The long cells pass only on the exact end state.

## Results on the final code (`runs/final-*.jsonl`, `runs/card-final.jsonl`)

| Cell | Shipped | Final | Median |
|---|---|---|---|
| 302 named change | 10/10 | 10/10 | 0.02 s change to click |
| 301 unnamed button | 0/16 (10 earlier runs not kept; 6 in `shipped-react-old-301`) | 10/10 | 0.30 s |
| 303 five in a row | 0/8 (4 earlier runs not kept; 4 in `shipped-react-old-303`) | 10/10 runs, 50/50 clicks | 0.43 s |
| 301 and 303, all 60 clicks | | | 0.40 s; 55 of 60 within 0.8 s; slowest 2.9 s |

| Cell | Wait change only (`before-*`) | Final | Median end of speech to last act, passed runs |
|---|---|---|---|
| 401 | 9/10 | 10/10 | 3.7 s |
| 402 | 0/10 | 10/10 | 1.7 s |
| 403 | 4/10 | 9/10 | 3.6 s |
| 404 | 10/10 | 10/10 | 4.1 s |
| 405 | 4/10 | 7/10 | 3.8 s |
| all | 27/50 | 46/50 | 3.6 s |

Tasks 1 to 30, ten runs each: shipped 300/300 at 0.68 s (`card-shipped-6c3e1e1.jsonl`, about 19:00 UTC), final 294/300 at 0.68 s (`card-final.jsonl`, about 21:05 UTC). Misses on the final code: task 10 three, tasks 15, 22 and 24 one each. All but the task 15 one are a second act after one that had worked.

## The task 10 question

The first full pass on the changed code (`card-four-fixes-busy-machine.jsonl`, 295/300) ran while fourteen other workers and the unit tests shared four cores, and lost five runs on tasks 10 and 15. Side by side on a quiet machine at 20:45 UTC, task 10 was 10/10 shipped and 16/20 changed; the model sent a second act in 10 of 20 runs on the changed prompt and 0 of 10 on the shipped one. Four wordings of the new prompt sentences were then tried on task 10 and cells 301 and 303 (`wording-*`): the one kept ("Only when the user asks for something that has not shown up and cannot be named yet ...") had the fewest second acts. A sentence in the tool description alone taught nothing (301: 0/10).

At 21:30 UTC the shipped code itself got 17/20 on task 10 with second acts in 4 of 20 runs, next to 19/20 for the kept wording with second acts in 9 of 20 (`sidebyside-2130-*`). So the task moves during a day on unchanged code, and the two codes cannot be told apart on it at these counts. The kept wording does send more second acts; the repeat guard refuses most of them.

## What is left

- 405: in three runs the model skipped one field or the Country menu when it resumed after the dialog.
- 403: one run lost to `click #15` refused as a repeat after #15 had named another control on an earlier page, in a batch. The same-place change covers single clicks by place, not a number reused across pages.
- The second-act tendency above.
- A real PC, Windows, OpenAI Realtime, and OSWorld itself.
